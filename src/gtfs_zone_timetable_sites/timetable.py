"""Route + direction + day type to a Timetable: stops down, trips across."""

import logging
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from functools import cache, cmp_to_key
from itertools import pairwise

from gtfs_zone_vocab.route_types import route_type_info

from gtfs_zone_timetable_sites.config import TimeFormat
from gtfs_zone_timetable_sites.gtfs.reader import Feed, StopTime, Trip
from gtfs_zone_timetable_sites.gtfs.service import (
    DAY_SECONDS,
    DayType,
    Services,
    day_name,
    start_day_offset,
    timezone_shift,
    trip_note,
)

log = logging.getLogger(__name__)

# Mode name per base GTFS route type.
MODES = {
    0: "light rail",
    1: "subway",
    2: "train",
    3: "bus",
    4: "ferry",
    5: "cable car",
    6: "gondola",
    7: "funicular",
    11: "trolleybus",
    12: "monorail",
}
# Vocab families shown as their own mode instead of their base type's.
FAMILY_MODES = frozenset({"coach", "air", "taxi", "misc"})
# A trip continues as the next trip in its block starting within this long
# after it ends.
BLOCK_GAP = 3600
# Headsign groups sharing less than this share of the smaller one's stops get
# separate tables.
BRANCH_OVERLAP = 0.5


@cache
def mode_name(route_type: int) -> str:
    """'bus', 'train' and so on for a route type, else 'transit'."""
    info = route_type_info(route_type)
    if info is None:
        log.warning("Unknown route_type %d, shown as transit", route_type)
        return "transit"
    if info.family in FAMILY_MODES:
        return info.family
    if info.base_type is None:
        raise ValueError(f"route_type {route_type} has no base type or mode")
    return MODES[info.base_type]


@dataclass(frozen=True, slots=True)
class Cell:
    """A trip at a stop; both times None when the feed gives no time there."""

    arrival: int | None
    departure: int | None
    pickup: bool = True
    drop_off: bool = True
    # Stops only on request: a flag stop.
    request: bool = False
    # GTFS-Flex pickup / drop-off window, in place of times.
    window: tuple[int, int] | None = None
    # Booking rule ids for the pickup and the drop-off here.
    booking: tuple[str, ...] = ()

    @property
    def time(self) -> int | None:
        return self.departure if self.departure is not None else self.arrival


@dataclass(frozen=True, slots=True)
class Headway:
    """A frequency-based trip: runs every `headway_secs` from start to end."""

    start: int
    end: int
    headway_secs: int


@dataclass(frozen=True, slots=True)
class Column:
    trip_id: str
    short_name: str
    headsign: str
    cells: tuple[Cell | None, ...]
    headway: Headway | None = None
    # GTFS bikes_allowed and wheelchair_accessible: 0 unknown, 1 yes, 2 no.
    bikes: int = 0
    wheelchair: int = 0
    # The trip this one continues as in its block, else "".
    next_trip: str = ""
    # Seconds added to the trip's times when it starts on the previous local day.
    day_shift: int = 0

    def first_time(self) -> int | None:
        return next((c.time for c in self.cells if c and c.time is not None), None)

    def first_start(self) -> int | None:
        """The first time, else the first window's start."""
        return next(
            (
                c.time if c.time is not None else c.window[0]
                for c in self.cells
                if c and (c.time is not None or c.window)
            ),
            None,
        )


@dataclass(frozen=True, slots=True)
class Row:
    # A stop_id, or a GTFS-Flex location_id or location_group_id (`kind`).
    stop_id: str
    name: str
    # The feed calls the times here exact (timepoint=1, or no timepoint values).
    exact: bool
    timezone: str | None = None
    # Seconds added to the route-zone times to read them in `timezone`.
    shift: int = 0
    # wheelchair_boarding shared by every stop served here, else 0.
    wheelchair: int = 0
    # stop_code and platform_code shared by every stop served here, else "".
    code: str = ""
    platform: str = ""
    # The name's reading in another script (kana) and that script's language
    # code (`ja-Hrkt`), else "".
    reading: str = ""
    reading_lang: str = ""
    # "location" or "group" for a GTFS-Flex row, else "".
    kind: str = ""


@dataclass(frozen=True, slots=True)
class Timetable:
    route_id: str
    direction_id: int | None
    headsigns: tuple[str, ...]
    day_type: DayType
    rows: tuple[Row, ...]
    columns: tuple[Column, ...]


def lcs_pairs(a: Sequence[str], b: Sequence[str]) -> list[tuple[int, int]]:
    """Index pairs of a longest common subsequence, matching early in `a`."""
    n, m = len(a), len(b)
    suffix = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            if a[i] == b[j]:
                suffix[i][j] = suffix[i + 1][j + 1] + 1
            else:
                suffix[i][j] = max(suffix[i + 1][j], suffix[i][j + 1])
    pairs = []
    i = j = 0
    while i < n and j < m:
        if a[i] == b[j] and suffix[i][j] == suffix[i + 1][j + 1] + 1:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif suffix[i + 1][j] >= suffix[i][j + 1]:
            i += 1
        else:
            j += 1
    return pairs


def merge_sequences(sequences: Sequence[Sequence[str]]) -> list[str]:
    """Shortest-ish supersequence: fold each in, inserting unmatched stops in order."""
    merged: list[str] = list(sequences[0]) if sequences else []
    for sequence in sequences[1:]:
        result: list[str] = []
        i = j = 0
        for mi, sj in [*lcs_pairs(merged, sequence), (len(merged), len(sequence))]:
            result += merged[i:mi]
            result += sequence[j:sj]
            if mi < len(merged):
                result.append(merged[mi])
            i, j = mi + 1, sj + 1
        merged = result
    return merged


def topo_order(
    sequences: Sequence[Sequence[str]], weights: Sequence[int]
) -> list[str] | None:
    """Kahn's algorithm over consecutive-stop edges, as gtfs-zone-web-common's
    route-sequence; None when patterns run opposite ways (a cycle).

    Among ready stops, one the previous stop leads to comes first, so a
    branch stays contiguous; then lowest trip-weighted mean position."""
    outgoing: dict[str, dict[str, None]] = {}
    indegree: dict[str, int] = {}
    position_sum: dict[str, float] = {}
    position_weight: dict[str, int] = {}
    for sequence, weight in zip(sequences, weights, strict=True):
        span = len(sequence) - 1
        for j, stop in enumerate(sequence):
            outgoing.setdefault(stop, {})
            indegree.setdefault(stop, 0)
            position_sum[stop] = position_sum.get(stop, 0) + (
                j / span * weight if span else 0
            )
            position_weight[stop] = position_weight.get(stop, 0) + weight
        for a, b in pairwise(sequence):
            if b not in outgoing[a]:
                outgoing[a][b] = None
                indegree[b] += 1

    def mean(stop: str) -> float:
        return position_sum[stop] / position_weight[stop]

    ready = [stop for stop, degree in indegree.items() if degree == 0]
    order: list[str] = []
    previous: str | None = None
    while ready:
        follows = outgoing[previous] if previous is not None else {}
        pick = min(ready, key=lambda stop: (stop not in follows, mean(stop), stop))
        ready.remove(pick)
        order.append(pick)
        previous = pick
        for stop in outgoing[pick]:
            indegree[stop] -= 1
            if indegree[stop] == 0:
                ready.append(stop)
    return order if len(order) == len(indegree) else None


def stop_order(patterns: Sequence[Sequence[str]], weights: Sequence[int]) -> list[str]:
    """Every pattern's stops in one order, each stop once where possible."""
    return topo_order(patterns, weights) or merge_sequences(patterns)


def compare_columns(a: Column, b: Column) -> int:
    """Order by time at the first stop both serve, else by first time."""
    for ca, cb in zip(a.cells, b.cells, strict=True):
        if ca and cb and ca.time is not None and cb.time is not None:
            return (ca.time > cb.time) - (ca.time < cb.time)
    ta, tb = a.first_start() or 0, b.first_start() or 0
    return (ta > tb) - (ta < tb)


def shifted(cell: Cell, seconds: int) -> Cell:
    return replace(
        cell,
        arrival=None if cell.arrival is None else cell.arrival + seconds,
        departure=None if cell.departure is None else cell.departure + seconds,
        window=None
        if cell.window is None
        else (cell.window[0] + seconds, cell.window[1] + seconds),
    )


def flex_fields(st: StopTime) -> tuple[tuple[int, int] | None, tuple[str, ...]]:
    """The cell's window and booking rule ids from the stop_time's Flex fields."""
    flex = st.flex
    if flex is None:
        return None, ()
    window = None
    if flex.start_window is not None and flex.end_window is not None:
        window = (flex.start_window, flex.end_window)
    rules = (flex.pickup_booking_rule_id, flex.drop_off_booking_rule_id)
    return window, tuple(dict.fromkeys(rule for rule in rules if rule))


def place_kind(feed: Feed, place_id: str) -> str:
    if place_id in feed.stops:
        return ""
    if place_id in feed.flex.locations:
        return "location"
    if place_id in feed.flex.groups:
        return "group"
    return ""


# Departures of an exact_times frequency window listed one column each.
MAX_EXACT_DEPARTURES = 60


def trip_columns(feed: Feed, trip: Trip) -> list[tuple[Headway | None, int]]:
    """(headway, time shift) per column: one per exact_times departure or window.
    An exact_times window with more than MAX_EXACT_DEPARTURES departures is one
    headway column, so a frequent service does not grow a column per run."""
    frequencies = feed.frequencies.get(trip.trip_id)
    if not frequencies:
        return [(None, 0)]
    first = next(
        (st.time for st in feed.stop_times[trip.trip_id] if st.time is not None), 0
    )
    columns: list[tuple[Headway | None, int]] = []
    for frequency in frequencies:
        departures = range(frequency.start, frequency.end, frequency.headway_secs)
        if frequency.exact_times and len(departures) <= MAX_EXACT_DEPARTURES:
            columns += [(None, departure - first) for departure in departures]
        else:
            headway = Headway(frequency.start, frequency.end, frequency.headway_secs)
            columns.append((headway, frequency.start - first))
    return columns


def headsign(feed: Feed, trip: Trip) -> str:
    if trip.headsign:
        return trip.headsign
    last = feed.stop_times[trip.trip_id][-1].place_id
    return feed.place_name(last) or last


def branch_key(feed: Feed, trip: Trip) -> str:
    """The trip's headsign, or its station pattern when the feed gives none."""
    if trip.headsign:
        return trip.headsign
    return "\0".join(feed.station(st.place_id) for st in feed.stop_times[trip.trip_id])


def branches(feed: Feed, trips: Sequence[Trip]) -> list[list[Trip]]:
    """Split trips into groups of headsigns (or patterns, without headsigns)
    whose stop sets overlap enough."""
    stops_by_headsign: dict[str, set[str]] = {}
    for trip in trips:
        stops = {feed.station(st.place_id) for st in feed.stop_times[trip.trip_id]}
        stops_by_headsign.setdefault(branch_key(feed, trip), set()).update(stops)

    names = list(stops_by_headsign)
    parent = {name: name for name in names}

    def root(name: str) -> str:
        while parent[name] != name:
            name = parent[name]
        return name

    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            sa, sb = stops_by_headsign[a], stops_by_headsign[b]
            if len(sa & sb) / min(len(sa), len(sb)) >= BRANCH_OVERLAP:
                parent[root(b)] = root(a)

    groups: dict[str, list[Trip]] = {}
    for trip in trips:
        groups.setdefault(root(branch_key(feed, trip)), []).append(trip)
    return list(groups.values())


class Blocks:
    """A feed's trips by block_id, to find the trip each one continues as."""

    def __init__(self, feed: Feed, services: Services) -> None:
        self.feed = feed
        self.services = services
        by_block: dict[str, list[tuple[int, str]]] = {}
        for trip in feed.trips.values():
            if not trip.block_id or trip.trip_id in feed.frequencies:
                continue
            times = feed.stop_times.get(trip.trip_id, ())
            first = next((st.time for st in times if st.time is not None), None)
            if first is not None:
                by_block.setdefault(trip.block_id, []).append((first, trip.trip_id))
        self.starts = {block: sorted(v) for block, v in by_block.items() if len(v) > 1}

    def next_trip(self, trip: Trip, day: date) -> str:
        """The block's first trip running on `day` that starts within
        BLOCK_GAP of `trip`'s last time, else ""."""
        block = self.starts.get(trip.block_id)
        if not block:
            return ""
        times = self.feed.stop_times.get(trip.trip_id, ())
        end = next(
            (
                st.arrival if st.arrival is not None else st.departure
                for st in reversed(times)
                if st.time is not None
            ),
            None,
        )
        if end is None:
            return ""
        services = self.services.active(day)
        for first, trip_id in block:
            if (
                trip_id != trip.trip_id
                and end <= first <= end + BLOCK_GAP
                and self.feed.trips[trip_id].service_id in services
            ):
                return trip_id
        return ""


def stop_code(feed: Feed, stop_id: str, served: set[str]) -> str:
    """The row stop's stop_code, else the one its served stops share."""
    stop = feed.stops.get(stop_id)
    if stop and stop.code:
        return stop.code
    return shared({feed.stops[s].code for s in served if s in feed.stops})


def shared(values: set[str]) -> str:
    """The one value in `values`, else ""."""
    return next(iter(values)) if len(values) == 1 else ""


def build_timetable(
    feed: Feed,
    trips: Sequence[Trip],
    day_type: DayType,
    blocks: Blocks | None = None,
) -> Timetable:
    route = feed.routes[trips[0].route_id]
    stop_times: dict[str, tuple[StopTime, ...]] = {
        trip.trip_id: feed.stop_times[trip.trip_id] for trip in trips
    }
    sequences = [
        tuple(feed.station(st.place_id) for st in times)
        for times in stop_times.values()
    ]
    counts = Counter(sequences)
    patterns = sorted(counts, key=lambda s: (-counts[s], -len(s)))
    merged = stop_order(patterns, [counts[p] for p in patterns])
    positions = {
        pattern: [mi for mi, _ in lcs_pairs(merged, pattern)] for pattern in patterns
    }

    route_zone = feed.timezone(route)
    shifts = [0] * len(merged)
    zones: list[str | None] = [None] * len(merged)
    for row, stop_id in enumerate(merged):
        zone = feed.stop_timezone(stop_id)
        if zone and zone != route_zone:
            shifts[row] = timezone_shift(zone, route_zone, day_type.start)
            zones[row] = zone

    columns = []
    flagged: set[int] = set()
    any_flag = False
    boarding: list[set[int]] = [set() for _ in merged]
    served: list[set[str]] = [set() for _ in merged]
    for trip in trips:
        times = stop_times[trip.trip_id]
        rows = positions[tuple(feed.station(st.place_id) for st in times)]
        for row, st in zip(rows, times, strict=True):
            if st.timepoint is not None:
                any_flag = True
            if st.timepoint == 1:
                flagged.add(row)
            boarding[row].add(feed.wheelchair_boarding(st.place_id))
            served[row].add(st.place_id)
        # Trips starting before local midnight run on the previous local day.
        day_shift = -start_day_offset(feed, trip.trip_id, day_type.start) * DAY_SECONDS
        next_trip = (
            blocks.next_trip(trip, day_type.trip_dates(trip.trip_id)[0])
            if blocks
            else ""
        )
        for headway, offset in trip_columns(feed, trip):
            cells: list[Cell | None] = [None] * len(merged)
            for row, st in zip(rows, times, strict=True):
                window, booking = flex_fields(st)
                cell = Cell(
                    arrival=st.arrival,
                    departure=st.departure,
                    pickup=st.pickup_type != 1,
                    drop_off=st.drop_off_type != 1,
                    request=3 in (st.pickup_type, st.drop_off_type),
                    window=window,
                    booking=booking,
                )
                cells[row] = shifted(cell, offset + shifts[row] + day_shift)
            columns.append(
                Column(
                    trip_id=trip.trip_id,
                    short_name=trip.short_name,
                    headsign=headsign(feed, trip),
                    cells=tuple(cells),
                    headway=headway,
                    bikes=trip.bikes_allowed,
                    wheelchair=trip.wheelchair_accessible,
                    next_trip=next_trip if headway is None else "",
                    day_shift=day_shift,
                )
            )
    columns.sort(key=cmp_to_key(compare_columns))

    names = Counter(column.headsign for column in columns)
    return Timetable(
        route_id=route.route_id,
        direction_id=trips[0].direction_id,
        headsigns=tuple(name for name, _ in names.most_common()),
        day_type=day_type,
        rows=tuple(
            Row(
                stop_id=stop_id,
                name=feed.place_name(stop_id) or stop_id,
                exact=row in flagged or not any_flag,
                timezone=zones[row],
                shift=shifts[row],
                wheelchair=next(iter(boarding[row])) if len(boarding[row]) == 1 else 0,
                code=stop_code(feed, stop_id, served[row]),
                platform=shared(
                    {feed.stops[s].platform for s in served[row] if s in feed.stops}
                ),
                kind=place_kind(feed, stop_id),
            )
            for row, stop_id in enumerate(merged)
        ),
        columns=tuple(columns),
    )


def relabel(
    table: Timetable,
    feed: Feed,
    readings: Mapping[str, tuple[str, str]] | None = None,
) -> Timetable:
    """The table with its stop names, stop codes, headsigns and trip short
    names read from `feed`, which has the same records as the table's feed with
    other text, and each stop's (reading, language) from `readings` by stop_id.
    A row whose stop has no stop_code keeps the code its served stops share."""
    readings = readings or {}
    columns = tuple(
        replace(
            column,
            headsign=headsign(feed, feed.trips[column.trip_id]),
            short_name=feed.trips[column.trip_id].short_name,
        )
        for column in table.columns
    )
    names = Counter(column.headsign for column in columns)
    return replace(
        table,
        headsigns=tuple(name for name, _ in names.most_common()),
        rows=tuple(
            replace(
                row,
                name=feed.stops[row.stop_id].name,
                code=feed.stops[row.stop_id].code or row.code,
                reading=readings.get(row.stop_id, ("", ""))[0],
                reading_lang=readings.get(row.stop_id, ("", ""))[1],
            )
            if row.stop_id in feed.stops
            else row
            for row in table.rows
        ),
        columns=columns,
    )


def route_timetables(
    feed: Feed,
    route_id: str,
    day_types: Sequence[DayType],
    blocks: Blocks | None = None,
    route_trips: Iterable[Trip] | None = None,
) -> list[Timetable]:
    """Timetables per direction, then branch, then day type. `route_trips`
    narrows the trips searched for the route's, when the caller has them."""
    trips = [
        trip
        for trip in (feed.trips.values() if route_trips is None else route_trips)
        if trip.route_id == route_id and feed.stop_times.get(trip.trip_id)
    ]
    by_direction: dict[int, list[Trip]] = {}
    for trip in trips:
        by_direction.setdefault(trip.direction_id or 0, []).append(trip)

    tables = []
    for _, direction_trips in sorted(by_direction.items()):
        for branch in branches(feed, direction_trips):
            for day_type in day_types:
                running = [t for t in branch if t.trip_id in day_type.trip_ids]
                if running:
                    tables.append(build_timetable(feed, running, day_type, blocks))
    return tables


def format_time(seconds: int, time_format: TimeFormat) -> str:
    """Clock time with a day marker: '+n' past midnight, '-n' before."""
    days, rest = divmod(seconds // 60, 24 * 60)
    hours, minutes = divmod(rest, 60)
    marker = f"{days:+d}" if days else ""
    if time_format == "24h":
        return f"{hours:02d}:{minutes:02d}{marker}"
    suffix = "a" if hours < 12 else "p"
    return f"{(hours - 1) % 12 + 1}:{minutes:02d}{suffix}{marker}"


def format_cell(cell: Cell | None, time_format: TimeFormat) -> str:
    if cell is None:
        return ""
    if cell.time is None:
        return "|"
    return format_time(cell.time, time_format)


def to_text(table: Timetable, time_format: TimeFormat = "12h") -> str:
    """Plain-text grid for checking a timetable against a printed one."""
    rows = list(enumerate(table.rows))
    day = table.day_type
    title = f"To {' / '.join(table.headsigns)} - {day_name(day)}"
    lines = [title, f"{day.start} to {day.end}"]
    if day.extra:
        lines.append("Also " + ", ".join(str(d) for d in day.extra))
    if day.missing:
        lines.append("Not " + ", ".join(str(d) for d in day.missing))
    notes = [trip_note(day, column.trip_id) for column in table.columns]
    letters = dict.fromkeys(note for note in notes if note)
    letters = {note: chr(ord("A") + i) for i, note in enumerate(letters)}
    lines += [f"{letter}: {note}" for note, letter in letters.items()]

    headers = []
    for column in table.columns:
        if column.headway:
            minutes = column.headway.headway_secs // 60
            until = format_time(column.headway.end, time_format)
            headers.append(f"every {minutes}m to {until}")
        else:
            headers.append(column.short_name)
    grid = [
        [format_cell(column.cells[i], time_format) for column in table.columns]
        for i, _ in rows
    ]
    width = max([7, *(len(h) for h in headers if len(h) <= 12)])
    name_width = max((len(row.name) for _, row in rows), default=0)
    if any(headers):
        lines.append(
            " " * name_width + "".join(f" {h[:width]:>{width}}" for h in headers)
        )
    if letters:
        marks = [letters.get(note, "") for note in notes]
        lines.append(" " * name_width + "".join(f" {m:>{width}}" for m in marks))
    for (_, row), cells in zip(rows, grid, strict=True):
        lines.append(
            f"{row.name:<{name_width}}" + "".join(f" {c:>{width}}" for c in cells)
        )
    return "\n".join(lines)
