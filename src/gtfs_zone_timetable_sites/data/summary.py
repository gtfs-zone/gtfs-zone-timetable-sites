"""summary.json, map.json and catalog.json of a site's data. No I/O."""

from collections import Counter
from typing import Any, NamedTuple

from gtfs_zone_feed_fetch.places import Located, feed_place

from gtfs_zone_timetable_sites.config import CatalogFeed, OverlapLink, RouteFilter, Site
from gtfs_zone_timetable_sites.data.fares import route_network
from gtfs_zone_timetable_sites.data.lines import (
    SYSTEM_SHARE,
    SYSTEM_TOLERANCE,
    Point,
    lines_of,
    polyline,
    tolerance,
)
from gtfs_zone_timetable_sites.data.routes import RouteGroup, tidy
from gtfs_zone_timetable_sites.data.schema import (
    data_file,
    date_range,
    iso,
    translations,
)
from gtfs_zone_timetable_sites.gtfs.reader import Feed
from gtfs_zone_timetable_sites.gtfs.service import (
    Services,
    first_service_date,
    last_service_date,
)
from gtfs_zone_timetable_sites.languages import feed_languages

# Fields of feeds.json `content` that move on every run without a change of
# state.
DAILY = frozenset({"checked"})


class GroupFacts(NamedTuple):
    """What the summary and map need of a route group's file."""

    group: RouteGroup
    trips: int
    # Stops and flex places its trips serve, in first-served order.
    places: list[str]
    services: list[str]
    shapes: list[str]


def group_paths(feed: Feed, facts: GroupFacts) -> tuple[list[tuple[Point, ...]], bool]:
    """The group's distinct shapes as (lat, lon), or the stop sequences of its
    trips without one, and whether any came from shapes.txt and goes beyond
    its stops."""
    paths = [feed.shapes[shape_id] for shape_id in facts.shapes]
    sequences: dict[tuple[str, ...], None] = {}
    for trip_id in facts.group.trip_ids:
        if feed.trips[trip_id].shape_id not in feed.shapes:
            times = feed.stop_times.get(trip_id, ())
            sequences[tuple(st.stop_id for st in times)] = None
    for sequence in sequences:
        path = tuple(
            (stop.lat, stop.lon)
            for stop_id in sequence
            if (stop := feed.stops.get(stop_id))
            and stop.lat is not None
            and stop.lon is not None
        )
        if path:
            paths.append(path)
    shaped = any(shape_id not in feed.stop_shapes for shape_id in facts.shapes)
    return [p for p in paths if p], shaped


def lines_kind(feed: Feed, facts: list[GroupFacts]) -> str:
    """ "shapes" with a line from shapes.txt, "stops" with only stop-to-stop
    lines, "" with none."""
    kinds = [group_paths(feed, f) for f in facts]
    if any(shaped for _, shaped in kinds):
        return "shapes"
    if any(len(set(path)) > 1 for paths, _ in kinds for path in paths):
        return "stops"
    return ""


def place_doc(stations: list[Located]) -> dict | None:
    place = feed_place(stations)
    if place is None:
        return None
    regional = bool(place.region)
    return {
        "locality": None,
        "region": place.region or None,
        "country": place.country or None,
        "countryCode": place.country_code or None,
        # Only for a feed within one region.
        "lat": round(place.lat, 5) if regional else None,
        "lon": round(place.lon, 5) if regional else None,
    }


def feed_summary(
    feed: Feed,
    slug: str,
    sha256: str,
    facts: list[GroupFacts],
    stations: list[Located],
) -> bytes:
    """`stations` are the feed's located stations (`places.locate`)."""
    services = Services(feed)
    languages = feed_languages(feed)
    runs = Counter(feed.routes[f.group.route_ids[0]].agency_id for f in facts)
    agencies = sorted(feed.agencies.values(), key=lambda a: -runs[a.agency_id])
    info = feed.feed_info
    routes = []
    for f in facts:
        route = feed.routes[f.group.route_ids[0]]
        doc = {
            "key": f.group.key,
            "ids": f.group.route_ids,
            "agency": route.agency_id,
            "shortName": route.short_name,
            "longName": route.long_name,
            "desc": route.desc,
            "type": route.route_type,
            "color": route.color,
            "textColor": route.text_color,
            "sortOrder": route.sort_order,
            "url": route.url,
            "trips": f.trips,
            "stops": len(f.places),
            "service": date_range(
                services.first(f.services), services.last(f.services)
            ),
        }
        if network := route_network(feed, route.route_id):
            doc["network"] = network
        if f.group.label:
            doc["label"] = f.group.label
        routes.append(doc)
    fields: dict[str, Any] = {
        "slug": slug,
        "sha256": sha256,
        "languages": {
            "default": languages.default,
            "offered": list(languages.offered),
            "readings": list(languages.readings),
            "unknown": list(languages.unknown),
        },
        "feedInfo": {
            "publisher": info.publisher_name,
            "publisherUrl": info.publisher_url,
            "version": info.version,
            "start": iso(info.start),
            "end": iso(info.end),
            "lang": info.lang,
        }
        if info
        else None,
        "service": date_range(first_service_date(feed), last_service_date(feed)),
        "agencies": [
            {
                "id": a.agency_id,
                "name": a.name,
                "url": a.url,
                "phone": a.phone,
                "timezone": a.timezone,
                "lang": a.lang,
                "routes": runs[a.agency_id],
            }
            for a in agencies
        ],
        "counts": {
            "routes": len(feed.routes),
            "trips": feed.trip_count,
            "stops": len(feed.stops),
        },
        "place": place_doc(stations),
        "fares": {
            "v1": bool(feed.fares.attributes),
            "v2": bool(feed.fares.leg_rules),
            **({"error": feed.fares.error} if feed.fares.error else {}),
        },
        "lines": lines_kind(feed, facts),
        "routes": routes,
    }
    if feed.flex.errors:
        fields["flexErrors"] = list(feed.flex.errors)
    route_ids = [r for f in facts for r in f.group.route_ids]
    rows = translations(
        feed,
        {
            "agency": (
                feed.agencies,
                {v for a in feed.agencies.values() for v in (a.name, a.url, a.phone)},
            ),
            "routes": (
                route_ids,
                {
                    v
                    for r in route_ids
                    for v in (
                        feed.routes[r].short_name,
                        feed.routes[r].long_name,
                        feed.routes[r].desc,
                        feed.routes[r].url,
                    )
                },
            ),
            "feed_info": (
                (),
                {info.publisher_name, info.publisher_url, info.version} if info else (),
            ),
        },
    )
    if rows:
        fields["translations"] = rows
    return data_file("summary", **fields)


def map_data(feed: Feed, facts: list[GroupFacts]) -> bytes:
    """The system map: each group's lines at the system tolerance, a line
    several groups share stored once, and the stations two or more groups
    serve, with their names."""
    paths = [group_paths(feed, f)[0] for f in facts]
    tol = tolerance([p for each in paths for p in each], SYSTEM_TOLERANCE, SYSTEM_SHARE)
    lines: dict[tuple[Point, ...], list[int]] = {}
    served: dict[str, list[int]] = {}
    for i, f in enumerate(facts):
        for line in lines_of(paths[i], tol):
            key = line if line in lines or line[::-1] not in lines else line[::-1]
            owners = lines.setdefault(key, [])
            if i not in owners:
                owners.append(i)
        for place_id in f.places:
            if place_id in feed.stops:
                owners = served.setdefault(feed.station(place_id), [])
                if i not in owners:
                    owners.append(i)
    stops = [
        [round(stop.lat, 5), round(stop.lon, 5), owners, stop_id]
        for stop_id, owners in served.items()
        if len(owners) > 1
        and (stop := feed.stops.get(stop_id))
        and stop.lat is not None
        and stop.lon is not None
    ]
    names = {stop_id: tidy(feed.stops[stop_id].name) for *_, stop_id in stops}
    fields: dict[str, Any] = {
        "routes": [f.group.key for f in facts],
        # lines_of gives (lon, lat).
        "lines": [
            {"r": owners, "c": polyline([(lat, lon) for lon, lat in line])}
            for line, owners in lines.items()
        ],
        "stops": stops,
        "names": names,
    }
    rows = translations(
        feed,
        {"stops": (names, {feed.stops[s].name for s in names})},
    )
    if rows:
        fields["translations"] = rows
    return data_file("map", **fields)


def without_daily(content: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in content.items() if key not in DAILY}


def catalog_feed(feed: CatalogFeed) -> dict[str, Any]:
    """The feeds.json entry as CatalogFeed in site-data.ts, without DAILY
    fields."""
    doc: dict[str, Any] = {
        "feedId": feed.feed_id,
        "name": feed.name,
        "urls": {role: list(urls) for role, urls in feed.urls.items()},
        "roleState": dict(feed.role_state),
        "state": feed.state,
        "rows": [
            {
                "rowId": row.row_id,
                "kind": row.kind,
                "feedId": row.feed_id,
                "name": row.name,
                "operatorName": row.operator_name,
                "catalog": row.catalog,
                "licenseUrl": row.license_url,
                "urls": dict(row.urls),
                "auth": row.auth,
                "check": {
                    "state": row.check.state,
                    "code": row.check.code,
                    "error": row.check.error,
                    "finalUrl": row.check.final_url,
                    "since": row.check.since,
                    "neverUp": row.check.never_up,
                }
                if row.check
                else None,
            }
            for row in feed.rows
        ],
    }
    optional = {
        "subtitle": feed.subtitle,
        "since": feed.since,
        "neverUp": feed.never_up,
        "country": feed.country,
        "countryCode": feed.country_code,
        "subdivision": feed.subdivision,
        "municipality": feed.municipality,
        "staticBytes": feed.static_bytes,
        "lastModified": feed.last_modified,
        "licenses": list(feed.licenses),
        "catalogLinks": list(feed.catalog_links),
        "auth": list(feed.auth),
        "content": without_daily(feed.content),
        "agencies": list(feed.agencies),
        "agencyCount": feed.agency_count,
    }
    return doc | {k: v for k, v in optional.items() if v not in (None, False, [], {})}


def overlap_link(link: OverlapLink) -> dict[str, Any]:
    return {
        "kind": link.kind,
        "agencies": [
            {
                "name": agency.name,
                "score": agency.score,
                "counts": agency.counts.model_dump(by_alias=True)
                if agency.counts
                else None,
            }
            for agency in link.agencies
        ],
        "name": link.name,
        "place": link.place,
        "slug": link.slug,
        "agencyCount": link.agency_count,
        "content": without_daily(link.content),
    }


def catalog_view(site: Site, no_site: dict[str, str] | None = None) -> dict[str, Any]:
    """catalog.json's fields: the site's options, its catalog entry and its
    overlaps; `no_site` says why a stub has no timetables."""
    try:
        download_url = site.download_url()
    except LookupError:
        download_url = ""
    view = {
        "site": {
            "slug": site.slug,
            "title": site.title,
            "locality": site.locality,
            "locale": site.locale,
            "timeFormat": site.time_format,
            "horizonDays": site.horizon_days,
            "index": site.index,
            "map": site.map,
            "filtered": site.routes != RouteFilter(),
            "downloadUrl": download_url,
            "licenses": list(site.licenses()),
            "vehiclesUrl": site.vehicles_url(),
            "tripUpdatesUrl": site.trip_updates_url(),
        },
        "feed": catalog_feed(site.catalog) if site.catalog else None,
        "overlaps": [overlap_link(link) for link in site.overlaps],
    }
    if no_site is not None:
        view["site"]["noSite"] = no_site
    return view
