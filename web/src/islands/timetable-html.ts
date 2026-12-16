// The timetable island's markup as HTML text: the window's alert, fare
// charts, booking rules, the route map's holder and a section per day with
// its tables and legends, as route.html laid them out. Free of the DOM.
import type { PlainText } from '../i18n';
import { escapeHtml as esc } from '../i18n/format';
import type { FareChart } from '../fares/chart';
import type { BookingView } from '../views/booking';
import type { CellView, DayView, RowView, TableView, TimeText } from '../views/timetable';

/** What the markup needs of the route beyond its days. */
export interface RouteHtml {
  /** The route's key: anchors are `r-<key>-<day>`. */
  key: string;
  title: string;
  badge: string;
  /** RRGGBB background, text and stop number colors. */
  colors: [string, string, string];
  /** 'expired' or 'upcoming' with its date as text, or none. */
  state: { kind: 'expired' | 'upcoming'; date: string } | null;
  charts: FareChart[];
  /** Fare chart heading: by zone or by stop. */
  chartsBy: string;
  faresPage: boolean;
  bookings: BookingView[];
  map: boolean;
  days: DayView[];
  /** Some table has a trip whose next stop live times can mark. */
  live: boolean;
}

const icon = (name: string, label: string) => `<svg class="icon" role="img" aria-label="${esc(label)}"><use href="#i-${name}"/></svg>`;

const clockTime = (time: TimeText) => `${esc(time.text)}${time.days ? `<sup>${time.days > 0 ? '+' : ''}${time.days}</sup>` : ''}`;

function cellHtml(cell: CellView): string {
  const classes = [cell.arrival ? 'dw' : '', cell.time?.pm ? 'pm' : ''].filter(Boolean);
  let html = `<td${classes.length ? ` class="${classes.join(' ')}"` : ''}>`;
  if (cell.arrival) html += `<span${cell.arrival.pm ? ' class="pm"' : ''}>${clockTime(cell.arrival)}</span>`;
  if (cell.time) html += clockTime(cell.time);
  else if (cell.window) html += cell.window.map((time) => `<span${time.pm ? ' class="pm"' : ''}>${clockTime(time)}</span>`).join('-');
  else if (cell.untimed) html += '|';
  if (cell.mark) html += `<sup>${esc(cell.mark)}</sup>`;
  if (cell.booking) html += `<sup>${esc(cell.booking)}</sup>`;
  return `${html}</td>`;
}

function stopHtml(text: PlainText, row: RowView, gutter: number): string {
  const { t } = text;
  let html = `<span class="rail${row.rail ? ` ${row.rail}` : ''}" aria-hidden="true">`;
  if (row.paths.length) {
    html += `<svg viewBox="0 0 ${gutter} 100" preserveAspectRatio="none">${row.paths.map((d) => `<path class="case" d="${d}"/><path d="${d}"/>`).join('')}</svg>`;
  }
  html += `<span class="dot${row.solid ? ' solid' : ''}" style="left:${row.dotX}px">${row.num || ''}</span></span>`;
  const name = esc(row.name);
  html += row.google
    ? `<a class="link link-hover" href="${esc(row.google)}" target="_blank" rel="noopener">${name}</a>`
    : row.unnamed
      ? `<i>${name}</i>`
      : name;
  if (row.code) html += ` <small class="code">${esc(row.code)}</small>`;
  if (row.platform) html += ` <small class="code">${esc(t('route.platform', { platform: row.platform }))}</small>`;
  if (row.fareZone) html += ` <small class="code fare-zone">${esc(row.fareZone)}</small>`;
  if (row.wheelchair) html += ` ${icon('wheelchair', t('amenity.wheelchair'))}`;
  if (row.zone) html += ` <small>${esc(t('route.zone_time', { zone: row.zone }))}</small>`;
  if (row.reading) html += ` <small class="reading text-base-content/70" lang="${esc(row.readingLang)}">${esc(row.reading)}</small>`;
  if (row.members.length) {
    html += `<details class="members text-sm font-normal"><summary class="cursor-pointer">${esc(t('route.group_stops', { count: row.members.length }))}</summary>${esc(row.members.join(', '))}</details>`;
  }
  return html;
}

function tableHtml(text: PlainText, route: RouteHtml, day: DayView, table: TableView): string {
  const { t } = text;
  const [line, lineText, dotText] = route.colors;
  const anchor = `r-${route.key}-${table.anchor}`;
  let html = `<div id="${esc(anchor)}" class="scroll-mt-4 space-y-2" data-table><h5 class="font-semibold">${esc(table.title)}</h5>`;
  html += `<div class="max-w-full overflow-x-auto rounded-box border border-base-300" tabindex="0" role="region" aria-label="${esc(`${table.title}, ${day.name}`)}">`;
  html += `<table class="timetable" style="--gutter:${table.gutter}px;--line:#${line};--line-text:#${lineText};--dot-text:#${dotText}">`;
  html += `<colgroup><col>${table.heads.map((head) => `<col${head.shaded ? ' class="alt"' : ''}>`).join('')}</colgroup>`;
  if (table.showNumbers || table.showHeadsigns || table.showNotes || table.showAmenities) {
    html += '<thead>';
    if (table.showNumbers) html += `<tr><td></td>${table.heads.map((head) => `<th scope="col">${esc(head.number)}</th>`).join('')}</tr>`;
    if (table.showHeadsigns) {
      html += `<tr class="to"><td></td>${table.headsigns
        .map((s) => `<th scope="col"${s.span > 1 ? ` colspan="${s.span}"` : ''}${s.shaded ? ' class="alt"' : ''}>${esc(s.text)}</th>`)
        .join('')}</tr>`;
    }
    if (table.showNotes) html += `<tr><td></td>${table.heads.map((head) => `<th scope="col">${esc(head.note)}</th>`).join('')}</tr>`;
    if (table.showAmenities) {
      html += `<tr class="amenities"><td></td>${table.heads
        .map(
          (head) =>
            `<th scope="col">${head.bikes ? icon('bike', t('amenity.bikes')) : ''}${head.wheelchair ? icon('wheelchair', t('amenity.wheelchair')) : ''}</th>`,
        )
        .join('')}</tr>`;
    }
    html += '</thead>';
  }
  html += '<tbody>';
  for (const row of table.rows) {
    html += `<tr${row.approx ? ' class="approx"' : ''}><th scope="row"${row.num ? ` data-num="${row.num}"` : ''}><span class="stop">${stopHtml(text, row, table.gutter)}</span></th>`;
    html += row.cells.map(cellHtml).join('');
    html += '</tr>';
  }
  html += '</tbody>';
  if (table.heads.some((head) => head.every)) {
    html += `<tfoot><tr><td></td>${table.heads.map((head) => `<td class="every">${esc(head.every)}</td>`).join('')}</tr></tfoot>`;
  }
  html += '</table></div>';
  const runs = table.tripIds.some(Boolean) && route.live;
  if (table.legend.length || runs) {
    html += `<ul class="text-sm text-base-content/70"${table.legend.length ? '' : ' hidden'}>`;
    for (const key of table.legend) {
      const item = key.icon
        ? esc(t('legend.icon', { icon: '\u0000', text: key.text })).replace('\u0000', icon(key.icon, key.text))
        : key.letter
          ? esc(t('legend.note', { letter: key.letter, note: key.text }))
          : esc(key.text);
      html += `<li>${item}</li>`;
    }
    if (runs) html += `<li class="next-key" hidden><span class="next-swatch" aria-hidden="true"></span>${esc(t('legend.next'))}</li>`;
    html += '</ul>';
  }
  return `${html}</div>`;
}

function dayHtml(text: PlainText, route: RouteHtml, day: DayView): string {
  const { t } = text;
  let html = `<section class="scroll-mt-4 rounded-box border border-base-300" id="${esc(`r-${route.key}-${day.anchor}`)}"><details class="day" open>`;
  html += `<summary class="cursor-pointer p-3"><h4 class="inline font-semibold">${esc(day.name)} <span class="text-sm font-normal text-base-content/70">${esc(t('route.trips', { count: day.trips }))}</span></h4></summary>`;
  html += '<div class="min-w-0 space-y-3 p-3 pt-0">';
  if (day.first) {
    html += `<p class="text-base-content/80">${esc(day.first === day.last ? t('route.trips_start', { time: day.first }) : t('route.first_last', { first: day.first, last: day.last }))}</p>`;
  }
  for (const note of day.notes) html += `<p class="text-base-content/80">${esc(note)}</p>`;
  if (day.valid) html += `<p class="text-sm text-base-content/70">${esc(day.valid)}</p>`;
  html += day.tables.map((table) => tableHtml(text, route, day, table)).join('');
  return `${html}</div></details></section>`;
}

function chartsHtml(text: PlainText, route: RouteHtml): string {
  const { t } = text;
  let html = `<details class="rounded-box border border-base-300 p-3"><summary class="cursor-pointer font-semibold">${esc(route.chartsBy)}</summary>`;
  for (const chart of route.charts) {
    if (chart.caption) html += `<h5 class="mt-2 font-semibold">${esc(chart.caption)}</h5>`;
    html += `<p class="text-sm opacity-70">${esc(chart.note)}</p><div class="fare-scroll"><table class="fare-chart">`;
    html += `<thead><tr><td></td>${chart.heads.map((head) => `<th scope="col"><span>${esc(head)}</span></th>`).join('')}</tr></thead><tbody>`;
    for (const [place, cells] of chart.rows) {
      html += `<tr><th scope="row">${esc(place)}</th>${cells.map((cell) => `<td>${esc(cell)}</td>`).join('')}</tr>`;
    }
    html += '</tbody></table></div>';
  }
  if (route.faresPage) html += `<p><a class="link" href="fares/">${esc(t('fares.all'))}</a></p>`;
  return `${html}</details>`;
}

function bookingHtml(text: PlainText, route: RouteHtml): string {
  const { t } = text;
  let html = `<div class="space-y-2 rounded-box border border-base-300 p-3"><h4 class="font-semibold">${esc(t('booking.heading'))}</h4>`;
  for (const rule of route.bookings) {
    html += '<div class="space-y-1">';
    rule.lines.forEach((line, i) => (html += `<p>${i === 0 ? `<sup>${esc(rule.mark)}</sup> ` : ''}${esc(line)}</p>`));
    if (rule.phone || rule.infoUrl || rule.bookingUrl) {
      html += '<p class="flex flex-wrap gap-x-4">';
      if (rule.phone) html += `<a class="link" href="tel:${esc(rule.phone.replace(/ /g, ''))}">${esc(t('booking.phone', { phone: rule.phone }))}</a>`;
      if (rule.bookingUrl) html += ` <a class="link" href="${esc(rule.bookingUrl)}" target="_blank" rel="noopener">${esc(t('booking.book'))}</a>`;
      if (rule.infoUrl) html += ` <a class="link" href="${esc(rule.infoUrl)}" target="_blank" rel="noopener">${esc(t('booking.info'))}</a>`;
      html += '</p>';
    }
    html += '</div>';
  }
  return `${html}</div>`;
}

/** The island's markup for one route. */
export function timetableHtml(text: PlainText, route: RouteHtml): string {
  const { t } = text;
  let html = '';
  if (route.state) {
    const kind = route.state.kind === 'expired' ? 'alert-error' : 'alert-info';
    html += `<div role="alert" class="alert ${kind} alert-soft">${esc(t(`route.${route.state.kind}`, { date: route.state.date }))}</div>`;
  }
  if (route.charts.length) html += chartsHtml(text, route);
  if (route.bookings.length) html += bookingHtml(text, route);
  if (route.map) {
    html += `<div class="route-maps" data-badge="${esc(route.badge)}" data-title="${esc(route.title)}"><div class="route-main">`;
    html += `<div class="route-map" role="region" aria-label="${esc(t('map.title', { title: route.title }))}"></div>`;
    html += '<p class="map-cap" hidden></p><p class="map-live" hidden></p></div><div class="route-insets"></div></div>';
  }
  html += route.days.map((day) => dayHtml(text, route, day)).join('');
  return html;
}
