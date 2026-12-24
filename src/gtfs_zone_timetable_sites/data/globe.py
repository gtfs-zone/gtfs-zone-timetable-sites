"""The root globe's lines, each piece drawn once: every feed's lines from
`feed_lines` projected to Web Mercator, simplified, cut into blocks, and in
each block drawn in order while a part that runs along a piece already drawn
is dropped and its feed tagged onto that piece. No I/O.

A piece's tag is its parts: one per feed and `s` on it, each with the latest
`z` of that feed's lines there (NO_DATE for a route with none) and the paint
order `o` and color of the topmost, the first the line that drew the piece.
A piece has the order and color of its topmost part. `GlobeIndex` numbers
each distinct set of (feed, s, z), the `k` the tiles carry, and writes the
table the globe reads them back from.

Lines are drawn shape lines before stop lines, then feeds with the smallest
box first, so a corridor takes the geometry of a feed's own shapes over a
stop-to-stop guess, and of a local feed over one that crosses the country;
within a feed, topmost route first, then longest line.
"""

import json
import math
import multiprocessing
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Executor, Future, ProcessPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import pairwise, repeat
from typing import NamedTuple

import numpy as np

from gtfs_zone_timetable_sites.data.lines import DIGITS, drawn_parts, kept
from gtfs_zone_timetable_sites.data.schema import data_file

EARTH_M = 6_378_137.0
MAX_LAT = 85.051_128_78
# Web Mercator metres, so lines merge and simplify as the tiles show them.
SIMPLIFY_M = 10.0
# A cell's neighbours reach up to about three cells: kept well under the 80 m
# between parallel city streets, so one street never stands in for the next.
CELL_M = 8.0
STEP_M = CELL_M / 2
# Samples a line must run along drawn pieces before it is dropped there
# (100 m): shorter runs are where it crosses or briefly touches another line.
MIN_RUN = round(100 / STEP_M)
BLOCK_M = 250_000.0
NO_DATE = 99_999_999

type Point = tuple[float, float]


class Part(NamedTuple):
    feed: str
    s: int
    z: int
    c: str
    o: int = 0


type Tag = tuple[Part, ...]


@lru_cache(maxsize=65_536)
def combine(a: Tag, b: Tag) -> Tag:
    """`a` with `b`'s parts added: one per (feed, s), the latest z, the
    order and color of the topmost, of two in one order the first."""
    out = {(p.feed, p.s): p for p in a}
    for p in b:
        key = (p.feed, p.s)
        q = out.get(key)
        if q is None:
            out[key] = p
        else:
            top = p if p.o > q.o else q
            out[key] = top._replace(z=max(p.z, q.z))
    return tuple(out.values())


def topmost(tag: Tag) -> Part:
    """The part a piece is drawn as. Shape parts go before stop parts, which
    the globe hides by default."""
    return max(tag, key=lambda p: (p.s, p.o))


def mercator(lon_lat: np.ndarray) -> np.ndarray:
    lat = np.radians(np.clip(lon_lat[:, 1], -MAX_LAT, MAX_LAT))
    return np.column_stack(
        (
            EARTH_M * np.radians(lon_lat[:, 0]),
            EARTH_M * np.log(np.tan(np.pi / 4 + lat / 2)),
        )
    )


def lon_lat(path: np.ndarray) -> list[list[float]]:
    lon = np.degrees(path[:, 0] / EARTH_M)
    lat = np.degrees(2 * np.arctan(np.exp(path[:, 1] / EARTH_M)) - np.pi / 2)
    return np.round(np.column_stack((lon, lat)), DIGITS).tolist()


def length(path: np.ndarray) -> float:
    return float(np.hypot(*np.diff(path, axis=0).T).sum())


def segment_keys(lon_lat: np.ndarray) -> list[int]:
    """A key per segment of a [lon, lat] path, the same either way along."""
    q = np.round(lon_lat * 10**DIGITS).astype(np.int64)
    vertex = (q[:, 0] + 180 * 10**DIGITS) << 25 | (q[:, 1] + 90 * 10**DIGITS)
    lo = np.minimum(vertex[:-1], vertex[1:]).tolist()
    hi = np.maximum(vertex[:-1], vertex[1:]).tolist()
    return [a << 51 | b for a, b in zip(lo, hi, strict=True)]


def feed_paths(lines: bytes, slug: str, today: int = 0) -> list[tuple[np.ndarray, Tag]]:
    """`feed_lines` output as simplified Mercator paths and their tags, split
    at vertices near 0,0 (`drawn_parts`), topmost then longest first, without the
    segments an earlier line with the same `s` already has. That line's tag
    takes the dropped line's part, so its z is the latest of either. A line
    last run before `today` (YYYYMMDD) has order 0, under every other: the
    globe hides it by default, so it must not color a piece it shares."""
    rows = []
    for row in lines.splitlines():
        if not row:
            continue
        feature = json.loads(row)
        props = feature["properties"]
        z = props.get("z", NO_DATE)
        # A site not rebuilt since lines have an order has none.
        order = props.get("o", 0) if z >= today else 0
        part = Part(slug, int(props.get("s", 0)), z, props["c"], order)
        for drawn in drawn_parts(feature["geometry"]["coordinates"]):
            rows.append((np.array(drawn, dtype=np.float64), part))
    # Topmost first: a dropped line's part goes on the whole of the line that
    # has its segments, so one above it would color it past where they share.
    rows.sort(key=lambda row: (-row[1].o, -len(row[0])))
    seen: dict[int, dict[int, int]] = {}
    tags: list[Tag] = []
    kept_runs: list[tuple[np.ndarray, int]] = []
    for index, (drawn, part) in enumerate(rows):
        tags.append((part,))
        keys = segment_keys(drawn)
        had = seen.setdefault(part.s, {})
        carriers = [had.get(key, -1) for key in keys]
        new = np.array(carriers) < 0
        for carrier in set(carriers) - {-1}:
            tags[carrier] = combine(tags[carrier], (part,))
        for key in keys:
            had.setdefault(key, index)
        for a, b in runs(new):
            path = mercator(drawn[a : b + 2])
            path = path[np.array(kept(path.tolist(), SIMPLIFY_M))]
            keep = np.concatenate(([True], np.any(np.diff(path, axis=0) != 0, axis=1)))
            path = path[keep]
            if len(path) > 1:
                kept_runs.append((path, index))
    return [(path, tags[index]) for path, index in kept_runs]


def cut(path: np.ndarray, size: float) -> Iterator[tuple[tuple[int, int], np.ndarray]]:
    """`path` cut where it crosses the lines of a grid of `size`, each run
    with its grid square."""
    squares = np.floor(path / size).astype(np.int64)
    if (squares == squares[0]).all():
        yield (int(squares[0, 0]), int(squares[0, 1])), path
        return

    def square(p: Point) -> tuple[int, int]:
        return math.floor(p[0] / size), math.floor(p[1] / size)

    points: list[Point] = [tuple(p) for p in path.tolist()]
    current = [points[0]]
    at: tuple[int, int] | None = None
    for a, b in pairwise(points):
        ts = [0.0, 1.0]
        for axis in (0, 1):
            lo, hi = sorted((a[axis], b[axis]))
            for k in range(math.floor(lo / size) + 1, math.floor(hi / size) + 1):
                ts.append((k * size - a[axis]) / (b[axis] - a[axis]))
        ts.sort()

        def point(t: float, a: Point = a, b: Point = b) -> Point:
            return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t

        for t0, t1 in pairwise(ts):
            if t1 <= t0:
                continue
            here = square(point((t0 + t1) / 2))
            if at is None:
                at = here
            elif here != at:
                if len(current) > 1:
                    yield at, np.array(current)
                current, at = [point(t0)], here
            current.append(point(t1) if t1 < 1 else b)
    if at is not None and len(current) > 1:
        yield at, np.array(current)


def sample(path: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Points every STEP_M or less along an (n, 2) path, and the indexes of
    its vertices among them."""
    seg = np.diff(path, axis=0)
    steps = np.maximum(1, np.ceil(np.hypot(seg[:, 0], seg[:, 1]) / STEP_M)).astype(
        np.int64
    )
    vertices = np.concatenate(([0], np.cumsum(steps)))
    of = np.repeat(np.arange(len(steps)), steps)
    t = (np.arange(vertices[-1]) - vertices[of]) / steps[of]
    points = np.concatenate((path[of] + seg[of] * t[:, None], path[-1:]))
    return points, vertices


def span(points: np.ndarray, vertices: np.ndarray, i: int, j: int) -> np.ndarray:
    """The path from sample i to sample j: its ends and the vertices between."""
    inner = vertices[
        np.searchsorted(vertices, i, "right") : np.searchsorted(vertices, j)
    ]
    return points[np.concatenate(([i], inner, [j]))]


_OFFSET = 1 << 21
_WIDTH = 1 << 22
_AROUND = tuple(dx * _WIDTH + dy for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)
_INDEX_BITS = 24
_INDEX_MASK = (1 << _INDEX_BITS) - 1


def cells(points: np.ndarray) -> np.ndarray:
    ij = np.floor(points / CELL_M).astype(np.int64) + _OFFSET
    return ij[:, 0] * _WIDTH + ij[:, 1]


def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """(first, last) of each run of True in `mask`."""
    edges = np.diff(np.concatenate(([0], mask.astype(np.int8), [0])))
    return list(
        zip(
            np.flatnonzero(edges == 1).tolist(),
            (np.flatnonzero(edges == -1) - 1).tolist(),
            strict=True,
        )
    )


@dataclass
class Piece:
    path: np.ndarray
    tag: Tag
    # (first sample, last sample, tag) of lines dropped along it.
    along: list[tuple[int, int, Tag]] = field(default_factory=list)


@dataclass
class Block:
    """One grid square's pieces, drawn in the order `add` is called."""

    pieces: list[Piece] = field(default_factory=list)
    # A cell's first sample of a piece, as piece << _INDEX_BITS | sample.
    drawn: dict[int, int] = field(default_factory=dict)

    def owners(self, keys: np.ndarray) -> np.ndarray:
        """Per cell, a drawn sample in it or else in a cell around it; -1
        with none."""
        get = self.drawn.get

        def look(keys: np.ndarray) -> np.ndarray:
            listed = keys.tolist()
            return np.fromiter(map(get, listed, repeat(-1)), np.int64, len(listed))

        found = look(keys)
        missing = np.flatnonzero(found < 0)
        for d in _AROUND:
            if not missing.size:
                break
            near = look(keys[missing] + d)
            hit = near >= 0
            found[missing[hit]] = near[hit]
            missing = missing[~hit]
        return found

    def add(self, path: np.ndarray, tag: Tag) -> None:
        """Draw `path` but its runs of MIN_RUN samples or more within a cell
        of drawn pieces, whose tags take `tag` along those runs. A stretch of
        fewer than MIN_RUN samples between such runs or past the last one at
        either end is dropped with them."""
        points, vertices = sample(path)
        owners = self.owners(cells(points))
        n = len(points)
        dropped: list[list[int]] = []
        for a, b in runs(owners >= 0):
            if b - a + 1 < MIN_RUN and not (a == 0 and b == n - 1):
                continue
            if dropped and a - dropped[-1][1] - 1 < MIN_RUN:
                dropped[-1][1] = b
            else:
                dropped.append([a, b])
        if dropped:
            if dropped[0][0] < MIN_RUN:
                dropped[0][0] = 0
            if n - 1 - dropped[-1][1] < MIN_RUN:
                dropped[-1][1] = n - 1
        cursor = 0
        for a, b in dropped:
            if a > cursor:
                self.draw(span(points, vertices, max(cursor - 1, 0), a), tag)
            cursor = b + 1
        if cursor < n:
            self.draw(span(points, vertices, max(cursor - 1, 0), n - 1), tag)
        for a, b in dropped:
            refs = owners[a : b + 1]
            refs = refs[refs >= 0]
            pieces = refs >> _INDEX_BITS
            at = refs & _INDEX_MASK
            for piece in np.unique(pieces).tolist():
                mine = at[pieces == piece]
                self.pieces[piece].along.append((int(mine.min()), int(mine.max()), tag))

    def draw(self, path: np.ndarray, tag: Tag) -> None:
        keep = np.concatenate(([True], np.any(np.diff(path, axis=0) != 0, axis=1)))
        path = path[keep]
        if len(path) < 2:
            return
        index = len(self.pieces)
        self.pieces.append(Piece(path, tag))
        keys = cells(sample(path)[0]).tolist()
        put = self.drawn.setdefault
        base = index << _INDEX_BITS
        for k, key in enumerate(keys):
            put(key, base | k)

    def lines(self) -> Iterator[tuple[np.ndarray, Tag]]:
        """Each piece, cut where the feeds along it change."""
        for piece in self.pieces:
            if not piece.along:
                yield piece.path, piece.tag
                continue
            points, vertices = sample(piece.path)
            for x, y, tag in smooth(tag_runs(piece, len(points) - 1)):
                yield span(points, vertices, x, y), tag


def merged(spans: list[tuple[int, int]]) -> Iterator[tuple[int, int]]:
    """The union of sample spans, as spans."""
    spans.sort()
    lo, hi = spans[0]
    for a, b in spans[1:]:
        if a > hi:
            yield lo, hi
            lo = a
        hi = max(hi, b)
    yield lo, hi


def tag_runs(piece: Piece, last: int) -> list[list]:
    """[first, last, tag] runs of a piece's samples 0 to `last`: its own tag
    with the parts of the lines dropped along each run. A feed and `s` along
    the piece has its latest z along all of it, and in each run the order and
    color of its topmost line there."""
    latest: dict[tuple[str, int], int] = {}
    spans: dict[Part, list[tuple[int, int]]] = {}
    for lo, hi, tag in piece.along:
        if lo == hi:
            lo, hi = max(lo - 1, 0), min(hi + 1, last)
        for p in tag:
            key = (p.feed, p.s)
            latest[key] = max(p.z, latest.get(key, 0))
            spans.setdefault(p._replace(z=0), []).append((lo, hi))
    order = list(spans)
    parts = [p._replace(z=latest[p.feed, p.s]) for p in order]
    starts: dict[int, list[int]] = {}
    ends: dict[int, list[int]] = {}
    for i, key in enumerate(order):
        for lo, hi in merged(spans[key]):
            starts.setdefault(lo, []).append(i)
            ends.setdefault(hi, []).append(i)
    cuts = sorted({0, last, *starts, *ends})
    active: set[int] = set()
    tags: dict[tuple[int, ...], Tag] = {}
    runs = []
    for x, y in pairwise(cuts):
        active.difference_update(ends.get(x, ()))
        active.update(starts.get(x, ()))
        on = tuple(sorted(active))
        tag = tags.get(on)
        if tag is None:
            tag = tags[on] = combine(piece.tag, tuple(parts[i] for i in on))
        runs.append([x, y, tag])
    return runs


def absorb(tag: Tag, short: Tag) -> Tag:
    """`tag` with the parts of a short run joined to it, which leave its
    order and color as they are."""
    return combine(tag, tuple(p._replace(o=0) for p in short))


def smooth(runs: list[list]) -> list[list]:
    """Sample runs [first, last, tag] with neighbours of one tag joined and a
    run shorter than MIN_RUN joined to the one before it (the first to the
    one after it) with both tags (`absorb`)."""
    out: list[list] = []
    for run in runs:
        if out and out[-1][2] == run[2]:
            out[-1][1] = run[1]
        elif out and run[1] - run[0] < MIN_RUN:
            out[-1] = [out[-1][0], run[1], absorb(out[-1][2], run[2])]
        else:
            out.append(list(run))
    if len(out) > 1 and out[0][1] - out[0][0] < MIN_RUN:
        first = out.pop(0)
        out[0] = [first[0], out[0][1], absorb(out[0][2], first[2])]
    joined: list[list] = []
    for run in out:
        if joined and joined[-1][2] == run[2]:
            joined[-1][1] = run[1]
        else:
            joined.append(run)
    return joined


type Item = tuple[tuple, np.ndarray, Tag]


def feed_items(
    slug: str, lines: bytes, today: int = 0
) -> list[tuple[tuple[int, int], Item]]:
    """A feed's paths cut into blocks, each with its block and the order it
    is drawn in."""
    paths = feed_paths(lines, slug, today)
    if not paths:
        return []
    every = np.concatenate([path for path, _ in paths])
    width, height = every.max(axis=0) - every.min(axis=0)
    area = float(width * height)
    out = []
    for path, tag in paths:
        order = (-tag[0].s, area, slug, -tag[0].o, -length(path))
        for square, run in cut(path, BLOCK_M):
            out.append((square, (order, run, tag)))
    return out


def draw_block(items: list[Item]) -> list[tuple[np.ndarray, Tag]]:
    """A block's lines, each piece drawn once."""
    items.sort(key=lambda item: item[0])
    block = Block()
    for _, path, tag in items:
        block.add(path, tag)
    return list(block.lines())


def _feed_items(args: tuple[str, bytes, int]) -> list[tuple[tuple[int, int], Item]]:
    return feed_items(*args)


def in_order[T, R](
    pool: Executor | None, fn: Callable[[T], R], args: Iterable[T], ahead: int
) -> Iterator[R]:
    """`fn` over `args` in `pool`, at most `ahead` at a time, in order."""
    if pool is None:
        yield from map(fn, args)
        return
    pending: deque[Future[R]] = deque()
    for arg in args:
        pending.append(pool.submit(fn, arg))
        if len(pending) >= ahead:
            yield pending.popleft().result()
    while pending:
        yield pending.popleft().result()


@dataclass
class GlobeIndex:
    """The tags of the tiles' lines without their colors, numbered as they
    are first seen."""

    feeds: dict[str, int] = field(default_factory=dict)
    parts: dict[tuple[str, int, int], int] = field(default_factory=dict)
    tags: dict[tuple[int, ...], int] = field(default_factory=dict)
    # Per tag, each part's highest order on any piece with it.
    orders: list[dict[int, int]] = field(default_factory=list)

    def key(self, tag: Tag) -> int:
        ids: dict[int, int] = {}
        for part in tag:
            key = (part.feed, part.s, part.z)
            if key not in self.parts:
                self.feeds.setdefault(part.feed, len(self.feeds))
                self.parts[key] = len(self.parts)
            ids[self.parts[key]] = part.o
        k = self.tags.setdefault(tuple(sorted(ids)), len(self.tags))
        if k == len(self.orders):
            self.orders.append(ids)
        else:
            had = self.orders[k]
            for i, o in ids.items():
                had[i] = max(had[i], o)
        return k

    def feature(self, path: np.ndarray, tag: Tag) -> bytes:
        """A GeoJSONSeq line for tippecanoe: `k` the tag's number, `c` and
        `o` the topmost part's color and paint order (no `o` for 0), `z` the
        latest date of any part and `zs` of any shape part (none without one),
        so the globe can filter before it has the index."""
        top = topmost(tag)
        props: dict[str, int | str] = {
            "k": self.key(tag),
            "c": top.c,
            "z": max(p.z for p in tag),
        }
        if top.o:
            props["o"] = top.o
        shapes = [p.z for p in tag if p.s]
        if shapes:
            props["zs"] = max(shapes)
        feature = {
            "type": "Feature",
            "properties": props,
            "geometry": {"type": "LineString", "coordinates": lon_lat(path)},
        }
        return json.dumps(feature, separators=(",", ":")).encode() + b"\n"

    def data(self) -> bytes:
        """The tag table the globe reads (GlobeTagsDoc in schema/site-data.ts):
        `feeds` slugs, `parts` [feed, s, z] with z null for NO_DATE, `tags`
        part numbers per `k`, topmost first."""
        return data_file(
            "globe-tags",
            feeds=list(self.feeds),
            parts=[
                [self.feeds[feed], s, None if z == NO_DATE else z]
                for feed, s, z in self.parts
            ],
            tags=[sorted(ids, key=lambda i: (-ids[i], i)) for ids in self.orders],
        )


def globe_lines(
    feeds: Iterable[tuple[str, bytes]],
    index: GlobeIndex,
    workers: int = 1,
    today: int = 0,
) -> Iterator[bytes]:
    """GeoJSONSeq of every feed's lines, each piece drawn once and numbered
    in `index`, the same for any number of `workers` processes; lines last run
    before `today` (YYYYMMDD) go under the others."""
    with ExitStack() as stack:
        pool = None
        if workers > 1:
            context = multiprocessing.get_context("spawn")
            pool = stack.enter_context(ProcessPoolExecutor(workers, mp_context=context))
        blocks: dict[tuple[int, int], list[Item]] = {}
        dated = ((slug, lines, today) for slug, lines in feeds)
        for items in in_order(pool, _feed_items, dated, 2 * workers):
            for square, item in items:
                blocks.setdefault(square, []).append(item)
        squares = sorted(blocks)
        args = (blocks.pop(square) for square in squares)
        for lines in in_order(pool, draw_block, args, 2 * workers):
            for path, tag in lines:
                yield index.feature(path, tag)
