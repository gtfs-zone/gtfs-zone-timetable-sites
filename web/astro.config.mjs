// A page server (@astrojs/node, standalone) rendering every page on request
// from site data; PAGES_OUTPUT=static builds every page into dist/ instead.
// Assets by content hash under _app/.
import { createHash } from 'node:crypto';
import { readdirSync, readFileSync } from 'node:fs';
import { rename, rmdir } from 'node:fs/promises';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

import node from '@astrojs/node';
import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'astro/config';

const STATIC = process.env.PAGES_OUTPUT === 'static';

// The bucket's error document is /error.html, not a directory page.
const errorPage = {
  name: 'error-page',
  hooks: {
    'astro:build:done': async ({ dir }) => {
      await rename(new URL('error/index.html', dir), new URL('error.html', dir));
      await rmdir(new URL('error/', dir));
    },
  },
};

// web-common's routeSequence warns for each route whose trip patterns disagree
// about stop order, once per page set: thousands of lines on a large feed. The
// build counts them instead; ROUTE_SEQUENCE_WARNINGS=1 prints each.
const routeSequenceWarnings = {
  name: 'route-sequence-warnings',
  hooks: {
    'astro:build:setup': () => {
      if (process.env.ROUTE_SEQUENCE_WARNINGS) return;
      const warn = console.warn;
      console.warn = (...args) => {
        if (typeof args[0] === 'string' && args[0].startsWith('[RouteSequence]')) {
          routeSequenceWarnings.count++;
          return;
        }
        warn(...args);
      };
    },
    'astro:build:done': ({ logger }) => {
      if (routeSequenceWarnings.count) {
        logger.info(`${routeSequenceWarnings.count} route sequence warnings left out (ROUTE_SEQUENCE_WARNINGS=1 prints them)`);
      }
    },
  },
  count: 0,
};

// A hash of everything a rendered page depends on besides site data: the
// sources, the schema, the dependencies and this config. Pages the page server
// kept on disk are only reused by a build with the same hash, since their HTML
// names the build's hashed assets.
function renderVersion() {
  const root = fileURLToPath(new URL('..', import.meta.url));
  const hash = createHash('sha256');
  const add = (path) => {
    hash.update(relative(root, path)).update('\0').update(readFileSync(path)).update('\0');
  };
  const walk = (dir) => {
    for (const entry of readdirSync(dir, { withFileTypes: true }).sort((a, b) => (a.name < b.name ? -1 : 1))) {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) walk(path);
      else add(path);
    }
  };
  for (const dir of ['web/src', 'web/public', 'schema']) {
    try {
      walk(join(root, dir));
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }
  for (const file of ['web/package.json', 'web/astro.config.mjs', 'pnpm-lock.yaml']) add(join(root, file));
  return hash.digest('hex').slice(0, 16);
}

// web-common's catalog module sets up its store when loaded; a bundle that
// uses none of its strings (the timetable island, through route-sequence)
// leaves it out.
const WEB_COMMON_MESSAGES = /gtfs-zone-web-common\/src\/i18n\/messages\.ts$/;

export default defineConfig({
  site: 'https://globe.gtfs.zone',
  output: STATIC ? 'static' : 'server',
  ...(STATIC ? {} : { adapter: node({ mode: 'standalone' }) }),
  trailingSlash: 'always',
  build: { format: 'directory', assets: '_app' },
  integrations: [...(STATIC ? [errorPage] : []), routeSequenceWarnings],
  vite: {
    define: { __RENDER_VERSION__: JSON.stringify(renderVersion()) },
    plugins: [tailwindcss()],
    build: {
      rollupOptions: { treeshake: { moduleSideEffects: (id) => !WEB_COMMON_MESSAGES.test(id) } },
    },
    resolve: {
      alias: {
        'gtfs-zone-web-common': fileURLToPath(
          new URL('./node_modules/gtfs-zone-web-common/src', import.meta.url),
        ),
      },
    },
  },
});
