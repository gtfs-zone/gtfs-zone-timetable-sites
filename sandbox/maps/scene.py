"""Hand-written scenes for the style stage, in m around each scene's origin.

A corridor is a polyline, from its node a (at its first point) to its node b
(at its last), either one optional. A line has a lane on each corridor it
uses, in a slot (0 = leftmost facing a to b), and links joining two of its
lanes at the node their corridors share. A lane end without a link is a
terminus, from `start` or to `end` along the corridor; one with two links
branches. Links default to consecutive lanes. A line with `primary` runs
its primary service to that stop and secondary service past it.
A stop sits on a corridor at s m along it and serves `lines`, or every line
drawn there; `transfer` marks it as one where lines ending there share a
cap. A transfer sits where corridors a and b cross, or at a crossing node,
and serves every line drawn there but `skip`.

A scene's hub is solved by hand: its arms are corridors starting at the disk
edge, and each line crossing it has a hand path from one arm to another along
rails in the hub's core frame (u along its axis, v to the left of it), turning
at radius corner + width / 2 + k x pitch. Its transfer's slots and arc are
placed by hand too, or its core transfers: two stop bars in the core
joined by a transfer bar."""

import math
from dataclasses import dataclass
from itertools import pairwise

from sandbox.maps.geo import Xy

END = math.inf  # s at the corridor's end

BLUE = "#009fe3"
GREEN = "#4cb748"
ORANGE = "#f39200"
PURPLE = "#7a5ba4"
RED = "#e2001a"
YELLOW = "#f5c400"
TEAL = "#00a19a"
PINK = "#e5007d"


@dataclass(frozen=True)
class Node:
    id: str
    p: Xy


@dataclass(frozen=True)
class Corridor:
    id: str
    pts: tuple[Xy, ...]
    a: str | None = None  # node at pts[0]
    b: str | None = None  # node at pts[-1]
    runs_on: bool = False  # lines go on past pts[-1]: flat ends, no stop there
    offsets: tuple[float, ...] = ()  # per slot, left of a to b; () centered


@dataclass(frozen=True)
class Lane:
    corridor: str
    slot: int
    start: float = 0.0  # s of a terminus at the a end
    end: float = END  # s of a terminus at the b end


@dataclass(frozen=True)
class Line:
    id: str
    name: str
    color: str
    lanes: tuple[Lane | tuple[str, int], ...]
    trips: int
    # Corridor id pairs, joined at their shared node; None: consecutive lanes.
    links: tuple[tuple[str, str], ...] | None = None
    primary: str | None = None  # stop id where primary service ends

    def __post_init__(self) -> None:
        lanes = tuple(x if isinstance(x, Lane) else Lane(*x) for x in self.lanes)
        object.__setattr__(self, "lanes", lanes)
        if self.links is None:
            links = tuple((x.corridor, y.corridor) for x, y in pairwise(lanes))
            object.__setattr__(self, "links", links)


@dataclass(frozen=True)
class Stop:
    id: str
    name: str
    corridor: str
    s: float
    lines: tuple[str, ...] | None = None
    transfer: bool = False


@dataclass(frozen=True)
class Transfer:
    id: str
    name: str
    a: str = ""
    b: str = ""
    skip: tuple[str, ...] = ()
    node: str | None = None  # a crossing node, instead of a and b


@dataclass(frozen=True)
class Scene:
    id: str
    title: str
    origin: Xy
    corridors: tuple[Corridor, ...]
    lines: tuple[Line, ...]
    stops: tuple[Stop, ...]
    transfers: tuple[Transfer, ...] = ()
    nodes: tuple[Node, ...] = ()
    hub: "Hub | None" = None
    refs: tuple[tuple[Xy, ...], ...] = ()  # real street centerlines, faint
    ref_stops: tuple[Xy, ...] = ()  # real stop positions, faint


@dataclass(frozen=True)
class Len:
    """A length of m + p x pitch + c x corner."""

    m: float = 0.0
    p: float = 0.0
    c: float = 0.0


@dataclass(frozen=True)
class Along:
    """The rail v = n x pitch, parallel to the core axis."""

    n: float


@dataclass(frozen=True)
class Across:
    """The rail u = n x pitch, across the core axis."""

    n: float


@dataclass(frozen=True)
class Diag:
    """The rail at o x 45 deg left of the core axis (o 1 or 3), n x pitch
    left of the core center."""

    o: int
    n: float


@dataclass(frozen=True)
class Slant:
    """The rail through (u, n x pitch) at turn x style.swap deg left of the
    core axis; with o, in the frame turned o x 45 deg left (u along it, n
    left of it)."""

    u: Len
    n: float
    turn: int
    o: int = 0


type Rail = Along | Across | Diag | Slant


@dataclass(frozen=True)
class HandPath:
    """A line from its lane on arm a across the hub to its lane on arm b,
    along rails; per joint (arm a to the first rail, ..., the last rail to arm
    b) k for radius corner + width / 2 + k x pitch, or "swap" for swap_r.
    With b None the line ends in the hub, where its last rail passes nearest
    the core center, with an end cap (no joint there), or end m from that
    point along the last rail's direction."""

    line: str
    a: str
    b: str | None
    rails: tuple[Rail, ...]
    ks: tuple[float | str, ...]
    end: Len | None = None


@dataclass(frozen=True)
class HandTransfer:
    """Slots on an across bundle and an along bundle, t = corner + width / 2 +
    marker + border / 2 + casing from where their near rails cross (at
    (u, v) x pitch) toward the quadrant (su, sv), joined by a quarter arc."""

    id: str
    name: str
    u: float
    v: float
    su: int
    sv: int
    across: tuple[tuple[str, float], ...]  # (line, n of its Across rail)
    along: tuple[tuple[str, float], ...]  # (line, n of its Along rail)


@dataclass(frozen=True)
class CoreSlot:
    """A stop bar in a hub's core across lines on rails of one orientation
    (o x 45 deg left of the core axis: 0 Along, 2 Across, 1 / 3 Diag), at
    m from the core center along that direction. Lines ending in the hub
    there share one cap."""

    o: int
    at: Len
    lines: tuple[tuple[str, float], ...]  # (line, n of its rail)


@dataclass(frozen=True)
class CoreTransfer:
    """Two core slots joined by a transfer bar between their lines nearest
    each other, leaving and entering each bar along it."""

    id: str
    name: str
    a: CoreSlot
    b: CoreSlot


@dataclass(frozen=True)
class Zip:
    """Arms joined at r into one trunk, left to right facing out."""

    arms: tuple[str, ...]
    heading: float  # trunk direction out of the hub, deg left of east


@dataclass(frozen=True)
class Hub:
    id: str
    p: Xy  # disk center
    r: float
    core: Xy  # core center
    axis: float  # core u direction, deg left of east
    paths: tuple[HandPath, ...]
    over: tuple[tuple[str, str], ...]  # (line drawn later, line under it)
    split: tuple[str, ...]  # lines drawn chain by chain, casing then color
    transfer: HandTransfer | None = None
    # (arm, n x pitch left of its zip's core direction, or of the axis)
    shift: tuple[tuple[str, float], ...] = ()
    zips: tuple[Zip, ...] = ()
    serving: tuple[str, ...] = ()  # lines stopping inside the disk
    grid: int = 90  # deg between core directions: 90, or 45 with Diag rails
    transfers: tuple[CoreTransfer, ...] = ()  # core transfers, by hand
    # Laid out by the ring rules (ring.py): paths give only line, a, b.
    ring: bool = False
    stop_at: tuple[tuple[str, int], ...] = ()  # (line, entry k) for ring stops


SPLIT = Scene(
    "split",
    "Shared trunk + split",
    (0, -1150),
    (
        Corridor("trunk", ((-450, 0), (0, 0)), b="n"),
        Corridor("ne", ((0, 0), (350, -350)), a="n"),
        Corridor("east", ((0, 0), (450, 0)), a="n"),
        Corridor("south", ((0, 0), (0, 350)), a="n"),
    ),
    (
        Line("a", "A", BLUE, (("trunk", 0), ("ne", 0)), 120),
        Line("b", "B", GREEN, (("trunk", 1), ("ne", 1)), 90),
        Line("c", "C", ORANGE, (("trunk", 2), ("east", 0)), 100),
        Line("d", "E", PURPLE, (("trunk", 3), ("south", 0)), 60),
    ),
    (
        Stop("t0", "Trunk west", "trunk", 0, transfer=True),
        Stop("t1", "Trunk 150", "trunk", 150),
        Stop("t2", "Trunk 320", "trunk", 320),
        Stop("n1", "NE 300", "ne", 300),
        Stop("n2", "NE end", "ne", END),
        Stop("e1", "East 220", "east", 220),
        Stop("e2", "East end", "east", END),
        Stop("s1", "South 220", "south", 220),
        Stop("s2", "South end", "south", END),
    ),
    nodes=(Node("n", (0, 0)),),
)

TURNS = Scene(
    "turns",
    "90 and 45 deg turns",
    (0, -50),
    (
        Corridor("two", ((-450, -250), (-100, -250), (-100, 100), (150, 350))),
        Corridor("one", ((100, -250), (450, -250), (450, 100), (250, 300))),
    ),
    (
        Line("p", "F", YELLOW, (("two", 0),), 140),
        Line("q", "H", RED, (("two", 1),), 80),
        Line("r", "A", BLUE, (("one", 0),), 120),
    ),
    (
        Stop("w0", "Two start", "two", 0),
        Stop("w1", "Two 200", "two", 200),
        Stop("w2", "Two 520", "two", 520),
        Stop("w3", "Two 900", "two", 900),
        Stop("w4", "Two end", "two", END),
        Stop("o0", "One start", "one", 0),
        Stop("o1", "One 200", "one", 200),
        Stop("o2", "One 520", "one", 520),
        Stop("o3", "One end", "one", END),
    ),
)

TERMINI = Scene(
    "termini",
    "Termini",
    (0, 950),
    (
        Corridor("bundle", ((-400, 0), (400, 0))),
        Corridor("single", ((-400, 150), (400, 150))),
    ),
    (
        Line("y", "B", GREEN, (("bundle", 0),), 90),
        Line("x", "C", ORANGE, (Lane("bundle", 1, end=400),), 70),
        Line("z", "E", PURPLE, (("bundle", 2),), 60),
        Line("m", "H", RED, (("single", 0),), 80),
    ),
    (
        Stop("k0", "Bundle west", "bundle", 0),
        Stop("k1", "Bundle 200", "bundle", 200),
        Stop("k2", "Bundle 400", "bundle", 400),
        Stop("k3", "Bundle 600", "bundle", 600),
        Stop("k4", "Bundle east", "bundle", END),
        Stop("l0", "Single west", "single", 0),
        Stop("l1", "Single 400", "single", 400),
        Stop("l2", "Single east", "single", END),
    ),
)

CROSSINGS = Scene(
    "crossings",
    "Crossings",
    (0, 1500),
    (
        Corridor("main", ((-450, 0), (50, 0))),
        Corridor("cross", ((-200, -250), (-200, 250))),
        Corridor("ne", ((-150, -60), (-80, -60))),
        Corridor("se", ((-150, 70), (-80, 70))),
        Corridor("sw", ((-320, 60), (-250, 60))),
        Corridor("plain", ((100, 100), (450, 100))),
        Corridor("under", ((300, -200), (300, 250))),
    ),
    (
        Line("a", "A", BLUE, (("main", 0),), 120),
        Line("b", "B", GREEN, (("main", 1),), 90),
        Line("c", "C", ORANGE, (("main", 2),), 70),
        Line("h", "H", RED, (("cross", 0),), 80),
        Line("e", "E", PURPLE, (("cross", 1),), 60),
        Line("f", "F", YELLOW, (("ne", 0),), 30),
        Line("g", "A", BLUE, (("se", 0),), 30),
        Line("i", "B", GREEN, (("sw", 0),), 30),
        Line("m", "H", RED, (("plain", 0),), 80),
        Line("n", "C", ORANGE, (("under", 0),), 50),
    ),
    (
        Stop("m0", "Main west", "main", 0),
        Stop("m1", "Main 100", "main", 100),
        Stop("m2", "Main 380", "main", 380),
        Stop("m3", "Main east", "main", END),
        Stop("x0", "Cross north", "cross", 0),
        Stop("x1", "Cross 120", "cross", 120),
        Stop("x2", "Cross 380", "cross", 380),
        Stop("x3", "Cross south", "cross", END),
        Stop("ne0", "NE west", "ne", 0),
        Stop("ne1", "NE east", "ne", END),
        Stop("se0", "SE west", "se", 0),
        Stop("se1", "SE east", "se", END),
        Stop("sw0", "SW west", "sw", 0),
        Stop("sw1", "SW east", "sw", END),
        Stop("p0", "Plain west", "plain", 0),
        Stop("p1", "Plain 100", "plain", 100),
        Stop("p2", "Plain east", "plain", END),
        Stop("u0", "Under north", "under", 0),
        Stop("u1", "Under 150", "under", 150),
        Stop("u2", "Under south", "under", END),
    ),
    (Transfer("t", "Main x Cross", "main", "cross", skip=("c",)),),
)

SECONDARY = Scene(
    "secondary",
    "Secondary service",
    (900, 0),
    (Corridor("main", ((-350, 0), (350, 0))),),
    (
        Line("a", "A", BLUE, (("main", 0),), 120, primary="h"),
        Line("e", "E", PURPLE, (("main", 1),), 60),
    ),
    (
        Stop("w0", "West", "main", 0),
        Stop("w1", "Main 150", "main", 150),
        Stop("h", "Hundige", "main", 350),
        Stop("w3", "Main 520", "main", 520),
        Stop("k", "Koge", "main", END),
    ),
)
