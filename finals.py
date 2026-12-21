#!/usr/bin/env python3
"""
Finished buildings: which of a project's buildings are done, and when.

The city's permit map says a building is finished but not when. The Spokane
Regional Transportation Council collects every finished building permit in the
county once a year, with the day it passed its final inspection. This module
joins the two, by permit number only:

  fetch()    {permit: [final day, homes]} from SRTC's Building Permit Database.
             Only the permits our projects list, and the ones the delivery
             forecast times (forecast.py), are kept, in data/final-dates.json, so a day SRTC is down changes nothing. The
             data arrives a year at a time: a permit that isn't there proves
             nothing.
  stages()   After your edits. A project you added permits to ("Add to ..." on
             /admin/) gets its stage from all of its buildings, and every
             project built in several buildings says how many are finished.
             Garages, carports and clubhouses aren't counted.
  dates()    After the timelines. The day each building was finished goes on
             its permit and the timeline, and a Complete project is dated the
             day its last building was. A date you typed always wins.
  suggest()  Finished homes at a project's address that it doesn't list go to
             /admin/ ("Part of a project on the map?") for your OK: an address
             can match the building next door, so nothing changes until then.

Each project with some homes finished and some not gets p["homesDone"], and
p["buildingsDone"] ([finished, all]), only when its buildings' homes add up to
the project's. The project still counts as Under Construction in every total. Standard library only.
"""

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import date, timedelta

import city_records as cr
import houses
import net
import trust
from candidates import address_key

SOURCE = ("https://services1.arcgis.com/Ub7Rr4y0UspW2NcJ/arcgis/rest/services/"
          "SRTC_Building_Permit_Database/FeatureServer/110/query")
CACHE = os.path.join("data", "final-dates.json")
AGENT = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
PAGE = 2000
SINCE_YEAR = 2020            # each year's batch holds the year before's permits

BUILDING = {"Commercial Building New", "Commercial Change of Use", "Commercial Building Remodel",
            "Residential Building Permit"}
# Buildings on a housing site that hold no homes.
NO_HOMES = re.compile(r"\bgarages?\s*(?:#|\d|g\d|\bbuilding)|\bnew detached garages\b|accessory structure|carport"
                      r"|club ?house|pool ?house|maintenance|storage building|porte cochere|\bcommunity\b\s*-?\s*bldg", re.I)
RESIDENTIAL = re.compile(r"\bresidential\s*\((\d{1,3})\)", re.I)          # "Residential (47), Assembly, and Storage"
ONE_HOME = re.compile(r"one family house|new sfr\b|new (?:attached )?townhouse|new adu\b", re.I)


# ---------- SRTC ----------

def day_of(text):
    """SRTC writes dates two ways: 2025-04-16 and 04/16/2025."""
    text = (text or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        return m.group(0)
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", text)
    return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}" if m else ""


def _get(params):
    url = SOURCE + "?" + urllib.parse.urlencode(params)
    with net.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message"))
    return payload


def load(path=CACHE):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def fetch(get=_get, path=CACHE):
    """({permit: [day, homes]}, notes). The saved copy when SRTC is down.
    Rows that subtract homes are demolitions, and are left out."""
    out, offset = {}, 0
    try:
        while True:
            payload = get({"where": f"Units > 0 AND Data_Collection_Year >= {SINCE_YEAR} AND Permit_Number LIKE 'B%BLD%'",
                           "outFields": "Permit_Number,Final_Date,Units", "returnGeometry": "false",
                           "orderByFields": "OBJECTID", "resultOffset": offset, "resultRecordCount": PAGE, "f": "json"})
            feats = payload.get("features") or []
            for f in feats:
                a = f.get("attributes") or {}
                permit, day = (a.get("Permit_Number") or "").strip().upper(), day_of(a.get("Final_Date"))
                if permit and day and day >= (out.get(permit) or [""])[0]:
                    out[permit] = [day, int(a.get("Units") or 0)]
            offset += len(feats)
            if not feats or not payload.get("exceededTransferLimit"):
                break
        if not out:
            raise RuntimeError("no permits came back")
    except Exception as error:
        return load(path), [f"Finish dates: SRTC's permit database is unavailable ({error}); using the saved ones."]
    return out, []


def save(projects, finals, path=CACHE, also=()):
    """Keeps only the permits projects on the map list, and `also` (the forecast's)."""
    ours = {n.upper() for p in projects for n in p.get("permitNumbers") or []}
    ours |= {x["id"].upper() for p in projects for x in p.get("permits") or [] if x.get("id")}
    ours |= {i.upper() for i in also}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({k: v for k, v in sorted(finals.items()) if k in ours}, handle, indent=0)
        handle.write("\n")


# ---------- buildings ----------

def facts(permit, records, exports):
    """One permit's type, words, status, address and filing day, from the city's map or an export."""
    r, e = records.get(permit) or {}, exports.get(permit) or {}
    words = " ".join(x for x in (r.get("notes"), e.get("title"), e.get("description") or r.get("fullNotes")) if x)
    return {"id": permit, "type": r.get("type") or e.get("type") or "", "words": words,
            "name": r.get("notes") or e.get("title") or "", "housing": r.get("housing"),
            "status": r.get("status") or e.get("status") or "", "address": e.get("address") or r.get("address") or "",
            "opened": r.get("opened") or e.get("date") or "", "url": r.get("aca") or "",
            "parcel": r.get("parcel") or "", "lat": r.get("lat"), "lng": r.get("lng")}


def has_homes(f):
    """True for a permit for a new building (or conversion) with homes in it."""
    if f["type"] not in BUILDING or cr.stage_of(f["status"]) is None:
        return False
    record = {"type": f["type"], "notes": f["name"]}
    return bool(houses.kind_of(record) or not NO_HOMES.search(f["name"]) and (
        f["housing"] or cr.kind_of(record) == "building" and cr.is_housing(record)))


def homes_in(f, weekly, finals):
    """Homes in one building: the weekly report, SRTC, then the permit's words. None when nothing says."""
    n = str((weekly.get(f["id"]) or {}).get("units", ""))
    if n.isdigit() and int(n) > 0:
        return int(n)
    if (finals.get(f["id"]) or [0, 0])[1] > 0:
        return finals[f["id"]][1]
    m = RESIDENTIAL.search(f["words"])
    if m:
        return int(m.group(1))
    record = {"type": f["type"], "notes": f["name"]}
    kind = houses.kind_of(record)
    if kind:
        return houses.homes_of(kind)
    return (cr.units_from_notes(record) or cr.units_from_notes(dict(record, notes=f["words"]))
            or (1 if ONE_HOME.search(f["words"]) else None))


def buildings(p, records, exports, weekly, finals):
    """[{id, homes, done, day}] for the project's buildings with homes in them."""
    ids = dict.fromkeys(x.upper() for x in [y.get("id") or "" for y in p.get("permits") or []]
                        + list(p.get("permitNumbers") or []) if x)
    out = []
    for f in (facts(i, records, exports) for i in ids):
        if has_homes(f):
            done = cr.stage_of(f["status"]) == "Complete"
            out.append({"id": f["id"], "homes": homes_in(f, weekly, finals), "done": done,
                        "day": (finals.get(f["id"]) or [""])[0] if done else ""})
    return out


RANK = {s: i for i, s in enumerate(cr.STAGES)}


def _homes(p, homes):
    """The buildings' own homes replace the project's count (his typed count never gets here)."""
    p["_trust"] = {"units": (-1, "")}
    trust.put(p, "units", homes, "building permits, added up", trust.BUILDING)
    p.pop("_trust")


def stages(projects, records, exports, by_parcel, weekly, finals):
    """Projects you added permits to: the permits' details, the homes on all of
    their buildings, and the stage those buildings show. For the rest, how
    many buildings are finaled. Returns build notes."""
    notes = []
    for p in projects:
        added = "addPermits" in (p.get("edited") or [])
        if added:
            for x in p.get("permits") or []:
                if not x.get("type"):
                    f = facts((x.get("id") or "").upper(), records, exports)
                    x.update({k: f[k] for k in ("type", "status", "opened", "url") if f[k]})
        found = buildings(p, records, exports, weekly, finals)
        if found and all(b["homes"] for b in found):
            p["_largest"] = max(b["homes"] for b in found)       # housing_types.py: the kind of building
        done = [b for b in found if b["done"]]
        was, units, label = p.get("status"), p.get("units") or 0, p.get("name") or p["id"]
        if added and found:
            homes = 0 if any(not b["homes"] for b in found) else sum(b["homes"] for b in found)
            # A count from before the buildings had permits gives way (the trust
            # ladder); one from permits only grows, by the permits you added.
            planned = trust.rank_of(p, "units") < trust.BUILDING
            finished = len(done) == len(found)
            if homes and "units" not in p["edited"] and (homes > units or planned and finished and homes != units):
                _homes(p, homes)
                notes.append(f"{label}: homes changed from {units:,} to {homes:,}, the total on its {len(found)} building permits.")
            own = [dict(facts(b["id"], records, exports), kind="building", housing=True) for b in found]
            for r in own:
                r["notes"] = r["name"]
            ids, parcels = {b["id"] for b in found}, {r["parcel"] for r in own if r["parcel"]}
            siblings = [r for pin in parcels for r in by_parcel.get(pin, []) if r["id"] not in ids]
            stage, _, _, _, why = cr.assess(own, siblings, weekly)
            if finished and homes and homes < (p.get("units") or 0):
                stage = "Under Construction"            # you typed a bigger total: more buildings to come
            # Forward only, and a project you marked stalled needs a finished building to come back.
            if stage and (done if was == "Stalled" else RANK.get(stage, -1) > RANK.get(was, -1)):
                days = [b["day"] for b in done] if done else [
                    day_of((weekly.get(b["id"]) or {}).get("issue_date")) for b in found]
                p["status"], p["statusUpdated"] = stage, max(days) or max(r["opened"] for r in own)
                p["stageSource"] = "city permit records: " + "; ".join(why)
                for f in p.get("fields") or []:
                    if f.get("label") == "Stage":
                        f["value"] = stage
                notes.append(f"{label}: moved from {was} to {stage} by the permits you added ({'; '.join(why)}).")
        if done and len(done) < len(found) and p.get("status") == "Under Construction" and (
                re.search(r"\d+ of \d+ buildings finaled$", p.get("stageSource") or "")):
            p["stageSource"] = f"city permit records: {len(done)} of {len(found)} buildings finaled"
    return notes


def dates(projects, records, exports, weekly, finals):
    """Finish days on permits, timelines and Complete projects, and homesDone."""
    for p in projects:
        for key in ("homesDone", "buildingsDone"):
            p.pop(key, None)
        found = buildings(p, records, exports, weekly, finals)
        done = [b for b in found if b["done"]]
        if not done:
            continue
        for x in p.get("permits") or []:
            day = next((b["day"] for b in done if b["id"] == (x.get("id") or "").upper()), "")
            if day:
                x["finaled"] = day
        days = sorted(b["day"] for b in done if b["day"])
        every = len(done) == len(found) and len(days) == len(found)
        if days:
            n = len(found)
            events = [(days[-1], ("Building finished" if p.get("status") == "Complete" else "First building finished") if n == 1 else f"Last of {n} buildings finished")] if every else []
            if n > 1 and (not every or days[0] != days[-1]) and len(days) == len(done):
                events.insert(0, (days[0], f"First of {n} buildings finished"))
            p["milestones"] = sorted((p.get("milestones") or []) + [
                {"date": d, "label": label, "estimated": False} for d, label in events], key=lambda m: m["date"])
        if p.get("status") == "Complete":
            if every and "statusUpdated" not in (p.get("edited") or []):
                p["statusUpdated"], p["stageSinceExact"] = days[-1], True
        elif all(b["homes"] for b in found) and p.get("status") == "Under Construction":
            finished = sum(b["homes"] for b in done)
            listed, units = sum(b["homes"] for b in found), p.get("units") or 0
            # A plat's later homes have no permits yet, so there the count can fall short.
            if finished < units and (listed == units or p.get("shortPlat") and listed < units):
                p["homesDone"] = finished
                if listed == units and len(found) > 1:
                    p["buildingsDone"] = [len(done), len(found)]


# ---------- address matches, for /admin/ ----------

NEAR_NUMBERS, SAME_FILING = 30, 60       # house numbers and days: one project's buildings


def _place(address):
    m = re.match(r"^(\d+) ([NSEW]) (\S+)", address_key(address) or "")
    return (int(m.group(1)), m.group(2), m.group(3)) if m else None


def suggest(projects, records, exports, weekly, finals, skipped=(), hidden=()):
    """Rows for /admin/'s "Part of a project on the map?": finished new homes
    at an unfinished project's address, filed since the project began, that no
    project lists."""
    taken = {n.upper() for p in projects for n in p.get("permitNumbers") or []}
    taken |= {x["id"].upper() for p in projects for x in p.get("permits") or [] if x.get("id")}
    taken |= {n.upper() for h in hidden for n in h.get("permits") or []}
    skipped = {s.upper() for s in skipped}
    by_street = {}
    for permit in set(records) | set(exports):
        if permit in taken or cr.stage_of((records.get(permit) or exports.get(permit) or {}).get("status") or "") != "Complete":
            continue
        f = facts(permit, records, exports)
        spot = _place(f["address"]) if f["opened"] and has_homes(f) else None
        if spot:
            by_street.setdefault(spot[1:], []).append((spot[0], f))
    out = []
    for p in projects:
        spot = _place(p.get("address"))
        if not spot or p.get("status") == "Complete":
            continue
        began = min((x["opened"] for x in p.get("permits") or [] if x.get("opened")), default="")
        final_plat = (p.get("plat") or {}).get("finalDate") or ""
        if not began and final_plat:         # townhomes are often permitted just before their plat is recorded
            began = (date.fromisoformat(final_plat) - timedelta(days=730)).isoformat()
        began = began or (date.today() - timedelta(days=4 * 365)).isoformat()
        street = by_street.get(spot[1:], [])
        here = [f for n, f in street if n == spot[0] and f["opened"] >= began]
        if not here:
            continue
        near = lambda f: any(abs((date.fromisoformat(f["opened"]) - date.fromisoformat(h["opened"])).days) <= SAME_FILING
                             for h in here)
        mine = sorted((f for n, f in street if abs(n - spot[0]) <= NEAR_NUMBERS and f["opened"] >= began and near(f)),
                      key=lambda f: f["id"])
        key = mine[0]["id"]
        if skipped & {f["id"] for f in mine}:
            continue
        homes = [homes_in(f, weekly, finals) for f in mine]
        last = max((finals.get(f["id"]) or [""])[0] for f in mine)
        n = len(mine)
        out.append({
            "key": key, "permits": [f["id"] for f in mine], "name": p.get("name") or p["id"],
            "address": cr.nice_case(cr.clean_address(mine[0]["address"]) or mine[0]["address"]),
            "units": sum(homes) if all(homes) else None, "estCost": None, "date": last or max(f["opened"] for f in mine),
            "status": "Complete", "parcelId": mine[0]["parcel"], "reportUrl": "",
            "url": next((f["url"] for f in mine if f["url"]), ""), "lat": mine[0]["lat"], "lng": mine[0]["lng"],
            "description": f"{n} finished building{'' if n == 1 else 's'} at this address: "
                           + "; ".join(dict.fromkeys(f["name"] for f in mine))[:300],
            "source": "finished building permits at the project's address" + (", finish date from SRTC" if last else ""),
            "partOf": {"id": p["id"], "name": p.get("name") or p["id"]}, "confidence": "hand",
            "unsure": ["matched by address, not permit number"],
        })
    return out
