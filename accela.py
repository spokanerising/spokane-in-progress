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
# Record types the city has renamed: the old name -> today's.
TYPE_NAMES = {"Residential (New, Addition, Alteration or Change of Use)": "Residential Building Permit"}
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
            rec["type"] = TYPE_NAMES.get(rec.get("type", ""), rec.get("type", ""))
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
            text = description_from(recs, homes=project_is_homes(p))
            if text:
                p["description"] = text
                n += 1
    return n


def project_is_homes(p):
    """A project of 2+ homes, whose description must be about homes: a
    pre-development meeting for a drive-thru on the same parcel is another
    phase, not the project (Frequency Apartments, Dec 2026)."""
    return (p.get("units") or 0) >= 2


HOUSING_WORDS = re.compile(r"\b(?:units?|apartments?|dwellings?|homes?|townho\w*|residential|multi-?family|\w*plex(?:es)?"
                           r"|condo\w*|ADUs?)\b", re.I)
NOT_NEW_HOMES = re.compile(r"\b(?:alteration|remodel|renovat\w*|repair|tenant improvement|deck|retaining wall)\b", re.I)
# Side structures whose permits name the apartments they serve ("Bike Storage Shed for Foothills Multi-Family").
ACCESSORY = re.compile(r"\b(?:retaining wall|shed|fenc\w*|carports?|trash enclosure|bike storage)\b", re.I)
BARE_PERMIT = re.compile(r"^[A-Z]\d{7}$")   # the monthly reports' "B2601077", which the exports call B2601077BLDC


def description_from(recs, homes=False):
    """A blank project's description from its permits' exported text: the
    building permits that are about homes, joined with " / " in permit order
    as build.py joins the city's own (display_tidy makes each a sentence), else
    the newest pre-development meeting or SEPA review about homes, else (only
    when homes is False) the first building permit's text, else any record's.
    None if nothing fits."""
    usable = [r for r in recs if len(r.get("description") or "") > 25 and r.get("type") not in INCENTIVE_TYPES]
    housing = [r for r in usable if HOUSING_WORDS.search(r["description"]) and not NOT_NEW_HOMES.match(r["description"])
               and not ACCESSORY.search(r["description"])]
    buildings = [r for r in housing if r.get("type") in BUILDING_TYPES]
    # Townhouses on unit lots get a commercial permit per building and a
    # residential one per home; the building permits alone say it once.
    buildings = [r for r in buildings if r.get("type") != "Residential Building Permit"] or buildings
    if buildings:
        return " / ".join(dict.fromkeys(tidy(r["description"]) for r in sorted(buildings, key=lambda r: r.get("id", ""))[:12]))
    if housing:
        return tidy(max(housing, key=lambda r: r.get("date", ""))["description"])
    if homes:
        return None
    main = next(iter(sorted(usable, key=lambda r: (r.get("type") not in BUILDING_TYPES, r.get("date", "")))), None)
    return tidy(main["description"]) if main else None


def fill_descriptions(projects, exports):
    """Blank descriptions still left after your edits and merges (which can
    add permits), from the exports; fill() has already tried the plain way.
    Permits match exactly, or by the bare number the monthly reports use; a
    project with no matching permit tries the exports at its exact address.
    A description you cleared stays clear."""
    import candidates
    by_base, by_address = {}, {}
    for k, r in exports.items():
        by_base.setdefault(k[:8], []).append(r)
        a = candidates.address_key(r.get("address"))
        if a:
            by_address.setdefault(a, []).append(r)
    n = 0
    for p in projects:
        if (p.get("description") or "").strip() or "description" in (p.get("edited") or []):
            continue
        ids = list(p.get("permitNumbers") or []) + [x.get("id") for x in p.get("permits") or [] if x.get("id")]
        recs = []
        for x in ids:
            for r in [exports[x]] if x in exports else by_base.get(x, []) if BARE_PERMIT.match(x) else []:
                if r not in recs:
                    recs.append(r)
        homes = project_is_homes(p)
        text = description_from(recs, homes)
        if not text:
            key = candidates.address_key(p.get("address"))
            text = description_from(by_address.get(key, []), homes) if key else None
        if text:
            p["description"] = text
            n += 1
    return n


# ---------------------------------------------------------------------------
# Incentive applications (issue 158, phase 3): "Applied" tags.
#
# The exports' incentive records (MFTE Incentives, Parking to People,
# Incentives) are applications. They become "applied" entries; council
# approval and final certificates (incentives.csv, the agendas) stay the only
# source of "approved" and "final".
# ---------------------------------------------------------------------------

STREET = (r"(?:St|Street|Ave|Avenue|Blvd|Boulevard|Dr|Drive|Rd|Road|Ct|Court|Ln|Lane|Way|Pl|Place|"
          r"Pkwy|Parkway|Hwy|Highway|Cir|Circle|Loop|Trl|Trail)\.?")
ADDRESSES = re.compile(rf"\b(\d{{2,5}}(?:\s*(?:,|and|&|,\s*and)\s*\d{{2,5}})*)\s+([NSEW])\.?\s+([A-Za-z0-9]+(?:\s[A-Za-z]+)?)\s+{STREET}(?![a-z])", re.I)
TERM = re.compile(r"\b(8|12|20)\s*-?\s*(?:yr|year)s?\b", re.I)
FINAL = re.compile(r"\bfinal(?:iz\w*)?\b", re.I)
APP_UNITS = re.compile(r"\b(\d{1,4})\s+(?:(?:total|new|permanent|rental|residential|dwelling|apartment|townhome|affordable|market[- ]rate)\s+)*"
                       r"(?:units|homes|apartments|townhomes|townhouses)\b", re.I)


def addresses_in(text):
    """'at 3134 and 3165 N Stuart St' -> '3134 N Stuart St; 3165 N Stuart St'."""
    out = []
    for m in ADDRESSES.finditer(text or ""):
        words = f"{m.group(3)} {m.group(0).rsplit(' ', 1)[-1].rstrip('.')}".split()
        street = m.group(2).upper() + " " + " ".join(w.lower() if w[0].isdigit() else w.capitalize() for w in words)
        for n in re.findall(r"\d{2,5}", m.group(1)):
            out.append(f"{n} {street}")
    return "; ".join(dict.fromkeys(out))


def program_of(rec):
    text = text_of(rec)
    t = rec.get("type")
    if re.search(r"commercial (?:building )?conversion|conversion incentive", text, re.I):
        return "conversion"
    if t == "Parking to People" or re.search(r"parking (?:2|to) people|pavement to people|\bp2p\b", text, re.I):
        return "p2p"
    if t == "MFTE Incentives" or re.search(r"\bmfte\b|multi-?family (?:housing )?(?:property )?tax exemption", text, re.I):
        return "mfte"
    return None


def applications(exports, known=()):
    """Incentive rows (incentives.py's shape) with status "applied", one per
    application record. known: record numbers already in incentives.csv."""
    out = []
    for rec in exports.values():
        if rec.get("type") not in INCENTIVE_TYPES or rec["id"] in known:
            continue
        program = program_of(rec)
        if not program:
            continue
        text = text_of(rec)
        term = TERM.search(text) if program == "mfte" else None
        address = addresses_in(rec.get("description")) or addresses_in(rec.get("title"))
        project = rec.get("title") or ""
        if re.search(r"\b(?:final|conditional|mfte|application|parking (?:2|to) people)\b", project, re.I) or addresses_in(project):
            project = re.sub(r"^.*?\s[-–]\s", "", project) if " - " in project else ""
        units = cr.units_from_notes({"notes": rec.get("description") or "", "type": ""})
        if not units:
            m = APP_UNITS.search(rec.get("description") or "")
            units = int(m.group(1)) if m else None
        out.append({
            "program": program, "term": int(term.group(1)) if term else None, "status": "applied",
            "stage": "final" if FINAL.search(text) else "conditional", "date": rec.get("date", ""),
            "final_date": "", "address": address, "units": units, "affordable_units": None,
            "applicant": "", "project": project.strip(), "source_url": "", "record": rec["id"],
            "parcels": sorted(set(re.findall(r"\b\d{5}\.\d{4}\b", text))),
        })
    return out
