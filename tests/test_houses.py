"""houses.py (issue #123): which permits are new houses and ADUs, their stages,
short plats as projects, House + ADU pairs, the layer file, and one set of
totals. Then the site: the headline, the stage key, the Stats headline and
the neighborhood pages all show the same homes. No network."""
import json, os, re, sys, tempfile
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
              "ADU Ramp", "New Ramp for Adult Family Home", "5plex to SFR COU",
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
dup = dict(SHORT, name="York Duplexes Short Plat", lots=2, units=2)
check(houses.short_plat_homes(dup, [], "Single Unit")[0] == 2, "a duplex or townhome plat keeps the city's count")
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
def fake_zone(items):
    for i in items: i.update(zone="R1", zoneBase="R1", zoneGroup="Residential")
    return []
def fake_transit(items):
    for i in items: i["transitMiles"] = 0.3
    return ["transit note"]
check(houses.add_site_facts(layer, fake_zone, fake_transit) == ["transit note"], "zoning and transit looked up")
rows = houses.write_layer(layer, areas, tmp)
check(all(r["zoneBase"] == "R1" and r["transitMiles"] == 0.3 for r in rows), "and written to the layer file")
check(houses.add_site_facts(layer, lambda i: 1 / 0, fake_transit)[0].startswith("Houses and ADUs: ZeroDivisionError"),
      "a failed lookup is a warning, not a crash")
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
# House + ADU is two new homes; an ADU added where a house stands is one,
# labeled ADU, whatever the words, the type column or the permit queue said.
import housing_types as HT
def typed(**kw):
    return HT.classify_all([dict({"name": "x", "description": "", "fields": [], "permits": []}, **kw)])[0]
check(typed(description="New detached ADU", units=1)["buildingType"] == "ADU", "a lone ADU: ADU")
check(typed(description="New SFR and attached ADU", units=2)["buildingType"] == "House + ADU", "a new house and ADU: House + ADU")
check(typed(units=1, fields=[{"label": "Type", "value": "House + ADU"}])["buildingType"] == "ADU", "a one-home House + ADU is an ADU")
check(typed(units=1, fields=[{"label": "Type", "value": "ADU"}])["buildingTypeInferred"] is False, "ADU typed by hand")
check(not typed(description="New detached ADU", units=1)["middleHousing"], "ADUs aren't middle housing")
rb = lambda notes: houses.kind_of({"type": "Residential Building Permit", "notes": notes})
check(rb("New ADU - detached-NORTHWEST CONST/REMODELING LLC") == "adu", "a builder named 'Remodeling' still builds a new ADU")
check(rb("Internal ADU Remodel") is None, "remodeling an ADU isn't a new home")
# An ADU made inside an existing building, or permitted after the fact, is a new home (Dec. 4, 2026).
for notes in ("New ADU with Garage-Owner Builder ***Retroactive***", "Internal basement ADU conversion (retroactive)",
              "COU for Retroactive Internal ADU", "Alteration to Dwelling Unit to Create Attached ADU",
              "Alteration to Dwelling Unit - Internal Residential Basement ADU", "Convert unfinished basement to ADU"):
    check(rb(notes) == "adu", f"a new home: {notes}")
for notes in ("Remodel/COU - unpermited ADU back to Garage space", "ADU Ramp", "New CO ADU to SFR",
              "Alteration to Dwelling Unit - Repair Tree Damage to Detached ADU", "Alteration to SFR"):
    check(rb(notes) is None, f"not a new home: {notes}")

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
    # ---- Phase 2: the Houses and ADUs layers -------------------------------
    homes_fx = json.load(open(os.path.join(site_dir, "houses.json")))["homes"]
    n_house = sum(h["kind"] == "house" for h in homes_fx); n_adu = len(homes_fx) - n_house
    ready = "typeof map !== 'undefined' && map && map.loaded() && state.list && !document.getElementById('layers').hidden"
    vis = "(id) => map.getLayer(id) ? map.getLayoutProperty(id, 'visibility') : 'missing'"
    count = "(f) => map.getSource('lyr-' + f) ? map.getSource('lyr-' + f)._data.features.length : -1"
    pg.goto(f"{SITE}/"); pg.wait_for_function(ready)
    check(pg.evaluate("!homesFile && !state.homes"), "houses.json isn't fetched until a layer is on")
    pg.locator("#layers > summary").click()
    pg.wait_for_selector('#layers-panel input[data-line="houses"]', state="attached")
    pg.locator('#layers-panel details[data-sect="New homes"] summary').click()
    first = pg.locator("#layers-panel details.layersect").first
    check(first.get_attribute("data-sect") == "New homes", "New homes is the first section")
    check(pg.locator('#layers-panel [data-layer-n="houses"]').inner_text() == str(n_house)
          and pg.locator('#layers-panel [data-layer-n="adus"]').inner_text() == str(n_adu), "counts beside the boxes")
    pg.locator('#layers-panel input[data-line="houses"]').check()
    pg.wait_for_function(f"({vis})('lyr-houses-dot') === 'visible' && ({count})('houses') === {n_house}")
    check("lines=houses" in pg.url, pg.url)
    key = pg.locator("#mapkey").inner_text()
    check("Single-family home, built one at a time" in key and "City of Spokane permit map" in key, f"key and credit: {key}")
    pg.locator('#layers-panel input[data-line="adus"]').check()
    pg.wait_for_function(f"({vis})('lyr-adus-dot') === 'visible' && ({count})('adus') === {n_adu}")
    order = pg.evaluate("map.getStyle().layers.map((l) => l.id)")
    check(order.index("lyr-houses-dot") < order.index("project-hit"), "dots sit behind the projects")
    pg.keyboard.press("Escape")

    # Filters: stage and place follow; project-only filters hide them.
    applied = sum(h["kind"] == "house" and h["stage"] == "Applied" for h in homes_fx)
    pg.goto(f"{SITE}/?stage=applied&lines=houses,adus"); pg.wait_for_function(ready)
    applied_adu = sum(h["kind"] == "adu" and h["stage"] == "Applied" for h in homes_fx)
    pg.wait_for_function(f"({count})('houses') === {applied} && ({count})('adus') === {applied_adu}")
    hood = homes_fx[0]["hood"]; hslug = re.sub(r"[^a-z0-9]+", "-", hood.lower()).strip("-")
    in_hood = sum(h["kind"] == "house" and h["hood"] == hood for h in homes_fx)
    pg.goto(f"{SITE}/?hood={hslug}&lines=houses"); pg.wait_for_function(ready)
    pg.wait_for_function(f"({count})('houses') === {in_hood}")
    pg.goto(f"{SITE}/?type=apartments&lines=houses"); pg.wait_for_function(ready)
    pg.wait_for_function(f"({count})('houses') === 0")
    note = pg.locator("#mapkey").inner_text()
    check("hidden by Building type" in note, f"the key names the filter that hid them: {note}")
    pg.locator("#layers > summary").click(); pg.wait_for_selector("[data-homes-why]:not([hidden])")
    why = pg.locator("[data-homes-why]").inner_text()
    check("Hidden by Building type" in why and "Clear filters" in why, f"and so does the Layers panel: {why}")
    pg.locator("[data-homes-clear]").click()
    pg.wait_for_function(f"({count})('houses') === {n_house}")
    check(pg.locator("[data-homes-why]").is_hidden(), "Clear filters there brings them back")
    pg.keyboard.press("Escape")

    # Zoning and Frequent transit filter the dots like projects (Dec. 2 fix).
    rsf = sum(h["kind"] == "house" and h["zoneBase"] == "RSF" for h in homes_fx)
    pg.goto(f"{SITE}/?zone=rsf&lines=houses"); pg.wait_for_function(ready)
    pg.wait_for_function(f"({count})('houses') === {rsf}")
    check("hidden by" not in pg.locator("#mapkey").inner_text(), "zoning doesn't hide them")
    near = sum(h["kind"] == "house" and h["transitMiles"] <= 0.25 for h in homes_fx)
    pg.goto(f"{SITE}/?transit=quarter&lines=houses"); pg.wait_for_function(ready)
    pg.wait_for_function(f"({count})('houses') === {near}")
    pg.goto(f"{SITE}/?type=apartments&size=100&lines=houses"); pg.wait_for_function(ready)
    pg.wait_for_function(f"({count})('houses') === 0")
    check("hidden by Building type and Project size" in pg.locator("#mapkey").inner_text(), "two filters named")
    pg.goto(f"{SITE}/?stage=pre-application&lines=houses"); pg.wait_for_function(ready)
    pg.wait_for_function(f"({count})('houses') === 0")
    check("No single-family homes or ADUs match the stages, places, distance, zoning or transit picked." in pg.locator("#mapkey").inner_text(),
          "and says when the stage or place filters leave none")

    # Search never finds a house, and hides the dots while it's on.
    pg.goto(f"{SITE}/?lines=houses"); pg.wait_for_function(ready)
    pg.wait_for_function(f"({count})('houses') === {n_house}")
    pg.locator("#search").fill(homes_fx[2]["address"])
    pg.wait_for_timeout(400)
    sugg = pg.evaluate("[...document.querySelectorAll('[role=option]')].map((o) => o.textContent.trim())")
    check(not [o for o in sugg if homes_fx[2]["address"] in o and not o.startswith("Projects near")],
          f"no house in the suggestions (only 'Projects near' the address): {sugg}")
    pg.wait_for_function(f"({count})('houses') === 0")
    pg.locator("#search").fill("")

    # A click on a dot opens its card, with the permit link.
    pg.goto(f"{SITE}/?lines=houses"); pg.wait_for_function(ready)
    # A house with no project's tap area over it (projects win a shared spot).
    h0 = pt = None
    for h in [x for x in homes_fx if x["kind"] == "house"]:
        pg.evaluate(f"map.jumpTo({{center: [{h['lng']}, {h['lat']}], zoom: 17}})")
        pg.wait_for_function("map.loaded() && !map.isMoving()")
        pg.wait_for_timeout(250)
        found = pg.evaluate(f"""(() => {{ const p = map.project([{h['lng']}, {h['lat']}]);
          if (map.queryRenderedFeatures(p, {{layers: ['project-hit']}}).length || !map.queryRenderedFeatures(p, {{layers: ['lyr-houses-dot']}}).length) return null;
          const r = map.getCanvas().getBoundingClientRect(); return [r.left + p.x, r.top + p.y]; }})()""")
        if found:
            h0, pt = h, found
            break
    check(h0 is not None, "some house dot stands clear of the projects")
    pg.mouse.click(pt[0], pt[1])
    pg.wait_for_selector(".tip--home")
    card = pg.locator(".tip--home").inner_text()
    check("Single-family home" in card and h0["address"] in card and (("subdivision" in card) == bool(h0.get("subdivision"))), f"house card: {card}")
    check(pg.locator(f'.tip--home a[href="{h0["url"]}"]').count() == 1, "with the permit link")
    words = pg.evaluate("""homeCard({id: 'B1', kind: 'house', stage: 'Under Construction', address: '1 E A Ave',
      url: 'https://aca.test/B1', subdivision: 'The Meadows', rebuild: true}).replace(/<[^>]+>/g, ' ')""")
    check("under construction" in words and "In the Meadows subdivision" in words
          and "Rebuilding a home lost to fire" in words, f"card wording: {words}")
    check("ADU" in pg.evaluate("homeCard({id: 'B2', kind: 'adu', stage: 'Complete', address: '', url: ''})"), "ADU card")
    check(not errors, f"no page errors: {errors}")
    b.close()

# ---- Phase 3: Stats and the Glossary -----------------------------------------
import shutil
os.makedirs(os.path.join(site_dir, "data"), exist_ok=True)
for f in ("housing-target.json", "housing-totals.json"):
    shutil.copy(os.path.join(REPO, "data", f), os.path.join(site_dir, "data", f))
tot = json.load(open(os.path.join(REPO, "data", "housing-totals.json")))
last = tot["reports"][sorted(tot["reports"])[-1]]["permitted"]
with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
    pg = ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site_dir)
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-mix .mix__row")
    yrs = [y for y in last if int(y) >= 2022]
    check(pg.locator("#chart-mix .mix__row").count() == len(yrs), "a bar a year since 2022")
    now = last[max(yrs)]
    share_mf = round(100 * now["Multi-Family Residences"] / sum(now[k] for k in ("Multi-Family Residences", "Duplex Units", "Single-Family Residences", "Changes of Use")))
    title = pg.locator("#chart-mix .chart__title").inner_text()
    check(f"Apartments were {share_mf}%" in title, f"mix headline from the city's counts: {title}")
    check(pg.locator("#chart-mix .chart__tools").count() == 1, "downloadable like every chart")
    svg = pg.evaluate("String(chartSvg('mix')).length")
    check(svg > 500, "the chart draws as an image too")

    # Place chart: districts count every home, houses and ADUs as gray ends.
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-hood .bars__row")
    pg.locator('#chart-hood button[data-ctl="place"][data-value="district"]').click()
    pg.wait_for_selector('#chart-hood .bars__row[data-key^="District"]')
    D = data["totals"]["districts"]
    for row in pg.locator("#chart-hood .bars__row").all():
        key = row.get_attribute("data-key").replace("District ", "")
        want = sum(v["homes"] for v in D.get(key, {}).values())
        got = int(row.locator(".bars__value > b").inner_text().replace(",", ""))
        check(got == want, f"District {key}: {got} homes on Stats, {want} in the totals and on its page")
    check(pg.locator("#chart-hood .bars__single").count() >= 1 and "Gray ends" in pg.locator("#chart-hood").inner_text(),
          "houses and ADUs drawn as gray ends, and said so")
    check("houses_and_adus" in pg.evaluate("Share.toCsv(CHARTS.hood.csv.rows, CHARTS.hood.csv.columns)"), "and in the chart's data")
    pg.goto(f"{SITE}/stats.html?count=projects")
    pg.wait_for_selector("#chart-hood .bars__row")
    check(pg.locator("#chart-hood .bars__single").count() == 0, "not when counting projects")

    # Houses and ADUs download.
    pg.goto(f"{SITE}/stats.html"); pg.wait_for_selector("#download-homes")
    with pg.expect_download() as dl:
        pg.locator("#download-homes").click()
    text = open(dl.value.path(), encoding="utf-8-sig").read()
    check(text.startswith("permit,kind,stage,address") and len(text.strip().splitlines()) == len(json.load(open(os.path.join(site_dir, "houses.json")))["homes"]) + 1,
          "houses and ADUs CSV, a row each")
    check(not errors, f"no page errors: {errors}")
    b.close()

gl = json.load(open(os.path.join(REPO, "glossary.json")))
terms = {t["term"]: t["definition"] for g in gl["groups"] for t in g["terms"]}
check({"Project", "Houses and ADUs built one at a time", "House + ADU", "Long plat (subdivision)"} <= set(terms), "new Glossary terms")
check("middle housing" in terms["Short plat"] and "ADU" in terms["Homes"], "Short plat and Homes say how they count")

hood = next(iter(data["totals"]["hoods"]))
slug = re.sub(r"[^a-z0-9]+", "-", hood.lower()).strip("-")
page = open(os.path.join(site_dir, "n", slug, "index.html"), encoding="utf-8").read()
h = data["totals"]["hoods"][hood]
want = sum(v["homes"] for v in h.values())
check(f"at least {fmt(want)} homes" in page, f"{hood} page counts the same homes ({want})")
if sum(v["houses"] for v in h.values()):
    check("houses" in page or "house)" in page, "and says houses are in it")

print(f"test_houses: {ok} checks passed")
