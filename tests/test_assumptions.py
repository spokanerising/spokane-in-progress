"""Every number the Atlas pro forma uses has a row in proforma/assumptions.json (issue 324, step 1):
- each number in data/proforma.json is covered by exactly one row, and no row points at a number that's gone
- each row says what kind of number it is and how sure we are of it, with a source the card can show
- each row can be changed by the reader (a field in Your numbers), cites the law that sets it, or says why not yet;
  the count of numbers a reader can't change yet may only fall (Advanced mode, issue 363)
- each row's link to issue 336's register (proforma/register.json) exists
- the evidence file's copies of proforma.json blocks (assume.*) name blocks that exist."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

D = json.load(open(os.path.join(REPO, "data", "proforma.json")))
A = json.load(open(os.path.join(REPO, "proforma", "assumptions.json")))
REG = json.load(open(os.path.join(REPO, "proforma", "register.json")))
JS = open(os.path.join(REPO, "proforma.js"), encoding="utf-8").read()
EV = json.load(open(os.path.join(REPO, "data", "evidence.json")))

# The numbers, one path per field: a list of numbers (or a table) is one path ending in [].
paths = set()
def walk(x, p):
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return
    if isinstance(x, (int, float)):
        paths.add(p)
    elif isinstance(x, dict):
        for k, v in x.items():
            if not k.startswith("_") and k != "sources":
                walk(v, f"{p}.{k}" if p else k)
    elif isinstance(x, list):
        if all(isinstance(v, (int, float)) for v in x):
            paths.add(p + "[]")
        else:
            for v in x:
                walk(v, p + "[*]")
walk(D, "")
rows = A["rows"]
have = [r["path"] for r in rows]
check(len(have) == len(set(have)), "each path has one row: " + ", ".join(sorted({p for p in have if have.count(p) > 1})))
check(not paths - set(have), "numbers in data/proforma.json with no row in proforma/assumptions.json: " + ", ".join(sorted(paths - set(have))))
check(not set(have) - paths, "rows for numbers no longer in data/proforma.json: " + ", ".join(sorted(set(have) - paths)))

KINDS = {"cost", "market", "fee", "finance", "timing", "program", "design", "method", "law"}
TIERS = {"Spokane", "Wash.", "U.S.", "est", "law"}
OURS = {"placeholder", "setting", "backup"}   # our own figures: the card calls them est
STATUS = OURS | {"proxy", "observed", "calibrated", "validated", "rule"}
GROUPS = {r["items"] for r in REG["rows"]}
block = JS[JS.index("const FIELDS = ["):JS.index("const isPct")]
FIELDS = set(re.findall(r'\["(\w+)", "', block))
check(len(FIELDS) > 60, f"read the Your numbers fields from proforma.js ({len(FIELDS)})")
for r in rows:
    p = r["path"]
    check(r.get("what") and r.get("units") and r.get("source"), f"{p}: what it is, its units, and a source")
    check(r.get("kind") in KINDS and r.get("tier") in TIERS and r.get("status") in STATUS, f"{p}: kind, tier and status from the lists ({r.get('kind')}, {r.get('tier')}, {r.get('status')})")
    check((r["kind"] == "law") == (r["tier"] == "law"), f"{p}: laws, and only laws, have the tier law")
    check(r["status"] not in OURS or r["tier"] == "est", f"{p}: our own figure is labeled est on the card")
    check(r["tier"] != "est" or r["status"] in OURS, f"{p}: a number the card calls est is ours here")
    check(sum(k in r for k in ("field", "rule", "gap")) == 1, f"{p}: one of field (the reader can change it), rule (law), or gap (why not yet)")
    if "field" in r:
        check(r["field"] in FIELDS or r["field"] == "units", f"{p}: field {r['field']} is in Your numbers")
    if "gap" in r:
        check(r["gap"].startswith("Read-only: ") and len(r["gap"]) > 40, f"{p}: a read-only number says why ({r['gap'][:40]})")
    if "rule" in r:
        check(r["kind"] == "law", f"{p}: only laws cite a rule instead of a field")
    if "sourceKey" in r:
        check(r["sourceKey"] in D["sources"] and D["sources"][r["sourceKey"]][1] == r["source"], f"{p}: source {r['sourceKey']} matches data/proforma.json")
    if r.get("group"):
        check(r["group"] in GROUPS, f"{p}: group {r['group']} is in proforma/register.json")
    if "range" in r:
        lo, hi = r["range"]
        check(0 < lo < 1 < hi, f"{p}: a sensitivity range brackets today's value")

# Issue 324, step 6: every operating line is sourced, or a scenario with its range (low, high) around today's value.
for r in rows:
    if r["path"].startswith("operations.") and not r["path"].startswith("operations.perm"):
        if r["status"] == "placeholder":
            lo, hi = r.get("scenario") or (None, None)
            v = D["operations"][r["path"].split(".")[1]]
            check(lo is not None and lo <= v <= hi and lo < hi, f"{r['path']}: a scenario needs its range around {v}")
        else:
            check(r["tier"] == "Spokane" and r["status"] == "observed", f"{r['path']}: sourced in Spokane, or a scenario")

# The ratchet: numbers a reader can't change yet. Lower MOST_GAPS as Advanced mode (issue 363) adds fields.
MOST_GAPS = 31   # Dec 18 (issue 396, PR 7): 64 got fields; the 31 left are read-only, each with its reason. Before: 95
gaps = [r["path"] for r in rows if "gap" in r]
check(len(gaps) <= MOST_GAPS, f"{len(gaps)} numbers a reader can't change, up from {MOST_GAPS}: give the new ones a field")

# The evidence file copies some proforma.json blocks (assume.*): each must still exist.
for k in EV["items"]:
    if k.startswith("assume."):
        check(k[7:] in D, f"evidence {k} copies a block data/proforma.json no longer has")

# Issue 324, part 2: every figure of ours has been tried on the test lots (tools/flips.py --write), and nothing else.
for r in rows:
    check(("flips" in r) == (r["tier"] == "est") and 0 <= r.get("flips", 0) <= A["flips"]["lots"], f"{r['path']}: run python3 tools/flips.py --write")
    check(r["kind"] != "method" or r["status"] != "placeholder", f"{r['path']}: a model setting is a setting")

# Ranks from tools/sensitivity.py, if written, are 1..n without gaps.
ranks = sorted([r["rank"] for r in rows if "rank" in r] + [r["rank"] for r in A.get("live", [])])
check(ranks == list(range(1, len(ranks) + 1)), "sensitivity ranks run 1..n")

print(f"test_assumptions: {ok} checks passed ({len(rows)} rows, {len(rows) - len(gaps)} changeable or set by law, {len(gaps)} read-only, each with its reason)")
