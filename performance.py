#!/usr/bin/env python3
"""
Spokane development performance model (issue 336): what actually happens to
housing projects here, measured from the city's own records. A backend model:
no page reads it directly. The pro forma is tested against it (evidence.py
turns its figures into evidence items with a status, and proforma/register.json
records which assumptions the record supports).

Step 1 (this file so far): outcomes.
  Permit cohorts  Every housing building permit for 2+ homes filed since 2020,
                  grouped into projects (one project, one vote), with its best
                  outcome today: built, issued, approved, applied, or dead
                  (expired, withdrawn, void). Cohorts at least three years old
                  have mostly resolved, so their shares are the base rates.
  Tracked         The projects on the site by building type and stage, with
                  homes and the share stalled.

Later steps add value after completion, submarkets and competing supply, and a
backtest of the pro forma on finished projects.

Writes data/performance.json. Standard library only.
"""

import os
import sys
from collections import Counter, defaultdict
from datetime import date

import accela
import city_records as cr
import forecast
import stage_odds

OUT = os.path.join("data", "performance.json")
SINCE = date(2020, 1, 1)
RESOLVED_YEARS = 3       # a cohort this old has mostly resolved
MIN_N = 20               # fewer projects than this and a share is marked thin
REPEAT_MIN = 20          # a unit count this big, repeated on several permits, is the project's total
OUTCOMES = ("built", "issued", "approved", "applied", "dead")
GROUPS = forecast.GROUPS


def projects_of(sample, tracked_units=None):
    """Permits (forecast.permits rows) -> one row per project.

    Outcome is the best of its permits, so a refiled permit doesn't count the
    project as dead. Homes come from the site's project when a permit belongs to
    one (its count has passed the trust ladder); otherwise they add up across
    buildings, except a big count repeated on several permits, which is a
    project total or a misread unit number: such a project counts as a project
    but its homes are left out of the totals."""
    tracked_units = tracked_units or {}
    by = defaultdict(list)
    for p in sample:
        by[p["key"]].append(p)
    out = []
    for key, ps in by.items():
        live = [p for p in ps if p["outcome"] != "dead"]
        counts = [p["units"] for p in live or ps]
        # A big count typed on several permits is a project (or phase) total: once.
        big = {c for c in counts if c >= REPEAT_MIN and counts.count(c) > 1}
        repeated = bool(big)
        if not live:      # dead permits only: likely refilings of one building, so the largest
            homes = max(counts)
        else:
            homes = sum(big) + sum(c for c in counts if c not in big)
        known = [tracked_units[p["id"]] for p in ps if tracked_units.get(p["id"])]
        if known:
            homes, repeated = max(known), False
        best = max(ps, key=lambda p: stage_odds.RANK[p["outcome"]])["outcome"]
        out.append({"key": key, "filed": min(p["filed"] for p in ps), "homes": homes,
                    "group": forecast.group_of(homes), "outcome": best,
                    "permits": len(ps), "repeated": repeated, "tracked": bool(known)})
    return out


def share(counter, n):
    return {o: round(counter[o] / n, 3) for o in OUTCOMES} if n else {}


def cohorts(rows, today):
    """Outcome counts by filing year and size, plus base rates from resolved years."""
    years = defaultdict(lambda: {g: Counter() for g in GROUPS})
    for r in rows:
        c = years[r["filed"].year][r["group"]]
        c[r["outcome"]] += 1
        if not r["repeated"]:
            c["homes"] += r["homes"]
    table = []
    for y in sorted(years):
        for g in GROUPS:
            c = years[y][g]
            n = sum(c[o] for o in OUTCOMES)
            if n:
                table.append({"year": y, "group": g, "projects": n, "homes": c["homes"],
                              **{o: c[o] for o in OUTCOMES}})
    last = today.year - RESOLVED_YEARS
    rates = {}
    for g in GROUPS:
        c = Counter()
        for y in years:
            if y <= last:
                c.update(years[y][g])
        n = sum(c[o] for o in OUTCOMES)
        rates[g] = {"years": [min(years), last] if years else None, "projects": n, "homes": c["homes"],
                    "share": share(c, n), "thin": n < MIN_N}
    return table, rates


def tracked(projects):
    """The site's projects (2+ homes) by building type and stage."""
    out = defaultdict(lambda: {"projects": 0, "homes": 0, "stages": Counter()})
    for p in projects:
        if (p.get("units") or 0) < 2:
            continue
        t = out[p.get("buildingType") or "Other"]
        t["projects"] += 1
        t["homes"] += p["units"]
        t["stages"][p.get("status") or "Unknown"] += 1
    rows = []
    for name, t in sorted(out.items(), key=lambda kv: -kv[1]["homes"]):
        st = dict(t["stages"])
        rows.append({"type": name, "projects": t["projects"], "homes": t["homes"], "stages": st,
                     "stalledShare": round(st.get("Stalled", 0) / t["projects"], 3)})
    return rows


def run(today=None, records=None, projects=None, city=None, exports=None):
    today = today or date.today()
    if records is None or projects is None:
        loaded, saved = stage_odds.load()
        records = loaded if records is None else records
        projects = saved if projects is None else projects
    city = cr.load_json(cr.CACHE_PATH, {}).get("records", {}) if city is None else city
    exports = cr.load_json(accela.ARCHIVE, {}).get("records", {}) if exports is None else exports
    sample = forecast.permits(records, city, {}, exports, today, since=SINCE)
    units = {pid.upper(): p["units"] for p in projects if (p.get("units") or 0) >= 2
             for pid in p.get("permitNumbers") or []}
    rows = projects_of(sample, units)
    table, rates = cohorts(rows, today)
    notes = []
    rep = [r["key"] for r in rows if r["repeated"]]
    if rep:
        notes.append(f"{len(rep)} project(s) not on the site repeat a big home count on several permits"
                     " (a project total or a misread unit number); counted as projects, left out of home totals.")
    return {"version": 1, "asOf": today.isoformat(),
            "source": "City of Spokane building permits (Accela exports and the city's permit map), filed since "
                      + SINCE.isoformat() + "; projects tracked on Spokane in Progress",
            "outcomes": {"rates": rates, "byYear": table, "permits": len(sample), "projects": len(rows),
                         "tracked": sum(r["tracked"] for r in rows)},
            "tracked": tracked(projects), "notes": notes}


def main(argv, projects=None, today=None):
    result = run(today, projects=projects)
    cr.save_json(OUT, result)
    for g, r in result["outcomes"]["rates"].items():
        s = r["share"]
        print(f"performance: {g} homes, filed {r['years'][0]}-{r['years'][1]}: {r['projects']} projects,"
              f" {round(100 * s.get('built', 0))}% built, {round(100 * s.get('dead', 0))}% dropped"
              + (" (thin)" if r["thin"] else ""))


if __name__ == "__main__":
    main(sys.argv[1:])
