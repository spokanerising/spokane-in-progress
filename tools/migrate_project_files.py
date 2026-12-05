"""Moves hand-curated project files onto city records (issue 186, phase 3).

    python3 tools/migrate_project_files.py            # all files in data/projects/
    python3 tools/migrate_project_files.py --dry-run  # say what it would do

Two passes:
  1. Every file becomes an anchor in data/anchors.json: its permit numbers
     (one project), with the file's address, parcel and pin so the build can
     place it, marked "own" (you placed it, so it never joins another
     project by distance). The files are deleted, and the site is built
     offline in a scratch copy, from the city's records alone.
  2. For each project in that build that holds a file's permits, one edit in
     data/edits/ carries what the file added, dated when the file was added
     (so any later edit still wins): name, address, description, type,
     developer, architect, stage, stories, floor area, parking, permit link,
     links, pin, and any of the file's permit numbers the project lacks.
     Several files landing on one project (Cora Townhomes A, B and C) make
     one edit: their homes add up, the name is what they share.
     Homes and cost carry only when the city's build shows something
     different, and homes never over an issued building permit's count (the
     trust ladder, trust.py: Red Band's permitted 48, not its pre-dev's 384).
Files listed in JOIN are duplicates of a project already on the map: their
permits join that project and nothing else carries over.

Safe to run again: it only sees files still in data/projects/.
Standard library only.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PROJECTS = os.path.join("data", "projects")
ANCHORS = os.path.join("data", "anchors.json")
EDITS = os.path.join("data", "edits")
RETIRED = "2026-11-27T00:00:00Z"     # the Google Sheet was retired

# Duplicates decided on Dec. 4-5, 2026 (issue 186): file -> the project it
# is. Nothing else in the file carries over.
JOIN = {
    "hand-red-band-apartments": "city-b2404761bldc",     # Redband Multifamily Buildings C & D
    "hand-15th-helena-duplexes": "plat-15th-ave-helena-st",
}
# Files that are one building of a project the city already groups: they
# join it, and their homes add to it.
MERGE = {
    "B2609576BLDC": "city-b25m0014pdev",                 # Cora Townhomes A, with B and C
}

TEXT = {"name": "name", "address": "address", "description": "description", "project_type": "projectType",
        "developer": "developer", "architect": "architect", "permit_url": "permitUrl"}
NUMBERS = {"stories": "stories", "sqft": "sqft", "parking": "parking"}


def to_int(v):
    digits = re.sub(r"[^\d]", "", str(v or ""))
    return int(digits) if digits else None


def to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def permits_of(row):
    return [p.strip().upper() for p in re.split(r"[;,]", row.get("permit_numbers") or "") if p.strip()]


STAGES = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete"]


def anchor_for(fid, row):
    permits = permits_of(row)
    anchor = {"permit": permits[0], "name": row.get("name") or fid}
    if permits[1:]:
        anchor["permits"] = permits[1:]
    if fid in JOIN or fid in MERGE:
        anchor["join"] = JOIN.get(fid) or MERGE[fid]
        return anchor
    anchor["own"] = True
    if row.get("address"):
        anchor["address"] = row["address"]
    if row.get("parcel_id"):
        anchor["parcel"] = row["parcel_id"]
    lat, lng = to_float(row.get("lat")), to_float(row.get("lng"))
    if lat and lng:
        anchor["lat"], anchor["lng"] = lat, lng
    return anchor


def shared_name(names):
    """'Cora Townhomes A', 'Cora Townhomes B' -> 'Cora Townhomes'."""
    if len(set(names)) == 1:
        return names[0]
    words = [n.split() for n in names]
    common = []
    for group in zip(*words):
        if len(set(group)) != 1:
            break
        common.append(group[0])
    return " ".join(common).strip(" -–,(") or names[0]


def edit_for(project, files):
    """One edit for a built project and the file rows that landed on it."""
    rows = [r for _, r in files]
    first = rows[0]
    s = {}
    name = shared_name([r.get("name") or "" for r in rows])
    # A file named by its address doesn't replace a real name from the city
    # (the naming rule of Dec. 1, 2026).
    addressy = re.match(r"^\d", name or "") and not re.match(r"^\d", project.get("name") or "x")
    if name and name != project.get("name") and not addressy:
        s["name"] = name
    for key, field in TEXT.items():
        if key == "name":
            continue
        values = [(r.get(key) or "").strip() for r in rows if (r.get(key) or "").strip()]
        if values and (len(rows) == 1 or key in ("developer", "architect", "project_type", "description")):
            s[field] = values[0]
    for key, field in NUMBERS.items():
        v = to_int(first.get(key)) if len(rows) == 1 else None
        if v:
            s[field] = v
    stages = [r.get("status") for r in rows if r.get("status") in STAGES + ["Stalled"]]
    if stages:
        s["status"] = max(stages, key=lambda x: STAGES.index(x) if x in STAGES else -1)
    urls = [u for r in rows for u in re.split(r"[\s;,]+", r.get("source_urls") or "") if u.startswith("http")]
    if urls:
        s["sourceUrls"] = list(dict.fromkeys(urls))
    if len(rows) == 1:
        lat, lng = to_float(first.get("lat")), to_float(first.get("lng"))
        if lat and lng:
            s["lat"], s["lng"] = lat, lng
    permits = list(dict.fromkeys(p for r in rows for p in permits_of(r)))
    have = {n.upper() for n in project.get("permitNumbers") or []}
    missing = [p for p in permits if p not in have]
    if missing:
        s["addPermits"] = missing
    notes = []
    units = sum(to_int(r.get("units")) or 0 for r in rows) or None
    if units and units != project.get("units"):
        if "weekly" in (project.get("unitsSource") or "") and project.get("units"):
            notes.append(f"{project['name']}: {project['units']:,} homes from issued building permits stand "
                         f"over the file's {units:,} (trust ladder).")
        else:
            s["units"] = units
            notes.append(f"{project['name']}: {units:,} homes kept as your edit (city's build: "
                         f"{project.get('units') or 'none'}).")
    cost = sum(to_int(r.get("est_cost")) or 0 for r in rows) or None
    built_cost = next((to_int(f.get("value")) for f in project.get("fields") or []
                       if f.get("label") == "Estimated cost"), None)
    if cost and cost != built_cost:
        s["estCost"] = cost
    at = min((r.get("added_at") or RETIRED) for r in rows)
    sources = ", ".join(f"data/projects/{os.path.basename(p)}" for p, _ in files)
    return {"project": project["id"], "permits": permits, "at": at,
            "by": f"migrated from {sources} (issue 186)",
            "set": s, "was": {}, "unset": [], "note": "Moved from the hand-curated project file(s)."}, notes


def build_offline(root):
    """Builds the site offline in a scratch copy of root. Returns its projects."""
    scratch = tempfile.mkdtemp()
    copy = os.path.join(scratch, "site")
    shutil.copytree(root, copy, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    subprocess.run([sys.executable, "build.py", "--offline"], cwd=copy, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=False)
    with open(os.path.join(copy, "projects.json"), encoding="utf-8") as handle:
        projects = json.load(handle)["projects"]
    shutil.rmtree(scratch, ignore_errors=True)
    return projects


def main(argv):
    dry = "--dry-run" in argv
    files = sorted(glob.glob(os.path.join(PROJECTS, "*.json")))
    rows = {}
    for path in files:
        row = json.load(open(path, encoding="utf-8"))
        fid = row.get("id") or os.path.basename(path)[:-5]
        if not permits_of(row):
            print(f"{fid}: no permit numbers, so nothing to anchor on. Left in place.")
            continue
        rows[path] = (fid, row)
    try:
        anchors = json.load(open(ANCHORS, encoding="utf-8"))
    except (OSError, ValueError):
        anchors = {"anchors": []}
    have = {a["permit"].upper() for a in anchors["anchors"]}
    for path, (fid, row) in rows.items():
        a = anchor_for(fid, row)
        if a["permit"] not in have:
            anchors["anchors"].append(a)
            have.add(a["permit"])
    if dry:
        print(json.dumps(anchors, indent=1))
        return
    with open(ANCHORS, "w", encoding="utf-8") as handle:
        json.dump(anchors, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    for path in rows:
        os.remove(path)

    try:
        before = {p["id"]: p for p in json.load(open("projects.json", encoding="utf-8"))["projects"]}
    except (OSError, ValueError, KeyError):
        before = {}
    built = build_offline(".")
    holder = {}
    for p in built:
        for n in p.get("permitNumbers") or []:
            holder.setdefault(n.upper(), p)
    landed = {}
    for path, (fid, row) in rows.items():
        if fid in JOIN:
            print(f"{fid}: duplicate of {JOIN[fid]}; its permits joined that project.")
            continue
        if fid in MERGE:
            target = next((p for p in built if p["id"] == MERGE[fid]), None)
        else:
            # Its own permits first, then every permit its page held (the
            # build links permits by parcel: 37 E Everett's triplex permit was
            # withdrawn, and its townhomes permit carries on).
            target = next((holder[p] for p in permits_of(row) if p in holder), None) or next(
                (holder[n.upper()] for n in (before.get(fid) or {}).get("permitNumbers") or []
                 if n.upper() in holder), None)
        if not target:
            print(f"{fid}: not on the city's map yet (see the build notes / /admin/); edit saved for when it is.")
            target = {"id": "city-" + permits_of(row)[0].lower(), "name": row.get("name"), "permitNumbers": []}
        landed.setdefault(target["id"], (target, []))[1].append((path, row))
    for pid, (project, items) in landed.items():
        edit, notes = edit_for(project, items)
        for n in notes:
            print(n)
        if len(items) > 1:
            print(f"{project.get('name')}: {len(items)} files became one project ({edit['set'].get('name', project.get('name'))}).")
        stamp = re.sub(r"[-:]", "", edit["at"])[:15] + "Z"
        folder = os.path.join(EDITS, edit["at"][:4], edit["at"][5:7])
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f"{stamp}-{pid}-migrated.json"), "w", encoding="utf-8") as h:
            json.dump(edit, h, indent=2, ensure_ascii=False)
            h.write("\n")
    # Old page addresses that aren't permit numbers redirect by these
    # permits (pages.py), so links already shared keep working.
    moved_path = os.path.join("data", "moved-pages.json")
    try:
        moved_pages = json.load(open(moved_path, encoding="utf-8"))
    except (OSError, ValueError):
        moved_pages = {}
    for path, (fid, row) in rows.items():
        moved_pages[fid] = list(dict.fromkeys(permits_of(row) + [n.upper() for n in (before.get(fid) or {})
                                                                 .get("permitNumbers") or []]))
    with open(moved_path, "w", encoding="utf-8") as handle:
        json.dump(moved_pages, handle, indent=1, sort_keys=True)
        handle.write("\n")

    # Your earlier edits to a file's project follow it to its new id.
    new_id = {fid: pid for pid, (_, items) in landed.items() for path, row in items
              for fid in [rows[path][0]]}
    new_id.update({rows[path][0]: JOIN[rows[path][0]] for path in rows if rows[path][0] in JOIN})
    for f in glob.glob(os.path.join(EDITS, "**", "*.json"), recursive=True):
        try:
            e = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if e.get("project") in new_id and not f.endswith("-migrated.json"):
            fid = e["project"]
            path = next(p for p in rows if rows[p][0] == fid)
            e["permits"] = list(dict.fromkeys((e.get("permits") or []) + permits_of(rows[path][1])))
            e["project"] = new_id[fid]
            with open(f, "w", encoding="utf-8") as h:
                json.dump(e, h, indent=2, ensure_ascii=False)
                h.write("\n")
            print(f"Your edit {os.path.basename(f)} now points at {e['project']} (was {fid}).")
    print(f"Moved {len(rows)} project files onto {len(landed)} city-record projects.")


if __name__ == "__main__":
    main(sys.argv[1:])
