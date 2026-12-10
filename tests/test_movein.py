"""movein.py: water meters installed and the city's rental registry. Which
meters count (inside the parcel, after the first building permit), the
baseline vs. newly seen registrations, the move to Complete (Anthony's rule:
a registration within 20% of the home count), the timeline lines and the
Latest posts. No network: the city's layers are faked."""
import os, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import latest
import milestones
import movein

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1


def square(x0, y0, size=0.001):
    return [[[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]]]


def ms(iso):
    from datetime import datetime, timezone
    return int(datetime.fromisoformat(iso + "T08:00:00").replace(tzinfo=timezone.utc).timestamp() * 1000)


BLDG = {"id": "B2500001BLDC", "type": "Commercial Building New", "status": "Issued", "opened": "2025-03-01"}


def proj(pid, **kw):
    base = {"id": pid, "name": pid.title(), "neighborhood": "Logan", "status": "Under Construction", "units": 24,
            "parcels": [], "permits": [BLDG], "address": "", "fields": [{"label": "Stage", "value": "Under Construction"}]}
    base.update(kw)
    return base


RENTALS = [
    {"RecordID": "E1RRAP", "ParcelID": "25122.2802", "StreetAddressFull": "2303 W NORTHWEST BLVD", "TotalUnits": 22,
     "BuildingType": "apartment building"},
    {"RecordID": "E2RRAP", "ParcelID": "35102.3801", "StreetAddressFull": "3024 E JACKSON AVE", "TotalUnits": 3,
     "BuildingType": "triplex"},
    {"RecordID": "E3RRAP", "ParcelID": "99999.0001", "StreetAddressFull": "10 N MAIN ST, #2", "TotalUnits": 8,
     "BuildingType": "apartment building"},
]
METERS = [  # (x, y, day): two inside alpha's parcel after its permit, one before, one next door
    {"attributes": {"OBJECTID": 1, "InstallDate": ms("2026-10-02")}, "geometry": {"x": -117.4995, "y": 47.6005}},
    {"attributes": {"OBJECTID": 2, "InstallDate": ms("2026-11-14")}, "geometry": {"x": -117.4991, "y": 47.6002}},
    {"attributes": {"OBJECTID": 3, "InstallDate": ms("2024-06-01")}, "geometry": {"x": -117.4993, "y": 47.6003}},
    {"attributes": {"OBJECTID": 4, "InstallDate": ms("2026-10-03")}, "geometry": {"x": -117.4970, "y": 47.6005}},
]
PARCEL_FEATURES = [{"attributes": {"parcel": "25122.2802"}, "geometry": {"rings": square(-117.5, 47.6)}}]


def fake(rentals):
    def get(url, params):
        if url == movein.RENTALS:
            return {"features": [{"attributes": a} for a in rentals]}
        if url == movein.METERS:
            return {"features": METERS}
        if url == movein.PARCELS:
            return {"features": [f for f in PARCEL_FEATURES if f["attributes"]["parcel"] in params["where"]]}
        raise AssertionError(url)
    return get


def projects():
    return [
        proj("alpha", parcels=["25122.2802"]),                                  # 24 homes; 22 registered: within 20%
        proj("beta", parcels=["35102.3801"], units=12),                          # 3 registered: not close
        proj("gamma", address="10 N Main St", units=8, status="Applied"),        # matched by address; Applied stays
        proj("delta", parcels=["25122.2802"], permits=[]),                       # no building permit: nothing
    ]


with tempfile.TemporaryDirectory() as tmp:
    cache = os.path.join(tmp, "move-in.json")

    # First run: every registration is the baseline (no date, never posted).
    ps = projects()
    notes = movein.assign(ps, today="2026-12-10", get=fake(RENTALS), path=cache)
    by = {p["id"]: p for p in ps}
    check(by["alpha"]["meters"] == {"count": 2, "first": "2026-10-02", "last": "2026-11-14"},
          f"only meters inside the parcel, after the permit: {by['alpha'].get('meters')}")
    check("meters" not in by["delta"] and "rental" not in by["delta"], "no building permit, no signs")
    check(by["alpha"]["rental"] == {"homes": 22, "kind": "apartment building", "since": "", "records": ["E1RRAP"]},
          f"baseline registration: {by['alpha']['rental']}")
    check(by["gamma"]["rental"]["records"] == ["E3RRAP"], "matched by street address")

    # Anthony's rule: within 20% of the home count moves it to Complete.
    check(by["alpha"]["status"] == "Complete" and by["alpha"]["stageSource"].startswith("city rental registry"),
          "22 of 24 homes registered: Complete")
    check(by["alpha"]["fields"][0]["value"] == "Complete", "the Stage line follows")
    check(by["beta"]["status"] == "Under Construction", "3 of 12 homes: not finished")
    check(by["gamma"]["status"] == "Applied", "an Applied project never jumps to Complete")
    check(any("moved from Under Construction to Complete" in n for n in notes), "a build note says so")
    check(by["alpha"]["statusUpdated"] == "2026-11-14",
          f"a baseline registration has no date: the last meter stands in, not today: {by['alpha']['statusUpdated']}")

    # Redband C & D (Dec 2026): permits approved but never issued, and the
    # registration is the older building on the same lot.
    ps = [proj("eps", parcels=["25122.2802"], status="Approved", units=22,
               permits=[dict(BLDG, status="Plan Review Approved Extended")])]
    movein.assign(ps, today="2026-12-10", get=fake(RENTALS), path=cache)
    check(ps[0]["status"] == "Approved", "no issued building permit, no Complete")

    # Second run: a new registration is stamped with the day it was first seen.
    ps = projects()
    movein.assign(ps, today="2026-12-11",
                  get=fake(RENTALS + [{"RecordID": "E4RRAP", "ParcelID": "35102.3801", "StreetAddressFull": "",
                                       "TotalUnits": 9, "BuildingType": "apartment building"}]), path=cache)
    by = {p["id"]: p for p in ps}
    check(by["beta"]["rental"]["since"] == "2026-12-11" and by["beta"]["rental"]["homes"] == 12,
          f"new registration stamped, homes summed: {by['beta']['rental']}")
    check(by["beta"]["status"] == "Complete", "3 + 9 = 12 homes registered: Complete")
    check(by["alpha"]["rental"]["since"] == "", "the baseline keeps no date")

    # The city's server down: the cached registrations stay; meters skip the day.
    def down(url, params):
        raise OSError("timed out")
    ps = projects()
    notes = movein.assign(ps, today="2026-12-12", get=down, path=cache)
    by = {p["id"]: p for p in ps}
    check(by["beta"]["rental"]["since"] == "2026-12-11", "cached registrations survive an outage")
    check("meters" not in by["alpha"] and any("water meters unavailable" in n for n in notes), "meters skip the day")

# Timeline lines.
p = proj("alpha", meters={"count": 2, "first": "2026-10-02", "last": "2026-11-14"},
         rental={"homes": 24, "since": "2026-12-11", "records": ["E1"]})
labels = {e["label"]: e["date"] for e in milestones.milestones_for(p, {}, {}, {})}
check(labels.get("First of 2 water meters installed") == "2026-10-02", f"meter milestone: {labels}")
check(labels.get("Registered as a rental (24 homes)") == "2026-12-11", f"rental milestone: {labels}")
check(sum(1 for e in milestones.milestones_for(dict(p, plat={"finalDate": "2026-01-02"}), {}, {}, {})
          if e["label"] == "Final plat recorded") == 1, "the final plat is listed once")
check(not any("rental" in e["label"] for e in milestones.milestones_for(dict(p, rental={"homes": 24, "since": ""}), {}, {}, {})),
      "a baseline registration has no date, so no timeline line")

# Latest posts.
p["milestones"] = milestones.milestones_for(p, {}, {}, {})
posts = {x["kind"]: x for x in latest.dated_posts([p], "2026-01-01")}
check(posts["meters"]["text"] == "First of two water meters installed at Alpha, 24 homes in Logan, a late step in construction.",
      posts["meters"]["text"])
check(posts["rental"]["text"] == "Alpha, 24 homes in Logan, is now registered with the city as a rental." and posts["rental"]["detected"],
      posts["rental"])
q = dict(p, stageSource="city rental registry: 24 homes registered as a rental")
check("rental" not in {x["kind"] for x in latest.dated_posts([q], "2026-01-01")},
      "no rental post when the registration finished it: the finished post says so")

print(f"test_movein: {ok} checks passed")
