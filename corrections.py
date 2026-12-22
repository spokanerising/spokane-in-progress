"""The Corrections page (issue 443): what the site got wrong, and when it was fixed.

Two sources, merged into data/corrections.json, newest first:
  - data/corrections-site.json, kept by hand: fixes that touched many projects
    or the way the site counts. Add one when a pull request fixes something
    readers could have seen wrong.
  - your own edits since START that replaced a stage, home count, address or
    map point the site had published. Names, blanks filled in, and "keep my
    number" aren't corrections. An edit waits WAIT_DAYS first, so one you take
    straight back never shows.

Hide on the page (signed in) saves an edit for "correction-<key>".
Standard library only.
"""
import json
import os
from datetime import date, timedelta

import branding
import edits

SITE = os.path.join("data", "corrections-site.json")
OUT = os.path.join("data", "corrections.json")
START = "2026-12-14"     # earlier ones are in corrections-site.json, written by hand
WAIT_DAYS = 2
MOVED = 0.001            # degrees, about a block: less is a nudge


def stage(value):
    label = branding.STAGE_LABEL.get(value, value)
    return label[:1].lower() + label[1:]


def homes(n):
    return f"{n:,} home" + ("" if n == 1 else "s")


def sentence(set_, was):
    """What was wrong, after the project's name; "" when nothing published was."""
    out = []
    if set_.get("status") and was.get("status") and set_["status"] != was["status"]:
        out.append(f"is {stage(set_['status'])}. It was shown as {stage(was['status'])}.")
    if set_.get("units") and was.get("units") and set_["units"] != was["units"]:
        out.append(f"has {homes(set_['units'])}, not {was['units']:,}.")
    if set_.get("address") and was.get("address") and set_["address"] != was["address"]:
        out.append(f"is at {set_['address']}. It was shown at {was['address']}.")
    elif all(isinstance(x.get(k), (int, float)) for x in (set_, was) for k in ("lat", "lng")) \
            and max(abs(set_[k] - was[k]) for k in ("lat", "lng")) >= MOVED:
        out.append("was drawn in the wrong place on the map.")
    return " It ".join(out)


def from_edits(history, projects, hidden=(), today=None):
    last = ((today or date.today()) - timedelta(days=WAIT_DAYS)).isoformat()
    names, out = {p["id"]: p.get("name") for p in projects}, []
    for pid, rows in (history or {}).items():
        for e in rows:
            day, note = e["at"][:10], e.get("note") or ""
            key = f"{e['at'][:19].replace(':', '').replace('-', '')}-{pid}"
            if not (START <= day <= last) or not names.get(pid) or key in hidden or note.startswith("Kept "):
                continue
            text = sentence(e.get("set") or {}, e.get("was") or {})
            if text:
                told = " A reader told us." if note.startswith("From a reader") else " Readers told us." if note.startswith("From readers") else ""
                out.append({"date": day, "key": key, "project": pid, "name": names[pid], "text": text + told})
    return out


def build(history, projects, today=None):
    with open(SITE, encoding="utf-8") as f:
        rows = json.load(f)
    ids = {p["id"] for p in projects}
    rows = [{k: v for k, v in r.items() if k != "project" or v in ids} for r in rows]   # links only to pages that exist
    rows += from_edits(history, projects, edits.hidden_corrections(), today)
    rows.sort(key=lambda r: r["date"], reverse=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1, ensure_ascii=False)
        f.write("\n")
    return []
