import dagster as dg

from gtfs_zone_timetable_sites.pipeline import definitions

SITE_PAGES = dg.AssetKey("site_pages")


def test_shards_run_once_after_published_artifacts() -> None:
    instance = dg.DagsterInstance.ephemeral()
    for key in definitions.KEYS:
        instance.report_runless_asset_event(
            dg.AssetMaterialization(SITE_PAGES, partition=key)
        )
    result = dg.evaluate_automation_conditions(definitions.defs, instance)
    assert result.total_requested == 0

    instance.report_runless_asset_event(
        dg.AssetMaterialization(definitions.PUBLISHED_ARTIFACTS)
    )
    result = dg.evaluate_automation_conditions(
        definitions.defs, instance, cursor=result.cursor
    )
    assert result.get_requested_partitions(SITE_PAGES) == set(definitions.KEYS)

    result = dg.evaluate_automation_conditions(
        definitions.defs, instance, cursor=result.cursor
    )
    assert result.total_requested == 0


def test_after_catalog_runs_are_heavy() -> None:
    assert definitions.after_catalog.run_tags == {"gtfs.zone/memory": "heavy"}
    assert not list(definitions.defs.schedules or [])


def test_site_data_follows_the_catalog_once_its_sensor_is_started() -> None:
    instance = dg.DagsterInstance.ephemeral()
    result = dg.evaluate_automation_conditions(definitions.defs, instance)
    instance.report_runless_asset_event(
        dg.AssetMaterialization(definitions.PUBLISHED_ARTIFACTS)
    )
    result = dg.evaluate_automation_conditions(
        definitions.defs, instance, cursor=result.cursor
    )
    assert result.get_requested_partitions(dg.AssetKey("site_data")) == set(
        definitions.KEYS
    )
    sensor = definitions.after_catalog_data
    assert sensor.default_status == dg.DefaultSensorStatus.STOPPED
    assert sensor.run_tags == {"gtfs.zone/memory": "heavy"}


def test_python_pages_run_by_default_and_astro_pages_by_hand() -> None:
    running = dg.DefaultSensorStatus.RUNNING
    stopped = dg.DefaultSensorStatus.STOPPED
    assert definitions.PAGES == "python"
    assert definitions.after_catalog.default_status == running
    assert definitions.new_version.default_status == running
    assert definitions.after_site_data.default_status == stopped
    assert definitions.new_frontend.default_status == stopped


def test_astro_pages_follow_site_data() -> None:
    instance = dg.DagsterInstance.ephemeral()
    result = dg.evaluate_automation_conditions(definitions.defs, instance)
    for key in definitions.KEYS:
        instance.report_runless_asset_event(
            dg.AssetMaterialization(dg.AssetKey("site_data"), partition=key)
        )
    result = dg.evaluate_automation_conditions(
        definitions.defs, instance, cursor=result.cursor
    )
    assert result.get_requested_partitions(dg.AssetKey("site_pages_astro")) == set(
        definitions.KEYS
    )
