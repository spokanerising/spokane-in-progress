"""The Latest page (latest.html, issue 242, Phases 1–3): the feed from
data/latest.json. News posts (outlet badge, link card, banner photo only when
the story leads with the project, chips) and city posts (stage-colored badge,
sentence, project card with stage track); the opening numbers match the
feed's tally; the News / City records filter; Show older; a story's thread of earlier city posts, and context lines; the desktop sidebar (the week, Most covered; on phones only Most covered, after the feed); the RSS link; Hide for a
signed-in editor; a broken photo falls back to the text card; nothing runs
off a phone screen; Latest is in every page's nav and the phone tab bar."""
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

site, data = make_site(with_facts=False)
feed_path = os.path.join(site, "data", "latest.json")
feed = json.load(open(feed_path))
# One story with a photo, and enough posts to need Show older.
for x in feed["posts"]:
    if x["kind"] == "news" and x.get("roundup"):
        x["photo"] = "https://img.test/riverfront.jpg"
json.dump(feed, open(feed_path, "w"))
posts, t = feed["posts"], feed["tally"]
news = [x for x in posts if x["kind"] == "news"]

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    tiny = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    pg.route("https://img.test/**", lambda r: r.fulfill(status=200, body=tiny, content_type="image/png"))

    pg.goto(f"{SITE}/latest")
    pg.wait_for_selector("#feed .post")
    # ---- the opening numbers come from the feed's tally
    dek = pg.locator("#latest-dek").inner_text()
    for n in (t["permitted"], t["filed"], t["finished"]):
        if n:
            check(f"{n:,}" in dek, f"dek has {n}: {dek}")
    check("In the past four weeks" in dek and "Local news covered" in dek, f"dek: {dek}")
    check("Data as of" in pg.locator("#latest-byline").inner_text(), "data date")

    # ---- posts, newest first, 25 at a time
    check(pg.locator("#feed > .post").count() == min(25, len(posts)), "first 25 posts")
    ids = pg.eval_on_selector_all("#feed > .post", "els => els.map(e => e.dataset.id)")
    top = [x for x in posts if not x.get("inThread")]
    check(ids == [x["id"] for x in top[:25]], "in the feed's order, threaded posts inside their stories")
    check(pg.locator("#feed-more").is_visible(), "Show older")
    pg.click("#feed-more")
    check(pg.locator("#feed > .post").count() == min(50, len(top)), "Show older adds 25")

    # ---- the sidebar (Phase 3): the week and Most covered
    wk = feed["week"]
    check(pg.locator("#wrapup").is_visible() and pg.locator(".latest__rail").bounding_box()["x"] > pg.locator("#feed").bounding_box()["x"] + 300,
          "wrap-up in a sidebar beside the feed")
    tiles = pg.eval_on_selector_all("#wrapup .wrapup__tiles b", "els => els.map(e => e.textContent)")
    check(tiles == [f"{wk['permitted']:,}", f"{wk['finished']:,}", f"{wk['proposals']:,}"], f"the week's numbers: {tiles}")
    check(pg.locator(".wrapup__chart i").count() == len(wk["filed"]), "a bar a month")
    if wk.get("sentence"):
        check(wk["sentence"] in pg.locator("#wrapup").inner_text(), "the comparison")
    names = pg.eval_on_selector_all(".covered li a", "els => els.map(e => e.textContent)")
    check(names == [feed["projects"][r["project"]]["name"] for r in feed["mostCovered"]], f"Most covered: {names}")
    check(pg.locator('link[rel="alternate"][type="application/rss+xml"]').get_attribute("href") == "/data/latest.xml", "RSS link")

    # ---- a news post: badge, link card, photo, chips
    roundup = next(x for x in news if x.get("roundup"))
    post = pg.locator(f'.post[data-id="{roundup["id"]}"]')
    check(post.locator(".post__av--news").inner_text() == "S-R", "outlet initials")
    check(post.locator(".lcard").get_attribute("href") == roundup["link"], "card opens the story")
    check(post.locator(".lcard__photo img").get_attribute("src") == "https://img.test/riverfront.jpg", "banner photo")
    check("Photo: The Spokesman-Review" in post.inner_text(), "photo credit")
    check("In this roundup:" in post.inner_text() and post.locator(".lchip").count() == len(roundup["projects"]), "roundup chips")
    plain = next(x for x in news if not x.get("roundup"))
    p2 = pg.locator(f'.post[data-id="{plain["id"]}"]')
    check(p2.locator(".lcard__photo").count() == 0 and "Mentions:" in p2.inner_text(), "no photo, Mentions")
    box = post.locator(".lcard__photo").bounding_box()
    card = post.locator(".lcard").bounding_box()
    check(box["height"] <= 301 and abs(box["width"] - card["width"]) <= 2, f"banner: full card width, at most 300px tall {box}")

    # ---- a city post: badge color = stage, sentence, project card, track
    city = next(x for x in posts if x["kind"] == "finished")
    cp = pg.locator(f'.post[data-id="{city["id"]}"]')
    check(cp.locator(".post__who b").inner_text() == "City permit records", "account")
    check(cp.locator(".post__text").inner_text() == city["text"], "sentence")
    check(cp.locator(".pcard").get_attribute("href") == f"/p/{city['project']}/", "card opens the project page")
    check(cp.locator(".pcard__track i[style]").count() == 5, "Complete fills the whole track")
    check(cp.locator('a.post__act[href^="/?p="]').count() == 1, "Show on map")
    council = next((x for x in posts if x["kind"] == "council"), None)
    if council:
        cc = pg.locator(f'.post[data-id="{council["id"]}"]')
        check(cc.locator(".post__who b").inner_text() == "Spokane City Council" and cc.locator(".post__av--council").count() == 1, "council post")
    check(pg.locator(".post__hide").count() == 0, "no Hide for readers")

    # ---- threads and context lines (Phase 2)
    story = next(x for x in news if x.get("thread"))
    sp = pg.locator(f'.post[data-id="{story["id"]}"]')
    check(sp.locator(".tpost").count() == len(story["thread"]), "the story's thread")
    check(sp.locator(".thread__lab").inner_text().startswith("Earlier on"), "thread label")
    first_parent = next(x for x in posts if x["id"] == story["thread"][0])
    check(first_parent["text"] in sp.locator(".tpost").first.inner_text(), "parent sentence")
    check(pg.locator(f'#feed > .post[data-id="{story["thread"][0]}"]').count() == 0, "a threaded post isn't repeated in the feed")
    ctx = next(x for x in posts if x.get("context") and not x.get("inThread"))
    pg.goto(f"{SITE}/latest?show=city")
    pg.wait_for_selector("#feed .post")
    while pg.locator(f'.post[data-id="{ctx["id"]}"]').count() == 0 and pg.locator("#feed-more").is_visible():
        pg.click("#feed-more")
    check(pg.locator(f'.post[data-id="{ctx["id"]}"] .post__context').inner_text() == ctx["context"], "context line")
    while pg.locator(f'#feed > .post[data-id="{story["thread"][0]}"]').count() == 0 and pg.locator("#feed-more").is_visible():
        pg.click("#feed-more")
    check(pg.locator(f'#feed > .post[data-id="{story["thread"][0]}"]').count() == 1, "City records shows threaded posts on their own")
    pg.goto(f"{SITE}/latest")
    pg.wait_for_selector("#feed .post")

    # ---- filter
    pg.click('label:has(input[value="news"])')
    check(pg.locator("#feed > .post").count() == len(news) and pg.locator("#feed .post--city").count() == 0, "News stories only")
    check("show=news" in pg.url, "the filter is in the address")
    pg.click('label:has(input[value="city"])')
    check(pg.locator("#feed .post--news").count() == 0, "City records only")
    pg.goto(f"{SITE}/latest?show=news")
    pg.wait_for_selector("#feed .post")
    check(pg.locator("#feed .post--city").count() == 0 and pg.locator('input[value="news"]').is_checked(), "a shared filtered link")

    # ---- a photo that won't load: the text card stays, with no gap
    pg.unroute("https://img.test/**")
    pg.route("https://img.test/**", lambda r: r.fulfill(status=404, body=""))
    pg.goto(f"{SITE}/latest?show=news")
    pg.wait_for_selector("#feed .post")
    pg.wait_for_function("!document.querySelector('.lcard__photo')")
    check(pg.locator(f'.post[data-id="{roundup["id"]}"] .lcard__hed').count() == 1, "broken photo: text card")

    # ---- Hide, for the signed-in editor
    saved = []
    pg.add_init_script("localStorage.setItem('sip-editor', '1')")
    pg.route(f"{SITE}/api/me", lambda r: r.fulfill(status=200, body='{"email":"spokanerising@gmail.com"}', content_type="application/json"))
    pg.route(f"{SITE}/api/edit", lambda r: (saved.append(json.loads(r.request.post_data)),
                                            r.fulfill(status=200, body='{"ok":true}', content_type="application/json")))
    pg.goto(f"{SITE}/latest?show=city")
    pg.wait_for_selector(".post__hide")
    first = pg.locator("#feed .post").first
    pid = first.get_attribute("data-id")
    first.locator(".post__hide").click()
    check(first.locator(".post__hide").inner_text().strip() == "Hide for good?", "asks once")
    first.locator(".post__hide").click()
    pg.wait_for_function(f"!document.querySelector('.post[data-id=\"{pid}\"]')")
    target = next(x for x in posts if x["id"] == pid)
    check(saved and saved[0]["project"] == target["project"] and pid in saved[0]["set"]["latestHidden"], f"saved as latestHidden: {saved}")

    # ---- phones: nothing runs off, five tabs
    ph = b.new_page(viewport={"width": 360, "height": 780}, is_mobile=True, has_touch=True)
    wire(ph, site)
    ph.route("https://img.test/**", lambda r: r.fulfill(status=200, body=tiny, content_type="image/png"))
    ph.goto(f"{SITE}/latest")
    ph.wait_for_selector("#feed .post")
    check(ph.evaluate("document.documentElement.scrollWidth <= innerWidth"), "nothing wider than a phone")
    check(not ph.locator("#wrapup").is_visible(), "no wrap-up on phones")
    if feed["mostCovered"]:
        check(ph.locator("#covered").is_visible() and ph.locator("#covered").bounding_box()["y"] > ph.locator("#feed").bounding_box()["y"], "Most covered after the feed")
    tabs = ph.eval_on_selector_all(".tabbar__tab", "els => els.map(e => e.dataset.tab)")
    check(tabs == ["map", "list", "latest", "stats", "more"], f"five tabs: {tabs}")
    check(ph.locator('.tabbar__tab[data-tab="latest"]').get_attribute("aria-current") == "page", "Latest tab current")
    check(not errors, f"no script errors: {errors}")
    b.close()

# Latest in every page's nav and tab bar.
for f in ("index.html", "stats.html", "about.html", "glossary.html", "privacy.html", "404.html", os.path.join("charts", "index.html")):
    text = open(os.path.join(REPO, f), encoding="utf-8").read()
    check(text.count('href="/latest"') >= 2, f"{f}: Latest in the nav and the tab bar")
pages = open(os.path.join(REPO, "pages.py"), encoding="utf-8").read()
check('("Latest", "/latest")' in pages and 'data-tab="latest"' in pages, "project and area pages too")
# The Zoning Atlas (issue 298): in the top menu on desktop; phones hide it with the rest of the menu (not in the tab bar).
for f in ("index.html", "stats.html", "about.html", "glossary.html", "privacy.html", "404.html", "latest.html", "atlas.html", os.path.join("charts", "index.html")):
    text = open(os.path.join(REPO, f), encoding="utf-8").read()
    check(text.count('href="/atlas">Atlas</a>') + text.count('href="/atlas" aria-current="page">Atlas</a>') == 1 and 'data-tab="atlas"' not in text, f"{f}: Atlas in the top menu only")
check('("Atlas", "/atlas")' in pages, "project and area pages' menu too")

print(f"latest page: {ok} checks passed")
