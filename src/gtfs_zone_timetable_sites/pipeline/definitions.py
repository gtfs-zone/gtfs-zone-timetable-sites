"""Dagster entrypoint: the sites split into SHARDS partitions by slug, each
rebuilt after every feed-catalog `published_artifacts` materialization and once
more whenever a new timetable-sites version is deployed.

Each run resolves every site from sites.yaml and feeds.json, with each feed's
catalog rows and checks from sources.json and status.json, builds its shard's
sites in worker processes, publishes the feed pages of its shard's catalog
feeds that have no site, and then rewrites the bucket root from every shard's
file, so the root is current after every run. The Gatus heartbeat is pushed
once nearly every site has been built today, not counting feeds known to be
unusable.

Once every shard has run since the last `routes_tiles`, that asset tiles every
site's route lines into the root globe's routes.pmtiles.

`site_data` writes each shard's site data for the new frontend, beside the
page build, and `site_pages_astro` renders the shard's pages from it with
Node (`pipeline/frontend.py`) after each `site_data` and once per version.
`TIMETABLE_SITES_PAGES=astro` starts their sensors and stops the Python
build's; unset (`python`), the Astro path runs only by hand. Its pages go to
`PAGES_S3_BUCKET` when set, else the site bucket.
"""

import functools
import os
import tempfile
import time
from collections import Counter
from datetime import date
from importlib.metadata import version
from pathlib import Path

import httpx
from dagster import (
    AssetExecutionContext,
    AssetKey,
    AutomationCondition,
    AutomationConditionSensorDefinition,
    DagsterEventType,
    DefaultSensorStatus,
    Definitions,
    MaterializeResult,
    MetadataValue,
    RunRequest,
    SensorEvaluationContext,
    SkipReason,
    StaticPartitionsDefinition,
    asset,
    define_asset_job,
    sensor,
)

from gtfs_zone_timetable_sites.build import BASE_URL
from gtfs_zone_timetable_sites.catalog import (
    SHARDS,
    feed_sites,
    redirects,
    resolve_sites,
    shard_of,
)
from gtfs_zone_timetable_sites.config import (
    FEEDS_URL,
    SEARCH_URL,
    SOURCE_STATS_URL,
    SOURCES_URL,
    STATUS_URL,
    USER_AGENT,
    Site,
    load_config,
    with_rows,
)
from gtfs_zone_timetable_sites.pipeline import indexnow
from gtfs_zone_timetable_sites.pipeline.bucket import Bucket, BucketSettings
from gtfs_zone_timetable_sites.pipeline.data import data_state_key, run_data_shard
from gtfs_zone_timetable_sites.pipeline.frontend import run_pages_shard
from gtfs_zone_timetable_sites.pipeline.heartbeat import push_heartbeat
from gtfs_zone_timetable_sites.pipeline.publish import (
    ALIASES,
    BAD,
    CONTENT_FAILED,
    SLUGS,
    content_key,
    duplicates,
    failed_sites,
    publish_root,
    put_json,
    read_contents,
    read_entries,
    read_json,
    run_shard,
    stored_entries,
)
from gtfs_zone_timetable_sites.pipeline.routes import ROUTES, publish_routes
from gtfs_zone_timetable_sites.pipeline.worker import publish_data_one, publish_one

CONFIG = load_config(
    Path(os.environ.get("TIMETABLE_SITES_CONFIG", "sites.yaml")).read_text()
)
VERSION = version("gtfs-zone-timetable-sites")
WORKERS = int(os.environ.get("TIMETABLE_SITES_WORKERS", "4"))
# Address space per worker; a feed that needs more fails alone.
WORKER_MEMORY = int(os.environ.get("TIMETABLE_SITES_WORKER_MEMORY", "2500000000"))
# Seconds per site, in the shared workers or alone; a feed that takes longer
# is killed and fails alone.
WORKER_TIMEOUT = float(os.environ.get("TIMETABLE_SITES_WORKER_TIMEOUT", "900"))
# Which page build the sensors run: python (site_pages) or astro
# (site_data and site_pages_astro).
PAGES = os.environ.get("TIMETABLE_SITES_PAGES", "python")
if PAGES not in ("python", "astro"):
    raise ValueError(f"TIMETABLE_SITES_PAGES={PAGES!r}: python or astro")
PYTHON_STATUS, ASTRO_STATUS = (
    (DefaultSensorStatus.RUNNING, DefaultSensorStatus.STOPPED)
    if PAGES == "python"
    else (DefaultSensorStatus.STOPPED, DefaultSensorStatus.RUNNING)
)
# The share of sites that may be behind today while still pushing the heartbeat.
BEHIND_RATIO = 0.05

KEYS = [f"{shard:02d}" for shard in range(SHARDS)]
shard_partitions = StaticPartitionsDefinition(KEYS)
# feed-catalog's asset, in another code location of the same instance: it
# publishes feeds.json and the gtfs-zips index the shards read.
PUBLISHED_ARTIFACTS = AssetKey("published_artifacts")


def http_client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=120.0, follow_redirects=True
    )


def current_sites(
    bucket: Bucket, http: httpx.Client
) -> tuple[dict, list[Site], dict[str, str], dict[str, str]]:
    """feeds.json with its rows, every site resolved from it with slugs pinned
    in the bucket, the slugs and the aliases. A copy of another site's feed is
    built but not indexed."""
    feeds_doc = with_rows(
        http.get(FEEDS_URL).raise_for_status().json(),
        http.get(SOURCES_URL).raise_for_status().json(),
        http.get(STATUS_URL).raise_for_status().json(),
    )
    pinned = read_json(bucket, SLUGS) or {}
    old_aliases = read_json(bucket, ALIASES) or {}
    sites, slugs, aliases = resolve_sites(CONFIG, feeds_doc, pinned, old_aliases)
    if slugs != pinned:
        put_json(bucket, SLUGS, slugs)
    if aliases != old_aliases:
        put_json(bucket, ALIASES, aliases)
    dupes = duplicates(sites, read_contents(bucket))
    sites = [
        site.model_copy(update={"index": False}) if site.slug in dupes else site
        for site in sites
    ]
    return feeds_doc, sites, slugs, aliases


@asset(
    partitions_def=shard_partitions,
    deps=[PUBLISHED_ARTIFACTS],
    automation_condition=AutomationCondition.eager(),
)
def site_pages(context: AssetExecutionContext) -> MaterializeResult:
    """Build and publish the shard's sites, then rewrite the root."""
    shard = int(context.partition_key)
    today = date.today()
    bucket = Bucket(BucketSettings.from_env())
    with http_client() as http:
        feeds_doc, sites, slugs, aliases = current_sites(bucket, http)
        mine = [site for site in sites if shard_of(site.slug) == shard]
        all_pages = feed_sites(CONFIG, feeds_doc, slugs, sites)
        pages = [page for page in all_pages if shard_of(page.slug) == shard]
        context.log.info(
            "shard %02d: %d of %d sites, %d feed pages",
            shard,
            len(mine),
            len(sites),
            len(pages),
        )

        # Feeds with a zip in feed-catalog's schedule store are built from it;
        # the rest are downloaded.
        zips_settings = BucketSettings.zips_from_env()
        stored = stored_entries(Bucket(zips_settings), mine) if zips_settings else {}
        context.log.info("%d of %d sites in the schedule store", len(stored), len(mine))
        publish = functools.partial(
            publish_one, today=today, version=VERSION, stored=stored
        )
        results, failures, skipped = run_shard(
            bucket,
            shard,
            mine,
            publish,
            today,
            VERSION,
            WORKERS,
            WORKER_MEMORY,
            pages,
            WORKER_TIMEOUT,
        )
        for slug, error in sorted(failures.items()):
            context.log.warning("%s: %s", slug, error)
        if skipped:
            context.log.info("skipped %d known bad feeds", len(skipped))

        # After the root, which serves the IndexNow key file.
        site_slugs = {site.slug for site in sites}
        live = site_slugs | {page.slug for page in all_pages}
        root_start = time.monotonic()
        contents = read_contents(bucket)
        behind = publish_root(
            bucket,
            read_entries(bucket),
            live,
            today,
            indexnow.KEY,
            contents,
            sites,
            redirects(slugs, aliases, live),
            http.get(SEARCH_URL).raise_for_status().json(),
            slugs,
            http.get(SOURCE_STATS_URL).raise_for_status().json(),
            feeds_doc,
        )
        context.log.info("root rewritten in %.0f s", time.monotonic() - root_start)
        indexnow.ping(
            http,
            [
                f"{BASE_URL}/{slug}/{path.removesuffix('index.html')}"
                for slug, result in sorted(results.items())
                if slug in site_slugs
                for path in result["changed"]
            ],
        )
    bad = {slug for slug in behind if contents.get(slug, {}).get("outcome") in BAD}
    context.log.info(
        "%d of %d sites not built today, %d of them known bad",
        len(behind),
        len(live),
        len(bad),
    )
    if len(behind) - len(bad) <= BEHIND_RATIO * len(live):
        push_heartbeat()

    uploaded = sum(result["counts"]["uploaded"] for result in results.values())
    report = read_json(bucket, content_key(shard)) or {}
    outcomes = Counter(entry["outcome"] for entry in report.values() if entry)
    return MaterializeResult(
        metadata={
            "sites": len(mine),
            "built": len(results),
            "failed": len(failures),
            "skipped": len(skipped),
            "outcomes": MetadataValue.json(dict(outcomes)),
            "uploaded": uploaded,
            "from_store": sum(bool(r.get("stored")) for r in results.values()),
            "behind": len(behind),
            "behind_bad": len(bad),
            "failures": MetadataValue.json(failures),
            "failing": MetadataValue.json(
                failed_sites(report, {site.slug for site in mine})
            ),
            "failed_list": MetadataValue.url(f"{BASE_URL}/{CONTENT_FAILED}"),
            "root": MetadataValue.url(f"{BASE_URL}/"),
        }
    )


@asset(
    partitions_def=shard_partitions,
    deps=[PUBLISHED_ARTIFACTS],
    automation_condition=AutomationCondition.eager(),
)
def site_data(context: AssetExecutionContext) -> MaterializeResult:
    """Write the shard's site data to `_data/<slug>/`, rebuilding only sites
    whose zip, DATA_SCHEMA or route filter changed (`pipeline/data.py`)."""
    shard = int(context.partition_key)
    bucket = Bucket(BucketSettings.from_env())
    with http_client() as http:
        _, sites, _, _ = current_sites(bucket, http)
    mine = [site for site in sites if shard_of(site.slug) == shard]
    zips_settings = BucketSettings.zips_from_env()
    stored = stored_entries(Bucket(zips_settings), mine) if zips_settings else {}
    context.log.info(
        "shard %02d: %d sites, %d in the schedule store", shard, len(mine), len(stored)
    )
    publish = functools.partial(
        publish_data_one,
        state=read_json(bucket, data_state_key(shard)) or {},
        stored=stored,
    )
    results, failures, skipped = run_data_shard(
        bucket, shard, mine, publish, stored, WORKERS, WORKER_MEMORY, WORKER_TIMEOUT
    )
    return MaterializeResult(
        metadata={
            "sites": len(mine),
            "parsed": sum(bool(r["parsed"]) for r in results.values()),
            "uploaded": sum(r["counts"]["uploaded"] for r in results.values()),
            "deleted": sum(r["counts"]["deleted"] for r in results.values()),
            "failed": len(failures),
            "skipped": len(skipped),
            "failures": MetadataValue.json(failures),
        }
    )


@asset(
    partitions_def=shard_partitions,
    deps=[site_data],
    automation_condition=AutomationCondition.eager(),
)
def site_pages_astro(context: AssetExecutionContext) -> MaterializeResult:
    """Render the shard's pages from its site data with the Astro frontend,
    only sites whose data, country or frontend version changed, and upload
    the files whose bytes changed (`pipeline/frontend.py`)."""
    shard = int(context.partition_key)
    data = Bucket(BucketSettings.from_env())
    pages = Bucket(BucketSettings.pages_from_env())
    with http_client() as http:
        _, sites, _, _ = current_sites(data, http)
        mine = [site.slug for site in sites if shard_of(site.slug) == shard]
        result = run_pages_shard(
            data,
            pages,
            shard,
            mine,
            VERSION,
            date.today(),
            indexnow_key=indexnow.KEY,
        )
        # Only pages served at sites.gtfs.zone are announced.
        if pages.name == data.name:
            indexnow.ping(http, result["changed"])
    for slug, error in sorted(result["failures"].items()):
        context.log.warning("%s: %s", slug, error)
    return MaterializeResult(
        metadata={
            "sites": result["sites"],
            "rendered": result["rendered"],
            "uploaded": result["uploaded"],
            "deleted": result["deleted"],
            "failed": result["failed"],
            "changed_pages": len(result["changed"]),
            "failures": MetadataValue.json(
                {slug: error[-500:] for slug, error in result["failures"].items()}
            ),
            "bucket": pages.name,
        }
    )


@asset(deps=[site_pages])
def routes_tiles(context: AssetExecutionContext) -> MaterializeResult:
    """Tile every built site's route lines into the root's routes.pmtiles."""
    bucket = Bucket(BucketSettings.from_env())
    with tempfile.TemporaryDirectory() as work:
        stats = publish_routes(bucket, Path(work))
    return MaterializeResult(
        metadata=stats | {"routes": MetadataValue.url(f"{BASE_URL}/{ROUTES}")}
    )


# The Dagster instance runs one `gtfs.zone/memory: heavy` run at a time, so a
# shard never overlaps a crimes run on the node.
HEAVY = {"gtfs.zone/memory": "heavy"}

sites_job = define_asset_job(
    "sites",
    selection=[site_pages],
    partitions_def=shard_partitions,
    tags=HEAVY,
)


data_job = define_asset_job(
    "site_data",
    selection=[site_data],
    partitions_def=shard_partitions,
    tags=HEAVY,
)


pages_job = define_asset_job(
    "site_pages_astro",
    selection=[site_pages_astro],
    partitions_def=shard_partitions,
    tags=HEAVY,
)


# Heavy: tippecanoe peaks at about 1.3 GB beside the code server.
routes_job = define_asset_job("routes", selection=[routes_tiles], tags=HEAVY)


# Requests every shard after each new published_artifacts materialization, one
# run per shard (not a backfill), so the heavy limit queues them.
after_catalog = AutomationConditionSensorDefinition(
    "after_catalog",
    target=[site_pages],
    run_tags=HEAVY,
    default_status=PYTHON_STATUS,
    emit_backfills=False,
)


# Runs site_data after each published_artifacts materialization once started;
# stopped until the new frontend replaces the page build.
after_catalog_data = AutomationConditionSensorDefinition(
    "after_catalog_data",
    target=[site_data],
    run_tags=HEAVY,
    default_status=ASTRO_STATUS,
    emit_backfills=False,
)


# Renders a shard's pages after each of its site_data runs once started.
after_site_data = AutomationConditionSensorDefinition(
    "after_site_data",
    target=[site_pages_astro],
    run_tags=HEAVY,
    default_status=ASTRO_STATUS,
    emit_backfills=False,
)


# Rebuilds every shard once per deployed version; Dagster skips run keys this
# sensor has already requested.
@sensor(job=sites_job, default_status=PYTHON_STATUS)
def new_version(context: SensorEvaluationContext) -> list[RunRequest]:
    return [
        RunRequest(run_key=f"shard-{key}-v{VERSION}", partition_key=key) for key in KEYS
    ]


# Renders every shard once per deployed frontend version: a release rewrites
# the pages whose bytes it changes, never the data.
@sensor(job=pages_job, default_status=ASTRO_STATUS)
def new_frontend(context: SensorEvaluationContext) -> list[RunRequest]:
    return [
        RunRequest(run_key=f"pages-{key}-v{VERSION}", partition_key=key) for key in KEYS
    ]


# Tiles the routes once every shard has been materialized since the last
# tiles: about once a day, after the shards that follow the catalog run.
@sensor(
    job=routes_job,
    minimum_interval_seconds=600,
    default_status=DefaultSensorStatus.RUNNING,
)
def after_shards(context: SensorEvaluationContext) -> RunRequest | SkipReason:
    shards = context.instance.get_latest_storage_id_by_partition(
        site_pages.key, DagsterEventType.ASSET_MATERIALIZATION
    )
    # Only the current shard keys count; retired partition keys keep their
    # materializations in the instance.
    if not set(KEYS) <= set(shards):
        return SkipReason("not every shard has been built")
    built = min(shards[key] for key in KEYS)
    last = context.instance.fetch_materializations(routes_tiles.key, limit=1)
    if last.records and last.records[0].storage_id > built:
        return SkipReason("tiles are newer than a shard")
    return RunRequest(run_key=f"routes-{built}")


defs = Definitions(
    assets=[site_pages, site_data, site_pages_astro, routes_tiles],
    jobs=[sites_job, data_job, pages_job, routes_job],
    sensors=[
        after_catalog,
        after_catalog_data,
        after_site_data,
        new_version,
        new_frontend,
        after_shards,
    ],
)
