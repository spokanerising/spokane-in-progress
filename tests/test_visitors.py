"""The Visitors page (/admin/visitors/) and the "visits this week" link in the
Editor's header: functions/api/visitors.js in Node with a fake Cloudflare, then
both pages in a browser with /api/ faked. The link and the page show the same
numbers."""
import json, os, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# ---- the function, in Node -------------------------------------------------------
SCRIPT = r"""
const v = await import("./visitors.mjs");
let ok = 0;
const check = (cond, what) => { if (!cond) { console.log("FAIL: " + what); process.exit(1); } ok++; };
let asked = [];
const hour = (daysAgo, h) => { const d = new Date(Date.now() - daysAgo * 864e5); d.setUTCHours(h, 0, 0, 0); return d.toISOString(); };
const ANSWER = { data: { viewer: { accounts: [{
  total: [{ count: 300, sum: { visits: 100 } }], prev: [{ count: 200, sum: { visits: 80 } }],
  hours: [{ count: 30, sum: { visits: 10 }, dimensions: { datetimeHour: hour(2, 20) } },
          { count: 6, sum: { visits: 2 }, dimensions: { datetimeHour: hour(1, 3) } }],
  paths: [{ count: 120, dimensions: { requestPath: "/" } }, { count: 40, dimensions: { requestPath: "/stats.html" } },
          { count: 20, dimensions: { requestPath: "/stats" } }, { count: 30, dimensions: { requestPath: "/p/city-x" } },
          { count: 5, dimensions: { requestPath: "/index.html" } }],
  sources: [{ sum: { visits: 70 }, dimensions: { refererHost: "" } }, { sum: { visits: 0 }, dimensions: { refererHost: "projects.spokanerising.com" } },
            { sum: { visits: 20 }, dimensions: { refererHost: "www.bing.com" } }],
  countries: [{ sum: { visits: 95 }, dimensions: { countryName: "US" } }],
  devices: [{ count: 180, dimensions: { deviceType: "desktop" } }, { count: 120, dimensions: { deviceType: "mobile" } }],
  speed: [{ count: 50, quantiles: { pageLoadTimeP50: 812.4 } }],
}] } } };
let reply = () => new Response(JSON.stringify(ANSWER));
globalThis.fetch = async (url, init) => {
  check(String(url) === "https://api.cloudflare.com/client/v4/graphql", "asks Cloudflare's GraphQL");
  check(init.signal, "with a timeout");
  asked.push({ auth: init.headers.authorization, body: JSON.parse(init.body) });
  return reply();
};
const call = async (q, env = { CF_ANALYTICS_TOKEN: "tok" }) => {
  const r = await v.onRequestGet({ request: new Request("https://projects.spokanerising.com/api/visitors" + q), env });
  return { status: r.status, body: await r.json(), cache: r.headers.get("cache-control") };
};

let r = await call("?days=7", {});
check(r.status === 503 && r.body.error === "setup" && asked.length === 0, "no key: says so, asks nobody");
r = await call("?days=12");
check(r.status === 400 && asked.length === 0, "only 7, 30 or 90 days");

r = await call("?days=7");
check(r.status === 200, "answers " + JSON.stringify(r.body));
const a = asked[0];
check(a.auth === "Bearer tok", "sends the key");
const f = a.body.variables.f.AND;
check(f.some((x) => x.bot === 0) && f.some((x) => x.requestHost === "projects.spokanerising.com"), "real readers only: no bots, no tests, no previews");
const span = (g) => new Date(g.AND[0].datetime_leq) - new Date(g.AND[0].datetime_geq);
check(Math.abs(span(a.body.variables.f) - 7 * 864e5) < 5000 && a.body.variables.p.AND[0].datetime_leq === a.body.variables.f.AND[0].datetime_geq, "this week, and the week before");
check(a.body.variables.a === "90766a823eaa4ab8bb6a0153b7d6c6eb", "the site's account");
const b = r.body;
check(b.visits === 100 && b.views === 300 && b.prevVisits === 80, "totals");
check(b.daily.length === 7 && b.daily.reduce((s, d) => s + d.visits, 0) === 12, "a row for every day, empty ones too");
check(/^\d{4}-\d{2}-\d{2}$/.test(b.daily[6].date), "dates");
check(JSON.stringify(b.pages.slice(0, 3)) === JSON.stringify([{ path: "/", views: 125 }, { path: "/stats", views: 60 }, { path: "/p/city-x/", views: 30 }]), "one row per page " + JSON.stringify(b.pages));
check(b.sources.length === 2 && b.sources[0].host === "" && b.sources[1].host === "www.bing.com", "the site's own pages aren't a source");
check(b.phoneShare === 0.4 && b.loadMs === 812, "phones and speed");
check(r.cache.startsWith("private"), "kept only in the editor's browser");

reply = () => new Response(JSON.stringify({ errors: [{ message: "not authorized" }] }));
r = await call("?days=30");
check(r.status === 502 && r.body.error.includes("not authorized"), "Cloudflare's refusal, in words");
reply = () => { throw new TypeError("fetch failed"); };
r = await call("?days=30");
check(r.status === 502 && r.body.error.includes("Couldn't reach"), "Cloudflare down");
console.log("OK " + ok);
"""
d = tempfile.mkdtemp(prefix="visitors-")
shutil.copy(os.path.join(REPO, "functions", "api", "visitors.js"), os.path.join(d, "visitors.mjs"))
open(os.path.join(d, "run.mjs"), "w").write(SCRIPT)
res = subprocess.run(["node", "run.mjs"], cwd=d, capture_output=True, text=True)
check(res.returncode == 0 and res.stdout.strip().startswith("OK"), res.stdout + res.stderr)
ok += int(res.stdout.split()[-1])

# ---- the pages, in a browser ------------------------------------------------------
site, data = make_site()
shutil.copytree(os.path.join(REPO, "admin"), os.path.join(site, "admin"), dirs_exist_ok=True)
pid = data["projects"][0]["id"]
pname = data["projects"][0]["name"]
DAILY = [{"date": f"2026-12-{d:02d}", "visits": v, "views": v * 3} for d, v in zip(range(5, 12), [5, 598, 101, 69, 41, 31, 47])]
WEEK = {"days": 7, "visits": 892, "views": 2640, "prevVisits": 40, "prevViews": 120, "phoneShare": 0.39, "loadMs": 480, "daily": DAILY,
        "pages": [{"path": "/", "views": 1500}, {"path": "/stats", "views": 90}, {"path": f"/p/{pid}/", "views": 30}],
        "sources": [{"host": "", "visits": 700}, {"host": "www.bing.com", "visits": 110}],
        "countries": [{"code": "US", "visits": 886}, {"code": "CA", "visits": 6}],
        "devices": [{"type": "desktop", "views": 1600}, {"type": "mobile", "views": 1040}]}
MONTH = dict(WEEK, days=30, visits=940, views=2870, prevVisits=0)
state = {"setup": False}
asked = []

def api(route):
    url = route.request.url
    if url.endswith("/api/me"):
        return route.fulfill(status=200, content_type="application/json", body='{"email":"spokanerising@gmail.com"}')
    if "/api/visitors" in url:
        asked.append(url.split("?")[1])
        if state["setup"]:
            return route.fulfill(status=503, content_type="application/json", body='{"error":"setup"}')
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(WEEK if "days=7" in url else MONTH))
    if "/api/inbox" in url:
        return route.fulfill(status=200, content_type="application/json", body='{"waiting":[],"done":[]}')
    route.fulfill(status=200, content_type="application/json", body="{}")

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    pg.route(f"{SITE}/api/**", api)

    pg.goto(f"{SITE}/admin/")
    pg.wait_for_selector(".admin__visits b")
    link = pg.locator(".admin__visits")
    check(link.inner_text() == "892 visits this week, up from 40", "the header link: " + link.inner_text())
    check(link.get_attribute("href") == "/admin/visitors/", "opens the Visitors page")
    check(pg.locator(".admin__tabs [role=tab]").count() == 4, "the tabs stay as they are")

    link.click()
    pg.wait_for_selector("#vz-kpis b")
    kpis = pg.inner_text("#vz-kpis")
    check("940" in kpis and "2,870" in kpis and "39%" in kpis and "0.5 s" in kpis, "30 days by default: " + kpis)
    check(pg.get_attribute(".vz__btn[data-days='30']", "aria-pressed") == "true", "30 days pressed")
    check(pname in pg.inner_text("#vz-pages") and "Map" in pg.inner_text("#vz-pages") and "Stats" in pg.inner_text("#vz-pages"), "pages by name")
    check("Bing" in pg.inner_text("#vz-sources") and "United States" in pg.inner_text("#vz-countries"), "sources and countries in words")
    check(pg.locator(".vz__chart rect").count() == 7 and "Dec. 6: 598" in pg.text_content(".vz__chart"), "a bar a day, the busiest labeled")

    pg.click(".vz__btn[data-days='7']")
    pg.wait_for_function("document.querySelector('#vz-kpis b').textContent === '892'")
    check("up from 40 in the 7 days before" in pg.inner_text("#vz-kpis"), "the change on the week before")
    check(pg.url.endswith("/admin/visitors/?days=7"), "the range is in the address")
    check(pg.inner_text("#vz-kpis b") == "892", "the same visits as the header link")

    state["setup"] = True
    pg.goto(f"{SITE}/admin/visitors/?days=90")
    pg.wait_for_function("document.getElementById('vz-msg').textContent.includes('CF_ANALYTICS_TOKEN')")
    check(pg.locator("#vz-body").is_hidden() and "days=90" in asked[-1], "not set up yet: says what's missing")
    pg.goto(f"{SITE}/admin/")
    pg.wait_for_selector(".admin__visits")
    pg.wait_for_timeout(300)
    check(pg.inner_text(".admin__visits") == "Visitors", "not set up: the link still goes there")
    check(not errors, "no script errors: " + "; ".join(errors))
    b.close()

print(f"OK: {ok} checks")
