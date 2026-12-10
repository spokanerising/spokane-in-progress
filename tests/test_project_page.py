"""The project in the map's panel (polish round, phase E; reorganized in #88;
lean panel and Full details in #164): kicker,
standfirst and key numbers, specs in sections that only appear when they have
something, designation tags and source lines, the permits table, the picture
box (image and satellite, as tabs when both), PDF thumbnails (pdf_thumbs.py),
the foot, links to a section, printing and phones."""
import io, json, os, re, shutil, sys, tempfile
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright
from PIL import Image
import pdf_thumbs

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

SHOTS = os.path.join(os.path.dirname(__file__), ".shots")

# ---- pdf_thumbs.py, offline ---------------------------------------------------
def make_pdf(pages, color):
    ims = [Image.new("RGB", (850, 1100), color) for _ in range(pages)]
    buf = io.BytesIO(); ims[0].save(buf, "PDF", save_all=True, append_images=ims[1:]); return buf.getvalue()

root = tempfile.mkdtemp(prefix="thumbs-")
if not (shutil.which("pdftoppm") and shutil.which("pdfinfo")):
    # Without poppler: no thumbnails, one warning each, nothing downloaded.
    calls_np = []
    nop = [{"id": "A1", "name": "Has permission", "docUrl": "https://example.org/a.pdf", "_docThumbOk": True}]
    w = pdf_thumbs.add(nop, root, fetch=lambda u: calls_np.append(u))
    check("docThumb" not in nop[0] and "_docThumbOk" not in nop[0] and not calls_np and "poppler" in w[0], "fails soft without poppler")
    print("poppler not installed: skipping the thumbnail drawing checks")
    skip_thumbs = True
else:
    skip_thumbs = False
pdf = make_pdf(3, (200, 60, 40)) if not skip_thumbs else b""
if not skip_thumbs:
    calls = []
    def fake_fetch(url):
        calls.append(url)
        if "broken" in url: raise ValueError("not a PDF")
        return DOCS[url]
    DOCS = {"https://example.org/a.pdf": pdf}
    projects = [
        {"id": "A1", "name": "Has permission", "docUrl": "https://example.org/a.pdf", "_docThumbOk": True},
        {"id": "B2", "name": "No permission", "docUrl": "https://example.org/a.pdf", "_docThumbOk": False},
        {"id": "C3", "name": "Broken", "docUrl": "https://example.org/broken.pdf", "_docThumbOk": True},
        {"id": "D4", "name": "No document"},
    ]
    now = datetime(2026, 11, 27, tzinfo=timezone.utc)
    warns = pdf_thumbs.add(projects, root, now=now, fetch=fake_fetch)
    a, b_, c, d = projects
    check(all("_docThumbOk" not in p for p in projects), "internal flag removed from every project")
    check(a.get("docThumb", "").startswith("/p/A1/doc-") and a["docThumb"].endswith(".jpg") and a.get("docPages") == 3, a)
    im = Image.open(os.path.join(root, a["docThumb"].lstrip("/")))
    check(im.size[0] == 600 and im.format == "JPEG", f"600 wide JPEG {im.size}")
    check("docThumb" not in b_ and "docThumb" not in c and "docThumb" not in d, "no thumbnail without permission, on failure, or without a PDF")
    check(len(warns) == 1 and "Broken" in warns[0], warns)
    check(calls.count("https://example.org/a.pdf") == 1, "PDFs without permission aren't downloaded")
    # Next day: cached, not fetched again.
    calls.clear()
    again = [{"id": "A1", "name": "x", "docUrl": "https://example.org/a.pdf", "_docThumbOk": True}]
    pdf_thumbs.add(again, root, now=now + timedelta(days=1), fetch=fake_fetch)
    check(not calls and again[0]["docThumb"] == a["docThumb"], "cached for a month")
    # After a month, with a changed PDF: redrawn under a new name, old file removed.
    DOCS["https://example.org/a.pdf"] = make_pdf(5, (40, 60, 200))
    later = [{"id": "A1", "name": "x", "docUrl": "https://example.org/a.pdf", "_docThumbOk": True}]
    pdf_thumbs.add(later, root, now=now + timedelta(days=40), fetch=fake_fetch)
    check(later[0]["docThumb"] != a["docThumb"] and later[0]["docPages"] == 5, "redrawn when the PDF changes")
    check(not os.path.exists(os.path.join(root, a["docThumb"].lstrip("/"))), "old thumbnail removed")
shutil.rmtree(root)

# ---- the page -------------------------------------------------------------------
site, _ = make_site(with_facts=True)
data = json.load(open(os.path.join(site, "projects.json")))
P = data["projects"]
big = max(P, key=lambda p: len(p["permits"]))
plain = next(p for p in P if not any(f["label"] in ("Developer", "Architect", "Estimated cost") for f in p["fields"]) and p["permits"])
# Give one project an image and one a PDF with a thumbnail, to see both.
pic = next(p for p in P if p["id"] not in (big["id"], plain["id"]))
pic["imageUrl"] = "/og-card.png"; pic["imageCredit"] = "Test"
docp = next(p for p in P if p["id"] not in (big["id"], plain["id"], pic["id"]))
docp["docUrl"] = "https://example.org/plans.pdf"; docp["docLabel"] = "Design review packet"; docp["docThumb"] = "/og-card.png"; docp["docPages"] = 12
# County Assessor facts (#88 phase 2) on the big project; a "before" reading on the image one.
big.update({"siteUse": "Single-family home (2 parcels)", "siteUseWhen": "now", "landValue": 1234567,
            "landValueYear": 2026, "acres": 0.5, "lastSale": {"date": "2024-03-01", "price": 900000, "parcels": 2, "of": 3},
            "parcelId": "35333.1234", "zone": "RMF", "zoneName": "Residential Multifamily"})
pic.update({"siteUse": "Church", "siteUseWhen": "before", "landValue": 400000, "acres": 2.0,
            "sales": [{"date": "2025-07-28", "price": 1200000, "parcels": 1, "of": 2}, {"date": "2019-02-08", "price": 85000, "parcels": 2, "of": 2}],
            "lastSale": {"date": "2025-07-28", "price": 1200000, "parcels": 1, "of": 2},
            "values": [{"year": 2027, "total": 900000, "land": 400000}, {"year": 2026, "total": 850000, "land": 380000}]})
# In the news (#88 phase 5), as the build leaves it: newest first.
big["news"] = [{"url": "https://www.inlander.com/news/spokane-rising-x", "headline": "The missing middle arrives",
                "outlet": "The Inlander", "date": "2026-11-03", "column": True},
               {"url": "https://www.spokesman.com/stories/y"}]
# The walk line (#88 phase 4) on the big project; no grocery store on the image one.
big["walk"] = {"grocery": 2, "school": 0, "park": 3, "library": 1, "food": 14,
               "nearestGrocery": {"name": "Rosauers", "miles": 0.3}}
pic["walk"] = {"grocery": 0, "school": 1, "park": 1, "library": 0, "food": 0,
               "nearestGrocery": {"name": "Huckleberry's Natural Market", "miles": 0.56}}
# The tract table (#88 phase 3): a city figure missing for one row.
big.update({"tract": "53063002502", "tractFacts": {"vintage": "ACS 2020–2024", "rows": {
    "renterShare": {"tract": 0.712, "city": 0.468}, "medianRent": {"tract": 1393, "city": 1190},
    "popChange": {"tract": -0.0186}}}})
json.dump(data, open(os.path.join(site, "projects.json"), "w"))
# Full details comes from the pages (issue 164), so they're rewritten for this data.
import pages
pages.write_all(P, site, SITE, data.get("totals"), data.get("streetViewKey"), (data.get("builtAt") or "")[:10])

def full(page):
    """Wait for the full details, which load with the panel (issue 164 follow-up)."""
    page.wait_for_selector("#pfull .pfull__body")

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    tiles = []
    wire(pg, site)
    pg.on("request", lambda r: tiles.append(r.url) if "arcgisonline" in r.url else None)

    pg.goto(f"{SITE}/?p={big['id']}")
    full(pg)
    check(pg.locator("#pfull-open").count() == 0 and pg.locator("#detail-body .psec").count() >= 2, "a pin opens the full details straight away")
    check(pg.evaluate("location.search") == f"?p={big['id']}", "the map's address while a project is open")

    # Top of the page.
    kicker = pg.locator(".pkicker").inner_text()
    check(big["buildingType"].upper() in kicker.upper(), kicker)
    if big.get("middleHousing"):
        check("MIDDLE HOUSING" in kicker.upper(), kicker)
    # Issue 231: no standfirst, by-line or outside map links at the top.
    check(pg.locator("#detail .standfirst, #detail .pby, #detail .placelinks").count() == 0, "a clean top")
    lab = pg.locator("#detail .track__label").inner_text()
    check(" since " not in lab if big["status"] in ("Approved", "Complete") else True, lab)

    # Sections, in order, each with a heading and an anchor.
    ids = pg.eval_on_selector_all("#detail-body .psec", "els => els.map(e => e.id)")
    order = ["building", "people", "progress", "documents", "incentives", "news", "site", "neighborhood"]
    check(ids == [i for i in order if i in ids] and "building" in ids and "progress" in ids, ids)
    heads = pg.eval_on_selector_all("#detail-body .psec__hed", "els => els.map(e => e.textContent)")
    check(len(heads) == len(ids), heads)
    check(pg.locator("#site dt", has_text=re.compile(r"^Zoning$")).count() == 1, "zoning under The site")
    check(pg.locator("#building dt", has_text="Type").count() == 1, "building type under The building")
    if any(f["label"] == "Estimated cost" for f in big["fields"]):
        check(pg.locator("#building dt", has_text="Estimated cost").count() == 1, "estimated cost under The building")
    check(pg.locator("#people dt", has_text="Estimated cost").count() == 0, "not under Who's behind it")
    if big.get("councilDistrict"):
        check(pg.locator("#neighborhood dt", has_text="Council district").count() == 1, "district under The neighborhood")
    check("Sources:" in pg.locator("#site .psec__src").inner_text(), "a source line under The site")
    site_text = pg.locator("#site .specs").inner_text()
    check("ON THE SITE NOW" in site_text.upper() and "Single-family home (2 parcels)" in site_text, site_text)
    check("$1.2 million · $2.5 million an acre" in site_text and "2026 assessment of the land alone" in site_text, site_text)
    check("$900,000 on March 1, 2024 (2 of 3 parcels)" in site_text, site_text)
    rows = pg.eval_on_selector_all("#site dt", "els => els.map(e => e.textContent)")
    check(rows[:2] == ["Parcel", "Zoning"] and rows.index("Land value") < rows.index("Last sale"), rows)
    check("County property record (SCOUT)" in pg.locator("#site .specs").inner_text(), "the county's record, named, under the parcel")
    check("Spokane County Assessor" in pg.locator("#site .psec__src").inner_text(), "Assessor named in the source line")

    # In the news.
    items = pg.eval_on_selector_all("#news .pnews__text", "els => els.map(e => e.innerText.replace(/\\s+/g, ' ').trim())")
    check(items[0].upper().startswith("SPOKANE RISING") and "The missing middle arrives" in items[0] and items[0].endswith("The Inlander"), items)
    check(items[1] == "spokesman.com ↗", f"a bare link shows its site {items}")
    tiles = pg.eval_on_selector_all("#news .pnews__tile", "els => els.map(e => e.innerText.replace(/\\s+/g, ' ').trim())")
    check(tiles[0].upper() == "NOV 3 2026", f"a story without its own picture gets a date tile {tiles}")
    check(pg.get_attribute("#news a >> nth=0", "target") == "_blank", "opens in a new tab")

    # The 10-minute walk.
    walk_dd = pg.locator("#neighborhood dt", has_text="10-minute walk").locator("xpath=following-sibling::dd[1]").inner_text()
    check(walk_dd.startswith("2 grocery stores (nearest: Rosauers, 0.3 mile), 3 parks, a library and 14 cafés and restaurants"), walk_dd)
    check("straight line" in walk_dd and "OpenStreetMap" in pg.locator("#neighborhood .psec__src").inner_text(), "method note and credit")

    # This tract and Spokane: figures and the city column; plain labels, no layer links (#106).
    tt = pg.eval_on_selector_all(".ttable tbody tr", "els => els.map(e => [...e.children].map(c => c.textContent.trim()))")
    check(tt == [["Homes rented, not owned", "71%", "47%"], ["Median gross rent", "$1,393", "$1,190"],
                 ["Population change, 2010–2020", "−2%", "—"]], tt)
    check("TRACT 25.02 AND SPOKANE" in pg.locator(".tractbox .psec__sub").inner_text().upper(), "the table names the tract")
    check(pg.locator("#neighborhood dt", has_text="Census tract").count() == 0, "no separate tract row when the table names it")
    check("ACS 2020–2024" in pg.locator("#neighborhood .psec__src").inner_text(), "vintage in the source line")
    check(pg.locator(".ttable a, #pdetail [data-layer-link], .ttable [href*='layer=']").count() == 0, "no map-layer links on the page (#106)")

    # Key numbers in the lean panel: homes, stories, then pipeline rank or distance to frequent transit.
    stats = pg.eval_on_selector_all("#detail-body > .pstats .pstat", "els => els.map(e => [e.querySelector('dt').textContent, e.querySelector('b').textContent])")
    labels = dict(stats)
    if big.get("units"):
        check(labels.get("homes", labels.get("home")) == f"{big['units']:,}", stats)
    check("to frequent transit" in labels or any(l.startswith("largest in") for l in labels), f"rank, else transit (issue 164) {stats}")
    check(pg.eval_on_selector(".pstat dd", "e => getComputedStyle(e).fontWeight") == "700", "bold numbers")
    check(pg.locator("#detail-body dt", has_text="Source").count() == 0, "source moved to the foot")
    check(pg.locator("#detail-body dt", has_text="Permit application").count() == 0, "permit link moved into the table")

    # Permits: building permits first, then newest; five shown, the rest folded.
    n = len(big["permits"])
    check(pg.locator("#permits .ptable tbody tr").count() == n, f"{pg.locator('#permits .ptable tbody tr').count()} rows")
    shown = pg.locator("#permits > .tablewrap .ptable tbody tr").count()
    check(shown == min(5, n), f"{shown} shown at first")
    import project_facts
    want_order = [x["id"] for x in sorted(big["permits"], key=project_facts.permit_rank)]
    got = pg.eval_on_selector_all("#permits .ptable tbody th", "els => els.map(e => e.childNodes[0].textContent)")
    check(got == want_order, f"building permits first, then newest {got[:4]}")
    links = pg.eval_on_selector_all("#permits .ptable tbody th a", "els => els.map(e => [e.textContent, e.href, e.target])")
    want = {x["id"]: x["url"] for x in big["permits"]}
    check(all(want[t] == h and tg == "_blank" for t, h, tg in links), "each permit links to the city's record")
    kinds = pg.eval_on_selector_all(".ptable__kind", "els => els.map(e => e.textContent)")
    check("New building (commercial)" in kinds or all(k for k in kinds), kinds[:3])
    if n > 5:
        more = pg.locator(".ptable__all summary")
        check(more.inner_text() == f"All {n} permits", more.inner_text())
        check(pg.locator(".ptable__all .ptable").is_hidden(), "folded at first")
        more.click()
        check(pg.locator(".ptable__all .ptable").is_visible(), "All permits opens")
    table_w = pg.eval_on_selector(".ptable", "e => [e.scrollWidth, e.parentElement.clientWidth]")
    check(table_w[0] <= table_w[1] + 1, f"table fits the panel {table_w}")

    # Satellite view (no image): a map in the picture slot, centered on the pin.
    pg.wait_for_selector("#site-map canvas")
    check(tiles, "satellite tiles requested")
    check(pg.locator(".pview [role=tab]").count() == 0, "no tabs with only one view")
    cap = pg.locator(".pview figcaption").inner_text()
    check("Satellite view" in cap and "Esri" in cap, cap)
    pin = pg.locator(".sitemap__pin").bounding_box(); box = pg.locator("#site-map").bounding_box()
    check(abs((pin["x"] + pin["width"] / 2) - (box["x"] + box["width"] / 2)) < 3 and abs((pin["y"] + pin["height"] / 2) - (box["y"] + box["height"] / 2)) < 3, f"pin centered {pin} {box}")
    check(abs(box["width"] / box["height"] - 16 / 9) < 0.05, "16:9")
    check(pg.evaluate("!siteView.isMoving() && !siteView.scrollZoom.isEnabled() && !siteView.dragPan.isEnabled()"), "a still picture, not a second map to scroll")

    # The foot.
    fix = pg.locator(".pfoot__fix a").get_attribute("href")
    check(fix.startswith("mailto:spokanerising@gmail.com?subject=Correction"), fix)
    foot = pg.locator(".pfoot").inner_text()
    check("Compiled from public records, which can be incomplete or out of date. Confirm details with the City of Spokane before relying on them." in foot, foot)
    pg.screenshot(path=os.path.join(SHOTS, "project-desktop.png"))

    # Closing removes the satellite map.
    pg.locator("#detail-close").click()
    check(pg.evaluate("siteView") is None, "satellite view removed on close")

    # An empty section doesn't appear.
    pg.goto(f"{SITE}/?p={plain['id']}")
    full(pg)
    check(pg.locator("#people").count() == 0, "no 'Who's behind it' without developer, architect or cost")

    # A project with its own image: Image and Satellite tabs, the image first,
    # and the satellite map drawn only when its tab is open.
    pg.goto(f"{SITE}/?p={pic['id']}")
    pg.wait_for_selector(".pfig img")
    tabs = pg.eval_on_selector_all(".pview [role=tab]", "els => els.map(e => [e.textContent, e.getAttribute('aria-selected')])")
    check(tabs == [["Image", "true"], ["Satellite", "false"]], tabs)
    check(pg.locator("#site-map").count() == 0 and pg.evaluate("siteView") is None, "satellite not drawn until asked for")
    check("Image: Test" in pg.locator(".pfig figcaption").inner_text(), "image credit")
    full(pg)
    check(pg.locator("#news").count() == 0, "no news, no section")
    hood = pg.locator("#neighborhood .specs").inner_text()
    check("No grocery store within ½ mile (nearest: Huckleberry's Natural Market, 0.6 miles), a school and a park" in hood, hood)
    t = pg.locator("#site .specs").inner_text()
    check("BEFORE CONSTRUCTION" in t.upper() and "Church" in t and "$400,000 · $200,000 an acre" in t and "Last sale" not in t, t)
    # Two or more sales and tax years: tables, not a "Last sale" row (sales and value history).
    sales = pg.eval_on_selector_all("#sales tbody tr", "els => els.map(e => [...e.children].map(c => c.innerText.replace(/\\s+/g, ' ').trim()))")
    check(sales == [["July 28, 2025 one of 2 parcels", "$1,200,000"], ["Feb. 8, 2019", "$85,000"]], sales)
    vals = pg.eval_on_selector_all("#assessed tbody tr", "els => els.map(e => [...e.children].map(c => c.textContent.trim()))")
    check(vals == [["2027", "$400,000", "$500,000", "$900,000"], ["2026", "$380,000", "$470,000", "$850,000"]], vals)
    check("start in 2015" in pg.locator("#sales").inner_text() and "SCOUT" in pg.locator("#assessed").inner_text(), "source notes")
    frame = pg.locator(".pview__frame").bounding_box()
    pg.locator("[role=tab][data-view=satellite]").click()
    pg.wait_for_selector("#site-map canvas")
    check("Esri" in pg.locator(".pview figcaption").inner_text() and pg.locator(".pview img").count() == 0, "satellite shown, caption follows")
    check(pg.get_attribute("[role=tab][data-view=satellite]", "aria-selected") == "true", "tab marked")
    check(abs(pg.locator(".pview__frame").bounding_box()["height"] - frame["height"]) < 1, "same height in every view: nothing jumps")
    pg.focus("[role=tab][data-view=satellite]"); pg.keyboard.press("ArrowLeft")
    check(pg.locator(".pview img").count() == 1 and pg.evaluate("siteView") is None, "arrow keys switch back; satellite map removed")
    check(pg.evaluate("document.activeElement.dataset.view") == "image", "focus moves with the arrow key")
    after = pg.evaluate("[...document.querySelectorAll('.pfull__body > *')].map(e => e.className)")
    check("placelinks" not in after and (not after or after[0] in ("pdesc", "doc", "doc doc--thumb", "psec")), f"description opens Full details {after[:4]}")

    # A PDF with a thumbnail.
    pg.goto(f"{SITE}/?p={docp['id']}")
    full(pg)
    pg.wait_for_selector(".doc--thumb")
    check(pg.locator(".doc__thumb").get_attribute("src") == "/og-card.png", "thumbnail shown")
    check("12 pages · PDF" in pg.locator(".doc").inner_text(), pg.locator(".doc").inner_text())

    # A link to a section opens Full details and scrolls the project to it.
    pg.goto(f"{SITE}/?p={big['id']}#permits")
    pg.wait_for_selector("#pfull .ptable")
    pg.wait_for_timeout(300)
    top = pg.evaluate("document.getElementById('permits').getBoundingClientRect().top - document.getElementById('detail').getBoundingClientRect().top")
    check(0 <= top < 140, f"#permits scrolled into view ({top}px from the top)")
    check(pg.evaluate("location.search + location.hash") == f"?p={big['id']}#permits", "a shared link keeps its address after loading")

    # Phone: fits, 4:3 picture.
    m = b.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
    m.on("pageerror", lambda e: errors.append(str(e)))
    wire(m, site)
    m.goto(f"{SITE}/?p={big['id']}")
    m.wait_for_selector("#site-map canvas")
    bx = m.locator("#site-map").bounding_box()
    check(abs(bx["width"] / bx["height"] - 4 / 3) < 0.05, "4:3 on phones")
    w = m.evaluate("[document.getElementById('detail').scrollWidth, document.getElementById('detail').clientWidth]")
    check(w[0] <= w[1], f"no sideways scroll in the project {w}")
    m.screenshot(path=os.path.join(SHOTS, "project-phone.png"), full_page=True)

    # Full details in place (issue 164 follow-up): loaded straight away, headings pinned
    # under the bar, the sheet half way up on phones, a wide panel on desktops.
    m.goto(f"{SITE}/?p={big['id']}"); full(m)
    check(m.evaluate("document.body.dataset.dsheet") == "half", "a project opens half way up")
    check(m.locator(".psnav").count() == 0 and m.locator("#detail-less").count() == 0, "no section links, no ‹ Map")
    m.evaluate("document.querySelector('#detail .detail__handle, #detail-handle').click()"); m.wait_for_timeout(400)
    sec = m.locator("#site")
    m.evaluate("s => { const d = document.getElementById('detail'); d.scrollTop += s.getBoundingClientRect().top - d.getBoundingClientRect().top + 80; }", sec.element_handle())
    m.wait_for_timeout(150)
    hed = m.locator("#site .psec__hed").bounding_box(); bar = m.locator(".detail__bar").bounding_box()
    check(abs(hed["y"] - (bar["y"] + bar["height"])) < 3, f"section heading pinned under the bar {hed['y']} {bar}")

    pg.goto(f"{SITE}/?p={big['id']}"); full(pg)
    check(pg.locator("#detail").bounding_box()["width"] >= 500, "desktop: a wide panel")
    check(pg.locator("#pfull .gloss").count() > 0 and pg.locator("#pfull a.gterm").count() == 0, "glossary terms open their cards in the panel")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    check(pg.locator("#detail").is_hidden(), "Escape closes the project")
    # A load that fails says so and links to the page.
    pg.route(f"**/p/{plain['id']}/full.html", lambda r: r.fulfill(status=503, body=""))
    pg.goto(f"{SITE}/?p={plain['id']}"); pg.wait_for_selector(".pfull__note a")
    check(pg.locator(".pfull__note a").get_attribute("href") == f"/p/{plain['id']}/", "failed load: a link to the page")

    check(not errors, f"page errors: {errors}")
    b.close()

print(f"{ok} checks passed")
