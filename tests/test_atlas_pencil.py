"""Make it pencil and locks (issue 396, PR 5). On 817 S Perry St, townhomes for sale, at 1280 and 390 px:
- below target, the answer lists what would make it pencil, one number at a time; Try sets that number and the
  design then meets the target (to the tenth of a point), and the answer bar says what changed, with Undo;
- a row's Make it pencil opens a box with the value it needs; Use it does the same; Cancel closes it;
- a locked number is never offered: the list says it's locked, with Unlock, and the row has no Make it pencil;
- locked numbers stay put when the building type changes, and Find what pencils holds them and the locked design
  choices (type, size, floors, incentives) in every design it tries;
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

S = "ProForma._state()"
M = f"{S}.model()"
q = recs["b2318"]["ring"][0]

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
        m0 = pg.evaluate(f"[{M}.margin, {M}.a.margin]")
        check(m0[0] < m0[1], f"{L}: townhomes for sale start below target {m0}")
        if width == 390:   # on phones the full answer opens from the bar (issue 409, PR 3)
            check(pg.locator(".pf__pens").is_hidden(), f"{L}: one answer on phones: the bar")
            pg.click("[data-details]")
        items = pg.locator(".pf__pens li")
        check(1 <= items.count() <= 3, f"{L}: the answer lists up to three ways to make it pencil")
        tries = pg.locator(".pf__pens [data-pen-try]")
        check(tries.count() >= 1, f"{L}: at least one can be tried")
        k = tries.first.get_attribute("data-pen-try")
        tries.first.click()
        m1 = pg.evaluate(f"[{M}.margin, {M}.a.margin]")
        check(m1[0] >= m1[1] - 0.001 and m1[0] < m1[1] + 0.01, f"{L}: Try {k} just meets the target {m1}")
        check("Undo" in pg.inner_text(".pf__bar") and pg.locator(".pf__pens").count() == 0, f"{L}: the bar shows the change; the list goes once it pencils")
        pg.click("[data-undo-step]")
        check(abs(pg.evaluate(f"{M}.margin") - m0[0]) < 1e-9, f"{L}: Undo puts it back")

        # a row's Make it pencil: building cost
        pg.evaluate("document.querySelectorAll('details[data-sec]').forEach((d) => { d.open = true })")
        pg.click("[data-pen=cost]")
        check(pg.locator(".pf__pen").count() == 1 and "a sq. ft." in pg.inner_text(".pf__pen"), f"{L}: building cost's box opens with a figure a sq. ft.")
        pg.click("[data-pen-x]")
        check(pg.locator(".pf__pen").count() == 0, f"{L}: Cancel closes it")
        sf0 = pg.evaluate(f"{S}.model().build.total / {S}.model().build.gfa")
        pg.click("[data-pen=cost]")
        pg.click("[data-pen-use=cost]")
        m2 = pg.evaluate(f"[{M}.margin, {M}.a.margin, {M}.build.total / {M}.build.gfa]")
        check(m2[0] >= m2[1] - 0.001 and m2[2] < sf0, f"{L}: Use it lowers building cost until it meets the target {m2} from {sf0}")
        pg.click("[data-undo-step]")

        # lock building cost and the sale price
        pg.click(".pf__nr[data-row=cost] [data-lk=cost]")
        pg.click(".pf__nr[data-row=saleHome] [data-lk=price]")
        check(pg.locator("[data-pen=cost]").count() == 0 and pg.locator("[data-pen-try=cost]").count() == 0, f"{L}: a locked building cost is never offered")
        held = pg.locator(".pf__pens li.is-held")
        check(held.count() >= 1 and "locked" in held.first.inner_text() and held.first.locator("[data-lk]").count() == 1, f"{L}: the list says what's locked, with Unlock")
        sf = round(pg.evaluate(f"{M}.build.total / {M}.build.gfa"))
        price = pg.evaluate(f"{M}.a.saleHome")
        pg.click(".pf__chip[data-type=walk]")
        pg.click("[data-ten=sell]")
        got = pg.evaluate(f"[{M}.build.total / {M}.build.gfa, {M}.a.saleHome]")
        check(abs(got[0] - sf) < 1 and abs(got[1] - price) < 1, f"{L}: locked numbers stay put on a new type {got} vs {sf}, {price}")

        # design locks hold in Find what pencils
        pg.click(".pf__nr[data-row=floors] [data-lk=floors]")
        pg.click("[data-lk=type]")
        fl, ty = pg.evaluate(f"[{S}.st.floors, {S}.st.type]")
        pg.click(".pf__tabs [data-tab=f]")
        pg.wait_for_selector(".pf__held")
        r = pg.evaluate(f"(() => {{ const r = {S}.found(); return [r.best.id, r.best.floors, r.best.scenario.ov.cost != null, r.best.scenario.ov.saleHome] }})()")
        check(r[0] == ty and r[1] == fl and r[2], f"{L}: Find holds the locked type, floors and building cost {r}")
        check("Also locked" in pg.inner_text(".pf__held"), f"{L}: Find says what else is locked")
        if width == 390:
            check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"{L}: nothing scrolls sideways")
        check(not errs, f"{L}: no errors {errs}")
        pg.close()
    b.close()
print(f"test_atlas_pencil: {ok} checks passed")
