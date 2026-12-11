"""The benefits (Stats, section 6): what new homes are doing for the people
who live here. Rents, what renting costs, room for new neighbors, and how
close homes are to everyday needs.

Two steps, like peers.py, so the daily build never needs these servers:

  python3 benefits.py --fetch   on GitHub, monthly (peers.yml, after peers.py):
                                download the figures below into
                                data/benefits/raw.json and data/benefits/blocks.json
  write()                       in the daily build (build.py), offline:
                                writes data/benefits.json for Stats

Sources:
  rent's share of income  ACS 1-year, B25071 (median gross rent as a share of
                          household income), city of Spokane, with its margin
                          of error. No 2020 release.
  rental vacancy          ACS 1-year data profile, DP04_0005 (with its margin
                          of error). Where that's missing: homes for rent (B25004_002) over renter
                          homes plus those for rent and those rented but not
                          yet moved into (B25003_003, B25004_003): the
                          Census Bureau's own rental vacancy rate.
  household size          ACS 1-year, B25010_001 (people per occupied home).
  monthly rents           Zillow Observed Rent Index (ZORI), city of Spokane,
                          all homes, smoothed. Free with credit to Zillow.
  inflation (monthly)     BLS Chained CPI (C-CPI-U, SUUR0000SA0), via FRED:
                          the index the rent chart already uses.
  every home in the city  2020 Census blocks (TIGERweb): each block's center
                          and its homes (HU100). Fetched once; they don't change.
  population, permits     data/peers/census.json (peers.py).
  places                  data/walk-places.json (walk.py) and the frequent-bus
                          stops in data/transit-stops.csv (site_facts.py).

A source that fails keeps its last good figures, so a chart never goes blank.
Standard library only.
"""
import csv
import io
import json
import math
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone

import net
import walk

RAW = os.path.join("data", "benefits", "raw.json")
BLOCKS = os.path.join("data", "benefits", "blocks.json")
OUT = os.path.join("data", "benefits.json")
CENSUS = os.path.join("data", "peers", "census.json")
STOPS = os.path.join("data", "transit-stops.csv")
CITY = os.path.join("layers", "city-limits.geojson")
KEY = os.environ.get("CENSUS_API_KEY", "").strip()
UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}

FIRST = 2010
ACS = "https://api.census.gov/data/{year}/acs/acs1"
PROFILE_VARS = ["DP04_0005E", "DP04_0005M"]   # rental vacancy rate and its margin of error
ACS_VARS = ["B25071_001E", "B25071_001M", "B25004_002E", "B25004_003E", "B25003_003E", "B25010_001E"]
ZORI = "https://files.zillowstatic.com/research/public_csvs/zori/City_zori_uc_sfrcondomfr_sm_month.csv"
CPI_MONTHLY = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=SUUR0000SA0"
TIGER = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Census2020/MapServer"
NEIGHBORS_FROM = 2020   # population from July 2020; homes permitted from 2021 on


# ---- fetching (GitHub only) ---------------------------------------------------

def get(url, timeout=120):
    with net.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def fetch_acs():
    """{year: {variable: number}} for the city of Spokane."""
    out = {}
    for year in range(FIRST, date.today().year + 1):
        if year == 2020:
            continue
        params = {"get": ",".join(ACS_VARS), "for": "place:67000", "in": "state:53"}
        if KEY:
            params["key"] = KEY
        try:
            rows = json.loads(get(ACS.format(year=year) + "?" + urllib.parse.urlencode(params), timeout=60))
        except Exception:  # noqa: BLE001 - that year isn't out yet
            break
        out[str(year)] = {v: float(x) for v, x in zip(rows[0], rows[1]) if v in ACS_VARS and x not in (None, "")}
        # The rental vacancy rate as the Census publishes it (the data profile):
        # always there, where B25004 is left out in years with few vacant homes.
        params["get"] = ",".join(PROFILE_VARS)
        try:
            rows = json.loads(get(ACS.format(year=year) + "/profile?" + urllib.parse.urlencode(params), timeout=60))
            out[str(year)].update({v: float(x) for v, x in zip(rows[0], rows[1]) if v in PROFILE_VARS and x not in (None, "")})
        except Exception:  # noqa: BLE001 - the computed rate stands in
            pass
    return out


def zori_row(text, city="Spokane", state="WA"):
    """{"2015-01": rent} for one city from Zillow's city file."""
    for row in csv.DictReader(io.StringIO(text)):
        if row.get("RegionName") == city and row.get("State") == state and row.get("RegionType", "city") == "city":
            return {k[:7]: round(float(v)) for k, v in row.items() if k[:4].isdigit() and v not in (None, "")}
    return {}


def fetch_zori():
    return zori_row(get(ZORI, timeout=300))


def fetch_cpi_monthly():
    out = {}
    for row in csv.reader(get(CPI_MONTHLY, timeout=60).splitlines()[1:]):
        if len(row) == 2 and row[1].strip() not in ("", ".") and int(row[0][:4]) >= 2014:
            out[row[0][:7]] = float(row[1])
    return out


def fetch_blocks():
    """Spokane County's 2020 Census blocks with homes: [[lat, lng, homes], ...]."""
    layers = json.loads(get(TIGER + "?f=json", timeout=60)).get("layers", [])
    layer = next(lay["id"] for lay in layers if lay.get("name", "").strip().lower() == "census blocks")
    out, offset = [], 0
    while True:
        params = {"where": "STATE='53' AND COUNTY='063' AND HU100>0", "outFields": "*", "returnGeometry": "false",
                  "resultOffset": offset, "resultRecordCount": 2000, "f": "json"}
        page = json.loads(get(f"{TIGER}/{layer}/query?" + urllib.parse.urlencode(params), timeout=120))
        if "error" in page:
            raise RuntimeError(page["error"])
        feats = page.get("features", [])
        for f in feats:
            a = f["attributes"]
            lat, lng = a.get("CENTLAT") or a.get("INTPTLAT"), a.get("CENTLON") or a.get("INTPTLON")
            if lat and lng and a.get("HU100"):
                out.append([round(float(lat), 6), round(float(lng), 6), int(a["HU100"])])
        if not feats or not page.get("exceededTransferLimit"):
            break
        offset += len(feats)
    return out


def fetch():
    old = load(RAW, {})
    raw, notes = dict(old), []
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

    step("acs", fetch_acs, lambda d: len(d) >= max(10, len(old.get("acs", {}))))
    step("zori", fetch_zori, lambda d: len(d) >= max(24, len(old.get("zori", {}))))
    step("cpiMonthly", fetch_cpi_monthly, lambda d: len(d) >= max(24, len(old.get("cpiMonthly", {}))))
    raw["fetched"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    raw["notes"] = notes
    save(RAW, raw)
    if not load(BLOCKS, {}).get("blocks"):   # 2020 blocks never change: once is enough
        try:
            blocks = fetch_blocks()
            if len(blocks) > 1000:
                save(BLOCKS, {"source": "U.S. Census Bureau, 2020 Census blocks (TIGERweb), housing units",
                              "fetched": raw["fetched"], "blocks": blocks}, lines=True)
            else:
                notes.append(f"blocks: only {len(blocks)} came back")
        except Exception as e:  # noqa: BLE001
            notes.append(f"blocks: failed ({str(e)[:120]})")
        raw["notes"] = notes
        save(RAW, raw)
    for n in notes:
        print("note:", n)


# ---- building (offline) -------------------------------------------------------

def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, data, lines=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if lines and "blocks" in data:   # one block a line: a short diff if it ever changes
            head = json.dumps({k: v for k, v in data.items() if k != "blocks"})[1:-1]
            f.write("{" + (head + ", " if head else "") + '"blocks": [\n')
            f.write(",\n".join(json.dumps(b) for b in data["blocks"]))
            f.write("\n]}\n")
        else:
            json.dump(data, f, indent=1, sort_keys=True)


def acs_rows(acs):
    """One row a year: rent's share of income, rental vacancy, household size."""
    rows = []
    for year in sorted(acs, key=int):
        a, row = acs[year], {"year": int(year)}
        if a.get("B25071_001E", -1) > 0:
            row["rentShare"] = round(a["B25071_001E"], 1)
            if a.get("B25071_001M", -1) >= 0:
                row["rentShareMoe"] = round(a["B25071_001M"], 1)
        forrent, rented, renters = a.get("B25004_002E"), a.get("B25004_003E"), a.get("B25003_003E")
        if a.get("DP04_0005E", -1) >= 0:
            row["vacancy"] = round(a["DP04_0005E"], 1)
            if a.get("DP04_0005M", -1) >= 0:
                row["vacancyMoe"] = round(a["DP04_0005M"], 1)
        elif forrent is not None and rented is not None and renters:
            row["vacancy"] = round(100 * forrent / (renters + forrent + rented), 1)
        if a.get("B25010_001E", -1) > 0:
            row["hhSize"] = round(a["B25010_001E"], 2)
        if len(row) > 1:
            rows.append(row)
    return rows


def monthly_rent(zori, cpi):
    """Zillow's monthly rent in the dollars of the newest month with both figures."""
    both = sorted(m for m in zori if m in cpi)
    if len(both) < 24:
        return None
    base = both[-1]
    return {"base": base, "rows": [{"month": m, "rent": zori[m], "real": round(zori[m] * cpi[base] / cpi[m])} for m in both]}


def neighbors(census, acs):
    """Residents Spokane added since July 2020 next to the people the homes it
    permitted since could hold, at the city's average household size. One row
    a year, both running totals."""
    pop = {int(y): v.get("spokane") for y, v in (census.get("population") or {}).items() if v.get("spokane")}
    permits = {int(y): sum(v["spokane"]) for y, v in (census.get("permits") or {}).items() if v.get("spokane")}
    sizes = [r for r in acs_rows(acs) if r.get("hhSize")]
    if NEIGHBORS_FROM not in pop or not sizes:
        return None
    size = sizes[-1]
    rows, homes = [], 0
    for year in range(NEIGHBORS_FROM + 1, max(pop) + 1):
        if year not in pop or year not in permits:
            break
        homes += permits[year]
        rows.append({"year": year, "people": pop[year] - pop[NEIGHBORS_FROM], "homes": homes,
                     "room": round(homes * size["hhSize"])})
    if not rows:
        return None
    return {"from": NEIGHBORS_FROM, "hhSize": size["hhSize"], "hhSizeYear": size["year"],
            "vintage": census.get("populationVintage"), "rows": rows}


def city_ring():
    g = load(CITY, None)
    if not g:
        return None
    geom = g["features"][0]["geometry"]
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    return [[walk.xy(lat, lng) for lng, lat in poly[0]] for poly in polys]


def frequent_stops():
    try:
        with open(STOPS, encoding="utf-8") as f:
            return [walk.xy(float(r["lat"]), float(r["lng"])) for r in csv.DictReader(f)]
    except (OSError, ValueError, KeyError):
        return []


def everyday_needs(blocks, places, stops, rings):
    """Every home in the city (2020 Census blocks inside the city limits): how
    many are within a 10-minute walk (½ mile, straight line, as on project pages)
    of a frequent bus, a park, a grocery store and a school."""
    keys = ("bus", "park", "grocery", "school")
    out = {k: 0 for k in (*keys, "all", "homes")}
    for lat, lng, homes in blocks:
        here = walk.xy(lat, lng)
        if rings and not any(walk.inside(here, r) for r in rings):
            continue
        w = walk.walk_for(lat, lng, places)
        near = {"bus": any(math.hypot(x - here[0], y - here[1]) <= walk.RADIUS_M for x, y in stops),
                "park": w["park"] > 0, "grocery": w["grocery"] > 0, "school": w["school"] > 0}
        out["homes"] += homes
        for k in keys:
            out[k] += homes if near[k] else 0
        out["all"] += homes if all(near.values()) else 0
    return out if out["homes"] else None


def write(out_path=OUT):
    """The daily build's step: data/benefits.json from the saved downloads."""
    raw, census = load(RAW, {}), load(CENSUS, {})
    places, blocks = load(walk.PLACES_PATH, None), load(BLOCKS, {}).get("blocks") or []
    result = {"built": date.today().isoformat(), "fetched": raw.get("fetched")}
    rows = acs_rows(raw.get("acs") or {})
    if rows:
        result["acs"] = rows
    rent = monthly_rent(raw.get("zori") or {}, raw.get("cpiMonthly") or {})
    if rent:
        result["rentMonthly"] = rent
    nb = neighbors(census, raw.get("acs") or {})
    if nb:
        result["neighbors"] = nb
    stops = frequent_stops()
    if blocks and places and stops:
        city = everyday_needs(blocks, places, stops, city_ring())
        if city:
            result["city"] = {**city, "census": 2020, "places": places.get("fetched")}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
    return []


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        fetch()
    write()
    print(json.dumps({k: (v if k not in ("rentMonthly",) else f"{len(v['rows'])} months") for k, v in load(OUT, {}).items()}, indent=1)[:2000])
