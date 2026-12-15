"""Freshness you can see (issue 324, step 7): atlas_health.py and the card's "older than usual" note agree, because
both read the engine's own snapshot. Covers an empty cache, a failed source, a changed layout and a stale feed, and
in each the Atlas still prices a building (none breaks it). Hand-checked cost figures are flagged past their date."""
import json, os, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO, HERE
sys.path.insert(0, REPO)
import atlas_health as H  # noqa: E402

ok = 0


def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1


TODAY = "2026-12-15"
G = json.load(open(os.path.join(HERE, "fixtures", "proforma-golden.json")))
L = G["lots"]["b2418"]
GOOD = {"rates": {"sofr": 0.0418, "sofrOn": "2026-12-10", "t10": 0.0412, "t10On": "2026-12-09"},
        "market": dict(L["market"], month={"rent": "2026-10", "condo": "2026-10", "value": "2026-10"})}
PRICE = r"""
const E = require(process.argv[2]), f = JSON.parse(require("fs").readFileSync(process.argv[3], "utf8"));
const snap = E.snapshot(f.files, f.today), ctx = { snap, site: Object.assign({ P: f.P }, f.lot) };
const m = E.evaluate(E.settle({ type: "four", tenure: "rent", prog: "market", size: 950, units: 4, floors: 2, ov: {} }, ctx), ctx);
console.log(JSON.stringify({ tdc: m.tdc, margin: m.margin }));
"""


def site(files):
    """A copy of the repo's Atlas files, with these data files (None leaves one out; a string is written as is)."""
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, "data"))
    shutil.copytree(os.path.join(REPO, "proforma"), os.path.join(root, "proforma"))
    shutil.copy(os.path.join(REPO, "data", "proforma.json"), os.path.join(root, "data", "proforma.json"))
    for k, v in files.items():
        if v is not None:
            with open(os.path.join(root, H.FILES[k]), "w") as f:
                f.write(v if isinstance(v, str) else json.dumps(v))
    return root


def prices(root, today=TODAY):
    with tempfile.TemporaryDirectory() as d:
        js, fj = os.path.join(d, "p.js"), os.path.join(d, "f.json")
        open(js, "w").write(PRICE)
        json.dump({"files": H.load(root), "today": today, "P": L["P"], "lot": L["lot"]}, open(fj, "w"))
        r = subprocess.run(["node", js, os.path.join(root, "proforma", "engine.js"), fj], capture_output=True, text=True, timeout=60)
    check(r.returncode == 0, f"the engine runs: {r.stderr[-300:]}")
    m = json.loads(r.stdout)
    check(m["tdc"] > 100000 and -5 < m["margin"] < 5, f"and prices a fourplex: {m}")


def about(lines, word):
    return [x for x in lines if x.startswith(word)]


# Current: rates and Zillow fresh, nothing flagged for them.
root = site(GOOD)
lines = H.check(TODAY, root)
check(not about(lines, "Loan rates") and not about(lines, "Zillow rents"), f"fresh rates and Zillow aren't flagged: {lines}")
prices(root)

# An empty cache: no data files but proforma.json. Rates and Zillow are named; the Atlas still prices.
root = site({})
lines = H.check(TODAY, root)
check(about(lines, "Loan rates") and "no file" in about(lines, "Loan rates")[0] and about(lines, "Zillow rents"), f"empty cache: rates and Zillow named: {lines}")
check(about(lines, "The evidence file"), "and the evidence file")
prices(root)

# A failed source: the rates file is cut off mid-write.
root = site(dict(GOOD, rates='{"sofr": 0.04'))
lines = H.check(TODAY, root)
check(about(lines, "Loan rates") and not about(lines, "Zillow rents"), f"a broken rates file is named, Zillow isn't: {lines}")
prices(root)

# A changed layout: the rates file has new field names, so nothing in it is usable.
root = site(dict(GOOD, rates={"SOFR": {"value": 4.18, "date": "2026-12-10"}}))
lines = H.check(TODAY, root)
check(about(lines, "Loan rates") and "fallback" in about(lines, "Loan rates")[0], f"a changed layout falls back, and says so: {lines}")
prices(root)

# A stale feed: rates from November, Zillow from June.
root = site({"rates": dict(GOOD["rates"], sofrOn="2026-11-01", t10On="2026-11-01"), "market": dict(GOOD["market"], month={"rent": "2026-06", "condo": "2026-06", "value": "2026-06"})})
lines = H.check(TODAY, root)
check("2026-11-01" in about(lines, "Loan rates")[0] and "2026-06" in about(lines, "Zillow rents")[0], f"stale feeds named with their last date: {lines}")
prices(root)

# Hand-checked cost figures: due after their staleAfter date, quiet before.
check(not H.hand_checked(TODAY), "the public cost figures are current today")
with tempfile.TemporaryDirectory() as td:   # without data/costs.json: the repo's own copy is refreshed monthly
    os.makedirs(os.path.join(td, "proforma"))
    shutil.copy(os.path.join(REPO, "proforma", "cost-evidence.json"), os.path.join(td, "proforma"))
    late = H.hand_checked("2027-04-01", td)
check(len(late) >= 3 and all("due for a check" in x for x in late), f"the WSHFC figures are due in April 2027: {late}")
# costs.py's fresh BLS figures (issue 324, step 5) quiet the materials and pay checks; without them the hand-checked dates rule.
check(any("Materials price index (costs.py hasn't run)" in x for x in late), f"materials past its date, with no costs.py run, is due: {late}")
with tempfile.TemporaryDirectory() as td:
    os.makedirs(os.path.join(td, "proforma")); os.makedirs(os.path.join(td, "data"))
    shutil.copy(os.path.join(REPO, "proforma", "cost-evidence.json"), os.path.join(td, "proforma"))
    json.dump({"materials": {"observed": "2027-03"}, "labor": {"observed": "2026-05"}}, open(os.path.join(td, "data", "costs.json"), "w"))
    late2 = H.hand_checked("2027-04-01", td)
    check(not any("Materials" in x or "Construction pay" in x for x in late2) and len(late2) == len(late) - 1, f"fresh BLS figures aren't due: {late2}")
CE = json.load(open(os.path.join(REPO, "proforma", "cost-evidence.json")))
check(all(x["url"].startswith("https://") and x["observed"] < x["staleAfter"] and x["basis"] in ("allin", "building") for x in CE["items"]), "each figure has a link, a date and a basis")

# The card names the same sources: proforma.js lists every key the snapshot dates.
JS = open(os.path.join(REPO, "proforma.js"), encoding="utf-8").read()
p = H.prov(H.load(site(GOOD)), TODAY)
check(all(f" {k}: " in JS[JS.index("const STALE_NAME"):JS.index("function staleHtml")] for k in p), f"the card has a name for each dated source: {list(p)}")
check(set(p) <= set(H.NAMES), "and so does the health check")
print(f"test_atlas_health: {ok} checks passed")
