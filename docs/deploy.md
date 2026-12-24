# Deploying the UI code location

`web/` is built into the image of the UI step: a Dagster code location
(`web/pipeline/`, module `gtfs_zone_timetable_sites_pages.definitions`) in
feed-catalog's instance, beside the data code location, whose asset
`site_pages` renders the pages into the website bucket that Garage serves at
globe.gtfs.zone ([ADR 0001](adr/0001-pages-rendered-by-a-ui-step.md)). The
manifests are in gtfs-zone-infra.

## Releasing

`web/` has its own version in `web/package.json` (shown in the footer, and
copied into `web/pipeline/pyproject.toml`) and its own `web-v*` tags, apart
from the Python package's `v*` (CONTRIBUTING.md). On `main`:

```bash
cd web
cz bump                   # bumps web/package.json and pipeline/pyproject.toml, commits, tags web-v<version>
git push --follow-tags origin main
```

Commitizen cannot tell which commits touched `web/`, so it guesses the
increment from every commit since the last `web-v*` tag; pass
`--increment PATCH|MINOR` when that is wrong. There is no changelog for `web/`.

The tag push runs `.github/workflows/build-web.yml`: the check workflow, then
`web/Dockerfile` built and pushed to
`ghcr.io/gtfs-zone/gtfs-zone-timetable-sites-web` (tagged `web-v<version>` and
`latest`), then its digest recorded in gtfs-zone-infra's
`gtfs/kustomization.yaml`. ArgoCD rolls it out. The new build's hash is the
asset's code version, so the automation renders every page once the code
location reloads. Rollback: point that image back at an earlier digest; the
old build renders every page again.

## The image

`web/Dockerfile`, built from the repo root
(`docker build -f web/Dockerfile .`, context limited by
`web/Dockerfile.dockerignore`): Python 3.13 with the code location's venv, Node
24 and the render build (`web/dist/`, no `node_modules`) with its runner
(`web/render/`), as the `pages` user, serving gRPC on `0.0.0.0:4000`
(`dagster api grpc`). With DefaultRunLauncher a run executes inside the pod,
so its memory limit covers the code server, the runner and
`PAGES_WORKERS` processes of up to `PAGES_WORKER_HEAP_MB` heap each.

## Settings

The code location needs the instance config and run storage credentials like
the data code location (`DAGSTER_HOME`, `DATABASE_URL`, the mounted
`dagster.yaml`), `gtfs_zone_timetable_sites_pages` among the instance's
`managed_python_loggers`, and:

- `S3_ENDPOINT`, `S3_BUCKET` (default `globe.gtfs.zone`), `S3_REGION`
  (default `garage`), `S3_ACCESS_KEY`, `S3_SECRET_KEY`: write access to the
  website bucket.
- `DATA_ORIGIN`: where pages read the data at render, e.g. Garage's website
  endpoint `http://garage:3902` with `DATA_HOST=globe.gtfs.zone`.
- Optional: `DATA_PUBLIC_BASE` (default `/`, the pages' own origin),
  `PAGES_PREFIX`, `PAGES_WORKERS`, `PAGES_WORKER_HEAP_MB`,
  `PAGES_PAGE_TIMEOUT`, `DATA_CACHE_MB`, and `INDEXNOW_KEY` when the data code
  location sets one (README.md).

The bucket's website config: index document `index.html`, error document
`error.html`. The secret `INFRA_DEPLOY_KEY` is the same write deploy key on
gtfs-zone-infra that `build.yml` uses.
