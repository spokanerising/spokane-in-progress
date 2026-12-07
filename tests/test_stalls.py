"""stalls.py and the pieces of issue 194, phase 1 that sit elsewhere: 18
quiet months stall a project under exploration (to the day, with a timeline
entry and the What changed line); a hand-set stage counts as activity; dead
building permits stall an Applied project (city_records.assess), unless a
pre-dev came after them; a hand-marked stall comes back when the city files
something newer; a stage migrated from an old project file doesn't stop a
stall; plats are left alone; Stalled never counts as a forward move; and
Glen Dow's change of use reads as housing. No network."""
import os, sys
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import stalls, city_records as cr, changes, project_facts as F

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

TODAY = date(2026, 12, 5)
check(stalls.months_later(date(2025, 6, 5), 18) == date(2026, 12, 5), "18 months later")
check(stalls.months_later(date(2024, 8, 31), 18) == date(2026, 2, 28), "clamped to the month's end")

def rec(pid, t, opened, status="Final", kind=None):
    return {"id": pid, "type": t, "opened": opened, "status": status, "kind": kind or
            ("predev" if t == "Pre-Development Conference" else "building" if "Building" in t else "trade")}

records = {r["id"]: r for r in [
    rec("PD1", "Pre-Development Conference", "2025-06-04"),        # 18 months and a day before TODAY
    rec("PD2", "Pre-Development Conference", "2025-06-06"),        # a day short
    rec("PD3", "Pre-Development Conference", "2024-01-10"),
    rec("EL3", "Electrical Permit", "2026-10-01", "Issued"),        # trades aren't activity
    rec("PD4", "Pre-Development Conference", "2023-03-01"),
    rec("BP5", "Commercial Building New", "2024-02-21", "Expired"),
    rec("PD6", "Pre-Development Conference", "2024-02-01"),
    rec("BP6", "Commercial Building New", "2026-03-01", "Plan Review"),
    rec("PD7", "Pre-Development Conference", "2023-01-01"),
]}
exports = {"BP5": {"type": "Commercial Building New", "date": "2024-02-21", "status": "Expired", "expires": "08/08/2026"}}

def proj(pid, status, permits, source="city permit records: x", updated=""):
    return {"id": pid, "name": pid, "status": status, "_autoStatus": status, "permitNumbers": permits,
            "stageSource": source, "statusUpdated": updated}

ps = [
    proj("quiet", "Pre-Application", ["PD1"]),
    proj("fresh", "Pre-Application", ["PD2"]),
    proj("trades", "Pre-Application", ["PD3", "EL3"]),
    proj("handset", "Pre-Application", ["PD4"], "edited by hand on 2026-01-15", "2026-01-15"),
    proj("dead", "Stalled", ["BP5"]),
    dict(proj("backagain", "Stalled", ["PD6", "BP6"], "edited by hand on 2025-01-01", "2025-01-01"), _autoStatus="Applied"),
    dict(proj("migrated", "Applied", ["BP5"], "edited by hand on 2026-12-05", "2026-12-05"), _autoStatus="Stalled"),
    proj("plat", "Pre-Application", ["PD7"], "city plat map: preliminary plat on file"),
]
history = {"migrated": [{"file": "2026/12/20261205T084731Z-migrated-migrated.json", "set": {"status": "Applied"}}],
           "backagain": [{"file": "2025/01/x.json", "set": {"status": "Stalled"}}]}
notes = stalls.apply(ps, records, exports, today=TODAY, history=history)
by = {p["id"]: p for p in ps}

q = by["quiet"]
check(q["status"] == "Stalled" and q["stalledFrom"] == "Pre-Application" and q["stalledSince"] == "2026-12-04"
      and q["lastActivity"] == "2025-06-04", f"18 quiet months stall it: {q}")
check(by["fresh"]["status"] == "Pre-Application" and "stalledFrom" not in by["fresh"], "a day short doesn't")
check(by["trades"]["status"] == "Stalled" and by["trades"]["lastActivity"] == "2024-01-10", "trade permits aren't activity")
check(by["handset"]["status"] == "Pre-Application" and by["handset"]["lastActivity"] == "2026-01-15", "your stage edit counts as activity")
d = by["dead"]
check(d["status"] == "Stalled" and d["stalledFrom"] == "Applied" and d["stalledSince"] == "2026-08-08", f"dead permits: since the expiry {d}")
b = by["backagain"]
check(b["status"] == "Applied" and "stalledFrom" not in b and any("backagain" in n for n in notes),
      f"a hand stall comes back when the city files something newer: {b} {notes}")
m = by["migrated"]
check(m["status"] == "Stalled" and m["stalledFrom"] == "Applied", f"a migrated stage doesn't stop a stall: {m}")
check(by["plat"]["status"] == "Pre-Application", "plats are left alone")
check(all("_autoStatus" not in p for p in ps), "the internal note is removed")

# --- assess(): dead permits stall, unless a pre-dev came after ------------------------------------
def r(pid, t, opened, status):
    return {"id": pid, "type": t, "opened": opened, "status": status, "notes": "New apartments",
            "kind": "predev" if t.startswith("Pre") else "building", "housing": True, "parcel": "1", "lat": None, "lng": None}
stage, *_, ev = cr.assess([r("B", "Commercial Building New", "2024-02-21", "Expired")], [], {})
check(stage == "Stalled" and "expired" in ev[0], f"every building permit dead: {stage}")
stage, *_ = cr.assess([r("B", "Commercial Building New", "2024-02-21", "Withdrawn"),
                       r("P", "Pre-Development Conference", "2025-05-01", "Final")], [], {})
check(stage == "Pre-Application", "a pre-dev after the dead permit: being explored again")
stage, *_ = cr.assess([r("B", "Commercial Building New", "2024-02-21", "Plan Review Extended")], [], {})
check(stage == "Applied", "an extended permit is live")
check(stalls.dead_too_long([{"opened": "2023-01-01"}], today=TODAY) and not stalls.dead_too_long([{"opened": "2024-02-21"}], today=TODAY),
      "dead-permit projects leave the map 36 months after their last filing")

# --- Glen Dow (issue 194): homes named outright beat a deck or TI in the description -------------------
glen = "Basement: Convert space into a speakeasy loungeFirst Floor- restaurant, addition of 2nd floor deck. Third floor- convert into residential units"
check(cr.is_housing({"notes": glen, "type": "Commercial Change of Use"}), "Glen Dow's change of use is housing")
check(not cr.is_housing({"notes": "Detached 6 unit Garage", "type": "Commercial Building New"}), "a 6-unit garage still isn't")

# --- What changed and the timeline -----------------------------------------------------------------
check(changes.stage_line("Pre-Application", "Stalled", "Pre-Application") == "Stalled after exploring: no city filings in 18 months", "stall line")
check(changes.stage_line("Applied", "Stalled", "Applied") == "Stalled after applying: building permits expired or withdrawn", "dead-permit line")
check(changes.stage_line("Stalled", "Pre-Application").startswith("Back under exploration"), "coming back")
check(changes.stage_line("Stalled", "Applied") == "Moving again: applied", "moving again")
tl = F.timeline({"status": "Stalled", "stalledFrom": "Pre-Application", "statusUpdated": "2026-12-04", "stageSinceExact": True, "milestones": []}) if hasattr(F, "timeline") else ""
check(not tl or "Stalled after exploring: no city filings in 18 months" in tl, f"timeline's current-stage line: {tl[:200]}")

# --- What usually happens next (phase 3) -----------------------------------------------------------
odds = {"preApplication": {"windows": {"2": {"n": 255, "moved": 86, "rate": 0.337, "published": True}}},
        "stalledPreApplication": {"n": 128, "moved": 11, "rate": 0.086, "published": True},
        "applied": {"issuedShare": {"n": 763, "moved": 530, "rate": 0.695, "published": True}},
        "stalledApplied": {"n": 20, "moved": 5, "rate": 0.25, "published": False}}
line = lambda p: F.odds_block(p, odds)
check("About 1 in 3 housing proposals that meet with the city file for a building permit within two years." in line({"status": "Pre-Application"}), "exploring")
check("Fewer than 1 in 10 housing proposals quiet this long" in line({"status": "Stalled", "stalledFrom": "Pre-Application"}), "stalled exploring")
check("About 7 in 10 housing building permits filed in Spokane since 2020 were issued." in line({"status": "Applied"}), "applied")
check(line({"status": "Stalled", "stalledFrom": "Applied"}) == "", "a group under 30 isn't shown")
check(line({"status": "Approved"}) == "" and F.odds_block({"status": "Applied"}, {}) == "", "no line for other stages, or with no data")
check([F.odds_words(r) for r in (0.337, 0.086, 0.695, 0.232, 0.45)] == ["About 1 in 3", "Fewer than 1 in 10", "About 7 in 10", "About 1 in 4", "About 45%"], "plain fractions")
odds["stalledApplied"] = {"n": 220, "moved": 51, "rate": 0.232, "published": True}
check("About 1 in 4 housing permits that expired or were withdrawn was followed" in line({"status": "Stalled", "stalledFrom": "Applied"}), "1 in 4 … was")
odds["stalledApplied"]["rate"] = 0.4
check("About 2 in 5 housing permits that expired or were withdrawn were followed" in line({"status": "Stalled", "stalledFrom": "Applied"}), "2 in 5 … were")

print(f"{ok} checks passed")
