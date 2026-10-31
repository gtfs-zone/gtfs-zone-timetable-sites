"""The stage list, the param schema, and loading the feed and param values.
Shared by server.py and check.py."""

import json
import logging
import pickle
from inspect import cleandoc
from pathlib import Path

from gtfs_zone_timetable_sites.gtfs.reader import Feed, read_feed
from sandbox.maps import (
    corridors,
    graph,
    graph_corr,
    graph_layout,
    graph_preview,
    graph_skel,
    graph_style,
    match,
    nocut,
    order,
    pairs,
    raw,
    rings,
    skeleton,
    sketch,
    style,
)
from sandbox.maps.params import Param

log = logging.getLogger(__name__)

HERE = Path(__file__).parent
CACHE = HERE.parent / "cache"
PARAMS_FILE = HERE / "params.json"
FEED_ID = "f-1f748c5476"  # MBTA

VIEW = (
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
        (
            "nocut_map/final",
            "nocut_map/nocut_map",
            "corridors/corridors",
            "skeleton/graph",
        ),
        help="map panels shown, as stage/panel keys",
        doc="""
        # Meaning
        Which stage panels the page shows. No stage reads it: every stage
        still runs, and a hidden panel keeps its last drawing.

        # Calculation
        - One checkbox per panel in the view group; a checked key is shown.
        - Panels show in pipeline order, whatever the list order.
        - A hidden panel drops its basemap, so fewer WebGL contexts are open.

        # Example
        ["skeleton/graph"] shows only the skeleton graph panel.
        """,
    ),
)
VIEW_DOC = """
Page settings: the target zoom, the basemap and the panels shown. Not inputs
to any stage, so an edit recomputes nothing; an invalid value is refused
instead of stored.
"""
STAGES = (
    style.STAGE,
    raw.STAGE,
    pairs.STAGE,
    graph.STAGE,
    skeleton.STAGE,
    match.STAGE,
    graph_skel.STAGE,
    graph_preview.STAGE,
    graph_corr.STAGE,
    graph_style.STAGE,
    graph_layout.STAGE,
    order.STAGE,
    corridors.STAGE,
    rings.ARMS,
    rings.RINGS,
    nocut.PATHS,
    sketch.STAGE,
)
BRANCHES = {s.name: s.branch for s in STAGES}
SCHEMA = {"view": VIEW} | {s.name: s.params for s in STAGES}
DOCS = {"view": cleandoc(VIEW_DOC)} | {s.name: cleandoc(s.doc) for s in STAGES}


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


def load_feed() -> tuple[str, Feed]:
    """The MBTA bus feed and its cache key, parsed once per zip and pickled
    next to it."""
    path = CACHE / f"{FEED_ID}.zip"
    mtime = path.stat().st_mtime_ns
    key = f"{FEED_ID}:{mtime}"
    pkl = CACHE / f"{FEED_ID}.bus.{mtime}.pickle"
    if pkl.exists():
        return key, pickle.loads(pkl.read_bytes())
    log.info("reading %s", path)
    feed = read_feed(path.read_bytes(), keep_route=lambda r: r.route_type == 3)
    for old in CACHE.glob(f"{FEED_ID}.bus.*.pickle"):
        old.unlink()
    pkl.write_bytes(pickle.dumps(feed, protocol=pickle.HIGHEST_PROTOCOL))
    return key, feed


def load_values() -> dict[str, dict]:
    """params.json's values over each param's default, for every group."""
    stored = json.loads(PARAMS_FILE.read_text()) if PARAMS_FILE.exists() else {}
    return {
        g: {p.name: stored.get(g, {}).get(p.name, p.default) for p in ps}
        for g, ps in SCHEMA.items()
    }
