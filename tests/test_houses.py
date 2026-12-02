"""houses.py (issue #123): which permits are new houses and ADUs, their stages,
short plats as projects, House + ADU pairs, the layer file, and one set of
totals. Then the site: the headline, the stage key, the Stats headline and
the neighborhood pages all show the same homes. No network."""
import json, os, re, sys, tempfile
from datetime import date
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO); sys.path.insert(0, HERE)
import houses

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

R = "Residential Building Permit"
def rec(pid, notes, status="Issued", parcel="", opened="2026-03-01", lat=47.66, lng=-117.40, typ=R):
    return {"id": pid, "type": typ, "notes": notes, "status": status, "parcel": parcel, "opened": opened,
            "address": "123 W MAIN AVE", "lat": lat, "lng": lng, "aca": f"https://aca.test/{pid}"}

# ---- what a permit is ------------------------------------------------------
K = houses.kind_of
check(K(rec("a", "New SFR - One family house detached-PARAS HOMES LLC")) == "house", "new SFR is a house")
check(K(rec("a", "OT-FIRE-26 New SFR - One family house detached")) == "house", "fire rebuild is a house")
check(K(rec("a", "New ADU - detached-Owner Builder")) == "adu", "new detached ADU")
check(K(rec("a", "Alteration to create ADU - Attached-Owner Builder")) == "adu", "a basement ADU in an existing home")
check(K(rec("a", "New SFR w/ Internal ADU - Owner Builder")) == "house+adu", "one permit for both")
for notes in ["Alteration to SFR", "Addition to SFR", "SFR fire damage remodel", "COU decrease units from duplex to SFR",
              "ADU Ramp", "New Ramp for Adult Family Home", "5plex to SFR COU", "New ADU with Garage ***Retroactive***",
              "New Townhouse - One family house attached", "New duplex"]:
    check(K(rec("a", notes)) is None, f"not a new house or ADU: {notes}")
check(K(rec("a", "New SFR", typ="Electrical Permit")) is None, "only building permits")

S = houses.stage_of
check(S("Issued") == "Under Construction" and S("Issued Extended") == "Under Construction", "issued = building")
check(S("CO Final") == "Complete" and S("Final Inspection Done") == "Complete", "final = complete")
check(S("Plan Review Approved") == "Approved" and S("Plan Review") == "Applied", "review stages")
check(S("Revisions Required") == "Applied" and S("Expired") is None and S("Withdrawn") is None, "dead permits drop")

# ---- plats -----------------------------------------------------------------
def site(key, ptype, lots, x, y, final="", updated="2026-06-01", units=None, parcel="", name=None):
    rings = [[[x, y], [x + 0.001, y], [x + 0.001, y + 0.001], [x, y + 0.001], [x, y]]]
    return {"key": key, "name": name or f"{key} Short Plat", "displayName": name or key.title(), "type": ptype,
            "lots": lots, "sf": lots, "mf": 0, "units": units if units is not None else lots, "updated": updated,
            "finalDate": final, "auditorDoc": "", "hasPreliminary": not final, "rings": rings,
            "point": (y + 0.0005, x + 0.0005), "address": "", "parcel": parcel}

check(houses.plat_kind(site("a", "SP", 2, 0, 0)) == "short", "SP is short")
check(houses.plat_kind(site("a", "PUD", 8, 0, 0)) == "short", "a small PUD is short")
check(houses.plat_kind(site("a", "PUD", 40, 0, 0)) == "long" and houses.plat_kind(site("a", "LP", 30, 0, 0)) == "long", "long plats")
check(houses.plat_kind(site("a", "BSP", 3, 0, 0)) is None, "binding site plans aren't housing plats")
check(houses.plat_kind(site("a", "SPA", 3, 0, 0)) is None and
      houses.plat_kind(site("a", "SP", 3, 0, 0, name="Westwood Hills Alteration")) is None, "plat alterations add no homes")

SHORT = site("elm", "SP", 3, -117.40, 47.66, parcel="111.1")
LONG = site("meadows", "LP", 40, -117.30, 47.70, name="The Meadows")
OLD = site("old", "SP", 2, -117.20, 47.60, final="2019-05-01")
FRESH = site("fresh", "SP", 2, -117.10, 47.60)
sites = [SHORT, LONG, OLD, FRESH]
records = {r["id"]: r for r in [
    rec("H1", "New SFR", parcel="111.2", lat=47.6604, lng=-117.3996),                 # in the short plat
    rec("H2", "New SFR", lat=47.7004, lng=-117.2996, parcel="222.1"),                 # long plat: a dot
    rec("H3", "New SFR", lat=47.7006, lng=-117.2994, parcel="222.2", status="Plan Review"),
    rec("H4", "New SFR", parcel="333.1", lat=47.55, lng=-117.5, opened="2026-02-01"),  # pairs with A4
    rec("A4", "New ADU - detached", parcel="333.1", lat=47.55, lng=-117.5, opened="2026-05-01"),
    rec("A5", "Alteration to create ADU - Attached", parcel="444.1", lat=47.56, lng=-117.5),
    rec("H6", "New SFR", parcel="555.1", lat=47.57, lng=-117.5, status="CO Final", opened="2024-02-01"),  # done long ago
    rec("H7", "New SFR", parcel="666.1", lat=47.58, lng=-117.5, status="CO Final", opened="2025-08-01"),  # done this year
    rec("H8", "To finish B2400001BLDR New SFR", parcel="777.1", lat=47.59, lng=-117.5),
    rec("B2400001BLDR", "New SFR", parcel="777.1", lat=47.59, lng=-117.5, opened="2024-01-01"),         # replaced by H8
    rec("H9", "New SFR", parcel="888.1", lat=47.61, lng=-117.5),                                       # a project's parcel
    rec("H10", "New SFR", parcel="999.1", lat=47.62, lng=-117.5, status="Withdrawn"),
]}
items = houses.collect(records, sites, claimed_ids={"X"}, claimed_parcels={"888.1"})
ids = {i["id"] for i in items}
check("B2400001BLDR" not in ids and "H8" in ids, "a 'to finish' permit replaces the one it finishes")
check("H9" not in ids and "H10" not in ids, "a project's parcel and dead permits are left out")
by = {i["id"]: i for i in items}
check(by["H1"]["platKind"] == "short" and by["H2"]["platKind"] == "long" and by["H4"]["platKind"] is None, "plats found")

# Short plats: every one is a project, home counts, stages, the window.
since = lambda history, pid, stage, fallback: fallback
uses = {"111.1": "Single Unit"}
short, taken, _ = houses.short_plat_projects(houses.short_sites(sites, items), items, [], since, {}, uses)
names = {p["name"]: p for p in short}
check(set(names) == {"Elm", "Fresh"}, f"live short plats only (no 2019 plat with no permits): {sorted(names)}")
elm = names["Elm"]
check(elm["status"] == "Under Construction" and elm["permitNumbers"] == ["H1"] and taken == {"H1"}, "its house permit moves it on")
check(elm["units"] == 2 and elm["unitsEstimated"] and "less the house" in elm["unitsSource"], "3 lots less the house kept = 2")
check(elm["shortPlat"] and elm["id"] == "plat-elm", "short plat project")
check(names["Fresh"]["status"] == "Applied" and names["Fresh"]["units"] == 2 and not names["Fresh"]["unitsEstimated"],
      "a preliminary plat with no permits is Applied, with the plat's homes")
covered, _, _ = houses.short_plat_projects([SHORT], items, [{"name": "Elm Duplexes", "lat": 47.6605, "lng": -117.3995}],
                                           since, {}, uses)
check(covered == [], "a short plat a project already covers isn't added twice")
homes, _, est = houses.short_plat_homes(SHORT, [by["H1"]] * 3, "Single Unit")
check(homes == 3 and not est, "never fewer than the homes permitted")

check(houses.plat_name(dict(site("j", "SP", 2, 0, 0, name="Jones"), address="1204 E WOLF AVE")) == "1204 E Wolf Ave"
      and houses.plat_name(dict(site("t", "SP", 2, 0, 0, name="Thor Townhomes"), address="651 S THOR ST")) == "Thor Townhomes",
      "a plat named only for its owner goes by its address")

# House + ADU: one parcel, within a year.
pairs, rest = houses.pair_up([i for i in items if i["id"] not in taken])
check([sorted(i["id"] for i in p) for p in pairs] == [["A4", "H4"]], f"house and ADU paired: {pairs}")
proj = houses.house_adu_projects(pairs, since, {})
check(len(proj) == 1 and proj[0]["units"] == 2 and proj[0]["status"] == "Under Construction"
      and proj[0]["name"].endswith("House + ADU"), "a House + ADU project of two homes")

# The layer: houses and ADUs left over, finished ones only if this year.
taken |= {"A4", "H4"}
layer = houses.layer_items(items, taken)
lids = {i["id"] for i in layer}
check(lids == {"H2", "H3", "A5", "H7", "H8"}, f"layer homes: {sorted(lids)}")
areas = [("hood", "Elmwood", {"type": "Polygon", "coordinates": [[[-118, 47], [-117, 47], [-117, 48], [-118, 48], [-118, 47]]]}),
         ("district", 2, {"type": "Polygon", "coordinates": [[[-118, 47], [-117, 47], [-117, 48], [-118, 48], [-118, 47]]]})]
tmp = os.path.join(tempfile.mkdtemp(), "houses.json")
rows = houses.write_layer(layer, areas, tmp)
row = {r["id"]: r for r in rows}
check(row["H2"]["subdivision"] == "The Meadows" and "subdivision" not in row["A5"], "long-plat houses name the subdivision")
check(row["H2"]["hood"] == "Elmwood" and row["H2"]["district"] == 2, "neighborhood and district from the outlines")
check(row["A5"]["kind"] == "adu" and row["H2"]["address"] == "123 W Main Ave", "kind and tidy address")
text = open(tmp).read()
check("Owner" not in text and "notes" not in text and "SFR" not in text, "no permit notes (owner and builder names) in the file")
check(houses.load_layer(tmp) == rows, "reads back")
fire = houses.collect({"F": rec("F", "OT-FIRE-26 New SFR")}, [])
check(fire[0]["fire"], "fire rebuilds are flagged")

# ---- totals ------------------------------------------------------------------
stages = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete", "Stalled"]
projects = [{"status": "Applied", "units": 10, "neighborhoodCouncil": "Elmwood", "councilDistrict": 2},
            {"status": "Under Construction", "units": None, "neighborhoodCouncil": "Elmwood", "councilDistrict": 2},
            {"status": "Under Construction", "units": 4}]
t = houses.totals(projects, rows, stages)
uc = t["city"]["Under Construction"]
check(uc["projects"] == 2 and uc["projectHomes"] == 4 and uc["houses"] == 2 and uc["adus"] == 1 and uc["homes"] == 7,
      f"citywide by stage: {uc}")
check(t["hoods"]["Elmwood"]["Applied"]["homes"] == 11 and t["districts"]["2"]["Applied"]["houses"] == 1, "per area")
check(t["unknownUnits"] == 1, "projects without a unit count")
check(sum(b["homes"] for b in t["city"].values()) ==
      sum(p["units"] or 0 for p in projects) + len(rows), "homes = project homes + houses + ADUs")

# ---- the site: one set of numbers everywhere ---------------------------------
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright

site_dir, data = make_site()
T = data["totals"]["city"]
pipe = sum(T[s]["homes"] for s in ("Applied", "Approved", "Under Construction"))
uc = T["Under Construction"]["homes"]
everything = sum(b["homes"] for b in T.values())
singles = sum(b["houses"] for b in T.values()), sum(b["adus"] for b in T.values())
check(singles[0] and singles[1], "the fixture has houses and ADUs")
fmt = lambda n: f"{n:,}"

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site_dir)
    pg.goto(f"{SITE}/")
    pg.wait_for_selector(".card")
    lede = pg.locator("#lede").inner_text()
    check(f"At least {fmt(pipe)} homes" in lede and f"{fmt(uc)} of them under construction" in lede, f"headline: {lede}")
    pg.evaluate("document.querySelector('#measure button[data-measure=\"homes\"]') && document.querySelector('#measure button[data-measure=\"homes\"]').click()")
    stamp = pg.locator("#count-stamp, .count-stamp").first.inner_text() if pg.locator("#count-stamp, .count-stamp").count() else ""
    key = pg.locator("#spine-key").inner_text()
    check(fmt(T["Under Construction"]["homes"]) in key, f"stage key counts every home: {key}")
    note = pg.locator("#spine-source").inner_text()
    check(f"{singles[0]} houses and {singles[1]} ADUs" in note, f"the note says houses and ADUs are in: {note}")

    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#dek b")
    dek = pg.locator("#dek").inner_text()
    check(f"At least {fmt(pipe)} homes" in dek and f"{fmt(uc)} of them" in dek, f"Stats headline matches: {dek}")
    check(f"{singles[0]} houses and {singles[1]} ADUs" in dek and "projects of two or more homes" in dek,
          "Stats says the charts are about projects")
    check(not errors, f"no page errors: {errors}")
    b.close()

hood = next(iter(data["totals"]["hoods"]))
slug = re.sub(r"[^a-z0-9]+", "-", hood.lower()).strip("-")
page = open(os.path.join(site_dir, "n", slug, "index.html"), encoding="utf-8").read()
h = data["totals"]["hoods"][hood]
want = sum(v["homes"] for v in h.values())
check(f"at least {fmt(want)} homes" in page, f"{hood} page counts the same homes ({want})")
if sum(v["houses"] for v in h.values()):
    check("houses" in page or "house)" in page, "and says houses are in it")

print(f"test_houses: {ok} checks passed")
