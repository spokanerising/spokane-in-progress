#!/usr/bin/env python3
"""
Plats: the city's preliminary and final plat map layers (issue #72).

The city publishes every short plat, long plat, unit-lot subdivision and PUD as
a polygon with its lot count and housing units:

  BDS/Accela_WM_Dynamic/MapServer/39  Preliminary Plat  (PlatName, PlatType,
                                       NumLots, SF_Units, MF_Units, LastUpdate)
  BDS/Accela_WM_Dynamic/MapServer/40  Final Plat        (the same, plus FinalDate
                                       and AuditorDocID)

Plats show up before a building permit, so they're where townhomes and
duplexes appear first. This module:

  1. reads both layers into data/plats.json (kept, like city-records.json, so a
     plat survives the city dropping it and a build works when the server is
     down) and pairs each preliminary plat with its final plat;
  2. tags city permit records that fall inside a plat, so build.py can group a
     unit-lot subdivision's per-lot permits into one project;
  3. adds a "Plat" line (and units, when blank) to projects inside a plat;
  4. publishes a Pre-Application project for a live housing plat that no
     project covers yet.

Only plats with 2+ units per building count. Single-family subdivisions, lot
splits and cottage clusters never become projects on their own: a plat named
"unit lot", "cottage" or "pocket" can be detached houses, so it only groups
permits (which must themselves be duplex/townhouse permits to be housing).

Standard library only, like build.py.
"""

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

SERVICE = "https://services.spokanegis.org/arcgis/rest/services/BDS/Accela_WM_Dynamic/MapServer/{layer}/query"
LAYERS = {"preliminary": 39, "final": 40}
PARCELS = "https://gismo.spokanecounty.org/arcgis/rest/services/Assessor/Parcels/MapServer/0/query"
CACHE_PATH = os.path.join("data", "plats.json")
AGENT = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}

PRELIM_YEARS = 3       # a preliminary plat updated this recently is live
FINAL_YEARS = 2        # a final plat recorded this recently is live
MAX_GROUP_LOTS = 60    # bigger plats never group permits (a whole neighborhood)

# Names that say 2+ units per building.
ATTACHED = re.compile(
    r"town ?(?:home|house)s?|row ?house|\b(?:du|tri|four|quad|five|six|eight|\d+[- ]?)[- ]?plex(?:es)?\b"
    r"|apartment|multi[- ]?family|\bcondo(?:minium)?s?\b|attached",
    re.I,
)
# Names that may be attached or may be detached houses: group only.
LOOSE = re.compile(r"unit[- ]lot|cottage|pocket", re.I)
TYPE_LABEL = {"SP": "short plat", "LP": "long plat", "PUD": "planned unit development",
              "BSP": "binding site plan", "BSPA": "binding site plan", "MHP": "manufactured home park"}

# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------

SUFFIX = re.compile(
    r"\b(?:preliminary|prelim\.?|final|city|short|long|plat|subdivision|unit[- ]lot|pud|"
    r"planned unit development|binding site plan|bsp|alteration|replat|addition|phase\s*\w+|"
    r"the|of|and|&)\b",
    re.I,
)


def stem(name):
    """'Spofford Duplexes Preliminary Short Plat' -> 'spofford duplexes'."""
    text = re.sub(r"[^\w\s&]", " ", name or "")
    text = SUFFIX.sub(" ", text)
    return " ".join(text.lower().split())


SMALL = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "the", "to"}


def title(text):
    """'Sun on summit Townhomes' -> 'Sun on Summit Townhomes'; 'THE VISTAS AT
    BEACON HILL' -> 'The Vistas at Beacon Hill'. Mixed-case words are kept."""
    words = text.split()
    out = []
    for i, w in enumerate(words):
        low = w.lower()
        if i and low in SMALL:
            out.append(low)
        elif w.islower() or w.isupper() and len(w) > 2 and not re.match(r"^\d", w):
            out.append(w[:1].upper() + w[1:].lower())
        else:
            out.append(w)
    return " ".join(out)


def display_name(name):
    """The plat's name without the paperwork: 'Thor Townhomes Preliminary Short
    Plat' -> 'Thor Townhomes'. 'Unit Lot Subdivision' stays, it says what it is."""
    text = re.sub(r"\s*\b(?:preliminary|final|city)\b", "", name or "", flags=re.I)
    text = re.sub(r"\s*\b(?:short|long)\s+plat\b|\s*\bplat\b|\s*/?\s*\bPUD\b", "", text, flags=re.I)
    text = re.sub(r"\s*\bunit[- ]lot\s+subdivision\b", " Unit Lot Subdivision", text, flags=re.I)
    return title(" ".join(text.split()).strip(" -/")) or (name or "").strip()


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:60]


# ---------------------------------------------------------------------------
# Geometry (lng/lat rings, even-odd across all rings so holes work)
# ---------------------------------------------------------------------------

def inside(lng, lat, rings):
    hit = False
    for ring in rings or []:
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i][0], ring[i][1]
            xj, yj = ring[j][0], ring[j][1]
            if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
                hit = not hit
            j = i
    return hit


def interior_point(rings):
    """(lat, lng) inside the largest ring: its centroid when that's inside,
    otherwise the middle of the widest horizontal run through it."""
    if not rings:
        return None

    def area(ring):
        return sum(ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1] for i in range(len(ring) - 1)) / 2

    ring = max(rings, key=lambda r: abs(area(r)))
    a = area(ring)
    if a:
        cx = sum((ring[i][0] + ring[i + 1][0]) * (ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1])
                 for i in range(len(ring) - 1)) / (6 * a)
        cy = sum((ring[i][1] + ring[i + 1][1]) * (ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1])
                 for i in range(len(ring) - 1)) / (6 * a)
        if inside(cx, cy, rings):
            return cy, cx
    ys = sorted(p[1] for p in ring)
    y = (ys[0] + ys[-1]) / 2
    xs = sorted(
        ring[i][0] + (y - ring[i][1]) * (ring[i + 1][0] - ring[i][0]) / ((ring[i + 1][1] - ring[i][1]) or 1e-12)
        for i in range(len(ring) - 1) if (ring[i][1] > y) != (ring[i + 1][1] > y)
    )
    if len(xs) >= 2:
        best = max(range(0, len(xs) - 1, 2), key=lambda k: xs[k + 1] - xs[k])
        return y, (xs[best] + xs[best + 1]) / 2
    return ring[0][1], ring[0][0]


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def _get(url, params, timeout=60):
    request = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers=AGENT)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message", "plat layer error"))
    return payload


def _post(url, params, timeout=90):
    """Like _get, as a form POST: long queries (statistics, big geometry) make
    the city's server answer a GET with a redirect loop."""
    request = urllib.request.Request(url, data=urllib.parse.urlencode(params).encode(),
                                     headers=dict(AGENT, **{"Content-Type": "application/x-www-form-urlencoded"}))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message", "condo layer error"))
    return payload


def _iso(ms):
    if not ms:
        return ""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def query_layer(kind, get=_get):
    features, offset = [], 0
    while True:
        payload = get(SERVICE.format(layer=LAYERS[kind]), {
            "where": "1=1", "outFields": "*", "returnGeometry": "true", "outSR": "4326",
            "orderByFields": "OBJECTID", "resultOffset": str(offset), "resultRecordCount": "1000", "f": "json",
        })
        page = payload.get("features") or []
        features.extend(page)
        if len(page) < 1000 or not payload.get("exceededTransferLimit", len(page) == 1000):
            break
        offset += len(page)
    return [normalise(kind, f) for f in features]


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def normalise(kind, feature):
    a = feature.get("attributes") or {}
    rings = [[[round(x, 6), round(y, 6)] for x, y in ring[:400]]
             for ring in ((feature.get("geometry") or {}).get("rings") or [])]
    name = " ".join((a.get("PlatName") or "").split())
    return {
        "kind": kind,
        "name": name,
        "type": (a.get("PlatType") or "").strip().upper(),
        "lots": _int(a.get("NumLots")),
        "sf": _int(a.get("SF_Units")),
        "mf": _int(a.get("MF_Units")),
        "acres": a.get("PlatAcres"),
        "updated": _iso(a.get("LastUpdate")),
        "finalDate": _iso(a.get("FinalDate")) if kind == "final" else "",
        "auditorDoc": (a.get("AuditorDocID") or "").strip() if kind == "final" else "",
        "rings": rings,
    }


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def save_cache(cache, path=CACHE_PATH):
    """One plat per line, so a day's changes read as a short diff."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    items = sorted(cache.get("plats", {}).items())
    with open(path, "w", encoding="utf-8") as handle:
        handle.write('{"fetchedAt": %s, "plats": {\n' % json.dumps(cache.get("fetchedAt", "")))
        for i, (key, value) in enumerate(items):
            handle.write("%s: %s%s\n" % (json.dumps(key), json.dumps(value, sort_keys=True),
                                          "," if i < len(items) - 1 else ""))
        handle.write("}}\n")


def plat_key(p):
    return f"{p['kind']}:{slug(p['name']) or 'unnamed'}:{p['type'].lower()}"


def fetch(path=CACHE_PATH, get=_get):
    """Today's plats merged into the cache. Returns (sites, warnings)."""
    cache = load_json(path, {"plats": {}})
    plats = cache.get("plats", {})
    warnings = []
    try:
        found = query_layer("preliminary", get) + query_layer("final", get)
        if not found:
            raise RuntimeError("no plats returned")
        seen = set()
        for p in found:
            key = plat_key(p)
            n = 2
            while key in seen:           # two plats with the same name (in OBJECTID order)
                key, n = f"{plat_key(p)}-{n}", n + 1
            seen.add(key)
            old = plats.get(key) or {}
            for kept in ("address", "parcel"):    # county lookups, asked once
                if old.get(kept) and old.get("rings") == p["rings"]:
                    p[kept] = old[kept]
            plats[key] = p
        cache = {"fetchedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), "plats": plats}
        print(f"Read {len(found)} plats from the city's plat map; {len(plats)} on file.")
    except Exception as error:
        warnings.append(f"The city's plat map didn't answer ({error}). Used the copy from "
                        f"{cache.get('fetchedAt') or 'the last good build'}.")
    save_cache(cache, path)
    return sites_from(plats), warnings


# ---------------------------------------------------------------------------
# Sites: a preliminary plat and its final plat(s)
# ---------------------------------------------------------------------------

def sites_from(plats):
    prelims = [dict(p, key=k) for k, p in sorted(plats.items()) if p["kind"] == "preliminary"]
    finals = [dict(p, key=k) for k, p in sorted(plats.items()) if p["kind"] == "final"]
    sites = [{"preliminary": p, "finals": []} for p in prelims]
    for f in finals:
        point = interior_point(f["rings"])
        home = None
        for s in sites:
            p = s["preliminary"]
            if p is None:
                continue                 # a final plat with no preliminary of its own
            if stem(p["name"]) and stem(p["name"]) == stem(f["name"]):
                home = s
                break
        if home is None and point:
            for s in sites:
                if s["preliminary"] and inside(point[1], point[0], s["preliminary"]["rings"]):
                    home = s
                    break
        if home is None:
            sites.append({"preliminary": None, "finals": [f]})
        else:
            home["finals"].append(f)
    out = []
    for s in sites:
        main = s["preliminary"] or s["finals"][0]
        finals = sorted(s["finals"], key=lambda f: f["finalDate"])
        sf = max([main["sf"]] + [f["sf"] for f in finals])
        mf = max([main["mf"]] + [f["mf"] for f in finals])
        lots = max([main["lots"]] + [f["lots"] for f in finals])
        rings = (s["preliminary"] or {}).get("rings") or [r for f in finals for r in f["rings"]]
        out.append({
            "key": main["key"],
            "name": main["name"],
            "displayName": display_name(main["name"]),
            "type": main["type"],
            "lots": lots, "sf": sf, "mf": mf,
            "units": (sf + mf) or lots,
            "updated": max([main["updated"]] + [f["updated"] for f in finals]),
            "finalDate": finals[-1]["finalDate"] if finals else "",
            "auditorDoc": finals[-1]["auditorDoc"] if finals else "",
            "hasPreliminary": bool(s["preliminary"]),
            "rings": rings,
            "point": interior_point(rings),
            "address": main.get("address", ""),
            "parcel": main.get("parcel", ""),
        })
    return out


def qualifies(site):
    """2+ units per building: mostly multifamily units, or a name that says so."""
    if site["mf"] >= 2 and site["mf"] >= site["sf"]:
        return True
    return bool(ATTACHED.search(site["name"]))


def groupable(site):
    """Permits inside this plat belong to one project."""
    return (qualifies(site) or bool(LOOSE.search(site["name"]))) and site["lots"] <= MAX_GROUP_LOTS


def is_live(site, today=None):
    today = today or date.today()
    if site["finalDate"]:
        return site["finalDate"] >= (today - timedelta(days=365 * FINAL_YEARS)).isoformat()
    return bool(site["updated"]) and site["updated"] >= (today - timedelta(days=365 * PRELIM_YEARS)).isoformat()


def site_at(lat, lng, sites, test=groupable):
    if lat is None or lng is None:
        return None
    for s in sites:
        if test(s) and inside(lng, lat, s["rings"]):
            return s
    return None


def tag(records, sites):
    """r["plat"] = the plat key for every record inside a groupable plat."""
    usable = [s for s in sites if groupable(s)]
    for r in records.values():
        s = site_at(r.get("lat"), r.get("lng"), usable)
        if s:
            r["plat"] = s["key"]
        else:
            r.pop("plat", None)


def plat_line(site):
    kind = TYPE_LABEL.get(site["type"], "plat")
    text = f"{site['displayName']}: {site['lots']}-lot {kind}" if site["lots"] else f"{site['displayName']} ({kind})"
    if site["finalDate"]:
        d = datetime.fromisoformat(site["finalDate"])
        text += f"; final plat recorded {d:%b.} {d.day}, {d.year}".replace("May.", "May")
    elif site["hasPreliminary"]:
        text += "; preliminary plat on file"
    return text


GENERIC_NAME = re.compile(r"^\d+[A-Z]?\s+.*\b(Townhomes|Duplex|Duplexes|Multifamily)$|^(Townhomes|Duplexes|Multifamily)\b")


def enrich(projects, sites, records):
    """Plat line, plat units when units are blank, and the plat's name for an
    auto-added project named after its address. Returns (used site keys,
    warnings)."""
    by_key = {s["key"]: s for s in sites}
    used, warnings = set(), []
    for p in projects:
        site = None
        for permit in p.get("permitNumbers") or []:
            key = (records.get(permit) or {}).get("plat")
            if key in by_key:
                site = by_key[key]
                break
        if site is None:
            site = site_at(p.get("lat"), p.get("lng"), sites,
                           test=lambda s: groupable(s) or (qualifies(s) and s["lots"] <= 400))
        if site is None:
            continue
        used.add(site["key"])
        p["plat"] = {"name": site["displayName"], "lots": site["lots"], "type": site["type"],
                     "finalDate": site["finalDate"]}
        fields = p.setdefault("fields", [])
        if not any(f.get("label") == "Plat" for f in fields):
            at = next((i for i, f in enumerate(fields) if f.get("label") in ("Permit application", "Source")),
                      len(fields))
            fields.insert(at, {"label": "Plat", "value": plat_line(site), "kind": "text"})
        if p.get("units") is None and qualifies(site) and site["units"] >= 2:
            p["units"] = site["units"]
            p["unitsSource"] = "city plat map (homes on the plat)"
            for f in fields:
                if f.get("label") == "Housing units":
                    break
            else:
                at = next((i + 1 for i, f in enumerate(fields) if f.get("label") == "Stage"), 0)
                fields.insert(at, {"label": "Housing units", "value": f"{site['units']:,}", "kind": "text"})
            if not p.get("autoAdded"):
                warnings.append(f"{p.get('name')}: housing units set to {site['units']:,} from the city's "
                                f"plat map ({site['name']}).")
        if p.get("autoAdded") and GENERIC_NAME.match(p.get("name") or "") and ATTACHED.search(site["displayName"]):
            p["name"] = site["displayName"]
    return used, warnings


def locate(site, get=_get):
    """(address, parcel) of the county parcel under the plat's interior point."""
    lat, lng = site["point"]
    payload = get(PARCELS, {
        "geometry": f"{lng},{lat}", "geometryType": "esriGeometryPoint", "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects", "outFields": "PID_NUM,site_address",
        "returnGeometry": "false", "f": "json",
    }, timeout=30)
    for f in payload.get("features") or []:
        a = f.get("attributes") or {}
        return " ".join((a.get("site_address") or "").split()), (a.get("PID_NUM") or "").strip()
    return "", ""


def place_in_range(address, sites):
    """(lat, lng, address) of a housing plat whose parcel address falls in a
    house-number range like "2715-2779 E Dalke", which the city's address
    locator can't place. None when no plat fits."""
    m = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s+([NSEW])\.?\s+([A-Za-z0-9]+)", address or "")
    if not m:
        return None
    low, high, direction, street = int(m.group(1)), int(m.group(2)), m.group(3).upper(), m.group(4).upper()
    for s in sites:
        a = re.match(r"^\s*(\d+)\s+([NSEW])\.?\s+([A-Za-z0-9]+)", s.get("address") or "")
        if (a and qualifies(s) and s["point"] and low <= int(a.group(1)) <= high
                and a.group(2).upper() == direction and a.group(3).upper() == street):
            return s["point"][0], s["point"][1], s["address"]
    return None


def nice_address(text):
    text = (text or "").strip()
    if not re.match(r"^\d+[A-Z]?\s+[A-Za-z]", text):
        return ""
    if text.upper() == text:
        text = text.title()
        text = re.sub(r"(\d)(St|Nd|Rd|Th)\b", lambda m: m.group(1) + m.group(2).lower(), text)
        text = re.sub(r"\b(Ne|Nw|Se|Sw)\b", lambda m: m.group(1).upper(), text)
    return text


def only_projects(sites, used, projects, since_for, history, today=None, get=_get, cache_path=CACHE_PATH,
                  records=None):
    """A Pre-Application project for each live housing plat no project covers:
    no project inside it or by the same name, and no building permit inside it
    at all (a plat whose homes were built and finaled isn't a proposal).
    Returns (projects, warnings)."""
    out, warnings = [], []
    names = {stem(p.get("name")) for p in projects if stem(p.get("name"))}
    built = [(r["lat"], r["lng"]) for r in (records or {}).values()
             if r.get("kind") == "building" and r.get("lat") and r.get("lng")]
    cache = load_json(cache_path, {"plats": {}})
    dirty = False
    for s in sorted(sites, key=lambda s: s["name"]):
        if s["key"] in used or not qualifies(s) or not is_live(s, today) or s["units"] < 2 or not s["point"]:
            continue
        if any(inside(p["lng"], p["lat"], s["rings"]) for p in projects
               if isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lng"), (int, float))):
            continue
        if stem(s["name"]) in names or any(inside(lng, lat, s["rings"]) for lat, lng in built):
            continue
        if not s["address"] and not s["parcel"]:
            try:
                s["address"], s["parcel"] = locate(s, get)
            except Exception as error:
                warnings.append(f"Plat: couldn't look up the parcel under {s['name']} ({error}).")
            if s["address"] or s["parcel"]:
                entry = cache.get("plats", {}).get(s["key"])
                if entry is not None:
                    entry["address"], entry["parcel"] = s["address"], s["parcel"]
                    dirty = True
        lat, lng = s["point"]
        pid = "plat-" + slug(s["displayName"])
        if any(o["id"] == pid for o in out):
            pid += "-" + s["type"].lower()
        stage = "Pre-Application"
        since = since_for(history, pid, stage, s["finalDate"] or s["updated"])
        kind = TYPE_LABEL.get(s["type"], "plat")
        out.append({
            "id": pid,
            "name": s["displayName"],
            "address": nice_address(s["address"]),
            "neighborhood": "",
            "parcelId": s["parcel"],
            "lat": lat, "lng": lng,
            "status": stage,
            "statusUpdated": since,
            "stageSource": "city plat map: " + ("final plat recorded" if s["finalDate"] else "preliminary plat on file")
                           + "; no building permit yet",
            "lastVerified": date.today().isoformat(),
            "projectType": "Housing" if s["units"] >= 10 else "Middle housing",
            "units": s["units"],
            "unitsSource": "city plat map (homes on the plat)",
            "stories": None,
            "description": f"A {s['lots']}-lot {kind} for {s['units']} homes." if s["lots"] else "",
            "permitNumbers": [],
            "permits": [],
            "plat": {"name": s["displayName"], "lots": s["lots"], "type": s["type"], "finalDate": s["finalDate"]},
            "drbFile": "", "imageUrl": "", "imageCredit": "", "docUrl": "", "docLabel": "",
            "sourceUrls": [], "autoAdded": True,
            "fields": [
                {"label": "Stage", "value": stage, "kind": "text"},
                {"label": "Housing units", "value": f"{s['units']:,}", "kind": "text"},
                {"label": "Plat", "value": plat_line(s), "kind": "text"},
                {"label": "Source", "value": "City of Spokane plat map", "kind": "text"},
            ],
        })
    if dirty:
        save_cache(cache, cache_path)
    return out, warnings


# ---------------------------------------------------------------------------
# Condominiums: layers 43 (Condo, the building footprint) and 42 (Vertical
# Unit, one parcel per unit). A condo's unit parcels appear once its
# declaration is recorded, so a project inside one has a recorded unit count.
# ---------------------------------------------------------------------------

CONDO_PATH = os.path.join("data", "condos.json")


def fetch_condos(path=CONDO_PATH, get=_post):
    """{name: {"units": n, "rings": [...]}} from the city, or the cached copy.
    Returns (condos, warnings)."""
    cache = load_json(path, {"condos": {}})
    try:
        payload = get(SERVICE.format(layer=43), {
            "where": "1=1", "outFields": "CONDO_NAME", "returnGeometry": "true", "outSR": "4326",
            "resultRecordCount": "2000", "f": "json"})
        counts = get(SERVICE.format(layer=42), {
            "where": "1=1", "groupByFieldsForStatistics": "CONDO_NAME",
            "outStatistics": json.dumps([{"statisticType": "count", "onStatisticField": "OBJECTID",
                                          "outStatisticFieldName": "n"}]), "f": "json"})
        units = {}
        for f in counts.get("features") or []:
            a = f.get("attributes") or {}
            units[" ".join((a.get("CONDO_NAME") or "").split()).upper()] = _int(a.get("n"))
        condos = {}
        for f in payload.get("features") or []:
            name = " ".join(((f.get("attributes") or {}).get("CONDO_NAME") or "").split())
            rings = [[[round(x, 6), round(y, 6)] for x, y in ring[:400]]
                     for ring in ((f.get("geometry") or {}).get("rings") or [])]
            if name and rings:
                entry = condos.setdefault(name, {"units": units.get(name.upper(), 0), "rings": []})
                entry["rings"].extend(rings)
        if not condos:
            raise RuntimeError("no condos returned")
        cache = {"fetchedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), "condos": condos}
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(cache, handle, sort_keys=True, separators=(",", ":"))
        return condos, []
    except Exception as error:
        return cache.get("condos", {}), [f"The city's condominium map didn't answer ({error}). Used the copy from "
                                         f"{cache.get('fetchedAt') or 'the last good build'}."]


def enrich_condos(projects, condos):
    """A "Condominium" line, and its recorded unit count when units are blank."""
    for p in projects:
        lat, lng = p.get("lat"), p.get("lng")
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            continue
        for name, c in condos.items():
            if not inside(lng, lat, c["rings"]):
                continue
            n = c.get("units") or 0
            nice = title(name) if name.isupper() else name
            fields = p.setdefault("fields", [])
            if not any(f.get("label") == "Condominium" for f in fields):
                at = next((i for i, f in enumerate(fields) if f.get("label") in ("Permit application", "Source")),
                          len(fields))
                fields.insert(at, {"label": "Condominium", "kind": "text",
                                   "value": f"{nice}: {n:,} unit{'s' if n != 1 else ''} recorded" if n else nice})
            p["condo"] = {"name": nice, "units": n}
            if p.get("units") is None and n >= 2:
                p["units"] = n
                p["unitsSource"] = "city condominium records (units recorded)"
                if not any(f.get("label") == "Housing units" for f in fields):
                    at = next((i + 1 for i, f in enumerate(fields) if f.get("label") == "Stage"), 0)
                    fields.insert(at, {"label": "Housing units", "value": f"{n:,}", "kind": "text"})
            break
