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

Step 3: submarkets, by ZIP code (the areas the pro forma already prices by).
  For each: house sales in the last 12 months (depth), their median, the
  yearly trend since 2021, new-home sales; homes in the pipeline on the site
  (applied, approved, under construction) against the area's households
  (Census tracts), a measure of how crowded its coming supply is. (The permit
  sample is too incomplete to give a pace of building by area.)

Issue 381, step 1: performance.py --lots (monthly, market.yml) runs the citywide lot
  test (proforma/lottest.js): the card's pick on every lot where 3+ homes went ahead
  and on a fixed random sample of lots that allow them, into
  data/performance-lots.json; the daily build carries the scores into backtest.lots.

Issue 329, step 6: performance.py --pick (monthly, market.yml) scores the card's
  pick against what was built, today's (by margin) and the futures one (by
  futures meeting the target), into data/performance-pick.json; the daily
  build carries it into backtest.pick. See proforma/backtest.js.

Step 4: backtest. The pro forma (proforma/backtest.js, Node) runs on every
  project on the site that either went ahead (under construction or complete)
  or stalled, as proposed: its lot (empty, as it was), its building type and
  its homes. If the pro forma tells good projects from bad ones, the ones that
  went ahead should score higher. Reported: each group's median margin and
  verdicts, and the chance a project that went ahead outscores one that
  stalled (0.5 is a coin toss). Today's prices and zoning stand in for those
  at the time, so this is a rough test. It also tunes the building cost, which
  no public source measures for Spokane (Anthony, Dec 14): for small (3-4
  homes, townhomes) and large buildings, the factor at which the median
  project that went ahead breaks even. evidence.py publishes it
  (tune.cost.small/large, and .sell for homes for sale once 5 have gone ahead) and the engine applies it.

Hand-off to the futures test (issue 329): "spreads", the 10th to 90th percentile of
  how far construction time, permit review, loan rates, rents and house prices
  really moved between filing and opening (HORIZON months); evidence.py turns
  them into range.* items and the engine draws them in place of illustrative
  ranges. Each ZIP also gets the middle half of its house sales and its
  competing deliveries: homes the delivery forecast expects to open there in
  the next 12 and 24 months.
Writes data/performance.json. Standard library only.
"""

import math
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

import accela
import city_records as cr
import forecast
import stage_odds

OUT = os.path.join("data", "performance.json")
PARCELS = os.path.join("data", "performance-parcels.json")
PLACES = os.path.join("data", "performance-places.json")
PICK = os.path.join("data", "performance-pick.json")       # the pick's backtest (issue 329, step 6): monthly, --pick
LOTS = os.path.join("data", "performance-lots.json")       # the citywide lot test (issue 381, step 1): monthly, --lots
LOT_EVERY = 128          # the random lots: one in this many of the lots that allow 3+ homes (about 600), chosen by parcel number
ZIPS = os.path.join("layers", "zips.geojson")
TRACTS = os.path.join("layers", "tracts.geojson")
HISTORY = os.path.join("data", "sales-history.json")
FORECAST = os.path.join("data", "forecast.json")
RATES = os.path.join("data", "rates-history.json")
BENEFITS = os.path.join("data", "benefits.json")
HORIZON = 18             # months from filing to opening: about the median for 2-4 homes (13) and 5+ (22)
SPELLS = 5               # separate stretches of the horizon a record needs before its spread is more than a first measure
Z90 = 1.2816             # a normal's 90th percentile, in standard deviations
PIPELINE = ("Applied", "Approved", "Under Construction")
WENT = ("Under Construction", "Complete")
STALLED = ("Stalled",)
CAPACITY = os.path.join("data", "capacity")
MIN_SALES = 30           # fewer house sales a year than this and a ZIP's figures are thin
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


def inside(x, y, rings):
    hit = False
    for ring in rings:
        j = len(ring) - 1
        for i in range(len(ring)):
            xi, yi, xj, yj = ring[i][0], ring[i][1], ring[j][0], ring[j][1]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
                hit = not hit
            j = i
    return hit


def zip_finder(geo):
    """lng, lat -> ZIP code (or None), from the ZIP polygons."""
    areas = []
    for f in (geo or {}).get("features") or []:
        g, z = f.get("geometry") or {}, (f.get("properties") or {}).get("zip")
        polys = g.get("coordinates") or []
        polys = [polys] if g.get("type") == "Polygon" else polys
        for rings in polys:
            xs, ys = [p[0] for p in rings[0]], [p[1] for p in rings[0]]
            areas.append((z, (min(xs), min(ys), max(xs), max(ys)), rings))

    def find(x, y):
        if x is None or y is None:
            return None
        for z, (a, b, c, d), rings in areas:
            if a <= x <= c and b <= y <= d and inside(x, y, rings):
                return z
        return None
    return find


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2)


def submarkets(history, find, tracts, projects, today, fc=None):
    """By ZIP: price level, trend and depth from county sales; the pipeline against the area's households."""
    cut = (today - timedelta(days=365)).isoformat()
    sales = defaultdict(lambda: {"recent": [], "first": [], "new": 0, "small": 0})
    first_year = ((history or {}).get("from") or "2021-01-01")[:4]
    for lng, lat, price, kind, day, new in (history or {}).get("sales") or []:
        z = find(lng, lat)
        if not z:
            continue
        s = sales[z]
        if kind == "h" and not new:
            if day >= cut:
                s["recent"].append(price)
            elif day[:4] == first_year:
                s["first"].append(price)
        if day >= cut:
            s["new"] += bool(new)
            s["small"] += kind == "s"
    # Size of each area: households and renters, from Census tracts (by each tract's middle point).
    hh = defaultdict(lambda: [0, 0.0])
    for f in (tracts or {}).get("features") or []:
        a, g = f.get("properties") or {}, f.get("geometry") or {}
        ring = (g.get("coordinates") or [[]])[0] if g.get("type") == "Polygon" else ((g.get("coordinates") or [[[]]])[0] or [[]])[0]
        if not ring or not a.get("households"):
            continue
        z = find(sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
        if z:
            hh[z][0] += a["households"]
            hh[z][1] += a["households"] * (a.get("renterShare") or 0)
    pipe = defaultdict(lambda: {"projects": 0, "homes": 0})
    for p in projects:
        if p.get("status") in PIPELINE and (p.get("units") or 0) >= 2:
            z = find(p.get("lng"), p.get("lat"))
            if z:
                pipe[z]["projects"] += 1
                pipe[z]["homes"] += p["units"]
    years = (today - date.fromisoformat(first_year + "-07-01")).days / 365.25 - 0.5
    opens = openings(fc, projects, find, today)
    out = {}
    for z in sorted(set(sales) | set(pipe) | set(opens)):
        s, m1, m0 = sales[z], median(sales[z]["recent"]), median(sales[z]["first"])
        trend = round((m1 / m0) ** (1 / years) - 1, 3) if m1 and m0 and years > 0 else None
        p, (homes, renters) = pipe[z], hh[z]
        out[z] = {"houseSales": len(s["recent"]), "houseMedian": m1 and round(m1), "trend": trend,
                  "newSales": s["new"], "smallSales": s["small"],
                  "households": homes or None, "renters": round(renters) or None,
                  "pipelineProjects": p["projects"], "pipelineHomes": p["homes"],
                  "pipelinePerHousehold": round(p["homes"] / homes, 4) if homes else None,
                  "houseLo": (q := quartiles(s["recent"])) and q["lo"], "houseHi": q and q["hi"],
                  "opening": opens.get(z), "thin": len(s["recent"]) < MIN_SALES}
    return out


def pct(xs, p):
    """The p-th quantile, interpolated."""
    xs = sorted(xs)
    if not xs:
        return None
    i = p * (len(xs) - 1)
    a = int(i)
    b = min(a + 1, len(xs) - 1)
    return xs[a] + (xs[b] - xs[a]) * (i - a)


def month_add(m, k):
    y, mo = divmod(int(m[:4]) * 12 + int(m[5:7]) - 1 + k, 12)
    return f"{y:04d}-{mo + 1:02d}"


def moves(series, h, ratio=True):
    """Every change over h months in a monthly series ({"YYYY-MM": value}): a share if ratio, else a difference."""
    out = []
    for m, v in series.items():
        w = series.get(month_add(m, h))
        if v is not None and w is not None and (v or not ratio):
            out.append(w / v - 1 if ratio else w - v)
    return out


def band(xs, months, h, digits=3, **kw):
    """The 10th to 90th percentile of the changes, with the median and the span of months they start from. Thin when
    the record holds fewer than SPELLS separate (non-overlapping) stretches of h months."""
    if not xs:
        return None
    return dict({"lo": round(pct(xs, 0.1), digits), "median": round(pct(xs, 0.5), digits), "hi": round(pct(xs, 0.9), digits),
                 "n": len(xs), "from": min(months), "to": max(months), "thin": len(xs) < SPELLS * h}, **kw)


def spreads(fc, rates, rent_rows, history, h=HORIZON):
    """What Spokane's record says about the futures test's ranges (issue 336's hand-off to issue 329). For each driver,
    the 10th and 90th percentile of what really happened, so the Monte Carlo can draw observed ranges in place of
    illustrative ones:
      build, review  months of construction (issue to final) and of permit review (filing to issue), one project to the
                     next, from the delivery forecast's fit (forecast.py: lognormal); lo and hi are months off the median.
      rate           change in the 10-year Treasury over `h` months (the long loan and the cap rate follow it), every
                     starting month since 2019 (rates-history.json).
      price          change after inflation over `h` months in what homes earn: rent from Zillow's city index since
                     2015 (benefits.json), sale price from the county's 12-month median house sale since 2021
                     (sales-history.json). After inflation because building costs move with it.
    Overlapping windows: n counts starting months, not independent episodes, and the rate and sale records span one
    cycle each, so treat them as a first measure."""
    out = {"horizon": h}
    for key, part in (("build", "build"), ("review", "review")):
        out[key] = {}
        for g, f in ((fc or {}).get("fit") or {}).items():
            b = f.get(part) or {}
            if b.get("mu") is None or b.get("sigma") is None:
                continue
            med = b.get("medianMonths") or round(2.718281828 ** b["mu"], 1)
            p10, p90 = 2.718281828 ** (b["mu"] - Z90 * b["sigma"]), 2.718281828 ** (b["mu"] + Z90 * b["sigma"])
            row = {"median": med, "p10": round(p10, 1), "p90": round(p90, 1), "lo": round(p10 - med, 1), "hi": round(p90 - med, 1),
                   "n": f.get("buildPermits" if part == "build" else "permits")}
            row.update({"finished": f.get("finished")} if part == "build" else {"issued": b.get("p")})
            out[key][g] = row
    months = (rates or {}).get("months") or {}
    t10 = {m: v.get("t10") for m, v in months.items()}
    out["rate"] = band(moves(t10, h, ratio=False), [m for m in t10 if t10[m] is not None], h, digits=4, series="10-year Treasury, monthly mean")
    rows = rent_rows or []
    defl = {r["month"]: r["rent"] / r["real"] for r in rows if r.get("rent") and r.get("real")}
    real_rent = {r["month"]: r["real"] for r in rows if r.get("real")}
    by_month = defaultdict(list)
    for _lng, _lat, price, kind, day, _new in (history or {}).get("sales") or []:
        if kind == "h":
            by_month[day[:7]].append(price)
    ms = sorted(by_month)
    real_sale = {}
    for i in range(11, len(ms)):
        if ms[i] in defl and month_add(ms[i - 11], 11) == ms[i]:
            real_sale[ms[i]] = median([p for m in ms[i - 11:i + 1] for p in by_month[m]]) / defl[ms[i]]
    out["price"] = {"rent": band(moves(real_rent, h), list(real_rent), h, series="Zillow observed rent index, City of Spokane, after inflation"),
                    "sale": band(moves(real_sale, h), list(real_sale), h, series="county house sales, 12-month median, after inflation")}
    return out


def opening_share(p, day):
    """Chance a forecast project has opened by `day`: straight lines through its 10th, 50th and 90th percentile dates."""
    d = lambda s: date.fromisoformat(s).toordinal()  # noqa: E731
    try:
        a, b, c = d(p["p10"]), d(p["p50"]), d(p["p90"])
    except (KeyError, TypeError, ValueError):
        return 0.0
    pts = [(a - max(30, (b - a)), 0.0), (a, 0.1), (b, 0.5), (c, 0.9), (c + max(30, (c - b) // 2), 1.0)]
    t = day.toordinal()
    if t <= pts[0][0]:
        return 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if t <= x1:
            return y0 + (y1 - y0) * (t - x0) / max(1, x1 - x0)
    return 1.0


def openings(fc, projects, find, today, windows=(12, 24)):
    """Competing deliveries by ZIP: homes the delivery forecast expects to open in the next 12 and 24 months (each
    project's homes x its chance of being built x its chance of opening in the window), so a design that opens into a
    crowded year shows it. Phased projects open as the forecast dates them, one building at a time where it has them."""
    where = {p.get("id"): find(p.get("lng"), p.get("lat")) for p in projects}
    out = defaultdict(lambda: {str(w): 0.0 for w in windows})
    for p in (fc or {}).get("projects") or []:
        z = where.get(p.get("id"))
        if not z or not p.get("units"):
            continue
        now = opening_share(p, today)
        for w in windows:
            out[z][str(w)] += p["units"] * (p.get("chance") or 0) * max(0.0, opening_share(p, today + timedelta(days=round(w * 30.44))) - now)
    return {z: {k: round(v) for k, v in o.items()} for z, o in out.items()}


FAMILIES = (("res", r"^(RA|RMF|RHD|R\d)"), ("cc", r"^(CC|CA)\d"), ("com", r"^(NR|NMU|O|OR|CB|GC)\b"),
            ("dt", r"^DT"), ("ind", r"^(LI|HI)"))      # atlas.js FAMILIES


def family(label):
    return next((f for f, rx in FAMILIES if re.match(rx, label or "")), "com")


def engine_type(p):
    """The pro forma's building type for a project on the site, or None where it has none."""
    t, units, floors = p.get("buildingType"), p.get("units") or 0, p.get("stories")
    if t in ("Duplex", "Triplex or fourplex"):
        return "four" if units >= 4 else "tri"
    if t == "Townhomes":
        return "town"
    if t in ("Apartments", "Fiveplex or sixplex"):
        if floors:
            return "walk" if floors <= 4 else "pod" if floors <= 6 else "mid" if floors <= 12 else "high"
        return "walk" if units <= 60 else "pod"
    return None


def addr_of(row, records):
    """A permit project's street address (first of its permits that has one)."""
    return next((records[i].get("addr") for i in row["ids"] if (records.get(i) or {}).get("addr")), None)


def testable(row):
    return row["outcome"] in ("built", "issued", "dead") and row["homes"] >= 3 and not row["repeated"]


def locate(rows, records, path=PLACES, today=None, geocode=None, limit=ASK_PER_RUN):
    """Place permit projects by address with the city's locator (GitHub only; monthly with --values): the city's
    permit map drops a permit's location once it is dead, so dropped applications need this. An address that
    found nothing is asked again after ASK_EVERY_DAYS; one whose locator didn't answer isn't recorded."""
    today, geocode = today or date.today(), geocode or cr.geocode
    cache = cr.load_json(path, {})
    todo = sorted({a for r in rows if testable(r) for a in [addr_of(r, records)] if a})
    stale = [a for a in todo if a not in cache or (cache[a].get("at") is None and
             (today - date.fromisoformat(cache[a].get("asked", "2000-01-01"))).days >= ASK_EVERY_DAYS)][:limit]
    found = 0
    for a in stale:
        try:
            got = geocode(a, strict=True)
        except Exception:  # noqa: BLE001 - the city didn't answer: ask next time
            continue
        cache[a] = {"at": [round(got[1], 6), round(got[0], 6)] if got else None, "asked": today.isoformat()}
        found += bool(got)
    if stale:
        cr.save_json(path, cache)
    return [f"placed {found} of {len(stale)} permit project addresses"] if stale else []


def permit_cases(rows, records, city, places, projects):
    """Building-permit projects as backtest cases: issued or built counts as going ahead, a dead application as
    dropped. Unlike the site's Stalled projects (nearly all stopped at a pre-application meeting), each of these
    filed for a building permit. Size from the permits; building type from the site's project when it is tracked,
    otherwise from the home count. Placed by the city's permit map, or by address (locate())."""
    site = {pid.upper(): q for q in projects for pid in q.get("permitNumbers") or []}
    out = []
    for r in rows:
        if not testable(r):
            continue
        rec = next((city[i] for i in r["ids"] if (city.get(i) or {}).get("lat")), None)
        ll = [float(rec["lng"]), float(rec["lat"])] if rec else ((places.get(addr_of(r, records) or "") or {}).get("at"))
        if not ll:
            continue
        q = next((site[i.upper()] for i in r["ids"] if i.upper() in site), {})
        out.append({"id": "permit:" + r["key"], "status": "Stalled" if r["outcome"] == "dead" else "Complete", "units": r["homes"],
                    "buildingType": q.get("buildingType") or ("Triplex or fourplex" if r["homes"] <= 4 else "Apartments"),
                    "stories": q.get("stories"), "lng": ll[0], "lat": ll[1], "parcels": [], "filed": r.get("filed")})
    return out


def lot_of(p, tiles):
    """The project's parcel from the Atlas tiles, with its ring in lng/lat, or None. Matched by parcel number, or,
    for a project with none, the parcel under its point."""
    import capacity
    if not p.get("lat") or not p.get("lng"):
        return None
    x, y = capacity.tile_of(p["lng"], p["lat"])
    key = f"{x}-{y}"
    if key not in tiles:
        tiles[key] = cr.load_json(os.path.join(CAPACITY, key + ".json"), {})
    t = tiles[key]
    found = []
    for q in t.get("parcels") or []:
        if not q.get("ring") or (p.get("parcels") and q.get("id") not in p["parcels"]):
            continue
        ring = [list(pt) for pt in capacity.unpack_ring(q["ring"], capacity.tile_corner(t["x"], t["y"]))]
        if p.get("parcels") or inside(p["lng"], p["lat"], [ring]):
            ring.append(ring[0])
            found.append(dict({k: v for k, v in q.items() if k not in ("ring", "blocks")}, ringLL=ring, fam=family(q.get("label"))))
            if not p.get("parcels"):
                break
    if not found:
        return None
    # A site of several lots is tested as one: their areas added (zone, rules and place from the first).
    lot = found[0]
    for q in found[1:]:
        for k in ("lotSqFt", "footprintSqFt", "floorAreaSqFt", "landValue"):
            if lot.get(k) is not None and q.get(k) is not None:
                lot[k] += q[k]
    return lot


def filed_on(p):
    """When a project was proposed: a permit case's filing date, else the site project's first permit or
    milestone (a pre-application meeting counts). None when it has neither."""
    ds = [p.get("filed")] if p.get("filed") else (
        [x.get("opened") for x in p.get("permits") or []]
        + [m.get("date") for m in p.get("milestones") or [] if not m.get("estimated")])
    ds = [str(d)[:10] for d in ds if d and str(d)[:4].isdigit() and str(d)[:4] >= "2000"]
    return min(ds) if ds else None


def backtest(projects, today, run_engine=None, pick=False):
    """Margins and verdicts from the pro forma for projects that went ahead and ones that stalled, each scored at
    the loan rates, rents and nearby sales of the month it was proposed (proforma/past.js), when known."""
    tiles, todo, group = {}, [], {}
    for p in projects:
        st = "went" if p.get("status") in WENT else "stalled" if p.get("status") in STALLED else None
        t = engine_type(p)
        if not st or not t or (p.get("units") or 0) < 3:   # the pro forma has no duplex
            continue
        lot = lot_of(p, tiles)
        if lot:
            todo.append({"key": p["id"], "p": lot, "type": t, "units": p["units"], "floors": p.get("stories"), "went": st == "went",
                         "on": filed_on(p)})
            group[p["id"]] = st
    if not todo:
        return None
    got = (run_engine or engine)(todo, today, pick=True) if pick else (run_engine or engine)(todo, today)
    if got is None:
        return None
    res, tune = got.get("rows") or [], got.get("tune") or {}
    done = [r for r in res if "margin" in r and r["margin"] is not None]
    out = {"projects": len(todo), "scored": len(done), "skipped": len(res) - len(done),
           "resized": sum(1 for r in done if r["units"] != r["asked"])}
    # Whose conditions each was scored at: its filing month's, or today's (no date, or no history for the month).
    out["conditions"] = {k: dict(Counter("today" if (r.get("as") or {}).get(k, "today") == "today" else "filing" for r in done))
                         for k in ("rates", "rents", "sales")}
    for g in ("went", "stalled"):
        m = [r["margin"] for r in done if group[r["key"]] == g]
        out[g] = {"n": len(m), "medianMargin": round(median(m), 3) if m else None,
                  "verdicts": dict(Counter(r["verdict"] for r in done if group[r["key"]] == g))}
    a = [r["margin"] for r in done if group[r["key"]] == "went"]
    b = [r["margin"] for r in done if group[r["key"]] == "stalled"]
    out["outscores"] = round(sum((x > y) + 0.5 * (x == y) for x in a for y in b) / (len(a) * len(b)), 3) if a and b else None
    out["thin"] = min(len(a), len(b)) < MIN_N
    # Building cost tuned so the median project that went ahead breaks even (backtest.js), and the scores after.
    out["tune"] = {g: dict(t, before=t.get("before") and round(t["before"], 3), after=t.get("after") and round(t["after"], 3))
                   for g, t in tune.items()}
    t = [r.get("tuned", r["margin"]) for r in done]
    out["tuned"] = {g: {"n": len(m), "medianMargin": round(median(m), 3) if m else None}
                    for g in ("went", "stalled") for m in [[x for x, r in zip(t, done) if group[r["key"]] == g]]}
    out["checks"] = checks(done, group)
    # Where the stalled ones stopped: nearly all at a pre-application meeting, so they are ideas a developer tested,
    # not buildings that applied and failed; a weak test of the economics.
    at = {p["id"]: p.get("stalledFrom") or "unknown" for p in projects}
    out["stalledAt"] = dict(Counter(at.get(r["key"], "unknown") for r in done if group[r["key"]] == "stalled"))
    on = {t["key"]: t["on"] for t in todo}
    if got.get("pick"):
        out["pick"] = pick_summary(got["pick"])
    out["rows"] = [{"id": r["key"], "group": group[r["key"]], "type": r["type"], "units": r["units"], "filed": on.get(r["key"]),
                    "margin": round(r["margin"], 3), "tuned": round(r.get("tuned", r["margin"]), 3), "verdict": r["verdict"],
                    **({"checks": r["checks"]} if r.get("checks") else {})} for r in done]
    return out


def pick_summary(p):
    """The pick's backtest from backtest.js (issue 329, step 6), with each row cut to what explains a score."""
    keep = ("key", "went", "type", "units", "range", "wide")
    return dict({k: v for k, v in p.items() if k != "rows"},
                rows=[dict({k: r.get(k) for k in keep}, pick=r["margin"]["pick"], futuresPick=r["futures"]["pick"],
                           met=r["futures"]["met"], miss=r["futures"]["miss"], margin=round(r["margin"]["score"], 3))
                      for r in p.get("rows") or []])


CHECKS = ("fit", "return", "market", "financing", "resilience")
LEVEL = {"pass": 2, "condition": 1, "fail": 0}


def checks(done, group):
    """The five assessments (engine assess(), at the tuned costs) for projects that went ahead and ones that stalled:
    how many passed, met a condition or failed, and for each check the chance a project that went ahead does better
    than one that stalled (ties count half; 0.5 is a coin toss). A check that tells them apart is above 0.5."""
    rows = [r for r in done if r.get("checks")]
    if not rows:
        return None
    out = {}
    for c in CHECKS:
        by = {g: [LEVEL[r["checks"][c]] for r in rows if group[r["key"]] == g] for g in ("went", "stalled")}
        a, b = by["went"], by["stalled"]
        out[c] = {g: {k: sum(1 for v in by[g] if v == LEVEL[k]) for k in LEVEL} for g in by}
        out[c]["outscores"] = round(sum((x > y) + 0.5 * (x == y) for x in a for y in b) / (len(a) * len(b)), 3) if a and b else None
    return out


def engine(todo, today, paths=None, pick=False):
    """Run proforma/backtest.js on the projects; None without Node. paths: data files to use instead (tests)."""
    return node("backtest.js", {"projects": todo, "pick": pick}, today, paths, 1500 if pick else 600)


def node(name, payload, today, paths=None, timeout=600):
    """Run a proforma/ command-line script on the data files and payload; its JSON answer, or None without Node."""
    import json
    import shutil
    import subprocess
    import tempfile
    script = os.path.join("proforma", name)
    if not shutil.which("node") or not os.path.exists(script):
        return None
    files = {k: v for k, v in {
        "proforma": "data/proforma.json", "rates": "data/rates.json", "market": "data/market.json", "benefits": "data/benefits.json",
        "uw": "data/uw-rents.json", "sales": "data/sales.json", "buyers": "data/buyers.json", "evidence": "data/evidence.json",
        "mfte": "layers/mfte.geojson", "qct": "layers/qct.geojson", "tifs": "layers/impact-fees.geojson",
        "zips": "layers/zips.geojson", "tracts": "layers/tracts.geojson",
        "rateHistory": "data/rates-history.json", "history": HISTORY}.items()}
    files.update(paths or {})
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(dict(payload, files=files, today=today.isoformat()), f)
    try:
        r = subprocess.run(["node", script, f.name], capture_output=True, text=True, timeout=timeout)
    finally:
        os.remove(f.name)
    if r.returncode:
        raise RuntimeError(name + ": " + r.stderr.strip()[-300:])
    return json.loads(r.stdout)


# ---- The citywide lot test (issue 381, step 1) ----------------------------------------------------------------------
# The question a reader asks is "what is likeliest to pencil on this lot, and will anything get built here at all?",
# so the pick is tested against every lot in the city, not only against proposals: the lots where 3+ homes went ahead
# (site projects and building-permit applications since 2020) and a fixed random sample of lots where zoning allows
# 3+ homes. Four scores (scores()):
#   where     the chance a built lot's pick scores above a random lot's (0.5 is a coin toss);
#   what      among built lots, the share whose pick is the type that was built;
#   howMuch   the share of random lots whose pick meets the benchmark: Spokane builds 3+ homes on a few dozen of its
#             ~76,000 such lots a year, so an honest card says "pencils" about rarely;
#   level     the median margin of the buildings that went up, as built: near the bar if costs and rents are right.
#   homes     how far the pick's homes are from what was built (|ln ratio|: 0.69 is double or half);
#   chance    (variant "chance", step 4) the random lots' mean chance of building over five years.
# A random lot is scored as it stands, as the card shows it (buying what stands there); a built lot empty, since what
# stood there before isn't recorded, so whereEmpty repeats "where" against random lots that stand empty.
# Each score comes for two variants (step 2): "live", the card as it is today, and "measured", without the cost tune
# and with the measured inputs in proforma/measured.json, so a change is judged before the card uses it; "profiles"
# (step 3) and "chance" (step 4): the chance of building refitted on half the built lots and scored on the other half
# (rows marked cal are left out of its scores). Its fit on every built lot is kept as "chance": copy it into
# data/proforma.json "chance" by hand, after reading the scores.
def built_lots(projects, cases):
    """The lots where 3+ homes went ahead, one per parcel: [{key, p, built, type, units}]."""
    tiles, out, seen = {}, [], set()
    for p in list(projects) + list(cases):
        t = engine_type(p)
        if p.get("status") not in WENT or not t or (p.get("units") or 0) < 3:
            continue
        lot = lot_of(p, tiles)
        if lot and lot.get("id") not in seen:
            seen.add(lot.get("id"))
            out.append({"key": p["id"], "p": lot, "built": True, "type": t, "units": p["units"]})
    return out


TOWN_RX = re.compile(r"town ?ho(me|use)|family house attached", re.I)
TOWN_GAP = (120, 365)    # townhome permits on one street within this many house numbers and days are one project


def town_cases(exports, folder=CAPACITY):
    """Townhomes for sale permitted one home at a time (the city files each as a one-family house, attached), which
    the 2+ home permit sample misses: grouped by street, nearby house numbers and filing dates into projects of 3+
    homes, each placed on the parcels its addresses name in the Atlas tiles (added together, like lot_of())."""
    from datetime import date as _d
    import capacity
    homes = [r for r in (exports or {}).values() if r.get("type") == "Residential Building Permit"
             and TOWN_RX.search((r.get("title") or "") + " " + (r.get("description") or ""))
             and not re.search(r"void|withdrawn|expired|cancel", r.get("status") or "", re.I) and r.get("date")]
    groups = []
    for r in sorted(homes, key=lambda r: r["date"]):
        m = re.match(r"(\d+)\s+([^,]+)", (r.get("address") or "").upper())
        if not m:
            continue
        n, street, d = int(m.group(1)), m.group(2).strip(), _d.fromisoformat(r["date"][:10])
        g = next((g for g in groups if g["street"] == street and abs(g["num"] - n) <= TOWN_GAP[0] and (d - g["last"]).days <= TOWN_GAP[1]), None)
        if g is None:
            g = {"street": street, "num": n, "first": d, "last": d, "addrs": []}
            groups.append(g)
        g["addrs"].append(f"{n} {street}")
        g["last"] = d
    groups = [g for g in groups if len(set(g["addrs"])) >= 3]
    want = {a for g in groups for a in g["addrs"]}
    found = {}
    for name in sorted(os.listdir(folder)) if want and os.path.isdir(folder) else []:
        t = cr.load_json(os.path.join(folder, name), {})
        for q in t.get("parcels") or []:
            a = (q.get("addr") or "").upper()
            if a in want and q.get("ring") and a not in found:
                ring = [list(pt) for pt in capacity.unpack_ring(q["ring"], capacity.tile_corner(t["x"], t["y"]))]
                ring.append(ring[0])
                found[a] = dict({k: v for k, v in q.items() if k not in ("ring", "blocks")}, ringLL=ring, fam=family(q.get("label")))
    out = []
    for g in groups:
        lots = [found[a] for a in dict.fromkeys(g["addrs"]) if a in found]
        if not lots:
            continue
        lot = dict(lots[0])
        for q in lots[1:]:
            for k in ("lotSqFt", "footprintSqFt", "floorAreaSqFt", "landValue"):
                if lot.get(k) is not None and q.get(k) is not None:
                    lot[k] += q[k]
        out.append({"key": f"town:{g['addrs'][0]}", "p": lot, "built": True, "type": "town", "units": len(set(g["addrs"])),
                    "ids": [q.get("id") for q in lots], "filed": g["first"].isoformat()})
    return out


def random_lots(skip=(), every=LOT_EVERY, folder=CAPACITY):
    """One in `every` of the lots where zoning allows 3+ homes, chosen by a hash of the parcel number so the sample
    holds still from run to run; lots in `skip` (parcel numbers) left out."""
    import capacity
    import hashlib
    out = []
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        t = cr.load_json(os.path.join(folder, name), {})
        for q in t.get("parcels") or []:
            homes = q.get("homes")
            if q.get("skip") or not q.get("ring") or not isinstance(homes, list) or homes[1] < 3 or q.get("id") in skip:
                continue
            if int(hashlib.md5(str(q.get("id")).encode()).hexdigest()[:8], 16) % every:
                continue
            ring = [list(pt) for pt in capacity.unpack_ring(q["ring"], capacity.tile_corner(t["x"], t["y"]))]
            ring.append(ring[0])
            out.append({"key": "lot:" + str(q.get("id")), "built": False,
                        "p": dict({k: v for k, v in q.items() if k not in ("ring", "blocks")}, ringLL=ring, fam=family(q.get("label")))})
    return out


def auc(a, b):
    return round(sum((x > y) + 0.5 * (x == y) for x in a for y in b) / (len(a) * len(b)), 3) if a and b else None


def homes_error(built):
    """How far the picks' homes are from what was built: the median and mean of |ln(picked / built)| and the share
    within 1.5x either way."""
    lr = [abs(math.log(r["pickUnits"] / r["units"])) for r in built if r.get("pickUnits") and r.get("units")]
    return {"median": round(median(lr), 3), "mean": round(sum(lr) / len(lr), 3), "within15": round(sum(1 for x in lr if x <= math.log(1.5)) / len(lr), 3)} if lr else None


def scores(rows, v="live"):
    """The scores for one variant of lottest.js's rows (see above). whereEmpty compares built lots only with random
    lots that stand empty, since built lots are scored empty: what stood on them before isn't recorded."""
    done = [dict(r[v], built=r["built"], type=r.get("type"), units=r.get("units")) for r in rows if "margin" in (r.get(v) or {}) and not r[v].get("cal")]
    built, other = [r for r in done if r["built"]], [r for r in done if not r["built"]]
    share = lambda xs, f: round(sum(1 for x in xs if f(x)) / len(xs), 3) if xs else None   # noqa: E731
    own = [r["own"] for r in built if r.get("own") is not None]
    return {"built": len(built), "random": len(other), "randomEmpty": sum(1 for r in other if r.get("empty")), "skipped": len(rows) - len(done),
            "where": auc([r["margin"] for r in built], [r["margin"] for r in other]),
            "whereEmpty": auc([r["margin"] for r in built], [r["margin"] for r in other if r.get("empty")]),
            "what": share(built, lambda r: r["pick"] == r["type"]),
            "howMuch": share(other, lambda r: r["pass"]),
            "level": round(median(own), 3) if own else None,
            "homes": homes_error(built),
            "chance": round(sum(r["p"] for r in other if r.get("p") is not None) / len(other), 5) if other and other[0].get("p") is not None else None,
            "medianMargin": {"built": round(median([r["margin"] for r in built]), 3) if built else None,
                             "random": round(median([r["margin"] for r in other]), 3) if other else None},
            "picks": {"built": dict(Counter(r["pick"] for r in built)), "random": dict(Counter(r["pick"] for r in other))},
            "builtTypes": dict(Counter(r["type"] for r in built))}


VARIANTS = ("live", "measured", "profiles", "chance")


def lot_test(projects, cases, today, run_engine=None, folder=CAPACITY, every=LOT_EVERY, exports=None):
    """The lot test's scores for each variant and the built lots' rows, or None without Node or lots."""
    built = built_lots(projects, cases)
    have = {b["p"].get("id") for b in built}
    built += [t for t in town_cases(exports, folder) if not have.intersection(t.pop("ids"))]
    lots = built + random_lots({b["p"].get("id") for b in built}, every=every, folder=folder)
    if not built:
        return None
    years = round((today - SINCE).days / 365.25, 2)   # the window the built lots were built in
    got = (run_engine or (lambda todo, d: node("lottest.js", {"lots": todo, "variants": list(VARIANTS), "years": years, "every": every}, d, timeout=3600)))(lots, today)
    if got is None:
        return None
    rows, vs = got.get("rows") or [], got.get("variants") or list(VARIANTS)
    keep = ("pick", "pickUnits", "tenure", "margin", "pass", "own", "p", "cal")
    return {"bar": got.get("bar"), "bars": got.get("bars"), "chance": got.get("fit"), "variants": {v: scores(rows, v) for v in vs},
            "rows": [dict({k: r[k] for k in ("key", "type", "units")}, **{v: {k: r[v][k] for k in keep if k in r[v]} for v in vs if r.get(v)})
                     for r in rows if r["built"]]}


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


def run(today=None, records=None, projects=None, city=None, exports=None, cache=None, fetch_values=False,
        history=None, zips=None, tracts=None, run_backtest=True, places=None, fc=None, rate_hist=None, rent_rows=None, pick=False,
        lots=False):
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
        notes += locate(rows, records, today=today)
        cache, asked = ask({k: v for k, v in pins.items() if any(r["key"] == k and r["outcome"] == "built" for r in rows)}, today=today)
        notes += asked
    cache = cr.load_json(PARCELS, {}) if cache is None else cache
    history = cr.load_json(HISTORY, {}) if history is None else history
    fc = cr.load_json(FORECAST, {}) if fc is None else fc
    tested = None
    if run_backtest:
        try:
            tested = backtest(projects, today, pick=pick)
            # The same test on building-permit applications: issued or built vs. dropped after applying.
            cases = permit_cases(rows, records, city, cr.load_json(PLACES, {}) if places is None else places, projects)
            if lots:   # monthly (--lots): only the lot test
                return {"lots": lot_test(projects, cases, today, exports=exports)}
            permits = backtest(cases, today, pick=pick)
            if tested is not None and permits is not None:
                tested["permits"] = {k: permits[k] for k in ("projects", "scored", "skipped", "resized", "went", "stalled", "outscores", "thin", "tuned", "checks", "conditions", "pick") if k in permits}
            # The pick's own backtest runs monthly (--pick, about ten minutes); the daily build carries the last one.
            # The citywide lot test runs monthly too (--lots, a few minutes); the daily build carries its scores.
            tested_lots = cr.load_json(LOTS, {})
            if tested is not None and tested_lots.get("scores"):
                tested["lots"] = dict(tested_lots["scores"], asOf=tested_lots.get("asOf"))
            saved = cr.load_json(PICK, {}) if not pick else {}
            if tested is not None and saved.get("site"):
                tested["pick"] = dict(saved["site"], asOf=saved.get("asOf"))
                if tested.get("permits") is not None and saved.get("permits"):
                    tested["permits"]["pick"] = dict(saved["permits"], asOf=saved.get("asOf"))
        except Exception as error:  # noqa: BLE001 - the backtest never stops the rest of the model
            notes.append(f"backtest failed: {error}")
    rep = [r["key"] for r in rows if r["repeated"]]
    if rep:
        notes.append(f"{len(rep)} project(s) not on the site repeat a big home count on several permits"
                     " (a project total or a misread unit number); counted as projects, left out of home totals.")
    return {"version": 1, "asOf": today.isoformat(),
            "source": "City of Spokane building permits (Accela exports and the city's permit map), filed since "
                      + SINCE.isoformat() + "; projects tracked on Spokane in Progress",
            "outcomes": {"rates": rates, "byYear": table, "permits": len(sample), "projects": len(rows),
                         "tracked": sum(r["tracked"] for r in rows)},
            "values": values(rows, pins, cache),
            "submarkets": submarkets(history, zip_finder(cr.load_json(ZIPS, {}) if zips is None else zips),
                                     cr.load_json(TRACTS, {}) if tracts is None else tracts, projects, today, fc),
            "spreads": spreads(fc, cr.load_json(RATES, {}) if rate_hist is None else rate_hist,
                               ((cr.load_json(BENEFITS, {}).get("rentMonthly") or {}).get("rows") or []) if rent_rows is None else rent_rows,
                               history),
            "backtest": tested,
            "tracked": tracked(projects), "notes": notes}


def main(argv, projects=None, today=None):
    if "--lots" in argv:   # monthly (market.yml): the citywide lot test, into data/performance-lots.json
        got = run(today, projects=projects, lots=True).get("lots")
        if got:
            cr.save_json(LOTS, {"version": 1, "asOf": (today or date.today()).isoformat(),
                                "scores": {k: v for k, v in got.items() if k != "rows"}, "rows": got["rows"]})
            for v, sc in got["variants"].items():
                print(f"lot test, {v}: {sc['built']} built lots, {sc['random']} random ({sc['randomEmpty']} empty); where {sc['where']}"
                      f" (empty lots {sc['whereEmpty']}), what {sc['what']}, howMuch {sc['howMuch']}, level {sc['level']}")
        return
    if "--pick" in argv:   # monthly (market.yml): the pick scored against what was built; data/performance.json is the daily build's
        bt = (run(today, projects=projects, pick=True).get("backtest") or {})
        site, permits = bt.get("pick"), (bt.get("permits") or {}).get("pick")
        if site or permits:
            cr.save_json(PICK, {"version": 1, "asOf": (today or date.today()).isoformat(), "site": site, "permits": permits})
        for name, p in (("site projects", site), ("permit applications", permits)):
            if p:
                print(f"pick backtest, {name}: {p['n']} scored; built size inside the range {p['size']}; "
                      f"margin {p['margin']}; futures {p['futures']}")
        return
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
