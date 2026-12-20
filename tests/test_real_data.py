"""Checks the site against the real projects.json and boundaries.geojson the
daily build produced (no made-up values): every project has a unique id,
each filter's counts add up to the whole map, outlines load, project pages
show their site facts, and nothing logs an error."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

data = json.load(open(os.path.join(REPO, "projects.json")))
P = data["projects"]; N = len(P)
ids = [p["id"] for p in P]
dupes = sorted({i for i in ids if ids.count(i) > 1})
check(not dupes, f"duplicate project ids: {dupes}")
for p in P:
    if p.get("homesPerAcre") is not None:
        expect = p["units"] / p["acres"] if p.get("acres") else None
        check(expect and abs(p["homesPerAcre"] - expect) <= 0.01 * expect + 0.1,
              f"{p['name']}: homes per acre {p['homesPerAcre']} doesn't match units/acres {expect}")

# Every project has its page, and the image each page names exists.
import re as _re
for p in P:
    page = os.path.join(REPO, "p", p["id"], "index.html")
    check(os.path.isfile(page), f"page for {p['id']}")
    img = _re.search(r'<meta property="og:image" content="https?://[^/]+(/[^"]+)"', open(page, encoding="utf-8").read()).group(1)
    check(os.path.isfile(os.path.join(REPO, img.lstrip("/"))), f"{p['id']}: image {img} exists")

site, _ = make_site(with_facts=False)
for f in ["projects.json", "boundaries.geojson"]:
    if os.path.exists(os.path.join(REPO, f)):
        shutil.copy(os.path.join(REPO, f), site)
# The project pages and the panel's Full details (issue 164) for today's data.
sys.path.insert(0, REPO)
import pages
pages.write_all(data["projects"], site, SITE, data.get("totals"), data.get("streetViewKey"), (data.get("builtAt") or "")[:10])

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    wire(pg, site)
    # Stats reads a few of the build's data files; serve today's (#79).
    os.makedirs(os.path.join(site, "data"), exist_ok=True)
    # Every data/ file stats.js names, so a new chart's file can't 404 here (#208).
    import re
    stats_files = sorted(set(re.findall(r"data/([a-z0-9-]+\.(?:json|csv))", open(os.path.join(REPO, "stats.js")).read())))
    for f in stats_files:
        if os.path.exists(os.path.join(REPO, "data", f)):
            shutil.copy(os.path.join(REPO, "data", f), os.path.join(site, "data", f))

    pg.goto(f"{SITE}/")
    pg.wait_for_function("typeof map !== 'undefined' && map && map.loaded() && state.list")
    check(pg.evaluate("state.list.length") == N, "every project listed")

    pickers = pg.eval_on_selector_all(".picker", "els => els.map(e => e.dataset.picker)")
    print("filters on the live data:", pickers)
    parts = {"type": ["type"], "size": ["size"], "time": ["filed", "since"], "place": ["district", "hood"],
             "transit": ["transit"], "zone": ["zone"], "density": ["density"]}
    pg.locator("#more-filters").click()   # the filters past type and size are folded
    for pid in pickers:
        if pid not in parts:
            continue
        pg.locator(f'.picker[data-picker="{pid}"] summary').click()
        pg.wait_for_selector(f'.picker[data-picker="{pid}"] .picker__item [data-n]')
        for f in parts[pid]:
            ns = pg.eval_on_selector_all(f'[data-n^="{f}:"]:not([data-n*=":group:"])', "els => els.map(e => +e.textContent)")
            check(sum(ns) == N, f"{f}: counts add to {sum(ns)}, not {N}")
        pg.locator(f'.picker[data-picker="{pid}"] summary').click()

    # A neighborhood outline from the real city shapes.
    hood = next(p["neighborhoodCouncil"] for p in P if p.get("neighborhoodCouncil"))
    pg.evaluate(f"only('hood', slug({json.dumps(hood)})); afterFilterChange('hood')")
    pg.wait_for_timeout(1200)
    check(pg.evaluate("map.querySourceFeatures('areas').length") > 0, f"outline drawn for {hood}")

    # A project page with site facts.
    with_facts = next((p for p in P if p.get("zone") and p.get("transitMiles") is not None), None)
    if with_facts:
        pg.goto(f"{SITE}/?p={with_facts['id']}")
        pg.wait_for_selector("#site .specs")
        quiet = pg.locator("#site .specs").inner_text() + pg.locator("#neighborhood .specs").inner_text()
        check("ZONING" in quiet.upper() and "FREQUENT TRANSIT" in quiet.upper(), "project page shows zoning and transit")
    # Today's data on every page type (#79): one project of each stage,
    # Stats with its charts, About and the Glossary. No script errors.
    for stage in sorted({p["status"] for p in P}):
        p = next(p for p in P if p["status"] == stage)
        pg.goto(f"{SITE}/?p={p['id']}")
        pg.wait_for_selector("#detail:not([hidden])")
        check(p["name"] in pg.locator("#detail").inner_text(), f"{stage}: {p['name']} opens")
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-quarter .chart__tools")
    drawn = pg.eval_on_selector_all("figure.chart:not([hidden])", "els => els.filter(e => e.children.length).length")
    check(drawn >= 13, f"Stats drew {drawn} charts")
    for page in ("about.html", "glossary.html"):
        pg.goto(f"{SITE}/{page}"); pg.wait_for_load_state("networkidle")
    check(not errors, f"console errors: {errors}")
    b.close()

# The data carries the brand's stages (moved here from test_brand.py, #79).
sys.path.insert(0, REPO)
import branding  # noqa: E402
check(data["stages"] == branding.STAGES, "projects.json stages differ from brand/brand.json; the next refresh rebuilds them")
print(f"{ok} checks passed")
