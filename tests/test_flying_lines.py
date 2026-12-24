import gzip
import io
import json
import math
import zipfile
from itertools import pairwise

from conftest import make_zip

from gtfs_zone_timetable_sites.config import Site
from gtfs_zone_timetable_sites.data.globe import GlobeIndex, globe_lines
from gtfs_zone_timetable_sites.data.lines import (
    along_stops,
    lines_kind,
    polyline,
    spike_free,
)
from gtfs_zone_timetable_sites.data.writer import site_output, whole_feed
from gtfs_zone_timetable_sites.route_sort import route_sort_key

# River Valley Metro route 7: an otherwise straight run near Kankakee with its
# longitude typed as its latitude, and -86.04 for -87.86.
RIVER_VALLEY = [(41.11, -87.88 + i * 0.002) for i in range(10)]
TYPO, SLIP = (41.1137, -41.1137), (41.09002, -86.03736)

ROAD = [(42.0, -73.0), (42.0, -72.99), (42.0, -72.98)]


def densified(stops, step=0.0001, wobble=0.00004):
    """Points every `step` degrees along the lines between the stops, off them
    by up to `wobble` degrees of latitude (about 4 m)."""
    out = []
    for (alat, alon), (blat, blon) in pairwise(stops):
        n = max(1, round(math.dist((alat, alon), (blat, blon)) / step))
        for i in range(n):
            t = i / n
            side = wobble * math.sin(i)
            out.append((alat + (blat - alat) * t + side, alon + (blon - alon) * t))
    return [*out, stops[-1]]


def curved(stops, bulge=0.0027, steps=40):
    """Arcs bowing up to `bulge` degrees north (about 300 m) between stops."""
    out = []
    for (alat, alon), (blat, blon) in pairwise(stops):
        for i in range(steps):
            t = i / steps
            lift = bulge * math.sin(math.pi * t)
            out.append((alat + (blat - alat) * t + lift, alon + (blon - alon) * t))
    return [*out, stops[-1]]


def test_a_typed_vertex_far_out_and_back_is_a_spike():
    path = [*RIVER_VALLEY[:4], TYPO, *RIVER_VALLEY[4:7], SLIP, *RIVER_VALLEY[7:]]
    keep = spike_free(path)
    assert [p for p, k in zip(path, keep, strict=True) if not k] == [TYPO, SLIP]


def test_two_spikes_in_a_row_both_go():
    path = [*RIVER_VALLEY[:5], TYPO, SLIP, *RIVER_VALLEY[5:]]
    kept = [p for p, k in zip(path, spike_free(path), strict=True) if k]
    assert kept == RIVER_VALLEY


def test_long_hops_and_turns_are_not_spikes():
    # A coach route with stops 50 km apart, turning back on itself.
    coach = [(41.0, -88.0), (41.45, -88.0), (41.45, -87.4), (41.0, -87.4)]
    assert all(spike_free(coach))
    # A 1.5 km detour and back is under the 2 km floor.
    detour = [(41.11, -87.88), (41.1235, -87.879), (41.1101, -87.878)]
    assert all(spike_free(detour))


def test_a_densified_straight_shape_is_along_its_stops():
    shape = densified(ROAD)
    assert len(shape) > 100
    assert along_stops(shape, [ROAD])


def test_a_shape_of_only_its_stops_is_along_them():
    assert along_stops(ROAD, [ROAD])


def test_a_curved_shape_is_not_along_its_stops():
    assert not along_stops(curved(ROAD), [ROAD])
    # 25 m out at one vertex is too far.
    shape = densified(ROAD, wobble=0)
    shape[50] = (shape[50][0] + 0.000225, shape[50][1])
    assert not along_stops(shape, [ROAD])


def test_a_long_segment_cutting_a_corner_is_not_along_its_stops():
    # The middle stop is 110 m off the line through the outer two; the shape
    # has a vertex at each end only.
    stops = [(42.0, -73.0), (42.001, -72.99), (42.0, -72.98)]
    assert not along_stops([stops[0], stops[2]], [stops])


def test_a_shape_beyond_its_last_stop_is_not_along_its_stops():
    assert not along_stops([*ROAD, (42.0, -72.97)], [ROAD])


def test_any_trips_stops_cover_a_shape():
    short = ROAD[:2]
    assert along_stops(densified(ROAD), [short, ROAD[1:]])
    assert not along_stops(densified(ROAD), [short])


def gtfs(shapes: dict[str, tuple[str, int, list[tuple[float, float]]]]) -> bytes:
    """A feed with a route per shape id: (stop prefix, route_type, points),
    one trip each over that prefix's stops."""
    stops = {"r": ROAD, "k": RIVER_VALLEY[::3]}
    files = {
        "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n"
        "a,Test Transit,https://example.org,America/Chicago\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,"
        "saturday,sunday,start_date,end_date\nD,1,1,1,1,1,1,1,20260101,20261231\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n"
        + "".join(
            f"{prefix}{i},Stop {prefix}{i},{lat},{lon}\n"
            for prefix, points in stops.items()
            for i, (lat, lon) in enumerate(points)
        ),
        "routes.txt": "route_id,route_short_name,route_type\n"
        + "".join(f"{sid},{sid},{rtype}\n" for sid, (_, rtype, _) in shapes.items()),
        "trips.txt": "route_id,service_id,trip_id,shape_id\n"
        + "".join(f"{sid},D,t{sid},{sid}\n" for sid in shapes),
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        + "".join(
            f"t{sid},08:{i:02d}:00,08:{i:02d}:00,{prefix}{i},{i + 1}\n"
            for sid, (prefix, _, _) in shapes.items()
            for i in range(len(stops[prefix]))
        ),
        "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
        + "".join(
            f"{sid},{lat},{lon},{n}\n"
            for sid, (_, _, points) in shapes.items()
            for n, (lat, lon) in enumerate(points)
        ),
    }
    return make_zip(files)


def unzipped(body: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        return {name: archive.read(name).decode() for name in archive.namelist()}


SITE = Site(slug="s", feed="f-0123456789")


def drawn(lines: bytes) -> list[dict]:
    return [json.loads(row) for row in gzip.decompress(lines).splitlines()]


def test_stop_to_stop_shapes_are_written_as_stops_but_ferries_and_lifts_are_not():
    zipped = gtfs(
        {
            "BUS": ("r", 3, densified(ROAD)),
            "CURVE": ("r", 3, curved(ROAD)),
            "FERRY": ("r", 4, densified(ROAD)),
            "WATER": ("r", 1200, densified(ROAD)),
            "LIFT": ("r", 1300, densified(ROAD)),
            "CABLE": ("r", 6, densified(ROAD)),
        }
    )
    feed = whole_feed(zipped, SITE)
    assert feed.stop_shapes == {"BUS"}
    out = site_output(zipped, SITE)
    shaped = sorted(row["properties"]["s"] for row in drawn(out.lines))
    assert shaped == [0, 1, 1, 1, 1, 1]
    assert lines_kind(gzip.decompress(out.lines)) == "shapes"
    assert out.content["stopShapes"] == 1
    assert json.loads(out.files["summary.json"])["lines"] == "shapes"


def test_a_trolleybus_or_tram_shape_through_its_stops_is_written_as_stops():
    # Like Saint-Etienne's S3, whose shapes have a vertex per stop and no other.
    zipped = gtfs({"S3": ("k", 11, RIVER_VALLEY[::3]), "T1": ("k", 0, RIVER_VALLEY)})
    assert whole_feed(zipped, SITE).stop_shapes == {"S3", "T1"}


def test_every_flight_shape_is_written_as_stops():
    zipped = gtfs(
        {
            "DIRECT": ("r", 1100, [ROAD[0], ROAD[-1]]),
            "ARC": ("r", 1102, curved(ROAD)),
            "LAST": ("r", 1199, curved(ROAD)),
        }
    )
    assert whole_feed(zipped, SITE).stop_shapes == {"DIRECT", "ARC", "LAST"}
    out = site_output(zipped, SITE)
    rows = drawn(out.lines)
    assert rows and {row["properties"]["s"] for row in rows} == {0}
    assert json.loads(out.files["summary.json"])["lines"] == "stops"


def test_a_flight_with_no_stop_times_is_written_as_stops():
    files = unzipped(gtfs({"JFK": ("r", 1100, [ROAD[0], ROAD[-1]])}))
    files["stop_times.txt"] = files["stop_times.txt"].splitlines()[0] + "\n"
    assert whole_feed(make_zip(files), SITE).stop_shapes == {"JFK"}


def test_a_shape_a_bus_shares_with_a_flight_is_judged_by_its_stops():
    files = unzipped(gtfs({"ARC": ("r", 1100, curved(ROAD))}))
    files["routes.txt"] += "BUS,BUS,3\n"
    files["trips.txt"] += "BUS,D,tBUS,ARC\n"
    assert whole_feed(make_zip(files), SITE).stop_shapes == frozenset()


def test_a_feed_whose_every_shape_joins_its_stops_counts_as_stops():
    zipped = gtfs({"BUS": ("r", 3, densified(ROAD)), "B2": ("r", 3, list(ROAD))})
    out = site_output(zipped, SITE)
    assert {row["properties"]["s"] for row in drawn(out.lines)} == {0}
    assert lines_kind(gzip.decompress(out.lines)) == "stops"
    assert json.loads(out.files["summary.json"])["lines"] == "stops"


def test_spikes_are_dropped_from_lines_and_route_files_and_counted():
    shape = curved(RIVER_VALLEY[::3], steps=10)
    shape = [*shape[:5], TYPO, *shape[5:12], SLIP, *shape[12:]]
    zipped = gtfs({"K": ("k", 3, shape)})
    feed = whole_feed(zipped, SITE)
    assert all(lon < -87.8 for _, lon in feed.shapes["K"])
    out = site_output(zipped, SITE)
    assert out.content["spikes"] == 2
    assert "stopShapes" not in out.content
    (line,) = drawn(out.lines)
    assert line["properties"]["s"] == 1
    assert all(lon < -87.8 for lon, _ in line["geometry"]["coordinates"])
    route = next(
        json.loads(body) for p, body in out.files.items() if p.startswith("routes/")
    )
    assert route["shapes"] == [polyline(feed.shapes["K"])]


def test_globe_and_map_draw_no_spike_and_no_shape_that_joins_its_stops():
    arc = curved(RIVER_VALLEY[::3], steps=10)
    zipped = gtfs(
        {
            "BUS": ("r", 3, densified(ROAD)),
            "K": ("k", 3, [*arc[:5], TYPO, *arc[5:12], SLIP, *arc[12:]]),
        }
    )
    clean = gtfs({"BUS": ("r", 3, densified(ROAD)), "K": ("k", 3, arc)})
    out = site_output(zipped, SITE)
    assert out.files["map.json"] == site_output(clean, SITE).files["map.json"]

    index = GlobeIndex()
    rows = [
        json.loads(row)
        for row in globe_lines([("s", gzip.decompress(out.lines))], index)
    ]
    bus, shaped = [], []
    for row in rows:
        (bus if row["geometry"]["coordinates"][0][0] > -80 else shaped).append(row)
    assert bus and all("zs" not in row["properties"] for row in bus)
    assert shaped and all("zs" in row["properties"] for row in shaped)
    assert all(
        lon < -87.8 for row in shaped for lon, _ in row["geometry"]["coordinates"]
    )
    assert {s for _, s, _ in json.loads(index.data())["parts"]} == {0, 1}


def test_lines_carry_their_routes_paint_order_by_mode_and_distinct_lines():
    shapes = {
        "BUS": ("r", 3, curved(ROAD)),
        "METRO": ("r", 1, curved(ROAD, bulge=0.004)),
    }
    files = unzipped(gtfs(shapes))
    # The bus also runs the metro's shape, twice.
    files["trips.txt"] += "BUS,D,tBUS2,METRO\nBUS,D,tBUS3,METRO\n"
    out = site_output(make_zip(files), SITE)
    orders = [row["properties"]["o"] for row in drawn(out.lines)]
    assert sorted(orders) == [route_sort_key(3, 2)] * 2 + [route_sort_key(1, 1)]
