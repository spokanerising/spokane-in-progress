# Spokane in Progress

Tracking Spokane's housing progress: <https://projects.spokanerising.com>

A daily build combines the city's permit records, the city's weekly and monthly
permit reports, the projects you've anchored on city records and your edits from
the site into one file, `projects.json`, which the website reads.

## How it fits together

```
city permit records (read every build) --------+
weekly permit reports (permit-reports/) -------+
data/anchors.json, data/anchors/ (must-show) --+->  build.py  ->  projects.json  ->  the website
data/edits/     (your edits, applied last) ----+
```

- **GitHub** holds everything and runs the build (`.github/workflows/build.yml`) every
  morning around 5 a.m., whenever a permit report is uploaded, and whenever you save an
  edit on the site. The build commits the new data back to the repository.
- **Cloudflare Pages** publishes whatever is on `main`. There's no build step there.
  It also runs the editor's small server functions (`functions/`) and stores uploaded
  photos and PDFs (in an R2 bucket).
- **Tests** run on GitHub after every code change and every data refresh
  (`.github/workflows/tests.yml`), split over four machines at once so a run takes
  a few minutes; a new or changed test also runs 10 times to prove it isn't flaky. A failure marks the commit with a red X, and GitHub
  emails about it. It can't stop Cloudflare from publishing.

## Day to day

- **Edit a project:** sign in at `/admin/` (Cloudflare Access sends a one-time code to
  the editor's email), then use the pencil on any project. Each save is one new file in
  `data/edits/`, applied after everything else, so the daily rebuild never undoes it.
  The city's records can still move a stage forward, never back. History and Undo are
  in the editor. Rules: `edits.py` and `data/edits/README.md`.
- **Add a project:** in the editor, "Start from a permit" lists housing permits from the
  city's reports that aren't on the map. Adding one writes an anchor (`data/anchors/`:
  its permit numbers, so the build always makes it from the city's records) and an edit
  with the rest of what you typed. Every project needs at least one permit number.
- **Upload the weekly permit report:** see `permit-reports/README.md`.
- **Upload a SEPA checklist:** in `/admin/` under SEPA checklists; see `sepa-checklists/README.md`.
- **Upload Accela exports (monthly):** in `/admin/` under Accela exports; see `accela-exports/README.md`.
- **Things to look at:** each build lists them (projects it couldn't place, numbers that
  disagree with the city's, projects that left the map). The editor shows a project's
  own notes; `/admin/` shows the rest. They're also in `data/build-notes.json`.

## Files

| File | What it is |
| --- | --- |
| `build.py` | Reads everything, applies the edits, checks it, writes `projects.json` and the share pages. Python 3, nothing to install. |
| `city_records.py` | The city's permit records (its nightly permit map), read fresh every build. |
| `accela.py` | Accela exports (issue 158): CSVs from the city's permit portal (`accela-exports/`), kept in `data/accela-records.json`. Whole descriptions for the city map's one-line notes, housing the map lacks to /admin/'s To review list, blank homes and descriptions filled. See `accela-exports/README.md`. |
| `sepa.py` | SEPA environmental checklists (issue 156): links each project to the city's checklist from the city's SEPA page, and reads checklists uploaded in `/admin/` (`sepa-checklists/`) for blank homes, stories, floor area and parking. See `sepa-checklists/README.md`. |
| `permit_reports.py` | Reads the weekly permit-report PDFs in `permit-reports/` for unit counts and job values. Needs `pdfplumber`; the GitHub job installs it. |
| `edits.py` | The rules for applying your edits. |
| `site_facts.py`, `boundaries.py` | Zoning, lot size, distance to frequent transit, neighborhood council and council district for each project, for the filters. Cached in `data/`. |
| `zoning_rules.py`, `data/zoning-rules.json` | What the zoning code allows, zone by zone, each number with its code section (issue 298). Hand-edited when the city changes its code; the capacity page will read it. |
| `capacity.py` | The most building zoning allows on every city parcel (issue 298): setbacks, the R1/R2 angled plane, step-downs near R1/R2, coverage, floor area and a range of homes, as blocks to draw in 3D. Runs monthly (`.github/workflows/capacity.yml`, or by hand: `python3 capacity.py`) and writes map tiles to `data/capacity/` (an `index.json` with totals, then one file per zoom-15 tile). |
| `atlas.html`, `atlas.js`, `atlas.css` | The Development Atlas (`/atlas`, issue 298; the Zoning Atlas until Dec. 2026): a 3D map of what zoning allows on every city lot, from `data/capacity/`. Loads only the tiles on screen; buildings today are the county's outlines with lidar heights. |
| `proforma.js`, `proforma.css`, `data/proforma.json` | The Development Atlas pro forma (issue 314, beta): the "Does it pencil?" and "Your numbers" tabs on a lot's card. Every assumption, with its source, is in `data/proforma.json`, kept by hand; the lot's MFTE area and Qualified Census Tract come from `layers/`, its assessed land value from the Atlas tiles (`capacity.py`), and rent growth from Zillow's index in `data/benefits.json`. All the math runs in the browser, in `proforma/engine.js` (issue 320): one engine with no page code, so the card, the recommendation, "Show it", and Undo all use the same numbers. `proforma.js` only draws the card. `tests/test_proforma_engine.py` checks the engine against frozen numbers in `tests/fixtures/proforma-golden.json`. Parking (issue 320, step C): the reader picks spaces per home (or a total) and where cars go; the engine works out what fits on the lot, what it costs and earns (`parking` in `data/proforma.json`), and ways to get there when it doesn't fit. Rent or sell (step D): `compare()` prices the same building both ways, with Washington's condo warranty (RCW 64.90.675) and building-enclosure (RCW 64.55) tests in `waRules()` (`condo` in `data/proforma.json`), and solves for the most a condo could pay for warranty insurance (`quoteCeiling()`). Step E: the card's tabs are Zoning, Find what pencils and Test my building; `search()` tries every type, tenure, program, size, floor count and parking choice the lot allows (with the reader's locks), `pick()` chooses the best fit, a runner-up, something different and an option needing a quote; `stress()` runs the same bad and good tests on each (`stress` in `data/proforma.json`), `verdict()` gives one of four words and `flip()` says what would change it. Readers can pin up to three designs to compare and export them as CSV; Your numbers is now See the math. Step F: Washington sales tax on construction (rate by month, `taxes.sales`) and the real estate excise tax on every sale and on the rental's exit (`reet()`, `taxes.reet`); Spokane's MFTE set-asides in whole homes, its $3,000 fees, and the exemption starting the January after completion (`mfte`). Lots with a building on them (step F): `capacity.py` adds a rough floor area (footprints × lidar floors), homes from the assessor's use, and the last real sale; `building()`, `lotMode()` and `propertyPrice()` in the engine price the whole property (never bare land), add clearing costs, and handle buying it, already owning it (two answers) and keeping the building (`improved` in `data/proforma.json`). The county's map services have no building value or year built, so the card fetches the opened lot's assessed building value from SCOUT through `functions/scout.js` (`/scout?pid=`), falling back to an estimate. Retail on the ground floor (`ground: "retail"`, 5-over-1s and taller in commercial, center and downtown zones; `retail` in `data/proforma.json`) and townhomes on their own lots or as condos (`plat`; `plat` in `data/proforma.json`) are both tried by `search()` and compared on the card. Affordable rents come from the city's limits by bedroom count (`rentLimits`; bedrooms guessed from size by `beds()`). 4% tax credits (`lihtc`) count eligible basis, bond and agency costs and months, a credit price the reader can change, and the public money it would take to break even (`gap`). Parking 2 People (`p2p`) only runs when the reader ticks that the lot was public parking in June 2022: no sales tax on the homes, half at or below the 115%-of-median-income rent. Incentives (issue 363) are their own section of checkboxes: MFTE and Parking 2 People can both apply (program ids `mfte12+p2p`, `mfte8+p2p`); a home that counts for both is counted once, at the lower MFTE rent, so the set-aside is the larger of the two, not their sum. Tax credits stand alone. Test my building opens in Simple view (issue 363): the answer, the main choices and three sliders, with every other part folded into a line that carries its key figure (`fold()`/`foldSec()` in `proforma.js`); Advanced opens them all, and the choice is remembered on the reader's device (`localStorage` `pfMode`). Browser tests open Advanced unless they ask for Simple. See the math is one worksheet: the four numbers that move this design's profit most (each moved 20%, `drivers()`), each group folded with a count of Spokane figures and placeholders, a CSV of every number, and "Model settings", the numbers no reader can change yet, read from `proforma/assumptions.json`. Source notes open from a small Source button. |
| `evidence.py`, `data/evidence.json`, `proforma/register.json` | The housing market model's evidence layer (issue 336). `evidence.py` reads the files the refreshes already saved (UW rents, county sales, buyers, Zillow, the delivery forecast's construction and review months, and the placeholders in `data/proforma.json`) and writes every market figure the Atlas uses, with its source, date, sample size, range, what it can't stand for, and a status: observed, proxy, scenario (our placeholder), or unsupported. It runs at the end of `market.yml`. The engine reads it through `resolveRent()`, `newRatio()` and `buildMonths()`, and readers' own numbers never go in. `newRatio()` is the step from the surveyed older apartments to a new building: Spokane's median gross rent for homes built since 2020 over all homes (Census ACS B25111, fetched by `sales.py --buyers` into `data/buyers.json`, evidence `rent.new`; 1.33 in 2024). It also tests the model on sales it hasn't seen (`validate()`): `sales.py --history` saves every county sale since 2021 to `data/sales-history.json` (not read by the site), and the last 12 months are predicted from the 12 before, reporting typical error, bias, and how often the price falls in the predicted middle half, for older houses and for new homes (plain nearby median vs. times the earlier new-home ratio). `proforma/register.json` (kept by hand) lists the issue's 100 assumptions and whether each is implemented, calibrated, or validated; update it in any PR that changes one. |
| `proforma/assumptions.json`, `tools/sensitivity.py` | Every number in `data/proforma.json`, one row per field (issue 324): what it is, units, kind, the tier the card shows, a status (placeholder, proxy, observed, calibrated, validated, or rule), and the Your numbers field that changes it, the law that sets it, or why it can't be changed yet. `tests/test_assumptions.py` fails on a number with no row; the count a reader can't change may only fall. `python3 tools/sensitivity.py` moves each number 20% down and up on the test designs and ranks them by the swing in profit (`--write` stores rank and swing in the file), which sets the order for finding real sources. |
| `proforma/cost-evidence.json` | Public construction costs to set beside each estimate (issue 324, step 5): the only Spokane-area buildings whose full costs are public (the Housing Finance Commission's yearly cost report) and the Downtown Spokane Partnership's prototypes, each dated, with its basis (all in, or the building alone) and a date it is due for a check. Kept by hand; never an input. `costCheck()` in the engine moves each to today's dollars at the escalation rate in the file and says whether the design is near, below or above the local range; See the math shows it under Building costs. |
| `atlas_health.py` | The Atlas's monthly health check (issue 324, step 7), in `market.yml`: reads the files the pro forma loads through the engine's own `snapshot()`, so "older than usual" means what the card says, adds hand-checked cost figures past their date, and comments on issue 324 when anything is stale or missing. The card names stale figures once, under the verdict (`staleHtml()` in `proforma.js`). |
| `atlas-methods.html`, `atlas-methods.js` | How the Atlas prices a building (`/atlas-methods`, issue 324, step 9), linked from the card's fine print, not a tab: the register's numbers by kind and status (from `proforma/assumptions.json`, with a spreadsheet download), freshness by the card's own rule, how the math is checked (the backtest's score from `data/evidence.json`), and what changed (kept by hand in the HTML). `tests/test_proforma_worksheet.py` is the separate worksheet it describes: Python, written apart from the engine, pricing five buildings that must match to the dollar. |
| `charges.py`, `data/charges.json` | The pro forma's fees and taxes, read from the documents that set them (issue 324, step 3), monthly in `market.yml`: water and sewer connection charges by meter size (the city's General Facilities Charges page) into `hookups`; Spokane's sales tax by quarter (the Dept. of Revenue's rate file, location 3210) into `taxes.sales`; the state's excise tax brackets and Spokane's local rate (DOR's REET page and newest 84-0013 list) into `taxes.reet` and `taxes.reetLocal`; and property tax by the county's tax code areas, from a few city parcels' SCOUT pages in each school district (a city parcel's tax code area follows its school district; `capacity.py` gives each parcel its `sd`) into `levy` and `defaults.tax`. The building permit fee schedule and the impact fees are PDFs that refuse scripts, so their numbers are checked by hand and the city pages that link them are watched; a newer schedule is flagged. Each source is hashed; a clean change is applied, an odd one (a number halving or doubling, a row gone) is held with the last good table kept, and both are listed in `data/charges.json` and as a comment on issue 324. Only the changed blocks of `data/proforma.json` are rewritten. |
| `performance.py`, `data/performance.json` | The Spokane development performance model (issue 336): what actually happens to housing projects here, measured from the city's records. It is a backend model, separate from the pro forma, which is tested against it; no page reads it directly. Step 1: every housing building permit for 2+ homes filed since 2020, grouped into projects (one vote each, the best outcome of its permits, homes from the site's project when it's tracked), with outcomes by filing year and size, and base rates (share built, share dropped) from cohorts at least three years old; plus the site's projects by building type and stage. Runs in the daily build after the delivery forecast; `evidence.py` turns the base rates into `odds.built.small` and `odds.built.large`. Step 2, value after completion: `performance.py --values` (monthly in `market.yml`, since the county answers GitHub) saves five tax years of SCOUT assessed values and the sales for every built project's parcels to `data/performance-parcels.json`; the build reads it and counts a value per home once it has settled (the year before within a fifth) and is plausibly the whole project (at least $20,000 a home). `evidence.py` turns those into `value.built.small` and `value.built.large`. Step 3, submarkets by ZIP code (the areas the pro forma prices by): house sales in the last 12 months, their median, the yearly trend since 2021, new-home and two-to-four-home sales (from `data/sales-history.json`), and homes in the site's pipeline (applied, approved, under construction) against the area's households and renters (Census tracts in `layers/tracts.geojson`). Step 4, the pro forma's backtest: `proforma/backtest.js` (Node, command line only) runs the engine on every project on the site that went ahead (under construction or complete) or stalled, as proposed (its lot taken as empty, its building type and homes; duplexes left out, since the pro forma has none), and `performance.py` reports each group's median margin and verdicts and the chance a project that went ahead outscores one that stalled (0.5 is a coin toss). Each project is scored at the conditions of the month it was proposed (its first permit or milestone; a permit application's filing date) by `proforma/past.js`: that month's loan and mortgage rates (`data/rates-history.json`), rents scaled by Zillow's city rent index then and now, and the county's sales in the 12 months before (2021's for earlier dates). `conditions` counts which projects got them. Building costs and zoning stay today's. `evidence.py` records it as `check.proforma`. Tuning (Anthony's choice, Dec 14): Spokane's building, design and operating costs aren't measured anywhere public, so the backtest finds one factor for each size group (three or four homes and townhomes; five or more) that makes the median project that went ahead break even, scoring without any earlier tuning. `evidence.py` publishes them as `tune.cost.small` and `tune.cost.large` (proxy; unsupported under five projects or when the factor hits the 0.6 to 1.2 limit), and the engine applies them to the default costs, never to a reader's own. Step 7, five separate assessments: `assess()` in the engine gives each design a pass, condition or fail (with the reason) for physical fit, financial return, market support (rent or price needed against the evidence), financing (the cash investors add at payoff, or sales short of the loan) and resilience (the stress test), with evidence confidence beside them; thresholds in `data/proforma.json` "assess". The backtest scores every project on all five at the tuned costs and reports, for each, how often a project that went ahead does better than one that stalled, and where the stalled ones stopped (nearly all at a pre-application meeting). So it runs the same test on building-permit applications too (`backtest.permits`): issued or built against dead applications, 3+ homes. The city's permit map drops a dead permit's location, so `performance.py --values` places those addresses with the city's locator into `data/performance-places.json` (monthly, GitHub only), and the parcel is the Atlas parcel under the point. |
| `market.py`, `.github/workflows/market.yml` | Market figures for the pro forma (issue 314): `data/rates.json` (SOFR from the New York Fed and the 10-year Treasury, every Monday), `data/rates-history.json` (each month's average SOFR, 10-year yield and Freddie Mac 30-year mortgage rate since 2019, for the backtest) and `data/market.json` (Zillow's rents, home values, and condo values by ZIP code in Spokane County, on the 20th). Free, no keys. The pro forma also reads `layers/impact-fees.geojson` and `layers/zips.geojson` (`layers.py`). |
| `lot_site.py` | What a lot needs before building (issue 336, step 5b), measured during the monthly `capacity.py` run: feet of street frontage with no sidewalk on the city's map, distance to the nearest mapped water and sewer mains, the FEMA flood zone, and how far the ground falls across the lot (USGS 3DEP 1-metre ground heights). The Atlas prices these as site work (`site` in `data/proforma.json`). A missing measurement is left out, never counted as zero. |
| `lidar_heights.py` | One height per building from the USGS 2022 lidar (issue 298, step 5) -> `data/building-heights.json`, which `capacity.py` joins to its tiles. Runs once on its own after the first capacity run, or by hand (`.github/workflows/lidar.yml`); needs numpy and laspy, installed only in that workflow. |
| `housing_types.py`, `milestones.py`, `display_tidy.py`, `pipeline_history.py` | Building type, timeline dates, tidier city text, and the daily pipeline count (`data/pipeline-history.csv`). |
| `pages.py`, `cards.py`, `pdf_thumbs.py` | Share pages (`p/`, `n/`, `d/`) and `sitemap.xml`, the share-card pictures, and thumbnails of linked PDFs. |
| `index.html`, `app.js`, `styles.css` | The map and list. |
| `latest.html` + `latest.js` | The Latest page (`/latest`, issue 242): a feed of news stories and city actions, drawn from `data/latest.json`, which `latest.py` writes on every refresh, with an RSS copy at `/data/latest.xml` and a share card (`cards/latest-<hash>.jpg`). Desktop shows a sidebar with the week's wrap-up and the most-covered projects. Signed in, each post has Hide (saved as `latestHidden` on its project). |
| `stats.html` + `stats.js`, `about.html` + `about.js`, `glossary.html` + `glossary.js` | The Stats, About and Glossary pages (served at `/stats`, `/about`, `/glossary`). Glossary text lives in `glossary.json`. |
| `suggest.js`, `functions/suggest.js`, `functions/api/inbox.js`, `admin/readers.js` | Suggest an edit (issue 269): readers send changes and up to 3 photos from a project page; nothing is public until Anthony publishes it from /admin/'s From readers tab. |
| `admin/visitors/index.html`, `admin/visitors.js`, `functions/api/visitors.js` | The Visitors page (/admin/visitors/) and the "visits this week" link in the Editor's header: real readers only, from Cloudflare Web Analytics. Needs the `CF_ANALYTICS_TOKEN` secret in Cloudflare Pages (an API token that can read Account Analytics). |
| `share.js`, `editor.js`, `admin/` | Sharing and downloads; the editor (loaded only when signed in); the editor's page. |
| `functions/` | Cloudflare functions for the editor: sign-in check, saving edits and new projects to GitHub, uploads, and serving uploaded files at `/media/`. |
| `brand/`, `branding.py`, `brand.css`, `stages.js` | Colors, stage colors, stage names (and the two kinds of Stalled), fonts, names and logos, in one place. Every page reads stage words and colors from here. See `brand/README.md`. |
| `vendor/` | MapLibre, the map library, hosted with the site. See `vendor/README.md`. |
| `_headers` | How long browsers may keep each kind of file. |
| `data/` | Everything the build reads and writes besides `projects.json`: anchors, edits, caches, history, build notes. |
| `tests/` | Headless-browser and build tests. See `tests/README.md`. |
| `CLAUDE.md` | How Claude works on the site: rules, commands, where things live. |
| `tools/` | The data refresh and its save step (`refresh.sh`, `save_refresh.sh`), the failure issue (`refresh_alert.py`), the monthly outside-link check (`check_links.py`), the weekly whole-site check (`site_check.py`), the quick code checks (`lint.sh`, `eslint.config.mjs`), the pull-request checks (`check_generated.sh`, `drop_generated.sh`, `merge_pr.sh`), and one-off scripts: the logo and icon drawings, the site card, the build-to-build comparison (`compare_builds.py`). |
| `oops.js`, `functions/oops.js`, `functions/api/errors.js` | Reader error reports (#79): a script error in a reader's browser is sent to `/oops` and kept in the R2 bucket under `_errors/`; `/admin/` lists the last 7 days. The security policy in `_headers` (enforced since Dec. 5, 2026) reports what it blocks there too. |
| `net.py` | Every outside request the build makes: one retry for a busy server, a server that fails twice is skipped for the run, and `--offline` refuses them all. |
| `requirements-build.txt`, `requirements-test.txt` | Exact versions of what the refresh and the tests install. |

## Check your work locally

```
python3 build.py                  # rebuild projects.json and report problems
python3 -m http.server 8000       # then open http://localhost:8000
bash tools/setup.sh               # once: what the tests need
python3 tests/run.py --quick      # ~15 seconds: every page loads with no errors
python3 tests/run.py              # all the tests
```

Locally, `/stats`, `/about` and `/glossary` don't work: Python's server only knows
`stats.html`. Cloudflare serves both, and the site links to the short form.

## Stages

Pre-Application (a pre-application conference held, no permit filed), Applied, Approved,
Under Construction, Complete, Stalled. Names and colors are defined once, in
`brand/brand.json`, and flow into `projects.json`, the filters, the map, the stage bar and
the project pages. After renaming a stage, update any files in
`data/edits/` that use the old name, then run `python3 build.py`, which lists what still
needs fixing.

## Where projects come from

Every project is built from the city's records (issue 186). The trust ladder
(`trust.py`) decides which record's numbers win when they disagree: an issued
building permit over one in plan review, over a contract or plat, over a SEPA
checklist, over a pre-development meeting. Anchors (`anchors.py`) are permit numbers
that must always be a project, however old or oddly filed. Your edits sit on top.

The hand-curated project files (once the Google Sheet's rows) were moved onto anchors
and edits on Dec. 5, 2026; their old page addresses redirect (`data/moved-pages.json`).

- Leave a field empty and that line simply doesn't appear on the project page. No
  placeholders.
- An image only appears when its permission is `granted` or `public-record`.
- Link to the city's or the applicant's copy of a PDF rather than rehosting it.

Every project page ends with a note that it's compiled from public records, which can be
incomplete or out of date (issue 171).

Corrections: spokanerising@gmail.com. Produced by Anthony Gill, writer of Spokane Rising.
