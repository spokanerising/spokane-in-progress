"""Let the news check the records (issue 442).

When a story gives a home count, or says a project has started or opened, and
the site says something else, it goes to /admin/ > Needs you, "The news says
otherwise". Nothing on the site changes until Anthony picks one.

news.py calls claims() on each story it opens and keeps the result in
data/news-index.json: which address or name, which home counts, which stage.
Never the story's words. conflicts() then compares the matched stories with
projects.json and news.py writes data/news-conflicts.json.

It would rather miss a difference than raise a false one:
  - a claim belongs to a project only in the paragraph that names its address
    or name, and the next one if that carries on about it ("The project...")
    and the first gave no count; a different address outweighs a name;
  - a home count is a conflict only when none of the counts there is ours;
  - "will open" and "expected to" aren't openings;
  - only the newest story from the last year that says anything counts, and a
    stage only when it's further along than ours.
Standard library only.
"""
import re
from datetime import date, timedelta

DAYS = 365                # older stories describe older plans
WORDS = {w: n for n, w in enumerate("two three four five six seven eight nine ten eleven twelve".split(), 2)}
NUM = r"(\d{1,3}(?:,\d{3})|\d{1,4}|" + "|".join(WORDS) + r")"
KINDS = (r"(?:apartments?|homes|houses|townho(?:mes?|uses?)|condos?|condominiums?|dwellings?|residences|"
         r"(?:(?:apartment|housing|residential|dwelling|living|rental|townho(?:me|use)|multifamily|affordable)\s+)?units?)")
# "a 43-unit building", "43 units", "43 affordable apartments"; not "43 two-bedroom units",
# "units under 650 square feet" or "43% of units".
UNITS = re.compile(rf"(?<![\d.,$#-])\b{NUM}(?:-|\s+)(?:(?:new|total|affordable|market-rate|luxury|income-restricted|planned)\s+){{0,2}}{KINDS}\b", re.I)
# A count of something smaller or larger than the project.
PART = re.compile(r"\b(?:each|per building|phase|per floor|of which|of those|of them|citywide|city-wide|countywide|permits? (?:for|issued)|"
                  r"in the city|across the (?:city|county)|has (?:built|developed)|portfolio)\b", re.I)
NOT_YET = re.compile(r"\b(?:will|would|could|may|might|expect\w*|plan(?:s|ned|ning)?|propos\w*|hop(?:e|es|ing)|aims?|slated|scheduled|"
                     r"anticipat\w*|before|until|once|when|if|not|hasn['’]t|yet|set to|estimat\w*|by (?:the end|spring|summer|fall|winter|next))\b", re.I)
OPEN = re.compile(r"\b(?:(?:is|are) (?:now )?(?:open|complete|completed|finished)\b|(?:has|have) (?:opened|been completed)|(?:was|were) completed|"
                  r"residents (?:have (?:begun|started) )?mov(?:ed|ing) in|tenants (?:have (?:begun|started) )?mov(?:ed|ing) in|"
                  r"held (?:a|its) (?:grand opening|ribbon[- ]cutting))", re.I)
STARTED = re.compile(r"\b(?:is|are) (?:now |currently )?under construction\b|\bbroke ground\b|\b(?:construction|work) (?:has |is )?(?:begun|began|started|under ?way|commenced)\b", re.I)
# A paragraph that carries on about the place the last one named.
GOES_ON = re.compile(r"(?:as planned|upon completion|it\b|plans call|the (?:project|building|complex|development|apartments?|townho(?:mes|uses)|units|"
                     r"(?:[\w-]+-(?:unit|story|square-foot),? )+))", re.I)
RANK = {"Pre-Application": 0, "Applied": 1, "Approved": 2, "Under Construction": 3, "Complete": 4}


def number(text):
    text = text.lower().replace(",", "")
    return WORDS.get(text) or int(text)


def unit_counts(text):
    """Home counts in a passage, leaving out sentences about a part of the project or the city."""
    out = set()
    for s in sentences(text):
        if not PART.search(s):
            out |= {number(m.group(1)) for m in UNITS.finditer(s)}
    return sorted(n for n in out if n > 1 and not 1900 <= n <= 2100)   # "2026 homes" is a year


def sentences(text):
    return re.split(r"(?<=[.!?”])\s+(?=[A-Z“])|\n", text)


def stage(text):
    """The furthest stage a passage says has happened, or ""."""
    found = ""
    for s in sentences(text):
        if NOT_YET.search(s):
            continue
        if OPEN.search(s):
            return "Complete"
        if STARTED.search(s):
            found = "Under Construction"
    return found


def claims(text, facts, names):
    """[{addresses, addressesNoDir, names, units, stage}] for the passages that
    name a place. facts: news.facts; names: known project names, in lower case."""
    paras, out = [x for x in (text or "").split("\n") if x.strip()], []

    def places(p):
        f, low = facts("", p), p.lower()
        return f["addresses"], f["addressesNoDir"], sorted(n for n in names if n in low)

    named = [places(p) for p in paras]
    for i, (addresses, nodir, own) in enumerate(named):
        # Two addresses in one paragraph: whose count is it? Leave it out.
        if not (addresses or nodir or own) or len({a.split(" ", 1)[1] for a in addresses}) > 1 or len(own) > 1:
            continue
        passage = paras[i]
        if i + 1 < len(paras) and not any(named[i + 1]) and not UNITS.search(passage) and GOES_ON.match(paras[i + 1]):
            passage += "\n" + paras[i + 1]
        units, said = unit_counts(passage), stage(passage)
        if units or said:
            out.append({"addresses": addresses, "addressesNoDir": nodir, "names": own, "units": units, "stage": said})
    return out


def about(claim, pk):
    if claim["addresses"] and pk["keys"]:   # "...four miles from The Threshold, at 4911 S. Freya" isn't The Threshold
        return bool(pk["keys"] & set(claim["addresses"]))
    return bool(pk["nodir"] & set(claim["addressesNoDir"])
                or (pk["name"] and pk["name"].lower() in claim["names"]))


def slug(value):
    return re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")


def conflicts(matches, index, projects, pks, kept=(), today=None):
    """One row per project and field where the newest story to say anything disagrees with the site.
    kept: {(project id, field, slug of what the story says)} you've already settled."""
    since = ((today or date.today()) - timedelta(days=DAYS)).isoformat()
    by_id, pk_by_id, out, said = {p["id"]: p for p in projects}, {pk["id"]: pk for pk in pks}, [], set()
    for m in sorted(matches, key=lambda m: m.get("date") or "", reverse=True):
        p, pk = by_id.get(m["project"]), pk_by_id.get(m["project"])
        if not p or not pk or (m.get("date") or "") < since:
            continue
        mine = [c for c in index.get(m["url"], {}).get("claims") or [] if about(c, pk)]
        units = sorted({n for c in mine for n in c["units"]})
        stages = [c["stage"] for c in mine if c["stage"]]
        row = {k: m.get(k, "") for k in ("project", "url", "link", "headline", "outlet", "date")}
        if units and (p["id"], "units") not in said:
            said.add((p["id"], "units"))
            ours = p.get("units") or 0
            # Several counts and none ours: can't tell which is the project's.
            if len(units) == 1 and ours and ours != units[0]:
                out.append({**row, "field": "units", "says": units[0], "ours": ours})
        if stages and (p["id"], "status") not in said:
            said.add((p["id"], "status"))
            says = max(stages, key=RANK.get)
            ours = p.get("status")
            if RANK[says] > RANK.get(p.get("stalledFrom") if ours == "Stalled" else ours, 0):
                out.append({**row, "field": "status", "says": says, "ours": ours})
    return sorted((r for r in out if (r["project"], r["field"], slug(r["says"])) not in kept),
                  key=lambda r: (r["project"], r["field"]))
