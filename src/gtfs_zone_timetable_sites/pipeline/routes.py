"""The root globe's tiles: every built site's route lines, each piece drawn
once and tagged with every feed on it (`data/globe.py`), tiled by tippecanoe
at z0-z14, with the tag table beside them.

Both files are named by a hash of their content and uploaded immutable under
`globe/`; `globe.json` names the current pair and is the only object that
moves. The pair before it is kept so a page loaded before the switch still
reads its tiles; older pairs are deleted. The tags key a line to sites by
slug: slugs are pinned and are root.js's search.json `i`, so the tiles agree
with any search.json written after them.
"""

import gzip
import hashlib
import json
import logging
import subprocess
import tempfile
import time
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

from gtfs_zone_timetable_sites.config import GLOBE_WORKERS, ROOT_UPLOAD_WORKERS
from gtfs_zone_timetable_sites.data.globe import GlobeIndex, globe_lines
from gtfs_zone_timetable_sites.data.schema import data_file, data_path
from gtfs_zone_timetable_sites.pipeline.bucket import IMMUTABLE
from gtfs_zone_timetable_sites.pipeline.publish import LINES_PREFIX, lines_key

log = logging.getLogger(__name__)

LINES_SUFFIX = lines_key("").removeprefix(LINES_PREFIX)
GLOBE = data_path("globe.json")
GLOBE_DIR = "globe/"
TIPPECANOE = (
    "tippecanoe",
    "--layer=routes",
    # Past the last zoom a map reclips that zoom's whole tile for every view
    # tile it covers, which is slow when the tile holds a city's lines.
    "--maximum-zoom=14",
    # The cap is on gzipped bytes; lines gzip about 1.7 to 1 here, so this
    # keeps every tile under 500 KB once the browser has unpacked it.
    "--maximum-tile-bytes=200000",
    # Neighbouring pieces with one tag become one feature.
    "--coalesce",
    "--reorder",
    # Shortest pieces first: dropping by density takes pieces out of long
    # lines across the whole zoom level and leaves them dashed.
    "--drop-smallest-as-needed",
    "--extend-zooms-if-still-dropping",
    "--include=k",
    "--include=c",
    "--include=z",
    "--include=zs",
    "--include=o",
    "--force",
    "--quiet",
)


class Store(Protocol):
    def list_keys(self, prefix: str = "") -> set[str]: ...
    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, body: bytes, cache_control: str = ...) -> None: ...
    def put_file(self, key: str, path: Path, cache_control: str = ...) -> None: ...
    def delete(self, keys: set[str]) -> None: ...


def lines_slug(key: str) -> str:
    """The slug of a `_lines/<slug>.geojsonl.gz` key."""
    return key.removeprefix(LINES_PREFIX).removesuffix(LINES_SUFFIX)


def stored_lines(store: Store, keys: Sequence[str]) -> Iterator[tuple[str, bytes]]:
    """Each key's slug and uncompressed lines, fetched in parallel, in order."""
    with ThreadPoolExecutor(max_workers=ROOT_UPLOAD_WORKERS) as pool:
        for key, body in zip(keys, pool.map(store.get, keys), strict=True):
            if body:
                yield lines_slug(key), gzip.decompress(body)


def tile(
    lines: Iterable[bytes], out: Path, command: Sequence[str] = TIPPECANOE
) -> None:
    """Write `out` from GeoJSONSeq `lines` piped into tippecanoe, with its
    temporary files beside `out`."""
    with tempfile.TemporaryFile() as errors:
        # Run from out's directory with relative paths: tippecanoe writes its
        # arguments into the metadata, and the content hash must not see a
        # temporary directory's name.
        process = subprocess.Popen(
            [*command, f"--output={out.name}", "--temporary-directory=."],
            stdin=subprocess.PIPE,
            stderr=errors,
            cwd=out.parent,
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


@dataclass(frozen=True)
class GlobeFiles:
    """A built pair: the tiles on disk, the tag table, and their paths from
    `_data/v<DATA_SCHEMA>/`."""

    tiles: Path
    tags: bytes
    tiles_path: str
    tags_path: str
    stats: dict[str, int]

    def pointer(self) -> bytes:
        """globe.json naming this pair."""
        return data_file("globe", tiles=self.tiles_path, tags=self.tags_path)


def build_globe(
    feeds: Iterable[tuple[str, bytes]],
    work: Path,
    command: Sequence[str] = TIPPECANOE,
    workers: int = GLOBE_WORKERS,
) -> GlobeFiles:
    """Tile `feeds` ((slug, `feed_lines` output) pairs) into `work` and name
    the pair by a hash of both."""
    index = GlobeIndex()
    today = int(date.today().strftime("%Y%m%d"))
    stats = {"sites": 0, "lines_bytes": 0, "pieces": 0}

    def counted() -> Iterator[tuple[str, bytes]]:
        for slug, lines in feeds:
            stats["sites"] += 1
            stats["lines_bytes"] += len(lines)
            yield slug, lines

    def pieces() -> Iterator[bytes]:
        for row in globe_lines(counted(), index, workers, today):
            stats["pieces"] += 1
            yield row

    out = work / "routes.pmtiles"
    tile(pieces(), out, command)
    tags = index.data()
    digest = hashlib.sha256(tags)
    with out.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    name = digest.hexdigest()[:16]
    stats |= {
        "tags": len(index.tags),
        "tags_bytes": len(tags),
        "pmtiles_bytes": out.stat().st_size,
    }
    return GlobeFiles(
        out,
        tags,
        f"{GLOBE_DIR}routes-{name}.pmtiles",
        f"{GLOBE_DIR}tags-{name}.json",
        stats,
    )


def pointed(doc: bytes | None) -> set[str]:
    """The paths a globe.json names, none without one."""
    if not doc:
        return set()
    value = json.loads(doc)
    return {value["tiles"], value["tags"]}


def publish_routes(
    store: Store, work: Path, command: Sequence[str] = TIPPECANOE
) -> dict[str, int | float | str]:
    """Build the globe's tiles from every site's stored lines, upload the
    pair, point globe.json at it, and delete pairs older than the one it
    replaces. Returns counts, the seconds taken and the tiles' path. With no
    lines stored, nothing is tiled or uploaded."""
    keys = sorted(
        key for key in store.list_keys(LINES_PREFIX) if key.endswith(LINES_SUFFIX)
    )
    if not keys:
        log.warning("routes: no site lines stored, %s left as it is", GLOBE)
        return {"sites": 0}
    start = time.monotonic()
    files = build_globe(stored_lines(store, keys), work, command)
    previous = pointed(store.get(GLOBE))
    current = {files.tiles_path, files.tags_path}
    if previous != current:
        store.put_file(
            data_path(files.tiles_path), files.tiles, cache_control=IMMUTABLE
        )
        store.put(data_path(files.tags_path), files.tags, cache_control=IMMUTABLE)
        store.put(GLOBE, files.pointer())
    keep = {data_path(path) for path in current | previous}
    store.delete(store.list_keys(data_path(GLOBE_DIR)) - keep)
    stats = files.stats | {
        "seconds": round(time.monotonic() - start, 1),
        "tiles": files.tiles_path,
        "changed": int(previous != current),
    }
    log.info("routes: %s", stats)
    return stats
