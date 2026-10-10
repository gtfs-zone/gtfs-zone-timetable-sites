"""Render a variant over the feed set and rebuild the gallery.

    uv run python -m sandbox.maps.run --variant current --param basemap=none --feeds all

Writes out/<tag>/<feed>/<map>.html, an index.html per cell with all its maps,
a metrics.json per cell, and out/index.html: a feed x tag grid of the metrics
of every cell built so far. The tag is the variant plus its params.
"""

import argparse
import gzip
import html
import json
import logging
import re
import time
from itertools import combinations
from pathlib import Path

from gtfs_zone_timetable_sites.maps.svg import FONT_SIZE, GLYPH
from gtfs_zone_timetable_sites.render import asset
from sandbox.maps.feeds import HERE, feed_set, prepare
from sandbox.maps.variants import VARIANTS

log = logging.getLogger(__name__)

OUT = HERE / "out"
TEXT = re.compile(
    r'<text x="(-?[\d.]+)" y="(-?[\d.]+)"(?: text-anchor="(\w+)")?[^>]*>([^<]*)</text>'
)
PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{title}</title>
<link rel="stylesheet" href="{root}style.css">
</head>
<body class="min-h-screen bg-base-200 text-base-content">
<main class="mx-auto flex max-w-4xl flex-col gap-4 p-4">
<p><a class="link" href="{root}index.html">Gallery</a> / {title}</p>
{body}
</main>
{script}
</body>
</html>
"""


def tag_of(variant: str, params: dict[str, str]) -> str:
    parts = [variant, *(f"{k}-{v}" for k, v in sorted(params.items()))]
    return re.sub(r"[^A-Za-z0-9_.=-]", "_", "__".join(parts))


def label_boxes(fragment: str) -> list[tuple[float, float, float, float]]:
    """Estimated viewBox boxes of the fragment's <text> labels."""
    boxes = []
    for x, y, anchor, text in TEXT.findall(fragment):
        w = len(html.unescape(text)) * FONT_SIZE * GLYPH
        left = float(x) - {"middle": w / 2, "end": w}.get(anchor, 0)
        bottom = float(y) + FONT_SIZE * 0.22
        boxes.append((left, bottom - FONT_SIZE, left + w, bottom))
    return boxes


def overlapping(boxes: list[tuple[float, float, float, float]]) -> int:
    return sum(
        1
        for a, b in combinations(boxes, 2)
        if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
    )


def measure(fragment: str) -> dict[str, int]:
    body = fragment.encode()
    boxes = label_boxes(fragment)
    return {
        "bytes": len(body),
        "gzip": len(gzip.compress(body, 9)),
        "lines": fragment.count('class="line'),
        "stops": fragment.count('class="stop"'),
        "labels": len(boxes),
        "overlaps": overlapping(boxes),
    }


def page(title: str, body: str, root: str) -> str:
    script = asset("map-script.html").decode()
    return PAGE.format(title=html.escape(title), body=body, root=root, script=script)


def run_cell(entry: dict, variant: str, params: dict[str, str], tag: str) -> dict:
    feed_id = entry["feed"]
    t0 = time.perf_counter()
    prep = prepare(feed_id)
    prep_ms = round((time.perf_counter() - t0) * 1000)
    t0 = time.perf_counter()
    maps = VARIANTS[variant](prep, params)
    ms = round((time.perf_counter() - t0) * 1000)
    cell = OUT / tag / feed_id
    cell.mkdir(parents=True, exist_ok=True)
    for old in cell.glob("*.html"):
        old.unlink()
    metrics = {name: measure(fragment) for name, fragment in maps.items()}
    sections = []
    for name, fragment in maps.items():
        (cell / f"{name}.html").write_text(
            page(f"{entry['bucket']}: {name}", fragment, "../../")
        )
        numbers = ", ".join(f"{k} {v}" for k, v in metrics[name].items())
        sections.append(
            f'<section class="card bg-base-100 shadow-sm"><div class="card-body p-4">'
            f'<h2 class="card-title"><a class="link" href="{name}.html">{name}</a></h2>'
            f'<p class="text-sm opacity-70">{numbers}</p>{fragment}</div></section>'
        )
    title = f"{tag} / {entry['bucket']} ({entry['name']})"
    (cell / "index.html").write_text(page(title, "\n".join(sections), "../../"))
    totals = {
        k: sum(m[k] for m in metrics.values()) for k in next(iter(metrics.values()), {})
    }
    result = {
        "tag": tag,
        "variant": variant,
        "params": params,
        "feed": feed_id,
        "bucket": entry["bucket"],
        "ms": ms,
        "prep_ms": prep_ms,
        "totals": totals,
        "maps": metrics,
    }
    (cell / "metrics.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def kb(n: int) -> str:
    return f"{n / 1000:.0f} KB" if n >= 1000 else f"{n} B"


def gallery(entries: list[dict]) -> None:
    """out/index.html from every cell's metrics.json."""
    cells: dict[tuple[str, str], dict] = {}
    for path in OUT.glob("*/*/metrics.json"):
        m = json.loads(path.read_text())
        cells[(m["feed"], m["tag"])] = m
    tags = sorted({tag for _, tag in cells})
    head = "".join(f"<th>{html.escape(tag)}</th>" for tag in tags)
    rows = []
    for e in entries:
        info = (
            f"<b>{html.escape(', '.join([e['bucket'], *e.get('also', [])]))}</b>"
            f"<br>{html.escape(e['name'])}<br>"
            f"<small>{e['feed']}, {e['routes']} routes, types "
            f"{','.join(map(str, e['route_types']))}, {e['span_km']} km, "
            f"zip {kb(e['bytes'])}</small>"
        )
        tds = []
        for tag in tags:
            m = cells.get((e["feed"], tag))
            if m is None:
                tds.append("<td></td>")
                continue
            t = m["totals"]
            links = " ".join(
                f'<a href="{tag}/{e["feed"]}/{name}.html">{html.escape(name)}</a>'
                for name in m["maps"]
            )
            tds.append(
                f'<td><a href="{tag}/{e["feed"]}/index.html">'
                f"<b>{len(m['maps'])} maps</b></a>"
                f"<br>{kb(t.get('bytes', 0))}, gz {kb(t.get('gzip', 0))}"
                f"<br>{m['ms']} ms (prep {m['prep_ms']} ms)"
                f"<br>{t.get('stops', 0)} stops, {t.get('labels', 0)} labels, "
                f"{t.get('overlaps', 0)} overlaps<br><small>{links}</small></td>"
            )
        rows.append(f"<tr><td>{info}</td>{''.join(tds)}</tr>")
    OUT.joinpath("index.html").write_text(
        GALLERY.format(head=head, rows="\n".join(rows))
    )


GALLERY = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Maps sandbox</title>
<style>
body {{ font: 14px system-ui, sans-serif; margin: 16px; }}
.wrap {{ overflow-x: auto; }}
table {{ border-collapse: collapse; }}
th, td {{ border: 1px solid #8884; padding: 6px 8px; vertical-align: top; }}
th {{ text-align: left; }}
th {{ position: sticky; top: 0; background: Canvas; }}
td:first-child {{ min-width: 14em; }}
small {{ opacity: 0.7; }}
</style>
</head>
<body>
<h1>Maps sandbox</h1>
<p>Bytes and gzip are of the map fragments, ms of the variant call (prep is
parsing and timetables). Overlaps are label pairs whose estimated boxes cross.</p>
<div class="wrap"><table>
<tr><th>Feed</th>{head}</tr>
{rows}
</table></div>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--variant", default="current", choices=sorted(VARIANTS))
    parser.add_argument("--param", action="append", default=[], metavar="K=V")
    parser.add_argument(
        "--feeds", default="all", help="all, or comma-separated buckets or feed ids"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    params = dict(p.split("=", 1) for p in args.param)
    tag = tag_of(args.variant, params)
    entries = feed_set()
    wanted = set(args.feeds.split(","))
    chosen = [
        e
        for e in entries
        if args.feeds == "all" or e["bucket"] in wanted or e["feed"] in wanted
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "style.css").write_bytes(asset("style.css"))
    for entry in chosen:
        try:
            m = run_cell(entry, args.variant, params, tag)
        except Exception:
            log.exception("%s %s failed", tag, entry["feed"])
            continue
        t = m["totals"]
        log.info(
            "%s %-20s %2d maps %7s gz %6s %6d ms stops %4d labels %3d overlaps %d",
            tag,
            entry["bucket"],
            len(m["maps"]),
            kb(t.get("bytes", 0)),
            kb(t.get("gzip", 0)),
            m["ms"],
            t.get("stops", 0),
            t.get("labels", 0),
            t.get("overlaps", 0),
        )
    gallery(entries)
    log.info("gallery: %s", Path(OUT / "index.html").relative_to(Path.cwd()))


if __name__ == "__main__":
    main()
