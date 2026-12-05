"""Compare two builds of projects.json, project by project (issue 186, phase 0).

    python3 tools/compare_builds.py OLD.json NEW.json [--max-drop 5]

Prints a Markdown report: projects added, projects gone, and for every
project in both, any change to its name, stage, homes (and where the number
came from), cost, stories, floor area, parking, pin (moved more than 25 m) or
page address. The pull-request workflow runs it on an offline build of the
base branch and one of the pull request, so the report shows what the code
change alone does to the map.

Exits 1 when more than --max-drop percent of the old projects are gone (the
same line the data refresh holds itself to, #79).
"""
import json
import math
import sys

NUMBERS = {"estCost": "Estimated cost", "sqft": "Floor area", "parking": "Parking stalls"}


def load(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    return {p["id"]: p for p in (data.get("projects", data) if isinstance(data, dict) else data)}


def number(p, label):
    f = next((f for f in p.get("fields") or [] if f.get("label") == label), None)
    digits = "".join(c for c in str((f or {}).get("value") or "") if c.isdigit())
    return int(digits) if digits else None


def facts(p):
    out = {
        "name": p.get("name") or "",
        "stage": p.get("status") or "",
        "homes": p.get("units"),
        "homes from": p.get("unitsSource") or "",
        "stories": p.get("stories"),
    }
    for key, label in NUMBERS.items():
        out[key] = number(p, label)
    return out


def metres(a, b):
    if None in (a.get("lat"), a.get("lng"), b.get("lat"), b.get("lng")):
        return 0 if a.get("lat") == b.get("lat") else float("inf")
    dy = (a["lat"] - b["lat"]) * 111_320
    dx = (a["lng"] - b["lng"]) * 111_320 * math.cos(math.radians(a["lat"]))
    return math.hypot(dx, dy)


def show(v):
    if v is None or v == "":
        return "—"
    return f"{v:,}" if isinstance(v, int) else str(v)


def compare(old, new):
    gone = sorted(set(old) - set(new), key=lambda i: old[i].get("name", ""))
    added = sorted(set(new) - set(old), key=lambda i: new[i].get("name", ""))
    changed = []
    for pid in sorted(set(old) & set(new), key=lambda i: new[i].get("name", "")):
        a, b = facts(old[pid]), facts(new[pid])
        diffs = [(k, a[k], b[k]) for k in a if a[k] != b[k]]
        moved = metres(old[pid], new[pid])
        if moved > 25:
            diffs.append(("pin", "", f"moved {moved:,.0f} m" if moved != float("inf") else "placed / unplaced"))
        if diffs:
            changed.append((pid, diffs))
    return gone, added, changed


def report(old, new):
    gone, added, changed = compare(old, new)
    lines = [f"**{len(old)} → {len(new)} projects.** {len(added)} added, {len(gone)} gone, {len(changed)} changed.", ""]

    def row(p):
        return f"| [{p.get('name') or p['id']}](/p/{p['id']}/) | {p.get('status') or '—'} | {show(p.get('units'))} |"

    if gone:
        lines += ["### Gone", "", "| Project | Stage | Homes |", "|---|---|---|"] + [row(old[i]) for i in gone] + [""]
    if added:
        lines += ["### Added", "", "| Project | Stage | Homes |", "|---|---|---|"] + [row(new[i]) for i in added] + [""]
    if changed:
        lines += ["### Changed", "", "| Project | What | Before | After |", "|---|---|---|---|"]
        for pid, diffs in changed:
            name = new[pid].get("name") or pid
            for n, (k, before, after) in enumerate(diffs):
                lines.append(f"| {f'[{name}](/p/{pid}/)' if n == 0 else ''} | {k} | {show(before)} | {show(after)} |")
        lines.append("")
    if not (gone or added or changed):
        lines.append("No project changes.")
    return "\n".join(lines), len(gone)


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    max_drop = 5.0
    if "--max-drop" in argv:
        max_drop = float(argv[argv.index("--max-drop") + 1])
        args = [a for a in args if a != argv[argv.index("--max-drop") + 1]]
    old, new = load(args[0]), load(args[1])
    text, gone = report(old, new)
    print(text)
    if old and gone * 100 / len(old) > max_drop:
        print(f"\n**More than {max_drop:g}% of projects are gone ({gone} of {len(old)}).**")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
