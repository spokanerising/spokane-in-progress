"""Developers and architects: one name per company or person (issue #54).

The Developer and Architect fields are typed by hand, so the same firm turns up
as "Bernardo Wills" and "Bernardo Wills Architects", or "Inland Group LLC" and
"The Inland Group". This gives each project a `people` list:

    [{"role": "Developer", "name": "Legacy Properties Spokane", "slug": "legacy-properties-spokane"}]

Two spellings are the same name when they match after dropping case,
punctuation, a leading "The" and endings like LLC or Inc. Anything that rule
misses goes in data/names.json, spelling -> the name to show:

    {"Bernardo Wills": "Bernardo Wills Architects"}

A field naming two ("Evan Verduin/Trek Architecture") counts for both.
The map filters by `slug` (?who=<slug>); pages.py gives names on two or more
projects a page at /by/<slug>/. Standard library only.
"""

import json
import os
import re
from collections import Counter

ROLES = ("Developer", "Architect")
ALIASES_FILE = os.path.join("data", "names.json")
ENDINGS = re.compile(r"\b(llc|l l c|inc|incorporated|co|corp|corporation|ltd|pllc|pc|lp|llp)\b")


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def key(name):
    """What two spellings of one name have in common."""
    k = re.sub(r"[^a-z0-9& ]+", " ", name.lower())
    k = ENDINGS.sub(" ", k)
    k = re.sub(r"^\s*the\s+", "", k)
    return " ".join(k.split())


def tidy(name):
    """Drops a trailing ", LLC" and the like from the name shown."""
    return re.sub(r",?\s+(LLC|L\.L\.C\.|Inc\.?|Corp\.?|PLLC|Ltd\.?)$", "", name.strip(), flags=re.I).strip(" ,")


def split(value):
    return [part.strip() for part in re.split(r"\s*/\s*", value or "") if part.strip()]


def load_aliases(path=ALIASES_FILE):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return {key(k): v for k, v in data.items() if isinstance(v, str) and not k.startswith("_")}


def add(projects, aliases=None):
    """Sets p["people"] on every project. Returns the number of distinct names."""
    aliases = load_aliases() if aliases is None else aliases
    found = []  # (project, role, raw name)
    for p in projects:
        for f in p.get("fields") or []:
            if f.get("label") in ROLES and f.get("kind") != "link":
                for raw in split(f.get("value")):
                    found.append((p, f["label"], raw))

    canon = lambda raw: key(aliases.get(key(raw), raw))
    # The name shown is the most common tidy spelling (an alias target wins).
    spellings = {}
    for _, _, raw in found:
        spellings.setdefault(canon(raw), Counter())[tidy(raw)] += 1
    for target in aliases.values():
        if key(target) in spellings:
            spellings[key(target)][tidy(target)] += 1000
    shown = {k: c.most_common(1)[0][0] for k, c in spellings.items()}

    for p in projects:
        p["people"] = []
    for p, role, raw in found:
        name = shown[canon(raw)]
        entry = {"role": role, "name": name, "slug": slug(name)}
        if entry not in p["people"]:
            p["people"].append(entry)
    return len(shown)


def directory(projects):
    """slug -> {"name", "roles", "projects"} for pages.py."""
    out = {}
    for p in projects:
        for person in p.get("people") or []:
            d = out.setdefault(person["slug"], {"name": person["name"], "roles": set(), "projects": []})
            d["roles"].add(person["role"])
            if p not in d["projects"]:
                d["projects"].append(p)
    return out


if __name__ == "__main__":
    with open("projects.json", encoding="utf-8") as handle:
        data = json.load(handle)
    n = add(data["projects"])
    with open("projects.json", "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    multi = sum(1 for d in directory(data["projects"]).values() if len(d["projects"]) > 1)
    print(f"{n} developers and architects; {multi} on two or more projects.")
