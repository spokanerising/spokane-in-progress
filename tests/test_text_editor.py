"""Words rewritten in place (text-editor.js): Stats chart headlines, subheads
and notes from data/page-text.json, on the page and in the downloads; About
page blocks saved into about.html. Only the signed-in editor gets the editor;
/api/page-text is stubbed here."""
import json, os, re, sys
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
about = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "about.html"), encoding="utf-8").read()
keys = re.findall(r'data-edit="([^"]+)"', about)
check(len(keys) > 50 and len(keys) == len(set(keys)), "about.html: every editable block has its own key")
check(not re.search(r'<li[^>]*data-edit="[^"]+"[^>]*>(?:(?!</li>).)*<ul', about, re.S), "about.html: no keyed list item holds a list")

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=True)
    pg = ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    store = {"stats": {"top": {"title": "My own headline", "note": ""}}}
    sent = []
    pg.route(f"{SITE}/data/page-text.json*", lambda r: r.fulfill(status=200, body=json.dumps(store), content_type="application/json"))

    def api(route):
        body = json.loads(route.request.post_data or "{}")
        sent.append(body)
        if body["page"] == "stats":
            mine = store["stats"].setdefault(body["chart"], {})
            if body["text"] is None: mine.pop(body["field"], None)
            else: mine[body["field"]] = body["text"]
            route.fulfill(status=200, body=json.dumps({"ok": True, "stats": store["stats"]}), content_type="application/json")
        else:
            html = re.sub(r"<(/?)b>", r"<\1strong>", body["html"])
            route.fulfill(status=200, body=json.dumps({"ok": True, "html": html}), content_type="application/json")
    pg.route(f"{SITE}/api/page-text", api)

    # ---- Public: his words show, on the page and in the download; no editor.
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-top .chart__tools")
    check(pg.locator("#chart-top .chart__title").inner_text() == "My own headline", "his headline on the page")
    check(pg.locator("#chart-top .source").count() == 0 or not pg.locator("#chart-top .source").first.is_visible(), "an empty note hides the line")
    check("My own headline" in pg.evaluate("chartSvg('top')"), "his headline in the download")
    check("Counts every home" not in pg.evaluate("chartSvg('top')"), "the hidden note is out of the download")
    check(pg.locator(".textedit__btn").count() == 0 and pg.locator("script[src='text-editor.js']").count() == 0, "no editor for the public")
    auto_type = pg.locator("#chart-type .chart__title").inner_text()
    pg.locator("[data-ctl='top'][data-value='25']").click()
    check(pg.locator("#chart-top .chart__title").inner_text() == "My own headline", "his headline survives a redraw")

    # ---- Signed in: edit a headline, add a subhead, go back to automatic.
    pg.evaluate("localStorage.setItem('sip-editor', '1')")
    pg.reload(); pg.wait_for_selector(".textedit__btn")
    pg.wait_for_selector("#chart-type .chart__tools")
    pg.screenshot(path=os.path.join(SHOTS, "text-editor-button.png"), clip={"x": 0, "y": 0, "width": 1280, "height": 560})
    pg.locator(".textedit__btn").click()
    check(pg.locator(".textedit__bar").is_visible(), "the editing bar shows")
    check(pg.locator("#chart-type .chart__dek.textedit__empty").count() == 1, "a blank subhead to fill in")
    title = pg.locator("#chart-type .chart__title")
    title.click()
    check(title.get_attribute("contenteditable") == "true", "a click makes the headline editable")
    check("written from the numbers" in pg.locator(".textedit__msg").inner_text(), "says the headline is automatic")
    pg.keyboard.press("ControlOrMeta+a"); pg.keyboard.type("Apartments lead the way")
    pg.locator("#chart-type").screenshot(path=os.path.join(SHOTS, "text-editor-stats.png"))
    pg.locator(".textedit__actions [data-save]").click()
    pg.wait_for_selector(".textedit__saved")
    check(sent[-1] == {"page": "stats", "chart": "type", "field": "title", "text": "Apartments lead the way"}, f"saved {sent[-1]}")
    check(title.inner_text() == "Apartments lead the way" and title.get_attribute("contenteditable") is None, "shown at once, editing done")
    check("Apartments lead the way" in pg.evaluate("chartSvg('type')"), "the download follows")
    dek = pg.locator("#chart-type .chart__dek")
    dek.click(); pg.keyboard.type("A subhead of my own")
    pg.keyboard.press("Enter")
    pg.wait_for_function("document.querySelector('#chart-type .chart__dek')?.textContent === 'A subhead of my own' && !document.querySelector('.textedit__actions')")
    check(sent[-1]["field"] == "dek", "Enter saves")
    # Cancel puts the words back.
    title.click(); pg.keyboard.type(" more")
    pg.locator(".textedit__actions [data-cancel]").click()
    check(title.inner_text() == "Apartments lead the way", "cancel puts the words back")
    # Back to automatic.
    title.click()
    pg.locator(".textedit__actions [data-auto]").click()
    pg.wait_for_function(f"document.querySelector('#chart-type .chart__title').textContent === {json.dumps(auto_type)}")
    check(sent[-1]["text"] is None, "back to automatic sends null")
    pg.locator(".textedit__done").click()
    check(pg.locator(".textedit__empty").count() == 0 and pg.locator(".textedit__btn").is_visible(), "Done clears the blanks")
    check(pg.locator("#chart-type .chart__dek").inner_text() == "A subhead of my own", "the subhead stays")

    # ---- About: a paragraph in bold, saved with its key.
    pg.goto(f"{SITE}/about.html")
    pg.wait_for_selector(".textedit__btn")
    pg.locator(".textedit__btn").click()
    para = pg.locator('[data-edit="how-3"]')
    para.click()
    check(para.get_attribute("contenteditable") == "true" and pg.locator(".textedit__fmt").count() == 1, "paragraph editable, with bold, italic and link")
    para.evaluate("""p => { const r = document.createRange(); const t = p.firstChild; r.setStart(t, 0); r.setEnd(t, 13);
                      const s = getSelection(); s.removeAllRanges(); s.addRange(r); }""")
    pg.locator(".textedit__fmt [data-cmd='bold']").click()
    pg.locator('[data-edit="how-3"]').screenshot(path=os.path.join(SHOTS, "text-editor-about.png"))
    pg.locator(".textedit__actions [data-save]").click()
    pg.wait_for_selector(".textedit__saved")
    check(sent[-1]["page"] == "about" and sent[-1]["key"] == "how-3" and sent[-1]["html"].startswith("<b>Every morning</b>"), f"about saved {sent[-1]}")
    check(para.inner_html().startswith("<strong>Every morning</strong>"), "shown at once")
    # A link: select words, paste the address.
    para = pg.locator('[data-edit="how-4"]')
    para.click()
    para.evaluate("""p => { const r = document.createRange(); const t = p.firstChild; r.setStart(t, 0); r.setEnd(t, 7);
                      const s = getSelection(); s.removeAllRanges(); s.addRange(r); }""")
    pg.locator(".textedit__fmt [data-cmd='link']").click()
    pg.locator(".textedit__link input").fill("https://spokanerising.com")
    pg.locator(".textedit__link [data-link-ok]").click()
    check(para.locator("a[href='https://spokanerising.com']").inner_text() == "Anthony", "link added")
    pg.locator(".textedit__actions [data-save]").click()
    pg.wait_for_selector(".textedit__saved")
    check('<a href="https://spokanerising.com">Anthony</a>' in sent[-1]["html"], "link saved")
    # Stage definitions come from the Glossary: not editable here.
    check(pg.locator("#stage-list [data-edit]").count() == 0, "stage list isn't editable")
    check(not errors, errors)
    b.close()

print(f"test_text_editor: {ok} checks passed")
