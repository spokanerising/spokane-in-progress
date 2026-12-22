"""Search and sharing guardrails (issue #89, phase 5), on every page in
sitemap.xml, as served (the home page, Stats and the Glossary filled from
data/prerender.json, as functions/_middleware.js does):

  - the file exists, with one <title> (at most about 70 characters), a
    50-170 character description and a canonical pointing at itself
  - og:title, og:description, og:url (itself) and an og:image that exists
    in the repo at 1200 x 630, with alt text
  - no forwarding to the map (the old share-page stubs), no noindex
  - any JSON-LD parses and says it's schema.org; breadcrumbs end at the page
  - at least 80 words of text once scripts and styles are stripped
  - every <lastmod> is a real date, not in the future
  - every page /projects/ links to is in the sitemap, and nothing in the
    sitemap is a page marked no longer tracked

The pages are rebuilt first, from the committed data with this branch's
code, in a copy of the site, so a pull request is checked as it will be
once merged (a pull request can't carry the generated pages themselves).
Standard library and Pillow only.
"""
import datetime, html, json, os, re, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
sys.path.insert(0, SRC)
import pages, prerender

# A copy of the site to rebuild the pages in. Images are linked, not copied
# (nothing writes them); everything else is copied, since the build rewrites it.
REPO = tempfile.mkdtemp(prefix="seo-")
def _copy(src, dst):
    if src.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".pdf")):
        try:
            return os.link(src, dst)
        except OSError:
            pass
    return shutil.copy2(src, dst)
shutil.copytree(SRC, REPO, dirs_exist_ok=True, copy_function=_copy,
                ignore=shutil.ignore_patterns(".git", "node_modules", "tests", "permit-reports", ".fonts", "__pycache__"))
_data = json.load(open(os.path.join(REPO, "projects.json"), encoding="utf-8"))
pages.write_all(_data["projects"], REPO, "https://projects.spokanerising.com", _data.get("totals"))
prerender.write(REPO, _data)

ORIGIN = "https://projects.spokanerising.com"
TOP = {"/": "index.html", "/latest": "latest.html", "/atlas": "atlas.html", "/atlas-methods": "atlas-methods.html", "/wrapped": "wrapped.html", "/stats": "stats.html", "/about": "about.html", "/glossary": "glossary.html", "/privacy": "privacy.html", "/use-the-data": "use-the-data.html", "/corrections": "corrections.html"}

ok, problems = 0, []
def check(cond, msg):
    global ok
    if cond:
        ok += 1
    else:
        problems.append(msg)

def read(rel):
    return open(os.path.join(REPO, rel), encoding="utf-8").read()

def meta(text, attr, name):
    m = re.search(rf'<meta {attr}="{re.escape(name)}" content="([^"]*)"', text)
    return html.unescape(m.group(1)) if m else None

try:
    blocks = json.load(open(os.path.join(REPO, prerender.OUT), encoding="utf-8"))["blocks"]
except (OSError, ValueError, KeyError):
    blocks = {}   # before the first refresh: pages as they are
sitemap = read("sitemap.xml")
entries = re.findall(r"<url><loc>([^<]+)</loc>(?:<lastmod>([^<]+)</lastmod>)?</url>", sitemap)
check(len(entries) > 10, f"sitemap.xml lists pages: {len(entries)}")
sizes = {}
tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()

for url, lastmod in entries:
    path = html.unescape(url)[len(ORIGIN):]
    rel = TOP.get(path) or (path.strip("/") + "/index.html")
    where = path
    if not os.path.exists(os.path.join(REPO, rel)):
        check(False, f"{where}: no file {rel}")
        continue
    text = read(rel)
    if path in ("/", "/stats", "/glossary", "/wrapped"):
        text = prerender.fill(text, blocks)
    if lastmod:
        check(re.match(r"^\d{4}-\d{2}-\d{2}$", lastmod) and lastmod <= tomorrow, f"{where}: lastmod {lastmod}")

    titles = re.findall(r"<title>(.*?)</title>", text, re.S)
    check(len(titles) == 1, f"{where}: {len(titles)} <title>s")
    if titles:
        check(0 < len(html.unescape(titles[0])) <= 70, f"{where}: title is {len(html.unescape(titles[0]))} characters: {titles[0]}")
    desc = meta(text, "name", "description") or ""
    check(50 <= len(desc) <= 170, f"{where}: description is {len(desc)} characters: {desc!r}")
    canon = re.search(r'<link rel="canonical" href="([^"]+)"', text)
    check(canon and html.unescape(canon.group(1)) == html.unescape(url), f"{where}: canonical {canon and canon.group(1)}")

    check(meta(text, "property", "og:title"), f"{where}: no og:title")
    check(meta(text, "property", "og:description"), f"{where}: no og:description")
    check(meta(text, "property", "og:url") == html.unescape(url), f"{where}: og:url {meta(text, 'property', 'og:url')}")
    image = meta(text, "property", "og:image") or ""
    check(image.startswith(ORIGIN + "/"), f"{where}: og:image {image!r}")
    check(meta(text, "property", "og:image:alt"), f"{where}: no og:image:alt")
    img = image[len(ORIGIN) + 1:]
    if img and img not in sizes:
        try:
            from PIL import Image
            with Image.open(os.path.join(REPO, img)) as im:
                sizes[img] = im.size
        except OSError:
            sizes[img] = None
    check(sizes.get(img) == (1200, 630), f"{where}: og:image {img} is {sizes.get(img) or 'missing'}")
    check(meta(text, "property", "og:image:width") == "1200" and meta(text, "property", "og:image:height") == "630", f"{where}: og:image size tags")

    check(not re.search(r'location\.replace\("/\?', text), f"{where}: forwards to the map")
    check(not re.search(r'<meta name="robots" content="[^"]*noindex', text), f"{where}: noindex")
    for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S):
        try:
            blob = json.loads(raw)
        except ValueError as err:
            check(False, f"{where}: JSON-LD doesn't parse: {err}")
            continue
        check(blob.get("@context") == "https://schema.org", f"{where}: JSON-LD @context")
        for thing in blob.get("@graph", [blob]):
            if thing.get("@type") == "BreadcrumbList":
                items = thing.get("itemListElement") or []
                check(items and items[-1].get("item") == html.unescape(url), f"{where}: breadcrumbs end at {items and items[-1].get('item')}")

    body = text.split("<body", 1)[-1]
    body = re.sub(r"<(script|style|noscript|svg)\b.*?</\1>", " ", body, flags=re.S)
    words = re.findall(r"[A-Za-z0-9][\w’'.,-]*", html.unescape(re.sub(r"<[^>]+>", " ", body)))
    check(len(words) >= 80, f"{where}: {len(words)} words of text")

in_sitemap = {html.unescape(u)[len(ORIGIN):] for u, _ in entries}
linked = set(re.findall(r'href="(/(?:p|n|d|by)/[^"/]+/)"', read("projects/index.html")))
check(linked and not (linked - in_sitemap), f"/projects/ links pages not in the sitemap: {sorted(linked - in_sitemap)[:5]}")
gone = {path for path in in_sitemap if path not in TOP and os.path.exists(os.path.join(REPO, path.strip("/"), "index.html"))
        and '<meta name="sip-page" content="gone">' in read(path.strip("/") + "/index.html")}
check(not gone, f"no-longer-tracked pages in the sitemap: {sorted(gone)[:5]}")

shutil.rmtree(REPO, ignore_errors=True)
if problems:
    print("\n".join(problems[:40]))
    raise AssertionError(f"{len(problems)} search/sharing problem(s); first: {problems[0]}")
print(f"{ok} checks passed ({len(entries)} pages)")
