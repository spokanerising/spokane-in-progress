"""The site's security headers (_headers, issue #79): the basic set is there,
and the Content Security Policy lists every outside service the site's
scripts talk to, so turning it on for real can't break the map or search.
Also /media/ never serves the error reports kept beside the photos."""
import os, re
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

text = open(os.path.join(REPO, "_headers"), encoding="utf-8").read()
block = text.split("\n/*\n", 1)
check(len(block) == 2, "a /* block")
headers = dict(re.findall(r"^  ([A-Za-z-]+): (.+)$", block[1].split("\n\n", 1)[0], re.M))   # the /* block alone
for name, want in [("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "strict-origin-when-cross-origin"),
                   ("X-Frame-Options", "SAMEORIGIN"), ("Strict-Transport-Security", "max-age=")]:
    check(want in headers.get(name, ""), f"{name}: {headers.get(name)}")
check("geolocation=(self)" in headers.get("Permissions-Policy", ""), "Near me can still ask for your location")
check("Content-Security-Policy-Report-Only" not in headers, "the policy is enforced, not report-only")
csp = dict(d.strip().split(" ", 1) for d in headers["Content-Security-Policy"].split(";") if " " in d.strip())
check(csp.get("report-uri") == "/oops", "reports go to /oops")

# Every host the scripts fetch from (not plain links) is allowed.
FETCHED = {"tiles.openfreemap.org", "services.spokanegis.org", "nominatim.openstreetmap.org", "server.arcgisonline.com"}
# Loaded as a script and a frame, not fetched: Turnstile, the spam check on Suggest an edit (issue 269).
SCRIPTED = {"challenges.cloudflare.com"}
LINKS = {"bsky.app", "cp.spokanecounty.org", "www.esri.com", "www.google.com", "www.linkedin.com", "www.reddit.com", "x.com"}
seen = set()
for f in ["app.js", "stats.js", "toc.js", "share.js", "glossary.js", "install.js", "numbers.js", "editor.js", "about.js", "sw.js", "oops.js", "page.js", "merge-panel.js", "theme.js", "chartdata.js", "chart-builder.js", "suggest.js", "mylist.js"]:
    seen |= set(re.findall(r"https://([a-z0-9.-]+)", open(os.path.join(REPO, f), encoding="utf-8").read()))
new = seen - FETCHED - LINKS - SCRIPTED
check(not new, f"a script uses a new outside site: {sorted(new)}. If it fetches from it, add it to connect-src in _headers (and FETCHED here); if it only links to it, add it to LINKS")
for host in SCRIPTED:
    check(f"https://{host}" in csp["script-src"] and f"https://{host}" in csp["frame-src"], f"script-src and frame-src have {host}")
for host in FETCHED:
    check(f"https://{host}" in csp["connect-src"], f"connect-src has {host}")
check("https://static.cloudflareinsights.com" in csp["script-src"] and "https://cloudflareinsights.com" in csp["connect-src"], "Cloudflare Web Analytics allowed")
check("blob:" in csp["worker-src"], "the map's workers (blob:) allowed")

# Web Analytics beacon (#100): exactly once on every reader-facing page, with the
# projects.spokanerising.com site token. Not on /admin/ (private).
for f in ["index.html", "about.html", "glossary.html", "stats.html", "charts/index.html", "404.html", "privacy.html"]:
    page = open(os.path.join(REPO, f), encoding="utf-8").read()
    check(page.count("static.cloudflareinsights.com/beacon.min.js") == 1, f"{f}: one analytics beacon")
    check("0d8e55f3e15f4e3d9fef71d949e24dc5" in page, f"{f}: beacon has the site token")
check("cloudflareinsights" not in open(os.path.join(REPO, "admin", "index.html"), encoding="utf-8").read(), "no beacon on /admin/")

# The photo server's file pattern can't reach the error reports.
media = open(os.path.join(REPO, "functions", "media", "[[path]].js"), encoding="utf-8").read()
pattern = re.search(r"const KEY = /(.+)/;", media).group(1)
check(not re.match(pattern, "_errors/2026-11-28/20261128T120000000Z-abc123.json"), "/media/ doesn't serve _errors/")
check(re.match(pattern, "city-b26m0015pdev/20261127T193751Z-2fe8e789.jpg"), "but does serve photos")
print(f"{ok} checks passed")
