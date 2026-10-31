"""The JFK/UMass area (skeleton hubs 256, 1177) drawn by hand as strings
around pegs, as plain data for the sketch stage. Decisions and why:
docs/hubs/jfk.md."""

# m, y down: the area the sketch redraws; stops inside it get beads.
BOX = (960.0, 1354.0, 1490.0, 1924.0)

# name -> (x, y, what it stands for)
PEGS = {
    "old_colony": (1225.0, 1704.0, "Old Colony Ave south end"),
}

# The busway loop's corners in travel order (clockwise on screen): 8's shape
# simplified at 12 m, the mouth's two vertices met at one. A peg sits inside
# each corner, so the rank LOOP_MID line's arcs touch both streets.
LOOP = (
    ("nw", 1187.0, 1749.0, "busway mouth"),
    ("ne", 1264.0, 1788.0, "Mt Vernon St to the service road"),
    ("se", 1282.0, 1865.0, "service road to the loop's bottom"),
    ("sw", 1210.0, 1907.0, "loop's bottom to the busway"),
)
LOOP_MID = 1

# name -> (corridor, its end at the area (0 a, 1 b), m out from that end)
ENDS = {
    "n": ("1360", 1, 401.6),
    "w": ("1194", 0, 270.0),
    "e": ("1191", 0, 293.0),
}

# (route, start end or None for a closed loop, wraps, finish end, None for
# a closed loop or "join": the string ends where it reaches its last peg).
# A wrap is (peg, side, k): side 1 the string turns left round the peg, -1
# right; k its rank from the inside among the routes wrapping that peg.
LOOP_PEGS = tuple(name for name, *_ in LOOP)
STRINGS = (
    # 8 along the loop's top, Columbia Rd to Mt Vernon St.
    ("8", "w", (("nw", -1, 0),), "e"),
    # 16 down Old Colony Ave onto the loop's top, out on Mt Vernon St.
    ("16", "n", (("old_colony", 1, 0), ("nw", -1, 2)), "e"),
    # 41 from Columbia Rd onto its loop, which it ends on.
    ("41", "w", (("nw", -1, 1),), "join"),
    # The busway loop, clockwise on screen: 8 inside, 41, 16 outside.
    *(
        (route, None, tuple((p, -1, k) for p in LOOP_PEGS), None)
        for route, k in (("8", 0), ("41", 1), ("16", 2))
    ),
)
