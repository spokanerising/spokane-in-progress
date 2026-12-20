"""Chart and map embeds (embed/chart/, embed/map/, issue 335), shown in iframes
on another site with the headers _headers gives them. Drawn by the chart
builder's own code, so a chart embed has the builder's numbers and words for
the same settings; the map's homes add up to the pipeline counter's; the
map's list is a real table, five rows showing and the rest a keypress away;
links open the full view outside the frame; hostile text stays text; the
embeds' strict policy (no style attributes, nothing from elsewhere) holds;
dark mode, 320 px phones and stale data work. The builder hands out the
snippet, and /use-the-data shows each embed with its snippet and pickers.
Covers embed/chart/index.html, embed/map/index.html, the embed parts of
chart-builder.js and embed/embed.css, the builder's Embed row,
use-the-data.html and use-the-data.js."""
import json, mimetypes, os, re, shutil, sys
from urllib.parse import quote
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
check(open_data.write(site) == [], "the snapshot writes")
summary = json.load(open(os.path.join(site, "open-data", "v1", "summary.json")))
PIPE = summary["groups"]["pipeline"]["homes"]
HOODS = sorted({p["neighborhoodCouncil"] for p in data["projects"] if p.get("neighborhoodCouncil")})


# ---- headers as Cloudflare Pages applies them from _headers (as test_embeds.py) ----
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

for path in ("/embed/chart/", "/embed/map/"):
    hh = headers_for(path)
    check("frame-ancestors *" in hh["content-security-policy"] and "x-frame-options" not in hh, f"{path}: frameable")
    check("style-src 'self';" in hh["content-security-policy"], f"{path}: no inline styles allowed")
check(headers_for("/charts/").get("x-frame-options") == "SAMEORIGIN", "the builder itself isn't frameable")
check("frame-src 'self'" in headers_for("/use-the-data")["content-security-policy"], "the site may show its own embeds")

def serve(route):
    path = "/" + route.request.url.split("site.test/", 1)[1].split("?")[0].split("#")[0]
    full = os.path.join(site, path.lstrip("/"))
    if os.path.isdir(full):
        full = os.path.join(full, "index.html")
    if not os.path.isfile(full):
        return route.fulfill(status=404, body="nope", headers=headers_for(path))
    kind = mimetypes.guess_type(full)[0] or "application/octet-stream"
    route.fulfill(status=200, body=open(full, "rb").read(), content_type=kind, headers=headers_for(path))

CHART = "?by=type&m=projects"
EVIL = '<img src=x onerror="window.__pwned=1">Evil'
HOST_PAGE = f"""<!doctype html><html><body style="margin:0;padding:10px">
<iframe name="m" title="Map" src="{SITE}/embed/map/" style="width:100%;height:900px;border:0"></iframe>
<iframe name="d" title="Districts" src="{SITE}/embed/map/?by=district" style="width:100%;height:900px;border:0"></iframe>
<iframe name="c" title="Chart" src="{SITE}/embed/chart/{CHART}" style="width:100%;height:900px;border:0"></iframe>
<iframe name="e" title="Hostile" src="{SITE}/embed/chart/?h={quote(EVIL)}" style="width:100%;height:600px;border:0"></iframe>
</body></html>"""

# Every policy refusal, from every frame (style attributes included).
WATCH = "addEventListener('securitypolicyviolation', (e) => console.error('CSP ' + e.violatedDirective + ' ' + e.blockedURI))"

def drawn(f):
    f.wait_for_selector("#plot svg, #plot .btable, #plot .builder__blocked")

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 700, "height": 1400})
    ctx.add_init_script(WATCH)
    pg = ctx.new_page()
    errors, outside = [], []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
    wire(pg, site)
    pg.route(f"{SITE}/**", serve)
    pg.route(f"{HOST}/**", lambda r: r.fulfill(status=200, body=HOST_PAGE, content_type="text/html"))
    pg.on("request", lambda r: (not r.url.startswith((SITE, HOST, "data:"))) and outside.append(r.url))
    pg.goto(f"{HOST}/council")
    m, d, c, e = (pg.frame(name=n) for n in "mdce")
    for f in (m, d, c, e):
        drawn(f)
    m.wait_for_selector("#list table")

    # ---- the map: every neighborhood shaded, the list adds up to the counter ----
    check(m.locator("#plot svg path").count() == len(HOODS), "one shape per neighborhood council")
    rows = m.locator("#list tbody tr")
    check(rows.count() == len(HOODS), f"the list has every council ({rows.count()})")
    check(m.locator("#list tbody tr:not([hidden])").count() == 5, "five showing")
    homes = sum(int(x.replace(",", "")) for x in m.locator("#list tbody td:nth-of-type(1)").all_inner_texts())
    away = m.evaluate("(ChartBuilder.result().rows.find((r) => r.unknown) || {}).value || 0")
    check(homes + away == PIPE, f"map homes {homes} + unmapped {away} = the counter's pipeline {PIPE}")
    rates = [float(x.replace(",", "")) for x in m.locator("#list tbody td:nth-of-type(2)").all_inner_texts() if x != "–"]
    check(rates == sorted(rates, reverse=True), "highest rate first, as the map shades")
    check("per 1,000 households" in m.locator("#hed").inner_text() + m.locator("#sub").inner_text(), "says what it measures")
    check(m.locator("#plot svg").get_attribute("aria-label").endswith("The table under the map gives every number."), "the map points to its list")
    more = m.locator("#list .emore")
    check(more.get_attribute("aria-expanded") == "false" and str(len(HOODS)) in more.inner_text(), "Show all")
    more.focus()
    pg.keyboard.press("Enter")
    check(m.locator("#list tbody tr:not([hidden])").count() == len(HOODS), "Enter shows them all")
    check(m.evaluate("document.activeElement.classList.contains('emore')") and m.locator("#list .emore").get_attribute("aria-expanded") == "true", "focus stays on the button")
    link = m.locator("#foot a")
    check(link.get_attribute("href") == f"{SITE}/" and link.get_attribute("target") == "_blank", "links to the map, outside the frame")
    sw = m.locator("#legend i").first.evaluate("(i) => getComputedStyle(i).backgroundColor")
    check(sw not in ("", "rgba(0, 0, 0, 0)", "transparent"), f"key swatches colored under the strict policy ({sw})")
    check(d.locator("#list thead th").first.inner_text().lower().startswith("council district") and d.locator("#list tbody tr").first.inner_text().startswith("District"), "?by=district")

    # ---- a chart: the builder's own numbers and words for the same settings ----
    b2 = ctx.new_page()
    wire(b2, site)
    b2.route(f"{SITE}/**", serve)
    b2.goto(f"{SITE}/charts/{CHART}")
    b2.wait_for_selector("#plot svg")
    check(c.locator("#hed").inner_text() == b2.locator("#hed").inner_text(), "same headline as the builder")
    check(c.locator("#plot .visually-hidden").text_content() == b2.locator("#plot .visually-hidden").text_content(), "same numbers as the builder")
    check(c.locator("#locked").inner_text() == b2.locator("#locked").inner_text(), "same notes and source")
    check(c.locator("#foot a").get_attribute("href") == f"{SITE}/charts/{CHART}", "opens in the builder with its settings")
    check(c.locator("#controls, #embed-code").count() == 0, "no controls in the embed")
    # The builder's Embed row hands out this embed.
    code = b2.locator("#embed-code").input_value()
    check(f'src="{SITE}/embed/chart/{CHART}"' in code and 'title="' in code and "loading=\"lazy\"" in code, f"the snippet: {code}")
    b2.close()

    check(e.locator("#hed").inner_text() == EVIL and e.locator("#figure img").count() == 0 and not e.evaluate("window.__pwned"), "hostile headline stays text")
    check(not outside, f"nothing from other hosts: {outside[:3]}")

    # ---- one embed at a time: phones, dark, stale -------------------------------
    def embed(path, width=320):
        x = ctx.new_page()
        x.set_viewport_size({"width": width, "height": 900})
        x.on("pageerror", lambda y: errors.append(str(y)))
        x.on("console", lambda y: y.type == "error" and errors.append(y.text))
        wire(x, site)
        x.route(f"{SITE}/**", serve)
        x.goto(f"{SITE}{path}")
        drawn(x)
        return x
    for path in ("/embed/map/?theme=dark", f"/embed/chart/{CHART}&theme=dark"):
        x = embed(path)
        check(x.evaluate("document.documentElement.dataset.theme") == "dark", f"{path}: dark")
        check(x.evaluate("document.documentElement.scrollWidth <= 320"), f"{path}: fits 320 px")
        x.close()
    p = json.load(open(os.path.join(site, "projects.json")))
    p["builtAt"] = "2026-01-02T13:00:00+00:00"
    json.dump(p, open(os.path.join(site, "projects.json"), "w"))
    x = embed("/embed/chart/")
    check("Last updated Jan. 2, 2026" in x.locator("#foot").inner_text(), "stale data says when it's from")
    x.close()

    # ---- Use the data: a preview and a snippet for each, the pickers change both ----
    u = ctx.new_page()
    u.on("pageerror", lambda y: errors.append(str(y)))
    wire(u, site, csp=headers_for("/use-the-data")["content-security-policy"])
    u.route(f"{SITE}/**", serve)
    u.goto(f"{SITE}/use-the-data.html")
    u.wait_for_function("document.querySelector('#code-project').value.includes('/embed/project/?id=')")
    O = "https://projects.spokanerising.com"
    check(f'src="{O}/embed/counter/"' in u.locator("#code-counter").input_value(), "counter snippet, the production address")
    hood = next(a for a in json.load(open(os.path.join(site, "open-data", "v1", "areas.json")))["areas"] if a["kind"] == "neighborhoodCouncil")
    u.select_option("#pick-area", hood["id"])
    code = u.locator("#code-counter").input_value()
    check(f"/embed/counter/?area={hood['id']}" in code and hood["name"] in code, "picking an area changes the snippet")
    check(u.locator('[data-embed-kind="counter"] iframe').get_attribute("src") == f"/embed/counter/?area={hood['id']}", "and the preview")
    u.select_option("#pick-map", "district")
    check("/embed/map/?by=district" in u.locator("#code-map").input_value(), "map by district")
    pick = next(p for p in data["projects"] if p.get("units") and p["status"] == "Approved")
    u.fill("#pick-project", pick["name"])
    u.locator("#pick-project").dispatch_event("change")
    check(f"/embed/project/?id={pick['id']}" in u.locator("#code-project").input_value(), "picking a project changes the snippet")
    u.locator('[data-embed-kind="counter"] iframe').scroll_into_view_if_needed()
    u.frame_locator('[data-embed-kind="counter"] iframe').locator("#embed .w .big").wait_for()
    check("Data as of" in u.locator("#asof").inner_text(), "the as-of line")
    u.close()

    check(not errors, f"no script errors or policy refusals: {errors[:3]}")
    b.close()

print(f"test_embed_charts: {ok} checks passed")
