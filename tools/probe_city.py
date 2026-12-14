"""One-time probe (issue 336, step 5b), round 2: fields and a sample near one lot for the city layers
that show missing sidewalks, water, sewer and storm mains, streets, flood zones and contours."""
import json
import urllib.parse
import urllib.request

UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
S = "https://services.spokanegis.org/arcgis/rest/services"
LAYERS = {"missing sidewalks": f"{S}/Planning/PedestrianPlan/MapServer/6",
          "water main": f"{S}/PublicData/Water_WM_Dynamic/MapServer/26",
          "sewer gravity main": f"{S}/PublicData/Sewer_WM_Dynamic/MapServer/9",
          "storm gravity main": f"{S}/PublicData/Sewer_WM_Dynamic/MapServer/24",
          "city street": f"{S}/PublicData/Streets_WM_Dynamic/MapServer/5",
          "pavement age": f"{S}/PublicData/Streets_WM_Dynamic/MapServer/4",
          "flood": f"{S}/PublicData/Environment_WM_Dynamic/MapServer/3",
          "contour": f"{S}/Public/MapSpokane_WM_Dynamic/MapServer/66"}
LOT = (-117.3881, 47.6466)   # a South Hill test lot


def get(url, params=None):
    q = dict(params or {}, f="json")
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(q), headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


for name, url in LAYERS.items():
    try:
        meta = get(url)
        fields = [(f["name"], f.get("type", "").replace("esriFieldType", "")) for f in meta.get("fields") or []]
        print(f"== {name}: {meta.get('name')} ({meta.get('geometryType')}), maxRecordCount {meta.get('maxRecordCount')}")
        print("   fields:", fields)
        n = get(url + "/query", {"where": "1=1", "returnCountOnly": "true"})
        print("   count:", n.get("count"))
        near = get(url + "/query", {"geometry": f"{LOT[0]},{LOT[1]}", "geometryType": "esriGeometryPoint", "inSR": 4326,
                                    "distance": 60, "units": "esriSRUnit_Meter", "outFields": "*", "returnGeometry": "false", "resultRecordCount": 4})
        for ft in near.get("features") or []:
            print("   near:", json.dumps(ft.get("attributes"))[:400])
    except Exception as e:  # noqa: BLE001
        print("FAIL", name, e)
