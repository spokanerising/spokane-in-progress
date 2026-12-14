"""What a lot needs before building starts (issue 336, step 5b), measured from maps.

For each modeled lot, capacity.py adds:
  sidewalkGapFt  feet of the lot's street frontage where the city maps no sidewalk
                 (Planning/PedestrianPlan "Missing Sidewalks")
  waterMainFt    feet from the lot's street edge to the nearest mapped water main,
  sewerMainFt    and sewer gravity main (PublicData Water/Sewer), at most FAR_FT
  flood          the FEMA flood zone at the lot's centre, when it is a mapped floodplain
  groundFallFt   how far the ground falls across the lot: the highest of five points
                 less the lowest, from USGS 3DEP 1-metre ground heights (lidar)

A mapped main nearby says nothing about whether it has room for more homes; only the
city can say that, and the Atlas says so. Distances are straight lines, not pipe routes.
Standard library only. Tests: tests/test_lot_site.py.
"""
import json
import math
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

FT = 0.3048
CITY = "https://services.spokanegis.org/arcgis/rest/services"
LAYERS = {
    "sidewalkGap": f"{CITY}/Planning/PedestrianPlan/MapServer/6",
    "water": f"{CITY}/PublicData/Water_WM_Dynamic/MapServer/26",
    "sewer": f"{CITY}/PublicData/Sewer_WM_Dynamic/MapServer/9",
    "flood": f"{CITY}/PublicData/Environment_WM_Dynamic/MapServer/3",
}
GROUND = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/getSamples"
UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
FAR_FT = 330            # mains farther than this are "over 330 ft" (330)
STEP_M = 2.0            # sample the frontage every 2 m
OUT_M = 4.0             # a sidewalk sits a few metres past the lot line, in the street's right of way
NEAR_M = 6.0            # a missing-sidewalk line this close to a sample covers it
FLOODPLAIN = ("A", "AE", "AH", "AO", "AR", "A99", "V", "VE")
BATCH = 500             # ground points a request (3DEP answers 500 in about 9 s; 2,000 at a time lost half the city, Dec 14, 2026)


def seg_dist(p, a, b):
    """Distance from point p to segment ab, metres."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


class Lines:
    """Line segments in a coarse grid, for nearest-distance lookups (metres)."""
    def __init__(self, paths, cell=50.0):
        self.cell, self.g = cell, {}
        for path in paths:
            for a, b in zip(path, path[1:]):
                x0, x1 = sorted((a[0], b[0]))
                y0, y1 = sorted((a[1], b[1]))
                for i in range(int(x0 // cell), int(x1 // cell) + 1):
                    for j in range(int(y0 // cell), int(y1 // cell) + 1):
                        self.g.setdefault((i, j), []).append((a, b))

    def covers(self, p, limit):
        """True if a segment runs alongside p: p projects onto it (not past an end) within limit metres."""
        i, j = int(p[0] // self.cell), int(p[1] // self.cell)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for a, b in self.g.get((i + di, j + dj), ()):
                    dx, dy = b[0] - a[0], b[1] - a[1]
                    L2 = dx * dx + dy * dy
                    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2 if L2 else -1
                    if 0 <= t <= 1 and seg_dist(p, a, b) <= limit:
                        return True
        return False

    def nearest(self, p, limit):
        """Distance to the nearest segment within limit metres, else None."""
        r = int(limit // self.cell) + 1
        i0, j0 = int(p[0] // self.cell), int(p[1] // self.cell)
        best = None
        for i in range(i0 - r, i0 + r + 1):
            for j in range(j0 - r, j0 + r + 1):
                for a, b in self.g.get((i, j), ()):
                    d = seg_dist(p, a, b)
                    if d <= limit and (best is None or d < best):
                        best = d
        return best


def along(e, out=OUT_M):
    """Points every STEP_M along an edge, pushed out metres outward (into the street)."""
    n = max(1, int(e["len"] // STEP_M))
    return [((e["a"][0] + (e["b"][0] - e["a"][0]) * (k + 0.5) / n) - e["nin"][0] * out,
             (e["a"][1] + (e["b"][1] - e["a"][1]) * (k + 0.5) / n) - e["nin"][1] * out) for k in range(n)], e["len"] / n


def measure(lot_edges, centre, site, inside=None):
    """The map facts for one lot. lot_edges: capacity.edges(); site: index() output."""
    out = {}
    street = [e for e in lot_edges if e["street"]] or lot_edges
    if site.get("sidewalkGap") is not None:
        gap = 0.0
        for e in street:
            pts, step = along(e)
            gap += step * sum(1 for p in pts if site["sidewalkGap"].covers(p, NEAR_M))
        out["sidewalkGapFt"] = round(gap / FT)
    for key in ("water", "sewer"):
        if site.get(key) is not None:
            ds = [site[key].nearest(p, FAR_FT * FT) for e in street for p in along(e, 0)[0][::3]]
            ds = [d for d in ds if d is not None]
            out[f"{key}MainFt"] = round(min(ds) / FT) if ds else FAR_FT
    if site.get("flood") and inside:
        zone = next((z for z, rings in site["flood"] if inside(centre, rings)), None)
        if zone:
            out["flood"] = zone
    return out


def paths(geom, to_m):
    """GeoJSON line or multiline -> list of paths in metres."""
    if not geom:
        return []
    parts = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"] if geom["type"] == "MultiLineString" else []
    return [[to_m(*p[:2]) for p in part] for part in parts]


def index(fetch, box, to_m, polys):
    """Fetch the city's layers for a lng/lat box (fetch(url, box, fields) -> GeoJSON features).
    A layer that fails is left out (None), so its facts are missing, not zero."""
    site = {}
    for key in ("sidewalkGap", "water", "sewer"):
        try:
            site[key] = Lines([p for f in fetch(LAYERS[key], box, "OBJECTID") for p in paths(f.get("geometry"), to_m)])
        except RuntimeError as error:
            print(f"lot_site: {key} skipped ({str(error)[:120]})", flush=True)
            site[key] = None
    try:
        site["flood"] = [((f.get("properties") or {}).get("FLD_ZONE"), part)
                         for f in fetch(LAYERS["flood"], box, "FLD_ZONE") if ((f.get("properties") or {}).get("FLD_ZONE") or "") in FLOODPLAIN
                         for part in polys(f.get("geometry"))]
    except RuntimeError as error:
        print(f"lot_site: flood zones skipped ({str(error)[:120]})", flush=True)
        site["flood"] = None
    return site


def five(ring, centre, inside):
    """The centre and four points 60% of the way to the corners of the lot's box, kept if inside the lot."""
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    pts = [centre] + [(centre[0] + (x - centre[0]) * 0.6, centre[1] + (y - centre[1]) * 0.6)
                      for x in (min(xs), max(xs)) for y in (min(ys), max(ys))]
    return [p for p in pts if p is centre or inside(p, ring)]


def sample(points, post=None, tries=3, soft=False):
    """Ground heights (metres) for lng/lat points from 3DEP, in order; None where it has none.
    If every try fails: all None, or None itself when soft (so the caller can ask again later)."""
    def ask(body):
        req = urllib.request.Request(GROUND, data=urllib.parse.urlencode(body).encode(), headers=UA)
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode("utf-8"))
    post = post or ask
    for t in range(tries):
        try:
            d = post({"geometry": json.dumps({"points": points, "spatialReference": {"wkid": 4326}}),
                      "geometryType": "esriGeometryMultipoint", "returnFirstValueOnly": "true", "f": "json"})
            out = [None] * len(points)
            for s in d.get("samples") or []:
                try:
                    v = float(s["value"])
                except (KeyError, TypeError, ValueError):
                    continue
                if -100 < v < 5000:
                    out[s["locationId"]] = v
            return out
        except (OSError, ValueError, KeyError):
            time.sleep(10 * (t + 1))
    return None if soft else [None] * len(points)


def ground(lots, to_deg, inside, post=None, workers=4):
    """lots: [(rec, ring metres, centre metres)]. Adds groundFallFt to each rec with at least three heights."""
    pts, owner = [], []
    for i, (rec, ring, c) in enumerate(lots):
        for p in five(ring, c, inside):
            pts.append(list(to_deg(*p)))
            owner.append(i)
    batches = [pts[k:k + BATCH] for k in range(0, len(pts), BATCH)]
    with ThreadPoolExecutor(workers) as pool:
        got = list(pool.map(lambda b: sample(b, post, soft=True), batches))
    late = [k for k, g in enumerate(got) if g is None]
    for k in late:   # the service turned some away: ask again one at a time, more patiently
        time.sleep(5)
        got[k] = sample(batches[k], post, tries=4, soft=True)
    lost = sum(1 for g in got if g is None)
    if late:
        print(f"lot_site: {len(late)} of {len(batches)} height requests asked twice, {lost} still failed", flush=True)
    heights = [h for k, g in enumerate(got) for h in (g or [None] * len(batches[k]))]
    by = {}
    for i, h in zip(owner, heights):
        if h is not None:
            by.setdefault(i, []).append(h)
    for i, hs in by.items():
        if len(hs) >= 3:
            lots[i][0]["groundFallFt"] = round((max(hs) - min(hs)) / FT, 1)
    print(f"lot_site: ground heights for {sum(1 for hs in by.values() if len(hs) >= 3)} of {len(lots)} lots", flush=True)
