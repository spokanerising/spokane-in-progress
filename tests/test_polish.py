"""Whole-site polish (issue #70): no zoom on focus on any touch screen,
sideways phones get the phone layout, no sideways page scroll, an open
project doesn't cover the key card, the phone chip row fades at its edge,
and touch targets are big enough."""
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

site, data = make_site(with_facts=True)
pid = data["projects"][0]["id"]
PAGES = ["/", "/stats.html", "/about.html", "/glossary.html", f"/p/{pid}/"]

TOUCH = {
    "iPhone SE": (375, 667), "iPhone 15": (393, 852), "iPhone 15 sideways": (852, 393),
    "iPhone Pro Max sideways": (932, 430), "iPad mini": (768, 1024), "iPad Air sideways": (1180, 820),
}
DESK = {"1000px": (1000, 700), "laptop": (1280, 800), "1920px": (1920, 1080)}

SMALL_FIELDS = """() => [...document.querySelectorAll('input:not([type=checkbox]):not([type=radio]):not([type=range]):not([type=hidden]), select, textarea')]
  .filter(e => parseFloat(getComputedStyle(e).fontSize) < 16).map(e => (e.id || e.className) + ' ' + getComputedStyle(e).fontSize)"""
OVERFLOW = "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
# Controls outside running text whose box, plus any invisible ::before hit area, is under 24px.
SMALL_TAPS = """() => [...document.querySelectorAll('a, button, summary, select, input:not([type=checkbox]):not([type=radio])')].filter(e => {
  const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  if (!r.width || !r.height || s.visibility === 'hidden' || e.closest('[hidden], .visually-hidden, .gloss, .maplibregl-ctrl-attrib, figcaption, p:not(.placelinks), li, dd, td, .skip')) return false;
  const b = getComputedStyle(e, '::before'), hit = b.content !== 'none' && b.position === 'absolute' ? 16 : 0;
  const pad = s.display === 'inline' ? parseFloat(s.paddingTop) * 2 : 0;
  return r.width + hit < 24 || r.height + hit + pad < 24;
}).map(e => (e.getAttribute('aria-label') || e.textContent.trim() || e.className).slice(0, 30))"""

with sync_playwright() as pw:
    b = pw.chromium.launch()
    for name, (w, h) in {**TOUCH, **DESK}.items():
        touch = name in TOUCH
        ctx = b.new_context(viewport={"width": w, "height": h}, has_touch=touch, is_mobile=touch and w < 1000)
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site)
        for path in PAGES:
            pg.goto(SITE + path)
            pg.wait_for_timeout(700)
            check(pg.evaluate(OVERFLOW) <= 0, f"{name} {path}: no sideways page scroll")
            if touch:
                small = pg.evaluate(SMALL_FIELDS)
                check(not small, f"{name} {path}: every field is 16px or more, so iOS won't zoom: {small}")
                taps = pg.evaluate(SMALL_TAPS)
                check(not taps, f"{name} {path}: touch targets at least 24px: {taps}")
        check(not errors, f"{name}: no script errors: {errors}")
        ctx.close()

    # A Pro Max held sideways gets the phone layout: tab bar, map above the sheet.
    ctx = b.new_context(viewport={"width": 932, "height": 430}, has_touch=True, is_mobile=True)
    pg = ctx.new_page(); wire(pg, site)
    pg.goto(SITE + "/"); pg.wait_for_selector(".card", state="attached"); pg.wait_for_timeout(500)
    check(pg.evaluate("getComputedStyle(document.querySelector('.tabbar')).display") != "none", "sideways Pro Max: tab bar shows")
    check(pg.locator(".paneltoggle").is_hidden(), "sideways Pro Max: no desktop panel toggle")
    check(pg.inner_text("#inview").strip().startswith("All"), f"sideways phone: the opening map shows every project: {pg.inner_text('#inview')}")
    ctx.close()

    # Phones: the chip row fades at the edge with more chips, and stops fading at the end.
    ctx = b.new_context(viewport={"width": 393, "height": 852}, has_touch=True, is_mobile=True)
    pg = ctx.new_page(); wire(pg, site)
    pg.goto(SITE + "/"); pg.wait_for_timeout(800)
    cls = lambda: pg.evaluate("document.getElementById('status-chips').className")
    check("has-more-right" in cls() and "has-more-left" not in cls(), f"chip row fades on the right at the start: {cls()}")
    pg.evaluate("const c = document.getElementById('status-chips'); c.scrollLeft = c.scrollWidth")
    pg.wait_for_timeout(200)
    check("has-more-left" in cls() and "has-more-right" not in cls(), f"chip row fades on the left at the end: {cls()}")
    # Opening a project from a link: Close takes focus without the keyboard ring.
    pg.goto(f"{SITE}/?p={pid}"); pg.wait_for_timeout(800)
    check(pg.evaluate("document.activeElement.id") == "detail-close", "Close has focus when a project opens")
    check(pg.evaluate("getComputedStyle(document.activeElement).outlineStyle") == "none", "no focus ring after a tap or page load")
    ctx.close()

    # Keyboard users still see the ring.
    pg = b.new_page(viewport={"width": 1280, "height": 800}); wire(pg, site)
    pg.goto(SITE + "/"); pg.wait_for_selector(".card")
    pg.keyboard.press("Tab")
    pg.locator(".card").first.focus(); pg.keyboard.press("Enter"); pg.wait_for_timeout(500)
    check(pg.evaluate("document.activeElement.id") == "detail-close", "Close has focus after opening a project by keyboard")
    check(pg.evaluate("getComputedStyle(document.activeElement).outlineStyle") != "none", "keyboard focus ring shows on Close")
    pg.close()

    # About 1000px wide: an open project hides the key card instead of covering it.
    pg = b.new_page(viewport={"width": 1000, "height": 700}); wire(pg, site)
    pg.goto(f"{SITE}/?p={pid}"); pg.wait_for_timeout(800)
    check(pg.evaluate("getComputedStyle(document.getElementById('keycard')).visibility") == "hidden", "1000px: key card steps aside for an open project")
    pg.click("#detail-close"); pg.wait_for_timeout(300)
    check(pg.evaluate("getComputedStyle(document.getElementById('keycard')).visibility") == "visible", "1000px: key card returns when the project closes")
    pg.close()

    # Wide screens: chips fill their rows; the odd last filter spans the row.
    pg = b.new_page(viewport={"width": 1280, "height": 800}); wire(pg, site)
    pg.goto(SITE + "/"); pg.wait_for_selector(".card")
    rows = pg.evaluate("""() => { const c = document.getElementById('status-chips').getBoundingClientRect();
      const rows = {}; document.querySelectorAll('#status-chips .chipwrap').forEach(w => { const r = w.getBoundingClientRect(); (rows[Math.round(r.top)] ||= []).push(r.right); });
      return Object.values(rows).map(rs => Math.round(c.right - Math.max(...rs))); }""")
    check(all(abs(g) <= 1 for g in rows), f"each chip row reaches the panel's right edge: {rows}")
    last = pg.evaluate("() => { const s = document.getElementById('pickers'); const l = s.lastElementChild; return [l.getBoundingClientRect().width, s.getBoundingClientRect().width]; }")
    check(abs(last[0] - last[1]) <= 1 or len(pg.query_selector_all("#pickers > *")) % 2 == 0, f"odd last filter spans the row: {last}")
    pg.close()
    b.close()

print(f"{ok} checks passed")
