# Deploying the page server

`web/` is released by release-please and deployed to OpenRail's Uberspace by
`.github/workflows/deploy-web.yml`:

- A push to `main` opens or updates the release PR for `web/`
  (`release-please-config.json`). Merging it tags `web-v<version>`.
- The tag push builds `web/` (`scripts/build-web.sh production`), uploads
  `server/`, `client/` and `deploy/gtfs-zone-globe.ini` to
  `${WEB_DIR_BASE}/globe.gtfs.zone` with web-deployment-action, then over SSH
  installs the ini into `~/etc/services.d/` and restarts the service.
- Rollback: run the workflow by hand with an earlier `web-v*` tag.
- A pull request touching the frontend gets a static preview of the example
  feeds at `${WEB_DOMAIN_PREVIEW}/sites-pr-<n>/`, its data pulled from
  `DATA_ORIGIN` at build time.

The Python package keeps its own `v*` tags (`cz bump`, CONTRIBUTING.md).

## GitHub settings

- Secret `SSH_KEY`: private key of the Uberspace user, its public half in
  that user's `~/.ssh/authorized_keys`.
- Variables `WEB_SSH_HOST`, `WEB_SSH_USER`, `WEB_DIR_BASE`,
  `WEB_DIR_PREVIEW_BASE`, `WEB_DOMAIN_PREVIEW`: OpenRail's org variables, or
  repo variables with the same values.
- Variable `DATA_ORIGIN` (optional): the bucket previews read from; default
  `https://sites.gtfs.zone`.
- Secrets `RELEASER_CLIENT_ID`, `RELEASER_PRIVATE_KEY`: OpenRail's releaser
  app, installed on the repo.
- Environment `production`.

## One-time Uberspace setup

As the Uberspace user, over SSH:

```bash
uberspace tools version use node 24                 # the server needs Node 22.23.4 or later
mkdir -p "$WEB_DIR_BASE/globe.gtfs.zone"             # WEB_DIR_BASE as in the GitHub variable
ln -s "$WEB_DIR_BASE/globe.gtfs.zone" ~/globe.gtfs.zone
cat > ~/etc/gtfs-zone-globe.env <<'EOF'
DATA_ORIGIN=https://<the bucket's origin>
EOF
uberspace web domain add globe.gtfs.zone
uberspace web backend set globe.gtfs.zone --http --port 4321
```

`~/etc/gtfs-zone-globe.env` holds `DATA_ORIGIN`. The ini's `environment=`
wins over the file, so a change to those (`PORT` must match the web backend)
goes in `deploy/gtfs-zone-globe.ini` and a release. Then run the
workflow by hand once a `web-v*` tag exists; it installs the service. Check
with `supervisorctl status gtfs-zone-globe` and
`curl -sI https://globe.gtfs.zone/_health` (503 until `root.json` is in the
bucket).

The record `globe.gtfs.zone` points at the Uberspace host (DNS-only while
gtfs.zone is on Cloudflare).
