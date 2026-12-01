#!/usr/bin/env python3
"""
MFTE contracts and affordable-housing awards (issue #72, phases 3 and 4).

Two hand-kept lists, plus whatever agendas.py reads from uploaded agenda PDFs:

  data/mfte-contracts.csv      date, address, units, exemption, applicant,
                               project, source_url
  data/mfte-from-agendas.csv   the same columns, written by agendas.py
  data/affordable-awards.csv   date, funder, program, project, address,
                               total_units, affordable_units, ami, amount,
                               source_url

The city approves a conditional MFTE contract before plan review, and each
one states the address and the exact number of homes. Affordable-housing
awards name the project and its income-restricted homes, often a year before
a permit. For each row this module:

  - finds the project it belongs to: same house number + street, or within
    75 m of where the city's address locator puts it, or (awards only) the
    same project name;
  - adds a detail line ("MFTE contract", "Income-restricted homes",
    "Funding"), the source link, and units when units are blank;
  - otherwise, for an MFTE contract or an award with an address that's still
    live and has no building permit nearby, publishes a Pre-Application
    project placed by the locator.

Standard library only. Locator answers are cached in the geocache, so each
address is asked about once.
"""

import csv
import math
import os
import re
from datetime import date, datetime

import review_queue

MFTE_PATHS = [os.path.join("data", "mfte-contracts.csv"), os.path.join("data", "mfte-from-agendas.csv")]
AWARDS_PATH = os.path.join("data", "affordable-awards.csv")
MFTE_COLUMNS = ["date", "address", "units", "exemption", "applicant", "project", "source_url"]
AWARD_COLUMNS = ["date", "funder", "program", "project", "address", "total_units", "affordable_units", "ami",
                 "amount", "source_url"]
NEAR_M = 75            # a contract this close to a project (same side of the block) is that project
BUILT_M = 30           # a building permit this close means the site already has its permit
LIVE_YEARS = 5         # conditional contracts last 3 years, plus one 2-year extension
AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]


def read_csv(path):
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(handle)]
    except OSError:
        return []


def to_int(value):
    try:
        return int(str(value).replace(",", "").replace("$", "").split(".")[0])
    except (TypeError, ValueError):
        return None


def nice_date(iso):
    try:
        d = datetime.fromisoformat(iso).date()
    except (TypeError, ValueError):
        return iso or ""
    return f"{AP_MONTHS[d.month - 1]} {d.day}, {d.year}"


def address_keys(text):
    """'1777 E Upriver Dr; 1841 E Upriver Dr' -> {'1777 E UPRIVER', '1841 E UPRIVER'}."""
    keys = set()
    for part in re.split(r"\s*(?:;|&|\band\b|,)\s*", text or ""):
        m = re.match(r"^\s*(\d+)(?:-\d+)?\s+([NSEW])\.?\s+([A-Za-z0-9]+)", part)
        if m:
            keys.add(f"{m.group(1)} {m.group(2).upper()} {m.group(3).upper()}")
    return keys


def name_key(text):
    text = re.sub(r"[^a-z0-9 ]", " ", (text or "").lower())
    text = re.sub(r"\b(the|apartments?|homes|housing|project|building|phase \w+)\b", " ", text)
    return " ".join(text.split())


def metres(a, b):
    lat1, lng1 = a
    lat2, lng2 = b
    k = math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot((lat2 - lat1) * 111_320, (lng2 - lng1) * 111_320 * k)


def first_address(text):
    return re.split(r"\s*(?:;|&)\s*", text or "")[0].strip()


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:50]


PARCELS = "https://gismo.spokanecounty.org/arcgis/rest/services/Assessor/Parcels/MapServer/0/query"


def county_address(address, get=None):
    """(lat, lng, address) of the county parcel whose site address starts with
    the same house number, direction and street, when exactly one does. The
    city's address locator only knows addresses already assigned to a
    building; a parcel slated for apartments usually has one at the county."""
    import json
    import urllib.parse
    import urllib.request

    import net
    from plats import interior_point
    m = re.match(r"^\s*(\d+)\s+([NSEW])\.?\s+([A-Za-z0-9]+)", first_address(address))
    if not m:
        return None
    like = f"{m.group(1)} {m.group(2).upper()} {m.group(3).upper()}"
    params = {"where": f"UPPER(site_address) LIKE '{like} %' OR UPPER(site_address) = '{like}'",
              "outFields": "PID_NUM,site_address", "returnGeometry": "true", "outSR": "4326", "f": "json"}
    if get:
        payload = get(PARCELS, params)
    else:
        request = urllib.request.Request(PARCELS + "?" + urllib.parse.urlencode(params),
                                         headers={"User-Agent": "spokane-in-progress (projects.spokanerising.com)"})
        with net.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    features = payload.get("features") or []
    sites = {(f.get("attributes") or {}).get("PID_NUM") for f in features}
    if len(sites) != 1:
        return None                      # none, or ambiguous (several parcels share the number)
    rings = (features[0].get("geometry") or {}).get("rings") or []
    point = interior_point(rings) if rings else None
    if not point:
        return None
    return point[0], point[1], " ".join(((features[0].get("attributes") or {}).get("site_address") or "").split())


def load_mfte(paths=MFTE_PATHS):
    rows, seen = [], set()
    for path in paths:
        for row in read_csv(path):
            units = to_int(row.get("units"))
            keys = address_keys(row.get("address"))
            if not keys or not units:
                continue
            key = (min(keys), units)
            if key in seen:
                continue                 # the same contract typed by hand and read from an agenda
            seen.add(key)
            rows.append(dict(row, units=units, _keys=keys))
    return rows


def load_awards(path=AWARDS_PATH):
    rows = []
    for row in read_csv(path):
        if not row.get("project") and not row.get("address"):
            continue
        rows.append(dict(row, _keys=address_keys(row.get("address")),
                         total_units=to_int(row.get("total_units")),
                         affordable_units=to_int(row.get("affordable_units")),
                         amount=to_int(row.get("amount"))))
    return rows


def _point(p):
    if isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lng"), (int, float)):
        return p["lat"], p["lng"]
    return None


def _locate(address, geocache, geocode):
    """(lat, lng, matched) from the cache or the city's locator; None if neither."""
    key = "address:" + re.sub(r"\s+", " ", first_address(address).upper())
    if key in geocache:
        hit = geocache[key]
        return (hit["lat"], hit["lng"], hit["address"]), False
    found = geocode(first_address(address)) if geocode else None
    if found:
        geocache[key] = {"lat": found[0], "lng": found[1], "address": found[2]}
        return found, True
    return None, False


def _find(row, projects, place, by_name=False):
    for p in projects:
        if row["_keys"] & address_keys(p.get("address")):
            return p
    if by_name and row.get("project"):
        want = name_key(row["project"])
        for p in projects:
            if want and name_key(p.get("name")) == want:
                return p
    if place:
        near = [(metres(place[:2], _point(p)), p) for p in projects if _point(p)]
        near = [x for x in near if x[0] <= NEAR_M and same_block(row["_keys"], address_keys(x[1].get("address")))]
        if near:
            return min(near, key=lambda x: x[0])[1]
    return None


def same_block(keys, others):
    """A project at '655 N Riverpoint' can be the contract for '643 N
    Riverpoint': same street, same side (odd/even), a few doors apart. Across
    the street (1727 vs 1728 E Hartson) or down the block is another project.
    A project with no address can't be told apart, so nearness alone decides."""
    if not others:
        return True
    for a in keys:
        na, da, sa = a.split(" ", 2)
        for b in others:
            nb, db, sb = b.split(" ", 2)
            if da == db and sa == sb and int(na) % 2 == int(nb) % 2 and abs(int(na) - int(nb)) <= 20:
                return True
    return False


def _insert(fields, field, before=("Permit application", "Source")):
    if any(f.get("label") == field["label"] for f in fields):
        return
    at = next((i for i, f in enumerate(fields) if f.get("label") in before), len(fields))
    fields.insert(at, field)


def _fill_units(p, units, source):
    if p.get("units") is not None or not units or units < 2:
        return False
    p["units"] = units
    p["unitsSource"] = source
    fields = p.setdefault("fields", [])
    if not any(f.get("label") == "Housing units" for f in fields):
        at = next((i + 1 for i, f in enumerate(fields) if f.get("label") == "Stage"), 0)
        fields.insert(at, {"label": "Housing units", "value": f"{units:,}", "kind": "text"})
    return True


def mfte_line(row):
    years = to_int(row.get("exemption"))
    text = f"Conditional contract for {row['units']:,} homes"
    if years:
        text += f", {years}-year exemption"
    if row.get("date"):
        text += f"; approved {nice_date(row['date'])}"
    return text


def award_lines(rows):
    """'Income-restricted homes' and 'Funding' values for a project's awards."""
    restricted = max((r["affordable_units"] or 0 for r in rows), default=0)
    ami = next((r["ami"] for r in rows if r.get("ami")), "")
    funding = []
    for r in sorted(rows, key=lambda r: r.get("date") or ""):
        bit = " ".join(x for x in [r.get("funder"), r.get("program")] if x)
        if r.get("amount"):
            bit += f" ${r['amount']:,}"
        if r.get("date"):
            bit += f" ({r['date'][:4]})"
        funding.append(bit.strip())
    restricted_text = f"{restricted:,}" + (f" ({ami})" if ami else "") if restricted else ""
    return restricted_text, "; ".join(f for f in funding if f)


def apply(projects, records, geocache, geocode, since_for, history, today=None, mfte_rows=None, award_rows=None):
    """Attach contracts and awards to projects; return (new projects, warnings,
    geocache_changed)."""
    today = today or date.today()
    cutoff = date(today.year - LIVE_YEARS, today.month, min(today.day, 28)).isoformat()
    mfte_rows = load_mfte() if mfte_rows is None else mfte_rows
    award_rows = load_awards() if award_rows is None else award_rows
    built = [((r["lat"], r["lng"]), address_keys(r.get("address"))) for r in records.values()
             if r.get("kind") == "building" and r.get("lat") and r.get("lng")]

    def has_permit(row, place):
        """A building permit at this address, or right on top of where it is."""
        return any(row["_keys"] & keys or metres(place[:2], point) <= BUILT_M for point, keys in built)
    out, warnings, changed = [], [], False
    everyone = projects

    def place_of(row):
        nonlocal changed
        if not row["_keys"]:
            return None
        found, new = _locate(row["address"], geocache, geocode)
        changed = changed or new
        return found

    # MFTE contracts
    for row in sorted(mfte_rows, key=lambda r: r.get("date") or ""):
        place = None
        p = _find(row, everyone + out, None)
        if p is None:
            place = place_of(row)
            p = _find(row, everyone + out, place)
        if p is not None:
            p["mfteContract"] = {"date": row.get("date", ""), "units": row["units"],
                                 "exemption": to_int(row.get("exemption")), "url": row.get("source_url", "")}
            _insert(p.setdefault("fields", []), {"label": "MFTE contract", "value": mfte_line(row), "kind": "text"})
            if row.get("source_url") and row["source_url"] not in p.setdefault("sourceUrls", []):
                p["sourceUrls"].append(row["source_url"])
            if _fill_units(p, row["units"], "city MFTE contract") and not p.get("autoAdded"):
                warnings.append(f"{p.get('name')}: housing units set to {row['units']:,} from its MFTE contract.")
            continue
        if (row.get("date") or "") < cutoff:
            continue
        if place is None:
            warnings.append(f"MFTE: couldn't place the contract for {row['units']} homes at {row['address']}. "
                            "It's in the admin page's list to place by hand.")
            review_queue.add("mfte-" + slug(row["address"]), row.get("project") or f"{row['address']} Multifamily",
                             kind="place", reason="city MFTE contract: couldn't find the address. Add it and drop the pin",
                             address=row["address"], units=row["units"], status="Pre-Application",
                             date=row.get("date", ""), url=row.get("source_url", ""))
            continue
        if has_permit(row, place):
            continue                     # a building permit is there: the city records cover it, or it's built
        address = first_address(row["address"])
        out.append(new_project(
            "mfte-" + slug(address), row.get("project") or f"{address} Multifamily", address, place, row["units"],
            "city MFTE contract", f"city MFTE contract approved {nice_date(row.get('date'))}; no building permit yet",
            [{"label": "MFTE contract", "value": mfte_line(row), "kind": "text"},
             {"label": "Source", "value": "City of Spokane MFTE contract (City Council)", "kind": "text"}],
            row.get("source_url"), since_for, history, row.get("date", "")))
        out[-1]["mfteContract"] = {"date": row.get("date", ""), "units": row["units"],
                                   "exemption": to_int(row.get("exemption")), "url": row.get("source_url", "")}
        warnings.append(f"MFTE: added {out[-1]['name']} ({row['units']} homes) from its contract. "
                        "Hide it in the editor if it's already on the map under another address.")

    # Affordable-housing awards, grouped by the project they belong to
    matched = {}
    for row in award_rows:
        place = None
        p = _find(row, everyone + out, None, by_name=True)
        if p is None and row["_keys"]:
            place = place_of(row)
            p = _find(row, everyone + out, place, by_name=True)
        if p is None:
            if not row["_keys"] or (row.get("date") or "") < cutoff or place is None:
                warnings.append(f"Awards: {row.get('project') or row.get('address')} isn't on the map"
                                + (" and has no address to place it." if not row["_keys"] else "."))
                if (row.get("date") or "") >= cutoff and (not row["_keys"] or place is None):
                    review_queue.add("award-" + slug(row.get("project") or row.get("address") or ""),
                                     row.get("project") or row.get("address") or "", kind="place",
                                     reason="affordable-housing award: no address to place it. Add it and drop the pin",
                                     address=row.get("address") or "", units=to_int(row.get("units")),
                                     status="Pre-Application", date=row.get("date", ""),
                                     url=row.get("source_url", ""))
                continue
            if has_permit(row, place):
                continue
            address = first_address(row["address"])
            units = row["total_units"] or row["affordable_units"]
            if not units or units < 2:
                continue
            p = new_project("award-" + slug(row.get("project") or address), row.get("project") or address, address,
                            place, units, "affordable-housing award",
                            f"{row.get('funder') or 'funding'} award; no building permit yet",
                            [{"label": "Source", "value": "Affordable-housing award", "kind": "text"}],
                            None, since_for, history, row.get("date", ""))
            out.append(p)
        matched.setdefault(id(p), (p, []))[1].append(row)

    for p, rows in matched.values():
        restricted, funding = award_lines(rows)
        fields = p.setdefault("fields", [])
        if restricted:
            _insert(fields, {"label": "Income-restricted homes", "value": restricted, "kind": "text"})
        if funding:
            _insert(fields, {"label": "Funding", "value": funding, "kind": "text"})
        p["incomeRestricted"] = max((r["affordable_units"] or 0 for r in rows), default=0) or None
        for r in rows:
            if r.get("source_url") and r["source_url"] not in p.setdefault("sourceUrls", []):
                p["sourceUrls"].append(r["source_url"])
        _fill_units(p, max((r["total_units"] or 0 for r in rows), default=0), "affordable-housing award")
    return out, warnings, changed


def new_project(pid, name, address, place, units, units_source, stage_source, extra_fields, url, since_for,
                history, fallback):
    stage = "Pre-Application"
    return {
        "id": pid, "name": name, "address": address, "neighborhood": "", "parcelId": "",
        "lat": place[0], "lng": place[1],
        "status": stage, "statusUpdated": since_for(history, pid, stage, fallback),
        "stageSource": stage_source, "lastVerified": fallback,
        "projectType": "Housing" if units >= 10 else "Middle housing",
        "units": units, "unitsSource": units_source, "stories": None, "description": "",
        "permitNumbers": [], "permits": [],
        "drbFile": "", "imageUrl": "", "imageCredit": "", "docUrl": "", "docLabel": "",
        "sourceUrls": [url] if url else [], "autoAdded": True,
        "fields": [{"label": "Stage", "value": stage, "kind": "text"},
                   {"label": "Housing units", "value": f"{units:,}", "kind": "text"}] + extra_fields,
    }
