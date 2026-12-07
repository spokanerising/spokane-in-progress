"""parcel_facts.py (#88, phase 2): what's on the site, land value, sales and
value history, from the County Assessor. Readings cached for 30 days; the first
reading kept as "before construction"; real sales only; all parcels or
nothing; never an owner field; fails soft."""
import json, os, sys, tempfile
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import parcel_facts as pf

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

os.chdir(tempfile.mkdtemp()); os.makedirs("data")

# ---- the county's answers, read by ask_county --------------------------------
asked = []
def fake_post(url, params, timeout=60):
    asked.append((url, params["outFields"]))
    if "PropertyLookup" in url:
        return {"features": [
            {"attributes": {"PID_NUM": "11111.0001", "prop_use_desc": "Single Unit", "document_date": 1700000000000,
                            "gross_sale_price": 300000.0, "transfer_type": "Statutory Warranty Deed", "excise_nbr": "E1"}},
            {"attributes": {"PID_NUM": "11111.0001", "prop_use_desc": "Single Unit", "document_date": 1500000000000,
                            "gross_sale_price": 90000.0, "transfer_type": "Statutory Warranty Deed", "excise_nbr": "E0"}},
            {"attributes": {"PID_NUM": "22222.0002", "prop_use_desc": "Churches", "document_date": None,
                            "gross_sale_price": None, "transfer_type": None, "excise_nbr": None}},
        ]}
    if "SCOUTSimple" in url:
        return {"features": [{"attributes": {"PID_NUM": "11111.0001", "land_value": 150000, "asmt_year": 2026}},
                             {"attributes": {"PID_NUM": "22222.0002", "land_value": 400000, "asmt_year": 2026}}]}
    raise OSError("SmartGov down")   # an extra: fails quietly
pf.site_facts.post_json = fake_post
got = pf.ask_county(["11111.0001", "22222.0002"])
check(got["11111.0001"]["sale"]["date"] == "2023-11-14" and got["11111.0001"]["sale"]["excise"] == "E1", "the newest sale wins")
check(got["11111.0001"]["landValue"] == 150000 and got["22222.0002"]["use"] == "Churches", got)
check("vacant" not in got["11111.0001"], "SmartGov down: no vacant flag, no crash")
check(all("owner" not in f.lower() and "taxpayer" not in f.lower() and f != "*" for _, f in asked), "never asks for owner or taxpayer fields")

# ---- readable words and sales ---------------------------------------------------
check(pf.readable_use("Churches") == "church" and pf.readable_use("RETAIL TRADE") == "Retail trade", "use words")
check(pf.use_text([{"use": "Single Unit"}, {"use": "Single Unit"}, {"vacant": True}]) ==
      "Single-family home (2 parcels) and vacant land", pf.use_text([{"use": "Single Unit"}, {"use": "Single Unit"}, {"vacant": True}]))
check(not pf.real_sale({"price": 10, "deed": "Statutory Warranty Deed"}), "under $1,000")
check(not pf.real_sale({"price": 500000, "deed": "Quit Claim Deed"}), "quitclaim")
check(not pf.real_sale({"price": 500000, "deed": "Trustee's Deed"}), "trustee's deed")
check(pf.real_sale({"price": 255000, "deed": "Personal Representative Deed"}), "estate sale counts")
check(not pf.real_sale({"price": 40000, "deed": "Treasurer's Deed"}) and not pf.real_sale({"price": 40000, "deed": "Other"}), "tax foreclosure and unknown deeds")
check(pf.real_sale({"price": 40000, "deed": "Real Estate Contract"}), "real estate contract counts")

# ---- assign -----------------------------------------------------------------------
county = {
    "10000.0001": {"use": "Single Unit", "landValue": 100000, "asmtYear": 2026,
                   "sale": {"date": "2024-03-01", "price": 900000, "deed": "Statutory Warranty Deed", "excise": "X1"}},
    "10000.0002": {"use": "Single Unit", "landValue": 120000, "asmtYear": 2026,
                   "sale": {"date": "2024-03-01", "price": 900000, "deed": "Statutory Warranty Deed", "excise": "X1"}},
    "20000.0001": {"vacant": True, "landValue": 50000, "asmtYear": 2025,
                   "sale": {"date": "2025-06-01", "price": 0, "deed": "Quit Claim Deed", "excise": "Q"}},
    "30000.0001": {"use": "Five-Plus Unit", "landValue": 2000000, "asmtYear": 2026},
    "40000.0001": {"use": "Single Unit"},
}
calls = []
def ask(batch):
    calls.append(list(batch))
    return {pin: county[pin] for pin in batch if pin in county}

# No history unless a test asks for it.
def no_history(batch):
    return {}, []

def projects():
    return [
        {"id": "two-lots", "status": "Applied", "parcels": ["10000.0001", "10000.0002"]},
        {"id": "vacant", "status": "Approved", "parcels": ["20000.0001"]},
        {"id": "built", "status": "Under Construction", "parcels": ["30000.0001"]},
        {"id": "half", "status": "Applied", "parcels": ["40000.0001", "99999.9999"]},
        {"id": "none", "status": "Applied", "parcels": []},
    ]

P = projects()
w = pf.assign(P, ask=ask, history=no_history, now=date(2026, 11, 28))
by = {p["id"]: p for p in P}
two = by["two-lots"]
check(two["siteUse"] == "Single-family home (2 parcels)" and two["siteUseWhen"] == "now", two)
check(two["landValue"] == 220000 and two["landValueYear"] == 2026, "land values summed")
check(two["lastSale"] == {"date": "2024-03-01", "price": 900000, "parcels": 2, "of": 2}, f"one deal counted once {two['lastSale']}")
v = by["vacant"]
check(v["siteUse"] == "Vacant land" and "lastSale" not in v, "vacant; a quitclaim isn't a sale")
b = by["built"]
check("siteUse" not in b, "first seen under construction: the county's use is likely the new building, so no 'before'")
check(b["landValue"] == 2000000, "land value still shows")
h = by["half"]
check(not any(k in h for k in ("siteUse", "landValue", "lastSale")), "a parcel the county doesn't know: nothing rather than half")
check(not any(k in by["none"] for k in ("siteUse", "landValue", "lastSale")), "no parcels, nothing")
check(not w, w)
before = json.load(open("data/parcel-before.json"))
check(before["10000.0001"]["stage"] == "Applied" and before["30000.0001"]["stage"] == "Under Construction", "first readings kept with the stage")

# A month later the two-lot project is under construction and the county now
# calls it apartments: the page shows the saved reading as "before".
county["10000.0001"]["use"] = county["10000.0002"]["use"] = "Five-Plus Unit"
P = projects(); P[0]["status"] = "Under Construction"
calls.clear()
pf.assign(P, ask=ask, history=no_history, now=date(2026, 12, 2))
check(not calls, "cached: not asked again within 30 days")
pf.assign(P, ask=ask, history=no_history, now=date(2027, 1, 5))
check(calls, "asked again after 30 days")
check(P[0]["siteUse"] == "Single-family home (2 parcels)" and P[0]["siteUseWhen"] == "before", P[0])
check(json.load(open("data/parcel-facts.json"))["10000.0001"]["use"] == "Five-Plus Unit", "facts refreshed")
check(json.load(open("data/parcel-before.json"))["10000.0001"]["use"] == "Single Unit", "the first reading is never overwritten")

# The county down: saved readings stand, and the build notes say so.
def down(batch): raise OSError("timed out")
P = projects()
w = pf.assign(P, ask=down, history=no_history, now=date(2027, 3, 1))
check(w and "didn't answer" in w[0] and P[0]["landValue"] == 220000, "fails soft with the saved readings")

# ---- SCOUT's value table ---------------------------------------------------------
page = open(os.path.join(REPO, "tests", "fixtures", "scout-assessed-value.html")).read()
vals = pf.parse_values(page)
check(len(vals) == 5 and vals[0] == {"year": 2027, "taxable": 80000, "total": 80000, "land": 80000}, vals)
check(vals[-1]["year"] == 2023 and vals[-1]["total"] == 65000, "all five years, newest first as the county lists them")
check(pf.parse_values("<html>no table</html>") == [] and pf.parse_values(None) == [], "no table, no values")
moved = page.replace("<th scope=\"col\">Taxable</th><th scope=\"col\">Market Total</th>",
                     "<th scope=\"col\">Market Total</th><th scope=\"col\">Taxable</th>")
check(pf.parse_values(moved)[0]["total"] == 80000, "columns found by name, not position")
check(pf.merge_values([{"year": 2020, "total": 1}, {"year": 2023, "total": 5}], [{"year": 2023, "total": 6}, {"year": 2024, "total": 7}])
      == [{"year": 2024, "total": 7}, {"year": 2023, "total": 6}, {"year": 2020, "total": 1}], "years kept, newest wins")

# ---- the yearly sales layers --------------------------------------------------------
def fake_meta(url, params=None, timeout=45):
    return {"layers": [{"id": 4, "name": "Sales", "parentLayerId": -1}, {"id": 20, "name": "2026", "parentLayerId": 4},
                       {"id": 7, "name": "2015", "parentLayerId": 4}, {"id": 12, "name": "Site Address Points", "parentLayerId": 4},
                       {"id": 3, "name": "Plats", "parentLayerId": -1}]}
check(pf.sales_layers(get=fake_meta) == [20, 7], "year layers only")
sales_asked = []
def fake_sales(url, params, timeout=60):
    sales_asked.append(params["outFields"])
    if url.endswith("/20/query"):
        return {"features": [{"attributes": {"Parcel": "11111.0001", "gross_sale_price": 200000, "document_date": 1767225600000, "excise_nbr": 202600001}}]}
    return {"features": [{"attributes": {"Parcel": "11111.0001", "gross_sale_price": 90000, "document_date": 1420070400000, "excise_nbr": "201500001"}},
                         {"attributes": {"Parcel": "77777.0007", "gross_sale_price": 1, "document_date": 1420070400000, "excise_nbr": "x"}}]}
pf.site_facts.post_json = fake_sales
got = pf.ask_sales(["11111.0001"], [20, 7])
check(got == {"11111.0001": [{"date": "2026-01-01", "price": 200000, "excise": "202600001"},
                             {"date": "2015-01-01", "price": 90000, "excise": "201500001"}]}, got)
check(all("owner" not in f.lower() for f in sales_asked), "no owner fields")

# SCOUT down after three tries in a row: stop asking, keep what's saved.
tries = []
def scout_down(pin):
    tries.append(pin); raise OSError("refused")
ans, notes = pf.ask_history(["a", "b", "c", "d", "e"], fetch=scout_down, layers=[20], pause=0)
check(len(tries) == 3 and all("values" not in v for v in ans.values()), "gives up after three")
check(any("SCOUT didn't answer for 5 of 5" in n for n in notes), notes)
ans, notes = pf.ask_history(["11111.0001"], fetch=lambda pin: page, layers=[20], pause=0)
check(ans["11111.0001"]["values"][0]["year"] == 2027 and ans["11111.0001"]["sales"] and not notes, ans)

# ---- history on projects --------------------------------------------------------------
os.chdir(tempfile.mkdtemp()); os.makedirs("data")
county2 = {
    "50000.0001": {"use": "Single Unit", "sale": {"date": "2024-03-01", "price": 900000, "deed": "Statutory Warranty Deed", "excise": "X1"}},
    "50000.0002": {"use": "Single Unit", "sale": {"date": "2024-03-01", "price": 900000, "deed": "Statutory Warranty Deed", "excise": "X1"}},
    "60000.0001": {"use": "Vacant Land", "sale": {"date": "2025-01-01", "price": 0, "deed": "Quit Claim Deed", "excise": "Q"}},
}
past = {
    "50000.0001": {"sales": [{"date": "2024-03-01", "price": 900000, "excise": "X1"},
                             {"date": "2018-05-01", "price": 250000, "excise": "A"}],
                   "values": [{"year": 2027, "total": 500000, "land": 100000}, {"year": 2026, "total": 400000, "land": 90000},
                              {"year": 2025, "total": 300000, "land": 80000}]},
    "50000.0002": {"sales": [{"date": "2024-03-01", "price": 900000, "excise": "X1"},
                             {"date": "2019-07-01", "price": 300000, "excise": "B"}, {"date": "2019-08-01", "price": 500, "excise": "C"}],
                   "values": [{"year": 2027, "total": 200000, "land": 50000}, {"year": 2026, "total": 150000}]},
    "60000.0001": {"sales": [{"date": "2025-01-01", "price": 5000, "excise": "Q"}, {"date": "2016-02-01", "price": 60000, "excise": "D"}]},
}
hist_calls = []
def hist(batch):
    hist_calls.append(list(batch))
    return {pin: past[pin] for pin in batch if pin in past}, []
def ask2(batch):
    return {pin: county2[pin] for pin in batch if pin in county2}
def projects2():
    return [{"id": "pair", "status": "Applied", "parcels": ["50000.0001", "50000.0002"]},
            {"id": "lot", "status": "Applied", "parcels": ["60000.0001"]}]
P = projects2()
pf.assign(P, ask=ask2, history=hist, now=date(2026, 12, 7))
pair, lot = P
check([s["date"] for s in pair["sales"]] == ["2024-03-01", "2019-07-01", "2018-05-01"], f"newest first, one deal once, tiny sale out {pair['sales']}")
check(pair["sales"][0] == {"date": "2024-03-01", "price": 900000, "parcels": 2, "of": 2} and pair["sales"][1]["parcels"] == 1, pair["sales"])
check(pair["lastSale"] == pair["sales"][0], "the last sale is the top of the list")
check(pair["values"] == [{"year": 2027, "total": 700000, "land": 150000}, {"year": 2026, "total": 550000}],
      f"years both parcels have, summed; land only where both have it {pair['values']}")
check([s["date"] for s in lot["sales"]] == ["2016-02-01"], f"a quitclaim's excise stays out even with a price {lot['sales']}")
check("values" not in lot, "no values, no table")
saved = json.load(open("data/parcel-facts.json"))
check(saved["50000.0001"]["history"] == pf.HISTORY and len(saved["50000.0001"]["values"]) == 3, "history saved")

# A month on, SCOUT shows a new year and drops the oldest; the oldest is kept.
past["50000.0001"]["values"] = [{"year": 2028, "total": 600000, "land": 110000}] + past["50000.0001"]["values"][:2]
del past["50000.0002"]
hist_calls.clear()
pf.assign(projects2(), ask=ask2, history=hist, now=date(2026, 12, 20))
check(not hist_calls, "history cached with the rest")
P = projects2()
pf.assign(P, ask=ask2, history=hist, now=date(2027, 1, 20))
saved = json.load(open("data/parcel-facts.json"))
check([v["year"] for v in saved["50000.0001"]["values"]] == [2028, 2027, 2026, 2025], "the history grows")
check(len(saved["50000.0002"]["values"]) == 2 and len(saved["50000.0002"]["sales"]) == 3, "a parcel with no answer keeps its saved history")

# Older readings without history get asked again, once.
saved["60000.0001"].pop("history"); json.dump(saved, open("data/parcel-facts.json", "w"))
hist_calls.clear()
pf.assign(projects2(), ask=ask2, history=hist, now=date(2027, 1, 21))
check(hist_calls == [["60000.0001"]], hist_calls)

# Many older readings: only HISTORY_PER_RUN of them a build.
pf.HISTORY_PER_RUN = 1
saved = json.load(open("data/parcel-facts.json"))
for pin in saved: saved[pin].pop("history")
json.dump(saved, open("data/parcel-facts.json", "w"))
hist_calls.clear()
pf.assign(projects2(), ask=ask2, history=hist, now=date(2027, 1, 22))
check(sum(map(len, hist_calls)) == 1, hist_calls)

print(f"{ok} checks passed")
