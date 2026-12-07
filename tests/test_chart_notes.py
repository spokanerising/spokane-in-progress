"""Chart notes (issue 236): notes from data/chart-notes.json drawn on the Stats
page's bar and column charts and in the SVG downloads; the editor's box (only
for the signed-in editor) adds, changes and removes them through
/api/chart-notes (stubbed here)."""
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
TYPE = next(p.get("buildingType") for p in P if p.get("buildingType"))
NOTES = [{"id": "a1", "chart": "type", "at": TYPE, "text": "Bar note here"},
         {"id": "a2", "chart": "quarter", "at": "NOT-A-QUARTER", "text": "Nowhere"}]

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
    pg = ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    store = {"notes": NOTES[:]}
    pg.route(f"{SITE}/data/chart-notes.json*", lambda r: r.fulfill(status=200, body=json.dumps({"notes": NOTES}), content_type="application/json"))
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-quarter .chart__tools")
    pg.wait_for_selector("#chart-type .chart__tools")

    # ---- Public view: the bar note shows, a note on a missing column doesn't, no editor.
    row = pg.locator(f'#chart-type .bars__row[data-key="{TYPE}"]')
    check(row.locator(".cnote--row").inner_text() == "Bar note here", "bar note under its bar")
    check(pg.locator("#chart-quarter .cnote").count() == 0 and not pg.locator("#chart-quarter").evaluate("f => f.classList.contains('has-colnotes')"),
          "a note on a column that isn't there draws nothing")
    check(pg.locator("[data-notes]").count() == 0 and pg.locator("script[src='chart-notes-editor.js']").count() == 0, "no editor for the public")

    # ---- A column note: in the band, with a rule down to the number.
    q = pg.locator("#chart-quarter .cols__col[data-at]")
    at = q.nth(q.count() // 2).get_attribute("data-at")
    NOTES.append({"id": "c1", "chart": "quarter", "at": at, "text": "Column note"})
    pg.reload(); pg.wait_for_selector("#chart-quarter .chart__tools")
    note = pg.locator(f'#chart-quarter .cols__col[data-at="{at}"] .cnote--col')
    check(note.inner_text() == "Column note" and pg.locator("#chart-quarter").evaluate("f => f.classList.contains('has-colnotes')"), "column note")
    nb, title = note.bounding_box(), pg.locator("#chart-quarter .chart__title").bounding_box()
    rule = pg.locator(f'#chart-quarter .cols__col[data-at="{at}"] .cnote__rule').bounding_box()
    num = pg.locator(f'#chart-quarter .cols__col[data-at="{at}"] .cols__n').bounding_box()
    check(nb["y"] > title["y"] + title["height"] - 1, "column note sits below the title")
    check(rule["height"] > 8 and abs(rule["y"] + rule["height"] - num["y"]) < 8, f"rule reaches the number {rule} {num}")
    pg.locator("#chart-quarter").screenshot(path=os.path.join(SHOTS, "chart-notes-quarter.png"))

    # ---- Downloads carry the notes.
    svg = pg.evaluate("chartSvg('type')")
    check("Bar note here" in svg, "bar note in the SVG")
    svg = pg.evaluate("chartSvg('quarter')")
    check("Column note" in svg, "column note in the SVG")

    # ---- The editor: signed in, add, change, remove.
    def api(route):
        body = json.loads(route.request.post_data or "{}")
        if "remove" in body:
            store["notes"] = [n for n in store["notes"] if n["id"] != body["remove"]]
        else:
            n = body["note"]
            if n.get("id"):
                store["notes"] = [dict(x, text=n["text"], at=n["at"]) if x["id"] == n["id"] else x for x in store["notes"]]
            else:
                store["notes"].append(dict(n, id="new1"))
        route.fulfill(status=200, body=json.dumps({"ok": True, "notes": store["notes"]}), content_type="application/json")
    pg.route(f"{SITE}/api/chart-notes", api)
    pg.evaluate("localStorage.setItem('sip-editor', '1')")
    store["notes"] = NOTES[:]
    pg.reload(); pg.wait_for_selector("#chart-type [data-notes]")
    check(pg.locator("#chart-scatter [data-notes]").count() == 0, "no notes button on charts without notes")
    pg.locator("#chart-type [data-notes]").click()
    dlg = pg.locator("dialog.cnedit")
    check(dlg.is_visible() and dlg.locator(".cnedit__list li").count() == 1, "the box lists the chart's notes")
    other = pg.evaluate("[...document.querySelectorAll('#chart-type .bars__row[data-key]')].map(r => r.dataset.key)")
    other = next(k for k in other if k != TYPE)
    dlg.locator("#cn-at").select_option(other)
    dlg.locator("#cn-text").fill("Second note")
    dlg.locator("button[type=submit]").click()
    pg.wait_for_function("document.querySelectorAll('dialog.cnedit .cnedit__list li').length === 2")
    check(pg.locator(f'#chart-type .bars__row[data-key="{other}"] .cnote').inner_text() == "Second note", "added note drawn at once")
    dlg.locator("[data-edit='new1']").click()
    dlg.locator("#cn-text").fill("Changed note")
    dlg.locator("button[type=submit]").click()
    pg.wait_for_function("[...document.querySelectorAll('#chart-type .cnote')].some(n => n.textContent === 'Changed note')")
    rm = dlg.locator("[data-remove='new1']")
    rm.click(); check(rm.inner_text() == "Sure? Remove", "remove asks once")
    rm.click()
    pg.wait_for_function("document.querySelectorAll('dialog.cnedit .cnedit__list li').length === 1")
    check(pg.locator(f'#chart-type .bars__row[data-key="{other}"] .cnote').count() == 0, "removed note gone")
    dlg.locator("#cn-text").fill("x" * 10)
    dlg.locator("button[type=submit]").click()
    check("Pick where" in dlg.locator(".editor__msg").inner_text(), "asks where")
    dlg.locator("[data-close]").first.click()
    # The dialog leaves after its close handler runs; wait for it rather than race it (#247).
    pg.wait_for_function("!document.querySelector('dialog.cnedit')", timeout=3000)
    check(pg.locator("dialog.cnedit").count() == 0, "closes")
    check(not errors, errors)
    b.close()

print(f"test_chart_notes: {ok} checks passed")
