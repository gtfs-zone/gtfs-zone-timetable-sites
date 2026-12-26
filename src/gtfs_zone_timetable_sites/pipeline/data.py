"""Publish each site's data to `_data/v<DATA_SCHEMA>/<slug>/` in the bucket.

A site's data is rebuilt only when its skip key changes: the zip's sha256,
DATA_SCHEMA and the route filter. The sha256 comes from feed-catalog's
schedule index without a download; other feeds are downloaded with the
previous source headers, so an unchanged feed is a 304. With the same key
only catalog.json is made again, from the catalog entry, and written when its
bytes changed. Every upload is of a file whose sha256 differs from the one in
the stored index.json, and index.json goes last.

The site's route lines for the root globe go to `_lines/<slug>.geojsonl.gz`
(`lines_key`), made with its data and uploaded when their sha256 changed.

Each shard keeps `_data/v<DATA_SCHEMA>/_shards/<nn>.json`: per site its skip
key, source headers, lines sha256 and bounding box (`lines_box`, None with
no line), content facts, what the root needs of
its summary (`root_facts`) and its data hash (`data_hash`, for pages.json),
or the error of its last try, and
`_data/v<DATA_SCHEMA>/_content/<nn>.json`, per site the outcome of its last
try in `content_entry`'s shape. Every site whose last try failed is
listed in `_data/v<DATA_SCHEMA>/_content/failed.json` as `failed_sites` does.
A failed site is not tried again until its skip key (or, for a feed not in the
schedule store, its URL or catalog HEAD facts) or the version changes, or
RETRY_DAYS pass.

A catalog feed with no timetables gets stub data under its slug
(`stub_files`): one the catalog filter makes no site of, from `pages`, and a
site whose data has never built. Its shard state entry keeps the stub's
index.json sha256 under `stub`, so an unchanged stub costs no request; a site
whose data builds replaces its stub.
"""

import gzip
import hashlib
import json
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import TYPE_CHECKING, BinaryIO

from gtfs_zone_timetable_sites.config import UPLOAD_WORKERS, Site
from gtfs_zone_timetable_sites.data.lines import lines_box
from gtfs_zone_timetable_sites.data.root import root_facts
from gtfs_zone_timetable_sites.data.schema import DATA_SCHEMA, data_path
from gtfs_zone_timetable_sites.data.writer import (
    CATALOG,
    FAILED,
    FARES,
    FILTERED,
    INDEX,
    SUMMARY,
    SiteOutput,
    catalog_file,
    data_hash,
    index_file,
    sha256_of,
    site_output,
    stub_files,
)
from gtfs_zone_timetable_sites.pipeline.publish import (
    PRUNE_RATIO,
    Store,
    ZipSource,
    checked,
    classify,
    download,
    failed_sites,
    from_store,
    known_bad,
    lines_key,
    put_json,
    read_contents,
    read_json,
    shard_content,
)
from gtfs_zone_timetable_sites.pool import isolated, run_all

if TYPE_CHECKING:
    import httpx
    from gtfs_zone_feed_fetch.localities import Localities
    from gtfs_zone_feed_fetch.store import Stored

log = logging.getLogger(__name__)

DATA_SHARDS = data_path("_shards/")
DATA_CONTENT = data_path("_content/")
DATA_FAILED = f"{DATA_CONTENT}failed.json"


def data_state_key(shard: int) -> str:
    return f"{DATA_SHARDS}{shard:02d}.json"


def data_content_key(shard: int) -> str:
    return f"{DATA_CONTENT}{shard:02d}.json"


def data_prefix(slug: str) -> str:
    return data_path(f"{slug}/")


# Raised when the same zip gives different site data in the same
# DATA_SCHEMA, so every site is built again.
DATA_REVISION = 1


def skip_key(site: Site, sha256: str) -> dict:
    """What a site's data is a function of, besides its catalog view."""
    return {
        "schema": DATA_SCHEMA,
        "revision": DATA_REVISION,
        "sha256": sha256,
        "routes": site.routes.model_dump(mode="json"),
    }


def file_sha256(body: BinaryIO) -> str:
    body.seek(0)
    digest = hashlib.file_digest(body, "sha256").hexdigest()
    body.seek(0)
    return digest


def checked_data(
    body: BinaryIO, site: Site, localities: "Localities | None" = None
) -> SiteOutput:
    """site_output over a seekable zip file."""
    return checked(site_output, body, site, localities)


def publish_data(
    store: Store,
    http: "httpx.Client",
    site: Site,
    previous: dict | None,
    localities: "Localities | None" = None,
    zips: ZipSource | None = None,
    stored: "Stored | None" = None,
) -> dict:
    """Publish one site's data and lines. `previous` is its entry in the
    shard's state. Returns its new state entry, its upload counts, its content
    facts and whether the zip was parsed."""
    previous = previous or {}
    old_index = store.get(data_prefix(site.slug) + INDEX)
    prior = (previous or {}).get("source") if old_index else None

    def fetch(prior: dict | None) -> tuple[BinaryIO | None, dict]:
        found = from_store(zips, stored, prior) if zips is not None else None
        body, source = found or download(http, site.download_url(), prior)
        # The store names its zips' sha256; a download is hashed.
        if body is not None and not source.get("sha256"):
            source = source | {"sha256": file_sha256(body)}
        return body, source

    body, source = fetch(prior)
    sha256 = source["sha256"]
    key = skip_key(site, sha256)
    same = (
        old_index is not None
        and not previous.get("error")
        and previous.get("key") == key
        and "content" in previous
        and "root" in previous
    )
    if same:
        if body is not None:
            body.close()
        files = {CATALOG: catalog_file(site)}
        hashes = json.loads(old_index)["files"] | {CATALOG: sha256_of(files[CATALOG])}
        lines_sha, content = previous.get("lines"), previous["content"]
        root = previous["root"]
        if "box" in previous:
            box = previous["box"]
        else:
            stored_lines = store.get(lines_key(site.slug)) if lines_sha else None
            box = lines_box(gzip.decompress(stored_lines)) if stored_lines else None
    else:
        if body is None:
            # Same zip, new DATA_SCHEMA or route filter.
            body, source = fetch(None)
            sha256 = source["sha256"]
            key = skip_key(site, sha256)
        with body:
            files, lines, content = checked_data(body, site, localities)
        files.pop(INDEX)
        root = root_facts(json.loads(files[SUMMARY]), FARES in files)
        hashes = {path: sha256_of(data) for path, data in files.items()}
        lines_sha = sha256_of(lines) if lines else None
        box = lines_box(gzip.decompress(lines)) if lines else None
        if "lines" not in previous or previous["lines"] != lines_sha:
            if lines:
                store.put(lines_key(site.slug), lines)
            else:
                store.delete({lines_key(site.slug)})
    counts = put_data(store, site.slug, sha256, files, hashes, old_index)
    return {
        "entry": {
            "key": key,
            "source": source,
            "lines": lines_sha,
            "box": box,
            "content": content,
            "root": root,
            "hash": data_hash(hashes),
        },
        "counts": counts,
        "content": content,
        "parsed": not same,
    }


def put_data(
    store: Store,
    slug: str,
    sha256: str | None,
    files: dict[str, bytes],
    hashes: dict[str, str],
    old_index: bytes | None,
) -> dict[str, int]:
    """Put the files whose sha256 differs from the stored index's, delete the
    stored index's files no longer built, then put index.json when its bytes
    changed. `hashes` is the sha256 of every file but index.json; `files`
    holds the bodies of those that may have changed."""
    prefix = data_prefix(slug)
    old = json.loads(old_index)["files"] if old_index else {}
    changed = sorted(path for path in files if old.get(path) != hashes[path])
    with ThreadPoolExecutor(max_workers=UPLOAD_WORKERS) as pool:
        list(pool.map(lambda path: store.put(prefix + path, files[path]), changed))
    stale = {prefix + path for path in old if path not in hashes}
    store.delete(stale)
    index = index_file(slug, sha256, hashes)
    if index != old_index:
        store.put(prefix + INDEX, index)
    return {
        "files": len(hashes) + 1,
        "uploaded": len(changed) + (index != old_index),
        "deleted": len(stale),
    }


def known_failure(
    site: Site,
    previous: dict | None,
    content: dict | None,
    stored: "Stored | None",
    today: date,
    version: str,
) -> bool:
    """Whether the site's last try failed (`known_bad` of its content report
    entry) on the skip key its stored zip gives now, when it has one."""
    if not known_bad(site, content, today, version):
        return False
    if stored is None or not stored.sha256:
        return True
    return (previous or {}).get("key") == skip_key(site, stored.sha256)


def run_data_shard(
    store: Store,
    shard: int,
    sites: list[Site],
    publish: Callable[[Site], dict],
    today: date,
    version: str,
    stored: "dict[str, Stored] | None" = None,
    workers: int = 1,
    max_bytes: int | None = None,
    timeout: float | None = None,
    pages: list[Site] | None = None,
) -> tuple[dict[str, dict], dict[str, str], list[str]]:
    """Publish the data of the shard's sites, largest feed first, in workers
    capped at `max_bytes` and `timeout` seconds; a site that ran out of
    memory is tried again alone with every worker's share and the same time
    cap.
    Sites known to fail (`known_failure`) are skipped. Writes stubs for
    `pages` (catalog feeds with no site) and sites that have never built, the
    shard's state and content report, and deletes the data and lines of sites
    that left the shard. Returns the results, the failures and the skipped
    slugs."""
    pages = pages or []
    stored = stored or {}
    old = read_json(store, data_state_key(shard)) or {}
    old_content = read_json(store, data_content_key(shard)) or {}
    skipped = sorted(
        site.slug
        for site in sites
        if known_failure(
            site,
            old.get(site.slug),
            old_content.get(site.slug),
            stored.get(site.slug),
            today,
            version,
        )
    )
    todo = sorted(
        (site for site in sites if site.slug not in skipped),
        key=lambda s: -((s.catalog and s.catalog.static_bytes) or 0),
    )
    results: dict[str, dict] = {}
    failures: dict[str, str] = {}
    for site, result in run_all(publish, todo, workers, max_bytes, timeout):
        if isinstance(result, BaseException):
            failures[site.slug] = str(result)
        else:
            results[site.slug] = result
    alone = max_bytes * workers if max_bytes else None
    for site in todo:
        if (
            workers > 1
            and site.slug in failures
            and classify(failures[site.slug])[0] == "memory"
        ):
            result = isolated(publish, site, alone, timeout)
            if isinstance(result, BaseException):
                failures[site.slug] = str(result)
            else:
                failures.pop(site.slug)
                results[site.slug] = result
    for slug, error in sorted(failures.items()):
        log.warning("%s data failed: %s", slug, error)
    state = {}
    for site in sites:
        previous = old.get(site.slug) or {}
        if site.slug in results:
            state[site.slug] = results[site.slug]["entry"]
        elif site.slug in failures:
            entry = stored.get(site.slug)
            key = skip_key(site, entry.sha256) if entry and entry.sha256 else None
            state[site.slug] = previous | {"key": key, "error": failures[site.slug]}
        elif previous:
            state[site.slug] = previous
    content = shard_content(
        sites, results, failures, skipped, old_content, today, version
    )
    failed = [
        (site, {"reason": FAILED, "outcome": content[site.slug]["outcome"]})
        for site in sites
        if site.slug not in results
        and "content" not in state.get(site.slug, {})
        and content.get(site.slug)
    ]
    for site, no_site in failed + [(page, {"reason": FILTERED}) for page in pages]:
        previous = state.get(site.slug) or old.get(site.slug) or {}
        try:
            stub = put_stub(store, site, no_site, previous.get("stub"))
        except Exception as exc:
            log.warning("%s stub failed: %s", site.slug, exc)
            continue
        if no_site["reason"] == FAILED:
            state[site.slug] = previous | {"stub": stub}
        else:
            # A site the filter dropped keeps none of its build's state, so
            # that if it is a site again its data is built anew.
            if previous.get("lines"):
                store.delete({lines_key(site.slug)})
            state[site.slug] = {"stub": stub}
    gone = set(old) - {site.slug for site in sites + pages}
    if gone and len(sites) + len(pages) >= PRUNE_RATIO * len(old):
        for slug in sorted(gone):
            lines = {lines_key(slug)} if old[slug].get("lines") else set()
            store.delete(store.list_keys(data_prefix(slug)) | lines)
    elif gone:
        state |= {slug: old[slug] for slug in gone}
    put_json(store, data_state_key(shard), state)
    put_json(store, data_content_key(shard), content)
    return results, failures, skipped


def put_stub(
    store: Store, site: Site, no_site: dict[str, str], previous: str | None
) -> str:
    """Write the site's stub data unless its index.json sha256 is `previous`.
    Returns that sha256."""
    files = stub_files(site, no_site)
    index = sha256_of(files[INDEX])
    if index != previous:
        files.pop(INDEX)
        hashes = {path: sha256_of(body) for path, body in files.items()}
        old_index = store.get(data_prefix(site.slug) + INDEX)
        put_data(store, site.slug, None, files, hashes, old_index)
    return index


def publish_failed(store: Store, live: set[str]) -> dict[str, dict]:
    """Write DATA_FAILED from every shard's data content report, for the
    `live` sites. Returns it."""
    failed = failed_sites(read_contents(store, DATA_CONTENT), live)
    put_json(store, DATA_FAILED, failed)
    return failed
