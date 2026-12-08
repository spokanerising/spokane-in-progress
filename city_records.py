#!/usr/bin/env python3
"""
The city's own permit records, read fresh every build.

The City of Spokane republishes its Accela permit system nightly as a map
layer ("Permits extracted nightly from Accela"). This module:

  1. pulls every housing-relevant record from it: new commercial buildings,
     changes of use, residential duplex/townhouse/apartment permits, recent
     pre-development meetings, and every other permit on the same parcels;
  2. keeps them in data/city-records.json, so a record survives after it ages
     out of the city's rolling three-year window, and so a build still works
     on a day the city's server is down;
  3. groups records into projects and works out each project's stage, units,
     address, location and permit links.

build.py calls it. Standard library only, like build.py.
"""

import json
import os
import re
import urllib.parse
import urllib.request

import net
from datetime import date, datetime, timedelta, timezone

SERVICE = (
    "https://services.spokanegis.org/arcgis/rest/services"
    "/Permit/Permit_WM_Dynamic2/MapServer/0/query"
)
CACHE_PATH = os.path.join("data", "city-records.json")
HISTORY_PATH = os.path.join("data", "project-history.json")

FIELDS = (
    "SpokanePermitID,AccelaPermitID1,AccelaPermitID2,AccelaPermitID3,PermitModule,"
    "PermitTypeAlias,Status,OpenDate,ParcelNumber,FullAddress,DetailShortNotes,NeighborhoodText"
)
ACA = (
    "https://aca.spokanepermits.org/CitizenAccess/Cap/CapDetail.aspx"
    "?Module={module}&TabName={module}&capID1={id1}&capID2={id2}&capID3={id3}"
    "&agencyCode=SPOKANE&IsToShowInspection="
)
# A permit the city's map doesn't carry (from a downloaded portal export, a
# weekly or monthly report, or typed by hand) has no record ids, and the portal
# has no link that opens a record by its number alone (its search takes no
# address-bar query; tested Dec. 8, 2026). Such a number links to the portal's
# record search for its module, where a reader types the number.
ACA_HOME = "https://aca.spokanepermits.org/CitizenAccess/"
ACA_SEARCH = ACA_HOME + "Cap/CapHome.aspx?module={module}&TabName={module}"
SEARCH_MODULES = {"B": "Building", "P": "Engineering", "Z": "Planning"}


def permit_url(number, known=""):
    """The link for a permit number: the record's own page when known, else
    the portal's record search. Every permit number on the site links."""
    if known:
        return known
    number = str(number or "").strip().upper()
    if not number:
        return ""
    module = "Building" if number.startswith("PROJ-") else SEARCH_MODULES.get(number[:1])
    return ACA_SEARCH.format(module=module) if module else ACA_HOME


def is_record_url(url):
    """True when a permit link opens the record itself, not a search."""
    return "CapDetail.aspx" in (url or "")

STAGES = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete"]
PREDEV_MONTHS = 36          # a pre-development meeting with nothing since drops off after this (Dec. 4, 2026)

# ---------------------------------------------------------------------------
# What a record is
# ---------------------------------------------------------------------------

# A number before "plex", so "complex" and "Cineplex" don't count.
PLEXWORD = (r"(?:\b\d{1,2}|\bdu|\btri|\bquad|\btwo|\bthree|\bfour|\bfive|\bsix|\bseven|\beight|\bnine|\bten"
            r"|\beleven|\btwelve)[- ]?plex(?:es)?\b")
HOUSING_WORDS = re.compile(
    r"apart|multi[- ]?family|multifamily|\bmf\b|town ?h|row ?house|" + PLEXWORD + r"|stacked flat"
    r"|\bunits?\b|\blofts?\b|\bflats\b|cottage|housing"
    r"|senior living|residences|dwelling|condo|haven|gardens|unit[- ]lot"
    r"|\b(?:two|three|four|five|six|seven|eight|[2-9]|\d{2,})[- ](?:new[- ])?homes?\b|assisted living|retirement communit",
    re.I,
)
NOT_HOUSING = re.compile(
    r"garage|carport|storage|restroom|shed\b|deck|clubhouse|club house|commons|leasing|office"
    r"|\bshop\b|dugout|canopy|\bsign\b|pool|gazebo|hangar|warehouse|refrigerat|fuel|playground"
    r"|retaining wall|podium permit|parking|legacy co|tenant improvement|\bti\b|school|church"
    r"|community (bldg|building|center)|maintenance|trash|enclosure|fence|pump ?house|coffee",
    re.I,
)
RESIDENTIAL_NEW = re.compile(
    r"new duplex|new townhouse|townhome|town home|apartment|house attached|zero lot|multi[- ]?family"
    r"|attached adu|" + PLEXWORD + r"|\d+[- ]units?\b|(?:two|three|four|five|six|seven|eight)[- ]units?\b"
    r"|row ?house|cottage housing|stacked (?:duplex|flat)",
    re.I,
)
RESIDENTIAL_NOT = re.compile(r"addition|alteration|deck|garage|carport|accessory|awning|ramp|conversion of attached", re.I)
REUSE = re.compile(r"\b\d+\s+(new\s+)?(residential\s+|dwelling\s+)?units\b|apartment conversion|convert\w*\s.*(apartment|residential|units)|adaptive reuse", re.I)

ELEC_NEW = re.compile(r"^electrical e?permit-new", re.I)
ELEC_HOMES = re.compile(
    r"apart|multi[- ]?family|" + PLEXWORD + r"|\b\d+[- ]units?\b|townhomes|townhouses"
    r"|town homes|row ?houses|cottages|condos",
    re.I,
)
ELEC_NOT = re.compile(r"\badu\b|pump|pool|garage|shed|\bev\b|charger|\btemp|feeder|sub ?panel|circuit|club ?house"
                      r"|community|leasing|carport|sign\b|parking|lighting|retrofit", re.I)

TRADE_TYPES = re.compile(r"electrical|plumbing|mechanical|limited energy", re.I)
# A water meter permit is filed during construction (a median of about six
# months after the building permit, in the city's records as of Nov. 2026).
METER_TYPES = re.compile(r"^water meter", re.I)

DEAD = re.compile(r"withdrawn|expired|void|cancel|denied|revoked|closed - |abandon", re.I)
FINAL = re.compile(r"^(co final|final|final inspection done|finaled|completed|closed)$", re.I)
ISSUED = re.compile(r"issued", re.I)
APPROVED = re.compile(r"plan review approved|ready to issue|approved", re.I)


def kind_of(record):
    """building | predev | trade | other"""
    t = record["type"]
    notes = record["notes"]
    if t in ("Commercial Building New", "Commercial Change of Use"):
        return "building"
    if t == "Residential Building Permit":
        if RESIDENTIAL_NEW.search(notes) and not RESIDENTIAL_NOT.search(notes):
            return "building"
        return "other"
    if t == "Commercial Building Remodel" and REUSE.search(notes):
        return "building"
    if t == "Pre-Development Conference":
        return "predev"
    if ELEC_NEW.search(t) and ELEC_HOMES.search(notes) and not ELEC_NOT.search(notes):
        return "building"            # record["proxy"] is set by fetch/annotate: see is_proxy()
    if TRADE_TYPES.search(t):
        return "trade"
    return "other"


def is_proxy(record):
    """An electrical permit for a new building, standing in for a building
    permit the city's permit map doesn't have (Frequency Apartments' 156 homes
    show up only this way, Nov. 2026)."""
    return bool(ELEC_NEW.search(record.get("type", ""))) and record.get("kind") == "building"


LEGALIZE = re.compile(r"legacy co|legaliz|retro", re.I)
# Homes named outright, which a deck, TI or office in the same description
# doesn't cancel (Glen Dow: "Third floor- convert into residential units", issue 194).
# Not garages: "6 unit garage" stays out.
HOMES_INSIDE = re.compile(r"(?<!garage )\b(?:residential|dwelling|apartment) units\b|\bconvert\w*\b[^.;]{0,40}\b(?:apartments|residential units|dwelling units)\b", re.I)


def is_housing(record, weekly_units=None):
    """A building or pre-development record that is about new homes."""
    notes = record["notes"]
    if LEGALIZE.search(notes):
        return False                 # papering over units that already exist
    if weekly_units is not None and weekly_units >= 2:
        return True                  # the city's own unit count says so
    if weekly_units is not None and weekly_units <= 0:
        return False
    if NOT_HOUSING.search(notes) and not HOMES_INSIDE.search(notes):
        return False
    if record["type"] == "Residential Building Permit":
        return True
    return bool(HOUSING_WORDS.search(notes))


NUMBER_WORDS = {"a pair of": 2, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
# "sixplex", "six-plex", "six plex", "6-plex", "6plex", "quadplex", "triplex"...
PLEX_SIZES = tuple((w + sep + "plex", n) for w, n in
                   [("twelve", 12), ("eleven", 11), ("ten", 10), ("nine", 9), ("eight", 8), ("seven", 7),
                    ("six", 6), ("five", 5), ("four", 4), ("quad", 4), ("three", 3)]
                   for sep in ("", "-", " ")) + (("triplex", 3), ("duplex", 2))
PLEX = r"(?:\d{1,2}[- ]?plex|" + "|".join(re.escape(w) for w, _ in PLEX_SIZES) + r")(?:es)?"
# "six-unit apartment", "6 unit", "24-units", "twelve dwelling units"
UNIT_COUNT = re.compile(r"\b(?P<count>\d{1,4}|" + "|".join(w for w in NUMBER_WORDS if " " not in w)
                        + r")(?:\s*\(\d{1,4}\))?,?[- ](?:new[- ]|[a-z]+-stor(?:y|ies)[- ]|(?:dwelling|residential|apartment"
                        r"|housing|townhome|townhouse|multi-?family|condo(?:minium)?)[- ])*units?\b", re.I)
# "building with six apartments", "8 apartments", "four townhomes", "3 dwellings"
HOME_COUNT = re.compile(r"\b(?P<count>\d{1,3}|" + "|".join(w for w in NUMBER_WORDS if " " not in w)
                        + r")\s+(?:new\s+|attached\s+)*(?:apartments|apartment homes|dwellings|townhomes|townhouses"
                        r"|town homes|row ?houses|condos|condominiums|cottages)\b", re.I)
COUNT = r"(?:\(\d{1,2}\)|\b\d{1,2}\b|\b(?:" + "|".join(NUMBER_WORDS) + r")\b)"
# "two sixplexes", "(2) 6-plex buildings", "3 new duplexes"
COUNTED_PLEX = re.compile(r"(?P<count>" + COUNT + r")\s+(?:new\s+|attached\s+)*(?P<plex>" + PLEX + r")", re.I)
# "on each of 3 lots", "on two lots", "one per lot on 4 lots"
LOT_COUNT = re.compile(r"\b(?:on|across)\s+(?:each\s+of\s+)?(?:the\s+)?(?P<count>" + COUNT + r")\s+(?:separate\s+)?(?:lots|parcels)\b", re.I)
EACH_LOT = re.compile(r"\b(?:each|per|every)\s+(?:lot|parcel)\b|\bon\s+each\b", re.I)
NOT_A_COUNT = re.compile(r"(?:lot|bldg\.?|building|phase|unit|no\.?|#|tract|parcel)\s*$", re.I)


def _number(text):
    text = text.strip("() ").lower()
    return int(text) if text.isdigit() else NUMBER_WORDS.get(text)


def _plex_size(text):
    low = text.lower()
    match = re.match(r"(\d{1,2})[- ]?plex", low)
    if match:
        return int(match.group(1))
    for word, n in sorted(PLEX_SIZES, key=lambda wn: -len(wn[0])):
        if low.startswith(word):
            return n
    return None


def units_from_notes(record):
    """Homes a permit's short description adds, or None when it doesn't say.

    Counts multiply: "two sixplexes" is 12, "a fourplex on each of 3 lots" is
    12. When the wording says there are several buildings but not how many
    ("one sixplex on each lot", or a pre-development meeting for "Sixplexes"),
    the count is unknown rather than guessed low. A building permit named for
    a plural project ("10th Ave. Fourplexes") is one building, as each of
    those buildings gets its own permit.
    """
    notes = record["notes"]
    if NOT_HOUSING.search(notes):
        return None
    match = re.search(r"(\d+)[- ]?unit", notes, re.I) or UNIT_COUNT.search(notes)
    if match:
        n = _number(match.group(1))
        if n and n < 1000:
            return n
    match = HOME_COUNT.search(notes)
    if match and not NOT_A_COUNT.search(notes[:match.start()]):
        n = _number(match.group("count"))
        if n and n >= 2:
            return n

    for found in COUNTED_PLEX.finditer(notes):
        if NOT_A_COUNT.search(notes[:found.start()]):
            continue                 # "Lot 3 duplex", "Bldg 2 fourplex", "#2 duplex"
        count, size = _number(found.group("count")), _plex_size(found.group("plex"))
        if count and size:
            return count * size

    size = None
    match = re.search(r"\b(\d{1,2})[- ]?plex", notes, re.I)
    if match:
        size = int(match.group(1))
    else:
        for word, n in sorted(PLEX_SIZES, key=lambda wn: -len(wn[0])):
            if word in notes.lower():
                size = n
                break
    if size:
        lots = LOT_COUNT.search(notes)
        if lots and _number(lots.group("count")):
            return size * _number(lots.group("count"))
        if EACH_LOT.search(notes):
            return None              # several buildings, number not given
        plural = re.search(r"plexes\b", notes, re.I)
        if plural and record.get("type") == "Pre-Development Conference":
            return None              # a meeting about several buildings
        return size
    if re.search(r"attached adu", notes, re.I):
        return 2
    if re.search(r"house attached|zero lot|new townhouse", notes, re.I):
        return 1
    return None


def stage_of(status):
    if DEAD.search(status):
        return None
    if FINAL.match(status.strip()):
        return "Complete"
    if ISSUED.search(status):
        return "Approved"
    if APPROVED.search(status):
        return "Approved"
    return "Applied"


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def _post(where, offset=0):
    body = urllib.parse.urlencode({
        "where": where, "outFields": FIELDS, "returnGeometry": "true", "outSR": "4326",
        "orderByFields": "OBJECTID", "resultOffset": str(offset),
        "resultRecordCount": "2000", "f": "json",
    }).encode()
    request = urllib.request.Request(
        SERVICE, data=body,
        headers={"User-Agent": "spokane-in-progress (projects.spokanerising.com)",
                 "Content-Type": "application/x-www-form-urlencoded"},
    )
    with net.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("error"):
        raise RuntimeError(payload["error"].get("message", "permit layer error"))
    return payload.get("features") or []


def query(where):
    features, offset = [], 0
    while True:
        page = _post(where, offset)
        features.extend(page)
        if len(page) < 2000:
            return [normalise(f) for f in features]
        offset += 2000


def normalise(feature):
    a = feature.get("attributes") or {}
    g = feature.get("geometry") or {}
    opened = ""
    if a.get("OpenDate"):
        opened = datetime.fromtimestamp(a["OpenDate"] / 1000, tz=timezone.utc).date().isoformat()
    module = a.get("PermitModule") or "Building"
    aca = ""
    if a.get("AccelaPermitID1") and a.get("AccelaPermitID2") and a.get("AccelaPermitID3"):
        aca = ACA.format(module=module, id1=a["AccelaPermitID1"], id2=a["AccelaPermitID2"],
                         id3=a["AccelaPermitID3"])
    return {
        "id": (a.get("SpokanePermitID") or "").strip().upper(),
        "type": a.get("PermitTypeAlias") or "",
        "status": (a.get("Status") or "").strip(),
        "opened": opened,
        "parcel": (a.get("ParcelNumber") or "").strip(),
        "address": " ".join((a.get("FullAddress") or "").split()),
        "notes": " ".join((a.get("DetailShortNotes") or "").split()),
        "neighborhood": (a.get("NeighborhoodText") or "").strip(),
        "lat": g.get("y") if g.get("y") else None,
        "lng": g.get("x") if g.get("x") else None,
        "aca": aca,
    }


def _quoted(values):
    return ",".join("'%s'" % v.replace("'", "''") for v in values)


def fetch(sheet_permits, sheet_parcels, weekly_permits, monthly_ids=()):
    """Pull today's records and merge them into the cache. Returns
    (records by id, list of warnings). On failure, the cache alone."""
    cache = load_json(CACHE_PATH, {"records": {}})
    records = cache.get("records", {})
    warnings = []
    try:
        since = (date.today() - timedelta(days=PREDEV_MONTHS * 31)).isoformat()
        found = []
        found += query("PermitTypeAlias IN ('Commercial Building New','Commercial Change of Use')")
        found += query(
            "PermitTypeAlias='Residential Building Permit' AND ("
            + " OR ".join(f"UPPER(DetailShortNotes) LIKE '%{w}%'" for w in
                          ["DUPLEX", "TOWNHO", "APARTMENT", "HOUSE ATTACHED", "ZERO LOT",
                           "ATTACHED ADU", "PLEX", "TOWN HOME", "UNIT", "MULTI", "ROW HOUSE",
                           "ROWHOUSE", "COTTAGE", "STACKED", "DWELLINGS"])
            + ")"
        )
        found += query(
            "PermitTypeAlias='Commercial Building Remodel' AND ("
            "UPPER(DetailShortNotes) LIKE '%UNITS%' OR UPPER(DetailShortNotes) LIKE '%APARTMENT%' "
            "OR UPPER(DetailShortNotes) LIKE '%CONVER%' OR UPPER(DetailShortNotes) LIKE '%DWELLING%' "
            "OR UPPER(DetailShortNotes) LIKE '%RESIDENTIAL%' OR UPPER(DetailShortNotes) LIKE '%PLEX%')"
        )
        # Electrical permits for new buildings that name the homes: the
        # building permit itself is sometimes missing from the map (issue 109).
        found += query(
            "PermitTypeAlias LIKE 'Electrical ePermit-New%' AND ("
            + " OR ".join(f"UPPER(DetailShortNotes) LIKE '%{w}%'" for w in
                          ["APART", "MULTI", "PLEX", "DUPLEX", "UNIT", "TOWNHOMES", "TOWNHOUSES",
                           "TOWN HOMES", "ROW HOUSES", "ROWHOUSES", "COTTAGES", "CONDOS"])
            + ")"
        )
        found += query(f"PermitTypeAlias='Pre-Development Conference' AND OpenDate > DATE '{since}'")
        # New houses and ADUs (issue 123): the Houses and ADUs layers, short
        # plats and House + ADU projects (houses.py). The layer starts in 2023.
        found += query(
            "PermitTypeAlias='Residential Building Permit' AND OpenDate > DATE '2022-01-01' AND ("
            + " OR ".join(f"UPPER(DetailShortNotes) LIKE '%{w}%'" for w in
                          ["SFR", "ONE FAMILY", "SINGLE FAMILY", "ADU", "ACCESSORY DWELL",
                           "NEW HOUSE", "NEW HOME", "NEW RESIDENCE"])
            + ")"
        )
        # Permits the monthly report names, however old: full IDs (PDEVs)
        # directly, 8-character stems by prefix.
        stems = sorted({m for m in monthly_ids if len(m) == 8})
        full = {m for m in monthly_ids if len(m) > 8}
        for i in range(0, len(stems), 40):
            found += query(" OR ".join(f"SpokanePermitID LIKE '{s_}%'" for s_ in stems[i:i + 40]))
        ids = sorted(set(sheet_permits) | set(weekly_permits) | full)
        for i in range(0, len(ids), 150):
            found += query(f"SpokanePermitID IN ({_quoted(ids[i:i + 150])})")

        # Everything else on the same parcels: trade permits (a sign that
        # building has started), SEPA, boundary adjustments, grading.
        parcels = set(sheet_parcels)
        for r in found:
            if r["parcel"] and kind_of(r) in ("building", "predev") or r["id"] in set(sheet_permits):
                parcels.add(r["parcel"])
        parcels.discard("")
        parcels = sorted(parcels)
        for i in range(0, len(parcels), 150):
            found += query(f"ParcelNumber IN ({_quoted(parcels[i:i + 150])})")

        for r in found:
            if r["id"]:
                records[r["id"]] = r
        cache = {"fetchedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "records": records}
        save_json(CACHE_PATH, cache)
        print(f"Read {len(found)} records from the city's permit map; {len(records)} on file.")
    except Exception as error:
        warnings.append(
            f"The city's permit map didn't answer ({error}). Used the copy from "
            f"{cache.get('fetchedAt', 'the last good build')}; stages may be a day behind."
        )
    return records, warnings


LOCATORS = [
    "https://services.spokanegis.org/arcgis/rest/services/Locator/AddressPoint/GeocodeServer/findAddressCandidates",
    "https://services.spokanegis.org/arcgis/rest/services/Locator/CompositeAddress/GeocodeServer/findAddressCandidates",
]


def geocode(address, strict=False):
    """(lat, lng, matched address) from the city's own address locators, or
    None. Only an exact house number and direction with a strong score is
    accepted: a near miss can land on the wrong side of town. With strict,
    raises when no locator answered at all, so "the city is down" isn't
    mistaken for "no such address"."""
    match = re.match(r"^\s*(\d+)(?:-\d+)?\s+([NSEW])\b", address or "", re.I)
    if not match:
        return None
    number, direction = match.group(1), match.group(2).upper()
    clean = re.sub(r"^(\d+)-\d+", r"\1", address.strip())
    answered = False
    for url in LOCATORS:
        query_ = urllib.parse.urlencode({"SingleLine": clean, "outSR": "4326", "maxLocations": "3", "f": "json"})
        try:
            request = urllib.request.Request(url + "?" + query_, headers={
                "User-Agent": "spokane-in-progress (projects.spokanerising.com)"})
            with net.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception:
            continue
        answered = True
        for c in payload.get("candidates") or []:
            got = re.match(r"^\s*(\d+)\s+([NSEW])\b", c.get("address", ""), re.I)
            if c.get("score", 0) >= 97 and got and got.group(1) == number and got.group(2).upper() == direction:
                return c["location"]["y"], c["location"]["x"], c["address"]
    if strict and not answered:
        raise RuntimeError("the city's address locators didn't answer")
    return None


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    """One record per line, so a day's changes read as a short diff."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        if isinstance(data.get("records"), dict):
            handle.write('{"fetchedAt": %s, "records": {\n' % json.dumps(data.get("fetchedAt", "")))
            items = sorted(data["records"].items())
            for i, (key, value) in enumerate(items):
                handle.write("%s: %s%s\n" % (json.dumps(key), json.dumps(value, sort_keys=True),
                                              "," if i < len(items) - 1 else ""))
            handle.write("}}\n")
        else:
            json.dump(data, handle, indent=1, sort_keys=True)


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------

def nice_case(text):
    text = text or ""
    if text.upper() != text:
        return text
    text = text.title()
    text = re.sub(r"(\d)(St|Nd|Rd|Th)\b", lambda m: m.group(1) + m.group(2).lower(), text)
    return re.sub(r"\b(Ne|Nw|Se|Sw|Mf|Adu|Sfr|Llc|Ii|Iii)\b", lambda m: m.group(1).upper(), text)


def clean_address(text):
    """The street address, or "" when the field holds a note instead."""
    text = re.split(r"\s*(?:\*\*|new address|changing|address added|parcel created|as the result"
                    r"|as a result|\bper [a-z]?\d|\bz\d{2}-|\blot \d|;|\(|\r|\n)", text or "", flags=re.I)[0].strip(" .,")
    if not re.match(r"^\d+[A-Z]?\s+[A-Za-z]", text):
        return ""
    return nice_case(text)


GENERIC = re.compile(
    r"^(ot-fire-\d+\s*-?\s*)?(new\s+)?(duplex|townhouse|townhome|zero lot|residential|sfr|multi-?family)\b", re.I
)


PROXY_NOT_A_NAME = re.compile(r"^(new|wire|wiring|building|bldg|\d|temp)|\bunits?\b|service|electrical|\bwire\b"
                              r"|panel|apartment building|multi[- ]?family (?:apartment|dwelling)|^(?:\d+[- ]?plex|duplex|triplex"
                              r"|fourplex|townho\w+|town homes?)$", re.I)


def name_stem(notes):
    text = re.sub(r"^\s*OT-FIRE-\d+\s*-?\s*", "", notes or "")
    text = re.sub(r"^\s*\*\*\s*to finish[^*]*\*\*\s*", "", text, flags=re.I)
    text = re.sub(r"\*\*.*$", "", text)
    text = re.sub(r"\s+(new\s+)?to (replace|finish)\b.*$", "", text, flags=re.I)
    text = re.sub(r"\s*[-,(]?\s*(Bldg\.?|Building|Phase)\s*[\w&]+.*$", "", text, flags=re.I)
    text = re.sub(r"\s*-\s*(Owner ?/?Builder|Contractor|New \d+ Unit.*)$", "", text, flags=re.I)
    return text.strip(" -")


def builder_of(notes):
    match = re.search(r"-\s*([A-Z][A-Z0-9 &./]{3,})$", notes or "")
    if not match or re.match(r"OWNER|CONTRACTOR|BUILDING|BLDG", match.group(1).strip()):
        return ""
    return match.group(1).strip()


def street_of(address):
    return re.sub(r"^\d+\s+", "", (address or "").upper()).strip()


def group_records(records):
    """Group building and pre-development records into projects: by shared
    parcel, by shared specific name, by shared plat, by the same row of the
    city's monthly report, by the same anchor (anchors.py: permits listed
    together are one project), by a merge, or (for generic townhouse and
    duplex permits) by same street and same builder. A permit split off
    (anchors.py, issue 201) is grouped by nothing but its own anchor.

    Links chain: if A shares a parcel with B, and B a name with C, all three
    are one project. (Until Nov. 2026 a permit joined only the first group it
    matched, so one development could be split in two and both halves get the
    monthly report's name and unit count, #79.)"""
    ordered = sorted(records, key=lambda r: (r["opened"], r["id"]))
    parent = list(range(len(ordered)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    keys = []
    first_with = {}
    for i, r in enumerate(ordered):
        stem = name_stem(r["notes"]).lower()
        specific = (stem and not GENERIC.match(stem) and len(stem) > 3
                    and not (is_proxy(r) and PROXY_NOT_A_NAME.search(stem)))   # "wire new fourplex" isn't a name
        loose = "" if specific else (street_of(r["address"]) + "|" + builder_of(r["notes"])
                                     if builder_of(r["notes"]) else "")
        plat = r.get("plat") or ""       # inside a townhome or unit-lot plat (plats.py)
        mine = {"parcel": r["parcel"], "stem": stem if specific else "", "loose": loose, "plat": plat,
                "monthly": r.get("monthly_key") or "", "anchor": r.get("anchor_key") or "",
                "join": r.get("join_key") or ""}             # Merge (anchors.py, issue 201)
        if r.get("separate"):                                 # Split off: nothing but its own anchor
            mine = {k: (v if k in ("anchor", "join") else "") for k, v in mine.items()}
        keys.append(mine)
        for kind, value in mine.items():
            if not value:
                continue
            j = first_with.setdefault((kind, value), i)
            if j != i:
                parent[find(i)] = find(j)

    groups, by_root = [], {}
    for i, r in enumerate(ordered):
        root = find(i)
        if root not in by_root:
            by_root[root] = {"records": [], "parcels": set(), "stems": set(), "loose": set(), "plats": set()}
            groups.append(by_root[root])
        g = by_root[root]
        g["records"].append(r)
        k = keys[i]
        if k["parcel"]:
            g["parcels"].add(k["parcel"])
        if k["stem"]:
            g["stems"].add(k["stem"])
        if k["loose"]:
            g["loose"].add(k["loose"])
        if k["plat"]:
            g["plats"].add(k["plat"])
    return groups


def assess(group_records_, siblings, weekly):
    """Stage, units, cost and evidence for one project's records.

    group_records_: its building and pre-development records.
    siblings: every other record on its parcels (trades, SEPA, grading...).
    weekly: permit -> row from data/permit-units.csv.
    """
    buildings = [r for r in group_records_ if r["kind"] == "building" and r["housing"]]
    # Electrical permits stand in for building permits only when the map has
    # no building permit for the project at all (issue 109).
    proxies = [r for r in buildings if is_proxy(r)]
    stand_ins = []                   # proxies demoted to trade evidence
    if len(proxies) < len(buildings):
        stand_ins = proxies
        buildings = [r for r in buildings if not is_proxy(r)]
        proxies = []
    predevs = [r for r in group_records_ if r["kind"] == "predev"]
    live = [r for r in buildings if stage_of(r["status"]) is not None]

    evidence = []
    if proxies and live:
        stages = [stage_of(r["status"]) for r in live]
        if all(s == "Complete" for s in stages):
            stage = "Complete"
            evidence.append("every new-building electrical permit is finaled (the building permit isn't on the city's map)")
        else:
            stage = "Under Construction"
            evidence.append("electrical permit for the new building issued (the building permit isn't on the city's map)")
    elif live:
        stages = [stage_of(r["status"]) for r in live]
        if all(s == "Complete" for s in stages):
            stage = "Complete"
            evidence.append("every building permit is finaled")
        elif any(s in ("Complete", "Approved") for s in stages):
            first_open = min(r["opened"] for r in live)
            trades = [t for t in list(siblings) + stand_ins if (t["kind"] == "trade" or is_proxy(t))
                      and t["opened"] >= first_open
                      and (ISSUED.search(t["status"]) or FINAL.match(t["status"]))]
            meters = [t for t in siblings if METER_TYPES.search(t["type"]) and t["opened"] >= first_open
                      and not DEAD.search(t["status"])]
            if any(s == "Complete" for s in stages):
                stage = "Under Construction"
                evidence.append(f"{stages.count('Complete')} of {len(stages)} buildings finaled")
            elif trades:
                stage = "Under Construction"
                evidence.append(f"{len(trades)} trade permit(s) issued since the building permit")
            elif meters:
                stage = "Under Construction"
                evidence.append("water meter permit filed since the building permit")
            elif any(ISSUED.search(r["status"]) for r in live):
                stage = "Approved"
                evidence.append("building permit issued")
            else:
                stage = "Approved"
                evidence.append("plan review approved")
        else:
            stage = "Applied"
            evidence.append("in plan review")
    elif buildings:
        # Every building permit withdrawn or expired (issue 194): stalled,
        # unless a pre-development meeting since says it's being explored again.
        newest_predev = max((r["opened"] or "" for r in predevs), default="")
        if newest_predev and newest_predev > max(r["opened"] or "" for r in buildings):
            stage = "Pre-Application"
            evidence.append("pre-development meeting held since the building permits expired")
        else:
            stage = "Stalled"
            evidence.append("building permits withdrawn or expired")
    elif predevs:
        stage = "Pre-Application"
        evidence.append("pre-development meeting held")
    else:
        stage = None

    units, unit_sources = 0, set()
    for r in live or buildings:
        row = weekly.get(r["id"])
        n = None
        if row and str(row.get("units", "")).lstrip("-").isdigit():
            n = max(int(row["units"]), 0)
            unit_sources.add("permit description" if row.get("units_from") == "description" else "city weekly permit report")
        else:
            n = units_from_notes(r)
            if n is None and r.get("fullNotes"):       # the whole description, from an Accela export (issue 158)
                n = units_from_notes({"notes": r["fullNotes"], "type": r["type"]})
            if n is not None:
                unit_sources.add("electrical permit description" if is_proxy(r) else "permit description")
        if n is None:
            units = None
            break
        units += n
    if not (live or buildings):
        units = None
        for r in predevs:
            n = units_from_notes(r) or (units_from_notes({"notes": r["fullNotes"], "type": r["type"]})
                                        if r.get("fullNotes") else None)
            if n:
                units, unit_sources = n, {"permit description"}

    cost = 0
    for r in live or buildings:
        row = weekly.get(r["id"])
        if row and str(row.get("valuation", "")).isdigit():
            cost += int(row["valuation"])
    return stage, units or None, sorted(unit_sources), cost or None, evidence


def units_rank(group_records_, unit_sources):
    """Where assess()'s homes number sits on the trust ladder (trust.py,
    issue 186): an electrician's description is fallback only, a pre-dev's is
    rank 1, building permits are rank 5 once every live one is issued or
    approved, else rank 4 (in plan review)."""
    if not unit_sources:
        return -1
    if all("electrical" in s for s in unit_sources):
        return 0
    buildings = [r for r in group_records_ if r["kind"] == "building" and r["housing"] and not is_proxy(r)
                 and stage_of(r["status"]) is not None]
    if not buildings:
        return 1
    return 5 if all(stage_of(r["status"]) in ("Approved", "Complete") for r in buildings) else 4


def permit_list(records):
    order = {"building": 0, "predev": 1, "other": 2, "trade": 3}
    shown = sorted(records, key=lambda r: (order.get("trade" if is_proxy(r) else r["kind"], 2), r["opened"]))
    return [
        {"id": r["id"], "type": r["type"], "status": r["status"], "opened": r["opened"], "url": r["aca"]}
        for r in shown
    ]


def neighborhood_of(records):
    for r in records:
        if r["neighborhood"]:
            return re.sub(r"\s+Neighborhood$", "", r["neighborhood"]).replace("/", "-")
    return ""


def name_for(records, units, address):
    for r in records:
        if r["kind"] in ("building", "predev") and r.get("housing", True):
            stem = name_stem(r["notes"])
            if is_proxy(r) and PROXY_NOT_A_NAME.search(stem):
                continue             # "NEW 156 UNIT APARTMENT BUILDING" is a description
            if stem and not GENERIC.match(stem) and len(stem) > 3:
                return nice_case(stem)
    kinds = " ".join(r["notes"].lower() for r in records)
    kind = (("House + ADU" if (units or 0) >= 2 else "ADU") if "adu" in kinds else
            "Duplex" if units == 2 and "duplex" in kinds else
            "Duplexes" if "duplex" in kinds else
            "Townhomes" if re.search(r"town|attached|zero lot", kinds) else "Multifamily")
    if address:
        return f"{address} {kind}"
    hood = neighborhood_of(records)
    return f"{kind} in {hood}" if hood else kind


def today_iso():
    return date.today().isoformat()
