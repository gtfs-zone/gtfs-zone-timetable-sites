---
status: accepted
date: 2026-12-19
---

# Pages pre-rendered by a UI step in Dagster, served from a website bucket

## Context and Problem Statement

Since 2026-12-16 globe.gtfs.zone has been an Astro page server
(`@astrojs/node`, `web/`) rendering every page on request from the site
data, with an on-disk page cache, a prewarm loop over pages.json, and
`/_data/` and the globe's tiles proxied through the same Node process. On the
home k3s it was OOM-killed 374 times in 46 hours at its 1Gi limit: after every
start the prewarm reached Chennai's feed page, which reads all 4,705 of its
route files, and the pod died before 2,573 of 11,661 pages were cached.
"No available server" was Traefik with no ready pod. A dynamic server made
one heavy page take the whole site down, and made every tile range request a
trip through Node to R2. sites.gtfs.zone, a static bucket, never had that
failure mode. How do the pages keep their SEO text without a server that
renders on request?

## Decision Drivers

- No request-time rendering: a page that is expensive to render must not
  take the site down, and must not even fail a run
- Search engines get the same HTML as visitors, with the text item 17 put
  in it
- A page renders again only when its inputs change: the data it read, or
  the frontend build
- Data processing and UI apart: a data step never writes HTML, a UI step
  never reads GTFS
- No Cloudflare in the serving path, and an easy move to OpenRail's hosting
  later

## Considered Options

- Keep the page server, with more memory and a fix for the heavy pages
- A static build of every page in CI (`PAGES_OUTPUT=static`), released with
  the frontend
- A UI step in Dagster rendering pages from published data into a website
  bucket

## Decision Outcome

Chosen option: a UI step in Dagster, because it is the only one where both a
data change and a frontend release render exactly the affected pages,
without a server.

- **Every step is data or UI.** Data steps (the Python code location in
  `pipeline/`) write data only: site data JSON, `_lines/`, tiles, the content
  report, pages.json. UI steps live in their own Dagster code location built
  from `web/` (`web/pipeline/`, an image with Python, Dagster, Node and the
  frontend build), depend on the data assets by key, and read the data only
  through its published origin.
- **`site_pages`** renders the pages with Astro in process (a server build
  with its own adapter, `web/render/integration.mjs`, no HTTP server), on
  processes each capped in heap (`--max-old-space-size`) and time. A page
  over either cap is skipped and reported in the asset's metadata; its stored
  copy stays and it is tried again next run.
- **Inputs by hash.** Each render records what it read: a site's files folded
  into its index.json data hash, the one country of root.json or the one
  alias of redirects.json a page uses, whole files otherwise, and for a stub
  whether its feed is down too long on the day. A manifest in the bucket
  (`_pages/manifest.json`) keeps them per page. A page renders again when
  one of them, or the build key (the frontend build's hash and the public
  data base), differs; a rerun on the same inputs writes nothing.
- **Releases.** The asset's code version is the frontend build's hash, so a
  `web-v*` release (the same image name and tag flow as the page server's)
  renders every page as a batch. Hashed assets under `_app/` go up before
  the pages that name them and stay a week after their build is replaced.
- **Automation.** Eager on the data code location's `site_index` and
  `routes_tiles`, and on a code version change, as feed-catalog's assets.
- **Hosting, step C (now).** Garage's website endpoint on the home cluster
  serves everything the browser reads, pages, `_app/`, `_data/` and tiles,
  from one bucket at globe.gtfs.zone: one origin, no proxy of our own, no
  Cloudflare. Pages ask for data at `/_data/v<N>/` on their own origin.
- **Hosting, step A (later).** Pages on OpenRail's Uberspace, data and tiles
  on the Hetzner bucket. The data origin the step reads (`DATA_ORIGIN`), the
  base pages give the browser for data (`DATA_PUBLIC_BASE`), the bucket and
  its key prefix are config, so C to A is a sync and a config change.

### Consequences

- Good, because no page is rendered on request: a page that is too heavy is
  missing (and reported), never the cause of an outage.
- Good, because tiles and data are served by Garage directly, with Range
  requests, instead of through Node.
- Good, because a frontend fix is a release that rerenders pages without
  touching GTFS, and a data change rerenders only the pages that read it.
- Bad, because the UI step's image carries Node beside Python, and a full
  render of every page has to run in the cluster after each release.
- Bad, because page server conveniences go: 301s for old slugs become
  meta-refresh pages, sitemaps are files written per run, and a page
  dropped from pages.json is deleted rather than answered as not found.
- Bad, because the step's view of the data is per run: a page shows the data
  as of its last render, not as of the request.

## More Information

- Supersedes the page server of the 2026-12-16 decision "The frontend is a
  visualizer of the site data" (plan item 20; its data contract and
  untangling rules stand) and `docs/deploy.md`'s page server deployment.
- Amends gtfs-zone-org-root ADR 0013: pages are rendered by one unpartitioned
  asset in their own code location, not per shard, and the page server it
  never had is gone.
- The page server code in `web/src/server/` (proxy, prewarm, disk cache) and
  `@astrojs/node` are removed once globe.gtfs.zone is served from Garage;
  nothing in the UI step depends on them.
- Plan: gtfs-zone-feed-catalog `CURRENT_PLAN.md` item 25.
