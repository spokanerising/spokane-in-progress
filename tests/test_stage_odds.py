"""stage_odds.py (issue 194, phase 0): addresses as keys, which pre-devs and
permits are housing, linking a pre-dev to its later permit (project, parcel,
address, a distinctive name), rates only over meetings old enough for the
whole window, and which projects the 18-month rule would stall (quiet
pre-devs; Applied with every permit dead; extended permits, plats and
stages that are merely behind left alone). No network."""
import json, os, sys, tempfile
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import stage_odds as so

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

# --- address keys ------------------------------------------------------------------------------
check(so.address_key("1234-1240 N Division Street, SPOKANE WA 99202 United States") == "1234 N DIVISION ST", "ranges and suffixes")
check(so.address_key("714 S HATCH ST, Spokane") == so.address_key("714 S Hatch St."), "case and punctuation")
check(so.address_key("0 N CHRONICLE ST, SPOKANE WA") is None, "vacant land (number 0) doesn't link")
check(so.address_key("") is None, "no address")

# --- housing ----------------------------------------------------------------------------------
pd = lambda title, desc="": {"type": "Pre-Development Conference", "title": title, "description": desc}
check(so.is_housing_predev(pd("Mallon Apartments", "Proposed 40 unit apartment building with parking")), "apartments with parking")
check(not so.is_housing_predev(pd("Smith SFR", "New single family home")), "a single house isn't")
check(not so.is_housing_predev(pd("Dental office", "New office building")), "an office isn't")
b = lambda t, title, desc="": {"type": t, "title": title, "description": desc}
check(so.is_housing_building(b("Commercial Building New", "Liberty Apartments", "New 3 story apartment building")), "new apartments")
check(not so.is_housing_building(b("Commercial Building New", "Garage Bldg 1", "Detached 6 unit garage")), "a garage with 6 units isn't homes")
check(so.is_housing_building(b("Commercial Building Remodel", "Collins Apartments Phase 1 - 2nd & 3rd floor build out")), "a remodel building out apartments")
check(not so.is_housing_building(b("Commercial Building Remodel", "Apartment bathroom remodel")), "a bathroom remodel isn't")
r = lambda title, desc: {"type": "Residential Building Permit", "title": title, "description": desc}
check(so.is_housing_building(r("New Duplex - Owner Builder", "New duplex with attached garages and a deck addition")), "a new duplex, whatever the description adds")
check(not so.is_housing_building(r("**VOID** Residential Basement Remodel and x3 Egress Windows", "")), "a basement remodel isn't")
check(so.outcome_of("Plan Review Extended") == "applied" and so.outcome_of("Expired") == "dead"
      and so.outcome_of("CO Final") == "built" and so.outcome_of("Issued") == "issued", "outcomes")

# --- linking and rates ---------------------------------------------------------------------------
tmp = tempfile.mkdtemp()
os.chdir(tmp)
os.makedirs("data")
ex = {"records": {
    # 1: same address, permit 5 months later
    "P1": {"type": "Pre-Development Conference", "date": "2022-01-10", "status": "Final", "address": "100 N A ST, SPOKANE WA",
           "title": "A Street Apartments", "description": "24 unit apartment building"},
    "B1": {"type": "Commercial Building New", "date": "2022-06-10", "status": "CO Final", "address": "100 N A ST, SPOKANE WA",
           "title": "A Street Apartments", "description": "New apartment building"},
    # 2: different addresses, same parcel through the city's map
    "P2": {"type": "Pre-Development Conference", "date": "2022-03-01", "status": "Final", "address": "200 N B ST, SPOKANE WA",
           "title": "B Street Townhomes", "description": "8 townhomes"},
    "B2": {"type": "Commercial Building New", "date": "2025-03-01", "status": "Issued", "address": "210 N B ST, SPOKANE WA",
           "title": "Corner Townhouses", "description": "New townhouse building, 8 units"},
    # 3: corner building, linked by a distinctive name
    "P3": {"type": "Pre-Development Conference", "date": "2023-02-01", "status": "Final", "address": "204 S WALL ST, SPOKANE WA",
           "title": "Zephyrine Building Apartments", "description": "Convert upper floors to apartments"},
    "B3": {"type": "Commercial Building Remodel", "date": "2023-08-01", "status": "Final Inspection Done", "address": "701 W 2ND AVE, SPOKANE WA",
           "title": "Zephyrine Apartments Phase 1 - 2nd & 3rd floor build out", "description": ""},
    # 4: nothing ever filed
    "P4": {"type": "Pre-Development Conference", "date": "2022-05-01", "status": "Final", "address": "400 N D ST, SPOKANE WA",
           "title": "D Street Multi-Family", "description": "Proposed 12 unit multi-family"},
    # 5: a permit filed long before the meeting doesn't count
    "P5": {"type": "Pre-Development Conference", "date": "2023-05-01", "status": "Final", "address": "500 N E ST, SPOKANE WA",
           "title": "E Street Apartments", "description": "Apartments"},
    "B5": {"type": "Commercial Building New", "date": "2021-01-01", "status": "CO Final", "address": "500 N E ST, SPOKANE WA",
           "title": "E Street Apartments", "description": "New apartments"},
    # 6: canceled meetings are left out
    "P6": {"type": "Pre-Development Conference", "date": "2022-05-01", "status": "Canceled", "address": "600 N F ST, SPOKANE WA",
           "title": "F Street Apartments", "description": "Apartments"},
    # an Applied project's permits
    "B7": {"type": "Commercial Building New", "date": "2024-02-21", "status": "Expired", "address": "700 N G ST, SPOKANE WA",
           "title": "G Apartments", "description": "New apartments"},
    "B8": {"type": "Commercial Building New", "date": "2024-01-01", "status": "Plan Review Extended", "address": "800 N H ST, SPOKANE WA",
           "title": "H Apartments", "description": "New apartments"},
    "B9": {"type": "Commercial Building New", "date": "2024-01-01", "status": "Issued", "address": "900 N I ST, SPOKANE WA",
           "title": "I Apartments", "description": "New apartments"},
}}
city = {"fetchedAt": "", "records": {
    "X1": {"type": "Mechanical Permit", "opened": "2024-01-01", "status": "Final", "address": "200 N B ST", "parcel": "111.1", "notes": "furnace"},
    "X2": {"type": "Mechanical Permit", "opened": "2024-01-01", "status": "Final", "address": "210 N B ST", "parcel": "111.1", "notes": "furnace"},
}}
projects = [
    {"id": "pre-quiet", "name": "Quiet", "status": "Pre-Application", "units": 12, "permitNumbers": ["P4"],
     "milestones": [{"date": "2022-05-01"}], "permits": []},
    {"id": "pre-fresh", "name": "Fresh", "status": "Pre-Application", "units": 6, "permitNumbers": [],
     "milestones": [{"date": "2026-10-01"}], "permits": []},
    {"id": "app-dead", "name": "Dead", "status": "Applied", "units": 18, "permitNumbers": ["B7"], "milestones": [], "permits": []},
    {"id": "app-ext", "name": "Extended", "status": "Applied", "units": 64, "permitNumbers": ["B8"], "milestones": [], "permits": []},
    {"id": "app-behind", "name": "Behind", "status": "Applied", "units": 78, "permitNumbers": ["B9"], "milestones": [], "permits": []},
    {"id": "app-plat", "name": "Plat", "status": "Applied", "units": 7, "stageSource": "city plat map: preliminary plat on file",
     "permitNumbers": [], "milestones": [], "permits": []},
]
json.dump(ex, open("data/accela-records.json", "w"))
json.dump(city, open("data/city-records.json", "w"))
json.dump(projects, open("projects.json", "w"))

records, projs = so.load()
linked, _ = so.link(records)
check(set(linked) == {"P1", "P2", "P3", "P4", "P5"}, f"housing meetings, canceled left out: {sorted(linked)}")
check([b["id"] for b in linked["P1"]["permits"]] == ["B1"] and "addr" in linked["P1"]["how"], "linked by address")
check([b["id"] for b in linked["P2"]["permits"]] == ["B2"] and linked["P2"]["how"] == ["parcel"], "linked by parcel through the city's map")
check([b["id"] for b in linked["P3"]["permits"]] == ["B3"] and linked["P3"]["how"] == ["name"], "linked by a distinctive name")
check(linked["P4"]["permits"] == [] and linked["P5"]["permits"] == [], "nothing, and nothing from before the meeting")

r = so.measure(records, projs, today=date(2026, 12, 5))
w = r["preApplication"]["windows"]
# 1 year: P1 (5 mo) and P3 (6 mo) moved; P2 took 3 years; P4, P5 didn't.
check(w["1"]["n"] == 5 and w["1"]["moved"] == 2, f"1-year window {w['1']}")
# 3 years: all five are old enough; P2's permit came 3 years and a day later, so it misses.
check(w["3"]["n"] == 5 and w["3"]["moved"] == 2, f"3-year window: {w['3']}")
check(not w["1"]["published"], "a group under 30 isn't published")
c2022 = next(c for c in r["preApplication"]["cohorts"] if c["year"] == 2022)
check(c2022["n"] == 3 and c2022["built"] == 1 and c2022["issued"] == 1 and c2022["noPermit"] == 1, f"2022 cohort {c2022}")

ws = r["wouldStall"]
check([x["id"] for x in ws["preApplication"]] == ["pre-quiet"], f"only the quiet pre-dev stalls: {ws['preApplication']}")
why = {x["id"]: x["why"] for x in ws["applied"]}
check(why.get("app-dead") == "all permits dead", f"every permit dead: {why}")
check("extended" in why.get("app-ext", ""), "an extended permit keeps it")
check("behind" in why.get("app-behind", ""), "an issued permit means the stage is behind, not stalled")
check(ws["appliedPlats"] == ["app-plat"] and "app-plat" not in why, "plats are left alone")

check("Under exploration" in so.report(r) and os.path.exists("data/stage-odds.json") is False, "report renders; measure writes nothing itself")
print(f"{ok} checks passed")
