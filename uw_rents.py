"""Spokane County apartment rents, sizes and vacancy by bedroom, from the
University of Washington's quarterly Washington State Apartment Market Report
(Washington Center for Real Estate Research). Issue 336, step 1.

  python3 uw_rents.py          newest report -> data/uw-rents.json (skips a quarter already saved)
  python3 uw_rents.py --all    every quarterly report since 2022, to fill in the history

The report's tables are pictures, so each table page is read with OCR
(pdftoppm + tesseract, both already installed by the build). Every row is
checked against itself (rent / size = rent per sq ft, vacant / units =
vacancy) so a misread digit never ships. A failed run keeps the last good file.

What the numbers are: average contract rent of apartments in complexes of
20+ units built at least two years before the survey. Existing stock, not new
construction; the pro forma treats them as a dated county benchmark.
Runs on GitHub (.github/workflows/market.yml). Standard library only.
"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date, timedelta

import net

UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
INDEX = "https://wcrer.be.uw.edu/apartment-market-report/"
OUT = os.path.join("data", "uw-rents.json")
COUNTY = "Spokane"
TABLES = {"1": "all", "2": "1br", "3": "2br"}   # Table 1 all sizes, 2 one-bedroom, 3 two-bedroom
SCOPE = ("Spokane County apartments in complexes of 20 or more homes built at least two years "
         "before the survey; average contract rent")
SOURCE = "Washington Center for Real Estate Research, University of Washington: Washington State Apartment Market Report"
STALE_DAYS = 270        # a quarter's figures look stale this long after the quarter ends


def get(url, timeout=120):
    with net.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def reports(html):
    """Quarterly report PDFs on the index page, oldest first (by upload folder, then name)."""
    urls = set(re.findall(r'href="(https://wcrer\.be\.uw\.edu/[^"]*Washington-Apartment-Market-Report[^"]*\.pdf)"', html))
    return sorted(urls, key=lambda u: (re.search(r"/(\d{4}/\d{2})/", u).group(1), u))


def quarter(text):
    """'2026-Q3' from the report's cover text ('3rd Quarter 2026' or 'Q3 2026'), or None."""
    m = re.search(r"\b([1-4])(?:st|nd|rd|th)\s+Quarter\s+(20\d\d)\b", text) or \
        re.search(r"\bQ([1-4])\s+(20\d\d)\b", text)
    return f"{m.group(2)}-Q{m.group(1)}" if m else None


def quarter_end(q):
    y, n = int(q[:4]), int(q[-1])
    return date(y, 12, 31) if n == 4 else date(y, 3 * n + 1, 1) - timedelta(days=1)


ROW = re.compile(
    r"^\s*{c}\s+([\d,]+)\s+([\d,]+)\s+\$([\d,]+)\s+\$(\d+\.\d\d)\s+(-?\d+(?:\.\d+)?)%\s+([\d,]+)\s+(\d+(?:\.\d+)?)%\s+(-?\d+(?:\.\d+)?)%")


def row(text, county=COUNTY):
    """One county's figures from an OCR'd table page, checked against themselves; None if absent."""
    pat = re.compile(ROW.pattern.format(c=re.escape(county)), re.M)
    m = pat.search(text)
    if not m:
        return None
    n = lambda s: int(s.replace(",", ""))       # noqa: E731
    g = m.groups()
    r = {"units": n(g[0]), "sqft": n(g[1]), "rent": n(g[2]), "rentPsf": float(g[3]),
         "growth": round(float(g[4]) / 100, 4), "vacant": n(g[5]), "vacancy": round(float(g[6]) / 100, 4),
         "vacancyChange": round(float(g[7]) / 100, 4)}
    if check(r) and r["vacancy"] >= 0.1 and abs(r["vacant"] / r["units"] - r["vacancy"] / 10) <= 0.005:
        r["vacancy"] = round(r["vacancy"] / 10, 4)   # OCR dropped the decimal point (4.4% read as 44%)
    problems = check(r)
    if problems:
        raise ValueError(f"{county} row misread ({'; '.join(problems)}): {m.group(0).strip()}")
    return r


def check(r):
    """Reasons a row can't be right (an OCR slip such as 4.4% read as 44%)."""
    bad = []
    if not (300 <= r["sqft"] <= 2000 and 300 <= r["rent"] <= 6000 and r["units"] >= 50):
        bad.append("size, rent or count out of range")
    if abs(r["rent"] / r["sqft"] - r["rentPsf"]) > 0.015:
        bad.append(f"rent/size {r['rent'] / r['sqft']:.2f} vs {r['rentPsf']}")
    if abs(r["vacant"] / r["units"] - r["vacancy"]) > 0.005:     # the report's rate isn't always vacant / units
        bad.append(f"vacant/units {r['vacant'] / r['units']:.3f} vs {r['vacancy']}")
    if not (-0.15 <= r["growth"] <= 0.15 and -0.15 <= r["vacancyChange"] <= 0.15):
        bad.append("yearly change out of range")
    return bad


def tables(pages):
    """{'all'|'1br'|'2br': row} from OCR'd page texts, by each page's 'Table N.' caption."""
    out = {}
    for text in pages:
        parts = re.split(r"Table\s+([123])\.\s*Statistics", text)   # some pages hold two tables
        for num, part in zip(parts[1::2], parts[2::2]):
            key = TABLES[num]
            r = row(part)
            if r and key not in out:
                out[key] = r
    return out


def ocr_pdf(data):
    """(cover text, [OCR text of each page that has a table caption])."""
    with tempfile.TemporaryDirectory() as d:
        pdf = os.path.join(d, "r.pdf")
        with open(pdf, "wb") as h:
            h.write(data)
        text = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
        pages = [i + 1 for i, pg in enumerate(text.split("\f")) if re.search(r"Table\s+[123]\.", pg)]
        out = []
        for p in pages:
            subprocess.run(["pdftoppm", "-r", "300", "-gray", "-f", str(p), "-l", str(p), "-png", pdf,
                            os.path.join(d, f"p{p:03d}")], check=True)
        for png in sorted(glob.glob(os.path.join(d, "p*.png"))):
            out.append(subprocess.run(["tesseract", png, "-", "--psm", "6"], capture_output=True, text=True,
                                      check=True).stdout)
        return text[:3000], out


def entry(url, cover, pages, today=None):
    """One quarter's record, or ValueError if the quarter or both bedroom tables are missing."""
    q = quarter(cover)
    if not q:
        raise ValueError(f"no quarter on the cover of {url}")
    groups = tables(pages)
    if not {"1br", "2br"} <= set(groups):
        raise ValueError(f"{q}: found only {sorted(groups)} for {COUNTY} County in {url}")
    end = quarter_end(q)
    return {"quarter": q, "observed": end.isoformat(), "staleAfter": (end + timedelta(days=STALE_DAYS)).isoformat(),
            "url": url, "fetched": (today or date.today()).isoformat(), "groups": groups}


def merge(old, new_entries):
    """The saved file with new quarters added; the newest quarter is the headline."""
    hist = dict((old or {}).get("history", {}))
    for e in new_entries:
        hist[e["quarter"]] = e
    if not hist:
        raise ValueError("no quarters")
    newest = hist[max(hist)]
    return {"source": SOURCE, "scope": SCOPE, "geography": "Spokane County, WA", "tenure": "rent",
            "units": {"rent": "dollars a month", "sqft": "average square feet",
                      "growth": "share, change from a year earlier", "vacancy": "share of homes vacant"},
            "latest": newest["quarter"], "history": dict(sorted(hist.items()))}


def load(path=OUT):
    try:
        with open(path, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return None


def save(data, path=OUT):
    with open(path, "w", encoding="utf-8") as h:
        json.dump(data, h, indent=1, sort_keys=True)
        h.write("\n")
    print(f"uw_rents: wrote {path} (latest {data['latest']}, {len(data['history'])} quarters)")


def main(args):
    old = load()
    try:
        urls = reports(get(INDEX, 60).decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001 - keep the last good file
        print(f"uw_rents: index failed ({e}); kept the last file")
        return 1
    if not urls:
        print("uw_rents: no reports on the index page; kept the last file")
        return 1
    todo = urls if "--all" in args else urls[-1:]
    have = {e.get("url") for e in (old or {}).get("history", {}).values()}
    found, failed = [], 0
    for url in todo:
        if url in have and "--all" not in args:
            print(f"uw_rents: {url} already saved")
            continue
        try:
            e = entry(url, *ocr_pdf(get(url, 180)))
            print(f"uw_rents: {e['quarter']}: 1BR ${e['groups']['1br']['rent']}, 2BR ${e['groups']['2br']['rent']}")
            found.append(e)
        except Exception as e:  # noqa: BLE001 - one bad report never stops the rest
            print(f"uw_rents: {url} failed ({e})")
            failed += 1
    if found:
        save(merge(old, found))
    return 1 if failed and not found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
