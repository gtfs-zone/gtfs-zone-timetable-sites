"""The Python build's pages of a feed (index plus route pages) against the
Astro feed page made from its site data, per page set: route list, intro,
day lines, fares, stops, about card, overlaps, feed card, footer, head.

    uv run python -I scripts/page_parity.py --cache DIR --out DIR ZIP...

A ZIP is named `<feed id>.zip`; its site is resolved from sites.yaml and
the catalog files in `--cache` (downloaded there when missing), as
`timetable-sites build --cache` does. Steps, each skipped when its output is
there (`--fresh` clears `--out`):

1. `old/<slug>/`: `build_site` on a fixed date (first service date + 10, as
   scripts/timetable_parity.py), `data/<slug>/`: `site_data`.
2. `new/`: the Astro build over `data/`.
3. `report.md`: the differences per feed, page set and kind, with examples,
   and page weight (gzip bytes) before and after.

The old pages are date-windowed and the new one is not: the old day lines
are the window's day types, the new ones the whole service's. The tables
themselves are compared on the same fixed date by
web/tests/timetable-parity.test.ts (`TIMETABLE_PARITY_DIR`).
"""

import argparse
import gzip
import json
import os
import re
import shutil
import subprocess
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

from gtfs_zone_timetable_sites.build import build_site
from gtfs_zone_timetable_sites.cli import load_catalog, write_files
from gtfs_zone_timetable_sites.config import Site
from gtfs_zone_timetable_sites.data.writer import site_data

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = 3


# A small DOM over html.parser: enough to pick sections and read their text.

VOID = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
    "source", "track", "wbr",
}  # fmt: skip


@dataclass
class Node:
    tag: str
    attrs: dict[str, str]
    children: list["Node | str"] = field(default_factory=list)
    parent: "Node | None" = None

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def walk(self) -> Iterator["Node"]:
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.walk()

    def find_all(
        self, tag: str | None = None, cls: str | None = None, **attrs: str
    ) -> list["Node"]:
        return [
            n
            for n in self.walk()
            if (tag is None or n.tag == tag)
            and (cls is None or cls in n.classes)
            and all(n.attrs.get(k.replace("_", "-")) == v for k, v in attrs.items())
        ]

    def find(
        self, tag: str | None = None, cls: str | None = None, **attrs: str
    ) -> "Node | None":
        found = self.find_all(tag, cls, **attrs)
        return found[0] if found else None

    def text(self, skip: frozenset[str] = frozenset({"script", "style", "svg"})) -> str:
        parts: list[str] = []

        def visit(node: Node) -> None:
            for child in node.children:
                if isinstance(child, str):
                    parts.append(child)
                elif child.tag == "br":
                    parts.append(" ")
                elif child.tag not in skip and "hidden" not in child.attrs:
                    visit(child)

        visit(self)
        return norm("".join(parts))

    def own_children(self) -> list["Node"]:
        return [c for c in self.children if isinstance(c, Node)]


class Builder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {})
        self.current = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = Node(tag, {k: v or "" for k, v in attrs}, parent=self.current)
        self.current.children.append(node)
        if tag not in VOID:
            self.current = node

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.current.children.append(
            Node(tag, {k: v or "" for k, v in attrs}, parent=self.current)
        )

    def handle_endtag(self, tag: str) -> None:
        node: Node | None = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        self.current.children.append(data)


def parse(path: Path) -> Node:
    builder = Builder()
    builder.feed(path.read_text())
    return builder.root


def norm(text: str) -> str:
    """Whitespace collapsed, with the spaces ICU and Babel's CLDR pick
    differently (narrow, no-break) as plain spaces."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub("[\u00a0\u202f\u2009\u2007]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# Build.


def resolve(feed_id: str, cache: Path) -> Site:
    sites, pages = load_catalog(ROOT / "sites.yaml", cache)
    for site in sites + pages:
        if site.feed == feed_id:
            return site
    moved = json.loads((cache / "_catalog.json").read_text()).get("moved", {})
    if feed_id in moved:
        return resolve(moved[feed_id], cache)
    raise SystemExit(f"{feed_id} not in feeds.json")


def build_old_and_data(zip_path: Path, cache: Path, out: Path) -> dict:
    site = resolve(zip_path.stem, cache)
    meta_path = out / "meta" / f"{zip_path.stem}.json"
    if meta_path.exists():
        return json.loads(meta_path.read_text())
    body = zip_path.read_bytes()
    data = site_data(body, site)
    summary = json.loads(data["summary.json"])
    first = summary["service"] and date.fromisoformat(summary["service"]["start"])
    today = (first or date(2026, 1, 1)) + timedelta(days=10)
    write_files(data, out / "data" / site.slug)
    write_files(build_site(body, site, today), out / "old" / site.slug)
    meta = {"feed": zip_path.stem, "slug": site.slug, "today": today.isoformat()}
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta))
    return meta


def build_new(out: Path) -> None:
    if (out / "new").exists():
        return
    env = os.environ | {"DATA_DIR": str(out / "data")}
    subprocess.run(
        ["pnpm", "exec", "astro", "build", "--outDir", str(out / "new")],
        cwd=ROOT / "web",
        env=env,
        check=True,
    )


# Page text, old and new, as comparable parts.


@dataclass
class Route:
    badge: str = ""
    name: str = ""
    intro: str = ""
    desc: str = ""
    days: list[str] = field(default_factory=list)
    # Day name to (trip count, first and last times).
    lines: dict[str, tuple[int | None, tuple[str, ...]]] = field(default_factory=dict)
    fare: list[str] = field(default_factory=list)
    stops: list[str] = field(default_factory=list)
    stop_text: str = ""
    agency_link: bool = False


@dataclass
class PageText:
    head: dict[str, str] = field(default_factory=dict)
    h1: str = ""
    groups: list[str] = field(default_factory=list)
    routes: dict[str, Route] = field(default_factory=dict)
    about: list[str] = field(default_factory=list)
    overlaps: list[str] = field(default_factory=list)
    feed: list[str] = field(default_factory=list)
    footer: list[str] = field(default_factory=list)


TIME = re.compile(r"\d{1,2}[:.]\d{2}(?:\s?[apAP]\.?[mM]?\.?)?")


def times_in(text: str) -> tuple[str, ...]:
    return tuple(time.rstrip(".") for time in TIME.findall(text))


def paragraphs(node: Node | None) -> list[str]:
    if node is None:
        return []
    out = []
    for n in node.walk():
        if n.tag in ("p", "li", "dt", "dd", "h3") and not any(
            c.tag in ("p", "li", "ul") for c in n.walk()
        ):
            text = n.text()
            if text:
                out.append(text)
    return out


def head(doc: Node) -> dict[str, str]:
    title = doc.find("title")
    meta = doc.find("meta", name="description")
    return {
        "title": title.text() if title else "",
        "description": norm(meta.attrs.get("content", "")) if meta else "",
    }


def card(doc: Node, heading: str) -> Node | None:
    for section in doc.find_all("section", cls="card"):
        h2 = section.find("h2", cls="card-title")
        if h2 and h2.text() == heading:
            return section
    return None


def stop_name(span: Node) -> str:
    parts: list[str] = []
    for child in span.children:
        if isinstance(child, str):
            parts.append(child)
        elif child.tag in ("a", "i"):
            parts.append(child.text())
    return norm("".join(parts))


def old_route(path: Path, route: Route, notes: list[str]) -> None:
    doc = parse(path)
    main = doc.find("main")
    assert main is not None
    header = main.own_children()[0]
    texts = [
        p.text()
        for p in header.own_children()
        if p.tag == "p" and p.text() not in notes
    ]
    route.intro = texts[0] if texts else ""
    route.desc = texts[1] if len(texts) > 1 else ""
    body = main.find("div", data_route_body="")
    assert body is not None
    for section in body.own_children():
        if section.tag != "section":
            continue
        if section.find(cls="route-maps") or section.find("details", cls="day"):
            continue
        if section.find("table", cls="fare-chart"):
            summary = section.find("summary")
            route.fare = [summary.text()] if summary else []
        elif not section.find("h2"):
            links = {a.text() for a in section.find_all("a", cls="link")}
            route.fare = [t for t in paragraphs(section) if t not in links]
    for day in body.find_all("details", cls="day"):
        h2 = day.find("h2")
        assert h2 is not None
        span = h2.find("span")
        name = norm(h2.text().removesuffix(span.text() if span else "").strip())
        trips = re.search(r"\d[\d\s,.]*", span.text()) if span else None
        first = day.find("p")
        times = times_in(first.text()) if first else ()
        route.lines[name] = (
            int(re.sub(r"\D", "", trips.group())) if trips else None,
            times,
        )
    seen: dict[str, None] = {}
    for th in body.find_all("th", scope="row"):
        stop = th.find("span", cls="stop")
        if stop is not None:
            seen.setdefault(stop_name(stop), None)
    route.stops = list(seen)
    route.agency_link = any(
        a.attrs.get("target") == "_blank" and "btn-ghost" in a.classes
        for a in main.find_all("a")
    )


def old_page(root: Path, about_heading: str) -> PageText:
    doc = parse(root / "index.html")
    main = doc.find("main")
    assert main is not None
    page = PageText(head=head(doc))
    page.h1 = main.find("h1").text()  # type: ignore[union-attr]
    page.groups = [h.text() for h in main.find_all("h2", cls="text-xl")]
    about = card(doc, about_heading)
    page.about = paragraphs(about)
    notes = page.about
    for item in main.find_all("details", cls="route-item") + [
        a for a in main.find_all("a") if "opacity-70" in a.classes
    ]:
        slug = (
            item.attrs.get("id") or "r-" + item.attrs["href"].strip("/")
        ).removeprefix("r-")
        badge = item.find("span", cls="badge")
        name = item.find("span", cls="font-semibold")
        days = item.find("span", cls="basis-full")
        route = Route(
            badge=badge.text() if badge else "",
            name=name.text() if name else "",
            days=[d for d in (days.text() if days else "").split(", ") if d],
        )
        path = root / slug / "index.html"
        if path.exists():
            old_route(path, route, notes)
        page.routes[slug] = route
    page.overlaps = paragraphs(main.find("section", id="overlaps"))
    page.feed = paragraphs(main.find("section", id="feed"))
    page.footer = paragraphs(doc.find("footer"))
    return page


def new_page(path: Path, about_heading: str) -> PageText:
    doc = parse(path)
    main = doc.find("main")
    assert main is not None
    page = PageText(head=head(doc))
    page.h1 = main.find("h1").text()  # type: ignore[union-attr]
    page.groups = [h.text() for h in main.find_all("h2", cls="text-xl")]
    page.about = paragraphs(card(doc, about_heading))
    for section in main.find_all("section", cls="route"):
        key = section.attrs["id"].removeprefix("r-")
        h3 = section.find("h3")
        assert h3 is not None
        badge = h3.find("span", cls="badge")
        name = h3.find("span", cls="min-w-0")
        body = section.find("div", cls="card-body")
        assert body is not None
        ps = [
            c
            for c in body.own_children()
            if c.tag == "p" and "text-base-content/80" in c.classes
        ]
        route = Route(
            badge=badge.text() if badge else "", name=name.text() if name else ""
        )
        route.intro = ps[0].text() if ps else ""
        route.desc = ps[1].text() if len(ps) > 1 else ""
        days = section.find("ul", cls="days")
        for li in days.find_all("li") if days else []:
            day, _, rest = li.text().replace("\uff1a", ":").partition(":")
            day = day.strip()
            route.days.append(day)
            times = times_in(rest)
            count = re.search(r"\d[\d\s,.]*", TIME.sub(" ", rest))
            route.lines[day] = (
                int(re.sub(r"\D", "", count.group()))
                if count
                else (1 if times else None),
                times,
            )
        stops = section.find("details", cls="stops")
        route.stop_text = stops.find("p").text() if stops else ""  # type: ignore[union-attr]
        fare_nodes = [
            c
            for c in body.own_children()
            if (c.tag == "p" and not c.classes)
            or (c.tag == "div" and c.find("ul", cls="list-disc"))
        ]
        route.fare = [t for n in fare_nodes for t in paragraphs(n) or [n.text()]]
        route.agency_link = section.find("a", cls="btn-ghost") is not None
        page.routes[key] = route
    page.overlaps = paragraphs(main.find("section", id="overlaps"))
    page.feed = paragraphs(main.find("section", id="feed"))
    page.footer = paragraphs(doc.find("footer"))
    return page


# Comparison.


@dataclass
class Tally:
    kinds: dict[str, list[str]] = field(default_factory=dict)

    def note(self, kind: str, example: str) -> None:
        self.kinds.setdefault(kind, []).append(example)


def diff_lists(tally: Tally, kind: str, old: list[str], new: list[str]) -> None:
    for text in old:
        if text not in new:
            tally.note(f"{kind}: only old", text)
    for text in new:
        if text not in old:
            tally.note(f"{kind}: only new", text)


def match_stops(old: list[str], text: str) -> tuple[list[str], list[str], list[str]]:
    """The new stop list (names joined by ", ", which a name may hold too)
    against the old names: old names it lacks, its parts that are no old
    name, and old names it lists more than once (distinct stations)."""
    parts = text.split(", ") if text else []
    names = set(old)
    longest = max((name.count(", ") for name in old), default=0) + 1
    found: list[str] = []
    extra: list[str] = []
    i = 0
    while i < len(parts):
        for size in range(min(longest, len(parts) - i), 0, -1):
            name = ", ".join(parts[i : i + size])
            if name in names:
                found.append(name)
                i += size
                break
        else:
            extra.append(parts[i])
            i += 1
    gone = [name for name in old if name not in found]
    twice = sorted({name for name in found if found.count(name) > 1})
    return gone, extra, twice


def squash(texts: list[str]) -> str:
    """Text with no whitespace at all, for parts whose markup splits it differently."""
    return re.sub(r"(?<=\d)[,. ](?=\d{3})|\s+", "", "".join(texts))


def route_keys(out: Path, slug: str) -> dict[str, str]:
    """Old route slug to the new route key of the same route_ids: the old
    slugs are given over the window's routes, the new keys over every route."""
    old_map = out / "old" / slug / "map.json"
    if not old_map.exists():
        return {}
    summary = json.loads((out / "data" / slug / "summary.json").read_text())
    by_id = {i: r["key"] for r in summary["routes"] for i in r["ids"]}
    return {
        r["slug"]: by_id[r["ids"][0]]
        for r in json.loads(old_map.read_text())["routes"]
        if r["ids"][0] in by_id
    }


def compare_set(
    tally: Tally, old: PageText, new: PageText, keys: dict[str, str]
) -> None:
    moved = [f"{s} -> {keys[s]}" for s in old.routes if keys.get(s, s) != s]
    for example in moved:
        tally.note("route key is not the old slug", example)
    old.routes = {keys.get(s, s): route for s, route in old.routes.items()}
    for key in ("title", "description"):
        if old.head.get(key) != new.head.get(key):
            tally.note(
                f"head: {key}", f"{old.head.get(key)!r} -> {new.head.get(key)!r}"
            )
    if old.h1 != new.h1:
        tally.note("h1", f"{old.h1!r} -> {new.h1!r}")
    if old.groups != new.groups:
        tally.note("mode headings", f"{old.groups} -> {new.groups}")
    diff_lists(tally, "about", old.about, new.about)
    if squash(old.overlaps) != squash(new.overlaps):
        diff_lists(tally, "overlaps", old.overlaps, new.overlaps)
    diff_lists(tally, "feed card", old.feed, new.feed)
    diff_lists(tally, "footer", old.footer, new.footer)
    for slug in old.routes:
        if slug not in new.routes:
            tally.note("route: only old", slug)
    for key in new.routes:
        if key not in old.routes:
            tally.note("route: only new", key)
    order_old = [k for k in old.routes if k in new.routes]
    order_new = [k for k in new.routes if k in old.routes]
    if order_old != order_new:
        pairs = zip(order_old, order_new, strict=True)
        i = next(i for i, (a, b) in enumerate(pairs) if a != b)
        tally.note(
            "route order", f"from #{i}: {order_old[i:][:3]} -> {order_new[i:][:3]}"
        )
    for key, o in old.routes.items():
        n = new.routes.get(key)
        if n is None:
            continue
        # The new section's intro and desc share a class: a route without an
        # intro has its desc first.
        header = [text for text in (n.intro, n.desc) if text]
        if o.desc and o.desc not in header:
            tally.note("route desc", f"{key}: {o.desc!r} -> {header!r}")
        intro = next((text for text in header if text != o.desc), "")
        if o.intro != intro:
            tally.note("route intro", f"{key}: {o.intro!r} -> {intro!r}")
        for part in ("badge", "name"):
            if getattr(o, part) != getattr(n, part):
                tally.note(
                    f"route {part}",
                    f"{key}: {getattr(o, part)!r} -> {getattr(n, part)!r}",
                )
        if o.days != n.days:
            tally.note("route day types", f"{key}: {o.days} -> {n.days}")
        for day, (trips, times) in o.lines.items():
            if day not in n.lines:
                continue
            new_trips, new_times = n.lines[day]
            if trips != new_trips:
                tally.note("day line trips", f"{key} {day}: {trips} -> {new_trips}")
            if (
                times
                and new_times
                and (times[0], times[-1]) != (new_times[0], new_times[-1])
            ):
                old_span = f"{times[0]}-{times[-1]}"
                new_span = f"{new_times[0]}-{new_times[-1]}"
                tally.note(
                    "day line first/last", f"{key} {day}: {old_span} -> {new_span}"
                )
        if o.fare != n.fare:
            tally.note("fare line", f"{key}: {o.fare} -> {n.fare}")
        if o.stops:
            gone, extra, twice = match_stops(o.stops, n.stop_text)
            for name in gone:
                tally.note("stops: only old", f"{key}: {name}")
            for name in extra:
                tally.note("stops: only new", f"{key}: {name}")
            for name in twice:
                tally.note("stops: one name, several stations", f"{key}: {name}")
        if o.agency_link != n.agency_link:
            link = f"{key}: {o.agency_link} -> {n.agency_link}"
            tally.note("agency page link", link)


def about_heading(doc: Node) -> str:
    """The About card's heading: the first card of agencies without an id."""
    for section in doc.find_all("section", cls="card"):
        h2 = section.find("h2", cls="card-title")
        if (
            h2
            and section.find("span", cls="font-semibold")
            and not section.attrs.get("id")
        ):
            return h2.text()
    return ""


def page_sets(old_root: Path) -> list[str]:
    """ "" for the default page set, then each other set's prefix."""
    languages = json.loads((old_root / "site.json").read_text())["languages"]
    return ["", *(f"{lang}/" for lang in languages[1:])]


def is_route_page(path: Path, old_root: Path) -> bool:
    name = path.parent.name
    return (
        path.parent.parent == old_root
        and name != "fares"
        and f"{name}/" not in page_sets(old_root)
    )


# Weight.


def gz(body: bytes) -> int:
    return len(gzip.compress(body, 9))


def weight(out: Path, slug: str) -> dict[str, int]:
    old = out / "old" / slug
    new = out / "new" / slug
    routes = [p for p in old.glob("*/index.html") if is_route_page(p, old)]
    old_assets = sum(
        gz((old / name).read_bytes())
        for name in ("style.css", "map.js")
        if (old / name).exists()
    )
    doc = (new / "index.html").read_text()
    assets = set(re.findall(r'(?:href|src)="(/_app/[^"]+\.(?:css|js))"', doc))
    new_assets = sum(gz((out / "new" / a.lstrip("/")).read_bytes()) for a in assets)
    files = sorted(
        gz(p.read_bytes()) for p in (out / "data" / slug / "routes").glob("*.json")
    )
    return {
        "old index": gz((old / "index.html").read_bytes()),
        "old route pages": len(routes),
        "old route pages total": sum(gz(p.read_bytes()) for p in routes),
        "old route page median": sorted(gz(p.read_bytes()) for p in routes)[
            len(routes) // 2
        ]
        if routes
        else 0,
        "old css+js": old_assets,
        "new feed page": gz(doc.encode()),
        "new css+js (entry)": new_assets,
        "new route files": len(files),
        "new route file median": files[len(files) // 2] if files else 0,
        "new route files total": sum(files),
    }


# Report.


def report(out: Path, metas: list[dict]) -> str:
    lines = ["# Page parity", ""]
    for meta in metas:
        slug = meta["slug"]
        lines += [f"## {meta['feed']} ({slug}), old pages on {meta['today']}", ""]
        w = weight(out, slug)
        lines += ["| Page weight, gzip bytes | |", "|---|---:|"]
        lines += [f"| {k} | {v:,} |" for k, v in w.items()]
        lines.append("")
        old_root = out / "old" / slug
        for prefix in page_sets(old_root):
            new_path = out / "new" / slug / prefix / "index.html"
            if not new_path.exists():
                lines += [f"### Page set /{prefix}: no new page", ""]
                continue
            heading = about_heading(parse(old_root / prefix / "index.html"))
            old = old_page(old_root / prefix if prefix else old_root, heading)
            new = new_page(new_path, heading)
            tally = Tally()
            compare_set(tally, old, new, route_keys(out, slug))
            counts = f"{len(old.routes)} old routes, {len(new.routes)} new"
            lines += [f"### Page set /{prefix} ({counts})", ""]
            if not tally.kinds:
                lines += ["Identical.", ""]
            for kind, examples in tally.kinds.items():
                shown = "; ".join(e[:300] for e in examples[:EXAMPLES])
                lines.append(f"- **{kind}**: {len(examples)} ({shown})")
            lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("zips", nargs="+", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fresh", action="store_true", help="clear --out first")
    args = parser.parse_args()
    if args.fresh and args.out.exists():
        shutil.rmtree(args.out)
    metas = [build_old_and_data(path, args.cache, args.out) for path in args.zips]
    build_new(args.out)
    text = report(args.out, metas)
    (args.out / "report.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
