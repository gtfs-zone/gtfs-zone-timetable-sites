"""A feed's service calendars: each service's dates and its first and last
date."""

from collections.abc import Iterable
from datetime import date
from functools import cached_property

from gtfs_zone_timetable_sites.gtfs.reader import Feed


class Services:
    """Each service's first and last date in a feed, built once on first
    use."""

    def __init__(self, feed: Feed) -> None:
        self.feed = feed

    @cached_property
    def bounds(self) -> dict[str, tuple[date, date]]:
        """service_id -> (calendar start, calendar end), widened by its added
        dates."""
        bounds = {sid: (c.start, c.end) for sid, c in self.feed.calendars.items()}
        for service_id, exceptions in self.feed.calendar_dates.items():
            added = [day for day, on in exceptions.items() if on]
            if not added:
                continue
            first, last = min(added), max(added)
            if service_id in bounds:
                start, end = bounds[service_id]
                first, last = min(start, first), max(end, last)
            bounds[service_id] = (first, last)
        return bounds

    def first(self, service_ids: Iterable[str] | None = None) -> date | None:
        """The first date of the given services, or of all of them."""
        return min((b[0] for b in self.selected(service_ids)), default=None)

    def last(self, service_ids: Iterable[str] | None = None) -> date | None:
        """The last date of the given services, or of all of them."""
        return max((b[1] for b in self.selected(service_ids)), default=None)

    def selected(
        self, service_ids: Iterable[str] | None
    ) -> Iterable[tuple[date, date]]:
        if service_ids is None:
            return self.bounds.values()
        return (self.bounds[s] for s in set(service_ids) if s in self.bounds)


EPOCH = date(1970, 1, 1)


def gaps(days: Iterable[date]) -> list[int]:
    """Sorted dates as days since 1970-01-01 for the first, then days since
    the previous one."""
    numbers = sorted((day - EPOCH).days for day in days)
    return [b - a for a, b in zip([0, *numbers], numbers, strict=False)]


def service_rule(feed: Feed, service_id: str) -> list[object]:
    """A service's dates for a route file: [first, last, weekdays, added, removed],
    first and last as days since 1970-01-01 (last < first without a
    calendar), weekdays as seven 0/1 digits from Monday, and the added and
    removed dates as `gaps`."""
    calendar = feed.calendars.get(service_id)
    exceptions = feed.calendar_dates.get(service_id, {})
    return [
        (calendar.start - EPOCH).days if calendar else 0,
        (calendar.end - EPOCH).days if calendar else -1,
        "".join("1" if on else "0" for on in calendar.weekdays)
        if calendar
        else "0000000",
        gaps(day for day, on in exceptions.items() if on),
        gaps(day for day, on in exceptions.items() if not on),
    ]


def first_service_date(
    feed: Feed, service_ids: Iterable[str] | None = None
) -> date | None:
    return Services(feed).first(service_ids)


def last_service_date(
    feed: Feed, service_ids: Iterable[str] | None = None
) -> date | None:
    return Services(feed).last(service_ids)
