"""Search (issues #52-#55): word-by-word matching, street abbreviations, permit
and parcel numbers, the "/" key, suggestions, developer and architect filters
and pages, and search misses fading on the map. Also names.py."""
import json, os, sys, tempfile, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import make_site, wire, SITE, SHOTS
from playwright.sync_api import sync_playwright
import names, pages

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# ---- names.py ---------------------------------------------------------------
def proj(i, dev=None, arch=None):
    f = [{"label": "Developer", "value": dev, "kind": "text"}] if dev else []
    f += [{"label": "Architect", "value": arch, "kind": "text"}] if arch else []
    return {"id": f"p{i}", "name": f"P{i}", "fields": f, "status": "Applied", "units": 10}
ps = [proj(1, "The Inland Group, LLC"), proj(2, "Inland Group"), proj(3, "inland group llc", "Evan Verduin/Trek Architecture"),
      proj(4, arch="Trek Architecture"), proj(5, arch="Bernardo Wills"), proj(6, arch="Bernardo Wills Architects")]
n = names.add(ps, aliases=names.load_aliases(os.path.join(os.path.dirname(__file__), "..", "data", "names.json")))
inland = {x["name"] for p in ps[:3] for x in p["people"] if x["role"] == "Developer"}
check(len(inland) == 1, f"one name for three Inland Group spellings: {inland}")
check(ps[2]["people"][1:] == [{"role": "Architect", "name": "Evan Verduin", "slug": "evan-verduin"},
                              {"role": "Architect", "name": "Trek Architecture", "slug": "trek-architecture"}], ps[2]["people"])
check(ps[4]["people"][0]["name"] == "Bernardo Wills Architects", "names.json alias")
check(n == 4, f"four distinct names: {n}")
d = names.directory(ps)
check(len(d["trek-architecture"]["projects"]) == 2 and len(d["evan-verduin"]["projects"]) == 1, "directory")
root = tempfile.mkdtemp()
pages.write_all(ps, root=root, origin="https://x.test")
check(os.path.isfile(f"{root}/by/trek-architecture/index.html") and not os.path.exists(f"{root}/by/evan-verduin"), "pages for 2+ projects only")
by = open(f"{root}/by/trek-architecture/index.html").read()
check('href="/?who=trek-architecture"' in by and "location.replace" not in by and "2 housing projects by Trek Architecture" in by, "by page opens on the map and describes")
check("https://x.test/by/trek-architecture/" in open(f"{root}/sitemap.xml").read(), "sitemap lists by pages")

# ---- in the browser ---------------------------------------------------------
site, data = make_site()
P = data["projects"]
def params(page): return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(page.url).query))
def fresh(ctx, query=""):
    page = ctx.new_page()
    wire(page, site)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{SITE}/{query}")
    page.wait_for_function("typeof map !== 'undefined' && map && map.loaded() && map.getSource('projects') && state.list")
    return page, errors
def type_in(page, text):
    page.fill("#search", "")
    page.locator("#search").press_sequentially(text, delay=5)
    page.wait_for_timeout(120)
def ids(page): return set(page.evaluate("state.list.map(p => p.id)"))

with_permit = next(p for p in P if p.get("permitNumbers"))
with_parcel = next(p for p in P if p.get("parcelId"))
east = next(p for p in P if " E " in f" {p.get('address', '')} ")
multi = max(names.directory(P).items(), key=lambda kv: len(kv[1]["projects"]))
who_slug, who = multi[0], multi[1]

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1440, "height": 900})
    page, errors = fresh(ctx)

    # #52: more fields, word order, abbreviations
    type_in(page, with_permit["permitNumbers"][0].lower())
    check(with_permit["id"] in ids(page), "permit number finds its project")
    type_in(page, with_permit["permitNumbers"][0][1:9])
    check(with_permit["id"] in ids(page), "part of a permit number finds it")
    type_in(page, with_parcel["parcelId"])
    check(with_parcel["id"] in ids(page), "parcel number finds its project")
    words = with_permit["name"].split()
    if len(words) >= 2:
        type_in(page, f"{words[-1]} {words[0]}")
        check(with_permit["id"] in ids(page), "words in any order")
    num, street = east["address"].split(" E ", 1)
    type_in(page, f"{num.split()[-1]} east {street.split()[0]}")
    check(east["id"] in ids(page), f"'east' matches 'E': {east['address']}")
    type_in(page, "district 2")
    check(ids(page) == {p["id"] for p in P if p.get("councilDistrict") == 2}, "district 2")
    type_in(page, "zzqx")
    check(page.evaluate("state.list.length") == 0, "nonsense finds nothing")

    # #55: search misses fade on the map, matches keep their color
    type_in(page, words[0])
    feats = page.evaluate("map.getSource('projects')._data.features.map(f => [f.id, f.properties.faded])")
    shown = ids(page)
    check(len(feats) == len(P), f"every project stays on the map: {len(feats)}")
    check(all(fd == (i not in shown) for i, fd in feats), "exactly the misses are faded")
    page.screenshot(path=f"{SHOTS}/search-faded.png")
    page.fill("#search", ""); page.locator("#search").dispatch_event("input")
    check(page.evaluate("map.getSource('projects')._data.features.every(f => !f.properties.faded)"), "nothing faded without a search")

    # "/" focuses the box
    page.locator("body").click(position={"x": 5, "y": 5})
    page.keyboard.press("/")
    check(page.evaluate("document.activeElement.id") == "search", "/ focuses search")

    # #53: suggestions, grouped, keyboard
    type_in(page, who["name"].split()[0])
    check(page.locator("#search-suggest").is_visible(), "suggestions open")
    check(page.get_attribute("#search", "aria-expanded") == "true", "aria-expanded")
    heads = page.locator(".suggest__head").all_inner_texts()
    check(any("DEVELOPERS" in h.upper() for h in heads), f"groups: {heads}")
    page.screenshot(path=f"{SHOTS}/search-suggest.png")
    opts = page.locator("[role=option]").all_inner_texts()
    target = next(i for i, t in enumerate(opts) if t.startswith(who["name"]))
    for _ in range(target + 1):
        page.keyboard.press("ArrowDown")
    check(page.get_attribute("#search", "aria-activedescendant") == f"sg-{target}", "arrow moves the highlight")
    page.keyboard.press("Enter")
    check(params(page).get("who") == who_slug, params(page))
    check(ids(page) == {p["id"] for p in who["projects"]}, "who filter narrows to their projects")
    check(page.locator(".pill", has_text=who["name"]).count() == 1, "By pill")
    check(page.locator("#search-suggest").is_hidden() and page.input_value("#search") == "", "picking closes and clears")
    check(who["name"] in page.title(), page.title())
    page.locator(".pill", has_text=who["name"]).click()
    check("who" not in params(page) and page.evaluate("state.list.length") == len(P), "pill clears who")

    # a neighborhood suggestion applies the filter
    hood = next(p["neighborhoodCouncil"] for p in P if p.get("neighborhoodCouncil"))
    type_in(page, hood)
    page.locator("[role=option]", has_text=hood).first.dispatch_event("mousedown")
    check(params(page).get("hood") and page.input_value("#search") == "", f"hood applied: {params(page)}")
    page.evaluate("clearFilters()")

    # an address offers Near; picking it geocodes
    type_in(page, "10 N Post St")
    first = page.locator("[role=option]").first.inner_text()
    check(first.startswith("Projects near 10 N Post St"), first)
    page.keyboard.press("ArrowDown"); page.keyboard.press("Enter")
    page.wait_for_function("state.near")
    check(params(page).get("near", "").startswith("47.6576"), params(page))
    page.evaluate("clearFilters()")

    # a project suggestion opens it; Escape closes the list only
    type_in(page, with_permit["name"])
    page.keyboard.press("Escape")
    check(page.locator("#search-suggest").is_hidden() and page.input_value("#search") != "", "Escape closes, keeps text")
    page.keyboard.press("ArrowDown")
    check(page.locator("#search-suggest").is_visible(), "arrow reopens")
    page.locator("[role=option]", has_text=with_permit["name"]).first.dispatch_event("mousedown")
    check(params(page).get("p") == with_permit["id"], "project suggestion opens it")

    # #54: developer link on a project page
    page.evaluate("clearFilters()")
    pid = who["projects"][0]["id"]
    page.evaluate(f"select({json.dumps(pid)}, true)")
    page.wait_for_selector("#pfull .pfull__body")   # the name is under Who's behind it (issue 231)
    link = page.locator(f'#detail a[data-who="{who_slug}"]').first
    link.scroll_into_view_if_needed()
    check(link.is_visible(), "developer/architect name is a link")
    link.click()
    check(params(page).get("who") == who_slug and page.locator("#detail").is_hidden(), "link filters and closes the project")

    # a shared ?who= link; an unknown one is ignored
    p2, e2 = fresh(ctx, f"?who={who_slug}")
    check(p2.evaluate("state.list.length") == len(who["projects"]), "?who= link")
    p3, e3 = fresh(ctx, "?who=nobody-at-all")
    check(p3.evaluate("state.list.length") == len(P) and "who" not in params(p3), "unknown who ignored")

    # phones: the list fits the screen
    ph = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pp, ep = fresh(ph)
    pp.evaluate("Sheets.set ? Sheets.set('full') : null")
    pp.locator("#search").focus()
    type_in(pp, who["name"].split()[0])
    box = pp.locator("#search-suggest").bounding_box()
    check(box and box["x"] >= 0 and box["x"] + box["width"] <= 390, f"suggestions fit a phone: {box}")
    pp.screenshot(path=f"{SHOTS}/search-suggest-phone.png")

    check(not (errors + e2 + e3 + ep), f"page errors: {errors + e2 + e3 + ep}")
    b.close()

print(f"{ok} checks passed")
