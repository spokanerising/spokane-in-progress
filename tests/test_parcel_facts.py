"""parcel_facts.py (#88, phase 2): what's on the site, land value and the last
sale, from the County Assessor. Readings cached for 30 days; the first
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

def projects():
    return [
        {"id": "two-lots", "status": "Applied", "parcels": ["10000.0001", "10000.0002"]},
        {"id": "vacant", "status": "Approved", "parcels": ["20000.0001"]},
        {"id": "built", "status": "Under Construction", "parcels": ["30000.0001"]},
        {"id": "half", "status": "Applied", "parcels": ["40000.0001", "99999.9999"]},
        {"id": "none", "status": "Applied", "parcels": []},
    ]

P = projects()
w = pf.assign(P, ask=ask, now=date(2026, 11, 28))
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
pf.assign(P, ask=ask, now=date(2026, 12, 2))
check(not calls, "cached: not asked again within 30 days")
pf.assign(P, ask=ask, now=date(2027, 1, 5))
check(calls, "asked again after 30 days")
check(P[0]["siteUse"] == "Single-family home (2 parcels)" and P[0]["siteUseWhen"] == "before", P[0])
check(json.load(open("data/parcel-facts.json"))["10000.0001"]["use"] == "Five-Plus Unit", "facts refreshed")
check(json.load(open("data/parcel-before.json"))["10000.0001"]["use"] == "Single Unit", "the first reading is never overwritten")

# The county down: saved readings stand, and the build notes say so.
def down(batch): raise OSError("timed out")
P = projects()
w = pf.assign(P, ask=down, now=date(2027, 3, 1))
check(w and "didn't answer" in w[0] and P[0]["landValue"] == 220000, "fails soft with the saved readings")

print(f"{ok} checks passed")
