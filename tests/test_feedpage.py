from datetime import date

from gtfs_zone_timetable_sites.build import build_feed_page
from gtfs_zone_timetable_sites.config import (
    CatalogFeed,
    OverlapCounts,
    OverlapLink,
    SharedAgency,
    Site,
)
from gtfs_zone_timetable_sites.data.writer import feed_indexable
from gtfs_zone_timetable_sites.feedpage import (
    AgencyCard,
    check_text,
    dataset,
    editor_url,
    feed_view,
    overlap_lines,
    overlaps_view,
    route_overlaps,
    share,
    viewer_url,
)

TODAY = date(2026, 11, 15)


def row(row_id, catalog="transitland", kind="static", check=None, **fields):
    return {
        "rowId": row_id,
        "kind": kind,
        "feedId": row_id.split(":")[1],
        "name": "Metro",
        "catalog": catalog,
        "check": check,
    } | fields


def metro(**fields):
    return CatalogFeed.model_validate(
        {
            "feedId": "f-0000000001",
            "name": "Metro",
            "subtitle": "Buses",
            "state": "partial",
            "since": "2026-09-23T13:56:17+00:00",
            "roleState": {"scheduled": "up", "vehicles": "down"},
            "urls": {
                "scheduled": ["https://x/g.zip"],
                "vehicles": ["https://x/vp.pb"],
            },
            "content": {
                "state": "ok",
                "checked": "2026-11-14",
                "serviceStart": "2026-01-01",
                "serviceEnd": "2026-12-31",
                "routes": 12,
                "stops": 1234,
                "trips": 5000,
            },
            "staticBytes": 22_280_410,
            "licenses": ["https://x/license"],
            "country": "United States",
            "subdivision": "Ohio",
            "rows": [
                row(
                    "tl:f-metro:static",
                    scheduledUrl="https://x/g.zip",
                    check={"state": "up", "code": 200, "since": "2026-09-23T00:00:00"},
                ),
                row(
                    "md:mdb-1:rt",
                    "mobilitydatabase",
                    "rt",
                    vehiclesUrl="https://x/vp.pb",
                    check={"state": "down", "error": "dns", "never_up": True},
                ),
            ],
        }
        | fields
    )


def test_feed_view_reads_state_urls_checks_and_rows():
    view = feed_view(metro(), "en")
    assert view.state_text == "Partial since Sep 23, 2026"
    assert view.kinds == "GTFS and GTFS Realtime"
    scheduled, vehicles = view.roles
    assert scheduled.urls[0].check == "Up since Sep 23, 2026 (HTTP 200)"
    assert vehicles.badge == "Vehicle positions" and vehicles.state == "down"
    assert vehicles.urls[0].check == "Never reached (DNS lookup failed)"
    facts = dict(view.facts)
    assert facts["Contents"] == "12 routes, 1,234 stops, 5,000 trips"
    assert facts["Last download"] == "a valid GTFS zip, checked Nov 14, 2026"
    assert facts["Schedule size"] == "22.3 MB"
    assert [r.href for r in view.rows] == [
        "https://www.transit.land/feeds/f-metro",
        "https://mobilitydatabase.org/feeds/gtfs_rt/mdb-1",
    ]
    assert [c.name for c in view.credits] == ["Transitland Atlas", "Mobility Database"]


def test_transitous_row_links_its_region_file_and_is_credited():
    rows = [
        row("transitous:de/VBB:static", "transitous", scheduledUrl="https://x/g.zip")
    ]
    view = feed_view(metro(rows=rows), "en")
    assert [r.href for r in view.rows] == [
        "https://github.com/public-transport/transitous/blob/main/feeds/de.json"
    ]
    assert [c.name for c in view.credits] == ["Transitous"]


def test_feed_view_in_french():
    view = feed_view(metro(), "fr")
    assert view.state_text == "Partiel depuis le 23 sept. 2026"
    contents = dict(view.facts)["Contenu"]
    assert contents == "12 lignes, 1\u202f234 arrêts, 5\u202f000 courses"


def test_check_text_without_a_check_or_with_a_key():
    assert check_text(None, False, "en") == "Not checked yet"
    assert check_text(None, True, "en") == "Needs an API key, not checked"


def test_app_links():
    feed = metro()
    assert editor_url(feed) == "https://edit.gtfs.zone/#load=https%3A%2F%2Fx%2Fg.zip"
    assert viewer_url(feed) == (
        "https://viz.rt.gtfs.zone/#scheduled=https%3A%2F%2Fx%2Fg.zip"
        "&rt_vp=https%3A%2F%2Fx%2Fvp.pb"
    )
    assert viewer_url(metro(urls={"scheduled": ["https://x/g.zip"]})) == ""


def test_no_site_reason():
    assert feed_view(metro(content={"state": "memory"}), "en").reason == (
        "No timetables: the last download was too large to process."
    )
    rt_only = metro(urls={"vehicles": ["https://x/vp.pb"]}, content={})
    assert "realtime only" in feed_view(rt_only, "en").reason


def test_dataset_lists_downloads():
    doc = dataset(metro(), "https://sites.gtfs.zone/metro/", "d")
    assert [d["contentUrl"] for d in doc["distribution"]] == [
        "https://x/g.zip",
        "https://x/vp.pb",
    ]
    assert doc["temporalCoverage"] == "2026-01-01/2026-12-31"
    assert doc["spatialCoverage"]["name"] == "Ohio, United States"


def test_build_feed_page():
    site = Site(slug="metro", feed="f-0000000001", catalog=metro())
    files = build_feed_page(site, TODAY)
    page = files["index.html"].decode()
    assert "<h1" in page and "Metro" in page and "Buses, Ohio, United States" in page
    assert "https://x/vp.pb" in page and "Never reached" in page
    assert '"@type":"Dataset"' in page.replace(" ", "")
    assert 'name="robots"' not in page
    assert '"feed_only": true' in files["site.json"].decode()


def test_feed_page_noindex_when_long_down_or_not_indexed():
    down = metro(state="down", since="2026-01-01T00:00:00+00:00")
    assert not feed_indexable(Site(slug="m", feed="f-0000000001", catalog=down), TODAY)
    unindexed = Site(slug="m", feed="f-0000000001", catalog=metro(), index=False)
    assert not feed_indexable(unindexed, TODAY)
    page = build_feed_page(unindexed, TODAY)["index.html"]
    assert b'<meta name="robots" content="noindex">' in page


def test_site_index_has_the_feed_card():
    from conftest import fixture_zip

    from gtfs_zone_timetable_sites.build import build_site

    site = Site(slug="metro", feed="f-0000000001", catalog=metro())
    page = build_site(fixture_zip("overnight"), site, date(2026, 10, 5))["index.html"]
    assert b'id="feed"' in page and b"https://x/vp.pb" in page


def counts(here, there):
    """OverlapCounts from (segments, found, stops, found) per side."""
    keys = ("segments", "segmentsFound", "stops", "stopsFound")
    return OverlapCounts.model_validate(
        {
            "here": dict(zip(keys, here, strict=True)),
            "there": dict(zip(keys, there, strict=True)),
        }
    )


def link(name, kind="shares", agencies=("A",), slug=None, **fields):
    shared = tuple(
        agency if isinstance(agency, SharedAgency) else SharedAgency(name=agency)
        for agency in agencies
    )
    return OverlapLink(kind=kind, agencies=shared, name=name, slug=slug, **fields)


def test_overlaps_view_hatnote_by_kind():
    view = overlaps_view(
        (
            link("b", "contains", slug="b"),
            link("Z", "containedIn"),
            link("a", "shares", ("A", "B")),
            link("c", "shares"),
            link("d", "later"),
        ),
        "en",
        TODAY,
    )
    assert [o.name for o in view.part_of] == ["Z"]
    assert [o.name for o in view.holds] == ["b"]
    assert view.shares_text == "Lists agencies also listed in 2 other feeds"
    assert overlaps_view((), "en", TODAY) is None


def test_overlaps_view_groups_by_agency_with_the_feeds_agencies_first():
    view = overlaps_view(
        (
            link("x", agencies=("Bus Co", "Rail Co")),
            link("y", agencies=("Ferry",)),
            link("z", agencies=("bus co.",)),
        ),
        "en",
        TODAY,
        [AgencyCard("Rail Co", "https://rail.example"), AgencyCard("Bus Co")],
    )
    assert [(g.agency, g.anchor) for g in view.groups] == [
        (AgencyCard("Rail Co", "https://rail.example"), "overlaps-rail-co"),
        (AgencyCard("Bus Co"), "overlaps-bus-co"),
        (AgencyCard("Ferry"), "overlaps-ferry"),
    ]
    assert [[r.link.name for r in g.rows] for g in view.groups] == [
        ["x"],
        ["x", "z"],
        ["y"],
    ]


def test_overlap_rows_give_the_counts_of_both_feeds_most_in_both_first():
    scored = SharedAgency(
        name="A", score=0.92, counts=counts((230, 212, 151, 140), (1400, 215, 900, 141))
    )
    view = overlaps_view(
        (
            link(
                "Big",
                agencies=(scored,),
                slug="big",
                place="Hyannis, Massachusetts",
                agency_count=3,
                content={
                    "state": "ok",
                    "routes": 14,
                    "serviceStart": "2026-01-05",
                    "serviceEnd": "2026-12-31",
                },
            ),
            link("Bare", agency_count=1),
            link("Half", agencies=(SharedAgency(name="A", score=0.5),)),
        ),
        "en",
        TODAY,
        [AgencyCard("A")],
        agency_count=1,
    )
    (group,) = view.groups
    assert [r.link.name for r in group.rows] == ["Big", "Half", "Bare"]
    big, half, bare = group.rows
    assert big.lines == (
        "Agencies in both: this feed's only one, 1 of its 3",
        "Segments in both: 212 of this feed's 230 (92%), 215 of its 1,400 (15%)",
        "Stops in both: 140 of this feed's 151 (92%), 141 of its 900 (15%)",
    )
    assert big.row["status"] == "ok" and big.row["linked"]
    assert big.row["href"] == "big/"
    assert big.row["source"] == "Hyannis, Massachusetts"
    assert big.row["routes"] == 14 and big.row["dates"]
    assert half.lines == ("Segments in both: 50% of the smaller feed's",)
    assert bare.lines == (
        "Agencies in both: the only one in each feed",
        "Service not compared: only the agency name matches",
    )
    assert bare.row["status"] == "unavailable" and not bare.row["linked"]


def test_overlap_agencies_say_only_one_for_a_single_agency_side():
    def agencies(here, there):
        shared = link("x", agencies=("A", "B")[: min(here, there)], agency_count=there)
        return overlap_lines(shared, shared.agencies[0], here, "en")[0]

    assert agencies(2, 3) == "Agencies in both: 2 of this feed's 2, 2 of its 3"
    assert agencies(2, 1) == "Agencies in both: 1 of this feed's 2, its only one"
    assert agencies(1, 3) == "Agencies in both: this feed's only one, 1 of its 3"
    assert agencies(1, 1) == "Agencies in both: the only one in each feed"


def test_overlap_shares_round_down_and_keep_a_decimal_below_one_percent():
    assert share(229, 230, "en") == "99%"
    assert share(230, 230, "en") == "100%"
    assert share(3, 1000, "en") == "0.3%"
    assert share(0, 10, "en") == "0%"
    assert share(0, 0, "en") == "0%"


def test_route_overlaps_match_the_routes_agency():
    links = (link("x", agencies=("DB  AG", "SBB")), link("y", agencies=("SBB",)))
    assert route_overlaps(links, ("DB AG",)) == (
        ("DB AG", "overlaps-db-ag", (links[0],)),
    )
    assert route_overlaps(links, ("Other",)) == ()


def test_feed_page_shows_overlaps():
    site = Site(
        slug="metro",
        feed="f-0000000001",
        catalog=metro(),
        overlaps=(link("Region", "containedIn", slug="region"),),
    )
    page = build_feed_page(site, TODAY)["index.html"].decode()
    assert (
        "Every agency here is also listed in: "
        '<a class="link" href="../region/">Region</a>.' in page
    )
    assert 'id="overlaps"' in page
    assert 'id="overlaps-a"' in page
    assert 'opacity-70" href="../region/">' in page
    assert "Service not compared: only the agency name matches" in page
