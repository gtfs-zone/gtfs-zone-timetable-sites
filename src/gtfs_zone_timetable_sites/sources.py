"""feed-catalog's source-stats.json as the sources page shows it."""

from collections import Counter
from datetime import date

# Catalog names, short names and links, as feed-catalog's pages name them.
CATALOGS = {
    "transitland": (
        "Transitland",
        "TL",
        "https://github.com/transitland/transitland-atlas",
    ),
    "mobilitydatabase": ("Mobility Database", "MDB", "https://mobilitydatabase.org"),
    "ntd": ("National Transit Database", "NTD", "https://www.transit.dot.gov/ntd"),
    "transitous": (
        "Transitous",
        "TS",
        "https://github.com/public-transport/transitous",
    ),
}
# source-stats.json `listings` levels, in the order a feed passes them.
LEVELS = ("realtime", "neverUp", "notRead", "readFailed", "ended", "current")


def catalog_name(key: str) -> dict:
    """A catalog's key, name, short name and link ("" for a catalog not in
    CATALOGS, named by its key)."""
    name, short, url = CATALOGS.get(key, (key, key, ""))
    return {"key": key, "name": name, "short": short, "url": url}


def share(part: int, whole: int) -> float:
    """`part` as a percentage of `whole`, for a bar width."""
    return round(100 * part / whole, 3) if whole else 0.0


def reach_rows(listings: list[dict], order: list[str]) -> list[dict]:
    """Per catalog in `order`, its feeds by how many catalogs list them (1 to
    the number of catalogs), each with its width against the largest
    catalog."""
    by_catalog: dict[str, Counter[int]] = {key: Counter() for key in order}
    for x in listings:
        for key in x["catalogs"]:
            by_catalog[key][len(x["catalogs"])] += x.get("feeds", 0)
    widest = max((c.total() for c in by_catalog.values()), default=0)
    return [
        {
            "name": catalog_name(key),
            "total": counts.total(),
            "segments": [
                {"catalogs": k, "feeds": counts[k], "width": share(counts[k], widest)}
                for k in range(1, len(order) + 1)
                if counts[k]
            ],
        }
        for key, counts in by_catalog.items()
    ]


def listing_rows(listings: list[dict], order: list[str]) -> list[dict]:
    """One row per combination of catalogs, most feeds first: which catalogs
    in `order` list it, its feeds by level with widths against the largest
    combination, and the share current."""
    rows = sorted(listings, key=lambda x: -x.get("feeds", 0))
    widest = max((x.get("feeds", 0) for x in rows), default=0)
    result = []
    for x in rows:
        feeds, levels = x.get("feeds", 0), x.get("levels") or {}
        result.append(
            {
                "catalogs": [catalog_name(k) for k in x["catalogs"]],
                "listed": [key in x["catalogs"] for key in order],
                "feeds": feeds,
                "current": levels.get("current", 0) / feeds if feeds else 0.0,
                "levels": [
                    {
                        "key": level,
                        "feeds": levels[level],
                        "width": share(levels[level], widest),
                    }
                    for level in LEVELS
                    if levels.get(level)
                ],
            }
        )
    return result


def sources_page(stats: dict) -> dict:
    """The sources page's content from source-stats.json: catalogs with the
    most feeds first, what each catalog adds and which catalogs list each
    feed, with how far those feeds get (`listings`). Without `listings`, the
    charts are empty."""
    catalogs = sorted(
        (stats.get("catalogs") or {}).items(),
        key=lambda kv: (-kv[1].get("feeds", 0), kv[0]),
    )
    order = [key for key, _ in catalogs]
    listings = stats.get("listings") or []
    order += sorted({k for x in listings for k in x["catalogs"]} - set(order))
    return {
        "generated": (made := stats.get("generated_at"))
        and date.fromisoformat(made[:10]),
        "feeds": (stats.get("duplication") or {}).get("feeds", 0),
        "order": [catalog_name(key) for key in order],
        "levels": LEVELS,
        "reach": reach_rows(listings, order) if listings else [],
        "listings": listing_rows(listings, order),
    }
