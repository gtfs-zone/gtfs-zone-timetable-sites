# Deploying the page server

`web/` runs as a container on the gtfs.zone k3s cluster at globe.gtfs.zone,
like rt-api; the manifests are in gtfs-zone-infra (`gtfs/timetable-sites-web.yaml`).

## Releasing

`web/` has its own version in `web/package.json` (shown in the footer) and its
own `web-v*` tags, apart from the Python package's `v*` (CONTRIBUTING.md). On
`main`:

```bash
cd web
cz bump                   # bumps web/package.json, commits, tags web-v<version>
git push --follow-tags origin main
```

Commitizen cannot tell which commits touched `web/`, so it guesses the
increment from every commit since the last `web-v*` tag; pass
`--increment PATCH|MINOR` when that is wrong. There is no changelog for `web/`.

The tag push runs `.github/workflows/build-web.yml`: the check workflow, then
`web/Dockerfile` built and pushed to
`ghcr.io/gtfs-zone/gtfs-zone-timetable-sites-web` (tagged `web-v<version>` and
`latest`), then its digest recorded in gtfs-zone-infra's
`gtfs/kustomization.yaml`. ArgoCD rolls it out. Rollback: point that image
back at an earlier digest in gtfs-zone-infra.

## The image

`web/Dockerfile`, built from the repo root
(`docker build -f web/Dockerfile .`, context limited by
`web/Dockerfile.dockerignore`): Node 24, the built server alone
(`node dist/server/entry.mjs`, no `node_modules`), as the `node` user,
listening on `0.0.0.0:4321`. Its settings are the environment variables in
README.md; the cluster sets `DATA_ORIGIN=https://sites.gtfs.zone` (the bucket's host) and the
cache sizes. Gatus checks `https://globe.gtfs.zone/_health`, which is 503
until `_data/v<DATA_SCHEMA>/root.json` is in the bucket.

## Settings

- Secret `INFRA_DEPLOY_KEY`: the same write deploy key on gtfs-zone-infra
  that `build.yml` uses.
- The ghcr.io package `gtfs-zone-timetable-sites-web` is created by the first
  push; make it public (or give the cluster a pull secret) as for the other
  images.
