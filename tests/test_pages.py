"""A real page per project, neighborhood, council district and developer
(pages.py, issue #89): link-preview tags, every fact in the HTML, breadcrumbs
and links both ways, the five nearest projects, /projects/, pages for things
no longer tracked, 301s for moved ids, the sitemap, the live maps and share
buttons, no-JavaScript reading, the page matching the panel, and share links
that use these pages."""
import html.parser, os, shutil, sys, tempfile, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO, load_data
sys.path.insert(0, REPO)
import pages
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# The Zoning Atlas from project and area pages (issue 298).
import project_facts
link = project_facts.atlas_link({"lat": 47.66, "lng": -117.41})
check('href="/atlas?ll=-117.410000,47.660000"' in link, f"project page: Atlas link at the lot: {link}")
check(project_facts.atlas_link({"lat": None, "lng": -117.41}) == "", "no place, no Atlas link")
square = {"type": "Polygon", "coordinates": [[[-117.42, 47.65], [-117.40, 47.65], [-117.40, 47.67], [-117.42, 47.67], [-117.42, 47.65]]]}
check(pages.atlas_view(square) == "/atlas?c=-117.41000,47.66000&z=12", f"area page: Atlas framed on the outline: {pages.atlas_view(square)}")
check(pages.atlas_view(None) == "" and "/atlas?c=" in pages.buttons("/", "x", atlas="/atlas?c=1,2&z=14"), "area Atlas button only with an outline")


class Tags(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(); self.meta = {}; self.links = {}; self.title = ""; self._t = False; self.scripts = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta":
            self.meta[a.get("property") or a.get("name")] = a.get("content")
        if tag == "link":
            self.links[a.get("rel")] = a.get("href")
        self._t = tag == "title"; self._s = tag == "script"
    def handle_data(self, data):
        if self._t: self.title += data
        if getattr(self, "_s", False): self.scripts.append(data)
    def handle_endtag(self, tag):
        self._t = False; self._s = False

def tags(path):
    t = Tags(); t.feed(open(path, encoding="utf-8").read()); return t

data = load_data()   # the frozen test data (#79)
P = data["projects"]
ORIGIN = "https://projects.spokanerising.com"

# ---- the pages on disk
import re
def text_of(path):
    """What a crawler that doesn't run scripts reads: the page's words."""
    raw = open(path, encoding="utf-8").read()
    raw = re.sub(r"<(script|style)\b.*?</\1>", " ", raw, flags=re.S)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)))

root = tempfile.mkdtemp()
shutil.copy(os.path.join(REPO, "boundaries.geojson"), root)
check(pages.write_all(P, root, ORIGIN, data.get("totals"), None, "2026-12-01") == [], "no warnings")
for p in P:
    f = os.path.join(root, "p", p["id"], "index.html")
    check(os.path.isfile(f), f"page for {p['id']}")
    raw = open(f, encoding="utf-8").read()
    check("location.replace" not in raw and "http-equiv" not in raw, f"{p['id']}: a page of its own, no forwarding")
    check("noindex" not in raw, f"{p['id']}: listable")
    check(f'href="/?p={p["id"]}"' in raw and "Open on the map" in raw, f"{p['id']}: Open on the map")
    check("Compiled from public records, which can be incomplete or out of date. Confirm details with the City of Spokane before relying on them." in raw, "disclaimer")
    check(raw.count("<h1") == 1, "one headline")
t = tags(os.path.join(root, "p", P[0]["id"], "index.html"))
check(t.title.startswith(P[0]["name"]) and t.title.endswith(" · Spokane in Progress"), t.title)
check(t.meta["og:title"] == P[0]["name"] and t.meta["twitter:title"] == P[0]["name"], t.meta["og:title"])
check(t.meta["og:url"] == f"{ORIGIN}/p/{P[0]['id']}/" == t.links["canonical"], t.meta["og:url"])
check(t.meta["og:image:width"] == "1200" and t.meta["og:image:height"] == "630" and t.meta["og:locale"] == "en_US", "image tags")
check(t.meta["twitter:card"] == "summary_large_image", "twitter card")
check(t.meta["og:description"] == t.meta["description"] and len(t.meta["description"]) > 20, t.meta["description"])

# Every fact the panel shows is in the HTML itself, without scripts.
rich = max(P, key=lambda p: len(p.get("permits") or []) + 5 * bool(p.get("tractFacts")) + 5 * bool(p.get("walk")))
words = text_of(os.path.join(root, "p", rich["id"], "index.html"))
check(len(words.split()) > 150, f"a real page: {len(words.split())} words")
for x in (rich.get("permits") or []):
    check(x["id"] in words, f"permit {x['id']} listed")
for f in rich.get("fields") or []:
    if f["label"] not in ("Source", "Permit application", "Stage") and f.get("kind") != "link":
        check(str(f["value"]) in words, f"field {f['label']}: {f['value']}")
for label in ("The building", "Progress", "The site", "The neighborhood", "Nearest projects"):
    check(label in words, f"section {label}")
check("track__label" in open(os.path.join(root, "p", rich["id"], "index.html"), encoding="utf-8").read(), "stage line")
check("placelinks" not in words and "Google Maps" not in words, "no outside map links (issue 231)")
# Breadcrumbs and links both ways: project -> neighborhood -> project.
hood = rich["neighborhoodCouncil"]; hs = pages.slug(hood)
raw = open(os.path.join(root, "p", rich["id"], "index.html"), encoding="utf-8").read()
check('<nav class="crumbs" aria-label="Breadcrumb"><a href="/">Spokane in Progress</a>' in raw and f'href="/n/{hs}/"' in raw, "breadcrumbs")
check(f'href="/d/{rich["councilDistrict"]}/"' in raw, "links to its district")
check(f'href="/p/{rich["id"]}/"' in open(os.path.join(root, "n", hs, "index.html"), encoding="utf-8").read(), "neighborhood links back")
# The five nearest, by distance, each a link.
near = pages.nearest(rich, P)
check(len(near) == 5 and [d for d, _ in near] == sorted(d for d, _ in near), "five nearest, closest first")
for _, q in near:
    check(f'href="/p/{q["id"]}/"' in raw, f"nearby {q['id']} linked")
check('<svg class="smap__svg" role="img"' in raw and '"kind":"near"' in raw, "a drawn map, and data for the live one")
dev = next((p for p in P if any(x["slug"] in os.listdir(os.path.join(root, "by")) for x in p.get("people") or [])), None)
if dev:
    s_ = next(x["slug"] for x in dev["people"] if x["slug"] in os.listdir(os.path.join(root, "by")))
    check(f'href="/by/{s_}/"' in open(os.path.join(root, "p", dev["id"], "index.html")).read(), "developer linked to their page")

hoods = {p["neighborhoodCouncil"] for p in P if p.get("neighborhoodCouncil")}
check(sorted(os.listdir(os.path.join(root, "n"))) == sorted(pages.slug(h) for h in hoods), "a page per neighborhood with projects")
check(sorted(os.listdir(os.path.join(root, "d"))) == sorted({str(p["councilDistrict"]) for p in P if isinstance(p.get("councilDistrict"), int)}), "a page per district")
riv = tags(os.path.join(root, "n", "riverside", "index.html"))
n_riv = sum(1 for p in P if p.get("neighborhoodCouncil") == "Riverside")
check(riv.meta["og:description"].startswith(f"{n_riv} housing project") and "Riverside" in riv.meta["og:title"], riv.meta["og:description"])
rw = text_of(os.path.join(root, "n", "riverside", "index.html"))
for p in P:
    if p.get("neighborhoodCouncil") == "Riverside":
        check(p["name"] in rw, f"Riverside lists {p['name']}")
check("Homes by stage" in rw and "Every project" in rw and "Open on the map" in rw, "area page parts")
check('href="/?hood=riverside"' in open(os.path.join(root, "n", "riverside", "index.html")).read(), "area opens on the map")

# /projects/: every current project and every area page.
idx = open(os.path.join(root, "projects", "index.html"), encoding="utf-8").read()
for p in P:
    check(f'href="/p/{p["id"]}/"' in idx, f"/projects/ lists {p['id']}")
for h in hoods:
    check(f'href="/n/{pages.slug(h)}/"' in idx, f"/projects/ links {h}")

# Words: escaping, missing data, the est. rule
odd = {"id": "test-odd", "name": 'The "Quote" & <Tag> Building', "status": "Under Construction",
       "stageSource": "city permit records: 2 trade permit(s) issued", "units": 12, "address": "1 Main St"}
pages.write_all([odd], root, ORIGIN)
raw = open(os.path.join(root, "p", "test-odd", "index.html"), encoding="utf-8").read()
check("<Tag>" not in raw and "&lt;Tag&gt;" in raw and "&quot;Quote&quot;" in raw, "escaped")
check("likely under construction" in tags(os.path.join(root, "p", "test-odd", "index.html")).meta["description"], "inferred stage says likely")
bare = pages.project_description({"name": "x", "status": "Applied"})
check(bare == "In permit review. A housing project in Spokane, WA, tracked by Spokane in Progress.", bare)  # padded to 50+ characters (#89)
check(pages.project_description({"status": "Approved", "statusUpdated": "2026-11-17", "stageSinceExact": True, "units": 2,
                                 "buildingType": "Duplex", "address": "4332 W Indian Trail Rd", "neighborhood": "Balboa"})
      == "Duplex with 2 homes, approved Nov. 17, 2026. 4332 W Indian Trail Rd, Balboa.", "event wording")

# Projects that leave the map keep a page; ids that can't be addresses are skipped
gone_id = P[0]["id"]
check(pages.write_all([p for p in P if p["id"] != gone_id], root, ORIGIN) == [], "rewrite without one project")
g = tags(os.path.join(root, "p", gone_id, "index.html"))
before = open(os.path.join(root, "p", gone_id, "index.html")).read()
check("no longer tracked" in g.meta["og:title"] and P[0]["name"] in g.meta["og:title"] and "location.replace" not in before, g.meta["og:title"])
check('<meta name="robots" content="noindex">' in before, "gone page asks search engines not to list it")
check(gone_id not in open(os.path.join(root, "sitemap.xml")).read(), "gone page left out of the sitemap")
pages.write_all([p for p in P if p["id"] != gone_id], root, ORIGIN)
check(open(os.path.join(root, "p", gone_id, "index.html")).read() == before, "gone page written once, then left alone")
# An old-style gone page (forwarding script) is rewritten as a plain one, keeping its name.
open(os.path.join(root, "p", gone_id, "index.html"), "w").write(
    '<meta name="sip-page" content="gone"><meta property="og:title" content="Old &amp; Gone (no longer tracked)"><script>location.replace("/")</script>')
pages.write_all([p for p in P if p["id"] != gone_id], root, ORIGIN)
g = tags(os.path.join(root, "p", gone_id, "index.html"))
check(g.meta["og:title"] == "Old & Gone (no longer tracked)" and not any("location" in x for x in g.scripts), g.meta["og:title"])
pages.write_all(P, root, ORIGIN)
check("no longer tracked" not in tags(os.path.join(root, "p", gone_id, "index.html")).meta["og:title"], "comes back when the project does")
check("noindex" not in open(os.path.join(root, "p", gone_id, "index.html")).read(), "and can be listed again")

# A project whose id changed (an older permit joined it): a 301 in _redirects
# to the project under its new id, and the old copy goes.
moved = next(p for p in P if len(p.get("permitNumbers") or []) > 1)
old_id = "city-" + moved["permitNumbers"][-1].lower()
assert old_id != moved["id"]
os.makedirs(os.path.join(root, "p", old_id), exist_ok=True)
open(os.path.join(root, "p", old_id, "index.html"), "w").write("<title>Old name</title>")
open(os.path.join(root, "_redirects"), "w").write("/old-thing /about 301\n")
pages.write_all(P, root, ORIGIN)
rules = open(os.path.join(root, "_redirects")).read()
check(rules.startswith("/old-thing /about 301\n"), "hand-written rules kept")
check(f"/p/{old_id} /p/{moved['id']}/ 301" in rules and f"/p/{old_id}/* /p/{moved['id']}/ 301" in rules, rules)
check(not os.path.exists(os.path.join(root, "p", old_id, "index.html")), "old copy removed so the 301 applies")
check(old_id not in open(os.path.join(root, "sitemap.xml")).read(), "old id left out of the sitemap")
pages.write_all(P, root, ORIGIN)
check(open(os.path.join(root, "_redirects")).read() == rules, "the rule stays on the next build")
w = pages.write_all(P + [{"id": "bad id/../x", "name": "Bad"}], root, ORIGIN)
check(w and "can't be a page address" in w[0] and not os.path.exists(os.path.join(root, "x")), w)
w = pages.write_all(P + [dict(P[1])], root, ORIGIN)
check(w and "duplicate" in w[0], "refuses duplicate ids")
sm = open(os.path.join(root, "sitemap.xml")).read()
by = os.listdir(os.path.join(root, "by")) if os.path.isdir(os.path.join(root, "by")) else []
check(sm.count("<url>") == 13 + len(P) + len(hoods) + len(os.listdir(os.path.join(root, "d"))) + len(by), "sitemap lists everything current")
check("/privacy</loc>" in sm, "sitemap lists /privacy (#96)")
check("/corrections</loc>" in sm, "sitemap lists /corrections (#443)")
check(f"<loc>{ORIGIN}/projects/</loc>" in sm, "sitemap lists /projects/")
# Readability (issue 164): summaries, section links, permits folded after five.
F = pages.F
check(F.span_words(35) == "2 years and 11 months" and F.span_words(12) == "a year" and F.span_words(0) == "less than a month", "spans")
built = {"permits": [{"opened": "2023-12-20"}], "status": "Under Construction", "statusUpdated": "2026-11-28", "stageSinceExact": True}
check(F.progress_summary(built) == "Construction started 2 years and 11 months after the first permit was filed.", F.progress_summary(built))
check(F.progress_summary({**built, "stageSinceExact": False}).startswith("Construction started about "), "estimated dates say about")
check(F.progress_summary({"permits": [{"opened": "2026-03-02"}], "status": "Applied"}, "2026-12-04")
      == "In the city’s permit process for 9 months so far.", "applied: time since filing")
check(F.progress_summary({"permits": [], "status": "Applied"}, "2026-12-04") == "", "no permits, no summary")
check(F.progress_summary({**built, "status": "Pre-Application"}) == "", "pre-application: no summary")
check(F.site_summary({"acres": 0.49, "zoneName": "Office Retail", "siteUse": "Single-family home", "siteUseWhen": "now"})
      == "A 0.49-acre site zoned Office Retail, with a single-family home on it now.", "site summary")
check(F.site_summary({"acres": 0.49, "siteUse": "Retail - general mrchds"}) == "", "unclear land uses stay out of the summary")
many = {"id": "x", "name": "X", "status": "Applied", "permits": [{"id": f"P{i}", "type": "Water tap", "opened": f"2026-0{i}-01"} for i in range(1, 8)]
        + [{"id": "B1", "type": "Commercial Building New", "opened": "2025-01-01"}]}
tbl = F.permits_table(many)
check(tbl.index("B1") < tbl.index("P7") and tbl.count("<tr>") == 8 + 2 and "All 8 permits" in tbl, "building permit first; the rest folded")
# Phase 3 (issue 164): rank by homes, pace against similar projects, the neighborhood.
pool = [{"id": f"r{i}", "status": "Applied", "units": 100 - i, "neighborhoodCouncil": "Logan" if i % 2 else "Hillyard"} for i in range(20)]
check(pages.rank_of(pool[0], pool) == (1, False, 20, None), pages.rank_of(pool[0], pool))
import re as _re
plain_text = lambda h: _re.sub(r"<[^>]+>", "", h)
check(plain_text(pages.rank_line(pages.rank_of(pool[2], pool))) == "The 3rd-largest of 20 projects in Spokane’s pipeline, by homes.", "citywide top 10")
check('href="/glossary#g-pipeline-rank"' in pages.rank_line(pages.rank_of(pool[2], pool)), "rank links to the glossary")
check(pages.rank_of(pool[13], pool) is None, "neither top 10 nor top 3 nearby: no rank")
pv = pool + [{"id": f"pv{i}", "status": "Applied", "units": u, "neighborhoodCouncil": "Peaceful Valley"} for i, u in enumerate((70, 5, 4))]
check(pages.rank_of(pv[-3], pv) == (1, False, 3, "Peaceful Valley"), pages.rank_of(pv[-3], pv))
check(plain_text(pages.rank_line(pages.rank_of(pv[-3], pv))) == "The largest of 3 projects in Peaceful Valley’s pipeline, by homes.", "top in its neighborhood")
check(pages.rank_of(dict(pool[0], status="Complete"), pool) is None and pages.rank_of(dict(pool[0], status="Pre-Application"), pool) is None, "only the pipeline")
tie = pool + [dict(pool[2], id="twin")]
check(plain_text(pages.rank_line(pages.rank_of(pool[2], tie))).startswith("Tied for the 3rd-largest"), "ties say so")
check([pages.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22)] == ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd"], "ordinals")
def built(i, months):
    y, m = divmod(5 + months, 12)
    return {"id": f"u{i}", "status": "Under Construction", "buildingType": "Apartments", "stageSinceExact": True,
            "permits": [{"opened": "2023-06-01"}], "statusUpdated": f"{2023 + y}-{m + 1:02d}-01"}
under = [built(i, 10 + i) for i in range(11)]     # 10 to 20 months: median 15
tables = pages.pace_tables(under)
check(plain_text(pages.pace_line(under[0], tables, "2026-12-04")).endswith("faster than the median of a year and 4 months for similar projects (apartment buildings and other larger projects)."),
      pages.pace_line(under[0], tables, "2026-12-04"))
check("about the same as the median" in pages.pace_line(under[5], tables, "2026-12-04"), "within a month: about the same")
check("median" not in pages.pace_line(under[0], pages.pace_tables(under[:5]), "2026-12-04"), "under 10 similar projects: no comparison")
check("median" not in pages.pace_line(dict(under[0], buildingType="Duplex"), tables, "2026-12-04"), "compared only within its group")
old = [dict(u, permits=[{"opened": "2020-06-01"}]) for u in under]
check("median" not in pages.pace_line(under[0], pages.pace_tables(old), "2026-12-04"), "only projects filed since 2022 count")
hl = pages.hood_line("Logan", [{"status": "Applied", "units": 40}, {"status": "Under Construction", "units": 60}], None,
                     pages.F.Links(hoods=["logan"], slug=pages.slug))
check(hl[0].startswith('<a href="/n/logan/">Logan</a> has 2 housing projects with 100 homes, 60 of them under construction.') and "spine__grp" in hl[1], hl)

shutil.rmtree(root)

# The repo's own copy of the pages matches today's data
check(os.path.isfile(os.path.join(REPO, "og-card.png")), "site card exists")
from struct import unpack
with open(os.path.join(REPO, "og-card.png"), "rb") as f:
    head = f.read(24)
check(head[:8] == b"\x89PNG\r\n\x1a\n" and unpack(">II", head[16:24]) == (1200, 630), "card is a 1200x630 PNG")
for f in ["index.html", "stats.html", "about.html", "glossary.html"]:
    t = tags(os.path.join(REPO, f))
    check(t.meta.get("og:image", "").endswith("/og-card.png") and t.meta.get("og:image:width") == "1200", f"{f} uses the card")

# ---- in a browser
site, _ = make_site()
with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 860}, permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    target = next(p for p in P if p.get("units"))
    pg.goto(f"{SITE}/p/{target['id']}/")
    check(pg.locator("h1").inner_text() == target["name"], "project page is a page")
    pg.wait_for_selector(".smap__live .mdot")
    check(pg.locator(".smap__live .mdot").count() >= 2 and pg.locator(".mdot--me").count() == 1, "live map: the project and its neighbors")
    check(pg.locator(".spview:not([hidden])").count() == 1, "picture box shown")
    # Section headings stay pinned while their section scrolls (issue 164 follow-up).
    check(pg.locator(".psnav").count() == 0, "no section links")
    hed = pg.locator(".psec__hed").nth(1)
    pg.evaluate("el => scrollTo(0, el.closest('.psec').getBoundingClientRect().top + scrollY + 60)", hed.element_handle())
    pg.wait_for_timeout(100)
    check(abs(hed.bounding_box()["y"]) <= 1, f"section heading pinned to the top {hed.bounding_box()}")
    pg.evaluate("scrollTo(0, 0)")
    check(pg.locator("[data-share]").is_visible() and pg.locator("[data-copy]").is_visible(), "share buttons with the script")
    pg.locator("[data-copy]").click(); pg.wait_for_selector("#toast.is-on")
    check(pg.evaluate("navigator.clipboard.readText()") == f"{SITE}/p/{target['id']}/", "copies the page's address")
    pg.locator(".sbtn--ink").click(); pg.wait_for_url(f"{SITE}/?p={target['id']}")
    pg.wait_for_selector("#detail:not([hidden]) #detail-body > h2")
    check(pg.locator("#detail-body > h2").inner_text() == target["name"], "Open on the map opens the project")
    pg.goto(f"{SITE}/n/riverside/")
    pg.wait_for_selector(".smap__live .mdot")
    check(pg.locator(".smap__live .mdot").count() == sum(1 for p in P if p.get("neighborhoodCouncil") == "Riverside"), "a dot per Riverside project")
    pg.goto(f"{SITE}/d/2/"); check(pg.locator("h1").inner_text() == "City Council District 2", "district page")
    pg.goto(f"{SITE}/projects/"); check(pg.locator(".ptab tbody th a").count() == len(P), "/projects/ lists them all")

    # Without JavaScript: everything is still there, with a drawn map.
    nojs = b.new_context(viewport={"width": 390, "height": 844}, java_script_enabled=False)
    nq = nojs.new_page(); wire(nq, site)
    nq.goto(f"{SITE}/p/{target['id']}/")
    check(nq.locator("h1").inner_text() == target["name"] and nq.locator(".psec").count() >= 2, "no-JS: the facts")
    check(nq.locator(".smap__svg").is_visible() and not nq.locator("[data-share]").is_visible(), "no-JS: drawn map, no dead buttons")
    check(nq.evaluate("document.documentElement.scrollWidth") <= 390, "no-JS phone: nothing wider than the screen")
    nojs.close()

    # A long neighborhood name in the key numbers doesn't push the page, and the tab bar, sideways (issue 430).
    long_name = pages.F.key_numbers({"units": 24, "stories": 3}, (3, False, 10, "Emerson/Garfield"))
    for width in (320, 390):
        phone = b.new_context(viewport={"width": width, "height": 844}, is_mobile=True, has_touch=True)
        ph = phone.new_page(); wire(ph, site)
        ph.goto(f"{SITE}/p/{target['id']}/")
        ph.evaluate("html => { document.querySelector('.pstats').outerHTML = html; }", long_name)
        check(ph.locator(".pstat").count() == 3, "three key numbers")
        check(ph.evaluate("document.documentElement.scrollWidth") <= width, f"{width}: a long neighborhood name fits the phone")
        bar = ph.locator(".tabbar").bounding_box()
        check(bar["x"] >= 0 and bar["x"] + bar["width"] <= width, f"{width}: the tab bar fits the phone {bar}")
        tops = ph.evaluate("[...document.querySelectorAll('.pstat')].map(x => Math.round(x.getBoundingClientRect().top))")
        check(len(set(tops)) == 1, f"{width}: the key numbers stay on one row {tops}")
        phone.close()

    # The panel's rank (app.js projectRank) matches the page's (pages.rank_of).
    pg.goto(f"{SITE}/"); pg.wait_for_function("typeof state !== 'undefined' && state.projects.length")
    js = pg.evaluate("state.projects.map(p => [p.id, projectRank(p)])")
    for pid, r in js:
        py = pages.rank_of(next(p for p in P if p["id"] == pid), P)
        check((r is None and py is None) or (r and py and (r["n"], r["tied"], r["of"], r["hood"]) == py), f"{pid}: rank {r} vs {py}")
    # The page and the panel say the same things (one renderer's twin, issue #89).
    for p in sorted(P, key=lambda p: -len(p.get("fields") or []))[:5]:
        pg.goto(f"{SITE}/?p={p['id']}"); pg.wait_for_selector("#detail:not([hidden]) #detail-body > h2")
        pg.wait_for_selector("#pfull .pfull__body")   # full details load with the panel (issue 164 follow-up)
        panel = pg.evaluate("[...document.querySelectorAll('#detail .specs dt')].map(d => d.textContent.trim())")
        panel_dd = pg.evaluate("[...document.querySelectorAll('#detail .specs dd')].map(d => (d.childNodes[0] || {}).textContent || '')")
        stand = pg.locator("#detail .standfirst").inner_text() if pg.locator("#detail .standfirst").count() else ""
        pg.goto(f"{SITE}/p/{p['id']}/")
        page_dt = pg.evaluate("[...document.querySelectorAll('.spage__main .specs dt')].map(d => d.textContent.trim())")
        body = pg.locator(".spage__main").inner_text()
        panel = [pages.F.LABELS.get(x, x) for x in panel]   # shorter labels on the page (issue 164)
        check(set(panel) <= set(page_dt), f"{p['id']}: panel labels {set(panel) - set(page_dt)} missing on the page")
        for v in panel_dd:
            v = v.strip()
            if v and v not in ("View application",):
                check(v.split(" · ")[0] in body, f"{p['id']}: '{v}' missing on the page")
        check(not stand or stand in body, f"{p['id']}: standfirst")

    # Share links use the pages
    pg.goto(f"{SITE}/?hood=riverside"); pg.wait_for_function("typeof map !== 'undefined' && map && state.list")
    pg.locator("#share-view").click()
    bt = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(pg.locator('.menu [data-item="bluesky"]').get_attribute("href")).query))["text"]
    check(bt.endswith(f"{SITE}/n/riverside/"), f"one neighborhood shares its page: {bt}")
    pg.keyboard.press("Escape")
    pg.goto(f"{SITE}/?district=3"); pg.wait_for_function("typeof map !== 'undefined' && map && state.list")
    pg.locator("#share-view").click()
    check(pg.locator('.menu [data-item="linkedin"]').get_attribute("href").endswith(urllib.parse.quote(f"{SITE}/d/3/", safe="")), "one district shares its page")
    pg.keyboard.press("Escape")
    pg.goto(f"{SITE}/?hood=riverside&size=100"); pg.wait_for_function("typeof map !== 'undefined' && map && state.list")
    pg.locator("#share-view").click()
    rd = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(pg.locator('.menu [data-item="reddit"]').get_attribute("href")).query))["url"]
    check("hood=riverside" in rd and "size=100" in rd, f"other filters share the full view: {rd}")
    pg.keyboard.press("Escape")
    pg.goto(f"{SITE}/?p={target['id']}"); pg.wait_for_selector("[data-share-project]")
    pg.locator("[data-share-project]").click()
    pg.locator('.menu [data-item="copy"]').click(); pg.wait_for_selector("#toast.is-on")
    check(pg.evaluate("navigator.clipboard.readText()") == f"{SITE}/p/{target['id']}/", "project link is its page")
    check(not errors, errors)
    b.close()
print(f"{ok} checks passed")
