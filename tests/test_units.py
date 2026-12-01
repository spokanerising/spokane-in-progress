"""Unit counts read from permit descriptions: counts multiply, and wording
that says "several buildings" without a number gives no count rather than a
low one."""
import os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import city_records as cr

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

BUILDING = [
    ("two sixplexes", 12), ("Two Sixplexes - Bldg A & B", 12), ("2 fourplexes", 8),
    ("Two 4-plexes", 8), ("three duplexes", 6), ("(2) 6-plex buildings", 12),
    ("12 new duplexes", 24), ("two triplexes on separate lots", 6),
    ("a fourplex on each of 3 lots", 12), ("fourplex on two lots", 8),
    ("one sixplex on each lot", None),
    ("24 unit apartment", 24), ("sixplex", 6), ("8-plex", 8), ("New Duplex", 2),
    ("10th Ave. Fourplexes", 4),                 # one building per permit
    ("Lot 3 duplex", 2), ("#2 duplex", 2), ("Bldg 2 Fourplex", 4),
    ("Ryan Buth - 4315 4 Plex", 4), ("3140 DUPLEX", 2),
    ("New Townhouse - 1 of 2 Attached SFR", 1), ("Detached 6 unit Garage", None),
]
PREDEV = [
    ("1611 W 9th Sixplexes", None), ("Pacific Ave Duplexes", None),
    ("Two Sixplexes", 12), ("Hamblen Condos", None), ("Mission Fourplex", 4),
]
for notes, want in BUILDING:
    got = cr.units_from_notes({"notes": notes, "type": "Residential Building Permit"})
    check(got == want, f"{notes!r}: {got}, expected {want}")
for notes, want in PREDEV:
    got = cr.units_from_notes({"notes": notes, "type": "Pre-Development Conference"})
    check(got == want, f"pre-dev {notes!r}: {got}, expected {want}")

# Wider wording (issue 109): plex words with or without a hyphen, "six-unit", "with six apartments".
WIDER = [
    ("New 6-plex", 6), ("six-plex apartments", 6), ("six plex", 6), ("Six unit apartment", 6),
    ("six-unit apartment", 6), ("building with six apartments", 6), ("New 3 story 6 plex", 6),
    ("Garnet 4-Plex", 4), ("UDV 1st Ave 4 story 24-unit apartment", 24), ("four townhomes", 4),
    ("NEW 156 UNIT APARTMENT BUILDING", 156), ("eight-plex", 8),
]
for notes, want in WIDER:
    got = cr.units_from_notes({"notes": notes, "type": "Commercial Building New"})
    check(got == want, f"wider {notes!r}: {got}, expected {want}")
    check(cr.HOUSING_WORDS.search(notes), f"housing words miss {notes!r}")
for notes in ["Medical office complex", "Cineplex remodel"]:
    check(not cr.HOUSING_WORDS.search(notes), f"{notes!r} isn't housing")
for notes in ["New 6-plex", "Six unit apartment", "six-plex", "Multi-family building"]:
    check(cr.kind_of({"notes": notes, "type": "Residential Building Permit"}) == "building", f"residential {notes!r}")

# Electrical permits for a new building stand in when the building permit is missing.
E = "Electrical ePermit-New Bldgs & Addtns"
check(cr.kind_of({"notes": "NEW 156 UNIT APARTMENT BUILDING", "type": E}) == "building", "elec stand-in")
for notes in ["temp service for apartment building", "New ADU Duplex", "NEW PUMP HOUSE FOR THE APARTMENTS",
              "600 amp EV servce for apartment building"]:
    check(cr.kind_of({"notes": notes, "type": E}) == "trade", f"elec {notes!r} stays a trade permit")

# Permit text used as a name moves to the description; the address is the name (issue 109).
import display_tidy as dt
p = {"autoAdded": True, "name": "New 4 story 47 unit multifamily apartment building._x000D_ _x000D_ All trade permits",
     "address": "819 S Hatch St", "description": "", "fields": []}
dt.polish([p])
check(p["name"] == "819 S Hatch St", f"name became the address: {p['name']!r}")
check(p["description"].startswith("New 4 story 47 unit"), f"text moved to description: {p['description']!r}")
for name in ["Hatch Gardens", "8th Ave Apartments Fire Restoration & New Basement Units", "10th Ave. Fourplexes",
             "Oxbow Properties 4 Unit Apartment Building", "NEPDA Mixed-Use (Apartments over Daycare)"]:
    check(not dt.looks_like_description(name), f"{name!r} is a name")
print(f"{ok} checks passed")
