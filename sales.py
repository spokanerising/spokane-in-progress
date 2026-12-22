"""Home sales and buyers for the Development Atlas (issue 336, step 3). Standard library only.

  python3 sales.py --sales    data/sales.json: every sale the county recorded in the
                              last 12 months inside the city's box, one row each
                              [lng, lat, price, kind, date, parcelPermit]. kind: "h" house,
                              "s" two to four homes on a lot, "c" condo. A deed that
                              covers several parcels has no price per home, so it is
                              left out (a bulk sale), as are sales under $100,000.
                              parcelPermit = 1 only for a same-parcel permit since
                              2021 by the sale date. Proximity is counted separately.
  python3 sales.py --history  data/sales-history.json: the same rows for every year since
                              2021, so evidence.py can test the model on sales it
                              hasn't seen. Not read by the site.
  python3 sales.py --buyers   data/buyers.json: the 30-year mortgage rate (Freddie
                              Mac's weekly survey) and the city's households by
                              income (Census ACS 1-year, B19001, with margins), and
                              median gross rent for all homes vs. homes built since 2020 (B25111).

Source: Spokane County Assessor, OpenData/Property sales layers (one per year). These
layers carry no home size or year built (home_sizes.py reads those from the county's parcel
pages), so there is no price per square foot and a permit does not establish completion. Runs monthly on GitHub
(market.yml). A source that fails keeps the last good file.
"""
import csv
import io
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from datetime import date, datetime, timedelta

import net
import parcel_facts
import site_facts

SALES_OUT = os.path.join("data", "sales.json")
HISTORY_OUT = os.path.join("data", "sales-history.json")
HISTORY_FROM = "2021-01-01"
BUYERS_OUT = os.path.join("data", "buyers.json")
BOX = (-117.53, 47.58, -117.30, 47.77)   # the city of Spokane and a little around it
KIND = {"11": "h", "12": "s", "14": "c"}  # Washington land-use codes: one home, 2-4 homes, condominium
MIN_PRICE = 100000
NEW_SINCE = "2021-01-01"
NEAR_M = 20
UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
PMMS = ["https://www.freddiemac.com/pmms/docs/PMMS_history.csv",
        "https://www.freddiemac.com/pmms/docs/historicalweeklydata.xlsx"]
KEY = os.environ.get("CENSUS_API_KEY", "").strip()
B19001 = [(0, 10000), (10000, 15000), (15000, 20000), (20000, 25000), (25000, 30000), (30000, 35000), (35000, 40000),
          (40000, 45000), (45000, 50000), (50000, 60000), (60000, 75000), (75000, 100000), (100000, 125000),
          (125000, 150000), (150000, 200000), (200000, None)]


def get(url, timeout=120):
    with net.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


# ---- sales ---------------------------------------------------------------------

def centroid(geom):
    """The average of the outer ring's corners: close enough to place a lot."""
    rings = (geom or {}).get("rings") or []
    if not rings or not rings[0]:
        return None
    ring = rings[0][:-1] if len(rings[0]) > 1 and rings[0][0] == rings[0][-1] else rings[0]
    return [round(sum(p[0] for p in ring) / len(ring), 5), round(sum(p[1] for p in ring) / len(ring), 5)]


def fetch_layer(layer, since, post=site_facts.post_json):
    """Every sale in one yearly layer since a date, inside the box, page by page."""
    out, offset = [], 0
    while True:
        page = post(f"{parcel_facts.OPEN_PROPERTY}/{layer}/query", {
            "where": f"gross_sale_price > 0 AND document_date >= DATE '{since}'",
            "geometry": ",".join(map(str, BOX)), "geometryType": "esriGeometryEnvelope", "inSR": "4326",
            "spatialRel": "esriSpatialRelIntersects", "outFields": "Parcel,excise_nbr,gross_sale_price,prop_use_code,document_date",
            "returnGeometry": "true", "outSR": "4326", "geometryPrecision": "5", "maxAllowableOffset": "0.0001",
            "orderByFields": "OBJECTID", "resultOffset": str(offset), "resultRecordCount": "2000", "f": "json"}, timeout=120)
        feats = page.get("features") or []
        out += feats
        if not feats or not page.get("exceededTransferLimit"):
            return out
        offset += len(feats)


def tidy(features, since, excluded=None):
    """Group before filtering so a nonresidential parcel still disqualifies a bulk deed.
    Each excluded input row counts once. A conflicting repeat has no reliable price or kind.
    """
    counts = excluded if excluded is not None else {}
    counts.update(dict.fromkeys(("missingDeed", "missingParcel", "bulk", "duplicate", "conflict",
                                 "unknownKind", "invalidPrice", "belowFloor", "date", "geometry"), 0))
    deeds = {}
    for f in features:
        a = f.get("attributes") or {}
        deed = str(a.get("excise_nbr") or "").strip()
        if not deed:
            counts["missingDeed"] += 1
            continue
        pin = str(a.get("Parcel") or "").strip()
        deeds.setdefault(deed, {}).setdefault(pin, []).append(f)
    rows = []
    for parcels in deeds.values():
        if "" in parcels or len(parcels) != 1:
            counts["missingParcel" if "" in parcels else "bulk"] += sum(map(len, parcels.values()))
            continue
        pin, copies = next(iter(parcels.items()))
        a = copies[0]["attributes"]
        if any(any(f["attributes"].get(k) != a.get(k) for k in
                   ("prop_use_code", "gross_sale_price", "document_date")) for f in copies[1:]):
            counts["conflict"] += len(copies)
            continue
        counts["duplicate"] += len(copies) - 1
        kind = KIND.get(str(a.get("prop_use_code") or "").strip())
        price = a.get("gross_sale_price")
        when = parcel_facts.epoch_date(a.get("document_date"))
        pt = centroid(copies[0].get("geometry"))
        if not kind:
            counts["unknownKind"] += 1
        elif not isinstance(price, (int, float)) or not math.isfinite(price):
            counts["invalidPrice"] += 1
        elif price < MIN_PRICE:
            counts["belowFloor"] += 1
        elif not when or when < since:
            counts["date"] += 1
        elif not pt:
            counts["geometry"] += 1
        else:
            rows.append([*pt, int(round(price)), kind, when, pin])
    return rows


def metres(a, b):
    dx = (a[0] - b[0]) * 111194.9 * math.cos(math.radians(47.66))
    return math.hypot(dx, (a[1] - b[1]) * 111194.9)


def permitted(projects, houses):
    """Homes permitted since NEW_SINCE: ({parcel: first permit date}, [(lng, lat, date)])."""
    parcels, points = {}, []
    for p in projects:
        dates = [x.get("opened") or x.get("issued") for x in p.get("permits") or [] if x.get("opened") or x.get("issued")]
        first = min(dates) if dates else None
        if not first or first < NEW_SINCE or (p.get("units") or 0) < 1:
            continue
        for pin in p.get("parcels") or ([p["parcelId"]] if p.get("parcelId") else []):
            parcels[pin] = min(first, parcels.get(pin, first))
        if p.get("lat") and p.get("lng"):
            points.append((p["lng"], p["lat"], first))
    for h in houses:
        if h.get("kind") == "house" and (h.get("filed") or "") >= NEW_SINCE and h.get("lat") and h.get("lng"):
            points.append((h["lng"], h["lat"], h["filed"]))
    return parcels, points


def mark_new(rows, parcels, points, matches=None):
    """Keep only exact matches in slot six. Nearby permits are diagnostic counts only."""
    counts = matches if matches is not None else {}
    counts.update(parcel=0, proximityOnly=0, unmatched=0)
    out = []
    for lng, lat, price, kind, when, pin in rows:
        exact = pin in parcels and parcels[pin] <= when
        if exact:
            counts["parcel"] += 1
        elif any(d <= when and metres((lng, lat), (x, y)) <= NEAR_M for x, y, d in points):
            counts["proximityOnly"] += 1
        else:
            counts["unmatched"] += 1
        out.append([lng, lat, price, kind, when, int(exact)])
    return out


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def sales_layers(years):
    """The ids of the yearly sales layers for these years. The service list names them "2026", "2025"...
    under a "Sales" group; if the list comes back without them, ask each layer for its own name."""
    def match(name, parent):
        name = (name or "").strip()
        return any(name == y or (y in name and "sale" in (name + " " + parent).lower()) for y in years)
    meta = site_facts.get_json(parcel_facts.OPEN_PROPERTY, {"f": "json"})
    listed = meta.get("layers") or []
    names = {x.get("id"): x.get("name") or "" for x in listed}
    found = [x["id"] for x in listed if x.get("parentLayerId") not in (None, -1) and match(x.get("name"), names.get(x.get("parentLayerId"), ""))]
    if found:
        return found
    print(f"service list: {len(listed)} layers, keys {sorted(meta)[:12]}; asking each layer")
    for i in range(41):
        try:
            one = site_facts.get_json(f"{parcel_facts.OPEN_PROPERTY}/{i}", {"f": "json"})
        except Exception:   # noqa: BLE001 - a missing layer id is expected
            continue
        parent = (one.get("parentLayer") or {}).get("name") or ""
        if one.get("type") == "Feature Layer" and match(one.get("name"), parent):
            found.append(i)
    return found


def collect(since, years):
    """Single-parcel transfers and filter counts across all years."""
    layers = sales_layers(years)
    if not layers:
        raise SystemExit(f"no sales layers for {sorted(years)}")
    feats = []
    for layer in layers:
        feats += fetch_layer(layer, since)
    audit = {"inputRows": len(feats), "excluded": {}, "permits": {}}
    rows = tidy(feats, since, audit["excluded"])
    projects = read_json("projects.json", {}).get("projects", [])
    houses = read_json("houses.json", {}).get("homes", [])
    rows = mark_new(rows, *permitted(projects, houses), audit["permits"])
    rows.sort(key=lambda r: (r[4], r[0], r[1]))
    return rows, audit


def write(path, since, rows, today, audit):
    out = {"source": "Spokane County Assessor, OpenData/Property sales layers", "fetched": today.isoformat(),
           "from": since, "to": max(r[4] for r in rows), "minPrice": MIN_PRICE, "newSince": NEW_SINCE,
           "kinds": {"h": "house", "s": "two to four homes on a lot", "c": "condo"},
           "fields": ["lng", "lat", "price", "kind", "date", "parcelPermit"], "audit": audit, "sales": rows}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"{path}: {len(rows)} sales, {sum(r[5] for r in rows)} parcel matches, {since} to {out['to']}")


def run_sales(today=None):
    today = today or date.today()
    since = (today - timedelta(days=365)).isoformat()
    rows, audit = collect(since, {str(today.year), str(today.year - 1)})
    if len(rows) < 1000:   # a city-wide year has several thousand; fewer means the service misbehaved
        raise SystemExit(f"only {len(rows)} sales; keeping the last good file")
    write(SALES_OUT, since, rows, today, audit)


def run_history(today=None):
    """Every year since HISTORY_FROM, for testing the model on sales it hasn't seen (evidence.py, issue 336).
    Not read by the site."""
    today = today or date.today()
    rows, audit = collect(HISTORY_FROM, {str(y) for y in range(int(HISTORY_FROM[:4]), today.year + 1)})
    years = today.year - int(HISTORY_FROM[:4]) + 1
    if len(rows) < 1000 * (years - 1):   # each year has several thousand
        raise SystemExit(f"only {len(rows)} sales over {years} years; keeping the last good file")
    write(HISTORY_OUT, HISTORY_FROM, rows, today, audit)


# ---- buyers --------------------------------------------------------------------

def excel_date(v):
    return (datetime(1899, 12, 30) + timedelta(days=float(v))).date().isoformat()


def pmms_csv(text):
    """(rate as a share, week) from Freddie Mac's CSV: the newest row with a 30-year rate."""
    rows = list(csv.reader(io.StringIO(text)))
    head = [h.strip().lower() for h in rows[0]]
    di = next(i for i, h in enumerate(head) if "date" in h)
    ri = next(i for i, h in enumerate(head) if h in ("pmms30", "30yr", "30-yr frm") or "30" in h)
    best = None
    for r in rows[1:]:
        try:
            d = datetime.strptime(r[di].strip(), "%m/%d/%Y").date().isoformat() if "/" in r[di] else r[di].strip()[:10]
            v = float(r[ri])
        except (ValueError, IndexError):
            continue
        if not best or d > best[1]:
            best = (round(v / 100, 5), d)
    if not best:
        raise ValueError("no rate in the CSV")
    return best


def pmms_xlsx(blob):
    """(rate, week) from the workbook: the first sheet's newest row whose first cell is a date
    and second a rate between 1% and 20%."""
    z = zipfile.ZipFile(io.BytesIO(blob))
    sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    best = None
    for row in re.findall(r"<row[^>]*>(.*?)</row>", sheet, re.S):
        cells = re.findall(r'<c r="([A-Z]+)\d+"[^>]*?(?:t="(\w+)")?[^>]*>(?:<f>.*?</f>)?<v>([^<]*)</v>', row, re.S)
        vals = {col: (typ, v) for col, typ, v in cells}
        a, b = vals.get("A"), vals.get("B")
        if not a or not b or a[0] or b[0]:
            continue
        try:
            d, v = float(a[1]), float(b[1])
        except ValueError:
            continue
        if 20000 < d < 80000 and 1 < v < 20:
            when = excel_date(d)
            if not best or when > best[1]:
                best = (round(v / 100, 5), when)
    if not best:
        raise ValueError("no rate in the workbook")
    return best


def mortgage_rate(fetch=get):
    errors = []
    for url in PMMS:
        try:
            blob = fetch(url)
            rate, week = pmms_xlsx(blob) if url.endswith(".xlsx") else pmms_csv(blob.decode("utf-8", "replace"))
            if 0.01 < rate < 0.2:
                return {"rate": rate, "week": week, "source": "Freddie Mac Primary Mortgage Market Survey, 30-year fixed", "url": url}
        except Exception as e:  # noqa: BLE001 - try the next form, then give up quietly
            errors.append(f"{url}: {e}")
    print("mortgage rate:", "; ".join(errors), file=sys.stderr)
    return None


def incomes(fetch=None, year=None):
    """The city's households by income, B19001, from the newest ACS 1-year release that answers."""
    fetch = fetch or (lambda url: json.loads(get(url, timeout=120).decode("utf-8")))
    year = year or date.today().year - 1
    for y in (year, year - 1, year - 2):
        names = [f"B19001_{i:03d}{s}" for i in range(1, 18) for s in ("E", "M")]
        q = {"get": ",".join(names), "for": "place:67000", "in": "state:53"}
        if KEY:
            q["key"] = KEY
        try:
            rows = fetch(f"https://api.census.gov/data/{y}/acs/acs1?" + urllib.parse.urlencode(q))
        except Exception:  # noqa: BLE001 - not released yet: try the year before
            continue
        row = dict(zip(rows[0], rows[1]))
        brackets = [[lo, hi, int(float(row[f"B19001_{i + 2:03d}E"])), int(float(row[f"B19001_{i + 2:03d}M"]))] for i, (lo, hi) in enumerate(B19001)]
        return {"year": y, "geography": "City of Spokane", "table": "B19001", "survey": "ACS 1-year",
                "households": int(float(row["B19001_001E"])), "householdsMoe": int(float(row["B19001_001M"])), "brackets": brackets}
    return None


def new_rents(fetch=None, year=None):
    """Median gross rent in the city for all homes and for homes built 2020 or later (B25111), from the newest ACS
    1-year release that answers: how much more new homes rent for (issue 336, calibration)."""
    fetch = fetch or (lambda url: json.loads(get(url, timeout=120).decode("utf-8")))
    year = year or date.today().year - 1
    names = [f"B25111_{i:03d}{s}" for i in (1, 2) for s in ("E", "M")]
    for y in (year, year - 1, year - 2):
        q = {"get": ",".join(names), "for": "place:67000", "in": "state:53"}
        if KEY:
            q["key"] = KEY
        try:
            rows = fetch(f"https://api.census.gov/data/{y}/acs/acs1?" + urllib.parse.urlencode(q))
            row = dict(zip(rows[0], rows[1]))
            v = {k: int(float(row[k])) for k in names}
        except Exception:  # noqa: BLE001 - not released yet: try the year before
            continue
        if v["B25111_001E"] > 0 and v["B25111_002E"] > 0:
            return {"year": y, "geography": "City of Spokane", "table": "B25111", "survey": "ACS 1-year", "built": "2020 or later",
                    "all": v["B25111_001E"], "allMoe": v["B25111_001M"], "new": v["B25111_002E"], "newMoe": v["B25111_002M"]}
    return None


def run_buyers(today=None):
    today = today or date.today()
    old = read_json(BUYERS_OUT, {})
    rate, inc, nr = mortgage_rate(), incomes(), new_rents()
    out = {"fetched": today.isoformat(), "mortgage": rate or old.get("mortgage"), "income": inc or old.get("income"),
           "newRent": nr or old.get("newRent")}
    if not out["mortgage"] and not out["income"]:
        raise SystemExit("no mortgage rate or incomes; keeping the last good file")
    with open(BUYERS_OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print(json.dumps({"mortgage": out["mortgage"], "households": (out["income"] or {}).get("households")}))


if __name__ == "__main__":
    failed = None
    if "--sales" in sys.argv:
        try:   # the buyers' figures still refresh when the county's sales don't
            run_sales()
        except SystemExit as e:
            failed = e
    if "--history" in sys.argv:
        try:
            run_history()
        except SystemExit as e:
            failed = failed or e
    if "--buyers" in sys.argv:
        run_buyers()
    if failed:
        raise failed
    if not {"--sales", "--buyers", "--history"} & set(sys.argv):
        print(__doc__)
