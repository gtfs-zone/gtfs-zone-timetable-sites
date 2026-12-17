import json

from gtfs_zone_timetable_sites.data.lines import lines_box
from gtfs_zone_timetable_sites.data.search import search_feeds


def lines(*paths):
    return "".join(
        json.dumps(
            {
                "type": "Feature",
                "properties": {"f": "f-1", "c": "#ff0000", "s": 1},
                "geometry": {"type": "LineString", "coordinates": path},
            },
            separators=(",", ":"),
        )
        + "\n"
        for path in paths
    ).encode()


def test_lines_box_rounds_outward():
    box = lines_box(
        lines([[-71.06123, 42.35678], [-71.10001, 42.4]], [[-70.9, 42.2], [-71, 42]])
    )
    assert box == [-71.11, 42.0, -70.9, 42.4]
    assert lines_box(lines([[13.3651, 52.5199], [13.4, 52.5]])) == [
        13.36,
        52.5,
        13.4,
        52.52,
    ]


def test_lines_box_ignores_vertices_the_globe_does_not_draw():
    box = lines_box(
        lines(
            [[11.0, 12.0], [13.0, 14.0], [0.0, 0.0], [-1.0, -1.0]],
            # One vertex left between placeholders is not drawn.
            [[0.0, 0.0], [40.0, 50.0], [2.99, -2.5]],
            [[3.0, 0.0], [5.0, 6.0]],
        )
    )
    assert box == [3.0, 0.0, 13.0, 14.0]
    assert lines_box(lines([[0.0, 0.0], [-1.0, -1.0]], [[0.5, 0.5], [1, 1]])) is None


def test_lines_box_wraps_across_the_antimeridian():
    fiji = lines([[177.4, -17.6], [179.9, -16.8]], [[-179.8, -16.5], [-178.9, -17.0]])
    assert lines_box(fiji) == [177.4, -17.6, -178.9, -16.5]
    wide = lines([[-170.0, 10.0], [170.0, 20.0], [-10.0, 45.0], [10.0, 45.0]])
    assert lines_box(wide) == [-170.0, 10.0, 170.0, 45.0]


def test_lines_box_of_no_lines_is_none():
    assert lines_box(b"") is None


def test_search_feeds_gives_a_box_to_feeds_with_lines():
    catalog = {"feeds": [{"i": "f-1", "n": "A"}, {"i": "f-2", "n": "B"}, {"i": "f-3"}]}
    feeds = search_feeds(
        catalog,
        {"f-1": "a", "f-2": "b", "f-3": "c"},
        {},
        {"a": "shapes", "b": "", "c": "stops"},
        None,
        {"a": [1.0, 2.0, 3.0, 4.0], "b": [5.0, 6.0, 7.0, 8.0]},
    )
    assert [f.get("b") for f in feeds] == [[1.0, 2.0, 3.0, 4.0], None, None]
    assert [f.get("ln") for f in feeds] == [2, None, 1]
