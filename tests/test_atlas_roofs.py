"""Real roofs on the Development Atlas (issue 298, LoD 2.2; atlas-roofs.js): served by a local server, with
roofs.py's files for the South Perry test tiles (made-up pyramid roofs over the real outlines).
- no roofs yet: the page works as before, with boxes;
- zoomed in: the roofs load, draw, and the boxes under them give way; out of date tiles (building count changed)
  are ignored and keep their boxes;
- "Allowed" hides roofs with the boxes; dark mode redraws them; nothing throws."""
import functools, json, os, sys, threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atlas_site import site, recs, READY, wire
from playwright.sync_api import sync_playwright
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import capacity as cap  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

class Pages(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Pages, directory=site))
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://localhost:{srv.server_address[1]}"
ring = recs["b2418"]["ring"][:-1]
cx, cy = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
URL = f"/atlas.html?c={cx},{cy}&z=17.6"
roofs_dir = os.path.join(site, "data", "roofs")   # atlas_site starts it with an empty index

def roof_tiles(stale=None):
    """A pyramid roof, 6 m up at the middle, over every outline in every capacity tile; stale: a tile whose count is off."""
    os.makedirs(roofs_dir, exist_ok=True)
    idx = json.load(open(os.path.join(site, "data", "capacity", "index.json")))
    tiles, made = [], {}
    for x, y, _ in idx["tiles"]:
        today = json.load(open(os.path.join(site, "data", "capacity", f"{x}-{y}.json"))).get("today") or []
        if not today:
            continue
        out = []
        for i, (_, packed) in enumerate(today):
            pts, px, py = [], 0, 0
            for k in range(0, len(packed), 2):
                px, py = px + packed[k], py + packed[k + 1]
                pts.append((px, py, 30))
            mx, my = round(sum(p[0] for p in pts) / len(pts)), round(sum(p[1] for p in pts) / len(pts))
            pts.append((mx, my, 60))
            verts, lx, ly = [], 0, 0
            for vx, vy, vz in pts:
                verts += [vx - lx, vy - ly, vz]
                lx, ly = vx, vy
            n = len(pts) - 1
            out.append([i, verts, [v for k in range(n) for v in (k, (k + 1) % n, n)]])
        name = f"{x}-{y}"
        json.dump({"x": x, "y": y, "of": "test", "n": len(today) + (1 if name == stale else 0), "roofs": out},
                  open(os.path.join(roofs_dir, f"{name}.json"), "w"))
        tiles.append([x, y, len(out)])
        made[name] = len(out)
    json.dump({"built": "2026-12-18", "tiles": tiles, "buildings": sum(made.values()), "withRoof": sum(made.values())},
              open(os.path.join(roofs_dir, "index.json"), "w"))
    return made

def open_page(b, scheme="light"):
    pg = b.new_page(viewport={"width": 1280, "height": 800})
    pg.problems = []
    pg.on("pageerror", lambda e: pg.problems.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and pg.problems.append(m.text))
    wire(pg, site)
    pg.emulate_media(color_scheme=scheme)
    pg.goto(BASE + URL); pg.wait_for_function(READY, timeout=30000)
    return pg

ROOFED = "atlasMap.querySourceFeatures('today').filter((f) => f.properties.r === 1).length"
TILE = "-".join(map(str, cap.tile_of(cx, cy)))

with sync_playwright() as pw:
    b = pw.chromium.launch()
    # ---- no roofs yet: boxes, as before
    pg = open_page(b)
    pg.wait_for_timeout(800)
    check(pg.evaluate("!!atlasMap.getLayer('atlas-roofs') && atlasRoofs().count() === 0"), "no roofs yet: the roof layer is there, empty")
    check(pg.evaluate(ROOFED) == 0 and pg.evaluate("atlasMap.querySourceFeatures('today').length") > 100, "and every building is a box")
    check(not pg.problems, f"no errors: {pg.problems}")
    pg.close()

    # ---- roofs for every tile, one out of date
    made = roof_tiles(stale=TILE)
    good = sum(n for k, n in made.items() if k != TILE)
    pg = open_page(b)
    pg.wait_for_function(f"atlasRoofs().count() >= {min(good, 1)}", timeout=20000)
    pg.wait_for_timeout(500)
    n = pg.evaluate("atlasRoofs().count()")
    check(0 < n <= good, f"roofs drawn from the up-to-date tiles only: {n} of {good}")
    check(not pg.evaluate(f"atlasRoofs().has('{TILE}', 0)"), "a tile whose building count changed keeps its boxes")
    check(pg.evaluate(ROOFED) > 0, "the boxes under roofs give way (r = 1, filtered out)")
    check(pg.evaluate("JSON.stringify(atlasMap.getFilter('atlas-today-own'))") == '["!=",["get","r"],1]', "the box layer leaves roofed buildings out")
    shot = lambda: pg.screenshot(clip={"x": 400, "y": 150, "width": 600, "height": 500})
    with_roofs = shot()
    pg.evaluate("atlasRoofs().show(false)"); pg.wait_for_timeout(300)
    check(shot() != with_roofs, "the roofs really draw (the map changes without them)")
    pg.evaluate("atlasRoofs().show(true)")
    pg.click(".atlas__show label:has(input[value=allowed])"); pg.wait_for_timeout(300)
    hidden = shot()
    pg.click(".atlas__show label:has(input[value=today])"); pg.wait_for_timeout(300)
    check(shot() != hidden, "Allowed hides the roofs with the boxes; Today brings them back")
    pg.evaluate("document.dispatchEvent(new Event('themechange'))"); pg.wait_for_timeout(300)
    pg.evaluate("atlasMap.jumpTo({ zoom: 15 })"); pg.wait_for_timeout(500)
    check(not pg.problems, f"no errors: {pg.problems}")
    pg.close()

    # ---- zoomed out, no roofs are fetched
    pg = b.new_page(viewport={"width": 1280, "height": 800})
    asked = []
    pg.on("request", lambda r: "/data/roofs/" in r.url and not r.url.endswith("index.json") and asked.append(r.url))
    wire(pg, site)
    pg.goto(BASE + f"/atlas.html?c={cx},{cy}&z=15"); pg.wait_for_function(READY, timeout=30000); pg.wait_for_timeout(800)
    check(asked == [], f"below zoom 16, no roof tiles load: {asked}")
    pg.close()
    b.close()

print(f"test_atlas_roofs: {ok} checks passed")
