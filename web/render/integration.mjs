// The render step's adapter: a server build whose entry (src/render/entry.ts)
// renders pages in the calling process, for render/run.ts. It serves nothing.
import { fileURLToPath } from 'node:url';

export default function renderAdapter() {
  return {
    name: 'gtfs-zone-render',
    hooks: {
      'astro:config:done': ({ setAdapter }) => {
        setAdapter({
          name: 'gtfs-zone-render',
          entrypointResolution: 'auto',
          serverEntrypoint: fileURLToPath(new URL('../src/render/entry.ts', import.meta.url)),
          adapterFeatures: { buildOutput: 'server' },
          supportedAstroFeatures: {
            serverOutput: 'stable',
            staticOutput: 'stable',
            hybridOutput: 'stable',
            sharpImageService: 'stable',
          },
        });
      },
    },
  };
}
