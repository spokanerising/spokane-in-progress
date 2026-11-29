"""Page-load guards from the speed review (issue #79, phase 3):
- The page doesn't jump while it loads (layout shift under 0.1, the "good"
  line for Core Web Vitals), on wide screens and phones, on a slow phone CPU.
  Two jumps were fixed: the header shrinking when the stage chart moved into
  the key card, and the list sliding down when the stage chips and filters
  were drawn.
- projects.json is asked for once (index.html preloads it; app.js uses that
  copy), and the browser connects to the basemap server early.
- The trimmed Literata (vendor/fonts-5.3.0-sip1) is what the pages load."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

html = open(os.path.join(REPO, "index.html"), encoding="utf-8").read()
check('<link rel="preload" href="/projects.json" as="fetch" crossorigin>' in html, "projects.json is preloaded")
check('<link rel="preconnect" href="https://tiles.openfreemap.org" crossorigin>' in html, "the basemap server is preconnected")
for page in ("index.html", "stats.html", "about.html", "glossary.html", "404.html"):
    text = open(os.path.join(REPO, page), encoding="utf-8").read()
    check("/vendor/fonts-5.3.0-sip1/literata-latin-opsz-normal.woff2" in text and "fonts-5.3.0/" not in text, f"{page}: the trimmed fonts")
check(os.path.getsize(os.path.join(REPO, "vendor/fonts-5.3.0-sip1/literata-latin-opsz-normal.woff2")) < 70_000, "Literata is the trimmed file")

site, data = make_site(with_facts=True)
SHIFTS = """window.__cls = 0; window.__src = [];
new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) {
  window.__cls += e.value;
  if (e.value > 0.01) window.__src.push(e.sources.map(s => (s.node && (s.node.id || s.node.className) || '?').toString().slice(0, 30)));
} }).observe({type: 'layout-shift', buffered: true});"""

with sync_playwright() as pw:
    b = pw.chromium.launch()
    for w, h, phone in [(1000, 800, False), (1280, 800, False), (1440, 900, False), (1920, 1080, False),
                        (390, 844, True), (768, 1024, True)]:
        ctx = b.new_context(viewport={"width": w, "height": h}, is_mobile=phone, has_touch=phone)
        pg = ctx.new_page()
        pg.add_init_script(SHIFTS)
        ctx.new_cdp_session(pg).send("Emulation.setCPUThrottlingRate", {"rate": 4})   # a mid-range phone's CPU
        asked = []
        pg.on("request", lambda r: asked.append(r.url) if r.url.split("?")[0].endswith("/projects.json") else None)
        wire(pg, site)
        pg.goto(f"{SITE}/")
        pg.wait_for_function("document.querySelectorAll('.card').length > 10", timeout=20000)
        pg.wait_for_timeout(1500)
        cls = pg.evaluate("window.__cls")
        check(cls < 0.1, f"{w}x{h}: layout shift {cls:.3f} {pg.evaluate('window.__src')}")
        check(len(asked) == 1, f"{w}x{h}: projects.json asked for {len(asked)} times")
        check(not pg.evaluate("!!document.querySelector('.figure--unplaced')"), f"{w}x{h}: the stage chart was placed")
        ctx.close()
    b.close()
print(f"{ok} checks passed")
