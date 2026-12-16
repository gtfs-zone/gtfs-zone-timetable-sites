"""The languages a feed is published in, from feed_info, agency and
translations.txt. No I/O."""

from gtfs_zone_feed_fetch.languages import FeedLanguages
from gtfs_zone_feed_fetch.languages import feed_languages as languages_of

from gtfs_zone_timetable_sites.gtfs.reader import Feed


def feed_languages(feed: Feed) -> FeedLanguages:
    """The languages of a parsed feed (`gtfs_zone_feed_fetch.languages`)."""
    return languages_of(
        feed.feed_info.lang if feed.feed_info else "",
        [agency.lang for agency in feed.agencies.values()],
        [row.language for row in feed.translations],
    )


# translations.txt fields the pages show, by table: GTFS field -> attribute of
# the reader's row. Other fields are not shown, so their rows are ignored.
APPLIED: dict[str, dict[str, str]] = {
    "agency": {"agency_name": "name", "agency_url": "url", "agency_phone": "phone"},
    "routes": {
        "route_short_name": "short_name",
        "route_long_name": "long_name",
        "route_desc": "desc",
        "route_url": "url",
    },
    "stops": {"stop_name": "name", "stop_code": "code"},
    "trips": {"trip_headsign": "headsign", "trip_short_name": "short_name"},
    "feed_info": {
        "feed_publisher_name": "publisher_name",
        "feed_publisher_url": "publisher_url",
        "feed_version": "version",
    },
}
