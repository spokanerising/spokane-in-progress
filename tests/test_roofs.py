"""roofs.py (issue 298, LoD 2.2 roofs): triangles from Roofer's faces, roofs
packed small and unpacked the same, tiles redone only when their outlines
change. roofer-south-perry.jsonl is Roofer's real output for five South Perry
buildings (one of each kind of roof it found there), frozen. Docker and the
lidar are not needed."""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
import capacity as cap  # noqa: E402
import roofs  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1


def area2(p):
    return abs(sum(p[i - 1][0] * p[i][1] - p[i][0] * p[i - 1][1] for i in range(len(p)))) / 2


def tri_area(poly, tris):
    return sum(area2([poly[a], poly[b], poly[c]]) for a, b, c in tris)


# ---- triangles --------------------------------------------------------------------
square = [(0, 0), (4, 0), (4, 4), (0, 4)]
t = roofs.triangulate(square)
check(len(t) == 2 and abs(tri_area(square, t) - 16) < 1e-9, "a square: two triangles, same area")
check(abs(tri_area(square[::-1], roofs.triangulate(square[::-1])) - 16) < 1e-9, "clockwise works too")
ell = [(0, 0), (6, 0), (6, 2), (2, 2), (2, 6), (0, 6)]           # an L: not convex
t = roofs.triangulate(ell)
check(len(t) == 4 and abs(tri_area(ell, t) - 20) < 1e-9, f"an L: {len(t)} triangles covering 20 m²")
line = [(0, 0), (2, 0), (4, 0), (4, 4), (0, 4)]                   # a point midway along an edge
check(abs(tri_area(line, roofs.triangulate(line)) - 16) < 1e-9, "a point on a straight edge")
check(roofs.triangulate([(0, 0), (1, 1)]) == [], "two points: nothing")

gable = [(0, 0, 5), (10, 0, 5), (10, 4, 8), (0, 4, 8)]            # a sloping roof face
t = roofs.triangulate_face(gable)
check(len(t) == 2 and abs(tri_area([p[:2] for p in gable], t) - 40) < 1e-9, "a sloping face: two triangles over 40 m²")
wall = [(0, 0, 0), (10, 0, 0), (10, 0, 5), (0, 0, 5)]             # upright: triangulated in its own plane
check(len(roofs.triangulate_face(wall)) == 2, "an upright face still triangulates")

# ---- Roofer's output ------------------------------------------------------------------
lines = open(os.path.join(HERE, "fixtures", "roofer-south-perry.jsonl")).read().splitlines()
shapes = roofs.read_roofer(lines)
check(len(shapes) == 5, f"five buildings read: {len(shapes)}")
for bid, s in shapes.items():
    check(s["faces"] and 550 < s["ground"] < 700, f"{bid}: roof faces and a ground height near Spokane's")
    zs = [p[2] - s["ground"] for f in s["faces"] for p in f]
    check(0 <= min(zs) and max(zs) < 25, f"{bid}: roofs between the ground and 25 m up")
check(roofs.read_roofer([lines[0], ""]) == {}, "no buildings: nothing")
failed = json.loads(lines[1])
for ob in failed["CityObjects"].values():
    if ob["type"] == "Building":
        ob["attributes"]["rf_success"] = False
check(len(roofs.read_roofer([lines[0], json.dumps(failed)] + lines[2:])) == 4, "a building Roofer failed on is left out")

# ---- packing ----------------------------------------------------------------------------
corner = (-117.3966, 47.6491)
ox, oy = cap.to_m(*corner)

def to_tile(x, y):
    return round(x / cap.M_LNG * 1e6), round(-y / cap.M_LAT * 1e6)

for bid, s in shapes.items():
    verts, tris = roofs.pack_roof(s["faces"], s["ground"], to_tile)
    pts = roofs.unpack_verts(verts)
    check(len(tris) % 3 == 0 and max(tris) < len(pts), f"{bid}: triangles point at real vertices")
    check(len(pts) == len(set(pts)), f"{bid}: each corner kept once")
    plan = sum(area2([(p[0][0], p[0][1]), (p[1][0], p[1][1]), (p[2][0], p[2][1])])
               for f in s["faces"] for p in [[f[a], f[b], f[c]] for a, b, c in roofs.triangulate_face(f)])
    packed = sum(area2([(pts[tris[i + k]][0] * cap.M_LNG / 1e6, pts[tris[i + k]][1] * cap.M_LAT / 1e6) for k in range(3)])
                 for i in range(0, len(tris), 3))
    check(abs(packed - plan) <= 0.05 * plan + 1, f"{bid}: the packed roof covers the same ground ({packed:.0f} vs {plan:.0f} m²)")
    top = max(p[2] for f in s["faces"] for p in f) - s["ground"]
    check(abs(max(p[2] for p in pts) / 10 - top) < 0.11, f"{bid}: the peak survives in decimetres")
    check(all(z >= 0 for _, _, z in pts), f"{bid}: nothing below the ground")

# ---- which tiles need doing ----------------------------------------------------------
today = [[57, [10, 20, 30, 0, 0, 30, -30, 0]]]
check(roofs.fingerprint(today) == roofs.fingerprint(json.loads(json.dumps(today))), "the fingerprint is stable")
check(roofs.fingerprint(today) != roofs.fingerprint([[58, today[0][1]]]), "a changed height changes it")
tmp = tempfile.mkdtemp()
old = (cap.OUT, roofs.OUT)
try:
    cap.OUT, roofs.OUT = os.path.join(tmp, "capacity"), os.path.join(tmp, "roofs")
    os.makedirs(cap.OUT)
    os.makedirs(roofs.OUT)
    idx = {"built": "2026-12-10", "tiles": [[1, 2, 5], [3, 4, 9]]}
    json.dump(idx, open(os.path.join(cap.OUT, "index.json"), "w"))
    json.dump({"today": today}, open(os.path.join(cap.OUT, "1-2.json"), "w"))
    json.dump({"parcels": []}, open(os.path.join(cap.OUT, "3-4.json"), "w"))     # no buildings: never due
    check([t[:2] for t in roofs.stale(idx)] == [(1, 2)] and roofs.due() == "yes", "a tile with no roofs yet is due")
    json.dump({"x": 1, "y": 2, "of": roofs.fingerprint(today), "n": 1, "roofs": []}, open(os.path.join(roofs.OUT, "1-2.json"), "w"))
    check(roofs.stale(idx) == [] and roofs.due() == "no", "done, with the same outlines: not due")
    json.dump({"today": today + today}, open(os.path.join(cap.OUT, "1-2.json"), "w"))
    check(roofs.due() == "yes", "outlines changed: due again")
    json.dump({"x": 9, "y": 9, "of": "x", "n": 1, "roofs": []}, open(os.path.join(roofs.OUT, "9-9.json"), "w"))
    json.dump({"x": 1, "y": 2, "of": roofs.fingerprint(today + today), "n": 2, "roofs": [[0, [1, 2, 3], [0, 0, 0]]]},
              open(os.path.join(roofs.OUT, "1-2.json"), "w"))
    roofs.run()                                                    # nothing due: only the index is written
    check(not os.path.exists(os.path.join(roofs.OUT, "9-9.json")), "a tile the Atlas no longer has is removed")
    ri = json.load(open(os.path.join(roofs.OUT, "index.json")))
    check(ri["tiles"] == [[1, 2, 1]] and ri["buildings"] == 2 and ri["withRoof"] == 1, f"the index counts: {ri}")
    shutil.rmtree(cap.OUT)
    check(roofs.due() == "no", "no Atlas tiles yet: not due")
finally:
    cap.OUT, roofs.OUT = old
    shutil.rmtree(tmp)

print(f"test_roofs: {ok} checks passed")
