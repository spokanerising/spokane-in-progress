"""The Atlas card's answer, always on screen (issue 396, PR 1). On 817 S Perry St, at 390 and 1280 px, light and dark:
- Test my building and See the math open with the answer bar, its figure the same as the full answer's;
- after an edit, scrolled far down the card, the bar is still on screen and says what the edit did ("Homes 40 → 36
  moved profit on cost ... → ..."), with Undo;
- moving the same number twice is one change; moving it back drops it; Undo goes back one step; Reset all goes back
  to the design the card opened on."""
import functools, os, sys, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atlas_site import site, recs, READY, wire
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
q = recs["b2318"]["ring"][0]
URL = f"http://localhost:{srv.server_address[1]}/atlas.html?lot=b2318&ll={q[0]},{q[1]}"   # 817 S Perry St

MARGIN = "ProForma._state().model().margin"
def move(pg, k, v):   # a slider let go at v
    pg.evaluate(f"(() => {{ const r = document.querySelector('#pf-sl-{k}'); r.value = {v}; r.dispatchEvent(new Event('change')); }})()")
def bar(pg):
    return pg.inner_text(".pf__bar")
def changes(pg):
    s = pg.locator(".pf__chg summary")
    return int(s.inner_text().split()[0]) if s.count() else 0
def on_screen(pg, label):
    r = pg.evaluate("""(() => { const b = document.querySelector('.pf__bar').getBoundingClientRect(), c = document.querySelector('.atlas__card').getBoundingClientRect();
      return [b.top - c.top, c.bottom - b.bottom, document.querySelector('.atlas__card').scrollTop] })()""")
    check(r[0] >= -1 and r[1] > 0 and r[2] > 300, f"{label}: the bar stays at the top of the card when scrolled {r}")

with sync_playwright() as pw:
    b = pw.chromium.launch()
    for width, height, mob in ((1280, 800, False), (390, 844, True)):
        for scheme in ("light", "dark"):
            label = f"{width}px {scheme}"
            pg = b.new_page(viewport={"width": width, "height": height}, is_mobile=mob, has_touch=mob)
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            wire(pg, site, simple=True)
            pg.emulate_media(color_scheme=scheme)
            pg.goto(URL); pg.wait_for_function(READY, timeout=30000)
            pg.wait_for_selector("#card:not([hidden]) .pf__tabs", state="attached")
            pg.click(".pf__tabs [data-tab=p]"); pg.wait_for_selector(".pf__bar")
            m0 = pg.evaluate(MARGIN)
            fig = pg.inner_text(".pf__barl b").replace("−", "-")
            check(fig == f"{m0 * 100:.1f}%" and fig.split("%")[0] in pg.inner_text(".pf__ans").replace("−", "-"), f"{label}: the bar says {fig}, as the answer does")
            check(pg.locator(".pf__did").count() == 0 and changes(pg) == 0, f"{label}: no change yet, so no change line")
            units = int(pg.get_attribute("#pf-sl-units", "value"))
            # one edit, then far down the card: the answer is still on screen, with what the edit did
            move(pg, "units", units - 4)
            m1 = pg.evaluate(MARGIN)
            pg.evaluate("document.querySelector('.atlas__card').scrollTop = 1200")
            on_screen(pg, label)
            did = pg.inner_text(".pf__did").replace("−", "-")
            check(f"Homes {units} → {units - 4}" in did and f"{m0 * 100:.1f}% → {m1 * 100:.1f}%" in did and "Undo" in did, f"{label}: what the edit did: {did}")
            check(changes(pg) == 1, f"{label}: one change")
            # the same number again is still one change; another number makes two
            move(pg, "units", units - 6)
            check(changes(pg) == 1 and f"Homes {units - 4} → {units - 6}" in pg.inner_text(".pf__did"), f"{label}: moving Homes twice is one change")
            move(pg, "cost", 160)
            check(changes(pg) == 2 and "Building cost" in pg.inner_text(".pf__did"), f"{label}: a second number, a second change: {bar(pg)}")
            # Undo: one step back
            pg.click("[data-undo-step]")
            check(changes(pg) == 1 and pg.locator(".pf__did").count() == 0 and "cost" not in pg.evaluate("Object.keys(ProForma._state().st.ov)"), f"{label}: Undo takes back the building cost")
            # moving Homes back where it was drops the change
            move(pg, "units", units)
            check(changes(pg) == 0 and abs(pg.evaluate(MARGIN) - m0) < 1e-9, f"{label}: Homes back where it was, no change left")
            # Reset all: the design the card opened on
            move(pg, "size", int(pg.get_attribute("#pf-sl-size", "value")) - 100)
            move(pg, "cost", 170)
            check(changes(pg) == 2, f"{label}: two changes before Reset all")
            pg.click("[data-reset-all]")
            check(changes(pg) == 0 and abs(pg.evaluate(MARGIN) - m0) < 1e-9 and pg.evaluate("Object.keys(ProForma._state().st.ov).length") == 0, f"{label}: Reset all goes back to the opening design")
            # Details: the full answer, below the bar
            pg.evaluate("document.querySelector('.atlas__card').scrollTop = 0")
            pg.click("[data-details]")
            pos = pg.evaluate("[document.querySelector('.pf__answ').getBoundingClientRect().top, document.querySelector('.pf__bar').getBoundingClientRect().bottom, document.activeElement.id]")
            check(pos[0] >= pos[1] - 1 and pos[2] == "pf-ans", f"{label}: Details shows the full answer below the bar, focused {pos}")
            # See the math keeps the bar too
            pg.click(".pf [data-tab-go=a]"); pg.wait_for_selector(".pf__adv", state="attached")
            check(pg.locator(".pf__bar").count() == 1, f"{label}: See the math has the bar")
            check(not errs, f"{label}: no page errors {errs}")
            pg.close()
    b.close()
srv.shutdown()
print(f"test_atlas_answer: {ok} checks passed")
