// The root page's islands: the globe (routes.pmtiles) and the catalog search
// (search.json), linked through feed-filters.ts.

import { initFieldTooltipPortal } from 'gtfs-zone-web-common/util/tooltip-position';
import { initGlobes } from './globe';
import { initSearch } from './search';

initFieldTooltipPortal();
initGlobes();
initSearch();
