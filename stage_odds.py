#!/usr/bin/env python3
"""
Stage odds (issue 194, phase 0): how often Spokane housing projects move
forward from each stage, measured from the city's own records.

Nothing on the site reads this yet. It writes data/stage-odds.json, and
`python3 stage_odds.py --report` prints the findings as Markdown for the
issue. Phase 3 puts the numbers on project pages.

What it links:
  - Housing pre-development conferences (Accela exports since 2020, plus the
    city's permit map) to later housing building permits: commercial new,
    addition, change of use, conversions, and new residential duplex /
    townhouse / apartment permits.
  - A permit belongs to a pre-dev when they share a project on the map, a
    parcel, or a street address, and the permit was filed no more than a
    week before the meeting.

Known gaps (each makes the rates a floor, not a ceiling):
  - Residential building permits (duplexes, townhouses, small plexes) come
    only from the city's permit map, which starts in Nov. 2023. Older small
    projects can't be linked until someone exports Residential Building
    Permit from Accela.
  - Accela exports carry no parcel, so an export-only record links by
    address unless the city's map also has it.
  - Exports have no issue date, so "issued within N years" can't be
    measured for building permits: only whether they were issued at all.

Standard library only.
"""

import os
import re
import statistics
import sys
from datetime import date, timedelta

import accela
import city_records as cr

OUT = os.path.join("data", "stage-odds.json")
STALL_MONTHS = 18
WINDOWS = (1, 2, 3)              # years after the meeting
MIN_GROUP = 30                   # fewer than this and a number isn't published
EARLY_DAYS = 7                   # a permit filed this long before the meeting still counts

BUILDING_TYPES = accela.BUILDING_TYPES
SINGLE_HOUSE = re.compile(r"\bSFR\b|single[- ]family (?:home|house|residence|dwelling)|one family house", re.I)
MULTI = re.compile(r"duplex|plex\b|town ?h|apartment|multi[- ]?family|units|condo|cottage|row ?house|stacked", re.I)
# A remodel that builds out apartments ("Collins Apartments Phase 1 - 2nd & 3rd floor build out").
BUILD_OUT = re.compile(r"apartments?\b.{0,40}\b(?:build ?-?out|buildout|floor build)|\b(?:build ?-?out|create)\b.{0,30}\b(?:apartments|units|dwelling)", re.I)
REPAIR = re.compile(r"remodel|basement|egress|repair|re-?roof|siding|windows?\b|\*\*void", re.I)
STREET_WORDS = {"AVENUE": "AVE", "AV": "AVE", "STREET": "ST", "ROAD": "RD", "DRIVE": "DR", "BOULEVARD": "BLVD",
                "LANE": "LN", "COURT": "CT", "PLACE": "PL", "PARKWAY": "PKWY", "HIGHWAY": "HWY", "CIRCLE": "CIR"}


def months(days):
    return days / 30.44


def to_date(s):
    try:
        return date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def address_key(address):
    """'1234-1240 N Division St, Spokane WA 99202' -> '1234 N DIVISION ST'.
    None for no house number or number 0 (vacant land: too loose to link)."""
    text = accela.ADDRESS_TAIL.sub("", (address or "").upper())
    text = re.sub(r"\b(?:UNIT|APT|STE|SUITE|BLDG|#)\s*\S+", "", text)
    text = re.sub(r"[.,]", " ", text)
    m = re.match(r"^\s*(\d+)[A-Z]?(?:\s*-\s*\d+[A-Z]?)?\s+(.+?)\s*$", text)
    if not m or int(m.group(1)) == 0:
        return None
    words = [STREET_WORDS.get(w, w) for w in m.group(2).split()]
    return m.group(1) + " " + " ".join(words)


def text_of(rec):
    return " ".join(x for x in (rec.get("title"), rec.get("description"), rec.get("notes"), rec.get("fullNotes")) if x)


def is_housing_predev(rec):
    text = text_of(rec)
    if not text or cr.LEGALIZE.search(text):
        return False
    if SINGLE_HOUSE.search(text) and not MULTI.search(text):
        return False                   # single-family homes stay off the site (issue 72)
    if not cr.HOUSING_WORDS.search(text):
        return False
    # Pre-devs often mention parking, offices or a clubhouse beside the homes,
    # so NOT_HOUSING only rules one out when no plainly-housing word is there.
    return bool(MULTI.search(text) or not cr.NOT_HOUSING.search(text))


def is_housing_building(rec):
    t, text = rec.get("type", ""), text_of(rec)
    if not text:
        return False
    if t == "Residential Building Permit":
        # The title says what it is ("New Duplex"); the long description often
        # mentions an addition or garage beside the new homes.
        short = " ".join(x for x in (rec.get("title"), rec.get("notes")) if x) or text
        if REPAIR.search(short):
            return False
        return cr.kind_of({"type": t, "notes": short}) == "building" and not cr.LEGALIZE.search(text)
    if t == "Commercial Building Remodel":
        if not (accela.CONVERSION.search(text) or cr.REUSE.search(text) or BUILD_OUT.search(text)):
            return False
    elif t not in BUILDING_TYPES:
        return False
    if cr.LEGALIZE.search(text):
        return False
    if re.search(r"\bgarage\b|carport|\bshed\b", text, re.I) and not re.search(r"apartment|dwelling|residential units", text, re.I):
        return False
    return bool(cr.HOUSING_WORDS.search(text) or accela.HOMES_WORDS.search(text))


def outcome_of(status):
    """built | issued | approved | applied | dead"""
    status = (status or "").strip()
    if not status or cr.DEAD.search(status) or re.match(r"^(void|canceled|cancelled|denied)$", status, re.I):
        return "dead" if status else "applied"
    if cr.FINAL.match(status):
        return "built"
    if cr.ISSUED.search(status):
        return "issued"
    if cr.APPROVED.search(status):
        return "approved"
    return "applied"


RANK = {"dead": 0, "applied": 1, "approved": 2, "issued": 3, "built": 4}


def load(exports_path=accela.ARCHIVE, city_path=cr.CACHE_PATH, projects_path="projects.json"):
    """Every record by id, newest facts winning, with its keys."""
    exports = cr.load_json(exports_path, {}).get("records", {})
    city = cr.load_json(city_path, {}).get("records", {})
    projects = cr.load_json(projects_path, [])
    projects = projects.get("projects", []) if isinstance(projects, dict) else projects
    records = {}
    for rid, r in exports.items():
        records[rid.upper()] = {"id": rid.upper(), "type": r.get("type", ""), "date": r.get("date"),
                                "status": r.get("status", ""), "address": r.get("address", ""),
                                "title": r.get("title", ""), "description": r.get("description", ""), "parcel": None}
    for rid, r in city.items():
        rid = rid.upper()
        rec = records.setdefault(rid, {"id": rid, "type": r.get("type", ""), "date": r.get("opened"),
                                       "status": r.get("status", ""), "address": r.get("address", ""),
                                       "title": "", "description": ""})
        rec["parcel"] = r.get("parcel") or rec.get("parcel")
        rec["notes"] = r.get("notes", "")
        rec["date"] = rec.get("date") or r.get("opened")
    # An address the city's map has puts an export-only record on its parcel.
    parcel_at = {}
    for rec in records.values():
        k = address_key(rec["address"])
        if k and rec.get("parcel"):
            parcel_at.setdefault(k, rec["parcel"])
    project_of = {}
    for p in projects:
        for pid in p.get("permitNumbers") or []:
            project_of[pid.upper()] = p["id"]
    for rec in records.values():
        rec["addr"] = address_key(rec["address"])
        rec["parcel"] = rec.get("parcel") or parcel_at.get(rec["addr"])
        rec["project"] = project_of.get(rec["id"])
        rec["day"] = to_date(rec["date"])
    add_name_keys(records)
    return records, projects


GENERIC_WORDS = set("""
APARTMENT APARTMENTS APTS MULTI FAMILY MULTIFAMILY TOWNHOME TOWNHOMES TOWNHOUSE TOWNHOUSES HOUSING RESIDENTIAL
BUILDING BUILDINGS BLDG LOFTS LOFT UNITS UNIT HOMES HOUSE HOUSES PLEX PLEXES DUPLEX DUPLEXES TRIPLEX FOURPLEX
FOURPLEXES SIXPLEX COTTAGE COTTAGES CONDO CONDOS PROJECT PHASE STORY MIXED USE NEW PROPOSED DEVELOPMENT ADDITION
REMODEL CONVERSION SENIOR LIVING COMMUNITY CENTER PLAZA PLACE STREET AVENUE NORTH SOUTH EAST WEST SPOKANE OWNER
BUILDER RENOVATION RENOVATIONS SITE LOTS SUBDIVISION SHORT PLAT ATTACHED DETACHED STACKED FLATS GARDEN GARDENS
""".split())


def name_words(rec):
    """Distinctive words of a record's title: 'Collins Building Apartments' -> {'COLLINS'}."""
    words = re.findall(r"[A-Z][A-Z']{3,}", (rec.get("title") or rec.get("notes") or "").upper())
    street = set(re.findall(r"[A-Z]{4,}", rec.get("addr") or ""))
    return {w for w in words if w not in GENERIC_WORDS and w not in street and w not in STREET_WORDS}


def add_name_keys(records):
    """A distinctive title word shared by records at no more than two sites
    links them ('Collins Building Apartments' at 204 S Wall and 'Collins
    Apartments Phase 1' at 701 W 2nd: one corner building)."""
    sites = {}
    placed = [r for r in records.values() if r.get("parcel") or r.get("addr")]
    for r in placed:
        for w in name_words(r):
            sites.setdefault(w, set()).add(r.get("parcel") or r.get("addr"))
    for r in placed:
        r["names"] = {w for w in name_words(r) if len(sites[w]) <= 2}


def keys(rec):
    out = {("name", w) for w in rec.get("names") or ()}
    if rec.get("project"):
        out.add(("project", rec["project"]))
    if rec.get("parcel"):
        out.add(("parcel", rec["parcel"]))
    if rec.get("addr"):
        out.add(("addr", rec["addr"]))
    return out


def link(records):
    """{pre-dev id: {"pre": rec, "permits": [rec...], "repeat": first later pre-dev date}}"""
    predevs = [r for r in records.values() if r["type"] == "Pre-Development Conference" and r["day"]
               and outcome_of(r["status"]) != "dead" and is_housing_predev(r)]
    buildings = [r for r in records.values() if r["day"] and is_housing_building(r)]
    by_key, pre_by_key = {}, {}
    for b in buildings:
        for k in keys(b):
            by_key.setdefault(k, []).append(b)
    for p in predevs:
        for k in keys(p):
            pre_by_key.setdefault(k, []).append(p)
    linked = {}
    for p in predevs:
        found, again = {}, None
        for k in keys(p):
            for b in by_key.get(k, []):
                if b["day"] >= p["day"] - timedelta(days=EARLY_DAYS):
                    found[b["id"]] = b
            for q in pre_by_key.get(k, []):
                if q["id"] != p["id"] and q["day"] > p["day"] and (again is None or q["day"] < again):
                    again = q["day"]
        linked[p["id"]] = {"pre": p, "permits": sorted(found.values(), key=lambda b: b["day"]), "repeat": again,
                           "how": sorted({k[0] for k in keys(p) for b in found.values() if k in keys(b)})}
    return linked, buildings


def rate(hits, n):
    return {"n": n, "moved": hits, "rate": round(hits / n, 3) if n else None, "published": n >= MIN_GROUP}


def measure(records, projects, today=None):
    today = today or date.today()
    linked, buildings = link(records)
    items = list(linked.values())

    def first_permit_days(it):
        return (it["permits"][0]["day"] - it["pre"]["day"]).days if it["permits"] else None

    # Pre-application: share with a building permit within N years, among
    # meetings old enough to have had the whole N years.
    windows = {}
    for y in WINDOWS:
        group = [it for it in items if it["pre"]["day"] <= today - timedelta(days=round(365.25 * y))
                 and it["pre"]["day"].year >= 2020]
        hits = sum(1 for it in group if first_permit_days(it) is not None and first_permit_days(it) <= 365.25 * y)
        windows[str(y)] = rate(hits, len(group))

    cohorts = []
    for year in range(2020, today.year + 1):
        group = [it for it in items if it["pre"]["day"].year == year]
        if not group:
            continue
        row = {"year": year, "n": len(group), "built": 0, "issued": 0, "approved": 0, "applied": 0,
               "permitDead": 0, "noPermit": 0, "repeatPredev": 0}
        for it in group:
            if not it["permits"]:
                row["noPermit"] += 1
                row["repeatPredev"] += 1 if it["repeat"] else 0
                continue
            best = max((outcome_of(b["status"]) for b in it["permits"]), key=RANK.get)
            row["permitDead" if best == "dead" else best] += 1
        row["reachedPermit"] = round(1 - row["noPermit"] / row["n"], 3)
        cohorts.append(row)

    waits = sorted(months(d) for d in (first_permit_days(it) for it in items) if d is not None and d >= 0)
    lag = {"n": len(waits)}
    if waits:
        lag.update({"medianMonths": round(statistics.median(waits), 1),
                    "p80Months": round(waits[min(len(waits) - 1, int(0.8 * len(waits)))], 1),
                    "within18": round(sum(w <= STALL_MONTHS for w in waits) / len(waits), 3)})

    # Stalled while exploring: quiet for 18 months, then a permit later?
    # Only meetings with at least 18 more months of follow-up after stalling.
    stall_days = round(STALL_MONTHS * 30.44)
    old = [it for it in items if it["pre"]["day"] <= today - timedelta(days=2 * stall_days) and it["pre"]["day"].year >= 2020]
    quiet = [it for it in old if not (first_permit_days(it) is not None and first_permit_days(it) <= stall_days)
             and not (it["repeat"] and (it["repeat"] - it["pre"]["day"]).days <= stall_days)]
    revived_permit = sum(1 for it in quiet if it["permits"])
    revived_any = sum(1 for it in quiet if it["permits"] or it["repeat"])

    # Building permits: share ever issued, among housing permits old enough to
    # have been decided (a year or more).
    decided = [b for b in buildings if b["day"] <= today - timedelta(days=365) and b["day"].year >= 2020]
    outcomes = {}
    for b in decided:
        o = outcome_of(b["status"])
        outcomes[o] = outcomes.get(o, 0) + 1
    issued = sum(outcomes.get(o, 0) for o in ("issued", "built"))
    resolved = issued + outcomes.get("dead", 0)

    # Dead building permits followed by a new one on the same site.
    later = 0
    dead = [b for b in decided if outcome_of(b["status"]) == "dead"]
    by_key = {}
    for b in buildings:
        for k in keys(b):
            by_key.setdefault(k, []).append(b)
    for d in dead:
        if any(o["id"] != d["id"] and o["day"] > d["day"] and outcome_of(o["status"]) != "dead"
               for k in keys(d) for o in by_key.get(k, [])):
            later += 1

    to_issue = issue_waits(records)

    return {
        "asOf": today.isoformat(),
        "stallMonths": STALL_MONTHS,
        "minGroup": MIN_GROUP,
        "preApplication": {"windows": windows, "cohorts": cohorts, "waitToPermit": lag,
                           "linkedBy": _linked_by(items)},
        "stalledPreApplication": dict(rate(revived_permit, len(quiet)), anyActivity=revived_any),
        "applied": {"decided": len(decided), "outcomes": outcomes, "waitToIssue": to_issue, "issuedShare": rate(issued, len(decided)),
                    "issuedOfResolved": rate(issued, resolved)},
        "stalledApplied": rate(later, len(dead)),
        "wouldStall": would_stall(projects, records, today),
    }


def issue_waits(records, path=os.path.join("data", "permit-units.csv")):
    """Months from filing to issue, for 2+ home building permits in the weekly
    reports (which start in 2026, so this is recent permits only)."""
    import csv
    waits = []
    try:
        with open(path, encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                r = records.get((row.get("permit") or "").upper())
                try:
                    units = int(row.get("units") or 0)
                    issued = date(*(int(x) for x in (row["issue_date"].split("/")[2], row["issue_date"].split("/")[0],
                                                       row["issue_date"].split("/")[1])))
                except (ValueError, KeyError, IndexError):
                    continue
                if r and r.get("day") and units >= 2 and issued >= r["day"] and is_housing_building(r):
                    waits.append(months((issued - r["day"]).days))
    except OSError:
        pass
    waits.sort()
    out = {"n": len(waits)}
    if waits:
        out.update({"medianMonths": round(statistics.median(waits), 1),
                    "within12": round(sum(w <= 12 for w in waits) / len(waits), 3)})
    return out


def _linked_by(items):
    out = {}
    for it in items:
        for how in it["how"]:
            out[how] = out.get(how, 0) + 1
    return out


def last_activity(p, records):
    days = [to_date(m.get("date")) for m in p.get("milestones") or []]
    days += [to_date(x.get("opened")) for x in p.get("permits") or []]
    for pid in p.get("permitNumbers") or []:
        r = records.get(pid.upper())
        if r and r.get("day"):
            days.append(r["day"])
    days = [d for d in days if d]
    return max(days) if days else None


def would_stall(projects, records, today):
    """Which projects the 18-month rule (and the Applied rule in issue 194's
    decision 3) would mark stalled today."""
    cut = today - timedelta(days=round(STALL_MONTHS * 30.44))
    pre, applied, undated, plats = [], [], [], []
    for p in projects:
        last = last_activity(p, records)
        if p.get("status") == "Pre-Application":
            if last is None:
                undated.append(p["id"])
            elif last < cut:
                pre.append({"id": p["id"], "name": p.get("name"), "units": p.get("units"), "last": last.isoformat()})
        elif p.get("status") == "Applied" and (p.get("stageSource") or "").startswith("city plat map"):
            plats.append(p["id"])      # a preliminary plat runs on its own clock: left alone
        elif p.get("status") == "Applied":
            # Statuses from the city's records, which are fresher than a
            # hand-entered project's own list.
            permits = [records.get(pid.upper()) or {} for pid in p.get("permitNumbers") or []]
            permits = [x for x in permits if x.get("type") in BUILDING_TYPES | {"Residential Building Permit"}]
            statuses = [x.get("status") or "" for x in permits]
            ahead = max((outcome_of(st) for st in statuses), key=RANK.get, default=None)
            if ahead in ("issued", "built"):
                applied.append({"id": p["id"], "name": p.get("name"), "units": p.get("units"),
                                "last": last.isoformat() if last else None,
                                "why": f"the city shows a permit {ahead}: the stage is behind, not stalled"})
                continue
            if not statuses or any(not st for st in statuses):
                if last and last >= cut:
                    continue
                applied.append({"id": p["id"], "name": p.get("name"), "units": p.get("units"),
                                "last": last.isoformat() if last else None,
                                "why": "a permit has no status in the city's records: kept, check by hand"})
                continue
            all_dead = all(outcome_of(st) == "dead" for st in statuses)
            extended = any("extended" in s.lower() for s in statuses)
            if all_dead or (last and last < cut and not extended):
                applied.append({"id": p["id"], "name": p.get("name"), "units": p.get("units"),
                                "last": last.isoformat() if last else None, "why": "all permits dead" if all_dead else "quiet"})
            elif last and last < cut and extended:
                applied.append({"id": p["id"], "name": p.get("name"), "units": p.get("units"),
                                "last": last.isoformat(), "why": "quiet, but a permit was extended: kept"})
    return {"preApplication": pre, "applied": applied, "undatedPreApplication": undated, "appliedPlats": plats}


def pct(x):
    return "n/a" if x is None else f"{round(100 * x)}%"


def report(r):
    pa, lag = r["preApplication"], r["preApplication"]["waitToPermit"]
    lines = [f"## Phase 0 results ({r['asOf']})", "",
             "### Under exploration → building permit", "",
             "| Window | Housing pre-devs with the whole window | Reached a building permit | Share |",
             "|---|---|---|---|"]
    for y, w in pa["windows"].items():
        lines.append(f"| {y} yr | {w['n']} | {w['moved']} | {pct(w['rate'])} |")
    lines += ["", f"Linked by: {', '.join(f'{k} {v}' for k, v in sorted(pa['linkedBy'].items()))}.", "",
              f"Of those that moved, the median wait was **{lag.get('medianMonths')} months**; "
              f"80% filed within {lag.get('p80Months')} months; **{pct(lag.get('within18'))}** within 18 months (n = {lag['n']}).",
              "", "### By year of the meeting (today's status)", "",
              "| Year | Pre-devs | Built | Issued | Approved | Applied | Permit died | No permit | Reached a permit |",
              "|---|---|---|---|---|---|---|---|---|"]
    for c in pa["cohorts"]:
        lines.append(f"| {c['year']} | {c['n']} | {c['built']} | {c['issued']} | {c['approved']} | {c['applied']} | "
                     f"{c['permitDead']} | {c['noPermit']} | {pct(c['reachedPermit'])} |")
    s, a, sa, w = r["stalledPreApplication"], r["applied"], r["stalledApplied"], r["wouldStall"]
    lines += ["", "### Stalled while exploring → permit later", "",
              f"Of {s['n']} meetings quiet for 18 months (with 18+ months of follow-up after), **{s['moved']} ({pct(s['rate'])})** "
              f"later filed a building permit; {s['anyActivity']} had any new filing (permit or another pre-dev).",
              "", "### Applied → issued", "",
              f"Housing building permits filed 2020 to a year ago: {a['decided']}. Today's status: "
              + ", ".join(f"{k} {v}" for k, v in sorted(a["outcomes"].items())) + ".",
              f"Issued (or built): **{pct(a['issuedShare']['rate'])}** of all; {pct(a['issuedOfResolved']['rate'])} of those decided either way.",
              f"Recent permits (issued in 2026, weekly reports): median **{a['waitToIssue'].get('medianMonths')} months** from filing to issue, and "
              f"{pct(a['waitToIssue'].get('within12'))} of those were issued within a year (n = {a['waitToIssue']['n']}; permits never issued aren't in these reports).",
              "", f"Of {sa['n']} housing permits that died, {sa['moved']} ({pct(sa['rate'])}) were followed by a live permit on the same site.",
              "", "### Would stall today", "",
              f"- Under exploration: **{len(w['preApplication'])}** projects, "
              f"{sum(x['units'] or 0 for x in w['preApplication'])} homes ({len(w['undatedPreApplication'])} have no date and are left alone)."]
    lines.append(f"- Applied on a preliminary plat: {len(w['appliedPlats'])} projects, left alone (a plat has its own clock).")
    for x in w["applied"]:
        lines.append(f"- Applied: {x['name']} ({x['units']} homes), last activity {x['last']}: {x['why']}")
    return "\n".join(lines)


def main(argv):
    records, projects = load()
    result = measure(records, projects)
    cr.save_json(OUT, result)
    if "--report" in argv:
        print(report(result))
    else:
        w = result["preApplication"]["windows"]["2"]
        print(f"stage odds: {pct(w['rate'])} of {w['n']} housing pre-devs reached a building permit within 2 years")


if __name__ == "__main__":
    main(sys.argv[1:])
