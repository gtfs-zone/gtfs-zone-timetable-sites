"""`_data/v<DATA_SCHEMA>/pages.json`: every page the page server serves that
search engines may index, for sitemap.xml and IndexNow. A page comes in each
of its languages, the default first, with the date the data it renders last
changed: root.json for the root pages, the country's entry in root.json for
a country page, the site's data hash for a site's feed and fares pages.

A stub's page leaves the index once its feed has been down for more than
NOINDEX_DOWN_DAYS on the day of the request, which the page server decides;
its entry carries the date the feed went down for that. Pages that are never
indexed (sources, old slugs' redirects, a site with `index: false`, a stub
of an unnamed feed, a fares page with only the error) are left out. No I/O."""

import hashlib
import json
from collections import Counter
from datetime import date

from gtfs_zone_timetable_sites.config import Site
from gtfs_zone_timetable_sites.data.root import page_languages
from gtfs_zone_timetable_sites.data.schema import data_file, dense
from gtfs_zone_timetable_sites.i18n import FALLBACK, UI_LOCALES

# The root's languages, the default first.
ROOT_LOCALES = (FALLBACK, *sorted(UI_LOCALES - {FALLBACK}))


def root_path(locale: str) -> str:
    return "" if locale == FALLBACK else f"lang/{locale}/"


def country_languages(country: dict) -> list[str]:
    """The UI languages of a root.json country's sites, the one most sites
    offer first; English when none has a catalog. As `countryLanguages` in
    web/src/paths.ts."""
    counts = Counter(
        code
        for group in country["subdivisions"]
        for site in group["sites"]
        for code in site.get("languages") or ()
        if code in UI_LOCALES
    )
    ranked = sorted(counts, key=lambda code: (-counts[code], code != FALLBACK, code))
    return ranked or [FALLBACK]


def sha256_of(text: str | bytes) -> str:
    return hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()


def root_pages(root: bytes) -> list[dict]:
    """The root and country pages, from root.json's bytes."""
    pages = [
        {
            "paths": [[locale, root_path(locale)] for locale in ROOT_LOCALES],
            "source": sha256_of(root),
        }
    ]
    for country in json.loads(root)["countries"]:
        key = country["key"]
        codes = country_languages(country)
        base = f"countries/{key}/"
        pages.append(
            {
                "paths": [[codes[0], base]]
                + [[code, f"{base}{code}/"] for code in codes[1:]],
                "source": sha256_of(dense(country)),
            }
        )
    return pages


def site_pages(site: Site, state: dict) -> list[dict]:
    """A site's indexable feed and fares pages from its site data state
    entry: built (`root` facts and data `hash`) or a stub (`stub`, its
    index.json sha256)."""
    if not site.index:
        return []
    base = f"{site.slug}/"
    if state.get("root"):
        facts = state["root"]
        languages = page_languages(site, facts)
        sets = [[languages[0], ""]] + [
            [code, f"{code.lower()}/"] for code in languages[1:]
        ]
        source = state.get("hash") or ""
        pages = [{"paths": [[c, base + p] for c, p in sets], "source": source}]
        fares_error = (state.get("content") or {}).get("faresError")
        if facts.get("fares") and not fares_error:
            pages.append(
                {
                    "paths": [[c, f"{base}{p}fares/"] for c, p in sets],
                    "source": source,
                }
            )
        return pages
    feed = site.catalog
    if "stub" not in state or feed is None or not feed.name.strip():
        return []
    # A stub has no feed languages: English unless the site pins one.
    page = {"paths": [[site.locale or FALLBACK, base]], "source": state["stub"]}
    if feed.state == "down" and feed.since:
        page["downSince"] = feed.since[:10]
    return [page]


def pages_data(
    pages: list[dict],
    previous: dict | None,
    sources: dict[str, str],
    today: date,
) -> tuple[bytes, dict[str, str], list[str]]:
    """pages.json from `pages` ({paths, source, downSince?}), keeping each
    page's lastmod from `previous` (the last pages.json) while its `sources`
    hash (by default path, from the last run) is the same. Returns pages.json,
    the hashes to keep and the paths whose lastmod moved."""
    old = {
        page["paths"][0][1]: page["lastmod"]
        for page in (previous or {}).get("pages", [])
    }
    entries = []
    hashes = {}
    moved = []
    for page in sorted(pages, key=lambda p: p["paths"][0][1]):
        key = page["paths"][0][1]
        # A new language moves the page as much as new data does.
        digest = sha256_of(page["source"] + json.dumps(page["paths"]))
        hashes[key] = digest
        if sources.get(key) == digest and key in old:
            lastmod = old[key]
        else:
            lastmod = today.isoformat()
            moved += [path for _, path in page["paths"]]
        entry = {"paths": page["paths"], "lastmod": lastmod}
        if "downSince" in page:
            entry["downSince"] = page["downSince"]
        entries.append(entry)
    return data_file("pages", pages=entries), hashes, moved
