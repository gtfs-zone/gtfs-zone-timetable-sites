import json
from pathlib import Path

from conftest import fixture_zip
from jsonschema import Draft202012Validator
from test_pipeline_data import publish
from test_publish import FakeStore, FakeZips

from gtfs_zone_timetable_sites.config import CatalogFeed, Site
from gtfs_zone_timetable_sites.data.root import root_facts, site_summary
from gtfs_zone_timetable_sites.data.writer import data_files, read_site
from gtfs_zone_timetable_sites.pipeline.data import (
    data_content_key,
    data_state_key,
)
from gtfs_zone_timetable_sites.pipeline.index import (
    DATA_CONTENT_INDEX,
    INDEX_MANIFEST,
    REDIRECTS,
    ROOT,
    SEARCH,
    SOURCES,
    publish_index,
    regions_key,
)

VALIDATOR = Draft202012Validator(
    json.loads(
        (Path(__file__).parent.parent / "schema/site-data.schema.json").read_text()
    )
)
FEED = CatalogFeed.model_validate(
    {
        "feedId": "f-0000000001",
        "name": "Test Transit",
        "urls": {"scheduled": ["https://x/g.zip"]},
        "roleState": {"scheduled": "up"},
        "state": "up",
        "country_code": "US",
        "country": "United States",
        "subdivision": "Massachusetts",
    }
)
BUILT = Site(slug="s", feed="f-0000000001", catalog=FEED, url="https://x/g.zip")
STUB = Site(
    slug="t",
    feed="f-0000000002",
    catalog=FEED.model_copy(update={"feed_id": "f-0000000002"}),
)
NEW = Site(
    slug="u",
    feed="f-0000000003",
    catalog=FEED.model_copy(update={"feed_id": "f-0000000003"}),
)
CATALOG = {
    "feeds": [
        {
            "i": "f-0000000001",
            "n": "Test Transit",
            "cc": "US",
            "u": {"scheduled": ["https://x/g.zip"]},
        },
        {"i": "f-0000000009", "n": "No site"},
    ]
}


def bucket_with_shard():
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("blocks")})
    entry = publish(store, zips, site=BUILT)["entry"]
    store.put(
        data_state_key(0),
        json.dumps({"s": entry, "t": {"stub": "x"}}).encode(),
    )
    store.put(
        data_content_key(0),
        json.dumps({"t": {"outcome": "http_error", "detail": "HTTP 404"}}).encode(),
    )
    return store


def run(store, stats=None):
    return publish_index(
        store,
        [BUILT, STUB, NEW],
        {"old-s": "s"},
        CATALOG,
        {"f-0000000001": "s", "f-0000000002": "t", "f-0000000003": "u"},
        stats,
        None,
    )


def test_publish_index_writes_the_site_wide_data():
    store = bucket_with_shard()
    run(store, {"generated_at": "2026-11-23T00:00:00+00:00"})
    for key in (ROOT, REDIRECTS, SOURCES):
        VALIDATOR.validate(json.loads(store.get(key)))
    root = json.loads(store.get(ROOT))
    (us,) = root["countries"]
    sites = {s["slug"]: s for g in us["subdivisions"] for s in g["sites"]}
    assert sites["s"]["built"] and sites["s"]["available"]
    assert sites["s"]["routes"] == 2 and sites["s"]["service"]
    assert sites["t"]["built"] and sites["t"]["outcome"] == "http_error"
    assert not sites["u"]["built"]
    assert root["counts"] == {"noLine": 1, "stopLinesOnly": 1, "noPlace": 1}
    redirects = json.loads(store.get(REDIRECTS))
    assert redirects["aliases"] == {"old-s": {"to": "s", "paths": [""]}}
    search = json.loads(store.get(SEARCH))
    assert [f["i"] for f in search["feeds"]] == ["s", ""]
    regions = json.loads(store.get(regions_key("us")))
    counts = {
        f["properties"]["id"]: f["properties"]["count"] for f in regions["features"]
    }
    assert counts["US-MA"] == 3
    assert json.loads(store.get(DATA_CONTENT_INDEX)) == {
        "shards": [data_content_key(0)]
    }


def test_publish_index_uploads_only_changed_files_and_deletes_dropped_ones():
    store = bucket_with_shard()
    first = run(store)
    assert first["uploaded"] == first["files"]
    store.puts.clear()
    assert run(store)["uploaded"] == 0 and store.puts == []
    # Without a stats file sources.json is no longer written.
    store.put(SOURCES, b"{}")
    manifest = json.loads(store.get(INDEX_MANIFEST))
    store.put(INDEX_MANIFEST, json.dumps(manifest | {SOURCES: "x"}).encode())
    assert run(store)["deleted"] == 1 and store.get(SOURCES) is None


def test_site_summary_titles_each_page_set_from_its_agency_names():
    files = data_files_of("languages")
    facts = root_facts(json.loads(files["summary.json"]), "fares.json" in files)
    summary = site_summary(Site(slug="l", locality="Lévis"), facts)
    assert summary["languages"][0] == "fr"
    assert summary["title"].startswith("Société de transport")
    assert summary["title"].endswith(", Lévis")
    assert summary["titles"]["en"].startswith("Transit Corporation")
    assert summary["pages"][0] == "index.html"


def data_files_of(name):
    site = Site(slug="l")
    feed, (_, sha) = read_site(fixture_zip(name), site)
    return data_files(feed, site, sha, [])
