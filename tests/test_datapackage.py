"""The datapackage.json descriptors: valid against the Data Package v2 profile,
their shape, order and omissions (README.md, Pipeline)."""

import gzip
import hashlib
import json
import sys
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import obstore
import pytest
from jsonschema import Draft7Validator
from obstore.store import MemoryStore

from gtfs_zone_timetable_sites.data.schema import data_path
from gtfs_zone_timetable_sites.pipeline.bucket import Bucket, BucketSettings
from gtfs_zone_timetable_sites.pipeline.datapackage import (
    descriptor_key,
    package,
    publish_descriptors,
    tippecanoe,
    utc,
)
from gtfs_zone_timetable_sites.pipeline.index import INDEX_MANIFEST, ROOT, publish_index
from gtfs_zone_timetable_sites.pipeline.publish import lines_key
from gtfs_zone_timetable_sites.pipeline.routes import GLOBE, publish_routes

SETTINGS = BucketSettings(
    "http://garage:3900", "globe.gtfs.zone", "key", "secret", "garage"
)
REPOS = "https://github.com/gtfs-zone"
SITES = f"{REPOS}/gtfs-zone-timetable-sites"
TIMETABLES = "_data/timetables/datapackage.json"
ROUTE_LINES = "_data/route-lines/datapackage.json"
PROFILE = Draft7Validator(
    json.loads((Path(__file__).parent / "profiles/datapackage-2.0.json").read_text())
)
COPY = [
    sys.executable,
    "-c",
    "import sys; out = next(a for a in sys.argv if a.startswith('--output='));"
    " open(out.split('=', 1)[1], 'wb').write(sys.stdin.buffer.read())",
]


class Recorder(Bucket):
    def __init__(self, store):
        super().__init__(SETTINGS, store=store)
        self.puts = []

    def put(self, key, *args, **kwargs):
        self.puts.append(key)
        super().put(key, *args, **kwargs)


@pytest.fixture
def store():
    return MemoryStore()


@pytest.fixture
def bucket(store):
    bucket = Recorder(store)
    publish_index(bucket, [], {}, None, {}, None, None)
    return bucket


def with_tiles(bucket, tmp_path):
    line = {
        "type": "Feature",
        "properties": {"f": "f-1", "c": "#ff0000", "s": 1, "z": 20991231},
        "geometry": {"type": "LineString", "coordinates": [[11, 12], [11.1, 12]]},
    }
    bucket.put(lines_key("a"), gzip.compress(json.dumps(line).encode() + b"\n"))
    publish_routes(bucket, tmp_path, COPY)


def written(bucket, key):
    return utc(bucket.stat(key)[1])


def doc_of(bucket, key):
    return json.loads(bucket.get(key))


def installed(name):
    return {"name": name, "url": f"{REPOS}/{name}", "version": version(name)}


@pytest.fixture
def fake_tippecanoe(tmp_path, monkeypatch):
    """A tippecanoe on PATH that prints its version on stderr, as the real
    one does."""
    binary = tmp_path / "bin" / "tippecanoe"
    binary.parent.mkdir()
    binary.write_text("#!/bin/sh\necho 'tippecanoe v2.53.0' >&2\n")
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(binary.parent), prepend=":")


def test_describes_both_datasets_from_what_the_bucket_holds(
    bucket, tmp_path, fake_tippecanoe
):
    with_tiles(bucket, tmp_path)
    bucket.puts.clear()
    publish_descriptors(bucket)
    assert bucket.puts == [TIMETABLES, ROUTE_LINES]
    root = bucket.get(ROOT)
    pointer = bucket.get(GLOBE)
    globe = json.loads(pointer)
    tiles, tags = data_path(globe["tiles"]), data_path(globe["tags"])
    assert doc_of(bucket, TIMETABLES) == {
        "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
        "name": "timetables",
        "id": "https://gtfs.zone/data/timetables/",
        "title": "Timetables",
        "homepage": "https://gtfs.zone/data/timetables/",
        "created": written(bucket, INDEX_MANIFEST),
        "resources": [
            {
                "name": "root",
                "path": f"https://globe.gtfs.zone/{ROOT}",
                "format": "json",
                "mediatype": "application/json",
                "bytes": len(root),
                "hash": f"sha256:{hashlib.sha256(root).hexdigest()}",
            }
        ],
        "gtfs_zone": {
            "index": "https://globe.gtfs.zone/slugs.json",
            "documentation": f"{SITES}/blob/main/schema/site-data.schema.json",
            "generators": [
                installed("gtfs-zone-timetable-sites"),
                installed("gtfs-zone-feed-fetch"),
            ],
        },
    }
    assert doc_of(bucket, ROUTE_LINES) == {
        "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
        "name": "route-lines",
        "id": "https://gtfs.zone/data/route-lines/",
        "title": "Route lines",
        "homepage": "https://gtfs.zone/data/route-lines/",
        "created": written(bucket, GLOBE),
        "resources": [
            {
                "name": "globe",
                "path": f"https://globe.gtfs.zone/{GLOBE}",
                "format": "json",
                "mediatype": "application/json",
                "bytes": len(pointer),
                "hash": f"sha256:{hashlib.sha256(pointer).hexdigest()}",
            },
            {
                "name": "tiles",
                "path": f"https://globe.gtfs.zone/{tiles}",
                "format": "pmtiles",
                "mediatype": "application/vnd.pmtiles",
                "bytes": len(bucket.get(tiles)),
            },
            {
                "name": "tags",
                "path": f"https://globe.gtfs.zone/{tags}",
                "format": "json",
                "mediatype": "application/json",
                "bytes": len(bucket.get(tags)),
            },
        ],
        "gtfs_zone": {
            "index": f"https://globe.gtfs.zone/{GLOBE}",
            "documentation": f"{SITES}/blob/main/README.md#route-lines-data",
            "generators": [
                installed("gtfs-zone-timetable-sites"),
                {
                    "name": "tippecanoe",
                    "url": "https://github.com/felt/tippecanoe",
                    "version": "2.53.0",
                },
                installed("gtfs-zone-vocab"),
            ],
        },
    }


def test_the_descriptors_are_valid_data_packages(bucket, tmp_path):
    with_tiles(bucket, tmp_path)
    for key in publish_descriptors(bucket):
        doc = doc_of(bucket, key)
        PROFILE.validate(doc)
        assert next(iter(doc)) == "$schema"
        broken = doc | {"resources": [{"name": "root", "path": "../root.json"}]}
        assert not PROFILE.is_valid(broken)


def test_the_documentation_exists():
    """The links in `gtfs_zone.documentation` point at this repo's files."""
    root = Path(__file__).parents[1]
    assert (root / "schema/site-data.schema.json").is_file()
    assert "\n## Route lines data\n" in (root / "README.md").read_text()


def test_a_version_that_cannot_be_read_is_left_out():
    assert "version" not in tippecanoe("no-such-tippecanoe")
    assert "version" not in tippecanoe("true")
    assert "version" not in package("no-such-package")


def test_are_served_as_short_lived_json(bucket, store, tmp_path):
    with_tiles(bucket, tmp_path)
    for key in publish_descriptors(bucket):
        attributes = obstore.get(store, key).attributes
        assert attributes["Content-Type"] == "application/json"
        assert attributes["Cache-Control"] == "public, max-age=600"


def test_the_next_publish_leaves_the_descriptors_alone(bucket, tmp_path):
    with_tiles(bucket, tmp_path)
    publish_descriptors(bucket)
    bucket.puts.clear()
    before = {key: bucket.get(key) for key in (TIMETABLES, ROUTE_LINES)}
    publish_index(bucket, [], {}, None, {}, None, None)
    publish_routes(bucket, tmp_path, COPY)
    assert not set(before) & set(bucket.puts)
    assert {key: bucket.get(key) for key in before} == before


def test_descriptors_are_outside_every_versioned_prefix():
    for dataset in ("timetables", "route-lines"):
        assert not descriptor_key(dataset).startswith(data_path())


def test_route_lines_are_left_out_before_any_tiles(bucket):
    assert list(publish_descriptors(bucket)) == [TIMETABLES]
    assert bucket.get(ROUTE_LINES) is None


def test_a_missing_file_raises_and_keeps_the_last_descriptors(bucket, tmp_path):
    with_tiles(bucket, tmp_path)
    publish_descriptors(bucket)
    bucket.puts.clear()
    bucket.delete({data_path(json.loads(bucket.get(GLOBE))["tiles"])})
    with pytest.raises(RuntimeError, match="is not in the bucket"):
        publish_descriptors(bucket)
    assert bucket.puts == []


def test_created_moves_with_the_data_only():
    times = {
        INDEX_MANIFEST: datetime(2026, 12, 23, 19, 0, 19, tzinfo=UTC),
        "index.html": datetime(2026, 12, 24, 8, 0, 0, tzinfo=UTC),
    }

    class Clocked(Bucket):
        def stat(self, key):
            found = super().stat(key)
            return found and (found[0], times.get(key, found[1]))

    bucket = Clocked(SETTINGS, store=MemoryStore())
    publish_index(bucket, [], {}, None, {}, None, None)
    bucket.put("index.html", b"a UI deploy")
    timetables = publish_descriptors(bucket)[TIMETABLES]
    assert timetables["created"] == "2026-12-23T19:00:19Z"
