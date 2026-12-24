import dagster as dg

from gtfs_zone_timetable_sites.pipeline import definitions

SITE_DATA = dg.AssetKey("site_data")


def test_shards_run_once_after_published_artifacts() -> None:
    instance = dg.DagsterInstance.ephemeral()
    for key in definitions.KEYS:
        instance.report_runless_asset_event(
            dg.AssetMaterialization(SITE_DATA, partition=key)
        )
    result = dg.evaluate_automation_conditions(definitions.defs, instance)
    assert result.total_requested == 0

    instance.report_runless_asset_event(
        dg.AssetMaterialization(definitions.PUBLISHED_ARTIFACTS)
    )
    result = dg.evaluate_automation_conditions(
        definitions.defs, instance, cursor=result.cursor
    )
    assert result.get_requested_partitions(SITE_DATA) == set(definitions.KEYS)

    result = dg.evaluate_automation_conditions(
        definitions.defs, instance, cursor=result.cursor
    )
    assert result.total_requested == 0


def test_after_catalog_runs_are_heavy_and_on_by_default() -> None:
    sensor = definitions.after_catalog_data
    assert sensor.default_status == dg.DefaultSensorStatus.RUNNING
    assert sensor.run_tags == {"gtfs.zone/memory": "heavy"}
    assert not list(definitions.defs.schedules or [])


def test_no_page_build() -> None:
    keys = {key.to_user_string() for key in definitions.defs.resolve_all_asset_keys()}
    assert keys == {
        "published_artifacts",
        "site_data",
        "site_index",
        "routes_tiles",
        "dataset_descriptor",
    }


def test_definitions_load() -> None:
    definitions.defs.get_repository_def().load_all_definitions()
