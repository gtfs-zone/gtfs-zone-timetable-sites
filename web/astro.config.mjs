// A page server (@astrojs/node, standalone) rendering every page on request
// from site data; PAGES_OUTPUT=static builds every page into dist/ instead.
// Assets by content hash under _app/. BASE_PATH (a preview's /sites-pr-<n>/)
// serves the pages under a subpath.
import { rename, rmdir } from 'node:fs/promises';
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

// web-common's catalog module sets up its store when loaded; a bundle that
// uses none of its strings (the timetable island, through route-sequence)
// leaves it out.
const WEB_COMMON_MESSAGES = /gtfs-zone-web-common\/src\/i18n\/messages\.ts$/;

export default defineConfig({
  site: 'https://sites.gtfs.zone',
  base: process.env.BASE_PATH || '/',
  output: STATIC ? 'static' : 'server',
  ...(STATIC ? {} : { adapter: node({ mode: 'standalone' }) }),
  trailingSlash: 'always',
  build: { format: 'directory', assets: '_app' },
  integrations: [...(STATIC ? [errorPage] : []), routeSequenceWarnings],
  vite: {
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
