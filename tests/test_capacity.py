"""capacity.py (issue 298, step 2): the most building zoning allows on a lot.

Hand-built lots check the geometry (setbacks, the R1 angled plane, the
step-down near R1, coverage, homes); 177 real South Perry parcels check
that a real block resolves sensibly and every number adds up."""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
import capacity as cap
import zoning_rules as zr

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

FT, SQFT = cap.FT, cap.SQFT
D = zr.load()

def rect(x, y, w, h):
    """A w x h foot rectangle with its lower-left corner at (x, y) feet, in metres."""
    return [(x * FT, y * FT), ((x + w) * FT, y * FT), ((x + w) * FT, (y + h) * FT), (x * FT, (y + h) * FT)]

def zone_box(label, ring, center=""):
    return {"label": label, "center": center, "rings": [ring]}

def run(lots, zones, buildings=(), bonus=()):
    parcels = [{"id": i, "addr": i, "ring": r} for i, r in lots]
    return {r["id"]: r for r in cap.compute(parcels, zones, buildings, bonus, D)}

# ---- geometry helpers ----------------------------------------------------------
sq = rect(0, 0, 10, 10)
check(abs(cap.area(sq) - 100 * FT * FT) < 1e-9, "area of a square")
far = [(x - 8.79e6, y + 5.29e6) for x, y in sq]
check(abs(cap.area(far) - 100 * FT * FT) < 1e-6 and abs(cap.centroid(far)[0] - (5 * FT - 8.79e6)) < 1e-6, "area and centre stay exact at city-scale coordinates")
check(cap.ccw(sq[::-1]) == sq[::-1][::-1] or cap.area(cap.ccw(sq[::-1])) > 0, "ccw turns a clockwise ring")
half = cap.clip(sq, (0, 0), (1, 0), 5 * FT)
check(abs(cap.area(half) - 50 * FT * FT) < 1e-6, "a half-plane clip keeps half")
check(cap.clip(sq, (0, 0), (1, 0), 20 * FT) == [], "a clip past the shape leaves nothing")
check(cap.inside((5 * FT, 5 * FT), sq) and not cap.inside((15 * FT, 5 * FT), sq), "point in polygon")

# An L-shaped lot (200 x 200 ft less a 100 x 100 corner) with 5-ft setbacks all round.
# Exact: 190 x 190 less the 100 x 100 notch, plus the corner by the inside angle that is
# more than 5 ft from it (25 - a quarter circle). A half-plane clip by the inside edges would
# instead cut away both arms (Thor Project, 3303 E 9th Ave: 1,717 sq ft on a 56,895 sq ft lot).
ell = [(x * FT, y * FT) for x, y in [(0, 0), (200, 0), (200, 100), (100, 100), (100, 200), (0, 200)]]
parts = cap.convex_parts(ell)
check(len(parts) == 2 and abs(sum(cap.area(p) for p in parts) - cap.area(ell)) < 1e-6, "an L cuts into two convex pieces")
check(all(cap.convex(p) for p in cap.convex_parts([(x * FT, y * FT) for x, y in
      [(0, 0), (300, 0), (300, 300), (200, 300), (200, 100), (100, 100), (100, 300), (0, 300)]])), "a U cuts into convex pieces")
flat = {"setbacks": {"front": 5, "side": 5, "streetSide": 5, "rear": 5}, "heightFt": D["storyFt"], "coverage": 1}
env = cap.envelope({"ring": ell, "zone": "R2"}, cap.Grid(), flat, D)
want = 190 * 190 - 100 * 100 + 25 * (1 - math.pi / 4)
check(abs(env["footprintSqFt"] - want) <= 2, f"L-shaped lot keeps both arms: {env['footprintSqFt']} vs {want:.0f}")
check(len(env["blocks"]) == 1 and abs(cap.area(env["blocks"][0]["ring"]) * SQFT - env["footprintSqFt"]) <= 1,
      "its pieces are drawn as one outline")

# ---- one row of R1 lots on a street (the street runs along y = 0) ---------------
# Three 50 x 135 ft lots side by side; lots behind them across a shared rear line.
row = [(f"L{i}", rect(50 * i, 0, 50, 135)) for i in range(3)]
back = [(f"B{i}", rect(50 * i, 135, 50, 135)) for i in range(3)]
zones = [zone_box("R1", rect(-500, -500, 2000, 2000))]
R = run(row + back, zones)
mid = R["L1"]
lot = 50 * 135
check(mid["lotSqFt"] == lot, f"lot is {lot} sq ft")
# Setbacks: front 10, sides 5, rear 15 -> 40 x 110 = 4,400 sq ft ground floor, but
# 65% coverage caps it at 4,387.5.
check(mid["footprintSqFt"] == round(0.65 * lot), f"coverage caps the footprint at 65%: {mid['footprintSqFt']}")
check(mid["floors"] == 4 and mid["heightFt"] == 40, "four 10-ft floors under 40 ft")
# Angled plane: floors topping at 30 and 40 ft step in 2.5 and 7.5 ft from each side.
widths = [40, 40, 40 - 2 * 2.5, 40 - 2 * 7.5]
expect = sum(w * 110 for w in widths) * (0.65 * lot / 4400)
check(abs(mid["floorAreaSqFt"] - expect) <= 2, f"floor area with the angled plane: {mid['floorAreaSqFt']} vs {expect:.0f}")
check(len(mid["blocks"]) == 3 and mid["blocks"][0]["top"] == round(20 * FT, 2), "blocks: two full floors, then two stepped")
h = D["homes"]
net = mid["floorAreaSqFt"] * h["efficiency"]
check(mid["homes"] == [int(net // h["largeUnitSqFt"]), int(net // h["smallUnitSqFt"])], "homes range from floor area")
check(not mid.get("skip") and "coverage limit: 65% of the lot" in mid["flags"], "the coverage limit is noted")

# The coverage bonus near transit raises the cap to 80%: the full 4,400 sq ft fits.
Rb = run(row + back, zones, bonus=[[rect(-500, -500, 2000, 2000)]])
check(Rb["L1"]["bonus"] and Rb["L1"]["footprintSqFt"] == 4400, "with the bonus, setbacks bind instead of coverage")

# A narrow (40-ft) lot uses 3-ft sides.
R = run([("N", rect(0, 0, 40, 100)), ("N2", rect(40, 0, 40, 100)), ("N0", rect(-40, 0, 40, 100)), ("NB", rect(-40, 100, 120, 100))], zones)
check(R["N"]["footprintSqFt"] <= round(0.65 * 4000) and R["N"]["blocks"][0]["ring"], "narrow lot builds")
w = 40 - 6
check(abs(cap.area([cap.to_m(*p) for p in R["N"]["blocks"][0]["ring"]]) * SQFT - w * (100 - 25)) < 2, "narrow lot: 3-ft sides")

# ---- a centre lot next to R1: 10-ft setback and the step-down -------------------
zones2 = [zone_box("CC1-DC", rect(-500, -500, 600, 2000), "DC"), zone_box("R1", rect(100, -500, 1000, 2000))]
lots2 = [("C", rect(0, 0, 100, 100)), ("Cw", rect(-100, 0, 100, 100)), ("Cb", rect(0, 100, 100, 100)), ("R", rect(100, 0, 50, 100))]
R = run(lots2, zones2)
c = R["C"]
check(c["label"] == "CC1-DC" and c["heightFt"] <= 75, "CC1 district centre: 75 ft at most")
ground = cap.area([cap.to_m(*p) for p in c["blocks"][0]["ring"]]) * SQFT
check(abs(ground - 90 * 100) < 2, f"10 ft from the R1 lot, 0 elsewhere: {ground:.0f}")
# Step-down: 40 ft at the R1 line, then 2 up per foot out; the 74-ft floor top (14 + 6 x 10) needs 17 ft.
top = c["blocks"][-1]
top_w = (cap.bbox([cap.to_m(*p) for p in top["ring"]])[2] / FT)
check(abs(top_w - (100 - (74 - 40) / 2)) < 0.5, f"top floor steps back from the R1 lot: {top_w:.1f} ft wide")
check(c["homes"][0] > 0 and c["floors"] == 7, "mixed use: ground floor plus six")

# ---- downtown with no limit; a zone left out ----------------------------------------
R = run([("D", rect(0, 0, 100, 100))], [zone_box("DTC", rect(-500, -500, 2000, 2000))])
check(R["D"]["floors"] == 12 and any("no height limit" in f for f in R["D"]["flags"]), "no height limit: drawn at 12 floors, flagged")
R = run([("I", rect(0, 0, 100, 100))], [zone_box("LI", rect(-500, -500, 2000, 2000))])
check(R["I"]["homes"] is None and any("limited" in f for f in R["I"]["flags"]), "industrial: no homes count")
R = run([("X", rect(0, 0, 100, 100))], [])
check(R["X"]["skip"] == "outside the city's zoning", "outside the zoning map: skipped, with a reason")
R = run([("S", rect(0, 0, 400, 400))], zones)
check("2 acres" in R["S"]["skip"], "a 3.7-acre R1 lot is left out")

# ---- 177 real parcels in South Perry ------------------------------------------
F = json.load(open(os.path.join(HERE, "fixtures", "capacity-south-perry.json")))
ox, oy = cap.to_m(*F["origin"])
def dec(a):
    pts = [(a[0], a[1])]
    for i in range(2, len(a), 2):
        pts.append((pts[-1][0] + a[i], pts[-1][1] + a[i + 1]))
    return [(ox + x, oy + y) for x, y in pts]
parcels = [{"id": p[0], "addr": p[1], "ring": dec(p[3])} for p in F["parcels"]]
zones = [{"label": p[2], "center": "NC" if p[2].startswith("CC") else "", "rings": [cap.ccw(dec(p[3]))]} for p in F["parcels"]]
recs = {r["id"]: r for r in cap.compute(parcels, zones, [dec(b) for b in F["buildings"]], [], D)}
check(len(recs) == 177, "every parcel comes back")
done = [r for r in recs.values() if "floorAreaSqFt" in r]
check(len(done) >= 170, f"almost all modeled: {len(done)}")
r = recs["b2418"]                                  # 1503 E 10th Ave, R1, about 6,900 sq ft
check(r["label"] == "R1" and 6500 < r["lotSqFt"] < 7300, "1503 E 10th: R1, ~6,900 sq ft")
check(12000 < r["floorAreaSqFt"] < 16000 and r["floors"] == 4, f"1503 E 10th: {r['floorAreaSqFt']} sq ft")
check(0 < r["coverToday"] < 0.3, "1503 E 10th: buildings cover a little of it today")
r = recs["b2411"]                                  # 907 S Perry, CC1 neighbourhood centre
check(r["label"] == "CC1-NC" and r["floors"] == 5, "907 S Perry: 55 ft is five floors")
check(r["limitFt"] == 55 and r["zoneName"] == "Center and Corridor 1" and r["cite"] == "17C.122.200", "907 S Perry: the card's zone facts")
check(r["stepDown"] and not r["stepIn"], "907 S Perry: steps down toward the R1 lots behind it")
r = recs["b2418"]
check(r["setbacksFt"] == {"front": 10, "side": 5, "rear": 15} and r["stepIn"] and not r["stepDown"], "1503 E 10th: R1 setbacks and the angled plane")
for x in done:
    check(x["floorAreaSqFt"] >= 0 and x["footprintSqFt"] <= x["lotSqFt"] + 1, f"{x['id']}: footprint within the lot")
    check(all(b["top"] > b["base"] for b in x["blocks"]), f"{x['id']}: blocks stack upward")
    check(not x["homes"] or x["homes"][0] <= x["homes"][1], f"{x['id']}: homes low <= high")
    check(math.isclose(x["coverMax"], 0.65) if x["label"] == "R1" else True, f"{x['id']}: R1 coverage")

# ---- tiles for the page (step 3) ------------------------------------------------
import shutil
import tempfile
x, y = cap.tile_of(-117.39, 47.647)
w, n = cap.tile_corner(x, y)
e, s_ = cap.tile_corner(x + 1, y + 1)
check(w <= -117.39 < e and s_ < 47.647 <= n, "a point falls inside its own tile")
ring = [(-117.389123, 47.646789), (-117.3889, 47.64679), (-117.3889, 47.6465), (-117.389123, 47.646789)]
packed = cap.pack_ring(ring, (w, n))
check(len(packed) == 6, "closing point dropped")
back = cap.unpack_ring(packed, (w, n))
check(all(abs(a[0] - b[0]) < 6e-7 and abs(a[1] - b[1]) < 6e-7 for a, b in zip(back, ring)), "rings survive packing (within 10 cm)")
check(all(isinstance(v, int) for v in packed), "packed rings are whole numbers")

tmp = tempfile.mkdtemp()
try:
    open(os.path.join(tmp, "1-1.json"), "w").write("{}")          # a stale tile from last month
    outside = {"id": "far", "addr": "", "label": None, "coverToday": 0, "skip": "outside the city's zoning",
               "ring": [(-117.2, 47.7), (-117.199, 47.7), (-117.199, 47.701)]}
    allrecs = list(recs.values()) + [outside]
    idx = cap.write_tiles(allrecs, tmp)
    files = sorted(f for f in os.listdir(tmp) if f != "index.json")
    check("1-1.json" not in files, "stale tiles removed")
    check(sorted(f"{x}-{y}.json" for x, y, _ in idx["tiles"]) == files, "index lists exactly the tiles written")
    seen = {}
    for f in files:
        t = json.load(open(os.path.join(tmp, f)))
        corner = cap.tile_corner(t["x"], t["y"])
        for p in t["parcels"]:
            check(p["id"] not in seen, f"{p['id']}: in one tile only")
            seen[p["id"]] = p
            src = recs[p["id"]]
            got = cap.unpack_ring(p["ring"], corner)
            check(abs(got[0][0] - src["ring"][0][0]) < 6e-7 and abs(got[0][1] - src["ring"][0][1]) < 6e-7, f"{p['id']}: ring position kept")
            for b, sb in zip(p.get("blocks", []), src.get("blocks", [])):
                check(abs(b[0] - sb["base"]) < 0.06 and abs(b[1] - sb["top"]) < 0.06, f"{p['id']}: block heights kept")
            check(all(v not in (None, "", [], False) for v in p.values()), f"{p['id']}: no empty fields")
    check("far" not in seen and set(seen) == set(recs), "every city parcel tiled; outside the city left out")
    t = idx["totals"]
    check(t["parcels"] == 177 and t["modeled"] == len(done), "totals count the parcels")
    check(t["floorAreaSqFt"] == sum(r["floorAreaSqFt"] for r in done), "total floor area matches the parcels")
    check(t["homes"] == [sum(r["homes"][i] for r in done if r.get("homes")) for i in (0, 1)], "total homes match the parcels")
    check(seen["b2418"]["floorAreaSqFt"] == recs["b2418"]["floorAreaSqFt"], "a parcel's numbers carried into its tile")
    check(sum(n for _, _, n in idx["tiles"]) == 177, "tile counts add up")
finally:
    shutil.rmtree(tmp)

# ---- a server that's down for a while (Dec. 10, 2026) ---------------------------------
import layers  # noqa: E402
real, calls, slept = layers.arcgis_features, [], []
def flaky(url, **kw):
    calls.append(url)
    if len(calls) < 3:
        raise ValueError("Expecting value: line 3 column 1 (an HTML error page)")
    return [{"type": "Feature"}]
layers.arcgis_features = flaky
try:
    got = cap._fetch_layer(cap.SOURCES["parcels"], (0, 0, 1, 1), "PID_NUM", sleep=slept.append)
    check(got == [{"type": "Feature"}] and len(calls) == 3, "a server that comes back: tried again")
    check(slept.count(cap.PAUSE_S) == 3 and cap.WAITS_S[0] in slept and cap.WAITS_S[1] in slept, f"paused between tries: {slept}")
    calls.clear(); slept.clear()
    layers.arcgis_features = lambda url, **kw: (_ for _ in ()).throw(RuntimeError("HTTP Error 503"))
    try:
        cap._fetch_layer(cap.SOURCES["parcels"], (0, 0, 1, 1), "PID_NUM", sleep=slept.append)
        check(False, "a server that stays down: gives up")
    except RuntimeError as error:
        check("kept failing" in str(error) and sum(slept) >= sum(cap.WAITS_S), f"gives up after waiting: {error}")
finally:
    layers.arcgis_features = real

# Land values for the Atlas pro forma (issue 314): kept per parcel, and a failure skips them quietly.
cap.PAUSE_S = 0
calls = []
def fake_land(url, fields, extra):
    calls.append(extra)
    return [{"properties": {"PID_NUM": "1", "land_value": 52000}}, {"properties": {"PID_NUM": "2", "land_value": None}}]
land = cap.fetch_land((0, 0, 0.03, 0.01), 0.02, get=fake_land)
check(land == {"1": 52000} and len(calls) == 2 and calls[0]["returnGeometry"] == "false", f"land values by parcel: {land}")
def down(url, fields, extra):
    raise RuntimeError("Could not access any server machines")
check(cap.fetch_land((0, 0, 0.03, 0.01), 0.02, get=down) == {}, "land values: a server that's down skips them")
sq = [[0, 0], [20, 0], [20, 30], [0, 30]]
r1 = cap.compute([{"id": "1", "ring": sq, "land": 52000}], [{"label": "R1", "center": "", "rings": [[[-5, -5], [40, -5], [40, 40], [-5, 40]]]}], data=zr.load())[0]
check(r1.get("landValue") == 52000 and "landValue" in cap.KEEP, "compute keeps the land value for the tiles")

# Overlays (issue 298): the CC3 overlay offers the CC standards; the North River Overlay caps coverage on big sites.
lot = rect(0, 0, 60, 120)
zone = [zone_box("R1", rect(-50, -50, 300, 300))]
base = run([("a", lot)], zone)["a"]
def with_overlay(name, ring, data=D):
    parcels = [{"id": "a", "addr": "a", "ring": ring}]
    return cap.compute(parcels, zone, (), (), data, overlays=[{"name": name, "rings": [rect(-50, -50, 300, 300)]}])[0]
cc3 = with_overlay("CC3", lot)
check(cc3["floorAreaSqFt"] > base["floorAreaSqFt"] and cc3["limitFt"] == 55 and any("CC3" in f for f in cc3["flags"]),
      f"CC3 on an R1 lot: the owner may use CC2 standards, so the bigger envelope ({base['floorAreaSqFt']} -> {cc3['floorAreaSqFt']})")
strict = json.loads(json.dumps(D))
strict["overlays"]["CC3"]["effect"] = "stricter"
cc3s = with_overlay("CC3", lot, strict)
check(cc3s["floorAreaSqFt"] == base["floorAreaSqFt"] and "the stricter" in " ".join(cc3s["flags"]), "CC3 set to stricter: the smaller envelope")
check(with_overlay("N River", lot)["floorAreaSqFt"] == base["floorAreaSqFt"], "North River Overlay: a small site is unchanged")
big = rect(0, 0, 160, 140)
zone = [zone_box("RMF", rect(-50, -50, 400, 400))]
nr = with_overlay("N River", big)
check(nr["coverMax"] == 0.75 and nr["footprintSqFt"] <= 0.75 * 160 * 140 + 1 and any("North River" in f for f in nr["flags"]),
      f"North River Overlay: 75% coverage on a site over 150 ft wide ({nr['coverMax']}, {nr['footprintSqFt']})")

print(f"test_capacity: {ok} checks passed")
