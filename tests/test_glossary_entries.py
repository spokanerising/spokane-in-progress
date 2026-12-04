"""Glossary entries (issue 160): popover teasers for long definitions, the
Glossary page's tables, bullets, "See also" and "Read more" sources, and the
find-a-term box.

The data checks run on the real glossary.json. The page checks add a table,
bullets, related terms and a source to one term in the test copy, so the
rendering is tested whether or not the real file uses them yet."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

LONG = 280  # keep in step with LONG in glossary.js
GLOSS = json.load(open(os.path.join(REPO, "glossary.json"), encoding="utf-8"))
TERMS = [t for g in GLOSS["groups"] for t in g["terms"]]
IDS = {t["id"] for t in TERMS}
check(f"const LONG = {LONG};" in open(os.path.join(REPO, "glossary.js"), encoding="utf-8").read(), "LONG matches glossary.js")

# ---- the data ---------------------------------------------------------------
for t in TERMS:
    if "short" in t:
        check(t["short"].strip() and len(t["short"]) <= 200, f"{t['id']}: a teaser of 200 characters at most")
        check(t["short"] != t["definition"], f"{t['id']}: the teaser isn't just the definition again")
    for s in t.get("sources", []):
        check(s.get("label") and re.match(r"https://", s.get("url", "")), f"{t['id']}: each source has a label and an https link")
    for x in t.get("see", []):
        check(x in IDS and x != t["id"], f"{t['id']}: see-also {x} is another term")
    if "points" in t:
        check(isinstance(t["points"], list) and all(isinstance(p, str) and p.strip() for p in t["points"]), f"{t['id']}: points are text")
    if "table" in t:
        n = len(t["table"]["head"])
        check(all(len(r) == n for r in t["table"]["rows"]), f"{t['id']}: every table row has {n} cells")

# The threshold (issue 160): a definition over LONG characters needs a teaser.
for t in TERMS:
    if len(t["definition"]) > LONG:
        check("short" in t, f"{t['id']}: its definition is over {LONG} characters, so it needs a short teaser")
    if "map" in t:
        check(t["map"].get("label") and re.match(r"^/\?[\w=&,.-]+$", t["map"].get("href", "")), f"{t['id']}: map links to the site's own map")
check(any("short" in t for t in TERMS), "some terms have teasers")

# ---- the pages --------------------------------------------------------------
site, _ = make_site(with_facts=False)
path = os.path.join(site, "glossary.json")
g = json.load(open(path, encoding="utf-8"))
mfte = next(t for gr in g["groups"] for t in gr["terms"] if t["id"] == "mfte")
mfte.pop("short", None)
mfte.update({
    "table": {"head": ["Term", "Affordable homes", "Where"],
              "rows": [["8 years", "None", "Targeted areas"], ["12 years", "25% or 30%", "Citywide"]]},
    "see": ["incentives", "conditional-contract", "no-such-term"],
    "map": {"label": "See it on the map", "href": "/?lines=mfte"},
    "sources": [{"label": "RCW 84.14", "url": "https://app.leg.wa.gov/RCW/default.aspx?cite=84.14"},
                {"label": "Not a link", "url": "javascript:alert(1)"}],
})
# A long definition with no teaser, to test the first-sentence fallback.
first = "A long definition's first sentence ends here."
mfte["definition"] = first + " " + " ".join(["More words follow it."] * 20) + " See RCW 84.14 and the incentives list; RCW 84.14 again."
mfte["points"] = ["The land is still taxed under RCW 84.14.", "A tag means the council approved a contract."]
json.dump(g, open(path, "w", encoding="utf-8"))

with sync_playwright() as pw:
    b = pw.chromium.launch()
    for width in (1280, 390):
        ctx = b.new_context(viewport={"width": width, "height": 900})
        pg = ctx.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site)
        pg.goto(f"{SITE}/glossary.html#g-mfte")
        pg.wait_for_selector("#glossary dt")
        dd = pg.locator("#g-mfte + dd")
        lede_text = pg.evaluate("""() => { const p = document.querySelector('#g-mfte + dd p').cloneNode(true);
                                   p.querySelectorAll('.visually-hidden').forEach((x) => x.remove()); return p.textContent; }""")
        check(lede_text == mfte["definition"], "the full definition leads the entry")
        check(dd.locator("table th[scope=col]").count() == 3 and dd.locator("tbody tr").count() == 2, "the table")
        check(dd.locator(".gentry__points li").count() == 2, "the bullets")
        see = dd.locator(".gentry__see a")
        check(see.count() == 2 and see.first.get_attribute("href") == "#g-incentives", "See also links to real terms only")
        more = dd.locator(".gentry__more li a")
        check(more.count() == 2, "Learn more: the map link and the one https source (not the javascript: one)")
        m = more.nth(0)
        check(m.get_attribute("href") == "/?lines=mfte" and not m.get_attribute("target"), "the map link comes first, same tab")
        src = more.nth(1)
        check(src.get_attribute("href").startswith("https://app.leg.wa.gov/"), "only https sources")
        check(src.get_attribute("rel") == "noopener" and "new tab" in src.inner_text(), "sources open safely and say so")
        # Inline links: a source's cite and a related term, at their first mention only.
        lede = dd.locator(".gentry__lede")
        check(lede.locator("a[href^='https://app.leg.wa.gov/']").count() == 1, "the source is linked where the text cites it")
        check(lede.locator("a[href='#g-incentives']").count() == 1, "a related term is linked where the text mentions it")
        check(dd.locator(".gentry__points a").count() == 0, "each is linked once, not again in the bullets")
        check(lede.locator("a a").count() == 0, "no link inside a link")
        cs = pg.evaluate("""() => { const t = document.querySelector('#g-mfte + dd'), f = (s) => getComputedStyle(t.querySelector(s)).fontSize;
                               return [f('.gentry__lede'), f('.gentry__table td'), f('.gentry__table thead th'), f('.gentry__points li')]; }""")
        check(len(set(cs)) == 1, f"tables, bullets and the lede share one type size: {cs}")
        # The entries read as separate: a rule above every term but the first in a group.
        check(pg.evaluate("getComputedStyle(document.querySelector('#g-mfte')).borderTopStyle") == "solid"
              or pg.evaluate("document.querySelector('#g-mfte').matches(':first-child')"), "a rule between entries")
        check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"nothing spills sideways at {width}px")
        pg.screenshot(path=os.path.join(os.path.dirname(__file__), ".shots", f"glossary-entry-{width}.png"), full_page=False)

        # Find a term.
        total = pg.locator("#glossary dt").count()
        pg.fill("#glossary-filter", "first sentence")
        shown = pg.locator("#glossary dt:visible").count()
        check(0 < shown < total, f"the filter narrows the list ({shown} of {total})")
        check(pg.locator("#g-mfte").is_visible(), "MFTE matches its own words")
        check(pg.locator("#glossary-count").inner_text() == f"{shown} of {total} terms", "the count says how many")
        check(pg.locator("#glossary section:visible").count() < len(g["groups"]), "groups with no match are hidden")
        pg.fill("#glossary-filter", "zzzz")
        check(pg.locator("#glossary dt:visible").count() == 0 and pg.locator("#glossary-count").inner_text() == "No terms match.", "no match")
        pg.fill("#glossary-filter", "")
        check(pg.locator("#glossary dt:visible").count() == total and pg.locator("#glossary-count").inner_text() == "", "clearing shows every term")
        check(not errors, f"no page errors: {errors}")
        ctx.close()

    # The popover on the Glossary page: a long term shows a teaser and "Read more".
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    wire(pg, site)
    pg.goto(f"{SITE}/glossary.html")
    pg.wait_for_selector("#glossary dt")
    pg.evaluate("""() => { const b = document.createElement('p'); b.innerHTML = Gloss.term('mfte', 'MFTE') + ' ' + Gloss.term('applied', 'Applied');
                     document.querySelector('main').prepend(b); }""")
    pg.click(".gloss[data-gloss=mfte]")
    pop = pg.locator("#glosspop")
    text = pop.locator(".glosspop__def").inner_text()
    check(text == first + ";" or text.startswith(first), f"a long definition with no teaser shows its first sentence: {text[:80]}")
    check(len(text) < len(mfte["definition"]), "and not the whole thing")
    check(pop.locator(".glosspop__more").inner_text().startswith("Read more"), "Read more for a term with more")
    pg.keyboard.press("Escape")
    pg.click(".gloss[data-gloss=applied]")
    applied = next(t for gr in g["groups"] for t in gr["terms"] if t["id"] == "applied")
    check(pop.locator(".glosspop__def").inner_text() == applied["definition"], "a short definition shows whole")
    check(pop.locator(".glosspop__more").inner_text().startswith("All terms"), "All terms when there's nothing more")
    # A hand-written teaser wins; abbreviations don't end a sentence.
    check(pg.evaluate("Gloss.teaser({definition: 'x'.repeat(300), short: 'Short.'})") == "Short.", "short wins")
    check(pg.evaluate("Gloss.teaser({definition: 'A tract the U.S. Department names. More ' + 'x'.repeat(300)})") == "A tract the U.S. Department names.",
          "U.S. isn't the end of a sentence")
    check(pg.evaluate("Gloss.type('House + ADU')") == "house-adu", "House + ADU opens its own entry")
    ctx.close()
    b.close()

print(f"test_glossary_entries: {ok} checks passed")
