"""What changed on each project, as the daily build sees it (issue 164).

Each build compares today's projects with the last build's snapshot and adds
dated lines to data/project-changes.json:

  - "Added to the map"
  - "Moved to Approved" (a stage change)
  - "Homes revised from 180 to 200" (or "Homes: 24" when a count first appears)
  - "Building permit filed" / "Building permit issued" for the permits that
    say the most (building, demolition, grading, plats, SEPA, pre-development
    conferences); trade and utility permits are left out as noise.

Only public facts: a hand edit shows up as what it changed, never as an edit.
Dates are the build's day (Pacific) unless a permit's own filing date is
known. The file keeps the newest MAX_PER_PROJECT lines per project, and the
date it started tracking ("since"), which project pages print.

tools/backfill_changes.py replays the daily data refreshes in git history
through update(), to fill in the weeks before this file existed.
Standard library only.
"""

import json
import os
import re

import branding

PATH = os.path.join("data", "project-changes.json")
MAX_PER_PROJECT = 30
STAGE_ORDER = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete"]
# "Moved to under exploration": the stage words every page uses (brand/brand.json).
STAGE_WORDS = {name: label.lower() for name, label in branding.STAGE_LABEL.items()}
# Permits worth a line. Trades and utilities (electrical, plumbing, water
# meters, sewer taps...) come in dozens and say little on their own.
NOTABLE = re.compile(r"building|demolition|grading|plat|sepa|pre-development|change of use|design review", re.I)
NOISE = re.compile(r"electric|mechanical|plumb|water|sewer|meter|tap|fire|sign|fence|ramp|solar", re.I)
DONE = re.compile(r"^(issued|final|co final|completed)", re.I)


def today_pacific():
    import pipeline_history
    return pipeline_history.today_pacific()


def load(path=PATH):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict) and isinstance(data.get("events"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"since": "", "snapshot": {}, "events": {}}


def notable(permit):
    t = permit.get("type") or ""
    return bool(NOTABLE.search(t)) and not NOISE.search(t)


def permit_words(permit):
    """'Building permit', 'Demolition permit', 'Short plat (final)'."""
    t = (permit.get("type") or "").strip()
    low = t.lower()
    for key, words in (("pre-development", "Pre-development conference"), ("sepa", "Environmental review (SEPA)"),
                       ("short plat", "Short plat"), ("plat", "Plat"), ("demolition", "Demolition permit"),
                       ("grading", "Grading permit"), ("change of use", "Change-of-use permit"),
                       ("design review", "Design review"), ("building", "Building permit")):
        if key in low:
            return words
    return t[:1].upper() + t[1:].lower() if t else "Permit"


def snap_of(p):
    return {"status": p.get("status"), "units": p.get("units") if isinstance(p.get("units"), int) and p["units"] > 0 else None,
            "permits": {x["id"]: x.get("status") or "" for x in p.get("permits") or [] if x.get("id") and notable(x)}}


STALL_LINES = {k["from"]: f'{k["label"]}: {k["why"]}' for k in branding.STALLED}


def stage_line(old, new, stalled_from=None):
    words = STAGE_WORDS.get(new, (new or "").lower())
    if new == "Stalled":
        return STALL_LINES.get(stalled_from, "Marked stalled")
    if old == "Stalled":                     # issue 194: a new filing brings it back
        if new == "Pre-Application":
            return "Back under exploration: new pre-development conference filed"
        return f"Moving again: {words}"
    if old in STAGE_ORDER and new in STAGE_ORDER and STAGE_ORDER.index(new) < STAGE_ORDER.index(old):
        return f"Stage changed back to {words}"
    return f"Moved to {words}"


def diff(before, p, day):
    """Lines for one project: before is its last snapshot (None if new)."""
    now = snap_of(p)
    if before is None:
        return [(day, "Added to the map")]
    lines = []
    if before.get("status") != now["status"] and now["status"]:
        lines.append((day, stage_line(before.get("status"), now["status"], p.get("stalledFrom"))))
    if before.get("units") != now["units"] and now["units"]:
        lines.append((day, f"Homes revised from {before['units']:,} to {now['units']:,}" if before.get("units")
                      else f"Home count added: {now['units']:,}"))
    old = before.get("permits") or {}
    by_id = {x["id"]: x for x in p.get("permits") or [] if x.get("id")}
    for pid, status in now["permits"].items():
        x = by_id[pid]
        if pid not in old:
            # A permit the project gained: dated by its own filing date when it has one.
            lines.append(((x.get("opened") or day)[:10], f"{permit_words(x)} filed ({pid})"))
        if DONE.match(status) and not DONE.match(old.get(pid, "")):
            words = permit_words(x)
            final = bool(re.match(r"^(final|co final|completed)", status, re.I))
            if not words.endswith("permit"):
                done = {"Pre-development conference": "held"}.get(words, "completed")
            else:
                done = "finaled" if final else "issued"
            lines.append((day, f"{words} {done} ({pid})"))
    return lines


UNITS = re.compile(r"^Homes revised from ([\d,]+) to ([\d,]+)$")


def net_units(lines):
    """A home count that goes back where it was (2 to 1, then 1 to 2) was a
    correction, not news: both lines go. Lines are newest first."""
    out = list(lines)
    changed = True
    while changed:
        changed = False
        for i, (_, t) in enumerate(out):
            m = UNITS.match(t)
            if not m:
                continue
            # the next older units line
            j = next((k for k in range(i + 1, len(out)) if UNITS.match(out[k][1])), None)
            if j is not None:
                o = UNITS.match(out[j][1])
                if o.group(1) == m.group(2) and o.group(2) == m.group(1):
                    del out[i], out[j - 1]
                    changed = True
                    break
                if o.group(2) == m.group(1):          # 180 to 190, then 190 to 200: one line, 180 to 200
                    out[i] = [out[i][0], f"Homes revised from {o.group(1)} to {m.group(2)}"]
                    del out[j]
                    changed = True
                    break
    return out


def update(projects, path=PATH, day=None, write=True):
    """Compare with the last snapshot, add today's lines, save. Returns the data."""
    day = day or today_pacific()
    data = load(path)
    first_run = not data["snapshot"]
    if first_run:
        data["since"] = day
    events = data["events"]
    for p in projects:
        pid = p.get("id")
        if not pid:
            continue
        before = data["snapshot"].get(pid)
        if first_run:
            lines = []           # nothing to compare with: start tracking today
        else:
            lines = diff(before, p, day)
            if before is None:
                # A project that came in with permits already filed: those are
                # history, not news, so only its filing dates are kept.
                lines += [((x.get("opened") or "")[:10], f"{permit_words(x)} filed ({x['id']})")
                          for x in p.get("permits") or [] if x.get("id") and x.get("opened") and notable(x)]
        if any(t == "Added to the map" for _, t in events.get(pid, [])):
            lines = [(d, t) for d, t in lines if t != "Added to the map"]   # back after a gap: said once
        if lines:
            have = {(d, t) for d, t in (tuple(e) for e in events.get(pid, []))}
            new = [[d, t] for d, t in lines if (d, t) not in have]
            if new:
                kept = sorted(events.get(pid, []) + new, key=lambda e: e[0], reverse=True)
                events[pid] = net_units(kept)[:MAX_PER_PROJECT]
        data["snapshot"][pid] = snap_of(p)
    # A project that leaves the map keeps its snapshot and lines, so if it
    # comes back it isn't "added" again and its history carries on.
    if write:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=1, sort_keys=True, ensure_ascii=False)
            handle.write("\n")
    return data


# Lines saved before the stage words were shared (issue 247 part B), read in
# today's words so a project's timeline matches the rest of the site.
OLD_WORDS = {f"Stalled: {k['why']}": STALL_LINES[k["from"]] for k in branding.STALLED}
OLD_WORDS.update({"Moved to pre-application": f"Moved to {STAGE_WORDS['Pre-Application']}",
                  "Stage changed back to pre-application": f"Stage changed back to {STAGE_WORDS['Pre-Application']}"})


def lines_for(data, pid):
    """[(date, text)] newest first, for a project's page."""
    return [(e[0], OLD_WORDS.get(e[1], e[1]), *e[2:]) for e in (data or {}).get("events", {}).get(pid, [])]
