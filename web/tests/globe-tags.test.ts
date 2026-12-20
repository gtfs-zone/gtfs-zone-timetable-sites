import { describe, expect, it } from 'vitest';

import type { GlobeTagsDoc } from '../../schema/site-data';
import { feedsMatch, feedsOn, propsFilter, readTags, shown, tagFilter, type Want } from '../src/islands/globe-tags';

const TODAY = 20261220;

// a: a shape line, current; b: a shape line, expired; c: a stop line, current
const DOC: GlobeTagsDoc = {
  schema: 1,
  kind: 'globe-tags',
  feeds: ['a', 'b', 'c'],
  parts: [
    [0, 1, 20270101],
    [1, 1, 20250101],
    [2, 0, null],
    [1, 1, 20270101],
  ],
  // 0: a alone; 1: a with b's expired line; 2: b's expired line with c's
  // stop line; 3: b current with a
  tags: [[0], [0, 1], [1, 2], [0, 3]],
};

const tags = readTags(DOC);
const want = (w: Partial<Want>): Want => ({ feeds: null, noShapes: false, expired: false, today: TODAY, ...w });

describe('readTags', () => {
  it('lists each feed tags once', () => {
    expect(tags.feedTags).toEqual([[0, 1, 3], [1, 2, 3], [2]]);
  });

  it('refuses another schema', () => {
    expect(() => readTags({ ...DOC, kind: 'globe' as 'globe-tags' })).toThrow();
  });
});

describe('shown', () => {
  it('shows a line when any part on it passes every filter', () => {
    expect([...shown(tags, want({})).tag]).toEqual([1, 1, 0, 1]);
    expect([...shown(tags, want({ expired: true })).tag]).toEqual([1, 1, 1, 1]);
    expect([...shown(tags, want({ noShapes: true })).tag]).toEqual([1, 1, 1, 1]);
  });

  it('holds a part to the search, so an expired match does not show a current line of another feed', () => {
    expect([...shown(tags, want({ feeds: new Set(['b']) })).tag]).toEqual([0, 0, 0, 1]);
    expect([...shown(tags, want({ feeds: new Set(['b']), expired: true })).tag]).toEqual([0, 1, 1, 1]);
  });
});

describe('tagFilter', () => {
  it('is null when every line shows and lists the shorter side', () => {
    expect(tagFilter(shown(tags, want({ expired: true, noShapes: true })))).toBeNull();
    expect(tagFilter(shown(tags, want({})))).toEqual(['match', ['get', 'k'], [2], false, true]);
    expect(tagFilter(shown(tags, want({ feeds: new Set(['b']) })))).toEqual(['match', ['get', 'k'], [3], true, false]);
    expect(tagFilter(shown(tags, want({ feeds: new Set(['zz']) })))).toEqual(['==', 1, 0]);
  });
});

describe('feedsOn and feedsMatch', () => {
  it('names the feeds whose parts show on a line', () => {
    const s = shown(tags, want({ expired: true }));
    expect(feedsOn(tags, s, 1)).toEqual(['a', 'b']);
    expect(feedsOn(tags, shown(tags, want({})), 1)).toEqual(['a']);
    expect(feedsOn(tags, s, 99)).toEqual([]);
  });

  it('matches the lines with a showing part of a feed', () => {
    expect(feedsMatch(tags, shown(tags, want({})), ['b'])).toEqual(['match', ['get', 'k'], [3], true, false]);
    expect(feedsMatch(tags, shown(tags, want({ expired: true })), ['b', 'c'])).toEqual([
      'match',
      ['get', 'k'],
      [1, 2, 3],
      true,
      false,
    ]);
    expect(feedsMatch(tags, shown(tags, want({})), ['zz'])).toEqual(['==', 1, 0]);
  });
});

describe('propsFilter', () => {
  it('filters by the latest dates on each line before the table loads', () => {
    expect(propsFilter(false, false, TODAY)).toEqual(['>=', ['coalesce', ['get', 'zs'], 0], TODAY]);
    expect(propsFilter(false, true, TODAY)).toEqual(['has', 'zs']);
    expect(propsFilter(true, false, TODAY)).toEqual(['>=', ['get', 'z'], TODAY]);
    expect(propsFilter(true, true, TODAY)).toBeNull();
  });
});
