"""Ring hubs drawn by the ring rules (docs/hubs/rules.md Q5-Q10): outer
blocks, ribbons and joins, inner fillets, z-order and transfer arcs, as
methods of `built.Built`."""

import math
from collections.abc import Callable
from itertools import combinations

from sandbox.maps import draw, ring
from sandbox.maps.draw import Seg, connector, lane, nl
from sandbox.maps.geo import Xy
from sandbox.maps.geom import RING_OUT, Placed, Slot, by_o, dot, meet, neg
from sandbox.maps.scene import (
    Hub,
    Transfer,
)
from sandbox.maps.stages import Issue

FAR = 60  # m along an arm's track to the point Q1 takes its entry from


class RingMixin:
    def ring_layout(self, hub: Hub) -> None:
        """Q1-Q6: the ring rules' entries, lanes, stops and radius
        (ring.py)."""
        ox, oy = self.scene.origin
        a = math.radians(hub.axis)
        eu = (math.cos(a), -math.sin(a))
        self.frame = ((hub.core[0] + ox, hub.core[1] + oy), eu, nl(eu))
        c, prm = self.frame[0], self.params
        used = {k for hp in hub.paths for k in (hp.a, hp.b) if k}
        arms = {}
        for cid in sorted(used):
            u, v = self.uv(self.ring_arm_start(cid))
            lines = tuple(
                (ln, -self.offset(cid, s)) for s, ln in self.slots[cid].items()
            )
            fu, fv = self.uv(self.ring_far(cid))
            arms[cid] = ring.ArmIn(
                math.degrees(math.atan2(v, u)), lines, math.degrees(math.atan2(fv, fu))
            )
        h = ring.RingIn(
            arms,
            tuple((hp.line, hp.a, hp.b) for hp in hub.paths),
            frozenset(hub.serving),
            dict(hub.stop_at),
            self.pitch,
            prm["width"] / 2 + prm["casing"],
            self.joint_radius,
            prm["ring_min"],
            hub.r - prm["ring_run"],
            self.ring_shrinks(),
        )
        self.ring = rg = ring.layout(h)
        for text in rg.issues:
            self.issues.append(self.ring_issue(text, c))
        self.ring_off = {(k, ln): o for k, ls in rg.lanes.items() for ln, o in ls}
        self.ring_h = h

    def ring_far(self, cid: str) -> Xy:
        """The point Q1 takes an arm's entry from: FAR m along its track."""
        tr = self.tracks[cid]
        return tr.point(min(FAR, tr.length), 0)

    def ring_shrinks(self) -> tuple[float, ...]:
        """Q6: m taken off the inner fillet radii, tried in order at each
        radius; none by default."""
        return (0.0,)

    def ring_paths(self, hub: Hub) -> None:
        """Q7-Q9: each line's track: its arm's block track or a connector
        onto its entry lane, across the inner zone to its other entry or
        ending at its bar."""
        h, rg, c = self.ring_h, self.ring, self.frame[0]
        ending = ring.ends(h)
        # (arm, entry) -> its lines going to that entry.
        groups: dict[tuple[str, int], list[str]] = {}
        for line, a_, b_ in h.pairs:
            for cid in (a_, b_):
                if cid is None:
                    continue
                k = (
                    rg.stops.get(line, rg.entry[cid])
                    if line in ending
                    else rg.entry[cid]
                )
                g = groups.setdefault((cid, k), [])
                if line not in g:
                    g.append(line)
        own = {g: self.ring_own(*g, lines) for g, lines in groups.items()}
        mid = {
            g: sum(self.ring_off[g[1], ln] for ln in ls) / len(ls)
            for g, ls in own.items()
            if ls
        }
        edge = {
            (cid, ln): self.ring_lat(k, self.tracks[cid].point(0, self.offset(cid, sl)))
            for (cid, k), ls in groups.items()
            for sl, ln in self.slots[cid].items()
            if ln in ls
        }
        outer: dict[tuple[str, str], list[Seg]] = {}
        for (cid, k), lines in groups.items():
            rest = [ln for ln in lines if ln not in own[cid, k]]
            if own[cid, k]:
                m = mid[cid, k]
                sides = sorted(
                    {1 if mid[g] > m else -1 for g in mid if g[1] == k and g[0] != cid}
                )
                # Lines of other arms lying where the block moves sideways.
                band = [edge[cid, ln] for ln in own[cid, k]] + [
                    self.ring_off[k, ln] for ln in own[cid, k]
                ]
                lo, hi = min(band) - self.pitch / 2, max(band) + self.pitch / 2
                crossed = any(
                    lo < edge[a, ln] < hi
                    for (a, kk), ls in groups.items()
                    if kk == k and a != cid
                    for ln in ls
                )
                # Arm lanes not a pitch apart (lines the hub does not take
                # between them) close up one by one.
                slot = {ln: sl for sl, ln in self.slots[cid].items()}
                gap = [
                    self.offset(cid, slot[ln]) + self.ring_off[k, ln]
                    for ln in own[cid, k]
                ]
                if max(gap) - min(gap) > 0.5:
                    outer |= self.ring_ribbon(cid, k, own[cid, k])
                elif crossed:
                    outer |= self.ring_ribbon(cid, k, own[cid, k], block=True)
                else:
                    outer |= self.ring_block(cid, k, own[cid, k], sides)
            # Repeats of lines a zipped partner on this entry owns, off their
            # lanes, cross in as a ribbon; any other line joins on its own.
            partners = {
                a for z in hub.zips if cid in z.arms for a in z.arms if a != cid
            }
            rib = [
                ln
                for ln in rest
                if any(ln in own.get((a, k), []) for a in partners)
                and abs(edge[cid, ln] - self.ring_off[k, ln]) > self.pitch / 2
            ]
            if rib:
                outer |= self.ring_ribbon(cid, k, rib)
            for ln in rest:
                if ln in rib:
                    continue
                if any(ln in own.get((a, k), []) for a in partners):
                    outer[ln, cid] = self.ring_turn(ln, cid, k)
                else:
                    outer[ln, cid] = self.ring_join(ln, cid, k)
        pairs = ring.through(h, rg.entry)
        rank = ring.ranks(pairs, rg.lanes)
        inner = {
            (ln, ka, kb): self.ring_inner(ln, ka, kb, rank[ln, ka, kb])
            for ln, ka, kb in pairs
        }
        for hp in hub.paths:
            e1 = (hp.a, 0)
            if hp.b is None:
                k = rg.stops.get(hp.line, rg.entry[hp.a])
                self.hand_end[hp.line, e1] = outer[hp.line, hp.a]
                self.hand_caps.append(
                    (hp.line, self.ring_x(k, hp.line), self.ring_in(k))
                )
                continue
            ka, kb = rg.entry[hp.a], rg.entry[hp.b]
            if ka == kb:
                self.issues.append(
                    self.ring_issue(f"{hp.line}: {hp.a} and {hp.b} on one entry", c)
                )
                continue
            mid = inner.get((hp.line, ka, kb))
            if mid is None:
                mid = draw.reverse(inner[hp.line, kb, ka])
            e2 = (hp.b, 0)
            segs = outer[hp.line, hp.a] + mid + draw.reverse(outer[hp.line, hp.b])
            self.hand[hp.line, e1, e2] = segs
            self.hand[hp.line, e2, e1] = draw.reverse(segs)
            self.links[hp.line].append((e1, e2, hub.id))
        self.ring_over = self.ring_z(hub)

    def uv(self, p: Xy) -> Xy:
        (cx, cy), eu, ev = self.frame
        q = (p[0] - cx, p[1] - cy)
        return dot(q, eu), dot(q, ev)

    def world(self, q: Xy) -> Xy:
        (cx, cy), eu, ev = self.frame
        return cx + q[0] * eu[0] + q[1] * ev[0], cy + q[0] * eu[1] + q[1] * ev[1]

    def ring_in(self, k: int) -> Xy:
        """The inward heading at entry k."""
        _, eu, ev = self.frame
        u, v = ring.vec(45 * k)
        return -(u * eu[0] + v * ev[0]), -(u * eu[1] + v * ev[1])

    def ring_x(self, k: int, line: str, out: float = 0.0) -> Xy:
        """Where the line's lane at entry k crosses its bar's chord, or out m
        further out."""
        return self.world(
            ring.crossing(k, self.ring_off[k, line], self.ring.d[k] + out)
        )

    def ring_arm_start(self, cid: str) -> Xy:
        """The point Q3 takes an arm's angle from: its track's start."""
        return self.tracks[cid].point(0, 0)

    def ring_room(self, tr: draw.Track) -> float:
        """How far out along an arm a hub path may start: RING_OUT, at most
        half the arm."""
        return min(RING_OUT, tr.length / 2)

    def ring_issue(self, text: str, p: Xy) -> Issue:
        return Issue(
            "ring",
            f"{self.scene.id}: {text}",
            None,
            (p[0] - 100, p[1] - 100, p[0] + 100, p[1] + 100),
        )

    def ring_own(self, cid: str, k: int, lines: list[str]) -> list[str]:
        """The arm's block lines among lines going to entry k."""
        if k != self.ring.entry[cid]:
            return []
        return [ln for ln in self.ring.block[cid] if ln in lines]

    def ring_lat(self, k: int, p: Xy) -> float:
        """p's offset left of entry k's inward heading."""
        u, v = self.uv(p)
        n = ring.left_in(k)
        return u * n[0] + v * n[1]

    def ring_block(
        self, cid: str, k: int, lines: list[str], sides: list[int]
    ) -> dict[tuple[str, str], list[Seg]]:
        """Q9a: the arm's block on one center track, an arc-line-arc from the
        disk edge onto the entry's radial ring_run outside the bar, then
        straight to the bar's chord; its lanes are offsets of it. Toward each
        of sides (+1 larger offsets) another arm's block shares the entry,
        so the track never swings past its lanes that way."""
        tr, prm = self.tracks[cid], self.params
        slot = {ln: s for s, ln in self.slots[cid].items()}
        a_off = [self.offset(cid, slot[ln]) for ln in lines]
        e_off = [self.ring_off[k, ln] for ln in lines]
        oc, half = sum(e_off) / len(e_off), (len(lines) - 1) / 2 * self.pitch
        dk = self.ring_in(k)
        x = self.world(ring.crossing(k, oc, self.ring.d[k]))
        y = self.world(ring.crossing(k, oc, self.ring.d[k] + prm["ring_run"]))
        rc = self.joint_radius(0) + half

        def clear(segs: list[Seg]) -> bool:
            lat = [self.ring_lat(k, q) - oc for q, _ in draw.sample(segs, 2)]
            return all(sd * v <= 0.5 for sd in sides for v in lat)

        s0, segs, cubic = self.ring_start(
            cid, sum(a_off) / len(a_off), y, dk, rc, half + prm["swap_r"], clear
        )
        s, din = tr.point(s0, sum(a_off) / len(a_off)), neg(tr.frame(s0)[1])
        mid = [g for g in segs if g[2] == 0 and math.dist(g[0], g[1]) > 1e-6]
        if cubic or len(mid) != 1:
            return {(ln, cid): self.ring_join(ln, cid, k) for ln in lines}
        for ln in lines:
            self.cut[ln, (cid, 0)] = s0
        (t1, t2, _, _, _), r = mid[0], max(g[2] for g in segs)
        dm = draw.unit(t2[0] - t1[0], t2[1] - t1[1])
        pts = [s]
        for p, d, q, e in ((s, din, t1, dm), (t2, dm, y, dk)):
            if abs(draw.turn(d, e)) > 1e-6:
                pts.append(meet((p, d), (q, e)))
        track = draw.track([*pts, x], [0.0, *[r] * (len(pts) - 1), 0.0], share=False)
        for p, rr in track.capped:
            self.issues.append(self.ring_issue(f"{cid}: arc capped to {rr:.0f} m", p))
        return {
            (ln, cid): lane(track, o - oc, 0, track.length)
            for ln, o in zip(lines, e_off, strict=True)
        }

    def ring_join(self, line: str, cid: str, k: int) -> list[Seg]:
        """Q9b: a line off its arm's block, a connector from its arm lane onto
        its entry lane ring_run outside the bar, then straight in."""
        prm = self.params
        slot = next(s for s, ln in self.slots[cid].items() if ln == line)
        y, x = self.ring_x(k, line, prm["ring_run"]), self.ring_x(k, line)
        s0, segs, cubic = self.ring_start(
            cid,
            self.offset(cid, slot),
            y,
            self.ring_in(k),
            self.joint_radius(0),
            prm["swap_r"],
        )
        if cubic:
            self.issues.append(
                self.ring_issue(f"{line}: {cid} joins entry {k} by a cubic", y)
            )
        self.cut[line, (cid, 0)] = s0
        return [*segs, (y, x, 0.0, 0, None)]

    def ring_start(
        self,
        cid: str,
        o: float,
        y: Xy,
        dy: Xy,
        rmax: float,
        rmin: float,
        ok: Callable[[list[Seg]], bool] = lambda _: True,
    ) -> tuple[float, list[Seg], bool]:
        """Where on the arm, from the disk edge out in 5 m steps, a connector
        at the largest radius that fits from its lane at offset o reaches y
        heading dy turning at most 60 deg beyond the heading change, and
        passes ok; else one from the disk edge
        turning up to 180 deg beyond. Starting outside the disk is a `ring`
        issue unless the arm is in a zip."""
        tr = self.tracks[cid]
        zipped = any(cid in z.arms for z in self.scene.hub.zips)
        s0 = 0.0
        while s0 <= self.ring_room(tr):
            segs, cubic = ring_connector(
                tr.point(s0, o), neg(tr.frame(s0)[1]), y, dy, rmax, rmin, 60, ok
            )
            if not cubic and ok(segs):
                break
            s0 += 5.0
        else:
            s0 = 0.0
            segs, cubic = ring_connector(
                tr.point(s0, o), neg(tr.frame(s0)[1]), y, dy, rmax, rmin, 180
            )
        if s0 > 0 and not zipped:
            self.issues.append(
                self.ring_issue(f"{cid}: bends from {s0:.0f} m outside the disk", y)
            )
        return s0, segs, cubic

    def ring_turn(self, line: str, cid: str, k: int) -> list[Seg]:
        """Q9c: a repeat already on its lane at the disk edge, one turn at
        joint_radius(0) onto it there (or as near as fits), straight to the
        bar."""
        tr = self.tracks[cid]
        slot = next(s for s, ln in self.slots[cid].items() if ln == line)
        o, dk, x = self.offset(cid, slot), self.ring_in(k), self.ring_x(k, line)
        r = self.joint_radius(0)
        s0 = 0.0
        while True:
            s, din = tr.point(s0, o), neg(tr.frame(s0)[1])
            v = meet((s, din), (x, dk))
            t = r * math.tan(abs(draw.turn(din, dk)) / 2)
            if v is None:
                return [(s, x, 0.0, 0, None)]
            fits = dot((v[0] - s[0], v[1] - s[1]), din) >= t
            if fits or s0 >= self.ring_room(tr):
                break
            s0 += 5.0
        if not fits:
            return self.ring_join(line, cid, k)
        self.cut[line, (cid, 0)] = s0
        track = draw.track([s, v, x], [0.0, r, 0.0], share=False)
        return lane(track, 0, 0, track.length)

    def ring_ribbon(
        self, cid: str, k: int, lines: list[str], block: bool = False
    ) -> dict[tuple[str, str], list[Seg]]:
        """Q9c: an arm's lines crossing other lines onto their lanes at entry
        k as one ribbon: one concentric turn off the arm onto a diagonal swap
        deg off the radial (inner lane at swap_r), then back onto the radial
        at swap_r, at least ring_run outside the bar. The turn off the arm is
        at the disk edge, or as near as fits; a block turns back as one,
        repeats of lanes a zipped partner owns one by one onto their lanes."""
        tr, prm, rg = self.tracks[cid], self.params, self.ring
        sw, sr = math.radians(prm["swap"]), prm["swap_r"]
        slot = {ln: s for s, ln in self.slots[cid].items()}
        off = {ln: -self.offset(cid, slot[ln]) for ln in lines}
        ac = sum(off.values()) / len(off)
        half = (max(off.values()) - min(off.values())) / 2
        target = {ln: self.ring_off[k, ln] for ln in lines}
        oc = sum(target.values()) / len(lines)
        u, n = ring.vec(45 * k), ring.left_in(k)
        c = self.frame[0]
        sg = 1 if oc > self.ring_lat(k, tr.point(0, -ac)) else -1
        gw = self.world(
            (-math.cos(sw) * u[0] + sg * math.sin(sw) * n[0],
             -math.cos(sw) * u[1] + sg * math.sin(sw) * n[1])
        )  # fmt: skip
        g = (gw[0] - c[0], gw[1] - c[1])
        ng, dk = nl(g), self.ring_in(k)
        r1 = r2 = sr + half
        t2 = (r2 if block else sr) * math.tan(sw / 2)
        run = rg.d[k] + prm["ring_run"]

        def radial(p: Xy) -> float:
            q = self.uv(p)
            return q[0] * u[0] + q[1] * u[1]

        def back(p: Xy, o: float, at: float) -> Xy:
            """Where the diagonal through p, o left of the ribbon's middle,
            meets the radial at offset at."""
            q = (p[0] + ng[0] * o, p[1] + ng[1] * o)
            hit = meet((q, g), (self.world(ring.crossing(k, at, 0.0)), dk))
            assert hit is not None
            return hit

        s0 = 0.0
        while True:
            s, din = tr.point(s0, -ac), neg(tr.frame(s0)[1])
            t1 = r1 * math.tan(abs(draw.turn(din, g)) / 2)
            v1 = (s[0] + din[0] * t1, s[1] + din[1] * t1)
            if block:
                v2 = {ln: back(v1, 0.0, oc) for ln in lines}
            else:
                v2 = {ln: back(v1, off[ln] - ac, target[ln]) for ln in lines}
            fits = all(
                dot((v[0] - v1[0], v[1] - v1[1]), g) >= t1 + t2
                and radial(v) - t2 >= run - 1e-6
                for v in v2.values()
            )
            if fits or s0 >= self.ring_room(tr):
                break
            s0 += 5.0
        if not fits:
            self.issues.append(self.ring_issue(f"{cid}: ribbon does not fit", s))
            return {(ln, cid): self.ring_join(ln, cid, k) for ln in lines}
        zipped = any(cid in z.arms for z in self.scene.hub.zips)
        if s0 > 0 and not zipped:
            self.issues.append(
                self.ring_issue(f"{cid}: bends from {s0:.0f} m outside the disk", s)
            )
        for ln in lines:
            self.cut[ln, (cid, 0)] = s0
        if block:
            v = next(iter(v2.values()))
            x = self.world(ring.crossing(k, oc, rg.d[k]))
            track = draw.track([s, v1, v, x], [0.0, r1, r2, 0.0], share=False)
            return {
                (ln, cid): lane(track, target[ln] - oc, 0, track.length) for ln in lines
            }
        along = {ln: dot((v[0] - v1[0], v[1] - v1[1]), g) - t2 for ln, v in v2.items()}
        top = max(along.values()) + 1
        track = draw.track(
            [s, v1, (v1[0] + g[0] * top, v1[1] + g[1] * top)],
            [0.0, r1, 0.0],
            share=False,
        )
        out = {}
        for ln in lines:
            p = (v2[ln][0] - g[0] * t2, v2[ln][1] - g[1] * t2)
            bk = draw.track(
                [p, v2[ln], self.ring_x(k, ln)], [0.0, sr, 0.0], share=False
            )
            out[ln, cid] = lane(
                track, off[ln] - ac, 0, math.dist(s, v1) + along[ln]
            ) + lane(bk, 0, 0, bk.length)
        return out

    def ring_inner(self, line: str, ka: int, kb: int, k: int) -> list[Seg]:
        """Q8: in radially from entry ka, one fillet of rank k, out radially
        at kb; straight, or an S, between opposite entries."""
        xa, xb = self.ring_x(ka, line), self.ring_x(kb, line)
        da, db = self.ring_in(ka), neg(self.ring_in(kb))
        if ring.turn(ka, kb) == 0:
            if abs(dot((xb[0] - xa[0], xb[1] - xa[1]), nl(da))) < 1e-6:
                return [(xa, xb, 0.0, 0, None)]
            segs, _ = ring_connector(
                xa, da, xb, db, self.joint_radius(0), self.params["swap_r"]
            )
            return segs
        tr = draw.track(
            [xa, meet((xa, da), (xb, db)), xb],
            [0.0, self.joint_radius(k) - self.ring.shrink, 0.0],
            share=False,
        )
        for p, r in tr.capped:
            self.issues.append(
                self.ring_issue(f"{line}: inner arc capped to {r:.0f} m", p)
            )
        return lane(tr, 0, 0, tr.length)

    def ring_z(self, hub: Hub) -> list[tuple[str, str]]:
        """Q10: per pair of lines crossing in the hub, a stopping line over
        one that does not, then more trips (one order for the whole hub, so
        no cycles)."""
        # Each line's hub paths as polylines, a hand path once per direction.
        segs: dict[str, list[list[Xy]]] = {}
        drawn = [sg for (_, e1, e2), sg in self.hand.items() if e1 < e2]
        keys = [k[0] for k in self.hand if k[1] < k[2]]
        for ln, sg in [
            *zip(keys, drawn, strict=True),
            *((k[0], sg) for k, sg in self.hand_end.items()),
        ]:
            segs.setdefault(ln, []).append([q for q, _ in draw.sample(sg, 2)])
        lines = {ln.id: ln for ln in self.scene.lines}

        def key(ln: str) -> tuple[bool, int]:
            return ln in self.ring.stops, lines[ln].trips

        out: list[tuple[str, str]] = []
        for a, b in combinations(sorted(segs), 2):
            if not any(draw.cross(pa, pb) for pa in segs[a] for pb in segs[b]):
                continue
            hi, lo = (a, b) if key(a) > key(b) else (b, a)
            out.append((hi, lo))
        return out

    def ring_transfers(self) -> list[Placed]:
        """Q7: bars as chords of the stop circle, consecutive bars around it
        joined by arcs of it from their facing outer lines, skipping the
        widest gap."""
        rg, c = self.ring, self.frame[0]
        lines = {ln.id: ln for ln in self.scene.lines}
        ks = sorted(rg.bars)
        slots = {}
        for k in ks:
            on = sorted(
                ((lines[ln], o) for ln, o in rg.lanes[k] if ln in rg.bars[k]), key=by_o
            )
            sl = Slot(
                "ring", self.world(ring.crossing(k, 0.0, rg.d[k])), self.ring_in(k), on
            )
            slots[k] = sl
            self.slot_ends(sl)
        if len(ks) > 1:
            gaps = [((ks[(i + 1) % len(ks)] - k) % 8 or 8, i) for i, k in enumerate(ks)]
            start = (max(gaps)[1] + 1) % len(ks)
            ks = ks[start:] + ks[:start]
        hid = self.scene.hub.id
        out = []
        for i, k in enumerate(ks):
            self.express(f"{hid}", slots[k])
            if i == 0 and len(ks) > 1:
                continue
            if len(ks) == 1:
                p = slots[k].p
                arc, ends, colors = (
                    [(p, p, 0.0, 0, None)],
                    (p, p),
                    (slots[k].lines[0][0].color,) * 2,
                )
                mine = [slots[k]]
            else:
                j = ks[i - 1]
                # Toward a larger angle is a bar's right side (lowest offset).
                la, lb = slots[j].lines[0], slots[k].lines[-1]
                a, b = self.ring_x(j, la[0].id), self.ring_x(k, lb[0].id)
                swing = draw.turn(
                    (a[0] - c[0], a[1] - c[1]), (b[0] - c[0], b[1] - c[1])
                )
                arc = draw.arc(a, b, c, rg.r, 1 if swing > 0 else -1, abs(swing))
                ends, colors = (a, b), (la[0].color, lb[0].color)
                mine = [slots[j], slots[k]] if i == 1 else [slots[k]]
            out.append(
                Placed(
                    Transfer(f"{hid}-{i}", f"hub {hid}"),
                    None,
                    {},
                    "ring",
                    arc,
                    ends,
                    colors,
                    mine,
                )
            )
        return out


def ring_connector(
    p1: Xy,
    d1: Xy,
    p2: Xy,
    d2: Xy,
    rmax: float,
    rmin: float,
    loop: float = 60,
    ok: Callable[[list[Seg]], bool] = lambda _: True,
) -> tuple[list[Seg], bool]:
    """A connector at the largest radius from rmax down to rmin (0.7 steps)
    that fits within loop deg beyond the heading change and passes ok, else
    connector's own pick."""
    r = rmax
    while r >= rmin:
        segs, cubic = connector(p1, d1, p2, d2, r, r, loop)
        if not cubic and ok(segs):
            return segs, False
        r *= 0.7
    return connector(p1, d1, p2, d2, rmax, rmin, loop)
