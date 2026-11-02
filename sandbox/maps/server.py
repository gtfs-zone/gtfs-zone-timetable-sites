"""Serve the maps sandbox page: params, stage outcomes and the basemap.

    pnpm run maps

On localhost:8000; a second start while one runs says so and exits.

Holds the MBTA feed, reads and writes params.json, reruns stages on each
param edit, and extracts a pmtiles basemap around the raw bbox with go-pmtiles.

Hot reload: a watcher reloads every sandbox.maps module but this one when a
.py file changes (stage caches cleared), rereads params.json when something
else writes it, and tells the page to reload when static/ changes. The page
polls /api/version. A change to server.py restarts the process (exec), and
the page reloads once it answers again.
"""

import ast
import errno
import http.server
import importlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

from sandbox.maps import params, pipeline, stages
from sandbox.maps.geo import Bbox, Frame
from sandbox.maps.pipeline import CACHE, HERE, PARAMS_FILE, load_feed, load_values

log = logging.getLogger(__name__)

STATIC = HERE / "static"
GO_PMTILES = CACHE / "bin" / "go-pmtiles"
PMTILES = CACHE / "pmtiles"
BUILDS = "https://build-metadata.protomaps.dev/builds.json"
# Basemap extract: the bbox padded by this share of its size on each side.
BASEMAP_PAD = 0.5
BASEMAP_MAX_ZOOM = 15
RANGE = re.compile(r"bytes=(\d+)-(\d*)")
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}

PORT = 8000
# Seconds between the watcher's mtime checks.
WATCH = 1.0
PACKAGE = "sandbox.maps"

pipeline.check_docs()


def mtimes(files: list[Path]) -> dict[Path, int]:
    return {f: f.stat().st_mtime_ns for f in files if f.exists()}


def module_deps() -> dict[str, set[str]]:
    """Loaded sandbox.maps modules but server -> the sandbox.maps modules
    they import."""
    deps: dict[str, set[str]] = {}
    for f in HERE.glob("*.py"):
        name = f"{PACKAGE}.{f.stem}" if f.stem != "__init__" else PACKAGE
        if f.stem == "server" or name not in sys.modules:
            continue
        found = set()
        for n in ast.walk(ast.parse(f.read_text(), filename=str(f))):
            if isinstance(n, ast.ImportFrom) and n.module == PACKAGE:
                found |= {f"{PACKAGE}.{a.name}" for a in n.names}
            elif isinstance(n, ast.ImportFrom) and (n.module or "").startswith(PACKAGE):
                found.add(n.module)
        deps[name] = found
    return deps


def reload_plan(changed: set[str]) -> list[str]:
    """The changed modules and every module importing them, each after the
    ones it imports."""
    deps = module_deps()
    hit = {f"{PACKAGE}.{Path(c).stem}" for c in changed} & set(deps)
    grew = True
    while grew:
        more = {m for m, ds in deps.items() if ds & hit} - hit
        grew = bool(more)
        hit |= more
    out: list[str] = []
    seen: set[str] = set()

    def visit(m: str) -> None:
        if m in seen or m not in hit:
            return
        seen.add(m)
        for d in sorted(deps[m]):
            visit(d)
        out.append(m)

    for m in sorted(hit):
        visit(m)
    return out


class Before:
    """The accepted line's outcomes: its commit checked out in a worktree
    (BEFORE, sharing sandbox/cache) and run by its own check --json with
    its own params.json, in a thread. done() is called when one finishes."""

    def __init__(self, done: Callable[[], None]) -> None:
        self.done = done
        self.want = ""  # commit asked for
        self.busy = False
        self.result: dict[str, object] = {"status": "none", "commit": ""}

    def ensure(self, run: dict) -> dict[str, object]:
        """The before outcome for this run: none when the working tree is
        the accepted commit itself, else the latest result, starting a
        build when the accepted commit moved."""
        commit = pipeline.git("rev-parse", "--short", pipeline.ACCEPTED)
        if (
            run["branch"] == pipeline.ACCEPTED
            and run["commit"] == commit
            and not run["uncommitted"]
        ):
            return {"status": "same", "commit": commit}
        self.want = commit
        if not self.busy and self.result["commit"] != commit:
            self.busy = True
            self.result = {"status": "running", "commit": commit}
            threading.Thread(target=self.build, daemon=True).start()
        return self.result

    def build(self) -> None:
        while True:
            commit = self.want
            try:
                self.result = self.run(commit)
            except Exception as e:
                log.exception("before failed")
                self.result = {"status": "failed", "commit": commit, "error": str(e)}
            if self.want == commit:
                break
        self.busy = False
        self.done()

    @staticmethod
    def run(commit: str) -> dict[str, object]:
        wt = pipeline.BEFORE
        if (wt / ".git").exists():
            pipeline.git("-C", str(wt), "checkout", "--detach", "--force", commit)
        else:
            pipeline.git("worktree", "add", "--detach", str(wt), commit)
        link = wt / "sandbox" / "cache"
        if not link.exists():
            link.symlink_to(CACHE)
        out = CACHE / "before.json"
        out.unlink(missing_ok=True)
        log.info("before: running check at %s", commit)
        cmd = [sys.executable, "-m", f"{PACKAGE}.check", "--json", str(out)]
        p = subprocess.run(cmd, cwd=wt, capture_output=True, text=True, timeout=1800)
        if not out.exists():
            tail = "\n".join((p.stderr or p.stdout).strip().splitlines()[-6:])
            return {"status": "failed", "commit": commit, "error": tail}
        data = json.loads(out.read_text())
        return {"status": "ready", "commit": commit, "stages": data["stages"]}


class Sandbox:
    """The feed, the param values and the basemap extract, behind one lock."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.runner = stages.Runner(pipeline.STAGES)
        self.values = load_values()
        self.feed_types: tuple[int, ...] = ()
        self.ensure_feed()
        self.before = Before(self.before_done)
        self.write()
        # Bumped on a code or params.json reload, and on a static/ change.
        self.version = 0
        self.reloaded = time.strftime("%H:%M:%S")
        self.static_version = 0
        self.reload_error = ""
        self.code = mtimes(sorted(HERE.glob("*.py")))
        self.static = mtimes(sorted(STATIC.iterdir()))
        threading.Thread(target=self.watch, daemon=True).start()
        self.basemap: dict[str, object] = {"status": "none"}
        self.basemap_bbox: Bbox | None = None
        self.basemap_name = ""

    def write(self) -> None:
        PARAMS_FILE.write_text(json.dumps(self.values, indent=2) + "\n")
        self.params_mtime = PARAMS_FILE.stat().st_mtime_ns

    def watch(self) -> None:
        while True:
            time.sleep(WATCH)
            try:
                self.check_files()
            except Exception:
                log.exception("watcher")

    def check_files(self) -> None:
        code = mtimes(sorted(HERE.glob("*.py")))
        static = mtimes(sorted(STATIC.iterdir()))
        with self.lock:
            if code != self.code:
                files = set(code) | set(self.code)
                changed = {f.name for f in files if code.get(f) != self.code.get(f)}
                self.code = code
                self.reload_code(changed)
            if PARAMS_FILE.stat().st_mtime_ns != self.params_mtime:
                log.info("params.json changed on disk: reread")
                self.values = load_values()
                self.write()
                self.version += 1
            if static != self.static:
                self.static = static
                self.static_version += 1

    def reload_code(self, changed: set[str]) -> None:
        """Reload every sandbox.maps module but server; on failure keep the
        old runner and report the error to the page."""
        log.info("code changed (%s): reload", ", ".join(sorted(changed)))
        if "server.py" in changed:
            log.info("server.py changed: restart")
            os.execv(sys.executable, [sys.executable, "-m", f"{PACKAGE}.server"])
        try:
            plan = reload_plan(changed)
            for name in plan:
                importlib.reload(sys.modules[name])
            pipeline.check_docs()
            runner = stages.Runner(pipeline.STAGES)
            # Keep the cache of a stage whose module and inputs are unchanged.
            fresh: set[str] = set()
            for st in runner.stages:
                if st.run.__module__ in plan or fresh & set(st.inputs):
                    fresh.add(st.name)
                elif st.name in self.runner.cache:
                    runner.cache[st.name] = self.runner.cache[st.name]
            log.info("reloaded %d modules, rerunning %s", len(plan), sorted(fresh))
        except Exception as e:
            log.exception("reload failed")
            tb = traceback.format_exc().strip().splitlines()
            head = f"reload failed: {type(e).__name__}: {e}"
            self.reload_error = "\n".join([head, *tb[-6:]])
        else:
            self.runner = runner
            self.reload_error = ""
            self.values = load_values()
            self.write()
        self.reloaded = time.strftime("%H:%M:%S")
        self.version += 1

    def edit(self, group: str, name: str, value: object) -> None:
        schema = pipeline.SCHEMA
        if group not in schema or name not in {p.name for p in schema[group]}:
            raise ValueError(f"unknown param {group}.{name}")
        if group in ("view", "feed"):
            checked = self.values[group] | {name: value}
            params.resolve(schema[group], checked)
            if group == "feed":
                pipeline.route_types(checked)
        self.values[group][name] = value
        self.write()

    def before_done(self) -> None:
        with self.lock:
            self.version += 1

    def ensure_feed(self) -> None:
        """Load the feed again when the feed group's types changed."""
        types = pipeline.route_types(self.values["feed"])
        if types != self.feed_types:
            self.feed_key, self.feed = load_feed(self.values["feed"])
            self.feed_types = types

    def state(self) -> dict:
        self.ensure_feed()
        run = pipeline.running(self.values)
        outcomes = self.runner.run_all(
            {"feed": (self.feed_key, self.feed)}, self.values
        )
        raw_result = outcomes["raw"].result
        if raw_result is not None:
            self.ensure_basemap(raw_result.frame.bbox)
        return {
            "schema": {
                g: [p.schema() for p in ps] for g, ps in pipeline.SCHEMA.items()
            },
            "docs": pipeline.DOCS,
            "values": self.values,
            "stages": [pipeline.stage_json(name, o) for name, o in outcomes.items()],
            "frame": raw_result and frame_json(raw_result.frame),
            "basemap": self.basemap,
            "version": self.version,
            "reload_error": self.reload_error,
            "running": run | {"reloaded": self.reloaded},
            "before": self.before_json(run),
        }

    def before_json(self, run: dict) -> dict[str, object]:
        """The before outcome, its stages' panels only those shown."""
        out = dict(self.before.ensure(run)) | {"branch": pipeline.ACCEPTED}
        shown = set(self.values["view"]["panels"])
        if "stages" in out:
            out["stages"] = [
                s | {"panels": {k: v for k, v in s["panels"].items() if k in shown}}
                if "panels" in s
                else s
                for s in out["stages"]
            ]
        return out

    def ensure_basemap(self, bbox: Bbox) -> None:
        """Start extracting the basemap for bbox unless it is current or cached."""
        if bbox == self.basemap_bbox:
            return
        self.basemap_bbox = bbox
        s, w, n, e = bbox
        dy, dx = (n - s) * BASEMAP_PAD, (e - w) * BASEMAP_PAD
        padded = (w - dx, s - dy, e + dx, n + dy)
        name = "_".join(f"{v:.4f}" for v in padded) + f"_z{BASEMAP_MAX_ZOOM}.pmtiles"
        self.basemap_name = name
        if (PMTILES / name).exists():
            self.basemap = {"status": "ready", "url": f"/basemap/{name}"}
            return
        self.basemap = {"status": "making"}
        threading.Thread(target=self.extract, args=(name, padded), daemon=True).start()

    def extract(self, name: str, padded: tuple[float, ...]) -> None:
        try:
            request = urllib.request.Request(BUILDS, headers={"User-Agent": "curl/8"})
            with urllib.request.urlopen(request, timeout=30) as r:
                build = json.load(r)[-1]["key"]
            PMTILES.mkdir(parents=True, exist_ok=True)
            tmp = PMTILES / f"{name}.part"
            cmd = [
                str(GO_PMTILES),
                "extract",
                f"https://build.protomaps.com/{build}",
                str(tmp),
                "--bbox=" + ",".join(f"{v:.6f}" for v in padded),
                f"--maxzoom={BASEMAP_MAX_ZOOM}",
            ]
            log.info("basemap: %s", " ".join(cmd))
            subprocess.run(cmd, check=True, capture_output=True, timeout=600)
            tmp.rename(PMTILES / name)
            status = {"status": "ready", "url": f"/basemap/{name}"}
        except Exception as e:
            log.exception("basemap extract failed")
            status = {"status": "failed", "error": f"{type(e).__name__}: {e}"}
        with self.lock:
            if self.basemap_name == name:
                self.basemap = status


def frame_json(frame: Frame) -> dict:
    lat, lon = frame.center
    return {"lat": lat, "lon": lon, "box": frame.box()}


class Handler(http.server.BaseHTTPRequestHandler):
    sandbox: Sandbox

    def log_message(self, format: str, *args: object) -> None:
        log.debug(format, *args)

    def send_body(self, body: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, value: object, status: int = 200) -> None:
        self.send_body(json.dumps(value).encode(), "application/json", status)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            path = "/static/index.html"
        if path == "/api/version":
            sb = self.sandbox
            self.send_json(
                {
                    "version": sb.version,
                    "static": sb.static_version,
                    "error": sb.reload_error,
                }
            )
        elif path == "/api/state":
            with self.sandbox.lock:
                t0 = time.perf_counter()
                state = self.sandbox.state()
            log.info("state in %d ms", (time.perf_counter() - t0) * 1000)
            self.send_json(state)
        elif path.startswith("/static/"):
            file = STATIC / path.removeprefix("/static/")
            if file.parent != STATIC or not file.is_file():
                self.send_error(404)
                return
            self.send_body(file.read_bytes(), TYPES.get(file.suffix, "text/plain"))
        elif path.startswith("/basemap/"):
            self.send_range(PMTILES / path.removeprefix("/basemap/"))
        else:
            self.send_error(404)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/param":
            self.send_error(404)
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with self.sandbox.lock:
            try:
                self.sandbox.edit(body["stage"], body["name"], body["value"])
            except (KeyError, ValueError) as e:
                self.send_json({"error": str(e)}, 400)
                return
            state = self.sandbox.state()
        self.send_json(state)

    def send_range(self, file: Path) -> None:
        """The pmtiles file, answering a single byte range with 206."""
        if file.parent != PMTILES or not file.is_file():
            self.send_error(404)
            return
        size = file.stat().st_size
        match = RANGE.fullmatch(self.headers.get("Range", ""))
        if not match:
            self.send_body(file.read_bytes(), "application/octet-stream")
            return
        start = int(match[1])
        end = min(int(match[2]) if match[2] else size - 1, size - 1)
        if start >= size:
            self.send_error(416)
            return
        with file.open("rb") as f:
            f.seek(start)
            body = f.read(end - start + 1)
        self.send_response(206)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    try:
        httpd = http.server.ThreadingHTTPServer(("localhost", PORT), Handler)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        sys.exit(f"a maps server already runs on http://localhost:{PORT}/")
    Handler.sandbox = Sandbox()
    print(f"http://localhost:{PORT}/")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
