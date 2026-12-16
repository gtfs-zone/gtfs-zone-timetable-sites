"""Render a shard's pages with the Astro frontend (`web/`) from the site data
in `_data/` and publish the files whose bytes changed.

A site is rendered again only when its skip key changes: its data hash (the
`hash` of `_data/<slug>/index.json`), the frontend version and a digest of
its country's entry in root.json (name and site languages, which the feed
page's breadcrumb reads). The root pages (root, country, sources, error and
alias redirect pages) come out of every render; with no site to render, a
render runs only when the root key (the sha256 of root.json, redirects.json
and sources.json, and the frontend version) changes. A render that fails is
split in halves until the failing sites are found; a site that failed on a
key is not tried again until the key changes.

Each page keeps a content digest (`content_digest`) and the date that digest
last changed, its sitemap `lastmod`. A frontend release that changes only
markup or `_app/` names moves no date. `_app/` files are named by content
hash and uploaded once, immutable.

State lives in `_pages/<nn>.json` per shard and `_pages/root.json`, beside
`_pages/sitemaps.json`, each sitemap's newest `lastmod`, for the index.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from gtfs_zone_timetable_sites.build import BASE_URL
from gtfs_zone_timetable_sites.config import UPLOAD_WORKERS
from gtfs_zone_timetable_sites.pipeline.publish import (
    DATA_PREFIX,
    PRUNE_RATIO,
    Store,
    put_json,
    read_json,
)

log = logging.getLogger(__name__)

PAGES_PREFIX = "_pages/"
APP_PREFIX = "_app/"
ROOT_STATE = f"{PAGES_PREFIX}root.json"
SITEMAPS_STATE = f"{PAGES_PREFIX}sitemaps.json"
ROOT_DATA = ("root.json", "redirects.json", "sources.json")
# Files under a site's slug that other steps write; a site's first render
# deletes every other key there (the Python build's route pages and assets).
KEEP = frozenset({"site.json", "content.json", "manifest.json"})
# Sites per render, so a failing site costs a bounded bisection.
BATCH = 100
ERROR_LENGTH = 2000
RENDER_TIMEOUT = int(os.environ.get("TIMETABLE_SITES_RENDER_TIMEOUT", "3600"))
WEB_DIR = Path(
    os.environ.get("TIMETABLE_SITES_WEB", Path(__file__).resolve().parents[3] / "web")
)

Renderer = Callable[[Path, Path], None]


class RenderError(Exception):
    pass


def state_key(shard: int) -> str:
    return f"{PAGES_PREFIX}{shard:02d}.json"


def sitemap_key(name: str) -> str:
    return f"sitemaps/{name}.xml"


def astro_render(data_dir: Path, out_dir: Path, web_dir: Path = WEB_DIR) -> None:
    """`astro build` of `web_dir` over `data_dir` into `out_dir`."""
    astro = web_dir / "node_modules" / "astro" / "bin" / "astro.mjs"
    result = subprocess.run(
        ["node", str(astro), "build", "--outDir", str(out_dir)],
        cwd=web_dir,
        env=os.environ | {"DATA_DIR": str(data_dir), "ASTRO_TELEMETRY_DISABLED": "1"},
        capture_output=True,
        text=True,
        timeout=RENDER_TIMEOUT,
        check=False,
    )
    if result.returncode:
        tail = (result.stderr or result.stdout).strip().splitlines()[-20:]
        raise RenderError("\n".join(tail))


class _PageText(HTMLParser):
    """What a search engine reads of a page, plus its robots and hreflang."""

    SKIP = frozenset({"script", "style", "template", "noscript"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.head: list[str] = []
        self.main: list[str] = []
        self.alternates: dict[str, str] = {}
        self.noindex = False
        self._title = False
        self._jsonld = False
        self._main = 0
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "title":
            self._title = True
        elif tag == "meta":
            name = a.get("name", "").lower()
            if name == "description":
                self.head.append(f"description {a.get('content', '')}")
            elif (name == "robots" and "noindex" in a.get("content", "")) or a.get(
                "http-equiv", ""
            ).lower() == "refresh":
                self.noindex = True
        elif tag == "link":
            rel = a.get("rel", "").lower()
            if rel == "canonical":
                self.head.append(f"canonical {a.get('href', '')}")
            elif rel == "alternate" and a.get("hreflang"):
                self.alternates[a["hreflang"]] = a.get("href", "")
                self.head.append(f"alternate {a['hreflang']} {a.get('href', '')}")
        elif tag == "script" and a.get("type") == "application/ld+json":
            self._jsonld = True
        if tag == "main":
            self._main += 1
        elif self._main and tag in self.SKIP:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._title = False
        elif tag == "script":
            self._jsonld = False
        if tag == "main" and self._main:
            self._main -= 1
        elif self._main and self._skip and tag in self.SKIP:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._title:
            self.head.append(f"title {data.strip()}")
        elif self._jsonld:
            self.head.append(f"jsonld {data.strip()}")
        elif self._main and not self._skip:
            self.main.append(data)


def page_text(body: bytes) -> _PageText:
    parser = _PageText()
    parser.feed(body.decode("utf-8", "replace"))
    parser.close()
    return parser


def content_digest(body: bytes) -> str:
    """sha256 of a page's title, description, canonical, hreflang links,
    JSON-LD and the text of its `<main>` with whitespace collapsed: markup,
    classes and `_app/` names are outside it."""
    text = page_text(body)
    main = re.sub(r"\s+", " ", " ".join(text.main)).strip()
    return hashlib.sha256("\n".join([*text.head, f"main {main}"]).encode()).hexdigest()


def page_entry(body: bytes, old: dict | None, today: date) -> dict:
    """A page's state: its digest, the date that digest last changed, whether
    it stays out of the sitemap and its hreflang alternates."""
    text = page_text(body)
    digest = content_digest(body)
    same = old and old.get("digest") == digest and old.get("modified")
    entry: dict = {
        "digest": digest,
        "modified": old["modified"] if same else today.isoformat(),
    }
    if text.noindex:
        entry["noindex"] = True
    if text.alternates:
        entry["alternates"] = text.alternates
    return entry


def sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def country_contexts(root: dict) -> dict[str, str]:
    """Each listed slug's country digest: the country's key, name and the
    languages of each of its sites, which the feed page's breadcrumb reads."""
    contexts = {}
    for country in root.get("countries", []):
        sites = [s for group in country["subdivisions"] for s in group["sites"]]
        digest = sha256(
            json.dumps(
                [
                    country["key"],
                    country.get("name"),
                    sorted(s.get("languages") or [] for s in sites),
                ],
                sort_keys=True,
            ).encode()
        )
        for site in sites:
            contexts[site["slug"]] = digest
    return contexts


def put_all(store: Store, files: dict[str, bytes]) -> None:
    with ThreadPoolExecutor(max_workers=UPLOAD_WORKERS) as pool:
        list(pool.map(lambda key: store.put(key, files[key]), sorted(files)))


def read_output(out: Path) -> dict[str, bytes]:
    """Every file astro wrote, by path, without its build directories."""
    return {
        path.relative_to(out).as_posix(): path.read_bytes()
        for path in sorted(out.rglob("*"))
        if path.is_file() and not path.relative_to(out).parts[0].startswith(".")
    }


def publish_files(
    store: Store,
    prefix: str,
    files: dict[str, bytes],
    old: dict,
    today: date,
    first: bool,
) -> tuple[dict, list[str], dict[str, int]]:
    """Put the files under `prefix` whose sha256 differs from `old`'s
    (`{files, pages}`), delete `old`'s files no longer rendered (on a `first`
    render every key under `prefix` but KEEP), and return the new state, the
    listed pages whose digest changed and the counts."""
    old_files = old.get("files", {})
    old_pages = old.get("pages", {})
    hashes = {path: sha256(body) for path, body in files.items()}
    changed = {
        prefix + path: files[path]
        for path in files
        if old_files.get(path) != hashes[path]
    }
    put_all(store, changed)
    if first and prefix:
        stale = {
            key
            for key in store.list_keys(prefix)
            if key.removeprefix(prefix) not in files
            and key.removeprefix(prefix) not in KEEP
        }
    else:
        stale = {prefix + path for path in old_files if path not in files}
    store.delete(stale)
    pages = {
        path: page_entry(body, old_pages.get(path), today)
        for path, body in files.items()
        if path.endswith(".html")
    }
    moved = sorted(
        path
        for path, page in pages.items()
        if old_pages.get(path, {}).get("digest") != page["digest"]
        and listed(path, page)
    )
    counts = {"files": len(files), "uploaded": len(changed), "deleted": len(stale)}
    return {"files": hashes, "pages": pages}, moved, counts


def listed(path: str, page: dict) -> bool:
    return path.endswith("index.html") and not page.get("noindex")


def page_url(prefix: str, path: str) -> str:
    return f"{BASE_URL}/{prefix}{path.removesuffix('index.html')}"


def sitemap_urls(
    prefixed: Iterable[tuple[str, dict]],
) -> list[tuple[str, str, dict[str, str]]]:
    """(url, lastmod, alternates) of each listed page of each (prefix,
    pages) pair, a site's index first."""
    return [
        (page_url(prefix, path), page["modified"], page.get("alternates", {}))
        for prefix, pages in prefixed
        for path, page in sorted(
            pages.items(), key=lambda item: (item[0] != "index.html", item[0])
        )
        if listed(path, page)
    ]


def sitemap_xml(urls: list[tuple[str, str, dict[str, str]]]) -> bytes:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
        ' xmlns:xhtml="http://www.w3.org/1999/xhtml">',
    ]
    for loc, lastmod, alternates in urls:
        links = "".join(
            f'<xhtml:link rel="alternate" hreflang={quoteattr(lang)}'
            f" href={quoteattr(href)}/>"
            for lang, href in alternates.items()
        )
        lines.append(
            f"<url><loc>{escape(loc)}</loc><lastmod>{lastmod}</lastmod>{links}</url>"
        )
    lines.append("</urlset>")
    return ("\n".join(lines) + "\n").encode()


def sitemap_index_xml(lastmods: dict[str, str | None]) -> bytes:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for name, lastmod in sorted(lastmods.items()):
        mod = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
        lines.append(
            f"<sitemap><loc>{BASE_URL}/{sitemap_key(name)}</loc>{mod}</sitemap>"
        )
    lines.append("</sitemapindex>")
    return ("\n".join(lines) + "\n").encode()


def put_sitemap(store: Store, name: str, urls: list) -> None:
    """Write one sitemap when its bytes changed, then the index when its
    newest lastmod moved."""
    body = sitemap_xml(urls)
    if store.get(sitemap_key(name)) != body:
        store.put(sitemap_key(name), body)
    lastmods = read_json(store, SITEMAPS_STATE) or {}
    newest = max((url[1] for url in urls), default=None)
    if lastmods.get(name) != newest or store.get("sitemap.xml") is None:
        lastmods[name] = newest
        put_json(store, SITEMAPS_STATE, lastmods)
        store.put("sitemap.xml", sitemap_index_xml(lastmods))


def fetch_data(data: Store, slug: str, target: Path) -> None:
    """A site's `_data/<slug>/` files into `target/<slug>/`."""
    prefix = f"{DATA_PREFIX}{slug}/"
    index = data.get(prefix + "index.json")
    if index is None:
        raise RenderError(f"{prefix}index.json missing")

    def get(path: str) -> None:
        body = data.get(prefix + path)
        if body is None:
            raise RenderError(f"{prefix}{path} missing")
        out = target / slug / path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)

    with ThreadPoolExecutor(max_workers=UPLOAD_WORKERS) as pool:
        list(pool.map(get, json.loads(index)["files"]))
    (target / slug / "index.json").write_bytes(index)


def render_sites(
    data: Store,
    slugs: list[str],
    root_files: dict[str, bytes],
    render: Renderer,
    work: Path,
) -> tuple[dict[str, bytes], dict[str, str]]:
    """Render `slugs`, BATCH at a time, and the root pages; a failing batch
    is split in halves down to single sites. Returns the output of the
    renders that succeeded and each failed slug's error. Raises RenderError
    when the root pages alone fail: the renderer, not a site, is broken."""
    count = 0

    def attempt(batch: list[str]) -> dict[str, bytes]:
        nonlocal count
        count += 1
        data_dir = work / f"data-{count}"
        out_dir = work / f"out-{count}"
        data_dir.mkdir()
        for name, body in root_files.items():
            (data_dir / name).write_bytes(body)
        try:
            for slug in batch:
                fetch_data(data, slug, data_dir)
            render(data_dir, out_dir)
            return read_output(out_dir)
        except subprocess.TimeoutExpired as exc:
            raise RenderError(f"render timed out after {exc.timeout}s") from None
        finally:
            shutil.rmtree(data_dir, ignore_errors=True)
            shutil.rmtree(out_dir, ignore_errors=True)

    output: dict[str, bytes] = {}
    failures: dict[str, str] = {}
    pending = [slugs[i : i + BATCH] for i in range(0, len(slugs), BATCH)] or [[]]
    pending.reverse()
    checked = False
    while pending:
        batch = pending.pop()
        try:
            output |= attempt(batch)
        except RenderError as exc:
            if not checked and batch:
                try:
                    output |= attempt([])
                except RenderError as root_exc:
                    raise RenderError(f"root pages failed: {root_exc}") from None
            checked = True
            if len(batch) > 1:
                half = len(batch) // 2
                pending += [batch[half:], batch[:half]]
            elif batch:
                failures[batch[0]] = str(exc)[-ERROR_LENGTH:]
            else:
                raise
    return output, failures


def site_key(index: dict, context: str, frontend: str) -> dict:
    return {"data": index["hash"], "frontend": frontend, "context": context}


def run_pages_shard(
    data: Store,
    pages: Store,
    shard: int,
    slugs: list[str],
    frontend: str,
    today: date,
    render: Renderer = astro_render,
    indexnow_key: str | None = None,
) -> dict:
    """Render and publish the pages of the shard's sites `slugs` whose skip
    key changed, the root pages when a render ran or the root key changed,
    the shard's sitemap and the sitemap index. `data` holds `_data/`,
    `pages` takes the pages. Returns the counts, the failures and the URLs
    of listed pages whose content changed, for IndexNow."""
    old = read_json(pages, state_key(shard)) or {}
    root_files = {
        name: body
        for name in ROOT_DATA
        if (body := data.get(DATA_PREFIX + name)) is not None
    }
    root_doc = json.loads(root_files["root.json"]) if "root.json" in root_files else {}
    contexts = country_contexts(root_doc)
    root_key = {
        "data": sha256(b"".join(sha256(b).encode() for b in root_files.values())),
        "frontend": frontend,
    }
    root_old = read_json(pages, ROOT_STATE) or {}

    keys = {}
    todo = []
    for slug in sorted(slugs):
        index = data.get(f"{DATA_PREFIX}{slug}/index.json")
        if index is None:
            continue
        keys[slug] = site_key(json.loads(index), contexts.get(slug, ""), frontend)
        previous = old.get(slug) or {}
        if keys[slug] not in (previous.get("key"), previous.get("failed")):
            todo.append(slug)

    stats = {"sites": len(slugs), "rendered": 0, "uploaded": 0, "deleted": 0}
    urls: list[str] = []
    failures: dict[str, str] = {}
    state = dict(old)
    if todo or root_old.get("key") != root_key:
        with tempfile.TemporaryDirectory() as work:
            output, failures = render_sites(data, todo, root_files, render, Path(work))
        app = {k: v for k, v in output.items() if k.startswith(APP_PREFIX)}
        present = pages.list_keys(APP_PREFIX)
        put_all(pages, {k: v for k, v in app.items() if k not in present})
        by_slug: dict[str, dict[str, bytes]] = {slug: {} for slug in todo}
        root_out: dict[str, bytes] = {}
        for path, body in output.items():
            if path.startswith(APP_PREFIX):
                continue
            head, _, rest = path.partition("/")
            if head in by_slug and rest:
                by_slug[head][rest] = body
            else:
                root_out[path] = body
        for slug in todo:
            if slug in failures:
                log.warning("%s pages failed: %s", slug, failures[slug])
                state[slug] = (old.get(slug) or {}) | {
                    "failed": keys[slug],
                    "error": failures[slug],
                }
                continue
            previous = old.get(slug) or {}
            entry, moved, counts = publish_files(
                pages, f"{slug}/", by_slug[slug], previous, today, not previous
            )
            state[slug] = entry | {"key": keys[slug]}
            urls += [page_url(f"{slug}/", path) for path in moved]
            stats["rendered"] += 1
            stats["uploaded"] += counts["uploaded"]
            stats["deleted"] += counts["deleted"]
        if root_out:
            root_out["robots.txt"] = (
                f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n"
            ).encode()
            if indexnow_key:
                root_out[f"{indexnow_key}.txt"] = indexnow_key.encode()
            entry, moved, counts = publish_files(
                pages, "", root_out, root_old, today, False
            )
            if entry | {"key": root_key} != root_old:
                put_json(pages, ROOT_STATE, entry | {"key": root_key})
            urls += [page_url("", path) for path in moved]
            stats["uploaded"] += counts["uploaded"]
            stats["deleted"] += counts["deleted"]
            put_sitemap(pages, "root", sitemap_urls([("", entry["pages"])]))

    gone = set(old) - set(slugs)
    if gone and len(slugs) >= PRUNE_RATIO * len(old):
        for slug in sorted(gone):
            pages.delete({f"{slug}/{path}" for path in old[slug].get("files", {})})
            state.pop(slug)
    if state != old:
        put_json(pages, state_key(shard), state)
    put_sitemap(
        pages,
        f"{shard:02d}",
        sitemap_urls(
            (f"{slug}/", state[slug].get("pages", {})) for slug in sorted(state)
        ),
    )
    return stats | {"failed": len(failures), "failures": failures, "changed": urls}
