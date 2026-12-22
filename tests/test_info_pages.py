"""Stats, About and Glossary as three pages (issue #30).

Every page has the same four-item nav with the current page marked; the map
links to all three. Old links into the combined page (about.html#g-…,
#h-charts, #h-data) land on the page that has that part now, and About's own
sections stay put. Stats draws its numbers and charts; About fills in the
live unit-count limit and its stage list from glossary.json; Glossary lists
every term with jump links to each group. Nothing runs off a phone screen."""
import json, os, sys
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
GLOSS = json.load(open(os.path.join(REPO, "glossary.json")))
PAGES = {"latest.html": "Latest", "stats.html": "Stats", "about.html": "About", "glossary.html": "Glossary"}
NAV = ["Map", "Latest", "Atlas", "Stats", "About", "Glossary"]

site, data = make_site(with_facts=False)
missing = sum(1 for p in data["projects"] if not (p.get("units") or 0) > 0)
with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)

    # ---- the nav, on every page -----------------------------------------------
    for f, name in PAGES.items():
        pg.goto(f"{SITE}/{f}")
        links = pg.locator(".pagenav a")
        check([links.nth(i).text_content().strip() for i in range(links.count())] == NAV, f"{f}: nav is {NAV}")
        check(pg.locator('.pagenav a[aria-current="page"]').text_content().strip() == name, f"{f}: {name} is marked current")
        check(pg.locator("title").inner_text().startswith(name), f"{f}: title starts with {name}")
        check(pg.locator('link[rel="canonical"]').get_attribute("href").endswith("/" + f[:-5]), f"{f}: canonical (no .html: Cloudflare redirects it)")
    nf = open(os.path.join(REPO, "404.html")).read()
    for href in ('href="/latest"', 'href="/stats"', 'href="/about"', 'href="/glossary"'):
        check(href in nf, f"404 nav has {href}")

    # ---- Stats ----------------------------------------------------------------
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#stats .stat")
    # Three key numbers (#110): the pipeline, under construction, and the
    # 2046 target's pace once its files load.
    # (test_housing_target.py checks the third, which needs the city's totals.)
    pg.wait_for_selector("#chart-quarter .chart__tools")
    check(pg.locator("#stats .stat").count() == 2 + pg.locator("#target:not([hidden])").count(), "two or three big numbers")
    check("homes in the permit pipeline" in pg.locator("#stats").inner_text() and "middle housing" not in pg.locator("#stats").inner_text(), "no middle-housing tile")
    for c in ["flow", "top", "type", "middle", "size", "hood", "quarter"]:
        check(pg.locator(f"#chart-{c} .chart__title").count() == 1, f"chart {c} drawn")
        check(pg.locator(f"#chart-{c} .chart__tools button").count() == 1, f"chart {c} has its download")
    check([pg.locator(f"#{s} figure.chart").count() > 0 for s in ("pipeline", "what", "where", "context", "time")] == [True] * 5, "five sections hold the charts")
    jump = pg.eval_on_selector_all(".jumpbar a", "els => els.map(a => a.getAttribute('href'))")
    check(len([h for h in jump if h.startswith("#")]) == 7 and all(pg.locator(h).count() == 1 for h in jump if h.startswith("#")), "the jump bar's links all land")
    check([h for h in jump if not h.startswith("#")] == ["/charts/"], "and the last goes to the chart builder (issue 217)")
    check(not any("Source:" in t for t in pg.locator("figure.chart .source").all_inner_texts()), "chart notes on the page leave the source to the foot")
    check("City of Spokane permit records" in pg.locator(".notes").inner_text() and "as of" in pg.locator(".notes").inner_text(), "About these numbers gives the source and date")
    check("Data as of" in pg.locator("#asof").inner_text(), "Stats says when the data is from")
    check(pg.locator("#download").is_visible(), "the CSV download is on Stats")
    check(pg.locator('a[href="/about#h-limits"]').count() == 1 and pg.locator('a[href="/about#h-differ"]').count() == 1,
          "Stats points to the limits and to why the numbers differ")
    check("leave out" not in pg.locator("#dek").inner_text(), "the dek no longer promises the limits")
    pg.screenshot(path=os.path.join(SHOTS, "stats.png"), full_page=True)

    # ---- About ----------------------------------------------------------------
    pg.goto(f"{SITE}/about.html")
    pg.wait_for_function("document.getElementById('asof').textContent.includes('Data as of')")
    order = pg.evaluate("[...document.querySelectorAll('main h2')].map(h => h.id)")
    check(order[:2] == ["h-how", "h-limits"], f"limits come right after how it works: {order}")
    check(pg.locator("#h-limits ~ #h-differ, section:has(#h-limits) #h-differ").count() == 1, "why the numbers differ sits in the limits section")
    if missing:
        check(pg.locator("#limit-units strong").inner_text().startswith(f"{missing:,} project"), "live count of projects with no units")
    # Data notes (issue #39): dated, newest first, and dates and codes stay plain.
    import datetime
    dates = pg.evaluate("[...document.querySelectorAll('#notes dt')].map(d => d.textContent.trim())")
    def note_date(d):  # AP style: "Nov. 27, 2026", "Sept. 3, 2027", "June 3, 2027"
        d = d.replace("Sept.", "Sep.").replace(".", "")
        for f in ("%b %d, %Y", "%B %d, %Y"):
            try:
                return datetime.datetime.strptime(d, f)
            except ValueError:
                pass
        raise AssertionError(f"data note date not understood: {d!r} (write it like Nov. 27, 2026)")
    parsed = [note_date(d) for d in dates]
    check(len(parsed) >= 1 and parsed == sorted(parsed, reverse=True), f"data notes dated, newest first: {dates}")
    check(pg.locator("#notes dd").count() == len(dates), "a note for every date")
    check(pg.locator("#notes dt b.num, #notes a b.num").count() == 0, "note dates and citations aren't bolded as figures")
    stages = next(g for g in GLOSS["groups"] if g["id"] == "stages")["terms"]
    pg.wait_for_function("document.querySelectorAll('#stage-list dt').length > 0")
    dts = pg.locator("#stage-list dt")
    check(dts.count() == len(stages), "every stage listed")
    check(pg.locator("#stage-list dd").first.inner_text() == stages[0]["definition"].replace("'", "’") or
          pg.locator("#stage-list dd").first.inner_text() == stages[0]["definition"], "stage text comes from glossary.json")
    dot = pg.evaluate("getComputedStyle(document.querySelector('#stage-list dt i')).backgroundColor")
    check(dot not in ("rgba(0, 0, 0, 0)", "transparent"), f"stage dots are colored ({dot})")
    check(pg.locator('a[href="/glossary"]').count() >= 2, "About points to the Glossary")
    check(pg.locator("#chart-type, #glossary, #download").count() == 0, "no charts, glossary or download left on About")
    pg.screenshot(path=os.path.join(SHOTS, "about.png"), full_page=True)

    # ---- Glossary -------------------------------------------------------------
    pg.goto(f"{SITE}/glossary.html")
    pg.wait_for_selector("#glossary dt")
    total = sum(len(g["terms"]) for g in GLOSS["groups"])
    check(pg.locator("#glossary dt").count() == total, "every term")
    check(pg.locator("#glossary-jumps a").count() == len(GLOSS["groups"]), "a jump link per group")
    check(pg.locator("#glossary h2.section__hed").count() == len(GLOSS["groups"]), "a heading per group")
    # Wide screens: the Stats-style sidebar (toc.js) replaces the jump links and holds the search box.
    check(pg.locator("#glossary-jumps").is_hidden() and pg.locator("#toc .glossfind").count() == 1, "wide: the sidebar holds the search box")
    check(pg.locator("#toc > ol > li").count() == len(GLOSS["groups"]) and pg.locator("#toc ol ol a").count() == total, "and lists every group and term")
    pg.click('#toc a[href="#status"]')
    pg.wait_for_function("location.hash === '#status'")
    check(pg.evaluate("document.getElementById('status').getBoundingClientRect().top") < 120, "a sidebar link scrolls to its group")
    pg.wait_for_timeout(200)
    check(pg.locator("#toc li.is-open > a").inner_text().endswith("Permit status"), "and the sidebar opens the group in view")
    pg.fill("#glossary-filter", "zzzz")
    check(pg.locator("#toc > ol > li:visible").count() == 0, "a search with no match empties the sidebar")
    pg.fill("#glossary-filter", "")
    # Narrower: the jump links come back, and a bar naming the group opens the list.
    pg.set_viewport_size({"width": 390, "height": 800})
    pg.wait_for_timeout(200)
    check(pg.locator("#glossary-jumps").is_visible() and pg.locator("#toc").is_hidden(), "narrow: jump links, no sidebar")
    pg.click('#glossary-jumps a[href="#status"]')
    pg.wait_for_timeout(300)
    where = pg.locator(".tocbar .toc__where")
    check(where.is_visible() and "Permit status" in where.inner_text(), "the bar names the group in view")
    where.click()
    check(pg.locator("#toc").is_visible(), "and opens the list")
    pg.locator('#toc a[href="#stages"]').click(); pg.wait_for_timeout(300)
    check(pg.locator("#toc").is_hidden(), "picking a group closes it")
    pg.set_viewport_size({"width": 1280, "height": 900})
    pg.goto(f"{SITE}/glossary.html#g-sepa")
    pg.wait_for_selector("#g-sepa.is-target")
    check(pg.evaluate("document.getElementById('g-sepa').getBoundingClientRect().top") < 300, "a term link scrolls to the term")
    pg.screenshot(path=os.path.join(SHOTS, "glossary.png"), full_page=True)

    # ---- old links into the combined page ---------------------------------------
    # On Cloudflare an old about.html link first redirects to /about (the # comes
    # along), so both forms are checked.
    for old, new in [("about.html#g-finaled", "glossary#g-finaled"), ("about#g-finaled", "glossary#g-finaled"),
                     ("about.html#h-glossary", "glossary"),
                     ("about.html#h-charts", "stats#h-charts"), ("about#h-data", "stats#h-data"),
                     ("about.html#stats", "stats#stats")]:
        pg.goto(f"{SITE}/{old}")
        pg.wait_for_url(f"{SITE}/{new}")
        check(pg.url == f"{SITE}/{new}", f"{old} → {new}")
    for stay in ["about.html#h-limits", "about.html#h-how", "about.html#h-differ", "about.html"]:
        pg.goto(f"{SITE}/{stay}")
        pg.wait_for_timeout(150)
        check(pg.url == f"{SITE}/{stay}", f"{stay} stays on About")
    check(not errors, errors)

    # ---- the map links to all three ---------------------------------------------
    pg.goto(f"{SITE}/index.html")
    hrefs = pg.evaluate("[...document.querySelectorAll('.masthead__nav a')].map(a => a.getAttribute('href'))")
    check(hrefs == ["/", "/latest", "/atlas", "/stats", "/about", "/glossary"], f"map nav {hrefs}")

    # ---- phones and tablets: nothing runs off the side ------------------------
    for w in (320, 390, 700, 1024):
        m = b.new_page(viewport={"width": w, "height": 800})
        wire(m, site)
        for f in ["index.html", *PAGES]:
            m.goto(f"{SITE}/{f}")
            m.wait_for_timeout(300)
            check(not m.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"), f"{f} fits at {w}px")
            nav = ".masthead__nav" if f == "index.html" else ".pagenav"
            boxes = m.evaluate(f"[...document.querySelectorAll('{nav} a')].map(a => a.getBoundingClientRect()).filter(r => r.width > 0).map(r => [r.left, r.right, r.top])")
            check(all(0 <= l and r <= w for l, r, _ in boxes), f"{f} nav on screen at {w}px {boxes}")
            if f == "index.html" and boxes:  # phones: no top links, they're in the tab bar's More
                title = m.evaluate("document.querySelector('.masthead h1').getBoundingClientRect().right")
                navl = min(l for l, _, t in boxes)
                navtop = min(t for _, _, t in boxes)
                h1b = m.evaluate("document.querySelector('.masthead h1').getBoundingClientRect().bottom")
                check(navl >= title or navtop >= h1b - 2, f"map nav doesn't overlap the title at {w}px")
        m.screenshot(path=os.path.join(SHOTS, f"info-nav-{w}.png"))
        m.close()
    b.close()
print(f"{ok} checks passed")
