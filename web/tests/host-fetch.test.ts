import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';

import { describe, expect, it } from 'vitest';

import { hostFetch } from '../src/render/host-fetch';

describe('hostFetch', () => {
  it('sends its Host header and passes status, headers and body on', async () => {
    const server = createServer((req, res) => {
      if (req.headers['if-none-match'] === '"e"') {
        res.writeHead(304).end();
        return;
      }
      res.writeHead(200, { ETag: '"e"', 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ host: req.headers.host }));
    });
    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
    const { port } = server.address() as AddressInfo;
    const fetchFn = hostFetch('globe.gtfs.zone');
    try {
      const response = await fetchFn(`http://127.0.0.1:${port}/_data/v1/root.json`);
      expect(response.status).toBe(200);
      expect(response.headers.get('etag')).toBe('"e"');
      expect(await response.json()).toEqual({ host: 'globe.gtfs.zone' });
      const again = await fetchFn(`http://127.0.0.1:${port}/x`, { headers: { 'If-None-Match': '"e"' } });
      expect(again.status).toBe(304);
      await expect(fetchFn('https://example.invalid/')).rejects.toThrow(/http:/);
    } finally {
      server.close();
    }
  });
});
