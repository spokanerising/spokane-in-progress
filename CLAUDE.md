# Working on Spokane in Progress (for Claude)

Read this first; it replaces re-reading the repo each session. `README.md` explains the
whole system for people, including what every file does.

## The owner
Anthony Gill (writer of Spokane Rising), not a developer (about 3 out of 10). Write to him
in plain words, briefly, no jargon. Decisions are his; offer a recommendation with each.

## Rules that never bend
- **Ship through pull requests:** branch → PR → checks → merge. **Merging is the push to
  production: ask Anthony and wait for an explicit yes before every merge.** Merge only
  with `tools/merge_pr.sh <n>`, which refuses unless every check passed. Never merge on red.
- **PRs carry code, not data.** Run `tools/drop_generated.sh` before pushing; the
  "No generated files" check enforces it. The daily refresh commits data to `main` itself.
- **Every issue and idea lives in GitHub Issues.** Open one per idea; keep it current as work ships.
- **His edits always win** (`data/edits/`, `edits.py`). The city may move a stage forward,
  never back. Units follow the trust ladder (`trust.py`).
- **Empty fields don't render.** No placeholders, no "not available".
- **Numbers must match everywhere:** header, key card, Stats, chart builder, Latest,
  project and area pages. A test should prove it when you add a number.
- **2+ homes only on the main map.** Houses and ADUs are separate faded layers (issue 123).
- House style: `claude/style-guide.md` in the Project (Economist/FT voice, Oxford comma,
  numbers in bold). Colors only from `brand/brand.json` → `brand.css`; never name a color in code.
- **Navigation is decided, not appended.** Phones have five tabs (Map, List, Latest, Stats,
  More); More holds Atlas, About and Glossary. Any new top-level page needs Claude's
  recommendation to Anthony on where it belongs (a tab, More, or only a link) before it ships.
  The tab bar is copied in every page's HTML and `pages.py` (`TABBAR`): change them all.
- No Node build step and no new dependencies without asking. The site is static files
  on Cloudflare Pages; `build.py` uses only the standard library.

## Commands
```
bash tools/setup.sh                 # once per session: Python packages, Chromium, eslint (~10 s)
bash tools/lint.sh                  # seconds: ruff + eslint no-undef
python3 tests/run.py --quick        # ~15 s: lint + every page loads with no errors (test_smoke.py)
python3 tests/run.py --changed      # lint + smoke + only the tests for files changed on this branch
python3 tests/pick.py [files]       # which tests --changed would run, and why
python3 tests/run.py stats          # test files whose name contains "stats"
python3 tests/run.py                # everything (~7 min locally on 4 cores); GitHub runs this on every PR
python3 build.py --offline          # rebuild from cached data, no network
python3 tools/sections.py app.js    # a big file's table of contents with line ranges; read only the section you need
python3 tools/sections.py app.js layers   # sections whose title contains "layers"
```
Work loop: `--changed` after each edit; open the PR; the full suite on GitHub is the gate.
If you add a number to `data/proforma.json`, give it a row in `proforma/assumptions.json` (`tests/test_assumptions.py`
checks; `python3 tools/sensitivity.py` ranks every number by how much it moves profit;
`python3 tools/flips.py --write` finds which of our own figures change the winning building, ~8 min, run it after adding one).
`python3 tools/replay.py --check` compares today's Atlas picks on 11 frozen lots with the baseline and names changed
winners; a change to the engine that moves a pick needs `--freeze` and the changed winners listed in the PR.
If you add a field to `projects.json` that the site reads, refresh the test copy in the same
PR: `python3 build.py --offline && cp projects.json tests/fixtures/ && git checkout projects.json`.
GitHub splits the full suite over four machines (`run.py --shard`; the slowest files run in halves,
`SPLIT` + `harness.part()`), and runs any new or changed `tests/test_*.py` 10 times with no retries
("flaky check"). Only after changing `tests/harness.py` or `tests/run.py`, run the 10× by hand
(Actions → Tests → Run workflow, 10).

## GitHub from a Claude session
`gh` GraphQL is blocked; use REST: `gh api repos/spokanerising/spokane-in-progress/...`.
Open a PR: push the branch, then `gh api repos/spokanerising/spokane-in-progress/pulls -f title=… -f head=<branch> -f base=main -f body=…`.
The repo is big (data history): clone with `--depth 50` and push with `git -c push.negotiate=true push`.

## Where things live
| Area | Files |
| --- | --- |
| Map, list, filters, panel, search, phone tab bar | `index.html`, `app.js` (5,300 lines: use `tools/sections.py`), `styles.css` |
| Project, area and developer pages (`/p/`, `/n/`, `/d/`, `/by/`) | `pages.py` writes them, `project_facts.py` (the shared renderer, also the map's Full details), `page.js`, `page.css` |
| Stats | `stats.html`, `stats.js`; section 6 "The benefits": `benefits.py` (monthly `--fetch` in `peers.yml`, daily build → `data/benefits.json`); chart builder `/charts/`: `charts/index.html`, `chart-builder.js`, `chartdata.js` (counting engine shared with Stats) |
| Latest (issue 242) | `latest.py` → `data/latest.json` (+ `data/latest.xml` RSS) → `latest.html` + `latest.js` (`/latest`); card in `cards.py`; Hide saves `latestHidden` |
| This month in housing (issue 60) | `month.py`: reads the city's monthly reports (from `permit_reports.py`) → `data/month-reports.json`; daily build → `/month/`, `/month/<YYYY-MM>/` and its `newsletter.html` (Substack takes only headings, text, links, lists and pictures), `data/months.json` (each month's filings and stories, frozen 75 days after it ends), `data/month.json` (the card on Latest); pictures drawn by `cards.py`. `month.css`, `month.js` (Anthony's own words for any heading or paragraph, by `data-edit` key, edited in place with `text-editor.js` and saved to `data/page-text.json`; his note; Copy for Substack). `tests/test_month.py` |
| Public data API (issue 335) | `open_data.py` → `open-data/v1/` (generated by the refresh; allowlisted fields, checked against the site's totals, last good copy kept); CORS only on `/open-data/*` in `_headers`; `tests/test_open_data.py`. Embeds: `embed/` (counter, project card; chart and map drawn by `chart-builder.js` in embed mode; the only frameable pages, own CSP in `_headers`, no style attributes), `tests/test_embeds.py`, `tests/test_embed_charts.py`. Page: `use-the-data.html` + `use-the-data.js` |
| Corrections (issue 443) | `corrections.py` → `data/corrections.json` → `corrections.html` + `corrections.js`; add fixes that touched many projects by hand to `data/corrections-site.json`; edits to a published stage, home count, address, or map point list themselves after two days |
| Fresh data | `lastFiling` (`milestones.py`) → "Last city filing… Quiet for N months" (`project_facts.py` `filing_line()`, `app.js` `filingLine()`, issue 440); "Can you help?" quick checks (`quick_checks()` decides what to ask and `checks_box()` draws the card in `pages.py`; `suggest.js`, `functions/suggest.js`, issue 452); source dates on About (`source_dates()` in `build.py`, `freshness.js`, issue 444) |
| My list and "since you last looked" (issue 445) | `mylist.js` (what's saved, and what changed, in localStorage `sip-list`), `app.js` section "My list" (the switch, stars, places, map rings), Save on project pages: `save_button()` in `pages.py` + `page.js`; `tests/test_my_list.py` |
| Reader suggestions and photos (issue 269) | `suggest.js` (the form; off until `SITE_KEY` is set), `functions/suggest.js` (public `/suggest`, Turnstile, R2 `_inbox/`), `functions/api/inbox.js` + `admin/readers.js` (From readers tab), `readerPhotos` in `edits.py`, strip in `pages.py` |
| Editor | `/admin/` (`admin/index.html`, desktop only), `editor.js` (pencil on the map), `merge-panel.js`, `functions/api/*` (Cloudflare functions: edit, upload, merge, split); Visitors page `admin/visitors/` + `functions/api/visitors.js` (Cloudflare Web Analytics; filter to the live host, since tests and previews report too) |
| The daily build | `build.py` (entry), `city_records.py`, `trust.py`, `anchors.py`, `accela.py`, `sepa.py`, `permit_reports.py`, `houses.py`, `stalls.py`, `finals.py` (finished buildings: SRTC finish dates by permit number → `data/final-dates.json`, homes and stage for projects with added permits, address matches for /admin/), `changes.py`, `news.py`/`news_links.py`/`news_check.py` (a story's home count or stage vs. ours → `data/news-conflicts.json`, for /admin/), `describe_ai.py` |
| Look and brand | `brand/brand.json` → `tools/make_brand.py` → `brand.css` + `stages.js` (stage names and the two kinds of Stalled, for every page: never type a stage name in code; use `Stages.label()` / `branding.STAGE_LABEL`); `theme.js` (dark mode) |
| Phones / offline | `sw.js` (service worker; `OFF = true` is the kill switch), `install.js`, `site.webmanifest` |
| Workflows | `.github/workflows/`: `build.yml` (refresh ~5 a.m. daily and on edits), `tests.yml`, `pr-checks.yml`, `news.yml`, monthly `links.yml`/`layers.yml`/`peers.yml`, `capacity.yml` (checks daily, runs every 28 days), `lidar.yml` (runs once, when the Atlas tiles exist and the heights don't), `roofs.yml` (daily check; redoes roof shapes, `roofs.py` → `data/roofs/`, for tiles whose outlines changed), weekly `site-check.yml` (`tools/site_check.py`: every page, every width, light and dark), `market.yml` (`market.py`: loan rates weekly, Zillow by ZIP monthly; `charges.py` monthly: fees and taxes from the source into `data/proforma.json`, flags on issue 324; `costs.py` monthly: BLS materials index and construction pay → `data/costs.json` (fallback `proforma/cost-evidence.json`); `uw_rents.py` and `sales.py` monthly: UW rents by bedroom, county sales nearby (and since 2021 for holdout tests), buyers' mortgage rate and incomes, for the Atlas pro forma; `home_sizes.py` monthly: new townhomes' sizes and prices a sq. ft. from county parcel pages; then `evidence.py` → `data/evidence.json`, every market figure with its status; register of assumptions in `proforma/register.json`). The development performance model the pro forma is tested against: `performance.py` (daily build) → `data/performance.json`; `performance.py --values` (monthly in `market.yml`) → `data/performance-parcels.json` and `data/performance-places.json`; its backtest runs the engine through `proforma/backtest.js` (Node) and tunes the default costs to projects that went ahead (`tune.cost.*` in evidence); `performance.py --pick` (monthly) scores the card's pick against what was built → `data/performance-pick.json`; `performance.py --lots` (monthly) runs the card's pick on built lots vs. random lots (`proforma/lottest.js`) → `data/performance-lots.json`, the scoreboard for issue 381. Explore more designs: `explore()` in the engine, run by the worker `proforma/explore.js` |

## Project docs (claude.ai Project, not this repo)
`claude/status.md`: what's live, open, and waiting on Anthony. `claude/runbook.md`: what to do
when something breaks. `claude/plan-*.md`: plans for open issues. Shipped plans are summarized
in `claude/archive.md`.
