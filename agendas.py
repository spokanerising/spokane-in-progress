#!/usr/bin/env python3
"""
MFTE contracts from city agendas and Official Gazettes (issue #72).

The city's document site blocks scripts, so agenda PDFs are uploaded by hand to
permit-reports/agendas/: an Urban Experience Committee agenda, a City Council
agenda, or the weekly Official Gazette (one file covers a week of council
actions). Every "Conditional Multifamily Tax Exemption contract with <owner>,
for the property located at <address>, to create <N> dwelling units" item is
written to data/mfte-from-agendas.csv, which build.py reads alongside the
hand-kept data/mfte-contracts.csv (incentives.py).

    python3 agendas.py            read every PDF in permit-reports/agendas/

Needs pdfplumber (the workflow installs it with the permit-report reader).
"""

import csv
import glob
import os
import re

INBOX = os.path.join("permit-reports", "agendas")
OUT = os.path.join("data", "mfte-from-agendas.csv")
COLUMNS = ["date", "address", "units", "exemption", "applicant", "project", "source_url", "file"]

ITEM = re.compile(
    r"(?:Conditional\s+Multi-?family\s+Tax\s+Exemption\s+(?:contract|agreement)"
    r"|Multiple\s+Family\s+Housing\s+Property\s+Tax\s+Exemption\s+Conditional\s+Agreement)"
    r"\s+with\s+(?P<applicant>.+?),?\s+"
    r"for\s+the\s+property\s+located\s+at\s+(?P<address>.+?),?\s+to\s+create\s+(?P<units>\d+)\s*"
    r"(?:new\s+)?(?:dwelling\s+|workforce\s+housing\s+)?units",
    re.I | re.S,
)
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
    for found in ITEM.finditer(flat):
        address = addresses(found.group("address"))
        if not address:
            continue
        key = (address.split(";")[0].upper(), found.group("units"))
        if key in seen:
            continue                     # agendas repeat the wording on the agenda sheet and the contract
        seen.add(key)
        years = YEARS.match(flat, found.end())
        rows.append({
            "date": when, "address": address, "units": found.group("units"),
            "exemption": years.group(1) if years else "",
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
        print(f"{os.path.basename(path)}: {len(found)} MFTE contract(s)")
        rows.extend(found)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} MFTE contract(s) to {OUT}.")


if __name__ == "__main__":
    main()
