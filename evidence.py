"""The market evidence behind the Development Atlas (issue 336): one dated, versioned file that says, for every
market figure the pro forma uses, what it is, where it came from, when it was observed, how many homes or sales
stand behind it, what it may and may not stand for, and its status:

  observed     measured directly for this place and kind of home
  proxy        measured for something else and carried over by a stated rule (e.g. HUD's ratio between bedrooms)
  scenario     an assumption we chose; no Spokane evidence behind it yet (the "Estimate" labels on the card)
  unsupported  no responsible figure exists; the card asks what it would take instead

It reads only files the refreshes already saved (uw-rents.json, sales.json, buyers.json, market.json,
forecast.json, proforma.json), so it runs anywhere with no network:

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
from datetime import date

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


def rents(uw, D):
    """Rent and vacancy by bedroom: UW for one- and two-bedrooms; studios and three-beds carried over by HUD's ratio."""
    out = {}
    q = uw and uw.get("history", {}).get(uw.get("latest"))
    g = q and q.get("groups") or {}
    fmr = (D.get("rentLimits") or {}).get("fmr")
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
    for b, near in ((0, 1), (3, 2)):
        base = out.get(f"rent.{near}")
        if not (base and base.get("value") and fmr):
            out[f"rent.{b}"] = item(f"Rent, {BEDS[b]} homes", "unsupported", None, None, why="no survey figure to carry over")
            continue
        out[f"rent.{b}"] = item(
            f"Rent, {BEDS[b]} apartments, carried over from {BEDS[near]}", "proxy",
            "UW survey figure scaled by HUD Fair Market Rents, Spokane metro", base["observed"],
            value=round(base["value"] * fmr[b] / fmr[near], 2), unit="dollars a month", sqft=(D.get("bedrooms") or {}).get("sizes", [450, 675, 925, 1150])[b],
            vacancy=base["vacancy"], n=0, geo="Spokane County", basis=f"rent.{near} x FMR {fmr[b]} / {fmr[near]}", expires=base.get("expires"),
            fits=scope, notFor="any Spokane survey of this bedroom count: there is none, so this is a ratio, not a rent anyone measured")
    return out


def location(mk):
    """The ZIP code adjustment: Zillow's rent index for the ZIP over the city's. City-relative, so on a county baseline
    it needs a county-to-city bridge that we don't have yet (flagged)."""
    if not mk or not mk.get("zip"):
        return {"rent.zip": item("ZIP code rent adjustment", "unsupported", None, None, why="the Zillow file is missing")}
    n = sum(1 for z in mk["zip"].values() if z.get("rent"))
    return {"rent.zip": item(
        "ZIP code rent adjustment: Zillow's rent index for the ZIP over the city's (capped 0.7 to 1.5)", "proxy",
        mk.get("source"), (mk.get("month") or {}).get("rent"), unit="ratio", n=n, geo="ZIP codes vs. City of Spokane",
        fits="all rentals Zillow tracks (houses and apartments, all ages)",
        notFor="a county survey baseline without a county-to-city bridge",
        warning="applied to a county survey figure; a county-to-city bridge is still to come (issue 336, calibration)")}


def sales(sl):
    """Sales by kind, citywide, last 12 months: count, middle half, median. The card reads the rows for a radius."""
    out = {}
    if not sl or not sl.get("sales"):
        return {"sale.house": item("Sales, houses", "unsupported", None, None, why="the sales file is missing")}
    rows = sl["sales"]
    names = {"h": ("house", "Houses sold"), "s": ("small", "Two to four homes on a lot, sold"), "c": ("condo", "Condos sold")}
    for k, (key, what) in names.items():
        p = [r[2] for r in rows if r[3] == k]
        out[f"sale.{key}"] = item(
            what, "observed" if len(p) >= 5 else "unsupported", sl.get("source"), sl.get("to"), unit="dollars", n=len(p),
            geo="City of Spokane and its edge", span=[sl.get("from"), sl.get("to")],
            **({"value": int(round(quart(p, 0.5), -3)), "lo": int(round(quart(p, 0.25), -3)), "hi": int(round(quart(p, 0.75), -3))} if len(p) >= 5 else {"why": "fewer than five sales"}),
            notFor="price per sq. ft. (county records carry no size or year built)")
    p = [r[2] for r in rows if r[5]]
    out["sale.new"] = item(
        f"Sales of homes we matched to a permit since {str(sl.get('newSince', ''))[:4]}", "observed" if len(p) >= 5 else "unsupported",
        sl.get("source"), sl.get("to"), unit="dollars", n=len(p), geo="City of Spokane",
        **({"value": int(round(quart(p, 0.5), -3)), "lo": int(round(quart(p, 0.25), -3)), "hi": int(round(quart(p, 0.75), -3))} if len(p) >= 5 else {}),
        notFor="a new-home premium: not yet matched against similar older homes nearby (issue 336, calibration)")
    return out


def mi(a, b):
    kx = 69.05 * math.cos(math.radians(47.66))
    return math.hypot((a[0] - b[0]) * kx, (a[1] - b[1]) * 69.05)


def new_vs_nearby(sl, radius=0.5, least=5, same=0.06):
    """Each new home's price over the median older house sold within half a mile in the same 12 months. Sales within
    about 100 m of each other count as one project (their median), so a 12-home plat is one vote, not twelve."""
    if not sl or not sl.get("sales"):
        return {}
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
    what = "New homes' sale price over the median older house sold within half a mile"
    if len(per) < 10:
        return {"sale.newVsNearby": item(what, "unsupported", sl.get("source"), sl.get("to"), n=len(ratios), projects=len(per), why="fewer than 10 projects")}
    return {"sale.newVsNearby": item(
        what, "observed", sl.get("source"), sl.get("to"), value=round(quart(per, 0.5), 2), lo=round(quart(per, 0.25), 2), hi=round(quart(per, 0.75), 2),
        unit="ratio", n=len(ratios), projects=len(per), geo="City of Spokane", span=[sl.get("from"), sl.get("to")],
        fits="new homes (matched to a permit since 2021) sold as houses on their own lots, against older houses nearby",
        notFor="a premium per sq. ft.: county records carry no size, and many new homes are smaller than the houses around them")}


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


def buyers(bf):
    out = {}
    m = bf and bf.get("mortgage")
    out["buyer.rate"] = item("30-year fixed mortgage rate", "observed", m.get("source"), m.get("week"), value=m.get("rate"), unit="share a year",
                             geo="United States", url=m.get("url")) if m else item("30-year fixed mortgage rate", "unsupported", None, None, why="file missing")
    i = bf and bf.get("income")
    out["income"] = item("Households by income", "observed", f"Census {i.get('survey')} {i.get('table')}", str(i.get("year")), n=i.get("households"),
                         moe=i.get("householdsMoe"), geo=i.get("geography"), unit="households") if i else item("Households by income", "unsupported", None, None, why="file missing")
    return out


def scenarios(D):
    """The pro forma's own placeholder blocks: listed so nothing passes for evidence. Each is a 'scenario'."""
    blocks = {"operations": "Operating costs line by line", "build": "Construction by part", "site": "Site prep prices",
              "parking": "Parking costs and fee", "defaults": "Pace, vacancy before the survey, cap rate, margin target",
              "rentPerSqFt750": "Legacy rent per sq. ft. (used only without the survey)", "salePerSqFt1400": "Sale price per sq. ft. for new homes"}
    return {f"assume.{k}": item(v, "scenario", "Spokane in Progress placeholder (data/proforma.json)", D.get("asOf"),
                                why="no free, unattended Spokane source yet; labeled Estimate on the card") for k, v in blocks.items() if k in D}


def build(today=None, files=None):
    """files: paths to use in place of data/ (tests); keys proforma, uw, market, sales, buyers."""
    f = dict(proforma=os.path.join("data", "proforma.json"), uw=os.path.join("data", "uw-rents.json"), market=os.path.join("data", "market.json"),
             sales=os.path.join("data", "sales.json"), buyers=os.path.join("data", "buyers.json"), forecast=os.path.join("data", "forecast.json"))
    f.update(files or {})
    D = read(f["proforma"]) or {}
    items = {}
    items.update(rents(read(f["uw"]), D))
    items.update(location(read(f["market"])))
    items.update(sales(read(f["sales"])))
    items.update(new_vs_nearby(read(f["sales"])))
    items.update(timing(read(f["forecast"])))
    items.update(buyers(read(f["buyers"])))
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
        if val is not None and (not isinstance(val, (int, float)) or val < 0):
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
