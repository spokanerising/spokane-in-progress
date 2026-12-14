"""Nothing dropped (issue 164): every fact the map's project panel showed
before the lean panel is still on the project's own page and in the panel's
Full details, for every project in the test data.

The reference is tests/fixtures/panel-facts.json: what the old panel showed
for each test project, saved with --snapshot on Dec. 4, 2026, before the
panel's own renderer was removed (re-save it only if the test data changes,
from a checkout of commit 94107a1). For each project it lists labels and values, the standfirst and
kicker, the stage line, place links, the PDF, the description, incentive and
designation tags, the tract table, the timeline, every permit number, news
headlines, sources and the disclaimer. The test opens /p/<id>/ and the
panel's Full details and checks each one is there (folded parts included). Labels may be
shorter on the page (project_facts.LABELS); the values may not change."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, part, PARTS, SITE, REPO
sys.path.insert(0, REPO)
import project_facts as F
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

SNAP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "panel-facts.json")
SNAPSHOT = "--snapshot" in sys.argv

def renamed(v):
    """The snapshot predates issue 194, which renamed two stages on screen."""
    v = v.replace("Pre-Application", "Under exploration").replace("Under Construction", "Under construction")
    v = re.sub(r"\bproposed (?=[A-Z])", "under exploration since ", v)
    v = re.sub(r"^Proposed (?=[A-Z])", "Under exploration since ", v)
    return re.sub(r"\bproposed\.$", "under exploration.", re.sub(r"^Proposed\.$", "Under exploration.", v))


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
import pages
P = data["projects"]
P[0].update(docUrl="https://example.org/packet.pdf", docLabel="Design review packet", docPages=12)
P[1]["news"] = [{"url": "https://www.inlander.com/news/a-story", "headline": "A story about it", "outlet": "The Inlander", "date": "2026-10-02"}]
P[2].update(tract="53063001800", tractFacts={"vintage": "ACS 2020–2024", "rows": {
    "renterShare": {"tract": 0.518, "city": 0.4117}, "medianRent": {"tract": 1003.0, "city": 1215.0}}})
json.dump(data, open(os.path.join(site, "projects.json"), "w"))
pages.write_all(P, site, SITE, data.get("totals"), data.get("streetViewKey"), (data.get("builtAt") or "")[:10])
snap = {} if SNAPSHOT else json.load(open(SNAP, encoding="utf-8"))
seen = {k: 0 for k in ["dt", "dd", "standfirst", "kicker", "track", "places", "doc", "desc", "itags", "ptags",
                       "tract", "timeline", "permits", "news", "sources"]}
with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 1280, "height": 860})
    pg = ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    pg.goto(f"{SITE}/"); pg.wait_for_function("typeof map !== 'undefined' && map && state.list")
    # Run in halves (tests/run.py SPLIT). The first three projects, which carry the
    # rare facts set up above, are in every half, so each half checks every kind.
    for p in (P if SNAPSHOT else P[:3] + part(P[3:])):
        pg.evaluate(f"history.pushState(null, '', '/?p={p['id']}'); dispatchEvent(new PopStateEvent('popstate'))")
        try:
            pg.wait_for_function(f"!document.querySelector('#detail').hidden && document.title.startsWith({p['name']!r})", timeout=5000)
        except Exception:
            pg.goto(f"{SITE}/?p={p['id']}"); pg.wait_for_selector("#detail:not([hidden]) h2")
        if SNAPSHOT:
            snap[p["id"]] = pg.evaluate(PANEL)
            continue
        panel = snap[p["id"]]
        pid = p["id"]
        # 1. The project's own page.
        page = ctx.new_page(); wire(page, site)
        page.goto(f"{SITE}/p/{pid}/")
        views = [("the page", norm(page.evaluate("document.querySelector('main, .spage').textContent")),
                  set(page.evaluate("[...document.querySelectorAll('a')].map(a => a.getAttribute('href'))")),
                  set(norm(x) for x in page.evaluate("[...document.querySelectorAll('.spage__main .specs dt')].map(d => d.textContent)")))]
        page.close()
        # 2. The map's panel with Full details open (issue 164, phase 2).
        pg.mouse.move(5, 5)   # off the panel, so no glossary card opens under the pointer
        pg.wait_for_selector("#pfull .pfull__body")   # loads with the panel (issue 164 follow-up)
        views.append(("Full details", norm(pg.evaluate("document.querySelector('#detail').textContent")),
                      set(pg.evaluate("[...document.querySelectorAll('#detail a')].map(a => a.getAttribute('href'))")),
                      set(norm(x) for x in pg.evaluate("[...document.querySelectorAll('#detail .specs dt')].map(d => d.textContent)"))))
        pg.keyboard.press("Escape"); pg.wait_for_selector("#detail", state="hidden")
        for where, text, hrefs, dts in views:
            for label in panel["dt"]:
                want = F.LABELS.get(norm(label), norm(label))
                check(want in dts, f"{pid}: the panel's '{label}' row is missing in {where}"); seen["dt"] += 1
            for v in panel["dd"]:
                v = norm(v)
                if v and v != "View application":
                    check(v.split(" · ")[0] in text, f"{pid}: value '{v}' missing in {where}"); seen["dd"] += 1
            # Issue 231 removed the standfirst (its homes and stage are in the key
            # numbers and stage line) and the outside map links (the picture box has
            # satellite and Street View; the parcel record is in The site), and an
            # approved or complete stage reads "Approved July 27, 2026", not "since".
            for key in ["kicker", "track", "doc", "desc", "itags", "ptags", "tract", "timeline", "news"]:
                for v in panel[key]:
                    v = renamed(norm(v).replace(" (current stage)", ""))
                    if v:
                        check(v in text or (key == "track" and v.replace(" since ", " ") in text),
                              f"{pid}: {key} '{v}' missing in {where}"); seen[key] += 1
            for v in panel["permits"]:
                check(norm(v) in text, f"{pid}: permit {v} missing in {where}"); seen["permits"] += 1
            for u in panel["sources"]:
                check(u in hrefs, f"{pid}: source link {u} missing in {where}"); seen["sources"] += 1
            check("Compiled from public records, which can be incomplete or out of date. Confirm details with the City of Spokane before relying on them." in text, f"{pid}: disclaimer in {where}")
            # The reader form (suggest.js, issue 269) takes over the email link on the page and in the panel.
            check("Suggest an edit" in text, f"{pid}: correction link in {where}")
            m = re.search(r"Last checked (\w+\.? \d+, \d{4})", norm(" ".join(panel["note"])))
            if m:
                check(m.group(1) in text, f"{pid}: last-checked date in {where}")
    check(not errors, f"script errors: {errors[:3]}")
    b.close()
if SNAPSHOT:
    json.dump(snap, open(SNAP, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    print(f"Saved the panel's facts for {len(snap)} projects to {SNAP}")
    sys.exit(0)

# The test only means something if the data exercises every kind of fact.
for k, n in seen.items():
    if k in ("standfirst", "places"):   # removed on purpose (issue 231)
        continue
    check(n > 0, f"no project in the test data has any {k}; the check for it never ran")
print(f"{ok} checks passed ({len(P)} projects" + (f", 1/{PARTS} of them" if PARTS > 1 else "") + "; " + ", ".join(f"{k} {n}" for k, n in seen.items()) + ")")
