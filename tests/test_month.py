"""This month in housing (month.py, issue 60): reading the city's monthly reports,
the arithmetic for missing months, the pages and their newsletter versions, the
card on Latest, and Anthony's own words and Copy for Substack (month.js)."""
import html, json, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO, HERE
sys.path.insert(0, REPO)
import month
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# ---- reading a report's text
TABLE = """Housing Units – October 2026 and YTD
Units this Units this Units YTD CO Housing
Month Month 2026 YTD 2026
Single-Family Residences 34 19 189 169
Duplex Units 4 4 50 44
Multi-Family Residences 57 12 775 470
Changes of Use* 1 78 110 112
Totals 96 113 1124 795"""
PIPE = "Housing in the Pipeline\nResidential Units Currently in Plan Review\nTOTALS 92 591\nFuture Units\nAll Residential Types 46 1227"
DIST = "Spokane City Council District Information\nDistrict 1 1394 885 295 4 $1\nDistrict 2 1807 1264 467 16 $2\nDistrict 3 2116 1506 362 11 $3\nTotals 5317 3655 1124 31 $6"
QUEUE = """Largest Projects in Plan Review by Construction Valuation
1 3 1175 W Summit Kendall Yards Podium 200 7/16/2026 $ 71,418,571.70
3 2 1810 N Greene SCC Building 1 East Wing TI 0 9/30/2026 $ 10,760,000.00
6 1 1404 W Mallon Cancer Can't Lodge* 10 2/24/2026 $ 6 ,500,000.00"""
FIRE = """Permitted 96 new housing units in October.
Old Trails Fire Recovery
permit with 86 demolitions having been completed.
• Another 18 single family rebuilds were issued in October.
• 61 housing units applied for, 45 issued permits.
Total Opened 315
0 Complete – but 45 are under construction $"""
got = month.read_text([FIRE, TABLE, PIPE, DIST, QUEUE], [{"title": "Kendall Yards Podium", "permits": "B2610856"}])
check(got["permitted"]["total"] == 96 and got["cleared"]["total"] == 113 and got["permittedYear"]["houses"] == 189, "the month's table")
check(got["review"] == 591 and got["proposed"] == 1227 and got["said"] == 96, "the pipeline and the highlights' count")
check(got["districts"] == {"1": 295, "2": 467, "3": 362}, "districts")
check("districts" not in month.read_text([DIST.replace("467", "466")]), "districts that don't add up are left out")
check([(r["homes"], r["approved"]) for r in got["queue"]] == [(200, False), (10, True)], "the queue: rows with homes, approved ones marked")
check(got["queue"][0]["title"] == "Kendall Yards Podium" and got["queue"][0]["permits"] == ["B2610856"], "names from the attached sheet")
check(got["fire"] == {"filed": 61, "permitted": 45, "month": 18, "finished": 0, "demos": 315, "cleared": 86}, f"the fire's rebuilds {got.get('fire')}")
check("fire" not in month.read_text([TABLE]), "no fire section when the report has none")

# ---- missing months, and a report whose month column is stale (July 2026's was)
reports = json.load(open(os.path.join(HERE, "fixtures", "month-reports.json")))
totals = json.load(open(os.path.join(REPO, "data", "housing-totals.json")))["reports"]
reports = {m: r for m, r in reports.items() if m in totals}
line = month.series(reports, totals)
check(line["2026-07"]["permitted"] == 208, "July: the highlights' 208, not the table's old 21")
check(line["2026-09"] == {"derived": True, "permittedYear": 1028, "permitted": 246, "clearedYear": 682, "cleared": 230}, f"September from the totals either side {line['2026-09']}")
check(line["2026-04"]["permitted"] == 318 and "review" not in line["2026-04"], "April's permits, and no made-up review count")
for m in reports:
    check(line[m]["permittedYear"] == totals[m]["permitted"]["2026"]["Totals"], f"{m}: the year's total is the one Stats shows")

# ---- what happened in a month: flip-flops and undone finishes don't count
P = {"a": {"id": "a", "name": "A", "units": 4, "status": "Complete", "permits": [{"id": "B2600001BLDC", "opened": "2026-10-02"}]},
     "b": {"id": "b", "name": "B", "units": 9, "status": "Applied", "permits": [{"id": "B25M0001PDEV", "opened": "2025-01-02"}]}}
feed = {"posts": [dict(project=p, kind=k, date=d) for p, k, d in (
    ("a", "filed", "2026-10-02"), ("a", "homes", "2026-10-03"), ("b", "homes", "2026-10-04"), ("b", "finished", "2026-10-05"),
    ("b", "filed", "2026-10-09"), ("a", "filed", "2026-11-02"))]}
s = month.steps(feed, "2026-10", P)
check([(x["project"], x["new"], x["kind"]) for x in s] == [("b", False, "filed"), ("a", True, "filed")], f"steps {s}")
check(month.steps({"posts": feed["posts"][1:3]}, "2026-10", P) == [], "home-count changes alone are no news")

# ---- the pages
site, data = make_site()
shutil.copy(os.path.join(HERE, "fixtures", "uw-rents.json"), os.path.join(site, "data", "uw-rents.json"))
for f in ("housing-target.json", "housing-totals.json"):
    shutil.copy(os.path.join(REPO, "data", f), os.path.join(site, "data", f))
json.dump(reports, open(os.path.join(site, "data", "month-reports.json"), "w"))
json.dump({"month": {"2026-08": {"title": "My August", "note": "First <b>.\n\nSecond.",
    "text": {"big": "My <strong>August</strong> words. <a href=\"/stats\">Stats</a>", "chart-review": "My chart"}}}}, open(os.path.join(site, "data", "page-text.json"), "w"))
newest = max(reports)
after = month.shift(newest, 1)
check(month.run(site, f"{month.shift(after, 1)}-19")[-1] == newest, "no report: nothing before the 20th")
check(month.run(site, f"{month.shift(after, 1)}-20")[-1] == after, "no report by the 20th: a page from the site's own records")
page = lambda m, f="index": open(os.path.join(site, "month", m, f + ".html"), encoding="utf-8").read()
words = lambda t: html.unescape(re.sub(r"<[^>]+>", " ", t))
october = page("2026-10")
for n in ("96", "113", "591", "1,124", "1,227", "18 of 34"):
    check(n in words(october), f"October says {n}")
check("up 67%" in october and "The line for building permits is getting shorter" in october, "October's headline and change")
target = json.load(open(os.path.join(REPO, "data", "housing-target.json")))
check(f"{round(target['units'] / (target['to'] - target['from'])):,} a year" in october, "the plan's pace is the one Stats uses")
check("mc__line--gap" in october and "The city’s April and September reports aren’t in hand" in october, "gaps are dotted and explained")
check("18 of" not in page("2026-07") and "Old Trails" not in page("2026-07"), "no fire section before the fire")
check("monthly report isn’t in yet" in page(after) and "mc__" not in page(after), "a month without its report says so, with no charts")
check("My August" in page("2026-08") and "<p>First &lt;b&gt;.</p><p>Second.</p>" in page("2026-08"), "his headline and note, written in safely")
august, letter = page("2026-08"), page("2026-08", "newsletter")
check('data-edit="big">My <strong>August</strong> words.' in august and "My chart</h3>" in august, "his own paragraphs and chart headlines")
check('href="https://projects.spokanerising.com/stats">Stats</a></p>' in letter, "the newsletter has them too, with whole links")
auto = json.loads(re.search(r'id="month-auto">(.*?)</script>', august).group(1))
check(set(auto) == {"big", "chart-review"} and "homes" in auto["big"], "the automatic words are kept for going back")
keys = re.findall(r'data-edit="([^"]+)"', october)
check(len(keys) > 30 and len(keys) == len(set(keys)) and all(re.fullmatch(r"[a-z][A-Za-z0-9-]{0,120}", k) for k in keys), f"every block has its own key the server takes {keys}")
for m in sorted(os.listdir(os.path.join(site, "month"))):
    if not m.startswith("2"):
        continue
    check(not re.search(r"\bNone\b(?! is finished)|\bnan\b|N/A", words(page(m).split("<main")[1].split("</main>")[0])), f"{m}: no empty facts on the page")
    letter = page(m, "newsletter")
    tags = set(re.findall(r"<([a-z0-9]+)", letter.split("<body>")[1]))
    check(tags <= {"p", "span", "strong", "b", "h2", "a", "img", "ul", "ol", "li", "div"}, f"{m}: Substack takes only plain tags, not {tags}")
    check(not re.search(r'(?:href|src)="/', letter), f"{m}: the newsletter's links are whole addresses")
summary = json.load(open(os.path.join(site, "data", "month.json")))
check(summary["month"] == after and summary["title"] in words(page(after)), "Latest's card points at the newest month")

# A month stops changing once it's old, even after the feed forgets it.
before = json.load(open(os.path.join(site, "data", "months.json")))["2026-05"]
f = os.path.join(site, "data", "latest.json")
real = open(f).read()
open(f, "w").write('{"posts": []}')
month.run(site, "2027-03-25")
check(json.load(open(os.path.join(site, "data", "months.json")))["2026-05"] == before, "an old month keeps its filings")
open(f, "w").write(real)
month.run(site, f"{month.shift(after, 1)}-20")

# ---- in the browser
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errors = []
        pg.on("pageerror", lambda x: errors.append(str(x)))
        wire(pg, site)
        pg.goto(f"{SITE}/latest")
        pg.wait_for_selector("#monthcard:not([hidden])")
        check(pg.locator(".latest__rail #monthcard").count() == (1 if width > 1000 else 0), f"{width}: the card's place on Latest")
        pg.click(".monthcard__hed a")
        pg.wait_for_selector(".mfigs b")
        check(pg.url.endswith(f"/month/{after}/") and pg.locator(".medit, .textedit__btn").count() == 0, "the card opens the month; readers get no tools")
        pg.goto(f"{SITE}/month/2026-10/")
        check(pg.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, f"{width}: nothing runs off the side")
        check(errors == [], f"no script errors {errors}")
        pg.close()

    ctx = b.new_context(permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page()
    wire(pg, site)
    sent, store = [], {}
    pg.add_init_script("localStorage.setItem('sip-editor', '1')")
    def api(route):
        got = json.loads(route.request.post_data)
        sent.append(got)
        where = store if got["key"] in ("title", "note") else store.setdefault("text", {})
        if got["text"]: where[got["key"]] = got["text"]
        else: where.pop(got["key"], None)
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "words": store}))
    pg.route(f"{SITE}/api/page-text", api)
    pg.goto(f"{SITE}/month/2026-10/")
    pg.click('[data-do="note"]')
    pg.fill("#medit-note", "Hello <there>.\n\nBye.")
    pg.click(".medit form button")
    pg.wait_for_selector("#note p")
    check(sent == [{"page": "month", "month": "2026-10", "key": "note", "text": "Hello <there>.\n\nBye."}], f"the note is sent {sent}")
    check(pg.locator("#note p").all_inner_texts() == ["Hello <there>.", "Bye."], "the note shows at once")

    # Any heading or paragraph, in place.
    def edit(key, typed):
        pg.click(f'[data-edit="{key}"]')
        pg.keyboard.press("ControlOrMeta+a")
        pg.keyboard.type(typed)
        pg.click(".textedit__actions [data-save]")
        pg.wait_for_selector(".textedit__actions", state="detached")
    first = pg.locator('[data-edit="fire"]').inner_html()
    pg.click(".textedit__btn")
    edit("title", "My October")
    check(pg.locator("h1").inner_text() == "My October" and sent[-1] == {"page": "month", "month": "2026-10", "key": "title", "text": "My October"}, f"the headline {sent[-1]}")
    for key in ("h-big", "fire", "chart-review", "next-forecast"):
        if pg.locator(f'[data-edit="{key}"]').count():
            edit(key, f"Mine {key}")
            check(pg.locator(f'[data-edit="{key}"]').inner_text() == f"Mine {key}" and sent[-1]["key"] == key, f"{key} edited in place")
    item = pg.locator('[data-edit^="item-"]').first.get_attribute("data-edit")
    edit(item, "Mine item")
    check(sent[-1]["key"] == item, "a project's line")
    pg.click('[data-do="copy"]')
    pg.wait_for_function("/Copied/.test(document.querySelector('.medit [role=status]').textContent)")
    clip = pg.evaluate("navigator.clipboard.read().then((c) => c[0].getType('text/html')).then((x) => x.text())")
    check("Hello &lt;there&gt;." in clip and "Mine h-big" in clip and "Mine fire" in clip and "Mine item" in clip, "Copy for Substack carries his words")
    check("https://projects.spokanerising.com/p/" in clip and "data-edit" not in clip and "<script" not in clip, "and nothing of the editor's")
    pg.click('[data-edit="fire"]')
    pg.click(".textedit__actions [data-auto]")
    pg.wait_for_selector(".textedit__actions", state="detached")
    check(pg.locator('[data-edit="fire"]').inner_html() == first and sent[-1]["text"] is None, "back to automatic")
    pg.goto(f"{SITE}/month/2026-08/")     # his words were built in here; none are saved in the store the page reads
    check(pg.locator("h1").inner_text() == "My August", "words built into the page")
    b.close()
print(f"{ok} checks passed")
