"""One-time probe (issue 336, step 5b), round 3: can GitHub sample ground heights from USGS 3DEP, many points per request?"""
import json
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
URL = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/getSamples"
pts = [[-117.3881 + i * 0.00005, 47.6466 + j * 0.00005] for i in range(20) for j in range(25)]   # 500 points
for n in (5, 100, 500):
    geom = json.dumps({"points": pts[:n], "spatialReference": {"wkid": 4326}})
    body = urllib.parse.urlencode({"geometry": geom, "geometryType": "esriGeometryMultipoint", "returnFirstValueOnly": "true", "f": "json"}).encode()
    t = time.time()
    try:
        req = urllib.request.Request(URL, data=body, headers=UA)
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.loads(r.read().decode())
        s = d.get("samples") or []
        print(n, "points:", len(s), "samples in", round(time.time() - t, 1), "s; first", s[:2] if s else d)
    except Exception as e:  # noqa: BLE001
        print(n, "FAIL", e)
