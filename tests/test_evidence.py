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

F = dict(uw=os.path.join(HERE, "uw-rents.json"), sales=os.path.join(HERE, "sales.json"), buyers=os.path.join(HERE, "buyers.json"))
E = ev.build(date(2026, 12, 14), F)
I = E["items"]
reg = json.load(open(os.path.join(REPO, "proforma", "register.json")))
check(E["version"] == 1 and E["built"] == "2026-12-14", "versioned and dated")
check(ev.check(E, reg) == [], ev.check(E, reg))
check(all(v["status"] in ev.STATUSES for v in I.values()), "every item has a status")

# Rents: one- and two-beds measured; studios and three-beds carried over by HUD's ratio, and say so.
UW = json.load(open(F["uw"])); U = UW["history"][UW["latest"]]["groups"]
fmr = json.load(open(os.path.join(REPO, "data", "proforma.json")))["rentLimits"]["fmr"]
check(I["rent.1"]["status"] == "observed" and I["rent.1"]["value"] == U["1br"]["rent"] and I["rent.1"]["n"] == U["1br"]["units"], "one-beds: the survey's own figure and count")
check("new construction" in I["rent.2"]["notFor"] and I["rent.2"]["expires"], "the survey says what it can't stand for, and when it goes stale")
check(I["rent.3"]["status"] == "proxy" and I["rent.3"]["n"] == 0 and abs(I["rent.3"]["value"] - U["2br"]["rent"] * fmr[3] / fmr[2]) < 0.01, "three-beds: a proxy, measured by no one")
check(I["rent.zip"]["status"] == "proxy" and "bridge" in I["rent.zip"]["warning"], "the ZIP adjustment flags its missing county-to-city bridge")

# Sales: too few to summarize means unsupported, never a median of three.
SL = json.load(open(F["sales"]))["sales"]
nc = sum(1 for r in SL if r[3] == "c")
check(I["sale.condo"]["n"] == nc and (I["sale.condo"]["status"] == "unsupported") == (nc < 5) and ("value" in I["sale.condo"]) == (nc >= 5), f"condos: {nc} sales")
h = I["sale.house"]
check(h["status"] == "observed" and h["lo"] <= h["value"] <= h["hi"] and isinstance(h["value"], int), "houses: median inside the middle half, whole dollars")
check("premium" in I["sale.new"]["notFor"], "new-home sales don't claim a premium")

# Our own placeholders are scenarios, never evidence.
check(all(v["status"] == "scenario" for k, v in I.items() if k.startswith("assume.")) and "assume.operations" in I, "placeholders are scenarios")

# Missing files: unsupported, and nothing invented.
none = ev.build(date(2026, 12, 14), dict(uw="/nonexistent", sales="/nonexistent", buyers="/nonexistent", market="/nonexistent"))["items"]
check(none["rent.1"]["status"] == "unsupported" and none["rent.3"]["status"] == "unsupported" and "value" not in none["rent.1"], "no survey: unsupported")
check(none["buyer.rate"]["status"] == "unsupported" and none["rent.zip"]["status"] == "unsupported", "no buyers or Zillow file: unsupported")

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
check(not any(r["state"] in ("calibrated", "validated") for r in reg["rows"]), "nothing claims calibrated or validated yet")

print(f"test_evidence: {ok} checks passed")
