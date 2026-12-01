"""
Things the build found but couldn't publish on its own, for the "Housing
permits not on the map" list on /admin/ and the editor's "Start from a permit"
picker (data/candidates.json, written by build.write_candidates). Issue issue 109.

Two kinds:

- "place": a housing project the build couldn't put on the map (no address,
  or the city's and county's lookups didn't find it). Add it and drop the pin.
- "check": a new building or pre-development meeting on the city's permit map
  whose name doesn't say whether it's housing ("Riverside Village", "UDV 1st
  Ave"). The city's page has the full description, one click away.

Each build starts empty; build.py and incentives.py call add().
"""

ITEMS = []


def reset():
    ITEMS.clear()


def add(key, name, *, kind, reason, address="", units=None, status="", permits=(), parcel="",
        date="", url="", description="", cost=None):
    key = (key or name or address).upper()
    if not key or any(i["key"] == key for i in ITEMS):
        return
    ITEMS.append({
        "key": key, "kind": kind, "source": reason, "permits": [p.upper() for p in permits if p],
        "name": name or "", "address": address or "", "units": units, "estCost": cost,
        "date": date or "", "status": status or "", "description": description or "",
        "parcelId": parcel or "", "reportUrl": "", "url": url or "",
    })
