"""costs.py (issue 324, step 5): the BLS materials index and construction pay are read from one API answer, checked
against the hand-checked values in proforma/cost-evidence.json, and written to data/costs.json; any odd or failed
answer keeps the last good file. The engine prefers the fresh figures and falls back to the hand-checked ones."""
import json, os, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO
sys.path.insert(0, REPO)
from datetime import date  # noqa: E402
import costs  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

CE = costs.seed(REPO)
S = CE["labor"]["series"]
def answer(ppi=171.6, ago=155.7, pay=(35.10, 42.80, 31.90), status="REQUEST_SUCCEEDED"):
    m = [{"year": "2026", "period": "M11", "value": str(ppi)}, {"year": "2026", "period": "M10", "value": "171.5"},
         {"year": "2025", "period": "M11", "value": str(ago)}, {"year": "2026", "period": "M13", "value": "1"}]
    o = lambda v: [{"year": "2026", "period": "A01", "value": str(v)}, {"year": "2025", "period": "A01", "value": "30.0"}]
    return {"status": status, "Results": {"series": [{"seriesID": CE["materials"]["series"], "data": m}] +
            [{"seriesID": S[k], "data": o(v)} for k, v in zip(("spokane", "seattle", "us"), pay)]}}

got = costs.parse(answer(), CE)
check(got["materials"] == {"series": "WPUIP231120", "observed": "2026-11", "value": 171.6, "yearAgo": 155.7}, f"latest month and a year before: {got['materials']}")
check(got["labor"] == {"observed": "2026-05", "spokane": 35.10, "seattle": 42.80, "us": 31.90}, f"the newest May with all three places: {got['labor']}")
for bad, why in ((answer(status="REQUEST_NOT_PROCESSED"), "a refused request"), (answer(ppi=400), "an index far off"), (answer(pay=(350, 42, 31)), "pay far off"),
                 ({"status": "REQUEST_SUCCEEDED", "Results": {"series": []}}, "no series")):
    try:
        costs.parse(bad, CE)
        check(False, f"{why} should fail")
    except ValueError:
        check(True, why)

with tempfile.TemporaryDirectory() as td:
    os.makedirs(os.path.join(td, "proforma")); os.makedirs(os.path.join(td, "data"))
    shutil.copy(os.path.join(REPO, "proforma", "cost-evidence.json"), os.path.join(td, "proforma"))
    out = os.path.join(td, "data", "costs.json")
    costs.run(date(2026, 12, 20), fetch=lambda ids, t: answer(), root=td)
    first = json.load(open(out))
    check(first["checked"] == "2026-12-20" and first["materials"]["value"] == 171.6, "a good answer is written")
    def boom(ids, t):
        raise OSError("api.bls.gov unreachable")
    check(costs.run(date(2027, 1, 20), fetch=boom, root=td) is None and json.load(open(out)) == first, "a failed fetch keeps the last good file")
    costs.run(date(2027, 1, 20), fetch=lambda ids, t: answer(ppi=999), root=td)
    check(json.load(open(out)) == first, "an odd answer keeps the last good file")

# The engine: fresh figures win when newer; the hand-checked ones stand in otherwise; the Spokane and eastern Washington
# ranges and the building-alone estimate come from the file.
js = """
const E = require(%s);
const CE = require(%s);
const m = { gfa: 10000, tdc: 2500000, hard: 1500000, park: 0 };
const a = E.costCheck(m, CE, "2026-12-15"), b = E.costCheck(m, CE, "2026-12-15", { materials: { observed: "2026-11", value: 180, yearAgo: 160 }, labor: { observed: "2024-05", spokane: 1, seattle: 2 } });
console.log(JSON.stringify({ a: { lo: a.lo, hi: a.hi, region: a.region, est: a.est, mat: a.materials.change, vs: a.labor.vsSeattle }, b: { mat: b.materials.change, vs: b.labor.vsSeattle } }));
""" % (json.dumps(os.path.join(REPO, "proforma", "engine.js")), json.dumps(os.path.join(REPO, "proforma", "cost-evidence.json")))
r = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
a, b = r["a"], r["b"]
check(a["lo"] < a["hi"] and a["region"][0] > a["hi"] and abs(a["est"][0] - a["lo"] * CE["share"]["construction"]) < 0.01, f"local, eastern Washington and building-alone ranges: {a}")
check(abs(a["mat"] - (CE["materials"]["value"] / CE["materials"]["yearAgo"] - 1)) < 1e-9 and abs(a["vs"] - CE["labor"]["spokane"] / CE["labor"]["seattle"]) < 1e-9, "hand-checked figures with no costs.json")
check(abs(b["mat"] - 0.125) < 1e-9 and abs(b["vs"] - a["vs"]) < 1e-9, "a newer costs.json wins; an older one doesn't")

# evidence.py hands the figures to the page; with no costs.json they're "unsupported" and the page falls back.
import evidence  # noqa: E402
with tempfile.TemporaryDirectory() as td:
    p = os.path.join(td, "costs.json")
    json.dump({"checked": "2026-12-20"} | costs.parse(answer(), CE), open(p, "w"))
    ev = evidence.cost_checks(evidence.read(p))
    check(ev["cost.materials"]["status"] == "observed" and ev["cost.materials"]["yearAgo"] == 155.7 and ev["cost.labor"]["seattle"] == 42.80
          and ev["cost.labor"]["observed"] == "2026-05", f"evidence items carry what the engine reads: {ev}")
    check(not evidence.check({"items": ev}, None), "and pass evidence.py's own checks")
none = evidence.cost_checks(None)
check(all(v["status"] == "unsupported" and not v["observed"] for v in none.values()), "no file: unsupported, no date, so the engine ignores them")

print(f"test_costs: {ok} checks passed")
