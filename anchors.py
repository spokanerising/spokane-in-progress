"""Anchors (issue 186): permit numbers that must always be a project.

The city's permit map only covers the last three years, and its pre-
development records are patchy, so some projects the city knows about (in an
Accela export or the monthly report) never come out of the usual steps.
data/anchors.json lists their permit numbers (and data/anchors/<PERMIT>.json
holds one each, from the editor's Add project), and the build makes sure each
one is on the map:

  {"anchors": [
    {"permit": "B23M0059PDEV"},                         the record to build from
    {"permit": "B26M0031PDEV", "address": "3551 W 25th Ave"},   optional help:
    {"permit": "B22M0084PDEV", "parcel": "35191.0101"},          an address, a
    {"permit": "...", "lat": 47.65, "lng": -117.42},             parcel or a point
    {"permit": "B22M0118PDEV", "join": "city-b2404761bldc"},  it IS that project
    {"permit": "B2406223BLDC", "permits": ["B2406224BLDC", ...]}  these are one
    {"permit": "...", "own": true}       you placed it: no joining by distance
    {"permit": "...", "separate": true}  its own project, whatever shares its parcel
  ]}

Merge and Split off (issue 201) write their own files in data/anchors/, each
a list with the time it was made: merge-<time>-<rand>.json joins one
project's permits to another ({"permit", "join"}), split-<time>-<permit>.json
sets a permit apart ({"permit", "separate"}). For each permit the newest
anchor wins, so a merge or split always overrides an older one, and the list
in data/anchors.json (no time) is the oldest of all.

Before the city's projects are built, tag() marks the records of each
anchor's permits as one project's housing, so the usual steps (grouping,
stage, homes by the trust ladder) build it. apply() then catches what those
steps can't: permits the city's map doesn't have.

For each anchor, apply():
  1. A project that already has the permit keeps it. Nothing to do. With
     "join", the permit goes to that project (a duplicate you've decided on).
  2. Otherwise the record's facts are gathered from the city's permit map, the
     Accela exports and the monthly report: name, description, address, stage
     and homes (by the trust ladder, trust.py).
  3. It's placed: the anchor's own point, a pin you set in an edit (picking
     the spot in /admin/ for one that couldn't be placed), its parcel, the
     permit map's point,
     its pin on the last published map, then the address through the city's
     locator and the county's parcels.
  4. Before anything new is made, it's checked against the map: a project
     with the same parcel or address, or within 60 m, IS this project, so the
     permit joins it (and its homes count by the trust ladder). One that
     might be (60 to 150 m away, or within 60 m but at a different street
     address) is listed on /admin/ under To review, and nothing is added
     until you decide. Two different addresses farther apart than 60 m are
     two projects (downtown, the Peyton and the Crescent are 90 m apart).
  5. Otherwise it becomes a project of its own, "city-<permit>".
  Anything that can't be placed goes to /admin/ with the reason. A record
  that expired makes a Stalled project; one withdrawn, void or denied is
  left off (the build notes say so).

Your edits (data/edits/) apply to an anchored project like any other.

Standard library only.
"""
import json
import os
import re
from datetime import date

import accela
import city_records as cr
import review_queue
import trust
from candidates import address_key, metres

PATH = os.path.join("data", "anchors.json")
FOLDER = os.path.join("data", "anchors")
SAME = 60       # metres: within this, it's the same project
MAYBE = 150     # metres: within this, ask


def load(path=PATH, folder=FOLDER):
    """Every anchor, one per permit: data/anchors.json's list, then the files
    in data/anchors/ (one anchor each from the editor's Add project, or a list
    from Merge and Split off). For a permit named more than once the newest
    wins (its "added_at", or its file's "at"); the list has no time, so it's
    the oldest. A newer anchor for a permit also takes it out of an older
    anchor's "permits"."""
    items = []
    try:
        with open(path, encoding="utf-8") as handle:
            items = [("", a) for a in json.load(handle).get("anchors") or []]
    except (OSError, ValueError):
        pass
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                got = json.load(handle)
        except (OSError, ValueError):
            continue
        if isinstance(got.get("anchors"), list):          # Merge or Split off (issue 201)
            extra = {k: got[k] for k in ("via", "into", "intoPermits") if got.get(k)}
            items += [(got.get("at") or "", dict(a, **extra)) for a in got["anchors"] if isinstance(a, dict)]
        else:
            items.append((got.get("added_at") or got.get("at") or "", got))
    best, first = {}, {}          # the newest anchor per permit, kept where the permit first appeared
    for order, (when, a) in enumerate(items):
        permit = (a.get("permit") or "").strip().upper()
        if permit:
            first.setdefault(permit, order)
            if permit not in best or when >= best[permit][0]:
                best[permit] = (when, order, dict(a, permit=permit))
    out = [best[p][2] for p in sorted(best, key=first.get)]
    for a in out:
        if a.get("permits"):
            a["permits"] = [p for p in a["permits"] if p.upper() not in best or best[p.upper()][2] is a]
    return out


def contract_aliases(folder=FOLDER):
    """Same as… (issue 201): a project added from an incentive contract that's
    already on the map under another address. A merge file can name such
    projects in "contracts"; the contract then attaches to the project it's
    merged into, and no project of its own is made (incentives.py). Returns
    {contract project id: {"into", "intoPermits"}}, the newest merge winning."""
    out = {}
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                got = json.load(handle)
        except (OSError, ValueError):
            continue
        for pid in got.get("contracts") or [] if isinstance(got, dict) and got.get("into") else []:
            if pid not in out or (got.get("at") or "") >= out[pid]["at"]:
                out[pid] = {"into": got["into"], "intoPermits": [p.upper() for p in got.get("intoPermits") or []],
                            "at": got.get("at") or ""}
    return out


def find_alias(projects, alias):
    """The project a Same as… merge points at: by its id, or by its permits if the id changed."""
    mine = set(alias.get("intoPermits") or [])
    return next((p for p in projects if p.get("id") == alias["into"]), None) \
        or next((p for p in projects if mine & set(p.get("permitNumbers") or [])), None)


def tag(records, anchors):
    """Marks the city-map records of each anchor's permits (the anchor's own
    and any it lists under "permits") as one project's housing, so the city's
    usual steps group and build them together (city_records.group_records)."""
    def hits(permit):
        return [r for k, r in records.items() if (k == permit or (len(permit) == 8 and k[:8] == permit))
                and r["kind"] in ("building", "predev") and not cr.is_proxy(r)]

    for a in anchors:
        if a.get("join"):
            # Merge (issue 201): with a city project, both sides share a join key, so
            # they're grouped as one and built together. The project's own record
            # is the one its id names. Any other project is joined after it's built (rejoin()).
            target = a["join"]
            own = hits(target[5:].upper()) if target.startswith("city-") else []
            if own:
                for r in own + hits(a["permit"]):
                    r["join_key"] = target
                    r["housing"] = True
            continue
        for permit in [a["permit"]] + [p.upper() for p in a.get("permits") or []]:
            for r in hits(permit):
                r["anchor_key"] = a["permit"]
                r["housing"] = True
                if a.get("separate"):
                    r["separate"] = True     # Split off: grouped by nothing but its anchor


def street(address):
    """'1527 E 15TH AVE, SPOKANE WA 00000 United States' -> '1527 E 15th Ave'.
    Half an address ('7 W', '0 Unassigned Address') is no address."""
    first = (address or "").split(",")[0].strip()
    if not re.match(r"^[1-9]\d*\s+\S+\s+\S+", first) or re.search(r"unassigned", first, re.I):
        return ""
    return cr.clean_address(first)


def facts(permit, records, exports, monthly):
    """What the city's records say about one permit, or None if none do."""
    rec, exp = records.get(permit), exports.get(permit)
    rows = [r for r in monthly.get(permit, []) if (r.get("units") or "").isdigit()]
    row = max(rows, key=lambda r: r.get("as_of") or "") if rows else None
    if not (rec or exp or row):
        return None
    kind = (exp or {}).get("type") or (rec or {}).get("type") or ""
    predev = "PDEV" in permit or "Pre-Development" in kind
    status = (exp or {}).get("status") or (rec or {}).get("status") or ""
    if re.search(r"expired|abandon", status, re.I):
        stage = "Stalled"           # it lapsed; the project may yet come back
    elif cr.DEAD.search(status):
        stage = None                # withdrawn, void, denied: it's off
    elif predev:
        stage = "Pre-Application"
    elif exp:
        stage = accela.stage_of(exp)
    elif rec:
        stage = cr.stage_of(status)
    else:
        stage = "Applied"
    title = (exp or {}).get("title") or (row or {}).get("title") or ""
    text = (exp and accela.text_of(exp)) or (rec or {}).get("fullNotes") or (rec or {}).get("notes") or ""
    offers = []           # (units, source, rank, when)
    if exp and accela.units_of(exp):
        rank = trust.PREDEV if predev else trust.SEPA if "SEPA" in kind else (
            trust.BUILDING if stage in ("Approved", "Complete", "Under Construction") else trust.PLAN_REVIEW)
        offers.append((accela.units_of(exp), f"permit description ({permit}, from an Accela export)",
                       rank, exp.get("date", "")))
    elif rec and cr.units_from_notes({"notes": text, "type": kind}):
        offers.append((cr.units_from_notes({"notes": text, "type": kind}), "permit description",
                       trust.PREDEV if predev else trust.PLAN_REVIEW, rec.get("opened", "")))
    if row:
        offers.append((int(row["units"]), f"city monthly permit report (as of {row['as_of']})",
                       trust.monthly_rank(row), row.get("as_of", "")))
    return {
        "permit": permit, "type": kind, "status": status, "stage": stage,
        "name": cr.nice_case(title) if title.isupper() else title,
        "description": accela.tidy((exp or {}).get("description") or ""),
        "address": street((exp or {}).get("address")) or street((rec or {}).get("address"))
                   or street((row or {}).get("address")),
        "parcel": (rec or {}).get("parcel", ""),
        "point": (rec["lat"], rec["lng"]) if rec and rec.get("lat") and rec.get("lng") else None,
        "opened": (rec or {}).get("opened") or (exp or {}).get("date") or (row or {}).get("as_of") or "",
        "url": (rec or {}).get("aca", ""),
        "offers": offers,
    }


def locate(anchor, found, place, lookup_parcel, geocache=None, previous=(), pins=None):
    """(lat, lng, how) or None. Answers are kept in the geocache (parcel
    numbers bare, addresses as "address:<ADDRESS>"), as the rest of the build
    does, so the lookups run once."""
    geocache = {} if geocache is None else geocache
    try:
        return float(anchor["lat"]), float(anchor["lng"]), "the anchor's own point"
    except (KeyError, TypeError, ValueError):
        pass
    if (pins or {}).get(found["permit"]):
        lat, lng = pins[found["permit"]]
        return lat, lng, "your pin (an edit)"
    pin = anchor.get("parcel") or found["parcel"]
    if pin:
        hit = geocache.get(pin)
        if not hit and lookup_parcel:
            try:
                got = lookup_parcel(pin)
                if got:
                    hit = geocache[pin] = {"lat": got[0], "lng": got[1], "address": got[2]}
            except Exception:
                pass
        if hit:
            return hit["lat"], hit["lng"], f"parcel {pin}"
    if found["point"]:
        return found["point"][0], found["point"][1], "the city's permit map"
    for p in previous:
        if found["permit"] in (p.get("permitNumbers") or []) and p.get("lat") and p.get("lng"):
            return p["lat"], p["lng"], f"its pin on the last map ({p.get('name')})"
    address = anchor.get("address") or found["address"]
    if address:
        key = "address:" + address.upper()
        hit = geocache.get(key)
        if not hit and place:
            got = place(address)
            if got:
                hit = geocache[key] = {"lat": got[0], "lng": got[1], "address": got[2] if len(got) > 2 else address}
        if hit:
            return hit["lat"], hit["lng"], f"address {address}"
    return None


def keys(text):
    return {address_key(part) for part in re.split(r"\s*(?:&| and |/)\s*", text or "")} - {""}


def match(projects, found, point, parcel, address, own=False, separate=False):
    """(project, how) when one IS this project; (project, how) with how
    starting "maybe" when one might be; (None, "") otherwise. own: a project
    you've already placed yourself (a moved project file), so only the same
    parcel or address joins it, never distance. separate: you've said it's
    its own project, so nothing joins it (Kodiak Illinois Apartments and the
    assisted living proposal on the same parcel)."""
    if separate:
        return None, ""
    if own:
        point = None
    mine = keys(address)
    best = None
    for p in projects:
        if parcel and parcel in ({p.get("parcelId")} | set(p.get("parcels") or [])):
            return p, f"same parcel ({parcel})"
        theirs = keys(p.get("address"))
        if mine and mine & theirs:
            return p, f"same address ({p.get('address')})"
        if point and p.get("lat") and p.get("lng"):
            d = metres(point[0], point[1], p["lat"], p["lng"])
            # Two different street addresses are two buildings, unless they're
            # very close (a corner lot's two frontages): then ask.
            reach = (0, SAME) if mine and theirs else (SAME, MAYBE)
            if d <= reach[1] and (best is None or d < best[0]):
                best = (d, p, d <= reach[0])
    if best and best[2]:
        return best[1], f"{best[0]:.0f} m away"
    if best:
        return best[1], f"maybe: {best[0]:.0f} m away"
    return None, ""


def claim(p, found):
    """Adds the permit to a project that IS this one."""
    if found["permit"] not in (p.get("permitNumbers") or []):
        p.setdefault("permitNumbers", []).append(found["permit"])
    if not any(x.get("id") == found["permit"] for x in p.get("permits") or []):
        p.setdefault("permits", []).append({"id": found["permit"], "type": found["type"], "status": found["status"],
                                           "opened": found["opened"], "url": found["url"]})
    for units, source, rank, when in found["offers"]:
        if units >= 2:
            trust.put(p, "units", units, source, rank, when)


def new_project(found, lat, lng, how, since_for, history):
    pid = "city-" + found["permit"].lower()
    stage = found["stage"]
    p = {
        "id": pid, "name": found["name"] or found["address"] or found["permit"],
        "address": found["address"], "neighborhood": "", "parcelId": found["parcel"],
        "lat": lat, "lng": lng, "status": stage,
        "statusUpdated": since_for(history, pid, stage, found["opened"]),
        "stageSource": f"city permit records: {found['type'] or 'record'} {found['permit']} "
                       f"({found['status'] or 'on file'}); anchored, placed by {how}",
        "lastVerified": date.today().isoformat(),
        "projectType": "", "units": None, "unitsSource": "", "stories": None,
        "description": found["description"],
        "permitNumbers": [found["permit"]],
        "permits": [{"id": found["permit"], "type": found["type"], "status": found["status"],
                     "opened": found["opened"], "url": found["url"]}],
        "drbFile": "", "imageUrl": "", "imageCredit": "", "docUrl": "", "docLabel": "",
        "sourceUrls": [], "autoAdded": True,
        "fields": [{"label": "Stage", "value": stage, "kind": "text"}]
                  + ([{"label": "Permit application", "value": found["url"], "kind": "link"}] if found["url"] else [])
                  + [{"label": "Source", "value": "City of Spokane permit records", "kind": "text"}],
    }
    for units, source, rank, when in found["offers"]:
        if units >= 2:
            trust.put(p, "units", units, source, rank, when)
    if p["units"]:
        p["projectType"] = "Housing" if p["units"] >= 10 else "Middle housing"
    return p


def rejoin(projects, anchors, records, exports, monthly):
    """Merge into a project that isn't built from city records (an incentive
    contract, an award, a plat; issue 201): after every project is built, each
    joined permit moves from the project holding it to the one it joins. A
    project left with no permits goes. The joined project is found by its id,
    or by its permits if its id changed. Returns warnings (none yet)."""
    warnings = []
    for a in anchors:
        if not a.get("join"):
            continue
        permit, mine = a["permit"], {p.upper() for p in a.get("intoPermits") or []}
        has = lambda p, n: n in (p.get("permitNumbers") or []) or any(x.get("id") == n for x in p.get("permits") or [])
        target = next((p for p in projects if p.get("id") == a["join"]), None) \
            or next((p for p in projects if any(has(p, n) for n in mine)), None)
        holder = next((p for p in projects if p is not target and has(p, permit)), None)
        if not target or not holder:
            continue
        holder["permitNumbers"] = [n for n in holder.get("permitNumbers") or [] if n != permit]
        holder["permits"] = [x for x in holder.get("permits") or [] if x.get("id") != permit]
        found = facts(permit, records, exports, monthly)
        if found:
            claim(target, found)
        elif permit not in (target.get("permitNumbers") or []):
            target.setdefault("permitNumbers", []).append(permit)
        if not holder["permitNumbers"] and not holder["permits"]:
            projects.remove(holder)       # the build notes say "Now part of ..." (build.left_the_map)
    return warnings


def apply(projects, anchors, records, exports, monthly, place, lookup_parcel, since_for, history,
          geocache=None, previous=(), pins=None):
    """Puts every anchor on the map. Returns (new projects, warnings)."""
    out, warnings = [], []
    for a in anchors:
        permit = a["permit"]
        everything = projects + out
        if any(permit in (p.get("permitNumbers") or []) or any(x.get("id") == permit for x in p.get("permits") or [])
               for p in everything):
            continue
        found = facts(permit, records, exports, monthly)
        joined = next((p for p in everything if a.get("join") and p.get("id") == a["join"]), None)
        if joined and found:
            claim(joined, found)
            continue
        if joined:
            joined.setdefault("permitNumbers", []).append(permit)
            continue
        if not found:
            warnings.append(f"Anchor {permit}: no city record has it (permit map, Accela exports, monthly report).")
            review_queue.add(permit, a.get("name") or permit, kind="place", permits=[permit],
                             reason="Anchored, but no city record has it yet")
            continue
        if found["stage"] is None:
            warnings.append(f"Anchor {permit}: the city's record is {found['status'] or 'closed'}, so it's left off.")
            continue
        address = a.get("address") or found["address"]
        spot = locate(a, found, place, lookup_parcel, geocache, previous, pins)
        p, how = match(everything, found, spot[:2] if spot else None, a.get("parcel") or found["parcel"], address,
                       own=bool(a.get("own")), separate=bool(a.get("separate")))
        if p and not how.startswith("maybe"):
            claim(p, found)
            warnings.append(f"Anchor {permit}: joined {p.get('name')} ({how}).")
            continue
        if p:
            review_queue.add(permit, found["name"] or address or permit, kind="check", permits=[permit],
                             address=address, status=found["stage"], date=found["opened"], url=found["url"],
                             description=found["description"],
                             units=max((o[0] for o in found["offers"]), default=None),
                             reason=f"Anchored; might be {p.get('name')} ({how[7:]}). Add it to that project, "
                                    "or place it as its own")
            continue
        if not spot:
            review_queue.add(permit, found["name"] or address or permit, kind="place", permits=[permit],
                             address=address, status=found["stage"], date=found["opened"], url=found["url"],
                             description=found["description"],
                             units=max((o[0] for o in found["offers"]), default=None),
                             reason="Anchored, but its address couldn't be placed on the map")
            continue
        out.append(new_project(found, spot[0], spot[1], spot[2], since_for, history))
    return out, warnings
