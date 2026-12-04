"""Street View on project pages (#88, phase 6; was #32).

For each project with a map point, the build asks Google's Street View
metadata service for the nearest outdoor panorama within 50 m. The answer
is saved on the project as:

    svPano     the panorama's id
    svHeading  compass bearing from the panorama to the map point, so the
               camera faces the project
    svDate     when Google's car took it ("2023-06"), shown in the caption
               so readers know it's a "before" picture, not today

No panorama within 50 m means no Street View tab.

Keys (both optional; without them the site simply has no Street View tab):
    GOOGLE_MAPS_KEY        GitHub secret. The build key, for the metadata
                           calls, which are free with no usage limit.
    GOOGLE_MAPS_EMBED_KEY  GitHub variable. The page key, locked to the
                           site's addresses, for the Maps Embed API. It sits
                           in projects.json because the browser needs it.

Answers are cached in data/streetview-cache.json and asked again every 30
days, or sooner when a project's point moves more than 15 m. With no build
key or Google down, the cache carries on. Fails soft.

The page sends Google nothing until a reader opens the Street View tab.

Standard library only.
"""
import math
import os
from datetime import date

import site_facts

METADATA = "https://maps.googleapis.com/maps/api/streetview/metadata"
CACHE_PATH = os.path.join("data", "streetview-cache.json")
RADIUS_M = 50
RECHECK_DAYS = 30
MOVED_M = 15


def build_key():
    return os.environ.get("GOOGLE_MAPS_KEY", "").strip()


def embed_key():
    return os.environ.get("GOOGLE_MAPS_EMBED_KEY", "").strip()


def metres(lat1, lng1, lat2, lng2):
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 2 * r * math.asin(math.sqrt(a))


def bearing(lat1, lng1, lat2, lng2):
    """Compass bearing in whole degrees from point 1 to point 2."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return round(math.degrees(math.atan2(y, x))) % 360


def ask_google(lat, lng, key):
    """The nearest outdoor panorama within RADIUS_M: {"pano", "lat", "lng",
    "date"} or None. Raises when Google can't be reached or refuses the key."""
    answer = site_facts.get_json(METADATA, {"location": f"{lat:.6f},{lng:.6f}", "radius": RADIUS_M,
                                            "source": "outdoor", "key": key}, timeout=20)
    status = answer.get("status")
    if status == "ZERO_RESULTS" or status == "NOT_FOUND":
        return None
    if status != "OK":
        # REQUEST_DENIED, OVER_QUERY_LIMIT...: a key or quota problem, not "no panorama".
        raise RuntimeError(f"Street View metadata said {status}")
    loc = answer.get("location") or {}
    if not answer.get("pano_id") or not isinstance(loc.get("lat"), (int, float)):
        return None
    return {"pano": answer["pano_id"], "lat": loc["lat"], "lng": loc["lng"], "date": answer.get("date") or ""}


def assign(projects, ask=ask_google, now=None):
    now = now or site_facts.today()
    key = build_key()
    cache = site_facts.load(CACHE_PATH, {}) or {}
    warnings, asked, changed, failed = [], 0, False, None
    for p in projects:
        for k in ("svPano", "svHeading", "svDate"):
            p.pop(k, None)
        lat, lng, pid = p.get("lat"), p.get("lng"), p.get("id")
        if not pid or not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            continue
        hit = cache.get(pid)
        stale = (not hit or not hit.get("checked")
                 or (now - date.fromisoformat(hit["checked"])).days >= RECHECK_DAYS
                 or metres(lat, lng, hit.get("lat", 0), hit.get("lng", 0)) > MOVED_M)
        if stale and key and not failed:
            try:
                found = ask(lat, lng, key)
                asked += 1
                hit = {"lat": round(lat, 6), "lng": round(lng, 6), "checked": now.isoformat(), "found": found}
                cache[pid] = hit
                changed = True
            except Exception as error:  # noqa: BLE001 - the cache carries on
                failed = error
        # A point that moved since the cached answer: that answer is about
        # somewhere else, so it doesn't show until it's asked again.
        if not hit or metres(lat, lng, hit.get("lat", 0), hit.get("lng", 0)) > MOVED_M:
            continue
        found = hit.get("found")
        if found:
            p["svPano"] = found["pano"]
            p["svHeading"] = bearing(found["lat"], found["lng"], lat, lng)
            if found.get("date"):
                p["svDate"] = found["date"]
    if changed:
        site_facts.save(CACHE_PATH, cache)
    if failed:
        warnings.append(f"Street View: Google didn't answer ({type(failed).__name__}: {failed}); "
                        "kept the saved answers.")
    if asked:
        print(f"Street View: asked Google about {asked} project point(s).")
    return warnings
