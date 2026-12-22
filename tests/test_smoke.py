"""Smoke test (issue 247, A3): every kind of page loads and draws with no
script errors and no missing files. The ~30-second check run after every
edit (`python3 tests/run.py --quick` and `--changed`); the full suite still
runs before any merge."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, load_data, SITE, REPO
sys.path.insert(0, REPO)
import pages  # noqa: E402
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

site, _ = make_site(with_facts=False)
shutil.copytree(os.path.join(REPO, "admin"), os.path.join(site, "admin"))
data = load_data()
P = data["projects"]
pages.write_all(P[:3], site, SITE, data.get("totals"), None, "2026-12-01")
pid = P[0]["id"]
# The data files Stats and /admin/ read, and /admin/'s shared merge panel.
import re  # noqa: E402
shutil.copy(os.path.join(REPO, "merge-panel.js"), site)
# Use the data (issue 335): its previews are the embeds, its pickers the public data.
shutil.copytree(os.path.join(REPO, "embed"), os.path.join(site, "embed"))
import open_data  # noqa: E402
open_data.write(site)
os.makedirs(os.path.join(site, "data"), exist_ok=True)
named = open(os.path.join(REPO, "stats.js")).read() + open(os.path.join(REPO, "admin", "index.html")).read()
for f in set(re.findall(r"data/([a-z0-9-]+\.(?:json|csv))", named)):
    if os.path.exists(os.path.join(REPO, "data", f)):
        shutil.copy(os.path.join(REPO, "data", f), os.path.join(site, "data", f))

# path, what must be on screen once it has drawn
PAGES = [("/", "typeof map !== 'undefined' && map && map.loaded() && state.list && state.list.length > 0"),
         ("/?view=list", "document.querySelectorAll('#cards .card, #cards [data-id]').length > 0"),
         ("/stats.html", "document.querySelectorAll('main svg').length > 2"),
         ("/charts/", "document.querySelectorAll('main svg, main table').length > 0"),
         ("/about.html", "document.querySelector('main h1, main h2')"),
         ("/glossary.html", "document.querySelectorAll('main dt, main h2, main h3').length > 5"),
         ("/privacy.html", "document.querySelector('main h1')"),
         ("/corrections.html", "document.querySelectorAll('#corr li').length > 5"),
         ("/use-the-data.html", "document.querySelectorAll('.ud-snip textarea')[0].value.includes('/embed/counter/')"),
         (f"/p/{pid}/", "document.querySelector('main h1')"),
         ("/no-such-page", "document.querySelector('main h1, h1')"),
         ("/admin/", "document.readyState === 'complete'")]
if os.path.exists(os.path.join(REPO, "latest.html")):   # the Latest page (issue 242), once it exists
    shutil.copy(os.path.join(REPO, "latest.html"), site)
    for f in ("latest.js",):
        if os.path.exists(os.path.join(REPO, f)):
            shutil.copy(os.path.join(REPO, f), site)
    # Before /admin/, whose "signed out" (401) can arrive after the next page
    # has started and be counted against it (issue 247, finding 5).
    PAGES.insert(PAGES.index(next(x for x in PAGES if x[0] == "/admin/")), ("/latest.html", "document.querySelector('main h1, main h2')"))
# Housing Wrapped: its data written from the test copy (no images: those need the daily job).
import wrapped  # noqa: E402
wrapped.run(site)
PAGES.insert(PAGES.index(next(x for x in PAGES if x[0] == "/admin/")), ("/wrapped.html", "document.querySelectorAll('#grid .wcard').length > 3"))
# This month in housing (issue 60): its pages, from the test copy of the city's reports.
import month  # noqa: E402
for f, src in (("month-reports.json", "tests/fixtures"), ("housing-totals.json", "data")):
    shutil.copy(os.path.join(REPO, src, f), os.path.join(site, "data", f))
last_month = month.run(site, "2026-12-22")[-1]
PAGES.insert(PAGES.index(next(x for x in PAGES if x[0] == "/admin/")), (f"/month/{last_month}/", "document.querySelector('.mfigs b')"))
# The Zoning Atlas (issue 298), with an empty index (test_atlas_page.py loads real tiles).
os.makedirs(os.path.join(site, "data", "capacity"), exist_ok=True)
json.dump({"checked": "2026-12-09", "z": 15, "tiles": [], "totals": {"parcels": 0, "modeled": 0, "floorAreaSqFt": 0, "homes": [0, 0]}},
          open(os.path.join(site, "data", "capacity", "index.json"), "w"))
os.makedirs(os.path.join(site, "data", "roofs"), exist_ok=True)   # and no roofs yet (roofs.py)
json.dump({"built": "2026-12-18", "tiles": [], "buildings": 0, "withRoof": 0}, open(os.path.join(site, "data", "roofs", "index.json"), "w"))
PAGES.insert(PAGES.index(next(x for x in PAGES if x[0] == "/admin/")), ("/atlas.html", "window.atlasMap && atlasMap.loaded() && document.getElementById('legend').children.length > 5"))

with sync_playwright() as pw:
    b = pw.chromium.launch()
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        problems = []
        pg.on("pageerror", lambda e: problems.append(f"script error: {e}"))
        pg.on("console", lambda m: problems.append(f"console: {m.text}") if m.type == "error" else None)
        pg.on("response", lambda r: problems.append(f"404: {r.url}") if r.status == 404 and "no-such-page" not in r.url else None)
        wire(pg, site)
        # /admin/ asks who's signed in; answer "nobody" so it draws its sign-in state.
        pg.route(f"{SITE}/api/**", lambda r: r.fulfill(status=401, content_type="application/json", body=json.dumps({"error": "signed out"})))
        for path, ready in PAGES:
            if path == "/admin/" and width < 1000:   # desktop only, by decision (issue 145)
                continue
            problems.clear()
            pg.goto(SITE + path)
            pg.wait_for_function(ready, timeout=15000)
            pg.wait_for_timeout(300)
            # A signed-out /admin/ may log its own 401; anything else is a problem.
            # The 404 page's own "404" is the point; missing files on it still show as "404: <url>".
            real = [p for p in problems if not (path == "/admin/" and "401" in p)
                    and not (path == "/no-such-page" and p.startswith("console: Failed to load resource") and "404" in p)]
            check(not real, f"{path} at {width}px: {real}")
            over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            check(over <= 1, f"{path} at {width}px scrolls sideways by {over}px")
        pg.close()
    b.close()

print(f"{ok} checks passed")
