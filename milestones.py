"""Dated milestones for each project, for the timeline on its detail page.

build.py runs `add_milestones(projects, records, by_parcel, weekly, history)`
near the end. Each project gets:

  milestones        [{"date": "2026-03-31", "label": "...", "estimated": bool}, ...]
                    oldest first. Only dates the records actually hold.
  stageSinceExact   True when statusUpdated is the day a build first saw the
                    project at its stage; False when it was back-filled from a
                    permit date (every project already on the map on the first
                    run, and any project found for the first time later).

What the city's public records give, and what they don't:
  - Pre-development conference: the date it was filed.
  - Building permit: the date it was filed. The issue date when a weekly
    permit report covered it (exact), or else two years before the
    expiration date in a portal export (issue_dates(), marked estimated).
  - Construction: no inspections in the public records, so the first trade
    permit (electrical, plumbing, mechanical) filed after the building permit
    stands in for it, marked estimated.
  - Finaled permits carry no date in the public layer, so completion has none.
  - Final plat: the date the city's plat map gives it was recorded (plats.py).
  - Water meters installed, and the day a build first saw the project in the
    city's rental registry (movein.py).
Standard library only.
"""

import re
from datetime import date, datetime, timedelta

FINAL = re.compile(r"^(co final|final|final inspection done|finaled|completed|closed)$", re.I)
TRADE = re.compile(r"electrical|plumbing|mechanical|limited energy", re.I)
METER = re.compile(r"^water meter", re.I)
BUILDING = ("Commercial Building New", "Commercial Change of Use", "Residential Building Permit")

# The daily build started recording stage changes on this date. A "since" date
# before it was back-filled from permit dates, so it is an estimate.
HISTORY_START = "2026-11-26"

# The milestone that marks the start of each stage. Under Construction and
# Complete have none the public records can date exactly.
STAGE_EVENT = {
    "Pre-Application": "Pre-development conference filed",
    "Applied": ("Building permit filed", "First of"),
    "Approved": "Building permit issued",
}


def _iso(us_date):
    try:
        return datetime.strptime(us_date or "", "%m/%d/%Y").date().isoformat()
    except ValueError:
        return ""


def _earliest(dates):
    dates = sorted(d for d in dates if d)
    return dates[0] if dates else ""


# Since 2024 a Spokane building permit expires two years after it is issued,
# so a portal export's expiration date gives the issue date: Dec 2026, it held
# for 232 of the 235 permits a weekly report also dated (the 3 were extended).
# Before 2024 permits ran a year from other dates, so older dates are skipped.
VALID_DAYS = 730
TWO_YEAR_RULE = "2024-01-01"
ISSUED_STATUS = re.compile(r"^(issued|final|final inspection done|co final)$", re.I)


def issue_dates(ids, weekly, exports=None):
    """{permit: (date, estimated)} for the permits whose issue date is known."""
    out = {}
    for i in ids:
        exact = _iso((weekly.get(i) or {}).get("issue_date"))
        if exact:
            out[i] = (exact, False)
            continue
        rec = (exports or {}).get(i) or {}
        if not ISSUED_STATUS.match(rec.get("status") or ""):
            continue
        expires = _iso(rec.get("expires"))
        if not expires:
            continue
        guess = (date.fromisoformat(expires) - timedelta(days=VALID_DAYS)).isoformat()
        if TWO_YEAR_RULE <= guess <= date.today().isoformat() and guess >= (rec.get("date") or ""):
            out[i] = (guess, True)
    return out


def milestones_for(project, records, by_parcel, weekly, exports=None):
    shown = {x["id"]: x for x in project.get("permits") or []}
    ids = set(shown) | set(project.get("permitNumbers") or [])
    own = [records[i] for i in ids if i in records]

    def kind(permit_id):
        r = records.get(permit_id)
        if r and r.get("kind"):
            return r["kind"]
        t = (shown.get(permit_id) or {}).get("type", "")
        if t == "Pre-Development Conference":
            return "predev"
        return "building" if t in BUILDING else "other"

    def opened(permit_id):
        return (shown.get(permit_id) or {}).get("opened") or (records.get(permit_id) or {}).get("opened", "")

    events = []

    predev = _earliest(opened(i) for i in ids if kind(i) == "predev")
    if predev:
        events.append({"date": predev, "label": "Pre-development conference filed", "estimated": False})

    buildings = [i for i in ids if kind(i) == "building"]
    filed = _earliest(opened(i) for i in buildings)
    if filed:
        n = len(buildings)
        events.append({"date": filed, "label": "Building permit filed" if n == 1 else f"First of {n} building permits filed", "estimated": False})

    known = issue_dates(ids, weekly, exports)
    for i, (d, _) in known.items():
        if i in shown:
            shown[i]["issued"] = d          # changes.py dates "issued" lines with it
    # The last thing the city filed or issued here, trade and utility permits
    # included (issue 440). Estimated issue dates and your own edits aren't filings.
    # Every date is one the page's permit table or timeline can show.
    days = [opened(i) for i in ids] + [d for d, guess in known.values() if not guess]
    days.append((project.get("plat") or {}).get("finalDate") or "")
    if not (project.get("stageSource") or "").startswith("edited by hand"):
        days.append(project.get("lastActivity") or "")
    days = [d[:10] for d in days if re.match(r"\d{4}-\d{2}-\d{2}", d or "") and d[:10] <= date.today().isoformat()]
    project.pop("lastFiling", None)
    if days:
        project["lastFiling"] = max(days)
    dated = sorted(known[i] for i in buildings if i in known)
    if dated:
        events.append({"date": dated[0][0], "label": "Building permit issued", "estimated": dated[0][1]})

    if filed:
        parcels = {r["parcel"] for r in own if r.get("parcel")}
        if project.get("parcelId"):
            parcels.add(project["parcelId"])
        trades = [r["opened"] for parcel in parcels for r in by_parcel.get(parcel, [])
                  if TRADE.search(r.get("type", "")) and r.get("opened", "") >= filed]
        first_trade = _earliest(trades)
        if first_trade:
            events.append({"date": first_trade, "label": "First trade permit filed; construction likely under way", "estimated": True})
        meters = [r["opened"] for parcel in parcels for r in by_parcel.get(parcel, [])
                  if METER.search(r.get("type", "")) and r.get("opened", "") >= filed]
        first_meter = _earliest(meters)
        if first_meter:
            events.append({"date": first_meter, "label": "Water meter permit filed",
                           "estimated": False})

    final_plat = (project.get("plat") or {}).get("finalDate")
    if final_plat:
        events.append({"date": final_plat, "label": "Final plat recorded", "estimated": False})

    # Signs the homes are finished (movein.py).
    meters = project.get("meters") or {}
    if meters.get("first"):
        n = meters.get("count") or 1
        events.append({"date": meters["first"], "estimated": False,
                       "label": "Water meter installed" if n == 1 else f"First of {n} water meters installed"})
    rental = project.get("rental") or {}
    if rental.get("since"):
        homes = rental.get("homes")
        events.append({"date": rental["since"], "estimated": False,
                       "label": "Registered as a rental" + (f" ({homes} homes)" if homes and homes > 1 else "")})

    events.sort(key=lambda e: e["date"])
    return events


def evidence(p):
    """(date, exact) of the earliest record that shows the project at its
    stage, or None. Used to check a date a build "saw" a stage change: when
    the records showed the stage well before, the change was the site's
    (a new rule, better matching, an export), not the city's."""
    ms = p.get("milestones") or []

    def first(test):
        got = sorted((m["date"], not m["estimated"]) for m in ms if test(m["label"]))
        return got[0] if got else None

    stage = p.get("status")
    if stage == "Pre-Application":
        return first(lambda t: t.startswith("Pre-development conference filed"))
    if stage == "Applied":
        return first(lambda t: t == "Building permit filed" or t.endswith("building permits filed"))
    if stage == "Approved":
        return first(lambda t: t.startswith(("Building permit issued", "Final plat recorded")))
    if stage == "Under Construction":
        found = first(lambda t: t.startswith(("First trade permit", "Water meter permit filed")))
        return (found[0], False) if found else None          # a sign, never the start itself
    if stage == "Complete":
        ends = [i.get("finalDate") for i in p.get("incentives") or [] if i.get("finalDate")]
        if ends:
            return (min(ends), True)                           # MFTE final certificate
        last = (p.get("meters") or {}).get("last")
        return (last, False) if last else None
    return None


# A build that saw a stage change within this many days of the record that
# shows it is believed; further apart, the record's date is used.
SLACK_DAYS = 14


def add_milestones(projects, records, by_parcel, weekly, history, exports=None):
    for p in projects:
        try:
            p["milestones"] = milestones_for(p, records, by_parcel, weekly, exports)
        except Exception:  # never let the timeline hold up a build
            p["milestones"] = []
        entry = history.get(p.get("id")) or {}
        since = p.get("statusUpdated") or ""
        # Only the event that defines the stage can confirm its date.
        defining = STAGE_EVENT.get(p.get("status"))
        known = {e["date"] for e in p["milestones"]
                 if not e["estimated"] and defining and e["label"].startswith(defining)}
        seen = entry.get("exact") and entry.get("stage") == p.get("status")
        if seen:
            exact = True                      # a build saw the change happen
            mine = ({"status", "statusUpdated"} & set(p.get("edited") or [])     # his edits always win
                    or (p.get("stageSource") or "").startswith("edited by hand"))
            shown = evidence(p) if p.get("autoAdded") and not mine else None
            if shown and since and shown[0] < since and (
                    date.fromisoformat(since) - date.fromisoformat(shown[0])).days > SLACK_DAYS:
                since = p["statusUpdated"] = shown[0]
                exact = shown[1]
        elif not p.get("autoAdded") and since:
            exact = True                      # typed into the sheet
        else:
            # Back-filled: right when it is the date of a real event (the
            # permit that was filed or issued), otherwise an estimate.
            exact = since in known or since > HISTORY_START
        p["stageSinceExact"] = bool(since) and exact
        # A back-filled Under Construction date is just the last permit filed,
        # which can predate the first trade permit that points to construction.
        # Use that trade permit's date instead (still an estimate).
        if p.get("status") == "Under Construction" and not p["stageSinceExact"] and not seen:
            trade = [e["date"] for e in p["milestones"] if e["label"].startswith("First trade permit")]
            if trade:
                p["statusUpdated"] = trade[0]
    return projects
