"""incentives.py and agendas.py (issues 72 and 139): incentive contracts (MFTE,
Parking 2 People, Commercial Conversion) and affordable-housing awards matched to projects by address, nearness or name, units filled
only when blank, new Pre-Application projects only when nothing covers them,
and the agenda reader on real council wording. No network."""
import os, sys
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import incentives as inc
import agendas

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

def mfte(**k):
    row = {"date": "2026-02-09", "program": "mfte", "term": 8, "status": "approved", "address": "", "units": 0,
           "affordable_units": None, "applicant": "", "project": "", "source_url": "https://example.org/agenda.pdf"}
    row.update(k)
    row["units"] = int(row["units"]) if row["units"] is not None else None
    row["_keys"] = inc.address_keys(row["address"])
    return row

def award(**k):
    row = {"date": "2025-08-19", "funder": "City of Spokane", "program": "2025 round", "project": "", "address": "",
           "total_units": None, "affordable_units": None, "ami": "", "amount": None, "source_url": "https://example.org/a.pdf"}
    row.update(k)
    row["_keys"] = inc.address_keys(row["address"])
    return row

check(inc.address_keys("1777 E Upriver Dr; 1841 E Upriver Dr") == {"1777 E UPRIVER", "1841 E UPRIVER"}, "keys")
check(inc.address_keys("2415 W Mission Ave & 2419 W Mission Ave") == {"2415 W MISSION", "2419 W MISSION"}, "& keys")

places = {"2430 W Pacific Ave": (47.6500, -117.4500, "2430 W PACIFIC AVE"),
          "1728 E Hartson Ave": (47.64002, -117.38002, "1728 E HARTSON AVE"),
          "655 N Riverpoint Blvd": (47.6600, -117.4000, "655 N RIVERPOINT BLVD"),
          "999 E Nowhere": None,
          "3164 E 10th Ave": (47.6300, -117.3600, "3164 E 10TH AVE")}
asked = []
def geocode(address):
    asked.append(address)
    return places.get(address)
def since_for(h, pid, stage, fallback):
    return fallback

projects = [
    {"id": "upriver", "name": "Riverview", "address": "1777 E Upriver Dr", "units": None, "lat": 47.68, "lng": -117.37,
     "fields": [{"label": "Stage", "value": "Applied"}, {"label": "Source", "value": "x"}]},
    {"id": "riverpoint", "name": "Riverpoint Multifamily", "address": "643 N Riverpoint Blvd", "units": 64,
     "lat": 47.66005, "lng": -117.40005, "fields": []},
    {"id": "threshold", "name": "The Threshold", "address": "1727 E Hartson Ave", "units": 43, "lat": 47.64,
     "lng": -117.38, "fields": []},
]
records = {"B1": {"kind": "building", "lat": 47.6300, "lng": -117.36003, "address": "3164 E 10TH AVE"},
           "B2": {"kind": "building", "lat": 47.6503, "lng": -117.4503, "address": "2500 W PACIFIC AVE"}}
rows = [mfte(address="1777 E Upriver Dr; 1841 E Upriver Dr", units=113),
        mfte(address="655 N Riverpoint Blvd", units=65),          # the permit's address differs: near enough
        mfte(address="2430 W Pacific Ave", units=8, date="2026-07-22"),
        mfte(address="999 E Nowhere", units=20),
        mfte(address="3164 E 10th Ave", units=8, date="2025-06-02"),   # a building permit is there
        mfte(address="100 W Old St", units=30, date="2019-01-01"),
        mfte(address="1728 E Hartson Ave", units=8, date="2025-10-22"),
        mfte(address="1777 E Upriver Dr", units=113, program="p2p", term=None, date="2026-03-16"),   # stacks on Riverview
        mfte(address="655 N Riverpoint Blvd", units=None, program="conversion", term=None, date="", status="approved"),
        mfte(address="400 W Older Ln", units=40, program="p2p", term=None, date="2024-01-08"),     # too old to publish
        mfte(address="500 W Done St", units=40, program="conversion", term=None, date="2026-05-01", status="final")]
awards = [award(project="Threshold Project", address="1727 E Hartson Ave", amount=1599098),
          award(project="The Threshold", program="HOME", amount=250000, affordable_units=20, ami="≤60% AMI"),
          award(project="Chalice Place", affordable_units=85)]
cache = {}
out, warnings, changed = inc.apply(projects, records, cache, geocode, since_for, {}, date(2026, 11, 28), rows, awards)
by = {p["id"]: p for p in projects + out}

up = by["upriver"]
check(up["units"] == 113 and up["mfteContract"]["units"] == 113 and up["unitsSource"] == "city MFTE contract", up)
check(up["fields"][2]["value"] == "Conditional contract for 113 homes, 8-year exemption; approved Feb. 9, 2026",
      up["fields"][2])
check(by["riverpoint"]["units"] == 64 and by["riverpoint"]["mfteContract"], "matched by nearness; hand units kept")
check([p["id"] for p in out] == ["mfte-1728-e-hartson-ave", "mfte-2430-w-pacific-ave"],
      f"new projects; 1728 is its own across the street {[p['id'] for p in out]}")
new = out[1]
check(new["status"] == "Pre-Application" and new["units"] == 8 and new["name"] == "2430 W Pacific Ave Multifamily"
      and new["lat"] == 47.65, new)
import review_queue  # noqa: E402
queue = {i["key"]: i for i in review_queue.ITEMS}
check(any(i["kind"] == "place" and i["address"] == "999 E Nowhere" for i in queue.values())
      and not any("999 E Nowhere" in w for w in warnings), "unplaced: a row to place on /admin/, not a note too")
check(queue["CONTRACT-MFTE-2430-W-PACIFIC-AVE"]["kind"] == "contract"
      and queue["CONTRACT-MFTE-2430-W-PACIFIC-AVE"]["projectId"] == "mfte-2430-w-pacific-ave"
      and not any("from its contract. Hide" in w for w in warnings), "added from a contract: a row to check, not a note (issue 197)")
check(not any(p.get("address") == "3164 E 10th Ave" for p in out), "a building permit there: no new project")
check(not any(p.get("address") == "100 W Old St" for p in out), "an expired contract adds no project")
check(changed and "address:2430 W PACIFIC AVE" in cache, "locator answers cached")

th = by["threshold"]
labels = {f["label"]: f["value"] for f in th["fields"]}
check(labels.get("Income-restricted homes") == "20 (≤60% AMI)", labels)
check(labels.get("Funding") == "City of Spokane 2025 round $1,599,098 (2025); City of Spokane HOME $250,000 (2025)", labels)
check(th["incomeRestricted"] == 20 and len(th["sourceUrls"]) == 1, th)
check("AWARD-CHALICE-PLACE" in {i["key"] for i in review_queue.ITEMS} and not any("Chalice Place" in w for w in warnings)
      and not any(p.get("name") == "Chalice Place" for p in out), "an award with no address: a row to place, no project, no repeat note")

# Across the street or down the block is another project.
check(inc.same_block({"643 N RIVERPOINT"}, {"655 N RIVERPOINT"}), "same side, a few doors")
check(not inc.same_block({"1728 E HARTSON"}, {"1727 E HARTSON"}), "across the street")
check(not inc.same_block({"3164 E 10TH"}, {"3196 E 10TH"}), "down the block")
check(inc.same_block({"3164 E 10TH"}, set()), "no address: nearness decides")
check("mfteContract" not in by["threshold"], "Threshold (1727) isn't the 1728 contract")

# The incentives list: one entry per program, MFTE first; stacked programs both show.
check([(e["program"], e["term"], e["status"]) for e in up["incentives"]] == [("mfte", 8, "approved"), ("p2p", None, "approved")],
      up["incentives"])
labels = [f["label"] for f in up["fields"]]
check(labels == ["Stage", "Housing units", "MFTE contract", "Parking 2 People contract", "Source"], labels)
check(up["fields"][3]["value"] == "Conditional contract for 113 homes; approved March 16, 2026", up["fields"][3])
rp = by["riverpoint"]
check([e["program"] for e in rp["incentives"]] == ["mfte", "conversion"] and rp["units"] == 64, rp["incentives"])
check({f["label"]: f["value"] for f in rp["fields"]}["Commercial Conversion contract"] == "Conditional contract",
      "an undated contract from the news: no date, no homes")
check(not any(p["address"] in ("400 W Older Ln", "500 W Done St") for p in out), "old or finished: not published")
check(inc.incentive_line({"program": "mfte", "term": 12, "status": "final", "units": 44}) ==
      "Final certificate issued, 12-year exemption", "final MFTE")

# A final certificate issued this year puts a finished project on the map as
# Complete, even with permits there; one finished before 2026 stays off.
done = []
out2, _, _ = inc.apply(done, records, {}, lambda a: places.get(a) or (47.61, -117.41, a.upper()), since_for, {}, date(2026, 11, 28),
                       incentive_rows=[mfte(address="3164 E 10th Ave", units=8, term=12, status="final", final_date="2026-10-19", date="2025-06-02"),
                                       mfte(address="9 W Old Ave", units=12, status="final", final_date="2025-12-18", date="2023-01-01")],
                       award_rows=[])
check([(p["address"], p["status"], p["statusUpdated"]) for p in out2] == [("3164 E 10th Ave", "Complete", "2026-10-19")], out2)
check(out2[0]["incentives"][0]["finalDate"] == "2026-10-19" and
      {f["label"]: f["value"] for f in out2[0]["fields"]}["MFTE contract"] == "Final certificate issued, 12-year exemption; Oct. 19, 2026",
      out2[0]["fields"])

# A contract approved more than 5 years ago on a project that never got a permit has lapsed.
stale = [{"id": "s", "name": "Stale", "address": "1 E Gone Ave", "status": "Pre-Application", "fields": []},
         {"id": "b", "name": "Built", "address": "2 E Done Ave", "status": "Complete", "fields": []}]
inc.apply(stale, {}, {}, None, since_for, {}, date(2026, 11, 28),
          incentive_rows=[mfte(address="1 E Gone Ave", units=10, date="2020-06-01"),
                          mfte(address="2 E Done Ave", units=10, date="2020-06-01")], award_rows=[])
check("incentives" not in stale[0] and stale[1]["incentives"][0]["program"] == "mfte", "lapsed vs built")

# Next build: the cache answers, the locator isn't asked again.
asked.clear()
inc.apply([dict(p, fields=[]) for p in projects], records, cache, geocode, since_for, {}, date(2026, 11, 28),
          [mfte(address="2430 W Pacific Ave", units=8, date="2026-07-22")], [])
check(asked == [], asked)

# Same as… (issue 201): the 2430 W Pacific contract is The Threshold under another address, so it
# attaches there and no project of its own is made; found by permits when The Threshold's id changes.
mine = [dict(p, fields=[], incentives=[]) for p in projects]
mine[2]["permitNumbers"] = ["B2499999BLDC"]
got, _, _ = inc.apply(mine, records, cache, geocode, since_for, {}, date(2026, 11, 28),
                      [mfte(address="2430 W Pacific Ave", units=8, date="2026-07-22")], [],
                      same_as={"mfte-2430-w-pacific-ave": {"into": "threshold", "intoPermits": []}})
check(got == [] and [e["program"] for e in mine[2]["incentives"]] == ["mfte"], "same as: the contract is The Threshold's")
mine = [dict(p, fields=[], incentives=[]) for p in mine]
got, _, _ = inc.apply(mine, records, cache, geocode, since_for, {}, date(2026, 11, 28),
                      [mfte(address="2430 W Pacific Ave", units=8, date="2026-07-22")], [],
                      same_as={"mfte-2430-w-pacific-ave": {"into": "gone", "intoPermits": ["B2499999BLDC"]}})
check(got == [] and mine[2]["incentives"], "same as: found by its permits")

# The agenda reader on the city's own wording.
text = """OPR 2026-0671 Conditional Multifamily Tax Exemption Contract with NYG Real Estate Holdings, for the
property located at 1207 W. Cora, 2011 W. Cora, and 1215 W. Cora to create 12 dwelling units. Following
construction, the project intends to finalize under the 8-year exemption.
Conditional Multifamily Tax Exemption contract with Riverview Care Center and Riverview Lutheran
Retirement Community, for the property located at 1777 and 1841 E Upriver Dr, to create 113 dwelling units.
Following construction the project intends to finalize under the 8yr exemption.
Multiple Family Housing Property Tax Exemption Conditional Agreement with Millennium Monroe 2 for the
property located at 2002 N. Monroe Street, to create 43dwelling units.
Conditional Multifamily Tax Exemption contract with Riverview Care Center and Riverview Lutheran
Retirement Community, for the property located at 1777 and 1841 E Upriver Dr, to create 113 dwelling units."""
found = agendas.read("official-gazette-2026-09-30.pdf", text)
check([(r["address"], r["units"], r["term"]) for r in found] == [
    ("1207 W Cora; 2011 W Cora; 1215 W Cora", "12", "8"),
    ("1777 E Upriver Dr; 1841 E Upriver Dr", "113", "8"),
    ("2002 N Monroe Street", "43", "")], found)
check(all(r["date"] == "2026-09-30" and r["program"] == "mfte" for r in found), "date from the file name")

# Parking 2 People and Commercial Conversion wording (Gazettes, March and June 2026; Range, Sept. 2026).
text = """Parking 2 People Sales and use Tax Deferral and Conditional Agreement with the Northeast Public Development
Authority for the future mixed-use building at 3011 E. Wellesley Avenue, to create 35 dwelling units.
Conditional Pavement to People Contract with Millennium Monroe, LLC, for the property located at 2002 N.
Monroe Street, to create 43 workforce housing units using the sales and use tax deferral.
Approval of a conditional commercial building conversion contract with Nodo Spokane LLC to create 25 residential
units on the property at 126 W Sinto Ave in the Emerson/Garfield neighborhood.
Multiple Family Housing Property Tax Exemption Conditional Agreement with Millennium Monroe 2 for the
property located at 2002 N. Monroe Street, to create 43dwelling units."""
found = agendas.read("official-gazette-2026-06-24.pdf", text)
check([(r["program"], r["address"], r["units"], r["applicant"]) for r in found] == [
    ("p2p", "3011 E Wellesley Avenue", "35", "the Northeast Public Development Authority"),
    ("p2p", "2002 N Monroe Street", "43", "Millennium Monroe, LLC"),
    ("conversion", "126 W Sinto Ave", "25", "Nodo Spokane LLC"),
    ("mfte", "2002 N Monroe Street", "43", "Millennium Monroe 2")], found)

# The county parcel fallback: one parcel with that address, or nothing.
one = {"features": [{"attributes": {"PID_NUM": "35073.1212", "site_address": "2002 N MONROE ST"},
                     "geometry": {"rings": [[[-117.43, 47.67], [-117.429, 47.67], [-117.429, 47.671], [-117.43, 47.671], [-117.43, 47.67]]]}}]}
hit = inc.county_address("2002 N Monroe St", get=lambda url, params: one)
check(hit and hit[2] == "2002 N MONROE ST" and abs(hit[0] - 47.6705) < 0.001, hit)
two = {"features": one["features"] + [dict(one["features"][0], attributes={"PID_NUM": "9", "site_address": "2002 N MONROE ST"})]}
check(inc.county_address("2002 N Monroe St", get=lambda url, params: two) is None, "ambiguous: no")
check(inc.county_address("Canyon Bluff", get=lambda url, params: one) is None, "no house number: no")

# The hand-kept lists in data/ read cleanly.
rows = inc.load_incentives()
check(len(rows) >= 50 and {r["program"] for r in rows} == {"mfte", "p2p", "conversion"}, "data/incentives.csv")
check(len({(r["program"], min(r["_keys"])) for r in rows}) == len(rows), "each contract once")
check(len(inc.load_awards()) >= 5, "data/affordable-awards.csv")

print(f"{ok} checks passed")
