import io
from datetime import UTC, date, datetime

import pytest
from conftest import fixture_files, make_zip
from gtfs_zone_feed_fetch.store import INDEX_KEY, Stored, index_body

from gtfs_zone_timetable_sites.config import Site
from gtfs_zone_timetable_sites.pipeline.data import checked_data
from gtfs_zone_timetable_sites.pipeline.publish import (
    FeedProblem,
    classify,
    download,
    duplicates,
    stored_entries,
)

httpx = pytest.importorskip("httpx")

TODAY = date(2026, 10, 5)


class FakeStore:
    # put runs from several threads; list.append and dict assignment are
    # atomic, so no lock is needed.
    def __init__(self, objects=None):
        self.objects = dict(objects or {})
        self.puts = []

    def list_keys(self, prefix=""):
        return {key for key in self.objects if key.startswith(prefix)}

    def get(self, key):
        return self.objects.get(key)

    def put(self, key, body):
        self.puts.append(key)
        self.objects[key] = body

    def delete(self, keys):
        for key in keys:
            self.objects.pop(key, None)


class FakeZips(FakeStore):
    def open(self, key):
        body = self.objects.get(key)
        return io.BytesIO(body) if body is not None else None


def stored_entry(url="https://x/g.zip", sha256="abc"):
    return Stored(
        url=url,
        checked="2026-10-05T09:00:00+00:00",
        outcome="not_modified",
        key=f"gtfs/{sha256}.zip",
        sha256=sha256,
        kind="zip",
        etag='"v1"',
    )


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ("FeedProblem: not_zip: html", ("not_zip", "html")),
        (
            "FeedProblem: missing_files: GTFS zip is missing stops",
            ("missing_files", "GTFS zip is missing stops"),
        ),
        (
            "HTTPStatusError: Client error '403 Forbidden' for url 'https://x'",
            ("http_error", "HTTP 403"),
        ),
        (
            "ConnectError: [Errno -2] Name",
            ("http_error", "ConnectError: [Errno -2] Name"),
        ),
        ("ReadTimeout: timed out", ("timeout", "ReadTimeout")),
        ("Timeout: no result after 900 s", ("timeout", "Timeout")),
        ("BrokenProcessPool: worker died", ("memory", "BrokenProcessPool")),
        ("MemoryError: ", ("memory", "MemoryError")),
        (
            "RuntimeError: can't start new thread",
            ("memory", "can't start new thread"),
        ),
        ("KeyError: 'x'", ("error", "KeyError: 'x'")),
    ],
)
def test_classify(error, expected):
    assert classify(error) == expected


@pytest.mark.parametrize(
    ("body", "outcome"),
    [
        (b"<!DOCTYPE html><html></html>", "not_zip: html"),
        (b"", "not_zip: empty"),
        (make_zip({"agency.txt": "agency_id\n"}), "missing_files: GTFS zip is missing"),
        (
            make_zip(
                fixture_files("branching")
                | {
                    "trips.txt": "route_id,service_id,trip_id\n",
                    "stop_times.txt": "trip_id,stop_id,stop_sequence\n",
                }
            ),
            "empty: no route has trips",
        ),
    ],
)
def test_checked_data_raises_feed_problems(body, outcome):
    site = Site(slug="s", url="https://x/g.zip")
    with pytest.raises(FeedProblem, match=outcome):
        checked_data(io.BytesIO(body), site)


def test_duplicates_keep_the_shortest_slug():
    sites = [
        Site(slug=slug, url="https://example.org/g.zip")
        for slug in ("bus-2", "bus", "bus-france", "tram", "new")
    ] + [
        Site(
            slug="bus-rail",
            url="https://example.org/g.zip",
            routes={"route_types": [2]},
        )
    ]
    contents = {
        "bus": {"sha256": "aa"},
        "bus-2": {"sha256": "aa"},
        "bus-france": {"sha256": "aa"},
        "tram": {"sha256": "bb"},
        "new": None,
        "bus-rail": {"sha256": "aa"},
    }
    assert duplicates(sites, contents) == {"bus-2", "bus-france"}


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_download_records_source_headers():
    def handler(request):
        assert "if-none-match" not in request.headers
        return httpx.Response(200, content=b"zip", headers={"ETag": '"v1"'})

    body, source = download(client(handler), "https://x/g.zip", None)
    assert body is not None
    with body:
        assert body.read() == b"zip"
    assert source == {"url": "https://x/g.zip", "etag": '"v1"', "last_modified": None}


def test_download_not_modified():
    previous = {"url": "https://x/g.zip", "etag": '"v1"', "last_modified": None}

    def handler(request):
        assert request.headers["if-none-match"] == '"v1"'
        return httpx.Response(304)

    assert download(client(handler), "https://x/g.zip", previous) == (None, previous)


def test_download_ignores_previous_for_another_url():
    previous = {"url": "https://old/g.zip", "etag": '"v1"', "last_modified": None}

    def handler(request):
        assert "if-none-match" not in request.headers
        return httpx.Response(200, content=b"zip")

    body, _ = download(client(handler), "https://x/g.zip", previous)
    assert body is not None
    with body:
        assert body.read() == b"zip"


def test_stored_entries_by_slug_only_for_stored_zips():
    index = {
        "https://x/a.zip": stored_entry("https://x/a.zip", "a"),
        "https://x/b.zip": Stored(
            url="https://x/b.zip", checked="c", outcome="too_large"
        ),
    }
    zips = FakeZips({INDEX_KEY: index_body(index, datetime.now(UTC), 100)})
    sites = [
        Site(slug="a", url="HTTPS://X:443/a.zip"),
        Site(slug="b", url="https://x/b.zip"),
        Site(slug="c", url="https://x/c.zip"),
        Site(slug="d", feed="f-0123456789"),
    ]
    assert stored_entries(zips, sites) == {"a": index["https://x/a.zip"]}
    assert stored_entries(FakeZips(), sites) == {}
