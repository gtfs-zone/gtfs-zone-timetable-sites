"""`_data/v<DATA_SCHEMA>/root.json`: what the root and country pages list,
from the sites' site.json summaries and content outcomes. Countries keep their
catalog names (pages name them in their language), regions come from the bundled
boundaries, and nothing depends on the build date: a site's status (expired,
expiring) is set in the browser from its service dates. No I/O."""

import re
from collections.abc import Collection, Mapping

from anyascii import anyascii

from gtfs_zone_timetable_sites.boundaries import Region, country, region_of, regions
from gtfs_zone_timetable_sites.data.schema import data_file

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
        # A site that never built has a page once its feed page is published.
        "built": "generated" in summary,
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
