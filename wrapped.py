"""Housing Wrapped: the year in Spokane housing as a set of shareable cards.

    python3 wrapped.py            write data/wrapped.json and the neighborhood pages
    python3 wrapped.py --draw     ...and draw the share images (needs Chromium)

The cards are written here, once, as HTML: /wrapped shows that HTML, and
the share images are the same HTML drawn in headless Chrome (wrapped.css
styles both). So a card on the page and its picture can't disagree.

Two kinds of number, kept apart on the cards and in the notes:
  The city's own totals (data/housing-totals.json, the monthly permit
  report): every new home, houses and ADUs included. The same figures as
  Stats' "Toward the 2046 target".
  The map's projects (projects.json): what moved forward this year, by
  neighborhood. A project "moved forward" if, in the year, it held its
  pre-development conference, filed its first building permit, started
  construction (still under construction, since this year) or finished.
  Stage dates are the ones project pages show.

Writes:
  data/wrapped.json             every card's HTML, alt text and image
  wrapped/<slug>/index.html     one page per neighborhood council, so a shared
                                link shows that neighborhood's card
  cards/wrapped-<key>-<hash>.jpg  the images (--draw, or cards.py)

Standard library only (drawing needs Playwright, as cards.py does).
"""
import glob
import hashlib
import json
import os
import re
import shutil
import statistics
import sys

import branding
import project_facts as F

ROOT = os.path.dirname(os.path.abspath(__file__))
YEAR = 2026                 # the year being wrapped; bump each December
PROMO_END = "2027-01-15"    # the last day the site points readers here (theme.js WRAPPED_UNTIL, pages.py)
VERSION = "1"               # bump when the drawing changes, so every image is redrawn
OUT = os.path.join("data", "wrapped.json")
PAGE = "wrapped.html"
PAGES_DIR = "wrapped"
IMAGES_DIR = "cards"
ORIGIN = os.environ.get("SITE_ORIGIN", "https://projects.spokanerising.com").rstrip("/")
TALL = (1080, 1350)         # 4:5, the shape Bluesky and Instagram show biggest in a feed
WIDE = (1200, 630)          # link previews
PIPELINE = ["Applied", "Approved", "Under Construction"]
NEW_BUILT = ["Single-Family Residences", "Duplex Units", "Multi-Family Residences"]  # the report's rows the Census also counts
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]
WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
STEPS = [("proposed", "proposed"), ("filed", "filed for permits"), ("started", "started construction"), ("finished", "finished")]

e = F.e
comma = F.comma


def num(n):
    """AP style in sentences: one through nine spelled out, 10 and up as figures."""
    return WORDS[n] if 0 <= n < 10 else comma(n)


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def nth(n):
    """Ordinals in prose (house style): first through ninth spelled out."""
    words = ["", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth"]
    return words[n] if 0 < n < 10 else ordinal(n)


def homes(n):
    return f"{comma(n)} {'home' if n == 1 else 'homes'}"


def units(p):
    return p["units"] if F.is_num(p.get("units")) and p["units"] > 0 else 0


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def load(root, path, default=None):
    try:
        return json.load(open(os.path.join(root, path), encoding="utf-8"))
    except (OSError, ValueError):
        return default


# ---------------------------------------------------------------------------
# The numbers

def steps(p, year=YEAR):
    """{step: date} for each step this project took in the year."""
    y = str(year)
    out = {}
    predev = [m["date"] for m in p.get("milestones") or [] if m.get("label", "").startswith("Pre-development")]
    if predev and min(predev).startswith(y):
        out["proposed"] = min(predev)
    filed = [m["date"] for m in p.get("milestones") or []
             if "building permit" in m.get("label", "").lower() and "filed" in m.get("label", "")]
    if filed and min(filed).startswith(y):
        out["filed"] = min(filed)
    since = p.get("statusUpdated") or ""
    if since.startswith(y) and p.get("status") == "Under Construction":
        out["started"] = since
    if since.startswith(y) and p.get("status") == "Complete":
        out["finished"] = since
    return out


def city_totals(reports, target, year=YEAR):
    """The city's own monthly report: the same arithmetic as Stats' target chart (stats.js targetSection)."""
    months = sorted(k for k in (reports or {}) if k.startswith(str(year)))
    if not months:
        return None
    month = months[-1]
    rep = reports[month]
    m = int(month[5:7])
    permitted = rep["permitted"]
    now = (permitted.get(str(year)) or {}).get("Totals")
    if now is None:
        return None
    before = (permitted.get(str(year - 1)) or {}).get("Totals")
    out = {"month": month, "m": m, "through": MONTHS[m - 1], "report": f"{AP_MONTHS[m - 1]} {year}",
           "permitted": now, "lastYear": before,
           "change": round(100 * (now - before) / before) if before else None,
           "multi": (permitted.get(str(year)) or {}).get("Multi-Family Residences") or 0,
           "newBuilt": sum((permitted.get(str(year)) or {}).get(k) or 0 for k in NEW_BUILT),
           "occupied": (rep.get("occupied") or {}).get("Totals"),
           "years": [{"year": int(y), "homes": permitted[y]["Totals"]} for y in sorted(permitted) if int(y) >= year - 4]}
    if target and target.get("units"):
        per_year = round(target["units"] / (target["to"] - target["from"]))
        pace = round(per_year * m / 12)
        out["target"] = {"name": target.get("name", ""), "to": target["to"], "units": target["units"],
                         "perYear": per_year, "pace": pace, "pct": round(100 * now / pace)}
    return out


def facts(projects, totals=None, reports=None, target=None, peers=None, year=YEAR):
    """Everything the cards say, as plain data (tests check it)."""
    city = (totals or {}).get("city") or {}
    moved, by_step = [], {k: [] for k, _ in STEPS}
    for p in projects:
        s = steps(p, year)
        if not s:
            continue
        moved.append((p, s))
        for k in s:
            by_step[k].append(p)
    biggest = {k: max(v, key=lambda p: (units(p), p.get("name") or "")) for k, v in by_step.items() if v and units(max(v, key=units))}

    hoods = {}
    for p, s in moved:
        h = p.get("neighborhoodCouncil")
        if not h:
            continue
        x = hoods.setdefault(h, {"name": h, "slug": slug(h), "homes": 0, "projects": [], **{k: 0 for k, _ in STEPS}})
        x["homes"] += units(p)
        x["projects"].append(p)
        for k in s:
            x[k] += units(p)
    ranked = sorted((h for h in hoods.values() if h["homes"]), key=lambda h: (-h["homes"], h["name"]))
    for i, h in enumerate(ranked):
        h["rank"] = i + 1
        h["projects"].sort(key=lambda p: (-units(p), p.get("name") or ""))

    # Permit to move-in: first permit filed to finished, for projects of five or more homes.
    spans = []
    for p in by_step["finished"]:
        first = F.first_filed(p)
        if units(p) >= 5 and first and first < p["statusUpdated"]:
            spans.append({"name": p.get("name") or "", "homes": units(p), "months": F.months_between(first, p["statusUpdated"]),
                          "id": p["id"]})
    spans.sort(key=lambda x: (x["months"], -x["homes"]))

    peer = None
    if peers and peers.get("cities"):
        rows = sorted(({"name": c["name"], "spokane": bool(c.get("spokane")), "rate": c["latest"]["perHousehold"]}
                       for c in peers["cities"] if (c.get("latest") or {}).get("perHousehold") is not None),
                      key=lambda r: -r["rate"])
        me = next((c for c in peers["cities"] if c.get("spokane")), None)
        peer = {"year": peers.get("window", [0, year - 1])[-1], "rows": rows,
                "rank": next((i + 1 for i, r in enumerate(rows) if r["spokane"]), None)}
        ct = city_totals(reports, None, year)
        if me and me.get("households") and ct:
            # The Census counts newly built homes only, so leave out the city's
            # "changes of use", as peers.check does when it lines the two up.
            pace = round(ct["newBuilt"] * 12 / ct["m"] / me["households"] * 1000, 1)
            peer["pace"] = pace
            peer["paceRank"] = 1 + sum(r["rate"] > pace for r in rows if not r["spokane"])

    return {
        "year": year,
        "city": city_totals(reports, target, year),
        "moved": {"projects": len(moved), "homes": sum(units(p) for p, _ in moved),
                  **{k: sum(units(p) for p in v) for k, v in by_step.items()},
                  **{f"{k}Projects": len(v) for k, v in by_step.items()}},
        "biggest": biggest,
        "finishedList": sorted(by_step["finished"], key=lambda p: (-units(p), p.get("name") or ""))[:4],
        "hoods": ranked,
        "spans": spans,
        "median": round(statistics.median([s["months"] for s in spans])) if spans else None,
        "peers": peer,
        "building": sum((city.get(s) or {}).get("homes", 0) for s in ["Under Construction"]),
        "pipeline": sum((city.get(s) or {}).get("homes", 0) for s in PIPELINE),
        "proposedNow": (city.get("Pre-Application") or {}).get("homes", 0),
        "stalled": (city.get("Stalled") or {}).get("homes", 0),
    }


# ---------------------------------------------------------------------------
# The cards, as HTML (wrapped.css)

# Each slide is one background with one pop color (brand.json's wrapped-*).
THEMES = {"intro": ("violet", "lime"), "cover": ("navy", "lime"), "target": ("teal", "gold"), "finished": ("violet", "pink"),
          "biggest": ("rust", "gold"), "busiest": ("forest", "lime"), "pace": ("plum", "pink"), "peers": ("navy", "sky"),
          "next": ("teal", "lime")}
HOOD_THEMES = [("forest", "lime"), ("navy", "pink"), ("rust", "gold"), ("violet", "sky"), ("teal", "gold"), ("plum", "lime")]


def frame(kind, hed, body, source, year, theme=None, wide=False, kicker=""):
    bg, pop = theme or THEMES.get(kind, ("navy", "lime"))
    return (f'<article class="wcard wcard--{kind}{" wcard--wide" if wide else ""} theme-light" '
            f'style="--wbg:var(--wrapped-{bg});--wpop:var(--wrapped-{pop})"><div class="wcard__in">'
            '<i class="wsh wsh--a" aria-hidden="true"></i><i class="wsh wsh--b" aria-hidden="true"></i>'
            f'<p class="wcard__kicker"><span>Housing Wrapped {year}</span>{"<em>" + e(kicker) + "</em>" if kicker else ""}</p>'
            f'<h2 class="wcard__hed">{hed}</h2><div class="wcard__body">{body}</div>'
            + (f'<p class="wcard__src">{source}</p>' if source else "")
            + '<footer class="wcard__foot"><span class="wcard__brand">'
            f'<img src="{branding.logo_data_uri()}" alt=""><span>Spokane <em>in Progress</em></span></span>'
            '<span class="wcard__url">projects.spokanerising.com/wrapped</span></footer></div></article>')


def big(n, unit, pct=False):
    return f'<p class="wbig"><b data-n="{n}"{" data-pct" if pct else ""}>{comma(n)}{"%" if pct else ""}</b><span>{unit}</span></p>'


def columns(rows, current, key=""):
    """Bars from zero, each in proportion to the tallest: the bar has its own
    track, so the labels above and below it can't squeeze the tall ones."""
    top = max(r["homes"] for r in rows) or 1
    return ('<div class="wchart"><div class="wcols" aria-hidden="true">' + "".join(
        f'<div class="wcols__c{" is-now" if r["year"] == current else ""}" style="--h:{100 * r["homes"] / top:.1f}%">'
        f'<span class="wcols__t"><i></i><span class="wcols__n">{comma(r["homes"])}</span></span>'
        f'<span class="wcols__y">{r["year"]}</span></div>' for r in rows) + "</div>"
            + (f'<p class="wcols__k">{e(key)}</p>' if key else "") + "</div>")


def bars(rows, fmt=comma):
    """[(label, value, highlight)] as horizontal bars: True or 2 in the pop color, 1 brighter."""
    top = max(r[1] for r in rows) or 1
    return '<ol class="wbars">' + "".join(
        f'<li class="{"is-me" if r[2] is True or r[2] == 2 else "is-mine" if r[2] == 1 else ""}" style="--w:{100 * r[1] / top:.1f}%"><span class="wbars__l">{e(r[0])}</span>'
        f'<span class="wbars__t"><i></i></span><b>{fmt(r[1])}</b></li>' for r in rows) + "</ol>"


def rows_list(items):
    """[(label, project)]: what, name and neighborhood, homes."""
    return '<ol class="wlist">' + "".join(
        f'<li>{"<span class=wlist__k>" + e(k) + "</span>" if k else ""}<span class="wlist__n">{e(p.get("name") or p.get("address") or "")}'
        f'<small>{e(p.get("neighborhoodCouncil") or p.get("neighborhood") or "")}</small></span><b>{comma(units(p))}</b></li>'
        for k, p in items) + "</ol>"


def area_svg(name, items, outlines):
    """The neighborhood's outline and its projects' dots (cards.area_map); wrapped.css recolors it."""
    import cards
    feat = next((f for f in (outlines or {}).get("features", [])
                 if f["properties"].get("kind") == "hood" and f["properties"].get("name") == name), None)
    spec = {"outline": cards.r4(feat["geometry"]) if feat else None, "dots": cards.area_dots(items)}
    svg = cards.area_map(spec, branding.STAGES, outlines or {"features": []}, 400, 400)
    return re.sub(r'^<svg width="\d+" height="\d+"', '<svg class="wmap__svg" aria-hidden="true"', svg)


def intro(fx):
    """The opening slide on the page (no image): the year, big."""
    y, c = fx["year"], fx["city"] or {}
    through = f" Through {c['through']}, from the city’s own permit counts and every project on the map." if c and c["m"] < 12 else ""
    body = (f'<p class="wyear" aria-hidden="true">{y}</p>'
            f'<p class="wsub">Permits, groundbreakings and ribbon cuttings: the homes Spokane added this year, the biggest projects, '
            f'and the neighborhoods that built the most.{e(through)}</p>')
    return frame("intro", "Spokane’s year in housing", body, "", y)


def cards_for(fx, outlines=None):
    """[(key, html, alt, wide html or None)], in page order."""
    y, c, out = fx["year"], fx["city"], []
    src_city = f"Source: City of Spokane monthly permit report ({c['report']})." if c else ""
    if c:
        so_far = c["m"] < 12
        span = f"January through {c['through']}" if so_far else "in the full year"
        up = c["change"]
        change = (f"That’s <b>{abs(up)}%</b> {'more' if up >= 0 else 'fewer'} than the same months of {y - 1}" if up is not None and so_far
                  else f"That’s <b>{abs(up)}%</b> {'more' if up >= 0 else 'fewer'} than in {y - 1}" if up is not None else "")
        hed = "Spokane permitted"
        # The report gives earlier years for the same months, so the columns compare like with like; say so.
        key = f"January to {c['through']} of each year" if so_far else ""
        body = (big(c["permitted"], f"new homes, {span}") +
                (f'<p class="wsub">{change}. Apartment buildings account for <b>{comma(c["multi"])}</b> of them.</p>' if change else "") +
                columns(c["years"], y, key))
        alt = (f"Housing Wrapped {y}: Spokane permitted {comma(c['permitted'])} new homes {span}"
               + (f", {re.sub('<[^>]+>', '', change)[7:]}" if change else "") + ".")
        wide = frame("cover", "Spokane permitted", big(c["permitted"], f"new homes, {span}") + columns(c["years"], y, key), "", y, wide=True)
        out.append(("cover", frame("cover", hed, body, e(src_city), y), alt, wide))

        t = c.get("target")
        if t:
            ahead = t["pct"] >= 100
            body = (big(t["pct"], f"of the pace the {t['to']} plan needs", pct=True) +
                    f'<p class="wsub">{e(t["name"])} plans for <b>{comma(t["units"])}</b> more homes by {t["to"]}, about <b>{comma(t["perYear"])}</b> a year. '
                    f'{"From " + span + ", that’s" if so_far else "For the year, that’s"} <b>{comma(t["pace"])}</b>. The city permitted <b>{comma(c["permitted"])}</b>.</p>'
                    + bars([("Permitted", c["permitted"], True), ("Plan’s pace", t["pace"], False)]))
            alt = f"Housing Wrapped {y}: Spokane’s permits are running at {t['pct']}% of the pace the {t['to']} housing plan needs."
            out.append(("target", frame("target", "Ahead of pace" if ahead else "Behind pace", body, e(src_city + f" {t['name']}."), y,
                                        kicker="The plan"), alt, None))

        if c.get("occupied"):
            fin = fx["finishedList"]
            body = (big(c["occupied"], "homes cleared for move-in") +
                    f'<p class="wsub">Certificates of occupancy, {span}: houses, ADUs and apartments. The biggest projects to finish:</p>'
                    + (rows_list([("", p) for p in fin[:3]]) if fin else ""))
            alt = f"Housing Wrapped {y}: {comma(c['occupied'])} homes in Spokane were cleared for move-in {span}."
            out.append(("finished", frame("finished", "Keys in hand", body,
                                          e(src_city + " Projects: Spokane in Progress."), y, kicker="Finished"), alt, None))

    b = fx["biggest"]
    if b:
        items = [(lab.capitalize(), b[k]) for k, lab in STEPS if k in b]
        body = '<p class="wsub">The largest project to take each step this year.</p>' + rows_list(items)
        alt = f"Housing Wrapped {y}: the year’s biggest projects. " + " ".join(
            f"{lab.capitalize()}: {p.get('name')}, {homes(units(p))}." for lab, p in items)
        out.append(("biggest", frame("biggest", "The big ones", body,
                                     "Source: Spokane in Progress, from city permit records.", y, kicker="Top projects"), alt, None))

    hoods = fx["hoods"]
    if hoods:
        top = hoods[0]
        body = (big(top["homes"], "homes moved a step forward") +
                f'<p class="wsub">Across Spokane, <b>{comma(fx["moved"]["homes"])}</b> homes in <b>{comma(fx["moved"]["projects"])}</b> projects were proposed, filed for permits, started or finished.</p>'
                + bars([(h["name"], h["homes"], i == 0) for i, h in enumerate(hoods[:5])]))
        alt = f"Housing Wrapped {y}: {top['name']} had Spokane’s busiest housing year, with {homes(top['homes'])} in projects that moved forward."
        out.append(("busiest", frame("busiest", f"{e(top['name'])} had the busiest year", body,
                                     "Source: Spokane in Progress, from city permit records. By neighborhood council area.", y,
                                     kicker="Top neighborhood"), alt, None))

    if fx["spans"] and fx["median"] is not None and len(fx["spans"]) >= 3:
        sp, med = fx["spans"], fx["median"]
        top = max(s["months"] for s in sp)
        # A dot per project; dots that would overlap stack, so none hides behind another.
        levels, dots = [], ""
        for x in sorted(100 * s["months"] / top for s in sp):
            k = next((i for i, last in enumerate(levels) if x - last >= 3.5), len(levels))
            levels[k:k + 1] = [x]
            dots += f'<i class="wstrip__d" style="left:{x:.1f}%;--k:{k}"></i>'
        at = 100 * med / top
        edge = " is-left" if at < 12 else " is-right" if at > 88 else ""

        fast = sp[0]
        body = (big(med, "months from first permit to finished") +
                f'<p class="wsub">That’s the typical project of five or more homes finished this year. '
                f'Fastest: <b>{e(fast["name"])}</b>, {homes(fast["homes"])}, in {e(F.span_words(fast["months"]))}.</p>'
                f'<div class="wstrip" aria-hidden="true"><div class="wstrip__axis">{dots}'
                f'<i class="wstrip__med{edge}" style="left:{at:.1f}%"><span>Typical: {med}</span></i></div>'
                f'<p class="wstrip__k"><span>0</span><span>{top} months</span></p></div>')
        alt = f"Housing Wrapped {y}: the typical Spokane project of five or more homes took {F.span_words(med)} from its first permit to finished."
        out.append(("pace", frame("pace", "Permit to front door", body,
                                  f"Source: Spokane in Progress, from city permit records. {comma(len(sp))} projects; stage dates are approximate.", y,
                                  kicker="How long it takes"), alt, None))

    pr = fx["peers"]
    if pr and pr.get("rows"):
        pace = pr.get("pace")
        rows = [(f"Spokane, {pr['year']}" if r["spokane"] and pace else r["name"], r["rate"], 1 if r["spokane"] else 0) for r in pr["rows"]]
        if pace:
            rows = sorted(rows + [(f"Spokane, {y} pace", pace, 2)], key=lambda r: -r[1])
        climbed = pace and pr["paceRank"] < (pr["rank"] or 99)
        hed = f"From {nth(pr['rank'])} to {nth(pr['paceRank'])}?" if climbed else "How Spokane compares"
        body = ('<p class="wsub">Homes permitted per 1,000 households in ' + str(pr["year"]) +
                f': Spokane ranked <b>{nth(pr["rank"])}</b> of {num(len(pr["rows"]))} Western cities.'
                + (f' This year it’s on pace for <b>{pace:.1f}</b>, which would have ranked {nth(pr["paceRank"])}.' if pace else "") + "</p>"
                + bars(rows, fmt=lambda v: f"{v:.1f}"))
        alt = (f"Housing Wrapped {y}: homes permitted per 1,000 households in {pr['year']}. Spokane ranked {nth(pr['rank'])} of {num(len(pr['rows']))} Western cities"
               + (f"; {y}’s pace, {pace:.1f}, would have ranked {nth(pr['paceRank'])}." if pace else "."))
        out.append(("peers", frame("peers", e(hed), body,
                                   f"Sources: Census Bureau Building Permits Survey and American Community Survey ({pr['year']}); {y} pace from the city’s monthly permit report.", y,
                                   kicker="Peer cities"), alt, None))

    if fx["building"]:
        body = (big(fx["building"], "homes under construction right now") +
                f'<p class="wsub">Behind them, <b>{comma(fx["pipeline"] - fx["building"])}</b> more are applied for or approved, '
                f'and developers are exploring <b>{comma(fx["proposedNow"])}</b>.'
                + (f' Another <b>{comma(fx["stalled"])}</b> have stalled.' if fx["stalled"] else "") + "</p>")
        alt = f"Housing Wrapped {y}: {comma(fx['building'])} homes are under construction in Spokane heading into {y + 1}."
        out.append(("next", frame("next", f"Next up: {y + 1}", body,
                                  "Source: Spokane in Progress, from city permit records. Houses and ADUs included, as on Stats.", y,
                                  kicker="What’s next"), alt, None))
    return out


def hood_card(h, fx, outlines, wide=False):
    y = fx["year"]
    n = len(fx["hoods"])
    theme = HOOD_THEMES[(h["rank"] - 1) % len(HOOD_THEMES)]
    rank = ("The busiest" if h["rank"] == 1 else f"The {nth(h['rank'])} busiest") + f" of {num(n)}"
    stats = "".join(f'<li><b>{comma(h[k])}</b>{e(lab)}</li>' for k, lab in STEPS if h[k])
    top = next((p for p in h["projects"] if units(p)), None)
    # Long single words ("Emerson/Garfield") get smaller type, so they clear the map.
    longest = max(len(w) for w in re.split(r"[\s-]+", h["name"]))
    size = "" if longest <= 10 else f' style="--hs:{max(6.4, 10 - (longest - 10) * 0.6):.1f}cqw"'
    body = (f'<div class="wmap">{area_svg(h["name"], h["projects"], outlines)}</div>'
            + big(h["homes"], "homes moved a step forward")
            + f'<p class="wrank">{e(rank)} neighborhoods</p>'
            + (f'<ul class="wsteps">{stats}</ul>' if stats else "")
            + (f'<p class="wtop"><span>Biggest</span>{e(top.get("name") or top.get("address") or "")} <b>{comma(units(top))}</b></p>'
               if top and not wide else ""))
    alt = (f"Housing Wrapped {y}: {h['name']}’s housing year. {homes(h['homes'])} in projects that moved forward, "
           f"{rank.lower()} neighborhood council areas.")
    src = "Source: Spokane in Progress, from city permit records. Homes in projects that took a step this year."
    return frame("hood", f'<span{size}>{e(h["name"])}</span>', body, src, y, theme=theme, wide=wide, kicker="Your neighborhood"), alt


# ---------------------------------------------------------------------------
# Files

def css(root=ROOT):
    """The stylesheet is code: always this copy's, whatever folder the data is in."""
    return open(os.path.join(ROOT, "wrapped.css"), encoding="utf-8").read()


def image_name(key, card_html, size, root=ROOT):
    h = hashlib.sha1(json.dumps([VERSION, branding.FINGERPRINT, card_html, css(root), size]).encode()).hexdigest()[:8]
    return f"wrapped-{key}-{h}.jpg"


def spec(root=ROOT):
    """The page's data: [{key, html, alt, file, wide?}] for the city and each neighborhood."""
    data = load(root, "projects.json", {})
    fx = facts(data.get("projects") or [], data.get("totals"),
               (load(root, os.path.join("data", "housing-totals.json"), {}) or {}).get("reports"),
               load(root, os.path.join("data", "housing-target.json")),
               load(root, os.path.join("data", "peer-permits.json")))
    outlines = load(root, "boundaries.geojson", {"features": []})
    city = [{"key": "intro", "html": intro(fx), "alt": f"Housing Wrapped {fx['year']}: Spokane’s year in housing.", "file": None}]
    for key, card, alt, wide in cards_for(fx, outlines):
        x = {"key": key, "html": card, "alt": alt, "file": image_name(key, card, TALL, root)}
        if wide:
            x["wide"] = {"html": wide, "file": image_name(key + "-wide", wide, WIDE, root)}
        city.append(x)
    hoods = []
    for h in fx["hoods"]:
        card, alt = hood_card(h, fx, outlines)
        wide, _ = hood_card(h, fx, outlines, wide=True)
        hoods.append({"key": h["slug"], "name": h["name"], "rank": h["rank"], "homes": h["homes"], "html": card, "alt": alt,
                      "file": image_name("n-" + h["slug"], card, TALL, root),
                      "wide": {"html": wide, "file": image_name("n-" + h["slug"] + "-wide", wide, WIDE, root)}})
    c = fx["city"] or {}
    return {"year": fx["year"], "built": (data.get("builtAt") or "")[:10], "through": c.get("through", ""),
            "throughMonth": c.get("month", ""), "cards": city, "hoods": hoods}


def jobs(s):
    """(html, file, size) for every image."""
    out = []
    for x in s["cards"] + s["hoods"]:
        if x["file"]:
            out.append((x["html"], x["file"], TALL))
        if x.get("wide"):
            out.append((x["wide"]["html"], x["wide"]["file"], WIDE))
    return out


def missing(root=ROOT):
    s = spec(root)
    return [j for j in jobs(s) if not os.path.exists(os.path.join(root, IMAGES_DIR, j[1]))]


def draw(root=ROOT, redraw_all=False):
    """Draws the images that are missing, and removes replaced ones."""
    s = spec(root)
    todo = jobs(s) if redraw_all else missing(root)
    if todo:
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from make_site_card import font_faces
        from playwright.sync_api import sync_playwright
        style = font_faces() + "\n" + open(os.path.join(ROOT, "brand.css"), encoding="utf-8").read() + "\n" + css(root)
        os.makedirs(os.path.join(root, IMAGES_DIR), exist_ok=True)
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            pg = b.new_page(viewport={"width": TALL[0], "height": TALL[1]}, device_scale_factor=1)
            for card, name, (w, h) in todo:
                pg.set_viewport_size({"width": w, "height": h})
                pg.set_content(f'<!doctype html><html><head><meta charset="utf-8"><style>{style}\n'
                               f'html,body{{margin:0;background:var(--paper)}} .wcard{{width:{w}px}}</style></head>'
                               f'<body class="wdraw">{card}</body></html>')
                pg.evaluate("document.fonts.ready")
                pg.locator(".wcard").first.screenshot(path=os.path.join(root, IMAGES_DIR, name), type="jpeg", quality=90)
            b.close()
    keep = {j[1] for j in jobs(s)}
    removed = 0
    for old in glob.glob(os.path.join(root, IMAGES_DIR, "wrapped-*.jpg")):
        if os.path.basename(old) not in keep:
            os.remove(old)
            removed += 1
    print(f"Wrapped: {len(todo)} image(s) drawn, {removed} old removed.")
    return len(todo)


def share_tags(url, title, description, image, alt):
    img = f"{ORIGIN}/{IMAGES_DIR}/{image}" if image else f"{ORIGIN}/og-card.png"
    kind = "image/jpeg" if image else "image/png"
    return (f'<meta property="og:url" content="{e(url)}">\n<meta property="og:title" content="{e(title)}">\n'
            f'<meta property="og:description" content="{e(description)}">\n'
            f'<meta property="og:image" content="{e(img)}">\n<meta property="og:image:type" content="{kind}">\n'
            f'<meta property="og:image:width" content="{WIDE[0]}">\n<meta property="og:image:height" content="{WIDE[1]}">\n'
            f'<meta property="og:image:alt" content="{e(alt)}">\n<meta name="twitter:card" content="summary_large_image">\n'
            f'<meta name="twitter:image" content="{e(img)}">')


SHARE = re.compile(r"<!--pre:wrapped-card-->.*?<!--/pre:wrapped-card-->", re.S)


def main_tags(root=ROOT, s=None):
    """/wrapped's share tags (prerender.py fills them in as the page is served)."""
    s = s or spec(root)
    cover = next((x for x in s["cards"] if x["key"] == "cover"), None)
    have = cover and os.path.exists(os.path.join(root, IMAGES_DIR, cover["wide"]["file"]))
    return share_tags(f"{ORIGIN}/wrapped", f"Housing Wrapped {s['year']} · Spokane in Progress", description(s),
                      cover["wide"]["file"] if have else None, cover["alt"] if have else "Spokane in Progress")


def description(s, hood=None):
    if hood:
        return f"{hood['name']}’s year in housing, {s['year']}: {homes(hood['homes'])} in projects that moved forward. Shareable cards from Spokane in Progress."
    return f"Spokane’s year in housing, {s['year']}: homes permitted and finished, the biggest projects, the busiest neighborhoods, and how Spokane compares."


def write_pages(root=ROOT, s=None):
    """One page per neighborhood council: /wrapped with that card picked and its own share tags."""
    s = s or spec(root)
    try:
        page = open(os.path.join(root, PAGE), encoding="utf-8").read()
    except OSError:
        return 0
    base = os.path.join(root, PAGES_DIR)
    want = {h["key"] for h in s["hoods"]}
    if os.path.isdir(base):
        for d in os.listdir(base):
            if d not in want and os.path.isdir(os.path.join(base, d)):
                shutil.rmtree(os.path.join(base, d))
    for h in s["hoods"]:
        have = os.path.exists(os.path.join(root, IMAGES_DIR, h["wide"]["file"]))
        url = f"{ORIGIN}/wrapped/{h['key']}/"
        title = f"{h['name']}’s housing year, {s['year']} · Spokane in Progress"
        tags = share_tags(url, title, description(s, h), h["wide"]["file"] if have else None, h["alt"] if have else "Spokane in Progress")
        out = SHARE.sub(lambda m: f"<!--pre:wrapped-card-->{tags}<!--/pre:wrapped-card-->", page)
        out = out.replace('<link rel="canonical" href="https://projects.spokanerising.com/wrapped">', f'<link rel="canonical" href="{e(url)}">')
        out = out.replace("<title>Housing Wrapped", f"<title>{e(h['name'])} · Housing Wrapped")
        out = out.replace('data-hood=""', f'data-hood="{e(h["key"])}"')
        os.makedirs(os.path.join(base, h["key"]), exist_ok=True)
        with open(os.path.join(base, h["key"], "index.html"), "w", encoding="utf-8") as f:
            f.write(out)
    return len(want)


def run(root=ROOT, projects=None):
    """The daily build's step: data/wrapped.json (with each image's address
    once it's drawn) and the neighborhood pages."""
    s = spec(root)
    for x in s["cards"] + s["hoods"]:
        if x["file"] and os.path.exists(os.path.join(root, IMAGES_DIR, x["file"])):
            x["image"] = f"/{IMAGES_DIR}/{x['file']}"
    os.makedirs(os.path.join(root, "data"), exist_ok=True)
    with open(os.path.join(root, OUT), "w", encoding="utf-8") as f:
        json.dump({"_note": "Written by wrapped.py: the Housing Wrapped cards (/wrapped).", **s}, f, ensure_ascii=False, indent=0)
        f.write("\n")
    write_pages(root, s)
    return s


if __name__ == "__main__":
    if "--draw" in sys.argv:
        draw(ROOT, "--all" in sys.argv)
    s = run(ROOT)
    print(f"Wrapped {s['year']}: {len(s['cards'])} city cards, {len(s['hoods'])} neighborhoods.")
