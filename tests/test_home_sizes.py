"""New townhomes' sizes and prices from the county's parcel pages (home_sizes.py, issue 324), and what evidence.py
makes of them: the page parser, which parcels are read and read again, which sales count, a county that doesn't
answer, and the price formula's test."""
import json, os, re, sys, tempfile
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import capacity
import evidence as ev
import home_sizes as hs

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

PAGE = open(os.path.join(REPO, "tests", "fixtures", "scout-townhome.html"), encoding="utf-8").read()

# ---- one page -------------------------------------------------------------------
got = hs.parse(PAGE)
check(got["addr"] == "2236 E 4TH AVE" and got["use"] == "11 Single Unit", got)
check(got["homes"] == [{"built": 2024, "sqft": 1299, "house": "Townhouse", "beds": 3, "baths": 2.0}], f"the garage isn't a home: {got['homes']}")
check(got["sales"] == [{"date": "2025-08-21", "price": 314500, "deed": "Statutory Warranty Deed"}], got["sales"])
check(hs.parse("<html>Sorry, try later</html>") is None and hs.parse("") is None, "an error page isn't a parcel with no home")
check("homes" not in hs.parse(PAGE.replace("1,299", "NA")), "no living area yet: no home yet")
check("sales" not in hs.parse(PAGE.replace("314,500.00", "0.00")), "a $0 deed isn't a sale")

# ---- which parcels -----------------------------------------------------------------
os.chdir(tempfile.mkdtemp()); os.makedirs(os.path.join("data", "capacity")); os.makedirs("layers")
TX, TY = 5702, 11438
cx, cy = capacity.tile_corner(TX, TY)
def lot(pid, i, **kw):
    ring = [(cx + (i + a) / 1000, cy + b / 1000) for a, b in ((0.1, 0.1), (0.4, 0.1), (0.4, 0.4), (0.1, 0.4))]
    return dict(id=pid, ring=capacity.pack_ring(ring + ring[:1], (cx, cy)), **kw), (ring[0][0] + 0.00015, ring[0][1] + 0.00015)
new, at_new = lot("1.0101", 0, addr="1 E A ST", lotSqFt=2000)
old, at_old = lot("1.0102", 1, addr="2 E A ST", lotSqFt=2000, bldgSqFt=900)
big, at_big = lot("1.0103", 2, addr="3 E A ST", lotSqFt=9000)
unsold, _ = lot("1.0104", 3, addr="4 E A ST", lotSqFt=2000)
permit, _ = lot("1.0105", 4, addr="5 E A ST", lotSqFt=9000)
json.dump({"x": TX, "y": TY, "parcels": [old, new, big, unsold, permit]}, open("data/capacity/t.json", "w"))
json.dump({"z": 15}, open("data/capacity/index.json", "w"))
want = hs.candidates({"5 E A ST"}, [at_new, at_old, at_big])
check(list(want) == ["1.0101", "1.0105", "1.0102"], f"permits and sold empty lots first, then other small sold lots; not big or unsold ones ({list(want)})")
json.dump({"records": {"a": {"type": "Residential Building Permit", "address": "5 e a st, Spokane", "title": "New townhouse"},
                       "b": {"type": "Residential Building Permit", "address": "6 E A ST", "title": "New townhouse", "status": "Void"},
                       "c": {"type": "Residential Building Permit", "address": "7 E A ST", "title": "Reroof"}}}, open("data/accela-records.json", "w"))
check(hs.permit_addresses() == {"5 E A ST"}, hs.permit_addresses())

T = date(2026, 12, 21)
home = lambda built, **kw: dict(asked="2026-12-01", homes=[{"built": built, "sqft": 1400, "house": "Townhouse", "beds": 3, "baths": 2.5}], **kw)
SALE = [{"date": "2025-01-01", "price": 300000, "deed": "Statutory Warranty Deed"}]
check(hs.due(None, T) and not hs.due(home(1905), date(2030, 1, 1)) and not hs.due(home(2024, sales=SALE), date(2030, 1, 1)), "new ones are read; old homes and sold new ones never again")
check(not hs.due({"asked": "2026-12-01"}, T) and hs.due({"asked": "2026-09-01"}, T) and hs.due(dict(home(2024), asked="2026-09-01"), T), "no home or no sale yet: again after 90 days")

# ---- reading: what was read before stands -------------------------------------------
def down(pin): raise OSError("down")
P = {"9.0901": home(2024, addr="x")}
calls = []
def count(pin): calls.append(pin); return down(pin)
check(hs.ask(P, [f"1.{i:04}" for i in range(20)], T, fetch=count) == (0, 3) and len(calls) == 3 and list(P) == ["9.0901"], "three misses in a row and it stops, keeping what it had")
check(hs.ask(P, ["1.0101", "1.0102"], T, fetch=lambda p: PAGE, limit=1, pause=0) == (1, 0) and P["1.0101"]["asked"] == "2026-12-21" and "1.0102" not in P, "a cap a run")

# ---- which sales count --------------------------------------------------------------
def par(house="Townhouse", built=2024, sales=SALE, n=1):
    return {"addr": "x", "zip": "99202", "sales": sales, "homes": [{"built": built, "sqft": 1500, "house": house, "beds": 3, "baths": 2.5}] * n}
single = {("2025-01-01", 300000), ("2025-06-01", 350000)}
rows = hs.townhomes({"1.0101": par(), "1.0102": par("SFR Common Wall"), "1.0201": par("Ranch 1000-1499"), "1.0202": par(built=1990), "1.0203": par(n=2),
                     "1.0204": par(sales=[{"date": "2023-01-01", "price": 120000, "deed": "Statutory Warranty Deed"}]),
                     "1.0205": par(sales=[{"date": "2025-01-01", "price": 900000, "deed": "Statutory Warranty Deed"}]),
                     "1.0206": par(sales=[{"date": "2025-01-01", "price": 300000, "deed": "Trustee's Deed"}, {"date": "2025-06-01", "price": 350000, "deed": "Statutory Warranty Deed"}])}, single)
check([r["pin"] for r in rows] == ["1.0101", "1.0102", "1.0206"], "townhouses and common-wall homes; not detached, old, two homes on a lot, land before the home, or a deed for several parcels")
check(rows[2]["price"] == 350000 and rows[0]["dev"] == rows[1]["dev"] != rows[2]["dev"], "a trustee's deed is skipped; a plat's block is one development")

# ---- a run with the county down keeps the file ----------------------------------------
json.dump({"features": []}, open("layers/zips.geojson", "w"))
json.dump({"sales": [[*at_new, 314500, "h", "2025-08-21", 0]]}, open("data/sales-history.json", "w"))
hs.ask.__defaults__ = (lambda p: PAGE, 300, 0)
hs.main([], T)
first = json.load(open(hs.OUT))
check(len(first["parcels"]) == 2 and [r["pin"] for r in first["townhomes"]] == ["1.0101", "1.0105"] and first["townhomes"][0]["sqft"] == 1299, first["townhomes"])
del first["parcels"]["1.0105"]["sales"]   # due again in a year
json.dump(first, open(hs.OUT, "w"))
calls.clear()
hs.ask.__defaults__ = (count, 300, 0)
hs.main([], date(2027, 12, 21))
check(calls == ["1.0105"] and json.load(open(hs.OUT))["parcels"] == first["parcels"], "the county down: the pages read before stand")
check("owner" not in open(hs.OUT).read().lower(), "never an owner")

# ---- evidence -------------------------------------------------------------------------
D = {"salePerSqFt1400": 295}
MK = {"city": {"value": 400000}, "zip": {"99202": {"value": 200000}, "99203": {"value": 400000}}}
def town(dev, price, sqft=1400, z="99203", n=1): return [{"dev": dev, "date": "2025-01-01", "price": price, "sqft": sqft, "zip": z}] * n
few = ev.town_sales({"source": "s", "builtSince": 2018, "townhomes": town("a", 400000, n=40)}, MK, D)
check(few["sale.sqft.town"]["status"] == "unsupported" and "value" not in few["sale.sqft.town"], "40 homes in one development is one vote")
check(ev.town_sales(None, MK, D)["check.townSale"]["status"] == "unsupported", "no file: unsupported, no crash")
R = [r for i in range(10) for r in town(f"d{i}", 280000 + 28000 * i)] + town("d9", 532000, n=20)
E = ev.town_sales({"source": "s", "builtSince": 2018, "townhomes": R}, MK, D)
s, c = E["sale.sqft.town"], E["check.townSale"]
check(s["value"] == 290 and s["lo"] < 290 < s["hi"] and s["n"] == 30 and s["projects"] == 10, s)
check(c["n"] == 30 and c["projects"] == 10 and not c["enough"] and c["need"] == 30, c)
one = ev.town_sales({"source": "s", "builtSince": 2018, "townhomes": [r for i in range(30) for r in town(f"d{i}", 413000, z="99202")]}, MK, D)["check.townSale"]
check(one["bias"] == -0.3 and one["absError"] == 0.3 and one["enough"], f"the engine's formula, its ZIP ratio held to 0.7 at the least: {one}")
js = open(os.path.join(REPO, "proforma", "engine.js"), encoding="utf-8").read()
check(re.search(r"D\.salePerSqFt1400 \* Math\.pow\(1400 / sc\.size, 0\.2\) \* sc\.size", js) and "clamp(z[key] / c, 0.7, 1.5)" in js, "evidence.py tests the formula the engine uses")

print(f"test_home_sizes: {ok} checks passed")
