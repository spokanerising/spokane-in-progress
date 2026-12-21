#!/usr/bin/env python3
"""
Delivery forecast (issue 293): when the homes in the pipeline will likely open,
measured from Spokane's own permit records.

Two clocks, each fitted to the city's housing building permits filed since 2024
(when a permit began to run two years from its issue date, which dates it):

  Permit review   filing -> issue. Permits issued (dated), still in review
                  (not yet, at their age) and dropped in review (never).
  Construction    issue -> final inspection. SRTC's permit database (finals.py)
                  dates the finished buildings, about a year at a time and with
                  gaps. A dated permit gives its exact time. One the city calls
                  finished but SRTC doesn't date most likely finished after
                  SRTC's newest record, and is counted that way, allowing for
                  the share SRTC misses. The rest say only: at this age, not yet.

Each clock is a log-normal curve fitted by grid search over every plausible
curve, weighted by how well it explains the permits (a Bayesian posterior).
Construction starts from the Census Bureau's national time from permit to
completion for similar buildings (Survey of Construction, 2025) and Spokane's
permits move it; the more Spokane permits finish, the less the national figure
counts. Permits of one project share a weight of one, so a 12-building project
isn't twelve votes.

Then every project with a filed or issued building permit is played forward
SIMS times. Each run draws one curve from the fit (so a slow year slows every
project in that run) and a finish date for each project, given how long it has
already waited. The spread across runs is the range.

Writes data/forecast.json. Standard library only.
"""

import math
import os
import random
import sys
from datetime import date, timedelta

import accela
import city_records as cr
import finals
import milestones
import stage_odds

OUT = os.path.join("data", "forecast.json")
SIMS = 2000
SEED = 293
QUARTERS = 8
SINCE = date(2024, 1, 1)          # the two-year rule: issue dates known from here on
MONTH = 30.44

# Census Survey of Construction, months from authorization to completion, 2025
# (NAHB, Sept. 2026): 2-4 units 14.9; 5-9 21.5, 10-19 18.5, 20+ 21.7.
CENSUS = {"2-4": 14.9, "5+": 21.2}
PRIOR_SD = 0.25                   # in log months: the national figure, give or take a quarter
GROUPS = ("2-4", "5+")

DONE = ("built",)
NEVER = ("dead",)


def group_of(units):
    return "2-4" if (units or 0) < 5 else "5+"


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def months(a, b):
    return (b - a).days / MONTH


# ---------------------------------------------------------------------------
# The permits
# ---------------------------------------------------------------------------

def permits(records, city, weekly, exports, today, since=SINCE):
    """Housing building permits filed since 2024 (or `since`), one dict each."""
    out = []
    for rid, rec in records.items():
        if not rec.get("day") or rec["day"] < since or not stage_odds.is_housing_building(rec):
            continue
        week = weekly.get(rid) or {}
        units = None
        try:
            units = int(week.get("units") or 0) or None
        except ValueError:
            pass
        units = units or accela.units_of(rec) or cr.units_from_notes({"notes": stage_odds.text_of(rec), "type": rec.get("type", "")})
        if not units or units < 2:
            continue
        status = ((city.get(rid) or {}).get("status") or rec.get("status") or "").strip()
        issued = milestones.issue_dates([rid], weekly, exports).get(rid)
        issued = date.fromisoformat(issued[0]) if issued else None
        if issued and (issued > today or issued < rec["day"]):
            issued = None
        out.append({"id": rid, "units": units, "filed": rec["day"], "issued": issued,
                    "outcome": stage_odds.outcome_of(status), "status": status,
                    "key": rec.get("project") or rec.get("addr") or rid})
    # One project, one vote; its size is the sum of its buildings.
    size, count = {}, {}
    for p in out:
        size[p["key"]] = size.get(p["key"], 0) + p["units"]
        count[p["key"]] = count.get(p["key"], 0) + 1
    for p in out:
        p["group"] = group_of(size[p["key"]])
        p["w"] = 1 / count[p["key"]]
    return out


# ---------------------------------------------------------------------------
# Fitting
# ---------------------------------------------------------------------------

MUS = [math.log(2) + i * 0.025 for i in range(int((math.log(72) - math.log(2)) / 0.025) + 1)]
SIGMAS = [0.15 + i * 0.05 for i in range(20)]
PS = [0.30 + i * 0.05 for i in range(14)]


def _normalise(grid):
    top = max(ll for ll, _ in grid)
    w = [(math.exp(ll - top), params) for ll, params in grid]
    total = sum(x for x, _ in w)
    return [(x / total, params) for x, params in w if x / total > 1e-6]


def dated_share(sample, finals):
    """The share of finished permits SRTC dates, from permits filed long enough
    before its newest record that nearly all had finished by then."""
    if not finals:
        return 0.0
    newest = date.fromisoformat(max(v[0] for v in finals.values()))
    old = [p for p in sample if p["outcome"] in DONE and months(p["filed"], newest) >= 36]
    return (sum(p["id"] in finals for p in old) + 4) / (len(old) + 5)      # 80% until there are permits to go by


def build_point(p, today, finals):
    """One issued permit for fit_build: (age, finished?, weight, months it took
    or None, its age at SRTC's newest record)."""
    took = seen = None
    if finals:
        seen = months(p["issued"], date.fromisoformat(max(v[0] for v in finals.values())))
        if p["outcome"] in DONE and p["id"] in finals:
            took = months(p["issued"], date.fromisoformat(finals[p["id"]][0]))
            if took <= 0:
                took = seen = None          # dates that disagree: only the status counts
    return months(p["issued"], today), p["outcome"] in DONE, p["w"], took, seen


def fit_build(points, prior_median, share=0.0):
    """points: build_point() rows. share: how many finished permits SRTC dates.
    Returns the posterior over (mu, sigma) as [(probability, (mu, sigma))]."""
    m0 = math.log(prior_median)
    grid = []
    for mu in MUS:
        prior = -0.5 * ((mu - m0) / PRIOR_SD) ** 2
        for s in SIGMAS:
            ll = prior - 0.5 * ((s - 0.5) / 0.2) ** 2
            for age, done, w, took, seen in points:
                if took:
                    z = (math.log(took) - mu) / s
                    like = math.exp(-0.5 * z * z) / (s * took * math.sqrt(2 * math.pi))
                else:
                    like = phi((math.log(max(age, 0.05)) - mu) / s)
                    if not done:
                        like = 1 - like
                    elif seen and seen > 0:     # finished, but not in SRTC's records
                        like -= share * phi((math.log(seen) - mu) / s)
                ll += w * math.log(max(like, 1e-9))
            grid.append((ll, (mu, s)))
    return _normalise(grid)


def fit_review(points):
    """points: (months, kind, weight), kind 'issued' (months = wait), 'never',
    or 'waiting' (months = age so far). A share p is ever issued, after a
    log-normal wait. Returns [(probability, (mu, sigma, p))]."""
    grid = []
    for mu in MUS[:110]:
        for s in SIGMAS:
            cdf = {}
            for p in PS:
                ll = 0.0
                for t, kind, w in points:
                    if kind == "never":
                        ll += w * math.log(1 - p)
                        continue
                    z = (math.log(max(t, 0.05)) - mu) / s
                    if kind == "issued":
                        dens = math.exp(-0.5 * z * z) / (s * max(t, 0.05) * math.sqrt(2 * math.pi))
                        ll += w * math.log(max(p * dens, 1e-12))
                    else:
                        f = cdf.get(t)
                        if f is None:
                            f = cdf[t] = phi(z)
                        ll += w * math.log(max(p * (1 - f) + 1 - p, 1e-12))
                grid.append((ll, (mu, s, p)))
    return _normalise(grid)


def summary(post, keys):
    """Posterior means, and the median and 80% range of the curve's median."""
    out = {k: round(sum(w * params[i] for w, params in post), 3) for i, k in enumerate(keys)}
    meds = sorted((math.exp(params[0]), w) for w, params in post)

    def q(x):
        acc = 0
        for m, w in meds:
            acc += w
            if acc >= x:
                return round(m, 1)
        return round(meds[-1][0], 1)
    out.update({"medianMonths": q(0.5), "medianLow": q(0.1), "medianHigh": q(0.9)})
    return out


def models(sample, today, finals=None, share=0.0):
    result = {}
    for g in GROUPS:
        mine = [p for p in sample if p["group"] == g]
        built = [p for p in mine if p["issued"] and p["outcome"] not in NEVER]
        pts = [build_point(p, today, finals) for p in built]
        build = fit_build(pts, CENSUS[g], share)
        issued_any = [p for p in mine if p["issued"]]
        quit_after = sum(p["w"] for p in issued_any if p["outcome"] in NEVER)
        abandon = quit_after / max(sum(p["w"] for p in issued_any), 1)
        rev = []
        for p in mine:
            if p["issued"]:
                rev.append((months(p["filed"], p["issued"]), "issued", p["w"]))
            elif p["outcome"] in NEVER:
                rev.append((0, "never", p["w"]))
            elif p["outcome"] not in DONE:
                rev.append((round(months(p["filed"], today), 1), "waiting", p["w"]))
        review = fit_review(rev)
        result[g] = {
            "build": build, "review": review, "abandon": abandon,
            "facts": {
                "permits": len(mine), "projects": round(sum(p["w"] for p in mine)),
                "buildPermits": len(built), "buildProjects": round(sum(p["w"] for p in built)),
                "finished": round(sum(p["w"] for p in built if p["outcome"] in DONE)),
                "dated": round(sum(pt[2] for pt in pts if pt[3])),
                "censusMonths": CENSUS[g],
                "build": summary(build, ("mu", "sigma")),
                "review": summary(review, ("mu", "sigma", "p")),
                "abandonAfterIssue": round(abandon, 3),
            },
        }
    return result


# ---------------------------------------------------------------------------
# Playing the pipeline forward
# ---------------------------------------------------------------------------

def _draw(post, rng):
    x, acc = rng.random(), 0
    for w, params in post:
        acc += w
        if acc >= x:
            return params
    return post[-1][1]


def _after(rng, mu, s, already):
    """A log-normal wait in months, given it's already longer than `already`."""
    lo = phi((math.log(max(already, 0.05)) - mu) / s) if already > 0 else 0
    u = lo + (1 - lo) * rng.random()
    u = min(max(u, 1e-9), 1 - 1e-9)
    # inverse normal CDF by bisection (standard library only)
    a, b = -9.0, 9.0
    for _ in range(50):
        m = (a + b) / 2
        if phi(m) < u:
            a = m
        else:
            b = m
    return math.exp(mu + s * (a + b) / 2)


def clock(p, today, review_months):
    """(kind, start date) for a project, or None when there's nothing to time."""
    if p.get("status") in ("Approved", "Under Construction"):
        issued = [x.get("issued") for x in p.get("permits") or [] if x.get("issued")]
        if issued:
            return "build", date.fromisoformat(max(issued)), True
        # No issue date: the filing date plus a typical review stands in, for
        # the Stats totals only (not shown on the project's page).
        filed = _filed(p)
        if filed:
            return "build", min(today, filed + timedelta(days=round(review_months * MONTH))), False
        since = stage_odds.to_date(p.get("statusUpdated"))
        return ("build", since, False) if since else None
    if p.get("status") == "Applied":
        filed = _filed(p)
        if filed:
            return "review", filed, True
    return None


def _filed(p):
    filed = [stage_odds.to_date(x.get("opened")) for x in p.get("permits") or []
             if x.get("type") in milestones.BUILDING or (x.get("id") or "").upper().endswith(("BLDC", "BLDR"))]
    filed = [d for d in filed if d]
    return min(filed) if filed else None


def quarter_of(d):
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def quarters_from(today, n=QUARTERS):
    y, q = today.year, (today.month - 1) // 3 + 2     # starting next quarter
    out = []
    for _ in range(n):
        if q > 4:
            y, q = y + 1, 1
        out.append(f"{y}-Q{q}")
        q += 1
    return out


def season(d):
    """'early 2027', 'mid-2027', 'late 2027'."""
    if d.month <= 4:
        return f"early {d.year}"
    if d.month <= 8:
        return f"mid-{d.year}"
    return f"late {d.year}"


def simulate(projects, fitted, today, sims=SIMS, seed=SEED):
    rng = random.Random(seed)
    timed = []
    for p in projects:
        units = p.get("units") or 0
        c = clock(p, today, fitted[group_of(units)]["facts"]["review"]["medianMonths"])
        if units < 2 or not c:
            continue
        # Homes already finished in a partly finished project (finals.py) are open, not still to come.
        timed.append((dict(p, units=units - (p.get("homesDone") or 0)), c, group_of(units)))
    qs = quarters_from(today)
    per_q = {q: [] for q in qs}
    finish = {p["id"]: [] for p, _, _ in timed}
    for _ in range(sims):
        params = {g: (_draw(fitted[g]["build"], rng), _draw(fitted[g]["review"], rng)) for g in GROUPS}
        homes = dict.fromkeys(qs, 0)
        for p, (kind, start, _), g in timed:
            (bmu, bs), (rmu, rs, rp) = params[g]
            age = months(start, today)
            if kind == "review":
                f = phi((math.log(max(age, 0.05)) - rmu) / rs)
                still = rp * (1 - f) / (rp * (1 - f) + 1 - rp)
                if rng.random() > still:
                    finish[p["id"]].append(None)
                    continue
                wait = _after(rng, rmu, rs, age)
                if rng.random() < fitted[g]["abandon"]:
                    finish[p["id"]].append(None)
                    continue
                total = wait + _after(rng, bmu, bs, 0)
            else:
                if rng.random() < fitted[g]["abandon"]:
                    finish[p["id"]].append(None)
                    continue
                total = _after(rng, bmu, bs, age)
            day = start + timedelta(days=round(total * MONTH))
            finish[p["id"]].append(day)
            q = quarter_of(day)
            if q in homes:
                homes[q] += p["units"]
        for q in qs:
            per_q[q].append(homes[q])

    def pct(xs, x):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(x * len(xs)))]

    rows = []
    for p, (kind, start, dated), g in timed:
        days = [d for d in finish[p["id"]] if d]
        row = {"id": p["id"], "units": p["units"], "stage": p["status"], "group": g, "clock": kind,
               "start": start.isoformat(), "dated": dated, "chance": round(len(days) / sims, 2)}
        if days:
            lo, mid, hi = pct(days, 0.1), pct(days, 0.5), pct(days, 0.9)
            row.update({"p10": lo.isoformat(), "p50": mid.isoformat(), "p90": hi.isoformat()})
            # Shown on the project page only when its own clock is dated and
            # the range is under three years wide.
            row["show"] = bool(dated and (hi - lo).days <= 3 * 365 and row["chance"] >= 0.5)
            if row["show"]:
                row["text"] = {"likely": season(mid), "from": season(lo), "to": season(hi)}
        rows.append(row)
    quarters = [{"quarter": q, "p10": pct(per_q[q], 0.1), "p50": pct(per_q[q], 0.5), "p90": pct(per_q[q], 0.9),
                 "mean": round(sum(per_q[q]) / sims)} for q in qs]
    two_years = [sum(per_q[q][i] for q in qs) for i in range(sims)]
    first_year = [sum(per_q[q][i] for q in qs[:4]) for i in range(sims)]
    return {
        "quarters": quarters,
        "nextYear": {"p10": pct(first_year, 0.1), "p50": pct(first_year, 0.5), "p90": pct(first_year, 0.9)},
        "twoYears": {"p10": pct(two_years, 0.1), "p50": pct(two_years, 0.5), "p90": pct(two_years, 0.9)},
        "projects": rows,
    }


# ---------------------------------------------------------------------------
# Track record: the first build of each quarter saves that day's forecast, and
# every build checks the saved ones against what has finished since.
# ---------------------------------------------------------------------------

LOG = os.path.join("data", "forecast-log.csv")
LOG_COLUMNS = ["kind", "made", "key", "units", "stage", "p10", "p50", "p90"]


def read_log(path=LOG):
    import csv
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def save_snapshot(result, today, path=LOG):
    """Appends today's forecast once a quarter. Returns True when it did."""
    import csv
    rows = read_log(path)
    if any(quarter_of(date.fromisoformat(r["made"])) == quarter_of(today) for r in rows):
        return False
    new = [{"kind": "quarter", "made": today.isoformat(), "key": q["quarter"], "units": "", "stage": "",
            "p10": q["p10"], "p50": q["p50"], "p90": q["p90"]} for q in result["quarters"]]
    new += [{"kind": "project", "made": today.isoformat(), "key": r["id"], "units": r["units"], "stage": r["stage"],
             "p10": r.get("p10", ""), "p50": r.get("p50", ""), "p90": r.get("p90", "")} for r in result["projects"]]
    fresh = not rows
    with open(path, "a", encoding="utf-8", newline="") as handle:
        w = csv.DictWriter(handle, fieldnames=LOG_COLUMNS)
        if fresh:
            w.writeheader()
        w.writerows(new)
    return True


def track_record(projects, today, path=LOG):
    """For each saved quarter that has ended: the homes forecast to open in it
    and the homes that did (projects in that forecast that turned Complete in
    the quarter)."""
    rows = read_log(path)
    done = {p["id"]: (p.get("statusUpdated") or "")[:10] for p in projects if p.get("status") == "Complete"}
    now_q = quarter_of(today)
    out = []
    for made in sorted({r["made"] for r in rows}):
        listed = {r["key"]: int(r["units"] or 0) for r in rows if r["made"] == made and r["kind"] == "project"}
        for r in rows:
            if r["made"] != made or r["kind"] != "quarter" or r["key"] >= now_q:
                continue
            actual = sum(u for pid, u in listed.items() if done.get(pid) and quarter_of(date.fromisoformat(done[pid])) == r["key"])
            out.append({"made": made, "quarter": r["key"], "p10": int(r["p10"]), "p50": int(r["p50"]),
                        "p90": int(r["p90"]), "actual": actual})
    return out


def housing_permits(weekly=None, today=None):
    """Every housing building permit filed since 2020: the ones the forecast
    needs finish dates for (finals.save keeps them)."""
    records, _ = stage_odds.load()
    city = cr.load_json(cr.CACHE_PATH, {}).get("records", {})
    exports = cr.load_json(accela.ARCHIVE, {}).get("records", {})
    return permits(records, city, weekly or {}, exports, today or date.today(), date(finals.SINCE_YEAR, 1, 1))


def run(today=None, weekly=None, projects=None, final_days=None):
    today = today or date.today()
    records, saved = stage_odds.load()
    projects = saved if projects is None else projects
    city = cr.load_json(cr.CACHE_PATH, {}).get("records", {})
    exports = cr.load_json(accela.ARCHIVE, {}).get("records", {})
    sample = permits(records, city, weekly or {}, exports, today)
    final_days = finals.load() if final_days is None else final_days
    share = dated_share(housing_permits(weekly, today), final_days)
    fitted = models(sample, today, final_days, share)
    result = simulate(projects, fitted, today)
    pipeline = {s: {"projects": 0, "homes": 0} for s in ("Pre-Application", "Applied", "Approved", "Under Construction")}
    for p in projects:
        if p.get("status") in pipeline and (p.get("units") or 0) >= 2:
            pipeline[p["status"]]["projects"] += 1
            pipeline[p["status"]]["homes"] += p["units"]
    result.update({"asOf": today.isoformat(), "sims": SIMS, "pipeline": pipeline,
                   "fit": {g: fitted[g]["facts"] for g in GROUPS}})
    return result


def main(argv, weekly=None, projects=None, today=None, final_days=None):
    today = today or date.today()
    if weekly is None:
        import build          # run on its own: the weekly reports' issue dates
        weekly = build.load_city_permits()
    result = run(today, weekly, projects, final_days)
    save_snapshot(result, today)
    result["trackRecord"] = track_record(projects or stage_odds.load()[1], today)
    cr.save_json(OUT, result)
    t = result["twoYears"]
    print(f"forecast: {t['p50']} homes likely finish in the next two years ({t['p10']}-{t['p90']})")
    for g, f in result["fit"].items():
        print(f"  {g}: build median {f['build']['medianMonths']} mo ({f['build']['medianLow']}-{f['build']['medianHigh']}),"
              f" {f['finished']} of {f['buildProjects']} projects finished, {f['dated']} dated; review median {f['review']['medianMonths']} mo,"
              f" {round(100 * f['review']['p'])}% issued")


if __name__ == "__main__":
    main(sys.argv[1:])
