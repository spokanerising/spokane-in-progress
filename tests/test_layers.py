"""layers.py: the pure-Python parts (Census math, MFTE terms, class breaks,
2010 -> 2020 tract populations). The fetching and geometry run on the GitHub
runner and are checked there by the sanity checks in write_layer()."""
import math, os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import layers as ly

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

# MFTE terms straight from the city's EligibleDuration values.
check(ly.mfte_term("8, 12, & 20yr") == ("STIA", "8, 12 or 20 years"), ly.mfte_term("8, 12, & 20yr"))
check(ly.mfte_term("12 & 20yr") == ("AHEA", "12 or 20 years"), ly.mfte_term("12 & 20yr"))
check(ly.mfte_term("") == (None, ""), "blank term")

# Proportion margins (Census handbook): 950 of 1430 renters, MOEs 192 / 189.
p, moe = ly.ratio(950, 192, 1430, 189)
check(abs(p - 0.6643) < 0.001, p)
expected = math.sqrt(192 ** 2 - p ** 2 * 189 ** 2) / 1430
check(abs(moe - expected) < 1e-9, moe)
# Negative radicand falls back to the ratio formula.
p2, moe2 = ly.ratio(10, 5, 10, 20)
check(p2 == 1 and abs(moe2 - math.sqrt(25 + 400) / 10) < 1e-9, (p2, moe2))
check(ly.ratio(5, 1, 0, 1) == (None, None), "zero base")

check(ly.reliable(100, 10) and not ly.reliable(100, 60), "CV cutoff at 30%")
check(ly.reliable(1938, None), "no margin (decennial) counts as reliable")

# The real first row from the discovery run (tract 2.01), in the API's shape.
names = (["B25003_001E", "B25003_002E", "B25003_003E", "B25064_001E", "B19013_001E", "B17001_001E", "B17001_002E",
          "B25035_001E", "B25034_001E", "B25034_010E", "B25034_011E", "B25070_001E", "B25070_007E", "B25070_008E",
          "B25070_009E", "B25070_010E", "B25070_011E", "B25003_001M", "B25003_002M", "B25003_003M", "B25064_001M",
          "B19013_001M", "B17001_001M", "B17001_002M", "B25035_001M", "B25034_001M", "B25034_010M", "B25034_011M",
          "B25070_001M", "B25070_007M", "B25070_008M", "B25070_009M", "B25070_010M", "B25070_011M"])
vals = ["1430", "950", "480", "1393", "48676", "3436", "503", "1938", "1458", "150", "759", "480", "41", "28", "35",
        "121", "7", "189", "192", "125", "294", "13155", "518", "248", "-333333333", "181", "76", "180", "125", "45",
        "35", "41", "71", "11"]
m = ly.acs_measures(dict(zip(names, vals)))
check(abs(m["renterShare"][0] - 480 / 1430) < 1e-9, m["renterShare"])     # B25003_003 is renters
check(m["medianRent"] == (1393, 294), m["medianRent"])
check(abs(m["rentBurden"][0] - (41 + 28 + 35 + 121) / (480 - 7)) < 1e-9, m["rentBurden"])
check(abs(m["pre1940"][0] - 759 / 1458) < 1e-9, m["pre1940"])
check(m["medianYearBuilt"] == (1938, None), "a -333333333 margin is no margin")
check(abs(m["poverty"][0] - 503 / 3436) < 1e-9, m["poverty"])
none = ly.acs_measures({"B25064_001E": "-666666666"})
check(none["medianRent"] == (None, None) and none["renterShare"] == (None, None), none)

# Five equal-count classes.
b = ly.quantile_breaks(list(range(1, 101)))
check(len(b) == 4 and abs(b[0] - 20.8) < 1e-9 and abs(b[-1] - 80.2) < 1e-9, b)
check(ly.quantile_breaks([1, None, 2]) == [], "too few values")

# A 2010 tract split in two 2020 tracts by land area, and one unchanged.
rel = "﻿" + "\n".join([
    "OID_TRACT_20|GEOID_TRACT_20|NAMELSAD_TRACT_20|AREALAND_TRACT_20|AREAWATER_TRACT_20|MTFCC_TRACT_20|FUNCSTAT_TRACT_20|"
    "OID_TRACT_10|GEOID_TRACT_10|NAMELSAD_TRACT_10|AREALAND_TRACT_10|AREAWATER_TRACT_10|MTFCC_TRACT_10|FUNCSTAT_TRACT_10|"
    "AREALAND_PART|AREAWATER_PART",
    "1|53063000201|x|300|0|G|S|9|53063000200|x|1000|0|G|S|300|0",
    "2|53063000202|x|700|0|G|S|9|53063000200|x|1000|0|G|S|700|0",
    "3|53063000300|x|500|0|G|S|8|53063000300|x|500|0|G|S|500|0",
    "4|53033000100|x|500|0|G|S|7|53033000100|x|500|0|G|S|500|0",  # King County, ignored
])
moved = ly.pop2010_on_2020(rel, {"53063000200": 4000, "53063000300": 2500})
check(abs(moved["53063000201"] - 1200) < 1e-9 and abs(moved["53063000202"] - 2800) < 1e-9, moved)
check(moved["53063000300"] == 2500 and "53033000100" not in moved, moved)

# Wildfire (issue #56): DNR's ratings, bare or with their labels, and WUI classes.
check([ly.hazard_rank(x) for x in ["VERY HIGH: > 2% (Greater than 1 in 50 chance)", "HIGH: < 2% (1 in 50 chance)",
       "MODERATE", "Low", "very_low", "", None, "Out of Range"]] == [4, 3, 2, 1, 0, None, None, None], "hazard ranks")
check([ly.wui_kind(x) for x in ["Wildland Urban Intermix", "WUI Interface", "Interface", "Non-WUI", "Not WUI", "", None, "Urban"]]
      == ["intermix", "interface", "interface", None, None, None, None, None], "WUI kinds")

# Tracing DNR's WUI image: legend swatches to classes, pixels to shapes.
import base64, io as _io
from PIL import Image
def swatch(rgb):
    buf = _io.BytesIO(); im = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
    for x in range(2, 18):
        for y in range(2, 18): im.putpixel((x, y), rgb + (255,))
    im.save(buf, "PNG"); return base64.b64encode(buf.getvalue()).decode()
legend = {"layers": [{"legend": [{"label": "Wildland Urban Interface", "imageData": swatch((255, 170, 0))},
                                 {"label": "Wildland Urban Intermix", "imageData": swatch((230, 0, 0))},
                                 {"label": "Urban", "imageData": swatch((200, 200, 200))},
                                 {"label": "Wildlands", "imageData": swatch((0, 120, 0))}]}]}
pal = ly.palette_from_legend(legend)
check(pal == {(255, 170, 0): "interface", (230, 0, 0): "intermix"}, pal)
img = Image.new("RGBA", (10, 4), (0, 0, 0, 0))
for x in range(0, 4):
    for y in range(4): img.putpixel((x, y), (255, 170, 0, 255))      # left 4 columns interface
for x in range(6, 10): img.putpixel((x, 0), (228, 3, 2, 255))        # top row, right: intermix, slightly off color
img.putpixel((5, 2), (0, 120, 0, 255))                               # wildlands: ignored
traced = ly.raster_shapes(img, (-117.5, 47.6, -117.4, 47.64), pal)
check(set(traced) == {"interface", "intermix"}, set(traced))
check(abs(traced["interface"].area - 0.04 * 0.04) < 1e-12, traced["interface"].bounds)
check(tuple(round(v, 6) for v in traced["intermix"].bounds) == (-117.44, 47.63, -117.4, 47.64), traced["intermix"].bounds)

# Coordinate rounding keeps lng/lat only.
check(ly.round_coords([[-117.4123456, 47.6543219, 3.0]]) == [[-117.41235, 47.65432]], "rounding")
check(ly.inside_area([{"geometry": {"coordinates": [[[-117.4, 47.6], [-117.3, 47.7]]]}}]), "inside")
check(not ly.inside_area([{"geometry": {"coordinates": [[[-122.3, 47.6]]]}}]), "Seattle is outside")

# Homes by vehicles available, renters and owners (B25044, issue 336): counts and margins; missing counts left out.
row = {f"B25044_{i:03d}E": str(e) for i, e in zip(list(range(3, 9)) + list(range(10, 16)), (40, 300, 500, 200, 60, 20, 150, 400, 220, 50, 10, 5))}
row.update({f"B25044_{i:03d}M": "30" for i in list(range(3, 9)) + list(range(10, 16))})
c = ly.cars(row)
check(c["carsOwn"] == [40, 300, 500, 200, 60, 20] and c["carsRent"] == [150, 400, 220, 50, 10, 5] and c["carsRentMoe"] == [30] * 6, c)
row["B25044_012E"] = "-666666666"   # the Census's "no estimate"
c = ly.cars(row)
check("carsRent" not in c and "carsOwn" in c, f"a tenure with a missing count is left out: {sorted(c)}")

# Renter homes by bedrooms (B25042, issue 329): counts and margins; a missing count leaves them out.
row = {f"B25042_{i:03d}E": str(e) for i, e in zip(range(10, 16), (120, 500, 380, 90, 10, 0))}
row.update({f"B25042_{i:03d}M": "25" for i in range(10, 16)})
b = ly.beds(row)
check(b["bedsRent"] == [120, 500, 380, 90, 10, 0] and b["bedsRentMoe"] == [25] * 6, b)
row["B25042_013E"] = "-666666666"
check(ly.beds(row) == {}, "a missing bedroom count leaves the tract without bedrooms")

# City-wide figures for the project page's tract table (#88).
def fake_census(path, variables, place=None):
    assert place == ly.SPOKANE_PLACE
    if "acs5" in path:
        row = {v: "0" for v in variables}
        row.update({"NAME": "Spokane city, Washington", "B25003_001E": "100000", "B25003_001M": "500",
                    "B25003_003E": "47000", "B25003_003M": "600", "B25064_001E": "1190", "B25064_001M": "15"})
        return {place: row}
    if "2020" in path:
        return {place: {"P1_001N": "228989"}}
    return {place: {"P001001": "208916"}}
cm = ly.city_measures(2024, ask=fake_census)
check(cm["renterShare"] == 0.47 and cm["medianRent"] == 1190 and abs(cm["popChange"] - 0.0961) < 0.001, cm)
def wrong_place(path, variables, place=None):
    return {place: {"NAME": "Spokane Valley city, Washington"}}
try:
    ly.city_measures(2024, ask=wrong_place); check(False, "wrong place accepted")
except RuntimeError:
    check(True, "refuses a place that isn't Spokane city")

# Issue 106: DOH's EHD rows and the heat breaks.
check(ly.ehd_row({"CensusTract2020": 53063002500.0, "Cumulative_EHD_Rank": 9, "HighlyImpacted": "Yes"}) == ("53063002500", 9, True), "EHD row")
check(ly.ehd_row({"CensusTract2020": "53063004400", "Cumulative_EHD_Rank": 3.0, "HighlyImpacted": None}) == ("53063004400", 3, False), "EHD string tract, no flag")
check(ly.ehd_row({"CensusTract2020": 53063004400, "Cumulative_EHD_Rank": None}) is None, "no rank, no row")
check(ly.ehd_row({"CensusTract2020": 53063004400, "Cumulative_EHD_Rank": 11}) is None, "rank out of range")
b = ly.heat_breaks([-9, -6, -3, -1, 0, 1, 2, 4, 7, 12])
check(b[0] == -b[3] and b[1] == -b[2] and b[2] > 0 and b[3] > b[2], f"heat breaks symmetric around 0: {b}")
check(ly.heat_breaks([0.1, 0.2, -0.1, 0.3, 0.2]) == [-2, -1, 1, 2], f"a flat city still gets usable breaks: {ly.heat_breaks([0.1, 0.2, -0.1, 0.3, 0.2])}")
check(ly.heat_breaks([1, 2, None]) == [], "too few values")
check(ly.num_or_none("NaN") is None and ly.num_or_none("0.25") == 0.25 and ly.num_or_none(None) is None, "numbers")

# Households shared out to neighborhoods and districts by land (issue 217).
import json as _json, tempfile as _tempfile
_d = _tempfile.mkdtemp()
_sq = lambda x0, y0, x1, y1: {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}
with open(os.path.join(_d, "tracts.geojson"), "w") as _h:
    _json.dump({"features": [
        {"geometry": _sq(-117.50, 47.60, -117.40, 47.70), "properties": {"households": 1000}},
        {"geometry": _sq(-117.40, 47.60, -117.30, 47.70), "properties": {"households": 600}},
        {"geometry": _sq(-117.30, 47.60, -117.20, 47.70), "properties": {}}]}, _h)
with open(os.path.join(_d, "boundaries.geojson"), "w") as _h:
    _json.dump({"features": [
        {"geometry": _sq(-117.45, 47.60, -117.35, 47.70), "properties": {"kind": "hood", "name": "Middle"}},
        {"geometry": _sq(-117.50, 47.60, -117.30, 47.70), "properties": {"kind": "district", "name": 1}},
        {"geometry": _sq(-117.29, 47.60, -117.21, 47.70), "properties": {"kind": "hood", "name": "No data"}}]}, _h)
_meta = {"tracts": {"vintage": "ACS 2020–2024"}}
ly.area_households(_meta, out_dir=_d, boundaries=os.path.join(_d, "boundaries.geojson"))
_hh = _meta.get("_households") or {}
check(_hh.get("hoods", {}).get("Middle") == 800, f"half of each tract: 500 + 300 = 800 ({_hh})")
check(_hh.get("districts", {}).get("1") == 1600, "a district covering both tracts gets all of them")
check(_hh.get("hoods", {}).get("No data") == 0, "a tract with no household count adds nothing")
check(_hh.get("vintage") == "ACS 2020–2024" and "B25003" in _hh.get("source", ""), "vintage and source travel with it")
_meta2 = {}
ly.area_households(_meta2, out_dir=os.path.join(_d, "missing"))
check("_households" not in _meta2, "no tracts file: nothing written, nothing breaks")

print(f"{ok} checks passed")
