#!/bin/sh
# Builds web/ into site/ for the deploy workflow.
#
#   build-web.sh preview <base>   static pages of PREVIEW_SITES under <base>
#                                 (/sites-pr-12/), their data pulled from
#                                 DATA_ORIGIN and copied under _data/
#   build-web.sh production       the page server: site/server/entry.mjs and
#                                 site/client/, run by deploy/gtfs-zone-globe.ini
set -eu

SITE=site
WEB=gtfs-zone-timetable-sites-web
# Example feeds: a mix of modes, sizes, countries and languages.
PREVIEW_SITES=${PREVIEW_SITES:-mbta amtrak-gtfs big-blue-bus-santa-monica columbia-county-public-transportation halifax-transit bc-ferries}

rm -rf "$SITE" web/dist
pnpm install --frozen-lockfile

case "${1:-}" in
  preview)
    base=${2:?usage: build-web.sh preview <base>}
    schema=$(sed -n 's/^export const DATA_SCHEMA = \([0-9]*\);$/\1/p' schema/site-data.ts)
    data=$(mktemp -d)
    # A slug the bucket lacks is left out, not fatal: the preview shows the rest.
    if DATA_DIR="$data" pnpm --filter "$WEB" run pull-data; then
      for slug in $PREVIEW_SITES; do
        DATA_DIR="$data" pnpm --filter "$WEB" run pull-data "$slug" ||
          echo "::warning::no site data for $slug"
      done
    else
      echo "::warning::no root.json under DATA_ORIGIN: the preview has no site data"
    fi
    BASE_PATH="$base" PAGES_OUTPUT=static DATA_DIR="$data" pnpm --filter "$WEB" run build
    mv web/dist "$SITE"
    mkdir -p "$SITE/_data/v$schema"
    cp -R "$data/." "$SITE/_data/v$schema/"
    rm -rf "$data"
    cat > "$SITE/.htaccess" <<HTACCESS
ErrorDocument 404 ${base}404.html
Header set Cache-Control "no-cache"
<If "%{REQUEST_URI} =~ m#/_app/#">
  Header set Cache-Control "public, max-age=31536000, immutable"
</If>
HTACCESS
    ;;

  production)
    pnpm --filter "$WEB" run build
    mv web/dist "$SITE"
    ;;

  *)
    echo "usage: build-web.sh preview <base> | production" >&2
    exit 1
    ;;
esac
