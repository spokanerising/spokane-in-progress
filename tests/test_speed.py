"""Page-load guards from the speed review (issue #79, phase 3):
- The page doesn't jump while it loads (layout shift under 0.1, the "good"
  line for Core Web Vitals), on phones, tablets and wide screens, with the
  downloads slowed as on LTE. Three jumps were fixed: the header shrinking
  when the stage chart moved into the key card, phones switching to the map
  and sheet layout, and the list sliding down when the stage chips and
  filters were drawn.
- projects.json is asked for once (index.html preloads it; app.js uses that
  copy), and the browser connects to the basemap server early.
- The trimmed Literata (vendor/fonts-5.3.0-sip1) is what the pages load."""
import asyncio, json, mimetypes, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, SITE, REPO, STYLE
from playwright.async_api import async_playwright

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
  if (e.value > 0.005) window.__src.push([+e.value.toFixed(3), e.sources.map(s => (s.node && (s.node.id || s.node.className) || '?').toString().slice(0, 30))]);
} }).observe({type: 'layout-shift', buffered: true});"""

# A phone on LTE: the page paints before the scripts, fonts and data arrive,
# which is when a jump shows. (On a fast connection everything lands before
# the first paint, and the jumps hide.) Live, before #79: 0.78 on phones and
# 0.18 on desktop in exactly this simulation.
DELAY = {"app.js": 1.2, "maplibre-gl.js": 1.0, ".woff2": 2.0, "projects.json": 1.6, "styles.css": 0.3}


async def serve(route):
    path = route.request.url.split("site.test/", 1)[1].split("?")[0].split("#")[0] or "index.html"
    full = os.path.join(site, path)
    if os.path.isdir(full):
        full = os.path.join(full, "index.html")
    for ending, seconds in DELAY.items():
        if path.endswith(ending):
            await asyncio.sleep(seconds)
    if not os.path.isfile(full):
        return await route.fulfill(status=404, body="")
    await route.fulfill(status=200, body=open(full, "rb").read(),
                        content_type=mimetypes.guess_type(full)[0] or "application/octet-stream")


async def main():
    async with async_playwright() as pw:
        b = await pw.chromium.launch()
        for w, h, phone, scale in [(412, 823, True, 1.75), (390, 844, True, 3), (768, 1024, True, 2),
                                   (1000, 800, False, 1), (1350, 940, False, 1), (1920, 1080, False, 1)]:
            ctx = await b.new_context(viewport={"width": w, "height": h}, is_mobile=phone, has_touch=phone, device_scale_factor=scale)
            pg = await ctx.new_page()
            await pg.add_init_script(SHIFTS)
            await pg.add_init_script("window.__SIP_NO_SW = true")
            asked = []
            pg.on("request", lambda r: asked.append(r.url) if r.url.split("?")[0].endswith("/projects.json") else None)
            await pg.route(f"{SITE}/**", serve)
            await pg.route("https://tiles.openfreemap.org/**", lambda r: r.fulfill(status=200, body=json.dumps(STYLE), content_type="application/json"))
            await pg.goto(f"{SITE}/")
            await pg.wait_for_function("document.querySelectorAll('.card').length > 10", timeout=20000)
            await pg.wait_for_timeout(2500)
            cls = await pg.evaluate("window.__cls")
            check(cls < 0.1, f"{w}x{h}: layout shift {cls:.3f} {await pg.evaluate('window.__src')}")
            check(len(asked) == 1, f"{w}x{h}: projects.json asked for {len(asked)} times")
            check(not await pg.evaluate("!!document.querySelector('.figure--unplaced')"), f"{w}x{h}: the stage chart was placed")
            check(await pg.evaluate("getComputedStyle(document.querySelector('.layout')).visibility") == "visible", f"{w}x{h}: the page shows")
            await ctx.close()
        await b.close()

asyncio.run(main())
print(f"{ok} checks passed")
