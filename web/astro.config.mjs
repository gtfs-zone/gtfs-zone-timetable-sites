// Static output: one directory per page, assets by content hash under _app/.
import { rename, rmdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'astro/config';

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

export default defineConfig({
  site: 'https://sites.gtfs.zone',
  output: 'static',
  trailingSlash: 'always',
  build: { format: 'directory', assets: '_app' },
  integrations: [errorPage],
  vite: {
    plugins: [tailwindcss()],
    resolve: {
      alias: {
        'gtfs-zone-web-common': fileURLToPath(
          new URL('./node_modules/gtfs-zone-web-common/src', import.meta.url),
        ),
      },
    },
  },
});
