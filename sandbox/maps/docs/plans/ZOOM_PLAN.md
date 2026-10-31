# Zoom branch plan

Read `sandbox/maps/docs/branches/zoom.md` first. One box per agent, then stop.

## Phase 0: branch infra

- [ ] `view.branches` param (strings, default `["sketch"]`). `Runner.run_all`
      skips a stage whose `branch` is not listed (no compute, panels
      hidden). `check --branch NAME` adds a branch for that run.
- [ ] `Stage.values_from`: a forked stage resolves the main stage's param
      values merged with overrides from the branch's section (e.g.
      `zoom.overrides.raw.bbox`). The cache key includes both.
- [ ] `branch.py`: `fork(stage, branch, rename)` returns a `Stage` named
      `<branch>_<name>`, inputs renamed, `run` wrapped to pass them under
      the main names. No param controls of its own on the page.

## Phase 1: measure tiers (no map drawing)

- [ ] Stage `zoom_tiers` (raw, match): per route mode, trips, length in
      bbox, mean stop spacing, service-km, share of network service-km, km
      shared with other routes. Side table and stats.
- [ ] Params `rule` (`service_km` | `length` | `spacing` | `trips`) and
      `share`: primary = routes covering the top `share` of the metric, a
      higher mode always primary. Start with `service_km`.
- [ ] Panel: primaries thick, secondaries thin, on the raw lines.

## Phase 2: primary-only map

- [ ] `zoom_raw` = `Raw` with only primary patterns.
- [ ] Fork pairs through nocut_map on `zoom_raw` with `fork()`. No new
      drawing code. Save `baselines/zoom_main.json`.

## Phase 3: secondary underlay

- [ ] Secondary paths (main-line `match` paths of secondary patterns,
      simplified) as one layer under the primaries at transfer bar width,
      no offsets, no order.
- [ ] A secondary ends in the primary stop / hub it reaches; same marker
      size.
- [ ] A transfer bar at every primary stop a secondary serves, even inside
      a primary's corridor.
