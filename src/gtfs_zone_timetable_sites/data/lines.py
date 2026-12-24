"""Route lines: shapes and stop sequences simplified by Douglas-Peucker on a
local plane, parts that retrace a line dropped, spike vertices dropped from
shapes, shapes that only join their stops and those of flights told apart,
Google encoded polylines, and the feed's lines as GeoJSONSeq for the root
globe with their bounding box. No I/O."""

import json
import math
from collections.abc import Callable, Iterator, Sequence
from datetime import date
from itertools import pairwise

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from gtfs_zone_timetable_sites.route_sort import route_sort_key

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

# A shape vertex is a spike, a typo rather than a place the vehicle goes,
# when it is over SPIKE_METRES from both neighbours and over SPIKE_RATIO
# times the distance between them.
SPIKE_METRES = 2_000.0
SPIKE_RATIO = 10.0
# A shape never further than this from the lines through its trips' stops
# draws nothing the stops do not.
STOP_SHAPE_METRES = 20.0
# Grid cell for looking up stop segments near a point: at least 4/3 of
# STOP_SHAPE_METRES, so the cells around a point's cell hold every segment
# within reach (segments are filed every half cell along their length), and
# larger for long stop lines, so a coach route is filed in about
# STOP_GRID_CELLS cells rather than one every 100 m across a continent.
STOP_GRID_METRES = 100.0
STOP_GRID_CELLS = 500
# A part of a shape segment this short is close enough when both its ends are.
STOP_SHAPE_STEP = 1.0
# Route types whose real path is a straight line between stops: ferry, aerial
# lift, funicular, and the extended water, aerial and funicular ranges.
STRAIGHT_ROUTE_TYPES = frozenset({4, 6, 7})
STRAIGHT_ROUTE_RANGES = ((1000, 1100), (1200, 1500))
# The extended air range. A schedule cannot know the path a flight takes, so
# its shape is only a drawn line between airports.
AIR_ROUTE_RANGE = (1100, 1200)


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


def metres(a: Point, b: Point) -> float:
    """Ground distance between (lat, lon) points on an equirectangular plane
    at their mean latitude, the short way around in longitude."""
    dlon = (b[1] - a[1] + 180) % 360 - 180
    kx = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dlon * kx, b[0] - a[0]) * M_PER_DEG


def spike_free(path: Sequence[Point]) -> list[bool]:
    """Which (lat, lon) points of a shape are not spikes, each judged against
    the last point kept and the next one, so a spike right after another is
    judged from the point before both."""
    keep = [True] * len(path)
    # Points whose latitude and longitude differences sum to no more than
    # this are under SPIKE_METRES apart: no trigonometry for nearly every
    # vertex.
    close = SPIKE_METRES / M_PER_DEG
    last = 0
    for i in range(1, len(path) - 1):
        a, p, b = path[last], path[i], path[i + 1]
        if abs(p[0] - b[0]) + abs(p[1] - b[1]) <= close:
            last = i
            continue
        out, back = metres(a, p), metres(p, b)
        if out > SPIKE_METRES and back > SPIKE_METRES:
            across = SPIKE_RATIO * metres(a, b)
            if out > across and back > across:
                keep[i] = False
                continue
        last = i
    return keep


def straight_route_type(route_type: int) -> bool:
    return route_type in STRAIGHT_ROUTE_TYPES or any(
        low <= route_type < high for low, high in STRAIGHT_ROUTE_RANGES
    )


def air_route_type(route_type: int) -> bool:
    low, high = AIR_ROUTE_RANGE
    return low <= route_type < high


type Segment = tuple[float, float, float, float]


def segment_distance(x: float, y: float, segment: Segment) -> float:
    ax, ay, bx, by = segment
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else ((x - ax) * dx + (y - ay) * dy) / length2
    t = min(1.0, max(0.0, t))
    return math.hypot(x - ax - t * dx, y - ay - t * dy)


def along_stops(
    shape: Sequence[Point],
    stop_paths: Sequence[Sequence[Point]],
    reach: float = STOP_SHAPE_METRES,
) -> bool:
    """Whether every point of the (lat, lon) shape, its vertices and the
    segments between them, is within `reach` metres of a line through
    consecutive stops of one of `stop_paths`, on a plane at the shape's mean
    latitude. False without a stop."""
    if not shape or not any(stop_paths):
        return False
    lats = [lat for lat, _ in shape]
    kx = math.cos(math.radians((min(lats) + max(lats)) / 2)) * M_PER_DEG
    distinct: dict[Segment, None] = {}
    for path in stop_paths:
        plane = [(lon * kx, lat * M_PER_DEG) for lat, lon in path]
        if len(plane) == 1:
            plane.append(plane[0])
        distinct.update(((*a, *b), None) for a, b in pairwise(plane))
    segments = list(distinct)
    length = sum(math.hypot(bx - ax, by - ay) for ax, ay, bx, by in segments)
    size = max(STOP_GRID_METRES, length / STOP_GRID_CELLS)
    grid: dict[tuple[int, int], list[int]] = {}
    for index, (ax, ay, bx, by) in enumerate(segments):
        for cell in cells((ax, ay), (bx, by), size):
            grid.setdefault(cell, []).append(index)

    def near(x: float, y: float) -> set[int]:
        cx, cy = math.floor(x / size), math.floor(y / size)
        return {
            index
            for i in (cx - 1, cx, cx + 1)
            for j in (cy - 1, cy, cy + 1)
            for index in grid.get((i, j), ())
            if segment_distance(x, y, segments[index]) <= reach
        }

    def covered(a: Point, b: Point, near_a: set[int], near_b: set[int]) -> bool:
        # The distance to one segment is convex along a to b, so a segment
        # near both ends is near every point between them.
        if near_a & near_b or math.dist(a, b) <= STOP_SHAPE_STEP:
            return True
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        near_mid = near(*mid)
        return bool(near_mid) and (
            covered(a, mid, near_a, near_mid) and covered(mid, b, near_mid, near_b)
        )

    points = [(lon * kx, lat * M_PER_DEG) for lat, lon in shape]
    current = near(*points[0])
    if not current:
        return False
    for a, b in pairwise(points):
        shared = {i for i in current if segment_distance(*b, segments[i]) <= reach}
        if shared:
            current = shared
            continue
        near_b = near(*b)
        if not near_b or not covered(a, b, current, near_b):
            return False
        current = near_b
    return True


class ShapeReader:
    """Reads a feed's shapes for site data: spikes dropped (counted in
    `spikes`), each shape judged whole against its trips' stops (the ids of
    those that only join them, and of every shape only flights use, in
    `stop_shapes`) and thinned by `shape_points`. `start` is the reader's
    shape filter factory."""

    def __init__(self) -> None:
        self.spikes = 0
        self.stop_shapes: set[str] = set()
        self.stop_paths: dict[str, list[tuple[Point, ...]]] = {}
        self.exempt: set[str] = set()
        self.air: set[str] = set()

    def start(self, feed: Feed) -> Callable[[str, Sequence[Point]], list[bool]]:
        sequences: dict[str, dict[tuple[str, ...], None]] = {}
        ground: set[str] = set()
        for trip in feed.trips.values():
            if not trip.shape_id:
                continue
            route = feed.routes.get(trip.route_id)
            if route is not None and straight_route_type(route.route_type):
                self.exempt.add(trip.shape_id)
            if route is not None and air_route_type(route.route_type):
                self.air.add(trip.shape_id)
            else:
                ground.add(trip.shape_id)
            stops = tuple(st.stop_id for st in feed.stop_times.get(trip.trip_id, ()))
            sequences.setdefault(trip.shape_id, {})[stops] = None
        self.air -= ground
        for shape_id, seen in sequences.items():
            if shape_id in self.exempt or shape_id in self.air:
                continue
            self.stop_paths[shape_id] = [
                tuple(
                    (p.lat, p.lon)
                    for stop_id in sequence
                    if (p := feed.stops.get(stop_id)) is not None
                    and p.lat is not None
                    and p.lon is not None
                )
                for sequence in seen
            ]
        return self.read

    def read(self, shape_id: str, path: Sequence[Point]) -> list[bool]:
        """Which points of the shape to keep. A shape whose rows are split
        across shapes.txt comes once per run and once more, already thinned,
        when all are read; the last judgement holds."""
        keep = spike_free(path)
        self.spikes += keep.count(False)
        points = [p for p, k in zip(path, keep, strict=True) if k]
        if shape_id in self.air or along_stops(
            points, self.stop_paths.get(shape_id, ())
        ):
            self.stop_shapes.add(shape_id)
        else:
            self.stop_shapes.discard(shape_id)
        thin = iter(shape_points(points))
        return [k and next(thin) for k in keep]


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
    (`s` 1, or 0 for one in `feed.stop_shapes`), then the distinct stop
    sequences of its trips without one (`s` 0), as [lon, lat] at DIGITS
    places. Properties: `f` the feed id, `c` the #RRGGBB color, `z` the
    route's last service date as an integer YYYYMMDD when it has one, `o` the
    route's paint order (`route_sort_key`). A line with fewer than two
    distinct points is left out."""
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
        paths = [
            (feed.shapes[shape_id], 0 if shape_id in feed.stop_shapes else 1)
            for shape_id in shape_ids
        ]
        for sequence in sequences:
            points = (feed.stops.get(stop_id) for stop_id in sequence)
            path = tuple(
                (p.lat, p.lon)
                for p in points
                if p is not None and p.lat is not None and p.lon is not None
            )
            paths.append((path, 0))
        seen: set[tuple[Point, ...]] = set()
        drawn: list[tuple[list[Point], int]] = []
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
            drawn.append((line, shaped))
        properties["o"] = route_sort_key(feed.routes[route_id].route_type, len(drawn))
        for line, shaped in drawn:
            feature = {
                "type": "Feature",
                "properties": {**properties, "s": shaped},
                "geometry": {"type": "LineString", "coordinates": line},
            }
            out.append(json.dumps(feature, separators=(",", ":")))
    return "".join(f"{line}\n" for line in out).encode()


def lines_kind(lines: bytes) -> str:
    """Of `feed_lines` output: "shapes" when a line comes from shapes.txt and
    goes beyond its stops, "stops" when every line is stop-to-stop, "" with
    no line."""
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
