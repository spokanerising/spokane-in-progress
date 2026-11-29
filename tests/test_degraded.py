"""When outside services fail, the site still works (issue #79):
- the basemap server (OpenFreeMap) doesn't answer,
- the browser can't draw the map at all (WebGL turned off, or a very old phone).
In both, the list, search, the stage counts and a project link still work,
with no script errors. (Phase 4 adds a plain fallback map and a note.)"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

site, data = make_site()
P = data["projects"]
LISTED = "document.querySelectorAll('.card').length"

with sync_playwright() as pw:
    for label, args, block in [("basemap down", [], True),
                               ("no WebGL", ["--disable-webgl", "--disable-3d-apis", "--disable-gpu"], False)]:
        b = pw.chromium.launch(args=args)
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site)
        if block:
            pg.route("https://tiles.openfreemap.org/**", lambda r: r.abort())
        pg.goto(f"{SITE}/")
        pg.wait_for_function(f"{LISTED} > 10", timeout=15000)
        check(pg.evaluate(LISTED) == len(P), f"{label}: every project listed")
        check("wrong" not in pg.locator("#count-stamp").inner_text().lower(), f"{label}: the stage counts draw")
        if not block:
            check(not pg.evaluate("!!document.querySelector('#map canvas')"), "no WebGL: no map drawn (as expected)")
        # Search narrows the list.
        name = next(p["name"] for p in P if len(p["name"].split()) >= 2)
        pg.fill("#search", name)
        pg.wait_for_function(f"{LISTED} < {len(P)}", timeout=5000)
        check(name in pg.locator(".card").first.inner_text(), f"{label}: search finds {name}")
        # A project link opens.
        pg.goto(f"{SITE}/?p={P[3]['id']}")
        pg.wait_for_selector("#detail:not([hidden])", timeout=15000)
        check(P[3]["name"] in pg.locator("#detail").inner_text(), f"{label}: a project link opens")
        check(not errors, f"{label}: script errors {errors}")
        b.close()

print(f"{ok} checks passed")
