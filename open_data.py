"""The public data API (issue 335): read-only JSON files under /open-data/v1/,
written from the same edited, deduplicated projects.json and houses.json the
site shows, after the pages are built. No keys, no accounts, no server.

    /open-data/v1/manifest.json        what is in this snapshot, start here
    /open-data/v1/summary.json         citywide homes and projects by stage
    /open-data/v1/projects.json        every project, one compact record each
    /open-data/v1/projects/<id>.json   one project in full
    /open-data/v1/areas.json           neighborhood councils and council districts
    /open-data/v1/homes.json           new houses and ADUs (kept apart from projects)
    /open-data/v1/ids.json             merged and retired project ids
    /open-data/v1/schema.json          JSON Schema for every file
    /open-data/v1/changelog.json       what changed in the contract, by version

Rules of the contract (also in schema.json):
- Every field comes from an allowlist (FIELDS below). Anything else in
  projects.json (notes, photos, news links, owners, edits) never gets out.
- A missing value is null, never "" or 0. Zero means zero.
- Dates are ISO 8601 (YYYY-MM-DD). A date the build inferred says so
  ("estimated": true, or "stageSinceEstimated": true).
- Stages have stable codes (STAGE_CODES); labels may change, codes won't.
- Every file carries the snapshot id. A project's detail file carries its
  "revision", the same one projects.json lists, so a reader can tell a detail
  file from another day's snapshot.
- Nothing is written unless all of it passes validate(); otherwise the last
  good snapshot stays.

    python3 open_data.py     # from the current projects.json and houses.json

Standard library only.
"""

import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone

import branding

ORIGIN = os.environ.get("SITE_ORIGIN", "https://projects.spokanerising.com").rstrip("/")
OUT = os.path.join("open-data", "v1")
SCHEMA_VERSION = "1.0"
LICENSE = {
    "name": "CC BY 4.0",
    "url": "https://creativecommons.org/licenses/by/4.0/",
    "credit": "Spokane in Progress, projects.spokanerising.com, by Anthony Gill",
    "exceptions": "Permit records and links come from the City of Spokane; council and district "
                  "outlines from the City of Spokane. Photos, news articles and city documents are "
                  "not part of this data.",
}

# Stable stage codes. A new stage in brand/brand.json fails validate() until
# it gets a code here.
STAGE_CODES = {
    "Pre-Application": "exploring",
    "Applied": "applied",
    "Approved": "approved",
    "Under Construction": "construction",
    "Complete": "complete",
}
STALLED_CODES = {k["from"]: k["key"] for k in branding.STALLED}   # stalled-exploring, stalled-applied
ALL_CODES = list(STAGE_CODES.values()) + [STALLED_CODES[s] for s in ("Pre-Application", "Applied")]
LABELS = {**{c: branding.STAGE_LABEL[n] for n, c in STAGE_CODES.items()},
          **{k["key"]: k["label"] for k in branding.STALLED}}
# Every stage in order, with its short name and the step it reached (0-4, for a
# progress track; a stalled project reached the step it stalled from).
STAGE_LIST = [{"code": c, "label": LABELS[c], "short": branding.STAGE_SHORT[n], "step": i}
              for i, (n, c) in enumerate(STAGE_CODES.items())]
STAGE_LIST += [{"code": k["key"], "label": k["label"], "short": branding.STAGE_SHORT["Stalled"],
                "step": list(STAGE_CODES).index(k["from"])} for k in branding.STALLED]
# The groups the site reports: under exploration, in the pipeline (the
# headline), built, and the two kinds of stalled.
GROUPS = {
    "exploring": ["exploring"],
    "pipeline": ["applied", "approved", "construction"],
    "complete": ["complete"],
    "stalledExploring": ["stalled-exploring"],
    "stalledApplied": ["stalled-applied"],
}

CHANGELOG = [
    {"version": "1.0", "date": "2026-12-20",
     "changes": ["First version: manifest, summary, projects, project details, areas, homes, ids, schema.",
                 "Project details: descriptionTidiedByAI and cityDescription. Summary: stages (code, label, short name, step)."]},
]
POLICY = ("Within v1, fields are only added, never renamed, removed or changed in meaning. A breaking change "
          "gets a new folder (/open-data/v2/), and v1 keeps updating for at least 90 days after v2 starts.")

# Budgets: the refresh refuses a snapshot past these.
MAX_LIST_BYTES = 1_500_000
MAX_DETAIL_BYTES = 100_000
MAX_FILES = 5000

ROLES = ("Developer", "Architect", "Builder")   # never owners: they can be private people
ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# ---- the allowlist -----------------------------------------------------------
# Field: (JSON types, description). "int|null" etc. Every record must have
# exactly these keys.
S, I, N, B = "string", "integer", "number", "boolean"
STAGE_FIELDS = {"code": ([S], "Stable stage code, one of " + ", ".join(ALL_CODES) + "."),
                "label": ([S], "The stage as the site names it today.")}
PROJECT = {
    "id": ([S], "Stable project id; the page is /p/<id>/."),
    "name": ([S], "Project name."),
    "address": ([S, "null"], "Street address."),
    "url": ([S], "The project's page on the site."),
    "stage": (["object"], "Current stage."),
    "stageSince": ([S, "null"], "Date the project reached its current stage."),
    "stageSinceEstimated": ([B], "true when stageSince was inferred, not read from a record."),
    "units": ([I, "null"], "Homes in the project; null when unknown."),
    "unitsEstimated": ([B], "true when units is an estimate."),
    "buildingType": ([S, "null"], "Building type, e.g. Apartments, Townhomes, Duplex."),
    "middleHousing": ([B], "true for two to six homes on a lot, townhomes and cottages."),
    "stories": ([I, "null"], "Stories above ground; null when unknown."),
    "neighborhoodCouncil": ([S, "null"], "Area id of the neighborhood council (see areas.json), e.g. n/hillyard."),
    "councilDistrict": ([S, "null"], "Area id of the City Council district, e.g. d/1."),
    "lat": ([N], "Latitude (WGS 84)."),
    "lng": ([N], "Longitude (WGS 84)."),
    "parcel": ([S, "null"], "Spokane County parcel number."),
    "firstFiled": ([S, "null"], "Date the first permit was filed."),
    "lastActivity": ([S, "null"], "Date of the latest city filing."),
    "revision": ([S], "Changes whenever anything in this project's detail file changes."),
}
DETAIL = {
    **PROJECT,
    "description": ([S, "null"], "A sentence or two about the project."),
    "descriptionTidiedByAI": ([B], "true when an AI model rewrote the city's permit text into plain English "
                                   "(checked to keep every number and add none). The city's words are in cityDescription."),
    "cityDescription": ([S, "null"], "The city's own permit description, when description is an AI rewrite of it."),
    "zoning": ([S, "null"], "Zoning code."),
    "lotAcres": ([N, "null"], "Lot size in acres."),
    "homesPerAcre": ([N, "null"], "Homes per acre of lot."),
    "milesToFrequentTransit": ([N, "null"], "Walking distance to frequent transit, in miles."),
    "people": (["array"], "Developer, architect and builder: {role, name}."),
    "permits": (["array"], "City permits: {number, type, status, filed, url}."),
    "milestones": (["array"], "Timeline: {date, label, estimated}."),
    "incentives": (["array"], "Tax breaks and programs: {program, term, status, date, units, source}."),
    "sources": (["array"], "Links to the public records behind this project."),
}
PERSON = {"role": ([S], ""), "name": ([S], "")}
PERMIT = {"number": ([S], ""), "type": ([S, "null"], ""), "status": ([S, "null"], ""),
          "filed": ([S, "null"], ""), "url": ([S, "null"], "")}
MILESTONE = {"date": ([S], ""), "label": ([S], ""), "estimated": ([B], "")}
INCENTIVE = {"program": ([S], ""), "term": ([I, "null"], "Years, for MFTE."), "status": ([S, "null"], ""),
             "date": ([S, "null"], ""), "units": ([I, "null"], ""), "source": ([S, "null"], "")}
HOME = {
    "id": ([S], "City permit number."),
    "kind": ([S], "house or adu."),
    "stage": (["object"], "Current stage."),
    "address": ([S, "null"], ""),
    "lat": ([N], ""), "lng": ([N], ""),
    "filed": ([S, "null"], "Date the permit was filed."),
    "neighborhoodCouncil": ([S, "null"], "Area id."),
    "councilDistrict": ([S, "null"], "Area id."),
    "permitUrl": ([S, "null"], "The permit in the city's portal."),
}
COUNT = {"projects": ([I], ""), "projectHomes": ([I], "Homes in projects (2+ homes, plats)."),
         "houses": ([I], "New houses."), "adus": ([I], "New ADUs."),
         "homes": ([I], "projectHomes + houses + adus.")}
SUBS = {"stage": STAGE_FIELDS, "people": PERSON, "permits": PERMIT, "milestones": MILESTONE, "incentives": INCENTIVE}


def _null(x):
    if isinstance(x, str):
        x = CONTROL.sub("", x).strip()
        return x or None
    return x


def _date(x):
    x = _null(x)
    return x[:10] if isinstance(x, str) and DATE.match(x[:10]) else None


def _url(x):
    x = _null(x)
    return x if isinstance(x, str) and re.match(r"^https?://[^\s<>\"']+$", x) else None


def _int(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and x > 0 else None


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def stage(name, stalled_from=None):
    if name == "Stalled":
        code = STALLED_CODES.get(stalled_from) or STALLED_CODES["Applied"]
    else:
        code = STAGE_CODES.get(name)
    return {"code": code, "label": LABELS.get(code)} if code else None


def hood_id(name):
    return f"n/{slug(name)}" if _null(name) else None


def district_id(n):
    return f"d/{n}" if isinstance(n, int) and not isinstance(n, bool) else None


def _revision(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def detail(p):
    permits = [{"number": _null(x.get("id")), "type": _null(x.get("type")), "status": _null(x.get("status")),
                "filed": _date(x.get("opened")), "url": _url(x.get("url"))}
               for x in p.get("permits") or [] if _null(x.get("id"))]
    filed = sorted(x["filed"] for x in permits if x["filed"])
    people = [{"role": _null(x.get("role")), "name": _null(x.get("name"))}
              for x in p.get("people") or [] if x.get("role") in ROLES and _null(x.get("name"))]
    miles = [{"date": _date(m.get("date")), "label": _null(m.get("label")), "estimated": bool(m.get("estimated"))}
             for m in p.get("milestones") or [] if _date(m.get("date")) and _null(m.get("label"))]
    inc = [{"program": _null(e.get("program")), "term": _int(e.get("term")), "status": _null(e.get("status")),
            "date": _date(e.get("date")), "units": _int(e.get("units")), "source": _url(e.get("url"))}
           for e in p.get("incentives") or [] if _null(e.get("program"))]
    sources = []
    for u in [x["url"] for x in permits] + [p.get("docUrl")] + list(p.get("sourceUrls") or []):
        u = _url(u)
        if u and u not in sources:
            sources.append(u)
    # The same test as the project page's "Tidied by AI" (project_facts.description_html).
    tidied = bool(_null(p.get("description")) and _null(p.get("descriptionCity"))
                  and _null(p.get("descriptionCity")) != _null(p.get("description")))
    rec = {
        "id": p["id"],
        "name": _null(p.get("name")) or p["id"],
        "address": _null(p.get("address")),
        "url": f"{ORIGIN}/p/{p['id']}/",
        "stage": stage(p.get("status"), p.get("stalledFrom")),
        "stageSince": _date(p.get("statusUpdated")),
        "stageSinceEstimated": not p.get("stageSinceExact", False),
        "units": _int(p.get("units")),
        "unitsEstimated": bool(p.get("unitsEstimated")),
        "buildingType": _null(p.get("buildingType")),
        "middleHousing": bool(p.get("middleHousing")),
        "stories": _int(p.get("stories")),
        "neighborhoodCouncil": hood_id(p.get("neighborhoodCouncil")),
        "councilDistrict": district_id(p.get("councilDistrict")),
        "lat": _num(p.get("lat")),
        "lng": _num(p.get("lng")),
        "parcel": _null(p.get("parcelId")),
        "firstFiled": filed[0] if filed else None,
        "lastActivity": _date(p.get("lastActivity")),
        "description": _null(p.get("description")),
        "descriptionTidiedByAI": tidied,
        "cityDescription": _null(p.get("descriptionCity")) if tidied else None,
        "zoning": _null(p.get("zone")),
        "lotAcres": _num(p.get("acres")),
        "homesPerAcre": _num(p.get("homesPerAcre")),
        "milesToFrequentTransit": _num(p.get("transitMiles")),
        "people": people,
        "permits": permits,
        "milestones": miles,
        "incentives": inc,
        "sources": sources,
    }
    rec["revision"] = _revision(rec)
    return {k: rec[k] for k in DETAIL}


def home(h):
    return {
        "id": _null(h.get("id")),
        "kind": h.get("kind") if h.get("kind") in ("house", "adu") else None,
        "stage": stage(h.get("stage")),
        "address": _null(h.get("address")),
        "lat": _num(h.get("lat")), "lng": _num(h.get("lng")),
        "filed": _date(h.get("filed")),
        "neighborhoodCouncil": hood_id(h.get("hood")),
        "councilDistrict": district_id(h.get("district")),
        "permitUrl": _url(h.get("url")),
    }


def _blank():
    return {c: {"projects": 0, "projectHomes": 0, "houses": 0, "adus": 0, "homes": 0} for c in ALL_CODES}


def rollup(details, homes):
    """Counts by stage code: city, each neighborhood council, each district.
    Same rules as houses.totals(); validate() checks they agree."""
    out = {"city": _blank()}

    def add(area_ids, code, key, n):
        for a in area_ids:
            b = out.setdefault(a, _blank())[code]
            b[key] += n
            if key != "projects":
                b["homes"] += n

    for d in details:
        areas = ["city"] + [a for a in (d["neighborhoodCouncil"], d["councilDistrict"]) if a]
        add(areas, d["stage"]["code"], "projects", 1)
        add(areas, d["stage"]["code"], "projectHomes", d["units"] or 0)
    for h in homes:
        areas = ["city"] + [a for a in (h["neighborhoodCouncil"], h["councilDistrict"]) if a]
        add(areas, h["stage"]["code"], "adus" if h["kind"] == "adu" else "houses", 1)
    return out


def groups(by_code):
    out = {}
    for g, codes in GROUPS.items():
        out[g] = {k: sum(by_code[c][k] for c in codes) for k in ("projects", "projectHomes", "houses", "adus", "homes")}
    return out


# ---- the files ----------------------------------------------------------------

def build(data, home_rows, moved=None, previous_ids=None, today=None):
    """Every file as {relative path: object}. data: projects.json; home_rows:
    houses.json's homes; moved: {old id: new id} from _redirects;
    previous_ids: the last snapshot's ids.json."""
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    projects = [p for p in data.get("projects") or [] if ID.match(str(p.get("id") or ""))]
    details = sorted((detail(p) for p in projects), key=lambda d: d["id"])
    homes = sorted((home(h) for h in home_rows if h.get("kind") in ("house", "adu") and stage(h.get("stage"))),
                   key=lambda h: h["id"] or "")
    counts = rollup(details, homes)

    hood_names, district_nums = {}, set()
    for p in projects:
        if hood_id(p.get("neighborhoodCouncil")):
            hood_names[hood_id(p["neighborhoodCouncil"])] = p["neighborhoodCouncil"].strip()
        if district_id(p.get("councilDistrict")):
            district_nums.add(p["councilDistrict"])
    for h in home_rows:
        if hood_id(h.get("hood")):
            hood_names.setdefault(hood_id(h["hood"]), h["hood"].strip())
        if district_id(h.get("district")):
            district_nums.add(h["district"])
    areas = [{"id": a, "kind": "neighborhoodCouncil", "name": n, "url": f"{ORIGIN}/{a}/"} for a, n in sorted(hood_names.items())]
    areas += [{"id": f"d/{n}", "kind": "councilDistrict", "name": f"District {n}", "url": f"{ORIGIN}/d/{n}/"}
              for n in sorted(district_nums)]
    for a in areas:
        a["byStage"] = counts.get(a["id"], _blank())
        a["groups"] = groups(a["byStage"])

    current = {d["id"] for d in details}
    prev = previous_ids or {}
    moved = {o: n for o, n in (moved or {}).items() if o not in current and n in current}
    retired = {i: d for i, d in (prev.get("retired") or {}).items() if i not in current and i not in moved}
    for i in prev.get("current") or []:
        if i not in current and i not in moved and i not in retired:
            retired[i] = today

    listing = [{k: d[k] for k in PROJECT} for d in details]
    snapshot = hashlib.sha256(json.dumps([listing, homes, areas], sort_keys=True).encode()).hexdigest()[:16]
    meta = {"schemaVersion": SCHEMA_VERSION, "snapshot": snapshot}
    summary = {**meta, "byStage": counts["city"], "groups": groups(counts["city"]), "stageLabels": LABELS,
               "stages": STAGE_LIST,
               "unknownUnits": sum(1 for d in details if d["units"] is None),
               "note": "groups.pipeline.homes is the site's headline: homes applied for, approved or under construction."}
    files = {
        "summary.json": summary,
        "projects.json": {**meta, "count": len(listing), "projects": listing},
        "areas.json": {**meta, "count": len(areas), "areas": areas},
        "homes.json": {**meta, "count": len(homes), "homes": homes},
        "ids.json": {**meta, "current": sorted(current), "moved": dict(sorted(moved.items())),
                     "retired": dict(sorted(retired.items()))},
        "schema.json": schema(),
        "changelog.json": {"schemaVersion": SCHEMA_VERSION, "policy": POLICY, "versions": CHANGELOG},
    }
    for d in details:
        files[f"projects/{d['id']}.json"] = {**meta, "project": d}
    files["manifest.json"] = {
        **meta,
        "generated": data.get("builtAt"),
        "sourceFreshness": data.get("sourceDates") or {},
        "refresh": "Daily, about 5 a.m. Pacific. Files keep their names; check the snapshot id.",
        "license": LICENSE,
        "docs": f"{ORIGIN}/open-data/v1/schema.json",
        "files": {k: f"{ORIGIN}/open-data/v1/{k}" for k in files if "/" not in k},
        "projectDetail": f"{ORIGIN}/open-data/v1/projects/{{id}}.json",
        "csv": f"{ORIGIN}/projects.csv",
    }
    return files


def _type_schema(types):
    names = {"null": "null", S: "string", I: "integer", N: "number", B: "boolean", "object": "object", "array": "array"}
    t = [names[x] for x in types]
    return {"type": t[0] if len(t) == 1 else t}


def _record_schema(fields, subs=None):
    props = {}
    for k, (types, desc) in fields.items():
        s = _type_schema(types)
        if desc:
            s["description"] = desc
        sub = (subs or {}).get(k)
        if sub and "array" in types:
            s["items"] = _record_schema(sub)
        elif sub:
            s.update(_record_schema(sub))
        if k == "code":
            s["enum"] = ALL_CODES
        props[k] = s
    return {"type": "object", "properties": props, "required": list(fields), "additionalProperties": False}


def schema():
    counts = _record_schema(COUNT)
    by_stage = {"type": "object", "properties": {c: counts for c in ALL_CODES}, "required": ALL_CODES}
    grouped = {"type": "object", "properties": {g: counts for g in GROUPS}, "required": list(GROUPS)}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Spokane in Progress open data",
        "version": SCHEMA_VERSION,
        "conventions": {
            "missing": "A missing value is null, never an empty string or 0. 0 means zero.",
            "dates": "ISO 8601 dates, YYYY-MM-DD, Pacific time.",
            "estimated": "stageSinceEstimated and milestones[].estimated are true when the date was inferred.",
            "stages": {"codes": ALL_CODES, "groups": GROUPS},
            "areas": "Area ids are the site's paths: n/<slug> for a neighborhood council, d/<number> for a district.",
            "snapshot": "Every file has the same snapshot id on the same day. A project's revision in projects.json "
                        "matches its detail file's revision.",
            "ids": "Project ids are stable. A merged project's old id is in ids.json 'moved'; a project no longer "
                   "tracked is in 'retired', with the date it left.",
            "homes": "Houses and ADUs are counted in homes.json and in the houses/adus counts, never as projects.",
        },
        "definitions": {
            "project": _record_schema(PROJECT, SUBS),
            "projectDetail": _record_schema(DETAIL, SUBS),
            "home": _record_schema(HOME, SUBS),
            "counts": counts, "byStage": by_stage, "groups": grouped,
        },
    }


# ---- checks -------------------------------------------------------------------

def _check_record(rec, fields, where, errors):
    if not isinstance(rec, dict):
        errors.append(f"{where}: not an object")
        return
    extra, missing = set(rec) - set(fields), set(fields) - set(rec)
    if extra or missing:
        errors.append(f"{where}: fields {sorted(extra)} not allowed, {sorted(missing)} missing")
        return
    pytype = {"null": type(None), S: str, B: bool, "object": dict, "array": list}
    for k, (types, _) in fields.items():
        v = rec[k]
        ok = any((t == I and isinstance(v, int) and not isinstance(v, bool))
                 or (t == N and isinstance(v, (int, float)) and not isinstance(v, bool))
                 or (t in pytype and isinstance(v, pytype[t])) for t in types)
        if not ok:
            errors.append(f"{where}.{k}: {type(v).__name__} not {'/'.join(types)}")
        elif isinstance(v, str) and (CONTROL.search(v) or v != v.strip() or not v):
            errors.append(f"{where}.{k}: blank or untidy text")
        elif isinstance(v, str) and (k in ("url", "permitUrl", "source") or k.endswith("Url")) and not _url(v):
            errors.append(f"{where}.{k}: not an http(s) link")
        elif k in SUBS and isinstance(v, list):
            for n, x in enumerate(v):
                if k == "sources":
                    continue
                _check_record(x, SUBS[k], f"{where}.{k}[{n}]", errors)
        elif k in SUBS and isinstance(v, dict):
            _check_record(v, SUBS[k], f"{where}.{k}", errors)
    if "sources" in rec and not all(_url(u) for u in rec["sources"]):
        errors.append(f"{where}.sources: not all http(s) links")
    for k in ("stageSince", "firstFiled", "lastActivity", "filed", "date"):
        if isinstance(rec.get(k), str) and not DATE.match(rec[k]):
            errors.append(f"{where}.{k}: not YYYY-MM-DD")


def validate(files, totals=None):
    """Problems with a snapshot, as a list; empty means publish. totals: the
    site's own totals (projects.json "totals"), which must match exactly."""
    errors = []
    missing_codes = [n for n in branding.STAGE_NAMES if n != "Stalled" and n not in STAGE_CODES]
    if missing_codes:
        errors.append(f"stages with no code: {missing_codes}")
    snaps = {f.get("snapshot") for k, f in files.items() if k not in ("schema.json", "changelog.json")}
    if len(snaps) != 1:
        errors.append(f"mixed snapshot ids: {sorted(map(str, snaps))}")
    if len(files) > MAX_FILES:
        errors.append(f"{len(files)} files, over the budget of {MAX_FILES}")
    listing = files["projects.json"]["projects"]
    if not listing:
        errors.append("no projects")
    revisions = {}
    for n, p in enumerate(listing):
        _check_record(p, PROJECT, f"projects[{n}] {p.get('id')}", errors)
        revisions[p.get("id")] = p.get("revision")
    details = {k: v for k, v in files.items() if k.startswith("projects/")}
    if set(details) != {f"projects/{i}.json" for i in revisions}:
        errors.append("detail files don't match the project list")
    for k, v in details.items():
        d = v.get("project") or {}
        _check_record(d, DETAIL, k, errors)
        if revisions.get(d.get("id")) != d.get("revision"):
            errors.append(f"{k}: revision doesn't match projects.json")
    for n, h in enumerate(files["homes.json"]["homes"]):
        _check_record(h, HOME, f"homes[{n}]", errors)
    ids = files["ids.json"]
    overlap = set(ids["current"]) & (set(ids["moved"]) | set(ids["retired"]))
    if overlap:
        errors.append(f"ids both current and gone: {sorted(overlap)[:5]}")
    for k, v in files.items():
        size = len(dump(v))
        cap = MAX_DETAIL_BYTES if k.startswith("projects/") else MAX_LIST_BYTES
        if size > cap:
            errors.append(f"{k}: {size:,} bytes, over the budget of {cap:,}")

    # The same numbers as the site: stalled kinds folded back into Stalled.
    if totals:
        city = files["summary.json"]["byStage"]
        want = totals.get("city") or {}
        for name in branding.STAGE_NAMES:
            codes = list(STALLED_CODES.values()) if name == "Stalled" else [STAGE_CODES.get(name)]
            got = {k: sum(city[c][k] for c in codes if c) for k in ("projects", "projectHomes", "houses", "adus", "homes")}
            have = {k: (want.get(name) or {}).get(k, 0) for k in got}
            if got != have:
                errors.append(f"{name}: open data {got} but the site {have}")
        areas = {a["id"]: a["byStage"] for a in files["areas.json"]["areas"]}
        for kind, prefix in (("hoods", "n/"), ("districts", "d/")):
            for name, bucket in (totals.get(kind) or {}).items():
                aid = prefix + (slug(name) if kind == "hoods" else str(name))
                homes = sum(v.get("homes", 0) for v in bucket.values())
                got = sum(v["homes"] for v in (areas.get(aid) or _blank()).values())
                if got != homes:
                    errors.append(f"{aid}: open data {got} homes but the site {homes}")
    return errors


# ---- writing ------------------------------------------------------------------

def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=False) + "\n"


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def write(root="."):
    """Builds, checks and publishes the snapshot under root/open-data/v1.
    Returns a list of warnings. On any problem the last good snapshot stays."""
    out = os.path.join(root, OUT)
    new, old = out + ".new", out + ".old"
    # A run cut off between the two renames below: put the last good copy back.
    if not os.path.isdir(out) and os.path.isdir(old):
        os.rename(old, out)
    for leftover in (new, old):
        shutil.rmtree(leftover, ignore_errors=True)

    data = _load(os.path.join(root, "projects.json"), {})
    homes = (_load(os.path.join(root, "houses.json"), {}) or {}).get("homes") or []
    try:
        import pages
        moved = pages.read_redirects(root)[0]
    except Exception:
        moved = {}
    files = build(data, homes, moved, _load(os.path.join(out, "ids.json"), {}), (data.get("builtAt") or "")[:10] or None)
    errors = validate(files, data.get("totals"))
    if errors:
        return [f"Open data not published, yesterday's stands: {e}" for e in errors[:10]]

    # Unchanged since the last run: leave the files (and git) alone.
    before = _load(os.path.join(out, "manifest.json"), {})
    if before.get("snapshot") == files["manifest.json"]["snapshot"] and before.get("sourceFreshness") == files["manifest.json"]["sourceFreshness"]:
        return []

    for rel, obj in files.items():
        path = os.path.join(new, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(dump(obj))
    if os.path.isdir(out):
        os.rename(out, old)
    os.rename(new, out)
    shutil.rmtree(old, ignore_errors=True)
    print(f"Wrote open data {files['manifest.json']['snapshot']}: {len(files)} files.")
    return []


if __name__ == "__main__":
    problems = write(".")
    for line in problems:
        print(line, file=sys.stderr)
    sys.exit(1 if problems else 0)
