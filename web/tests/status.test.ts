import { describe, expect, it } from 'vitest';

import { siteStatus } from '../src/scripts/status';

const TODAY = new Date(2026, 11, 13);

describe('siteStatus', () => {
  it('is expired after the last service date', () => {
    expect(siteStatus('2026-12-12', undefined, TODAY)).toBe('expired');
    expect(siteStatus('2026-12-12', 'http_error', TODAY)).toBe('expired');
  });

  it('is stale when the last update failed', () => {
    expect(siteStatus('2027-12-12', 'http_error', TODAY)).toBe('stale');
  });

  it('is expiring within EXPIRING_DAYS of its end, else ok', () => {
    expect(siteStatus('2026-12-13', 'ok', TODAY)).toBe('expiring');
    expect(siteStatus('2026-12-26', undefined, TODAY)).toBe('expiring');
    expect(siteStatus('2026-12-27', undefined, TODAY)).toBe('ok');
  });
});
