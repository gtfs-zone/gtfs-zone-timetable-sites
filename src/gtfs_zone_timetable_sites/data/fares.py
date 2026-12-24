"""Fares v1 and v2 as site data: a route group's rules, or the whole feed's
for fares.json. No I/O."""

from collections.abc import Collection, Iterable

from gtfs_zone_timetable_sites.gtfs.reader import FareLegRule, Fares, Feed


def v1_fares(
    fares: Fares, route_ids: Collection[str] | None, zones: Collection[str] | None
) -> dict | None:
    """Attributes and rules naming one of `route_ids` or none, with zones
    among `zones`; every rule when both are None. Without fare_rules.txt every
    attribute applies."""
    if not fares.attributes:
        return None
    rules = [
        rule
        for rule in fares.rules
        if (route_ids is None or not rule.route_id or rule.route_id in route_ids)
        and (
            zones is None
            or all(
                not zone or zone in zones
                for zone in (rule.origin_id, rule.destination_id, rule.contains_id)
            )
        )
    ]
    ids = {rule.fare_id for rule in rules}
    attributes = [
        attribute
        for attribute in fares.attributes.values()
        if not fares.rules or attribute.fare_id in ids
    ]
    if not attributes:
        return None
    return {
        "attributes": [
            {
                "id": a.fare_id,
                "agency": a.agency_id,
                "price": str(a.price),
                "currency": a.currency,
                "payment": a.payment_method,
                "transfers": a.transfers,
                "transferDuration": a.transfer_duration,
            }
            for a in attributes
        ],
        "rules": [
            [r.fare_id, r.route_id, r.origin_id, r.destination_id, r.contains_id]
            for r in rules
        ],
    }


def uses_zones(v1: dict | None) -> bool:
    """Whether `v1_fares` rules name a zone."""
    return bool(v1) and any(any(rule[2:]) for rule in v1["rules"])


def route_network(feed: Feed, route_id: str) -> str:
    """route_networks.txt, else routes.network_id."""
    return feed.fares.route_networks.get(route_id, feed.routes[route_id].network_id)


def v2_fares(
    fares: Fares,
    legs: Iterable[FareLegRule],
    stop_ids: Iterable[str] | None,
) -> dict | None:
    """`legs` with their products, media, areas and timeframes, and the areas
    of `stop_ids` among those; every stop's areas, the transfer rules and the
    networks when `stop_ids` is None (fares.json)."""
    legs = list(legs)
    if not legs:
        return None
    whole = stop_ids is None
    # stop_areas.txt by stop: its areas in file order.
    stop_areas: dict[str, list[str]] = {}
    for area, area_stops in fares.stop_areas.items():
        for stop in area_stops:
            stop_areas.setdefault(stop, []).append(area)
    products = {leg.fare_product_id for leg in legs} - {""}
    if whole:
        products |= {rule.fare_product_id for rule in fares.transfer_rules} - {""}
        areas = set(fares.areas)
        stops = set(stop_areas)
    else:
        areas = {a for leg in legs for a in (leg.from_area_id, leg.to_area_id) if a}
        stops = set(stop_ids or ())
    timeframes = {
        group
        for leg in legs
        for group in (leg.from_timeframe_group_id, leg.to_timeframe_group_id)
        if group
    }
    product_rows = {
        product: [
            [row.name, row.fare_media_id, str(row.amount), row.currency]
            for row in fares.products.get(product, ())
        ]
        for product in products
    }
    media = {row[1] for rows in product_rows.values() for row in rows} - {""}
    doc = {
        "legRules": [
            [
                leg.leg_group_id,
                leg.network_id,
                leg.from_area_id,
                leg.to_area_id,
                leg.from_timeframe_group_id,
                leg.to_timeframe_group_id,
                leg.fare_product_id,
                leg.rule_priority,
                int(leg.transfer_only),
            ]
            for leg in legs
        ],
        "products": product_rows,
        "areas": {area: fares.areas.get(area, "") for area in areas},
        "stopAreas": {
            stop: in_areas
            for stop in stops
            if (in_areas := [a for a in stop_areas.get(stop, ()) if a in areas])
        },
        "timeframes": {
            group: [
                [t.start, t.end, t.service_id] for t in fares.timeframes.get(group, ())
            ]
            for group in timeframes
        },
        "media": {
            m: [fares.media[m].name, fares.media[m].media_type]
            for m in (set(fares.media) if whole else media & set(fares.media))
        },
    }
    if whole:
        doc["transferRules"] = [
            [
                r.from_leg_group_id,
                r.to_leg_group_id,
                r.transfer_count,
                r.duration_limit,
                r.duration_limit_type,
                r.fare_transfer_type,
                r.fare_product_id,
            ]
            for r in fares.transfer_rules
        ]
        doc["networks"] = dict(fares.networks)
    return doc


def reachable_legs(
    fares: Fares, legs: Iterable[FareLegRule], stop_ids: Collection[str]
) -> list[FareLegRule]:
    """`legs` without the rules no ride between two of `stop_ids` can match.
    A rule's mere presence matters too: naming an area shadows rules with an
    empty one, a network's rules shadow those of any network, and one priority
    turns priorities on. So of the rules dropped, the first of each kind stays."""
    stops = set(stop_ids)
    here = {area for area, listed in fares.stop_areas.items() if stops & set(listed)}
    here.add("")
    seen: set[tuple] = set()
    out = []
    for leg in legs:
        start, end = leg.from_area_id, leg.to_area_id
        if start not in here or end not in here:
            kind = (
                leg.network_id,
                leg.transfer_only,
                leg.rule_priority is None,
                start if start in here else None,
                end if end in here else None,
            )
            if kind in seen:
                continue
            seen.add(kind)
        out.append(leg)
    return out


def group_fares(
    feed: Feed,
    route_ids: Collection[str],
    zones: Collection[str],
    stop_ids: Collection[str],
) -> dict:
    """A route group's fares: v1 for its routes and its stops' zones, v2 leg
    rules of its networks or of any network that its stops' areas can match."""
    fares = feed.fares
    out = {}
    if v1 := v1_fares(fares, route_ids, zones):
        out["v1"] = v1
    networks = {route_network(feed, route_id) for route_id in route_ids}
    legs = [
        leg
        for leg in fares.leg_rules
        if not leg.network_id or leg.network_id in networks
    ]
    if v2 := v2_fares(fares, reachable_legs(fares, legs, stop_ids), stop_ids):
        out["v2"] = v2
    return out


def feed_fares(feed: Feed) -> dict | None:
    """fares.json's fields: every v1 and v2 rule with each route's agency and
    network (routes without trips too), or the reason the fares could not be
    read; None for a feed without fares."""
    fares = feed.fares
    if fares.error:
        return {"error": fares.error}
    out: dict = {}
    if v1 := v1_fares(fares, None, None):
        out["v1"] = v1
    if v2 := v2_fares(fares, fares.leg_rules, None):
        out["v2"] = v2
    if not out:
        return None
    out["routes"] = {
        route_id: [route.agency_id, route_network(feed, route_id)]
        for route_id, route in feed.routes.items()
    }
    return out
