"""The Zoning Atlas page (/atlas, issue 298, step 4): tiles from 177 real South
Perry parcels (capacity.py's own output) load as the map pans; the totals on
the page match index.json; a lot's card shows the same numbers capacity.py
worked out; address search finds the lot; it works on phones, in dark mode,
and before the first monthly run has written any data."""
import json, os, re, shutil, sys
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO, HERE
_wire = wire


def wire(page, site_dir, *args, simple=False, **kw):   # most tests drive every part of the card, so they open Advanced (issue 363)
    _wire(page, site_dir, *args, **kw)
    if not simple:
        page.add_init_script("try { localStorage.setItem('pfMode', 'adv') } catch (e) {}")


sys.path.insert(0, REPO)
import capacity as cap  # noqa: E402
import zoning_rules as zr  # noqa: E402
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# capacity.py on the South Perry fixture, written as the monthly run writes it.
F = json.load(open(os.path.join(HERE, "fixtures", "capacity-south-perry.json")))
ox, oy = cap.to_m(*F["origin"])
def dec(a):
    pts = [(a[0], a[1])]
    for i in range(2, len(a), 2):
        pts.append((pts[-1][0] + a[i], pts[-1][1] + a[i + 1]))
    return [(ox + x, oy + y) for x, y in pts]
parcels = [{"id": p[0], "addr": p[1], "ring": dec(p[3])} for p in F["parcels"]]
zones = [{"label": p[2], "center": "NC" if p[2].startswith("CC") else "", "rings": [cap.ccw(dec(p[3]))]} for p in F["parcels"]]
H = cap.load_heights(os.path.join(HERE, "fixtures", "building-heights-south-perry.json"))   # the 2022 lidar (step 5)
blds = [{"ring": dec(b), "h": H.get(cap.building_key(dec(b)))} for b in F["buildings"]]
recs = {r["id"]: r for r in cap.compute(parcels, zones, blds, [], zr.load())}

site, _ = make_site(with_facts=False)
shutil.copy(os.path.join(REPO, "proforma", "assumptions.json"), os.path.join(site, "proforma", "assumptions.json"))   # the worksheet's Model settings (issue 363)
shutil.copy(os.path.join(REPO, "proforma", "cost-evidence.json"), os.path.join(site, "proforma", "cost-evidence.json"))   # public cost figures (issue 324, step 5)
for f in ("atlas.html", "atlas.js", "atlas.css", "proforma.js", "proforma.css"):
    shutil.copy(os.path.join(REPO, f), site)
shutil.copy(os.path.join(HERE, "fixtures", "benefits-rent.json"), os.path.join(site, "data", "benefits.json"))   # Zillow rents, for rent growth
# market.py's weekly rates and monthly Zillow file, and layers.py's impact fee areas and ZIP codes (made up, around the test lots).
json.dump({"sofr": 0.0418, "sofrOn": "2026-12-10", "t10": 0.0412, "t10On": "2026-12-09"}, open(os.path.join(site, "data", "rates.json"), "w"))
json.dump({"zip": {"99203": {"rent": 1600, "condo": 300000, "value": 400000}}, "city": {"rent": 1400, "condo": 250000, "value": 400000},
           "month": {"rent": "2026-10", "condo": "2026-10", "value": "2026-10"}, "newHome": {"price": 463972, "month": "2026-09"}},
          open(os.path.join(site, "data", "market.json"), "w"))
shutil.copy(os.path.join(HERE, "fixtures", "uw-rents.json"), os.path.join(site, "data", "uw-rents.json"))   # uw_rents.py: rents by bedroom (issue 336)
for f in ("sales.json", "buyers.json"):   # sales.py: county sales nearby, the mortgage rate, and incomes (issue 336, step 3)
    shutil.copy(os.path.join(HERE, "fixtures", f), os.path.join(site, "data", f))
import evidence  # noqa: E402  evidence.py: every market figure with its status, built from the same fixtures (issue 336)
json.dump(evidence.build(None, {k: os.path.join(HERE, "fixtures", f) for k, f in (("uw", "uw-rents.json"), ("sales", "sales.json"), ("buyers", "buyers.json"), ("forecast", "forecast.json"))} | {"performance": os.path.join(HERE, "fixtures", "no-performance.json")}),   # untuned: not the live backtest
          open(os.path.join(site, "data", "evidence.json"), "w"))
# performance.py's submarkets: homes coming and households by ZIP (issue 329, 5b; made up).
json.dump({"submarkets": {"99203": {"pipelineHomes": 60, "renters": 2160, "households": 8842}}}, open(os.path.join(site, "data", "performance.json"), "w"))
_box = lambda x0, y0, x1, y1, props: {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}}
json.dump({"type": "FeatureCollection", "features": [_box(-117.45, 47.60, -117.30, 47.655, {"area": "South"})]}, open(os.path.join(site, "layers", "impact-fees.geojson"), "w"))
json.dump({"type": "FeatureCollection", "features": [_box(-117.45, 47.60, -117.30, 47.655, {"zip": "99203"})]}, open(os.path.join(site, "layers", "zips.geojson"), "w"))
json.dump({"type": "FeatureCollection", "features": [_box(-117.45, 47.60, -117.30, 47.655, {"geoid": "53063003100", "name": "Census tract 31",   # layers.py: cars (issue 336)
           "carsRent": [80, 715, 378, 27, 19, 0], "carsRentMoe": [72, 335, 177, 40, 30, 19], "carsOwn": [0, 208, 455, 248, 57, 48], "carsOwnMoe": [19, 90, 120, 100, 40, 35],
           "bedsRent": [130, 470, 410, 90, 20, 0], "bedsRentMoe": [60, 140, 130, 50, 20, 15]})]},   # renter homes by bedrooms (issue 329, 5b; made up)
          open(os.path.join(site, "layers", "tracts.geojson"), "w"))
# Issue 320, step F: buildings standing today get a rough floor area from footprints and lidar heights.
built = [r for r in recs.values() if r.get("bldgSqFt")]
check(len(built) > 50 and all(r["bldgSqFt"] >= 200 for r in built), f"lots with buildings get a floor area: {len(built)}")
check(cap.building_now("Vacant Land", [(100, 6)], None) == {} and cap.building_now("Single Unit", [(100, 6.6)], {"price": 1, "year": 2020})["bldgSqFt"] == round(200 * cap.SQFT, -1),
      "vacant land has no building; two floors of 100 m² is about 2,150 sq. ft.")
check(cap.building_now("Two-to-Four Unit", [(250, 6.6)], None)["bldgHomes"] == 4 and cap.building_now("Retail", [(250, 3.3)], None)["bldgHomes"] == 0, "homes follow the assessor's use")
# The earlier tests price Perry and 10th Ave as land, as they were written; one lot has a house on it (made up).
for k in ("b2318", "b2418"):
    for f in ("bldgSqFt", "bldgHomes", "bldgUse"):
        recs[k].pop(f, None)
HOUSE = "b2312"
# functions/scout.js isn't served here; a file stands in for its answer (the county's assessed values).
json.dump({"pid": "x", "found": True, "year": 2027, "total": 262000, "land": 70000, "building": 192000}, open(os.path.join(site, "scout"), "w"))
recs[HOUSE].update(bldgSqFt=1420, bldgHomes=1, bldgUse="Single Unit", salePrice=301000, saleYear=2021)
# lot_site.py's measurements (issue 336, step 5b), made up for the test lot: a sewer main far enough off to need extending.
recs["b2418"].update(groundFallFt=4.2, sidewalkGapFt=0, waterMainFt=30, sewerMainFt=200)
index = cap.write_tiles(list(recs.values()), os.path.join(site, "data", "capacity"), None, blds)
t = index["totals"]

r = recs["b2418"]                       # 1503 E 10th Ave, R1
c = r["ring"][0]
LOT = f"/atlas.html?lot=b2418&ll={c[0]},{c[1]}"
READY = "window.atlasMap && atlasMap.loaded() && atlasMap.getSource('lots') && atlasMap.querySourceFeatures('lots').length > 100"

with sync_playwright() as pw:
    b = pw.chromium.launch()
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 860})
        problems = []
        pg.on("pageerror", lambda e: problems.append(f"script error: {e}"))
        pg.on("console", lambda m: problems.append(f"console: {m.text}") if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + LOT)
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector("#card:not([hidden])")
        check(not problems, f"{width}px: {problems}")
        card = pg.inner_text("#card")
        check("1503 E 10Th" not in card and "1503 E 10th" in card, f"{width}px: the address in title case: {card[:80]}")
        want = f"{round(r['floorAreaSqFt'] / 100) * 100:,}"
        check(want in card, f"{width}px: the card's floor area matches capacity.py ({want})")
        check(f"{r['homes'][0]}–{r['homes'][1]} homes" in card, f"{width}px: the card's homes match capacity.py")
        check("40 ft" in card and "front 10, side 5, rear 15 ft" in card and "Up to 65% of the lot" in card, f"{width}px: R1 rules on the card: {card}")
        check("SMC 17C.111.205" in card, f"{width}px: the code section")
        check(f"Tallest building today\tAbout {r['tallTodayFt']} ft" in card or f"About {r['tallTodayFt']} ft (2022 lidar)" in card, f"{width}px: today's tallest building, from lidar")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: scrolls sideways by {over}px")
        check("development atlas" in card.lower() and "beta" in card.lower(), f"{width}px: the Development Atlas, labeled beta")
        # The pro forma (proforma.js, issue 314; tabs from issue 320, step E): Find what pencils, then Test my building.
        pg.wait_for_selector(".pf__tabs [data-tab=f]")
        pg.click(".pf__tabs [data-tab=f]")
        pg.wait_for_selector(".pf__ans")
        fnd = pg.inner_text("#card .pf")
        check("Best fit" in pg.text_content(".pf__ans") and "designs tested" in fnd and "What would change it" in fnd, f"{width}px: Find what pencils: a best fit, how many were tested, and what would change it")
        pg.click(".pf__tabs [data-tab=p]")
        pg.wait_for_selector(".pf__verdict")
        pen = pg.inner_text("#card .pf").lower()
        check(any(w in pg.text_content(".pf__verdict").lower() for w in ("meets the target", "depends on assumptions", "below target", "needs more information", "can’t be built")), f"{width}px: a verdict in one of the five words")
        check(not re.search(r"\$\d+k\b", pen), f"{width}px: dollars spelled out, house style")
        check(pg.locator(".pf__zoning").is_hidden(), f"{width}px: the zoning tab hides")
        s = pg.evaluate("ProForma._state().st")
        fa = r["floorAreaSqFt"]
        for c in pg.locator(".pf__chip").all():   # every type offered fits the lot
            c.click(); pg.wait_for_timeout(50)
            s = pg.evaluate("ProForma._state().st")
            hi = int(pg.get_attribute("input[data-k=units]", "max"))
            check(s["units"] * s["size"] <= fa + 1 and s["floors"] <= r["floors"], f"{width}px: {s['type']} fits: {s['units']} x {s['size']} sq ft, {s['floors']} floors")
            if not pg.locator("input[data-k=units]").is_disabled():
                check(hi * s["size"] <= fa + 1, f"{width}px: {s['type']}: the homes slider stops at what fits ({hi})")
        check(pg.evaluate("ProForma._state().best().every((o) => o.floors <= %d)" % r["floors"]), f"{width}px: the recommendation stays inside zoning")
        rows = {x["month"]: x["rent"] for x in json.load(open(os.path.join(HERE, "fixtures", "benefits-rent.json")))["rentMonthly"]["rows"]}
        last = max(rows)
        five = (rows[last] / rows[f"{int(last[:4]) - 5}{last[4:]}"]) ** 0.2 - 1
        check(abs(pg.evaluate("ProForma._state().model().a.growth") - round(five, 3)) < 1e-9, f"{width}px: rent growth is Zillow's five-year trend ({five:.3f})")
        lt = pg.evaluate("ProForma._state().lot")
        check(lt["tif"] == "South" and lt["tifMapped"] and lt["zip"] == "99203", f"{width}px: the city's impact fee area and the ZIP code from the map layers: {lt}")
        a0 = pg.evaluate("ProForma._state().model().a")
        check(abs(a0["rate"] - (0.0418 + 0.03)) < 1e-9 and abs(a0["perm"] - (0.0412 + 0.0175)) < 1e-9, f"{width}px: this week's loan rates: {a0['rate']}, {a0['perm']}")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: pencil tab scrolls sideways by {over}px")
        # A margin the reader sets stays put and drives the recommendation (his "lock" ask).
        pg.evaluate("document.querySelector('#pf-sl-margin').value = 0.1; document.querySelector('#pf-sl-margin').dispatchEvent(new Event('change'))")
        pg.wait_for_selector(".pf__undo[data-reset=margin]")
        pg.click(".pf__tabs [data-tab=f]")
        pg.wait_for_selector(".pf__ans")
        check("a 10% target" in pg.inner_text(".pf__q") and abs(pg.evaluate("ProForma._state().found().best.scenario.ov.margin") - 0.1) < 1e-9, f"{width}px: the search uses your margin")
        pg.click(".pf__tabs [data-tab=p]")
        pg.locator(".pf__chip").first.click()
        check(abs(pg.evaluate("ProForma._state().model().a.margin") - 0.1) < 1e-9, f"{width}px: your margin stays when the building changes")
        pg.click(".pf__undo[data-reset=margin]")
        # See the math (Your numbers): a typed number is marked as the reader's and can be undone.
        pg.click(".pf__acts [data-tab-go=a]")
        adv = pg.text_content("#card .pf")   # source notes open on request (issue 363), so read the text, shown or not
        check(("ZIP code 99203" in adv) and ("New York Fed" in adv) and ("South" in adv), f"{width}px: Your numbers names the ZIP code, live rates, and fee area")
        pg.fill("#pf-cost", "400")
        pg.press("#pf-cost", "Tab")
        pg.wait_for_selector(".pf__tier--mine")
        check(pg.evaluate("ProForma._state().model().a.cost") == 400, f"{width}px: your building cost is used")
        pg.click("[data-reset=cost]")
        check(pg.locator(".pf__tier--mine").count() == 0, f"{width}px: Undo puts ours back")
        check(not problems, f"{width}px pro forma: {problems}")
        pg.click(".pf__tabs [data-tab=z]")
        if width == 1280:
            tot = pg.inner_text("#totals")
            check(f"{t['modeled']:,} city lots" in tot and f"{t['floorAreaSqFt'] / 1e6:.1f} million sq ft" in tot,
                  f"the totals match index.json: {tot}")
            check(pg.evaluate("atlasMap.querySourceFeatures('today').length") > 200, "today's buildings drawn from the tiles")
            check(pg.evaluate("atlasMap.getLayoutProperty('atlas-today-own', 'visibility')") == "visible", "with lidar heights")
            check(pg.locator("#legend li").count() == 7, "legend: five kinds of zone, buildings today, not estimated")
            # The card closes, and the 2D/3D button flattens the map.
            pg.click(".atlas__close")
            check(pg.locator("#card").is_hidden(), "the card closes")
            check(pg.evaluate("atlasMap.getPitch()") > 40, "desktop starts in 3D")
            pg.click("#tilt")
            pg.wait_for_function("atlasMap.getPitch() < 1")
            check(pg.get_attribute("#tilt", "aria-pressed") == "false", "2D after the button")
            # Show: Today hides the allowed blocks.
            pg.click(".atlas__show label:has(input[value=today])")
            check(pg.evaluate("atlasMap.getLayoutProperty('atlas-blocks', 'visibility')") == "none", "Today hides the blocks")
            pg.click(".atlas__show label:has(input[value=allowed])")
            check(pg.evaluate("atlasMap.getLayoutProperty('atlas-today-own', 'visibility')") == "none", "Allowed hides today's buildings")
            # Clicking a lot on the map opens its card.
            target = recs["b2411"]                 # 907 S Perry, CC1
            mid = [sum(p[0] for p in target["ring"]) / len(target["ring"]), sum(p[1] for p in target["ring"]) / len(target["ring"])]
            pg.evaluate(f"atlasMap.jumpTo({{center: {mid}, zoom: 18}})")
            pg.wait_for_function("atlasMap.loaded()")
            box = pg.locator("#map").bounding_box()
            pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            pg.wait_for_selector("#card:not([hidden])")
            check("907 S Perry St" in pg.inner_text("#card"), "a click on the map opens that lot")
            check("lower near homes next door" in pg.inner_text("#card"), "907 S Perry: the step-down")
            # Search: the city's locator finds an address; its lot opens.
            s = recs["b2418"]
            sx, sy = [sum(p[i] for p in s["ring"]) / len(s["ring"]) for i in (0, 1)]
            pg.route("https://services.spokanegis.org/**", lambda route: route.fulfill(
                status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"},
                body=json.dumps({"candidates": [{"address": "1503 E 10TH AVE", "score": 100, "location": {"x": sx, "y": sy}}]})))
            pg.fill("#q", "1503 E 10th")
            pg.press("#q", "Enter")
            pg.wait_for_function("document.querySelector('#card h2') && document.querySelector('#card h2').textContent.includes('1503')", timeout=20000)
            check("1503 E 10th Ave" in pg.inner_text("#found"), "search says what it found")
            check("lot=b2418" in pg.url, "the address bar holds the lot, to share")
            # Dark mode repaints from tokens with no errors.
            problems.clear()
            pg.evaluate("window.Theme && Theme.set ? Theme.set('dark') : document.documentElement.setAttribute('data-theme','dark'); document.dispatchEvent(new CustomEvent('themechange'))")
            pg.wait_for_timeout(300)
            check(not problems, f"dark mode: {problems}")
        pg.close()

    # Issue 320, step A: the recommendation, "Show it", and the card agree, with the reader's own land price.
    # 817 S Perry St (b2318) is the lot where a $3 million land price left the old pick at 33% while the card fell to 3%.
    # Step E: the search's picks; "Show it" loads exactly the scenario that was scored.
    PICK = """(k) => { document.querySelector('.pf__tabs [data-tab=f]').click(); const r = ProForma._state().found(), o = r && r[k];
      if (!o) return [null, null];
      document.querySelector(`[data-show="${k}"]`).click(); return [o, ProForma._state().model().margin]; }"""
    LOAN = """() => { const m = ProForma._state().model(); return [m.peakLoan, m.a.ltc * m.tdc, m.short, m.rent]; }"""
    for lot_id in ("b2318", "b2418"):
        q = recs[lot_id]["ring"][0]
        pg = b.new_page(viewport={"width": 1280, "height": 860})
        problems = []
        pg.on("pageerror", lambda e: problems.append(str(e)))
        wire(pg, site)
        pg.goto(SITE + f"/atlas.html?lot={lot_id}&ll={q[0]},{q[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.wait_for_selector(".pf__verdict")
        opts = pg.evaluate("ProForma._state().best()")
        conds = [bool(o["cond"]) for o in opts if not o["short"]]   # options that can't park what's asked come last (step C)
        check(conds == sorted(conds), f"{lot_id}: options we can price come before condos and tax credits: {conds}")
        check(not opts[0]["cond"] or all(conds), f"{lot_id}: never recommends an unpriced condo over a priced option")
        for i in ("best", "runner", "other", "cond"):   # every pick's score is what "Show it" then shows
            o, shown = pg.evaluate(PICK, i)
            if o is None:
                continue
            check(abs(o["margin"] - shown) < 1e-9, f"{lot_id}: option {i} ({o['id']} {o['tenure']} {o['prog']}) ranks at {o['margin']:.4f}, shows {shown:.4f}")
            peak, cap_, short, rent = pg.evaluate(LOAN)
            check(peak <= cap_ + 1, f"{lot_id}: option {i}: the loan ({peak:,.0f}) stays within its share of cost ({cap_:,.0f})")
            check(short >= 0, f"{lot_id}: option {i}: any debt left after sales is paid")
            if not rent:   # a sale project pays the construction rate until sales repay the loan; the long-term rate plays no part
                m1 = pg.evaluate("(() => { const S = ProForma._state(); S.st.ov.perm = 0.001; const a = S.model().margin; S.st.ov.perm = 0.2; const b = S.model().margin; delete S.st.ov.perm; return [a, b]; })()")
                check(abs(m1[0] - m1[1]) < 1e-12, f"{lot_id}: a sale ignores the long-term rate: {m1}")
        if lot_id == "b2318":
            pg.evaluate(PICK, "best")
            before = pg.evaluate("ProForma._state().found().best.margin")
            pg.click(".pf__acts [data-tab-go=a]")
            pg.fill("#pf-land", "3000000")
            pg.press("#pf-land", "Tab")
            pg.wait_for_selector(".pf__tier--mine")
            pg.click(".pf__tabs [data-tab=f]")
            top = pg.evaluate("ProForma._state().found().best")
            # Walk-ups reach 250 homes, so the pick spreads the land over more of them: a smaller drop than before.
            check(top["margin"] < before - 0.03, f"Perry: a $3 million land price lowers the pick ({before:.3f} to {top['margin']:.3f})")
            rec = pg.inner_text(".pf__ans")
            check(f"{top['margin'] * 100:.1f}%" in rec, f"Perry: the pick says {top['margin']:.3f}: {rec[:300]}")
            o, shown = pg.evaluate(PICK, "best")
            check(abs(o["margin"] - shown) < 1e-9, f"Perry: the pick and the card agree at $3 million ({o['margin']:.4f}, {shown:.4f})")
            check(pg.evaluate("ProForma._state().model().a.land") == 3000000, "Perry: your land price stays after Show it")
        check(not problems, f"{lot_id}: {problems}")
        pg.close()

    # Issue 363: Simple by default, under 300 words, every part one tap away; Advanced opens them all and is remembered.
    q = recs["b2318"]["ring"][0]
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        wire(pg, site, simple=True)
        pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=walk]")
        pg.click("[data-ten=rent]")
        words = pg.evaluate("document.querySelector('.pf__tmb').innerText.split(/\\s+/).filter(Boolean).length")
        folds = pg.evaluate("[...document.querySelectorAll('details[data-fold]')].map(d => [d.dataset.fold, d.open, d.querySelector('.pf__fs').textContent.trim()])")
        keys = [f[0] for f in folds]
        check(words < 300, f"{width}px: Simple Test my building is {words} words (under 300)")
        check(not any(f[1] for f in folds) and all(f[2] for f in folds), f"{width}px: every fold starts closed, each with its key figure: {folds}")
        check(all(k in keys for k in ("park", "mix", "build", "site", "ops", "wi", "tl")), f"{width}px: parking, bedrooms, construction, site prep, operating costs, what if, and the timeline are one tap away: {keys}")
        check(pg.locator("#pf-sl-cap").count() == 1 and not pg.is_visible("#pf-sl-cap"), f"{width}px: the cap rate slider waits in a fold")
        pg.click("details[data-fold=build] > summary")
        pg.click(".pf__chip[data-type=walk]")
        check(pg.evaluate("document.querySelector('details[data-fold=build]').open") and not pg.evaluate("document.querySelector('details[data-fold=park]').open"), f"{width}px: a fold the reader opens stays open across a redraw")
        pg.click("[data-view=adv]")
        check(pg.evaluate("[...document.querySelectorAll('details[data-fold]')].every(d => d.open)") and pg.evaluate("localStorage.getItem('pfMode')") == "adv", f"{width}px: Advanced opens every part and is remembered")
        pg.reload()
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        check(pg.get_attribute("[data-view=adv]", "aria-pressed") == "true", f"{width}px: Advanced after a reload")
        pg.click("[data-view=simple]")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: Simple scrolls sideways by {over}px")
        check(not errs, f"{width}px Simple and Advanced: {errs}")
        pg.close()

    # Issue 363, step 3: one worksheet. What moves the answer most, groups folded with counts, Model settings from the register.
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        wire(pg, site, simple=True)   # Simple: the groups start folded
        pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=walk]")
        pg.click("[data-ten=rent]")
        pg.click("[data-tab-go=a]")
        pg.wait_for_selector(".pf__drv")
        drv = pg.locator(".pf__drvl li").count()
        check(1 <= drv <= 4, f"{width}px: the worksheet leads with the {drv} numbers that move profit most")
        folds = pg.evaluate("[...document.querySelectorAll('details.pf__wfold')].map(d => [d.querySelector('.pf__ft').textContent, d.open, d.querySelector('.pf__fs').textContent])")
        check(len(folds) >= 8 and all(f[2] for f in folds) and sum(1 for f in folds if f[1]) <= 2, f"{width}px: groups folded, each with its count: {folds[:4]}")
        pg.wait_for_selector("details[data-fold=w-model-settings]")
        gaps = json.load(open(os.path.join(REPO, "proforma", "assumptions.json")))
        n = sum(1 for x in gaps["rows"] if x.get("gap"))
        check(f"{n} numbers" in pg.text_content("details[data-fold=w-model-settings] summary"), f"{width}px: Model settings lists the {n} numbers no one can change yet")
        src = pg.locator(".pf__srcbtn").first
        check(src.count() == 1 and src.get_attribute("aria-expanded") == "false", f"{width}px: sources are a tag with a Source button")
        pg.locator("details.pf__wfold[open] .pf__srcbtn").first.click()
        check(pg.locator(".pf__srct:not([hidden])").count() == 1, f"{width}px: Source opens its note")
        # Issue 324, step 5: public cost figures beside the estimate, in Building costs, the same as the engine works out.
        pg.evaluate("document.querySelector('details[data-fold=w-building-costs]').open = true")
        pg.wait_for_selector(".pf__cev")
        c = pg.evaluate("ProFormaEngine.costCheck(ProForma._state().model(), null, '2026-12-15')")   # no file: nothing shown, nothing thrown
        ce = pg.evaluate("fetch('/proforma/cost-evidence.json').then(r => r.json()).then(j => { const S = ProForma._state(), c = ProFormaEngine.costCheck(S.model(), j, S.snap.today); return { allin: Math.round(c.allin), n: c.rows.length, nb: c.rows.filter((r) => r.basis === 'building').length, lo: Math.round(c.lo), hi: Math.round(c.hi), says: c.says, est: !!c.est, bld: Math.round(c.building), mat: (c.materials.change * 100).toFixed(1) + '%' }; })")
        txt = pg.text_content(".pf__cev")
        check(c is None and ce["n"] >= 3 and f"${ce['allin']:,}" in txt and f"${ce['lo']:,}–{ce['hi']:,}" in txt and pg.locator(".pf__ce").count() == (ce["n"] - ce["nb"] + 2) + (ce["nb"] + ce["est"] + 2) and f"${ce['bld']:,}" in txt and ce["mat"] in txt and "Pasco and Yakima" in txt,
              f"{width}px: cost evidence shows this design's ${ce['allin']:,} beside the public range {ce['lo']}–{ce['hi']} ({ce['says']})")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: cost evidence scrolls sideways by {over}px")
        check(not errs, f"{width}px worksheet: {errs}")
        pg.close()
    # Issue 324, step 7: a stale feed is said once, under the verdict, with its date; fresh, nothing.
    for old_on, want in (("2026-11-18", "loan rates (last updated Nov. 18, 2026)"), (None, None)):
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        wire(pg, site, simple=True)
        on = old_on or date.today().isoformat()
        body = json.dumps({"sofr": 0.0418, "sofrOn": on, "t10": 0.0412, "t10On": on})
        pg.route("**/data/rates.json", lambda route: route.fulfill(status=200, content_type="application/json", body=body))
        pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.click(".pf__tabs [data-tab=p]")
        pg.wait_for_selector(".pf__ans")
        stale = pg.locator(".pf__sec .pf__stale")
        names = stale.first.text_content() if stale.count() else ""
        if want:
            check(stale.count() == 1 and want in names, f"stale rates said once, with the date: {names!r}")
        else:
            check("loan rates" not in names, f"fresh rates aren't called old: {names!r}")
        pg.close()

    # Issue 320, step C: parking. Spaces per home, a sketch, the fee slider, a shortfall with ways to get there, townhome garages.
    q = recs["b2318"]["ring"][0]
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=walk]")
        # The card opens on the pick, which may now carry parking (issue 381, PR B); with none, nothing is drawn.
        has = pg.evaluate("ProForma._state().model().pk.set")
        check(("No parking set" in pg.inner_text(".pk") and pg.locator(".pk__sketch").count() == 0) if not has
              else pg.locator(".pk__sketch").count() == 1, f"{width}px: no parking until the reader or the pick sets some ({has})")
        pg.click(".pf__chip[data-pper='0.75']")
        k = pg.evaluate("ProForma._state().model().pk")
        units = pg.evaluate("ProForma._state().st.units")
        want = -(-units * 3 // 4)
        check(k["want"] == want and f"{units} homes × 0.75 = {want} spaces" in pg.inner_text(".pk"), f"{width}px: {units} × 0.75 = {want}: {k}")
        check(pg.locator(".pk__plan").count() == 1 and pg.locator(".pk__side").count() == 1 and pg.locator(".pk__plan .pk-stall").count() == k["have"], f"{width}px: the plan draws every space, beside a side view")
        # Issue 329: four layouts compared, each as the engine scores it; Show it switches to one.
        rows = pg.locator(".pk__lay tbody tr")
        check(rows.count() == 4 and "four ways to park" in pg.inner_text(".pk").lower(), f"{width}px: four parking layouts compared")
        pg.click(".pk__lay [data-playout='2']")
        check(pg.evaluate("ProForma._state().model().pk.where") == "podium" and pg.locator(".pk__plan .pk-deck").count() == 1, f"{width}px: Show it draws the podium")
        pg.click(".pk .pf__chip[data-pwhere=under]")
        ku = pg.evaluate("ProForma._state().model().pk")
        check(ku["where"] == "under" and (ku["short"] or (ku["levels"] >= 1 and pg.locator(".pk__plan .pk-ramp").count() == 1)), f"{width}px: underground draws its ramp: {ku}")
        pg.click(".pk .pf__chip[data-pwhere=surface]")
        check(pg.locator("#pf-sl-parkFee").count() == 1 and "Parking:" in pg.inner_text(".pf"), f"{width}px: a rental's parking fee slider and its note")
        check(pg.locator(".pf__seg--park").count() >= 1, f"{width}px: parking in the cost bar")
        m0 = pg.evaluate("ProForma._state().model().margin")
        pg.evaluate("document.querySelector('#pf-sl-parkFee').value = 150; document.querySelector('#pf-sl-parkFee').dispatchEvent(new Event('change'))")
        check(pg.evaluate("ProForma._state().model().margin") > m0 and pg.locator(".pf__undo[data-reset=parkFee]").count() == 1, f"{width}px: a higher fee raises profit, and can be undone")
        opts = pg.evaluate("ProForma._state().best()")
        check(all(o["scenario"]["park"] for o in opts), f"{width}px: your parking carries to every option")
        o, shown = pg.evaluate(PICK, "best")
        pg.click(".pf__tabs [data-tab=p]")
        check(shown is None or abs(o["margin"] - shown) < 1e-9, f"{width}px: with parking, the pick still shows what it scored")
        # Ask for more than fits: the plan stays, and the card offers ways to get there.
        pg.click(".pf__chip[data-type=walk]")
        pg.click(".pf__chip[data-pper='1.5']")
        pg.click("[data-pmode=count]")
        fit = pg.evaluate("ProForma._state().model().pk.fit")
        pg.fill("#pf-pnum", str(fit + 5))
        pg.press("#pf-pnum", "Tab")
        pg.wait_for_selector(".pk__alts")
        check("5 spaces short" in pg.inner_text(".pk") and "Can’t be built as drawn" in pg.text_content(".pf__verdict"), f"{width}px: 5 short, said plainly")
        check(pg.evaluate("ProForma._state().st.park.count") == fit + 5, f"{width}px: the plan as set is kept")
        pg.click("[data-pfix='0']")
        check(pg.evaluate("ProForma._state().model().pk.short") == 0, f"{width}px: a way to get there fits")
        # Townhomes: a garage on the ground floor of each home.
        pg.click(".pf__chip[data-type=town]")
        pg.click(".pf__chip[data-pwhere=garage1]")
        tk = pg.evaluate("ProForma._state().model()")
        check(tk["pk"]["where"] == "garage1" and tk["pk"]["have"] == tk["units"] and pg.locator(".pk__alts tbody tr").count() == 4, f"{width}px: townhome garages, and four choices compared")
        check(pg.locator("#pf-sl-parkSale").count() == 1 and "pay for themselves if buyers pay" in pg.inner_text(".pf"), f"{width}px: a sale's garage premium slider and its break-even")
        # Issue 320, step D: rent or sell the same building, with Washington's condo rules; and the verdict's color.
        pg.click(".pf__chip[data-type=walk]")
        pg.click("[data-preset]") if pg.locator("[data-preset]").count() else None
        c = pg.evaluate("ProForma._state().compare()")
        cmp_txt = pg.inner_text(".cmp")
        check(f"{round(c['rent']['margin'] * 100)}%" in cmp_txt and f"{round(c['sell']['margin'] * 100)}%" in cmp_txt, f"{width}px: rent and sell profits match the engine: {cmp_txt[:300]}")
        check(c["sell"]["wa"]["warranty"] in ("insured", "implied") and "Building enclosure" in cmp_txt and "RCW 64.55" in cmp_txt, f"{width}px: the warranty and enclosure rows, with the law cited")
        bu = pg.evaluate("ProForma._state().bounds().units")
        if bu[0] <= 12 and bu[1] >= 13:
            pg.evaluate("(() => { const s = ProForma._state(); s.st.units = 12; s.draw(); })()")
            pg.wait_for_selector("[data-cmpu='13']")
            w12 = pg.evaluate("ProForma._state().compare().sell.wa")
            pg.click("[data-cmpu='13']")
            w13 = pg.evaluate("ProForma._state().compare().sell.wa")
            check(pg.evaluate("ProForma._state().st.units") == 13 and (w12["warranty"] != w13["warranty"] or pg.evaluate("ProForma._state().st.floors") > 4), f"{width}px: 12 vs 13 homes: {w12['warranty']} then {w13['warranty']}")
        m = pg.evaluate("ProForma._state().model()")
        cls = pg.get_attribute(".pf__verdict", "class")
        want_cls = "is-good" if m["margin"] >= m["a"]["margin"] and not (m["pk"] and m["pk"].get("short")) else "is-bad" if m["profit"] < 0 or (m["pk"] and m["pk"].get("short")) else "is-close"
        check(want_cls in cls, f"{width}px: verdict colored {want_cls}: {cls}")
        bg = pg.evaluate("getComputedStyle(document.querySelector('.pf__verdict')).backgroundColor")
        check(bg not in ("rgba(0, 0, 0, 0)", ""), f"{width}px: the verdict box is tinted: {bg}")
        if width == 1280:
            cw = pg.evaluate("document.getElementById('card').getBoundingClientRect().width")
            check(cw >= 540, f"wider card on desktop: {cw}px")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: parking scrolls sideways by {over}px")
        check(not errs, f"{width}px parking: {errs}")
        pg.close()

    # Issue 320, step E: Find what pencils with locks, what if, and pinned designs compared (with a CSV).
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=f]")
        pg.click(".pf__tabs [data-tab=f]")
        pg.wait_for_selector(".pf__ans")
        pg.click("[data-lock=tenure]")
        check("renting only" in pg.inner_text(".pf__q") and pg.evaluate("ProForma._state().found().best.tenure") == "rent", f"{width}px: locking rent holds for the best fit")
        pg.click("[data-lock=tenure]")
        pg.click("[data-lock=tenure]")
        check(pg.evaluate("ProForma._state().locks.tenure") is None, f"{width}px: the lock cycles back to rent or sell")
        if os.environ.get("SHOTS"):
            pg.screenshot(path=f"/tmp/e-find-{width}.png", full_page=False); pg.locator("#card").screenshot(path=f"/tmp/e-findcard-{width}.png")
        pg.click("[data-pin-opt=best]")
        pg.wait_for_selector(".pf__cmp2")
        check(pg.locator(".pf__cmp2 thead th").count() == 2, f"{width}px: one design pinned")
        pg.click(".pf__back [data-tab-go]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.click("[data-view=simple]")   # What if is Simple's; Advanced has the named scenarios (issue 329)
        pg.click("[data-fold=wi] summary")
        pg.wait_for_selector("[data-wi=cost]")
        m0 = pg.evaluate("ProForma._state().model()")
        pg.click("[data-wi=cost]")
        pg.wait_for_selector(".pf__ba")
        check("Costs rise 10%" in pg.text_content(".pf__ba") and "−" in pg.text_content(".pf__ba"), f"{width}px: what if costs rise: before and after")
        if os.environ.get("SHOTS"):
            pg.locator("#card").screenshot(path=f"/tmp/e-testcard-{width}.png")
        pg.click("[data-wi-keep]")
        check(abs(pg.evaluate("ProForma._state().st.ov.cost") - m0["a"]["cost"] * 1.1) < 1e-6, f"{width}px: keep this change sets your building cost")
        pg.click("[data-view=adv]")
        pg.click(".pf__undo[data-reset=cost]")
        best = pg.evaluate("ProForma._state().found().best.id")   # another type than the pinned best (issue 381: the pick can be townhomes here)
        other = next(t for t in pg.eval_on_selector_all(".pf__chip[data-type]", "els => els.map((e) => e.dataset.type)") if t != best)
        pg.click(f".pf__chip[data-type={other}]")
        pg.click("[data-pin]")
        pg.wait_for_selector(".pf__cmp2")
        check(pg.locator(".pf__cmp2 thead th").count() == 3, f"{width}px: two designs side by side ({best} pinned, then {other})")
        if width == 1280:
            cw = pg.evaluate("document.getElementById('card').getBoundingClientRect().width")
            check(cw >= 900, f"compare opens wide: {cw}px")
            with pg.expect_download() as dl:
                pg.click("[data-csv]")
            rows = open(dl.value.path()).read().strip().splitlines()
            check(len(rows) == 3 and rows[0].startswith('"Design"'), f"the CSV has a header and both designs: {rows[:1]}")
        if os.environ.get("SHOTS"):
            pg.screenshot(path=f"/tmp/e-cmp-{width}.png")
        p0 = pg.evaluate("ProForma._state().pins[0].sc")
        pg.click("[data-load='0']")
        s1 = pg.evaluate("ProForma._state().st")
        check(all(s1[k] == p0[k] for k in ("type", "tenure", "units", "size", "floors")), f"{width}px: Load on the card brings back the first design")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: step E scrolls sideways by {over}px")
        check(not errs, f"{width}px step E: {errs}")
        # Issue 336: homes by bedroom. Rents and vacancy by bedroom from the UW survey, adjusted once for the ZIP code;
        # the building's rent is their average; a mix change shows what it did; the rent needed reaches the target.
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=walk]")
        pg.click(".pf__seg2 [data-ten=rent]")
        pg.wait_for_selector(".pf__mixt")
        st0 = pg.evaluate("ProForma._state().st")
        g = pg.evaluate("(() => { const s = ProForma._state(); return ProFormaEngine.groups(s.st, { snap: s.snap, site: s.lot }); })()")
        check(sum(x["count"] for x in g) == st0["units"], f"{width}px: the mix adds up to the homes: {g}")
        z = pg.evaluate("(() => { const s = ProForma._state(), c = { snap: s.snap, site: s.lot }; return [1, 2].map((b) => (ProFormaEngine.zipRent(c, b) || ProFormaEngine.zipRatio('rent', c, 'county') || { ratio: 1 }).ratio); })()")
        check(g[1]["rent"] == round(1172 * z[0] / 5) * 5 and g[2]["rent"] == round(1389 * z[1] / 5) * 5 and g[1]["src"] == "uw",
              f"{width}px: UW rents, adjusted once for the ZIP code and bedrooms (HUD, issue 381): {g[1]['rent']}, {g[2]['rent']} at {z}")
        mx = pg.text_content(".pf__mix")   # the source notes are folded behind Source; their text is still there
        check("Spokane County apartments average" in mx and "July to Sept. 2026" in mx, f"{width}px: each rent shows its source and quarter")
        pg.click("[data-mixp='2']")   # family-sized: a three-bedroom the survey doesn't cover
        st1 = pg.evaluate("ProForma._state().st")
        m1 = pg.evaluate("ProForma._state().model()")
        g = pg.evaluate("(() => { const s = ProForma._state(); return ProFormaEngine.groups(s.st, { snap: s.snap, site: s.lot }); })()")
        check(st1["mix"][3] > 0 and g[3]["src"] == "proxy" and "estimate" in pg.inner_text(".pf__mix").lower(), f"{width}px: three-bedrooms: an estimate, labeled: {st1['mix']} {g[3]}")
        gross = sum(x["count"] * x["rent"] for x in g); netr = sum(x["count"] * x["rent"] * (1 - x["vac"]) for x in g)
        f = pg.evaluate("(() => { const s = ProForma._state(); return ProFormaEngine.fit(s.st, { snap: s.snap, site: s.lot }); })()") or {"price": 1, "vac": 0}
        rent0, vac0 = round(gross / st1["units"]), round((1 - netr / gross) * 1e4) / 1e4   # the groups', less the demand fit (issue 381)
        check(abs(m1["a"]["rentHome"] - round(rent0 * f["price"] / 5) * 5) < 1e-6 and abs(m1["a"]["vac"] - (vac0 + f["vac"])) < 1e-3,
              f"{width}px: the building's rent and vacancy come from its groups, less its demand fit")
        check(pg.locator(".pf__mixcmp").count() == 1 and "family-sized" in pg.inner_text(".pf__mixcmp thead").lower(), f"{width}px: what the change did, against the mix before")
        need = pg.evaluate("(() => { const s = ProForma._state(), c = { snap: s.snap, site: s.lot }; return ProFormaEngine.rentNeeded(s.st, c, s.model().a.margin); })()")
        if need:
            at = pg.evaluate(f"(() => {{ const s = ProForma._state(), c = {{ snap: s.snap, site: s.lot }}; return ProFormaEngine.evaluate(Object.assign({{}}, s.st, {{ ov: Object.assign({{}}, s.st.ov, {{ rentHome: {need} }}) }}), c).margin; }})()")
            check(at >= m1["a"]["margin"] - 1e-9 and f"${need:,}" in pg.inner_text(".pf__need"), f"{width}px: the rent needed meets the target ({need}: {at})")
        pg.fill("input[data-rentby='1']", "1500"); pg.dispatch_event("input[data-rentby='1']", "change")
        check(pg.evaluate("ProForma._state().st.ov.rentBy")["1"] == 1500 and "yours" in pg.inner_text(".pf__mix").lower(), f"{width}px: a rent you set for one bedroom count")
        pg.click("[data-rentby-reset='1']")
        check(not pg.evaluate("ProForma._state().st.ov.rentBy"), f"{width}px: Undo puts the survey rent back")
        pg.click("[data-bed='0'][data-d='1']")
        check(pg.evaluate("ProForma._state().st.mix")[0] == 1, f"{width}px: one more studio")
        if os.environ.get("SHOTS"):
            pg.locator(".pf__mix").screenshot(path=f"/tmp/mix-{width}.png")
        pg.click(".pf__tabs [data-tab=f]")
        pg.click("[data-show=best]")
        check("mix" not in pg.evaluate("ProForma._state().st"), f"{width}px: Show it loads the design as ranked, without the old mix")
        check(not errs, f"{width}px bedrooms: {errs}")
        # Issue 336, step 2: cars nearby from the tract, parking included or rented separately, spaces per home.
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=walk]")
        pg.click(".pf__seg2 [data-ten=rent]")
        pg.click(".pk .pf__chip[data-pper='0.5']")
        pg.wait_for_selector(".pk__cars")
        cars = pg.evaluate("(() => { const s = ProForma._state(); return ProFormaEngine.cars(s.st, { snap: s.snap, site: s.lot }); })()")
        ct = pg.text_content(".pk__cars")
        check(cars and cars["homes"] == 1219 and f"{cars['perHome']:.1f} cars" in ct and "tract 31" in ct and f"between {cars['lo']} and {cars['hi']}" in ct,
              f"{width}px: renters' cars in this tract, and a range for these homes: {ct[:160]}")
        rows = pg.locator(".pk__steps tbody tr")
        check(rows.count() == 5 and "Spaces per home" in pg.inner_text(".pk__steps thead") and pg.locator(".pk__steps tr.is-mine").count() == 1, f"{width}px: five steps, yours marked")
        pg.click(".pk [data-ppaid='0']")
        check(pg.evaluate("ProForma._state().st.ov.parkFee") == 0 and "Included parking" in pg.inner_text(".pk__say"), f"{width}px: included in the rent: no fee, and what it costs")
        if os.environ.get("SHOTS"):
            pg.locator(".pk").screenshot(path=f"/tmp/park-inc-{width}.png")
        pg.click(".pk [data-ppaid='1']")
        check(pg.evaluate("ProForma._state().model().a.parkFee") > 0 and "pays for itself" in pg.inner_text(".pk__say"), f"{width}px: rented separately: the fee is back")
        m0 = pg.evaluate("ProForma._state().model().margin")
        pg.click(".pk [data-ptake='0.5']")
        check(pg.evaluate("ProForma._state().st.ov.parkTake") == 0.5 and pg.evaluate("ProForma._state().model().margin") < m0, f"{width}px: half the spaces rented earns less")
        if os.environ.get("SHOTS"):
            pg.locator(".pk").screenshot(path=f"/tmp/park-paid-{width}.png")
            pg.locator(".pk__steps").screenshot(path=f"/tmp/park-steps-{width}.png"); pg.locator(".pk__say").screenshot(path=f"/tmp/park-say-{width}.png")
        pg.click(".pk [data-ptake='1']")
        check("parkTake" not in pg.evaluate("ProForma._state().st.ov"), f"{width}px: all rented is the default")
        pg.click(".pk__steps [data-pper='1']")
        check(pg.evaluate("ProForma._state().st.park.per") == 1, f"{width}px: Show it picks a step")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: parking scrolls sideways by {over}px")
        check(not errs, f"{width}px parking: {errs}")
        pg.close()

    # Issue 320, step F: a lot with a house. Never priced as bare land; the reader's offer gets a break-even at once;
    # owning it gives two answers; keeping it takes part of the lot and skips the teardown.
    hq = recs[HOUSE]["ring"][0]
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + f"/atlas.html?lot={HOUSE}&ll={hq[0]},{hq[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=f]")
        pg.click(".pf__tabs [data-tab=f]")
        pg.wait_for_selector(".pf__now")
        now = pg.text_content(".pf__now")
        pg.wait_for_function("document.querySelector('.pf__now') && document.querySelector('.pf__now').textContent.includes('$192,000')")
        now = pg.text_content(".pf__now")
        check("1,420 sq. ft." in now and "A house" in now and "$301,000" in now and "assessed building, 2027" in now, f"{width}px: on the lot now, with SCOUT's building value: {now}")
        m = pg.evaluate("ProForma._state().model()")
        check(m["land"] >= 301000 and m["land"] >= 262000, f"{width}px: the house is never priced as bare land: {m['land']}")
        check(m["clear"] > m["a"]["demo"] > 0 and m["a"]["abate"] > 0, f"{width}px: clearing costs counted: {m['clear']}")
        clr = pg.text_content(".pf__clr")
        check("Tearing down" in clr and "Asbestos" in clr, f"{width}px: clearing costs listed: {clr[:200]}")
        pg.fill("#pf-pay", "250000")
        pg.dispatch_event("#pf-pay", "change")
        be = pg.text_content(".pf__be")
        m2 = pg.evaluate("ProForma._state().model()")
        check(m2["land"] == 250000 and (("$250,000" in be) if m2["maxLand"] > 0 else "free" in be), f"{width}px: the offer gets an answer: {be}")
        pg.click("[data-mode=own]")
        check(pg.evaluate("localStorage.getItem('pfMode')") == "adv", f"{width}px: picking already-own leaves the Simple/Advanced view alone")
        two = pg.text_content(".pf__two")
        mo = pg.evaluate("ProForma._state().model()")
        check("new cash" in two and mo["cash"] and mo["closing"] == 0 and mo["cash"]["margin"] > mo["margin"], f"{width}px: an owner sees two answers: {two[:200]}")
        pg.click("[data-mode=keep]")
        mk = pg.evaluate("ProForma._state().model()")
        lk = pg.evaluate("ProForma._state().lot")
        check(mk["kept"] > 0 and mk["a"]["demo"] == 0 and lk["P"]["lotSqFt"] < lk["base"]["lotSqFt"], f"{width}px: keeping the house: no teardown, less lot, its value counted")
        pg.click("[data-pin-opt=best]")
        pg.wait_for_selector(".pf__cmp2")
        check("keeping the building" in pg.text_content(".pf__cmp2 thead"), f"{width}px: a pinned design remembers the house was kept")
        if os.environ.get("SHOTS"):
            pg.click(".pf__back [data-tab-go]"); pg.click("[data-mode=buy]"); pg.locator("#card").screenshot(path=f"/tmp/f-buy-{width}.png")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: step F scrolls sideways by {over}px")
        check(not errs, f"{width}px step F: {errs}")
        pg.close()

    # Issue 320, step F: retail on the ground floor (907 S Perry, CC1) and townhomes on their own lots or as condos.
    rq = recs["b2411"]["ring"][0]
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + f"/atlas.html?lot=b2411&ll={rq[0]},{rq[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        if pg.locator(".pf__chip[data-type=pod]").count():
            pg.click(".pf__chip[data-type=pod]")
            pg.click("[data-ground=retail]")
            pg.wait_for_selector(".pf__cmpx")
            st = pg.evaluate("ProForma._state().st")
            m = pg.evaluate("ProForma._state().model()")
            txt = pg.text_content(".pf__plat")
            check(st["ground"] == "retail" and m["retail"]["sqft"] > 0 and "Does retail help?" in txt and "Retail on the ground floor" in txt, f"{width}px: retail on the ground floor, compared with homes")
            pg.fill("#pf-g-retailRent", "60")
            pg.dispatch_event("#pf-g-retailRent", "change")
            m2 = pg.evaluate("ProForma._state().model()")
            check(m2["a"]["retailRent"] == 60 and m2["margin"] > m["margin"], f"{width}px: a higher retail rent raises the margin")
            if os.environ.get("SHOTS"):
                pg.locator("#card").screenshot(path=f"/tmp/f-retail-{width}.png")
            pg.click("[data-ground=homes]")
            check(pg.evaluate("ProForma._state().st.ground") == "homes", f"{width}px: back to homes")
        else:
            check(False, "907 S Perry should allow a 5-over-1")
        pg.click(".pf__chip[data-type=town]")
        pg.click("[data-ten=sell]")
        pg.wait_for_selector(".pf__plat")
        txt = pg.text_content(".pf__plat")
        check("On their own lots" in txt and "As condos" in txt and "plat" in txt, f"{width}px: townhome lots or condos: {txt[:160]}")
        pg.click("[data-plat]")
        check(pg.evaluate("ProForma._state().st.plat") == "condo" and pg.evaluate("ProForma._state().model().cond") == "condo", f"{width}px: show condos")
        if os.environ.get("SHOTS"):
            pg.locator("#card").screenshot(path=f"/tmp/f-town-{width}.png")
        # Part 4: tax credits priced from the bond program; Parking 2 People only when the reader ticks the box.
        pg.click(".pf__chip[data-type=pod]")
        pg.click("[data-ten=rent]")
        check(pg.is_visible(".pf__inc") and not pg.is_checked("input[data-inc=p2p]"), f"{width}px: an Incentives section, no Parking 2 People until ticked")
        pg.check("input[data-inc=p2p]")
        st, m = pg.evaluate("ProForma._state().st"), pg.evaluate("ProForma._state().model()")
        check("p2p" in st["prog"].split("+") and m["stax"] == 0 and m["cond"] == "p2p" and m["setAside"] >= m["units"] / 2, f"{width}px: Parking 2 People: no sales tax on the homes, half set aside")
        check("115% of median income" in pg.text_content(".pf__inc"), f"{width}px: the 115% limit is named")
        if not pg.is_disabled("input[data-inc=mfte]"):
            pg.check("input[data-inc=mfte]")
            st, m = pg.evaluate("ProForma._state().st"), pg.evaluate("ProForma._state().model()")
            check(st["prog"] in ("mfte12+p2p", "mfte8+p2p") and "Together" in pg.text_content(".inc__tog") and m["setAside"] <= m["units"], f"{width}px: MFTE and Parking 2 People together ({st['prog']}, {m['setAside']} set aside)")
        pg.check("input[data-inc=lihtc]")
        check(pg.evaluate("ProForma._state().st.prog") == "lihtc" and not pg.is_checked("input[data-inc=p2p]"), f"{width}px: tax credits stand alone")
        m = pg.evaluate("ProForma._state().model()")
        check(m["credits"] > 0 and m["bond"] > 0 and m["a"]["capRent"] > 0, f"{width}px: tax credits with bond costs")
        if m["gap"]:
            check("public money" in pg.text_content(".pf__ans"), f"{width}px: the gap is shown")
        if os.environ.get("SHOTS"):
            pg.locator("#card").screenshot(path=f"/tmp/f-credits-{width}.png")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: part 3 scrolls sideways by {over}px")
        check(not errs, f"{width}px part 3: {errs}")
        pg.close()

    # Issue 320, step B: this week's rates and the city's fee map fail to load; the card still works, and says so.
    # Issue 336, step 3: who could buy it. Nearby sales by kind, the price needed, a buyer's month, the share of
    # households who could pay it, and designs compared, all from the engine.
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + LOT)
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=town]")
        pg.click(".pf__seg2 [data-ten=sell]")
        pg.wait_for_selector(".pf__by")
        by = pg.evaluate("(() => { const s = ProForma._state(); return ProFormaEngine.buyers(s.st, { snap: s.snap, site: s.lot }, { down: 0.1 }); })()")
        txt = pg.inner_text(".pf__by")
        h = by["near"]["house"]
        check(h["n"] >= 100 and h["med"] and f"${h['med']:,}" in txt and by["near"]["new"]["n"] == 1 and by["near"]["condo"]["n"] == 0, f"{width}px: nearby sales by kind: {by['near']}")
        check(by["need"] and f"${by['need']:,}" in txt and f"{round(abs(by['gap']) * 100)}% more" in txt, f"{width}px: the price needed and the gap: {by['need']} {by['gap']}")
        m = pg.evaluate("(() => { const s = ProForma._state(); return ProFormaEngine.evaluate(Object.assign({}, s.st, { ov: Object.assign({}, s.st.ov, { saleHome: %d }) }), { snap: s.snap, site: s.lot }).margin; })()" % by["need"])
        check(m >= pg.evaluate("ProForma._state().model().a.margin") - 1e-9, f"{width}px: at the price needed, the design meets the target ({m})")
        c = by["cost"]
        check("7.23%" in txt and f"${round(c['month']):,}" in txt and f"{round(by['who']['share'] * 100)}%" in txt, f"{width}px: a buyer's month and who could pay it: {round(c['month'])}")
        pg.click("[data-bdown='0.2']")
        txt2 = pg.inner_text(".pf__by")
        check("Mortgage insurance" not in txt2 and "Mortgage insurance" in txt, f"{width}px: 20% down drops mortgage insurance")
        check(pg.locator(".by__cmp tbody tr").count() >= 2 and pg.locator(".by__cmp tr.is-mine").count() == 1, f"{width}px: designs compared, yours marked")
        if os.environ.get("SHOTS"):
            for i, sel in enumerate((".pf__by .by__t", ".by__bar", ".pf__by .by__kv", ".by__cmp")):
                pg.locator(sel).first.screenshot(path=f"/tmp/by{i}-{width}.png")
        pg.click(".pf__seg2 [data-ten=rent]")
        bt = pg.text_content(".pf__by")
        check("Rent needed" in bt and "rent it" in pg.text_content(".pf__by .pf__h").lower(), f"{width}px: a rental shows the rent needed: {bt[:300]}")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: who could buy scrolls sideways by {over}px")
        check(not errs, f"{width}px who could buy: {errs}")
        pg.close()

    # Issue 336, step 4: operating costs line by line (who pays utilities, each line editable) and the permanent loan.
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + LOT)
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=walk]")
        pg.click(".pf__seg2 [data-ten=rent]")
        pg.wait_for_selector(".ops")
        m0 = pg.evaluate("ProForma._state().model()")
        o = m0["ops"]
        txt = pg.text_content("#card .pf")
        check(abs(sum(v for _, v in o["lines"]) - o["total"]) < 1e-6 and f"${round(o['total'] / 100) * 100:,}" in txt and "One year," in txt, f"{width}px: the lines add up to the total shown: {round(o['total'])} {o['lines']} {txt[txt.find('One year'):txt.find('One year') + 200]}")
        wsg = dict(o["lines"])["wsg"]
        pg.click("[data-util=wsg][data-who=tenant]")
        m1 = pg.evaluate("ProForma._state().model()")
        check(abs(m0["ops"]["total"] - m1["ops"]["total"] - wsg) < 1e-6 and m1["margin"] > m0["margin"] and m1["a"]["rentHome"] == m0["a"]["rentHome"], f"{width}px: tenants pay water, sewer, and garbage: that line goes, rent stays")
        pg.click("[data-util=wsg][data-who=owner]")
        check("wsgBy" not in pg.evaluate("ProForma._state().st.ov"), f"{width}px: owner pays is the default")
        r = m0["refi"]
        check(r and abs(r["amount"] - min(r["byValue"], r["byRent"])) < 1 and abs(r["gap"] - max(0, r["balance"] + r["closing"] - r["amount"])) < 1
              and f"${round(r['gap'] / 1000) * 1000:,}" in txt, f"{width}px: the payoff gap, shown: {r and round(r['gap'])}")
        pg.click(".pf__acts [data-tab-go=a]")
        pg.fill("#pf-opMgmt", "10"); pg.dispatch_event("#pf-opMgmt", "change")
        check(abs(pg.evaluate("ProForma._state().st.ov.opMgmt") - 0.1) < 1e-9, f"{width}px: management is editable in See the math")
        pg.fill("#pf-permDscr", "1.1"); pg.dispatch_event("#pf-permDscr", "change")
        check(abs(pg.evaluate("ProForma._state().model().a.permDscr") - 1.1) < 1e-9 and pg.evaluate("ProForma._state().model().refi.byRent") > r["byRent"], f"{width}px: lender coverage is editable, and less coverage lends more")
        if os.environ.get("SHOTS"):
            pg.click(".pf__back [data-tab-go]") if pg.locator(".pf__back [data-tab-go]").count() else None
            pg.click(".pf__tabs [data-tab=p]")
            pg.locator(".ops:not(.bp)").first.screenshot(path=f"/tmp/ops-{width}.png")
            pg.locator(".ops:not(.bp)").nth(1).screenshot(path=f"/tmp/refi-{width}.png")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: operating costs scroll sideways by {over}px")
        check(not errs, f"{width}px operating costs: {errs}")
        pg.close()

    # Issue 336, step 5: construction by part. The answer shows; the parts open on "Show the parts" and stay open.
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + LOT)
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=walk]")
        pg.wait_for_selector(".bp")
        m0 = pg.evaluate("ProForma._state().model()")
        bd = m0["build"]
        say = pg.text_content(".bp .by__say")
        check(bd and abs(sum(l[3] for l in bd["lines"]) - bd["total"]) < 1e-6 and abs(m0["hard"] - bd["total"] - (m0["retail"]["cost"] if m0["retail"] else 0) - (m0["site"]["total"] if m0["site"] else 0)) < 1e-6,
              f"{width}px: the parts add up to the building's cost")
        check(f"${round(bd['total'] / 1000) * 1000:,}" in say and not pg.is_visible(".bp__more table"), f"{width}px: the answer shows, the parts wait: {say}")
        pg.click(".bp__more > summary")
        check(pg.is_visible(".bp__more table") and "Kitchens" in pg.text_content(".bp__more"), f"{width}px: Show the parts opens them")
        pg.click(".pf__chip[data-type=walk]")
        units = pg.evaluate("ProForma._state().st.units")
        check(pg.locator(".bp__more[open]").count() == 1, f"{width}px: the parts stay open when the card redraws")
        pg.click(".pf__acts [data-tab-go=a]")
        pg.fill("#pf-bKitchen", "30000"); pg.dispatch_event("#pf-bKitchen", "change")
        m1 = pg.evaluate("ProForma._state().model()")
        check(abs(m1["build"]["total"] - m0["build"]["total"] - units * 12000) < 1 and m1["margin"] < m0["margin"], f"{width}px: a dearer kitchen, in See the math, raises the cost by one per home")
        pg.fill("#pf-cost", str(round(m0["a"]["cost"] * 1.1))); pg.dispatch_event("#pf-cost", "change")
        m2 = pg.evaluate("ProForma._state().model()")
        check(abs(m2["build"]["total"] / m1["build"]["total"] - round(m0["a"]["cost"] * 1.1) / m0["a"]["cost"]) < 1e-6, f"{width}px: the typical cost a sq. ft. scales every part")
        if os.environ.get("SHOTS"):
            pg.evaluate("ProForma._state().st.ov = {}")
            pg.click(".pf__back [data-tab-go]") if pg.locator(".pf__back [data-tab-go]").count() else None
            pg.click(".pf__tabs [data-tab=p]")
            pg.locator(".bp").first.screenshot(path=f"/tmp/build-{width}.png")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: construction parts scroll sideways by {over}px")
        check(not errs, f"{width}px construction parts: {errs}")
        pg.close()

    # Issue 336, step 5b: getting the lot ready, from the lot's measurements.
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + LOT)
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=walk]")
        pg.wait_for_selector("[data-open=site]")
        m0 = pg.evaluate("ProForma._state().model()")
        sw = m0["site"]
        ids = [l[0] for l in sw["lines"]]
        check(abs(sum(l[1] for l in sw["lines"]) - sw["total"]) < 1e-6 and ids[:5] == ["survey", "grade", "water", "sewer", "sewerExtend"] and "sidewalk" in ids and not sw["missing"],
              f"{width}px: every measured line priced: {ids}")
        box = pg.locator(".bp").nth(1)
        say = box.locator(".by__say").first.text_content()
        check(f"${round(sw['total'] / 1000) * 1000:,}" in say and "depends on how far a main must be extended" in say, f"{width}px: the answer, and what it depends on: {say}")
        box.locator("summary").click()
        txt = box.text_content()
        check("Measured" in txt and "200 ft from the lot" in txt and "None" in txt and "only the city can say" in txt, f"{width}px: measured lines, the sewer's distance, no sidewalk to build")
        check(pg.locator("[data-open=site][open]").count() == 1 and pg.locator("[data-open=parts][open]").count() == 0, f"{width}px: the site parts open on their own")
        pg.click(".pf__acts [data-tab-go=a]")
        pg.fill("#pf-siteExtra", "50000"); pg.dispatch_event("#pf-siteExtra", "change")
        m1 = pg.evaluate("ProForma._state().model()")
        check(abs(m1["site"]["total"] - sw["total"] - 50000) < 1e-6 and m1["margin"] < m0["margin"], f"{width}px: an allowance for other site work, in See the math, costs what it says")
        if os.environ.get("SHOTS"):
            pg.evaluate("ProForma._state().st.ov = {}")
            pg.click(".pf__back [data-tab-go]") if pg.locator(".pf__back [data-tab-go]").count() else None
            pg.click(".pf__tabs [data-tab=p]")
            pg.locator(".bp").nth(1).screenshot(path=f"/tmp/site-{width}.png")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: site work scrolls sideways by {over}px")
        check(not errs, f"{width}px site work: {errs}")
        pg.close()

    # Issue 329: in Advanced, Find what pencils says what the futures test means; Test my building shows what moves it
    # most and the named scenarios; each bar and scenario reproduces when tried; the ranges are the reader's to change.
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        wire(pg, site)
        pg.goto(SITE + LOT)
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=f]")
        pg.click(".pf__tabs [data-tab=f]")
        pg.wait_for_selector(".pf__mlv", timeout=60000)
        v = pg.inner_text(".pf__mlv")
        segs = pg.evaluate("[...document.querySelectorAll('.pf__mlbar i')].reduce((s, i) => s + Number(i.style.flexGrow || i.style.flex.split(' ')[0]), 0)")
        check(v.split(".")[0] in ("A solid bet", "More likely than not", "Possible, but risky", "A stretch", "A long shot", "Doesn’t pencil") and "best bet on this lot" in v and segs == 1000,
              f"{width}px: the futures test, in words, with one bar over 1,000 futures ({v[:60]}; {segs})")
        check("not the odds of getting built" in pg.inner_text(".pf__ml") and pg.locator(".pf__mlt tbody tr").count() >= 2, f"{width}px: a test, not odds; every design tested behind a fold")
        ml = pg.inner_text(".pf__ml")
        check(pg.locator(".pf__dm li").count() >= 2 and "Set aside" in ml, f"{width}px: the demand check, with the design the pick passed over set aside: {ml[:900]}")
        # Step 4: Explore more designs runs in a worker, keeps the quick answer, and Show it loads exactly what it scored.
        best0 = pg.inner_text(".pf__alt .pf__altn") if pg.locator(".pf__alt .pf__altn").count() else ""
        pg.click("[data-explore]")
        pg.wait_for_function("document.querySelector('.pf__ex') && /Tested/.test(document.querySelector('.pf__ex').innerText)", timeout=120000)
        ex = pg.inner_text(".pf__ex")
        check("building layouts" in ex and "priced versions" in ex and ("best explored" in ex.lower() or "None beat" in ex), f"{width}px: Explore more designs reports what it tested ({ex[:160]})")
        check((pg.inner_text(".pf__alt .pf__altn") if pg.locator(".pf__alt .pf__altn").count() else "") == best0, f"{width}px: the quick answer stays as it was")
        go = pg.locator(".pf__ex [data-show]")
        if go.count():
            want = pg.evaluate("(() => { const b = document.querySelector('.pf__ex [data-show]'); return b.closest('tr') ? b.closest('tr').children[2].innerText : document.querySelector('.pf__ex .pf__altv b').innerText; })()")
            go.first.click()
            got = pg.evaluate("(ProForma._state().model().margin * 100).toFixed(1) + '%'")
            check(want.replace("−", "-") == got, f"{width}px: Show it loads the explored design at its margin ({want} vs {got})")
            pg.click(".pf__tabs [data-tab=f]")
            pg.wait_for_selector(".pf__ex")
        pg.click(".pf__tabs [data-tab=p]")
        pg.wait_for_selector(".pf__mv")
        sw = pg.evaluate("(() => { const s = ProForma._state(); return ProFormaEngine.swings(s.st, { snap: s.snap, site: s.lot }).map((x) => Math.min(x.low.margin, x.high.margin)); })()")
        check(pg.locator(".pf__mvx").count() == min(5, len(sw)) and pg.locator("[data-fold=scn] [data-try-ov]").count() == 4 and pg.locator("[data-fold=wi]").count() == 0,
              f"{width}px: what moves it most ({len(sw)} bars) and four scenarios replace What if")
        pg.locator(".pf__mvx").first.click()
        check(abs(pg.evaluate("ProForma._state().model().margin") - sw[0]) < 1e-9, f"{width}px: the biggest bar's bad end reproduces when tried")
        pg.evaluate("ProForma._state().st.ov = {}; ProForma._state().draw()")
        dn = pg.evaluate("(() => { const s = ProForma._state(); return ProFormaEngine.scenario(s.st, { snap: s.snap, site: s.lot }, 'downturn').m.margin; })()")
        pg.locator("[data-fold=scn] [data-try-ov]").first.click()
        check(abs(pg.evaluate("ProForma._state().model().margin") - dn) < 1e-9, f"{width}px: Try it on the downturn reproduces it ({dn:.3f})")
        pg.evaluate("ProForma._state().st.ov = {}; ProForma._state().draw()")
        pg.click(".pf__acts [data-tab-go=a]")
        pg.fill("#pf-rgCostHi", "30"); pg.dispatch_event("#pf-rgCostHi", "change")
        u = pg.evaluate("(() => { const s = ProForma._state(); return ProFormaEngine.unc({ snap: s.snap, site: s.lot }, s.st.ov).ranges.cost; })()")
        check(u == [-0.1, 0.3], f"{width}px: the reader's own range is used ({u})")
        pg.evaluate("ProForma._state().st.ov = {}")
        pg.click(".pf__back [data-tab-go]")
        pg.click("[data-view=simple]")
        check(pg.locator(".pf__mv, .pf__ml, [data-fold=scn]").count() == 0 and pg.locator("[data-fold=wi]").count() == 1, f"{width}px: Simple keeps What if and none of the new parts")
        pg.click("[data-view=adv]")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1 and not errs, f"{width}px futures: scrolls sideways by {over}px; {errs}")
        pg.close()

    os.remove(os.path.join(site, "data", "rates.json"))
    os.remove(os.path.join(site, "layers", "impact-fees.geojson"))
    pg = b.new_page(viewport={"width": 1280, "height": 860})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    wire(pg, site)
    pg.goto(SITE + LOT)
    pg.wait_for_function(READY, timeout=30000)
    pg.wait_for_selector(".pf__tabs [data-tab=p]")
    pg.click(".pf__tabs [data-tab=p]")
    pg.click(".pf__acts [data-tab-go=a]")
    adv = pg.text_content("#card .pf")   # source notes sit behind each Source button
    check("rates didn’t load" in adv and "estimated from the lot’s location" in adv, f"missing files: the card says so: {adv[:400]}")
    check(pg.evaluate("ProForma._state().model().a.tif") > 0, "missing fee map: the fee is still charged")
    check(not errs, f"missing files: {errs}")
    pg.close()

    # Before the first monthly run: no data yet, so zoning only, and a note.
    shutil.rmtree(os.path.join(site, "data", "capacity"))
    pg = b.new_page(viewport={"width": 1280, "height": 860})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    wire(pg, site)
    pg.goto(SITE + "/atlas.html")
    pg.wait_for_function("window.atlasMap && atlasMap.loaded() && !document.getElementById('hint').hidden")
    check("on their way" in pg.inner_text("#hint"), "no data yet: says so")
    check(pg.locator("#totals").is_hidden(), "no data yet: no totals")
    check(not errs, f"no data yet: {errs}")
    pg.close()
    b.close()

shutil.rmtree(site)
print(f"test_atlas_page: {ok} checks passed")
