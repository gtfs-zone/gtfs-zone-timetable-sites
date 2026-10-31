"""A skeleton hub as a hand scene (hub_scenes.py source) with its ring hub:
arms straight from their real entry at r (heading HEADING m past it), ARM
m long, ending flat; each arm's next stop; the real streets and the stops
inside the disk as the reference layer. Run by `server.py hub <node>`."""

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import pairwise

from sandbox.maps import hub as hub_frame
from sandbox.maps.corridors import COMPASS, Corridors
from sandbox.maps.draw import Track
from sandbox.maps.geo import Xy
from sandbox.maps.match import Matched, Piece, colors
from sandbox.maps.raw import Raw
from sandbox.maps.scene import Zip
from sandbox.maps.skeleton import Hub

ARM = 300  # m past the entry
HEADING = 60  # m past the entry to take an arm's heading from
STEP = 20  # m between reference street points


@dataclass
class ArmOut:
    id: str
    cid: str
    entry: Xy  # around the disk center
    heading: float
    slots: tuple[str, ...]  # route ids left to right facing out
    zip: str | None = None  # trunk corridor id
    end: int = 0  # the corridor's end at the hub, or at its zip fork
    s: float = 0.0  # m along the corridor from that end to the entry


@dataclass
class HubX:
    """A skeleton hub's arms, links and stops as extracted (E1-E4)."""

    node: int
    hub: Hub
    name: str
    arms: list[ArmOut]
    zips: list[tuple[list[ArmOut], float]]
    # (route, arm a, arm b or None, trips)
    links: list[list]
    routes: list[str]
    trips: dict[str, int]
    serving: list[str]  # route ids stopping inside the disk
    inside: list[tuple[float, str]]  # (m from the center, stop id) in the disk
    arm_stops: list[tuple[str, str, str, int, tuple[str, ...]]]
    refs: list[tuple[Xy, ...]]
    notes: list[str] = field(default_factory=list)

    def hub_in(self, line_id: Callable[[str], str]) -> hub_frame.HubIn:
        return hub_frame.HubIn(
            str(self.node),
            self.name,
            (0.0, 0.0),
            round(self.hub.r, 1),
            tuple(
                hub_frame.Arm(
                    a.id, a.entry, round(a.heading, 1), tuple(map(line_id, a.slots))
                )
                for a in self.arms
            ),
            tuple((line_id(r), a, b) for r, a, b, _ in self.links),
            {line_id(r): t for r, t in self.trips.items()},
            tuple(Zip(tuple(b.id for b in bs), th) for bs, th in self.zips),
            tuple(sorted(line_id(r) for r in self.serving)),
        )


def along(tr: Track, end: int, x: float) -> Xy:
    """The centerline point x m from the track's end (0 a, 1 b)."""
    x = min(max(x, 0.0), tr.length)
    return tr.point(x if end == 0 else tr.length - x, 0)


def deg(p: Xy, q: Xy) -> float:
    return math.degrees(math.atan2(-(q[1] - p[1]), q[0] - p[0]))


def compass(heading: float) -> str:
    return COMPASS[round((90 - heading) / 45) % 8].lower()


def hub_input(
    node: int,
    raw: Raw,
    co: Corridors,
    names: dict[str, str],
    short: dict[str, str],
    params: dict,
) -> HubX:
    """Skeleton hub node's arms, links and stops (E1-E4), with notes on
    what it leaves out."""
    matched: Matched = co.ordered.matched
    sk = matched.skeleton
    h = sk.hubs[node]
    c = h.xy
    forks = {f for f, hh in sk.forks.items() if hh == node}
    notes: list[str] = []

    def rel(p: Xy) -> Xy:
        return round(float(p[0] - c[0]), 1), round(float(p[1] - c[1]), 1)

    def ends_at(n: int) -> list[tuple[str, int]]:
        return sorted(e for e, m in co.at_node.items() if m == n)

    def hub_ends() -> list[tuple[str, int]]:
        return ends_at(node)

    # Matched pieces that get past the disk edge, per edge their routes, and
    # per route and edge the nearest a piece end comes to the center.
    leaving: set[tuple[str, Piece]] = set()
    out_of_disk: dict[int, set[str]] = {}
    nearest: dict[tuple[str, int], float] = {}

    def near(pc: Piece, s: float) -> bool:
        return math.dist(matched.net.at(pc.edge, s), c) <= h.r + params["corner"]

    for p in raw.patterns:
        runs = [run for run in matched.matches[p.id].runs if run]
        # A gap from just outside the disk on one edge to just outside it on
        # another went through the hub: its ends are no visit.
        hop: set[tuple[int, int]] = set()
        for r1, r2 in pairwise(runs):
            a, b = r1[-1], r2[0]
            if a.edge != b.edge and near(a, a.s1) and near(b, b.s0):
                hop |= {(id(a), 1), (id(b), 0)}
        for run in runs:
            for pc in run:
                ends = [matched.net.at(pc.edge, s) for s in (pc.s0, pc.s1)]
                d = min(math.dist(q, c) for q in ends)
                key = (p.route_id, pc.edge)
                nearest[key] = min(nearest.get(key, math.inf), d)
                if any(
                    math.dist(q, c) > h.r and (id(pc), i) not in hop
                    for i, q in enumerate(ends)
                ):
                    leaving.add((p.id, pc))
                    out_of_disk.setdefault(pc.edge, set()).add(p.route_id)
        # A walk that starts or ends in the disk while its first or last stop
        # lies past r + corner, and the shape reaches that stop (not cut by
        # the raster), went on off the skeleton: that piece leaves.
        parts = [pt for pt in matched.matches[p.id].parts if pt]
        if not runs or not parts:
            continue
        for pc, s, stop, tip in (
            (runs[0][0], runs[0][0].s0, p.stop_ids[0], parts[0][0].xy),
            (runs[-1][-1], runs[-1][-1].s1, p.stop_ids[-1], parts[-1][-1].xy),
        ):
            if (
                math.dist(matched.net.at(pc.edge, s), c) <= h.r
                and math.dist(raw.stops[stop], c) > h.r + params["corner"]
                and math.dist(raw.stops[stop], tip) <= params["corner"]
            ):
                leaving.add((p.id, pc))
                out_of_disk.setdefault(pc.edge, set()).add(p.route_id)

    def slots_out(cid: str, end: int) -> tuple[str, ...]:
        """Slots facing out, without routes that stay inside the disk."""
        s = co.slots[cid]
        out = out_of_disk.get(int(cid), set())
        for r in s:
            if r not in out:
                notes.append(f"{short.get(r, r)} stays inside the disk on {cid}")
        return tuple(r for r in (s if end == 0 else reversed(s)) if r in out)

    arms: list[ArmOut] = []
    zips: list[tuple[list[ArmOut], float]] = []
    for cid, end in hub_ends():
        tr = co.tracks[cid]
        other = co.at_node.get((cid, 1 - end))
        if other in forks:
            f = sk.nodes[other].xy
            zarms = []
            for bcid, bend in ends_at(other):
                if bcid == cid:
                    continue
                btr = co.tracks[bcid]
                e = along(btr, bend, 0)
                hd = deg(e, along(btr, bend, HEADING))
                a = ArmOut("", bcid, rel(e), hd, slots_out(bcid, bend), cid, bend, 0.0)
                arms.append(a)
                zarms.append(a)
            # Left to right facing out: by turn from the trunk, left first.
            th = deg(c, f)
            zarms.sort(key=lambda a: -((a.heading - th + 180) % 360 - 180))
            zips.append((zarms, round(th, 1)))
            continue
        steps = (x / 2 for x in range(int(tr.length * 2)))
        x = next((x for x in steps if math.dist(along(tr, end, x), c) >= h.r), None)
        if x is None:
            notes.append(f"corridor {cid} ends inside the disk")
            continue
        e = along(tr, end, x)
        hd = deg(e, along(tr, end, x + HEADING))
        arms.append(ArmOut("", cid, rel(e), hd, slots_out(cid, end), None, end, x))
    seen: dict[str, int] = {}
    for a in sorted(arms, key=lambda a: a.cid):
        base = compass(a.heading)
        seen[base] = seen.get(base, 0) + 1
        a.id = base if seen[base] == 1 else f"{base}{seen[base]}"
    arm_by_id = {a.id: a for a in arms}

    # Hub links from matched walks: arms a pattern's pieces visit one after
    # another, with no other edge between (zip trunks and arms the route has
    # no lane on skipped), joined; trips summed over patterns either way.
    links: dict[tuple[str, frozenset], list] = {}  # (route, arms) -> [r, a, b, trips]
    by_edge = {int(a.cid): a.id for a in arms}
    trunks = {int(a.zip) for a in arms if a.zip is not None}
    # route -> arms its patterns leave on from a first stop in the disk (or
    # up to corner m past it), and arrive on to a last stop there.
    end_r = h.r + params["corner"]
    leaves: dict[str, list[tuple[str, int]]] = {}
    arrives: dict[str, list[tuple[str, int]]] = {}
    for p in raw.patterns:
        seq: list[str | None] = []
        for run in matched.matches[p.id].runs:
            for pc in run:
                if pc.edge in trunks:
                    continue
                x = by_edge.get(pc.edge)
                if x is not None and p.route_id not in arm_by_id[x].slots:
                    continue  # an arm the route has no lane on
                if x is not None and (p.id, pc) not in leaving:
                    continue  # a visit that stays inside the disk
                if not seq or seq[-1] != x:
                    seq.append(x)
        for x, y in pairwise(seq):
            if x is None or y is None:
                continue
            key = (p.route_id, frozenset((x, y)))
            links.setdefault(key, [p.route_id, x, y, 0])[3] += p.trips
        if (
            seq
            and seq[0] is not None
            and math.dist(raw.stops[p.stop_ids[0]], c) <= end_r
        ):
            leaves.setdefault(p.route_id, []).append((seq[0], p.trips))
        if (
            seq
            and seq[-1] is not None
            and math.dist(raw.stops[p.stop_ids[-1]], c) <= end_r
        ):
            arrives.setdefault(p.route_id, []).append((seq[-1], p.trips))
    # A terminal loop, leaving on one arm and arriving on another 45 deg or
    # more apart with no link on either, is linked through: one path, not
    # two hub ends. Arms closer than that would make it a U-turn.
    for r in leaves.keys() & arrives.keys():
        xs, ys = {a for a, _ in leaves[r]}, {a for a, _ in arrives[r]}
        if len(xs) != 1 or len(ys) != 1 or xs == ys:
            continue
        x, y = xs.pop(), ys.pop()
        if any(v[0] == r and {x, y} & {v[1], v[2]} for v in links.values()):
            continue
        turn = arm_by_id[x].heading - arm_by_id[y].heading
        if abs((turn + 180) % 360 - 180) < 45:
            continue
        t = sum(t for _, t in leaves[r] + arrives[r])
        links[r, frozenset((x, y))] = [r, x, y, t]
        notes.append(f"{short.get(r, r)} loops at the hub: linked {x} -> {y}")
    # A lane no link leaves whose walk on the arm stays over corner m past the
    # disk edge reaches the arm only from beyond the hub: dropped.
    for x in arms:
        for r in x.slots:
            if any(v[0] == r and x.id in (v[1], v[2]) for v in links.values()):
                continue
            if nearest.get((r, int(x.cid)), h.r) - h.r > params["corner"]:
                x.slots = tuple(y for y in x.slots if y != r)
                short_r = short.get(r, r)
                notes.append(
                    f"{short_r} reaches {x.id} only from beyond the hub: dropped"
                )
    # Arms left with no lane are dropped, and zips of one arm with them.
    for a in arms:
        if not a.slots:
            notes.append(f"{a.id} has no lines left: dropped")
    arms = [a for a in arms if a.slots]
    zips = [([b for b in bs if b.slots], th) for bs, th in zips]
    for bs, _ in zips:
        if len(bs) == 1:
            bs[0].zip = None
    zips = [(bs, th) for bs, th in zips if len(bs) > 1]
    # Links onto an arm the route has no lane left on go with the lane.
    lanes = {(r, a.id) for a in arms for r in a.slots}
    for key, (r, x, y, _) in list(links.items()):
        if (r, x) not in lanes or (y is not None and (r, y) not in lanes):
            notes.append(f"{short.get(r, r)} {x} -> {y}: no lane left, link dropped")
            del links[key]
    routes = sorted({r for a in arms for r in a.slots})
    trips = {r: 0 for r in routes}
    for r, _, _, t in links.values():
        trips[r] = max(trips[r], t)
    for p in raw.patterns:
        if p.route_id in trips and not any(v[0] == p.route_id for v in links.values()):
            trips[p.route_id] += p.trips
    # A lane no link leaves ends in the hub.
    for x in arms:
        for r in x.slots:
            if not any(v[0] == r and x.id in (v[1], v[2]) for v in links.values()):
                links[r, frozenset((x.id,))] = [r, x.id, None, 0]

    # Stops: each arm's nearest stop over corner m past the entry; nearer
    # ones and those in the disk are the hub's.
    serves: dict[str, set[str]] = {}
    for p in raw.patterns:
        for s in p.stop_ids:
            serves.setdefault(s, set()).add(p.route_id)
    arm_stops = []
    near: set[str] = set()
    for a in arms:
        d = (math.cos(math.radians(a.heading)), -math.sin(math.radians(a.heading)))
        best = None
        for sid0, snap in matched.stops.items():
            if str(snap.edge) != a.cid:
                continue
            q = rel(snap.xy)
            s = (q[0] - a.entry[0]) * d[0] + (q[1] - a.entry[1]) * d[1]
            if s <= params["corner"]:
                near.add(sid0)  # at the disk edge: a hub stop
            elif s < ARM and (best is None or s < best[0]):
                best = (s, sid0)
        if best is not None:
            s, sid0 = best
            lines = tuple(r for r in a.slots if r in serves.get(sid0, ()))
            if lines:
                stop = (a.id + "1", names.get(sid0, sid0), a.id, round(s), lines)
                arm_stops.append(stop)
    inside = sorted(
        (math.dist(xy, c), s)
        for s, xy in raw.stops.items()
        if math.dist(xy, c) <= h.r or s in near
    )
    serving = sorted({r for _, s in inside for r in serves.get(s, ()) if r in trips})
    name = names.get(inside[0][1], str(node)) if inside else str(node)
    refs = []
    for a in arms:
        cid = a.zip or a.cid
        for k in {cid, a.cid}:
            tr = co.tracks[k]
            ss = [*range(0, int(tr.length), STEP), tr.length]
            refs.append(tuple(rel(tr.point(s, 0)) for s in ss))
    for ln in sk.merged:
        if any(math.dist(p, c) <= h.r for p in ln):
            refs.append(tuple(rel(p) for p in ln[::5] + ln[-1:]))
    refs = [r for r in refs if any(math.hypot(*p) <= h.r + ARM for p in r)]
    return HubX(
        node, h, name, arms, zips, list(links.values()), routes, trips, serving,
        inside, arm_stops, refs, notes,
    )  # fmt: skip


def scene_source(
    node: int,
    sid: str,
    title: str,
    origin: Xy,
    raw: Raw,
    co: Corridors,
    names: dict[str, str],
    short: dict[str, str],
    params: dict,
) -> str:
    """Python source of a Scene for skeleton hub node, with notes on what
    the scene leaves out as comments."""
    x = hub_input(node, raw, co, names, short, params)
    h, name, arms, notes = x.hub, x.name, x.arms, x.notes
    c = h.xy

    def rel(p: Xy) -> Xy:
        return round(float(p[0] - c[0]), 1), round(float(p[1] - c[1]), 1)

    def line_id(r: str) -> str:
        return short.get(r, r).lower().replace(" ", "")

    color = colors(x.routes)
    arm_stops = [
        (sid0, nm, a, s, tuple(line_id(r) for r in rs))
        for sid0, nm, a, s, rs in x.arm_stops
    ]
    hin = x.hub_in(line_id)
    try:
        hub_src = repr(hub_frame.ring_hub(hin, params))
    except ValueError as e:
        notes.append(f"ring frame failed: {e}")
        hub_src = "None"

    out = [f"# MBTA hub {node} ({name}) from the skeleton by extract.py, r {h.r:.0f}."]
    out += [f"# {n}" for n in notes]
    out.append(f"{sid.upper()} = Scene(")
    out.append(f"    {sid!r},\n    {title!r},\n    {origin!r},\n    (")
    for a in arms:
        ray = f"ray({a.entry!r}, {a.heading:.1f}, ARM)"
        out.append(f"        Corridor({a.id!r}, {ray}, runs_on=True),")
    out.append("    ),\n    (")
    for r in x.routes:
        lanes = tuple((a.id, a.slots.index(r)) for a in arms if r in a.slots)
        head = f"{line_id(r)!r}, {short.get(r, r)!r}, {color[r]!r}"
        out.append(f"        Line({head}, {lanes!r}, {x.trips[r]}, links=()),")
    out.append("    ),\n    (")
    for st in arm_stops:
        out.append(f"        Stop{st!r},")
    out.append("    ),")
    out.append(f"    hub={hub_src},")
    out.append(f"    refs={tuple(x.refs)!r},")
    out.append(f"    ref_stops={tuple(rel(raw.stops[s]) for _, s in x.inside)!r},")
    out.append(")")
    return "\n".join(out) + "\n"
