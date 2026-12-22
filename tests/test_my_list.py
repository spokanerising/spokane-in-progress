"""My list and "since you last looked" (issue 445).

- First visit: no news, stars on every row, an explanation in My list.
- Starring from the list, the panel and a project page; it survives a reload.
- A return visit: the count on All projects, "Show them", the changed projects
  first in My list with a plain line each, rings and faded dots on the map.
- A project that flips and flips back between visits isn't a change.
- News lasts all day, through reloads; a project just starred brings no old news.
- Saving a place, what's near it, removing it.
- "Copy my list": the link, with and without places, opened on another device,
  and taken out of the address at once.
- Touching a filter or the search goes back to all projects.
- An old offline copy isn't news; storage that's blocked leaves the page as it was.
"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import make_site, wire, SITE, SHOTS
from playwright.sync_api import sync_playwright
import pages

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

site, data = make_site()
P = data["projects"]
READY = "typeof map !== 'undefined' && map && map.loaded() && map.getSource('projects') && state.list"
DAYS = 86400 * 1000
sig = lambda p: [p["status"], (p.get("stalledFrom") or "") if p["status"] == "Stalled" else "", p.get("units") or 0, p.get("homesDone") or 0]
def saved(page): return page.evaluate("JSON.parse(localStorage.getItem('sip-list'))")

errors = []
def visit(b, seed=None, path="/", w=1440, h=900, before="", **kw):
    """A page in a new browser, with what that browser had saved before."""
    ctx = b.new_context(viewport={"width": w, "height": h}, **kw)
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=SITE)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    wire(page, site)
    if seed is not None:
        page.add_init_script(f"if (!localStorage.getItem('sip-list')) localStorage.setItem('sip-list', {json.dumps(json.dumps(seed))});")
    if before:
        page.add_init_script(before)
    page.goto(f"{SITE}{path}")
    page.wait_for_function(READY)
    return page

build = next(p for p in P if p["status"] == "Under Construction" and (p.get("units") or 0) >= 30 and not p.get("homesDone"))
stalled = next(p for p in P if p["status"] == "Pre-Application")
stalled.update(status="Stalled", stalledFrom="Pre-Application")   # the frozen data has none
json.dump(data, open(os.path.join(site, "projects.json"), "w"))
quiet = next(p for p in P if p["status"] == "Applied" and p.get("units"))
new = next(p for p in P if p["status"] == "Approved")
def before(**change):
    """What everything looked like on the last visit: as now, but for `change`."""
    look = {p["id"]: sig(p) for p in P}
    look.update(change)
    return {k: v for k, v in look.items() if v is not None}
CHANGED = {build["id"]: ["Approved", "", build["units"] - 10, 0], stalled["id"]: ["Pre-Application", "", stalled.get("units") or 0, 0], new["id"]: None}
at = int(time.time() * 1000) - 10 * DAYS
look = {"at": at, "built": "2026-01-01T00:00:00Z", "p": before(**CHANGED)}
seed = {"stars": [build["id"], stalled["id"], quiet["id"]], "places": [], "all": {"last": look},
        "list": {"last": {**look, "p": {i: look["p"][i] for i in (build["id"], stalled["id"], quiet["id"])}}}}

with sync_playwright() as pw:
    b = pw.chromium.launch()

    # ---- first visit
    page = visit(b)
    check(page.locator("#mlswitch").is_visible() and page.locator("#mlnote").is_hidden(), "the switch shows; no news on a first visit")
    check(page.locator(".mlstar").count() == len(P), "a star on every row")
    page.click('[data-mylist="mine"]')
    head = page.locator("#mlhead").inner_text()
    check("Keep an eye on the projects you care about" in head and "No account or cookies necessary. Your list lives on your device." in head, head)
    check(page.locator("#status-chips").is_hidden() and page.locator("#empty").is_hidden(), "filters step aside")
    page.click('.mlempty [data-ml="all"]')
    check(page.locator(".card").count() == len(P), "Browse all projects")

    # ---- starring: a row, then the panel; both agree, and a reload keeps it
    star = page.locator(f'[data-star="{build["id"]}"]')
    star.click()
    check(star.get_attribute("aria-pressed") == "true" and page.locator("#detail").is_hidden(), "a star doesn't open the project")
    page.evaluate(f"select({json.dumps(build['id'])}, false)")
    save = page.locator("[data-save-project]")
    check(save.inner_text() == "Saved", "the panel knows")
    save.click()
    check(save.inner_text() == "Save" and star.get_attribute("aria-pressed") == "false", "the panel's button takes the star off")
    save.click()
    page.reload(); page.wait_for_function(READY)
    check(star.get_attribute("aria-pressed") == "true", "kept through a reload")
    check(saved(page)["list"]["last"]["p"][build["id"]] == sig(build), "starts from how it looks now")
    page.click('[data-mylist="mine"]')
    check("1 project" in page.locator(".mllede").inner_text() and page.locator(".card").count() == 1, "following one project")
    check("list=mine" in page.url, "the address remembers My list")
    page.context.close()

    # ---- a return visit
    page = visit(b, seed)
    note = page.locator("#mlnote").inner_text()
    check(note.startswith("3 projects changed since you last looked on "), note)
    check(page.locator("#mlswitch-n").inner_text() == "2 changed", "and two of them are mine")
    page.click('[data-ml="changed"]')
    ids = page.evaluate("state.list.map((p) => p.id)")
    check(set(ids) == set(CHANGED), f"Show them: {ids}")
    check("New on the map." in page.locator(f'.card[data-id="{new["id"]}"]').inner_text(), "a new project")
    page.click('[data-ml="all"]')
    page.click('[data-mylist="mine"]')
    check(page.locator(".mllede").inner_text().startswith("2 projects on your list have changed since you last looked on "), page.locator(".mllede").inner_text())
    rows = page.evaluate("[...document.querySelectorAll('#cards li')].map((li) => li.className === 'mlhed' ? li.textContent : li.querySelector('.card').dataset.id)")
    check(rows[0] == "Changed" and set(rows[1:3]) == {build["id"], stalled["id"]} and rows[3:] == ["No change", quiet["id"]], rows)
    line = page.locator(f'.card[data-id="{build["id"]}"] .mlwhat').inner_text()
    check(line.startswith(f"Now under construction. It was approved. Now {build['units']} homes, up from {build['units'] - 10}."), line)
    line = page.locator(f'.card[data-id="{stalled["id"]}"] .mlwhat').inner_text()
    check(line.startswith("Now stalled. It was under exploration; no city filings in 18 months."), line)
    dots = page.evaluate("map.getSource('projects')._data.features.map((f) => f.properties)")
    check({d["id"] for d in dots if d["changed"]} == {build["id"], stalled["id"]}, "changed projects are ringed")
    check({d["id"] for d in dots if not d["faded"]} == set(seed["stars"]) and len(dots) == len(P), "and the rest fade")
    page.screenshot(path=f"{SHOTS}/my-list.png")

    # News lasts all day: a reload shows it again, though the look is recorded.
    page.goto(f"{SITE}/"); page.wait_for_function(READY)
    check(page.locator("#mlnote").inner_text() == note, "same news after a reload")
    check(page.locator("#mlswitch-n").inner_text() == "", "no count once My list has been looked at today")
    page.click('[data-mylist="mine"]')
    check(page.locator(".mlwhat").count() == 2, "My list keeps its lines")

    # Touching a filter or the search goes back to all projects.
    page.fill("#search", "spokane"); page.wait_for_function("state.mine === null")
    check(page.locator('[data-mylist=""]').get_attribute("aria-pressed") == "true" and page.locator("#status-chips").is_visible(), "search leaves My list")
    page.fill("#search", "")

    # A star today brings no old news with it: this one changed since the last visit.
    page.click(f'[data-star="{new["id"]}"]')
    page.click('[data-mylist="mine"]')
    check(page.locator(f'.card[data-id="{new["id"]}"] .mlwhat').count() == 0, "newly starred, nothing to report")
    # Back closes a project and stays in My list.
    page.locator(".card").first.click(); page.wait_for_selector("#detail:not([hidden])")
    page.go_back(); page.wait_for_selector("#detail", state="hidden")
    check(page.evaluate("state.mine") == "mine", "Back keeps My list")

    # ---- a place
    page.click('[data-ml="place"]')
    spot = {"lat": quiet["lat"], "lng": quiet["lng"]}
    page.evaluate(f"window.__spot = {json.dumps({**spot, 'label': '1 N Test St'})}; geocode = async () => window.__spot")
    page.fill("#mlplace-address", "1 N Test St"); page.fill("#mlplace-name", "<b>Home</b>")
    page.click("#mlplace [type=submit]")
    page.wait_for_selector("[data-place]")
    check(page.locator("[data-place]").inner_text() == "<b>Home</b>, within ½ mile", "the name is text, never markup")
    check(page.locator(".mlpin").inner_text() == "<b>Home</b>", "on the map too")
    near = page.evaluate("mineRows().near.length")
    more = page.locator('[data-ml="more"]')
    if near:
        n = page.locator(".card").count(); more.click()
        check(page.locator(".card").count() == n + near, "Show more near Home")
    check(page.locator(f'.card[data-id="{quiet["id"]}"] .mlwhat').count() == 0, "a new place brings no old news")

    # ---- Copy my list: the reader chooses whether places go along
    page.click('[data-ml="copy"]')
    page.click('.menu [data-item="projects"]'); page.wait_for_timeout(100)
    plain = page.evaluate("navigator.clipboard.readText()")
    check(plain.startswith(f"{SITE}/#mylist=") and "place=" not in plain, plain)
    page.click('[data-ml="copy"]')
    page.click('.menu [data-item="both"]'); page.wait_for_timeout(100)
    full = page.evaluate("navigator.clipboard.readText()")
    check("place=" in full, full)
    page.locator("[data-place]").click(); page.click('.menu [data-item="remove"]')
    check(page.locator("[data-place]").count() == 0 and saved(page)["places"] == [], "Remove takes a place off")
    page.context.close()

    # ---- on another device
    page = visit(b, path=full[len(SITE):])
    check("#" not in page.url, f"the list leaves the address: {page.url}")
    check(page.evaluate("state.mine") == "mine" and set(saved(page)["stars"]) == set(seed["stars"]) | {new["id"]}, "stars arrive")
    check(saved(page)["places"][0]["name"] == "<b>Home</b>", "and the place")
    check("Added 4 projects and 1 place" in page.locator(".mladded").inner_text(), page.locator(".mladded").inner_text())
    page.click('[data-ml="undo"]')
    check(saved(page)["stars"] == [] and "Keep an eye" in page.locator("#mlhead").inner_text(), "Undo")
    # Pasted into a tab that's already open, with junk in it.
    page.evaluate(f"location.hash = 'mylist={quiet['id']},no-such-project,<img>&place=abc,1,X'")
    page.wait_for_function("MyList.read().stars.length === 1")
    check(saved(page)["places"] == [], "a bad place is ignored")
    page.context.close()

    # ---- no false news
    page = visit(b, {**seed, "all": {"last": {**look, "p": before()}}})
    check(page.locator("#mlnote").is_hidden(), "nothing changed, nothing said")
    page.context.close()
    page = visit(b, {**seed, "all": {"last": {**look, "built": "2999-01-01T00:00:00Z"}}})
    check(page.locator("#mlnote").is_hidden() and saved(page)["all"]["last"]["at"] == at, "an older offline copy is neither news nor a look")
    page.context.close()

    # ---- storage blocked: the page as it was
    page = visit(b, before="Object.defineProperty(window, 'localStorage', { get() { throw new Error('blocked'); } });")
    check(page.locator("#mlswitch").is_hidden() and page.locator(".mlstar").count() == 0 and page.locator(".card").count() == len(P), "storage blocked")
    page.context.close()

    # ---- phones: the lowest sheet keeps the stages, unless there's news
    page = visit(b, w=390, h=844, is_mobile=True, has_touch=True)
    check(page.locator("#mlswitch").is_hidden(), "peek: search and stages, as before")
    page.context.close()
    page = visit(b, seed, w=390, h=844, is_mobile=True, has_touch=True)
    check(page.locator("#mlswitch").is_visible(), "peek: news shows")
    page.locator('[data-mylist="mine"]').tap()
    page.wait_for_function("document.body.dataset.sheet === 'full'")
    check(page.locator(".mlwhat").count() == 2, "My list opens in full")
    check(not page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"), "no sideways scroll")
    page.wait_for_timeout(500); page.screenshot(path=f"{SHOTS}/my-list-phone.png")
    page.context.close()

    # ---- Save on a project page, shared with the map
    pages.write_all(P, root=site, origin=SITE)
    ctx = b.new_context(viewport={"width": 1280, "height": 900}); page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    wire(page, site); page.goto(f"{SITE}/p/{stalled['id']}/")
    save = page.locator("[data-save]")
    save.click()
    check(save.inner_text() == "Saved" and saved(page)["list"]["last"]["p"][stalled["id"]] == sig(stalled), "Save on the project page records the same facts")
    page.screenshot(path=f"{SHOTS}/my-list-page.png")
    page.goto(f"{SITE}/?list=mine"); page.wait_for_function(READY)
    check(page.evaluate("state.list.map((p) => p.id)") == [stalled["id"]], "and it's in My list on the map")
    ctx.close()
    b.close()

check(not errors, f"script errors: {errors[:3]}")
print(f"{ok} checks passed")
