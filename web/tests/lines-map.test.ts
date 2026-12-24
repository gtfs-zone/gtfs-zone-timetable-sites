import { beforeEach, describe, expect, it, vi } from 'vitest';

import { channel } from '../src/islands/channel';
import { ORDER } from '../src/islands/globe-tags';
import type { Items } from '../src/islands/lines-map';

type Listener = (e?: unknown) => void;

// A map that records what the lines map asks of it
function fakeMap() {
  const listeners: Record<string, Listener[]> = {};
  const layers = new Map<string, { paint: Record<string, unknown>; layout?: Record<string, unknown>; filter?: unknown }>();
  return {
    layers,
    under: [] as unknown[],
    on: (type: string, f: Listener) => (listeners[type] ??= []).push(f),
    fire: (type: string, e?: unknown) => listeners[type]?.forEach((f) => f(e)),
    getCanvas: () => ({ style: {} }),
    getLayer: (id: string) => layers.get(id),
    addLayer: (l: { id: string; paint: Record<string, unknown> }) => layers.set(l.id, l),
    setFilter: vi.fn(),
    setLayoutProperty: vi.fn(),
    setFeatureState: vi.fn(),
    queryRenderedFeatures: vi.fn((...args: unknown[]) => (args.length === 1 ? VIEW : map.under)),
  };
}
let map: ReturnType<typeof fakeMap>;

// Lines in view: 0 of item a, 1 of a and b
const VIEW = [
  { id: 0, properties: { items: ['a'] } },
  { id: 1, properties: { items: ['a', 'b'] } },
];

async function start(listed: string[] = [], sortKey?: unknown) {
  const { linesMap } = await import('../src/islands/lines-map');
  const view = channel<Items>(null);
  const lines = linesMap(map, {
    id: 'l',
    source: 's',
    color: 'red',
    sortKey,
    itemsOf: (p) => p.items as string[],
    names: (ids) => ids,
    open: () => true,
    listed: () => new Set(['a', 'b', ...listed]),
    complete: () => true,
    cap: null,
    text: { more: 'more', clickOpen: 'open', clickList: 'list' },
    spot: channel<Items>(null),
    view,
  });
  lines.draw();
  return { lines, view };
}
const hover = (id: string | null) => {
  map.under = id ? [{ properties: { items: [id] } }] : [];
  map.fire('mousemove', { point: { x: 1, y: 1 } });
};
const states = () => map.setFeatureState.mock.calls.map(([f, s]) => [f.id, s.hover]);

beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
  vi.stubGlobal('document', {
    documentElement: { lang: 'en', dataset: {} },
    addEventListener: () => undefined,
    querySelectorAll: () => [],
  });
  vi.stubGlobal('requestAnimationFrame', (f: () => void) => f());
  vi.stubGlobal('cancelAnimationFrame', () => undefined);
  map = fakeMap();
});

describe('linesMap', () => {
  it('widens hovered lines by feature state, with no filter or layout change', async () => {
    await start();
    hover('a');
    expect(states()).toEqual([[0, true], [1, true]]);
    map.setFeatureState.mockClear();
    hover('b');
    expect(states()).toEqual([[0, false]]);
    hover(null);
    expect(states()).toEqual([[0, false], [1, false]]);
    expect(map.setFilter).not.toHaveBeenCalled();
    expect(map.setLayoutProperty).not.toHaveBeenCalled();
  });

  it('sorts every layer by the sort key, so the hovered line is the one seen on top', async () => {
    await start([], ORDER);
    for (const id of ['l-casing', 'l', 'l-hover', 'l-hit']) {
      expect(map.layers.get(id)?.layout?.['line-sort-key'], id).toEqual(ORDER);
    }
  });

  it('sets the states again on a new style', async () => {
    const { lines } = await start();
    hover('b');
    map.setFeatureState.mockClear();
    lines.draw();
    expect(states()).toEqual([[1, true]]);
  });

  it('reads the lines in view after a move or tile load, not after a hover', async () => {
    const { view } = await start();
    const whole = () => map.queryRenderedFeatures.mock.calls.filter((c) => c.length === 1).length;
    map.fire('idle');
    expect(whole()).toBe(1);
    expect(view.get()).toBeNull();
    hover('a');
    map.fire('idle');
    expect(whole()).toBe(1);
    map.fire('move');
    map.fire('idle');
    map.fire('sourcedata', { sourceId: 's' });
    map.fire('idle');
    map.fire('sourcedata', { sourceId: 'openmaptiles' });
    map.fire('idle');
    expect(whole()).toBe(3);
  });

  it('widens the hovered lines a move brings into view', async () => {
    await start();
    hover('b');
    map.setFeatureState.mockClear();
    VIEW.push({ id: 2, properties: { items: ['b'] } });
    map.fire('move');
    map.fire('idle');
    VIEW.pop();
    expect(states()).toEqual([[2, true]]);
  });

  it('keeps the items in view while one listed has no line there', async () => {
    const { view } = await start(['c']);
    map.fire('idle');
    expect(view.get()).toEqual(['a', 'b']);
  });
});
