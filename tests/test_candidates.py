"""candidates.py (issue 124, phase 1): the "Housing permits not on the map" list.
Summary rows, withdrawn permits, finished ones and detached houses left out;
houses with ADUs kept; permits grouped into projects by name, parcel,
address, plat and street; the city map's saved copy filling the blanks;
matches with projects on the map and with unplaced files; skips."""
import os, sys
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import candidates as c

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

TODAY = date(2026, 12, 1)

def row(key, units, address="", name="", description="", source="monthly permit report (Raw Data, as of 2026-08-01)",
        as_of="2026-08-01", **extra):
    r = {"key": key, "permits": [key], "units": units, "address": address, "name": name, "description": description,
         "source": source, "date": as_of, "asOf": as_of, "status": "Approved", "parcelId": "", "reportUrl": "",
         "estCost": None}
    r.update(extra)
    return r

def run(rows, records=None, projects=(), skipped=(), review=(), plats=(), refs=None, lookup=None):
    return c.finish(rows, records or {}, list(projects), set(skipped), list(review), plats=list(plats), today=TODAY,
                    refs=refs or {}, lookup=lookup)

def by_name(items):
    return {i["name"]: i for i in items}

# ---- what a permit builds ---------------------------------------------------------
check(c.kind_of({"description": "New ADU - detached with garage", "units": 1}) == "adu", "ADU")
check(c.kind_of({"description": "COU - Alteration/Increase Dwelling Units with a current use of SFR and changing to ADU", "units": 1}) == "adu",
      "an SFR becoming an ADU is an ADU added")
check(c.kind_of({"name": "New SFR - One family house detached with internal ADU", "units": 1}) == "house_adu", "new house with its ADU")
check(c.kind_of({"description": "New 3 Bedroom New SFR - One family house detached", "units": 1}) == "house", "detached house")
check(c.kind_of({"description": "New 2 Bedroom attached townhouse with attached garage", "units": 1}) == "attached", "townhouse")
check(c.kind_of({"name": "Lyons Multi-Family", "units": 6}) == "multi" and c.kind_of({"name": "Senior Housing", "units": None}) == "unknown", "multi, unknown")
check(c.project_name({"description": "New attached townhouse for Kodiak Lacey Townhouses"}) == "Kodiak Lacey Townhouses", "project name")
check(c.project_name({"description": "shoreline exemption for new deck"}) == "", "no project name in ordinary text")

# ---- left out ---------------------------------------------------------------------
items, rep = run([
    row("B2218726", 574, address="2026-04-09 00:00:00", name="Total:", _titled=True),
    row("B2600001BLDR", 1, "100 W Main Ave", description="New SFR - One family house detached"),
    row("B2600002BLDR", 1, "200 W Main Ave", description="New ADU - detached"),
    row("B2219965", 96, "10 N Post", name="Peyton Building COU", _titled=True, as_of="2023-10-01"),
    row("B2600003BLDC", 4, "300 W Main Ave", name="Gone Fourplex", _titled=True),
])
names = by_name(items)
check(rep["dropped"] == {"report total lines": 1, "permits from old report tables, nothing new since 2026": 1,
                         "detached single-family houses (issue 123)": 1, "lone ADUs (the ADUs layer)": 1}, rep["dropped"])
check("200 W Main Ave" not in names, "a lone ADU goes to the ADUs layer, not this list (Dec. 4, 2026)")
check("Gone Fourplex" in names, "a current fourplex stays")

records = {
    "B2600003BLDC": {"id": "B2600003BLDC", "kind": "building", "status": "Closed - Withdrawn", "opened": "2026-02-01", "parcel": "1.1"},
    "B2400004BLDC": {"id": "B2400004BLDC", "kind": "building", "status": "CO Final", "opened": "2024-03-01", "parcel": "2.2"},
    "B2400005BLDC": {"id": "B2400005BLDC", "kind": "building", "status": "CO Final", "opened": "2024-03-01", "parcel": "3.3"},
    "B2600099ELEC": {"id": "B2600099ELEC", "kind": "other", "type": "Electrical ePermit-New Construction", "status": "Issued",
                     "opened": "2026-03-01", "parcel": "3.3"},
}
items, rep = run([row("B2600003BLDC", 4, "300 W Main Ave"), row("B2400004BLDC", 4, "400 W Main Ave"),
                  row("B2400005BLDC", 4, "500 W Main Ave")], records)
check(rep["dropped"].get("permits withdrawn, expired or cancelled") == 1, f"withdrawn {rep['dropped']}")
check(rep["dropped"].get("permits finished before 2026 (filed before Oct. 2025, now final)") == 1, f"finished {rep['dropped']}")
check([i["key"] for i in items] == ["B2400005BLDC"] and items[0]["status"] == "Complete",
      "finished, but a new-building electrical permit on its parcel this year: finished in 2026, kept")

weekly_late = row("B2518541BLDR", 2, "8301 N Phoebe", description="New duplex",   # (a lone ADU would go to the ADUs layer)
                  source="weekly permit report", as_of="2025-12-29")
items, rep = run([weekly_late], {"B2518541BLDR": {"id": "B2518541BLDR", "kind": "building", "status": "Final",
                                                  "opened": "2025-11-05", "parcel": "4.4"}})
check(len(items) == 1, "filed in late 2025 and final now: most likely finished in 2026, kept")

# ---- the city's saved records fill the blanks -------------------------------------
rec = {"B2406569BLDC": {"id": "B2406569BLDC", "kind": "building", "status": "Plan Review", "opened": "2024-03-04",
                        "parcel": "36321.0101", "address": "4484 N WILLY LN", "lat": 47.71, "lng": -117.41,
                        "aca": "https://aca.example/?capID3=00123", "neighborhood": "North Indian Trail Neighborhood"}}
items, _ = run([row("B2406569BLDC", 4, "", name="", _titled=False)], rec)
i = items[0]
check(i["url"].endswith("00123") and i["parcelId"] == "36321.0101" and i["lat"] == 47.71 and i["onCityMap"], f"filled {i}")
check(i["address"] == "4484 N Willy Ln" and i["status"] == "Applied" and i["name"] == "4484 N Willy Ln",
      "address and stage from the city's record; no name, so the address")
items, _ = run([row("B2406569", 4, "4484 N Willy Ln")], rec)
check(items[0]["url"].endswith("00123"), "an 8-character stem finds the full record")

# ---- grouping ----------------------------------------------------------------------
kodiak = [row(f"B25{n:05d}BLDR", 1, f"{a} E Dalke Ln", description="New 2 Bedroom attached townhouse for Kodiak Lacey Townhouses")
          for n, a in ((3879, 2778), (4017, 2779), (4021, 2765))]
kodiak.append(row("B2503736BLDC", 3, "2715 E Dalke Ln", description="New townhouse building for Kodiak Lacey Townhouses"))
items, rep = run(kodiak)
check(len(items) == 1 and items[0]["name"] == "Kodiak Lacey Townhouses" and items[0]["units"] == 6
      and len(items[0]["members"]) == 4 and items[0]["projectType"] == "Townhomes", f"one project by name {items}")
check(items[0]["permits"] == sorted(r["key"] for r in kodiak) and rep["groups"] == 1 and rep["groupedRows"] == 4, "every permit carried")

street = [row(f"B2406{n:03d}BLDC", 6, f"{a} E Lyons Ave") for n, a in ((223, 1911), (224, 1913), (226, 1915))]
street.append(row("B2409999BLDC", 6, "1999 E Lyons Ave"))       # 3,776 permits later: not filed together
items, _ = run(street)
check(sorted(i["name"] for i in items) == ["1911–1915 E Lyons Ave", "1999 E Lyons Ave"]
      and by_name(items)["1911–1915 E Lyons Ave"]["units"] == 18, f"filed together on one street {[i['name'] for i in items]}")

houses = [row("B2605737BLDR", 2, "5203 N Lincoln St", description="New 3 Bedroom New SFR - One family house detached"),
          row("B2605738BLDR", 1, "5203 N Lincoln St", description="New ADU - detached with garage"),
          row("B2516328BLDR", 1, "5203 N Lincoln St", description="New SFR - One family house detached-Owner Builder")]
items, rep = run(houses)
check(len(items) == 1 and items[0]["units"] == 2 and items[0]["projectType"] == "House + ADU" and items[0]["name"] == "5203 N Lincoln St",
      f"house + ADU on one lot: 2 homes, even with the house filed twice {items}")
check("detached single-family houses (issue 123)" not in rep["dropped"], "the house with the ADU isn't counted as left out")

adus = [row(f"B2518{n}BLDR", 1, f"{a} N Phoebe", description="Alteration to create ADU - Attached") for n, a in ((530, 8419), (531, 8407), (532, 8403))]
adus.append(row("B2518600BLDR", 1, "8500 N Phoebe", description="New ADU - detached"))   # far apart in the numbering
items, _ = run(adus)
check([len(i.get("members") or [1]) for i in items] == [3], "a builder's row of ADUs groups and stays; a neighbour's lone ADU goes to the ADUs layer")

plats = [("final:x", "Hunnel Short Plat", [[[-117.40, 47.60], [-117.39, 47.60], [-117.39, 47.61], [-117.40, 47.61], [-117.40, 47.60]]])]
recs = {k: {"id": k, "kind": "building", "status": "Issued", "opened": "2026-05-01", "parcel": "", "lat": 47.605, "lng": lng,
            "address": a, "aca": ""} for k, lng, a in (("B2600010BLDR", -117.395, "324 E 10th Ave"), ("B2600020BLDR", -117.392, "330 E 11th Ave"))}
items, _ = run([row("B2600010BLDR", 1, "324 E 10th Ave", description="New Townhouse - One family house attached"),
                row("B2600020BLDR", 1, "330 E 11th Ave", description="New townhouse attached")], recs, plats=plats)
check(len(items) == 1 and items[0]["plat"] == "Hunnel Short Plat", "townhouses in one plat group, across streets")

weekly = row("B2514796BLDR", 1, "1117 E 27th", source="weekly permit report", as_of="2026-01-10",
             name="New SFR - One family house detached with internal ADU", parcelId="35294.2117")
monthly = row("B2514796BLDR", 2, "1117 E 27th Ave", description="New SFR - One family house detached")
items, rep = run([weekly, monthly])
check(len(items) == 1 and items[0]["units"] == 2 and " · " in items[0]["source"] and rep["rows"] == 2,
      f"the same permit in both reports is one row {items}")

# ---- part of something already there -----------------------------------------------
proj = [{"id": "hunnel", "name": "324 E 10th Ave Townhomes", "address": "324 E 10th Ave", "parcels": ["35203.2402"],
         "lat": 47.6, "lng": -117.4}]
items, _ = run([row("B2516767BLDR", 1, "328 E 10th Ave", description="New townhouse attached", parcelId="35203.2402")], projects=proj)
check(items[0]["partOf"] == {"id": "hunnel", "name": "324 E 10th Ave Townhomes"}, "same parcel as a project on the map")
fix = {"key": "FILE-HAND-KODIAK-LACEY-TOWNHOMES", "kind": "fix", "name": "Kodiak Lacey Townhomes", "address": "2715 E Dalke",
       "permits": [], "url": "https://github.com/x/edit/main/data/projects/kodiak.json"}
items, _ = run(kodiak, review=[fix])
grouped = next(i for i in items if not i.get("kind"))
check(grouped["partOf"]["file"].endswith("kodiak.json") and grouped["partOf"]["id"] == "hand-kodiak-lacey-townhomes",
      f"matches your file the build couldn't place {grouped.get('partOf')}")
check(any(i.get("kind") == "fix" for i in items), "the file's own fix item stays")

# ---- skips and the build's own review items ---------------------------------------------
items, rep = run(kodiak, skipped={"B2504017BLDR"})
check(items == [] and rep["dropped"]["projects you skipped"] == 1, "skipping any permit in a group skips the group")
place = {"key": "B2406569BLDC", "kind": "place", "permits": ["B2406569BLDC"], "name": "4484 N WILLY LN", "address": "4484 N WILLY LN"}
items, _ = run([row("B2406569BLDC", 4, "4484 N Willy Ln"), row("B2406570BLDC", 4, "4444 N Willy Ln")], review=[place])
check(len(items) == 1 and not items[0].get("kind"), "a review item for a permit already listed isn't listed twice")

# ---- phase 2: pins and parcels, asked once each -----------------------------------
import json, tempfile
cache = os.path.join(tempfile.mkdtemp(), "cache.json")
asked = []
def geo(address):
    asked.append(("address", address))
    if "DOWN" in address.upper():
        raise RuntimeError("locators down")
    return (47.6512345678, -117.41, address.upper()) if address.startswith("1015") else None
def at(lat, lng):
    asked.append(("at", lat, lng))
    return "35333.1234"
def pin(parcel):
    asked.append(("parcel", parcel))
    return (47.7, -117.3, "77 N NEW ST")
look = c.Lookup(geocode=geo, parcel_at=at, parcel_pin=pin, path=cache, today=TODAY)
r = look.locate({"address": "1015 E 36th Ave"})
check(r["lat"] == 47.651235 and r["pinFrom"] == "address" and r["parcelId"] == "35333.1234" and r["parcelFrom"] == "pin",
      f"address -> pin -> parcel {r}")
r = look.locate({"address": "", "parcelId": "36321.0101"})
check(r["lat"] == 47.7 and r["pinFrom"] == "parcel" and r["address"] == "77 N New St", f"parcel -> pin and address {r}")
look.locate({"address": "9 W Nowhere St"}); look.locate({"address": "5 W Down St"})
check(look.errors == 1 and look.asked == 5, (look.asked, look.errors))
look.save()
saved = json.load(open(cache))
check(saved["address"]["9 W NOWHERE ST"] == {"value": None, "checked": "2026-12-01"} and "5 W DOWN ST" not in saved["address"],
      "a miss is kept; a service that's down isn't recorded as a miss")
asked.clear()
again = c.Lookup(geocode=geo, parcel_at=at, parcel_pin=pin, path=cache, today=TODAY)
r = again.locate({"address": "1015 E 36th Ave"}); again.locate({"address": "9 W Nowhere St"})
check(asked == [] and r["parcelId"] == "35333.1234", f"answers and recent misses come from the file {asked}")
later = c.Lookup(geocode=geo, parcel_at=at, parcel_pin=pin, path=cache, today=date(2027, 1, 15))
later.locate({"address": "9 W Nowhere St"})
check(asked == [("address", "9 W Nowhere St")], "a miss is asked again after 30 days")
capped = c.Lookup(geocode=geo, parcel_at=at, parcel_pin=pin, path=os.path.join(tempfile.mkdtemp(), "c.json"), today=TODAY, max_new=1)
r = capped.locate({"address": "1015 E 36th Ave"})
check(capped.asked == 1 and "parcelId" not in r, "no more than max_new new questions a build")

r = c.read_text({"units": None, "description": "New 3 story, 29 unit apartment building"})
check(r["units"] == 29 and r["unitsFrom"] == "description" and r["stories"] == 3, f"homes and stories from text {r}")
check(c.read_text({"units": 8, "description": "New 12 unit building"})["units"] == 8, "the report's count wins")

refs = {"1015 E 36TH": [{"label": "MFTE contract (2025-02, 38 homes)", "url": "https://x/agenda.pdf"}]}
look = c.Lookup(geocode=geo, parcel_at=at, parcel_pin=pin, path=os.path.join(tempfile.mkdtemp(), "c.json"), today=TODAY)
items, rep = run([row("B2600050BLDC", 38, "1015 E 36th Ave")], refs=refs, lookup=look)
labels = [f["label"] for f in items[0]["found"]]
check(labels == ["Pin from the address", "Parcel 35333.1234", "MFTE contract (2025-02, 38 homes)"], labels)
check(rep["pins"]["address lookup"] == 1 and rep["lookups"] == {"asked": 2, "errors": 0}, rep)

# ---- phase 5: what the city's portal said ------------------------------------------
portal = {"B23M0010PDEV": {"checked": "2026-12-02", "url": "https://aca.example/?capID3=00010", "address": "601 E 6TH AVE",
                           "parcel": "35211.0101", "jobValue": 2500000, "units": 40, "status": "Plan Review",
                           "description": "Pre-development meeting for a 40 unit apartment building"},
          "B23M0040PDEV": {"checked": "2026-12-02", "missing": True},
          "B2300139BLDC": {"checked": "2026-12-02", "url": "https://aca.example/?capID3=00139", "address": "1 N Riverpoint Blvd",
                           "status": "CO Final"},
          "B23M0126PDEV": {"checked": "2026-12-03", "address": "2725 W COLLEGE AVE", "status": "Final"}}
items, rep = c.finish([row("B23M0010PDEV", None, name="6th & Bishop Apartments", _titled=True),
                       row("B23M0040PDEV", None, name="Kodiak Vanetta Apartments", _titled=True),
                       row("B2300139BLDC", 120, name="RiverPoint Multi-Family", _titled=True),
                       row("B23M0126PDEV", 31, name="Summit View Townhouses", _titled=True)],
                      {}, [], set(), [], plats=[], today=TODAY, refs={}, portal=portal)
names = by_name(items)
six = names["6th & Bishop Apartments"]
check(six["address"] == "601 E 6th Ave" and six["parcelId"] == "35211.0101" and six["estCost"] == 2500000
      and six["units"] == 40 and six["url"].endswith("00010"), f"filled from the portal {six}")
check(six["status"] == "Pre-Application" and "Read on the city's permit portal (2026-12-02)" in [f["label"] for f in six["found"]],
      "a pre-development record stays Pre-Application; the portal shows as a source")
check(names.get("Summit View Townhouses", {}).get("status") == "Pre-Application"
      and names["Summit View Townhouses"]["address"] == "2725 W College Ave",
      "a held pre-development meeting ('Final') is not a finished building")
check(names["Kodiak Vanetta Apartments"]["address"] == "" and "Read on the city's permit portal (2026-12-02)" in
      [f["label"] for f in names["Kodiak Vanetta Apartments"]["found"]], "not on the portal: noted, nothing filled")
check("RiverPoint Multi-Family" not in names and rep["dropped"].get("permits finished before 2026 (filed before Oct. 2025, now final)") == 1,
      "final on the portal and nothing since 2026: left out")
portal["B23M0010PDEV"]["status"] = "Closed - Withdrawn"
items, rep = c.finish([row("B23M0010PDEV", None, name="6th & Bishop Apartments", _titled=True)], {}, [], set(), [],
                      plats=[], today=TODAY, refs={}, portal=portal)
check(items == [] and rep["dropped"]["permits withdrawn, expired or cancelled"] == 1, "dead on the portal: left out")

sys.path.insert(0, os.path.join(REPO, "tools"))
import portal_todo
queue = portal_todo.todo([{"key": "A", "permits": ["B2300139BLDC"], "address": "x", "lat": 1, "units": 2, "url": ""},
                          {"key": "B", "permits": ["B24M0001PDEV", "B2400001BLDC"], "address": "", "units": None},
                          {"key": "C", "permits": ["B2400002BLDR"], "address": "y", "lat": 1, "units": 2, "url": "u"},
                          {"key": "D", "kind": "fix", "permits": []}], portal, TODAY)
check([(i["key"], p) for i, p in queue] == [("B", "B2400001BLDC")], f"portal to-do: fresh notes and complete items skipped {queue}")

# ---- phase 3: how sure ------------------------------------------------------------
sure = {"lat": 47.6, "units": 8, "parcelId": "1.1", "status": "Approved", "_anchored": True, "_kinds": {"multi"}, "name": "Lee St Apartments"}
check(c.confidence(sure) == ("sure", []), "placed, counted, a parcel, a stage: sure")
check(c.confidence(dict(sure, lat=None)) == ("hand", ["no pin"]), "no pin: needs a hand")
check(c.confidence(dict(sure, units=None))[0] == "hand", "no home count: needs a hand")
check(c.confidence(dict(sure, _anchored=False)) == ("likely", ["grouped by street or plat"]), "a judgment-call group")
check(c.confidence(dict(sure, parcelId="", _unitsFromText=True))[1] == ["homes read from the description", "no parcel"], "two reasons")
check(c.confidence(dict(sure, partOf={"id": "x", "name": "X"}))[1] == ["may be part of X"], "may be part of a project")
check(c.confidence(dict(sure, units=1, projectType="ADU"))[0] == "sure", "an ADU added to a house can be sure")
check(c.confidence(dict(sure, units=1))[1] == ["one home"], "a lone townhouse isn't")
check(c.confidence(dict(sure, name="Triplex Move Retro CO inspection"))[1] == ["may not be new homes"], "legalizing or moving isn't new")
check(c.confidence({"kind": "fix", "lat": 1, "units": 4}) == ("hand", []), "the build's own to-dos")
items, rep = run(kodiak + [row("B2600050BLDC", 38, "1015 E 36th Ave", parcelId="35333.1234", lat=47.6, lng=-117.4)])
levels = {i["name"]: i["confidence"] for i in items}
check(levels == {"Kodiak Lacey Townhouses": "hand", "1015 E 36th Ave": "sure"} and "_anchored" not in items[0], levels)
check(rep["confidence"] == {"sure": 1, "likely": 0, "hand": 1} and rep["autoPublish"]["on"] is True, rep["confidence"])

# Issue 124: building permits filed in the same batch as a project's (new streets
# the address lookup doesn't know yet) look like part of it.
vistas = {"id": "vistas", "name": "Vistas", "permitNumbers": ["B2406565BLDC", "B2406578BLDC", "B2406580BLDR"]}
items, _ = run([row("B2406567BLDC", 4, "4510 N Willy Ln", name="Vistas Bldg 10")], projects=[vistas])
check(items[0].get("partOf") == {"id": "vistas", "name": "Vistas"}, "same batch: part of the project")
items, _ = run([row("B2406567BLDC", 4, "4510 N Willy Ln", name="Elsewhere")],
               projects=[dict(vistas, permitNumbers=["B2406565BLDC"])])
check(not items[0].get("partOf"), "a neighbour on one side only isn't enough")
items, _ = run([row("B2406567BLDC", 4, "4510 N Willy Ln", name="Elsewhere")],
               projects=[dict(vistas, permitNumbers=["B2406500BLDC", "B2406600BLDC"])])
check(not items[0].get("partOf"), "too far apart in the city's numbering")

# Phase 3: sure items are published the way /admin/'s Approve does it, once.
import json, tempfile
from datetime import datetime, timezone
with tempfile.TemporaryDirectory() as d:
    a, e, log = os.path.join(d, "anchors"), os.path.join(d, "edits"), os.path.join(d, "pub.json")
    sure_item = {"key": "B2600050BLDC", "permits": ["B2600050BLDC", "B2600051BLDC"], "name": "Oak Flats",
                 "address": "1015 E 36th Ave", "units": 38, "status": "Approved", "lat": 47.6, "lng": -117.4,
                 "parcelId": "35333.1234", "confidence": "sure"}
    others = [dict(sure_item, key="X1", permits=["B2600060BLDC"], confidence="likely"),
              {"key": "C1", "kind": "contract", "confidence": "sure", "permits": ["B1"]}]
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    done = c.publish([sure_item] + others, now, anchors_dir=a, edits_dir=e, log_path=log)
    check([i["key"] for i in done] == ["B2600050BLDC"], "only sure permit items are published")
    anchor = json.load(open(os.path.join(a, "B2600050BLDC.json")))
    check(anchor["permits"] == ["B2600051BLDC"] and anchor["parcel"] == "35333.1234" and "own" not in anchor, anchor)
    edit_file = os.listdir(os.path.join(e, "2026", "12"))
    edit = json.load(open(os.path.join(e, "2026", "12", edit_file[0])))
    check(edit["project"] == "city-b2600050bldc" and edit["set"]["units"] == 38 and edit["set"]["status"] == "Approved",
          edit)
    check(not c.publish([sure_item], now, anchors_dir=a, edits_dir=e, log_path=log), "never twice")
    rows = c.published_rows([], date(2026, 12, 15), log_path=log)
    check(len(rows) == 1 and rows[0]["published"] and rows[0]["projectId"] == "city-b2600050bldc", "listed this week")
    check(not c.published_rows([], date(2026, 12, 30), log_path=log), "not after a week")

print(f"{ok} checks passed")
