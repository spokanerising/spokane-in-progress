"""finals.py: which buildings are finished and when, from the city's permits
and SRTC's finish dates; multi-building projects you added permits to; and
finished homes at a project's address, for /admin/. No network."""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO); sys.path.insert(0, HERE)
import changes
import finals
import houses
import housing_types
import latest
import project_facts

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

RES, COM = "Residential Building Permit", "Commercial Building New"
def rec(pid, notes, status="CO Final", address="100 E ELM ST", opened="2024-03-01", typ=RES, housing=True, **kw):
    return {"id": pid, "type": typ, "notes": notes, "status": status, "address": address, "opened": opened, "parcel": "",
            "lat": 47.6605, "lng": -117.3995, "aca": f"https://aca.test/{pid}", "kind": "building", "housing": housing, **kw}
def by_id(*records):
    return {r["id"]: r for r in records}
def project(pid="p1", ids=(), records=None, **kw):
    p = {"id": pid, "name": "Elm Homes", "address": "100 E Elm St", "status": "Under Construction",
         "statusUpdated": "2026-12-01", "units": 4, "unitsSource": "permit description", "permitNumbers": list(ids),
         "permits": [{"id": i, **{k: (records or {}).get(i, {}).get(k, "") for k in ("type", "status", "opened")}} for i in ids],
         "fields": [{"label": "Stage", "value": "Under Construction"}], "milestones": []}
    return {**p, **kw}
def run(records, days=None, **kw):
    p = project(records=records, **kw)
    notes = finals.stages([p], records, {}, {}, {}, days or {})
    finals.dates([p], records, {}, {}, days or {})
    return p, notes

# ---- SRTC ------------------------------------------------------------------
check(finals.day_of("2025-04-16") == finals.day_of("4/16/2025") == "2025-04-16", "both of SRTC's date formats")
check(finals.day_of("2008") == "" and finals.day_of(None) == "", "a year alone isn't a day")
cache = os.path.join(tempfile.mkdtemp(), "f.json")
pages = [{"features": [{"attributes": {"Permit_Number": "b1bldr ", "Final_Date": "04/16/2025", "Units": 2}}], "exceededTransferLimit": True},
         {"features": [{"attributes": {"Permit_Number": "B2BLDR", "Final_Date": "2024-01-02", "Units": 1}}]}]
got, notes = finals.fetch(get=lambda q: pages[1 if q["resultOffset"] else 0], path=cache)
check(got == {"B1BLDR": ["2025-04-16", 2], "B2BLDR": ["2024-01-02", 1]} and not notes, "every page is read")
finals.save([project(ids=["B1BLDR"])], got, cache)
check(json.load(open(cache)) == {"B1BLDR": ["2025-04-16", 2]}, "only our projects' permits are kept")
def down(_):
    raise OSError("down")
got, notes = finals.fetch(get=down, path=cache)
check(got == {"B1BLDR": ["2025-04-16", 2]} and len(notes) == 1, "SRTC down: the saved dates, and a note")

# ---- buildings -------------------------------------------------------------
R = by_id(rec("A1", "Elm Bldg A", typ=COM, fullNotes="New 45 unit 3 story apartment building."),
          rec("A2", "Elm Bldg B", "Issued", typ=COM, fullNotes="New 4 unit residential building."),
          rec("A3", "Elm Garage #1", typ=COM, housing=False), rec("A4", "Elm - Carport #2", typ=COM, housing=False),
          rec("A5", "Elm Clubhouse", typ=COM, housing=False), rec("A6", "Elm Bldg C", "Withdrawn", typ=COM),
          rec("H1", "HIFUMI-EN - Apartment - Bldg #1", typ=COM, fullNotes="New 3 story building. Residential (47), Assembly, and Storage."),
          rec("H4", "HIFUMI-EN - Maintenance- Bldg #4", typ=COM, housing=False),
          rec("U1", "Life on 30th: New ADU with Garage 1 of 4", housing=False))
def built(*ids):
    return [(b["id"], b["homes"], b["done"]) for b in finals.buildings(project(ids=ids, records=R), R, {}, {}, {})]
check(built("A1", "A2", "A3", "A4", "A5", "A6") == [("A1", 45, True), ("A2", 4, False)],
      "garages, carports, the clubhouse and a dead permit aren't buildings with homes")
check(built("H1", "H4", "U1") == [("H1", 47, True), ("U1", 1, True)], "homes in the permit's words; an ADU with a garage is a home")

# ---- a project you added permits to ----------------------------------------
p, notes = run(R, ids=["A1", "A2"], units=45, edited=["addPermits"], stageSource="city permit records: 1 of 1 buildings finaled")
check(p["units"] == 49 and p["homesDone"] == 45, "the added building's homes count, and 45 of 49 are finished")
check(p["buildingsDone"] == [1, 2] and project_facts.homes_done(p) == ("45 of 49", " homes finished, in 1 of 2 buildings"), "the page says so")
track = project_facts.stage_track(p).split("</div>")[0]
check(track.count("<span class=") == 5 and "--done:92%" in track and "45 of 49" in track.split(">")[0], "five bars, the last 92% full, and read aloud")
check(project_facts.homes_done(dict(p, status="Complete")) is None, "not once it's Complete")
check(p["stageSource"].endswith("1 of 2 buildings finaled") and any("45 to 49" in n for n in notes), "and the notes say so")
check(housing_types.classify(p) == "Apartments", "a 45-home building is apartments, whatever the permits average")
housing_types.classify_all([p])
check("_largest" not in p, "and the working field is never published")
p, _ = run(R, ids=["A1", "A2"], units=60, edited=["addPermits", "units"])
check(p["units"] == 60 and "homesDone" not in p, "a typed count stays; no share is shown when the buildings don't add up to it")
p, _ = run(R, ids=["A1", "A2"], units=45)
check(p["units"] == 45, "no permits added: the count is left alone")

D = by_id(rec("D1", "New Duplex"), rec("D2", "New Duplex", address="104 E ELM ST"))
days = {"D1": ["2025-05-01", 2], "D2": ["2025-06-10", 2]}
p, _ = run(D, days, ids=["D1", "D2"], status="Stalled", units=16, edited=["addPermits", "status"],
           unitsSource="city monthly permit report (as of 2026-03-01)")
check((p["status"], p["units"], p["statusUpdated"], p["stageSinceExact"]) == ("Complete", 4, "2025-06-10", True),
      "finished buildings take a stalled project to Complete, with their own homes and finish date")
check([m["label"] for m in p["milestones"]] == ["First of 2 buildings finished", "Last of 2 buildings finished"], "both ends on the timeline")
check(p["permits"][0]["finaled"] == "2025-05-01", "each permit has its own finish date")
ISSUED = by_id(rec("I1", "New Duplex", "Issued"), rec("I2", "New Duplex", "Issued"))
for was, then in (("Pre-Application", "Approved"), ("Stalled", "Stalled"), ("Complete", "Complete")):
    p, _ = run(ISSUED, ids=["I1", "I2"], status=was, edited=["addPermits", "status"])
    check(p["status"] == then, f"issued permits added to a {was} project: {then}")

# ---- finish dates ----------------------------------------------------------
for edited, day in (([], "2025-05-01"), (["status"], "2025-05-01"), (["status", "statusUpdated"], "2026-12-01")):
    p, _ = run(D, days, ids=["D1"], status="Complete", units=2, edited=edited)
    check(p["statusUpdated"] == day, f"Complete is dated the day it was finished, unless you typed a date ({edited})")
p, _ = run(D, {"D1": days["D1"]}, ids=["D1", "D2"], status="Complete")
check(p["statusUpdated"] == "2026-12-01" and p["milestones"] == [], "one building without a date: nothing is guessed")
line = changes.done_line({"id": "D1", "type": RES, "finaled": "2025-05-01"}, "CO Final", None)
check(line and line[0] == "2025-05-01", "What changed dates it the day it was finished")
before, pending = {"status": "Under Construction", "stalledFrom": "", "units": 2, "docs": [], "permits": {}}, {}
for day in ("2026-12-21", "2026-12-22"):
    posts = latest.noticed(before, project(status="Complete", statusUpdated="2025-05-01", stageSinceExact=True), pending, day)
    check(not [x for x in posts if x["kind"] in ("finished", "homes")], "an old finish is a correction, not news")

# ---- townhomes on a short plat ---------------------------------------------
ring = [[[-117.40, 47.66], [-117.399, 47.66], [-117.399, 47.661], [-117.40, 47.661], [-117.40, 47.66]]]
site = {"key": "elm", "name": "Elm Townhomes Short Plat", "displayName": "Elm Townhomes", "type": "SP", "lots": 6, "sf": 10, "mf": 0,
        "units": 10, "updated": "", "finalDate": "2024-01-29", "auditorDoc": "", "hasPreliminary": False, "rings": ring,
        "point": (47.6605, -117.3995), "address": "100 E ELM ST", "parcel": "1.1"}
def plat(records):
    items = houses.finished_attached(records, [site], set(), lambda r: 1)
    return houses.short_plat_projects([site], items, [], lambda h, i, s, f: f, {},
                                      previous_by_id={"plat-elm-townhomes": {}})[0][0]
T = by_id(*(rec(f"T{n}", "New Townhouse - One family house attached", fullNotes=f"New Townhome - {n} of 5 townhomes") for n in range(1, 6)))
q = plat(T)
check((q["status"], q["units"], len(q["permits"])) == ("Complete", 5, 5), "five of five townhomes finished: Complete, with 5 homes")
q = plat({k: T[k] for k in ("T1", "T2")})
check((q["status"], q["units"]) == ("Under Construction", 10), "two of five: still under construction")
check(plat(by_id(rec("E", "New townhomes", typ="Electrical Permit-New")))["status"] == "Approved", "an electrical permit isn't a finished building")

# ---- address matches, for /admin/ ------------------------------------------
S = by_id(rec("S0", "New Duplex", opened="2021-03-01"), rec("S1", "New Duplex"), rec("S2", "New Duplex", address="106 E ELM ST"),
          rec("S3", "New Duplex", address="900 E ELM ST"), rec("S4", "New Duplex", address="108 E ELM ST", opened="2025-03-01"),
          rec("S5", "New Duplex", "Issued", address="102 E ELM ST"), rec("S6", "Alteration to Dwelling Unit", housing=False))
quiet = project(status="Stalled", permits=[{"id": "PD", "type": "Pre-Development Conference", "opened": "2023-03-17"}])
def suggest(*projects, **kw):
    return finals.suggest(list(projects), S, {}, {}, {"S1": ["2024-11-27", 2]}, **kw)
rows = suggest(quiet)
check(len(rows) == 1 and rows[0]["permits"] == ["S1", "S2"] and rows[0]["units"] == 4,
      "the same filing on the same block; not an older building, one down the street, a later filing or a remodel")
check(rows[0]["partOf"] == {"id": "p1", "name": "Elm Homes"} and "kind" not in rows[0] and rows[0]["date"] == "2024-11-27",
      'it lands in /admin/\'s "Part of a project on the map?"')
check(quiet["status"] == "Stalled", "and changes nothing by itself")
check(suggest(quiet, skipped=["S1"]) == [], "skipped for good")
check(suggest(quiet, project("p2", ids=["S1", "S2"], records=S, address="")) == [], "not one another project lists")
check(suggest(dict(quiet, status="Complete")) == [], "nothing to ask about a finished project")

print(f"test_finals: {ok} checks passed")
