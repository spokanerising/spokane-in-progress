"""A project with no pin (issue: Dec. 5, 2026 refreshes held back): placed from
its address through the city's locator, else the last map's pin, else left off
this build with a note. The publish check never sees a pinless project. No
network."""
import os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import build

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

PIN = (47.66, -117.42)
def proj(pid, lat=None, lng=None, address=""):
    return {"id": pid, "name": pid.title(), "lat": lat, "lng": lng, "address": address}

found = {"701 S GOVERNMENT WAY": (47.6488, -117.4541, "701 S GOVERNMENT WAY"),
         "1 N FAR AWAY": (40.0, -100.0, "1 N FAR AWAY")}
calls = []
def geocode(a):
    calls.append(a)
    return found.get(a.upper())

projects = [
    proj("fine", *PIN),
    proj("locator", address="701 S Government Way"),
    proj("previous", address="999 E Nowhere"),
    proj("far", address="1 N Far Away"),
    proj("lost"),
]
previous = {"previous": proj("previous", *PIN), "far": proj("far", *PIN), "lost": proj("lost", 0.0, 0.0)}
cache = {}
kept, notes, dirty = build.locate_pinless(projects, cache, previous, geocode)
by = {p["id"]: p for p in kept}
check(set(by) == {"fine", "locator", "previous", "far"}, sorted(by))
check((by["locator"]["lat"], by["locator"]["lng"]) == (47.6488, -117.4541), "placed from the address")
check((by["previous"]["lat"], by["previous"]["lng"]) == PIN, "last map's pin kept")
check((by["far"]["lat"], by["far"]["lng"]) == PIN, "an answer outside Spokane isn't used")
check(dirty and any("GOVERNMENT" in k for k in cache), "the locator's answer is cached")
check(len(notes) == 4 and any("left off the map" in n and "Lost" in n for n in notes), notes)
check(all(build.has_pin(p) for p in kept), "every kept project has a pin")

# The cache answers next time, with no lookup.
calls.clear()
again, _, dirty2 = build.locate_pinless([proj("locator", address="701 S Government Way")], cache, {}, geocode)
check(not calls and not dirty2 and build.has_pin(again[0]), "cached")

# A project already pinned is never looked up.
calls.clear()
build.locate_pinless([proj("fine", *PIN, address="701 S Government Way")], {}, {}, geocode)
check(not calls, "pinned: no lookup")
print(f"{ok} checks passed")
