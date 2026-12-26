import json
import re
from pathlib import Path

import pytest
from conftest import FIXTURES, fixture_files, fixture_zip, make_zip
from freezegun import freeze_time
from jsonschema import Draft202012Validator

from gtfs_zone_timetable_sites.config import (
    CatalogFeed,
    OverlapCounts,
    OverlapLink,
    OverlapSide,
    RouteFilter,
    SharedAgency,
    Site,
)
from gtfs_zone_timetable_sites.data.fares import reachable_legs
from gtfs_zone_timetable_sites.data.lines import polyline
from gtfs_zone_timetable_sites.data.schema import DATA_SCHEMA
from gtfs_zone_timetable_sites.data.writer import (
    CATALOG,
    INDEX,
    catalog_file,
    index_file,
    sha256_of,
    site_data,
    stub_files,
)
from gtfs_zone_timetable_sites.gtfs.reader import FareLegRule, Fares

ROOT = Path(__file__).parent.parent
SCHEMA = json.loads((ROOT / "schema/site-data.schema.json").read_text())
VALIDATOR = Draft202012Validator(SCHEMA)
FIXTURE_NAMES = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())

SIDE = OverlapSide(segments=10, segmentsFound=8, stops=5, stopsFound=5)
CATALOG_FEED = CatalogFeed.model_validate(
    {
        "feedId": "f-0123456789",
        "name": "Test Transit",
        "urls": {
            "scheduled": ["https://x/g.zip"],
            "trip_updates": ["https://x/tu.pb"],
        },
        "roleState": {"scheduled": "up", "trip_updates": "up"},
        "state": "up",
        "since": "2026-01-01",
        "country_code": "US",
        "staticBytes": 1234,
        "content": {"state": "ok", "since": "2026-01-01", "checked": "2026-10-05"},
        "rows": [
            {
                "rowId": "tl:f-test",
                "feedId": "f-test",
                "catalog": "transitland",
                "scheduledUrl": "https://x/g.zip",
                "check": {"state": "up", "code": 200, "since": "2026-01-01"},
            }
        ],
        "agencies": ["Test Transit"],
        "agencyCount": 1,
    }
)
OVERLAP = OverlapLink(
    kind="shares",
    agencies=(
        SharedAgency(
            name="Test Transit",
            score=0.5,
            counts=OverlapCounts(here=SIDE, there=SIDE),
        ),
    ),
    name="Other",
    slug="other",
    agency_count=2,
    content={"routes": 3, "checked": "2026-10-05"},
)


def site(**fields):
    return Site(slug="s", feed="f-0123456789", catalog=CATALOG_FEED, **fields)


def errors(path, body):
    doc = json.loads(body)
    return [f"{path}: {e.json_path}: {e.message}" for e in VALIDATOR.iter_errors(doc)]


def test_data_schema_matches_the_typescript():
    ts = (ROOT / "schema/site-data.ts").read_text()
    assert re.search(r"DATA_SCHEMA = (\d+);", ts)[1] == str(DATA_SCHEMA)
    assert SCHEMA["$defs"]["DataIndex"]["properties"]["schema"]["const"] == DATA_SCHEMA


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_every_file_validates(name):
    files = site_data(fixture_zip(name), site(overlaps=(OVERLAP,)))
    assert {INDEX, CATALOG, "summary.json", "map.json"} <= set(files)
    assert any(path.startswith("routes/") for path in files)
    assert [e for path, body in files.items() for e in errors(path, body)] == []


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_a_second_run_gives_the_same_bytes(name):
    assert site_data(fixture_zip(name), site()) == site_data(fixture_zip(name), site())


@pytest.mark.parametrize("name", ["overnight", "calendar-dates-only", "fares-v2"])
def test_nothing_depends_on_the_date(name):
    # Zipped once: a zip member's mtime is the clock's.
    body = fixture_zip(name)
    runs = []
    for day in ("2020-01-01", "2026-10-05", "2040-06-30"):
        with freeze_time(day):
            runs.append(site_data(body, site()))
    assert runs[0] == runs[1] == runs[2]


def test_index_lists_every_file_and_hashes_them():
    files = site_data(fixture_zip("blocks"), site())
    index = json.loads(files[INDEX])
    assert index["files"] == {
        path: sha256_of(body) for path, body in files.items() if path != INDEX
    }
    lines = "".join(f"{p} {h}\n" for p, h in sorted(index["files"].items()))
    assert index["hash"] == sha256_of(lines.encode())
    assert files[INDEX] == index_file("s", index["sha256"], index["files"])


def test_whole_service_keeps_every_trip_and_service():
    files = site_data(fixture_zip("calendar-dates-only"), site())
    route = json.loads(next(b for p, b in files.items() if p.startswith("routes/")))
    summary = json.loads(files["summary.json"])
    assert len(route["trips"]["id"]) == summary["counts"]["trips"]
    first, last, weekdays, added, removed = route["services"][0]
    assert (first, last, weekdays) == (0, -1, "0000000") and added and not removed


def test_catalog_leaves_out_what_moves_daily():
    view = json.loads(catalog_file(site(overlaps=(OVERLAP,))))
    assert view["feed"]["content"] == {"state": "ok", "since": "2026-01-01"}
    assert view["overlaps"][0]["content"] == {"routes": 3}
    assert view["site"]["tripUpdatesUrl"] == "https://x/tu.pb"
    assert view["feed"]["countryCode"] == "US"


def test_route_filter_drops_routes_and_marks_the_site():
    full = site_data(fixture_zip("blocks"), site())
    kept = site_data(fixture_zip("blocks"), site(routes=RouteFilter(route_ids=("R",))))
    assert sorted(p for p in full if p.startswith("routes/")) == [
        "routes/1.json",
        "routes/2.json",
    ]
    assert sorted(p for p in kept if p.startswith("routes/")) == ["routes/1.json"]
    assert json.loads(kept[CATALOG])["site"]["filtered"]


def test_translations_by_language_and_record():
    files = site_data(fixture_zip("languages"), site())
    summary = json.loads(files["summary.json"])
    assert summary["languages"]["offered"][0] == summary["languages"]["default"]
    routes = [json.loads(b) for p, b in files.items() if p.startswith("routes/")]
    assert any("translations" in r for r in routes)
    for rows in summary.get("translations", {}).values():
        assert set(rows) <= {
            f"{t}.{f}"
            for t, f in [
                ("agency", "agency_name"),
                ("agency", "agency_url"),
                ("agency", "agency_phone"),
                ("routes", "route_short_name"),
                ("routes", "route_long_name"),
                ("routes", "route_desc"),
                ("routes", "route_url"),
                ("feed_info", "feed_publisher_name"),
                ("feed_info", "feed_publisher_url"),
                ("feed_info", "feed_version"),
            ]
        }


def test_zone_fares_keep_stop_zones():
    files = site_data(fixture_zip("fares-zone-v1"), site())
    route = json.loads(files["routes/line.json"])
    assert "zone" in route["stops"] and route["fares"]["v1"]["rules"]
    flat = site_data(fixture_zip("fares-flat-v1"), site())
    assert all(
        "zone" not in json.loads(b)["stops"]
        for p, b in flat.items()
        if p.startswith("routes/")
    )


def test_fares_name_every_routes_agency_and_network():
    fares = json.loads(site_data(fixture_zip("fares-v2"), site())["fares.json"])
    assert fares["routes"] == {"B1": ["a", "bus"], "CR": ["a", "rail"]}


def test_stop_areas_by_stop():
    files = site_data(fixture_zip("fares-v2"), site())
    route = json.loads(files["routes/commuter-rail.json"])
    assert route["fares"]["v2"]["stopAreas"] == {"A": ["z1"], "B": ["z1"], "C": ["z2"]}
    fares = json.loads(files["fares.json"])
    assert fares["v2"]["stopAreas"] == {"A": ["z1"], "B": ["z1"], "C": ["z2"]}


def test_flex_places_and_booking_rules():
    files = site_data(fixture_zip("flex"), site())
    route = json.loads(files["routes/dial-a-ride.json"])
    assert route["flex"]["bookingRules"]
    assert any(p.get("flex") for p in route["patterns"])


def test_polyline_encodes_googles_example():
    points = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
    assert polyline(points) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def test_a_parent_index_of_zero_is_kept():
    files = {
        "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n"
        "a,A,https://a,UTC\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,location_type,"
        "parent_station\nP,Station,1,1,1,\nA,Platform A,1,1,0,P\n"
        "B,Platform B,1.1,1,0,P\n",
        "routes.txt": "route_id,route_short_name,route_long_name,route_type\nR,1,,3\n",
        "trips.txt": "route_id,service_id,trip_id\nR,S,t\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
        "t,08:00:00,08:00:00,A,1\nt,08:10:00,08:10:00,B,2\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,"
        "saturday,sunday,start_date,end_date\nS,1,1,1,1,1,0,0,20260101,20261231\n",
    }
    route = json.loads(site_data(make_zip(files), site())["routes/1.json"])
    assert route["stops"]["id"] == ["P", "A", "B"]
    assert route["stops"]["parent"] == [None, 0, 0]


@pytest.mark.parametrize(
    "no_site", [{"reason": "filtered"}, {"reason": "failed", "outcome": "memory"}]
)
def test_a_stub_is_a_catalog_and_an_index(no_site):
    files = stub_files(site(overlaps=(OVERLAP,)), no_site)
    assert set(files) == {INDEX, CATALOG}
    assert [e for path, body in files.items() for e in errors(path, body)] == []
    catalog = json.loads(files[CATALOG])
    assert catalog["site"]["noSite"] == no_site and catalog["site"]["index"]
    index = json.loads(files[INDEX])
    assert index["sha256"] is None
    assert index["files"] == {CATALOG: sha256_of(files[CATALOG])}


def test_a_built_site_has_no_no_site():
    files = site_data(fixture_zip("blocks"), site())
    assert "noSite" not in json.loads(files[CATALOG])["site"]


def test_a_stub_is_the_same_whatever_the_date_and_keeps_when_its_feed_went_down():
    down = CATALOG_FEED.model_copy(update={"state": "down", "since": "2026-01-01"})
    stub = Site(slug="s", feed=down.feed_id, catalog=down)
    catalog = json.loads(stub_files(stub, {"reason": "filtered"})[CATALOG])
    assert catalog["site"]["index"]
    assert (catalog["feed"]["state"], catalog["feed"]["since"]) == (
        "down",
        "2026-01-01",
    )


def test_a_routes_leg_rules_are_those_its_stops_can_match():
    def leg(network, start, end, product, priority=None):
        return FareLegRule("", network, start, end, "", "", product, priority, False)

    fares = Fares(stop_areas={"a": ("A",), "b": ("B",), "c": ("C",), "d": ("D",)})
    here = [leg("", "a", "b", "p1"), leg("", "", "", "p2")]
    # The first shows a's rules shadow the empty from_area_id's; the second
    # says nothing the first does not.
    away = [leg("", "a", "c", "p3"), leg("", "a", "d", "p4")]
    network = [leg("n", "c", "d", "p5"), leg("n", "d", "c", "p6")]
    priority = [leg("", "c", "d", "p7", 1)]
    legs = [*here, *away, *network, *priority]
    kept = reachable_legs(fares, legs, ["A", "B"])
    assert [rule.fare_product_id for rule in kept] == ["p1", "p2", "p3", "p5", "p7"]


STOPS = "stop_id,stop_name,stop_lat,stop_lon,parent_station,location_type\n"


@pytest.mark.parametrize(
    ("rows", "parents"),
    [
        # An unquoted carriage return ends Bravo's name: the rest of its row
        # is a row with no stop_id.
        (
            "A,Alpha,42,-73,,\r\nB,Bravo\r,42,-73,,\r\nS1,One,42,-73,,\r\n",
            {"A": None, "B": None, "S1": None},
        ),
        ("A,Alpha,42,-73,A,0\nB,Bravo,42,-73,,0\n", {"A": None, "B": None}),
        (
            "S1,One,42,-73,S,0\nS,Central,42,-73,T,1\nT,Main,42,-73,S,1\n",
            {"S1": "S", "S": None},
        ),
    ],
    ids=["no-stop-id", "own-parent", "two-stop-loop"],
)
def test_parent_stations_that_lead_back_to_themselves(rows, parents):
    zipped = make_zip(fixture_files("blocks") | {"stops.txt": STOPS + rows})
    files = site_data(zipped, site())
    assert [e for path, body in files.items() for e in errors(path, body)] == []
    found = {}
    for path, body in files.items():
        if path.startswith("routes/"):
            stops = json.loads(body)["stops"]
            ids = stops["id"]
            links = stops.get("parent") or [None] * len(ids)
            found |= {
                stop_id: None if parent is None else ids[parent]
                for stop_id, parent in zip(ids, links, strict=True)
            }
    assert parents.items() <= found.items()
    assert "" not in found
