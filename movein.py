#!/usr/bin/env python3
"""
Signs a project's homes are finished: water meters installed and rental
registrations, from two layers on the city's map server.

- Water meters (MapSpokane layer 16): every meter with its install date. A
  meter goes in late in construction, well after the water meter
  permit (milestones.py). A project's meters are the ones inside its parcels,
  installed on or after its first building permit was filed, so a meter
  replaced on the old house next door, or before the project, never counts.
- Long-term rental registry (MapSpokane layer 115): every registered rental
  with parcel, address and number of homes. The city gives no date, so the
  cache records the day a build first saw each registration. Registrations
  already there on the first run are the baseline: they show on the project
  page but never post to Latest.

Each matched project gets
    p["meters"] = {"count": 12, "first": "2026-10-02", "last": "2026-11-14"}
    p["rental"] = {"homes": 24, "kind": "apartment building", "since": "2026-12-10",
                   "records": ["E9160RRAP"]}       # since is "" for the baseline
and milestones.py adds "Water meter(s) installed" and "Registered as a
rental" to its timeline.

Stage (Anthony's call, Dec 2026): a rental registration whose home count is
within 20% of the project's moves an Approved or Under Construction project to
Complete. Meters never move a stage. This runs before edits.py, so, as with
permits, the city can move a hand-set stage forward but never back.

Parcel outlines (from the city's parcel layer) are cached in data/move-in.json
with the registrations, so a day the city is down keeps the last answers.
Standard library only.
"""

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import net

MAP = "https://services.spokanegis.org/arcgis/rest/services/Public/MapSpokane_WM_Dynamic/MapServer"
METERS = MAP + "/16/query"
RENTALS = MAP + "/115/query"
PARCELS = "https://services.spokanegis.org/arcgis/rest/services/BDS/Accela_WM_Dynamic/MapServer/44/query"
CACHE = os.path.join("data", "move-in.json")
AGENT = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
PAGE = 2000
BUILDING = ("Commercial Building New", "Commercial Change of Use", "Residential Building Permit")
SINCE_FLOOR = "2018-01-01"      # no project's meters are looked for before this


def _get(url, params, tries=2):
    data = urllib.parse.urlencode(params).encode()
    request = urllib.request.Request(url, data=data, headers=AGENT)     # POST: long parcel lists
    with net.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("error"):
        raise RuntimeError(f"{url}: {payload['error'].get('message')}")
    return payload


def _pages(url, params, get=_get):
    offset, out = 0, []
    while True:
        payload = get(url, dict(params, resultOffset=str(offset), resultRecordCount=str(PAGE),
                                orderByFields="OBJECTID", f="json"))
        feats = payload.get("features") or []
        out.extend(feats)
        if len(feats) < PAGE and not payload.get("exceededTransferLimit"):
            return out
        offset += len(feats)
        if not feats or offset > 200_000:
            return out


def _day(ms):
    """An ArcGIS date (ms since 1970) as a Pacific-ish ISO date. The city
    stores dates at local midnight, which is 07:00 or 08:00 UTC."""
    if not isinstance(ms, (int, float)):
        return ""
    return datetime.fromtimestamp(ms / 1000 - 8 * 3600, tz=timezone.utc).date().isoformat()


def pin_of(text):
    m = re.search(r"\b(\d{5}\.\d{4})\b", text or "")
    return m.group(1) if m else ""


def address_key(text):
    """'2303 W NORTHWEST BLVD, Apt 101' / '2303 W Northwest Blvd' -> '2303 W NORTHWEST'."""
    m = re.match(r"^\s*(\d+)(?:-\d+)?\s+([NSEW])\.?\s+([A-Za-z0-9]+)", text or "")
    return f"{m.group(1)} {m.group(2).upper()} {m.group(3).upper()}" if m else ""


def filed(p):
    """The day the project's first building permit was filed, or ''."""
    days = [x.get("opened") or "" for x in p.get("permits") or [] if x.get("type") in BUILDING]
    days = sorted(d for d in days if d)
    return days[0] if days else ""


def parcels_of(p):
    pins = set(p.get("parcels") or [])
    if p.get("parcelId"):
        pins.add(p["parcelId"])
    return {x for x in pins if pin_of(x) == x}


# ---------- geometry ----------

def inside(x, y, rings):
    """Point in polygon (even-odd over every ring, so holes count)."""
    hit = False
    for ring in rings:
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi = ring[i][0], ring[i][1]
            xj, yj = ring[j][0], ring[j][1]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
                hit = not hit
            j = i
    return hit


def box(rings):
    xs = [pt[0] for r in rings for pt in r]
    ys = [pt[1] for r in rings for pt in r]
    return min(xs), min(ys), max(xs), max(ys)


# ---------- fetch ----------

def load(path=CACHE):
    try:
        with open(path, encoding="utf-8") as handle:
            cache = json.load(handle)
    except (OSError, ValueError):
        cache = {}
    cache.setdefault("parcels", {})
    cache.setdefault("rentals", {})
    return cache


def save(cache, path=CACHE):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(cache, handle, indent=0, sort_keys=True, separators=(",", ":"))
        handle.write("\n")
    os.replace(tmp, path)


def fetch_parcels(pins, cache, get=_get):
    """Outlines for parcels not in the cache yet, 50 to a request."""
    missing = sorted(p for p in pins if p not in cache["parcels"])
    for i in range(0, len(missing), 50):
        chunk = missing[i:i + 50]
        where = "parcel IN (%s)" % ",".join("'%s'" % p for p in chunk)
        payload = get(PARCELS, {"where": where, "outFields": "parcel", "returnGeometry": "true",
                                "outSR": "4326", "geometryPrecision": "6", "f": "json"})
        for f in payload.get("features") or []:
            pin = ((f.get("attributes") or {}).get("parcel") or "").strip()
            rings = (f.get("geometry") or {}).get("rings")
            if pin and rings:
                cache["parcels"].setdefault(pin, []).extend(rings)


def fetch_rentals(cache, today, get=_get):
    """Every registration; a new record number is stamped with today. On the
    very first run (an empty cache) every record is the baseline: ''."""
    feats = _pages(RENTALS, {"where": "1=1", "returnGeometry": "false",
                             "outFields": "RecordID,StreetAddressFull,ParcelID,TotalUnits,BuildingType"}, get)
    first_run = not cache["rentals"]
    seen = {}
    for f in feats:
        a = f.get("attributes") or {}
        rid = (a.get("RecordID") or "").strip()
        if not rid:
            continue
        old = cache["rentals"].get(rid) or {}
        seen[rid] = {"pin": pin_of(a.get("ParcelID")), "address": (a.get("StreetAddressFull") or "").strip(),
                     "homes": a.get("TotalUnits") if isinstance(a.get("TotalUnits"), int) else None,
                     "kind": (a.get("BuildingType") or "").strip(),
                     "since": old.get("since", "" if first_run else today)}
    if seen:                       # an empty answer never wipes the cache
        cache["rentals"] = seen


def fetch_meters(since, get=_get):
    """(lng, lat, install day) for every meter installed since `since`."""
    feats = _pages(METERS, {"where": f"InstallDate >= DATE '{since}'", "outFields": "OBJECTID,InstallDate",
                            "returnGeometry": "true", "outSR": "4326", "geometryPrecision": "6"}, get)
    out = []
    for f in feats:
        g = f.get("geometry") or {}
        day = _day((f.get("attributes") or {}).get("InstallDate"))
        if day and isinstance(g.get("x"), (int, float)) and isinstance(g.get("y"), (int, float)):
            out.append((g["x"], g["y"], day))
    return out


# ---------- match ----------

def match_meters(projects, meters, cache):
    for p in projects:
        p.pop("meters", None)
        start = filed(p)
        if not start:
            continue
        shapes = [cache["parcels"][pin] for pin in parcels_of(p) if pin in cache["parcels"]]
        if not shapes:
            continue
        boxes = [box(r) for r in shapes]
        days = sorted(d for x, y, d in meters if d >= start and any(
            b[0] <= x <= b[2] and b[1] <= y <= b[3] and inside(x, y, r) for b, r in zip(boxes, shapes)))
        if days:
            p["meters"] = {"count": len(days), "first": days[0], "last": days[-1]}


def match_rentals(projects, cache):
    by_pin, by_addr = {}, {}
    for rid, r in cache["rentals"].items():
        if r.get("pin"):
            by_pin.setdefault(r["pin"], []).append(rid)
        key = address_key(r.get("address"))
        if key:
            by_addr.setdefault(key, []).append(rid)
    for p in projects:
        p.pop("rental", None)
        if not filed(p):          # a rental already on a lot with no new building isn't this project
            continue
        rids = {rid for pin in parcels_of(p) for rid in by_pin.get(pin, [])}
        rids |= set(by_addr.get(address_key(p.get("address")), []))
        if not rids:
            continue
        recs = [cache["rentals"][r] for r in sorted(rids)]
        stamped = [r["since"] for r in recs if r.get("since")]
        homes = sum(r["homes"] for r in recs if isinstance(r.get("homes"), int))
        kinds = sorted({r["kind"] for r in recs if r.get("kind")})
        p["rental"] = {"homes": homes or None, "kind": kinds[0] if len(kinds) == 1 else "",
                       "since": min(stamped) if stamped else "", "records": sorted(rids)}
        if not p["rental"]["homes"]:
            p["rental"].pop("homes")
        if not p["rental"]["kind"]:
            p["rental"].pop("kind")


BUILT = re.compile(r"^(issued|final|co final|final inspection done)", re.I)
BUILDING_PERMIT = re.compile(r"building|change of use", re.I)
CLOSE = 0.2           # a registration within 20% of the project's home count


def advance(projects, today):
    """Moves a project to Complete when its rental registration matches its
    home count. Returns build notes."""
    notes = []
    for p in projects:
        r, units = p.get("rental") or {}, p.get("units")
        homes = r.get("homes")
        if p.get("status") not in ("Approved", "Under Construction") or not isinstance(units, int) or units < 2:
            continue
        if not isinstance(homes, int) or abs(homes - units) > CLOSE * units:
            continue
        # Homes can't be rented before a building permit is issued: without
        # one, the registration is an older building on the same lot.
        if not any(BUILT.match(x.get("status") or "") and BUILDING_PERMIT.search(x.get("type") or "")
                   for x in p.get("permits") or []):
            continue
        was = p["status"]
        p["status"] = "Complete"
        # The day a build first saw the registration; one already there on the
        # first run has no date, so the last water meter stands in, or none.
        p["statusUpdated"] = r.get("since") or (p.get("meters") or {}).get("last") or ""
        p["stageSource"] = (f"city rental registry: {homes} homes registered as a rental"
                            + (f" (first seen {r['since']})" if r.get("since") else ""))
        for f in p.get("fields") or []:
            if f.get("label") == "Stage":
                f["value"] = "Complete"
        notes.append(f"{p.get('name') or p['id']}: moved from {was} to Complete: the city's rental registry "
                     f"lists {homes} homes there ({', '.join(r.get('records') or [])}).")
    return notes


def assign(projects, today=None, get=_get, path=CACHE):
    """build.py's step. Returns build notes. A source that's down keeps the
    last cached rentals; meters are simply left off for the day."""
    import pipeline_history
    today = today or pipeline_history.today_pacific()
    cache, notes = load(path), []
    try:
        fetch_parcels({pin for p in projects if filed(p) for pin in parcels_of(p)}, cache, get)
    except Exception as e:
        notes.append(f"Move-in signs: parcel outlines unavailable ({e}); using the saved ones.")
    try:
        fetch_rentals(cache, today, get)
    except Exception as e:
        notes.append(f"Move-in signs: rental registry unavailable ({e}); using the saved copy.")
    save(cache, path)
    match_rentals(projects, cache)
    starts = [filed(p) for p in projects if filed(p)]
    try:
        since = max(SINCE_FLOOR, min(starts)) if starts else SINCE_FLOOR
        match_meters(projects, fetch_meters(since, get), cache)
    except Exception as e:
        notes.append(f"Move-in signs: water meters unavailable ({e}); none shown today.")
    notes.extend(advance(projects, today))
    n_m = sum(1 for p in projects if p.get("meters"))
    n_r = sum(1 for p in projects if p.get("rental"))
    print(f"Move-in signs: {n_m} projects with new water meters, {n_r} with rental registrations.")
    return notes


if __name__ == "__main__":
    # A dry run against the live city: python3 movein.py [projects.json]
    import sys
    data = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "projects.json", encoding="utf-8"))
    ps = data["projects"] if isinstance(data, dict) else data
    for note in assign(ps, path=os.environ.get("MOVEIN_CACHE", CACHE)):
        print(note)
    for p in ps:
        if p.get("meters") or p.get("rental"):
            print(f"- {p['status']:<18} {p.get('units') or '?':>4} homes  {p['name'][:40]:<40} "
                  f"meters={p.get('meters')} rental={p.get('rental')}")
