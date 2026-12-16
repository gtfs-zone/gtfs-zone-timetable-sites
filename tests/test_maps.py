import gzip
import json
import re
from datetime import date

from conftest import fixture_files, make_zip

from gtfs_zone_timetable_sites.build import LINES_FILE, build_site, script_json
from gtfs_zone_timetable_sites.colors import route_color
from gtfs_zone_timetable_sites.config import CatalogFeed, Site
from gtfs_zone_timetable_sites.data.lines import lines_of, simplify, tolerance

MONDAY = date(2026, 10, 5)


def build(files: dict[str, str], **options) -> dict[str, str]:
    site = Site(slug="test", url="https://example.org/g.zip", **options)
    built = build_site(make_zip(files), site, today=MONDAY)
    return {path: body.decode() for path, body in built.items()}


def route_data(page: str) -> dict:
    found = re.search(
        r'<script type="application/json" class="route-data">(.*?)</script>', page
    )
    assert found
    return json.loads(found.group(1))


def test_simplify_drops_collinear_points():
    points = [(0.0, 0.0), (1.0, 0.1), (2.0, 0.0), (3.0, 5.0)]
    assert simplify(points, 1.0) == [(0.0, 0.0), (2.0, 0.0), (3.0, 5.0)]


def test_simplify_keeps_short_paths():
    assert simplify([(0.0, 0.0), (1.0, 1.0)], 1.0) == [(0.0, 0.0), (1.0, 1.0)]


def test_lines_round_to_lon_lat_and_drop_repeats():
    # A 2 m wiggle on a 1 km line goes at a 6 m tolerance.
    path = [(42.0, -73.0), (42.00002, -72.994), (42.0, -72.988), (42.0, -72.988)]
    assert lines_of([path], 6.0) == [((-73.0, 42.0), (-72.988, 42.0))]


def test_lines_drop_what_an_earlier_line_retraces():
    out = [(42.0, -73.0), (42.0, -72.9), (42.05, -72.9)]
    back = [(42.00003, -72.95), (42.00003, -73.0)]
    spur = [(42.0, -72.95), (42.0, -72.95), (41.95, -72.95)]
    lines = lines_of([out, back[::-1], back, spur], 6.0)
    # The return trip is gone; the spur keeps only its new part.
    assert lines[0] == ((-73.0, 42.0), (-72.9, 42.0), (-72.9, 42.05))
    assert len(lines) == 2 and lines[1][-1] == (-72.95, 41.95)


def test_tolerance_grows_with_the_map():
    city = [[(42.0, -73.0), (42.1, -73.1)]]
    country = [[(25.0, -125.0), (49.0, -67.0)]]
    assert tolerance(city, 6.0, 1 / 20_000) == 6.0
    assert 200 < tolerance(country, 6.0, 1 / 20_000) < 300


def test_route_map_from_stop_sequences_numbers_stops_like_the_timetable():
    page = build(fixture_files("branching"))["4/index.html"]
    data = route_data(page)
    assert data["lines"] and data["rt"] is None
    names = {num: name for _, _, num, name, _, _ in data["stops"]}
    assert [num for _, _, num, _, _, _ in data["stops"]] == sorted(names)
    rows = re.findall(r'<th scope="row" data-num="(\d+)">.*?>([A-Z][a-z]+)<', page)
    assert rows and all(names[int(num)] == name for num, name in rows)


def test_route_map_marks_trip_ends():
    data = route_data(build(fixture_files("branching"))["4/index.html"])
    # Charlie is where back_short ends; Bravo, Echo and Foxtrot are passed through.
    ends = {name for *_, name, end, _ in data["stops"] if end}
    assert ends == {"Alpha", "Charlie", "Delta", "Golf"}


def test_route_map_ranks_end_stops_first():
    data = route_data(build(fixture_files("branching"))["4/index.html"])
    ranks = [(end, rank) for *_, end, rank in data["stops"]]
    assert sorted(rank for _, rank in ranks) == list(range(len(ranks)))
    assert max(r for end, r in ranks if end) < min(r for end, r in ranks if not end)


def test_rare_short_turns_are_not_ends():
    files = fixture_files("branching")
    # 20 more full northbound trips put back_short's one end under the 5% share.
    times = [
        f"n{i},07:{i:02d}:00,07:{i:02d}:00,{s},{k}"
        for i in range(20)
        for k, s in enumerate("ABCD", 1)
    ]
    trips = [f"R,DAILY,n{i},North,0" for i in range(20)]
    files["stop_times.txt"] = "\n".join([files["stop_times.txt"].rstrip(), *times])
    files["trips.txt"] = "\n".join([files["trips.txt"].rstrip(), *trips])
    data = route_data(build(files)["4/index.html"])
    assert "Charlie" not in {name for *_, name, end, _ in data["stops"] if end}


def with_shape(files: dict[str, str]) -> dict[str, str]:
    trips = files["trips.txt"].splitlines()
    files["trips.txt"] = "\n".join(
        [trips[0] + ",shape_id", *(row + ",S" for row in trips[1:])]
    )
    files["shapes.txt"] = (
        "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
        "S,42.0,-73.0,1\nS,42.0,-73.6,2\nS,42.6,-73.6,3\n"
    )
    return files


def test_route_map_uses_shapes_when_present():
    data = route_data(build(with_shape(fixture_files("branching")))["4/index.html"])
    assert data["lines"] == [[[-73.0, 42.0], [-73.6, 42.0], [-73.6, 42.6]]]


def test_system_map_shares_lines_and_lists_transfers():
    files = with_shape(fixture_files("branching"))
    # A second route running the same trips over the same shape and stops.
    files["routes.txt"] += "S,5,Spur,3\n"
    head, *rows = files["trips.txt"].splitlines()
    copies = [
        ",".join(["S", cols[1], f"s-{cols[2]}", *cols[3:]])
        for cols in (row.split(",") for row in rows)
    ]
    files["trips.txt"] = "\n".join([head, *rows, *copies]) + "\n"
    times = files["stop_times.txt"].splitlines()[1:]
    files["stop_times.txt"] += "".join(f"s-{line}\n" for line in times)
    built = build(files)
    system = json.loads(built["map.json"])
    text = json.loads(built["map-text.json"])
    assert [badge for badge, _ in text["routes"]] == ["4", "5"]
    assert system["lines"] == [
        {"r": [0, 1], "c": [[-73.0, 42.0], [-73.6, 42.0], [-73.6, 42.6]]}
    ]
    assert set(text["stops"]) >= {"Alpha", "Delta"}
    assert len(text["stops"]) == len(system["stops"])
    assert all(owners == [0, 1] for *_, owners in system["stops"])


def globe_lines(files: dict[str, str], feed: str | None = "f-0000000001") -> list:
    site = Site(slug="test", feed=feed, url="https://example.org/g.zip")
    built = build_site(make_zip(files), site, today=MONDAY)
    if LINES_FILE not in built:
        return []
    body = gzip.decompress(built[LINES_FILE]).decode()
    return [json.loads(line) for line in body.splitlines()]


def test_globe_lines_are_shapes_then_stop_sequences_of_unshaped_trips():
    files = with_shape(fixture_files("branching"))
    # Only north1 keeps its shape.
    head, *rows = files["trips.txt"].splitlines()
    files["trips.txt"] = "\n".join(
        [head, *(r if r.startswith("R,DAILY,north1,") else r[:-1] for r in rows)]
    )
    lines = globe_lines(files)
    assert lines[0]["geometry"]["coordinates"] == [
        [-73.0, 42.0],
        [-73.6, 42.0],
        [-73.6, 42.6],
    ]
    assert [line["properties"]["s"] for line in lines] == [1] + [0] * (len(lines) - 1)
    stop_lines = [tuple(map(tuple, line["geometry"]["coordinates"])) for line in lines]
    assert len(lines) > 2 and len(set(stop_lines)) == len(lines)
    assert {json.dumps(line["properties"], sort_keys=True) for line in lines} >= {
        json.dumps(
            {
                "c": f"#{route_color('R', None)}",
                "f": "f-0000000001",
                "s": 0,
                "z": 20261231,
            }
        )
    }
    assert all(line["geometry"]["type"] == "LineString" for line in lines)


def test_globe_lines_take_the_route_color():
    files = fixture_files("branching")
    files["routes.txt"] = (
        "route_id,route_short_name,route_long_name,route_type,route_color\n"
        "R,4,Forks,3,AA0000\n"
    )
    assert {line["properties"]["c"] for line in globe_lines(files)} == {"#AA0000"}


def test_globe_lines_carry_the_last_service_date():
    files = fixture_files("branching")
    files["calendar.txt"] = files["calendar.txt"].replace("20261231", "20260201")
    lines = globe_lines(files)
    assert lines and {line["properties"]["z"] for line in lines} == {20260201}


def test_globe_lines_need_a_feed_id():
    assert globe_lines(fixture_files("branching"), feed=None) == []


def site_lines(files: dict[str, str], feed: str | None = "f-0000000001") -> str:
    site = Site(slug="test", feed=feed, url="https://example.org/g.zip")
    return json.loads(build_site(make_zip(files), site, today=MONDAY)["site.json"])[
        "lines"
    ]


def test_site_json_says_which_globe_lines_a_site_has():
    assert site_lines(with_shape(fixture_files("branching"))) == "shapes"
    assert site_lines(fixture_files("branching")) == "stops"
    assert site_lines(fixture_files("branching"), feed=None) == ""


def test_map_none_leaves_map_data_out():
    files = build(fixture_files("branching"), map="none")
    assert "map.json" not in files
    assert 'class="route-data"' not in files["4/index.html"]
    assert 'class="card system' not in files["index.html"]
    # The accordion still needs the script.
    assert '<script type="module" src="map.js"></script>' in files["index.html"]


def test_vehicles_from_the_catalog_when_up():
    feed = CatalogFeed(
        feedId="f-0123456789",
        name="Test",
        urls={
            "scheduled": ("https://example.org/g.zip",),
            "vehicles": ("https://example.org/vp.pb",),
        },
        roleState={"vehicles": "up"},
    )
    site = Site(slug="test", feed=feed.feed_id, catalog=feed)
    built = build_site(make_zip(fixture_files("branching")), site, today=MONDAY)
    data = route_data(built["4/index.html"].decode())
    assert data["rt"]["url"] == "https://example.org/vp.pb"
    assert data["rt"]["routes"] == ["R"]
    assert json.loads(built["map.json"])["rt"] == "https://example.org/vp.pb"
    down = feed.model_copy(update={"role_state": {"vehicles": "down"}})
    assert Site(slug="test", feed=feed.feed_id, catalog=down).vehicles_url() is None


def test_live_times_from_the_catalog_when_up():
    feed = CatalogFeed(
        feedId="f-0123456789",
        name="Test",
        urls={
            "scheduled": ("https://example.org/g.zip",),
            "trip_updates": ("https://example.org/tu.pb",),
        },
        roleState={"trip_updates": "up"},
    )
    site = Site(slug="test", feed=feed.feed_id, catalog=feed)
    built = build_site(make_zip(fixture_files("amenities")), site, today=MONDAY)
    page = built["7/index.html"].decode()
    assert '<div class="rt-data" data-src="live.json" hidden></div>' in page
    live = json.loads(built["7/live.json"])
    assert {k: live[k] for k in ("url", "tz", "fmt")} == {
        "url": "https://example.org/tu.pb",
        "tz": "America/New_York",
        "fmt": "12h",
    }
    # One entry per table, in page order, lined up with its rows and columns
    tables = re.findall(r'<table class="timetable".*?</table>', page, re.S)
    assert len(live["tables"]) == len(tables)
    for table, data in zip(tables, live["tables"], strict=True):
        rows = table.split("<tbody>", 1)[1].count('<th scope="row"')
        assert data["trips"] == ["t1", "t2", "t3"]
        assert len(data["stops"]) == rows
        assert all(len(times) == rows for times in data["sched"])
        assert data["sched"][0] == [8 * 60, 10, 10]
    # The accordion copies the route body, so the icon sprite must be inside it
    assert page.index("data-route-body") < page.index('id="i-wheelchair"')
    # Without trip updates the schedule still marks each trip's next stop
    plain = build(fixture_files("amenities"))
    page = plain["7/index.html"]
    assert '<div class="rt-data" data-src="live.json" hidden></div>' in page
    assert json.loads(plain["7/live.json"])["url"] is None


def test_live_times_list_each_columns_services():
    files = build(fixture_files("calendar-dates-only"))
    route = next(path for path in files if path.endswith("/live.json"))
    live = json.loads(files[route])
    assert len(live["svc"]) == len(live["tables"])
    for svc, table in zip(live["svc"], live["tables"], strict=True):
        assert len(svc) == len(table["trips"])
        assert all(len(services) == 1 for services in svc)
    # Days since 1970-01-01, then the gaps between them
    sat = [0, -1, "0000000", [20736, 4, 3], []]
    assert sat in live["services"]


def test_live_times_are_route_zone_times_from_the_service_day():
    live = json.loads(build(fixture_files("overnight"))["1/live.json"])
    (table,) = live["tables"]
    late = table["sched"][table["trips"].index("late")]
    # 23:40, 23:55, then 24:10 shown as 23:10 Central; shifts add the zone back
    assert late == [23 * 60 + 40, 15, 15]
    assert table["shifts"] == [0, 0, -60]


def test_script_json_cannot_close_the_script():
    assert script_json({"name": "</script>"}) == '{"name":"\\u003c/script>"}'
