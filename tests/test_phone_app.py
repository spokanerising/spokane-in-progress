"""Phones (issue #45): the list sheet (peek, half, full), the project sheet,
the tab bar, the filters page, and dragging by touch. Desktop is unchanged."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from harness import make_site, wire, SITE, SHOTS
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

os.makedirs(SHOTS, exist_ok=True)
site = make_site()
site = site[0] if isinstance(site, tuple) else site
READY = "typeof map !== 'undefined' && map && state.list && document.body.dataset.sheet"
errors = []

def sheet_h(pg):
    return pg.evaluate("document.getElementById('panel').getBoundingClientRect().height")

def settle(pg, ms=450):
    """Wait ms, then until no CSS animation or transition is still running:
    on a busy machine the sheet's slide can outlast a fixed wait (#79)."""
    pg.wait_for_timeout(ms)
    try:
        pg.wait_for_function("document.getAnimations().every(a => a.playState !== 'running')", timeout=5000)
    except Exception:
        pass

def touch_drag(pg, x, y0, y1, steps=8, x1=None):
    """A real finger drag (CDP touch events), from (x, y0) to (x1 or x, y1)."""
    x1 = x if x1 is None else x1
    cdp = pg.context.new_cdp_session(pg)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y0}]})
    for i in range(1, steps + 1):
        f = i / steps
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x + (x1 - x) * f, "y": y0 + (y1 - y0) * f}]})
        pg.wait_for_timeout(16)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

with sync_playwright() as pw:
    b = pw.chromium.launch()

    for name, w, h in [("se", 375, 667), ("iphone", 393, 852), ("max", 430, 932)]:
        ctx = b.new_context(viewport={"width": w, "height": h}, is_mobile=True, has_touch=True, device_scale_factor=2)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site); pg.goto(f"{SITE}/"); pg.wait_for_function(READY); settle(pg)

        # ---- starts at peek: about a sixth of the screen, map first
        check(pg.evaluate("document.body.dataset.sheet") == "peek", f"{name}: starts at peek")
        ph = sheet_h(pg)
        check(max(132, h / 6) - 2 <= ph <= max(132, h / 6) + 2, f"{name}: peek is about 1/6 of the screen ({ph} of {h})")
        check(pg.locator("#search").bounding_box()["y"] + 40 <= h, f"{name}: search shows at peek")
        check(pg.locator('.tabbar__tab[data-tab="map"]').get_attribute("aria-current") == "page", f"{name}: Map tab current")
        check(not pg.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"), f"{name}: no sideways scroll")
        tb = pg.locator(".tabbar").bounding_box()
        check(abs(tb["y"] + tb["height"] - h) <= 1, f"{name}: tab bar at the bottom {tb}")
        key = pg.locator("#mapkey").bounding_box()
        check(key["y"] + key["height"] <= pg.locator("#panel").bounding_box()["y"], f"{name}: map key sits above the sheet")
        # The map runs under the frosted bars (issue 116): padded for them too.
        mp = pg.evaluate("map.getPadding()")
        check(abs(mp["bottom"] - ph - tb["height"]) <= 1, f"{name}: map centres above the sheet and tab bar ({mp} vs {ph} + {tb['height']})")
        check(abs(mp["top"] - pg.locator(".masthead").bounding_box()["height"]) <= 1, f"{name}: and below the top bar ({mp})")
        mb = pg.locator("#map").bounding_box()
        check(mb["y"] <= 0.5 and abs(mb["y"] + mb["height"] - h) <= 1, f"{name}: map runs edge to edge under the bars {mb}")
        check(pg.evaluate("!!document.querySelector('#panel .figure')"), f"{name}: stage chart rides in the sheet")
        pg.screenshot(path=f"{SHOTS}/phone-{name}-peek.png")

        # ---- tapping the handle steps up, then back down; labels follow
        hd = pg.locator("#sheet-handle")
        check(hd.get_attribute("aria-label") == "Show more of the project list", "peek label")
        hd.tap(); settle(pg)
        check(pg.evaluate("document.body.dataset.sheet") == "half", f"{name}: tap → half")
        hd.tap(); settle(pg)
        check(pg.evaluate("document.body.dataset.sheet") == "full", f"{name}: tap → full")
        check(pg.locator('.tabbar__tab[data-tab="list"]').get_attribute("aria-current") == "page", f"{name}: full list = List tab")
        check("view=list" in pg.url, f"{name}: address says view=list at full")
        check(pg.evaluate("getComputedStyle(document.querySelector('.mapwrap')).visibility") == "hidden", "map hidden under the full list")
        hd.tap(); settle(pg)
        check(pg.evaluate("document.body.dataset.sheet") == "peek", f"{name}: tap at full → peek")
        check("view=list" not in pg.url, "address drops view=list")

        # ---- keyboard: arrows on the handle
        hd.focus(); pg.keyboard.press("ArrowUp"); settle(pg)
        check(pg.evaluate("document.body.dataset.sheet") == "half", "ArrowUp → half")
        pg.keyboard.press("ArrowDown"); settle(pg)
        check(pg.evaluate("document.body.dataset.sheet") == "peek", "ArrowDown → peek")

        # ---- dragging by touch: the handle, and the sheet body below full height
        y = pg.locator("#sheet-handle").bounding_box()["y"] + 10
        touch_drag(pg, w / 2, y, h * 0.15); settle(pg)
        check(pg.evaluate("document.body.dataset.sheet") == "full", f"{name}: drag the handle up → full")
        y = pg.locator("#sheet-handle").bounding_box()["y"] + 10
        touch_drag(pg, w / 2, y, h - 120); settle(pg)
        check(pg.evaluate("document.body.dataset.sheet") == "peek", f"{name}: drag it down → peek")
        y = pg.locator("#status-chips").bounding_box()["y"] + 12   # the stage chips, not the handle
        touch_drag(pg, w / 2, y, h * 0.5); settle(pg)
        check(pg.evaluate("document.body.dataset.sheet") in ("half", "full"), f"{name}: swipe the sheet up")

        # ---- the List tab, then a project opens over the map at half
        pg.locator('.tabbar__tab[data-tab="list"]').tap(); settle(pg)
        check(pg.evaluate("document.body.dataset.sheet") == "full", "List tab → full")
        pg.locator(".card").first.tap(); pg.wait_for_selector("#detail:not([hidden])"); settle(pg, 900)
        check(pg.evaluate("document.body.dataset.dsheet") == "half", f"{name}: project opens at half")
        d = pg.locator("#detail").bounding_box()
        check(d["y"] > 120 and d["width"] >= w - 1, f"{name}: project sheet leaves the map showing {d}")
        check(pg.evaluate("document.getElementById('panel').hasAttribute('inert')"), "list inert under the project")
        check(not pg.evaluate("document.querySelector('.mapwrap').hasAttribute('inert')"), "map still usable at half")
        check(not pg.evaluate("document.querySelector('.tabbar').closest('[inert]')"), "tab bar stays live")
        check(abs(pg.evaluate("map.getPadding().bottom") - d["height"] - pg.locator(".tabbar").bounding_box()["height"]) <= 2, "map centres the project above its sheet and the tab bar")
        check(pg.evaluate("document.activeElement.id") == "detail-close", "focus on Close")
        pg.screenshot(path=f"{SHOTS}/phone-{name}-project.png")
        pg.locator("#detail-handle").tap(); settle(pg)
        check(pg.evaluate("document.body.dataset.dsheet") == "full", "project handle → full")
        check(pg.evaluate("document.querySelector('.mapwrap').hasAttribute('inert')"), "map inert under the full project")
        pg.locator("#detail-close").tap(); settle(pg)
        check(pg.evaluate("document.getElementById('detail').hidden"), "Close closes")
        check(pg.evaluate("document.body.dataset.sheet") == "full", "list comes back as it was")
        check(not pg.evaluate("document.getElementById('panel').hasAttribute('inert')"), "list live again")

        # ---- dragging a project down past half closes it
        pg.locator(".card").nth(1).tap(); pg.wait_for_selector("#detail:not([hidden])"); settle(pg, 900)
        y = pg.locator("#detail-handle").bounding_box()["y"] + 10
        touch_drag(pg, w / 2, y, h - 60); settle(pg)
        check(pg.evaluate("document.getElementById('detail').hidden"), f"{name}: drag a project down to close it")

        # ---- the Map tab from a full list
        # The list settles back to full after the drag before the next tap.
        try:
            pg.wait_for_function("document.body.dataset.sheet === 'full' && !document.querySelector('.is-dragging, .is-animating')", timeout=5000)
        except Exception:
            pass
        settle(pg, 300)
        # A click on the tab itself: on a busy machine a tap at the tab's
        # spot could land on a card while the layout was still settling (#79).
        pg.locator('.tabbar__tab[data-tab="map"]').dispatch_event("click")
        # Wait for the sheet to get there, not a fixed time: on a busy machine
        # the animation runs long (#79).
        try:
            pg.wait_for_function("document.body.dataset.sheet === 'peek'", timeout=5000)
        except Exception:
            pass
        check(pg.evaluate("document.body.dataset.sheet") == "peek", "Map tab → peek")

        # ---- filters: a page of their own
        pg.locator("#sheet-handle").tap(); settle(pg)
        pg.locator("#more-filters").tap(); settle(pg)
        fp = pg.locator("#more-filters-panel")
        check(fp.get_attribute("role") == "dialog" and fp.get_attribute("aria-modal") == "true", "filters are a dialog")
        r = fp.bounding_box()
        check(r["x"] <= 0.5 and r["y"] <= 0.5 and r["width"] >= w - 1 and r["height"] >= h - 1, f"{name}: filters fill the screen {r}")
        check(pg.evaluate("document.activeElement.id") == "h-filters", "focus on the Filters heading")
        check(pg.evaluate("!!document.querySelector('.tabbar').closest('[inert]')"), "behind the filters is inert")
        check("projects" in pg.locator("#filters-count").inner_text(), "live count beside Done")
        pg.screenshot(path=f"{SHOTS}/phone-{name}-filters.png")
        pg.locator('.picker[data-picker="size"] summary').tap()
        pg.locator('.picker[data-picker="size"] .picker__item:has(input[data-o="100"]) .only').tap(); settle(pg, 200)
        btn = pg.evaluate("document.getElementById('more-filters').textContent")
        check("1 on" in btn, f"Filters button shows how many are on: {btn!r} {pg.url}")
        pg.locator("#more-filters-done").tap(); settle(pg)
        check(fp.get_attribute("role") is None, "closed")
        check(pg.evaluate("document.activeElement.id") == "more-filters", "focus back on Filters")
        check(not pg.evaluate("!!document.querySelector('.tabbar').closest('[inert]')"), "everything live again")
        ctx.close()

    # ---- ?view=list opens at full; a project link opens at half
    ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pg = ctx.new_page(); wire(pg, site)
    pg.goto(f"{SITE}/?view=list"); pg.wait_for_function(READY); settle(pg)
    check(pg.evaluate("document.body.dataset.sheet") == "full", "?view=list → full")
    first = pg.evaluate("state.list[0].id")
    pg.goto(f"{SITE}/?p={first}"); pg.wait_for_function(READY); pg.wait_for_selector("#detail:not([hidden])"); settle(pg, 900)
    check(pg.evaluate("document.body.dataset.dsheet") == "half", "a shared project link opens at half")
    pg.go_back(); settle(pg)
    # ---- the other pages carry the tab bar too
    for path, tab in [("/stats", "stats"), ("/about", None), ("/glossary", None)]:
        pg.goto(SITE + path); settle(pg, 300)
        check(pg.locator(".tabbar").is_visible(), f"{path}: tab bar")
        cur = pg.evaluate("[...document.querySelectorAll('.tabbar__tab[aria-current]')].map(a => a.dataset.tab)")
        check(cur == ([tab] if tab else []), f"{path}: current tab {cur}")
        check(pg.locator('#tabmore a[href="/glossary"]').count() == 1, f"{path}: Glossary still in reach, under More")
        last = pg.evaluate("Math.max(...[...document.querySelectorAll('main *')].map(e => e.getBoundingClientRect().bottom + scrollY))")
        pg.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)"); settle(pg, 100)
        top = pg.locator(".tabbar").bounding_box()["y"] + pg.evaluate("scrollY")
        check(last <= top + 1, f"{path}: the tab bar covers nothing at the end of the page")
    ctx.close()

    # ---- the installed app: outside links open in Safari's in-app browser
    ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    ctx.add_init_script("Object.defineProperty(navigator, 'standalone', { get: () => true })")
    pg = ctx.new_page(); wire(pg, site)
    pg.goto(f"{SITE}/?p={first}"); pg.wait_for_function(READY); pg.wait_for_selector("#detail:not([hidden])")
    check(pg.evaluate("document.documentElement.classList.contains('is-app')"), "installed app noticed")
    got = pg.evaluate("""() => {
      const out = [];
      document.addEventListener('click', (e) => { const a = e.target.closest('a'); out.push([a.getAttribute('href'), a.target]); e.preventDefault(); });
      let outside = [...document.querySelectorAll('#detail a[href^="http"]')].find(a => !a.href.startsWith(location.origin) && !a.target);
      if (!outside) {  // not every project has one; what's tested is the click handling, not the data (#79)
        outside = Object.assign(document.createElement('a'), { href: 'https://example.org/', textContent: 'outside' });
        document.querySelector('#detail').appendChild(outside);
      }
      const inside = document.querySelector('.tabbar__tab[data-tab="stats"]');
      [outside, inside].forEach(a => a && a.click());
      return out;
    }""")
    check(len(got) == 2 and got[0][1] == "_blank" and got[1][1] == "", f"outside links leave the app, its own don't: {got}")
    ctx.close()

    # ---- swiping in from the left edge closes a project (installed app only)
    for app in (True, False):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        if app: ctx.add_init_script("Object.defineProperty(navigator, 'standalone', { get: () => true })")
        pg = ctx.new_page(); wire(pg, site)
        pg.goto(f"{SITE}/?p={first}"); pg.wait_for_function(READY); pg.wait_for_selector("#detail:not([hidden])"); settle(pg, 900)
        touch_drag(pg, 4, 600, 610, x1=60, steps=6); settle(pg)
        check(not pg.evaluate("document.getElementById('detail').hidden"), f"app={app}: a short edge swipe springs back")
        check(pg.evaluate("document.getElementById('detail').style.transform") == "", "and leaves no offset")
        touch_drag(pg, 4, 600, 610, x1=300); settle(pg, 600)
        # Outside the app the browser's own Back takes the swipe (in this Chrome,
        # it leaves the page); the site doesn't close the project itself.
        closed = pg.evaluate("document.getElementById('detail') ? document.getElementById('detail').hidden : 'browser back'")
        check(closed is True if app else closed in (False, "browser back"), f"app={app}: edge swipe {'closes' if app else 'is left to the browser'} ({closed})")
        ctx.close()

    # ---- the installed app picks up where you left it; Safari doesn't
    for app in (True, False):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        if app: ctx.add_init_script("Object.defineProperty(navigator, 'standalone', { get: () => true })")
        pg = ctx.new_page(); wire(pg, site)
        pg.goto(f"{SITE}/?size=100&sort=homes&p={first}"); pg.wait_for_function(READY); settle(pg)
        pg.evaluate("map.jumpTo({center: [-117.39, 47.69], zoom: 14.2})"); settle(pg, 400)
        pg.goto(f"{SITE}/"); pg.wait_for_function(READY); settle(pg, 600)
        q = pg.evaluate("location.search")
        if app:
            check("size=100" in q and "sort=homes" in q and "p=" not in q, f"app: filters and sort back, no project: {q}")
            c = pg.evaluate("[map.getCenter().lng, map.getCenter().lat, map.getZoom()]")
            check(abs(c[0] + 117.39) < 0.001 and abs(c[1] - 47.69) < 0.001 and abs(c[2] - 14.2) < 0.05, f"app: map view back {c}")
            check(pg.locator("#pills .pill").count() >= 1, "app: restored filters show as pills")
        else:
            check(q == "", f"Safari: a bare address is the plain map: {q!r}")
        ctx.close()

    # ---- the one-time Home Screen tip: iPhone Safari, second visit, once
    SAFARI = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1"
    ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, user_agent=SAFARI)
    pg = ctx.new_page(); wire(pg, site)
    pg.goto(f"{SITE}/"); pg.wait_for_function(READY); settle(pg, 3000)
    check(pg.locator(".a2hs").count() == 0, "no tip on the first visit")
    pg.evaluate("sessionStorage.clear()")          # a new visit
    pg.goto(f"{SITE}/"); pg.wait_for_function(READY); settle(pg, 3000)
    tipbox = pg.locator(".a2hs")
    check(tipbox.is_visible() and "Add to Home Screen" in tipbox.inner_text(), "tip on the second visit")
    r = tipbox.bounding_box()
    check(r["x"] >= 0 and r["x"] + r["width"] <= 390 and r["y"] + r["height"] <= pg.locator("#panel").bounding_box()["y"], f"tip on screen, above the sheet {r}")
    pg.screenshot(path=f"{SHOTS}/phone-a2hs.png")
    pg.locator(".a2hs__close").tap(); settle(pg, 200)
    check(pg.locator(".a2hs").count() == 0, "closes")
    pg.evaluate("sessionStorage.clear()")
    pg.goto(f"{SITE}/"); pg.wait_for_function(READY); settle(pg, 3000)
    check(pg.locator(".a2hs").count() == 0, "never again")
    ctx.close()
    for label, extra in [("installed", "Object.defineProperty(navigator, 'standalone', { get: () => true })"), ("Chrome on iPhone", None)]:
        ua = SAFARI.replace("Version/26.0", "CriOS/140.0") if extra is None else SAFARI
        ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, user_agent=ua)
        ctx.add_init_script("localStorage.setItem('sip-visits', '5')")
        if extra: ctx.add_init_script(extra)
        pg = ctx.new_page(); wire(pg, site); pg.goto(f"{SITE}/"); pg.wait_for_function(READY); settle(pg, 3000)
        check(pg.locator(".a2hs").count() == 0, f"no tip: {label}")
        ctx.close()

    # ---- More: Atlas, About and Glossary behind the last tab (Dec. 2026)
    ctx = b.new_context(viewport={"width": 375, "height": 667}, is_mobile=True, has_touch=True)
    pg = ctx.new_page(); wire(pg, site)
    pg.goto(f"{SITE}/"); pg.wait_for_function(READY); settle(pg)
    more = pg.locator('.tabbar__tab[data-tab="more"]')
    check(more.inner_text().strip().lower() == "more", "last tab says More")
    check(pg.locator('.tabbar__tab[data-tab="about"]').count() == 0, "no About tab")
    menu = pg.locator("#tabmore")
    check(not menu.is_visible(), "More menu starts shut")
    more.tap(); settle(pg, 200)
    check(menu.is_visible(), "More opens its menu")
    check([a.get_attribute("href") for a in menu.locator("a").all()] == ["/atlas", "/about", "/glossary"], "menu: Atlas, About, Glossary")
    r, t = menu.bounding_box(), pg.locator(".tabbar").bounding_box()
    check(r["x"] >= 0 and r["x"] + r["width"] <= 375 and r["y"] + r["height"] <= t["y"], f"menu on screen, above the tab bar {r}")
    pg.screenshot(path=f"{SHOTS}/phone-more.png")
    pg.keyboard.press("Escape"); settle(pg, 200)
    check(not menu.is_visible(), "Escape shuts it")
    pg.goto(f"{SITE}/about"); settle(pg)
    check("is-current" in (more.get_attribute("class") or ""), "on About, More is lit")
    check(menu.locator('a[aria-current="page"]').get_attribute("href") == "/about", "on About, About is marked in the menu")
    check(pg.evaluate("[...document.querySelectorAll('.pagenav a')].every(a => !a.offsetParent)"), "phone top bar: no text links (they're in More)")
    ctx.close()

    # ---- desktop: none of it
    pg = b.new_page(viewport={"width": 1280, "height": 900}); wire(pg, site)
    pg.goto(f"{SITE}/"); pg.wait_for_function("typeof map !== 'undefined' && map && state.list"); settle(pg)
    check(not pg.locator(".tabbar").is_visible(), "desktop: no tab bar")
    check(not pg.locator("#sheet-handle").is_visible(), "desktop: no handle")
    check(pg.evaluate("!!document.querySelector('#keycard .figure') && !!document.querySelector('#keycard #mapkey')"), "desktop: stage chart and size key in the key card")
    check(pg.evaluate("map.getPadding().bottom") == 0, "desktop: no sheet padding")
    check(pg.evaluate("document.body.dataset.sheet") is None, "desktop: no sheet state")
    pg.close()

    check(not errors, errors)
    b.close()
print(f"{ok} checks passed")
