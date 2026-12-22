"""Housing Wrapped (wrapped.py, wrapped.js): the year's numbers, that they
match Stats, the neighborhood pages, and the story player."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, load_data, SITE, REPO
sys.path.insert(0, REPO)
import prerender  # noqa: E402
import wrapped  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

Y = wrapped.YEAR
def proj(pid, units, hood, status="Applied", since="", ms=()):
    return {"id": pid, "name": pid.title(), "units": units, "neighborhoodCouncil": hood, "status": status,
            "statusUpdated": since, "milestones": [{"date": d, "label": l} for d, l in ms], "permits": [], "lat": 47.66, "lng": -117.4}

# ---- which steps a project took this year -------------------------------------
P = [proj("a", 100, "Logan", ms=[(f"{Y}-02-01", "Pre-development conference filed"), (f"{Y}-05-01", "Building permit filed")]),
     proj("b", 40, "Logan", "Under Construction", f"{Y}-07-01", [(f"{Y - 1}-03-01", "First of 2 building permits filed")]),
     proj("c", 12, "Hillyard", "Complete", f"{Y}-03-01"),
     proj("d", 30, "Hillyard", "Under Construction", f"{Y - 1}-07-01"),          # started last year: no step
     proj("e", 8, "Hillyard", ms=[(f"{Y - 1}-12-01", "Pre-development conference filed")])]
check(wrapped.steps(P[0]) == {"proposed": f"{Y}-02-01", "filed": f"{Y}-05-01"}, "proposed and filed in the year")
check(wrapped.steps(P[1]) == {"started": f"{Y}-07-01"}, "started; its permit was filed last year")
check(wrapped.steps(P[2]) == {"finished": f"{Y}-03-01"}, "finished")
check(wrapped.steps(P[3]) == {} and wrapped.steps(P[4]) == {}, "last year's steps don't count")
fx = wrapped.facts(P)
check(fx["moved"]["homes"] == 152 and fx["moved"]["projects"] == 3, f"homes count once a project: {fx['moved']}")
check([h["name"] for h in fx["hoods"]] == ["Logan", "Hillyard"] and fx["hoods"][0]["homes"] == 140, "neighborhoods ranked by homes")
check(fx["hoods"][0]["proposed"] == 100 and fx["hoods"][0]["started"] == 40, "each step's homes")
check(fx["biggest"]["proposed"]["id"] == "a" and fx["biggest"]["finished"]["id"] == "c", "the biggest at each step")
check(wrapped.nth(3) == "third" and wrapped.nth(17) == "17th" and wrapped.num(4) == "four", "house style: ordinals and numbers")

# ---- the city's numbers match Stats ---------------------------------------------
data = load_data()
totals = json.load(open(os.path.join(REPO, "data", "housing-totals.json")))["reports"]
target = json.load(open(os.path.join(REPO, "data", "housing-target.json")))
peers = json.load(open(os.path.join(REPO, "data", "peer-permits.json")))
fx = wrapped.facts(data["projects"], data.get("totals"), totals, target, peers)
c = fx["city"]
if c:
    # stats.js targetSection: the latest report, perYear, pace and pct.
    month = sorted(k for k in totals if k.startswith(str(Y)))[-1]
    now = totals[month]["permitted"][str(Y)]["Totals"]
    per_year = round(target["units"] / (target["to"] - target["from"]))
    pace = round(per_year * int(month[5:]) / 12)
    check(c["permitted"] == now and c["target"]["pace"] == pace and c["target"]["pct"] == round(100 * now / pace), "permits and pace match Stats")
    check(c["occupied"] == (totals[month].get("occupied") or {}).get("Totals"), "move-ins match Stats")
city = data["totals"]["city"]
check(fx["building"] == prerender.in_stages(city, ["Under Construction"]), "under construction matches Stats and the home page")
check(fx["pipeline"] == prerender.in_stages(city, prerender.PIPELINE), "the pipeline matches Stats and the home page")

# ---- the cards ------------------------------------------------------------------
cards = wrapped.cards_for(fx, {"features": []})
check(len(cards) >= 5, f"city cards: {[k for k, *_ in cards]}")
for key, html, alt, wide in cards:
    text = re.sub(r"<[^>]+>", " ", html)
    check(not re.search(r"\b(N/A|Unknown|TBD|undefined|None|nan)\b", text), f"{key}: no filler or blanks")
    check(alt.startswith(f"Housing Wrapped {Y}:") and "None" not in alt, f"{key}: alt text")
    check(not re.search(r"#[0-9a-fA-F]{6}", html), f"{key}: colors come from brand.css")
    check("!" not in text, f"{key}: no exclamation points")

# ---- the charts' scales (issue: tall columns were squeezed to the same height) -------
if c:
    check(all(r["homes"] == totals[c["month"]]["permitted"][str(r["year"])]["Totals"] for r in c["years"]),
          "columns: each year's figure is the same months, from the same report")
    cover = next(h for k, h, *_ in cards if k == "cover")
    check(c["m"] == 12 or f"January to {c['through']} of each year" in cover, "columns say they compare the same months")
pr = fx["peers"]
if pr and pr.get("pace") and c:
    hh = next(x for x in peers["cities"] if x.get("spokane"))["households"]
    new = sum(totals[c["month"]]["permitted"][str(Y)].get(k, 0) for k in wrapped.NEW_BUILT)
    check(pr["pace"] == round(new * 12 / c["m"] / hh * 1000, 1), "peer pace counts new homes only, as the Census does (no changes of use)")
strip = wrapped.cards_for({**fx, "spans": [{"name": "A", "homes": 9, "months": m, "id": str(m)} for m in (10, 26, 26, 27)], "median": 26},
                          {"features": []})
html = next(h for k, h, *_ in strip if k == "pace")
check(len(re.findall(r'class="wstrip__d"', html)) == 4 and "--k:1" in html and "Typical: 26" in html,
      "pace strip: a dot per project, ties stacked, the typical one labeled")

# ---- the page, its neighborhood pages and the story ---------------------------------
site, _ = make_site(with_facts=False)
os.makedirs(os.path.join(site, "data"), exist_ok=True)
for f in ("housing-totals.json", "housing-target.json", "peer-permits.json"):
    if os.path.exists(os.path.join(REPO, "data", f)):
        __import__("shutil").copy(os.path.join(REPO, "data", f), os.path.join(site, "data", f))
s = wrapped.run(site)
check(s["hoods"] and os.path.exists(os.path.join(site, "wrapped", s["hoods"][0]["key"], "index.html")), "a page per neighborhood")
first = s["hoods"][0]
page = open(os.path.join(site, "wrapped", first["key"], "index.html")).read()
check(f'data-hood="{first["key"]}"' in page and f'/wrapped/{first["key"]}/' in page, "the neighborhood page picks its card and its own address")
check("og-card.png" in page, "no image yet: the site's card stands in")
check(all("image" not in x for x in s["cards"] + s["hoods"]), "no image address until it's drawn")
check('<!--pre:wrapped-card-->' in prerender.fill(open(os.path.join(REPO, "wrapped.html")).read(), {"wrapped-card": wrapped.main_tags(site, s)}),
      "the main page's share tags fill in")

from playwright.sync_api import sync_playwright  # noqa: E402
with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 390, "height": 844})
    problems = []
    pg.on("pageerror", lambda e: problems.append(str(e)))
    wire(pg, site)
    pg.goto(SITE + "/wrapped.html")
    pg.wait_for_function("document.querySelectorAll('#grid .wcard').length > 3")
    check(pg.evaluate("document.querySelectorAll('#hood-pick option').length") == len(s["hoods"]) + 1, "every neighborhood in the picker")
    # Every bar is drawn in proportion to its number, from zero.
    off = pg.evaluate("""() => [...document.querySelectorAll('#grid .wcols, #grid .wbars')].flatMap(chart => {
        const rows = [...chart.querySelectorAll('.wcols__c, li')].map(r => {
          const bar = r.querySelector('i').getBoundingClientRect();
          return { v: parseFloat(r.querySelector('.wcols__n, b').textContent.replace(/,/g, '')), px: chart.matches('.wcols') ? bar.height : bar.width };
        });
        const top = rows.reduce((a, r) => r.v > a.v ? r : a);
        return rows.filter(r => Math.abs(r.px / top.px - r.v / top.v) > 0.02).map(r => `${r.v}: ${r.px.toFixed(1)}px of ${top.px.toFixed(1)}`);
      })""")
    check(not off, f"bars in proportion to their numbers: {off}")
    pg.click("#play")
    check(pg.is_visible("#story") and pg.evaluate("document.querySelector('#story-stage .wcard--intro') !== null"), "Play opens the story at the start")
    n = pg.evaluate("document.querySelectorAll('#story-bars span').length")
    check(n == len(s["cards"]) + 1, "a bar per slide, and the neighborhood picker last")
    for _ in range(n - 1):
        pg.keyboard.press("ArrowRight")
    check(pg.evaluate("document.querySelector('#story-stage .wcard--outro') !== null"), "the last slide picks a neighborhood")
    pg.click("#story-stage .wpill >> nth=0")
    check(pg.evaluate("document.querySelector('#story-stage .wcard--hood') !== null"), "picking one plays its card")
    pg.click("#story-pause")
    check(pg.evaluate("document.getElementById('story').classList.contains('paused')"), "pause")
    pg.keyboard.press("Escape")
    check(not pg.is_visible("#story"), "Escape closes the story")
    pg.select_option("#hood-pick", first["key"])
    check(pg.evaluate("document.querySelector('#hood-one .wcard--hood') !== null") and pg.url.endswith(f"/wrapped/{first['key']}/"),
          "picking a neighborhood on the page shows its card")
    check(not problems, f"no script errors: {problems}")

    # ---- usability (Anthony, Dec 7) ------------------------------------------------
    pg = b.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    wire(pg, site)
    pg.goto(SITE + "/wrapped.html")
    pg.wait_for_selector("#play:not([disabled])")
    hit = "(s) => { const r = document.querySelector(s).getBoundingClientRect(); const e = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !!e && !!e.closest(s); }"
    check(pg.evaluate(hit, ".wbar__map") and pg.evaluate(hit, ".wbar__home"), "phones: nothing covers the header links")
    check(pg.evaluate("getComputedStyle(document.querySelector('.wfoot strong')).color") == pg.evaluate("(() => { const d = document.createElement('i'); d.style.color = 'var(--wrapped-lime)'; document.body.append(d); const c = getComputedStyle(d).color; d.remove(); return c; })()"),
          "the footer's name is lime, not dark on navy")
    pg.click("#play")
    pg.wait_for_selector("#story:not([hidden])")
    a, sh, sv = (pg.evaluate(f"JSON.parse(JSON.stringify(document.querySelector('{q}').getBoundingClientRect()))") for q in (".story__stage .wcard__foot", "#story-share", "#story-save"))
    check(abs(sh["width"] - sv["width"]) < 2 and sh["top"] >= a["bottom"], "story: Share and Save are the same size, below the card's footer")
    check(pg.evaluate("getComputedStyle(document.getElementById('story')).touchAction") == "none", "story: no page scrolling behind it")
    n = pg.evaluate("document.querySelectorAll('#story-bars span').length")
    for _ in range(n - 1):
        pg.click("#story-next")
    pg.wait_for_selector("#story.at-outro")
    pg.wait_for_timeout(400)
    check(pg.evaluate("document.querySelector('.story__stage .wagain').getBoundingClientRect().bottom <= document.querySelector('.story__stage .wcard__foot').getBoundingClientRect().top"),
          "story: every neighborhood fits on the last slide")
    pg.click(".story__stage .wcard__hed")
    pg.wait_for_selector("#story", state="hidden")
    pg.wait_for_function("scrollY > 0", timeout=4000)
    check(True, "story: one more tap on the last slide goes to every card")
    pg.click("#play")
    pg.wait_for_selector("#story:not([hidden])")
    pg.evaluate("""() => { const s = document.getElementById('story');
      const t = (type, y) => new TouchEvent(type, {bubbles: true, touches: type === 'touchend' ? [] : [new Touch({identifier: 1, target: s, clientX: 200, clientY: y})],
                                                   changedTouches: [new Touch({identifier: 1, target: s, clientX: 200, clientY: y})]});
      s.dispatchEvent(t('touchstart', 200)); s.dispatchEvent(t('touchend', 400)); }""")
    pg.wait_for_url(SITE + "/", timeout=5000)
    check(True, "story: a swipe down goes back to the map")
    pg.close()

    # ---- the way in, through PROMO_END --------------------------------------------
    theme = open(os.path.join(REPO, "theme.js")).read()
    check(f'WRAPPED_UNTIL = "{wrapped.PROMO_END}"' in theme, "theme.js and wrapped.py end the way in on the same day")
    import datetime  # noqa: E402
    if datetime.date.today().isoformat() < wrapped.PROMO_END:
        def fresh(w, h):
            pg = b.new_page(viewport={"width": w, "height": h})
            pg.on("pageerror", lambda e: problems.append(str(e)))
            wire(pg, site)
            pg.add_init_script("window.__SIP_NO_PROMO = false")
            return pg
        pg = fresh(1280, 800)
        pg.goto(SITE + "/stats.html")
        pg.wait_for_selector(".pagenav .wpromo-pill")
        check(pg.get_attribute(".wpromo-pill", "href") == "/wrapped", "wide screens: the header pill")
        check(pg.evaluate("document.querySelector('.wpromo-card, .wpromo-bubble') === null"), "...and no phone card on a wide screen")
        pg = fresh(390, 844)
        pg.goto(SITE + "/")
        pg.wait_for_selector(".wpromo-card", timeout=8000)
        check(not pg.is_visible(".wpromo-pill"), "phones: no pill in the header")
        pg.click(".wpromo-card__no")
        pg.wait_for_selector(".wpromo-bubble")
        check(pg.evaluate("document.querySelector('.wpromo-card') === null"), "closing the welcome card turns it into the bubble")
        check(pg.get_attribute(".wpromo-bubble", "href") == "/wrapped#play", "the bubble plays the story")
        pg.wait_for_timeout(300)
        check(pg.evaluate("(() => { const b = document.querySelector('.wpromo-bubble').getBoundingClientRect(); return [...document.querySelectorAll('.maptools, #inview')].every((e) => { const r = e.getBoundingClientRect(); return !r.height || b.top >= r.bottom; }); })()"),
              "the bubble sits below the map buttons and the count")
        pg.reload()
        pg.wait_for_selector(".wpromo-bubble")
        pg.wait_for_timeout(1200)
        check(pg.evaluate("document.querySelector('.wpromo-card') === null"), "the welcome card shows once")
        pg = fresh(390, 844)
        pid = load_data()["projects"][0]["id"]
        pg.goto(f"{SITE}/?p={pid}")
        pg.wait_for_selector('body[data-detail="open"]')
        pg.wait_for_timeout(1500)
        check(pg.evaluate("document.querySelector('.wpromo-card') === null"), "a shared link to a project isn't covered by the card")
        pg.evaluate("closeDetail()")
        pg.wait_for_selector(".wpromo-card", timeout=4000)
        check(True, "...which comes once the project is closed")
        pg.goto(SITE + "/wrapped.html")
        pg.wait_for_timeout(500)
        check(pg.evaluate("document.querySelector('.wpromo-pill, .wpromo-bubble') === null"), "nothing extra on /wrapped itself")
        check(not problems, f"no script errors: {problems}")
    b.close()

# Neighborhood pages: a button to their card, through PROMO_END, then gone.
import pages  # noqa: E402
check(pages.wrapped_hoods(site, "2026-12-08").get(first["name"]) == f"/wrapped/{first['key']}/", "a neighborhood's button goes to its card")
check(pages.wrapped_hoods(site, wrapped.PROMO_END) and pages.wrapped_hoods(site, "2027-01-16") == {}, "the buttons go away after Jan. 15")

print(f"ok   {ok} checks passed")
