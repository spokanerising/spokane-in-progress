"""Delivery forecast (issue 293): the model (forecast.py), the project page's
"Likely to open" block (project_facts.py) and the Stats section (stats.js)
all say the same numbers, from data/forecast.json."""
import json, math, os, random, shutil, sys, tempfile
from datetime import date
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from harness import make_site, wire, SITE, REPO
sys.path.insert(0, REPO)
import forecast as fc  # noqa: E402
import project_facts as pf  # noqa: E402
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# Words and quarters.
check(fc.season(date(2027, 2, 1)) == "early 2027" and fc.season(date(2027, 6, 1)) == "mid-2027"
      and fc.season(date(2027, 11, 1)) == "late 2027", "early, mid- and late year")
check(fc.quarters_from(date(2026, 12, 14))[:2] == ["2027-Q1", "2027-Q2"] and len(fc.quarters_from(date(2026, 12, 14))) == 8,
      "eight quarters, starting with the next one")
check(fc.quarters_from(date(2026, 2, 1))[0] == "2026-Q2", "mid-year start")

# The current-status fit finds a known construction time: 200 permits whose
# true median is 14 months, each seen once at its age.
rng = random.Random(1)
pts = []
for _ in range(200):
    age = rng.uniform(1, 36)
    t = math.exp(math.log(14) + 0.4 * rng.gauss(0, 1))
    pts.append((age, t <= age, 1.0, None, None))
post = fc.fit_build(pts, 25)        # a wrong prior on purpose: the data should win
med = fc.summary(post, ("mu", "sigma"))["medianMonths"]
check(11 <= med <= 18, f"fitted median near 14 months despite a 25-month prior: {med}")

# Finish dates (finals.py): SRTC dates 8 in 10 of what finished more than 10 months
# ago, and nothing since. Counting the undated as finished late keeps the fit
# honest; reading only the dated ones would make building look faster than it is.
rng = random.Random(2)
pts = []
for _ in range(300):
    age = rng.uniform(1, 30)
    t = math.exp(math.log(14) + 0.4 * rng.gauss(0, 1))
    seen = age - 10
    pts.append((age, t <= age, 1.0, t if t <= seen and rng.random() < 0.8 else None, seen))
both = fc.summary(fc.fit_build(pts, 14, 0.8), ("mu", "sigma"))
naive = fc.summary(fc.fit_build(pts, 14, 0.0), ("mu", "sigma"))
check(12.8 <= both["medianMonths"] <= 15.2, f"dated and undated permits together find the 14-month median: {both}")
check(naive["medianMonths"] < both["medianMonths"], "ignoring what SRTC misses would read too fast")
old = {"id": "B1", "issued": date(2024, 6, 1), "filed": date(2021, 1, 1), "outcome": "built", "w": 1.0}
days = {"B1": ["2025-06-01", 4], "B9": ["2026-02-12", 1]}
pt = fc.build_point(old, date(2026, 12, 21), days)
check(pt[1] and round(pt[3]) == 12 and round(pt[4]) == 20, f"a dated permit gives its exact time: {pt}")
check(fc.build_point(dict(old, issued=date(2025, 7, 1)), date(2026, 12, 21), days)[3:] == (None, None), "a finish before the issue date is ignored")
check(fc.build_point(dict(old, id="B2"), date(2026, 12, 21), days)[3] is None, "no date: only the status counts")
check(fc.dated_share([old] * 5 + [dict(old, id="B2")] * 5, days) == 0.6 and fc.dated_share([old], {}) == 0.0, "the share SRTC dates")

# Playing projects forward: deterministic, a dated project shows, an undated one doesn't.
fitted = {g: {"build": [(1.0, (math.log(12), 0.4))], "review": [(1.0, (math.log(4), 0.6, 0.8))], "abandon": 0.0,
              "facts": {"review": {"medianMonths": 4}}} for g in fc.GROUPS}
projects = [
    {"id": "a", "units": 40, "status": "Under Construction", "permits": [{"id": "B1BLDC", "issued": "2026-06-01"}]},
    {"id": "b", "units": 4, "status": "Approved", "permits": [{"id": "B2BLDR", "opened": "2026-09-01", "type": "Residential Building Permit"}]},
    {"id": "c", "units": 12, "status": "Applied", "permits": [{"id": "B3BLDC", "opened": "2026-11-01", "type": "Commercial Building New"}]},
    {"id": "d", "units": 100, "status": "Pre-Application"},
    {"id": "e", "units": 20, "status": "Complete"},
]
today = date(2026, 12, 14)
r1 = fc.simulate(projects, fitted, today, sims=400)
r2 = fc.simulate(projects, fitted, today, sims=400)
check(r1 == r2, "same data, same forecast (seeded)")
rows = {r["id"]: r for r in r1["projects"]}
check(set(rows) == {"a", "b", "c"}, "only projects with a building permit are timed")
check(rows["a"]["show"] and rows["a"]["p10"] <= rows["a"]["p50"] <= rows["a"]["p90"] and rows["a"]["p10"] > "2026-12-14",
      "a dated project under construction gets a range, after today")
check(not rows["b"]["show"] and not rows["b"]["dated"], "no issue date: counted on Stats, not shown on its page")
check(rows["c"]["clock"] == "review" and 0.5 < rows["c"]["chance"] < 1, "an applied project may never get its permit")
part = {r["id"]: r for r in fc.simulate([dict(projects[0], homesDone=30)], fitted, today, sims=400)["projects"]}["a"]
check(part["units"] == 10 and part["group"] == "5+", "homes already finished aren't still to come")
check(sum(q["mean"] for q in r1["quarters"]) <= 40 + 4 + 12, "never more homes than the timed projects hold")

# The saved track record: one snapshot a quarter, checked once the quarter ends.
d = tempfile.mkdtemp()
log = os.path.join(d, "forecast-log.csv")
check(fc.save_snapshot(r1, today, log) and not fc.save_snapshot(r1, date(2026, 12, 20), log), "saved once a quarter")
check(fc.save_snapshot(r1, date(2027, 1, 2), log), "and again the next quarter")
done = [{"id": "a", "units": 40, "status": "Complete", "statusUpdated": "2027-02-10"}]
tr = fc.track_record(done, date(2027, 4, 2), log)
q1 = [t for t in tr if t["quarter"] == "2027-Q1"]
check(q1 and all(t["actual"] == 40 for t in q1), f"the 40 homes that opened in Q1 2027 count against both saved forecasts: {tr}")
check(not [t for t in tr if t["quarter"] >= "2027-Q2"], "quarters not over yet aren't scored")

# The project page block: the same words as the data, only where it's shown.
data = {"asOf": "2026-12-14", "projects": [
    {"id": "a", "show": True, "clock": "build", "group": "5+", "start": "2026-06-01", "chance": 1.0,
     "p10": "2027-05-01", "p50": "2027-10-01", "p90": "2028-09-01",
     "text": {"likely": "late 2027", "from": "mid-2027", "to": "late 2028"}},
    {"id": "c", "show": True, "clock": "review", "group": "2-4", "start": "2026-11-01", "chance": 0.66,
     "p10": "2027-08-01", "p50": "2028-02-01", "p90": "2029-01-01",
     "text": {"likely": "early 2028", "from": "mid-2027", "to": "early 2029"}},
    {"id": "b", "show": False}]}
data["byId"] = {r["id"]: r for r in data["projects"]}
html_a = pf.forecast_block({"id": "a", "status": "Under Construction"}, data)
check("Likely to open" in html_a and "<b>Late 2027</b>" in html_a and "between mid-2027 and late 2028" in html_a, "the likeliest season and the range")
check("June 2026" in html_a and "5 or more homes" in html_a, "says what it's based on")
html_c = pf.forecast_block({"id": "c", "status": "Applied"}, data)
check("if its permit is issued, as about 2 in 3 are" in html_c, f"an applied project says it may not get a permit: {html_c}")
check(pf.forecast_block({"id": "b", "status": "Approved"}, data) == "", "not shown when the range is too wide or undated")
check(pf.forecast_block({"id": "a", "status": "Complete"}, data) == "", "a complete project has no forecast")
check(pf.forecast_block({"id": "zz", "status": "Applied"}, data) == "", "no forecast, nothing shown")

# Stats: the intro, the chart and the table read the same file.
real = {"asOf": "2026-12-14", "sims": 2000,
        "quarters": [{"quarter": f"{2027 + i // 4}-Q{i % 4 + 1}", "p10": 50 + i, "p50": 150 + i, "p90": 400 + i, "mean": 160} for i in range(8)],
        "nextYear": {"p10": 563, "p50": 917, "p90": 1276}, "twoYears": {"p10": 1000, "p50": 1500, "p90": 1800},
        "pipeline": {"Pre-Application": {"projects": 51, "homes": 788}},
        "fit": {g: {"review": {"medianMonths": m1, "p": 0.72}, "build": {"medianMonths": m2, "medianLow": m2 - 2, "medianHigh": m2 + 3},
                    "censusMonths": c, "buildProjects": n, "finished": k, "dated": d}
                for g, m1, m2, c, n, k, d in (("2-4", 2.8, 10.7, 14.9, 54, 32, 14), ("5+", 5.7, 16.7, 21.2, 24, 7, 0))},
        "trackRecord": [], "projects": []}

def stats(site):
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site); pg.goto(f"{SITE}/stats.html")
        pg.wait_for_selector("#chart-quarter .chart__tools")
        pg.wait_for_timeout(600)
        out = pg.evaluate("""() => ({
          hidden: document.getElementById('forecast').hidden,
          intro: document.getElementById('forecast-intro').textContent,
          bold: [...document.querySelectorAll('#forecast-intro b')].map((b) => b.textContent),
          cols: [...document.querySelectorAll('#chart-forecast .cols__col')].map((c) => c.querySelector('.cols__in').textContent),
          table: document.querySelector('#forecast-steps table')?.textContent || '',
          tools: !!document.querySelector('#chart-forecast .chart__tools'),
          svg: typeof CHARTS !== 'undefined' && CHARTS.forecast ? chartSvg('forecast') : '',
          csv: typeof CHARTS !== 'undefined' && CHARTS.forecast ? Share.toCsv(CHARTS.forecast.csv.rows, CHARTS.forecast.csv.columns) : '',
          tableBold: document.querySelectorAll('#forecast-steps b').length,
          caveats: document.getElementById('forecast-caveats').textContent,
          toc: !!document.querySelector('#toc a[href="#chart-forecast"]'),
        })""")
        b.close()
    return out, errors

site, _ = make_site()
os.remove(os.path.join(site, "data", "forecast.json"))     # the harness's frozen copy
s0, e0 = stats(site)
check(s0["hidden"] and not e0, "hidden, without errors, when there's no forecast file")

os.makedirs(os.path.join(site, "data"), exist_ok=True)
json.dump(real, open(os.path.join(site, "data", "forecast.json"), "w"))
s, e = stats(site)
check(not e, f"no errors: {e}")
check(not s["hidden"], "shown with the forecast file")
check(s["bold"] == ["920"], f"only the headline number is bold: {s['bold']}")
check("likely to open in 2027" in s["intro"] and "between 560 and 1,280" in s["intro"], "the year and its range, in tens")
check(s["cols"] == [str(150 + i) for i in range(8)], f"one column a quarter, labeled with the likeliest count: {s['cols']}")
check("3 months" in s["table"] and "11 months (9 to 14)" in s["table"] and "17 months (15 to 20)" in s["table"], f"the step times: {s['table']}")
check("72%" in s["table"] and "54 (32 finished, 14 with exact dates)" in s["table"] and "24 (7 finished)" in s["table"] and "15 months" in s["table"], "share issued, sample and the national figure")
check(s["tableBold"] == 0, "the table's numbers stay plain")
check(s["tools"] and ">150<" in s["svg"] and "8 in 10 chance" in s["svg"], "the chart downloads as an image with the same numbers")
check(s["csv"].splitlines()[1] == "2027-Q1,150,50,400", f"and as data: {s['csv'][:80]}")
check("788 homes still under exploration" in s["caveats"], "what isn't counted")
check(s["toc"], "listed in the page's contents")
shutil.rmtree(d, ignore_errors=True)
print(f"{ok} checks passed")
