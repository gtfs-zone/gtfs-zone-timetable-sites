import json
from pathlib import Path

import pytest
from gtfs_zone_vocab.route_types import ROUTE_TYPE_FAMILIES, ROUTE_TYPES

from gtfs_zone_timetable_sites.route_sort import RANK_BY_FAMILY, route_sort_key

# web/tests/route-sort.test.ts holds web-common's routeSortKey to the same rows.
KEYS = json.loads(
    (Path(__file__).parent.parent / "schema/route-sort-keys.json").read_text()
)


@pytest.mark.parametrize(("route_type", "lines", "key"), KEYS)
def test_key_matches_web_common(route_type, lines, key):
    assert route_sort_key(route_type, lines) == key


def test_every_route_type_and_family_is_covered():
    assert {t.code for t in ROUTE_TYPES} <= {row[0] for row in KEYS}
    assert {f.slug for f in ROUTE_TYPE_FAMILIES} == set(RANK_BY_FAMILY)
