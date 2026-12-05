"""Anchors (issue 186, phase 2): permit numbers that must always be a project.

The city's permit map only covers the last three years, and its pre-
development records are patchy, so some projects the city knows about (in an
Accela export or the monthly report) never come out of the usual steps.
data/anchors.json lists their permit numbers, and the build makes sure each
one is on the map:

  {"anchors": [
    {"permit": "B23M0059PDEV"},                         the record to build from
    {"permit": "B26M0031PDEV", "address": "3551 W 25th Ave"},   optional help:
    {"permit": "B22M0084PDEV", "parcel": "35191.0101"},          an address, a
    {"permit": "...", "lat": 47.65, "lng": -117.42}              parcel or a point
  ]}

For each anchor, apply():
  1. A project that already has the permit keeps it. Nothing to do.
  2. Otherwise the record's facts are gathered from the city's permit map, the
     Accela exports and the monthly report: name, description, address, stage
     and homes (by the trust ladder, trust.py).
  3. It's placed: the anchor's own point, its parcel, the permit map's point,
     then the address through the city's locator and the county's parcels.
  4. Before anything new is made, it's checked against the map: a project
     with the same parcel or address, or within 60 m, IS this project, so the
     permit joins it (and its homes count by the trust ladder). One that
     might be (60 to 150 m away, or within 60 m but at a different street
     address) is listed on /admin/ under To review, and nothing is added
     until you decide. Two different addresses farther apart than 60 m are
     two projects (downtown, the Peyton and the Crescent are 90 m apart).
  5. Otherwise it becomes a project of its own, "city-<permit>".
  Anything that can't be placed, or whose record is withdrawn or void, goes to
  /admin/ with the reason.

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
SAME = 60       # metres: within this, it's the same project
MAYBE = 150     # metres: within this, ask


def load(path=PATH):
    try:
        with open(path, encoding="utf-8") as handle:
            items = json.load(handle).get("anchors") or []
    except (OSError, ValueError):
        return []
    out, seen = [], set()
    for a in items:
        permit = (a.get("permit") or "").strip().upper()
        if permit and permit not in seen:
            seen.add(permit)
            out.append(dict(a, permit=permit))
    return out


def street(address):
    """'1527 E 15TH AVE, SPOKANE WA 00000 United States' -> '1527 E 15th Ave'."""
    return cr.clean_address((address or "").split(",")[0])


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
    if cr.DEAD.search(status) or re.match(r"^(void|canceled|cancelled|denied|withdrawn)$", status.strip(), re.I):
        stage = None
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


def locate(anchor, found, place, lookup_parcel):
    """(lat, lng, how) or None."""
    try:
        return float(anchor["lat"]), float(anchor["lng"]), "the anchor's own point"
    except (KeyError, TypeError, ValueError):
        pass
    pin = anchor.get("parcel") or found["parcel"]
    if pin and lookup_parcel:
        try:
            hit = lookup_parcel(pin)
            if hit:
                return hit[0], hit[1], f"parcel {pin}"
        except Exception:
            pass
    if found["point"]:
        return found["point"][0], found["point"][1], "the city's permit map"
    address = anchor.get("address") or found["address"]
    if address and place:
        hit = place(address)
        if hit:
            return hit[0], hit[1], f"address {address}"
    return None


def keys(text):
    return {address_key(part) for part in re.split(r"\s*(?:&| and |/)\s*", text or "")} - {""}


def match(projects, found, point, parcel, address):
    """(project, how) when one IS this project; (project, how) with how
    starting "maybe" when one might be; (None, "") otherwise."""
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


def apply(projects, anchors, records, exports, monthly, place, lookup_parcel, since_for, history):
    """Puts every anchor on the map. Returns (new projects, warnings)."""
    out, warnings = [], []
    for a in anchors:
        permit = a["permit"]
        everything = projects + out
        if any(permit in (p.get("permitNumbers") or []) or any(x.get("id") == permit for x in p.get("permits") or [])
               for p in everything):
            continue
        found = facts(permit, records, exports, monthly)
        if not found:
            warnings.append(f"Anchor {permit}: no city record has it (permit map, Accela exports, monthly report).")
            review_queue.add(permit, a.get("name") or permit, kind="place", permits=[permit],
                             reason="Anchored, but no city record has it yet")
            continue
        if found["stage"] is None:
            warnings.append(f"Anchor {permit}: the city's record is {found['status'] or 'closed'}, so it's left off.")
            continue
        address = a.get("address") or found["address"]
        spot = locate(a, found, place, lookup_parcel)
        p, how = match(everything, found, spot[:2] if spot else None, a.get("parcel") or found["parcel"], address)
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
            warnings.append(f"Anchor {permit}: couldn't be placed ({address or 'no address'}); listed on /admin/.")
            continue
        out.append(new_project(found, spot[0], spot[1], spot[2], since_for, history))
    return out, warnings
