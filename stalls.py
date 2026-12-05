"""
Stalled projects (issue 194, phase 1).

A pre-development conference is a meeting, not a commitment, and a building
permit can expire. This step, run after hand edits, marks projects that have
gone quiet:

  - Under exploration (Pre-Application) with no city filing for 18 months.
  - Applied with every building permit expired, withdrawn or voided
    (city_records.assess() already returns Stalled for those).

A filing counts as activity when it's a pre-development conference, a SEPA
review, a building permit (whatever became of it), a plat or an incentive
application on the project. Trade and demolition permits don't: a project
with no building permit can't be building. A stage you set by hand counts
as activity on the day you set it.

Coming back is automatic: the build works out each project's stage fresh
every day, so a new pre-dev makes it Pre-Application again and a building
permit makes it Applied. A project you marked Stalled by hand comes back
too when the city files something after the day you marked it; the build
says so in its notes.

Projects that are Pre-Application or Applied on a preliminary plat are left
alone: a plat runs on its own clock.

Writes on each stalled project: stalledFrom ("Pre-Application" or
"Applied"), stalledSince, and on every project with a known date,
lastActivity. Standard library only.
"""

import re
from datetime import date

import city_records as cr

STALL_MONTHS = 18
ACTIVITY_TYPES = re.compile(r"pre-development|sepa|plat|incentive|parking to people", re.I)
BUILDING_TYPES = {"Commercial Building New", "Commercial Change of Use", "Commercial Building Addition",
                  "Residential Building Permit", "Commercial Building Remodel"}


def months_later(day, n):
    """The same day n months later (clamped to the month's last day)."""
    y, m = divmod(day.month - 1 + n, 12)
    y, m = day.year + y, m + 1
    for d in (day.day, 30, 29, 28):
        try:
            return date(y, m, d)
        except ValueError:
            continue


def _day(text):
    text = (text or "").strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return date.fromisoformat(text[:10])
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", text)     # an export's expiration date
    return date(int(m.group(3)), int(m.group(1)), int(m.group(2))) if m else None


def filings(p, records, exports):
    """[(day, record)] for the project's permits that count as activity."""
    ids = {x.upper() for x in p.get("permitNumbers") or []}
    ids |= {x["id"].upper() for x in p.get("permits") or [] if x.get("id")}
    out = []
    for pid in ids:
        r = records.get(pid) or {}
        e = exports.get(pid) or {}
        kind, t = r.get("kind"), r.get("type") or e.get("type") or ""
        counts = kind in ("building", "predev") or t in BUILDING_TYPES or ACTIVITY_TYPES.search(t)
        day = _day(r.get("opened") or e.get("date"))
        if counts and day:
            out.append((day, {"id": pid, "type": t, "status": r.get("status") or e.get("status") or "",
                              "expires": e.get("expires") or ""}))
    return out


def hand_day(p):
    """The day you set the stage by hand, or None."""
    if (p.get("stageSource") or "").startswith("edited by hand"):
        return _day(p.get("statusUpdated"))
    return None


def on_plat(p):
    return (p.get("stageSource") or "").startswith("city plat map")


def migrated(p, history):
    """True when the stage came from a hand-curated file moved onto city
    records (issue 186), not from a choice made in the editor."""
    edits = [e for e in (history or {}).get(p["id"], []) if "status" in (e.get("set") or {})]
    return bool(edits) and edits[-1].get("file", "").endswith("-migrated.json")


def apply(projects, records, exports, today=None, history=None):
    """Marks stalled projects in place; returns build notes. history: the
    edits applied to each project (edits.apply's history_out)."""
    today = today or date.today()
    notes = []
    for p in projects:
        auto = p.pop("_autoStatus", None)
        for key in ("stalledFrom", "stalledSince", "lastActivity"):
            p.pop(key, None)
        if on_plat(p):
            continue
        found = filings(p, records, exports)
        days = [d for d, _ in found]
        edited = hand_day(p)
        if edited and migrated(p, history):
            # An old file's stage isn't a decision: the city's dead permits win.
            edited = None
            if auto == "Stalled" and p.get("status") != "Stalled":
                p["status"] = "Stalled"
                p["stageSource"] = "city permit records: building permits withdrawn or expired"
        last = max(days + ([edited] if edited else []), default=None)
        if last:
            p["lastActivity"] = last.isoformat()
        label = p.get("name") or p["id"]

        # Marked Stalled by hand, and the city has filed something since: back.
        if p.get("status") == "Stalled" and edited and auto and auto != "Stalled":
            newer = sorted(r["id"] for d, r in found if d > edited)
            if newer:
                p["status"] = auto
                p["stageSource"] = f"city permit records: new filing since you marked it stalled ({', '.join(newer)})"
                p["statusUpdated"] = max(d for d, _ in found).isoformat()
                notes.append(f"{label}: you marked it stalled on {edited.isoformat()}, but the city has filed "
                             f"{', '.join(newer)} since, so it's shown as {auto} again. Mark it stalled again if that's wrong.")

        status = p.get("status")
        if status == "Pre-Application" and last and months_later(last, STALL_MONTHS) <= today:
            since = months_later(last, STALL_MONTHS)
            p["status"] = "Stalled"
            p["stalledFrom"] = "Pre-Application"
            p["stalledSince"] = since.isoformat()
            p["statusUpdated"] = since.isoformat()
            p["stageSource"] = f"city permit records: no filings since {last.isoformat()} (18 months)"
        elif status == "Stalled" and not edited:
            # From the city's records: every building permit is dead.
            dead = [(d, r) for d, r in found if r["type"] in BUILDING_TYPES or records.get(r["id"], {}).get("kind") == "building"]
            ends = [x for x in (_day(r["expires"]) for _, r in dead) if x and x <= today]
            since = max(ends) if ends else _day(p.get("statusUpdated")) or today
            p["stalledFrom"] = "Applied"
            p["stalledSince"] = since.isoformat()
            p["statusUpdated"] = since.isoformat()
        elif status == "Stalled":
            p["stalledFrom"] = "Applied" if any(r["type"] in BUILDING_TYPES for _, r in found) else "Pre-Application"
            p["stalledSince"] = edited.isoformat()
    return notes


def dead_too_long(own, today=None, months=None):
    """A stalled-after-applying group whose last filing is older than the
    pre-dev window (city_records.PREDEV_MONTHS) is dropped, as old pre-devs are."""
    today = today or date.today()
    months = months or cr.PREDEV_MONTHS
    last = max((_day(r.get("opened")) for r in own if _day(r.get("opened"))), default=None)
    return last is None or months_later(last, months) <= today
