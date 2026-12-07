"""The home page, Stats and the Glossary without JavaScript (issue #89,
phases 2 and 3).

prerender.py's blocks: the same numbers as the scripts, a block for every
marked spot, each the same element (tag and id) as the spot it replaces,
every Glossary term, and JSON-LD that parses. The middleware
(functions/_middleware.js, in Node) fills the spots the same way Python
does, asks for the whole page, drops the file's ETag, and serves the page as
it is when data/prerender.json is missing. In a browser the scripts still
draw over the filled pages with no errors. Also: titles, descriptions and
JSON-LD on the home page and the project pages, and the sitemap's dates."""
import json, os, re, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
import prerender, pages
from harness import make_site, wire, SITE

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

def lds(text):
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)]

site, data = make_site(with_facts=False)
gloss = json.load(open(os.path.join(REPO, "glossary.json"), encoding="utf-8"))
B = prerender.blocks(data, gloss)
city = data["totals"]["city"]
homes = lambda names: sum(city[s]["homes"] for s in names)
num = lambda n: f"<b>{n:,}</b>"

# ---- the numbers match the scripts' ------------------------------------------
pipe, building, proposed = homes(prerender.PIPELINE), homes(["Under Construction"]), homes(["Pre-Application"])
for key in ("home-lede", "stats-dek"):
    check(num(pipe) in B[key] and num(building) in B[key] and num(proposed) in B[key], f"{key}: pipeline, building, proposed")
check(f"{sum(v['homes'] for v in city.values()):,} homes, by stage" in B["home-stamp"], "home-stamp: every home")
check(f"covering {len(data['projects'])} projects" in B["stats-asof"], "stats-asof: project count")
flow = re.findall(r'<th scope="row">([^<]+)</th><td>([^<]+)</td><td>([^<]+)</td>', B["stats-flow"])
check(sum(int(p.replace(",", "")) for _, p, _ in flow if p != "–") == sum(v["projects"] for v in city.values()), "stats-flow: every project")
type_projects = sum(int(p.replace(",", "")) for _, p, _ in re.findall(r'<th scope="row">([^<]+)</th><td>([^<]+)</td><td>([^<]+)</td>', B["stats-type"]) if p != "–")
check(type_projects == len(data["projects"]), "stats-type: every project once")

# ---- a block for every spot, the same element --------------------------------
for f in ("index.html", "stats.html", "glossary.html", "latest.html"):
    text = open(os.path.join(REPO, f), encoding="utf-8").read()
    spots = prerender.MARK.findall(text)
    check(spots, f"{f}: has marked spots")
    for key, inner in spots:
        check(key in B, f"{f}: a block for {key}")
        if key.startswith("ld-"):
            check(inner == "" and B[key].startswith('<script type="application/ld+json">'), f"{f}: {key} is JSON-LD")
            continue
        if key in ("stats-card", "latest-card"):
            check(re.findall(r'<meta (?:property|name)="([^"]+)"', inner) == re.findall(r'<meta (?:property|name)="([^"]+)"', B[key]), f"{f}: the same share tags")
            continue
        tag = lambda h: re.match(r"\s*<(\w+)[^>]*\bid=\"([^\"]+)\"", h).groups()
        check(tag(inner) == tag(B[key]), f"{f}: {key} is the same element: {tag(inner)} vs {tag(B[key])}")
    filled = prerender.fill(text, B)
    for blob in lds(filled):
        check(blob.get("@context") == "https://schema.org", f"{f}: JSON-LD parses")
    check("Loading" not in re.sub(r"<script.*?</script>", "", filled, flags=re.S) or f == "index.html", f"{f}: no Loading… once filled")

home = prerender.fill(open(os.path.join(REPO, "index.html"), encoding="utf-8").read(), B)
title = re.search(r"<title>(.*?)</title>", home).group(1)
desc = re.search(r'<meta name="description" content="([^"]*)">', home).group(1)
check(title == "Spokane in Progress: Map of housing being built in Spokane" and len(title) <= 60, f"home title: {title}")
check(50 <= len(desc) <= 160 and "Spokane" in desc, f"home description: {desc}")
types = {t.get("@type") for blob in lds(home) for t in blob.get("@graph", [blob])}
check({"WebSite", "Person", "Dataset"} <= types, f"home JSON-LD: {types}")
ds = next(t for blob in lds(home) for t in blob.get("@graph", [blob]) if t.get("@type") == "Dataset")
check(ds["license"].startswith("https://creativecommons.org/licenses/by/4.0") and ds["creditText"] == prerender.CREDIT
      and {d["contentUrl"].rsplit("/", 1)[1] for d in ds["distribution"]} == {"projects.csv", "projects.json"}, "Dataset: license, credit, files")

ids = {t["id"] for g in gloss["groups"] for t in g["terms"]}
check(set(re.findall(r'<dt id="g-([^"]+)">', B["glossary-list"])) == ids, "Glossary: every term")
dts = json.loads(re.search(r">(.*)</script>", B["ld-glossary"]).group(1))
check(dts["@type"] == "DefinedTermSet" and len(dts["hasDefinedTerm"]) == len(ids), "DefinedTermSet: every term")

# ---- the middleware fills the same way, and fails safe ------------------------
d = tempfile.mkdtemp()
shutil.copy(os.path.join(REPO, "functions", "_middleware.js"), os.path.join(d, "mw.mjs"))
stats_html = open(os.path.join(REPO, "stats.html"), encoding="utf-8").read()
json.dump({"page": stats_html, "blocks": B}, open(os.path.join(d, "in.json"), "w"))
open(os.path.join(d, "t.mjs"), "w").write("""
import fs from "node:fs";
const mw = await import("./mw.mjs");
const { page, blocks } = JSON.parse(fs.readFileSync("in.json", "utf8"));
const seen = [];
const ctx = (path, assets, method = "GET") => ({
  request: new Request("https://projects.spokanerising.com" + path, { method, headers: { "if-none-match": "abc", "user-agent": "Mozilla/5.0" } }),
  next: async (req) => { seen.push(req ? req.headers.get("if-none-match") : "untouched"); return new Response(page, { headers: { "content-type": "text/html; charset=utf-8", etag: "abc", "content-length": "1" } }); },
  env: { ASSETS: { fetch: async () => assets } },
});
const good = () => new Response(JSON.stringify({ blocks }), { headers: { "content-type": "application/json" } });
const r1 = await mw.onRequest(ctx("/stats", good()));
const r2 = await mw.onRequest(ctx("/stats", new Response("nope", { status: 404 })));
const r3 = await mw.onRequest(ctx("/stats", new Response("{bad json")));
const r4 = await mw.onRequest(ctx("/p/x/", good()));
const r5 = await mw.onRequest(ctx("/stats", good(), "HEAD"));
const r6 = await mw.onRequest(ctx("/p/x/full.html", good()));
const r7 = await mw.onRequest(ctx("/p/x/full", good()));
console.log(JSON.stringify({ filled: await r1.text(), etag: r1.headers.get("etag"), len: r1.headers.get("content-length"),
  missing: await r2.text(), bad: await r3.text(), other: await r4.text(), head: await r5.text(), seen, frag: [r6.headers.get("x-robots-tag"), r7.headers.get("x-robots-tag"), r4.headers.get("x-robots-tag"), await r6.text() === page],
  js_fill: mw.fill(page, blocks) }));
""")
res = subprocess.run(["node", "t.mjs"], cwd=d, capture_output=True, text=True, timeout=60)
check(res.returncode == 0, res.stderr)
out = json.loads(res.stdout)
py = prerender.fill(stats_html, B)
check(out["js_fill"] == py, "JavaScript and Python fill pages the same way")
check(out["filled"] == py and out["etag"] is None and out["len"] is None, "middleware serves the filled page without the file's ETag")
check(out["missing"] == stats_html and out["bad"] == stats_html, "no data/prerender.json, or a broken one: the page as it is")
check(out["other"] == stats_html and out["head"] == stats_html, "other pages and HEAD requests pass through")
check(out["seen"][:3] == [None, None, None], "asks for the whole page (no If-None-Match)")
check(out["frag"] == ["noindex", "noindex", None, True], f"the panel's full.html chunks are noindex, pages aren't: {out['frag']}")
shutil.rmtree(d)

# ---- project and area pages: JSON-LD, sitemap dates ---------------------------
some = next(p for p in data["projects"] if p.get("address") and p.get("neighborhoodCouncil"))
text = open(os.path.join(site, "p", some["id"], "index.html"), encoding="utf-8").read()
kinds = {t["@type"]: t for blob in lds(text) for t in blob.get("@graph", [blob])}
check({"BreadcrumbList", "Place"} <= set(kinds), f"project page JSON-LD: {set(kinds)}")
check(kinds["Place"]["address"]["streetAddress"] == some["address"] and "geo" in kinds["Place"], "Place: address and map point")
crumbs = kinds["BreadcrumbList"]["itemListElement"]
check(crumbs[-1]["item"] == f"{SITE}/p/{some['id']}/" and crumbs[0]["item"] == f"{SITE}/", "breadcrumbs: home to the page")
hood = os.path.join(site, "n", pages.slug(some["neighborhoodCouncil"]), "index.html")
check(any(t["@type"] == "BreadcrumbList" for blob in lds(open(hood, encoding="utf-8").read()) for t in blob.get("@graph", [blob])), "area page breadcrumbs")

dates = json.load(open(os.path.join(site, pages.DATES_FILE)))
sm = open(os.path.join(site, "sitemap.xml"), encoding="utf-8").read()
me = f"/p/{some['id']}/"
check(f"<loc>{SITE}{me}</loc><lastmod>{dates[me]}</lastmod>" in sm, "sitemap: a project's lastmod")
check(re.search(r"<loc>[^<]*/about</loc></url>", sm), "About has no lastmod")
# A page whose only change is its "Last checked" date keeps its date.
path = os.path.join(site, "p", some["id"], "index.html")
old = open(path, encoding="utf-8").read()
check(pages.content_key("a. Last checked against city records Dec. 3, 2026.</p>") == pages.content_key("a. Last checked against city records Jan. 1, 2027.</p>"), "content_key ignores the date")
dates[me] = "2020-01-01"
json.dump(dates, open(os.path.join(site, pages.DATES_FILE), "w"))
for p in data["projects"]:
    p["lastVerified"] = "2031-01-02"
pages.write_all(data["projects"], site, SITE, data.get("totals"), data.get("streetViewKey"), "2031-01-02")
after = json.load(open(os.path.join(site, pages.DATES_FILE)))
if "Last checked" in old:
    check(after[me] == "2020-01-01", "only the Last checked date moved: the page keeps its date")
some["units"] = (some.get("units") or 0) + 7
pages.write_all(data["projects"], site, SITE, data.get("totals"), data.get("streetViewKey"), "2031-01-03")
check(json.load(open(os.path.join(site, pages.DATES_FILE)))[me] == "2031-01-03", "a real change dates the page")

# ---- in a browser, the scripts draw over the filled pages ---------------------
for f in ("index.html", "stats.html", "glossary.html"):
    p = os.path.join(site, f)
    text = prerender.fill(open(p, encoding="utf-8").read(), B)
    open(p, "w", encoding="utf-8").write(text)
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    pg.goto(f"{SITE}/stats.html")
    pg.wait_for_selector("#chart-flow .flow", timeout=30000)
    check(pg.locator("#chart-type .bars").count() == 1 and pg.locator("#chart-hood .chart__title").count() == 1, "Stats: the charts replace the tables")
    check(pg.locator("figure#chart-flow").count() == 1 and pg.locator("#dek").count() == 1, "Stats: each spot once")
    check(pg.locator("#dek b").count() >= 3 and pg.locator("#stats .stat").count() >= 2, f"Stats: the dek and key numbers: {pg.locator('#dek').inner_html()[:300]} / {pg.locator('#stats .stat').count()}")
    pg.goto(f"{SITE}/glossary.html")
    pg.wait_for_function("document.querySelectorAll('#glossary dt').length > 0")
    check(pg.locator("#glossary dt").count() == len(ids) and pg.locator("#glossary-jumps li").count() == len(gloss["groups"]), "Glossary: every term once")
    check(pg.locator("#glossary .gentry__more, #glossary .gentry__see").count() > 0, "Glossary: the script's full entries")
    pg.goto(f"{SITE}/index.html")
    pg.wait_for_function("!document.querySelector('#lede').classList.contains('is-loading')")
    check(pg.locator("#lede").count() == 1 and "homes are working their way" in pg.locator("#lede").inner_text(), "home: one headline")
    check(not errors, f"no script errors: {errors}")
    b.close()
shutil.rmtree(site)
print(f"{ok} checks passed")
