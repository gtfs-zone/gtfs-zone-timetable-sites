"""`_data/v<DATA_SCHEMA>/root.json`: what the root and country pages list,
from the sites' summaries (`site_summary`, from each built site's
`root_facts`, else `unbuilt_summary`) and content outcomes. Countries keep
their catalog names (pages name them in their language), regions come from
the bundled boundaries, and nothing depends on the build date: a site's
status (expired, expiring) is set in the browser from its service dates.
Also redirects.json and each country's regions.json. No I/O."""

import json
import re
from collections.abc import Collection, Mapping
from urllib.parse import urlsplit

from anyascii import anyascii

from gtfs_zone_timetable_sites.boundaries import Region, country, region_of, regions
from gtfs_zone_timetable_sites.config import Site
from gtfs_zone_timetable_sites.data.routes import tidy
from gtfs_zone_timetable_sites.data.schema import data_file
from gtfs_zone_timetable_sites.i18n import FALLBACK, UI_LOCALES, join_and, t

# Outcomes that are the feed's own fault, not a passing download problem.
UNUSABLE = frozenset({"not_zip", "missing_files", "parse_error", "empty"})

OTHER = "other"


def country_key(summary: dict) -> str:
    """The lowercase country code a site is listed under."""
    return (summary.get("country_code") or OTHER).lower()


def site_region(key: str, site: dict) -> Region | None:
    """The region of country `key` a site is in: the one holding its point,
    else the one its catalog subdivision names by name or ISO code suffix
    (`Oregon` or `OR` for US-OR)."""
    if site.get("lat") is not None and site.get("lon") is not None:
        found = region_of(key, site["lat"], site["lon"])
        if found:
            return found
    name = region_key(site.get("subdivision") or "")
    if not name:
        return None
    for region in regions(key):
        if name in (region_key(region.name), region_key(region.id.partition("-")[2])):
            return region
    return None


# Words that say what kind of region a name is, not which one.
REGION_WORDS = re.compile(
    r"\b(prefecture|province|region|state|county|autonomous|community|of|the)\b"
)


def region_key(name: str) -> str:
    """A region name romanized and casefolded, without words like Prefecture,
    so `Aomori Prefecture` matches `Aomori` and `Ile-de-France` `Île-de-France`."""
    folded = REGION_WORDS.sub(" ", anyascii(name).casefold())
    return " ".join(re.findall(r"[a-z0-9]+", folded))


def subdivision_groups(key: str, members: list[dict]) -> list[dict]:
    """A country's sites as `{id, name, sites}` sections: by region, else by
    catalog subdivision (with no id), unnamed last."""
    groups: dict[str, dict] = {}
    for site in members:
        region = site_region(key, site)
        if region:
            group_id, name = region.id, region.name
        else:
            group_id, name = "", site.get("subdivision") or ""
        group = groups.setdefault(
            group_id or f"name:{name}", {"id": group_id, "name": name, "sites": []}
        )
        group["sites"].append(site)
    return sorted(groups.values(), key=lambda g: (not g["name"], g["name"].casefold()))


def unavailable(summary: dict, outcome: str | None) -> bool:
    """A site with nothing to show whatever the date: never built, the feed
    itself unusable, or no routes or service dates."""
    return (
        outcome in UNUSABLE
        or not summary.get("routes")
        or not summary.get("valid_through")
    )


def root_site(summary: dict, outcome: dict) -> dict:
    """A site's row on the root and country pages."""
    name = outcome.get("outcome")
    row: dict = {
        "slug": summary["slug"],
        "title": summary["title"],
        "source": summary.get("source") or "",
        "routes": summary.get("routes") or 0,
        "available": not unavailable(summary, name),
        # A site that never built has a page once its stub is written.
        "built": bool(summary.get("built")),
    }
    if summary.get("titles"):
        row["titles"] = summary["titles"]
    if summary.get("languages"):
        row["languages"] = summary["languages"]
    if summary.get("valid_from") and summary.get("valid_through"):
        row["service"] = {
            "start": summary["valid_from"],
            "end": summary["valid_through"],
        }
    if name:
        row["outcome"] = name
        if outcome.get("detail"):
            row["detail"] = outcome["detail"]
    return row


def boundaries_view(key: str) -> dict | None:
    """A country's boundary data credits, for its page footer."""
    doc = country(key) if key != OTHER else None
    if not doc:
        return None
    return {
        "source": doc.get("source") or "",
        "sourceUrl": doc.get("source_url") or "",
        "license": doc.get("license") or "",
        "licenseUrl": doc.get("license_url") or "",
    }


def root_data(
    summaries: list[dict],
    outcomes: dict[str, dict],
    counts: dict[str, int],
) -> bytes:
    """root.json from the sites' site.json `summaries` (feed pages' summaries,
    `feed_only`, are not listed), each slug's last download and build
    `outcomes` and the root's result `counts` (feeds with no line, with
    stop-to-stop lines only, with no country). Countries by code, sites by
    title, available ones first; the same input gives the same bytes."""
    by_country: dict[str, list[dict]] = {}
    for summary in summaries:
        if summary.get("feed_only"):
            continue
        by_country.setdefault(country_key(summary), []).append(summary)
    countries = []
    for key in sorted(by_country, key=lambda k: (k == OTHER, k)):
        members = by_country[key]
        groups = []
        for group in subdivision_groups(key, members):
            sites = sorted(
                (root_site(s, outcomes.get(s["slug"], {})) for s in group["sites"]),
                key=lambda row: (not row["available"], row["title"].casefold()),
            )
            groups.append({"id": group["id"], "name": group["name"], "sites": sites})
        entry: dict = {"key": key, "subdivisions": groups}
        name = next((s["country"] for s in members if s.get("country")), None)
        if name:
            entry["name"] = name
        if credits := boundaries_view(key):
            entry["boundaries"] = credits
        countries.append(entry)
    return data_file("root", countries=countries, counts=counts)


def alias_paths(languages: list[str], pages: Collection[str]) -> list[str]:
    """A site's feed and fares page directories ("" for the default feed
    page) among its page paths, one set per page-set language; the feed page
    alone without page paths."""
    prefixes = ["", *(f"{code.lower()}/" for code in languages[1:])]
    wanted = {
        f"{p}{page}index.html": f"{p}{page}"
        for p in prefixes
        for page in ("", "fares/")
    }
    return sorted(wanted[path] for path in pages if path in wanted) or [""]


def redirects_data(
    redirects: Mapping[str, str],
    summaries: list[dict],
    pages: Mapping[str, Collection[str]],
) -> bytes:
    """redirects.json from {old slug: current slug}: each old slug's current
    slug and the page directories under it to redirect, from the current
    site's site.json summary and page paths."""
    by_slug = {s["slug"]: s for s in summaries}
    return data_file(
        "redirects",
        aliases={
            old: {
                "to": new,
                "paths": alias_paths(
                    (by_slug.get(new) or {}).get("languages") or [],
                    pages.get(new) or (),
                ),
            }
            for old, new in redirects.items()
        },
    )


def with_locality(title: str, locality: str | None) -> str:
    """'BCTransit, Quesnel' for a site told apart by its town, else the title."""
    if locality and locality.casefold() not in title.casefold():
        return f"{title}, {locality}"
    return title


def source_label(url: str) -> str:
    """'host: file' for a download URL, e.g. 'github.com: gtfs.zip'."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    name = parts.path.rstrip("/").rsplit("/", 1)[-1]
    if parts.query:
        name = f"{name}?{parts.query}"
    if not host:
        return name
    return f"{host}: {name}" if name else host


def unbuilt_summary(site: Site) -> dict:
    """The summary of a site with no build, from its config and catalog entry."""
    catalog = site.catalog
    try:
        source = source_label(site.download_url())
    except LookupError:
        source = ""
    return {
        "slug": site.slug,
        "title": with_locality(
            site.title or (catalog and tidy(catalog.name)) or site.slug, site.locality
        ),
        "source": source,
        "country_code": catalog and catalog.country_code,
        "country": catalog and catalog.country,
        "subdivision": catalog and catalog.subdivision,
    }


def with_counts(doc: dict, key: str, counts: dict[str, int]) -> bytes:
    """GeoJSON `doc` with each feature's `count` of sites, by its `key`
    property, keeping the doc's other fields (its name, license, source)."""
    features = [
        f | {"properties": props | {"count": counts.get(props[key], 0)}}
        for f in doc["features"]
        for props in (f["properties"],)
    ]
    return json.dumps(
        doc | {"features": features},
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()


# Agencies named in a site's title before "and N others".
TITLE_AGENCIES = 3
AGENCY_NAME = "agency.agency_name"


def root_facts(summary: dict, fares: bool) -> dict:
    """What the root and redirects need of a built site's summary.json: its
    languages, agencies with their translated names, route count, service,
    place and line kind, and whether it has `fares` (fares.json)."""
    names = {
        lang: rows[AGENCY_NAME]
        for lang, rows in (summary.get("translations") or {}).items()
        if rows.get(AGENCY_NAME)
    }
    facts = {
        "languages": {
            "default": summary["languages"]["default"],
            "offered": summary["languages"]["offered"],
        },
        "agencies": [
            {"id": a["id"], "name": a["name"], "routes": a["routes"]}
            for a in summary["agencies"]
        ],
        "routes": len(summary["routes"]),
        "service": summary.get("service"),
        "place": summary.get("place"),
        "lines": summary.get("lines") or "",
        "fares": fares,
    }
    if names:
        facts["agencyNames"] = names
    return facts


def page_languages(site: Site, facts: dict) -> list[str]:
    """The page sets' languages, the default first; a pinned `locale`
    replaces the feed's default."""
    offered = facts["languages"]["offered"]
    first = site.locale or facts["languages"]["default"]
    return [first, *(code for code in offered[1:] if code != first)]


def agency_title(site: Site, facts: dict, lang: str) -> str:
    """The configured title, else the agencies running the most routes in
    `lang`, else the catalog's feed name, else the slug."""
    if site.title:
        return site.title
    locale = lang if lang in UI_LOCALES else FALLBACK
    rows = (facts.get("agencyNames") or {}).get(lang) or {}
    agencies = facts["agencies"]
    running = [a for a in agencies if a["routes"] > 0] or agencies
    names = [
        name
        for a in running
        if (
            name := tidy(
                rows.get(a["id"])
                or (a["name"] and rows.get(f"={a['name']}"))
                or a["name"]
                or ""
            )
        )
    ]
    if len(names) > TITLE_AGENCIES:
        rest = len(names) - TITLE_AGENCIES
        names = [*names[:TITLE_AGENCIES], t(locale, "others", n=rest)]
    if names:
        return join_and(names, locale)
    return (site.catalog and tidy(site.catalog.name)) or site.slug


def site_summary(site: Site, facts: dict) -> dict:
    """A built site's summary for root_data from its `root_facts`: titles per
    page set, the catalog's country, else the one its stops are in, and the
    page paths redirects_data takes."""
    languages = page_languages(site, facts)
    titles = {
        lang: with_locality(agency_title(site, facts, lang), site.locality)
        for lang in languages
    }
    others = {
        lang: title for lang, title in titles.items() if title != titles[languages[0]]
    }
    place = facts.get("place") or {}
    service = facts.get("service") or {}
    catalog = site.catalog
    try:
        source = source_label(site.download_url())
    except LookupError:
        source = ""
    prefixes = ["", *(f"{code.lower()}/" for code in languages[1:])]
    pages = [f"{p}index.html" for p in prefixes]
    if facts.get("fares"):
        pages += [f"{p}fares/index.html" for p in prefixes]
    summary = {
        "slug": site.slug,
        "title": titles[languages[0]],
        "languages": languages,
        "source": source,
        "routes": facts["routes"],
        "valid_from": service.get("start"),
        "valid_through": service.get("end"),
        "country_code": (catalog and catalog.country_code) or place.get("countryCode"),
        "country": (catalog and catalog.country) or place.get("country"),
        "subdivision": catalog and catalog.subdivision,
        "lat": place.get("lat"),
        "lon": place.get("lon"),
        "lines": facts.get("lines") or "",
        "pages": pages,
        "built": True,
    }
    if others:
        summary["titles"] = others
    return summary


def regions_files(summaries: list[dict]) -> dict[str, bytes]:
    """Each listed country's regions.json, by country key: its bundled
    boundaries with each region's `count` of sites."""
    by_country: dict[str, list[dict]] = {}
    for summary in summaries:
        if not summary.get("feed_only"):
            by_country.setdefault(country_key(summary), []).append(summary)
    files = {}
    for key, members in sorted(by_country.items()):
        boundaries = country(key) if key != OTHER else None
        if boundaries:
            files[key] = with_counts(
                boundaries,
                "id",
                {
                    g["id"]: len(g["sites"])
                    for g in subdivision_groups(key, members)
                    if g["id"]
                },
            )
    return files
