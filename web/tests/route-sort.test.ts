import { routeSortKey } from 'gtfs-zone-web-common/gtfs/route-sort';
import { describe, expect, it, vi } from 'vitest';

import keys from '../../schema/route-sort-keys.json';

// The data build ports routeSortKey (route_sort.py); tests/test_route_sort.py
// holds the port to the same rows.
describe('routeSortKey', () => {
  it('gives the keys the globe tiles are built with', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => undefined);
    expect(keys.map(([type, lines]) => [type, lines, routeSortKey(type, lines)])).toEqual(keys);
  });
});
