"""Visits every page of the site and lists what's wrong (issue 247, part C).

Every address in sitemap.xml, plus the 404 page and /admin/, at phone, tablet
and desktop widths, in light and dark. For each it notes:

  - script errors and console errors
  - files that fail to load (404s and other errors) from the site itself
  - pages that scroll sideways
  - images that don't load
  - links to the site's own pages or #anchors that go nowhere (desktop, light)
  - anything the site's Content Security Policy (from _headers) blocks
  - slow pages: how long each kind of page takes to load (desktop, light)

    python3 tools/site_check.py                  # this copy of the site, served locally
    python3 tools/site_check.py --only /p/       # just the addresses that start with /p/
    python3 tools/site_check.py --json out.json  # also save every finding
    python3 tools/site_check.py --issue          # weekly (site-check.yml): open, update or close
                                                 # one "Site check" issue, assigned to Anthony

Locally, outside services (map tiles, satellite, the address lookup) get the
test harness's stand-ins, so nothing depends on the network. Exits 1 when
anything is found. Needs Playwright (requirements-test.txt).
"""
import argparse, json, os, re, sys, time
from concurrent.futures import ProcessPoolExecutor
from html.parser import HTMLParser
from urllib.parse import urlparse, unquote, urljoin

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
WIDTHS = {"phone": 390, "tablet": 820, "desktop": 1440}
THEMES = ("light", "dark")
# What "drawn" means on the pages that draw in the browser.
READY = {
    "/": "typeof map !== 'undefined' && map && map.loaded() && state.list && state.list.length > 0",
    "/stats": "document.querySelectorAll('#legend .legend__btn').length > 0",
    "/charts/": "window.ChartBuilder && ChartBuilder.result && ChartBuilder.result()",
    "/latest": "document.querySelectorAll('#feed > *').length > 0",
}


# Pages whose #anchors are drawn by their script (the glossary's terms come
# from glossary.json), so the written file doesn't have them yet.
SCRIPT_DRAWN = {"/glossary"}
CSP = None   # set in visit()


def addresses():
    sm = open(os.path.join(REPO, "sitemap.xml"), encoding="utf-8").read()
    paths = [urlparse(u).path or "/" for u in re.findall(r"<loc>([^<]+)</loc>", sm)]
    return paths + ["/no-such-page/", "/admin/"]


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.hrefs = set(), []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("name"):
            self.ids.add(a["name"])
        if tag == "a" and a.get("href"):
            self.hrefs.append(a["href"])


def file_for(path):
    """The file Cloudflare Pages would serve for a path, or None."""
    full = os.path.join(REPO, unquote(path).lstrip("/"))
    if os.path.isdir(full):
        full = os.path.join(full, "index.html")
    elif not os.path.exists(full) and os.path.exists(full + ".html"):
        full += ".html"
    return full if os.path.isfile(full) else None


def static_links():
    """Links in the written pages that go nowhere: missing pages and #anchors.
    Pages drawn in the browser are checked live in visit()."""
    found, ids = [], {}
    def page_ids(f):
        if f not in ids:
            p = Links()
            p.feed(open(f, encoding="utf-8", errors="replace").read())
            ids[f] = p.ids
        return ids[f]
    for path in addresses():
        f = file_for(path)
        if not f:
            continue
        p = Links()
        p.feed(open(f, encoding="utf-8", errors="replace").read())
        for href in p.hrefs:
            u = urlparse(href)
            if u.scheme in ("mailto", "tel", "javascript") or (u.netloc and u.netloc != "projects.spokanerising.com"):
                continue
            target = urlparse(urljoin("https://x" + path, href)).path   # as the browser reads it
            tf = file_for(target)
            if not tf and not target.startswith(("/api/", "/media/", "/cdn-cgi/")):
                found.append({"page": path, "what": "broken link", "detail": href})
            elif tf and u.fragment and tf.endswith(".html") and target.rstrip("/") not in SCRIPT_DRAWN and u.fragment not in page_ids(tf):
                found.append({"page": path, "what": "missing #anchor", "detail": href})
    return found


def policy():
    """The live site's Content-Security-Policy, from _headers, minus where reports go."""
    for line in open(os.path.join(REPO, "_headers"), encoding="utf-8"):
        if line.strip().startswith("Content-Security-Policy:"):
            keep = [d.strip() for d in line.split(":", 1)[1].split(";") if not d.strip().startswith("report-uri")]
            # Here the site is served from site.test, so "the site itself" ('self')
            # must also cover its real address, which a few scripts use in full.
            return "; ".join(keep).replace("'self'", "'self' https://projects.spokanerising.com")
    return None


def visit(batch):
    from harness import wire, SITE
    from playwright.sync_api import sync_playwright
    global CSP
    CSP = policy()
    out = []
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for width_name, theme in [(w, t) for w in WIDTHS for t in THEMES]:
            ctx = b.new_context(viewport={"width": WIDTHS[width_name], "height": 900}, color_scheme=theme,
                                is_mobile=width_name == "phone", has_touch=width_name != "desktop")
            for path in batch:
                if path == "/admin/" and width_name != "desktop":
                    continue   # desktop only, by decision (issue 145)
                pg = ctx.new_page()
                wire(pg, REPO, csp=CSP)
                pg.route(f"{SITE}/api/**", lambda r: r.fulfill(status=401, content_type="application/json", body='{"error": "signed out"}'))
                got = []
                pg.on("pageerror", lambda e: got.append(("script error", str(e).splitlines()[0][:200])))
                pg.on("console", lambda m: got.append(("console error", m.text[:200])) if m.type == "error" else None)
                pg.on("response", lambda r: got.append((f"HTTP {r.status}", r.url.replace(SITE, "")))
                      if r.status >= 400 and r.url.startswith(SITE) and "/api/" not in r.url else None)
                t0 = time.time()
                try:
                    pg.goto(SITE + path, wait_until="load", timeout=30000)
                    load = time.time() - t0
                    ready = READY.get(path)
                    if ready:   # polled from here: the policy blocks wait_for_function's eval
                        until = time.time() + 20
                        while not pg.evaluate(f"() => {{ try {{ return !!({ready}); }} catch {{ return false; }} }}"):
                            if time.time() > until:
                                raise TimeoutError(f"not drawn after 20s: {ready}")
                            pg.wait_for_timeout(100)
                    pg.wait_for_timeout(400)
                    drawn = time.time() - t0
                except Exception as e:   # noqa: BLE001  (a page that never draws is a finding)
                    out.append({"page": path, "width": width_name, "theme": theme, "what": "didn't finish drawing", "detail": str(e).splitlines()[0][:200]})
                    pg.close()
                    continue
                expected = path == "/no-such-page/" or path == "/admin/"
                for what, detail in got:
                    if expected and ("404" in what or "404" in detail or "401" in detail):
                        continue
                    out.append({"page": path, "width": width_name, "theme": theme, "what": what, "detail": detail})
                over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                if over > 1:
                    wide = pg.evaluate("""() => { const w = document.documentElement.clientWidth; const hits = [];
                        for (const el of document.querySelectorAll('body *')) { const r = el.getBoundingClientRect();
                          if (r.right > w + 1 && r.width && getComputedStyle(el).position !== 'fixed') hits.push((el.id ? '#' + el.id : el.tagName.toLowerCase()) + (el.className && typeof el.className === 'string' ? '.' + el.className.split(' ')[0] : '')); }
                        return [...new Set(hits)].slice(0, 4).join(', '); }""")
                    out.append({"page": path, "width": width_name, "theme": theme, "what": "scrolls sideways", "detail": f"{over}px: {wide}"})
                broken = pg.evaluate("[...document.images].filter(i => i.complete && i.naturalWidth === 0 && i.getAttribute('src') && i.loading !== 'lazy').map(i => i.getAttribute('src').slice(0, 120))")
                for src in broken:
                    out.append({"page": path, "width": width_name, "theme": theme, "what": "image didn't load", "detail": src})
                if width_name == "desktop" and theme == "light":
                    out.append({"page": path, "timing": [round(load, 2), round(drawn, 2)]})
                    if path in READY:   # drawn in the browser: check its links now
                        bad = pg.evaluate("""() => [...document.querySelectorAll('a[href^="#"]')].map(a => a.getAttribute('href')).filter(h => h.length > 1 && !document.getElementById(decodeURIComponent(h.slice(1))))""")
                        for h in sorted(set(bad)):
                            out.append({"page": path, "width": width_name, "theme": theme, "what": "missing #anchor", "detail": h})
                pg.close()
            ctx.close()
        b.close()
    return out


LABEL, TITLE = "site-check", "Site check found problems"


def report(by_what, total):
    """One open issue at a time: opened when something breaks, rewritten only
    when the list changes, closed once a check finds nothing (issue 247)."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from check_links import gh
    repo = os.environ.get("GITHUB_REPOSITORY", "spokanerising/spokane-in-progress")
    open_issues = gh(f"repos/{repo}/issues?labels={LABEL}&state=open&per_page=5") or []
    if not by_what:
        for issue in open_issues:
            gh("-X", "POST", f"repos/{repo}/issues/{issue['number']}/comments",
               data={"body": f"This week's check of all {total} pages found nothing wrong. Closing."})
            gh("-X", "PATCH", f"repos/{repo}/issues/{issue['number']}", data={"state": "closed"})
        return
    n = sum(len(rows) for rows in by_what.values())
    lines = [f"The weekly site check opened all {total} pages at phone, tablet and desktop widths, "
             f"in light and dark, and found **{n} problem(s)**. Ask Claude to fix them.\n"]
    for what, rows in sorted(by_what.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"\n**{what}** ({len(rows)})\n")
        lines += [f"- `{page}` {detail} ({', '.join(where) if len(where) < 6 else 'everywhere'})"
                  for page, detail, where in rows[:25]]
        if len(rows) > 25:
            lines.append(f"- … and {len(rows) - 25} more")
    lines.append("\nRun it yourself: `python3 tools/site_check.py`. This issue closes itself once a weekly check finds nothing.")
    body = "\n".join(lines)
    if open_issues:
        if open_issues[0].get("body") != body:
            gh("-X", "PATCH", f"repos/{repo}/issues/{open_issues[0]['number']}", data={"body": body})
        return
    try:
        gh("-X", "POST", f"repos/{repo}/labels", data={"name": LABEL, "color": "fbca04",
           "description": "Problems the weekly site check found (opened and closed automatically)"})
    except RuntimeError:
        pass
    gh("-X", "POST", f"repos/{repo}/issues", data={"title": TITLE, "body": body, "labels": [LABEL],
                                                   "assignees": [os.environ.get("ALERT_ASSIGNEE", repo.split("/")[0])]})


def kind(path):
    m = re.match(r"^/(p|n|d|by)/", path)
    return {"p": "project page", "n": "neighborhood page", "d": "district page", "by": "developer page"}[m.group(1)] if m else path


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--issue", action="store_true")
    a = ap.parse_args(argv)
    paths = [p for p in addresses() if p.startswith(a.only)]
    from harness import ensure_maplibre
    ensure_maplibre()
    t0 = time.time()
    found = static_links() if not a.only else []
    batches = [paths[i::a.workers] for i in range(a.workers)]
    with ProcessPoolExecutor(a.workers) as ex:
        for part in ex.map(visit, batches):
            found += part
    timings = [f for f in found if "timing" in f]
    found = [f for f in found if "timing" not in f]
    # Group: the same problem on many widths or themes is one line.
    groups = {}
    for f in found:
        k = (f["page"], f["what"], f["detail"])
        groups.setdefault(k, set()).add(f"{f.get('width', 'all')}/{f.get('theme', 'all')}" if "width" in f else "html")
    by_what = {}
    for (page, what, detail), where in sorted(groups.items()):
        by_what.setdefault(what, []).append((page, detail, sorted(where)))
    print(f"Checked {len(paths)} addresses × {len(WIDTHS)} widths × {len(THEMES)} themes in {time.time() - t0:.0f}s.")
    for what, rows in sorted(by_what.items(), key=lambda kv: -len(kv[1])):
        print(f"\n## {what}: {len(rows)}")
        for page, detail, where in rows[:25]:
            print(f"  {page}  {detail}  [{', '.join(where) if len(where) < 6 else 'everywhere'}]")
        if len(rows) > 25:
            print(f"  … and {len(rows) - 25} more")
    speed = {}
    for t in timings:
        speed.setdefault(kind(t["page"]), []).append(t["timing"][1])
    print("\n## time to draw, desktop (median, slowest), seconds")
    for k, v in sorted(speed.items(), key=lambda kv: -max(kv[1])):
        v = sorted(v)
        print(f"  {k}: {v[len(v) // 2]:.1f}, {v[-1]:.1f}  ({len(v)} pages)")
    if a.issue:
        report(by_what, len(paths))
    if a.json:
        json.dump({"found": found, "timings": timings}, open(a.json, "w"), indent=1)
    return 0 if a.issue else (1 if found else 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
