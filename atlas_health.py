"""The Development Atlas's monthly health check (issue 324, step 7).

Reads the files the Atlas pro forma loads (data/proforma.json, rates, Zillow, the UW survey, county sales,
buyers, the evidence file) through the engine's own snapshot, so "older than usual" means exactly what the
card says, and adds the hand-checked figures in proforma/cost-evidence.json past their staleAfter date.
Prints what it found; on GitHub (GITHUB_TOKEN and GITHUB_REPOSITORY set) it comments on issue 324 when
anything is stale or missing, and stays quiet when all is well.

    python3 atlas_health.py            # check and, on GitHub, comment
    python3 atlas_health.py --dry      # check only
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date

import net

HERE = os.path.dirname(os.path.abspath(__file__))
ISSUE = 324
UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
NAMES = {"rates": "Loan rates (market.py, weekly)", "market": "Zillow rents and prices by ZIP code (market.py, monthly)",
         "growth": "Zillow's city rent index for rent growth (benefits.py)", "uw": "UW apartment survey (uw_rents.py, quarterly)",
         "sales": "County home sales (sales.py, monthly)", "mortgage": "Weekly mortgage rate (sales.py --buyers)",
         "income": "Census household incomes (sales.py --buyers)", "evidence": "The evidence file (evidence.py)",
         "limits": "City affordable rent limits (data/proforma.json rentLimits; the city posts each year's chart for June 15)",
         "utilities": "Housing authority utility allowances (data/proforma.json utilities; posted each Jan. 1)"}
FILES = {"proforma": "data/proforma.json", "rates": "data/rates.json", "market": "data/market.json", "benefits": "data/benefits.json",
         "uw": "data/uw-rents.json", "sales": "data/sales.json", "buyers": "data/buyers.json", "evidence": "data/evidence.json"}

JS = r"""
const E = require(process.argv[2]), files = JSON.parse(require("fs").readFileSync(process.argv[3], "utf8")), today = process.argv[4];
const snap = E.snapshot(files, today);
console.log(JSON.stringify(snap ? snap.prov : null));
"""


def load(root):
    out = {}
    for k, f in FILES.items():
        try:
            out[k] = json.load(open(os.path.join(root, f)))
        except (OSError, ValueError):
            out[k] = None   # a missing or broken file is what the card sees too
    return out


def prov(files, today, root=HERE):
    """The engine's freshness verdict for each source: {key: {live, observed, stale, ...}}, or None without proforma.json."""
    with tempfile.TemporaryDirectory() as d:
        js, fj = os.path.join(d, "h.js"), os.path.join(d, "files.json")
        open(js, "w").write(JS)
        json.dump(files, open(fj, "w"))
        r = subprocess.run(["node", js, os.path.join(root, "proforma", "engine.js"), fj, today], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(r.stderr[-500:])
    return json.loads(r.stdout)


def months_between(ym, today):
    y, m = map(int, ym[:7].split("-"))
    return (int(today[:4]) - y) * 12 + int(today[5:7]) - m


def hand_checked(today, root=HERE):
    """Hand-checked public figures past their staleAfter date."""
    try:
        ce = json.load(open(os.path.join(root, "proforma", "cost-evidence.json")))
    except (OSError, ValueError):
        return ["Public cost figures (proforma/cost-evidence.json): missing or unreadable"]
    out = []
    try:   # costs.py's monthly BLS figures stand in for the hand-checked ones while they're fresh
        ck = json.load(open(os.path.join(root, "data", "costs.json")))
    except (OSError, ValueError):
        ck = {}
    extra = [dict(ce[k], label=name) for k, name in (("escalation", "Cost escalation rate"), ("share", "Construction's share of cost")) if ce.get(k)]
    for k, name, keep in (("materials", "Materials price index", 6), ("labor", "Construction pay, Spokane and Seattle", 26)):
        if not ce.get(k):
            continue
        got = (ck.get(k) or {}).get("observed")
        if got and months_between(got, today) <= keep:
            continue
        extra.append(dict(ce[k], label=name + (f" (costs.py last read {got})" if got else " (costs.py hasn't run)")))
    for x in ce.get("items", []) + extra:
        if x.get("staleAfter") and today > x["staleAfter"]:
            out.append(f"{x.get('label') or x.get('id')}: due for a check since {x['staleAfter']} ({x.get('source', '')})")
    return out


def check(today, root=HERE):
    """Lines to report, one a problem; empty when every source is current."""
    files = load(root)
    if not files["proforma"]:
        return ["data/proforma.json is missing or broken: the Atlas can't price anything"]
    p = prov(files, today, root)
    out = []
    for k, v in (p or {}).items():
        if v.get("stale") or (k in ("rates", "market") and not v.get("live")):   # these two should always be live
            when = f"last observed {v['observed']}" if v.get("live") and v.get("observed") else "no file, or a file the Atlas can't read"
            out.append(f"{NAMES.get(k, k)}: older than usual ({when}){'' if v.get('live') else '; the card uses our own fallback figure'}")
    return out + hand_checked(today, root)


def comment(lines, today, title="Atlas data health", by="atlas_health.py",
            foot="The Atlas keeps using the last good figure and says so on the card. Re-run the refresh that owns each source, or check the source by hand."):
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo or not lines:
        return
    body = (f"**{title}, {today:%B} {today.day}, {today.year}** ({by})\n\n" + "\n".join(f"- {x}" for x in lines) +
            "\n\n" + foot)
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/issues/{ISSUE}/comments", data=json.dumps({"body": body}).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", **UA}, method="POST")
    try:
        with net.urlopen(req, timeout=30):
            pass
    except Exception as error:  # noqa: BLE001
        print(f"atlas_health: couldn't comment on issue {ISSUE} ({str(error)[:80]})", flush=True)


if __name__ == "__main__":
    t = date.today()
    found = check(t.isoformat())
    print("\n".join(found) or "atlas_health: every source is current")
    if "--dry" not in sys.argv:
        comment(found, t)
