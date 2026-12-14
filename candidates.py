"""
The "Housing permits not on the map" list on /admin/ (issue 124, phase 1).

build.write_candidates turns each permit-report row into a plain dict and
hands the rows here. This module:

  1. fills in what the build already has on file: the city permit map's
     saved copy (data/city-records.json) gives the portal link, parcel, pin,
     address, neighborhood and the permit's own status;
  2. drops what doesn't belong: summary rows, permits that were withdrawn or
     finished before 2026, and detached single-family houses (counting those
     is issue 123) and lone ADUs (the ADUs layer, Dec. 4, 2026). Houses that come with an ADU stay;
  3. groups permits into projects: a shared project name in the description
     ("... for Kodiak Lacey Townhouses"), a shared parcel or address, a plat,
     or small attached buildings filed together on the same street;
  4. flags items that look like part of a project already on the map;
  5. phase 2: finds pins and parcels it doesn't have yet (the city's address
     locators, the county parcel map), reads homes and stories from the
     description, and notes what else the site knows about the address (MFTE
     contract, affordable-housing award, plat);
  6. phase 3: sorts each item by confidence. "sure" items are the ones the
     build could publish on its own; "likely" ones need one judgment call;
     "hand" ones can't be placed or counted. A dry run for now (AUTO_PUBLISH):
     nothing is published, /admin/ shows what would be;
  7. counts it all in data/candidate-report.json (phase 0).

Standard library only.
"""

import csv
import json
import os
import re
from datetime import date, timedelta

import city_records as cr

REPORT_PATH = os.path.join("data", "candidate-report.json")
CACHE_PATH = os.path.join("data", "candidate-cache.json")
# Phase 5: what Claude read on the city's permitting portal, in a browser, on
# request (the portal blocks scripts, so the build never fetches it).
PORTAL_PATH = os.path.join("data", "portal-notes.json")
PORTAL_RECHECK_DAYS = 60
RECHECK_DAYS = 30              # "not found" is asked again after this
MAX_NEW = 200                  # new outside questions per build; the rest wait for tomorrow
# Phase 3: "sure" items go on the map on their own (Anthony, Dec. 13, 2026,
# after the dry run). publish() writes what /admin/'s Approve writes.
AUTO_PUBLISH = True
REVIEW_BY = "2026-12-16"
PUBLISHED_PATH = os.path.join("data", "auto-published.json")
PUBLISHED_SHOWN_DAYS = 7       # /admin/ lists what went up this week, with Take off the map
STORIES = re.compile(r"\b(\d{1,2})[- ]?stor(?:y|ies)\b", re.I)
PLATS_PATH = os.path.join("data", "plats.json")
COMPLETE_SINCE = "2026-01-01"
# "Finished in 2026" is read from when its permits were filed (the public
# records carry no final date). Filed in the last three months of 2025 counts:
# most of those finish after New Year's.
ACTIVE_SINCE = "2025-10-01"
STALE_DAYS = 730               # report tables older than this need fresh city activity
STREET_SEQ = 400               # "filed together": permit numbers this close, same year
ADU_SEQ = 25                   # ...and for ADUs, which are usually one owner each
NEAR_M = 40                    # "part of a project on the map": this close, same street

ADU = re.compile(r"\bADUs?\b|accessory dwelling", re.I)
# A new house built with its ADU (two new homes), not an ADU added to an old one.
NEW_HOUSE = re.compile(r"\bnew\b[^.;]{0,25}\b(?:SFR|single[- ]family|one family house)\b", re.I)
ADU_ADDED = re.compile(r"changing to ADU|current use of|convert|conversion|alteration|addition", re.I)
HOUSE = re.compile(r"\bSFR\b|one family house|single[- ]family", re.I)
ATTACHED = re.compile(r"town ?h|town home|\battached\b|row ?house|zero lot|unit[- ]lot|house attached", re.I)
JUNK_TITLE = re.compile(r"^\s*(sub)?totals?\s*:?\s*$", re.I)
DATEISH = re.compile(r"^\s*\d{4}-\d{2}-\d{2}")
HOMES_NOUN = (r"Townhomes|Townhouses|Town Homes|Rowhomes|Row Homes|Cottages|Apartments|Flats|Lofts"
              r"|Village|Commons|Court|Place|Homes|Residences|Condominiums|Condos")
PROJECT_NAME = re.compile(r"\bfor\s+(?:the\s+)?((?:[A-Z][\w'&.-]*\s+){0,4}(?:" + HOMES_NOUN + r"))\b")
# Permit text used as a name ("New ADU - detached-...", "COU to create ADU"):
# the name is then just the address (Dec. 1, 2026 naming rule).
DESCRIPTIVE = re.compile(r"^(new|cou|alteration|addition|convert|conversion|demo)\b|\bADU\b|\bSFR\b", re.I)
NOT_NEW = re.compile(r"legacy co|legaliz|\bretro\b|\bmove\b|relocat|repair|re-?roof", re.I)
STAGE_RANK = {s: i for i, s in enumerate(cr.STAGES)}


def address_key(text):
    match = re.match(r"^\s*(\d+)(?:-\d+)?\s+([NSEW])\.?\s+([A-Za-z0-9]+)", text or "")
    return f"{match.group(1)} {match.group(2).upper()} {match.group(3).upper()}" if match else ""


def street_key(text):
    return re.sub(r"^\s*\d+(?:-\d+)?\s+", "", (text or "").upper()).strip()


def metres(lat1, lng1, lat2, lng2):
    dy = (lat1 - lat2) * 111_320
    dx = (lng1 - lng2) * 111_320 * 0.674
    return (dx * dx + dy * dy) ** 0.5


def kind_of(row):
    """What one permit builds: adu, house_adu, house, attached, multi or
    unknown (no unit count)."""
    text = f"{row.get('name', '')} {row.get('description', '')} {row.get('_notes', '')}"
    units = row.get("units")
    if ADU.search(text):
        return "house_adu" if NEW_HOUSE.search(text) and not ADU_ADDED.search(text) else "adu"
    if HOUSE.search(text) and not re.search(r"plex|apartment|townh|units\b", text, re.I):
        # The report sometimes counts a house as 2 homes: the house and an ADU
        # filed on its own permit.
        return "house_adu" if (units or 0) >= 2 else "house"
    if units is None:
        return "unknown"
    if units >= 2:
        return "multi"
    if ATTACHED.search(text):
        return "attached"
    return "house"            # one home, not attached: a detached house (issue 123)


def project_name(row):
    match = PROJECT_NAME.search(row.get("description") or "")
    return match.group(1).strip() if match else ""


def seq(permit):
    """('25', 4017) for B2504017BLDR, or None."""
    match = re.match(r"^B(\d{2})(\d{5})[A-Z]{4}$", permit or "")
    return (match.group(1), int(match.group(2))) if match else None


def _record_for(permit, records, by_stem):
    if permit in records:
        return records[permit]
    found = by_stem.get(permit[:8]) if len(permit) == 8 else None
    return found


def load_portal(path=PORTAL_PATH):
    try:
        with open(path, encoding="utf-8") as handle:
            return {k.upper(): v for k, v in (json.load(handle).get("permits") or {}).items()}
    except (OSError, ValueError):
        return {}


def fill_from_portal(row, portal):
    """Fill blanks from data/portal-notes.json. One entry per permit:
    {checked, url, address, parcel, jobValue, description, status, units,
    related: [permit numbers], missing: true when the portal had no record}."""
    notes = [(p, portal[p]) for p in row["permits"] if p in portal]
    if not notes:
        return row
    row["_portal"] = max(n.get("checked") or "" for _, n in notes)
    for permit, n in notes:
        if n.get("missing"):
            continue
        row["url"] = row.get("url") or n.get("url") or ""
        row["address"] = row.get("address") or cr.clean_address(n.get("address") or "")
        row["parcelId"] = row.get("parcelId") or n.get("parcel") or ""
        row["description"] = row.get("description") or n.get("description") or ""
        if row.get("estCost") is None and n.get("jobValue"):
            row["estCost"] = int(n["jobValue"])
        if row.get("units") is None and n.get("units"):
            row["units"] = int(n["units"])
        # A pre-development meeting's "Final" means the meeting was held, not
        # that anything was built: it stays Pre-Application, like city_records.
        stage = (None if cr.DEAD.search(n.get("status") or "")
                 else "Pre-Application" if permit.endswith("PDEV") else cr.stage_of(n.get("status") or ""))
        if stage and not row.get("onCityMap"):
            row["status"] = stage
        if n.get("dead") or cr.DEAD.search(n.get("status") or ""):
            row["_dead"] = True
    return row


def fill_from_records(row, records, by_stem, by_parcel):
    """Fill blanks from the saved copy of the city permit map. Typed or
    reported values win; the city's status sets the stage."""
    recs = [r for r in (_record_for(p, records, by_stem) for p in row["permits"]) if r]
    if not recs:
        row["onCityMap"] = False
        return row
    recs.sort(key=lambda r: (r.get("kind") != "building", r.get("opened") or ""))
    rec = recs[0]
    row["onCityMap"] = True
    row["_notes"] = " ".join(r.get("notes") or "" for r in recs)
    # When it was last active: its own permits, and the new-construction
    # permits on its parcels (electrical for a new building, water meters),
    # the same reading the build uses for "finished this year" (issue 109).
    parcels = {r.get("parcel") for r in recs} - {"", None}
    siblings = [r for pin in parcels for r in by_parcel.get(pin, [])
                if cr.ELEC_NEW.search(r.get("type") or "") or cr.METER_TYPES.search(r.get("type") or "")]
    row["_opened"] = max((r.get("opened") or "" for r in recs + siblings), default="")
    row["_dead"] = all(cr.DEAD.search(r.get("status") or "") for r in recs)
    row["url"] = row.get("url") or rec.get("aca") or ""
    row["parcelId"] = row.get("parcelId") or rec.get("parcel") or ""
    row["address"] = row.get("address") or cr.clean_address(rec.get("address") or "")
    row["neighborhood"] = row.get("neighborhood") or rec.get("neighborhood") or ""
    if rec.get("lat") and rec.get("lng") and not row.get("lat"):
        row["lat"], row["lng"] = round(rec["lat"], 6), round(rec["lng"], 6)
    if rec.get("kind") == "predev":
        stage = "Pre-Application"
    else:
        stage = cr.stage_of(rec.get("status") or "")
    if stage:
        row["status"] = stage
    row["date"] = row.get("date") or rec.get("opened") or ""
    return row


def combine(rows):
    """One row per permit: the weekly and monthly reports often list the same
    one. Blanks are filled from the other copy; the monthly report's project
    title wins as the name."""
    out = {}
    for row in rows:
        have = out.get(row["key"])
        if not have:
            out[row["key"]] = row
            continue
        if row.get("_titled") and not have.get("_titled"):
            have["name"], have["_titled"] = row["name"], True
        for k, v in row.items():
            if v not in (None, "", []) and have.get(k) in (None, "", []):
                have[k] = v
        have["source"] = " · ".join(dict.fromkeys(have["source"].split(" · ") + [row["source"]]))
    return list(out.values())


def drop_reason(row, today):
    if JUNK_TITLE.match(row.get("name") or "") or DATEISH.match(row.get("address") or ""):
        return "report total lines"
    if row.get("_dead"):
        return "permits withdrawn, expired or cancelled"
    # A weekly report's date is the day the permit was issued; a monthly
    # report's is only the report's own date.
    active = max(row.get("_opened") or "", row.get("date") or "" if row.get("source", "").startswith("weekly") else "")
    fresh = active >= ACTIVE_SINCE
    if row.get("status") == "Complete" and not fresh:
        return "permits finished before 2026 (filed before Oct. 2025, now final)"
    as_of = row.get("asOf") or row.get("date") or ""
    stale = as_of and as_of < (today - timedelta(days=STALE_DAYS)).isoformat()
    if stale and not fresh:
        return "permits from old report tables, nothing new since 2026"
    return ""


class _Groups:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, i):
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join(self, a, b):
        self.parent[self.find(a)] = self.find(b)


def _point_in_ring(x, y, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            inside = not inside
    return inside


def load_plats(path=PLATS_PATH):
    try:
        with open(path, encoding="utf-8") as handle:
            plats = json.load(handle).get("plats", {})
    except (OSError, ValueError):
        return []
    return [(key, p.get("name") or "", p.get("rings") or []) for key, p in plats.items() if p.get("rings")]


def plat_of(row, plats):
    if not row.get("lat"):
        return None
    for key, name, rings in plats:
        if any(_point_in_ring(row["lng"], row["lat"], ring) for ring in rings):
            return key, name
    return None


def group(rows, plats):
    """Rows -> lists of rows, one list per project."""
    g = _Groups(len(rows))
    smallish = lambda r: r["_kind"] == "attached" or (r["_kind"] == "multi" and (r.get("units") or 0) <= 8)
    first = {}
    for i, r in enumerate(rows):
        keys = []
        if r["_project"]:
            keys.append("name:" + r["_project"].upper())
        if r.get("parcelId"):
            keys.append("parcel:" + r["parcelId"])
        if address_key(r.get("address")):
            keys.append("addr:" + address_key(r["address"]))
        plat = plat_of(r, plats) if smallish(r) else None
        if plat:
            keys.append("plat:" + plat[0])
            r["_plat"] = plat[1]
        for k in keys:
            if k in first:
                g.join(i, first[k])
            else:
                first[k] = i
    # Small attached buildings filed together on the same street; ADUs only
    # when filed one after another (a builder doing a row of them).
    adu = lambda r: r["_kind"] in ("adu", "house_adu")
    for i, a in enumerate(rows):
        if not (smallish(a) or adu(a)) or not seq(a["key"]) or not street_key(a.get("address")):
            continue
        for j in range(i + 1, len(rows)):
            b = rows[j]
            if street_key(a.get("address")) != street_key(b.get("address")):
                continue
            sa, sb = seq(a["key"]), seq(b["key"])
            if not sb or sa[0] != sb[0]:
                continue
            gap = abs(sa[1] - sb[1])
            if (smallish(a) and smallish(b) and gap <= STREET_SEQ) or (adu(a) and adu(b) and gap <= ADU_SEQ):
                g.join(i, j)
    out = {}
    for i, r in enumerate(rows):
        out.setdefault(g.find(i), []).append(r)
    return list(out.values())


def _range_name(members):
    """'2715–2779 E Dalke Ln' for one street, else the first address."""
    streets = {street_key(m.get("address")) for m in members if m.get("address")}
    numbers = sorted(int(n) for m in members for n in re.findall(r"^\s*(\d+)", m.get("address") or ""))
    first = next((m["address"] for m in members if m.get("address")), "")
    if len(streets) == 1 and len(set(numbers)) > 1:
        return f"{numbers[0]}–{numbers[-1]} {re.sub(r'^\s*[\d-]+\s+', '', first)}"
    return first


def merge(members):
    """One list item from a group of permit rows."""
    members.sort(key=lambda r: r["key"])
    kinds = {m["_kind"] for m in members}
    units = [m.get("units") for m in members if m.get("units") is not None]
    costs = [m.get("estCost") for m in members if m.get("estCost")]
    titled = next((m["name"] for m in members if m.get("_titled") and m.get("name")
                   and not DESCRIPTIVE.search(m["name"])), "")
    named = next((m["_project"] for m in members if m["_project"]), "")
    stages = [m.get("status") for m in members if m.get("status") in STAGE_RANK]
    pick = lambda k: next((m[k] for m in members if m.get(k)), "")
    if kinds & {"adu", "house_adu"}:
        # Per address: one house at most (a house permit filed twice is still
        # one house), plus its ADUs.
        homes = 0
        for akey in {address_key(m.get("address")) or m["key"] for m in members}:
            here = [m for m in members if (address_key(m.get("address")) or m["key"]) == akey]
            here_kinds = [m["_kind"] for m in here]
            homes += (1 if {"house", "house_adu"} & set(here_kinds) else 0)
            # A house counted with its ADU and that ADU's own permit are one ADU.
            homes += max(here_kinds.count("adu"), 1 if "house_adu" in here_kinds else 0)
            homes += sum(m.get("units") or 0 for m in here if m["_kind"] in ("multi", "attached"))
        units = [homes]
    plain = lambda n: n and not DESCRIPTIVE.search(n)
    item = {
        "key": members[0]["key"],
        "source": " · ".join(dict.fromkeys(m["source"] for m in members)),
        "permits": sorted({p for m in members for p in m["permits"]}),
        "name": named or titled or (members[0].get("name") if len(members) == 1 and plain(members[0].get("name"))
                                     and not kinds & {"adu", "house_adu"} else _range_name(members)),
        "address": pick("address"),
        "units": sum(units) if units else None,
        "estCost": sum(costs) if costs else None,
        "date": max((m.get("date") or "" for m in members), default=""),
        "status": max(stages, key=STAGE_RANK.get) if stages else pick("status"),
        "description": max((m.get("description") or "" for m in members), key=len),
        "parcelId": pick("parcelId"),
        "reportUrl": pick("reportUrl"),
        "url": pick("url"),
        "neighborhood": pick("neighborhood"),
        # House + ADU only when both are new (two homes); an ADU alone is one.
        "projectType": ("House + ADU" if "house_adu" in kinds or ("adu" in kinds and sum(units) >= 2) else
                        "ADU" if "adu" in kinds else
                        "Townhomes" if "attached" in kinds else ""),
        "onCityMap": any(m.get("onCityMap") for m in members),
    }
    stories = [m["stories"] for m in members if m.get("stories")]
    if stories:
        item["stories"] = max(stories)
    for m in members:
        if m.get("lat"):
            item["lat"], item["lng"] = m["lat"], m["lng"]
            break
    if any(m.get("_plat") for m in members):
        item["plat"] = pick("_plat")
    item["_anchored"] = len(members) == 1 or any(
        len({key(m) for m in members}) == 1 and key(members[0])
        for key in (lambda m: m["_project"].upper(), lambda m: m.get("parcelId") or "",
                    lambda m: address_key(m.get("address"))))
    item["_kinds"] = kinds
    item["_unitsFromText"] = any(m.get("unitsFrom") == "description" for m in members)
    if len(members) > 1:
        item["members"] = [{"permit": m["key"], "address": m.get("address") or "", "units": m.get("units")}
                           for m in members]
    return item


def confidence(item):
    """("sure" | "likely" | "hand", reasons it isn't sure)."""
    if item.get("kind"):
        return "hand", []          # the build's own review items
    hand = []
    if not item.get("lat"):
        hand.append("no pin")
    if item.get("units") is None or "unknown" in item.get("_kinds", ()):
        hand.append("number of homes unknown")
    if hand:
        return "hand", hand
    why = []
    if item.get("partOf"):
        why.append(f"may be part of {item['partOf']['name']}")
    if not item.get("_anchored"):
        why.append("grouped by street or plat")
    if item.get("_unitsFromText"):
        why.append("homes read from the description")
    if not item.get("parcelId"):
        why.append("no parcel")
    if (item.get("units") or 0) < 2 and item.get("projectType") not in ("House + ADU", "ADU"):
        why.append("one home")
    if NOT_NEW.search(f"{item.get('name', '')} {item.get('description', '')}"):
        why.append("may not be new homes")
    if item.get("status") not in STAGE_RANK:
        why.append("stage unknown")
    return ("likely", why) if why else ("sure", [])


def in_scope(members):
    """Lone houses and lone ADUs belong in the map's Houses and ADUs layers
    (houses.py; ADUs since the Dec. 4, 2026 decision), not this list. A house
    with its ADU, or several ADUs grouped as one project, stays."""
    kinds = {m["_kind"] for m in members}
    if kinds <= {"house", "adu"} and len(members) == 1:
        return False
    return bool(kinds - {"house"})


def part_of(item, projects, file=False):
    """A project on the map this item seems to belong to: same parcel, same
    address, or a pin within NEAR_M metres on the same street."""
    parcels = {item.get("parcelId")} - {""}
    akey = address_key(item.get("address"))
    street = street_key(item.get("address"))
    for p in projects:
        pp = set(p.get("parcels") or []) | ({p.get("parcelId")} if p.get("parcelId") else set())
        if parcels & pp or (akey and address_key(p.get("address")) == akey):
            return _match(p, file)
    if file:
        stem = lambda n: re.sub(r"\b(townhouses|townhomes|town homes|apartments)\b", "", (n or "").lower()).strip()
        for p in projects:
            if stem(item.get("name")) and stem(p.get("name")) == stem(item.get("name")):
                return _match(p, file)
        return None
    if item.get("lat") and street:
        for p in projects:
            if (p.get("lat") and street_key(p.get("address")) == street
                    and metres(item["lat"], item["lng"], p["lat"], p["lng"]) <= NEAR_M):
                return _match(p, file)
    # Building permits filed in the same batch as a project's: the city
    # numbers permits in order, so a project's own permits on both sides,
    # a few numbers away, mean the same filing (new streets the address
    # lookup doesn't know yet, like the Vistas' Willy Ln).
    mine = [m for m in (PERMIT_NO.match(n) for n in item.get("permits") or []) if m]
    if mine and len({(m[1], m[2], m[4]) for m in mine}) == 1:
        lo, hi = min(int(m[3]) for m in mine), max(int(m[3]) for m in mine)
        for p in projects:
            nums = [int(m[3]) for m in (PERMIT_NO.match(str(n).upper()) for n in p.get("permitNumbers") or [])
                    if m and (m[1], m[2], m[4]) == (mine[0][1], mine[0][2], mine[0][4])]
            if any(lo - BATCH_SEQ <= n < lo for n in nums) and any(hi < n <= hi + BATCH_SEQ for n in nums):
                return _match(p, file)
    return None


PERMIT_NO = re.compile(r"^([A-Z])(\d{2})(\d{5})([A-Z]{4})$")
BATCH_SEQ = 15                 # "same batch": a project's permits this close on both sides


def _match(p, file):
    """A project on the map ({id, name}), or one of your files the build
    couldn't place ({id, name, file: its GitHub edit link})."""
    if file:
        return {"id": p["id"], "name": p.get("name") or p["id"], "file": p.get("url") or ""}
    return {"id": p["id"], "name": p.get("name") or p["id"]}


# ---------------------------------------------------------------------------
# Phase 2: pins and parcels from outside services, asked once each
# ---------------------------------------------------------------------------

class Lookup:
    """Finds pins and parcels for list items. Every answer is kept in
    data/candidate-cache.json, so each address, pin and parcel is asked about
    once; "not found" is asked again after RECHECK_DAYS. A service that's down
    (it raises) is never recorded as "not found".

    geocode(address) -> (lat, lng, matched) or None
    parcel_at(lat, lng) -> parcel number or None
    parcel_pin(parcel) -> (lat, lng, address) or None"""

    def __init__(self, geocode=None, parcel_at=None, parcel_pin=None, path=CACHE_PATH, today=None, max_new=MAX_NEW):
        self.fns = {"address": geocode, "at": parcel_at, "parcel": parcel_pin}
        self.path, self.max_new = path, max_new
        self.today = (today or date.today()).isoformat()
        self.cutoff = ((today or date.today()) - timedelta(days=RECHECK_DAYS)).isoformat()
        try:
            with open(path, encoding="utf-8") as handle:
                self.cache = json.load(handle)
        except (OSError, ValueError):
            self.cache = {}
        for table in self.fns:
            self.cache.setdefault(table, {})
        self.asked = self.errors = 0
        self.changed = False

    def ask(self, table, key, *args):
        entry = self.cache[table].get(key)
        if entry and (entry.get("value") is not None or entry.get("checked", "") >= self.cutoff):
            return entry.get("value")
        fn = self.fns.get(table)
        if fn is None or self.asked >= self.max_new:
            return None
        self.asked += 1
        try:
            value = fn(*args)
        except Exception:
            self.errors += 1
            return None
        self.cache[table][key] = {"value": list(value) if isinstance(value, tuple) else value, "checked": self.today}
        self.changed = True
        return self.cache[table][key]["value"]

    def locate(self, row):
        """Fill a row's pin and parcel. Notes where the pin came from."""
        if not row.get("lat") and address_key(row.get("address")):
            hit = self.ask("address", " ".join(row["address"].upper().split()), row["address"])
            if hit:
                row["lat"], row["lng"] = round(hit[0], 6), round(hit[1], 6)
                row["pinFrom"] = "address"
        if not row.get("lat") and row.get("parcelId"):
            hit = self.ask("parcel", row["parcelId"], row["parcelId"])
            if hit:
                row["lat"], row["lng"] = round(hit[0], 6), round(hit[1], 6)
                row["pinFrom"] = "parcel"
                row["address"] = row.get("address") or cr.clean_address(hit[2] or "")
        if row.get("lat") and not row.get("parcelId"):
            pin = self.ask("at", f"{row['lat']:.6f},{row['lng']:.6f}", row["lat"], row["lng"])
            if pin:
                row["parcelId"] = pin
                row["parcelFrom"] = "pin"
        return row

    def save(self):
        if self.changed:
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump(self.cache, handle, indent=1, sort_keys=True)


def read_text(row):
    """Homes and stories from the description, when the reports didn't say."""
    text = f"{row.get('description') or ''} {row.get('_notes') or ''}"
    if row.get("units") is None and text.strip():
        units = cr.units_from_notes({"notes": text, "type": ""})
        if units:
            row["units"], row["unitsFrom"] = units, "description"
    stories = STORIES.search(text)
    if stories and 0 < int(stories.group(1)) < 40:
        row["stories"] = int(stories.group(1))
    return row


def load_refs(folder="data"):
    """What else the site knows, by address: incentive contracts (MFTE,
    Parking 2 People, Commercial Conversion) and affordable-housing awards
    (incentives.py's hand-kept and agenda-read CSVs)."""
    refs = {}
    def read(name):
        try:
            with open(os.path.join(folder, name), encoding="utf-8", newline="") as handle:
                return list(csv.DictReader(handle))
        except OSError:
            return []
    names = {"mfte": "MFTE contract", "p2p": "Parking 2 People contract", "conversion": "Commercial Conversion contract"}
    for name in ("incentives.csv", "incentives-from-agendas.csv"):
        for r in read(name):
            if address_key(r.get("address")):
                units = f", {r['units']} homes" if r.get("units") else ""
                when = r.get("date", "")[:7]
                bits = ", ".join(b for b in (when, units.lstrip(", ")) if b)
                label = names.get((r.get("program") or "mfte").lower(), "MFTE contract")
                refs.setdefault(address_key(r["address"]), []).append(
                    {"label": f"{label} ({bits})" if bits else label, "url": r.get("source_url") or ""})
    for r in read("affordable-awards.csv"):
        if address_key(r.get("address")):
            refs.setdefault(address_key(r["address"]), []).append(
                {"label": f"Affordable-housing award: {r.get('project') or r.get('funder')} ({r.get('date', '')[:4]})",
                 "url": r.get("source_url") or ""})
    return refs


def evidence(item, members, refs):
    """What backs an item up, for the chips on /admin/."""
    found = []
    if item.get("onCityMap"):
        found.append({"label": "On the city's permit map"})
    pin_from = next((m.get("pinFrom") for m in members if m.get("pinFrom")), "")
    if item.get("lat") and pin_from:
        found.append({"label": "Pin from the address" if pin_from == "address" else "Pin from the parcel"})
    if item.get("parcelId"):
        found.append({"label": f"Parcel {item['parcelId']}"})
    if item.get("plat"):
        found.append({"label": f"Plat: {item['plat']}"})
    seen = set()
    for m in members:
        for ref in refs.get(address_key(m.get("address")), []):
            if ref["label"] not in seen:
                seen.add(ref["label"])
                found.append(ref)
    checked = max((m.get("_portal") or "" for m in members), default="")
    if checked:
        found.append({"label": f"Read on the city's permit portal ({checked})"})
    if any(m.get("unitsFrom") == "description" for m in members):
        found.append({"label": "Homes read from the description"})
    return found


def finish(rows, records, projects, skipped, review_items=(), plats=None, today=None, lookup=None, refs=None, portal=None):
    """Report rows -> the list, plus a count of what happened to each row.
    rows: dicts with key, permits, name, address, units, estCost, date, asOf,
    status, description, parcelId, reportUrl, url, source; "_titled" when the
    name is the report's own project title."""
    today = today or date.today()
    plats = load_plats() if plats is None else plats
    refs = load_refs() if refs is None else refs
    portal = load_portal() if portal is None else portal
    by_stem = {}
    for rid, r in sorted(records.items()):
        if len(rid) > 8 and r.get("kind") == "building":
            by_stem.setdefault(rid[:8], r)
    by_parcel = {}
    for r in records.values():
        if r.get("parcel"):
            by_parcel.setdefault(r["parcel"], []).append(r)
    read = len(rows)
    rows = combine(rows)
    report = {"rows": read, "permits": len(rows), "dropped": {}, "droppedPermits": {}, "groups": 0, "groupedRows": 0}
    kept = []
    for row in rows:
        fill_from_records(row, records, by_stem, by_parcel)
        fill_from_portal(row, portal)
        row["_kind"] = kind_of(row)
        if row["_kind"] == "house_adu" and (row.get("units") or 0) < 2:
            row["units"] = 2          # the new house and its ADU
        elif row["_kind"] == "adu" and not (row.get("units") or 0) > 0:
            row["units"] = 1          # an ADU added to a house already there
        row["_project"] = project_name(row)
        why = drop_reason(row, today)
        if why:
            report["dropped"][why] = report["dropped"].get(why, 0) + 1
            report["droppedPermits"].setdefault(why, []).append(row["key"])
            continue
        read_text(row)
        if lookup:
            lookup.locate(row)
        kept.append(row)

    items = []
    for members in group(kept, plats):
        if not in_scope(members):
            why = ("lone ADUs (the ADUs layer)" if {m["_kind"] for m in members} == {"adu"}
                   else "detached single-family houses (issue 123)")
            report["dropped"][why] = report["dropped"].get(why, 0) + len(members)
            report["droppedPermits"].setdefault(why, []).extend(m["key"] for m in members)
            continue
        if any(m["key"] in skipped or set(m["permits"]) & skipped for m in members):
            report["dropped"]["projects you skipped"] = report["dropped"].get("projects you skipped", 0) + 1
            continue
        if len(members) > 1:
            report["groups"] += 1
            report["groupedRows"] += len(members)
        item = merge(members)
        item["found"] = evidence(item, members, refs)
        items.append(item)

    unplaced = [{"id": f["key"][5:].lower(), "name": f["name"], "address": f.get("address") or "",
                 "parcelId": f.get("parcelId") or "", "url": f.get("url") or ""}
                for f in review_items if f.get("kind") == "fix" and f["key"].startswith("FILE-")]
    for item in items:
        match = part_of(item, projects) or part_of(item, unplaced, file=True)
        if match:
            item["partOf"] = match
    # The build's own review items, unless an item above already covers them.
    for item in items:
        item["confidence"], item["unsure"] = confidence(item)
        for k in ("_anchored", "_kinds", "_unitsFromText"):
            item.pop(k, None)
    keys = {i["key"] for i in items}
    permits = {p for i in items for p in i["permits"]}
    addresses = {address_key(m.get("address")) for i in items for m in i.get("members") or [i]} - {""}
    for extra in review_items:
        if extra["key"] in keys or (extra.get("kind") not in ("fix", "contract", "orphan") and (
                set(extra.get("permits") or []) & permits or address_key(extra.get("address")) in addresses)):
            continue
        keys.add(extra["key"])
        items.append(dict(extra, confidence="hand", unsure=[]))
    items.sort(key=lambda c: c.get("date") or "", reverse=True)

    report["items"] = len(items)
    report["partOf"] = sum(1 for i in items if i.get("partOf"))
    report["filled"] = {k: sum(1 for i in items if i.get(k)) for k in
                        ("address", "parcelId", "lat", "url", "units", "description", "onCityMap")}
    report["pins"] = {"city permit map": sum(1 for i in items if i.get("lat") and i.get("onCityMap")),
                      "address lookup": sum(1 for i in items if any(f["label"] == "Pin from the address" for f in i.get("found") or [])),
                      "parcel lookup": sum(1 for i in items if any(f["label"] == "Pin from the parcel" for f in i.get("found") or []))}
    if lookup:
        report["lookups"] = {"asked": lookup.asked, "errors": lookup.errors}
    report["confidence"] = {k: sum(1 for i in items if i["confidence"] == k) for k in ("sure", "likely", "hand")}
    report["autoPublish"] = {"on": AUTO_PUBLISH, "reviewBy": REVIEW_BY}
    report["byType"] = {t or "other": sum(1 for i in items if (i.get("projectType") or "") == t)
                        for t in ("House + ADU", "ADU", "Townhomes", "")}
    return items, report


def publish(items, now, anchors_dir=os.path.join("data", "anchors"), edits_dir=os.path.join("data", "edits"),
            log_path=PUBLISHED_PATH):
    """Phase 3: puts each "sure" item on the map, the way /admin/'s Approve
    does (functions/api/project.js): an anchor in data/anchors/<PERMIT>.json
    so the next build makes the project from the city's records, and an edit
    with what the list knows (name, stage, homes, pin). Never twice: an
    anchor that exists means it's on the map or on its way. Each one is
    logged in data/auto-published.json, and the items are marked for /admin/.
    now: a UTC datetime. Returns the items published."""
    log = _load(log_path, [])
    at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for item in items:
        if item.get("kind") or item.get("confidence") != "sure" or not item.get("permits"):
            continue
        permit = item["permits"][0].upper()
        pid = f"city-{permit.lower()}"
        anchor_file = os.path.join(anchors_dir, f"{permit}.json")
        if os.path.exists(anchor_file) or any(e["key"] == item["key"] for e in log):
            continue
        anchor = {"permit": permit, "name": item.get("name") or item.get("address") or permit}
        if len(item["permits"]) > 1:
            anchor["permits"] = [p.upper() for p in item["permits"][1:]]
        for key, to in (("address", "address"), ("parcelId", "parcel"), ("lat", "lat"), ("lng", "lng")):
            if item.get(key) not in (None, ""):
                anchor[to] = item[key]
        anchor.update(added_by=AUTO_BY, added_at=at)
        fields = {"name": anchor["name"], "address": item.get("address"), "description": item.get("description"),
                  "status": item.get("status"), "projectType": item.get("projectType"), "units": item.get("units"),
                  "stories": item.get("stories"), "estCost": item.get("estCost"), "permitUrl": item.get("url"),
                  "lat": item.get("lat"), "lng": item.get("lng"),
                  "sourceUrls": [item["reportUrl"]] if item.get("reportUrl") else None}
        edit = {"project": pid, "permits": [p.upper() for p in item["permits"]], "at": at, "by": AUTO_BY,
                "set": {k: v for k, v in fields.items() if v not in (None, "", [])}, "was": {}, "unset": [],
                "note": "Published on its own from the permit list (issue 124)"}
        folder = os.path.join(edits_dir, at[:4], at[5:7])
        os.makedirs(folder, exist_ok=True)
        os.makedirs(anchors_dir, exist_ok=True)
        with open(os.path.join(folder, f"{at.replace('-', '').replace(':', '')}-{pid}-auto.json"), "w",
                  encoding="utf-8") as handle:
            json.dump(edit, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        with open(anchor_file, "w", encoding="utf-8") as handle:
            json.dump(anchor, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        log.append({"key": item["key"], "projectId": pid, "permits": edit["permits"], "name": anchor["name"],
                    "address": item.get("address") or "", "units": item.get("units"), "at": at})
        out.append(item)
    with open(log_path, "w", encoding="utf-8") as handle:
        json.dump(log, handle, indent=1, ensure_ascii=False)
    return out


def published_rows(items, today, log_path=PUBLISHED_PATH):
    """/admin/'s "Published on their own": what went up in the last
    PUBLISHED_SHOWN_DAYS days, so a wrong one can be taken off the map."""
    since = (today - timedelta(days=PUBLISHED_SHOWN_DAYS)).isoformat()
    by_key = {i["key"]: i for i in items}
    rows = []
    for e in _load(log_path, []):
        if e["at"][:10] < since:
            continue
        if e["key"] in by_key:
            by_key[e["key"]].update(published=e["at"], projectId=e["projectId"])
        else:
            rows.append({"key": e["key"], "name": e["name"], "address": e["address"], "units": e["units"],
                         "permits": e["permits"], "date": e["at"][:10], "confidence": "sure", "unsure": [],
                         "published": e["at"], "projectId": e["projectId"], "source": "published from this list"})
    return rows


AUTO_BY = "the daily build (published on its own, issue 124)"


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def save_report(report, path=REPORT_PATH):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=1, ensure_ascii=False)
