"""`dataset.json` at the bucket root: what the bucket publishes, for the index
at gtfs.zone/data/, in the format of https://gtfs.zone/data/format/. Written
once the site-wide data and the globe's tiles are up, from what the bucket
holds, so it never names a file that is not there.

`modified` is when the last run that changed the data wrote it. `timetables`
has no `feed_url`: its paths take a slug, which `slugs.json` (its `index`)
gives for a feed id. `slugs.json` is not among the files because the shards
rewrite it before this file is written again, which would leave its hash
wrong."""

import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Protocol

from gtfs_zone_timetable_sites.config import BASE_URL
from gtfs_zone_timetable_sites.data.schema import data_path
from gtfs_zone_timetable_sites.pipeline.bucket import CONTENT_TYPES
from gtfs_zone_timetable_sites.pipeline.index import INDEX_MANIFEST, ROOT
from gtfs_zone_timetable_sites.pipeline.publish import SLUGS, put_json, read_json
from gtfs_zone_timetable_sites.pipeline.routes import GLOBE

log = logging.getLogger(__name__)

DATASET = "dataset.json"
# The format, shared with the other gtfs.zone buckets.
SCHEMA = "https://gtfs.zone/data/dataset.schema.json"
VERSION = 1
SOURCE = "https://github.com/gtfs-zone/gtfs-zone-timetable-sites"


class Store(Protocol):
    def list_keys(self, prefix: str = "") -> set[str]: ...
    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, body: bytes) -> None: ...
    def delete(self, keys: set[str]) -> None: ...
    def stat(self, key: str) -> tuple[int, datetime] | None: ...


def stat(store: Store, key: str) -> tuple[int, datetime]:
    """The object's size and when it was written; raises when it is missing."""
    found = store.stat(key)
    if found is None:
        raise RuntimeError(f"{key} is not in the bucket, {DATASET} left as it is")
    return found


def utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def file_entry(store: Store, key: str, sha256: str | None = None) -> dict:
    entry = {
        "path": key,
        "type": CONTENT_TYPES[PurePosixPath(key).suffix],
        "bytes": stat(store, key)[0],
    }
    return entry | ({"sha256": sha256} if sha256 else {})


def timetables(store: Store) -> dict:
    modified = stat(store, INDEX_MANIFEST)[1]
    hashes = read_json(store, INDEX_MANIFEST) or {}
    return {
        "id": "timetables",
        "modified": utc(modified),
        "index": f"{BASE_URL}/{SLUGS}",
        "files": [file_entry(store, ROOT, hashes.get(ROOT))],
        "source": SOURCE,
    }


def route_lines(store: Store) -> dict | None:
    """None before any tiles are published. The tiles and tag table have no
    sha256, which would take downloading them again."""
    pointer = store.get(GLOBE)
    if pointer is None:
        return None
    globe = json.loads(pointer)
    return {
        "id": "route-lines",
        "modified": utc(stat(store, GLOBE)[1]),
        "index": f"{BASE_URL}/{GLOBE}",
        "files": [
            file_entry(store, GLOBE, hashlib.sha256(pointer).hexdigest()),
            file_entry(store, data_path(globe["tiles"])),
            file_entry(store, data_path(globe["tags"])),
        ],
        "source": SOURCE,
    }


def publish_dataset(store: Store) -> dict:
    """Write DATASET from what the bucket holds and return it."""
    datasets = [timetables(store), route_lines(store)]
    doc = {
        "$schema": SCHEMA,
        "version": VERSION,
        "datasets": [each for each in datasets if each],
    }
    put_json(store, DATASET, doc)
    log.info("%s: %s", DATASET, json.dumps(doc))
    return doc
