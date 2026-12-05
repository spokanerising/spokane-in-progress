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


def moves(old, new):
    """{old id: new id} for projects whose id changed but whose permits
    didn't go anywhere else: the first new project holding one of its
    permit numbers (the site redirects the old page there, pages.py)."""
    holder = {}
    for pid in sorted(new, key=lambda i: i in old):       # new ids first, then merges into old ones
        for n in new[pid].get("permitNumbers") or []:
            holder.setdefault(n.upper(), pid)
    out = {}
    for pid in set(old) - set(new):
        to = next((holder[n.upper()] for n in old[pid].get("permitNumbers") or [] if n.upper() in holder), None)
        if to:
            out[pid] = to
    return out


def compare(old, new):
    moved = moves(old, new)
    gone = sorted(set(old) - set(new) - set(moved), key=lambda i: old[i].get("name", ""))
    added = sorted(set(new) - set(old) - set(moved.values()), key=lambda i: new[i].get("name", ""))
    merged = {o: n for o, n in moved.items() if n in old}
    changed = []
    pairs = [(p, p) for p in set(old) & set(new)] + sorted((o, n) for o, n in moved.items() if n not in old)
    for pid, nid in sorted(pairs, key=lambda x: new[x[1]].get("name", "")):
        a, b = facts(old[pid]), facts(new[nid])
        if pid != nid:
            a["page"], b["page"] = f"/p/{pid}/", f"/p/{nid}/"
        diffs = [(k, a[k], b[k]) for k in a if a[k] != b[k]]
        dist = metres(old[pid], new[nid])
        if dist > 25:
            diffs.append(("pin", "", f"moved {dist:,.0f} m" if dist != float("inf") else "placed / unplaced"))
        if diffs:
            changed.append((nid, diffs))
    return gone, added, changed, merged


def report(old, new):
    gone, added, changed, merged = compare(old, new)
    lines = [f"**{len(old)} → {len(new)} projects.** {len(added)} added, {len(gone)} gone, {len(merged)} merged, "
             f"{len(changed)} changed "
             f"(a new page address counts as a change; the old one redirects).", ""]

    def row(p):
        return f"| [{p.get('name') or p['id']}](/p/{p['id']}/) | {p.get('status') or '—'} | {show(p.get('units'))} |"

    if gone:
        lines += ["### Gone", "", "| Project | Stage | Homes |", "|---|---|---|"] + [row(old[i]) for i in gone] + [""]
    if merged:
        lines += ["### Merged into another project (the old page redirects)", "", "| Project | Now part of |", "|---|---|"]
        lines += [f"| {old[o].get('name') or o} (`{o}`) | [{new[n].get('name')}](/p/{n}/) |" for o, n in sorted(merged.items())] + [""]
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
