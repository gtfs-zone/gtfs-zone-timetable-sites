import { describe, expect, it } from 'vitest';

import { type Box, overlaps } from '../src/islands/view-box';

const BOSTON: Box = [-71.2, 42.2, -70.9, 42.5];
const FIJI: Box = [177.4, -17.6, -178.9, -16.5];

describe('overlaps', () => {
  it('holds a box inside or across the view and drops one outside it', () => {
    expect(overlaps(BOSTON, [-72, 41, -70, 43])).toBe(true);
    expect(overlaps(BOSTON, [-71, 42.4, -69, 44])).toBe(true);
    expect(overlaps(BOSTON, [-70, 41, -69, 43])).toBe(false);
    expect(overlaps(BOSTON, [-72, 43, -70, 44])).toBe(false);
  });

  it('holds every box when the view is the whole world', () => {
    expect(overlaps(BOSTON, [-180, -90, 180, 90])).toBe(true);
    expect(overlaps(FIJI, [-180, -90, 180, 90])).toBe(true);
    expect(overlaps(BOSTON, [-200, -60, 160, 90])).toBe(true);
  });

  it('reads a box that wraps across the antimeridian', () => {
    expect(overlaps(FIJI, [178, -18, 179, -16])).toBe(true);
    expect(overlaps(FIJI, [-179.5, -18, -179, -16])).toBe(true);
    expect(overlaps(FIJI, [170, -18, 177, -16])).toBe(false);
    expect(overlaps(FIJI, [-178, -18, -170, -16])).toBe(false);
    expect(overlaps(FIJI, [0, -20, 10, -10])).toBe(false);
  });

  it('reads an unwrapped view past the antimeridian', () => {
    expect(overlaps(FIJI, [170, -20, 185, -10])).toBe(true);
    expect(overlaps(FIJI, [-190, -20, -175, -10])).toBe(true);
    expect(overlaps([-179.5, -18, -179, -16], [175, -20, 185, -10])).toBe(true);
    expect(overlaps([170, -18, 175, -16], [-190, -20, -175, -10])).toBe(true);
    expect(overlaps(BOSTON, [170, -20, 185, -10])).toBe(false);
    expect(overlaps(BOSTON, [-432, 41, -430, 43])).toBe(true);
  });
});
