"""One-time probe for issue 324 step 3 (public charges), round 2. Temporary; removed before merge."""
import json
import os
import sys
import urllib.parse
import urllib.request

sys.path.insert(0, ".")
import site_facts  # noqa: E402

OUT = "tools/charges-probe-out"
os.makedirs(OUT, exist_ok=True)
log = []
UA = site_facts.HEADERS


def get(url, timeout=90):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            b = r.read()
            log.append(f"OK {len(b)} {r.status} {r.headers.get('Content-Type')} {url}")
            return b
    except Exception as e:  # noqa: BLE001
        log.append(f"FAIL {e!r} {url}")
        return None


b = get("https://dor.wa.gov/taxes-rates/sales-use-tax-rates/lsu-quarterly-tax-rates.csv")
if b:
    open(f"{OUT}/lsu.csv", "wb").write(b)
for pid in ("25014.2107", "35124.1311"):
    b = get("https://cp.spokanecounty.org/scout/propertyinformation/Summary.aspx?PID=" + pid)
    if b:
        open(f"{OUT}/scout-{pid}.html", "wb").write(b)
G = "https://gismo.spokanecounty.org/arcgis/rest/services/OpenData/Boundary/MapServer"
env = json.dumps({"xmin": -117.53, "ymin": 47.58, "xmax": -117.30, "ymax": 47.76, "spatialReference": {"wkid": 4326}})
q = urllib.parse.urlencode({"geometry": env, "geometryType": "esriGeometryEnvelope", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
                            "outFields": "*", "returnGeometry": "false", "f": "json"})
for lyr in (6, 3, 1, 5):
    b = get(f"{G}/{lyr}/query?{q}")
    if b:
        open(f"{OUT}/boundary-{lyr}.json", "wb").write(b)
open(f"{OUT}/log2.txt", "w").write("\n".join(log) + "\n")
print("\n".join(log))
