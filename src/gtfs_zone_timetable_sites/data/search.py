"""search.json for the root's search and globe: data.gtfs.zone's search.json
entries keyed by slug, cut to what the islands read, with each site's other
page-set languages and line kind. No I/O."""

from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit

from gtfs_zone_timetable_sites.data.schema import dense

# search.json's `ln` for a summary's `lines`.
LINE_KINDS = {"shapes": 2, "stops": 1}

# search.json fields root.js reads.
SEARCH_FIELDS = ("n", "s", "a", "p", "pt", "cc", "st", "m")


# A sources.json row's `fields` keys whose string values name or identify
# the feed: Transitland, Mobility Database, NTD and Transitous fields.
FIELD_NAMES = (
    "name",
    "feed_name",
    "provider",
    "agency_name",
    "x-mvo-id",
    "x-data-gov-fr-dataset-id",
)
# The same in `fields.operator` (Transitland).
OPERATOR_NAMES = ("name", "short_name", "onestop_id")


def row_names(row: dict) -> list[str]:
    """A row's names and ids in its catalog: its `feedId` and the FIELD_NAMES,
    OPERATOR_NAMES and `external_ids` of its `fields`."""
    fields = row.get("fields") or {}
    operator = fields.get("operator") or {}
    values = [
        row.get("feedId"),
        *(fields.get(key) for key in FIELD_NAMES),
        *(operator.get(key) for key in OPERATOR_NAMES),
        *(e.get("external_id") for e in fields.get("external_ids") or []),
    ]
    return [v.strip() for v in values if isinstance(v, str) and v.strip()]


def alt_names(entry: dict, rows: list[dict]) -> list[str]:
    """search.json's `a` with the names and ids of the feed's rows, leaving
    out any that the name, subtitle or another of them contains."""
    folded: dict[str, str] = {}
    for name in sorted({*entry.get("a", []), *(n for r in rows for n in row_names(r))}):
        folded.setdefault(name.casefold(), name)
    shown = [entry.get(k, "").casefold() for k in ("n", "s")]
    return sorted(
        name
        for low, name in folded.items()
        if not any(low in text for text in shown)
        and not any(low != other and low in other for other in folded)
    )


def search_feeds(
    catalog: dict | None,
    slugs: dict[str, str],
    languages: Mapping[str, Sequence[str]],
    lines: Mapping[str, str],
    feeds: dict | None = None,
    boxes: Mapping[str, Sequence[float]] | None = None,
) -> list[dict]:
    """search.json's feeds for root.js: data.gtfs.zone's search.json entries with `i`
    the feed's slug ("" with none), each URL cut to its host, `rs` without
    the schedule, the fields root.js does not read dropped, `a` with the
    names and ids of the feed's rows in `feeds` (feeds.json with `rows`),
    `lg` the other page-set languages of a site with several `languages`
    (by slug, the default first) and `ln` the site's globe `lines` (by slug,
    "shapes", "stops" or "") (2 with a line from shapes.txt, 1 with only
    stop-to-stop lines, absent with none) and `b` the [west, south, east,
    north] box of its globe lines (by slug, `lines_box`) with `ln`."""
    rows = {f["feedId"]: f.get("rows", []) for f in (feeds or {}).get("feeds", [])}
    langs = {
        slug: list(codes[1:]) for slug, codes in languages.items() if len(codes) > 1
    }
    kinds = {slug: LINE_KINDS[kind] for slug, kind in lines.items() if kind}
    feeds = []
    for entry in (catalog or {}).get("feeds", []):
        slug = slugs.get(entry["i"], "")
        feed = {"i": slug} | {k: entry[k] for k in SEARCH_FIELDS if entry.get(k)}
        if names := alt_names(entry, rows.get(entry["i"], [])):
            feed["a"] = names
        else:
            feed.pop("a", None)
        feed["rs"] = {
            role: state
            for role, state in entry.get("rs", {}).items()
            if role != "scheduled"
        }
        feed["u"] = {
            role: sorted({f"https://{host}" for url in urls if (host := url_host(url))})
            for role, urls in entry.get("u", {}).items()
        }
        if slug in langs:
            feed["lg"] = langs[slug]
        if slug in kinds:
            feed["ln"] = kinds[slug]
            if box := (boxes or {}).get(slug):
                feed["b"] = list(box)
        feeds.append(feed)
    return feeds


def result_counts(feeds: list[dict]) -> list[tuple[str, int]]:
    """The counts in the root's results header over search.json's `feeds`,
    by i18n key: feeds with no line, with only stop-to-stop lines and with
    no country."""
    return [
        ("root.no_line", sum(1 for f in feeds if "ln" not in f)),
        (
            "root.stop_lines_only",
            sum(1 for f in feeds if f.get("ln") == LINE_KINDS["stops"]),
        ),
        ("root.no_place", sum(1 for f in feeds if not f.get("cc"))),
    ]


# root.json's `counts` field for each result count key.
COUNT_FIELDS = {
    "root.no_line": "noLine",
    "root.stop_lines_only": "stopLinesOnly",
    "root.no_place": "noPlace",
}


def url_host(url: str) -> str:
    """A URL's host, without credentials or port; "" when it has none."""
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def search_data(feeds: list[dict]) -> bytes:
    """search.json from `search_feeds`; the same input gives the same bytes."""
    return dense({"feeds": feeds})
