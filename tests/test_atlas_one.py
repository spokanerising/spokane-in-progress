"""One answer everywhere (public data plan, session 6). On 817 S Perry St, at 1280 and 390 px:
- Find what pencils shows proforma/answer.js's answer: one sentence, one reason, one alternative, and "Why";
- under the default policy (the incumbent) its design is the card's own best fit, and a design that misses is never
  called the pick;
- the CSV download ends on the same answer, with its version and data dates;
- opening a lot makes no request to another site;
- ?policy=decision (the one version switch) shows session 4's comparison instead, labeled as such."""
import csv, io, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atlas_site import site, recs, READY, wire, SITE
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

S = "ProForma._state()"
q = recs["b2318"]["ring"][0]

with sync_playwright() as p:
    b = p.chromium.launch()
    for width, policy in ((1280, ""), (390, ""), (1280, "decision")):
        L = f"{width}px{' ' + policy if policy else ''}"
        pg = b.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
        errs, away = [], []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        wire(pg, site, simple=True)
        pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}" + (f"&policy={policy}" if policy else ""))
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=f]")
        host = SITE.split("//")[1]
        pg.on("request", lambda r: away.append(r.url) if host not in r.url and not r.url.startswith("data:") else None)
        pg.click(".pf__tabs [data-tab=f]")
        pg.wait_for_selector(".pf__one")
        a = pg.evaluate(f"(() => {{ const a = {S}.answer(); return {{ a, say: ProFormaAnswer.say(a, {S}.snap), reason: ProFormaAnswer.reason(a),"
                        f" alt: a.alternative && ProFormaAnswer.describe(a.alternative, {S}.snap), policy: {S}.policy }} }})()")
        want = policy or "incumbent"
        check(a["policy"] == want and a["a"]["policy"] == want, f"{L}: the card runs the {want} policy")
        check(pg.get_attribute(".pf__one", "data-answer") == want, f"{L}: the answer says which version it is")
        text = pg.inner_text(".pf__one")
        check(a["say"] in text and a["reason"] in text, f"{L}: the sentence and the reason show: {text[:200]}")
        if a["alt"]:
            check(a["alt"] in text, f"{L}: one alternative shows")
        label = next(t for t in text.split("\n") if ":" in t and not t.startswith("Preview")).split(":")[0]
        check(("Preview." in text) == bool(policy), f"{L}: only a policy that is not live says Preview")
        check(label == ("Pick" if a["a"]["status"] == "passes" else "Conditional" if a["a"]["status"] == "conditional" else "Closest miss"),
              f"{L}: the label follows the status ({label}, {a['a']['status']})")
        if not policy:
            best = pg.evaluate(f"(() => {{ const r = {S}.found().best; return [r.id, r.tenure, r.units] }})()")
            d = a["a"]["design"]
            check(best == [d["type"], d["tenure"], d["units"]], f"{L}: the answer's design is the card's best fit {best} vs {d}")
        pg.click(".pf__one summary"); pg.wait_for_selector(".pf__one details li")
        why = pg.inner_text(".pf__one details")
        check("Most it could pay for land" in why and "Version:" in why and "Data:" in why, f"{L}: Why opens land, data dates and version")
        check(not away, f"{L}: no request to another site after the lot opened {away[:3]}")
        if width == 1280 and not policy:
            pg.click(".pf__tabs [data-tab=p]")
            pg.click("[data-tab-go=a]")
            pg.wait_for_selector("[data-csv-sheet]")
            with pg.expect_download() as dl:
                pg.click("[data-csv-sheet]")
            data = list(csv.reader(io.StringIO(open(dl.value.path(), encoding="utf-8").read())))
            check(["Answer", a["say"]] in data, f"{L}: the CSV carries the same answer")
            check(any(r[:1] == ["Version"] and r[1].startswith("incumbent") for r in data) and any(r[:1] == ["Data"] for r in data), f"{L}: and its version and data dates")
        if width == 390:
            check(pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"{L}: nothing scrolls sideways")
        check(not errs, f"{L}: no errors {errs}")
        pg.close()
    b.close()
print(f"test_atlas_one: {ok} checks passed")
