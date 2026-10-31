"""Crossings, slot swaps, z-order and 2b transfer placement, as methods of
`built.Built`."""

import math

from sandbox.maps import draw
from sandbox.maps.draw import nl
from sandbox.maps.geo import Xy
from sandbox.maps.geom import (
    QUADRANTS,
    Crossing,
    Placed,
    Slot,
    dot,
    in_band,
    node_swaps,
    sign,
)
from sandbox.maps.scene import (
    Line,
    Transfer,
)
from sandbox.maps.stages import Issue


class TransferMixin:
    def through(self, cid: str, s: float) -> list[tuple[Line, float]]:
        """Lines drawn on the corridor at s with their offsets, by offset."""
        out = [
            (line, o)
            for line in self.scene.lines
            for k, o, sa, sb in self.spans[line.id]
            if k == cid and sa - 1e-6 <= s <= sb + 1e-6
        ]
        return sorted(out, key=lambda e: e[1])

    def find_crossings(self) -> list[Crossing]:
        """Corridor pairs crossing inside both, at right angles on straights.
        Corridors meeting at their ends do not cross."""
        out = []
        ks = self.scene.corridors
        for i, ka in enumerate(ks):
            for kb in ks[i + 1 :]:
                if {ka.id, kb.id} & self.given:
                    continue
                ta, tb = self.tracks[ka.id], self.tracks[kb.id]
                inner = []
                for p, sa, sb in draw.cross(self.pts[ka.id], self.pts[kb.id]):
                    ina = 1e-6 < sa < ta.length - 1e-6
                    inb = 1e-6 < sb < tb.length - 1e-6
                    if ina != inb:
                        raise ValueError(
                            f"{self.scene.id}: {ka.id} and {kb.id} meet inside one only"
                        )
                    if ina:
                        inner.append((p, sa, sb))
                if not inner:
                    continue
                if len(inner) > 1:
                    raise ValueError(f"{self.scene.id}: {ka.id} crosses {kb.id} twice")
                p, sa, sb = inner[0]
                if ta.piece(sa).arc or tb.piece(sb).arc:
                    raise ValueError(f"{self.scene.id}: {ka.id} x {kb.id} on a corner")
                if abs(dot(ta.frame(sa)[1], tb.frame(sb)[1])) > 1e-3:
                    raise ValueError(
                        f"{self.scene.id}: {ka.id} x {kb.id} not at 90 deg"
                    )
                s = {ka.id: sa, kb.id: sb}
                lines = {k: self.through(k, s[k]) for k in s}
                rank = {
                    k: (
                        sum(line.trips for line, _ in lines[k]),
                        len(lines[k]),
                        self.tracks[k].length,
                    )
                    for k in s
                }
                if rank[ka.id] == rank[kb.id]:
                    raise ValueError(f"{self.scene.id}: {ka.id} x {kb.id} is a tie")
                top, under = sorted(s, key=lambda k: rank[k], reverse=True)
                tracks = {k: self.tracks[k] for k in s}
                out.append(Crossing(p, top, under, s, lines, tracks))
        return out

    def find_swaps(self) -> list[tuple[str, str, str]]:
        """(busier line, other line, node) for two lines going between the
        same two ends of a node whose left-right order flips there."""
        return [
            (hi, lo, j.node)
            for j in self.junctions.values()
            for hi, lo in node_swaps(self.geo, self.link_tuples(j.node))
        ]

    def z_order(self) -> list[Line]:
        """Lines in draw order: scene order, but each line on a crossing's
        dominant corridor after every line under it (at a crossing node,
        every line using an end of its dominant pair), and the busier line of
        a slot swap after the other."""
        below: dict[str, set[str]] = {line.id: set() for line in self.scene.lines}
        for x in self.crossings:
            if x.node is None:
                for top, _ in x.lines[x.top]:
                    below[top.id] |= {low.id for low, _ in x.lines[x.under]}
                continue
            dominant = set(self.junctions[x.node].through[0])
            links = self.node_links(x.node)
            tops = {ln.id for ln, a, b in links if a in dominant or b in dominant}
            for top in tops:
                below[top] |= {ln.id for ln, _, _ in links} - tops
        for hi, lo, _ in self.swaps:
            below[hi].add(lo)
        if self.scene.hub is not None:
            for hi, lo in self.scene.hub.over:
                below[hi].add(lo)
        for hi, lo in self.ring_over:
            below[hi].add(lo)
        out: list[Line] = []
        done: set[str] = set()
        while len(out) < len(self.scene.lines):
            nxt = next(
                (
                    line
                    for line in self.scene.lines
                    if line.id not in done and below[line.id] <= done
                ),
                None,
            )
            if nxt is None:
                raise ValueError(f"{self.scene.id}: crossings order lines in a cycle")
            out.append(nxt)
            done.add(nxt.id)
        return out

    def place(self, t: Transfer, params: dict) -> Placed:
        """The transfer's quadrant scores, chosen quadrant, corner arc and
        slots."""
        x = self.crossing_of(t)
        if x is None:
            where_ = f"node {t.node}" if t.node else f"{t.a} and {t.b}"
            raise ValueError(f"{self.scene.id}: {where_} do not cross for {t.id}")
        top, under = x.top, x.under
        c = x.p
        d = {k: x.tracks[k].frame(x.s[k])[1] for k in (top, under)}
        w = params["width"]
        # Each bundle's extent left of its direction, colors only.
        ext = {
            k: (
                min(o for _, o in x.lines[k]) - w / 2,
                max(o for _, o in x.lines[k]) + w / 2,
            )
            for k in d
        }
        stops = [
            self.tracks[st.corridor].frame(self.stop_s(st))[0]
            for st in self.scene.stops
        ]
        marked = [self.crossing_of(u) for u in self.scene.transfers]
        stops += [
            o.p for o in self.crossings if o is not x and any(o is m for m in marked)
        ]
        samples = [
            q
            for line in self.scene.lines
            for path in self.paths[line.id]
            for q in draw.sample(path, 1)
        ]

        own = [e[0] for e in self.junctions[x.node].ends] if x.node else list(x.s)
        bands = []
        for k in own:
            offs = [self.offset(k, slot) for slot in self.slots[k]]
            bands.append((self.pts[k], min(offs) - w / 2, max(offs) + w / 2))

        def where(q: Xy) -> tuple[int, int] | None:
            v = (q[0] - c[0], q[1] - c[1])
            a, b = dot(v, d[top]), dot(v, nl(d[top]))
            if math.hypot(*v) > params["density_r"]:
                return None
            if ext[top][0] <= b <= ext[top][1]:
                return None
            if ext[under][0] <= dot(v, nl(d[under])) <= ext[under][1]:
                return None
            if any(in_band(q, *band) for band in bands):
                return None
            return sign(b), sign(a)

        scores: dict[str, tuple[int, float]] = {}
        for label, side, along in QUADRANTS:
            n = sum(where(q) == (side, along) for q in stops)
            m = sum(w for q, w in samples if where(q) == (side, along))
            scores[label] = (n, round(m, 1))
        quadrant = min(scores, key=lambda k: scores[k])
        _, side, along = next(q for q in QUADRANTS if q[0] == quadrant)
        n_top = nl(d[top])
        big_q = (
            along * d[top][0] + side * n_top[0],
            along * d[top][1] + side * n_top[1],
        )

        serving, near, qa, qs = {}, {}, {}, {}
        for k in d:
            drawn = x.lines[k]
            serving[k] = [e for e in drawn if e[0].id not in t.skip]
            if not serving[k]:
                raise ValueError(f"{self.scene.id}: {t.id} serves no line on {k}")
            qa[k] = sign(dot(big_q, d[k]))
            qs[k] = sign(dot(big_q, nl(d[k])))
            near[k] = max(serving[k], key=lambda e, k=k: qs[k] * e[1])
        r = params["shift"]
        cas = params["casing"]
        reach = params["marker"] + params["border"] / 2
        # Where the two near centerlines cross.
        nt, nu = nl(d[top]), nl(d[under])
        ot, ou = near[top][1], near[under][1]
        big_x = (c[0] + nt[0] * ot + nu[0] * ou, c[1] + nt[1] * ot + nu[1] * ou)
        ends: dict[str, Xy] = {}
        slots: list[Slot] = []
        for k, other in ((top, under), (under, top)):
            tr = x.tracks[k]
            no = nl(d[other])
            a_k = dot((no[0] * near[other][1], no[1] * near[other][1]), d[k])
            s = x.s[k] + a_k + qa[k] * r
            if not 0 <= s <= tr.length or tr.piece(s).arc:
                raise ValueError(f"{self.scene.id}: {t.id} slot off a straight of {k}")
            ends[k] = tr.point(s, near[k][1])
            p, dk = tr.frame(s)
            lo, hi = serving[k][0][1], serving[k][-1][1]
            spanned = [e for e in x.lines[k] if lo - 1e-6 <= e[1] <= hi + 1e-6]
            if express := [line.name for line, _ in spanned if line.id in t.skip]:
                self.issues.append(
                    Issue(
                        "express",
                        f"{self.scene.id}/{t.id}: {', '.join(express)}"
                        f" {'runs' if len(express) == 1 else 'run'} through the"
                        f" slot on {k} without stopping",
                        self.transfer_id(t),
                        (p[0] - 50, p[1] - 50, p[0] + 50, p[1] + 50),
                    )
                )
            outer = max(qs[other] * o for _, o in x.lines[other])
            clear = qa[k] * a_k + r - reach
            if clear < outer + w / 2 + cas - 1e-6:
                self.issues.append(
                    Issue(
                        "slot",
                        f"{self.scene.id}/{t.id}: slot on {k} reaches {clear:.1f} m"
                        f" from {other}, inside its bundle edge"
                        f" {outer + w / 2 + cas:.1f} m",
                        self.transfer_id(t),
                        (p[0] - 50, p[1] - 50, p[0] + 50, p[1] + 50),
                    )
                )
            slots.append(Slot(k, p, dk, spanned))
        # Around X from the top slot to the under slot: leaves along the
        # under corridor, arrives heading back along the top one.
        heading = (qa[under] * d[under][0], qa[under] * d[under][1])
        out = (-qa[top] * d[top][0], -qa[top] * d[top][1])
        arc_side = 1 if draw.turn(heading, out) > 0 else -1
        arc = draw.arc(ends[top], ends[under], big_x, r, arc_side, math.pi / 2)
        return Placed(
            t,
            x,
            scores,
            quadrant,
            arc,
            (ends[top], ends[under]),
            (near[top][0].color, near[under][0].color),
            slots,
        )

    def crossing_of(self, t: Transfer) -> Crossing | None:
        if (t.node is None) != bool(t.a and t.b):
            raise ValueError(f"{self.scene.id}: {t.id} needs a and b, or a node")
        if t.node is not None:
            return next((c for c in self.crossings if c.node == t.node), None)
        return next(
            (c for c in self.crossings if c.node is None and set(c.s) == {t.a, t.b}),
            None,
        )
