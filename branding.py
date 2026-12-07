"""Reads brand/brand.json, the one place for the site's colors, stage colors,
fonts, names and logos. Python scripts (build, cards, pages, icons) import this
instead of typing colors themselves. Standard library only.

    import branding
    branding.COLORS["ink"]      -> "#121212"
    branding.STAGES             -> [{"name": "Pre-Application", "color": "#ce5c11"}, ...]
    branding.rgba("paper", 0.9) -> "rgba(250, 248, 243, 0.9)"
"""
import base64
import hashlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "brand", "brand.json")
HEX = re.compile(r"^#[0-9a-f]{6}$")


def load(path=PATH):
    with open(path, encoding="utf-8") as f:
        b = json.load(f)
    # A color may name another color ("link": "brand") to reuse it.
    for name, c in b["colors"].items():
        seen = [name]
        while not HEX.match(c["value"]) and c["value"] in b["colors"] and c["value"] not in seen:
            seen.append(c["value"])
            c["value"] = b["colors"][c["value"]]["value"]
        if not HEX.match(c["value"]):
            raise ValueError(f"brand.json: color {name!r} must be a 6-digit lowercase hex like #1a2b3c, or another color's name, not {c['value']!r}")
    for s in b["stages"]:
        if not HEX.match(s["color"]):
            raise ValueError(f"brand.json: stage {s['name']!r} must be a 6-digit lowercase hex, not {s['color']!r}")
        for k in ("label", "short", "phrase", "glossary"):
            if not s.get(k):
                raise ValueError(f"brand.json: stage {s['name']!r} needs a {k!r}")
    names = [s["name"] for s in b["stages"]]
    for k in b["stalled"]["kinds"]:
        if k["from"] not in names or not k.get("label") or not k.get("key"):
            raise ValueError(f"brand.json: stalled kind {k!r} needs a stage 'from', a 'label' and a 'key'")
        if k["color"] not in b["colors"] and not re.fullmatch(r"stage-[0-9]", k["color"]):
            raise ValueError(f"brand.json: stalled kind {k['label']!r}: color must name a color or stage-N, not {k['color']!r}")
    return b


BRAND = load()
COLORS = {name: c["value"] for name, c in BRAND["colors"].items()}


def _dark(b):
    """Dark mode (issue #97): every color, with brand.json's "dark" values on
    top. A dark value may name another color, dark or light."""
    d = b.get("dark", {})
    vals = {name: c["value"] for name, c in d.get("colors", {}).items()}
    out = {}
    for name in list(COLORS) + [n for n in vals if n not in COLORS]:
        v, seen = vals.get(name, COLORS.get(name)), [name]
        while not HEX.match(v) and v not in seen:
            seen.append(v)
            v = vals.get(v, COLORS.get(v, v))
        if not HEX.match(v):
            raise ValueError(f"brand.json: dark color {name!r} must be a 6-digit lowercase hex or another color's name, not {v!r}")
        out[name] = v
    stages = d.get("stages", [{"name": s["name"], "color": s["color"]} for s in b["stages"]])
    if [s["name"] for s in stages] != [s["name"] for s in b["stages"]]:
        raise ValueError("brand.json: dark stages must list the same stages, in the same order")
    for s in stages:
        if not HEX.match(s["color"]):
            raise ValueError(f"brand.json: dark stage {s['name']!r} must be a 6-digit lowercase hex, not {s['color']!r}")
    return out, [{"name": s["name"], "color": s["color"]} for s in stages]


DARK_COLORS, DARK_STAGES = _dark(BRAND)
# What travels in projects.json: name and color only.
STAGES = [{"name": s["name"], "color": s["color"]} for s in BRAND["stages"]]
STAGE_COLOR = {s["name"]: s["color"] for s in STAGES}
FALLBACK_STAGE_COLOR = STAGES[-1]["color"]   # Stalled's gray, for anything unrecognized
FONTS = BRAND["fonts"]

# Stage names on screen (issue 194, issue 247 part B). The data keeps its keys
# ("Pre-Application"); every page shows these words, from brand.json.
STAGE_NAMES = [s["name"] for s in BRAND["stages"]]
STAGE_LABEL = {s["name"]: s["label"] for s in BRAND["stages"]}
STAGE_SHORT = {s["name"]: s["short"] for s in BRAND["stages"]}
STAGE_PHRASE = {s["name"]: s["phrase"] for s in BRAND["stages"]}   # in a sentence: "96 homes, in permit review"
GLOSS_STAGE = {s["name"]: s["glossary"] for s in BRAND["stages"]}
STALLED = [dict(k, css=f"var(--{k['color']})") for k in BRAND["stalled"]["kinds"]]
STALLED_BY_FROM = {k["from"]: k for k in STALLED}


def stalled_kind(p):
    """Which kind of Stalled a project is. No stalledFrom reads as stalled
    after applying, the same default every page uses."""
    return STALLED_BY_FROM.get(p.get("stalledFrom")) or STALLED_BY_FROM["Applied"]


def stalled_hex(kind, dark=False):
    """A stalled kind's color as hex, for images drawn in Python."""
    c = kind["color"]
    if c.startswith("stage-"):
        return (DARK_STAGES if dark else STAGES)[int(c[6:])]["color"]
    return (DARK_COLORS if dark else COLORS)[c]


def project_stage_label(p):
    """What a project's stage reads as: a stalled one says how far it got."""
    if p.get("status") == "Stalled":
        return stalled_kind(p)["label"]
    return STAGE_LABEL.get(p.get("status"), p.get("status") or "")


def rgb(name_or_hex):
    h = COLORS.get(name_or_hex, name_or_hex).lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgba(name_or_hex, alpha):
    r, g, b = rgb(name_or_hex)
    return f"rgba({r}, {g}, {b}, {alpha})"


def stage_color(name):
    return STAGE_COLOR.get(name, FALLBACK_STAGE_COLOR)


def logo_svg(key="main"):
    with open(os.path.join(HERE, BRAND["logo"][key]), encoding="utf-8") as f:
        return f.read()


def logo_data_uri(key="main"):
    """A logo as a data: URL, for images drawn outside the site (share cards)."""
    return "data:image/svg+xml;base64," + base64.b64encode(logo_svg(key).encode()).decode()


# Changes whenever anything a drawn image shows from the brand changes (colors,
# stages, fonts, the logo), so share cards redraw themselves after a reskin.
# Colors only the screen uses (added with dark mode, #97) are left out, so
# adding them didn't redraw every card.
SCREEN_ONLY = {"shadow", "map-land", "map-residential", "map-park"}
FINGERPRINT = hashlib.sha1(json.dumps(
    [{k: v for k, v in COLORS.items() if k not in SCREEN_ONLY}, STAGES, FONTS, logo_svg("main")], sort_keys=True).encode()).hexdigest()[:10]


def type_css():
    """The brand's type as CSS variables, for pages drawn outside the site
    (share cards): the same names brand.css uses."""
    d, k, sa = FONTS["display"], FONTS["deck"], FONTS["sans"]
    return (":root{"
            f"--display:{d['family']};--display-weight:{d['weight']};--display-stretch:{d.get('stretch', '100%')};"
            f"--display-em-style:{d.get('emStyle', 'italic')};--display-em-weight:{d.get('emWeight', d['weight'])};"
            f"--deck:{k['family']};--deck-weight:{k['weight']};--sans:{sa['family']};"
            "}")
