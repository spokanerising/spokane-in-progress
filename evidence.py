"""The market evidence behind the Development Atlas (issue 336): one dated, versioned file that says, for every
market figure the pro forma uses, what it is, where it came from, when it was observed, how many homes or sales
stand behind it, what it may and may not stand for, and its status:

  observed     measured directly for this place and kind of home
  proxy        measured for something else and carried over by a stated rule (e.g. HUD's ratio between bedrooms)
  scenario     an assumption we chose; no Spokane evidence behind it yet (the "Estimate" labels on the card)
  unsupported  no responsible figure exists; the card asks what it would take instead

It reads only files the refreshes already saved (uw-rents.json, sales.json, buyers.json, market.json,
forecast.json, performance.json, home-sizes.json, proforma.json), so it runs anywhere with no network:

  python3 evidence.py            -> data/evidence.json

The pro forma's engine reads it through one resolver (proforma/engine.js, resolveRent). Readers' own numbers never
enter this file. The register of all 100 assumptions in the issue, with what's implemented, calibrated, and
validated, is proforma/register.json (kept by hand); this file checks that every evidence id it names exists.
Standard library only. Runs in .github/workflows/market.yml after the sources refresh.
"""
import json
import math
import os
import sys
from datetime import date, timedelta
from statistics import median

VERSION = 1
OUT = os.path.join("data", "evidence.json")
REGISTER = os.path.join("proforma", "register.json")
STATUSES = ("observed", "proxy", "scenario", "unsupported")
BEDS = ("studio", "one-bedroom", "two-bedroom", "three-bedroom")


def read(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def quart(xs, q):
    a = sorted(xs)
    i = (len(a) - 1) * q
    lo = int(i)
    return a[lo] + (a[min(lo + 1, len(a) - 1)] - a[lo]) * (i - lo)


def item(what, status, source, observed, **kw):
    assert status in STATUSES, status
    return dict(what=what, status=status, source=source, observed=observed, **kw)


def fmr_on(D, today=None):
    """HUD's Fair Market Rents in force on `today`: proforma.json keeps them by date (issue 324, step 4)."""
    f = (D.get("rentLimits") or {}).get("fmr")
    if not f or not isinstance(f[0], dict):
        return f
    day = (today or date.today()).isoformat()
    return ([r for r in f if r["from"] <= day] or f[:1])[-1]["rents"]


def rents(uw, D):
    """Rent and vacancy by bedroom: UW for one- and two-bedrooms; studios carried over by HUD's ratio, three-beds by
    what newer Spokane buildings ask for one over a two-bed (bedrooms.threeOverTwo), or HUD's ratio without it."""
    out = {}
    q = uw and uw.get("history", {}).get(uw.get("latest"))
    g = q and q.get("groups") or {}
    fmr = fmr_on(D)
    scope = "existing apartments in Spokane County complexes of 20+ homes, at least two years old"
    for b, key in ((1, "1br"), (2, "2br")):
        r = g.get(key)
        if not r:
            out[f"rent.{b}"] = item(f"Rent, {BEDS[b]} homes", "unsupported", None, None, why="the UW survey file is missing")
            continue
        hist = [uw["history"][k]["groups"][key]["rent"] for k in sorted(uw["history"]) if key in uw["history"][k].get("groups", {})]
        out[f"rent.{b}"] = item(
            f"Average contract rent, {BEDS[b]} apartments", "observed", uw.get("source"), q["observed"],
            value=r["rent"], unit="dollars a month", sqft=r["sqft"], vacancy=r["vacancy"], n=r["units"], geo="Spokane County",
            url=q.get("url"), expires=q.get("staleAfter"), quarters=len(hist), fits=scope,
            notFor="new construction: the survey leaves out buildings under two years old, so a new-building premium is unmeasured")
    three = (D.get("bedrooms") or {}).get("threeOverTwo")
    for b, near in ((0, 1), (3, 2)):
        base = out.get(f"rent.{near}")
        if not (base and base.get("value") and fmr):
            out[f"rent.{b}"] = item(f"Rent, {BEDS[b]} homes", "unsupported", None, None, why="no survey figure to carry over")
            continue
        own = three if b == 3 else None
        out[f"rent.{b}"] = item(
            f"Rent, {BEDS[b]} apartments, carried over from {BEDS[near]}", "proxy",
            "UW survey figure scaled by what newer Spokane-area buildings ask (proforma/new-rentals.json)" if own
            else "UW survey figure scaled by HUD Fair Market Rents, Spokane metro", base["observed"],
            value=round(base["value"] * (own or fmr[b] / fmr[near]), 2), unit="dollars a month", sqft=(D.get("bedrooms") or {}).get("sizes", [450, 675, 925, 1150])[b],
            vacancy=base["vacancy"], n=0, geo="Spokane County", basis=f"rent.{near} x {own}" if own else f"rent.{near} x FMR {fmr[b]} / {fmr[near]}", expires=base.get("expires"),
            fits=scope, notFor="any Spokane survey of this bedroom count: there is none, so this is a ratio, not a rent anyone measured")
    return out


def location(mk):
    """The ZIP code adjustment: Zillow's rent index for the ZIP over the city's. City-relative, so on a county baseline
    it needs a county-to-city bridge that we don't have yet (flagged)."""
    if not mk or not mk.get("zip"):
        return {"rent.zip": item("ZIP code rent adjustment", "unsupported", None, None, why="the Zillow file is missing")}
    n = sum(1 for z in mk["zip"].values() if z.get("rent"))
    cty = (mk.get("county") or {}).get("rent")
    if cty:
        return {"rent.zip": item(
            "ZIP code rent adjustment: Zillow's rent index for the ZIP over Spokane County's (capped 0.7 to 1.5)", "proxy",
            mk.get("source") + "; county index", (mk.get("month") or {}).get("rent"), unit="ratio", n=n, geo="ZIP codes vs. Spokane County",
            county=cty, city=(mk.get("city") or {}).get("rent"), fits="all rentals Zillow tracks (houses and apartments, all ages), on a county-wide survey figure",
            notFor="new buildings specifically: the index mixes ages and kinds of home")}
    return {"rent.zip": item(
        "ZIP code rent adjustment: Zillow's rent index for the ZIP over the city's (capped 0.7 to 1.5)", "proxy",
        mk.get("source"), (mk.get("month") or {}).get("rent"), unit="ratio", n=n, geo="ZIP codes vs. City of Spokane",
        fits="all rentals Zillow tracks (houses and apartments, all ages)",
        notFor="a county survey baseline without a county-to-city bridge",
        warning="applied to a county survey figure until Zillow's county index loads (market.py)")}


def parcel_permits(sl):
    # Legacy "new" combined exact matches with adjacent permits. Never promote that flag.
    return (sl.get("fields") or [])[5:6] == ["parcelPermit"]


def sales(sl):
    """Sales by kind, citywide, last 12 months: count, middle half, median. The card reads the rows for a radius."""
    out = {}
    if not sl or not sl.get("sales"):
        return {"sale.house": item("Sales, houses", "unsupported", None, None, why="the sales file is missing")}
    rows = sl["sales"]
    names = {"h": ("house", "Houses sold"), "s": ("small", "Two to four homes, whole property sold"), "c": ("condo", "Condos sold")}
    for k, (key, what) in names.items():
        p = [r[2] for r in rows if r[3] == k]
        out[f"sale.{key}"] = item(
            what, "observed" if len(p) >= 5 else "unsupported", sl.get("source"), sl.get("to"), unit="dollars", n=len(p),
            geo="City of Spokane and its edge", span=[sl.get("from"), sl.get("to")],
            **({"value": int(round(quart(p, 0.5), -3)), "lo": int(round(quart(p, 0.25), -3)), "hi": int(round(quart(p, 0.75), -3))} if len(p) >= 5 else {"why": "fewer than five sales"}),
            notFor="price per sq. ft. (the county's sales records carry no size; sale.sqft.town has it for new townhomes)")
    out["sale.new"] = item(
        "Sales with a prior permit on the same parcel", "unsupported", sl.get("source"), sl.get("to"),
        n=sum(bool(r[5]) for r in rows) if parcel_permits(sl) else None, audit=sl.get("audit"),
        why="a permit does not establish completion" if parcel_permits(sl) else "permit matches may include adjacent lots",
        notFor="a new-home premium or per-home price across different property types")
    return out


TOWN_DEVS = 10       # developments before a middle price means anything
TOWN_TEST = 30       # developments before a test may change the price formula (proforma/scoring.json, sales)


def town_sales(hs, mk, D):
    """New townhomes' real sale prices a sq. ft. (home_sizes.py), one vote a development, and how close the Atlas's
    price formula (engine.js defaults(): salePerSqFt1400, the size curve, Zillow's ZIP ratio) comes to them."""
    rows = (hs or {}).get("townhomes") or []
    devs = {}
    for r in rows:
        devs.setdefault(r["dev"], []).append(r)
    what, src = "New townhomes sold, price a sq. ft. of living area", (hs or {}).get("source")
    test = "The Atlas's townhome price against real sales"
    if len(devs) < TOWN_DEVS:
        why = f"fewer than {TOWN_DEVS} developments" if hs else "no county parcel pages read yet"
        return {"sale.sqft.town": item(what, "unsupported", src, None, n=len(rows), projects=len(devs), why=why),
                "check.townSale": item(test, "unsupported", src, None, n=len(rows), projects=len(devs), why=why)}
    last = max(r["date"] for r in rows)
    per = [quart([r["price"] / r["sqft"] for r in g], 0.5) for g in devs.values()]
    size = [quart([r["sqft"] for r in g], 0.5) for g in devs.values()]
    out = {"sale.sqft.town": item(
        what, "observed", src, last, value=round(quart(per, 0.5)), lo=round(quart(per, 0.25)), hi=round(quart(per, 0.75)),
        unit="dollars a sq. ft.", n=len(rows), projects=len(devs), sqft=round(quart(size, 0.5)), geo="City of Spokane",
        span=[min(r["date"] for r in rows), last], fits=f"attached homes on their own lots built since {hs['builtSince']}, first sale after completion, at the price paid then",
        notFor="any one ZIP code or a condo: the developments are few, and prices aren't moved to today")}
    city, zips = ((mk or {}).get("city") or {}).get("value"), (mk or {}).get("zip") or {}
    base = D.get("salePerSqFt1400")
    errs = []
    for g in devs.values():
        e = [base * (1400 / r["sqft"]) ** 0.2 * r["sqft"] * min(1.5, max(0.7, zips[r["zip"]]["value"] / city)) / r["price"] - 1
             for r in g if base and city and (zips.get(r["zip"]) or {}).get("value")]
        if e:
            errs.append(quart(e, 0.5))
    if len(errs) < TOWN_DEVS:
        out["check.townSale"] = item(test, "unsupported", src, last, projects=len(errs), why="no Zillow figure for enough of these ZIP codes")
        return out
    out["check.townSale"] = item(
        test, "observed", src, last, absError=round(quart([abs(x) for x in errs], 0.5), 3), bias=round(quart(errs, 0.5), 3), n=len(rows), projects=len(errs),
        need=TOWN_TEST, enough=len(errs) >= TOWN_TEST, unit="share of the price paid", geo="City of Spokane",
        fits="how far the formula misses in the middle development; above zero bias is too high",
        notFor="changing the formula before there are enough developments; today's ZIP ratios stand in for those at each sale")
    return out


def mi(a, b):
    kx = 69.05 * math.cos(math.radians(47.66))
    return math.hypot((a[0] - b[0]) * kx, (a[1] - b[1]) * 69.05)


def new_vs_nearby(sl, radius=0.5, least=5, same=0.06):
    """Compare parcel-matched houses to unmatched houses within half a mile in the same 12 months. Sales within
    about 100 m of each other count as one project (their median), so a 12-home plat is one vote, not twelve."""
    if not sl or not sl.get("sales"):
        return {}
    if not parcel_permits(sl):
        return {"sale.newVsNearby": item("House sales with parcel permits", "unsupported", sl.get("source"), sl.get("to"),
                                         why="permit matches may include adjacent lots")}
    rows = [r for r in sl["sales"] if r[3] == "h"]
    old = [r for r in rows if not r[5]]
    ratios = []
    for r in (r for r in rows if r[5]):
        near = [o[2] for o in old if mi(r, o) <= radius]
        if len(near) >= least:
            ratios.append((r, r[2] / quart(near, 0.5)))
    groups = []
    for r, x in ratios:
        for g in groups:
            if mi(r, g[0][0]) <= same:
                g.append((r, x))
                break
        else:
            groups.append([(r, x)])
    per = [quart([x for _, x in g], 0.5) for g in groups]
    what = "Houses with a parcel permit vs. unmatched houses within half a mile"
    if len(per) < 10:
        return {"sale.newVsNearby": item(what, "unsupported", sl.get("source"), sl.get("to"), n=len(ratios), projects=len(per), why="fewer than 10 projects")}
    return {"sale.newVsNearby": item(
        what, "observed", sl.get("source"), sl.get("to"), value=round(quart(per, 0.5), 2), lo=round(quart(per, 0.25), 2), hi=round(quart(per, 0.75), 2),
        unit="ratio", n=len(ratios), projects=len(per), geo="City of Spokane", span=[sl.get("from"), sl.get("to")],
        fits="house sales by parcel permit match only",
        notFor="proof of completion or a premium per sq. ft.")}


class Near:
    """Sales in grid cells of about 0.7 miles, for quick "within half a mile" lookups."""
    def __init__(self, rows, cell=0.01):
        self.cell, self.g = cell, {}
        for r in rows:
            self.g.setdefault((int(r[0] // cell), int(r[1] // cell)), []).append(r)

    def prices(self, pt, radius, lo, hi):
        """Prices of sales within radius of pt dated lo <= date < hi."""
        cx, cy, out = int(pt[0] // self.cell), int(pt[1] // self.cell), []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                out += [r[2] for r in self.g.get((cx + dx, cy + dy), ()) if lo <= r[4] < hi and mi(pt, r) <= radius]
        return out


def errors(pairs):
    """pairs: (actual, predicted, lo, hi). Median absolute error, median signed error (bias), and the share of
    actual prices inside the predicted middle half (a fair 50% band would hold about half)."""
    e = [a / p - 1 for a, p, _, _ in pairs]
    inside = [lo <= a <= hi for a, _, lo, hi in pairs if lo is not None]
    return {"n": len(e), "absError": round(quart([abs(x) for x in e], 0.5), 3) if e else None, "bias": round(quart(e, 0.5), 3) if e else None,
            "inBand": round(sum(inside) / len(inside), 3) if inside else None}


def validate(hist, radius=0.5, least=5):
    """Hold out the last 12 months of county sales and predict each with only what was known before them.
    1. Unmatched houses (all houses for legacy feeds) against the prior year's nearby median.
    2. Same-parcel permit matches against that median, with and without the earlier permit ratio.
       The permit is a proxy only. Legacy proximity flags cannot define this group."""
    if not hist or not hist.get("sales"):
        return {}
    rows = [r for r in hist["sales"] if r[3] == "h"]
    end = date.fromisoformat(hist["to"])
    cut = (end - timedelta(days=365)).isoformat()
    start = (end - timedelta(days=730)).isoformat()
    exact = parcel_permits(hist)
    old = Near([r for r in rows if not exact or not r[5]])
    what = "Holdout test: last 12 months of house sales, predicted from the 12 months before"
    if not any(r[4] < cut for r in rows):
        return {"check.sales": item(what, "unsupported", hist.get("source"), hist.get("to"), why="no sales before the holdout year")}
    pairs = []
    for r in rows:
        if (exact and r[5]) or r[4] < cut:
            continue
        p = old.prices(r, radius, start, cut)
        if len(p) >= least:
            pairs.append((r[2], quart(p, 0.5), quart(p, 0.25), quart(p, 0.75)))
    # The permit ratio, fitted only on matched houses sold before the holdout (each against the year before its sale).
    fit = []
    for r in rows:
        if exact and r[5] and r[4] < cut:
            d = date.fromisoformat(r[4])
            p = old.prices(r, radius, (d - timedelta(days=365)).isoformat(), r[4])
            if len(p) >= least:
                fit.append(r[2] / quart(p, 0.5))
    ratio = quart(fit, 0.5) if len(fit) >= 10 else None
    plain, model = [], []
    for r in rows:
        if exact and r[5] and r[4] >= cut:
            p = old.prices(r, radius, start, cut)
            if len(p) >= least:
                m = quart(p, 0.5)
                plain.append((r[2], m, None, None))
                if ratio:
                    model.append((r[2], m * ratio, None, None))
    out = {"check.sales": item(what, "observed" if len(pairs) >= 100 else "unsupported", hist.get("source"), hist.get("to"),
                               holdout=[cut, hist["to"]], train=[start, cut], **errors(pairs),
                               fits="the nearby-median benchmark the card shows for houses",
                               notFor="any one home: the error is typical across the city, and county records carry no size")}
    out["check.newHomes"] = item(
        "Holdout test for houses with same-parcel permits, without proof of completion",
        "observed" if len(plain) >= 10 else "unsupported", hist.get("source"), hist.get("to"), holdout=[cut, hist["to"]],
        ratio=round(ratio, 3) if ratio else None, ratioFrom=len(fit), plain=errors(plain), model=errors(model) if ratio else None,
        better=(errors(model)["absError"] < errors(plain)["absError"]) if ratio and model else None)
    return out


def timing(fc):
    """Months from permit filing to issue, and from issue to final inspection, fitted to Spokane's own permits
    (forecast.py, issue 293): homes in buildings of 2-4 and of 5+."""
    out = {}
    fit = fc and fc.get("fit") or {}
    for g, key in (("2-4", "small"), ("5+", "large")):
        f = fit.get(g)
        if not f:
            out[f"time.build.{key}"] = item(f"Construction months, buildings of {g} homes", "unsupported", None, None, why="no forecast file")
            continue
        b, r = f["build"], f["review"]
        src = "Spokane in Progress delivery forecast (forecast.py): the city's building permits since 2024"
        out[f"time.build.{key}"] = item(
            f"Construction months, permit issue to final inspection, buildings of {g} homes", "observed", src, fc.get("asOf"),
            value=b["medianMonths"], lo=b["medianLow"], hi=b["medianHigh"], unit="months", n=f["buildPermits"], projects=f["buildProjects"],
            finished=f["finished"], geo="City of Spokane", census=f.get("censusMonths"),
            fits="buildings of " + g + " homes; few large buildings have finished, so the Census national figure still weighs on it",
            notFor="a guarantee for any one project; the range is the uncertainty in the median, not in a project")
        out[f"time.review.{key}"] = item(
            f"Permit review months, filing to issue, buildings of {g} homes", "observed", src, fc.get("asOf"),
            value=r["medianMonths"], lo=r["medianLow"], hi=r["medianHigh"], unit="months", n=f["permits"], projects=f["projects"], issued=r.get("p"),
            geo="City of Spokane", notFor="design and land-use time before filing, which no public record dates")
    return out


def odds(pf):
    """Share of projects that get built, from the development performance model (performance.py): permits for 2+ homes
    filed long enough ago to have mostly resolved. Thin samples are 'proxy' at best: too few projects to stand alone."""
    out = {}
    rates = (pf or {}).get("outcomes", {}).get("rates", {})
    for g, key in (("2-4", "small"), ("5+", "large")):
        r = rates.get(g)
        what = f"Share of projects built after filing a building permit, buildings of {g} homes"
        if not r or not r.get("projects"):
            out[f"odds.built.{key}"] = item(what, "unsupported", None, None, why="no performance file")
            continue
        out[f"odds.built.{key}"] = item(
            what, "proxy" if r["thin"] else "observed", (pf or {}).get("source"), pf.get("asOf"),
            value=r["share"]["built"], dropped=r["share"]["dead"], unit="share of projects", n=r["projects"], homes=r["homes"],
            years=r["years"], geo="City of Spokane",
            fits="the odds a project that files for a building permit gets built; one vote per project",
            notFor="projects still in pre-application, or any one project's odds")
    return out


def built_value(pf):
    """What finished buildings are worth, a home: settled county assessed value of projects built since 2020."""
    out = {}
    v = (pf or {}).get("values") or {}
    for g, key in (("2-4", "small"), ("5+", "large")):
        what = f"Assessed market value a home after completion, buildings of {g} homes"
        a = (v.get(g) or {}).get("assessed")
        if not a:
            out[f"value.built.{key}"] = item(what, "unsupported", None, None,
                                             why="no settled county values yet: most projects finished too recently for two tax years")
            continue
        out[f"value.built.{key}"] = item(
            what, "proxy" if v[g]["thin"] else "observed", "Spokane County Assessor (SCOUT) market values, via performance.py", pf.get("asOf"),
            value=a["median"], lo=a["lo"], hi=a["hi"], unit="dollars a home", n=a["n"], geo="City of Spokane",
            fits="projects built since 2020 whose value has settled; the assessor's estimate, not a sale",
            notFor="a new building's sale price or appraisal; assessed values lag the market")
    return out


def backtest(pf):
    """The pro forma tested on real projects (performance.py step 4): does it score the ones that went ahead above
    the ones that stalled? 'outscores' is the chance it does for a random pair; 0.5 is a coin toss."""
    b = (pf or {}).get("backtest")
    what = "Pro forma backtest: projects that went ahead vs. ones that stalled"
    if not b or b.get("outscores") is None:
        return {"check.proforma": item(what, "unsupported", None, None, why="no backtest in the performance file")} | tuning(b or {}, pf or {})
    return {"check.proforma": item(
        what, "proxy" if b["thin"] else "observed", "Spokane in Progress projects, scored by proforma/backtest.js", pf.get("asOf"),
        value=b["outscores"], unit="chance a project that went ahead outscores one that stalled", n=b["scored"],
        went=b["went"], stalled=b["stalled"], resized=b.get("resized"), geo="City of Spokane", stalledAt=b.get("stalledAt"),
        checks={c: v.get("outscores") for c, v in (b.get("checks") or {}).items()},
        fits="whether the pro forma tells projects that happen from ones that stall, as proposed",
        notFor="any one project; today's prices and zoning stand in for those when each was proposed")} | tuning(b, pf)


def tuning(b, pf):
    """Costs tuned to what got built (Anthony, Dec 14): one factor a size group on building, design and operating
    costs, so the median project on the site that went ahead breaks even. A 'proxy': fitted to Spokane projects, not
    measured costs, and it reaches the limit of the search when the costs alone can't close the gap."""
    out = {}
    for g, homes in (("small", "three or four homes, and townhomes"), ("large", "five or more homes"),
                     ("sell", "homes for sale")):
        t = (b.get("tune") or {}).get(g) or {}
        what = f"Cost factor tuned to projects that went ahead, {'' if g == 'sell' else 'buildings of '}{homes}"
        if not t.get("k") or t.get("limit"):
            out[f"tune.cost.{g}"] = item(what, "unsupported", None, None,
                                         why=t.get("why") or "the costs alone can't close the gap within the search's limits")
            continue
        out[f"tune.cost.{g}"] = item(
            what, "proxy", "Spokane in Progress projects that went ahead, scored by proforma/backtest.js", pf.get("asOf"),
            value=t["k"], unit="times the building, design and operating costs", n=t["n"], before=t.get("before"), after=t.get("after"),
            geo="City of Spokane", fits="Spokane's building, design and operating costs, which no public survey measures",
            notFor="a bid for any one building; it carries whatever else the pro forma gets wrong about these projects")
    return out


RANGE_WHAT = {"build.small": "Construction months off the median, one project to the next, buildings of 2-4 homes",
              "build.large": "Construction months off the median, one project to the next, buildings of 5+ homes",
              "review.small": "Permit review months off the median, one project to the next, buildings of 2-4 homes",
              "review.large": "Permit review months off the median, one project to the next, buildings of 5+ homes",
              "rate": "Change in long-term interest rates between filing and opening",
              "price.rent": "Change in rents after inflation between filing and opening",
              "price.sale": "Change in house prices after inflation between filing and opening"}


def ranges(pf):
    """Ranges for the futures test, measured (performance.py "spreads"; issue 336's hand-off to issue 329): the 10th and
    90th percentile of what really happened in Spokane, as changes from today's figure. lo and hi are what the engine
    reads; 'proxy' when the record covers too few separate stretches to stand alone."""
    sp = (pf or {}).get("spreads") or {}
    h, out = sp.get("horizon"), {}
    src = "Spokane in Progress development performance model (performance.py)"
    for part in ("build", "review"):
        for g, key in (("2-4", "small"), ("5+", "large")):
            r = (sp.get(part) or {}).get(g)
            what = RANGE_WHAT[f"{part}.{key}"]
            if not r:
                out[f"range.{part}.{key}"] = item(what, "unsupported", None, None, why="no spreads in the performance file")
                continue
            out[f"range.{part}.{key}"] = item(
                what, "observed", src + ", from the delivery forecast's fit to the city's permits", pf.get("asOf"), value=0, lo=r["lo"], hi=r["hi"],
                median=r["median"], unit="months off the median", n=r["n"], geo="City of Spokane",
                fits="the spread from one project to the next: 10th to 90th percentile",
                notFor="any one project's schedule" + ("; few large buildings have finished, so the Census national figure weighs on it" if key == "large" else ""))
    for key, r in (("rate", sp.get("rate")), ("price.rent", (sp.get("price") or {}).get("rent")), ("price.sale", (sp.get("price") or {}).get("sale"))):
        what = RANGE_WHAT[key]
        if not r:
            out[f"range.{key}"] = item(what, "unsupported", None, None, why="no spreads in the performance file")
            continue
        out[f"range.{key}"] = item(
            what, "proxy" if r["thin"] else "observed", src + ": " + r["series"], pf.get("asOf"), value=r["median"], lo=r["lo"], hi=r["hi"],
            unit="change in points" if key == "rate" else "change, a share", n=r["n"], span=[r["from"], r["to"]], horizon=h, geo="City of Spokane",
            fits=f"every {h}-month stretch since {r['from'][:4]}, 10th to 90th percentile",
            notFor="a forecast: overlapping stretches from " + ("one rate cycle" if key == "rate" else "one housing cycle" if key == "price.sale" else "a decade of mostly rising rents"))
    return out


def buyers(bf):
    out = {}
    m = bf and bf.get("mortgage")
    out["buyer.rate"] = item("30-year fixed mortgage rate", "observed", m.get("source"), m.get("week"), value=m.get("rate"), unit="share a year",
                             geo="United States", url=m.get("url")) if m else item("30-year fixed mortgage rate", "unsupported", None, None, why="file missing")
    i = bf and bf.get("income")
    out["income"] = item("Households by income", "observed", f"Census {i.get('survey')} {i.get('table')}", str(i.get("year")), n=i.get("households"),
                         moe=i.get("householdsMoe"), geo=i.get("geography"), unit="households") if i else item("Households by income", "unsupported", None, None, why="file missing")
    n = bf and bf.get("newRent")
    if n and n.get("all") and n.get("new"):
        r = n["new"] / n["all"]
        se = r * math.sqrt((n["newMoe"] / 1.645 / n["new"]) ** 2 + (n["allMoe"] / 1.645 / n["all"]) ** 2)
        out["rent.new"] = item("How much more homes built since 2020 rent for than all homes (median gross rent)", "observed",
                               f"Census {n['survey']} {n['table']}", str(n["year"]), value=round(r, 3), lo=round(r - 1.645 * se, 3), hi=round(r + 1.645 * se, 3),
                               unit="ratio", geo=n["geography"], newRent=n["new"], allRent=n["all"],
                               fits="alternate vintage sensitivity only, compared with a neutral multiplier of 1",
                               notFor="validating a contract rent premium. Gross rent includes utilities and mixes houses and apartments")
    else:
        out["rent.new"] = item("How much more new homes rent for", "unsupported", None, None, why="no Census figure in buyers.json")
    return out


def cost_checks(cf):
    """costs.py's BLS checks (issue 324, step 5), for the card's What public figures say; never a model input. Without
    the file the page uses the hand-checked values in proforma/cost-evidence.json."""
    m, lab = (cf or {}).get("materials"), (cf or {}).get("labor")
    out = {}
    out["cost.materials"] = item("Prices of materials for new apartment buildings (index; labor not included)", "observed",
                                 f"BLS Producer Price Index {m['series']}", m["observed"], value=m["value"], yearAgo=m["yearAgo"], unit="index",
                                 geo="United States") if m else item("Materials price index", "unsupported", None, None, why="costs.py hasn't run")
    out["cost.labor"] = item("Average hourly pay in construction and extraction jobs", "observed", "BLS Occupational Employment and Wage Statistics",
                             lab["observed"], value=lab["spokane"], spokane=lab["spokane"], seattle=lab["seattle"], us=lab["us"], unit="dollars an hour",
                             geo="Spokane-Spokane Valley, with Seattle and the U.S.") if lab else item("Construction pay", "unsupported", None, None, why="costs.py hasn't run")
    return out


TYPE_NAMES = {"tri": "triplexes", "four": "fourplexes", "town": "townhomes", "walk": "walk-up apartments",
              "pod": "5-over-1s", "mid": "mid-rises", "high": "high-rises"}


def cost_sqft(ce, today):
    """What each building type costs a sq. ft., before design, fees, sales tax, site work, parking and land (Anthony,
    Dec 16, 2026: the pick starts from public costs, with no cut). For each source in proforma/cost-evidence.json's
    sqft block: its figure for the type (several figures: their median), cut to construction alone, moved to today at
    the escalation rate. The value is the median across sources; 'observed' with two or more sources, one of them
    Spokane's."""
    S = (ce or {}).get("sqft") or {}
    g = ((ce or {}).get("escalation") or {}).get("rate") or 0
    share = ((ce or {}).get("share") or {}).get("construction") or 0
    cut = {"building": 1, "allin": share, "project": S.get("toBuilding") or 0}
    out = {}
    for t, name in TYPE_NAMES.items():
        rows = []
        for src in S.get("sources") or []:
            ty = src.get("types")
            v = ty.get(t) if isinstance(ty, dict) else median(src.get("values") or []) if t in (ty or []) and src.get("values") else None
            k = cut.get(src.get("basis")) or 0
            if not v or not k or not src.get("observed"):
                continue
            y, m = map(int, src["observed"].split("-")[:2])
            yrs = max(0, (today.year - y) * 12 + today.month - m) / 12
            rows.append(dict(id=src["id"], tier=src.get("tier"), label=src.get("label"), was=v, value=round(v * k * (1 + g) ** yrs, 1)))
        what = f"What {name} cost to build a sq. ft., before design, fees, sales tax, site work, parking and land"
        if not rows:
            out[f"cost.sqft.{t}"] = item(what, "unsupported", None, None, why="no source in proforma/cost-evidence.json")
            continue
        ok = len(rows) >= 2 and any(r["tier"] == "Spokane" for r in rows)
        out[f"cost.sqft.{t}"] = item(
            what, "observed" if ok else "proxy", "; ".join(r["label"] for r in rows), max(s["observed"] for s in S["sources"] if s["id"] in {r["id"] for r in rows}),
            value=round(median([r["value"] for r in rows])), unit="dollars a sq. ft.", n=len(rows), sources=rows,
            lo=min(r["value"] for r in rows), hi=max(r["value"] for r in rows), geo="Spokane, with Washington and U.S. checks",
            fits="the building itself, a sq. ft. of gross floor, at today's prices",
            notFor="a bid for any one building; design, fees, sales tax, site work and parking are added separately")
    return out


def scenarios(D):
    """The pro forma's own placeholder blocks: listed so nothing passes for evidence. Each is a 'scenario'."""
    blocks = {"operations": "Operating costs line by line", "build": "Construction by part", "site": "Site prep prices",
              "parking": "Parking costs and fee", "defaults": "Pace, vacancy before the survey, cap rate, margin target",
              "rentPerSqFt750": "Legacy rent per sq. ft. (used only without the survey)"}
    return {f"assume.{k}": item(v, "scenario", "Spokane in Progress placeholder (data/proforma.json)", D.get("asOf"),
                                why="no free, unattended Spokane source yet; labeled Estimate on the card") for k, v in blocks.items() if k in D}


def build(today=None, files=None):
    """files: paths to use in place of data/ (tests); keys proforma, uw, market, sales, buyers."""
    f = dict(proforma=os.path.join("data", "proforma.json"), uw=os.path.join("data", "uw-rents.json"), market=os.path.join("data", "market.json"),
             sales=os.path.join("data", "sales.json"), buyers=os.path.join("data", "buyers.json"), forecast=os.path.join("data", "forecast.json"), history=os.path.join("data", "sales-history.json"),
             performance=os.path.join("data", "performance.json"), costs=os.path.join("data", "costs.json"),
             ce=os.path.join("proforma", "cost-evidence.json"), sizes=os.path.join("data", "home-sizes.json"))
    f.update(files or {})
    D = read(f["proforma"]) or {}
    items = {}
    items.update(rents(read(f["uw"]), D))
    items.update(location(read(f["market"])))
    items.update(sales(read(f["sales"])))
    items.update(new_vs_nearby(read(f["sales"])))
    items.update(town_sales(read(f["sizes"]), read(f["market"]), D))
    items.update(timing(read(f["forecast"])))
    items.update(validate(read(f["history"])))
    items.update(odds(read(f["performance"])))
    items.update(built_value(read(f["performance"])))
    items.update(backtest(read(f["performance"])))
    items.update(ranges(read(f["performance"])))
    items.update(buyers(read(f["buyers"])))
    items.update(cost_checks(read(f["costs"])))
    items.update(cost_sqft(read(f["ce"]), today or date.today()))
    items.update(scenarios(D))
    return {"version": VERSION, "built": (today or date.today()).isoformat(),
            "about": "Market evidence for the Development Atlas (evidence.py). status: observed, proxy, scenario, or unsupported.",
            "items": items}


def check(ev, reg):
    """Problems as text: bad statuses, numbers out of range, and register rows naming evidence that doesn't exist."""
    bad = []
    for k, v in ev["items"].items():
        if v.get("status") not in STATUSES:
            bad.append(f"{k}: status {v.get('status')}")
        if v.get("status") in ("observed", "proxy") and not v.get("observed"):
            bad.append(f"{k}: no date")
        val = v.get("value")
        if val is not None and (not isinstance(val, (int, float)) or (val < 0 and not k.startswith("range."))):   # a range is a change, either way
            bad.append(f"{k}: value {val}")
        if v.get("vacancy") is not None and not 0 <= v["vacancy"] < 0.5:
            bad.append(f"{k}: vacancy {v['vacancy']}")
        if v.get("lo") is not None and not v["lo"] <= v["value"] <= v["hi"]:
            bad.append(f"{k}: range")
    for r in (reg or {}).get("rows", []):
        for e in r.get("evidence", []):
            if e not in ev["items"]:
                bad.append(f"register {r['items']}: no evidence {e}")
    return bad


def main(argv):
    ev = build()
    bad = check(ev, read(REGISTER))
    if bad:
        print("evidence.py:", *bad, sep="\n  ")
        return 1
    with open(OUT, "w") as f:
        json.dump(ev, f, indent=1, sort_keys=True)
        f.write("\n")
    print(json.dumps({k: [v["status"], v.get("value"), v.get("n")] for k, v in ev["items"].items()}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
