# Page parity (20d step 10)

History: the Python page build and `scripts/page_parity.py` are gone; `web/` renders every page.

The Python build's pages (index plus route pages) against the Astro feed
page, on the zips of the example feeds downloaded 2026-12-16, made by:

    uv run python -I scripts/page_parity.py --cache DIR --out DIR ZIP...

Old pages are built on a fixed date (first service date + 10). The
timetables are compared on the same date by
`web/tests/timetable-parity.test.ts` with `TIMETABLE_PARITY_DIR` (from
`scripts/timetable_parity.py`). PATS f-000e9acddb has moved to
f-47aa0f7f6d. Page sets are compared one by one; the hand check on a phone
and a desktop is still to do.

## Fixed

- Stop names in a route section (intro ends and the stop list) were not
  translated in non-default page sets: they were read from the summary's
  translations, and stop translations are in the route file (Föli en and
  sv, SNCB de, en and nl).
- The stop list repeated a name for each stop of that name (stops on both
  sides of a street without a parent station, 3,700 repeats on Föli); the
  design says each name once.
- The stop list took stops from trips whose service has no date (MBTA's
  `canonical` trips), stops that never get a train (Symphony on the E).

## By design (whole service and typical day against a 28-day window)

- Routes only on the new page: routes with no service in the window
  (MBTA 182, SNCB 387, Föli 7, Amtrak 1), and no "Expired" group: its
  badge comes from the browser.
- Day types, intro day lists, trip counts and first and last trips: the
  new ones are the whole service's day types with counts from each type's
  typical day; the old ones the window's types over every date in them
  (for example Föli 1 weekday 198 trips to 189, last 03:15 to 01:15: the
  Friday night trips). Intro ends follow the busiest table of that typical
  day (STIB 1 Veeweyde to Erasme).
- Stops only on the new page: stops of trips outside the window (Föli
  Kåren from February 2027, SNCB Malines on IC 9, Amtrak East Glacier Park).
- Site title agency order (Föli): counted over route groups of the whole
  service; FÖLI / Seutu+ and Koiviston Auto tie at 5.
- New head title and description, facts paragraph in place of the About
  card's "Timetables valid", undated footer, lower case day names in
  intros (`inText`), the overlap row's status badge from the browser and
  grouped digits ("4,839 routes" where the old page had "4839").
- Route keys are given over every route, old slugs over the window's:
  427 SNCB keys name a different route than the old slug did (ec-3 is
  ec-5 now). Old `/<slug>/<route>/` links then open another route's
  anchor; worth settling before cutover. The script matches routes by
  route_id.

## Timetables on the fixed date

| Feed | Groups | Tables | Differences |
|---|---:|---:|---|
| Föli | 139 | 435 | 48 loop lanes (by design); 7 stop rows and 4 stop numbers on loops (route sequence against the LCS fold) |
| MBTA | 185 | 943 | 24 loop lanes; 14 stop rows (two platforms shown once); 2 fare charts (SL1, Harbor Loop: whole service against the window) |
| PATS | 1 | 1 | 4 loop lanes |
| SNCB | 516 | 1,031 | 2,884 loop lanes; 27 legends, 7 notes, 1 day name ("1 janv." from ICU against Babel's "1er janv."); 10 stop rows on loops |
| Amtrak | 62 | 281 | 12 tables with Vancouver's zone PDT (ICU) against MST (tzdata); 1 thruway column order; 24 loop lanes |
| STIB | 88 | 749 | 10 legends, 3 day names, 4 notes, 3 valid lines, 6 anchors ("1er janv."); 3 tables with columns in another order (trips not sharing their first stops, as the Amtrak thruway) |
| Toei | 6 | 26 | none |

Block continuations to other routes are left out of the new notes (route
files cannot name them): Föli 1,173, MBTA 3,045, STIB 1,455.

## Page weight, gzip bytes

The old site's first view is the index; a route is a page of its own. The
new feed page holds every route section; a route's timetable is its
route file, fetched on open.

| Feed | Old index | Old route page (median) | Old route pages (all) | New feed page | New route file (median) | New route files (all) |
|---|---:|---:|---:|---:|---:|---:|
| Föli | 12,312 | 10,785 | 2,333,194 (139) | 55,163 | 3,308 | 680,129 (146) |
| MBTA | 12,353 | 23,431 | 5,103,075 (185) | 99,291 | 2,285 | 1,695,219 (367) |
| PATS | 4,390 | 5,609 | 5,609 (1) | 7,002 | 994 | 994 (1) |
| SNCB | 20,878 | 6,266 | 3,956,020 (516) | 115,177 | 1,431 | 1,886,375 (903) |
| Amtrak | 8,612 | 9,198 | 677,821 (62) | 24,470 | 5,387 | 667,677 (63) |
| STIB | 10,028 | 44,547 | 4,253,239 (88) | 32,443 | 8,917 | 894,520 (88) |
| Toei | 6,255 | 54,312 | 278,348 (6) | 10,552 | 13,476 | 68,547 (6) |

CSS and JS on first view: old 30,247 (style.css, map.js), new 41,248
(`_app/` entry chunks; the timetable island chunk loads on open).

## Script output

### f-12ec9b6a1d (foli-foli-turun-seudun-joukkoliikenne), old pages on 2026-08-20

| Page weight, gzip bytes | |
|---|---:|
| old index | 12,312 |
| old route pages | 139 |
| old route pages total | 2,333,194 |
| old route page median | 10,785 |
| old css+js | 30,247 |
| new feed page | 55,163 |
| new css+js (entry) | 41,248 |
| new route files | 146 |
| new route file median | 3,308 |
| new route files total | 680,129 |

#### Page set / (139 old routes, 146 new)

- **head: title**: 1 ('FÖLI Turun seudun joukkoliikenne, Koiviston Auto Länsi Oy, FÖLI / Seutu+ (Waltti) ja 2 muuta: aikataulut - Southwest Finland' -> 'FÖLI Turun seudun joukkoliikenne, FÖLI / Seutu+ (Waltti), Koiviston Auto Länsi Oy ja 2 muuta: aikataulut ja GTFS - Southwest Finland')
- **head: description**: 1 ('FÖLI Turun seudun joukkoliikenne, Koiviston Auto Länsi Oy, FÖLI / Seutu+ (Waltti) ja 2 muuta, Southwest Finland (bussi ja lautta): 139 linjan aikataulut, ajat jokaisella pysäkillä.' -> 'FÖLI Turun seudun joukkoliikenne, FÖLI / Seutu+ (Waltti), Koiviston Auto Länsi Oy ja 2 muuta (bussi ja lautta): 1)
- **h1**: 1 ('FÖLI Turun seudun joukkoliikenne, Koiviston Auto Länsi Oy, FÖLI / Seutu+ (Waltti) ja 2 muuta' -> 'FÖLI Turun seudun joukkoliikenne, FÖLI / Seutu+ (Waltti), Koiviston Auto Länsi Oy ja 2 muuta')
- **about: only old**: 1 (Aikataulut voimassa 10.8.2026 - 6.6.2027.)
- **overlaps: only old**: 5 (Ajan tasalla Föli Fintraffic, Finland4839 linjaa, 15.12.2026 - 31.12.2080 Liikennöitsijät molemmissa: 5/18 tämän syötteen, 5/246 toisen Osuudet molemmissa: 3 624/3 633 tämän syötteen (99 %), 3 623/3 630 toisen (99 %) Pysäkit molemmissa: 2 181/2 183 tämän syötteen (99 %), 2 180/2 180 toisen (100 %); Ajan tasalla Föli Fintraffic, Finland4839 linjaa, 15.12.2026 - 31.12.2080 Liikennöitsijät molemmissa: 5/18 tämän syötteen, 5/246 toisen Osuudet molemmissa: 314/314 tämän syötteen (100 %), 315/895 toisen (35 %) Pysäkit molemmissa: 248/248 tämän syötteen (100 %), 248/664 toisen (37 %); Ajan tasalla Föli Fintraffic, Finland4839 linjaa, 15.12.2026 - 31.12.2080 Liikennöitsijät molemmissa: 5/18 tämän syötteen, 5/246 toisen Osuudet molemmissa: 304/304 tämän syötteen (100 %), 304/304 toisen (100 %) Pysäkit molemmissa: 213/213 tämän syötteen (100 %), 213/213 toisen (100 %))
- **overlaps: only new**: 15 (Liikennöitsijät molemmissa: 5/18 tämän syötteen, 5/246 toisen; Osuudet molemmissa: 3 624/3 633 tämän syötteen (99 %), 3 623/3 630 toisen (99 %); Pysäkit molemmissa: 2 181/2 183 tämän syötteen (99 %), 2 180/2 180 toisen (100 %))
- **footer: only old**: 1 (Luotu 20.8.2026 liikennöitsijän GTFS-syötteestä. Tarkista tiedot liikennöitsijältä ennen matkaa.)
- **footer: only new**: 1 (Luotu liikennöitsijän GTFS-syötteestä. Tarkista tiedot liikennöitsijältä ennen matkaa.)
- **route: only new**: 7 (101; 1t; 22t)
- **route intro**: 139 (1: 'Linja 1 Lentoasema-Keskusta-Satama (bussi) liikennöi välillä Turun satama (Silja) - Turun lentoasema. Aikataulut: Arkisin, Lauantai ja Sunnuntai.' -> 'Linja 1 Lentoasema-Keskusta-Satama (bussi) liikennöi välillä Turun satama (Silja) - Turun lentoasema. Aikataulut: arkisin, lauantai ja sunnuntai.; 2: 'Linja 2 Kohmo-Keskusta-Nättinummi-Mylly (bussi) liikennöi välillä Kauppakeskus Mylly - Kohmo. Aikataulut: Arkisin, Lauantai ja Sunnuntai.' -> 'Linja 2 Kohmo-Keskusta-Nättinummi-Mylly (bussi) liikennöi välillä Kauppakeskus Mylly - Kohmo. Aikataulut: arkisin, lauantai ja sunnuntai.'; 3: 'Linja 3 Varissuo-Keskusta-Perno (bussi) liikennöi välillä Varissuo - Telakan portti. Aikataulut: Arkisin, Lauantai ja Sunnuntai.' -> 'Linja 3 Varissuo-Keskusta-Perno (bussi) liikennöi välillä Varissuo - Telakan portti. Aikataulut: arkisin, lauantai ja sunnuntai.')
- **day line trips**: 30 (1 Arkisin: 198 -> 189; 3 Arkisin: 234 -> 223; 4 Arkisin: 192 -> 182)
- **day line first/last**: 23 (1 Arkisin: 04:00-03:15 -> 04:00-01:15; 3 Arkisin: 04:35-03:05 -> 04:35-00:35; 4 Arkisin: 04:30-03:10 -> 04:30-00:30)
- **stops: only new**: 173 (2: Kåren; 3: Kauppatori C3; 3: Kåren)
- **route day types**: 5 (45: ['Arkisin'] -> ['Maanantai ja keskiviikko', 'Tiistai, torstai ja perjantai']; 72: ['Arkisin'] -> ['Maanantai', 'Tiistai - perjantai']; 89: ['Keskiviikko ja torstai'] -> [])

#### Page set /en/ (139 old routes, 146 new)

- **head: title**: 1 ('FÖLI Turun seudun joukkoliikenne, Koiviston Auto Länsi Oy, FÖLI / Seutu+ (Waltti), and 2 others schedules and timetables - Southwest Finland' -> 'FÖLI Turun seudun joukkoliikenne, FÖLI / Seutu+ (Waltti), Koiviston Auto Länsi Oy, and 2 others schedules, timetables and GTFS - Southwest Finland')
- **head: description**: 1 ('Bus and ferry schedules for FÖLI Turun seudun joukkoliikenne, Koiviston Auto Länsi Oy, FÖLI / Seutu+ (Waltti), and 2 others, Southwest Finland: timetables for 139 routes, with times at each stop.' -> 'FÖLI Turun seudun joukkoliikenne, FÖLI / Seutu+ (Waltti), Koiviston Auto Länsi Oy, and 2 others sc)
- **h1**: 1 ('FÖLI Turun seudun joukkoliikenne, Koiviston Auto Länsi Oy, FÖLI / Seutu+ (Waltti), and 2 others' -> 'FÖLI Turun seudun joukkoliikenne, FÖLI / Seutu+ (Waltti), Koiviston Auto Länsi Oy, and 2 others')
- **about: only old**: 1 (Timetables valid from Aug 10, 2026 to Jun 6, 2027.)
- **overlaps: only old**: 5 (Current Föli Fintraffic, Finland4839 routes, Dec 15, 2026 to Dec 31, 2080 Agencies in both: 5 of this feed's 18, 5 of its 246 Segments in both: 3,624 of this feed's 3,633 (99%), 3,623 of its 3,630 (99%) Stops in both: 2,181 of this feed's 2,183 (99%), 2,180 of its 2,180 (100%); Current Föli Fintraffic, Finland4839 routes, Dec 15, 2026 to Dec 31, 2080 Agencies in both: 5 of this feed's 18, 5 of its 246 Segments in both: 314 of this feed's 314 (100%), 315 of its 895 (35%) Stops in both: 248 of this feed's 248 (100%), 248 of its 664 (37%); Current Föli Fintraffic, Finland4839 routes, Dec 15, 2026 to Dec 31, 2080 Agencies in both: 5 of this feed's 18, 5 of its 246 Segments in both: 304 of this feed's 304 (100%), 304 of its 304 (100%) Stops in both: 213 of this feed's 213 (100%), 213 of its 213 (100%))
- **overlaps: only new**: 15 (Agencies in both: 5 of this feed's 18, 5 of its 246; Segments in both: 3,624 of this feed's 3,633 (99%), 3,623 of its 3,630 (99%); Stops in both: 2,181 of this feed's 2,183 (99%), 2,180 of its 2,180 (100%))
- **footer: only old**: 1 (Generated Aug 20, 2026 from the agency's GTFS feed. Check with the agency before you travel.)
- **footer: only new**: 1 (Generated from the agency's GTFS feed. Check with the agency before you travel.)
- **route: only new**: 7 (101; 1t; 22t)
- **day line trips**: 30 (1 Weekday: 198 -> 189; 3 Weekday: 234 -> 223; 4 Weekday: 192 -> 182)
- **day line first/last**: 23 (1 Weekday: 04:00-03:15 -> 04:00-01:15; 3 Weekday: 04:35-03:05 -> 04:35-00:35; 4 Weekday: 04:30-03:10 -> 04:30-00:30)
- **stops: only new**: 173 (2: Kåren; 3: Market Square (City centre) C3; 3: Kåren)
- **route intro**: 17 (9: 'The 9 Uittamo-Keskusta-Härkämäki bus route runs between Härkämäki and Uittamo pääte, with Weekday, Saturday, and Sunday timetables.' -> 'The 9 Uittamo-Keskusta-Härkämäki bus route runs between Uittamo pääte and Härkämäki, with Weekday, Saturday, and Sunday timetables.'; 45: 'The 45 Impivaaran uimahalli-Keskusta-Vienola bus route runs between Vienola and Impivaara, with Weekday timetables.' -> 'The 45 Impivaaran uimahalli-Keskusta-Vienola bus route runs between Vienola and Impivaara, with Monday and Wednesday and Tuesday, Thursday, and Friday timetables.'; 72: 'The 72 Syvälahden koulu-Haarla-Kakskerta bus route runs between Syvälahden koulu and Brinkhallintie, with Weekday timetables.' -> 'The 72 Syvälahden koulu-Haarla-Kakskerta bus route runs between Syvälahden koulu and Brinkhallintie, with Monday and Tuesday to Friday timetables.')
- **route day types**: 5 (45: ['Weekday'] -> ['Monday and Wednesday', 'Tuesday, Thursday, and Friday']; 72: ['Weekday'] -> ['Monday', 'Tuesday to Friday']; 89: ['Wednesday and Thursday'] -> [])

#### Page set /sv/ (139 old routes, 146 new)

- **head: title**: 1 ('FÖLI Turun seudun joukkoliikenne, Koiviston Auto Länsi Oy, FÖLI / Seutu+ (Waltti) och 2 till: tidtabeller - Southwest Finland' -> 'FÖLI Turun seudun joukkoliikenne, FÖLI / Seutu+ (Waltti), Koiviston Auto Länsi Oy och 2 till: tidtabeller och GTFS - Southwest Finland')
- **head: description**: 1 ('FÖLI Turun seudun joukkoliikenne, Koiviston Auto Länsi Oy, FÖLI / Seutu+ (Waltti) och 2 till, Southwest Finland (buss och färja): tidtabeller för 139 linjer, med tider vid varje hållplats.' -> 'FÖLI Turun seudun joukkoliikenne, FÖLI / Seutu+ (Waltti), Koiviston Auto Länsi Oy och 2 till: tidtabeller)
- **h1**: 1 ('FÖLI Turun seudun joukkoliikenne, Koiviston Auto Länsi Oy, FÖLI / Seutu+ (Waltti) och 2 till' -> 'FÖLI Turun seudun joukkoliikenne, FÖLI / Seutu+ (Waltti), Koiviston Auto Länsi Oy och 2 till')
- **about: only old**: 1 (Tidtabellerna gäller från 10 aug. 2026 till 6 juni 2027.)
- **overlaps: only old**: 5 (Aktuell Föli Fintraffic, Finland4839 linjer, 15 dec. 2026 till 31 dec. 2080 Trafikföretag i båda: 5 av detta flödes 18, 5 av det andras 246 Sträckor i båda: 3 624 av detta flödes 3 633 (99 %), 3 623 av det andras 3 630 (99 %) Hållplatser i båda: 2 181 av detta flödes 2 183 (99 %), 2 180 av det andra; Aktuell Föli Fintraffic, Finland4839 linjer, 15 dec. 2026 till 31 dec. 2080 Trafikföretag i båda: 5 av detta flödes 18, 5 av det andras 246 Sträckor i båda: 314 av detta flödes 314 (100 %), 315 av det andras 895 (35 %) Hållplatser i båda: 248 av detta flödes 248 (100 %), 248 av det andras 664 (37 %); Aktuell Föli Fintraffic, Finland4839 linjer, 15 dec. 2026 till 31 dec. 2080 Trafikföretag i båda: 5 av detta flödes 18, 5 av det andras 246 Sträckor i båda: 304 av detta flödes 304 (100 %), 304 av det andras 304 (100 %) Hållplatser i båda: 213 av detta flödes 213 (100 %), 213 av det andras 213 (100 )
- **overlaps: only new**: 15 (Trafikföretag i båda: 5 av detta flödes 18, 5 av det andras 246; Sträckor i båda: 3 624 av detta flödes 3 633 (99 %), 3 623 av det andras 3 630 (99 %); Hållplatser i båda: 2 181 av detta flödes 2 183 (99 %), 2 180 av det andras 2 180 (100 %))
- **footer: only old**: 1 (Skapad 20 aug. 2026 från trafikföretagets GTFS-flöde. Kontrollera med trafikföretaget före resan.)
- **footer: only new**: 1 (Skapad från trafikföretagets GTFS-flöde. Kontrollera med trafikföretaget före resan.)
- **route: only new**: 7 (101; 1t; 22t)
- **route intro**: 139 (1: 'Linje 1 Lentoasema-Keskusta-Satama (buss) går mellan Åbo hamn (Silja) och Åbo flygplats, med tidtabeller för Vardagar, Lördag och Söndag.' -> 'Linje 1 Lentoasema-Keskusta-Satama (buss) går mellan Åbo hamn (Silja) och Åbo flygplats, med tidtabeller för vardagar, lördag och söndag.'; 2: 'Linje 2 Kohmo-Keskusta-Nättinummi-Mylly (buss) går mellan Kauppakeskus Mylly och Kohmo, med tidtabeller för Vardagar, Lördag och Söndag.' -> 'Linje 2 Kohmo-Keskusta-Nättinummi-Mylly (buss) går mellan Kauppakeskus Mylly och Kohmo, med tidtabeller för vardagar, lördag och söndag.'; 3: 'Linje 3 Varissuo-Keskusta-Perno (buss) går mellan Kråkkärret och Varvets port, med tidtabeller för Vardagar, Lördag och Söndag.' -> 'Linje 3 Varissuo-Keskusta-Perno (buss) går mellan Kråkkärret och Varvets port, med tidtabeller för vardagar, lördag och söndag.')
- **day line trips**: 30 (1 Vardagar: 198 -> 189; 3 Vardagar: 234 -> 223; 4 Vardagar: 192 -> 182)
- **day line first/last**: 23 (1 Vardagar: 04:00-03:15 -> 04:00-01:15; 3 Vardagar: 04:35-03:05 -> 04:35-00:35; 4 Vardagar: 04:30-03:10 -> 04:30-00:30)
- **stops: only new**: 173 (2: Kåren; 3: Salutorget C3; 3: Kåren)
- **route day types**: 5 (45: ['Vardagar'] -> ['Måndag och onsdag', 'Tisdag, torsdag och fredag']; 72: ['Vardagar'] -> ['Måndag', 'Tisdag-fredag']; 89: ['Onsdag och torsdag'] -> [])

### f-1bc83beada (mbta), old pages on 2026-12-17

| Page weight, gzip bytes | |
|---|---:|
| old index | 12,353 |
| old route pages | 185 |
| old route pages total | 5,103,075 |
| old route page median | 23,431 |
| old css+js | 30,247 |
| new feed page | 99,291 |
| new css+js (entry) | 41,199 |
| new route files | 367 |
| new route file median | 2,285 |
| new route files total | 1,695,219 |

#### Page set / (185 old routes, 367 new)

- **head: title**: 1 ('MBTA and Cape Cod Regional Transit Authority schedules and timetables - Massachusetts' -> 'MBTA and Cape Cod Regional Transit Authority schedules, timetables and GTFS - Massachusetts')
- **head: description**: 1 ('Bus, ferry, light rail, subway, and train schedules for MBTA and Cape Cod Regional Transit Authority, Massachusetts: timetables for 185 routes, with times at each stop.' -> 'MBTA and Cape Cod Regional Transit Authority schedules for 367 bus, ferry, light rail, subway, and train routes in Massachuse)
- **mode headings**: 1 (['Subway', 'Light rail', 'Train', 'Bus', 'Ferry', 'Expired'] -> ['Subway', 'Light rail', 'Train', 'Bus', 'Ferry'])
- **about: only old**: 1 (Timetables valid from Dec 7, 2026 to Apr 3, 2027.)
- **footer: only old**: 1 (Generated Dec 17, 2026 from the agency's GTFS feed. Check with the agency before you travel.)
- **footer: only new**: 1 (Generated from the agency's GTFS feed. Check with the agency before you travel.)
- **route: only new**: 182 (foxboro-event-service; capeflyer; red-line-shuttle)
- **route order**: 1 (from #173: ['blue-line-shuttle', 'blue-line-shuttle-2', 'charlestown-ferry'] -> ['green-line-b-shuttle', 'green-line-d-shuttle', 'blue-line-shuttle'])
- **day line trips**: 35 (red-line Weekday: 482 -> 474; red-line Sunday: 370 -> 362; orange-line Weekday: 462 -> 454)
- **day line first/last**: 31 (red-line Weekday: 5:10 AM-1:29 AM -> 5:10 AM-12:30 AM; red-line Sunday: 5:57 AM-1:29 AM -> 5:57 AM-12:30 AM; orange-line Weekday: 5:15 AM-1:26 AM -> 5:15 AM-12:30 AM)
- **route intro**: 15 (blue-line: 'The Blue Line subway route runs between Wonderland and Bowdoin, with Monday to Thursday and Friday to Sunday timetables.' -> 'The Blue Line subway route runs between Wonderland and Bowdoin, with Weekday and Weekend timetables.'; 23: 'The 23 Ashmont Station - Ruggles Station via Washington Street bus route runs between Ashmont and Ruggles, with Weekday, Saturday, and Sunday timetables.' -> 'The 23 Ashmont Station - Ruggles Station via Washington Street bus route runs between Townsend St @ Warren St and Franklin Park Loop @ Z; 35: 'The 35 Dedham Mall or Stimson Street - Forest Hills Station bus route runs between Dedham Mall @ Stop & Shop and Forest Hills, with Weekday, Saturday, and Sunday timetables.' -> 'The 35 Dedham Mall or Stimson Street - Forest Hills Station bus route runs between Forest Hills and Washington St @ )
- **route day types**: 9 (blue-line: ['Monday to Thursday', 'Friday to Sunday'] -> ['Weekday', 'Weekend']; blue-line-shuttle: [] -> ['Weekday', 'Saturday', 'Sunday']; blue-line-shuttle-2: [] -> ['Weekday', 'Saturday', 'Sunday'])
- **stops: only new**: 20 (16: Columbia Rd @ Massachusetts Ave; 59: Needham St opp Easy St; 71: Eliot St @ Bennett St)

### f-47aa0f7f6d (pats-person-area-transportation-system), old pages on 2025-01-11

| Page weight, gzip bytes | |
|---|---:|
| old index | 4,390 |
| old route pages | 1 |
| old route pages total | 5,609 |
| old route page median | 5,609 |
| old css+js | 30,247 |
| new feed page | 7,002 |
| new css+js (entry) | 41,199 |
| new route files | 1 |
| new route file median | 994 |
| new route files total | 994 |

#### Page set / (1 old routes, 1 new)

- **head: title**: 1 ('Person Area Transportation System schedules and timetables - North Carolina' -> 'Person Area Transportation System schedules, timetables and GTFS - North Carolina')
- **head: description**: 1 ('Bus schedules for Person Area Transportation System, North Carolina: timetables for 1 route, with times at each stop.' -> 'Person Area Transportation System schedules for 1 bus route in North Carolina: when each route runs, its first and last trips, its stops, and the GTFS feed.')
- **about: only old**: 1 (Timetables valid from Jan 1, 2025 to Dec 31, 2026.)
- **footer: only old**: 1 (Generated Jan 11, 2025 from the agency's GTFS feed. Check with the agency before you travel.)
- **footer: only new**: 1 (Generated from the agency's GTFS feed. Check with the agency before you travel.)

### f-8a588caf4c (societe-nationale-des-chemins-de-fer-belges-nmbs-sncb-breda), old pages on 2026-12-22

| Page weight, gzip bytes | |
|---|---:|
| old index | 20,878 |
| old route pages | 516 |
| old route pages total | 3,956,020 |
| old route page median | 6,266 |
| old css+js | 30,247 |
| new feed page | 115,177 |
| new css+js (entry) | 41,248 |
| new route files | 903 |
| new route file median | 1,431 |
| new route files total | 1,886,375 |

#### Page set / (516 old routes, 903 new)

- **route key is not the old slug**: 427 (ec-3 -> ec-5; ic-4 -> ic-5; ic-5 -> ic-6)
- **head: title**: 1 ('Horaires de NMBS/SNCB - Breda, Belgium' -> 'Horaires et GTFS de NMBS/SNCB - Breda, Belgium')
- **head: description**: 1 ('Horaires de NMBS/SNCB, Breda, Belgium (bus et train) : horaires de 516 lignes, avec les heures à chaque arrêt.' -> 'Horaires de NMBS/SNCB pour 903 lignes (bus et train) à Breda, Belgium : quand passe chaque ligne, ses premiers et derniers départs, ses arrêts et le flux GTFS.')
- **about: only old**: 1 (Horaires valides du 12 déc. 2026 au 30 sept. 2027.)
- **overlaps: only old**: 4 (À jour NMBS/SNCB Belgian Mobility Company, Frankfurt, Hesse, Germany922 lignes, du 12 déc. 2026 au 30 sept. 2027 Organismes dans les deux : le seul de chaque flux Tronçons dans les deux : 1 979 sur 1 994 pour ce flux (99 %), 1 979 sur 1 979 pour l'autre (100 %) Arrêts dans les deux : 638 sur 638 pou; À jour NMBS/SNCB c21ac6758dd25af84cca5b707f3cb3de, Belgium911 lignes, du 12 déc. 2026 au 30 sept. 2027 Organismes dans les deux : le seul de chaque flux Tronçons dans les deux : 1 979 sur 1 994 pour ce flux (99 %), 1 979 sur 1 979 pour l'autre (100 %) Arrêts dans les deux : 638 sur 638 pour ce flux ; À jour Société nationale des chemins de fer belges (NMBS-SNCB) unofficial feed with data quality improvements, Breda, North Brabant, Netherlands922 lignes, du 11 déc. 2026 au 30 sept. 2027 Organismes dans les deux : le seul de chaque flux Tronçons dans les deux : 1 994 sur 1 994 pour ce flux (100 %))
- **overlaps: only new**: 12 (Organismes dans les deux : le seul de chaque flux; Tronçons dans les deux : 1 979 sur 1 994 pour ce flux (99 %), 1 979 sur 1 979 pour l'autre (100 %); Arrêts dans les deux : 638 sur 638 pour ce flux (100 %), 638 sur 638 pour l'autre (100 %))
- **footer: only old**: 1 (Généré le 22 déc. 2026 à partir du flux GTFS de l'organisme. Vérifiez auprès de l'organisme avant de partir.)
- **footer: only new**: 1 (Généré à partir du flux GTFS de l'organisme. Vérifiez auprès de l'organisme avant de partir.)
- **route: only new**: 387 (ec-3; ec-4; ext)
- **route intro**: 439 (ec: 'Horaires de la ligne EC Rotterdam Centraal (NL) -- Bruxelles-Midi (train) : Lundi au jeudi et Vendredi au dimanche.' -> 'Horaires de la ligne EC Rotterdam Centraal (NL) -- Bruxelles-Midi (train) : semaine et fin de semaine.'; ic-3: 'Horaires de la ligne IC Bruges -- Blankenberge (train) : Lundi au jeudi et Vendredi au dimanche.' -> 'Horaires de la ligne IC Bruges -- Blankenberge (train) : semaine et fin de semaine.'; ic-5: 'Horaires de la ligne IC Genk -- Blankenberge (train) : Lundi au jeudi et Vendredi au dimanche.' -> 'Horaires de la ligne IC Genk -- Blankenberge (train) : semaine et fin de semaine.')
- **route day types**: 373 (ec: ['Lundi au jeudi', 'Vendredi au dimanche'] -> ['Semaine', 'Fin de semaine']; ic-3: ['Lundi au jeudi', 'Vendredi au dimanche'] -> ['Semaine', 'Fin de semaine']; ic-5: ['Lundi au jeudi', 'Vendredi au dimanche'] -> ['Semaine', 'Fin de semaine'])
- **stops: only new**: 119 (ic-9: Malines; ic-10: Malines; ic-28: Beervelde)
- **day line trips**: 35 (ic-13 Lundi au jeudi: 3 -> 2; ic-39 Dimanche: 30 -> 28; ic-40 Vendredi: 12 -> 2)
- **day line first/last**: 8 (ic-40 Vendredi: 08:14-21:09 -> 06:14-08:09; ic-204 Dimanche: 06:29-23:11 -> 06:29-23:29; l-109 Tous les jours: 05:37-22:38 -> 05:37-21:38)

#### Page set /de/ (516 old routes, 903 new)

- **route key is not the old slug**: 427 (ec-3 -> ec-5; ic-4 -> ic-5; ic-5 -> ic-6)
- **head: title**: 1 ('NMBS/SNCB: Fahrpläne - Breda, Belgium' -> 'NMBS/SNCB: Fahrpläne und GTFS - Breda, Belgium')
- **head: description**: 1 ('NMBS/SNCB, Breda, Belgium: Fahrpläne (Bus und Zug) für 516 Linien, mit den Zeiten an jeder Haltestelle.' -> 'NMBS/SNCB: Fahrpläne für 903 Linien (Bus und Zug) in Breda, Belgium: wann jede Linie fährt, ihre erste und letzte Fahrt, ihre Haltestellen und der GTFS-Feed.')
- **about: only old**: 1 (Fahrpläne gültig vom 12. Dez. 2026 bis 30. Sept. 2027.)
- **overlaps: only old**: 4 (Aktuell NMBS/SNCB Belgian Mobility Company, Frankfurt, Hesse, Germany922 Linien, 12. Dez. 2026 bis 30. Sept. 2027 Verkehrsunternehmen in beiden: das einzige in jedem Feed Abschnitte in beiden: 1.979 von 1.994 dieses Feeds (99 %), 1.979 von 1.979 des anderen (100 %) Haltestellen in beiden: 638 von 63; Aktuell NMBS/SNCB c21ac6758dd25af84cca5b707f3cb3de, Belgium911 Linien, 12. Dez. 2026 bis 30. Sept. 2027 Verkehrsunternehmen in beiden: das einzige in jedem Feed Abschnitte in beiden: 1.979 von 1.994 dieses Feeds (99 %), 1.979 von 1.979 des anderen (100 %) Haltestellen in beiden: 638 von 638 dieses F; Aktuell Société nationale des chemins de fer belges (NMBS-SNCB) unofficial feed with data quality improvements, Breda, North Brabant, Netherlands922 Linien, 11. Dez. 2026 bis 30. Sept. 2027 Verkehrsunternehmen in beiden: das einzige in jedem Feed Abschnitte in beiden: 1.994 von 1.994 dieses Feeds (1)
- **overlaps: only new**: 12 (Verkehrsunternehmen in beiden: das einzige in jedem Feed; Abschnitte in beiden: 1.979 von 1.994 dieses Feeds (99 %), 1.979 von 1.979 des anderen (100 %); Haltestellen in beiden: 638 von 638 dieses Feeds (100 %), 638 von 638 des anderen (100 %))
- **footer: only old**: 1 (Erstellt am 22. Dez. 2026 aus dem GTFS-Feed des Verkehrsunternehmens. Prüfen Sie die Angaben vor der Fahrt beim Verkehrsunternehmen.)
- **footer: only new**: 1 (Erstellt aus dem GTFS-Feed des Verkehrsunternehmens. Prüfen Sie die Angaben vor der Fahrt beim Verkehrsunternehmen.)
- **route: only new**: 387 (ec-3; ec-4; ext)
- **route intro**: 421 (ec: 'Zug EC Rotterdam Centraal (NL) -- Bruxelles-Midi hat Fahrpläne für Montag bis Donnerstag und Freitag bis Sonntag.' -> 'Zug EC Rotterdam Centraal (NL) -- Bruxelles-Midi hat Fahrpläne für Montag bis Freitag und Wochenende.'; ic-3: 'Zug IC Bruges -- Blankenberge hat Fahrpläne für Montag bis Donnerstag und Freitag bis Sonntag.' -> 'Zug IC Bruges -- Blankenberge hat Fahrpläne für Montag bis Freitag und Wochenende.'; ic-5: 'Zug IC Genk -- Blankenberge hat Fahrpläne für Montag bis Donnerstag und Freitag bis Sonntag.' -> 'Zug IC Genk -- Blankenberge hat Fahrpläne für Montag bis Freitag und Wochenende.')
- **route day types**: 373 (ec: ['Montag bis Donnerstag', 'Freitag bis Sonntag'] -> ['Montag bis Freitag', 'Wochenende']; ic-3: ['Montag bis Donnerstag', 'Freitag bis Sonntag'] -> ['Montag bis Freitag', 'Wochenende']; ic-5: ['Montag bis Donnerstag', 'Freitag bis Sonntag'] -> ['Montag bis Freitag', 'Wochenende'])
- **stops: only new**: 119 (ic-9: Mechelen / Malines; ic-10: Mechelen / Malines; ic-28: Beervelde)
- **day line trips**: 35 (ic-13 Montag bis Donnerstag: 3 -> 2; ic-39 Sonntag: 30 -> 28; ic-40 Freitag: 12 -> 2)
- **day line first/last**: 8 (ic-40 Freitag: 08:14-21:09 -> 06:14-08:09; ic-204 Sonntag: 06:29-23:11 -> 06:29-23:29; l-109 Täglich: 05:37-22:38 -> 05:37-21:38)

#### Page set /en/ (516 old routes, 903 new)

- **route key is not the old slug**: 427 (ec-3 -> ec-5; ic-4 -> ic-5; ic-5 -> ic-6)
- **head: title**: 1 ('NMBS/SNCB schedules and timetables - Breda, Belgium' -> 'NMBS/SNCB schedules, timetables and GTFS - Breda, Belgium')
- **head: description**: 1 ('Bus and train schedules for NMBS/SNCB, Breda, Belgium: timetables for 516 routes, with times at each stop.' -> 'NMBS/SNCB schedules for 903 bus and train routes in Breda, Belgium: when each route runs, its first and last trips, its stops, and the GTFS feed.')
- **about: only old**: 1 (Timetables valid from Dec 12, 2026 to Sep 30, 2027.)
- **overlaps: only old**: 4 (Current NMBS/SNCB Belgian Mobility Company, Frankfurt, Hesse, Germany922 routes, Dec 12, 2026 to Sep 30, 2027 Agencies in both: the only one in each feed Segments in both: 1,979 of this feed's 1,994 (99%), 1,979 of its 1,979 (100%) Stops in both: 638 of this feed's 638 (100%), 638 of its 638 (100%); Current NMBS/SNCB c21ac6758dd25af84cca5b707f3cb3de, Belgium911 routes, Dec 12, 2026 to Sep 30, 2027 Agencies in both: the only one in each feed Segments in both: 1,979 of this feed's 1,994 (99%), 1,979 of its 1,979 (100%) Stops in both: 638 of this feed's 638 (100%), 638 of its 638 (100%); Current Société nationale des chemins de fer belges (NMBS-SNCB) unofficial feed with data quality improvements, Breda, North Brabant, Netherlands922 routes, Dec 11, 2026 to Sep 30, 2027 Agencies in both: the only one in each feed Segments in both: 1,994 of this feed's 1,994 (100%), 1,994 of its 1,99)
- **overlaps: only new**: 12 (Agencies in both: the only one in each feed; Segments in both: 1,979 of this feed's 1,994 (99%), 1,979 of its 1,979 (100%); Stops in both: 638 of this feed's 638 (100%), 638 of its 638 (100%))
- **footer: only old**: 1 (Generated Dec 22, 2026 from the agency's GTFS feed. Check with the agency before you travel.)
- **footer: only new**: 1 (Generated from the agency's GTFS feed. Check with the agency before you travel.)
- **route: only new**: 387 (ec-3; ec-4; ext)
- **route intro**: 421 (ec: 'The EC Rotterdam Centraal (NL) -- Bruxelles-Midi train route has Monday to Thursday and Friday to Sunday timetables.' -> 'The EC Rotterdam Centraal (NL) -- Bruxelles-Midi train route has Weekday and Weekend timetables.'; ic-3: 'The IC Bruges -- Blankenberge train route has Monday to Thursday and Friday to Sunday timetables.' -> 'The IC Bruges -- Blankenberge train route has Weekday and Weekend timetables.'; ic-5: 'The IC Genk -- Blankenberge train route has Monday to Thursday and Friday to Sunday timetables.' -> 'The IC Genk -- Blankenberge train route has Weekday and Weekend timetables.')
- **route day types**: 373 (ec: ['Monday to Thursday', 'Friday to Sunday'] -> ['Weekday', 'Weekend']; ic-3: ['Monday to Thursday', 'Friday to Sunday'] -> ['Weekday', 'Weekend']; ic-5: ['Monday to Thursday', 'Friday to Sunday'] -> ['Weekday', 'Weekend'])
- **stops: only new**: 119 (ic-9: Malines / Mechelen; ic-10: Malines / Mechelen; ic-28: Beervelde)
- **day line trips**: 35 (ic-13 Monday to Thursday: 3 -> 2; ic-39 Sunday: 30 -> 28; ic-40 Friday: 12 -> 2)
- **day line first/last**: 8 (ic-40 Friday: 08:14-21:09 -> 06:14-08:09; ic-204 Sunday: 06:29-23:11 -> 06:29-23:29; l-109 Daily: 05:37-22:38 -> 05:37-21:38)

#### Page set /nl/ (516 old routes, 903 new)

- **route key is not the old slug**: 427 (ec-3 -> ec-5; ic-4 -> ic-5; ic-5 -> ic-6)
- **head: title**: 1 ('NMBS/SNCB: dienstregeling - Breda, Belgium' -> 'NMBS/SNCB: dienstregeling en GTFS - Breda, Belgium')
- **head: description**: 1 ('NMBS/SNCB, Breda, Belgium (bus en trein): dienstregeling van 516 lijnen, met de tijden bij elke halte.' -> 'NMBS/SNCB: dienstregeling van 903 lijnen (bus en trein) in Breda, Belgium: wanneer elke lijn rijdt, de eerste en laatste rit, de haltes en de GTFS-feed.')
- **about: only old**: 1 (Dienstregeling geldig van 12 dec 2026 tot 30 sep 2027.)
- **overlaps: only old**: 4 (Actueel NMBS/SNCB Belgian Mobility Company, Frankfurt, Hesse, Germany922 lijnen, 12 dec 2026 tot 30 sep 2027 Vervoerders in beide: de enige van elke feed Trajecten in beide: 1.979 van de 1.994 van deze feed (99%), 1.979 van de 1.979 van de andere (100%) Haltes in beide: 638 van de 638 van deze feed ; Actueel NMBS/SNCB c21ac6758dd25af84cca5b707f3cb3de, Belgium911 lijnen, 12 dec 2026 tot 30 sep 2027 Vervoerders in beide: de enige van elke feed Trajecten in beide: 1.979 van de 1.994 van deze feed (99%), 1.979 van de 1.979 van de andere (100%) Haltes in beide: 638 van de 638 van deze feed (100%), 63; Actueel Société nationale des chemins de fer belges (NMBS-SNCB) unofficial feed with data quality improvements, Breda, North Brabant, Netherlands922 lijnen, 11 dec 2026 tot 30 sep 2027 Vervoerders in beide: de enige van elke feed Trajecten in beide: 1.994 van de 1.994 van deze feed (100%), 1.994 van)
- **overlaps: only new**: 12 (Vervoerders in beide: de enige van elke feed; Trajecten in beide: 1.979 van de 1.994 van deze feed (99%), 1.979 van de 1.979 van de andere (100%); Haltes in beide: 638 van de 638 van deze feed (100%), 638 van de 638 van de andere (100%))
- **footer: only old**: 1 (Gemaakt op 22 dec 2026 uit de GTFS-feed van de vervoerder. Controleer bij de vervoerder voordat u reist.)
- **footer: only new**: 1 (Gemaakt uit de GTFS-feed van de vervoerder. Controleer bij de vervoerder voordat u reist.)
- **route: only new**: 387 (ec-3; ec-4; ext)
- **route intro**: 439 (ec: 'Lijn EC Rotterdam Centraal (NL) -- Bruxelles-Midi (trein) heeft dienstregelingen voor Maandag tot donderdag en Vrijdag tot zondag.' -> 'Lijn EC Rotterdam Centraal (NL) -- Bruxelles-Midi (trein) heeft dienstregelingen voor werkdagen en weekend.'; ic-3: 'Lijn IC Bruges -- Blankenberge (trein) heeft dienstregelingen voor Maandag tot donderdag en Vrijdag tot zondag.' -> 'Lijn IC Bruges -- Blankenberge (trein) heeft dienstregelingen voor werkdagen en weekend.'; ic-5: 'Lijn IC Genk -- Blankenberge (trein) heeft dienstregelingen voor Maandag tot donderdag en Vrijdag tot zondag.' -> 'Lijn IC Genk -- Blankenberge (trein) heeft dienstregelingen voor werkdagen en weekend.')
- **route day types**: 373 (ec: ['Maandag tot donderdag', 'Vrijdag tot zondag'] -> ['Werkdagen', 'Weekend']; ic-3: ['Maandag tot donderdag', 'Vrijdag tot zondag'] -> ['Werkdagen', 'Weekend']; ic-5: ['Maandag tot donderdag', 'Vrijdag tot zondag'] -> ['Werkdagen', 'Weekend'])
- **stops: only new**: 119 (ic-9: Mechelen; ic-10: Mechelen; ic-28: Beervelde)
- **day line trips**: 35 (ic-13 Maandag tot donderdag: 3 -> 2; ic-39 Zondag: 30 -> 28; ic-40 Vrijdag: 12 -> 2)
- **day line first/last**: 8 (ic-40 Vrijdag: 08:14-21:09 -> 06:14-08:09; ic-204 Zondag: 06:29-23:11 -> 06:29-23:29; l-109 Dagelijks: 05:37-22:38 -> 05:37-21:38)

### f-b0bcbdad17 (amtrak-amtrak-amtrakcalifornia-amtrakcharteredvehicle), old pages on 2026-12-23

| Page weight, gzip bytes | |
|---|---:|
| old index | 8,612 |
| old route pages | 62 |
| old route pages total | 677,821 |
| old route page median | 9,198 |
| old css+js | 30,247 |
| new feed page | 24,470 |
| new css+js (entry) | 41,248 |
| new route files | 63 |
| new route file median | 5,387 |
| new route files total | 667,677 |

#### Page set / (62 old routes, 63 new)

- **head: title**: 1 ('Amtrak, Roadrunner Shuttle, Via Rail Canada, and 15 others schedules and timetables - Harford County, United States' -> 'Amtrak, Roadrunner Shuttle, Via Rail Canada, and 15 others schedules, timetables and GTFS - Harford County, United States')
- **head: description**: 1 ('Bus and train schedules for Amtrak, Roadrunner Shuttle, Via Rail Canada, and 15 others, Harford County, United States: timetables for 62 routes, with times at each stop.' -> 'Amtrak, Roadrunner Shuttle, Via Rail Canada, and 15 others schedules for 63 bus and train routes in Harford County, United S)
- **about: only old**: 2 (Timetables valid from Dec 13, 2026 to Dec 14, 2027.; The feed says it is valid from Dec 16, 2026 to Dec 14, 2027.)
- **overlaps: only old**: 1 (Current Metro Transit, Intercity Transit, City of Seattle, Community Transit, Pierce Transit, Sound Transit, Washington State Ferries, SeattleCenterMonorail, Everett Transit, Seattle Children's Hospital Puget Sound Consolidated GTFS, Burien, Washington, United States393 routes, Sep 2, 2025 to Dec 31)
- **overlaps: only new**: 3 (Agencies in both: 1 of this feed's 21, 1 of its 12; Segments in both: 4 of this feed's 1,243 (0.3%), 4 of its 4 (100%); Stops in both: 3 of this feed's 517 (0.6%), 3 of its 3 (100%))
- **footer: only old**: 1 (Generated Dec 23, 2026 from the agency's GTFS feed. Check with the agency before you travel.)
- **footer: only new**: 1 (Generated from the agency's GTFS feed. Check with the agency before you travel.)
- **route: only new**: 1 (temporary-substitute-service-for-train)
- **route intro**: 14 (acela: 'The Acela train route runs between Washington Union Station and Boston, with Monday to Thursday, Friday and Saturday, and Sunday timetables.' -> 'The Acela train route runs between Washington Union Station and Boston, with Weekday, Saturday, and Sunday timetables.'; amtrak-hartford-line: 'The Amtrak Hartford Line train route runs between New Haven and Springfield, with Monday to Thursday, Friday and Saturday, and Sunday timetables.' -> 'The Amtrak Hartford Line train route runs between New Haven and Springfield, with Weekday, Saturday, and Sunday timetables.'; capitol-corridor: 'The Capitol Corridor train route runs between Auburn Amtrak and San Jose, with Monday to Thursday and Friday to Sunday timetables.' -> 'The Capitol Corridor train route runs between Auburn Amtrak and San Jose, with Weekday and Weekend timetables.')
- **route day types**: 15 (acela: ['Monday to Thursday', 'Friday and Saturday', 'Sunday'] -> ['Weekday', 'Saturday', 'Sunday']; amtrak-hartford-line: ['Monday to Thursday', 'Friday and Saturday', 'Sunday'] -> ['Weekday', 'Saturday', 'Sunday']; capitol-corridor: ['Monday to Thursday', 'Friday to Sunday'] -> ['Weekday', 'Weekend'])
- **day line trips**: 16 (acela Sunday: 36 -> 32; commuter-rail-shore-line-east Weekend: 20 -> 17; commuter-rail-marc Saturday: 21 -> 18)
- **day line first/last**: 12 (amtrak-cascades Daily: 6:45 AM-7:50 PM -> 6:25 AM-7:50 PM; california-zephyr Daily: 8:08 AM-2:00 PM -> 8:25 AM-2:00 PM; cardinal Wednesday, Friday, and Sunday: 6:40 AM-6:40 AM -> 7:12 AM-7:12 AM)
- **stops: only new**: 1 (empire-builder: East Glacier Park Amtrak Station)

### f-c5f75b3be4 (stib-mivb), old pages on 2026-12-17

| Page weight, gzip bytes | |
|---|---:|
| old index | 10,028 |
| old route pages | 88 |
| old route pages total | 4,253,239 |
| old route page median | 44,547 |
| old css+js | 30,247 |
| new feed page | 32,443 |
| new css+js (entry) | 41,248 |
| new route files | 88 |
| new route file median | 8,917 |
| new route files total | 894,520 |

#### Page set / (88 old routes, 88 new)

- **head: title**: 1 ('Horaires de STIB - Brussels Capital' -> 'Horaires et GTFS de STIB - Brussels Capital')
- **head: description**: 1 ('Horaires de STIB, Brussels Capital (bus, tramway et métro) : horaires de 88 lignes, avec les heures à chaque arrêt.' -> 'Horaires de STIB pour 88 lignes (bus, tramway et métro) à Brussels Capital : quand passe chaque ligne, ses premiers et derniers départs, ses arrêts et le flux GTFS.')
- **mode headings**: 1 (['Métro', 'Tramway', 'Bus', 'Lignes expirées'] -> ['Métro', 'Tramway', 'Bus'])
- **about: only old**: 1 (Horaires valides du 7 déc. 2026 au 3 janv. 2027.)
- **overlaps: only old**: 1 (À jour Belgium National GTFS GTFS.be, Sint-Laureins, Flanders, Belgium3926 lignes, du 7 déc. 2026 au 11 déc. 2027 Organismes dans les deux : le seul de ce flux, 1 sur 7 pour l'autre Tronçons dans les deux : 2 347 sur 2 568 pour ce flux (91 %), 2 352 sur 2 529 pour l'autre (93 %) Arrêts dans les deux)
- **overlaps: only new**: 3 (Organismes dans les deux : le seul de ce flux, 1 sur 7 pour l'autre; Tronçons dans les deux : 2 347 sur 2 568 pour ce flux (91 %), 2 352 sur 2 529 pour l'autre (93 %); Arrêts dans les deux : 1 330 sur 1 369 pour ce flux (97 %), 1 194 sur 1 195 pour l'autre (99 %))
- **footer: only old**: 1 (Généré le 17 déc. 2026 à partir du flux GTFS de l'organisme. Vérifiez auprès de l'organisme avant de partir.)
- **footer: only new**: 1 (Généré à partir du flux GTFS de l'organisme. Vérifiez auprès de l'organisme avant de partir.)
- **route order**: 1 (from #73: ['n04', 'n05', 'n06'] -> ['m5', 'n04', 'n05'])
- **route intro**: 88 (1: "La ligne 1 GARE DE L'OUEST - STOCKEL (métro) relie Veeweyde et Stockel. Horaires : Lundi au mercredi, Jeudi, Vendredi et dimanche et Samedi." -> "La ligne 1 GARE DE L'OUEST - STOCKEL (métro) relie Erasme et Stockel. Horaires : semaine, samedi et dimanche."; 2: 'La ligne 2 SIMONIS - ELISABETH (métro) relie Elisabeth et Simonis. Horaires : Lundi au mercredi, Jeudi, Vendredi et dimanche et Samedi.' -> 'La ligne 2 SIMONIS - ELISABETH (métro) relie Elisabeth et Simonis. Horaires : semaine, samedi et dimanche.'; 5: 'La ligne 5 ERASME - HERRMANN-DEBROUX (métro) relie Erasme et Herrmann-Debroux. Horaires : Lundi au mercredi, Jeudi, Vendredi et dimanche et Samedi.' -> 'La ligne 5 ERASME - HERRMANN-DEBROUX (métro) relie Erasme et Herrmann-Debroux. Horaires : semaine, samedi et dimanche.')
- **route day types**: 80 (1: ['Lundi au mercredi', 'Jeudi', 'Vendredi et dimanche', 'Samedi'] -> ['Semaine', 'Samedi', 'Dimanche']; 2: ['Lundi au mercredi', 'Jeudi', 'Vendredi et dimanche', 'Samedi'] -> ['Semaine', 'Samedi', 'Dimanche']; 5: ['Lundi au mercredi', 'Jeudi', 'Vendredi et dimanche', 'Samedi'] -> ['Semaine', 'Samedi', 'Dimanche'])
- **day line trips**: 9 (2 Samedi: 255 -> 253; 6 Dimanche: 249 -> 248; 6 Samedi: 270 -> 268)
- **day line first/last**: 1 (2 Samedi: 05:15-00:24 -> 05:18-00:24)
- **stops: only new**: 9 (5: Montgomery; 5: Joséphine-Charlotte; 5: Gribaumont)

#### Page set /nl/ (88 old routes, 88 new)

- **head: title**: 1 ('MIVB: dienstregeling - Brussels Capital' -> 'MIVB: dienstregeling en GTFS - Brussels Capital')
- **head: description**: 1 ('MIVB, Brussels Capital (bus, sneltram en metro): dienstregeling van 88 lijnen, met de tijden bij elke halte.' -> 'MIVB: dienstregeling van 88 lijnen (bus, sneltram en metro) in Brussels Capital: wanneer elke lijn rijdt, de eerste en laatste rit, de haltes en de GTFS-feed.')
- **mode headings**: 1 (['Metro', 'Sneltram', 'Bus', 'Verlopen'] -> ['Metro', 'Sneltram', 'Bus'])
- **about: only old**: 1 (Dienstregeling geldig van 7 dec 2026 tot 3 jan 2027.)
- **overlaps: only old**: 1 (Actueel Belgium National GTFS GTFS.be, Sint-Laureins, Flanders, Belgium3926 lijnen, 7 dec 2026 tot 11 dec 2027 Vervoerders in beide: de enige van deze feed, 1 van de 7 van de andere Trajecten in beide: 2.347 van de 2.568 van deze feed (91%), 2.352 van de 2.529 van de andere (93%) Haltes in beide: 1.)
- **overlaps: only new**: 3 (Vervoerders in beide: de enige van deze feed, 1 van de 7 van de andere; Trajecten in beide: 2.347 van de 2.568 van deze feed (91%), 2.352 van de 2.529 van de andere (93%); Haltes in beide: 1.330 van de 1.369 van deze feed (97%), 1.194 van de 1.195 van de andere (99%))
- **footer: only old**: 1 (Gemaakt op 17 dec 2026 uit de GTFS-feed van de vervoerder. Controleer bij de vervoerder voordat u reist.)
- **footer: only new**: 1 (Gemaakt uit de GTFS-feed van de vervoerder. Controleer bij de vervoerder voordat u reist.)
- **route order**: 1 (from #73: ['n04', 'n05', 'n06'] -> ['m5', 'n04', 'n05'])
- **route intro**: 88 (1: 'Lijn 1 WESTSTATION - STOKKEL (metro) rijdt tussen Veeweide en Stokkel, met dienstregelingen voor Maandag tot woensdag, Donderdag, Vrijdag en zondag en Zaterdag.' -> 'Lijn 1 WESTSTATION - STOKKEL (metro) rijdt tussen Erasmus en Stokkel, met dienstregelingen voor werkdagen, zaterdag en zondag.'; 2: 'Lijn 2 SIMONIS - ELISABETH (metro) rijdt tussen Elisabeth en Simonis, met dienstregelingen voor Maandag tot woensdag, Donderdag, Vrijdag en zondag en Zaterdag.' -> 'Lijn 2 SIMONIS - ELISABETH (metro) rijdt tussen Elisabeth en Simonis, met dienstregelingen voor werkdagen, zaterdag en zondag.'; 5: 'Lijn 5 ERASMUS - HERRMANN-DEBROUX (metro) rijdt tussen Erasmus en Herrmann-Debroux, met dienstregelingen voor Maandag tot woensdag, Donderdag, Vrijdag en zondag en Zaterdag.' -> 'Lijn 5 ERASMUS - HERRMANN-DEBROUX (metro) rijdt tussen Erasmus en Herrmann-Debroux, met dienstregelingen voor werkdag)
- **route day types**: 80 (1: ['Maandag tot woensdag', 'Donderdag', 'Vrijdag en zondag', 'Zaterdag'] -> ['Werkdagen', 'Zaterdag', 'Zondag']; 2: ['Maandag tot woensdag', 'Donderdag', 'Vrijdag en zondag', 'Zaterdag'] -> ['Werkdagen', 'Zaterdag', 'Zondag']; 5: ['Maandag tot woensdag', 'Donderdag', 'Vrijdag en zondag', 'Zaterdag'] -> ['Werkdagen', 'Zaterdag', 'Zondag'])
- **day line trips**: 9 (2 Zaterdag: 255 -> 253; 6 Zondag: 249 -> 248; 6 Zaterdag: 270 -> 268)
- **day line first/last**: 1 (2 Zaterdag: 05:15-00:24 -> 05:18-00:24)
- **stops: only new**: 9 (5: Montgomery; 5: Joséphine-Charlotte; 5: Gribaumont)

### f-e910f592f4 (tokyo-metropolitan-bureau-of-transportation-toei-train), old pages on 2026-12-01

| Page weight, gzip bytes | |
|---|---:|
| old index | 6,255 |
| old route pages | 6 |
| old route pages total | 278,348 |
| old route page median | 54,312 |
| old css+js | 30,247 |
| new feed page | 10,552 |
| new css+js (entry) | 41,248 |
| new route files | 6 |
| new route file median | 13,476 |
| new route files total | 68,547 |

#### Page set / (6 old routes, 6 new)

- **head: title**: 1 ('東京都交通局の時刻表 - Tokyo' -> '東京都交通局の時刻表とGTFS - Tokyo')
- **head: description**: 1 ('東京都交通局, Tokyoのライトレール、地下鉄、鉄道時刻表：6路線の各停留所の時刻。' -> 'Tokyoの東京都交通局のライトレール、地下鉄、鉄道6路線の時刻表：各路線の運行日、始発と終発、停留所、GTFSフィード。')
- **about: only old**: 1 (時刻表は2026年11月21日～2027年12月31日有効です。)
- **overlaps: only old**: 1 (最新 jr-gtfs Japan175855路線, 2026年11月20日～2027年2月28日 両方にある事業者：このフィードの唯一の事業者、相手の129件中1件 両方にある区間：このフィードの288件中9件（3%）、相手の14件中9件（64%） 両方にある停留所：このフィードの147件中11件（7%）、相手の13件中10件（76%）)
- **overlaps: only new**: 3 (両方にある事業者：このフィードの唯一の事業者、相手の129件中1件; 両方にある区間：このフィードの288件中9件（3%）、相手の14件中9件（64%）; 両方にある停留所：このフィードの147件中11件（7%）、相手の13件中10件（76%）)
- **footer: only old**: 1 (2026年12月1日に事業者のGTFSフィードから生成しました。ご利用前に事業者にご確認ください。)
- **footer: only new**: 1 (事業者のGTFSフィードから生成しました。ご利用前に事業者にご確認ください。)

#### Page set /en/ (6 old routes, 6 new)

- **head: title**: 1 ('Tokyo Metropolitan Bureau of Transportation schedules and timetables' -> 'Tokyo Metropolitan Bureau of Transportation schedules, timetables and GTFS')
- **head: description**: 1 ('Light rail, subway, and train schedules for Tokyo Metropolitan Bureau of Transportation: timetables for 6 routes, with times at each stop.' -> 'Tokyo Metropolitan Bureau of Transportation schedules for 6 light rail, subway, and train routes: when each route runs, its first and last trips, its stops)
- **about: only old**: 1 (Timetables valid from Nov 21, 2026 to Dec 31, 2027.)
- **overlaps: only old**: 1 (Current jr-gtfs Japan175855 routes, Nov 20, 2026 to Feb 28, 2027 Agencies in both: this feed's only one, 1 of its 129 Segments in both: 9 of this feed's 288 (3%), 9 of its 14 (64%) Stops in both: 11 of this feed's 147 (7%), 10 of its 13 (76%))
- **overlaps: only new**: 3 (Agencies in both: this feed's only one, 1 of its 129; Segments in both: 9 of this feed's 288 (3%), 9 of its 14 (64%); Stops in both: 11 of this feed's 147 (7%), 10 of its 13 (76%))
- **footer: only old**: 1 (Generated Dec 1, 2026 from the agency's GTFS feed. Check with the agency before you travel.)
- **footer: only new**: 1 (Generated from the agency's GTFS feed. Check with the agency before you travel.)
