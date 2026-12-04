#!/usr/bin/env python3
"""
Phase 5 of issue 124: which permits on "Housing permits not on the map" are
worth a look on the city's permitting portal (aca.spokanepermits.org).

The portal blocks scripts, so nothing here fetches it. Claude reads the
pages in a browser when asked ("run a portal pass") and records what it
finds in data/portal-notes.json, one entry per permit:

  "B23M0010PDEV": {
    "checked": "2026-12-02",
    "url": "https://aca.spokanepermits.org/CitizenAccess/Cap/CapDetail.aspx?...",
    "address": "123 W Main Ave", "parcel": "35191.0701",
    "jobValue": 3300000, "units": 29, "status": "Issued",
    "description": "the record's full project description",
    "related": ["B2412345BLDC"],      the Related Records tab
    "dead": false,                     withdrawn, expired or void
    "missing": false                   the portal has no such record
  }

Owner names stay out (the file is public). The next build uses the notes:
blanks filled, the address looked up for a pin, and a permit whose related
permit is already on the map leaves the list.

    python3 tools/portal_todo.py           the next 25, most useful first
    python3 tools/portal_todo.py --all
"""
import json
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import candidates  # noqa: E402


def todo(items, portal, today=None):
    """[(item, permit)], one permit per item: the one to look up."""
    cutoff = ((today or date.today()) - timedelta(days=candidates.PORTAL_RECHECK_DAYS)).isoformat()
    out = []
    for item in items:
        if item.get("kind") or (item.get("url") and item.get("lat") and item.get("units")):
            continue
        fresh = [p for p in item["permits"] if (portal.get(p) or {}).get("checked", "") >= cutoff]
        if fresh:
            continue
        # The building permit if there is one; a pre-development meeting otherwise.
        permit = next((p for p in item["permits"] if p.endswith(("BLDC", "BLDR"))), item["permits"][0])
        out.append((item, permit))
    worth = lambda pair: (bool(pair[0].get("address")), bool(pair[0].get("lat")), pair[0].get("confidence") != "hand")
    return sorted(out, key=worth)


def main():
    items = json.load(open(os.path.join("data", "candidates.json"), encoding="utf-8"))
    queue = todo(items, candidates.load_portal())
    if "--all" not in sys.argv:
        queue = queue[:25]
    for item, permit in queue:
        missing = [k for k, have in (("address", item.get("address")), ("pin", item.get("lat")),
                                     ("portal link", item.get("url")), ("homes", item.get("units"))) if not have]
        print(f"{permit:14} {(item.get('name') or '')[:40]:40}  missing: {', '.join(missing)}")
    print(f"\n{len(queue)} to look up.")


if __name__ == "__main__":
    main()
