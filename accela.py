"""
Accela exports (issue 158).

The city's permit portal (aca.spokanepermits.org) blocks scripts, but a
person can search it and press "Download results". Those CSV files go in
accela-exports/ (by hand on GitHub, or from /admin/). Each holds one record
type's search results: Commercial Building New, Pre-Development Conference,
SEPA Review, MFTE Incentives and so on. The columns are the search grid only
(date, record number, type, title, description, address, status): no unit
counts, valuations or parcels, so homes come from the description's words.

What the build does with them:
  - Every record ever seen is kept in data/accela-records.json, so an
    export never needs downloading again, and the newest export's status
    wins.
  - The city's permit map (city_records.py) carries only a one-line note per
    permit. full_notes() gives the build the export's whole description, so
    a permit named just "Falls Tower" can still be read as 36 new homes.
  - Housing records the map doesn't have at all go to /admin/'s "To review"
    list (rows()), through the same checks as the permit reports' rows.
  - Homes on projects already on the map follow the trust ladder (fill(),
    trust.py, issue 186), and blank descriptions are filled. A building
    permit's count is used only for a project's one building permit: it's
    often one building's, not the project's.

Incentive records (MFTE, Parking 2 People, Commercial Conversion) are kept
too, for the "Applied" tags to come (issue 158, phase 3).

Standard library only.
"""

import csv
import glob
import json
import os
import re
from datetime import date, datetime, timedelta

import city_records as cr
import trust

FOLDER = "accela-exports"
ARCHIVE = os.path.join("data", "accela-records.json")
SUMMARY = os.path.join("data", "accela-exports.json")    # small, for /admin/
PREDEV_MONTHS = cr.PREDEV_MONTHS     # pre-development meetings and SEPA reviews, then dropped

# Column names as Accela writes them -> ours.
COLUMNS = {"record number": "id", "record type": "type", "date": "date", "project title": "title",
           "project name": "title", "description": "description", "address": "address", "status": "status",
           "expiration": "expires", "expiration date": "expires"}
BUILDING_TYPES = {"Commercial Building New", "Commercial Change of Use", "Commercial Building Addition",
                  "Residential Building Permit"}
INCENTIVE_TYPES = {"MFTE Incentives", "Parking to People", "Incentives"}
# A remodel counts only when it makes new homes.
CONVERSION = re.compile(r"conver|change of use|\bcou\b|creat\w*\s+\d+\s+(?:new\s+)?(?:residential\s+|dwelling\s+|apartment\s+)?units"
                        r"|add(?:ing|s)?\s+\d+\s+(?:new\s+)?(?:residential\s+|dwelling\s+|apartment\s+)?units|new\s+\d+\s+units", re.I)
NOT_HOMES = re.compile(r"garage|hangar|storage|warehouse|hotel|motel|office|\bshell\b|carport|parking|"
                       r"\btenant improvement\b|\bTI\b|kiosk|sign\b", re.I)
# Words that say homes even next to the words above ("apartments over a
# commercial shell", "mixed use with 30 residential units").
HOMES_WORDS = re.compile(r"apartment|residential|dwelling|town ?h|condo|multi-?family|housing|plex\b|cottage", re.I)
TRADE_NOTE = re.compile(r"\*+[^*]*(?:trade|owner/?builder|addressing|civil plans|approved plans|plans? (?:found|under))[^*]*(?:\*+|$)|\*+", re.I)
ADDRESS_TAIL = re.compile(r",?\s*SPOKANE\b.*$|,?\s*AIRWAY HEIGHTS\b.*$", re.I)


def iso(us):
    try:
        return datetime.strptime((us or "").strip(), "%m/%d/%Y").date().isoformat()
    except ValueError:
        return ""


def file_date(path):
    """The day the export was made: RecordList20261204.csv, or a dated name
    from /admin/ (2026-12-04-...), else the file's own time."""
    name = os.path.basename(path)
    m = re.search(r"(20\d{2})-?(\d{2})-?(\d{2})", name)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return date.fromtimestamp(os.path.getmtime(path)).isoformat()


def read_file(path):
    """[record dicts] from one export. Unknown columns are ignored and
    missing ones are blank, so an export with other columns still works."""
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        keys = [COLUMNS.get(h.strip().lower(), "") for h in header]
        out = []
        for row in reader:
            rec = {k: (v or "").strip() for k, v in zip(keys, row) if k}
            if not rec.get("id"):
                continue
            rec["id"] = rec["id"].upper()
            rec["date"] = iso(rec.get("date"))
            rec["address"] = ADDRESS_TAIL.sub("", rec.get("address") or "").strip()
            out.append(rec)
        return out


def update(folder=FOLDER, path=ARCHIVE, summary=SUMMARY):
    """Reads every export into the archive and returns {id: record}. The
    newest export wins for status and words; a record missing from a later
    export (it fell outside that search) is kept as it was."""
    try:
        with open(path, encoding="utf-8") as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        saved = {}
    records, files = saved.get("records", {}), {}
    for f in sorted(glob.glob(os.path.join(folder, "*.csv")), key=lambda p: (file_date(p), p)):
        when = file_date(f)
        rows = read_file(f)
        types = sorted({r.get("type", "") for r in rows} - {""})
        files[os.path.basename(f)] = {"asOf": when, "rows": len(rows), "types": types}
        for r in rows:
            old = records.get(r["id"], {})
            if old and old.get("asOf", "") > when:
                continue
            r["asOf"] = when
            r["firstSeen"] = old.get("firstSeen") or when
            records[r["id"]] = r
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"files": files, "records": records}, handle, indent=0, sort_keys=True, ensure_ascii=False)
    by_type = {}
    for r in records.values():
        t = r.get("type") or "Other"
        newest = by_type.setdefault(t, {"records": 0, "asOf": ""})
        newest["records"] += 1
        newest["asOf"] = max(newest["asOf"], r.get("asOf", ""))
    if summary:
        with open(summary, "w", encoding="utf-8") as handle:
            json.dump({"types": by_type, "files": files}, handle, indent=1, sort_keys=True)
    return records


def text_of(rec):
    return " ".join(x for x in (rec.get("title"), rec.get("description")) if x)


def full_notes(records, exports):
    """Adds each city-map record's whole description from the exports as
    r["fullNotes"]. The build reads homes and housing words from it when
    the map's one-line note doesn't say."""
    n = 0
    for r in records.values():
        e = exports.get(r["id"])
        if e and e.get("description") and len(text_of(e)) > len(r.get("notes") or ""):
            r["fullNotes"] = text_of(e)
            n += 1
    return n


def units_of(rec):
    text = text_of(rec)
    if (NOT_HOMES.search(text) and not HOMES_WORDS.search(text)) or cr.NOT_HOUSING.search(text):
        return None
    return cr.units_from_notes({"notes": text, "type": rec.get("type", "")})


def is_homes(rec):
    """2+ new homes, by the record's own words."""
    t = rec.get("type", "")
    text = text_of(rec)
    if t in INCENTIVE_TYPES or not text:
        return False
    if t == "Commercial Building Remodel" and not CONVERSION.search(text):
        return False
    if t not in BUILDING_TYPES | {"Commercial Building Remodel", "Pre-Development Conference", "SEPA Review"}:
        return False
    units = units_of(rec)
    return bool(units and units >= 2 and cr.is_housing({"notes": text, "type": t}, None))


def stage_of(rec):
    """The stage a record points to, or None when it's dead."""
    status = rec.get("status") or ""
    if cr.DEAD.search(status) or re.match(r"^(void|canceled|cancelled|denied)$", status.strip(), re.I):
        return None
    if rec.get("type") == "Pre-Development Conference":
        return "Pre-Application"            # "Final" = the meeting was held
    if rec.get("type") == "SEPA Review":
        return "Applied"                    # reviewed alongside the permits
    return cr.stage_of(status)


def tidy(text):
    text = TRADE_NOTE.sub(" ", text or "")
    return re.sub(r"\s+", " ", text).strip(" .;-") + ("." if text.strip() else "")


def rows(exports, covered, project_addresses, today=None):
    """Rows for /admin/'s list (candidates.finish) from housing records
    nothing on the map covers. covered(permit) -> bool; project_addresses:
    address keys of projects on the map (an export has no parcel, so the
    address stands in). Pre-development meetings and SEPA reviews older than
    PREDEV_MONTHS are left out: if nothing came of them since, they're
    probably dead."""
    import candidates
    today = today or date.today()
    oldest = (today - timedelta(days=PREDEV_MONTHS * 31)).isoformat()
    out = []
    for rec in exports.values():
        if not is_homes(rec) or covered(rec["id"]):
            continue
        if rec.get("type") in ("Pre-Development Conference", "SEPA Review") and (rec.get("date") or "") < oldest:
            continue
        if candidates.address_key(rec.get("address")) in project_addresses:
            continue
        stage = stage_of(rec)
        title = rec.get("title") or ""
        name = re.sub(r"^SEPA\s*[-–]?\s*", "", title).strip() or cr.nice_case(rec.get("address", ""))
        out.append({
            "key": rec["id"], "source": f"Accela export ({rec.get('type')}, as of {rec.get('asOf')})",
            "permits": [rec["id"]], "name": name, "_titled": bool(title),
            "address": cr.nice_case(rec.get("address", "")), "units": units_of(rec), "estCost": None,
            "date": rec.get("date", ""), "asOf": rec.get("date", ""), "status": stage or "Applied",
            "_dead": stage is None, "description": tidy(rec.get("description")), "parcelId": "", "reportUrl": "",
        })
    return out


def fill(projects, exports):
    """Homes (by the trust ladder) and blank descriptions on projects
    already on the map, from their permits' exported descriptions."""
    n = 0
    for p in projects:
        recs = [exports[x] for x in (p.get("permitNumbers") or []) if x in exports]
        recs += [exports[x["id"]] for x in p.get("permits") or [] if x.get("id") in exports and exports[x["id"]] not in recs]
        if not recs:
            continue
        # The trust ladder (trust.py, issue 186). A pre-development meeting
        # or SEPA review describes the whole project; a building permit's
        # count is used only when it's the project's one building permit
        # (never a sum of guesses), and then it sits higher.
        for r in recs:
            t = r.get("type")
            if t in ("Pre-Development Conference", "SEPA Review"):
                rank = trust.PREDEV if t == "Pre-Development Conference" else trust.SEPA
            elif t in BUILDING_TYPES and sum((x.get("type") or "") in BUILDING_TYPES
                                            for x in p.get("permits") or []) <= 1 and \
                    sum(x.get("type") in BUILDING_TYPES for x in recs) == 1:
                rank = trust.BUILDING if cr.stage_of(r.get("status") or "") in ("Approved", "Complete") \
                    else trust.PLAN_REVIEW
            else:
                continue
            units = units_of(r)
            if units and units >= 2 and trust.put(p, "units", units,
                                                  f"permit description ({r['id']}, from an Accela export)",
                                                  rank, r.get("date", "")):
                n += 1
        if not p.get("description"):
            main = next((r for r in sorted(recs, key=lambda r: (r.get("type") not in BUILDING_TYPES, r.get("date", "")))
                         if len(r.get("description") or "") > 25 and r.get("type") not in INCENTIVE_TYPES), None)
            if main:
                p["description"] = tidy(main["description"])
                n += 1
    return n
