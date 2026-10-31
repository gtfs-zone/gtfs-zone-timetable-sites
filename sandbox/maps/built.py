"""A scene built for drawing: tracks, junctions, line paths, stops served
and termini. Hub and transfer methods come from the mixins in hand.py,
ring_draw.py and transfers.py."""

import math

from sandbox.maps import draw
from sandbox.maps.draw import Seg, Track, lane
from sandbox.maps.geo import Xy
from sandbox.maps.geom import (
    End,
    Geo,
    Junction,
    Link,
    arm_shift,
    bases,
    classify,
    link_segs,
    neg,
    set_cuts,
    side,
    slide_out,
)
from sandbox.maps.hand import HandMixin
from sandbox.maps.ring_draw import RingMixin
from sandbox.maps.scene import (
    Lane,
    Line,
    Scene,
    Stop,
    Transfer,
)
from sandbox.maps.stages import Issue
from sandbox.maps.transfers import TransferMixin


class Built(HandMixin, RingMixin, TransferMixin):
    """A scene's tracks, junctions, line paths, stops served and termini."""

    def __init__(
        self,
        scene: Scene,
        params: dict,
        tracks: dict[str, Track] | None = None,
        paths: bool = True,
        free: bool = False,
    ) -> None:
        """tracks: given tracks for some corridors, in world m (their pts
        still name the corridor's ends). paths False stops after a ring
        hub's layout (Q1-Q6). free: every node of 3 or more ends is a free
        node (per-line connectors at real angles), corridors crossing away
        from nodes are left to z-order, a corridor too short for its cuts
        gets them shrunk (`room` issue), and a line ending where no stop
        is ends flat (`open`)."""
        w, c, corner = params["width"], params["casing"], params["corner"]
        self.scene = scene
        self.params = params
        self.free = free
        self.pitch = w + c
        ox, oy = scene.origin
        self.slots: dict[str, dict[int, str]] = {k.id: {} for k in scene.corridors}
        self.lane: dict[tuple[str, str], Lane] = {}  # (line, corridor) -> lane
        for line in scene.lines:
            for ln in line.lanes:
                if (line.id, ln.corridor) in self.lane:
                    raise ValueError(
                        f"{scene.id}: {line.id} has two lanes on {ln.corridor}"
                    )
                self.lane[line.id, ln.corridor] = ln
                taken = self.slots[ln.corridor]
                if ln.slot in taken:
                    raise ValueError(
                        f"{scene.id}: {line.id}, {taken[ln.slot]} share"
                        f" {ln.corridor} slot {ln.slot}"
                    )
                taken[ln.slot] = line.id
        self.corridor = {k.id: k for k in scene.corridors}
        self.given = set(tracks or ())  # map corridors: they cross elsewhere
        self.radius: dict[str, float] = {}
        self.tracks: dict[str, Track] = {}
        self.pts: dict[str, list[Xy]] = {}
        self.issues: list[Issue] = []
        for k in scene.corridors:
            n = len(self.slots[k.id])
            if sorted(self.slots[k.id]) != list(range(n)):
                raise ValueError(f"{scene.id}: slots of {k.id} are not 0..{n - 1}")
            self.radius[k.id] = corner + (n * w + (n - 1) * c) / 2
            dx, dy = self.arm_shift(k.id)
            self.pts[k.id] = pts = [(x + ox + dx, y + oy + dy) for x, y in k.pts]
            if tracks is not None and k.id in tracks:
                self.tracks[k.id] = tr = tracks[k.id]
            else:
                self.tracks[k.id] = tr = draw.track(pts, self.radius[k.id])
            for (x, y), r in tr.capped:
                self.issues.append(
                    Issue(
                        "corner",
                        f"{scene.id}/{k.id}: corner radius {r:.0f} m, under"
                        f" {self.radius[k.id]:.0f} m",
                        None,
                        (x - 50, y - 50, x + 50, y + 50),
                    )
                )
        self.node_p = {n.id: (n.p[0] + ox, n.p[1] + oy) for n in scene.nodes}
        self.at_node: dict[End, str] = {}
        for k in scene.corridors:
            for e, nid, q in (
                ((k.id, 0), k.a, self.pts[k.id][0]),
                ((k.id, 1), k.b, self.pts[k.id][-1]),
            ):
                if nid is None:
                    continue
                if nid not in self.node_p or math.dist(self.node_p[nid], q) > 1e-6:
                    raise ValueError(
                        f"{scene.id}: {k.id} end {'ab'[e[1]]} is not at node {nid}"
                    )
                self.at_node[e] = nid
        # Line id -> (end, end, node) per link.
        self.links = {line.id: self.line_links(line) for line in scene.lines}
        self.base: dict[str, float] = {k.id: 0.0 for k in scene.corridors}
        self.junctions = {n.id: self.junction(n.id) for n in scene.nodes}
        self.set_bases()
        self.geo = Geo(
            scene.id,
            self.tracks,
            self.radius,
            {
                cid: {line: self.offset(cid, slot) for slot, line in taken.items()}
                for cid, taken in self.slots.items()
            },
            params,
        )
        # (line id, end) -> m from the node to where the line's lane stops.
        self.cut: dict[tuple[str, End], float] = {}
        for j in self.junctions.values():
            self.set_cuts(j)
        # (line id, end, end) -> hand path segs from the first end's lane.
        self.hand: dict[tuple[str, End, End], list[Seg]] = {}
        # (line id, end) -> segs from the lane end to where it ends in the hub.
        self.hand_end: dict[tuple[str, End], list[Seg]] = {}
        self.hand_caps: list[tuple[str, Xy, Xy]] = []  # line id, point, heading
        self.runs_on = {k.id for k in scene.corridors if k.runs_on}
        self.ring_over: list[tuple[str, str]] = []
        if scene.hub is not None and scene.hub.ring:
            self.ring_layout(scene.hub)
            if not paths:
                return
            self.ring_paths(scene.hub)
        elif scene.hub is not None:
            self.hand_paths(scene.hub)
        # Line id -> [(corridor, offset, s from, s to)] of its lanes.
        self.spans: dict[str, list[tuple[str, float, float, float]]] = {}
        self.short: set[str] = set()  # free: corridors whose cuts were shrunk
        # Free: (line id, corridor, end) ending flat where no stop is.
        self.open: set[tuple[str, str, int]] = set()
        # Line id -> [(corridor, end it enters by)] in drawing order.
        self.travel: dict[str, list[tuple[str, int]]] = {}
        # Line id -> its chains of lanes and links, one path each.
        self.paths: dict[str, list[list[Seg]]] = {}
        for line in scene.lines:
            self.spans[line.id] = [self.span(line, ln) for ln in line.lanes]
            self.paths[line.id] = self.line_paths(line)
        self.slid = self.slide_stops()
        self.crossings = [] if free else self.find_crossings()
        self.swaps = self.find_swaps()
        self.order = self.z_order()
        self.placed = [self.place(t, params) for t in scene.transfers]
        if scene.hub is not None and scene.hub.transfer is not None:
            self.placed.append(self.hand_transfer(scene.hub.transfer))
        # Lines ending at a core slot: (point, heading past it, (line, offset)).
        self.slot_caps: list[tuple[Xy, Xy, list[tuple[Line, float]]]] = []
        self.expressed: set[tuple[float, float, str]] = set()  # (bar x, y, line)
        if scene.hub is not None:
            for ct in scene.hub.transfers:
                self.placed.append(self.core_transfer(ct))
        if scene.hub is not None and scene.hub.ring:
            self.placed += self.ring_transfers()
        # Line id -> its primary stop and the stops it serves past it.
        self.secondary: dict[str, tuple[Stop, set[str]]] = {}
        for line in scene.lines:
            if line.primary is not None:
                self.secondary[line.id] = self.past_primary(line)

    def arm_shift(self, cid: str) -> Xy:
        return arm_shift(self.scene.hub, cid, self.pitch)

    def centered(self, cid: str, slot: int) -> float:
        return ((len(self.slots[cid]) - 1) / 2 - slot) * self.pitch

    def offset(self, cid: str, slot: int) -> float:
        given = self.corridor[cid].offsets
        if given:
            return given[slot]
        return self.base[cid] + self.centered(cid, slot)

    def off(self, line: Line, cid: str) -> float:
        return self.offset(cid, self.lane[line.id, cid].slot)

    def v_in(self, e: End, line: Line) -> float:
        """The line's offset left of travel into the node along e."""
        return side(e) * self.off(line, e[0])

    def heading(self, e: End) -> Xy:
        """The corridor's direction out of its node at e."""
        tr = self.tracks[e[0]]
        return neg(tr.frame(tr.length)[1]) if e[1] else tr.frame(0)[1]

    def line_links(self, line: Line) -> list[tuple[End, End, str]]:
        own = {ln.corridor for ln in line.lanes}
        out = []
        for x, y in line.links or ():
            if x not in own or y not in own:
                raise ValueError(
                    f"{self.scene.id}: {line.id} links {x} -> {y}, not lanes of it"
                )
            shared = [
                (ex, ey)
                for ex in ((x, 0), (x, 1))
                for ey in ((y, 0), (y, 1))
                if ex in self.at_node and self.at_node[ex] == self.at_node.get(ey)
            ]
            if len(shared) != 1:
                raise ValueError(
                    f"{self.scene.id}: {line.id} goes {x} -> {y}, which share"
                    f" {len(shared)} nodes"
                )
            ex, ey = shared[0]
            out.append((ex, ey, self.at_node[ex]))
        return out

    def node_links(self, nid: str) -> list[tuple[Line, End, End]]:
        return [
            (line, x, y)
            for line in self.scene.lines
            for x, y, n in self.links[line.id]
            if n == nid
        ]

    def junction(self, nid: str) -> Junction:
        """The node's kind, through pairs and forced end directions."""
        ends = [e for e, n in self.at_node.items() if n == nid]
        if self.free and len(ends) >= 3:
            heading = {e: self.heading(e) for e in ends}
            return Junction(nid, self.node_p[nid], "free", ends, heading, heading, [])
        try:
            return classify(
                nid,
                self.node_p[nid],
                ends,
                {e: self.heading(e) for e in ends},
                self.link_tuples(nid),
                {e: self.tracks[e[0]].length for e in ends},
                self.params["fork"],
                self.params["straight"],
            )
        except ValueError as e:
            raise ValueError(f"{self.scene.id}: {e}") from None

    def set_bases(self) -> None:
        """Base offsets so lines going through a through pair keep their
        offset (see `bases`); any conflict raises."""
        through = [
            (a, b, [ln.id for ln, x, y in self.node_links(j.node) if {x, y} == {a, b}])
            for j in self.junctions.values()
            for a, b in j.through
        ]
        trips = {line.id: line.trips for line in self.scene.lines}
        base, conflicts = bases(
            through,
            {k: len(v) for k, v in self.slots.items()},
            {key: ln.slot for key, ln in self.lane.items()},
            self.pitch,
            lambda line, a, b: trips[line],
        )
        self.base.update(base)
        for c in conflicts:
            if c.kind == "spacing":
                raise ValueError(
                    f"{self.scene.id}: lines through {self.at_node[c.a]} change"
                    f" order or spacing from {c.a[0]} to {c.b[0]}"
                )
            raise ValueError(f"{self.scene.id}: through offsets on {c.b[0]} disagree")

    def link_tuples(self, nid: str) -> list[Link]:
        return [(ln.id, ln.trips, x, y) for ln, x, y in self.node_links(nid)]

    def set_cuts(self, j: Junction) -> None:
        """Where each line's lanes stop short of the node."""
        self.cut.update(set_cuts(self.geo, j, self.link_tuples(j.node)))

    def span(self, line: Line, ln: Lane) -> tuple[str, float, float, float]:
        cid = ln.corridor
        tr = self.tracks[cid]
        cut = self.cut.get((line.id, (cid, 0)))
        sa = min(ln.start, tr.length) if cut is None else cut
        cut = self.cut.get((line.id, (cid, 1)))
        sb = min(ln.end, tr.length) if cut is None else tr.length - cut
        if sb <= sa and self.free:
            # Both cuts shrink in proportion to leave 1 m of lane.
            k = (tr.length - 1) / (sa + tr.length - sb)
            sa, sb = sa * k, tr.length - (tr.length - sb) * k
            if cid not in self.short:
                self.short.add(cid)
                (x1, y1), (x2, y2) = self.pts[cid][0], self.pts[cid][-1]
                self.issues.append(
                    Issue(
                        "room",
                        f"{self.scene.id}/{cid}: {tr.length:.0f} m, its turns"
                        f" need {tr.length / k:.0f} m",
                        None,
                        (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
                    )
                )
        if sb <= sa:
            raise ValueError(f"{self.scene.id}: {line.id} has no room on {cid}")
        return cid, self.off(line, cid), sa, sb

    def lane_end(self, line: Line, e: End, into: bool) -> tuple[Xy, Xy]:
        """The line's lane end at e and its heading into the node, or out of
        it."""
        _, o, sa, sb = next(sp for sp in self.spans[line.id] if sp[0] == e[0])
        tr = self.tracks[e[0]]
        s = sb if e[1] else sa
        t = tr.frame(s)[1]
        d = t if e[1] else neg(t)
        return tr.point(s, o), d if into else neg(d)

    def link_segs(self, line: Line, e1: End, e2: End) -> list[Seg]:
        """From the line's lane end at e1 across the node to its lane at e2
        (see `link_segs`), or its hand path."""
        if (line.id, e1, e2) in self.hand:
            return self.hand[line.id, e1, e2]
        j = self.junctions[self.at_node[e1]]
        parts = link_segs(
            self.geo,
            j,
            line.id,
            e1,
            e2,
            self.lane_end(line, e1, True),
            self.lane_end(line, e2, False),
            (self.cut.get((line.id, e1), 0.0), self.cut.get((line.id, e2), 0.0)),
        )
        out: list[Seg] = []
        for segs, cubic in parts:
            if cubic:
                (x1, y1), (x2, y2) = segs[0][0], segs[-1][1]
                self.issues.append(
                    Issue(
                        "connector",
                        f"{self.scene.id}/{line.id}: {e1[0]} -> {e2[0]} is a cubic",
                        self.line_id(line),
                        (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)),
                    )
                )
            out += segs
        return out

    def line_paths(self, line: Line) -> list[list[Seg]]:
        """The line's chains from its first lane: at a branch the first link
        goes on, the others start chains of their own at the branch."""
        sid = self.scene.id
        spans = {sp[0]: sp for sp in self.spans[line.id]}
        nxt: dict[End, list[End]] = {}
        for x, y, _ in self.links[line.id]:
            nxt.setdefault(x, []).append(y)
            nxt.setdefault(y, []).append(x)
        first = line.lanes[0].corridor
        # a line with no free end (a ring) starts at its first lane's a end
        entry = next((k for k in (0, 1) if (first, k) not in nxt), 0)
        out: list[list[Seg]] = []
        travel = self.travel[line.id] = []

        def walk(cid: str, entry: int, segs: list[Seg]) -> None:
            if any(k == cid for k, _ in travel):
                if (cid, entry) in nxt and segs:
                    out.append(segs)  # a link onto a lane already drawn
                    return
                raise ValueError(f"{sid}: {line.id} reaches {cid} twice")
            travel.append((cid, entry))
            _, o, sa, sb = spans[cid]
            # A given corridor's lanes are drawn by the map, not here.
            part = [] if cid in self.given else lane(self.tracks[cid], o, sa, sb)
            inward = self.hand_end.get((line.id, (cid, entry)))
            if inward is not None and not segs:
                segs = draw.reverse(inward)
            segs = segs + (draw.reverse(part) if entry else part)
            ahead = nxt.get((cid, 1 - entry), [])
            if not ahead:
                segs = segs + self.hand_end.get((line.id, (cid, 1 - entry)), [])
                out.append(segs)
            for i, e in enumerate(ahead):
                link = self.link_segs(line, (cid, 1 - entry), e)
                walk(e[0], e[1], segs + link if i == 0 else link)

        walk(first, entry, [])
        while len(travel) < len(line.lanes):
            # A further chain no link joins to the first, from a free end.
            done = {k for k, _ in travel}
            start = next(
                (
                    (ln.corridor, k)
                    for ln in line.lanes
                    if ln.corridor not in done
                    for k in (0, 1)
                    if (ln.corridor, k) not in nxt
                ),
                None,
            )
            if start is not None:
                walk(*start, [])
                continue
            # Else one linked to a lane already drawn, from that link.
            x, y = next(
                (
                    (x, y)
                    for a, b, _ in self.links[line.id]
                    for x, y in ((a, b), (b, a))
                    if x[0] in done and y[0] not in done
                ),
                (None, None),
            )
            if x is None or y is None:
                raise ValueError(f"{sid}: {line.id} has lanes no link reaches")
            walk(y[0], y[1], self.link_segs(line, x, y))
        return out

    def slide_stops(self) -> dict[str, float]:
        """s of stops slid out of a trim to where every line drawn there is
        on its lane, in order, each 2 x marker + border past the last."""
        gap = 2 * self.params["marker"] + self.params["border"]
        out: dict[str, float] = {}
        for k in self.scene.corridors:
            tr = self.tracks[k.id]
            stops = sorted(
                (st for st in self.scene.stops if st.corridor == k.id),
                key=lambda st: min(st.s, tr.length),
            )
            spans = [
                (sa, sb)
                for line in self.scene.lines
                for cid, _, sa, sb in self.spans[line.id]
                if cid == k.id
            ]
            lo = max((sa for sa, _ in spans), default=0.0)
            hi = min((sb for _, sb in spans), default=tr.length)
            if k.id in self.short:
                # Shrunk cuts: stops stay inside the lane left between them.
                for st in stops:
                    out[st.id] = min(max(min(st.s, tr.length), lo), hi)
                continue
            for end in (0, 1):
                e = (k.id, end)
                if e not in self.at_node:
                    continue
                lims = [
                    sb if end else sa
                    for line in self.scene.lines
                    for cid, _, sa, sb in self.spans[line.id]
                    if cid == k.id and (line.id, e) in self.cut
                ]
                if not lims:
                    continue
                ss = [min(st.s, tr.length) for st in stops]
                clear = min(lims) if end else max(lims)
                for i, to in slide_out(ss, end, clear, gap).items():
                    st, s = stops[i], ss[i]
                    # more stops than the lane holds pile up at its far end
                    to = min(max(to, lo), hi)
                    out[st.id] = to
                    if abs(to - s) > self.params["slide"]:
                        x, y = tr.frame(to)[0]
                        self.issues.append(
                            Issue(
                                "slide",
                                f"{self.scene.id}/{st.id}: slid {abs(to - s):.0f} m"
                                f" out of the trim at {self.at_node[e]}, over"
                                f" {self.params['slide']:g} m",
                                f"s:{self.scene.id}:{st.id}",
                                (x - 50, y - 50, x + 50, y + 50),
                            )
                        )
        return out

    def along(self, line: Line, cid: str, s: float) -> float:
        """Length along the line's lanes, in drawing order, to s on corridor
        cid."""
        done = 0.0
        spans = {sp[0]: sp for sp in self.spans[line.id]}
        for k, entry in self.travel[line.id]:
            _, _, sa, sb = spans[k]
            if k == cid and sa - 1e-6 <= s <= sb + 1e-6:
                return done + (sb - s if entry else s - sa)
            done += sb - sa
        raise ValueError(f"{self.scene.id}: {line.id} is not drawn on {cid} s={s:g}")

    def past_primary(self, line: Line) -> tuple[Stop, set[str]]:
        """The line's primary stop and the ids of stops it serves past it."""
        if len(self.paths[line.id]) > 1:
            raise ValueError(f"{self.scene.id}: {line.id} branches and has a primary")
        by_id = {st.id: st for st in self.scene.stops}
        primary = by_id.get(line.primary or "")
        if primary is None:
            raise ValueError(f"{self.scene.id}: {line.id} primary {line.primary}?")
        ats = {}
        for st in self.scene.stops:
            if any(ln.id == line.id for ln, _ in self.served(st)):
                ats[st.id] = self.along(line, st.corridor, self.stop_s(st))
        if primary.id not in ats:
            raise ValueError(f"{self.scene.id}: {line.id} does not serve {primary.id}")
        past = {sid for sid, a in ats.items() if a > ats[primary.id] + 1e-6}
        if not past:
            raise ValueError(f"{self.scene.id}: {line.id} ends at its primary stop")
        return primary, past

    def transfer_id(self, t: Transfer) -> str:
        return f"t:{self.scene.id}:{t.id}"

    def line_id(self, line: Line) -> str:
        return f"l:{self.scene.id}:{line.id}"

    def stop_s(self, stop: Stop) -> float:
        return self.slid.get(stop.id, min(stop.s, self.tracks[stop.corridor].length))

    def served(self, stop: Stop) -> list[tuple[Line, float]]:
        """Lines serving the stop, with their offsets there."""
        s = self.stop_s(stop)
        out = []
        for line in self.scene.lines:
            for cid, o, sa, sb in self.spans[line.id]:
                if cid != stop.corridor:
                    continue
                inside = sa - 1e-6 <= s <= sb + 1e-6
                if stop.lines is None and inside:
                    out.append((line, o))
                elif stop.lines is not None and line.id in stop.lines:
                    if not inside:
                        raise ValueError(
                            f"{self.scene.id}: {line.id} is not drawn at {stop.id}"
                        )
                    out.append((line, o))
        if not out:
            raise ValueError(f"{self.scene.id}: no line drawn at {stop.id}")
        return out

    def termini(self) -> list[tuple[Stop, Xy, Xy, list[tuple[Line, float]]]]:
        """Per stop and end direction: the stop, its point, the heading past
        the end, and the lines ending there with offsets left of it."""
        ends: dict[tuple[str, bool], list[tuple[Line, float]]] = {}
        stops = {(st.corridor, self.stop_s(st)): st for st in self.scene.stops}
        for line in self.scene.lines:
            for cid, o, sa, sb in self.spans[line.id]:
                for end, s in ((0, sa), (1, sb)):
                    if (line.id, (cid, end)) in self.cut:
                        continue
                    if end and cid in self.runs_on:
                        continue
                    st = next(
                        (
                            v
                            for (k, ks), v in stops.items()
                            if k == cid and abs(ks - s) < 1e-6
                        ),
                        None,
                    )
                    if st is None and self.free:
                        self.open.add((line.id, cid, end))
                        continue
                    if st is None:
                        raise ValueError(
                            f"{self.scene.id}: {line.id} ends at {cid} s={s:g}"
                            " with no stop"
                        )
                    ends.setdefault((st.id, bool(end)), []).append(
                        (line, o if end else -o)
                    )
        out = []
        by_id = {st.id: st for st in self.scene.stops}
        for (sid, forward), lines in ends.items():
            st = by_id[sid]
            p, t = self.tracks[st.corridor].frame(self.stop_s(st))
            d = t if forward else (-t[0], -t[1])
            out.append((st, p, d, lines))
        return out
