"""Market figures for the Development Atlas pro forma (issue 314): loan rates
weekly, Zillow's rents and home values by ZIP code monthly. Standard library only.

  python3 market.py --rates    data/rates.json:  SOFR (New York Fed) and the 10-year
                               Treasury yield (Treasury), both free with no key; and
                               data/rates-history.json: each month's average SOFR,
                               10-year yield and 30-year mortgage rate (Freddie Mac)
                               since 2019, so the backtest can score a project at the
                               rates of the month it filed (issue 336)
  python3 market.py --zillow   data/market.json: Zillow's typical rent (ZORI), home
                               value (ZHVI), and condo value for each ZIP code in
                               Spokane County, the city's medians, and the Spokane
                               metro's median new-home sale price. Free with credit
                               to Zillow.

Runs on GitHub (.github/workflows/market.yml). A source that fails keeps the
last good file; the page falls back to data/proforma.json's figures.
"""
import csv
import io
import json
import os
import statistics
import sys
import urllib.request
from datetime import date, timedelta

import net

UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
SOFR = "https://markets.newyorkfed.org/api/rates/secured/sofr/last/5.json"
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/all/{m}"
            "?type=daily_treasury_yield_curve&field_tdr_date_value_month={m}&page&_format=csv")
Z = "https://files.zillowstatic.com/research/public_csvs"
ZILLOW = {
    "rent": f"{Z}/zori/Zip_zori_uc_sfrcondomfr_sm_month.csv",
    "value": f"{Z}/zhvi/Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
    "condo": f"{Z}/zhvi/Zip_zhvi_uc_condo_tier_0.33_0.67_sm_sa_month.csv",
}
COUNTY_RENT = f"{Z}/zori/County_zori_uc_sfrcondomfr_sm_month.csv"   # the bridge from the UW county survey to a ZIP (issue 336)
NEW_HOMES = f"{Z}/new_con_median_sale_price/Metro_new_con_median_sale_price_uc_sfrcondo_month.csv"
SOFR_SINCE = "https://markets.newyorkfed.org/api/rates/secured/sofr/search.json?startDate={start}&endDate={end}"
TREASURY_YEAR = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all"
                 "?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
PMMS_CSV = "https://www.freddiemac.com/pmms/docs/PMMS_history.csv"
HISTORY_FROM = 2019
RATES_OUT = os.path.join("data", "rates.json")
HISTORY_OUT = os.path.join("data", "rates-history.json")
MARKET_OUT = os.path.join("data", "market.json")


def get(url, timeout=120):
    with net.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


# ---- loan rates -------------------------------------------------------------

def sofr(text):
    """(rate as a share, date) from the New York Fed's answer."""
    rows = [r for r in json.loads(text).get("refRates", []) if r.get("percentRate") is not None]
    if not rows:
        raise ValueError("no SOFR in the answer")
    top = max(rows, key=lambda r: r["effectiveDate"])
    return round(float(top["percentRate"]) / 100, 5), top["effectiveDate"]


def ten_year(text):
    """(yield as a share, date) of the newest row of a Treasury yield-curve CSV, or None."""
    rows = list(csv.DictReader(io.StringIO(text)))
    rows = [r for r in rows if (r.get("10 Yr") or "").strip() not in ("", "N/A")]
    if not rows:
        return None
    def iso(d):
        m, day, y = d.split("/")
        return f"{y}-{m}-{day}"
    top = max(rows, key=lambda r: iso(r["Date"]))
    return round(float(top["10 Yr"]) / 100, 5), iso(top["Date"])


def fetch_rates(today=None):
    today = today or date.today()
    s, s_on = sofr(get(SOFR, 60))
    t = None
    for m in (today, today.replace(day=1) - timedelta(days=1)):   # early in a month, last month's rows
        t = ten_year(get(TREASURY.format(m=m.strftime("%Y%m")), 60))
        if t:
            break
    if not t:
        raise ValueError("no 10-year yield in the Treasury's files")
    return {"sofr": s, "sofrOn": s_on, "t10": t[0], "t10On": t[1], "fetched": today.isoformat(),
            "sources": {"sofr": "Federal Reserve Bank of New York", "t10": "U.S. Treasury, daily yield curve"}}


# ---- rates by month (issue 336: the backtest scores a project at its filing month's rates) -------------

def monthly(pairs):
    """{"YYYY-MM": average} from (ISO date, value) pairs."""
    by = {}
    for d, v in pairs:
        by.setdefault(d[:7], []).append(v)
    return {m: round(sum(v) / len(v), 5) for m, v in by.items()}


def sofr_months(text):
    return monthly((r["effectiveDate"], float(r["percentRate"]) / 100) for r in json.loads(text).get("refRates", [])
                   if r.get("percentRate") is not None and r.get("effectiveDate"))


def ten_year_months(text):
    def pairs():
        for r in csv.DictReader(io.StringIO(text)):
            v = (r.get("10 Yr") or "").strip()
            if v and v != "N/A":
                m, d, y = r["Date"].split("/")
                yield f"{y}-{m}-{d}", float(v) / 100
    return monthly(pairs())


def pmms_months(text):
    """Freddie Mac's weekly 30-year rate by month. Its columns are found by name, as in sales.pmms_csv()."""
    rows = list(csv.reader(io.StringIO(text)))
    head = [h.strip().lower() for h in rows[0]]
    di = next(i for i, h in enumerate(head) if "date" in h)
    ri = next(i for i, h in enumerate(head) if h in ("pmms30", "30yr", "30-yr frm") or "30" in h)
    def pairs():
        for r in rows[1:]:
            try:
                d = r[di].strip()
                if "/" in d:
                    m, day, y = d.split("/")
                    d = f"{y}-{int(m):02d}-{int(day):02d}"
                yield d[:10], float(r[ri]) / 100
            except (ValueError, IndexError):
                continue
    return monthly(p for p in pairs() if p[0][:4].isdigit() and int(p[0][:4]) >= HISTORY_FROM)


def fetch_history(today=None, old=None):
    """data/rates-history.json: each month's SOFR, 10-year yield and mortgage rate since 2019. A finished year's
    Treasury file is read once; a source that fails keeps its last months."""
    today = today or date.today()
    months = {m: dict(v) for m, v in ((old or {}).get("months") or {}).items()}
    def put(key, got):
        for m, v in got.items():
            if m >= f"{HISTORY_FROM}-01":
                months.setdefault(m, {})[key] = v
    errors = []
    try:
        put("sofr", sofr_months(get(SOFR_SINCE.format(start=f"{HISTORY_FROM}-01-01", end=today.isoformat()), 120)))
    except Exception as e:  # noqa: BLE001
        errors.append(f"SOFR: {e}")
    have = {m[:4] for m, v in months.items() if "t10" in v and m[5:] == "12"}
    for y in range(HISTORY_FROM, today.year + 1):
        if str(y) in have and y < today.year:
            continue
        try:
            put("t10", ten_year_months(get(TREASURY_YEAR.format(y=y), 120)))
        except Exception as e:  # noqa: BLE001
            errors.append(f"Treasury {y}: {e}")
    try:
        put("mortgage", pmms_months(get(PMMS_CSV, 120)))
    except Exception as e:  # noqa: BLE001
        errors.append(f"Freddie Mac: {e}")
    if not months:
        raise ValueError("; ".join(errors) or "no rates")
    return {"months": dict(sorted(months.items())), "fetched": today.isoformat(), "errors": errors,
            "sources": {"sofr": "Federal Reserve Bank of New York", "t10": "U.S. Treasury, daily yield curve",
                        "mortgage": "Freddie Mac Primary Mortgage Market Survey, 30-year fixed"},
            "note": "monthly averages of daily (SOFR, 10-year) and weekly (mortgage) rates, as shares"}


# ---- Zillow -----------------------------------------------------------------

def latest(row):
    """(month, value) of a Zillow row's newest month with a figure."""
    months = sorted(k for k in row if k[:4].isdigit() and (row[k] or "").strip())
    return (months[-1][:7], float(row[months[-1]])) if months else (None, None)


def county_rows(text, county="Spokane County", state="WA"):
    for row in csv.DictReader(io.StringIO(text)):
        if row.get("State") == state and row.get("CountyName") == county:
            yield row


def zillow(texts, new_homes_text, county_text=None):
    """data/market.json from the three ZIP files, the metro new-home file, and Zillow's county rent index (so a
    county survey figure can be adjusted to a ZIP code by ZIP / county, not ZIP / city)."""
    out = {"zip": {}, "city": {}, "month": {}}
    for key, text in texts.items():
        city = []
        for row in county_rows(text):
            month, v = latest(row)
            if v is None:
                continue
            out["zip"].setdefault(row["RegionName"].zfill(5), {})[key] = round(v)
            out["month"][key] = max(out["month"].get(key) or "", month)
            if row.get("City") == "Spokane":
                city.append(v)
        if city:
            out["city"][key] = round(statistics.median(city))
    for row in csv.DictReader(io.StringIO(new_homes_text)):
        if row.get("RegionName") == "Spokane, WA":
            month, v = latest(row)
            if v:
                out["newHome"] = {"price": round(v), "month": month}
    for row in csv.DictReader(io.StringIO(county_text or "")):
        if row.get("RegionName") == "Spokane County" and row.get("State") == "WA":
            month, v = latest(row)
            if v:
                out["county"] = {"rent": round(v), "month": month}
    if len(out["zip"]) < 10 or "rent" not in out["city"]:
        raise ValueError(f"only {len(out['zip'])} Spokane County ZIP codes in Zillow's files")
    out["fetched"] = date.today().isoformat()
    out["source"] = "Zillow Research: ZORI and ZHVI by ZIP code"
    return out


def save(path, data):
    with open(path, "w", encoding="utf-8") as h:
        json.dump(data, h, indent=1, sort_keys=True)
        h.write("\n")
    print(f"market: wrote {path}")


def main(args):
    failed = 0
    if "--rates" in args:
        try:
            save(RATES_OUT, fetch_rates())
        except Exception as e:  # noqa: BLE001 - keep the last good file
            print(f"market: rates failed ({e}); kept the last file")
            failed += 1
        try:
            h = fetch_history(old=json.load(open(HISTORY_OUT)) if os.path.exists(HISTORY_OUT) else None)
            save(HISTORY_OUT, h)
            for e in h["errors"]:
                print(f"market: rate history: {e}")
        except Exception as e:  # noqa: BLE001 - the backtest scores at today's rates until it works
            print(f"market: rate history failed ({e}); kept the last file")
    if "--zillow" in args:
        try:
            texts = {k: get(u, 600) for k, u in ZILLOW.items()}
            try:
                county = get(COUNTY_RENT, 300)
            except Exception as e:  # noqa: BLE001 - the ZIP figures still save; the bridge waits
                print(f"market: county rent index failed ({e})")
                county = None
            save(MARKET_OUT, zillow(texts, get(NEW_HOMES, 120), county))
        except Exception as e:  # noqa: BLE001
            print(f"market: Zillow failed ({e}); kept the last file")
            failed += 1
    return 1 if failed and failed == sum(a in args for a in ("--rates", "--zillow")) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
