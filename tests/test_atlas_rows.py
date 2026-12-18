"""One row grid and one way to open things (issue 409, PR 1). On 817 S Perry St, townhomes for sale, at 1280 and 390 px:
- every number and choice row has exactly two action slots, and every lock and every value box lines up down the card;
- typing a new land price and pressing Enter doesn't move the value box; the row then shows Undo on its note's line;
- each section head and each fold inside one opens with the same round chevron, and each section head says what's inside;
- Parking has no second "Parking" heading; Incentives on a for-sale design has no lock and offers Switch to rent;
- building types that don't fit the lot are shown crossed out and can't be picked;
- PR 3: a parking table's Use picks its row; on phones one answer shows (the bar), and Details opens and closes the
  full one; the spreadsheet's boxes are the rows' boxes and line up;
- no errors; at 390 px nothing scrolls sideways."""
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
BOX = "(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [Math.round(r.left), Math.round(r.width)] }"

with sync_playwright() as p:
    b = p.chromium.launch()
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        wire(pg, site, simple=True)
        pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        pg.click(".pf__chip[data-type=town]")
        pg.click("[data-ten=sell]")
        L = f"{width}px"
        pg.evaluate("document.querySelectorAll('details[data-sec]').forEach((d) => { d.open = true })")

        slots = pg.evaluate("[...document.querySelectorAll('.pf__tmb .pf__nr')].map((r) => r.querySelector(':scope > .pf__nra') ? r.querySelector(':scope > .pf__nra').children.length : 0)")
        check(slots and all(n == 2 for n in slots), f"{L}: every row has two action slots {slots}")
        locks = pg.evaluate("[...new Set([...document.querySelectorAll('.pf__tmb .pf__nr > .pf__nra > :last-child')].filter((x) => x.offsetParent).map((x) => Math.round(x.getBoundingClientRect().right)))]")
        check(len(locks) == 1, f"{L}: every lock slot lines up {locks}")
        boxes = pg.evaluate("[...new Set([...document.querySelectorAll('.pf__tmb .pf__nr:not(.pf__nr--ch) > .pf__nrv')].map((x) => { const r = x.getBoundingClientRect(); return Math.round(r.left) + ',' + Math.round(r.width) }))]")
        check(len(boxes) == 1, f"{L}: every value box has the same place and width {boxes}")

        before = pg.evaluate(BOX, "#pf-n-land")
        pg.fill("#pf-n-land", "2000000")
        pg.press("#pf-n-land", "Enter")
        pg.wait_for_selector(".pf__nr[data-row=land].is-mine")
        check(pg.evaluate(BOX, "#pf-n-land") == before, f"{L}: the land box stays put after a change")
        check(pg.locator(".pf__nr[data-row=land] .pf__nrl em .pf__undo").count() == 1, f"{L}: Undo sits on the note's line")
        pg.click(".pf__nr[data-row=land] .pf__undo")
        check(pg.evaluate(BOX, "#pf-n-land") == before, f"{L}: and after Undo")

        heads = pg.locator(".pf__sxh")
        check(heads.count() == 7 and pg.locator(".pf__sxh > .pf__chev").count() == 7, f"{L}: seven section heads, each with the chevron")
        check(all("Inside:" in t for t in pg.locator(".pf__sxw").all_inner_texts()), f"{L}: each section head says what's inside")
        folds = pg.locator(".pf__tmb .pf__fold > summary")
        check(folds.count() > 0 and pg.locator(".pf__tmb .pf__fold > summary > .pf__chev").count() == folds.count(), f"{L}: every fold opens with the same chevron")
        check(pg.locator(".pf__sxo").count() == 0, f"{L}: no Open/Close pills")

        check("PARKING" not in pg.inner_text("#pf-sec-p .pf__sxb").split("\n")[0:2], f"{L}: Parking doesn't repeat its heading")
        check(pg.locator("#pf-sec-i [data-lk=prog]").count() == 0 and pg.locator("#pf-sec-i [data-ten=rent]").count() == 1, f"{L}: Incentives for sale: no lock, Switch to rent")
        nofit = pg.locator(".pf__nofit")
        check(nofit.count() >= 1 and all(nofit.nth(i).is_disabled() for i in range(nofit.count())), f"{L}: types that don't fit are crossed out and can't be picked")
        pg.click("#pf-sec-i [data-ten=rent]")
        check(pg.evaluate("ProForma._state().st.tenure") == "rent" and pg.locator("#pf-sec-i [data-lk=prog]").count() == 1, f"{L}: Switch to rent shows the incentives, with their lock")

        # PR 3: the parking tables pick a row with Use
        use = pg.locator("#pf-sec-p .pk__use")
        if use.count():
            before = pg.evaluate("ProForma._state().model().pk.where")
            use.first.click()
            check(pg.evaluate("ProForma._state().model().pk.where") != before or pg.locator("#pf-sec-p tr.is-mine").count() >= 1, f"{L}: Use picks a parking row")
        # PR 3: phones show one answer, the bar; Details opens the full one
        if width == 390:
            check(pg.locator(".pf__sec--ans").is_hidden(), f"{L}: one answer on phones")
            pg.click("[data-details]")
            check(pg.locator(".pf__sec--ans").is_visible() and pg.get_attribute("[data-details]", "aria-expanded") == "true", f"{L}: Details opens the full answer")
            pg.click("[data-details]")
            check(pg.locator(".pf__sec--ans").is_hidden(), f"{L}: and closes it")
        # PR 3: the spreadsheet's boxes are the rows' boxes, and line up
        pg.click("[data-sheet=a]"); pg.wait_for_selector(".pf__ss")
        right = pg.evaluate("[...new Set([...document.querySelectorAll('.pf__sst .pf__ssv .pf__inw')].filter((x) => x.offsetParent).map((x) => Math.round(x.getBoundingClientRect().right)))]")
        check(len(right) == 1 and pg.evaluate("getComputedStyle(document.querySelector('.pf__sst .pf__ssv .pf__inw')).borderRadius") == "4px", f"{L}: the spreadsheet's boxes line up {right}")
        if width == 390:
            check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"{L}: nothing scrolls sideways")
        check(not errs, f"{L}: no errors {errs}")
        pg.close()
    b.close()
print(f"test_atlas_rows: {ok} checks passed")
