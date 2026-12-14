"""What zoning allows on every parcel (issue 298, step 2).

For each city parcel: the zone (from the city's zoning map, by the parcel's
centre), the rules (zoning_rules.py), and the most building those rules
allow, as stacked blocks the capacity page can draw in 3D:

  1. Each lot edge is a front, rear, side or street side: step two metres
     out from its middle; if that lands in another parcel the edge is
     interior (and we note the neighbour's zone), otherwise it faces a street.
  2. Each edge is pushed in by its setback (a half-plane clip, exact for
     convex lots, close for the rest).
  3. Floor by floor, the footprint shrinks where the code says so: the R1/R2
     angled side plane (25 ft, then 2 up for 1 in) and the step-down near
     R1/R2 lots (RMF/RHD, commercial, centres, industrial).
  4. Floor area is the sum of the floors, scaled down if the ground floor
     covers more of the lot than the coverage limit allows.
  5. Homes: residential floor area x efficiency / a large and a small unit.

Standard library only. The pure functions are tested in tests/test_capacity.py;
run() fetches the city's data and writes it as map tiles for the capacity
page: data/capacity/index.json (date, totals, tile list) and one small file
per zoom-15 tile, data/capacity/<x>-<y>.json, holding the parcels whose centre
falls in it. Rings are packed as whole millionths of a degree, measured from
the tile's top-left corner, each point a step from the last (see pack_ring).
A monthly workflow (.github/workflows/capacity.yml) runs it and commits the tiles.

    python3 capacity.py                         # the whole city
    python3 capacity.py -117.394 47.645 -117.386 47.649   # one area (lng/lat box)
"""
import json
import math
import os
import re
import sys
import time

import lot_site
import zoning_rules

FT = 0.3048                     # metres per foot
SQFT = 1 / (FT * FT)            # square feet per square metre
LAT0 = 47.66
M_LAT = 111194.9
M_LNG = M_LAT * math.cos(math.radians(LAT0))

COUNTY = "https://gismo.spokanecounty.org/arcgis/rest/services"
CITY = "https://services.spokanegis.org/arcgis/rest/services"
SOURCES = {
    "parcels": f"{COUNTY}/Assessor/Parcels/MapServer/0",
    "land": f"{COUNTY}/Assessor/SCOUTSimple/MapServer/0",   # assessed land value and use (the Atlas pro forma, issue 314)
    "sales": f"{COUNTY}/SCOUT/PropertyLookup/MapServer/0",   # the last sale (issue 320, step F)
    "buildings": f"{COUNTY}/ThirdPartySDE/BuildingFootprints/MapServer/0",
    "schools": f"{COUNTY}/OpenData/Boundary/MapServer/6",   # school districts: a parcel's property tax rate (charges.py, issue 324)
    "zoning": f"{CITY}/PublicData/Planning_WM_Dynamic/MapServer/33",
    "overlays": f"{CITY}/PublicData/Planning_WM_Dynamic/MapServer/32",
    "bonusTransit": f"{CITY}/PublicData/Planning_WM_Dynamic/MapServer/44",
    "bonusCenters": f"{CITY}/PublicData/Planning_WM_Dynamic/MapServer/47",
}
OUT = os.path.join("data", "capacity")
Z = 15                          # tile zoom: about 0.7 x 0.5 miles in Spokane
SKIP_LARGE_R_SQM = 8094         # 2 acres: R lots this big are schools, parks and campuses; density caps apply


# ---- plane geometry (metres) ---------------------------------------------------

def to_m(lng, lat):
    return (lng * M_LNG, lat * M_LAT)


def to_deg(x, y):
    return (round(x / M_LNG, 7), round(y / M_LAT, 7))


def area(ring):
    """Signed area (counter-clockwise positive), ring not closed."""
    if not ring:
        return 0.0
    ox, oy = ring[0]                  # measured from the first point: city-scale metres lose precision
    s = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i][0] - ox, ring[i][1] - oy
        x2, y2 = ring[(i + 1) % len(ring)][0] - ox, ring[(i + 1) % len(ring)][1] - oy
        s += x1 * y2 - x2 * y1
    return s / 2


def ccw(ring):
    ring = [tuple(p) for p in ring]
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring = ring[:-1]
    return ring if area(ring) >= 0 else ring[::-1]


def centroid(ring):
    a = area(ring)
    if abs(a) < 1e-9:
        return (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
    ox, oy = ring[0]
    cx = cy = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i][0] - ox, ring[i][1] - oy
        x2, y2 = ring[(i + 1) % len(ring)][0] - ox, ring[(i + 1) % len(ring)][1] - oy
        f = x1 * y2 - x2 * y1
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    return (ox + cx / (6 * a), oy + cy / (6 * a))


def inside(pt, ring):
    x, y = pt
    c = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def in_polygon(pt, rings):
    """rings: outer ring then holes."""
    return bool(rings) and inside(pt, rings[0]) and not any(inside(pt, h) for h in rings[1:])


def clip(ring, a, n, d):
    """Keep the part of ring where (q - a) . n >= d (n a unit normal)."""
    out = []
    f = [(q[0] - a[0]) * n[0] + (q[1] - a[1]) * n[1] - d for q in ring]
    for i in range(len(ring)):
        p, q, fp, fq = ring[i], ring[(i + 1) % len(ring)], f[i], f[(i + 1) % len(ring)]
        if fp >= 0:
            out.append(p)
        if (fp >= 0) != (fq >= 0):
            t = fp / (fp - fq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out if len(out) >= 3 and area(out) > 0.01 else []


def bbox(ring):
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return (min(xs), min(ys), max(xs), max(ys))


class Grid:
    """Bucket items by bounding box, for 'what's near here'."""
    def __init__(self, cell=100.0):
        self.cell, self.cells = cell, {}

    def _keys(self, b):
        c = self.cell
        for i in range(int(math.floor(b[0] / c)), int(math.floor(b[2] / c)) + 1):
            for j in range(int(math.floor(b[1] / c)), int(math.floor(b[3] / c)) + 1):
                yield (i, j)

    def add(self, b, item):
        for k in self._keys(b):
            self.cells.setdefault(k, []).append(item)

    def near(self, b, pad=0.0):
        seen, out = set(), []
        for k in self._keys((b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)):
            for it in self.cells.get(k, ()):
                if id(it) not in seen:
                    seen.add(id(it))
                    out.append(it)
        return out


# ---- one lot ------------------------------------------------------------------

def edges(lot, grid):
    """Lot edges with their inward normal, length, and what's on the other side."""
    ring = lot["ring"]
    out = []
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 0.3:
            continue
        nin = (-dy / L, dx / L)                       # inward for a counter-clockwise ring
        probe = ((a[0] + b[0]) / 2 - nin[0] * 2, (a[1] + b[1]) / 2 - nin[1] * 2)
        other = next((o for o in grid.near((probe[0], probe[1], probe[0], probe[1]))
                      if o is not lot and inside(probe, o["ring"])), None)
        out.append({"a": a, "b": b, "len": L, "nin": nin, "street": other is None,
                    "zone": other and other["zone"]})
    if not out:
        return out
    streets = sorted((e for e in out if e["street"] and e["len"] > 3), key=lambda e: e["len"])
    front = streets[0] if streets else min(out, key=lambda e: e["len"])
    rear, best = None, 1.0
    for e in out:
        dot = e["nin"][0] * front["nin"][0] + e["nin"][1] * front["nin"][1]
        if e is not front and not e["street"] and dot < best:
            best, rear = dot, e
    for e in out:
        e["kind"] = "front" if e is front else "rear" if e is rear else "streetSide" if e["street"] else "side"
    return out


def setback_ft(edge, rules, narrow):
    s = rules.get("setbacks", {})
    kind = edge["kind"]
    ft = s.get("sideNarrow" if kind == "side" and narrow and "sideNarrow" in s else kind, 0) or 0
    z = (edge["zone"] or "")
    if not edge["street"]:
        if z in ("R1", "R2") and "nextToR1R2" in s:
            ft = max(ft, s["nextToR1R2"])
        if z in ("RA", "R1", "R2", "RMF", "RHD") and "nextToR" in s:
            ft = max(ft, s["nextToR"])
        if z in ("RMF", "RHD") and "nextToRMF" in s:
            ft = max(ft, s["nextToRMF"])
    return ft


def floor_tops(rules, data, cap_floors=None):
    """Top of each floor, in feet."""
    h = rules.get("heightFt")
    story, ground = data["storyFt"], data["groundStoryFt"] if rules.get("mixedUse") else data["storyFt"]
    if h is None:
        n = cap_floors or rules.get("baseStories") or 12
        return [ground + story * k for k in range(n)]
    tops, top = [], ground
    while top <= h + 1e-6:
        tops.append(top)
        top += story
    return tops


def transition_edges(lot, grid, rules):
    """Edges of nearby R1/R2 (or RA) lots that face this lot, for the step-down."""
    t = rules.get("transition")
    if not t:
        return []
    reach = t["withinFt"] * FT
    b = bbox(lot["ring"])
    cx, cy = centroid(lot["ring"])
    out = []
    for o in grid.near(b, reach):
        if o is lot or o["zone"] not in t["fromZones"]:
            continue
        r = o["ring"]
        for i in range(len(r)):
            a, c = r[i], r[(i + 1) % len(r)]
            dx, dy = c[0] - a[0], c[1] - a[1]
            L = math.hypot(dx, dy)
            if L < 1:
                continue
            nout = (dy / L, -dx / L)                  # outward for a counter-clockwise ring
            if (cx - a[0]) * nout[0] + (cy - a[1]) * nout[1] > 0:   # this lot is on its outer side
                out.append((a, nout))
    return out


def envelope(lot, grid, rules, data, bonus=False):
    """The most building the rules allow on one lot. lot: {"ring": metres, ccw; "zone"}."""
    flags = list(rules.get("flags", []))
    lot_sqm = area(lot["ring"])
    E = edges(lot, grid)
    if not E:
        return None
    front = next(e for e in E if e["kind"] == "front")
    narrow = front["len"] / FT <= rules.get("narrowLotFt", 0) + 0.5
    base = list(lot["ring"])
    for e in E:
        e["setback"] = setback_ft(e, rules, narrow) * FT
        if e["setback"] > 0:
            base = clip(base, e["a"], e["nin"], e["setback"])
            if not base:
                return {"flags": flags + ["setbacks leave no room to build"], "blocks": [], "floorAreaSqFt": 0,
                        "floors": 0, "lotSqFt": round(lot_sqm * SQFT)}
    plane, trans = rules.get("anglePlane"), rules.get("transition")
    t_edges = transition_edges(lot, grid, rules)
    tops = floor_tops(rules, data)
    if rules.get("heightFt") is None:
        flags.append(f"no height limit; drawn at {len(tops)} floors")
    floors, stepped_in, stepped_down = [], False, False
    for top in tops:
        ring = base
        if plane and top > plane["startFt"]:
            extra = (top - plane["startFt"]) * plane["run"] / plane["rise"] * FT
            for e in E:
                if e["kind"] == "side" and ring:
                    ring = clip(ring, e["a"], e["nin"], e["setback"] + extra)
                    stepped_in = True
        if trans and t_edges and top > trans["startFt"]:
            need = (top - trans["startFt"]) * trans["run"] / trans["rise"] * FT
            before = area(ring)
            for a, nout in t_edges:
                if ring:
                    ring = clip(ring, a, nout, need)
            stepped_down = stepped_down or not ring or area(ring) < before - 0.05
        if not ring:
            break
        floors.append((top, ring))
    if not floors:
        return {"flags": flags + ["no full floor fits"], "blocks": [], "floorAreaSqFt": 0, "floors": 0,
                "lotSqFt": round(lot_sqm * SQFT)}
    ground_sqm = area(floors[0][1])
    cover = rules.get("coverageBonus") if bonus and rules.get("coverageBonus") else rules.get("coverage", 1)
    scale = min(1.0, cover * lot_sqm / ground_sqm) if ground_sqm else 0
    total_sqm = sum(area(r) for _, r in floors) * scale
    res_sqm = total_sqm - (area(floors[0][1]) * scale if rules.get("mixedUse") and len(floors) > 1 else 0)
    h = data["homes"]
    homes = None
    if rules.get("homes") == "limited":
        flags.append("homes allowed only in limited cases (near the river, caretakers)")
    else:
        net = res_sqm * SQFT * h["efficiency"]
        homes = [int(net // h["largeUnitSqFt"]), int(net // h["smallUnitSqFt"])]
    # Merge floors with the same footprint into blocks to draw.
    blocks, bottom = [], 0.0
    for i, (top, ring) in enumerate(floors):
        nxt = floors[i + 1][1] if i + 1 < len(floors) else None
        if nxt is None or abs(area(nxt) - area(ring)) > 0.05:
            blocks.append({"ring": ring, "base": round(bottom * FT, 2), "top": round(top * FT, 2)})
            bottom = top
    if scale < 0.999:
        flags.append(f"coverage limit: {round(cover * 100)}% of the lot")
    return {
        "lotSqFt": round(lot_sqm * SQFT),
        "footprintSqFt": round(ground_sqm * scale * SQFT),
        "floors": len(floors),
        "heightFt": floors[-1][0],
        "floorAreaSqFt": round(total_sqm * SQFT),
        "homes": homes,
        "coverMax": round(min(1.0, cover), 2),
        "setbacksFt": {k: max(round(e["setback"] / FT) for e in E if e["kind"] == k)
                       for k in ("front", "side", "streetSide", "rear") if any(e["kind"] == k for e in E)},
        "stepIn": stepped_in,
        "stepDown": stepped_down,
        "bonus": bool(bonus and rules.get("coverageBonus")),
        "blocks": blocks,
        "flags": flags,
    }


# ---- the city -----------------------------------------------------------------

def zone_at(pt, zones, grid):
    for z in grid.near((pt[0], pt[1], pt[0], pt[1])):
        if in_polygon(pt, z["rings"]):
            return z
    return None


def polys(geom):
    """GeoJSON polygon or multipolygon -> list of [outer, holes...] in metres, ccw outers."""
    if not geom:
        return []
    parts = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"] if geom["type"] == "MultiPolygon" else []
    return [[[to_m(*p[:2]) for p in r] for r in part] for part in parts]


def compute(parcels, zones, buildings=(), bonus_areas=(), data=None, site=None):
    """parcels: [{"id", "addr", "ring": metres}], zones: [{"label", "center", "rings"}],
    buildings: [ring metres] or [{"ring": metres, "h": height in metres or None}] (lidar_heights.py),
    bonus_areas: [[outer, holes...]]. Returns one record per parcel."""
    data = data or zoning_rules.load()
    zgrid = Grid(400)
    for z in zones:
        zgrid.add(bbox(z["rings"][0]), z)
    pgrid = Grid(100)
    lots = []
    for p in parcels:
        ring = ccw(p["ring"])
        if len(ring) < 3 or area(ring) < 1:
            continue
        c = centroid(ring)
        z = zone_at(c, zones, zgrid)
        lot = {"id": p["id"], "addr": p.get("addr", ""), "ring": ring, "c": c, "land": p.get("land"), "use": p.get("use"), "sale": p.get("sale"), "sd": p.get("sd"),
               "zone": z and zoning_rules.parse(z["label"])[0], "label": z and z["label"], "center": z and z.get("center")}
        split = z and any((zz := zone_at(v, zones, zgrid)) and zz["label"] != z["label"] for v in ring[::max(1, len(ring) // 6)])
        lot["split"] = bool(split)
        lots.append(lot)
        pgrid.add(bbox(ring), lot)
    bgrid = Grid(100)
    for b in buildings:
        h = b.get("h") if isinstance(b, dict) else None
        b = ccw(b["ring"] if isinstance(b, dict) else b)
        if len(b) >= 3:
            bgrid.add(bbox(b), (centroid(b), area(b), h))
    agrid = Grid(800)
    for a in bonus_areas:
        agrid.add(bbox(a[0]), a)
    out = []
    for lot in lots:
        rec = {"id": lot["id"], "addr": lot["addr"], "label": lot["label"], "landValue": lot.get("land"), "sd": lot.get("sd")}
        here = [(a, h) for c, a, h in bgrid.near(bbox(lot["ring"])) if inside(c, lot["ring"])]
        today = sum(a for a, _ in here)
        tall = max((h for _, h in here if h), default=None)
        if tall:
            rec["tallTodayFt"] = round(tall / FT)
        rec["coverToday"] = round(min(1.0, today / area(lot["ring"])), 3)
        rec.update(building_now(lot.get("use"), here, lot.get("sale")))
        rules = lot["label"] and zoning_rules.resolve(lot["label"], lot["center"], data)
        if rules:
            rec.update(zoneName=rules.get("name"), limitFt=rules.get("heightFt"), cite=(rules.get("cite") or {}).get("all"))
        if not rules or not rules.get("modeled", True):
            rec["skip"] = "outside the city's zoning" if not lot["label"] else rules and rules.get("why") or "zone not modeled"
        elif lot["zone"] in ("RA", "R1", "R2") and area(lot["ring"]) > SKIP_LARGE_R_SQM:
            rec["skip"] = "over 2 acres: a school, park or campus, where density limits apply"
        else:
            bonus = any(in_polygon(lot["c"], a) for a in agrid.near((lot["c"][0], lot["c"][1]) * 2))
            env = envelope(lot, pgrid, rules, data, bonus)
            if env is None:
                rec["skip"] = "odd lot shape"
            else:
                if lot["split"]:
                    env["flags"].append("lot is split between two zones; used the zone at its centre")
                rec.update(env)
                if site:   # sidewalk gaps, mains, flood zone (issue 336, step 5b)
                    rec.update(lot_site.measure(edges(lot, pgrid), lot["c"], site, in_polygon))
                rec["blocks"] = [{"ring": [to_deg(*p) for p in b["ring"]], "base": b["base"], "top": b["top"]} for b in env["blocks"]]
        rec["ring"] = [to_deg(*p) for p in lot["ring"]]
        out.append(rec)
    return out


PAUSE_S = 0.5                   # between requests, to go easy on the county's server
WAITS_S = (30, 60, 120, 300)    # when a server is down: wait and try again, then give up


def _fetch_layer(url, box, fields, sleep=time.sleep):
    """Every feature of a layer in a lng/lat box. A server that answers with an
    error page (the county's said "Could not access any server machines" for a
    while on Dec. 10, 2026) gets a few more tries, minutes apart."""
    import layers  # the build's fetcher (paging, retries on network errors)
    for wait in WAITS_S + (None,):
        sleep(PAUSE_S)
        try:
            return layers.arcgis_features(url, fields=fields, extra={
                "geometry": ",".join(map(str, box)), "geometryType": "esriGeometryEnvelope", "inSR": "4326",
                "spatialRel": "esriSpatialRelIntersects"})
        except (RuntimeError, ValueError) as error:   # ValueError: an HTML error page, not JSON
            if wait is None:
                raise RuntimeError(f"{url.split('/services/')[-1]} kept failing: {str(error)[:200]}") from None
            print(f"capacity: {url.split('/services/')[-1]} failed ({str(error)[:80]}); trying again in {wait} s", flush=True)
            sleep(wait)


HEIGHTS = os.path.join("data", "building-heights.json")


def building_key(ring):
    """A building's id across runs: its centre in whole millionths of a degree
    (the county's outlines carry no lasting id). ring: metres."""
    lng, lat = to_deg(*centroid(ccw(ring)))
    return f"{round(lng * 1e6)},{round(lat * 1e6)}"


def load_heights(path=HEIGHTS):
    """{building_key: height in metres} from lidar_heights.py, or {} before it has run."""
    try:
        with open(path) as h:
            return {k: v / 10 for k, v in json.load(h)["heights"].items()}
    except (OSError, ValueError, KeyError):
        return {}


def fetch_buildings(box, step=0.02):
    """The county's building outlines in a lng/lat box, each once: [ring metres]."""
    out, seen = [], set()
    x = box[0]
    while x < box[2]:
        y = box[1]
        while y < box[3]:
            tile = (x, y, min(x + step, box[2]), min(y + step, box[3]))
            for f in _fetch_layer(SOURCES["buildings"], tile, "OBJECTID"):
                oid = (f.get("properties") or {}).get("OBJECTID")
                if oid in seen:
                    continue
                seen.add(oid)
                for part in polys(f.get("geometry")):
                    out.append(part[0])
            y += step
        x += step
    return out


def fetch_land(box, step=0.02, get=None, use=None):
    """{parcel id: assessed land value} from the county's SCOUT layer, for the
    Atlas pro forma's land price; use, if given, is filled with {parcel id: the
    assessor's use, "Single Unit" and so on}. An extra: one failed request ends
    it, and the tiles go out without land values rather than not at all."""
    import layers
    get = get or layers.arcgis_features
    out = {}
    x = box[0]
    try:
        while x < box[2]:
            y = box[1]
            while y < box[3]:
                tile = (x, y, min(x + step, box[2]), min(y + step, box[3]))
                time.sleep(PAUSE_S)
                for f in get(SOURCES["land"], fields="PID_NUM,land_value,prop_use_desc", extra={
                        "geometry": ",".join(map(str, tile)), "geometryType": "esriGeometryEnvelope", "inSR": "4326",
                        "spatialRel": "esriSpatialRelIntersects", "returnGeometry": "false"}):
                    pr = f.get("properties") or {}
                    v = pr.get("land_value")
                    if pr.get("PID_NUM") and isinstance(v, (int, float)) and v > 0:
                        out[pr["PID_NUM"]] = int(v)
                    if use is not None and pr.get("PID_NUM") and (pr.get("prop_use_desc") or "").strip():
                        use[pr["PID_NUM"]] = pr["prop_use_desc"].strip()
                y += step
            x += step
    except Exception as error:  # noqa: BLE001
        print(f"capacity: land values skipped ({str(error)[:120]})", flush=True)
        return {}
    return out


def fetch_sales(box, step=0.02, get=None):
    """{parcel id: {"price", "year"}}: each parcel's last real sale (no quitclaims or
    sales under $1,000; parcel_facts decides), for the price of a lot with a
    building on it (issue 320, step F). An extra, like fetch_land."""
    import layers
    import parcel_facts
    get = get or layers.arcgis_features
    out = {}
    x = box[0]
    try:
        while x < box[2]:
            y = box[1]
            while y < box[3]:
                tile = (x, y, min(x + step, box[2]), min(y + step, box[3]))
                time.sleep(PAUSE_S)
                for f in get(SOURCES["sales"], fields="PID_NUM,document_date,gross_sale_price,transfer_type", extra={
                        "geometry": ",".join(map(str, tile)), "geometryType": "esriGeometryEnvelope", "inSR": "4326",
                        "spatialRel": "esriSpatialRelIntersects", "returnGeometry": "false"}):
                    pr = f.get("properties") or {}
                    date = parcel_facts.epoch_date(pr.get("document_date"))
                    sale = {"price": pr.get("gross_sale_price"), "deed": pr.get("transfer_type")}
                    if pr.get("PID_NUM") and date and parcel_facts.real_sale(sale):
                        old = out.get(pr["PID_NUM"])
                        if not old or date > old["date"]:
                            out[pr["PID_NUM"]] = {"price": int(sale["price"]), "year": int(date[:4]), "date": date}
                y += step
            x += step
    except Exception as error:  # noqa: BLE001
        print(f"capacity: sales skipped ({str(error)[:120]})", flush=True)
        return {}
    return out


def school_district(name):
    """"Spokane #81" -> "81", the number the county's levy names use (SD081)."""
    m = re.search(r"#\s*(\d+)", name or "")
    return str(int(m.group(1))) if m else None


def school_districts(parcels, box, fetch=None):
    """Each parcel's school district ("sd"), by its centre: in Spokane a parcel's tax code area, and so its
    property tax rate, follows the school district (charges.py, issue 324). An extra, like fetch_land."""
    try:
        areas = [(school_district((f.get("properties") or {}).get("DISTRCTNAME")), part)
                 for f in (fetch or _fetch_layer)(SOURCES["schools"], box, "DISTRCTNAME") for part in polys(f.get("geometry"))]
    except Exception as error:  # noqa: BLE001
        print(f"capacity: school districts skipped ({str(error)[:120]})", flush=True)
        return
    for p in parcels:
        c = centroid(p["ring"])
        p["sd"] = next((sd for sd, rings in areas if sd and in_polygon(c, rings)), None)


def building_now(use, here, sale):
    """What stands on a lot, for the pro forma (issue 320, step F): floor area from
    the footprints and their lidar heights (about 3.3 m a floor), homes from the
    assessor's use, and the last sale. {} for vacant land."""
    if not here or (use and "vacant" in use.lower()):
        return {}
    sqft = sum(a * max(1, round((h or 3.3) / 3.3)) for a, h in here) * SQFT
    if sqft < 200:
        return {}
    u = (use or "").lower()
    homes = 1 if "single" in u else min(4, max(2, round(sqft / 900))) if "two-to-four" in u else max(5, round(sqft / 850)) if "five" in u or "multi" in u else 0
    out = {"bldgSqFt": round(sqft, -1), "bldgHomes": homes, "bldgUse": use}
    if sale:
        out.update(salePrice=sale["price"], saleYear=sale["year"])
    return out


def run(box=(-117.53, 47.58, -117.30, 47.76), step=0.02):
    """Fetch, compute and write the tiles for a lng/lat box, fetching in pieces
    small enough for the servers' paging."""
    parcels, seen = [], set()
    x = box[0]
    while x < box[2]:
        y = box[1]
        while y < box[3]:
            tile = (x, y, min(x + step, box[2]), min(y + step, box[3]))
            for f in _fetch_layer(SOURCES["parcels"], tile, "PID_NUM,site_address"):
                pid = (f.get("properties") or {}).get("PID_NUM")
                if pid in seen or not f.get("geometry"):
                    continue
                seen.add(pid)
                for part in polys(f["geometry"]):
                    parcels.append({"id": pid, "addr": (f["properties"].get("site_address") or "").strip(), "ring": part[0]})
                    break
            y += step
        x += step
    use = {}
    land = fetch_land(box, step, use=use)
    sales = fetch_sales(box, step)
    for p in parcels:
        p["land"] = land.get(p["id"])
        p["use"], p["sale"] = use.get(p["id"]), sales.get(p["id"])
    print(f"capacity: {len(land)} land values, {len(sales)} sales", flush=True)
    school_districts(parcels, box)
    zones = []
    for f in _fetch_layer(SOURCES["zoning"], box, "ZoneLabel,Center"):
        pr = f.get("properties") or {}
        for part in polys(f.get("geometry")):
            zones.append({"label": (pr.get("ZoneLabel") or "").strip(), "center": (pr.get("Center") or "").strip(), "rings": part})
    bonus = [part for key in ("bonusTransit", "bonusCenters")
             for f in _fetch_layer(SOURCES[key], box, "OBJECTID") for part in polys(f.get("geometry"))]
    heights = load_heights()
    buildings = [{"ring": r, "h": heights.get(building_key(r))} for r in fetch_buildings(box, step)]
    site = lot_site.index(_fetch_layer, box, to_m, polys)
    recs = compute(parcels, zones, buildings, bonus, site=site)
    modeled = [(r, ring, centroid(ring)) for r in recs if "floorAreaSqFt" in r for ring in [[to_m(*p) for p in r["ring"]]]]
    lot_site.ground(modeled, to_deg, inside)
    index = write_tiles(recs, OUT, box, buildings)
    t = index["totals"]
    print(f"capacity: {t['parcels']} city parcels, {t['modeled']} modeled, {t['floorAreaSqFt']:,} sq ft allowed, "
          f"{len(index['tiles'])} tiles -> {OUT}/")
    return recs


# ---- tiles for the page -------------------------------------------------------

def tile_of(lng, lat, z=Z):
    """The web-map tile (x, y) holding a point."""
    n = 2 ** z
    return (int((lng + 180) / 360 * n),
            int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n))


def tile_corner(x, y, z=Z):
    """A tile's top-left corner, lng/lat."""
    n = 2 ** z
    return x / n * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))


def pack_ring(ring, corner):
    """lng/lat ring -> [dx, dy, dx, dy, ...] in millionths of a degree (about 10 cm):
    the first point from the tile's top-left corner (x east, y south), each
    next one from the point before. The closing point is dropped."""
    if len(ring) > 1 and tuple(ring[0]) == tuple(ring[-1]):
        ring = ring[:-1]
    out, px, py = [], 0, 0
    for lng, lat in ring:
        x, y = round((lng - corner[0]) * 1e6), round((corner[1] - lat) * 1e6)
        out += [x - px, y - py]
        px, py = x, y
    return out


def unpack_ring(flat, corner):
    """The reverse of pack_ring (the page does the same in JavaScript)."""
    ring, x, y = [], 0, 0
    for i in range(0, len(flat), 2):
        x, y = x + flat[i], y + flat[i + 1]
        ring.append((corner[0] + x / 1e6, corner[1] - y / 1e6))
    return ring


KEEP = ("id", "addr", "label", "zoneName", "skip", "lotSqFt", "landValue", "footprintSqFt", "floors", "heightFt", "limitFt",
        "floorAreaSqFt", "homes", "coverMax", "coverToday", "tallTodayFt", "bonus", "setbacksFt", "stepIn", "stepDown", "cite", "flags",
        "bldgSqFt", "bldgHomes", "bldgUse", "salePrice", "saleYear",   # the building there now (issue 320, step F)
        "sidewalkGapFt", "waterMainFt", "sewerMainFt", "flood", "groundFallFt",   # getting the lot ready (issue 336, step 5b)
        "sd")   # school district, for the property tax rate (issue 324, step 3)

ZERO_OK = ("sidewalkGapFt", "groundFallFt")   # a measured zero is news: no sidewalk gap, flat ground


def pack(rec, corner):
    """One parcel for a tile: empty fields left out, rings packed, block heights in metres."""
    out = {k: rec[k] for k in KEEP if rec.get(k) is not None and (rec.get(k) not in ("", [], False) or k in ZERO_OK and rec.get(k) is not False)}
    out["ring"] = pack_ring(rec["ring"], corner)
    if rec.get("blocks"):
        out["blocks"] = [[round(b["base"], 1), round(b["top"], 1), pack_ring(b["ring"], corner)] for b in rec["blocks"]]
    return out


def write_tiles(recs, folder=OUT, box=None, buildings=()):
    """Write each city parcel into the tile holding its centre, plus index.json;
    old tiles that are now empty are removed. Parcels outside the city's zoning
    are left out. buildings ([{"ring": metres, "h": metres or None}]): today's
    buildings, saved with the tiles that have parcels as "today": [[height in
    decimetres, 0 if unknown, packed ring], ...]. Returns the index."""
    tiles = {}
    for r in recs:
        if not r.get("label"):
            continue
        c = to_deg(*centroid([to_m(*p) for p in r["ring"]]))
        tiles.setdefault(tile_of(*c), []).append(r)
    today = {}
    for b in buildings:
        ring = ccw(b["ring"])
        if len(ring) < 3:
            continue
        t = tile_of(*to_deg(*centroid(ring)))
        if t in tiles:
            today.setdefault(t, []).append((round((b.get("h") or 0) * 10), [to_deg(*p) for p in ring]))
    os.makedirs(folder, exist_ok=True)
    keep = set()
    for (x, y), rs in sorted(tiles.items()):
        name = f"{x}-{y}.json"
        keep.add(name)
        corner = tile_corner(x, y)
        with open(os.path.join(folder, name), "w") as h:
            tile = {"z": Z, "x": x, "y": y, "parcels": [pack(r, corner) for r in sorted(rs, key=lambda r: str(r["id"]))]}
            if today.get((x, y)):
                tile["today"] = [[dm, pack_ring(ring, corner)] for dm, ring in sorted(today[(x, y)], key=lambda b: b[1][0])]
            json.dump(tile, h, separators=(",", ":"))
    for f in os.listdir(folder):
        if f.endswith(".json") and f != "index.json" and f not in keep:
            os.remove(os.path.join(folder, f))
    city = [r for t in tiles.values() for r in t]
    done = [r for r in city if "floorAreaSqFt" in r]
    index = {
        "checked": zoning_rules.load()["checked"],
        "built": __import__("datetime").date.today().isoformat(),
        "z": Z,
        "box": list(box) if box else None,
        "totals": {
            "parcels": len(city),
            "modeled": len(done),
            "floorAreaSqFt": sum(r["floorAreaSqFt"] for r in done),
            "homes": [sum(r["homes"][i] for r in done if r.get("homes")) for i in (0, 1)],
        },
        "tiles": [[x, y, len(rs)] for (x, y), rs in sorted(tiles.items())],
    }
    if today:
        index["today"] = {"buildings": sum(len(v) for v in today.values()),
                          "withHeight": sum(1 for v in today.values() for dm, _ in v if dm)}
    with open(os.path.join(folder, "index.json"), "w") as h:
        json.dump(index, h, separators=(",", ":"))
    return index


if __name__ == "__main__":
    args = [float(a) for a in sys.argv[1:5]]
    run(tuple(args)) if len(args) == 4 else run()
