"""Ask the map (issue 296) in the browser, with /ask answered by the test: the
search box offers it only when /ask says it's on, the answer becomes ordinary
filters (pills, address bar, list), a place becomes "Near", and a failure
falls back to a plain word search."""
import json, os, sys, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

site, data = make_site()
P = data["projects"]

def fresh(ctx, on=True, answer=None, status=200):
    page = ctx.new_page()
    wire(page, site)
    sent = []
    def ask(route):
        if route.request.method == "GET":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"on": on}))
        sent.append(json.loads(route.request.post_data))
        route.fulfill(status=status, content_type="application/json", body=json.dumps(answer or {"error": "No filters fit that question."}))
    page.route(f"{SITE}/ask", ask)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{SITE}/")
    page.wait_for_function("typeof map !== 'undefined' && map && map.loaded() && map.getSource('projects') && state.list")
    return page, sent, errors

def params(page): return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(page.url).query))
def suggest_text(page): return page.locator("#search-suggest").text_content() if page.locator("#search-suggest").is_visible() else ""

QUESTION = "approved apartments with lots of homes"
with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1440, "height": 900})

    # Off: nothing new appears.
    page, sent, errors = fresh(ctx, on=False)
    page.click("#search")
    page.wait_for_timeout(300)
    check("Try asking" not in suggest_text(page), "off: no examples")
    page.locator("#search").press_sequentially(QUESTION, delay=2)
    page.wait_for_timeout(150)
    check("Ask the map" not in suggest_text(page), "off: no Ask row")
    page.close()

    # On: examples, the Ask row, and the answer as filters.
    page, sent, errors = fresh(ctx, answer={"params": "stage=approved,under-construction&size=100", "sort": "homes"})
    page.click("#search")
    page.wait_for_selector("#search-suggest:not([hidden])")
    check("Try asking the map" in suggest_text(page), f"examples when the box is empty: {suggest_text(page)!r}")
    page.locator("#search").press_sequentially(QUESTION, delay=2)
    page.wait_for_timeout(150)
    check("Ask: “approved apartments with lots of homes”" in suggest_text(page), f"an Ask row for a question: {suggest_text(page)!r}")
    page.locator("#search-suggest .suggest__item", has_text="Ask:").dispatch_event("mousedown")
    page.wait_for_function("state.sel.size.size === 1")
    check(sent and sent[0]["q"] == QUESTION and "approved" in json.dumps(sent[0]["filters"]["stage"]) and sent[0]["filters"]["size"]["param"] == "size",
          "sends the question and the real filter options")
    want = {p["id"] for p in P if p["status"] in ("Approved", "Under Construction") and (p.get("units") or 0) >= 100}
    got = set(page.evaluate("state.list.map(p => p.id)"))
    check(got == want and want, f"the list is the filtered projects: {len(got)} vs {len(want)}")
    q = params(page)
    check(q.get("stage") == "approved,under-construction" and q.get("size") == "100" and q.get("sort") == "homes" and "q" not in q, f"address bar: {q}")
    check(page.locator("#search").input_value() == "", "the box is emptied: filters, not words")
    check(page.locator(".pill").count() >= 2, "pills show what was picked")
    page.close()

    # A place becomes Near (the harness's OpenStreetMap stand-in knows Division).
    page, sent, errors = fresh(ctx, answer={"params": "", "near": "Division St", "miles": 1})
    page.locator("#search").press_sequentially("projects near Division street", delay=2)
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(100)
    page.locator("#search-suggest .suggest__item", has_text="Ask:").dispatch_event("mousedown")
    page.wait_for_function("state.near && state.near.miles === 1")
    check(abs(page.evaluate("state.near.lat") - 47.674) < 0.001, "near the place it named")
    page.close()

    # Enter with a question that matches nothing asks; a failure falls back.
    page, sent, errors = fresh(ctx, status=422)
    page.locator("#search").press_sequentially("zzqx yyqq wwvv", delay=2)
    page.keyboard.press("Enter")
    page.wait_for_function("document.getElementById('toast') && /word search/.test(document.getElementById('toast').textContent)")
    check(len(sent) == 1, "Enter asked when word search found nothing")
    check(page.evaluate("state.query") == "zzqx yyqq wwvv" and page.locator("#search").input_value() == "zzqx yyqq wwvv", "falls back to the words")
    check(not errors, errors)
    b.close()
print(f"test_ask: {ok} checks passed")
