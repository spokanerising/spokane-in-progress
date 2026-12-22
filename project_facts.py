"""The facts on a project's own page (/p/<id>/), written as plain HTML at
build time (issue #89, phase 1).

This is the Python twin of the project panel in app.js (projectPage and the
helpers around it): the same sections in the same order, the same labels,
the same wording and the same CSS classes, so a project reads the same on its
own page as in the map's panel. tests/test_pages.py opens fixture
projects both ways and checks the same facts appear. When you change a label
or a sentence in one, change it in the other.

Differences from the panel, on purpose:
  - Glossary terms are plain links to /glossary#g-<id> (no pop-up cards).
  - Key numbers are homes, acres and distance to frequent transit (the
    page design, Nov. 30).
  - Readability (issue 164): shorter labels (LABELS), a one-sentence summary
    under Progress and The site when the data supports one, density under
    The site, In the news last, and permits folded after five, building
    permits first. tests/test_inventory.py checks that every fact the panel
    shows is still on the page.
  - Issue 164's phase 2 makes this the only renderer: the panel's full view
    will load what this writes.

Standard library only.
"""

import html
import json
import os
import re
from datetime import date
from urllib.parse import quote

import branding
import reform
import city_records as cr

AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
# Stage words on screen, and the two kinds of Stalled: one list for every page,
# in brand/brand.json (issue 247 part B).
STAGE_NAMES = branding.STAGE_NAMES
STAGE_PHRASE = branding.STAGE_PHRASE
STAGE_LABEL = branding.STAGE_LABEL


# The current-stage line for a stalled project (stalls.py, issue 194):
# "Stalled after exploring: no city filings in 18 months".
STALL_LABEL = {k["from"]: f'{k["label"]}: {k["why"]}' for k in branding.STALLED}


def stage_label(status):
    """How a stage is named on screen (issue 194); the data keeps its key."""
    return STAGE_LABEL.get(status, status or "")

UNKNOWN_TYPE = "Not yet known"
EST_TITLE = "Estimated from permit records. See About for how."

# Glossary ids (glossary.js) for values in the data.
GLOSS_STAGE = branding.GLOSS_STAGE
GLOSS_TYPE = {"Townhomes": "townhomes", "Cottage housing": "cottage-housing", "House + ADU": "house-adu", "ADU": "adu",
              "Conversion or addition": "conversion", "Senior & group living": "senior-group",
              "Middle housing": "middle-housing", "Short plat": "short-plat"}

INCENTIVES = {
    "mfte": {"name": "MFTE", "gloss": "mfte", "color": "--inc-mfte",
             "gives": "Property-tax break on the new homes"},
    "p2p": {"name": "Parking 2 People", "gloss": "parking-2-people", "color": "--inc-p2p",
            "gives": "Sales-tax deferral for homes built on a parking lot; half must stay affordable for 10 years"},
    "conversion": {"name": "Commercial Conversion", "gloss": "commercial-conversion", "color": "--inc-conversion",
                   "gives": "Sales-tax deferral for turning office or retail space into homes; 10% must stay affordable for 10 years"},
}
MFTE_TERMS = {8: "for 8 years; no income limits",
              12: "for 12 years; 25% to 30% of homes income-restricted",
              20: "for 20 years; a quarter of homes sold to lower-income buyers"}
INCENTIVE_FIELDS = ["MFTE contract", "Parking 2 People contract", "Commercial Conversion contract"]

PERMIT_KIND = {
    "Commercial Building New": "New building (commercial)",
    "Residential Building Permit": "Building (residential)",
    "Commercial Change of Use": "Change of use (commercial)",
    "Pre-Development Conference": "Pre-development conference",
    "SEPA Review": "Environmental review (SEPA)",
    "Boundary Line Adjustment": "Lot line adjustment",
    "Grading Permit": "Grading",
    "Design Review Board": "Design review",
    "Final Short Plat": "Short plat (final)",
}
WALK_WORDS = {"grocery": ("grocery store", "grocery stores"), "school": ("school", "schools"),
              "park": ("park", "parks"), "library": ("library", "libraries"),
              "food": ("café or restaurant", "cafés and restaurants")}
TRACT_ROWS = [("renterShare", "Homes rented, not owned"), ("medianRent", "Median gross rent"),
              ("rentBurden", "Renters paying 30%+ of income on rent"),
              ("popChange", "Population change, 2010–2020")]
FIRE_LEVELS = ["Very low", "Low", "Moderate", "High", "Very high"]
WUI_WORDS = {"interface": "wildland-urban interface", "intermix": "wildland-urban intermix", "wui": "wildland-urban interface"}
# Shorter labels on the page than in the data (issue 164: readability).
LABELS = {"Building type": "Type", "Housing units": "Homes", "Parking stalls": "Parking",
          "Neighborhood council": "Neighborhood"}
# What was on a site, as words that fit "There was ___ on the site" (only
# the county's clearer land uses; the rest stay in the row only).
SITE_WORDS = {"Vacant land": "vacant land", "Single-family home": "a single-family home",
              "Building with two to four homes": "a building with two to four homes",
              "Apartment building (five or more homes)": "an apartment building",
              "Trans - parking": "a parking lot"}
SATELLITE_CREDIT = 'Imagery &copy; <a href="https://www.esri.com/" rel="noopener">Esri</a>, Maxar, Earthstar Geographics'


def e(s):
    return html.escape(str(s), quote=True)


def comma(n):
    return f"{n:,}"


def plural(n, one, many):
    return f"{comma(n)} {one if n == 1 else many}"


def ap_date(iso):
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", iso or "")
    if not m:
        return ""
    return f"{AP_MONTHS[int(m.group(2)) - 1]} {int(m.group(3))}, {m.group(1)}"


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def stage_index(status):
    return STAGE_NAMES.index(status) if status in STAGE_NAMES else len(STAGE_NAMES) - 1


def stage_css(status):
    return f"var(--stage-{stage_index(status)})"


def project_css(p):
    """A project's color: stalled while under exploration is the exploration
    gold, fading (issue 194); otherwise its stage's."""
    if p.get("status") == "Stalled":
        return branding.stalled_kind(p)["css"]
    return stage_css(p.get("status"))


def stage_inferred(p):
    return p.get("status") == "Under Construction" and "trade permit" in (p.get("stageSource") or "").lower()


def gloss(gid, text_html):
    """A term with a glossary entry links to it."""
    return f'<a class="gterm" href="/glossary#g-{e(gid)}">{text_html}</a>' if gid else text_html


def est(title=EST_TITLE):
    return f'<abbr class="est" title="{e(title)}">est.</abbr>'


def money(n, round_=False):
    if n >= 1e6:
        m = n / 1e6
        return f"${round(m) if m >= 10 else f'{m:.1f}'.removesuffix('.0')} million"
    return f"${comma(round(n / 1000) * 1000 if round_ else round(n))}"


def js_fixed(x, digits):
    """Number.prototype.toFixed: halves round away from zero, as the panel shows them."""
    from decimal import Decimal, ROUND_HALF_UP
    return str(Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def first_filed(p):
    dates = sorted(x.get("opened") for x in p.get("permits") or [] if x.get("opened"))
    return dates[0] if dates else ""


def incentives_of(p):
    return [x for x in p.get("incentives") or [] if isinstance(x, dict) and x.get("program") in INCENTIVES]


def incentive_name(x):
    if x["program"] == "mfte":
        return f"MFTE {x['term']}-year" if x.get("term") else "MFTE"
    return INCENTIVES[x["program"]]["name"]


def tract_name(geoid):
    code = geoid[-6:]
    whole = str(int(code[:4]))
    return f"Tract {whole if code.endswith('00') else f'{whole}.{code[4:]}'}"


# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------

def units_note(p):
    src = (p.get("unitsSource") or "").lower()
    if "weekly" in src:
        return ("From the city’s weekly permit report", False)
    if "monthly" in src:
        m = re.search(r"as of (\d{4}-\d{2}-\d{2})", p.get("unitsSource") or "")
        return (f"From the city’s monthly report{f', last updated {ap_date(m.group(1))}' if m else ''}; may have changed", True)
    if "description" in src:
        return ("From the permit description", False)
    if "checklist" in src:
        return ("From the SEPA environmental checklist", False)
    if "plat map" in src and "estimated" in src:
        return ("Estimated from the plat’s lots, less the house already there", True)
    if "plat map" in src:
        return ("From the city’s plat map (lots on the plat)", False)
    return None


def walk_line(w):
    def say(k):
        return f"a {WALK_WORDS[k][0]}" if w.get(k) == 1 else f"{w.get(k)} {WALK_WORDS[k][1]}"
    parts = []
    g = w.get("nearestGrocery")
    if (w.get("grocery") or 0) > 0:
        mi = ("under 0.1 mile" if g["miles"] < 0.1 else f"{js_fixed(g['miles'], 1)} mile") if g else ""
        parts.append(say("grocery") + (f" (nearest: {g['name']}, {mi})" if g else ""))
    else:
        parts.append("no grocery store within ½ mile" + (f" (nearest: {g['name']}, {js_fixed(g['miles'], 1)} miles)" if g else ""))
    for k in ("school", "park", "library", "food"):
        if (w.get(k) or 0) > 0:
            parts.append(say(k))
    text = f"{', '.join(parts[:-1])} and {parts[-1]}" if len(parts) > 1 else parts[0]
    return text[:1].upper() + text[1:]


# ---------------------------------------------------------------------------
# Pieces, in the panel's classes
# ---------------------------------------------------------------------------

def field_value(field, p):
    """One field from project.fields as the <dd>'s html (renderField)."""
    if field.get("kind") == "link":
        body = f'<a href="{e(field["value"])}" rel="noopener">View application</a>'
    else:
        body = e(field.get("value"))
    if field.get("label") == "Parking stalls" and is_num(p.get("units")) and p["units"] > 0:
        stalls = re.sub(r"[^\d.]", "", str(field.get("value") or ""))
        if stalls and float(stalls) >= 0:
            per = float(stalls) / p["units"]
            body += f" · {js_fixed(per, 2) if per < 10 else round(per)} per home"
    note = ""
    if field.get("label") == "Housing units":
        n = units_note(p)
        if n:
            note = f'<small class="prov">{est(n[0]) + " " if n[1] else ""}{e(n[0])}</small>'
    if field.get("label") == "Building type" and p.get("buildingTypeInferred"):
        note = '<small class="prov">Worked out from permit descriptions and home counts</small>'
    if field.get("label") == "Stage" and stage_inferred(p):
        note = f'<small class="prov">{est()} From trade permits; the city’s public records don’t include inspections</small>'
    if not note and field.get("source"):
        note = f'<small class="prov">From the {e(field["source"])}</small>'
    return body + note


# Who's behind it, in order. Owner and Builder only appear when no developer
# is listed (owners.py, issue 157).
PEOPLE = ("Developer", "Owner", "Builder", "Owner and builder", "Architect")


def spec_section(sid, title, rows, extra="", summary="", figure=""):
    """One section: heading, an optional one-sentence summary (and a small
    figure under it), rows, extras."""
    body = "".join(f"<dt>{e(LABELS.get(dt, dt))}</dt><dd>{dd}</dd>" for dt, dd in (r for r in rows if r))
    if not body and not extra:
        return ""
    return (f'<section class="psec" id="{sid}" aria-labelledby="h-{sid}">'
            f'<h2 class="psec__hed" id="h-{sid}">{e(title)}</h2>'
            f'{f"<p class=\"psec__dek\">{summary}</p>" if summary else ""}{figure}'
            f'{f"<dl class=\"specs\">{body}</dl>" if body else ""}{extra}</section>')


def section_sources(names):
    return f'<p class="source psec__src">Sources: {"; ".join(names)}.</p>' if names else ""


def timeline(p):
    items = []
    for m in p.get("milestones") or []:
        items.append(f'<li{" class=\"is-est\"" if m.get("estimated") else ""}>'
                     f'<time datetime="{e(m.get("date"))}">{e(ap_date(m.get("date")))}</time> '
                     f'<span>{link_numbers(m.get("label"), p)}{" " + est() if m.get("estimated") else ""}</span></li>')
    if p.get("statusUpdated"):
        mark = ""
        if stage_inferred(p) or not p.get("stageSinceExact"):
            mark = " " + est(EST_TITLE if stage_inferred(p) else "This date comes from permit records, not from a build that saw the change happen.")
        items.append(f'<li class="is-now" style="--stage:{project_css(p)}">'
                     f'<time datetime="{e(p["statusUpdated"])}">{e(ap_date(p["statusUpdated"]))}</time> '
                     f'<span>{e(STALL_LABEL[branding.stalled_kind(p)["from"]] if p.get("status") == "Stalled" else stage_label(p.get("status")))}{mark} <em>(current stage)</em></span></li>')
    if not items:
        return ""
    srtc = ", and finish dates from the Spokane Regional Transportation Council" if any(x.get("finaled") for x in p.get("permits") or []) else ""
    return ('<section class="timeline" aria-label="Timeline"><h3 class="timeline__hed">Timeline</h3>'
            f'<ol>{"".join(items)}</ol>'
            f'<p class="timeline__note">Dates come from the city’s permit records{srtc}. <span class="est">est.</span> marks an estimate. '
            '<a href="/about#h-limits">What the records can’t tell us</a></p></section>')


# Glossary ids for permit kinds and statuses: the same as glossary.js's KIND
# and permitStatus(), so the permits table links its terms on the page and in
# the panel's Full details (issue 164).
GLOSS_KIND = {
    "Pre-Development Conference": "pre-development-conference", "SEPA Review": "sepa",
    "Design Review Board": "design-review", "Commercial Change of Use": "change-of-use",
    "Private Development": "private-development", "Final Short Plat": "short-plat",
    "Boundary Line Adjustment": "lot-line-adjustment", "Grading Permit": "grading",
}


def gloss_status(s):
    v = (s or "").lower()
    for start, gid in (("co final", "co-final"), ("final", "finaled"), ("issued", "issued"),
                       ("plan review approved", "plan-review-approved"), ("plan review", "plan-review"),
                       ("revisions", "revisions-required"), ("recording", "recording")):
        if v.startswith(start):
            return gid
    return {"completed": "finaled", "pending": "pending", "closed": "closed"}.get(v, "")


def permit_kind(t):
    return PERMIT_KIND.get(t) or ((t[:1].upper() + t[1:].lower()) if t else "")


PERMITS_SHOWN = 5


DOC_SOURCES = {     # label, glossary entry, how the source line names it
    "he": ("Hearing Examiner", "hearing-examiner", "Hearing Examiner decisions"),
    "landuse": ("Land-use review", "", "land-use project pages"),
    "drb": ("Design Review Board", "design-review", "Design Review Board records"),
    "sepa": ("Environmental review (SEPA)", "sepa", "SEPA review pages"),
}


def doc_date(d):
    """Sept. 4, 2025 for a full date; 2024 when the city gives only the year."""
    d = d or ""
    return ap_date(d) if re.match(r"^\d{4}-\d{2}-\d{2}", d) else (d if re.match(r"^\d{4}$", d) else "")


def city_docs(p):
    """Groups of city documents (citydocs.py, issue 290), with the SEPA
    checklists (sepa.py, issue 156) among them. Only https links."""
    ok = lambda u: bool(re.match(r"^https://", u or ""))
    groups = []
    for g in p.get("cityDocs") or []:
        docs = [d for d in g.get("docs") or [] if ok(d.get("url"))]
        if g.get("source") in DOC_SOURCES and docs:
            groups.append(dict(g, docs=docs))
    for x in p.get("sepa") or []:
        if ok(x.get("checklist")):
            groups.append({"source": "sepa", "record": x.get("record") or "",
                           "docs": [{"title": "Environmental checklist", "url": x["checklist"], "date": ""}]})
    return groups


def docs_summary(groups):
    """One sentence on the newest decision or review, if there is one."""
    for g in groups:
        when = next((doc_date(d.get("date")) for d in g["docs"] if re.search(r"decision", d.get("title") or "", re.I) and d.get("date")), "")
        on = f" on {when}" if when and len(when) > 4 else f" in {when}" if when else ""
        if g["source"] == "he" and when:
            return f"The Hearing Examiner issued a decision on it{on}."
        if g["source"] == "landuse" and when:
            return f"The city issued a land-use decision on it{on}."
        if g["source"] == "drb" and g["docs"][0].get("date"):
            return f"The Design Review Board reviewed it in {e(g['docs'][0]['date'][:4])}."
    return ""


def docs_section(p):
    """City documents: one group per source, each document a link to the city’s copy."""
    groups = city_docs(p)
    if not groups:
        return ""
    out = []
    for g in groups:
        label, gid, _ = DOC_SOURCES[g["source"]]
        record = f" <span>· {e(g['record'])}</span>" if g.get("record") else ""
        page = ""
        if re.match(r"^https://", g.get("page") or ""):
            n = g.get("count") or 0
            page = (f'<a href="{e(g["page"])}" rel="noopener">City project page'
                    f'{", " + plural(n, "document", "documents") if n > 1 else ""}&nbsp;↗</a>')
        rows = "".join(
            f'<li><span><a href="{e(d["url"])}" rel="noopener">{e(d.get("title") or "Document")}&nbsp;↗</a> <span class="pdocs__pdf">PDF</span></span>'
            + (f'<time datetime="{e(d["date"])}">{e(doc_date(d["date"]))}</time>' if doc_date(d.get("date")) else "") + "</li>"
            for d in g["docs"])
        out.append(f'<h3 class="pdocs__grp"><span>{gloss(gid, e(label))}{record}</span>{page}</h3><ul class="pdocs">{rows}</ul>')
    names = [DOC_SOURCES[s][2] for s in DOC_SOURCES if any(g["source"] == s for g in groups)]
    names = names[0] if len(names) == 1 else ", ".join(names[:-1]) + (", and " if len(names) > 2 else " and ") + names[-1]
    src = (f'<p class="source psec__src">Links to the City of Spokane’s {names}, matched to this project by record number, '
           'parcel or name and checked every morning. The documents open on the city’s site.</p>')
    return spec_section("documents", "City documents", [], "".join(out) + src, docs_summary(groups))


def permit_rank(x):
    """Building permits first (they say the most about a project), then newest."""
    t = (x.get("type") or "").lower()
    return (0 if "building" in t else 1, "".join(chr(0x10FFFF - ord(c)) for c in (x.get("opened") or "")))


def permit_link(number, url=""):
    """A permit number, linked to its record in the city's permit portal when
    the record's address is known; otherwise plain (see search_note)."""
    return f'<a href="{e(url)}" rel="noopener">{e(number)}</a>' if url else e(number)


def search_note(missing, total):
    """Under a permit list with numbers that have no direct link: where to
    look them up. Empty when every number links."""
    if not missing:
        return ""
    whose = ("this permit’s record" if total == 1 else "these permits’ records" if missing == total
             else f"{missing} of these permits’ records")
    it = "it" if missing == 1 else "them"
    return (f'<p class="source">No direct link to {whose}. Search for {it} on the '
            f'<a href="{e(cr.ACA_SEARCH)}" rel="noopener">city’s permit portal</a>.</p>')


# A permit number in running text: building and trade (B2512951BLDR), pre-app
# (B25M0055PDEV), engineering (P2601316WARE), land use (Z25-421BLA, Z24-329CUP3),
# incentive (D26-043INCT) and project (PROJ-26-0035) numbers.
PERMIT_NUMBER = re.compile(r"\b(?:[BP]\d{2}M?\d{4,5}[A-Z]{3,4}|Z\d{2}-\d{3}[A-Z]{2,5}\d?|D\d{2}-\d{3}[A-Z]{3,4}|PROJ-\d{2}-\d{4})\b")


def link_numbers(text, p=None):
    """Escaped text with each permit number the project has a record link for
    linked (descriptions, timeline and What changed lines)."""
    known = {x.get("id"): x.get("url") for x in (p or {}).get("permits") or []}
    return PERMIT_NUMBER.sub(lambda m: permit_link(m.group(0), known.get(m.group(0), "")), e(text))


def permits_table(p):
    rows = sorted(p.get("permits") or [], key=permit_rank)
    if not rows:
        return ""
    def tr(x):
        num = permit_link(x.get("id"), x.get("url"))
        kind = gloss(GLOSS_KIND.get(x.get("type")), e(permit_kind(x.get("type")))) if x.get("type") else "—"
        when = f'<time datetime="{e(x["opened"])}">{e(ap_date(x["opened"]))}</time>' if x.get("opened") else "—"
        status = gloss(gloss_status(x.get("status")), e(x["status"])) if x.get("status") else "—"
        return (f'<tr><th scope="row">{num}<small class="ptable__kind">{kind}</small></th>'
                f'<td class="ptable__date">{when}</td><td>{status}</td></tr>')
    head = '<thead><tr><th scope="col">Permit and kind</th><th scope="col">Filed</th><th scope="col">Status</th></tr></thead>'
    first, rest = rows[:PERMITS_SHOWN], rows[PERMITS_SHOWN:]
    more = ""
    if rest:
        more = (f'<details class="ptable__all"><summary>All {len(rows)} permits</summary><div class="tablewrap"><table class="ptable">'
                f'<caption class="visually-hidden">The other {len(rest)} permits</caption>{head}'
                f'<tbody>{"".join(tr(x) for x in rest)}</tbody></table></div></details>')
    return ('<div class="permitsbox" id="permits"><h3 class="psec__sub">Permits</h3><div class="tablewrap"><table class="ptable">'
            f'{head}<tbody>{"".join(tr(x) for x in first)}</tbody></table></div>{more}'
            f'{search_note(sum(not x.get("url") for x in rows), len(rows))}'
            '<p class="source">Source: City of Spokane permit records. Status is the city’s own word; finaled permits carry no date in the public records.</p></div>')


def months_between(a, b):
    """Whole months from ISO date a to ISO date b (b later)."""
    ya, ma, da = (int(x) for x in a[:10].split("-"))
    yb, mb, db = (int(x) for x in b[:10].split("-"))
    return (yb - ya) * 12 + (mb - ma) - (1 if db < da else 0)


def span_words(months):
    """'7 months', 'a year', '2 years and 3 months', 'less than a month'."""
    if months < 1:
        return "less than a month"
    y, m = divmod(months, 12)
    parts = [("a year" if y == 1 else f"{y} years") if y else "", ("a month" if m == 1 else f"{m} months") if m else ""]
    return " and ".join(x for x in parts if x)


def progress_summary(p, today=""):
    """One sentence on how long things have taken, from the first permit filed.
    Only when both dates are known and the gap is worth saying."""
    filed, since, status = first_filed(p), p.get("statusUpdated") or "", p.get("status")
    if not filed or status in ("Pre-Application", "Stalled", None):
        return ""
    about = "about " if stage_inferred(p) or not p.get("stageSinceExact") else ""
    if status == "Applied":
        if not today or today < filed:
            return ""
        gap = months_between(filed, today)
        if gap < 1:
            return ""
        return f"In the city’s permit process for {span_words(gap)} so far."
    if not since or since < filed or months_between(filed, since) < 1:
        return ""
    gap = span_words(months_between(filed, since))
    lead = {"Approved": "Approved", "Under Construction": "Construction started", "Complete": "Finished"}.get(status)
    if not lead:
        return ""
    if stage_inferred(p) and status == "Under Construction":
        lead = "Construction likely started"
        about = "about "
    return f"{lead} {about}{gap} after the first permit was filed."


def site_summary(p):
    """'A 0.49-acre site zoned Office Retail, with a single-family home on it now.'"""
    acres = p.get("acres")
    size = ""
    if is_num(acres) and acres > 0:
        a = js_fixed(acres, 2) if acres < 1 else js_fixed(acres, 1) if acres < 10 else str(round(acres))
        size = f"{a}-acre"
    zone = p.get("zoneName")
    what = SITE_WORDS.get(p.get("siteUse") or "")
    if sum(bool(x) for x in (size, zone, what)) < 2:
        return ""
    text = f"A {size + ' ' if size else ''}site{' zoned ' + zone if zone else ''}"
    if what:
        when = "before construction" if p.get("siteUseWhen") == "before" else "now"
        text += f", with {what} on it {when}" if what != "vacant land" else (", vacant before construction" if when != "now" else ", now vacant")
    return e(text + ".")


CHANGES_SHOWN = 5


def changes_list(lines, since="", p=None):
    """'What changed': dated lines from changes.py, newest first; five shown,
    the rest folded."""
    if not lines:
        return ""
    # Several permits on one day read as one line: "5 building permits issued".
    grouped, seen = [], {}
    for d, t in lines:
        base = re.sub(r" \([A-Z0-9]+\)$", "", t)
        key = (d, base)
        if key in seen:
            grouped[seen[key]][2] += 1
        else:
            seen[key] = len(grouped)
            grouped.append([d, t, 1, base])
    lines = []
    for d, t, n, base in grouped:
        if n > 1:
            words = re.sub(r"\bpermit\b", "permits", base[:1].lower() + base[1:], count=1)
            t = f"{n} {words}" if words != base[:1].lower() + base[1:] else f"{base} ({n})"
        lines.append((d, t))
    def li(d, t):
        return f'<li><time datetime="{e(d)}">{e(ap_date(d))}</time> <span>{link_numbers(t, p)}</span></li>'
    first, rest = lines[:CHANGES_SHOWN], lines[CHANGES_SHOWN:]
    more = (f'<details class="ptable__all"><summary>All {len(lines)} changes</summary><ul class="pchanges">'
            f'{"".join(li(d, t) for d, t in rest)}</ul></details>') if rest else ""
    note = (f'<p class="source">Changes the site’s daily check has seen since {e(ap_date(since))}; '
            'permit filing and issue dates come from the city’s records.</p>') if since else ""
    return ('<div class="changesbox" id="changes"><h3 class="psec__sub">What changed</h3>'
            f'<ul class="pchanges">{"".join(li(d, t) for d, t in first)}</ul>{more}{note}</div>')


def county_parcel_url(pid):
    return f"https://cp.spokanecounty.org/scout/propertyinformation/Summary.aspx?PID={quote(pid)}"


def homes_per_acre(x):
    return comma(round(x)) if x >= 10 else js_fixed(x, 1)


def atlas_link(p):
    """The Zoning Atlas at this lot (issue 298): what zoning allows here, in 3D."""
    if not (is_num(p.get("lat")) and is_num(p.get("lng"))):
        return ""
    return f'<a class="scout" href="/atlas?ll={p["lng"]:.6f},{p["lat"]:.6f}">What zoning allows here (Zoning Atlas) →</a>'


def site_rows(p):
    rows = []
    if p.get("parcelId"):
        pid = p["parcelId"]
        more = len(p.get("parcels") or []) - 1
        rows.append(("Parcel", e(pid) + (f" and {more} more" if more > 0 else "")
                     + (f'<a class="scout" href="{e(county_parcel_url(pid))}" rel="noopener">County property record (SCOUT) ↗</a>'
                        if re.match(r"^\d{5}\.\d{4}$", pid) else "")))
    if p.get("zone"):
        rows.append(("Zoning", e(f"{p['zone']}{' · ' + p['zoneName'] if p.get('zoneName') else ''}") + atlas_link(p)))
    acres = p.get("acres")
    if is_num(acres) and acres > 0:
        a = js_fixed(acres, 2) if acres < 1 else js_fixed(acres, 1) if acres < 10 else str(round(acres))
        lots = f" across {len(p['parcels'])} parcels" if len(p.get("parcels") or []) > 1 else ""
        rows.append(("Lot size", f"{e(a)} {'acre' if float(a) == 1 else 'acres'}{e(lots)}"))
        if is_num(p.get("homesPerAcre")) and p["homesPerAcre"] > 0:
            rows.append(("Density", f'{homes_per_acre(p["homesPerAcre"])} {gloss("homes-per-acre", "homes per acre")}'))
    if p.get("reformEnabled"):
        rows.append(("Zoning reform", reform_line(p)))
    if p.get("siteUse"):
        rows.append(("Before construction" if p.get("siteUseWhen") == "before" else "On the site now", e(p["siteUse"])))
    if is_num(p.get("landValue")) and p["landValue"] > 0:
        per = f" · {money(p['landValue'] / acres, True)} an acre" if is_num(acres) and acres > 0 else ""
        year = f"{p['landValueYear']} " if p.get("landValueYear") else ""
        rows.append(("Land value", f'{money(p["landValue"])}{per}<small class="prov">The county’s {year}assessment of the land alone, not the buildings</small>'))
    s = p.get("lastSale")
    if len(sale_rows(p)) < 2 and isinstance(s, dict) and is_num(s.get("price")) and s["price"] > 0:
        of = s.get("of") or 1
        scope = ""
        if of > 1:
            scope = (f" (all {of} parcels, in one sale)" if s.get("parcels") == of
                     else f" ({'one' if s.get('parcels') == 1 else s.get('parcels')} of {of} parcels)")
        rows.append(("Last sale", e(f"{money(s['price'])} on {ap_date(s.get('date'))}{scope}")))
    return rows


_OLD_RULES = None


def old_rules():
    global _OLD_RULES
    if _OLD_RULES is None:
        _OLD_RULES = reform.load()
    return _OLD_RULES


OLD_ZONE_NAME = {"RSF": "RSF (single-family)", "RTF": "RTF (two-family)", "RMF": "RMF (multifamily)"}
OLD_CAP = {"RSF": 10, "RTF": 20, "RMF": 30}


def oxford(items):
    return items[0] if len(items) == 1 else f"{items[0]} and {items[1]}" if len(items) == 2 else f"{', '.join(items[:-1])}, and {items[-1]}"


def reform_line(p):
    """Why the old code (July 2022) would not have allowed this project (issue 295)."""
    rules = old_rules()
    lead = f'<b>{gloss("zoning-reform", "Enabled by zoning reform.")}</b>'
    found = p.get("reformRules") or []
    old = rules["oldZone"].get(p.get("zoneBase") or "")
    if not found or not old:
        return f"{lead} Under the zoning code before the 2022 reforms, it could not have been built by right."
    said = []
    if "type" in found:
        if p.get("buildingType") == "Townhomes":
            said.append(f"no more than {'two' if old == 'RSF' else 'eight'} attached houses in a row")
        elif old == "RSF":
            said.append("no duplexes or larger buildings")
        else:
            said.append("no buildings of three or more homes")
    if "density" in found:
        hpa = p.get("homesPerAcre")
        here = f" (this one has {homes_per_acre(hpa)})" if is_num(hpa) and hpa > 0 else ""
        said.append(f"no more than {OLD_CAP[old]} homes an acre{here}")
    if "height" in found:
        said.append(f"buildings no taller than 35 feet (this one has {p['stories']} stories)")
    cites = sorted({rules["rules"][r]["cite"].replace(" (2022)", "") for r in found})
    return (f"{lead} Before the 2022 reforms this lot was zoned {e(OLD_ZONE_NAME.get(old, old))}, which allowed "
            f"{e(oxford(said))}.<small class=\"prov\">{e('; '.join(cites))}, as of July 2022</small>")


def sale_rows(p):
    return [s for s in p.get("sales") or [] if isinstance(s, dict) and is_num(s.get("price")) and s["price"] > 0 and s.get("date")]


def value_rows(p):
    return [v for v in p.get("values") or [] if isinstance(v, dict) and isinstance(v.get("year"), int) and is_num(v.get("total"))]


def parcel_history(p):
    """The sales and assessed-value tables under The site, shown when there
    are two or more of each (one sale stays a "Last sale" row)."""
    out = ""
    sales = sale_rows(p)
    if len(sales) >= 2:
        def scope(s):
            of, n = s.get("of") or 1, s.get("parcels") or 1
            return "" if of < 2 or n == of else f'<small class="prov">{"one" if n == 1 else n} of {of} parcels</small>'
        body = "".join(f'<tr><th scope="row">{e(ap_date(s["date"]))}{scope(s)}</th><td>${comma(round(s["price"]))}</td></tr>'
                       for s in sales)
        out += ('<div class="histbox" id="sales"><h3 class="psec__sub">Sales</h3>'
                '<table class="ttable"><thead><tr><th scope="col">Date</th><th scope="col">Price</th></tr></thead>'
                f'<tbody>{body}</tbody></table>'
                '<p class="source">Sales of $1,000 or more recorded with Spokane County, whose online sales records '
                'start in 2015.</p></div>')
    values = value_rows(p)
    if len(values) >= 2:
        land = all(is_num(v.get("land")) and v["land"] <= v["total"] for v in values)
        def cells(v):
            t = round(v["total"])
            if not land:
                return f'<td><b class="num">${comma(t)}</b></td>'
            lv = round(v["land"])
            return f'<td>${comma(lv)}</td><td>${comma(t - lv)}</td><td><b class="num">${comma(t)}</b></td>'
        head = ('<th scope="col">Land</th><th scope="col">Buildings</th>' if land else "") + '<th scope="col">Total</th>'
        body = "".join(f'<tr><th scope="row">{v["year"]}</th>{cells(v)}</tr>' for v in values)
        out += ('<div class="histbox" id="assessed"><h3 class="psec__sub">Assessed value</h3>'
                f'<table class="ttable"><thead><tr><th scope="col">Tax year</th>{head}</tr></thead><tbody>{body}</tbody></table>'
                '<p class="source">The county assessor’s market value for each tax year, from SCOUT. '
                'The value for a tax year is set the year before.</p></div>')
    return out


def tract_figure(key, v):
    if key == "medianRent":
        return f"${comma(round(v))}"
    pct = round(v * 100)
    if key == "popChange":
        return f"{'+' if pct > 0 else '−' if pct < 0 else ''}{abs(pct)}%"
    return f"{pct}%"


def tract_table(p):
    t = p.get("tractFacts")
    if not isinstance(t, dict) or not t.get("rows") or not re.match(r"^\d{11}$", p.get("tract") or ""):
        return ""
    rows = [(k, label) for k, label in TRACT_ROWS if isinstance(t["rows"].get(k), dict) and is_num(t["rows"][k].get("tract"))]
    if not rows:
        return ""
    has_city = any(is_num(t["rows"][k].get("city")) for k, _ in rows)
    body = "".join(
        f'<tr><th scope="row">{e(label)}</th><td><b class="num">{tract_figure(k, t["rows"][k]["tract"])}</b></td>'
        + (f'<td>{tract_figure(k, t["rows"][k]["city"]) if is_num(t["rows"][k].get("city")) else "—"}</td>' if has_city else "")
        + "</tr>" for k, label in rows)
    return (f'<div class="tractbox"><h3 class="psec__sub">{gloss("census-tract", e(tract_name(p["tract"])))}{" and Spokane" if has_city else ""}</h3>'
            '<table class="ttable"><thead><tr><th scope="col"><span class="visually-hidden">Measure</span></th><th scope="col">This tract</th>'
            f'{"<th scope=\"col\">Spokane</th>" if has_city else ""}</tr></thead><tbody>{body}</tbody></table></div>')


def neighborhood_rows(p, links):
    rows = []
    if p.get("neighborhoodCouncil"):
        rows.append(("Neighborhood council", links.hood(p["neighborhoodCouncil"])))
    if p.get("councilDistrict"):
        rows.append(("Council district", links.district(p["councilDistrict"])))
    m = p.get("transitMiles")
    if is_num(m):
        dist = "Under 0.1 mile" if m < 0.1 else f"{js_fixed(m, 1)} {'mile' if js_fixed(m, 1) == '1.0' else 'miles'}"
        r = p.get("transitRoutes") or []
        routes = f" ({'route' if len(r) == 1 else 'routes'} {', '.join(r)})" if r else ""
        rows.append(("Frequent transit", e(f"{dist} to {p.get('transitStop') or 'the nearest frequent stop'}{routes}")))
    if p.get("walk"):
        rows.append(("10-minute walk", f'{e(walk_line(p["walk"]))}<small class="prov">Within ½ mile in a straight line; walking routes are longer. From OpenStreetMap, which can miss places.</small>'))
    if re.match(r"^\d{11}$", p.get("tract") or "") and not tract_table(p):
        rows.append(("Census tract", gloss("census-tract", e(tract_name(p["tract"])))))
    return rows


def designation_tags(p, meta=None, today=""):
    meta = meta or {}
    tags = []

    def tag(gid, term, rest, color):
        tags.append(f'<li style="--tag:var({color})">{gloss(gid, e(term))}{f" <span>{e(rest)}</span>" if rest else ""}</li>')
    if p.get("reformEnabled"):
        tag("zoning-reform", "Enabled by zoning reform", "2022–24 reforms", "--chart")
    if p.get("historicDistrict"):
        tag("local-historic-district", "Historic district", p["historicDistrict"], "--line-historic")
    has_mfte = any(x["program"] == "mfte" and x.get("status") != "applied" for x in incentives_of(p))
    if p.get("mfteArea") == "STIA" and not has_mfte:
        tag("mfte", "MFTE-eligible: 8, 12 or 20 years", "Targeted Investment Area", "--line-mfte")
    if p.get("mfteArea") == "AHEA" and not has_mfte:
        tag("mfte", "MFTE-eligible: 12 or 20 years", "Affordable Housing Emphasis Area", "--line-mfte")
    if p.get("oz2") is True:
        tag("opportunity-zone", "In an Opportunity Zone", "from Jan. 1, 2027" if (today or "") < "2027-01-01" else "", "--line-oz")
    if p.get("qct") is True:
        year = (meta.get("qct") or {}).get("year")
        tag("qualified-census-tract", "In a Qualified Census Tract", f"HUD, {year}" if year else "HUD", "--line-qct")
    if p.get("wui"):
        tag("wui", f"In the {WUI_WORDS.get(p['wui'], WUI_WORDS['wui'])}", "", "--line-wui")
    fire = p.get("fireHazard")
    if is_num(fire) and fire >= 2:
        draft = (meta.get("wildfire-hazard") or {}).get("draft") is not False
        tag("wildfire-hazard", "Wildfire hazard", f"{FIRE_LEVELS[int(fire)]}{' (draft map)' if draft else ''}", f"--fire-{int(fire) + 1}")
    return f'<ul class="ptags" aria-label="Designated areas">{"".join(tags)}</ul>' if tags else ""


def incentive_tags(p):
    items = incentives_of(p)
    if not items:
        return ""
    return ('<ul class="itags" aria-label="Incentives">' + "".join(
        f'<li class="no-num{" is-applied" if x.get("status") == "applied" else ""}" style="--inc:var({INCENTIVES[x["program"]]["color"]})">'
        f'{gloss(INCENTIVES[x["program"]]["gloss"], e(incentive_name(x)))}{" <span>applied</span>" if x.get("status") == "applied" else ""}</li>'
        for x in items) + "</ul>")


def incentive_rows(p):
    rows = []
    for x in incentives_of(p):
        inc = INCENTIVES[x["program"]]
        what = (f"{inc['gives']}{' ' + MFTE_TERMS[x['term']] if x.get('term') in MFTE_TERMS else ''}."
                if x["program"] == "mfte" else f"{inc['gives']}.")
        homes = f" for {plural(x['units'], 'home', 'homes')}" if x.get("units") else ""
        if x.get("status") == "applied":       # an application in the city's permit portal (issue 158)
            on = f" {e(ap_date(x['date']))}" if x.get("date") else ""
            rec = f" (permit portal record {e(x['record'])})" if x.get("record") else ""
            when = (f"Applied for its final certificate{on}{rec}." if x.get("stage") == "final"
                    else f"Applied{on}{rec}. No council approval on record yet.")
        elif x.get("status") == "final":
            done = "Final certificate issued" if x["program"] == "mfte" else "Completed under the program"
            when = f"{done}{' ' + e(ap_date(x['finalDate'])) if x.get('finalDate') else ''}."
        else:
            when = f"Council approved its contract{homes}{' on ' + e(ap_date(x['date'])) if x.get('date') else ''}."
        link = f' <a href="{e(x["url"])}" rel="noopener">Source</a>' if re.match(r"^https?://", x.get("url") or "", re.I) else ""
        rows.append((incentive_name(x), f"{e(what)} {when}{link}"))
    return rows


def news_section(p):
    """Your links (`news`) and the automatic ones (`newsAuto`, news_links.py, #15),
    Spokane Rising columns first, then newest first."""
    ok = lambda n: isinstance(n, dict) and re.match(r"^https?://", n.get("url") or "", re.I)
    hand = [n for n in p.get("news") or [] if ok(n)]
    auto = [n for n in p.get("newsAuto") or [] if ok(n)]
    items = sorted(hand + auto, key=lambda n: n.get("date") or "", reverse=True)
    items.sort(key=lambda n: not n.get("column"))
    if not items:
        return ""
    lis = []
    for n in items:
        host = re.sub(r"^www\.", "", re.sub(r"^https?://([^/]+).*$", r"\1", n["url"]))
        # A picture for every story: its share image when it shows this
        # project, else a tile with the story's date, set in type.
        img = n.get("image") if re.match(r"^https://", n.get("image") or "") else ""
        d = re.match(r"^(\d{4})-(\d{2})-(\d{2})", n.get("date") or "")
        tile = (f'<span class="pnews__mon">{e(AP_MONTHS[int(d.group(2)) - 1].rstrip("."))}</span>'
                f'<span class="pnews__day">{int(d.group(3))}</span><span class="pnews__yr">{d.group(1)}</span>') if d else e(n.get("outlet") or host)
        # The date tile already says when, so the line under the headline doesn't.
        meta = " · ".join(e(x) for x in [n.get("outlet"), ap_date(n.get("date")) if n.get("date") and (img or not d) else ""] if x)
        art = (f'<img src="{e(img)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer"><span class="pnews__tile" hidden>{tile}</span>' if img
               else f'<span class="pnews__tile">{tile}</span>')
        lis.append(f'<li class="pnews__item"><a class="pnews__art" href="{e(n["url"])}" rel="noopener" tabindex="-1" aria-hidden="true">{art}</a>'
                   f'<div class="pnews__text">{"<span class=\"pnews__col\">Spokane Rising</span>" if n.get("column") else ""}'
                   f'<a href="{e(n["url"])}" rel="noopener">{e(n.get("headline") or n.get("outlet") or host)}&nbsp;↗</a>'
                   f'{f"<small>{meta}</small>" if meta else ""}</div></li>')
    src = '<p class="source psec__src">Some links found automatically from local news outlets.</p>' if auto else ""
    return ('<section class="psec" id="news" aria-labelledby="h-news"><h2 class="psec__hed" id="h-news">In the news</h2>'
            f'<ul class="pnews">{"".join(lis)}</ul>{src}</section>')


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def key_numbers(p, rank=None):
    """Homes, stories, then the pipeline rank or else the distance to frequent
    transit: the same three as the map's panel (app.js statStrip)."""
    stats = []
    if is_num(p.get("units")) and p["units"] > 0:
        n = units_note(p)
        stats.append((comma(p["units"]), "home" if p["units"] == 1 else "homes", n[0] if n and n[1] else ""))
    stories = p.get("stories") if is_num(p.get("stories")) and p["stories"] > 0 else None
    if not stories:
        f = next((x for x in p.get("fields") or [] if x.get("label") == "Stories"), None)
        digits = re.sub(r"[^0-9.]", "", str(f.get("value") or "")) if f else ""
        try:
            stories = float(digits) if digits and float(digits) > 0 else None
        except ValueError:
            stories = None
    if stories:
        stories = int(stories) if float(stories).is_integer() else stories
        stats.append((comma(stories), "story" if stories == 1 else "stories", ""))
    m = p.get("transitMiles")
    if rank:
        n, tied, _, hood = rank
        stats.append((f"{'=' if tied else ''}{ordinal(n)}", f"largest in {hood}" if hood else "largest in the pipeline", ""))
    elif is_num(m):
        stats.append(("<0.1 mi" if m < 0.1 else f"{js_fixed(m, 1)} mi", "to frequent transit", ""))
    if not stats:
        return ""
    return '<dl class="pstats">' + "".join(
        f'<div class="pstat"><dt>{e(label)}</dt><dd><b class="num">{e(n)}</b>{" " + est(t) if t else ""}</dd></div>'
        for n, label, t in stats) + "</dl>"


# ---------------------------------------------------------------------------
# What usually happens next (issue 194, phase 3): the city's own record of how
# often projects at this stage move on, from data/stage-odds.json
# (stage_odds.py, rebuilt every morning). Shown only for groups of 30 or more.
# ---------------------------------------------------------------------------

ODDS_PATH = os.path.join("data", "stage-odds.json")
_odds = {}


def stage_odds(path=None):
    path = path or ODDS_PATH
    if path not in _odds:
        try:
            with open(path, encoding="utf-8") as handle:
                _odds[path] = json.load(handle)
        except (OSError, ValueError):
            _odds[path] = {}
    return _odds[path]


def odds_words(rate):
    """0.337 -> 'About 1 in 3'; under 0.1 -> 'Fewer than 1 in 10'."""
    if rate < 0.1:
        return "Fewer than 1 in 10"
    # The closest of the plain fractions (halves, thirds, quarters, fifths,
    # tenths); a percent when none is within three points.
    options = [(abs(rate - n / d), d, n) for d in (2, 3, 4, 5, 10) for n in range(1, d)]
    err, d, n = min(options)
    return f"About {n} in {d}" if err <= 0.03 else f"About {round(rate * 100)}%"


def odds_block(p, odds=None):
    odds = stage_odds() if odds is None else odds
    status, frm = p.get("status"), p.get("stalledFrom")
    pick = None
    if status == "Pre-Application":
        w = ((odds.get("preApplication") or {}).get("windows") or {}).get("2") or {}
        pick = (w, "housing proposals that meet with the city file for a building permit within two years",
                "housing pre-development conferences held since 2020", "var(--stage-1)")
    elif status == "Stalled" and frm == "Pre-Application":
        pick = (odds.get("stalledPreApplication") or {}, "housing proposals quiet this long later filed for a building permit",
                "housing proposals that went 18 months without a filing", "var(--stage-1)")
    elif status == "Applied":
        pick = ((odds.get("applied") or {}).get("issuedShare") or {}, "housing building permits filed in Spokane since 2020 were issued",
                "housing building permits filed since 2020", "var(--stage-2)")
    elif status == "Stalled":
        pick = (odds.get("stalledApplied") or {}, "housing permits that expired or were withdrawn was followed by a new permit on the same site",
                "housing building permits that expired or were withdrawn", "var(--stage-1)")
    if not pick:
        return ""
    group, words, base, color = pick
    rate = group.get("rate")
    if rate is None or not group.get("published"):
        return ""
    lead = odds_words(rate)
    # "About 1 in 4 … was followed": a single subject only after "1 in".
    if " was " in words and not re.search(r"\b1 in \d+$", lead):
        words = words.replace(" was ", " were ")
    pct = max(1, min(100, round(rate * 100)))
    return ('<div class="odds"><p class="odds__hed">What usually happens next</p>'
            f'<p class="odds__line">{e(lead)} {e(words)}.</p>'
            f'<div class="odds__bar" role="img" aria-label="{pct}%"><span style="width:{pct}%;background:{color}"></span></div>'
            f'<p class="odds__src">From {comma(group.get("n") or 0)} {e(base)}, in the City of Spokane’s permit records. '
            f'Updated daily. {gloss("stalled", "How stalling works")}</p></div>')


# ---------------------------------------------------------------------------
# Likely to open (issue 293): the delivery forecast from data/forecast.json
# (forecast.py, rebuilt every morning). Shown only where the project's own
# permit dates are known and the range is under three years wide.
# ---------------------------------------------------------------------------

FORECAST_PATH = os.path.join("data", "forecast.json")
_forecast = {}


def forecast(path=None):
    path = path or FORECAST_PATH
    if path not in _forecast:
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            data = {}
        data["byId"] = {r["id"]: r for r in data.get("projects") or []}
        _forecast[path] = data
    return _forecast[path]


def _day_number(iso):
    y, m, d = (int(x) for x in iso[:10].split("-"))
    return y * 365.25 + (m - 1) * 30.44 + d


def forecast_block(p, data=None):
    data = forecast() if data is None else data
    r = (data.get("byId") or {}).get(p.get("id"))
    if not r or not r.get("show") or not r.get("text") or p.get("status") not in ("Applied", "Approved", "Under Construction"):
        return ""
    t, now = r["text"], data.get("asOf") or ""
    if not now:
        return ""
    span = 3 * 365.25

    def at(iso):
        return max(0.0, min(100.0, 100 * (_day_number(iso) - _day_number(now)) / span))
    lo, mid, hi = at(r["p10"]), at(r["p50"]), at(r["p90"])
    year = int(now[:4])
    ticks = '<span>Today</span>' + "".join(
        f'<span style="left:{at(f"{y}-01-01"):.1f}%">{y}</span>' for y in range(year + 1, year + 4) if 8 < at(f"{y}-01-01") < 97)
    likely = t["likely"][0].upper() + t["likely"][1:]
    kind = "buildings of 5 or more homes" if r.get("group") == "5+" else "duplexes to fourplexes"
    if r.get("clock") == "review":
        line = (f"<b>{e(likely)}</b>, most likely, if its permit is issued, as {e(odds_words(r['chance']).lower())} are; "
                f"an 8 in 10 chance between {e(t['from'])} and {e(t['to'])}.")
        basis = f"how long {kind} have taken in Spokane from filing to permit, and from permit to final inspection, since 2024"
    else:
        line = f"<b>{e(likely)}</b>, most likely; an 8 in 10 chance it opens between {e(t['from'])} and {e(t['to'])}."
        basis = (f"how long {kind} have taken in Spokane from permit to final inspection since 2024, "
                 f"given this one’s permit was issued in {e(MONTHS[int(r['start'][5:7]) - 1])} {r['start'][:4]}")
    label = f"Likely to open {t['likely']}; 8 in 10 chance between {t['from']} and {t['to']}"
    return (f'<div class="odds forecast" style="--stage:{project_css(p)}"><p class="odds__hed">Likely to open</p>'
            f'<p class="odds__line">{line}</p>'
            f'<div class="forecast__axis" role="img" aria-label="{e(label)}"><span class="forecast__band" style="left:{lo:.1f}%;width:{hi - lo:.1f}%"></span>'
            f'<span class="forecast__dot" style="left:{mid:.1f}%"></span></div>'
            f'<div class="forecast__ticks" aria-hidden="true">{ticks}</div>'
            f'<p class="odds__src">From {basis}. Updated daily. <a href="/stats#forecast">All forecasts</a></p></div>')


def stage_since(p):
    """' since Nov. 3, 2026' for a state, ' Nov. 3, 2026' for an event
    (approved, complete): 'Approved July 27, 2026', not 'Approved since'."""
    if not p.get("statusUpdated"):
        return ""
    event = p.get("status") in ("Approved", "Complete")
    return f"{' ' if event else ' since '}{e(ap_date(p['statusUpdated']))}"


def homes_done(p):
    """("146 of 226", " homes finished, in 11 of 26 buildings") for a partly
    finished project (finals.py), or None. app.js says the same (homesDone())."""
    n, units = p.get("homesDone"), p.get("units")
    if p.get("status") != "Under Construction" or not n or not units or n >= units:
        return None
    done = p.get("buildingsDone")
    return f"{n:,} of {units:,}", " homes finished" + (f", in {done[0]:,} of {done[1]:,} buildings" if done else "")


QUIET_MONTHS = 6
SMALL = "zero one two three four five six seven eight nine".split()


def quiet_months(p, today=""):
    """Whole months since the city last filed anything here (issue 440), once
    it's been QUIET_MONTHS or more on a project that isn't finished; else 0.
    app.js says the same (quietMonths())."""
    last = p.get("lastFiling")
    if not last or p.get("status") == "Complete":
        return 0
    y, m, d = map(int, last.split("-"))
    ty, tm, td = map(int, (today or date.today().isoformat())[:10].split("-"))
    n = (ty - y) * 12 + tm - m - (td < d)
    return n if n >= QUIET_MONTHS else 0


def filing_line(p, today=""):
    """"Last city filing March 17, 2026. Quiet for nine months." A stalled
    project's stage already says it's quiet, so it gets only the date."""
    if not p.get("lastFiling") or p.get("status") == "Complete":
        return ""
    n = 0 if p.get("status") == "Stalled" else quiet_months(p, today)
    quiet = f" <b>Quiet for {SMALL[n] if n < 10 else n} months.</b>" if n else ""
    if not quiet and p["lastFiling"] == p.get("statusUpdated"):
        return ""   # the stage line above just gave this date
    return f'<p class="track__fresh">Last city filing {e(ap_date(p["lastFiling"]))}.{quiet}</p>'


def stage_track(p, today=""):
    # A stalled project shows how far it got, in its gray (issue 194).
    i = stage_index(p.get("stalledFrom") if p.get("status") == "Stalled" and p.get("stalledFrom") else p.get("status"))
    part = homes_done(p)
    spans = "".join(f'<span class="{"on" if j <= i and i < 5 else ""}"></span>' for j in range(4 if part else 5))
    if part:                       # the last bar fills by the share of homes finished
        spans += f'<span class="part" style="--done:{round(100 * p["homesDone"] / p["units"])}%"></span>'
    aria = branding.project_stage_label(p) + (", " + "".join(part) if part else "")
    mark = ""
    if stage_inferred(p) or (p.get("statusUpdated") and not p.get("stageSinceExact")):
        mark = " " + est(EST_TITLE if stage_inferred(p) else "This date comes from permit records, not from a build that saw the change happen.")
    since = stage_since(p)
    return (f'<div class="track" style="--stage:{project_css(p)}" role="img" aria-label="Stage: {e(aria)}">{spans}</div>'
            f'<p class="track__label"><b>{gloss(GLOSS_STAGE.get(p.get("status")), e(branding.project_stage_label(p)))}</b>{since}{mark}</p>'
            + (f'<p class="track__done"><b>{part[0]}</b>{part[1]}</p>' if part else "")
            + filing_line(p, today))


# ---------------------------------------------------------------------------
# The body of the page: everything the panel shows, in its order
# ---------------------------------------------------------------------------

class Links:
    """Where names link: pages that exist get links, others stay text."""
    def __init__(self, hoods=(), districts=(), who=None, slug=None):
        self.hoods, self.districts, self.who, self.slug = set(hoods), {str(d) for d in districts}, who or {}, slug

    def hood(self, name):
        s = self.slug(name)
        return f'<a href="/n/{e(s)}/">{e(name)}</a>' if s in self.hoods else e(name)

    def district(self, n):
        return f'<a href="/d/{e(n)}/">District {e(n)}</a>' if str(n) in self.districts else f"District {e(n)}"

    def person(self, s, name):
        n = self.who.get(s, 0)
        return (f'<a href="/by/{e(s)}/" data-who="{e(s)}">{e(name)}</a> <small class="prov">{n} projects</small>' if n > 1 else e(name))



SPARKLES = ('<svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="currentColor">'
            '<path d="M6.5 3c.5 3 2.5 5 5.5 5.5-3 .5-5 2.5-5.5 5.5C6 11 4 9 1 8.5 4 8 6 6 6.5 3z"/>'
            '<path d="M12.5 0c.25 1.5 1.25 2.5 2.75 2.75-1.5.25-2.5 1.25-2.75 2.75-.25-1.5-1.25-2.5-2.75-2.75C11.25 2.5 12.25 1.5 12.5 0z"/>'
            '<path d="M13 10.5c.2 1.1.9 1.8 2 2-1.1.2-1.8.9-2 2-.2-1.1-.9-1.8-2-2 1.1-.2 1.8-.9 2-2z"/></svg>')


def description_html(p):
    """The description; when an AI model rewrote the city's text (issue 204),
    a small "Tidied by AI" button under it opens a note and the city's own
    words (share.js does the toggling, on pages and in the map's panel)."""
    d = p.get("description")
    if not d:
        return ""
    city = p.get("descriptionCity")
    if not city or city == d:
        return f'<p class="pdesc">{link_numbers(d, p)}</p>'
    cid = "pdesc-city-" + re.sub(r"[^\w-]", "", str(p.get("id") or "x"))
    return (f'<p class="pdesc">{link_numbers(d, p)}</p>'
            f'<button type="button" class="aimark" aria-expanded="false" aria-controls="{cid}">{SPARKLES}Tidied by AI</button>'
            f'<div class="pdesc__city" id="{cid}" hidden>'
            '<p>An open-source AI model rewrote the city’s permit description in plain English. '
            'Automatic checks made sure it kept every number and added none; if it hadn’t, the city’s text would show instead. '
            '<a href="/about#notes">More in the data notes</a></p>'
            f'<p><span>The city’s text:</span> {link_numbers(city, p)}</p></div>')


def body(p, links, meta=None, built_at="", today="", extra=None):
    """The project's facts from the kicker's line down to the foot, as HTML.
    Returns (lead, sections, foot): the top block, the spec sections and the
    page foot, so the page can put the picture and buttons between them."""
    fields = {f.get("label"): f for f in p.get("fields") or []}
    used = set()

    def row(label):
        f = fields.get(label)
        if not f:
            return None
        used.add(label)
        return (label, field_value(f, p))

    def plain(label, text):
        return (label, e(text)) if text else None

    building_labels = ["Building type", "Housing units", "Stories", "Floor area", "Parking stalls", "Estimated cost"]
    building = [row(x) for x in building_labels]
    people = []
    for label in PEOPLE:
        r = row(label)
        if r:
            mine = [x for x in p.get("people") or [] if x.get("role") == label]
            if mine:
                r = (label, " / ".join(links.person(x.get("slug"), x.get("name")) for x in mine))
        people.append(r)

    site = site_rows(p)
    tags = designation_tags(p, meta, today)
    site_sources = [x for x in [
        "Spokane County Assessor" if p.get("parcelId") or (is_num(p.get("acres")) and p["acres"] > 0) or p.get("siteUse") or p.get("landValue") or p.get("lastSale") or p.get("values") else "",
        "City of Spokane zoning" if p.get("zone") else "",
        'designated areas from the sources listed in <a href="/about#h-sources">About</a>' if tags else "",
    ] if x]
    hood = neighborhood_rows(p, links)
    vintage = (p.get("tractFacts") or {}).get("vintage") if isinstance(p.get("tractFacts"), dict) else None
    hood_sources = [x for x in [
        "City of Spokane boundaries" if p.get("neighborhoodCouncil") or p.get("councilDistrict") else "",
        "Spokane Transit Authority schedules" if is_num(p.get("transitMiles")) else "",
        "© OpenStreetMap contributors" if p.get("walk") else "",
        ((f"U.S. Census Bureau ({e(vintage)} 5-year estimates; population change from the 2010 and 2020 Census; figures with wide margins of error left out)"
          if vintage else "U.S. Census Bureau") if re.match(r"^\d{11}$", p.get("tract") or "") else ""),
    ] if x]

    has_permits = bool(p.get("permits"))
    incentives = incentive_rows(p)
    if incentives:
        used.update(INCENTIVE_FIELDS)
    used.add("Source")
    if has_permits:
        used.add("Permit application")
    if not stage_inferred(p):
        used.add("Stage")
    progress = [
        row("Stage") if stage_inferred(p) else None,
        plain("First filed", ap_date(first_filed(p)) if first_filed(p) else ""),
        plain("Design review", p.get("drbFile")),
        None if has_permits else row("Permit application"),
        ("Permit numbers", ", ".join(e(n) for n in p["permitNumbers"])
         + f'<small class="prov">No direct links. Search on the <a href="{e(cr.ACA_SEARCH)}" rel="noopener">city’s permit portal</a>.</small>')
        if not has_permits and p.get("permitNumbers") else None,
    ]
    others = [row(f.get("label")) for f in p.get("fields") or []
              if f.get("label") not in used and f.get("label") not in building_labels + list(PEOPLE) + ["Stage"]]

    btype = p.get("buildingType")
    kicker = " · ".join(x for x in [
        gloss(GLOSS_TYPE.get(btype), e(btype)) if btype and btype != UNKNOWN_TYPE else "Housing project",
        gloss("middle-housing", "Middle housing") if p.get("middleHousing") else "",
    ] if x)

    doc = ""
    if p.get("docUrl"):
        thumb = (f'<img class="doc__thumb" src="{e(p["docThumb"])}" alt="" loading="lazy">' if p.get("docThumb")
                 else '<span class="doc__icon" aria-hidden="true">PDF</span>')
        pages_ = f'<small>{plural(p["docPages"], "page", "pages")} · PDF</small>' if p.get("docPages") else ""
        doc = (f'<a class="doc{" doc--thumb" if p.get("docThumb") else ""}" href="{e(p["docUrl"])}" rel="noopener">{thumb}'
               f'<span class="doc__text"><span>{e(p.get("docLabel") or "Document")}</span>{pages_}</span></a>')

    lead = {
        "kicker": kicker,
        "numbers": key_numbers(p, (extra or {}).get("rankKey")),
        "incentives": incentive_tags(p),
        "track": stage_track(p, today),
        "doc": doc,
        "description": description_html(p),
    }
    # Order (issue 164): the project's own story first, then the place, then news.
    sections = "".join([
        spec_section("building", "The building", building + others, summary=extra["rank"] if extra and extra.get("rank") else ""),
        spec_section("people", "Who’s behind it", people,
                     section_sources(["owner and builder from the City of Spokane’s permit reports and incentive contracts"])
                     if any(fields.get(x) for x in ("Owner", "Builder", "Owner and builder")) else ""),
        # Progress reads past to future: what happened, the permits, what
        # changed lately, then what usually happens next.
        spec_section("progress", "Progress", progress,
                     timeline(p) + permits_table(p) + changes_list((extra or {}).get("changes"), (extra or {}).get("since", ""), p) + odds_block(p),
                     extra["pace"] if extra and "pace" in extra else e(progress_summary(p, today)),
                     figure=forecast_block(p)),
        docs_section(p),
        spec_section("incentives", "Incentives", incentives,
                     '<p class="source psec__src">From City Council agendas, the Official Gazette and city reports. '
                     f'{gloss("incentives", "How incentives work")}.</p>') if incentives else "",
        news_section(p),
        # The site: the rows, the area tags, then the county's tables.
        spec_section("site", "The site", site, tags + parcel_history(p) + section_sources(site_sources), site_summary(p)),
        spec_section("neighborhood", "The neighborhood", hood, tract_table(p) + section_sources(hood_sources),
                     *((extra["hood"][0], extra["hood"][1]) if extra and extra.get("hood") else ("", ""))),
    ])

    origin = ("From the City of Spokane’s permit records, checked every morning." if p.get("autoAdded")
              else "From Spokane in Progress’s hand-kept list, with permit details from the City of Spokane’s records.")
    subject = f"Correction: {p.get('name')} ({p.get('id')})"
    mail_body = (f"Project: {p.get('name')}\nPage: https://projects.spokanerising.com/p/{p.get('id')}/\n"
                 f"{f'Data as of: {ap_date(built_at)}' + chr(10) if built_at else ''}\nWhat's wrong:\n\nWhat it should say:\n\nSource, if you have one:\n")
    mail = f"mailto:spokanerising@gmail.com?subject={quote(subject)}&body={quote(mail_body)}"
    srcs = [u for u in p.get("sourceUrls") or [] if re.match(r"^https?://", u or "", re.I)]
    sources = ""
    if srcs:
        sources = ('<div class="detail__sources">Sources<ul>' + "".join(
            f'<li><a href="{e(u)}" rel="noopener">{e(re.sub(r"^https?://", "", u)[:60])}</a></li>' for u in srcs) + "</ul></div>")
    checked = f" Last checked against city records {e(ap_date(p['lastVerified']))}." if p.get("lastVerified") else ""
    as_of = f"Data as of {e(ap_date(built_at))}. " if built_at else ""
    foot = ('<footer class="pfoot">'
            f'<p class="pfoot__fix">Something wrong or missing? <a href="{e(mail)}">Send a correction</a>.</p>'
            f'<p>{as_of}{e(origin)}</p>'
            f'<p class="detail__note">Compiled from public records, which can be incomplete or out of date. Confirm details with the City of Spokane before relying on them.{checked}</p>'
            f'{sources}</footer>')
    return lead, sections, foot
