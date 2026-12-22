"""Fresh and accurate data: the last city filing on project pages and the map's
panel (issue 440), Corrections (443), and how current each source is (444)."""
import json, os, sys, tempfile
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright
import build, corrections, edits, milestones, pages, project_facts as F

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# ---- the last city filing: any permit, exact issue dates, not your own edits
def filed(**p):
    p = {"id": "x", "status": "Approved", "permits": [], **p}
    milestones.milestones_for(p, {}, {}, {}, {})
    return p.get("lastFiling")
PERMITS = [{"id": "B1BLDC", "type": "Commercial Building New", "opened": "2026-01-05"}, {"id": "E1ELEC", "type": "Electrical", "opened": "2026-03-17"}]
check(filed(permits=PERMITS) == "2026-03-17", "a trade permit is a filing")
check(filed(permits=PERMITS, lastActivity="2026-05-01", stageSource="edited by hand on 2026-05-01") == "2026-03-17", "your edit isn't")
check(filed(permits=PERMITS, lastActivity="2026-05-01", stageSource="city permit records") == "2026-05-01", "an incentive application is")
check(filed(plat={"finalDate": "2026-04-02"}) == "2026-04-02" and filed() is None, "a final plat is; nothing known, nothing said")
line = lambda **p: F.filing_line({"status": "Approved", "lastFiling": "2026-03-17", **p}, "2026-12-22")
check(line() == '<p class="track__fresh">Last city filing March 17, 2026. <b>Quiet for nine months.</b></p>', line())
check("Quiet" not in line(lastFiling="2026-06-23") and "six months" in line(lastFiling="2026-06-22"), "from six whole months")
check("Quiet for 12 months" in line(lastFiling="2025-12-22"), "numerals from 10")
check("Quiet" not in line(status="Stalled") and line(status="Complete") == "" and line(lastFiling="") == "", "stalled: the date only; complete or unknown: nothing")
check(line(lastFiling="2026-12-01", statusUpdated="2026-12-01") == "", "not said twice when the stage began that day")
check("Quiet for nine months" in line(statusUpdated="2026-03-17"), "...unless it has gone quiet since")
check(pages.content_key("a" + line()) == pages.content_key("a" + line().replace("nine", "ten")), "a month going by isn't a change to the page")

# ---- corrections
H = {"a": [{"at": "2026-12-15T10:00:00Z", "set": {"status": "Under Construction", "units": 12}, "was": {"status": "Approved", "units": 6}, "note": ""}],
     "b": [{"at": "2026-12-15T10:00:00Z", "set": {"name": "New", "stories": 3}, "was": {"name": "Old", "stories": None}, "note": ""},
           {"at": "2026-12-16T10:00:00Z", "set": {"units": 44}, "was": {"units": 52}, "note": "Kept my unit count over the city's 52"},
           {"at": "2026-12-17T10:00:00Z", "set": {"address": "1 E A St", "lat": None, "lng": None}, "was": {"address": "2 E A St", "lat": 47.6, "lng": -117.4}, "note": "From a reader (Dan), sent 2026-12-16"},
           {"at": "2026-12-20T10:00:00Z", "set": {"units": 9}, "was": {"units": 8}, "note": ""}],
     "c": [{"at": "2026-12-01T10:00:00Z", "set": {"units": 9}, "was": {"units": 8}, "note": ""},
           {"at": "2026-12-15T11:00:00Z", "set": {"lat": 47.65, "lng": -117.4}, "was": {"lat": 47.60, "lng": -117.4}, "note": ""},
           {"at": "2026-12-15T12:00:00Z", "set": {"lat": 47.6502, "lng": -117.4}, "was": {"lat": 47.65, "lng": -117.4}, "note": ""}]}
P = [{"id": k, "name": k.upper()} for k in "abc"]
got = {(r["project"], r["text"]) for r in corrections.from_edits(H, P, today=date(2026, 12, 21))}
check(got == {("a", "is under construction. It was shown as approved. It has 12 homes, not 6."),
              ("b", "is at 1 E A St. It was shown at 2 E A St. A reader told us."), ("c", "was drawn in the wrong place on the map.")}, got)
key = next(r["key"] for r in corrections.from_edits(H, P, today=date(2026, 12, 21)) if r["project"] == "a")
with tempfile.TemporaryDirectory() as d:
    json.dump({"project": f"correction-{key}", "at": "2026-12-21T00:00:00Z", "set": {"hidden": True}}, open(os.path.join(d, "20261221T000000Z-x.json"), "w"))
    check(edits.hidden_corrections(d) == {key} and not any(r["project"] == "a" for r in corrections.from_edits(H, P, {key}, date(2026, 12, 21))), "Hide drops one")
check({"plats", "portal", "finishDates", "county", "news"} <= set(build.source_dates()), build.source_dates())

# ---- in a browser: the panel and the page say the same; About; Corrections
site, *_ = make_site()
path = os.path.join(site, "projects.json")
data = json.load(open(path, encoding="utf-8"))
now = date.today()
data["builtAt"] = f"{now.isoformat()}T12:00:00+00:00"
back = lambda n: date(now.year - (now.month <= n), (now.month - n - 1) % 12 + 1, 1).isoformat()
spots = [p for p in data["projects"] if p["status"] == "Pre-Application" and p.get("lat")]
rows = dict(zip(("Pre-Application", "Under Construction", "Stalled", "Complete"), spots))   # the test copy lacks some stages
for status, p in rows.items():
    p["status"] = status
rows["Stalled"]["stalledFrom"] = "Pre-Application"
for p in rows.values():
    p["lastFiling"] = back(8)
recent = next(p for p in data["projects"] if p["status"] == "Applied" and p.get("lat"))
recent["lastFiling"] = back(1)
data["sourceDates"] = {"cityRecords": data["builtAt"], "plats": data["builtAt"], "weeklyReport": "2026-01-04", "county": now.isoformat()}
json.dump(data, open(path, "w", encoding="utf-8"))
pages.write_all(data["projects"], site, SITE, data.get("totals"), data.get("streetViewKey"), now.isoformat())
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site)
        for status, p in [*rows.items(), ("recent", recent)] if width == 1280 else []:
            said = []
            for url, root in ((f"/?p={p['id']}", "#detail"), (f"/p/{p['id']}/", "body")):
                pg.goto(SITE + url)
                pg.wait_for_selector(f"{root} .track")
                said.append(pg.evaluate("(r) => document.querySelector(r + ' .track__fresh')?.innerHTML ?? null", root))
            check(said[0] == said[1], f"{status}: the panel and the page agree {said}")
            check(said[0] is None if status == "Complete" else ("Quiet for eight months." in said[0]) == (status in ("Pre-Application", "Under Construction")), f"{status} {said[0]}")
        pg.goto(f"{SITE}/about.html")
        pg.wait_for_selector(".srcs")
        t = pg.locator(".srcs tbody tr").all_inner_texts()
        check(len(t) == 4, f"a row per source with a date, none without {t}")
        check("Up to date" in t[0] and "weeks behind" in t[2] and pg.locator(".srcs .is-late").count() == 1, t)
        pg.goto(f"{SITE}/corrections.html")
        pg.wait_for_selector("#corr li")
        check(pg.locator("#corr li").count() >= 8 and pg.locator("[data-hide]").count() == 0, "corrections listed; Hide only for the editor")
        check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), "fits")
        check(not errors, errors)
        pg.close()
    b.close()
print(f"{ok} checks passed")
