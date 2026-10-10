"""The sandbox feed set: catalog entries, cached zips and parsed timetables."""

import json
import logging
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

from gtfs_zone_timetable_sites.build import RouteTables, site_feed, site_timetables
from gtfs_zone_timetable_sites.catalog import country_options
from gtfs_zone_timetable_sites.cli import fetch
from gtfs_zone_timetable_sites.config import CatalogFeed, Site, load_config, parse_feeds
from gtfs_zone_timetable_sites.gtfs.reader import Feed

log = logging.getLogger(__name__)

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
CACHE = HERE / "cache"
CATALOG = ROOT / ".cache" / "feeds" / "_catalog.json"
# The picked feeds, written by pick.py: [{bucket, feed, name, ...attributes}].
FEED_SET = HERE / "feeds.json"


@cache
def catalog() -> dict[str, CatalogFeed]:
    return parse_feeds(json.loads(CATALOG.read_bytes()))


def feed_set() -> list[dict]:
    return json.loads(FEED_SET.read_text())


def site_for(feed_id: str) -> Site:
    """A site for the feed with sites.yaml's defaults and its country's options."""
    entry = catalog()[feed_id]
    defaults = load_config((ROOT / "sites.yaml").read_text()).defaults
    options = defaults.model_dump() | country_options(entry)
    return Site(slug=feed_id, feed=feed_id, catalog=entry, **options)


def feed_zip(feed_id: str) -> bytes:
    """The feed's zip from the sandbox cache, downloaded on first use."""
    path = CACHE / f"{feed_id}.zip"
    if not path.exists():
        url = site_for(feed_id).download_url()
        log.info("downloading %s %s", feed_id, url)
        body = fetch(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return path.read_bytes()


@dataclass
class Prepared:
    """A parsed feed with its site and timetables, what variants render from."""

    feed_id: str
    site: Site
    feed: Feed
    timetables: list[RouteTables]


def prepare(feed_id: str, today: date | None = None) -> Prepared:
    site = site_for(feed_id)
    feed = site_feed(feed_zip(feed_id), site)
    return Prepared(
        feed_id, site, feed, site_timetables(feed, site, today or date.today())
    )
