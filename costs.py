"""Building cost checks from the Bureau of Labor Statistics (issue 324, step 5), monthly in market.yml.

Two public series stand beside the Atlas's cost estimate (proforma/cost-evidence.json says what each is):
  materials  Producer Price Index, inputs to new multifamily residential construction (WPUIP231120), monthly:
             the latest month and the same month a year before.
  labor      Occupational Employment and Wage Statistics, average hourly pay in construction and extraction jobs
             (SOC 47-0000) in Spokane, Seattle and the U.S., once a year (May figures, out each spring).

One request to the BLS public API (no key: 25 a day is plenty). Writes data/costs.json; a failed or odd answer keeps
the last good file. evidence.py passes the figures to the page (cost.materials, cost.labor in data/evidence.json); with no
file the page uses the hand-checked values in proforma/cost-evidence.json.

    python3 costs.py           # fetch and write data/costs.json
    python3 costs.py --dry     # fetch and print only
"""
import json
import os
import sys
import urllib.request
from datetime import date

import net

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "costs.json")
API = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)", "Content-Type": "application/json"}


def seed(root=HERE):
    return json.load(open(os.path.join(root, "proforma", "cost-evidence.json")))


def ask(ids, today):
    body = json.dumps({"seriesid": ids, "startyear": str(today.year - 3), "endyear": str(today.year)}).encode()
    with net.urlopen(urllib.request.Request(API, data=body, headers=UA), timeout=90) as r:
        return json.loads(r.read())


def months(series):
    """{"YYYY-MM": value} from one BLS series, monthly (M01-M12) or annual (A01, as May of that year for OEWS)."""
    out = {}
    for x in series.get("data", []):
        p, v = x.get("period", ""), x.get("value", "")
        try:
            v = float(v)
        except ValueError:
            continue   # "-" for a figure not published
        if p.startswith("M") and p != "M13":
            out[f"{x['year']}-{p[1:]}"] = v
        elif p == "A01":
            out[f"{x['year']}-05"] = v
    return out


def parse(answer, ce):
    """data/costs.json's content from the API's answer, or ValueError if anything looks wrong."""
    if answer.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError(f"BLS said {answer.get('status')}: {answer.get('message')}")
    got = {s["seriesID"]: months(s) for s in answer.get("Results", {}).get("series", [])}
    m, lab = ce["materials"], ce["labor"]
    ppi = got.get(m["series"], {})
    if not ppi:
        raise ValueError(f"no values for {m['series']}")
    last = max(ppi)
    ago = f"{int(last[:4]) - 1}{last[4:]}"
    if ago not in ppi:
        raise ValueError(f"{m['series']}: no value a year before {last}")
    materials = {"series": m["series"], "observed": last, "value": ppi[last], "yearAgo": ppi[ago]}
    if not (0.7 < materials["value"] / m["value"] < 1.4 and 0.8 < materials["value"] / materials["yearAgo"] < 1.3):
        raise ValueError(f"materials index out of range: {materials}")
    pay = {k: got.get(sid, {}) for k, sid in lab["series"].items()}
    common = set.intersection(*(set(v) for v in pay.values())) if all(pay.values()) else set()
    if not common:
        raise ValueError("no year with Spokane, Seattle and U.S. construction pay")
    yr = max(common)
    labor = {"observed": yr} | {k: pay[k][yr] for k in pay}
    if not all(15 < labor[k] < 120 and 0.7 < labor[k] / lab[k] < 1.5 for k in pay):
        raise ValueError(f"construction pay out of range: {labor}")
    return {"materials": materials, "labor": labor}


def run(today=None, fetch=ask, root=HERE, dry=False):
    today = today or date.today()
    ce = seed(root)
    ids = [ce["materials"]["series"]] + list(ce["labor"]["series"].values())
    try:
        new = parse(fetch(ids, today), ce)
    except Exception as e:   # noqa: BLE001  any failure keeps the last good file
        print(f"costs.py: kept the last good figures ({e})")
        return None
    new = {"checked": today.isoformat()} | new
    print(json.dumps(new))
    if not dry:
        out = os.path.join(root, "data", "costs.json")
        with open(out, "w") as f:
            json.dump(new, f, indent=1)
            f.write("\n")
    return new


if __name__ == "__main__":
    run(dry="--dry" in sys.argv)
