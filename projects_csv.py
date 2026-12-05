"""projects.csv: every project, one row each, at a stable address with stable
column names (issue #89, phase 4). The columns match the map's spreadsheet
download (share.js PROJECT_COLUMNS), so a file from either reads the same.
Licensed CC BY 4.0; credit "Spokane in Progress, projects.spokanerising.com,
by Anthony Gill." build.py writes it after projects.json.

    python3 projects_csv.py      # from the current projects.json

Standard library only.
"""

import csv
import io
import json
import os

ORIGIN = os.environ.get("SITE_ORIGIN", "https://projects.spokanerising.com").rstrip("/")
FIRE = ["very low", "low", "moderate", "high", "very high"]
MFTE_AREA = {"STIA": "Targeted Investment Area", "AHEA": "Affordable Housing Emphasis Area"}


def blank(x):
    return "" if x is None else x


def yes_no(x):
    return "" if x is None else ("yes" if x else "no")


def first_filed(p):
    dates = sorted(x.get("opened") for x in p.get("permits") or [] if x.get("opened"))
    return dates[0] if dates else ""


def incentives(p):
    out = []
    for e in p.get("incentives") or []:
        name = (f"mfte-{e['term']}" if e.get("term") else "mfte") if e.get("program") == "mfte" else e.get("program")
        out.append(f"{name}{' (final)' if e.get('status') == 'final' else ' (applied)' if e.get('status') == 'applied' else ''}")
    return "; ".join(out)


def wui(p):
    w = p.get("wui")
    if w is None:
        return ""
    return ("intermix" if w == "intermix" else "yes") if w else "no"


COLUMNS = [
    ("id", lambda p: p.get("id")),
    ("name", lambda p: p.get("name")),
    ("address", lambda p: p.get("address")),
    ("neighborhood", lambda p: p.get("neighborhood")),
    ("neighborhood_council", lambda p: p.get("neighborhoodCouncil")),
    ("council_district", lambda p: p.get("councilDistrict")),
    ("stage", lambda p: p.get("status")),
    ("stage_since", lambda p: p.get("statusUpdated")),
    ("building_type", lambda p: p.get("buildingType")),
    ("middle_housing", lambda p: "yes" if p.get("middleHousing") else "no"),
    ("units", lambda p: p["units"] if isinstance(p.get("units"), int) and p["units"] > 0 else ""),
    ("stories", lambda p: p.get("stories") or ""),
    ("first_filed", first_filed),
    ("permits", lambda p: "; ".join(p.get("permitNumbers") or [])),
    ("parcel", lambda p: p.get("parcelId")),
    ("zoning", lambda p: p.get("zone") or ""),
    ("lot_acres", lambda p: p.get("acres")),
    ("homes_per_acre", lambda p: p.get("homesPerAcre")),
    ("miles_to_frequent_transit", lambda p: p.get("transitMiles")),
    ("historic_district", lambda p: p.get("historicDistrict") or ""),
    ("mfte_area", lambda p: MFTE_AREA.get(p.get("mfteArea"), "")),
    ("incentives", incentives),
    ("opportunity_zone_2027", lambda p: yes_no(p.get("oz2"))),
    ("qualified_census_tract", lambda p: yes_no(p.get("qct"))),
    ("wildland_urban_interface", wui),
    ("wildfire_hazard_dnr_draft", lambda p: FIRE[p["fireHazard"]] if isinstance(p.get("fireHazard"), int) and 0 <= p["fireHazard"] < 5 else ""),
    ("census_tract", lambda p: p.get("tract") or ""),
    ("lat", lambda p: p.get("lat")),
    ("lng", lambda p: p.get("lng")),
    ("link", lambda p: f"{ORIGIN}/p/{p.get('id')}/"),
]


def to_csv(projects):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow([name for name, _ in COLUMNS])
    for p in sorted(projects, key=lambda p: p.get("id") or ""):
        w.writerow([blank(f(p)) for _, f in COLUMNS])
    return out.getvalue()


def write(projects, root="."):
    text = to_csv(projects)
    path = os.path.join(root, "projects.csv")
    try:
        with open(path, encoding="utf-8") as handle:
            if handle.read() == text:
                return False
    except OSError:
        pass
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return True


if __name__ == "__main__":
    with open("projects.json", encoding="utf-8") as handle:
        write(json.load(handle)["projects"])
