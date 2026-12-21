"""Houses, ADUs and short plats (issue 123).

Every new home counts, not only projects of two or more. The city's permit map
(city_records.py, its own query since issue 123) lists each new detached house and
ADU. This module sorts them, first match wins:

  1. Inside a short plat (SP, or a PUD of 9 lots or fewer; not alterations): part of that
     short plat's project. Every short plat is a project, middle housing, with
     a page, whether or not a building permit has come in yet.
  2. Townhouse / attached permits: not handled here (build.py groups them).
  3. A new house and a new ADU on one permit, or on one parcel within a year:
     one "House + ADU" project of two homes, with a page.
  4. A new ADU on its own (added to an existing home, including one made
     inside an existing building or permitted after the fact): the ADUs layer.
  5. A new detached house (an infill lot or a long-plat lot): the Houses
     layer, one dot at its own address.

Layer homes have no pages and no search entries. They're written to
houses.json, which the map loads only when a layer is switched on, and they
count in every total (see totals()).

Fire rebuilds (permits marked OT-FIRE-26) are counted like any new house, as
the city counts them, and flagged so the card can say so.

Standard library only, like build.py.
"""

import json
import re
from datetime import date, timedelta

import display_tidy
import plats

HOUSES_PATH = "houses.json"
BOUNDARIES_PATH = "boundaries.geojson"

HOUSE = re.compile(r"new\s+sfr|one family house detached|single[- ]family (?:house|home|residence)"
                   r"|\bnew (?:house|home|residence)\b", re.I)
ADU = re.compile(r"\badu\b|accessory dwelling", re.I)
# Work on homes that already exist, or isn't a home: never a new home.
NOT_NEW = re.compile(
    r"alteration to (?:sfr|dwelling)|addition to sfr|repair|\bramp\b|decrease|to sfr\b|sfr to duplex"
    r"|duplex conversion|conversion of sfr|back to garage|adult family|finished basement|show ?room"
    r"|remodel(?!ing\b)(?!.*\badu\b)|legacy co|legaliz|retro", re.I)   # "REMODELING LLC" is a builder's name
ATTACHED = re.compile(r"town ?h|town home|house attached|zero lot|duplex|plex\b", re.I)
# An ADU made inside a building that's already there (a basement, a garage
# loft), or permitted after the work started ("retroactive"), is still a new
# home (Dec. 4, 2026 decision). These win over NOT_NEW; work on an ADU that
# already exists (a repair, a ramp, a remodel, turning one back) doesn't.
ADU_MADE = re.compile(
    r"\b(?:new|create|creating|convert(?:ed|ing)?|conversion|cou)\b.{0,40}\badus?\b"
    r"|\badus?\b.{0,20}\bconversion\b|\bretroactive\b.{0,20}\badu\b|\bbasement adu\b", re.I)
ADU_WORK = re.compile(r"back to garage|\bramp\b|repair|remodel(?!ing\b)|adu to sfr|\bdecrease\b", re.I)
FIRE = re.compile(r"\bot-?fire", re.I)
REISSUE = re.compile(r"(?:finish|complete)\D{0,30}(B\d{7}[A-Z]{4})", re.I)

DEAD = re.compile(r"withdrawn|expired|void|cancel|denied|revoked|closed - |abandon", re.I)
FINAL = re.compile(r"final|completed", re.I)

# "Complete" homes are kept when they finished since Jan. 1, 2026 (the issue 109
# rule). The permit map has no final date, so a finished house counts as
# finished this year when its permit was filed in the last nine months of
# 2025 or later (new houses here take about nine months from permit to
# final). Short plats recorded before 2023 with no building permit since are
# left out (Dec. 1, 2026 decision).
COMPLETE_SINCE = "2026-01-01"
COMPLETE_FILED_SINCE = "2025-04-01"
SHORT_FINAL_SINCE = "2023-01-01"
PAIR_DAYS = 366

SHORT_TYPES = {"SP"}
LONG_TYPES = {"LP", "PUD"}
SHORT_MAX_LOTS = 9

STAGE_ORDER = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete"]


# ---------------------------------------------------------------------------
# One permit
# ---------------------------------------------------------------------------

def kind_of(record):
    """'house', 'adu', 'house+adu' or None for a city permit record."""
    if record.get("type") != "Residential Building Permit":
        return None
    notes = record.get("notes") or ""
    if ATTACHED.search(notes):
        return None
    if NOT_NEW.search(notes):
        made = ADU_MADE.search(notes) and not ADU_WORK.search(notes) and not HOUSE.search(notes)
        return "adu" if made else None
    house, adu = bool(HOUSE.search(notes)), bool(ADU.search(notes))
    if house and adu:
        return "house+adu"
    return "house" if house else "adu" if adu else None


def stage_of(status):
    """A house goes up fast: Issued means under construction."""
    status = (status or "").strip()
    if not status or DEAD.search(status):
        return None
    if FINAL.search(status):
        return "Complete"
    if re.match(r"issued", status, re.I):
        return "Under Construction"
    if re.search(r"approved|ready to issue", status, re.I):
        return "Approved"
    return "Applied"


def homes_of(kind):
    return 2 if kind == "house+adu" else 1


# A plat "alteration" redraws an existing plat's lines; it doesn't divide
# land for new homes.
ALTERATION = re.compile(r"\balteration\b|\balter\b", re.I)


# A plat name that says what or where it is ("Thor Townhomes", "Clark
# 53rd") is kept. One that's only a name ("Jones", "Kahrimanovic"), usually
# the owner's, gives way to the address (the Dec. 1, 2026 naming rule).
PLACE_WORDS = re.compile(
    r"\d|\b(?:ave(?:nue)?|st(?:reet)?|r(?:oa)?d|dr(?:ive)?|ct|court|lane|ln|way|blvd|boulevard|place|pl|park|hill|view"
    r"|town ?(?:home|house)s?|duplex(?:es)?|plex|cottages?|homes|housing|unit lot|subdivision|habitat)\b", re.I)


def plat_sentence(lots, kind, homes):
    """"A two-lot short plat, dividing land for one new home." Numbers in AP
    style, like the rewritten descriptions (issue 204); describe_ai.OURS
    recognizes this sentence so the model leaves it alone."""
    lots_w = display_tidy.ap_number(lots)
    return (f"{display_tidy.article(lots_w).capitalize()} {lots_w}-lot {kind}, dividing land for "
            f"{display_tidy.ap_number(homes)} new {'home' if homes == 1 else 'homes'}.")


def plat_name(site):
    name = site["displayName"].strip(" -–—,")
    if PLACE_WORDS.search(name) or not site.get("address"):
        return name
    return nice_address(site["address"])


def plat_kind(site):
    if site is None or site["type"] in ("SPA", "BSPA") or ALTERATION.search(site.get("name") or ""):
        return None
    if site["type"] in SHORT_TYPES or (site["type"] == "PUD" and 0 < site["lots"] <= SHORT_MAX_LOTS):
        return "short"
    if site["type"] in LONG_TYPES:
        return "long"
    return None


def shown_recently(r, previously_shown=()):
    """Active homes always; finished ones only if they finished this year."""
    return r["stage"] != "Complete" or (r["opened"] or "") >= COMPLETE_FILED_SINCE or r["id"] in previously_shown


# ---------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------

def _inside(x, y, ring):
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1:
            hit = not hit
    return hit


def _in_geometry(lng, lat, geometry):
    polys = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    for poly in polys:
        if poly and _inside(lng, lat, poly[0]) and not any(_inside(lng, lat, h) for h in poly[1:]):
            return True
    return False


def load_areas(path=BOUNDARIES_PATH):
    """[(kind, name, geometry)] from boundaries.geojson."""
    try:
        with open(path, encoding="utf-8") as handle:
            features = json.load(handle).get("features") or []
    except (OSError, ValueError):
        return []
    return [(f["properties"]["kind"], f["properties"]["name"], f["geometry"]) for f in features
            if f.get("geometry") and f.get("properties")]


def area_of(lat, lng, areas):
    hood = district = None
    for kind, name, geometry in areas:
        if kind == "hood" and hood is None and _in_geometry(lng, lat, geometry):
            hood = name
        elif kind == "district" and district is None and _in_geometry(lng, lat, geometry):
            district = name
    return hood, district


def nice_address(text):
    return plats.nice_address(" ".join((text or "").split())) or (text or "").strip()


# ---------------------------------------------------------------------------
# Sorting
# ---------------------------------------------------------------------------

def collect(records, sites, claimed_ids=(), claimed_parcels=()):
    """Today's house and ADU permits, each with its stage, plat and plat kind.
    Leaves out permits a project already lists, permits on a project's
    parcel, dead permits, and the permit a "to finish B…" permit replaces."""
    replaced = set()
    for r in records.values():
        m = REISSUE.search(r.get("notes") or "")
        if m and kind_of(r):
            replaced.add(m.group(1).upper())
    claimed_ids, claimed_parcels = set(claimed_ids), set(claimed_parcels) - {""}
    usable = [s for s in sites if plat_kind(s)]
    out = []
    for r in records.values():
        kind = kind_of(r)
        stage = stage_of(r.get("status"))
        if not kind or not stage or r["id"] in replaced or r["id"] in claimed_ids:
            continue
        if r.get("parcel") in claimed_parcels:
            continue
        site = plats.site_at(r.get("lat"), r.get("lng"), usable, test=lambda s: True)
        out.append({
            "id": r["id"], "kind": kind, "stage": stage, "status": r.get("status", ""),
            "opened": r.get("opened") or "", "parcel": r.get("parcel") or "",
            "address": r.get("address") or "", "lat": r.get("lat"), "lng": r.get("lng"),
            "url": r.get("aca") or "", "fire": bool(FIRE.search(r.get("notes") or "")),
            "site": site, "platKind": plat_kind(site), "record": r,
        })
    return out


OF_TOTAL = re.compile(r"\b\d+ of (\d{1,2})\b", re.I)          # "New Townhouse - 2 of 4"


def finished_attached(records, sites, claimed_ids, homes_in):
    """Finished duplexes and townhomes inside short plats. The usual steps
    leave finished buildings off the map when they weren't on it before, so
    without these a plat whose homes are all built still reads "no building
    permit yet". homes_in(record): homes on a permit, or None (skipped).
    An item's "outOf" is the project's size when the permit says it."""
    claimed_ids = set(claimed_ids)
    usable = [s for s in sites if plat_kind(s) == "short"]
    out = []
    for r in records.values():
        if (r.get("type") != "Residential Building Permit" and r.get("type") != "Commercial Building New"
                or r.get("kind") != "building" or not r.get("housing") or kind_of(r) or r["id"] in claimed_ids
                or stage_of(r.get("status")) != "Complete"):
            continue
        site = plats.site_at(r.get("lat"), r.get("lng"), usable, test=lambda s: True)
        homes = homes_in(r) if site else None
        if not homes:
            continue
        said = OF_TOTAL.search(r.get("fullNotes") or r.get("notes") or "")
        out.append({
            "id": r["id"], "kind": "attached", "homes": homes, "outOf": int(said.group(1)) if said else None,
            "stage": "Complete", "status": r.get("status", ""), "opened": r.get("opened") or "",
            "parcel": r.get("parcel") or "", "address": r.get("address") or "", "lat": r.get("lat"),
            "lng": r.get("lng"), "url": r.get("aca") or "", "fire": False,
            "site": site, "platKind": "short", "record": r,
        })
    return out


def item_homes(item):
    return item.get("homes") or homes_of(item["kind"])


def pair_up(items):
    """House + ADU projects: one permit for both, or a house and an ADU on
    the same parcel filed within a year of each other. Returns (pairs, rest),
    each pair a list of items."""
    pairs, used = [], set()
    by_parcel = {}
    for it in items:
        if it["kind"] == "house+adu":
            pairs.append([it])
            used.add(it["id"])
        elif it["parcel"]:
            by_parcel.setdefault(it["parcel"], []).append(it)
    for group in by_parcel.values():
        houses = sorted((i for i in group if i["kind"] == "house"), key=lambda i: i["opened"])
        adus = sorted((i for i in group if i["kind"] == "adu"), key=lambda i: i["opened"])
        for h in houses:
            for a in adus:
                if a["id"] in used or not h["opened"] or not a["opened"]:
                    continue
                gap = abs(date.fromisoformat(h["opened"]) - date.fromisoformat(a["opened"]))
                if gap <= timedelta(days=PAIR_DAYS):
                    pairs.append([h, a])
                    used.update((h["id"], a["id"]))
                    break
    return pairs, [i for i in items if i["id"] not in used]


def combined_stage(stages):
    """The least advanced stage of a group's homes; "Complete" only when all are."""
    stages = [s for s in stages if s]
    if not stages:
        return None
    if all(s == "Complete" for s in stages):
        return "Complete"
    return max((s for s in stages if s != "Complete"), key=STAGE_ORDER.index)


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

def _permits(items):
    return [{"id": i["id"], "type": i["record"].get("type", ""), "status": i["status"],
             "opened": i["opened"], "url": i["url"]} for i in sorted(items, key=lambda i: (i["opened"], i["id"]))]


def _project(pid, name, items, stage, units, units_source, lat, lng, address, parcel, extra_fields,
             since, description, stage_source):
    permits = _permits(items)
    fields = [{"label": "Stage", "value": stage, "kind": "text"},
              {"label": "Housing units", "value": f"{units:,}", "kind": "text"}]
    fields += extra_fields
    if permits and permits[0]["url"]:
        fields.append({"label": "Permit application", "value": permits[0]["url"], "kind": "link"})
    fields.append({"label": "Source", "value": "City of Spokane permit and plat maps", "kind": "text"})
    return {
        "id": pid, "name": name, "address": address, "neighborhood": "", "parcelId": parcel,
        "lat": lat, "lng": lng, "status": stage, "statusUpdated": since, "stageSource": stage_source,
        "lastVerified": date.today().isoformat(), "units": units, "unitsSource": units_source,
        "stories": None, "description": description,
        "permitNumbers": [p["id"] for p in permits], "permits": permits,
        "drbFile": "", "imageUrl": "", "imageCredit": "", "docUrl": "", "docLabel": "",
        "sourceUrls": [], "autoAdded": True, "fields": fields,
    }


def house_adu_projects(pairs, since_for, history, previously_shown=()):
    out = []
    for items in pairs:
        stage = combined_stage(i["stage"] for i in items)
        if stage == "Complete" and not any(shown_recently(i, previously_shown) for i in items):
            continue
        lead = next((i for i in items if i["kind"] != "adu"), items[0])
        lat, lng = next(((i["lat"], i["lng"]) for i in items if i["lat"] and i["lng"]), (None, None))
        if lat is None:
            continue
        address = nice_address(lead["address"])
        pid = "city-" + lead["id"].lower()
        out.append(_project(
            pid, f"{address} House + ADU" if address else "House + ADU", items, stage, 2,
            "city permit map (a new house and an ADU)", lat, lng, address, lead["parcel"], [],
            since_for(history, pid, stage, max(i["opened"] for i in items)),
            "A new house with an accessory dwelling unit.",
            "city permit map: " + ", ".join(f"{i['id']} {i['status'].lower()}" for i in items)))
    return out


def short_plat_homes(site, items, county_use):
    """(homes, source, estimated). The plat's homes (the city's count, or its
    lots), less a house already on the land that stays; never fewer than the
    new homes permitted so far."""
    base = site["units"] or site["lots"] or 0
    # A plat for duplexes or townhomes (by the city's counts or its name)
    # usually replaces the old house, so its homes are the city's count.
    keeps_house = not plats.qualifies(site) and bool(
        county_use and re.search(r"single unit|two-to-four", county_use, re.I)) and not any(
        i["parcel"] and i["parcel"] == site.get("parcel") for i in items)
    homes = max(base - (1 if keeps_house else 0), 1)
    permitted = sum(item_homes(i) for i in items)
    # "New Townhouse - 1 of 5" on each of five permits: the permits, which
    # outrank a plat (trust.py), say that's all of them.
    whole = bool(items) and all(i.get("outOf") == permitted for i in items)
    if permitted >= homes or whole:
        return permitted, "city permit map (new homes permitted on the plat's lots)", False
    if keeps_house:
        return homes, "city plat map (homes on the plat, less the house already there), estimated", True
    return homes, "city plat map (homes on the plat)", False


def short_sites(sites, items, previous_by_id=None, today=None):
    """The short plats that may become projects today: live plats, plats with
    a building permit on their lots, and ones already on the map."""
    today = today or date.today()
    with_items = {i["site"]["key"] for i in items if i["platKind"] == "short"}
    out = []
    for s in sites:
        if plat_kind(s) != "short":
            continue
        live = s["finalDate"] >= SHORT_FINAL_SINCE if s["finalDate"] else plats.is_live(s, today)
        if live or s["key"] in with_items or ("plat-" + plats.slug(s["displayName"])) in (previous_by_id or {}):
            out.append(s)
    return out


def county_uses(sites, ask):
    """{parcel: county property use} for the parcels under these plats.
    ask: parcel_facts.ask_county. Raises if the county doesn't answer."""
    pins = sorted({s["parcel"] for s in sites if s.get("parcel")})
    out = {}
    for i in range(0, len(pins), 60):
        for pin, reading in ask(pins[i:i + 60]).items():
            if reading.get("use"):
                out[pin] = reading["use"]
    return out


def short_plat_projects(sites, items, projects, since_for, history, county=None, previously_shown=(),
                        previous_by_id=None, today=None):
    """A project for every short plat in the window that no project covers.
    items: the collect() items inside short plats. county: {parcel: use}.
    Returns (projects, ids of the items they took, warnings)."""
    today = today or date.today()
    county = county or {}
    previous_by_id = previous_by_id or {}
    taken, out, warnings = set(), [], []
    inside = {}
    for it in items:
        if it["platKind"] == "short":
            inside.setdefault(it["site"]["key"], []).append(it)
    names = {plats.stem(p.get("name")) for p in projects if plats.stem(p.get("name"))}
    points = [(p["lat"], p["lng"]) for p in projects
              if isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lng"), (int, float))]
    for s in sorted((s for s in sites if plat_kind(s) == "short"), key=lambda s: s["name"]):
        mine = inside.get(s["key"], [])
        pid = "plat-" + plats.slug(s["displayName"])
        if not s["point"]:
            continue
        if any(plats.inside(lng, lat, s["rings"]) for lat, lng in points) or (
                plats.stem(s["name"]) and plats.stem(s["name"]) in names):
            continue                          # a project already covers it (issue 123: homes stay in the layer)
        live_plat = (s["finalDate"] >= SHORT_FINAL_SINCE if s["finalDate"]
                     else plats.is_live(s, today))
        if not live_plat and not mine and pid not in previous_by_id:
            continue
        stages = [i["stage"] for i in mine]
        homes, source, estimated = short_plat_homes(s, mine, county.get(s.get("parcel")))
        built = sum(item_homes(i) for i in mine if i["stage"] == "Complete")
        if mine and built >= homes and all(i["stage"] == "Complete" for i in mine):
            stage = "Complete"
            if not any(shown_recently(i, previously_shown) for i in mine) and pid not in previous_by_id:
                continue
        elif any(st in ("Under Construction", "Complete") for st in stages):
            stage = "Under Construction"
        elif s["finalDate"] or "Approved" in stages:
            stage = "Approved"
        else:
            stage = "Applied"
        if any(o["id"] == pid for o in out):
            pid += "-" + s["type"].lower()
        kind = plats.TYPE_LABEL.get(s["type"], "plat")
        lat, lng = s["point"]
        p = _project(
            pid, plat_name(s), mine, stage, homes, source,
            lat, lng, nice_address(s.get("address")), s.get("parcel", ""),
            [{"label": "Plat", "value": plats.plat_line(s), "kind": "text"}],
            since_for(history, pid, stage, max([i["opened"] for i in mine] + [s["finalDate"] or s["updated"] or ""])),
            plat_sentence(s["lots"], kind, homes) if s["lots"] else "",
            "city plat map: " + ("final plat recorded" if s["finalDate"] else "preliminary plat on file")
            + (f"; {len(mine)} building permit(s) on its lots" if mine else "; no building permit yet"))
        p["shortPlat"] = True
        p["unitsEstimated"] = estimated
        p["plat"] = {"name": s["displayName"], "lots": s["lots"], "type": s["type"], "finalDate": s["finalDate"]}
        out.append(p)
        taken.update(i["id"] for i in mine)
    return out, taken, warnings


# ---------------------------------------------------------------------------
# The layers
# ---------------------------------------------------------------------------

def layer_items(items, taken, previously_shown=()):
    """Houses and ADUs for houses.json: not taken by a project, placed, and
    active or finished this year."""
    out = []
    for it in items:
        if it["id"] in taken or not (it["lat"] and it["lng"]) or it["kind"] == "house+adu":
            continue
        if not shown_recently(it, previously_shown):
            continue
        out.append(it)
    return out


def add_site_facts(items, zoning=None, transit=None):
    """Zoning and the walk to frequent transit for each house and ADU, the
    same lookups projects get (site_facts.py: one zoning query per new map
    point, cached; transit from the saved stop list), so the Zoning and
    Frequent transit filters can include them. Returns warnings."""
    import site_facts
    warnings = []
    for step in (zoning or site_facts.fill_zoning, transit or site_facts.fill_transit):
        try:
            warnings.extend(step(items))
        except Exception as error:   # a missing fact never sinks the build
            warnings.append(f"Houses and ADUs: {error!r}")
    return warnings


def write_layer(items, areas, path=HOUSES_PATH):
    """houses.json: one row per home. No owner or builder names (the city's
    notes carry them, so the notes never leave the build)."""
    rows = []
    for it in sorted(items, key=lambda i: i["id"]):
        hood, district = area_of(it["lat"], it["lng"], areas)
        row = {
            "id": it["id"], "kind": it["kind"], "stage": it["stage"],
            "lat": round(it["lat"], 6), "lng": round(it["lng"], 6),
            "address": nice_address(it["address"]), "url": it["url"], "filed": it["opened"],
            "hood": hood or "", "district": district,
        }
        for key in ("zone", "zoneBase", "zoneGroup", "zoneName", "transitMiles"):
            if it.get(key) not in (None, ""):
                row[key] = it[key]
        if it["platKind"] == "long":
            row["subdivision"] = it["site"]["displayName"]
        if it["fire"]:
            row["rebuild"] = True
        rows.append(row)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write('{"homes": [\n')
        handle.write(",\n".join(json.dumps(r, sort_keys=True, ensure_ascii=False) for r in rows))
        handle.write("\n]}\n")
    return rows


def load_layer(path=HOUSES_PATH):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle).get("homes") or []
    except (OSError, ValueError):
        return []


# ---------------------------------------------------------------------------
# Totals: the one place every page's numbers come from
# ---------------------------------------------------------------------------

def _blank(stages):
    return {s: {"projects": 0, "projectHomes": 0, "houses": 0, "adus": 0, "homes": 0} for s in stages}


def _add(bucket, stage, field, n):
    if stage in bucket:
        bucket[stage][field] += n
        if field != "projects":
            bucket[stage]["homes"] += n


def totals(projects, homes, stages):
    """Homes and projects by stage: citywide, per neighborhood council and per
    council district. homes: the houses.json rows."""
    out = {"city": _blank(stages), "hoods": {}, "districts": {},
           "unknownUnits": sum(1 for p in projects if not (isinstance(p.get("units"), int) and p["units"] > 0))}

    def buckets(hood, district):
        found = [out["city"]]
        if hood:
            found.append(out["hoods"].setdefault(hood, _blank(stages)))
        if isinstance(district, int):
            found.append(out["districts"].setdefault(str(district), _blank(stages)))
        return found

    for p in projects:
        units = p["units"] if isinstance(p.get("units"), int) and p["units"] > 0 else 0
        for b in buckets(p.get("neighborhoodCouncil"), p.get("councilDistrict")):
            _add(b, p.get("status"), "projects", 1)
            _add(b, p.get("status"), "projectHomes", units)
    for h in homes:
        for b in buckets(h.get("hood"), h.get("district")):
            _add(b, h.get("stage"), "adus" if h["kind"] == "adu" else "houses", 1)
    return out
