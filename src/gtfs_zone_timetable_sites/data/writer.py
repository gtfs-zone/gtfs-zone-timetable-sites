"""A GTFS zip and its site to the site data files under
`_data/v<DATA_SCHEMA>/<slug>/`: index.json, summary.json, catalog.json,
map.json, fares.json and a routes/<key>.json per route group. Whole service, no
window: nothing depends on the build date, and the same input gives the same
bytes. `site_output` adds the site's globe lines and content report facts. No
I/O beyond reading the zip and `localities`."""

import gzip
import hashlib
from datetime import date
from typing import NamedTuple

from gtfs_zone_feed_fetch.facts import zip_digest
from gtfs_zone_feed_fetch.localities import Localities
from gtfs_zone_feed_fetch.places import Located

from gtfs_zone_timetable_sites.colors import route_color
from gtfs_zone_timetable_sites.config import RouteFilter, Site
from gtfs_zone_timetable_sites.data.fares import feed_fares, group_fares, uses_zones
from gtfs_zone_timetable_sites.data.lines import feed_lines, polyline, shape_points
from gtfs_zone_timetable_sites.data.routes import (
    EmptyFeed,
    RouteGroup,
    route_groups,
    route_order,
)
from gtfs_zone_timetable_sites.data.schema import data_file, translations
from gtfs_zone_timetable_sites.data.summary import (
    GroupFacts,
    catalog_view,
    feed_summary,
    map_data,
)
from gtfs_zone_timetable_sites.facts import feed_facts
from gtfs_zone_timetable_sites.gtfs.reader import (
    BookingRule,
    Feed,
    ZipSource,
    open_zip,
    read_feed,
)
from gtfs_zone_timetable_sites.gtfs.service import Services, service_rule
from gtfs_zone_timetable_sites.languages import feed_languages
from gtfs_zone_timetable_sites.places import locate

INDEX = "index.json"
SUMMARY = "summary.json"
CATALOG = "catalog.json"
MAP = "map.json"
FARES = "fares.json"
ROUTES_DIR = "routes/"

# Columns kept even when every value is empty.
STOP_COLUMNS = ("id", "name", "code", "lat", "lon", "parent", "platform", "zone")
STOP_COLUMNS += ("wheelchair", "tz")
TRIP_COLUMNS = ("id", "route", "pattern", "profile", "start", "service")
TRIP_COLUMNS += ("direction", "headsign", "shortName", "shape", "block")
TRIP_COLUMNS += ("wheelchair", "bikes")
REQUIRED = {"id", "pattern", "profile", "start", "service", "direction"}


def whole_feed(source: ZipSource, site: Site) -> Feed:
    """Every trip of the routes the site's filter accepts, shapes thinned."""
    return read_feed(
        source,
        keep_route=lambda r: site.routes.accepts(r.route_id, r.route_type),
        thin_shapes=shape_points,
    )


# Values that leave a column out when all of its values are one of them.
EMPTY = (None, "", 0, -1)
# Index columns, where 0 is a row.
INDEXES = {"parent", "route"}


def columns(rows: list[dict], keys: tuple[str, ...]) -> dict:
    """Rows as columns; a column whose values are all empty is left out,
    unless REQUIRED. An index column is empty only with every value None."""
    out = {}
    for key in keys:
        column = [row.get(key) for row in rows]
        empty = (None,) if key in INDEXES else EMPTY
        if key in REQUIRED or any(v not in empty for v in column):
            out[key] = column
    return out


class RouteFile:
    """One route group's file, built trip by trip."""

    def __init__(self, feed: Feed, group: RouteGroup) -> None:
        self.feed = feed
        self.group = group
        self.stop_index: dict[str, int] = {}
        self.stops: list[dict] = []
        self.patterns: dict[tuple, int] = {}
        self.pattern_docs: list[dict] = []
        self.profiles: list[dict[tuple, int]] = []
        self.services: dict[str, int] = {}
        self.shapes: dict[str, int] = {}
        self.trips: list[dict] = []
        self.frequencies: dict[str, list] = {}
        self.flex_places: set[str] = set()
        self.booking_rules: set[str] = set()
        # Distinct places the trips serve, without the parents added for them.
        self.served: dict[str, None] = {}
        for trip_id in group.trip_ids:
            self.add_trip(trip_id)

    def add_stop(self, place_id: str) -> int:
        if place_id in self.stop_index:
            return self.stop_index[place_id]
        stop = self.feed.stops.get(place_id)
        parent = None
        if stop is not None and stop.parent_station in self.feed.stops:
            parent = self.add_stop(stop.parent_station)
        self.stop_index[place_id] = len(self.stops)
        if stop is None:
            self.stops.append({"id": place_id})
        else:
            self.stops.append(
                {
                    "id": place_id,
                    "name": stop.name,
                    "code": stop.code,
                    "lat": round(stop.lat, 5) if stop.lat is not None else None,
                    "lon": round(stop.lon, 5) if stop.lon is not None else None,
                    "parent": parent,
                    "platform": stop.platform,
                    "zone": stop.zone_id,
                    "wheelchair": stop.wheelchair_boarding,
                    "tz": stop.timezone,
                }
            )
        return self.stop_index[place_id]

    def add_trip(self, trip_id: str) -> None:
        feed = self.feed
        trip = feed.trips[trip_id]
        times = feed.stop_times.get(trip_id, ())
        key = tuple(
            (
                st.place_id,
                st.pickup_type,
                st.drop_off_type,
                st.timepoint,
                (
                    st.flex.start_window,
                    st.flex.end_window,
                    st.flex.pickup_booking_rule_id,
                    st.flex.drop_off_booking_rule_id,
                )
                if st.flex
                and (
                    st.flex.start_window is not None
                    or st.flex.end_window is not None
                    or st.flex.pickup_booking_rule_id
                    or st.flex.drop_off_booking_rule_id
                )
                else None,
            )
            for st in times
        )
        if key not in self.patterns:
            self.patterns[key] = len(self.pattern_docs)
            self.pattern_docs.append(self.pattern(key))
            self.profiles.append({})
        pattern = self.patterns[key]
        self.served.update(dict.fromkeys(k[0] for k in key))
        start = next((st.time for st in times if st.time is not None), None)
        dep: list[int | None] = []
        arr: list[tuple[int, int]] = []
        previous = start
        for i, st in enumerate(times):
            time = st.time
            if time is None or previous is None:
                dep.append(None)
                continue
            dep.append(time - previous)
            previous = time
            if (
                st.arrival is not None
                and st.departure is not None
                and st.arrival < st.departure
            ):
                arr.append((i, st.departure - st.arrival))
        profiles = self.profiles[pattern]
        profile = profiles.setdefault((tuple(dep), tuple(arr)), len(profiles))
        service = self.services.setdefault(trip.service_id, len(self.services))
        shape = -1
        if trip.shape_id in feed.shapes:
            shape = self.shapes.setdefault(trip.shape_id, len(self.shapes))
        index = len(self.trips)
        self.trips.append(
            {
                "id": trip_id,
                "route": self.group.route_ids.index(trip.route_id),
                "pattern": pattern,
                "profile": profile,
                "start": start,
                "service": service,
                "direction": trip.direction_id,
                "headsign": trip.headsign,
                "shortName": trip.short_name,
                "shape": shape,
                "block": trip.block_id,
                "wheelchair": trip.wheelchair_accessible,
                "bikes": trip.bikes_allowed,
            }
        )
        if rows := feed.frequencies.get(trip_id):
            self.frequencies[str(index)] = [
                [f.start, f.end, f.headway_secs, int(f.exact_times)] for f in rows
            ]

    def pattern(self, key: tuple) -> dict:
        doc: dict = {"stops": [self.add_stop(k[0]) for k in key]}
        if any(k[1] for k in key):
            doc["pickup"] = [k[1] for k in key]
        if any(k[2] for k in key):
            doc["dropOff"] = [k[2] for k in key]
        if any(k[3] is not None for k in key):
            doc["timepoint"] = [k[3] for k in key]
        if any(k[4] for k in key):
            doc["flex"] = [list(k[4]) if k[4] else None for k in key]
            for k in key:
                if k[4]:
                    self.booking_rules.update(k[4][2:])
        for place_id, *_ in key:
            if self.feed.flex_place(place_id):
                self.flex_places.add(place_id)
        return doc

    def flex(self) -> dict:
        flex = self.feed.flex
        out: dict = {}
        locations = sorted(p for p in self.flex_places if p in flex.locations)
        if locations:
            out["locations"] = {
                p: {
                    "name": flex.locations[p].name,
                    "polygons": [
                        [
                            polyline([(lat, lon) for lon, lat in ring])
                            for ring in polygon
                        ]
                        for polygon in flex.locations[p].polygons
                    ],
                }
                for p in locations
            }
        groups = sorted(p for p in self.flex_places if p in flex.groups)
        if groups:
            out["groups"] = {
                p: {"name": flex.groups[p].name, "stops": list(flex.groups[p].stop_ids)}
                for p in groups
            }
            for p in groups:
                for stop_id in flex.groups[p].stop_ids:
                    self.add_stop(stop_id)
        rules = sorted(r for r in self.booking_rules if r in flex.booking_rules)
        if rules:
            out["bookingRules"] = {
                r: booking_rule(flex.booking_rules[r]) for r in rules
            }
        return out

    def body(self) -> bytes:
        feed = self.feed
        # Before the stop table: a location group's stops join it.
        flex = self.flex()
        fares = group_fares(
            feed, self.group.route_ids, self.zones(), list(self.stop_index)
        )
        stops = self.stops
        if not uses_zones(fares.get("v1")):
            stops = [{**stop, "zone": None} for stop in stops]
        trips = columns(self.trips, TRIP_COLUMNS)
        if len(self.group.route_ids) == 1:
            trips.pop("route", None)
        for pattern, profiles in zip(self.pattern_docs, self.profiles, strict=True):
            pattern["profiles"] = [
                {"dep": list(dep), **({"arr": [list(a) for a in arr]} if arr else {})}
                for dep, arr in profiles
            ]
        doc: dict = {
            "key": self.group.key,
            "routes": [
                {
                    "id": route_id,
                    "agency": feed.routes[route_id].agency_id,
                    "shortName": feed.routes[route_id].short_name,
                    "longName": feed.routes[route_id].long_name,
                    "type": feed.routes[route_id].route_type,
                }
                for route_id in self.group.route_ids
            ],
            "services": [service_rule(feed, sid) for sid in self.services],
            "stops": columns(stops, STOP_COLUMNS),
            "patterns": self.pattern_docs,
            "trips": trips,
        }
        if self.frequencies:
            doc["frequencies"] = self.frequencies
        if self.shapes:
            doc["shapes"] = [polyline(feed.shapes[s]) for s in self.shapes]
        if fares:
            doc["fares"] = fares
        if flex:
            doc["flex"] = flex
        rows = translations(
            feed,
            {
                "stops": (self.stop_index, {s.get("name", "") for s in self.stops}),
                "routes": (
                    self.group.route_ids,
                    {
                        value
                        for r in self.group.route_ids
                        for value in (
                            feed.routes[r].short_name,
                            feed.routes[r].long_name,
                            feed.routes[r].desc,
                        )
                    },
                ),
                "trips": (
                    self.group.trip_ids,
                    {t[k] for t in self.trips for k in ("headsign", "shortName")},
                ),
            },
        )
        if rows:
            doc["translations"] = rows
        return data_file("route", **doc)

    def zones(self) -> set[str]:
        return {
            stop.zone_id
            for place_id in self.stop_index
            if (stop := self.feed.stops.get(place_id)) and stop.zone_id
        }


def booking_rule(rule: BookingRule) -> dict:
    return {
        "type": rule.booking_type,
        "priorNoticeMin": rule.prior_notice_duration_min,
        "priorNoticeMax": rule.prior_notice_duration_max,
        "priorNoticeLastDay": rule.prior_notice_last_day,
        "priorNoticeLastTime": rule.prior_notice_last_time,
        "priorNoticeStartDay": rule.prior_notice_start_day,
        "priorNoticeStartTime": rule.prior_notice_start_time,
        "priorNoticeService": rule.prior_notice_service_id,
        "message": rule.message,
        "pickupMessage": rule.pickup_message,
        "dropOffMessage": rule.drop_off_message,
        "phone": rule.phone_number,
        "infoUrl": rule.info_url,
        "bookingUrl": rule.booking_url,
    }


def feed_data(
    feed: Feed, slug: str, sha256: str, stations: list[Located] | None = None
) -> dict[str, bytes]:
    """Every file but catalog.json and index.json, by path under
    `_data/v<DATA_SCHEMA>/<slug>/`, from the feed with the site's route filter
    applied. `stations` are the feed's located stations, else located here
    without localities."""
    languages = feed_languages(feed)
    reserved = {"fares", *(code.lower() for code in languages.offered)}
    groups = route_groups(feed, reserved)
    if not groups:
        raise EmptyFeed("no route has trips")
    files: dict[str, bytes] = {}
    facts: list[GroupFacts] = []
    for group in groups:
        route = RouteFile(feed, group)
        files[f"{ROUTES_DIR}{group.key}.json"] = route.body()
        facts.append(
            GroupFacts(
                group=group,
                trips=len(group.trip_ids),
                places=list(route.served),
                services=list(route.services),
                shapes=list(route.shapes),
            )
        )
    files[SUMMARY] = feed_summary(
        feed, slug, sha256, facts, locate(feed) if stations is None else stations
    )
    files[MAP] = map_data(feed, facts)
    if (fares := feed_fares(feed)) is not None:
        files[FARES] = data_file("fares", **fares)
    return files


def sha256_of(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def index_file(slug: str, sha256: str | None, hashes: dict[str, str]) -> bytes:
    """index.json over the sha256 of every other file; its `hash`, the site's
    data hash, is the sha256 of the sorted "path sha256\\n" lines. `sha256`
    is the zip's, None for a stub."""
    files = {path: digest for path, digest in sorted(hashes.items()) if path != INDEX}
    lines = "".join(f"{path} {digest}\n" for path, digest in files.items())
    return data_file(
        "index",
        slug=slug,
        sha256=sha256,
        files=files,
        hash=sha256_of(lines.encode()),
    )


def catalog_file(site: Site, no_site: dict[str, str] | None = None) -> bytes:
    return data_file("catalog", **catalog_view(site, no_site))


# A feed down this long keeps its page but out of the index.
NOINDEX_DOWN_DAYS = 90


def feed_indexable(site: Site, today: date) -> bool:
    """Indexed, named, and not long down: thin or dead pages stay out."""
    feed = site.catalog
    if not site.index or feed is None or not feed.name.strip():
        return False
    since = feed.since and date.fromisoformat(feed.since[:10])
    return not (
        feed.state == "down" and since and (today - since).days > NOINDEX_DOWN_DAYS
    )


FILTERED = "filtered"
FAILED = "failed"


def stub_files(site: Site, no_site: dict[str, str], today: date) -> dict[str, bytes]:
    """The site data of a catalog feed with no timetables: catalog.json with
    `noSite` and index.json, no summary.json. `no_site` is {"reason":
    FILTERED} for a feed the catalog filter makes no site of, or {"reason":
    FAILED, "outcome": ...} for a site that has never built. Unlike a built
    site's, its `index` flag depends on `today`: a feed long down leaves the
    index."""
    stub = site.model_copy(update={"index": feed_indexable(site, today)})
    files = {CATALOG: catalog_file(stub, no_site)}
    files[INDEX] = index_file(
        site.slug, None, {path: sha256_of(body) for path, body in files.items()}
    )
    return files


def read_site(source: ZipSource, site: Site) -> tuple[Feed, tuple[int, str]]:
    """The site's whole feed and the zip's size and sha256."""
    with open_zip(source) as archive:
        bad = archive.testzip()
    if bad is not None:
        raise ValueError(f"corrupt member in GTFS zip: {bad}")
    digest = zip_digest(source)
    return whole_feed(source, site), digest


def data_files(
    feed: Feed, site: Site, sha256: str, stations: list[Located]
) -> dict[str, bytes]:
    files = feed_data(feed, site.slug, sha256, stations)
    files[CATALOG] = catalog_file(site)
    files[INDEX] = index_file(
        site.slug, sha256, {path: sha256_of(body) for path, body in files.items()}
    )
    return files


def site_data(
    source: ZipSource, site: Site, localities: Localities | None = None
) -> dict[str, bytes]:
    """Every file of the site's data, by path under
    `_data/v<DATA_SCHEMA>/<slug>/`. `source` is the zip's bytes or a seekable
    binary file."""
    feed, (_, sha256) = read_site(source, site)
    return data_files(feed, site, sha256, locate(feed, localities))


def site_lines(feed: Feed, site: Site, today: date) -> bytes:
    """The site's route lines for the root globe, gzipped `feed_lines` of every
    route with trips in route order, in its badge color, expired when its
    service ended before `today`. Empty without a catalog feed id or a line."""
    if not site.feed:
        return b""
    services = Services(feed)
    with_trips = {trip.route_id for trip in feed.trips.values()}
    routes = []
    for route in sorted(feed.routes.values(), key=route_order):
        if route.route_id not in with_trips:
            continue
        last = services.last(feed.route_services.get(route.route_id, ()))
        color = route_color(route.route_id, route.color)
        routes.append((route.route_id, color, last is not None and last < today))
    lines = feed_lines(feed, routes, site.feed)
    return gzip.compress(lines, mtime=0) if lines else b""


class SiteOutput(NamedTuple):
    files: dict[str, bytes]
    # Gzipped GeoJSONSeq for `_lines/<slug>.geojsonl.gz`, empty with no line.
    lines: bytes
    # What the zip contains, for the content report.
    content: dict


def site_output(
    source: ZipSource, site: Site, today: date, localities: Localities | None = None
) -> SiteOutput:
    """`site_data`, the site's globe lines as of `today` and its content
    report facts, from one read of the zip."""
    feed, digest = read_site(source, site)
    stations = locate(feed, localities)
    content = feed_facts(source, feed, site.routes != RouteFilter(), stations, digest)
    if feed.fares.error:
        content["faresError"] = feed.fares.error
    return SiteOutput(
        data_files(feed, site, digest[1], stations),
        site_lines(feed, site, today),
        content,
    )
