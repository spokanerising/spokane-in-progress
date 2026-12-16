"""zoning_rules.py and data/zoning-rules.json (issue 298): every zone label on
the city's map resolves to rules with a code citation, the label's suffix and
center type set the height, the stale Height field never does, and odd labels
are flagged for a person to check."""
import os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import zoning_rules as zr  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

D = zr.load()

# Every distinct (ZoneLabel, Center) on the city's zoning layer, Dec 9, 2026.
ON_MAP = [
    ("CA1", "EC"), ("CB-150", ""), ("CB-55", ""), ("CB-70", ""), ("CC1-DC", "DC"), ("CC1-EC", ""), ("CC1-EC", "EC"),
    ("CC1-NC", "NC"), ("CC2-DC", ""), ("CC2-DC", "DC"), ("CC2-EC", "EC"), ("CC2-NC", "NC"), ("CC4-DC", "DC"),
    ("CC4-DC", "EC"), ("CC4-EC", "EC"), ("CC4-NC", "NC"), ("DTC-100", ""), ("DTC", ""), ("DTG-100", ""),
    ("DTG-150", ""), ("DTG-70", ""), ("DTG", ""), ("DTS", ""), ("DTU", ""), ("GC-150", ""), ("GC-70", ""),
    ("GC-75", ""), ("HI", ""), ("LI", ""), ("NR-35", ""), ("NR-40", ""), ("NR-55", ""), ("O-150", ""), ("O-35", ""),
    ("O-55", ""), ("OR-150", ""), ("OR-35", ""), ("OR-40", ""), ("OR-55", ""), ("OR-70", ""), ("R1", ""), ("R1", " "),
    ("R2", ""), ("RA", ""), ("RHD-35", ""), ("RHD-55", ""), ("RHD-70", ""), ("RHD-75", ""), ("RMF-40", ""), ("RMF", ""),
]

for label, center in ON_MAP:
    r = zr.resolve(label, center)
    check(r is not None, f"{label} resolves")
    if not r["modeled"]:
        check(r.get("why"), f"{label}: a zone left out says why")
        continue
    check("heightFt" in r, f"{label} has a height (or None for no limit)")
    check(r["cite"].get("all"), f"{label} cites its code section")
    check("setbacks" in r and "coverage" in r, f"{label} has setbacks and coverage")

# Heights.
check(zr.resolve("R1")["heightFt"] == 40, "R1 is 40 ft")
check(zr.resolve("RA")["heightFt"] == 35, "RA is 35 ft")
check(zr.resolve("RMF")["heightFt"] == 40, "plain RMF is 40 ft, not the layer's stale 35")
check(zr.resolve("RHD-55")["heightFt"] == 55 and not zr.resolve("RHD-55")["flags"], "RHD-55 from its label, no flag")
r = zr.resolve("RHD-70")
check(r["heightFt"] == 75 and r["flags"], "RHD-70 isn't a height the code lists: the code wins (75), flagged")
check(zr.resolve("RHD-35")["heightFt"] == 40, "RHD-35: the code's 40")
check(zr.resolve("GC-70")["heightFt"] == 70, "GC-70 is 70 ft whatever the Height field says")
check(zr.resolve("CB-150")["heightFt"] == 150, "CB-150")
check(zr.resolve("NR-35")["heightFt"] == 35, "NR-35")

r = zr.resolve("CC1-NC")
check(r["heightFt"] == 55 and r["bonusHeightFt"] == 70 and r["center"] == "NC", "CC1 neighborhood center: 55, 70 with a bonus")
check(zr.resolve("CC1-DC")["heightFt"] == 75, "CC1 district center: 75")
check(zr.resolve("CC2-EC")["heightFt"] == 150 and "bonusHeightFt" not in zr.resolve("CC2-EC"), "employment center: 150, no bonus")
check(zr.resolve("CC4-DC")["heightFt"] == 55, "CC4 district center: 55")
r = zr.resolve("CC4-DC", "EC")
check(r["heightFt"] == 55 and r["flags"], "label beats a disagreeing Center field, and is flagged")
check(zr.resolve("CC1", "DC")["heightFt"] == 75, "center type from the Center field when the label lacks it")
r = zr.resolve("CC1", "")
check(r["heightFt"] == 55 and r["flags"], "no center type at all: the most cautious height, flagged")

check(zr.resolve("DTC")["heightFt"] is None, "DTC has no height limit")
check(zr.resolve("DTC-100")["heightFt"] == 100, "DTC-100")
check(zr.resolve("DTG")["heightFt"] is None and zr.resolve("DTG")["baseStories"] == 12, "DTG without a map height: no practical limit")
check(zr.resolve("DTU")["heightFt"] is None and zr.resolve("DTS")["heightFt"] is None, "DTU, DTS: no practical limit")
check(zr.resolve("DTG-70")["heightFt"] == 70, "DTG-70 from its label")
r = zr.resolve("CA1", "EC")
check(r["modeled"] and r["heightFt"] == 75 and r["setbacks"]["nextToRMF"] == 5 and r["maxFrontSetback"] == 15, "CA1, North Hamilton form-based code")
ov = zr.load()["overlays"]
check(ov["CC3"]["effect"] in ("choice", "stricter") and zr.resolve(ov["CC3"]["standards"]), "CC3 overlay: names a known CC zone to compare with")
check(ov["N River"]["coverage"] == 0.75 and ov["N River"]["minSiteSqFt"] == 20000, "North River Overlay: 75% coverage on big sites (17C.160.010)")

# Setbacks, coverage, planes and transitions.
r = zr.resolve("R1")
check(r["setbacks"] == {"front": 10, "side": 5, "sideNarrow": 3, "streetSide": 5, "rear": 15}, "R1 setbacks")
check(r["coverage"] == 0.65 and r["coverageBonus"] == 0.8, "R1 coverage 65%, 80% with the bonus")
check(r["anglePlane"] == {"startFt": 25, "rise": 2, "run": 1}, "R1 angled side plane: 25 ft, then 2 up for 1 in")
check(zr.resolve("R2")["coverage"] == 0.8, "R2 coverage 80%")
check(zr.resolve("RMF")["setbacks"]["rear"] == 10 and "anglePlane" not in zr.resolve("RMF"), "RMF rear 10, no angled plane")
check(zr.resolve("RHD-55")["transition"]["withinFt"] == 40, "RMF/RHD step down within 40 ft of R1/R2")
check(zr.resolve("CB-55")["transition"]["withinFt"] == 150, "commercial steps down within 150 ft of R1/R2")
check(zr.resolve("CB-55")["setbacks"]["nextToR"] == 10, "commercial: 10 ft from R-zoned lots")
check(zr.resolve("LI")["transition"]["startFt"] == 30, "industrial transition starts at 30 ft")
check(zr.resolve("LI")["homes"] == "limited", "industrial homes are limited")

# Floors.
check(zr.floors(zr.resolve("R1")) == 4, "40 ft is four 10-ft floors")
check(zr.floors(zr.resolve("CC1-NC")) == 5, "55 ft mixed use: a 14-ft ground floor and four more")
check(zr.floors(zr.resolve("DTC")) is None, "no limit, no floor count")

# Labels this file doesn't know.
check(zr.resolve("XYZ") is None and zr.resolve("") is None, "unknown labels resolve to None")
check(zr.parse("RHD-55") == ("RHD", 55, None) and zr.parse("cc1-nc") == ("CC1", None, "NC"), "label parsing")

print(f"test_zoning_rules: {ok} checks passed")
