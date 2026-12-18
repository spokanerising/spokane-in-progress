"""A card that holds still (issue 409, PR 2). On 817 S Perry St at 1440, 1100 and 390 px:
- the card has one size and place on every tab (Zoning, Find what pencils, Test my building, the spreadsheet);
- at 1,200 px and up the answer sits beside Zoning and Find what pencils, and Test my building brings its own;
- each tab keeps its own scroll (1,440 px): leaving Test my building and coming back returns the reader where they were;
- readers who ask for less motion get no slide or fade; the card closes;
- no errors."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atlas_site import site, recs, READY, wire, SITE
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

q = recs["b2318"]["ring"][0]
BOX = "(() => { const r = document.querySelector('#card').getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round) })()"
SETTLED = "document.getAnimations().every((x) => x.playState !== 'running')"

with sync_playwright() as p:
    b = p.chromium.launch()
    for width, height in ((1440, 900), (1100, 800), (390, 844)):
        L = f"{width}px"
        pg = b.new_page(viewport={"width": width, "height": height})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        wire(pg, site, simple=True)
        pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.wait_for_function(SETTLED)
        boxes = {"z": pg.evaluate(BOX)}
        if width == 1440:
            check(pg.locator(".pf__rail .pf__verdict").is_visible() and "likeliest to pencil" in pg.inner_text(".pf__rail").lower(), f"{L}: the answer sits beside Zoning")
        for t in ("f", "p", "a"):
            if t == "a":
                pg.click("[data-sheet=a]"); pg.wait_for_selector(".pf__ss")
            else:
                pg.click(f".pf__tabs [data-tab={t}]"); pg.wait_for_selector(".pf__ans" if t == "f" else ".pf__verdict", state="attached")
            pg.wait_for_function(SETTLED)
            boxes[t] = pg.evaluate(BOX)
            if width == 1440 and t == "f":
                check(pg.locator(".pf__rail .pf__verdict").is_visible(), f"{L}: and beside Find what pencils")
            if width == 1440 and t == "p":
                check(pg.locator(".pf__rail").is_hidden() and pg.locator(".pf__right .pf__verdict").is_visible(), f"{L}: Test my building brings its own answer column")
        check(len({tuple(v) for v in boxes.values()}) == 1, f"{L}: one size and place on every tab {boxes}")

        # each tab keeps its scroll, where the tabs stay in view (1,200 px and up; narrower, they scroll with the card)
        pg.click("[data-sheet=p]"); pg.wait_for_selector(".pf__tmb")
        if width != 1440:
            pg.click(".atlas__close")
            check(pg.locator("#card").is_hidden(), f"{L}: the card closes")
            check(not errs, f"{L}: no errors {errs}")
            pg.close()
            continue
        pg.evaluate("document.querySelectorAll('details[data-sec]').forEach((d) => { d.open = true })")
        sc = ".pf__left"
        pg.evaluate(f"document.querySelector('{sc}').scrollTop = 400")
        y = pg.evaluate(f"document.querySelector('{sc}').scrollTop")
        pg.click(".pf__tabs [data-tab=z]")
        pg.click(".pf__tabs [data-tab=p]"); pg.wait_for_selector(".pf__tmb")
        check(y > 0 and abs(pg.evaluate(f"document.querySelector('{sc}').scrollTop") - y) < 2, f"{L}: Test my building comes back where it was ({y})")

        pg.click(".atlas__close")
        check(pg.locator("#card").is_hidden(), f"{L}: the card closes")
        check(not errs, f"{L}: no errors {errs}")
        pg.close()

    pg = b.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    wire(pg, site, simple=True)
    pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}")
    pg.wait_for_function(READY, timeout=30000)
    pg.wait_for_selector(".pf__tabs [data-tab=p]")
    check(pg.evaluate("getComputedStyle(document.querySelector('#card')).animationName") == "none", "less motion: no slide")
    pg.click(".pf__tabs [data-tab=f]")
    check(pg.evaluate("getComputedStyle(document.querySelector('.pf')).animationName") == "none", "less motion: no fade")
    pg.close()
    b.close()
print(f"test_atlas_frame: {ok} checks passed")
