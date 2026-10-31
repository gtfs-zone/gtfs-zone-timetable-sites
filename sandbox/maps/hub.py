"""Ring hub frame: a skeleton hub's core axis and center (F1, F2) and its
zip branch shifts (F3) from its arms and line links, as a `scene.Hub` with
ring=True and rail-less paths (docs/hubs/rules.md).

Core directions j: axis + j x grid deg (grid 45). A direction's orientation
o is its angle from the axis mod 180 in 45 deg steps; its rails run along
axis + 45 o, a rail value w is its offset left of that, in pitch."""

import math
from dataclasses import dataclass, field
from itertools import product

import numpy as np

from sandbox.maps.draw import nl
from sandbox.maps.geo import Xy
from sandbox.maps.scene import (
    HandPath,
    Hub,
    Zip,
)


@dataclass(frozen=True)
class Arm:
    id: str
    entry: Xy  # where it leaves the disk, around the scene origin
    heading: float  # deg left of east, out of the hub
    slots: tuple[str, ...]  # lines left to right facing out


@dataclass(frozen=True)
class HubIn:
    id: str
    name: str  # the transfer's name
    p: Xy
    r: float
    arms: tuple[Arm, ...]
    # (line, arm a, arm b), b None: the line ends in the hub
    links: tuple[tuple[str, str, str | None], ...]
    trips: dict[str, int]
    zips: tuple[Zip, ...] = ()
    serving: tuple[str, ...] = ()


@dataclass
class Group:
    """An arm, or a zip's trunk, at one core direction."""

    id: str
    j: int
    entry: Xy
    heading: float
    lines: tuple[str, ...]  # left to right facing out
    arms: tuple[str, ...]
    rails: dict[str, float] = field(default_factory=dict)


def vec(deg: float) -> Xy:
    a = math.radians(deg)
    return math.cos(a), -math.sin(a)


def dot(a: Xy, b: Xy) -> float:
    return a[0] * b[0] + a[1] * b[1]


def bend(h: float, axis: float, grid: float) -> float:
    """Deg from the nearest core direction to heading h."""
    return (h - axis + grid / 2) % grid - grid / 2


def best_axis(headings: list[float], grid: float) -> tuple[float, float]:
    """R1: the axis with the smallest largest arm bend, in 0.01 deg steps,
    and that bend."""
    best = (math.inf, 0.0)
    for i in range(round(grid * 100)):
        a = -grid / 2 + i * 0.01
        worst = max(abs(bend(h, a, grid)) for h in headings)
        if worst < best[0] - 1e-9:
            best = (worst, a)
    return round(best[1], 2), best[0]


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs)


class Layout:
    """The core frame for one choice of where each zip keeps its shared lines."""

    def __init__(
        self,
        h: HubIn,
        params: dict,
        keep: dict[tuple[int, str], int],
        grid: int,
    ) -> None:
        self.h, self.params = h, params
        self.pitch = params["width"] + params["casing"]
        self.arms = {a.id: a for a in h.arms}
        self.zip_of = {a: z for z in h.zips for a in z.arms}
        self.groups = self.make_groups(keep, grid)
        self.axis_pairs()
        self.fit_core()

    def dir_of(self, h: float) -> int:
        n = round(360 / self.grid)
        return round((h - self.axis - bend(h, self.axis, self.grid)) / self.grid) % n

    def angle(self, j: int) -> float:
        return self.axis + self.grid * j

    def orient(self, j: int) -> int:
        return round(self.grid * j % 180 / 45)

    def native(self, lines: tuple[str, ...], j: int) -> dict[str, float]:
        """Rail values of a bundle facing out at j, centered on itself."""
        sign = 1 if self.grid * j % 360 < 180 else -1
        n = len(lines)
        return {ln: sign * ((n - 1) / 2 - i) for i, ln in enumerate(lines)}

    def make_groups(self, keep: dict[tuple[int, str], int], grid: int) -> list[Group]:
        headings = [a.heading for a in self.h.arms if a.id not in self.zip_of]
        headings += [z.heading for z in self.h.zips]
        self.grid = grid
        self.axis, _ = best_axis(headings, grid)
        out = []
        self.brails: dict[str, dict[str, float]] = {}  # zip branch -> rails
        self.bshift: dict[str, float] = {}
        for a in self.h.arms:
            if a.id not in self.zip_of:
                j = self.dir_of(a.heading)
                out.append(Group(a.id, j, a.entry, a.heading, a.slots, (a.id,)))
        for zi, z in enumerate(self.h.zips):
            j = self.dir_of(z.heading)
            entry = self.arms[z.arms[0]].entry
            if any(math.dist(self.arms[b].entry, entry) > 1 for b in z.arms):
                raise ValueError(f"hub {self.h.id}: zip {z.arms} entries differ")
            # R9: branches stacked left to right, a shared line kept in one.
            trunk = tuple(
                ln
                for bi, b in enumerate(z.arms)
                for ln in self.arms[b].slots
                if keep.get((zi, ln), bi) == bi
            )
            g = Group("+".join(z.arms), j, entry, z.heading, trunk, z.arms)
            g.rails = self.native(trunk, j)
            for bi, b in enumerate(z.arms):
                own = self.native(self.arms[b].slots, j)
                kept = [ln for ln in own if keep.get((zi, ln), bi) == bi]
                if not kept:
                    # Shifted to where its lines run on the trunk.
                    kept = [ln for ln in own if ln in g.rails]
                if not kept:
                    raise ValueError(f"hub {self.h.id}: branch {b} keeps no line")
                self.bshift[b] = mean([g.rails[ln] - own[ln] for ln in kept])
                self.brails[b] = {ln: v + self.bshift[b] for ln, v in own.items()}
            out.append(g)
        return out

    def axis_pairs(self) -> None:
        """R4 / R5: per orientation the bigger bundle keeps its rails, the
        other is moved to match their shared lines."""
        trips = self.h.trips
        for o in range(4):
            gs = [g for g in self.groups if self.orient(g.j) == o]
            for g in gs:
                if not g.rails:
                    g.rails = self.native(g.lines, g.j)
            if len(gs) < 2:
                continue
            # More than 2 only for a ring frame, with arms sharing an entry.
            main, *others = sorted(
                gs, key=lambda g: (-len(g.lines), -sum(trips[x] for x in g.lines), g.j)
            )
            for other in others:
                shared = [ln for ln in other.lines if ln in main.rails]
                dv = (
                    mean([main.rails[x] - other.rails[x] for x in shared])
                    if shared
                    else 0
                )
                other.rails = {ln: v + dv for ln, v in other.rails.items()}
                for b in other.arms:
                    if b in self.brails:
                        br = self.brails[b]
                        self.brails[b] = {ln: v + dv for ln, v in br.items()}

    def normal(self, j: int) -> Xy:
        """The left normal of direction j's orientation."""
        return nl(vec(self.axis + 45 * self.orient(j)))

    def fit_core(self) -> None:
        """R2: the center where each bundle's mean rail best passes its
        entry, by least squares; unpaired bundles then pass theirs exactly."""
        rows, rhs = [], []
        for g in self.groups:
            m = mean(list(g.rails.values())) * self.pitch
            nv = self.normal(g.j)
            rows.append(nv)
            rhs.append(dot(g.entry, nv) - m)
        a = np.asarray(rows)
        # A ring frame with every arm on one orientation takes the point
        # nearest the disk center along it (lstsq's minimum norm).
        x = np.linalg.lstsq(a, np.asarray(rhs), rcond=None)[0]
        self.core = (float(x[0]), float(x[1]))
        # A bundle sharing no line with another on its orientation takes its
        # own residual, so its lanes meet their rails at its entry.
        for g in self.groups:
            o = self.orient(g.j)
            if any(
                h is not g and self.orient(h.j) == o and set(h.lines) & set(g.lines)
                for h in self.groups
            ):
                continue
            nv = self.normal(g.j)
            m = mean(list(g.rails.values()))
            c = self.core
            off = dot((g.entry[0] - c[0], g.entry[1] - c[1]), nv) / self.pitch - m
            g.rails = {ln: round(v + off, 3) for ln, v in g.rails.items()}
            for b in g.arms:
                if b in self.brails:
                    br = self.brails[b]
                    self.brails[b] = {ln: round(v + off, 3) for ln, v in br.items()}


def keep_choices(h: HubIn) -> list[list[tuple[tuple[int, str], int]]]:
    """Per line on two branches of a zip, the branches it can be kept in."""
    choices = []
    for zi, z in enumerate(h.zips):
        seen: dict[str, list[int]] = {}
        for bi, b in enumerate(z.arms):
            for ln in next(a for a in h.arms if a.id == b).slots:
                seen.setdefault(ln, []).append(bi)
        choices += [
            [((zi, ln), bi) for bi in bs] for ln, bs in seen.items() if len(bs) > 1
        ]
    return choices


def ring_hub(h: HubIn, params: dict) -> Hub:
    """A hub for the ring rules (ring.py): its core frame by R1 on a 45 deg
    grid and R2 (with R4, R5, R9, the first zip keep choice that fits), its
    zip branches shifted onto one trunk (R9), its links as paths with no
    rails."""
    error = None
    for pick in product(*keep_choices(h)):
        try:
            lay = Layout(h, params, dict(pick), grid=45)
        except ValueError as e:
            error = error or e
            continue
        return Hub(
            h.id,
            h.p,
            h.r,
            (round(lay.core[0], 1), round(lay.core[1], 1)),
            lay.axis,
            tuple(HandPath(ln, a, b, (), ()) for ln, a, b in h.links),
            (),
            (),
            shift=tuple((b, s) for b, s in lay.bshift.items() if s),
            zips=h.zips,
            serving=h.serving,
            grid=45,
            ring=True,
        )
    raise error or ValueError(f"hub {h.id}: no frame")
