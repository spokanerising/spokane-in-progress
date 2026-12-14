"""lot_site.py (issue 336, step 5b): sidewalk gaps along the frontage, distance to mains, flood zone,
and how far the ground falls, on a made-up lot. No network."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import capacity
import lot_site

ok = 0


def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1


FT = lot_site.FT
# A 15 x 40 m lot, its street along y = 0 (the bottom edge), counter-clockwise.
ring = [(0.0, 0.0), (15.0, 0.0), (15.0, 40.0), (0.0, 40.0)]
lot = {"ring": ring}
grid = capacity.Grid(100)
grid.add(capacity.bbox(ring), lot)
for nb in ([(15.0, 0.0), (30.0, 0.0), (30.0, 40.0), (15.0, 40.0)], [(-15.0, 0.0), (0.0, 0.0), (0.0, 40.0), (-15.0, 40.0)], [(0.0, 40.0), (15.0, 40.0), (15.0, 80.0), (0.0, 80.0)]):
    grid.add(capacity.bbox(nb), {"ring": nb, "zone": "R1"})
E = capacity.edges(lot, grid)
check([e["street"] for e in E].count(True) == 1, "one street edge")
centre = capacity.centroid(ring)

# Sidewalk missing along the left 9 m of the frontage, 4 m into the street; a water main 10 m out; sewer 200 m away.
site = {"sidewalkGap": lot_site.Lines([[(-5.0, -4.0), (9.0, -4.0)]]), "water": lot_site.Lines([[(-50.0, -10.0), (50.0, -10.0)]]),
        "sewer": lot_site.Lines([[(-50.0, -200.0), (50.0, -200.0)]]), "flood": [("AE", [[(-1.0, -1.0), (20.0, -1.0), (20.0, 50.0), (-1.0, 50.0)]])]}
m = lot_site.measure(E, centre, site, capacity.in_polygon)
check(abs(m["sidewalkGapFt"] - round(9 / FT)) <= 4, f"the gap: about 9 m of frontage ({m['sidewalkGapFt']} ft)")
check(m["waterMainFt"] == round(10 / FT), f"water main 10 m from the lot line ({m['waterMainFt']} ft)")
check(m["sewerMainFt"] == lot_site.FAR_FT, "a sewer 200 m off is 'over 330 ft'")
check(m["flood"] == "AE", "the lot sits in a mapped floodplain")
none = lot_site.measure(E, centre, {"sidewalkGap": lot_site.Lines([]), "water": None, "sewer": None, "flood": []}, capacity.in_polygon)
check(none == {"sidewalkGapFt": 0}, f"no gaps mapped: zero; layers that failed: no claim ({none})")

# Ground: five points, heights from a fake 3DEP that answers by point order.
heights = iter([100.0, 101.0, 99.5, 102.2, 100.4, 50.0])
def post(body):
    import json
    pts = json.loads(body["geometry"])["points"]
    return {"samples": [{"locationId": i, "value": str(next(heights))} for i in range(len(pts))]}
rec = {}
pts = lot_site.five(ring, centre, capacity.inside)
check(len(pts) == 5 and pts[0] == centre, "five points: the centre and four inside the lot")
lot_site.ground([(rec, ring, centre)], capacity.to_deg, capacity.inside, post=post, workers=1)
check(rec.get("groundFallFt") == round((102.2 - 99.5) / FT, 1), f"the fall: highest less lowest ({rec})")
rec2 = {}
lot_site.ground([(rec2, ring, centre)], capacity.to_deg, capacity.inside, post=lambda b: {"samples": []}, workers=1)
check("groundFallFt" not in rec2, "no heights: no fall claimed")
fails = []
def down(body):
    fails.append(1)
    raise OSError("down")
lot_site.time.sleep = lambda s: None
check(lot_site.sample([[0, 0]], post=down) == [None] and len(fails) == 3, "a service that's down is tried three times, then left out")
calls = []
def busy(body):   # turns away the first three asks (the whole first pass), then answers
    calls.append(1)
    if len(calls) <= 3:
        raise OSError("busy")
    return post(body)
heights = iter([100.0, 101.0, 102.2, 99.5, 100.4])
rec3 = {}
lot_site.ground([(rec3, ring, centre)], capacity.to_deg, capacity.inside, post=busy, workers=1)
check(rec3.get("groundFallFt") == round((102.2 - 99.5) / FT, 1), f"requests turned away are asked again later ({rec3}, {len(calls)} asks)")

# Tiles keep a measured zero.
packed = capacity.pack({"id": 1, "ring": [(-117.4, 47.6), (-117.39, 47.6), (-117.39, 47.61)], "sidewalkGapFt": 0, "groundFallFt": 0.0, "coverToday": 0}, (-117.41, 47.59))
check(packed.get("sidewalkGapFt") == 0 and packed.get("groundFallFt") == 0.0 and "coverToday" not in packed, f"zero gap and flat ground are kept: {packed}")
print(f"test_lot_site: {ok} checks passed")
