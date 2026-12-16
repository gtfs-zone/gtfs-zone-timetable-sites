"""Publish each site's data to `_data/v<DATA_SCHEMA>/<slug>/` in the bucket.

A site's data is rebuilt only when its skip key changes: the zip's sha256,
DATA_SCHEMA and the route filter. The sha256 comes from feed-catalog's
schedule index without a download; other feeds are downloaded with the
previous source headers, so an unchanged feed is a 304. With the same key
only catalog.json is made again, from the catalog entry, and written when its
bytes changed. Every upload is of a file whose sha256 differs from the one in
the stored index.json, and index.json goes last.

Each shard keeps `_data/v<DATA_SCHEMA>/_shards/<nn>.json`: per site its skip
key and source headers, or the error of its last try. A site that failed on
the same key is not tried again until the key changes.
"""

import hashlib
import json
import logging
import zipfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, BinaryIO

from gtfs_zone_timetable_sites.config import UPLOAD_WORKERS, Site
from gtfs_zone_timetable_sites.data.routes import EmptyFeed
from gtfs_zone_timetable_sites.data.schema import DATA_SCHEMA, data_path
from gtfs_zone_timetable_sites.data.writer import (
    CATALOG,
    INDEX,
    catalog_file,
    index_file,
    sha256_of,
    site_data,
)
from gtfs_zone_timetable_sites.facts import sniff
from gtfs_zone_timetable_sites.gtfs.reader import MissingFiles
from gtfs_zone_timetable_sites.pipeline.publish import (
    PRUNE_RATIO,
    FeedProblem,
    Store,
    ZipSource,
    classify,
    download,
    from_store,
    put_json,
    read_json,
)
from gtfs_zone_timetable_sites.pool import isolated, run_all

if TYPE_CHECKING:
    import httpx
    from gtfs_zone_feed_fetch.localities import Localities
    from gtfs_zone_feed_fetch.store import Stored

log = logging.getLogger(__name__)

DATA_SHARDS = data_path("_shards/")


def data_state_key(shard: int) -> str:
    return f"{DATA_SHARDS}{shard:02d}.json"


def data_prefix(slug: str) -> str:
    return data_path(f"{slug}/")


def skip_key(site: Site, sha256: str) -> dict:
    """What a site's data is a function of, besides its catalog view."""
    return {
        "schema": DATA_SCHEMA,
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
) -> dict[str, bytes]:
    """site_data over a seekable zip file, a body that is not a usable GTFS
    zip raised as a FeedProblem."""
    if not zipfile.is_zipfile(body):
        body.seek(0)
        raise FeedProblem("not_zip", sniff(body.read(512)))
    body.seek(0)
    try:
        return site_data(body, site, localities)
    except zipfile.BadZipFile as exc:
        raise FeedProblem("not_zip", str(exc)) from None
    except MissingFiles as exc:
        raise FeedProblem("missing_files", str(exc)) from None
    except EmptyFeed as exc:
        raise FeedProblem("empty", str(exc)) from None
    except (ValueError, KeyError, IndexError, UnicodeDecodeError) as exc:
        raise FeedProblem("parse_error", f"{type(exc).__name__}: {exc}") from None


def publish_data(
    store: Store,
    http: "httpx.Client",
    site: Site,
    previous: dict | None,
    localities: "Localities | None" = None,
    zips: ZipSource | None = None,
    stored: "Stored | None" = None,
) -> dict:
    """Publish one site's data. `previous` is its entry in the shard's state.
    Returns its new state entry, its upload counts and whether the zip was
    parsed."""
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
        and not (previous or {}).get("error")
        and (previous or {}).get("key") == key
    )
    if same:
        if body is not None:
            body.close()
        files = {CATALOG: catalog_file(site)}
        hashes = json.loads(old_index)["files"] | {CATALOG: sha256_of(files[CATALOG])}
    else:
        if body is None:
            # Same zip, new DATA_SCHEMA or route filter.
            body, source = fetch(None)
            sha256 = source["sha256"]
            key = skip_key(site, sha256)
        with body:
            files = checked_data(body, site, localities)
        files.pop(INDEX)
        hashes = {path: sha256_of(data) for path, data in files.items()}
    counts = put_data(store, site.slug, sha256, files, hashes, old_index)
    return {
        "entry": {"key": key, "source": source},
        "counts": counts,
        "parsed": not same,
    }


def put_data(
    store: Store,
    slug: str,
    sha256: str,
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


def known_failure(previous: dict | None, site: Site, stored: "Stored | None") -> bool:
    """Whether the site failed on the key its stored zip gives now."""
    return bool(
        previous
        and previous.get("error")
        and stored is not None
        and stored.sha256
        and previous.get("key") == skip_key(site, stored.sha256)
    )


def run_data_shard(
    store: Store,
    shard: int,
    sites: list[Site],
    publish: Callable[[Site], dict],
    stored: "dict[str, Stored] | None" = None,
    workers: int = 1,
    max_bytes: int | None = None,
    timeout: float | None = None,
) -> tuple[dict[str, dict], dict[str, str], list[str]]:
    """Publish the data of the shard's sites, largest feed first, in workers
    capped at `max_bytes` and `timeout` seconds; a site that ran out of
    memory is tried again alone with every worker's share and the same time
    cap.
    Sites that failed on the same stored zip are
    skipped. Writes the shard's state and deletes the data of sites that left
    the shard. Returns the results, the failures and the skipped slugs."""
    stored = stored or {}
    old = read_json(store, data_state_key(shard)) or {}
    skipped = sorted(
        site.slug
        for site in sites
        if known_failure(old.get(site.slug), site, stored.get(site.slug))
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
    gone = set(old) - {site.slug for site in sites}
    if gone and len(sites) >= PRUNE_RATIO * len(old):
        for slug in sorted(gone):
            store.delete(store.list_keys(data_prefix(slug)))
    elif gone:
        state |= {slug: old[slug] for slug in gone}
    put_json(store, data_state_key(shard), state)
    return results, failures, skipped
