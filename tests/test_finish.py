"""Fit and finish: one menu and one left edge on every page, a news picture
that fails gives way to its date tile, and the map says so when nothing matches."""
import os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, load_data, SITE, REPO
sys.path.insert(0, REPO)
import pages  # noqa: E402
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

site, _ = make_site(with_facts=False)
data = load_data()
P = data["projects"]
pages.write_all(P[:3], site, SITE, data.get("totals"), None, "2026-12-01")
INFO = ["about.html", "corrections.html", "glossary.html", "latest.html", "stats.html", "use-the-data.html", "privacy.html", "404.html"]
for f in INFO:
    shutil.copy(os.path.join(REPO, f), site)

# ---- one menu, in the same order, on every page
def menu(path):
    nav = re.search(r'<nav class="(?:pagenav|masthead__nav)".*?</nav>', open(path).read(), re.S).group(0)
    return re.findall(r"<a [^>]*>([^<]+)</a>", nav)
WANT = ["Map", "Latest", "Atlas", "Stats", "About", "Glossary"]
project_page = os.path.join(site, "p", P[0]["id"], "index.html")
for f in [os.path.join(REPO, x) for x in INFO + ["index.html", "atlas.html", "atlas-methods.html", "charts/index.html"]] + [project_page]:
    check(menu(f) == WANT, f"{f}: {menu(f)}")

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    wire(pg, site)
    # ---- headlines start under the logo, or beside the contents sidebar
    left = "s => Math.round(document.querySelector(s).getBoundingClientRect().left)"
    for path in ["/" + f for f in INFO] + [f"/p/{P[0]['id']}/"]:
        pg.goto(SITE + path)
        logo, hed = pg.evaluate(left, ".lockup__img"), pg.evaluate(left, "main h1")
        side = pg.evaluate("document.body.classList.contains('tocpage')")
        check(hed == logo + (326 if side else 0), f"{path}: the headline is at {hed}, the logo at {logo}")
    # ---- a news picture that fails gives way to the story's date
    pg.evaluate("""() => { document.querySelector("main").insertAdjacentHTML("beforeend",
      '<a class="pnews__art"><img src="/no-such-picture.jpg" alt=""><span class="pnews__tile" hidden>Aug 27</span></a>'); }""")
    pg.wait_for_selector(".pnews__tile", state="visible")
    check(pg.locator(".pnews__art img").count() == 0, "the broken picture is gone")
    # ---- nothing matches
    pg.goto(SITE + "/")
    pg.wait_for_function("typeof map !== 'undefined' && map && map.loaded() && state.list && state.list.length > 0")
    pg.fill("#search", "zzzz")
    pg.wait_for_function("document.getElementById('inview').textContent === 'No matching projects'")
    check(True, "not 'All 0 projects in view'")
    b.close()
print(f"finish: {ok} checks passed")
