"""Map layers (issue #5, PR 2): the Layers panel (the filters' checklist
parts), one shaded layer at a time, any number of outlines, the address bar,
the map key, the hover card, satellite view, phones, and saved map images
with a layer legend. Uses the real files in layers/."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, SHOTS, REPO
from playwright.sync_api import sync_playwright
from PIL import Image
sys.path.insert(0, REPO)
import branding

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

os.makedirs(SHOTS, exist_ok=True)
site, data = make_site()
ready = "typeof map !== 'undefined' && map && map.loaded() && state.list && layerMeta && !document.getElementById('layers').hidden"
vis = "(id) => map.getLayer(id) ? map.getLayoutProperty(id, 'visibility') : 'missing'"
C = branding.COLORS

def near(px, hexcolor, tol=30):
    rgb = tuple(int(hexcolor[i:i + 2], 16) for i in (1, 3, 5))
    return sum(abs(a - b) for a, b in zip(px[:3], rgb)) < tol

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    pg = ctx.new_page(); errors = []; console = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and console.append(m.text))
    wire(pg, site)
    pg.goto(SITE + "/"); pg.wait_for_function(ready)

    # Everything off at load: no layer drawn, no layer files fetched, plain key.
    check(pg.evaluate("state.shade === null && state.lines.size === 0"), "layers start off")
    check(pg.evaluate("Object.keys(layerFiles).length") == 0, "no layer file fetched before one is turned on")
    check(pg.locator("#mapkey .mapkey__layer, #mapkey .mapkey__lines").count() == 0, "key has no layer legend")
    check(pg.locator("#layers-count").is_hidden(), "no count on the button")

    # The panel: the filter checklist's parts, radio rows for shading, grouped checkboxes for outlines.
    pg.locator("#layers > summary").click()
    panel = pg.locator("#layers-panel")
    pg.wait_for_selector('#layers-panel input[name="shade"]', state="attached")
    check(panel.is_visible(), "panel opens")
    check(panel.locator('input[name="shade"]').count() == 13, f"13 shaded layers ({panel.locator('input[name=shade]').count()})")
    check(panel.locator("input[data-line]").count() == 12, "ten outline layers, plus houses and ADUs (issue 123)")
    heads = [h.strip() for h in panel.locator(".layersect__head > span:first-child").all_text_contents()]
    check(heads == ["New homes", "Places", "Rules and incentives", "Getting around", "Who lives here", "Environment", "History"], heads)
    check(panel.locator("details.layersect[open]").count() == 0, "every section starts closed: a short list of headings")
    check(panel.locator("input[data-line-group]").count() == 0, "no all-outlines boxes")
    pg.evaluate("document.querySelectorAll('#layers-panel details.layersect').forEach((d) => { d.open = true; })")
    check(panel.locator('input[name="shade"][value="density"], input[name="shade"][value="year-built"]').count() == 0, "trimmed Census measures gone")
    check(panel.locator(".picker__item").count() >= 20, "built from picker parts")
    check(panel.locator('input[name="shade"][value=""]').count() == 0 and panel.locator('input[name="shade"]:checked').count() == 0, "no 'No shading' row; nothing ticked")
    pr = panel.bounding_box(); mr = pg.locator("#map").bounding_box()
    check(pr["y"] + pr["height"] <= mr["y"] + mr["height"] + 1, "panel stays inside the map")
    pg.screenshot(path=f"{SHOTS}/layers-panel.png")

    # Wildfire (issue #56): DNR's draft hazard shading and the WUI outline.
    panel.locator('input[name="shade"][value="wildfire"]').check()
    pg.wait_for_function(f"({vis})('lyr-wildfire-hazard-fill') === 'visible'")
    check("layer=wildfire" in pg.url, pg.url)
    key = pg.locator("#mapkey").inner_text()
    check("Wildfire hazard" in key and "(draft)" not in key.split("Layers:")[0] and all(w in key for w in ("Very low", "Moderate", "Very high")), key[:200])
    check("Washington DNR draft hazard map" in pg.locator("#mapkey .source").inner_text(), "DNR draft credit")
    panel.locator('input[data-line="wui"]').check()
    pg.wait_for_function(f"({vis})('lyr-wui-line') === 'visible'")
    check("lines=wui" in pg.url and "Wildland-urban interface" in pg.locator("#mapkey").inner_text(), "WUI outline and key")
    check(pg.evaluate("layerFiles.wui.then(d => d.features.every(f => ['interface', 'intermix'].includes(f.properties.kind)))"), "WUI kinds")
    pg.screenshot(path=f"{SHOTS}/layers-wildfire.png")
    panel.locator('input[data-line="wui"]').uncheck()
    panel.locator('[data-layer-off="shade"]').click()
    pg.wait_for_function(f"({vis})('lyr-wildfire-hazard-fill') === 'none' && ({vis})('lyr-wui-line') === 'none'")

    # Places (#106): neighborhoods and council districts, from boundaries.geojson.
    panel.locator('input[data-line="hoods"]').check()
    panel.locator('input[data-line="districts"]').check()
    pg.wait_for_function(f"({vis})('lyr-neighborhoods-line') === 'visible' && ({vis})('lyr-council-districts-line') === 'visible'")
    check("lines=hoods,districts" in pg.url, pg.url)
    check(pg.evaluate("layerFiles.neighborhoods.then(d => d.features.length)") >= 20, "neighborhoods loaded")
    check(pg.evaluate("layerFiles['council-districts'].then(d => d.features.map(f => f.properties.name).sort().join())") == "District 1,District 2,District 3", "three districts")
    key = pg.locator("#mapkey").inner_text()
    check("Neighborhood councils" in key and "City Council districts" in key and "City of Spokane" in pg.locator("#mapkey .source").inner_text(), key[:200])
    words = pg.evaluate("areaLines([{source:'lyr-neighborhoods',properties:{name:'Logan'}},{source:'lyr-council-districts',properties:{name:'District 1'}}]).join(' | ')")
    check("Logan</b> neighborhood" in words and "City Council <b>District 1" in words, words)
    pg.screenshot(path=f"{SHOTS}/layers-places.png")
    panel.locator('input[data-line="hoods"]').uncheck(); panel.locator('input[data-line="districts"]').uncheck()
    pg.wait_for_function(f"({vis})('lyr-neighborhoods-line') === 'none' && state.lines.size === 0")

    # High-performance transit lines (issue 106): open solid, planned dashed.
    # Until layers.py writes hpt.geojson on GitHub, a stand-in file.
    import json as _json
    fake = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"route": "1", "name": "City Line", "status": "open", "note": "Bus rapid transit"},
         "geometry": {"type": "LineString", "coordinates": [[-117.45, 47.655], [-117.40, 47.66]]}},
        {"type": "Feature", "properties": {"route": "25", "name": "Division Street BRT", "status": "planned", "note": "Planned"},
         "geometry": {"type": "LineString", "coordinates": [[-117.411, 47.66], [-117.411, 47.72]]}}]}
    pg.route("**/layers/hpt.geojson", lambda r: r.fulfill(status=200, content_type="application/json", body=_json.dumps(fake)))
    pg.evaluate("layerMeta.hpt = { file: 'hpt.geojson' }; document.getElementById('layers').open = false")
    pg.locator("#layers > summary").click(); pg.wait_for_selector('#layers-panel input[data-line="hpt"]:not([disabled])', state="attached")
    panel.locator('input[data-line="hpt"]').check()
    pg.wait_for_function(f"({vis})('lyr-hpt-line') === 'visible' && ({vis})('lyr-hpt-line2') === 'visible'")
    check(pg.evaluate("JSON.stringify(map.getFilter('lyr-hpt-line2'))") == '["==",["get","status"],"planned"]', "planned lines on their own layer")
    check(pg.evaluate("map.getPaintProperty('lyr-hpt-line2', 'line-dasharray') !== undefined"), "planned lines dashed")
    key = pg.locator("#mapkey").inner_text()
    check("Rapid transit, open" in key and "Rapid transit, planned" in key and pg.locator("#mapkey .mapkey__line.is-dashed").count() >= 1, key[:200])
    words = pg.evaluate("areaLines([{source:'lyr-hpt',properties:{name:'Division Street BRT',status:'planned',note:'Planned'}}]).join()")
    check("Division Street BRT</b> · planned" in words, words)
    pg.screenshot(path=f"{SHOTS}/layers-hpt.png")
    panel.locator('input[data-line="hpt"]').uncheck()
    pg.wait_for_function(f"({vis})('lyr-hpt-line') === 'none' && state.lines.size === 0")

    # Health disparities, tree canopy and summer heat (issue 106), in Risk.
    # Until layers.py writes ehd.geojson and trees.geojson on GitHub, stand-ins.
    sq = lambda x, y: {"type": "Polygon", "coordinates": [[[x, y], [x + .02, y], [x + .02, y + .02], [x, y + .02], [x, y]]]}
    fake_ehd = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"geoid": "53063002500", "name": "Census tract 25", "rank": 9, "impacted": True}, "geometry": sq(-117.43, 47.65)},
        {"type": "Feature", "properties": {"geoid": "53063004400", "name": "Census tract 44", "rank": 3}, "geometry": sq(-117.41, 47.65)}]}
    fake_trees = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"geoid": "530630025001", "canopy": 0.06, "heat": 7.4}, "geometry": sq(-117.43, 47.67)},
        {"type": "Feature", "properties": {"geoid": "530630044002", "canopy": 0.41, "heat": -5.2}, "geometry": sq(-117.41, 47.67)}]}
    pg.route("**/layers/ehd.geojson", lambda r: r.fulfill(status=200, content_type="application/json", body=_json.dumps(fake_ehd)))
    pg.route("**/layers/trees.geojson", lambda r: r.fulfill(status=200, content_type="application/json", body=_json.dumps(fake_trees)))
    pg.evaluate("""layerMeta.ehd = { file: 'ehd.geojson', draft: true, measures: { rank: { breaks: [2, 4, 6, 8] } } };
      layerMeta.trees = { file: 'trees.geojson', vintage: '2026', measures: { canopy: { breaks: [0.1, 0.2, 0.3, 0.4] }, heat: { breaks: [-6, -2, 2, 6] } } };
      document.getElementById('layers').open = false""")
    pg.locator("#layers > summary").click(); pg.wait_for_selector('#layers-panel input[name="shade"][value="canopy"]:not([disabled])', state="attached")
    env = panel.locator('details.layersect[data-sect="Environment"]')
    check(env.locator('input[name="shade"]').evaluate_all("els => els.map(e => e.value).join()") == "canopy,heat,wildfire,ehd", "Environment: canopy, heat, wildfire, health disparities")
    panel.locator('input[name="shade"][value="ehd"]').check()
    pg.wait_for_function(f"({vis})('lyr-ehd-fill') === 'visible'")
    check("layer=ehd" in pg.url, pg.url)
    check(pg.evaluate("layerFiles.ehd.then(d => d.features.map(f => f.properties.c_rank).join())") == "4,1", "ranks 9 and 3 in classes 4 and 1")
    key = pg.locator("#mapkey").inner_text()
    check("Environmental health disparities" in key and "1 (least) to 10 (most)" in key and "Washington DOH (draft)" in key, key[:300])
    words = pg.evaluate("areaLines([{source:'lyr-ehd',properties:{geoid:'53063002500',name:'Census tract 25',rank:9,impacted:true}}]).join()")
    check("Census tract 25" in words and "9 of 10" in words and "highly impacted" in words, words)
    panel.locator('input[name="shade"][value="canopy"]').check()
    pg.wait_for_function(f"({vis})('lyr-trees-fill') === 'visible' && ({vis})('lyr-ehd-fill') === 'none'")
    check(pg.evaluate("JSON.stringify(map.getPaintProperty('lyr-trees-fill', 'fill-color'))").startswith('["match",["get","c_canopy"]'), "trees colored by canopy")
    key = pg.locator("#mapkey").inner_text()
    check("Tree canopy" in key and "40%" in key and "American Forests (2026)" in key, key[:300])
    check("41%" in pg.evaluate("areaLines([{source:'lyr-trees',properties:{geoid:'530630044002',canopy:0.41,heat:-5.2}}]).join()"), "canopy hover")
    panel.locator('input[name="shade"][value="heat"]').check()
    pg.wait_for_function("JSON.stringify(map.getPaintProperty('lyr-trees-fill', 'fill-color')).includes('c_heat')")
    check(pg.evaluate("layerFiles.trees.then(d => d.features.map(f => f.properties.c_heat).join())") == "4,1", "heat classes either side of average")
    key = pg.locator("#mapkey").inner_text()
    check("Summer heat" in key and "+6°" in key and "−6°" in key, key[:300])
    check("+7°" in pg.evaluate("areaLines([{source:'lyr-trees',properties:{geoid:'530630025001',canopy:0.06,heat:7.4}}]).join()"), "heat hover")
    pg.screenshot(path=f"{SHOTS}/layers-heat.png")
    panel.locator('[data-layer-off="shade"]').click()
    pg.wait_for_function(f"({vis})('lyr-trees-fill') === 'none' && state.shade === null")

    # One shaded layer: rent burden.
    panel.locator('input[name="shade"][value="rent-burden"]').check()
    pg.wait_for_function(f"({vis})('lyr-tracts-fill') === 'visible'")
    check("layer=rent-burden" in pg.url, pg.url)
    check(pg.evaluate("JSON.stringify(map.getPaintProperty('lyr-tracts-fill', 'fill-color'))").startswith('["match",["get","c_rentBurden"]'), "tracts colored by rent burden")
    check(pg.evaluate("JSON.stringify(map.getFilter('lyr-tracts-hatch'))") == '["==",["get","lr_rentBurden"],1]', "hatch follows the measure")
    check(pg.locator("#layers-count").inner_text() == "1", "button counts 1")
    check(pg.locator("#mapkey .ramp span").count() == 5 and pg.locator("#mapkey .ramp__ticks span").count() == 4, "key: 5-step ramp, 4 ticks")
    check("Renters paying 30%+" in pg.locator("#mapkey").inner_text() and "Census Bureau" in pg.locator("#mapkey .source").inner_text(), "key title and Census credit")
    # Classes: every tract has one, and they spread across all five.
    classes = pg.evaluate("layerFiles.tracts.then(d => d.features.map(f => f.properties.c_rentBurden))")
    check(len(classes) >= 50 and set(classes) >= {0, 1, 2, 3, 4}, f"five classes used {sorted(set(classes))}")
    # Switching measure replaces it (one at a time).
    panel.locator('input[name="shade"][value="zoning"]').check()
    pg.wait_for_function(f"({vis})('lyr-zoning-fill') === 'visible' && ({vis})('lyr-tracts-fill') === 'none'")
    check(pg.locator("#mapkey .mapkey__cats li").count() == 5, "zoning key: five families")
    panel.locator('input[name="shade"][value="growth"]').check()
    pg.wait_for_function(f"({vis})('lyr-tracts-fill') === 'visible' && ({vis})('lyr-zoning-fill') === 'none'")
    check("+25%" in pg.locator("#mapkey .ramp__ticks").inner_text(), "population change uses its fixed classes")

    # Outlines: any number, grouped like the building-type filter.
    panel.locator('input[data-line="historic"]').check()
    panel.locator('input[data-line="oz"]').check()
    pg.wait_for_function(f"({vis})('lyr-historic-districts-line') === 'visible' && ({vis})('lyr-oz2-line') === 'visible'")
    check("lines=historic,oz" in pg.url, pg.url)
    check(pg.locator("#mapkey .mapkey__lines li").count() == 2 and pg.locator("#layers-count").inner_text() == "3", "two outlines in the key; 3 on")
    n_oz = pg.evaluate("state.onMap.filter(p => p.oz2 === true).length")
    tagged = pg.evaluate("state.projects.some(p => p.oz2 !== undefined)")
    check(panel.locator('[data-layer-n="oz"]').inner_text() == (str(n_oz) if tagged else ""), "Opportunity Zone count: tagged projects, blank before the build tags them")
    check(panel.locator('[data-layer-n="mfte"]').inner_text() == "", "no count for MFTE (it covers the whole city)")
    for k in ("mfte", "qct", "centers"):
        panel.locator(f'input[data-line="{k}"]').check()
    pg.wait_for_function(f"({vis})('lyr-mfte-line') === 'visible' && ({vis})('lyr-qct-line') === 'visible'")
    check(pg.evaluate("state.lines.size") == 5, "five outlines on")
    check(panel.locator('[data-sect-on="Rules and incentives"]').inner_text() == "5 on", "section counts what's on")
    check(panel.locator("[data-layer-off]").count() == 6, "an off button for each layer that's on")
    # The top bar stays in view when the panel is scrolled to the bottom (issue 106).
    panel.evaluate("p => { p.scrollTop = p.scrollHeight; }")
    pg.wait_for_timeout(100)
    tb = panel.locator("[data-layers-top]").bounding_box(); pb = panel.bounding_box()
    check(abs(tb["y"] - pb["y"]) <= 2, f"top bar sticks to the top {tb} {pb}")
    pg.screenshot(path=f"{SHOTS}/layers-on.png")
    # Off buttons: one outline, then the shading.
    panel.locator('[data-layer-off="line:qct"]').click()
    pg.wait_for_function(f"({vis})('lyr-qct-line') === 'none' && !state.lines.has('qct')")
    shade_now = pg.evaluate("state.shade")
    panel.locator('[data-layer-off="shade"]').click()
    pg.wait_for_function("state.shade === null")
    # Picking the shading that's on turns it off; picking it again turns it back on.
    panel.locator(f'input[name="shade"][value="{shade_now}"]').scroll_into_view_if_needed()
    panel.locator(f'input[name="shade"][value="{shade_now}"]').click()
    pg.wait_for_function(f"state.shade === '{shade_now}'")
    panel.locator(f'input[name="shade"][value="{shade_now}"]').click()
    pg.wait_for_function("state.shade === null")
    check(not panel.locator(f'input[name="shade"][value="{shade_now}"]').is_checked(), "second tap unticks it")
    panel.locator(f'input[name="shade"][value="{shade_now}"]').focus(); pg.keyboard.press(" ")
    pg.wait_for_function(f"state.shade === '{shade_now}'")
    pg.keyboard.press(" ")
    pg.wait_for_function("state.shade === null")
    panel.locator(f'input[name="shade"][value="{shade_now}"]').click()
    panel.locator('input[data-line="qct"]').check()
    pg.wait_for_function(f"state.shade === '{shade_now}' && state.lines.size === 5")

    # The hover card says what's under the pointer, in words.
    words = pg.evaluate("""() => {
      const s = activeShade();
      const tract = { source: 'lyr-tracts', properties: { name: 'Census tract 35', popChange: 0.123, c_popChange: 3, lr_popChange: 1 } };
      const hd = { source: 'lyr-historic-districts', properties: { name: "Browne's Addition" } };
      const mf = { source: 'lyr-mfte', properties: { name: 'Spokane Targeted Investment Area', terms: '8, 12 or 20 years', area: 'STIA' } };
      return areaLines([tract, hd, mf, hd]).join(' | ');
    }""")
    check("Census tract 35" in words and "+12%" in words and "less reliable" in words, words)
    check("Browne&#39;s Addition</b> Local Historic District" in words and words.count("Browne") == 1 and "8, 12 or 20 years" in words, words)

    # Filters still work with layers on, and Clear filters leaves the layers alone.
    before = pg.evaluate("state.list.length")
    pg.locator("#status-chips button").first.click()
    pg.wait_for_function(f"state.list.length !== {before}")
    pg.locator("#clear-filters").click()
    pg.wait_for_function(f"state.list.length === {before}")
    check(pg.evaluate("state.shade") == "growth" and pg.evaluate("state.lines.size") == 5, "clearing filters keeps layers")

    # Satellite: shading lightens; the switch back restores it.
    pg.keyboard.press("Escape")
    pg.locator('.basemap [data-basemap="satellite"]').click()
    check(pg.evaluate("map.getPaintProperty('lyr-tracts-fill', 'fill-opacity')") == 0.5, "lighter over satellite")

    # Saved image: still works, with a taller band holding the layer legend.
    pg.locator("#save-map").click()
    with pg.expect_download(timeout=30000) as dl:
        pg.locator('.menu [data-item="landscape"]').click()
    img = Image.open(dl.value.path()).convert("RGB"); img.save(f"{SHOTS}/layers-export.jpg")
    check(img.size == (1200, 630), img.size)
    band = img.crop((0, int(630 - pg.evaluate("exportBand().bottom") * 1.2), 1200, 630))
    px = list(band.getdata())
    check(any(near(p, C["line-oz"], 40) for p in px) and any(near(p, C["layer-loss"], 25) for p in px), "legend swatches drawn in the band")
    check(pg.evaluate("exportBand().bottom") > 78, "band grows for the legend")
    check(pg.evaluate("map.getLayoutProperty('satellite', 'visibility')") == "visible", "visible map still satellite")
    check(pg.locator(".maplibregl-map").count() == 1, "hidden copy removed")
    pg.locator('.basemap [data-basemap="map"]').click()
    check(pg.evaluate("map.getPaintProperty('lyr-tracts-fill', 'fill-opacity')") == 0.62, "back to plain opacity")

    # Turn all off.
    pg.locator("#layers > summary").click()
    panel.locator("[data-layers-clear]").click()
    pg.wait_for_function(f"({vis})('lyr-tracts-fill') === 'none' && ({vis})('lyr-oz2-line') === 'none'")
    check("layer=" not in pg.url and "lines=" not in pg.url and pg.locator("#layers-count").is_hidden(), "all off, address clean")
    check(pg.locator("#mapkey .mapkey__layer, #mapkey .mapkey__lines").count() == 0, "key back to plain")
    # Keyboard: Escape closes and returns focus to the button.
    panel.locator('input[name="shade"][value="redlining"]').focus()
    pg.keyboard.press("Escape")
    check(not pg.evaluate("document.getElementById('layers').open") and pg.evaluate("document.activeElement.matches('#layers > summary')"), "Escape closes, focus back")

    # A shared link opens with its layers on.
    pg.goto(SITE + "/?layer=redlining&lines=transit,centers,nonsense"); pg.wait_for_function(ready)
    pg.wait_for_function(f"({vis})('lyr-holc-fill') === 'visible' && ({vis})('lyr-transit-fill') === 'visible' && ({vis})('lyr-centers-line') === 'visible'")
    check(pg.evaluate("[...state.lines].sort().join()") == "centers,transit", "unknown layer keys ignored")
    check(pg.locator("#mapkey .mapkey__cats li").count() == 4 and "Mapping Inequality" in pg.locator("#mapkey .source").inner_text(), "HOLC key and credit")
    check("layer=redlining" in pg.url and "lines=centers,transit" in pg.url, pg.url)
    pg.goto(SITE + "/?layer=bogus"); pg.wait_for_function(ready)
    check(pg.evaluate("state.shade") is None, "bogus layer ignored")

    # No layers folder (a fresh copy, or a failed fetch): no button, nothing breaks.
    pg.route(f"{SITE}/layers/meta.json", lambda r: r.fulfill(status=404, body="nope"))
    pg.goto(SITE + "/?layer=zoning"); pg.wait_for_function("map && map.loaded() && state.list")
    pg.wait_for_timeout(300)
    check(pg.evaluate("!map.getLayer('lyr-zoning-fill')"), "no meta, no zoning")
    # Houses and ADUs (issue 123) don't need the layers folder, so the button stays, offering only them.
    pg.locator("#layers > summary").click()
    pg.wait_for_selector('#layers-panel input[data-line="houses"]', state="attached")
    offered = pg.evaluate("[...document.querySelectorAll('#layers-panel input[data-line], #layers-panel input[name=shade]:not([value=\"\"])')].filter((i) => !i.disabled).map((i) => i.dataset.line || i.value)")
    check(offered == ["houses", "adus", "hoods", "districts"], f"no meta: only New homes and Places on offer ({offered})")
    pg.unroute(f"{SITE}/layers/meta.json")

    check(not errors, errors)
    bad = [c for c in console if "hatch" in c or "lyr-" in c or "layer" in c.lower()]
    check(not bad, bad)

    # The Designations dropdown: designated areas (OR) and MFTE areas, from the build's tags.
    P = data["projects"]
    flt = "typeof map !== 'undefined' && map && map.loaded() && map.getSource('projects') && state.list"
    if any("oz2" in p for p in P):
        pg.goto(SITE + "/?desig=historic"); pg.wait_for_function(flt)
        check(pg.evaluate("state.list.length") == sum(1 for p in P if p.get("historicDistrict")), "historic district filter")
        pg.goto(SITE + "/?desig=oz,qct"); pg.wait_for_function(flt)
        check(pg.evaluate("state.list.length") == sum(1 for p in P if p.get("oz2") or p.get("qct")), "OZ or QCT")
        check("Opportunity Zone" in pg.evaluate("filtersInWords()"), pg.evaluate("filtersInWords()"))
        pg.goto(SITE + "/?desig=unlisted"); pg.wait_for_function(flt)
        check(pg.evaluate("state.list.length") == sum(1 for p in P if not (p.get("historicDistrict") or p.get("oz2") or p.get("qct"))), "none of these")
        pg.goto(SITE + "/?mfte=stia"); pg.wait_for_function(flt)
        check(pg.evaluate("state.list.length") == sum(1 for p in P if p.get("mfteArea") == "STIA"), "MFTE Targeted Investment Area")
        check("mfte=stia" in pg.url, pg.url)
        pg.locator("#more-filters").click() if not pg.locator('.picker[data-picker="desig"] summary').is_visible() else None
        pg.locator('.picker[data-picker="desig"] summary').click()
        pg.wait_for_selector('.picker[data-picker="desig"][open] .picker__item')
        heads = pg.locator('.picker[data-picker="desig"] .picker__item--head').all_inner_texts()
        check(heads == ["Designated areas", "MFTE (tax exemption) areas"], heads)
        check("could use the Multi-Family Tax Exemption" in pg.locator('.picker[data-picker="desig"] .picker__panel').inner_text(), "MFTE note")
        pg.screenshot(path=f"{SHOTS}/layers-desig-filter.png")
        pg.keyboard.press("Escape")

    # Project details: designated areas as tags under The site (#88), only where they apply.
    hd = next((p for p in P if p.get("historicDistrict")), None)
    if hd:
        pg.goto(SITE + f"/?p={hd['id']}"); pg.wait_for_function(flt)
        pg.wait_for_selector("#pfull .pfull__body")   # full details load with the panel (issue 164 follow-up)
        pg.wait_for_selector(".detail .ptags")
        tags = pg.locator("#site .ptags").inner_text()
        check("Historic district" in tags and hd["historicDistrict"] in tags, tags)
        check(("MFTE" in tags) == bool(hd.get("mfteArea")), "MFTE tag when in an MFTE area")
        if hd.get("mfteArea"):
            want = "MFTE-eligible: 8, 12 or 20 years" if hd["mfteArea"] == "STIA" else "MFTE-eligible: 12 or 20 years"
            check(want in tags and ("Targeted Investment Area" in tags) == (hd["mfteArea"] == "STIA"), f"MFTE tag says eligible, and which terms {tags}")
            bar = pg.eval_on_selector("#site .ptags li:has(.gloss[data-gloss=mfte])", "e => getComputedStyle(e).borderLeftColor")
            check(bar == "rgb(35, 85, 140)", f"MFTE tag in the map layer's blue {bar}")
        check(("Opportunity Zone" in tags) == bool(hd.get("oz2")) and ("Qualified Census Tract" in tags) == bool(hd.get("qct")), "OZ/QCT tags only when true")
        check(pg.locator("#site .ptags .gloss").count() >= 1, "tags open the glossary")
        check(pg.locator("#neighborhood dt", has_text="Census tract").count() == 1, "Census tract under The neighborhood")
    plain = next((p for p in P if p.get("tract") and not p.get("historicDistrict") and not p.get("oz2") and not p.get("qct")
                  and not p.get("mfteArea") and not p.get("wui") and (p.get("fireHazard") or 0) < 2), None)
    if plain:
        pg.goto(SITE + f"/?p={plain['id']}"); pg.wait_for_function(flt)
        pg.wait_for_selector("#pfull .pfull__body")
        pg.wait_for_selector("#pfull .specs dt")
        check(pg.locator(".detail .ptags").count() == 0, "no tags when no designation applies")
    import project_facts
    check(project_facts.tract_name("53063002502") == "Tract 25.02" and project_facts.tract_name("53063003500") == "Tract 35", "tract names")

    # Stats: the two charts from the layer files, with their downloads.
    pg.goto(SITE + "/stats.html"); pg.wait_for_selector("#chart-tracts .bars__row")
    t = pg.locator("#chart-desig .chart__title").inner_text()
    check(t.startswith("Opportunity Zones cover ") and "% of the city and hold " in t, t)
    check(pg.locator("#chart-desig .bars__row").count() == 5 and "% of the city’s land" in pg.locator("#chart-desig").inner_text(), "designation rows with land shares")
    check(pg.locator("#chart-tracts .bars__row").count() >= 5 and "poorer two-fifths" in pg.locator("#chart-tracts .chart__title").inner_text(), "tract fifths, by income first")
    # Incentives received (issue 139): a row per program and MFTE term, the
    # share of homes with any, and a link to each on the map.
    inc = [p for p in P if p.get("incentives")]
    def on(prog, term="any"):
        return [p for p in P if any(e["program"] == prog and (term == "any" or (e.get("term") or None) == term) for e in p.get("incentives") or [])]
    homes = lambda ps: sum(p["units"] for p in ps if isinstance(p.get("units"), int) and p["units"] > 0)
    want_rows = [x for x in (on("mfte", 8), on("mfte", 12), on("mfte", 20), on("mfte", None), on("p2p"), on("conversion")) if x]
    check(pg.locator("#chart-incentives .bars__row").count() == len(want_rows), "a row per program and term with projects")
    pct = round(100 * homes(inc) / max(1, homes(P)))
    check(pg.locator("#chart-incentives .chart__title").inner_text() == f"{pct}% of the homes on this map come with a tax break",
          pg.locator("#chart-incentives .chart__title").inner_text())
    check(pg.locator("#chart-incentives .bars__row", has_text="Parking 2 People").locator(".bars__value > b").first.inner_text() == f"{homes(on('p2p')):,}", "P2P homes")
    check(f"{homes(on('mfte')):,} homes" in pg.locator("#chart-incentives .bars__group").inner_text(), "MFTE header totals every term")
    check("Lowest-income fifth" in pg.evaluate("CHARTS.tracts.rows.map(r => r.label).join('|')"), "tract chart data download")
    pg.locator("#chart-tracts [data-ctl='tract'][data-value='burden']").click()
    check("Most rent-burdened fifth" in pg.evaluate("CHARTS.tracts.rows.map(r => r.label).join('|')") and "rent-burdened" in pg.locator("#chart-tracts .chart__title").inner_text(), "the switch shows rent burden (issue 110)")
    # Stats without layer files: the two charts step aside, the rest still draws.
    pg.route(f"{SITE}/layers/**", lambda r: r.fulfill(status=404, body="no"))
    pg.goto(SITE + "/stats.html"); pg.wait_for_selector("#chart-type .bars__row")
    check(pg.locator("#chart-tracts").is_hidden() and not pg.evaluate("'tracts' in CHARTS"), "no layers, no tract chart")
    check(pg.locator("#chart-desig .bars__row").count() == 5, "designations still come from the projects' own tags")
    pg.unroute(f"{SITE}/layers/**")
    # About: the layer vintages.
    pg.goto(SITE + "/about.html"); pg.wait_for_function("document.getElementById('asof-tracts').textContent.length > 0")
    check("2020–2024" in pg.locator("#asof-tracts").inner_text() and pg.locator("#limit-layers").count() == 1, "About sources and limits")

    # Phones: the button fits beside the map's controls, the panel fits the screen.
    m = b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
    m.on("pageerror", lambda e: errors.append(str(e)))
    wire(m, site); m.goto(SITE + "/"); m.wait_for_function(ready)
    btn = m.locator("#layers > summary").bounding_box()
    zoom = m.locator(".maplibregl-ctrl-top-right").bounding_box()
    check(btn["x"] + btn["width"] <= zoom["x"] - 4, f"Layers button clear of the zoom buttons {btn} {zoom}")
    tools = m.locator(".maptools").bounding_box()
    check(tools["x"] + tools["width"] <= zoom["x"] - 4, f"map tools clear of the zoom buttons {tools} {zoom}")
    # The smallest phones keep the icon and count; the name stays for screen readers.
    s = b.new_page(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True, device_scale_factor=2)
    wire(s, site); s.goto(SITE + "/"); s.wait_for_function(ready)
    t2 = s.locator(".maptools").bounding_box(); z2 = s.locator(".maplibregl-ctrl-top-right").bounding_box()
    check(t2["x"] + t2["width"] <= z2["x"] - 4, f"360px: tools clear of zoom {t2} {z2}")
    check(s.evaluate("document.getElementById('layers').querySelector('summary').getAttribute('aria-label')") == "Layers", "name kept for screen readers")
    s.close()
    m.locator("#layers > summary").tap()
    m.wait_for_selector('#layers-panel input[name="shade"]', state="attached")
    check(m.locator("#layers-panel details.layersect[open]").count() == 0, "phones: sections start closed")
    m.locator('#layers-panel details[data-sect="Who lives here"] summary').tap()
    m.locator('#layers-panel input[name="shade"][value="income"]').tap()
    m.wait_for_function(f"({vis})('lyr-tracts-fill') === 'visible'")
    r = m.locator("#layers-panel").bounding_box()
    check(r["x"] >= 0 and r["x"] + r["width"] <= 390, f"panel fits the phone {r}")
    check(m.evaluate("document.documentElement.scrollWidth") <= 390, "no sideways scroll")
    m.screenshot(path=f"{SHOTS}/layers-phone.png")
    mb = m.locator("#map").bounding_box()
    m.locator("#map").tap(position={"x": mb["width"] - 15, "y": mb["height"] * 0.55}, force=True)   # outside the panel (and above the list sheet): closes it
    m.wait_for_timeout(300)
    check(not m.evaluate("document.getElementById('layers').open"), "tap outside closes the panel")
    m.screenshot(path=f"{SHOTS}/layers-phone-key.png")
    check(not errors, errors)
    b.close()

print(f"{ok} checks passed")
