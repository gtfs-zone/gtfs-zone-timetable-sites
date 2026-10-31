# Branch zoom

Goal: a zoomed-out map. Primary services draw as today; secondary services
become thin underlay lines beneath them:

- width = transfer bar width, no offsets, no route order, overlapping
- still run into their stops; stop markers keep the same size
- always make a transfer bar at a primary stop, even in a primary's corridor

Which routes are secondary is open (service-km, length, stop spacing, mode);
`zoom_tiers` measures them so the human can pick a rule.

## Rules

- Plan: `/ZOOM_PLAN.md` (not `CURRENT_PLAN.md`). Do the next unticked box
  only, then stop and report: what changed, `check` output, which stage /
  panel / ids to look at. The human verifies.
- Off by default: branch stages run only when `zoom` is in `view.branches`
  (page view group) or with `check --branch zoom`.
- Main line untouched: `check --diff main` prints nothing after every
  change. A hook in a shared module (`nocut.py`, `built.py`, `ring_draw.py`,
  `transfers.py`) is a param or argument whose default keeps it that way.
- Forked stages (`zoom_<name>`, made by `branch.fork`) run the main stage
  code on zoom inputs, with the main stage's params plus overrides from the
  `zoom` section of `params.json`.
- Baselines are `zoom_*` (`zoom_main` is the accepted branch state).
- Log in `experiments.md` with a `zoom:` prefix.

## Commands

```bash
uv run --group sandbox python -m sandbox.maps.check --diff main
uv run --group sandbox python -m sandbox.maps.check --branch zoom --diff zoom_main
```
