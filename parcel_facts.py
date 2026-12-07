"""County parcel facts for the project page (#88, phase 2): what's on the site,
the assessed land value and the last sale.

Sources (Spokane County, gismo.spokanecounty.org), by parcel number (PID_NUM):

  SCOUT/PropertyLookup/MapServer/0   prop_use_desc ("Two-to-Four Unit"),
                                     document_date, gross_sale_price,
                                     transfer_type (the deed), excise_nbr
  Assessor/SCOUTSimple/MapServer/0   land_value, asmt_year
  SmartGov/SmartGov_Parcels/MapServer/2  vacant_land_flag
  OpenData/Property/MapServer, group "Sales": one layer per year from 2015
                                     (Parcel, gross_sale_price, document_date,
                                     excise_nbr); sales above $0 only
  SCOUT's parcel page (cp.spokanecounty.org/scout/.../Summary.aspx?PID=):
                                     the "Assessed Value" table, five tax
                                     years of taxable, total and land value

Owner and taxpayer fields sit in the same services. The build asks for named
fields only, never "*", so no name ever enters the data.

The county has no building value, total value or year built in its map
services (Phase 0, #88). Value history comes from SCOUT's parcel page, read
once a month per project parcel (never for houses), one page at a time.
Years the page no longer shows are kept, so the history grows.

Rules:
- Cached in data/parcel-facts.json and asked again after 30 days.
- "Before construction." Once a project is built, the county's property use
  turns into the new building. The first reading of each parcel is kept in
  data/parcel-before.json with the project's stage at the time, and never
  overwritten. Projects that haven't started show today's reading ("On the
  site now"). Projects under construction or complete show the saved
  reading ("Before construction") only if it was taken before construction;
  otherwise nothing.
- Sales: every real sale across the project's parcels, newest first; the
  newest is lastSale. Prices
  under $1,000 and deeds that aren't sales (quitclaims, trustee's and
  sheriff's deeds, gifts) are left out. Parcels sold in one deal (one excise
  number) count as one sale.
- Fails soft: if the county doesn't answer, cached readings stand and the
  build notes say so.

Standard library only.
"""
import html
import os
import re
import time
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

import net
import site_facts

GISMO = "https://gismo.spokanecounty.org/arcgis/rest/services"
LOOKUP = f"{GISMO}/SCOUT/PropertyLookup/MapServer/0/query"
SIMPLE = f"{GISMO}/Assessor/SCOUTSimple/MapServer/0/query"
SMARTGOV = f"{GISMO}/SmartGov/SmartGov_Parcels/MapServer/2/query"
OPEN_PROPERTY = f"{GISMO}/OpenData/Property/MapServer"
SCOUT_PAGE = "https://cp.spokanecounty.org/scout/propertyinformation/Summary.aspx"
HISTORY = 2          # bump to ask every parcel again for its history
HISTORY_PER_RUN = 80   # older readings given history per build
SCOUT_GIVE_UP = 3    # SCOUT failures in a row before the build stops asking it

FACTS_PATH = os.path.join("data", "parcel-facts.json")
BEFORE_PATH = os.path.join("data", "parcel-before.json")
REFRESH_DAYS = 30
BATCH = 60

BUILT = {"Under Construction", "Complete"}
MIN_PRICE = 1000
NOT_A_SALE = re.compile(r"quit\s*-?\s*claim|trustee|sheriff|treasurer|tax\s+(title|deed)|gift|lis\s+pendens|easement|affidavit|"
                        r"death|deed\s+of\s+trust|release|correction|re-?record|^\s*other\s*$", re.I)

# The county's property-use words, made readable. Anything not listed keeps
# the county's own words in sentence case.
USE_WORDS = {
    "vacant land": "vacant land",
    "single unit": "single-family home",
    "two-to-four unit": "building with two to four homes",
    "five-plus unit": "apartment building (five or more homes)",
    "other residential": "other housing",
    "churches": "church",
    "wholesale": "wholesale business",
    "service - finance": "office (finance)",
}


def readable_use(words):
    words = re.sub(r"\s+", " ", (words or "").strip())
    if not words:
        return ""
    return USE_WORDS.get(words.lower(), words[0].upper() + words[1:].lower())


def epoch_date(ms):
    if not isinstance(ms, (int, float)):
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def query(url, pins, fields):
    quoted = ",".join("'%s'" % p.replace("'", "''") for p in pins)
    payload = site_facts.post_json(url, {
        "where": f"PID_NUM IN ({quoted})",
        "outFields": fields,
        "returnGeometry": "false",
        "f": "json",
    })
    if payload.get("error"):
        raise ValueError(payload["error"].get("message") or payload["error"])
    return [f.get("attributes") or {} for f in payload.get("features") or []]


def ask_county(pins):
    """{pin: {use, vacant, landValue, asmtYear, sale}} for up to BATCH parcels.
    Raises if the main service (PropertyLookup) doesn't answer; the other two
    are extras and fail quietly."""
    out = {pin: {} for pin in pins}
    for a in query(LOOKUP, pins, "PID_NUM,prop_use_desc,document_date,gross_sale_price,transfer_type,excise_nbr"):
        pin = (a.get("PID_NUM") or "").strip()
        if pin not in out:
            continue
        row = out[pin]
        if a.get("prop_use_desc"):
            row["use"] = a["prop_use_desc"].strip()
        date = epoch_date(a.get("document_date"))
        if date and (not row.get("sale") or date > row["sale"]["date"]):
            row["sale"] = {
                "date": date,
                "price": a.get("gross_sale_price"),
                "deed": (a.get("transfer_type") or "").strip(),
                "excise": (a.get("excise_nbr") or "").strip(),
            }
    try:
        for a in query(SIMPLE, pins, "PID_NUM,land_value,asmt_year"):
            pin = (a.get("PID_NUM") or "").strip()
            if pin in out and isinstance(a.get("land_value"), (int, float)):
                out[pin]["landValue"] = int(a["land_value"])
                out[pin]["asmtYear"] = a.get("asmt_year")
    except Exception:  # noqa: BLE001 - the extras never stop the main reading
        pass
    try:
        for a in query(SMARTGOV, pins, "PID_NUM,vacant_land_flag"):
            pin = (a.get("PID_NUM") or "").strip()
            if pin in out and a.get("vacant_land_flag"):
                out[pin]["vacant"] = str(a["vacant_land_flag"]).strip().upper() in ("Y", "YES", "TRUE", "1")
    except Exception:  # noqa: BLE001
        pass
    return out


def sales_layers(get=None):
    """Ids of the county's yearly sales layers ("2015" ... this year), found
    from the service itself so a new year joins without a code change."""
    meta = (get or site_facts.get_json)(OPEN_PROPERTY, {"f": "json"})
    layers = meta.get("layers") or []
    group = next((x["id"] for x in layers if (x.get("name") or "").strip().lower() == "sales"), None)
    return [x["id"] for x in layers
            if group is not None and x.get("parentLayerId") == group and re.fullmatch(r"\d{4}", (x.get("name") or "").strip())]


def ask_sales(pins, layers):
    """{pin: [{date, price, excise}]} from the yearly sales layers."""
    out = {pin: [] for pin in pins}
    quoted = ",".join("'%s'" % p.replace("'", "''") for p in pins)
    for layer in layers:
        payload = site_facts.post_json(f"{OPEN_PROPERTY}/{layer}/query", {
            "where": f"Parcel IN ({quoted})",
            "outFields": "Parcel,gross_sale_price,document_date,excise_nbr",
            "returnGeometry": "false",
            "f": "json",
        })
        for f in payload.get("features") or []:
            a = f.get("attributes") or {}
            pin, date = (a.get("Parcel") or "").strip(), epoch_date(a.get("document_date"))
            if pin in out and date and isinstance(a.get("gross_sale_price"), (int, float)):
                out[pin].append({"date": date, "price": a["gross_sale_price"],
                                 "excise": str(a.get("excise_nbr") or "").strip()})
    return out


def _cells(row, tag):
    return [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", c))).strip()
            for c in re.findall(rf"<{tag}\b[^>]*>(.*?)</{tag}>", row, re.S | re.I)]


def _number(text):
    text = (text or "").replace(",", "").replace("$", "").strip()
    return int(float(text)) if re.fullmatch(r"\d+(\.\d+)?", text) else None


def parse_values(page):
    """[{year, taxable, total, land}] from the "Assessed Value" table of a
    SCOUT parcel page, or [] when the page has none."""
    m = re.search(r'<table\b[^>]*id="[^"]*AssessedValue[^"]*"[^>]*>(.*?)</table>', page or "", re.S | re.I)
    if not m:
        return []
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", m.group(1), re.S | re.I)
    head = next((_cells(r, "th") for r in rows if "<th" in r.lower()), [])
    col = {name.lower(): i for i, name in enumerate(head)}
    need = {"year": col.get("tax year"), "taxable": col.get("taxable"), "total": col.get("market total"), "land": col.get("land")}
    if need["year"] is None or need["total"] is None:
        return []
    out = []
    for r in rows:
        cells = _cells(r, "td")
        if not cells:
            continue
        got = {k: _number(cells[i]) if i is not None and i < len(cells) else None for k, i in need.items()}
        if got["year"] and 1990 < got["year"] < 2100 and got["total"] is not None:
            out.append({k: v for k, v in got.items() if v is not None})
    return out


def fetch_scout(pin, timeout=30):
    url = f"{SCOUT_PAGE}?{urllib.parse.urlencode({'PID': pin})}"
    request = urllib.request.Request(url, headers=site_facts.HEADERS)
    with net.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def ask_history(pins, fetch=fetch_scout, layers=None, pause=1.0):
    """{pin: {"sales": [...], "values": [...]}} for project parcels. A pin
    leaves out "sales" or "values" when that source didn't answer, so the
    saved ones stand. Returns (answers, notes)."""
    out = {pin: {} for pin in pins}
    notes = []
    try:
        layers = sales_layers() if layers is None else layers
        for pin, sales in ask_sales(pins, layers).items():
            out[pin]["sales"] = sales
    except Exception as error:  # noqa: BLE001
        notes.append(f"Parcel facts: the county's sales data didn't answer ({error}); kept the saved sales.")
    misses = failed = 0
    for i, pin in enumerate(pins):
        if misses >= SCOUT_GIVE_UP:
            failed += len(pins) - i
            break
        try:
            out[pin]["values"] = parse_values(fetch(pin))
            misses = 0
        except Exception:  # noqa: BLE001
            misses += 1
            failed += 1
        if pause and i + 1 < len(pins):
            time.sleep(pause)
    if failed:
        notes.append(f"Parcel facts: SCOUT didn't answer for {failed} of {len(pins)} parcels; kept their saved values.")
    return out, notes


def merge_values(old, new):
    """New years replace old ones; years SCOUT no longer shows are kept."""
    by = {v["year"]: v for v in old or [] if isinstance(v, dict) and v.get("year")}
    by.update({v["year"]: v for v in new or []})
    return [by[y] for y in sorted(by, reverse=True)]


def known(reading):
    """True when the county said something about the parcel."""
    return bool(reading) and any(k in reading for k in ("use", "vacant", "landValue", "sale"))


def real_sale(sale):
    if not sale or not isinstance(sale.get("price"), (int, float)) or sale["price"] < MIN_PRICE:
        return False
    return not NOT_A_SALE.search(sale.get("deed") or "")


def use_text(readings):
    """'Single-family home' / 'Two single-family homes and vacant land'-style
    summary of several parcels' readings, or '' when none says anything."""
    words = []
    for r in readings:
        if r.get("vacant"):
            words.append("vacant land")
        elif r.get("use"):
            words.append(readable_use(r["use"]))
    if not words:
        return ""
    counts = Counter(words)
    parts = [w if n == 1 else f"{w} ({n} parcels)" for w, n in counts.items()]
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return text[0].upper() + text[1:]


def assign(projects, ask=ask_county, history=ask_history, now=None):
    """Adds siteUse, siteUseWhen, landValue, landValueYear, lastSale, sales
    and values.
    Projects need "parcels" (site_facts.assign runs first)."""
    now = now or site_facts.today()
    facts = site_facts.load(FACTS_PATH, {})
    before = site_facts.load(BEFORE_PATH, {})
    stale = (now - timedelta(days=REFRESH_DAYS)).isoformat()
    warnings = []

    pins = sorted({pin for p in projects for pin in p.get("parcels") or []})
    wanted = [pin for pin in pins if (facts.get(pin) or {}).get("checked", "") < stale]
    # Parcels read before history existed join a few dozen a day, so the
    # first fill doesn't stretch one morning's build.
    wanted += [pin for pin in pins if pin not in wanted
               and (facts.get(pin) or {}).get("history", 0) < HISTORY][:HISTORY_PER_RUN]
    changed = False
    for i in range(0, len(wanted), BATCH):
        batch = wanted[i:i + BATCH]
        try:
            answers = ask(batch)
        except Exception as error:  # noqa: BLE001
            warnings.append(f"Parcel facts: the county's property service didn't answer ({error}); "
                            "kept the saved readings.")
            break
        try:
            past, notes = history(batch)
        except Exception as error:  # noqa: BLE001
            past, notes = {}, [f"Parcel facts: no sales or value history this time ({error})."]
        warnings.extend(n for n in notes if n not in warnings)
        for pin in batch:
            old = facts.get(pin) or {}
            row = {**answers.get(pin, {}), "checked": now.isoformat(), "history": HISTORY}
            mine = past.get(pin) or {}
            row["sales"] = mine["sales"] if "sales" in mine else old.get("sales", [])
            row["values"] = merge_values(old.get("values"), mine.get("values"))
            for key in ("sales", "values"):
                if not row[key]:
                    row.pop(key)
            facts[pin] = row
        changed = True

    # The first reading of each parcel, with the project's stage at the time.
    stage_of = {}
    for p in projects:
        for pin in p.get("parcels") or []:
            stage_of.setdefault(pin, p.get("status"))
    before_changed = False
    for pin in pins:
        r = facts.get(pin)
        if pin in before or not r or not (r.get("use") or r.get("vacant") is not None):
            continue
        before[pin] = {"use": r.get("use"), "vacant": r.get("vacant"), "seen": now.isoformat(),
                       "stage": stage_of.get(pin)}
        before_changed = True

    if changed:
        site_facts.save(FACTS_PATH, facts)
    if before_changed:
        site_facts.save(BEFORE_PATH, before)

    for p in projects:
        for key in ("siteUse", "siteUseWhen", "landValue", "landValueYear", "lastSale", "sales", "values"):
            p.pop(key, None)
        mine = [pin for pin in p.get("parcels") or [] if known(facts.get(pin))]
        if not mine or len(mine) < len(p.get("parcels") or []):
            continue   # all parcels or nothing: a partial picture would mislead
        readings = [facts[pin] for pin in mine]

        if p.get("status") in BUILT:
            olds = [before.get(pin) for pin in mine]
            if all(o and o.get("stage") not in BUILT for o in olds):
                text = use_text(olds)
                if text:
                    p["siteUse"], p["siteUseWhen"] = text, "before"
        else:
            text = use_text(readings)
            if text:
                p["siteUse"], p["siteUseWhen"] = text, "now"

        values = [r.get("landValue") for r in readings]
        if all(isinstance(v, int) and v > 0 for v in values):
            p["landValue"] = sum(values)
            years = [r.get("asmtYear") for r in readings if isinstance(r.get("asmtYear"), int)]
            if years:
                p["landValueYear"] = max(years)

        sales = {}
        for pin in mine:
            # The latest sale carries its deed; the yearly layers don't, so a
            # deed seen on the latest sale is applied to the same excise.
            latest = facts[pin].get("sale") or {}
            deeds = {latest.get("excise"): latest.get("deed")} if latest.get("excise") else {}
            for s in ([latest] if latest else []) + list(facts[pin].get("sales") or []):
                s = {**s, "deed": s.get("deed") or deeds.get(s.get("excise")) or ""}
                if not real_sale(s):
                    continue
                key = s.get("excise") or f"{s['date']}|{s['price']}"
                sales.setdefault(key, {**s, "pins": set()})["pins"].add(pin)
        if sales:
            ordered = sorted(sales.values(), key=lambda s: s["date"], reverse=True)
            p["sales"] = [{"date": s["date"], "price": int(s["price"]), "parcels": len(s["pins"]), "of": len(mine)}
                          for s in ordered]
            p["lastSale"] = p["sales"][0]

        # Value history: a year counts only when every parcel has it.
        have = [{v["year"]: v for v in facts[pin].get("values") or [] if isinstance(v.get("total"), int)} for pin in mine]
        years = set.intersection(*(set(h) for h in have))
        rows = []
        for y in sorted(years, reverse=True):
            row = {"year": y, "total": sum(h[y]["total"] for h in have)}
            if all(isinstance(h[y].get("land"), int) for h in have):
                row["land"] = sum(h[y]["land"] for h in have)
            rows.append(row)
        if rows:
            p["values"] = rows
    return warnings
