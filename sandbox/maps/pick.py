"""Pick one feed per bucket by attribute and write feeds.json.

Named buckets try their candidate feed ids in order, downloading each, and
take the first whose attributes pass the bucket's test. Scan buckets take the
best of the zips already in the CLI's feed cache.

    uv run python -m sandbox.maps.pick
"""

import json
import logging
import math
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from gtfs_zone_timetable_sites.build import site_timetables
from gtfs_zone_timetable_sites.facts import feed_facts
from gtfs_zone_timetable_sites.gtfs.reader import Feed, read_feed
from sandbox.maps.feeds import CACHE, CATALOG, FEED_SET, catalog, feed_zip, site_for

log = logging.getLogger(__name__)

MAX_BYTES = 50_000_000
SLUG_MAP = CATALOG.parent / "_slugs.json"
RAIL = {0, 1, 2, 12}

type Attrs = dict[str, Any]


def span_km(feed: Feed) -> float:
    """Diagonal of the stops' bounding box, in km."""
    points = [(s.lat, s.lon) for s in feed.stops.values() if s.lat and s.lon]
    if not points:
        return 0.0
    lats = [p[0] for p in points]
    lons = [p[1] for p in points]
    mid = math.radians((min(lats) + max(lats)) / 2)
    dy = (max(lats) - min(lats)) * 111.2
    dx = (max(lons) - min(lons)) * 111.2 * math.cos(mid)
    return math.hypot(dx, dy)


def loop_share(feed: Feed) -> float:
    """Share of routes whose trips mostly start and end at the same station."""
    loops: dict[str, list[bool]] = {}
    for trip_id, times in feed.stop_times.items():
        trip = feed.trips.get(trip_id)
        if trip is None or len(times) < 3:
            continue
        first = feed.station(times[0].stop_id)
        last = feed.station(times[-1].stop_id)
        loops.setdefault(trip.route_id, []).append(first == last)
    looped = [sum(v) > len(v) / 2 for v in loops.values()]
    return sum(looped) / len(looped) if looped else 0.0


def non_latin(feed: Feed) -> float:
    """Share of stop names with a character outside Latin scripts."""
    names = [s.name for s in feed.stops.values() if s.name]
    odd = [n for n in names if any(ord(c) > 0x24F for c in n)]
    return len(odd) / len(names) if names else 0.0


def live_routes(feed_id: str, feed: Feed) -> int:
    """Routes with timetables in the horizon from today."""
    tables = site_timetables(feed, site_for(feed_id), date.today())
    return sum(1 for rt in tables if not rt.state)


def attributes(feed_id: str, body: bytes) -> Attrs:
    feed = read_feed(body)
    facts = feed_facts(body, feed, False)
    types = [r.route_type for r in feed.routes.values()]
    shaped = sum(1 for t in feed.trips.values() if t.shape_id in feed.shapes)
    entry = catalog().get(feed_id)
    return {
        "bytes": len(body),
        "country": entry.country_code if entry else None,
        "routes": facts["counts"]["routes"],
        "live_routes": live_routes(feed_id, feed),
        "stops": facts["counts"]["stops"],
        "trips": facts["counts"]["trips"],
        "route_types": facts["routeTypes"],
        "bus_share": round(types.count(3) / len(types), 2) if types else 0,
        "shape_share": round(shaped / len(feed.trips), 2) if feed.trips else 0,
        "loop_share": round(loop_share(feed), 2),
        "non_latin": round(non_latin(feed), 2),
        "span_km": round(span_km(feed)),
    }


@dataclass(frozen=True)
class Bucket:
    name: str
    test: Callable[[Attrs], bool]
    # Candidate feed ids in order of preference; empty to scan the cache.
    candidates: tuple[str, ...] = ()
    # Ranks passing cached feeds in a scan bucket, highest wins.
    score: Callable[[Attrs], float] = lambda a: -a["bytes"]


def types(a: Attrs) -> set[int]:
    return set(a["route_types"])


BUCKETS = [
    Bucket(
        "big-multimodal-city",
        lambda a: len(types(a)) >= 3 and a["routes"] >= 50,
        ("f-1f748c5476",),
    ),
    Bucket(
        "dense-bus-city",
        lambda a: a["bus_share"] >= 0.9 and a["routes"] >= 100,
        ("f-8cba14e203",),
    ),
    Bucket(
        "mid-bus-city",
        lambda a: types(a) == {3} and 10 <= a["routes"] < 100,
        ("f-da2e3cdeed",),
    ),
    Bucket(
        "small-rural",
        lambda a: a["routes"] <= 10 and a["span_km"] >= 20,
        ("f-f253731f03",),
    ),
    Bucket(
        "long-distance-rail",
        lambda a: 2 in types(a) and a["span_km"] >= 1000,
        ("f-2f033a022e",),
    ),
    Bucket(
        "intercity-coach",
        lambda a: types(a) == {3} and a["span_km"] >= 500,
        ("f-7c076f25b8", "f-e595c41d15", "f-fb9fb99553", "f-fa17731bf9"),
    ),
    Bucket("ferry-only", lambda a: types(a) == {4}, ("f-eaa9f8e31c",)),
    Bucket(
        "bus-ferry-non-us",
        lambda a: {3, 4} <= types(a) and a["country"] != "US",
        ("f-c485850b86",),
    ),
    Bucket(
        "regional-rail",
        lambda a: types(a) == {2} and a["span_km"] < 1000,
        (
            "f-60afa526ee",  # Metro-North
            "f-d8ae1465e7",  # LIRR
            "f-eedb5957fc",  # MARC
            "f-bff969f97e",  # Caltrain
            "f-fc7082444c",  # Metra
        ),
    ),
    Bucket(
        "jp-rail",
        lambda a: (
            a["country"] == "JP" and bool(types(a) & RAIL) and a["non_latin"] >= 0.5
        ),
        ("f-444c211ef4", "f-f940610e1f"),
    ),
    Bucket(
        "no-shapes",
        lambda a: a["shape_share"] == 0 and a["routes"] >= 3,
        score=lambda a: a["routes"],
    ),
    Bucket(
        "loops",
        lambda a: a["routes"] >= 5 and a["shape_share"] > 0.5,
        score=lambda a: a["loop_share"],
    ),
]


def cached_feeds() -> dict[str, Path]:
    """{feed id: zip path} for the zips in the CLI's feed cache."""
    slugs = json.loads(SLUG_MAP.read_text())
    zips = {}
    for feed_id, slug in slugs.items():
        path = CATALOG.parent / f"{slug}.zip"
        if path.exists() and path.stat().st_size <= MAX_BYTES:
            zips[feed_id] = path
    return zips


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    chosen: list[dict] = []
    taken: set[str] = set()
    scanned: dict[str, Attrs] = {}
    for bucket in BUCKETS:
        pick: tuple[str, Attrs] | None = None
        if bucket.candidates:
            for feed_id in bucket.candidates:
                entry = catalog().get(feed_id)
                if entry and (entry.static_bytes or 0) > MAX_BYTES:
                    log.info("%s: %s over max bytes", bucket.name, feed_id)
                    continue
                try:
                    attrs = attributes(feed_id, feed_zip(feed_id))
                except Exception as error:
                    log.info("%s: %s failed: %s", bucket.name, feed_id, error)
                    continue
                if attrs["live_routes"] and bucket.test(attrs):
                    pick = (feed_id, attrs)
                    break
                log.info("%s: %s fails test %s", bucket.name, feed_id, attrs)
        else:
            if not scanned:
                cached = cached_feeds()
                for feed_id, path in cached.items():
                    try:
                        scanned[feed_id] = attributes(feed_id, path.read_bytes())
                    except Exception as error:
                        log.info("scan: %s failed: %s", feed_id, error)
            passing = [
                (feed_id, a)
                for feed_id, a in scanned.items()
                if feed_id not in taken and a["live_routes"] and bucket.test(a)
            ]
            if passing:
                pick = max(passing, key=lambda p: bucket.score(p[1]))
                CACHE.mkdir(parents=True, exist_ok=True)
                shutil.copy(cached[pick[0]], CACHE / f"{pick[0]}.zip")
            else:
                # No new feed fits: a feed already picked covers the bucket too.
                covering = [e for e in chosen if bucket.test(e)]
                if covering:
                    entry = max(covering, key=bucket.score)
                    entry.setdefault("also", []).append(bucket.name)
                    log.info("%s: covered by %s", bucket.name, entry["feed"])
                    continue
        if pick is None:
            log.info("%s: no feed", bucket.name)
            continue
        feed_id, attrs = pick
        taken.add(feed_id)
        name = catalog()[feed_id].name if feed_id in catalog() else feed_id
        chosen.append({"bucket": bucket.name, "feed": feed_id, "name": name, **attrs})
        log.info("%s: %s %s", bucket.name, feed_id, name)
    FEED_SET.write_text(json.dumps(chosen, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
