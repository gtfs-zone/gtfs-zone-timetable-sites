import { describe, expect, it } from 'vitest';

import { routeState } from '../src/scripts/route-status';

const TODAY = new Date(2026, 11, 13);

describe('routeState', () => {
  it('has ended after its last date and starts after today', () => {
    expect(routeState('2026-01-01', '2026-12-12', TODAY)).toBe('ended');
    expect(routeState('2026-12-14', '2027-06-01', TODAY)).toBe('starts');
  });

  it('is expiring within EXPIRING_DAYS of its end', () => {
    expect(routeState('2026-01-01', '2026-12-26', TODAY)).toBe('expiring');
    expect(routeState('2026-01-01', '2026-12-27', TODAY)).toBe('');
  });
});
