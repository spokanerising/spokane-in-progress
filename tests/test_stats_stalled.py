"""Stats: "Hide stalled" (Dec. 2026). One switch beside Homes | Projects leaves
stalled projects out of every chart that counts the map's projects, is kept in
the address (?stalled=hide), and stays pinned with the key on phones, where the
stuck key is two rows: the switches, then the stage key. Switching keeps the
reader's place, even where the browser doesn't (Safari has no scroll anchoring).
Also: coming back to the page (visibilitychange) leaves the reader where they were.
The chart builder has the same switch (?stalled=hide), and Stats' "Remix this
chart" carries it over."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, SHOTS
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

os.makedirs(SHOTS, exist_ok=True)
site, data = make_site()
P = data["projects"]
# The fixture predates stalling: stall four projects, two of each kind.
stall = [p for p in P if p.get("status") in ("Pre-Application", "Applied") and (p.get("units") or 0) > 1][:4]
check(len(stall) == 4, "four projects to stall")
for i, p in enumerate(stall):
    p["stalledFrom"] = "Pre-Application" if i % 2 == 0 else "Applied"
    p["status"] = "Stalled"
json.dump(data, open(os.path.join(site, "projects.json"), "w"))
ALL, LIVE = len(P), len([p for p in P if p["status"] != "Stalled"])

SIZE_PROJECTS = "() => [...document.querySelectorAll('#chart-size tbody tr td:nth-child(2)')].reduce((n, td) => n + +td.textContent.replace(/,/g, ''), 0)"
STALLED_KEYS = "() => [...document.querySelectorAll('#legend .legend__btn')].filter((b) => /^Stalled /.test(b.textContent.trim())).length"
NO_ANCHOR = "* { overflow-anchor: none !important; } html { scroll-behavior: auto !important; }"

with sync_playwright() as pw:
    b = pw.chromium.launch()

    # ---- Desktop: the switch, the counts, the address.
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site); pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-size tbody tr")
    sw = pg.locator("[data-stalled]")
    check(sw.is_visible(), "the switch shows when there are stalled projects")
    check(sw.get_attribute("aria-pressed") == "false", "off by default")
    check(sw.inner_text().strip() == "Hide stalled", "it says what it does")
    check(pg.evaluate(SIZE_PROJECTS) == ALL, "by default, every project counts")
    check(pg.evaluate(STALLED_KEYS) == 2, "both kinds of Stalled are in the key")
    sw.click()
    check(sw.get_attribute("aria-pressed") == "true", "on")
    check(pg.evaluate(SIZE_PROJECTS) == LIVE, "the charts leave the stalled projects out")
    check(pg.evaluate(STALLED_KEYS) == 0, "and the key drops their swatches")
    check("stalled=hide" in pg.url, "kept in the address")
    check("left out" in pg.locator("#charts-intro").inner_text(), "the key's hint says so")
    check(f"{ALL} projects" in pg.locator("#asof").inner_text(), "the byline still counts every project")
    pg.locator('[data-count="projects"]').click()
    check(pg.evaluate(SIZE_PROJECTS) == LIVE and "count=projects" in pg.url and "stalled=hide" in pg.url, "works with Projects too")
    sw.click()
    check(pg.evaluate(SIZE_PROJECTS) == ALL and "stalled" not in pg.url, "off again: every project, plain address")
    pg.goto(f"{SITE}/stats.html?stalled=hide")
    pg.wait_for_selector("#chart-size tbody tr")
    check(pg.locator("[data-stalled]").get_attribute("aria-pressed") == "true", "a shared link opens with it on")
    check(pg.evaluate(SIZE_PROJECTS) == LIVE, "and the charts follow")
    remix = pg.evaluate("remixUrl('type')")
    check("stalled=hide" in remix, f"Remix this chart carries it over: {remix}")

    # ---- The chart builder: the same switch.
    pg.goto(f"{SITE}/charts/?split=stage")
    pg.wait_for_selector("#legend li")
    keys = lambda: pg.locator("#legend li").all_inner_texts()
    check(any(k.startswith("Stalled ") for k in keys()), "builder: stalled projects count by default")
    check(pg.locator("#stalled").get_attribute("aria-pressed") == "false", "builder: the switch is off")
    pg.locator("#stalled").click()
    check(pg.locator("#stalled").get_attribute("aria-pressed") == "true", "builder: on")
    check(not any(k.startswith("Stalled ") for k in keys()), "builder: the key drops them")
    check("stalled=hide" in pg.url, "builder: kept in the address")
    check("left out" in pg.locator("#sub").inner_text(), "builder: the subtitle says so")
    check(f"Leaves out {ALL - LIVE} stalled projects" in pg.locator("#locked").inner_text(), "builder: the note counts them")
    pg.goto(f"{SITE}/charts/?split=stage&stalled=hide")
    pg.wait_for_selector("#legend li")
    check(pg.locator("#stalled").get_attribute("aria-pressed") == "true" and not any(k.startswith("Stalled ") for k in keys()), "builder: a shared link opens with it on")
    check(not errors, f"no page errors: {errors}")
    ctx.close()

    # ---- Phones: pinned with the key, two rows, the reader's place kept.
    for scheme in ("light", "dark"):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True, color_scheme=scheme)
        pg = ctx.new_page(); errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site); pg.goto(f"{SITE}/stats.html")
        pg.wait_for_selector("#chart-size tbody tr")
        pg.add_style_tag(content=NO_ANCHOR)
        pg.evaluate("() => { document.getElementById('h-where').scrollIntoView(); scrollBy(0, -150); }")
        pg.wait_for_timeout(300)
        key = pg.locator(".chartkey")
        check("is-stuck" in key.get_attribute("class"), f"{scheme}: the key is pinned")
        kb, top = key.bounding_box(), pg.locator(".masthead").bounding_box()
        check(abs(kb["y"] - (top["y"] + top["height"])) <= 2, f"{scheme}: right under the top bar")
        sb, cb, lb = (pg.locator(s).bounding_box() for s in ("[data-stalled]", ".chartkey .countswitch", "#legend"))
        check(abs(sb["y"] + sb["height"] / 2 - (cb["y"] + cb["height"] / 2)) <= 2, f"{scheme}: the two switches share a row")
        check(sb["x"] + sb["width"] <= 390 and cb["x"] >= 0, f"{scheme}: both fit the screen")
        check(lb["y"] >= cb["y"] + cb["height"] - 1, f"{scheme}: the stage key is the row below")
        check(sb["height"] >= 24, f"{scheme}: the switch is a full-size target")
        # Three slim rows: the section you're in (with Contents), the switches, the stages.
        check(kb["height"] <= 110, f"{scheme}: the pinned key stays slim ({kb['height']:.0f}px)")
        check(pg.locator(".chartkey__where").is_visible() and "Location" in pg.locator(".chartkey__where").inner_text(), f"{scheme}: and names the section you're in")
        pg.screenshot(path=f"{SHOTS}/stalled-phone-off-{scheme}.png")
        before = pg.evaluate("() => document.getElementById('h-where').getBoundingClientRect().top")
        # (A Playwright tap first scrolls the pinned button "into view"; a finger doesn't.)
        pg.evaluate("() => document.querySelector('[data-stalled]').click()")
        pg.wait_for_timeout(100)
        after = pg.evaluate("() => document.getElementById('h-where').getBoundingClientRect().top")
        check(abs(after - before) <= 2, f"{scheme}: switching keeps the reader's place ({before:.0f} → {after:.0f})")
        check("is-stuck" in key.get_attribute("class"), f"{scheme}: and the key stays pinned")
        pg.screenshot(path=f"{SHOTS}/stalled-phone-on-{scheme}.png")
        # Back from another app: the nudge that lines iOS up again leaves the page where it was.
        y = pg.evaluate("scrollY")
        pg.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
        pg.wait_for_timeout(700)
        check(abs(pg.evaluate("scrollY") - y) <= 1, f"{scheme}: coming back doesn't move the page")
        tb = pg.locator(".tabbar").bounding_box()
        check(abs(tb["y"] + tb["height"] - 844) <= 1, f"{scheme}: the tab bar sits at the bottom")
        check(not errors, f"{scheme}: no page errors: {errors}")
        ctx.close()
    b.close()

print(f"{ok} checks passed")
