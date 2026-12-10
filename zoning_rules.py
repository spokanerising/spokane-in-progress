"""What the zoning code allows, zone by zone (issue 298).

data/zoning-rules.json holds the numbers, each with its code section. This
module turns a label from the city's zoning map (R1, RHD-55, CC1-NC, GC-70,
DTG-100) into one flat set of rules the capacity build can use:

    rules = zoning_rules.resolve("CC1-NC")
    rules["heightFt"]   -> 55
    rules["flags"]      -> []   (anything a person should check)

The label wins over the layer's Height field, which is stale in places
(it says 35 for plain RMF; the code has no 35-ft RMF since 2024). Where the
label's own number isn't one the code lists, the code wins.
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "data", "zoning-rules.json")

_cache = None


def load(path=PATH):
    global _cache
    if _cache is None or path != PATH:
        with open(path) as h:
            data = json.load(h)
        if path != PATH:
            return data
        _cache = data
    return _cache


LABEL = re.compile(r"^\s*([A-Z]+\d?)(?:-(\d+|NC|DC|EC|CO))?\s*$")


def parse(label):
    """'RHD-55' -> ('RHD', 55, None); 'CC1-NC' -> ('CC1', None, 'NC'); 'R1' -> ('R1', None, None)."""
    m = LABEL.match((label or "").upper())
    if not m:
        return None, None, None
    code, suffix = m.group(1), m.group(2)
    if suffix and suffix.isdigit():
        return code, int(suffix), None
    return code, None, suffix


def resolve(label, center=None, data=None):
    """Rules for one map label. center is the layer's Center field (NC, DC, EC),
    used when the label itself doesn't carry it. Returns None for a label
    that isn't a zone this file knows."""
    data = data or load()
    code, suffixFt, labelCenter = parse(label)
    zone = data["zones"].get(code)
    if zone is None:
        return None
    rules = {}
    if zone.get("family") == "Commercial & mixed use":
        rules.update(data["commercial"])
    rules.update(zone)
    rules.pop("_about", None)
    rules["code"], rules["label"], rules["flags"] = code, (label or "").strip(), []
    rules.setdefault("modeled", True)
    rules["cite"] = dict(data["commercial"]["cite"] if zone.get("family") == "Commercial & mixed use" else {}, **zone.get("cite", {}))

    # Height: the label's suffix, then the center type, then the zone's default.
    if suffixFt is not None:
        if not rules.get("heightFromLabel"):
            rules["flags"].append(f"{code} doesn't take a height suffix in the code, but the map says {label}")
        allowed = data["allowedHeightSuffixes"].get(code)
        if allowed and zone.get("heightFt"):
            allowed = sorted(set(allowed) | {zone["heightFt"]})   # the zone's own table height counts too
        height = suffixFt
        if allowed and suffixFt not in allowed:
            # The code wins over the map: take the next height the code lists.
            height = min([a for a in allowed if a >= suffixFt] or [max(allowed)])
            rules["flags"].append(f"map says {label}; {suffixFt} ft isn't a height the code lists for {code}, so using {height} ft")
        rules["heightFt"] = height
        rules.pop("heightStories", None)
    elif "heightByCenter" in zone:
        c = (labelCenter or (center or "").strip().upper() or None)
        if labelCenter and center and center.strip() and center.strip().upper() != labelCenter:
            rules["flags"].append(f"label says {labelCenter}, the layer's Center field says {center.strip().upper()}")
        if c not in zone["heightByCenter"]:
            rules["flags"].append(f"no center type for {label}")
            c = min(zone["heightByCenter"], key=zone["heightByCenter"].get)  # most cautious
        rules["center"] = c
        rules["heightFt"] = zone["heightByCenter"][c]
        if c in zone.get("amenityBonusCenters", []):
            rules["bonusHeightFt"] = rules["heightFt"] + zone["amenityBonusFt"]
    rules.pop("heightByCenter", None)
    rules.pop("amenityBonusCenters", None)

    if rules.get("heightStories") and rules.get("heightFt") is None:
        rules["heightFt"] = data["groundStoryFt"] + (rules["heightStories"] - 1) * data["storyFt"]
    return rules


def floors(rules, data=None):
    """Whole floors that fit under the height limit (None for no limit)."""
    data = data or load()
    h = rules.get("heightFt")
    if h is None:
        return None
    if rules.get("mixedUse"):
        return 1 + max(0, int((h - data["groundStoryFt"]) // data["storyFt"]))
    return int(h // data["storyFt"])
