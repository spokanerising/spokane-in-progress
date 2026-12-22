"""Serves a copy of the site to headless Chrome with the network stubbed out:
maplibre from the npm copy, a blank base map style, and fake answers for the
city's geocoder and OpenStreetMap search."""
import hashlib, json, math, mimetypes, os, shutil, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SHOTS = os.environ.get("SHOTS", os.path.join(HERE, ".shots"))
# The data the tests run on (#79): a frozen copy in tests/fixtures/, so the
# code tests fail only when code breaks, never because the city's data
# changed overnight. SIP_LIVE_DATA=1 uses today's projects.json instead
# (python3 tests/run.py --live, after each refresh).
LIVE = os.environ.get("SIP_LIVE_DATA") == "1"
# Page loads, clicks and waits get 60 s, not Playwright's 30 s. Locally a page
# loads in a few seconds; on GitHub's 4-processor machines, with four test
# files each drawing maps in software, a load sometimes ran past 30 s and a
# random test failed (Dec. 2026). A real bug still fails, just later.
PAGE_TIMEOUT_MS = 60_000
# The slowest test files run in halves, side by side (tests/run.py SPLIT):
# TEST_PART=2/2 means "the second half". A file run on its own does it all.
PART, PARTS = (int(x) for x in os.environ.get("TEST_PART", "1/1").split("/"))


def part(items):
    """This run's share of a list: every PARTS-th item, starting at PART."""
    return [x for i, x in enumerate(items) if i % PARTS == PART - 1]


DATA_PATH = os.path.join(REPO, "projects.json") if LIVE else os.path.join(HERE, "fixtures", "projects.json")


def load_data():
    """The test data, with the stages from brand/brand.json, as the build does."""
    import sys
    sys.path.insert(0, REPO)
    import branding
    data = json.load(open(DATA_PATH, encoding="utf-8"))
    data["stages"] = branding.STAGES
    return data
MAPLIBRE_VERSION = "4.7.1"  # keep in step with index.html and vendor/
VENDOR = os.path.join(REPO, "vendor", f"maplibre-gl-{MAPLIBRE_VERSION}")


def ensure_maplibre():
    """The map library is part of the site now (vendor/), so there's nothing
    to fetch. Kept so older callers still work."""
    assert os.path.isfile(os.path.join(VENDOR, "maplibre-gl.js")), f"{VENDOR} is missing"
SITE = "https://site.test"

# A stand-in for Positron: a background plus a few kinds of layer, so the dark
# map (#97) has something to turn dark. Water and parks are boxes over Spokane.
_BOX = lambda x0, y0, x1, y1: {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x0, y1], [x1, y1], [x1, y0], [x0, y0]]]}}
_LINE = {"type": "Feature", "properties": {}, "geometry": {"type": "LineString", "coordinates": [[-117.52, 47.66], [-117.32, 47.66]]}}
STYLE = {"version": 8, "sources": {
    "water": {"type": "geojson", "data": {"type": "FeatureCollection", "features": [_BOX(-117.50, 47.675, -117.36, 47.685)]}},
    "park": {"type": "geojson", "data": {"type": "FeatureCollection", "features": [_BOX(-117.45, 47.625, -117.40, 47.645)]}},
    "roads": {"type": "geojson", "data": {"type": "FeatureCollection", "features": [_LINE]}}},
  "layers": [{"id": "bg", "type": "background", "paint": {"background-color": "#ece9e2"}},
             {"id": "water", "type": "fill", "source": "water", "paint": {"fill-color": "rgb(194, 200, 202)"}},
             {"id": "park", "type": "fill", "source": "park", "paint": {"fill-color": "hsl(100, 10%, 88%)"}},
             {"id": "highway_major", "type": "line", "source": "roads",
              "paint": {"line-color": ["interpolate", ["linear"], ["zoom"], 8, "#fff", 14, "hsla(0, 0%, 100%, 0.9)"], "line-width": 4}}]}


def h(s, n):
    return int(hashlib.md5(s.encode()).hexdigest(), 16) % n


SITE_FILES = ["index.html", "brand.css", "stages.js", "about.html", "stats.html", "glossary.html", "privacy.html", "app.js", "about.js", "stats.js", "styles.css", "share.js", "numbers.js", "freshness.js", "og-card.png", "robots.txt", "styleguide.html",
              "404.html", "glossary.js", "glossary.json", "toc.js", "favicon.ico", "favicon.svg", "apple-touch-icon.png", "site.webmanifest", "icon-192.png", "icon-512.png", "icon-maskable-512.png",
              "install.js", "sw.js", "oops.js", "chartdata.js", "chart-builder.js", "theme.js", "page.js", "page.css", "suggest.js", "mylist.js", "month.js", "month.css",
              "notfound.js", "chart-notes-editor.js", "use-the-data.html", "use-the-data.js", "corrections.html", "corrections.js", "text-editor.js", "latest.html", "latest.js",
              "wrapped.html", "wrapped.js", "wrapped.css",
              "wrapped-promo.js", "wrapped-promo.css", "atlas.html", "atlas.js", "atlas-roofs.js", "atlas.css", "proforma.js", "proforma.css", "proforma/engine.js", "proforma/decision.js", "proforma/answer.js"]


def make_site(with_facts=True):
    """A temporary copy of the site. with_facts=True swaps in made-up zoning,
    transit and density values so every filter has something to show."""
    ensure_maplibre()
    d = tempfile.mkdtemp(prefix="site-")
    for f in SITE_FILES:
        if not os.path.exists(os.path.join(REPO, f)):
            continue
        os.makedirs(os.path.dirname(os.path.join(d, f)), exist_ok=True)
        shutil.copy(os.path.join(REPO, f), os.path.join(d, f))
    shutil.copytree(os.path.join(REPO, "vendor"), os.path.join(d, "vendor"))
    shutil.copytree(os.path.join(REPO, "charts"), os.path.join(d, "charts"))   # the chart builder (issue 217)
    # The map layers (layers.py, issue #5): the real files, small enough to serve as they are.
    if os.path.isdir(os.path.join(REPO, "layers")):
        shutil.copytree(os.path.join(REPO, "layers"), os.path.join(d, "layers"))
    # The logos (brand/logo.svg) and the rest of the brand folder.
    shutil.copytree(os.path.join(REPO, "brand"), os.path.join(d, "brand"), ignore=shutil.ignore_patterns("source"))
    data = load_data()
    zones = [("RMF", "Residential", "Residential Multifamily"), ("RSF", "Residential", ""), ("CC2", "Centers & Corridors", ""),
             ("DTC", "Downtown", "Downtown Core"), ("GC", "Commercial & mixed use", ""), ("LI", "Industrial", "")]
    for p in data["projects"]:   # start from a clean slate either way
        for k in ("zone", "zoneBase", "zoneGroup", "zoneName", "transitMiles", "transitStop", "transitRoutes", "parcels", "acres", "homesPerAcre"):
            p.pop(k, None)
        if not with_facts:       # the map-layer tags (designations.py) are facts too
            for k in ("historicDistrict", "mfteArea", "oz2", "qct", "tract", "fireHazard", "wui", "incentives"):
                p.pop(k, None)
    if with_facts:
        for p in data["projects"]:
            k = h(p["id"], 100)
            if k < 90:
                z = zones[k % len(zones)]
                p.update(zone=z[0] + ("-70" if k % 3 == 0 else ""), zoneBase=z[0], zoneGroup=z[1])
                if z[2]: p["zoneName"] = z[2]
            p["transitMiles"] = round((k % 40) / 30, 2)
            p["transitStop"] = f"Stop {k}"
            p["transitRoutes"] = ["1"] if k % 2 else ["25", "90"]
            if p.get("units") and k % 5:
                p["parcels"] = [p["parcelId"]]
                p["acres"] = round(0.1 + (k % 17) / 10, 3)
                p["homesPerAcre"] = round(p["units"] / p["acres"], 1)
    json.dump(data, open(os.path.join(d, "projects.json"), "w"))
    # Houses and ADUs (issue 123): the fixture's, or today's with live data.
    homes = os.path.join(REPO, "houses.json") if LIVE else os.path.join(HERE, "fixtures", "houses.json")
    if os.path.exists(homes):
        shutil.copy(homes, os.path.join(d, "houses.json"))
    # How often projects move on from each stage (issue 194): a frozen copy.
    os.makedirs(os.path.join(d, "data"), exist_ok=True)
    odds = os.path.join(REPO, "data", "stage-odds.json") if LIVE else os.path.join(HERE, "fixtures", "stage-odds.json")
    if os.path.exists(odds):
        shutil.copy(odds, os.path.join(d, "data", "stage-odds.json"))
    # When the homes will open (issue 293): a frozen copy, or today's with live data.
    fc = os.path.join(REPO, "data", "forecast.json") if LIVE else os.path.join(HERE, "fixtures", "forecast.json")
    if os.path.exists(fc):
        shutil.copy(fc, os.path.join(d, "data", "forecast.json"))
    # Words Anthony rewrote on Stats (text-editor.js): the file as it ships.
    shutil.copy(os.path.join(REPO, "data", "page-text.json"), os.path.join(d, "data", "page-text.json"))
    shutil.copy(os.path.join(REPO, "data", "proforma.json"), os.path.join(d, "data", "proforma.json"))   # the Atlas pro forma (issue 314)
    # The Latest page's feed (issue 242): a frozen copy, or today's with live data.
    feed = os.path.join(REPO, "data", "latest.json") if LIVE else os.path.join(HERE, "fixtures", "latest.json")
    if os.path.exists(feed):
        shutil.copy(feed, os.path.join(d, "data", "latest.json"))
    # The newest month for Latest's card (month.py, issue 60).
    json.dump({"month": "2026-10", "label": "October 2026", "url": "/month/2026-10/", "title": "A test month",
               "figures": [{"n": "96", "what": "homes permitted"}]}, open(os.path.join(d, "data", "month.json"), "w"))
    shutil.copy(os.path.join(REPO, "data", "corrections.json"), os.path.join(d, "data", "corrections.json"))   # issue 443
    # Fake outlines: a box around each neighborhood's projects, and each district's.
    feats = []
    for kind, keyf in (("hood", lambda p: p.get("neighborhoodCouncil")), ("district", lambda p: p.get("councilDistrict"))):
        groups = {}
        for p in data["projects"]:
            k = keyf(p)
            if k: groups.setdefault(k, []).append(p)
        for name, ps in groups.items():
            xs = [p["lng"] for p in ps]; ys = [p["lat"] for p in ps]
            x0, x1, y0, y1 = min(xs) - .003, max(xs) + .003, min(ys) - .003, max(ys) + .003
            ring = [[x0, y0], [x0, y1], [x1, y1], [x1, y0], [x0, y0]]
            feats.append({"type": "Feature", "properties": {"kind": kind, "name": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}})
    json.dump({"type": "FeatureCollection", "features": feats}, open(os.path.join(d, "boundaries.geojson"), "w"))
    # The project and area pages (pages.py), written for this copy of the site.
    import sys
    sys.path.insert(0, REPO)
    import pages
    pages.write_all(data["projects"], d, SITE, data.get("totals"), data.get("streetViewKey"), (data.get("builtAt") or "")[:10])
    return d, data


def _grey_tile():
    import zlib, struct
    w = h = 256
    raw = b"".join(b"\x00" + bytes([120, 128, 110]) * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
GREY_TILE = _grey_tile()


def wire(page, site_dir, geocode_fail=False, csp=None):
    # csp: a Content-Security-Policy to send with every page, as Cloudflare does
    # from _headers (tools/site_check.py). Blocked loads show as console errors.
    # No service worker here (install.js): it would fetch past page.route.
    # tests/test_offline.py runs one against a real local server instead.
    page.set_default_timeout(PAGE_TIMEOUT_MS)
    page.add_init_script("window.__SIP_NO_SW = true; window.__SIP_NO_OOPS = true; window.__SIP_NO_PROMO = true")
    def site(route):
        path = route.request.url.split("site.test/", 1)[1].split("?")[0].split("#")[0]
        full = os.path.join(site_dir, path)
        # Like Cloudflare Pages, "/stats" serves stats.html. (Cloudflare also
        # redirects "/stats.html" to "/stats"; here both are served, because
        # Chromium skips page.route for a redirect's follow-up request.
        # test_links.py checks that no page links to an .html address.)
        if path and "." not in os.path.basename(path) and not path.endswith("/") and os.path.isfile(full + ".html"):
            full = full + ".html"
        if os.path.isdir(full):
            if path and not path.endswith("/"):
                return route.fulfill(status=308, headers={"Location": f"{SITE}/{path}/"})
            full = os.path.join(full, "index.html")
        if not os.path.isfile(full):
            # Cloudflare Pages serves the site's 404.html, when there is one.
            nf = os.path.join(site_dir, "404.html")
            if os.path.isfile(nf):
                return route.fulfill(status=404, body=open(nf, "rb").read(), content_type="text/html", headers=extra)
            return route.fulfill(status=404, body="nope")
        kind = mimetypes.guess_type(full)[0] or "application/octet-stream"
        route.fulfill(status=200, body=open(full, "rb").read(), content_type=kind, headers=extra if kind == "text/html" else None)
    extra = {"Content-Security-Policy": csp} if csp else None
    page.route(f"{SITE}/**", site)
    # functions/ask.js (issue 296) as deployed without its AI binding: off.
    # tests/test_ask.py answers /ask itself.
    page.route(f"{SITE}/ask", lambda r: r.fulfill(status=200, body='{"on": false}', content_type="application/json"))
    # The site no longer loads anything from unpkg; a request there is a bug.
    page.route("https://unpkg.com/**", lambda r: r.fulfill(status=404, body="unpkg is not used"))
    page.route("https://tiles.openfreemap.org/**", lambda r: r.fulfill(status=200, body=json.dumps(STYLE), content_type="application/json"))
    # Satellite tiles: a plain grey square (the project page's satellite view
    # asks for them every time a project opens).
    page.route("https://server.arcgisonline.com/**", lambda r: r.fulfill(status=200, body=GREY_TILE, content_type="image/png"))
    # Photos uploaded through the editor are linked at the real site: a grey
    # square here, so no test depends on the live site (#79).
    page.route("https://projects.spokanerising.com/media/**", lambda r: r.fulfill(status=200, body=GREY_TILE, content_type="image/png"))
    # Fonts come from the site's own copy too (vendor/fonts-*, issue #41).
    # Cloudflare Web Analytics: never count a test as a visit, never need the network.
    page.route("https://static.cloudflareinsights.com/**", lambda r: r.fulfill(status=200, body="", content_type="text/javascript"))
    page.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(status=404, body="Google Fonts is not used"))
    page.route("https://fonts.gstatic.com/**", lambda r: r.fulfill(status=404, body="Google Fonts is not used"))

    def geocoder(route):
        url = route.request.url
        if geocode_fail:
            return route.abort()
        if "AddressPoint" in url and "SingleLine=10%20N%20Post%20St" in url:
            return route.fulfill(status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"},
                                 body=json.dumps({"candidates": [{"address": "10 N POST ST", "score": 100, "location": {"x": -117.4233, "y": 47.6576}}]}))
        route.fulfill(status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"}, body=json.dumps({"candidates": []}))
    page.route("https://services.spokanegis.org/**", geocoder)

    def osm(route):
        if "Division" in route.request.url:
            return route.fulfill(status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"},
                                 body=json.dumps([{"lat": "47.6740", "lon": "-117.4110"}]))
        route.fulfill(status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"}, body="[]")
    page.route("https://nominatim.openstreetmap.org/**", osm)


def miles(a, b):
    r = math.pi / 180
    dlat = (b[0] - a[0]) * r; dlng = (b[1] - a[1]) * r
    x = math.sin(dlat / 2) ** 2 + math.cos(a[0] * r) * math.cos(b[0] * r) * math.sin(dlng / 2) ** 2
    return 2 * 3958.7613 * math.asin(math.sqrt(x))
