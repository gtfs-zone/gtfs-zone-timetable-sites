"""Route and system map data for map.js: simplified lines as [lon, lat]
arrays, numbered stops, and routes deduplicated by geometry."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from gtfs_zone_timetable_sites.data.lines import (
    DIGITS,
    ROUTE_SHARE,
    ROUTE_TOLERANCE,
    SYSTEM_SHARE,
    SYSTEM_TOLERANCE,
    Point,
    lines_of,
    tolerance,
)
from gtfs_zone_timetable_sites.gtfs.reader import Feed
from gtfs_zone_timetable_sites.strip import endpoint_threshold
from gtfs_zone_timetable_sites.timetable import Timetable


@dataclass(frozen=True, slots=True)
class SystemRoute:
    """One route on the system map: what map.js shows for it and its tables.
    Its text is in `system_text`, per page set."""

    slug: str
    colors: tuple[str, str] | None
    mode: str
    tables: Sequence[Timetable]
    # The feed's route ids behind the route, for matching vehicles to it.
    route_ids: Sequence[str]


def trip_ids(tables: Sequence[Timetable]) -> list[str]:
    ids = dict.fromkeys(column.trip_id for table in tables for column in table.columns)
    return list(ids)


def route_paths(feed: Feed, tables: Sequence[Timetable]) -> list[tuple[Point, ...]]:
    """The route's distinct shapes as (lat, lon), or its stop sequences for
    trips without one."""
    shape_ids: dict[str, None] = {}
    sequences: dict[tuple[str, ...], None] = {}
    for trip_id in trip_ids(tables):
        trip = feed.trips[trip_id]
        if trip.shape_id in feed.shapes:
            shape_ids[trip.shape_id] = None
        else:
            sequences[tuple(st.stop_id for st in feed.stop_times[trip_id])] = None
    paths = [feed.shapes[shape_id] for shape_id in shape_ids]
    for sequence in sequences:
        path = tuple(
            (stop.lat, stop.lon)
            for stop_id in sequence
            if (stop := feed.stops.get(stop_id))
            and stop.lat is not None
            and stop.lon is not None
        )
        if path:
            paths.append(path)
    return [p for p in paths if p]


def table_stops(tables: Sequence[Timetable]) -> tuple[list[str], set[str]]:
    """Stop ids in table order, and the stops where enough trips start or
    end to count as an endpoint."""
    stops: dict[str, None] = {}
    starts: dict[str, int] = {}
    ends: dict[str, int] = {}
    trips = 0
    for table in tables:
        rows = list(enumerate(row.stop_id for row in table.rows))
        stops.update(dict.fromkeys(stop_id for _, stop_id in rows))
        for column in table.columns:
            served = [stop_id for k, stop_id in rows if column.cells[k] is not None]
            if served:
                trips += 1
                starts[served[0]] = starts.get(served[0], 0) + 1
                ends[served[-1]] = ends.get(served[-1], 0) + 1
    threshold = endpoint_threshold(trips)
    endpoints = {s for s in stops if max(starts.get(s, 0), ends.get(s, 0)) >= threshold}
    return list(stops), endpoints


def stop_point(feed: Feed, stop_id: str) -> Point | None:
    stop = feed.stops.get(stop_id)
    if stop is None or stop.lat is None or stop.lon is None:
        return None
    return round(stop.lon, DIGITS), round(stop.lat, DIGITS)


def stop_name(feed: Feed, stop_id: str) -> str:
    return " ".join(feed.stops[stop_id].name.split())


def hex_color(color: str | None) -> str | None:
    return f"#{color}" if color else None


def route_data(
    feed: Feed,
    tables: Sequence[Timetable],
    numbers: Mapping[str, int],
    colors: tuple[str, str] | None,
    vehicles: dict | None = None,
    served: Mapping[str, int] | None = None,
) -> dict:
    """A route map's data: lines, and stops as [lon, lat, number, name, end,
    rank] in number order, end 1 where enough trips start or end. Rank 0 is
    drawn first where stops overlap: end stops, then stops with exact times,
    then stops on more routes (`served`), then number order."""
    _, ends = table_stops(tables)
    exact = {row.stop_id for table in tables for row in table.rows if row.exact}
    paths = route_paths(feed, tables)
    stops = []
    for stop_id, num in sorted(numbers.items(), key=lambda item: item[1]):
        if point := stop_point(feed, stop_id):
            stops.append([*point, num, stop_name(feed, stop_id), int(stop_id in ends)])
    ids = {num: stop_id for stop_id, num in numbers.items()}
    order = sorted(
        range(len(stops)),
        key=lambda i: (
            not stops[i][4],
            ids[stops[i][2]] not in exact,
            -(served or {}).get(ids[stops[i][2]], 1),
            stops[i][2],
        ),
    )
    for rank, i in enumerate(order):
        stops[i].append(rank)
    return {
        "color": hex_color(colors[0]) if colors else None,
        "text": hex_color(colors[1]) if colors else None,
        "lines": lines_of(paths, tolerance(paths, ROUTE_TOLERANCE, ROUTE_SHARE)),
        "stops": stops,
        "rt": vehicles,
    }


def system_data(
    feed: Feed, routes: Sequence[SystemRoute], vehicles: str | None = None
) -> tuple[dict, list[str]]:
    """The system map's data, shared by the page sets so it holds no text: its
    routes, lines shared by several routes once with the indexes of their
    routes, and stops served by two or more routes as [lon, lat, [route
    indexes]]. Also the ids of those stops, for `system_text`."""
    paths = [route_paths(feed, route.tables) for route in routes]
    tol = tolerance(
        [path for each in paths for path in each], SYSTEM_TOLERANCE, SYSTEM_SHARE
    )
    lines: dict[tuple[Point, ...], list[int]] = {}
    served: dict[str, list[int]] = {}
    for i, route in enumerate(routes):
        for line in lines_of(paths[i], tol):
            key = line if line in lines or line[::-1] not in lines else line[::-1]
            owners = lines.setdefault(key, [])
            if i not in owners:
                owners.append(i)
        stops, _ = table_stops(route.tables)
        for stop_id in stops:
            owners = served.setdefault(stop_id, [])
            if i not in owners:
                owners.append(i)
    stops = [
        (stop_id, point, owners)
        for stop_id, owners in served.items()
        if len(owners) > 1 and (point := stop_point(feed, stop_id))
    ]
    return {
        "routes": [
            {
                "slug": r.slug,
                "color": hex_color(r.colors[0]) if r.colors else None,
                "text": hex_color(r.colors[1]) if r.colors else None,
                "mode": r.mode,
                "ids": list(r.route_ids),
            }
            for r in routes
        ],
        "lines": [{"r": owners, "c": line} for line, owners in lines.items()],
        "stops": [[*point, owners] for _, point, owners in stops],
        "rt": vehicles,
    }, [stop_id for stop_id, _, _ in stops]


def system_text(
    text: Feed, names: Sequence[tuple[str, str]], stop_ids: Sequence[str]
) -> dict:
    """A page set's text for the system map, by `system_data`'s indexes: each
    route's [badge, title] and each stop's name, from the set's feed text."""
    return {
        "routes": [list(pair) for pair in names],
        "stops": [stop_name(text, stop_id) for stop_id in stop_ids],
    }
