"""Homes enabled by zoning reform (issue 295).

Every project first filed with the city on or after Aug. 1, 2022 (the
Building Opportunity and Choices for All pilot) is tested against the
residential zoning rules as they stood in July 2022, from
data/old-zoning-rules.json. A project that breaks any of them could not
have been built by right under the old code, so its homes are "enabled by
zoning reform".

Each tested project gets:

  reformEnabled  True or False. Absent when the project has no filing date
                 or was filed before the pilot.
  reformRules    the old rules it breaks, in the file's order ("type",
                 "height", "density"); [] when none.

Your call wins: an edit of "Enabled by zoning reform" (yes/no) sets
reformSet, and the project follows it, with no rules listed when you said
yes by hand and the tests found none.

The old zone is today's zone renamed (R1 was RSF, R2 was RTF). Only those
residential zones are tested; parking is not (Anthony, Dec. 10, 2026).
Standard library only.
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "data", "old-zoning-rules.json")

ADU = {"House + ADU", "ADU"}   # ADUs never counted toward density


def load(path=PATH):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def first_filed(project):
    dates = [p.get("opened") for p in project.get("permits") or [] if p.get("opened")]
    return min(dates) if dates else ""


def broken(project, rules):
    """The old rules this project breaks, in the file's order."""
    old = rules["oldZone"].get(project.get("zoneBase") or "")
    if not old:
        return []
    kind = project.get("buildingType") or ""
    units = project.get("units") if isinstance(project.get("units"), int) else 0
    out = []
    attached = rules["maxAttached"].get(old)
    if kind in rules["bannedTypes"].get(old, []) or (kind == "Townhomes" and attached and units > attached):
        out.append("type")
    stories = project.get("stories")
    if old in rules["heightFt"] and isinstance(stories, (int, float)) and stories >= rules["storiesOver35Ft"]:
        out.append("height")
    acres = project.get("acres")
    per = rules["sqftPerHome"].get(old)
    if per and kind not in ADU and isinstance(acres, (int, float)) and acres > 0 and units:
        # Fractions round down (17C.110.205), but every lot gets at least one home.
        allowed = max(1, math.floor(acres * 43560 / per))
        if units > allowed:
            out.append("density")
    order = list(rules["rules"])
    return sorted(out, key=order.index)


def assign(projects, rules=None):
    rules = rules or load()
    for p in projects:
        for key in ("reformEnabled", "reformRules"):
            p.pop(key, None)
        hand = p.get("reformSet")
        filed = first_filed(p)
        if hand not in ("yes", "no") and (not filed or filed < rules["since"]):
            continue
        found = broken(p, rules)
        p["reformEnabled"] = hand == "yes" if hand in ("yes", "no") else bool(found)
        p["reformRules"] = found if p["reformEnabled"] else []
    return []


def summary(projects, stages=("Approved", "Under Construction", "Complete")):
    """Homes with a building permit, and those enabled by reform: the Stats numbers."""
    permitted = [p for p in projects if p.get("status") in stages and "reformEnabled" in p]
    homes = lambda items: sum(p["units"] for p in items if isinstance(p.get("units"), int) and p["units"] > 0)
    enabled = [p for p in permitted if p["reformEnabled"]]
    return {"homes": homes(permitted), "enabled": homes(enabled),
            "complete": homes([p for p in enabled if p.get("status") == "Complete"])}
