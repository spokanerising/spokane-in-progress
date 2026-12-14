"""Which county map layers tell us about the building on a lot (assessed
building value, size, year built, homes, use)? Lists every layer's fields
under the county's Assessor, SCOUT and OpenData/Property services that look
useful, and one sample row for a real parcel. Changes nothing. For the Atlas
pro forma's lots with buildings (issue 320, step F).

    python3 tools/building_probe.py
"""
import json
import os
import urllib.parse
import urllib.request

BASE = "https://gismo.spokanecounty.org/arcgis/rest/services"
PIN = "35212.1916"
WORDS = ("impr", "bldg", "build", "year", "yr", "sq", "sf", "area", "value", "val", "unit", "use", "living", "market", "total")


def get(url, **q):
    q.setdefault("f", "json")
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(q)}", headers={"User-Agent": "spokane-in-progress (projects.spokanerising.com)"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


lines = ["## Building data probe", ""]
for folder in ("Assessor", "SCOUT", "OpenData"):
    try:
        services = get(f"{BASE}/{folder}").get("services") or []
    except Exception as e:  # noqa: BLE001
        lines.append(f"- {folder}: failed ({e})")
        continue
    for s in services:
        if s.get("type") != "MapServer":
            continue
        surl = f"{BASE}/{s['name']}/MapServer"
        try:
            layers = get(surl).get("layers") or []
        except Exception as e:  # noqa: BLE001
            lines.append(f"- {s['name']}: failed ({e})")
            continue
        for lyr in layers:
            if lyr.get("subLayerIds"):
                continue
            try:
                meta = get(f"{surl}/{lyr['id']}")
            except Exception:  # noqa: BLE001
                continue
            fields = [f["name"] for f in meta.get("fields") or []]
            hits = [f for f in fields if any(w in f.lower() for w in WORDS)]
            if not hits:
                continue
            lines.append(f"- **{s['name']}/{lyr['id']}** {lyr.get('name')}: {', '.join(hits)}")
            pid = next((f for f in fields if f.lower() in ("pid_num", "parcel", "pin")), None)
            if pid:
                try:
                    feats = get(f"{surl}/{lyr['id']}/query", where=f"{pid}='{PIN}'", outFields=",".join(hits[:25]), returnGeometry="false").get("features") or []
                    if feats:
                        lines.append(f"  - sample: `{json.dumps(feats[0].get('attributes'))[:600]}`")
                except Exception as e:  # noqa: BLE001
                    lines.append(f"  - sample failed ({str(e)[:80]})")
text = "\n".join(lines)
print(text)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write(text + "\n")
