"""evidence.py (issue 336): every market figure the Atlas uses, dated and with a status, built offline from the
saved files; and proforma/register.json, the 100 assumptions and where each stands."""
import json, os, re, sys
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(REPO, "tests", "fixtures")
sys.path.insert(0, REPO)
import evidence as ev

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

F = dict(uw=os.path.join(HERE, "uw-rents.json"), sales=os.path.join(HERE, "sales.json"), buyers=os.path.join(HERE, "buyers.json"), forecast=os.path.join(HERE, "forecast.json"), history="/nonexistent", performance="/nonexistent", sizes=os.path.join(HERE, "home-sizes.json"))
E = ev.build(date(2026, 12, 14), F)
I = E["items"]
reg = json.load(open(os.path.join(REPO, "proforma", "register.json")))
check(E["version"] == 1 and E["built"] == "2026-12-14", "versioned and dated")
check(ev.check(E, reg) == [], ev.check(E, reg))
check(all(v["status"] in ev.STATUSES for v in I.values()), "every item has a status")

# Rents: one- and two-beds measured; studios carried over by HUD's ratio, three-beds by newer buildings' asking rents.
UW = json.load(open(F["uw"])); U = UW["history"][UW["latest"]]["groups"]
PD = json.load(open(os.path.join(REPO, "data", "proforma.json")))
fmr, three = ev.fmr_on(PD), PD["bedrooms"]["threeOverTwo"]
check(I["rent.1"]["status"] == "observed" and I["rent.1"]["value"] == U["1br"]["rent"] and I["rent.1"]["n"] == U["1br"]["units"], "one-beds: the survey's own figure and count")
check("new construction" in I["rent.2"]["notFor"] and I["rent.2"]["expires"], "the survey says what it can't stand for, and when it goes stale")
check(I["rent.3"]["status"] == "proxy" and I["rent.3"]["n"] == 0 and abs(I["rent.3"]["value"] - U["2br"]["rent"] * three) < 0.01, "three-beds: a proxy, measured by no one")
check(abs(I["rent.0"]["value"] - U["1br"]["rent"] * fmr[0] / fmr[1]) < 0.01, "studios: still HUD's ratio")
old = ev.rents(UW, dict(PD, bedrooms={k: v for k, v in PD["bedrooms"].items() if k != "threeOverTwo"}))["rent.3"]
check(abs(old["value"] - U["2br"]["rent"] * fmr[3] / fmr[2]) < 0.01, "three-beds without the listings: HUD's ratio stands in")

# The income check (issue 381): the three numbers in proforma.json rest on proforma/new-rentals.json.
NR = json.load(open(os.path.join(REPO, "proforma", "new-rentals.json")))
med = lambda xs: sorted(xs)[len(xs) // 2]
both = [r["rent"]["3"] / r["rent"]["2"] for r in NR["rentals"] if "2" in r["rent"] and "3" in r["rent"]]
check(len(both) == 9 and round(med(both), 2) == three, f"three-bed over two-bed: the middle of {len(both)} buildings")
said = [r["wsg"] for r in NR["rentals"] if r["wsg"]]
check(said.count("tenant") == 6 and len(said) == 7 and len(NR["flatFees"]["fees"]) == 34 and PD["operations"]["wsgBy"] == "tenant", "tenants pay water, sewer and garbage in six of the seven newer buildings that say, and in most of a local manager's")
paid = [r["year"] / r["homes"] for r in NR["insurance"]]
check(len(paid) == 9 and round(med(paid)) == 290 and all(r["url"].startswith("https://") for r in NR["rentals"] + NR["insurance"]), "insurance: nine buildings, $290 a home in the middle, each with its source")
mk = {"zip": {"99202": {"rent": 1507}}, "city": {"rent": 1562}, "month": {"rent": "2026-10"}, "source": "Zillow"}
check("county" in ev.location(mk)["rent.zip"]["warning"], "without Zillow's county index the ZIP adjustment flags it")
z = ev.location(dict(mk, county={"rent": 1600, "month": "2026-10"}))["rent.zip"]
check("warning" not in z and z["county"] == 1600 and "County" in z["geo"], "with it, ZIP over county, no warning")

# Sales: too few to summarize means unsupported, never a median of three.
SL = json.load(open(F["sales"]))["sales"]
nc = sum(1 for r in SL if r[3] == "c")
check(I["sale.condo"]["n"] == nc and (I["sale.condo"]["status"] == "unsupported") == (nc < 5) and ("value" in I["sale.condo"]) == (nc >= 5), f"condos: {nc} sales")
h = I["sale.house"]
check(h["status"] == "observed" and h["lo"] <= h["value"] <= h["hi"] and isinstance(h["value"], int), "houses: median inside the middle half, whole dollars")
check("premium" in I["sale.new"]["notFor"], "new-home sales don't claim a premium")

# Timing from Spokane's own permits (the delivery forecast's fit), with its range and how many finished.
FC = json.load(open(F["forecast"]))["fit"]
t = I["time.build.large"]
check(t["status"] == "observed" and t["value"] == FC["5+"]["build"]["medianMonths"] and t["lo"] <= t["value"] <= t["hi"] and t["finished"] == FC["5+"]["finished"], "construction months for 5+ homes, with finishes counted")
check(I["time.review.small"]["value"] == FC["2-4"]["review"]["medianMonths"] and "design" in I["time.review.small"]["notFor"], "permit review is not design time")

# New homes against older houses nearby: one vote per project, and no claim per sq. ft.
fields = ["lng", "lat", "price", "kind", "date", "parcelPermit"]
check(I["sale.new"]["n"] is None and "value" not in I["sale.new"] and
      I["sale.newVsNearby"]["status"] == "unsupported", "legacy proximity flags cannot prove a parcel match")
def fake(projects, per=1):
    rows = []
    for k in range(projects):
        y = 47.66 + 0.02 * k   # 1.4 miles apart: each project has its own neighbors
        rows += [[-117.40 + i * 1e-4, y, 300000, "h", "2026-01-01", 0] for i in range(6)]
        rows += [[-117.40, y, 330000 if k else 900000, "h", "2026-02-01", 1]] * (per if k == 0 else 1)
    return {"fields": fields, "source": "x", "from": "2025-12-01", "to": "2026-12-01", "sales": rows}
x = ev.new_vs_nearby(fake(10, per=30))["sale.newVsNearby"]
check(x["status"] == "observed" and x["n"] == 39 and x["projects"] == 10 and abs(x["value"] - 1.1) < 0.01, f"30 sales of one project are one vote ({x.get('value')}, {x['projects']})")
check("per sq. ft." in x["notFor"], "no claim per sq. ft.")
check(ev.new_vs_nearby(fake(3))["sale.newVsNearby"]["status"] == "unsupported", "too few projects: unsupported")

# Holdout test: the last 12 months predicted from the 12 before. Synthetic: old houses $300,000 everywhere, the
# holdout year 10% higher; new homes 20% above their neighbors in both years.
import random
random.seed(336)
rows = []
for yr, f in (("2025", 1.0), ("2026", 1.1)):
    for i in range(400):
        x, y = -117.45 + random.random() * 0.1, 47.62 + random.random() * 0.1
        rows.append([round(x, 5), round(y, 5), int(300000 * f * random.uniform(0.8, 1.25)), "h", f"{yr}-{random.randint(1, 11):02d}-15", 0])
    for k in range(30):
        x, y = -117.44 + 0.003 * k, 47.63 + 0.0025 * k
        rows.append([round(x, 5), round(y, 5), int(360000 * f), "h", f"{yr}-{random.randint(1, 11):02d}-20", 1])
rows += [[-117.40, 47.67, 300000, "c", "2026-03-01", 0]]   # condos aren't in the house test
hist = {"fields": fields, "source": "x", "from": "2025-01-01", "to": "2026-11-30", "sales": sorted(rows, key=lambda r: r[4])}
legacy = ev.validate(dict(hist, fields=fields[:5] + ["new"]))
check(legacy["check.newHomes"]["status"] == "unsupported" and legacy["check.newHomes"]["ratio"] is None,
      "no historical premium learned from proximity flags")
V = ev.validate(hist)
c, nh = V["check.sales"], V["check.newHomes"]
check(c["status"] == "observed" and c["n"] > 300 and 0.05 < c["bias"] < 0.15 and 0.3 < c["inBand"] < 0.7, f"houses: the holdout year's 10% rise shows as bias ({c})")
check(nh["ratio"] and 1.1 < nh["ratio"] < 1.3 and nh["better"] and nh["model"]["absError"] < nh["plain"]["absError"], f"new homes: the earlier ratio beats the plain median ({nh})")
check(c["train"][0] < c["train"][1] == c["holdout"][0] and ev.validate({"sales": []}) == {}, "only earlier sales train it; no file, no claim")
early = ev.validate({"source": "x", "to": "2026-11-30", "sales": [r for r in hist["sales"] if r[4] >= "2026"]})
check(early["check.sales"]["status"] == "unsupported", "no year before the holdout: unsupported")

# Our own placeholders are scenarios, never evidence.
check(all(v["status"] == "scenario" for k, v in I.items() if k.startswith("assume.")) and "assume.operations" in I, "placeholders are scenarios")

# Missing files: unsupported, and nothing invented.
none = ev.build(date(2026, 12, 14), dict(uw="/nonexistent", sales="/nonexistent", buyers="/nonexistent", market="/nonexistent", forecast="/nonexistent", history="/nonexistent", performance="/nonexistent"))["items"]
check(none["time.build.small"]["status"] == "unsupported" and "sale.newVsNearby" not in none, "no forecast or sales: nothing claimed")
check(none["rent.1"]["status"] == "unsupported" and none["rent.3"]["status"] == "unsupported" and "value" not in none["rent.1"], "no survey: unsupported")
check(none["rent.new"]["status"] == "unsupported" and I["rent.new"]["status"] == "unsupported", "no Census new-home rents: unsupported")
bp = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"buyers-{os.getpid()}.json")
bf = json.load(open(F["buyers"]))
bf["newRent"] = {"year": 2024, "geography": "City of Spokane", "table": "B25111", "survey": "ACS 1-year", "all": 1341, "allMoe": 59, "new": 1779, "newMoe": 153}
json.dump(bf, open(bp, "w"))
N = ev.build(date(2026, 12, 14), dict(F, buyers=bp))["items"]["rent.new"]
os.remove(bp)
check(N["status"] == "observed" and N["value"] == 1.327 and N["lo"] < 1.327 < N["hi"] and 1.15 < N["lo"] and N["hi"] < 1.5 and not ev.check({"items": {"n": N}}, None), f"new-home step: observed, with its range {N['lo']}-{N['hi']}")
check(none["odds.built.small"]["status"] == "unsupported" and "value" not in none["odds.built.large"], "no performance file: unsupported")

# Odds of getting built, from the performance model: observed with enough projects, proxy when thin.
perf = {"asOf": "2026-12-14", "source": "x", "outcomes": {"rates": {
    "2-4": {"years": [2020, 2023], "projects": 35, "homes": 99, "share": {"built": 0.54, "dead": 0.43}, "thin": False},
    "5+": {"years": [2020, 2023], "projects": 12, "homes": 400, "share": {"built": 0.7, "dead": 0.3}, "thin": True}}}}
pp = os.path.join(os.environ.get("TMPDIR", "/tmp"), f"perf-{os.getpid()}.json")
json.dump(perf, open(pp, "w"))
O = ev.build(date(2026, 12, 14), dict(F, performance=pp))["items"]
check(O["odds.built.small"]["status"] == "observed" and O["odds.built.small"]["value"] == 0.54 and O["odds.built.small"]["n"] == 35, "odds built: observed")
check(O["odds.built.large"]["status"] == "proxy" and O["odds.built.large"]["dropped"] == 0.3, "thin odds: proxy, not observed")
check(not ev.check({"items": O}, None), "odds items pass the checks")
check(O["value.built.small"]["status"] == "unsupported" and none["value.built.large"]["status"] == "unsupported", "no settled values: unsupported")
perf["values"] = {"5+": {"assessed": {"median": 210000, "lo": 180000, "hi": 250000, "n": 24}, "thin": False}}
json.dump(perf, open(pp, "w"))
V = ev.build(date(2026, 12, 14), dict(F, performance=pp))["items"]["value.built.large"]
check(none["check.proforma"]["status"] == "unsupported", "no backtest: unsupported")
perf["backtest"] = {"outscores": 0.34, "thin": True, "scored": 61, "resized": 24, "went": {"n": 19}, "stalled": {"n": 42}}
json.dump(perf, open(pp, "w"))
K = ev.build(date(2026, 12, 14), dict(F, performance=pp))["items"]["check.proforma"]
check(K["status"] == "proxy" and K["value"] == 0.34 and K["n"] == 61 and not ev.check({"items": {"k": K}}, None), "backtest: a thin test is a proxy")
perf["backtest"]["tune"] = {"small": {"k": 0.745, "n": 10, "before": -0.31, "after": 0.0, "limit": False},
                           "large": {"k": 0.6, "n": 9, "before": -0.6, "after": -0.2, "limit": True}}
json.dump(perf, open(pp, "w"))
T = ev.build(date(2026, 12, 14), dict(F, performance=pp))["items"]
check(T["tune.cost.small"]["status"] == "proxy" and T["tune.cost.small"]["value"] == 0.745 and T["tune.cost.small"]["n"] == 10
      and not ev.check({"items": {"t": T["tune.cost.small"]}}, None), "tuned costs: a proxy, never observed")
check(T["tune.cost.large"]["status"] == "unsupported", "a factor stuck at the search's limit isn't used")
check(none["tune.cost.small"]["status"] == "unsupported", "no backtest: no tuning")
check(V["status"] == "observed" and V["value"] == 210000 and V["n"] == 24 and not ev.check({"items": {"v": V}}, None), "settled values: observed, in range")
os.remove(pp)
check(none["buyer.rate"]["status"] == "unsupported" and none["rent.zip"]["status"] == "unsupported", "no buyers or Zillow file: unsupported")

# Measured ranges for the futures test (performance.py spreads): thin records are proxies; none at all, unsupported.
R = ev.ranges({"asOf": "2026-12-15", "spreads": {"horizon": 18, "build": {"5+": {"lo": -8, "hi": 17, "median": 16, "n": 88}},
               "rate": {"lo": -0.005, "hi": 0.02, "median": 0.006, "n": 78, "from": "2019-01", "to": "2026-12", "thin": True, "series": "t10"},
               "price": {"rent": {"lo": -0.02, "hi": 0.14, "median": 0.08, "n": 121, "from": "2015-01", "to": "2026-10", "thin": False, "series": "ZORI"}}}})
check(R["range.build.large"]["status"] == "observed" and R["range.build.large"]["hi"] == 17 and R["range.build.small"]["status"] == "unsupported", "construction: by size, missing ones unsupported")
check(R["range.rate"]["status"] == "proxy" and R["range.price.rent"]["status"] == "observed" and R["range.price.sale"]["status"] == "unsupported", "thin is proxy")
check(not ev.check({"items": R}, None), "range items pass the checks")

# check() catches bad items and register rows that name missing evidence.
bad = json.loads(json.dumps(E)); bad["items"]["rent.1"]["vacancy"] = 3; bad["items"]["rent.2"]["status"] = "guess"
check(len(ev.check(bad, {"rows": [{"items": "X", "evidence": ["nope"]}]})) == 3, "bad vacancy, bad status, and a missing id are all caught")

# The register covers each of the 100 assumptions exactly once, with a state and a basis.
seen = []
for r in reg["rows"]:
    check(r["state"] in ("not started", "implemented", "calibrated", "validated") and r["basis"] in ev.STATUSES + ("mixed",) and r["gap"], r["items"])
    m = re.fullmatch(r"[A-I](\d+)(?:-(\d+))?", r["items"])
    check(m, r["items"])
    seen += range(int(m[1]), int(m[2] or m[1]) + 1)
check(sorted(seen) == list(range(1, 101)), f"items 1 to 100, once each ({len(seen)})")
check(all(r.get("checks") and all(c.startswith("check.") for c in r["checks"]) for r in reg["rows"] if r["state"] == "validated"), "a validated row names the holdout test behind it")
check(all(any(I.get(e, {}).get("status") == "observed" for e in r["evidence"]) for r in reg["rows"] if r["state"] == "calibrated"), "a calibrated row names observed evidence")

# Building cost a sq. ft. by type (Dec 16, 2026: real costs, no cut): each source moved to today, the median across them.
CE = {"escalation": {"rate": 0.1}, "share": {"construction": 0.5}, "sqft": {"toBuilding": 0.8, "sources": [
    {"id": "a", "basis": "building", "tier": "Spokane", "observed": "2026-12", "label": "A", "types": {"walk": 100, "town": 200}},
    {"id": "b", "basis": "building", "tier": "U.S.", "observed": "2025-12", "label": "B", "types": {"walk": 200, "town": 220}},
    {"id": "c", "basis": "allin", "tier": "Spokane", "observed": "2026-12", "label": "C", "values": [500, 700], "types": ["walk"]},
    {"id": "d", "basis": "project", "tier": "U.S.", "observed": "2026-12", "label": "D", "values": [100], "types": ["high"]}]}}
cs = ev.cost_sqft(CE, date(2026, 12, 16))
w = cs["cost.sqft.walk"]
check(w["status"] == "observed" and w["n"] == 3 and w["value"] == 220 and [r["value"] for r in w["sources"]] == [100, 220, 300], f"walk-ups: today's dollars, all-in cut to the building, median ({w})")
check(cs["cost.sqft.town"]["value"] == 221 and cs["cost.sqft.high"]["status"] == "proxy" and cs["cost.sqft.high"]["value"] == 80, "one source, or none from Spokane: a proxy; project cost cut to the building")
check(cs["cost.sqft.pod"]["status"] == "unsupported" and "value" not in cs["cost.sqft.pod"], "no source: unsupported, and the type keeps its own figure")
real = ev.cost_sqft(json.load(open("proforma/cost-evidence.json")), date(2026, 12, 16))
check(all(v["status"] == "observed" and 150 <= v["value"] <= 500 for v in real.values()), f"every type has a cost a sq. ft. from 2+ sources, one of them Spokane's: {[(k, v.get('value')) for k, v in real.items()]}")

icc = next(s for s in json.load(open("proforma/cost-evidence.json"))["sqft"]["sources"] if s["id"] == "icc-bvd")["types"]
check(icc["tri"] == icc["four"] < icc["town"], "the national table counts triplexes and fourplexes as apartments, townhomes as houses")

print(f"test_evidence: {ok} checks passed")
