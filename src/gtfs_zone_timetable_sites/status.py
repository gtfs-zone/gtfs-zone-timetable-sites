"""What a site's row on a country page shows: its status, dates and why
it is unavailable."""

from datetime import date

from gtfs_zone_timetable_sites.i18n import Locale, t
from gtfs_zone_timetable_sites.pages import date_range

# A site whose timetables end within this many days is marked as expiring.
EXPIRING_DAYS = 14
# Outcomes that are the feed's own fault, not a passing download problem.
UNUSABLE = frozenset({"not_zip", "missing_files", "parse_error", "empty"})
# Outcomes with their own `reason.<outcome>` text; others are `reason.error`.
REASONS = frozenset(
    {"not_zip", "missing_files", "parse_error", "empty", "timeout", "memory"}
)
# Order of statuses on a country page.
STATUS_ORDER = {"ok": 0, "expiring": 0, "stale": 0, "expired": 1, "unavailable": 2}


def site_status(summary: dict, outcome: str | None, today: date) -> str:
    """From a site.json summary and the outcome of its last download and
    build: unavailable (never built, or the feed itself is unusable), expired
    (its service has ended), stale (the last update failed and an older build
    is served), expiring (service ends within EXPIRING_DAYS) or ok."""
    through = summary.get("valid_through")
    if outcome in UNUSABLE or not summary.get("routes") or not through:
        return "unavailable"
    days_left = (date.fromisoformat(through) - today).days
    if days_left < 0:
        return "expired"
    if outcome and outcome != "ok":
        return "stale"
    return "expiring" if days_left < EXPIRING_DAYS else "ok"


def unavailable_reason(outcome: str | None, detail: str, locale: Locale = "en") -> str:
    """Why a site is unavailable, for its row on a country page."""
    if outcome is None:
        return t(locale, "reason.not_built")
    if outcome == "ok":
        return t(locale, "reason.no_routes")
    if outcome == "http_error" and detail:
        return t(locale, "reason.http_error_detail", detail=detail)
    if outcome == "http_error" or outcome in REASONS:
        return t(locale, f"reason.{outcome}")
    return t(locale, "reason.error")


def site_row(summary: dict, outcome: dict, today: date, locale: Locale = "en") -> dict:
    """A site.json summary plus what its country page row shows."""
    status = site_status(summary, outcome.get("outcome"), today)
    start, end = summary.get("valid_from"), summary.get("valid_through")
    # Defaults for summaries written before these fields existed.
    return (
        {"source": "", "routes": 0, "expired_routes": 0}
        | summary
        | {
            "status": status,
            "dates": date_range(
                start and date.fromisoformat(start),
                end and date.fromisoformat(end),
                locale,
            ),
            "reason": unavailable_reason(
                outcome.get("outcome"), outcome.get("detail", ""), locale
            )
            if status == "unavailable"
            else "",
            # A site that never built has a page once its feed page is
            # published.
            "linked": status != "unavailable" or "generated" in summary,
        }
    )
