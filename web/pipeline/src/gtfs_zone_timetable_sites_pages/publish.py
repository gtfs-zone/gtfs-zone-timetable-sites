"""One render step run: hashed assets up first, then the pages and files the
runner (`web/render/run.ts`) rendered, then the removals, the manifest and the
retirement of assets no build names any more."""

import json
import logging
import os
import subprocess
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from gtfs_zone_timetable_sites_pages.bucket import IMMUTABLE, SHORT, Bucket

log = logging.getLogger(__name__)

ASSETS = "_app/"
# The runner's manifest of every page's inputs, and when each asset no build
# names was first seen unused. Beside the pages: the bucket is what they
# describe.
MANIFEST = "_pages/manifest.json"
RETIRED = "_pages/retired-assets.json"
# Uploads at once: a full render writes every page.
UPLOADS = 8
# Days an asset stays after the build naming it is replaced: a page a browser
# or proxy still holds (pages are cached SHORT) keeps its scripts and styles.
KEEP_ASSET_DAYS = 7


def asset_keys(client: Path) -> dict[str, Path]:
    """The build's hashed assets by bucket key."""
    root = client / ASSETS
    if not root.is_dir():
        return {}
    return {
        f"{ASSETS}{path.relative_to(root).as_posix()}": path
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def upload_assets(bucket: Bucket, client: Path) -> int:
    """Upload the build's hashed assets the bucket does not have yet."""
    stored = bucket.list_keys(ASSETS)
    missing = {
        key: path for key, path in asset_keys(client).items() if key not in stored
    }
    for key, path in missing.items():
        bucket.put(key, path.read_bytes(), IMMUTABLE)
    return len(missing)


def retire_assets(bucket: Bucket, client: Path, today: date) -> int:
    """Delete stored assets no build has named for KEEP_ASSET_DAYS, noting
    when each unnamed one was first seen. Returns how many were deleted."""
    current = set(asset_keys(client))
    unused = bucket.list_keys(ASSETS) - current
    old = json.loads(bucket.get(RETIRED) or b"{}")
    retired = {key: old.get(key, today.isoformat()) for key in sorted(unused)}
    expired = {
        key
        for key, since in retired.items()
        if (today - date.fromisoformat(since)).days > KEEP_ASSET_DAYS
    }
    bucket.delete(expired)
    retired = {key: since for key, since in retired.items() if key not in expired}
    if retired != old:
        bucket.put(RETIRED, json.dumps(retired, sort_keys=True).encode())
    return len(expired)


@dataclass
class Settings:
    """Where the frontend build and its runner are, and the runner's env."""

    web: Path
    env: dict[str, str] = field(default_factory=lambda: dict(os.environ))

    @property
    def dist(self) -> Path:
        return self.web / "dist"


def build_info(dist: Path) -> dict:
    """dist/build.json: the frontend build's `version` hash and `release`."""
    return json.loads((dist / "build.json").read_text())


Runner = Callable[[list[str], dict[str, str], Path], None]


def run_node(args: list[str], env: dict[str, str], cwd: Path) -> None:
    """Run the renderer, passing its output on line by line to the log."""
    with subprocess.Popen(
        ["node", *args],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as process:
        assert process.stdout is not None
        for line in process.stdout:
            log.info("%s", line.rstrip())
    if process.returncode:
        raise RuntimeError(f"the renderer exited with {process.returncode}")


def publish_pages(
    bucket: Bucket,
    settings: Settings,
    today: date,
    runner: Runner = run_node,
) -> dict:
    """Render every page whose inputs changed and bring the bucket in line;
    returns the runner's report with the asset counts."""
    client = settings.dist / "client"
    uploaded_assets = upload_assets(bucket, client)
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / "out"
        old = Path(work) / "manifest.json"
        args = [str(settings.web / "render" / "run.ts"), "--out", str(out)]
        args += ["--dist", str(settings.dist), "--today", today.isoformat()]
        stored = bucket.get(MANIFEST)
        if stored is not None:
            old.write_bytes(stored)
            args += ["--manifest", str(old)]
        runner(args, settings.env, settings.web)
        report = json.loads((out / "report.json").read_text())
        objects = out / "objects"
        # A sitemap may name a page only once it is up.
        pages = [key for key in report["upload"] if key.endswith(".html")]
        files = [key for key in report["upload"] if not key.endswith(".html")]
        for keys in (pages, files):
            with ThreadPoolExecutor(UPLOADS) as pool:
                list(
                    pool.map(
                        lambda key: bucket.put(
                            key, (objects / key).read_bytes(), SHORT
                        ),
                        keys,
                    )
                )
        bucket.delete(set(report["remove"]))
        if report["changed"]:
            bucket.put(MANIFEST, (out / "manifest.json").read_bytes())
    report["assetsUploaded"] = uploaded_assets
    report["assetsDeleted"] = retire_assets(bucket, client, today)
    return report
