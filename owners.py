"""Owner and builder for projects with no developer listed (issue 157).

The city's weekly permit reports name each permit's owner and contractor, and
incentive contracts name an applicant. For a project whose Developer field is
blank, this adds:

  Owner    the owner on its newest building permit, else an incentive applicant
  Builder  the contractor on its newest building permit

Company names only. A private person's name (a duplex owner, an owner-builder)
is never shown, so anything that doesn't read as a company is skipped. The
labels say Owner and Builder, not Developer, because the owner of record may
not be the developer.

Runs after your edits: a Developer typed in the editor replaces both.
Standard library only.
"""

import re

import names

# A word that marks a company. Checked on whole words, upper-cased.
COMPANY = re.compile(
    r"\b(LLC|L\s?L\s?C|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LP|LLP|PLLC|PC|"
    r"HOMES|HOMEBUILDERS?|BUILDERS?|BUILDING|CONSTRUCTION|CONST|CONSTRUCTORS?|CONTRACTING|CONTRACTORS?|"
    r"DEVELOPMENT|DEV|DEVELOPERS?|PROPERTIES|PROPERTY|PARTNERS|PARTNERSHIP|HOLDINGS|INVESTMENTS?|CAPITAL|"
    r"GROUP|ENTERPRISES?|ASSOCIATES|ASSOC|VENTURES|REALTY|REAL ESTATE|HOUSING|APARTMENTS|COMMUNITIES|"
    r"AUTHORITY|BANK|CHURCH|UNIVERSITY|COLLEGE|SCHOOL DISTRICT|COUNTY|CITY OF|STATE|DEPT|FOUNDATION|"
    r"SERVICES|SOLUTIONS|MANAGEMENT|DESIGN|BUILD|STRUCTURES|INDUSTRIES|FUND|HABITAT)\b")
# A family or living trust is a person's, whatever the word "trust" suggests.
PERSONAL = re.compile(r"\b(FAMILY|LIVING|REVOCABLE|IRREVOCABLE|TRUSTEES?|ESTATE OF|ET AL|ETAL)\b")
# A trade contractor on a building permit (a furnace swap, a re-roof) isn't
# the project's builder.
TRADE = re.compile(r"\b(HEATING|A/?C|HVAC|AIR|ELECTRIC|ELECTRICAL|PLUMBING|ROOFING|MECHANICAL|SIGNS?|FENCE|SOLAR|"
                   r"DEMOLITION|EXCAVATION|EXCAVATING|SEPTIC|INSULATION|GLASS|DOORS?|WINDOWS?|FIRE|SPRINKLERS?|ELEVATOR)\b")
NOBODY = re.compile(r"^(OWNER|OWNER[ /-]*BUILDER|HOMEOWNER|SELF|NONE|N/?A|TBD|UNKNOWN)$")

# Words the reports cut short, spelled out.
SHORT = {"CONST": "Construction", "DEV": "Development", "ASSOC": "Associates", "DEPT": "Department",
         "MGMT": "Management", "SVCS": "Services", "INC": "Inc.", "CORP": "Corp.", "CO": "Co.", "LTD": "Ltd."}
# Kept in capitals.
CAPS = {"LLC", "LP", "LLP", "PLLC", "PC", "II", "III", "IV", "VI", "VII", "VIII", "IX", "USA", "NW", "NE",
        "SW", "SE", "DRH", "HHIF", "ICP", "STA", "YMCA", "YWCA", "WSU", "EWU"}
SMALL = {"OF", "AND", "THE", "AT", "FOR", "ON", "IN"}


LABELS = ("Owner", "Builder", "Owner and builder")


def is_company(name):
    """True when the name reads as a company, not a person."""
    up = re.sub(r"\s+", " ", (name or "").upper()).strip(" ,.")
    if not up or NOBODY.match(up) or PERSONAL.search(up):
        return False
    return bool(COMPANY.search(up))


def pick(name):
    """The company in a cell, or ''. Two names ("X LLC/Y LLC", often cut off
    by the report's column) give the first."""
    name = (name or "").strip()
    parts = [x.strip() for x in name.split("/")]
    if len(parts) > 1 and is_company(parts[0]) and not NOBODY.match(name.upper().replace(" ", "")):
        return parts[0]
    return name if is_company(name) else ""


def tidy(name):
    """'ICP SPOKANE II, LLC' -> 'ICP Spokane II'; 'SPOKANE, CITY OF' -> 'City of Spokane'."""
    text = re.sub(r"\s+", " ", (name or "").strip(" ,"))
    if text == text.upper():
        words = []
        for i, word in enumerate(text.split(" ")):
            core = word.strip(",.")
            tail = word[len(word.rstrip(",.")):]
            if core in SHORT:
                out = SHORT[core]
            elif core in CAPS or (len(core) <= 2 and core.isalpha() and core not in SMALL and core != "CO") \
                    or re.fullmatch(r"[A-Z]{1,2}([&/][A-Z]{1,2})+", core):
                out = core                   # initials: "J & S", "M J"
            elif core in SMALL and i:
                out = core.lower()
            else:
                out = "-".join("'".join((s[:1].upper() if j == 0 or len(s) > 1 else s[:1].lower()) + s[1:].lower()
                                         for j, s in enumerate(part.split("'")))
                               for part in core.split("-"))
            words.append(out + (tail if not out.endswith(".") else tail.lstrip(".")))
        text = " ".join(words)
    m = re.match(r"^(.+?),\s*(City|County|State|Town) of$", text, re.I)
    if m:
        text = f"{m.group(2).title()} of {m.group(1)}"
    return names.tidy(text)


def _field(p, label):
    f = next((f for f in p.get("fields") or [] if f.get("label") == label), None)
    return (f.get("value") or "").strip() if f else ""


def _newest_building(p, city):
    rows = [city[n] for n in p.get("permitNumbers") or [] if n in city and n[-4:] in ("BLDC", "BLDR")]

    def when(r):
        # Permits that add homes first, then the newest.
        m = re.match(r"(\d+)/(\d+)/(\d{4})", r.get("issue_date") or "")
        try:
            homes = int(float(r.get("units") or 0)) > 0
        except ValueError:
            homes = False
        return (homes,) + ((int(m.group(3)), int(m.group(1)), int(m.group(2))) if m else (0, 0, 0))
    return sorted(rows, key=when, reverse=True)


def _insert(fields, item):
    """Where Developer would sit: before Architect or the permit link."""
    for i, f in enumerate(fields):
        if f.get("label") in ("Architect", "Permit application", "Source"):
            fields.insert(i, item)
            return
    fields.append(item)


def assign(projects, city):
    """Adds Owner and Builder fields. Returns how many projects got one."""
    n = 0
    for p in projects:
        applicants = p.pop("_applicants", None) or []
        fields = p.setdefault("fields", [])
        fields[:] = [f for f in fields if f.get("label") not in LABELS]
        if _field(p, "Developer"):
            continue
        rows = _newest_building(p, city)
        owner = next((pick(r.get("owner")) for r in rows if pick(r.get("owner"))), "") \
            or next((pick(a) for a in applicants if pick(a)), "")
        builder = next((pick(r.get("contractor")) for r in rows
                        if pick(r.get("contractor")) and not TRADE.search(r["contractor"].upper())), "")
        added = False
        pairs = [("Owner", owner), ("Builder", builder)]
        if owner and builder and tidy(owner) == tidy(builder):
            pairs = [("Owner and builder", owner)]       # a firm building its own project
        for label, raw in pairs:
            if raw and tidy(raw):
                _insert(fields, {"label": label, "value": tidy(raw), "kind": "text"})
                added = True
        n += added
    return n
