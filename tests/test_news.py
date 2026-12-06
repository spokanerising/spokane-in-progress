"""news.py (#15, Phase 1; rules revised after the Dec. 5 dry-run review): reading outlets' lists, which stories get opened,
the facts kept from a story, and matching tiers. No network: the outlets are
faked."""
import gzip, json, os, sys, tempfile
from datetime import date, timedelta
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import news

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

TODAY = date.today().isoformat()
def ago(days):
    return (date.today() - timedelta(days=days)).isoformat()

PERMIT_URL = "https://aca.spokanepermits.org/CitizenAccess/Cap/CapDetail.aspx?Module=Building&capID1=24BCN&capID2=00000&capID3=00025&agencyCode=SPOKANE"
PROJECTS = [
    {"id": "city-b2400924bldc", "name": "NODO Normandie", "address": "115 W Mission Ave & 127 W Mission Ave",
     "permitNumbers": ["B2400924BLDC"], "permits": [{"id": "B2400924BLDC", "opened": "2024-01-17", "url": PERMIT_URL}],
     "people": [{"role": "Developer", "name": "Inland Group"}], "units": 236},
    {"id": "city-b2606311bldc", "name": "37 E Everett Triplex", "address": "37 E Everett Ave",
     "permitNumbers": ["B2606311BLDC"], "permits": [{"id": "B2606311BLDC", "opened": "2026-04-30"}], "people": []},
    {"id": "ruby", "name": "Ruby St Townhouses", "address": "2607 S Ray St", "permitNumbers": [], "permits": [], "people": []},
    {"id": "threshold", "name": "The Threshold", "address": "1727 E Hartson Ave", "permitNumbers": [],
     "permits": [{"opened": "2026-02-01"}], "people": [{"role": "Developer", "name": "CM Development"}]},
]
PKS = news.project_keys(PROJECTS)
SOURCES = {"outlets": [
    {"name": "The Spokesman-Review", "domains": ["spokesman.com"], "list": {"kind": "sitemap", "url": "https://www.spokesman.com/sitemap-gnews.xml"},
     "archive": ["https://www.spokesman.com/sitemap.xml"]},
    {"name": "KREM", "domains": ["krem.com"], "tv": True, "read": False, "list": {"kind": "sitemap", "url": "https://www.krem.com/feeds/googlenews"}},
    {"name": "RANGE", "domains": ["rangemedia.co"], "list": {"kind": "rss", "url": "https://www.rangemedia.co/rss/"}},
    {"name": "City of Spokane", "domains": ["spokanecity.org"], "trusted": True, "list": {"kind": "city", "url": "https://my.spokanecity.org/news/releases/"}},
]}


def story(text, html_="", headline="Apartments planned", read="ok", when=TODAY, outlet="The Spokesman-Review"):
    s = {"headline": headline, "read": read, "date": when, "outlet": outlet}
    s.update(news.facts(html_, headline + " " + text))
    s["names"] = sorted(n for n in {"nodo normandie", "the threshold"} if n in (headline + " " + text).lower())
    s["devs"] = sorted(d for d in {"inland group", "cm development"} if d in (headline + " " + text).lower())
    s["streets"] = sorted(set(s["streets"]) | {st for pk in PKS for st in pk["streets"] if st in (headline + " " + text).lower()})
    s["crime"] = bool(news.CRIME.search(headline + " " + text[:600]))
    return s

def tiers(s):
    return {pid: (tier, why) for pid, tier, why in news.match(s, PKS)}

# --- addresses: spellings, ranges, the other side of town
for text in ("The developer plans apartments at 115 W. Mission Ave. in Logan.",
             "The developer plans apartments at 115 West Mission Avenue in Logan.",
             "Apartments rising at 127 W Mission are nearly framed."):
    t = tiers(story(text))
    check(t.get("city-b2400924bldc", ("",))[0] == "strong", f"address spelling: {text} -> {t}")
check("city-b2400924bldc" not in tiers(story("New apartments at 115 E. Mission Ave. near Gonzaga.")),
      "East Mission isn't West Mission")
check(tiers(story("Plans for 119-131 W. Mission Ave. include 40 apartments."))
      .get("city-b2400924bldc", ("",))[0] == "strong", "an address range covering the project")
check("city-b2400924bldc" not in tiers(story("Plans for 116-130 W. Mission Ave. include 40 apartments.")),
      "a range on the other side of the street")
t = tiers(story("A sandwich shop opens at 37 E. Everett Ave. next month.", headline="Sandwich shop opens"))
check(t.get("city-b2606311bldc", ("",))[0] == "possible" and "headline isn't about housing" in t["city-b2606311bldc"][1],
      "a standalone story whose headline isn't about housing waits for review")
t = tiers(story("The triplex at 37 Everett Avenue adds three homes and new units."))
check(t.get("city-b2606311bldc", ("",))[0] == "strong", "an address without a direction counts like one with it")
t = tiers(story("A hair school at 2607 S. Ray St. will become a bowling alley.", headline="The Dirt: Bowling alley planned"))
check(t.get("ruby", ("",))[0] == "strong", f"in a roundup column, the address alone is enough: {t}")
t = tiers(story("A hair school at 2607 S. Ray St. will become a bowling alley.", headline="Bowling alley planned downtown"))
check(t.get("ruby", ("",))[0] == "possible", f"in a standalone story, it isn't: {t}")

# --- certain: our link, a permit number, the city's permit link
t = tiers(story("A column.", html_='<a href="https://projects.spokanerising.com/p/city-b2606311bldc/">this triplex</a>'))
check(t.get("city-b2606311bldc", ("",))[0] == "certain", "a link to our project page")
t = tiers(story("See it", html_='<a href="https://projects.spokanerising.com/?view=list&p=ruby">map</a>'))
check(t.get("ruby", ("",))[0] == "certain", "a ?p= map link")
check(tiers(story("Permit B2606311BLDC was filed in April."))["city-b2606311bldc"][0] == "certain", "a permit number")
check(tiers(story("Filed.", html_=f'<a href="{PERMIT_URL.replace("&", "&amp;")}">permit</a>'))["city-b2400924bldc"][0] == "certain",
      "a link to the permit on the city's portal")

# --- names: distinctive ones only, and only with Spokane and housing words
t = tiers(story("The Threshold, 43 apartments on Hartson Avenue in East Central Spokane, broke ground."))
check(t.get("threshold", ("",))[0] == "strong", "a distinctive name with its street, Spokane and housing words")
t = tiers(story("The Threshold, 43 apartments in East Central Spokane, broke ground."))
check("threshold" not in t, "a name without its street is dropped")
t = tiers(story("The project broke ground this week.", headline="The Threshold breaks ground"))
check(t.get("threshold", ("",))[0] == "strong", "a distinctive name in the headline")
places = news.project_keys([{"id": "g", "name": "Garden Springs"}, {"id": "l", "name": "Luxury Townhomes"},
                            {"id": "n", "name": "Lincoln Heights Commons", "neighborhood": "Lincoln Heights"},
                            {"id": "h", "name": "Lincoln Heights", "neighborhood": "Lincoln Heights"}])
check([pk["name"] for pk in places] == ["", "", "Lincoln Heights Commons", ""], f"place names and generic names don't count: {places}")
generic = news.project_keys([{"id": "x", "name": "Senior Housing", "address": "1 N A St"}, {"id": "y", "name": "Cottage Homes"}])
check(not any(g["name"] for g in generic), "all-generic names never count")
check(not any(pk["name"] for pk in PKS if pk["id"] in ("ruby", "city-b2606311bldc")),
      "address-style and street-style names never count as distinctive")
t = tiers(story("The Threshold is a new play about apartments in Seattle."))
check("threshold" not in t, "a name without its street or Spokane is dropped")
check(news.project_keys([{"id": "z", "name": "NODO Normandie"}])[0]["name"], "a real name counts")

# --- guardrails
t = tiers(story("Police arrested a suspect after a shooting at the apartments at 115 W. Mission Ave."))
check(t["city-b2400924bldc"][0] == "possible" and "crime" in t["city-b2400924bldc"][1], "crime words send it to review")
t = tiers(story("Apartments planned at 115 W. Mission Ave.", when="2021-03-01"))
check(t["city-b2400924bldc"][0] == "strong", "a story from years before the first permit still counts (projects get press early)")
t = tiers(story("Apartments planned at 115 W. Mission Ave.", read="headline only"))
check(t["city-b2400924bldc"][0] == "possible", "a story we couldn't open is never automatic")
t = tiers(story("CM Development plans 43 apartments on Hartson in Spokane."))
check("threshold" not in t, "developer + street is dropped")
check(news.is_letter("https://www.spokesman.com/stories/2026/nov/30/letters-more-housing/"), "letters to the editor are recognized")
check(news.is_letter("https://x.com/a", "Letters: more housing, please"), "...by headline too")
check(not news.is_letter("https://x.com/city-sends-letter-to-developer", "City sends letter to developer"), "a story about a letter isn't one")

# --- only the story counts, not "related stories" around it
LONG = "Construction is expected to start next year, and the developer said rents have not been set yet. " * 5
page = f"""<html><body><article><h1>Iron Bridge</h1><p>A Seattle developer plans 160 apartments at Iron Bridge in Spokane. {LONG}</p></article>
<aside><p>Related: The Threshold brings 43 apartments to 1727 E. Hartson Ave. in East Central Spokane this year.</p></aside></body></html>"""
text = news.article_text(page)
check("Iron Bridge" not in text or "Hartson" not in text, f"a related-story teaser outside the <article> is ignored: {text[:80]}")
ld = '<script type="application/ld+json">{"@type":"NewsArticle","articleBody":"Plans for 12 townhomes at 2607 S. Ray St. ' + LONG + '"}</script><p>Most read: 1727 E. Hartson Ave. apartments open in Spokane, a story about something else entirely.</p>'
text = news.article_text(ld)
check("2607 S. Ray" in text and "Hartson" not in text, "the story's structured-data body is preferred")

# --- archive sitemaps by date
since = (date.today() - timedelta(days=730)).isoformat()
check(news.map_too_old("https://www.spokesman.com/sitemap-stories.xml?p=2019-04", since), "a 2019 month is too old")
check(not news.map_too_old(f"https://www.spokesman.com/sitemap-stories.xml?p={TODAY[:7]}", since), "this month isn't")
check(news.map_too_old("https://www.inlander.com/tncms/sitemap/editorial.xml?year=1994", since), "a 1994 year is too old")
check(not news.map_too_old("https://www.spokanejournal.com/ext/resources/sitemaps/sitemap_articles_2.xml.gz", since), "an undated map is read")
check(news.SKIP_MAPS.search("sitemap-subjects.xml?p=14") and not news.SKIP_MAPS.search("sitemap-stories.xml?p=2026-01"), "subject maps skipped")
check(not news.ARCHIVE_WORTHY.search(news.slug_words("/stories/2026/aug/04/north-korean-missile-unit-deploys/")), "missile units aren't housing")

# --- publish dates from the page (an archive sitemap's date is when the page last changed)
check(news.published('<script type="application/ld+json">{"@type":"Article","datePublished":"2022-07-14T06:00:00-04:00"}</script>') == "2022-07-14", "date from structured data")
check(news.published('<time class="x" datetime="2023-03-30T06:00:00-04:00">March 30</time>') == "2023-03-30", "date from <time>")
check(news.published('<meta property="article:published_time" content="2026-11-29T08:00:00Z">') == "2026-11-29", "date from meta")

# --- lists
SITEMAP = f"""<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
<url><loc>https://www.spokesman.com/stories/2026/nov/29/the-dirt-riverfront-apartments/</loc><news:news><news:publication_date>{TODAY}T08:00:00-08:00</news:publication_date><news:title>The Dirt: Riverfront apartments planned near Gonzaga</news:title></news:news></url>
<url><loc>https://www.spokesman.com/stories/2026/nov/30/wsu-loses/</loc><news:news><news:publication_date>{TODAY}</news:publication_date><news:title>WSU loses at Murray State</news:title></news:news></url>
<url><loc>https://www.spokesman.com/stories/2026/nov/30/letters-more-housing/</loc><news:news><news:title>More apartments, please</news:title></news:news></url>
</urlset>"""
items = news.parse_list("sitemap", SITEMAP)
check(len(items) == 3 and items[0]["headline"].startswith("The Dirt") and items[0]["date"] == TODAY, f"news sitemap: {items[:1]}")
RSS = """<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>A land bank &amp; housing</title>
<link>https://www.rangemedia.co/land-bank/</link><pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate><description>&lt;p&gt;Short&lt;/p&gt;</description>
<content:encoded><![CDATA[<p>The land bank would hold the lot at 1727 E. Hartson Ave. for 43 apartments in Spokane, the developer said in an interview this week.</p>]]></content:encoded></item></channel></rss>"""
items = news.parse_list("rss", RSS)
check(items[0]["headline"] == "A land bank & housing" and items[0]["date"] == "2026-11-30" and "body" in items[0], f"RSS with full text: {items}")
CITY = '<ul><li><a href="/news/releases/2026/11/17/local-leaders-celebrate-community-redevelopment-in-east-central/">Local leaders celebrate <b>redevelopment</b></a></li><li><a href="/news/releases/2026/11/19/closures/">Closures</a></li></ul>'
items = news.parse_list("city", CITY, "https://my.spokanecity.org/news/releases/")
check(len(items) == 2 and items[0]["date"] == "2026-11-17" and items[0]["url"].startswith("https://my.spokanecity.org/news/releases/2026"), f"city releases page: {items}")
check(news.parse_list("rss", "<html>not a feed") is None, "a page that isn't a feed")
check(news.canon("http://www.Spokesman.com/stories/a/?utm_source=x#top") == "https://spokesman.com/stories/a", "one spelling per story")

# --- share images and roundup leads (issue 242)
img = lambda c: news.share_image(f'<meta property="og:image" content="{c}">', "https://www.spokesman.com/stories/x/")
check(img("/photos/a.jpg") == "https://www.spokesman.com/photos/a.jpg", "a relative image address made whole")
check(img("http://cdn.x.com/a.jpg") == "https://cdn.x.com/a.jpg", "http becomes https")
check(img("https://www.spokesman.com/img/sr-logo.png") == "" and img("https://x.com/og-default.jpg") == "", "outlet logos and stock images left out")
check(news.share_image("<p>no meta</p>", "https://x.com/") == "", "none")
pk = PKS[0]
dirt_story = {"headline": "The Dirt: Gym opens; apartments on Mission", "lead": {"addresses": ["10 n post"], "addressesNoDir": [], "names": []}}
check(news.is_lead(dirt_story, pk) is False, "a roundup that leads with something else: no photo for this project")
check(news.is_lead(dict(dirt_story, lead={"addresses": ["115 w mission"], "addressesNoDir": [], "names": []}), pk) is True, "...leads with it: photo")
check(news.is_lead({"headline": "The Dirt: Gym opens"}, pk) is None, "opening not read yet: unknown")
check(news.is_lead({"headline": "Apartments planned on Mission"}, pk) is True, "a standalone story")

# --- a whole run against fake outlets
check(news.article_text("<p>" + "First paragraph about the project. " * 3 + "</p><p>" + "Second paragraph here. " * 3 + "</p>").count("\n") == 1,
      "article text keeps its paragraph breaks")

FILLER = "<p>" + "Construction is expected to start next year, and the developer said rents have not been set yet. " * 4 + "</p>"
ARTICLE = """<html><head><meta property="og:title" content="Riverfront apartments"><meta property="og:image" content="//thumbor.spokesman.com/riverfront.jpg?w=1200&amp;h=630"></head><body>
<p>A developer has filed plans for 236 apartments at 115 W. Mission Ave., across from the Centennial Trail in Spokane.</p>
<p>The project, which the city approved last year, will add homes to the Logan neighborhood near Gonzaga University.</p>""" + FILLER + "</body></html>"
PAGES = {
    "https://www.spokesman.com/robots.txt": "User-agent: *\nDisallow: /search/\n",
    "https://www.spokesman.com/sitemap-gnews.xml": SITEMAP,
    "https://www.spokesman.com/stories/2026/nov/29/the-dirt-riverfront-apartments/": ARTICLE,
    "https://www.krem.com/feeds/googlenews": SITEMAP.replace("spokesman.com/stories/2026/nov/29", "krem.com/article/news/local")
        .replace("The Dirt: Riverfront apartments planned near Gonzaga", "Apartments at 115 W Mission Ave planned"),
    "https://www.rangemedia.co/rss/": RSS,
    "https://my.spokanecity.org/news/releases/": CITY,
    "https://my.spokanecity.org/news/releases/2026/11/17/local-leaders-celebrate-community-redevelopment-in-east-central/":
        "<p>The city celebrated the opening of The Threshold, 43 apartments at 1727 E. Hartson Ave. in Spokane's East Central neighborhood.</p>" + FILLER,
    "https://my.spokanecity.org/news/releases/2026/11/19/closures/": "<p>City offices close Thursday and Friday for Thanksgiving.</p>" + FILLER,
    "https://www.spokesman.com/sitemap.xml": f"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        <sitemap><loc>https://www.spokesman.com/sitemap-2025.xml.gz</loc><lastmod>{ago(200)}</lastmod></sitemap>
        <sitemap><loc>https://www.spokesman.com/sitemap-2019.xml</loc><lastmod>2019-12-31</lastmod></sitemap>
        <sitemap><loc>https://www.spokesman.com/sitemap-images.xml</loc></sitemap></sitemapindex>""",
    "https://www.spokesman.com/sitemap-2025.xml.gz": gzip.compress(f"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
        <url><loc>https://www.spokesman.com/stories/2025/jun/1/gonzaga-wins/</loc><lastmod>{ago(200)}</lastmod></url>
        <url><loc>https://www.spokesman.com/stories/2025/jun/2/townhomes-on-ray/</loc><lastmod>{ago(199)}</lastmod></url>
        <url><loc>https://www.spokesman.com/stories/2025/jun/3/the-dirt-ray-street-townhomes/</loc><lastmod>{ago(198)}</lastmod></url>
        </urlset>""".encode()),
    "https://www.spokesman.com/stories/2025/jun/3/the-dirt-ray-street-townhomes/":
        "<p>Twelve townhomes are planned at 2607 S. Ray St. on Spokane's South Hill, according to permits filed this week with the city.</p>" + FILLER,
    "https://www.spokesman.com/stories/2025/jun/2/townhomes-on-ray/": "<p>Paywalled.</p>",
}
fetched = []
class FakeWeb(news.Web):
    def _get(self, url, limit):
        fetched.append(url)
        body = PAGES.get(url)
        if body is None:
            return 404, ""
        if isinstance(body, bytes):
            return 200, gzip.decompress(body).decode()
        return 200, body

with tempfile.TemporaryDirectory() as tmp:
    os.chdir(tmp)
    os.makedirs("data")
    json.dump(SOURCES, open(news.SOURCES, "w"))
    json.dump({"projects": PROJECTS}, open("projects.json", "w"))
    news.Web = FakeWeb
    check(news.main([]) == 0, "the run finishes")
    index = json.load(open(news.INDEX))
    matches = json.load(open(news.MATCHES))
    cands = json.load(open(news.CANDIDATES))
    check("https://spokesman.com/stories/2026/nov/30/wsu-loses" not in index, "a sports story isn't opened or kept")
    check(not any("wsu-loses" in u for u in fetched), "...or even fetched")
    check(not any("letters" in u for u in index), "letters are skipped")
    check(not any("krem.com/article" in u for u in fetched), "KREM pages are never opened")
    dirt = index["https://spokesman.com/stories/2026/nov/29/the-dirt-riverfront-apartments"]
    check(dirt["read"] == "ok" and "115 w mission" in dirt["addresses"], f"facts kept: {dirt}")
    check(not any(len(str(v)) > 400 for v in dirt.values()), "no article text in the index")
    # Share images and a roundup's first item (issue 242).
    check(dirt["image"] == "https://thumbor.spokesman.com/riverfront.jpg?w=1200&h=630", f"share image, made a full https address: {dirt}")
    check("115 w mission" in dirt["lead"]["addresses"], "the opening's addresses are kept")
    ray = index["https://spokesman.com/stories/2025/jun/3/the-dirt-ray-street-townhomes"]
    check(ray["image"] == "", "no share image: none kept")
    by = {(m["project"], m["outlet"]): m for m in matches}
    lead = by[("city-b2400924bldc", "The Spokesman-Review")]
    check(lead["lead"] is True and lead["roundup"] and lead["image"].startswith("https://"), f"a roundup's first item carries its photo: {lead}")
    check(by[("threshold", "City of Spokane")]["lead"] is True and "roundup" not in by[("threshold", "City of Spokane")],
          "a standalone story is about its project")
    check(("city-b2400924bldc", "The Spokesman-Review") in by, f"Dirt story included: {matches}")
    check(("threshold", "City of Spokane") in by, "city release included")
    check(("threshold", "RANGE") in by and by[("threshold", "RANGE")]["tier"] == "strong", "RANGE full text from the feed, no page opened")
    check(not any("rangemedia.co/land-bank" in u for u in fetched), "...so its page isn't fetched")
    krem = [c for c in cands if c["outlet"] == "KREM"]
    check(krem and krem[0]["tv"] and "headline only" in krem[0]["why"], f"KREM matched on its headline, waits for review: {cands}")
    check(("ruby", "The Spokesman-Review") in by, "the archive pass found the 2025 Dirt story")
    check(not any("sitemap-2019" in u or "sitemap-images" in u for u in fetched), "old and image sitemaps skipped")
    check(not any("gonzaga-wins" in u for u in fetched), "archive: non-housing slugs not opened")
    check(fetched.index("https://www.spokesman.com/stories/2025/jun/3/the-dirt-ray-street-townhomes/")
          < fetched.index("https://www.spokesman.com/stories/2025/jun/2/townhomes-on-ray/"), "archive: The Dirt first")
    check(index["https://spokesman.com/stories/2025/jun/2/townhomes-on-ray"]["read"] == "too short", "a paywalled page is noted")
    state = json.load(open(news.ARCHIVE))
    check(state["The Spokesman-Review"]["finished"], "the archive pass knows when it's done")

    # Your calls in /admin/ (Phase 3): an included story becomes a match, a
    # rejected one leaves the review list.
    krem_url = krem[0]["url"]
    json.dump({"projects": [dict(p, newsApproved=[krem_url]) if p["id"] == "city-b2400924bldc" else p for p in PROJECTS]}, open("projects.json", "w"))
    news.main(["--rematch"])
    inc = [x for x in json.load(open(news.MATCHES)) if x["url"] == krem_url]
    check(inc and inc[0]["tier"] == "included" and "you included it" in inc[0]["why"], f"an included story is a match: {inc}")
    check(not any(x["url"] == krem_url for x in json.load(open(news.CANDIDATES))), "...and no longer waits for review")
    json.dump({"projects": [dict(p, newsHidden=[krem_url]) if p["id"] == "city-b2400924bldc" else p for p in PROJECTS]}, open("projects.json", "w"))
    news.main(["--rematch"])
    check(not any(x["url"] == krem_url for x in json.load(open(news.CANDIDATES)) + json.load(open(news.MATCHES))), "a rejected story is gone")
    json.dump({"projects": PROJECTS}, open("projects.json", "w"))
    news.main(["--rematch"])

    # Stories matched before images were kept get one more look (issue 242).
    idx = json.load(open(news.INDEX))
    for u in idx:
        idx[u].pop("image", None)
        idx[u].pop("lead", None)
    json.dump(idx, open(news.INDEX, "w"))
    fetched.clear()
    news.main(["--no-archive"])
    idx = json.load(open(news.INDEX))
    check(idx["https://spokesman.com/stories/2026/nov/29/the-dirt-riverfront-apartments"]["image"].startswith("https://thumbor"),
          f"the image pass re-opened a matched story: {fetched}")
    check(not any("krem.com/article" in u for u in fetched), "...never KREM")
    fetched.clear()
    news.main(["--no-archive"])
    check(not any("/stories/2026/nov/29" in u for u in fetched), "...and only once")

    # A second day: nothing re-fetched, candidates keep their first-seen date.
    before = len(fetched)
    news.TODAY = date.today() + timedelta(days=1)
    news.main([])
    again = [u for u in fetched[before:] if "/stories/" in u or "/releases/20" in u]
    check(not again, f"stories already read aren't fetched again: {again}")
    check(json.load(open(news.CANDIDATES))[0]["firstSeen"] == TODAY, "first-seen dates are kept")
    news.TODAY = date.today() + timedelta(days=news.CANDIDATE_DAYS + 2)
    news.main(["--rematch"])
    check(not json.load(open(news.CANDIDATES)), "unreviewed suggestions expire")

    # An archive map that fails waits for tomorrow, and is skipped after 3 nights.
    PAGES.pop("https://www.spokesman.com/sitemap.xml")
    news.time.sleep = lambda s: None   # the retry's pause
    os.remove(news.ARCHIVE)
    for night in range(1, 4):
        news.main([])
        st = json.load(open(news.ARCHIVE))["The Spokesman-Review"]
        if night < 3:
            check(st["todo"] == ["https://www.spokesman.com/sitemap.xml"] and st["fails"][st["todo"][0]] == night,
                  f"night {night}: still waiting, tried once that night: {st}")
    check(not st["todo"] and "https://www.spokesman.com/sitemap.xml" in st["done"], "skipped after 3 nights")

    # A robots.txt that says no is obeyed.
    PAGES["https://www.spokesman.com/robots.txt"] = "User-agent: *\nDisallow: /stories/\n"
    news.TODAY = date.today()
    os.remove(news.INDEX)
    fetched.clear()
    news.main(["--no-archive"])
    check(not any("/stories/" in u for u in fetched), "robots.txt is obeyed")

print(f"news: {ok} checks passed")
