"""A real page for every project, neighborhood, council district and
developer or architect, plus /projects/ (issue #89, phase 1).

Each page is plain HTML with everything on it, so search engines, AI answer
engines and link previews read the facts without running JavaScript:

  p/<project id>/   the project: every fact the map's panel shows
                    (project_facts.py), its picture, a map of it and the five
                    nearest projects, and "Open on the map" (/?p=<id>)
  n/<slug>/         a neighborhood council: totals, homes by stage, a map
                    and every project, grouped by stage
  d/<number>/       a City Council district, the same way
  by/<slug>/        a developer or architect on 2+ projects, the same way
  projects/         every current project in one table, and every area page

page.js adds the live maps, the picture tabs and the share buttons. Without
it the pages still show everything, with drawn (SVG) maps.

A project that leaves the map keeps its page, reworded to say it's no
longer tracked and marked noindex. A project whose id changed (its permit
now belongs to another project) gets a 301 in _redirects instead, so search
engines carry the old address's credit over. sitemap.xml lists the home
page, Stats, About, Glossary, Privacy, /projects/ and every current page,
with the date each page's facts last changed (issue #89, phase 3). Those
dates live in data/page-dates.json, and ignore the "Last checked against city
records" line, which changes every morning. Every page carries JSON-LD
(schema.org) breadcrumbs; project pages add the place, its address and its
map point.

build.py calls write_all() after writing projects.json. It can also be run
by itself on the current projects.json:

    python3 pages.py                     # links for projects.spokanerising.com
    python3 pages.py --origin https://<branch>.spokane-in-progress.pages.dev

Standard library only.
"""

import argparse
import glob
import html
import json
import math
import os
import re

import anchors
import branding
import changes
import names
import wrapped
import project_facts as F

SITE_NAME = "Spokane in Progress"
ORIGIN = os.environ.get("SITE_ORIGIN", "https://projects.spokanerising.com").rstrip("/")
CARD = {"path": "/og-card.png", "width": 1200, "height": 630,
        "alt": "Spokane in Progress: a map of Spokane with every tracked housing project as a dot, colored by stage."}
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")
GONE_MARK = '<meta name="sip-page" content="gone">'
ROBOTS_GONE = '<meta name="robots" content="noindex">'
DATES_FILE = os.path.join("data", "page-dates.json")
# The lines on a project page that change with the calendar whatever else
# does ("Last checked", and "Quiet for N months"). A page whose only change is these hasn't changed, for the sitemap's
# dates and for IndexNow (indexnow.py).
LAST_CHECKED = re.compile(r" Last checked against city records [^<]*?\d{4}\.| <b>Quiet for [^<]*</b>")
CHECKS_DATA = re.compile(r"data-checks='[^']*'")
REDIRECTS_START = "# Moved projects (pages.py): an old project id -> the project that has its permit now."
STAGE_PHRASE = F.STAGE_PHRASE
AP_MONTHS = F.AP_MONTHS
PIPELINE = ["Applied", "Approved", "Under Construction"]
# The stages in the order a reader thinks of them on an area page.
# Stalled after applying, then after exploring: the two kinds of Stalled by
# their keys (brand/brand.json, issue 247 part B).
AREA_ORDER = ["Under Construction", "Approved", "Applied", "Pre-Application", "Complete", "stalled-applied", "stalled-exploring"]
STALLED_GROUP = {k["key"]: k["from"] for k in branding.STALLED}
STAGE_HEAD = {**branding.STAGE_LABEL, **{k["key"]: k["label"] for k in branding.STALLED}}
e = F.e
ap_date = F.ap_date
plural = F.plural


def slug(text):
    """Same as the map's slug(): lowercase, anything else becomes a hyphen."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


stage_inferred = F.stage_inferred


def units_of(p):
    return p["units"] if F.is_num(p.get("units")) and p["units"] > 0 else 0


# ---------------------------------------------------------------------------
# Words for each page
# ---------------------------------------------------------------------------

def project_description(p):
    """'Conversion or addition with 96 homes, likely under construction.
    10 N Post St, Riverside.' Only what the data holds, nothing guessed."""
    units = units_of(p) or None
    btype = p.get("buildingType") if p.get("buildingType") not in (None, "", "Not yet known") else ""
    stage = STAGE_PHRASE.get(p.get("status"), (p.get("status") or "").lower())
    if stage_inferred(p):
        stage = "likely under construction"
    elif p.get("statusUpdated") and p.get("stageSinceExact"):
        # Events read with a date ("approved Nov. 17, 2026"); states with "since".
        event = p.get("status") in ("Approved", "Complete")
        stage += f"{' ' if event else ' since '}{ap_date(p['statusUpdated'])}"
    what = " with ".join(x for x in [btype, plural(units, "home", "homes") if units else ""] if x)
    first = ", ".join(x for x in [what, stage] if x)
    first = first[:1].upper() + first[1:] if first else ""
    where = ", ".join(x for x in [p.get("address"), p.get("neighborhood") or p.get("neighborhoodCouncil")] if x)
    text = " ".join(x for x in [f"{first}." if first else "", f"{where}." if where else ""] if x)
    # Search engines want 50 or more characters; a sparse project gets the site's line.
    return text if len(text) >= 50 else f"{text} A housing project in Spokane, WA, tracked by Spokane in Progress.".strip()


def area_homes(items, bucket=None):
    """(homes, houses, adus, by stage {stage: homes}). bucket: this area's
    totals from projects.json (issue 123), so the homes match the map's and
    include houses and ADUs."""
    if bucket:
        by = {s: b.get("homes", 0) for s, b in bucket.items()}
        return (sum(by.values()), sum(b.get("houses", 0) for b in bucket.values()),
                sum(b.get("adus", 0) for b in bucket.values()), by)
    by = {}
    for p in items:
        by[p.get("status")] = by.get(p.get("status"), 0) + units_of(p)
    return sum(by.values()), 0, 0, by


def area_description(name, items, bucket=None):
    homes, houses, adus, _ = area_homes(items, bucket)
    building = sum(1 for p in items if p.get("status") == "Under Construction")
    parts = [f"{plural(len(items), 'housing project', 'housing projects')} in {name}"]
    if homes:
        parts[0] += f", with at least {homes:,} homes"
    extra = " and ".join(x for x in [plural(houses, "house", "houses") if houses else "",
                                       plural(adus, "ADU", "ADUs") if adus else ""] if x)
    if extra:
        parts[0] += f" (including {extra})"
    if building:
        parts.append(f"{plural(building, 'project', 'projects')} under construction")
    text = "; ".join(parts) + "."
    tail = " From first proposals to move-in, tracked by Spokane in Progress."
    return text + tail if len(text + tail) <= 160 else text   # search results cut off past ~160


def page_title(title):
    """'<title> · Spokane in Progress', dropping the site name past ~60 characters."""
    full = f"{title} · {SITE_NAME}"
    return full if len(full) <= 70 else title


# ---------------------------------------------------------------------------
# The page around the content
# ---------------------------------------------------------------------------

TABBAR = """<nav class="tabbar" aria-label="Sections">
  <a class="tabbar__tab" href="/" data-tab="map"><svg class="tabbar__icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3.5 6.5 9 4l6 2.5L20.5 4v13.5L15 20l-6-2.5L3.5 20z"/><path d="M9 4v13.5M15 6.5V20"/></svg><span>Map</span></a>
  <a class="tabbar__tab" href="/?view=list" data-tab="list"><svg class="tabbar__icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M8.5 6.5H20M8.5 12H20M8.5 17.5H20"/><circle cx="4.5" cy="6.5" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="17.5" r="1"/></svg><span>List</span></a>
  <a class="tabbar__tab" href="/latest" data-tab="latest"><svg class="tabbar__icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M4 5h13v14H6a2 2 0 0 1-2-2z"/><path d="M17 9h3v8a2 2 0 0 1-2 2"/><path d="M7 9h7M7 12.5h7M7 16h4"/></svg><span>Latest</span></a>
  <a class="tabbar__tab" href="/stats" data-tab="stats"><svg class="tabbar__icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M3.5 20.5h17"/><path d="M6 20V12h3v8M10.5 20V5h3v15M15 20V9h3v11"/></svg><span>Stats</span></a>
  <button class="tabbar__tab" type="button" data-tab="more" popovertarget="tabmore"><svg class="tabbar__icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><circle cx="5.5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18.5" cy="12" r="1.2"/></svg><span>More</span></button>
  <div class="tabmore" id="tabmore" popover>
    <a class="tabmore__item" href="/atlas"><b>Atlas</b><span>What zoning allows on every lot</span></a>
    <a class="tabmore__item" href="/about"><b>About</b><span>How this site works, and its sources</span></a>
    <a class="tabmore__item" href="/glossary"><b>Glossary</b><span>The terms, in plain English</span></a>
  </div>
</nav>"""

ARROW = '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 8h10M9 4l4 4-4 4"/></svg>'


def content_key(text):
    """A page's text without the daily "Last checked" line, or the quick
    checks' list of sites nearby, which moves when other projects do."""
    return CHECKS_DATA.sub("", LAST_CHECKED.sub("", text))


def json_ld(things):
    """<script type="application/ld+json"> for schema.org objects, safe inside HTML."""
    if not things:
        return ""
    body = things[0] if len(things) == 1 else {"@context": "https://schema.org", "@graph": [
        {k: v for k, v in t.items() if k != "@context"} for t in things]}
    text = json.dumps(body, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f'<script type="application/ld+json">{text}</script>\n'


def breadcrumbs_ld(origin, url, crumbs):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": label, "item": f"{origin}{h}" if h else url}
        for i, (label, h) in enumerate(crumbs)]}


def place_ld(p, url):
    """The project as a schema.org Place: what's on the page, nothing more."""
    out = {"@context": "https://schema.org", "@type": "Place", "name": p.get("name") or "Housing project", "url": url}
    if p.get("description"):
        out["description"] = p["description"]
    if p.get("address"):
        out["address"] = {"@type": "PostalAddress", "streetAddress": p["address"], "addressLocality": "Spokane",
                          "addressRegion": "WA", "addressCountry": "US"}
    if isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lng"), (int, float)):
        out["geo"] = {"@type": "GeoCoordinates", "latitude": round(p["lat"], 6), "longitude": round(p["lng"], 6)}
    # The page's In the news links, yours and automatic (#15), one NewsArticle each.
    news = []
    for n in (p.get("news") or []) + (p.get("newsAuto") or []):
        if not isinstance(n, dict) or not str(n.get("url") or "").lower().startswith(("https://", "http://")):
            continue
        art = {"@type": "NewsArticle", "url": n["url"], "headline": n.get("headline") or n.get("outlet") or n["url"]}
        if n.get("date"):
            art["datePublished"] = n["date"]
        if n.get("outlet"):
            art["publisher"] = {"@type": "Organization", "name": n["outlet"]}
        news.append(art)
    if news:
        out["subjectOf"] = news
    return out


def page(*, origin, path, title, description, heading, kicker="", main="", aside="", crumbs=(),
         card=None, gone=False, og_title=None, data=None, current=None, ld=()):
    """The whole document. main and aside are HTML; crumbs: [(label, href)],
    the last one the page itself (no href). data: JSON for page.js's map.
    ld: schema.org objects beyond the breadcrumbs (none on a gone page)."""
    url = f"{origin}{path}"
    card = card or {**CARD, "type": "image/png"}
    image = f"{origin}{card['path']}"
    og_title = og_title or title
    crumb_html = ""
    if crumbs:
        parts = [f'<a href="{e(h)}">{e(label)}</a>' if h else f'<span aria-current="page">{e(label)}</span>'
                 for label, h in crumbs]
        crumb_html = f'<nav class="crumbs" aria-label="Breadcrumb">{"<span aria-hidden=\"true\">›</span>".join(parts)}</nav>'
    head_note = f"{GONE_MARK}\n{ROBOTS_GONE}\n" if gone else ""
    ld_tag = "" if gone else json_ld(([breadcrumbs_ld(origin, url, crumbs)] if crumbs else []) + list(ld))
    data_tag = (f'<script type="application/json" id="page-data">{json.dumps(data, separators=(",", ":")).replace("</", "<\\/")}</script>\n'
                if data else "")
    nav = "".join(f'<a href="{h}"{" aria-current=\"page\"" if current == h else ""}>{label}</a>'
                  for label, h in [("Map", "/"), ("Latest", "/latest"), ("Atlas", "/atlas"), ("Projects", "/projects/"), ("Stats", "/stats"), ("About", "/about")])
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
{head_note}<title>{e(page_title(title))}</title>
<meta name="description" content="{e(description)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:locale" content="en_US">
<meta property="og:url" content="{e(url)}">
<meta property="og:title" content="{e(og_title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:image" content="{e(image)}">
<meta property="og:image:type" content="{card['type']}">
<meta property="og:image:width" content="{card['width']}">
<meta property="og:image:height" content="{card['height']}">
<meta property="og:image:alt" content="{e(card['alt'])}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(og_title)}">
<meta name="twitter:description" content="{e(description)}">
<meta name="twitter:image" content="{e(image)}">
<meta name="twitter:image:alt" content="{e(card['alt'])}">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="manifest" href="/site.webmanifest">
<meta name="theme-color" content="#126781">
{ld_tag}<script id="theme-boot">try{{if(/^(light|dark)$/.test(localStorage.getItem("theme")))document.documentElement.dataset.theme=localStorage.getItem("theme")}}catch(e){{}}addEventListener("pagereveal",function(e){{var v=e.viewTransition;if(v)[v.ready,v.finished,v.updateCallbackDone].forEach(function(p){{p&&p.catch(function(){{}})}})}});addEventListener("unhandledrejection",function(e){{var r=e.reason;if(r&&r.name==="InvalidStateError"&&/^Transition was/.test(r.message))e.preventDefault()}})</script>
<link rel="preload" href="/vendor/fonts-5.3.0-sip1/literata-latin-opsz-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/vendor/fonts-5.3.0-sip1/libre-franklin-latin-wght-normal.woff2" as="font" type="font/woff2" crossorigin>
<link href="/vendor/fonts-5.3.0-sip1/fonts.css" rel="stylesheet">
<link href="/brand.css" rel="stylesheet">
<link href="/styles.css" rel="stylesheet">
<link href="/page.css" rel="stylesheet">
</head>
<body class="page spage">

<header class="masthead masthead--page">
  <div class="masthead__page">
    <div class="lockup lockup--page">
      <a class="lockup__logo" href="https://spokanerising.com"><img class="lockup__img" src="/brand/logo-primary.svg" alt="Spokane Rising" width="42" height="42"></a>
      <a class="masthead__home" href="/"><span class="masthead__title">Spokane <em>in Progress</em></span></a>
    </div>
    <nav class="pagenav" aria-label="Site">{nav}</nav>
  </div>
</header>

<div class="spage__wrap">
{crumb_html}
<div class="spage__cols{' spage__cols--one' if not aside else ''}">
<main class="spage__main" id="main">
{f'<p class="kicker">{kicker}</p>' if kicker else ''}
<h1 class="spage__hed">{e(heading)}</h1>
{main}
</main>
{f'<aside class="spage__aside" aria-label="Nearby">{aside}</aside>' if aside else ''}
</div>
</div>

{TABBAR}

<footer class="colophon colophon--page spage__colophon">
  <p><strong>Spokane in Progress</strong> is produced by Anthony Gill, writer of <a href="https://spokanerising.com">Spokane Rising</a>. It is an independent project, not affiliated with, endorsed by, or speaking for the City of Spokane. Information is from public records and may be incomplete, out of date, or wrong. Check with the City of Spokane before relying on it. Text and data are free to reuse under <a href="/about#h-reuse">CC BY 4.0</a>. Corrections: <a href="mailto:spokanerising@gmail.com">spokanerising@gmail.com</a>.</p>
  <p class="spage__links"><a href="/projects/">All projects</a> · <a href="/">Map</a> · <a href="/stats">Stats</a> · <a href="/glossary">Glossary</a> · <a href="/about">About</a> · <a href="/use-the-data">Use the data</a> · <a href="/corrections">Corrections</a></p>
</footer>

{data_tag}<script src="/theme.js"></script>
<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon='{{"token": "0d8e55f3e15f4e3d9fef71d949e24dc5", "spa": true}}'></script>
<script src="/oops.js"></script>
<script src="/share.js"></script>
<script src="/mylist.js"></script>
<script src="/page.js"></script>
<script src="/suggest.js"></script>
<script src="/install.js"></script>
</body>
</html>
"""


def atlas_view(outline):
    """'/atlas?c=lng,lat&z=zoom' framing an area's outline (issue 298), or ''."""
    if not outline:
        return ""
    rings = [outline["coordinates"][0]] if outline["type"] == "Polygon" else [poly[0] for poly in outline["coordinates"]]
    xs = [c[0] for r in rings for c in r]
    ys = [c[1] for r in rings for c in r]
    if not xs:
        return ""
    span = max(max(xs) - min(xs), (max(ys) - min(ys)) * 1.5, 1e-4)   # a degree of latitude is ~1.5 of longitude here
    z = max(12, min(16, int(math.log2(360 / span)) - 1))
    return f"/atlas?c={(min(xs) + max(xs)) / 2:.5f},{(min(ys) + max(ys)) / 2:.5f}&z={z}"


def save_button(p):
    """Save to My list (issue 445): page.js shows it when the browser can keep
    a list. Carries what mylist.js compares on the reader's next visit."""
    data = {k: p[k] for k in ("id", "name", "status", "stalledFrom", "units", "homesDone") if p.get(k)}
    return f'<button type="button" class="sbtn" data-save=\'{e(json.dumps(data, separators=(",", ":")))}\' aria-pressed="false" hidden>Save</button>'


def buttons(map_href, share_title, suggest="", atlas="", save=""):
    return (f'<div class="sbtns"><a class="sbtn sbtn--ink" href="{e(map_href)}">Open on the map {ARROW}</a>'
            + (f'<a class="sbtn" href="{e(atlas)}">What zoning allows here</a>' if atlas else "") + save +
            f'<button type="button" class="sbtn" data-share data-title="{e(share_title)}" hidden>Share</button>'
            '<button type="button" class="sbtn" data-copy hidden>Copy link</button>'
            f'<button type="button" class="sbtn" data-print hidden>Print</button>{suggest}</div>')


# Suggest an edit (issue 269): suggest.js shows the button, and the form it
# opens, once the spam check is set up; until then the page's "Send a
# correction" email link stands. The form starts from what the page shows.
SUGGEST_FIELDS = (("status", None), ("units", None), ("stories", None), ("developer", "Developer"), ("architect", "Architect"))


def suggest_button(p):
    detail = {f.get("label"): f.get("value") for f in p.get("fields") or [] if isinstance(f, dict)}
    now = {k: (detail.get(label) if label else p.get(k)) for k, label in SUGGEST_FIELDS}
    data = {"id": p["id"], "name": p.get("name") or "", **{k: "" if v is None else str(v) for k, v in now.items()},
            "stages": [[k, v] for k, v in branding.STAGE_LABEL.items()]}
    icon = ('<svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" '
            'stroke-width="1.6" stroke-linejoin="round">{}</svg>')
    return ('<button type="button" class="sbtn" data-suggest-photo hidden>'
            + icon.format('<path d="M3 7h3.2l1.4-2h4.8l1.4 2H17v9H3z"/><circle cx="10" cy="11.3" r="2.7"/>') + 'Add a photo</button>'
            f'<button type="button" class="sbtn" data-suggest=\'{e(json.dumps(data, separators=(",", ":")))}\' hidden>'
            + icon.format('<path d="M4 16l.8-3.6L13 4.2 15.8 7l-8.2 8.2z"/><path d="M11.4 5.8l2.8 2.8"/>') + 'Suggest an edit</button>')


CHECK_NEXT, CHECK_MILES = 8, 2       # building sites offered after an answer, and how far off


def quick_checks(p, today=""):
    """The questions a project page asks readers (issue 452), only about what
    we don't know: what's on the site now, and how many stories."""
    asks, status = [], p.get("status")
    part = F.homes_done(p)
    if status in ("Approved", "Under Construction") or F.quiet_months(p, today):
        if part:
            asks.append({"k": "seen", "part": 1, "q": "What’s happening with the rest of it?",
                         "why": f"City records show {part[0]}{part[1]}."})
        else:
            asks.append({"k": "seen", "q": "What’s on the site right now?",
                         "why": "City records tell us about permits, not what you’d see from the sidewalk."})
    known = p.get("stories") or any(f.get("label") == "Stories" and f.get("value") for f in p.get("fields") or [])
    if status in ("Under Construction", "Complete") and not known and p.get("projectType") != "Short plat":
        asks.append({"k": "floors", "q": "How many stories is it?",
                     "why": "Count the ground floor. If there’s more than one building, count the tallest."})
    return asks


def checks_box(p, ctx):
    """The "Can you help?" card (issue 452), drawn by suggest.js once it can
    send an answer. It carries the neighborhood's building sites, for the
    progress shown at the end, and the nearest ones to check next."""
    asks = quick_checks(p, ctx.get("today", ""))
    if not asks:
        return ""
    sites = [q for q in ctx.get("projects") or [] if q.get("status") == "Under Construction"]
    data = {"asks": asks}
    hood = p.get("neighborhoodCouncil")
    mine = [q["id"] for q in sites if hood and q.get("neighborhoodCouncil") == hood]
    if p["id"] in mine and len(mine) > 1:
        data["hood"] = {"name": hood, "ids": mine}
    data["next"] = [[q["id"], q.get("name") or "", " · ".join(v for v in (
                         f"{F.comma(units_of(q))} {'home' if units_of(q) == 1 else 'homes'}" if units_of(q) else "",
                         f"{'<0.1' if d < 0.1 else F.js_fixed(d, 1)} mi away") if v)]
                    for d, q in nearest(p, sites, CHECK_NEXT) if d <= CHECK_MILES]
    return f'<aside class="qc" data-checks=\'{e(json.dumps(data, ensure_ascii=False, separators=(",", ":")))}\' aria-label="Questions for readers" hidden></aside>'


def reader_photos(p):
    """Photos from readers (issue 269), newest first, under the main picture.
    Only published ones reach projects.json; nothing renders without one."""
    photos = [x for x in p.get("readerPhotos") or [] if isinstance(x, dict) and MEDIA_PHOTO.match(x.get("url") or "")]
    if not photos:
        return ""
    items = []
    for x in sorted(photos, key=lambda x: x.get("date") or "", reverse=True):
        stem = MEDIA_PHOTO.match(x["url"]).group(1)
        when = F.ap_date(x["date"]) if x.get("date") else ""
        line = " · ".join(v for v in (e(when), f"Photo: {e(x.get('credit') or 'a reader')}") if v)
        items.append(f'<li><a href="{e(x["url"])}"><img src="{e(stem)}-w480.webp" '
                     f'srcset="{e(stem)}-w480.webp 480w, {e(stem)}-w960.webp 960w" sizes="(max-width: 600px) 50vw, 240px" '
                     f'alt="Photo of {e(p.get("name") or "the project")} from a reader" loading="lazy"></a>'
                     f'<span>{line}</span></li>')
    return ('<section class="rphotos" aria-labelledby="rphotos-h">'
            f'<h2 class="rphotos__hed" id="rphotos-h">Photos from readers <b class="num">{len(items)}</b></h2>'
            f'<ul>{"".join(items)}</ul>'
            '<button type="button" class="rphotos__add" data-suggest-photo hidden>+ Add a photo</button></section>')


# ---------------------------------------------------------------------------
# Small drawn maps: the no-JavaScript picture, which page.js swaps for a live map
# ---------------------------------------------------------------------------

def miles(a, b):
    dy = (a["lat"] - b["lat"]) * 69.055
    dx = (a["lng"] - b["lng"]) * 69.055 * math.cos(math.radians((a["lat"] + b["lat"]) / 2))
    return math.hypot(dx, dy)


def placed(p):
    return F.is_num(p.get("lat")) and F.is_num(p.get("lng"))


def rings_of(geom):
    if not geom:
        return []
    if geom["type"] == "Polygon":
        return geom["coordinates"]
    if geom["type"] == "MultiPolygon":
        return [r for poly in geom["coordinates"] for r in poly]
    return []


def svg_map(points, label, outline=None, w=340, h=300, sized=False, ring=None):
    """points: [{lng, lat, s (stage index), n (number or None), u (homes)}]."""
    xs = [pt["lng"] for pt in points] + [c[0] for r in rings_of(outline) for c in r]
    ys = [pt["lat"] for pt in points] + [c[1] for r in rings_of(outline) for c in r]
    if not xs:
        return ""
    k = math.cos(math.radians(sum(ys) / len(ys)))
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    span = max((x1 - x0) * k, y1 - y0, 0.004)
    pad = 22
    scale = min((w - 2 * pad) / max((x1 - x0) * k, span * 0.2), (h - 2 * pad) / max(y1 - y0, span * 0.2))
    ox = (w - (x1 - x0) * k * scale) / 2
    oy = (h - (y1 - y0) * scale) / 2
    X = lambda lng: round(ox + (lng - x0) * k * scale, 1)
    Y = lambda lat: round(oy + (y1 - lat) * scale, 1)
    out = [f'<svg class="smap__svg" role="img" aria-label="{e(label)}" viewBox="0 0 {w} {h}">']
    for r in rings_of(outline):
        d = "M" + " L".join(f"{X(c[0])} {Y(c[1])}" for c in r) + " Z"
        out.append(f'<path d="{d}" class="smap__area"/>')
    if ring:
        out.append(f'<circle cx="{X(ring["lng"])}" cy="{Y(ring["lat"])}" r="15" class="smap__ring"/>')
    for pt in sorted(points, key=lambda q: -(q.get("u") or 0)):
        r = (6 + min(10, math.sqrt(pt.get("u") or 1))) if sized else 9
        out.append(f'<circle cx="{X(pt["lng"])}" cy="{Y(pt["lat"])}" r="{r:.1f}" class="smap__dot" style="fill:{pt["c"]}"/>')   # the project's own color: stalled kinds differ (issue 194)
        if pt.get("n"):
            out.append(f'<text x="{X(pt["lng"])}" y="{Y(pt["lat"]) + 3.5}" class="smap__num">{pt["n"]}</text>')
    out.append("</svg>")
    return "".join(out)


def dot(p, n=None):
    return {"id": p["id"], "name": p.get("name") or "", "lng": round(p["lng"], 6), "lat": round(p["lat"], 6),
            "s": F.stage_index(p.get("status")), "c": F.project_css(p), "u": units_of(p), **({"n": n} if n else {})}


def round_geom(geom):
    def r(c):
        return [round(c[0], 5), round(c[1], 5)]
    if geom["type"] == "Polygon":
        return {"type": "Polygon", "coordinates": [[r(c) for c in ring] for ring in geom["coordinates"]]}
    return {"type": "MultiPolygon", "coordinates": [[[r(c) for c in ring] for ring in poly] for poly in geom["coordinates"]]}


# ---------------------------------------------------------------------------
# A project's page
# ---------------------------------------------------------------------------

# Photos at the right size (issue 234): the same markup as Share.photo in
# share.js. Uploaded photos have -w480/-w960/-w1600 WebP copies and a 32px one
# shown, softened, while the photo loads; the server stands the original in
# for any copy not made yet.
MEDIA_PHOTO = re.compile(r"^(.*/media/[A-Za-z0-9._-]+/[0-9TZ]{16}-[0-9a-f]{8})\.(jpg|png|webp)$")


def photo_img(url, alt, sizes="(max-width: 860px) 100vw, 760px"):
    # Eager: on its own page the photo is the first thing a reader sees.
    m = MEDIA_PHOTO.match(url or "")
    if not m:
        return f'<img src="{e(url)}" alt="{e(alt)}" fetchpriority="high">'
    stem = m.group(1)
    srcset = ", ".join(f"{stem}-w{w}.webp {w}w" for w in (480, 960, 1600))
    return (f'<img class="photo" src="{e(url)}" srcset="{e(srcset)}" sizes="{e(sizes)}" alt="{e(alt)}" fetchpriority="high"'
            f' style="background-image:url(&#39;{e(stem)}-w32.webp&#39;)" onload="this.classList.add(&#39;is-in&#39;)">')


def picture(p, street_key):
    """The picture box: the project's image first when it has one, else the
    satellite view; Street View only on a tap. Without JavaScript only the
    image shows (the satellite view and Street View need the script)."""
    views = (["image"] if p.get("imageUrl") else []) + (["satellite"] if placed(p) else [])
    if street_key and p.get("svPano") and views:
        views.append("street")
    if not views:
        return ""
    label = {"image": "Photo", "satellite": "Satellite", "street": "Street View"}
    first = views[0]
    tabs = "".join(f'<button type="button" role="tab" id="pview-tab-{v}" data-view="{v}" aria-controls="pview-frame" '
                   f'aria-selected="{"true" if v == first else "false"}" tabindex="{0 if v == first else -1}">{label[v]}</button>'
                   for v in views)
    m = re.match(r"^(\d{4})-(\d{2})", p.get("svDate") or "")
    attrs = {
        "data-lat": p.get("lat"), "data-lng": p.get("lng"), "data-name": p.get("name"),
        "data-stage": F.stage_index(p.get("status")),
        **({"data-sv-key": street_key, "data-sv-pano": p["svPano"], "data-sv-heading": p.get("svHeading") or 0,
            "data-sv-when": f", {F.MONTHS[int(m.group(2)) - 1]} {m.group(1)}" if m else ""} if "street" in views else {}),
        **({"data-image": p["imageUrl"], "data-credit": p.get("imageCredit") or ""} if "image" in views else {}),
    }
    attr = " ".join(f'{k}="{e(v)}"' for k, v in attrs.items())
    if first == "image":
        frame = photo_img(p["imageUrl"], f"Rendering of {p.get('name') or ''}")
        caption = f"Image: {e(p['imageCredit'])}" if p.get("imageCredit") else ""
    else:
        frame, caption = "", f"Satellite view of the site; the ring marks the map point. {F.SATELLITE_CREDIT}"
    return (f'<figure class="pfig pview spview" data-view="{first}" {attr}{"" if first == "image" else " hidden"}>'
            f'<div class="pview__tabs" role="tablist" aria-label="Picture"{" hidden" if len(views) > 1 else " hidden data-single"}>{tabs}</div>'
            f'<div class="pview__frame" id="pview-frame" role="tabpanel" aria-labelledby="pview-tab-{first}">{frame}</div>'
            f'<figcaption>{caption}</figcaption></figure>')


# ---------------------------------------------------------------------------
# Facts that need every project (issue 164, phase 3): pace against similar
# projects, rank by homes, the neighborhood's pipeline, and what changed.
# app.js works out the same rank for the map's panel (projectRank).
# ---------------------------------------------------------------------------

PACE_GROUP = {"Apartments": "larger", "Senior & group living": "larger", "Conversion or addition": "larger",
              "Short plat": "plats"}
PACE_WORDS = {"larger": "apartment buildings and other larger projects", "middle": "middle-housing projects",
              "plats": "short plats"}
PACE_SINCE = "2022-01-01"
PACE_MIN = 10


def pace_group(p):
    return PACE_GROUP.get(p.get("buildingType"), "middle")


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2) if n else None


def pace_tables(projects):
    """{(group, "Approved" | "Under Construction"): [(id, months)]}: months
    from the first permit filed to approval, or to the start of construction,
    for projects first filed since 2022."""
    out = {}
    for p in projects:
        filed, since, st = F.first_filed(p), p.get("statusUpdated") or "", p.get("status")
        if st not in ("Approved", "Under Construction") or not filed or filed < PACE_SINCE or not since or since < filed:
            continue
        out.setdefault((pace_group(p), st), []).append((p["id"], F.months_between(filed, since)))
    return out


def pace_line(p, tables, today):
    """The Progress summary, with the median for similar projects when there
    are at least PACE_MIN of them (the project itself left out)."""
    base = e(F.progress_summary(p, today))
    st = p.get("status")
    key = (pace_group(p), "Approved" if st == "Applied" else st)
    if not base or st not in ("Applied", "Approved", "Under Construction"):
        return base
    others = [m for i, m in tables.get(key, []) if i != p.get("id")]
    if len(others) < PACE_MIN:
        return base
    med = round(median(others))
    what = PACE_WORDS[key[0]]
    similar = F.gloss("pace", "similar projects")
    if st == "Applied":
        return f"{base} {F.gloss('pace', 'Similar projects')} ({what}) were approved a median of {F.span_words(med)} after their first permit."
    mine = F.months_between(F.first_filed(p), p["statusUpdated"])
    if abs(mine - med) <= 1:
        compare = f"about the same as the median for {similar} ({what})"
    else:
        compare = f"{'faster' if mine < med else 'slower'} than the median of {F.span_words(med)} for {similar} ({what})"
    return f"{base[:-1]}, {compare}." if base.endswith(".") else base


ordinal = F.ordinal


def rank_of(p, projects):
    """("3rd", tied, of, where) or None: rank by homes among projects in the
    pipeline (applied, approved, under construction). Top 10 citywide, else
    top 3 in its neighborhood (with at least 3 there)."""
    if p.get("status") not in PIPELINE or units_of(p) <= 0:
        return None
    pool = [q for q in projects if q.get("status") in PIPELINE and units_of(q) > 0]
    more = sum(1 for q in pool if units_of(q) > units_of(p))
    tied = sum(1 for q in pool if units_of(q) == units_of(p)) > 1
    if more < 10:
        return (more + 1, tied, len(pool), None)
    hood = p.get("neighborhoodCouncil")
    local = [q for q in pool if hood and q.get("neighborhoodCouncil") == hood]
    if len(local) >= 3:
        more = sum(1 for q in local if units_of(q) > units_of(p))
        if more < 3:
            return (more + 1, sum(1 for q in local if units_of(q) == units_of(p)) > 1, len(local), hood)
    return None


def rank_line(r):
    n, tied, of, hood = r
    size = "largest" if n == 1 else f"{ordinal(n)}-largest"
    lead = f"{'Tied for the' if tied else 'The'} {F.gloss('pipeline-rank', size)}"
    where = f"of {of} projects in {hood}’s pipeline" if hood else f"of {of} projects in Spokane’s pipeline"
    return f"{lead} {e(where)}, by homes."


def hood_line(name, items, bucket, links):
    """'Hillyard has 14 housing projects with 1,120 homes, 300 of them under
    construction.' and a bar of homes by stage: the neighborhood page's numbers."""
    homes, _, _, by = area_homes(items, bucket)
    if not homes:
        return ""
    building = by.get("Under Construction", 0)
    text = (f"{links.hood(name)} has {plural(len(items), 'housing project', 'housing projects')} with "
            f"{F.comma(homes)} {'home' if homes == 1 else 'homes'}"
            + (f", {F.comma(building)} of them under construction" if building else "") + ".")
    return (text, spine(by, items, f"Homes in {name} by stage"))


def insights(projects, hoods, tot_hoods, links, today, root):
    tables = pace_tables(projects)
    log = changes.load(os.path.join(root, changes.PATH))
    hood_bits = {n: hood_line(n, items, tot_hoods.get(n), links) for n, items in hoods.items()}
    out = {}
    for p in projects:
        r = rank_of(p, projects)
        out[p["id"]] = {
            "rank": rank_line(r) if r else "",
            "rankKey": r,
            "pace": pace_line(p, tables, today),
            "hood": hood_bits.get(p.get("neighborhoodCouncil")) or "",
            "changes": changes.lines_for(log, p["id"], p),
            "since": log.get("since") or "",
        }
    return out


def project_main(p, ctx):
    """(kicker html, main html)."""
    links = ctx["links"]
    lead, sections, foot = F.body(p, links, ctx.get("meta"), "", ctx.get("today", ""), ctx.get("insights", {}).get(p["id"]))
    where = [e(p["address"])] if p.get("address") else []
    if p.get("neighborhoodCouncil"):
        where.append(links.hood(p["neighborhoodCouncil"]))
    elif p.get("neighborhood"):
        where.append(e(p["neighborhood"]))
    if p.get("councilDistrict"):
        where.append(links.district(p["councilDistrict"]).replace(">District ", ">Council District "))
    # The top (issue 231): where, stage, the picture, the numbers, tags and
    # the description, in the map panel's order. No standfirst (the numbers and
    # stage line say it) and no outside map links (the picture box has both).
    return lead["kicker"], "".join([
        f'<p class="spage__where">{" · ".join(where)}</p>' if where else "",
        lead["track"],
        buttons(f"/?p={p['id']}", p.get("name") or "", save=save_button(p)),
        checks_box(p, ctx),
        picture(p, ctx.get("street_key")),
        f'<div class="sacts">{suggest_button(p)}</div>',
        reader_photos(p),
        lead["numbers"], lead["incentives"], lead["description"], lead["doc"],
        sections, foot,
    ])


def project_full(p, ctx):
    """The full record for the map's panel (issue 164, phase 2): written to
    /p/<id>/full.html and loaded when a reader taps Full details. The panel
    already shows the name, stage, picture, key numbers and incentive tags, so
    this starts at the description. The same F.body() as the page: one renderer."""
    lead, sections, foot = F.body(p, ctx["links"], ctx.get("meta"), "", ctx.get("today", ""), ctx.get("insights", {}).get(p["id"]))
    return "".join([
        '<div class="pfull__body">',
        lead["description"], lead["doc"],
        sections, foot, "</div>\n",
    ])


def nearest(p, others, n=5):
    if not placed(p):
        return []
    near = sorted(((miles(p, q), q) for q in others if q is not p and placed(q) and q.get("id") != p.get("id")),
                  key=lambda pair: (pair[0], pair[1].get("id") or ""))
    return near[:n]


def project_aside(p, near):
    if not placed(p):
        return "", None
    pts = [dict(dot(q, i + 1)) for i, (_, q) in enumerate(near)]
    me = dot(p)
    label = (f"Map: {p.get('name')}, ringed, and the {len(near)} nearest projects, numbered as in the list below."
             if near else f"Map: {p.get('name')}, ringed.")
    svg = svg_map(pts + [me], label, ring=me)
    items = "".join(
        f'<li><span class="near__n" style="--stage:{F.project_css(q)}" aria-hidden="true">{i + 1}</span>'
        f'<span class="near__what"><a href="/p/{e(q["id"])}/">{e(q.get("name"))}</a>'
        f'<small>{f"<b class=\"num\">{F.comma(units_of(q))}</b> {"home" if units_of(q) == 1 else "homes"} · " if units_of(q) else ""}{e(branding.project_stage_label(q))}</small></span>'
        f'<span class="near__mi">{"<0.1" if d < 0.1 else F.js_fixed(d, 1)} mi</span></li>'
        for i, (d, q) in enumerate(near))
    aside = (f'<div class="sbox"><h2 class="sbox__hed">Where it is</h2>'
             f'<div class="smap" data-map="near">{svg}</div>'
             + (f'<h3 class="sbox__sub">Nearest projects</h3><ol class="near">{items}</ol>' if near else "")
             + f'<a class="sbox__more" href="/?p={e(p["id"])}">See everything around it on the map →</a></div>')
    data = {"kind": "near", "me": me, "dots": pts}
    return aside, data


def project_page(p, ctx):
    near = nearest(p, ctx["projects"])
    aside, data = project_aside(p, near)
    links = ctx["links"]
    crumbs = [(SITE_NAME, "/")]
    if p.get("neighborhoodCouncil") and slug(p["neighborhoodCouncil"]) in links.hoods:
        crumbs.append((p["neighborhoodCouncil"], f"/n/{slug(p['neighborhoodCouncil'])}/"))
    else:
        crumbs.append(("All projects", "/projects/"))
    name = p.get("name") or "Housing project"
    crumbs.append((name, None))
    place = p.get("neighborhoodCouncil") or p.get("neighborhood")
    title = f"{name}, {place}" if place and place not in name and len(f"{name}, {place}") <= 60 else name
    kicker, main = project_main(p, ctx)
    return page(origin=ctx["origin"], path=f"/p/{p['id']}/", title=title, og_title=name,
                description=project_description(p), heading=name, kicker=kicker,
                main=main, aside=aside, crumbs=crumbs, card=project_card(p, ctx["root"]), data=data,
                ld=[place_ld(p, f"{ctx['origin']}/p/{p['id']}/")])


# ---------------------------------------------------------------------------
# Neighborhood, district and developer pages
# ---------------------------------------------------------------------------

# The stage bar, drawn exactly as the home page's (app.js drawSpine, issue
# 194): three groups — under exploration, in the pipeline, built — with
# stalled projects at the end of the group they stalled from, in their own
# color, and a key that names both kinds of stalled.
SPINE_GROUPS = [(branding.STAGE_LABEL["Pre-Application"], ["Pre-Application"], "Pre-Application"),
                ("In the pipeline", ["Applied", "Approved", "Under Construction"], "Applied"),
                ("Built", ["Complete"], None)]
STALLED_CSS = {k["from"]: k["css"] for k in branding.STALLED}
STALLED_KEY = {k["from"]: k["label"] for k in branding.STALLED}


def stalled_from(p):
    return "Pre-Application" if p.get("stalledFrom") == "Pre-Application" else "Applied"


def stalled_split(by_stage, items):
    """Stalled homes by where they stalled. The total stays the bucket's (so it
    matches the header numbers); the exploring share comes from the projects."""
    explore = sum(units_of(p) for p in items if p.get("status") == "Stalled" and stalled_from(p) == "Pre-Application")
    total = by_stage.get("Stalled", 0)
    explore = min(explore, total)
    return {"Pre-Application": explore, "Applied": total - explore}


def spine(by_stage, items, label):
    stalled = stalled_split(by_stage, items)
    if not sum(by_stage.values()):
        return ""
    seg = lambda n, css, what: (f'<div class="spine__seg" style="flex-grow:{n};background:{css}" title="{F.comma(n)} homes: {e(what)}"></div>'
                                if n > 0 else "")
    groups, words = [], []
    for head, stages, frm in SPINE_GROUPS:
        st = stalled.get(frm, 0) if frm else 0
        total = sum(by_stage.get(s, 0) for s in stages) + st
        if not total:
            continue
        segs = "".join(seg(by_stage.get(s, 0), f"var(--stage-{F.stage_index(s)})", STAGE_HEAD[s].lower()) for s in stages)
        segs += seg(st, STALLED_CSS.get(frm, ""), STALLED_KEY.get(frm, "stalled").lower())
        groups.append(f'<div class="spine__grp" style="flex-grow:{total}"><span class="spine__lbl">{e(head)}</span>'
                      f'<div class="spine__bar">{segs}</div>'
                      f'<span class="spine__stall">{f"{F.comma(st)} stalled" if st else ""}</span></div>')
    rows = [(f"var(--stage-{F.stage_index(s)})", STAGE_HEAD[s], by_stage.get(s, 0)) for s in F.STAGE_NAMES if s != "Stalled"]
    rows += [(STALLED_CSS[k], STALLED_KEY[k], stalled[k]) for k in ("Pre-Application", "Applied")]
    words = ", ".join(f"{F.comma(n)} {l.lower()}" for _c, l, n in rows if n)
    key = "".join(f'<li><i style="background:{c}" aria-hidden="true"></i>{e(l)} <b class="num">{F.comma(n)}</b></li>' for c, l, n in rows if n)
    return (f'<div class="spine spine--page" role="img" aria-label="{e(label)}: {e(words)}.">{"".join(groups)}</div>'
            f'<ul class="spine__key spine__key--page">{key}</ul>')


def stage_bar(by_stage, items, label_noun="homes"):
    head = label_noun[:1].upper() + label_noun[1:] + " by stage"
    bar = spine(by_stage, items, head)
    return f'<h2 class="sbar__hed">{e(head)}</h2>{bar}' if bar else ""


def project_table(items, caption=""):
    groups = []
    for s in AREA_ORDER:
        frm = STALLED_GROUP.get(s)
        rows = sorted((p for p in items if ((p.get("status") == "Stalled" and stalled_from(p) == frm) if frm else p.get("status") == s)),
                      key=lambda p: (-units_of(p), p.get("name") or ""))
        if not rows:
            continue
        homes = sum(units_of(p) for p in rows)
        css = STALLED_CSS[frm] if frm else f"var(--stage-{F.stage_index(s)})"
        head = (f'<tr class="ptab__group"><th colspan="4" scope="colgroup"><i style="background:{css}" aria-hidden="true"></i>'
                f'{e(STAGE_HEAD[s])} <span>· {plural(len(rows), "project", "projects")}{", " + plural(homes, "home", "homes") if homes else ""}</span></th></tr>')
        body = "".join(
            f'<tr><th scope="row"><a href="/p/{e(p["id"])}/">{e(p.get("name"))}</a>'
            f'{f"<small>{e(p.get("address"))}</small>" if p.get("address") and p.get("address") != p.get("name") else ""}</th>'
            f'<td>{e(p.get("buildingType")) if p.get("buildingType") not in (None, "", F.UNKNOWN_TYPE) else "—"}</td>'
            f'<td class="ptab__n">{f"<b class=\"num\">{F.comma(units_of(p))}</b>" if units_of(p) else "—"}</td>'
            f'<td class="ptab__d">{e(ap_date(p.get("statusUpdated"))) if p.get("statusUpdated") else "—"}</td></tr>'
            for p in rows)
        groups.append(f"<tbody>{head}{body}</tbody>")
    if not groups:
        return ""
    return (f'<div class="tablewrap"><table class="ptab">{f"<caption>{caption}</caption>" if caption else ""}'
            '<thead><tr><th scope="col">Project</th><th scope="col">Type</th><th scope="col" class="ptab__n">Homes</th>'
            '<th scope="col" class="ptab__d">Stage since</th></tr></thead>' + "".join(groups) + "</table></div>")


def wrapped_hoods(root, today):
    """{neighborhood council: its Housing Wrapped page}, through wrapped.PROMO_END."""
    try:
        if not today or today > wrapped.PROMO_END:
            return {}
        data = json.load(open(os.path.join(root, wrapped.OUT), encoding="utf-8"))
        return {h["name"]: f"/wrapped/{h['key']}/" for h in data.get("hoods") or []}
    except (OSError, ValueError, KeyError):
        return {}


def wrapped_button(name, href, year):
    return (f'<a class="wpromo-hood theme-light" href="{e(href)}"><span class="wpromo-hood__ring"><span>{year}</span></span>'
            f'<span class="wpromo-hood__t"><strong>See {e(name)}’s {year} Wrapped</strong>'
            '<small>Its year in housing, as a card to share</small></span></a>')


def area_page(ctx, *, kind, key, name, items, bucket, path, map_href, kicker, crumbs, outline=None, aside="", extra_line=""):
    homes, houses, adus, by_stage = area_homes(items, bucket)
    building_homes = by_stage.get("Under Construction", 0)
    dek = f"{plural(len(items), 'housing project', 'housing projects')}"
    if homes:
        dek += f" with {F.comma(homes)} homes"
        if building_homes:
            dek += f", {F.comma(building_homes)} of them under construction"
    dek += "."
    extra = " and ".join(x for x in [plural(houses, "new house", "new houses") if houses else "",
                                       plural(adus, "ADU", "ADUs") if adus else ""] if x)
    note = f'<p class="spage__note">The homes include {extra}, which have no pages of their own.</p>' if extra else ""
    nums = [(F.comma(len(items)), "project" if len(items) == 1 else "projects"),
            (F.comma(homes), "home" if homes == 1 else "homes")]
    if building_homes:
        nums.append((F.comma(building_homes), "homes under construction"))
    numbers = '<dl class="pstats">' + "".join(
        f'<div class="pstat"><dt>{e(l)}</dt><dd><b class="num">{e(n)}</b></dd></div>' for n, l in nums) + "</dl>"
    dots = [dot(p) for p in items if placed(p)]
    svg = svg_map(dots, f"Map of {name} with its {plural(len(dots), 'project', 'projects')} as dots, sized by homes and colored by stage.",
                  outline=outline, w=720, h=440, sized=True)
    figure = (f'<figure class="sfig"><div class="smap smap--wide" data-map="area">{svg}</div>'
              '<figcaption>Dots are sized by homes and colored by stage. Select one for its page.</figcaption></figure>') if svg else ""
    main = "".join([
        f'<p class="standfirst spage__dek">{e(dek)}</p>',
        f'<p class="spage__where">{extra_line}</p>' if extra_line else "",
        wrapped_button(name, ctx["wrapped"][name], wrapped.YEAR) if kind == "n" and name in ctx.get("wrapped", {}) else "",
        numbers, stage_bar(by_stage, items), note,
        buttons(map_href, f"{name}: housing projects", atlas=atlas_view(outline) if kind in ("n", "d") else ""),
        figure,
        f'<section class="psec" aria-labelledby="h-list"><h2 class="psec__hed" id="h-list">Every project</h2>{project_table(items)}</section>',
        '<footer class="pfoot"><p class="pfoot__fix">Missing a project? <a href="mailto:spokanerising@gmail.com">Tell us</a>.</p>'
        '<p>From the City of Spokane’s permit records, checked every morning, and Spokane in Progress’s hand-kept list.</p></footer>',
    ])
    data = {"kind": "area", "dots": dots, **({"outline": round_geom(outline)} if outline else {})}
    title = {"n": f"{name} housing projects", "d": f"City Council District {key} housing projects",
             "by": f"{name} projects in Spokane"}[kind]
    try:
        import cards
        card = area_card(ctx, path.strip("/"), cards.area_spec(kicker, name, items, homes, by_stage, outline))
    except Exception:
        card = None
    desc = area_description(name, items, bucket)
    if kind == "by":
        desc = desc.replace(f" in {name}", f" by {name}", 1)
    return page(origin=ctx["origin"], path=path, title=title, og_title=f"{name}: housing projects",
                description=desc, heading=name, kicker=kicker, main=main, aside=aside, crumbs=crumbs, data=data, card=card)


def side_list(title, rows, more=None):
    """rows: [(label, href, homes)]."""
    if not rows:
        return ""
    lis = "".join(f'<li><a href="{e(h)}">{e(l)}</a><span>'
                  + (f'<b class="num">{F.comma(n)}</b> {"home" if n == 1 else "homes"}' if n else "homes not yet known")
                  + "</span></li>" for l, h, n in rows)
    return (f'<div class="sbox"><h2 class="sbox__hed">{e(title)}</h2><ul class="slist">{lis}</ul>'
            + (f'<a class="sbox__more" href="{e(more[1])}">{e(more[0])} →</a>' if more else "") + "</div>")


# ---------------------------------------------------------------------------
# /projects/: everything on one page
# ---------------------------------------------------------------------------

def index_page(ctx, projects, hoods, districts, people, totals):
    city = (totals or {}).get("city")
    homes, houses, adus, by_stage = area_homes(projects, city)
    pipeline = sum(by_stage.get(s, 0) for s in PIPELINE)
    dek = (f"{plural(len(projects), 'housing project', 'housing projects')} with {F.comma(homes)} homes, "
           f"{F.comma(pipeline)} of them in the pipeline: applied for, approved or under construction.")
    area = lambda title, rows: (f'<section class="psec"><h2 class="psec__hed">{e(title)}</h2><ul class="scols">'
                                + "".join(f'<li><a href="{e(h)}">{e(l)}</a> <span>{plural(n, "project", "projects")}</span></li>' for l, h, n in rows)
                                + "</ul></section>") if rows else ""
    main = "".join([
        f'<p class="standfirst spage__dek">{e(dek)}</p>',
        stage_bar(by_stage, projects),
        f'<p class="spage__note">The homes include {plural(houses, "new house", "new houses")} and {plural(adus, "ADU", "ADUs")}, which have no pages of their own.</p>' if houses or adus else "",
        buttons("/", "Spokane in Progress: every housing project"),
        f'<section class="psec" aria-labelledby="h-list"><h2 class="psec__hed" id="h-list">Every project</h2>{project_table(projects)}</section>',
        area("By neighborhood council", [(n, f"/n/{slug(n)}/", len(v)) for n, v in sorted(hoods.items())]),
        area("By City Council district", [(f"District {d}", f"/d/{d}/", len(v)) for d, v in sorted(districts.items())]),
        area("By developer or architect", [(d["name"], f"/by/{s}/", len(d["projects"])) for s, d in sorted(people.items(), key=lambda kv: kv[1]["name"].lower())]),
    ])
    desc = (f"Every housing project of two or more homes tracked in Spokane, WA: {plural(len(projects), 'project', 'projects')} "
            f"and {F.comma(homes)} homes, by stage, neighborhood and builder.")
    return page(origin=ctx["origin"], path="/projects/", title="Every housing project in Spokane", description=desc,
                heading="Every housing project", kicker=SITE_NAME, main=main,
                crumbs=[(SITE_NAME, "/"), ("All projects", None)], current="/projects/")


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def project_card(p, root):
    """The project's own share card, if cards.py has drawn the current one."""
    try:
        import cards   # needs nothing beyond the standard library to import
    except Exception:
        return None
    if not os.path.exists(cards.card_path(p, root)):
        return None
    return {"path": f"/p/{p['id']}/{cards.card_name(p)}", "width": 1200, "height": 630,
            "alt": cards.card_alt(p), "type": "image/jpeg"}


def area_card(ctx, folder, spec):
    """Records what an area page's card draws (for cards.py) and returns the
    card once it's drawn."""
    try:
        import cards
    except Exception:
        return None
    ctx.setdefault("area_cards", {})[folder] = spec
    name = cards.area_card_name(spec)
    if not os.path.exists(os.path.join(ctx["root"], folder, name)):
        return None
    return {"path": f"/{folder}/{name}", "width": 1200, "height": 630, "alt": cards.area_card_alt(spec), "type": "image/jpeg"}


def write_if_changed(path, text):
    try:
        with open(path, encoding="utf-8") as handle:
            if handle.read() == text:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return True


def load_dates(root):
    """{page path: the date its facts last changed}."""
    try:
        return json.load(open(os.path.join(root, DATES_FILE), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def gone_page(origin, kind, name, heading, what):
    return page(origin=origin, path=f"/{kind}/{name}/", title=f"{heading} (no longer tracked)",
                description=f"This {what} is no longer on the Spokane in Progress map. It may have been finished, withdrawn or merged with another entry.",
                heading=heading, kicker=f"{SITE_NAME} · No longer tracked", gone=True,
                main=f'<p class="standfirst spage__dek">This {e(what)} is no longer on the Spokane in Progress map. It may have been finished, withdrawn or merged with another entry.</p>'
                     f'<div class="sbtns"><a class="sbtn sbtn--ink" href="/">Go to the map {ARROW}</a><a class="sbtn" href="/projects/">Every current project</a></div>',
                crumbs=[(SITE_NAME, "/"), ("All projects", "/projects/"), (heading, None)])


def read_redirects(root):
    """The moved-project rules pages.py wrote last time: {old id: new id}."""
    try:
        text = open(os.path.join(root, "_redirects"), encoding="utf-8").read()
    except OSError:
        return {}, ""
    before, _, ours = text.partition(REDIRECTS_START)
    moved = {}
    for line in ours.splitlines():
        m = re.match(r"^/p/([A-Za-z0-9._-]+)/\*\s+/p/([A-Za-z0-9._-]+)/\s+301$", line.strip())
        if m:
            moved[m.group(1)] = m.group(2)
    return moved, before.rstrip("\n")


def load_meta(root):
    try:
        return json.load(open(os.path.join(root, "layers", "meta.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_outlines(root):
    try:
        g = json.load(open(os.path.join(root, "boundaries.geojson"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {(f["properties"].get("kind"), str(f["properties"].get("name"))): f["geometry"] for f in g.get("features", [])}


def write_all(projects, root=".", origin=ORIGIN, totals=None, street_key=None, today=None):
    """Writes every page, /projects/, sitemap.xml and the moved-project rules
    in _redirects under root. Returns warnings."""
    origin = origin.rstrip("/")
    warnings, written, current = [], 0, {"p": set(), "n": set(), "d": set(), "by": set()}

    ids = [p.get("id") for p in projects]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        return [f"Pages not written: duplicate project ids {', '.join(dupes)}."]

    if street_key is None or totals is None or today is None:
        try:
            data = json.load(open(os.path.join(root, "projects.json"), encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        street_key = data.get("streetViewKey") if street_key is None else street_key
        totals = data.get("totals") if totals is None else totals
        today = (data.get("builtAt") or "")[:10] if today is None else today

    ok = [p for p in projects if SAFE_ID.match(p.get("id") or "")]
    for p in projects:
        if p not in ok:
            warnings.append(f'{p.get("name")}: id "{p.get("id")}" can\'t be a page address; it shares as a ?p= link.')

    hoods, districts = {}, {}
    for p in ok:
        if p.get("neighborhoodCouncil"):
            hoods.setdefault(p["neighborhoodCouncil"], []).append(p)
        if isinstance(p.get("councilDistrict"), int):
            districts.setdefault(p["councilDistrict"], []).append(p)
    people = {s: d for s, d in names.directory(ok).items() if len(d["projects"]) >= 2 and SAFE_ID.match(s)}
    who = {s: len(d["projects"]) for s, d in people.items()}
    links = F.Links(hoods=[slug(h) for h in hoods], districts=districts, who=who, slug=slug)
    ctx = {"origin": origin, "root": root, "links": links, "projects": ok, "meta": load_meta(root),
           "street_key": street_key, "today": today}
    outlines = load_outlines(root)
    ctx["insights"] = insights(ok, hoods, (totals or {}).get("hoods") or {}, links, today, root)
    ctx["wrapped"] = wrapped_hoods(root, today)

    dates = load_dates(root)
    stamp = today or __import__("datetime").date.today().isoformat()

    def put(path, text):
        """Writes a page, and dates it today if its facts changed."""
        url = "/" + os.path.relpath(path, root).replace(os.sep, "/")[:-len("index.html")]
        try:
            old = open(path, encoding="utf-8").read()
        except OSError:
            old = None
        if old is None or url not in dates or content_key(old) != content_key(text):
            dates[url] = stamp
        return write_if_changed(path, text)

    for p in ok:
        current["p"].add(p["id"])
        written += put(os.path.join(root, "p", p["id"], "index.html"), project_page(p, ctx))
        written += write_if_changed(os.path.join(root, "p", p["id"], "full.html"), project_full(p, ctx))

    tot_hoods = (totals or {}).get("hoods") or {}
    tot_districts = (totals or {}).get("districts") or {}
    district_of = {}
    for name, items in hoods.items():
        counts = {}
        for p in items:
            if isinstance(p.get("councilDistrict"), int):
                counts[p["councilDistrict"]] = counts.get(p["councilDistrict"], 0) + 1
        district_of[name] = max(counts, key=counts.get) if counts else None

    def hood_homes(n):
        return area_homes(hoods[n], tot_hoods.get(n))[0]

    city = (totals or {}).get("city")
    city_pipe = sum(v for s, v in area_homes(ok, city)[3].items() if s in PIPELINE)
    for name, items in hoods.items():
        s = slug(name)
        current["n"].add(s)
        dn = district_of[name]
        pipe = sum(v for st, v in area_homes(items, tot_hoods.get(name))[3].items() if st in PIPELINE)
        line = " · ".join(x for x in [
            f'In <a href="/d/{dn}/">Council District {dn}</a>' if dn in districts else "",
            f"{round(100 * pipe / city_pipe)}% of the homes in Spokane’s pipeline" if city_pipe and pipe else "",
        ] if x)
        others = sorted((n for n in hoods if n != name and district_of[n] == dn), key=lambda n: -hood_homes(n))
        aside = side_list(f"Elsewhere in District {dn}" if dn else "Other neighborhoods",
                          [(n, f"/n/{slug(n)}/", hood_homes(n)) for n in others],
                          (f"All of District {dn}", f"/d/{dn}/") if dn in districts else ("All projects", "/projects/"))
        crumbs = [(SITE_NAME, "/")] + ([(f"District {dn}", f"/d/{dn}/")] if dn in districts else [("All projects", "/projects/")]) + [(name, None)]
        written += put(os.path.join(root, "n", s, "index.html"), area_page(
            ctx, kind="n", key=s, name=name, items=items, bucket=tot_hoods.get(name), path=f"/n/{s}/",
            map_href=f"/?hood={s}", kicker="Neighborhood council", crumbs=crumbs,
            outline=outlines.get(("hood", name)), aside=aside, extra_line=line))

    for number, items in districts.items():
        current["d"].add(str(number))
        mine = sorted((n for n in hoods if district_of[n] == number), key=lambda n: -hood_homes(n))
        aside = side_list(f"Neighborhoods in District {number}", [(n, f"/n/{slug(n)}/", hood_homes(n)) for n in mine],
                          ("All projects", "/projects/"))
        written += put(os.path.join(root, "d", str(number), "index.html"), area_page(
            ctx, kind="d", key=number, name=f"City Council District {number}", items=items,
            bucket=tot_districts.get(str(number)), path=f"/d/{number}/", map_href=f"/?district={number}",
            kicker="City Council district", crumbs=[(SITE_NAME, "/"), ("All projects", "/projects/"), (f"District {number}", None)],
            outline=outlines.get(("district", str(number))), aside=aside))

    for s, d in people.items():
        current["by"].add(s)
        role = " and ".join(sorted(d["roles"], reverse=True)).lower()
        where = {}
        for p in d["projects"]:
            if p.get("neighborhoodCouncil"):
                where[p["neighborhoodCouncil"]] = where.get(p["neighborhoodCouncil"], 0) + units_of(p)
        aside = side_list("Where they build", [(n, f"/n/{slug(n)}/", h) for n, h in sorted(where.items(), key=lambda kv: -kv[1])],
                          ("All projects", "/projects/"))
        written += put(os.path.join(root, "by", s, "index.html"), area_page(
            ctx, kind="by", key=s, name=d["name"], items=d["projects"], bucket=None, path=f"/by/{s}/",
            map_href=f"/?who={s}", kicker=role[:1].upper() + role[1:],
            crumbs=[(SITE_NAME, "/"), ("All projects", "/projects/"), (d["name"], None)], aside=aside))

    written += put(os.path.join(root, "projects", "index.html"),
                     index_page(ctx, ok, hoods, districts, people, totals))

    # What each area card and the Stats card draw, for cards.py (issue #89).
    try:
        import cards
        ctx.setdefault("area_cards", {})[cards.STATS_DIR] = cards.stats_spec(projects, totals)
        try:                                                    # the Latest page's card (issue 242)
            feed = json.load(open(os.path.join(root, "data", "latest.json"), encoding="utf-8"))
            ctx["area_cards"][cards.LATEST_KEY] = cards.latest_spec(feed, projects)
        except (OSError, ValueError):
            pass
        write_if_changed(os.path.join(root, cards.AREA_CARDS),
                         json.dumps(ctx["area_cards"], sort_keys=True, separators=(",", ":")) + "\n")
    except Exception as err:
        warnings.append(f"Area cards not listed: {err}")

    # A project page whose id is gone, but whose permit is now part of another
    # project (an older permit joined it, or an anchor joined it to another):
    # a 301 to that project, and the old copy goes.
    by_permit = {}
    for p in ok:
        for n in p.get("permitNumbers") or []:
            by_permit.setdefault(str(n).upper(), p)

    # Pages whose id isn't a permit number (hand-curated project files moved
    # onto city records, issue 186): their permits, kept by the migration.
    try:
        retired = json.load(open(os.path.join(root, "data", "moved-pages.json"), encoding="utf-8"))
    except (OSError, ValueError):
        retired = {}

    # A contract project merged into another with Same as… (issue 201).
    aliases = anchors.contract_aliases(os.path.join(root, "data", "anchors"))
    by_id = {p["id"]: p for p in ok}

    def moved_to(name):
        if name in aliases:
            return anchors.find_alias(list(by_id.values()), aliases[name])
        if name in retired:
            return next((by_permit[n.upper()] for n in retired[name] if n.upper() in by_permit), None)
        permit = re.sub(r"^(city|monthly)-", "", name).upper()
        if len(permit) < 8:
            return None
        return by_permit.get(permit) or next((p for n, p in by_permit.items() if n.startswith(permit)), None)

    moved, before = read_redirects(root)
    moved = {old: new for old, new in moved.items() if old not in current["p"]}
    for old in list(moved):
        now = moved_to(old)
        if now:
            moved[old] = now["id"]
        elif moved[old] not in current["p"]:
            del moved[old]   # its new home left too; the old address 404s

    gone = 0
    for kind, what in (("p", "project"), ("n", "neighborhood"), ("d", "district"), ("by", "developer or architect")):
        folder = os.path.join(root, kind)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            index = os.path.join(folder, name, "index.html")
            if name in current[kind] or not os.path.isfile(index):
                continue
            # The panel's full details (issue 164) go with the project.
            if kind == "p" and os.path.isfile(os.path.join(folder, name, "full.html")):
                os.remove(os.path.join(folder, name, "full.html"))
                written += 1
            now = moved_to(name) if kind == "p" else None
            if now:
                moved[name] = now["id"]
                os.remove(index)
                written += 1
                continue
            with open(index, encoding="utf-8") as handle:
                old = handle.read()
            if GONE_MARK in old and "location.replace" not in old:
                continue
            m = re.search(r'<meta name="sip-heading" content="([^"]*)"', old) or re.search(r'<meta property="og:title" content="([^"]*)"', old)
            heading = re.sub(r" \(no longer tracked\)$", "", html.unescape(m.group(1))) if m else "This page"
            write_if_changed(index, gone_page(origin, kind, name, heading, what))
            gone += 1

    rules = "".join(f"/p/{old} /p/{new}/ 301\n/p/{old}/* /p/{new}/ 301\n" for old, new in sorted(moved.items()))
    text = (before + "\n\n" if before else "") + (REDIRECTS_START + "\n" + rules if rules else "")
    if text or os.path.exists(os.path.join(root, "_redirects")):
        write_if_changed(os.path.join(root, "_redirects"), text)

    # Cloudflare serves stats.html at /stats (and redirects the .html address
    # there), so the sitemap lists the address a page actually lives at.
    # <lastmod> is when a page's facts last changed. The home page, Stats and
    # the Glossary get theirs from prerender.py; About and Privacy go without.
    paths = ["/", "/latest", "/atlas", "/atlas-methods", "/wrapped", "/projects/", "/stats", "/charts/", "/about", "/corrections", "/use-the-data", "/glossary", "/privacy"]
    months = sorted(glob.glob(os.path.join(root, "month", "*", "index.html")))   # This month in housing (month.py)
    paths += (["/month/"] if months else []) + [f"/month/{os.path.basename(os.path.dirname(m))}/" for m in months]
    paths += [f"/{kind}/{name}/" for kind in ("p", "n", "d", "by") for name in sorted(current[kind])]
    dates = {k: v for k, v in dates.items() if k in paths}
    write_if_changed(os.path.join(root, DATES_FILE), json.dumps(dates, indent=0, sort_keys=True) + "\n")

    def entry(path):
        mod = f"<lastmod>{dates[path]}</lastmod>" if re.match(r"^\d{4}-\d{2}-\d{2}$", dates.get(path, "")) else ""
        return f"  <url><loc>{html.escape(origin + path)}</loc>{mod}</url>\n"
    write_if_changed(os.path.join(root, "sitemap.xml"),
                     '<?xml version="1.0" encoding="UTF-8"?>\n'
                     '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                     + "".join(entry(u) for u in paths)
                     + "</urlset>\n")
    total = sum(len(v) for v in current.values())
    print(f"Pages: {total} current ({len(current['p'])} projects, {len(current['n'])} neighborhoods, "
          f"{len(current['d'])} districts, {len(current['by'])} developers and architects), {written} changed, "
          f"{gone} marked no longer tracked, {len(moved)} moved.")
    return warnings


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--origin", default=ORIGIN, help="site address the pages link to")
    ap.add_argument("--root", default=".", help="folder to write into")
    args = ap.parse_args()
    with open(os.path.join(args.root, "projects.json"), encoding="utf-8") as handle:
        data = json.load(handle)
    for w in write_all(data["projects"], args.root, args.origin, data.get("totals"),
                       data.get("streetViewKey"), (data.get("builtAt") or "")[:10]):
        print("  -", w)
