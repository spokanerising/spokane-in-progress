"""A project with some buildings finished and others not (finals.py): the map's
panel and the project's page show the same line and partly filled last bar, and
the project still counts as Under Construction."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright
import pages

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

site, *_ = make_site()
path = os.path.join(site, "projects.json")
data = json.load(open(path, encoding="utf-8"))
P = data["projects"]
building = [p for p in P if p["status"] == "Under Construction" and p.get("lat")]
some, plat, none = building[:3]
some.update(units=226, homesDone=146, buildingsDone=[11, 26])
plat.update(units=6, homesDone=1)            # a short plat: its buildings aren't all known
json.dump(data, open(path, "w", encoding="utf-8"))
pages.write_all(P, site, SITE, data.get("totals"), data.get("streetViewKey"), (data.get("builtAt") or "")[:10])

READ = """(root) => {
  const at = document.querySelector(root), part = at.querySelector('.track .part');
  return {aria: at.querySelector('.track').getAttribute('aria-label'), bars: at.querySelectorAll('.track span').length,
          on: at.querySelectorAll('.track .on').length, line: at.querySelector('.track__done')?.textContent ?? null,
          bold: at.querySelector('.track__done b')?.textContent ?? null, fill: part && part.style.getPropertyValue('--done'),
          paint: part && getComputedStyle(part).backgroundImage}; }"""

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    seen = {}
    for p in (some, plat, none):
        pg.goto(f"{SITE}/?p={p['id']}")
        pg.wait_for_selector("#detail .track")
        panel = pg.evaluate(READ, "#detail")
        pg.goto(f"{SITE}/p/{p['id']}/")
        page = pg.evaluate(READ, "body")
        check(panel == page, f"the panel and the page agree: {panel} / {page}")
        check(page["bars"] == 5, page)
        seen[p["id"]] = page
    a, c, d = (seen[p["id"]] for p in (some, plat, none))
    check(a["line"] == "146 of 226 homes finished, in 11 of 26 buildings" and a["bold"] == "146 of 226", a)
    check(a["fill"] == "65%" and "65%" in a["paint"] and a["on"] == 4, a)
    check(a["aria"].endswith(a["line"]), "read aloud too")
    check(c["line"] == "1 of 6 homes finished" and c["fill"] == "17%", c)
    check(d["line"] is None and d["fill"] is None, "nothing on a project with no homes finished")
    check(not errors, f"page errors: {errors}")
    b.close()

print(f"{ok} checks passed")
