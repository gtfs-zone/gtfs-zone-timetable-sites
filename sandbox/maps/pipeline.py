"""The stage list, the param schema, and loading the feed and param values.
Shared by server.py and check.py."""

import json
import logging
import pickle
import subprocess
from dataclasses import asdict
from inspect import cleandoc
from pathlib import Path

from gtfs_zone_timetable_sites.gtfs.reader import Feed, read_feed
from sandbox.maps import (
    bands,
    bands_map,
    cuts,
    graph_contract,
    graph_corr,
    graph_layout,
    graph_skel,
    match,
    merge,
    pairs,
    raw,
    skeleton,
    style,
)
from sandbox.maps.params import Param
from sandbox.maps.stages import Outcome

log = logging.getLogger(__name__)

HERE = Path(__file__).parent
CACHE = HERE.parent / "cache"
PARAMS_FILE = HERE / "params.json"
FEED_ID = "f-1f748c5476"  # MBTA
ACCEPTED = "exp/maps-sandbox"  # the accepted line, shown as before
BEFORE = HERE.parent / ".before"  # git worktree of ACCEPTED's commit
# feed param -> GTFS route_type
ROUTE_TYPE = {"tram": 0, "subway": 1, "rail": 2, "bus": 3}

VIEW = (
    Param(
        "zoom",
        "float",
        1.0,
        0.1,
        1000,
        unit="x",
        help="zoom out: every drawing length (m) is this x its value",
        doc="""
        # Meaning
        How far out the map is drawn, as if the input coordinates were
        shrunk by this factor: at 4 every line, marker, radius and drawing
        threshold is 4 x its value on the same ground positions. Lengths on
        the ground (which stops face each other across a street) stay.

        # Calculation
        - Every stage param with unit m or m/px is multiplied by zoom before
          the stage runs, except those marked ground (pairs' pair, across,
          slack and twin).
        - A stage with such params reruns when zoom changes; the others
          keep their cached outcome.
        - Param values, their docs and the page's "= N px" are at zoom 1.

        # Example
        At 4, style.width 10 m and casing 1 m are drawn 40 m and 4 m (pitch
        44 m), skeleton.brush 24 m rasters shapes 96 m wide, and
        graph_contract.snap contracts edges under 120 m.
        """,
    ),
    Param(
        "m_per_px",
        "float",
        2.0,
        0.05,
        100,
        unit="m/px",
        help="target phone zoom; m widths show as CSS px at it",
        doc="""
        # Meaning
        The zoom the final map is designed for on a phone, in ground m per CSS
        px. It only changes how the page reports sizes; no stage reads it.

        # Calculation
        - Next to every m param the page shows value / m_per_px as "= N px",
          the size it would have on the phone at this zoom.
        - The bar shows the panels' current m/px, the target, and
          x = target / current: x2 means zoomed in twice as far as the phone,
          so everything looks twice the phone size.

        # Example
        raw.line 6 m at 2 m/px is "= 3.0 px". Zoomed to 1 m/px the bar shows
        "1.00 m/px (target 2, x2.00)" and the line is drawn 6 px wide.
        """,
    ),
    Param(
        "basemap",
        "bool",
        True,
        help="faint pmtiles basemap under the maps",
        doc="""
        # Meaning
        Shows a gray street map under every panel for orientation. No stage
        reads it.

        # Calculation
        - The server extracts the latest protomaps build around raw.bbox,
          padded by 50% of its size on each side, up to zoom 15, with
          go-pmtiles into sandbox/cache/pmtiles/, named by the padded bbox
          (so a bbox seen before loads from cache).
        - The heading shows its status: none, making (the page polls every
          3 s), ready or failed.
        - MapLibre draws it (light flavor) at 35% opacity in grayscale,
          following each panel's center and m/px.

        # Example
        The default bbox (2.7 x 5.6 km) extracts about 5.4 x 11.1 km.
        """,
    ),
    Param(
        "panels",
        "strings",
        ("map", "corridors"),
        help="map panels shown, by panel key",
        doc="""
        # Meaning
        Which stage panels the page shows. No stage reads it: every stage
        still runs, and a hidden panel keeps its last drawing.

        # Calculation
        - One checkbox per panel in the view group; a checked key is shown.
        - Panels show in pipeline order, whatever the list order.
        - A hidden panel drops its basemap, so fewer WebGL contexts are open.

        # Example
        ["skeleton"] shows only the skeleton panel.
        """,
    ),
)
VIEW_DOC = """
Page settings: the zoom out, the target phone zoom, the basemap and the
panels shown. Only zoom is an input to stages (it reruns the stages with
drawing lengths); an edit to the others recomputes nothing. An invalid value
is refused instead of stored.
"""
FEED = tuple(
    Param(
        name,
        "bool",
        True,
        help=f"keep the feed's {name} routes (route_type {t})",
        doc=f"""
        # Meaning
        Whether the feed's {name} routes (GTFS route_type {t}) are read. Every
        stage sees only the routes of the checked types.

        # Calculation
        - The zip is read once per set of types and pickled in
          sandbox/cache/; a change rereads it (or loads that pickle) and
          reruns every stage.

        # Example
        Only bus checked keeps the MBTA bus routes; all four checked keeps
        bus, tram, subway and commuter rail.
        """,
    )
    for name, t in ROUTE_TYPE.items()
)
FEED_DOC = """
Which routes of the MBTA feed the stages see, by GTFS route_type. At least
one type stays checked.
"""
STAGES = (
    style.STAGE,
    raw.STAGE,
    pairs.STAGE,
    skeleton.STAGE,
    match.STAGE,
    graph_skel.STAGE,
    graph_contract.STAGE,
    graph_corr.STAGE,
    cuts.STAGE,
    merge.STAGE,
    bands.STAGE,
    bands_map.STAGE,
    graph_layout.STAGE,
)
INPUTS = {s.name: s.inputs for s in STAGES}
SCHEMA = {"view": VIEW, "feed": FEED} | {s.name: s.params for s in STAGES}
DOCS = {"view": cleandoc(VIEW_DOC), "feed": cleandoc(FEED_DOC)} | {
    s.name: cleandoc(s.doc) for s in STAGES
}


def check_docs() -> None:
    """Every stage has a doc and every param a help and a doc."""
    missing = [name for name, doc in DOCS.items() if not doc]
    missing += [
        f"{group}.{p.name}"
        for group, params in SCHEMA.items()
        for p in params
        if not p.help or not p.doc
    ]
    if missing:
        raise ValueError(f"missing help or doc: {', '.join(missing)}")


def route_types(feed: dict) -> tuple[int, ...]:
    """The route_types the feed group keeps, or ValueError when none."""
    types = tuple(t for name, t in ROUTE_TYPE.items() if feed[name])
    if not types:
        raise ValueError("feed: check at least one route type")
    return types


def load_feed(feed: dict) -> tuple[str, Feed]:
    """The MBTA feed's routes of the feed group's types and its cache key,
    parsed once per zip and set of types and pickled next to it."""
    types = route_types(feed)
    path = CACHE / f"{FEED_ID}.zip"
    mtime = path.stat().st_mtime_ns
    kind = "t" + "".join(map(str, types))
    key = f"{FEED_ID}:{kind}:{mtime}"
    pkl = CACHE / f"{FEED_ID}.{kind}.{mtime}.pickle"
    if pkl.exists():
        return key, pickle.loads(pkl.read_bytes())
    log.info("reading %s", path)
    feed = read_feed(path.read_bytes(), keep_route=lambda r: r.route_type in types)
    for old in CACHE.glob(f"{FEED_ID}.{kind}.*.pickle"):
        old.unlink()
    pkl.write_bytes(pickle.dumps(feed, protocol=pickle.HIGHEST_PROTOCOL))
    return key, feed


def stage_json(name: str, o: Outcome) -> dict:
    out: dict[str, object] = {
        "name": name,
        "inputs": list(INPUTS[name]),
        "ms": o.ms,
        "stale": o.stale,
        "error": o.error,
    }
    if o.result is not None:
        out |= {
            "panels": o.result.panels,
            "stats": o.result.stats,
            "issues": [asdict(i) for i in o.result.issues],
            "side": o.result.side,
            "key": {p: [asdict(k) for k in rows] for p, rows in o.result.key.items()},
        }
    return out


def git(*args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(HERE), *args], capture_output=True, text=True, check=True
    )
    return out.stdout.strip()


def running(values: dict[str, dict]) -> dict[str, object]:
    """What is running: the branch and commit, uncommitted files under
    sandbox/, and the feed's route types."""
    dirty = git("status", "--porcelain", "--", str(HERE.parent)).splitlines()
    types = [name for name in ROUTE_TYPE if values["feed"][name]]
    return {
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "commit": git("rev-parse", "--short", "HEAD"),
        "uncommitted": len(dirty),
        "feed": types,
    }


def running_line(run: dict[str, object]) -> str:
    return (
        f"{run['branch']} at {run['commit']}, {run['uncommitted']} uncommitted"
        f" under sandbox/, feed {' + '.join(run['feed'])}"
    )


def load_values() -> dict[str, dict]:
    """params.json's values over each param's default, for every group."""
    stored = json.loads(PARAMS_FILE.read_text()) if PARAMS_FILE.exists() else {}
    return {
        g: {p.name: stored.get(g, {}).get(p.name, p.default) for p in ps}
        for g, ps in SCHEMA.items()
    }
