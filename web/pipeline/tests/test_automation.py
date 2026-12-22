from dagster import (
    AssetKey,
    DagsterInstance,
    Definitions,
    asset,
    evaluate_automation_conditions,
    materialize,
)

from gtfs_zone_timetable_sites_pages.definitions import site_pages

# The data code location's assets, standing in for it as the instance sees them.


@asset(key=AssetKey("site_index"))
def site_index() -> None:
    pass


@asset(key=AssetKey("routes_tiles"))
def routes_tiles() -> None:
    pass


def test_site_pages_follows_the_data():
    instance = DagsterInstance.ephemeral()
    defs = Definitions(assets=[site_index, routes_tiles, site_pages])

    result = evaluate_automation_conditions(defs=defs, instance=instance)
    materialize([site_index, routes_tiles], instance=instance)
    result = evaluate_automation_conditions(
        defs=defs, instance=instance, cursor=result.cursor
    )
    assert result.get_num_requested(site_pages.key) == 1

    # Handled: nothing new upstream, nothing requested.
    result = evaluate_automation_conditions(
        defs=defs, instance=instance, cursor=result.cursor
    )
    assert result.get_num_requested(site_pages.key) == 0

    materialize([site_index], instance=instance)
    result = evaluate_automation_conditions(
        defs=defs, instance=instance, cursor=result.cursor
    )
    assert result.get_num_requested(site_pages.key) == 1
