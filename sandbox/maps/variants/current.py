"""The shipped renderer: system maps per mode as build_site draws them, plus
route maps for the busiest route and the one with the longest shape."""

from gtfs_zone_timetable_sites.build import route_order, site_title
from gtfs_zone_timetable_sites.i18n import t
from gtfs_zone_timetable_sites.maps.svg import route_map, system_maps
from gtfs_zone_timetable_sites.pages import (
    mode_groups,
    mode_label,
    route_labels,
    route_slugs,
    route_view,
)
from sandbox.maps.feeds import Prepared


def picked_routes(prep: Prepared) -> list[int]:
    """Indexes into prep.timetables of the busiest route and the route with
    the most shape points."""
    feed = prep.feed

    def trips(k: int) -> int:
        return sum(len(table.columns) for table in prep.timetables[k].tables)

    def points(k: int) -> int:
        route_id = prep.timetables[k].route.route_id
        shapes = {
            trip.shape_id for trip in feed.trips.values() if trip.route_id == route_id
        }
        return max((len(feed.shapes.get(s, ())) for s in shapes), default=0)

    ix = range(len(prep.timetables))
    if not ix:
        return []
    return list(dict.fromkeys([max(ix, key=trips), max(ix, key=points)]))


def render(prep: Prepared, params: dict[str, str]) -> dict[str, str]:
    site = prep.site
    basemap = params.get("basemap", site.basemap)
    locale = site.locale
    feed = prep.feed
    timetables = sorted(prep.timetables, key=lambda rt: route_order(rt.route))
    labels = route_labels(feed, [rt.route for rt in timetables])
    slugs = route_slugs([rt.route for rt in timetables], labels)
    views = [
        route_view(
            rt.route,
            slugs[rt.route.route_id],
            rt.tables,
            labels.get(rt.route.route_id, ""),
            rt.state,
            rt.state_date,
            locale,
        )
        for rt in timetables
    ]
    system_routes = {
        view.slug: (view.title, view.badge, view.line_color, rt.tables, f"{view.slug}/")
        for view, rt in zip(views, timetables, strict=True)
    }
    maps: dict[str, str] = {}
    for group in mode_groups([v for v in views if v.state != "expired"], locale):
        title = t(
            locale,
            "map.system",
            site=site_title(feed, site),
            mode=mode_label(group.mode, locale),
        )
        drawn = system_maps(
            feed,
            title,
            [system_routes[view.slug] for view in group.routes],
            basemap,
            locale,
        )
        for n, (_, svg) in enumerate(drawn):
            maps[f"system-{group.mode}-{n + 1}"] = str(svg)
    by_route = {rt.route.route_id: k for k, rt in enumerate(timetables)}
    for k in picked_routes(prep):
        rt = prep.timetables[k]
        view = views[by_route[rt.route.route_id]]
        svg = route_map(feed, view.title, view.line_color, rt.tables, basemap, locale)
        maps[f"route-{view.slug}"] = str(svg)
    return maps
