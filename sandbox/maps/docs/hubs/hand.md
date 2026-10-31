# Hand hubs (core rails)

The model the hand scenes `melnea` (1056) and `south_c` (761) use, in
`hand.py`. It came before the ring model; the proposer that wrote hubs
from R1-R12 (`hub.propose`) was removed on 2026-10-25, its frame parts live
on in `hub.ring_hub`. Change these scenes only when the human asks.

## Model

- Core frame: axis u, v to its left; center where each arm bundle's center
  rail best passes its arm's entry at r (not the disk center).
- Rails: Along n (v = n x pitch), Across n (u = n x pitch), Diag (45 deg
  grid), Slant (through (u, n x pitch) at swap deg off the axis).
- Path per link: arm lane, rails, other arm lane; consecutive rails meet
  at vertices rounded at corner + width / 2 + k x pitch (or swap_r on a
  Slant). The arm lane is cut where the path leaves it, never inside the
  disk edge. A capped arc or a cut past the arm's end is a `hand` issue.
- Zip: a branch moved sideways by `shift` x pitch so it starts where its
  lines run on the trunk.
- Transfer (melnea): one slot on an across bundle, one on an along
  bundle, t = corner + width / 2 + marker + border / 2 + casing from where
  their near rails cross, joined by a quarter arc.
- Core transfer (south_c): two bars across lines on rails of one
  orientation, joined by a transfer bar from each bar's outer line facing
  the other (arc-line-arc of radius t, an S when side by side). Lines
  ending in the hub end on their last rail at `HandPath.end`, sharing a cap.

## R rules (read off 1056)

| # | Rule |
|---|---|
| R1 | Axis: smallest largest arm bend (min-max); 90 deg grid unless the best bend is over 30 deg or two arms share a direction, then 45 |
| R2 | Center: least squares of each bundle's center rail through its entry |
| R3 | Arm direction: nearest of +u, -u, +v, -v |
| R4 | Main bundle per direction pair: centered offsets n = (lines - 1) / 2 - slot |
| R5 | Smaller bundle: own spacing, moved by its shared lines' mean offset from the main one |
| R6 | Path: straight link one rail; turn across then along; order disagreement adds a Slant |
| R7 | Arm-bend k: rank from the inside of the bend over all lines on the arm |
| R8 | Turn k: rank from the inside among lines turning the same corner |
| R9 | Zip shift: mean offset of the branch's kept lines from their trunk rails; trunk = branches' slots stacked left to right facing out, a shared line kept in one branch (fewest crossings, ties left) |
| R10 | Crossover Slant as late as fits |
| R11 | z-order: dominant corridor pair on top, then more trips; crossings found on drawn tracks (2 m samples), under 15 deg is a merge |
| R12 | Transfer: emptiest quadrant, near rails = outermost stopping lines |

Candidate rules from the south_c fixes (never agreed): a line crossing a
bundle crosses all of it on one side and passes under stop bars; lines
sharing a trunk rail pack on adjacent n; a branch meets its trunk rail
directly at a vertex when that fits, sub-pitch slants only at real swaps;
a transfer bar keeps full radius t. Arm slot order is input, not proposed
(1056's hand slots differ from the order stage's so turns nest).
