import json
from datetime import date
from pathlib import Path

from jsonschema import Draft202012Validator

from gtfs_zone_timetable_sites.build import build_root
from gtfs_zone_timetable_sites.data.root import root_data

ROOT = Path(__file__).parent.parent
VALIDATOR = Draft202012Validator(
    json.loads((ROOT / "schema/site-data.schema.json").read_text())
)
COUNTS = {"noLine": 1, "stopLinesOnly": 0, "noPlace": 2}
US = {"country_code": "US", "country": "United States"}

SUMMARIES = [
    {
        "slug": "a",
        "title": "Alpha",
        "titles": {"en": "Alpha", "fr": "Alpha FR"},
        "languages": ["en", "fr"],
        "source": "example.org: a.zip",
        "routes": 2,
        "valid_from": "2026-01-01",
        "valid_through": "2026-12-01",
        "generated": "2026-10-05",
        "lat": 42.36,
        "lon": -71.06,
    }
    | US,
    {"slug": "b", "title": "bravo", "routes": 0, "subdivision": "Atlantis"} | US,
    {"slug": "c", "title": "Charlie", "routes": 3, "valid_through": "2026-02-01"},
    {"slug": "f", "title": "Feed only", "feed_only": True} | US,
]
OUTCOMES = {"b": {"outcome": "http_error", "detail": "HTTP 404"}}


def test_root_data_validates_and_is_date_free():
    doc = json.loads(root_data(SUMMARIES, OUTCOMES, COUNTS))
    VALIDATOR.validate(doc)
    assert doc["counts"] == COUNTS
    # By code, other last; feed pages are not listed.
    assert [c["key"] for c in doc["countries"]] == ["us", "other"]
    us = doc["countries"][0]
    assert us["name"] == "United States"
    assert us["boundaries"]["source"].startswith("United States Census Bureau")
    # Named subdivisions by name, unnamed last.
    assert [(g["id"], g["name"]) for g in us["subdivisions"]] == [
        ("", "Atlantis"),
        ("US-MA", "Massachusetts"),
    ]
    alpha = us["subdivisions"][1]["sites"][0]
    assert alpha == {
        "slug": "a",
        "title": "Alpha",
        "titles": {"en": "Alpha", "fr": "Alpha FR"},
        "languages": ["en", "fr"],
        "source": "example.org: a.zip",
        "routes": 2,
        "service": {"start": "2026-01-01", "end": "2026-12-01"},
        "available": True,
        "built": True,
    }
    bravo = us["subdivisions"][0]["sites"][0]
    assert bravo["available"] is False and bravo["built"] is False
    assert (bravo["outcome"], bravo["detail"]) == ("http_error", "HTTP 404")
    # Service that has ended is still available: expiry is set in the browser.
    other = doc["countries"][1]
    assert "boundaries" not in other and "name" not in other
    assert other["subdivisions"][0]["sites"][0]["available"] is True


def test_root_data_orders_available_first_then_by_title():
    summaries = [
        {"slug": "z", "title": "Zulu", "routes": 1, "valid_through": "2026-01-01"},
        {"slug": "y", "title": "alpha", "routes": 0},
        {"slug": "x", "title": "Bravo", "routes": 1, "valid_through": "2027-01-01"},
    ]
    doc = json.loads(root_data(summaries, {}, COUNTS))
    sites = doc["countries"][0]["subdivisions"][0]["sites"]
    assert [s["slug"] for s in sites] == ["x", "z", "y"]


def test_root_data_is_the_same_bytes_for_the_same_input():
    assert root_data(SUMMARIES, OUTCOMES, COUNTS) == root_data(
        list(reversed(SUMMARIES)), OUTCOMES, COUNTS
    )


def test_build_root_writes_root_data_whatever_the_date():
    first = build_root(SUMMARIES, date(2026, 3, 2), outcomes=OUTCOMES)
    later = build_root(SUMMARIES, date(2027, 3, 1), outcomes=OUTCOMES)
    assert first["_data/root.json"] == later["_data/root.json"]
    doc = json.loads(first["_data/root.json"])
    assert doc["counts"] == {"noLine": 0, "stopLinesOnly": 0, "noPlace": 0}
