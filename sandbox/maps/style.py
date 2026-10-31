"""Stage `style`: the CPH line look on hand-written scenes (scene.py,
hub_scenes.py).

# Meaning
Settles how lines, stops, corners, junctions and termini are drawn before
real corridors exist. Every scene sits in the bbox frame, so it pans and
zooms with the other panels; it reads no feed.

# Calculation
- Corridor: its lines take slots 0 (leftmost facing a to b) to n - 1,
  centered on the centerline (plus its base, see Through lines), pitch =
  width + casing apart, so neighbors share one casing of white. The bundle
  is n x width + (n - 1) x casing wide.
- Corners: each corridor vertex is an arc of centerline radius
  corner + bundle / 2, so the innermost line's inner edge has radius
  corner; the other lines are concentric. A short segment caps the arc at
  half of it (a `corner` issue). A corridor with a base keeps that
  radius, so its innermost edge is off corner by the base.
- Line: a lane per corridor and links between lanes at nodes. Drawn as
  chains from its first lane: at a lane end with two links the first goes
  on, the other starts a chain of its own there (a branch).
- Node kinds, from the ends' headings out of the node: more than 4 ends
  raise; 2 ends a bend; any two under fork deg apart a fork; else 3 a T,
  4 a crossing.
- Bend, fork (not forced): the end with most lines is the trunk. Each of
  its lines keeps its slot up to the node, stopping early by the tangent
  of its turn (r = the trunk's corner radius); the other ends' lanes start
  after the room for the widest turn plus an S into the new slot. An
  arc-line-arc connector joins the two, concentric: radius the trunk's
  minus the line's mean offset to the inside of the turn, at least
  corner + width / 2 (a `connector` issue when only a cubic fits). A link
  not through the trunk raises.
- T, crossing (forced): the through pair is, among the pairs within
  straight deg of the straightest pair, the one with the most trips of
  lines going from one to the other (then lines, then length); its axis
  is the bisector of their headings, the other ends forced to its
  perpendicular. The corridors stage uses this classification; a scene
  node of these kinds raises, since they are drawn only as hubs.
- Through lines: corridors joined by through pairs form chains; the one
  with most lines is centered and the others get a base offset so the
  lines going through keep their offset. Through lines changing order or
  spacing raise.
- Drawing per line, in z-order: white casings (width + 2 x casing) of all
  its chains, then their colors (width), flat ends. Then the end caps,
  then the markers. Junctions get a faint ring with their tip on top.
- Slot swap: two lines going between the same two ends of a node whose
  left-right order flips; the one with more trips (then the later id) is
  drawn after the other. At a bend or fork each such line first crosses on
  the trunk into its kept slot (the trunk slot it would have if its link
  group kept its far end's order) in an X: an S of radius swap_r at swap
  deg, the group's S's centered on one point half the longest S before
  the turn starts, the line's trunk cut grown by that S. It then turns
  concentric from the kept slot, so it runs on in its new order. A swap
  whose straight, S or turn would be a cubic gets the single connector
  instead.
- Stop in a trim: slides along its corridor to where every line linked at
  that node is on its lane, keeping order (see slide).
- Terminus: each line ending at a stop gets its own rounded end, width / 2
  past the stop, with a casing of the same shape grown by casing. At a stop
  marked transfer, the lines ending there in neighboring slots get one
  rounded end instead, rounded on its outer corners only and square between
  the lines.
- Marker: a white circle of radius marker on each line at each stop it
  serves, its border darken x darker than the line.
- Secondary service: a line with a primary stop runs on past it as its
  normal stroke. At the primary stop its own terminus (casing, then color)
  is drawn over that stroke, leaving a casing-wide white rounded seam. Each
  stop it serves past there gets a dot of its color, radius dot, inside its
  marker.
- Crossing: two corridors crossing inside both, at 90 deg on straights.
  The dominant corridor (more trips of lines drawn there, then more lines,
  then longer) has its lines drawn after every line of the other, so its
  casing cuts the other's color. Lines are sorted so in scene order; a
  cycle raises.
- Transfer: at a crossing named in the scene. The emptiest quadrant within
  density_r (fewest stops, then least line length, outside both bundles
  and beside no lane of the crossing's own corridors)
  gets a corner arc joining the two near lines (the stopping line of each
  corridor closest to it): a quarter circle of radius shift around X, where
  the near lines' centerlines cross, in a gradient between their colors.
  Its casing is drawn under the lines and its color over them, so it
  breaks their casing and the colors run into each other. Each corridor's
  stopping lines get one white slot centered on the arc's end there, so
  the arc bridges the two slots: a bar of radius marker from
  its first to its last stopping line with round ends, its border drawn
  per line in that line's darker color. A line skipping the transfer
  inside the slot is an `express` issue; a slot reaching the other
  corridor's bundle is a `slot` issue.
- Hand hub (scenes melnea, south_c): a junction disk solved by hand, not by the rules
  above. Its arms are corridors from the disk edge outward, ending flat
  (runs_on). Each line crossing it has a hand path from its lane on one arm
  to its lane on another: the arm lanes and the path's rails (Along / Across
  the core axis at n x pitch from the core center, or Slant at swap deg)
  meet at vertices, each rounded at radius corner + width / 2 + k x pitch
  (k per joint, by hand, so turns are concentric), or swap_r. The arm lane
  is cut where the path leaves it, its first arc's tangent past that vertex
  and never inside the disk edge; between two arcs a straight is shared in
  proportion to the tangents they want. A hub's shift moves an arm sideways
  by n x pitch across the core axis: a zip branch starts where its lines
  run across the trunk. A capped arc, or a cut past the
  arm's end, is a `hand` issue. Z-order adds the hub's hand pairs; a split
  line draws chain by chain (casing then color), so it can cross itself.
  The hand transfer's slots sit t = corner + width / 2 + marker + border /
  2 + casing from where its near rails cross, toward its quadrant, joined
  by a quarter arc of radius t drawn as a transfer's corner arc. The disk,
  the real streets and the real stop positions are drawn faint underneath.
- Core transfer (hub): two stop bars in the core, each across lines on
  rails of one orientation (Along, Across or Diag) at m from the core
  center along it, joined by a transfer bar drawn as a corner arc: an
  arc-line-arc of radius t (down to arc, an S where the bars are side by
  side) from the outer line of each bar facing the other's middle,
  leaving and entering along the bars. A line ending in the hub ends on its last rail
  at the core center's foot, or end m along the rail from it; lines ending
  on a bar share one cap. A line drawn through a bar it is not in is an
  `express` issue.
- Ring hub (scenes south_ring, south_ring_w, melnea_ring, prudential): the
  ring rules Q1-Q10 of docs/hubs/rules.md (ring.py, Built.ring_*).

# Example
width 8, casing 2: pitch 10 m, a 4-line trunk is 38 m wide, and at
corner 40 its centerline turns at radius 59 m. Transfer of a 3-line and a
2-line corridor at shift 30: the slots sit 35 m (on the 3-line one) and
40 m from the crossing. A secondary stop's marker at marker 4, border 1,
dot 2 is a color dot inside a 1.5 m white ring.
"""

from dataclasses import dataclass

from sandbox.maps.built import Built
from sandbox.maps.hub_scenes import SCENES
from sandbox.maps.stages import Result, Stage
from sandbox.maps.style_params import PARAMS
from sandbox.maps.style_svg import key, svg


@dataclass(frozen=True)
class Styled:
    params: dict  # resolved style params, shared with later stages
    built: list["Built"]


def run(params: dict) -> Result:
    built = [Built(scene, params) for scene in SCENES]
    panel = svg(built, params)
    issues = [i for b in built for i in b.issues]
    stats = {
        "scenes": len(built),
        "lines": sum(len(b.scene.lines) for b in built),
        "stops": sum(len(b.scene.stops) for b in built),
        "pitch m": params["width"] + params["casing"],
        "corner issues": sum(i.kind == "corner" for i in issues),
        "cubic connectors": sum(i.kind == "connector" for i in issues),
        "crossings": sum(len(b.crossings) for b in built),
        "transfers": sum(len(b.placed) for b in built),
        "express issues": sum(i.kind == "express" for i in issues),
        "slot issues": sum(i.kind == "slot" for i in issues),
        "secondary lines": sum(len(b.secondary) for b in built),
        **{
            f"{kind} nodes": sum(
                j.kind == kind for b in built for j in b.junctions.values()
            )
            for kind in ("bend", "fork", "T", "crossing")
        },
        "branched lines": sum(
            len(paths) > 1 for b in built for paths in b.paths.values()
        ),
        "slot swaps": sum(len(b.swaps) for b in built),
        "slid stops": sum(len(b.slid) for b in built),
        "slide issues": sum(i.kind == "slide" for i in issues),
        "hand paths": sum(len(b.hand) // 2 for b in built),
        "hand issues": sum(i.kind == "hand" for i in issues),
        "ring issues": sum(i.kind == "ring" for i in issues),
    }
    data = Styled(params, built)
    return Result({"style": panel}, stats, issues, data, key={"style": key(params)})


STAGE = Stage("style", PARAMS, (), run, __doc__)
