import gzip
import json

import pytest
from conftest import fixture_zip

from gtfs_zone_timetable_sites import cli
from gtfs_zone_timetable_sites.cli import main
from gtfs_zone_timetable_sites.data.schema import data_path
from gtfs_zone_timetable_sites.pipeline import routes


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def fetch(url: str) -> bytes:
        raise AssertionError(f"downloaded {url}")

    monkeypatch.setattr(cli, "fetch", fetch)


def test_data_from_local_zip(tmp_path):
    feed = tmp_path / "My Feed.zip"
    feed.write_bytes(fixture_zip("blocks"))
    out = tmp_path / "dist"
    main(["data", "--zip", str(feed), "--dir", str(out)])
    index = json.loads((out / data_path("my-feed/index.json")).read_bytes())
    assert sorted(index["files"]) == [
        "catalog.json",
        "map.json",
        "routes/1.json",
        "routes/2.json",
        "summary.json",
    ]


def test_data_for_a_config_site(tmp_path):
    config = tmp_path / "sites.yaml"
    config.write_text(
        "sites: [{slug: local, url: 'https://example.org/g.zip', title: Local}]"
    )
    feed = tmp_path / "feed.zip"
    feed.write_bytes(fixture_zip("overnight"))
    out = tmp_path / "dist"
    args = ["data", "--site", "local", "--zip", str(feed), "--dir", str(out)]
    main([*args, "--config", str(config)])
    catalog = json.loads((out / data_path("local/catalog.json")).read_bytes())
    assert catalog["site"]["title"] == "Local"
    assert catalog["site"]["downloadUrl"] == "https://example.org/g.zip"


def test_routes_tiles_every_sites_lines(tmp_path, monkeypatch):
    feature = {
        "type": "Feature",
        "properties": {"f": "f-0123456789", "c": "#ff0000", "s": 1},
        "geometry": {"type": "LineString", "coordinates": [[11, 12], [11.01, 12]]},
    }
    lines = tmp_path / "_lines" / "metro.geojsonl.gz"
    lines.parent.mkdir()
    body = json.dumps(feature, separators=(",", ":")).encode()
    lines.write_bytes(gzip.compress(body + b"\n"))

    def tile(rows, out, command):
        out.write_bytes(b"".join(rows))

    monkeypatch.setattr(routes, "tile", tile)
    main(["routes", "--dir", str(tmp_path)])
    pointer = json.loads((tmp_path / data_path("globe.json")).read_bytes())
    row = json.loads((tmp_path / data_path(pointer["tiles"])).read_bytes())
    tags = json.loads((tmp_path / data_path(pointer["tags"])).read_bytes())
    assert tags["feeds"] == ["metro"]
    assert row["properties"]["k"] == 0
    assert sorted(p.name for p in (tmp_path / data_path("globe")).iterdir()) == sorted(
        p.removeprefix("globe/") for p in (pointer["tiles"], pointer["tags"])
    )
