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
and serves every line drawn there but `skip`. graph_style builds its
scenes with these types too."""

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
    refs: tuple[tuple[Xy, ...], ...] = ()  # real street centerlines, faint
    ref_stops: tuple[Xy, ...] = ()  # real stop positions, faint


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

LEVELS = Scene(
    "levels",
    "Long-distance (R, P) and local (A, B, H)",
    (0, 0),
    (
        Corridor("trunk", ((-600, 0), (0, 0)), b="n"),
        Corridor("east", ((0, 0), (600, 0)), a="n"),
        Corridor("ne", ((0, 0), (400, -400)), a="n"),
        Corridor("cross", ((300, -220), (300, 350))),
    ),
    (
        Line("b", "B", GREEN, (("trunk", 0), ("ne", 0)), 90),
        Line("r", "R", RED, (("trunk", 1), ("east", 0)), 30),
        Line("a", "A", BLUE, (("trunk", 2), ("east", 1)), 120),
        Line("p", "P", PURPLE, (("cross", 0),), 20),
        Line("h", "H", ORANGE, (("cross", 1),), 80),
    ),
    (
        Stop("t0", "Trunk west", "trunk", 0, transfer=True),
        Stop("t1", "Trunk 200", "trunk", 200, ("b", "a")),
        Stop("t2", "Trunk 420", "trunk", 420),
        Stop("e1", "East 150", "east", 150, ("a",)),
        Stop("e2", "East 450", "east", 450, ("a",)),
        Stop("e3", "East end", "east", END, transfer=True),
        Stop("n1", "NE 250", "ne", 250, ("b",)),
        Stop("n2", "NE end", "ne", END),
        Stop("x0", "Cross north", "cross", 0, transfer=True),
        Stop("x1", "Cross 100", "cross", 100, ("h",)),
        Stop("x2", "Cross 400", "cross", 400, ("h",)),
        Stop("x3", "Cross south", "cross", END, transfer=True),
    ),
    (Transfer("t", "East x Cross", "east", "cross"),),
    nodes=(Node("n", (0, 0)),),
)
