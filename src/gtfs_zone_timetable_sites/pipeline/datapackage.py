"""A Data Package v2 descriptor (https://datapackage.org/standard/data-package/)
per dataset in the bucket, `_data/<dataset>/datapackage.json`, for the index at
gtfs.zone/data/. Written once the site-wide data and the globe's tiles are up,
from what the bucket holds, so they never name a file that is not there. Beside
`_data/v<DATA_SCHEMA>/`, not under it, so their URLs outlive a schema change.

`created` is when the last run that changed the data wrote it. What the
standard has no field for is under `gtfs_zone`. `timetables` has no `feed_url`:
its paths take a slug, which `slugs.json` (its `index`) gives for a feed id.
`slugs.json` is not among the resources because the shards rewrite it before
the descriptor is written again, which would leave its hash wrong."""

import hashlib
import json
import logging
import re
import subprocess
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import PurePosixPath
from typing import Protocol

from gtfs_zone_timetable_sites.config import BASE_URL
from gtfs_zone_timetable_sites.data.schema import DATA_ROOT, data_path
from gtfs_zone_timetable_sites.pipeline.bucket import CONTENT_TYPES
from gtfs_zone_timetable_sites.pipeline.index import INDEX_MANIFEST, ROOT
from gtfs_zone_timetable_sites.pipeline.publish import SLUGS, put_json, read_json
from gtfs_zone_timetable_sites.pipeline.routes import GLOBE, TIPPECANOE

log = logging.getLogger(__name__)

PROFILE = "https://datapackage.org/profiles/2.0/datapackage.json"
REPOS = "https://github.com/gtfs-zone"
SITES = "gtfs-zone-timetable-sites"
DOCS = f"{REPOS}/{SITES}/blob/main"


class Store(Protocol):
    def list_keys(self, prefix: str = "") -> set[str]: ...
    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, body: bytes) -> None: ...
    def delete(self, keys: set[str]) -> None: ...
    def stat(self, key: str) -> tuple[int, datetime] | None: ...


def descriptor_key(dataset: str) -> str:
    return f"{DATA_ROOT}{dataset}/datapackage.json"


def stat(store: Store, key: str) -> tuple[int, datetime]:
    """The object's size and when it was written; raises when it is missing."""
    found = store.stat(key)
    if found is None:
        raise RuntimeError(f"{key} is not in the bucket, descriptors left as they are")
    return found


def utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def resource(store: Store, name: str, key: str, sha256: str | None = None) -> dict:
    """The path is a full URL: the files are not below the descriptor, and the
    standard forbids `..`."""
    suffix = PurePosixPath(key).suffix
    entry = {
        "name": name,
        "path": f"{BASE_URL}/{key}",
        "format": suffix.removeprefix("."),
        "mediatype": CONTENT_TYPES[suffix],
        "bytes": stat(store, key)[0],
    }
    return entry | ({"hash": f"sha256:{sha256}"} if sha256 else {})


def generator(name: str, url: str, found: str | None) -> dict:
    return {"name": name, "url": url} | ({"version": found} if found else {})


def package(name: str) -> dict:
    """The generator entry of an installed gtfs.zone package."""
    try:
        found = version(name)
    except PackageNotFoundError:
        found = None
    return generator(name, f"{REPOS}/{name}", found)


def tippecanoe(command: str = TIPPECANOE[0]) -> dict:
    """The generator entry of the installed tippecanoe, which prints its
    version on stderr."""
    try:
        run = subprocess.run([command, "--version"], capture_output=True, text=True)
        match = re.search(r"\bv(\d[\w.-]*)", run.stderr)
    except OSError as error:
        log.warning("tippecanoe's version cannot be read: %s", error)
        match = None
    return generator(
        "tippecanoe",
        "https://github.com/felt/tippecanoe",
        match[1] if match else None,
    )


def descriptor(
    dataset: str,
    title: str,
    created: datetime,
    resources: list[dict],
    index: str,
    documentation: str,
    generators: Sequence[dict],
) -> dict:
    page = f"https://gtfs.zone/data/{dataset}/"
    return {
        "$schema": PROFILE,
        "name": dataset,
        "id": page,
        "title": title,
        "homepage": page,
        "created": utc(created),
        "resources": resources,
        "gtfs_zone": {
            "index": f"{BASE_URL}/{index}",
            "documentation": documentation,
            "generators": list(generators),
        },
    }


def timetables(store: Store) -> dict:
    created = stat(store, INDEX_MANIFEST)[1]
    hashes = read_json(store, INDEX_MANIFEST) or {}
    return descriptor(
        "timetables",
        "Timetables",
        created,
        [resource(store, "root", ROOT, hashes.get(ROOT))],
        SLUGS,
        f"{DOCS}/schema/site-data.schema.json",
        # feed-fetch reads the languages and places the data carries.
        [package(SITES), package("gtfs-zone-feed-fetch")],
    )


def route_lines(store: Store) -> dict | None:
    """None before any tiles are published. The tiles and tag table have no
    hash, which would take downloading them again."""
    pointer = store.get(GLOBE)
    if pointer is None:
        return None
    globe = json.loads(pointer)
    return descriptor(
        "route-lines",
        "Route lines",
        stat(store, GLOBE)[1],
        [
            resource(store, "globe", GLOBE, hashlib.sha256(pointer).hexdigest()),
            resource(store, "tiles", data_path(globe["tiles"])),
            resource(store, "tags", data_path(globe["tags"])),
        ],
        GLOBE,
        f"{DOCS}/README.md#route-lines-data",
        # vocab's route type families decide the paint order.
        [package(SITES), tippecanoe(), package("gtfs-zone-vocab")],
    )


def publish_descriptors(store: Store) -> dict[str, dict]:
    """Write each dataset's descriptor from what the bucket holds, none unless
    all can be made. Returns them by key."""
    docs = [doc for doc in (timetables(store), route_lines(store)) if doc]
    written = {descriptor_key(doc["name"]): doc for doc in docs}
    for key, doc in written.items():
        put_json(store, key, doc)
        log.info("%s: %s", key, json.dumps(doc))
    return written
