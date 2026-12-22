"""The Atlas methods page (/atlas-methods, issue 324, step 9): its counts are the register's (proforma/assumptions.json),
row by row; the spreadsheet download lists every number; freshness is the card's own rule (a stale feed is named);
the backtest line reads the evidence file; the card links here, and the page is a link only, not a tab. Phones and
dark mode, no sideways scroll, no errors."""
import json, os, shutil, sys
from collections import Counter
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO, HERE
from playwright.sync_api import sync_playwright

ok = 0


def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1


site, _ = make_site(with_facts=False)
for f in ("atlas-methods.html", "atlas-methods.js", "proforma/engine.js", "proforma/assumptions.json", "data/proforma.json"):
    os.makedirs(os.path.dirname(os.path.join(site, f)), exist_ok=True)
    shutil.copy(os.path.join(REPO, f), os.path.join(site, f))
A = json.load(open(os.path.join(REPO, "proforma", "assumptions.json")))
EV = {"version": 1, "built": "2026-12-15", "items": {"check.proforma": {"n": 62, "value": 0.364, "status": "proxy"}}}
json.dump(EV, open(os.path.join(site, "data", "evidence.json"), "w"))
for f in ("uw-rents.json", "sales.json", "buyers.json"):
    shutil.copy(os.path.join(HERE, "fixtures", f), os.path.join(site, "data", f))
today = date.today().isoformat()
json.dump({"zip": {"99203": {"rent": 1600}}, "city": {"rent": 1400, "condo": 250000, "value": 400000}, "month": {"rent": today[:7], "condo": today[:7], "value": today[:7]}},
          open(os.path.join(site, "data", "market.json"), "w"))
FRESH = json.dumps({"sofr": 0.0418, "sofrOn": today, "t10": 0.0412, "t10On": today})
OLD = json.dumps({"sofr": 0.0418, "sofrOn": "2026-01-05", "t10": 0.0412, "t10On": "2026-01-05"})

KIND = Counter(r["kind"] for r in A["rows"])
CLS = {"observed": 0, "calibrated": 0, "validated": 0, "rule": 0, "proxy": 1, "setting": 2, "backup": 2, "placeholder": 3}
TAL = [sum(1 for r in A["rows"] if CLS[r["status"]] == i) for i in range(4)]
MATTER = sum(1 for r in A["rows"] if r["status"] == "placeholder" and r.get("flips"))

# The card links here, in its fine print, and nowhere is it a tab.
JS = open(os.path.join(REPO, "proforma.js"), encoding="utf-8").read()
check(JS.count('href="/atlas-methods"') == 2, "Test my building and See the math link to the methods page")
for f in ("index.html", "about.html", "atlas.html", "atlas-methods.html", "stats.html"):
    check('data-tab="atlas-methods"' not in open(os.path.join(REPO, f), encoding="utf-8").read(), f"{f}: no tab for it")
check('href="/atlas" aria-current="page">Atlas</a>' in open(os.path.join(REPO, "atlas-methods.html"), encoding="utf-8").read(), "it sits under Atlas in the menu")

with sync_playwright() as pw:
    b = pw.chromium.launch()
    for width, dark, rates in ((1280, False, FRESH), (390, True, OLD)):
        pg = b.new_page(viewport={"width": width, "height": 900}, color_scheme="dark" if dark else "light", accept_downloads=True)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        wire(pg, site)
        pg.route("**/data/rates.json", (lambda body: lambda route: route.fulfill(status=200, content_type="application/json", body=body))(rates))
        pg.goto(SITE + "/atlas-methods.html")
        pg.wait_for_selector("#am-table tbody tr")
        pg.wait_for_function("document.getElementById('am-fresh').textContent.length > 0")
        txt = pg.text_content("#am-count")
        check(f"uses {len(A['rows'])} numbers" in txt and f"{TAL[1]} are stand-ins" in txt and f"{TAL[2]} are settings we chose" in txt and f"{TAL[3]} are placeholders" in txt and f"{MATTER} of them clearly changed which building wins" in txt, f"{width}px: the counts are the register's: {txt}")
        rows = pg.evaluate("[...document.querySelectorAll('#am-table tbody tr')].map(r => [r.querySelector('th').firstChild.textContent, +r.querySelector('.amethods__n').textContent.replace(/,/g, '')])")
        check(sum(n for _, n in rows) == len(A["rows"]) and sorted(n for _, n in rows) == sorted(KIND.values()), f"{width}px: one row a kind, adding up: {rows}")
        fresh = pg.text_content("#am-fresh")
        check(("loan rates" in fresh) == (rates == OLD), f"{width}px: freshness by the card's rule: {fresh}")
        check("62" in pg.text_content("#am-backtest") and "coin toss" in pg.text_content("#am-backtest"), f"{width}px: the backtest, said plainly")
        with pg.expect_download() as d:
            pg.click("#am-dl")
        csv = open(d.value.path(), encoding="utf-8").read().splitlines()
        check(len(csv) == len(A["rows"]) + 1 and csv[0].startswith('"number","what"'), f"{width}px: the download lists every number ({len(csv) - 1})")
        over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(over <= 1, f"{width}px: scrolls sideways by {over}px")
        check(not errs, f"{width}px: {errs}")
        pg.close()
    b.close()
print(f"test_atlas_methods: {ok} checks passed")
