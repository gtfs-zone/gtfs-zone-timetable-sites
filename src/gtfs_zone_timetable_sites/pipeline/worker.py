"""One site's download, build and publish, or its data, run in a worker
process with its own bucket and HTTP clients from the environment."""

from datetime import date

import httpx
from gtfs_zone_feed_fetch.store import Stored

from gtfs_zone_timetable_sites.config import USER_AGENT, Site
from gtfs_zone_timetable_sites.pipeline.bucket import (
    Bucket,
    BucketSettings,
    localities_from_env,
)
from gtfs_zone_timetable_sites.pipeline.data import publish_data
from gtfs_zone_timetable_sites.pipeline.publish import build_and_publish


def publish_one(
    site: Site, today: date, version: str, stored: dict[str, Stored] | None = None
) -> dict:
    """`stored` is the schedule index entry of each site that has one."""
    bucket = Bucket(BucketSettings.from_env())
    zips_settings = BucketSettings.zips_from_env()
    zips = Bucket(zips_settings) if zips_settings else None
    with httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=120.0, follow_redirects=True
    ) as http:
        return build_and_publish(
            bucket,
            http,
            site,
            today,
            version,
            localities_from_env(),
            zips,
            (stored or {}).get(site.slug),
        )


def publish_data_one(
    site: Site,
    state: dict[str, dict] | None = None,
    stored: dict[str, Stored] | None = None,
    today: date | None = None,
) -> dict:
    """`state` is the shard's data state, `stored` the schedule index entry
    of each site that has one."""
    bucket = Bucket(BucketSettings.from_env())
    zips_settings = BucketSettings.zips_from_env()
    zips = Bucket(zips_settings) if zips_settings else None
    with httpx.Client(
        headers={"User-Agent": USER_AGENT}, timeout=120.0, follow_redirects=True
    ) as http:
        return publish_data(
            bucket,
            http,
            site,
            (state or {}).get(site.slug),
            localities_from_env(),
            zips,
            (stored or {}).get(site.slug),
            today,
        )
