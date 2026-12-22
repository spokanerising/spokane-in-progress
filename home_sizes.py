"""Home sizes and sale prices a sq. ft. from the county's parcel pages (issue 324). Standard library only.

The county's map layers carry no home size or year built, but its parcel pages (SCOUT, which parcel_facts.py already
reads for assessed values) do: year built, living area above ground, bedrooms, baths, the kind of house, and every sale.

  python3 home_sizes.py            read parcels not read yet, then rebuild data/home-sizes.json
  python3 home_sizes.py --offline  rebuild the sales from the pages already read

Which parcels: those with a townhome permit, and small lots (LOT_MAX sq. ft.) that sold since 2021, since a townhome
sold with its land sits on one. An older home is never asked about again; a lot with no finished home yet, or a new home
with no sale yet, is asked again after ASK_EVERY_DAYS (the assessor can lag a year).

Output: "parcels", what each page said, and "townhomes", one sale for each home the assessor calls a townhouse or a
common-wall house, built since BUILT_SINCE: its first sale after it was built. Left out: deeds that cover several
parcels (sales.py drops those, so a sale must also be in data/sales-history.json), trustee's deeds and the like
(parcel_facts.real_sale), and lots with a second home on them. evidence.py turns these into sale.sqft.town and tests the
Atlas's price formula on them (check.townSale). Runs monthly on GitHub (market.yml); when the county doesn't answer,
what was read before stands.
"""
import glob
import html
import json
import os
import re
import sys
import time
from datetime import date

import capacity
import city_records
import parcel_facts
import performance

OUT = os.path.join("data", "home-sizes.json")
TILES = os.path.join("data", "capacity", "*.json")
HISTORY = os.path.join("data", "sales-history.json")
RECORDS = os.path.join("data", "accela-records.json")
ZIPS = os.path.join("layers", "zips.geojson")
LOT_MAX = 4000
BUILT_SINCE = 2018
ATTACHED = ("Townhouse", "SFR Common Wall")   # the assessor's names for homes that share a wall, each on its own lot
ASK_EVERY_DAYS = 90
ASK_PER_RUN = 300        # about three seconds each
MIN_PRICE = 100000       # as sales.py: less isn't a home's price
GIVE_UP = 3              # pages in a row that don't answer before the run stops asking


def text(cell):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", cell))).strip()


def table(page, name):
    """A SCOUT table by the middle of its id ("Dwelling", "Sales"), as [{column: cell}]."""
    m = re.search(rf'<table\b[^>]*id="MainContent_{name}"[^>]*>(.*?)</table>', page or "", re.S | re.I)
    if not m:
        return []
    rows = [[text(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", r, re.S | re.I)]
            for r in re.findall(r"<tr\b[^>]*>(.*?)</tr>", m.group(1), re.S | re.I)]
    rows = [r for r in rows if r]
    return [dict(zip(rows[0], r)) for r in rows[1:] if len(r) == len(rows[0])] if rows else []


def number(s):
    return parcel_facts._number(s)


def iso(s):
    m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", s or "")
    return f"{m[3]}-{m[1]}-{m[2]}" if m else None


def parse(page):
    """What one parcel page says about its buildings and sales, or None when it isn't a parcel page."""
    site = table(page, r"SiteAddress_\w+")
    if not site:
        return None
    out = {"addr": site[0].get("Site Address"), "use": site[0].get("Description")}
    for r in table(page, r"Dwelling_\w+"):
        sqft = number(r.get("Gross Living Area"))
        if r.get("Dwelling/ Structure") == "Dwelling" and sqft:
            out.setdefault("homes", []).append({
                "built": number(r.get("Year Built")), "sqft": sqft, "house": re.sub(r"^\d+\s+", "", r.get("House Type") or ""),
                "beds": number(r.get("Bedroom*")), "baths": (number(r.get("Full Bath*")) or 0) + (number(r.get("Half Bath*")) or 0) / 2})
    base = sum(number(r.get("Sq Ft")) or 0 for r in table(page, r"SquareFootage_\w+") if "basement" in (r.get("Residential Sq Ft Breakdown") or "").lower())
    if base:
        out["basement"] = base
    sales = {}
    for r in table(page, r"Sales_\w+"):
        price, when = number(r.get("Sale Price")), iso(r.get("Sale Date"))
        if price and price >= MIN_PRICE and when:
            sales[r.get("Excise Number")] = {"date": when, "price": price, "deed": r.get("Sale Instrument")}
    if sales:
        out["sales"] = sorted(sales.values(), key=lambda s: s["date"])
    return out


# ---- which parcels to read -----------------------------------------------------
def permit_addresses(path=RECORDS):
    """Addresses with a townhome permit that wasn't dropped."""
    recs = city_records.load_json(path, {}).get("records") or {}
    return {re.sub(r",.*", "", r.get("address") or "").upper().strip()
            for r in (recs.values() if isinstance(recs, dict) else recs)
            if r.get("type") in ("Residential Building Permit", "Commercial Building New")
            and performance.TOWN_RX.search((r.get("title") or "") + " " + (r.get("description") or ""))
            and not re.search(r"void|withdrawn|expired|cancel", r.get("status") or "", re.I)} - {""}


def candidates(permits, sold, tiles=TILES):
    """{parcel: middle of the lot}, likeliest first. sold: [(lng, lat)] of sales since 2021. A tile notes a sale only
    where a building stood when it was made, so a new home's sale is found by the point falling inside the lot."""
    near = {}
    for x, y in sold:
        near.setdefault((round(x, 3), round(y, 3)), []).append((x, y))
    first, rest = {}, {}
    for f in sorted(glob.glob(tiles)):
        t = city_records.load_json(f, {})
        for p in (t.get("parcels") or []) if isinstance(t, dict) else []:
            permit = (p.get("addr") or "").upper() in permits
            if not p.get("ring") or not (permit or 0 < (p.get("lotSqFt") or 0) <= LOT_MAX):
                continue
            ring = [list(c) for c in capacity.unpack_ring(p["ring"], capacity.tile_corner(t["x"], t["y"]))]
            x, y = (sum(c[i] for c in ring) / len(ring) for i in (0, 1))
            if permit:
                first[p["id"]] = (x, y)
            elif any(performance.inside(a, b, [ring]) for i in (-1, 0, 1) for j in (-1, 0, 1)
                     for a, b in near.get((round(x + i / 1000, 3), round(y + j / 1000, 3)), ())):
                (rest if p.get("bldgSqFt") else first)[p["id"]] = (x, y)
    return {**first, **{k: v for k, v in rest.items() if k not in first}}


def due(rec, today):
    """Whether a parcel's page is worth reading (again)."""
    if not rec:
        return True
    built = max([h["built"] or 0 for h in rec.get("homes") or []], default=0)
    if built and (built < BUILT_SINCE or rec.get("sales")):
        return False
    return (today - date.fromisoformat(rec["asked"])).days >= ASK_EVERY_DAYS


def ask(parcels, want, today, fetch=parcel_facts.fetch_scout, limit=ASK_PER_RUN, pause=0.5):
    """Read the pages that are due into `parcels`; returns (read, failed)."""
    read = failed = misses = 0
    for pin in [p for p in want if due(parcels.get(p), today)][:limit]:
        try:
            got = parse(fetch(pin))
            if got is None:
                raise ValueError("not a parcel page")
        except Exception:  # noqa: BLE001 - the county didn't answer: what was read before stands
            failed, misses = failed + 1, misses + 1
            if misses >= GIVE_UP:
                break
            continue
        parcels[pin] = dict(got, asked=today.isoformat())
        read, misses = read + 1, 0
        time.sleep(pause)
    return read, failed


# ---- sales of new townhomes ------------------------------------------------------
def zip_of(pt, zips):
    for f in zips.get("features") or []:
        g = f["geometry"]
        for poly in [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]:
            if performance.inside(pt[0], pt[1], poly):
                return f["properties"].get("zip")
    return None


def townhomes(parcels, single):
    """One row a home. single: {(date, price)} of deeds that covered one parcel. A development is the plat's block: the
    parcel number without its last two digits."""
    rows = []
    for pin, p in sorted(parcels.items()):
        homes = p.get("homes") or []
        if len(homes) != 1 or homes[0]["house"] not in ATTACHED or (homes[0]["built"] or 0) < BUILT_SINCE:
            continue
        h = homes[0]
        sale = next((s for s in p.get("sales") or [] if int(s["date"][:4]) >= h["built"] and (s["date"], s["price"]) in single
                     and parcel_facts.real_sale(s)), None)
        if sale:
            rows.append({"pin": pin, "dev": pin[:-2], "addr": p["addr"], "zip": p.get("zip"), "built": h["built"], "sqft": h["sqft"],
                         "beds": h["beds"], "baths": h["baths"], "date": sale["date"], "price": sale["price"]})
    return rows


def main(argv, today=None):
    today = today or date.today()
    data = city_records.load_json(OUT, {})
    parcels = data.get("parcels") or {}
    hist = city_records.load_json(HISTORY, {}).get("sales") or []
    if not hist:
        raise SystemExit("home_sizes.py: no data/sales-history.json; keeping the last good file")
    if "--offline" not in argv:
        zips = city_records.load_json(ZIPS, {})
        want = candidates(permit_addresses(), [(r[0], r[1]) for r in hist])
        read, failed = ask(parcels, want, today)
        for pin, p in parcels.items():
            if "zip" not in p and pin in want:
                p["zip"] = zip_of(want[pin], zips)
        print(f"home_sizes: {len(want)} parcels to know, {read} read, {failed} didn't answer")
        if not parcels:
            raise SystemExit("home_sizes.py: the county didn't answer; nothing saved")
    rows = townhomes(parcels, {(r[4], r[2]) for r in hist})
    out = {"source": "Spokane County Assessor, parcel pages (SCOUT)", "asOf": today.isoformat(), "builtSince": BUILT_SINCE,
           "townhomes": rows, "parcels": dict(sorted(parcels.items()))}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
        f.write("\n")
    print(f"{OUT}: {len(parcels)} parcels, {len(rows)} townhome sales in {len({r['dev'] for r in rows})} developments")


if __name__ == "__main__":
    main(sys.argv[1:])
