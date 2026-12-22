"""The Development Atlas test site, shared by test_atlas_page.py and test_atlas_phone.py: 177 real South Perry
parcels run through capacity.py, the pro forma's data files (made up around the test lots), and wire(), which opens
the card in Advanced unless simple=True."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO, HERE  # noqa: F401  SITE: for the tests that import this
_wire = wire


def wire(page, site_dir, *args, simple=False, **kw):   # most tests drive every part of the card, so they open Advanced (issue 363)
    _wire(page, site_dir, *args, **kw)
    if not simple:
        page.add_init_script("try { localStorage.setItem('pfMode', 'adv') } catch (e) {}")


sys.path.insert(0, REPO)
import capacity as cap  # noqa: E402
import zoning_rules as zr  # noqa: E402

# capacity.py on the South Perry fixture, written as the monthly run writes it.
F = json.load(open(os.path.join(HERE, "fixtures", "capacity-south-perry.json")))
ox, oy = cap.to_m(*F["origin"])
def dec(a):
    pts = [(a[0], a[1])]
    for i in range(2, len(a), 2):
        pts.append((pts[-1][0] + a[i], pts[-1][1] + a[i + 1]))
    return [(ox + x, oy + y) for x, y in pts]
parcels = [{"id": p[0], "addr": p[1], "ring": dec(p[3])} for p in F["parcels"]]
zones = [{"label": p[2], "center": "NC" if p[2].startswith("CC") else "", "rings": [cap.ccw(dec(p[3]))]} for p in F["parcels"]]
H = cap.load_heights(os.path.join(HERE, "fixtures", "building-heights-south-perry.json"))   # the 2022 lidar (step 5)
blds = [{"ring": dec(b), "h": H.get(cap.building_key(dec(b)))} for b in F["buildings"]]
recs = {r["id"]: r for r in cap.compute(parcels, zones, blds, [], zr.load())}

site, _ = make_site(with_facts=False)
shutil.copy(os.path.join(REPO, "proforma", "assumptions.json"), os.path.join(site, "proforma", "assumptions.json"))   # the worksheet's Model settings (issue 363)
shutil.copy(os.path.join(REPO, "proforma", "cost-evidence.json"), os.path.join(site, "proforma", "cost-evidence.json"))   # public cost figures (issue 324, step 5)
for f in ("atlas.html", "atlas.js", "atlas-roofs.js", "atlas-combine.js", "atlas.css", "proforma.js", "proforma.css"):
    shutil.copy(os.path.join(REPO, f), site)
shutil.copy(os.path.join(REPO, "data", "zoning-rules.json"), os.path.join(site, "data"))   # joining lots loads the rules (issue 331)
shutil.copy(os.path.join(REPO, "proforma", "explore.js"), os.path.join(site, "proforma", "explore.js"))   # Explore more designs' worker (issue 329, step 4)
shutil.copy(os.path.join(HERE, "fixtures", "benefits-rent.json"), os.path.join(site, "data", "benefits.json"))   # Zillow rents, for rent growth
# market.py's weekly rates and monthly Zillow file, and layers.py's impact fee areas and ZIP codes (made up, around the test lots).
json.dump({"sofr": 0.0418, "sofrOn": "2026-12-10", "t10": 0.0412, "t10On": "2026-12-09"}, open(os.path.join(site, "data", "rates.json"), "w"))
json.dump({"zip": {"99203": {"rent": 1600, "condo": 300000, "value": 400000}}, "city": {"rent": 1400, "condo": 250000, "value": 400000},
           "month": {"rent": "2026-10", "condo": "2026-10", "value": "2026-10"}, "newHome": {"price": 463972, "month": "2026-09"}},
          open(os.path.join(site, "data", "market.json"), "w"))
shutil.copy(os.path.join(HERE, "fixtures", "uw-rents.json"), os.path.join(site, "data", "uw-rents.json"))   # uw_rents.py: rents by bedroom (issue 336)
for f in ("sales.json", "buyers.json"):   # sales.py: county sales nearby, the mortgage rate, and incomes (issue 336, step 3)
    shutil.copy(os.path.join(HERE, "fixtures", f), os.path.join(site, "data", f))
import evidence  # noqa: E402  evidence.py: every market figure with its status, built from the same fixtures (issue 336)
json.dump(evidence.build(None, {k: os.path.join(HERE, "fixtures", f) for k, f in (("uw", "uw-rents.json"), ("sales", "sales.json"), ("buyers", "buyers.json"), ("forecast", "forecast.json"), ("sizes", "home-sizes.json"))} | {"performance": os.path.join(HERE, "fixtures", "no-performance.json")}),   # untuned: not the live backtest
          open(os.path.join(site, "data", "evidence.json"), "w"))
# performance.py's submarkets: homes coming and households by ZIP (issue 329, 5b; made up).
json.dump({"submarkets": {"99203": {"pipelineHomes": 60, "renters": 2160, "households": 8842}}}, open(os.path.join(site, "data", "performance.json"), "w"))
_box = lambda x0, y0, x1, y1, props: {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}}
json.dump({"type": "FeatureCollection", "features": [_box(-117.45, 47.60, -117.30, 47.655, {"area": "South"})]}, open(os.path.join(site, "layers", "impact-fees.geojson"), "w"))
json.dump({"type": "FeatureCollection", "features": [_box(-117.45, 47.60, -117.30, 47.655, {"zip": "99203"})]}, open(os.path.join(site, "layers", "zips.geojson"), "w"))
json.dump({"type": "FeatureCollection", "features": [_box(-117.45, 47.60, -117.30, 47.655, {"geoid": "53063003100", "name": "Census tract 31",   # layers.py: cars (issue 336)
           "carsRent": [80, 715, 378, 27, 19, 0], "carsRentMoe": [72, 335, 177, 40, 30, 19], "carsOwn": [0, 208, 455, 248, 57, 48], "carsOwnMoe": [19, 90, 120, 100, 40, 35],
           "bedsRent": [130, 470, 410, 90, 20, 0], "bedsRentMoe": [60, 140, 130, 50, 20, 15]})]},   # renter homes by bedrooms (issue 329, 5b; made up)
          open(os.path.join(site, "layers", "tracts.geojson"), "w"))
# The earlier tests price Perry and 10th Ave as land, as they were written; one lot has a house on it (made up).
for k in ("b2318", "b2418"):
    for f in ("bldgSqFt", "bldgHomes", "bldgUse"):
        recs[k].pop(f, None)
HOUSE = "b2312"
# functions/scout.js isn't served here; a file stands in for its answer (the county's assessed values).
json.dump({"pid": "x", "found": True, "year": 2027, "total": 262000, "land": 70000, "building": 192000}, open(os.path.join(site, "scout"), "w"))
recs[HOUSE].update(bldgSqFt=1420, bldgHomes=1, bldgUse="Single Unit", salePrice=301000, saleYear=2021)
# lot_site.py's measurements (issue 336, step 5b), made up for the test lot: a sewer main far enough off to need extending.
recs["b2418"].update(groundFallFt=4.2, sidewalkGapFt=0, waterMainFt=30, sewerMainFt=200)
index = cap.write_tiles(list(recs.values()), os.path.join(site, "data", "capacity"), None, blds)
os.makedirs(os.path.join(site, "data", "roofs"), exist_ok=True)   # no roofs (roofs.py); test_atlas_roofs.py makes its own
json.dump({"built": "2026-12-18", "tiles": [], "buildings": 0, "withRoof": 0}, open(os.path.join(site, "data", "roofs", "index.json"), "w"))
t = index["totals"]

r = recs["b2418"]                       # 1503 E 10th Ave, R1
c = r["ring"][0]
LOT = f"/atlas.html?lot=b2418&ll={c[0]},{c[1]}"
READY = "window.atlasMap && atlasMap.loaded() && atlasMap.getSource('lots') && atlasMap.querySourceFeatures('lots').length > 100"
