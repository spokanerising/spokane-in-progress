"""Stats' "The benefits" (section 6, Dec. 2026): benefits.py's math, offline,
and the section on the page: its numbers, charts, downloads and sidebar."""
import json, os, shutil, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import benefits as bf

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

# ---- The math ------------------------------------------------------------------
acs = {
    "2019": {"B25071_001E": 31.0, "B25071_001M": 2.0, "B25004_002E": 1000, "B25004_003E": 200, "B25003_003E": 38800, "B25010_001E": 2.3},
    "2021": {"B25071_001E": 33.1, "B25071_001M": 2.5, "B25004_002E": 1500, "B25004_003E": 500, "B25003_003E": 48000, "B25010_001E": 2.25},
    "2022": {"B25071_001E": -666666666, "B25004_002E": 1500},           # the Census's "no figure"; no renters
}
rows = bf.acs_rows(acs)
check([r["year"] for r in rows] == [2019, 2021], rows)
check(rows[0] == {"year": 2019, "rentShare": 31.0, "rentShareMoe": 2.0, "vacancy": 2.5, "hhSize": 2.3}, rows[0])
check(rows[1]["vacancy"] == 3.0, "for rent / (renters + for rent + rented, not moved in)")
acs["2021"].update({"DP04_0005E": 5.1, "DP04_0005M": 1.4})
check(bf.acs_rows(acs)[1]["vacancy"] == 5.1 and bf.acs_rows(acs)[1]["vacancyMoe"] == 1.4, "the published rate wins when there is one")
del acs["2021"]["DP04_0005E"], acs["2021"]["DP04_0005M"]

text = "RegionID,SizeRank,RegionName,RegionType,StateName,State,Metro,2024-11-30,2024-12-31\n" \
       "1,90,Spokane,city,WA,WA,Spokane,1400.6,\n2,95,Spokane Valley,city,WA,WA,Spokane,1500,1510\n3,9,Spokane,city,MO,MO,x,900,900\n"
check(bf.zori_row(text) == {"2024-11": 1401}, bf.zori_row(text))
zori = {f"2024-{m:02d}": 1000 for m in range(1, 13)} | {f"2025-{m:02d}": 1100 for m in range(1, 13)}
cpi = {k: 100 for k in zori} | {"2025-12": 110, "2026-01": 111}
rent = bf.monthly_rent(zori, cpi)
check(rent["base"] == "2025-12" and rent["rows"][0] == {"month": "2024-01", "rent": 1000, "real": 1100}, rent["rows"][0])
check(bf.monthly_rent({"2025-01": 1}, cpi) is None, "too short: no chart")

census = {"population": {str(y): {"spokane": 220000 + 1000 * (y - 2020)} for y in range(2019, 2026)},
          "permits": {str(y): {"spokane": [100, 0, 0, 900]} for y in range(2019, 2026)}, "populationVintage": 2025}
nb = bf.neighbors(census, acs)
check(nb["from"] == 2020 and nb["hhSize"] == 2.25 and nb["hhSizeYear"] == 2021, nb)
check(nb["rows"][0] == {"year": 2021, "people": 1000, "homes": 1000, "room": 2250}, nb["rows"][0])
check(nb["rows"][-1] == {"year": 2025, "people": 5000, "homes": 5000, "room": 11250}, nb["rows"][-1])
check(bf.neighbors({"population": {"2019": {"spokane": 1}}}, acs) is None, "no 2020 population: none")

# Every home in the city: a block by a stop, a park and a grocery store; one far out; one outside the city.
places = {"points": [[47.6600, -117.4200, "grocery", "Store"], [47.6600, -117.4210, "school", "School"]],
          "parks": [["Park", [[[47.661, -117.421], [47.661, -117.419], [47.662, -117.419], [47.662, -117.421]]]]]}
stops = [bf.walk.xy(47.6605, -117.4205)]
ring = [[bf.walk.xy(lat, lng) for lat, lng in [(47.5, -117.6), (47.5, -117.3), (47.8, -117.3), (47.8, -117.6)]]]
city = bf.everyday_needs([[47.6601, -117.4201, 30], [47.7500, -117.3300, 10], [47.9, -117.42, 999]], places, stops, ring)
check(city == {"bus": 30, "park": 30, "grocery": 30, "school": 30, "all": 30, "homes": 40}, city)

# The build step, from saved files, in a scratch folder.
tmp = tempfile.mkdtemp()
cwd = os.getcwd()
os.chdir(tmp)
os.makedirs("data/benefits"); os.makedirs("data/peers"); os.makedirs("layers")
json.dump({"acs": acs, "zori": zori, "cpiMonthly": cpi, "fetched": "2026-12-10"}, open(bf.RAW, "w"))
bf.save(bf.BLOCKS, {"blocks": [[47.6601, -117.4201, 30], [47.75, -117.33, 10]]}, lines=True)
json.dump(census, open(bf.CENSUS, "w"))
json.dump(places | {"fetched": "2026-12-07"}, open(bf.walk.PLACES_PATH, "w"))
open(bf.STOPS, "w").write("stop_id,stop_name,lat,lng,routes\nA,A,47.6605,-117.4205,1\n")
json.dump({"features": [{"geometry": {"type": "Polygon", "coordinates": [[[-117.6, 47.5], [-117.3, 47.5], [-117.3, 47.8], [-117.6, 47.8]]]}}]}, open(bf.CITY, "w"))
check(bf.write() == [], "no warnings")
out = json.load(open(bf.OUT))
check(out["city"]["homes"] == 40 and out["city"]["all"] == 30 and out["city"]["census"] == 2020, out.get("city"))
check(len(out["rentMonthly"]["rows"]) == 24 and out["neighbors"]["rows"][-1]["room"] == 11250 and len(out["acs"]) == 2, "everything written")
check(json.load(open(bf.BLOCKS))["blocks"][1] == [47.75, -117.33, 10], "blocks, one a line")
os.remove(bf.RAW); os.remove(bf.BLOCKS)
bf.write()
check(set(json.load(open(bf.OUT))) == {"built", "fetched"}, "missing downloads: those parts are left out")
os.chdir(cwd)

# ---- On the Stats page ---------------------------------------------------------
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright
site_dir, _ = make_site()
os.makedirs(os.path.join(site_dir, "data"), exist_ok=True)
page_data = {
    "acs": [{"year": y, "rentShare": 33.0 + (0.3 if y % 2 else 0), "rentShareMoe": 2.5, "vacancy": 3.0 + 0.4 * (y - 2018), "hhSize": 2.2}
            for y in range(2018, 2026) if y != 2020],
    "rentMonthly": {"base": "2025-12", "rows": [{"month": f"{2023 + i // 12}-{i % 12 + 1:02d}", "rent": 1300, "real": 1500 - 5 * max(0, i - 10)} for i in range(36)]},
    "neighbors": {"from": 2020, "hhSize": 2.2, "hhSizeYear": 2025, "vintage": 2025,
                  "rows": [{"year": y, "people": 1000 * (y - 2020), "homes": 1000 * (y - 2020), "room": 2200 * (y - 2020)} for y in range(2021, 2026)]},
    "city": {"homes": 100000, "bus": 40000, "park": 60000, "grocery": 30000, "school": 50000, "all": 10000, "census": 2020},
}
json.dump(page_data, open(os.path.join(site_dir, "data", "benefits.json"), "w"))
peers = json.load(open(os.path.join(REPO, "data", "peer-permits.json")))
peers["rent"] = {"base": 2025, "rows": [{"year": y, "u1": 100, "u2plus": 500, "rent": 1000, "moe": 30, "real": r}
                                         for y, r in [(2021, 1000), (2022, 1100), (2023, 1200), (2024, 1210), (2025, 1212)]]}
json.dump(peers, open(os.path.join(site_dir, "data", "peer-permits.json"), "w"))

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900}); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site_dir)
    pg.route(f"{SITE}/data/page-text.json*", lambda r: r.fulfill(status=200, body="{}", content_type="application/json"))
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-neighbors .chart__title")
    pg.wait_for_timeout(400)
    sec = pg.locator("#benefits")
    check(sec.locator(".section__hed").inner_text().endswith("The benefits"), "the section's name")
    check(pg.locator("#data .section__num").inner_text() == "7", "Use the data moves to 7")
    check(sec.locator("#chart-rent").count() == 1 and sec.locator("#chart-scatter").count() == 1, "rent and density charts moved here")
    tiles = pg.locator("#benefit-stats").inner_text()
    check("+1%" in tiles and "+20%" in tiles and "2023–25" in tiles, tiles)
    bus = pg.evaluate("pct(needsCounts(projects).shares.bus)")
    check(f"{bus}%" in tiles and f"{bus}% of the homes are within half a mile" in pg.locator("#chart-scatter .chart__dek").inner_text(), "the bus share matches the density chart")
    check("11,000" in tiles and "5,000 residents" in tiles, tiles)
    t = lambda cid: pg.locator(f"#chart-{cid} .chart__title").inner_text()
    check(t("rentmonthly").startswith("After inflation, the typical asking rent in Spokane is") and "8% below its peak in Jan. 2023" in t("rentmonthly"), t("rentmonthly"))
    check(t("rentshare").startswith("The typical renter spends 33.3% of income on rent, about the same as in 2022"), t("rentshare"))
    check(t("vacancy").startswith("Renters have more to choose from: 5.8%"), t("vacancy"))
    check(t("neighbors") == "Homes permitted since 2021 have room for more than twice as many people as Spokane has added", t("neighbors"))
    check(pg.locator("#chart-needs .duo__row").count() == 5 and "40%" in pg.locator("#chart-needs").inner_text(), "everyday needs: four places and all four")
    lv = pg.locator("#landvalue")
    if lv.is_visible():
        check(t("landvalue").startswith("Finished projects are worth"), t("landvalue"))
    for cid in ("rentmonthly", "rentshare", "vacancy", "neighbors", "needs"):
        check(pg.evaluate(f"String(chartSvg('{cid}')).length") > 500, f"{cid} draws as an image")
        check(pg.locator(f"#chart-{cid} .chart__tools").count() == 1, f"{cid} is downloadable")
        check(len(pg.evaluate(f"Share.toCsv(CHARTS['{cid}'].csv.rows, CHARTS['{cid}'].csv.columns)").splitlines()) >= 3, f"{cid} has data")
    listed = pg.evaluate("""[...document.querySelectorAll('.toc li[data-sec="benefits"] li')].filter((l) => !l.hidden).map((l) => l.textContent)""")
    check(all(x in listed for x in ("Everyday needs", "Room for neighbors", "Monthly rents", "The research")), listed)
    check(pg.locator('.toc li[data-sec="where"] a[href="#chart-scatter"]').count() == 0, "and not the moved one under Location")
    check(pg.locator(".research li").count() == 4 and pg.locator('.research a[href*="restat"]').count() == 1, "the research, cited")
    # Readouts (Dec 2026): hover a year on a line chart for every number at that point.
    hit = pg.locator("#chart-rent .lc__hit").nth(1)
    hit.scroll_into_view_if_needed(); hit.hover()
    card = pg.locator(".chartcard").inner_text()
    check(card.startswith("2022") and "Median rent $1,100 in today’s dollars" in card and "$1,000 at the time (±$30)" in card
          and "Up 10% from 2021, after inflation" in card and "500 homes permitted in buildings of 2+" in card, card)
    check(pg.locator("#chart-rent .lc.is-on .lc__rings circle").count() == 1, "a ring on the rent line at that year")
    cb, hb = pg.locator(".chartcard").bounding_box(), hit.bounding_box()
    check(cb["x"] >= hb["x"] + hb["width"] / 2 or cb["x"] + cb["width"] <= hb["x"] + hb["width"] / 2, "the card sits beside the hairline, not on it")
    pg.mouse.move(0, 0); pg.wait_for_timeout(400)
    check(pg.locator(".chartcard").is_hidden() and pg.locator(".lc.is-on").count() == 0, "and goes when the pointer leaves")
    pg.focus("#chart-vacancy .linechart"); pg.keyboard.press("End")
    check(pg.locator(".chartcard").inner_text().startswith("2025") and "5.8%" in pg.locator(".chartcard").inner_text(), "the arrow keys step the years")
    pg.keyboard.press("Escape")
    if pg.locator("#chart-peertrend .lc__hit").count():
        pg.locator("#chart-peertrend .lc__hit").nth(3).hover()
        panels = pg.locator("#chart-peertrend .trend__panel").count()
        check(pg.locator("#chart-peertrend .lc.is-on").count() == panels, "peer cities: the hairline runs through every panel")
        check(pg.locator(".chartcard .chartcard__row").count() == panels, "and the card lists every city")
        pg.mouse.move(0, 0); pg.wait_for_timeout(400)
    check(pg.locator("figure.chart [title]").count() == 0, "no slow browser tooltips left on the charts")
    # No benefits file yet: the Census and city-wide parts stay hidden, the page still works.
    pg.route(f"{SITE}/data/benefits.json*", lambda r: r.fulfill(status=404, body=""))
    pg.reload(); pg.wait_for_selector("#chart-rent .chart__title"); pg.wait_for_timeout(400)
    check(pg.locator("#renting").is_hidden() and pg.locator("#neighbors").is_hidden() and pg.locator("#chart-needs").is_hidden(), "nothing to show: hidden")
    check("+1%" in pg.locator("#benefit-stats").inner_text(), "the rent number still shows")
    check(not errors, f"no page errors: {errors}")
    b.close()
shutil.rmtree(tmp, ignore_errors=True)
print(f"benefits: {ok} checks passed")
