"""The privacy page (/privacy, issue #96) against what the site really does.

- Every outside service the site's code and security policy use is named on
  the page (data-host on its <dt>), and every service named there is used.
- In a browser, walking the site (map, a project, satellite, Street View, an
  address lookup that falls back to OpenStreetMap, Use my location, Stats,
  About, Glossary, Privacy) reaches only hosts the page names, and sets no
  cookies.
- "Use my location" never goes into the address bar, so a copied link can't
  carry where the reader is.
- Every key the scripts save in the browser is one the page describes.
- The 90 days the page promises is what functions/oops.js keeps.
- /privacy is linked from every page's footer, About and /admin/, never from
  the header, and is in the sitemap.
"""
import json, os, re, sys
from urllib.parse import urlparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

read = lambda f: open(os.path.join(REPO, f), encoding="utf-8").read()
page = read("privacy.html")
named = set(" ".join(re.findall(r'<dt data-host="([^"]+)"', page)).split())
check(named, "the page names its services")

# ---- what the code says it talks to ---------------------------------------
headers = read("_headers")
csp = re.search(r"^  Content-Security-Policy[A-Za-z-]*: (.+)$", headers, re.M).group(1)
used = set()
for d in csp.split(";"):
    parts = d.split()
    if parts and parts[0] in ("script-src", "connect-src", "frame-src", "font-src", "style-src"):
        used |= {urlparse(p).hostname for p in parts[1:] if p.startswith("https://")}
# Plain links (nothing is sent until a reader clicks), as test_headers.py
# sorts them; every other host in the scripts is fetched or framed.
LINKS = {"bsky.app", "cp.spokanecounty.org", "www.esri.com", "www.linkedin.com", "www.reddit.com", "x.com"}
for f in ["app.js", "stats.js", "share.js", "glossary.js", "install.js", "numbers.js", "about.js", "sw.js", "oops.js", "theme.js", "suggest.js", "mylist.js"]:
    used |= set(re.findall(r"https://([a-z0-9.-]+)", read(f))) - LINKS
for f in ["index.html", "about.html", "stats.html", "glossary.html", "404.html", "privacy.html"]:
    used |= set(re.findall(r'<script[^>]+src="https://([a-z0-9.-]+)', read(f)))
used.discard("projects.spokanerising.com")
check(not used - named, f"the site uses services the privacy page doesn't name: {sorted(used - named)}. Add them to privacy.html")
check(not named - used, f"the privacy page names services the site no longer uses: {sorted(named - used)}")

# ---- what's saved in the browser ---------------------------------------------
DESCRIBED = {"theme", "basemap", "keycard", "panel", "morefilters", "sip-last", "sip-view", "sip-visits", "sip-a2hs", "sip-visit", "sip-list", "sip-list-test",
             "sip-editor", "sip-editor-pending", "sip-add"}   # the last three: the editor, Anthony only
keys = set()
for f in ["app.js", "stats.js", "share.js", "glossary.js", "install.js", "about.js", "theme.js", "editor.js", "mylist.js"]:
    text = read(f)
    keys |= set(re.findall(r'(?:(?:local|session)Storage|store)\.(?:get|set|remove)Item\("([a-z0-9-]+)"', text))
    keys |= set(re.findall(r'\b(?:get|set)\("(sip-[a-z0-9-]+)"', text))   # app.js's Memory helpers
    keys |= set(re.findall(r'const (?:KEY|PENDING_KEY) = "([a-z0-9-]+)"', text))
check(not keys - DESCRIBED, f"new saved setting {sorted(keys - DESCRIBED)}: describe it under 'Saved settings' on privacy.html, then add it here")
check("Saved settings" in page and "Clearing this site’s data" in page, "the page says how to clear them")

# ---- error reports: 90 days -----------------------------------------------------
check(re.search(r"export const KEEP_DAYS = 90;", read("functions/oops.js")), "oops.js keeps 90 days")
check("deleted after 90 days" in page, "and the page says 90 days")
# Suggestions (issue 269): kept at most 90 days, as the page says.
check(re.search(r"export const KEEP_DAYS = 90;", read("functions/suggest.js")), "suggest.js keeps 90 days")
check("deleted within 90 days" in page and "Suggest an edit" in page, "and the page says so")

# ---- links: footer, About, admin, sitemap; never the header ------------------
for f in ["index.html", "about.html", "stats.html", "glossary.html", "404.html"]:
    text = read(f)
    foot = text[text.index('<footer class="colophon'):]
    check('href="/privacy"' in foot[:foot.index("</footer>")], f"{f}: Privacy in the footer")
    for part in re.findall(r'<header class="masthead.*?</header>|<nav class="(?:pagenav|tabbar)".*?</nav>', text, re.S):
        check("/privacy" not in part, f"{f}: not in the header or tab bar")
check('href="/privacy"' in read("about.html").split('id="h-corrections"')[1], "About mentions it")
check('href="/privacy"' in read("admin/index.html"), "/admin/ links it")
check('"/glossary", "/privacy"]' in read("pages.py"), "pages.py puts it in the sitemap")
check('rel="canonical" href="https://projects.spokanerising.com/privacy"' in page, "canonical /privacy")
check("Last updated" in page and "noindex" not in page, "dated, and indexable")

# ---- in a browser ---------------------------------------------------------------
site, data = make_site()
pic = next(p for p in data["projects"] if not p.get("image"))  # no photo: the picture is the satellite view
pic.update({"svPano": "PANO", "svHeading": 90})
data["streetViewKey"] = "page-key"
json.dump(data, open(os.path.join(site, "projects.json"), "w"))

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 900}, permissions=["geolocation"],
                        geolocation={"latitude": 47.6611, "longitude": -117.4012})
    pg = ctx.new_page()
    errors, hosts = [], set()
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("request", lambda r: hosts.add(urlparse(r.url).hostname))
    wire(pg, site)
    pg.route("https://www.google.com/**", lambda r: r.fulfill(status=200, body="<html></html>", content_type="text/html"))
    pg.route("https://static.cloudflareinsights.com/**", lambda r: r.fulfill(status=200, body="", content_type="text/javascript"))

    pg.goto(SITE + "/")
    pg.wait_for_selector("#cards > *")
    # Use my location: filters the list, never written into the address.
    pg.locator("#more-filters").click()   # Near is folded behind "More filters"
    pg.locator('.picker[data-picker="near"] summary').click()
    pg.get_by_role("button", name="Use my location").click()
    pg.wait_for_function("state.near && state.near.label === 'your location'")
    pg.wait_for_timeout(300)
    check("near=" not in pg.url and "47.661" not in pg.url and "your" not in pg.url, f"location kept out of the address: {pg.url}")
    pg.evaluate("history.replaceState(null, '', location.pathname + '?view=list'); dispatchEvent(new PopStateEvent('popstate'))")
    check(pg.evaluate("state.near && state.near.label") == "your location", "and Back/forward keeps the filter")
    # A typed address: the city first, then OpenStreetMap (which the harness answers for "Division").
    pg.locator("#near-address").fill("Division & Indiana")
    pg.locator(".near__find").click()
    pg.wait_for_function("state.near && state.near.label === 'Division & Indiana'")
    check("nearlabel=Division" in pg.url, "a typed address can be shared, as the page says")
    # Satellite basemap, a project with its satellite picture, then Street View on a click.
    pg.locator('.basemap [data-basemap="satellite"]').click()
    pg.goto(f"{SITE}/?p={pic['id']}")
    pg.wait_for_selector(".pview")
    pg.wait_for_timeout(500)
    check("www.google.com" not in hosts, "nothing from Google before Street View is pressed")
    pg.click(".pview [data-view=street]")
    pg.wait_for_selector(".pview__street")
    for path in ["/stats", "/about", "/glossary", "/privacy", "/nope"]:
        pg.goto(SITE + path)
        pg.wait_for_load_state("load")
        pg.wait_for_timeout(300)
    outside = {h for h in hosts if h and h != "site.test"}
    check(not outside - named, f"the browser reached services the privacy page doesn't name: {sorted(outside - named)}")
    for h in ["tiles.openfreemap.org", "server.arcgisonline.com", "services.spokanegis.org", "nominatim.openstreetmap.org",
              "www.google.com", "static.cloudflareinsights.com"]:
        check(h in outside, f"the walk reached {h} (so the check above means something)")
    check(ctx.cookies() == [], f"no cookies: {ctx.cookies()}")
    check(not errors, errors)

    # The page itself, on a phone, light and dark: nothing wider than the screen.
    for scheme in ("light", "dark"):
        ph = b.new_page(viewport={"width": 375, "height": 812}, color_scheme=scheme)
        wire(ph, site)
        ph.goto(SITE + "/privacy")
        check(ph.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"privacy fits a phone ({scheme})")
        check(ph.locator("h1").inner_text().startswith("What this site knows"), "headline")
        check(ph.locator('.pagenav a[aria-current="page"]').count() == 0, "no header tab is marked: Privacy isn't in the header")
        os.makedirs(os.path.join(os.path.dirname(__file__), ".shots"), exist_ok=True)
        ph.screenshot(path=os.path.join(os.path.dirname(__file__), ".shots", f"privacy-{scheme}.png"), full_page=True)
        ph.close()
    b.close()

print(f"test_privacy: {ok} checks passed")
