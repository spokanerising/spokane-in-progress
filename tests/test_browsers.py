"""The site in the two other browser engines (issue #79): WebKit, which is
what every iPhone and iPad browser uses, and Firefox. The other tests use
Chromium. Every page type, at phone, tablet and desktop sizes: no script
errors, nothing wider than the screen, the list fills, a project link opens,
Stats draws its charts.

On GitHub the Tests workflow installs both browsers. On a computer without
them this test says so and passes, unless SIP_ALL_BROWSERS=1."""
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
first = P[0]
hood = next(p["neighborhoodCouncil"] for p in P if p.get("neighborhoodCouncil"))
hood_slug = next(d for d in os.listdir(os.path.join(site, "n")) if os.path.isdir(os.path.join(site, "n", d)))
SIZES = [("phone", dict(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, device_scale_factor=3)),
         ("tablet", dict(viewport={"width": 820, "height": 1180}, has_touch=True, is_mobile=True, device_scale_factor=2)),
         ("desktop", dict(viewport={"width": 1280, "height": 800}))]
WIDE = "document.documentElement.scrollWidth - document.documentElement.clientWidth"
CARDS = "document.querySelectorAll('.card').length"

ran = []
with sync_playwright() as pw:
    for engine in (pw.webkit, pw.firefox):
        try:
            b = engine.launch()
        except Exception as error:
            if os.environ.get("SIP_ALL_BROWSERS") == "1" or os.environ.get("CI"):
                raise
            print(f"{engine.name} isn't installed here; skipped ({str(error).splitlines()[0][:80]})")
            continue
        ran.append(engine.name)
        for size, opts in SIZES:
            if engine.name == "firefox":       # Firefox has no phone emulation in Playwright
                opts = {k: v for k, v in opts.items() if k not in ("is_mobile",)}
            ctx = b.new_context(**opts)
            pg = ctx.new_page()
            errors = []
            # WebKit under Playwright sometimes refuses the map's own worker
            # requests (blob: URLs) through the test's request routing, with
            # "... due to access control checks". Real Safari doesn't; not
            # counted (failed 1 run in 10 on GitHub).
            pg.on("pageerror", lambda e: None if "due to access control checks" in str(e) and engine.name == "webkit"
                  else errors.append(str(e)[:200]))
            wire(pg, site)
            where = f"{engine.name} {size}"

            pg.goto(f"{SITE}/")
            pg.wait_for_function(f"{CARDS} >= {len(P)}", timeout=30000)
            check(pg.evaluate(WIDE) <= 1, f"{where} map page: wider than the screen by {pg.evaluate(WIDE)}px")
            check(pg.locator(".masthead").is_visible(), f"{where}: the header shows")
            if size == "phone":
                check(pg.locator(".tabbar").is_visible(), f"{where}: the tab bar shows")
                check(pg.evaluate("getComputedStyle(document.querySelector('.layout')).visibility") == "visible", f"{where}: the map and list show")

            pg.goto(f"{SITE}/?p={first['id']}")
            pg.wait_for_selector("#detail:not([hidden])", timeout=30000)
            check(first["name"] in pg.locator("#detail").inner_text(), f"{where}: a project link opens")
            check(pg.evaluate(WIDE) <= 1, f"{where} project: wider than the screen")

            pg.goto(f"{SITE}/stats.html")
            pg.wait_for_selector("#chart-quarter .chart__tools", timeout=30000)
            drawn = pg.evaluate("[...document.querySelectorAll('figure.chart:not([hidden])')].filter(e => e.children.length).length")
            check(drawn >= 11, f"{where} Stats: {drawn} charts")  # 13 with the 2046 target (issue 110)
            check(pg.evaluate(WIDE) <= 1, f"{where} Stats: wider than the screen by {pg.evaluate(WIDE)}px")

            for path in ("/about.html", "/glossary.html", f"/p/{first['id']}/", f"/n/{hood_slug}/"):
                pg.goto(SITE + path)
                pg.wait_for_load_state("load")
                pg.wait_for_timeout(300)
                if pg.url.startswith(SITE + "/p/") or pg.url.startswith(SITE + "/n/"):
                    check(pg.locator("h1, h2").first.is_visible(), f"{where} {path}: shows a heading")
                check(pg.evaluate(WIDE) <= 1, f"{where} {path}: wider than the screen")
            check(not errors, f"{where}: script errors {errors}")
            ctx.close()
        b.close()

print(f"{ok} checks passed ({', '.join(ran) or 'no other browsers here'}; {hood} neighborhood page)")
