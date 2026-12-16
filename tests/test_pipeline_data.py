import json

import pytest
from conftest import fixture_files, fixture_zip, make_zip
from test_publish import FakeStore, FakeZips, client, stored_entry

from gtfs_zone_timetable_sites.config import RouteFilter, Site
from gtfs_zone_timetable_sites.data.writer import sha256_of
from gtfs_zone_timetable_sites.pipeline import data
from gtfs_zone_timetable_sites.pipeline.data import (
    data_state_key,
    publish_data,
    run_data_shard,
)

httpx = pytest.importorskip("httpx")

SITE = Site(slug="s", url="https://x/g.zip")


def no_http(request):
    raise AssertionError(f"unexpected request {request.url}")


def publish(store, zips, site=SITE, previous=None, sha="abc", handler=no_http):
    return publish_data(
        store, client(handler), site, previous, None, zips, stored_entry(sha256=sha)
    )


def data_keys(store):
    return {k for k in store.objects if k.startswith("_data/v1/s/")}


def test_first_run_uploads_every_file_index_last():
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("blocks")})
    result = publish(store, zips)
    assert result["parsed"]
    assert store.puts[-1] == "_data/v1/s/index.json"
    assert data_keys(store) == {
        "_data/v1/s/index.json",
        "_data/v1/s/summary.json",
        "_data/v1/s/catalog.json",
        "_data/v1/s/map.json",
        "_data/v1/s/routes/1.json",
        "_data/v1/s/routes/2.json",
    }
    assert result["counts"] == {"files": 6, "uploaded": 6, "deleted": 0}
    assert result["entry"]["key"]["sha256"] == "abc"
    assert result["entry"]["source"]["sha256"] == "abc"


def test_same_zip_reads_nothing_and_writes_nothing():
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("blocks")})
    first = publish(store, zips)
    zips.objects.clear()
    store.puts.clear()
    again = publish(store, zips, previous=first["entry"])
    assert not again["parsed"] and store.puts == []
    assert again["counts"]["uploaded"] == 0 and again["entry"] == first["entry"]


def test_catalog_change_writes_catalog_and_index_only():
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("blocks")})
    first = publish(store, zips)
    store.puts.clear()
    renamed = SITE.model_copy(update={"title": "Renamed"})
    again = publish(store, zips, renamed, first["entry"])
    assert not again["parsed"]
    assert store.puts == ["_data/v1/s/catalog.json", "_data/v1/s/index.json"]
    index = json.loads(store.objects["_data/v1/s/index.json"])
    assert index["hash"] != json.loads(first_index(zips))["hash"]


def first_index(zips):
    store = FakeStore()
    publish(store, zips)
    return store.objects["_data/v1/s/index.json"]


def test_new_data_schema_rereads_the_zip_and_uploads_only_changed_bytes(
    monkeypatch,
):
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("blocks")})
    first = publish(store, zips)
    store.puts.clear()
    monkeypatch.setattr(data, "DATA_SCHEMA", 2)
    again = publish(store, zips, previous=first["entry"])
    # The writer's files are byte for byte the same, so nothing is put.
    assert again["parsed"] and store.puts == []
    assert again["entry"]["key"]["schema"] == 2


def test_route_filter_change_deletes_dropped_routes():
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("blocks")})
    first = publish(store, zips)
    store.puts.clear()
    one = SITE.model_copy(update={"routes": RouteFilter(route_ids=("R",))})
    again = publish(store, zips, one, first["entry"])
    assert again["parsed"] and again["counts"]["deleted"] == 1
    assert "_data/v1/s/routes/2.json" not in store.objects
    assert set(store.puts) == {
        "_data/v1/s/summary.json",
        "_data/v1/s/catalog.json",
        "_data/v1/s/map.json",
        "_data/v1/s/index.json",
    }


def test_new_zip_uploads_only_files_whose_bytes_changed():
    files = fixture_files("blocks")
    old = fixture_zip("blocks")
    agency = files["agency.txt"].replace("https://example.org", "https://example.com")
    new = make_zip(files | {"agency.txt": agency})
    zips = FakeZips({f"gtfs/{sha256_of(z)}.zip": z for z in (old, new)})
    store = FakeStore()
    first = publish(store, zips, sha=sha256_of(old))
    store.puts.clear()
    again = publish(store, zips, previous=first["entry"], sha=sha256_of(new))
    assert again["parsed"]
    assert store.puts == ["_data/v1/s/summary.json", "_data/v1/s/index.json"]


def test_downloaded_feed_is_skipped_on_not_modified():
    store = FakeStore()
    calls = []

    def handler(request):
        calls.append(request.headers.get("if-none-match"))
        if request.headers.get("if-none-match") == '"e1"':
            return httpx.Response(304)
        return httpx.Response(
            200, content=fixture_zip("overnight"), headers={"etag": '"e1"'}
        )

    first = publish_data(store, client(handler), SITE, None)
    store.puts.clear()
    again = publish_data(store, client(handler), SITE, first["entry"])
    assert calls == [None, '"e1"']
    assert not again["parsed"] and store.puts == []


def test_run_data_shard_skips_a_failure_until_the_zip_changes():
    store = FakeStore()
    zips = FakeZips(
        {"gtfs/bad.zip": b"not a zip", "gtfs/abc.zip": fixture_zip("blocks")}
    )
    calls = []

    def run(sha):
        stored = {"s": stored_entry(sha256=sha)}

        def one(site):
            calls.append(site.slug)
            state = json.loads(store.objects.get(data_state_key(0), b"{}"))
            return publish_data(
                store,
                client(no_http),
                site,
                state.get(site.slug),
                None,
                zips,
                stored["s"],
            )

        return run_data_shard(store, 0, [SITE], one, stored)

    _, failures, skipped = run("bad")
    assert failures["s"].startswith("FeedProblem: not_zip") and not skipped
    _, failures, skipped = run("bad")
    assert skipped == ["s"] and calls == ["s"]
    results, failures, skipped = run("abc")
    assert results["s"]["parsed"] and not failures and not skipped
    state = json.loads(store.objects[data_state_key(0)])
    assert "error" not in state["s"]


def test_run_data_shard_deletes_the_data_of_sites_that_left():
    store = FakeStore(
        {
            data_state_key(0): json.dumps({"gone": {"key": {}}}).encode(),
            "_data/v1/gone/index.json": b"{}",
            "_data/v1/gone/routes/a.json": b"{}",
        }
    )
    run_data_shard(store, 0, [SITE], lambda site: {"entry": {"key": {}}})
    assert not store.list_keys("_data/v1/gone/")
    assert set(json.loads(store.objects[data_state_key(0)])) == {"s"}
