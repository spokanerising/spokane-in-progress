"""The frozen replay of today's Atlas recommendations (public data plan, session 1): tools/replay.py runs the card's
search and pick (proforma/replay.js on proforma/engine.js) on fixed lots with frozen inputs (tests/fixtures/replay/):
- two offline runs agree, match the frozen baseline, and change no file in the repository
- every lot reports its leading and alternative designs with beds, stalls, revenue, cost, margin, target and land
- a lot where nothing fits says why; synthetic lots are never counted as observed
- missing evidence falls back and says so; a missing scoring report is "unmeasured", never zero
- the register audit and the nine-package crosswalk are there, and the session 5 scoring rules are frozen"""
import hashlib, json, os, subprocess, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

def run(*args, code=0):
    r = subprocess.run([sys.executable, "tools/replay.py", *args], cwd=REPO, capture_output=True, text=True, timeout=600)
    assert r.returncode == code, (r.stdout + r.stderr)[-3000:]
    return json.loads(r.stdout) if "--json" in args else r.stdout

status = lambda: subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True).stdout
before = status()
a, b = run("--json"), run("--json")
check(a == b, "two offline runs agree")
out = run("--check")
check("matches the frozen baseline" in out, out)
check(status() == before, "the replay changes no file in the repository")

L = {q["key"]: q for q in a["lots"]}
check(len([q for q in a["lots"] if q["observed"]]) == 9 and all(not q["observed"] for q in a["lots"] if q["synthetic"]),
      "nine observed lots (issue 381's eight and 817 S Perry); synthetic ones are not observed")
check("817 S PERRY ST" in L and "synthetic:west-central-12000" in L and L["synthetic:west-central-12000"]["site"]["lotSqFt"] == 12000,
      "817 S Perry and the 12,000 sq. ft. West Central exercise are in the set")
NEED = ("type", "tenure", "units", "beds", "stalls", "cost", "margin", "target", "maxLand", "evidence", "checks")
for q in a["lots"]:
    if q.get("skip"):
        continue
    d = q["leading"]
    check(all(k in d for k in NEED) and sum(d["beds"]) == d["units"], f"{q['key']}: the leading design has every field, beds add up")
    check((d["rentMonth"] or 0) > 0 if d["tenure"] == "rent" else (d["salePerHome"] or 0) > 0, f"{q['key']}: revenue is there")
    check(q["tested"] >= q["left"]["priced"] > 0, f"{q['key']}: candidate counts")
nf = L["synthetic:no-fit"]
check(nf["skip"] == "no building type fits" and nf["excluded"] and all(x["why"] for x in nf["excluded"]), "the no-fit lot says why for every type")
check(a["run"]["missing"] == [] and a["scoring"]["lots"]["state"] == "unmeasured", "frozen inputs complete; performance-lots.json unmeasured (not on main)")

# Missing evidence: the engine falls back, the report says so, and nothing reads as zero.
m = run("--json", "--without", "evidence")
check(m["run"]["missing"] == ["evidence"] and m["run"]["dates"]["evidence"]["live"] is False, "missing evidence is listed")
check(m["register"]["engineRead"] == {} and m["scoring"]["check.proforma"]["state"] == "unmeasured", "no evidence read, no score invented")
p0, p1 = a["lots"][0]["leading"], m["lots"][0]["leading"]
check(p1["evidence"]["cost"]["id"] == "assume.types" and p0["evidence"]["cost"]["id"].startswith("cost.sqft."), "cost falls back to the stated type figure")
check(all((x.get("leading") or {}).get("margin") is not None for x in m["lots"] if not x.get("skip")), "every lot still gets an answer")
u = run("--json", "--without", "pick")
check(u["scoring"]["pick"]["state"] == "unmeasured" and "order" not in u["scoring"]["pick"] and u["lots"] == a["lots"],
      "a missing pick report is unmeasured and changes no recommendation")

R = a["register"]
check(R["engineRead"] and isinstance(R["readNotInRegister"], list) and "tuneCost" in R, "register audit")
W = a["workPackages"]
check(sorted(W) == list("ABCDEFGHI") and all(set(w["calls"]) <= {"existing", "corrected", "scenario", "deferred"} for w in W.values()),
      "all nine work packages crosswalked")
with open(os.path.join(REPO, "proforma", "scoring.json"), "rb") as f:
    h = hashlib.sha256(f.read()).hexdigest()[:16]
check(h == "9257e24d4490ecb4" and a["rules"]["sha"] == h, f"session 5 scoring rules frozen (sha {h}): change proforma/scoring.json only on purpose")
print(f"test_replay: {ok} checks passed")
