"""When outside services fail, the site still works (issue #79):
- the basemap server (OpenFreeMap) doesn't answer,
- the browser can't draw the map at all (WebGL turned off, or a very old phone).
In both, the list, search, the stage counts and a project link still work,
with no script errors. With the basemap down, a plain map (the city limits,
from the site's own files) takes its place, with the dots and a note. With no
WebGL, the map says so, and phones open on the list.
Also: a script error on the site reaches /oops (oops.js), once (#79).
"""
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
open(os.path.join(site, 'boom.js'), 'w').write("throw new Error('boom');\n")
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
        if block:
            pg.wait_for_function("typeof map !== 'undefined' && map && map.getLayer && map.getLayer('project-dot')", timeout=15000)
            check(pg.evaluate("map.getStyle().layers.some(l => l.id === 'plain-city')"), "basemap down: the plain map")
            check("plain map" in pg.locator("#mapnote").inner_text(), "basemap down: a note says so")
        else:
            check(not pg.evaluate("!!document.querySelector('#map canvas')"), "no WebGL: no map drawn (as expected)")
            check("can’t draw the map" in pg.locator(".maperror").inner_text(), "no WebGL: the map says so")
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
        if not block:
            # A phone with no map opens on the list.
            phone = b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
            wire(phone, site); phone.goto(f"{SITE}/")
            phone.wait_for_function(f"{LISTED} > 10", timeout=15000)
            check(phone.evaluate("document.body.dataset.view") == "list", "no WebGL on a phone: opens on the list")
            check(phone.locator(".card").first.is_visible(), "no WebGL on a phone: the list shows")
        b.close()

    # ---- reader error reports (oops.js)
    b = pw.chromium.launch()
    pg = b.new_page()
    reports = []
    wire(pg, site)
    pg.add_init_script("window.__SIP_NO_OOPS = false")   # on for this one
    pg.route(f"{SITE}/oops", lambda r: (reports.append(r.request.post_data), r.fulfill(status=204)))
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_function("document.querySelector('#chart-quarter .chart__tools')", timeout=15000)
    # An error in the site's own code, twice: one report.
    for _ in range(2):
        pg.add_script_tag(url=f"{SITE}/boom.js")
    pg.wait_for_timeout(800)
    check(len(reports) == 1, f"one report for a repeated error, got {len(reports)}")
    import json as _json
    r = _json.loads(reports[0])
    check(r["message"].endswith("boom") and r["source"] == "/boom.js" and r["page"] == "/stats.html", r)
    check(set(r) == {"message", "source", "line", "col", "stack", "page", "ua", "at"}, f"only these fields: {sorted(r)}")
    # Errors from other sites' scripts (an extension, say) aren't sent.
    pg.evaluate("""() => { const e = new ErrorEvent('error', { message: 'ext', filename: 'chrome-extension://x/y.js' }); window.dispatchEvent(e); }""")
    pg.wait_for_timeout(300)
    check(len(reports) == 1, "other scripts' errors aren't sent")
    b.close()

print(f"{ok} checks passed")
