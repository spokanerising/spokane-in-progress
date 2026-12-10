"""Dates on project pages (Dec 2026 audit): permit issue dates from portal
exports, and stage dates checked against the records."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import milestones

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# Issue dates: a weekly report's is exact; an export's expiration less two years is an estimate.
exports = {"B1": {"status": "Issued", "expires": "04/21/2028", "date": "2024-01-17"},
           "B2": {"status": "Issued Extended", "expires": "04/21/2028", "date": "2024-01-17"},
           "B3": {"status": "Final Inspection Done", "expires": "05/01/2023", "date": "2022-03-01"},   # before the two-year rule
           "B4": {"status": "CO Final", "expires": "01/10/2026", "date": "2024-06-01"}}                # would predate its filing
weekly = {"B5": {"issue_date": "11/19/2026"}}
got = milestones.issue_dates(["B1", "B2", "B3", "B4", "B5"], weekly, exports)
check(got == {"B1": ("2026-04-22", True), "B5": ("2026-11-19", False)}, got)

# NODO Normandie: issued in April (the city's monthly report), not the day the site noticed.
p = {"id": "n", "autoAdded": True, "status": "Under Construction", "statusUpdated": "2026-11-28",
     "permits": [{"id": "B1", "type": "Commercial Building New", "status": "Issued", "opened": "2024-01-17"}],
     "permitNumbers": ["B1", "W1"]}
records = {"B1": {"id": "B1", "kind": "building", "opened": "2024-01-17", "parcel": "1"},
           "W1": {"id": "W1", "kind": "other", "type": "Water Meter Permit", "opened": "2026-10-15", "parcel": "1"}}
history = {"n": {"stage": "Under Construction", "since": "2026-11-28", "exact": True}}
milestones.add_milestones([p], records, {"1": list(records.values())}, {}, history, exports)
labels = {m["label"]: (m["date"], m["estimated"]) for m in p["milestones"]}
check(labels.get("Building permit issued") == ("2026-04-22", True), labels)
check(p["permits"][0]["issued"] == "2026-04-22", "the permit carries its issue date for What changed")
check(p["statusUpdated"] == "2026-10-15" and not p["stageSinceExact"],
      f"the records showed construction by Oct. 15: an estimate, not the day a rule changed: {p['statusUpdated']}")

# A change the build saw within two weeks of the record stands.
q = {"id": "q", "autoAdded": True, "status": "Applied", "statusUpdated": "2026-12-05",
     "permits": [{"id": "B9", "type": "Commercial Building New", "status": "Plan Review", "opened": "2026-11-30"}]}
milestones.add_milestones([q], {}, {}, {}, {"q": {"stage": "Applied", "since": "2026-12-05", "exact": True}})
check(q["statusUpdated"] == "2026-12-05" and q["stageSinceExact"], q)

# Glen Dow: in plan review since April, not since Dec. 5. The filing is the defining event: exact.
q = dict(q, statusUpdated="2026-12-05", permits=[dict(q["permits"][0], opened="2026-04-02")])
milestones.add_milestones([q], {}, {}, {}, {"q": {"stage": "Applied", "since": "2026-12-05", "exact": True}})
check(q["statusUpdated"] == "2026-04-02" and q["stageSinceExact"], q)

# Woodbee: Complete since its MFTE final certificate.
w = {"id": "w", "autoAdded": True, "status": "Complete", "statusUpdated": "2026-12-04", "permits": [],
     "incentives": [{"program": "mfte", "finalDate": "2026-11-13"}]}
milestones.add_milestones([w], {}, {}, {}, {"w": {"stage": "Complete", "since": "2026-12-04", "exact": True}})
check(w["statusUpdated"] == "2026-11-13" and w["stageSinceExact"], w)

# A hand-added project's date is Anthony's: never moved.
h = dict(q, id="h", autoAdded=False, statusUpdated="2026-12-05")
milestones.add_milestones([h], {}, {}, {}, {"h": {"stage": "Applied", "since": "2026-12-05", "exact": True}})
check(h["statusUpdated"] == "2026-12-05", h)
e = dict(q, id="e", edited=["status"], statusUpdated="2026-12-05")
milestones.add_milestones([e], {}, {}, {}, {"e": {"stage": "Applied", "since": "2026-12-05", "exact": True}})
check(e["statusUpdated"] == "2026-12-05", "a stage he set by hand keeps its date")
print(f"{ok} checks passed")
