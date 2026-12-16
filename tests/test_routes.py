import gzip
import json
import sys

import dagster as dg
import obstore
import pytest
from obstore.store import MemoryStore

from gtfs_zone_timetable_sites.pipeline import definitions
from gtfs_zone_timetable_sites.pipeline.bucket import Bucket, BucketSettings
from gtfs_zone_timetable_sites.pipeline.publish import ROUTES, STATE, lines_key
from gtfs_zone_timetable_sites.pipeline.routes import (
    lines_slug,
    publish_routes,
    relabel,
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


def feature(feed_id, coords=((1.0, 2.0), (3.0, 4.0))):
    return json.dumps(
        {
            "type": "Feature",
            "properties": {"f": feed_id, "c": "#ff0000", "s": 1, "z": 20261231},
            "geometry": {"type": "LineString", "coordinates": coords},
        },
        separators=(",", ":"),
    )


def lines(*features):
    return gzip.compress("".join(f"{f}\n" for f in features).encode())


def test_relabel_sets_every_feature_to_the_slug():
    out = relabel(
        lines(feature("f-1"), feature("f-1", ((5.0, 6.0), (7.0, 8.0)))), "mbta"
    )
    rows = [json.loads(row) for row in out.splitlines()]
    assert [row["properties"]["f"] for row in rows] == ["mbta", "mbta"]
    assert rows[1]["geometry"]["coordinates"] == [[5.0, 6.0], [7.0, 8.0]]
    assert relabel(gzip.compress(b""), "mbta") == b""


def test_relabel_splits_lines_at_null_island():
    out = relabel(
        lines(
            feature(
                "f-1", ((1.0, 2.0), (3.0, 4.0), (0.0, 0.0), (5.0, 6.0), (7.0, 8.0))
            ),
            feature("f-1", ((1.0, 2.0), (3.0, 4.0), (-0.0, 0.0))),
            feature("f-1", ((0.0, 0.0), (1.0, 2.0), (0.0, 0.0))),
            feature("f-1", ((0.0, 1.0), (1.0, 0.0), (0.05, 0.0))),
        ),
        "mbta",
    )
    rows = [json.loads(row) for row in out.splitlines()]
    assert [row["geometry"]["coordinates"] for row in rows] == [
        [[1.0, 2.0], [3.0, 4.0]],
        [[5.0, 6.0], [7.0, 8.0]],
        [[1.0, 2.0], [3.0, 4.0]],
        [[0.0, 1.0], [1.0, 0.0], [0.05, 0.0]],
    ]
    assert {row["properties"]["f"] for row in rows} == {"mbta"}
    assert rows[1]["properties"] == {"f": "mbta", "c": "#ff0000", "s": 1, "z": 20261231}


def test_publish_routes_tiles_lines_without_null_island(tmp_path):
    bucket = Bucket(SETTINGS, store=MemoryStore())
    bucket.put(
        lines_key("a"),
        lines(feature("f-1", ((1.0, 2.0), (3.0, 4.0), (5.0, 6.0), (0.0, 0.0)))),
    )
    publish_routes(bucket, tmp_path, COPY)
    rows = [json.loads(row) for row in bucket.get(ROUTES).splitlines()]
    assert [row["geometry"]["coordinates"] for row in rows] == [
        [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]]
    ]


def test_lines_slug_inverts_lines_key():
    assert lines_slug(lines_key("tokyo-metro")) == "tokyo-metro"


def test_publish_routes_tiles_every_site_and_uploads(tmp_path):
    store = MemoryStore()
    bucket = Bucket(SETTINGS, store=store)
    bucket.put(lines_key("a"), lines(feature("f-1")))
    bucket.put(lines_key("b"), lines(feature("f-2"), feature("f-2")))
    bucket.put("a/index.html", b"page")
    stats = publish_routes(bucket, tmp_path, COPY)
    body = bucket.get(ROUTES)
    assert [json.loads(row)["properties"]["f"] for row in body.splitlines()] == [
        "a",
        "b",
        "b",
    ]
    assert stats["sites"] == 2
    assert stats["lines_bytes"] == stats["pmtiles_bytes"] == len(body)
    attributes = obstore.get(store, ROUTES).attributes
    assert attributes["Content-Type"] == "application/vnd.pmtiles"


def test_publish_routes_leaves_tiles_alone_without_lines(tmp_path):
    bucket = Bucket(SETTINGS, store=MemoryStore())
    assert publish_routes(bucket, tmp_path, COPY) == {"sites": 0}
    assert bucket.get(ROUTES) is None


def test_tile_raises_with_the_tools_error(tmp_path):
    fail = [sys.executable, "-c", "import sys; sys.exit('bad input')"]
    with pytest.raises(RuntimeError, match="exited 1: bad input"):
        tile([b"x\n"], tmp_path / "routes.pmtiles", fail)


def test_routes_are_state_never_pruned():
    assert ROUTES.startswith(STATE)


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


def test_index_job_writes_the_site_index_and_tiles_the_routes():
    assert definitions.index_job.selection.resolve(
        definitions.defs.resolve_asset_graph()
    ) == {definitions.site_index.key, definitions.routes_tiles.key}
