"""Stage `raw`: the bus patterns of routes touching the bbox on one date.

A pattern is one route's trips with the same stop sequence (after the
MAX_KMH stop filter) and direction_id, drawn along their most used shape.
Patterns under `share` of their direction's trips are dropped.
"""

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date

from markupsafe import escape

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from gtfs_zone_timetable_sites.gtfs.service import active_services
from sandbox.maps.geo import Bbox, Box, Frame, Xy, bounds
from sandbox.maps.params import Param
from sandbox.maps.stages import Issue, Key, Result, Stage, dot_swatch, line_swatch

# A stop reached and left faster than this is misplaced.
MAX_KMH = 500

PARAMS = (
    Param(
        "bbox",
        "bbox",
        [42.312, -71.083, 42.362, -71.05],
        unit="deg",
        help="south, west, north, east; routes touching it are kept whole",
        doc="""
        # Meaning
        The area of interest as [south, west, north, east] in degrees. It picks
        which routes are processed and sets the m coordinate frame.

        # Calculation
        - Frame: the bbox center is the origin (0, 0). Coordinates are Web
          Mercator scaled so 1 unit is 1 ground m at the center latitude, y
          down. Moving or resizing the bbox moves every coordinate of every
          stage, and starts a new basemap extract.
        - Routes: a route is kept, with all its kept patterns, when any point
          of any of its patterns lies inside the bbox (s <= lat <= n and
          w <= lon <= e). The points are the pattern's shape, or its stops when
          it has no shape. Only patterns that survive `share` count.
        - Nothing is clipped: a kept route is drawn and paired in full.

        # Example
        The default [42.312, -71.083, 42.362, -71.05] is 0.033 deg wide by
        0.05 deg tall: 2715 m wide (0.033 deg of longitude at 42.34 N) by
        5566 m tall.
        A route that only crosses its north-west corner for one block is kept,
        including its 10 km outside the bbox.
        """,
    ),
    Param(
        "date",
        "date",
        "2026-10-21",
        help="service date, a weekday",
        doc="""
        # Meaning
        The one service day whose trips are used.

        # Calculation
        - Trips whose service_id is active that day by calendar.txt and
          calendar_dates.txt (`active_services`) are kept, all others dropped.
        - The stage fails when the date is a Saturday or Sunday, outside the
          feed_info start..end range, or has no active service.
        - A trip with no direction_id, or one listed in frequencies.txt,
          makes the stage fail (MBTA, bus and rail, has neither).

        # Example
        2026-10-21 is a Wednesday: 3277 trips on the routes touching the
        default bbox at share 0.1. 2026-10-24 is a Saturday and fails with
        "2026-10-24 is a Saturday, not a weekday".
        """,
    ),
    Param(
        "share",
        "float",
        0.1,
        0,
        1,
        help="patterns under this share of their direction's trips are dropped",
        doc="""
        # Meaning
        Drops rare trip variants (short turns, school trips, garage runs) so
        each direction keeps only its regular patterns.

        # Calculation
        - Each trip's stop sequence is cleaned first: an inner stop that is
          both reached and left faster than 500 km/h by the timetable (time
          at least 60 s) is misplaced and removed.
        - Trips are grouped by (route, direction_id, cleaned stop sequence);
          each group is a pattern.
        - A pattern is dropped when its trips < share x all trips of its
          route and direction that day.
        - Dropped trips are summed per route into a `share` issue and the
          "dropped trips" stat.
        - A pattern's line is its trips' most used shape_id, or its stops in
          order when none has a shape (a `shapeless` issue).

        # Example
        A direction with 120 trips at share 0.1 has a limit of 12: an 11-trip
        short turn is dropped, a 12-trip variant is kept. share 0 keeps every
        pattern; share 0.5 keeps at most one pattern per direction (two only
        on an exact 50/50 split).
        """,
    ),
    Param(
        "line",
        "float",
        6.0,
        0,
        100,
        unit="m",
        help="pattern stroke width",
        doc="""
        # Meaning
        Drawing only: the gray stroke width of every pattern in the shapes panel.

        # Calculation
        The SVG stroke-width in m, so it grows and shrinks with zoom like the
        map. Shown in CSS px at view.m_per_px next to the value.

        # Example
        6 m at 2 m/px is 3 px on the phone; zoomed in to 1 m/px it is 6 px.
        """,
    ),
    Param(
        "dot",
        "float",
        5.0,
        0,
        100,
        unit="m",
        help="stop dot radius",
        doc="""
        # Meaning
        Drawing only: the radius of the white stop circles in the shapes panel.

        # Calculation
        SVG r in m, scaling with zoom. The border (dot_border) is centered on
        the edge, so the outer radius is dot + dot_border / 2.

        # Example
        5 m at 2 m/px is a 5 px wide dot (2.5 px radius) on the phone.
        """,
    ),
    Param(
        "dot_border",
        "float",
        1.5,
        0,
        50,
        unit="m",
        help="stop dot border",
        doc="""
        # Meaning
        Drawing only: the dark border width of the stop circles in the raw
        panel.

        # Calculation
        SVG stroke-width in m, half inside and half outside the dot's radius.

        # Example
        1.5 m at 2 m/px is 0.75 px, a faint hairline; 4 m is 2 px.
        """,
    ),
)


@dataclass(frozen=True)
class Pattern:
    id: str
    route_id: str
    name: str
    direction_id: int
    stop_ids: tuple[str, ...]
    shape_id: str  # "" when drawn along its stops
    line: tuple[Xy, ...]  # m
    trips: int


@dataclass(frozen=True)
class Raw:
    frame: Frame
    patterns: tuple[Pattern, ...]
    stops: dict[str, Xy]  # m
    box: Box  # m, the area the graph covers


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    (lat1, lon1), (lat2, lon2) = a, b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(h))


def kept_stops(feed: Feed, trip_id: str) -> tuple[str, ...]:
    """The trip's located stop ids without an inner stop both reached and
    left faster than MAX_KMH by the trip's times."""
    stops = [
        (st.stop_id, (stop.lat, stop.lon), st.arrival, st.departure)
        for st in feed.stop_times[trip_id]
        if (stop := feed.stops.get(st.stop_id))
        and stop.lat is not None
        and stop.lon is not None
    ]

    def fast(a: int, b: int) -> bool:
        start = stops[a][3] if stops[a][3] is not None else stops[a][2]
        end = stops[b][2] if stops[b][2] is not None else stops[b][3]
        if start is None or end is None:
            return False
        hours = max(abs(end - start), 60) / 3600
        return km(stops[a][1], stops[b][1]) / hours > MAX_KMH

    return tuple(
        stop_id
        for k, (stop_id, _, _, _) in enumerate(stops)
        if not (0 < k < len(stops) - 1 and fast(k - 1, k) and fast(k, k + 1))
    )


def check_date(feed: Feed, day: date) -> None:
    if day.weekday() >= 5:
        raise ValueError(f"{day} is a {day:%A}, not a weekday")
    info = feed.feed_info
    if info and info.start and info.end and not info.start <= day <= info.end:
        raise ValueError(f"{day} is outside the feed's {info.start}..{info.end}")


def patterns(
    feed: Feed, day: date, share: float, frame: Frame
) -> tuple[list[Pattern], Counter[str], list[str]]:
    """Patterns of routes touching the frame, trips dropped per route by
    share, and ids of patterns drawn along their stops."""
    services = active_services(feed, day)
    if not services:
        raise ValueError(f"no service on {day}")
    groups: dict[tuple[str, int, tuple[str, ...]], list[str]] = defaultdict(list)
    for trip in feed.trips.values():
        if trip.service_id not in services:
            continue
        if trip.direction_id is None:
            raise ValueError(f"trip {trip.trip_id} has no direction_id")
        if trip.trip_id in feed.frequencies:
            raise ValueError(f"trip {trip.trip_id} uses frequencies.txt")
        key = (trip.route_id, trip.direction_id, kept_stops(feed, trip.trip_id))
        groups[key].append(trip.trip_id)
    per_dir: Counter[tuple[str, int]] = Counter()
    for (route_id, direction, _), trips in groups.items():
        per_dir[(route_id, direction)] += len(trips)

    by_route: dict[str, list[tuple[Pattern, bool]]] = defaultdict(list)
    dropped: Counter[str] = Counter()
    shapeless = []
    ranked = sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], -len(kv[1])))
    for (route_id, direction, stop_ids), trips in ranked:
        if len(trips) < share * per_dir[(route_id, direction)]:
            dropped[route_id] += len(trips)
            continue
        shapes = Counter(
            s for t in trips if (s := feed.trips[t].shape_id) in feed.shapes
        )
        shape_id = shapes.most_common(1)[0][0] if shapes else ""
        if shape_id:
            points = feed.shapes[shape_id]
        else:
            points = tuple((feed.stops[s].lat, feed.stops[s].lon) for s in stop_ids)
        route = feed.routes[route_id]
        k = sum(1 for p, _ in by_route[route_id] if p.direction_id == direction)
        pattern = Pattern(
            id=f"p:{route_id}:{direction}:{k}",
            route_id=route_id,
            name=route.short_name or route.long_name or route_id,
            direction_id=direction,
            stop_ids=stop_ids,
            shape_id=shape_id,
            line=tuple(frame.xy(lat, lon) for lat, lon in points),
            trips=len(trips),
        )
        touches = any(frame.contains(lat, lon) for lat, lon in points)
        by_route[route_id].append((pattern, touches))
        if not shape_id:
            shapeless.append(pattern.id)

    kept = []
    for route_id, entries in by_route.items():
        if any(touches for _, touches in entries):
            kept.extend(p for p, _ in entries)
        else:
            dropped.pop(route_id, None)
    ids = {p.id for p in kept}
    return kept, dropped, [s for s in shapeless if s in ids]


def path_d(points: tuple[Xy, ...]) -> str:
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in points)


def svg(feed: Feed, data: Raw, params: dict) -> str:
    uses: Counter[str] = Counter(s for p in data.patterns for s in set(p.stop_ids))
    parts = [
        f'<g class="patterns" fill="none" stroke="#888" stroke-width="{params["line"]}"'
        ' stroke-linejoin="round" stroke-linecap="round">'
    ]
    for p in data.patterns:
        tip = (
            f"{p.name} dir {p.direction_id}: {p.trips} trips, {len(p.stop_ids)} stops,"
            f" shape {p.shape_id or '(stops)'}"
        )
        parts.append(
            f'<path data-id="{escape(p.id)}" data-tip="{escape(tip)}"'
            f' d="{path_d(p.line)}"/>'
        )
    parts.append(
        f'</g><g class="stops" fill="#fff" stroke="#333"'
        f' stroke-width="{params["dot_border"]}">'
    )
    for stop_id, (x, y) in data.stops.items():
        tip = f"{feed.stops[stop_id].name} ({stop_id}), {uses[stop_id]} patterns"
        parts.append(
            f'<circle data-id="s:{escape(stop_id)}" data-tip="{escape(tip)}"'
            f' cx="{x:.1f}" cy="{y:.1f}" r="{params["dot"]}"/>'
        )
    parts.append("</g>")
    return "".join(parts)


def run(params: dict, feed: Feed) -> Result:
    bbox: Bbox = params["bbox"]
    day: date = params["date"]
    check_date(feed, day)
    frame = Frame(bbox)
    kept, dropped, shapeless = patterns(feed, day, params["share"], frame)
    if not kept:
        raise ValueError("no bus route touches the bbox")
    stops = {
        s: frame.xy(feed.stops[s].lat, feed.stops[s].lon)
        for p in kept
        for s in p.stop_ids
    }
    data = Raw(frame, tuple(kept), stops, frame.box())
    by_id = {p.id: p for p in kept}
    issues = [
        Issue(
            "shapeless",
            f"{by_id[i].name}: {i} drawn along its stops",
            i,
            bounds(list(by_id[i].line)),
        )
        for i in shapeless
    ]
    for route_id, trips in sorted(dropped.items()):
        first = next(p for p in kept if p.route_id == route_id)
        issues.append(
            Issue(
                "share",
                f"{first.name}: {trips} trips in patterns under share dropped",
                first.id,
                bounds([pt for p in kept if p.route_id == route_id for pt in p.line]),
            )
        )
    stats = {
        "routes": len({p.route_id for p in kept}),
        "patterns": len(kept),
        "stops": len(stops),
        "trips": sum(p.trips for p in kept),
        "dropped trips": sum(dropped.values()),
    }
    key = [
        Key(
            line_swatch("#888"),
            "pattern",
            "one route's trips with one stop sequence and direction, along their"
            " most used shape; overlapping patterns draw on top of each other",
        ),
        Key(dot_swatch("#fff", "#333"), "stop", "a stop any kept pattern serves"),
    ]
    return Result(
        {"shapes": svg(feed, data, params)},
        stats,
        issues,
        data,
        frame,
        key={"shapes": key},
    )


STAGE = Stage("raw", PARAMS, ("feed",), run, __doc__)
