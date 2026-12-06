"""trust.py and anchors.py (issue 186): the trust ladder (higher ranks replace
lower ones, never the reverse; same rank only when newer; unranked numbers
read from their source; field order and notes; the monthly report's tables;
assess()'s homes by permit stage; Red Band's permitted 48 over the pre-dev's
384) and anchors (already claimed, joined by parcel, address or distance,
asked about when close, placed from the permit map, a parcel or an address,
withdrawn records left off, nothing found listed for /admin/). No network."""
import os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import trust, anchors, review_queue
import city_records as cr

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1


def proj(**kw):
    p = {"id": "x", "name": "X", "units": None, "fields": [{"label": "Stage", "value": "Applied"}]}
    p.update(kw)
    return p


# --- the ladder -------------------------------------------------------------------------------
p = proj()
check(trust.put(p, "units", 384, "permit description (B22M0118PDEV, from an Accela export)", trust.PREDEV),
      "a blank takes any rank")
check(p["units"] == 384 and [f["label"] for f in p["fields"]] == ["Stage", "Housing units"], p["fields"])
check(trust.put(p, "units", 48, "city weekly permit report", trust.BUILDING) and p["units"] == 48
      and p["unitsSource"] == "city weekly permit report" and p["fields"][1]["value"] == "48",
      "Red Band: the issued building permits' 48 over the pre-dev's 384")
check(not trust.put(p, "units", 384, "city monthly permit report (as of 2026-03-01)", trust.PREDEV) and p["units"] == 48,
      "the pre-dev never comes back over a building permit")
check(not trust.put(p, "units", 52, "SEPA environmental checklist", trust.SEPA) and p["units"] == 48, "nor a checklist")
check(not trust.put(p, "units", 12, "electrical permit description", trust.FALLBACK), "trade text replaces nothing")
q = proj()
check(trust.put(q, "units", 12, "electrical permit description", trust.FALLBACK) and q["units"] == 12,
      "but fills a blank")
check(trust.put(q, "units", 14, "permit description", trust.PREDEV) and q["units"] == 14, "and gives way to anything")

# Same rank: only when newer, and only when both are dated.
q = proj()
trust.put(q, "units", 40, "city monthly permit report (as of 2026-03-01)", trust.PLAN_REVIEW, "2026-03-01")
check(trust.put(q, "units", 42, "city monthly permit report (as of 2026-08-01)", trust.PLAN_REVIEW, "2026-08-01")
      and q["units"] == 42, "same rank, newer: replaces")
check(not trust.put(q, "units", 41, "city monthly permit report (as of 2026-05-01)", trust.PLAN_REVIEW, "2026-05-01"),
      "same rank, older: doesn't")
check(not trust.put(q, "units", 41, "x", trust.PLAN_REVIEW), "same rank, undated: doesn't")

# Bad values are ignored.
for v in (None, 0, -1, "12"):
    check(not trust.put(proj(), "units", v, "x", trust.BUILDING), f"not a number of homes: {v!r}")

# Numbers no step ranked: read from unitsSource, else rank 5.
for src, rank in (("edited by hand on 2026-11-28", 99), ("city weekly permit report", 5),
                  ("city monthly permit report (as of 2026-03-01)", 4), ("SEPA environmental checklist", 2),
                  ("city MFTE contract", 3), ("city plat map (homes on the plat)", 3),
                  ("electrical permit description", 0), ("permit description", 1), ("something new", 5)):
    check(trust.rank_of({"units": 3, "unitsSource": src}, "units") == rank, f"{src} reads as rank {rank}")
check(trust.rank_of({"units": None}, "units") == -1, "nothing there")
check(trust.rank_of({"fields": [{"label": "Estimated cost", "value": "$1,200,000"}]}, "estCost") == 5,
      "an unranked cost is left alone")
check(trust.current({"fields": [{"label": "Estimated cost", "value": "$1,200,000"}]}, "estCost") == 1_200_000,
      "reads the page's number")

# seed() records a step's own number.
s = proj(units=20, unitsSource="permit description")
trust.seed(s, "units", trust.BUILDING)
check(not trust.put(s, "units", 24, "SEPA environmental checklist", trust.SEPA), "a seeded building permit holds")
blank = proj()
trust.seed(blank, "units", trust.BUILDING)
check("_trust" not in blank, "seeding a blank does nothing")

# Other fields: page order, page format, and a source note when asked for.
f = proj(fields=[{"label": "Stage", "value": "Applied"}, {"label": "Permit application", "value": "u"}])
trust.put(f, "parking", 30, "SEPA environmental checklist", trust.SEPA, note=True)
trust.put(f, "sqft", 41000, "SEPA environmental checklist", trust.SEPA, note=True)
trust.put(f, "stories", 4, "SEPA environmental checklist", trust.SEPA, note=True)
trust.put(f, "units", 36, "SEPA environmental checklist", trust.SEPA, note=True)
trust.put(f, "estCost", 5_000_000, "city weekly permit report", trust.BUILDING)
labels = [x["label"] for x in f["fields"]]
check(labels == ["Stage", "Housing units", "Stories", "Floor area", "Parking stalls", "Estimated cost",
                 "Permit application"], labels)
values = {x["label"]: x["value"] for x in f["fields"]}
check(values["Floor area"] == "41,000 sq ft" and values["Estimated cost"] == "$5,000,000" and values["Stories"] == "4",
      values)
by = {x["label"]: x for x in f["fields"]}
check(by["Floor area"].get("source") == "SEPA environmental checklist" and "source" not in by["Housing units"]
      and "source" not in by["Estimated cost"], "notes only where asked, never on homes")
check(f["stories"] == 4 and "sqft" not in f, "stories also on the project; floor area only on the page")
trust.put(f, "sqft", 43000, "permit description", trust.BUILDING)
check("source" not in by["Floor area"] and by["Floor area"]["value"] == "43,000 sq ft",
      "a higher rank drops the old note")
trust.strip([f])
check("_trust" not in f, "nothing internal is written")

# --- the monthly report's tables --------------------------------------------------------------
check(trust.monthly_rank({"table": "PDEV-MFTEs", "permits": "B22M0118PDEV"}) == trust.PREDEV, "PDEV list")
check(trust.monthly_rank({"table": "Significant PDEV & MFTEs", "permits": "B2400001"}) == trust.PREDEV, "PDEV table")
check(trust.monthly_rank({"table": "Larget Projects Issued", "permits": "B2218726"}) == trust.BUILDING, "issued")
check(trust.monthly_rank({"table": "Largest Projects 2026", "permits": "B2513640"}) == trust.BUILDING, "this year's")
check(trust.monthly_rank({"table": "Largest Projects in Plan Review", "permits": "B2512924"}) == trust.PLAN_REVIEW,
      "plan review")
check(trust.monthly_rank({"table": "Raw Data", "permits": "B2510088BLDC"}) == trust.PLAN_REVIEW, "raw data")

# --- assess()'s homes by permit stage ---------------------------------------------------------
def rec(rid, kind, status, typ="Commercial Building New"):
    return {"id": rid, "kind": kind, "housing": True, "status": status, "type": typ}

check(cr.units_rank([rec("B1", "building", "Issued")], ["city weekly permit report"]) == 5, "issued: rank 5")
check(cr.units_rank([rec("B1", "building", "Issued"), rec("B2", "building", "In Review")],
                    ["permit description"]) == 4, "one building still in review: rank 4")
check(cr.units_rank([rec("P1", "predev", "Final")], ["permit description"]) == 1, "pre-dev only: rank 1")
check(cr.units_rank([rec("E1", "building", "Issued", "Electrical ePermit-New Bldgs & Addtns")],
                    ["electrical permit description"]) == 0, "electrical only: fallback")
check(cr.units_rank([rec("B1", "building", "Issued")], []) == -1, "no number")

# --- anchors ----------------------------------------------------------------------------------
def since_for(history, pid, stage, fallback):
    return fallback

exports = {
    "B23M0059PDEV": {"id": "B23M0059PDEV", "type": "Pre-Development Conference", "title": "CRESCENT BUILDING COU",
                     "description": "The proposed project is to redevelop the building into 90 residential units",
                     "address": "719 W MAIN AVE, SPOKANE WA", "status": "Final", "date": "2023-04-20"},
    "B22M0118PDEV": {"id": "B22M0118PDEV", "type": "Pre-Development Conference", "title": "RED BAND BSP",
                     "description": "LAND DEVELOPMENT", "address": "1620 N RIVER RIDGE BLVD, SPOKANE WA 0000",
                     "status": "Final", "date": "2022-10-28"},
    "B26M0031PDEV": {"id": "B26M0031PDEV", "type": "Pre-Development Conference", "title": "Stirling Heights Townhomes",
                     "description": "Construction of 111 townhome units, over 27 buildings",
                     "address": "3551 W 25TH AVE, SPOKANE WA 99224 United States", "status": "Final", "date": "2026-03-17"},
    "B25M0099PDEV": {"id": "B25M0099PDEV", "type": "Pre-Development Conference", "title": "Somewhere",
                     "description": "12 unit apartments", "address": "0 Unassigned Address, Spokane WA 00000",
                     "status": "Final", "date": "2025-01-01"},
    "B25M0098PDEV": {"id": "B25M0098PDEV", "type": "Pre-Development Conference", "title": "Gone",
                     "description": "8 unit apartments", "address": "100 N MAIN ST", "status": "Withdrawn", "date": "2025-01-01"},
    "B25M0097PDEV": {"id": "B25M0097PDEV", "type": "Pre-Development Conference", "title": "Near",
                     "description": "8 unit apartments", "address": "200 N DIVISION ST", "status": "Final", "date": "2025-01-01"},
}
monthly = {"B22M0118PDEV": [{"key": "B22M0118PDEV", "permits": "B22M0118PDEV", "title": "Red Band Apartments",
                             "address": "", "units": "384", "table": "PDEV-MFTEs", "as_of": "2026-03-01"}]}
records = {"B26M0031PDEV": {"id": "B26M0031PDEV", "type": "Private Development", "status": "Final", "parcel": "25264.0001",
                            "lat": 47.6327, "lng": -117.4705, "address": "3551 W 25TH AVE", "notes": "Stirling Heights",
                            "opened": "2026-03-17", "aca": "https://aca.example/B26M0031PDEV"}}
redband = {"id": "city-b2404761bldc", "name": "Redband Multifamily Buildings C & D", "address": "1620 N River Ridge Blvd",
           "lat": 47.6728, "lng": -117.4713, "units": 48, "unitsSource": "city weekly permit report",
           "permitNumbers": ["B2404761BLDC", "B2404762BLDC"], "permits": [],
           "fields": [{"label": "Stage", "value": "Approved"}, {"label": "Housing units", "value": "48"}]}
trust.seed(redband, "units", trust.BUILDING)
peyton = {"id": "city-b2404005bldc", "name": "Peyton Building Conversion", "address": "10 N Post St",
          "lat": 47.6577, "lng": -117.4232, "units": 96, "permitNumbers": ["B2404005BLDC"], "permits": [], "fields": []}
claimed = {"id": "hand-x", "name": "Has it", "address": "", "lat": 47.7, "lng": -117.4, "units": 6,
           "permitNumbers": ["B26M0001PDEV"], "permits": [], "fields": []}
near = {"id": "city-near", "name": "Down the block", "address": "", "lat": 47.6600, "lng": -117.4100,
        "units": 20, "permitNumbers": ["B2500001BLDC"], "permits": [], "fields": []}
projects = [redband, peyton, claimed, near]

PLACES = {"719 W Main Ave": (47.65844, -117.422615, "719 W MAIN AVE"),
          "200 N Division St": (47.6610, -117.4100, "200 N DIVISION ST")}   # about 110 m from "near"
def place(address):
    return PLACES.get(address)
def lookup_parcel(pin):
    return {"25264.0001": (47.6330, -117.4700, "3551 W 25TH AVE")}.get(pin)

items = [{"permit": x} for x in ("b26m0001pdev", "B22M0118PDEV", "B23M0059PDEV", "B26M0031PDEV", "B25M0099PDEV",
                                  "B25M0098PDEV", "B25M0097PDEV", "B99M0000PDEV")]
import json, tempfile
path = os.path.join(tempfile.mkdtemp(), "anchors.json")
json.dump({"anchors": items + [{"permit": "B22M0118PDEV"}]}, open(path, "w"))
loaded = anchors.load(path, tempfile.mkdtemp())   # not the repo's own data/anchors/
check([a["permit"] for a in loaded][:2] == ["B26M0001PDEV", "B22M0118PDEV"] and len(loaded) == 8,
      "upper case, no repeats")
check(anchors.load("/nonexistent.json", "/nonexistent") == [], "no file, no anchors")
folder = tempfile.mkdtemp()
json.dump({"permit": "b26m0099pdev", "name": "From the editor", "own": True}, open(os.path.join(folder, "B26M0099PDEV.json"), "w"))
open(os.path.join(folder, "broken.json"), "w").write("{")
both = anchors.load(path, folder)
check(len(both) == 9 and both[-1]["permit"] == "B26M0099PDEV" and both[-1]["own"], "one file per anchor from Add project, too")

review_queue.reset()
out, warnings = anchors.apply(projects, loaded, records, exports, monthly, place, lookup_parcel, since_for, {})
ids = [p["id"] for p in out]
check(not any("B26M0001PDEV" in w for w in warnings) and claimed["permitNumbers"] == ["B26M0001PDEV"],
      "a permit a project already has: nothing to do")
check("B22M0118PDEV" in redband["permitNumbers"] and redband["units"] == 48
      and any("joined Redband" in w and "same address" in w for w in warnings),
      f"Red Band: the pre-dev joins C & D by address, and 48 stays over 384: {warnings}")
crescent = next(p for p in out if p["id"] == "city-b23m0059pdev")
check(crescent["name"] == "Crescent Building Cou" or crescent["name"].lower() == "crescent building cou", crescent["name"])
check(crescent["units"] == 90 and "B23M0059PDEV" in crescent["unitsSource"] and crescent["status"] == "Pre-Application"
      and crescent["address"] == "719 W Main Ave" and abs(crescent["lat"] - 47.65844) < 1e-6,
      f"Crescent: its own project, placed by address, 90 homes: {crescent}")
check(crescent["projectType"] == "Housing" and "_trust" in crescent, "typed and ranked")
stirling = next(p for p in out if p["id"] == "city-b26m0031pdev")
check(abs(stirling["lat"] - 47.6330) < 1e-6 and stirling["units"] == 111 and stirling["parcelId"] == "25264.0001"
      and "parcel 25264.0001" in stirling["stageSource"],
      f"Stirling Heights: placed by its parcel, ahead of the permit map's point: {stirling}")
check(stirling["permits"][0]["url"] == "https://aca.example/B26M0031PDEV", "the permit's link")
check(ids == ["city-b23m0059pdev", "city-b26m0031pdev"], f"only those two are new: {ids}")
queue = {i["key"]: i for i in review_queue.ITEMS}
check(queue["B25M0099PDEV"]["kind"] == "place" and queue["B25M0099PDEV"]["units"] == 12,
      "no address: listed on /admin/ to place")
check(queue["B25M0097PDEV"]["kind"] == "check" and "Down the block" in queue["B25M0097PDEV"]["source"],
      f"110 m from a project: asked, not added: {queue['B25M0097PDEV']}")
check("B25M0098PDEV" not in queue and any("B25M0098PDEV" in w and "Withdrawn" in w for w in warnings),
      "a withdrawn record is left off")
check(queue["B99M0000PDEV"]["kind"] == "place" and any("no city record" in w for w in warnings),
      "no record anywhere: listed")

# A second run (tomorrow's build) adds nothing twice.
review_queue.reset()
again, _ = anchors.apply(projects + out, loaded, records, exports, monthly, place, lookup_parcel, since_for, {})
check(again == [], "already on the map: nothing new")

# Different addresses: farther than 60 m apart, two projects; closer, ask.
review_queue.reset()
corner = dict(near, id="city-corner", name="Corner", address="210 N Division St", lat=47.6612, lng=-117.4101)
two, _ = anchors.apply([corner], [{"permit": "B25M0097PDEV"}], {}, exports, {}, place, None, since_for, {})
check(two == [] and review_queue.ITEMS[0]["kind"] == "check", "a different address 20 m away: asked")
review_queue.reset()
corner.update(lat=47.6625)
two, _ = anchors.apply([corner], [{"permit": "B25M0097PDEV"}], {}, exports, {}, place, None, since_for, {})
check(len(two) == 1 and not review_queue.ITEMS, "a different address 170 m away: its own project")

# An expired record is Stalled, not gone; half an address is no address; the
# last map's pin places a permit nothing else can.
review_queue.reset()
exp = {"B2510088BLDC": {"id": "B2510088BLDC", "type": "Commercial Building Addition", "title": "THE JAMES",
                        "description": "140 unit apartments", "address": "7 W, SPOKANE WA", "status": "Expired",
                        "date": "2025-06-01"}}
prev = [{"id": "hand-the-james", "name": "The James", "permitNumbers": ["B2510088BLDC"], "lat": 47.63, "lng": -117.37}]
cache = {}
j, w = anchors.apply([], [{"permit": "B2510088BLDC"}], {}, exp, {}, place, None, since_for, {}, geocache=cache,
                     previous=prev)
check(len(j) == 1 and j[0]["status"] == "Stalled" and j[0]["address"] == "" and j[0]["lat"] == 47.63
      and "last map" in j[0]["stageSource"], f"expired: Stalled, placed from the last map: {j}")
check(anchors.street("0 Unassigned Address, Spokane WA") == "" and anchors.street("7 W") == ""
      and anchors.street("409 S CHESTNUT ST, SPOKANE WA") == "409 S Chestnut St", "half addresses")
j, w = anchors.apply([], [{"permit": "B23M0059PDEV"}], {}, exports, {}, place, None, since_for, {}, geocache=cache)
check(cache.get("address:719 W MAIN AVE", {}).get("lat") == 47.65844, "an address answer is kept in the geocache")
j, w = anchors.apply([], [{"permit": "B23M0059PDEV"}], {}, exports, {}, None, None, since_for, {}, geocache=cache)
check(len(j) == 1 and j[0]["lat"] == 47.65844, "and used next time, with no locator")

# "join": the anchor IS that project, wherever its record says it is.
review_queue.reset()
plat = {"id": "plat-15th", "name": "15th Ave. & Helena St.", "address": "1595 E 15th Ave", "lat": 47.6390,
        "lng": -117.3870, "units": 2, "permitNumbers": ["B2520241BLDR"], "permits": [], "fields": []}
j, w = anchors.apply([plat], [{"permit": "B23M0059PDEV", "join": "plat-15th"}, {"permit": "B98M0000PDEV", "join": "plat-15th"}],
                     {}, exports, {}, place, None, since_for, {})
check(j == [] and plat["permitNumbers"] == ["B2520241BLDR", "B23M0059PDEV", "B98M0000PDEV"]
      and plat["units"] == 2 and not review_queue.ITEMS, "joined, with or without a record; 2 homes stand (unranked = rank 5)")

# A pin from an edit places an anchor nothing else can (River Ridge, picked in /admin/).
review_queue.reset()
j, _ = anchors.apply([], [{"permit": "B25M0099PDEV"}], {}, exports, {}, place, None, since_for, {},
                     pins={"B25M0099PDEV": (47.70, -117.45)})
check(len(j) == 1 and j[0]["lat"] == 47.70 and "your pin" in j[0]["stageSource"] and not review_queue.ITEMS,
      "placed by your pin")
pd = tempfile.mkdtemp()
os.makedirs(os.path.join(pd, "2026", "12"))
json.dump({"project": "city-b23m0096pdev", "permits": ["B23M0096PDEV"], "at": "2026-12-05T20:00:00Z",
           "set": {"lat": 47.7, "lng": -117.4}}, open(os.path.join(pd, "2026", "12", "a.json"), "w"))
json.dump({"project": "x", "permits": ["B1"], "at": "2026-12-05T20:01:00Z", "set": {"name": "No pin"}},
          open(os.path.join(pd, "2026", "12", "b.json"), "w"))
import edits
check(edits.pins(pd) == {"B23M0096PDEV": (47.7, -117.4)}, "edits.pins()")

# "separate": its own project even on a parcel another project holds.
review_queue.reset()
sharer = {"id": "city-b24m0035pdev", "name": "Illinois Assisted Living", "address": "2600 E Illinois Ave",
          "parcelId": "35091.2706", "lat": 47.6810, "lng": -117.3716, "units": 88, "permitNumbers": ["B24M0035PDEV"],
          "permits": [], "fields": []}
kx = {"B23M0039PDEV": {"id": "B23M0039PDEV", "type": "Pre-Development Conference", "title": "KODIAK ILLINOIS APARTMENTS",
                       "description": "78 units across three buildings", "address": "2600 E ILLINOIS AVE, SPOKANE WA",
                       "status": "Final", "date": "2023-03-01"}}
j, _ = anchors.apply([sharer], [{"permit": "B23M0039PDEV", "parcel": "35091.2706", "lat": 47.681027, "lng": -117.371614,
                                 "own": True, "separate": True}], {}, kx, {}, place, None, since_for, {})
check(len(j) == 1 and j[0]["units"] == 78 and sharer["permitNumbers"] == ["B24M0035PDEV"], "separate: two projects")
j, _ = anchors.apply([sharer], [{"permit": "B23M0039PDEV", "parcel": "35091.2706", "own": True}], {}, kx, {},
                     place, None, since_for, {})
check(j == [] and "B23M0039PDEV" in sharer["permitNumbers"], "without it, the same parcel joins")

# The anchor's own point wins; the Peyton is 90 m from the Crescent, at another address: no false join.
review_queue.reset()
one, _ = anchors.apply([peyton], [{"permit": "B23M0059PDEV", "lat": 47.6584, "lng": -117.4226}], {}, exports, {},
                       None, None, since_for, {})
check(len(one) == 1 and one[0]["lat"] == 47.6584 and "anchor's own point" in one[0]["stageSource"],
      "a hand point wins, and a different building nearby isn't a match")

# --- tag(): an anchor's permits are one project's housing --------------------------------------
recs = {"B2406223BLDC": {"id": "B2406223BLDC", "kind": "building", "housing": False, "type": "Commercial Building New",
                         "notes": "Lyons"},
        "B2406224BLDC": {"id": "B2406224BLDC", "kind": "building", "housing": False, "type": "Commercial Building New",
                         "notes": "Lyons"},
        "B2406225ELEC": {"id": "B2406225ELEC", "kind": "other", "housing": False, "type": "Electrical", "notes": ""},
        "B2503736BLDC": {"id": "B2503736BLDC", "kind": "building", "housing": False, "type": "Commercial Building New",
                         "notes": ""}}
anchors.tag(recs, [{"permit": "B2406223BLDC", "permits": ["B2406224BLDC", "B2406225ELEC"]},
                   {"permit": "B2503736"}, {"permit": "X", "join": "y"}])
check(recs["B2406224BLDC"]["anchor_key"] == "B2406223BLDC" and recs["B2406224BLDC"]["housing"]
      and "anchor_key" not in recs["B2406225ELEC"], "building permits tagged; trades not")
check(recs["B2503736BLDC"]["anchor_key"] == "B2503736", "an 8-character permit stem")
grouped = cr.group_records([dict(r, opened="2024-01-01", parcel=p, address="", plat="")
                            for r, p in ((recs["B2406223BLDC"], "1"), (recs["B2406224BLDC"], "2"))])
check(len(grouped) == 1, "different parcels, one anchor: one project")

# ---- Merge and Split off (issue 201) ----
# The newest anchor for a permit wins: a merge or split file beats data/anchors.json and older files.
path = os.path.join(tempfile.mkdtemp(), "anchors.json")
json.dump({"anchors": [{"permit": "B2400001BLDC"}, {"permit": "B2400002BLDC", "permits": ["B2400003BLDC"]},
                       {"permit": "B2400004BLDC", "join": "city-b2400001bldc"}]}, open(path, "w"))
folder = tempfile.mkdtemp()
json.dump({"via": "merge", "at": "2026-12-05T10:00:00Z", "into": "city-b2400001bldc", "intoPermits": ["B2400001BLDC"],
           "anchors": [{"permit": "B2400003BLDC", "join": "city-b2400001bldc"}]},
          open(os.path.join(folder, "merge-20261205T100000Z-aaa.json"), "w"))
json.dump({"via": "split", "at": "2026-12-05T11:00:00Z", "anchors": [{"permit": "B2400004BLDC", "separate": True}]},
          open(os.path.join(folder, "split-20261205T110000Z-B2400004BLDC.json"), "w"))
json.dump({"via": "split", "at": "2026-12-05T09:00:00Z", "anchors": [{"permit": "B2400003BLDC", "separate": True}]},
          open(os.path.join(folder, "split-20261205T090000Z-B2400003BLDC.json"), "w"))
got = {a["permit"]: a for a in anchors.load(path, folder)}
check(list(got) == ["B2400001BLDC", "B2400002BLDC", "B2400004BLDC", "B2400003BLDC"], f"one each, first place kept {list(got)}")
check(got["B2400003BLDC"].get("join") == "city-b2400001bldc" and got["B2400003BLDC"]["intoPermits"] == ["B2400001BLDC"]
      and not got["B2400003BLDC"].get("separate"), "the 10:00 merge beats the 09:00 split")
check(got["B2400004BLDC"].get("separate") and not got["B2400004BLDC"].get("join"), "a split beats the list's join")
check(got["B2400002BLDC"]["permits"] == [], "a newer anchor takes its permit out of an older anchor's list")

# Merge two city projects: their records share a join key, so they're grouped (and built) as one.
def rec(rid, parcel, notes):
    return {"id": rid, "kind": "building", "type": "Commercial Building New", "notes": notes, "parcel": parcel,
            "address": "", "plat": "", "opened": "2024-01-0" + rid[-5], "status": "Issued"}
two = {"B2400001BLDC": rec("B2400001BLDC", "11", "Riverside Lofts new apartments"),
       "B2400005BLDC": rec("B2400005BLDC", "22", "Maple Court new apartments")}
check(len(cr.group_records(list(two.values()))) == 2, "two parcels, two names: two projects")
anchors.tag(two, [{"permit": "B2400005BLDC", "join": "city-b2400001bldc"}])
check(len(cr.group_records(list(two.values()))) == 1 and two["B2400005BLDC"]["join_key"] == "city-b2400001bldc",
      "merged: one project")
# Split off: a permit on a shared parcel stands alone; the others stay together.
three = {k: rec(k, "33", n) for k, n in (("B2400006BLDC", "Elm Row new duplex"), ("B2400007BLDC", "Elm Row new duplex"),
                                         ("B2400008BLDC", "Elm Row new duplex"))}
check(len(cr.group_records(list(three.values()))) == 1, "one parcel, one name: one project")
anchors.tag(three, [{"permit": "B2400007BLDC", "separate": True}])
groups = cr.group_records(list(three.values()))
check(sorted(len(g["records"]) for g in groups) == [1, 2]
      and [r["id"] for g in groups if len(g["records"]) == 1 for r in g["records"]] == ["B2400007BLDC"], "split off: its own project")

# Merge into a project not built from city records (a contract): the permit moves after the build.
review_queue.reset()
contract = {"id": "mfte-1-w-main-ave", "name": "1 W Main Multifamily", "permitNumbers": [], "permits": [], "fields": []}
city = {"id": "city-b2400009bldc", "name": "B2400009BLDC", "permitNumbers": ["B2400009BLDC"], "fields": [],
        "permits": [{"id": "B2400009BLDC", "type": "Commercial Building New"}]}
held = {"id": "city-b2400010bldc", "name": "Two permits", "permitNumbers": ["B2400010BLDC", "B2400011BLDC"], "fields": [],
        "permits": [{"id": "B2400010BLDC"}, {"id": "B2400011BLDC"}]}
everyone = [contract, city, held]
w = anchors.rejoin(everyone, [{"permit": "B2400009BLDC", "join": "mfte-1-w-main-ave"},
                              {"permit": "B2400011BLDC", "join": "gone-id", "intoPermits": ["B2400009BLDC"]}], {}, {}, {})
check(city not in everyone and contract["permitNumbers"] == ["B2400009BLDC", "B2400011BLDC"], f"merged into the contract {w}")
check(held in everyone and held["permitNumbers"] == ["B2400010BLDC"] and held["permits"] == [{"id": "B2400010BLDC"}],
      "found by its permits when its id changed; a project keeping other permits stays")
check(anchors.rejoin(everyone, [{"permit": "B2400010BLDC", "join": "nowhere"}], {}, {}, {}) == []
      and "B2400010BLDC" in held["permitNumbers"], "no project to join: nothing moves")

# Same as… names contract projects in a merge file; the newest merge wins.
folder = tempfile.mkdtemp()
json.dump({"via": "merge", "at": "2026-12-05T10:00:00Z", "into": "city-a", "intoPermits": ["b1"], "contracts": ["mfte-x"],
           "anchors": []}, open(os.path.join(folder, "merge-1.json"), "w"))
json.dump({"via": "merge", "at": "2026-12-05T12:00:00Z", "into": "city-b", "contracts": ["mfte-x", "p2p-y"], "anchors": []},
          open(os.path.join(folder, "merge-2.json"), "w"))
json.dump({"permit": "B5"}, open(os.path.join(folder, "B5.json"), "w"))
aliases = anchors.contract_aliases(folder)
check(sorted(aliases) == ["mfte-x", "p2p-y"] and aliases["mfte-x"]["into"] == "city-b", f"contract aliases {aliases}")
check(anchors.find_alias([{"id": "city-z", "permitNumbers": ["B1"]}], {"into": "city-a", "intoPermits": ["B1"]})["id"] == "city-z"
      and anchors.find_alias([], {"into": "city-a"}) is None, "found by id, else by permits")

print(f"{ok} checks passed")
