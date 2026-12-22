import { describe, expect, it } from 'vitest';

import { setDataReader } from '../src/server/config';
import { aliasOrNotFound, aliasTarget } from '../src/views/redirect';

const REDIRECTS = { schema: 1, kind: 'redirects', aliases: { brussels: { to: 'stib', paths: ['', 'nl/', 'fares/'] } } };

describe('old slugs on request', () => {
  setDataReader({
    read: async (path) => (path === 'redirects.json' ? { value: REDIRECTS, etag: '"r"', hash: 'h' } : undefined),
  });

  it('finds the page under the current slug for a listed path only', async () => {
    expect(await aliasTarget('/brussels/')).toBe('https://globe.gtfs.zone/stib/');
    expect(await aliasTarget('/brussels/fares/')).toBe('https://globe.gtfs.zone/stib/fares/');
    expect(await aliasTarget('/brussels/de/')).toBeUndefined();
    expect(await aliasTarget('/stib/')).toBeUndefined();
  });

  it('answers a redirect page or a bodiless 404', async () => {
    const page = await aliasOrNotFound('/brussels/nl/');
    expect(page.status).toBe(200);
    expect(await page.text()).toContain('<meta http-equiv="refresh" content="0; url=https://globe.gtfs.zone/stib/nl/">');
    expect((await aliasOrNotFound('/nope/')).status).toBe(404);
  });
});
