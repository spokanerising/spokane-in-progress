#!/usr/bin/env python3
"""
Phase 0 of issue 124: how far could the build get on its own?

For every item in data/candidates.json still missing a pin, a parcel number
or a link to the city's permit portal, this asks the outside services the
build could use (it changes nothing):

  1. the city permit map, by permit number and by the 8-character stem the
     monthly report sometimes uses;
  2. the city's address locators, by address;
  3. the county parcel map, by pin (which parcel is here?) and by parcel
     number (where is this parcel?).

It prints a summary, adds it to the GitHub job summary, and saves every
answer in candidate-probe.json. The "Candidate list check" workflow runs it
after an offline build.

    python3 build.py --offline && python3 tools/candidate_probe.py
"""

import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build                     # noqa: E402
import city_records as cr        # noqa: E402
import net                       # noqa: E402

OUT = "candidate-probe.json"
PAUSE = float(os.environ.get("PROBE_PAUSE", "0.3"))   # be gentle with the city's servers


def ask_permit_map(permits):
    full = [p for p in permits if len(p) > 8]
    stems = [p for p in permits if len(p) == 8]
    parts = []
    if full:
        parts.append(f"SpokanePermitID IN ({cr._quoted(full)})")
    parts += [f"SpokanePermitID LIKE '{s}%'" for s in stems]
    if not parts:
        return []
    return cr.query(" OR ".join(parts))


def ask_county_at(lat, lng):
    """The parcel number under a pin, or ''."""
    query = urllib.parse.urlencode({
        "geometry": f"{lng},{lat}", "geometryType": "esriGeometryPoint", "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects", "outFields": "PID_NUM", "returnGeometry": "false", "f": "json",
    })
    request = urllib.request.Request(build.PARCEL_SERVICE + "?" + query,
                                     headers={"User-Agent": "spokane-in-progress (projects.spokanerising.com)"})
    with net.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message", "parcel service error"))
    features = payload.get("features") or []
    return ((features[0].get("attributes") or {}).get("PID_NUM") or "") if features else ""


def attempt(label, fn, *args):
    time.sleep(PAUSE)
    try:
        return fn(*args), ""
    except Exception as error:      # a probe: record it and go on
        return None, f"{label}: {type(error).__name__}: {error}"


def probe(item):
    got = {"key": item["key"], "name": item.get("name") or item.get("address") or item["key"],
           "had": {k: bool(item.get(k)) for k in ("lat", "parcelId", "url")}, "steps": {}, "errors": []}
    lat, lng = item.get("lat"), item.get("lng")
    parcel, url, address = item.get("parcelId") or "", item.get("url") or "", item.get("address") or ""

    if item.get("permits") and not (lat and parcel and url):
        found, err = attempt("city permit map", ask_permit_map, item["permits"])
        if err:
            got["errors"].append(err)
        found = [r for r in found or [] if r["id"]]
        got["steps"]["permitMap"] = {"records": len(found)}
        if found:
            found.sort(key=lambda r: (not r["lat"], not r["aca"]))
            r = found[0]
            got["steps"]["permitMap"].update({"pin": bool(r["lat"]), "parcel": r["parcel"], "link": bool(r["aca"]),
                                              "status": r["status"], "address": r["address"]})
            lat, lng = lat or r["lat"], lng or r["lng"]
            parcel, url = parcel or r["parcel"], url or r["aca"]
            address = address or cr.clean_address(r["address"])

    if not lat and address:
        hit, err = attempt("address locator", cr.geocode, address)
        if err:
            got["errors"].append(err)
        got["steps"]["locator"] = {"pin": bool(hit), "matched": hit[2] if hit else ""}
        if hit:
            lat, lng = hit[0], hit[1]

    if lat and not parcel:
        pin, err = attempt("county parcel by pin", ask_county_at, lat, lng)
        if err:
            got["errors"].append(err)
        got["steps"]["parcelAtPin"] = {"parcel": pin or ""}
        parcel = parcel or pin or ""

    if parcel and not lat:
        hit, err = attempt("county parcel by number", build.lookup_parcel, parcel)
        if err:
            got["errors"].append(err)
        got["steps"]["parcelPin"] = {"pin": bool(hit)}
        if hit:
            lat, lng = hit[0], hit[1]

    got["has"] = {"lat": bool(lat), "parcelId": bool(parcel), "url": bool(url)}
    return got


def main():
    items = json.load(open(build.CANDIDATES_PATH, encoding="utf-8"))
    try:
        report = json.load(open("data/candidate-report.json", encoding="utf-8"))
    except (OSError, ValueError):
        report = {}
    todo = [i for i in items if i.get("kind") in (None, "place", "check")
            and not (i.get("lat") and i.get("parcelId") and i.get("url"))]
    results = [probe(i) for i in todo]

    lookups = [i for i in items if i.get("kind") in (None, "place", "check")]
    before = lambda f: sum(1 for i in lookups if i.get(f))
    gained = lambda f: sum(1 for r in results if r["has"][f] and not r["had"][f])
    lines = [
        "## Candidate list check (issue 124, phase 0)", "",
        f"**{len(items)} items** on the list after phase 1 ({report.get('rows', '?')} permit-report rows read; "
        f"{report.get('groupedRows', 0)} rows grouped into {report.get('groups', 0)} projects).", "",
        "| Left out | Rows |", "| --- | --- |",
        *[f"| {why} | {n} |" for why, n in (report.get("dropped") or {}).items()], "",
        f"{len(lookups)} items are permits or projects to look up; {len(todo)} were missing a pin, parcel or portal link.", "",
        "| | Before | After lookups |", "| --- | --- | --- |",
        *[f"| {label} | {before(f)} | {before(f) + gained(f)} |"
          for label, f in (("Pin on the map", "lat"), ("Parcel number", "parcelId"), ("Portal link", "url"))],
        "",
        f"City permit map found records for {sum(1 for r in results if (r['steps'].get('permitMap') or {}).get('records'))} "
        f"of {sum(1 for r in results if 'permitMap' in r['steps'])} asked.  ",
        f"Address locator placed {sum(1 for r in results if (r['steps'].get('locator') or {}).get('pin'))} "
        f"of {sum(1 for r in results if 'locator' in r['steps'])} asked.  ",
        f"County parcel under the pin: {sum(1 for r in results if (r['steps'].get('parcelAtPin') or {}).get('parcel'))} "
        f"of {sum(1 for r in results if 'parcelAtPin' in r['steps'])} asked.  ",
        f"Errors: {sum(len(r['errors']) for r in results)}.", "",
        "| Item | Pin | Parcel | Link |", "| --- | --- | --- | --- |",
        *[f"| {r['name'][:60]} | {'✓' if r['has']['lat'] else '–'} | {'✓' if r['has']['parcelId'] else '–'} | "
          f"{'✓' if r['has']['url'] else '–'} |" for r in results],
    ]
    text = "\n".join(lines)
    print(text)
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump({"report": report, "results": results}, handle, indent=1, ensure_ascii=False)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")


if __name__ == "__main__":
    main()
