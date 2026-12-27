import gzip
import json
from datetime import timedelta

import pytest
from conftest import fixture_files, fixture_zip, make_zip
from test_publish import TODAY, FakeStore, FakeZips, client, stored_entry

from gtfs_zone_timetable_sites.config import CatalogFeed, RouteFilter, Site
from gtfs_zone_timetable_sites.data.lines import lines_box
from gtfs_zone_timetable_sites.data.writer import sha256_of
from gtfs_zone_timetable_sites.pipeline import data
from gtfs_zone_timetable_sites.pipeline.data import (
    DATA_FAILED,
    data_content_key,
    data_state_key,
    publish_data,
    publish_failed,
    run_data_shard,
)

httpx = pytest.importorskip("httpx")

SITE = Site(slug="s", url="https://x/g.zip")


def no_http(request):
    raise AssertionError(f"unexpected request {request.url}")


def publish(store, zips, site=SITE, previous=None, sha="abc", handler=no_http):
    return publish_data(
        store,
        client(handler),
        site,
        previous,
        None,
        zips,
        stored_entry(sha256=sha),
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


def test_a_key_of_another_data_revision_rebuilds_the_site_once():
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("blocks")})
    entry = publish(store, zips)["entry"]
    unrevised = {k: v for k, v in entry["key"].items() if k != "revision"}
    rebuilt = publish(store, zips, previous=entry | {"key": unrevised})
    assert rebuilt["parsed"] and rebuilt["entry"] == entry
    assert not publish(store, zips, previous=rebuilt["entry"])["parsed"]


def test_data_built_before_values_were_trimmed_is_built_again():
    padded = fixture_files("blocks")
    padded["stops.txt"] = (
        "stop_id,stop_name,stop_lat,stop_lon,stop_timezone\n"
        "A,Alpha,42.0,-73.0,America/Costa_Rica \n"
    )
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": make_zip(padded)})
    entry = publish(store, zips)["entry"]
    route, index = "_data/v1/s/routes/1.json", "_data/v1/s/index.json"
    trimmed = store.objects[route]
    # What revision 1 left in the bucket for the same zip.
    untrimmed = trimmed.replace(b"America/Costa_Rica", b"America/Costa_Rica ")
    assert untrimmed != trimmed
    store.objects[route] = untrimmed
    store.objects[index] = store.objects[index].replace(
        sha256_of(trimmed).encode(), sha256_of(untrimmed).encode()
    )
    stale = entry | {"key": entry["key"] | {"revision": 1}}
    publish(store, zips, previous=stale)
    assert store.objects[route] == trimmed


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


def shard_runner(store, zips):
    calls = []

    def run(sha, today=TODAY):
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

        return run_data_shard(store, 0, [SITE], one, today, "1", stored)

    return run, calls


def test_run_data_shard_skips_a_failure_until_the_zip_changes():
    store = FakeStore()
    zips = FakeZips(
        {"gtfs/bad.zip": b"not a zip", "gtfs/abc.zip": fixture_zip("blocks")}
    )
    run, calls = shard_runner(store, zips)
    _, failures, skipped = run("bad")
    assert failures["s"].startswith("FeedProblem: not_zip") and not skipped
    _, failures, skipped = run("bad")
    assert skipped == ["s"] and calls == ["s"]
    results, failures, skipped = run("abc")
    assert results["s"]["parsed"] and not failures and not skipped
    state = json.loads(store.objects[data_state_key(0)])
    assert "error" not in state["s"]


def test_run_data_shard_retries_a_failure_after_a_week():
    store = FakeStore()
    run, calls = shard_runner(store, FakeZips({"gtfs/bad.zip": b"not a zip"}))
    run("bad")
    _, _, skipped = run("bad", TODAY + timedelta(days=6))
    assert skipped == ["s"]
    _, failures, skipped = run("bad", TODAY + timedelta(days=7))
    assert not skipped and "s" in failures and calls == ["s", "s"]


def test_run_data_shard_writes_the_content_report_and_failed_list():
    store = FakeStore()
    zips = FakeZips({"gtfs/bad.zip": b"<html>", "gtfs/abc.zip": fixture_zip("blocks")})
    run, _ = shard_runner(store, zips)
    run("bad")
    entry = json.loads(store.objects[data_content_key(0)])["s"]
    assert entry["outcome"] == "not_zip" and entry["detail"] == "html"
    assert entry["since"] == entry["checked"] == TODAY.isoformat()
    failed = publish_failed(store, {"s"})
    assert failed["s"]["outcome"] == "not_zip"
    assert json.loads(store.objects[DATA_FAILED]) == failed
    assert publish_failed(store, set()) == {}

    run("abc", TODAY + timedelta(days=8))
    entry = json.loads(store.objects[data_content_key(0)])["s"]
    assert entry["outcome"] == "ok" and entry["sha256"] == sha256_of(
        fixture_zip("blocks")
    )
    assert entry["since"] == (TODAY + timedelta(days=8)).isoformat()
    assert publish_failed(store, {"s"}) == {}


def test_unchanged_site_keeps_its_content_facts():
    store = FakeStore()
    run, _ = shard_runner(store, FakeZips({"gtfs/abc.zip": fixture_zip("blocks")}))
    first, _, _ = run("abc")
    again, _, _ = run("abc", TODAY + timedelta(days=1))
    assert not again["s"]["parsed"]
    assert again["s"]["content"] == first["s"]["content"]
    entry = json.loads(store.objects[data_content_key(0)])["s"]
    assert entry["checked"] == (TODAY + timedelta(days=1)).isoformat()
    assert entry["since"] == TODAY.isoformat()


LINED = SITE.model_copy(update={"feed": "f-0000000001"})


def test_lines_are_written_with_the_data_and_only_when_changed():
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("branching")})
    first = publish(store, zips, LINED)
    lines = gzip.decompress(store.objects["_lines/s.geojsonl.gz"]).decode()
    feature = json.loads(lines.splitlines()[0])
    assert feature["properties"]["f"] == "f-0000000001"
    assert first["entry"]["lines"] == sha256_of(store.objects["_lines/s.geojsonl.gz"])
    assert first["entry"]["box"] == lines_box(lines.encode())
    store.puts.clear()
    renamed = LINED.model_copy(update={"title": "Renamed"})
    publish(store, zips, renamed, first["entry"])
    assert "_lines/s.geojsonl.gz" not in store.puts


def test_unchanged_site_without_a_box_gets_one_from_its_stored_lines():
    store = FakeStore()
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("branching")})
    first = publish(store, zips, LINED)["entry"]
    box = first.pop("box")
    assert box
    again = publish(store, zips, LINED, first)
    assert not again["parsed"] and again["entry"]["box"] == box


def test_site_without_a_feed_id_has_no_lines():
    store = FakeStore({"_lines/s.geojsonl.gz": b"old"})
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("branching")})
    result = publish(store, zips)
    assert result["entry"]["lines"] is None
    assert result["entry"]["box"] is None
    assert "_lines/s.geojsonl.gz" not in store.objects


def test_run_data_shard_deletes_the_data_of_sites_that_left():
    store = FakeStore(
        {
            data_state_key(0): json.dumps(
                {"gone": {"key": {}, "lines": "abc"}}
            ).encode(),
            "_data/v1/gone/index.json": b"{}",
            "_data/v1/gone/routes/a.json": b"{}",
            "_lines/gone.geojsonl.gz": b"x",
        }
    )
    run_data_shard(
        store,
        0,
        [SITE],
        lambda site: {"entry": {"key": {}}, "content": {}},
        TODAY,
        "1",
    )
    assert not store.list_keys("_data/v1/gone/")
    assert "_lines/gone.geojsonl.gz" not in store.objects
    assert set(json.loads(store.objects[data_state_key(0)])) == {"s"}


def built(site):
    return {"entry": {"key": {}}, "content": {}}


def test_a_site_that_left_without_lines_has_none_deleted(garage):
    garage.put(data_state_key(0), json.dumps({"gone": {"stub": "abc"}}).encode())
    garage.put("_data/v1/gone/index.json", b"{}")
    run_data_shard(garage, 0, [SITE], built, TODAY, "1")
    assert garage.requested == ["_data/v1/gone/index.json"]
    assert not garage.list_keys("_data/v1/gone/")
    assert set(json.loads(garage.get(data_state_key(0)))) == {"s"}


def test_a_run_that_failed_after_deleting_succeeds_when_run_again(garage, monkeypatch):
    old = {"a": {"lines": "abc"}, "b": {"stub": "abc"}}
    garage.put(data_state_key(0), json.dumps(old).encode())
    garage.put("_data/v1/a/index.json", b"{}")
    garage.put("_data/v1/b/index.json", b"{}")
    garage.put("_lines/a.geojsonl.gz", b"x")

    sites = [SITE, SITE.model_copy(update={"slug": "t"})]

    def run():
        run_data_shard(garage, 0, sites, built, TODAY, "1")

    def fail(store, key, value):
        raise RuntimeError("state not saved")

    with monkeypatch.context() as patch:
        patch.setattr(data, "put_json", fail)
        with pytest.raises(RuntimeError, match="state not saved"):
            run()
    assert garage.list_keys() == {data_state_key(0)}
    assert json.loads(garage.get(data_state_key(0))) == old
    run()
    assert set(json.loads(garage.get(data_state_key(0)))) == {"s", "t"}


CATALOGED = SITE.model_copy(
    update={
        "feed": "f-0000000001",
        "catalog": CatalogFeed(feedId="f-0000000001", name="Test Transit"),
    }
)


def catalog_of(store, slug="s"):
    return json.loads(store.objects[f"_data/v1/{slug}/catalog.json"])


def test_a_site_that_never_built_gets_a_stub_its_data_replaces():
    store = FakeStore()
    zips = FakeZips(
        {"gtfs/bad.zip": b"not a zip", "gtfs/abc.zip": fixture_zip("blocks")}
    )
    run, _ = shard_runner(store, zips)
    run("bad")
    assert data_keys(store) == {"_data/v1/s/index.json", "_data/v1/s/catalog.json"}
    assert catalog_of(store)["site"]["noSite"] == {
        "reason": "failed",
        "outcome": "not_zip",
    }
    assert json.loads(store.objects["_data/v1/s/index.json"])["sha256"] is None
    store.puts.clear()
    run("bad")
    assert store.puts == [data_state_key(0), data_content_key(0)]
    run("abc", TODAY + timedelta(days=7))
    assert "_data/v1/s/summary.json" in store.objects
    assert "noSite" not in catalog_of(store)["site"]
    assert "stub" not in json.loads(store.objects[data_state_key(0)])["s"]


def test_a_site_that_built_once_keeps_its_data_when_it_fails():
    store = FakeStore()
    zips = FakeZips(
        {"gtfs/bad.zip": b"not a zip", "gtfs/abc.zip": fixture_zip("blocks")}
    )
    run, _ = shard_runner(store, zips)
    run("abc")
    run("bad")
    assert "_data/v1/s/summary.json" in store.objects
    assert "noSite" not in catalog_of(store)["site"]


def test_feeds_without_a_site_get_stubs_written_when_they_change():
    store = FakeStore()
    page = CATALOGED.model_copy(update={"slug": "p"})

    def run(pages, today=TODAY):
        return run_data_shard(store, 0, [], no_http, today, "1", pages=pages)

    run([page])
    assert catalog_of(store, "p")["site"]["noSite"] == {"reason": "filtered"}
    assert set(store.list_keys("_data/v1/p/")) == {
        "_data/v1/p/index.json",
        "_data/v1/p/catalog.json",
    }
    state = json.loads(store.objects[data_state_key(0)])
    assert state["p"] == {"stub": sha256_of(store.objects["_data/v1/p/index.json"])}
    store.puts.clear()
    run([page])
    assert store.puts == [data_state_key(0), data_content_key(0)]
    run([page.model_copy(update={"title": "Renamed"})])
    assert catalog_of(store, "p")["site"]["title"] == "Renamed"
    run([page.model_copy(update={"slug": "q"})])
    assert not store.list_keys("_data/v1/p/")


def test_a_site_the_filter_drops_becomes_a_stub():
    store = FakeStore()
    site = LINED.model_copy(update={"catalog": CATALOGED.catalog})
    zips = FakeZips({"gtfs/abc.zip": fixture_zip("branching")})
    first = publish(store, zips, site)
    store.objects[data_state_key(0)] = json.dumps({"s": first["entry"]}).encode()
    run_data_shard(store, 0, [], no_http, TODAY, "1", pages=[site])
    assert data_keys(store) == {"_data/v1/s/index.json", "_data/v1/s/catalog.json"}
    assert "_lines/s.geojsonl.gz" not in store.objects
    assert set(json.loads(store.objects[data_state_key(0)])["s"]) == {"stub"}
