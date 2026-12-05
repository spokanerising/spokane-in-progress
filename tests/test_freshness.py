"""Data freshness (issue #38, freshness.js): build.py's sourceDates carry when
the city's permit map was last read and the newest weekly report's end; a read
3+ days old puts a quiet note on the map, Stats and About; fresh or unknown
says nothing; About names the weekly report; offline still wins on the map."""
import json, os, sys, threading, functools
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
sys.path.insert(0, os.path.dirname(__file__))
from harness import make_site, REPO
sys.path.insert(0, REPO)
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# ---- build.py ---------------------------------------------------------------
import build
dates = build.source_dates()
check("cityRecords" in dates and dates["cityRecords"][:2] == "20", dates)
check(len(dates.get("weeklyReport", "")) == 10, dates)

# ---- pages ------------------------------------------------------------------
site, _ = make_site(with_facts=True)
path = os.path.join(site, "projects.json")
base = json.load(open(path))

def write(read_days_ago):
    data = dict(base)
    sd = dict(base.get("sourceDates") or {})
    sd.pop("cityRecords", None)
    if read_days_ago is not None:
        sd["cityRecords"] = (datetime.now(timezone.utc) - timedelta(days=read_days_ago)).isoformat(timespec="seconds")
    sd["weeklyReport"] = "2026-11-22"
    data["sourceDates"] = sd
    json.dump(data, open(path, "w"))

class Pages(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def translate_path(self, p):
        full = super().translate_path(p)
        return full + ".html" if not os.path.exists(full) and os.path.isfile(full + ".html") else full
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Pages, directory=site))
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://localhost:{srv.server_address[1]}"

with sync_playwright() as pw:
    b = pw.chromium.launch()
    for width in (1280, 390):
        ctx = b.new_context(viewport={"width": width, "height": 844}, service_workers="block")
        ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(BASE) else r.fulfill(status=204, body=""))
        page = ctx.new_page()

        def visit(url, ready):
            page.goto(BASE + url)
            page.wait_for_function(ready, timeout=20000)

        for days, stale in ((5, True), (1, False), (None, False)):
            write(days)
            visit("/", "document.querySelectorAll('.maplibregl-canvas, #list li').length > 0")
            page.wait_for_timeout(300)
            note = page.locator("#offline")
            if stale:
                check(note.is_visible(), f"{width}: map note at {days} days")
                text = note.inner_text()
                check("City records last read" in text and "may be down" in text, text)
                check("is-stale" in (note.get_attribute("class") or ""), "quiet style")
            else:
                check(not note.is_visible(), f"{width}: no map note at {days} days")

            visit("/stats", "document.getElementById('asof').textContent.includes('Data as of')")
            s = page.locator("#asof").inner_text()
            check(("City records last read" in s) == stale, f"{width} Stats ({days}): {s}")

            visit("/about", "document.getElementById('asof').textContent.includes('Data as of')")
            a = page.locator("#asof").inner_text()
            check("latest weekly permit report runs through Nov. 22, 2026" in a, a)
            check(("City records last read" in a) == stale, f"{width} About ({days}): {a}")
        ctx.close()

    # Offline wins over the stale note on the map.
    write(5)
    ctx = b.new_context(viewport={"width": 1280, "height": 844}, service_workers="block")
    page = ctx.new_page()
    page.goto(BASE + "/")
    page.evaluate("showOffline(new Date().toISOString())")
    t = page.locator("#offline").inner_text()
    check("offline" in t and "is-stale" not in (page.locator("#offline").get_attribute("class") or ""), t)
    b.close()

srv.shutdown()
print(f"{ok} checks passed")
