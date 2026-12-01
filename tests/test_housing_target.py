"""Toward the 2046 housing target (issue #19): the monthly report's citywide
totals are read, and the Stats page measures them against the PlanSpokane
2046 target. Without the data files the section stays hidden."""
import json, os, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from harness import make_site, wire, SITE, REPO
sys.path.insert(0, REPO)
import permit_reports as pr  # noqa: E402
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# The parser, on the real October 2026 report.
pdf = os.path.join(REPO, "permit-reports", "monthly", "monthly-permit-report-2026-10.pdf")
t = pr.monthly_totals(open(pdf, "rb").read())
check(t["permitted"]["2026"]["Totals"] == 1124, "1,124 homes permitted through October 2026")
check([t["permitted"][y]["Totals"] for y in ("2022", "2023", "2024", "2025")] == [807, 1193, 1313, 674], "earlier years' January–October totals")
check(t["permitted"]["2026"]["Multi-Family Residences"] == 775, "the multifamily row")
check(t["occupied"]["Totals"] == 795, "795 certificates of occupancy so far in 2026")

def stats(site):
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        wire(pg, site); pg.goto(f"{SITE}/stats.html")
        pg.wait_for_selector("#chart-quarter .chart__tools")
        pg.wait_for_timeout(500)
        out = pg.evaluate("""() => ({
          hidden: document.getElementById('target').hidden,
          intro: document.getElementById('target-intro').textContent,
          caveats: document.getElementById('target-caveats').textContent,
          title: document.querySelector('#chart-target .chart__title')?.textContent || '',
          cols: document.querySelectorAll('#chart-target .cols__col').length,
          current: document.querySelectorAll('#chart-target .cols__col--current').length,
          tools: !!document.querySelector('#chart-target .chart__tools'),
          table: document.querySelector('#chart-target table')?.textContent || '',
          svg: typeof CHARTS !== 'undefined' && CHARTS.target ? chartSvg('target') : '',
          csv: typeof CHARTS !== 'undefined' && CHARTS.target ? Share.toCsv(CHARTS.target.csv.rows, CHARTS.target.csv.columns) : '',
          stats: [...document.querySelectorAll('#stats .stat')].map((e) => e.textContent),
          inTime: !!document.querySelector('#time #target'),
        })""")
        b.close()
    return out

# No data files: no section.
site, _ = make_site()
s0 = stats(site)
check(s0["hidden"], "hidden without the target and totals files")
check(len(s0["stats"]) == 2, "and no target key number")

# With them.
os.makedirs(os.path.join(site, "data"), exist_ok=True)
for f in ("housing-target.json", "housing-totals.json"):
    shutil.copy(os.path.join(REPO, "data", f), os.path.join(site, "data", f))
s = stats(site)
check(not s["hidden"], "shown with the data files")
check(s["inTime"], "under Over time (#110)")
check(len(s["stats"]) == 3 and s["stats"][2].startswith("149%") and "2046 housing target" in s["stats"][2], f"the pace is the third key number: {s['stats']}")
check("21,739" in s["intro"] and "906" in s["intro"], "the target and its yearly need (21,739 over 24 years)")
check("1,124" in s["intro"] and "149%" in s["intro"], "this year's permits as a share of the yearly need")
check("795" in s["caveats"] and "15,347" in s["caveats"], "the move-in and affordability caveats")
check(s["title"].startswith("Permits in 2026 are running at 149%"), "the chart title is the ratio")
check(s["cols"] == 5 and s["current"] == 1, "one column per year since 2022, this year highlighted")
check(s["tools"], "the chart has a download button")
check("Target pace" in s["table"] and "755" in s["table"], "the screen-reader table includes the pace")
check("Target pace (755)" in s["svg"] and "monthly permit report" in s["svg"], "the image has the pace and its own source line")
check(s["csv"].splitlines()[-1].endswith("2026,1124,775,755"), "the CSV")

# A December report adds a running total since 2022.
tot = json.load(open(os.path.join(REPO, "data", "housing-totals.json")))
dec = {"permitted": {str(y): {"Totals": n} for y, n in zip(range(2021, 2026), (900, 1000, 1400, 1500, 800))}}
tot["reports"]["2025-12"] = dec
json.dump(tot, open(os.path.join(site, "data", "housing-totals.json"), "w"))
s = stats(site)
check("Since 2022, it has permitted 5,824" in s["intro"], "running total from full years plus this year so far")

print(f"{ok} checks passed")
