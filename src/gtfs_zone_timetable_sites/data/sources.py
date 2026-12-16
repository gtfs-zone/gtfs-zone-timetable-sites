"""`_data/v<DATA_SCHEMA>/sources.json`: the parts of feed-catalog's
source-stats.json the sources page shows, as the root step writes it. No I/O."""

from gtfs_zone_timetable_sites.data.schema import data_file


def catalog_counts(stats: dict) -> dict:
    """A catalog's feeds, and its entries read, kept and excluded by reason
    when source-stats.json gives them."""
    out: dict = {"feeds": stats.get("feeds", 0)}
    for field in ("read", "kept"):
        if field in stats:
            out[field] = stats[field]
    if stats.get("excluded"):
        out["excluded"] = dict(stats["excluded"])
    return out


def sources_data(stats: dict) -> bytes:
    """sources.json from source-stats.json: its date, the feed count, each
    catalog's counts and the listings by combination of catalogs, in the
    file's order. The same input gives the same bytes."""
    made = stats.get("generated_at")
    return data_file(
        "sources",
        generated=made[:10] if made else None,
        feeds=(stats.get("duplication") or {}).get("feeds", 0),
        catalogs={
            key: catalog_counts(value)
            for key, value in (stats.get("catalogs") or {}).items()
        },
        listings=[
            {
                "catalogs": list(x["catalogs"]),
                "feeds": x.get("feeds", 0),
                "levels": dict(x.get("levels") or {}),
            }
            for x in stats.get("listings") or []
        ],
    )
