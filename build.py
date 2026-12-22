#!/usr/bin/env python3
"""
Reads the city's permit records (and the reports, exports, plats and
contracts beside them), makes sure every anchor in data/anchors.json is a
project (anchors.py), applies your edits from data/edits/, checks
everything, and writes projects.json.

Every project comes from city records (issue 186). The hand-curated project
files that started as the Google Sheet's rows were moved onto anchors and
edits on Dec. 5, 2026. Edits made on the site land in data/edits/ and are
applied last (see edits.py).

Run it with:   python3 build.py

Uses only the Python standard library. Nothing to install.
"""

import copy
import csv
import json
import os
import re
import sys
import traceback
import urllib.parse
import urllib.request

import net
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import city_records as cr
import review_queue
import candidates
import corrections
import branding
import describe_ai
import display_tidy
import edits
import housing_types
import reform
import benefits
import boundaries
import designations
import site_facts
import parcel_facts
import streetview
import walk
import names
import pages
import projects_csv
import open_data
import prerender
import milestones
import pdf_thumbs
import pipeline_history
import stage_odds
import forecast
import performance
import stalls
import changes
import latest
import month
import wrapped
import plats
import houses
import incentives
import sepa
import citydocs
import finals
import movein
import accela
import owners as owner_names
import news_links
import trust
import anchors


# The single source of truth for stages. The website reads this list out of
# projects.json, so changing a name or colour here changes it everywhere.
# Stage names and colors live in brand/brand.json (see branding.py).
STAGES = branding.STAGES

STAGE_NAMES = [stage["name"] for stage in STAGES]

# Older or slightly-off spellings in the sheet get quietly corrected.
STAGE_ALIASES = {
    "exploration": "Pre-Application",
    "pre application": "Pre-Application",
    "preapplication": "Pre-Application",
    "pre-app": "Pre-Application",
    "proposed": "Pre-Application",
    "in review": "Applied",
    "application filed": "Applied",
    "under review": "Applied",
    "construction": "Under Construction",
    "completed": "Complete",
    "on hold": "Stalled",
}


def normalise_stage(value):
    """Return the canonical stage name, or None if we do not recognise it."""
    text = str(value or "").strip()
    for name in STAGE_NAMES:
        if text.lower() == name.lower():
            return name
    return STAGE_ALIASES.get(text.lower())

# Spokane city limits, roughly. Anything outside gets flagged.
BOUNDS = dict(min_lat=47.60, max_lat=47.76, min_lng=-117.58, max_lng=-117.28)


def to_int(value):
    text = str(value or "").replace(",", "").replace("$", "").strip()
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Coordinates.
#
# Typing lat/lng by hand is the worst part of adding a project, so leave both
# blank and this fills them in from parcel_id. Address geocoders were tried and
# rejected: a street-centreline geocoder put "850 E Spokane Falls Blvd" 1.6km
# away on 850 W, silently. The county parcel layer is authoritative instead --
# it either finds your parcel number or tells you it did not.
#
# Anything you type by hand always wins. Results are cached in
# data/geocache.json, committed alongside projects.json, so repeat builds are
# stable and the county gets one request per new parcel.
# ---------------------------------------------------------------------------

PARCEL_SERVICE = (
    "https://gismo.spokanecounty.org/arcgis/rest/services"
    "/Assessor/Parcels/MapServer/0/query"
)
GEOCACHE_PATH = os.path.join("data", "geocache.json")


def load_geocache():
    try:
        with open(GEOCACHE_PATH, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def save_geocache(cache):
    os.makedirs(os.path.dirname(GEOCACHE_PATH), exist_ok=True)
    with open(GEOCACHE_PATH, "w", encoding="utf-8") as handle:
        json.dump(cache, handle, indent=2, sort_keys=True)


def ring_area(ring):
    """Signed area, computed about a local origin to avoid cancellation."""
    ox, oy = ring[0]
    total = 0.0
    for i in range(len(ring)):
        x0, y0 = ring[i - 1][0] - ox, ring[i - 1][1] - oy
        x1, y1 = ring[i][0] - ox, ring[i][1] - oy
        total += x0 * y1 - x1 * y0
    return total / 2.0


def ring_centroid(ring):
    """Area-weighted centroid, about a local origin.

    The translation is not optional. Spokane longitudes sit near -117.36 while
    a city parcel spans about 0.0003 degrees, so running this on raw
    coordinates loses the significant digits and can put the answer outside
    the parcel's own bounding box.
    """
    ox, oy = ring[0]
    area = cx = cy = 0.0
    for i in range(len(ring)):
        x0, y0 = ring[i - 1][0] - ox, ring[i - 1][1] - oy
        x1, y1 = ring[i][0] - ox, ring[i][1] - oy
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    area /= 2.0
    if abs(area) < 1e-15:  # slivers, duplicate points, degenerate rings
        return (
            sum(p[0] for p in ring) / len(ring),
            sum(p[1] for p in ring) / len(ring),
        )
    return cx / (6 * area) + ox, cy / (6 * area) + oy


def point_in_ring(x, y, ring):
    inside = False
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[i - 1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
    return inside


def interior_point(rings):
    """A (lat, lng) guaranteed to sit inside the parcel.

    The outer boundary is the ring with the largest area; smaller rings are
    holes or detached slivers. A centroid is normally inside it, but on a
    U- or L-shaped parcel it can land in the notch, so fall back to the middle
    of the widest interior span across the centroid's latitude.
    """
    outer = max(rings, key=lambda r: abs(ring_area(r)))
    x, y = ring_centroid(outer)
    if point_in_ring(x, y, outer):
        return y, x

    crossings = []
    for i in range(len(outer)):
        xi, yi = outer[i]
        xj, yj = outer[i - 1]
        if (yi > y) != (yj > y):
            crossings.append(xi + (y - yi) * (xj - xi) / (yj - yi))
    crossings.sort()
    if len(crossings) >= 2:
        widest = max(
            (crossings[i + 1] - crossings[i], (crossings[i] + crossings[i + 1]) / 2)
            for i in range(0, len(crossings) - 1, 2)
        )
        return y, widest[1]
    return y, x


CITY_PARCELS = ("https://services.spokanegis.org/arcgis/rest/services"
                "/BDS/Accela_WM_Dynamic/MapServer/44/query")


def lookup_city_parcel(pin):
    """The city's own copy of the parcel map: the stand-in when the county's
    service is down or doesn't have a new lot yet (issue 109). (lat, lng, "") or None."""
    query = urllib.parse.urlencode({"where": "parcel='%s'" % pin.replace("'", "''"), "outFields": "parcel",
                                    "returnGeometry": "true", "outSR": "4326", "f": "json"})
    request = urllib.request.Request(CITY_PARCELS + "?" + query,
                                     headers={"User-Agent": "spokane-in-progress (projects.spokanerising.com)"})
    with net.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    rings = ((payload.get("features") or [{}])[0].get("geometry") or {}).get("rings") or []
    if payload.get("error") or not rings:
        return None
    lat, lng = interior_point(rings)
    return lat, lng, ""


def lookup_parcel(pin):
    """A parcel's location: the county's parcel map, then the city's."""
    try:
        found = lookup_county_parcel(pin)
    except Exception as error:
        try:
            found = lookup_city_parcel(pin)
        except Exception:
            raise error
        if found:
            return found
        raise error
    return found or lookup_city_parcel(pin)


def lookup_county_parcel(pin):
    """Ask the county for a parcel boundary. Returns (lat, lng, address)."""
    query = urllib.parse.urlencode(
        {
            "where": "PID_NUM='%s'" % pin.replace("'", "''"),
            "outFields": "PID_NUM,site_address",
            "returnGeometry": "true",
            "outSR": "4326",
            "f": "json",
        }
    )
    request = urllib.request.Request(
        PARCEL_SERVICE + "?" + query,
        headers={"User-Agent": "spokane-in-progress (projects.spokanerising.com)"},
    )
    with net.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))

    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message", "parcel service error"))
    features = payload.get("features") or []
    if not features:
        return None
    rings = (features[0].get("geometry") or {}).get("rings") or []
    if not rings:
        return None
    lat, lng = interior_point(rings)
    return lat, lng, (features[0].get("attributes") or {}).get("site_address", "")


def lookup_parcel_at(lat, lng):
    """The county parcel number under a pin, or None (issue 124)."""
    found = lookup_parcel_and_address_at(lat, lng)
    return found[0] if found else None


def lookup_parcel_and_address_at(lat, lng):
    """(parcel number, site address) of the county parcel under a pin, or None."""
    query = urllib.parse.urlencode({
        "geometry": f"{lng},{lat}", "geometryType": "esriGeometryPoint", "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects", "outFields": "PID_NUM,site_address",
        "returnGeometry": "false", "f": "json",
    })
    request = urllib.request.Request(PARCEL_SERVICE + "?" + query,
                                     headers={"User-Agent": "spokane-in-progress (projects.spokanerising.com)"})
    with net.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message", "parcel service error"))
    for feature in payload.get("features") or []:
        attrs = feature.get("attributes") or {}
        if (attrs.get("PID_NUM") or "").strip():
            return attrs["PID_NUM"].strip(), " ".join((attrs.get("site_address") or "").split())
    return None


PARCEL_PIN = re.compile(r"^\d{5}\.\d{4}$")
PARCEL_RECHECK_DAYS = 30
PARCEL_MAX_NEW = 80          # new county questions per build; the rest wait a day


def number_fits(address, site_address):
    """True when a parcel's site address can be the project's address: same
    house number, or inside a range like "2715-2779 E Dalke". A blank on
    either side can't disagree (a vacant lot often has no site address)."""
    m = re.match(r"^\s*(\d+)(?:\s*-\s*(\d+))?\s", (address or "") + " ")
    theirs = house_number(site_address)
    if not m or not theirs:
        return True
    low, high = int(m.group(1)), int(m.group(2) or m.group(1))
    return low <= int(theirs) <= max(low, high)


def fill_parcels(projects, geocache, lookup=None, today=None):
    """Parcel numbers for projects that came in with an address but no parcel
    number (monthly reports, incentive contracts, hand-added projects). Asks
    the county which parcel sits under the project's pin, which already came
    from the address or the city's permit map. Kept only when the parcel's
    site address has the same house number, so a pin that landed in the
    street or on the lot next door adds nothing rather than a wrong parcel.
    A typed parcel number is never touched. Answers live in geocache.json;
    "no parcel there" is asked again after PARCEL_RECHECK_DAYS."""
    lookup = lookup or lookup_parcel_and_address_at
    today = today or date.today()
    cutoff = (today - timedelta(days=PARCEL_RECHECK_DAYS)).isoformat()
    asked = filled = 0
    notes = []
    for p in projects:
        if PARCEL_PIN.match(p.get("parcelId") or "") or p.get("lat") is None or p.get("lng") is None:
            continue
        key = "at:%.6f,%.6f" % (p["lat"], p["lng"])
        hit = geocache.get(key)
        if hit is None or (not hit.get("parcel") and hit.get("checked", "") < cutoff):
            if asked >= PARCEL_MAX_NEW:
                continue
            asked += 1
            try:
                found = lookup(p["lat"], p["lng"])
            except Exception:
                continue                     # county down: not cached, asked next build
            hit = {"parcel": found[0] if found else None, "address": found[1] if found else "",
                   "checked": today.isoformat()}
            geocache[key] = hit
        pin = hit.get("parcel")
        if not pin or not PARCEL_PIN.match(pin):
            continue
        if not number_fits(p.get("address"), hit.get("address")):
            name, theirs, ours = p.get("name") or p.get("id"), hit.get("address"), p.get("address")
            notes.append(f"{name}: the parcel under its pin ({pin}, {theirs}) doesn't match "
                         f'"{ours}", so no parcel number was added.')
            continue
        p["parcelId"] = pin
        filled += 1
    if asked:
        save_geocache(geocache)
    print(f"Parcel numbers from pins: {filled} filled, {asked} new county lookups.")
    return notes


PERMIT_SERVICE = (
    "https://services.spokanegis.org/arcgis/rest/services"
    "/Permit/Permit_WM_Dynamic2/MapServer/0/query"
)


def lookup_permit_point(permit):
    """Fallback when the county doesn't know a parcel (new lots, boundary
    adjustments): the city's own permit map places every permit at a point.
    Returns (lat, lng, address) or None."""
    query = urllib.parse.urlencode(
        {
            "where": "SpokanePermitID='%s'" % permit.replace("'", "''"),
            "outFields": "SpokanePermitID,FullAddress",
            "returnGeometry": "true",
            "outSR": "4326",
            "f": "json",
        }
    )
    request = urllib.request.Request(
        PERMIT_SERVICE + "?" + query,
        headers={"User-Agent": "spokane-in-progress (projects.spokanerising.com)"},
    )
    with net.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message", "permit service error"))
    for feature in payload.get("features") or []:
        point = feature.get("geometry") or {}
        if "x" in point and "y" in point and point["x"] and point["y"]:
            return point["y"], point["x"], (feature.get("attributes") or {}).get("FullAddress") or ""
    return None


def locate_by_permits(permits, geocache):
    """Try each permit number on the city's permit map. Returns
    ((lat, lng, address, permit) or None, cache_changed)."""
    for permit in permits:
        key = "permit:" + permit.upper()
        if key in geocache:
            hit = geocache[key]
            return (hit["lat"], hit["lng"], hit["address"], permit), False
        try:
            found = lookup_permit_point(permit.upper())
        except Exception:
            continue
        if found:
            lat, lng, address = found
            geocache[key] = {"lat": lat, "lng": lng, "address": address}
            return (lat, lng, address, permit), True
    return None, False


def house_number(text):
    """Leading street number, for sanity-checking a parcel against an address."""
    first = str(text or "").strip().split(" ")[0]
    return first if first.isdigit() else ""


# ---------------------------------------------------------------------------
# Unit counts and job values from the city's weekly permit reports.
#
# permit_reports.py reads those PDFs and saves data/permit-units.csv. Here,
# any project whose units or est_cost cell is blank gets them filled from the
# permits listed in its permit_numbers cell. Anything you type by hand always
# wins; if the city's number disagrees with yours, the build says so.
# ---------------------------------------------------------------------------

PERMIT_UNITS_PATH = os.path.join("data", "permit-units.csv")
NOT_ON_SITE_PATH = os.path.join("data", "housing-permits-not-on-site.csv")


# A permit that picks up another's work ("New 29 unit apartments building
# **Commence and complete work from permit B2310948BLDC**"): the weekly report
# counted its homes on the first permit and lists 0 here (Great Northern Flats).
CARRIES_ON = re.compile(r"(?:replace|commence and complete work from|re-?issue of|renewal of|continuation of)"
                        r"\s+(?:permit\s+)?B\d{7}", re.I)


def load_city_permits():
    try:
        with open(PERMIT_UNITS_PATH, encoding="utf-8", newline="") as handle:
            rows = {row["permit"].upper(): row for row in csv.DictReader(handle)}
    except OSError:
        return {}
    for row in rows.values():
        text = f"{row.get('brief_description', '')} {row.get('detailed_description', '')}"
        if row.get("units") == "0" and CARRIES_ON.search(text):
            n = cr.units_from_notes({"notes": row.get("detailed_description", ""), "type": ""})
            if n and n >= 2:
                row["units"], row["units_from"] = str(n), "description"
    return rows


def write_not_on_site(city, anchored):
    """Issued permits with 2+ units that no anchor mentions yet."""
    missing = [
        row for permit, row in city.items()
        if (to_int(row.get("units")) or 0) >= 2 and permit not in anchored
    ]

    def when(row):
        try:
            return datetime.strptime(row.get("issue_date", ""), "%m/%d/%Y")
        except ValueError:
            return datetime.min

    missing.sort(key=when, reverse=True)
    columns = ["issue_date", "permit", "units", "valuation", "address",
               "brief_description", "detailed_description", "owner", "parcel",
               "status", "report_url"]
    os.makedirs(os.path.dirname(NOT_ON_SITE_PATH), exist_ok=True)
    with open(NOT_ON_SITE_PATH, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(missing)
    return len(missing)


# ---------------------------------------------------------------------------
# Projects published straight from the city's permit reports.
#
# Every issued permit with 2+ new units goes on the site automatically.
# Permits are grouped into one project when they share a parcel or a project
# name ("Bethany Apartments - Bldg. A" and "- Bldg. B"), or an anchor.
#
# To change one: the editor on the site (data/edits/). To hide one: the
#   editor's Hide.
# ---------------------------------------------------------------------------

AUTO_MIN_UNITS = 2
CITY_REPORT_URL = (
    "https://static.spokanecity.org/documents/business/statistics/"
    "daily-activity-report/{year}/{name}"
)
GENERIC_NAME = re.compile(
    r"^(new\s+)?(duplex|townhouse|townhome|sfr|triplex|fourplex|multi-?family)\b", re.I
)


def us_to_iso(us_date):
    try:
        return datetime.strptime(us_date, "%m/%d/%Y").date().isoformat()
    except (TypeError, ValueError):
        return ""


def tidy_name(brief):
    text = re.sub(r"^\s*OT-FIRE-\d+\s*-?\s*", "", brief or "")   # wildfire rebuild tag
    text = re.sub(r"\*\*.*$", "", text)                          # "** Will get new address"
    text = re.sub(r"\s*-\s*(Owner Builder|Apartment building.*)$", "", text, flags=re.I)
    return text.strip(" -")


def tidy_description(text):
    """Keep the plain description; drop the '** All trade permits...' boilerplate."""
    text = re.sub(r"^\s*OT-FIRE-\d+\s*-?\s*", "", text or "")
    text = text.split("*")[0]
    text = re.split(r"\bAddressing\b", text, flags=re.I)[0]
    return text.strip(" -")


def nice_case(text):
    """'3215 E 27TH' -> '3215 E 27th', matching how the sheet writes addresses."""
    text = (text or "").title()
    text = re.sub(r"(\d)(St|Nd|Rd|Th)\b", lambda m: m.group(1) + m.group(2).lower(), text)
    return re.sub(r"\b(Ne|Nw|Se|Sw)\b", lambda m: m.group(1).upper(), text)


def city_report_url(report_file):
    name = os.path.basename(report_file or "")
    match = re.search(r"(\d{4})-\d{2}-\d{2}\.pdf$", name)
    if not match:
        return ""
    return CITY_REPORT_URL.format(year=match.group(1), name=name)


# ---------------------------------------------------------------------------
# The city's live permit records (city_records.py).
#
# Every build reads the city's permit map. Every active housing project in
# the city's records is published on its own, and anchors (anchors.py) make
# sure the ones you've added are, however old or oddly filed.
# ---------------------------------------------------------------------------

COMPLETE_SINCE = "2026-01-01"
COMPLETE_MULTI = re.compile(r"apart|multi|plex|\bunits\b|lofts|condo|duplexes|townhomes|townhouses", re.I)
NEW_HOUSING_TYPES = {"Commercial Building New", "Residential Building Permit"}
# New buildings and pre-development meetings from the last CHECK_DAYS whose
# names don't say whether they're housing go to the admin page to check (issue 109),
# unless the name is plainly something else.
CHECK_DAYS = 180
NOT_HOMES = re.compile(
    r"coffee|restaurant|retail|\bstore\b|grocery|car ?wash|\bti\b|tenant|clinic|medical|hospital|surgery"
    r"|facility|elementary|middle school|high school|church|\btank\b|tunnel|bypass|airport|warehouse|bank\b|\batm\b"
    r"|fitness|\bgym\b|hotel|motel|studio|brewery|winery|pizza|drive[- ]?thru|drive[- ]?through|addition|remodel"
    r"|renovation|restroom|playground|\bpark\b|vehicle|\bbus\b|shelter|station|cannabis|dispensary|\bgas\b"
    r"|industrial|manufactur|\bplant\b|\blab\b|daycare|child ?care|kitchen|\bcafe\b|bakery|salon|dental|veterin"
    r"|hangar|substation|cell tower|reservoir|bridge|\bshop\b|showroom|dealership|auto\b|tire|\bbar\b|tavern"
    r"|\bpub\b|stadium|arena|soffit|validation|demo(lition)?\b|stand\b|trailer|kiosk|museum|library|clubhouse"
    r"|tower|\btemp\b|pole building|tractor|conversion|pump",
    re.I,
)

PROCESS_TYPES = re.compile(
    r"SEPA|Boundary Line|Plat|Private Development|Grading|Design Review|Land Use|Variance"
    r"|Conditional Use|Rezone|Project Review|Unit Lot",
    re.I,
)
MULTI_SIGNAL = re.compile(
    r"apart|multi|plex|town ?h|\bunits\b|flats|lofts|cottage|housing|residences|haven|gardens|duplexes"
    r"|condo|unit[- ]lot|\b(?:two|three|four|five|six|seven|eight|[2-9]|\d{2,})[- ](?:new[- ])?homes?\b"
    r"|assisted living|retirement communit|senior (?:living|housing|apartments)",
    re.I,
)


MONTHLY_PATH = os.path.join("data", "monthly-units.csv")


def load_monthly():
    """stem or full permit ID -> row of data/monthly-units.csv."""
    index = {}
    try:
        with open(MONTHLY_PATH, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                for permit in row["permits"].split(";"):
                    if permit:
                        index.setdefault(permit, []).append(row)
    except OSError:
        pass
    return index


def source_dates():
    """When the slower-moving sources were last updated, for the About page:
    the monthly report's project tables (their own "as of" date), and when
    the zoning layer and the transit schedule were last fetched."""
    out = {}
    try:
        with open(MONTHLY_PATH, encoding="utf-8", newline="") as handle:
            dates = [row.get("as_of", "") for row in csv.DictReader(handle)]
        dates = [d for d in dates if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or "")]
        if dates:
            out["monthlyTables"] = max(dates)
    except OSError:
        pass
    # When the city's permit map was last read (issue 38): readers see a note
    # when it's 3+ days old (freshness.js). And the end of the newest weekly
    # permit report uploaded to permit-reports/.
    try:
        value = json.load(open(cr.CACHE_PATH, encoding="utf-8")).get("fetchedAt")
        if value:
            out["cityRecords"] = value
    except (OSError, ValueError, AttributeError):
        pass
    try:
        with open(PERMIT_UNITS_PATH, encoding="utf-8", newline="") as handle:
            ends = [re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", row.get("report_to") or "")
                    for row in csv.DictReader(handle)]
        ends = [f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}" for m in ends if m]
        if ends:
            out["weeklyReport"] = max(ends)
    except OSError:
        pass
    for key, path, field in (("zoning", "zoning-source.json", "found"), ("transit", "transit-meta.json", "fetched")):
        try:
            value = json.load(open(os.path.join("data", path), encoding="utf-8")).get(field)
            if value:
                out[key] = value
        except (OSError, ValueError):
            pass
    # For About's "How current each source is" (issue 444): the plat map's last
    # read, the newest Accela export, finish date and county read, and the
    # last day a news story was looked at.
    def newest(path, days):
        try:
            with open(os.path.join("data", path), encoding="utf-8") as handle:
                found = [d for d in days(json.load(handle)) if re.match(r"\d{4}-\d{2}-\d{2}", d or "")]
            return max(found, default="")
        except (OSError, ValueError, AttributeError, TypeError, IndexError):
            return ""
    for key, path, days in (
            ("plats", "plats.json", lambda x: [x.get("fetchedAt")]),
            ("portal", "accela-exports.json", lambda x: [f.get("asOf") for f in x["files"].values()]),
            ("finishDates", "final-dates.json", lambda x: [v[0] for v in x.values()]),
            ("county", "parcel-facts.json", lambda x: [v.get("checked") for v in x.values()]),
            ("news", "news-index.json", lambda x: [v.get("firstSeen") for v in x.values()])):
        value = newest(path, days)
        if value:
            out[key] = value
    return out


def _numbers(text):
    return set(re.findall(r"\b\d{2,5}\b", text or ""))


def _words(text):
    return {w for w in re.findall(r"[a-z]{4,}", (text or "").lower())
            if w not in {"apartments", "apartment", "multi", "family", "multifamily", "building",
                         "phase", "project", "townhomes", "housing", "mixed", "units", "with"}}


def monthly_match(records, monthly):
    """A unit count from the monthly report for this project, but only when
    the report's address or name agrees with the permit records too: the
    report's own tables have typos in their permit numbers."""
    found = {}
    for r in records:
        for key in (r["id"], r["id"][:8]):
            for row in monthly.get(key, []):
                found[row["key"]] = row
    best = None
    for row in found.values():
        addresses = " ".join(r["address"] for r in records)
        notes = " ".join(r["notes"] for r in records)
        if (_numbers(row["address"]) & _numbers(addresses)) or (_words(row["title"]) & _words(notes)):
            if best is None or row["as_of"] > best["as_of"]:
                best = row
    return add_up_buildings(best, records, monthly) if best else None


def add_up_buildings(row, records, monthly):
    """The report's "Raw Data" tab has a line per building, not per project:
    a site with three buildings needs all three lines. Permits withdrawn or
    expired don't count. The other tables already list the whole project."""
    if row["table"] != "Raw Data":
        return row
    latest = {}
    for r in records:
        if cr.stage_of(r["status"]) is None:
            continue
        for other in monthly.get(r["id"], []):
            if other["table"] == "Raw Data" and other["as_of"] >= latest.get(r["id"], other)["as_of"]:
                latest[r["id"]] = other
    if len(latest) < 2:
        return row
    return {**row, "units": str(sum(int(other["units"]) for other in latest.values()))}


def stage_rank(stage):
    return cr.STAGES.index(stage) if stage in cr.STAGES else -1


def annotate(records, weekly, monthly=None):
    for r in records.values():
        r["kind"] = cr.kind_of(r)
        m = monthly_match([r], monthly) if monthly and r["kind"] in ("building", "predev", "other") else None
        r["monthly"] = bool(m)
        # The monthly report's row for this permit: permits on one row are one
        # project, even across parcels (city_records.group_records, #79).
        r["monthly_key"] = m["key"] if m else ""
        if r["monthly"] and r["kind"] == "other" and "Change of Use" in r["type"]:
            r["kind"] = "building"
        row = weekly.get(r["id"])
        units = None
        if row and str(row.get("units", "")).lstrip("-").isdigit():
            units = int(row["units"])
            if r["kind"] == "other" and units >= 2:
                r["kind"] = "building"   # e.g. a residential permit worded unusually
        r["housing"] = r["kind"] in ("building", "predev") and (
            r["monthly"] or cr.is_housing(r, units)
            or bool(r.get("fullNotes")) and cr.is_housing({"notes": r["fullNotes"], "type": r["type"]}, units))


def by_parcel_index(records):
    index = {}
    for r in records.values():
        if r["parcel"]:
            index.setdefault(r["parcel"], []).append(r)
    return index


# Records on a project's parcels that aren't about the building: street
# closures, sidewalk cafes, signs, short-term rentals and the like.
NOISE_TYPES = re.compile(
    r"Right-of-Way|Street Obstruction|Pod/Dumpster|Sidewalk Cafe|Sign Permit|Short Term Rental|Liquor"
    r"|Marijuana|Stormwater|Approach|Blasting",
    re.I,
)


def shown_permits(own, siblings, listed):
    """A project's own permits, plus the trade, remodel, utility and land-use
    permits on its parcels filed since a year before it began (issue 109)."""
    dates = sorted(r["opened"] for r in own if r.get("opened"))
    start = ""
    if dates:
        start = (date.fromisoformat(dates[0]) - timedelta(days=365)).isoformat()
    extra = [s for s in siblings if not NOISE_TYPES.search(s["type"])
             and (PROCESS_TYPES.search(s["type"]) or (s.get("opened") or "") >= start)]
    shown = cr.permit_list(own + extra)
    have = {p["id"] for p in shown}
    for permit in listed:
        if permit not in have:
            shown.append({"id": permit, "type": "", "status": "", "opened": "", "url": ""})
    return shown


def link_permits(projects, records):
    """Fill a permit's missing link wherever the city's map knows its record
    (a permit can reach a project by a path that drops it). The rest stay
    blank: they show unlinked, with a note to search the portal."""
    for p in projects:
        for x in p.get("permits") or []:
            if not x.get("url"):
                x["url"] = (records.get(x.get("id")) or {}).get("aca", "")


def main_permit_url(permits):
    for p in permits:
        if p["url"] and re.search(r"Building New|Change of Use|Residential|Remodel", p["type"]):
            return p["url"]
    for p in permits:
        if p["url"]:
            return p["url"]
    return ""


def since_for(history, pid, stage, fallback):
    """The date a project reached its stage: first seen by a build, or the
    best date the records give for projects already there on the first run."""
    entry = history.get(pid)
    if entry and entry.get("stage") == stage:
        return entry.get("since", fallback)
    since = cr.today_iso() if entry else fallback
    # exact: a build saw the change happen today. Otherwise the date is the
    # best the permit records give, which milestones.py checks against them.
    history[pid] = {"stage": stage, "since": since, "exact": bool(entry)}
    return since


def metres(lat1, lng1, lat2, lng2):
    """Rough distance in metres; fine at city scale."""
    dy = (lat1 - lat2) * 111_320
    dx = (lng1 - lng2) * 111_320 * 0.674          # cos(47.66°)
    return (dx * dx + dy * dy) ** 0.5


# ---- city records → projects ----------------------------------------------
def city_projects(records, by_parcel, weekly, claimed_ids, claimed_parcels,
                  history, previously_shown, geocache, monthly=None, monthly_used=None, previous=None):
    """Every active housing project in the city's records. Returns (projects, warnings, geocache_changed)."""
    warnings = []
    changed = False
    since_predev = (datetime.now(timezone.utc).date().replace(day=1).toordinal()
                    - cr.PREDEV_MONTHS * 30)

    stems = {c for c in claimed_ids if len(c) == 8}
    claimed_ids = set(claimed_ids) | {r["id"] for r in records.values() if r["id"][:8] in stems}
    # Where the city's map has real building permits for housing: a project
    # known only from electrical permits that sits at one of these addresses,
    # or within 60 m of one, is that project's later lots, not a new one.
    real_sites = [r for r in records.values() if r["kind"] == "building" and r["housing"] and not cr.is_proxy(r)
                  and cr.stage_of(r["status"]) is not None]
    real_addresses = {address_key(cr.clean_address(r["address"]) or "") for r in real_sites} - {""}
    real_points = [(r["lat"], r["lng"]) for r in real_sites if r["lat"] and r["lng"]]
    candidates = []
    recent = (datetime.now(timezone.utc).date() - timedelta(days=CHECK_DAYS)).isoformat()
    for r in records.values():
        if (not r["housing"] and r["kind"] in ("predev", "building") and not cr.is_proxy(r)
                and r["type"] in ("Pre-Development Conference", "Commercial Building New")
                and (r["opened"] or "") >= recent and cr.stage_of(r["status"]) not in (None, "Complete")
                and not cr.NOT_HOUSING.search(r["notes"]) and not NOT_HOMES.search(r["notes"])
                and r["id"] not in claimed_ids and r["parcel"] not in claimed_parcels):
            review_queue.add(
                r["id"], cr.nice_case(cr.name_stem(r["notes"])) if r["notes"].isupper() else r["notes"],
                kind="check", reason="city permit map: the name doesn't say if it's housing. Check the city's page",
                address=cr.nice_case(cr.clean_address(r["address"])),
                status="Pre-Application" if r["kind"] == "predev" else cr.stage_of(r["status"]),
                permits=[r["id"]], parcel=r["parcel"], date=r["opened"], url=r["aca"])
        if not r["housing"] or r["id"] in claimed_ids or r["parcel"] in claimed_parcels:
            continue
        if r["kind"] == "predev" and not r.get("monthly") and not r.get("anchor_key") and (not r["opened"] or
                                       datetime.fromisoformat(r["opened"]).toordinal() < since_predev):
            continue
        candidates.append(r)

    # Permits the weekly reports know about but the permit map is missing.
    for permit, row in weekly.items():
        if permit in records or permit in claimed_ids or row.get("parcel") in claimed_parcels:
            continue
        if (to_int(row.get("units")) or 0) < 2:
            continue
        candidates.append({
            "id": permit, "type": "Commercial Building New" if permit.endswith("BLDC") else "Residential Building Permit",
            "status": row.get("status") or "Issued", "opened": us_to_iso(row.get("issue_date")),
            "parcel": row.get("parcel", ""), "address": row.get("address", ""),
            "notes": row.get("brief_description", ""), "neighborhood": "", "lat": None, "lng": None,
            "aca": "", "kind": "building", "housing": True,
        })

    projects = []
    for group in cr.group_records(candidates):
        own = group["records"]
        siblings = [r for parcel in group["parcels"] for r in by_parcel.get(parcel, [])
                    if r["id"] not in {o["id"] for o in own}
                    and not (r.get("separate") and not any(o.get("separate") for o in own))]   # split off (issue 201)
        stage, units, unit_sources, cost, evidence = cr.assess(own, siblings, weekly)
        if stage is None or (stage == "Stalled" and stalls.dead_too_long(own)):
            continue
        if own and all(cr.is_proxy(r) or r["kind"] != "building" for r in own) and any(cr.is_proxy(r) for r in own):
            near = any(address_key(cr.clean_address(r["address"]) or "") in real_addresses for r in own) or any(
                r["lat"] and r["lng"] and any(metres(r["lat"], r["lng"], la, ln) < 60 for la, ln in real_points)
                for r in own)
            if near:
                continue
        row = monthly_match(own, monthly) if monthly else None
        if row and monthly_used is not None:
            monthly_used.add(row["key"])
        # The trust ladder (trust.py, issue 186): the monthly report's number
        # replaces the permits' own only when its table sits higher.
        units_rank = cr.units_rank(own, unit_sources) if units is not None else -1
        if row and (units is None or trust.monthly_rank(row) > units_rank):
            units = int(row["units"])
            unit_sources = [f"city monthly permit report (as of {row['as_of']})"]
            units_rank = trust.monthly_rank(row)
        buildings = [r for r in own if r["kind"] == "building"]
        if units is not None and units < 2:
            continue
        anchored = any(r.get("anchor_key") for r in own)      # anchors.py: always a project
        if units is None and not anchored and not (len(buildings) > 1 or any(MULTI_SIGNAL.search(r["notes"]) for r in own)):
            continue
        first = sorted(own, key=lambda r: (r["opened"], r["id"]))[0]
        pid = "city-" + first["id"].lower()
        # Keep a project's id (its link, its history, edits made to it) when a
        # newly counted older record joins it, e.g. a pre-development meeting
        # read as housing from an Accela export's whole description.
        if pid not in (previous or {}):
            pid = next((f"city-{r['id'].lower()}" for r in sorted(own, key=lambda r: (r["opened"], r["id"]))
                        if f"city-{r['id'].lower()}" in (previous or {})), pid)
        shown_before = pid in history or any(r["id"] in previously_shown for r in own)
        # Finished projects stay on the map if they were on it before, and
        # new ones join it if they finished this year (issue 109). The public
        # records carry no final date, so "finished this year" is read as: the
        # last permit on its parcels was filed on or after Jan. 1.
        # Read from the building's own records and the new-construction
        # permits on its parcels (electrical for a new building, water
        # meters), not later remodels.
        latest = max([r["opened"] for r in own + siblings if r.get("opened") and
                      (r in own or cr.ELEC_NEW.search(r["type"]) or cr.METER_TYPES.search(r["type"]))] or [""])
        if stage == "Complete" and not shown_before and not anchored and (
                latest < COMPLETE_SINCE or not all(r["type"] in NEW_HOUSING_TYPES or cr.is_proxy(r) for r in buildings)
                or NOT_HOMES.search(" ".join(r["notes"] for r in own)) or not (units or 0) >= 2 and not COMPLETE_MULTI.search(" ".join(r["notes"] for r in own))):
            continue

        lat = lng = None
        for r in sorted(own, key=lambda r: r["kind"] != "building"):
            if r["lat"] and r["lng"]:
                lat, lng = r["lat"], r["lng"]
                break
        if lat is None:
            for pin in sorted(group["parcels"]):
                if pin in geocache:
                    lat, lng = geocache[pin]["lat"], geocache[pin]["lng"]
                    break
                try:
                    found = lookup_parcel(pin)
                except Exception:
                    break
                if found:
                    lat, lng = found[0], found[1]
                    geocache[pin] = {"lat": lat, "lng": lng, "address": found[2]}
                    changed = True
                    break
        if lat is None:
            hit, hit_changed = locate_by_permits([r["id"] for r in own], geocache)
            changed = changed or hit_changed
            if hit:
                lat, lng = hit[0], hit[1]
        if lat is None:
            # Any other permit on its parcels the city's map has placed.
            for r in sorted(siblings, key=lambda r: r["opened"], reverse=True):
                if r["lat"] and r["lng"]:
                    lat, lng = r["lat"], r["lng"]
                    break
        if lat is None:
            # The city's address locator, with any address its permits carry.
            for a in [r["address"] for r in own + siblings] + [weekly.get(r["id"], {}).get("address", "") for r in own]:
                a = cr.clean_address(a)
                if not a:
                    continue
                key = "address:" + re.sub(r"\s+", " ", a.upper())
                hit = geocache.get(key)
                if not hit:
                    found = cr.geocode(a)
                    if found:
                        hit = {"lat": found[0], "lng": found[1], "address": found[2]}
                        geocache[key] = hit
                        changed = True
                if hit:
                    lat, lng = hit["lat"], hit["lng"]
                    break
        if lat is None and last_known(previous, pid):
            # Every lookup failed (a slow or down service), but the project was
            # on the map last build: keep it where it was rather than drop it.
            lat, lng = last_known(previous, pid)
            warnings.append(f"City: {first['notes'] or first['id']} ({first['id']}): couldn't look up its "
                            "location today; kept its last known location.")
        if lat is None:
            review_queue.add(first["id"], cr.nice_case(cr.name_stem(first["notes"])) or first["id"], kind="place",
                             reason="city permit map: couldn't find where it is. Add it and drop the pin",
                             address=cr.nice_case(cr.clean_address(first["address"])), units=units, status=stage,
                             permits=[r["id"] for r in own], parcel=first.get("parcel", ""),
                             date=first.get("opened", ""), url=first.get("aca", ""))
            continue

        addresses = []
        for r in sorted(own, key=lambda r: r["kind"] != "building"):
            a = cr.clean_address(r["address"]) or cr.clean_address(weekly.get(r["id"], {}).get("address", ""))
            if a and a not in addresses:
                addresses.append(a)
        if not addresses:
            # The permit's own address field held a note; trade permits on
            # the same parcel usually carry the real one.
            for r in sorted(siblings, key=lambda r: r["opened"]):
                a = cr.clean_address(r["address"])
                if a:
                    addresses.append(a)
                    break
        address = " & ".join(addresses[:2]) + (f" and {len(addresses) - 2} more" if len(addresses) > 2 else "")
        name = cr.name_for(own, units, addresses[0] if addresses else "")
        # Keep last build's name when it came from one of these records: an
        # older record joining (a pre-development meeting, issue 158) shouldn't
        # rename a project readers already know.
        was = (previous or {}).get(pid, {}).get("name")
        if was and was != name:
            first_address = addresses[0] if addresses else ""
            own_names = {cr.name_for([r], units, first_address) for r in own}
            if was in own_names | {display_tidy.tidy_name(n, first_address, units) for n in own_names}:
                name = was
        if all(cr.is_proxy(r) for r in buildings) and buildings:
            # Known only from electrical permits: a land-use or design record
            # on the parcel often carries the project's real name.
            for r in sorted(siblings, key=lambda r: r["opened"], reverse=True):
                if re.search(r"Project Review|Design Review|Pre-Development", r["type"]) and cr.HOUSING_WORDS.search(r["notes"]):
                    stem = cr.name_stem(r["notes"])
                    if stem and len(stem) > 3:
                        name = cr.nice_case(stem) if stem.isupper() else stem
                        break
        if row and row.get("title") and len(row["title"]) > 3:
            name = row["title"]          # the city's own name for the project

        descriptions = []
        for r in buildings:
            text = tidy_description(weekly.get(r["id"], {}).get("detailed_description", ""))
            if text and text not in descriptions:
                descriptions.append(text)
        description = " / ".join(descriptions)
        if not description and row and row.get("description"):
            description = row["description"]          # the monthly report's words
        if not description:                           # the whole description, from an Accela export
            description = " / ".join(dict.fromkeys(
                accela.tidy(r["fullNotes"]) for r in buildings + [r for r in own if r["kind"] == "predev"]
                if r.get("fullNotes")))
        stories = [int(n) for n in re.findall(r"(\d+)[- ]stor(?:y|ies)", description, re.I)]

        permits = shown_permits(own, siblings, [])
        dates = sorted(r["opened"] for r in own if r["opened"])
        issued = [us_to_iso(weekly[r["id"]].get("issue_date")) for r in own if r["id"] in weekly]
        fallback = (max(issued) if stage == "Approved" and issued else latest if stage == "Complete" and latest
                    else dates[-1] if dates else "")
        since = since_for(history, pid, stage, fallback)
        sources = []
        for r in own:
            url = city_report_url(weekly.get(r["id"], {}).get("report_url"))
            if url and url not in sources:
                sources.append(url)

        fields = [
            f for f in [
                field("Stage", stage),
                field("Housing units", f"{units:,}" if units else ""),
                field("Stories", str(max(stories)) if stories else ""),
                field("Estimated cost", f"${cost:,}" if cost else ""),
                field("Permit application", main_permit_url(permits), kind="link"),
                field("Source", "City of Spokane permit records"
                      + (" and weekly permit report" if sources else "")),
            ] if f
        ]
        projects.append({
            "id": pid,
            "name": name,
            "address": address,
            "neighborhood": cr.neighborhood_of(own),
            "parcelId": first.get("parcel", ""),
            "lat": lat,
            "lng": lng,
            "status": stage,
            "statusUpdated": since,
            "stageSource": "city permit records: " + "; ".join(evidence),
            "lastVerified": cr.today_iso(),
            "projectType": "Housing" if (units or 0) >= 10 else ("Middle housing" if units else ""),
            "units": units,
            "unitsSource": ", ".join(unit_sources),
            "stories": max(stories) if stories else None,
            "description": description,
            "permitNumbers": [p["id"] for p in permits],
            "permits": permits,
            "drbFile": "",
            "imageUrl": "",
            "imageCredit": "",
            "docUrl": "",
            "docLabel": "",
            "sourceUrls": sources,
            "autoAdded": True,
            "fields": fields,
        })
        trust.seed(projects[-1], "units", units_rank, row["as_of"] if row and unit_sources and "monthly" in unit_sources[0] else "")
        trust.seed(projects[-1], "stories", cr.units_rank(own, ["permit description"]))
        trust.seed(projects[-1], "estCost", trust.BUILDING)
    return projects, warnings, changed


def address_key(text):
    """'2607 S Ray St' -> '2607 S RAY'. Empty when there's no house number."""
    match = re.match(r"^\s*(\d+)(?:-\d+)?\s+([NSEW])\.?\s+([A-Za-z0-9]+)", text or "")
    return f"{match.group(1)} {match.group(2).upper()} {match.group(3).upper()}" if match else ""


MONTHLY_STAGE = [
    (re.compile(r"pdev|mfte|future|proposed", re.I), "Pre-Application"),
    (re.compile(r"plan review", re.I), "Applied"),
    (re.compile(r"largest projects|issued", re.I), "Approved"),
]


def last_known(previous, pid):
    """(lat, lng) of a project on the last build's map, or None."""
    p = (previous or {}).get(pid) or {}
    if isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lng"), (int, float)):
        return p["lat"], p["lng"]
    return None


# ---- projects only the monthly report knows about ---------------------------
def monthly_only_projects(monthly, used, records, projects, history, geocache=None, previous=None, plat_sites=()):
    """Projects the monthly report lists that neither the permit map nor the
    sheet covers, placed by the city's address locator. Places found are kept
    in the geocache (key "address:<ADDRESS>"), so the locator is asked once per
    address, not every build. Returns (projects, warnings, geocache_changed)."""
    geocache = {} if geocache is None else geocache
    warnings, out, changed = [], [], False
    rows = {}
    for entries in monthly.values():
        for row in entries:
            rows[row["key"]] = row
    shown_ids = {p for project in projects for p in project.get("permitNumbers", [])}
    taken = set()
    for project in projects:
        for part in re.split(r"\s*&\s*|\s+and\s+", project.get("address", "")):
            if address_key(part):
                taken.add(address_key(part))
    for key in used:
        if key in rows and address_key(rows[key]["address"]):
            taken.add(address_key(rows[key]["address"]))
    cutoff = (datetime.now(timezone.utc).date().toordinal() - 270)
    for key, row in sorted(rows.items(), key=lambda kv: -int(kv[1]["units"])):
        permits = row["permits"].split(";")
        if key in used or any(p in records or any(s.startswith(p) for s in shown_ids) for p in permits):
            continue
        if int(row["units"]) < 2 or not row.get("as_of"):
            continue
        if datetime.fromisoformat(row["as_of"]).toordinal() < cutoff:
            continue
        akey = address_key(row["address"])
        if not akey:
            review_queue.add(key, row["title"] or row["address"] or key, kind="place",
                             reason="monthly permit report: no street address. Add it and drop the pin",
                             address=row["address"], units=int(row["units"]), permits=permits,
                             status=next((st for rx, st in MONTHLY_STAGE if rx.search(row["table"])), "Applied"),
                             date=row["as_of"])
            continue
        if akey in taken:
            continue
        pid = "monthly-" + key.lower()
        cache_key = "address:" + re.sub(r"\s+", " ", row["address"].strip().upper())
        if cache_key in geocache:
            hit = geocache[cache_key]
            lat, lng, matched = hit["lat"], hit["lng"], hit["address"]
        else:
            # A house-number range ("2715-2779 E Dalke") the locator can't
            # place may be a townhome plat on the city's plat map.
            found = cr.geocode(row["address"]) or plats.place_in_range(row["address"], plat_sites)
            if found:
                lat, lng, matched = found
                geocache[cache_key] = {"lat": lat, "lng": lng, "address": matched}
                changed = True
            elif last_known(previous, pid):
                # The locator didn't answer (or didn't match) today, but the
                # project was on the map last build: keep it where it was.
                lat, lng = last_known(previous, pid)
                matched = previous[pid].get("address") or row["address"]
                warnings.append(f"Monthly: couldn't look up {row['title']} at \"{row['address']}\" today; "
                                "kept its last known location.")
            else:
                review_queue.add(key, row["title"] or row["address"] or key, kind="place",
                                 reason="monthly permit report: couldn't find the address. Add it and drop the pin",
                                 address=row["address"], units=int(row["units"]), permits=permits,
                                 status=next((st for rx, st in MONTHLY_STAGE if rx.search(row["table"])), "Applied"),
                                 date=row["as_of"])
                continue
        stage = next((st for rx, st in MONTHLY_STAGE if rx.search(row["table"])), "Applied")
        if stage == "Applied" and str(row.get("approved")).lower() == "true":
            stage = "Approved"
        units = int(row["units"])
        since = since_for(history, pid, stage, row["as_of"])
        fields = [f for f in [
            field("Stage", stage),
            field("Housing units", f"{units:,}"),
            field("Estimated cost", f"${int(row['valuation']):,}" if str(row.get("valuation", "")).isdigit() else ""),
            field("Source", f"City of Spokane monthly permit report, as of {row['as_of']}"),
        ] if f]
        out.append({
            "id": pid, "name": row["title"] or cr.nice_case(matched.split(",")[0]),
            "address": cr.nice_case(matched.split(",")[0]),
            "neighborhood": "", "parcelId": "", "lat": lat, "lng": lng,
            "status": stage, "statusUpdated": since,
            "stageSource": f"city monthly permit report ({row['table']}, as of {row['as_of']})",
            "lastVerified": row["as_of"],
            "projectType": "Housing" if units >= 10 else "Middle housing",
            "units": units, "unitsSource": f"city monthly permit report (as of {row['as_of']})",
            "stories": None, "description": row.get("description", ""),
            "permitNumbers": [p for p in permits if len(p) > 8] or permits[:1],
            "permits": [{"id": p, "type": "", "status": "", "opened": "", "url": ""}
                        for p in ([p for p in permits if len(p) > 8] or permits[:1])],
            "drbFile": "", "imageUrl": "", "imageCredit": "", "docUrl": "", "docLabel": "",
            "sourceUrls": [], "autoAdded": True, "fields": fields,
        })
        trust.seed(out[-1], "units", trust.monthly_rank(row), row["as_of"])
        taken.add(akey)
    return out, warnings, changed


def field(label, value, kind="text"):
    """Fields with no value are left out entirely, not rendered as blanks."""
    if value in (None, "", []):
        return None
    return {"label": label, "value": value, "kind": kind}


PARCEL_PERMIT_YEARS = 4     # how far back a parcel's permits can belong to a permit-less project


def link_parcel_permits(projects, records, by_parcel, weekly, history, today=None):
    """Permits for projects that came in with no permit numbers (incentive
    contracts, monthly-report rows, hand-added projects), now that they have
    a parcel: the building, change-of-use and pre-development records on
    that parcel from the last few years that no other project has claimed
    (issue 155). They give the page its permit list and application link,
    and can move its stage forward -- never back. Plats are left to plats.py."""
    today = today or date.today()
    cutoff = date(today.year - PARCEL_PERMIT_YEARS, today.month, min(today.day, 28)).isoformat()
    claimed = {n.upper() for p in projects for n in p.get("permitNumbers") or []}
    notes = []
    for p in projects:
        if p.get("permitNumbers") or p.get("id", "").startswith("plat"):
            continue
        pins = set(p.get("parcels") or []) | ({p["parcelId"]} if p.get("parcelId") else set())
        here = [r for pin in pins for r in by_parcel.get(pin, [])]
        # The contract or report already says it's housing, so its building
        # records count as housing even when their wording doesn't.
        own = [dict(r, housing=True) for r in here
               if r.get("kind") in ("building", "predev") and r["id"].upper() not in claimed
               and (r.get("opened") or "") >= cutoff]
        if not own:
            continue
        ids = {r["id"] for r in own}
        siblings = [r for r in here if r["id"] not in ids]
        shown = shown_permits(own, siblings, [])
        p["permits"] = shown
        p["permitNumbers"] = [x["id"] for x in shown]
        claimed |= {r["id"].upper() for r in own}
        fields = p.setdefault("fields", [])
        url = main_permit_url(shown)
        if url and not any(f.get("label") == "Permit application" for f in fields):
            at = next((i + 1 for i, f in enumerate(fields) if f.get("label") == "Housing units"), len(fields))
            fields.insert(at, field("Permit application", url, kind="link"))
        city_stage, _, _, _, evidence = cr.assess(own, siblings, weekly)
        if city_stage and city_stage != "Stalled" and p.get("status") != "Stalled" and stage_rank(city_stage) > stage_rank(p.get("status")):
            notes.append(f'{p.get("name") or p["id"]}: stage moved from {p.get("status")} to {city_stage} '
                         f'by permits on its parcel ({"; ".join(evidence)}).')
            p["status"] = city_stage
            p["stageSource"] = "city permit records on its parcel: " + "; ".join(evidence)
            fallback = max((r.get("opened") or "" for r in own), default="") or today.isoformat()
            p["statusUpdated"] = since_for(history, p["id"], city_stage, fallback)
            for f in fields:
                if f.get("label") == "Stage":
                    f["value"] = city_stage
        print(f"Permits by parcel: {p['id']} gets {', '.join(sorted(ids))}")
    return notes


NUMBER_WORDS = "one two three four five six seven eight nine ten eleven twelve".split()
STATED_STORIES = re.compile(r"\b(\d{1,2}|" + "|".join(NUMBER_WORDS) + r")[- ]stor(?:y|ies)\b(?!\s+(?:parking|garage|addition))", re.I)


def stated_stories(text):
    """The stories a description gives, the tallest building's if several, or
    None. Not from one that mentions an existing building, which may be the
    one it's measuring."""
    if not text or re.search(r"\b(existing|replac\w+|demoli\w+)\b", text, re.I):
        return None
    found = [int(w) if w.isdigit() else NUMBER_WORDS.index(w.lower()) + 1 for w in STATED_STORIES.findall(text)]
    return max(found, default=0) or None


def fill_stories(projects, edit_history):
    """Stories a project's description states and no other source gave (issue
    452). A count you edited, or cleared, stays as you left it."""
    for p in projects:
        yours = any("stories" in (h.get("set") or {}) for h in edit_history.get(p["id"], []))
        n = None if p.get("stories") or yours else stated_stories(p.get("description"))
        if n:
            p["stories"] = n
            edits.set_detail(p, "stories", n)


def relocate(projects, place, warnings):
    """Projects whose location was cleared in the editor (edits.py): the pin
    goes to the address, by the city's locator then the county's parcels.
    If neither finds it, the pin stays where it was and the build says so."""
    for p in projects:
        if not p.pop("_relocate", False):
            continue
        hit = place(p.get("address") or "") if p.get("address") else None
        if hit:
            p["lat"], p["lng"] = hit[0], hit[1]
            warnings.append(f"{p.get('name')}: location cleared in the editor; pin moved to {p['address']}.")
        else:
            warnings.append(f"{p.get('name')}: location cleared in the editor, but {p.get('address') or 'its address'} "
                            "couldn't be found, so the pin stays where it was. Pick it on the map in the editor.")


# ---- main(): the whole build, step by step ----------------------------------
def main():
    review_queue.reset()
    warnings = []
    projects = []
    geocache = load_geocache()

    city = load_city_permits()
    if city:
        print(f"Read {len(city)} permits from the city's weekly reports.")

    # Anchors (anchors.py, issue 186): permit numbers that must be a project,
    # with the parcels they name. Their records are fetched however old.
    anchor_list = anchors.load()
    anchor_permits = {p.upper() for a in anchor_list if not a.get("join")
                      for p in [a["permit"]] + list(a.get("permits") or [])}
    anchor_parcels = {a["parcel"] for a in anchor_list if a.get("parcel")}

    # Today's city permit records, and what the last build published.
    monthly = load_monthly()
    # The day each finished building passed its final inspection (finals.py).
    final_days, final_warnings = finals.fetch()
    warnings.extend(final_warnings)
    records, record_warnings = cr.fetch(anchor_permits, anchor_parcels, set(city), set(monthly))
    warnings.extend(record_warnings)
    # Accela exports (accela.py, issue 158): every record seen in a CSV
    # downloaded from the city's permit portal, and the whole description
    # for permits the city's map names in a few words.
    try:
        exports = accela.update()
        if exports:
            print(f"Accela exports: {len(exports)} records; whole descriptions for "
                  f"{accela.full_notes(records, exports)} permit(s) on the city's map.")
    except Exception as error:
        exports = {}
        warnings.append(f"Accela exports: skipped today ({type(error).__name__}: {error}).")
    annotate(records, city, monthly)
    by_parcel = by_parcel_index(records)
    # The city's plat map (plats.py): permits inside a townhome or unit-lot
    # plat group into one project, and a housing plat with no permit yet is
    # published as Pre-Application below.
    # A problem here never stops the build: the map just goes without plats.
    try:
        plat_sites, plat_warnings = plats.fetch()
        warnings.extend(plat_warnings)
        plats.tag(records, plat_sites)
    except Exception as error:
        plat_sites = []
        warnings.append(f"Plats: skipped today ({type(error).__name__}: {error}).")
    history = cr.load_json(cr.HISTORY_PATH, {})
    monthly_used = set()
    previous = cr.load_json("projects.json", {}).get("projects", [])
    previously_shown = {p for project in previous for p in project.get("permitNumbers", [])}
    previous_by_id = {p["id"]: p for p in previous if p.get("id")}
    # A finished townhome or duplex on a short plat's page belongs to that page
    # (houses.finished_attached), so it never comes back as a project of its own.
    on_plats = {x["id"] for p in previous if p.get("shortPlat") for x in p.get("permits") or []}
    if city:
        write_not_on_site(city, anchor_permits)
    # Anchors (anchors.py, issue 186): the permits an anchor lists are one
    # project, and count as housing, so the city's own steps build it.
    anchors.tag(records, anchor_list)
    auto, auto_warnings, auto_cache = city_projects(
        records, by_parcel, city, set(), set(), history,
        previously_shown - on_plats, geocache, monthly, monthly_used, previous_by_id,
    )
    warnings.extend(auto_warnings)
    if auto_cache:
        save_geocache(geocache)
    taken = {p["id"] for p in projects}
    auto = [p for p in auto if p["id"] not in taken]
    projects.extend(auto)
    extra, extra_warnings, extra_cache = monthly_only_projects(monthly, monthly_used, records, projects, history,
                                                               geocache, previous_by_id, plat_sites)
    warnings.extend(extra_warnings)
    if extra_cache:
        save_geocache(geocache)
    projects.extend(extra)
    # Anchors (anchors.py, issue 186): permit numbers in data/anchors.json
    # that must be a project, even when the city's permit map doesn't return
    # them. Each joins a project that's already there (same parcel, address,
    # or within 60 m) or becomes its own; unclear ones go to /admin/. Before
    # plats and contracts, so those see anchored projects as already there.
    try:
        def place_anchor(address):
            try:
                return cr.geocode(address) or incentives.county_address(address)
            except Exception:
                return None
        cached = len(geocache)
        anchored, anchor_warnings = anchors.apply(projects, anchor_list, records, exports, monthly,
                                                  place_anchor, lookup_parcel, since_for, history,
                                                  geocache=geocache, previous=previous, pins=edits.pins())
        if len(geocache) != cached:
            save_geocache(geocache)
        warnings.extend(anchor_warnings)
        projects.extend(anchored)
        if anchored:
            print(f"Published {len(anchored)} anchored project(s) (data/anchors.json).")
    except Exception as error:
        warnings.append(f"Anchors: skipped today ({type(error).__name__}: {error}).")
    try:
        plats_used, plat_warnings = plats.enrich(projects, plat_sites, records)
        warnings.extend(plat_warnings)
        plat_only, plat_warnings = plats.only_projects(plat_sites, plats_used, projects, since_for, history,
                                                       records=records,
                                                       skip={x["key"] for x in plat_sites if houses.plat_kind(x) == "short"})
        warnings.extend(plat_warnings)
    except Exception as error:
        plat_only = []
        warnings.append(f"Plats: skipped today ({type(error).__name__}: {error}).")
    projects.extend(plat_only)
    if plat_only:
        print(f"Published {len(plat_only)} project(s) known only from the city's plat map.")
    # Houses, ADUs and short plats (houses.py, issue 123): every short plat is
    # a project, a new house built with an ADU is a project, and every other
    # new house or ADU goes in the map's Houses or ADUs layer.
    house_items, house_taken, houses_ok = [], set(), False
    shown_homes = {h["id"] for h in houses.load_layer()} | previously_shown
    try:
        claimed = {n for p in projects for n in p.get("permitNumbers") or []}
        claimed_parcels = {p.get("parcelId") for p in projects} | {
            records[n]["parcel"] for n in claimed if n in records and records[n]["kind"] in ("building", "predev")}
        house_items = houses.collect(records, plat_sites, claimed, claimed_parcels)
        candidates = houses.short_sites(plat_sites, house_items, previous_by_id)
        in_plats = house_items + houses.finished_attached(
            records, candidates, claimed,
            lambda r: finals.homes_in(finals.facts(r["id"], records, exports), city, final_days))
        warnings.extend(plats.locate_all(candidates))
        try:
            uses = houses.county_uses(candidates, parcel_facts.ask_county)
        except Exception as error:
            uses = {}
            warnings.append(f"Short plats: the county didn't say what's on the land today ({error}); "
                            "home counts are the plats' own.")
        short, taken, short_warnings = houses.short_plat_projects(
            candidates, in_plats, projects, since_for, history, uses, shown_homes, previous_by_id)
        warnings.extend(short_warnings)
        house_taken |= taken
        pairs, _ = houses.pair_up([i for i in house_items if i["id"] not in house_taken])
        pair_projects = houses.house_adu_projects(pairs, since_for, history, shown_homes)
        house_taken |= {n for p in pair_projects for n in p["permitNumbers"]}
        projects.extend(short + pair_projects)
        houses_ok = True
        print(f"Published {len(short)} short plat(s) and {len(pair_projects)} House + ADU project(s).")
    except Exception as error:
        warnings.append(f"Houses and short plats: skipped today ({type(error).__name__}: {error}).")
    # MFTE contracts and affordable-housing awards (incentives.py), from the
    # hand-kept lists in data/ and any agenda PDFs agendas.py has read.
    try:
        place = place_address
        known = {r.get("record", "").upper() for r in incentives.read_csv(incentives.PATHS[0]) if r.get("record")}
        funded, funded_warnings, funded_cache = incentives.apply(projects, records, geocache, place,
                                                                  since_for, history,
                                                                  applied_rows=accela.applications(exports, known),
                                                                  same_as=anchors.contract_aliases())
        warnings.extend(funded_warnings)
        if funded_cache:
            save_geocache(geocache)
        plats.enrich(funded, plat_sites, records)     # a Plat line for a new one inside a plat
        projects.extend(funded)
        if funded:
            print(f"Published {len(funded)} project(s) known only from MFTE contracts or housing awards.")
    except Exception as error:
        warnings.append(f"MFTE contracts and awards: skipped today ({type(error).__name__}: {error}).")
    # Homes (by the trust ladder) and blank descriptions from Accela exports
    # (accela.py, issue 158).
    try:
        n = accela.fill(projects, exports)
        if n:
            print(f"Filled {n} blank field(s) from Accela exports.")
    except Exception as error:
        warnings.append(f"Accela exports: filling blanks skipped today ({type(error).__name__}: {error}).")
    # Uploaded SEPA checklists (sepa.py, issue 156): homes, stories, floor
    # area and parking from checklists read by `python3 sepa.py`, by the
    # trust ladder (trust.py, issue 186).
    # Before your edits, so an edit always wins.
    sepa_extracts = sepa.load_extracts()
    try:
        n, sepa_notes = sepa.fill(projects, sepa_extracts)
        warnings.extend(sepa_notes)
        if n:
            print(f"Filled {n} blank field(s) from uploaded SEPA checklists.")
    except Exception as error:
        warnings.append(f"SEPA checklists: skipped today ({type(error).__name__}: {error}).")

    # Merges into a project not built from city records (anchors.py, issue 201):
    # after contracts and plats exist, joined permits move to the project they join.
    try:
        warnings.extend(anchors.rejoin(projects, anchor_list, records, exports, monthly))
    except Exception as error:
        warnings.append(f"Merges: skipped today ({type(error).__name__}: {error}).")

    # Signs the homes are finished (movein.py): water meters installed inside
    # the project's parcels, and the city's rental registry. A registration
    # with about the project's home count moves it to Complete. Before your
    # edits, so the city can move a hand-set stage forward, never back.
    try:
        warnings.extend(movein.assign(projects))
    except Exception as error:
        warnings.append(f"Move-in signs: skipped today ({type(error).__name__}: {error}).")

    # Your edits from the site (data/edits/), applied after everything above so
    # the daily rebuild can't undo them, and before the steps below so zoning,
    # housing type, density and the pipeline counts all use the edited values.
    hidden, edit_history, skipped, unit_updates = [], {}, set(), []
    # Every unit count the city has reported, per project (issue 145): a new
    # number since your edit wins; an old one doesn't.
    units_path = os.path.join("data", "units-history.json")
    try:
        with open(units_path, encoding="utf-8") as handle:
            units_history = json.load(handle)
    except (OSError, ValueError):
        units_history = {}
    for p in projects:
        p["_autoStatus"] = p.get("status")   # stalls.py: the stage before your edits
    edits.record_units(projects, units_history, date.today().isoformat())
    trust.strip(projects)
    projects, edit_warnings = edits.apply(projects, normalise_stage, stage_rank,
                                          hidden_out=hidden, history_out=edit_history, skipped_out=skipped,
                                          units_history=units_history, updates_out=unit_updates)
    relocate(projects, place_address, edit_warnings)
    # Stages for projects you added permits to, from all of their buildings (finals.py).
    try:
        edit_warnings.extend(finals.stages(projects, records, exports, by_parcel, city, final_days))
    except Exception as error:
        edit_warnings.append(f"Finished buildings: skipped today ({type(error).__name__}: {error}).")
    # Projects that have gone quiet (stalls.py, issue 194): 18 months with no
    # city filing while being explored, or every building permit dead.
    edit_warnings.extend(stalls.apply(projects, records, exports, history=edit_history))
    with open(units_path, "w", encoding="utf-8") as handle:
        json.dump(units_history, handle, indent=0, sort_keys=True)
    # /admin/'s "Unit updates": edited counts the city has since replaced.
    with open(os.path.join("data", "unit-updates.json"), "w", encoding="utf-8") as handle:
        json.dump(sorted(unit_updates, key=lambda u: u["since"], reverse=True), handle, indent=1, ensure_ascii=False)
    warnings.extend(edit_warnings)
    # A project with no pin (an edit cleared it, or a source never gave one)
    # is placed from its address, else keeps the last build's pin, else sits
    # out this build. One project never holds back the whole refresh.
    projects, pin_warnings, pin_cache = locate_pinless(projects, geocache, previous_by_id, place_address)
    warnings.extend(pin_warnings)
    if pin_cache:
        save_geocache(geocache)
    # The editor's History tab: every edit applied to each project.
    with open(os.path.join("data", "edit-history.json"), "w", encoding="utf-8") as handle:
        json.dump(edit_history, handle, indent=1, ensure_ascii=False)
    # The editor's "Hidden from the map" list, so a hidden project can be put back.
    with open(os.path.join("data", "hidden.json"), "w", encoding="utf-8") as handle:
        json.dump(sorted(hidden, key=lambda h: h["name"].lower()), handle, indent=2)
    stage_history = history  # milestones.py reads it after the last pass
    if extra:
        print(f"Published {len(extra)} project(s) known only from the city's monthly report.")
    cr.save_json(cr.HISTORY_PATH, history)
    if auto:
        counts = {}
        for p in auto:
            counts[p["status"]] = counts.get(p["status"], 0) + 1
        print(f"Published {len(auto)} project(s) from the city's permit records: "
              + ", ".join(f"{n} {s}" for s, n in counts.items()))

    # Housing permits in the city's reports that aren't on the map at all, for
    # the editor's "Start from a permit" list.
    write_candidates(projects, city, monthly, anchor_permits, hidden, skipped, records, exports, final_days)

    # Last pass: tidy raw city text (abbreviations, shouting, stray notes in
    # addresses). Sheet-typed names and descriptions are left alone.
    # Each of the steps from here on runs through soft(): if one crashes, the
    # build notes say so, its fields keep the last build's values, and the
    # rest of the build carries on (#79).
    def soft(step, fn, *args):
        return soft_step(step, fn, args, projects, previous_by_id, warnings)

    # Blank descriptions again, now that edits and merges may have added permits (accela.py).
    soft("Blank descriptions from permits", accela.fill_descriptions, projects, exports)
    soft("Tidying names and addresses", display_tidy.polish, projects)
    # City descriptions rewritten into clean sentences by an open model on
    # Cloudflare Workers AI, every rewrite checked first (describe_ai.py, issue 204).
    # Your edited descriptions are never touched.
    soft("Description rewrites", describe_ai.apply, projects)
    # Once every description is in, permits' own included.
    soft("Stories from descriptions", fill_stories, projects, edit_history)
    # Automatic "In the news" links from data/news-matches.json (news_links.py, #15):
    # up to five with your hand-entered ones, one TV story at most, and never one you removed.
    soft("News links", news_links.apply, projects)
    # Building type and the middle-housing flag (see housing_types.py).
    soft("Building types", housing_types.classify_all, projects)
    # Official neighborhood council and council district (see boundaries.py).
    soft("Neighborhoods and council districts", boundaries.assign, projects)
    # Outlines of those areas, drawn on the map when someone filters to one.
    soft("Neighborhood outlines", boundaries.write_outlines)
    # Lot size and homes per acre, zoning, and distance to frequent transit
    # (see site_facts.py). Each source fails soft.
    # Parcel numbers for projects that only came with an address, from the
    # county parcel under their pin, before the lot and parcel facts need them.
    soft("Parcel numbers from addresses", fill_parcels, projects, geocache)
    # ...and, with a parcel, the permits on it for projects that had none.
    soft("Permits by parcel", link_parcel_permits, projects, records, by_parcel, city, history)
    soft("Lot size, zoning and transit", site_facts.assign, projects, records, cr.kind_of)
    # What's on the site, assessed land value and the last sale, from the
    # County Assessor, by the parcels site_facts found (see parcel_facts.py).
    soft("Parcel facts", parcel_facts.assign, projects)
    # Groceries, schools, parks and more within a 10-minute walk, from
    # OpenStreetMap, refreshed weekly (see walk.py).
    soft("10-minute walk", walk.assign, projects)
    # Stats' "The benefits": the city's side of the everyday-needs chart, rents
    # and room for neighbors, from saved downloads (see benefits.py).
    soft("The benefits", benefits.write)
    # The nearest Street View panorama and which way to face, from Google's
    # free metadata service, rechecked monthly (see streetview.py).
    soft("Street View", streetview.assign, projects)
    # Historic district, MFTE area, Opportunity Zone, QCT and Census tract,
    # from the monthly map layers in layers/ (see designations.py).
    soft("Designated areas", designations.assign, projects)
    # Homes enabled by zoning reform: each project filed since the 2022 pilot,
    # tested against the old residential rules (reform.py, issue 295).
    soft("Zoning reform", reform.assign, projects)
    # Dated milestones for each project's timeline (see milestones.py).
    soft("Timelines", milestones.add_milestones, projects, records, by_parcel, city, stage_history, exports)
    # The day each building was finished, on permits, timelines and Complete projects (finals.py).
    soft("Finish dates", finals.dates, projects, records, exports, city, final_days)
    soft("Saved finish dates", lambda: finals.save(
        projects, final_days, also=[p["id"] for p in forecast.housing_permits(city)]))
    # Links to the city's SEPA checklists, and /admin/'s list of uploaded
    # checklists with any numbers that disagree with the map (sepa.py, issue 156).
    def sepa_links():
        reviews, note = sepa.load_index()
        sepa.link(projects, reviews)
        sepa.review(projects, sepa_extracts, kept=edits.kept_checklist_numbers())
        return [note] if note else []
    soft("SEPA checklist links", sepa_links)
    # Links to Hearing Examiner decisions, the city's land-use project pages
    # and Design Review Board records, matched by record number (citydocs.py, issue 290).
    def city_docs():
        cache, notes = citydocs.load()
        citydocs.link(projects, cache)
        return notes
    soft("City documents", city_docs)

    # A refresh in the evening runs on the next day's date in UTC: "Last
    # checked" is Spokane's day (issue 440).
    here = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    for p in projects:
        if (p.get("lastVerified") or "") > here:
            p["lastVerified"] = here

    projects.sort(key=lambda p: p.get("statusUpdated") or "", reverse=True)

    # Every project's id must be unique: it's the project's link (?p=, and
    # its own page). Auto-added and sheet ids can't normally collide, but if
    # they ever do, later ones get a suffix rather than overwriting.
    taken_ids = set()
    for p in projects:
        if p["id"] in taken_ids:
            n = 2
            while f'{p["id"]}-{n}' in taken_ids:
                n += 1
            warnings.append(f'{p["name"]}: id "{p["id"]}" was already used; published as "{p["id"]}-{n}".')
            p["id"] = f'{p["id"]}-{n}'
        taken_ids.add(p["id"])

    # Projects on the last build's map that aren't on this one, and weren't
    # hidden on purpose: usually expected (finished, merged into
    # another project), but said out loud so a silent drop can't go unseen.
    warnings.extend(left_the_map(previous_by_id, projects, hidden, anchors.contract_aliases()))

    # First-page thumbnails for linked design PDFs (see pdf_thumbs.py).
    soft("PDF thumbnails", pdf_thumbs.add, projects)

    # Owner and builder, company names only, where no developer is listed (issue 157).
    soft("Owners and builders", owner_names.assign, projects, city)

    # One spelling per developer and architect, for ?who= and /by/ pages (#54).
    soft("Developer and architect names", names.add, projects)

    # Every permit the city's map knows links to its record.
    link_permits(projects, records)

    # Last check before anything is saved (#79). If it fails, the build stops
    # here: nothing is published and the last good data stays on the site.
    held = publish_check(projects, previous, hidden)
    if held:
        print("\nNOT PUBLISHED. " + held, file=sys.stderr)
        sys.exit(1)

    # The Houses and ADUs layers (houses.json) and the totals every page reads
    # (issue 123). If sorting failed today, yesterday's houses.json stands.
    if houses_ok:
        layer = houses.layer_items(house_items, house_taken, shown_homes)
        warnings.extend(houses.add_site_facts(layer))
        home_rows = houses.write_layer(layer, houses.load_areas())
        print(f"Wrote houses.json: {sum(h['kind'] == 'house' for h in home_rows)} houses, "
              f"{sum(h['kind'] == 'adu' for h in home_rows)} ADUs.")
    else:
        home_rows = houses.load_layer()
    totals = houses.totals(projects, home_rows, STAGE_NAMES)

    # Written to the project root, not into data/, so that every deployment
    # method serves it. Some upload flows drop subfolders.
    with open("projects.json", "w", encoding="utf-8") as handle:
        json.dump(
            {
                "builtAt": datetime.now(timezone.utc).isoformat(),
                "sourceDates": source_dates(),
                "stages": STAGES,
                "totals": totals,
                # The page key for the Street View tab; absent, no tab.
                **({"streetViewKey": streetview.embed_key()} if streetview.embed_key() else {}),
                "projects": projects,
            },
            handle,
            indent=2,
        )

    print(f"\nWrote projects.json with {len(projects)} projects.")
    # Today's count of projects and homes by stage (see pipeline_history.py).
    try:
        day = pipeline_history.record(projects, STAGE_NAMES)
        print(f"Pipeline on {day['date']}: {day['projects']} projects, {day['homes']:,} homes.")
    except Exception as error:  # never let the log stop the build
        warnings.append(f"Could not update data/pipeline-history.csv: {error}")
    # How often projects move on from each stage (stage_odds.py, issue 194).
    # Phase 0: data/stage-odds.json only; nothing on the site reads it yet.
    soft("Stage odds", stage_odds.main, [])
    # When the homes will likely open (forecast.py, issue 293): data/forecast.json
    # for Stats and the project pages below, and once a quarter a saved copy in
    # data/forecast-log.csv for the track record.
    soft("Delivery forecast", lambda: forecast.main([], city, projects, final_days=final_days))
    # The development performance model (performance.py, issue 336): what
    # happens to Spokane's housing projects, for evidence.py and the pro forma.
    soft("Performance model", performance.main, [], projects)
    # What changed on each project since the last build (see changes.py),
    # read by the pages below.
    soft("What changed", changes.update, projects)
    soft("Corrections", corrections.build, edit_history, projects)
    # The Latest page's feed (latest.py, issue 242): data/latest.json and
    # data/latest.xml (RSS); held-back updates become build notes for /admin/.
    soft("Latest feed", latest.run, projects)
    # Housing Wrapped (/wrapped): data/wrapped.json and a page per
    # neighborhood. cards.py draws the share images after the build.
    soft("Housing Wrapped", wrapped.run, ".")
    # This month in housing (/month/, issue 60): a page a month and its
    # newsletter version. cards.py draws the pictures after the build.
    soft("This month in housing", month.run, ".")
    # The numbers and terms on the home page, Stats and the Glossary, for
    # readers and crawlers without JavaScript (see prerender.py). Before the
    # pages, which write the sitemap's dates.
    soft("Home, Stats and Glossary text", prerender.write, ".")
    # A page per project, neighborhood and district, for link previews.
    soft("Project, neighborhood and developer pages", pages.write_all, projects, ".", pages.ORIGIN, totals)
    soft("projects.csv", projects_csv.write, projects)
    # The public data API (open_data.py, issue 335), from the files just written.
    soft("Open data", open_data.write, ".")
    soft("Build notes", write_build_notes, projects, warnings)
    if warnings:
        print(f"\n{len(warnings)} thing(s) to look at:")
        for warning in warnings:
            print(f"  - {warning}")
    else:
        print("No problems found.")


# ---- placing projects with no pin -------------------------------------------
def has_pin(p):
    lat, lng = p.get("lat"), p.get("lng")
    return (isinstance(lat, (int, float)) and isinstance(lng, (int, float))
            and AREA["min_lat"] < lat < AREA["max_lat"] and AREA["min_lng"] < lng < AREA["max_lng"])


def place_address(address):
    """The city's locator, then the county parcel with that address."""
    try:
        return cr.geocode(address) or incentives.county_address(address)
    except Exception:  # noqa: BLE001 - a lookup that fails is just a miss
        return None


def locate_pinless(projects, geocache, previous_by_id, geocode):
    """Puts a pin on every project that lacks one, in this order:
      1. its address, through the city's locator (cached in the geocache);
      2. the pin it had on the last published map;
      3. otherwise it's left off this build, with a note.
    Returns (projects kept, warnings, whether the geocache changed)."""
    kept, warnings, dirty = [], [], False
    for p in projects:
        if has_pin(p):
            kept.append(p)
            continue
        label = p.get("name") or p.get("id")
        found, new = (incentives._locate(p["address"], geocache, geocode) if p.get("address") else (None, False))
        dirty |= new
        if found and AREA["min_lat"] < found[0] < AREA["max_lat"] and AREA["min_lng"] < found[1] < AREA["max_lng"]:
            p["lat"], p["lng"] = found[0], found[1]
            warnings.append(f"{label}: no pin, so it was placed from its address ({found[2]}).")
            kept.append(p)
            continue
        old = previous_by_id.get(p.get("id")) or {}
        if has_pin(old):
            p["lat"], p["lng"] = old["lat"], old["lng"]
            warnings.append(f"{label}: no pin, and the city's locator couldn't place "
                            f"\"{p.get('address') or 'its address'}\". Kept the pin from the last map; "
                            "pick it on the map in the editor to fix.")
            kept.append(p)
            continue
        warnings.append(f"{label}: no pin and no address the city's locator could place, so it's "
                        "left off the map this build. Pick it on the map in the editor to bring it back.")
    return kept, warnings, dirty


def soft_step(step, fn, args, projects, previous_by_id, warnings):
    """Runs one side step of the build. If it crashes, every project goes back
    to how it was before the step, fields the step would have filled carry
    over from the last build, and a build note says what happened (#79).
    Hand-editable fields (edits.KINDS) never carry over, so an edit that
    removed one stays removed. Returns the step's own warnings, if any."""
    before = copy.deepcopy(projects)
    try:
        out = fn(*args)
    except Exception as error:  # noqa: BLE001 - one step never sinks the build
        traceback.print_exc()
        projects[:] = before
        carried = 0
        for p in projects:
            old = previous_by_id.get(p.get("id")) or {}
            for key, value in old.items():
                if key not in p and key not in edits.KINDS:
                    p[key] = value
                    carried += 1
        warnings.append(f"{step} failed this build ({type(error).__name__}: {error}). "
                        f"Kept the last build's values for {carried} field(s). "
                        "The full error is in the build log on GitHub.")
        return []
    if isinstance(out, list):
        warnings.extend(w for w in out if isinstance(w, str))
        return out
    return []


# A build that loses more than this share of the last build's projects (not
# counting ones hidden on purpose) isn't published (Anthony, Nov. 28, 2026).
MAX_DROP = 0.05
# Roughly Spokane and its edges; a point outside means a lookup went wrong.
AREA = dict(min_lat=47.45, max_lat=47.90, min_lng=-117.75, max_lng=-117.05)


# ---- the publish guard and what left the map ---------------------------------
def publish_check(projects, previous, hidden):
    """The publish gate (#79). Returns why this build must not be published,
    or "" if it's fine. PUBLISH_ANYWAY=1 skips the project-count rule (the
    "Run workflow" button's "accept a drop" box), for a drop that's expected."""
    problems = []
    ids = [p.get("id") for p in projects]
    if len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
        problems.append("some projects have no id or share one")
    for p in projects:
        label = p.get("id") or p.get("name") or "(a project)"
        if not str(p.get("name") or "").strip():
            problems.append(f"{label} has no name")
        if p.get("status") not in STAGE_NAMES:
            problems.append(f"{label} has stage {p.get('status')!r}, not one of the six")
        lat, lng = p.get("lat"), p.get("lng")
        if not (isinstance(lat, (int, float)) and isinstance(lng, (int, float))
                and AREA["min_lat"] < lat < AREA["max_lat"] and AREA["min_lng"] < lng < AREA["max_lng"]):
            problems.append(f"{label} has no usable location ({lat}, {lng})")
    hidden_ids = {h.get("id") for h in hidden}
    expected = len([p for p in previous if p.get("id") not in hidden_ids])
    if expected and len(projects) < expected * (1 - MAX_DROP) and os.environ.get("PUBLISH_ANYWAY") != "1":
        problems.append(f"only {len(projects)} projects, down from {expected} on the last build "
                        f"(more than {MAX_DROP:.0%} fewer). Usually a city service failed. If the drop is "
                        "expected, run the refresh by hand with \"Publish even if projects dropped\" ticked")
    if not problems:
        return ""
    more = f" … and {len(problems) - 8} more" if len(problems) > 8 else ""
    return "The publish check failed: " + "; ".join(problems[:8]) + more + "."


def left_the_map(previous_by_id, projects, hidden, aliases=None):
    """A note for each project the last build showed that this one doesn't.
    aliases: Same as… merges (anchors.contract_aliases), also "now part of"."""
    now = {p["id"] for p in projects}
    holder = {n: p for p in projects for n in p.get("permitNumbers") or []}
    gone, notes = [], []
    for pid, p in sorted(previous_by_id.items()):
        if pid in now or pid in {h["id"] for h in hidden}:
            continue
        into = {holder[n]["id"]: holder[n] for n in p.get("permitNumbers") or [] if n in holder}
        q = anchors.find_alias(projects, aliases[pid]) if pid in (aliases or {}) else None
        if q:
            notes.append(f"Now part of {q.get('name') or q['id']}: {p.get('name') or pid} (\"{pid}\"). Its page redirects.")
            continue
        if p.get("permitNumbers") and len(into) == 1 and all(n in holder for n in p["permitNumbers"]):
            q = next(iter(into.values()))     # merged (issue 201): its page redirects there (pages.py)
            notes.append(f"Now part of {q.get('name') or q['id']}: {p.get('name') or pid} (\"{pid}\"). Its page redirects.")
            continue
        gone.append(p)
    notes += [f"No longer on the map: {p.get('name') or p['id']} (\"{p['id']}\", {p.get('status') or 'no stage'} "
              "on the last build). Nothing to do if that's expected." for p in gone]
    if len(gone) > 3:
        notes.insert(0, f"{len(gone)} projects left the map in this build (from {len(previous_by_id)} to "
                        f"{len(projects)}). Check that a city service didn't fail.")
    return notes


CANDIDATES_PATH = os.path.join("data", "candidates.json")


# ---- files for /admin/: candidates and build notes ---------------------------
def write_candidates(projects, weekly, monthly, curated_permits, hidden, skipped, records=None, exports=None, final_days=None):
    """Housing permits the city's weekly and monthly reports list that aren't on
    the map at all: not in any project, hidden or anchored, and not
    skipped in the editor. candidates.py fills them in from the city's
    records, drops what's out of scope and groups them into projects (issue 124).
    Written to data/candidates.json, with counts in data/candidate-report.json."""
    taken = {n.upper() for p in projects for n in p.get("permitNumbers") or []}
    taken |= {n.upper() for h in hidden for n in h.get("permits") or []}
    taken |= {n.upper() for n in curated_permits}
    # A permit is covered when a project on the map has it, or (from the
    # portal's Related Records, phase 5) has a permit related to it.
    related = {k: [r.upper() for r in v.get("related") or []] for k, v in candidates.load_portal().items()}
    has = lambda permit: permit.upper() in taken or any(t.startswith(permit.upper()) for t in taken)
    covered = lambda permit: has(permit) or any(has(r) for r in related.get(permit.upper(), []))
    rows = []
    for permit, row in weekly.items():
        units = to_int(row.get("units")) or 0
        adu = candidates.ADU.search(f"{row.get('brief_description', '')} {row.get('detailed_description', '')}")
        if (units < 2 and not adu) or covered(permit):
            continue
        rows.append({
            "key": permit.upper(), "source": "weekly permit report", "permits": [permit.upper()],
            "name": tidy_name(row.get("brief_description")) or nice_case(row.get("address", "")),
            "address": nice_case(row.get("address", "")), "units": units or None,
            "estCost": to_int(row.get("valuation")), "date": us_to_iso(row.get("issue_date", "")),
            "status": "Approved", "description": tidy_description(row.get("detailed_description", "")),
            "parcelId": row.get("parcel", ""), "reportUrl": city_report_url(row.get("report_url")),
        })
    newest = {}
    for rows_ in monthly.values():
        for row in rows_:
            key = row["key"].upper()
            if key not in newest or row.get("as_of", "") > newest[key].get("as_of", ""):
                newest[key] = row
    for key, row in newest.items():
        permits = [p.upper() for p in row["permits"].split(";") if p]
        if any(covered(p) for p in permits):
            continue
        approved = str(row.get("approved", "")).lower() == "true"
        rows.append({
            "key": key, "source": f"monthly permit report ({row.get('table', '')}, as of {row.get('as_of', '')})",
            "permits": permits, "name": row.get("title", ""), "_titled": bool(row.get("title")),
            "address": nice_case(cr.clean_address(row.get("address", "")) or row.get("address", "")),
            "units": to_int(row.get("units")), "estCost": to_int(row.get("valuation")),
            "date": row.get("as_of", ""), "asOf": row.get("as_of", ""),
            # The same table -> stage rule the monthly-only projects use.
            "status": next((st for rx, st in MONTHLY_STAGE if rx.search(row.get("table", ""))),
                           "Approved" if approved else "Applied"),
            "description": tidy_description(row.get("description", "")), "parcelId": "", "reportUrl": "",
        })
    # Housing records from Accela exports that nothing on the map covers
    # (accela.py, issue 158). Same checks as the reports' rows below.
    if exports:
        on_map = {candidates.address_key(p.get("address")) for p in projects} - {""}
        rows.extend(accela.rows(exports, covered, on_map))
    # Projects the build couldn't place, and new records whose names don't
    # say if they're housing (review_queue.py, issue 109).
    gone = {h["id"] for h in hidden}      # a contract project you hid as a duplicate (issue 197)
    extra = [item for item in review_queue.ITEMS
             if item["key"] not in skipped and item.get("projectId") not in gone
             and (item["kind"] == "orphan" or not any(covered(p) for p in item["permits"]))]
    # Phase 2: pins and parcels from the city's address locators and the
    # county parcel map, asked once per address, pin or parcel.
    lookup = candidates.Lookup(geocode=lambda a: cr.geocode(a, strict=True), parcel_at=lookup_parcel_at,
                               parcel_pin=lookup_parcel)
    out, report = candidates.finish(rows, records or {}, projects, {s.upper() for s in skipped}, extra, lookup=lookup)
    lookup.save()
    # Phase 3: sure items go on the map from the next build (an anchor and an
    # edit, like /admin/'s Approve); /admin/ lists this week's.
    if candidates.AUTO_PUBLISH:
        done = candidates.publish(out, datetime.now(timezone.utc))
        if done:
            print(f"Published {len(done)} item(s) from the permit list: " + "; ".join(i.get("name") or i["key"] for i in done))
        report["published"] = len(done)
    # Finished homes at a project's address that it doesn't list (finals.py): yours to confirm.
    try:
        listed = {n for item in out for n in item.get("permits") or []}
        same = [m for m in finals.suggest(projects, records or {}, exports or {}, weekly, final_days or {}, skipped, hidden)
                if not listed & set(m["permits"])]
        out, report["partOf"], report["items"] = same + out, report["partOf"] + len(same), report["items"] + len(same)
    except Exception as error:
        print(f"Finished buildings at project addresses: skipped today ({type(error).__name__}: {error}).")
    out = out + candidates.published_rows(out, date.today())
    with open(CANDIDATES_PATH, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=1, ensure_ascii=False)
    candidates.save_report(report)
    return out


def write_build_notes(projects, warnings):
    """The build's "things to look at", sorted by project, for the editor: the
    panel shows a project's own notes and /admin/ shows the rest."""
    by_name = sorted(((p.get("name") or "", p["id"]) for p in projects), key=lambda x: -len(x[0]))
    notes, other = {}, []
    for w in warnings:
        pid = next((i for name, i in by_name if name and w.startswith(f"{name}:")), None)
        if pid is None:
            pid = next((p["id"] for p in projects if f'"{p["id"]}"' in w), None)
        if pid:
            notes.setdefault(pid, []).append(w)
        else:
            other.append(w)
    with open(os.path.join("data", "build-notes.json"), "w", encoding="utf-8") as handle:
        json.dump({"builtAt": datetime.now(timezone.utc).isoformat(), "projects": notes, "other": other},
                  handle, indent=1, ensure_ascii=False)


if __name__ == "__main__":
    # --offline: no outside requests at all, as on a day every city server is
    # down. The build runs from its saved copies. The tests use it (#79).
    if "--offline" in sys.argv[1:]:
        net.OFFLINE = True
        print("Offline build: no outside requests.")
    main()
