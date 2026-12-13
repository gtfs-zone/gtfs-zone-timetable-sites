// Static output: one directory per page, assets by content hash under _app/.
import { fileURLToPath } from 'node:url';

import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'astro/config';

export default defineConfig({
  site: 'https://sites.gtfs.zone',
  output: 'static',
  trailingSlash: 'always',
  build: { format: 'directory', assets: '_app' },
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
