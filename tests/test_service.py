from datetime import date

from conftest import fixture_zip, make_zip

from gtfs_zone_timetable_sites.gtfs.reader import read_feed
from gtfs_zone_timetable_sites.gtfs.service import (
    Services,
    service_rule,
)


def test_service_bounds_widen_by_added_dates():
    feed = read_feed(fixture_zip("overnight"))
    feed.calendar_dates["EXTRA"] = {date(2026, 10, 13): True}
    services = Services(feed)
    assert services.first(["EXTRA"]) == services.last(["EXTRA"]) == date(2026, 10, 13)
    assert services.first(["NONE"]) is None


def weekday_feed() -> bytes:
    """Weekday trips, a Friday-only trip, a trip issued under two trip_ids,
    and a trip retimed at its last stop from Oct 12."""
    trips = {
        "w1": ("WK_A", "06:00", "06:10"),
        "w1b": ("WK_B", "06:00", "06:10"),
        "w2": ("WK", "07:00", "07:10"),
        "w3": ("WK", "08:00", "08:10"),
        "w4": ("WK", "09:00", "09:10"),
        "w5": ("WK", "10:00", "10:10"),
        "fri": ("FRI", "11:00", "11:10"),
        "old": ("WK_A", "12:00", "12:10"),
        "new": ("WK_B", "12:00", "12:15"),
    }
    return make_zip(
        {
            "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n"
            "a,Test,https://example.org,America/New_York\n",
            "routes.txt": "route_id,route_short_name,route_type\nR,1,3\n",
            "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\n"
            "A,A,42,-73\nB,B,42.1,-73\n",
            "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,"
            "saturday,sunday,start_date,end_date\n"
            "WK,1,1,1,1,1,0,0,20260101,20261231\n"
            "WK_A,1,1,1,1,1,0,0,20260101,20261011\n"
            "WK_B,1,1,1,1,1,0,0,20261012,20261231\n"
            "FRI,0,0,0,0,1,0,0,20260101,20261231\n",
            "trips.txt": "route_id,service_id,trip_id\n"
            + "".join(
                f"R,{service},{trip}\n" for trip, (service, _, _) in trips.items()
            ),
            "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,"
            "stop_sequence\n"
            + "".join(
                f"{trip},{a}:00,{a}:00,A,1\n{trip},{b}:00,{b}:00,B,2\n"
                for trip, (_, a, b) in trips.items()
            ),
        }
    )


def test_service_rule():
    feed = read_feed(weekday_feed())
    assert service_rule(feed, "WK_A") == [20454, 20737, "1111100", [], []]
