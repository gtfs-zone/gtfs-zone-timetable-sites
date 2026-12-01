from pathlib import Path

import pytest

from gtfs_zone_timetable_sites.catalog import (
    SHARDS,
    assign_slugs,
    base_slug,
    country_options,
    feed_sites,
    locality,
    redirects,
    resolve_sites,
    shard_of,
    shared_names,
    slugify,
)
from gtfs_zone_timetable_sites.config import (
    CatalogFeed,
    RouteFilter,
    load_config,
    parse_feeds,
    with_rows,
)

REPO_CONFIG = Path(__file__).parent.parent / "sites.yaml"


def feed(feed_id, name="Bus", **fields):
    return {
        "feedId": feed_id,
        "name": name,
        "urls": {"scheduled": [f"https://x/{feed_id}.zip"]},
        "roleState": {"scheduled": "up"},
        "country_code": "US",
        "staticBytes": 1000,
    } | fields


def catalog_feed(feed_id, name, **fields):
    return CatalogFeed(feedId=feed_id, name=name, **fields)


def test_slugify():
    assert slugify("L'Inter des Laurentides") == "l-inter-des-laurentides"
    assert slugify("Société de transport") == "societe-de-transport"
    assert slugify("Ужгородська міська рада") == "uzhgorodska-miska-rada"
    assert slugify("Αθήνα") == "athina"
    assert slugify("서울") == "seoul"
    assert slugify("北京") == "beijing"
    # Kanji read as Japanese for a JP feed, and kana anywhere.
    assert slugify("静岡市", "JP") == "shizuokashi"
    # Long vowels written short.
    assert slugify("東京都", "JP") == "tokyoto"
    assert slugify("さいたま市") == "saitama-shi"
    assert slugify("!!!") == "feed"
    assert base_slug(catalog_feed("f-0000000001", "!!!")) == "f-0000000001"
    assert base_slug(catalog_feed("f-0000000002", "Countries")) == "f-0000000002"
    assert base_slug(catalog_feed("f-0000000003", "Lang")) == "f-0000000003"


def test_slugify_cuts_at_a_word_boundary():
    name = "Syndicat mixte des transports collectifs de la region de Grenoble"
    slug = slugify(name)
    assert slug == "syndicat-mixte-des-transports-collectifs-de-la-region-de"
    assert len(slugify("x" * 80)) == 60


def test_assign_slugs_pins_and_suffixes():
    feeds = [
        catalog_feed("f-0000000003", "Metro"),
        catalog_feed("f-0000000001", "Metro"),
        catalog_feed("f-0000000002", "Metro Transit"),
    ]
    slugs = assign_slugs(feeds, {"f-0000000002": "mt"}, {"metro"})
    # Pinned kept; new ones by feed id, past slugs already taken.
    assert slugs == {
        "f-0000000001": "metro-2",
        "f-0000000002": "mt",
        "f-0000000003": "metro-3",
    }


def test_assign_slugs_names_a_shared_name_by_place():
    feeds = [
        catalog_feed("f-0000000001", "BC Transit", municipality="Victoria"),
        catalog_feed("f-0000000002", "BC Transit", municipality="Kelowna"),
        catalog_feed("f-0000000003", "BC Transit", subdivision="British Columbia"),
        catalog_feed("f-0000000004", "BC Transit"),
        catalog_feed("f-0000000005", "BC Transit", municipality="Victoria"),
        catalog_feed("f-0000000006", "Guelph Transit", municipality="Guelph"),
        catalog_feed("f-0000000007", "Guelph Transit", municipality="Guelph"),
        catalog_feed("f-0000000008", "Zenbus", municipality="Sète"),
        catalog_feed(
            "f-0000000009", "MTA", subtitle="Manhattan Bus", municipality="Brooklyn"
        ),
        catalog_feed("f-000000000a", "MTA", municipality="Brooklyn"),
    ]
    slugs = assign_slugs(feeds, {"f-0000000008": "zenbus"}, set())
    assert slugs == {
        "f-0000000001": "bc-transit-victoria",
        "f-0000000002": "bc-transit-kelowna",
        "f-0000000003": "bc-transit-british-columbia",
        "f-0000000004": "bc-transit",
        "f-0000000005": "bc-transit-victoria-2",
        # The name already holds the place.
        "f-0000000006": "guelph-transit",
        "f-0000000007": "guelph-transit-2",
        "f-0000000008": "zenbus",
        # The subtitle first.
        "f-0000000009": "mta-manhattan-bus",
        "f-000000000a": "mta-brooklyn",
    }


def test_assign_slugs_takes_the_place_once_a_name_is_shared():
    feeds = [
        catalog_feed("f-0000000001", "Zenbus", municipality="Sète"),
        catalog_feed("f-0000000002", "Zenbus", municipality="Meudon"),
    ]
    slugs = assign_slugs(feeds, {"f-0000000001": "zenbus"}, set())
    assert slugs["f-0000000002"] == "zenbus-meudon"


def test_locality_tells_shared_names_apart():
    quesnel = catalog_feed("f-0000000001", "BCTransit", municipality="Quesnel")
    merritt = catalog_feed("f-0000000002", "BCTransit", municipality=" Merritt ")
    guelph = catalog_feed("f-0000000003", "Guelph Transit", municipality="Guelph")
    guelph_2 = catalog_feed("f-0000000004", "Guelph Transit", municipality="Guelph")
    bare = catalog_feed("f-0000000005", "BCTransit")
    alone = catalog_feed("f-0000000006", "TriMet", municipality="Portland")
    shared = shared_names([quesnel, merritt, guelph, guelph_2, bare, alone])
    assert shared == {"bctransit", "guelph-transit"}
    assert locality(quesnel, shared) == "Quesnel"
    assert locality(merritt, shared) == "Merritt"
    # The name already holds the town.
    assert locality(guelph, shared) is None
    assert locality(bare, shared) is None
    # A name no other feed has.
    assert locality(alone, shared) is None


def test_resolve_sites_sets_the_locality_of_shared_names():
    config = load_config(
        """
catalog: {countries: [CA]}
sites:
  - {feed: f-0000000003, title: Merritt Transit}
"""
    )
    doc = {
        "feeds": [
            feed(
                "f-0000000001", "BCTransit", country_code="CA", municipality="Quesnel"
            ),
            feed(
                "f-0000000002", "BCTransit", country_code="CA", municipality="Kamloops"
            ),
            feed(
                "f-0000000003", "BCTransit", country_code="CA", municipality="Merritt"
            ),
            feed(
                "f-0000000004",
                "Edmonton Transit",
                country_code="CA",
                municipality="Edmonton",
            ),
        ]
    }
    sites, _, _ = resolve_sites(config, doc, {})
    by_feed = {site.feed: site for site in sites}
    assert by_feed["f-0000000001"].locality == "Quesnel"
    assert by_feed["f-0000000002"].locality == "Kamloops"
    # A configured title stands as given.
    assert by_feed["f-0000000003"].locality is None
    assert by_feed["f-0000000004"].locality is None


def test_assign_slugs_never_reuses_a_dropped_feeds_slug():
    slugs = assign_slugs(
        [catalog_feed("f-0000000002", "Metro")], {"f-0000000001": "metro"}, set()
    )
    assert slugs["f-0000000002"] == "metro-2"
    assert slugs["f-0000000001"] == "metro"


def test_resolve_sites_filters_and_overrides():
    config = load_config(
        """
defaults: {time_format: 24h}
catalog: {countries: [US, CA], max_bytes: 5000, exclude: [f-000000000e]}
sites:
  - {feed: f-0000000001, title: Listed, time_format: 12h}
  - {slug: manual, feed: f-0000000002}
  - {slug: direct, url: "https://y/z.zip"}
  - {feed: f-00000000ff}
"""
    )
    doc = {
        "feeds": [
            feed("f-0000000001", "One", country_code="FR"),
            feed("f-0000000002", "Two"),
            feed("f-0000000003", "Three"),
            feed("f-0000000004", "Four", country_code="CA", staticBytes=None),
            feed("f-0000000005", "Too Big", staticBytes=6000),
            feed("f-0000000006", "Elsewhere", country_code="JP"),
            feed("f-0000000007", "Down", roleState={"scheduled": "down"}),
            feed("f-0000000008", "No schedule", urls={"vehicles": ["v"]}),
            feed("f-000000000e", "Excluded"),
        ]
    }
    sites, slugs, _ = resolve_sites(config, doc, {"f-0000000003": "three-pinned"})
    by_slug = {site.slug: site for site in sites}
    assert list(by_slug) == [
        "one",
        "manual",
        "direct",
        "f-00000000ff",
        "three-pinned",
        "four",
    ]
    # Listed feeds skip the filter and keep their options.
    assert by_slug["one"].title == "Listed"
    assert by_slug["one"].time_format == "12h"
    assert by_slug["one"].catalog.country_code == "FR"
    assert by_slug["manual"].catalog.name == "Two"
    assert by_slug["direct"].catalog is None
    # Not in feeds.json: listed without a catalog entry, fails on download.
    assert by_slug["f-00000000ff"].catalog is None
    # The country's time format over the defaults.
    assert by_slug["four"].time_format == "12h"
    assert by_slug["four"].download_url() == "https://x/f-0000000004.zip"
    # Feeds the filter skips get a slug too, for their feed page.
    assert slugs == {
        "f-0000000001": "one",
        "f-0000000003": "three-pinned",
        "f-0000000004": "four",
        "f-0000000005": "too-big",
        "f-0000000006": "elsewhere",
        "f-0000000007": "down",
        "f-0000000008": "no-schedule",
        "f-000000000e": "excluded",
        "f-00000000ff": "f-00000000ff",
    }
    pages = feed_sites(config, doc, slugs, sites)
    assert [page.slug for page in pages] == [
        "down",
        "elsewhere",
        "excluded",
        "no-schedule",
        "too-big",
    ]
    # Options from the country, as a catalog site has them.
    assert {page.slug: page.time_format for page in pages}["elsewhere"] == "24h"
    assert all(page.catalog for page in pages)


def test_resolve_sites_excludes_countries_and_feeds_without_one():
    config = load_config(
        "catalog: {exclude_countries: [JP], require_country: true}\n"
        "sites: [{feed: f-0000000004}]"
    )
    doc = {
        "feeds": [
            feed("f-0000000001", "Here"),
            feed("f-0000000002", "Elsewhere", country_code="JP"),
            feed("f-0000000003", "Nowhere", country_code=None),
            feed("f-0000000004", "Listed", country_code=None),
        ]
    }
    sites, _, _ = resolve_sites(config, doc, {})
    assert [site.slug for site in sites] == ["listed", "here"]


def test_resolve_sites_takes_options_from_the_country():
    config = load_config(
        """
defaults: {time_format: 12h}
catalog: {}
sites: [{feed: f-0000000003, time_format: 12h, locale: fr-FR}]
"""
    )
    doc = {
        "feeds": [
            feed("f-0000000001", "Paris", country_code="FR"),
            feed("f-0000000002", "Berlin", country_code="DE"),
            feed("f-0000000003", "Lyon", country_code="FR"),
        ]
    }
    sites, _, _ = resolve_sites(config, doc, {})
    options = {site.slug: (site.time_format, site.locale) for site in sites}
    # A listed feed keeps its own options; the others' language is the feed's.
    assert options == {
        "lyon": ("12h", "fr"),
        "paris": ("24h", None),
        "berlin": ("24h", None),
    }


def test_resolve_sites_indexes_only_index_countries():
    config = load_config(
        "catalog: {index_countries: [US]}\nsites: [{feed: f-0000000003}]"
    )
    doc = {
        "feeds": [
            feed("f-0000000001", "Here", country_code="US"),
            feed("f-0000000002", "Paris", country_code="FR"),
            feed("f-0000000003", "Lyon", country_code="FR"),
        ]
    }
    sites, _, _ = resolve_sites(config, doc, {})
    # A listed feed keeps its own option.
    assert {site.slug: site.index for site in sites} == {
        "lyon": True,
        "here": True,
        "paris": False,
    }


def test_feed_sites_index_only_index_countries():
    config = load_config("catalog: {index_countries: [US]}")
    doc = {
        "feeds": [
            feed("f-0000000001", "Here", roleState={"scheduled": "down"}),
            feed("f-0000000002", "Paris", country_code="FR", staticBytes=None),
            feed("f-0000000003", "Lyon", roleState={}),
        ]
    }
    doc["feeds"][1]["roleState"] = {"scheduled": "down"}
    sites, slugs, _ = resolve_sites(config, doc, {})
    assert sites == []
    pages = feed_sites(config, doc, slugs, sites)
    assert {page.slug: page.index for page in pages} == {
        "here": True,
        "lyon": True,
        "paris": False,
    }


def test_with_rows_attaches_member_rows_and_checks():
    doc = {"feeds": [feed("f-0000000001", members=["tl:a:static", "md:gone"])]}
    sources = {
        "sources": [
            {
                "rowId": "tl:a:static",
                "kind": "static",
                "feedId": "f-a",
                "name": "A",
                "catalog": "transitland",
                "scheduledUrl": "https://x/a.zip",
                "license_url": "https://lic",
            }
        ]
    }
    status = {"sources": {"tl:a:static": {"state": "down", "code": 404}}}
    feeds = parse_feeds(with_rows(doc, sources, status))
    (row,) = feeds["f-0000000001"].rows
    assert row.urls == {"scheduled": "https://x/a.zip"}
    assert row.check.code == 404
    assert row.license_url == "https://lic"
    # Without sources.json, feeds have no rows.
    assert parse_feeds(with_rows(doc, None, None))["f-0000000001"].rows == ()


@pytest.mark.parametrize(
    ("country", "subdivision", "expected"),
    [
        ("US", None, {"time_format": "12h"}),
        ("DE", None, {"time_format": "24h"}),
        ("FR", None, {"time_format": "24h"}),
        ("CA", "Quebec", {"time_format": "24h"}),
        ("CA", "Ontario", {"time_format": "12h"}),
        (None, None, {"time_format": "24h"}),
    ],
)
def test_country_options(country, subdivision, expected):
    entry = CatalogFeed(
        feedId="f-0000000001", name="Bus", country_code=country, subdivision=subdivision
    )
    assert country_options(entry) == expected


def test_resolve_sites_renames_a_pinned_feed_with_an_alias():
    config = load_config("catalog: {}\nsites: [{feed: f-0000000001, slug: metro-lyon}]")
    doc = {"feeds": [feed("f-0000000001", "Metro"), feed("f-0000000002", "Metro")]}
    sites, slugs, aliases = resolve_sites(config, doc, {"f-0000000001": "metro"})
    assert slugs == {"f-0000000001": "metro-lyon", "f-0000000002": "metro-2"}
    assert aliases == {"metro": "f-0000000001"}
    live = {site.slug for site in sites}
    assert redirects(slugs, aliases, live) == {"metro": "metro-lyon"}

    # Without the entry the rename stays; renamed back, the alias goes.
    _, slugs, kept = resolve_sites(load_config("catalog: {}"), doc, slugs, aliases)
    assert slugs["f-0000000001"] == "metro-lyon"
    assert kept == aliases
    back = load_config("catalog: {}\nsites: [{feed: f-0000000001, slug: metro}]")
    _, slugs, aliases = resolve_sites(back, doc, slugs, aliases)
    assert slugs["f-0000000001"] == "metro"
    assert aliases == {"metro-lyon": "f-0000000001"}


def test_resolve_sites_aliases_a_moved_feed_to_the_feed_it_joined():
    pinned = {"f-0000000001": "metro", "f-0000000002": "metro-transit"}
    doc = {"feeds": [feed("f-0000000002", "Metro Transit")]}
    moved = doc | {"moved": {"f-0000000001": "f-0000000002", "f-0000000009": "x"}}
    sites, slugs, aliases = resolve_sites(load_config("catalog: {}"), moved, pinned)
    assert slugs == pinned
    assert aliases == {"metro": "f-0000000002"}
    live = {site.slug for site in sites}
    assert redirects(slugs, aliases, live) == {"metro": "metro-transit"}

    # Not in moved: no alias. Back in feeds.json: the alias goes.
    assert resolve_sites(load_config("catalog: {}"), doc, pinned)[2] == {}
    back = {"feeds": [*doc["feeds"], feed("f-0000000001", "Metro")]}
    _, _, aliases = resolve_sites(load_config("catalog: {}"), back, slugs, aliases)
    assert aliases == {}


def test_resolve_sites_hands_a_moved_feeds_slug_to_a_new_feed():
    pinned = {
        "f-0000000001": "metro",
        "f-0000000003": "old-metro",
        "f-0000000004": "metro-bus",
    }
    old = {"old-metro": "f-0000000001", "tram": "f-0000000004"}
    doc = {
        "feeds": [feed("f-0000000002", "Metro Transit")],
        "moved": {
            "f-0000000001": "f-0000000002",
            "f-0000000003": "f-0000000002",
            "f-0000000004": "f-0000000002",
        },
    }
    sites, slugs, aliases = resolve_sites(load_config("catalog: {}"), doc, pinned, old)
    # The first slug that is not an alias passes on; the others become aliases.
    assert slugs == {
        "f-0000000002": "metro",
        "f-0000000003": "old-metro",
        "f-0000000004": "metro-bus",
    }
    assert aliases == {
        "old-metro": "f-0000000002",
        "tram": "f-0000000002",
        "metro-bus": "f-0000000002",
    }
    live = {site.slug for site in sites}
    assert live == {"metro"}
    assert redirects(slugs, aliases, live) == dict.fromkeys(aliases, "metro")

    # Stable on the next run.
    again = resolve_sites(load_config("catalog: {}"), doc, slugs, aliases)
    assert again[1:] == (slugs, aliases)


def test_resolve_sites_rejects_a_slug_taken_by_an_alias():
    config = load_config("sites: [{slug: metro, url: u}]")
    with pytest.raises(ValueError, match="metro"):
        resolve_sites(config, {"feeds": []}, {}, {"metro": "f-0000000001"})


def test_resolve_sites_without_catalog_takes_only_listed():
    config = load_config("sites: [{slug: a, url: u}]")
    sites, slugs, _ = resolve_sites(config, {"feeds": [feed("f-0000000001")]}, {})
    assert [site.slug for site in sites] == ["a"]
    assert slugs == {}


def test_resolve_sites_rejects_a_slug_taken_twice():
    config = load_config("catalog: {}\nsites: [{slug: bus, feed: f-0000000001}]")
    doc = {"feeds": [feed("f-0000000001"), feed("f-0000000002")]}
    with pytest.raises(ValueError, match="bus"):
        resolve_sites(config, doc, {"f-0000000002": "bus"})


def test_shard_of_is_stable_and_spread():
    assert shard_of("amtrak") == shard_of("amtrak")
    shards = {shard_of(f"site-{n}") for n in range(500)}
    assert shards == set(range(SHARDS))


def test_repo_config_takes_whole_feeds_from_the_catalog():
    config = load_config(REPO_CONFIG.read_text())
    doc = {
        "feeds": [
            feed("f-1f748c5476", "MBTA"),
            feed("f-2f033a022e", "Amtrak"),
            feed("f-ff2cfa2434", "Columbia County", country_code=None),
        ]
    }
    sites, _, _ = resolve_sites(config, doc, {})
    by_slug = {site.slug: site for site in sites}
    # No country code, so the catalog filter skips it.
    assert set(by_slug) == {"mbta", "amtrak"}
    assert all(site.time_format == "12h" for site in sites)
    assert all(site.routes == RouteFilter() for site in sites)


def test_repo_config_dev_feeds_are_valid():
    config = load_config(REPO_CONFIG.read_text())
    assert config.dev and len(set(config.dev)) == len(config.dev)


def test_resolve_sites_links_overlaps_to_the_other_feeds_slugs():
    config = load_config("catalog: {}")
    doc = {
        "feeds": [
            feed(
                "f-0000000001",
                "Metro",
                overlaps=[
                    {
                        "feedId": "f-0000000002",
                        "kind": "contains",
                        "agencies": ["A", "C"],
                        "scores": [0.5, None],
                        "counts": [
                            {
                                "here": {
                                    "segments": 4,
                                    "segmentsFound": 2,
                                    "stops": 5,
                                    "stopsFound": 3,
                                },
                                "there": {
                                    "segments": 2,
                                    "segmentsFound": 2,
                                    "stops": 3,
                                    "stopsFound": 3,
                                },
                            },
                            None,
                        ],
                    },
                    {"feedId": "f-0000000003", "kind": "shares", "agencies": ["B"]},
                ],
            ),
            feed(
                "f-0000000002",
                "Town Bus",
                subtitle="Weekdays",
                municipality="X",
                agencyCount=1,
                content={"routes": 3},
            ),
            feed(
                "f-0000000003",
                "Region",
                roleState={"scheduled": "down"},
                overlaps=[{"feedId": "f-0000000001", "agencies": ["B"]}],
            ),
        ]
    }
    sites, slugs, _ = resolve_sites(config, doc, {})
    metro = next(site for site in sites if site.slug == "metro")
    assert [
        (o.kind, o.names(), o.name, o.place, o.slug, o.agency_count, o.content)
        for o in metro.overlaps
    ] == [
        (
            "contains",
            ("A", "C"),
            "Town Bus",
            "Weekdays, X",
            "town-bus",
            1,
            {"routes": 3},
        ),
        ("shares", ("B",), "Region", "", "region", 0, {}),
    ]
    a, c = metro.overlaps[0].agencies
    assert (a.score, a.counts.here.segments_found, a.counts.there.stops) == (0.5, 2, 3)
    assert (c.score, c.counts) == (None, None)
    assert metro.overlaps[1].agencies[0].score is None
    assert next(s for s in sites if s.slug == "town-bus").overlaps == ()
    region = feed_sites(config, doc, slugs, sites)
    assert region[0].slug == "region"
    assert [(o.name, o.slug) for o in region[0].overlaps] == [("Metro", "metro")]


def test_overlaps_without_a_slug_stay_unlinked():
    config = load_config("sites: [{slug: metro, feed: f-0000000001}]")
    doc = {
        "feeds": [
            feed(
                "f-0000000001",
                overlaps=[{"feedId": "f-0000000002", "agencies": ["A"]}],
            ),
            feed("f-0000000002", "Other"),
        ]
    }
    (site,), _, _ = resolve_sites(config, doc, {})
    assert [(o.kind, o.name, o.slug) for o in site.overlaps] == [
        ("shares", "Other", None)
    ]
