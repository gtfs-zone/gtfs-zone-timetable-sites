// The filter of a country page's listed sites: fuzzy match over each row's
// text and its region's name.

import UFuzzy from '@leeoniya/ufuzzy';
import { t } from './text';

const uf = new UFuzzy({ intraIns: 1 });
// Above this many matches uFuzzy skips ranking, as in gtfs-zone-web-common
const RANK_THRESHOLD = 1000;

function initFilter(input: HTMLInputElement): void {
  const sections = [...document.querySelectorAll<HTMLElement>('.site-section')];
  const items = sections.flatMap((s) => [...s.querySelectorAll('li')]);
  const haystack = items.map(
    (li) =>
      `${(li.textContent ?? '').replace(/\s+/g, ' ')} ${li.closest<HTMLElement>('.site-section')?.dataset.name ?? ''}`
  );
  const status = document.getElementById(input.dataset.status!)!;
  const update = () => {
    const query = input.value.trim();
    let shown: Set<number> | null = null;
    if (query) {
      const [idxs, info, order] = uf.search(haystack, query, 1, RANK_THRESHOLD);
      shown = new Set(info && order ? order.map((o) => info.idx[o]) : (idxs ?? []));
    }
    items.forEach((li, i) => (li.hidden = shown != null && !shown.has(i)));
    for (const section of sections) {
      section.hidden = ![...section.querySelectorAll('li')].some((li) => !li.hidden);
    }
    status.textContent = shown
      ? shown.size
        ? t('root.agencies', { count: shown.size })
        : t('root.none_found')
      : '';
  };
  input.addEventListener('input', update);
  update();
}

export function initListFilter(): void {
  const input = document.querySelector<HTMLInputElement>('#site-search');
  if (input) initFilter(input);
}
