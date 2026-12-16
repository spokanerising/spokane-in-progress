"""The Atlas card's answer, always on screen (issue 396, PR 1). On 817 S Perry St, at 390 and 1280 px, light and dark:
- Test my building and See the math open with the answer bar, its figure the same as the full answer's;
- after an edit, scrolled far down the card, the bar is still on screen and says what the edit did ("Homes 40 → 36
  moved profit on cost ... → ..."), with Undo;
- moving the same number twice is one change; moving it back drops it; Undo goes back one step; Reset all goes back
  to the design the card opened on; typed figures take commas and stay inside what the lot allows; jump links open
  their section just under the bar.
Say each number once (issue 396, PR 2), in Simple and Advanced, for townhomes for sale and walk-ups to rent:
- every number the reader can type or slide has one row on Test my building (its figure, and a slider for the top drivers);
- the building cost a sq. ft. is one figure wherever it shows (slider, Construction, its parts), this design's own;
- one Parking."""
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
def typed(pg, k, v):   # a number row's figure, typed
    pg.fill(f"#pf-n-{k}", str(v)); pg.dispatch_event(f"#pf-n-{k}", "change")
def bar(pg):
    return pg.inner_text(".pf__bar")
def changes(pg):
    s = pg.locator(".pf__chg summary")
    return int(s.inner_text().split()[0]) if s.count() else 0
TWO = "getComputedStyle(document.querySelector('.pf__left')).display !== 'contents'"   # two columns, 1,200 px and up (PR 6)
SCROLLER = f"({TWO} ? document.querySelector('.pf__left') : document.querySelector('.atlas__card'))"
def on_screen(pg, label):   # narrow: the bar pinned at the top of the card; two columns: the answer column, whatever the inputs' scroll
    r = pg.evaluate(f"""(() => {{ const b = document.querySelector('.pf__bar').getBoundingClientRect(), c = document.querySelector('.atlas__card').getBoundingClientRect();
      return [b.top - c.top, c.bottom - b.bottom, {SCROLLER}.scrollTop] }})()""")
    check(r[0] >= -1 and r[1] > 0 and r[2] > 300, f"{label}: the bar stays on screen when the inputs are scrolled {r}")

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
            pg.click(".pf__tabs [data-tab=p]"); pg.wait_for_selector(".pf__bar", state="attached")
            m0 = pg.evaluate(MARGIN)
            fig = pg.inner_text(".pf__barl b").replace("−", "-")
            check(fig == f"{m0 * 100:.1f}%" and fig.split("%")[0] in pg.inner_text(".pf__ans").replace("−", "-"), f"{label}: the bar says {fig}, as the answer does")
            check(pg.locator(".pf__did").count() == 0 and changes(pg) == 0, f"{label}: no change yet, so no change line")
            units = int(pg.get_attribute("#pf-n-units", "value"))
            # one edit, then far down the card: the answer is still on screen, with what the edit did
            typed(pg, "units", units - 4)
            m1 = pg.evaluate(MARGIN)
            two = pg.evaluate(TWO)
            check(two == (width >= 1200), f"{label}: two columns only on wide screens ({two})")
            if two:   # the answer column is beside the inputs, and the bar there shows only what changed
                g = pg.evaluate("[document.querySelector('.pf__left').getBoundingClientRect().right, document.querySelector('.pf__right').getBoundingClientRect().left, getComputedStyle(document.querySelector('.pf__barh')).display]")
                check(g[0] <= g[1] + 1 and g[2] == "none", f"{label}: inputs left, answer right {g}")
            pg.evaluate(f"{SCROLLER}.scrollTop = 1200")
            on_screen(pg, label)
            did = pg.inner_text(".pf__did").replace("−", "-")
            check(f"Homes {units} → {units - 4}" in did and f"{m0 * 100:.1f}% → {m1 * 100:.1f}%" in did and "Undo" in did, f"{label}: what the edit did: {did}")
            check(changes(pg) == 1, f"{label}: one change")
            # the same number again is still one change; another number makes two
            typed(pg, "units", units - 6)
            check(changes(pg) == 1 and f"Homes {units - 4} → {units - 6}" in pg.inner_text(".pf__did"), f"{label}: moving Homes twice is one change")
            move(pg, "costSf", 160)
            check(changes(pg) == 2 and "Building cost" in pg.inner_text(".pf__did"), f"{label}: a second number, a second change: {bar(pg)}")
            # Undo: one step back
            pg.click("[data-undo-step]")
            check(changes(pg) == 1 and pg.locator(".pf__did").count() == 0 and "cost" not in pg.evaluate("Object.keys(ProForma._state().st.ov)"), f"{label}: Undo takes back the building cost")
            # moving Homes back where it was drops the change
            typed(pg, "units", units)
            check(changes(pg) == 0 and abs(pg.evaluate(MARGIN) - m0) < 1e-9, f"{label}: Homes back where it was, no change left")
            # Reset all: the design the card opened on
            typed(pg, "size", int(pg.get_attribute("#pf-n-size", "value").replace(",", "")) - 100)
            move(pg, "costSf", 170)
            check(changes(pg) == 2, f"{label}: two changes before Reset all")
            pg.click("[data-reset-all]")
            check(changes(pg) == 0 and abs(pg.evaluate(MARGIN) - m0) < 1e-9 and pg.evaluate("Object.keys(ProForma._state().st.ov).length") == 0, f"{label}: Reset all goes back to the opening design")
            # a typed figure: commas are fine, and a design figure stays inside what the lot allows
            hi = int(pg.get_attribute("#pf-n-units", "max"))
            typed(pg, "units", "99,999")
            check(pg.evaluate("ProForma._state().st.units") == hi and pg.get_attribute("#pf-n-units", "value") == f"{hi:,}", f"{label}: typing too many homes stops at the {hi} that fit")
            if pg.locator("[data-reset-all]").count():
                pg.click("[data-reset-all]")
            # jump links open a section and bring it under the bar
            pg.click("[data-jump=c]")
            if two:   # the section comes to the top of the inputs column; the answer stays in view beside it
                pos = pg.evaluate("[document.querySelector('details[data-sec=c]').open, document.querySelector('details[data-sec=c]').getBoundingClientRect().top, document.querySelector('.pf__left').getBoundingClientRect().top, document.querySelector('.pf__answ').getBoundingClientRect().top, document.querySelector('.atlas__card').getBoundingClientRect().bottom]")
                check(pos[0] and pos[2] - 1 <= pos[1] < pos[2] + 40 and pos[3] < pos[4], f"{label}: 4 Costs opens at the top of the inputs, the answer still in view {pos}")
            else:
                pos = pg.evaluate("[document.querySelector('details[data-sec=c]').open, document.querySelector('details[data-sec=c]').getBoundingClientRect().top, document.querySelector('.pf__bar').getBoundingClientRect().bottom]")
                check(pos[0] and pos[1] >= pos[2] - 1 and pos[1] < pos[2] + 120, f"{label}: 4 Costs opens just under the bar {pos}")
                # Details: the full answer, below the bar
                pg.evaluate("document.querySelector('.atlas__card').scrollTop = 0")
                pg.click("[data-details]")
                pos = pg.evaluate("[document.querySelector('.pf__answ').getBoundingClientRect().top, document.querySelector('.pf__bar').getBoundingClientRect().bottom, document.activeElement.id]")
                check(pos[0] >= pos[1] - 1 and pos[2] == "pf-ans", f"{label}: Details shows the full answer below the bar, focused {pos}")
            if width < 640:   # phones: the bar is one line, and the jump links stay on one line too
                h = pg.evaluate("[document.querySelector('.pf__barl').getClientRects().length, document.querySelector('.pf__barl').getBoundingClientRect().height, new Set([...document.querySelectorAll('.pf__jump button')].map(b => Math.round(b.getBoundingClientRect().top))).size]")
                check(h[1] < 32 and h[2] == 1, f"{label}: one-line answer bar and jump links {h}")
            # See the math keeps the bar too
            pg.click(".pf [data-tab-go=a]"); pg.wait_for_selector(".pf__adv", state="attached")
            check(pg.locator(".pf__bar").count() == 1, f"{label}: See the math has the bar")
            check(not errs, f"{label}: no page errors {errs}")
            pg.close()

    # say each number once
    KEYS = """[...document.querySelectorAll('.pf input')].map((e) => e.closest('.pf__nr') ? (e.classList.contains('pf__nri') ? e.closest('.pf__nr').dataset.row : '') : e.dataset.k ? e.dataset.k.replace(/^ov\\./, '').replace('costSf', 'cost')
      : e.dataset.ov || e.dataset.site || (e.dataset.rentby ? 'rentBy.' + e.dataset.rentby : '') || ('pnum' in e.dataset ? 'park' : '') || (e.dataset.inc ? 'inc.' + e.dataset.inc : '')).filter(Boolean)"""
    SQFT = """['$' + document.querySelector('#pf-n-costSf').value,
      document.querySelector('[data-fold=build] .pf__fs') ? document.querySelector('[data-fold=build] .pf__fs').textContent : '',
      document.querySelector('.bp .by__say').textContent].map((t) => (/\\$(\\d[\\d,]*)(?: a sq\\. ft\\.)?$|\\$(\\d[\\d,]*) a sq\\. ft\\./.exec(t.trim()) || []).slice(1).find(Boolean))"""
    for simple in (True, False):
        for design in ("town", "walk"):
            label = f"{'Simple' if simple else 'Advanced'}, {design}"
            pg = b.new_page(viewport={"width": 1280, "height": 800})
            wire(pg, site, simple=simple)
            pg.goto(URL); pg.wait_for_function(READY, timeout=30000)
            pg.wait_for_selector("#card:not([hidden]) .pf__tabs", state="attached")
            pg.click(".pf__tabs [data-tab=p]"); pg.wait_for_selector(".pf__bar", state="attached")
            pg.click(f".pf__chip[data-type={design}]")
            if design == "walk":
                pg.click("[data-ten=rent]"); pg.evaluate("document.querySelectorAll('.pf details').forEach((d) => d.open = true)"); pg.click("[data-pper='1']")
            pg.evaluate("document.querySelectorAll('.pf details').forEach((d) => d.open = true)")
            keys = pg.evaluate(KEYS)
            twice = sorted({k for k in keys if keys.count(k) > 1})
            check(not twice and "cost" in keys, f"{label}: each number has one control: twice {twice}")
            figs = pg.evaluate(SQFT)
            m = pg.evaluate("ProForma._state().model().build")
            check(len(figs) == 3 and len(set(figs)) == 1 and int(figs[0].replace(",", "")) == round(m["total"] / m["gfa"]), f"{label}: one building cost a sq. ft. everywhere, its parts' sum: {figs}")
            folds = pg.evaluate("[...document.querySelectorAll('.pf details[data-fold] > summary .pf__ft')].map((x) => x.textContent.trim())")
            secs = pg.evaluate("[...document.querySelectorAll('.pf .pf__sxt')].map((x) => x.textContent.trim())")
            check(folds.count("Parking") == 0 and secs == ["Building", "Parking", "Incentives", "Costs", "Income", "Money and time", "Stress test"], f"{label}: seven sections in order, one Parking: {secs} {folds}")
            pg.close()
    b.close()
srv.shutdown()
print(f"test_atlas_answer: {ok} checks passed")
