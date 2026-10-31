"""Hand hubs (scenes melnea, south_c): hand paths on core rails, the hand
transfer and core transfers, as methods of `built.Built`."""

import math
from itertools import pairwise

from sandbox.maps import draw
from sandbox.maps.draw import at, connector, lane, nl
from sandbox.maps.geo import Xy
from sandbox.maps.geom import Placed, Slot, by_o, dot, meet, neg, slot_reach
from sandbox.maps.scene import (
    Across,
    Along,
    CoreSlot,
    CoreTransfer,
    Diag,
    HandPath,
    HandTransfer,
    Hub,
    Len,
    Rail,
    Slant,
    Transfer,
)
from sandbox.maps.stages import Issue


class HandMixin:
    def core(self, u: float, v: float) -> Xy:
        """The point u along the hub's core axis and v left of it, from its
        core center."""
        (cx, cy), eu, ev = self.frame
        return cx + u * eu[0] + v * ev[0], cy + u * eu[1] + v * ev[1]

    def length(self, x: Len) -> float:
        return x.m + x.p * self.pitch + x.c * self.params["corner"]

    def rail(self, r: Rail) -> tuple[Xy, Xy]:
        """A point on the rail and its direction."""
        _, eu, ev = self.frame
        if isinstance(r, Along):
            return self.core(0, r.n * self.pitch), eu
        if isinstance(r, Across):
            return self.core(r.n * self.pitch, 0), ev
        (cx, cy), axis = self.frame[0], self.scene.hub.axis
        o = r.o if isinstance(r, Diag | Slant) else 0
        a = math.radians(axis + 45 * o)
        d0 = (math.cos(a), -math.sin(a))
        left = nl(d0)
        u = self.length(r.u) if isinstance(r, Slant) else 0.0
        q = r.n * self.pitch
        p = (cx + u * d0[0] + q * left[0], cy + u * d0[1] + q * left[1])
        if isinstance(r, Diag):
            return p, d0
        a = math.radians(axis + 45 * o + r.turn * self.params["swap"])
        return p, (math.cos(a), -math.sin(a))

    def joint_radius(self, k: float | str) -> float:
        if k == "swap":
            return self.params["swap_r"]
        return self.params["corner"] + self.params["width"] / 2 + k * self.pitch

    def hand_paths(self, hub: Hub) -> None:
        """Each hand path as a track through where its arm lanes and rails
        meet, with its arm lanes cut where it leaves them; a path ending in
        the hub stops at its last rail's nearest point to the core center."""
        ox, oy = self.scene.origin
        a = math.radians(hub.axis)
        eu = (math.cos(a), -math.sin(a))
        self.frame = ((hub.core[0] + ox, hub.core[1] + oy), eu, nl(eu))
        sid = self.scene.id
        for hp in hub.paths:
            arms = (hp.a,) if hp.b is None else (hp.a, hp.b)
            ends = []
            for cid in arms:
                if (hp.line, cid) not in self.lane:
                    raise ValueError(f"{sid}: {hp.line} has no lane on {cid}")
                tr = self.tracks[cid]
                o = self.offset(cid, self.lane[hp.line, cid].slot)
                ends.append((tr.point(0, o), tr.frame(0)[1]))
            rails = [ends[0], *(self.rail(r) for r in hp.rails), *ends[1:]]
            if len(hp.ks) != len(rails) - 1:
                raise ValueError(
                    f"{sid}: {hp.line} {hp.a}-{hp.b} needs {len(rails) - 1} ks"
                )
            verts = [meet(x, y) for x, y in pairwise(rails)]
            radii = [self.joint_radius(k) for k in hp.ks]
            if hp.b is None:
                (q, d), c = rails[-1], self.frame[0]
                t = dot((c[0] - q[0], c[1] - q[1]), d)
                if hp.end is not None:
                    t += self.length(hp.end)
                last = (q[0] + d[0] * t, q[1] + d[1] * t)
                pts = [
                    self.arm_cut(
                        hp, ends[0], verts[0], (verts[1:] or [last])[0], radii[0]
                    )
                ]
                tr = draw.track([pts[0], *verts, last], [0.0, *radii, 0.0], share=False)
            else:
                # Past each end vertex: the next vertex, or the other arm's lane.
                beyond = (verts[1:2] or [ends[1][0]], verts[-2:-1] or [ends[0][0]])
                pts = [
                    self.arm_cut(hp, ends[0], verts[0], beyond[0][0], radii[0]),
                    self.arm_cut(hp, ends[1], verts[-1], beyond[1][0], radii[-1], 1),
                ]
                tr = draw.track(
                    [pts[0], *verts, pts[1]], [0.0, *radii, 0.0], share=False
                )
            for v, r in tr.capped:
                self.issues.append(self.hand_issue(hp, f"arc capped to {r:.0f} m", v))
            segs = lane(tr, 0, 0, tr.length)
            e1 = (hp.a, 0)
            if hp.b is None:
                p, d = tr.frame(tr.length)
                if (
                    dot(d, draw.unit(last[0] - verts[-1][0], last[1] - verts[-1][1]))
                    < 0
                ):
                    self.issues.append(
                        self.hand_issue(hp, "ends behind its turn", last)
                    )
                self.hand_end[hp.line, e1] = segs
                self.hand_caps.append((hp.line, p, d))
                continue
            e2 = (hp.b, 0)
            self.hand[hp.line, e1, e2] = segs
            self.hand[hp.line, e2, e1] = draw.reverse(segs)
            self.links[hp.line].append((e1, e2, hub.id))

    def arm_cut(
        self, hp: HandPath, end: tuple[Xy, Xy], v: Xy, out: Xy, r: float, i: int = 0
    ) -> Xy:
        """Where the path leaves arm end i's lane: its first arc's tangent past
        the vertex v, never inside the disk edge; sets the lane's cut."""
        (q, d), cid = end, (hp.a, hp.b)[i]
        s_v = dot((v[0] - q[0], v[1] - q[1]), d)
        phi = abs(draw.turn(neg(d), draw.unit(out[0] - v[0], out[1] - v[1])))
        s0 = max(0.0, s_v + r * math.tan(phi / 2))
        if s0 >= self.tracks[cid].length:
            self.issues.append(self.hand_issue(hp, f"leaves {cid} past its end", v))
        self.cut[hp.line, (cid, 0)] = s0
        return q[0] + d[0] * s0, q[1] + d[1] * s0

    def hand_issue(self, hp: HandPath, text: str, p: Xy) -> Issue:
        return Issue(
            "hand",
            f"{self.scene.id}/{hp.line}: {hp.a} -> {hp.b} {text}",
            f"l:{self.scene.id}:{hp.line}",
            (p[0] - 50, p[1] - 50, p[0] + 50, p[1] + 50),
        )

    def hand_transfer(self, ht: HandTransfer) -> Placed:
        """Slots on the across and along bundles, t from where their near
        rails cross toward the quadrant, and the quarter arc between them."""
        prm, pitch = self.params, self.pitch
        _, eu, ev = self.frame
        t = (
            prm["corner"] + prm["width"] / 2 + prm["marker"] + prm["border"] / 2
            + prm["casing"]
        )  # fmt: skip
        lines = {ln.id: ln for ln in self.scene.lines}
        u, v = ht.u * pitch, ht.v * pitch
        su, sv = u + ht.su * t, v + ht.sv * t
        # Offsets left of each slot's direction: across runs along ev.
        across = sorted(((lines[i], -n * pitch) for i, n in ht.across), key=by_o)
        along = sorted(((lines[i], n * pitch) for i, n in ht.along), key=by_o)
        slots = [
            Slot("across", self.core(0, sv), ev, across),
            Slot("along", self.core(su, 0), eu, along),
        ]
        x, a, b = self.core(u, v), self.core(u, sv), self.core(su, v)
        swing = draw.turn((a[0] - x[0], a[1] - x[1]), (b[0] - x[0], b[1] - x[1]))
        side = 1 if swing > 0 else -1
        arc = draw.arc(a, b, x, t, side, math.pi / 2)
        near = (
            next(lines[i] for i, n in ht.across if n == ht.u),
            next(lines[i] for i, n in ht.along if n == ht.v),
        )
        return Placed(
            Transfer(ht.id, ht.name),
            None,
            {},
            "hand",
            arc,
            (a, b),
            (near[0].color, near[1].color),
            slots,
        )

    def core_slot(self, cs: CoreSlot) -> Slot:
        """The slot's bar: its point on the core, its lines' rail direction
        and their offsets left of it."""
        (cx, cy), axis = self.frame[0], self.scene.hub.axis
        a = math.radians(axis + 45 * cs.o)
        d = (math.cos(a), -math.sin(a))
        at_m = self.length(cs.at)
        sign = -1 if cs.o == 2 else 1  # Across n runs against its left
        lines = {ln.id: ln for ln in self.scene.lines}
        out = sorted(((lines[i], sign * n * self.pitch) for i, n in cs.lines), key=by_o)
        return Slot("core", (cx + at_m * d[0], cy + at_m * d[1]), d, out)

    def core_transfer(self, ct: CoreTransfer) -> Placed:
        """Two core slots and the transfer bar between their facing lines:
        out of the first along its bar, into the second along its bar, an
        arc-line-arc of radius t down to arc (see hand_transfer), an S where
        the bars are side by side; lines ending at a slot get one shared cap
        there; another line inside a bar is an `express` issue, once per
        bar."""
        prm = self.params
        t = (
            prm["corner"] + prm["width"] / 2 + prm["marker"] + prm["border"] / 2
            + prm["casing"]
        )  # fmt: skip
        slots = [self.core_slot(ct.a), self.core_slot(ct.b)]
        ends, near = [], []
        # Each bar's middle, from its first to its last line.
        mid = [at(x.p, x.d, 0, (x.lines[0][1] + x.lines[-1][1]) / 2) for x in slots]
        # Each bar's outer line on the side facing the other bar's middle.
        for sl, other in ((slots[0], mid[1]), (slots[1], mid[0])):
            q = (other[0] - sl.p[0], other[1] - sl.p[1])
            line, o = sl.lines[-1] if dot(q, nl(sl.d)) > 0 else sl.lines[0]
            ends.append(at(sl.p, sl.d, 0, o))
            near.append(line)
        (a, b), (sa, sb) = ends, slots
        ab = (b[0] - a[0], b[1] - a[1])
        da, db = nl(sa.d), nl(sb.d)
        da = da if dot(da, ab) >= 0 else neg(da)
        db = db if dot(db, ab) >= 0 else neg(db)
        # Bars side by side need an S, so up to a half turn beyond.
        arc, cubic = connector(a, da, b, db, t, prm["arc"], 180)
        if cubic:
            self.issues.append(
                Issue(
                    "connector",
                    f"{self.scene.id}/{ct.id}: transfer bar is a cubic",
                    None,
                    (
                        min(a[0], b[0]),
                        min(a[1], b[1]),
                        max(a[0], b[0]),
                        max(a[1], b[1]),
                    ),
                )
            )
        for sl in slots:
            self.slot_ends(sl)
            self.express(ct.id, sl)
        return Placed(
            Transfer(ct.id, ct.name),
            None,
            {},
            "hand",
            arc,
            (a, b),
            (near[0].color, near[1].color),
            slots,
        )

    def slot_ends(self, sl: Slot) -> None:
        """Moves the hub end caps of the slot's lines that end on its bar
        into one shared group (one per line, a Y's two ends are one)."""
        on = {ln.id for ln, _ in sl.lines}
        kept, group, heading = [], {}, None
        for lid, p, d in self.hand_caps:
            q = (p[0] - sl.p[0], p[1] - sl.p[1])
            if lid in on and abs(dot(q, sl.d)) < 0.5:
                heading = d
                group[lid] = dot(q, nl(d))
            else:
                kept.append((lid, p, d))
        if heading is None:
            return
        self.hand_caps = kept
        lines = {ln.id: ln for ln in self.scene.lines}
        self.slot_caps.append(
            (sl.p, heading, sorted(((lines[i], o) for i, o in group.items()), key=by_o))
        )

    def express(self, tid: str, sl: Slot) -> None:
        """An `express` issue per line drawn through the bar without being in
        it."""
        r = slot_reach(self.params)
        lo, hi = sl.lines[0][1] - r, sl.lines[-1][1] + r
        on = {ln.id for ln, _ in sl.lines}
        n = nl(sl.d)

        def inside(q: Xy) -> bool:
            dq = (q[0] - sl.p[0], q[1] - sl.p[1])
            return abs(dot(dq, sl.d)) <= r and lo <= dot(dq, n) <= hi

        x, y = sl.p
        for line in self.scene.lines:
            key = (round(x, 3), round(y, 3), line.id)
            if line.id in on or key in self.expressed:
                continue
            pts = (q for segs in self.paths[line.id] for q, _ in draw.sample(segs, 2))
            if any(map(inside, pts)):
                self.expressed.add(key)
                self.issues.append(
                    Issue(
                        "express",
                        f"{self.scene.id}/{tid}: {line.id} runs through a bar",
                        self.line_id(line),
                        (x - 50, y - 50, x + 50, y + 50),
                    )
                )
