import json
from datetime import date, timedelta
from pathlib import Path

import obstore
import pytest
from obstore.store import MemoryStore

from gtfs_zone_timetable_sites_pages.bucket import IMMUTABLE, SHORT, Bucket
from gtfs_zone_timetable_sites_pages.publish import (
    KEEP_ASSET_DAYS,
    MANIFEST,
    RETIRED,
    Settings,
    publish_pages,
    retire_assets,
)

TODAY = date(2026, 12, 20)


class Recorder(Bucket):
    def __init__(self, store: MemoryStore, prefix: str = "") -> None:
        super().__init__(store, prefix)
        self.puts: list[tuple[str, str]] = []
        self.deletes: list[str] = []

    def put(self, key: str, body: bytes, cache_control: str = SHORT) -> None:
        self.puts.append((key, cache_control))
        super().put(key, body, cache_control)

    def delete(self, keys: set[str]) -> None:
        self.deletes += sorted(keys)
        super().delete(keys)


def web_dir(tmp_path: Path, assets: dict[str, str]) -> Path:
    web = tmp_path / "web"
    app = web / "dist" / "client" / "_app"
    app.mkdir(parents=True)
    for name, body in assets.items():
        (app / name).write_text(body)
    (web / "dist" / "build.json").write_text('{"version": "b1", "release": "0.2.0"}')
    return web


def fake_runner(pages: dict[str, str], remove: list[str], seen: list[list[str]]):
    """A renderer writing `pages` (key: html) and a manifest naming them."""

    def run(args: list[str], env: dict[str, str], cwd: Path) -> None:
        seen.append(args)
        out = Path(args[args.index("--out") + 1])
        out.mkdir(parents=True, exist_ok=True)
        manifest = json.dumps({"schema": 1, "pages": sorted(pages)}).encode()
        old = b""
        if "--manifest" in args:
            old = Path(args[args.index("--manifest") + 1]).read_bytes()
        changed = manifest != old
        upload = sorted(pages) if changed else []
        if changed:
            upload.append("sitemap.xml")
        for key in upload:
            path = out / "objects" / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(pages.get(key, "<urlset/>"))
        (out / "manifest.json").write_bytes(manifest)
        report = {
            "build": "k",
            "pages": len(pages),
            "rendered": len(upload),
            "kept": 0,
            "upload": upload,
            "remove": remove if changed else [],
            "notFound": [],
            "skipped": [],
            "failed": [],
            "changed": changed,
            "ms": 1,
            "slowest": [],
        }
        (out / "report.json").write_text(json.dumps(report))

    return run


def test_assets_first_then_pages_then_files_and_a_rerun_writes_nothing(tmp_path):
    web = web_dir(tmp_path, {"a.1.js": "js", "b.2.css": "css"})
    bucket = Recorder(MemoryStore())
    bucket.put("old/index.html", b"gone")
    bucket.puts.clear()
    seen: list[list[str]] = []
    runner = fake_runner(
        {"index.html": "<p>root</p>", "mbta/index.html": "<p>mbta</p>"},
        ["old/index.html"],
        seen,
    )

    report = publish_pages(bucket, Settings(web, {}), TODAY, runner)

    assert bucket.puts[:2] == [("_app/a.1.js", IMMUTABLE), ("_app/b.2.css", IMMUTABLE)]
    assert set(bucket.puts[2:4]) == {("index.html", SHORT), ("mbta/index.html", SHORT)}
    assert bucket.puts[4:] == [("sitemap.xml", SHORT), (MANIFEST, SHORT)]
    assert bucket.deletes == ["old/index.html"]
    assert bucket.get("mbta/index.html") == b"<p>mbta</p>"
    assert "--manifest" not in seen[0]
    assert report["assetsUploaded"] == 2

    bucket.puts.clear()
    bucket.deletes.clear()
    publish_pages(bucket, Settings(web, {}), TODAY, runner)
    assert "--manifest" in seen[1]
    assert bucket.puts == []
    assert bucket.deletes == []


def test_the_data_code_locations_files_are_left_alone(tmp_path):
    """The data code location's files share the bucket with the pages
    (README.md, Pipeline)."""
    owned = {
        "_data/timetables/datapackage.json",
        "_data/route-lines/datapackage.json",
        "slugs.json",
        "aliases.json",
    }
    bucket = Recorder(MemoryStore())
    for key in owned:
        bucket.put(key, b"data")
    bucket.put("_app/old.js", b"o", IMMUTABLE)
    bucket.puts.clear()
    web = web_dir(tmp_path, {"a.1.js": "js"})
    later = TODAY + timedelta(days=KEEP_ASSET_DAYS + 1)
    for day, pages in ((TODAY, {"a/index.html": "a"}), (later, {"b/index.html": "b"})):
        runner = fake_runner(pages, ["a/index.html"] if day == later else [], [])
        publish_pages(bucket, Settings(web, {}), day, runner)

    assert bucket.deletes == ["a/index.html", "_app/old.js"]
    assert not owned & {key for key, _ in bucket.puts}
    assert {bucket.get(key) for key in owned} == {b"data"}


def test_page_attributes(tmp_path):
    store = MemoryStore()
    Bucket(store).put("mbta/index.html", b"x")
    Bucket(store).put("_app/a.js", b"x", IMMUTABLE)
    page = obstore.head(store, "mbta/index.html")
    assert page["path"] == "mbta/index.html"
    got = obstore.get(store, "mbta/index.html").attributes
    assert got["Content-Type"] == "text/html; charset=utf-8"
    assert got["Cache-Control"] == SHORT
    assert obstore.get(store, "_app/a.js").attributes["Content-Type"] == (
        "text/javascript; charset=utf-8"
    )


def test_prefix(tmp_path):
    store = MemoryStore()
    bucket = Bucket(store, "/pages/")
    bucket.put("a/index.html", b"x")
    assert obstore.get(store, "pages/a/index.html").bytes() == b"x"
    assert bucket.list_keys("a/") == {"a/index.html"}


def test_assets_are_kept_for_a_while_after_their_build(tmp_path):
    web = web_dir(tmp_path, {"new.js": "n"})
    bucket = Recorder(MemoryStore())
    bucket.put("_app/new.js", b"n", IMMUTABLE)
    bucket.put("_app/old.js", b"o", IMMUTABLE)
    client = web / "dist" / "client"

    assert retire_assets(bucket, client, TODAY) == 0
    assert json.loads(bucket.get(RETIRED)) == {"_app/old.js": TODAY.isoformat()}

    bucket.puts.clear()
    later = TODAY + timedelta(days=KEEP_ASSET_DAYS)
    assert retire_assets(bucket, client, later) == 0
    assert bucket.puts == []

    assert retire_assets(bucket, client, later + timedelta(days=1)) == 1
    assert bucket.list_keys("_app/") == {"_app/new.js"}
    assert json.loads(bucket.get(RETIRED)) == {}


def test_a_failing_renderer_fails_the_run_before_any_page(tmp_path):
    web = web_dir(tmp_path, {})
    bucket = Recorder(MemoryStore())

    def broken(args, env, cwd):
        raise RuntimeError("the renderer exited with 1")

    with pytest.raises(RuntimeError):
        publish_pages(bucket, Settings(web, {}), TODAY, broken)
    assert bucket.puts == []
