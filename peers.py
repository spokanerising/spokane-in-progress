"""How Spokane compares (issue #8): homes authorized per 1,000 households and
per 1,000 residents in Spokane and eight peer cities.

Two steps, so the math never needs the internet:

  python3 peers.py --fetch   on GitHub (the monthly workflow, peers.yml):
                             download the Census figures for the nine cities
                             into data/peers/census.json, then build
  python3 peers.py           build only, from data/peers/census.json:
                             writes data/peer-permits.json (Stats) and
                             data/peer-permits.csv (the download)

Sources (all Census Bureau, all city limits):
  homes authorized  Building Permits Survey, annual place files, West Region
                    (we<year>a.txt). The estimate columns, which fill in
                    months a city didn't report, not the reported-only ones.
  households        ACS 1-year, B11001_001E. No 2020 release: 2020 is the
                    average of 2019 and 2021, and marked as filled in.
  population        Population Estimates Program, city totals (July 1).
  rent (Spokane)    ACS 1-year, B25064_001E/M, median gross rent, with its
                    margin of error. No 2020 release.
  inflation         BLS Chained CPI for All Urban Consumers (C-CPI-U,
                    SUUR0000SA0), annual averages, via FRED. The index the
                    Census Bureau uses for its own income figures since 2026.

If a source fails or comes back short, its old figures in census.json are
kept and the reason is listed under "notes", so the chart never goes blank.
Standard library only.
"""
import csv
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone

import net

FIRST = 2010            # population estimates start here
WINDOW = 5              # the headline: a five-year average (Anthony, Dec. 4)
TREND = 3               # the trend chart: a three-year rolling average
RAW = os.path.join("data", "peers", "census.json")
OUT_JSON = os.path.join("data", "peer-permits.json")
OUT_CSV = os.path.join("data", "peer-permits.csv")
KEY = os.environ.get("CENSUS_API_KEY", "").strip()
UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}

BPS = "https://www2.census.gov/econ/bps/Place/West%20Region/"
ACS = "https://api.census.gov/data/{year}/acs/acs1"
PEP_OLD = "https://www2.census.gov/programs-surveys/popest/datasets/2010-2020/cities/SUB-EST2020_ALL.csv"
CPI = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=SUUR0000SA0&fq=Annual&fam=avg"
PEP_NEW = "https://www2.census.gov/programs-surveys/popest/datasets/2020-{v}/cities/totals/sub-est{v}.csv"

# key, name on the site, state FIPS, place FIPS, name in the permit files
CITIES = [
    ("spokane", "Spokane", "53", "67000", "Spokane"),
    ("boise", "Boise", "16", "08830", "Boise City"),
    ("eugene", "Eugene", "41", "23850", "Eugene"),
    ("missoula", "Missoula", "30", "50200", "Missoula"),
    ("reno", "Reno", "32", "60600", "Reno"),
    ("slc", "Salt Lake City", "49", "67000", "Salt Lake City"),
    ("tacoma", "Tacoma", "53", "70000", "Tacoma"),
    ("vancouver", "Vancouver", "53", "74060", "Vancouver"),
    ("seattle", "Seattle", "53", "63000", "Seattle"),
]
OUTLIERS = {"seattle"}  # shown for scale, not as a size peer (Anthony, Dec. 5)
STATES = {"53": "WA", "16": "ID", "41": "OR", "30": "MT", "32": "NV", "49": "UT"}


# ---- fetching (GitHub only) ---------------------------------------------------

def get(url, timeout=120):
    with net.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("latin-1")


def parse_bps(text):
    """{(state, place name): [1-unit, 2-unit, 3-4 unit, 5+ unit homes]} from one
    permit file. The columns are found from the two header lines, so a file
    with a few more or fewer columns still reads right."""
    lines = text.splitlines()
    top = next(csv.reader([lines[0]]))
    sub = next(csv.reader([lines[1]]))
    name_col = [c.strip() for c in sub].index("Name")
    units = [i for i, c in enumerate(sub) if c.strip() == "Units"][:4]   # estimates come before "rep"
    if len(units) < 4:
        raise ValueError("permit file has no unit columns")
    def label(i):   # the group name sits over one of its three columns
        return next((top[j].strip() for j in range(min(i, len(top) - 1), i - 3, -1) if top[j].strip()), "")
    labels = [label(i) for i in units]
    if not labels[0].startswith("1-unit") or "rep" in " ".join(labels):
        raise ValueError(f"unexpected unit columns: {labels}")
    rows = {}
    for row in csv.reader(lines[2:]):
        if len(row) <= max(units) or not row[1].strip().isdigit():
            continue
        try:
            rows[(row[1].strip().zfill(2), row[name_col].strip())] = [int(float(row[i] or 0)) for i in units]
        except ValueError:
            continue
    return rows


def pick(rows):
    """The nine cities' rows from a parsed permit file; missing ones are left out."""
    found = {}
    for key, _, state, _, bps_name in CITIES:
        if (state, bps_name) in rows:
            found[key] = rows[(state, bps_name)]
    return found


def fetch_permits(notes):
    listing = get(BPS, timeout=60)
    years = sorted(int(y) for y in re.findall(r'href="we(\d{4})a\.txt"', listing) if int(y) >= FIRST)
    out = {}
    for year in years:
        found = pick(parse_bps(get(f"{BPS}we{year}a.txt")))
        if len(found) < len(CITIES):
            notes.append(f"permits {year}: missing {sorted(set(c[0] for c in CITIES) - set(found))}")
        out[str(year)] = found
    return out


def fetch_permits_ytd(month, years, notes):
    """Spokane's year-to-date permits through `month`, for checking against the
    city's own monthly report (which compares the same months year by year)."""
    out = {}
    for year in years:
        try:
            found = pick(parse_bps(get(f"{BPS}we{year % 100:02d}{month:02d}y.txt")))
        except Exception as e:  # noqa: BLE001
            notes.append(f"year-to-date permits {year}: {str(e)[:100]}")
            continue
        if "spokane" in found:
            out[str(year)] = found["spokane"]
    return out


def fetch_households(notes):
    out = {}
    for year in range(FIRST, date.today().year + 1):
        if year == 2020:
            continue
        got = {}
        for key, _, state, place, _ in CITIES:
            params = {"get": "NAME,B11001_001E", "for": f"place:{place}", "in": f"state:{state}"}
            if KEY:
                params["key"] = KEY
            try:
                rows = json.loads(get(ACS.format(year=year) + "?" + urllib.parse.urlencode(params), timeout=60))
                got[key] = int(rows[1][1])
            except Exception as e:  # noqa: BLE001
                if key == "spokane":
                    break                     # that year isn't out yet
                notes.append(f"households {year} {key}: {str(e)[:80]}")
        if not got:
            break
        out[str(year)] = got
    return out


def fetch_rent():
    """Spokane's median gross rent and its margin of error, by year: {year: [rent, moe]}."""
    out = {}
    for year in range(FIRST, date.today().year + 1):
        if year == 2020:
            continue
        params = {"get": "B25064_001E,B25064_001M", "for": "place:67000", "in": "state:53"}
        if KEY:
            params["key"] = KEY
        try:
            rows = json.loads(get(ACS.format(year=year) + "?" + urllib.parse.urlencode(params), timeout=60))
        except Exception:  # noqa: BLE001 - that year isn't out yet
            break
        out[str(year)] = [int(rows[1][0]), int(rows[1][1])]
    return out


def fetch_cpi():
    """C-CPI-U annual averages, {year: index}. A year still under way is blank at FRED."""
    out = {}
    for row in csv.reader(get(CPI, timeout=60).splitlines()[1:]):
        if len(row) == 2 and row[1].strip() not in ("", "."):
            year = int(row[0][:4])
            if year >= FIRST:
                out[str(year)] = float(row[1])
    return out


def population_rows(text, cols):
    """{key: {year: population}} from a city-totals CSV."""
    out = {}
    reader = csv.DictReader(io.StringIO(text))
    want = {(state, place): key for key, _, state, place, _ in CITIES}
    for row in reader:
        if row.get("SUMLEV") != "162":
            continue
        key = want.get((row["STATE"], row["PLACE"]))
        if key:
            out[key] = {str(y): int(row[c]) for y, c in cols if row.get(c)}
    return out


def fetch_population(notes):
    old = population_rows(get(PEP_OLD, timeout=300), [(y, f"POPESTIMATE{y}") for y in range(FIRST, 2020)])
    new, vintage = {}, None
    for v in range(date.today().year, 2023, -1):
        try:
            text = get(PEP_NEW.format(v=v), timeout=300)
        except Exception:  # noqa: BLE001 - try the year before
            continue
        rows = population_rows(text, [(y, f"POPESTIMATE{y}") for y in range(2020, v + 1)])
        if len(rows) < len(CITIES):   # not that year's file (a page that isn't the CSV): try the year before
            continue
        new, vintage = rows, v
        break
    if not vintage:
        notes.append("population: no 2020s city totals found")
    out = {}
    for key in set(old) | set(new):
        for year, pop in {**old.get(key, {}), **new.get(key, {})}.items():
            out.setdefault(year, {})[key] = pop
    return out, vintage


def city_report_month():
    """The month of the city's newest monthly permit report, e.g. (2026, 10)."""
    try:
        with open(os.path.join("data", "housing-totals.json"), encoding="utf-8") as f:
            latest = max(json.load(f)["reports"])
        return int(latest[:4]), int(latest[5:7])
    except (OSError, ValueError, KeyError):
        return None


def fetch():
    old = load_raw()
    notes = []
    raw = dict(old)
    raw.pop("notes", None)

    def step(name, fn, ok):
        try:
            value = fn()
        except Exception as e:  # noqa: BLE001
            notes.append(f"{name}: failed ({str(e)[:120]}); kept the last good figures")
            return
        if ok(value):
            raw[name] = value
        else:
            notes.append(f"{name}: came back short; kept the last good figures")

    full = lambda d: bool(d) and len(d[max(d, key=int)]) == len(CITIES)   # noqa: E731
    step("permits", lambda: fetch_permits(notes), full)
    step("households", lambda: fetch_households(notes), full)
    pop = {}
    # Never fewer years than last time (Dec. 8, 2026: a bad file dropped the 2020s).
    step("population", lambda: pop.setdefault("v", fetch_population(notes))[0],
         lambda d: full(d) and len(d) >= len(old.get("population", {})))
    if pop.get("v") and raw.get("population") is pop["v"][0]:   # only with the figures it came with
        raw["populationVintage"] = pop["v"][1]
    # Never fewer years than last time: a failed request mid-run keeps the old figures.
    step("rent", fetch_rent, lambda d: len(d) >= max(10, len(old.get("rent", {}))))
    step("cpi", fetch_cpi, lambda d: len(d) >= max(10, len(old.get("cpi", {}))))
    month = city_report_month()
    if month:
        year, m = month
        step("permitsYtd", lambda: {"month": m, "years": fetch_permits_ytd(m, range(2022, year + 1), notes)},
             lambda d: bool(d["years"]))
    raw["fetched"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    raw["notes"] = notes
    os.makedirs(os.path.dirname(RAW), exist_ok=True)
    with open(RAW, "w", encoding="utf-8") as f:
        json.dump(raw, f, indent=1, sort_keys=True)
    for n in notes:
        print("note:", n)


# ---- building (offline) -------------------------------------------------------

def load_raw():
    try:
        with open(RAW, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def households_for(raw, key, year):
    """Households for a year, filling 2020 (no ACS release) from its neighbors.
    Returns (households, filled_in) or (None, False)."""
    hh = raw.get("households", {})
    if key in hh.get(str(year), {}):
        return hh[str(year)][key], False
    if year == 2020:
        a, b = hh.get("2019", {}).get(key), hh.get("2021", {}).get(key)
        if a and b:
            return round((a + b) / 2), True
    return None, False


def rate(units, base):
    return round(units / base * 1000, 2) if base else None


def build(raw=None):
    raw = raw if raw is not None else load_raw()
    permits, pop = raw.get("permits", {}), raw.get("population", {})
    if not permits:
        raise SystemExit("no permit figures yet: run python3 peers.py --fetch on GitHub")

    # One row per city per year that has all three figures.
    series = {key: [] for key, *_ in CITIES}
    for year in sorted(int(y) for y in permits):
        for key, *_ in CITIES:
            u = permits[str(year)].get(key)
            hh, filled = households_for(raw, key, year)
            people = pop.get(str(year), {}).get(key)
            if not (u and hh and people):
                continue
            series[key].append({"year": year, "u1": u[0], "u2": u[1], "u34": u[2], "u5": u[3],
                                "units": sum(u), "households": hh, "population": people,
                                "householdsFilled": filled})

    # The newest year every city has: the headline window ends there.
    complete = [y for y in sorted({r["year"] for s in series.values() for r in s})
                if all(any(r["year"] == y for r in s) for s in series.values())]
    if len(complete) < WINDOW:
        raise SystemExit("not enough complete years for the five-year window")
    last = complete[-1]
    years = list(range(last - WINDOW + 1, last + 1))

    def pooled(rows):
        u = sum(r["units"] for r in rows)
        return {"units": u, "perHousehold": rate(u, sum(r["households"] for r in rows)),
                "perResident": rate(u, sum(r["population"] for r in rows))}

    cities = []
    for key, name, state, _, _ in CITIES:
        rows = series[key]
        by_year = {r["year"]: r for r in rows}
        win = [by_year[y] for y in years]
        head = pooled(win)
        u = head["units"] or 1
        head["mix"] = {"1": round(sum(r["u1"] for r in win) / u, 3),
                       "2-4": round(sum(r["u2"] + r["u34"] for r in win) / u, 3),
                       "5+": round(sum(r["u5"] for r in win) / u, 3)}
        latest = by_year[last]
        trend = []
        for r in rows:
            span = [by_year.get(y) for y in range(r["year"] - TREND + 1, r["year"] + 1)]
            if all(span):
                trend.append({"year": r["year"], **{k: v for k, v in pooled(span).items() if k != "units"}})
        cities.append({
            "key": key, "name": name, "state": STATES[state], "spokane": key == "spokane",
            "outlier": key in OUTLIERS, "households": latest["households"], "population": latest["population"],
            "window": head,
            "latest": {"perHousehold": rate(latest["units"], latest["households"]),
                       "perResident": rate(latest["units"], latest["population"])},
            "trend": trend,
        })
        for r in rows:
            r["perHousehold"] = rate(r["units"], r["households"])
            r["perResident"] = rate(r["units"], r["population"])

    out = {
        "updated": raw.get("fetched"),
        "window": [years[0], last],
        "trendYears": TREND,
        "householdsYear": max((int(y) for y in raw.get("households", {})), default=None),
        "populationVintage": raw.get("populationVintage"),
        "cities": cities,
        "check": check(raw),
        "rent": rent_vs_permits(raw),
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["city", "state", "year", "homes_1_unit", "homes_2_units", "homes_3_4_units", "homes_5_plus",
                    "homes_total", "households", "population", "homes_per_1000_households",
                    "homes_per_1000_residents", "households_filled_in"])
        for key, name, state, _, _ in CITIES:
            for r in series[key]:
                w.writerow([name, STATES[state], r["year"], r["u1"], r["u2"], r["u34"], r["u5"], r["units"],
                            r["households"], r["population"], r["perHousehold"], r["perResident"],
                            "yes" if r["householdsFilled"] else ""])
    return out


def rent_vs_permits(raw):
    """Spokane's median rent in today's dollars next to the homes it permitted,
    one row a year. "Today's dollars" are those of the newest year with both a
    rent figure and a full year of the price index."""
    rent, cpi, permits = raw.get("rent") or {}, raw.get("cpi") or {}, raw.get("permits") or {}
    both = [y for y in rent if y in cpi]
    if not both:
        return None
    base = max(both, key=int)
    rows = []
    for year in sorted({*rent, *permits}, key=int):
        u = (permits.get(year) or {}).get("spokane")
        row = {"year": int(year)}
        if u:
            row.update({"u1": u[0], "u2plus": sum(u[1:])})
        if year in rent and year in cpi:
            factor = cpi[base] / cpi[year]
            row.update({"rent": rent[year][0], "moe": rent[year][1],
                        "real": round(rent[year][0] * factor), "realMoe": round(rent[year][1] * factor)})
        if len(row) > 1:
            rows.append(row)
    return {"base": int(base), "rows": rows}


def check(raw):
    """Census year-to-date homes for Spokane next to the city's own monthly
    report for the same months. The city's report counts new single-family,
    duplex and multifamily homes; "changes of use" are left out of both."""
    ytd = raw.get("permitsYtd") or {}
    try:
        with open(os.path.join("data", "housing-totals.json"), encoding="utf-8") as f:
            reports = json.load(f)["reports"]
    except (OSError, ValueError, KeyError):
        return None
    month = ytd.get("month")
    report = next((reports[k] for k in sorted(reports, reverse=True) if int(k[5:7]) == month), None)
    if not report:
        return None
    rows = []
    for year, census in sorted(ytd.get("years", {}).items()):
        city = report["permitted"].get(year)
        if not city:
            continue
        mine = sum(city.get(k, 0) for k in ("Single-Family Residences", "Duplex Units", "Multi-Family Residences"))
        rows.append({"year": int(year), "census": sum(census), "city": mine})
    if not rows:
        return None
    c, m = sum(r["census"] for r in rows), sum(r["city"] for r in rows)
    return {"month": month, "years": rows, "gap": round((c - m) / m, 3) if m else None}


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        fetch()
    result = build()
    for c in sorted(result["cities"], key=lambda c: -c["window"]["perHousehold"]):
        print(f'{c["name"]:16} {c["window"]["perHousehold"]:6} /1k households  '
              f'{c["window"]["perResident"]:6} /1k residents  5+: {c["window"]["mix"]["5+"]:.0%}')
    print("check:", json.dumps(result["check"]))
