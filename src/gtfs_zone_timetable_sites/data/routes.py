"""A feed's routes grouped as the pages show them: merged routes, their order,
labels and slugs. No I/O."""

import re
from collections.abc import Iterable
from dataclasses import replace
from typing import NamedTuple

from gtfs_zone_timetable_sites.gtfs.reader import Agency, Feed, Route


def tidy(text: str) -> str:
    """Collapse runs of whitespace and trim."""
    return " ".join(text.split())


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def route_labels(feed: Feed, routes: list[Route]) -> dict[str, str]:
    """route_id -> its agency's name, for routes whose name another agency's
    route shares; e.g. two agencies' 'Commuter Rail'."""
    agencies: dict[str, set[str]] = {}
    for route in routes:
        agencies.setdefault(tidy(route.name), set()).add(route.agency_id)
    return {
        route.route_id: tidy(agency.name)
        for route in routes
        if len(agencies[tidy(route.name)]) > 1
        and (agency := feed.agencies.get(route.agency_id))
    }


def route_slugs(
    routes: list[Route], labels: dict[str, str], reserved: Iterable[str] = ()
) -> dict[str, str]:
    """route_id -> a unique URL slug from the route's name and label, never
    one of `reserved` (the site's other directories)."""
    slugs: dict[str, str] = {}
    taken: set[str] = set(reserved)
    for route in routes:
        text = f"{route.name} {labels.get(route.route_id, '')}"
        base = slugify(text) or slugify(route.route_id) or "route"
        slug = base
        n = 2
        while slug in taken:
            slug = f"{base}-{n}"
            n += 1
        taken.add(slug)
        slugs[route.route_id] = slug
    return slugs


def route_order(route: Route) -> tuple[int, int, str, str]:
    """route_sort_order, then numeric short names in number order, then name."""
    number = route.short_name.isdigit()
    return (
        route.sort_order if route.sort_order is not None else 1 << 30,
        int(route.short_name) if number else 1 << 30,
        route.name,
        route.route_id,
    )


def merge_map(routes: dict[str, Route]) -> dict[str, str]:
    """route_id -> the route it merges into: the first by `route_order` of
    the routes sharing its agency, type, names and colors."""
    keep: dict[tuple, str] = {}
    into: dict[str, str] = {}
    for route in sorted(routes.values(), key=route_order):
        key = (
            route.agency_id,
            route.route_type,
            route.short_name,
            route.long_name,
            route.color,
            route.text_color,
        )
        into[route.route_id] = keep.setdefault(key, route.route_id)
    return into


def merged_services(feed: Feed, into: dict[str, str]) -> dict[str, frozenset[str]]:
    """Each merged route's service_ids, from every route merged into it."""
    services: dict[str, set[str]] = {}
    for route_id, target in into.items():
        services.setdefault(target, set()).update(feed.route_services.get(route_id, ()))
    return {route_id: frozenset(ids) for route_id, ids in services.items()}


def merge_routes(feed: Feed) -> Feed:
    """The feed with routes merged by `merge_map`, their trips and services
    moved onto the route kept; e.g. a feed with a route per train per date."""
    into = merge_map(feed.routes)
    if all(into[rid] == rid for rid in into):
        return feed
    return replace(
        feed,
        routes={rid: r for rid, r in feed.routes.items() if into[rid] == rid},
        trips={
            tid: trip
            if into[trip.route_id] == trip.route_id
            else replace(trip, route_id=into[trip.route_id])
            for tid, trip in feed.trips.items()
        },
        route_services=merged_services(feed, into),
    )


def agencies_by_routes(feed: Feed) -> list[Agency]:
    """The feed's agencies, those running the most routes first."""
    counts: dict[str, int] = {}
    for route in feed.routes.values():
        counts[route.agency_id] = counts.get(route.agency_id, 0) + 1
    return sorted(feed.agencies.values(), key=lambda a: -counts.get(a.agency_id, 0))


class EmptyFeed(ValueError):
    """A zip with no route that has scheduled trips."""


class RouteGroup(NamedTuple):
    """The routes.txt rows `merge_map` merges, the first giving the fields."""

    key: str
    route_ids: list[str]
    # Every trip of the group, in trips.txt order.
    trip_ids: list[str]
    # Agency name added to the name when another agency's route shares it.
    label: str


def route_groups(feed: Feed, reserved: Iterable[str] = ()) -> list[RouteGroup]:
    """The groups with trips in route order, keyed by `route_slugs` of their
    first routes."""
    into = merge_map(feed.routes)
    members: dict[str, list[str]] = {}
    for route in sorted(feed.routes.values(), key=route_order):
        members.setdefault(into[route.route_id], []).append(route.route_id)
    trips: dict[str, list[str]] = {}
    for trip in feed.trips.values():
        trips.setdefault(into.get(trip.route_id, trip.route_id), []).append(
            trip.trip_id
        )
    heads = [feed.routes[head] for head in members if head in trips]
    labels = route_labels(feed, heads)
    slugs = route_slugs(heads, labels, reserved)
    return [
        RouteGroup(
            key=slugs[head.route_id],
            route_ids=members[head.route_id],
            trip_ids=trips[head.route_id],
            label=labels.get(head.route_id, ""),
        )
        for head in heads
    ]
