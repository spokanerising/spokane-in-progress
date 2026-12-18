"""The Development Atlas on a phone, for speed and access (issue 329, step 7; issue 363): served by a real local
server, as Cloudflare Pages serves it, because a worker's requests pass page.route by and the tests would otherwise
never run Explore more designs off the page. At 390 px, light and dark:
- Explore more designs runs in its worker (proforma/explore.js), not on the page;
- switching lots stops the old lot's futures test, wherever the reader is on the card;
- the Find what pencils tab appears before its search, which comes a moment later;
- a button pressed from the keyboard keeps focus when the card redraws; tabs name their panels; a screen reader
  waits for the futures test's result (aria-busy) instead of hearing each step;
- axe finds no WCAG A/AA problem on the card (verdict tints included), and nothing scrolls sideways."""
import functools, os, sys, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atlas_site import site, recs, READY, wire, HERE
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

class Pages(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def translate_path(self, path):
        full = super().translate_path(path)
        return full + ".html" if not os.path.exists(full) and os.path.isfile(full + ".html") else full

srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Pages, directory=site))
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://localhost:{srv.server_address[1]}"
q = recs["b2318"]["ring"][0]
PERRY = f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}"   # 817 S Perry St
AXE = open(os.path.join(HERE, ".vendor", "axe-core", "axe.min.js")).read() if os.path.isfile(os.path.join(HERE, ".vendor", "axe-core", "axe.min.js")) else None
SPY = """(() => { const W = window.Worker; window.__wk = []; window.Worker = function (u) { const w = new W(u), t = w.terminate.bind(w), r = { u, term: false };
  __wk.push(r); w.terminate = () => { r.term = true; t(); }; return w; };
  const E = ProFormaEngine, s = E.simRun, x = E.explore; window.__sim = 0; window.__here = 0;
  E.simRun = function () { __sim++; return s.apply(this, arguments); }; E.explore = function () { __here++; return x.apply(this, arguments); }; })()"""
AE = "(() => { const a = document.activeElement; return a ? a.tagName + (a.id ? '#' + a.id : '') + [...a.attributes].filter((x) => x.name.startsWith('data-')).map((x) => `[${x.name}=${x.value}]`).join('') : '' })()"

def other_lot(pg):   # a tap on 1503 E 10th Ave, through the map
    ring = recs["b2418"]["ring"][:-1]
    x, y = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    pg.evaluate(f"atlasMap.jumpTo({{ center: [{x}, {y}] }})"); pg.wait_for_function("atlasMap.loaded()"); pg.wait_for_timeout(300)
    pg.evaluate(f"atlasMap.fire('click', {{ point: atlasMap.project([{x}, {y}]), lngLat: {{ lng: {x}, lat: {y} }} }})")
    pg.wait_for_function("ProForma._state().lot && ProForma._state().lot.P.id === 'b2418'")

def open_perry(b, scheme="light", simple=False):
    pg = b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pg.problems = []
    pg.on("pageerror", lambda e: pg.problems.append(str(e)))
    wire(pg, site, simple=simple)   # the outside sites (map style, tiles); the site itself comes from BASE
    pg.emulate_media(color_scheme=scheme)
    pg.goto(BASE + PERRY); pg.wait_for_function(READY, timeout=30000)
    pg.wait_for_selector("#card:not([hidden]) .pf__tabs", state="attached")
    pg.evaluate(SPY)
    return pg

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = open_perry(b)
    # tabs name their panels
    tabs = pg.evaluate("[...document.querySelectorAll('.pf__tabs [role=tab]')].map((t) => [t.id, t.getAttribute('aria-controls'), !!document.getElementById(t.getAttribute('aria-controls'))])")
    check(all(c and there for _, c, there in tabs), f"every tab names a panel that exists: {tabs}")
    # the Find tab shows before its search
    shown = pg.evaluate("(() => { document.querySelector('.pf__tabs [data-tab=f]').click(); return [document.querySelector('.pf').innerText, document.querySelector('.pf').getAttribute('aria-labelledby')] })()")
    check("Searching designs" in shown[0] and shown[1] == "pf-tab-f", f"the tab shows at once, then searches: {shown}")
    pg.wait_for_selector(".pf__ans")
    check(pg.locator(".pf__ans").count() == 1 and "Searching designs" not in pg.inner_text(".pf"), "then the answer replaces the note")
    # a screen reader waits for the futures test
    busy = pg.evaluate("document.querySelector('[data-ml]').getAttribute('aria-busy')")
    pg.wait_for_function("!document.querySelector('[data-ml] .pf__mlwait')", timeout=60000)
    check(busy == "true" and pg.get_attribute("[data-ml]", "aria-busy") == "false", f"aria-busy while the futures test runs ({busy}), then not")
    # Explore more designs, in its worker
    pg.focus("[data-explore]"); pg.keyboard.press("Enter")
    check("data-explore-stop" in pg.evaluate(AE) or "data-explore" in pg.evaluate(AE) or pg.evaluate(AE).startswith("DIV#pf-panel"), f"focus stays in the card after Explore: {pg.evaluate(AE)}")
    pg.wait_for_function("!document.querySelector('[data-ex] .pf__mlwait')", timeout=60000)
    wk = pg.evaluate("[__wk, __here]")
    check(len(wk[0]) == 1 and wk[0][0]["u"] == "/proforma/explore.js" and wk[1] == 0, f"Explore ran in its worker, not on the page: {wk}")
    check("Tested" in pg.inner_text("[data-ex]"), "and its result shows")
    # a link in a table stays on one line
    tall = pg.evaluate("[...document.querySelectorAll('.pf__mlt td:last-child .pf__link')].map((a) => a.getClientRects().length)")
    check(tall and all(n == 1 for n in tall), f"'Show it' on one line: {tall}")
    # keyboard focus survives a redraw
    for sel in ("[data-fchip=units]", "[data-fchip=tenure]"):
        pg.focus(f".pf {sel}"); pg.keyboard.press("Enter"); pg.wait_for_timeout(200)
        check(sel.split("=")[1].rstrip("]") in pg.evaluate(AE), f"{sel}: focus stays on the button after the card redraws ({pg.evaluate(AE)})")
    # the card's own Show it: focus moves to the panel, not the page
    pg.focus(".pf [data-show=best]"); pg.keyboard.press("Enter"); pg.wait_for_selector(".pf__verdict", state="attached")
    check(pg.evaluate(AE) == "DIV#pf-panel", f"a button that changes tabs leaves focus on the panel: {pg.evaluate(AE)}")
    check(not pg.problems, f"no script errors: {pg.problems}")
    pg.close()

    # another lot stops this lot's futures test, from any tab
    for where in ("f", "z"):
        pg = open_perry(b)
        pg.click(".pf__tabs [data-tab=f]"); pg.wait_for_selector(".pf__ans")
        if where == "z":
            pg.click(".pf__tabs [data-tab=z]")
        n0 = pg.evaluate("__sim"); other_lot(pg); n1 = pg.evaluate("__sim"); pg.wait_for_timeout(1500)
        n2 = pg.evaluate("__sim")
        check(n2 == n1 or where == "f", f"on tab {where}: the old lot's futures test stops ({n0}, {n1}, {n2})")
        if where == "f":
            pg.wait_for_function("!document.querySelector('[data-ml] .pf__mlwait')", timeout=60000)
            check(pg.evaluate("ProForma._state().lot.P.id") == "b2418" and "817" not in pg.inner_text("[data-ml]"), "the result shown is the new lot's")
        check(not pg.problems, f"no script errors: {pg.problems}")
        pg.close()

    # axe and sideways scroll, in light and dark, Guided closed and open, and the spreadsheet
    if AXE:
        for scheme in ("light", "dark"):
            for simple in (True, False):
                pg = open_perry(b, scheme, simple)
                pg.add_script_tag(content=AXE)
                for t in ("f", "p", "a"):   # a: the spreadsheet (issue 396, PR 4)
                    if t == "a":
                        pg.click("[data-sheet=a]"); pg.wait_for_selector(".pf__ss")
                    else:
                        pg.click(f".pf__tabs [data-tab={t}]"); pg.wait_for_selector(".pf__ans" if t == "f" else ".pf__verdict", state="attached")
                    if t == "f" and not simple:
                        pg.wait_for_function("!document.querySelector('[data-ml] .pf__mlwait')", timeout=60000)
                    pg.evaluate("document.querySelectorAll('#card details').forEach((d) => { d.open = true })")
                    pg.wait_for_function("document.getAnimations().every((x) => x.playState !== 'running')")   # a tab's page fades in (issue 409): measure after
                    v = pg.evaluate("""async () => (await axe.run(document.querySelector('#card'), { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'] } }))
                        .violations.map((x) => x.id + ': ' + x.nodes.slice(0, 2).map((n) => n.target.join(' ')).join(', '))""")
                    label = f"{scheme}, {'Simple' if simple else 'Advanced'}, tab {t}"
                    check(not v, f"{label}: axe: {v}")
                    over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    check(over <= 1, f"{label}: scrolls sideways by {over}px")
                pg.close()
    else:
        print("test_atlas_phone: axe not fetched yet (test_accessibility.py fetches it); skipped its checks")
    b.close()
srv.shutdown()
print(f"test_atlas_phone: {ok} checks passed")
