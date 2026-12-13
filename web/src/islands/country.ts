// A country page's islands: the regions' choropleth and the filter of its
// listed sites.

import { initFieldTooltipPortal } from 'gtfs-zone-web-common/util/tooltip-position';
import { initChoropleths } from './choropleth';
import { initListFilter } from './list-filter';

initFieldTooltipPortal();
initChoropleths();
initListFilter();
