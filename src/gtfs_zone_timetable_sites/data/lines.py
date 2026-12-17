"""Route lines: shapes and stop sequences simplified by Douglas-Peucker on a
local plane, parts that retrace a line dropped, Google encoded polylines, and
the feed's lines as GeoJSONSeq for the root globe with their bounding box. No
I/O."""

import json
import math
from collections.abc import Callable, Iterator, Sequence
from datetime import date
from itertools import pairwise

from gtfs_zone_timetable_sites.gtfs.reader import Feed

# Douglas-Peucker tolerance in metres: a floor, and for the system map a
# share of the map's extent with a higher floor.
ROUTE_TOLERANCE = 6.0
SYSTEM_TOLERANCE = 20.0
SYSTEM_SHARE = 1 / 5_000
# Decimal places kept: 5 is about 1 m.
DIGITS = 5
M_PER_DEG = 111_320.0

type Point = tuple[float, float]

# Within this many degrees of 0,0 there is only open sea, so a vertex there is
# a placeholder for a missing point: feeds use 0,0 and -1,-1.
NULL_ISLAND_DEGREES = 3
# Degrees a bounding box is rounded outward to: about 1 km.
BOX_DIGITS = 2


def kept(points: Sequence[Point], tolerance: float) -> list[bool]:
    """Which points Douglas-Peucker keeps, iterative so long rail shapes
    cannot hit recursion limits."""
    keep = [True] * len(points)
    if len(points) < 3:
        return keep
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (ax, ay), (bx, by) = points[first], points[last]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        worst, index = 0.0, -1
        for i in range(first + 1, last):
            px, py = points[i]
            if length == 0:
                distance = math.hypot(px - ax, py - ay)
            else:
                distance = abs(dy * (px - ax) - dx * (py - ay)) / length
            if distance > worst:
                worst, index = distance, i
        if worst > tolerance:
            keep[index] = True
            stack.append((first, index))
            stack.append((index, last))
    return keep


def simplify(points: Sequence[Point], tolerance: float) -> list[Point]:
    """Douglas-Peucker."""
    return [p for p, k in zip(points, kept(points, tolerance), strict=True) if k]


def shape_points(path: Sequence[Point]) -> list[bool]:
    """Which (lat, lon) points of a shape to read: Douglas-Peucker at
    ROUTE_TOLERANCE, the floor of every map's tolerance, on a local plane."""
    if not path:
        return []
    kx = math.cos(math.radians(path[0][0])) * M_PER_DEG
    return kept([(lon * kx, lat * M_PER_DEG) for lat, lon in path], ROUTE_TOLERANCE)


def tolerance(paths: Sequence[Sequence[Point]], floor: float, share: float) -> float:
    """`share` of the diagonal of the (lat, lon) paths' box in metres, at
    least `floor`."""
    lats = [lat for path in paths for lat, _ in path]
    lons = [lon for path in paths for _, lon in path]
    if not lats:
        return floor
    kx = math.cos(math.radians((min(lats) + max(lats)) / 2)) * M_PER_DEG
    diagonal = math.hypot(
        (max(lons) - min(lons)) * kx, (max(lats) - min(lats)) * M_PER_DEG
    )
    return max(floor, diagonal * share)


def cells(a: Point, b: Point, size: float) -> set[tuple[int, int]]:
    """Grid cells of `size` metres that points every half cell along a to b
    fall in."""
    n = max(1, math.ceil(math.dist(a, b) / (size / 2)))
    return {
        (
            math.floor((a[0] + (b[0] - a[0]) * i / n) / size),
            math.floor((a[1] + (b[1] - a[1]) * i / n) / size),
        )
        for i in range(n + 1)
    }


def undrawn(paths: Sequence[Sequence[Point]], size: float) -> list[list[Point]]:
    """Plane paths, longest first, cut to their runs of segments not already
    drawn: a segment is drawn when each cell along it holds an earlier one."""
    drawn: set[tuple[int, int]] = set()
    runs = []

    def length(path: Sequence[Point]) -> float:
        return sum(math.dist(a, b) for a, b in pairwise(path))

    for path in sorted(paths, key=length, reverse=True):
        if len(path) == 1:
            cell = cells(path[0], path[0], size)
            if not cell <= drawn:
                runs.append(list(path))
                drawn |= cell
            continue
        run: list[Point] = []
        for a, b in pairwise(path):
            along = cells(a, b, size)
            if along <= drawn:
                if len(run) > 1:
                    runs.append(run)
                run = []
                continue
            run = run or [a]
            run.append(b)
            drawn |= along
        if len(run) > 1:
            runs.append(run)
    return runs


def lines_of(paths: Sequence[Sequence[Point]], tol: float) -> list[tuple[Point, ...]]:
    """(lat, lon) paths to [lon, lat] lines: simplified in metres on a local
    plane, parts that retrace an earlier line dropped, rounded, repeats after
    rounding dropped."""
    if not paths:
        return []
    kx = math.cos(math.radians(paths[0][0][0])) * M_PER_DEG
    planes = [
        simplify([(lon * kx, lat * M_PER_DEG) for lat, lon in path], tol)
        for path in paths
    ]
    lines = []
    for run in undrawn(planes, 2 * tol):
        points = [(round(x / kx, DIGITS), round(y / M_PER_DEG, DIGITS)) for x, y in run]
        lines.append(
            tuple(p for i, p in enumerate(points) if i == 0 or p != points[i - 1])
        )
    return lines


def feed_lines(
    feed: Feed, routes: Sequence[tuple[str, str, date | None]], feed_id: str
) -> bytes:
    """GeoJSONSeq of the lines of `routes` ((route_id, RRGGBB, last service
    date) triples) over all of the feed's trips: each route's distinct shapes
    (`s` 1), then the distinct stop sequences of its trips without one (`s`
    0), as [lon, lat] at DIGITS places. Properties: `f` the feed id, `c` the
    #RRGGBB color, `z` the route's last service date as an integer YYYYMMDD
    when it has one. A line with fewer than two distinct points is left
    out."""
    trips_by_route: dict[str, list[str]] = {}
    for trip in feed.trips.values():
        trips_by_route.setdefault(trip.route_id, []).append(trip.trip_id)
    out = []
    for route_id, color, last in routes:
        properties: dict[str, str | int] = {"f": feed_id, "c": f"#{color}"}
        if last is not None:
            properties["z"] = last.year * 10_000 + last.month * 100 + last.day
        shape_ids: dict[str, None] = {}
        sequences: dict[tuple[str, ...], None] = {}
        for trip_id in trips_by_route.get(route_id, ()):
            shape_id = feed.trips[trip_id].shape_id
            if shape_id in feed.shapes:
                shape_ids[shape_id] = None
            else:
                stops = tuple(st.stop_id for st in feed.stop_times.get(trip_id, ()))
                sequences[stops] = None
        paths = [(feed.shapes[shape_id], 1) for shape_id in shape_ids]
        for sequence in sequences:
            points = (feed.stops.get(stop_id) for stop_id in sequence)
            path = tuple(
                (p.lat, p.lon)
                for p in points
                if p is not None and p.lat is not None and p.lon is not None
            )
            paths.append((path, 0))
        seen: set[tuple[Point, ...]] = set()
        for path, shaped in paths:
            line: list[Point] = []
            for lat, lon in path:
                point = (round(lon, DIGITS), round(lat, DIGITS))
                if not line or line[-1] != point:
                    line.append(point)
            key = tuple(line)
            if len(line) < 2 or key in seen:
                continue
            seen.add(key)
            feature = {
                "type": "Feature",
                "properties": {**properties, "s": shaped},
                "geometry": {"type": "LineString", "coordinates": line},
            }
            out.append(json.dumps(feature, separators=(",", ":")))
    return "".join(f"{line}\n" for line in out).encode()


def lines_kind(lines: bytes) -> str:
    """Of `feed_lines` output: "shapes" when a line comes from shapes.txt,
    "stops" when every line is stop-to-stop, "" with no line."""
    if not lines:
        return ""
    # feed_lines writes compact JSON, so a shape line holds `"s":1`.
    return "shapes" if b'"s":1' in lines else "stops"


def drawn_parts(coordinates: Sequence[Sequence[float]]) -> Iterator[list[list[float]]]:
    """A line's [lon, lat] vertices as the globe draws them: split at the
    vertices within NULL_ISLAND_DEGREES of 0,0, keeping the parts of two or
    more vertices."""
    part: list[list[float]] = []
    for lon, lat in coordinates:
        if abs(lon) < NULL_ISLAND_DEGREES and abs(lat) < NULL_ISLAND_DEGREES:
            if len(part) >= 2:
                yield part
            part = []
        else:
            part.append([lon, lat])
    if len(part) >= 2:
        yield part


def lines_box(lines: bytes) -> list[float] | None:
    """[west, south, east, north] of `feed_lines` output over `drawn_parts`,
    rounded outward to BOX_DIGITS; None with no drawn vertex. When the lines
    span less longitude across the antimeridian than across the prime
    meridian, west is greater than east and the box wraps."""
    west, east, south, north = math.inf, -math.inf, math.inf, -math.inf
    # The same extremes with longitudes in [0, 360), for a box that wraps.
    west360, east360 = math.inf, -math.inf
    for row in lines.splitlines():
        if not row:
            continue
        for part in drawn_parts(json.loads(row)["geometry"]["coordinates"]):
            for lon, lat in part:
                west, east = min(west, lon), max(east, lon)
                south, north = min(south, lat), max(north, lat)
                lon360 = lon % 360
                west360, east360 = min(west360, lon360), max(east360, lon360)
    if west > east:
        return None
    if east360 - west360 < east - west:
        west = west360 - 360 if west360 > 180 else west360
        east = east360 - 360 if east360 > 180 else east360
    return [
        box_edge(west, math.floor),
        box_edge(south, math.floor),
        box_edge(east, math.ceil),
        box_edge(north, math.ceil),
    ]


def box_edge(degrees: float, outward: Callable[[float], int]) -> float:
    """`degrees` rounded to BOX_DIGITS by `outward`, past the float error
    that would push an edge already on the grid one step further."""
    scale = 10**BOX_DIGITS
    return outward(round(degrees * scale, 6)) / scale


def polyline_value(value: int) -> str:
    value = ~(value << 1) if value < 0 else value << 1
    chars = []
    while value >= 0x20:
        chars.append(chr((0x20 | (value & 0x1F)) + 63))
        value >>= 5
    chars.append(chr(value + 63))
    return "".join(chars)


def polyline(points: Sequence[Point]) -> str:
    """(lat, lon) points as a Google encoded polyline, precision 5."""
    out = []
    last_lat = last_lon = 0
    for lat, lon in points:
        ilat, ilon = round(lat * 1e5), round(lon * 1e5)
        out.append(polyline_value(ilat - last_lat) + polyline_value(ilon - last_lon))
        last_lat, last_lon = ilat, ilon
    return "".join(out)
