// The root and country pages' script, bundled into templates/root.js by
// `pnpm run build:js`.

import { initFieldTooltipPortal } from 'gtfs-zone-web-common/util/tooltip-position';
import { initChoropleths } from './choropleth';
import { initGlobes } from './globe';
import { initSearch } from './search';

initFieldTooltipPortal();
initChoropleths();
initGlobes();
initSearch();
