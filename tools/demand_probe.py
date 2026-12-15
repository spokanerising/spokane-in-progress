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
    print(line, flush=True)
    out.append(line)


# 1. SEPA checklists in the Internet Archive.
idx = json.load(open(os.path.join("data", "sepa-index.json")))["reviews"]
housing = {k: v["checklist"] for k, v in idx.items() if v.get("checklist") and HOUSING.search(v["checklist"])}
say(f"## SEPA checklists in the Internet Archive ({len(housing)} housing of {len(idx)})")
# Read each saved copy with sepa.py's reader: homes, bedroom mix, parking, and the answers they came from.
import sys  # noqa: E402
sys.path.insert(0, ".")
import tempfile  # noqa: E402
import time  # noqa: E402

import sepa  # noqa: E402

say("## SEPA checklists read from the Internet Archive")
rows = []
for rec, url in sorted(housing.items()) if os.environ.get("SEPA") else []:   # slow: the Archive allows a few a minute
    st, body = get("https://archive.org/wayback/available?url=" + urllib.parse.quote(url, safe=""))
    snap = ((json.loads(body or b"{}").get("archived_snapshots") or {}).get("closest") or {}) if st == 200 else {}
    if not snap.get("available"):
        continue
    for wait in (0, 30, 60, 120):   # the Archive refuses bursts: pace and retry
        time.sleep(wait or 8)
        st, pdf = get(f"https://web.archive.org/web/{snap['timestamp']}id_/{url}", limit=60_000_000)
        if st == 200:
            break
    if st != 200 or not pdf.startswith(b"%PDF"):
        say(f"- {rec}: fetch {st}, {len(pdf):,} bytes")
        continue
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(pdf)
        f.flush()
        try:
            found = sepa.read_checklist(f.name)
            text = sepa.tidy(sepa._pdf_text(f.name))[:200_000]
        except Exception as e:  # noqa: BLE001 - report and go on
            say(f"- {rec}: unreadable ({e})")
            continue
    def near(pat, n):
        m = re.search(pat, text, re.I)
        return text[m.end():m.end() + n] if m else ""
    say(f"### {rec} {url.rsplit('/', 2)[-2]}")
    say("DESC: " + near(r"complete description of your proposal", 700))
    say("UNITS: " + near(r"how many units would be provided", 350))
    say("PARK: " + near(r"how many additional parking spaces", 300))
    ans = sepa.answers_from_text(text)
    row = {"record": rec, **{k: found.get(k) for k in ("name", "units", "unitMix", "parking", "stories", "method")},
           "housing": (ans.get("housing") or "")[:300], "park": (ans.get("parking") or "")[:300],
           "beds": sorted(set(m.lower() for m in re.findall(r"[^.]{0,60}\b(?:studio|bedroom|br\b|micro)[^.]{0,60}", text, re.I)))[:8]}
    rows.append(row)
    say("- " + json.dumps(row))
say(f"**{len(rows)} read.**")

# 2. Census PUMS (ACS 5-year 2023): Washington renter homes by PUMA, building size, year built, bedrooms, cars.
key = os.environ.get("CENSUS_API_KEY", "").strip()
q = ("https://api.census.gov/data/2023/acs/acs5/pums?get=BDSP,VEH,BLD,YRBLT,WGTP,TEN"
     "&for=public%20use%20microdata%20area:*&in=state:53&TEN=3" + (f"&key={key}" if key else ""))
st, body = get(q, limit=80_000_000)
say(f"## Census PUMS\n{st}, {len(body):,} bytes (key: {bool(key)})")
try:
    data = json.loads(body)
    h = data[0]
    agg = {}
    for r in data[1:]:
        d = dict(zip(h, r))
        puma, w = d.get("public use microdata area") or d.get("PUMA"), int(d["WGTP"] or 0)
        if not puma or not puma.startswith("105"):
            continue
        new = (d["YRBLT"] or "0").isdigit() and int(d["YRBLT"]) >= 2010
        big = d["BLD"] in ("06", "07", "08", "09", "6", "7", "8", "9")
        for g in ("all", "5+ built 2010+" if (new and big) else None, "2-4 built 2010+" if new and d["BLD"] in ("04", "05", "4", "5") else None):
            if not g:
                continue
            a = agg.setdefault(g, {"beds": [0] * 6, "cars": [0] * 7, "n": 0})
            b, v = min(5, int(d["BDSP"] or 0)), min(6, int(d["VEH"] or 0))
            a["beds"][b] += w
            a["cars"][v] += w
            a["n"] += 1
    st2, b2 = get("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/PUMA_TAD_TAZ_UGA_ZCTA/MapServer?f=json")
    lay = [x for x in json.loads(b2 or b"{}").get("layers", []) if "Microdata" in x.get("name", "")]
    say(f"TIGERweb PUMA layers: {[(x['id'], x['name']) for x in lay]}")
    spokane = set()
    for x in lay[:2]:
        st3, b3 = get(f"https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/PUMA_TAD_TAZ_UGA_ZCTA/MapServer/{x['id']}/query?"
                      + urllib.parse.urlencode({"geometry": "-117.53,47.58,-117.30,47.76", "geometryType": "esriGeometryEnvelope",
                                                "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "returnGeometry": "false", "f": "json"}))
        for ft in json.loads(b3 or b"{}").get("features", []):
            a = ft["attributes"]
            say(f"  {x['name']}: {a.get('PUMA') or a.get('PUMA20') or a.get('BASENAME')} {a.get('NAME')}")
            code = str(a.get("PUMA") or a.get("PUMA20") or "")
            if code:
                spokane.add(code[-5:])
    say(f"Spokane PUMAs: {sorted(spokane)}")
    agg = {}
    for r in data[1:]:
        d = dict(zip(h, r))
        puma, w = d.get("public use microdata area") or d.get("PUMA"), int(d["WGTP"] or 0)
        if puma not in spokane:
            continue
        new = (d["YRBLT"] or "0").isdigit() and int(d["YRBLT"]) >= 2010
        big = d["BLD"] in ("06", "07", "08", "09", "6", "7", "8", "9")
        for g in ("all", "5+ built 2010+" if (new and big) else None, "2-4 built 2010+" if new and d["BLD"] in ("04", "05", "4", "5") else None):
            if not g:
                continue
            a = agg.setdefault(g, {"beds": [0] * 6, "cars": [0] * 7, "n": 0})
            b, v = min(5, int(d["BDSP"] or 0)), min(6, int(d["VEH"] or 0))
            a["beds"][b] += w
            a["cars"][v] += w
            a["n"] += 1
    pumas = sorted({dict(zip(h, r)).get("public use microdata area") for r in data[1:]} - {None})
    say(f"PUMAs: {pumas}")
    for g, a in agg.items():
        say(f"- {g}: records {a['n']}, bedrooms 0..5+ {a['beds']}, vehicles 0..6+ {a['cars']}")
except Exception as e:  # noqa: BLE001
    say(f"PUMS unreadable: {e}; starts {body[:200]!r}")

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
        {"where": "PROJ_ST='WA' AND UPPER(PROJ_CTY) LIKE 'SPOKANE%'", "returnGeometry": "false", "f": "json",
         "outFields": "PROJECT,PROJ_ADD,PROJ_CTY,N_UNITS,LI_UNITS,N_0BR,N_1BR,N_2BR,N_3BR,N_4BR,YR_PIS,TRGT_POP,TRGT_ELD,TRGT_FAM"}))
    feats = json.loads(body or b"{}").get("features") or [] if st == 200 else []
    say(f"  Spokane rows: {st}, {len(feats)}")
    for ft in feats:
        say("  - " + json.dumps(ft.get("attributes")))

# 4. Survey of Market Absorption.
st, body = get("https://www.census.gov/programs-surveys/soma/data/tables.html")
links = sorted(set(re.findall(rb'href="([^"]+\.(?:xlsx?|csv))"', body)))[:12] if st == 200 else []
say(f"## SOMA tables page\n{st}, {len(body):,} bytes; files {links}")

if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write("\n".join(out) + "\n")
