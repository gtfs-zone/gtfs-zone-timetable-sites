"""feed-catalog's logical feeds (data.gtfs.zone/feeds.json) to resolved sites.

A site's slug is its public URL, so once assigned it is pinned in a
{feed id: slug} map kept alongside the sites. A renamed site's old slug stays
as an alias that redirects to the new one, and no slug is ever reused.
"""

import functools
import hashlib
import re
from typing import Any

from anyascii import anyascii
from pykakasi import kakasi

from gtfs_zone_timetable_sites.config import (
    CatalogFeed,
    Config,
    Overlap,
    OverlapLink,
    SharedAgency,
    Site,
    parse_feeds,
)
from gtfs_zone_timetable_sites.feedpage import place_line

SHARDS = 16
# Root paths a site slug may not take.
RESERVED = {"countries", "lang", "sitemaps"}
# Countries whose timetables use 12-hour times; every other country uses 24h.
TWELVE_HOUR = {"US", "CA", "AU", "NZ", "IN", "PH", "PK", "BD", "EG", "SA"}
QUEBEC = ("CA", "Quebec")
SLUG_LENGTH = 60
# A slug with the feed's subtitle or place added.
LONG_SLUG_LENGTH = 80
# Hiragana and katakana.
KANA = re.compile(r"[\u3040-\u30ff]")
# Hepburn long vowels, written short as in Tokyo or Kyushu.
LONG_VOWELS = re.compile(r"(?<=o)u|(?<=u)u")
# Cyrillic soft and hard signs, which anyascii writes as apostrophes.
SIGNS = re.compile("[ьъЬЪ]")


@functools.cache
def _kakasi() -> kakasi:
    return kakasi()


def romanize(text: str, country_code: str | None = None) -> str:
    """ASCII text: Hepburn for Japanese (a JP feed, or kana), else anyascii."""
    if country_code == "JP" or KANA.search(text):
        text = " ".join(
            LONG_VOWELS.sub("", item["hepburn"])
            if item["hepburn"] != item["orig"]
            else item["orig"]
            for item in _kakasi().convert(text)
        )
    return anyascii(SIGNS.sub("", text))


def cut(slug: str, length: int) -> str:
    """The slug cut to `length` at a word boundary when it has one."""
    if len(slug) <= length:
        return slug
    head = slug[: length + 1]
    return head[: head.rfind("-")] if "-" in head else slug[:length]


def slugify(name: str, country_code: str | None = None) -> str:
    """Romanized, lowercase, hyphenated, cut at a word boundary."""
    slug = re.sub(r"[^a-z0-9]+", "-", romanize(name, country_code).lower()).strip("-")
    return cut(slug, SLUG_LENGTH) or "feed"


def base_slug(feed: CatalogFeed) -> str:
    """The feed name's slug, or the feed id when the name romanizes to nothing."""
    slug = slugify(feed.name, feed.country_code)
    return feed.feed_id if slug == "feed" or slug in RESERVED else slug


def place_slug(feed: CatalogFeed) -> str:
    """The base slug with the first of the feed's subtitle, municipality and
    subdivision that the name does not already hold."""
    base = base_slug(feed)
    for extra in (feed.subtitle, feed.municipality, feed.subdivision):
        part = slugify(extra, feed.country_code) if extra else "feed"
        if part != "feed" and part.replace("-", "") not in base.replace("-", ""):
            return cut(f"{base}-{part}", LONG_SLUG_LENGTH)
    return base


def shared_names(feeds: list[CatalogFeed]) -> set[str]:
    """Base slugs that more than one feed has."""
    counts: dict[str, int] = {}
    for feed in feeds:
        counts[base_slug(feed)] = counts.get(base_slug(feed), 0) + 1
    return {slug for slug, n in counts.items() if n > 1}


def locality(feed: CatalogFeed, shared: set[str]) -> str | None:
    """The feed's municipality when its name is shared and does not already
    hold it, else None."""
    base = base_slug(feed)
    if base not in shared or not feed.municipality:
        return None
    part = slugify(feed.municipality, feed.country_code)
    if part == "feed" or part.replace("-", "") in base.replace("-", ""):
        return None
    return feed.municipality.strip()


def assign_slugs(
    feeds: list[CatalogFeed], pinned: dict[str, str], taken: set[str]
) -> dict[str, str]:
    """Pinned plus a new slug for each unpinned feed. A name more than one feed
    shares takes the feed's subtitle or place; a slug still taken is suffixed
    -2, -3, ... past any slug pinned (even to a feed no longer listed) or in
    `taken`."""
    slugs = dict(pinned)
    used = set(pinned.values()) | taken
    shared = shared_names(feeds)
    for feed in sorted(feeds, key=lambda f: f.feed_id):
        if feed.feed_id in slugs:
            continue
        base = base_slug(feed)
        if base in shared:
            base = place_slug(feed)
        slug = base
        n = 1
        while slug in used:
            n += 1
            slug = f"{base}-{n}"
        slugs[feed.feed_id] = slug
        used.add(slug)
    return slugs


def selected(config: Config, feed: CatalogFeed) -> bool:
    """Whether the catalog filter takes this feed."""
    rules = config.catalog
    if rules is None or feed.feed_id in rules.exclude:
        return False
    if feed.role_state.get("scheduled") != "up" or not feed.urls.get("scheduled"):
        return False
    if rules.countries and feed.country_code not in rules.countries:
        return False
    if feed.country_code in rules.exclude_countries:
        return False
    if rules.require_country and not feed.country_code:
        return False
    return not (
        rules.max_bytes is not None
        and feed.static_bytes is not None
        and feed.static_bytes > rules.max_bytes
    )


def country_options(feed: CatalogFeed) -> dict[str, str]:
    """The time format for a feed's country."""
    quebec = (feed.country_code, feed.subdivision) == QUEBEC
    twelve = feed.country_code in TWELVE_HOUR and not quebec
    return {"time_format": "12h" if twelve else "24h"}


def shared_agencies(overlap: Overlap) -> tuple[SharedAgency, ...]:
    """The overlap's agencies with their scores and counts, where it has them."""
    n = len(overlap.agencies)
    scores = overlap.scores or (None,) * n
    counts = overlap.counts or (None,) * n
    return tuple(
        SharedAgency(name=name, score=score, counts=found)
        for name, score, found in zip(overlap.agencies, scores, counts, strict=True)
    )


def overlap_links(
    feed: CatalogFeed, feeds: dict[str, CatalogFeed], slugs: dict[str, str]
) -> tuple[OverlapLink, ...]:
    """The feed's overlaps with each other feed's name, subtitle and place,
    agency count and last download, and its slug when it has one."""
    links = []
    for overlap in feed.overlaps:
        other = feeds.get(overlap.feed_id)
        parts = (other.subtitle, place_line(other)) if other else ()
        links.append(
            OverlapLink(
                kind=overlap.kind,
                agencies=shared_agencies(overlap),
                name=" ".join(other.name.split()) if other else overlap.feed_id,
                place=", ".join(part for part in parts if part),
                slug=slugs.get(overlap.feed_id),
                agency_count=other.agency_count if other else 0,
                content=other.content if other else {},
            )
        )
    return tuple(links)


def with_overlaps(
    sites: list[Site], feeds: dict[str, CatalogFeed], slugs: dict[str, str]
) -> list[Site]:
    """The sites with their catalog feeds' overlaps resolved."""
    return [
        site.model_copy(update={"overlaps": overlap_links(site.catalog, feeds, slugs)})
        if site.catalog and site.catalog.overlaps
        else site
        for site in sites
    ]


def resolve_sites(
    config: Config,
    feeds_doc: dict[str, Any],
    pinned: dict[str, str],
    aliases: dict[str, str] | None = None,
) -> tuple[list[Site], dict[str, str], dict[str, str]]:
    """Every configured site plus every catalog feed the filter takes, the
    updated {feed id: slug} map and the updated {old slug: feed id} aliases. A
    catalog feed's options are the defaults with its country's options over
    them, and not indexed outside `index_countries`; a `sites:` entry for it
    sets its options instead and, when given, its slug, which renames a pinned
    feed and keeps its old slug as an alias. A pinned feed feeds.json lists as
    `moved` into a listed feed with no slug hands that feed its slug (the
    first by feed id whose slug is not an alias yet); into a feed with a slug,
    its slug becomes an alias of that feed."""
    feeds = parse_feeds(feeds_doc)
    aliases = dict(aliases or {})
    moved = feeds_doc.get("moved") or {}
    heirs: dict[str, str] = {}
    for feed_id, slug in sorted(pinned.items()):
        target = moved.get(feed_id)
        if (
            feed_id not in feeds
            and target in feeds
            and target not in pinned
            and slug not in aliases
        ):
            heirs.setdefault(target, feed_id)
    pinned = dict(pinned)
    for target, feed_id in heirs.items():
        pinned[target] = pinned.pop(feed_id)
    # An alias of a moved feed follows it.
    for old, feed_id in aliases.items():
        if feed_id not in feeds and moved.get(feed_id) in feeds:
            aliases[old] = moved[feed_id]
    for feed_id, slug in pinned.items():
        if feed_id not in feeds and moved.get(feed_id) in feeds:
            aliases[slug] = moved[feed_id]
        # A moved feed that comes back takes its slug again.
        elif feed_id in feeds and aliases.get(slug, feed_id) != feed_id:
            del aliases[slug]
    entries = {entry.feed: entry for entry in config.sites if entry.feed}
    renamed = dict(pinned)
    for feed_id, entry in entries.items():
        old = pinned.get(feed_id)
        if entry.slug and old and old != entry.slug:
            aliases[old] = feed_id
            renamed[feed_id] = entry.slug
        if entry.slug and aliases.get(entry.slug) == feed_id:
            del aliases[entry.slug]
    auto = [
        feed
        for feed in feeds.values()
        if feed.feed_id not in entries and selected(config, feed)
    ]
    unslugged = [
        feeds.get(entry.feed) or CatalogFeed(feedId=entry.feed, name=entry.feed)
        for entry in entries.values()
        if not entry.slug
    ]
    fixed = {entry.slug for entry in config.sites if entry.slug}
    # With a catalog filter, every catalog feed has a slug, for its feed page
    # when it has no site.
    rest = [
        feed
        for feed in feeds.values()
        if config.catalog is not None
        and feed.feed_id not in entries
        and not selected(config, feed)
    ]
    slugs = assign_slugs(auto + unslugged + rest, renamed, fixed | set(aliases))

    sites = []
    for entry in config.sites:
        slug = entry.slug or slugs[entry.feed]
        sites.append(entry.resolve(slug, feeds.get(entry.feed)))
    defaults = config.defaults.model_dump()
    index_countries = config.catalog.index_countries if config.catalog else ()
    for feed in auto:
        slug = slugs[feed.feed_id]
        options = defaults | country_options(feed)
        if index_countries and feed.country_code not in index_countries:
            options["index"] = False
        sites.append(Site(**options, slug=slug, feed=feed.feed_id, catalog=feed))
    # A site whose feed name another site shares is told apart by its town.
    shared = shared_names([site.catalog for site in sites if site.catalog])
    sites = [
        site.model_copy(update={"locality": locality(site.catalog, shared)})
        if site.catalog and not site.title
        else site
        for site in sites
    ]

    counts: dict[str, int] = dict.fromkeys(aliases, 1)
    for site in sites:
        counts[site.slug] = counts.get(site.slug, 0) + 1
    clash = sorted(slug for slug, n in counts.items() if n > 1)
    if clash:
        raise ValueError(f"slugs taken twice: {', '.join(clash)}")
    return with_overlaps(sites, feeds, slugs), slugs, aliases


def feed_sites(
    config: Config, feeds_doc: dict[str, Any], slugs: dict[str, str], sites: list[Site]
) -> list[Site]:
    """A site for each catalog feed with a slug and no site in `sites`, to
    publish its feed page only: the defaults with its country's options, not
    indexed outside `index_countries`."""
    feeds = parse_feeds(feeds_doc)
    built = {site.feed for site in sites if site.feed}
    taken = {site.slug for site in sites}
    defaults = config.defaults.model_dump()
    index_countries = config.catalog.index_countries if config.catalog else ()
    pages = []
    for feed_id, slug in sorted(slugs.items(), key=lambda item: item[1]):
        feed = feeds.get(feed_id)
        if feed is None or feed_id in built or slug in taken:
            continue
        options = defaults | country_options(feed)
        if index_countries and feed.country_code not in index_countries:
            options["index"] = False
        pages.append(Site(**options, slug=slug, feed=feed_id, catalog=feed))
    return with_overlaps(pages, feeds, slugs)


def redirects(
    slugs: dict[str, str], aliases: dict[str, str], live: set[str]
) -> dict[str, str]:
    """{old slug: current slug} for each alias whose feed has a live site."""
    return {
        old: slugs[feed_id]
        for old, feed_id in aliases.items()
        if slugs.get(feed_id) in live
    }


def shard_of(slug: str, shards: int = SHARDS) -> int:
    """A stable shard for the slug."""
    return int.from_bytes(hashlib.sha256(slug.encode()).digest()[:4]) % shards
