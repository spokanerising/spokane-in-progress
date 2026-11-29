"""County parcel facts for the project page (#88, phase 2): what's on the site,
the assessed land value and the last sale.

Sources (Spokane County, gismo.spokanecounty.org), by parcel number (PID_NUM):

  SCOUT/PropertyLookup/MapServer/0   prop_use_desc ("Two-to-Four Unit"),
                                     document_date, gross_sale_price,
                                     transfer_type (the deed), excise_nbr
  Assessor/SCOUTSimple/MapServer/0   land_value, asmt_year
  SmartGov/SmartGov_Parcels/MapServer/2  vacant_land_flag

Owner and taxpayer fields sit in the same services. The build asks for named
fields only, never "*", so no name ever enters the data.

The county has no building value, total value or year built in its map
services (Phase 0, #88); those live only on SCOUT's web pages, which this
site doesn't scrape.

Rules:
- Cached in data/parcel-facts.json and asked again after 30 days.
- "Before construction." Once a project is built, the county's property use
  turns into the new building. The first reading of each parcel is kept in
  data/parcel-before.json with the project's stage at the time, and never
  overwritten. Projects that haven't started show today's reading ("On the
  site now"). Projects under construction or complete show the saved
  reading ("Before construction") only if it was taken before construction;
  otherwise nothing.
- Sales: the most recent real sale across the project's parcels. Prices
  under $1,000 and deeds that aren't sales (quitclaims, trustee's and
  sheriff's deeds, gifts) are left out. Parcels sold in one deal (one excise
  number) count as one sale.
- Fails soft: if the county doesn't answer, cached readings stand and the
  build notes say so.

Standard library only.
"""
import os
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

import site_facts

GISMO = "https://gismo.spokanecounty.org/arcgis/rest/services"
LOOKUP = f"{GISMO}/SCOUT/PropertyLookup/MapServer/0/query"
SIMPLE = f"{GISMO}/Assessor/SCOUTSimple/MapServer/0/query"
SMARTGOV = f"{GISMO}/SmartGov/SmartGov_Parcels/MapServer/2/query"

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


def assign(projects, ask=ask_county, now=None):
    """Adds siteUse, siteUseWhen, landValue, landValueYear and lastSale.
    Projects need "parcels" (site_facts.assign runs first)."""
    now = now or site_facts.today()
    facts = site_facts.load(FACTS_PATH, {})
    before = site_facts.load(BEFORE_PATH, {})
    stale = (now - timedelta(days=REFRESH_DAYS)).isoformat()
    warnings = []

    pins = sorted({pin for p in projects for pin in p.get("parcels") or []})
    wanted = [pin for pin in pins if (facts.get(pin) or {}).get("checked", "") < stale]
    changed = False
    for i in range(0, len(wanted), BATCH):
        batch = wanted[i:i + BATCH]
        try:
            answers = ask(batch)
        except Exception as error:  # noqa: BLE001
            warnings.append(f"Parcel facts: the county's property service didn't answer ({error}); "
                            "kept the saved readings.")
            break
        for pin in batch:
            facts[pin] = {**answers.get(pin, {}), "checked": now.isoformat()}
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
        for key in ("siteUse", "siteUseWhen", "landValue", "landValueYear", "lastSale"):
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
            s = facts[pin].get("sale")
            if real_sale(s):
                key = s.get("excise") or f"{s['date']}|{s['price']}"
                sales.setdefault(key, {**s, "pins": set()})["pins"].add(pin)
        if sales:
            last = max(sales.values(), key=lambda s: s["date"])
            p["lastSale"] = {"date": last["date"], "price": int(last["price"]),
                             "parcels": len(last["pins"]), "of": len(mine)}
    return warnings
