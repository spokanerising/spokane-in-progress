"""accela.py (issue 158): reading the permit portal's CSV exports into a
lasting archive (newest export wins, nothing forgotten, columns by name),
whole descriptions for the city map's one-line notes, which records are 2+
new homes, rows for /admin/'s To review list (covered, same address, dead,
36-month window), filling blanks only, and the weekly report's 0 for a
permit that carries on another's work. No network."""
import csv, json, os, sys, tempfile
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import accela

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

tmp = tempfile.mkdtemp()
os.chdir(tmp)
os.makedirs("data")
os.makedirs("ex")

def write(name, header, rows):
    with open(os.path.join("ex", name), "w", encoding="utf-8-sig", newline="") as handle:
        w = csv.writer(handle, quoting=csv.QUOTE_ALL)
        w.writerow(header + [""])       # the portal ends each line with a comma
        for r in rows:
            w.writerow(r + [""])

BLD = ["Date", "Record Number", "Record Type", "Project Title", "Description", "Address", "Expiration", "Status"]
write("RecordList20261101.csv", BLD, [
    ["01/15/2025", "B2500821BLDC", "Commercial Building New", "Falls Tower",
     "New multifamily residential building with 12 stories above grade, 36 units. **All trade permits to be pulled separately**",
     "700 N LINCOLN ST, SPOKANE WA 99201 United States", "", "Plan Review"],
    ["03/01/2024", "B2400001BLDC", "Commercial Building New", "Detached Garage", "Detached 7 unit Garage", "1 W MAIN AVE, SPOKANE WA", "", "Issued"],
])
write("RecordList20261204.csv", BLD, [
    ["01/15/2025", "b2500821bldc", "Commercial Building New", "Falls Tower",
     "New multifamily residential building with 12 stories above grade, 36 units. **All trade permits to be pulled separately**",
     "700 N LINCOLN ST, SPOKANE WA 99201 United States", "", "Issued"],
])
INC = ["Date", "Record Number", "Record Type", "Description", "Project Name"]
write("2026-12-04-parking-to-people.csv", INC, [
    ["11/11/2026", "D26-185INCT", "Parking to People", "29 permanent rental homes", "Great Northern"]])

records = accela.update("ex", "data/archive.json", "data/summary.json")
f = records["B2500821BLDC"]
check(f["status"] == "Issued" and f["asOf"] == "2026-12-04" and f["firstSeen"] == "2026-11-01", f"newest export wins: {f}")
check(f["address"] == "700 N LINCOLN ST" and f["date"] == "2025-01-15", "address and date tidied")
check(records["B2400001BLDC"]["asOf"] == "2026-11-01", "a record missing from a later export is kept")
check(records["D26-185INCT"]["title"] == "Great Northern" and "address" in records["D26-185INCT"], "Project Name column, missing Address blank")
summary = json.load(open("data/summary.json"))
check(summary["types"]["Commercial Building New"] == {"records": 2, "asOf": "2026-12-04"}, f"summary for /admin/: {summary}")
os.remove("ex/RecordList20261101.csv")
records = accela.update("ex", "data/archive.json", "data/summary.json")
check("B2400001BLDC" in records, "the archive outlives its file")

# --- which records are new homes ---------------------------------------------------------------
def rec(type_, title, desc, status="Issued", when="2026-06-01", rid="B2600099BLDC", address="10 E MAIN AVE"):
    return {"id": rid, "type": type_, "title": title, "description": desc, "status": status, "date": when, "address": address, "asOf": "2026-12-04"}
check(accela.is_homes(f) and accela.units_of(f) == 36, "Falls Tower: 36 homes from the whole description")
check(not accela.is_homes(records["B2400001BLDC"]), "a 7-unit garage isn't homes")
check(not accela.is_homes(rec("Pre-Development Conference", "Two Main Suites", "10,000sf of hotel remodel (22 units)")), "a hotel isn't homes")
check(not accela.is_homes(rec("Commercial Building New", "Sundance Plaza - New Shell", "Shell for future 2 unit retail space")), "a retail shell isn't homes")
check(accela.is_homes(rec("SEPA Review", "SEPA - NEPDA", "4 story mixed use building with 30 residential units and a commercial shell for childcare")),
      "homes over a commercial shell are homes")
check(not accela.is_homes(rec("Commercial Building Remodel", "Office TI", "Tenant improvement for 3 units of office")), "a remodel without new homes")
check(accela.is_homes(rec("Commercial Building Remodel", "Wharton Lofts", "Conversion of commercial space to 17 residential units")), "a conversion to homes")
check(not accela.is_homes(records["D26-185INCT"]), "incentive applications aren't projects")
check(not accela.is_homes(rec("Commercial Building New", "Single family", "New single family residence with attached garage")), "one house isn't 2+ homes")
check(accela.stage_of(rec("Pre-Development Conference", "x", "x", status="Final")) == "Pre-Application", "a held pre-dev meeting")
check(accela.stage_of(rec("SEPA Review", "x", "x", status="Closed")) == "Applied", "a SEPA review")
check(accela.stage_of(rec("Commercial Building New", "x", "x", status="Withdrawn")) is None, "withdrawn is dead")
check(accela.tidy("New 4 story apartment building. 20 Units**All trade permits to be pulled separately") == "New 4 story apartment building. 20 Units.",
      "trade-permit notes trimmed")

# --- whole descriptions for the city map ---------------------------------------------------------
city = {"B2500821BLDC": {"id": "B2500821BLDC", "notes": "Falls Tower", "type": "Commercial Building New"},
        "B2600000BLDC": {"id": "B2600000BLDC", "notes": "New 4 unit apartments", "type": "Commercial Building New"}}
check(accela.full_notes(city, records) == 1 and "36 units" in city["B2500821BLDC"]["fullNotes"], "whole description added")
check("fullNotes" not in city["B2600000BLDC"], "nothing when the export doesn't have it")
import city_records as cr
r = dict(city["B2500821BLDC"], kind="building", status="Issued", opened="2025-01-15", parcel="", address="")
check(not cr.is_housing(r, None) and cr.is_housing({"notes": r["fullNotes"], "type": r["type"]}, None),
      "the map's note alone wouldn't say housing; the whole description does")

# --- rows for /admin/ ------------------------------------------------------------------------------
today = date(2026, 12, 4)
exports = {
    "B2500821BLDC": f,
    "B23M0001PDEV": rec("Pre-Development Conference", "Old Apartments", "New 40 unit apartments", status="Final", when="2023-06-01", rid="B23M0001PDEV"),
    "B24M0002PDEV": rec("Pre-Development Conference", "Recent Townhomes", "Six townhomes, 6 units", status="Final", when="2024-06-01", rid="B24M0002PDEV", address="22 W ELM ST"),
    "B2600003BLDC": rec("Commercial Building New", "Gone Apartments", "New 12 unit apartments", status="Withdrawn", rid="B2600003BLDC"),
    "B2600004BLDC": rec("Commercial Building New", "Covered Apts", "New 8 unit apartments", rid="B2600004BLDC"),
    "B2600005BLDC": rec("Commercial Building New", "Same Address Apts", "New 8 unit apartments", rid="B2600005BLDC", address="500 W SAME AVE"),
}
out = {r["key"]: r for r in accela.rows(exports, lambda pn: pn == "B2600004BLDC", {"500 W SAME"}, today)}
check(set(out) == {"B2500821BLDC", "B24M0002PDEV", "B2600003BLDC"}, f"covered, same-address and 3-year-old pre-devs left out: {sorted(out)}")
check(out["B2600003BLDC"]["_dead"], "withdrawn goes to finish() as dead")
fr = out["B2500821BLDC"]
check(fr["units"] == 36 and fr["status"] == "Approved" and fr["address"] == "700 N Lincoln St" and fr["name"] == "Falls Tower"
      and fr["source"].startswith("Accela export (Commercial Building New") and "trade permits" not in fr["description"], f"row: {fr}")
check(out["B24M0002PDEV"]["status"] == "Pre-Application" and out["B24M0002PDEV"]["units"] == 6, "pre-dev row")
check(accela.rows({"X": rec("SEPA Review", "SEPA - Moody Apartments", "Construction of one 24-unit apartment complex", rid="B2601651SEPA", status="Closed")},
                  lambda pn: False, set(), today)[0]["name"] == "Moody Apartments", "'SEPA - ' trimmed from names")

# --- filling blanks on the map ---------------------------------------------------------------------
exports = {
    "B24M0021PDEV": rec("Pre-Development Conference", "Madison/Sharp", "New construction of a 40-unit apartment development", rid="B24M0021PDEV"),
    "B2415968BLDC": rec("Commercial Building New", "Bldg A", "New 4 story apartment building. 20 Units", rid="B2415968BLDC"),
    "B2415969BLDC": rec("Commercial Building New", "Bldg B", "New 4 story apartment building. 20 Units", rid="B2415969BLDC"),
    "B2600010BLDC": rec("Commercial Building New", "One", "New 3 story 9 unit apartments", rid="B2600010BLDC"),
}
projects = [
    {"id": "a", "units": None, "permitNumbers": ["B24M0021PDEV", "B2415968BLDC", "B2415969BLDC"], "fields": [{"label": "Stage", "value": "Approved"}], "description": ""},
    {"id": "b", "units": None, "permitNumbers": ["B2415968BLDC", "B2415969BLDC"], "fields": [], "description": ""},
    {"id": "c", "units": None, "permitNumbers": ["B2600010BLDC"], "fields": [], "description": "Typed by hand."},
    {"id": "d", "units": 12, "permitNumbers": ["B2600010BLDC"], "fields": [], "description": ""},
]
accela.fill(projects, exports)
a, b, c, d = projects
check(a["units"] == 40 and "B24M0021PDEV" in a["unitsSource"] and a["fields"][1]["label"] == "Housing units", f"the pre-dev's whole-project count: {a}")
check(b["units"] is None, "two buildings' counts aren't added up")
check(c["units"] == 9 and c["description"] == "Typed by hand.", "one building's count; a description isn't replaced")
check(d["units"] == 12 and d["description"].startswith("New 3 story 9 unit"), "a number on the map stays; a blank description is filled")

# --- the weekly report's 0 for a permit that carries on another's work ---------------------------
import build
with open("units.csv", "w", newline="") as handle:
    w = csv.DictWriter(handle, ["permit", "units", "brief_description", "detailed_description"])
    w.writeheader()
    w.writerow({"permit": "B2600511BLDC", "units": "0", "brief_description": "Great Northern Flats Apartments New to Replace B2310948BLDC",
                "detailed_description": "New 29 unit apartments building **Commence and complete work from permit B2310948BLDC**"})
    w.writerow({"permit": "B2600512BLDC", "units": "0", "brief_description": "Clubhouse", "detailed_description": "New clubhouse for 29 unit apartments"})
build.PERMIT_UNITS_PATH = "units.csv"
rows = build.load_city_permits()
check(rows["B2600511BLDC"]["units"] == "29" and rows["B2600511BLDC"]["units_from"] == "description", "Great Northern Flats: 29, not 0")
check(rows["B2600512BLDC"]["units"] == "0", "a clubhouse stays 0")

# --- a council contract beats a description's guess (Courtland Cottages) --------------------------
import incentives
p = {"units": 3, "unitsSource": "permit description", "fields": [{"label": "Housing units", "value": "3"}]}
check(incentives._fill_units(p, 4, "city MFTE contract") and p["units"] == 4 and p["fields"][0]["value"] == "4", "contract's 4 over the pre-dev's triplex")
for src in ("city weekly permit report", "edited by hand on 2026-11-28"):
    q = {"units": 3, "unitsSource": src, "fields": []}
    check(not incentives._fill_units(q, 4, "city MFTE contract") and q["units"] == 3, f"but not over {src}")
# The trust ladder (issue 186): a contract sits above a SEPA checklist.
q = {"units": 3, "unitsSource": "SEPA environmental checklist", "fields": []}
check(incentives._fill_units(q, 4, "city MFTE contract") and q["units"] == 4, "a contract over a SEPA checklist")

print(f"{ok} checks passed")
