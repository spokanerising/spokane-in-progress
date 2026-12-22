"""Share images: one 1200 x 630 card per project, shown when its page
(p/<id>/) is shared, plus one per neighborhood council, council district,
developer and architect page (n/, d/, by/) and one for Stats (issue #89).

    python3 cards.py                      # draw any card that's missing or out of date
    python3 cards.py --only ID [ID ...]   # draw just these (samples), into cards-samples/
    python3 cards.py --all                # redraw every card

Each card is an HTML page drawn in headless Chrome with the site's own
typefaces (the same way tools/make_site_card.py draws the site card):
the project's name, homes, stage and building type, where it is, the stage
track, and a small map of the city with the project's neighborhood shaded
and its dot.

A card's file name carries a short fingerprint of everything drawn on it
(p/<id>/card-3fa9c1d2.jpg). A card is redrawn only when that changes, which
keeps the daily commit small, and the new name makes Bluesky, Facebook and
the rest fetch the new image instead of a stale saved copy. Old cards are
removed when a new one replaces them. After drawing, the project pages are
rewritten (pages.py) to point at their cards, and the site-wide card
(og-card.png) is redrawn if any project's dot on it moved or changed.

Area cards (neighborhoods, districts, developers, architects) show the
name, homes, projects, homes by stage and a map: the area's outline with its
projects' dots, or the city with a developer's dots. pages.py lists what
each one draws in data/area-cards.json; a card is drawn at
n/<slug>/card-<hash>.jpg and the page uses it once it exists. The Stats
card (cards/stats-<hash>.jpg) shows that day's totals and every project's
dot; prerender.py puts it in Stats' share tags.

Needs: pip install playwright && python -m playwright install chromium
"""
import argparse, glob, hashlib, html, json, math, os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from make_site_card import font_faces  # noqa: E402

import branding  # noqa: E402  (brand/brand.json: every color on the card)

C = branding.COLORS
INK, INK2, MUTED, PAPER, PAPER2 = C["ink"], C["ink-2"], C["muted"], C["paper"], C["paper-2"]
OTHER, HOOD, TRACK_OFF, SURFACE, ACCENT = C["other"], C["locator-hood"], C["track-off"], C["surface"], C["accent"]
FALLBACK = branding.FALLBACK_STAGE_COLOR

W, H = 1200, 630
VERSION = "4"   # bump when the layout changes, so every card is redrawn (brand changes redraw on their own)
AREA_VERSION = "1"   # the same, for area and Stats cards
AREA_CARDS = os.path.join("data", "area-cards.json")
STATS_DIR = "cards"
SAMPLES = os.path.join(ROOT, "cards-samples")

# Stage words, the same as every page (brand/brand.json, issue 247 part B).
STAGE_WORDS = branding.STAGE_LABEL


def stage_inferred(p):
    return p.get("status") == "Under Construction" and "trade permit" in (p.get("stageSource") or "").lower()


def drawn(p):
    """Everything that appears on the card. Its fingerprint names the file."""
    return {
        "v": VERSION, "brand": branding.FINGERPRINT, "name": p.get("name") or "", "address": p.get("address") or "",
        "hood": p.get("neighborhood") or p.get("neighborhoodCouncil") or "",
        "council": p.get("neighborhoodCouncil") or "",
        "units": p.get("units") if isinstance(p.get("units"), int) and p["units"] > 0 else None,
        "type": p.get("buildingType") if p.get("buildingType") not in (None, "", "Not yet known") else "",
        "status": p.get("status") or "", "est": stage_inferred(p),
        # A stalled project's kind (issue 194): it names and colors the card.
        "stalledFrom": branding.stalled_kind(p)["from"] if p.get("status") == "Stalled" else "",
        "at": [round(p["lat"], 4), round(p["lng"], 4)] if isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lng"), (int, float)) else None,
    }


def fingerprint(p):
    return hashlib.sha1(json.dumps(drawn(p), sort_keys=True).encode()).hexdigest()[:8]


def card_name(p):
    return f"card-{fingerprint(p)}.jpg"


def card_path(p, root=ROOT):
    return os.path.join(root, "p", p["id"], card_name(p))


def shown_stage(d):
    """What a card's stage reads as: a stalled project says how far it got."""
    return branding.project_stage_label({"status": d["status"], "stalledFrom": d.get("stalledFrom")})


def shown_color(d, stages):
    """A card's stage color: the stalled kinds keep their own, as on the map."""
    if d["status"] == "Stalled":
        return branding.stalled_hex(branding.stalled_kind({"stalledFrom": d.get("stalledFrom")}))
    return {s["name"]: s["color"] for s in stages}.get(d["status"], FALLBACK)


def card_alt(p):
    """Words for people who can't see the card."""
    d = drawn(p)
    bits = [d["name"]]
    if d["units"]:
        bits.append(f'{d["units"]:,} {"home" if d["units"] == 1 else "homes"}')
    stage = shown_stage(d).lower()
    bits.append(f"{stage}{' (estimated)' if d['est'] else ''}")
    if d["hood"]:
        bits.append(f"in {d['hood']}")
    return ", ".join(bits) + ", shown on a map of Spokane."


# ---------------------------------------------------------------------------

def locator(d, outlines, stages, box_w, box_h):
    """The city (council districts), the project's neighborhood council
    shaded, and the project's dot."""
    def polys(f):
        g = f["geometry"]
        return [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    districts = [f for f in outlines.get("features", []) if f["properties"].get("kind") == "district"]
    hood = [f for f in outlines.get("features", []) if f["properties"].get("kind") == "hood" and f["properties"].get("name") == d["council"]]
    rings = [ring for f in districts for poly in polys(f) for ring in poly]
    pts = [pt for ring in rings for pt in ring]
    if not pts:
        return ""
    lng0, lng1 = min(p[0] for p in pts), max(p[0] for p in pts)
    lat0, lat1 = min(p[1] for p in pts), max(p[1] for p in pts)
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    pad = 6   # room for the outline's stroke at the box edges
    scale = min((box_w - 2 * pad) / ((lng1 - lng0) * kx), (box_h - 2 * pad) / (lat1 - lat0))
    ox = (box_w - (lng1 - lng0) * kx * scale) / 2
    oy = (box_h - (lat1 - lat0) * scale) / 2
    xy = lambda lng, lat: (ox + (lng - lng0) * kx * scale, oy + (lat1 - lat) * scale)
    path = lambda ring: "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in (xy(*pt[:2]) for pt in ring)) + "Z"
    color = shown_color(d, stages)
    # Just the city's outer edge: the districts drawn twice, first with a
    # wide edge, then filled (with a thin same-color edge) on top, which
    # hides every inside border and any hairline gaps between districts.
    outline = "".join(path(r) for r in rings)
    out = [f'<path d="{outline}" fill="{PAPER2}" stroke="{OTHER}" stroke-width="4" stroke-linejoin="round"/>',
           f'<path d="{outline}" fill="{PAPER2}" stroke="{PAPER2}" stroke-width="2" stroke-linejoin="round"/>']
    for f in hood:
        for poly in polys(f):
            out.append(f'<path d="{" ".join(path(r) for r in poly)}" fill="{HOOD}" fill-rule="evenodd" stroke="{INK2}" stroke-width="1.5" stroke-linejoin="round"/>')
    if d["at"]:
        x, y = xy(d["at"][1], d["at"][0])
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" fill="none" stroke="{INK}" stroke-width="1.8"/>')
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="{color}" stroke="{SURFACE}" stroke-width="2"/>')
    return f'<svg width="{box_w}" height="{box_h}" viewBox="0 0 {box_w} {box_h}">{"".join(out)}</svg>'


def track(d, stages):
    """The detail panel's five-step stage track."""
    names = [s["name"] for s in stages][:5]
    color = shown_color(d, stages)
    # A stalled project shows how far it got, as on its page (issue 194).
    now = d.get("stalledFrom") or d["status"] if d["status"] == "Stalled" else d["status"]
    at = names.index(now) if now in names else -1
    segs = "".join(f'<i style="background:{color if i <= at else TRACK_OFF}"></i>' for i in range(len(names)))
    return f'<div class="track">{segs}</div>'


def name_size(name):
    """Big for short names, smaller as they get longer, so every name fits
    in three lines."""
    n = len(name)
    return 64 if n <= 22 else 56 if n <= 34 else 48 if n <= 46 else 42


def card_html(p, stages, outlines, fonts_css):
    d = drawn(p)
    e = lambda s: html.escape(str(s))
    color = shown_color(d, stages)
    stage = shown_stage(d)
    if d["est"]:
        stage += " (estimated)"
    # Projects the city added are often named after their address
    # ("8514 N Orchard Ct Duplex"); don't say it twice.
    named_for_address = d["address"] and d["name"].lower().startswith(d["address"].split(" & ")[0].lower())
    where = " · ".join(x for x in [None if named_for_address else d["address"], d["hood"]] if x)
    homes = (f'<span class="num">{d["units"]:,}</span><span class="unit">{"home" if d["units"] == 1 else "homes"}</span>'
             if d["units"] else '<span class="unit unit--none">Number of homes not yet reported</span>')
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{fonts_css}
* {{ margin: 0; box-sizing: border-box; }}
body {{ width: {W}px; height: {H}px; background: {PAPER}; color: {INK}; overflow: hidden; font-family: var(--sans); }}
.card {{ position: relative; width: {W}px; height: {H}px; }}
.left {{ position: absolute; left: 72px; top: 58px; width: 640px; bottom: 100px; display: flex; flex-direction: column; }}
.kicker {{ font: 600 16px var(--sans); letter-spacing: 0.09em; text-transform: uppercase; color: {ACCENT}; }}
h1 {{ margin-top: 18px; font: var(--display-weight) {name_size(d["name"])}px/1.02 var(--display); font-stretch: var(--display-stretch); letter-spacing: -0.4px;
      display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }}
.where {{ margin-top: 16px; font: 500 22px/1.3 var(--sans); color: {INK2};
          white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.facts {{ margin-top: auto; }}
.homes {{ display: flex; align-items: baseline; gap: 12px; }}
.num {{ font: 700 84px/0.9 var(--sans); font-variant-numeric: lining-nums tabular-nums; }}
.unit {{ font: 500 30px var(--sans); color: {INK2}; }}
.unit--none {{ font: 500 26px var(--sans); color: {MUTED}; }}
.stage {{ display: flex; align-items: center; gap: 12px; margin-top: 18px; font: 600 22px var(--sans); }}
.stage b {{ width: 16px; height: 16px; border-radius: 50%; background: {color}; flex: none; }}
.stage span {{ font-weight: 500; color: {MUTED}; }}
.track {{ display: flex; gap: 4px; width: 420px; height: 10px; margin-top: 14px; }}
.track i {{ flex: 1; display: block; }}
.map {{ position: absolute; right: 60px; top: 60px; }}
.rule {{ position: absolute; left: 72px; right: 72px; bottom: 76px; height: 1px; background: {INK}; }}
.card::before {{ content: ""; position: absolute; left: 0; right: 0; top: 0; height: 8px; background: {ACCENT}; }}
.foot {{ position: absolute; left: 72px; right: 72px; bottom: 26px; display: flex; justify-content: space-between; align-items: center; }}
.lockup {{ display: flex; align-items: center; gap: 14px; }}
.lockup img {{ width: 40px; height: 40px; display: block; }}
.brand {{ font: var(--display-weight) 24px var(--display); font-stretch: var(--display-stretch); }}
.brand em {{ font-weight: var(--display-em-weight); font-style: var(--display-em-style); }}
.url {{ font: 600 16px var(--sans); letter-spacing: 0.09em; text-transform: uppercase; color: {INK2}; }}
</style></head><body><div class="card">
<div class="left">
  <p class="kicker">{e(d["type"] or "Housing project")}</p>
  <h1>{e(d["name"])}</h1>
  <p class="where">{e(where)}</p>
  <div class="facts">
    <div class="homes">{homes}</div>
    <p class="stage"><b></b>{e(stage)}</p>
    {track(d, stages)}
  </div>
</div>
<div class="map">{locator(d, outlines, stages, 400, 430)}</div>
<div class="rule"></div>
<div class="foot"><span class="lockup"><img src="{branding.logo_data_uri()}" alt=""><span class="brand">Spokane <em>in Progress</em></span></span><span class="url">projects.spokanerising.com</span></div>
</div></body></html>"""


# ---------------------------------------------------------------------------
# Area and Stats cards (issue #89)

PIPELINE = ["Applied", "Approved", "Under Construction"]


def r4(geom):
    """An outline, rounded to about 10 meters: plenty at card size."""
    if not geom:
        return None
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else geom["coordinates"]
    return [[[[round(c[0], 4), round(c[1], 4)] for c in ring] for ring in poly] for poly in polys]


def dot_key(p):
    """A dot's color key: the stage, or the stalled kind's key (issue 194)."""
    return branding.stalled_kind(p)["key"] if p.get("status") == "Stalled" else p.get("status") or ""


def area_dots(items):
    return sorted([round(p["lat"], 4), round(p["lng"], 4), dot_key(p),
                   p["units"] if isinstance(p.get("units"), int) and p["units"] > 0 else 0]
                  for p in items if isinstance(p.get("lat"), (int, float)) and isinstance(p.get("lng"), (int, float)))


def area_spec(kicker, name, items, homes, by_stage, outline=None):
    """Everything an area card draws (pages.py builds it). by_stage: homes."""
    return {"kicker": kicker, "name": name, "projects": len(items), "homes": homes,
            "building": by_stage.get("Under Construction", 0),
            "stages": {k: v for k, v in by_stage.items() if v}, "dots": area_dots(items), "outline": r4(outline)}


def stats_spec(projects, totals):
    """What the Stats card draws: the city's homes by stage and every dot."""
    city = (totals or {}).get("city") or {}
    by_stage = {k: v.get("homes", 0) for k, v in city.items() if v.get("homes")}
    if not by_stage:
        for p in projects:
            u = p["units"] if isinstance(p.get("units"), int) and p["units"] > 0 else 0
            by_stage[p.get("status")] = by_stage.get(p.get("status"), 0) + u
    return {"kicker": "Stats", "name": "Spokane’s housing pipeline", "projects": len(projects),
            "homes": sum(by_stage.values()), "pipeline": sum(by_stage.get(s, 0) for s in PIPELINE),
            "building": by_stage.get("Under Construction", 0), "proposed": by_stage.get("Pre-Application", 0),
            "stages": {k: v for k, v in by_stage.items() if v}, "dots": area_dots(projects), "outline": None}


LATEST_KEY = "latest"      # the Latest page's card (issue 242): cards/latest-<hash>.jpg


def latest_spec(feed, projects):
    """What the Latest card draws: the past four weeks' numbers, and a dot
    for every project with a post in them."""
    t = feed.get("tally") or {}
    recent = {x.get("project") for x in feed.get("posts", []) if x["date"] >= t.get("from", "9999")} | {
        pid for x in feed.get("posts", []) if x["date"] >= t.get("from", "9999") for pid in x.get("projects", [])}
    items = [p for p in projects if p.get("id") in recent]
    by_stage = {}
    for p in items:
        u = p["units"] if isinstance(p.get("units"), int) and p["units"] > 0 else 0
        by_stage[p.get("status")] = by_stage.get(p.get("status"), 0) + u
    return {"kicker": "Latest", "name": "What’s new in Spokane housing", "kind": "latest", "projects": len(items),
            "homes": sum(by_stage.values()), "permitted": t.get("permitted", 0), "filed": t.get("filed", 0),
            "finished": t.get("finished", 0), "proposals": t.get("proposals", 0), "building": 0,
            "stages": {}, "dots": area_dots(items), "outline": None}     # dots only: a stage bar would mix in older homes


def latest_card_name(spec):
    return f"latest-{area_fingerprint(spec)}.jpg"


def area_fingerprint(spec):
    return hashlib.sha1(json.dumps([AREA_VERSION, branding.FINGERPRINT, spec], sort_keys=True).encode()).hexdigest()[:8]


def area_card_name(spec):
    return f"card-{area_fingerprint(spec)}.jpg"


def stats_card_name(spec):
    return f"stats-{area_fingerprint(spec)}.jpg"


def area_card_alt(spec):
    if spec.get("kind") == "latest":
        return (f"What’s new in Spokane housing: in the past four weeks, permits for {spec['permitted']:,} homes, "
                f"{spec['filed']:,} more filed, shown on a map of Spokane with each project as a dot.")
    if "pipeline" in spec:
        return (f"Spokane’s housing pipeline: {spec['pipeline']:,} homes in permit review, approved or under construction, "
                f"{spec['building']:,} of them under construction, shown on a map of Spokane with every project as a dot.")
    bits = [spec["name"], f"{spec['projects']:,} {'project' if spec['projects'] == 1 else 'projects'}"]
    if spec["homes"]:
        bits.append(f"{spec['homes']:,} {'home' if spec['homes'] == 1 else 'homes'}")
    where = "its outline" if spec.get("outline") else "a map of Spokane"
    return ", ".join(bits) + f", shown on {where} with each project as a dot."


def area_map(spec, stages, outlines, box_w, box_h):
    """The area's outline and its dots, or (for developers and Stats) the
    city's edge and the dots. Dots are sized by homes, colored by stage."""
    colors = {**{s["name"]: s["color"] for s in stages}, **{k["key"]: branding.stalled_hex(k) for k in branding.STALLED}}
    if spec.get("outline"):
        rings = [ring for poly in spec["outline"] for ring in poly]
        edge = None
    else:
        districts = [f for f in outlines.get("features", []) if f["properties"].get("kind") == "district"]
        polys = [poly for f in districts for poly in ([f["geometry"]["coordinates"]] if f["geometry"]["type"] == "Polygon" else f["geometry"]["coordinates"])]
        rings = [ring for poly in polys for ring in poly]
        edge = True
    pts = [pt for ring in rings for pt in ring] + [[d[1], d[0]] for d in spec["dots"]]
    if not pts:
        return ""
    lng0, lng1 = min(p[0] for p in pts), max(p[0] for p in pts)
    lat0, lat1 = min(p[1] for p in pts), max(p[1] for p in pts)
    kx = math.cos(math.radians((lat0 + lat1) / 2))
    pad = 16
    scale = min((box_w - 2 * pad) / max((lng1 - lng0) * kx, 1e-4), (box_h - 2 * pad) / max(lat1 - lat0, 1e-4))
    ox = (box_w - (lng1 - lng0) * kx * scale) / 2
    oy = (box_h - (lat1 - lat0) * scale) / 2
    xy = lambda lng, lat: (ox + (lng - lng0) * kx * scale, oy + (lat1 - lat) * scale)
    path = lambda ring: "M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in (xy(*pt[:2]) for pt in ring)) + "Z"
    outline = "".join(path(r) for r in rings)
    if edge:   # the city's outer edge only (see locator)
        out = [f'<path d="{outline}" fill="{PAPER2}" stroke="{OTHER}" stroke-width="4" stroke-linejoin="round"/>',
               f'<path d="{outline}" fill="{PAPER2}" stroke="{PAPER2}" stroke-width="2" stroke-linejoin="round"/>']
    else:
        out = [f'<path d="{outline}" fill="{HOOD}" fill-rule="evenodd" stroke="{INK2}" stroke-width="2" stroke-linejoin="round"/>']
    many = len(spec["dots"]) > 60
    for lat, lng, status, u in sorted(spec["dots"], key=lambda d: -d[3]):
        x, y = xy(lng, lat)
        r = (3 + min(7, math.sqrt(u or 1) * 0.7)) if many else (6 + min(10, math.sqrt(u or 1)))
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{colors.get(status, FALLBACK)}" '
                   f'stroke="{SURFACE}" stroke-width="{1 if many else 1.5}" fill-opacity="0.92"/>')
    return f'<svg width="{box_w}" height="{box_h}" viewBox="0 0 {box_w} {box_h}">{"".join(out)}</svg>'


def stage_strip(spec, stages):
    """Homes by stage as one bar, in the stage colors."""
    parts = [(s["name"], s["color"], spec["stages"].get(s["name"], 0)) for s in stages if spec["stages"].get(s["name"])]
    if not parts:
        return ""
    return ('<div class="strip">' + "".join(f'<i style="flex:{n} 1 0;background:{c}"></i>' for _, c, n in parts) + "</div>"
            '<p class="strip__key">' + " ".join(f'<span><b style="background:{c}"></b>{e_(STAGE_WORDS.get(name, name))} {n:,}</span>'
                                                for name, c, n in parts) + "</p>")


def e_(s):
    return html.escape(str(s))


def area_card_html(spec, stages, outlines, fonts_css):
    stats = "pipeline" in spec
    big, unit = (spec["pipeline"], "homes in the permit pipeline") if stats else (spec["homes"], "home" if spec["homes"] == 1 else "homes")
    if spec.get("kind") == "latest":
        lead = "permitted" if spec["permitted"] else "filed"
        big, unit = spec[lead], f"homes {lead} in the past four weeks"
        bits = [f"{spec['filed']:,} more filed" if lead == "permitted" and spec["filed"] else "",
                f"{spec['finished']:,} finished" if spec["finished"] else "",
                f"{spec['proposals']:,} new {'proposal' if spec['proposals'] == 1 else 'proposals'}" if spec["proposals"] else ""]
        line = " · ".join(b for b in bits if b) or "Updated every morning"
    elif stats:
        line = f"{spec['building']:,} under construction · {spec['proposed']:,} more under exploration"
    else:
        line = f"{spec['projects']:,} {'project' if spec['projects'] == 1 else 'projects'}"
        if spec["building"]:
            line += f" · {spec['building']:,} homes under construction"
    kicker = "Stats" if stats else spec["kicker"]
    stats = stats or spec.get("kind") == "latest"     # the smaller unit line
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{fonts_css}
* {{ margin: 0; box-sizing: border-box; }}
body {{ width: {W}px; height: {H}px; background: {PAPER}; color: {INK}; overflow: hidden; font-family: var(--sans); }}
.card {{ position: relative; width: {W}px; height: {H}px; }}
.left {{ position: absolute; left: 72px; top: 58px; width: 620px; bottom: 100px; display: flex; flex-direction: column; }}
.kicker {{ font: 600 16px var(--sans); letter-spacing: 0.09em; text-transform: uppercase; color: {ACCENT}; }}
h1 {{ margin-top: 18px; padding-bottom: 0.12em; font: var(--display-weight) {name_size(spec["name"])}px/1.04 var(--display); font-stretch: var(--display-stretch); letter-spacing: -0.4px;
      display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }}
.facts {{ margin-top: auto; }}
.homes {{ display: flex; align-items: baseline; gap: 12px; }}
.num {{ font: 700 84px/0.9 var(--sans); font-variant-numeric: lining-nums tabular-nums; }}
.unit {{ font: 500 {26 if stats else 30}px var(--sans); color: {INK2}; }}
.line {{ margin-top: 16px; font: 600 22px var(--sans); }}
.strip {{ display: flex; gap: 3px; width: 560px; height: 14px; margin-top: 16px; }}
.strip i {{ display: block; min-width: 4px; }}
.strip__key {{ margin-top: 10px; width: 600px; font: 500 15px/1.5 var(--sans); color: {INK2}; }}
.strip__key span {{ display: inline-flex; align-items: center; gap: 6px; margin-right: 14px; white-space: nowrap; }}
.strip__key b {{ width: 10px; height: 10px; border-radius: 50%; display: inline-block; }}
.map {{ position: absolute; right: 60px; top: 60px; }}
.rule {{ position: absolute; left: 72px; right: 72px; bottom: 76px; height: 1px; background: {INK}; }}
.card::before {{ content: ""; position: absolute; left: 0; right: 0; top: 0; height: 8px; background: {ACCENT}; }}
.foot {{ position: absolute; left: 72px; right: 72px; bottom: 26px; display: flex; justify-content: space-between; align-items: center; }}
.lockup {{ display: flex; align-items: center; gap: 14px; }}
.lockup img {{ width: 40px; height: 40px; display: block; }}
.brand {{ font: var(--display-weight) 24px var(--display); font-stretch: var(--display-stretch); }}
.brand em {{ font-weight: var(--display-em-weight); font-style: var(--display-em-style); }}
.url {{ font: 600 16px var(--sans); letter-spacing: 0.09em; text-transform: uppercase; color: {INK2}; }}
</style></head><body><div class="card">
<div class="left">
  <p class="kicker">{e_(kicker)}</p>
  <h1>{e_(spec["name"])}</h1>
  <div class="facts">
    <div class="homes"><span class="num">{big:,}</span><span class="unit">{e_(unit)}</span></div>
    <p class="line">{e_(line)}</p>
    {stage_strip(spec, stages)}
  </div>
</div>
<div class="map">{area_map(spec, stages, outlines, 400, 430)}</div>
<div class="rule"></div>
<div class="foot"><span class="lockup"><img src="{branding.logo_data_uri()}" alt=""><span class="brand">Spokane <em>in Progress</em></span></span><span class="url">projects.spokanerising.com</span></div>
</div></body></html>"""


def area_targets(root, redraw_all=False):
    """[(spec, output path)] for area and Stats cards that are missing (or
    every one, with redraw_all), and {folder: card name to keep}."""
    try:
        specs = json.load(open(os.path.join(root, AREA_CARDS), encoding="utf-8"))
    except (OSError, ValueError):
        specs = {}
    out, keep = [], {}
    for folder, spec in specs.items():
        name = (stats_card_name(spec) if folder == STATS_DIR else latest_card_name(spec) if folder == LATEST_KEY
                else area_card_name(spec))
        if folder not in (STATS_DIR, LATEST_KEY) and not os.path.isdir(os.path.join(root, folder)):
            continue
        keep[folder] = name
        path = os.path.join(root, STATS_DIR if folder == LATEST_KEY else folder, name)
        if redraw_all or not os.path.exists(path):
            out.append((spec, path))
    return out, keep


def render(projects, stages, outlines, targets, area=()):
    """targets: [(project, output path)]. Draws them with one browser."""
    from playwright.sync_api import sync_playwright
    fonts_css = font_faces()
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        jobs = [(card_html(p, stages, outlines, fonts_css), out) for p, out in targets]
        jobs += [(area_card_html(spec, stages, outlines, fonts_css), out) for spec, out in area]
        for page_html, out in jobs:
            pg.set_content(page_html)
            pg.evaluate("document.fonts.ready")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            pg.screenshot(path=out, type="jpeg", quality=90)
        b.close()


def site_card_inputs(projects, stages):
    """What the site-wide card draws: every project's dot and the stage bar."""
    dots = sorted([p.get("id"), p.get("status"), p.get("units") or 0,
                   round(p["lat"], 4) if isinstance(p.get("lat"), (int, float)) else None,
                   round(p["lng"], 4) if isinstance(p.get("lng"), (int, float)) else None] for p in projects)
    return hashlib.sha1(json.dumps([VERSION, branding.FINGERPRINT, stages, dots]).encode()).hexdigest()[:12]


def needed(root=ROOT):
    """(cards to draw, whether the site card needs redrawing), without a
    browser. The daily job checks this first, and skips installing a browser
    when there's nothing to draw (issue #41)."""
    data = json.load(open(os.path.join(root, "projects.json"), encoding="utf-8"))
    todo = sum(1 for p in data["projects"]
               if os.path.isdir(os.path.join(root, "p", p["id"])) and not os.path.exists(card_path(p, root)))
    todo += len(area_targets(root)[0])
    try:
        import wrapped
        todo += len(wrapped.missing(root))
    except Exception:
        pass
    try:
        import month
        todo += len(month.missing(root))
    except Exception:
        pass
    try:
        have = json.load(open(os.path.join(root, "data", "site-card.json"))).get("inputs")
    except (OSError, ValueError):
        have = None
    site = have != site_card_inputs(data["projects"], data["stages"]) or not os.path.exists(os.path.join(root, "og-card.png"))
    return todo, site


def run(root=ROOT, redraw_all=False, site_card=True, origin=None):
    """Draws missing or changed cards, removes replaced ones, rewrites the
    pages to point at them, and redraws the site card if it changed."""
    data = json.load(open(os.path.join(root, "projects.json"), encoding="utf-8"))
    projects, stages = data["projects"], data["stages"]
    try:
        outlines = json.load(open(os.path.join(root, "boundaries.geojson"), encoding="utf-8"))
    except (OSError, ValueError):
        outlines = {"features": []}

    todo = [(p, card_path(p, root)) for p in projects
            if os.path.isdir(os.path.join(root, "p", p["id"])) and (redraw_all or not os.path.exists(card_path(p, root)))]
    area, keep_area = area_targets(root, redraw_all)
    if todo or area:
        render(projects, stages, outlines, todo, area)
    removed = 0
    for p in projects:
        keep = card_name(p)
        for old in glob.glob(os.path.join(root, "p", p["id"], "card-*")):
            if os.path.basename(old) != keep:
                os.remove(old)
                removed += 1
    for folder, keep in keep_area.items():
        pattern = "stats-*.jpg" if folder == STATS_DIR else "latest-*.jpg" if folder == LATEST_KEY else "card-*"
        for old in glob.glob(os.path.join(root, STATS_DIR if folder == LATEST_KEY else folder, pattern)):
            if os.path.basename(old) != keep:
                os.remove(old)
                removed += 1
    print(f"Cards: {len(todo)} project and {len(area)} area/Stats cards drawn, {removed} old removed.")
    # Housing Wrapped's images, then its data and pages again, now pointing at them.
    wrapped_warn = []
    try:
        import wrapped
        wrapped.draw(root, redraw_all)
        wrapped.run(root)
    except Exception as err:
        wrapped_warn.append(f"Housing Wrapped images not drawn: {err}")
    try:   # This month in housing: the same
        import month
        month.draw(root, redraw_all)
        month.run(root)
    except Exception as err:
        wrapped_warn.append(f"This month in housing's pictures not drawn: {err}")

    import pages
    import prerender
    warnings = pages.write_all(projects, root, origin or pages.ORIGIN, data.get("totals")) + wrapped_warn
    try:
        prerender.write(root, data)   # Stats' share tags point at its new card
    except Exception as err:
        warnings.append(f"Stats' share tags not updated: {err}")

    if site_card:
        mark = os.path.join(root, "data", "site-card.json")
        want = site_card_inputs(projects, stages)
        try:
            have = json.load(open(mark)).get("inputs")
        except (OSError, ValueError):
            have = None
        if have != want or not os.path.exists(os.path.join(root, "og-card.png")):
            import make_site_card
            make_site_card.ROOT, make_site_card.OUT = root, os.path.join(root, "og-card.png")
            make_site_card.main()
            os.makedirs(os.path.dirname(mark), exist_ok=True)
            json.dump({"inputs": want}, open(mark, "w"))
        else:
            print("Site card: no change.")
    return warnings


def main():
    ap = argparse.ArgumentParser(description="Draw the project share cards.")
    ap.add_argument("--only", nargs="+", help="project ids, or area folders (n/logan, d/2, by/x, cards), to draw as samples into cards-samples/")
    ap.add_argument("--all", action="store_true", help="redraw every card")
    ap.add_argument("--no-site-card", action="store_true", help="leave og-card.png alone")
    ap.add_argument("--needed", action="store_true",
                    help='print "draw=true" or "draw=false" (for GitHub Actions) and stop')
    args = ap.parse_args()
    if args.needed:
        todo, site = needed(ROOT)
        print(f"draw={'true' if todo or site else 'false'}")
        print(f"{todo} card(s) to draw; site card {'changed' if site else 'unchanged'}.", file=sys.stderr)
        return
    if args.only:
        data = json.load(open(os.path.join(ROOT, "projects.json"), encoding="utf-8"))
        try:
            outlines = json.load(open(os.path.join(ROOT, "boundaries.geojson"), encoding="utf-8"))
        except (OSError, ValueError):
            outlines = {"features": []}
        chosen = [p for p in data["projects"] if p["id"] in args.only]
        try:
            specs = json.load(open(os.path.join(ROOT, AREA_CARDS), encoding="utf-8"))
        except (OSError, ValueError):
            specs = {}
        area = [(spec, os.path.join(SAMPLES, folder.strip("/").replace("/", "-") + ".jpg"))
                for folder, spec in specs.items() if folder in args.only]
        render(data["projects"], data["stages"], outlines, [(p, os.path.join(SAMPLES, f"{p['id']}.jpg")) for p in chosen], area)
        print(f"Drew {len(chosen) + len(area)} sample card(s) into {SAMPLES}")
        return
    for w in run(ROOT, args.all, not args.no_site_card):
        print("  -", w)


if __name__ == "__main__":
    main()
