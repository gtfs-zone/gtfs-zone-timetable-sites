import { fileURLToPath } from 'node:url';

import { defineConfig } from 'vitest/config';

export default defineConfig({
  resolve: {
    alias: {
      'gtfs-zone-web-common': fileURLToPath(
        new URL('./node_modules/gtfs-zone-web-common/src', import.meta.url),
      ),
    },
  },
  test: { include: ['tests/**/*.test.ts'] },
});
