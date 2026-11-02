"""Run every stage headless and print what changed, for trial and error
without the page.

    uv run --group sandbox python -m sandbox.maps.check [options]

    --set stage.param=value   override a param value (JSON, else a string);
                              repeatable, params.json is never written
    --until stage             stop after this stage
    --save NAME               write baselines/NAME.json
    --diff NAME               print only what differs from baselines/NAME.json
    --issues stage[:kind]     list that stage's issues (text and target)
    --limit N                 issues listed (default 20)
    --json PATH               write every stage's outcome as the server sends
                              it (panels, stats, issues, keys) to PATH

Per stage: ms, issue counts by kind, scalar stats and a short hash per
panel, so an unchanged panel is byte-identical.
"""

import argparse
import hashlib
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from sandbox.maps.params import resolve
from sandbox.maps.pipeline import (
    HERE,
    SCHEMA,
    STAGES,
    load_feed,
    load_values,
    running,
    running_line,
    stage_json,
)
from sandbox.maps.stages import Outcome, Runner

BASELINES = HERE / "baselines"


def scalars(stats: dict, prefix: str = "") -> dict[str, object]:
    """Stats flattened to dotted keys, keeping numbers, strings and bools."""
    out: dict[str, object] = {}
    for k, v in stats.items():
        if isinstance(v, dict):
            out |= scalars(v, f"{prefix}{k}.")
        elif isinstance(v, (int, float, str, bool)) or v is None:
            out[f"{prefix}{k}"] = round(v, 3) if isinstance(v, float) else v
    return out


def summary(o: Outcome) -> dict:
    if o.stale:
        return {"stale": True}
    if o.result is None:
        return {"error": o.error["exception"], "ms": o.ms}
    r = o.result
    return {
        "ms": o.ms,
        "issues": dict(sorted(Counter(i.kind for i in r.issues).items())),
        "stats": scalars(r.stats),
        "panels": {
            name: hashlib.sha256(svg.encode()).hexdigest()[:10]
            for name, svg in r.panels.items()
        },
    }


def parse_set(items: list[str], values: dict[str, dict]) -> None:
    for item in items:
        target, _, text = item.partition("=")
        group, _, name = target.partition(".")
        if group not in SCHEMA or name not in {p.name for p in SCHEMA[group]}:
            raise SystemExit(f"unknown param {target}")
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            value = text
        values[group][name] = value
    resolve(SCHEMA["view"], values["view"])
    resolve(SCHEMA["feed"], values["feed"])


def print_full(name: str, s: dict) -> None:
    if s.get("stale"):
        print(f"{name}: stale")
        return
    if "error" in s:
        print(f"{name}: ERROR {s['error']}")
        return
    issues = " ".join(f"{k} {v}" for k, v in s["issues"].items()) or "none"
    print(f"{name} ({s['ms']} ms)")
    print(f"  issues: {issues}")
    if s["stats"]:
        print("  stats: " + ", ".join(f"{k} {v}" for k, v in s["stats"].items()))
    print("  panels: " + " ".join(f"{k} {v}" for k, v in s["panels"].items()))


def print_diff(name: str, s: dict, b: dict | None) -> None:
    if b is None:
        print(f"{name}: new stage")
        print_full(name, s)
        return
    lines = []
    for field in ("stale", "error"):
        if s.get(field) != b.get(field):
            lines.append(f"{field}: {b.get(field)} -> {s.get(field)}")
    for field in ("issues", "stats", "panels"):
        now, was = s.get(field, {}), b.get(field, {})
        for k in sorted(set(now) | set(was)):
            if field == "stats" and k.startswith("ms "):
                continue  # timings, printed on the stage line
            if now.get(k) != was.get(k):
                lines.append(f"{field} {k}: {was.get(k, '-')} -> {now.get(k, '-')}")
    ms = f" ({b.get('ms', '-')} -> {s.get('ms', '-')} ms)"
    if lines:
        print(name + ms)
        for line in lines:
            print("  " + line)


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    ap = argparse.ArgumentParser(description="Run the maps stages headless.")
    ap.add_argument("--set", action="append", default=[], metavar="stage.param=v")
    ap.add_argument("--until")
    ap.add_argument("--save")
    ap.add_argument("--diff")
    ap.add_argument("--issues")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--json")
    args = ap.parse_args()

    names = [s.name for s in STAGES]
    if args.until and args.until not in names:
        raise SystemExit(f"unknown stage {args.until}")
    stages = STAGES[: names.index(args.until) + 1] if args.until else STAGES
    values = load_values()
    parse_set(args.set, values)
    print(running_line(running(values)))
    key, feed = load_feed(values["feed"])
    outcomes = Runner(stages).run_all({"feed": (key, feed)}, values)
    summaries = {name: summary(o) for name, o in outcomes.items()}

    if args.diff:
        base = json.loads((BASELINES / f"{args.diff}.json").read_text())
        print(f"against {args.diff}" + (f", set {args.set}" if args.set else ""))
        for name, s in summaries.items():
            print_diff(name, s, base["stages"].get(name))
        for name in base["stages"]:
            if name not in summaries and not args.until:
                print(f"{name}: removed")
    else:
        for name, s in summaries.items():
            print_full(name, s)

    for name, o in outcomes.items():
        if o.error:
            tb = o.error["traceback"].strip().splitlines()
            print(f"\n{name} traceback (last lines):")
            print("\n".join(tb[-8:]))

    if args.issues:
        stage, _, kind = args.issues.partition(":")
        o = outcomes.get(stage)
        if o is None or o.result is None:
            raise SystemExit(f"no result for {stage}")
        found = [i for i in o.result.issues if not kind or i.kind == kind]
        print(f"\n{stage} issues{':' + kind if kind else ''}: {len(found)}")
        for i in found[: args.limit]:
            print(f"  [{i.kind}] {i.text}" + (f" ({i.target})" if i.target else ""))

    if args.json:
        out = {
            "running": running(values),
            "stages": [stage_json(name, o) for name, o in outcomes.items()],
        }
        Path(args.json).write_text(json.dumps(out))
    if args.save:
        BASELINES.mkdir(exist_ok=True)
        out = {"set": args.set, "values": values, "stages": summaries}
        (BASELINES / f"{args.save}.json").write_text(json.dumps(out, indent=1) + "\n")
        print(f"saved baselines/{args.save}.json")
    if any(o.error for o in outcomes.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
