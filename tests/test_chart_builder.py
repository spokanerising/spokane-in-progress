"""Build your own chart (charts/, issue 217, phase 1).

The page draws the engine's numbers (chartdata.js) as the chart; every
setting and the edited text go in the address, and the address brings the
chart back exactly; greyed-out chart types say why; filters, medians and the
locked lines; downloads (PNG, SVG, CSV) carry what they must; Stats links in;
no overflow on a phone; no script errors, light or dark."""
import csv, io, os, re, sys, urllib.parse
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
URL = f"{SITE}/charts/"
READY = "#plot svg, #plot table, .builder__blocked"

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900}, accept_downloads=True)
    errors = []
    # The browser's own note when a test navigates mid-crossfade (issue 234's
    # page transitions): not the site's code, and harmless to a reader.
    pg.on("pageerror", lambda e: None if "Transition was aborted" in str(e) else errors.append(str(e)))
    wire(pg, site)

    def go(q=""):
        pg.goto(URL + q)
        pg.wait_for_selector(READY)
    S = lambda: pg.evaluate("ChartBuilder.state()")
    R = lambda: pg.evaluate("ChartBuilder.result()")
    params = lambda: urllib.parse.parse_qs(urllib.parse.urlparse(pg.url).query)

    # 1. The default chart: neighborhood × stage, stacked, top 10, the engine's numbers.
    go()
    check(pg.evaluate("ChartBuilder.type()") == "stacked", "opens on stacked bars")
    hed, top = pg.locator("#hed").inner_text(), max((r for r in R()["rows"] if not r["unknown"]), key=lambda r: r["value"])
    pct = round(100 * top["value"] / R()["total"]["value"])
    check(hed == f"{top['label']} leads, with {pct}% of the homes", f"the headline states the finding (house style): {hed}")
    check(pg.locator("#sub").inner_text().startswith("Homes by neighborhood and stage · Top 10 of"), "the subtitle says what's measured")
    res = R()
    check(len([r for r in res["rows"] if not r["unknown"]]) == 10, "ten neighborhoods")
    labels = pg.evaluate("[...document.querySelectorAll('#plot svg text')].map((t) => t.textContent)")
    for r in res["rows"]:
        check(any(t.startswith(f"{r['value']:,}") for t in labels), f"{r['label']}: its total {r['value']} is drawn")
    segs = pg.locator("#plot svg rect").count()
    want_segs = sum(1 for r in res["rows"] for c in r["cells"] if c["value"])
    check(segs == want_segs, f"one segment per stage with homes ({segs} vs {want_segs})")
    check(pg.locator("#legend li").count() == len(res["cols"]), "a key entry per stage")
    check(pg.locator("#plot .visually-hidden table tbody tr").count() == len(res["rows"]), "screen-reader table has every row")
    locked = pg.locator("#locked").inner_text()
    check("Source: City of Spokane permit records" in locked and "CC BY 4.0" in locked, "source line locked under the chart")
    if res["notes"]["noValue"]:
        check(f"{res['notes']['noValue']} project" in locked, "projects with no unit count noted")
    check(pg.locator("#locked[contenteditable]").count() == 0, "the locked lines can't be edited")
    check(pg.url == URL, "defaults leave the address clean")
    check(pg.locator("#median-wrap").is_hidden() and pg.locator("#filter-panel").is_hidden(), "median picker and filter panel hidden")

    # 2. Settings go in the address and come back from it.
    pg.select_option("#by", "district")
    pg.wait_for_function("ChartBuilder.state().by === 'district'")
    check(params().get("by") == ["district"], "by= in the address")
    check(re.fullmatch(r"District \d leads, with \d+% of the homes", pg.locator("#hed").inner_text()), f"headline follows: {pg.locator('#hed').inner_text()}")
    check(pg.locator("#sub").inner_text().startswith("Homes by council district and stage"), "subtitle follows")
    pg.click("[data-count=projects]")
    check(params().get("m") == ["projects"] and S()["houses"] is True, "projects: m=projects")
    check(pg.locator("#houses").is_disabled(), "houses and ADUs can't be projects")
    pg.click("[data-count=homes]")
    pg.select_option("#split", "")
    check(params().get("split") == ["none"] and pg.evaluate("ChartBuilder.type()") == "bars", "no split: bars")

    # 3. Chart types: the unfit ones are greyed out and say why.
    check(pg.locator(".btype[data-type=stacked]").get_attribute("aria-disabled") == "true", "stacked needs a split")
    pg.locator(".btype[data-type=stacked]").dispatch_event("click")   # aria-disabled: Playwright won't click it, a reader can
    check("Needs a split" in pg.locator("#why").inner_text(), "clicking a greyed-out type explains it")
    check(pg.evaluate("ChartBuilder.type()") == "bars", "and doesn't switch")
    check(pg.locator(".btype[data-type=map]").get_attribute("aria-disabled") == "false", "map: offered for districts with no split")
    for t in ["waffle", "table"]:
        pg.click(f".btype[data-type={t}]")
        check(pg.evaluate("ChartBuilder.type()") == t and params().get("type") == [t], f"{t} picked")
    check(pg.locator("#plot table").count() == 1, "table drawn as a table")
    pg.click(".btype[data-type=waffle]")
    check("Each square: 10 homes" in pg.locator("#legend").inner_text(), "waffle says what a square is")

    # 4. Editing the headline, subtitle and note; the address brings it all back.
    pg.click("#hed")
    pg.keyboard.press("Control+A")
    pg.keyboard.type("District 3 is where the homes are")
    pg.click("#note")
    pg.keyboard.type("Includes one 300-home project.")
    pg.keyboard.press("Enter")
    check(params().get("h") == ["District 3 is where the homes are"] and params().get("note") == ["Includes one 300-home project."], "edited text in the address")
    check(not pg.locator("#text-reset").is_hidden(), "a way back to the suggested headline")
    pg.select_option("#by", "zone")
    pg.wait_for_function("ChartBuilder.state().by === 'zone'")
    check(pg.locator("#hed").inner_text() == "District 3 is where the homes are", "the reader's headline survives a settings change")
    shared = pg.url
    before = (S(), R()["total"], pg.locator("#plot").inner_html())
    pg2 = b.new_page(viewport={"width": 1280, "height": 900})
    wire(pg2, site)
    pg2.goto(shared)
    pg2.wait_for_selector(READY)
    check(pg2.evaluate("ChartBuilder.state()") == before[0], "a shared link restores every setting")
    check(pg2.locator("#hed").inner_text() == "District 3 is where the homes are" and pg2.locator("#note").inner_text() == "Includes one 300-home project.", "and the edited text")
    check(pg2.locator("#plot").inner_html() == before[2], "and draws the same chart")
    pg2.close()
    pg.click("#text-reset button")
    check(pg.locator("#hed").inner_text().endswith("% of the homes") and "h" not in params(), "back to the suggested headline")

    # 5. Filters: add, narrow, remove.
    go("?by=hood&split=none")
    total = R()["total"]["value"]
    pg.click(".bchip--add")
    check(not pg.locator("#filter-panel").is_hidden(), "filter panel opens")
    pg.select_option("#filter-var", "stage")
    pg.locator("#filter-panel input[value='Applied']").check()
    pg.wait_for_function("(ChartBuilder.state().filters.stage || []).join() === 'Applied'")
    check(params().get("f_stage") == ["Applied"], "filter in the address")
    applied = sum(v["homes"] for k, v in data["totals"]["city"].items() if k == "Applied")
    check(R()["total"]["value"] == applied, f"total = applied homes ({R()['total']['value']} vs {applied})")
    check("Stage: Applied" in pg.locator("#chips").inner_text(), "a chip shows the filter")
    check("Applied" in pg.locator("#sub").inner_text(), "the subtitle names it")
    pg.click("#filter-done")
    pg.click(".bchip__x")
    check(R()["total"]["value"] == total and "f_stage" not in params(), "removed")
    pg.fill("#from", "2026-01-01")
    pg.locator("#from").dispatch_event("change")
    check(params().get("from") == ["2026-01-01"] and R()["total"]["value"] < total, "a date range narrows it")
    check("Filed since Jan. 1, 2026" in pg.locator("#sub").inner_text(), "and the subtitle says so")

    # 6. Medians, and a median from too few projects.
    go("?by=district&split=none&m=medianHomes")
    check(pg.locator("#median").input_value() == "medianHomes" and not pg.locator("#median-wrap").is_hidden(), "median picker shows")
    check("Medians count the" in pg.locator("#locked").inner_text(), "medians say how many projects they rest on")
    check(pg.locator(".btype[data-type=waffle]").get_attribute("aria-disabled") == "true", "no waffle of medians")
    blocked = pg.evaluate("""() => {
      const r = ChartData.crosstab([{status:'Applied', units: 4, stories: null}, {status:'Applied', units: 6, stories: null}, {status:'Applied', units: 2, stories: 3}], [], {by:'stage', measure:'medianStories'});
      return r.blocked; }""")
    check(blocked, "engine blocks thin medians")

    # 7. Over time and the running total.
    go("?by=quarter&split=none&run=total")
    check(pg.evaluate("ChartBuilder.type()") == "time" and pg.locator("#plot polyline").count() == 1, "running total is a line")
    check(re.fullmatch(r"[\d,]+ homes filed since Q\d \d{4}", pg.locator("#hed").inner_text()), f"and the headline gives the total: {pg.locator('#hed').inner_text()}")
    check(pg.locator("#sub").inner_text().startswith("Running total of homes by quarter filed"), "the subtitle says it's a running total")

    # 8. Downloads.
    go("?by=district")
    with pg.expect_download() as d:
        pg.click("[data-dl=csv]")
    path = d.value.path()
    text = open(path, encoding="utf-8-sig").read()
    rows = list(csv.reader(io.StringIO(text)))
    res = R()
    check(rows[0][0] == "Council district" and rows[0][-3].startswith("Total"), f"CSV header row first: {rows[0]}")
    check(len(rows) == 1 + len(res["rows"]), "one row per bar, nothing else")
    check(d.value.suggested_filename.endswith("-chart-district-by-stage.csv"), d.value.suggested_filename)
    svg = pg.evaluate("ChartBuilder.svg()")
    check(svg.startswith("<svg") and pg.locator("#hed").inner_text() in svg and "Homes by council district and stage" in svg, "SVG has the headline and subtitle")
    check("CC BY 4.0" in svg and "Source: City of Spokane permit records" in svg and "PROJECTS.SPOKANERISING.COM" in svg, "SVG carries the source and the site")
    if res["notes"]["noValue"]:
        check("with no home count yet" in svg, "SVG carries the locked lines")
    with pg.expect_download() as d:
        pg.click("[data-dl=png]")
    check(d.value.suggested_filename.endswith(".png") and os.path.getsize(d.value.path()) > 20000, "PNG saved")
    with pg.expect_download() as d:
        pg.click("[data-dl=svg]")
    check(open(d.value.path(), encoding="utf-8").read().startswith("<svg"), "SVG saved")

    # 9. Every chart type draws without errors, at desktop and phone widths, light and dark.
    for w in (1280, 375):
        pg.set_viewport_size({"width": w, "height": 900})
        for q in ["?by=hood&type=stacked100", "?by=stage&split=incentive", "?by=hood&split=type&n=all", "?by=quarter",
                  "?by=district&split=none&type=waffle", "?by=hood&split=stage&type=heatmap", "?by=size&split=none", "?by=area&split=district"]:
            go(q)
            check(not pg.evaluate("document.documentElement.scrollWidth > innerWidth"), f"no sideways scroll at {w}: {q}")
            check(pg.evaluate("ChartBuilder.svg()").startswith("<svg"), f"downloadable: {q}")
    pg.emulate_media(color_scheme="dark")
    go("?by=stage&split=incentive")
    check(pg.locator("#plot svg").count() == 1, "dark mode draws")

    # 10. Stats links in.
    pg.set_viewport_size({"width": 1280, "height": 900})
    pg.goto(f"{SITE}/stats")
    check(pg.locator("a.buildcard[href='/charts/']").count() == 1, "Stats card")
    check(pg.locator(".pagenav a[href='/charts/'], nav a[href='/charts/']").count() >= 1, "jump bar link")

    # 11. More findings: stages and medians.
    pg.emulate_media(color_scheme="light")
    go("?by=stage&split=none")
    check(re.fullmatch(r"\d+% of the homes are [a-z ]+", pg.locator("#hed").inner_text()), f"stage finding: {pg.locator('#hed').inner_text()}")
    go("?by=district&split=none&m=medianHomes")
    check(re.fullmatch(r"District \d has the largest projects, at a median of [\d.]+ homes", pg.locator("#hed").inner_text()), f"median finding: {pg.locator('#hed').inner_text()}")

    # 12. Phones: the chart fills the page, the settings open as a sheet.
    pg.set_viewport_size({"width": 390, "height": 844})
    go("?by=zone")
    check(pg.locator("#sheet-open").is_visible() and not pg.locator("#controls").is_visible(), "settings tucked away on a phone")
    check(pg.evaluate("document.getElementById('controls').inert"), "and out of the tab order")
    check("Zoning × Stage" in pg.locator("#sheet-sum").inner_text(), f"the bar sums up the settings: {pg.locator('#sheet-sum').inner_text()}")
    box = pg.locator("#plot").bounding_box()
    check(box["y"] < 700, "the chart is on the first screen")
    pg.click("#sheet-open")
    pg.wait_for_timeout(400)
    check(pg.locator("#controls").is_visible() and pg.locator("#sheet-open").get_attribute("aria-expanded") == "true", "Edit chart opens the sheet")
    check(pg.evaluate("document.activeElement.id") == "controls", "focus moves into the sheet")
    pg.select_option("#by", "district")
    check(S()["by"] == "district", "settings work in the sheet")
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(400)
    check(not pg.locator("#controls").is_visible() and pg.evaluate("document.activeElement.id") == "sheet-open", "Escape closes it and focus comes back")
    pg.click("#sheet-open"); pg.wait_for_timeout(400)
    pg.click("#sheet-done"); pg.wait_for_timeout(400)
    check(not pg.locator("#controls").is_visible(), "Done closes it")
    check(not pg.evaluate("document.documentElement.scrollWidth > innerWidth"), "no sideways scroll with the sheet")
    pg.set_viewport_size({"width": 1280, "height": 900})
    pg.wait_for_timeout(200)
    check(pg.locator("#controls").is_visible() and not pg.evaluate("document.getElementById('controls').inert"), "wide again: settings back beside the chart")

    # 13. A live region says the chart changed.
    pg.select_option("#by", "type")
    pg.wait_for_timeout(900)
    check(pg.locator("#status").inner_text().startswith("Chart updated: "), "screen readers hear the change")

    # 14. Stats: Remix this chart opens the same chart in the builder.
    pg.goto(f"{SITE}/stats")
    pg.wait_for_selector("#chart-zone .chart__tools button")
    pg.click("#chart-zone .chart__tools button")
    check(pg.locator(".menu__item[data-item=remix]").count() == 1, "Remix in the zoning chart's menu")
    pg.click(".menu__item[data-item=remix]")
    pg.wait_for_selector(READY)
    check(pg.url.endswith("/charts/?by=zone") and S()["by"] == "zone" and S()["split"] == "stage", f"remix lands on zoning × stage: {pg.url}")
    pg.goto(f"{SITE}/stats?count=projects")
    pg.wait_for_selector("#chart-type .chart__tools button")
    pg.click("#chart-type .chart__tools button")
    pg.click(".menu__item[data-item=remix]")
    pg.wait_for_selector(READY)
    check(S()["m"] == "projects" and S()["by"] == "type", "remix keeps the Homes | Projects switch")
    pg.goto(f"{SITE}/stats")
    pg.wait_for_selector("#chart-scatter .chart__tools button")
    pg.click("#chart-scatter .chart__tools button")
    check(pg.locator(".menu__item[data-item=remix]").count() == 0, "no remix for a chart the builder can't make")

    # 15. The map (phase 3): neighborhoods or districts shaded by homes per 1,000 households.
    import json as _json
    geo = _json.load(open(os.path.join(site, "boundaries.geojson")))
    hh = _json.load(open(os.path.join(site, "layers", "meta.json"))).get("_households")
    check(hh and hh["hoods"] and hh["districts"], "households per area are in layers/meta.json")
    go("?split=none&type=map")
    pg.wait_for_function("ChartBuilder.type() === 'map'")
    n_hoods = sum(1 for f in geo["features"] if f["properties"]["kind"] == "hood")
    check(pg.locator("#plot svg path").count() == n_hoods, "one shape per neighborhood")
    check(len([r for r in R()["rows"] if not r["unknown"]]) == len({p.get("neighborhoodCouncil") for p in data["projects"] if p.get("neighborhoodCouncil")} | {h.get("hood") for h in _json.load(open(os.path.join(site, "houses.json")))["homes"] if h.get("hood")}), "every neighborhood, not the top 10")
    hed = pg.locator("#hed").inner_text()
    check(re.fullmatch(r".+ leads, with [\d.,]+ homes per 1,000 households", hed) or hed.startswith("Homes per 1,000 households"), f"map headline: {hed}")
    check(pg.locator("#sub").inner_text().startswith("Homes per 1,000 households, by neighborhood") and "Top 10" not in pg.locator("#sub").inner_text(), "map subtitle")
    check("Households: U.S. Census Bureau" in pg.locator("#locked").inner_text() and "Rates are estimates." in pg.locator("#locked").inner_text(), "the household source is locked under the map")
    check(pg.locator("#legend li").count() >= 3, "a key for the shades")
    with pg.expect_download() as d:
        pg.click("[data-dl=csv]")
    rows = list(csv.reader(io.StringIO(open(d.value.path(), encoding="utf-8-sig").read())))
    check("Households (estimate)" in rows[0] and "Per 1,000 households" in rows[0], f"map CSV has households and the rate: {rows[0]}")
    i_h, i_v, i_r = rows[0].index("Households (estimate)"), rows[0].index("Homes"), rows[0].index("Per 1,000 households")
    lead = max((r for r in rows[1:] if r[i_r] and r[i_h]), key=lambda r: float(r[i_r]))
    check(abs(float(lead[i_r]) - round(1000 * float(lead[i_v]) / float(lead[i_h]), 1)) < 0.11, "rate = homes ÷ households × 1,000")
    svg = pg.evaluate("ChartBuilder.svg()")
    check(svg.count('fill-rule="evenodd"') == n_hoods and "Households: U.S. Census Bureau" in svg, "the map downloads, with its sources")
    go("?by=district&split=none&type=map&m=projects")
    pg.wait_for_function("ChartBuilder.type() === 'map'")
    texts = pg.evaluate("[...document.querySelectorAll('#plot svg text')].map((t) => t.textContent)")
    check(sum(t.startswith("District ") for t in texts) == len(hh["districts"]), "every district labelled")
    check("projects per 1,000 households" in pg.locator("#hed").inner_text() or pg.locator("#hed").inner_text().startswith("Projects per"), "projects per household")
    go("?by=stage&type=map")
    check(pg.evaluate("ChartBuilder.type()") != "map", "no map of stages: falls back")
    go("?by=district&split=none&type=map&m=medianHomes")
    pg.wait_for_function("ChartBuilder.type() === 'map'")
    check("Households:" not in pg.locator("#locked").inner_text(), "a median map isn't per household")
    pg.set_viewport_size({"width": 375, "height": 800})
    go("?split=none&type=map")
    pg.wait_for_function("ChartBuilder.type() === 'map'")
    check(not pg.evaluate("document.documentElement.scrollWidth > innerWidth"), "the map fits a phone")

    check(not errors, f"no script errors: {errors}")
    b.close()

print(f"{ok} checks passed")
