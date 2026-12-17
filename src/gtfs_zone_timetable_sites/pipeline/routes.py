"""routes.pmtiles for the root globe: every built site's route lines with `f`
set to the site's slug and no vertex near 0,0, tiled by tippecanoe at z0-z10.

The slug, not the feed id or a search.json index, keys a line to its feed:
slugs are pinned and are root.js's search.json `i`, so the tiles agree with
any search.json written after them.
"""

import gzip
import json
import logging
import re
import subprocess
import tempfile
import time
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Protocol

from gtfs_zone_timetable_sites.config import ROOT_UPLOAD_WORKERS
from gtfs_zone_timetable_sites.pipeline.publish import LINES_PREFIX, ROUTES, lines_key

log = logging.getLogger(__name__)

LINES_SUFFIX = lines_key("").removeprefix(LINES_PREFIX)
# The flags measured on every built site's lines (1.3 GB peak RSS, 8.4 min).
TIPPECANOE = (
    "tippecanoe",
    "--layer=routes",
    "--maximum-zoom=10",
    "--drop-densest-as-needed",
    "--extend-zooms-if-still-dropping",
    "--include=f",
    "--include=c",
    "--include=s",
    "--include=z",
    "--force",
    "--quiet",
)


# Within this many degrees of 0,0 there is only open sea, so a vertex there is
# a placeholder for a missing point: feeds use 0,0 and -1,-1.
NULL_ISLAND_DEGREES = 3
# A vertex within NULL_ISLAND_DEGREES of 0,0 in feed_lines' compact JSON.
_NEAR_ZERO = rb"-?[012](?:\.\d+)?(?:e-\d+)?"
NULL_ISLAND = re.compile(rb"\[" + _NEAR_ZERO + rb"," + _NEAR_ZERO + rb"\]")


class Store(Protocol):
    def list_keys(self, prefix: str = "") -> set[str]: ...
    def get(self, key: str) -> bytes | None: ...
    def put_file(self, key: str, path: Path) -> None: ...


def split_null_island(row: bytes) -> bytes:
    """A GeoJSONSeq line feature without its vertices near 0,0, split there
    into one feature per part of two or more vertices."""
    feature = json.loads(row)
    parts: list[list[list[float]]] = [[]]
    for lon, lat in feature["geometry"]["coordinates"]:
        if abs(lon) < NULL_ISLAND_DEGREES and abs(lat) < NULL_ISLAND_DEGREES:
            parts.append([])
        else:
            parts[-1].append([lon, lat])
    out = b""
    for part in parts:
        if len(part) >= 2:
            feature["geometry"]["coordinates"] = part
            out += json.dumps(feature, separators=(",", ":")).encode() + b"\n"
    return out


def relabel(lines: bytes, slug: str) -> bytes:
    """A site's gzipped GeoJSONSeq lines, uncompressed, with each feature's
    `f` the site's slug in place of its feed id, and split at vertices near
    0,0 (`split_null_island`)."""
    raw = gzip.decompress(lines)
    if not raw:
        return b""
    feed_id = json.loads(raw[: raw.index(b"\n")])["properties"]["f"]
    # feed_lines writes `f` first in `properties`, so the anchor is exact.
    raw = raw.replace(
        b'"properties":{"f":' + json.dumps(feed_id).encode(),
        b'"properties":{"f":' + json.dumps(slug).encode(),
    )
    if not NULL_ISLAND.search(raw):
        return raw
    return b"".join(
        split_null_island(row) if NULL_ISLAND.search(row) else row + b"\n"
        for row in raw.splitlines()
    )


def lines_slug(key: str) -> str:
    """The slug of a `_lines/<slug>.geojsonl.gz` key."""
    return key.removeprefix(LINES_PREFIX).removesuffix(LINES_SUFFIX)


def stored_lines(store: Store, keys: Sequence[str]) -> Iterator[bytes]:
    """Each key's lines relabeled to its slug, fetched in parallel, in order."""
    with ThreadPoolExecutor(max_workers=ROOT_UPLOAD_WORKERS) as pool:
        for key, body in zip(keys, pool.map(store.get, keys), strict=True):
            if body:
                yield relabel(body, lines_slug(key))


def tile(
    lines: Iterable[bytes], out: Path, command: Sequence[str] = TIPPECANOE
) -> None:
    """Write `out` from GeoJSONSeq `lines` piped into tippecanoe, with its
    temporary files beside `out`."""
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            [*command, f"--output={out}", f"--temporary-directory={out.parent}"],
            stdin=subprocess.PIPE,
            stderr=errors,
        )
        assert process.stdin
        try:
            for chunk in lines:
                process.stdin.write(chunk)
        finally:
            process.stdin.close()
            code = process.wait()
        if code:
            errors.seek(0)
            detail = errors.read()[-2000:].decode(errors="replace")
            raise RuntimeError(f"tippecanoe exited {code}: {detail}")


def publish_routes(
    store: Store, work: Path, command: Sequence[str] = TIPPECANOE
) -> dict[str, int | float]:
    """Tile every site's stored lines into ROUTES in `work` and upload it.
    Returns the site count, the bytes tiled and written, and the seconds
    taken. With no lines stored, nothing is tiled or uploaded."""
    keys = sorted(
        key for key in store.list_keys(LINES_PREFIX) if key.endswith(LINES_SUFFIX)
    )
    if not keys:
        log.warning("routes: no site lines stored, %s left as it is", ROUTES)
        return {"sites": 0}
    start = time.monotonic()
    read = 0

    def counted() -> Iterator[bytes]:
        nonlocal read
        for chunk in stored_lines(store, keys):
            read += len(chunk)
            yield chunk

    out = work / ROUTES.rsplit("/", 1)[-1]
    tile(counted(), out, command)
    store.put_file(ROUTES, out)
    stats = {
        "sites": len(keys),
        "lines_bytes": read,
        "pmtiles_bytes": out.stat().st_size,
        "seconds": round(time.monotonic() - start, 1),
    }
    log.info("routes: %s", stats)
    return stats
