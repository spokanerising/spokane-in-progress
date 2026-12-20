"""Embeds (embed/, issue 335): the pipeline counter and the project card, shown
in iframes on another site, served with the headers _headers gives them.
Numbers match the public data (and so the site); links go back to the right
page; a project that moved follows, one that left says so; bad parameters and
hostile text are harmless; a stale snapshot says when it's from; dark mode,
320 px phones and the keyboard work; nothing loads from elsewhere. The same
host can read /open-data/ with fetch, but can't frame the map or /admin/.
Covers embed/embed.js, embed/embed.css, embed/counter/index.html, embed/project/index.html."""
import json, mimetypes, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
from playwright.sync_api import sync_playwright
sys.path.insert(0, REPO)
import open_data

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

HOST = "https://host.test"
site, data = make_site(with_facts=False)
shutil.copytree(os.path.join(REPO, "embed"), os.path.join(site, "embed"))
shutil.copy(os.path.join(REPO, "_headers"), os.path.join(site, "_headers"))
os.makedirs(os.path.join(site, "admin"), exist_ok=True)
shutil.copy(os.path.join(REPO, "admin", "index.html"), os.path.join(site, "admin", "index.html"))

# Data with the cases to show: an AI-tidied description, hostile text, units.
ps = data["projects"]
card = next(p for p in ps if p.get("units") and p.get("neighborhoodCouncil") and p["status"] == "Under Construction")
card.update(description="Forty homes in four stories.", descriptionCity="NEW 4 STORY 40 UNIT APT")
evil = next(p for p in ps if p is not card)
evil["name"] = '<img src=x onerror="window.__pwned=1">Evil & Co'
evil["description"] = "<script>window.__pwned=1</script>"
json.dump(data, open(os.path.join(site, "projects.json"), "w"))
check(open_data.write(site) == [], "the snapshot writes")
OD = os.path.join(site, "open-data", "v1")
summary = json.load(open(os.path.join(OD, "summary.json")))
areas = json.load(open(os.path.join(OD, "areas.json")))["areas"]
ids_path = os.path.join(OD, "ids.json")
ids = json.load(open(ids_path))
ids["moved"]["old-id-1"] = card["id"]
json.dump(ids, open(ids_path, "w"))
PIPE = summary["groups"]["pipeline"]["homes"]


# ---- headers as Cloudflare Pages applies them from _headers ------------------
def rules():
    out, cur = [], None
    for line in open(os.path.join(site, "_headers"), encoding="utf-8"):
        line = line.rstrip("\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            pat = "^" + re.sub(r":[a-z]+", "[^/]+", re.escape(line.strip()).replace(r"\*", ".*").replace(r"\:", ":")) + "$"
            cur = (re.compile(pat), [])
            out.append(cur)
        else:
            cur[1].append(line.strip())
    return out
RULES = rules()

def headers_for(path):
    h = {}
    for pat, lines in RULES:
        if not pat.match(path):
            continue
        for ln in lines:
            if ln.startswith("! "):
                h.pop(ln[2:].strip().lower(), None)
            else:
                k, v = ln.split(":", 1)
                k = k.strip().lower()
                h[k] = f"{h[k]}, {v.strip()}" if k in h else v.strip()
    return h

check("frame-ancestors *" in headers_for("/embed/counter/")["content-security-policy"], "embeds may be framed")
check("x-frame-options" not in headers_for("/embed/counter/"), "no SAMEORIGIN on embeds")
check(headers_for("/embed/project/")["content-security-policy"].count("default-src") == 1, "one policy, not two joined")
for path in ("/", "/stats", "/admin/", "/p/x/", "/open-data/v1/summary.json"):
    hh = headers_for(path)
    check(hh.get("x-frame-options") == "SAMEORIGIN" and "frame-ancestors 'self'" in hh["content-security-policy"], f"{path}: not frameable")
check(headers_for("/open-data/v1/summary.json").get("access-control-allow-origin") == "*", "data readable cross-origin")
check("access-control-allow-origin" not in headers_for("/projects.json"), "the rest isn't")

def serve(route):
    path = "/" + route.request.url.split("site.test/", 1)[1].split("?")[0].split("#")[0]
    full = os.path.join(site, path.lstrip("/"))
    if os.path.isdir(full):
        full = os.path.join(full, "index.html")
    if not os.path.isfile(full):
        return route.fulfill(status=404, body="nope", headers=headers_for(path))
    kind = mimetypes.guess_type(full)[0] or "application/octet-stream"
    route.fulfill(status=200, body=open(full, "rb").read(), content_type=kind, headers=headers_for(path))

HOST_PAGE = f"""<!doctype html><html><body style="margin:0;padding:10px">
<iframe id="c" name="c" title="Housing pipeline" src="{SITE}/embed/counter/" style="width:100%;height:260px;border:0"></iframe>
<iframe id="a" name="a" title="Pipeline in an area" src="{SITE}/embed/counter/?area={areas[0]['id']}" style="width:100%;height:260px;border:0"></iframe>
<iframe id="p" name="p" title="Project" src="{SITE}/embed/project/?id={card['id']}" style="width:100%;height:520px;border:0"></iframe>
<iframe id="m" name="m" title="The map" src="{SITE}/" style="width:100%;height:200px;border:0"></iframe>
<iframe id="x" name="x" title="Admin" src="{SITE}/admin/" style="width:100%;height:200px;border:0"></iframe>
</body></html>"""

def frame(pg, name):
    return pg.frame(name=name)

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1000, "height": 1400})
    pg = ctx.new_page()
    errors, outside, messages = [], [], []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and "embed" in (m.location or {}).get("url", "") and errors.append(m.text))
    wire(pg, site)
    pg.route(f"{SITE}/**", serve)
    pg.route(f"{HOST}/**", lambda r: r.fulfill(status=200, body=HOST_PAGE, content_type="text/html"))
    pg.on("request", lambda r: (not r.url.startswith((SITE, HOST, "data:"))) and outside.append(r.url))

    pg.goto(f"{HOST}/news")
    pg.wait_for_timeout(300)
    c, a, p = frame(pg, "c"), frame(pg, "a"), frame(pg, "p")
    for f in (c, a, p):
        f.wait_for_selector("#embed:not([aria-busy]) .w, #embed:not([aria-busy]) article")

    # ---- the counter: the headline number and its split ----------------------
    check(c.locator(".big").inner_text() == f"{PIPE:,}", f"counter = pipeline homes {PIPE:,}")
    keys = c.locator(".key li").all_inner_texts()
    for code in ("applied", "approved", "construction"):
        check(any(f"{summary['byStage'][code]['homes']:,}" in k for k in keys), f"key has {code}")
    check(c.locator(".bar span").count() == sum(1 for x in ("applied", "approved", "construction") if summary["byStage"][x]["homes"]), "bar")
    check(c.locator(".foot a").get_attribute("href") == f"{SITE}/", "See the map goes to the map")
    check(c.locator(".foot a").get_attribute("target") == "_blank", "links open outside the frame")
    want = sum(areas[0]["byStage"][x]["homes"] for x in ("applied", "approved", "construction"))
    check(a.locator(".big").inner_text() == f"{want:,}", f"area counter = {want}")
    check(areas[0]["name"].lower() in a.locator(".kick").inner_text().lower(), "area named")
    check(a.locator(".foot a").get_attribute("href") == areas[0]["url"], "area links to its page")

    # ---- the project card ------------------------------------------------------
    check(p.locator(".name").inner_text() == card["name"], "card name")
    check(p.locator(".name a").get_attribute("href").endswith(f"/p/{card['id']}/"), "name links to the project page")
    check(p.locator(".chip").inner_text() == "Under construction", "stage label")
    check(f"{card['units']:,}" in p.locator(".facts").inner_text(), "homes")
    check(p.locator(".steps [aria-current]").inner_text() == "Building", "the track marks where it is")
    check(p.locator(".ai summary").inner_text().endswith("Tidied by AI"), "Tidied by AI shown")
    check(not p.locator(".ai p").first.is_visible(), "closed until asked")
    p.locator(".ai summary").focus()
    pg.keyboard.press("Enter")
    check("NEW 4 STORY 40 UNIT APT" in p.locator(".ai").inner_text(), "Enter opens the city's text")

    # ---- protected pages stay protected --------------------------------------
    for name in ("m", "x"):
        f = frame(pg, name)
        check(f.url.startswith("chrome-error:") or f.url in ("", "about:blank") or not f.locator("body *").count(),
              f"{name}: another site can't frame it ({f.url})")

    # ---- a host page can read the data with fetch ------------------------------
    got = pg.evaluate(f"fetch('{SITE}/open-data/v1/summary.json').then(r => r.json()).then(j => j.groups.pipeline.homes)")
    check(got == PIPE, "cross-origin fetch of the data works")
    # (Whether other files are refused is checked on the headers above:
    # Playwright's stand-in responses skip the browser's CORS check.)

    check(not outside, f"nothing from other hosts: {outside[:3]}")

    # ---- one embed at a time: odd cases ---------------------------------------
    def embed(path, width=390, theme=None):
        e = ctx.new_page()
        e.set_viewport_size({"width": width, "height": 900})
        e.on("pageerror", lambda x: errors.append(str(x)))
        wire(e, site)
        e.route(f"{SITE}/**", serve)
        e.goto(f"{SITE}{path}")
        e.wait_for_selector("#embed:not([aria-busy])")
        return e

    e = embed(f"/embed/project/?id={evil['id']}")
    check(e.locator(".name").inner_text().startswith('<img src=x onerror="window.__pwned=1">'), "hostile name shown as text")
    check(e.locator("#embed img, #embed script").count() == 0 and not e.evaluate("window.__pwned"), "no markup runs")
    e.close()

    e = embed("/embed/project/?id=old-id-1")
    check(e.locator(".name").inner_text() == card["name"], "a merged id shows the project that has it now")
    e.close()
    e = embed("/embed/project/?id=gone-project")
    check("no longer tracked" in e.locator(".kick").inner_text().lower(), "a project that left says so")
    check(e.locator(".foot a").get_attribute("href") == f"{SITE}/", "and links to the map")
    e.close()
    for bad in ("../../admin", "%3Cscript%3E", ""):
        e = embed(f"/embed/project/?id={bad}")
        check("no project chosen" in e.locator(".kick").inner_text().lower(), f"bad id {bad!r}: a plain notice")
        e.close()
    for bad in ("https://evil.test/x.json", "n/%3Cscript%3E", "n/nowhere-at-all"):
        e = embed(f"/embed/counter/?area={bad}")
        check("area not found" in e.locator(".kick").inner_text().lower(), f"bad area {bad!r}: a plain notice")
        e.close()

    # Dark mode on request, and a phone 320 px wide with nothing cut off.
    for path in ("/embed/counter/?theme=dark", f"/embed/project/?id={card['id']}&theme=dark"):
        e = embed(path, width=320)
        check(e.evaluate("document.documentElement.dataset.theme") == "dark", f"{path}: dark")
        check(e.evaluate("document.documentElement.scrollWidth <= 320"), f"{path}: fits 320 px")
        e.close()
    e = embed("/embed/counter/?theme=sepia")
    check(not e.evaluate("document.documentElement.dataset.theme"), "an unknown theme is ignored")
    e.close()

    # A stale snapshot says when it's from.
    man_path = os.path.join(OD, "manifest.json")
    man = json.load(open(man_path))
    man["generated"] = "2026-01-02T13:00:00+00:00"
    json.dump(man, open(man_path, "w"))
    e = embed("/embed/counter/")
    check("Last updated Jan. 2, 2026" in e.locator(".foot").inner_text(), "stale data says when it's from")
    e.close()

    # The data can't be reached: a plain notice, no error.
    e = ctx.new_page()
    wire(e, site)
    e.route(f"{SITE}/**", serve)
    e.route(f"{SITE}/open-data/**", lambda r: r.fulfill(status=500, body="down"))
    e.goto(f"{SITE}/embed/counter/")
    e.wait_for_selector("#embed:not([aria-busy])")
    check("couldn’t load" in e.locator(".kick").inner_text().lower(), "the data down: a plain notice")
    e.close()

    check(not errors, f"no script errors: {errors[:3]}")
    b.close()

print(f"test_embeds: {ok} checks passed")
