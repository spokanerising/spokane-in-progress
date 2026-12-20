"""Wide screens (issue #65): the slim nameplate and the key card over the map.
The headline sentence, stage bar, stage key, size key and note sit in one card
at the map's top left; it folds to the stage bar, open on first visit at every width,
remembers a choice, and keeps the map's projects clear of it. Phones unchanged."""
import os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

SHOTS = os.path.join(os.path.dirname(__file__), ".shots")
os.makedirs(SHOTS, exist_ok=True)
site, _ = make_site(with_facts=True)
shutil.copy(os.path.join(REPO, "boundaries.geojson"), site)

RECT = """s => { const e = document.querySelector(s); if (!e) return null;
  const b = e.getBoundingClientRect(); return {x: b.left, y: b.top, w: b.width, h: b.height, r: b.right, b: b.bottom}; }"""

def overlap(a, b):
    return a and b and a["w"] and b["w"] and not (a["r"] <= b["x"] or b["r"] <= a["x"] or a["b"] <= b["y"] or b["b"] <= a["y"])

def load(pg, path="/"):
    pg.goto(SITE + path)
    pg.wait_for_selector(".card")
    pg.wait_for_function("typeof map !== 'undefined' && map && map.getSource('projects')")
    pg.wait_for_timeout(400)

errors = []
with sync_playwright() as pw:
    b = pw.chromium.launch()

    for w, h, want in [(1920, 1080, "open"), (1440, 900, "open"), (1280, 720, "open"), (1180, 780, "open"), (1000, 760, "open"), (870, 700, "open")]:
        pg = b.new_page(viewport={"width": w, "height": h})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site); load(pg)
        r = lambda s: pg.evaluate(RECT, s)
        mast, card, tools, inview = r(".masthead"), r("#keycard"), r(".maptools"), r("#inview")
        check(mast["h"] <= 72, f"{w}: nameplate is one slim row ({mast['h']}px)")
        check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{w}: no sideways scroll")
        check(pg.evaluate("!!document.querySelector('#keycard-body .figure') && !!document.querySelector('#keycard-body #mapkey')"), f"{w}: chart and size key in the card")
        check(pg.evaluate("keycard.dataset.open") == want, f"{w}: card {want} by default")
        check(card["y"] >= tools["b"], f"{w}: card under the map buttons")
        check(not overlap(card, inview) and not overlap(tools, inview), f"{w}: in-view count clear of the card and buttons")
        check(not overlap(card, r(".maplibregl-ctrl-top-right")), f"{w}: card clear of the zoom buttons")
        check(not overlap(card, r("#panel-toggle")), f"{w}: list tab clear of the card")
        pad = pg.evaluate("map.getPadding().left")
        room = r("#map")["w"] - (card["r"] - r("#map")["x"] + 12)
        check((pad > card["w"]) if room >= 240 else pad == 0, f"{w}: map padding beside the card when the map has room ({pad})")
        if w == 1440:
            check(w < 1024 or pg.locator(".masthead__tag").is_visible(), "tagline beside the name")
            check(pg.evaluate("document.querySelector('#mapkey .source').textContent") == "", "no second source line in the card")
            check("Source: City of Spokane" in pg.evaluate("document.getElementById('spine-source').textContent"), "note and source at the foot of the card")
            # Issue 194: three groups, under exploration apart from the pipeline.
            labels = pg.eval_on_selector_all("#keycard .spine__lbl", "els => els.map(e => e.textContent)")
            check([re.sub(r" [\d,]+$", "", t) for t in labels[:2]] == ["Under exploration", "In the pipeline"], f"the bar's groups: {labels}")
            # The opening screen's totals agree (Dec. 2026): the headline's pipeline number is the
            # bar's "In the pipeline" number, and the list's homes plus houses and ADUs make the card's total.
            num = lambda t: int(re.sub(r"\D", "", t) or 0)
            lede = pg.eval_on_selector_all("#lede b", "els => els.map(e => e.textContent)")
            check(num(labels[1]) == num(lede[0]), f"headline {lede[0]} = the bar's pipeline number {labels[1]}")
            total = num(pg.evaluate("el.countStamp.textContent"))
            note = pg.evaluate("document.getElementById('spine-source').textContent")
            m = re.search(r"include (?:([\d,]+) houses?)?(?: and )?(?:([\d,]+) ADUs?)?.*?counts only the ([\d,]+) homes", note)
            check(m, f"the note explains the list's count: {note}")
            if m:
                single = num(m.group(1) or "0") + num(m.group(2) or "0")
                tally = pg.evaluate("el.tally.textContent")
                check(num(m.group(3)) + single == total, f"list homes {m.group(3)} + {single} houses and ADUs = card {total}")
                check(m.group(3) in tally, f"the list's count matches the note: {tally}")
            check("Under exploration" in pg.locator("#spine-key").inner_text() and "Pre-application" not in pg.locator("#keycard").inner_text(),
                  "the stage is called under exploration")
            check("Developers are exploring" in pg.locator("#lede").inner_text() or "exploring" not in pg.locator("#lede").inner_text(), "the headline's wording")
            # Every stage name and its count on one line, even with four-digit counts (Dec. 2026).
            lines = pg.evaluate("""() => { document.querySelectorAll('#spine-key b').forEach((b) => { b.textContent = '1,753'; });
              const lh = parseFloat(getComputedStyle(document.querySelector('#spine-key li')).lineHeight) || 20;
              return [...document.querySelectorAll('#spine-key li')].filter((li) => li.getBoundingClientRect().height > lh * 1.5).map((li) => li.textContent); }""")
            check(not lines, f"key names wrap onto two lines: {lines}")
            pg.evaluate("drawSpine()")
            # Whole city fits beside the card, not under it.
            pg.evaluate("showWholeCity()"); pg.wait_for_timeout(1000)
            west = pg.evaluate("map.project(cityBounds()[0]).x + map.getContainer().getBoundingClientRect().left")
            check(west >= card["r"], f"whole city starts right of the card ({west} vs {card['r']})")
            pg.screenshot(path=os.path.join(SHOTS, "keycard-1440.png"))
        if w == 1000:
            check(not pg.locator(".masthead__tag").is_visible(), "1000: tagline drops")
            pg.click("#keycard-toggle"); pg.wait_for_timeout(500)
            card = r("#keycard")
            check(not pg.locator("#keycard .lede").is_visible() and not pg.locator("#keycard .measure").is_visible(), "folded: sentence and toggle hidden")
            check(pg.locator("#keycard .spine").is_visible(), "folded: the stage bar stays")
            check(card["h"] < 80, f"folded card is a strip ({card['h']}px)")
        pg.close()

    # Folding: keyboard, labels, padding, remembered across a reload.
    ctx = b.new_context(viewport={"width": 1440, "height": 900})
    pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site); load(pg)
    btn = pg.locator("#keycard-toggle")
    check(btn.get_attribute("aria-expanded") == "true" and btn.get_attribute("aria-label") == "Hide the key", "toggle labelled while open")
    btn.focus(); pg.keyboard.press("Enter"); pg.wait_for_timeout(500)
    check(pg.evaluate("keycard.dataset.open") == "closed", "Enter folds the card")
    check(btn.get_attribute("aria-expanded") == "false" and btn.get_attribute("aria-label") == "Show the key", "toggle labelled while folded")
    check(pg.evaluate("map.getPadding().left") == 0, "folded: no map padding")
    check(not pg.locator("#mapkey").is_visible(), "folded: size key hidden")
    load(pg)
    check(pg.evaluate("keycard.dataset.open") == "closed", "folded choice remembered")
    pg.locator("#keycard-toggle").click(); pg.wait_for_timeout(500)
    check(pg.evaluate("keycard.dataset.open") == "open" and pg.evaluate("map.getPadding().left") > 300, "reopens with padding")
    # Homes | Projects still works in the card.
    pg.click('#measure button[data-measure="projects"]')
    check("PROJECTS" in pg.locator("#count-stamp").inner_text().upper(), "measure toggle works in the card")
    # A map layer's key joins the card, with its credit.
    load(pg, "/?lines=historic")
    pg.wait_for_function("document.querySelector('#keycard .mapkey__lines')", timeout=8000)
    check("Layers:" in pg.evaluate("document.querySelector('#mapkey .source').textContent"), "layer credit in the card")
    ctx.close()

    # Phones: the chart rides in the list sheet, the size key on the map, no card.
    pg = b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site); load(pg)
    check(pg.evaluate("document.querySelector('.figure').closest('.panel') !== null"), "phone: chart in the list sheet")
    check(pg.evaluate("document.getElementById('mapkey').parentElement.classList.contains('mapwrap')"), "phone: size key on the map")
    check(not pg.locator("#keycard").is_visible(), "phone: no card")
    check("Source: City of Spokane" in pg.evaluate("document.querySelector('#mapkey .source').textContent"), "phone: size key keeps its source")
    # Widening the window moves them into the card.
    pg.set_viewport_size({"width": 1300, "height": 850}); pg.wait_for_timeout(600)
    check(pg.evaluate("document.getElementById('mapkey').parentElement.id") == "keycard-body", "widened: size key moves into the card")
    pg.close()

    check(not errors, errors)
    b.close()

print(f"{ok} checks passed")
