"""Street View (#88, phase 6): streetview.py's panorama lookups (heading,
50 m, 30-day cache, moved points, no key, Google down or refusing the key),
and the page's Street View tab: never first, nothing from Google until it's
clicked, gone when switching tabs or closing the project, absent without the
page key or a panorama."""
import json, os, re, sys, tempfile
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright
import streetview as sv

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# ---- streetview.py ------------------------------------------------------------
here = os.getcwd()
os.chdir(tempfile.mkdtemp()); os.makedirs("data")
day = date(2026, 12, 3)
calls = []
def ask(lat, lng, key):
    calls.append((lat, lng, key))
    if lat > 47.7:
        return None                                   # no panorama within 50 m
    return {"pano": "PANO1", "lat": lat - 0.0003, "lng": lng, "date": "2023-06"}   # ~33 m south

def projects():
    return [{"id": "A", "lat": 47.65, "lng": -117.42}, {"id": "B", "lat": 47.75, "lng": -117.40},
            {"id": "C", "name": "no point"}]

check(sv.bearing(47.0, -117.0, 47.001, -117.0) == 0 and sv.bearing(47.0, -117.0, 47.0, -116.99) == 90, "bearings")

# No build key: nothing asked, nothing shown, no warning.
os.environ.pop("GOOGLE_MAPS_KEY", None)
ps = projects(); w = sv.assign(ps, ask=ask, now=day)
check(not calls and not w and not any("svPano" in p for p in ps), "no key: no calls, no tab")

os.environ["GOOGLE_MAPS_KEY"] = "build-key"
ps = projects(); w = sv.assign(ps, ask=ask, now=day)
a, b, c = ps
check(len(calls) == 2 and calls[0][2] == "build-key", calls)
check(a["svPano"] == "PANO1" and a["svHeading"] == 0 and a["svDate"] == "2023-06", f"faces north to the point {a}")
check("svPano" not in b and "svPano" not in c, "no panorama, no point: nothing")
check(not w, w)
cache = json.load(open(sv.CACHE_PATH))
check(set(cache) == {"A", "B"} and cache["B"]["found"] is None, cache)

# Next week: from the cache, no calls.
calls.clear(); ps = projects(); sv.assign(ps, ask=ask, now=day + timedelta(days=7))
check(not calls and ps[0]["svPano"] == "PANO1", "cached")

# A point that moves 100 m is asked again; one that moves 5 m isn't.
calls.clear(); ps = projects(); ps[0]["lat"] += 0.0009; ps[1]["lat"] += 0.00004
sv.assign(ps, ask=ask, now=day + timedelta(days=8))
check(len(calls) == 1 and calls[0][0] == ps[0]["lat"], calls)

# After 30 days, Google down: the saved answers carry on, with one warning.
def down(*_):
    raise OSError("timed out")
ps = projects(); ps[0]["lat"] += 0.0009
w = sv.assign(ps, ask=down, now=day + timedelta(days=40))
check(ps[0]["svPano"] == "PANO1" and len(w) == 1 and "kept the saved answers" in w[0], w)

# A refused key is an error, not "no panorama".
import site_facts
site_facts_get = site_facts.get_json
site_facts.get_json = lambda *a, **k: {"status": "REQUEST_DENIED"}
try:
    sv.ask_google(47.6, -117.4, "bad"); check(False, "should raise")
except RuntimeError as e:
    check("REQUEST_DENIED" in str(e), e)
site_facts.get_json = lambda *a, **k: {"status": "ZERO_RESULTS"}
check(sv.ask_google(47.6, -117.4, "k") is None, "zero results")
site_facts.get_json = lambda *a, **k: {"status": "OK", "pano_id": "X", "location": {"lat": 47.6, "lng": -117.4}, "date": "2024-08"}
check(sv.ask_google(47.6, -117.4, "k")["pano"] == "X", "ok")
site_facts.get_json = site_facts_get
os.environ.pop("GOOGLE_MAPS_KEY", None)
os.chdir(here)

# ---- the page -----------------------------------------------------------------
site, _ = make_site(with_facts=True)
data = json.load(open(os.path.join(site, "projects.json")))
P = [p for p in data["projects"] if isinstance(p.get("lat"), (int, float))]
pic, plain, bare = P[0], P[1], P[2]
for p in data["projects"]:
    for k in ("svPano", "svHeading", "svDate"):
        p.pop(k, None)
pic["imageUrl"] = "/og-card.png"; pic["imageCredit"] = "Test"
pic.update({"svPano": "PANO_PIC", "svHeading": 123, "svDate": "2023-06"})
plain.update({"svPano": "PANO_PLAIN", "svHeading": 45})
data["streetViewKey"] = "page-key"

def write(d):
    json.dump(d, open(os.path.join(site, "projects.json"), "w"))
write(data)

with sync_playwright() as pw:
    br = pw.chromium.launch()
    for width in (1280, 390):
        pg = br.new_page(viewport={"width": width, "height": 900})
        errors, google = [], []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site)
        pg.route("https://www.google.com/**", lambda r: (google.append(r.request.url),
                 r.fulfill(status=200, body="<html><body>street</body></html>", content_type="text/html")))

        pg.goto(f"{SITE}/?p={pic['id']}")
        pg.wait_for_selector(".pview")
        tabs = pg.eval_on_selector_all(".pview [role=tab]", "els => els.map(e => [e.textContent, e.getAttribute('aria-selected')])")
        check(tabs == [["Image", "true"], ["Satellite", "false"], ["Street View", "false"]], tabs)
        check(pg.locator(".pview iframe").count() == 0 and not google, "nothing from Google before the click")

        pg.click(".pview [data-view=street]")
        pg.wait_for_selector(".pview__street")
        src = pg.get_attribute(".pview__street", "src")
        check(src.startswith("https://www.google.com/maps/embed/v1/streetview?") and "pano=PANO_PIC" in src
              and "heading=123" in src and "key=page-key" in src, src)
        check(pg.get_attribute(".pview__street", "title").startswith("Google Street View of the site of"), "titled frame")
        cap = pg.locator(".pview figcaption").inner_text()
        check(cap.startswith("Google Street View, June 2023."), cap)
        box = pg.locator(".pview__frame").bounding_box(); fr = pg.locator(".pview__street").bounding_box()
        check(abs(box["height"] - fr["height"]) < 3 and abs(box["width"] - fr["width"]) < 3, f"fills the box {box} {fr}")
        check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), "no sideways scroll")

        pg.click(".pview [data-view=image]")
        check(pg.locator(".pview__street").count() == 0, "gone after switching tabs")
        pg.click(".pview [data-view=street]"); pg.wait_for_selector(".pview__street")
        pg.click("#detail-close")
        check(pg.locator(".pview__street").count() == 0, "gone after closing")

        # No date: the caption says only where it's from.
        pg.goto(f"{SITE}/?p={plain['id']}"); pg.wait_for_selector(".pview")
        pg.click(".pview [data-view=street]"); pg.wait_for_selector(".pview__street")
        check(pg.locator(".pview figcaption").inner_text().startswith("Google Street View. "), "no date")
        # No panorama: no tab.
        pg.goto(f"{SITE}/?p={bare['id']}"); pg.wait_for_selector(".pview")
        check(pg.locator(".pview [data-view=street]").count() == 0, "no panorama, no tab")
        check(not errors, errors)
        pg.close()

    # No page key: no tab anywhere, even with panoramas.
    del data["streetViewKey"]; write(data)
    pg = br.new_page(viewport={"width": 1280, "height": 900})
    wire(pg, site)
    pg.goto(f"{SITE}/?p={pic['id']}"); pg.wait_for_selector(".pview")
    check(pg.locator(".pview [data-view=street]").count() == 0, "no key, no tab")
    br.close()

# The security policy lets in Google's frames (Street View), Turnstile's
# (the spam check on Suggest an edit, issue 269) and the site's own embeds
# (the previews on /use-the-data, issue 335), and nothing else.
csp = next(l for l in open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_headers"))
           if "Content-Security-Policy" in l and not l.lstrip().startswith("#"))
frames = re.search(r"frame-src ([^;]+);", csp)
check(frames and set(frames.group(1).split()) == {"'self'", "https://www.google.com", "https://challenges.cloudflare.com"}, csp)

print(f"test_streetview: {ok} checks passed")
