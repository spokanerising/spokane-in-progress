"""Offline mode (issue #45, phase 2): sw.js against a real local server, since
a service worker fetches past Playwright's request interception. The site is
served like Cloudflare Pages ("/stats" is stats.html). Checks: it installs and
keeps the app; offline, the map page, Stats, About and a project link still
open, with a note saying how old the projects are; online again, the note
offers the latest; online, new data shows at once (network first); the editor
and uploads are never kept; the manifest and iPhone tags for the installed app."""
import json, os, sys, threading, functools, re
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
sys.path.insert(0, os.path.dirname(__file__))
from harness import make_site, SHOTS, REPO
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# ---- the installed-app files ------------------------------------------------
man = json.load(open(os.path.join(REPO, "site.webmanifest")))
check(man["display"] == "standalone" and man["short_name"] == "Spokane" and man["start_url"] == "/" and man["scope"] == "/" and man["id"] == "/", man)
for page in ["index.html", "stats.html", "about.html", "glossary.html", "404.html"]:
    html = open(os.path.join(REPO, page)).read()
    for tag in ['name="apple-mobile-web-app-capable" content="yes"', 'name="apple-mobile-web-app-title" content="Spokane"',
                'name="apple-mobile-web-app-status-bar-style"', '<script src="/install.js"></script>']:
        check(tag in html, f"{page}: {tag}")
index = open(os.path.join(REPO, "index.html")).read()
starts = re.findall(r'rel="apple-touch-startup-image"[^>]*href="(/splash/[^"]+)"', index)
check(len(starts) >= 10, f"launch screens named: {len(starts)}")
for href in starts:
    check(os.path.isfile(os.path.join(REPO, href.lstrip("/"))), f"{href} exists")
check("/sw.js" in open(os.path.join(REPO, "_headers")).read(), "_headers: sw.js not held by browsers")

# ---- a local server, like Cloudflare Pages --------------------------------------
site, _ = make_site(with_facts=True)
os.makedirs(os.path.join(site, "admin"), exist_ok=True)
open(os.path.join(site, "admin", "index.html"), "w").write("<!doctype html><title>admin</title><p>admin")

class Pages(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def translate_path(self, path):
        full = super().translate_path(path)
        if not os.path.exists(full) and os.path.isfile(full + ".html"):
            return full + ".html"
        return full
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Pages, directory=site))
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://localhost:{srv.server_address[1]}"
ids = [p["id"] for p in json.load(open(os.path.join(site, "projects.json")))["projects"]]

with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, service_workers="allow")
    # Map tiles and the style are other websites: answer with nothing, quickly.
    ctx.route(re.compile(r"^https://"), lambda r: r.fulfill(status=204, body=""))
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    ready = "typeof state !== 'undefined' && state.list && state.list.length"

    pg.goto(BASE + "/"); pg.wait_for_function(ready)
    pg.wait_for_function("navigator.serviceWorker.controller || navigator.serviceWorker.ready.then(() => true)")
    pg.reload(); pg.wait_for_function(ready)
    pg.wait_for_function("!!navigator.serviceWorker.controller", timeout=10000)
    check(True, "service worker in control")
    kept = pg.evaluate("""async () => { const c = await caches.open('sip-shell-1'); return (await c.keys()).map(r => new URL(r.url).pathname); }""")
    for path in ["/", "/stats", "/about", "/glossary", "/app.js", "/styles.css", "/projects.json", "/install.js", "/vendor/maplibre-gl-4.7.1/maplibre-gl.js"]:
        check(path in kept, f"kept {path}: {kept}")
    check(pg.locator("#offline").is_hidden(), "no offline note online")

    # ---- online, new data shows at once ----------------------------------------
    data = json.load(open(os.path.join(site, "projects.json")))
    data["projects"][0]["name"] = "Freshly Renamed Apartments"
    json.dump(data, open(os.path.join(site, "projects.json"), "w"))
    pg.reload(); pg.wait_for_function(ready)
    check(pg.evaluate("state.projects.some(p => p.name === 'Freshly Renamed Apartments')"), "network first: today's data, not the kept copy")
    # A deploy with new code reaches an installed app on its next open (#79).
    app_js = os.path.join(site, "app.js")
    original = open(app_js, encoding="utf-8").read()
    open(app_js, "w", encoding="utf-8").write(original + "\nwindow.__SIP_DEPLOY = 2;\n")
    pg.reload(); pg.wait_for_function(ready)
    check(pg.evaluate("window.__SIP_DEPLOY") == 2, "a new app.js is used at once, not the kept copy")
    open(app_js, "w", encoding="utf-8").write(original)

    # ---- offline -------------------------------------------------------------------
    ctx.set_offline(True)
    pg.reload(); pg.wait_for_function(ready)
    check(pg.locator(".card").count() > 10, "offline: the list still draws")
    check(pg.evaluate("state.projects.some(p => p.name === 'Freshly Renamed Apartments')"), "offline: the latest kept copy")
    note = pg.locator("#offline")
    check(note.is_visible() and note.inner_text().startswith("You’re offline. Showing projects as of"), note.inner_text())
    pg.screenshot(path=f"{SHOTS}/offline-phone.png")
    pg.goto(f"{BASE}/?p={ids[3]}"); pg.wait_for_function(ready); pg.wait_for_selector("#detail:not([hidden])")
    check(True, "offline: a project link opens")
    for path, sel in [("/stats", "h1"), ("/about", "h1"), ("/glossary", "h1")]:
        pg.goto(BASE + path); pg.wait_for_selector(sel)
        check(pg.locator(".tabbar").is_visible(), f"offline: {path} opens")
    # The editor and uploads are never kept.
    pg.goto(BASE + "/")
    pg.wait_for_function(ready)
    for path in ["/admin/", "/api/me", "/media/x.jpg"]:
        got = pg.evaluate(f"caches.match('{path}').then(r => !!r)")
        check(not got, f"{path} not kept")
    failed = pg.evaluate("fetch('/api/me').then(() => false, () => true)")
    check(failed, "offline: the editor's API isn't answered from a copy")

    # ---- back online -----------------------------------------------------------
    pg.goto(BASE + "/"); pg.wait_for_function(ready)
    ctx.set_offline(False)
    pg.wait_for_function("document.getElementById('offline').textContent.startsWith('Back online')", timeout=5000)
    pg.locator(".offline__reload").click(); pg.wait_for_function(ready)
    pg.wait_for_timeout(300)
    check(pg.locator("#offline").is_hidden(), "the latest, and the note goes")

    # ---- the kill switch (#79): OFF = true in sw.js turns offline mode off ----
    sw = os.path.join(site, "sw.js")
    src = open(sw, encoding="utf-8").read()
    check("const OFF = false;" in src, "sw.js has the kill switch, off")
    open(sw, "w", encoding="utf-8").write(src.replace("const OFF = false;", "const OFF = true;"))
    def kill_state():
        return pg.evaluate("Promise.all([navigator.serviceWorker.getRegistrations(), caches.keys()]).then(([r, k]) => [r.length, k.filter(n => n.startsWith('sip-'))])")
    pg.goto(BASE + "/"); pg.wait_for_function(ready)
    # Browsers check sw.js for a new version on each visit; here the check is
    # asked for directly. The new sw.js takes over, clears up and reloads the page.
    pg.evaluate("navigator.serviceWorker.getRegistration().then(r => r && r.update()).catch(() => null)")
    regs, left = None, None
    for _ in range(40):
        try:
            regs, left = kill_state()
        except Exception:
            # The kill switch reloads the page; a check that was running when
            # it did is cut off. Wait for the reload and look again.
            pg.wait_for_load_state("load")
            continue
        if regs == 0 and not left:
            break
        pg.wait_for_timeout(250)
    check(regs == 0, f"kill switch: offline mode is off ({regs} registered)")
    check(left == [], f"kill switch: the kept files are gone {left}")
    pg.wait_for_load_state("load"); pg.wait_for_function(ready)
    check(not pg.evaluate("!!navigator.serviceWorker.controller"), "kill switch: nothing answers for the site")
    check(pg.locator(".card").count() > 10, "kill switch: the site still works, from the network")
    open(sw, "w", encoding="utf-8").write(src)

    check(not errors, errors)
    b.close()
srv.shutdown()
print(f"{ok} checks passed")
