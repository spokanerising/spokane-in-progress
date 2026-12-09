"""changes.py (issue 164): what changed on each project between builds."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import changes
import project_facts as F

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

path = os.path.join(tempfile.mkdtemp(), "data", "project-changes.json")
def proj(**kw):
    p = {"id": "a", "status": "Applied", "units": 24,
         "permits": [{"id": "B1", "type": "Commercial Building New", "status": "Plan Review", "opened": "2026-03-01"},
                     {"id": "W1", "type": "Water Meter Permit", "status": "Pending", "opened": "2026-09-01"}]}
    p.update(kw)
    return p

d = changes.update([proj()], path, day="2026-11-27")
check(d["since"] == "2026-11-27" and not d["events"], "first run: nothing to compare, tracking starts")
d = changes.update([proj(), proj(id="b", permits=[{"id": "D9", "type": "Demolition", "status": "Issued", "opened": "2026-10-02"}])],
                   path, day="2026-11-28")
check(changes.lines_for(d, "b") == [("2026-11-28", "Added to the map"), ("2026-10-02", "Demolition permit filed (D9)")], changes.lines_for(d, "b"))
check(not changes.lines_for(d, "a"), "no change, no line")

a = proj(status="Approved", units=26)
a["permits"][0]["status"] = "Issued"; a["permits"][1]["status"] = "Issued"
d = changes.update([a], path, day="2026-11-30")
got = changes.lines_for(d, "a")
check(("2026-11-30", "Moved to approved") in got and ("2026-11-30", "Homes revised from 24 to 26") in got, got)
check(("2026-11-30", "Building permit issued (B1)") in got, "a building permit issued")
check(not any("W1" in t or "Water" in t for _, t in got), "utility permits stay out")
check(got == sorted(got, key=lambda x: x[0], reverse=True), "newest first")

a2 = dict(a, units=24)
d = changes.update([a2], path, day="2026-12-01")
check(not any(t.startswith("Homes revised") for _, t in changes.lines_for(d, "a")), "a count that goes back was a correction: both lines go")
a3 = dict(a2, units=30); changes.update([a3], path, day="2026-12-02")
a4 = dict(a3, units=32); d = changes.update([a4], path, day="2026-12-03")
check([t for _, t in changes.lines_for(d, "a") if t.startswith("Homes")] == ["Homes revised from 24 to 32"], "two steps read as one")

d = changes.update([proj(id="b", permits=[])], path, day="2026-12-04")     # a gone, b back
d = changes.update([proj(id="b", permits=[]), dict(a4)], path, day="2026-12-05")
check([t for _, t in changes.lines_for(d, "a")].count("Added to the map") == 0, "a project that comes back isn't 'added' again")
check(changes.lines_for(d, "a"), "its lines were kept while it was gone")

c = proj(id="c", status="Applied", permits=[{"id": "P1", "type": "Pre-Development Conference", "status": "Open", "opened": "2026-01-05"}])
changes.update([c], path, day="2026-12-06")
c["permits"][0]["status"] = "Final"
d = changes.update([c], path, day="2026-12-07")
check(("2026-12-07", "Pre-development conference held (P1)") in changes.lines_for(d, "c"), changes.lines_for(d, "c"))
c["status"] = "Pre-Application"
d = changes.update([c], path, day="2026-12-08")
check(("2026-12-08", "Stage changed back to under exploration") in changes.lines_for(d, "c"), "a step back says so")

# A permit that joins a project already issued (better matching, an export):
# not issued today. Dated by its known issue date, or no line at all.
e = proj(id="e")
changes.update([e], path, day="2026-12-09")
e2 = proj(id="e", permits=e["permits"] + [
    {"id": "B2", "type": "Commercial Building New", "status": "Issued", "opened": "2024-01-17", "issued": "2026-04-22"},
    {"id": "B3", "type": "Commercial Building New", "status": "Final Inspection Done", "opened": "2024-01-17"}])
got = changes.lines_for(changes.update([e2], path, day="2026-12-10"), "e")
check(("2026-04-22", "Building permit issued (B2)") in got, f"its real issue date: {got}")
check(not any(d == "2026-12-10" for d, _ in got), f"nothing dated the build day: {got}")
check(("2024-01-17", "Building permit filed (B3)") in got and not any("B3" in t and "finaled" in t for _, t in got), got)

# Once: old lines from the bug are redone.
old = os.path.join(tempfile.mkdtemp(), "old.json")
import json
json.dump({"since": "2026-11-26", "snapshot": {"f": {"status": "Approved", "units": 24, "permits": {"B7": "Issued", "D7": "Final"}}},
           "events": {"f": [["2026-11-30", "Building permit issued (B7)"], ["2026-11-30", "Demolition permit finaled (D7)"],
                            ["2026-11-28", "Moved to approved"]]}}, open(old, "w"))
f = proj(id="f", status="Approved", permits=[
    {"id": "B7", "type": "Commercial Building New", "status": "Issued", "opened": "2024-01-17", "issued": "2026-04-22"},
    {"id": "D7", "type": "Demolition", "status": "Final", "opened": "2024-02-01"}])
d = changes.update([f], old, day="2026-12-10")
check(changes.lines_for(d, "f") == [("2026-11-28", "Moved to approved"), ("2026-04-22", "Building permit issued (B7)")],
      changes.lines_for(d, "f"))
check(d["version"] == changes.VERSION, "redone once")
f["statusUpdated"] = "2026-04-22"          # milestones.py: the records showed Approved in April
check(changes.lines_for(d, "f", f) == [("2026-04-22", "Building permit issued (B7)")],
      "a stage move the page dates earlier isn't listed as news")

# On the page: grouped, five shown, the rest folded, the tracking date.
lines = [("2026-11-30", f"Building permit issued (B{i})") for i in range(4)] + [(f"2026-11-{20 - i:02d}", f"Line {i}") for i in range(6)]
html = F.changes_list(lines, "2026-11-26")
check("4 building permits issued" in html and html.count("<li>") == 7 and "All 7 changes" in html, html)
check("since Nov. 26, 2026" in html, "says when tracking began")
check(F.changes_list([]) == "", "nothing to say, no box")
print(f"{ok} checks passed")
