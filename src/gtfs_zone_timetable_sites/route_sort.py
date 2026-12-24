"""Paint order of route lines, a port of gtfs-zone-web-common's
`gtfs/route-sort.ts`, the GTFS editor's rule: the mode first, then the
route's number of distinct lines. Higher is on top.

`schema/route-sort-keys.json` holds keys both this and web-common's
`routeSortKey` are tested against.
"""

import math

from gtfs_zone_vocab.route_types import route_type_family

RANK_UNKNOWN = 10
RANK_BY_FAMILY = {
    "metro": 90,
    "tram": 80,
    "cable": 75,
    "funicular": 75,
    "rail": 70,
    "ferry": 60,
    "trolleybus": 50,
    "coach": 40,
    "bus": 40,
    "taxi": 40,
    "air": 20,
    "misc": 20,
}


def route_sort_key(route_type: int, lines: int) -> int:
    family = route_type_family(route_type)
    rank = RANK_UNKNOWN if family is None else RANK_BY_FAMILY[family]
    # JS Math.round, not Python's round-half-to-even.
    frequency = min(999, math.floor(100 * math.log10(1 + lines) + 0.5))
    return rank * 1000 + frequency
