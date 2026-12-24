"""Dagster entrypoint of the UI step: `site_pages` renders globe.gtfs.zone's
pages from the published site data into the website bucket.

A code location of its own in feed-catalog's instance, built from sites'
`web/`. It depends by key on the data code location's `site_index` (pages.json,
root.json, redirects.json) and `routes_tiles`, and reads their output only
through the data origin. Its code version is the frontend build's hash, so a
release renders every page again; between releases a page renders again only
when the data it read last time changed (the manifest in the bucket).
"""

import os
from datetime import date
from pathlib import Path

from dagster import (
    AssetExecutionContext,
    AssetKey,
    AutomationCondition,
    AutomationConditionSensorDefinition,
    DefaultSensorStatus,
    Definitions,
    MaterializeResult,
    MetadataValue,
    asset,
)

from gtfs_zone_timetable_sites_pages.bucket import Bucket, BucketSettings, s3_store
from gtfs_zone_timetable_sites_pages.publish import Settings, build_info, publish_pages

WEB = Path(os.environ.get("PAGES_WEB_DIR", Path(__file__).resolve().parents[3]))
# The data code location's assets, in the same instance.
SITE_INDEX = AssetKey("site_index")
ROUTES_TILES = AssetKey("routes_tiles")
# The instance runs one `gtfs.zone/memory: heavy` run at a time; the render
# processes' heap caps add up to about what a data shard takes.
HEAVY = {"gtfs.zone/memory": "heavy"}


def code_version() -> str | None:
    """The frontend build's hash, None before a build (it then always runs)."""
    try:
        return build_info(WEB / "dist")["version"]
    except FileNotFoundError:
        return None


# Eager on the data, and once per new build: a release renders every page.
AUTOMATION = AutomationCondition.eager() | (
    AutomationCondition.code_version_changed().since_last_handled()
    & ~AutomationCondition.in_progress()
)


@asset(
    deps=[SITE_INDEX, ROUTES_TILES],
    code_version=code_version(),
    automation_condition=AUTOMATION,
)
def site_pages(context: AssetExecutionContext) -> MaterializeResult:
    """Render every page whose build or input data changed and upload it with
    the build's hashed assets; remove pages no longer listed (`publish.py`)."""
    settings = BucketSettings.from_env()
    bucket = Bucket(s3_store(settings), os.environ.get("PAGES_PREFIX", ""))
    report = publish_pages(bucket, Settings(WEB), date.today())
    if report["failed"] and len(report["failed"]) == report["rendered"]:
        # Not one page rendered: the data origin or the build is broken, not a page.
        raise RuntimeError(f"every page failed, first: {report['failed'][0]}")
    context.log.info(
        "%d pages: %d rendered, %d objects written, %d removed, %d skipped, %d failed",
        report["pages"],
        report["rendered"],
        len(report["upload"]),
        len(report["remove"]),
        len(report["skipped"]),
        len(report["failed"]),
    )
    return MaterializeResult(
        metadata={
            "build": report["build"],
            "pages": report["pages"],
            "rendered": report["rendered"],
            "kept": report["kept"],
            "written": len(report["upload"]),
            "removed": len(report["remove"]),
            "not_found": MetadataValue.json(report["notFound"]),
            "skipped": MetadataValue.json(report["skipped"]),
            "failed": MetadataValue.json(report["failed"]),
            "slowest": MetadataValue.json(report["slowest"]),
            "assets_uploaded": report["assetsUploaded"],
            "assets_deleted": report["assetsDeleted"],
            "seconds": round(report["ms"] / 1000, 1),
        }
    )


pages_automation = AutomationConditionSensorDefinition(
    "pages_automation",
    target=[site_pages],
    run_tags=HEAVY,
    default_status=DefaultSensorStatus.RUNNING,
)

defs = Definitions(assets=[site_pages], sensors=[pages_automation])
