#!/usr/bin/env python3
"""
Housing incentives and affordable-housing awards (issues 72 and 139).

Two hand-kept lists, plus whatever agendas.py reads from uploaded agenda PDFs:

  data/incentives.csv          date, program, term, status, address, units,
                               affordable_units, applicant, project, source_url
                               program: mfte (Multi-Family Tax Exemption, term
                               8, 12 or 20 years), p2p (Parking 2 People) or
                               conversion (Commercial Conversion); status:
                               blank (council approved the conditional
                               contract) or final (certificate issued on
                               final_date; the project is built). record:
                               the city's Accela record numbers, for reference
  data/incentives-from-agendas.csv  the same columns, written by agendas.py
  data/affordable-awards.csv   date, funder, program, project, address,
                               total_units, affordable_units, ami, amount,
                               source_url

The City Council approves each conditional contract before plan review, and
each one states the address and the exact number of homes. Affordable-housing
awards name the project and its income-restricted homes, often a year before
a permit. For each row this module:

  - finds the project it belongs to: same house number + street, or within
    75 m of where the city's address locator puts it, or (awards only) the
    same project name;
  - adds the project's `incentives` list ({program, term, status, date,
    units, affordable, url}), a detail line ("MFTE contract", "Parking 2
    People contract", "Commercial Conversion contract", "Income-restricted
    homes", "Funding"), the source link, and units when units are blank;
  - otherwise, for a contract approved in the last two years (or an award
    still live) with no building permit nearby, publishes a Pre-Application
    project placed by the locator.

Standard library only. Locator answers are cached in the geocache, so each
address is asked about once.
"""

import csv
import math
import os
import re
from datetime import date, datetime

import anchors
import review_queue
import trust

PATHS = [os.path.join("data", "incentives.csv"), os.path.join("data", "incentives-from-agendas.csv")]
AWARDS_PATH = os.path.join("data", "affordable-awards.csv")
COLUMNS = ["date", "program", "term", "status", "final_date", "address", "units", "affordable_units", "applicant", "project",
           "source_url"]
PROGRAMS = {  # program: (detail label, source line, what it is)
    "mfte": ("MFTE contract", "City of Spokane MFTE contract (City Council)", "Multi-Family Tax Exemption"),
    "p2p": ("Parking 2 People contract", "City of Spokane Parking 2 People contract (City Council)",
            "Parking 2 People sales-tax deferral"),
    "conversion": ("Commercial Conversion contract", "City of Spokane Commercial Conversion contract (City Council)",
                   "Commercial Conversion sales-tax deferral"),
}
AWARD_COLUMNS = ["date", "funder", "program", "project", "address", "total_units", "affordable_units", "ami",
                 "amount", "source_url"]
NEAR_M = 75            # a contract this close to a project (same side of the block) is that project
BUILT_M = 30           # a building permit this close means the site already has its permit
LIVE_YEARS = 5         # conditional contracts last 3 years, plus one 2-year extension
PUBLISH_MONTHS = 24    # an unmatched contract older than this is built under another address, or dead
COMPLETE_SINCE = "2026-01-01"   # as build.py: finished projects show from this date (issue 109)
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


def load_incentives(paths=PATHS):
    """Every contract with an address, once: the same contract typed by hand
    and read from an agenda counts once (the hand row wins, being first)."""
    rows, seen = [], set()
    for path in paths:
        for row in read_csv(path):
            program = (row.get("program") or "mfte").strip().lower()
            keys = address_keys(row.get("address"))
            if program not in PROGRAMS or not keys:
                continue
            key = (program, min(keys))
            if key in seen:
                continue
            seen.add(key)
            rows.append(dict(row, program=program, units=to_int(row.get("units")), term=to_int(row.get("term")),
                             affordable_units=to_int(row.get("affordable_units")),
                             status="final" if (row.get("status") or "").lower() == "final" else "approved",
                             _keys=keys))
    return rows


def load_mfte(paths=PATHS):
    return [r for r in load_incentives(paths) if r["program"] == "mfte"]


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
    """A contract's or award's homes, by the trust ladder (trust.py, issue
    186): they replace a pre-development count, never a building permit's."""
    if not units or units < 2:
        return False
    return trust.put(p, "units", units, source, trust.CONTRACT)


def incentive_line(row):
    """'Conditional contract for 113 homes, 8-year exemption; approved Feb. 9, 2026'."""
    years = to_int(row.get("term"))
    if row.get("units"):
        text = f"Conditional contract for {row['units']:,} homes"
    else:
        text = "Conditional contract"
    if years and row.get("program", "mfte") == "mfte":
        text += f", {years}-year exemption"
    if row.get("date"):
        text += f"; approved {nice_date(row['date'])}"
    if row.get("status") == "final":
        text = ("Final certificate issued" if row.get("program", "mfte") == "mfte" else "Completed")
        if years and row.get("program", "mfte") == "mfte":
            text += f", {years}-year exemption"
        if row.get("final_date"):
            text += f"; {nice_date(row['final_date'])}"
    return text


mfte_line = incentive_line


def incentive_entry(row):
    entry = {"program": row["program"], "term": to_int(row.get("term")), "status": row.get("status", "approved"),
             "date": row.get("date", ""), "units": row.get("units"), "affordable": row.get("affordable_units"),
             "url": row.get("source_url", "")}
    if row.get("final_date"):
        entry["finalDate"] = row["final_date"]
    if entry["status"] == "applied":       # an application in the city's permit portal (accela.py)
        entry["record"] = row.get("record", "")
        entry["stage"] = row.get("stage", "conditional")
    return entry


STATUS_RANK = {"applied": 0, "approved": 1, "final": 2}
# A name that's only a street ("Mission Ave") says nothing about which project.
STREET_ONLY = re.compile(r"^(?:[nsew] )?[a-z0-9]+(?: [a-z]+)? (?:st|street|ave|avenue|blvd|dr|rd|way|ct|ln|pl)(?: townhomes| townhouses| duplexes| multifamily| multi family)?$")


def attach(p, row):
    """Put one contract on a project: its incentives entry, detail line, source
    link, and units when blank. Returns a warning, or ''."""
    entry = incentive_entry(row)
    have = p.setdefault("incentives", [])
    same = next((e for e in have if e["program"] == entry["program"]), None)
    newest = lambda e: (STATUS_RANK.get(e.get("status"), 1), e.get("finalDate") or "", e.get("date") or "")
    if same and newest(same) >= newest(entry):
        return ""                        # one entry per program: a final certificate, else the newest contract, else an application
    if same:
        have.remove(same)
    have.append(entry)
    have.sort(key=lambda e: list(PROGRAMS).index(e["program"]))
    if entry["status"] == "applied":
        # No detail line: the page's Incentives section says it. Homes only when blank.
        if row.get("units") and p.get("units") is None:
            _fill_units(p, row["units"], f"city {PROGRAMS[row['program']][2]} application")
        return ""
    label = PROGRAMS[row["program"]][0]
    fields = p.setdefault("fields", [])
    fields[:] = [f for f in fields if f.get("label") != label]
    _insert(fields, {"label": label, "value": incentive_line(row), "kind": "text"})
    if row["program"] == "mfte":
        p["mfteContract"] = {"date": row.get("date", ""), "units": row.get("units"),
                             "exemption": to_int(row.get("term")), "url": row.get("source_url", "")}
    if row.get("applicant"):             # owners.py: Owner when no developer is listed (issue 157)
        p.setdefault("_applicants", []).append(row["applicant"])
    if row.get("source_url") and row["source_url"] not in p.setdefault("sourceUrls", []):
        p["sourceUrls"].append(row["source_url"])
    if row.get("units") and _fill_units(p, row["units"], "city " + label) and not p.get("autoAdded"):
        return f"{p.get('name')}: housing units set to {row['units']:,} from its {label}."
    return ""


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


def apply(projects, records, geocache, geocode, since_for, history, today=None, mfte_rows=None, award_rows=None,
          incentive_rows=None, applied_rows=(), same_as=None):
    """Attach contracts and awards to projects; return (new projects, warnings,
    geocache_changed). same_as: {contract project id: merge} from Same as…
    (anchors.contract_aliases, issue 201)."""
    same_as = same_as or {}
    today = today or date.today()
    cutoff = date(today.year - LIVE_YEARS, today.month, min(today.day, 28)).isoformat()
    publish_from = date(today.year - PUBLISH_MONTHS // 12, today.month, min(today.day, 28)).isoformat()
    rows_in = incentive_rows if incentive_rows is not None else mfte_rows
    rows_in = load_incentives() if rows_in is None else rows_in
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

    # Incentive contracts: MFTE, Parking 2 People, Commercial Conversion
    for row in sorted(rows_in, key=lambda r: r.get("date") or "9999"):
        row.setdefault("program", "mfte")
        row.setdefault("status", "approved")
        place = None
        p = _find(row, everyone + out, None)
        if p is None:
            place = place_of(row)
            p = _find(row, everyone + out, place)
        if p is not None:
            if row.get("date") and row["date"] < cutoff and p.get("status") == "Pre-Application":
                continue                 # lapsed: 5 years and still no permit
            note = attach(p, row)
            if note:
                warnings.append(note)
            continue
        label, source, _ = PROGRAMS[row["program"]]
        units = row.get("units") or 0
        final = row["status"] == "final"
        if units < 2:
            continue
        if final and (row.get("final_date") or "") < COMPLETE_SINCE:
            continue                     # finished before the map's window
        if not final and (row.get("date") or "") < publish_from:
            continue                     # old or undated: built under another address, or not ours
        if place is None:
            review_queue.add(row["program"] + "-" + slug(row["address"]),
                             row.get("project") or f"{row['address']} Multifamily", kind="place",
                             reason=f"city {label}: couldn't find the address. Add it and drop the pin",
                             address=row["address"], units=units, status="Pre-Application",
                             date=row.get("date", ""), url=row.get("source_url", ""))
            continue
        if not final and has_permit(row, place):
            continue                     # a building permit is there: the city records cover it, or it's built
        address = first_address(row["address"])
        alias = same_as.get(row["program"] + "-" + slug(address))
        target = anchors.find_alias(everyone + out, alias) if alias else None
        if target is not None:           # Same as… (issue 201): it's that project's contract
            note = attach(target, row)
            if note:
                warnings.append(note)
            continue
        p = new_project(
            row["program"] + "-" + slug(address), row.get("project") or f"{address} Multifamily", address, place,
            units, "city " + label,
            f"city {label}: final certificate {nice_date(row['final_date'])}" if final
            else f"city {label} approved {nice_date(row.get('date'))}; no building permit yet",
            [{"label": "Source", "value": source, "kind": "text"}],
            row.get("source_url"), since_for, history, row["final_date"] if final else row.get("date", ""),
            stage="Complete" if final else "Pre-Application")
        attach(p, row)
        out.append(p)
        # It may already be on the map under another address: a row on /admin/ (issue 197).
        review_queue.add("contract-" + p["id"], p["name"], kind="contract", project=p["id"],
                         reason=f"added from its city {label}. Already on the map under another address? Hide this one",
                         address=address, units=units, status=p.get("status", ""),
                         date=(row["final_date"] if final else row.get("date", "")) or "", url=row.get("source_url") or "")

    # Applications in the city's permit portal (accela.py, issue 158): an
    # "applied" entry on the project they're for. An approved contract or a
    # final certificate for the same program wins (attach). Never a new
    # project: unmatched recent ones go to /admin/'s list.
    for row in sorted(applied_rows, key=lambda r: r.get("date") or ""):
        if (row.get("date") or "") < cutoff:
            continue                     # 5 years old: lapsed or long since done
        row["_keys"] = address_keys(row.get("address"))
        p = _find(row, everyone + out, None, by_name=True)
        if p is None and row.get("parcels"):
            hits = [x for x in everyone + out
                    if set(row["parcels"]) & ({x.get("parcelId")} | set(x.get("parcels") or []))]
            p = hits[0] if len(hits) == 1 else None
        want = name_key(row.get("project"))
        if p is None and len(want) >= 8 and not STREET_ONLY.match(want):   # "Underhill Townhomes" in "10th Ave Underhill Townhomes"
            hits = [x for x in everyone + out if want in name_key(x.get("name")) or
                    (len(name_key(x.get("name"))) >= 8 and name_key(x.get("name")) in want)]
            p = hits[0] if len(hits) == 1 else None
        recent = (row.get("date") or "") >= publish_from
        if p is None and row["_keys"] and recent:
            p = _find(row, everyone + out, place_of(row))
        if p is not None:
            attach(p, row)
            continue
        if recent and (row.get("units") or 0) >= 2 and row.get("stage") != "final":
            # (A final-certificate application means it's built: off the map
            # because it finished before 2026, or under another address.)
            label = PROGRAMS[row["program"]][2]
            review_queue.add(f"applied-{row['record']}", row.get("project") or row.get("address") or f"{label} application {row['record']}",
                             kind="place", reason=f"{label} application ({row['record']}) in the city's permit portal: "
                             "no project on the map. Add it if it's new housing",
                             address=first_address(row.get("address") or ""), units=row.get("units"),
                             status="Pre-Application", date=row.get("date", ""), permits=(row["record"],),
                             parcel=(row.get("parcels") or [""])[0])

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
                queued = (row.get("date") or "") >= cutoff and (not row["_keys"] or place is None)
                if not queued:     # a queued one is a row on /admin/; the note would only repeat it (issue 197)
                    warnings.append(f"Awards: {row.get('project') or row.get('address')} isn't on the map"
                                    + (" and has no address to place it." if not row["_keys"] else "."))
                if queued:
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
                history, fallback, stage="Pre-Application"):
    p = {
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
    trust.seed(p, "units", trust.CONTRACT)
    return p
