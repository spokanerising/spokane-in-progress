"""plats.py: the city's plat layers (issue #72). Which plats count as 2+ unit
housing (never single-family subdivisions), pairing preliminary with final
plats, grouping permits inside a plat, the Plat line, plat-only projects, and
the cache when the city's server is down. No network: the layers are faked."""
import json, os, sys, tempfile
from datetime import date, timedelta
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import plats
import city_records as cr

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

TODAY = date.today()
def ms(days_ago):
    d = TODAY - timedelta(days=days_ago)
    return int((d - date(1970, 1, 1)).total_seconds() * 1000)

def square(x0, y0, size=0.001):
    return [[[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]]]

def feat(name, ptype, lots, sf, mf, x, y, updated=30, final=None, size=0.001):
    a = {"PlatName": name, "PlatType": ptype, "NumLots": lots, "SF_Units": sf, "MF_Units": mf,
         "PlatAcres": 0.3, "LastUpdate": ms(updated)}
    if final is not None:
        a.update({"FinalDate": ms(final), "AuditorDocID": "DOC1"})
    return {"attributes": a, "geometry": {"rings": square(x, y, size)}}

# Real names and numbers from the layers, Nov. 28, 2026, on made-up squares.
PRELIM = [
    feat("Thor Townhomes Preliminary Short Plat", "SP", 6, 6, 0, -117.400, 47.600),
    feat("Atlantic Cottages Unit Lot Subdivision", "SP", 8, 8, 0, -117.410, 47.600),
    feat("8th Ave Duplexes", "SP", 2, 0, 2, -117.420, 47.600),
    feat("Euclid Preliminary Short Plat", "SP", 2, 2, 0, -117.430, 47.600),
    feat("Eagle Bluff Preliminary Long Plat/PUD", "PUD", 459, 331, 33, -117.440, 47.600, size=0.01),
    feat("Latah Glen", "LP", 142, 142, 0, -117.460, 47.600, size=0.01),
    feat("Spofford Duplexes Preliminary Short Plat", "SP", 4, 0, 4, -117.480, 47.600, updated=400),
    feat("Old Fourplex Short Plat", "SP", 2, 0, 8, -117.490, 47.600, updated=365 * 4),
    feat("Complex Medical Short Plat", "SP", 2, 2, 0, -117.500, 47.600),
]
FINAL = [
    feat("Spofford Duplexes Final Short Plat", "SP", 4, 0, 4, -117.480, 47.600, updated=200, final=270),
    feat("York Duplexes Final City Short Plat", "SP", 2, 2, 0, -117.510, 47.600, updated=900, final=900),
    feat("Garland Final Short Plat", "SP", 2, 2, 0, -117.520, 47.600, updated=100, final=100),
]

def fake_get(answers):
    def get(url, params, timeout=60):
        if "Assessor" in url:
            return {"features": [{"attributes": {"site_address": "1904 E SHARP AVE", "PID_NUM": "35162.1501"}}]}
        if answers is None:
            raise RuntimeError("down")
        return {"features": answers["/39/" in url and "p" or "f"]}
    return get

work = tempfile.mkdtemp()
cache = os.path.join(work, "plats.json")
sites, warnings = plats.fetch(cache, fake_get({"p": PRELIM, "f": FINAL}))
check(warnings == [], warnings)
by = {s["name"]: s for s in sites}
check(len(sites) == len(PRELIM) + 2, f"Spofford pairs with its final plat; York and Garland stand alone: {sorted(by)}")

# --- 2+ units only ---------------------------------------------------------
q = {n: plats.qualifies(s) for n, s in by.items()}
check(q["Thor Townhomes Preliminary Short Plat"], "townhomes by name")
check(q["8th Ave Duplexes"], "duplex units")
check(q["Spofford Duplexes Preliminary Short Plat"] and q["York Duplexes Final City Short Plat"], "duplexes by name")
check(not q["Atlantic Cottages Unit Lot Subdivision"], "cottages can be detached houses: not on their own")
check(plats.groupable(by["Atlantic Cottages Unit Lot Subdivision"]), "...but permits inside it still group")
check(not q["Euclid Preliminary Short Plat"], "a plain lot split isn't housing")
check(not q["Eagle Bluff Preliminary Long Plat/PUD"], "a mostly single-family PUD isn't, despite 33 MF")
check(not q["Latah Glen"] and not plats.groupable(by["Latah Glen"]), "a single-family subdivision isn't")
check(not q["Complex Medical Short Plat"], "'complex' isn't a plex")
check(not plats.groupable(by["Eagle Bluff Preliminary Long Plat/PUD"]), "big plats never group")

# --- pairing, live, names ---------------------------------------------------
sp = by["Spofford Duplexes Preliminary Short Plat"]
check(sp["finalDate"] == (TODAY - timedelta(days=270)).isoformat() and sp["hasPreliminary"], "final date carried")
check(plats.is_live(sp, TODAY), "final plat recorded within two years: live")
check(not plats.is_live(by["York Duplexes Final City Short Plat"], TODAY), "final plat 2.5 years ago: not live")
check(not plats.is_live(by["Old Fourplex Short Plat"], TODAY), "a four-year-old preliminary plat: not live")
check(plats.display_name("Thor Townhomes Preliminary Short Plat") == "Thor Townhomes", "display name")
check(plats.display_name("Atlantic Cottages Unit Lot Subdivision") == "Atlantic Cottages Unit Lot Subdivision",
      "unit lot subdivision kept")
check(plats.stem("Spofford Duplexes Final Short Plat") == plats.stem("Spofford Duplexes Preliminary Short Plat"),
      "stems pair")
check("final plat recorded" in plats.plat_line(sp) and plats.plat_line(sp).startswith("Spofford Duplexes: 4-lot short plat"),
      plats.plat_line(sp))

# --- grouping permits inside a plat -----------------------------------------
def rec(pid, x, y, notes, parcel):
    return {"id": pid, "type": "Residential Building Permit", "status": "Issued", "opened": "2026-05-01",
            "parcel": parcel, "address": "", "notes": notes, "neighborhood": "", "lat": y, "lng": x, "aca": "",
            "kind": "building", "housing": True}
records = {
    "B1": rec("B1", -117.3998, 47.6002, "New Townhouse - One family house attached-ACME HOMES", "1.1"),
    "B2": rec("B2", -117.3994, 47.6006, "New Townhouse - One family house attached-OTHER LLC", "1.2"),
    "B3": rec("B3", -117.3500, 47.6500, "New Townhouse - One family house attached-THIRD CO", "9.9"),
}
plats.tag(records, sites)
check(records["B1"]["plat"] == records["B2"]["plat"] == sites[[s["name"] for s in sites].index(
      "Thor Townhomes Preliminary Short Plat")]["key"] and "plat" not in records["B3"], "tagged by point")
groups = cr.group_records(list(records.values()))
check(sorted(len(g["records"]) for g in groups) == [1, 2], "different lots, builders: one project by plat")

# --- enrich ---------------------------------------------------------------
history = {}
def since_for(h, pid, stage, fallback):
    return fallback
projects = [
    {"id": "city-b1", "name": "1904 E Sharp Townhomes", "autoAdded": True, "units": None, "lat": 47.6004,
     "lng": -117.3996, "permitNumbers": ["B1", "B2"], "fields": [{"label": "Stage", "value": "Approved"},
     {"label": "Source", "value": "x"}]},
    {"id": "hand", "name": "Hand Typed", "units": 3, "lat": 47.6005, "lng": -117.4195, "permitNumbers": [],
     "fields": [{"label": "Stage", "value": "Applied"}]},
    {"id": "eagle", "name": "Some Apartments", "units": None, "lat": 47.605, "lng": -117.435, "permitNumbers": [],
     "fields": []},
]
used, w = plats.enrich(projects, sites, records)
p0, p1, p2 = projects
check(p0["name"] == "Thor Townhomes" and p0["units"] == 6 and p0["unitsSource"].startswith("city plat map"),
      f"auto project named and filled {p0}")
check([f["label"] for f in p0["fields"]] == ["Stage", "Housing units", "Plat", "Source"], p0["fields"])
check(p1["units"] == 3 and p1["name"] == "Hand Typed" and any(f["label"] == "Plat" for f in p1["fields"]),
      "hand values win; Plat line added")
check("plat" not in p2, "a big single-family PUD doesn't enrich")

# --- plat-only projects -------------------------------------------------------
only, w = plats.only_projects(sites, used, projects, since_for, history, TODAY, fake_get({"p": [], "f": []}),
                              cache)
ids = sorted(p["id"] for p in only)
check(ids == ["plat-spofford-duplexes"], f"only live, 2+ unit plats nobody covers: {ids} {w}")
o = only[0]
check(o["status"] == "Pre-Application" and o["units"] == 4 and o["address"] == "1904 E Sharp Ave"
      and o["parcelId"] == "35162.1501" and o["permits"] == [], o)
check(json.load(open(cache))["plats"][sp["key"]]["address"] == "1904 E SHARP AVE", "parcel lookup cached")

# Building permits inside it later: the city project covers it, no plat-only entry.
projects.append({"id": "city-x", "lat": 47.6005, "lng": -117.4795, "permitNumbers": [], "fields": []})
only, w = plats.only_projects(sites, set(), projects, since_for, history, TODAY, fake_get(None), cache)
check(not any(p["id"] == "plat-spofford-duplexes" for p in only), "covered by a project: gone")

# A project by the same name elsewhere, or a building permit inside (even a
# finaled one), means it isn't a plat-only proposal.
only, w = plats.only_projects(sites, set(), [{"id": "x", "name": "Spofford Duplexes", "lat": 1, "lng": 1}],
                              since_for, history, TODAY, fake_get(None), cache)
check("plat-spofford-duplexes" not in {o["id"] for o in only}, f"same name: covered {only}")
built = {"F1": dict(rec("F1", -117.4795, 47.6005, "New Duplex - Apartment building 2 units-X", "5.5"), status="Finaled")}
only, w = plats.only_projects(sites, set(), [], since_for, history, TODAY, fake_get(None), cache, records=built)
check("plat-spofford-duplexes" not in {o["id"] for o in only} and len(only) == 2, f"a finaled duplex inside: not a proposal {only}")
check(plats.display_name("Sun on summit Townhomes") == "Sun on Summit Townhomes", plats.display_name("Sun on summit Townhomes"))
check(plats.display_name("THE VISTAS AT BEACON HILL") == "The Vistas at Beacon Hill", plats.display_name("THE VISTAS AT BEACON HILL"))
check(plats.display_name("8th Ave Duplexes") == "8th Ave Duplexes", "numbers kept")

# A house-number range the address locator can't place, found on a plat.
lacey = dict(next(x for x in sites if x["name"].startswith("Thor")), address="2739 E DALKE LN")
check(plats.place_in_range("2715-2779 E Dalke", [lacey])[2] == "2739 E DALKE LN", "range placed on a plat")
check(plats.place_in_range("2715-2779 W Dalke", [lacey]) is None and plats.place_in_range("2739 E Dalke", [lacey]) is None,
      "wrong side of town, or not a range: no")

# --- the city's server down ------------------------------------------------------
sites2, warnings = plats.fetch(cache, fake_get(None))
check(len(sites2) == len(sites) and any("didn't answer" in x for x in warnings), "cache used when down")
check(next(s for s in sites2 if s["key"] == sp["key"])["address"] == "1904 E SHARP AVE", "lookups survive")

# --- condominiums ----------------------------------------------------------------
def condo_get(url, params, timeout=60):
    if "/43/" in url:
        return {"features": [{"attributes": {"CONDO_NAME": "CASPER CONDOMINIUMS"}, "geometry": {"rings": square(-117.6, 47.6)}}]}
    return {"features": [{"attributes": {"CONDO_NAME": "CASPER CONDOMINIUMS", "n": 12}}]}
condo_cache = os.path.join(work, "condos.json")
condos, w = plats.fetch_condos(condo_cache, condo_get)
check(w == [] and condos["CASPER CONDOMINIUMS"]["units"] == 12, condos)
cp = [{"id": "c", "units": None, "lat": 47.6005, "lng": -117.5995, "fields": [{"label": "Stage", "value": "Approved"}]},
      {"id": "d", "units": 20, "lat": 47.6005, "lng": -117.5995, "fields": []},
      {"id": "e", "units": None, "lat": 47.7, "lng": -117.5995, "fields": []}]
plats.enrich_condos(cp, condos)
check(cp[0]["units"] == 12 and [f["label"] for f in cp[0]["fields"]] == ["Stage", "Housing units", "Condominium"]
      and cp[0]["fields"][2]["value"] == "Casper Condominiums: 12 units recorded", cp[0])
check(cp[1]["units"] == 20 and "condo" not in cp[2], "units kept; outside untouched")
condos, w = plats.fetch_condos(condo_cache, fake_get(None))
check("CASPER CONDOMINIUMS" in condos and w, "condo cache used when down")

# --- water meters: construction evidence ---------------------------------------------
b = {"id": "B", "kind": "building", "housing": True, "status": "Issued", "opened": "2026-01-01",
     "notes": "New Duplex - Apartment building 2 units-X", "type": "Residential Building Permit"}
meter = {"id": "W", "kind": "other", "status": "Pending", "opened": "2026-06-01", "type": "Water Meter Permit"}
old_meter = dict(meter, opened="2025-06-01")
check(cr.assess([b], [meter], {})[0] == "Under Construction", "meter since the building permit")
check(cr.assess([b], [old_meter], {})[0] == "Approved", "a meter from before doesn't count")
check(cr.assess([b], [dict(meter, status="Closed - Withdrawn")], {})[0] == "Approved", "a withdrawn meter doesn't")

print(f"{ok} checks passed")
