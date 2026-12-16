"""Dagster entrypoint: the sites split into SHARDS partitions by slug, each
rebuilt after every feed-catalog `published_artifacts` materialization and once
more whenever a new timetable-sites version is deployed.

Each run resolves every site from sites.yaml and feeds.json, with each feed's
catalog rows and checks from sources.json and status.json, builds its shard's
sites in worker processes, publishes the feed pages of its shard's catalog
feeds that have no site, and then rewrites the bucket root from every shard's
file, so the root is current after every run.

`site_data` writes each shard's site data, route lines and content report,
beside the page build, after every `published_artifacts` materialization.
Pages from that data are rendered on request by a separate page server, not
here.

Once every shard's `site_data` has run since the last `site_index`, one run
writes the site-wide data (`site_index`: root.json, redirects.json,
sources.json, search.json, regions, the content report index and pages.json,
`pipeline/index.py`), pings IndexNow with the pages whose lastmod moved, pushes
the Gatus heartbeat once nearly every site's data was made in the last day
(not counting feeds known to be unusable), and tiles every site's route lines
into the root globe's routes.pmtiles (`routes_tiles`).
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
from gtfs_zone_timetable_sites.pipeline.data import (
    DATA_CONTENT,
    DATA_FAILED,
    data_state_key,
    publish_failed,
    run_data_shard,
)
from gtfs_zone_timetable_sites.pipeline.heartbeat import push_heartbeat
from gtfs_zone_timetable_sites.pipeline.index import (
    DATA_CONTENT_INDEX,
    PAGES,
    behind_sites,
    publish_index,
)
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
# The share of sites whose data may be behind while still pushing the heartbeat.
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

        live = {site.slug for site in sites} | {page.slug for page in all_pages}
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
    bad = {slug for slug in behind if contents.get(slug, {}).get("outcome") in BAD}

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
    """Write the shard's site data to `_data/v<DATA_SCHEMA>/<slug>/` and route
    lines to `_lines/`, rebuilding only sites whose zip, DATA_SCHEMA or route
    filter changed, stub data for its catalog feeds without timetables, then
    its content report and the failed list (`pipeline/data.py`)."""
    shard = int(context.partition_key)
    today = date.today()
    bucket = Bucket(BucketSettings.from_env())
    with http_client() as http:
        feeds_doc, sites, slugs, _ = current_sites(bucket, http)
    mine = [site for site in sites if shard_of(site.slug) == shard]
    pages = [
        page
        for page in feed_sites(CONFIG, feeds_doc, slugs, sites)
        if shard_of(page.slug) == shard
    ]
    zips_settings = BucketSettings.zips_from_env()
    stored = stored_entries(Bucket(zips_settings), mine) if zips_settings else {}
    context.log.info(
        "shard %02d: %d sites, %d in the schedule store, %d stubs",
        shard,
        len(mine),
        len(stored),
        len(pages),
    )
    publish = functools.partial(
        publish_data_one,
        state=read_json(bucket, data_state_key(shard)) or {},
        stored=stored,
    )
    results, failures, skipped = run_data_shard(
        bucket,
        shard,
        mine,
        publish,
        today,
        VERSION,
        stored,
        WORKERS,
        WORKER_MEMORY,
        WORKER_TIMEOUT,
        pages,
    )
    failed = publish_failed(bucket, {site.slug for site in sites})
    return MaterializeResult(
        metadata={
            "sites": len(mine),
            "filtered": len(pages),
            "parsed": sum(bool(r["parsed"]) for r in results.values()),
            "uploaded": sum(r["counts"]["uploaded"] for r in results.values()),
            "deleted": sum(r["counts"]["deleted"] for r in results.values()),
            "failed": len(failures),
            "skipped": len(skipped),
            "failures": MetadataValue.json(failures),
            "failing": MetadataValue.json(
                {slug: f for slug, f in failed.items() if shard_of(slug) == shard}
            ),
            "failed_list": MetadataValue.url(f"{BASE_URL}/{DATA_FAILED}"),
        }
    )


@asset(deps=[site_data])
def site_index(context: AssetExecutionContext) -> MaterializeResult:
    """Write the site-wide data under `_data/v<DATA_SCHEMA>/` from every
    shard's site data and the catalog (`pipeline/index.py`), ping IndexNow
    with the pages whose lastmod moved, then push the heartbeat."""
    today = date.today()
    bucket = Bucket(BucketSettings.from_env())
    with http_client() as http:
        feeds_doc, sites, slugs, aliases = current_sites(bucket, http)
        stubs = feed_sites(CONFIG, feeds_doc, slugs, sites)
        live = {site.slug for site in sites} | {page.slug for page in stubs}
        stats, moved = publish_index(
            bucket,
            sites,
            redirects(slugs, aliases, live),
            http.get(SEARCH_URL).raise_for_status().json(),
            slugs,
            http.get(SOURCE_STATS_URL).raise_for_status().json(),
            feeds_doc,
            stubs,
            today,
        )
        indexnow.ping(http, [f"{BASE_URL}/{path}" for path in moved])
    site_slugs = {site.slug for site in sites}
    behind, bad = behind_sites(read_contents(bucket, DATA_CONTENT), site_slugs, today)
    context.log.info(
        "%d of %d sites behind, %d of them known bad",
        len(behind),
        len(sites),
        len(bad),
    )
    if len(behind) - len(bad) <= BEHIND_RATIO * len(sites):
        push_heartbeat()
    return MaterializeResult(
        metadata=stats
        | {
            "behind": len(behind),
            "behind_bad": len(bad),
            "pages": MetadataValue.url(f"{BASE_URL}/{PAGES}"),
            "content_index": MetadataValue.url(f"{BASE_URL}/{DATA_CONTENT_INDEX}"),
        }
    )


@asset(deps=[site_data])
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


# Heavy: tippecanoe peaks at about 1.3 GB beside the code server.
index_job = define_asset_job(
    "site_index", selection=[site_index, routes_tiles], tags=HEAVY
)


# Requests every shard after each new published_artifacts materialization, one
# run per shard (not a backfill), so the heavy limit queues them.
after_catalog = AutomationConditionSensorDefinition(
    "after_catalog",
    target=[site_pages],
    run_tags=HEAVY,
    default_status=DefaultSensorStatus.RUNNING,
    emit_backfills=False,
)


after_catalog_data = AutomationConditionSensorDefinition(
    "after_catalog_data",
    target=[site_data],
    run_tags=HEAVY,
    default_status=DefaultSensorStatus.RUNNING,
    emit_backfills=False,
)


# Rebuilds every shard once per deployed version; Dagster skips run keys this
# sensor has already requested.
@sensor(job=sites_job, default_status=DefaultSensorStatus.RUNNING)
def new_version(context: SensorEvaluationContext) -> list[RunRequest]:
    return [
        RunRequest(run_key=f"shard-{key}-v{VERSION}", partition_key=key) for key in KEYS
    ]


# Writes the site-wide data and tiles the routes once every shard has been
# materialized since the last site_index: about once a day, after the shards
# that follow the catalog run.
@sensor(
    job=index_job,
    minimum_interval_seconds=600,
    default_status=DefaultSensorStatus.RUNNING,
)
def after_shards(context: SensorEvaluationContext) -> RunRequest | SkipReason:
    shards = context.instance.get_latest_storage_id_by_partition(
        site_data.key, DagsterEventType.ASSET_MATERIALIZATION
    )
    # Only the current shard keys count; retired partition keys keep their
    # materializations in the instance.
    if not set(KEYS) <= set(shards):
        return SkipReason("not every shard has been built")
    built = min(shards[key] for key in KEYS)
    last = context.instance.fetch_materializations(site_index.key, limit=1)
    if last.records and last.records[0].storage_id > built:
        return SkipReason("the site index is newer than a shard")
    return RunRequest(run_key=f"index-{built}")


defs = Definitions(
    assets=[site_pages, site_data, site_index, routes_tiles],
    jobs=[sites_job, data_job, index_job],
    sensors=[
        after_catalog,
        after_catalog_data,
        new_version,
        after_shards,
    ],
)
