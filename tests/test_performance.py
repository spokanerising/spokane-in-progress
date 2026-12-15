"""performance.py (issue 336): the development performance model's outcomes, from synthetic permits."""
import json, os, sys, tempfile
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import performance as pf

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

def permit(pid, key, units, outcome, filed):
    return {"id": pid, "key": key, "units": units, "outcome": outcome, "filed": date.fromisoformat(filed)}

S = [
    # A refiled duplex: dead, then built. One project, built, two homes.
    permit("A1", "a", 2, "dead", "2021-03-01"), permit("A2", "a", 2, "built", "2021-09-01"),
    # Three buildings of 4: 12 homes, so a 5+ project.
    permit("B1", "b", 4, "built", "2022-01-01"), permit("B2", "b", 4, "built", "2022-01-01"), permit("B3", "b", 4, "issued", "2022-02-01"),
    # Only dead refilings: the largest, not the sum.
    permit("C1", "c", 3, "dead", "2023-05-01"), permit("C2", "c", 3, "dead", "2023-06-01"),
    # The same big count on every building: a total or a misread unit number; left out of home totals.
    permit("D1", "d", 336, "built", "2022-07-01"), permit("D2", "d", 336, "built", "2022-07-01"), permit("D3", "d", 36, "built", "2022-07-01"),
    # On the site: the site's trusted count wins (40, not 336).
    permit("E1", "e", 336, "issued", "2025-01-01"), permit("E2", "e", 336, "issued", "2025-01-01"),
]
R = {r["key"]: r for r in pf.projects_of(S, {"E1": 40})}
check(R["a"]["outcome"] == "built" and R["a"]["homes"] == 2 and R["a"]["group"] == "2-4", "refiled: best outcome, homes once")
check(R["b"]["homes"] == 12 and R["b"]["group"] == "5+" and R["b"]["outcome"] == "built", "buildings add up")
check(R["c"]["outcome"] == "dead" and R["c"]["homes"] == 3, "dead refilings: largest, not the sum")
check(R["d"]["repeated"] and R["e"]["homes"] == 40 and not R["e"]["repeated"] and R["e"]["tracked"], "repeated counts flagged; the site's count wins")
check(len(R) == 5, "one row per project")

table, rates = pf.cohorts(list(R.values()), date(2026, 12, 14))
s, b = rates["2-4"], rates["5+"]
check(s["years"] == [2021, 2023] and s["projects"] == 2 and s["share"]["built"] == 0.5 and s["share"]["dead"] == 0.5, "small: resolved years only")
check(b["projects"] == 2 and b["homes"] == 12 and b["share"]["built"] == 1.0, "large: the repeated project counts as a project, not its homes")
check(s["thin"] and b["thin"], "under 20 projects is thin")
check(not any(r["year"] > 2023 for r in table if r["group"] == "2-4") and any(r["year"] == 2025 for r in table), "every year listed; 2025 not in the base rates")
check(sum(r["projects"] for r in table) == 5, "the table counts every project once")

T = pf.tracked([{"buildingType": "Apartments", "units": 50, "status": "Stalled"}, {"buildingType": "Apartments", "units": 10, "status": "Complete"},
                {"buildingType": "Duplex", "units": 2, "status": "Applied"}, {"buildingType": "House", "units": 1, "status": "Complete"}])
check([t["type"] for t in T] == ["Apartments", "Duplex"] and T[0]["homes"] == 60 and T[0]["stalledShare"] == 0.5, "tracked: 2+ homes, by type, stalled share")

# Step 2: value after completion.
B = [{"key": k, "group": g, "homes": h, "outcome": "built", "repeated": False, "issued": date(2023, 1, 1), "ids": [k.upper()]}
     for k, g, h in (("v1", "5+", 10), ("v2", "5+", 20), ("v3", "2-4", 2), ("v4", "5+", 50), ("v5", "5+", 10))]
cache = {
    "p1": {"values": [{"year": 2026, "total": 2000000}, {"year": 2025, "total": 1900000}],
           "sales": [{"date": "2023-03-01", "price": 300000}, {"date": "2025-06-01", "price": 2500000}]},
    "p2a": {"values": [{"year": 2026, "total": 2000000}, {"year": 2025, "total": 1800000}]},
    "p2b": {"values": [{"year": 2026, "total": 2000000}]},                                    # one year short
    "p3": {"values": [{"year": 2026, "total": 500000}, {"year": 2025, "total": 100000}]},     # not finished a year ago
    "p4": {"values": [{"year": 2026, "total": 250000}, {"year": 2025, "total": 240000}]},     # $5,000 a home: not the whole project
    "p5": {"values": [{"year": 2026, "total": 3000000}, {"year": 2025, "total": 2900000}]},
}
pins = {"v1": ["p1"], "v2": ["p2a", "p2b"], "v3": ["p3"], "v4": ["p4"], "v5": ["p5"]}
h = pf.per_home(B[0], ["p1"], cache)
check(h["value"] == 200000 and h["settled"] and h["whole"], "settled, whole value a home")
check(h["sale"] == 250000 and h["saleDate"] == "2025-06-01", "the sale after the building, not the land sale right after issue")
check("value" not in pf.per_home(B[1], pins["v2"], cache), "a year with a parcel missing isn't summed")
check(not pf.per_home(B[2], ["p3"], cache)["settled"] and not pf.per_home(B[3], ["p4"], cache)["whole"], "unsettled and sliver values flagged")
V = pf.values(B, pins, cache)
check(V["5+"]["assessed"]["n"] == 2 and V["5+"]["assessed"]["median"] in (200000, 300000) and V["5+"]["notWhole"] == 1, "only settled, whole values count")
check(V["2-4"]["assessed"] is None and V["2-4"]["notSettled"] == 1 and V["5+"]["thin"], "none settled: no figure")

# --values asks only parcels not asked lately, and keeps what didn't answer.
import parcel_facts
path = os.path.join(tempfile.mkdtemp(), "parcels.json")
json.dump({"p1": {"asked": "2026-12-01", "values": [{"year": 2026, "total": 1}]}, "p5": {"asked": "2026-01-01"}}, open(path, "w"))
page = '<table id="x_AssessedValue"><tr><th>Tax Year</th><th>Taxable</th><th>Market Total</th><th>Land</th></tr><tr><td>2026</td><td>1</td><td>$900,000</td><td>$100,000</td></tr></table>'
asked = []
orig = parcel_facts.ask_history
parcel_facts.ask_history = lambda pins, fetch=None: (asked.extend(pins) or {p: {"values": parcel_facts.parse_values(page)} for p in pins}, [])
c, notes = pf.ask({"v1": ["p1"], "v5": ["p5"], "v3": ["p3"]}, path=path, today=date(2026, 12, 14))
parcel_facts.ask_history = orig
check(asked == ["p3", "p5"] and c["p1"]["values"][0]["total"] == 1, "recently asked parcels are skipped")
check(c["p5"]["values"][0]["total"] == 900000 and c["p5"]["asked"] == "2026-12-14" and json.load(open(path))["p3"]["asked"] == "2026-12-14", "answers saved and dated")

# Step 3: submarkets by ZIP.
sq = lambda x0, y0: [[[x0, y0], [x0 + 1, y0], [x0 + 1, y0 + 1], [x0, y0 + 1], [x0, y0]]]  # noqa: E731
Z = {"features": [{"properties": {"zip": "99901"}, "geometry": {"type": "Polygon", "coordinates": sq(0, 0)}},
                  {"properties": {"zip": "99902"}, "geometry": {"type": "MultiPolygon", "coordinates": [sq(2, 0)]}}]}
find = pf.zip_finder(Z)
check(find(0.5, 0.5) == "99901" and find(2.5, 0.5) == "99902" and find(5, 5) is None and find(None, 1) is None, "points to ZIPs")
today = date(2026, 12, 14)
H = {"from": "2021-01-01", "sales": [[0.5, 0.5, 200000, "h", "2021-05-01", 0]] * 40 + [[0.5, 0.5, 300000, "h", "2026-06-01", 0]] * 40
     + [[0.5, 0.5, 900000, "h", "2026-06-01", 1], [0.5, 0.5, 500000, "s", "2026-03-01", 0], [2.5, 0.5, 250000, "h", "2026-02-01", 0],
        [9, 9, 1, "h", "2026-02-01", 0]]}
TR = {"features": [{"properties": {"households": 1000, "renterShare": 0.5}, "geometry": {"type": "Polygon", "coordinates": [[[0.2, 0.2], [0.4, 0.2], [0.4, 0.4], [0.2, 0.2]]]}}]}
P = [{"status": "Applied", "units": 20, "lat": 0.5, "lng": 0.5}, {"status": "Complete", "units": 50, "lat": 0.5, "lng": 0.5},
     {"status": "Under Construction", "units": 1, "lat": 0.5, "lng": 0.5}, {"status": "Approved", "units": 6, "lat": 0.5, "lng": 2.5}]
M = pf.submarkets(H, find, TR, P, today)
a, b = M["99901"], M["99902"]
check(a["houseSales"] == 40 and a["houseMedian"] == 300000 and a["newSales"] == 1 and a["smallSales"] == 1 and not a["thin"], "depth and level: older houses in the last year")
check(0.08 < a["trend"] < 0.09, f"trend: 200k to 300k over the 5 years between the middles of 2021 and the last 12 months ({a['trend']})")
check(a["pipelineHomes"] == 20 and a["households"] == 1000 and a["renters"] == 500 and a["pipelinePerHousehold"] == 0.02, "pipeline: 2+ homes, not finished, against households")
check(b["thin"] and b["trend"] is None and b["pipelineHomes"] == 6 and b["pipelinePerHousehold"] is None, "a thin ZIP with no tract: no ratio")

# Step 4: the pro forma's backtest.
check([pf.engine_type(x) for x in ({"buildingType": "Duplex", "units": 2}, {"buildingType": "Triplex or fourplex", "units": 4},
                                    {"buildingType": "Townhomes", "units": 8}, {"buildingType": "Apartments", "units": 30, "stories": 3},
                                    {"buildingType": "Apartments", "units": 120}, {"buildingType": "Apartments", "units": 90, "stories": 8},
                                    {"buildingType": "Short plat", "units": 4})] == ["tri", "four", "town", "walk", "pod", "mid", None], "building types")
check(pf.family("R1") == "res" and pf.family("CC2-DC") == "cc" and pf.family("DTC-100") == "dt" and pf.family("LI") == "ind" and pf.family("") == "com", "zone families as the Atlas")
import capacity
tile_dir = tempfile.mkdtemp()
x, y = capacity.tile_of(-117.405, 47.66)
cx, cy = capacity.tile_corner(x, y)
lng0, lat0 = -117.405, 47.66
ring = capacity.pack_ring([[lng0, lat0], [lng0 + 0.001, lat0], [lng0 + 0.001, lat0 - 0.001], [lng0, lat0]], (cx, cy))
json.dump({"x": x, "y": y, "parcels": [{"id": "1.1", "label": "RMF", "ring": ring}]}, open(os.path.join(tile_dir, f"{x}-{y}.json"), "w"))
pf.CAPACITY, old = tile_dir, pf.CAPACITY
lot = pf.lot_of({"lat": 47.6595, "lng": -117.4045, "parcels": ["1.1"]}, {})
lot_pt = pf.lot_of({"lat": 47.6597, "lng": -117.4043, "parcels": []}, {})
miss = pf.lot_of({"lat": 47.6595, "lng": -117.4035, "parcels": []}, {})
pf.CAPACITY = old
check(lot_pt and lot_pt["id"] == "1.1" and miss is None, "no parcel number: the parcel under the point")
check(lot and lot["fam"] == "res" and abs(lot["ringLL"][0][0] - lng0) < 1e-5 and abs(lot["ringLL"][1][0] - lng0 - 0.001) < 1e-5 and lot["ringLL"][-1] == lot["ringLL"][0], "tile ring unpacked as atlas.js does")

PR = [{"id": "a", "status": "Complete", "buildingType": "Apartments", "units": 20, "stories": 3, "lat": 1, "lng": 1, "parcels": ["x"]},
      {"id": "b", "status": "Stalled", "buildingType": "Townhomes", "units": 6, "lat": 1, "lng": 1, "parcels": ["x"]},
      {"id": "c", "status": "Stalled", "buildingType": "Apartments", "units": 9, "lat": 1, "lng": 1, "parcels": ["x"]},
      {"id": "d", "status": "Applied", "buildingType": "Apartments", "units": 9, "lat": 1, "lng": 1, "parcels": ["x"]},
      {"id": "e", "status": "Complete", "buildingType": "Duplex", "units": 2, "lat": 1, "lng": 1, "parcels": ["x"]}]
fake = {"a": 0.2, "b": 0.1, "c": 0.3}
old_lot, pf.lot_of = pf.lot_of, lambda p, tiles: {"id": "x"}
asked = []
bt = pf.backtest(PR, today, run_engine=lambda todo, d: asked.extend(t["key"] for t in todo) or
                 {"rows": [{"key": t["key"], "type": t["type"], "units": t["units"], "asked": t["units"], "margin": fake[t["key"]],
                            "tuned": fake[t["key"]] - 0.2, "verdict": "below",
                            "checks": {"fit": "pass", "return": "pass" if t["key"] == "a" else "fail", "market": "condition",
                                       "financing": "pass", "resilience": "fail"}} for t in todo],
                  "tune": {"large": {"k": 0.8, "n": 5, "before": -0.31234, "after": 0.0001, "limit": False}}})
pf.lot_of = old_lot
check(sorted(asked) == ["a", "b", "c"], "went ahead and stalled only; no duplexes or projects still in review")
check(bt["went"]["n"] == 1 and bt["stalled"]["n"] == 2 and bt["outscores"] == 0.5 and bt["thin"], "outscores: one of two pairs")
check(bt["tuned"]["went"]["medianMargin"] == 0.0 and bt["tuned"]["stalled"]["medianMargin"] == 0.0, f"scores after tuning: {bt['tuned']}")
check(bt["checks"]["return"]["went"] == {"pass": 1, "condition": 0, "fail": 0} and bt["checks"]["return"]["outscores"] == 1.0
      and bt["checks"]["market"]["outscores"] == 0.5, f"checks by group, and which tell them apart: {bt['checks']}")
check(bt["rows"][0]["checks"]["fit"] == "pass" and bt["stalledAt"] == {"unknown": 2}, "rows keep their checks; where the stalled ones stopped")
check(bt["tune"]["large"]["k"] == 0.8 and bt["tune"]["large"]["before"] == -0.312, "tuning factors passed through, rounded")
check(pf.backtest(PR, today, run_engine=lambda todo, d: None) is None, "no Node: no backtest")
check(bt["conditions"]["rates"] == {"today": 3} and bt["rows"][0]["filed"] is None, f"no dates: scored at today's conditions: {bt['conditions']}")

# The pick's backtest (issue 329, step 6): asked for only with pick=True, rows cut to what explains a score.
pk = {"n": 1, "went": 1, "stalled": 0, "draws": 200, "size": {"quick": 0.0, "explore": 1.0}, "margin": {"type": 1.0, "pickIsBuilt": 0.0, "order": None},
      "futures": {"type": 1.0, "pickIsBuilt": 0.0, "order": None}, "skipped": 0,
      "rows": [{"key": "a", "went": True, "type": "walk", "units": 9, "range": [60, 60], "wide": [8, 60],
                "margin": {"top": ["walk"], "pick": "walk", "score": 0.12345}, "futures": {"top": ["walk"], "pick": "town", "met": 420, "miss": False, "score": 420}}]}
flags = []
pf.lot_of = lambda p, tiles: {"id": "x"}
bp = pf.backtest(PR, today, pick=True, run_engine=lambda todo, d, pick=False: flags.append(pick) or {"rows": [], "tune": {}, "pick": pk})
pf.lot_of = old_lot
check(flags == [True] and bp["pick"]["size"] == {"quick": 0.0, "explore": 1.0}
      and bp["pick"]["rows"] == [{"key": "a", "went": True, "type": "walk", "units": 9, "range": [60, 60], "wide": [8, 60], "pick": "walk", "futuresPick": "town", "met": 420, "miss": False, "margin": 0.123}],
      f"pick backtest summarized: {bp.get('pick')}")
check("pick" not in bt, "the daily backtest doesn't run the pick")

# The citywide lot test (issue 381, step 1): built lots against a fixed random sample of lots that allow 3+ homes.
lot_dir = tempfile.mkdtemp()
sq = [[lng0, lat0], [lng0 + 0.001, lat0], [lng0 + 0.001, lat0 - 0.001], [lng0, lat0]]
json.dump({"x": x, "y": y, "parcels": [
    {"id": "2.1", "label": "RMF", "ring": capacity.pack_ring(sq, (cx, cy)), "homes": [4, 12]},
    {"id": "2.2", "label": "R1", "ring": capacity.pack_ring(sq, (cx, cy)), "homes": [1, 2]},
    {"id": "2.3", "label": "R1", "ring": capacity.pack_ring(sq, (cx, cy)), "homes": [3, 6], "skip": "over 2 acres"},
    {"id": "2.4", "label": "CC1", "ring": capacity.pack_ring(sq, (cx, cy)), "homes": [10, 40]}]}, open(os.path.join(lot_dir, f"{x}-{y}.json"), "w"))
rl = pf.random_lots({"2.4"}, every=1, folder=lot_dir)
check([r["key"] for r in rl] == ["lot:2.1"] and rl[0]["p"]["fam"] == "res" and rl[0]["p"]["ringLL"][-1] == rl[0]["p"]["ringLL"][0]
      and "ring" not in rl[0]["p"] and not rl[0]["built"], f"random lots: 3+ homes allowed, not skipped, built ones left out: {rl}")
check(pf.random_lots(every=1, folder=lot_dir) == pf.random_lots(every=1, folder=lot_dir) and len(pf.random_lots(every=1, folder=lot_dir)) == 2,
      "the sample holds still from run to run")
LR = [{"key": "b1", "built": True, "type": "walk", "units": 12, "live": {"pick": "walk", "margin": 0.3, "pass": True, "own": -0.1, "empty": True}},
      {"key": "b2", "built": True, "type": "four", "units": 4, "live": {"pick": "walk", "margin": 0.1, "pass": False, "own": 0.1, "empty": True}},
      {"key": "r1", "built": False, "live": {"pick": "walk", "margin": 0.2, "pass": True, "empty": True}},
      {"key": "r2", "built": False, "live": {"pick": "town", "margin": -0.2, "pass": False, "empty": False}},
      {"key": "r3", "built": False, "live": {"skip": "no type fits"}}]
sc = pf.scores(LR)
check(sc["built"] == 2 and sc["random"] == 2 and sc["randomEmpty"] == 1 and sc["skipped"] == 1 and sc["where"] == 0.75 and sc["whereEmpty"] == 0.5
      and sc["what"] == 0.5 and sc["howMuch"] == 0.5 and sc["level"] == 0.0 and sc["picks"]["random"] == {"walk": 1, "town": 1}
      and sc["builtTypes"] == {"walk": 1, "four": 1}, f"lot scores: where, against empty lots, what, how much, level: {sc}")
check(pf.scores(LR, "measured")["built"] == 0, "a variant the run didn't score has no rows")
old_lot, pf.lot_of = pf.lot_of, lambda p, tiles: {"id": p["id"]}
sent = []
lt = pf.lot_test(PR + [{"id": "p", "status": "Complete", "buildingType": "Triplex or fourplex", "units": 4, "lat": 1, "lng": 1}], [], today,
                 run_engine=lambda lots, d: sent.extend(lots) or {"rows": LR, "bar": 0.15, "variants": ["live"]}, folder=lot_dir, every=1)
pf.lot_of = old_lot
check(sorted(l["key"] for l in sent if l["built"]) == ["a", "p"] and sum(not l["built"] for l in sent) == 2,
      f"built lots (3+ homes that went ahead) plus the random sample: {[l['key'] for l in sent]}")
check(lt["bar"] == 0.15 and [r["key"] for r in lt["rows"]] == ["b1", "b2"] and lt["variants"]["live"]["where"] == 0.75
      and lt["rows"][0]["live"] == {"pick": "walk", "margin": 0.3, "pass": True, "own": -0.1}, f"scores by variant; only built rows kept: {lt['rows'][:1]}")
# Townhomes for sale, permitted one home at a time, grouped into projects and placed by address.
town_dir = tempfile.mkdtemp()
json.dump({"x": x, "y": y, "parcels": [dict(id=f"3.{i}", label="R1", addr=f"{100 + 2 * i} E MAIN AVE", lotSqFt=2000, landValue=50000,
                                             ring=capacity.pack_ring(sq, (cx, cy))) for i in range(4)]}, open(os.path.join(town_dir, f"{x}-{y}.json"), "w"))
EX = {f"T{i}": {"type": "Residential Building Permit", "address": f"{100 + 2 * i} E MAIN AVE, SPOKANE WA", "date": "2024-03-0" + str(i + 1),
                "title": "New SFR - Townhome Attached", "status": "CO Final"} for i in range(4)}
EX["X"] = dict(EX["T0"], address="900 E MAIN AVE", title="New SFR with attached garage")             # a house, not a townhome
EX["V"] = dict(EX["T0"], address="104 E MAIN AVE", status="Void")                                      # a void permit
EX["F"] = dict(EX["T0"], address="2 W ELM ST", date="2024-01-01")                                      # alone on its street
tc = pf.town_cases(EX, folder=town_dir)
check(len(tc) == 1 and tc[0]["units"] == 4 and tc[0]["type"] == "town" and tc[0]["built"] and tc[0]["p"]["lotSqFt"] == 8000
      and tc[0]["p"]["landValue"] == 200000 and tc[0]["filed"] == "2024-03-01", f"townhome permits grouped into one project of 4 on its parcels: {tc}")
check(pf.town_cases({k: v for k, v in EX.items() if k in ("T0", "T1", "X")}, folder=town_dir) == [], "fewer than 3 townhomes: no project")

import shutil
if shutil.which("node"):   # the real script on two real lots: it runs and scores them
    real = sorted(os.listdir(pf.CAPACITY))[len(os.listdir(pf.CAPACITY)) // 2]
    one = tempfile.mkdtemp()
    shutil.copy(os.path.join(pf.CAPACITY, real), one)
    lots = pf.random_lots(every=1, folder=one)[:2]
    got = pf.node("lottest.js", {"lots": [dict(lots[0], built=True, type="four", units=4)] + lots[1:], "variants": ["live", "measured", "profiles"]}, today)
    check(got and len(got["rows"]) == len(lots) and all("margin" in r[v] or "skip" in r[v] for r in got["rows"] for v in ("live", "measured", "profiles"))
          and got["bar"] == 0.15 and got["rows"][0]["live"].get("empty"), f"lottest.js scores real lots, both variants: {got and got['rows']}")

# Filing dates (issue 336: score each project at the conditions of the month it was proposed).
check(pf.filed_on({"filed": "2022-05-03", "permits": [{"opened": "2020-01-01"}]}) == "2022-05-03", "a permit case's own date")
check(pf.filed_on({"permits": [{"opened": "2024-02-29"}, {"opened": "0202-01-01"}],
                   "milestones": [{"date": "2023-06-03"}, {"date": "2019-01-01", "estimated": True}]}) == "2023-06-03",
      "the first permit or milestone; estimates and typos left out")
check(pf.filed_on({"permits": [], "milestones": []}) is None, "no date")
PD = [dict(PR[0], permits=[{"opened": "2023-04-02"}])]
seen = []
old_lot, pf.lot_of = pf.lot_of, lambda p, tiles: {"id": "x"}
bd = pf.backtest(PD, today, run_engine=lambda todo, d: seen.extend(t["on"] for t in todo) or
                 {"rows": [{"key": "a", "type": "walk", "units": 20, "asked": 20, "margin": 0.1, "verdict": "below",
                            "as": {"rates": "2023-04", "rents": "2023-04", "sales": "earliest"}}], "tune": {}})
pf.lot_of = old_lot
check(seen == ["2023-04-02"] and bd["rows"][0]["filed"] == "2023-04-02", "the filing date goes to the engine")
check(bd["conditions"] == {k: {"filing": 1} for k in ("rates", "rents", "sales")}, f"conditions counted: {bd['conditions']}")

# Dropped building-permit applications: placed by address (the city's map drops a dead permit's location).
RW = [{"key": "A", "outcome": "dead", "homes": 6, "repeated": False, "ids": ["P1"]},
      {"key": "B", "outcome": "built", "homes": 4, "repeated": False, "ids": ["P2"]},
      {"key": "C", "outcome": "applied", "homes": 9, "repeated": False, "ids": ["P3"]},
      {"key": "D", "outcome": "dead", "homes": 2, "repeated": False, "ids": ["P4"]},
      {"key": "E", "outcome": "dead", "homes": 40, "repeated": False, "ids": ["P5"]}]
RC = {"P1": {"addr": "1 E A ST"}, "P2": {"addr": "2 W B AVE"}, "P3": {"addr": "3 N C ST"}, "P4": {"addr": "4 S D ST"}, "P5": {"addr": "5 E E AVE"}}
pp = os.path.join(tempfile.mkdtemp(), "places.json")
looked = []
def geo(a, strict=False):
    looked.append(a)
    if a == "5 E E AVE":
        raise RuntimeError("down")
    return (47.66, -117.40, a) if a == "1 E A ST" else None
notes = pf.locate(RW, RC, path=pp, today=today, geocode=geo)
P = json.load(open(pp))
check(sorted(looked) == ["1 E A ST", "2 W B AVE", "5 E E AVE"], f"only testable projects are placed: {looked}")
check(P["1 E A ST"]["at"] == [-117.4, 47.66] and P["2 W B AVE"]["at"] is None and "5 E E AVE" not in P and notes == ["placed 1 of 3 permit project addresses"], "found, not found, and down (not recorded)")
looked.clear()
pf.locate(RW, RC, path=pp, today=today, geocode=geo)
check(looked == ["5 E E AVE"], "asked again only where the city didn't answer")
cases = pf.permit_cases(RW, RC, {"P2": {"lat": "47.7", "lng": "-117.3"}}, P, [{"permitNumbers": ["p2"], "buildingType": "Townhomes", "stories": 3}])
check([(c["id"], c["status"], c["buildingType"]) for c in cases] == [("permit:A", "Stalled", "Apartments"), ("permit:B", "Complete", "Townhomes")]
      and cases[1]["lat"] == 47.7, f"cases: dead as stalled, the site's building type when tracked, the map's point first: {cases}")

# The real engine on the frozen test lot: it runs, and every result is a margin and a verdict or a reason.
G = json.load(open(os.path.join(REPO, "tests", "fixtures", "proforma-golden.json")))
L = next(iter(G["lots"].values()))
# The futures test's ranges, measured (issue 336's hand-off): 10th to 90th percentile of what happened over the horizon.
fc = {"fit": {"2-4": {"build": {"mu": 2.3, "sigma": 0.5, "medianMonths": 10}, "review": {"mu": 1.0, "sigma": 1.0, "medianMonths": 2.7, "p": 0.7},
                      "buildPermits": 50, "permits": 70, "finished": 30}},
      "projects": [{"id": "x", "units": 20, "chance": 0.5, "p10": "2027-02-01", "p50": "2027-06-01", "p90": "2028-06-01"},
                   {"id": "gone", "units": 9, "chance": 1, "p10": "2020-01-01", "p50": "2020-02-01", "p90": "2020-03-01"}]}
months = {f"{2019 + i // 12}-{i % 12 + 1:02d}": {"t10": 0.02 + 0.001 * i} for i in range(96)}
rows = [{"month": m, "rent": 1000 + i, "real": 1000} for i, m in enumerate(sorted(months))]
sp = pf.spreads(fc, {"months": months}, rows, {"sales": []}, h=12)
bs = sp["build"]["2-4"]
check(bs["p10"] < bs["median"] < bs["p90"] and bs["lo"] == round(bs["p10"] - 10, 1) and bs["hi"] == round(bs["p90"] - 10, 1) and bs["finished"] == 30, f"construction spread from the fit: {bs}")
check(sp["review"]["2-4"]["issued"] == 0.7 and "finished" not in sp["review"]["2-4"], "review spread carries the share issued")
check(sp["rate"]["lo"] == sp["rate"]["hi"] == 0.012 and sp["rate"]["n"] == 84 and sp["rate"]["from"] == "2019-01" and not sp["rate"]["thin"], f"rate: 12 months of +0.1 point a month: {sp['rate']}")
check(sp["price"]["rent"]["hi"] == 0 and sp["price"]["sale"] is None, "rent after inflation: flat when rent rises with prices; no sales, no range")
check(pf.spreads(fc, {"months": dict(list(months.items())[:30])}, [], {}, h=12)["rate"]["thin"], "fewer than five separate stretches: thin")
check(pf.opening_share(fc["projects"][0], date(2027, 6, 1)) == 0.5 and pf.opening_share(fc["projects"][0], date(2026, 1, 1)) == 0
      and pf.opening_share(fc["projects"][0], date(2030, 1, 1)) == 1, "opening by date: through the forecast's percentiles")
P2 = [{"status": "Applied", "units": 20, "lat": 0.5, "lng": 0.5}, {"id": "x", "status": "Approved", "units": 20, "lat": 0.5, "lng": 0.5}, {"id": "gone", "status": "Complete", "units": 9, "lat": 0.5, "lng": 0.5}]
o = pf.submarkets(H, find, TR, P2, today, fc)["99901"]
check(0 < o["opening"]["12"] < o["opening"]["24"] <= 10 and o["houseLo"] <= 300000 <= o["houseHi"], f"competing deliveries: a half-likely 20 homes, none already open: {o['opening']}")
got = pf.engine([{"key": "g", "p": L["P"], "type": "walk", "units": 24, "floors": 3, "went": True}, {"key": "h", "p": L["P"], "type": "high", "units": 200, "went": False}], today)
if got is not None:
    res = got["rows"]
    check(got["tune"]["large"]["k"] is None and got["tune"]["large"]["n"] == 1, f"one project: too few to tune: {got['tune']}")
    check(isinstance(res[0].get("tuned"), float), "rows carry the tuned margin")
    check(set(res[0].get("checks") or {}) == {"fit", "return", "market", "financing", "resilience"}, f"rows carry the five checks: {res[0]}")
    check(isinstance(res[0].get("margin"), float) and res[0]["verdict"] in ("meets", "depends", "below", "short", "needs") and res[0]["asked"] == 24, f"engine: {res[0]}")
    check(res[1].get("skip"), "a type the lot can't take is skipped, with a reason")
    # At a past month (proforma/past.js): that month's rates, rents scaled by Zillow's index, and that year's sales.
    tmp = tempfile.mkdtemp()
    H = os.path.join(tmp, "rh.json")
    json.dump({"months": {"2023-06": {"sofr": 0.09, "t10": 0.09, "mortgage": 0.09}}}, open(H, "w"))
    B = os.path.join(tmp, "b.json")
    json.dump({"rentMonthly": {"rows": [{"month": "2023-06", "rent": 500}, {"month": "2026-10", "rent": 1000}]}}, open(B, "w"))
    S = os.path.join(tmp, "s.json")
    json.dump({"from": "2021-01-01", "to": "2026-12-09", "newSince": "2021-01-01", "sales": [[-117.4, 47.66, 300000, "h", "2023-01-05", 0]]}, open(S, "w"))
    one = [{"key": "g", "p": L["P"], "type": "walk", "units": 24, "floors": 3, "went": True}]
    base = pf.engine(one, today, {"history": S, "rateHistory": H, "benefits": B})["rows"][0]
    then = pf.engine([dict(one[0], on="2023-06-20")], today, {"history": S, "rateHistory": H, "benefits": B})["rows"][0]
    gone = pf.engine([dict(one[0], on="2023-06-20")], today, {"history": S, "rateHistory": os.path.join(tmp, "none.json"), "benefits": B})["rows"][0]
    check("as" not in base and then["as"] == {"rates": "2023-06", "rents": "2023-06", "sales": "2023-06"}, f"scored at June 2023: {then.get('as')}")
    check(then["margin"] < gone["margin"] < base["margin"], f"9% loans and half the rent score lower: {then['margin']} < {gone['margin']} < {base['margin']}")
    check(gone["as"]["rates"] == "today", "no rate history: today's rates")

print(f"test_performance: {ok} checks passed")
