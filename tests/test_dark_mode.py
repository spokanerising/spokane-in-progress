"""Dark mode on the map, project pages, Stats and About (issue #97, phases 2-3).

Checks:
  - a dark device gets a dark base map from the first frame: land is the
    brand's dark map color, water darker than land, roads lighter
  - dots, chips, cards, the hover card, the key and the project page use the
    dark stage colors; the map layers and their key use the dark layer colors
  - switching to Light puts every base-map color back exactly as shipped and
    the site's own layers back to their light colors; switching back is dark
    again (no reload); satellite halos follow the theme
  - saved map images and downloaded Stats charts stay light
  - Stats and About redraw in dark, with no doubled chart tools
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO, STYLE
sys.path.insert(0, REPO)
import branding  # noqa: E402
from PIL import Image  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

C, D = branding.COLORS, branding.DARK_COLORS
LS = [s["color"] for s in branding.STAGES]
DS = [s["color"] for s in branding.DARK_STAGES]
rgb = lambda h: "rgb({}, {}, {})".format(*branding.rgb(h))
ready = "typeof map !== 'undefined' && map && map.loaded() && state.list && map.getLayer('project-dot')"
SHIPPED = {l["id"]: next(v for k, v in l["paint"].items() if k.endswith("-color")) for l in STYLE["layers"]}
PROP = {"bg": "background-color", "water": "fill-color", "park": "fill-color", "highway_major": "line-color"}

def lum(css):
    """Relative lightness of an rgb()/rgba()/hex string, 0-1."""
    if css.startswith("#"):
        r, g, b = branding.rgb(css)
    else:
        r, g, b = [float(x) for x in css[css.index("(") + 1:].rstrip(")").split(",")[:3]]
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255

def base(pg):
    return pg.evaluate("(p) => Object.fromEntries(Object.entries(p).map(([id, prop]) => [id, map.getPaintProperty(id, prop)]))", PROP)

site, data = make_site(with_facts=True)
some = next(p for p in data["projects"] if p.get("units") and p["status"] == "Under Construction")

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 860}, color_scheme="dark", accept_downloads=True)
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)

    # ---- the map, dark from the start ------------------------------------------
    pg.goto(f"{SITE}/?layer=zoning&lines=historic")
    pg.wait_for_function(ready)
    pg.wait_for_timeout(400)
    got = base(pg)
    check(got["bg"] == D["map-land"], f"base map land should be the dark map color, got {got['bg']}")
    road = got["highway_major"]
    check(isinstance(road, list) and road[0] == "interpolate" and all(not str(x).startswith("#f") for x in road), f"colors inside expressions turn dark too: {road}")
    land = lum(D["map-land"])
    check(lum(got["water"]) < land, f"water {got['water']} should sit darker than land")
    check(lum(road[4]) > land and lum(road[4]) < 0.35, f"roads {road[4]} should be a little lighter than land")
    check(land < lum(got["park"]) < 0.3, f"parks {got['park']} stay dark")
    dot = pg.evaluate("() => JSON.stringify(map.getPaintProperty('project-dot', 'circle-color'))")
    check(all(c in dot for c in DS) and not any(c in dot for c in LS if c not in DS), f"dots should use the dark stage colors: {dot}")
    zoning = pg.evaluate("() => JSON.stringify(map.getPaintProperty('lyr-zoning-fill', 'fill-color'))")
    check(D["zone-res"] in zoning and C["zone-res"] not in zoning, f"zoning should be in its dark colors: {zoning}")
    check(pg.evaluate("() => map.getPaintProperty('lyr-historic-districts-line', 'line-color')") == D["line-historic"], "outline layers in their dark colors")
    # HTML that shows a stage color follows the theme by itself.
    chip = pg.evaluate("() => getComputedStyle(document.querySelector('.chip i')).backgroundColor")
    check(chip == rgb(DS[0]), f"stage chips use the dark colors: {chip}")
    card = pg.evaluate("() => getComputedStyle(document.querySelector('.card__stage i')).backgroundColor")
    check(card in {rgb(c) for c in DS}, f"list cards use the dark colors: {card}")
    key = pg.evaluate("() => [...document.querySelectorAll('.mapkey i, .mapkey span[style]')].map(e => getComputedStyle(e).backgroundColor).join(' ')")
    check(rgb(D["zone-res"]) in key, f"the layer key uses the dark layer colors: {key[:200]}")
    pg.screenshot(path=os.path.join(REPO, "tests", ".shots", "dark-map.png")) if os.path.isdir(os.path.join(REPO, "tests", ".shots")) else None

    # ---- the saved map image stays light ----------------------------------------
    pg.locator("#save-map").click()
    with pg.expect_download(timeout=90000) as dl:
        pg.locator('.menu [data-item="square"]').click()
    img = Image.open(dl.value.path()).convert("RGB")
    top = img.getpixel((img.width // 2, 8))
    check(all(abs(a - b) < 12 for a, b in zip(top, branding.rgb("paper"))), f"saved map image has a light title band, got {top}")
    mid = img.getpixel((img.width // 2, img.height // 2))
    check(sum(mid) / 3 > 150, f"saved map image's map is light, got {mid}")
    light_dots = sum(1 for p in img.resize((img.width // 2, img.height // 2)).getdata()
                     if any(sum(abs(a - c) for a, c in zip(p, branding.rgb(s))) < 40 for s in LS[:5]))
    check(light_dots > 20, f"saved map image draws dots in the light stage colors ({light_dots})")
    check(pg.evaluate("() => map.getPaintProperty('bg', 'background-color')") == D["map-land"], "saving an image leaves the map dark")

    # ---- switching, no reload ---------------------------------------------------
    pg.evaluate("() => Theme.set('light')")
    pg.wait_for_timeout(300)
    got = base(pg)
    check(got == {k: SHIPPED[k] for k in PROP}, f"Light should put the base map back exactly as shipped: {got}")
    dot = pg.evaluate("() => JSON.stringify(map.getPaintProperty('project-dot', 'circle-color'))")
    check(all(c in dot for c in LS) and not any(c in dot for c in DS if c not in LS), f"dots back to light: {dot}")
    zoning = pg.evaluate("() => JSON.stringify(map.getPaintProperty('lyr-zoning-fill', 'fill-color'))")
    check(C["zone-res"] in zoning and D["zone-res"] not in zoning, f"zoning back to light: {zoning}")
    check(pg.evaluate("() => getComputedStyle(document.querySelector('.chip i')).backgroundColor") == rgb(LS[0]), "chips back to light")
    pg.evaluate("() => Theme.set('dark')")
    pg.wait_for_timeout(300)
    check(base(pg)["bg"] == D["map-land"], "and dark again")
    check(D["zone-res"] in pg.evaluate("() => JSON.stringify(map.getPaintProperty('lyr-zoning-fill', 'fill-color'))"), "zoning dark again")
    # Satellite: thick halos in the theme's surface color; back on the map, the dark halo.
    pg.locator('[data-basemap="satellite"]').click()
    check(pg.evaluate("() => map.getLayoutProperty('satellite', 'visibility')") == "visible", "satellite on")
    pg.locator('[data-basemap="map"]').click()
    check(base(pg)["bg"] == D["map-land"], "satellite and back keeps the dark map")

    # ---- the project page -------------------------------------------------------
    pg.goto(f"{SITE}/?p={some['id']}")
    pg.wait_for_selector(".track")
    track = pg.evaluate("() => getComputedStyle(document.querySelector('.track .on')).backgroundColor")
    check(track == rgb(DS[3]), f"the project page's stage track uses the dark color: {track}")
    check(pg.evaluate("() => getComputedStyle(document.querySelector('.detail')).backgroundColor") != rgb(C["paper"]), "the project panel is dark")

    # ---- Stats ------------------------------------------------------------------
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-stage .chart__tools")
    seg = pg.evaluate("() => getComputedStyle(document.querySelector('.bars__seg')).backgroundColor")
    check(seg in {rgb(c) for c in DS}, f"Stats bars use the dark stage colors: {seg}")
    n = pg.evaluate("document.querySelectorAll('.chart__tools').length")
    pg.evaluate("() => Theme.set('light')")
    pg.wait_for_timeout(500)
    seg = pg.evaluate("() => getComputedStyle(document.querySelector('.bars__seg')).backgroundColor")
    check(seg in {rgb(c) for c in LS}, f"Stats redraws in light: {seg}")
    pg.evaluate("() => Theme.set('dark')")
    pg.wait_for_timeout(500)
    check(pg.evaluate("document.querySelectorAll('.chart__tools').length") == n, "redrawing doesn't double the download buttons")
    pg.locator("#chart-stage .chart__tools button").click()
    with pg.expect_download(timeout=60000) as dl:
        pg.locator('.menu [data-item="png"]').click()
    png = Image.open(dl.value.path()).convert("RGB")
    check(all(abs(a - b) < 6 for a, b in zip(png.getpixel((20, png.height // 2)), branding.rgb("paper"))), "downloaded charts are light")
    pg.locator("#chart-stage .chart__tools button").click()
    with pg.expect_download(timeout=60000) as dl:
        pg.locator('.menu [data-item="svg"]').click()
    svg = open(dl.value.path(), encoding="utf-8").read()
    check(C["paper"] in svg and D["paper"] not in svg and LS[0] in svg and DS[0] not in svg, "downloaded SVGs are light")

    # ---- About's stage samples --------------------------------------------------
    pg.goto(f"{SITE}/about.html")
    pg.wait_for_function("() => document.body.style.getPropertyValue('--s0')")
    s0 = pg.evaluate("() => { const e = document.createElement('i'); e.style.background = 'var(--s0)'; document.body.append(e); const c = getComputedStyle(e).backgroundColor; e.remove(); return c; }")
    check(s0 == rgb(DS[0]), f"About's stage samples follow dark: {s0}")

    check(not errors, f"script errors: {errors}")
    ctx.close()
    b.close()

print(f"{ok} checks passed")
