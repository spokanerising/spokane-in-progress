"""One-time probe (issue 336, step 5b): which City of Spokane map layers show sidewalks, curbs,
water and sewer mains, and storm water, and can GitHub reach them? Prints what it finds; changes nothing."""
import json
import urllib.request

UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
ROOTS = ["https://services.spokanegis.org/arcgis/rest/services", "https://gis.spokanecity.org/arcgis/rest/services",
         "https://gismo.spokanecounty.org/arcgis/rest/services"]
WORDS = ("sidewalk", "curb", "water", "sewer", "storm", "ramp", "street", "pavement", "alley", "main", "hydrant", "contour", "flood", "cleanup")


def get(url):
    req = urllib.request.Request(url + ("&" if "?" in url else "?") + "f=json", headers=UA)
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))


for root in ROOTS:
    try:
        top = get(root)
    except Exception as e:  # noqa: BLE001
        print("UNREACHABLE", root, e)
        continue
    folders = top.get("folders") or []
    print("ROOT", root, "folders:", folders)
    services = list(top.get("services") or [])
    for f in folders:
        try:
            services += get(f"{root}/{f}").get("services") or []
        except Exception as e:  # noqa: BLE001
            print("  folder fail", f, e)
    for s in services:
        if s.get("type") not in ("MapServer", "FeatureServer"):
            continue
        url = f"{root}/{s['name']}/{s['type']}"
        try:
            layers = get(url).get("layers") or []
        except Exception as e:  # noqa: BLE001
            print("  fail", url, e)
            continue
        hits = [(x["id"], x["name"]) for x in layers if any(w in x["name"].lower() for w in WORDS)]
        if hits:
            print(" ", url)
            for i, n in hits:
                print("     ", i, n)
