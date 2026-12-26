import gzip
import json
import sys

import dagster as dg
import obstore
import pytest
from obstore.store import MemoryStore

from gtfs_zone_timetable_sites.data.schema import data_path
from gtfs_zone_timetable_sites.pipeline import definitions
from gtfs_zone_timetable_sites.pipeline.bucket import IMMUTABLE, Bucket, BucketSettings
from gtfs_zone_timetable_sites.pipeline.publish import lines_key
from gtfs_zone_timetable_sites.pipeline.routes import (
    GLOBE,
    lines_slug,
    publish_routes,
    tile,
)

SETTINGS = BucketSettings("http://garage:3900", "sites", "key", "secret", "garage")

# Copies stdin to the --output path, in place of tippecanoe.
COPY = [
    sys.executable,
    "-c",
    "import sys; out = next(a for a in sys.argv if a.startswith('--output='));"
    " open(out.split('=', 1)[1], 'wb').write(sys.stdin.buffer.read())",
]


def feature(feed_id, coords=((11.0, 12.0), (11.01, 12.0)), color="#ff0000"):
    return json.dumps(
        {
            "type": "Feature",
            "properties": {"f": feed_id, "c": color, "s": 1, "z": 20261231},
            "geometry": {"type": "LineString", "coordinates": coords},
        },
        separators=(",", ":"),
    )


def lines(*features):
    return gzip.compress("".join(f"{f}\n" for f in features).encode())


def globe(bucket):
    """globe.json, the tiles' rows and the tag table."""
    pointer = json.loads(bucket.get(GLOBE))
    rows = [json.loads(r) for r in bucket.get(data_path(pointer["tiles"])).splitlines()]
    return pointer, rows, json.loads(bucket.get(data_path(pointer["tags"])))


def test_publish_routes_tiles_lines_without_null_island(tmp_path):
    bucket = Bucket(SETTINGS, store=MemoryStore())
    bucket.put(
        lines_key("a"),
        lines(feature("f-1", ((11.0, 12.0), (11.01, 12.0), (11.02, 12.0), (0.0, 0.0)))),
    )
    publish_routes(bucket, tmp_path, COPY)
    _, rows, _ = globe(bucket)
    assert [row["geometry"]["coordinates"] for row in rows] == [
        [[11.0, 12.0], [11.02, 12.0]]
    ]


def test_lines_slug_inverts_lines_key():
    assert lines_slug(lines_key("tokyo-metro")) == "tokyo-metro"


def test_publish_routes_names_the_pair_by_content_and_points_at_it(tmp_path):
    store = MemoryStore()
    bucket = Bucket(SETTINGS, store=store)
    bucket.put(lines_key("a"), lines(feature("f-1")))
    bucket.put(lines_key("b"), lines(feature("f-2", ((11.0, 13.0), (11.01, 13.0)))))
    bucket.put("a/index.html", b"page")
    stats = publish_routes(bucket, tmp_path, COPY)
    pointer, rows, tags = globe(bucket)
    assert pointer["kind"] == "globe"
    assert pointer["tiles"].startswith("globe/routes-")
    assert pointer["tiles"].endswith(".pmtiles")
    assert pointer["tags"] == pointer["tiles"].replace("routes-", "tags-").replace(
        ".pmtiles", ".json"
    )
    assert tags["feeds"] == ["a", "b"]
    assert sorted(
        tags["feeds"][tags["parts"][i][0]]
        for row in rows
        for i in tags["tags"][row["properties"]["k"]]
    ) == ["a", "b"]
    assert stats["sites"] == 2
    assert stats["changed"] == 1
    tiles = obstore.get(store, data_path(pointer["tiles"])).attributes
    assert tiles["Content-Type"] == "application/vnd.pmtiles"
    assert tiles["Cache-Control"] == IMMUTABLE
    assert (
        obstore.get(store, data_path(pointer["tags"])).attributes["Cache-Control"]
        == IMMUTABLE
    )
    assert obstore.get(store, GLOBE).attributes["Cache-Control"] != IMMUTABLE


def test_publish_routes_keeps_the_pair_it_replaces_and_deletes_older(tmp_path):
    bucket = Bucket(SETTINGS, store=MemoryStore())
    bucket.put(lines_key("a"), lines(feature("f-1")))
    publish_routes(bucket, tmp_path, COPY)
    first, _, _ = globe(bucket)
    bucket.put(data_path("routes.pmtiles"), b"old tiles")

    assert publish_routes(bucket, tmp_path, COPY)["changed"] == 0
    assert globe(bucket)[0] == first

    bucket.put(lines_key("a"), lines(feature("f-1", color="#00ff00")))
    publish_routes(bucket, tmp_path, COPY)
    second, _, _ = globe(bucket)
    assert second != first
    bucket.put(lines_key("a"), lines(feature("f-1", color="#0000ff")))
    publish_routes(bucket, tmp_path, COPY)
    third, _, _ = globe(bucket)
    assert bucket.list_keys(data_path("globe/")) == {
        data_path(p)
        for p in (second["tiles"], second["tags"], third["tiles"], third["tags"])
    }
    assert bucket.get(data_path("routes.pmtiles")) == b"old tiles"


def test_publish_routes_leaves_tiles_alone_without_lines(tmp_path):
    bucket = Bucket(SETTINGS, store=MemoryStore())
    assert publish_routes(bucket, tmp_path, COPY) == {"sites": 0}
    assert bucket.get(GLOBE) is None


def test_tile_raises_with_the_tools_error(tmp_path):
    fail = [sys.executable, "-c", "import sys; sys.exit('bad input')"]
    with pytest.raises(RuntimeError, match="exited 1: bad input"):
        tile([b"x\n"], tmp_path / "routes.pmtiles", fail)


def test_after_shards_waits_for_every_shard_since_the_last_site_index():
    instance = dg.DagsterInstance.ephemeral()
    context = dg.build_sensor_context(instance=instance)
    site_data = definitions.site_data.key
    for key in definitions.KEYS[:-1]:
        instance.report_runless_asset_event(
            dg.AssetMaterialization(site_data, partition=key)
        )
    assert isinstance(definitions.after_shards(context), dg.SkipReason)

    instance.report_runless_asset_event(
        dg.AssetMaterialization(site_data, partition=definitions.KEYS[-1])
    )
    request = definitions.after_shards(context)
    assert isinstance(request, dg.RunRequest)

    instance.report_runless_asset_event(
        dg.AssetMaterialization(definitions.site_index.key)
    )
    assert isinstance(definitions.after_shards(context), dg.SkipReason)
    # One shard rebuilt is not enough; all of them are.
    instance.report_runless_asset_event(
        dg.AssetMaterialization(site_data, partition=definitions.KEYS[0])
    )
    assert isinstance(definitions.after_shards(context), dg.SkipReason)
    for key in definitions.KEYS[1:]:
        instance.report_runless_asset_event(
            dg.AssetMaterialization(site_data, partition=key)
        )
    again = definitions.after_shards(context)
    assert isinstance(again, dg.RunRequest)
    assert again.run_key != request.run_key


def test_after_shards_ignores_old_partition_keys():
    instance = dg.DagsterInstance.ephemeral()
    context = dg.build_sensor_context(instance=instance)
    site_data = definitions.site_data.key
    instance.report_runless_asset_event(
        dg.AssetMaterialization(site_data, partition="amtrak")
    )
    for key in definitions.KEYS:
        instance.report_runless_asset_event(
            dg.AssetMaterialization(site_data, partition=key)
        )
    assert isinstance(definitions.after_shards(context), dg.RunRequest)


def test_index_job_is_heavy():
    assert definitions.index_job.tags == {"gtfs.zone/memory": "heavy"}


def test_index_job_describes_the_bucket_after_the_index_and_the_tiles():
    graph = definitions.defs.resolve_asset_graph()
    first = {definitions.site_index.key, definitions.routes_tiles.key}
    last = definitions.dataset_descriptor.key
    assert definitions.index_job.selection.resolve(graph) == first | {last}
    assert graph.get(last).parent_keys == first
