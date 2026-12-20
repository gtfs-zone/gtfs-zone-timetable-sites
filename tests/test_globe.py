import json
from pathlib import Path

import numpy as np
import pytest
from jsonschema import Draft202012Validator

from gtfs_zone_timetable_sites.data.globe import (
    BLOCK_M,
    NO_DATE,
    GlobeIndex,
    Part,
    combine,
    cut,
    feed_paths,
    globe_lines,
    lon_lat,
    mercator,
)

VALIDATOR = Draft202012Validator(
    json.loads(
        (Path(__file__).parent.parent / "schema/site-data.schema.json").read_text()
    )
)

# About 1 m of latitude, in degrees.
M = 1 / 111_320


def row(coords, s=1, z=20261231, c="#ff0000", feed="f-1"):
    props = {"f": feed, "c": c, "s": s}
    if z is not None:
        props["z"] = z
    feature = {
        "type": "Feature",
        "properties": props,
        "geometry": {"type": "LineString", "coordinates": coords},
    }
    return json.dumps(feature, separators=(",", ":"))


def lines(*rows):
    return "".join(f"{r}\n" for r in rows).encode()


def east(lat=50.0, start=10.0, end=10.03, n=31):
    """A line due east, about 2 km long, with a vertex every 70 m."""
    return [[round(start + (end - start) * i / (n - 1), 6), lat] for i in range(n)]


def drawn(feeds, workers=1):
    index = GlobeIndex()
    rows = [json.loads(r) for r in globe_lines(feeds, index, workers)]
    doc = json.loads(index.data())
    return rows, doc


def feeds_on(row, doc):
    return sorted(
        {doc["feeds"][doc["parts"][i][0]] for i in doc["tags"][row["properties"]["k"]]}
    )


def test_combine_keeps_a_part_per_feed_and_s_with_its_latest_date():
    a = Part("a", 1, 20250101, "#111111")
    b = Part("b", 1, 20260101, "#222222")
    later = Part("a", 1, 20270101, "#333333")
    stops = Part("a", 0, 20240101, "#444444")
    assert combine((a,), (b,)) == (a, b)
    assert combine((a, b), (later,)) == (a._replace(z=20270101), b)
    assert combine((a,), (stops,)) == (a, stops)


def test_mercator_round_trips_to_five_places():
    points = np.array([[10.12345, 50.54321], [-73.98, 40.75], [179.9, -60.0]])
    assert lon_lat(mercator(points)) == points.tolist()


def test_cut_splits_a_path_at_the_block_grid():
    path = np.array([[BLOCK_M * 0.5, 10.0], [BLOCK_M * 2.5, 10.0]])
    runs = list(cut(path, BLOCK_M))
    assert [square for square, _ in runs] == [(0, 0), (1, 0), (2, 0)]
    assert runs[0][1].tolist() == [[BLOCK_M * 0.5, 10.0], [BLOCK_M, 10.0]]
    assert runs[1][1].tolist() == [[BLOCK_M, 10.0], [BLOCK_M * 2, 10.0]]
    inside = np.array([[1.0, 1.0], [2.0, 2.0]])
    assert [s for s, _ in cut(inside, BLOCK_M)] == [(0, 0)]


def test_feed_paths_drops_segments_an_earlier_line_has_and_keeps_its_date():
    body = lines(
        row(east(), z=20250101),
        row(east(), z=20270101, c="#00ff00"),
        row(east()[:2], s=0, z=None),
    )
    paths = feed_paths(body, "metro")
    assert len(paths) == 2
    (_, shape_tag), (stops, stops_tag) = paths
    assert shape_tag == (Part("metro", 1, 20270101, "#ff0000"),)
    assert stops_tag == (Part("metro", 0, NO_DATE, "#ff0000"),)
    assert len(stops) == 2


def test_feed_paths_splits_lines_at_null_island():
    paths = feed_paths(
        lines(row([[10, 50], [10.1, 50], [0, 0], [11, 50], [11.1, 50]])), "a"
    )
    assert len(paths) == 2


def test_a_line_another_feed_runs_along_is_drawn_once_with_both():
    rows, doc = drawn(
        [
            ("a", lines(row(east(), c="#aa0000"))),
            ("b", lines(row(east(lat=50 + 5 * M), c="#0000bb"))),
        ]
    )
    assert len(rows) == 1
    assert feeds_on(rows[0], doc) == ["a", "b"]
    assert rows[0]["properties"]["c"] == "#aa0000"


def test_a_parallel_street_nearby_is_drawn_on_its_own():
    # 26 m of latitude at 50 degrees is about 40 Web Mercator metres.
    rows, doc = drawn(
        [("a", lines(row(east()))), ("b", lines(row(east(lat=50 + 26 * M))))]
    )
    assert sorted(feeds_on(r, doc) for r in rows) == [["a"], ["b"]]


def test_only_the_shared_stretch_carries_both_feeds():
    # b runs along the second half of a, then turns north on its own.
    half = east(start=10.015)
    north = [[10.03, 50 + i * 0.001] for i in range(1, 15)]
    rows, doc = drawn([("a", lines(row(east()))), ("b", lines(row(half + north)))])
    on = {tuple(feeds_on(r, doc)): r for r in rows}
    assert set(on) == {("a",), ("a", "b"), ("b",)}
    shared = on[("a", "b")]["geometry"]["coordinates"]
    assert shared[0][0] == pytest.approx(10.015, abs=0.001)
    assert shared[-1][0] == pytest.approx(10.03, abs=0.001)
    assert on[("b",)]["geometry"]["coordinates"][-1][1] == pytest.approx(50.014)


def test_lines_that_cross_keep_their_own_feeds():
    north = [[10.015, 49.99 + i * 0.001] for i in range(21)]
    rows, doc = drawn([("a", lines(row(east()))), ("b", lines(row(north)))])
    assert sorted(feeds_on(r, doc) for r in rows) == [["a"], ["b"]]


def test_shape_lines_are_drawn_before_stop_lines():
    rows, doc = drawn(
        [
            ("a", lines(row(east(), s=0, c="#aa0000"))),
            ("b", lines(row(east(lat=50 + 3 * M), s=1, c="#0000bb"))),
        ]
    )
    assert len(rows) == 1
    assert rows[0]["properties"]["c"] == "#0000bb"
    assert rows[0]["geometry"]["coordinates"][0][1] == pytest.approx(
        50 + 3 * M, abs=1e-5
    )
    parts = [doc["parts"][i] for i in doc["tags"][rows[0]["properties"]["k"]]]
    assert [(doc["feeds"][p[0]], p[1]) for p in parts] == [("b", 1), ("a", 0)]


def test_features_carry_the_tag_number_color_and_latest_dates():
    rows, doc = drawn(
        [
            ("a", lines(row(east(), s=0, z=20280101))),
            ("b", lines(row(east(lat=50 + 3 * M), s=1, z=20250101))),
            ("c", lines(row(east(lat=51), s=0, z=None))),
        ]
    )
    props = sorted((r["properties"] for r in rows), key=lambda p: p["k"])
    assert props[0] == {"k": 0, "c": "#ff0000", "z": 20280101, "zs": 20250101}
    assert props[1] == {"k": 1, "c": "#ff0000", "z": NO_DATE}
    VALIDATOR.validate(doc)
    assert doc["kind"] == "globe-tags"
    assert doc["parts"][2] == [2, 0, None]


def test_the_same_lines_for_any_number_of_workers():
    feeds = [
        ("a", lines(row(east()), row(east(lat=50.01)))),
        ("b", lines(row(east(lat=50 + 4 * M), c="#00ff00"))),
        ("c", lines(row([[10.0, 50.0], [12.0, 50.0]]))),
    ]
    assert drawn(feeds, 1) == drawn(feeds, 2)
