"""Public charges for the Atlas pro forma, from the source (issue 324, step 3).

Each charge is read from the public document that sets it, checked, and
written into data/proforma.json, so the card always prices a lot with the
current fees and taxes:

  gfc       City water and sewer connection charges by meter size (the city's
            General Facilities Charges page: a table by year) -> hookups
  salesTax  Sales tax for the City of Spokane, location code 3210 (Dept. of
            Revenue's quarterly rate file and its quarter) -> taxes.sales
  reet      Real estate excise tax: the state's graduated brackets (DOR's REET
            page) and Spokane's local rate (DOR's newest 84-0013 list)
            -> taxes.reet, taxes.reetLocal
  levy      Property tax by the county's tax code areas: the county's parcel
            page (SCOUT) lists every levy on the parcel's tax code area and the
            total, so a few city parcels in each school district give that
            district's rate (a city parcel's tax code area follows its school
            district) -> levy.rates, defaults.tax (Spokane Public Schools, the
            most common)
  permits   The city's building permit fee schedule and
  tif       transportation impact fees are PDFs on static.spokanecity.org,
            which refuses scripts (as citydocs.py and sepa.py found), so they
            can't be read here. The city pages that link them are watched
            instead: a newer schedule is flagged for a person to read, and the
            numbers in data/proforma.json stay as they were checked by hand.

Every source is hashed (sha256 of the part that carries the numbers). An
unchanged hash is skipped. A changed one is parsed and checked: the same rows
as before, every value within half to double the last one, sums that add up.
A clean parse is applied and listed as a change; anything else is held, with
the last good table kept and the proposed diff written down. Both end up in
data/charges.json ("flags") and, on GitHub, as a comment on issue 324, so
nothing changes silently. A source that can't be reached keeps its last good
table and says so.

    python3 charges.py          fetch, check, apply (writes data/charges.json and data/proforma.json)
    python3 charges.py --dry    the same, writing nothing; prints what would change

Runs monthly in .github/workflows/market.yml. Standard library only (pdftotext
for the REET list, installed by that workflow).
"""
import csv
import glob
import hashlib
import html
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date

import net

UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
PROFORMA = os.path.join("data", "proforma.json")
STATE = os.path.join("data", "charges.json")
ISSUE = 324

GFC_URL = "https://my.spokanecity.org/publicworks/general-facilities-charges/"
LSU_CSV = "https://dor.wa.gov/taxes-rates/sales-use-tax-rates/lsu-quarterly-tax-rates.csv"
LSU_PAGE = "https://dor.wa.gov/taxes-rates/sales-use-tax-rates/local-sales-use-tax/local-sales-use-tax-rate-table"
REET_PAGE = "https://dor.wa.gov/taxes-rates/other-taxes/real-estate-excise-tax"
DOR = "https://dor.wa.gov"
SCOUT = "https://cp.spokanecounty.org/scout/propertyinformation/Summary.aspx?PID="
TIF_PAGE = "https://my.spokanecity.org/business/commercial/impact-fees/"
FEE_PAGES = ("https://my.spokanecity.org/business/commercial/fee-calculators/", "https://my.spokanecity.org/business/resources/")
LOCATION = "3210"               # Spokane (City), DOR's location code for sales tax and REET
METERS = ['1"', '1.5"', '2"', '3"', '4"']   # the meter each hookups row assumes (4, 12, 40, 100 homes, more)
SD_DEFAULT = "81"               # Spokane Public Schools: most of the city
PER_SD = 2                      # parcels read per school district
# The documents the hand-checked fee and impact-fee numbers came from.
CHECKED = {"permits": "development-fee-schedule-2026.pdf", "tif": "appendix-a-2026-impact-fee-rate-schedules-effective-2026-01-01.pdf"}
MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                          "september", "october", "november", "december"])}


def get(url, timeout=90):
    with net.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def text(raw):
    """A page's visible text, one space between words."""
    s = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", s)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s))).strip()


def sha(s):
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()


def money(s):
    return float(s.replace("$", "").replace(",", ""))


def iso(s):
    """'January 1, 2027' or 'Jan. 1, 2027' -> '2027-01-01'."""
    m = re.match(r"([A-Za-z]+)\.?\s+(\d{1,2}),\s*(\d{4})", s.strip())
    mo = m and next((n for k, n in MONTHS.items() if k.startswith(m.group(1).lower()[:3])), None)
    return f"{m.group(3)}-{mo:02d}-{int(m.group(2)):02d}" if mo else None


# ---- parsers: each takes what the source served, returns (section text to hash, table) or raises ValueError ----

def parse_gfc(raw):
    """{"water"|"sewer": {year: {meter: dollars}}} from the GFC page's two tables."""
    t = text(raw)
    out = {}
    for key, head in (("water", "Water GFC Rates"), ("sewer", "Wastewater GFC Rates")):
        i = t.find(head)
        if i < 0:
            raise ValueError(f"no '{head}' table")
        end = t.find("GFC Rates", i + len(head))
        seg = t[i:end if end > 0 else i + 900]
        years = re.findall(r"\b(20\d\d)\b", seg[:200])
        if not years:
            raise ValueError(f"{head}: no year columns")
        rows = re.findall(r'(\d+(?:\.\d+)?|5/8|3/4)"\s+((?:\$[\d,]+\s*)+)', seg)
        table = {}
        for meter, cells in rows:
            vals = re.findall(r"\$([\d,]+)", cells)
            for y, v in zip(years, vals):
                table.setdefault(y, {})[meter + '"'] = int(v.replace(",", ""))
        if not table or any(m not in table[years[0]] for m in METERS):
            raise ValueError(f"{head}: meter rows missing")
        out[key] = table
    sec = t[t.find("Water GFC Rates"):t.find("Wastewater GFC Rates") + 900]
    return sec, out


def parse_sales(csv_raw, page_raw):
    """{"from": quarter start, "rate": combined rate} for LOCATION."""
    t = text(page_raw)
    m = re.search(r"Quarter\s+[1-4]\s*-\s*Effective\s+([A-Za-z]+\.?\s+\d{1,2})\s+through\s+[A-Za-z]+\.?\s+\d{1,2},\s*(\d{4})", t)
    if not m:
        raise ValueError("no quarter on DOR's rate table page")
    start = iso(f"{m.group(1)}, {m.group(2)}")
    rows = list(csv.reader(io.StringIO(csv_raw.decode("utf-8-sig", "replace") if isinstance(csv_raw, bytes) else csv_raw)))
    head = [h.strip().lower() for h in rows[0]]
    try:
        ci, cr = head.index("location code"), head.index("combined sales tax")
    except ValueError:
        raise ValueError(f"rate file columns changed: {rows[0]}")
    clean = lambda s: s.strip().strip('"')
    hit = [r for r in rows[1:] if len(r) > max(ci, cr) and clean(r[ci]) == LOCATION]
    if len(hit) != 1:
        raise ValueError(f"location {LOCATION}: {len(hit)} rows")
    rate = float(clean(hit[0][cr]))
    if not 0.05 < rate < 0.15:
        raise ValueError(f"rate {rate} out of range")
    return f"{start} {LOCATION} {rate}", {"from": start, "rate": rate}


def parse_reet_state(page_raw):
    """[{"from", "brackets": [[top, rate], ..., [None, rate]]}] from DOR's REET page, oldest first."""
    t = text(page_raw)
    out = {}
    for m in re.finditer(r"(?i)(?:for sales beginning|structure effective)\s+([A-Za-z]+\.?\s+\d{1,2},\s*\d{4})", t):
        when, seg = iso(m.group(1)), t[m.end():m.end() + 600]
        tops = [money(x) for x in re.findall(r"\$[\d,]+(?:\.\d\d)?", seg)]
        tops = sorted({x for x in tops if x == int(x) and x >= 10000})[:3]   # thresholds only: the live page also names small fees (a $5 one broke this in Dec. 2026)
        rates = [round(float(x) / 100, 6) for x in re.findall(r"(\d+(?:\.\d+)?)%", seg)][:4]
        if when and len(tops) == 3 and len(rates) == 4:
            out[when] = [[int(tops[0]), rates[0]], [int(tops[1]), rates[1]], [int(tops[2]), rates[2]], [None, rates[3]]]
    if not out:
        raise ValueError("no REET bracket table")
    for b in out.values():
        if not (b[0][1] < b[1][1] < b[2][1] < b[3][1] and b[0][0] < b[1][0] < b[2][0]):
            raise ValueError(f"brackets out of order: {b}")
    return json.dumps(out, sort_keys=True), [{"from": k, "brackets": out[k]} for k in sorted(out)]


def reet_list_url(page_raw):
    """DOR's newest local REET rate list (84-0013), by the upload folder and name."""
    links = set(re.findall(r'href="(/sites/default/files/(\d{4}-\d{2})/84[^"]*0013[^"]*\.pdf)"', page_raw.decode("utf-8", "replace")))
    if not links:
        raise ValueError("no 84-0013 list linked")
    return DOR + max(links, key=lambda x: (x[1], x[0]))[0]


def parse_reet_local(pdf_text):
    """Spokane's local REET rate and the list's effective date."""
    m = re.search(r"Rates Effective\s+([A-Za-z]+\.?\s+\d{1,2},\s*\d{4})", pdf_text)
    r = re.search(rf"Spokane\s+Spokane \(City\)\s+{LOCATION}\s+(\d+(?:\.\d+)?)%", pdf_text)
    if not m or not r:
        raise ValueError("no effective date or no Spokane (City) row")
    rate = round(float(r.group(1)) / 100, 5)
    return f"{iso(m.group(1))} {rate}", {"from": iso(m.group(1)), "rate": rate}


def parse_levy(page_raw):
    """One SCOUT parcel page -> {"tca", "sd", "year", "rate" (per dollar), "levies"} (rows checked against the page's total)."""
    s = page_raw.decode("utf-8", "replace") if isinstance(page_raw, bytes) else page_raw
    i = s.find("MainContent_Levy_GridView1")
    if i < 0:
        raise ValueError("no Levy table")
    tbl = s[i:s.find("</table>", i)]
    years = re.findall(r"Levy Rate (\d{4})", tbl)
    rows, tot = [], None
    for tr in re.findall(r"(?is)<tr\b.*?</tr>", tbl):
        cells = [text(c) for c in re.findall(r"(?is)<td\b.*?>(.*?)</td>", tr)]
        if len(cells) == 5 and cells[0].startswith("Totals"):
            tot = cells
        elif len(cells) == 5:
            rows.append(cells)
    if len(years) != 2 or not rows or not tot:
        raise ValueError("levy table layout changed")
    cur = [float(r[2]) for r in rows]
    tcas = {r[4] for r in rows}
    if len(tcas) != 1:
        raise ValueError(f"several tax code areas: {tcas}")
    total = round(sum(cur), 4)
    if abs(float(tot[2]) - total) > 0.011:
        raise ValueError(f"levies add to {total}, page says {tot[2]}")
    sd = next((str(int(m.group(1))) for r in rows if (m := re.match(r"SD0*(\d+)\b", r[0]))), None)
    return {"tca": tcas.pop(), "sd": sd, "year": int(years[1]), "rate": round(total / 1000, 6), "levies": len(rows)}


def watch(pages_raw, pattern):
    """The document names a set of city pages link to, matching pattern."""
    return sorted({m.group(0) for raw in pages_raw for m in re.finditer(pattern, raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw)})


# ---- applying a table to data/proforma.json -----------------------------------------------------------

def hookups_from(gfc, D, today):
    """The hookups table (homes served, water + sewer charge) for the year in effect today."""
    years = sorted(y for y in gfc["water"] if y <= str(today.year) and y in gfc["sewer"])
    if not years:
        raise ValueError("no GFC year in effect")
    y = years[-1]
    return y, [[row[0], gfc["water"][y][m] + gfc["sewer"][y][m]] for row, m in zip(D["hookups"], METERS)]


def upsert_dated(entries, new, key="rate"):
    """Put {"from", key} into a dated list (oldest first), dropping entries that repeat the one before."""
    out = [e for e in entries if e["from"] != new["from"]] + [new]
    out.sort(key=lambda e: e["from"])
    keep = []
    for e in out:
        if not keep or keep[-1][key] != e[key]:
            keep.append(e)
    return keep


def numbers(x, p=""):
    """{path: number} for every number in x."""
    out = {}
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return out
    if isinstance(x, (int, float)):
        return {p: x}
    items = x.items() if isinstance(x, dict) else enumerate(x)
    for k, v in items:
        out.update(numbers(v, f"{p}.{k}" if isinstance(x, dict) else f"{p}[{k}]"))
    return out


def diff(old, new, p):
    a, b = numbers(old, p), numbers(new, p)
    return [{"path": k, "old": a.get(k), "new": b.get(k)} for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]


def plausible(changes, grow=False):
    """Same rows, and every number within half to double its last value (a layout misread, not a new law, otherwise).
    grow: a new row is fine (a school district read for the first time)."""
    for c in changes:
        if c["new"] is None or (c["old"] is None and not grow):
            return False
        if c["old"] is None:
            continue
        if c["old"] and not 0.5 <= c["new"] / c["old"] <= 2:
            return False
    return True


# ---- the run ------------------------------------------------------------------------------------------

def run(today=None, fetch=get, pdftext=None, dry=False):
    today = today or date.today()
    D = json.load(open(PROFORMA))
    S = json.load(open(STATE)) if os.path.exists(STATE) else {"version": 1, "sources": {}, "changes": []}
    src, flags = S["sources"], []
    stamp = today.isoformat()

    def step(key, label, read, apply, grow=False):
        """read() -> (section, table); apply(table) -> {block: new value} for data/proforma.json."""
        was = src.get(key, {})
        try:
            section, table = read()
        except Exception as error:  # noqa: BLE001
            src[key] = dict(was, status="failed", checked=stamp, note=str(error)[:200])
            flags.append(f"{label}: couldn't read the source ({str(error)[:160]}). Kept the last good figures{' from ' + was['asOf'] if was.get('asOf') else ''}.")
            return
        h = sha(section)
        try:
            blocks = apply(table)
        except Exception as error:  # noqa: BLE001
            src[key] = dict(was, status="held", checked=stamp, sha256=h, proposed=table, note=str(error)[:200])
            flags.append(f"{label}: the source changed in a way the parser doesn't follow ({str(error)[:160]}). Held; the last good figures stand.")
            return
        changes = [c for b, v in blocks.items() for c in diff(get_path(D, b), v, b)]
        if changes and not plausible(changes, grow):
            src[key] = dict(was, status="held", checked=stamp, sha256=h, proposed=table,
                            note="a number moved by more than half or double, or a row came or went")
            flags.append(f"{label}: held for a person to check: " + "; ".join(f"{c['path']} {c['old']} -> {c['new']}" for c in changes[:8]))
            return
        for b, v in blocks.items():
            set_path(D, b, v)
        src[key] = {"status": "ok", "checked": stamp, "asOf": stamp if changes or not was.get("asOf") else was["asOf"], "sha256": h, "table": table}
        if changes:
            S["changes"] = (S.get("changes") or []) + [dict(c, date=stamp, source=key) for c in changes]
            flags.append(f"{label}: updated from the source: " + "; ".join(f"{c['path']} {c['old']} -> {c['new']}" for c in changes[:8]))

    # Water and sewer connection charges.
    step("gfc", "Water and sewer connection charges", lambda: parse_gfc(fetch(GFC_URL)), lambda t: {"hookups": hookups_from(t, D, today)[1]})

    # Sales tax by quarter.
    step("salesTax", "Sales tax (Spokane)", lambda: parse_sales(fetch(LSU_CSV), fetch(LSU_PAGE)),
         lambda t: {"taxes.sales": upsert_dated(D["taxes"]["sales"], t)})

    # Real estate excise tax: state brackets, then the local rate.
    page = {}

    def reet_read():
        page["raw"] = fetch(REET_PAGE)
        return parse_reet_state(page["raw"])

    def reet_apply(t):
        out = list(D["taxes"]["reet"])
        for e in t:
            out = [x for x in out if x["from"] != e["from"]] + [e]
        return {"taxes.reet": sorted(out, key=lambda e: e["from"])}
    step("reet", "Real estate excise tax (state brackets)", reet_read, reet_apply)

    def local_read():
        url = reet_list_url(page.get("raw") or fetch(REET_PAGE))
        section, t = parse_reet_local((pdftext or pdf_to_text)(fetch(url, 120)))
        return section, dict(t, url=url)
    step("reetLocal", "Real estate excise tax (Spokane's local rate)", local_read, lambda t: {"taxes.reetLocal": t["rate"]})

    # Property tax by tax code area, through each school district's parcels.
    def levy_read():
        found = {}
        for sd, pids in sample_parcels().items():
            for pid in pids:
                try:
                    r = parse_levy(fetch(SCOUT + pid, 60))
                except Exception as error:  # noqa: BLE001
                    print(f"charges: levy for {pid} skipped ({str(error)[:80]})", flush=True)
                    continue
                key = r["sd"] or sd
                if key and key not in found:
                    found[key] = dict(r, parcel=pid)
        if SD_DEFAULT not in found:
            raise ValueError("no Spokane Public Schools parcel read")
        rates = [{"sd": k, "tca": v["tca"], "rate": v["rate"]} for k, v in sorted(found.items(), key=lambda kv: int(kv[0]))]
        year = {v["year"] for v in found.values()}
        return json.dumps(rates, sort_keys=True), {"year": max(year), "rates": rates}

    def levy_apply(t):
        old = {r["sd"]: r for r in (D.get("levy") or {}).get("rates", [])}
        rates = [old.get(r["sd"], r) | {"rate": r["rate"], "tca": r["tca"]} for r in t["rates"]]
        rates += [r for k, r in old.items() if k not in {x["sd"] for x in rates}]   # a district not read this time keeps its rate
        rates.sort(key=lambda r: int(r["sd"]))
        top = next(r["rate"] for r in rates if r["sd"] == SD_DEFAULT)
        return {"levy.rates": rates, "levy.year": str(t["year"]), "defaults.tax": top}
    step("levy", "Property tax by tax code area", levy_read, levy_apply, grow=True)

    # The two PDFs scripts can't read: watch for a newer document.
    for key, label, pages, pat in (("permits", "Building permit fee schedule", FEE_PAGES, r"development-fee-schedule-(20\d\d)(?:-[a-z0-9-]+)?\.pdf"),
                                   ("tif", "Transportation impact fees", (TIF_PAGE,), r"appendix-a-(20\d\d)-impact-fee-rate-schedules[a-z0-9-]*\.pdf")):
        raws = []
        for u in pages:
            try:
                raws.append(fetch(u))
            except Exception as error:  # noqa: BLE001
                print(f"charges: {u} didn't answer ({str(error)[:80]})", flush=True)
        docs = watch(raws, pat)
        newest = max(docs, key=lambda d: (re.search(r"20\d\d", d).group(0), d)) if docs else None
        was = src.get(key, {})
        rec = {"checked": stamp, "doc": CHECKED[key], "seen": docs, "sha256": sha("\n".join(docs))}
        year = int(re.search(r"20\d\d", CHECKED[key]).group(0))
        if not raws or not docs:
            rec["status"] = "failed"
            flags.append(f"{label}: couldn't see the city's list of schedules; the {year} figures stand.")
        elif re.search(r"20\d\d", newest).group(0) > str(year):
            rec["status"] = "new-document"
            if was.get("status") != "new-document" or was.get("newest") != newest:
                flags.append(f"{label}: the city has posted {newest}. The site still uses the {year} schedule ({CHECKED[key]}), "
                             "which scripts can't download; a person needs to read the new one and update data/proforma.json.")
            rec["newest"] = newest
        elif today.year > year:
            rec["status"] = "stale"
            if was.get("status") != "stale":
                flags.append(f"{label}: it's {today.year} and the city hasn't posted a newer schedule than {year}; the {year} figures stand.")
        else:
            rec["status"] = "ok"
        src[key] = rec

    S["checked"], S["flags"] = stamp, flags
    S["changes"] = (S.get("changes") or [])[-60:]
    if dry:
        print(json.dumps({"flags": flags, "sources": {k: {kk: vv for kk, vv in v.items() if kk != "table"} for k, v in src.items()}}, indent=1))
        return S, D
    touched = {c["path"].split(".")[0].split("[")[0] for c in S["changes"] if c["date"] == stamp}
    if touched:
        write_blocks(PROFORMA, D, touched)
    with open(STATE, "w") as f:
        json.dump(S, f, indent=1, ensure_ascii=False)
        f.write("\n")
    for line in flags:
        print("charges:", line, flush=True)
    if flags:
        comment(flags, today)
    return S, D


def write_blocks(path, D, keys):
    """Rewrite only the named top-level blocks of a hand-kept JSON file, in the layout each had (one line, or
    one item a line), leaving the rest of the file as it was; a new block goes in before "sources"."""
    s = open(path, encoding="utf-8").read()
    dec = json.JSONDecoder()
    for k in sorted(keys):
        m = re.search(r'\n "' + re.escape(k) + r'":\s*', s)
        if m:
            end = dec.raw_decode(s, m.end())[1]
            tall = "\n" in s[m.end():end]
            new = json.dumps(D[k], ensure_ascii=False, indent=1 if tall else None).replace("\n", "\n ")
            s = s[:m.end()] + new + s[end:]
        else:
            at = re.search(r'\n "sources":', s).start()
            s = s[:at] + f'\n "{k}": {json.dumps(D[k], ensure_ascii=False)},' + s[at:]
    assert json.loads(s) == D, "rewrite lost something"
    open(path, "w", encoding="utf-8").write(s)


def get_path(D, path):
    x = D
    for k in path.split("."):
        x = x.get(k) if isinstance(x, dict) else None
    return x


def set_path(D, path, v):
    keys = path.split(".")
    x = D
    for k in keys[:-1]:
        x = x.setdefault(k, {})
    x[keys[-1]] = v


def pdf_to_text(raw):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "f.pdf")
        open(p, "wb").write(raw)
        return subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True, check=True).stdout.decode("utf-8", "replace")


def sample_parcels(folder=os.path.join("data", "capacity")):
    """{school district: [parcel ids]}: PER_SD city parcels in each district the capacity tiles name (capacity.py's "sd");
    tiles from before that field get a spread of parcels under "?" instead, which still finds Spokane Public Schools."""
    by, spread = {}, []
    tiles = sorted(f for f in glob.glob(os.path.join(folder, "*-*.json")))
    for i, f in enumerate(tiles):
        for p in json.load(open(f)).get("parcels", []):
            if p.get("sd"):
                if len(by.setdefault(p["sd"], [])) < PER_SD:
                    by[p["sd"]].append(p["id"])
            elif i % max(1, len(tiles) // 6) == 0 and len(spread) < 6 and p.get("landValue"):
                spread.append(p["id"])
                break
    return by or {"?": spread}


def comment(flags, today):
    """Post the flags on issue 324 (GitHub only)."""
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        return
    body = (f"**Public charges check, {today:%B} {today.day}, {today.year}** (charges.py)\n\n" + "\n".join(f"- {f}" for f in flags) +
            "\n\nUpdated figures are already in data/proforma.json; held ones need a person. Details: data/charges.json.")
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/issues/{ISSUE}/comments", data=json.dumps({"body": body}).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", **UA}, method="POST")
    try:
        with net.urlopen(req, timeout=30):
            pass
    except Exception as error:  # noqa: BLE001
        print(f"charges: couldn't comment on issue {ISSUE} ({str(error)[:80]})", flush=True)


if __name__ == "__main__":
    run(dry="--dry" in sys.argv)
