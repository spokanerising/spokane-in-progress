"""Interactive Stats (issue #98): hover and tap cards on the bars, the arrow
keys, the Homes | Projects switch (?count=projects), the stage highlighter in
the key, and sorting / show-all on the ranked charts (phases 0-1); the
pipeline flow, density against transit and the middle-housing waffle (phase 2),
at 375, 768 and 1280 wide, light and dark."""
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

    # ---- Hover card on a segment (council districts: the place switch, #110).
    pg.locator("#chart-hood [data-ctl='place'][data-value='district']").click()
    check(pg.locator("#chart-hood .bars__row").count() == len({p["councilDistrict"] for p in P if p.get("councilDistrict") is not None}), "the switch shows the districts")
    check(pg.evaluate("CHARTS.hood.slug") == "by-council-district", "and its download is the district chart")
    seg = pg.locator("#chart-hood .bars__seg").first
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
    pg.locator("#chart-hood [data-ctl='place'][data-value='hood']").click()
    check(pg.locator("#chart-hood .bars__row").count() == 12, "and back to the neighborhoods")

    # The card's numbers match the data (the largest project: one stage).
    seg = pg.locator("#chart-top .bars__seg").first
    seg.scroll_into_view_if_needed(); seg.hover(); pg.wait_for_selector(".chartcard:not([hidden])")
    biggest = max((p for p in P if units(p)), key=lambda p: (units(p), [-ord(c) for c in p["name"]]))
    check(pg.locator(".chartcard__stage").count() == 1, "a one-stage bar names its stage once")
    check(f"{units(biggest):,} home" in pg.locator(".chartcard__n").inner_text(), f"{biggest['name']}: {units(biggest):,} homes on the card")
    pg.mouse.move(5, 5); pg.wait_for_timeout(400)
    check(pg.locator(".chartcard").is_hidden(), "the card goes when the pointer leaves")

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

    # ---- The key: sentence-case stages, and pinned once scrolled past (issue 110).
    check("Under construction" in pg.locator("#legend").inner_text() and "Construction" not in pg.locator("#legend").inner_text(), "stage names in sentence case")
    # Wide screens: the key lives in the contents sidebar, which stays on screen.
    pg.locator("#chart-zone").scroll_into_view_if_needed(); pg.wait_for_timeout(300)
    key = pg.locator(".chartkey")
    check(pg.locator(".toc .chartkey").count() == 1 and key.is_visible() and "is-stuck" not in key.get_attribute("class"), "wide: the key sits in the sidebar while the charts scroll")
    check(pg.locator(".toc li.is-open > a").inner_text().endswith("Location"), "and the sidebar opens the section in view")
    check(pg.locator('.toc a[aria-current]').get_attribute("href") == "#chart-zone", "and marks the chart in view")
    check(pg.locator('.toc a[href="#chart-history"]').is_hidden(), "charts that aren't drawn leave the list")
    # Narrower: it pins to the top, and its top row names the section and opens the contents.
    pg.set_viewport_size({"width": 1000, "height": 900}); pg.wait_for_timeout(300)
    check(pg.locator(".toc .chartkey").count() == 0, "narrower: the key leaves the sidebar")
    pg.evaluate("window.scrollTo(0, 0)"); pg.wait_for_timeout(200)
    pg.locator("#chart-zone").scroll_into_view_if_needed(); pg.mouse.wheel(0, 2); pg.wait_for_timeout(400)
    check("is-stuck" in key.get_attribute("class") and abs(key.bounding_box()["y"]) < 2, "the key pins to the top while the charts scroll")
    check(pg.locator(".chartkey__hint").is_hidden(), "and drops its hint")
    where = pg.locator(".chartkey__where")
    check(where.is_visible() and "3/6" in where.inner_text(), "and names the section")
    where.click(); pg.wait_for_timeout(100)
    check(pg.locator("#toc").is_visible() and where.get_attribute("aria-expanded") == "true", "Contents opens the list")
    pg.locator('#toc a[href="#time"]').click(); pg.wait_for_timeout(300)
    check(pg.locator("#toc").is_hidden(), "and picking a section closes it")
    pg.evaluate("window.scrollTo(0, 0)"); pg.wait_for_timeout(300)
    check("is-stuck" not in key.get_attribute("class"), "and lets go at the top")
    pg.set_viewport_size({"width": 1280, "height": 900}); pg.wait_for_timeout(300)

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
    check(hood.locator("[data-ctl='hood']").count() == 2, "one sort, Largest or A–Z: the page switch picks homes or projects (issue 110)")
    hood.locator("[data-ctl='hood'][data-value='most']").click()
    vals = [int(v.replace(",", "")) for v in hood.locator(".bars__value > b").all_inner_texts()]
    check(vals == sorted(vals, reverse=True), "Largest sorts by homes")
    hood.locator("[data-ctl='hoodAll'][data-value='12']").click()
    by_hood = {}
    for p in P:
        if p.get("neighborhoodCouncil"):
            by_hood[p["neighborhoodCouncil"]] = by_hood.get(p["neighborhoodCouncil"], 0) + units(p)
    lead = sorted(by_hood, key=lambda h: -by_hood[h])[:3]
    check(hood.locator(".chart__title").inner_text().startswith(f"{lead[0]}, {lead[1]} and {lead[2]} hold"), "the headline names the three leaders")
    hood.locator("[data-ctl='hoodAll'][data-value='all']").click()

    top = pg.locator("#chart-top")
    top.locator("[data-ctl='top'][data-value='25']").click()
    n_big = min(25, len([p for p in P if units(p) > 0]))
    check(top.locator(".bars__row").count() == n_big, "top 25 shows 25 projects")
    check(top.locator(".chart__title").inner_text().startswith("The 25 largest"), "and says so")

    zone = pg.locator("#chart-zone")
    groups = {p.get("zoneGroup") or "Other" for p in P if p.get("zoneBase")}
    check(zone.locator(".bars__row").count() == len(groups) and zone.locator(".bars__group").count() == 0, "zoning opens on one bar per zone family")
    zone.locator("[data-ctl='zone'][data-value='size']").click()
    check(zone.locator(".bars__row").count() == len({p["zoneBase"] for p in P if p.get("zoneBase")}), "Every zone lists the codes")
    check(zone.locator(".bars__group").count() == 0, "the size order drops the zone-family headings")
    vals = [int(v.replace(",", "")) for v in zone.locator(".bars__value > b").all_inner_texts()]
    check(vals == sorted(vals, reverse=True), "zones run largest first")

    # Wildfire (issue 110): DNR's hazard tiers only, all five in order, the empty ones too.
    fire = pg.locator("#chart-wildfire")
    check(fire.locator(".bars__label").all_inner_texts() == ["Very low", "Low", "Moderate", "High", "Very high"], "five hazard tiers, very low to very high")
    risky = sum(units(p) for p in P if (p.get("fireHazard") or 0) >= 2)
    check(("None of the homes" in fire.locator(".chart__title").inner_text()) == (risky == 0), "the title gives the finding")
    check("interface" not in fire.inner_text().lower(), "the wildland-urban interface part is gone")

    # Downloads follow the sort.
    with pg.expect_download() as dl:
        pg.evaluate("downloadChart('hood', 'csv', document.querySelector('#chart-hood .iconbtn'))")
    rows = open(dl.value.path()).read().strip().splitlines()
    check(len(rows) - 1 == n_hoods, "the CSV has every neighborhood shown")

    # ---- Homes | Projects.
    pg.locator("[data-count='projects']").click()
    check("count=projects" in pg.url, "the address remembers the switch")
    check(pg.locator("[data-count='projects']").get_attribute("aria-pressed") == "true", "Projects is pressed")
    check("of the projects" in pg.locator("#chart-type .chart__title").inner_text(), "titles count projects")
    check("projects in the permit pipeline" in pg.locator("#stats").inner_text(), "so do the stat tiles")
    check("Bars count projects" in pg.locator("#charts-intro").inner_text(), "and the intro")
    pg.locator("#chart-hood [data-ctl='place'][data-value='district']").click()
    dvals = [int(v.replace(",", "")) for v in pg.locator("#chart-hood .bars__value > b").all_inner_texts()]
    by_d = {}
    for p in P:
        if p.get("councilDistrict") is not None:
            by_d[p["councilDistrict"]] = by_d.get(p["councilDistrict"], 0) + 1
    check(dvals == [by_d[k] for k in sorted(by_d)], "district bars count projects")
    check("home" in pg.locator("#chart-hood .bars__n").first.inner_text(), "the side column gives homes instead")
    check("homes" in pg.locator("#chart-top .chart__title").inner_text(), "the largest-projects chart still counts homes")
    check(pg.evaluate("chartSvg('hood')").count("Bars count projects") == 1, "the downloaded chart says it counts projects")
    check(pg.evaluate("chartSvg('top')").count("Bars count projects") == 0, "but not the homes-only chart")
    pg.locator("#chart-hood").screenshot(path=f"{SHOTS}/98-projects-district.png")
    pg.locator("#chart-hood [data-ctl='place'][data-value='hood']").click()
    check(pg.locator("#chart-hood .bars__row").count() == n_hoods, "the sort survives the switch")
    counts = [int(v.replace(",", "")) for v in pg.locator("#chart-hood .bars__value > b").all_inner_texts()]
    check(counts == sorted(counts, reverse=True), "in Projects, Largest sorts by projects")

    pg.goto(f"{SITE}/stats.html?count=projects")
    pg.wait_for_selector("#chart-quarter .chart__tools")
    check(pg.locator("[data-count='projects']").get_attribute("aria-pressed") == "true", "a ?count=projects link opens in projects")
    pg.locator("[data-count='homes']").click()
    check("count=" not in pg.url, "Homes clears it from the address")
    check(not errors, f"no page errors: {errors}")

    # ==== Phase 2: three new charts ==========================================
    pg.goto(f"{SITE}/stats.html"); pg.wait_for_selector("#chart-quarter .chart__tools")
    pg.add_style_tag(content=NO_SMOOTH)
    FLOW = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete"]
    stage_i = {s["name"]: i for i, s in enumerate(data["stages"])}
    in_flow = [p for p in P if p["status"] in FLOW]
    homes_at = {st: sum(units(p) for p in in_flow if p["status"] == st) for st in FLOW}
    projects_at = {st: sum(1 for p in in_flow if p["status"] == st) for st in FLOW}

    # ---- B. Pipeline flow: opens the Pipeline section, pieces as wide as homes.
    check(pg.evaluate("document.querySelector('#pipeline figure.chart').id") == "chart-flow", "the flow opens the Pipeline section")
    grow = pg.eval_on_selector_all("#chart-flow .flow__seg", "els => els.map(e => [+e.dataset.s, +e.style.flexGrow])")
    check(grow == [[stage_i[st], homes_at[st]] for st in FLOW if homes_at[st]], f"one piece per stage, in order, sized by homes: {grow}")
    shares = [int(t.rstrip("%")) for t in pg.locator("#chart-flow .flow__group b").all_inner_texts()]
    check(len(shares) == 3 and 99 <= sum(shares) <= 101, f"three brackets that add up: {shares}")
    built = homes_at["Under Construction"] + homes_at["Complete"]
    ratio = round((sum(homes_at.values()) - built) / built, 1)
    flow_title = pg.locator("#chart-flow .chart__title").inner_text()
    check(f"{ratio:g} more" in flow_title, f"the title gives the paper-to-built ratio ({ratio:g}): {flow_title}")
    check(pg.locator("#chart-flow .visually-hidden table tbody tr").count() == len(grow), "a screen-reader row per stage")
    seg = pg.locator("#chart-flow .flow__seg").nth(1)
    seg.scroll_into_view_if_needed(); seg.hover(); pg.wait_for_selector(".chartcard:not([hidden])")
    st = FLOW[1]
    check(pg.locator(".chartcard__head").inner_text().strip() == st, "the card is headed by the stage")
    check(f"{homes_at[st]:,} home" in pg.locator(".chartcard__n").inner_text(), f"{st}: {homes_at[st]:,} homes")
    check("of the homes shown" in pg.locator(".chartcard__n").inner_text(), "and its share of the bar")
    check(pg.locator(".chartcard__more").get_attribute("href") == "./?stage=applied", "See these on the map: that stage")
    check(not overlaps(card_box(pg), seg.bounding_box()), "the card doesn't cover the piece")
    check(pg.locator("#chart-flow .flow__seg.is-on").count() == 1 and pg.locator("#chart-flow.has-on, #chart-flow .has-on").count() == 1, "the piece is picked out")
    pg.mouse.move(5, 5); pg.wait_for_timeout(400)

    # ---- C. Density against transit.
    dense = [p for p in pg.evaluate("fetch('projects.json').then(r => r.json()).then(d => d.projects)")
             if (p.get("homesPerAcre") or 0) > 0 and p.get("transitMiles") is not None]
    check(pg.locator("#chart-scatter .scatter__dot").count() == len(dense), f"one dot per project with both ({len(dense)})")
    check(f"({len(dense)} of" in pg.locator("#chart-scatter .source").inner_text(), "the note gives the coverage")
    placed = [p for p in P if p.get("transitMiles") is not None]
    near = round(100 * sum(units(p) for p in placed if p["transitMiles"] <= 0.5) / sum(units(p) for p in placed))
    check(f"{near}% of the homes are within half a mile" in pg.locator("#chart-scatter .chart__dek").inner_text(), "the dek gives the transit share (#110)")
    check(f"{near}% of the homes" in pg.evaluate("chartSvg('scatter')"), "and so does the image")
    xmax = max(1, -(-max(p["transitMiles"] for p in dense) * 2 // 1) / 2)
    far = max(dense, key=lambda p: p["transitMiles"])
    left = float(pg.locator(f"#chart-scatter .scatter__dot[data-id='{far['id']}']").evaluate("e => e.style.left").rstrip("%"))
    check(abs(left - 100 * far["transitMiles"] / xmax) < 0.05, f"dots sit at their distance ({left})")
    half = pg.locator("#chart-scatter .scatter__ref").nth(1)
    check(half.inner_text().strip() == "½ mi" and abs(float(half.evaluate("e => e.style.left").rstrip("%")) - 50 / xmax) < 0.05, "the ½-mile line is marked")
    sizes = pg.eval_on_selector_all("#chart-scatter .scatter__dot", "els => els.map(e => parseFloat(e.style.width))")
    check(sizes == sorted(sizes, reverse=True), "big dots are drawn first, so small ones stay on top")
    check(pg.locator("#chart-scatter .visually-hidden table tbody tr").count() == len(dense), "a screen-reader row per dot")
    dot = pg.locator(f"#chart-scatter .scatter__dot[data-id='{far['id']}']")
    dot.scroll_into_view_if_needed(); dot.hover(); pg.wait_for_selector(".chartcard:not([hidden])")
    text = pg.locator(".chartcard").inner_text()
    check(far["name"] in text and "homes per acre" in text and "frequent bus stop" in text, f"the dot's card: {text!r}")
    check(pg.locator(".chartcard__more").get_attribute("href") == f"p/{far['id']}/", "it links to the project page")
    pg.mouse.move(5, 5); pg.wait_for_timeout(400)
    sc = pg.locator("#chart-scatter .scatter")
    check(sc.get_attribute("tabindex") == "0" and sc.get_attribute("role") == "group", "the scatter is one tab stop")
    sc.focus(); pg.keyboard.press("ArrowRight"); pg.wait_for_selector(".chartcard:not([hidden])")
    nearest = min(dense, key=lambda p: (p["transitMiles"], p["homesPerAcre"]))
    check(nearest["name"] in pg.locator(".chartcard").inner_text(), "the arrows start at the dot nearest transit")
    pg.keyboard.press("ArrowRight")
    check(nearest["name"] not in pg.locator(".chartcard").inner_text(), "and step outward")
    pg.keyboard.press("Home")
    check(nearest["name"] in pg.locator(".chartcard").inner_text(), "Home goes back to the first")
    pg.keyboard.press("Enter"); pg.wait_for_url(f"**/p/{nearest['id']}/")
    check(True, "Enter opens the project page")
    pg.goto(f"{SITE}/stats.html"); pg.wait_for_selector("#chart-quarter .chart__tools")
    pg.add_style_tag(content=NO_SMOOTH)

    # ---- D. The waffle: a square per 10 homes, middle housing beside the rest.
    counted = [p for p in P if units(p)]
    mid_h = sum(units(p) for p in counted if p.get("middleHousing"))
    oth_h = sum(units(p) for p in counted if not p.get("middleHousing"))
    panels = pg.locator("#chart-middle .waffle__panel")
    check(panels.count() == 2, "two panels")
    check(panels.nth(0).locator(".waffle__cell").count() == round(mid_h / 10), f"middle housing: {round(mid_h / 10)} squares")
    check(panels.nth(1).locator(".waffle__cell").count() == round(oth_h / 10), f"other housing: {round(oth_h / 10)} squares")
    stages_in = pg.eval_on_selector_all("#chart-middle .waffle__panel:first-child .waffle__cell", "els => els.map(e => +e.dataset.s)")
    check(stages_in == sorted(stages_in), "squares run from proposed to built")
    check(pg.locator("#chart-middle .waffle__scale").inner_text().strip() == "Each square is 10 homes", "the scale is spelled out")
    check(pg.locator("#chart-middle .share").count() == 0, "the old share bars are gone")
    cell = panels.nth(1).locator(".waffle__cell").nth(30)
    cell.scroll_into_view_if_needed(); cell.hover(); pg.wait_for_selector(".chartcard:not([hidden])")
    s_cell = data["stages"][int(cell.get_attribute("data-s"))]["name"]
    block = panels.nth(1).locator(f".waffle__cell[data-s='{cell.get_attribute('data-s')}']")
    check(pg.locator("#chart-middle .waffle__cell.is-on").count() == block.count(), "the whole block lights up")
    text = pg.locator(".chartcard").inner_text()
    want = sum(units(p) for p in counted if not p.get("middleHousing") and p["status"] == s_cell)
    s_label = "Under exploration" if s_cell == "Pre-Application" else s_cell   # issue 194
    check("Other housing" in text and s_label.lower() in text.lower() and f"{want:,} home" in text and "other housing’s homes" in text, f"the block's card: {text!r}")
    check("type=apartments" in pg.locator(".chartcard__more").get_attribute("href"), "its map link filters to other housing")
    boxes = [block.nth(i).bounding_box() for i in range(block.count())]
    check(not any(overlaps(card_box(pg), bx) for bx in boxes), "the card covers none of the block")
    pg.mouse.move(5, 5); pg.wait_for_timeout(400)
    wf = pg.locator("#chart-middle .waffle")
    wf.focus(); pg.keyboard.press("ArrowRight"); pg.wait_for_selector(".chartcard:not([hidden])")
    first_head = pg.locator(".chartcard").inner_text()
    check("Middle housing" in first_head, "the keyboard starts with middle housing's first block")
    pg.keyboard.press("End")
    check("Other housing" in pg.locator(".chartcard").inner_text(), "End goes to the last block")
    pg.keyboard.press("Escape")
    check(pg.locator(".chartcard").is_hidden() and pg.evaluate("document.activeElement.matches('#chart-middle .waffle')"), "Escape closes, focus stays")
    check(pg.locator("#chart-middle .visually-hidden table tbody tr").count() >= 4, "the waffle's numbers in a table")

    # ---- The key's highlighter reaches the new charts.
    btn = pg.locator(".legend__btn[data-s='3']")
    btn.click()
    for sel in ("#chart-flow .flow__seg", "#chart-scatter .scatter__dot", "#chart-middle .waffle__cell"):
        lit = pg.eval_on_selector_all(f"{sel}:not(.is-dim)", "els => [...new Set(els.map(e => e.dataset.s))]")
        check(lit == ["3"], f"{sel}: only under construction stays lit ({lit})")
    btn.click()

    # ---- Homes | Projects reaches them too.
    pg.locator("[data-count='projects']").click()
    grow = pg.eval_on_selector_all("#chart-flow .flow__seg", "els => els.map(e => +e.style.flexGrow)")
    check(grow == [projects_at[st] for st in FLOW if projects_at[st]], f"the flow counts projects: {grow}")
    check("every project being built" in pg.locator("#chart-flow .chart__title").inner_text().lower(), "and says so in the title")
    check("Widths count projects" in pg.evaluate("chartSvg('flow')"), "the flow image says what it counts")
    check(pg.locator("#chart-middle .waffle__cell").count() == len(counted), "a square per project")
    check(pg.locator("#chart-middle .waffle__scale").inner_text().strip() == "Each square is one project", "and the scale says so")
    check("Squares count projects" in pg.evaluate("chartSvg('middle')"), "so does the image")
    check(pg.locator("#chart-scatter .scatter__dot").count() == len(dense), "the scatter is projects either way")
    pg.locator("[data-count='homes']").click()
    check(not errors, f"phase 2: no page errors: {errors}")
    b.close()

    # ---- Phase 2 at three widths, light and dark: nothing spills.
    b = pw.chromium.launch()
    for w, h in ((375, 812), (768, 1024), (1280, 900)):
        for scheme in ("light", "dark"):
            ctx = b.new_context(viewport={"width": w, "height": h}, color_scheme=scheme, has_touch=w < 800, is_mobile=w < 500)
            pg = ctx.new_page(); errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            wire(pg, site); pg.goto(f"{SITE}/stats.html")
            pg.wait_for_selector("#chart-quarter .chart__tools")
            pg.add_style_tag(content=NO_SMOOTH)
            tag = f"{w}/{scheme}"
            check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{tag}: no sideways scroll")
            for cid in ("flow", "scatter", "middle"):
                spill = pg.evaluate(f"""() => {{ const f = document.getElementById('chart-{cid}').getBoundingClientRect();
                  return [...document.querySelectorAll('#chart-{cid} .flow__group, #chart-{cid} .flow__seg, #chart-{cid} .scatter__plot, #chart-{cid} .scatter__key span, #chart-{cid} .waffle__panel, #chart-{cid} .scatter__tick')]
                    .filter(e => {{ const r = e.getBoundingClientRect(); return r.left < f.left - 12 || r.right > f.right + 12 || r.right > innerWidth; }})
                    .map(e => e.className); }}""")
                check(not spill, f"{tag}: {cid} stays inside its figure: {spill}")
                pg.locator(f"#chart-{cid}").screenshot(path=f"{SHOTS}/98p2-{cid}-{w}-{scheme}.png")
            cells = pg.eval_on_selector_all("#chart-middle .waffle__cell", "els => [...new Set(els.map(e => Math.round(e.getBoundingClientRect().width)))]")
            check(len(cells) == 1 and cells[0] >= 10, f"{tag}: square squares, big enough to tap ({cells})")
            if w < 800:
                cell = pg.locator("#chart-middle .waffle__cell").first
                cell.scroll_into_view_if_needed(); cell.tap()
                pg.wait_for_selector(".chartcard.is-pinned:not([hidden])")
                check("Middle housing" in pg.locator(".chartcard").inner_text(), f"{tag}: a tap pins the block's card")
                cell.tap()
                check(pg.locator(".chartcard").is_hidden(), f"{tag}: a second tap closes it")
                dot = pg.locator("#chart-scatter .scatter__dot").last
                dot.scroll_into_view_if_needed(); dot.tap()
                pg.wait_for_selector(".chartcard.is-pinned:not([hidden])")
                check(pg.locator(".chartcard__more").count() == 1, f"{tag}: a tapped dot's card links to its project")
                pg.locator("h1").tap()
            check(not errors, f"{tag}: no page errors: {errors}")
            ctx.close()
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
        seg = pg.locator("#chart-type .bars__seg").first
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
