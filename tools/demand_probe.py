"""Which demand sources can GitHub's machines reach? (issue 381, PR B). Prints what
each one answers, also to the run's Summary page. Changes nothing; never fails.

  - SEPA checklists: the city's copies refuse scripts, so ask the Internet
    Archive for a saved copy of each housing checklist in data/sepa-index.json.
  - Census PUMS (renter homes built since 2015 in Spokane's PUMAs: bedrooms, cars).
  - HUD's LIHTC database on HUD's ArcGIS (bedroom counts per project).
  - Census Survey of Market Absorption tables page.

    python3 tools/demand_probe.py
"""
import json
import os
import re
import urllib.parse
import urllib.request

AGENT = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
HOUSING = re.compile(r"apartment|multi-?family|townhome|condo|housing|village|haven|lodge|nodo|prose|koz|"
                     r"millennium|garden|avenue|nevada|thrive|clarke|perry|hatch|avey|roots|jeff|timberline|"
                     r"moody|threshold|wellesley|lincoln|madison|freya|garland|vineyard|rustle|magnesium|cuba|"
                     r"regal|conklin|liberty|mckinley|peyton|hifumi|bethany|agnes|meadowglen|31st", re.I)
out = []


def get(url, limit=3_000_000):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=40) as r:
            return r.status, r.read(limit)
    except Exception as e:  # report every failure, never stop
        return f"{type(e).__name__}: {e}"[:160], b""


def say(line):
    print(line)
    out.append(line)


# 1. SEPA checklists in the Internet Archive.
idx = json.load(open(os.path.join("data", "sepa-index.json")))["reviews"]
housing = {k: v["checklist"] for k, v in idx.items() if v.get("checklist") and HOUSING.search(v["checklist"])}
say(f"## SEPA checklists in the Internet Archive ({len(housing)} housing of {len(idx)})")
saved = 0
for rec, url in sorted(housing.items()):
    st, body = get("https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe=""))
    snap = ((json.loads(body or b"{}").get("archived_snapshots") or {}).get("closest") or {}) if st == 200 else {}
    if snap.get("available"):
        saved += 1
    say(f"- {rec}: {'saved ' + snap.get('timestamp', '') if snap.get('available') else 'not saved'} ({st})")
say(f"**{saved} of {len(housing)} saved.**")
first = next(iter(sorted(housing.values())), None)
if first:   # can a direct Wayback fetch return the PDF bytes?
    st, body = get("https://web.archive.org/web/2026id_/" + first)
    say(f"Direct fetch of {first}: {st}, {len(body):,} bytes, starts {body[:5]!r}")

# 2. Census PUMS: Washington renter homes built 2015 or later, by bedrooms and vehicles.
q = ("https://api.census.gov/data/2023/acs/acs5/pums?get=PUMA,BDSP,VEH,RNTP,YRBLT,WGTP"
     "&for=state:53&TEN=3&YRBLT=2015:2023")
st, body = get(q)
say(f"## Census PUMS\n{st}, {len(body):,} bytes, starts `{body[:120]!r}`")

# 3. HUD LIHTC on HUD's ArcGIS.
st, body = get("https://services.arcgis.com/VTyQ9soqVukalItT/ArcGIS/rest/services?f=json")
names = [s["name"] for s in json.loads(body or b"{}").get("services", [])] if st == 200 else []
hits = [n for n in names if re.search(r"lihtc|tax.?credit", n, re.I)]
say(f"## HUD ArcGIS services\n{st}, {len(names)} services; LIHTC-like: {hits}")
for n in hits[:3]:
    base = f"https://services.arcgis.com/VTyQ9soqVukalItT/ArcGIS/rest/services/{n}/FeatureServer"
    st, body = get(base + "/0?f=json")
    fields = [f["name"] for f in json.loads(body or b"{}").get("fields", [])] if st == 200 else []
    say(f"- {n}: {st}; fields {fields[:80]}")
    st, body = get(base + "/0/query?" + urllib.parse.urlencode(
        {"where": "UPPER(PROJ_CTY) LIKE 'SPOKANE%'", "outFields": "*", "resultRecordCount": 2, "f": "json"}))
    say(f"  Spokane rows: {st}, starts `{body[:600]!r}`")

# 4. Survey of Market Absorption.
st, body = get("https://www.census.gov/programs-surveys/soma/data/tables.html")
links = sorted(set(re.findall(rb'href="([^"]+\.(?:xlsx?|csv))"', body)))[:12] if st == 200 else []
say(f"## SOMA tables page\n{st}, {len(body):,} bytes; files {links}")

if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write("\n".join(out) + "\n")
