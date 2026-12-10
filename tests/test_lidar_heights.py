"""lidar_heights.py and the heights in capacity.py (issue 298, step 5): one
height per building from lidar points; heights join the county's outlines
by their centres; a lot's tallest building and today's buildings reach the
map tiles. The South Perry heights are the real job's output for those 257
buildings (2022 USGS lidar), frozen."""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
import capacity as cap  # noqa: E402
import lidar_heights as lh  # noqa: E402
import zoning_rules as zr  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

# ---- one building ----------------------------------------------------------------
check(lh.percentile([1, 2, 3, 4], 50) == 2.5 and lh.percentile([5], 70) == 5 and lh.percentile([], 50) is None, "percentiles")
check(abs(lh.percentile(list(range(11)), 70) - 7) < 1e-9, "70th percentile of 0..10")
ground = [600.0, 600.1, 599.9, 600.05, 599.95, 600.0]
roof = [606 + i / 50 for i in range(100)]                      # a roof from 6 to 8 m up
h = lh.height(roof, ground)
check(h is not None and 7.3 <= h <= 7.5, f"a two-storey roof: {h}")
check(lh.height(roof[:3], ground) is None, "too few roof points: no height")
check(lh.height(roof, ground[:3]) is None, "too few ground points: no height")
lawn = [600.2] * 90 + [607.0] * 10                              # mostly ground-level points: a lot, not a building
check(lh.height(lawn, ground) is None, "mostly low points: no height (torn down, or not a building)")
x, y = lh.merc(-117.4, 47.66)
check(abs(x + 13068908.2) < 1 and abs(y - 6050000) < 20000, f"Mercator: {x}, {y}")

# ---- joining heights to outlines ------------------------------------------------------
F = json.load(open(os.path.join(HERE, "fixtures", "capacity-south-perry.json")))
ox, oy = cap.to_m(*F["origin"])
def dec(a):
    pts = [(a[0], a[1])]
    for i in range(2, len(a), 2):
        pts.append((pts[-1][0] + a[i], pts[-1][1] + a[i + 1]))
    return [(ox + x, oy + y) for x, y in pts]
rings = [dec(b) for b in F["buildings"]]
keys = [cap.building_key(r) for r in rings]
check(len(set(keys)) == len(keys), "every building has its own key")
check(cap.building_key(list(reversed(rings[0]))) == keys[0], "a key doesn't depend on which way the outline runs")
H = cap.load_heights(os.path.join(HERE, "fixtures", "building-heights-south-perry.json"))
check(len(H) >= 240, f"most South Perry buildings have a height: {len(H)}")
check(sum(k in H for k in keys) == len(H), "every saved height matches an outline")
vals = sorted(H.values())
check(4 < vals[len(vals) // 2] < 8, f"a typical building is one or two storeys: {vals[len(vals) // 2]} m")
check(vals[-1] < 25, f"nothing in South Perry over 25 m: {vals[-1]}")
check(cap.load_heights("/no/such/file.json") == {}, "before the lidar job runs: no heights")

parcels = [{"id": p[0], "addr": p[1], "ring": dec(p[3])} for p in F["parcels"]]
zones = [{"label": p[2], "center": "NC" if p[2].startswith("CC") else "", "rings": [cap.ccw(dec(p[3]))]} for p in F["parcels"]]
blds = [{"ring": r, "h": H.get(k)} for r, k in zip(rings, keys)]
recs = {r["id"]: r for r in cap.compute(parcels, zones, blds, [], zr.load())}
plain = {r["id"]: r for r in cap.compute(parcels, zones, rings, [], zr.load())}
check(all(recs[i]["coverToday"] == plain[i]["coverToday"] for i in recs), "heights don't change coverage")
tall = [r for r in recs.values() if r.get("tallTodayFt")]
check(len(tall) > 150, f"most lots know their tallest building: {len(tall)}")
check(all(r["tallTodayFt"] == round(max(H[k] for k, rg in zip(keys, rings) if k in H and cap.inside(cap.centroid(cap.ccw(rg)), cap.ccw(dec(next(p[3] for p in F["parcels"] if p[0] == r["id"]))))) / cap.FT)
          for r in tall[:20]), "a lot's tallest building is the tallest whose centre is on it")
check(not any("tallTodayFt" in r for r in plain.values()), "no heights: no tallest building")

tmp = tempfile.mkdtemp()
try:
    idx = cap.write_tiles(list(recs.values()), tmp, None, blds)
    n, dms = 0, []
    for x, y, _ in idx["tiles"]:
        t = json.load(open(os.path.join(tmp, f"{x}-{y}.json")))
        corner = cap.tile_corner(x, y)
        for dm, ring in t.get("today", []):
            n += 1
            check(isinstance(dm, int) and dm >= 0, "heights in whole decimetres, 0 when unknown")
            check(len(ring) >= 6 and len(cap.unpack_ring(ring, corner)) == len(ring) // 2, "outline packed like the lots")
            dms.append(dm)
    check(n == len(rings) and idx["today"]["buildings"] == n, f"every building is in a tile: {n}")
    check(sorted(dms) == sorted(round((b["h"] or 0) * 10) for b in blds), "every height kept, in decimetres")
    check(idx["today"]["withHeight"] == sum(1 for b in blds if b["h"]), "the index counts the buildings with a height")
finally:
    shutil.rmtree(tmp)

print(f"test_lidar_heights: {ok} checks passed")
