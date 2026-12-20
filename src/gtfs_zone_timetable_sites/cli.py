"""timetable-sites data | routes."""

import argparse
import contextlib
import gzip
import io
import json
import logging
import shutil
import tempfile
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from gtfs_zone_feed_fetch.localities import Localities

from gtfs_zone_timetable_sites.catalog import feed_sites, resolve_sites
from gtfs_zone_timetable_sites.config import (
    FEEDS_URL,
    SOURCES_URL,
    STATUS_URL,
    USER_AGENT,
    Site,
    load_config,
    with_rows,
)
from gtfs_zone_timetable_sites.data.routes import slugify
from gtfs_zone_timetable_sites.data.schema import data_path
from gtfs_zone_timetable_sites.data.writer import site_output
from gtfs_zone_timetable_sites.messages import compile_catalogs
from gtfs_zone_timetable_sites.pipeline.publish import lines_key
from gtfs_zone_timetable_sites.pipeline.routes import GLOBE, build_globe, lines_slug

log = logging.getLogger(__name__)


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


# feeds.json, sources.json, status.json, the {feed id: slug} map and the
# {old slug: feed id} aliases, kept in the feed cache.
CATALOG = "_catalog.json"
SOURCES = "_sources.json"
STATUS = "_status.json"
SLUG_MAP = "_slugs.json"
ALIAS_MAP = "_aliases.json"


def cached_json(url: str, cache: Path | None, name: str) -> dict:
    """The JSON at `url`, from `cache` when it is there, else downloaded and
    kept in `cache`."""
    cached = cache / name if cache else None
    if cached and cached.exists():
        return json.loads(cached.read_bytes())
    log.info("downloading %s", url)
    body = fetch(url)
    if cached:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(body)
    return json.loads(body)


def load_catalog(
    config_path: Path, cache: Path | None, catalog: bool = True, rows: bool = True
) -> tuple[list[Site], list[Site]]:
    """Every site the config resolves to, or only its `sites:` entries without
    `catalog`, and a feed-page site for each catalog feed with no site. The
    catalog files are fetched only when a site needs them (sources.json and
    status.json only with `rows`), and kept in `cache` with the slugs assigned
    from them."""
    config = load_config(config_path.read_text())
    if not catalog:
        config = config.model_copy(update={"catalog": None})
    feeds_doc: dict = {}
    if config.catalog is not None or any(entry.feed for entry in config.sites):
        feeds_doc = cached_json(FEEDS_URL, cache, CATALOG)
    if config.catalog is not None and rows:
        feeds_doc = with_rows(
            feeds_doc,
            cached_json(SOURCES_URL, cache, SOURCES),
            cached_json(STATUS_URL, cache, STATUS),
        )
    pinned = read_map(cache, SLUG_MAP)
    old_aliases = read_map(cache, ALIAS_MAP)
    sites, slugs, aliases = resolve_sites(config, feeds_doc, pinned, old_aliases)
    write_map(cache, SLUG_MAP, slugs, pinned)
    write_map(cache, ALIAS_MAP, aliases, old_aliases)
    pages = feed_sites(config, feeds_doc, slugs, sites) if config.catalog else []
    return sites, pages


def read_map(cache: Path | None, name: str) -> dict[str, str]:
    path = cache / name if cache else None
    return json.loads(path.read_text()) if path and path.exists() else {}


def write_map(
    cache: Path | None, name: str, value: dict[str, str], old: dict[str, str]
) -> None:
    if cache and value != old:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / name).write_text(json.dumps(value, indent=2, sort_keys=True))


def find_site(sites: list[Site], slug: str) -> Site:
    for site in sites:
        if site.slug == slug:
            return site
    raise SystemExit(f"no site {slug!r}")


@contextlib.contextmanager
def feed_zip(
    site: Site, zip_path: Path | None, cache: Path | None = None
) -> Iterator[BinaryIO]:
    """The local zip when given, else the cached download in `cache`, else a
    download of the site's feed (saved to `cache` when given), opened for
    reading."""
    cached = cache / f"{site.slug}.zip" if cache else None
    path = zip_path or (cached if cached and cached.exists() else None)
    if path is None:
        url = site.download_url()
        log.info("downloading %s", url)
        body = fetch(url)
        if cached:
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(body)
        yield io.BytesIO(body)
        return
    with path.open("rb") as source:
        yield source


def write_files(files: dict[str, bytes], root: Path) -> None:
    for path, body in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)


def clear(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def data(args: argparse.Namespace) -> None:
    """One site's data and route lines under `dir` as the site_data asset
    writes them to the bucket, the data in a cleared
    `_data/v<DATA_SCHEMA>/<slug>/`: a config site's, or a local zip's alone."""
    if not args.site and not args.zip:
        raise SystemExit("data needs --site, --zip or both")
    if args.site:
        sites, pages = load_catalog(args.config, args.cache)
        site = find_site(sites + pages, args.site)
    else:
        site = Site(slug=slugify(args.zip.stem) or "feed")
    with feed_zip(site, args.zip, args.cache) as source:
        files, lines, _ = site_output(
            source,
            site,
            Localities(args.localities) if args.localities else None,
        )
    root = args.dir / data_path(site.slug)
    clear(root)
    write_files(files, root)
    size = sum(len(body) for body in files.values())
    log.info("wrote %d files, %d bytes, to %s", len(files), size, root)
    lines_path = args.dir / lines_key(site.slug)
    if lines:
        write_files({lines_key(site.slug): lines}, args.dir)
        log.info("wrote its lines to %s", lines_path)
    else:
        clear(lines_path)


def routes(args: argparse.Namespace) -> None:
    """The globe's tiles, tag table and globe.json under `dir` from every
    site's lines in its `_lines/`, as the routes_tiles asset writes them."""
    paths = sorted(args.dir.glob(lines_key("*")))
    root = args.dir / data_path()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as work:
        files = build_globe(
            (
                (lines_slug(path.name), gzip.decompress(path.read_bytes()))
                for path in paths
            ),
            Path(work),
        )
        (root / files.tiles_path).parent.mkdir(parents=True, exist_ok=True)
        files.tiles.replace(root / files.tiles_path)
    (root / files.tags_path).write_bytes(files.tags)
    (args.dir / GLOBE).write_bytes(files.pointer())
    log.info("tiled %d sites' lines into %s", len(paths), root / files.tiles_path)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="timetable-sites")
    commands = root.add_subparsers(dest="command", required=True)

    data_cmd = commands.add_parser("data", help="write one site's data")
    data_cmd.add_argument("--site", help="site slug in the config")
    data_cmd.add_argument("--zip", type=Path, help="local GTFS zip instead of the feed")
    data_cmd.add_argument(
        "--cache", type=Path, help="dir to keep downloaded feeds in and reuse"
    )
    data_cmd.add_argument("--dir", type=Path, default=Path("dist"))
    data_cmd.add_argument(
        "--localities", type=Path, help="locality file for the feed's place"
    )
    data_cmd.add_argument("--config", type=Path, default=Path("sites.yaml"))
    data_cmd.set_defaults(func=data)

    routes_cmd = commands.add_parser(
        "routes", help="tile the sites' lines in DIR/_lines for the root globe"
    )
    routes_cmd.add_argument("--dir", type=Path, default=Path("dist"))
    routes_cmd.set_defaults(func=routes)

    return root


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parser().parse_args(argv)
    for mo in compile_catalogs(stale_only=True):
        log.info("compiled %s", mo)
    args.func(args)


if __name__ == "__main__":
    main()
