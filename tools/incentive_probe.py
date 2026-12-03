#!/usr/bin/env python3
"""Issue #139, phase 0: do the city's permit records carry MFTE, Parking 2
People or Commercial Conversion applications? Changes nothing.

1. Every layer in the city's Permit map services: list each distinct permit
   type (and module), and pull every record whose type looks like an incentive.
2. The Accela portal's public search pages: list the record types each module
   offers, flagging incentive-looking ones.

Writes incentive-probe.json and a summary to the run's Summary page.
Standard library only.
"""

import json
import os
import re
import urllib.parse
import urllib.request

ROOT = "https://services.spokanegis.org/arcgis/rest/services"
ACA = "https://aca.spokanepermits.org/CitizenAccess/Cap/CapHome.aspx?module={}&TabName={}"
MODULES = ["Building", "Planning", "LandUse", "Enforcement", "Licenses", "Engineering", "Fire", "Permits"]
LOOKS = re.compile(r"tax|exempt|mfte|multi-?family|deferr|incentive|pavement|parking 2|people|p2p|conver", re.I)
UA = {"User-Agent": "spokane-in-progress incentive probe (projects.spokanerising.com)"}


def get(url, params=None, raw=False):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        body = r.read().decode("utf-8", "replace")
    return body if raw else json.loads(body)


def services():
    out = []
    for folder in ["Permit"] + [f for f in get(ROOT, {"f": "json"}).get("folders", []) if f != "Permit"]:
        try:
            for s in get(f"{ROOT}/{folder}", {"f": "json"}).get("services", []):
                out.append(s)
        except Exception as e:  # noqa: BLE001
            print("folder", folder, e)
    return out


def main():
    report = {"layers": [], "incentive_types": [], "records": [], "aca": {}}
    for s in services():
        base = f"{ROOT}/{s['name']}/{s['type']}"
        try:
            info = get(base, {"f": "json"})
        except Exception as e:  # noqa: BLE001
            report["layers"].append({"service": s["name"], "error": str(e)})
            continue
        for layer in info.get("layers", []):
            url = f"{base}/{layer['id']}"
            try:
                fields = [f["name"] for f in get(url, {"f": "json"}).get("fields") or []]
            except Exception as e:  # noqa: BLE001
                report["layers"].append({"service": s["name"], "layer": layer["name"], "error": str(e)})
                continue
            type_field = next((f for f in fields if f.lower() in ("permittypealias", "permittype", "type", "recordtype", "apptype")), None)
            entry = {"service": s["name"], "layer": layer["name"], "url": url, "typeField": type_field}
            report["layers"].append(entry)
            if not type_field:
                continue
            try:
                rows = get(f"{url}/query", {"where": "1=1", "outFields": type_field, "returnDistinctValues": "true",
                                            "returnGeometry": "false", "f": "json"}).get("features", [])
            except Exception as e:  # noqa: BLE001
                entry["error"] = str(e)
                continue
            types = sorted({(r["attributes"].get(type_field) or "") for r in rows})
            entry["types"] = types
            for t in types:
                if LOOKS.search(t):
                    report["incentive_types"].append({"layer": url, "type": t})
                    q = get(f"{url}/query", {"where": f"{type_field}='{t}'", "outFields": "*",
                                             "returnGeometry": "false", "f": "json"})
                    for r in q.get("features", []):
                        report["records"].append({"layer": url, "type": t, **r["attributes"]})
    try:
        home = get("https://aca.spokanepermits.org/CitizenAccess/Default.aspx", raw=True)
        found = sorted(set(re.findall(r"module=([A-Za-z0-9_]+)", home, re.I)))
        report["aca_modules"] = found
        MODULES[:] = sorted(set(MODULES) | set(found))
    except Exception as e:  # noqa: BLE001
        report["aca_modules"] = [f"error: {e}"]
    for m in MODULES:
        try:
            html = get(ACA.format(m, m), raw=True)
            opts = re.findall(r"<option[^>]*>([^<]{3,120})</option>", html)
            report["aca"][m] = {"options": len(opts), "incentive": [o for o in opts if LOOKS.search(o)], "all": opts}
        except Exception as e:  # noqa: BLE001
            report["aca"][m] = {"error": str(e)}
    with open("incentive-probe.json", "w") as f:
        json.dump(report, f, indent=1, default=str)

    lines = ["# Incentive probe (#139)", "",
             f"Layers checked: {len(report['layers'])}; with a type field: {sum(1 for l in report['layers'] if l.get('typeField'))}", "",
             "## Incentive-looking permit types", ""]
    lines += [f"- `{t['type']}` in {t['layer']}" for t in report["incentive_types"]] or ["- none"]
    lines += ["", f"## Records of those types: {len(report['records'])}", ""]
    for r in report["records"][:80]:
        bits = [str(r.get(k)) for k in ("type", "SpokanePermitID", "Status", "OpenDate", "FullAddress", "DetailShortNotes") if r.get(k)]
        lines.append("- " + " | ".join(bits))
    lines += ["", "## Accela portal record types", ""]
    for m, v in report["aca"].items():
        lines.append(f"- {m}: {v.get('error') or str(v['options']) + ' options; incentive-looking: ' + (', '.join(v['incentive']) or 'none')}")
    lines += ["", "Modules on the portal home page: " + ", ".join(report.get("aca_modules", []))]
    for m, v in report["aca"].items():
        if v.get("all"):
            lines.append(f"- **ACA {m} (all)**: " + "; ".join(v["all"]))
    lines += ["", "## Every permit type by layer", ""]
    for l in report["layers"]:
        if l.get("types"):
            lines.append(f"- **{l['service']} / {l['layer']}**: " + "; ".join(l["types"]))
    text = "\n".join(lines)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
