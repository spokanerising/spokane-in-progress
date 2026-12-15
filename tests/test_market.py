"""market.py (issue 314): loan rates and Zillow's figures, parsed offline."""
import os, sys
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import market as mk

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

# The New York Fed's SOFR answer: the newest day wins.
nyfed = '{"refRates":[{"effectiveDate":"2026-12-09","type":"SOFR","percentRate":4.22},{"effectiveDate":"2026-12-10","type":"SOFR","percentRate":4.18}]}'
check(mk.sofr(nyfed) == (0.0418, "2026-12-10"), mk.sofr(nyfed))

# The Treasury's yield curve CSV: newest row, by its "10 Yr" column (its columns change; never by position).
treas = 'Date,"1 Mo","3 Mo","10 Yr","30 Yr"\n12/10/2026,4.30,4.31,4.12,4.80\n12/09/2026,4.29,4.30,4.15,4.81\n'
check(mk.ten_year(treas) == (0.0412, "2026-12-10"), mk.ten_year(treas))
check(mk.ten_year('Date,"10 Yr"\n') is None, "an empty month")

# Early in a month the Treasury's file is empty: last month's rows are used.
calls = []
def fake_get(url, timeout=0):
    calls.append(url)
    if "nyfed" in url or "newyorkfed" in url:
        return nyfed
    return 'Date,"10 Yr"\n' if "202612" in url else treas
real = mk.get
mk.get = fake_get
try:
    r = mk.fetch_rates(date(2026, 12, 1))
finally:
    mk.get = real
check(r["sofr"] == 0.0418 and r["t10"] == 0.0412 and "202611" in calls[-1], f"falls back a month: {r}, {calls}")

# Zillow: Spokane County ZIP codes only, the newest month, and the city's medians.
head = "RegionID,SizeRank,RegionName,RegionType,StateName,State,City,Metro,CountyName,2026-09-30,2026-10-31\n"
rows = [f"{i},{i},992{i:02d},zip,WA,WA,{'Spokane' if i < 8 else 'Spokane Valley'},\"Spokane, WA\",Spokane County,{1000 + i},{1100 + i * 10}" for i in range(1, 13)]
rows.append('9,9,98101,zip,WA,WA,Seattle,"Seattle, WA",King County,2500,2600')
rows.append('10,10,99299,zip,WA,WA,Spokane,"Spokane, WA",Spokane County,1300,')      # no figure this month: last month's
rent = head + "\n".join(rows) + "\n"
value = rent.replace(",1", ",30")   # different numbers, same shape
new = "RegionID,SizeRank,RegionName,RegionType,StateName,2026-08-31,2026-09-30\n1,100,\"Spokane, WA\",msa,WA,449995,463972.5\n"
m = mk.zillow({"rent": rent, "value": value}, new)
check("98101" not in m["zip"] and len(m["zip"]) == 13, f"Spokane County only: {sorted(m['zip'])}")
check(m["zip"]["99201"]["rent"] == 1110 and m["zip"]["99299"]["rent"] == 1300, m["zip"]["99201"])
check(m["city"]["rent"] == 1145 and m["month"]["rent"] == "2026-10", f"median of the city's ZIP codes: {m['city']}")
check(m["newHome"] == {"price": 463972, "month": "2026-09"} or m["newHome"] == {"price": 463973, "month": "2026-09"}, m["newHome"])
check("county" not in m, "no county file: no county figure")
chead = "RegionID,SizeRank,RegionName,RegionType,StateName,State,Metro,StateCodeFIPS,MunicipalCodeFIPS,2026-09-30,2026-10-31\n"
county = chead + '1,1,Spokane County,county,WA,WA,"Spokane, WA",53,63,1480,1495.4\n2,2,Spokane County,county,MO,MO,x,29,1,900,910\n3,3,King County,county,WA,WA,x,53,33,2500,2600\n'
mc = mk.zillow({"rent": rent, "value": value}, new, county)
check(mc["county"] == {"rent": 1495, "month": "2026-10"} and mc["zip"] == m["zip"], f"Spokane County, Wash., only: {mc.get('county')}")
try:
    mk.zillow({"rent": head}, new)
    check(False, "an empty file must fail")
except ValueError:
    check(True, "an empty file fails, so the last good file stays")

# Rates by month for the backtest (issue 336): averages of each month's days or weeks.
check(mk.sofr_months('{"refRates":[{"effectiveDate":"2022-03-01","percentRate":0.05},{"effectiveDate":"2022-03-02","percentRate":0.07},'
                     '{"effectiveDate":"2023-01-03","percentRate":4.3}]}') == {"2022-03": 0.0006, "2023-01": 0.043}, "SOFR by month")
check(mk.ten_year_months('Date,"10 Yr"\n03/02/2022,1.80\n03/01/2022,1.70\n02/28/2022,N/A\n') == {"2022-03": 0.0175}, "10-year by month")
pm = "date,pmms30,pmms15\n12/27/2018,4.55,4.01\n1/3/2019,4.51,3.99\n1/10/2019,4.45,3.88\n2023-10-26,7.79,7.03\n"
check(mk.pmms_months(pm) == {"2019-01": 0.0448, "2023-10": 0.0779}, f"mortgage by month, from 2019: {mk.pmms_months(pm)}")
calls = []
def hist_get(url, timeout=0):
    calls.append(url)
    if "newyorkfed" in url:
        raise RuntimeError("down")
    if "freddiemac" in url:
        return pm
    y = url.split("field_tdr_date_value=")[1][:4]
    return f'Date,"10 Yr"\n12/02/{y},2.00\n'
mk.get = hist_get
try:
    h = mk.fetch_history(date(2020, 3, 1), old={"months": {"2019-12": {"t10": 0.019, "sofr": 0.0155}, "2019-06": {"sofr": 0.024}}})
finally:
    mk.get = real
check(not any("value=2019" in u for u in calls) and any("value=2020" in u for u in calls), f"a finished year read once: {calls}")
check(h["months"]["2019-12"] == {"t10": 0.019, "sofr": 0.0155} and h["months"]["2020-12"] == {"t10": 0.02}
      and h["months"]["2019-01"] == {"mortgage": 0.0448} and h["errors"] == ["SOFR: down"], f"a failed source keeps its months: {h}")

print(f"test_market: {ok} checks passed")
