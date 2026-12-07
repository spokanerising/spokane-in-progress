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

# On the page: grouped, five shown, the rest folded, the tracking date.
lines = [("2026-11-30", f"Building permit issued (B{i})") for i in range(4)] + [(f"2026-11-{20 - i:02d}", f"Line {i}") for i in range(6)]
html = F.changes_list(lines, "2026-11-26")
check("4 building permits issued" in html and html.count("<li>") == 7 and "All 7 changes" in html, html)
check("since Nov. 26, 2026" in html, "says when tracking began")
check(F.changes_list([]) == "", "nothing to say, no box")
print(f"{ok} checks passed")
