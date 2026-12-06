"""Build your own chart (charts/, issue 217, phase 1).

The page draws the engine's numbers (chartdata.js) as the chart; every
setting and the edited text go in the address, and the address brings the
chart back exactly; greyed-out chart types say why; filters, medians and the
locked lines; downloads (PNG, SVG, CSV) carry what they must; Stats links in;
no overflow on a phone; no script errors, light or dark."""
import csv, io, os, sys, urllib.parse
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
    pg.on("pageerror", lambda e: errors.append(str(e)))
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
    check(pg.locator("#hed").inner_text() == "Homes by neighborhood and stage", "suggested headline")
    check("Top 10 of" in pg.locator("#sub").inner_text(), "subtitle says it's the top 10")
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
    check(pg.locator("#hed").inner_text() == "Homes by council district and stage", "headline follows")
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
    check(pg.locator(".btype[data-type=map]").get_attribute("aria-disabled") == "true", "map comes later")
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
    check(pg.locator("#hed").inner_text() == "Homes by zoning" and "h" not in params(), "back to the suggested headline")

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
    check(pg.locator("#hed").inner_text() == "Running total of homes by quarter filed", "and says so")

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
    check(svg.startswith("<svg") and "Homes by council district and stage" in svg, "SVG has the headline")
    check("CC BY 4.0" in svg and "Source: City of Spokane permit records" in svg and "PROJECTS.SPOKANERISING.COM" in svg, "SVG carries the source and the site")
    if res["notes"]["noValue"]:
        check("with no unit count yet" in svg, "SVG carries the locked lines")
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

    check(not errors, f"no script errors: {errors}")
    b.close()

print(f"{ok} checks passed")
