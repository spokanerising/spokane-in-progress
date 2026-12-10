"""How tall every building is today, from lidar (issue 298, step 5).

The USGS flew the whole city with lidar between April and July 2022
("WA NorthEast 2", about 8 pulses per square metre, public domain). Its
points are on Amazon as an Entwine Point Tile (EPT): an octree of small LAZ
files, so a job can fetch just the points over each map tile.

For each county building outline (capacity.fetch_buildings):
  ground = median height of the ground points within 12 m outside the outline
  roof   = the 70th percentile of the other points inside it that stand more
           than 1.5 m above the ground (a little under a pitched roof's peak,
           well over its eaves; one height per building, "LoD1")
Trees over a roof push it up a little; a building built since mid-2022 gets
no height.

Writes data/building-heights.json: {"heights": {building_key: decimetres}}.
capacity.py joins them to its tiles on its next run. The lidar won't change,
so this runs by hand (Actions > Lidar building heights > Run workflow), and
again only if the county's outlines change a lot.

Needs numpy and laspy[lazrs] (installed only in .github/workflows/lidar.yml).
The pure functions at the top use the standard library and are tested in
tests/test_lidar_heights.py.

    python3 lidar_heights.py                        # every tile in data/capacity/index.json
    python3 lidar_heights.py -117.394 47.645 -117.386 47.649   # one lng/lat box
"""
import io
import json
import math
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import capacity as cap

EPT = "https://s3-us-west-2.amazonaws.com/usgs-lidar-public/WA_NorthEast_2_B22/"
SOURCE = "USGS 3DEP lidar, WA NorthEast 2, flown April to July 2022"
GROUND, NOISE = 2, (7, 18)          # ASPRS classes: ground; low and high noise
RING_M = 12.0                       # ground points this close outside the outline
MIN_ABOVE_M = 1.5                   # roof points stand at least this far above the ground
ROOF_PCT = 70


# ---- pure functions -------------------------------------------------------------

def percentile(vals, p):
    """The p-th percentile, linear between neighbours (numpy's default)."""
    v = sorted(vals)
    if not v:
        return None
    k = (len(v) - 1) * p / 100
    lo = math.floor(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def height(inside, ground):
    """One building's height in metres from the elevations of the non-ground
    points inside its outline and the ground points around it; None when too
    few points say so (a footprint the lidar barely saw, or a building since
    torn down)."""
    if len(ground) < 5 or len(inside) < 5:
        return None
    g = percentile(ground, 50)
    above = [z - g for z in inside if z - g > MIN_ABOVE_M]
    if len(above) < max(5, 0.25 * len(inside)):
        return None
    return round(percentile(above, ROOF_PCT), 1)


def merc(lng, lat):
    """lng/lat -> web Mercator metres (the EPT's coordinates)."""
    return lng * math.pi / 180 * 6378137, 6378137 * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


# ---- the point cloud ---------------------------------------------------------------

def _get(url, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except Exception:   # noqa: BLE001 (any network trouble: wait and try again)
            if i == tries - 1:
                raise
            time.sleep(2 ** i)


class Cloud:
    def __init__(self, base=EPT):
        self.base = base
        self.info = json.loads(_get(base + "ept.json"))
        self.tree = json.loads(_get(base + "ept-hierarchy/0-0-0-0.json"))

    def keys(self, box):
        """The octree nodes with points inside a Mercator box (x0, y0, x1, y1)."""
        b = self.info["bounds"]
        out, todo = [], [(0, 0, 0, 0)]
        while todo:
            d, X, Y, Z = todo.pop()
            k = f"{d}-{X}-{Y}-{Z}"
            if k not in self.tree:
                continue
            if self.tree[k] == -1:
                self.tree.update(json.loads(_get(self.base + f"ept-hierarchy/{k}.json")))
            w = (b[3] - b[0]) / 2 ** d
            x0, y0 = b[0] + X * w, b[1] + Y * w
            if x0 > box[2] or x0 + w < box[0] or y0 > box[3] or y0 + w < box[1]:
                continue
            if self.tree[k] > 0:
                out.append(k)
            todo += [(d + 1, 2 * X + i, 2 * Y + j, 2 * Z + m) for i in (0, 1) for j in (0, 1) for m in (0, 1)]
        return out

    def points(self, box):
        """x, y, z, class arrays (numpy) for a Mercator box, noise dropped."""
        import laspy
        import numpy as np

        def one(k):
            las = laspy.read(io.BytesIO(_get(self.base + f"ept-data/{k}.laz")))
            x, y = np.asarray(las.x), np.asarray(las.y)
            c = np.asarray(las.classification)
            m = (x >= box[0]) & (x <= box[2]) & (y >= box[1]) & (y <= box[3]) & ~np.isin(c, NOISE)
            return x[m], y[m], np.asarray(las.z)[m], c[m]

        with ThreadPoolExecutor(8) as pool:
            parts = list(pool.map(one, self.keys(box)))
        if not parts:
            return [np.zeros(0)] * 4
        return [np.concatenate([p[i] for p in parts]) for i in range(4)]


def tile_heights(cloud, box_deg, rings):
    """{building_key: metres} for the buildings (rings in metres) in one lng/lat box."""
    import numpy as np
    k = 1 / math.cos(math.radians((box_deg[1] + box_deg[3]) / 2))   # Mercator metres per metre
    pad = (RING_M + 2) * k
    x0, y0 = merc(box_deg[0], box_deg[1])
    x1, y1 = merc(box_deg[2], box_deg[3])
    X, Y, Z, C = cloud.points((x0 - pad, y0 - pad, x1 + pad, y1 + pad))
    if not len(X):
        return {}
    cell = 10.0 * k
    cx, cy = np.floor((X - x0) / cell).astype(np.int64), np.floor((Y - y0) / cell).astype(np.int64)
    order = np.lexsort((cy, cx))
    X, Y, Z, C, cx, cy = X[order], Y[order], Z[order], C[order], cx[order], cy[order]
    code = cx * 100000 + cy
    out = {}
    for ring in rings:
        deg = [cap.to_deg(*p) for p in ring]
        pts = [merc(*p) for p in deg]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        bx0, by0, bx1, by1 = min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad
        idx = []
        for i in range(int((bx0 - x0) // cell), int((bx1 - x0) // cell) + 1):
            lo = np.searchsorted(code, i * 100000 + int((by0 - y0) // cell))
            hi = np.searchsorted(code, i * 100000 + int((by1 - y0) // cell) + 1)
            if hi > lo:
                idx.append(np.arange(lo, hi))
        if not idx:
            continue
        idx = np.concatenate(idx)
        px, py, pz, pc = X[idx], Y[idx], Z[idx], C[idx]
        inside = np.zeros(len(px), bool)
        for i in range(len(pts)):
            (xi, yi), (xj, yj) = pts[i], pts[i - 1]
            if yi == yj:
                continue
            inside ^= ((yi > py) != (yj > py)) & (px < (xj - xi) * (py - yi) / (yj - yi) + xi)
        ground = pz[(pc == GROUND) & ~inside]
        h = height(pz[inside & (pc != GROUND)].tolist(), ground.tolist())
        if h is not None:
            out[cap.building_key(ring)] = h
    return out


def run(boxes):
    cloud = Cloud()
    heights, total = {}, 0
    for n, box in enumerate(boxes, 1):
        rings = [r for r in cap.fetch_buildings(box) if box[0] <= cap.to_deg(*cap.centroid(cap.ccw(r)))[0] < box[2]
                 and box[1] <= cap.to_deg(*cap.centroid(cap.ccw(r)))[1] < box[3]]
        total += len(rings)
        heights.update(tile_heights(cloud, box, rings))
        print(f"lidar: tile {n}/{len(boxes)}, {len(rings)} buildings, {len(heights):,} heights so far", flush=True)
    os.makedirs(os.path.dirname(cap.HEIGHTS), exist_ok=True)
    with open(cap.HEIGHTS, "w") as h:
        json.dump({"source": SOURCE, "buildings": total,
                   "heights": {k: round(v * 10) for k, v in sorted(heights.items())}}, h, separators=(",", ":"))
    print(f"lidar: {len(heights):,} of {total:,} buildings -> {cap.HEIGHTS}")


def city_boxes():
    """One lng/lat box per map tile the capacity page has."""
    with open(os.path.join(cap.OUT, "index.json")) as h:
        tiles = json.load(h)["tiles"]
    out = []
    for x, y, _ in tiles:
        w, n = cap.tile_corner(x, y)
        e, s = cap.tile_corner(x + 1, y + 1)
        out.append((w, s, e, n))
    return out


if __name__ == "__main__":
    args = [float(a) for a in sys.argv[1:5]]
    run([tuple(args)] if len(args) == 4 else city_boxes())
