"""The numbers and words on the home page, Stats and the Glossary, as plain
HTML for readers and crawlers that don't run JavaScript (issue #89, phases
2 and 3).

Those three pages draw everything with JavaScript, so without it they say
"Loading…". The build writes data/prerender.json: a block of HTML for each
spot marked in the page like this:

    <!--pre:stats-dek--><p class="article__dek" id="dek">Loading…</p><!--/pre:stats-dek-->

functions/_middleware.js swaps each marked spot for its block as Cloudflare
serves the page, so the HTML a crawler gets already says "At least 2,225
homes…". The page's scripts then redraw those spots exactly as before. If
the file is missing or a block is, the spot keeps what's between the
markers. The pages themselves stay hand-edited files.

The blocks:
  home-lede, home-stamp    the home page's headline sentence and homes total
  stats-dek, stats-asof,   Stats' opening sentence, date line, key numbers
  stats-stats
  stats-flow, stats-type,  tables of homes and projects by stage, building
  stats-hood               type, neighborhood council and council district,
                           in the chart spots the charts later fill
  glossary-jumps,          every Glossary term and definition
  glossary-list
  stats-card               Stats' share tags, pointing at its own card
                           (cards.py) once drawn, else the site card
  ld-dataset, ld-glossary  JSON-LD: the data as a schema.org Dataset (home
                           page and Stats; Google Dataset Search reads it)
                           and the Glossary as a DefinedTermSet

The same numbers as the scripts: the homes headline counts every new home
(the build's totals, issue 123); the tables count projects of two or more.

    python3 prerender.py      # from the current projects.json and glossary.json

Standard library only.
"""

import json
import os
import re

import project_facts as F

ORIGIN = os.environ.get("SITE_ORIGIN", "https://projects.spokanerising.com").rstrip("/")
OUT = os.path.join("data", "prerender.json")
DATES_FILE = os.path.join("data", "page-dates.json")
PIPELINE = ["Applied", "Approved", "Under Construction"]
STAGE_HEAD = F.STAGE_LABEL   # brand/brand.json, the same words as every page
CREDIT = "Spokane in Progress, projects.spokanerising.com, by Anthony Gill."
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
# Which blocks belong to which page, for the sitemap's dates. A date line
# alone doesn't make a page new.
PAGES = {"/": ["home-lede", "home-stamp"],
         "/stats": ["stats-dek", "stats-stats", "stats-flow", "stats-type", "stats-hood"],
         "/glossary": ["glossary-jumps", "glossary-list"],
         "/latest": ["latest-card"],
         "/wrapped": ["wrapped-card"]}
MARK = re.compile(r"<!--pre:([a-z-]+)-->(.*?)<!--/pre:\1-->", re.S)

e = F.e
comma = F.comma
plural = F.plural


def b(n):
    return f"<b>{comma(n)}</b>"


def in_stages(city, names, field="homes"):
    return sum((city.get(s) or {}).get(field, 0) for s in names)


def units(p):
    return p["units"] if isinstance(p.get("units"), int) and p["units"] > 0 else 0


def table(caption, head, rows, note=""):
    """A plain table in a chart spot. rows: [(label, n, n, ...)]; a label
    starting with "## " is a group heading."""
    body = []
    for r in rows:
        if str(r[0]).startswith("## "):
            body.append(f'<tr><th scope="rowgroup" colspan="{len(head)}">{e(r[0][3:])}</th></tr>')
        else:
            body.append(f'<tr><th scope="row">{e(r[0])}</th>'
                        + "".join(f"<td>{comma(n) if n else '–'}</td>" for n in r[1:]) + "</tr>")
    return (f'<figcaption class="chart__title">{e(caption)}</figcaption><table class="table">'
            f'<thead><tr>{"".join(f"<th scope=\"col\">{e(h)}</th>" for h in head)}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table>'
            + (f'<p class="source">Note: {e(note)}</p>' if note else ""))


def figure(chart_id, inner):
    """A table in a chart's spot. Hidden when JavaScript runs (styles.css,
    stats.html's <noscript>), so readers don't see it jump to a chart; the
    chart replaces it anyway."""
    return f'<figure class="chart" id="chart-{chart_id}"><div class="chart__pre">{inner}</div></figure>'


def ld(thing):
    return f'<script type="application/ld+json">{json.dumps(thing, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")}</script>'


def dataset(projects, built):
    """The data as a schema.org Dataset, as About and Stats describe it."""
    return {
        "@context": "https://schema.org", "@type": "Dataset",
        "name": "Spokane in Progress: housing projects in Spokane, Washington",
        "description": ("Every housing project of two or more homes in Spokane, Washington, from the first "
                        "pre-development meeting with the city through completion: stage, building type, homes, "
                        "address, map point, neighborhood council, council district and permit numbers. Updated "
                        "every morning from the City of Spokane's permit records, plus a hand-kept list."),
        "url": f"{ORIGIN}/stats",
        "sameAs": f"{ORIGIN}/",
        "keywords": ["housing", "permits", "Spokane", "middle housing", "apartments", "housing pipeline"],
        "license": LICENSE,
        "isAccessibleForFree": True,
        "creator": {"@type": "Person", "name": "Anthony Gill", "url": "https://spokanerising.com"},
        "creditText": CREDIT,
        "spatialCoverage": {"@type": "Place", "name": "Spokane, Washington",
                            "geo": {"@type": "GeoShape", "box": "47.58 -117.53 47.76 -117.30"}},
        "temporalCoverage": f"2022-01-01/{built[:10]}" if built else "2022-01-01/..",
        "dateModified": built,
        "variableMeasured": ["stage", "building type", "homes", "neighborhood council", "council district"],
        "distribution": [
            {"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": f"{ORIGIN}/projects.csv"},
            {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": f"{ORIGIN}/projects.json"},
        ],
    }


def glossary_blocks(gloss):
    groups = gloss.get("groups") or []
    jumps = "".join(f'<li><a href="#{e(g["id"])}">{e(g["title"])}</a> <span>{len(g["terms"])}</span></li>' for g in groups)

    def entry(t):
        out = f'<p class="gentry__lede">{e(t.get("definition", ""))}</p>'
        tb = t.get("table") or {}
        if tb.get("head") and tb.get("rows"):
            out += ('<table class="gentry__table"><thead><tr>' + "".join(f'<th scope="col">{e(h)}</th>' for h in tb["head"])
                    + "</tr></thead><tbody>" + "".join(
                        "<tr>" + "".join(f'<th scope="row">{e(c)}</th>' if i == 0 else f"<td>{e(c)}</td>" for i, c in enumerate(r)) + "</tr>"
                        for r in tb["rows"]) + "</tbody></table>")
        if t.get("points"):
            out += '<ul class="gentry__points">' + "".join(f"<li>{e(x)}</li>" for x in t["points"]) + "</ul>"
        return out

    body = "".join(
        f'<section class="section" aria-labelledby="{e(g["id"])}"><h2 class="section__hed" id="{e(g["id"])}">'
        f'<span class="section__num" aria-hidden="true">{i}</span>{e(g["title"])}</h2>'
        f'<dl class="deflist deflist--gloss">'
        + "".join(f'<dt id="g-{e(t["id"])}">{e(t["term"])}</dt><dd>{entry(t)}</dd>' for t in g["terms"])
        + "</dl></section>" for i, g in enumerate(groups, 1))
    terms = {"@context": "https://schema.org", "@type": "DefinedTermSet", "name": "Spokane in Progress glossary",
             "url": f"{ORIGIN}/glossary", "hasDefinedTerm": [
                 {"@type": "DefinedTerm", "name": t["term"], "description": t.get("definition", ""),
                  "url": f"{ORIGIN}/glossary#g-{t['id']}", "inDefinedTermSet": f"{ORIGIN}/glossary"}
                 for g in groups for t in g["terms"]]}
    return {"glossary-jumps": f'<ul id="glossary-jumps">{jumps}</ul>',
            "glossary-list": f'<div id="glossary">{body}</div>',
            "ld-glossary": ld(terms)}


SITE_CARD = {"path": "/og-card.png", "type": "image/png",
             "alt": "Spokane in Progress: a map of Spokane with every tracked housing project as a dot, colored by stage."}


def latest_card(projects, root):
    """The Latest page's share tags: its own card once cards.py has drawn it."""
    card = SITE_CARD
    try:
        import cards
        feed = json.load(open(os.path.join(root, "data", "latest.json"), encoding="utf-8"))
        spec = cards.latest_spec(feed, projects)
        name = cards.latest_card_name(spec)
        if os.path.exists(os.path.join(root, cards.STATS_DIR, name)):
            card = {"path": f"/{cards.STATS_DIR}/{name}", "type": "image/jpeg", "alt": cards.area_card_alt(spec)}
    except Exception:
        pass
    return share_tags(card)


def share_tags(card):
    url = ORIGIN + card["path"]
    return (f'<meta property="og:image" content="{e(url)}">\n<meta property="og:image:type" content="{card["type"]}">\n'
            '<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n'
            f'<meta property="og:image:alt" content="{e(card["alt"])}">\n<meta name="twitter:card" content="summary_large_image">\n'
            f'<meta name="twitter:image" content="{e(url)}">')


def stats_card(projects, totals, root):
    """Stats' share tags: its own card once cards.py has drawn today's."""
    card = SITE_CARD
    try:
        import cards
        spec = cards.stats_spec(projects, totals)
        name = cards.stats_card_name(spec)
        if os.path.exists(os.path.join(root, cards.STATS_DIR, name)):
            card = {"path": f"/{cards.STATS_DIR}/{name}", "type": "image/jpeg", "alt": cards.area_card_alt(spec)}
    except Exception:
        pass
    url = ORIGIN + card["path"]
    return (f'<meta property="og:image" content="{e(url)}">\n<meta property="og:image:type" content="{card["type"]}">\n'
            '<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">\n'
            f'<meta property="og:image:alt" content="{e(card["alt"])}">\n<meta name="twitter:card" content="summary_large_image">\n'
            f'<meta name="twitter:image" content="{e(url)}">')


def blocks(data, gloss, root="."):
    projects = data.get("projects") or []
    built = data.get("builtAt") or ""
    totals = data.get("totals") or {}
    city = totals.get("city") or {}
    if not city:   # an older projects.json: the projects alone
        for p in projects:
            s = city.setdefault(p.get("status"), {"projects": 0, "homes": 0, "houses": 0, "adus": 0})
            s["projects"] += 1
            s["homes"] += units(p)
    pipeline, building, proposed = in_stages(city, PIPELINE), in_stages(city, ["Under Construction"]), in_stages(city, ["Pre-Application"])
    every = in_stages(city, list(city))
    houses, adus = in_stages(city, list(city), "houses"), in_stages(city, list(city), "adus")
    single = " and ".join(x for x in [plural(houses, "house", "houses") if houses else "",
                                      plural(adus, "ADU", "ADUs") if adus else ""] if x)
    single_note = (f" The homes count {single} built one at a time; the charts below are about projects of two or more homes."
                   if single else "")
    out = {}

    # The home page (app.js drawLede, drawSpine).
    out["home-lede"] = (f'<p class="lede" id="lede" aria-live="polite">At least {b(pipeline)} homes are working their way through '
                        f"Spokane’s permit process, {b(building)} of them under construction."
                        + (f" Developers are exploring {b(proposed)} more." if proposed else "") + "</p>")
    out["home-stamp"] = f'<p class="figure__title" id="count-stamp">{comma(every)} homes, by stage</p>'

    # Stats (stats.js draw, drawStats).
    out["stats-dek"] = (f'<p class="article__dek" id="dek">At least {b(pipeline)} homes are working their way through Spokane’s permits, '
                        f"{b(building)} of them already under construction; developers are exploring {b(proposed)} more. "
                        f"Here’s what they are and where.{single_note}</p>")
    out["stats-asof"] = (f'<span id="asof">Data as of {F.ap_date(built)}, covering {plural(len(projects), "project", "projects")}. '
                         "Updated every morning from the city’s permit records.</span>") if built else '<span id="asof"></span>'
    stat = lambda n, label: f'<div class="stat"><b>{n}</b><span>{label}</span></div>'
    out["stats-stats"] = (f'<div class="stats" id="stats" aria-live="polite">{stat(comma(pipeline), "homes in the permit pipeline")}'
                          f'{stat(comma(building), "under construction")}</div>')

    stages = [s["name"] for s in data.get("stages") or []] or list(STAGE_HEAD)
    out["stats-flow"] = figure("flow", table(
        "Homes and projects by stage", ["Stage", "Projects", "Homes"],
        [(STAGE_HEAD.get(s, s), (city.get(s) or {}).get("projects", 0), (city.get(s) or {}).get("homes", 0))
         for s in stages if (city.get(s) or {}).get("projects") or (city.get(s) or {}).get("homes")],
        "Homes include houses and ADUs built one at a time."))

    def type_rows(items):
        kinds = {}
        for p in items:
            t = p.get("buildingType") or F.UNKNOWN_TYPE
            k = kinds.setdefault("Type not yet known" if t == F.UNKNOWN_TYPE else t, [0, 0])
            k[0] += 1
            k[1] += units(p)
        return [(t, n, h) for t, (n, h) in sorted(kinds.items(), key=lambda kv: (-kv[1][1], -kv[1][0], kv[0]))]
    middle = [p for p in projects if p.get("middleHousing")]
    other = [p for p in projects if not p.get("middleHousing")]
    out["stats-type"] = figure("type", table(
        "Projects and homes by building type", ["Building type", "Projects", "Homes"],
        ([("## Middle housing",)] + type_rows(middle) if middle else []) + ([("## Other housing",)] + type_rows(other) if other else []),
        "Projects of two or more homes. Building types are inferred from permit descriptions and home counts."))

    def area_rows(buckets, label=lambda k: k):
        rows = [(label(k), sum(x.get("projects", 0) for x in v.values()), sum(x.get("homes", 0) for x in v.values()))
                for k, v in buckets.items()]
        return sorted(rows, key=lambda r: (-r[2], -r[1], r[0]))
    hood_rows = area_rows(totals.get("hoods") or {})
    district_rows = area_rows(totals.get("districts") or {}, lambda k: f"Council District {k}")
    out["stats-hood"] = figure("hood", table(
        "Projects and homes by neighborhood council and council district", ["Place", "Projects", "Homes"],
        ([("## Neighborhood councils",)] + hood_rows if hood_rows else [])
        + ([("## City Council districts",)] + sorted(district_rows) if district_rows else []),
        "Homes include houses and ADUs built one at a time. A project counts where its map point falls."))

    out["stats-card"] = stats_card(projects, totals, root)
    out["latest-card"] = latest_card(projects, root)
    try:   # Housing Wrapped's share tags: its own picture once cards.py has drawn it
        import wrapped
        out["wrapped-card"] = wrapped.main_tags(root)
    except Exception:
        pass
    out["ld-dataset"] = ld(dataset(projects, built))
    out.update(glossary_blocks(gloss))
    return out


def fill(page, blocks):
    """The page with each marked spot swapped for its block. (The middleware
    does the same in JavaScript; tests check the two agree.)"""
    return MARK.sub(lambda m: f"<!--pre:{m.group(1)}-->{blocks.get(m.group(1), m.group(2))}<!--/pre:{m.group(1)}-->", page)


def write(root=".", data=None, today=None):
    """Writes data/prerender.json and dates the pages whose blocks changed in
    data/page-dates.json (pages.py adds the rest and writes the sitemap).
    Returns True if the blocks changed."""
    if data is None:
        data = json.load(open(os.path.join(root, "projects.json"), encoding="utf-8"))
    try:
        gloss = json.load(open(os.path.join(root, "glossary.json"), encoding="utf-8"))
    except (OSError, ValueError):
        gloss = {"groups": []}
    new = blocks(data, gloss, root)
    path = os.path.join(root, OUT)
    try:
        old = json.load(open(path, encoding="utf-8")).get("blocks") or {}
    except (OSError, ValueError):
        old = {}
    if old == new:
        return False
    try:
        dates = json.load(open(os.path.join(root, DATES_FILE), encoding="utf-8"))
    except (OSError, ValueError):
        dates = {}
    stamp = today or (data.get("builtAt") or "")[:10] or __import__("datetime").date.today().isoformat()
    for url, keys in PAGES.items():
        if url not in dates or any(old.get(k) != new.get(k) for k in keys):
            dates[url] = stamp
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(os.path.join(root, DATES_FILE), "w", encoding="utf-8") as handle:
        handle.write(json.dumps(dates, indent=0, sort_keys=True) + "\n")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"_note": "Written by prerender.py; functions/_middleware.js puts these into the pages as they're served (issue #89).",
                   "blocks": new}, handle, ensure_ascii=False, indent=0, sort_keys=True)
        handle.write("\n")
    return True


if __name__ == "__main__":
    print("data/prerender.json", "rewritten" if write() else "unchanged")
