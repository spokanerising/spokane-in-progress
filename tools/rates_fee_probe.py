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
Z = "https://files.zillowstatic.com/research/public_csvs"
MARKET = [   # (name, url, text that should appear for Spokane)
    ("Zillow rents by ZIP (ZORI)", f"{Z}/zori/Zip_zori_uc_sfrcondomfr_sm_month.csv", "99203"),
    ("Zillow rents by ZIP, apartments (ZORI multifamily)", f"{Z}/zori/Zip_zori_uc_mfr_sm_month.csv", "99203"),
    ("Zillow home values by ZIP (ZHVI)", f"{Z}/zhvi/Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv", "99203"),
    ("Zillow condo values by ZIP (ZHVI condo)", f"{Z}/zhvi/Zip_zhvi_uc_condo_tier_0.33_0.67_sm_sa_month.csv", "99203"),
    ("Zillow new-construction sale price, metro", f"{Z}/new_con_median_sale_price/Metro_new_con_median_sale_price_uc_sfrcondo_month.csv", "Spokane"),
    ("Census ZIP areas (TIGERweb ZCTA)", "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/PUMA_TAD_TAZ_UGA_ZCTA/MapServer?f=json", "ZCTA"),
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
    for name, url, want in MARKET:
        try:
            body = get(url, 400_000_000)
            lines = [ln for ln in body.decode("utf-8", "replace").splitlines() if want in ln]
            head = body.decode("utf-8", "replace").splitlines()[0]
            print(f"{name}: OK, {len(body):,} bytes, {len(lines)} lines with {want}; columns start {head[:160]!r}, end {head[-60:]!r}")
            for ln in lines[:3]:
                print(f"    {ln[:220]} ... {ln[-80:]}")
        except Exception as e:  # noqa: BLE001
            print(f"{name}: FAILED {type(e).__name__}: {str(e)[:150]}")
    for name, url in [("County land values layer", "https://gismo.spokanecounty.org/arcgis/rest/services/Assessor/SCOUTSimple/MapServer/0?f=json"),
                      ("City impact fee areas", "https://services.spokanegis.org/arcgis/rest/services/PublicData/Boundaries_WM_Dynamic/MapServer/16/query?where=1%3D1&outFields=TSAName&returnGeometry=false&f=json")]:
        try:
            d = json.loads(get(url))
            print(f"{name}: type {d.get('type')}, geometry {d.get('geometryType')}, fields {[x.get('name') for x in d.get('fields') or []][:15]}, "
                  f"values {[x.get('attributes') for x in d.get('features') or []][:10]}")
        except Exception as e:  # noqa: BLE001
            print(f"{name}: FAILED {e}")
    if True:
        return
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
