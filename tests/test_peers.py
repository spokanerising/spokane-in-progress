"""peers.py (issue #8): reading the Census permit files and the five-year math.
The downloads run on GitHub; everything here is offline."""
import json, os, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import peers as pp

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

# Real header and rows from the Census West Region file (Jan. 2000, from the probe run).
HEAD = ("Survey,State,6-Digit,County,Place,MSA/,PMSA,Central,Zip,Region,Division,Number of,,Place,,1-unit,,,2-units,,,"
        "3-4 units,,,5+ units,,,1-unit rep,,,2-units rep,,,3-4 units rep,,,5+ units rep\n"
        "Date,Code,ID,Code,Code,CMSA,Code,City,Code,Code,Code,Months Rep,,Name,Bldgs,Units,Value,Bldgs,Units,Value,"
        "Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value,Bldgs,Units,Value\n \n")
ROWS = [
    "200001,53,507000,063,1220,7840,9999,1,99201      ,4,9,1,,Spokane,10,10,1245249,0,0,0,1,4,203059,2,30,90,10,10,1245249,0,0,0,0,0,0,0,0,0",
    "200001,53,509000,063,    ,7840,9999, ,992600050  ,4,9,1,,Spokane County Unincorporated Area,24,24,2767044,1,2,174250,0,0,0,3,26,1733542,24,24,2767044,1,2,174250,0,0,0,3,26,1733542",
    "200001,53,563000,011,1350,6442,6440,1,986681995  ,4,9,0,,Vancouver,63,63,5761693,1,2,124904,3,9,594510,4,43,2183889,0,0,0,0,0,0,0,0,0,0,0,0",
    "200001,16,093000,001,0090,1080,9999,1,83701      ,4,8,1,,Boise City,70,70,11432111,0,0,0,1,4,200000,0,0,0,70,70,11432111,0,0,0,1,4,200000,0,0,0",
]
rows = pp.parse_bps(HEAD + "\n".join(ROWS))
check(rows[("53", "Spokane")] == [10, 0, 4, 30], rows[("53", "Spokane")])
# Vancouver reported 0 months: the estimate columns are used, not the zero "rep" ones.
check(rows[("53", "Vancouver")] == [63, 2, 9, 43], rows[("53", "Vancouver")])
picked = pp.pick(rows)
check(set(picked) == {"spokane", "vancouver", "boise"}, picked)   # never the county's unincorporated area

# A file whose columns moved (two extra up front) still reads by its headers.
def widen(line):   # an extra column after the ZIP code, as newer files have
    cells = line.split(",")
    return ",".join(cells[:9] + ["CBSA" if cells[0] == "Survey" else "Code" if cells[0] == "Date" else "999"] + cells[9:])
shifted = pp.parse_bps("\n".join(widen(l) if l.strip() else l for l in (HEAD + ROWS[0]).splitlines()))
check(shifted[("53", "Spokane")] == [10, 0, 4, 30], shifted)
try:
    pp.parse_bps("a,b\nc,d\n")
    check(False, "a file without unit columns must fail")
except ValueError:
    check(True, "")

# Households: 2020 (no ACS release) is filled from 2019 and 2021, and marked.
raw = {"households": {"2019": {"spokane": 95000}, "2021": {"spokane": 97000}}}
check(pp.households_for(raw, "spokane", 2020) == (96000, True), pp.households_for(raw, "spokane", 2020))
check(pp.households_for(raw, "spokane", 2019) == (95000, False), "a real year is not filled")
check(pp.households_for(raw, "spokane", 2018) == (None, False), "a missing year stays missing")

# The build: two cities' worth of numbers, everyone else a flat 100 homes a year.
keys = [c[0] for c in pp.CITIES]
raw = {"permits": {}, "households": {}, "population": {}, "fetched": "2026-12-05", "populationVintage": 2025}
for y in range(2017, 2026):
    raw["permits"][str(y)] = {k: [50, 10, 10, 30] for k in keys}
    raw["permits"][str(y)]["spokane"] = [100, 20, 30, 850] if y >= 2021 else [100, 0, 0, 0]
    if y != 2020:
        raw["households"][str(y)] = {k: 10000 for k in keys}
    raw["population"][str(y)] = {k: 25000 for k in keys}
raw["permits"]["2026"] = {"spokane": [1, 1, 1, 1]}           # one city only: not a complete year
tmp = tempfile.mkdtemp()
pp.OUT_JSON, pp.OUT_CSV = os.path.join(tmp, "p.json"), os.path.join(tmp, "p.csv")
out = pp.build(raw)
check(out["window"] == [2021, 2025], out["window"])
sp = next(c for c in out["cities"] if c["spokane"])
# 1,000 homes a year over 10,000 households: 100 per 1,000; over 25,000 residents: 40.
check(sp["window"]["perHousehold"] == 100.0 and sp["window"]["perResident"] == 40.0, sp["window"])
check(sp["window"]["units"] == 5000 and sp["window"]["mix"] == {"1": 0.1, "2-4": 0.05, "5+": 0.85}, sp["window"])
other = next(c for c in out["cities"] if c["key"] == "boise")
check(other["window"]["perHousehold"] == 10.0, other["window"])
check(next(c for c in out["cities"] if c["key"] == "seattle")["outlier"], "Seattle is the outlier")
# Three-year trend: 2020 uses the filled-in households, and starts once three years exist.
check(sp["trend"][0]["year"] == 2019, sp["trend"][0])
check(next(t for t in sp["trend"] if t["year"] == 2023)["perHousehold"] == 100.0, sp["trend"])
# Rents and building: no rent figures, no chart data.
check(out["rent"] is None, out["rent"])
raw["rent"] = {str(y): [1000 + 10 * (y - 2017), 30] for y in range(2017, 2026) if y != 2020}
raw["cpi"] = {str(y): 100 + 5 * (y - 2017) for y in range(2017, 2027)}
raw["cpi"]["2026"] = 150                                       # a year with no rent yet is not the base
out = pp.build(raw)
rv = out["rent"]
check(rv["base"] == 2025, rv["base"])
by = {r["year"]: r for r in rv["rows"]}
# 2017: $1,000 at an index of 100, in 2025 dollars (index 140): $1,400.
check(by[2017]["real"] == 1400 and by[2017]["realMoe"] == 42 and by[2017]["rent"] == 1000, by[2017])
check(by[2025]["real"] == 1080 and by[2025]["u2plus"] == 900 and by[2025]["u1"] == 100, by[2025])
check("real" not in by[2020] and by[2020]["u1"] == 100, "2020 has permits but no rent")
csv_text = open(pp.OUT_CSV).read()
check("2020" in csv_text and ",yes" in csv_text, "2020 row is marked as filled in")
check(json.load(open(pp.OUT_JSON))["cities"][0]["key"] == "spokane", "written to disk")

# ---- On the Stats page ---------------------------------------------------------
import shutil
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright
site_dir, _ = make_site()
with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900}); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site_dir)
    # These checks are about the headlines written from the numbers, so leave out
    # Anthony's own saved words (data/page-text.json), which win on the live site.
    pg.route(f"{SITE}/data/page-text.json*", lambda r: r.fulfill(status=200, body="{}", content_type="application/json"))
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-quarter .chart__title")
    pg.wait_for_timeout(500)
    check(pg.locator("#peers").is_hidden(), "no figures yet: the section stays hidden")
    os.makedirs(os.path.join(site_dir, "data"), exist_ok=True)
    shutil.copy(pp.OUT_JSON, os.path.join(site_dir, "data", "peer-permits.json"))
    pg.reload()
    pg.wait_for_selector("#peers:not([hidden]) .dots__row--spokane")
    check(pg.locator("#chart-peers .dots__row:not(.dots__row--axis)").count() == 9, "a row per city")
    title = pg.locator("#chart-peers .chart__title").inner_text()
    check(title == "Spokane permits more homes per household than any of its eight Western peers", title)
    check("Seattle (for scale)" in pg.locator("#chart-peers").inner_text(), "Seattle is labeled as the outlier")
    check(pg.locator("#chart-peertrend .trend__panel").count() == 9, "a panel per city")
    check(pg.locator("#chart-peermix .mix__row").count() == 9 and "85% of the homes Spokane permitted" in pg.locator("#chart-peermix .chart__title").inner_text(), "building sizes")
    check(pg.locator("#peers-table tbody tr").count() == 9, "the table")
    pg.click('[data-ctl="peer"][data-value="perResident"]')
    check("per resident" in pg.locator("#chart-peers .chart__title").inner_text(), "the switch changes the measure")
    check(pg.locator('[data-ctl="peer"][data-value="perResident"]').get_attribute("aria-pressed") == "true", "and shows it pressed")
    rent = pg.locator("#chart-rent .chart__title").inner_text()
    check(pg.locator("#rent").is_visible() and rent == "After inflation, median rent in Spokane is down 23% since 2017", rent)
    check("$1,080" in pg.locator("#rent-intro").inner_text(), "the intro gives the newest rent")
    check(pg.locator("#chart-rent svg rect").count() > 16 and pg.locator("#chart-rent svg path").count() >= 3, "bars and the rent line")
    check("no standard one-year figures for 2020" in pg.locator("#chart-rent .source").inner_text(), "the 2020 gap is explained")
    csv_rent = pg.evaluate("Share.toCsv(CHARTS.rent.csv.rows, CHARTS.rent.csv.columns)")
    check("median_gross_rent_2025_dollars" in csv_rent and "2017,1000,30,1400,0,100" in csv_rent, csv_rent[:300])
    for cid in ("peers", "peertrend", "peermix", "rent"):
        check(pg.evaluate(f"String(chartSvg('{cid}')).length") > 500, f"{cid} draws as an image")
        check(pg.locator(f"#chart-{cid} .chart__tools").count() == 1, f"{cid} is downloadable")
    check(not errors, f"no page errors: {errors}")
    b.close()

print(f"peers: {ok} checks passed")
