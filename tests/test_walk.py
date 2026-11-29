"""walk.py (#88, phase 4): the 10-minute walk line from OpenStreetMap.
Categories from tags, ½ mile in a straight line, parks by their nearest
edge, the nearest grocery store, zeros kept, a weekly refresh with the saved
copy carrying on when Overpass is down, and a too-thin answer refused."""
import json, os, sys, tempfile
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import walk

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

os.chdir(tempfile.mkdtemp()); os.makedirs("data")

LAT, LNG = 47.66, -117.42
M_LAT, M_LNG = walk.M_LAT, walk.M_LNG
def at(north_m=0, east_m=0):
    return LAT + north_m / M_LAT, LNG + east_m / M_LNG

def node(i, north, east, **tags):
    lat, lng = at(north, east)
    return {"type": "node", "id": i, "lat": lat, "lon": lng, "tags": tags}

def box(n0, e0, n1, e1):
    return [dict(zip(("lat", "lon"), at(n, e))) for n, e in ((n0, e0), (n0, e1), (n1, e1), (n1, e0), (n0, e0))]

g0, g1 = at(300, 0), at(-600, 0)
payload = {"elements": [
    node(1, 300, 0, shop="supermarket", name="Rosauers"),
    node(2, -600, 0, shop="supermarket", name="Safeway"),
    node(3, 2000, 0, shop="supermarket", name="Far Foods"),          # 1.2 miles: out
    node(4, 0, 100, shop="convenience", name="Corner Mart"),          # not a grocery
    node(5, 0, 200, amenity="pharmacy", name="Rite Aid"),            # left out (#88)
    node(6, 0, -300, amenity="cafe"), node(7, 0, -310, amenity="restaurant"), node(8, 0, -320, amenity="fast_food"),
    {"type": "way", "id": 9, "center": dict(zip(("lat", "lon"), at(500, 500))), "tags": {"amenity": "school", "name": "Roosevelt"}},
    node(10, 0, 900, amenity="library"),                               # 900 m: out
    # A big park whose center is 1.5 km away but whose edge is 700 m away: counts.
    {"type": "way", "id": 11, "tags": {"leisure": "park", "name": "Big Park"}, "geometry": box(700, -1000, 2300, 1000)},
    # A park drawn as a relation, 2 km away: out.
    {"type": "relation", "id": 12, "tags": {"leisure": "park", "name": "Far Park"},
     "members": [{"role": "outer", "geometry": box(-2500, -200, -2000, 200)}]},
]}
places = walk.parse(payload)
cats = sorted(p[2] for p in places["points"])
check(cats == ["food", "food", "grocery", "grocery", "grocery", "library", "school"], f"pharmacies left out {cats}")
check([p[0] for p in places["parks"]] == ["Big Park", "Far Park"], places["parks"])

w = walk.walk_for(LAT, LNG, places)
check(w["grocery"] == 2 and w["nearestGrocery"] == {"name": "Rosauers", "miles": 0.2}, w)
check("pharmacy" not in w and w["school"] == 1 and w["library"] == 0 and w["food"] == 2, f"counts, fast food left out {w}")
check(w["park"] == 1, f"a big park counts by its nearest edge, a far one doesn't {w}")
inside = walk.walk_for(*at(1500, 0), places)
check(inside["park"] >= 1, "a site inside a park counts it")
far = walk.walk_for(*at(-5000, -5000), places)
check(all(far[c] == 0 for c in walk.CATEGORIES) and far["nearestGrocery"]["name"] == "Safeway", f"zeros kept, nearest store at any distance {far}")

# Simplifying a straight edge keeps the corners only.
line = [[47.66, -117.42 + i * 0.0001] for i in range(20)]
check(walk.simplify(line) == [line[0], line[-1]], "straight run simplified")

# ---- assign: weekly refresh, saved copy, failures --------------------------------
def big_enough():
    return {"points": [[LAT, LNG, "grocery", f"G{i}"] for i in range(12)], "parks": [[f"P{i}", [[[LAT, LNG]]]] for i in range(25)]}
calls = []
def fetch():
    calls.append(1)
    return big_enough()
projects = [{"id": "a", "lat": LAT, "lng": LNG}, {"id": "no-point"}]
w = walk.assign(projects, fetch=fetch, now=date(2026, 11, 28))
check(not w and calls and projects[0]["walk"]["grocery"] == 12 and "walk" not in projects[1], projects)
saved = json.load(open("data/walk-places.json"))
check(saved["fetched"] == "2026-11-28" and "OpenStreetMap" in saved["source"], "saved with its date and credit")
calls.clear()
walk.assign(projects, fetch=fetch, now=date(2026, 12, 3))
check(not calls, "not asked again within a week")
walk.assign(projects, fetch=fetch, now=date(2026, 12, 6))
check(calls, "asked again after a week")

def down():
    raise OSError("Network is unreachable")
w = walk.assign(projects, fetch=down, now=date(2026, 12, 20))
check(not w and projects[0]["walk"]["grocery"] == 12, "down for a while: the saved copy carries on quietly")
w = walk.assign(projects, fetch=down, now=date(2027, 2, 1))
check(w and "hasn't answered since 2026-12-06" in w[0] and projects[0]["walk"], w)
os.remove("data/walk-places.json")
w = walk.assign(projects, fetch=down, now=date(2027, 2, 1))
check(w and "no walk line" in w[0] and "walk" not in projects[0], "no saved copy: no walk line, and a note")

# A thin answer (Overpass timing out half-way) is refused rather than saved.
walk.site_facts.post_json = lambda url, params, timeout=60: {"elements": [payload["elements"][0]]}
try:
    walk.fetch_places(); check(False, "thin answer accepted")
except RuntimeError as e:
    check("too little" in str(e), e)

print(f"{ok} checks passed")
