"""Stages and their runner: each stage takes its params and named inputs
(roots or earlier stages' data) and returns a Result. Outcomes are cached
by the stage's raw params and its inputs' keys."""

import hashlib
import json
import time
import traceback
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from sandbox.maps.geo import Box, Frame
from sandbox.maps.params import Param, resolve

# Cached outcomes kept per stage.
KEEP = 4


@dataclass
class Issue:
    kind: str
    text: str
    target: str | None = None  # data-id of the object to select
    box: Box | None = None  # m, zoomed to when picked


@dataclass(frozen=True)
class Key:
    """A map key row: a swatch, what it is, and how to read it."""

    swatch: str  # SVG fragment in a SWATCH box, in px
    label: str
    text: str = ""


# Swatch box width and height in px.
SWATCH = (28, 14)


def line_swatch(
    color: str, width: float = 3, dash: str = "", opacity: float = 1
) -> str:
    w, h = SWATCH
    return (
        f'<line x1="2" y1="{h / 2}" x2="{w - 2}" y2="{h / 2}" stroke="{color}"'
        f' stroke-width="{width}" stroke-dasharray="{dash}"'
        f' stroke-opacity="{opacity}" stroke-linecap="round"/>'
    )


def dot_swatch(fill: str, stroke: str, width: float = 1.5, r: float = 4.5) -> str:
    w, h = SWATCH
    return (
        f'<circle cx="{w / 2}" cy="{h / 2}" r="{r}" fill="{fill}" stroke="{stroke}"'
        f' stroke-width="{width}"/>'
    )


@dataclass
class Result:
    panels: dict[str, str]  # panel name -> SVG fragment in m
    stats: dict[str, object]
    issues: list[Issue]
    data: object
    frame: Frame | None = None
    side: str = ""  # HTML for the stage's side section
    key: dict[str, list[Key]] = field(default_factory=dict)  # panel name -> rows


@dataclass(frozen=True)
class Stage:
    name: str
    params: tuple[Param, ...]
    inputs: tuple[str, ...]
    run: Callable[..., Result]
    doc: str = ""  # overview, in Param.doc's format
    zoom: bool = False  # run takes view.zoom and unzoomed params


@dataclass
class Outcome:
    result: Result | None = None
    error: dict | None = None  # exception, traceback, params
    stale: bool = False
    ms: int = 0
    key: str = ""


@dataclass
class Runner:
    stages: tuple[Stage, ...]
    cache: dict[str, OrderedDict[str, Outcome]] = field(default_factory=dict)

    def run_all(
        self, roots: dict[str, tuple[str, object]], values: dict[str, dict]
    ) -> dict[str, Outcome]:
        """Each stage's outcome; a stage after a failed or stale input is stale."""
        keys = {name: key for name, (key, _) in roots.items()}
        data = {name: value for name, (_, value) in roots.items()}
        out: dict[str, Outcome] = {}
        owner: dict[str, str] = {}  # panel key -> stage, keys unique
        for stage in self.stages:
            if any(i not in data for i in stage.inputs):
                out[stage.name] = Outcome(stale=True)
                continue
            raw = values.get(stage.name, {})
            zoom = zoom_of(stage, values)
            key = hashlib.sha256(
                json.dumps(
                    [stage.name, raw, zoom, [keys[i] for i in stage.inputs]],
                    sort_keys=True,
                ).encode()
            ).hexdigest()[:16]
            cached = self.cache.setdefault(stage.name, OrderedDict())
            outcome = cached.get(key) or self.run_one(stage, raw, zoom, data, key)
            cached[key] = outcome
            cached.move_to_end(key)
            while len(cached) > KEEP:
                cached.popitem(last=False)
            out[stage.name] = outcome
            if outcome.result is not None:
                keys[stage.name] = key
                data[stage.name] = outcome.result.data
                for p in outcome.result.panels:
                    if owner.setdefault(p, stage.name) != stage.name:
                        raise ValueError(f"panel {p} from {owner[p]} and {stage.name}")
        return out

    @staticmethod
    def run_one(stage: Stage, raw: dict, zoom: float, data: dict, key: str) -> Outcome:
        t0 = time.perf_counter()
        try:
            inputs = {i: data[i] for i in stage.inputs}
            if stage.zoom:
                result = stage.run(resolve(stage.params, raw), zoom=zoom, **inputs)
            else:
                result = stage.run(resolve(stage.params, raw, zoom), **inputs)
            if unkeyed := [p for p in result.panels if not result.key.get(p)]:
                raise ValueError(f"panels without a map key: {unkeyed}")
        except Exception as e:
            error = {
                "exception": f"{type(e).__name__}: {e}",
                "traceback": traceback.format_exc(),
                "params": raw,
            }
            return Outcome(error=error, ms=elapsed(t0), key=key)
        return Outcome(result=result, ms=elapsed(t0), key=key)


def zoom_of(stage: Stage, values: dict[str, dict]) -> float:
    """view.zoom for a stage with drawing lengths, else 1 (so its cache key
    does not change with zoom)."""
    if not any(p.zooms for p in stage.params):
        return 1.0
    return float(values.get("view", {}).get("zoom", 1.0))


def elapsed(t0: float) -> int:
    return round((time.perf_counter() - t0) * 1000)
