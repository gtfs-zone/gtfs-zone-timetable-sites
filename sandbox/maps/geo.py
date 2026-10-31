"""Lat/lon to ground meters at the bbox center: Web Mercator scaled so 1 unit
is 1 m there, origin at the center, y down."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from gtfs_zone_timetable_sites.maps.svg import mercator

EARTH = 6378137.0

type Bbox = tuple[float, float, float, float]  # south, west, north, east
type Xy = tuple[float, float]
type Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in m


@dataclass(frozen=True)
class Frame:
    bbox: Bbox

    @property
    def center(self) -> tuple[float, float]:
        """(lat, lon) of the bbox center."""
        s, w, n, e = self.bbox
        return (s + n) / 2, (w + e) / 2

    @property
    def k(self) -> float:
        """m per Mercator radian at the center."""
        return EARTH * math.cos(math.radians(self.center[0]))

    def xy(self, lat: float, lon: float) -> Xy:
        mx, my = mercator(lat, lon)
        mx0, my0 = mercator(*self.center)
        return (mx - mx0) * self.k, (my - my0) * self.k

    def lat_lon(self, x: float, y: float) -> tuple[float, float]:
        mx0, my0 = mercator(*self.center)
        mx, my = mx0 + x / self.k, my0 + y / self.k
        lat = math.degrees(2 * math.atan(math.exp(-my)) - math.pi / 2)
        return lat, math.degrees(mx)

    def box(self) -> Box:
        s, w, n, e = self.bbox
        x0, y0 = self.xy(n, w)
        x1, y1 = self.xy(s, e)
        return x0, y0, x1, y1

    def contains(self, lat: float, lon: float) -> bool:
        s, w, n, e = self.bbox
        return s <= lat <= n and w <= lon <= e


def bounds(points: list[Xy]) -> Box:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def foot(p: Xy, a: Xy, b: Xy) -> tuple[float, Xy]:
    """Distance from p to segment ab, and the nearest point on it."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n if n else 0.0
    t = max(0.0, min(1.0, t))
    q = (a[0] + t * dx, a[1] + t * dy)
    return math.dist(p, q), q


def locate(line: Sequence[Xy], pts: Sequence[Xy], slack: float) -> list[tuple[int, Xy]]:
    """Each point's segment and foot on line, in order along it: the first
    segment within slack of the nearest one from the previous point's on."""
    out = []
    seg = 0
    for p in pts:
        found = [(*foot(p, line[k], line[k + 1]), k) for k in range(seg, len(line) - 1)]
        best = min(d for d, _, _ in found)
        _, q, seg = next(f for f in found if f[0] <= best + slack)
        out.append((seg, q))
    return out
