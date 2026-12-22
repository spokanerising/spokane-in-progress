"""Combine lots on the Development Atlas page (issue 331, step 1 and 4's map), on 177 real South Perry lots:
- a lot's card offers "Combine with lots next door"; the tool and the zoning rules load only then
- the lots next door are listed as buttons (keyboard and phone), and a tap on the map adds or removes a lot
- Separately / Together swaps the picked lots' blocks for the joined site's, in 3D
- the table's Separately column is the sum of the lots' own cards, Together is atlas-combine.js's answer
- corner touches and lots across a street are refused with a reason; undo, clear, and removing a lot work
- the address bar carries the lots and the view, and reopening that link rebuilds the same site; a lot gone from
  the map is left out with a note
- closing goes back to the plain map; a single lot's card is unchanged; phones and dark mode show it all, no sideways scroll."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atlas_site import site, recs, READY, wire, SITE
from playwright.sync_api import sync_playwright

ok = 0


def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1


r = recs["b2511"]                       # 1608 E 9th Ave, R1; 1604 and 1614 either side
c = r["ring"][0]
LOT = f"/atlas.html?lot=b2511&ll={c[0]},{c[1]}"
r100 = lambda x: f"{round(x / 100) * 100:,}"   # noqa: E731
SOURCES = """(() => { const b = atlasMap.getSource('blocks')._data.features, l = atlasMap.getSource('lots')._data.features;
  return { joined: b.filter((f) => f.properties.id === 'joined').length, ids: [...new Set(b.map((f) => f.properties.id))],
           outline: l.some((f) => f.properties.id === 'joined') }; })()"""
errors = []

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={"width": 1280, "height": 900})
    pg.on("pageerror", lambda e: errors.append(str(e)))
    asked = []
    pg.on("request", lambda q: asked.append(q.url))
    wire(pg, site, simple=True)
    pg.goto(SITE + LOT)
    pg.wait_for_function(READY, timeout=30000)
    pg.wait_for_selector("#card:not([hidden]) [data-cmb=start]")
    check(not any("atlas-combine.js" in u or "zoning-rules.json" in u for u in asked), "nothing extra loads until Combine is asked for")
    single = pg.inner_text("#card")
    pg.wait_for_selector("#card.pf-on", timeout=60000)
    card_homes = pg.evaluate("ProForma._state().st.units")   # what 1608 E 9th's own card opens on
    pg.click("[data-cmb=start]")
    pg.wait_for_selector(".cmb__next")
    check(any("atlas-combine.js" in u for u in asked) and any("zoning-rules.json" in u for u in asked), "the tool and the rules load on the first Combine")
    nxt = pg.eval_on_selector_all(".cmb__next [data-cmb=add]", "bs => bs.map((b) => b.dataset.id)")
    check("b2512" in nxt and "b2510" in nxt, f"the lots either side are offered as buttons: {nxt}")
    check(pg.locator(".cmb__lots li").count() == 1, "one lot picked to start")
    check("b2418" not in nxt and len(nxt) <= 8, "only lots that share a lot line are offered")
    # Add one from the keyboard: focus the button, press Enter.
    pg.focus(".cmb__next [data-id=b2512]")
    pg.keyboard.press("Enter")
    pg.wait_for_selector(".cmb__t")
    pg.click(".cmb__next [data-id=b2510]")
    pg.wait_for_function("document.querySelectorAll('.cmb__lots li').length === 3")
    got = pg.evaluate("""(async () => { const P = new URLSearchParams(location.search); return { lots: P.get('lots'), lot: P.get('lot'), view: P.get('view') }; })()""")
    check(got["lots"] == "b2511,b2512,b2510" and not got["lot"] and not got["view"], f"the address carries the lots: {got}")
    text = pg.inner_text("#card")
    check("3 lots on E 9th" in text and "sq ft together" in text, "headline and joined size")
    sep = sum(recs[i]["floorAreaSqFt"] for i in ("b2510", "b2511", "b2512"))
    cells = pg.eval_on_selector_all(".cmb__t tbody tr", "rs => rs.map((r) => [...r.children].map((c) => c.innerText.trim()))")
    fa = next(x for x in cells if x[0].startswith("Floor area"))
    check(fa[1] == r100(sep), f"Separately is the sum of the three cards: {fa[1]} vs {r100(sep)}")
    tog = int(fa[2].replace(",", ""))
    check(tog > round(sep, -2), f"Together allows more: {tog} vs {sep}")
    check(fa[3].startswith("+") and fa[3].endswith("%"), f"change in percent: {fa[3]}")
    check("Why it changes." in text and "lot lines between them" in text, "it says why")
    # The money (step 4): Separately is the three lots' own cards added up; a higher price for all three lowers Together's profit.
    pg.wait_for_selector(".cmb__mt", timeout=60000)
    money = {r[0]: r[1:] for r in pg.eval_on_selector_all(".cmb__mt tbody tr", "rs => rs.map((r) => [...r.children].map((c) => c.innerText.trim()))")}
    parts = pg.evaluate("atlasCombo().money.r.parts.map((x) => x.homes)")
    check(set(money) >= {"Homes", "Cost per home", "Profit", "Pencils"}, f"the money rows: {list(money)}")
    check(int(money["Homes"][0]) == sum(parts) and parts[0] == card_homes, f"Separately's homes are the lots' own cards added up: {money['Homes'][0]}, {parts}, card {card_homes}")
    land = int(pg.get_attribute("[data-cmb-in=price]", "placeholder").replace(",", ""))
    check(land > 0 and "priced as its own card prices it" in pg.inner_text("#card"), "the price for all the lots starts at the lots' own prices")
    profit0 = money["Profit"][1]
    pg.fill("[data-cmb-in=price]", str(land * 2))
    pg.dispatch_event("[data-cmb-in=price]", "change")
    pg.wait_for_function(f"(() => {{ const t = document.querySelector('.cmb__mt'); return t && !t.innerText.includes({profit0!r}); }})()", timeout=60000)
    check("together uses your" in pg.inner_text("#card"), "a price for all the lots is used for Together")
    pg.fill("[data-cmb-in=price]", "")
    pg.dispatch_event("[data-cmb-in=price]", "change")
    pg.wait_for_selector(".cmb__mt", timeout=60000)
    # A lot nothing fits on is named and still paid for; one sale recorded on two lots counts once (both made up here).
    check(pg.locator(".cmb__idle").count() == 0, "every lot takes a design: no note about one that doesn't")
    pg.evaluate("""(() => { const P = ProForma, was = P.joined; window.wasJoined = was;
      P.joined = (lots, w, o) => was(lots.map((p, i) => Object.assign({}, p, i === 0 ? { floorAreaSqFt: 0, footprintSqFt: 0 }
        : { bldgSqFt: 1400, bldgHomes: 1, salePrice: 900000, saleYear: 2025 })), w, o).then((r) => Object.assign(r, { split: ["mfte", "tif"], guess: ["b2512"] })); })()""")
    pg.fill("[data-cmb-in=join]", "20000")
    pg.dispatch_event("[data-cmb-in=join]", "change")
    pg.wait_for_selector(".cmb__idle", timeout=60000)
    text = pg.inner_text("#card")
    check("No design fits 1608 E 9th by itself." in text and "both ways pay for the same lots" in text, "the lot nothing fits on is named, with what it costs")
    check("1608 E 9th, nothing built" in text, "and it stays in Separately's list")
    check("the same $900,000 sale in 2025 on 1604 E 9th and 1614 E 9th, so it counts once" in text, "one sale on two lots is explained")
    check("The line for the property tax exemption and traffic fees runs between" in text and "no land value for 1604 E 9th" in text, "a line between the lots and a missing value are explained")
    a = pg.evaluate("atlasCombo().money.r.apart")
    pg.evaluate("(() => { ProForma.joined = wasJoined; })()")
    check(a["of"] == 3 and a["homes"] == sum(pg.evaluate("atlasCombo().money.r.parts.map((x) => x.homes)")), "Separately still counts all three lots")
    pg.fill("[data-cmb-in=join]", "")
    pg.dispatch_event("[data-cmb-in=join]", "change")
    pg.wait_for_function("document.querySelector('.cmb__mt') && !document.querySelector('.cmb__idle')", timeout=60000)
    s = pg.evaluate(SOURCES)
    check(s["joined"] >= 1 and s["outline"] and not {"b2510", "b2511", "b2512"} & set(s["ids"]), "Together: the joined site's blocks replace the three lots'")
    check(pg.evaluate("JSON.stringify(atlasMap.getFilter('atlas-sel'))") == '["==",["get","id"],"joined"]', "the joined site is highlighted")
    pg.click("[data-cmb=view][data-view=apart]")
    pg.wait_for_function("document.querySelector('[data-view=apart]').getAttribute('aria-pressed') === 'true'")
    s = pg.evaluate(SOURCES)
    check(s["joined"] == 0 and {"b2510", "b2511", "b2512"} <= set(s["ids"]), "Separately: each lot's own blocks again")
    check("view=apart" in pg.url, "the view is in the address")
    check(pg.evaluate("document.activeElement.dataset.view") == "apart", "focus stays on the button pressed")
    # Reload the link: the same site comes back.
    link = pg.url
    pg.goto(link)
    pg.wait_for_function(READY, timeout=30000)
    pg.wait_for_selector(".cmb__t")
    cells2 = pg.eval_on_selector_all(".cmb__t tbody tr", "rs => rs.map((r) => [...r.children].map((c) => c.innerText.trim()))")
    check(cells2 == cells, "the shared link rebuilds the same comparison")
    check(pg.get_attribute("[data-view=apart]", "aria-pressed") == "true", "and the same view")
    # Remove the middle lot: the two left don't touch.
    pg.click(".cmb__lots [data-id=b2511]")
    pg.wait_for_selector(".cmb__why[role=status]")
    check("share a lot line" in pg.inner_text("#card") and pg.locator(".cmb__t").count() == 0, "taking out the lot between: refused, with a reason")
    pg.click("[data-cmb=undo]")
    pg.wait_for_selector(".cmb__t")
    check(pg.locator(".cmb__lots li").count() == 3, "undo brings it back")
    pg.click("[data-cmb=clear]")
    pg.wait_for_function("!document.querySelector('.cmb__lots')")
    check("lots=" not in pg.url, "clear empties the list and the link")
    pg.click("[data-cmb=undo]")
    pg.wait_for_selector(".cmb__t")
    # A tap on the map removes a picked lot (its own lot polygon under the joined site).
    pg.click("[data-cmb=view][data-view=together]")
    pg.evaluate("""(() => { const f = atlasMap.querySourceFeatures('lots').find((f) => f.properties.id === 'b2510');
      const r = f.geometry.coordinates[0], m = r.slice(0, -1).reduce((a, q) => [a[0] + q[0] / (r.length - 1), a[1] + q[1] / (r.length - 1)], [0, 0]);
      atlasMap.jumpTo({ center: m, zoom: 18, pitch: 0 }); return null; })()""")
    pg.wait_for_timeout(800)
    box = pg.locator("#map").bounding_box()
    pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    pg.wait_for_function("document.querySelectorAll('.cmb__lots li').length === 2")
    check("b2510" not in pg.url.split("lots=")[1].split("&")[0], "a tap on a picked lot removes it")
    pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    pg.wait_for_function("document.querySelectorAll('.cmb__lots li').length === 3")
    ok += 1   # a second tap adds it back
    # Close: the plain map again.
    pg.click("[data-cmb=close]")
    pg.wait_for_function("document.getElementById('card').hidden")
    s = pg.evaluate(SOURCES)
    check(not s["outline"] and s["joined"] == 0 and "lots=" not in pg.url, "closing drops the joined site and the link")
    # A single lot's card is unchanged apart from the button.
    pg.goto(SITE + LOT)
    pg.wait_for_function(READY, timeout=30000)
    pg.wait_for_selector("#card:not([hidden]) [data-cmb=start]")
    check(pg.inner_text("#card") == single, "after closing, the lot's own card reads as it did")
    # A link with a lot that's gone, and a corner-only pair.
    pg.goto(SITE + f"/atlas.html?lots=b2511,b2512,nope&ll={c[0]},{c[1]}")
    pg.wait_for_function(READY, timeout=30000)
    pg.wait_for_selector(".cmb__t")
    check("no longer on the map" in pg.inner_text("#card") and pg.locator(".cmb__lots li").count() == 2, "a lot gone from the map is left out, and the card says so")
    pg.goto(SITE + f"/atlas.html?lots=b2511,b2418&ll={c[0]},{c[1]}")
    pg.wait_for_function(READY, timeout=30000)
    pg.wait_for_selector(".cmb__why[role=status]")
    check(pg.locator(".cmb__t").count() == 0, "lots that don't share a lot line get a reason, no numbers")
    check(not errors, f"no page errors: {errors}")

    # Phone, dark mode: the sheet holds it all; nothing scrolls sideways.
    ph = br.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    ph.on("pageerror", lambda e: errors.append(str(e)))
    wire(ph, site, simple=True)
    ph.add_init_script("try { localStorage.setItem('theme', 'dark') } catch (e) {}")
    ph.goto(SITE + f"/atlas.html?lots=b2511,b2512,b2510&ll={c[0]},{c[1]}")
    ph.wait_for_function(READY, timeout=30000)
    ph.wait_for_selector(".cmb__t")
    check(ph.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "phone: no sideways scroll")
    check(ph.evaluate("(() => { const c = document.getElementById('card'); return c.scrollWidth <= c.clientWidth + 1; })()"), "phone: the table fits the sheet")
    sizes = ph.eval_on_selector_all(".cmb__lots button, .cmb__next button, .cmb__seg button", "bs => bs.map((b) => b.getBoundingClientRect()).map((r) => Math.min(r.width, r.height))")
    check(min(sizes) >= 24, f"phone: buttons are big enough to tap: {min(sizes)}")
    check(not errors, f"no page errors on the phone: {errors}")
    br.close()

print(f"test_atlas_combine_page: {ok} checks passed")
