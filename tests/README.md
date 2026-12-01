# Tests

Headless-browser and build tests for Spokane in Progress. They serve a copy of
the site to Chrome with the network stubbed out (the map library from the
site's own copy in vendor/, a blank base map, fake geocoders), so they run
anywhere. Each file works in its own temporary copy of the site, so run.py
runs up to four at a time.

```
pip install playwright && python -m playwright install chromium
python3 tests/run.py              # everything
python3 tests/run.py filters      # files whose name contains "filters"
TEST_WORKERS=1 python3 tests/run.py   # one at a time
```

**The data the tests use (#79).** Every test runs on a frozen copy of the data, `tests/fixtures/projects.json`, so a test fails only when code breaks, never because the city's data changed overnight. The exception is `test_real_data.py`, which checks today's `projects.json`. It runs with `python3 tests/run.py --live`, which the Tests workflow runs after each data refresh. When a change adds a field to `projects.json` that the site uses, refresh the copy in the same pull request: run `python3 build.py --offline`, then `cp projects.json tests/fixtures/` and `git checkout projects.json`.

To check for flaky tests: **Actions → Tests → Run workflow**, with "How many full runs" set to 10.

| File | Checks |
| --- | --- |
| `test_filters.py` | Every filter, live counts, pills, Near, map view, old links, phones. Uses made-up zoning/transit/density so every filter shows. |
| `test_stats_interactive.py` | Interactive Stats (#98): hover and tap cards on the bars and density dots (numbers, map links, staying put under the pointer, Escape), the arrow keys, the stage highlighter, sorting and show-all (and the CSV following them), the Homes / Projects switch and `?count=projects`, the phone sheet above the tab bar in light and dark. Phase 2: the pipeline flow (pieces sized by homes or projects, brackets, the ratio title), density against transit (one dot per project, positions, the ½-mile line, keyboard, Enter to the project), the middle-housing waffle (squares per 10 homes or per project, whole-block cards, tap to pin and tap again to close), the highlighter and switch on all three, and nothing spilling at 375, 768 and 1280 in light and dark. |
| `test_housing_target.py` | The monthly report's citywide housing totals, and the Stats page's "Toward the 2046 housing target" section, chart image and CSV (issue #19). |
| `test_real_data.py` | The real `projects.json`: unique ids, counts add up, outlines, project facts. |
| `test_map_layers.py` | The Designations filter, project-page designation lines, the two Stats charts and About's layer sources; and the Layers panel: one shaded layer at a time, grouped outline checkboxes, the address bar (`layer=`, `lines=`), the key and credits, the hover card, satellite, saved map images with a layer legend, shared links, no `layers/` folder, phones (360 and 390 px). |
| `test_layers.py` | `layers.py`'s pure-Python parts: Census margins of error, MFTE terms, class breaks, 2010 populations on 2020 tracts, DNR wildfire ratings and WUI classes, tracing the WUI image into shapes. |
| `test_designations.py` | `designations.py`: historic district, MFTE area, OZ 2.0, QCT, tract, wildfire hazard and WUI tags from the layer files, holes, overlaps, missing or broken files. |
| `test_parcel_facts.py` | `parcel_facts.py` (#88): the County Assessor's property use, land value and last sale; the newest sale; real sales only (no quitclaims, nothing under $1,000); one deal counted once; all parcels or nothing; the first reading kept as "before construction"; 30-day cache; never an owner field; the county down. |
| `test_edits.py`, `test_functions.py`, `test_editor.py` (news, #88) | The "In the news" field: up to three links, newest first, blank slots dropped, bad links and dates refused (build and server); `/api/linkinfo` reads a page's headline, outlet and date and refuses private addresses; the editor's three slots, outlet from the address, the Spokane Rising box, Fill in from link. |
| `test_walk.py` | `walk.py` (#88): the 10-minute walk line from OpenStreetMap: categories from tags (no convenience stores or fast food), ½ mile in a straight line, parks by their nearest edge and from inside, the nearest grocery store, zeros kept, a weekly refresh, the saved copy when Overpass is down, a thin answer refused. |
| `test_site_facts.py` | `site_facts.py` and the outlines in `boundaries.py`, against fake servers. |
| `test_controls.py` | One look for every control: heights, corners, toggles, checkboxes, the focus ring, phones, and the unlinked `styleguide.html`. |
| `test_icons.py` | Icon buttons: labels, icons drawn, sizes, tooltips on hover and keyboard focus, the project bar's Copy link and Report a correction, the Stats chart download menu, phones. |
| `test_finishing.py` | Site icons and manifest, loading placeholders, the 404 page, the no-JavaScript note, printing a project. |
| `test_map_tools.py` | Scale bar, the Whole city button, skip links, and the map by keyboard: [ ] to step through projects, Enter to open, 0 for the whole city, Escape back to the row or map. |
| `test_search.py` | Search (issues #52–#55): permit and parcel numbers, words in any order, E/East and St/Street, District N, the / key; suggestions (groups, arrows, Enter, Escape, an address → Near, a neighborhood, a project); developer and architect filters (`?who=`), links on project pages and `/by/` pages (`names.py`); search misses fading on the map; phones. |
| `test_project_page.py` | The project page: kicker, standfirst, key numbers, spec sections in the #88 order, designation tags and source lines, the permits table, the picture box (Image and Satellite tabs, arrow keys, the satellite map drawn only when open), PDF thumbnails (`pdf_thumbs.py`, offline), the foot, links to a section, print, phones. |
| `test_polish.py` | Whole-site polish (issue #70) at 9 sizes: no iOS zoom on any field on touch screens, no sideways page scroll, touch targets of 24px or more, the phone layout on a sideways Pro Max, the chip row's edge fade, Close's focus ring (keyboard only), the key card at 1000px, even chip rows. |
| `test_news.py` | `news.py` (#15): reading outlets' lists (Google News sitemaps, RSS with full text, the city's releases page), which stories get opened (housing headlines only; never KREM; never letters), robots.txt, the facts kept (no article text), address spellings and ranges, the tiers (our page link, permit numbers and the city's permit link are certain; address or name-plus-street with housing words is strong; everything else waits), crime words and old stories sent to review, the archive pass (The Dirt first, old and image sitemaps skipped), nothing fetched twice, suggestions expiring. |
| `test_plats.py` | `plats.py` (issue #72): which plats count as 2+ unit housing (never single-family subdivisions, lot splits or cottage clusters on their own), preliminary/final pairing, live windows, permits grouping by plat, the Plat line and units without overwriting hand values, plat-only projects, the cache when the city is down. |
| `test_incentives.py` | `incentives.py` and `agendas.py` (issue #72): MFTE contracts and affordable-housing awards matched by address, nearness or name; units filled only when blank; new pre-application projects only when nothing covers them (no building permit nearby, not expired); locator answers cached; the agenda reader on the city's own wording; the hand-kept CSVs in `data/`. |
| `test_speed.py` | Page-load guards (#79): no layout jump while the map page loads (under 0.1 with downloads slowed as on LTE, phones, tablets and wide screens), projects.json asked for once, the basemap server preconnected, the trimmed Literata. |
| `test_degraded.py` | The basemap server down (a plain map stands in, with a note) and no WebGL (the map says so; phones open on the list): the list, search, the stage counts and a project link still work, with no script errors. Reader error reports reach `/oops` once per error. |
| `test_browsers.py` | The site in WebKit (every iPhone browser) and Firefox, at phone, tablet and desktop sizes: no script errors, nothing wider than the screen, the list, a project, Stats, About, the Glossary, a share page and a neighborhood page (#79). Skipped on a computer without those browsers. |
| `test_grouping.py` | How permits group into projects: links chain, and one row of the monthly report is one project (#79). |
| `test_headers.py` | `_headers`: the security headers, and a security policy that lists every outside service the scripts fetch from. `/media/` can't serve the error reports. |
| `test_build_offline.py` | The whole build, offline (`build.py --offline`, no outside requests): it finishes, keeps about as many projects, and passes its publish check; a crashing side step carries the last build's values; the publish check holds back a big drop or broken data; `net.py` retries a busy server and skips one that's down (#79). |
| `test_build_resilience.py` | The build when a city service is down: monthly-report places remembered, last known location kept, projects leaving the map noted. |
| `test_report_status.py` | `report_status.py`: weekly and monthly reports in, due and missing; the reminder issues it opens, closes and leaves closed (GitHub faked). |
| `test_links.py` | Internal links use /stats, /about, /glossary (no .html redirects), old project ids find their project, canonical tags, the sitemap, MapLibre from vendor/, `_headers`. |
| `test_edits.py` | `edits.py`: edits applied on top of the build: later wins, reset, stage moves forward only, a units disagreement noted only when the city's number changes, hide, permit-number fallback, unsafe links refused. |
| `test_functions.py` | The editor's Cloudflare functions in Node: sign-in token checks (forged, expired, wrong account), what Save commits, refused edits, uploads and serving them (fake R2), adding a project. Needs Node. |
| `test_editor.py` | The editor in a browser: pencil only when signed in, form values for every project, what Save sends, errors, Hide, Reset, uploads (shrinking, turning upright, PDFs), build notes, History and Undo, adding a project with a map pin, phones, `/admin/`. |
| `test_dark_mode.py` | Dark mode on the map (#97): a dark base map from the first frame (land, water, roads, colors inside expressions), dark dots, chips, cards, layers and key; Light puts the base map back exactly as shipped; satellite; the project page; Stats redraws without doubled buttons; saved map images and chart downloads stay light; About's stage samples. |
| `test_brand.py` | `brand/brand.json` is the only place colors are typed; `brand.css` and the manifest are current; logos are shapes, not text; text, map-dot and color-blind contrast in light and dark; every page loads `brand.css`; dark mode (#97): a dark device gets dark colors, the Appearance switch saves and beats the device, Auto follows it live, printing and `Theme.light()` stay light. |
| `test_phone_app.py` | Phones (issue #45): the list sheet at peek (about a sixth of the screen), half and full by tapping, arrow keys and real touch drags; the project sheet at half over the map and at full; what goes inert; map padding; the Map and List tabs; the filters page (dialog, focus, Done, live count); the tab bar on Stats, About and Glossary; in the installed app, outside links, edge-swipe Back and picking up where you left off; the one-time Home Screen tip (iPhone Safari, second visit, once); desktop unchanged. SE, iPhone and Pro Max sizes. |
| `test_keycard.py` | Wide screens (issue #65): the one-row nameplate, the key card over the map (open on first visit, folding remembered), map padding beside it, nothing overlapping the map buttons, the in-view count or the list tab, a layer's key in the card, phones unchanged. |
| `test_offline.py` | Offline mode (issue #45): `sw.js` against a real local server (it fetches past request interception). Keeps the app; offline, the map, a project link, Stats, About and Glossary open with a note on how old the projects are; online, new data at once; the editor and uploads never kept. Also the manifest, iPhone tags and launch screens. |
| `test_share_toolkit.py` | `share.js`: share links, copying, downloads, CSV, notices; Copy link and the Stats CSV. |

GitHub runs them on every code push and after every data refresh
(`.github/workflows/tests.yml`). Screenshots land in `tests/.shots/`.
