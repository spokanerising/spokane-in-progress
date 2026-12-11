"""One-time check (issue 314): can GitHub's machines reach free loan-rate feeds,
and does the city's GIS publish the transportation impact fee service areas?
Prints what it finds. Changes nothing; never fails the run.

    python3 tools/rates_fee_probe.py
"""
import json
import urllib.request

AGENT = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
RATES = [
    ("FRED 10-year Treasury CSV", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10"),
    ("FRED SOFR CSV", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=SOFR"),
    ("FRED 30-year mortgage CSV", "https://fred.stlouisfed.org/graph/fredgraph.csv?id=MORTGAGE30US"),
    ("New York Fed SOFR", "https://markets.newyorkfed.org/api/rates/secured/sofr/last/1.json"),
    ("Treasury yield curve CSV", "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/all/202612?type=daily_treasury_yield_curve&field_tdr_date_value_month=202612&page&_format=csv"),
]
ROOTS = ["https://services.spokanegis.org/arcgis/rest/services", "https://gismo.spokanecounty.org/arcgis/rest/services"]
WORDS = ("impact", "fee", "service area", "servicearea", "tif")


def get(url, n=3_000_000):
    req = urllib.request.Request(url, headers=AGENT)
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read(n)


def main():
    for name, url in RATES:
        try:
            body = get(url)
            print(f"{name}: OK, {len(body):,} bytes; ends {body[-160:]!r}")
        except Exception as e:  # noqa: BLE001
            print(f"{name}: FAILED {type(e).__name__}: {str(e)[:150]}")
    for root in ROOTS:
        try:
            top = json.loads(get(root + "?f=json"))
        except Exception as e:  # noqa: BLE001
            print(f"{root}: FAILED {e}")
            continue
        services = list(top.get("services", []))
        for folder in top.get("folders", []):
            try:
                services += json.loads(get(f"{root}/{folder}?f=json")).get("services", [])
            except Exception as e:  # noqa: BLE001
                print(f"{root}/{folder}: FAILED {e}")
        print(f"{root}: {len(services)} services")
        for s in services:
            if s.get("type") not in ("MapServer", "FeatureServer"):
                continue
            url = f"{root}/{s['name']}/{s['type']}"
            try:
                layers = json.loads(get(url + "/layers?f=json")).get("layers", [])
            except Exception as e:  # noqa: BLE001
                print(f"  {url}: FAILED {str(e)[:80]}")
                continue
            for lyr in layers:
                nm = (lyr.get("name") or "").lower()
                fields = " ".join((f.get("name") or "") for f in lyr.get("fields") or [])
                if any(w in nm for w in WORDS) or "impact" in fields.lower():
                    print(f"  MATCH {url}/{lyr.get('id')}: {lyr.get('name')} [{lyr.get('geometryType')}] fields: {fields[:300]}")


if __name__ == "__main__":
    main()
