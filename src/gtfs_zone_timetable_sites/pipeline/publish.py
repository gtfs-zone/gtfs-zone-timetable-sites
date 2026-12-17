"""Download a feed and what the site data publishing shares: the schedule
store, the content report entries and the failed list.

`slugs.json` pins each catalog feed's slug and `aliases.json` maps a renamed
site's old slugs to its feed id. Each site's route lines for the root globe,
`_lines/<slug>.geojsonl.gz`, are written by `site_data` (`data.py`); the daily
`routes.pmtiles` is tiled from all of them (`routes.py`). A feed that failed
for any reason is not downloaded again until its catalog HEAD facts or the
timetable-sites version change, or RETRY_DAYS pass.
"""

import json
import logging
import re
import tempfile
import zipfile
from collections.abc import Callable, Iterable
from contextlib import ExitStack
from datetime import date
from typing import TYPE_CHECKING, BinaryIO, Protocol

from gtfs_zone_feed_fetch.store import (
    INDEX_KEY,
    Stored,
    lookup,
    parse_index,
    stored_zip,
)

from gtfs_zone_timetable_sites.config import Site
from gtfs_zone_timetable_sites.data.root import UNUSABLE
from gtfs_zone_timetable_sites.data.routes import EmptyFeed
from gtfs_zone_timetable_sites.data.schema import data_path
from gtfs_zone_timetable_sites.facts import sniff
from gtfs_zone_timetable_sites.gtfs.reader import MissingFiles

if TYPE_CHECKING:
    import httpx

log = logging.getLogger(__name__)

SLUGS = "slugs.json"
ALIASES = "aliases.json"
# Each built site's route lines, `_lines/<slug>.geojsonl.gz`.
LINES_PREFIX = "_lines/"
# The root globe's tiles, rewritten daily from every site's lines.
ROUTES = data_path("routes.pmtiles")
# Outcomes that are the feed's fault, or that a retry alone with the whole
# memory cap could not fix; behind sites with these do not hold back the
# heartbeat.
BAD = UNUSABLE | {"memory"}
RETRY_DAYS = 7
DETAIL_LENGTH = 200
# httpx transport failures, by exception name.
TRANSPORT_ERRORS = frozenset(
    {
        "ConnectError",
        "ReadError",
        "WriteError",
        "RemoteProtocolError",
        "LocalProtocolError",
        "ProxyError",
        "UnsupportedProtocol",
        "TooManyRedirects",
    }
)
HTTP_STATUS = re.compile(r"'(\d{3}) ")


class FeedProblem(Exception):
    """A download that is not a usable GTFS zip, as "outcome: detail"."""

    def __init__(self, outcome: str, detail: str) -> None:
        super().__init__(f"{outcome}: {detail}")


# Below this share of the sites listed so far, a catalog is taken to be broken
# and no site is deleted.
PRUNE_RATIO = 0.8


class Store(Protocol):
    def list_keys(self, prefix: str = "") -> set[str]: ...
    def get(self, key: str) -> bytes | None: ...
    def put(self, key: str, body: bytes) -> None: ...
    def delete(self, keys: set[str]) -> None: ...


class ZipSource(Protocol):
    def open(self, key: str) -> BinaryIO | None: ...


def from_store(
    zips: ZipSource, stored: Stored | None, previous: dict | None
) -> tuple[BinaryIO | None, dict] | None:
    """The feed zip feed-catalog stored, streamed to a temporary file the
    caller closes, and its source; None for the body when `previous` names the
    same zip. None when the store has no zip for the feed."""
    key = stored_zip(stored)
    if not key:
        return None
    if previous and previous.get("sha256") == stored.sha256:
        return None, previous
    body = zips.open(key)
    if body is None:
        log.info("%s is in the index but not in the store", key)
        return None
    return body, {
        "url": stored.url,
        "etag": stored.etag or None,
        "last_modified": stored.last_modified or None,
        "sha256": stored.sha256,
    }


def stored_entries(zips: Store, sites: list[Site]) -> dict[str, Stored]:
    """Each site's entry in the schedule index, by slug, for the sites whose
    zip is in the store."""
    body = zips.get(INDEX_KEY)
    if not body:
        log.warning("%s missing; every feed is downloaded", INDEX_KEY)
        return {}
    index = parse_index(body)
    entries = {}
    for site in sites:
        url = site_url(site)
        entry = lookup(index, url) if url else None
        if stored_zip(entry):
            entries[site.slug] = entry
    return entries


def download(
    http: "httpx.Client", url: str, previous: dict | None
) -> tuple[BinaryIO | None, dict]:
    """The feed zip, streamed to a temporary file the caller closes, and its
    source headers; None when `previous` still matches."""
    headers = {}
    if previous and previous.get("url") == url:
        if previous.get("etag"):
            headers["If-None-Match"] = previous["etag"]
        if previous.get("last_modified"):
            headers["If-Modified-Since"] = previous["last_modified"]
    with http.stream("GET", url, headers=headers) as response:
        if response.status_code == 304:
            return None, previous or {}
        response.raise_for_status()
        # Closed here only when the download fails.
        with ExitStack() as stack:
            body = stack.enter_context(tempfile.TemporaryFile())
            for chunk in response.iter_bytes():
                body.write(chunk)
            stack.pop_all()
        body.seek(0)
        return body, {
            "url": url,
            "etag": response.headers.get("etag"),
            "last_modified": response.headers.get("last-modified"),
        }


def read_json(store: Store, key: str) -> dict | None:
    body = store.get(key)
    return json.loads(body) if body else None


def put_json(store: Store, key: str, value: object) -> None:
    store.put(key, json.dumps(value, indent=2, sort_keys=True).encode())


def checked[T](build: Callable[..., T], body: BinaryIO, *args: object) -> T:
    """`build(body, *args)` over a seekable zip file, with a body that is not
    a usable GTFS zip raised as a FeedProblem."""
    if not zipfile.is_zipfile(body):
        body.seek(0)
        raise FeedProblem("not_zip", sniff(body.read(512)))
    body.seek(0)
    try:
        return build(body, *args)
    except zipfile.BadZipFile as exc:
        raise FeedProblem("not_zip", str(exc)) from None
    except MissingFiles as exc:
        raise FeedProblem("missing_files", str(exc)) from None
    except EmptyFeed as exc:
        raise FeedProblem("empty", str(exc)) from None
    except (ValueError, KeyError, IndexError, UnicodeDecodeError) as exc:
        raise FeedProblem("parse_error", f"{type(exc).__name__}: {exc}") from None


def classify(error: str) -> tuple[str, str]:
    """(outcome, detail) of a worker's "ExceptionType: message" error."""
    name, _, message = error.partition(": ")
    if name == "FeedProblem":
        outcome, _, detail = message.partition(": ")
        return outcome, detail
    if name == "HTTPStatusError":
        match = HTTP_STATUS.search(message)
        return "http_error", f"HTTP {match[1]}" if match else message
    if name in TRANSPORT_ERRORS:
        return "http_error", error
    if name.endswith("Timeout"):
        return "timeout", name
    if name in ("MemoryError", "BrokenProcessPool"):
        return "memory", name
    if name == "RuntimeError" and "can't start new thread" in message:
        return "memory", "can't start new thread"
    return "error", error


def site_url(site: Site) -> str | None:
    """The site's download URL, None when the catalog has none."""
    try:
        return site.download_url()
    except LookupError:
        return None


def head_facts(site: Site) -> dict:
    """The catalog's HEAD facts for the site's feed."""
    if site.catalog is None:
        return {}
    return {
        "bytes": site.catalog.static_bytes,
        "lastModified": site.catalog.last_modified,
    }


def content_entry(
    site: Site,
    today: date,
    version: str,
    outcome: str,
    detail: str,
    previous: dict | None,
    facts: dict | None = None,
) -> dict:
    """A site's line in its shard's content report."""
    same = previous and previous.get("outcome") == outcome
    entry = {
        "feedId": site.feed,
        "url": site_url(site),
        "checked": today.isoformat(),
        "version": version,
        "outcome": outcome,
        "since": previous["since"] if same else today.isoformat(),
        "head": head_facts(site),
    }
    if detail:
        entry["detail"] = detail[:DETAIL_LENGTH]
    return entry | (facts or {})


def duplicates(sites: list[Site], contents: dict[str, dict]) -> set[str]:
    """Slugs whose zip, at its last download, and route filter were the same
    as a site with a shorter (then alphabetically earlier) slug's."""
    first: dict[tuple[str, str], str] = {}
    dupes = set()
    for site in sorted(sites, key=lambda s: (len(s.slug), s.slug)):
        sha = (contents.get(site.slug) or {}).get("sha256")
        key = (sha, site.routes.model_dump_json())
        if sha and first.setdefault(key, site.slug) != site.slug:
            dupes.add(site.slug)
    return dupes


def known_bad(site: Site, previous: dict | None, today: date, version: str) -> bool:
    """Whether the feed's last download or build failed and nothing that
    could change that has changed since."""
    return bool(
        previous
        and previous.get("outcome") not in (None, "ok")
        and previous.get("version") == version
        and previous.get("url") == site_url(site)
        and previous.get("head") == head_facts(site)
        and (today - date.fromisoformat(previous["checked"])).days < RETRY_DAYS
    )


def lines_key(slug: str) -> str:
    return f"{LINES_PREFIX}{slug}.geojsonl.gz"


def shard_content(
    sites: Iterable[Site],
    results: dict[str, dict],
    failures: dict[str, str],
    skipped: list[str],
    old: dict[str, dict],
    today: date,
    version: str,
) -> dict[str, dict]:
    """A shard's content report: a skipped site keeps its `old` entry, a
    result is ok with its `content` facts, a failure has its outcome."""
    content = {}
    for site in sites:
        previous = old.get(site.slug)
        if site.slug in skipped:
            content[site.slug] = previous
        elif site.slug in results:
            facts = results[site.slug]["content"]
            content[site.slug] = content_entry(
                site, today, version, "ok", "", previous, facts
            )
        else:
            outcome, detail = classify(failures[site.slug])
            content[site.slug] = content_entry(
                site, today, version, outcome, detail, previous
            )
    return content


FAILED_FIELDS = ("outcome", "detail", "since", "checked", "feedId", "url")


def failed_sites(contents: dict[str, dict], live: set[str]) -> dict[str, dict]:
    """The content report entries of the live sites whose last attempt
    failed: outcome, detail, failing since, last tried, feed id and URL."""
    return {
        slug: {field: entry[field] for field in FAILED_FIELDS if field in entry}
        for slug, entry in sorted(contents.items())
        if slug in live and entry and entry.get("outcome") not in (None, "ok")
    }


def content_reports(store: Store, prefix: str) -> list[str]:
    """The keys of the shards' content reports under `prefix`."""
    not_reports = {f"{prefix}index.json", f"{prefix}failed.json"}
    return sorted(store.list_keys(prefix) - not_reports)


def read_contents(store: Store, prefix: str) -> dict[str, dict]:
    """Every content report's entries by slug, of the reports under `prefix`."""
    contents: dict[str, dict] = {}
    for key in content_reports(store, prefix):
        contents |= read_json(store, key) or {}
    return contents
