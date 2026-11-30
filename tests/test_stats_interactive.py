"""Interactive Stats (issue #98, phases 0-1): hover and tap cards on the bars,
the arrow keys, the Homes | Projects switch (?count=projects), the stage
highlighter in the key, and sorting / show-all on the ranked charts."""
import os, sys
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
units = lambda p: p["units"] if (p.get("units") or 0) > 0 else 0
NO_SMOOTH = "html { scroll-behavior: auto !important; }"

def card_box(pg):
    return pg.locator(".chartcard").bounding_box()

def overlaps(a, b):
    return not (a["x"] + a["width"] <= b["x"] or b["x"] + b["width"] <= a["x"] or
                a["y"] + a["height"] <= b["y"] or b["y"] + b["height"] <= a["y"])

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
    pg = ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site); pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-quarter .chart__tools")
    pg.add_style_tag(content=NO_SMOOTH)

    # ---- Defaults: the page reads as before.
    check(pg.locator("[data-count='homes']").get_attribute("aria-pressed") == "true", "Homes is on at load")
    check("homes" in pg.locator("#chart-type .chart__title").inner_text().lower(), "type chart counts homes by default")
    check(pg.locator(".chartcard").is_hidden(), "no card at load")
    check(pg.locator("#chart-hood .bars__row").count() == 12, "top 12 neighborhoods by default")

    # ---- Hover card on a segment.
    seg = pg.locator("#chart-district .bars__seg").first
    seg.scroll_into_view_if_needed()
    seg.hover()
    pg.wait_for_selector(".chartcard:not([hidden])")
    text = pg.locator(".chartcard").inner_text()
    check("District" in text and "home" in text and "project" in text, f"the card names the bar and its counts: {text!r}")
    check(not overlaps(card_box(pg), seg.bounding_box()), "the card doesn't cover the segment it describes")
    more = pg.locator(".chartcard__more")
    if more.count():
        href = more.get_attribute("href")
        check(href.startswith("./?") and "district=" in href and "stage=" in href or href.startswith("p/"),
              f"the card links to the map, filtered to the bar and stage (or to the one project): {href}")
    # The pointer can move onto the card (WCAG 1.4.13) and it stays.
    box = card_box(pg)
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] - 4, steps=4)
    pg.wait_for_timeout(400)
    check(pg.locator(".chartcard").is_visible(), "the card stays while the pointer is on it")
    pg.keyboard.press("Escape")
    check(pg.locator(".chartcard").is_hidden(), "Escape closes the card")
    pg.mouse.move(5, 5)

    # The card's numbers match the data.
    seg = pg.locator("#chart-stage .bars__seg").first
    seg.hover(); pg.wait_for_selector(".chartcard:not([hidden])")
    stage = data["stages"][int(seg.get_attribute("data-s"))]["name"]
    check(pg.locator(".chartcard__stage").count() == 1, "a one-stage bar names its stage once")
    in_stage = [p for p in P if p["status"] == stage]
    homes = sum(units(p) for p in in_stage)
    check(f"{homes:,} home" in pg.locator(".chartcard__n").inner_text(), f"{stage}: {homes:,} homes on the card")
    pg.mouse.move(5, 5); pg.wait_for_timeout(400)
    check(pg.locator(".chartcard").is_hidden(), "the card goes when the pointer leaves")

    # Density dots get a card too.
    dot = pg.locator("#chart-density .strip__dot").first
    if dot.count():
        dot.scroll_into_view_if_needed(); dot.hover()
        pg.wait_for_selector(".chartcard:not([hidden])")
        check("homes per acre" in pg.locator(".chartcard").inner_text(), "a density dot's card gives homes per acre")
        check(dot.get_attribute("title") is None, "no native tooltip doubling up")
        pg.mouse.move(5, 5); pg.wait_for_timeout(400)

    # ---- Keyboard: one tab stop per chart, arrows step through it.
    bars = pg.locator("#chart-type .bars")
    check(bars.get_attribute("tabindex") == "0", "each bar chart is one tab stop")
    bars.focus()
    pg.keyboard.press("ArrowDown")
    pg.wait_for_selector(".chartcard:not([hidden])")
    first = pg.locator(".bars__seg.is-on")
    check(first.count() == 1, "the arrow key marks one segment")
    r0 = first.get_attribute("data-row")
    pg.keyboard.press("ArrowDown")
    check(pg.locator(".bars__seg.is-on").get_attribute("data-row") != r0, "down moves to the next bar")
    check(pg.locator(".chartcard").get_attribute("aria-live") == "polite", "keyboard cards are read aloud")
    pg.keyboard.press("Escape")
    check(pg.locator(".chartcard").is_hidden(), "Escape closes it from the keyboard")
    check(pg.evaluate("document.activeElement.matches('#chart-type .bars')"), "focus stays on the chart")
    pg.keyboard.press("Tab")
    check(pg.locator(".chartcard").is_hidden(), "tabbing away leaves no card behind")

    # ---- Stage highlighter.
    btns = pg.locator(".legend__btn")
    check(btns.count() >= 3, "the key's stages are buttons")
    btns.nth(1).click()
    s1 = btns.nth(1).get_attribute("data-s")
    check(btns.nth(1).get_attribute("aria-pressed") == "true", "the picked stage is pressed")
    dim = pg.eval_on_selector_all(".bars__seg", "els => els.filter(e => e.classList.contains('is-dim')).map(e => e.dataset.s)")
    lit = pg.eval_on_selector_all(".bars__seg:not(.is-dim)", "els => [...new Set(els.map(e => e.dataset.s))]")
    check(dim and s1 not in dim and lit == [s1], "every other stage fades on every chart")
    pg.mouse.move(5, 5)
    btns.nth(1).click()
    check(pg.locator(".bars__seg.is-dim").count() == 0, "a second click clears it")

    # ---- Sorting and show all.
    hood = pg.locator("#chart-hood")
    hood.locator("[data-ctl='hood'][data-value='az']").click()
    labels = hood.locator(".bars__label").all_inner_texts()
    check(labels == sorted(labels, key=str.lower), "A–Z sorts the neighborhoods by name")
    check(pg.evaluate("document.activeElement.dataset.value") == "az", "focus stays on the button pressed")
    hood.locator("[data-ctl='hoodAll'][data-value='all']").click()
    n_hoods = len({p.get("neighborhoodCouncil") for p in P if p.get("neighborhoodCouncil")})
    check(hood.locator(".bars__row").count() == n_hoods, f"show all lists all {n_hoods} neighborhood councils")
    check(f"All {n_hoods}" in hood.locator(".chart__title").inner_text(), "the title says so")
    hood.locator("[data-ctl='hood'][data-value='projects']").click()
    counts = [int(t.split()[0].replace(",", "")) for t in hood.locator(".bars__n").all_inner_texts()]
    check(counts == sorted(counts, reverse=True), "Most projects sorts by projects")

    top = pg.locator("#chart-top")
    top.locator("[data-ctl='top'][data-value='25']").click()
    n_big = min(25, len([p for p in P if units(p) > 0]))
    check(top.locator(".bars__row").count() == n_big, "top 25 shows 25 projects")
    check(top.locator(".chart__title").inner_text().startswith(f"The 25 largest"), "and says so")

    zone = pg.locator("#chart-zone")
    zone.locator("[data-ctl='zone'][data-value='size']").click()
    check(zone.locator(".bars__group").count() == 0, "the size order drops the zone-family headings")
    vals = [int(v.replace(",", "")) for v in zone.locator(".bars__value > b").all_inner_texts()]
    check(vals == sorted(vals, reverse=True), "zones run largest first")

    # Downloads follow the sort.
    with pg.expect_download() as dl:
        pg.evaluate("downloadChart('hood', 'csv', document.querySelector('#chart-hood .iconbtn'))")
    rows = open(dl.value.path()).read().strip().splitlines()
    check(len(rows) - 1 == n_hoods, "the CSV has every neighborhood shown")

    # ---- Homes | Projects.
    pg.locator("[data-count='projects']").click()
    check("count=projects" in pg.url, "the address remembers the switch")
    check(pg.locator("[data-count='projects']").get_attribute("aria-pressed") == "true", "Projects is pressed")
    check(pg.locator("#chart-type .chart__title").inner_text().startswith("Projects"), "titles count projects")
    check("projects in the permit pipeline" in pg.locator("#stats").inner_text(), "so do the stat tiles")
    check("housing projects this map tracks" in pg.locator("#charts-intro").inner_text(), "and the intro")
    dvals = [int(v.replace(",", "")) for v in pg.locator("#chart-district .bars__value > b").all_inner_texts()]
    by_d = {}
    for p in P:
        if p.get("councilDistrict") is not None:
            by_d[p["councilDistrict"]] = by_d.get(p["councilDistrict"], 0) + 1
    check(dvals == [by_d[k] for k in sorted(by_d)], "district bars count projects")
    check("home" in pg.locator("#chart-district .bars__n").first.inner_text(), "the side column gives homes instead")
    check("homes" in pg.locator("#chart-top .chart__title").inner_text(), "the largest-projects chart still counts homes")
    check(pg.evaluate("chartSvg('district')").count("Bars count projects") == 1, "the downloaded chart says it counts projects")
    check(pg.evaluate("chartSvg('top')").count("Bars count projects") == 0, "but not the homes-only chart")
    check(pg.locator("#chart-hood .bars__row").count() == n_hoods, "the sort survives the switch")
    pg.locator("#chart-district").screenshot(path=f"{SHOTS}/98-projects-district.png")

    pg.goto(f"{SITE}/stats.html?count=projects")
    pg.wait_for_selector("#chart-quarter .chart__tools")
    check(pg.locator("[data-count='projects']").get_attribute("aria-pressed") == "true", "a ?count=projects link opens in projects")
    pg.locator("[data-count='homes']").click()
    check("count=" not in pg.url, "Homes clears it from the address")
    check(not errors, f"no page errors: {errors}")
    b.close()

    # ---- Phones: tap to pin a sheet above the tab bar; nothing spills sideways.
    b = pw.chromium.launch()
    for scheme in ("light", "dark"):
        ctx = b.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, device_scale_factor=2, color_scheme=scheme)
        pg = ctx.new_page(); errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site); pg.goto(f"{SITE}/stats.html")
        pg.wait_for_selector("#chart-quarter .chart__tools")
        pg.add_style_tag(content=NO_SMOOTH)
        check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{scheme}: no sideways scroll")
        seg = pg.locator("#chart-district .bars__seg").first
        seg.scroll_into_view_if_needed(); seg.tap()
        pg.wait_for_selector(".chartcard.is-sheet:not([hidden])")
        box = card_box(pg)
        tab = pg.locator(".tabbar").bounding_box()
        check(box["x"] >= 0 and box["x"] + box["width"] <= 390, f"{scheme}: the sheet fits the screen")
        check(not tab or box["y"] + box["height"] <= tab["y"] + 1, f"{scheme}: the sheet sits above the tab bar")
        close = pg.locator(".chartcard__close").bounding_box()
        check(close["width"] >= 24 and close["height"] >= 24, f"{scheme}: Close is a full-size target")
        pg.screenshot(path=f"{SHOTS}/98-phone-sheet-{scheme}.png")
        pg.locator(".chartcard__close").tap()
        check(pg.locator(".chartcard").is_hidden(), f"{scheme}: Close closes it")
        seg.tap(); pg.wait_for_selector(".chartcard:not([hidden])")
        pg.locator("h1").tap()
        check(pg.locator(".chartcard").is_hidden(), f"{scheme}: a tap elsewhere closes it")
        sw = pg.locator(".countswitch").bounding_box()
        check(sw["height"] >= 24, f"{scheme}: the switch is a full-size target")
        check(not errors, f"{scheme}: no page errors: {errors}")
        ctx.close()
    b.close()

print(f"{ok} checks passed")
