"""Your edits, applied on top of everything else the build knows.

The build rebuilds projects.json from scratch every day, so an edit made
directly to projects.json would be gone the next morning. Instead every Save
on the site writes one small file to data/edits/, and build.py calls apply()
after the projects are assembled from the city's records.

An edit file:

  {
    "project": "city-b2404005bldc",      the project's id
    "permits": ["B2404005BLDC"],          backup, in case the id changes
    "at": "2026-11-27T09:12:44Z",         when it was made
    "by": "spokanerising@gmail.com",
    "set":   {"units": 48, "status": "Approved"},
    "was":   {"units": 44, "status": "Applied"},   for the history; not used here
    "unset": [],                          back to the automatic value
    "note":  "Confirmed with the developer"
  }

Rules:
- Files are applied oldest first; for each field the latest edit wins.
- Edits are permanent: nothing the build finds later overrides them, with two
  exceptions. The city's records can still move a stage FORWARD from the one
  you set (never back). A project you mark Stalled comes back only when the
  city files something new after the day you marked it (stalls.py, issue 194). And units (issue 145): if the
  city reports a number of homes it had NEVER reported before your edit, the
  city's number is shown, and /admin/ lists it under "Unit updates" with a
  Keep button. If the city goes back to a number it had reported before your
  edit, yours stays. The build keeps every number the city has reported, per
  project, in data/units-history.json (see record_units()).
- "unset" drops your edit for a field, so it goes back to the automatic value.
- "hidden": true takes the project off the site; "hidden": false (or unset)
  puts it back.
- A blank value ("" or null) means "show nothing", even if the city has one.
  Except the location: a blank latitude or longitude means "put the pin at
  the project's address" (build.relocate), never "no pin".
- "report-<kind>-<date>" edits with "hidden": true clear a city report that
  was checked and isn't out (issue 145). They aren't for a project.
- "addPermits" adds permit numbers to a project (from /admin/'s permit list,
  issue 124). Unlike other fields it adds up: every edit's permits count.
  The project then claims them, so they leave the list.
- If the id no longer exists (a project's id comes from its earliest permit,
  and grouping can change), the edit finds the project by permit number. If
  nothing matches, it's listed in the build's warnings rather than dropped
  silently.
"""
import glob
import json
import os
import re

import review_queue

EDITS_DIR = os.path.join("data", "edits")

# Field name in an edit -> how to read it.
KINDS = {
    "name": "text", "address": "text", "description": "text",
    "projectType": "text", "developer": "text", "architect": "text",
    "imageCredit": "text", "docLabel": "text",
    "statusUpdated": "date", "lastVerified": "date",
    "status": "stage",
    "units": "int", "stories": "int", "sqft": "int", "parking": "int", "estCost": "int",
    "permitUrl": "text", "imageUrl": "text", "docUrl": "text",
    "sourceUrls": "list",
    "news": "news",
    "newsHidden": "list",   # automatic news links removed in the editor (#15); they never come back
    "newsApproved": "list",   # news links included from /admin/'s News to review (#15)
    "latestHidden": "list",   # posts hidden on the Latest page (issue 242); they never come back
    "incentives": "incentives",
    "lat": "float", "lng": "float",
    "imagePermission": "permission",
    "hidden": "bool",
    "reformSet": "reform",   # "yes"/"no": enabled by zoning reform, by hand (issue 295); blank = automatic
    "addPermits": "permits",
    "readerPhotos": "readerphotos",   # photos readers sent, published from /admin/ (issue 269)
}

# Fields that also appear in the detail list on the project page, in its order.
DETAIL = [
    ("status", "Stage", "text", lambda v: v),
    ("projectType", "Type", "text", lambda v: v),
    ("units", "Housing units", "text", lambda v: f"{v:,}"),
    ("sqft", "Floor area", "text", lambda v: f"{v:,} sq ft"),
    ("stories", "Stories", "text", lambda v: str(v)),
    ("parking", "Parking stalls", "text", lambda v: f"{v:,}"),
    ("estCost", "Estimated cost", "text", lambda v: f"${v:,}"),
    ("developer", "Developer", "text", lambda v: v),
    ("architect", "Architect", "text", lambda v: v),
    ("permitUrl", "Permit application", "link", lambda v: v),
]
DETAIL_ORDER = [label for _, label, _, _ in DETAIL] + ["Source"]

# Same rule as image_permission in the sheet: only these show the picture.
PERMISSION_OK = {"granted", "public-record"}
PERMISSIONS = PERMISSION_OK | {"not-sure", ""}

# Spokane, roughly (as in build.py).
BOUNDS = dict(min_lat=47.60, max_lat=47.76, min_lng=-117.58, max_lng=-117.28)


# Links must be web addresses or paths on this site, never javascript: and the like.
URL_KEYS = {"permitUrl", "imageUrl", "docUrl", "sourceUrls"}
SAFE_URL = ("https://", "http://", "/")


class Bad(ValueError):
    pass


def check_url(value):
    if value and not str(value).lower().startswith(SAFE_URL):
        raise Bad(f'"{value}" isn\'t a web address (it should start with https://)')
    return value


def read_value(key, value, normalise_stage):
    """The edit's value in the form projects.json uses. None means blank."""
    kind = KINDS[key]
    if kind == "bool":
        if isinstance(value, bool):
            return value
        raise Bad("should be true or false")
    if value is None or (isinstance(value, str) and not value.strip()):
        if kind == "stage":
            raise Bad("can't be blank")
        return [] if kind in ("list", "news", "incentives", "readerphotos") else None
    if kind in ("text", "date"):
        if not isinstance(value, (str, int, float)):
            raise Bad("should be text")
        return str(value).strip()
    if kind == "stage":
        stage = normalise_stage(value)
        if stage is None:
            raise Bad(f'"{value}" is not one of the six stages')
        return stage
    if kind == "int":
        text = str(value).replace(",", "").replace("$", "").strip()
        try:
            number = float(text)
        except ValueError:
            raise Bad(f'"{value}" is not a number')
        if number < 0:
            raise Bad("can't be negative")
        return int(number)
    if kind == "float":
        try:
            return float(value)
        except (TypeError, ValueError):
            raise Bad(f'"{value}" is not a number')
    if kind == "list":
        items = value if isinstance(value, list) else str(value).split(";")
        return [str(v).strip() for v in items if str(v).strip()]
    if kind == "news":
        return read_news(value)
    if kind == "incentives":
        return read_incentives(value)
    if kind == "permits":
        items = value if isinstance(value, list) else str(value).split(";")
        out = [str(v).strip().upper() for v in items if str(v).strip()]
        if not out or any(not re.fullmatch(r"[A-Z0-9-]{1,40}", v) for v in out):
            raise Bad("should be permit numbers")
        return out
    if kind == "readerphotos":
        return read_reader_photos(value)
    if kind == "reform":
        if value not in ("yes", "no"):
            raise Bad("should be yes, no or blank")
        return value
    if kind == "permission":
        if value not in PERMISSIONS:
            raise Bad(f'should be one of: {", ".join(sorted(PERMISSION_OK | {"not-sure"}))}')
        return value


# Photos from readers (issue 269): this site's own uploads only, each with a
# credit and the day it was sent. Readers ticked "I took this photo, and
# Spokane in Progress may publish it with credit" before sending.
READER_PHOTO = re.compile(r"^(https://[a-z0-9.-]+)?/media/[A-Za-z0-9._-]{1,120}/[0-9TZ]{16}-[0-9a-f]{8}\.jpg$")


def read_reader_photos(value):
    if not isinstance(value, list):
        raise Bad("should be a list of photos")
    out = []
    for x in value:
        url = str((x or {}).get("url") or "").strip() if isinstance(x, dict) else ""
        if not READER_PHOTO.match(url):
            raise Bad(f"has a photo that isn't one of this site's ({url[:60]})")
        date = str(x.get("date") or "").strip()
        out.append({"url": url, "credit": str(x.get("credit") or "").strip()[:80] or "a reader",
                    "date": date if DATE.match(date) else ""})
    return out


NEWS_MAX = 3
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def read_news(value):
    """In the news (#88): up to three links, each {url, headline, outlet, date,
    column}, newest first (undated last). Blank slots are dropped."""
    if not isinstance(value, list):
        raise Bad("should be a list of links")
    out = []
    for item in value:
        if not isinstance(item, dict):
            raise Bad("should be a list of links")
        url = str(item.get("url") or "").strip()
        if not url:
            continue
        if not url.lower().startswith(("https://", "http://")):
            raise Bad(f'"{url[:60]}" isn\'t a web address (it should start with https://)')
        date = str(item.get("date") or "").strip()
        if date and not DATE.match(date):
            raise Bad(f'"{date}" isn\'t a date')
        news = {"url": url[:2000]}
        for key, cap in (("headline", 300), ("outlet", 100)):
            text = re.sub(r"\s+", " ", str(item.get(key) or "")).strip()[:cap]
            if text:
                news[key] = text
        if date:
            news["date"] = date
        if item.get("column") is True:
            news["column"] = True
        out.append(news)
    if len(out) > NEWS_MAX:
        raise Bad(f"has more than {NEWS_MAX} links")
    return sorted(out, key=lambda n: n.get("date") or "", reverse=True)


PROGRAMS = ("mfte", "p2p", "conversion")
INCENTIVE_FIELDS = ("MFTE contract", "Parking 2 People contract", "Commercial Conversion contract")


def read_incentives(value):
    """Incentives (issue 139): up to three council-approved contracts, one per
    program, each {program, term, status, date, url}, in program order."""
    if not isinstance(value, list):
        raise Bad("should be a list of incentives")
    out = []
    for item in value:
        if not isinstance(item, dict):
            raise Bad("should be a list of incentives")
        program = str(item.get("program") or "").strip()
        if not program:
            continue
        if program not in PROGRAMS:
            raise Bad(f'"{program}" isn\'t MFTE, Parking 2 People or Commercial Conversion')
        if any(e["program"] == program for e in out):
            raise Bad("lists a program twice")
        term = item.get("term")
        term = None if term in (None, "") else int(term) if str(term).isdigit() else -1
        if term not in (None, 8, 12, 20):
            raise Bad("has an MFTE term that isn't 8, 12 or 20 years")
        date = str(item.get("date") or "").strip()
        if date and not DATE.match(date):
            raise Bad(f'"{date}" isn\'t a date')
        url = str(item.get("url") or "").strip()
        if url and not url.lower().startswith(("https://", "http://")):
            raise Bad(f'"{url[:60]}" isn\'t a web address (it should start with https://)')
        out.append({"program": program, "term": term if program == "mfte" else None,
                    "status": item["status"] if item.get("status") in ("final", "applied") else "approved",
                    "date": date, "url": url[:2000]})
    return sorted(out, key=lambda e: PROGRAMS.index(e["program"]))


def load(edits_dir=EDITS_DIR):
    """Every edit file, oldest first. Returns (edits, warnings)."""
    warnings, found = [], []
    for path in glob.glob(os.path.join(edits_dir, "**", "*.json"), recursive=True):
        short = os.path.relpath(path, edits_dir)
        try:
            with open(path, encoding="utf-8") as handle:
                edit = json.load(handle)
        except (OSError, ValueError) as error:
            warnings.append(f"Edit {short}: couldn't be read ({error}). Skipped.")
            continue
        if not isinstance(edit, dict) or not isinstance(edit.get("project"), str):
            warnings.append(f'Edit {short}: has no "project". Skipped.')
            continue
        if not isinstance(edit.get("set", {}), dict) or not isinstance(edit.get("unset", []), list):
            warnings.append(f'Edit {short}: "set" or "unset" is the wrong shape. Skipped.')
            continue
        edit["_file"] = short
        found.append(edit)
    found.sort(key=lambda e: (str(e.get("at") or ""), e["_file"]))
    return found, warnings


def pins(edits_dir=EDITS_DIR):
    """{permit: (lat, lng)} from the latest edit that sets a pin, for every
    permit it lists: anchors.py places a project nothing else can from it (a
    pin you picked in /admin/ for a project not on the map yet)."""
    out = {}
    for edit in load(edits_dir)[0]:
        s = edit.get("set") or {}
        if isinstance(s.get("lat"), (int, float)) and isinstance(s.get("lng"), (int, float)):
            for permit in edit.get("permits") or []:
                out[str(permit).upper()] = (float(s["lat"]), float(s["lng"]))
    return out


EDIT_URL = ("https://github.com/" + os.environ.get("GITHUB_REPOSITORY", "spokanerising/spokane-in-progress")
            + "/blob/main/data/edits/{file}")


def orphan_key(file):
    """The /admin/ row key for an edit file: EDIT-2026-12-<name>, safe for /api/edit."""
    return "EDIT-" + re.sub(r"[^A-Za-z0-9._-]+", "-", file.removesuffix(".json")).strip("-")


def find(edit, by_id, projects):
    """The project an edit is for: by id, else by its permit numbers, else
    (when the project's id changed) by the permit in its old id, else by the
    permits the edit added."""
    if edit["project"] in by_id:
        return by_id[edit["project"]], None
    permits = {str(p).upper() for p in edit.get("permits") or []}
    problem = "no project has that id, and the edit lists no permit numbers"
    if permits:
        scored = []
        for p in projects:
            overlap = len(permits & {n.upper() for n in p.get("permitNumbers") or []})
            if overlap:
                scored.append((overlap, p))
        if scored:
            scored.sort(key=lambda s: -s[0])
            if len(scored) > 1 and scored[0][0] == scored[1][0]:
                names = ", ".join(s[1]["id"] for s in scored[:3])
                return None, f"its permit numbers match more than one project ({names})"
            return scored[0][1], None
        problem = "no project has that id or any of its permit numbers"
    # A project's id can change: a monthly-report project ("monthly-b2601077")
    # becomes "city-b2601077bldc" once the city's permit map has its permit.
    # The permit in the old id finds it (issue 124).
    m = ID_PERMIT.match(edit["project"])
    if m:
        stem = m[1].upper()
        holders = [p for p in projects if any(str(n).upper().startswith(stem) for n in p.get("permitNumbers") or [])]
        if len(holders) == 1:
            return holders[0], None
    # An edit that only added permits ("Add to …" on /admin/): the one project
    # that holds them all now.
    added = {str(n).upper() for n in (edit.get("set") or {}).get("addPermits") or []}
    if added and set(edit.get("set") or {}) == {"addPermits"}:
        holders = [p for p in projects if added <= {str(n).upper() for n in p.get("permitNumbers") or []}]
        if len(holders) == 1:
            return holders[0], None
    return None, problem


# The permit number inside a project id built from one ("city-b2601077bldc").
ID_PERMIT = re.compile(r"^(?:city|monthly)-([a-z]\d{2}[a-z0-9]{5,})$", re.I)


def set_detail(project, key, value):
    """Puts the edited value into the project page's detail list."""
    spec = next((d for d in DETAIL if d[0] == key), None)
    if not spec:
        return
    _, label, kind, show = spec
    fields = [f for f in project.get("fields") or [] if f.get("label") != label]
    if value not in (None, "", []):
        new = {"label": label, "value": show(value), "kind": kind}
        rank = DETAIL_ORDER.index(label)
        at = len(fields)
        for i, f in enumerate(fields):
            if f.get("label") in DETAIL_ORDER and DETAIL_ORDER.index(f["label"]) > rank:
                at = i
                break
        fields.insert(at, new)
    project["fields"] = fields


def from_city(project):
    """True when a project's units come from the city's records, not a file of yours."""
    return project.get("unitsSource") not in (None, "", "sheet") and not str(
        project.get("unitsSource", "")).startswith("edited by hand")


def record_units(projects, history, today):
    """Adds each project's city unit count to history (id -> [{units, first}],
    oldest first), before your edits are applied. A project seen for the first
    time is seeded with first "" (reported before records began), so starting
    the history never overrides an existing edit (issue 145)."""
    for p in projects:
        n = p.get("units")
        if not from_city(p) or not isinstance(n, int) or n <= 0:
            continue
        seen = history.setdefault(p["id"], [])
        if not seen:
            seen.append({"units": n, "first": ""})
        elif all(h["units"] != n for h in seen):
            seen.append({"units": n, "first": today})
    return history


def apply_to(project, values, dates, stage_rank, was=None, city_units=None, updates=None):
    """Applies one project's folded edits. Returns warnings. was: field -> what
    the site showed just before the latest edit of that field. city_units: the
    project's entry in units-history.json. updates: a list for /admin/'s
    "Unit updates" (issue 145)."""
    was = was or {}
    warnings = []
    label = values.get("name") or project.get("name") or project["id"]
    city_stage = project.get("_cityStage", project.get("status"))
    edited = []
    stamp = max(dates.values()) if dates else ""
    day = stamp[:10]
    note = f"edited by hand on {day}" if day else "edited by hand"

    for key, value in values.items():
        if key in ("hidden", "imagePermission"):
            continue
        if key == "status":
            # The city can move it forward from your stage, never back or off Stalled.
            if value != "Stalled" and city_stage and city_stage != "Stalled" and stage_rank(city_stage) > stage_rank(value):
                if project.get("status") != city_stage:
                    project["status"] = city_stage
                    project["stageSource"] = "city permit records (moved forward from your edit)"
                set_detail(project, "status", project["status"])
                warnings.append(
                    f"{label}: you set the stage to {value}; the city's permit records show "
                    f"{city_stage}, so it's shown as {city_stage}."
                )
                continue
            if value != project.get("status"):
                project["statusUpdated"] = values.get("statusUpdated") or dates["status"][:10]
            project["status"] = value
            project["stageSource"] = note
            set_detail(project, "status", value)
        elif key == "units":
            auto = project.get("units")
            # Issue 145: a number the city had never reported before your edit
            # wins. One it had (including the one you saw when you edited, the
            # edit's "was") doesn't. Only against the city's numbers.
            # No history (tests, or a build that couldn't read it): yours stays.
            if (city_units and from_city(project) and value is not None and isinstance(auto, int) and auto > 0
                    and auto != value):
                when = dates.get("units", "")[:10]
                seen = {h["units"] for h in city_units or [] if not h.get("first") or h["first"] <= when}
                if isinstance(was.get("units"), int):
                    seen.add(was["units"])
                if auto not in seen:
                    since = next((h.get("first", "") for h in city_units or [] if h["units"] == auto), "")
                    source = project.get("unitsSource") or "the city"
                    if updates is not None:
                        updates.append({"id": project["id"], "name": label, "yours": value, "city": auto,
                                        "since": since, "source": source, "editedAt": dates.get("units", "")})
                    warnings.append(f"{label}: you set {value:,} units; {source} now says {auto:,}, a number it "
                                    f"hadn't reported before your edit, so {auto:,} is shown. Keep yours on /admin/.")
                    continue
            project["units"] = value
            project["unitsSource"] = note if value is not None else ""
            set_detail(project, key, value)
        elif key == "reformSet":
            if value:
                project["reformSet"] = value
            else:
                project.pop("reformSet", None)
        elif key in ("stories", "projectType"):
            project[key] = value if key == "stories" else (value or "")
            set_detail(project, key, value)
        elif key in ("sqft", "parking", "estCost", "developer", "architect", "permitUrl"):
            set_detail(project, key, value)
        elif key in ("lat", "lng"):
            # A cleared location means "put the pin at the address": the
            # build places it after the edits (build.relocate). Until then,
            # and if the address can't be found, the pin stays where it was.
            if value is None:
                project["_relocate"] = True
            else:
                project[key] = value
        elif key == "imageUrl":
            permission = values.get("imagePermission", "")
            if value and permission not in PERMISSION_OK:
                warnings.append(
                    f'{label}: the edited photo\'s permission is "{permission or "blank"}". '
                    f"Saved, but left off the site until it's granted or a public record."
                )
                project["imageUrl"] = ""
            else:
                project["imageUrl"] = value or ""
        elif key == "docUrl":
            project["docUrl"] = value or ""
        elif key == "sourceUrls":
            project["sourceUrls"] = value
        elif key == "incentives":
            # Yours replace the build's; homes counts carry over by program.
            had = {e.get("program"): e for e in project.get("incentives") or [] if isinstance(e, dict)}
            project["incentives"] = [dict(e, units=(had.get(e["program"]) or {}).get("units"),
                                          affordable=(had.get(e["program"]) or {}).get("affordable")) for e in value]
            project["fields"] = [f for f in project.get("fields") or [] if f.get("label") not in INCENTIVE_FIELDS]
            if not any(e["program"] == "mfte" for e in value):
                project.pop("mfteContract", None)
        elif key == "addPermits":
            have = {n.upper() for n in project.get("permitNumbers") or []}
            new = [n for n in value or [] if n not in have]
            project["permitNumbers"] = (project.get("permitNumbers") or []) + new
            if isinstance(project.get("permits"), list):
                project["permits"] = project["permits"] + [
                    {"id": n, "type": "", "status": "", "opened": "", "url": ""} for n in new]
        else:
            project[key] = value if value is not None else ""
        edited.append(key)

    # PDF thumbnails follow the photo permission, as before.
    if values.get("imagePermission") in PERMISSION_OK and (values.get("docUrl") or values.get("imageUrl")):
        project["_docThumbOk"] = True

    lat, lng = project.get("lat"), project.get("lng")
    if ("lat" in values or "lng" in values) and isinstance(lat, float) and isinstance(lng, float):
        if not (BOUNDS["min_lat"] <= lat <= BOUNDS["max_lat"] and BOUNDS["min_lng"] <= lng <= BOUNDS["max_lng"]):
            warnings.append(f"{label}: the edited location falls outside Spokane.")

    if edited:
        project["edited"] = sorted(edited)
        project["editedAt"] = stamp
    return warnings


_UNSET = object()  # "no earlier edit of this field" (None is a real value)

# Edits for "candidate-<key>" aren't for a project: "hidden": true there means
# "skip this permit" in the editor's list of housing permits not on the map.
CANDIDATE = "candidate-"
# Edits for "report-<kind>-<date>" mark a city report as checked and not out
# (issue 145); report_status.py reads them with checked_reports().
REPORT = "report-"
# Edits for "sepa-keep-<project>--<field>--<checklist number>" keep the map's
# number over an uploaded SEPA checklist's (issue 156); sepa.review() drops
# that difference from /admin/'s list.
SEPA_KEEP = "sepa-keep-"


# Edits for "news-keep-<project>--<field>--<what the story says>" keep the
# site's version over a news story's (issue 442); news_check.conflicts() drops
# that difference from /admin/'s list.
NEWS_KEEP = "news-keep-"


# Edits for "correction-<key>" hide a line on the Corrections page (issue 443).
CORRECTION = "correction-"


def hidden_corrections(edits_dir=EDITS_DIR):
    """Keys of the corrections you've hidden."""
    found, _ = load(edits_dir)
    out = set()
    for edit in found:
        if edit["project"].startswith(CORRECTION):
            key = edit["project"][len(CORRECTION):]
            if edit.get("set", {}).get("hidden") is True:
                out.add(key)
            if "hidden" in edit.get("unset", []):
                out.discard(key)
    return out


def kept_over_news(edits_dir=EDITS_DIR):
    """{(project id, field, what the story said, as a slug)} kept on /admin/."""
    found, _ = load(edits_dir)
    out = set()
    for edit in found:
        if not edit["project"].startswith(NEWS_KEEP):
            continue
        key = tuple(edit["project"][len(NEWS_KEEP):].rsplit("--", 2))
        if len(key) == 3 and edit.get("set", {}).get("hidden") is True:
            out.add(key)
        if "hidden" in edit.get("unset", []):
            out.discard(key)
    return out


def kept_checklist_numbers(edits_dir=EDITS_DIR):
    """{(project id, field, checklist number)} kept on /admin/."""
    found, _ = load(edits_dir)
    out = set()
    for edit in found:
        if not edit["project"].startswith(SEPA_KEEP):
            continue
        parts = edit["project"][len(SEPA_KEEP):].rsplit("--", 2)
        if len(parts) != 3 or not parts[2].isdigit():
            continue
        key = (parts[0], parts[1], int(parts[2]))
        if edit.get("set", {}).get("hidden") is True:
            out.add(key)
        if "hidden" in edit.get("unset", []):
            out.discard(key)
    return out


def checked_reports(edits_dir=EDITS_DIR):
    """Keys like "weekly-2026-11-15" for reports cleared on /admin/."""
    found, _ = load(edits_dir)
    out = set()
    for edit in found:
        if not edit["project"].startswith(REPORT):
            continue
        key = edit["project"][len(REPORT):]
        if edit.get("set", {}).get("hidden") is True:
            out.add(key)
        if "hidden" in edit.get("unset", []):
            out.discard(key)
    return out


def apply(projects, normalise_stage, stage_rank, edits_dir=EDITS_DIR, hidden_out=None, history_out=None,
          skipped_out=None, units_history=None, updates_out=None):
    """Returns (projects with edits applied and hidden ones removed, warnings).
    Always removes the build's internal _cityStage note. Hidden projects are
    added to hidden_out (a list) as {id, name, at}, for the editor's
    "Hidden from the map" list. Every applied edit is added to history_out (a
    dict: project id -> list, oldest first) for the editor's History tab."""
    found, warnings = load(edits_dir)
    by_id = {p["id"]: p for p in projects}
    values, dates, wases = {}, {}, {}  # project id -> field -> value / time / shown before

    skips = {}
    for edit in found:      # skips first, so a dropped edit is known before it's met (issue 197)
        if edit["project"].startswith(CANDIDATE):
            key = edit["project"][len(CANDIDATE):]
            if edit.get("set", {}).get("hidden") is True:
                skips[key] = True
            if "hidden" in edit.get("unset", []):
                skips.pop(key, None)
    dropped = {k.upper() for k in skips}
    for edit in found:
        if edit["project"].startswith((REPORT, SEPA_KEEP, NEWS_KEEP, CORRECTION, CANDIDATE)):
            continue
        project, problem = find(edit, by_id, projects)
        if problem:
            # An edit whose project is gone: a row on /admin/ (review_queue.py), unless dropped there.
            key = orphan_key(edit["_file"])
            if key.upper() not in dropped:
                review_queue.add(key, f'Edit for "{edit["project"]}"', kind="orphan", permits=edit.get("permits") or [],
                                 reason=f"{problem}, so it changes nothing on the map",
                                 date=(edit.get("at") or "")[:10], url=EDIT_URL.format(file=edit["_file"]),
                                 description=edit.get("note") or ", ".join(sorted(edit.get("set") or {})))
            continue
        pid = project["id"]
        v, d, before = values.setdefault(pid, {}), dates.setdefault(pid, {}), wases.setdefault(pid, {})
        if history_out is not None:
            history_out.setdefault(pid, []).append({
                "at": edit.get("at", ""), "file": edit["_file"], "set": edit.get("set", {}),
                "was": edit.get("was", {}), "unset": edit.get("unset", []), "note": edit.get("note", ""),
            })
        for key, raw in edit.get("set", {}).items():
            if key not in KINDS:
                warnings.append(f'Edit {edit["_file"]}: "{key}" isn\'t a field that can be edited. Skipped.')
                continue
            try:
                earlier = v[key] if key in v else _UNSET
                v[key] = read_value(key, raw, normalise_stage)
                if key == "addPermits" and earlier is not _UNSET:
                    v[key] = list(dict.fromkeys(earlier + v[key]))   # these add up
                if key in URL_KEYS:
                    for url in (v[key] if isinstance(v[key], list) else [v[key]]):
                        check_url(url)
                d[key] = str(edit.get("at") or "")
                shown = (edit.get("was") or {}).get(key)
                # Editing your own edit again: what the site showed before was
                # your earlier value, so keep what it showed before that.
                if not (earlier is not _UNSET and shown == earlier and key in before):
                    before[key] = shown
            except Bad as error:
                v.pop(key, None)
                warnings.append(f'Edit {edit["_file"]}: {key} {error}. Skipped.')
        for key in edit.get("unset", []):
            v.pop(key, None)
            d.pop(key, None)
            before.pop(key, None)

    kept, hidden = [], 0
    for p in projects:
        mine = values.get(p["id"])
        if mine:
            if mine.get("hidden") is True:
                hidden += 1
                if hidden_out is not None:
                    hidden_out.append({"id": p["id"], "name": p.get("name") or p["id"],
                                       "at": dates[p["id"]].get("hidden", ""),
                                       "permits": p.get("permitNumbers") or []})
                continue
            warnings.extend(apply_to(p, mine, dates[p["id"]], stage_rank, wases.get(p["id"]),
                                     (units_history or {}).get(p["id"]), updates_out))
        p.pop("_cityStage", None)
        kept.append(p)
    # A permit you added to one project ("Add to …" on /admin/) that the build
    # has since made a project of its own: that one folds in, so its homes
    # aren't counted twice (issue 124). Not if you've edited it yourself.
    moved = {n.upper(): pid for pid, v in values.items() for n in v.get("addPermits") or []}
    names = {p["id"]: p.get("name") or p["id"] for p in kept}
    folded = []
    for p in kept:
        own = [n.upper() for n in p.get("permitNumbers") or []]
        into = {moved.get(n) for n in own}
        if not (own and None not in into and len(into) == 1 and p["id"] not in into and next(iter(into)) in names):
            continue
        target = names[next(iter(into))]
        if values.get(p["id"]):
            warnings.append(f"{p.get('name') or p['id']}: you added its permits to {target} too, so both list them. "
                            "If they're the same project, merge them; if not, take the permits off one.")
            continue
        folded.append(p["id"])
        warnings.append(f"Now part of {target}: {p.get('name') or p['id']} (\"{p['id']}\"), "
                        "because you added its permits there.")
    kept = [p for p in kept if p["id"] not in folded]
    if skipped_out is not None:
        skipped_out.update(skips)
    applied = sum(1 for pid, v in values.items() if v)
    if found:
        print(f"Applied {len(found)} edit file(s) to {applied} project(s); {hidden} hidden.")
    return kept, warnings
