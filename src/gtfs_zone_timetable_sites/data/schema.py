"""What every site data file shares: DATA_SCHEMA, deterministic JSON bytes and
the translations.txt rows a file carries. The contract is
schema/site-data.schema.json and schema/site-data.ts. No I/O."""

import json
from collections.abc import Iterable, Mapping
from datetime import date

from gtfs_zone_feed_fetch.languages import known

from gtfs_zone_timetable_sites.gtfs.reader import Feed
from gtfs_zone_timetable_sites.languages import APPLIED

# Bumped when a reader of the old shape would misread the new one; reruns
# every site's data. Equal to DATA_SCHEMA in schema/site-data.ts.
DATA_SCHEMA = 1

# Every version's data lives under its own prefix, so a schema change can be
# written in both shapes while the page server still reads the old one.
DATA_ROOT = "_data/"


def data_path(path: str = "") -> str:
    """A bucket key under this DATA_SCHEMA's `_data/v<n>/`."""
    return f"{DATA_ROOT}v{DATA_SCHEMA}/{path}"


# Joins record_id and record_sub_id in a translation key.
SUB_ID = "\u001f"


def dense(doc: object) -> bytes:
    """Compact JSON with sorted keys: the same document gives the same bytes."""
    return json.dumps(
        doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def data_file(kind: str, **fields: object) -> bytes:
    return dense({"schema": DATA_SCHEMA, "kind": kind, **fields})


def iso(day: date | None) -> str | None:
    return day.isoformat() if day else None


def date_range(start: date | None, end: date | None) -> dict | None:
    return (
        {"start": start.isoformat(), "end": end.isoformat()} if start and end else None
    )


def translations(
    feed: Feed, records: Mapping[str, tuple[Iterable[str], Iterable[str]]]
) -> dict[str, dict[str, dict[str, str]]]:
    """The translations.txt rows the pages apply for `records` ({table: (ids,
    field values)}), by normalized language, `table.field` and key: the
    record_id (with SUB_ID and record_sub_id), "" for feed_info's row, or "="
    and the field_value for rows matched by value."""
    wanted = {
        table: (set(ids), set(values)) for table, (ids, values) in records.items()
    }
    out: dict[str, dict[str, dict[str, str]]] = {}
    for row in feed.translations:
        table = row.table_name
        if (
            not row.translation
            or table not in wanted
            or row.field_name not in APPLIED.get(table, {})
        ):
            continue
        language = known(row.language)
        if not language:
            continue
        ids, values = wanted[table]
        if row.record_id:
            if row.record_id not in ids:
                continue
            key = row.record_id + (
                f"{SUB_ID}{row.record_sub_id}" if row.record_sub_id else ""
            )
        elif table == "feed_info" and not row.field_value:
            key = ""
        elif row.field_value in values:
            key = f"={row.field_value}"
        else:
            continue
        out.setdefault(language, {}).setdefault(f"{table}.{row.field_name}", {})[
            key
        ] = row.translation
    return out
