#!/usr/bin/env python3
"""
Spokane development performance model (issue 336): what actually happens to
housing projects here, measured from the city's own records. A backend model:
no page reads it directly. The pro forma is tested against it (evidence.py
turns its figures into evidence items with a status, and proforma/register.json
records which assumptions the record supports).

Step 1: outcomes.
  Permit cohorts  Every housing building permit for 2+ homes filed since 2020,
                  grouped into projects (one project, one vote), with its best
                  outcome today: built, issued, approved, applied, or dead
                  (expired, withdrawn, void). Cohorts at least three years old
                  have mostly resolved, so their shares are the base rates.
  Tracked         The projects on the site by building type and stage, with
                  homes and the share stalled.

Step 2: value after completion. For every built project, the county's
  assessed market value (SCOUT, five tax years) and sales of its parcels, per
  home. `--values` (monthly, in market.yml: the county's hosts answer GitHub,
  not every machine) asks the county and saves data/performance-parcels.json;
  the daily build only reads that file. A value counts once it has settled
  (the year before was within a fifth of it, so the building was finished by
  then) and only if it is plausibly the whole project (a parcel that holds a
  sliver of it, say before a plat splits, reads as a few thousand a home).

Later steps add submarkets and competing supply, and a backtest of the pro
forma on finished projects.

Writes data/performance.json. Standard library only.
"""

import os
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

import accela
import city_records as cr
import forecast
import stage_odds

OUT = os.path.join("data", "performance.json")
PARCELS = os.path.join("data", "performance-parcels.json")
ASK_EVERY_DAYS = 90      # SCOUT's values change once a year
ASK_PER_RUN = 200        # parcels asked per --values run (about a second each)
SETTLED = 0.8            # last year's value at least this share of this year's: finished by then
MIN_PER_HOME = 20000     # less than this a home: the parcel isn't the whole project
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
                    "permits": len(ps), "repeated": repeated, "tracked": bool(known),
                    "ids": sorted(p["id"] for p in ps),
                    "issued": min((p["issued"] for p in ps if p.get("issued")), default=None)})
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


def pins_of(rows, records, projects):
    """{project key: [parcel ids]} from the permits' parcels and, for projects on the site, the site's parcels."""
    site = {}
    for p in projects:
        for pid in p.get("permitNumbers") or []:
            site[pid.upper()] = [x for x in p.get("parcels") or ([p["parcelId"]] if p.get("parcelId") else []) if x]
    out = {}
    for r in rows:
        pins = set()
        for pid in r["ids"]:
            pins.update(site.get(pid, []))
            if (records.get(pid) or {}).get("parcel"):
                pins.add(str(records[pid]["parcel"]).strip())
        if pins:
            out[r["key"]] = sorted(pins)
    return out


def per_home(r, pins, cache):
    """Settled assessed value and whole-property sales after issue, per home, for one built project."""
    years = defaultdict(int)
    have = defaultdict(int)
    for pin in pins:
        for v in (cache.get(pin) or {}).get("values") or []:
            years[v["year"]] += v["total"]
            have[v["year"]] += 1
    full = sorted(y for y in years if have[y] == len(pins))
    out = {"key": r["key"], "group": r["group"], "homes": r["homes"], "pins": len(pins)}
    if len(full) >= 2:
        last, prev = years[full[-1]], years[full[-2]]
        v = last / r["homes"]
        out.update(year=full[-1], value=round(v), settled=prev >= SETTLED * last, whole=v >= MIN_PER_HOME)
    # Sales at least six months after the permit was issued: the building, not the land.
    after = (r["issued"] + timedelta(days=182)).isoformat() if r.get("issued") else None
    sales = [s for pin in pins for s in (cache.get(pin) or {}).get("sales") or []
             if after and s.get("date", "") > after and (s.get("price") or 0) > 0]
    if sales and len(pins) == 1:
        s = max(sales, key=lambda s: s["date"])
        if s["price"] / r["homes"] >= MIN_PER_HOME:     # less is a land or partial sale
            out.update(sale=round(s["price"] / r["homes"]), saleDate=s["date"])
    return out


def quartiles(xs):
    xs = sorted(xs)
    if not xs:
        return None
    q = lambda f: xs[min(len(xs) - 1, int(f * (len(xs) - 1) + 0.5))]  # noqa: E731
    return {"median": q(0.5), "lo": q(0.25), "hi": q(0.75), "n": len(xs)}


def values(rows, pins, cache):
    """Value after completion by size: settled, whole-project assessed value a home, and sale prices a home."""
    built = [per_home(r, pins[r["key"]], cache) for r in rows
             if r["outcome"] == "built" and not r["repeated"] and r["key"] in pins]
    out = {"projects": len(built), "asked": sum(1 for b in built if "value" in b or "sale" in b)}
    for g in GROUPS:
        mine = [b for b in built if b["group"] == g]
        ok = [b["value"] for b in mine if b.get("settled") and b.get("whole")]
        out[g] = {"assessed": quartiles(ok), "sale": quartiles([b["sale"] for b in mine if b.get("sale")]),
                  "notSettled": sum(1 for b in mine if "value" in b and not b["settled"]),
                  "notWhole": sum(1 for b in mine if b.get("settled") and not b["whole"]),
                  "thin": len(ok) < MIN_N}
    return out


def ask(pins, path=PARCELS, today=None, fetch=None, limit=ASK_PER_RUN):
    """Ask the county for the parcels not asked lately; keep what didn't answer."""
    import parcel_facts
    today = today or date.today()
    cache = cr.load_json(path, {})
    stale = [p for p in sorted({p for ps in pins.values() for p in ps})
             if (today - date.fromisoformat((cache.get(p) or {}).get("asked", "2000-01-01"))).days >= ASK_EVERY_DAYS][:limit]
    if not stale:
        return cache, []
    got, notes = parcel_facts.ask_history(stale, **({"fetch": fetch} if fetch else {}))
    for pin, g in got.items():
        if "values" in g or "sales" in g:
            row = cache.setdefault(pin, {})
            row.update({k: g[k] for k in ("values", "sales") if k in g})
            row["asked"] = today.isoformat()
    cr.save_json(path, cache)
    return cache, notes + [f"asked the county for {len(stale)} parcels"]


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


def run(today=None, records=None, projects=None, city=None, exports=None, cache=None, fetch_values=False):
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
    pins = pins_of(rows, records, projects)
    if fetch_values:
        cache, asked = ask({k: v for k, v in pins.items() if any(r["key"] == k and r["outcome"] == "built" for r in rows)}, today=today)
        notes += asked
    cache = cr.load_json(PARCELS, {}) if cache is None else cache
    rep = [r["key"] for r in rows if r["repeated"]]
    if rep:
        notes.append(f"{len(rep)} project(s) not on the site repeat a big home count on several permits"
                     " (a project total or a misread unit number); counted as projects, left out of home totals.")
    return {"version": 1, "asOf": today.isoformat(),
            "source": "City of Spokane building permits (Accela exports and the city's permit map), filed since "
                      + SINCE.isoformat() + "; projects tracked on Spokane in Progress",
            "outcomes": {"rates": rates, "byYear": table, "permits": len(sample), "projects": len(rows),
                         "tracked": sum(r["tracked"] for r in rows)},
            "values": values(rows, pins, cache), "tracked": tracked(projects), "notes": notes}


def main(argv, projects=None, today=None):
    result = run(today, projects=projects, fetch_values="--values" in argv)
    cr.save_json(OUT, result)
    for g, r in result["outcomes"]["rates"].items():
        s = r["share"]
        print(f"performance: {g} homes, filed {r['years'][0]}-{r['years'][1]}: {r['projects']} projects,"
              f" {round(100 * s.get('built', 0))}% built, {round(100 * s.get('dead', 0))}% dropped"
              + (" (thin)" if r["thin"] else ""))
    for g in GROUPS:
        a = result["values"][g]["assessed"]
        if a:
            print(f"performance: {g} homes, assessed value a home after completion: ${a['median']:,} (n {a['n']})")
    for n in result["notes"]:
        print("  " + n)


if __name__ == "__main__":
    main(sys.argv[1:])
