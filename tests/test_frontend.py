import json
from datetime import date

import pytest
from test_publish import FakeStore

from gtfs_zone_timetable_sites.pipeline.frontend import (
    RenderError,
    content_digest,
    run_pages_shard,
    state_key,
)

DAY = date(2026, 1, 1)
NEXT = date(2026, 1, 2)


def page(main, app="a1", head="", extra=""):
    return (
        f"<!doctype html><html><head><title>T</title>"
        f'<link rel="canonical" href="https://sites.gtfs.zone/s/">{head}'
        f'<script type="module" src="/_app/x.{app}.js"></script></head>'
        f'<body><main class="{app}">{main}{extra}</main></body></html>'
    ).encode()


def test_digest_ignores_markup_and_app_names():
    assert content_digest(page("<p>Hi  there</p>", "a1")) == content_digest(
        page('<div class="x">Hi\nthere</div>', "b2")
    )
    assert content_digest(page("<p>Hi</p>")) != content_digest(page("<p>Bye</p>"))


def test_digest_skips_scripts_in_main_and_reads_jsonld():
    island = '<script type="application/json">{"a":1}</script>'
    assert content_digest(page("<p>Hi</p>", extra=island)) == content_digest(
        page("<p>Hi</p>")
    )
    ld = '<script type="application/ld+json">{"name":"A"}</script>'
    assert content_digest(page("<p>Hi</p>", head=ld)) != content_digest(
        page("<p>Hi</p>")
    )


class FakeAstro:
    """Writes a page per site from its catalog.json, the root page and one
    `_app/` file named by `app`."""

    def __init__(self, app="a1", bad=()):
        self.app = app
        self.bad = set(bad)
        self.runs = []

    def __call__(self, data_dir, out_dir):
        slugs = sorted(p.name for p in data_dir.iterdir() if p.is_dir())
        self.runs.append(slugs)
        if self.bad & set(slugs) or "*" in self.bad:
            raise RenderError("boom")
        files = {
            f"_app/x.{self.app}.js": b"js",
            "index.html": page("root", self.app),
            "old/index.html": page("", head='<meta http-equiv="refresh">'),
        }
        for slug in slugs:
            catalog = json.loads((data_dir / slug / "catalog.json").read_text())
            files[f"{slug}/index.html"] = page(catalog["text"], self.app)
            files[f"{slug}/hidden/index.html"] = page(
                "x", head='<meta name="robots" content="noindex">'
            )
        for path, body in files.items():
            (out_dir / path).parent.mkdir(parents=True, exist_ok=True)
            (out_dir / path).write_bytes(body)


def data_store(texts):
    store = FakeStore({"_data/root.json": b'{"countries": []}'})
    for slug, text in texts.items():
        catalog = json.dumps({"text": text}).encode()
        store.objects[f"_data/{slug}/catalog.json"] = catalog
        store.objects[f"_data/{slug}/index.json"] = json.dumps(
            {"hash": text, "files": {"catalog.json": "x"}}
        ).encode()
    return store


def run(data, pages, render, slugs=("a", "b"), version="1", today=DAY):
    return run_pages_shard(
        data, pages, 0, list(slugs), version, today, render, indexnow_key="k"
    )


def test_unchanged_sites_write_nothing():
    data, pages = data_store({"a": "A", "b": "B"}), FakeStore()
    result = run(data, pages, FakeAstro())
    assert result["rendered"] == 2
    assert {"a/index.html", "b/index.html", "index.html", "_app/x.a1.js"} <= set(
        pages.objects
    )
    assert pages.objects["robots.txt"].endswith(b"/sitemap.xml\n")
    assert sorted(result["changed"]) == [
        "https://sites.gtfs.zone/",
        "https://sites.gtfs.zone/a/",
        "https://sites.gtfs.zone/b/",
    ]
    pages.puts.clear()
    render = FakeAstro()
    again = run(data, pages, render, today=NEXT)
    assert render.runs == [] and pages.puts == [] and again["changed"] == []


def test_frontend_release_rewrites_pages_but_keeps_lastmod():
    data, pages = data_store({"a": "A", "b": "B"}), FakeStore()
    run(data, pages, FakeAstro("a1"))
    pages.puts.clear()
    result = run(data, pages, FakeAstro("b2"), version="2", today=NEXT)
    assert result["rendered"] == 2 and result["changed"] == []
    assert "_app/x.b2.js" in pages.puts and "a/index.html" in pages.puts
    state = json.loads(pages.objects[state_key(0)])
    assert state["a"]["pages"]["index.html"]["modified"] == DAY.isoformat()
    assert b"<lastmod>2026-01-01</lastmod>" in pages.objects["sitemaps/00.xml"]


def test_new_data_renders_only_that_site_and_moves_its_lastmod():
    pages = FakeStore()
    run(data_store({"a": "A", "b": "B"}), pages, FakeAstro())
    render = FakeAstro()
    result = run(data_store({"a": "A2", "b": "B"}), pages, render, today=NEXT)
    assert render.runs == [["a"]]
    assert result["changed"] == ["https://sites.gtfs.zone/a/"]
    sitemap = pages.objects["sitemaps/00.xml"].decode()
    assert "<loc>https://sites.gtfs.zone/a/</loc><lastmod>2026-01-02" in sitemap
    assert "<loc>https://sites.gtfs.zone/b/</loc><lastmod>2026-01-01" in sitemap
    assert "hidden" not in sitemap
    assert b"2026-01-02" in pages.objects["sitemap.xml"]


def test_a_failing_site_is_found_and_not_retried_on_the_same_key():
    data, pages = data_store({"a": "A", "b": "B", "c": "C"}), FakeStore()
    result = run(data, pages, FakeAstro(bad={"b"}), slugs="abc")
    assert set(result["failures"]) == {"b"}
    assert "a/index.html" in pages.objects and "c/index.html" in pages.objects
    assert "b/index.html" not in pages.objects
    render = FakeAstro()
    run(data, pages, render, slugs="abc")
    assert render.runs == []


def test_a_broken_renderer_fails_the_run():
    with pytest.raises(RenderError):
        run(data_store({"a": "A"}), FakeStore(), FakeAstro(bad={"*"}))


def test_first_render_deletes_python_pages_but_keeps_site_state():
    pages = FakeStore(
        {
            "a/route-1/index.html": b"old",
            "a/style.css": b"old",
            "a/site.json": b"{}",
            "a/content.json": b"{}",
        }
    )
    run(data_store({"a": "A"}), pages, FakeAstro(), slugs="a")
    assert {k for k in pages.objects if k.startswith("a/")} == {
        "a/index.html",
        "a/hidden/index.html",
        "a/site.json",
        "a/content.json",
    }


def test_a_site_that_left_the_shard_is_deleted():
    data = data_store({slug: slug.upper() for slug in "abcde"})
    pages = FakeStore()
    run(data, pages, FakeAstro(), slugs="abcde")
    run(data, pages, FakeAstro(), slugs="abcd")
    assert "e/index.html" not in pages.objects
    assert "e" not in json.loads(pages.objects[state_key(0)])


def test_root_redirect_pages_stay_out_of_the_sitemap():
    pages = FakeStore()
    run(data_store({"a": "A"}), pages, FakeAstro(), slugs="a")
    root = pages.objects["sitemaps/root.xml"].decode()
    assert "<loc>https://sites.gtfs.zone/</loc>" in root and "old" not in root
