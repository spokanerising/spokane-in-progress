"""Roof shapes for the Zoning Atlas (issue 298, LoD 2.2).

lidar_heights.py gives each building one height, so the Atlas draws boxes.
This gives each building its real roof (gables, hips, dormers, flat decks),
from the same USGS 2022 lidar and the county's outlines already saved in the
Atlas tiles ("today" in data/capacity/<x>-<y>.json).

For each map tile, it fetches the lidar over the tile, marks the points inside
each outline as "building" (this flight classed only ground and the rest), and
runs Roofer, the free roof-modelling program behind the Netherlands' national
3D building map (3DBAG; github.com/3DBAG/roofer), in Docker. Roofer fits roof
planes to the points and returns each building as a closed 3D shape. This file
cuts its faces into triangles and saves them small:

    data/roofs/<x>-<y>.json  {"x", "y", "of", "n", "roofs": [[i, verts, tris], ...]}
        i      the building's place in the tile's "today" list (the same outline)
        verts  [dx, dy, z, dx, dy, z, ...]: x and y in millionths of a degree (about
               10 cm), the first from the tile's top-left corner (x east, y south,
               like the tiles' rings), each next from the one before; z in
               decimetres above the ground beside the building
        tris   [a, b, c, ...] vertex numbers, three per roof triangle
    data/roofs/index.json    {"built", "source", "tiles": [[x, y, buildings]], "buildings", "withRoof"}

Only roofs are saved: the page drops a wall from every outer roof edge to the
ground, which also draws the steps between roofs (a wall's lower part hides
inside the building below). "of" is a fingerprint of the tile's outlines and
"n" their count: a tile is redone only when its outlines change (the capacity
job may rerun monthly with the same outlines, which costs nothing here), and
the page draws a tile's roofs only while "n" still matches. The roof job
(.github/workflows/roofs.yml) checks each morning.

Needs numpy, laspy[lazrs] and Docker (installed only in roofs.yml). The pure
functions at the top use the standard library and are tested in
tests/test_roofs.py.

    python3 roofs.py                 # every tile whose outlines changed (all, the first time)
    python3 roofs.py 5698 11438      # one tile (South Perry)
    python3 roofs.py --due           # "yes" if any tile needs doing
"""
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile

import capacity as cap
import lidar_heights as lh

ROOFER = "3dgi/roofer:v1.1.0-beta.2@sha256:d935fafb7a1dab3a85555bc7db89416b5613b010f384bf0b28782a9bbb3ce421"
OUT = "data/roofs"
PAD_M = 20                    # lidar this far outside the tile, for buildings on its edge
UNCLASSED, BUILDING = 1, 6    # ASPRS classes


# ---- pure functions -------------------------------------------------------------

def triangulate(poly):
    """Ear-clip one simple polygon [(u, v), ...] into triangles of its vertex
    numbers [(a, b, c), ...]. Vertices on a straight line are skipped as ears."""
    n = len(poly)
    if n < 3:
        return []
    a2 = sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(n))
    idx = list(range(n)) if a2 > 0 else list(range(n))[::-1]     # counter-clockwise

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def inside(p, a, b, c):
        return cross(a, b, p) > 0 and cross(b, c, p) > 0 and cross(c, a, p) > 0

    out = []
    while len(idx) > 3:
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            a, b, c = poly[i0], poly[i1], poly[i2]
            if cross(a, b, c) <= 1e-12:
                continue
            if any(inside(poly[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            out.append((i0, i1, i2))
            idx.pop(k)
            break
        else:   # only slivers left (bad input): fan them rather than loop
            out += [(idx[0], idx[j], idx[j + 1]) for j in range(1, len(idx) - 1)]
            return out
    out.append(tuple(idx))
    return out


def triangulate_face(pts):
    """A flat 3D face [(x, y, z), ...] -> triangles of its vertex numbers: drop
    the axis its normal points along most, then ear-clip in the other two."""
    nx = ny = nz = 0.0
    for i in range(len(pts)):
        (x1, y1, z1), (x2, y2, z2) = pts[i - 1], pts[i]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    drop = max(range(3), key=lambda k: abs((nx, ny, nz)[k]))
    return triangulate([tuple(v for k, v in enumerate(p) if k != drop) for p in pts])


def read_roofer(lines):
    """Roofer's CityJSONSeq output (lines of JSON; the first carries the vertex
    transform) -> {id: {"ground": metres, "faces": [("roof"|"wall", [(x, y, z), ...])]}}.
    Only buildings with an LoD 2.2 shape; ground faces and holes left out."""
    head = json.loads(lines[0])
    sc, tr = head["transform"]["scale"], head["transform"]["translate"]
    out = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        feat = json.loads(line)
        V = [(v[0] * sc[0] + tr[0], v[1] * sc[1] + tr[1], v[2] * sc[2] + tr[2]) for v in feat["vertices"]]
        objs = feat["CityObjects"]
        for bid, ob in objs.items():
            if ob["type"] != "Building" or not ob.get("attributes", {}).get("rf_success", True):
                continue
            geom = [g for kid in ob.get("children", []) for g in objs[kid].get("geometry", []) if g.get("lod") == "2.2"]
            if not geom:
                continue
            g = geom[0]
            kinds = [s["type"] for s in g["semantics"]["surfaces"]]
            faces = []
            for shell, kinds_of in zip(g["boundaries"], g["semantics"]["values"]):
                for face, k in zip(shell, kinds_of):
                    if k is not None and kinds[k] == "RoofSurface":
                        faces.append([V[i] for i in face[0]])
            ground = ob["attributes"].get("rf_h_ground")
            if faces and ground is not None:
                out[str(ob["attributes"].get("i", bid))] = {"ground": ground, "faces": faces}
    return out


def pack_roof(faces, ground, to_tile):
    """One building's roof faces (local metres, z above sea level) -> (verts, tris)
    for a tile file. to_tile(x, y) -> whole millionths of a degree east and south of
    the tile's corner. Shared corners are kept once."""
    pts, seen, tris = [], {}, []
    for face in faces:
        ids = []
        for x, y, z in face:
            key = (*to_tile(x, y), max(0, round((z - ground) * 10)))
            if key not in seen:
                seen[key] = len(pts)
                pts.append(key)
            ids.append(seen[key])
        for a, b, c in triangulate_face(face):
            if len({ids[a], ids[b], ids[c]}) == 3:
                tris += [ids[a], ids[b], ids[c]]
    verts, px, py = [], 0, 0
    for x, y, z in pts:
        verts += [x - px, y - py, z]
        px, py = x, y
    return verts, tris


def unpack_verts(verts):
    """The reverse of pack_roof's delta coding: [(x, y, z), ...] (the page does the same)."""
    out, x, y = [], 0, 0
    for i in range(0, len(verts), 3):
        x, y = x + verts[i], y + verts[i + 1]
        out.append((x, y, verts[i + 2]))
    return out


def fingerprint(today):
    """A tile's outlines, as a short hash: the roofs are redone when it changes."""
    return hashlib.sha1(json.dumps(today, separators=(",", ":")).encode()).hexdigest()[:12]


# ---- one tile --------------------------------------------------------------------

def tile_roofs(cloud, x, y, today, work):
    """[[i, verts, tris], ...] for one capacity tile's "today" outlines."""
    import laspy
    import numpy as np
    corner = cap.tile_corner(x, y)
    ox, oy = cap.to_m(*corner)                                  # local metres: east and north of the corner
    rings = [[(lng, lat) for lng, lat in cap.unpack_ring(packed, corner)] for _, packed in today]
    local = [[(cap.to_m(lng, lat)[0] - ox, cap.to_m(lng, lat)[1] - oy) for lng, lat in r] for r in rings]
    w, n = corner
    e, s = cap.tile_corner(x + 1, y + 1)
    k = 1 / math.cos(math.radians((n + s) / 2))
    x0, y0 = lh.merc(w, s)
    x1, y1 = lh.merc(e, n)
    pad = PAD_M * k
    X, Y, Z, C = cloud.points((x0 - pad, y0 - pad, x1 + pad, y1 + pad))
    if not len(X):
        return []
    lng = np.degrees(X / 6378137.0)
    lat = np.degrees(2 * np.arctan(np.exp(Y / 6378137.0)) - math.pi / 2)
    lx, ly = lng * cap.M_LNG - ox, lat * cap.M_LAT - oy
    C = C.copy()
    feats = []
    for i, ring in enumerate(local):
        if len(ring) < 3:
            continue
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        sel = np.nonzero((lx >= min(xs)) & (lx <= max(xs)) & (ly >= min(ys)) & (ly <= max(ys)) & (C == UNCLASSED))[0]
        qx, qy, inn = lx[sel], ly[sel], np.zeros(len(sel), bool)
        for j in range(len(ring)):
            (xi, yi), (xj, yj) = ring[j], ring[j - 1]
            if yi != yj:
                inn ^= ((yi > qy) != (yj > qy)) & (qx < (xj - xi) * (qy - yi) / (yj - yi) + xi)
        C[sel[inn]] = BUILDING
        feats.append({"type": "Feature", "properties": {"i": i},
                      "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in ring] + [list(ring[0])]]}})
    if not feats:
        return []
    head = laspy.LasHeader(point_format=3, version="1.4")
    head.scales, head.offsets = [0.01] * 3, [0, 0, 0]
    las = laspy.LasData(head)
    las.x, las.y, las.z, las.classification = lx, ly, Z, C
    las.write(os.path.join(work, "pc.laz"))
    with open(os.path.join(work, "foot.geojson"), "w") as h:
        json.dump({"type": "FeatureCollection", "features": feats}, h)
    # The coordinates are local metres; Roofer wants a metric reference system, and never reprojects.
    subprocess.run(["docker", "run", "--rm", "-u", f"{os.getuid()}:{os.getgid()}", "-v", f"{work}:/d", "-w", "/d", ROOFER,
                    "--srs", "EPSG:32611", "--id-attribute", "i", "--lod22", "--no-tiling",
                    "pc.laz", "foot.geojson", "out"], check=True, stdout=subprocess.DEVNULL)
    shapes = {}
    for f in sorted(os.listdir(os.path.join(work, "out"))):
        if f.endswith(".jsonl"):
            with open(os.path.join(work, "out", f)) as h:
                shapes.update(read_roofer(h.read().splitlines()))

    def to_tile(px, py):
        return round((px + ox) / cap.M_LNG * 1e6 - corner[0] * 1e6), round(corner[1] * 1e6 - (py + oy) / cap.M_LAT * 1e6)

    out = []
    for i in sorted(int(k) for k in shapes):
        verts, tris = pack_roof(shapes[str(i)]["faces"], shapes[str(i)]["ground"], to_tile)
        if tris:
            out.append([i, verts, tris])
    return out


# ---- the city --------------------------------------------------------------------

def stale(index):
    """The capacity tiles whose roofs are missing or out of date: [(x, y, today), ...]."""
    out = []
    for x, y, _ in index["tiles"]:
        with open(os.path.join(cap.OUT, f"{x}-{y}.json")) as h:
            today = json.load(h).get("today") or []
        try:
            with open(os.path.join(OUT, f"{x}-{y}.json")) as h:
                old = json.load(h).get("of")
        except (OSError, ValueError):
            old = None
        if today and old != fingerprint(today):
            out.append((x, y, today))
    return out


def run(only=None):
    with open(os.path.join(cap.OUT, "index.json")) as h:
        index = json.load(h)
    os.makedirs(OUT, exist_ok=True)
    todo = [t for t in stale(index) if only is None or t[:2] == only]
    cloud = lh.Cloud() if todo else None
    for num, (x, y, today) in enumerate(todo, 1):
        with tempfile.TemporaryDirectory() as work:
            roofs = tile_roofs(cloud, x, y, today, work)
        with open(os.path.join(OUT, f"{x}-{y}.json"), "w") as h:
            json.dump({"x": x, "y": y, "of": fingerprint(today), "n": len(today), "roofs": roofs}, h, separators=(",", ":"))
        print(f"roofs: tile {num}/{len(todo)}, {len(roofs)} of {len(today)} buildings", flush=True)
    # The index, from every tile now on disk; tiles the Atlas no longer has are removed.
    live = {f"{x}-{y}.json" for x, y, _ in index["tiles"]}
    tiles, total, done = [], 0, 0
    for f in sorted(os.listdir(OUT)):
        if not f.endswith(".json") or f == "index.json":
            continue
        if f not in live and only is None:
            os.remove(os.path.join(OUT, f))
            continue
        with open(os.path.join(OUT, f)) as h:
            t = json.load(h)
        tiles.append([t["x"], t["y"], len(t["roofs"])])
        total += t["n"]
        done += len(t["roofs"])
    old = {}
    try:
        with open(os.path.join(OUT, "index.json")) as h:
            old = json.load(h)
    except (OSError, ValueError):
        pass
    built = __import__("datetime").date.today().isoformat() if todo or not old else old["built"]
    with open(os.path.join(OUT, "index.json"), "w") as h:
        json.dump({"built": built, "source": lh.SOURCE + "; roofs by Roofer (3DBAG)",
                   "tiles": tiles, "buildings": total, "withRoof": done}, h, separators=(",", ":"))
    print(f"roofs: {done:,} of {total:,} buildings in {len(tiles)} tiles -> {OUT}/")


def due():
    """'yes' when any tile's roofs are missing or out of date (the workflow's morning check)."""
    try:
        with open(os.path.join(cap.OUT, "index.json")) as h:
            return "yes" if stale(json.load(h)) else "no"
    except OSError:
        return "no"


if __name__ == "__main__":
    if sys.argv[1:] == ["--due"]:
        print(due())
    else:
        args = [int(a) for a in sys.argv[1:3]]
        run(tuple(args) if len(args) == 2 else None)
