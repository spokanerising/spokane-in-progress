"""Parcel numbers for projects that came in with only an address (build.fill_parcels).

The county parcel under the project's pin is used only when its site address
has the same house number; a typed parcel number is never replaced; "none
there" is cached and re-asked after 30 days; a county outage caches nothing.
"""
import json, os, sys, tempfile, urllib.parse
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
work = tempfile.mkdtemp()
os.chdir(work); os.makedirs("data")
import build

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

# The county's answers, by pin.
COUNTY = {
    (47.647941, -117.396): ("35201.0111", "926 E 8TH AVE"),     # matches
    (47.68, -117.38): ("36081.1234", "2519 E UPRIVER DR"),       # lot next door
    (47.7128, -117.36): ("36301.0001", "2741 E DALKE LN"),       # inside a range
    (47.70, -117.40): ("36301.0002", ""),                         # vacant lot, no site address
}
calls = []
def county(lat, lng):
    calls.append((lat, lng))
    if (lat, lng) == (47.60, -117.30):
        raise OSError("county down")
    return COUNTY.get((lat, lng))

def proj(i, address, lat, lng, parcel=""):
    return {"id": i, "name": i, "address": address, "lat": lat, "lng": lng, "parcelId": parcel}

today = date(2026, 12, 3)
projects = [
    proj("match", "926 E 8th Ave", 47.647941, -117.396),
    proj("neighbor", "2517 E Upriver Dr", 47.68, -117.38),
    proj("range", "2715-2779 E Dalke Ln", 47.7128, -117.36),
    proj("vacant", "1503 S Rustle St", 47.70, -117.40),
    proj("typed", "926 E 8th Ave", 47.647941, -117.396, parcel="35201.9999"),
    proj("street", "315 W 9th Ave", 47.65, -117.42),          # pin in the street: no parcel
    proj("down", "1 N Nowhere St", 47.60, -117.30),
    proj("nopin", "2 N Nowhere St", None, None),
]
cache = {}
notes = build.fill_parcels(projects, cache, lookup=county, today=today)
by = {p["id"]: p for p in projects}
check(by["match"]["parcelId"] == "35201.0111", "matching house number fills the parcel")
check(by["neighbor"]["parcelId"] == "", "a different house number adds nothing")
check(any("2517 E Upriver Dr" in n for n in notes), "the mismatch is a build note")
check(by["range"]["parcelId"] == "36301.0001", "a number inside a range fits")
check(by["vacant"]["parcelId"] == "36301.0002", "a parcel with no site address can't disagree")
check(by["typed"]["parcelId"] == "35201.9999", "a typed parcel number is never replaced")
check(by["street"]["parcelId"] == "", "no parcel under the pin, nothing added")
check(by["down"]["parcelId"] == "", "county down, nothing added")
check("at:47.600000,-117.300000" not in cache, "an outage is not cached")
check(cache["at:47.650000,-117.420000"]["parcel"] is None, "'none there' is cached")
check((None, None) not in calls and len(calls) == 6, f"one question per pin, none for typed or pinless: {calls}")
check(os.path.exists(os.path.join("data", "geocache.json")), "cache saved")

# Second build: answers from the cache, no new questions except the outage.
calls.clear()
again = [proj("match", "926 E 8th Ave", 47.647941, -117.396), proj("street", "315 W 9th Ave", 47.65, -117.42),
         proj("down", "1 N Nowhere St", 47.60, -117.30)]
build.fill_parcels(again, cache, lookup=county, today=today)
check(again[0]["parcelId"] == "35201.0111", "cached hit fills")
check(calls == [(47.60, -117.30)], f"only the outage is asked again: {calls}")

# A month later, "none there" is asked again (a new lot may have been drawn).
calls.clear()
build.fill_parcels([proj("street", "315 W 9th Ave", 47.65, -117.42)], cache, lookup=county, today=date(2027, 1, 10))
check(calls == [(47.65, -117.42)], "'none there' rechecked after 30 days")

# The real county reply shape.
payload = {"features": [{"attributes": {"PID_NUM": "35201.0111 ", "site_address": "926  E 8TH AVE"}}]}
class Resp:
    def __init__(self, body): self.body = body
    def read(self): return self.body
    def __enter__(self): return self
    def __exit__(self, *a): return False
seen = {}
def fake_urlopen(request, timeout=30):
    seen["q"] = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)
    return Resp(json.dumps(payload).encode())
build.net.urlopen, real = fake_urlopen, build.net.urlopen
try:
    check(build.lookup_parcel_and_address_at(47.6479, -117.396) == ("35201.0111", "926 E 8TH AVE"), "parses the reply")
    check(build.lookup_parcel_at(47.6479, -117.396) == "35201.0111", "issue 124's lookup still returns just the number")
    check(seen["q"]["geometry"] == ["-117.396,47.6479"], "asks with lng,lat")
    payload = {"features": []}
    check(build.lookup_parcel_at(47.6, -117.3) is None, "nothing there")
finally:
    build.net.urlopen = real

print(f"parcel from pin: {ok} checks passed")

# ---- Permits by parcel (issue #155): permit-less projects pick up the
# building and pre-development records on their parcel.
def rec(i, t, kind, opened, status="Issued", parcel="35201.0111", housing=False):
    return {"id": i, "type": t, "kind": kind, "opened": opened, "status": status, "parcel": parcel,
            "notes": "", "address": "", "aca": f"https://aca/{i}", "lat": None, "lng": None, "housing": housing}
recs = [rec("B2415022BLDC", "Commercial Change of Use", "building", "2024-08-21"),
        rec("B2419358ELEC", "Electrical ePermit", "trade", "2024-10-28"),
        rec("B1900001BLDC", "Commercial Building New", "building", "2019-01-01"),        # too old
        rec("B2500002BLDC", "Commercial Building New", "building", "2025-01-01", parcel="35201.0222")]  # claimed
by_parcel = build.by_parcel_index({r["id"]: r for r in recs})
stage_calls = []
real_assess = build.cr.assess
build.cr.assess = lambda own, sib, wk: (stage_calls.append(([r["id"] for r in own], [r["id"] for r in sib]))
                                        or ("Under Construction", 0, 0, 0, ["building permit issued"]))
try:
    ps = [{"id": "conversion-411", "name": "411 W 1st", "parcelId": "35201.0111", "status": "Pre-Application",
           "permitNumbers": [], "permits": [], "fields": [{"label": "Stage", "value": "Pre-Application"},
                                                          {"label": "Housing units", "value": "40"}]},
          {"id": "other", "parcelId": "35201.0222", "permitNumbers": ["B2500002BLDC"], "status": "Applied"},
          {"id": "mfte-x", "parcelId": "35201.0222", "permitNumbers": [], "status": "Applied", "fields": []},
          {"id": "plat-y", "parcelId": "35201.0111", "permitNumbers": [], "status": "Applied"},
          {"id": "stalled", "parcelId": "35201.0111", "permitNumbers": [], "status": "Stalled", "fields": []}]
    hist = {}
    notes = build.link_parcel_permits(ps, {r["id"]: r for r in recs}, by_parcel, {}, hist, today=date(2026, 12, 3))
finally:
    build.cr.assess = real_assess
p = ps[0]
check(p["permitNumbers"][0] == "B2415022BLDC" and "B1900001BLDC" not in p["permitNumbers"],
      f"recent building record linked, old one not: {p['permitNumbers']}")
check("B2419358ELEC" in p["permitNumbers"], "trade permits on the parcel listed too")
check(stage_calls[0][0] == ["B2415022BLDC"], "assessed on its own building record")
check(p["status"] == "Under Construction" and p["fields"][0]["value"] == "Under Construction", "stage moved forward")
check(p["fields"][2]["label"] == "Permit application" and p["fields"][2]["value"] == "https://aca/B2415022BLDC",
      "application link added after Housing units")
check(any("411 W 1st" in n for n in notes), "build note for the stage move")
check(ps[2]["permitNumbers"] == [], "a permit another project owns isn't taken")
check(ps[3]["permitNumbers"] == [], "plats left alone")
check(ps[4]["permitNumbers"] == [], "first project to claim a permit keeps it")
print(f"parcel from pin + permits by parcel: {ok} checks passed")
