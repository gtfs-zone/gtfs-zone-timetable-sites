"""dataset.json's shape, order and omissions (README.md, Pipeline)."""

import gzip
import hashlib
import json
import sys
from datetime import UTC, datetime

import obstore
import pytest
from obstore.store import MemoryStore

from gtfs_zone_timetable_sites.data.schema import data_path
from gtfs_zone_timetable_sites.pipeline.bucket import Bucket, BucketSettings
from gtfs_zone_timetable_sites.pipeline.dataset import (
    DATASET,
    publish_dataset,
    utc,
)
from gtfs_zone_timetable_sites.pipeline.index import INDEX_MANIFEST, ROOT, publish_index
from gtfs_zone_timetable_sites.pipeline.publish import lines_key
from gtfs_zone_timetable_sites.pipeline.routes import GLOBE, publish_routes

SETTINGS = BucketSettings(
    "http://garage:3900", "globe.gtfs.zone", "key", "secret", "garage"
)
SOURCE = "https://github.com/gtfs-zone/gtfs-zone-timetable-sites"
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


def test_describes_both_datasets_from_what_the_bucket_holds(bucket, tmp_path):
    with_tiles(bucket, tmp_path)
    bucket.puts.clear()
    publish_dataset(bucket)
    assert bucket.puts == [DATASET]
    root = bucket.get(ROOT)
    pointer = bucket.get(GLOBE)
    globe = json.loads(pointer)
    tiles, tags = data_path(globe["tiles"]), data_path(globe["tags"])
    assert json.loads(bucket.get(DATASET)) == {
        "$schema": "https://gtfs.zone/data/dataset.schema.json",
        "version": 1,
        "datasets": [
            {
                "id": "timetables",
                "modified": written(bucket, INDEX_MANIFEST),
                "index": "https://globe.gtfs.zone/slugs.json",
                "files": [
                    {
                        "path": ROOT,
                        "type": "application/json",
                        "bytes": len(root),
                        "sha256": hashlib.sha256(root).hexdigest(),
                    }
                ],
                "source": SOURCE,
            },
            {
                "id": "route-lines",
                "modified": written(bucket, GLOBE),
                "index": f"https://globe.gtfs.zone/{GLOBE}",
                "files": [
                    {
                        "path": GLOBE,
                        "type": "application/json",
                        "bytes": len(pointer),
                        "sha256": hashlib.sha256(pointer).hexdigest(),
                    },
                    {
                        "path": tiles,
                        "type": "application/vnd.pmtiles",
                        "bytes": len(bucket.get(tiles)),
                    },
                    {
                        "path": tags,
                        "type": "application/json",
                        "bytes": len(bucket.get(tags)),
                    },
                ],
                "source": SOURCE,
            },
        ],
    }


def test_names_its_schema_first(bucket):
    publish_dataset(bucket)
    assert next(iter(json.loads(bucket.get(DATASET)))) == "$schema"


def test_is_served_as_short_lived_json(bucket, store):
    publish_dataset(bucket)
    attributes = obstore.get(store, DATASET).attributes
    assert attributes["Content-Type"] == "application/json"
    assert attributes["Cache-Control"] == "public, max-age=600"


def test_route_lines_are_left_out_before_any_tiles(bucket):
    doc = publish_dataset(bucket)
    assert [each["id"] for each in doc["datasets"]] == ["timetables"]


def test_a_missing_file_raises_and_keeps_the_last_descriptor(bucket, tmp_path):
    with_tiles(bucket, tmp_path)
    publish_dataset(bucket)
    before = bucket.get(DATASET)
    bucket.delete({data_path(json.loads(bucket.get(GLOBE))["tiles"])})
    with pytest.raises(RuntimeError, match="is not in the bucket"):
        publish_dataset(bucket)
    assert bucket.get(DATASET) == before


def test_modified_moves_with_the_data_only():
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
    (timetables,) = publish_dataset(bucket)["datasets"]
    assert timetables["modified"] == "2026-12-23T19:00:19Z"
