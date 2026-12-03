#!/usr/bin/env python3
"""
Incentive contracts from city agendas and Official Gazettes (issues 72 and 139):
MFTE, Parking 2 People and Commercial Conversion.

The city's document site blocks scripts, so agenda PDFs are uploaded by hand to
permit-reports/agendas/: an Urban Experience Committee agenda, a City Council
agenda, or the weekly Official Gazette (one file covers a week of council
actions). Every conditional contract item is written to
data/incentives-from-agendas.csv, which build.py reads alongside the hand-kept
data/incentives.csv (incentives.py). The council's wording:

  MFTE: "Conditional Multifamily Tax Exemption contract with <owner>, for the
    property located at <address>, to create <N> dwelling units"
  Parking 2 People: "Conditional Pavement to People contract with <owner>, for
    the property located at <address>, to create <N> workforce housing units"
    or "Parking 2 People Sales and use Tax Deferral and Conditional Agreement
    with <owner> for … at <address>, to create <N> dwelling units"
  Commercial Conversion: "conditional commercial building conversion contract
    with <owner> to create <N> residential units on the property at <address>"

    python3 agendas.py            read every PDF in permit-reports/agendas/

Needs pdfplumber (the workflow installs it with the permit-report reader).
"""

import csv
import glob
import os
import re

INBOX = os.path.join("permit-reports", "agendas")
OUT = os.path.join("data", "incentives-from-agendas.csv")
COLUMNS = ["date", "program", "term", "status", "address", "units", "affordable_units", "applicant", "project",
           "source_url", "file"]

ITEM = re.compile(
    r"(?:Conditional\s+Multi-?family\s+Tax\s+Exemption\s+(?:contract|agreement)"
    r"|Multiple\s+Family\s+Housing\s+Property\s+Tax\s+Exemption\s+Conditional\s+Agreement)"
    r"\s+with\s+(?P<applicant>.+?),?\s+"
    r"for\s+the\s+property\s+located\s+at\s+(?P<address>.+?),?\s+to\s+create\s+(?P<units>\d+)\s*"
    r"(?:new\s+)?(?:dwelling\s+|workforce\s+housing\s+)?units",
    re.I | re.S,
)
P2P = re.compile(
    r"(?:Conditional\s+(?:Pavement|Parking)\s+(?:to|2)\s+People\s+(?:contract|agreement)"
    r"|(?:Pavement|Parking)\s+(?:to|2)\s+People\s+Sales\s+and\s+Use\s+Tax\s+Deferral\s+and\s+Conditional\s+Agreement)"
    r"\s+with\s+(?P<applicant>(?:(?!conditional|agreement\\b|contract\\b|to\\s+create)[^;]){1,120}?),?\s+for\s+(?:[^.]{0,80}?\s)?(?:located\s+)?at\s+(?P<address>\d.+?),?\s+"
    r"to\s+create\s+(?P<units>\d+)\s*(?:new\s+)?(?:workforce\s+housing\s+|dwelling\s+|residential\s+)?units",
    re.I | re.S,
)
CONVERSION = [
    re.compile(
        r"conditional\s+commercial\s+(?:building\s+)?conversion\s+(?:contract|agreement)\s+with\s+(?P<applicant>(?:(?!conditional|agreement\\b|contract\\b|to\\s+create)[^;]){1,120}?),?\s+"
        r"to\s+create\s+(?P<units>\d+)\s+(?:new\s+)?(?:residential\s+|dwelling\s+)?units\s+on\s+the\s+property\s+"
        r"(?:located\s+)?at\s+(?P<address>\d[^.;]+?)(?=\s+in\s+the\s|[.;]|\s*$)", re.I | re.S),
    re.compile(
        r"conditional\s+commercial\s+(?:building\s+)?conversion\s+(?:contract|agreement)\s+with\s+(?P<applicant>(?:(?!conditional|agreement\\b|contract\\b|to\\s+create)[^;]){1,120}?),?\s+"
        r"for\s+the\s+property\s+located\s+at\s+(?P<address>\d.+?),?\s+to\s+create\s+(?P<units>\d+)", re.I | re.S),
]
PATTERNS = [("mfte", ITEM), ("p2p", P2P)] + [("conversion", c) for c in CONVERSION]
YEARS = re.compile(r"[^.]*\.\s*Following\s+construction,?\s+the\s+project\s+intends\s+to\s+finalize\s+under\s+"
                   r"the\s+(\d+)[- ]?(?:yr|year)", re.I)
FILE_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def addresses(text):
    """'1207 W. Cora, 2011 W. Cora, and 1215 W. Cora' -> '1207 W Cora; 2011 W Cora; 1215 W Cora'."""
    text = " ".join(text.split()).replace(" and ", ", ")
    parts = [re.sub(r"\b([NSEW])\.", r"\1", p.strip(" ,.")) for p in re.split(r",\s*|\s*&\s*", text)]
    parts = [p for p in parts if re.match(r"^\d+", p)]
    # "1777 and 1841 E Upriver Dr": a bare number takes the next one's street.
    for i in range(len(parts) - 2, -1, -1):
        if re.fullmatch(r"\d+", parts[i]):
            parts[i] += re.sub(r"^\d+", "", parts[i + 1])
    return "; ".join(parts)


def read(path, text):
    """Contract rows from one document's text."""
    rows, seen = [], set()
    flat = " ".join(text.split())
    m = FILE_DATE.search(os.path.basename(path))
    when = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""
    hits = sorted(((found.start(), program, found) for program, pattern in PATTERNS for found in pattern.finditer(flat)),
                  key=lambda x: x[0])
    for _, program, found in hits:
        address = addresses(found.group("address"))
        if not address:
            continue
        key = (program, address.split(";")[0].upper(), found.group("units"))
        if key in seen:
            continue                     # agendas repeat the wording on the agenda sheet and the contract
        seen.add(key)
        years = YEARS.match(flat, found.end()) if program == "mfte" else None
        rows.append({
            "date": when, "program": program, "term": years.group(1) if years else "", "status": "",
            "address": address, "units": found.group("units"), "affordable_units": "",
            "applicant": " ".join(found.group("applicant").split()), "project": "",
            "source_url": "", "file": os.path.basename(path),
        })
    return rows


def main():
    import pdfplumber
    rows = []
    for path in sorted(glob.glob(os.path.join(INBOX, "*.pdf"))):
        try:
            with pdfplumber.open(path) as pdf:
                text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        except Exception as error:
            print(f"Couldn't read {path}: {error}")
            continue
        found = read(path, text)
        print(f"{os.path.basename(path)}: {len(found)} contract(s)")
        rows.extend(found)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} incentive contract(s) to {OUT}.")


if __name__ == "__main__":
    main()
