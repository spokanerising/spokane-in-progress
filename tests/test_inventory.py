"""Nothing dropped (issue 164): every fact the map's project panel shows today
is also on the project's own page, for every project in the test data.

The panel (app.js) is the reference. For each project the test opens the
panel and collects what it shows: labels and values, the standfirst and
kicker, the stage line, place links, the PDF, the description, incentive and
designation tags, the tract table, the timeline, every permit number, news
headlines, sources and the disclaimer. Then it opens /p/<id>/ and checks each
one is there, in the page's text (folded parts included). Labels may be
shorter on the page (project_facts.LABELS); the values may not change."""
import os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
sys.path.insert(0, REPO)
import project_facts as F
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

def norm(s):
    s = re.sub(r"\best\.\s*", "", s or "")
    return re.sub(r"\s+", " ", s).strip()

PANEL = """() => {
  const d = document.querySelector('#detail');
  const all = (sel, f = (x) => x.textContent) => [...d.querySelectorAll(sel)].map(f);
  return {
    dt: all('.specs dt'),
    dd: all('.specs dd', (x) => (x.childNodes[0] || {}).textContent || ''),
    standfirst: all('.standfirst'), kicker: all('.pkicker'), track: all('.track__label'),
    places: all('.placelinks a'), doc: all('.doc__text > span'), desc: all('.pdesc'),
    itags: all('.itags li'), ptags: all('.ptags li'), tract: all('.ttable tbody th'),
    timeline: all('.timeline li span'), permits: all('.ptable tbody th a, .ptable tbody th:not(:has(a))', (x) => x.childNodes[0].textContent),
    news: all('.pnews a'), sources: all('.detail__sources a', (x) => x.getAttribute('href')),
    note: all('.detail__note'), fix: all('.pfoot__fix a', (x) => x.textContent),
  };
}"""

site, data = make_site()
# The frozen data has no PDFs, news links or tract figures; give three projects some, so those
# checks run too, and rewrite their pages.
import json, pages
P = data["projects"]
P[0].update(docUrl="https://example.org/packet.pdf", docLabel="Design review packet", docPages=12)
P[1]["news"] = [{"url": "https://www.inlander.com/news/a-story", "headline": "A story about it", "outlet": "The Inlander", "date": "2026-10-02"}]
P[2].update(tract="53063001800", tractFacts={"vintage": "ACS 2020–2024", "rows": {
    "renterShare": {"tract": 0.518, "city": 0.4117}, "medianRent": {"tract": 1003.0, "city": 1215.0}}})
json.dump(data, open(os.path.join(site, "projects.json"), "w"))
pages.write_all(P, site, SITE, data.get("totals"), data.get("streetViewKey"), (data.get("builtAt") or "")[:10])
seen = {k: 0 for k in ["dt", "dd", "standfirst", "kicker", "track", "places", "doc", "desc", "itags", "ptags",
                       "tract", "timeline", "permits", "news", "sources"]}
with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 860})
    pg = ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    pg.goto(f"{SITE}/"); pg.wait_for_function("typeof map !== 'undefined' && map && state.list")
    for p in P:
        pg.evaluate(f"history.pushState(null, '', '/?p={p['id']}'); dispatchEvent(new PopStateEvent('popstate'))")
        try:
            pg.wait_for_function(f"!document.querySelector('#detail').hidden && document.title.startsWith({p['name']!r})", timeout=5000)
        except Exception:
            pg.goto(f"{SITE}/?p={p['id']}"); pg.wait_for_selector("#detail:not([hidden]) h2")
        panel = pg.evaluate(PANEL)
        page = ctx.new_page(); wire(page, site)
        page.goto(f"{SITE}/p/{p['id']}/")
        text = norm(page.evaluate("document.querySelector('main, .spage').textContent"))
        hrefs = set(page.evaluate("[...document.querySelectorAll('a')].map(a => a.getAttribute('href'))"))
        page_dt = set(norm(x) for x in page.evaluate("[...document.querySelectorAll('.spage__main .specs dt')].map(d => d.textContent)"))
        page.close()
        pid = p["id"]
        for label in panel["dt"]:
            want = F.LABELS.get(norm(label), norm(label))
            check(want in page_dt, f"{pid}: the panel's '{label}' row is missing on the page"); seen["dt"] += 1
        for v in panel["dd"]:
            v = norm(v)
            if v and v != "View application":
                check(v.split(" · ")[0] in text, f"{pid}: value '{v}' missing on the page"); seen["dd"] += 1
        for key in ["standfirst", "kicker", "track", "places", "doc", "desc", "itags", "ptags", "tract", "timeline", "news"]:
            for v in panel[key]:
                v = norm(v).replace(" (current stage)", "")
                if key == "places":
                    v = v.rstrip(" ↗")
                if v:
                    check(v in text, f"{pid}: {key} '{v}' missing on the page"); seen[key] += 1
        for v in panel["permits"]:
            check(norm(v) in text, f"{pid}: permit {v} missing on the page"); seen["permits"] += 1
        for u in panel["sources"]:
            check(u in hrefs, f"{pid}: source link {u} missing on the page"); seen["sources"] += 1
        check("This page displays available information at the time of project entry." in text, f"{pid}: disclaimer")
        check(any("Send a correction" in x for x in panel["fix"]) and "Send a correction" in text, f"{pid}: correction link")
        m = re.search(r"Last checked (\w+\.? \d+, \d{4})", norm(" ".join(panel["note"])))
        if m:
            check(m.group(1) in text, f"{pid}: last-checked date")
    check(not errors, f"script errors: {errors[:3]}")
    b.close()

# The test only means something if the data exercises every kind of fact.
for k, n in seen.items():
    check(n > 0, f"no project in the test data has any {k}; the check for it never ran")
print(f"{ok} checks passed ({len(P)} projects; " + ", ".join(f"{k} {n}" for k, n in seen.items()) + ")")
