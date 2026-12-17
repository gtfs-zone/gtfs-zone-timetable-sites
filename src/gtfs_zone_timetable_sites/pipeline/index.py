"""The site-wide data under `_data/v<DATA_SCHEMA>/`, from every shard's
site data state and content report once every shard has run:

- `root.json`: the root and country pages' sites (`data/root.py`);
- `redirects.json`: old slugs and the pages to redirect;
- `sources.json`: the sources page (`data/sources.py`);
- `search.json`: the root's search and globe (`data/search.py`);
- `countries/<cc>/regions.json`: a country page's regions with site counts;
- `_content/index.json`: the shards' content reports, for feed-catalog;
- `pages.json`: every indexable page with the date its data last changed
  (`data/pages.py`), and `_pages.json`, the hash of that data per page as of
  this run, which moves the date on the next one.

Only files whose sha256 differs from INDEX_MANIFEST's are uploaded, and a
file no longer written (a country gone) is deleted.
"""

import hashlib
import json
import logging
from datetime import date, timedelta

from gtfs_zone_timetable_sites.config import Site
from gtfs_zone_timetable_sites.data.pages import pages_data, root_pages, site_pages
from gtfs_zone_timetable_sites.data.root import (
    redirects_data,
    regions_files,
    root_data,
    site_summary,
    unbuilt_summary,
)
from gtfs_zone_timetable_sites.data.schema import data_path, dense
from gtfs_zone_timetable_sites.data.search import (
    COUNT_FIELDS,
    result_counts,
    search_data,
    search_feeds,
)
from gtfs_zone_timetable_sites.data.sources import sources_data
from gtfs_zone_timetable_sites.pipeline.data import DATA_CONTENT, DATA_SHARDS
from gtfs_zone_timetable_sites.pipeline.publish import (
    BAD,
    Store,
    content_reports,
    put_json,
    read_contents,
    read_json,
)

log = logging.getLogger(__name__)

ROOT = data_path("root.json")
REDIRECTS = data_path("redirects.json")
SOURCES = data_path("sources.json")
SEARCH = data_path("search.json")
DATA_CONTENT_INDEX = f"{DATA_CONTENT}index.json"
PAGES = data_path("pages.json")
PAGES_STATE = data_path("_pages.json")
# The sha256 of every file publish_index last wrote, by key.
INDEX_MANIFEST = data_path("_index.json")


def regions_key(key: str) -> str:
    return data_path(f"countries/{key}/regions.json")


def read_states(store: Store) -> dict[str, dict]:
    """Every shard's site data state entries by slug."""
    states: dict[str, dict] = {}
    for key in sorted(store.list_keys(DATA_SHARDS)):
        states |= read_json(store, key) or {}
    return states


def summaries(sites: list[Site], states: dict[str, dict]) -> list[dict]:
    """Each site's summary for root_data: from its stored `root_facts` once
    its data has built, else from its catalog entry, built when it has a
    stub."""
    out = []
    for site in sites:
        state = states.get(site.slug) or {}
        if state.get("root"):
            out.append(site_summary(site, state["root"]))
        else:
            out.append(unbuilt_summary(site) | {"built": "stub" in state})
    return out


def index_files(
    sites: list[Site],
    states: dict[str, dict],
    contents: dict[str, dict],
    redirects: dict[str, str],
    catalog: dict | None,
    slugs: dict[str, str],
    stats: dict | None,
    feeds: dict | None,
    reports: list[str],
) -> dict[str, bytes]:
    """Every site-wide data file by key. `catalog` is data.gtfs.zone's
    search.json, `stats` feed-catalog's source-stats.json, `feeds`
    feeds.json with rows, `redirects` {old slug: current slug} and `reports`
    the content report keys. No I/O."""
    rows = summaries(sites, states)
    search = search_feeds(
        catalog,
        slugs,
        {row["slug"]: row.get("languages") or [] for row in rows},
        {row["slug"]: row.get("lines") or "" for row in rows},
        feeds,
        {slug: state["box"] for slug, state in states.items() if state.get("box")},
    )
    counts = {COUNT_FIELDS[key]: n for key, n in result_counts(search)}
    outcomes = {
        slug: {"outcome": c["outcome"], "detail": c.get("detail", "")}
        for slug, c in contents.items()
        if c and "outcome" in c
    }
    files = {
        ROOT: root_data(rows, outcomes, counts),
        REDIRECTS: redirects_data(
            redirects, rows, {row["slug"]: row.get("pages") or [] for row in rows}
        ),
        SEARCH: search_data(search),
        DATA_CONTENT_INDEX: dense({"shards": reports}),
    }
    if stats is not None:
        files[SOURCES] = sources_data(stats)
    for key, body in regions_files(rows).items():
        files[regions_key(key)] = body
    return files


def page_files(
    root: bytes,
    sites: list[Site],
    stubs: list[Site],
    states: dict[str, dict],
    previous: dict | None,
    sources: dict[str, str] | None,
    today: date,
) -> tuple[dict[str, bytes], list[str]]:
    """pages.json and PAGES_STATE from root.json's bytes, the `sites` and
    `stubs` (catalog feeds with no site) with their states, and the previous
    pages.json and PAGES_STATE. Returns them by key and the page paths whose
    lastmod moved. No I/O."""
    pages = root_pages(root)
    for site in sites + stubs:
        pages += site_pages(site, states.get(site.slug) or {})
    body, hashes, moved = pages_data(pages, previous, sources or {}, today)
    return {PAGES: body, PAGES_STATE: dense(hashes)}, moved


def publish_index(
    store: Store,
    sites: list[Site],
    redirects: dict[str, str],
    catalog: dict | None,
    slugs: dict[str, str],
    stats: dict | None,
    feeds: dict | None,
    stubs: list[Site] | None = None,
    today: date | None = None,
) -> tuple[dict[str, int], list[str]]:
    """Write the site-wide data files that changed and delete those no longer
    written. Returns the counts of files, uploads and deletions, and the page
    paths whose lastmod moved; none on the first run, when every page is new
    to pages.json but not to search engines."""
    states = read_states(store)
    files = index_files(
        sites,
        states,
        read_contents(store, DATA_CONTENT),
        redirects,
        catalog,
        slugs,
        stats,
        feeds,
        content_reports(store, DATA_CONTENT),
    )
    previous = read_json(store, PAGES)
    pages, moved = page_files(
        files[ROOT],
        sites,
        stubs or [],
        states,
        previous,
        read_json(store, PAGES_STATE),
        today or date.today(),
    )
    files |= pages
    if previous is None:
        moved = []
    old = read_json(store, INDEX_MANIFEST) or {}
    hashes = {key: hashlib.sha256(body).hexdigest() for key, body in files.items()}
    changed = sorted(key for key in files if old.get(key) != hashes[key])
    for key in changed:
        store.put(key, files[key])
    stale = set(old) - set(files)
    if stale:
        store.delete(stale)
    if hashes != old:
        put_json(store, INDEX_MANIFEST, hashes)
    stats_out = {
        "files": len(files),
        "uploaded": len(changed),
        "deleted": len(stale),
        "moved": len(moved),
    }
    log.info("site index: %s", json.dumps(stats_out))
    return stats_out, moved


def behind_sites(
    contents: dict[str, dict], slugs: set[str], today: date
) -> tuple[set[str], set[str]]:
    """The `slugs` whose last data try did not succeed recently, and those of
    them whose feed is known bad (BAD), from the data content reports."""
    # The shards that end a day's run may finish after midnight UTC.
    since = (today - timedelta(days=1)).isoformat()
    behind = {
        slug
        for slug in slugs
        if not (entry := contents.get(slug))
        or entry.get("outcome") != "ok"
        or (entry.get("checked") or "") < since
    }
    bad = {slug for slug in behind if (contents.get(slug) or {}).get("outcome") in BAD}
    return behind, bad
