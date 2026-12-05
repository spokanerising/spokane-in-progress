"""The trust ladder (issue 186): which city source wins for a project's numbers.

A project's homes, estimated cost, stories, floor area and parking can come
from several city records. Later steps in a project's life are more accurate,
so they win:

  rank 1  pre-development conference (map notes, Accela export, monthly PDEV list)
  rank 2  SEPA checklist
  rank 3  MFTE / Parking to People / Commercial Conversion contract, affordable-
          housing award, plat
  rank 4  building permit in plan review (its description; the monthly report's
          plan-review table)
  rank 5  issued building permit (the weekly report's homes and valuation, the
          building permit's description, the monthly report's issued table)
  rank 0  fallback only: trade permits (an electrician's "12 unit apartment"),
          demolition, certificate of occupancy. Fills a blank, replaces nothing.
  rank 9  a hand-curated project file (data/projects/), until issue 186's
          phase 3 moves them onto city records.

put() is the only way a step should set one of these numbers:
  - a higher rank replaces a lower one, even when the field is filled;
  - the same rank replaces only when it is newer (both dated);
  - a lower rank never replaces a higher one.
A number already on a project that no step ranked is read from its source
(unitsSource) where it can be, else treated as rank 5, so nothing replaces it
by accident.

Your edits (edits.py) are applied after all of this and still win, with
issue 145's rule for units.

Standard library only.
"""
import re

FALLBACK, PREDEV, SEPA, CONTRACT, PLAT, PLAN_REVIEW, BUILDING, FILE = 0, 1, 2, 3, 3, 4, 5, 9
UNRANKED = BUILDING

NAMES = {0: "fallback", 1: "pre-development", 2: "SEPA checklist", 3: "contract or plat",
         4: "building permit in review", 5: "issued building permit", 9: "project file"}

# Field -> its label in the project's detail list.
FIELDS = {"units": "Housing units", "estCost": "Estimated cost", "stories": "Stories",
          "sqft": "Floor area", "parking": "Parking stalls"}
TOP_LEVEL = {"units", "stories"}      # also kept on the project itself
# The order these sit in on the project page.
ORDER = ["Stage", "Type", "Building type", "Housing units", "Stories", "Floor area", "Parking stalls",
         "Estimated cost"]


def show(field, value):
    return {"estCost": f"${value:,}", "sqft": f"{value:,} sq ft", "stories": str(value)}.get(field, f"{value:,}")


def current(p, field):
    """The value a project shows for a field now, or None."""
    if field in TOP_LEVEL:
        return p.get(field)
    f = next((f for f in p.get("fields") or [] if f.get("label") == FIELDS[field]), None)
    digits = "".join(c for c in str((f or {}).get("value") or "") if c.isdigit())
    return int(digits) if digits else None


# For homes no step ranked, unitsSource says where they came from.
BY_SOURCE = [("edited by hand", 99), ("sheet", FILE), ("electrical", FALLBACK), ("weekly", BUILDING),
             ("monthly", PLAN_REVIEW), ("checklist", SEPA), ("contract", CONTRACT), ("award", CONTRACT),
             ("plat", PLAT), ("description", PREDEV)]


def rank_of(p, field):
    seen = (p.get("_trust") or {}).get(field)
    if seen:
        return seen[0]
    if current(p, field) is None:
        return -1
    if field == "units":
        src = (p.get("unitsSource") or "").lower()
        if src == "sheet":
            return FILE
        for word, rank in BY_SOURCE:
            if word in src:
                return rank
    return UNRANKED


def seed(p, field, rank, when=""):
    """Records the rank of a number a step has already put on the project."""
    if current(p, field) is not None:
        p.setdefault("_trust", {})[field] = (rank, when or "")


def wins(p, field, rank, when=""):
    """True when a number at this rank (and date) would replace the current one."""
    have = rank_of(p, field)
    if rank != have:
        return rank > have
    had_when = ((p.get("_trust") or {}).get(field) or (0, ""))[1]
    return bool(when and had_when and when > had_when)


def put(p, field, value, source, rank, when="", note=False):
    """Sets a number if it wins on the ladder. Returns True when it did.
    note: show "From the <source>" under the number on the project page
    (units have their own note, from unitsSource)."""
    if value is None or not isinstance(value, int) or value <= 0:
        return False
    if current(p, field) == value and rank_of(p, field) >= rank:
        return False
    if not wins(p, field, rank, when):
        return False
    if field in TOP_LEVEL:
        p[field] = value
    if field == "units":
        p["unitsSource"] = source
    label = FIELDS[field]
    fields = p.setdefault("fields", [])
    f = next((f for f in fields if f.get("label") == label), None)
    if f:
        f["value"] = show(field, value)
        f.pop("source", None)
    else:
        # Just after the last field that comes before it on the page.
        mine = ORDER.index(label)
        at = 0
        for i, g in enumerate(fields):
            if g.get("label") in ORDER and ORDER.index(g["label"]) < mine:
                at = i + 1
        f = {"label": label, "value": show(field, value), "kind": "text"}
        fields.insert(at, f)
    if note and field != "units":
        f["source"] = source
    p.setdefault("_trust", {})[field] = (rank, when or "")
    return True


def monthly_rank(row):
    """The monthly report's tables: the PDEV/MFTE list is pre-development,
    the issued tables are issued building permits, the rest (plan review,
    raw data) are building permits in review."""
    table = (row.get("table") or "").lower()
    if "pdev" in table or "PDEV" in (row.get("permits") or "").upper():
        return PREDEV
    if "issued" in table or re.search(r"\b20\d\d\b", table):
        return BUILDING
    return PLAN_REVIEW


def strip(projects):
    for p in projects:
        p.pop("_trust", None)
