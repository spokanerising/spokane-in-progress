"""Map layers (issue #5): fetches, simplifies and writes layers/*.geojson.

Runs once a month on the GitHub runner (.github/workflows/layers.yml), apart
from the daily build: these shapes change rarely, and the Census figures once
a year. Unlike build.py this script may use one library, shapely, for the
geometry work (merging zoning into families, merging the transit circles,
simplifying). build.py stays standard-library only; it just reads the files
this writes (see designations.py).

  python3 layers.py            every layer
  python3 layers.py tracts oz2 only these

Each layer is fetched on its own. If a fetch fails, the old file is kept and
the error goes into layers/meta.json, so one broken server never blanks the
map. A new file must also pass a sanity check (enough features, inside the
Spokane area) before it replaces the old one.

Files (all GeoJSON, lng/lat, coordinates rounded to 5 decimals, about 1 m):

  city-limits.geojson         the City of Spokane boundary
  historic-districts.geojson  local historic districts (Spokane Register)   name
  mfte.geojson                MFTE target areas      area (STIA|AHEA), name, terms
  centers.geojson             Comp Plan centers and corridors          name, kind
  zoning.geojson              zoning merged into families                 family
  tracts.geojson              2020 tracts touching the city, with Census measures and homes by
                              vehicles available, renters and owners (Atlas parking, issue 336)
  oz2.geojson                 Opportunity Zone 2.0 tracts (from Jan. 1, 2027)  geoid
  qct.geojson                 HUD Qualified Census Tracts                 geoid, year
  holc.geojson                1938 HOLC grades (map only)          grade, label
  transit.geojson             frequent routes (lines) and the 1/4-mile area
  wildfire-hazard.geojson     DNR wildfire hazard (draft), merged by rating     rank, rating
  wui.geojson                 DNR's 2019 WA-WUI map: interface, intermix        kind
  ehd.geojson                 DOH Environmental Health Disparities rank (1-10) by tract,
                              on tracts.geojson's shapes (issue 106)    geoid, name, rank, impacted
  impact-fees.geojson         the city's transportation impact fee service areas (SMC 17D.075),
                              for the Atlas pro forma (issue 314)              area
  zips.geojson                ZIP code areas (Census ZCTAs) in and around the city, to match
                              Zillow's rents and home values to a lot (issue 314)   zip
  trees.geojson               Tree Equity Score block groups in the city (issue 106): tree canopy
                              share and summer heat vs. the urban area     geoid, canopy, heat
  meta.json                   source, vintage, credit and fetch date for each,
                              and the Census class breaks

The Census API key comes from the CENSUS_API_KEY environment variable (a
GitHub secret). It's never written to a file or printed.
"""

import io
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from datetime import date, datetime, timezone

import site_facts

try:
    from shapely.geometry import LineString, Point, Polygon, mapping, shape
    from shapely.ops import transform, unary_union
except ImportError:  # the pure-Python helpers below still work (and are tested) without it
    shape = None

OUT_DIR = "layers"
META_PATH = os.path.join(OUT_DIR, "meta.json")
HEADERS = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
KEY = os.environ.get("CENSUS_API_KEY", "").strip()
STATE, COUNTY = "53", "063"

CITY = "https://services.spokanegis.org/arcgis/rest/services"
LAYERS = {
    "city": f"{CITY}/PublicData/Boundaries_WM_Dynamic/MapServer/1",
    "historic": f"{CITY}/PublicData/Economic_WM_Dynamic/MapServer/8",
    "mfte": f"{CITY}/PublicData/Economic_WM_Dynamic/MapServer/2",
    "centers": f"{CITY}/PublicData/Planning_WM_Dynamic/MapServer/13",
    "zoning": f"{CITY}/PublicData/Planning_WM_Dynamic/MapServer/33",
    "impact-fees": f"{CITY}/PublicData/Boundaries_WM_Dynamic/MapServer/16",   # transportation impact fee service areas
}
TIGER_ZCTA = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/PUMA_TAD_TAZ_UGA_ZCTA/MapServer"
CITY_BOX = (-117.53, 47.58, -117.30, 47.76)
TIGER_TRACTS = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/Tracts_Blocks/MapServer/10"
TRACT_REL = "https://www2.census.gov/geo/docs/maps-data/data/rel2020/tract/tab20_tract20_tract10_st53.txt"
OZ2_LIST = "https://www.cdfifund.gov/system/files/2026-11/final_oz2_designations.xlsx"
QCT = "https://services.arcgis.com/VTyQ9soqVukalItT/arcgis/rest/services/{name}/FeatureServer/0"
HOLC = "https://dsl.richmond.edu/panorama/redlining/static/citiesData/WASpokane1938/geojson.json"
HOLC_FALLBACK = "https://services8.arcgis.com/4eSmkZn4Z1xN6dXf/ArcGIS/rest/services/mappinginequality/FeatureServer/0"
# Washington DNR's SB 6120 wildfire hazard, averaged over its "neighborhood
# aggregation units" (sections split by major roads). Issue #56.
DNR_HAZARD = "https://gis.dnr.wa.gov/site3/rest/services/Wildfire/SB6120_Wildfire_Hazard_Risk/MapServer/5"
DNR_HAZARD_PAGE = "https://dnr.wa.gov/wildfire-resources/wildfire-prevention/wildfire-hazard-and-risk-mapping"
# DNR still calls the map a draft. When it publishes the final map, set this
# to False: the legend, credits and Stats drop the word "draft".
HAZARD_DRAFT = True
# The wildland-urban interface: DNR's 2019 WA-WUI map, which the state's
# WUI code uses to say where its rules apply (WAC 51-55-0300). The city's
# Community Wildfire Protection Plan map isn't published as GIS data.
DNR_WUI = "https://gis.dnr.wa.gov/site3/rest/services/Public_Wildfire/WADNR_PUBLIC_WD_WUI/MapServer"
# Washington DOH's Environmental Health Disparities map, version 3 (a draft,
# winter 2026): the full extract, one row per 2020 tract, ranked 1 to 10
# statewide. Issue 106.
EHD = ("https://services8.arcgis.com/rGGrs6HCnw87OFOT/ArcGIS/rest/services/"
       "Full_Extract_Environmental_Health_Disparities_Map_Version3/FeatureServer/0")
EHD_PAGE = ("https://doh.wa.gov/data-and-statistical-reports/washington-tracking-network-wtn/"
            "washington-environmental-health-disparities-map")
EHD_DRAFT = True
# American Forests' Tree Equity Score: tree canopy and summer heat for every
# urban 2020 block group, one zip per state. Issue 106. The year in the path
# is the release; try next year's first so a new one is picked up on its own.
TES = "https://tes-app-data-share.s3.amazonaws.com/{year}/wa/wa_geojson.zip"
TES_PAGE = "https://www.treeequityscore.org/methodology?tab=data-download"

# Spokane County, with a margin, lng/lat: every layer must fall inside it.
# (Tracts that cross the city edge reach well into the county.)
AREA = (-117.90, 47.20, -116.95, 48.10)
MILE = 1609.344


# ---- fetching ---------------------------------------------------------------

def clean(text):
    text = str(text)
    return text.replace(KEY, "<key>") if KEY else text


def fetch(url, params=None, timeout=90, raw=False, tries=3):
    if params:
        url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    for attempt in range(tries):
        try:
            request = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
            return body if raw else json.loads(body.decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if attempt == tries - 1 or (isinstance(error, urllib.error.HTTPError) and error.code < 500):
                raise RuntimeError(clean(error)) from None
            time.sleep(3 * (attempt + 1))


def arcgis_features(layer_url, where="1=1", fields="*", page=1000, extra=None):
    """Every feature of an ArcGIS layer as GeoJSON features, lng/lat.
    extra: more query parameters, e.g. a spatial filter (see envelope())."""
    features, offset = [], 0
    while True:
        payload = fetch(layer_url + "/query", {
            "where": where, "outFields": fields, "returnGeometry": "true", "outSR": "4326",
            "geometryPrecision": "6", "resultOffset": str(offset), "resultRecordCount": str(page), "f": "geojson",
            **(extra or {})})
        if payload.get("error"):
            raise RuntimeError(f"{layer_url}: {payload['error']}")
        batch = payload.get("features") or []
        features.extend(batch)
        more = payload.get("exceededTransferLimit") or (payload.get("properties") or {}).get("exceededTransferLimit")
        if not batch or not (more or len(batch) == page) or offset > 100000:
            return features
        offset += len(batch)


def census(path, variables, place=None):
    """{geoid: row} for every tract in the county, or with place= (a place
    code like "67000") the one row for that city, keyed by the place code."""
    if place:
        params = {"get": ",".join(variables + ["NAME"]), "for": f"place:{place}", "in": f"state:{STATE}"}
        if KEY:
            params["key"] = KEY
        rows = fetch(f"https://api.census.gov/data/{path}", params, timeout=120)
        return {place: dict(zip(rows[0], rows[1]))} if len(rows) > 1 else {}
    params = {"get": ",".join(variables), "for": "tract:*", "in": f"state:{STATE} county:{COUNTY}"}
    if KEY:
        params["key"] = KEY
    rows = fetch(f"https://api.census.gov/data/{path}", params, timeout=120)
    header = rows[0]
    return {f"{r[header.index('state')]}{r[header.index('county')]}{r[header.index('tract')]}": dict(zip(header, r))
            for r in rows[1:]}


# ---- geometry -----------------------------------------------------------------

# A local flat projection (metres) around Spokane, plenty accurate across one
# city, for buffering and simplifying in real distances.
LAT0 = 47.66
M_PER_DEG_LAT = 111194.9
M_PER_DEG_LNG = M_PER_DEG_LAT * math.cos(math.radians(LAT0))


def to_m(x, y, z=None):
    return x * M_PER_DEG_LNG, y * M_PER_DEG_LAT


def to_deg(x, y, z=None):
    return x / M_PER_DEG_LNG, y / M_PER_DEG_LAT


def simplified(geom, metres):
    """Simplify in metres, fix any self-touching rings, back to lng/lat."""
    g = transform(to_m, geom).buffer(0)
    g = g.simplify(metres, preserve_topology=True)
    return transform(to_deg, g)


def round_coords(obj, places=5):
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(v, places) for v in obj[:2]]
        return [round_coords(o, places) for o in obj]
    return obj


def feature(geom, props):
    g = mapping(geom)
    return {"type": "Feature", "properties": props,
            "geometry": {"type": g["type"], "coordinates": round_coords(g["coordinates"])}}


# ---- the layers ---------------------------------------------------------------

def city_limits():
    rows = arcgis_features(LAYERS["city"], where="NAME='Spokane'", fields="NAME")
    geom = unary_union([shape(f["geometry"]) for f in rows])
    return [feature(simplified(geom, 5), {"name": "City of Spokane"})], {
        "title": "City limits", "source": "City of Spokane GIS", "sourceUrl": LAYERS["city"]}


def historic_districts():
    out = []
    for f in arcgis_features(LAYERS["historic"], fields="Name,LocalRegistry"):
        p = f.get("properties") or {}
        if (p.get("LocalRegistry") or "").strip().lower() != "yes":
            continue
        out.append(feature(simplified(shape(f["geometry"]), 3), {"name": (p.get("Name") or "").strip()}))
    return sorted(out, key=lambda f: f["properties"]["name"]), {
        "title": "Local historic districts", "source": "City of Spokane GIS (Spokane Register of Historic Places)",
        "sourceUrl": LAYERS["historic"], "minFeatures": 5}


def mfte_term(duration):
    """'8, 12, & 20yr' -> ('STIA', '8, 12 or 20 years'); '12 & 20yr' -> ('AHEA', '12 or 20 years')."""
    numbers = [int(n) for n in "".join(c if c.isdigit() else " " for c in duration or "").split()]
    if not numbers:
        return None, ""
    words = ", ".join(str(n) for n in numbers[:-1]) + (" or " if len(numbers) > 1 else "") + f"{numbers[-1]} years"
    return ("STIA" if 8 in numbers else "AHEA"), words


MFTE_NAMES = {"STIA": "Spokane Targeted Investment Area", "AHEA": "Affordable Housing Emphasis Area"}


def mfte():
    out = []
    for f in arcgis_features(LAYERS["mfte"], fields="EligibleDuration,ResolutionNumber"):
        p = f.get("properties") or {}
        area, terms = mfte_term(p.get("EligibleDuration"))
        if not area:
            raise RuntimeError(f"unrecognized MFTE term {p.get('EligibleDuration')!r}")
        out.append(feature(simplified(shape(f["geometry"]), 5),
                           {"area": area, "name": MFTE_NAMES[area], "terms": terms,
                            "resolution": (p.get("ResolutionNumber") or "").strip()}))
    if sorted(f["properties"]["area"] for f in out) != ["AHEA", "STIA"]:
        raise RuntimeError(f"expected one STIA and one AHEA shape, got {[f['properties']['area'] for f in out]}")
    return sorted(out, key=lambda f: f["properties"]["area"], reverse=True), {
        "title": "MFTE target areas", "source": "City of Spokane GIS (SMC 8.15)", "sourceUrl": LAYERS["mfte"]}


def impact_fees():
    out = [feature(simplified(shape(f["geometry"]), 5), {"area": (f["properties"].get("TSAName") or "").strip()})
           for f in arcgis_features(LAYERS["impact-fees"], fields="TSAName") if f.get("geometry")]
    names = {f["properties"]["area"] for f in out}
    if not {"Downtown", "Northeast", "Northwest", "South"} <= names:
        raise RuntimeError(f"unexpected impact fee areas: {sorted(names)}")
    return out, {"title": "Transportation impact fee service areas", "source": "City of Spokane GIS (SMC 17D.075)",
                 "sourceUrl": LAYERS["impact-fees"], "minFeatures": 5}


def zips():
    """Census ZIP Code Tabulation Areas that touch the city: the newest ZCTA layer TIGERweb serves."""
    info = fetch(TIGER_ZCTA, {"f": "json"})
    layer = max((x for x in info.get("layers", []) if "ZIP Code" in x.get("name", "")), key=lambda x: x.get("name", ""), default=None)
    if not layer:
        raise RuntimeError("no ZCTA layer on TIGERweb")
    rows = arcgis_features(f"{TIGER_ZCTA}/{layer['id']}", fields="ZCTA5,BASENAME", extra={
        "geometry": ",".join(map(str, CITY_BOX)), "geometryType": "esriGeometryEnvelope", "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects"})
    out = [feature(simplified(shape(f["geometry"]), 10), {"zip": str(f["properties"].get("ZCTA5") or f["properties"].get("BASENAME"))})
           for f in rows if f.get("geometry")]
    return sorted(out, key=lambda f: f["properties"]["zip"]), {
        "title": f"ZIP code areas ({layer['name']})", "source": "U.S. Census Bureau, TIGERweb", "sourceUrl": f"{TIGER_ZCTA}/{layer['id']}",
        "minFeatures": 10}


def centers():
    out = []
    for f in arcgis_features(LAYERS["centers"], fields="Name,Description"):
        p = f.get("properties") or {}
        out.append(feature(simplified(shape(f["geometry"]), 5),
                           {"name": (p.get("Name") or "").strip(), "kind": (p.get("Description") or "").strip()}))
    return sorted(out, key=lambda f: (f["properties"]["kind"], f["properties"]["name"])), {
        "title": "Centers and corridors", "source": "City of Spokane GIS (Comprehensive Plan)",
        "sourceUrl": LAYERS["centers"], "minFeatures": 10}


def zoning():
    groups = {}
    for f in arcgis_features(LAYERS["zoning"], fields="ZoneCode"):
        family = site_facts.zone_group((f.get("properties") or {}).get("ZoneCode"))
        groups.setdefault(family, []).append(shape(f["geometry"]))
    out = [feature(simplified(unary_union(parts), 5), {"family": family})
           for family, parts in sorted(groups.items())]
    return out, {"title": "Zoning", "source": "City of Spokane GIS", "sourceUrl": LAYERS["zoning"], "minFeatures": 4}


# -- Census ---------------------------------------------------------------------

SENTINELS = {"-666666666", "-999999999", "-888888888", "-222222222", "-333333333", "-555555555", None, ""}


def num(row, key):
    v = row.get(key)
    if v in SENTINELS:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if v < 0 else v


def ratio(x, mx, y, my):
    """ACS proportion and its margin (Census handbook formula); None if y is 0."""
    if x is None or y in (None, 0):
        return None, None
    p = x / y
    if mx is None or my is None:
        return p, None
    radicand = mx ** 2 - (p ** 2) * (my ** 2)
    if radicand < 0:  # the handbook's fallback: use the ratio formula
        radicand = mx ** 2 + (p ** 2) * (my ** 2)
    return p, math.sqrt(radicand) / y


def summed(row, keys):
    vals = [num(row, k + "E") for k in keys]
    moes = [num(row, k + "M") for k in keys]
    if any(v is None for v in vals):
        return None, None
    return sum(vals), (math.sqrt(sum(m ** 2 for m in moes)) if all(m is not None for m in moes) else None)


def reliable(estimate, moe):
    """Coefficient of variation at or under 30% (the usual cutoff)."""
    if estimate in (None, 0) or moe is None:
        return estimate is not None and moe is None
    return (moe / 1.645) / abs(estimate) <= 0.30


ACS_VARS = ["B25003_001", "B25003_003", "B25064_001", "B19013_001", "B17001_001", "B17001_002",
            "B25035_001", "B25034_001", "B25034_011"] + [f"B25070_{i:03d}" for i in (1, 7, 8, 9, 10, 11)]


# Homes by vehicles available, owners then renters (B25044): 003-008 and 010-015 are 0, 1, 2, 3, 4 and 5 or more.
# For the Atlas's parking (issue 336, step 2): counts with their margins, so the page can show a range.
CAR_VARS = [f"B25044_{i:03d}" for i in list(range(3, 9)) + list(range(10, 16))]


def cars(row):
    """{"carsOwn": [homes with 0..5+ vehicles], "carsOwnMoe": [...], "carsRent": ..., "carsRentMoe": ...};
    a tenure whose counts are missing is left out."""
    out = {}
    for key, first in (("carsOwn", 3), ("carsRent", 10)):
        est = [num(row, f"B25044_{i:03d}E") for i in range(first, first + 6)]
        if any(v is None for v in est):
            continue
        moe = [num(row, f"B25044_{i:03d}M") for i in range(first, first + 6)]
        out[key] = [int(round(v)) for v in est]
        out[key + "Moe"] = [None if v is None else int(round(v)) for v in moe]
    return out


# Renter homes by bedrooms (B25042): 010-015 are no bedroom, 1, 2, 3, 4 and 5 or more. For the Atlas's demand
# check (issue 329): what renters near a lot live in, to set aside designs far from it (a block of studios
# where renters mostly live in two-bedroom homes).
BED_VARS = [f"B25042_{i:03d}" for i in range(10, 16)]


def beds(row):
    """{"bedsRent": [renter homes with 0..5+ bedrooms], "bedsRentMoe": [...]}; empty when a count is missing."""
    est = [num(row, f"{v}E") for v in BED_VARS]
    if any(v is None for v in est):
        return {}
    moe = [num(row, f"{v}M") for v in BED_VARS]
    return {"bedsRent": [int(round(v)) for v in est], "bedsRentMoe": [None if v is None else int(round(v)) for v in moe]}


def acs_measures(row):
    """The ACS measures for one tract: {name: (estimate, moe)}."""
    e = lambda k: num(row, k + "E")  # noqa: E731
    m = lambda k: num(row, k + "M")  # noqa: E731
    out = {}
    out["renterShare"] = ratio(e("B25003_003"), m("B25003_003"), e("B25003_001"), m("B25003_001"))
    out["medianRent"] = (e("B25064_001"), m("B25064_001"))
    burdened, burdened_moe = summed(row, [f"B25070_{i:03d}" for i in (7, 8, 9, 10)])
    # Renters whose rent share can't be computed (no cash rent, no income) are left out of the base.
    base, base_moe = None, None
    if e("B25070_001") is not None and e("B25070_011") is not None:
        base = e("B25070_001") - e("B25070_011")
        if m("B25070_001") is not None and m("B25070_011") is not None:
            base_moe = math.sqrt(m("B25070_001") ** 2 + m("B25070_011") ** 2)
    out["rentBurden"] = ratio(burdened, burdened_moe, base, base_moe)
    out["medianIncome"] = (e("B19013_001"), m("B19013_001"))
    out["poverty"] = ratio(e("B17001_002"), m("B17001_002"), e("B17001_001"), m("B17001_001"))
    out["pre1940"] = ratio(e("B25034_011"), m("B25034_011"), e("B25034_001"), m("B25034_001"))
    out["medianYearBuilt"] = (e("B25035_001"), m("B25035_001"))
    return out


def pop2010_on_2020(relationship_text, pop2010):
    """2010 tract populations moved onto 2020 tracts by share of land area.

    pop2010: {geoid10: people}. Returns {geoid20: people}. Area weighting
    assumes people are spread evenly within each 2010 tract; most Spokane
    tracts were split cleanly or not at all, so the error is small, and the
    About page says so."""
    lines = [l for l in relationship_text.lstrip("﻿").splitlines() if l.strip()]
    header = lines[0].split("|")
    i20, i10 = header.index("GEOID_TRACT_20"), header.index("GEOID_TRACT_10")
    iarea10, ipart = header.index("AREALAND_TRACT_10"), header.index("AREALAND_PART")
    out = {}
    for line in lines[1:]:
        cols = line.split("|")
        g20, g10 = cols[i20], cols[i10]
        if not g10.startswith(STATE + COUNTY) or g10 not in pop2010:
            continue
        area10, part = float(cols[iarea10] or 0), float(cols[ipart] or 0)
        if area10 <= 0:
            continue
        out[g20] = out.get(g20, 0) + pop2010[g10] * part / area10
    return out


def quantile_breaks(values, classes=5):
    """Four inner breaks splitting the values into five equal-count classes."""
    vals = sorted(v for v in values if v is not None)
    if len(vals) < classes:
        return []
    breaks = []
    for k in range(1, classes):
        pos = k * (len(vals) - 1) / classes
        lo = int(math.floor(pos))
        hi = min(lo + 1, len(vals) - 1)
        breaks.append(vals[lo] + (vals[hi] - vals[lo]) * (pos - lo))
    return breaks


MEASURES = {
    # name: (label, unit, decimals, scale)
    "renterShare": ("Homes rented, not owned", "share", 0, "sequential"),
    "medianRent": ("Median gross rent", "dollars", 0, "sequential"),
    "rentBurden": ("Renters paying 30%+ of income on rent", "share", 0, "sequential"),
    "medianIncome": ("Median household income", "dollars", 0, "sequential"),
    "poverty": ("People below the poverty line", "share", 0, "sequential"),
    "popChange": ("Population change, 2010–2020", "change", 0, "diverging"),
    "density": ("People per square mile, 2020", "count", 0, "sequential"),
    "pre1940": ("Homes built before 1940", "share", 0, "sequential"),
    "medianYearBuilt": ("Median year built", "year", 0, "sequential"),
}


def county_tracts():
    rows = arcgis_features(TIGER_TRACTS, where=f"STATE='{STATE}' AND COUNTY='{COUNTY}'",
                           fields="GEOID,NAME,AREALAND")
    if len(rows) < 100:
        raise RuntimeError(f"only {len(rows)} tracts came back")
    return {(f["properties"]["GEOID"]): f for f in rows}


def tracts():
    county = county_tracts()
    city = unary_union([shape(f["geometry"]) for f in arcgis_features(LAYERS["city"], where="NAME='Spokane'",
                                                                        fields="NAME")])
    # Tracts that really share ground with the city, not ones that only touch its edge.
    city_m = transform(to_m, city).buffer(-30)
    chosen = {g: f for g, f in county.items() if transform(to_m, shape(f["geometry"])).intersects(city_m)}

    year = None
    for y in range(date.today().year, date.today().year - 4, -1):
        try:
            acs = census(f"{y}/acs/acs5", [v + "E" for v in ACS_VARS] + [v + "M" for v in ACS_VARS])
            year = y
            break
        except RuntimeError as error:
            if "404" not in str(error):
                raise
    if not year:
        raise RuntimeError("no ACS 5-year release found")
    try:   # optional: the tract layer saves without it
        car_rows = census(f"{year}/acs/acs5", [v + "E" for v in CAR_VARS + BED_VARS] + [v + "M" for v in CAR_VARS + BED_VARS])
    except Exception as error:  # noqa: BLE001
        print(f"Vehicles and bedrooms by tenure skipped: {error}")
        car_rows = {}
    dec20 = census("2020/dec/pl", ["P1_001N"])
    dec10 = census("2010/dec/sf1", ["P001001"])
    pop10 = pop2010_on_2020(fetch(TRACT_REL, raw=True, timeout=120).decode("utf-8", "replace"),
                            {g: float(r["P001001"]) for g, r in dec10.items()})

    out, values = [], {k: [] for k in MEASURES}
    for geoid, f in sorted(chosen.items()):
        props = {"geoid": geoid, "name": f["properties"]["NAME"].replace("Census Tract", "Census tract")}
        m = acs_measures(acs.get(geoid, {}))
        pop20 = num(dec20.get(geoid, {}), "P1_001N")
        land_sq_mi = (f["properties"].get("AREALAND") or 0) / (MILE ** 2)
        m["density"] = ((pop20 / land_sq_mi) if pop20 is not None and land_sq_mi > 0.05 else None, None)
        before = pop10.get(geoid)
        m["popChange"] = (((pop20 - before) / before) if pop20 is not None and before and before > 50 else None, None)
        # Households (occupied homes, B25003_001), not shaded on the map: they're
        # shared out to neighborhoods and districts for the chart builder's map (issue 217).
        households = num(acs.get(geoid, {}), "B25003_001E")
        if households is not None:
            props["households"] = int(round(households))
        props.update(cars(car_rows.get(geoid, {})))
        props.update(beds(car_rows.get(geoid, {})))
        for key, (estimate, moe) in m.items():
            props[key] = None if estimate is None else round(estimate, 4)
            if moe is not None:
                props[key + "Moe"] = round(moe, 4)
            if estimate is not None and not reliable(estimate, moe):
                props.setdefault("lowReliability", []).append(key)
            values[key].append(estimate)
        out.append(feature(simplified(shape(f["geometry"]), 8), props))

    # The same figures for the City of Spokane as a whole, for the project
    # page's "this tract vs. Spokane" table (#88). Optional: if the Census
    # doesn't answer, the tract layer still saves without them.
    try:
        city_figures = city_measures(year)
    except Exception as error:  # noqa: BLE001
        print(f"City-wide Census figures skipped: {error}")
        city_figures = None

    breaks = {k: [round(b, 4) for b in quantile_breaks(v)] for k, v in values.items()}
    measures = {k: {"label": label, "unit": unit, "scale": scale, "breaks": breaks[k],
                    "tracts": sum(1 for v in values[k] if v is not None)}
                for k, (label, unit, _dec, scale) in MEASURES.items()}
    return out, {"title": "Census tracts", "minFeatures": 50,
                 "source": f"U.S. Census Bureau, American Community Survey {year - 4}–{year} 5-year estimates; "
                           "2010 and 2020 Census",
                 "sourceUrl": "https://data.census.gov/", "vintage": f"ACS {year - 4}–{year}",
                 "acsYear": year, "measures": measures,
                 "cars": "carsOwn and carsRent: owner and renter homes with 0, 1, 2, 3, 4, and 5 or more vehicles "
                         "available, with margins of error (ACS table B25044)" if car_rows else None,
                 "beds": "bedsRent: renter homes with no bedroom, 1, 2, 3, 4, and 5 or more bedrooms, with margins of error "
                         "(ACS table B25042)" if car_rows else None,
                 **({"city": city_figures} if city_figures else {})}


SPOKANE_PLACE = "67000"   # City of Spokane's Census place code (FIPS 5367000)
CITY_KEYS = ("renterShare", "medianRent", "rentBurden", "medianIncome", "poverty", "popChange")


def city_measures(year, ask=None):
    """The CITY_KEYS figures for the City of Spokane: {key: value}, each only
    when the estimate is reliable."""
    ask = ask or census
    acs = ask(f"{year}/acs/acs5", [v + "E" for v in ACS_VARS] + [v + "M" for v in ACS_VARS], place=SPOKANE_PLACE)
    row = acs.get(SPOKANE_PLACE) or {}
    if "spokane city" not in (row.get("NAME") or "").lower():
        raise RuntimeError(f"place {SPOKANE_PLACE} is {row.get('NAME')!r}, not Spokane city")
    out = {}
    for key, (estimate, moe) in acs_measures(row).items():
        if key in CITY_KEYS and estimate is not None and reliable(estimate, moe):
            out[key] = round(estimate, 4)
    pop20 = num(ask("2020/dec/pl", ["P1_001N"], place=SPOKANE_PLACE).get(SPOKANE_PLACE, {}), "P1_001N")
    pop10 = num(ask("2010/dec/sf1", ["P001001"], place=SPOKANE_PLACE).get(SPOKANE_PLACE, {}), "P001001")
    if pop20 and pop10:
        out["popChange"] = round((pop20 - pop10) / pop10, 4)
    return out


def tract_shapes_for(geoids):
    county = county_tracts()
    missing = sorted(set(geoids) - set(county))
    if missing:
        raise RuntimeError(f"tracts not found in TIGERweb: {missing}")
    return [feature(simplified(shape(county[g]["geometry"]), 8), {"geoid": g}) for g in sorted(geoids)]


def oz2_geoids(xlsx_bytes):
    import openpyxl
    book = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True, data_only=True)
    found = set()
    for sheet in book.worksheets:
        for row in sheet.iter_rows(values_only=True):
            for cell in row:
                text = str(cell or "").strip()
                if len(text) == 11 and text.isdigit() and text.startswith(STATE + COUNTY):
                    found.add(text)
    return found


def oz2():
    geoids = oz2_geoids(fetch(OZ2_LIST, raw=True, timeout=180))
    if not geoids:
        raise RuntimeError("no Spokane County tracts in the OZ 2.0 list")
    return tract_shapes_for(geoids), {
        "title": "Opportunity Zones (from Jan. 1, 2027)", "effective": "2027-01-01",
        "source": "U.S. Treasury / CDFI Fund, Opportunity Zone 2.0 designations (Nov. 2026)",
        "sourceUrl": OZ2_LIST, "vintage": "OZ 2.0, effective Jan. 1, 2027 through Dec. 31, 2036", "minFeatures": 1}


def qct():
    """The newest year HUD has published: next year's list if it's out, else this year's."""
    this_year = date.today().year
    for year in (this_year + 1, this_year, this_year - 1):
        url = QCT.format(name=f"QUALIFIED_CENSUS_TRACTS_{year}")
        try:
            info = fetch(url, {"f": "json"})
        except RuntimeError:
            continue
        if info.get("error") or not info.get("fields"):
            continue
        rows = arcgis_features(url, where=f"STATE='{STATE}' AND COUNTY='{COUNTY}'", fields="GEOID")
        if not rows:
            continue
        out = [feature(simplified(shape(f["geometry"]), 8), {"geoid": f["properties"]["GEOID"], "year": year})
               for f in rows]
        return sorted(out, key=lambda f: f["properties"]["geoid"]), {
            "title": f"HUD Qualified Census Tracts ({year})", "year": year,
            "source": f"U.S. Department of Housing and Urban Development, {year} Qualified Census Tracts",
            "sourceUrl": url, "vintage": str(year), "minFeatures": 5}
    raise RuntimeError("no HUD QCT layer found for the last three years")


HOLC_CATEGORY = {"A": "Best", "B": "Still desirable", "C": "Declining", "D": "Hazardous"}


def holc():
    try:
        raw = fetch(HOLC)
        rows = raw.get("features") or []
        source_url = HOLC
    except RuntimeError:
        rows = arcgis_features(HOLC_FALLBACK, where="city='Spokane' AND state='WA'", fields="grade,label")
        source_url = HOLC_FALLBACK
    out = []
    for f in rows:
        p = f.get("properties") or {}
        grade = (p.get("grade") or p.get("holc_grade") or "").strip().upper()[:1]
        if grade not in HOLC_CATEGORY or not f.get("geometry"):
            continue
        out.append(feature(simplified(shape(f["geometry"]), 3), {
            "grade": grade, "label": (p.get("label") or p.get("holc_id") or "").strip(),
            "category": HOLC_CATEGORY[grade]}))
    return sorted(out, key=lambda f: (f["properties"]["grade"], f["properties"]["label"])), {
        "title": "1938 HOLC grades", "minFeatures": 30,
        "source": "Mapping Inequality, Digital Scholarship Lab, University of Richmond (CC BY-NC)",
        "sourceUrl": source_url, "vintage": "1938"}


def transit():
    """Frequent routes as lines, and the 1/4-mile area around frequent stops.

    Uses the same rule and stops as the transit filter (site_facts), so the
    shaded area matches "within 1/4 mile of frequent transit"."""
    archive, problem = None, None
    for attempt in range(3):
        try:
            request = urllib.request.Request(site_facts.GTFS_URL, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=120) as response:
                body, kind, final = response.read(), response.headers.get("Content-Type"), response.geturl()
            if not body.startswith(b"PK"):
                snippet = body[:160].decode("utf-8", "replace").replace("\n", " ")
                raise RuntimeError(f"not a zip ({kind}, {len(body)} bytes, from {final}): {snippet}")
            archive = zipfile.ZipFile(io.BytesIO(body))
            break
        except Exception as error:  # noqa: BLE001 - STA's site sometimes answers with a web page
            problem = error
            time.sleep(10 * (attempt + 1))
    if archive is None:
        # No schedule today. With no transit file yet, draw just the 1/4-mile
        # area from the stops the daily build already keeps (the same ones the
        # transit filter uses); otherwise keep last month's file, routes and all.
        stops = site_facts.load_stops()
        if os.path.exists(os.path.join(OUT_DIR, "transit.geojson")) or len(stops) < 10:
            raise RuntimeError(f"schedule download failed ({problem}); kept the last good file")
        circles = [transform(to_m, Point(s["lng"], s["lat"])).buffer(MILE / 4, quad_segs=12) for s in stops]
        area = transform(to_deg, unary_union(circles).simplify(5))
        return [feature(area, {"part": "area"})], {
            "title": "Frequent transit", "source": "Spokane Transit Authority schedule (GTFS); "
            "15-minute-or-better midday service", "sourceUrl": site_facts.GTFS_URL,
            "stops": len(stops), "routes": [], "note": f"routes not drawn: {problem}"}
    day, stops = site_facts.frequent_stops(archive)
    if len(stops) < 10:
        raise RuntimeError(f"only {len(stops)} frequent stops")
    names = {r["route_id"]: (r.get("route_short_name") or r.get("route_long_name") or r["route_id"]).strip()
             for r in site_facts._rows(archive, "routes.txt")}
    frequent = {n for s in stops for n in s["routes"]}
    _day, running = site_facts.service_day(archive, date.today())
    shape_counts = {}
    for t in site_facts._rows(archive, "trips.txt"):
        name = names.get(t["route_id"])
        if name in frequent and t.get("service_id") in running and t.get("shape_id"):
            shape_counts.setdefault((name, t.get("direction_id") or "0"), Counter())[t["shape_id"]] += 1
    wanted = {c.most_common(1)[0][0]: route for (route, _d), c in shape_counts.items()}
    points = {}
    for r in site_facts._rows(archive, "shapes.txt"):
        if r["shape_id"] in wanted:
            points.setdefault(r["shape_id"], []).append(
                (int(r["shape_pt_sequence"]), float(r["shape_pt_lon"]), float(r["shape_pt_lat"])))
    lines = {}
    for sid, pts in points.items():
        pts.sort()
        lines.setdefault(wanted[sid], []).append(LineString([(x, y) for _s, x, y in pts]))
    # Lines are simplified as lines: simplified() buffers, which turns a line
    # into an empty polygon (the routes were blank until issue 106).
    out = [feature(transform(to_deg, transform(to_m, unary_union(parts)).simplify(5)), {"part": "route", "route": route})
           for route, parts in sorted(lines.items())]
    circles = [transform(to_m, Point(s["lng"], s["lat"])).buffer(MILE / 4, quad_segs=12) for s in stops]
    area = transform(to_deg, unary_union(circles).simplify(5))
    out.insert(0, feature(area, {"part": "area"}))
    return out, {"title": "Frequent transit", "minFeatures": 3,
                 "source": "Spokane Transit Authority schedule (GTFS); 15-minute-or-better midday service",
                 "sourceUrl": site_facts.GTFS_URL, "vintage": day.isoformat(), "stops": len(stops),
                 "routes": sorted(lines)}


# -- high-performance transit lines (issue 106) --------------------------------

# STA's named lines, by route number. Planned lines are drawn along the
# route they replace or upgrade; STA hasn't published final alignments.
HPT_LINES = [
    ("1", "City Line", "open", "Bus rapid transit, opened 2023"),
    ("4", "Monroe-Regal Line", "open", "High-performance transit, opened 2019"),
    ("9", "Sprague Line", "open", "High-performance transit, opened 2024"),
    ("25", "Division Street BRT", "planned", "Bus rapid transit, planned to open 2030; drawn along today's Route 25"),
    ("33", "Wellesley Line", "planned", "Upgrade of Route 33, planned 2027–30; drawn along today's route"),
]


def hpt():
    """The named lines, from the route shapes the transit layer already drew
    from STA's schedule (so it runs after transit and needs no download)."""
    with open(os.path.join(OUT_DIR, "transit.geojson"), encoding="utf-8") as handle:
        routes = {f["properties"].get("route"): f for f in json.load(handle)["features"]
                  if f["properties"].get("part") == "route"}
    out = []
    for route, name, status, note in HPT_LINES:
        f = routes.get(route)
        if f and f["geometry"]["type"] in ("LineString", "MultiLineString"):
            out.append(feature(shape(f["geometry"]), {"route": route, "name": name, "status": status, "note": note}))
    if not any(f["properties"]["status"] == "open" for f in out):
        raise RuntimeError("no open lines in transit.geojson; kept the last good file")
    return out, {"title": "High-performance transit lines", "minFeatures": 3,
                 "source": "Spokane Transit Authority schedule (GTFS) for today's routes; STA plans for "
                           "Division Street BRT and the Wellesley Line",
                 "sourceUrl": "https://www.spokanetransit.com/divisionbrt",
                 "lines": [f["properties"]["name"] for f in out],
                 "missing": [n for r, n, _s, _n in HPT_LINES if r not in routes]}


# -- environment (issue 106) ---------------------------------------------------

def ehd_row(props):
    """(geoid, rank 1-10, highly impacted) from one row of DOH's extract, or
    None. The tract number comes as a float (53063000100.0)."""
    raw = props.get("CensusTract2020")
    try:
        geoid = f"{int(float(raw)):011d}"
        rank = int(round(float(props.get("Cumulative_EHD_Rank"))))
    except (TypeError, ValueError):
        return None
    if not 1 <= rank <= 10:
        return None
    flag = str(props.get("HighlyImpacted") or "").strip().lower() in ("yes", "y", "true", "1", "highly impacted")
    return geoid, rank, flag


def ehd():
    """DOH's rank for each tract on the map's Census layer, drawn with that
    layer's own shapes (tracts.geojson), so the two line up exactly."""
    with open(os.path.join(OUT_DIR, "tracts.geojson"), encoding="utf-8") as handle:
        ours = {f["properties"]["geoid"]: f for f in json.load(handle)["features"]}
    lo, hi = int(f"{STATE}{COUNTY}000000"), int(f"{STATE}{COUNTY}999999")
    rows = fetch(EHD + "/query", {"where": f"CensusTract2020 >= {lo} AND CensusTract2020 <= {hi}",
                                  "outFields": "CensusTract2020,Cumulative_EHD_Rank,HighlyImpacted",
                                  "returnGeometry": "false", "f": "json"}, timeout=120)
    if rows.get("error"):
        raise RuntimeError(f"EHD: {rows['error']}")
    ranks = {}
    for r in rows.get("features") or []:
        got = ehd_row(r.get("attributes") or {})
        if got:
            ranks[got[0]] = got[1:]
    out = []
    for geoid, f in sorted(ours.items()):
        if geoid not in ranks:
            continue
        rank, flag = ranks[geoid]
        out.append({"type": "Feature", "geometry": f["geometry"], "properties": {
            "geoid": geoid, "name": f["properties"].get("name", ""), "rank": rank, **({"impacted": True} if flag else {})}})
    if len(out) < 0.9 * len(ours):
        raise RuntimeError(f"only {len(out)} of {len(ours)} tracts have a DOH rank; kept the last good file")
    return out, {"title": "Environmental health disparities", "minFeatures": 50, "draft": EHD_DRAFT,
                 "source": "Washington State Department of Health, Environmental Health Disparities Map, version 3"
                           + (" (draft)" if EHD_DRAFT else ""),
                 "sourceUrl": EHD_PAGE, "vintage": "Version 3.0, 2026",
                 "measures": {"rank": {"label": "Environmental health disparities", "unit": "rank",
                                       "breaks": [2, 4, 6, 8], "tracts": len(out)}}}


def heat_breaks(values):
    """Four breaks for heat, centered on the area average (0): out to the
    80th percentile of how far block groups sit from it, in whole degrees,
    so the middle class is always 'about average'."""
    spread = sorted(abs(v) for v in values if v is not None)
    if len(spread) < 5:
        return []
    top = max(2, round(spread[int(0.8 * (len(spread) - 1))]))
    inner = max(1, round(top / 3))
    return [-top, -inner, inner, top]


def tes_rows(zip_bytes):
    """The block groups in Spokane County out of American Forests' state zip."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        names = [n for n in z.namelist() if n.lower().endswith((".geojson", ".json"))]
        if not names:
            raise RuntimeError(f"no GeoJSON in the Tree Equity Score zip ({z.namelist()[:5]})")
        data = json.loads(z.read(names[0]).decode("utf-8"))
    prefix = f"{STATE}{COUNTY}"
    return [f for f in data.get("features") or []
            if str((f.get("properties") or {}).get("GEOID", "")).zfill(12).startswith(prefix) and f.get("geometry")]


def num_or_none(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def trees():
    """Tree canopy (share of the ground under trees) and summer heat (degrees
    above or below the urban area's average) for block groups in the city."""
    body, year = None, None
    for y in (date.today().year + 1, date.today().year, date.today().year - 1, date.today().year - 2):
        try:
            body, year = fetch(TES.format(year=y), raw=True, timeout=300), y
            break
        except RuntimeError:
            continue
    if body is None:
        raise RuntimeError("no Tree Equity Score download found for the last few years")
    city = unary_union([shape(f["geometry"]) for f in arcgis_features(LAYERS["city"], where="NAME='Spokane'",
                                                                        fields="NAME")])
    city_m = transform(to_m, city).buffer(-30)
    out, canopy, heat = [], [], []
    for f in tes_rows(body):
        geom = shape(f["geometry"])
        if not transform(to_m, geom).intersects(city_m):
            continue
        p = f["properties"]
        c, h = num_or_none(p.get("treecanopy")), num_or_none(p.get("temp_diff"))
        if c is not None and c > 1.5:   # a percentage, not a share
            c /= 100
        out.append(feature(simplified(geom, 6), {
            "geoid": str(p["GEOID"]).zfill(12),
            "canopy": None if c is None else round(c, 3), "heat": None if h is None else round(h, 1)}))
        canopy.append(c)
        heat.append(h)
    return sorted(out, key=lambda f: f["properties"]["geoid"]), {
        "title": "Tree canopy and summer heat", "minFeatures": 100,
        "source": f"Tree Equity Score. {year}. American Forests",
        "sourceUrl": TES_PAGE, "vintage": str(year),
        "measures": {
            "canopy": {"label": "Tree canopy", "unit": "share",
                       "breaks": [round(b, 3) for b in quantile_breaks(canopy)], "areas": sum(v is not None for v in canopy)},
            "heat": {"label": "Summer heat", "unit": "degrees", "breaks": heat_breaks(heat),
                     "areas": sum(v is not None for v in heat)}}}


# -- wildfire (issue #56) -------------------------------------------------------

HAZARD_LEVELS = ["Very low", "Low", "Moderate", "High", "Very high"]


def hazard_rank(text):
    """DNR's rating ('HIGH', or a label like 'HIGH: < 2% (1 in 50 chance)')
    -> 0 (very low) to 4 (very high); None for anything else."""
    t = " ".join(str(text or "").upper().replace("_", " ").split())
    for rank, word in ((4, "VERY HIGH"), (0, "VERY LOW"), (3, "HIGH"), (2, "MODERATE"), (1, "LOW")):
        if t.startswith(word):
            return rank
    return None


def wui_kind(text):
    """'Wildland Urban Intermix' -> 'intermix'; 'WUI Interface' -> 'interface';
    'Non-WUI' or blank -> None."""
    t = str(text or "").lower()
    if not t.strip() or "non" in t.replace("-", " ").split() or t.startswith("non") or "not " in t:
        return None
    if "intermix" in t:
        return "intermix"
    if "interface" in t or "wui" in t:
        return "interface"
    return None


def city_area(margin_m=0):
    """The city limits (lng/lat), grown by margin_m metres."""
    city = unary_union([shape(f["geometry"]) for f in arcgis_features(LAYERS["city"], where="NAME='Spokane'",
                                                                        fields="NAME")])
    return transform(to_deg, transform(to_m, city).buffer(margin_m)) if margin_m else city


def envelope(geom):
    x0, y0, x1, y1 = geom.bounds
    return {"geometry": f"{x0:.5f},{y0:.5f},{x1:.5f},{y1:.5f}", "geometryType": "esriGeometryEnvelope",
            "inSR": "4326", "spatialRel": "esriSpatialRelIntersects"}


def wildfire_hazard():
    """DNR's hazard ratings in and around the city, merged into one shape per
    rating and clipped to the city plus a mile (projects are all inside; the
    mile shows the hills and canyons just past the edge)."""
    area = city_area(MILE)
    rows = arcgis_features(DNR_HAZARD, fields="HAZARD_RATING,UPDATED_DATE,APPROVEDBYSTATE", extra=envelope(area))
    groups, updated, approved, unknown = {}, [], 0, Counter()
    for f in rows:
        p = f.get("properties") or {}
        rank = hazard_rank(p.get("HAZARD_RATING"))
        if rank is None or not f.get("geometry"):
            unknown[str(p.get("HAZARD_RATING"))] += 1
            continue
        groups.setdefault(rank, []).append(transform(to_m, shape(f["geometry"])).buffer(0))  # DNR's rings can self-touch
        if isinstance(p.get("UPDATED_DATE"), (int, float)):
            updated.append(p["UPDATED_DATE"])
        approved += (str(p.get("APPROVEDBYSTATE") or "").upper() == "Y")
    if len(unknown) > 2 or sum(unknown.values()) > len(rows) / 10:
        raise RuntimeError(f"unrecognized hazard ratings: {dict(unknown.most_common(5))}")
    area_m = transform(to_m, area)
    out = []
    for rank, parts in sorted(groups.items()):
        merged = transform(to_deg, unary_union(parts).buffer(0).intersection(area_m))
        if merged.is_empty:
            continue
        merged = simplified(merged, 8)
        out.append(feature(merged, {"rank": rank, "rating": HAZARD_LEVELS[rank]}))
    vintage = (datetime.fromtimestamp(max(updated) / 1000, timezone.utc).date().isoformat() if updated else "")
    return out, {
        "title": "Wildfire hazard" + (" (draft)" if HAZARD_DRAFT else ""), "draft": HAZARD_DRAFT,
        "source": ("Draft, " if HAZARD_DRAFT else "") + "Washington State Department of Natural Resources, "
                  "Wildfire Hazard and Risk Map (SB 6120), hazard by neighborhood aggregation unit",
        "sourceUrl": DNR_HAZARD, "pageUrl": DNR_HAZARD_PAGE, "vintage": vintage, "units": len(rows),
        "approvedByState": approved, "levels": HAZARD_LEVELS, "minFeatures": 2}


def palette_from_legend(legend):
    """DNR's legend for the WUI raster -> {(r, g, b): kind} for the interface
    and intermix classes (urban, wildlands and non-buildable are left out).
    Each swatch is a small base64 PNG; its most common opaque color is the class's."""
    import base64
    from PIL import Image
    out = {}
    for layer in legend.get("layers") or []:
        for item in layer.get("legend") or []:
            kind = wui_kind(item.get("label"))
            if not kind or not item.get("imageData"):
                continue
            img = Image.open(io.BytesIO(base64.b64decode(item["imageData"]))).convert("RGBA")
            colors = Counter(px[:3] for px in img.getdata() if px[3] > 200)
            if colors:
                out[colors.most_common(1)[0][0]] = kind
    return out


def raster_shapes(img, bounds, palette, tolerance=24):
    """Traces a classified map image (lng/lat bounds, one pixel = one cell)
    into {kind: geometry in lng/lat}. A pixel belongs to the class whose
    color is closest, if within the tolerance (edges can be blended)."""
    from shapely.geometry import box
    img = img.convert("RGBA")
    w, h = img.size
    x0, y0, x1, y1 = bounds
    dx, dy = (x1 - x0) / w, (y1 - y0) / h
    px = img.load()
    cache, cells = {}, {}

    def kind_of(c):
        if c not in cache:
            best = min(palette, key=lambda p: sum(abs(a - b) for a, b in zip(p, c[:3])), default=None)
            cache[c] = (palette[best] if best is not None and c[3] > 128
                        and sum(abs(a - b) for a, b in zip(best, c[:3])) <= tolerance else None)
        return cache[c]

    for row in range(h):
        top = y1 - row * dy
        run_kind, start = None, 0
        for col in range(w + 1):
            k = kind_of(px[col, row]) if col < w else None
            if k != run_kind:
                if run_kind:
                    cells.setdefault(run_kind, []).append(box(x0 + start * dx, top - dy, x0 + col * dx, top))
                run_kind, start = k, col
    return {k: unary_union(parts) for k, parts in cells.items()}


def wui():
    """DNR's 2019 Washington Wildland-Urban Interface map (WA-WUI), the map
    the state's WUI code uses (WAC 51-55-0300). DNR publishes it only as an
    image service, so this draws it over the city (plus a mile) at about
    20 m a pixel and traces the interface and intermix classes into shapes."""
    from PIL import Image
    palette = palette_from_legend(fetch(DNR_WUI + "/legend", {"f": "json"}))
    if sorted(set(palette.values())) != ["interface", "intermix"]:
        raise RuntimeError(f"expected interface and intermix in DNR's legend, got {palette}")
    area = city_area(MILE)
    x0, y0, x1, y1 = area.bounds
    w = int(math.ceil((x1 - x0) * M_PER_DEG_LNG / 20))
    h = int(math.ceil((y1 - y0) * M_PER_DEG_LAT / 20))
    if max(w, h) > 4000:
        raise RuntimeError(f"image would be {w} x {h}")
    body = fetch(DNR_WUI + "/export", {
        "bbox": f"{x0},{y0},{x1},{y1}", "bboxSR": "4326", "imageSR": "4326", "size": f"{w},{h}",
        "layers": "show:0", "format": "png32", "transparent": "true", "dpi": "96", "f": "image"}, raw=True, timeout=180)
    if not body.startswith(b"\x89PNG"):
        raise RuntimeError(f"DNR sent no image: {body[:160]!r}")
    img = Image.open(io.BytesIO(body))
    if img.size != (w, h):
        raise RuntimeError(f"asked for {w} x {h}, got {img.size}")
    shapes = raster_shapes(img, (x0, y0, x1, y1), palette)
    area_m = transform(to_m, area)
    square = {"join_style": 2, "mitre_limit": 2.0}  # square corners: pixel edges stay cheap

    def tidy(geom, min_m2=30000):
        # Close 40 m gaps and drop 40 m slivers (traced pixel edges), then
        # drop pieces and holes under 3 hectares.
        g = geom.buffer(40, **square).buffer(-80, **square).buffer(40, **square)
        parts = [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and p.area >= min_m2]
        return unary_union([Polygon(p.exterior, [h for h in p.interiors if Polygon(h).area >= min_m2]) for p in parts])

    mix = tidy(transform(to_m, shapes.get("intermix", Polygon())).buffer(0).intersection(area_m))
    face = tidy(transform(to_m, shapes.get("interface", Polygon())).buffer(0).intersection(area_m).difference(mix))
    out = [feature(transform(to_deg, g.simplify(25, preserve_topology=True)), {"kind": kind})
           for kind, g in (("interface", face), ("intermix", mix)) if not g.is_empty]
    return out, {"title": "Wildland-urban interface",
                 "source": "Washington State Department of Natural Resources, Washington Wildland-Urban Interface map "
                           "(WA-WUI, 2019), traced from DNR's image service at about 20 m and smoothed to about 40 m",
                 "sourceUrl": DNR_WUI, "vintage": "2019", "minFeatures": 1}


BUILDERS = {
    "city-limits": city_limits, "historic-districts": historic_districts, "mfte": mfte, "centers": centers,
    "zoning": zoning, "tracts": tracts, "oz2": oz2, "qct": qct, "holc": holc, "transit": transit, "hpt": hpt,
    "wildfire-hazard": wildfire_hazard, "wui": wui, "ehd": ehd, "trees": trees,
    "impact-fees": impact_fees, "zips": zips,
}


# ---- writing ------------------------------------------------------------------

def inside_area(features):
    for f in features:
        coords = f["geometry"]["coordinates"]
        flat = coords
        while flat and isinstance(flat[0], list) and flat[0] and isinstance(flat[0][0], list):
            flat = [pt for part in flat for pt in part]
        for x, y in flat:
            if not (AREA[0] <= x <= AREA[2] and AREA[1] <= y <= AREA[3]):
                return False
    return True


def write_layer(name, features, info, meta):
    if len(features) < info.pop("minFeatures", 1):
        raise RuntimeError(f"only {len(features)} features; kept the last good file")
    if not inside_area(features):
        raise RuntimeError("shapes fall outside the Spokane area; kept the last good file")
    text = json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"), sort_keys=True)
    path = os.path.join(OUT_DIR, f"{name}.geojson")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    meta[name] = {**info, "file": f"{name}.geojson", "features": len(features), "bytes": len(text),
                  "fetched": date.today().isoformat()}


def city_shares(meta, out_dir=OUT_DIR):
    """Each designated area's share of the city's land, for the Stats page
    ("Opportunity Zones cover 9% of the city"). Worked out from the files
    already written, in metres, clipped to the city limits."""
    def load(name):
        with open(os.path.join(out_dir, f"{name}.geojson"), encoding="utf-8") as handle:
            return [f for f in json.load(handle)["features"]]
    try:
        city = transform(to_m, unary_union([shape(f["geometry"]) for f in load("city-limits")]))
    except (OSError, ValueError, KeyError):
        return
    shares = {}
    parts = {
        "historic": ("historic-districts", None), "oz": ("oz2", None), "qct": ("qct", None),
        "stia": ("mfte", lambda p: p.get("area") == "STIA"), "ahea": ("mfte", lambda p: p.get("area") == "AHEA"),
        "wui": ("wui", None),
    }
    for key, (name, keep) in parts.items():
        try:
            shapes = [shape(f["geometry"]) for f in load(name) if not keep or keep(f["properties"])]
        except (OSError, ValueError, KeyError):
            continue
        if shapes:
            area = transform(to_m, unary_union(shapes)).buffer(0).intersection(city).area
            shares[key] = round(area / city.area, 4)
    meta["_cityShare"] = shares


def area_households(meta, out_dir=OUT_DIR, boundaries="boundaries.geojson"):
    """Households in each neighborhood council and council district, for the
    chart builder's map (homes per 1,000 households, issue 217). Each tract's
    households are shared out by how much of its land falls in the area: an
    estimate, as good as the assumption that a tract's homes are spread evenly."""
    try:
        with open(os.path.join(out_dir, "tracts.geojson"), encoding="utf-8") as handle:
            tracts = [(transform(to_m, shape(f["geometry"])).buffer(0), f["properties"].get("households"))
                      for f in json.load(handle)["features"]]
        with open(boundaries, encoding="utf-8") as handle:
            areas = json.load(handle)["features"]
    except (OSError, ValueError, KeyError):
        return
    tracts = [(g, h) for g, h in tracts if h is not None and g.area > 0]
    if not tracts:
        return
    out = {"hoods": {}, "districts": {}}
    for f in areas:
        kind, name = f["properties"].get("kind"), f["properties"].get("name")
        if kind not in ("hood", "district") or name is None:
            continue
        area = transform(to_m, shape(f["geometry"])).buffer(0)
        total = sum(h * g.intersection(area).area / g.area for g, h in tracts if g.intersects(area))
        out["hoods" if kind == "hood" else "districts"][str(name)] = int(round(total))
    meta["_households"] = {**out, "vintage": (meta.get("tracts") or {}).get("vintage"),
                           "source": "U.S. Census Bureau, American Community Survey 5-year estimates (households, "
                                     "B25003), shared out from Census tracts by land area"}


def main(names):
    if shape is None:
        sys.exit("layers.py needs shapely: pip install shapely openpyxl pillow")
    os.makedirs(OUT_DIR, exist_ok=True)
    try:
        with open(META_PATH, encoding="utf-8") as handle:
            meta = json.load(handle)
    except (OSError, ValueError):
        meta = {}
    failed = []
    for name in names or BUILDERS:
        started = time.time()
        try:
            features, info = BUILDERS[name]()
            write_layer(name, features, info, meta)
            meta[name].pop("error", None)
            print(f"ok   {name}: {len(features)} features, {meta[name]['bytes'] / 1024:.0f} KB "
                  f"({time.time() - started:.0f}s)")
        except Exception as error:  # noqa: BLE001 - one layer never sinks the others
            failed.append(name)
            entry = meta.setdefault(name, {})
            entry["error"] = clean(f"{type(error).__name__}: {error}")[:400]
            entry["errorOn"] = date.today().isoformat()
            print(f"FAIL {name}: {entry['error']}")
    city_shares(meta)
    area_households(meta)
    meta["_updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(META_PATH, "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=1, sort_keys=True)
        handle.write("\n")
    # A failed layer keeps its old file, so the run still succeeds; the error
    # is in meta.json and the log. Fail the run only if nothing worked.
    return 1 if failed and len(failed) == len(names or BUILDERS) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
