"""edits.py: edits from the site applied on top of the build. No browser needed."""
import copy, json, os, sys, tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import edits  # noqa: E402

STAGES = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete"]


def normalise(value):
    for s in STAGES + ["Stalled"]:
        if str(value).lower() == s.lower():
            return s
    return None


def rank(stage):
    return STAGES.index(stage) if stage in STAGES else -1


BASE = [
    {"id": "city-b1bldc", "name": "Corner Flats", "address": "1 W Main", "status": "Applied",
     "statusUpdated": "2026-01-01", "stageSource": "city", "units": 44, "unitsSource": "city permit report",
     "stories": 4, "permitNumbers": ["B1BLDC", "B1PDEV"], "autoAdded": True, "lat": 47.66, "lng": -117.42,
     "imageUrl": "", "docUrl": "", "sourceUrls": [],
     "fields": [{"label": "Stage", "value": "Applied", "kind": "text"},
                {"label": "Housing units", "value": "44", "kind": "text"},
                {"label": "Permit application", "value": "https://x", "kind": "link"},
                {"label": "Source", "value": "City records", "kind": "text"}]},
    {"id": "hand-row", "name": "Hand Row", "status": "Approved", "_cityStage": "Under Construction",
     "permitNumbers": ["B2BLDC"], "fields": [], "units": None},
    {"id": "other", "name": "Other", "status": "Applied", "_cityStage": None,
     "permitNumbers": ["B3BLDC"], "fields": []},
]

checks = 0


def run(files):
    with tempfile.TemporaryDirectory() as d:
        for i, edit in enumerate(files):
            sub = os.path.join(d, "2026", "11")
            os.makedirs(sub, exist_ok=True)
            with open(os.path.join(sub, f"{i:03d}.json"), "w") as h:
                h.write(edit if isinstance(edit, str) else json.dumps(edit))
        out, warnings = edits.apply(copy.deepcopy(BASE), normalise, rank, edits_dir=d)
    return {p["id"]: p for p in out}, warnings


def check(cond, what):
    global checks
    if not cond:
        sys.exit(f"FAIL: {what}")
    checks += 1


def label(p, name):
    return next((f["value"] for f in p["fields"] if f["label"] == name), None)


# No edits: nothing changes except the internal note is removed.
out, w = run([])
check(not w, "no warnings without edits")
check("_cityStage" not in out["hand-row"], "_cityStage removed")
plain = copy.deepcopy(BASE[0])
check(out["city-b1bldc"] == plain, "untouched project is unchanged")

# Units and a new detail field, in the right place.
out, w = run([{"project": "city-b1bldc", "at": "2026-11-27T09:00:00Z",
               "set": {"units": "1,048", "sqft": 90000, "developer": "Acme"}}])
p = out["city-b1bldc"]
check(p["units"] == 1048 and label(p, "Housing units") == "1,048", "units edited")
check(p["unitsSource"] == "edited by hand on 2026-11-27", "units source note")
labels = [f["label"] for f in p["fields"]]
check(labels == ["Stage", "Housing units", "Floor area", "Developer", "Permit application", "Source"],
      f"detail order {labels}")
check(p["edited"] == ["developer", "sqft", "units"], "edited list")

# Later edit wins; unset goes back to automatic.
out, w = run([{"project": "city-b1bldc", "at": "2026-11-27T09:00:00Z", "set": {"units": 50, "stories": 6}},
              {"project": "city-b1bldc", "at": "2026-11-28T09:00:00Z", "set": {"units": 52}, "unset": ["stories"]}])
p = out["city-b1bldc"]
check(p["units"] == 52 and p["stories"] == 4, "later wins, unset restores")

# Files are applied by time, not file name.
out, w = run([{"project": "city-b1bldc", "at": "2026-11-29T00:00:00Z", "set": {"units": 60}},
              {"project": "city-b1bldc", "at": "2026-11-28T00:00:00Z", "set": {"units": 59}}])
check(out["city-b1bldc"]["units"] == 60, "ordered by time")

# Stage: your stage sticks...
out, w = run([{"project": "city-b1bldc", "at": "2026-11-27T10:00:00Z", "set": {"status": "complete"}}])
p = out["city-b1bldc"]
check(p["status"] == "Complete" and label(p, "Stage") == "Complete", "stage edited")
check(p["statusUpdated"] == "2026-11-27" and p["stageSource"].startswith("edited"), "stage date and source")
# ...but the city moves it forward, never back.
out, w = run([{"project": "hand-row", "at": "2026-11-27T10:00:00Z", "set": {"status": "Applied"}}])
check(out["hand-row"]["status"] == "Under Construction", "city moves an edited stage forward")
check(any("moved" in x or "shown as" in x for x in w), "warning when city moves it")
check("status" not in out["hand-row"].get("edited", []), "not marked edited when city wins")
out, w = run([{"project": "hand-row", "at": "2026-11-27T10:00:00Z", "set": {"status": "Stalled"}}])
check(out["hand-row"]["status"] == "Stalled", "Stalled is never moved")
out, w = run([{"project": "city-b1bldc", "at": "2026-11-27T10:00:00Z", "set": {"status": "Pre-Application"}}])
check(out["city-b1bldc"]["status"] == "Applied", "auto project: city stage still the floor")

# Hide, and un-hide with a later edit.
out, w = run([{"project": "other", "at": "2026-11-27T10:00:00Z", "set": {"hidden": True}}])
check("other" not in out, "hidden")
out, w = run([{"project": "other", "at": "2026-11-27T10:00:00Z", "set": {"hidden": True}},
              {"project": "other", "at": "2026-11-28T10:00:00Z", "unset": ["hidden"]}])
check("other" in out, "un-hidden")

# The id changed: found by permit number. No match: a warning, not a crash.
out, w = run([{"project": "city-b1pdev", "permits": ["B1PDEV"], "at": "2026-11-27T10:00:00Z", "set": {"units": 7}}])
check(out["city-b1bldc"]["units"] == 7, "found by permit number")
import review_queue  # noqa: E402
review_queue.reset()
out, w = run([{"project": "gone", "permits": ["ZZZ"], "at": "2026-11-27T10:00:00Z", "set": {"units": 7}}])
orphans = [i for i in review_queue.ITEMS if i["kind"] == "orphan"]
check(len(orphans) == 1 and orphans[0]["key"].startswith("EDIT-") and 'Edit for "gone"' == orphans[0]["name"]
      and "changes nothing" in orphans[0]["source"] and orphans[0]["url"].startswith("https://github.com/"), f"orphan: a row on /admin/ {orphans}")
key = orphans[0]["key"]
review_queue.reset()
out, w = run([{"project": "gone", "permits": ["ZZZ"], "at": "2026-11-27T10:00:00Z", "set": {"units": 7}},
              {"project": "candidate-" + key, "at": "2026-11-28T10:00:00Z", "set": {"hidden": True}}])
check(not [i for i in review_queue.ITEMS if i["kind"] == "orphan"], "dropped on /admin/: no longer listed")

# Photo needs permission; text is kept as typed; blanks clear.
out, w = run([{"project": "other", "at": "2026-11-27T10:00:00Z", "set": {"imageUrl": "/media/a.jpg"}}])
check(out["other"].get("imageUrl") == "" and w, "photo without permission held back")
out, w = run([{"project": "other", "at": "2026-11-27T10:00:00Z",
               "set": {"imageUrl": "/media/a.jpg", "imagePermission": "granted", "name": "NAME AS TYPED"}}])
check(out["other"]["imageUrl"] == "/media/a.jpg" and out["other"]["name"] == "NAME AS TYPED", "photo with permission")
out, w = run([{"project": "city-b1bldc", "at": "2026-11-27T10:00:00Z", "set": {"units": None, "permitUrl": ""}}])
p = out["city-b1bldc"]
check(p["units"] is None and label(p, "Housing units") is None and label(p, "Permit application") is None,
      "blank clears")

# Bad input is skipped with a warning, never crashes the build.
out, w = run(["{not json", {"project": "other", "set": {"units": "lots", "colour": "red", "status": "Soon"}},
              {"set": {}}])
check(len(w) == 5 and out["other"].get("units") is None, f"bad input warnings {w}")

# Links must be web addresses: no javascript: links reach the page.
out, w = run([{"project": "other", "at": "2026-11-27T10:00:00Z",
               "set": {"docUrl": "javascript:alert(1)", "sourceUrls": ["https://ok.example", "data:text/html,x"], "units": 3}}])
check(not out["other"].get("docUrl") and "sourceUrls" not in out["other"].get("edited", []), "unsafe links refused")
check(out["other"]["units"] == 3 and len(w) == 2, f"rest of the edit still applies {w}")

# Hidden projects are listed for the editor.
hidden = []
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "x"))
    json.dump({"project": "other", "at": "2026-11-27T10:00:00Z", "set": {"hidden": True}}, open(os.path.join(d, "x", "h.json"), "w"))
    edits.apply(copy.deepcopy(BASE), normalise, rank, edits_dir=d, hidden_out=hidden)
check(hidden == [{"id": "other", "name": "Other", "at": "2026-11-27T10:00:00Z", "permits": ["B3BLDC"]}], f"hidden list {hidden}")

# "candidate-<key>" edits skip a permit in the editor's list; no project warnings.
skipped = set()
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "x"))
    json.dump({"project": "candidate-B9BLDC", "at": "2026-11-27T10:00:00Z", "set": {"hidden": True}}, open(os.path.join(d, "x", "1.json"), "w"))
    json.dump({"project": "candidate-B8BLDC", "at": "2026-11-27T10:00:00Z", "set": {"hidden": True}}, open(os.path.join(d, "x", "2.json"), "w"))
    json.dump({"project": "candidate-B8BLDC", "at": "2026-11-28T10:00:00Z", "unset": ["hidden"]}, open(os.path.join(d, "x", "3.json"), "w"))
    out, w = edits.apply(copy.deepcopy(BASE), normalise, rank, edits_dir=d, skipped_out=skipped)
check(skipped == {"B9BLDC"} and not w and len(out) == 3, f"skips {skipped} {w}")

# "report-<kind>-<date>" edits clear a city report on /admin/ (issue 145); no project warnings.
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "x"))
    json.dump({"project": "report-weekly-2026-11-15", "at": "2026-12-03T10:00:00Z", "set": {"hidden": True}}, open(os.path.join(d, "x", "1.json"), "w"))
    json.dump({"project": "report-monthly-2026-03", "at": "2026-12-03T10:00:00Z", "set": {"hidden": True}}, open(os.path.join(d, "x", "2.json"), "w"))
    json.dump({"project": "report-monthly-2026-03", "at": "2026-12-04T10:00:00Z", "unset": ["hidden"]}, open(os.path.join(d, "x", "3.json"), "w"))
    out, w = edits.apply(copy.deepcopy(BASE), normalise, rank, edits_dir=d)
    cleared = edits.checked_reports(d)
check(cleared == {"weekly-2026-11-15"} and not w and len(out) == 3, f"cleared reports {cleared} {w}")

# History for the editor, oldest first, under the project's id even when found by permit.
history = {}
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "x"))
    json.dump({"project": "city-b1bldc", "at": "2026-11-27T10:00:00Z", "set": {"units": 50}, "was": {"units": 44}, "note": "a"},
              open(os.path.join(d, "x", "2.json"), "w"))
    json.dump({"project": "old-id", "permits": ["B1PDEV"], "at": "2026-11-26T10:00:00Z", "set": {"stories": 5}},
              open(os.path.join(d, "x", "1.json"), "w"))
    _, w = edits.apply(copy.deepcopy(BASE), normalise, rank, edits_dir=d, history_out=history)
h = history.get("city-b1bldc", [])
check([e["at"] for e in h] == ["2026-11-26T10:00:00Z", "2026-11-27T10:00:00Z"] and h[1]["was"] == {"units": 44} and h[1]["note"] == "a",
      f"history {history}")
check(not any("you set 50 units" in x for x in w), f"no history: no units note {w}")
# Editing your own number again keeps what the city said before your first edit.
out, w = run([{"project": "city-b1bldc", "at": "2026-11-27T10:00:00Z", "set": {"units": 50}, "was": {"units": 44}},
              {"project": "city-b1bldc", "at": "2026-11-28T10:00:00Z", "set": {"units": 52}, "was": {"units": 50}}])
check(out["city-b1bldc"]["units"] == 52 and not any("you set 52 units" in x for x in w), f"re-edit isn't news {w}")
# Units (issue 145). The city's count here is 44. A number the city had never
# reported before your edit wins; one it had (or the one you saw) doesn't.
def units_run(files, hist, city=44):
    base = copy.deepcopy(BASE)
    base[0]["units"] = city
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "x"))
        for i, e in enumerate(files):
            json.dump(e, open(os.path.join(d, "x", f"{i}.json"), "w"))
        ups = []
        out, w = edits.apply(base, normalise, rank, edits_dir=d,
                             units_history={"city-b1bldc": hist}, updates_out=ups)
    return {p["id"]: p for p in out}, w, ups

mine = {"project": "city-b1bldc", "at": "2026-11-27T10:00:00Z", "set": {"units": 50}, "was": {"units": 40}}
out, w, ups = units_run([mine], [{"units": 40, "first": ""}, {"units": 44, "first": "2026-12-01"}])
p = out["city-b1bldc"]
check(p["units"] == 44 and label(p, "Housing units") == "44" and "units" not in p.get("edited", []), "a new city number wins")
check(ups == [{"id": "city-b1bldc", "name": "Corner Flats", "yours": 50, "city": 44, "since": "2026-12-01",
               "source": "city permit report", "editedAt": "2026-11-27T10:00:00Z"}] and any("Keep yours" in x for x in w), f"listed {ups}")
out, w, ups = units_run([mine], [{"units": 44, "first": ""}, {"units": 40, "first": "2026-11-01"}])
check(out["city-b1bldc"]["units"] == 50 and not ups and not w, "the city going back to an old number: yours stays")
out, w, ups = units_run([mine], [{"units": 40, "first": ""}, {"units": 44, "first": "2026-11-27"}])
check(out["city-b1bldc"]["units"] == 50 and not ups, "a number first seen the day you edited: you saw it, yours stays")
keep = {"project": "city-b1bldc", "at": "2026-12-02T10:00:00Z", "set": {"units": 50}, "was": {"units": 44}}
out, w, ups = units_run([mine, keep], [{"units": 40, "first": ""}, {"units": 44, "first": "2026-12-01"}])
check(out["city-b1bldc"]["units"] == 50 and not ups, "Keep on /admin/ (a new edit) holds against that number")
out, w, ups = units_run([mine, keep], [{"units": 40, "first": ""}, {"units": 44, "first": "2026-12-01"}, {"units": 46, "first": "2026-12-09"}], city=46)
check(out["city-b1bldc"]["units"] == 46 and ups[0]["city"] == 46, "after Keep, a third number wins again")
hist = edits.record_units([{"id": "a", "units": 10, "unitsSource": "city"}, {"id": "b", "units": 3, "unitsSource": "sheet"}],
                          {}, "2026-12-04")
check(hist == {"a": [{"units": 10, "first": ""}]}, f"first sight is seeded as old; your files aren't recorded {hist}")
edits.record_units([{"id": "a", "units": 12, "unitsSource": "city"}], hist, "2026-12-05")
edits.record_units([{"id": "a", "units": 10, "unitsSource": "city"}], hist, "2026-12-06")
check(hist["a"] == [{"units": 10, "first": ""}, {"units": 12, "first": "2026-12-05"}], f"each number once, dated when first seen {hist}")
out, w = run([{"project": "city-b1bldc", "at": "2026-11-27T10:00:00Z", "set": {"units": 50}}])
check(out["city-b1bldc"]["units"] == 50, "no history: yours stays")

# In the news (#88): up to three links, newest first, blank slots dropped.
news = [{"url": "https://www.spokesman.com/a", "headline": "Older", "outlet": "The Spokesman-Review", "date": "2026-05-01"},
        {"url": " "},
        {"url": "https://www.inlander.com/b", "headline": "  Newer  ", "outlet": "The Inlander", "date": "2026-11-03", "column": True},
        {"url": "https://krem.com/c", "headline": "Undated"}]
out, w = run([{"project": "city-b1bldc", "at": "2026-11-28T10:00:00Z", "set": {"news": news}}])
got = out["city-b1bldc"]["news"]
check([n["headline"] for n in got] == ["Newer", "Older", "Undated"] and got[0]["column"] is True and "column" not in got[1], f"news sorted {got}")
check(not w and "news" in out["city-b1bldc"]["edited"], f"news edit applied {w}")
out, w = run([{"project": "city-b1bldc", "at": "2026-11-28T10:00:00Z", "set": {"news": [{"url": f"https://n.example/{i}"} for i in range(4)]}}])
check("news" not in out["city-b1bldc"] and any("more than 3 links" in x for x in w), f"four links refused {w}")
out, w = run([{"project": "city-b1bldc", "at": "2026-11-28T10:00:00Z", "set": {"news": [{"url": "javascript:alert(1)"}]}}])
check("news" not in out["city-b1bldc"] and any("isn't a web address" in x for x in w), f"bad link refused {w}")
out, w = run([{"project": "city-b1bldc", "at": "2026-11-28T10:00:00Z", "set": {"news": []}}])
check(out["city-b1bldc"]["news"] == [], "emptied")

# More permits for a project, from /admin/'s permit list (issue 124): they add up.
out, w = run([{"project": "city-b1bldc", "at": "2026-12-02T10:00:00Z", "set": {"addPermits": ["b9bldr", "B1BLDC"]}},
              {"project": "city-b1bldc", "at": "2026-12-02T11:00:00Z", "set": {"addPermits": ["B8BLDR"]}}])
p = out["city-b1bldc"]
check(p["permitNumbers"] == ["B1BLDC", "B1PDEV", "B9BLDR", "B8BLDR"] and not w, f"permits added up {p['permitNumbers']} {w}")
check(p["edited"] == ["addPermits"], "listed as edited")
out, w = run([{"project": "city-b1bldc", "at": "2026-12-02T10:00:00Z", "set": {"addPermits": ["no good!"]}}])
check(out["city-b1bldc"]["permitNumbers"] == ["B1BLDC", "B1PDEV"] and any("permit numbers" in x for x in w), "bad permit refused")

# A cleared location (the editor's Latitude/Longitude emptied) means "put the
# pin at the address", never "no pin" (Dec. 5, 2026: a cleared pin held the
# whole build).
out, w = run([{"project": "city-b1bldc", "at": "2026-12-05T08:00:00Z",
               "set": {"address": "701 S Government", "lat": None, "lng": None}}])
p = out["city-b1bldc"]
check(p["lat"] is not None and p.get("_relocate") is True and p["address"] == "701 S Government",
      "cleared: the old pin stays until the build places the address")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build  # noqa: E402
warn = []
build.relocate([p], lambda a: (47.6512, -117.4561, a.upper()), warn)
check((p["lat"], p["lng"]) == (47.6512, -117.4561) and "_relocate" not in p and "pin moved" in warn[0],
      "the pin goes to the address")
q = dict(BASE[0], _relocate=True)
lat = q["lat"]
warn = []
build.relocate([q], lambda a: None, warn)
check(q["lat"] == lat and "_relocate" not in q and "stays where it was" in warn[0], "not found: it stays, said out loud")

# Issue 124: an edit whose project's id changed still finds it.
perry = [{"id": "city-b2601077bldc", "permitNumbers": ["B2601077BLDC"]}, {"id": "x", "permitNumbers": ["B2601078BLDC"]}]
check(edits.find({"project": "monthly-b2601077"}, {}, perry)[0] is perry[0], "monthly-<permit> finds city-<permit><type>")
check(edits.find({"project": "city-b2601099bldc"}, {}, perry)[0] is None, "a permit no project has: not found")
out, w = run([{"project": "plat-gone", "set": {"addPermits": ["B3BLDC"]}}])
check("B3BLDC" in out["other"]["permitNumbers"] and not w, "an Add to … edit finds the project now holding its permits")
out, w = run([{"project": "city-b9pdev", "set": {"units": 5}}])
check(all(p.get("units") != 5 for p in out.values()), "no project with that permit: still an orphan")
# A permit you added to one project that has since become its own project folds in...
out, w = run([{"project": "city-b1bldc", "set": {"addPermits": ["B3BLDC"]}}])
check("other" not in out and "B3BLDC" in out["city-b1bldc"]["permitNumbers"]
      and any("Now part of Corner Flats" in x for x in w), "folds into the project you added it to")
# ...unless you've edited that one too: then both stay, with a note.
out, w = run([{"project": "city-b1bldc", "set": {"addPermits": ["B3BLDC"]}}, {"project": "other", "set": {"units": 6}}])
check("other" in out and any("both list them" in x for x in w), "edited on its own: kept, with a note")

print(f"{checks} checks passed")
