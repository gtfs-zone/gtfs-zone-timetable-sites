"""Download a feed and publish built files to the bucket.

Each site lives under `<slug>/` with a `manifest.json` written last, holding
the build date, the timetable-sites version, the feed's source headers, a hash per
file, so a rebuild uploads only what changed, and per page a digest without the
build date and the date that digest last changed, for the sitemap. A page whose
digest is unchanged is not uploaded again: the stored copy already carries the
date its content last changed, which is the date the footer should show.

Sites are built in shards. Each shard keeps `_shards/<nn>.json`, per site its
summary, build date and page dates, so the root is rewritten from the shard
files rather than from every site's manifest. `slugs.json` pins each catalog
feed's slug and `aliases.json` maps a renamed site's old slugs to its feed id;
the root redirects an old slug's pages to the current ones.

A catalog feed with no site, and a site that has never built, gets its feed
page published the same way, under its own slug in the shard of that slug.

Each site's route lines for the root globe, `_lines/<slug>.geojsonl.gz`, are
written by `site_data` (`data.py`); the daily `routes.pmtiles` is tiled from
all of them (`routes.py`).

Each shard also keeps `_content/<nn>.json`, per site the outcome of its last
download (ok or why the feed is unusable) and, when ok, what the zip contains.
feed-catalog reads these, listed in `_content/index.json`. Every live site
whose last download or build failed is listed with its outcome, detail and
dates in `_content/failed.json`. A feed that failed for any reason is not
downloaded again until its catalog HEAD facts or the timetable-sites version
change, or RETRY_DAYS pass.
"""

import hashlib
import json
import logging
import re
import tempfile
import zipfile
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import date
from typing import TYPE_CHECKING, BinaryIO, Protocol

from gtfs_zone_feed_fetch.store import (
    INDEX_KEY,
    Stored,
    lookup,
    parse_index,
    stored_zip,
)

from gtfs_zone_timetable_sites.build import (
    LINES_FILE,
    build_feed_page,
    build_root,
    build_site,
    page_digest,
    redirect_pages,
    unbuilt_summary,
)
from gtfs_zone_timetable_sites.config import ROOT_UPLOAD_WORKERS, UPLOAD_WORKERS, Site
from gtfs_zone_timetable_sites.data.routes import EmptyFeed
from gtfs_zone_timetable_sites.data.schema import DATA_ROOT, data_path
from gtfs_zone_timetable_sites.facts import sniff
from gtfs_zone_timetable_sites.gtfs.reader import MissingFiles
from gtfs_zone_timetable_sites.pool import isolated, run_all
from gtfs_zone_timetable_sites.status import UNUSABLE

if TYPE_CHECKING:
    import httpx
    from gtfs_zone_feed_fetch.localities import Localities

log = logging.getLogger(__name__)

MANIFEST = "manifest.json"
SLUGS = "slugs.json"
ALIASES = "aliases.json"
SHARD_PREFIX = "_shards/"
CONTENT_PREFIX = "_content/"
CONTENT_INDEX = f"{CONTENT_PREFIX}index.json"
# Every live site whose last attempt failed, with why and when.
CONTENT_FAILED = f"{CONTENT_PREFIX}failed.json"
# Each built site's route lines, `_lines/<slug>.geojsonl.gz`.
LINES_PREFIX = "_lines/"
# The root globe's tiles, rewritten daily from every site's lines.
ROUTES = data_path("routes.pmtiles")
# Keys at the root that are state, not pages, and never pruned. DATA_ROOT
# keeps every DATA_SCHEMA's tree, so a bump does not drop the one still read.
# The sha256 of every root file as last uploaded, by path.
ROOT_MANIFEST = "_root.json"
STATE = (
    SLUGS,
    ALIASES,
    SHARD_PREFIX,
    CONTENT_PREFIX,
    LINES_PREFIX,
    ROOT_MANIFEST,
    ROUTES,
    DATA_ROOT,
)
# Outcomes that are the feed's fault, or that a retry alone with the whole
# memory cap could not fix; behind sites with these do not hold back the
# heartbeat.
BAD = UNUSABLE | {"memory"}
RETRY_DAYS = 7
DETAIL_LENGTH = 200
# httpx transport failures, by exception name.
TRANSPORT_ERRORS = frozenset(
    {
        "ConnectError",
        "ReadError",
        "WriteError",
        "RemoteProtocolError",
        "LocalProtocolError",
        "ProxyError",
        "UnsupportedProtocol",
        "TooManyRedirects",
    }
)
HTTP_STATUS = re.compile(r"'(\d{3}) ")


class FeedProblem(Exception):
    """A download that is not a usable GTFS zip, as "outcome: detail"."""

    def __init__(self, outcome: str, detail: str) -> None:
        super().__init__(f"{outcome}: {detail}")


# Below this share of the sites listed so far, a catalog is taken to be broken
# and no site is deleted.
PRUNE_RATIO = 0.8


class Store(Protocol):
    def list_keys(self, prefix: str = "") -> set[str]: ...
    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, body: bytes) -> None: ...
    def delete(self, keys: set[str]) -> None: ...


class ZipSource(Protocol):
    def open(self, key: str) -> BinaryIO | None: ...


def from_store(
    zips: ZipSource, stored: Stored | None, previous: dict | None
) -> tuple[BinaryIO | None, dict] | None:
    """The feed zip feed-catalog stored, streamed to a temporary file the
    caller closes, and its source; None for the body when `previous` names the
    same zip. None when the store has no zip for the feed."""
    key = stored_zip(stored)
    if not key:
        return None
    if previous and previous.get("sha256") == stored.sha256:
        return None, previous
    body = zips.open(key)
    if body is None:
        log.info("%s is in the index but not in the store", key)
        return None
    return body, {
        "url": stored.url,
        "etag": stored.etag or None,
        "last_modified": stored.last_modified or None,
        "sha256": stored.sha256,
    }


def stored_entries(zips: Store, sites: list[Site]) -> dict[str, Stored]:
    """Each site's entry in the schedule index, by slug, for the sites whose
    zip is in the store."""
    body = zips.get(INDEX_KEY)
    if not body:
        log.warning("%s missing; every feed is downloaded", INDEX_KEY)
        return {}
    index = parse_index(body)
    entries = {}
    for site in sites:
        url = site_url(site)
        entry = lookup(index, url) if url else None
        if stored_zip(entry):
            entries[site.slug] = entry
    return entries


def download(
    http: "httpx.Client", url: str, previous: dict | None
) -> tuple[BinaryIO | None, dict]:
    """The feed zip, streamed to a temporary file the caller closes, and its
    source headers; None when `previous` still matches."""
    headers = {}
    if previous and previous.get("url") == url:
        if previous.get("etag"):
            headers["If-None-Match"] = previous["etag"]
        if previous.get("last_modified"):
            headers["If-Modified-Since"] = previous["last_modified"]
    with http.stream("GET", url, headers=headers) as response:
        if response.status_code == 304:
            return None, previous or {}
        response.raise_for_status()
        # Closed here only when the download fails.
        with ExitStack() as stack:
            body = stack.enter_context(tempfile.TemporaryFile())
            for chunk in response.iter_bytes():
                body.write(chunk)
            stack.pop_all()
        body.seek(0)
        return body, {
            "url": url,
            "etag": response.headers.get("etag"),
            "last_modified": response.headers.get("last-modified"),
        }


def read_json(store: Store, key: str) -> dict | None:
    body = store.get(key)
    return json.loads(body) if body else None


def put_json(store: Store, key: str, value: object) -> None:
    store.put(key, json.dumps(value, indent=2, sort_keys=True).encode())


def read_manifest(store: Store, slug: str) -> dict | None:
    return read_json(store, f"{slug}/{MANIFEST}")


def page_dates(
    files: dict[str, bytes], old: dict[str, dict], today: date
) -> dict[str, dict]:
    """{path: {digest, modified}} per page, keeping the old date while the
    digest is unchanged."""
    pages = {}
    for path, body in files.items():
        if not path.endswith(".html"):
            continue
        digest = page_digest(body)
        previous = old.get(path, {})
        same = previous.get("digest") == digest and previous.get("modified")
        pages[path] = {
            "digest": digest,
            "modified": previous["modified"] if same else today.isoformat(),
        }
    return pages


def publish_site(
    store: Store,
    slug: str,
    files: dict[str, bytes],
    source: dict,
    today: date,
    version: str,
) -> tuple[dict[str, int], list[str], dict[str, dict]]:
    """Upload changed files, delete the previous manifest's files no longer
    built (every key under the slug without one), then the manifest.
    Returns counts, the pages whose content changed today and every page's
    digest and date."""
    previous = read_manifest(store, slug) or {}
    old = previous.get("files", {})
    old_pages = previous.get("pages", {})
    pages = page_dates(files, old_pages, today)
    changed_pages = sorted(
        path
        for path, page in pages.items()
        if old_pages.get(path, {}).get("digest") != page["digest"]
    )
    hashes = {path: hashlib.sha256(body).hexdigest() for path, body in files.items()}
    # A page that differs from the stored one only by its build date keeps the
    # stored copy, and with it the stored hash.
    for path, page in pages.items():
        if path in old and old_pages.get(path, {}).get("digest") == page["digest"]:
            hashes[path] = old[path]
    changed = sorted(path for path in files if old.get(path) != hashes[path])
    # Pages last, so a new page never links a stylesheet that is not up yet.
    assets = [path for path in changed if not path.endswith(".html")]
    html = [path for path in changed if path.endswith(".html")]
    with ThreadPoolExecutor(max_workers=UPLOAD_WORKERS) as pool:
        for group in (assets, html):
            list(pool.map(lambda path: store.put(f"{slug}/{path}", files[path]), group))
    built = {f"{slug}/{path}" for path in files} | {f"{slug}/{MANIFEST}"}
    # The previous manifest names every file the last build uploaded; a site
    # without one is listed instead.
    if previous:
        stale = {f"{slug}/{path}" for path in old} - built
    else:
        stale = store.list_keys(f"{slug}/") - built
    store.delete(stale)
    manifest = {
        "built": today.isoformat(),
        "version": version,
        "source": source,
        "files": hashes,
        "pages": pages,
    }
    store.put(f"{slug}/{MANIFEST}", json.dumps(manifest, indent=2).encode())
    counts = {"files": len(files), "uploaded": len(changed), "deleted": len(stale)}
    return counts, changed_pages, pages


def site_entry(summary: dict, built: str, pages: dict[str, dict]) -> dict:
    """A site's line in its shard file."""
    return {
        "summary": summary,
        "built": built,
        "pages": {path: page["modified"] for path, page in pages.items()},
    }


def build_and_publish(
    store: Store,
    http: "httpx.Client",
    site: Site,
    today: date,
    version: str,
    localities: "Localities | None" = None,
    zips: ZipSource | None = None,
    stored: Stored | None = None,
) -> dict:
    """Build and publish one site from its zip in `zips` (`stored` is its
    index entry), else from a download, with municipality tags from
    `localities` when given. Returns its counts, the pages changed today, its
    shard entry and whether the zip came from the store."""
    previous = read_manifest(store, site.slug)
    # Builds depend on the date and the code, so only a second run on the same
    # day with the same version may skip.
    same_day = (
        previous
        and previous.get("built") == today.isoformat()
        and previous.get("version") == version
    )
    url = site.download_url()
    prior = previous["source"] if same_day else None
    found = from_store(zips, stored, prior) if zips is not None else None
    body, source = found or download(http, url, prior)
    if body is None:
        summary = read_json(store, f"{site.slug}/site.json") or {}
        return {
            "counts": {"files": len(previous["files"]), "uploaded": 0, "deleted": 0},
            "changed": [],
            "entry": site_entry(summary, previous["built"], previous["pages"]),
            "content": read_json(store, f"{site.slug}/content.json") or {},
            "stored": found is not None,
        }
    with body:
        files = checked_build(body, site, today, localities)
    files.pop(LINES_FILE, None)
    counts, changed, pages = publish_site(
        store, site.slug, files, source, today, version
    )
    summary = json.loads(files["site.json"])
    return {
        "counts": counts,
        "changed": changed,
        "entry": site_entry(summary, today.isoformat(), pages),
        "content": json.loads(files["content.json"]),
        "stored": found is not None,
    }


def publish_feed_page(
    store: Store, site: Site, today: date, version: str, listed: bool = False
) -> dict:
    """Publish a site's feed page in place of timetables. Returns its counts,
    the pages changed today and its shard entry."""
    files = build_feed_page(site, today, listed)
    counts, changed, pages = publish_site(store, site.slug, files, {}, today, version)
    summary = json.loads(files["site.json"])
    return {
        "counts": counts,
        "changed": changed,
        "entry": site_entry(summary, today.isoformat(), pages),
    }


def checked_build(
    body: BinaryIO, site: Site, today: date, localities: "Localities | None" = None
) -> dict[str, bytes]:
    """build_site over a seekable zip file."""
    return checked(build_site, body, site, today, localities)


def checked[T](build: Callable[..., T], body: BinaryIO, *args: object) -> T:
    """`build(body, *args)` over a seekable zip file, with a body that is not
    a usable GTFS zip raised as a FeedProblem."""
    if not zipfile.is_zipfile(body):
        body.seek(0)
        raise FeedProblem("not_zip", sniff(body.read(512)))
    body.seek(0)
    try:
        return build(body, *args)
    except zipfile.BadZipFile as exc:
        raise FeedProblem("not_zip", str(exc)) from None
    except MissingFiles as exc:
        raise FeedProblem("missing_files", str(exc)) from None
    except EmptyFeed as exc:
        raise FeedProblem("empty", str(exc)) from None
    except (ValueError, KeyError, IndexError, UnicodeDecodeError) as exc:
        raise FeedProblem("parse_error", f"{type(exc).__name__}: {exc}") from None


def classify(error: str) -> tuple[str, str]:
    """(outcome, detail) of a worker's "ExceptionType: message" error."""
    name, _, message = error.partition(": ")
    if name == "FeedProblem":
        outcome, _, detail = message.partition(": ")
        return outcome, detail
    if name == "HTTPStatusError":
        match = HTTP_STATUS.search(message)
        return "http_error", f"HTTP {match[1]}" if match else message
    if name in TRANSPORT_ERRORS:
        return "http_error", error
    if name.endswith("Timeout"):
        return "timeout", name
    if name in ("MemoryError", "BrokenProcessPool"):
        return "memory", name
    if name == "RuntimeError" and "can't start new thread" in message:
        return "memory", "can't start new thread"
    return "error", error


def site_url(site: Site) -> str | None:
    """The site's download URL, None when the catalog has none."""
    try:
        return site.download_url()
    except LookupError:
        return None


def head_facts(site: Site) -> dict:
    """The catalog's HEAD facts for the site's feed."""
    if site.catalog is None:
        return {}
    return {
        "bytes": site.catalog.static_bytes,
        "lastModified": site.catalog.last_modified,
    }


def content_entry(
    site: Site,
    today: date,
    version: str,
    outcome: str,
    detail: str,
    previous: dict | None,
    facts: dict | None = None,
) -> dict:
    """A site's line in its shard's content report."""
    same = previous and previous.get("outcome") == outcome
    entry = {
        "feedId": site.feed,
        "url": site_url(site),
        "checked": today.isoformat(),
        "version": version,
        "outcome": outcome,
        "since": previous["since"] if same else today.isoformat(),
        "head": head_facts(site),
    }
    if detail:
        entry["detail"] = detail[:DETAIL_LENGTH]
    return entry | (facts or {})


def duplicates(sites: list[Site], contents: dict[str, dict]) -> set[str]:
    """Slugs whose zip, at its last download, and route filter were the same
    as a site with a shorter (then alphabetically earlier) slug's."""
    first: dict[tuple[str, str], str] = {}
    dupes = set()
    for site in sorted(sites, key=lambda s: (len(s.slug), s.slug)):
        sha = (contents.get(site.slug) or {}).get("sha256")
        key = (sha, site.routes.model_dump_json())
        if sha and first.setdefault(key, site.slug) != site.slug:
            dupes.add(site.slug)
    return dupes


def known_bad(site: Site, previous: dict | None, today: date, version: str) -> bool:
    """Whether the feed's last download or build failed and nothing that
    could change that has changed since."""
    return bool(
        previous
        and previous.get("outcome") not in (None, "ok")
        and previous.get("version") == version
        and previous.get("url") == site_url(site)
        and previous.get("head") == head_facts(site)
        and (today - date.fromisoformat(previous["checked"])).days < RETRY_DAYS
    )


def shard_key(shard: int) -> str:
    return f"{SHARD_PREFIX}{shard:02d}.json"


def content_key(shard: int) -> str:
    return f"{CONTENT_PREFIX}{shard:02d}.json"


def lines_key(slug: str) -> str:
    return f"{LINES_PREFIX}{slug}.geojsonl.gz"


def run_shard(
    store: Store,
    shard: int,
    sites: list[Site],
    publish: Callable[[Site], dict],
    today: date,
    version: str,
    workers: int = 1,
    max_bytes: int | None = None,
    pages: list[Site] | None = None,
    timeout: float | None = None,
) -> tuple[dict[str, dict], dict[str, str], list[str]]:
    """Build and publish the shard's sites, largest feed first, skipping feeds
    known to be bad, then the feed pages of `pages` (catalog feeds with no
    site), then write its shard file and content report. A site that fails
    or is skipped keeps its previous entry and output, or gets its feed page
    when it has none. A site in the shared workers that has not finished
    after `timeout` seconds, in the shared workers or alone, is killed and
    fails as `timeout`. Returns each site's and page's result, each failure's
    error and the skipped slugs."""
    old = read_json(store, shard_key(shard)) or {}
    old_content = read_json(store, content_key(shard)) or {}
    results: dict[str, dict] = {}
    failures: dict[str, str] = {}
    skipped = sorted(
        site.slug
        for site in sites
        if known_bad(site, old_content.get(site.slug), today, version)
    )
    by_size = sorted(
        (site for site in sites if site.slug not in skipped),
        key=lambda s: -((s.catalog and s.catalog.static_bytes) or 0),
    )
    # Sites last built alone at this version skip the shared workers.
    heavy = {
        site.slug
        for site in by_size
        if workers > 1 and (old.get(site.slug) or {}).get("alone") == version
    }
    shared = [site for site in by_size if site.slug not in heavy]
    for site, result in run_all(publish, shared, workers, max_bytes, timeout):
        if isinstance(result, BaseException):
            failures[site.slug] = str(result)
            log.warning("%s failed: %s", site.slug, failures[site.slug])
        else:
            results[site.slug] = result
    # Heavy sites, and sites that ran out of address space, run one at a time
    # with every worker's share of the memory cap and the same time cap. A
    # site built this way is marked `alone` in its shard entry so the next run
    # at this version starts there.
    retry = [
        site
        for site in by_size
        if site.slug in heavy
        or (
            workers > 1
            and site.slug in failures
            and classify(failures[site.slug])[0] == "memory"
        )
    ]
    alone = max_bytes * workers if max_bytes else None
    for site in retry:
        result = isolated(publish, site, alone, timeout)
        if isinstance(result, BaseException):
            failures[site.slug] = str(result)
            log.warning("%s failed alone: %s", site.slug, failures[site.slug])
        else:
            failures.pop(site.slug, None)
            results[site.slug] = result | {
                "entry": result["entry"] | {"alone": version}
            }
    entries = {
        site.slug: results[site.slug]["entry"]
        if site.slug in results
        else old.get(site.slug)
        for site in sites
    }
    unbuilt = [site for site in sites if not entries[site.slug] and site.catalog]
    for site, listed in [(s, True) for s in unbuilt] + [
        (s, False) for s in pages or []
    ]:
        try:
            page = publish_feed_page(store, site, today, version, listed)
        except Exception as exc:
            log.warning("%s feed page failed: %s", site.slug, exc)
            entries[site.slug] = old.get(site.slug)
            continue
        entries[site.slug] = page["entry"]
        if not listed:
            results[site.slug] = page
    put_json(store, shard_key(shard), {k: v for k, v in entries.items() if v})

    put_json(
        store,
        content_key(shard),
        shard_content(sites, results, failures, skipped, old_content, today, version),
    )
    return results, failures, skipped


def shard_content(
    sites: Iterable[Site],
    results: dict[str, dict],
    failures: dict[str, str],
    skipped: list[str],
    old: dict[str, dict],
    today: date,
    version: str,
) -> dict[str, dict]:
    """A shard's content report: a skipped site keeps its `old` entry, a
    result is ok with its `content` facts, a failure has its outcome."""
    content = {}
    for site in sites:
        previous = old.get(site.slug)
        if site.slug in skipped:
            content[site.slug] = previous
        elif site.slug in results:
            facts = results[site.slug]["content"]
            content[site.slug] = content_entry(
                site, today, version, "ok", "", previous, facts
            )
        else:
            outcome, detail = classify(failures[site.slug])
            content[site.slug] = content_entry(
                site, today, version, outcome, detail, previous
            )
    return content


FAILED_FIELDS = ("outcome", "detail", "since", "checked", "feedId", "url")


def failed_sites(contents: dict[str, dict], live: set[str]) -> dict[str, dict]:
    """The content report entries of the live sites whose last attempt
    failed: outcome, detail, failing since, last tried, feed id and URL."""
    return {
        slug: {field: entry[field] for field in FAILED_FIELDS if field in entry}
        for slug, entry in sorted(contents.items())
        if slug in live and entry and entry.get("outcome") not in (None, "ok")
    }


def read_entries(store: Store) -> dict[str, dict]:
    """Every shard file's entries by slug."""
    entries: dict[str, dict] = {}
    for key in sorted(store.list_keys(SHARD_PREFIX)):
        entries |= read_json(store, key) or {}
    return entries


def content_reports(store: Store, prefix: str = CONTENT_PREFIX) -> list[str]:
    """The keys of the shards' content reports under `prefix`."""
    not_reports = {f"{prefix}index.json", f"{prefix}failed.json"}
    return sorted(store.list_keys(prefix) - not_reports)


def read_contents(store: Store, prefix: str = CONTENT_PREFIX) -> dict[str, dict]:
    """Every content report's entries by slug, of the reports under `prefix`."""
    contents: dict[str, dict] = {}
    for key in content_reports(store, prefix):
        contents |= read_json(store, key) or {}
    return contents


def publish_root(
    store: Store,
    entries: dict[str, dict],
    live: set[str],
    today: date,
    indexnow_key: str | None = None,
    contents: dict[str, dict] | None = None,
    sites: list[Site] | None = None,
    redirects: dict[str, str] | None = None,
    catalog: dict | None = None,
    slugs: dict[str, str] | None = None,
    sources: dict | None = None,
    feeds: dict | None = None,
) -> list[str]:
    """Rewrite the root pages from the shard entries of the `live` sites, plus
    a row for each of `sites` that is live but has no entry, with each site's
    status from its content report entry, and the pages of each old slug in
    `redirects` ({old slug: current slug}), the root search from `catalog`
    (data.gtfs.zone's search.json), `slugs` and `feeds` (feeds.json with
    rows), the sources page from
    `sources` (source-stats.json), and delete everything else, unless
    `live` shrank below PRUNE_RATIO of the sites listed so far. Returns the
    live slugs not built today."""
    listed = {slug: entry for slug, entry in entries.items() if slug in live}
    unbuilt = [
        unbuilt_summary(site)
        for site in sites or []
        if site.slug in live and site.slug not in listed
    ]
    files = build_root(
        [entry["summary"] for entry in listed.values()] + unbuilt,
        today,
        {slug: entry["pages"] for slug, entry in listed.items()},
        indexnow_key,
        {
            slug: {"outcome": c["outcome"], "detail": c.get("detail", "")}
            for slug, c in (contents or {}).items()
            if c and "outcome" in c
        },
        catalog,
        slugs,
        sources,
        feeds,
    )
    keys = store.list_keys()
    old_pages: dict[str, set[str]] = {old: set() for old in redirects or {}}
    for key in keys:
        old, _, path = key.partition("/")
        if old in old_pages and path.endswith("index.html"):
            old_pages[old].add(path)
    files |= redirect_pages(
        redirects or {},
        {slug: entry["pages"] for slug, entry in listed.items()},
        old_pages,
    )
    uploaded = read_json(store, ROOT_MANIFEST) or {}
    hashes = {path: hashlib.sha256(body).hexdigest() for path, body in files.items()}
    changed = [
        path
        for path in sorted(files)
        if uploaded.get(path) != hashes[path] or path not in keys
    ]
    with ThreadPoolExecutor(max_workers=ROOT_UPLOAD_WORKERS) as pool:
        list(pool.map(lambda path: store.put(path, files[path]), changed))
    put_json(store, ROOT_MANIFEST, hashes)
    put_json(store, CONTENT_INDEX, {"shards": content_reports(store)})
    put_json(store, CONTENT_FAILED, failed_sites(contents or {}, live))
    if len(live) < PRUNE_RATIO * len(entries):
        log.warning(
            "only %d sites of %d listed; not deleting any", len(live), len(entries)
        )
    else:
        dropped = {
            key
            for key in keys
            if key not in files
            and not key.startswith(STATE)
            and key.split("/", 1)[0] not in live
        }
        if dropped:
            log.info("deleting %d objects no longer built", len(dropped))
            store.delete(dropped)
    return sorted(
        slug for slug in live if entries.get(slug, {}).get("built") != today.isoformat()
    )
