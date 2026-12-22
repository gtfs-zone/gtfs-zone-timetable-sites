"""Pydantic models for sites.yaml: defaults plus per-site overrides."""

import os
from typing import Annotated, Any, Literal, Self

import yaml
from gtfs_zone_feed_fetch.languages import normalize
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

MapKind = Literal["maplibre", "none"]
# A language code, normalized as `languages.normalize` does (`fr-CA` -> `fr`).
Language = Annotated[str, AfterValidator(normalize)]
TimeFormat = Literal["12h", "24h"]

DATA_URL = "https://data.gtfs.zone"
BASE_URL = "https://globe.gtfs.zone"
# The site data bucket's public origin, for links in run metadata.
BUCKET_URL = os.environ.get("SITES_BUCKET_URL", BASE_URL)
FEEDS_URL = f"{DATA_URL}/feeds.json"
# Every catalog row, and each row's last endpoint check.
SOURCES_URL = f"{DATA_URL}/sources.json"
STATUS_URL = f"{DATA_URL}/status.json"
# Every feed in the short form pickers search, read by the root search.
SEARCH_URL = f"{DATA_URL}/search.json"
# Per catalog counts, overlap and joins, read by the sources page.
SOURCE_STATS_URL = f"{DATA_URL}/source-stats.json"
USER_AGENT = "gtfs-zone-timetable-sites (+https://globe.gtfs.zone)"

# Parallel puts per site. Each put is a round trip to the object store, so a
# site with thousands of changed pages is bound by latency, not bandwidth.
# Kept low: sites publish from build workers capped in address space, and
# every thread reserves its own stack and malloc arena there.
UPLOAD_WORKERS = 8
# Parallel puts for the root pages, from the uncapped step process.
ROOT_UPLOAD_WORKERS = 32
# Processes drawing the globe's lines; the densest block (Paris) peaks near
# 650 MB in one.
GLOBE_WORKERS = 4

SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
FEED_PATTERN = r"^f-[0-9a-f]{10}$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Options(Strict):
    map: MapKind = "maplibre"
    horizon_days: int = Field(28, gt=0, le=366)
    time_format: TimeFormat = "12h"
    # The site's default language; unset, the feed's (`feed_languages`).
    locale: Language | None = None
    # Whether search engines may index the site's pages.
    index: bool = True


class RouteFilter(Strict):
    """Include by route_type or route_id (empty means all), then exclude."""

    route_types: tuple[int, ...] = ()
    route_ids: tuple[str, ...] = ()
    exclude_route_types: tuple[int, ...] = ()
    exclude_route_ids: tuple[str, ...] = ()

    def accepts(self, route_id: str, route_type: int) -> bool:
        if self.route_types and route_type not in self.route_types:
            return False
        if self.route_ids and route_id not in self.route_ids:
            return False
        return (
            route_type not in self.exclude_route_types
            and route_id not in self.exclude_route_ids
        )


class Check(BaseModel):
    """A row's last endpoint check, as feed-catalog's status.json has it."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    state: str = "unknown"
    code: int | None = None
    # dns, refused, timeout, http_4xx, ... when the check failed.
    error: str | None = None
    # Where the URL redirected to, when that differs from the URL.
    final_url: str | None = None
    since: str | None = None
    never_up: bool = False


# sources.json keys of a row's URLs, by role.
ROW_URL_KEYS = {
    "scheduled": "scheduledUrl",
    "vehicles": "vehiclesUrl",
    "trip_updates": "tripUpdatesUrl",
    "alerts": "alertsUrl",
    "realtime": "realtimeUrl",
}


class CatalogRow(BaseModel):
    """One sources.json row of a feed, with its last check."""

    model_config = ConfigDict(extra="ignore", frozen=True, populate_by_name=True)

    row_id: str = Field(alias="rowId")
    # static or rt.
    kind: str = "static"
    # The row's id in its catalog.
    feed_id: str = Field("", alias="feedId")
    name: str = ""
    operator_name: str = ""
    # transitland, mobilitydatabase, ntd or transitous.
    catalog: str = ""
    license_url: str | None = None
    # role to URL.
    urls: dict[str, str] = {}
    # The catalog's authentication type (an int in the Mobility Database).
    auth: int | str | None = None
    check: Check | None = None

    @model_validator(mode="before")
    @classmethod
    def row_urls(cls, data: object) -> object:
        """The role URLs from sources.json's `<role>Url` keys."""
        if isinstance(data, dict) and "urls" not in data:
            urls = {
                role: data[key] for role, key in ROW_URL_KEYS.items() if key in data
            }
            return data | {"urls": urls}
        return data


class OverlapSide(BaseModel):
    """One feed's fingerprint of a shared agency against the other feed's:
    its segments (a trip going from one stop to the next) and stops, and how
    many of each are within one 150 m cell of one in the other feed."""

    model_config = ConfigDict(extra="ignore", frozen=True, populate_by_name=True)

    segments: int
    segments_found: int = Field(alias="segmentsFound")
    stops: int
    stops_found: int = Field(alias="stopsFound")


class OverlapCounts(BaseModel):
    """A shared agency's side in this feed (`here`) and in the other."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    here: OverlapSide
    there: OverlapSide


class Overlap(BaseModel):
    """Another feed listing agencies of the same names, as feeds.json `overlaps`
    has it: `contains` when this feed has all of the other's agencies,
    `containedIn` when the other has all of this one's, else `shares`."""

    model_config = ConfigDict(extra="ignore", frozen=True, populate_by_name=True)

    feed_id: str = Field(alias="feedId")
    kind: str = "shares"
    # The shared agencies, named as this feed names them.
    agencies: tuple[str, ...] = ()
    # Per agency, its fingerprint edge containment and side counts; None when
    # unscored, empty when no agency was scored.
    scores: tuple[float | None, ...] = ()
    counts: tuple[OverlapCounts | None, ...] = ()


class CatalogFeed(BaseModel):
    """One entry of feeds.json, as feed-catalog's `artifacts.feed_entry` writes it."""

    model_config = ConfigDict(extra="ignore", frozen=True, populate_by_name=True)

    feed_id: str = Field(alias="feedId")
    name: str
    members: tuple[str, ...] = ()
    # role (scheduled, trip_updates, vehicles, alerts) to URLs, best first.
    urls: dict[str, tuple[str, ...]] = {}
    role_state: dict[str, str] = Field({}, alias="roleState")
    state: str = "unknown"
    country: str | None = None
    country_code: str | None = None
    subdivision: str | None = None
    municipality: str | None = None
    # What sets the feed apart from others of the same name, like its network.
    subtitle: str | None = None
    static_bytes: int | None = Field(None, alias="staticBytes")
    last_modified: str | None = Field(None, alias="lastModified")
    # The members' license URLs and Transitland / Mobility Database pages.
    licenses: tuple[str, ...] = ()
    catalog_links: tuple[str, ...] = Field((), alias="catalogLinks")
    # Roles whose URLs need an API key, and so are never checked.
    auth: tuple[str, ...] = ()
    # When the feed reached its state, and whether a down feed was ever up.
    since: str | None = None
    never_up: bool = Field(False, alias="neverUp")
    # The schedule's last download by timetable-sites, as feeds.json compacts it.
    content: dict[str, Any] = {}
    # The member rows, when sources.json was read with feeds.json.
    rows: tuple[CatalogRow, ...] = ()
    agencies: tuple[str, ...] = ()
    agency_count: int = Field(0, alias="agencyCount")
    overlaps: tuple[Overlap, ...] = ()


def with_rows(
    feeds_doc: dict[str, Any],
    sources_doc: dict[str, Any] | None,
    status_doc: dict[str, Any] | None,
) -> dict[str, Any]:
    """feeds.json with each feed's member rows from sources.json, each with
    its check from status.json, as `rows`."""
    if not sources_doc:
        return feeds_doc
    rows = {row["rowId"]: row for row in sources_doc.get("sources", [])}
    checks = (status_doc or {}).get("sources", {})
    feeds = [
        feed
        | {
            "rows": [
                rows[member] | {"check": checks.get(member)}
                for member in feed.get("members", [])
                if member in rows
            ]
        }
        for feed in feeds_doc.get("feeds", [])
    ]
    return feeds_doc | {"feeds": feeds}


def parse_feeds(feeds_doc: dict[str, Any]) -> dict[str, CatalogFeed]:
    """feeds.json to {feed id: feed}."""
    feeds = (CatalogFeed.model_validate(e) for e in feeds_doc.get("feeds", []))
    return {feed.feed_id: feed for feed in feeds}


class SharedAgency(Strict):
    """An agency both feeds of an overlap list, named as this feed names it,
    with its score and counts when it was scored."""

    name: str
    score: float | None = None
    counts: OverlapCounts | None = None


class OverlapLink(Strict):
    """An overlap with the other feed's name, place, slug (None when it has no
    page), agency count and last download."""

    kind: str
    agencies: tuple[SharedAgency, ...]
    name: str
    place: str = ""
    slug: str | None = None
    agency_count: int = 0
    content: dict[str, Any] = {}

    def names(self) -> tuple[str, ...]:
        return tuple(agency.name for agency in self.agencies)


class Site(Options):
    """One site with its options fully resolved against the defaults."""

    slug: str = Field(pattern=SLUG_PATTERN)
    feed: str | None = Field(None, pattern=FEED_PATTERN)
    url: str | None = None
    title: str | None = None
    license_url: str | None = None
    routes: RouteFilter = RouteFilter()
    # The feed's catalog entry, when it is in feeds.json.
    catalog: CatalogFeed | None = None
    # The town that sets the site apart from others with the same feed name.
    locality: str | None = None
    # The catalog feed's overlaps, resolved to the other feeds' pages.
    overlaps: tuple[OverlapLink, ...] = ()

    def licenses(self) -> tuple[str, ...]:
        """The configured license URL, else the catalog's."""
        if self.license_url:
            return (self.license_url,)
        return self.catalog.licenses if self.catalog else ()

    def realtime_url(self, role: str) -> str | None:
        """The catalog's best URL for a realtime role (vehicles, trip_updates),
        when its check is up."""
        if self.catalog is None or self.catalog.role_state.get(role) != "up":
            return None
        urls = self.catalog.urls.get(role)
        return urls[0] if urls else None

    def vehicles_url(self) -> str | None:
        return self.realtime_url("vehicles")

    def trip_updates_url(self) -> str | None:
        return self.realtime_url("trip_updates")

    def download_url(self) -> str:
        """The direct URL, else the catalog's best scheduled URL."""
        if self.url is not None:
            return self.url
        if self.catalog is None:
            raise LookupError(f"feed {self.feed} not in feeds.json")
        urls = self.catalog.urls.get("scheduled")
        if not urls:
            raise LookupError(f"feed {self.feed} has no scheduled URL")
        return urls[0]


class SiteEntry(Options):
    """One `sites:` entry. A catalog feed may leave its slug to be assigned."""

    slug: str | None = Field(None, pattern=SLUG_PATTERN)
    feed: str | None = Field(None, pattern=FEED_PATTERN)
    url: str | None = None
    title: str | None = None
    license_url: str | None = None
    routes: RouteFilter = RouteFilter()

    @model_validator(mode="after")
    def one_source(self) -> Self:
        name = self.slug or self.feed or self.url
        if (self.feed is None) == (self.url is None):
            raise ValueError(f"site {name!r} needs exactly one of feed or url")
        if self.url is not None and self.slug is None:
            raise ValueError(f"site {name!r} with a url needs a slug")
        return self

    def resolve(self, slug: str, catalog: CatalogFeed | None) -> Site:
        return Site(**self.model_dump(exclude={"slug"}), slug=slug, catalog=catalog)


class CatalogFilter(Strict):
    """Which feeds.json feeds become sites, beyond those in `sites:`. Only
    feeds whose schedule is up are taken."""

    countries: tuple[str, ...] = ()
    exclude_countries: tuple[str, ...] = ()
    # Skip feeds without a country code.
    require_country: bool = False
    max_bytes: int | None = Field(None, gt=0)
    exclude: tuple[str, ...] = ()


class Config(Strict):
    defaults: Options = Options()
    catalog: CatalogFilter | None = None
    sites: tuple[SiteEntry, ...] = ()

    @model_validator(mode="before")
    @classmethod
    def apply_defaults(cls, data: object) -> object:
        """Fill each site's unset options from `defaults`."""
        if not isinstance(data, dict):
            return data
        defaults = data.get("defaults") or {}
        if not isinstance(defaults, dict):
            return data
        sites = data.get("sites") or []
        merged = [defaults | site if isinstance(site, dict) else site for site in sites]
        return data | {"sites": merged}

    @model_validator(mode="after")
    def unique_entries(self) -> Self:
        for field in ("slug", "feed"):
            values = [getattr(s, field) for s in self.sites if getattr(s, field)]
            dupes = sorted({v for v in values if values.count(v) > 1})
            if dupes:
                raise ValueError(f"duplicate site {field}s: {', '.join(dupes)}")
        return self

    def entry(self, slug: str) -> SiteEntry:
        for site in self.sites:
            if site.slug == slug:
                return site
        raise KeyError(f"no site {slug!r} in config")


def load_config(text: str) -> Config:
    return Config.model_validate(yaml.safe_load(text) or {})
