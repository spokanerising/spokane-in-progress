"""The 10-minute walk line on project pages (#88, phase 4).

"Within a 10-minute walk: 2 grocery stores (nearest: Rosauers, 0.3 mile),
2 schools, 3 parks, a library and 14 cafés and restaurants."

Pharmacies were left out after the first live run: OpenStreetMap had only
14 in the whole city, far fewer than there are (#88).

Source: OpenStreetMap, through one Overpass API query covering the city,
at most once a week. The places are saved in data/walk-places.json, so
every build (and a build with the network down) uses the saved copy. One
query a week is far inside Overpass's guidance for regular use.

Method:
- 10 minutes = ½ mile (805 m) in a straight line, the same method as the
  frequent-transit line. Real walking routes are longer; About says so.
- Parks count by their nearest edge, not their center, so a big park whose
  edge is near counts, and a site inside a park counts too.
- Categories (OSM tags):
    grocery   shop=supermarket, shop=greengrocer (not convenience stores)
    school    amenity=school
    park      leisure=park
    library   amenity=library
    food      amenity=cafe, amenity=restaurant (a count)

Each project with a map point gets "walk": {"grocery": 2, ..., "food": 14,
"nearestGrocery": {"name": "Rosauers", "miles": 0.3}}. Zeros are kept, so
the page can say there's no grocery store nearby; nearestGrocery is the
nearest one at any distance, so the page can say how far it is.

Standard library only.
"""
import json
import math
import os
from datetime import date, timedelta

import site_facts

OVERPASS = "https://overpass-api.de/api/interpreter"
PLACES_PATH = os.path.join("data", "walk-places.json")
REFRESH_DAYS = 7
STALE_DAYS = 30            # older than this and the build notes say so
RADIUS_M = 804.672         # ½ mile
BBOX = (47.57, -117.57, 47.78, -117.28)   # the city plus ½ mile
CATEGORIES = ("grocery", "school", "park", "library", "food")

QUERY = """[out:json][timeout:150];
(
  nwr["shop"~"^(supermarket|greengrocer)$"]({b});
  nwr["amenity"~"^(school|library|cafe|restaurant)$"]({b});
);
out center tags;
(
  way["leisure"="park"]({b});
  relation["leisure"="park"]({b});
);
out geom tags;
"""

# A flat projection around Spokane, accurate to well under 1% across the city.
LAT0 = 47.66
M_LAT = 111194.9
M_LNG = M_LAT * math.cos(math.radians(LAT0))


def xy(lat, lng):
    return lng * M_LNG, lat * M_LAT


def category(tags):
    shop, amenity = tags.get("shop"), tags.get("amenity")
    if shop in ("supermarket", "greengrocer"):
        return "grocery"
    if amenity in ("school", "library"):
        return amenity
    if amenity in ("cafe", "restaurant"):
        return "food"
    if tags.get("leisure") == "park":
        return "park"
    return None


def simplify(points, tolerance_m=8):
    """Ramer–Douglas–Peucker on [lat, lng] points, in metres."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    pts = [xy(*p) for p in points]
    while stack:
        a, b = stack.pop()
        best, index = 0, None
        for i in range(a + 1, b):
            d = seg_dist(pts[i], pts[a], pts[b])
            if d > best:
                best, index = d, i
        if index is not None and best > tolerance_m:
            keep[index] = True
            stack += [(a, index), (index, b)]
    return [p for p, k in zip(points, keep) if k]


def parse(payload):
    """Overpass JSON -> {"points": [[lat, lng, cat, name]], "parks": [[name, [[[lat, lng], ...], ...]]]}."""
    points, parks = [], []
    for el in payload.get("elements") or []:
        tags = el.get("tags") or {}
        cat = category(tags)
        if not cat:
            continue
        name = (tags.get("name") or "").strip()
        if cat == "park":
            rings = []
            if el.get("geometry"):
                rings.append(el["geometry"])
            for m in el.get("members") or []:
                if m.get("geometry") and m.get("role", "outer") in ("outer", ""):
                    rings.append(m["geometry"])
            rings = [simplify([[round(g["lat"], 6), round(g["lon"], 6)] for g in r if "lat" in g]) for r in rings]
            rings = [r for r in rings if r]
            if rings:
                parks.append([name, rings])
            continue
        where = el.get("center") or el
        if "lat" in where and "lon" in where:
            points.append([round(where["lat"], 6), round(where["lon"], 6), cat, name])
    points.sort()
    parks.sort(key=lambda p: (p[0], p[1][0][0]))
    return {"points": points, "parks": parks}


def fetch_places():
    b = ",".join(str(v) for v in BBOX)
    payload = site_facts.post_json(OVERPASS, {"data": QUERY.replace("{b}", b)}, timeout=180)
    places = parse(payload)
    if sum(1 for p in places["points"] if p[2] == "grocery") < 10 or len(places["parks"]) < 20:
        raise RuntimeError(f"Overpass answered with too little ({len(places['points'])} places, "
                           f"{len(places['parks'])} parks); kept the saved copy")
    return places


# ---- distances ---------------------------------------------------------------

def seg_dist(p, a, b):
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    if dx == dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def inside(p, ring):
    x, y = p
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def park_dist(p, rings):
    best = math.inf
    for ring in rings:
        r = [xy(*q) for q in ring]
        if len(r) >= 3 and inside(p, r):
            return 0.0
        for a, b in zip(r, r[1:]):
            best = min(best, seg_dist(p, a, b))
        if len(r) == 1:
            best = min(best, math.hypot(p[0] - r[0][0], p[1] - r[0][1]))
    return best


def walk_for(lat, lng, places):
    here = xy(lat, lng)
    out = {c: 0 for c in CATEGORIES}
    nearest = None
    for plat, plng, cat, name in places["points"]:
        px, py = xy(plat, plng)
        d = math.hypot(px - here[0], py - here[1])
        if d <= RADIUS_M and cat in out:
            out[cat] += 1
        # The nearest grocery store at any distance, so "none within ½ mile"
        # can still say how far the nearest one is.
        if cat == "grocery" and name and (nearest is None or d < nearest[0]):
            nearest = (d, name)
    for _name, rings in places["parks"]:
        if park_dist(here, rings) <= RADIUS_M:
            out["park"] += 1
    if nearest and nearest[1]:
        out["nearestGrocery"] = {"name": nearest[1], "miles": round(nearest[0] / site_facts.M_PER_MILE, 1)}
    return out


def assign(projects, fetch=fetch_places, now=None):
    now = now or site_facts.today()
    saved = site_facts.load(PLACES_PATH, None)
    warnings = []
    fetched = date.fromisoformat(saved["fetched"]) if saved and saved.get("fetched") else None
    if not fetched or fetched < now - timedelta(days=REFRESH_DAYS):
        try:
            fresh = fetch()
            saved = {"fetched": now.isoformat(), **fresh}
            write(saved)
            fetched = now
        except Exception as error:  # noqa: BLE001 - the saved copy carries on
            if not saved:
                warnings.append(f"Walk line: OpenStreetMap didn't answer ({error}); no walk line until it does.")
            elif fetched < now - timedelta(days=STALE_DAYS):
                warnings.append(f"Walk line: OpenStreetMap hasn't answered since {fetched.isoformat()} ({error}); "
                                "using that copy.")
    for p in projects:
        p.pop("walk", None)
        lat, lng = p.get("lat"), p.get("lng")
        if saved and isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
            p["walk"] = walk_for(lat, lng, saved)
    return warnings


def write(places):
    """One place per line, so a week's changes are a short diff."""
    os.makedirs(os.path.dirname(PLACES_PATH), exist_ok=True)
    with open(PLACES_PATH, "w", encoding="utf-8") as f:
        f.write('{"fetched": %s,\n "source": "© OpenStreetMap contributors (ODbL)",\n "points": [\n' % json.dumps(places["fetched"]))
        f.write(",\n".join("  " + json.dumps(p, ensure_ascii=False) for p in places["points"]))
        f.write('\n ],\n "parks": [\n')
        f.write(",\n".join("  " + json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in places["parks"]))
        f.write("\n ]}\n")
