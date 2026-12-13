"""Route files and the timetables the Python build shows for them on a fixed
date, for web/tests/timetable-parity.test.ts: each day's name, notes and
tables as `pages.day_views` makes them, in the default page set.

    uv run python -I scripts/timetable_parity.py --out DIR FEED...

A FEED is a GTFS zip or a directory of GTFS files (`tests/fixtures/<name>`).
Each gives `DIR/<name>.jsonl`: a header line, then one line per route group
with its route file and the expected days. Dates are days since 1970-01-01.
Block continuations to other routes are left out of the notes, as a route
file cannot name them; the header counts the columns that had one.
"""

import argparse
import io
import json
import zipfile
from datetime import date, timedelta
from pathlib import Path

from gtfs_zone_feed_fetch.facts import zip_digest

from gtfs_zone_timetable_sites import pages
from gtfs_zone_timetable_sites.build import (
    feed_fares,
    merge_map,
    merge_routes,
    page_sets,
    site_feed,
    site_timetables,
    stop_readings,
)
from gtfs_zone_timetable_sites.config import Site
from gtfs_zone_timetable_sites.data.writer import feed_data, whole_feed
from gtfs_zone_timetable_sites.gtfs.service import EPOCH
from gtfs_zone_timetable_sites.languages import feed_languages, translate
from gtfs_zone_timetable_sites.pages import (
    TimeText,
    booking_marks,
    day_views,
    fare_badges,
    fare_charts,
    feed_amenities,
)
from gtfs_zone_timetable_sites.timetable import relabel


def day(value: date) -> int:
    return (value - EPOCH).days


def source(path: Path) -> bytes:
    """A zip's bytes, or a directory's GTFS files zipped."""
    if path.is_file():
        return path.read_bytes()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for file in sorted(path.iterdir()):
            if file.suffix in (".txt", ".geojson"):
                archive.writestr(file.name, file.read_text())
    return buffer.getvalue()


def time_text(time: TimeText | None) -> str | None:
    if time is None:
        return None
    days = f"{time.days:+d}" if time.days else ""
    return f"{time.text}{'P' if time.pm else ''}{days}"


def seconds(steps: tuple[int | None, ...]) -> list[int | None]:
    """`pages.minute_steps` back to seconds."""
    out: list[int | None] = []
    minute = None
    for step in steps:
        if step is None:
            out.append(None)
            continue
        minute = step if minute is None else minute + step
        out.append(minute * 60)
    return out


def table_json(view: pages.TableView) -> dict:
    return {
        "title": view.title,
        "anchor": view.anchor,
        "heads": [
            [h.number, h.headsign, h.every, h.shaded, h.note, h.bikes, h.wheelchair]
            for h in view.heads
        ],
        "headsigns": [[s.text, s.span, s.shaded] for s in view.headsigns],
        "show": [
            view.show_numbers,
            view.show_headsigns,
            view.show_notes,
            view.show_amenities,
        ],
        "rows": [
            [
                r.name,
                r.zone,
                r.google,
                list(r.paths),
                r.rail,
                r.dot_x,
                r.solid,
                r.wheelchair,
                r.num,
                r.approx,
                r.code,
                r.platform,
                r.fare_zone,
                r.reading,
                r.reading_lang,
                r.unnamed,
                list(r.members),
            ]
            for r in view.rows
        ],
        "cells": [
            [
                [
                    time_text(c.arrival),
                    time_text(c.time),
                    [time_text(w) for w in c.window] if c.window else None,
                    c.untimed,
                    c.mark,
                    c.booking,
                ]
                for c in r.cells
            ]
            for r in view.rows
        ],
        "legend": [[k.icon, k.text, k.letter] for k in view.legend],
        "trips": view.trips,
        "gutter": view.gutter,
        "live": {
            "trips": list(view.trip_ids),
            "stops": list(view.stop_ids),
            "sched": [seconds(s) for s in view.sched],
            "shifts": list(view.shifts),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("feeds", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--today", type=date.fromisoformat, help="default: first service date + 10"
    )
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for path in args.feeds:
        write_feed(path, args.out, args.today)


def write_feed(path: Path, out: Path, today: date | None) -> None:
    zip_bytes = source(path)
    name = path.stem if path.is_file() else path.name
    site = Site(slug="parity")
    data = feed_data(whole_feed(zip_bytes, site), site.slug, zip_digest(zip_bytes)[1])
    summary = json.loads(data["summary.json"])
    first = summary["service"] and date.fromisoformat(summary["service"]["start"])
    today = today or (first or date(2026, 1, 1)) + timedelta(days=10)

    read = site_feed(zip_bytes, site, today)
    feed = merge_routes(read)
    timetables = site_timetables(feed, site, today)
    lang, locale = page_sets(read, site)[0].lang, page_sets(read, site)[0].locale
    text = translate(feed, lang)
    readings = stop_readings(feed, feed_languages(read).readings)
    _, marked = feed_amenities([t for rt in timetables for t in rt.tables], locale)
    _, routes_fares, _ = feed_fares(
        read,
        [{c.trip_id for t in rt.tables for c in t.columns} - {""} for rt in timetables],
    )

    # Head route_id to its route file, by the data writer's groups.
    into = merge_map(read.routes)
    keys = {}
    for file, body in data.items():
        if file.startswith("routes/"):
            route = json.loads(body)
            keys[into[route["routes"][0]["id"]]] = route
    zones = {a["id"]: a["timezone"] for a in summary["agencies"]}
    default_zone = summary["agencies"][0]["timezone"] if summary["agencies"] else "UTC"

    # Continuations to other routes, counted, then left out of the notes.
    continued = 0
    continuation = pages.continuation

    def counted(*args: object, **kwargs: object) -> None:
        nonlocal continued
        if continuation(*args, **kwargs) is not None:
            continued += 1
        return None

    pages.continuation = counted
    groups = []
    try:
        for rt, fares in zip(timetables, routes_fares, strict=True):
            route = keys.get(rt.route.route_id)
            if route is None:
                continue
            tables = [relabel(t, text, readings) for t in rt.tables]
            days = day_views(
                text,
                tables,
                site.time_format,
                marked,
                locale,
                None,
                today,
                fare_badges(fares, locale),
                booking_marks(rt.tables),
            )
            head = next(r for r in summary["routes"] if r["key"] == route["key"])
            groups.append(
                {
                    "key": route["key"],
                    "timezone": zones.get(head["agency"], default_zone),
                    "data": route,
                    "network": head.get("network", ""),
                    "fareZones": fare_badges(fares, locale),
                    "fareCharts": [
                        [
                            c.caption,
                            c.note,
                            list(c.heads),
                            [[p, list(r)] for p, r in c.rows],
                        ]
                        for c in fare_charts(fares, locale)
                    ],
                    "window": [rt.state, day(rt.state_date) if rt.state_date else None],
                    "days": [
                        {
                            "anchor": d.anchor,
                            "name": d.name,
                            "notes": list(d.notes),
                            "valid": d.valid,
                            "first": d.first,
                            "last": d.last,
                            "trips": d.trips,
                            "runs": d.runs,
                            "tables": [table_json(t) for t in d.tables],
                        }
                        for d in days
                    ],
                }
            )
    finally:
        pages.continuation = continuation
    header = {
        "feed": name,
        "today": day(today),
        "days": site.horizon_days,
        "feedFirst": summary["service"]["start"] if summary["service"] else None,
        "timeFormat": site.time_format,
        "lang": lang,
        "locale": locale,
        "defaultLang": summary["languages"]["default"],
        "readings": summary["languages"]["readings"],
        "marked": sorted(marked),
        "fares": summary["fares"],
        "continued": continued,
    }
    with (out / f"{name}.jsonl").open("w") as file:
        for line in [header, *groups]:
            file.write(json.dumps(line, separators=(",", ":"), ensure_ascii=False))
            file.write("\n")


if __name__ == "__main__":
    main()
