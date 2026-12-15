"""Rent by ZIP code and bedrooms for the Atlas pro forma: HUD's Small Area Fair Market Rents (issue 381).

HUD sets a Fair Market Rent for every ZIP code in the Spokane metro, by bedrooms (studio to four), from the
rents recent movers paid there. The pro forma uses each ZIP code's figure against the metro's own Fair Market
Rent as its location adjustment, bedroom by bedroom, in place of Zillow's rent index, which mostly follows rented
houses and made small apartments in pricey ZIP codes look far too rich (a South Hill studio at $1,944).

Written into data/proforma.json "rentZip": { year, from, source, metro: [0..3], zips: [["99203", studio, .., four], ...] };
metro is the metro's own Fair Market Rent for the same year (rentLimits.fmr), when that year is there.
HUD publishes once a year (October 1); an unchanged table is left alone. A new one is applied only if it covers
at least 15 Spokane ZIP codes with every value between half and double the last year's.

    python3 safmr.py          fetch and apply
    python3 safmr.py --dry    print what would change, write nothing

Runs monthly in .github/workflows/market.yml. Standard library only (an .xlsx is a zip of XML).
"""
import io, json, os, re, sys, urllib.parse, urllib.request, zipfile
import xml.etree.ElementTree as ET
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
PF = os.path.join(HERE, "data", "proforma.json")
AGENT = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
BASE = "https://www.huduser.gov/portal/datasets/fmr/fmr{y}/"
NAMES = ["fy{y}_safmrs_revised.xlsx", "fy{y}_safmrs.xlsx"]
AREA = "Spokane"   # HUD's area name: "Spokane, WA MSA"
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def get(url, timeout=120):
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=timeout) as r:
        return r.read()


def rows(xlsx):
    """The first sheet's rows, as lists of strings."""
    z = zipfile.ZipFile(io.BytesIO(xlsx))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    sheet = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))[0]
    out = []
    for row in ET.fromstring(z.read(sheet)).iter("{%s}row" % NS["m"]):
        cells = {}
        for c in row.findall("m:c", NS):
            col = re.match(r"[A-Z]+", c.get("r")).group(0)
            i = 0
            for ch in col:
                i = i * 26 + ord(ch) - 64
            v = c.find("m:v", NS)
            is_ = c.find("m:is", NS)
            text = (shared[int(v.text)] if c.get("t") == "s" and v is not None else v.text if v is not None
                    else "".join(t.text or "" for t in is_.iter("{%s}t" % NS["m"])) if is_ is not None else "")
            cells[i - 1] = text or ""
        if cells:
            out.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return out


def parse(xlsx, area=AREA):
    """{ zip: [studio, 1, 2, 3, 4] } for the area's ZIP codes: the Small Area FMR itself, not the payment standards."""
    rs = rows(xlsx)
    head_i = next(i for i, r in enumerate(rs[:20]) if any("zip" in (c or "").lower() for c in r))
    head = [re.sub(r"\s+", " ", c or "").strip().lower() for c in rs[head_i]]
    zc = next(i for i, c in enumerate(head) if "zip" in c)
    ac = next(i for i, c in enumerate(head) if "name" in c)
    beds = []
    for b in range(5):
        beds.append(next(i for i, c in enumerate(head) if "safmr" in c and f"{b}br" in c.replace(" ", "") and "payment" not in c and "%" not in c))
    out = {}
    for r in rs[head_i + 1:]:
        if len(r) <= max(beds + [zc, ac]) or area.lower() not in (r[ac] or "").lower():
            continue
        try:
            out[str(int(float(r[zc]))).zfill(5)] = [int(round(float(r[i]))) for i in beds]
        except ValueError:
            continue
    return out


INDEX = "https://www.huduser.gov/portal/datasets/fmr/smallarea/index.html"


def links(today):
    """Candidate files, newest year first: the ones HUD's Small Area FMR page links, then the usual names."""
    fy = today.year + (1 if today.month >= 10 else 0)   # HUD's fiscal year starts October 1
    found = []
    try:
        page = get(INDEX).decode("utf-8", "replace")
        for href in re.findall(r'href="([^"]*safmrs?[^"]*\.xlsx)"', page, re.I):
            m = re.search(r"fy(\d{4})", href, re.I)
            if m:
                found.append((int(m.group(1)), urllib.parse.urljoin(INDEX, href)))
    except Exception as e:  # the usual names still get a try
        print(f"index: {type(e).__name__}: {e}"[:200])
    found.sort(key=lambda x: -x[0])
    print(f"index lists {len(found)} files: {[u for _, u in found[:4]]}")
    return found + [(y, BASE.format(y=y) + n.format(y=y)) for y in (fy, fy - 1) for n in NAMES]


SERVICE = "https://services.arcgis.com/VTyQ9soqVukalItT/ArcGIS/rest/services/HUD_PDR_Small_Area_Fair_Market_Rents/FeatureServer"
ARCGIS = SERVICE + "/0"


def layer():
    """The service's layer or table that carries the rents by bedroom: (url, its description)."""
    svc = json.loads(get(SERVICE + "?f=json"))
    print(f"service: layers {[(x['id'], x['name']) for x in svc.get('layers', [])]}, tables {[(x['id'], x['name']) for x in svc.get('tables', [])]}")
    for x in svc.get("layers", []) + svc.get("tables", []):
        url = f"{SERVICE}/{x['id']}"
        meta = json.loads(get(url + "?f=json"))
        names = [f["name"] for f in meta.get("fields", [])]
        print(f"{x['id']} {x['name']}: {names}"[:800])
        if any("0BR" in n.upper().replace("_", "") for n in names):
            return url, meta
    raise ValueError("no layer with rents by bedroom")


def from_arcgis():
    """(year, url, table) from HUD's own ArcGIS layer of Small Area FMRs (huduser.gov sends scripts an empty page)."""
    global ARCGIS
    ARCGIS, meta = layer()
    names = [f["name"] for f in meta.get("fields", [])]
    up = {n.upper(): n for n in names}
    zf = up.get("ID") or next(up[k] for k in up if "ZIP" in k or "ZCTA" in k)   # HUD's table keeps the ZIP code in ID
    af = next(up[k] for k in up if "NAME" in k)
    bf = []
    for b in range(5):
        bf.append(next(up[k] for k in up if f"{b}BR" in k.replace("_", "") and "PAY" not in k and "90" not in k and "110" not in k))
    q = urllib.parse.urlencode({"where": f"UPPER({af}) LIKE '%{AREA.upper()}%'", "outFields": ",".join([zf, af] + bf), "returnGeometry": "false", "f": "json"})
    got = json.loads(get(ARCGIS + "/query?" + q))
    feats = got.get("features") or []
    t = {str(f["attributes"][zf]).zfill(5): [int(round(float(f["attributes"][b]))) for b in bf] for f in feats if all(f["attributes"].get(b) for b in bf)}
    # The fiscal year: HUD publishes each year's rents in August or September, for October 1; the layer's last edit says when.
    ms = (meta.get("editingInfo") or {}).get("dataLastEditDate") or (meta.get("editingInfo") or {}).get("lastEditDate")
    print(f"editingInfo: {meta.get('editingInfo')}")
    d = date.fromtimestamp(ms / 1000) if ms else None
    return (d.year + (1 if d.month >= 8 else 0) if d else None), ARCGIS, t


def fetch(today=None):
    """(year, url, table) for the newest year HUD has published, newest first."""
    errors = []
    try:
        y, url, t = from_arcgis()
        if t:
            return y, url, t
    except Exception as e:  # the spreadsheet still gets a try
        errors.append(f"{ARCGIS}: {type(e).__name__}: {e}"[:300])
    for y, url in links(today or date.today()):
        try:
            body = get(url)
            if not body.startswith(b"PK"):
                errors.append(f"{url}: not an .xlsx ({len(body)} bytes: {body[:80]!r})")
                continue
            t = parse(body)
            if t:
                return y, url, t
            errors.append(f"{url}: no {AREA} rows")
        except Exception as e:  # try the next name; report every failure
            errors.append(f"{url}: {type(e).__name__}: {e}"[:200])
    raise RuntimeError("; ".join(errors))


def check(new, old):
    """Problems with a new table, against last year's; [] when it is fit to use."""
    bad = []
    if len(new) < 15:
        bad.append(f"only {len(new)} ZIP codes")
    for z, v in new.items():
        if any(not 200 <= x <= 6000 for x in v):
            bad.append(f"{z}: {v} out of range")
        was = (old or {}).get(z)
        if was and any(not 0.5 <= x / max(1, w) <= 2 for x, w in zip(v, was)):
            bad.append(f"{z}: {v} vs {was} last year")
    return bad


def main(argv):
    dry = "--dry" in argv
    pf = json.load(open(PF))
    old = pf.get("rentZip") or {}
    y, url, t = fetch()
    if y is None:   # no date on the layer: the newest metro Fair Market Rent's year
        y = int(max(e["from"] for e in pf["rentLimits"]["fmr"])[:4]) + 1
    was = {r[0]: r[1:] for r in old.get("zips") or []}
    if old.get("year") == y and was == t:
        print(f"Small Area FMR {y}: unchanged ({len(t)} ZIP codes)")
        return 0
    bad = check(t, was)
    if bad:
        print("Held, not applied: " + "; ".join(bad[:10]))
        return 1
    fmr = next((e["rents"] for e in (pf.get("rentLimits") or {}).get("fmr", []) if e.get("from") == f"{y - 1}-10-01"), None)
    block = {
        "_about": "Rent by ZIP code and bedrooms (studio to four): HUD's Small Area Fair Market Rents for the Spokane metro, "
                  "written by safmr.py (issue 381). The pro forma's location adjustment is a ZIP code's figure over the metro's "
                  "own Fair Market Rent for the same year (metro, from rentLimits.fmr; studio to three), bedroom by bedroom.",
        "year": y, "from": f"{y - 1}-10-01", "source": url, **({"metro": fmr} if fmr else {}), "zips": [[z] + v for z, v in sorted(t.items())],
    }
    print(f"Small Area FMR {y}: {len(t)} ZIP codes from {url}")
    for z in ("99201", "99202", "99203", "99205", "99208"):
        if z in t:
            print(f"  {z}: {t[z]}")
    if not dry:
        from charges import write_blocks
        pf["rentZip"] = block
        write_blocks(PF, pf, ["rentZip"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
