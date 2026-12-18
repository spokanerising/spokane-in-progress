"""The frozen replay of today's Atlas recommendations (public data plan, session 1). Offline, changes no production file.

It runs the card's own search and pick (proforma/replay.js, the same engine) on a fixed set of lots with frozen inputs,
and reports for each lot the leading and alternative designs (homes by bedroom, parking, revenue, cost, margin, target,
most it could pay for land, the evidence each rests on) and what was left out and why. It also audits the register
(proforma/register.json) against the evidence the engine actually read, crosswalks the nine work packages (A-I) of
issue 336, and reads the scoring reports (performance-pick.json, performance-lots.json, evidence check.*) as they are,
saying "unmeasured" for any that is missing. The session 5 scoring rules are frozen in proforma/scoring.json.

    python3 tools/replay.py              # the frozen inputs (tests/fixtures/replay/), a short table
    python3 tools/replay.py --json       # the whole report as JSON
    python3 tools/replay.py --check      # exit 1 unless the report matches tests/fixtures/replay/baseline.json
    python3 tools/replay.py --live       # today's data/ and layers/ instead of the frozen copies (not comparable)
    python3 tools/replay.py --freeze     # copy today's inputs into the fixtures and write a new baseline (deliberate)
    python3 tools/replay.py --without evidence   # any input left out, to see what falls back
"""
import argparse, copy, glob, hashlib, json, math, os, subprocess, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
FIX = os.path.join(REPO, "tests", "fixtures", "replay")
LOTS = os.path.join(FIX, "lots.json")
BASELINE = os.path.join(FIX, "baseline.json")
SCRIPT = os.path.join(REPO, "proforma", "replay.js")
TODAY = "2026-12-17"   # the frozen run's date: freshness checks and program years are judged on it

# The engine's inputs, as the card loads them (proforma.js ready()), plus the generated scoring reports.
FILES = {
    "proforma": "data/proforma.json", "rates": "data/rates.json", "market": "data/market.json", "benefits": "data/benefits.json",
    "uw": "data/uw-rents.json", "sales": "data/sales.json", "buyers": "data/buyers.json", "evidence": "data/evidence.json",
    "performance": "data/performance.json",
    "mfte": "layers/mfte.geojson", "qct": "layers/qct.geojson", "tifs": "layers/impact-fees.geojson",
    "zips": "layers/zips.geojson", "tracts": "layers/tracts.geojson",
}
REPORTS = {"pick": "data/performance-pick.json", "lots": "data/performance-lots.json"}
LAYERS = ("mfte", "qct", "tifs", "zips", "tracts")

# The eight test lots of issue 381 (pick-smarter diagnosis, Dec 15), by address in the Atlas tiles, plus 817 S Perry
# (the South Perry golden lot, b2318). Roles follow the plan's list; a lot can serve more than one.
OBSERVED = [
    ("3817 S PERRY ST", "single-family zone infill"), ("223 E MISSION AVE", "multifamily zone infill"),
    ("6027 N MONROE ST", "constrained infill (4,644 sq. ft.)"), ("7920 N DIVISION ST", "commercial corridor"),
    ("901 S GRAND BLVD", "larger podium (CB-70)"), ("3301 E SPRAGUE AVE", "single-family zone, large lot"),
    ("3217 W BOONE AVE", "single-family zone, large lot"), ("1503 E 10TH AVE", "fourplex lot"),
    ("817 S PERRY ST", "817 S Perry: the 72,000 sq. ft. South Perry lot"),
]
# Synthetic lots: never observed outcomes, kept apart. Each borrows a real parcel's zoning envelope (by id).
SYNTHETIC = [
    {"key": "synthetic:west-central-12000", "from": "25134.3934", "lotSqFt": 12000,
     "role": "West Central design exercise (the plan's worked case): 12,000 sq. ft., the RMF envelope of 1405 W Water Ave scaled to that area, nothing standing"},
    {"key": "synthetic:no-fit", "from": "35333.0309", "lotSqFt": 1000,
     "role": "no-fit lot: 3817 S Perry's R1 envelope shrunk to 1,000 sq. ft., where no building type fits"},
]
KEEP = ("addr", "bldgHomes", "bldgSqFt", "bldgUse", "floorAreaSqFt", "floors", "footprintSqFt", "groundFallFt", "id", "label",
        "landValue", "limitFt", "lotSqFt", "salePrice", "saleYear", "sd", "sewerMainFt", "sidewalkGapFt", "waterMainFt", "heightFt",
        "zoneName", "flood", "homes", "coverMax", "coverToday", "tallTodayFt")


def sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:16]
    except OSError:
        return None


def git(*args):
    r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


# ---- freezing: the lots and a copy of every input ---------------------------------------------------------------
def tile_parcels():
    import capacity
    for f in sorted(glob.glob(os.path.join(REPO, "data", "capacity", "*.json"))):
        with open(f) as fh:
            t = json.load(fh)
        for q in t.get("parcels") or []:
            if q.get("ring"):
                yield t, q, capacity


def parcel_of(t, q, capacity):
    from performance import family
    ring = [list(pt) for pt in capacity.unpack_ring(q["ring"], capacity.tile_corner(t["x"], t["y"]))]
    ring.append(ring[0])
    return dict({k: q[k] for k in KEEP if k in q}, ringLL=ring, fam=family(q.get("label")))


def scaled(p, area):
    """A synthetic copy of a parcel at another area: ring scaled about its middle, envelope in proportion, empty."""
    k = area / p["lotSqFt"]
    ring, n = p["ringLL"], len(p["ringLL"]) - 1
    mx, my = sum(x for x, _ in ring[:n]) / n, sum(y for _, y in ring[:n]) / n
    s = math.sqrt(k)
    out = {x: p[x] for x in ("label", "limitFt", "floors", "sd", "fam", "zoneName", "heightFt") if x in p}
    out.update(lotSqFt=area, footprintSqFt=round(p["footprintSqFt"] * k), floorAreaSqFt=round(p["floorAreaSqFt"] * k),
               ringLL=[[round(mx + (x - mx) * s, 7), round(my + (y - my) * s, 7)] for x, y in ring])
    return out


def freeze():
    want = {a: r for a, r in OBSERVED}
    ids = {s["from"] for s in SYNTHETIC}
    found, base = {}, {}
    for t, q, capacity in tile_parcels():
        a = (q.get("addr") or "").upper()
        if a in want and a not in found:
            found[a] = parcel_of(t, q, capacity)
        if q.get("id") in ids and q["id"] not in base:
            base[q["id"]] = parcel_of(t, q, capacity)
    missing = [a for a in want if a not in found] + [i for i in ids if i not in base]
    if missing:
        sys.exit("not in the Atlas tiles: " + ", ".join(missing))
    lots = [{"key": a, "role": r, "observed": True, "p": found[a]} for a, r in OBSERVED]
    for s in SYNTHETIC:
        p = scaled(base[s["from"]], s["lotSqFt"])
        p["id"] = s["key"]
        lots.append({"key": s["key"], "role": s["role"], "observed": False, "synthetic": True, "basis": s["from"], "p": p})
    os.makedirs(os.path.join(FIX, "inputs"), exist_ok=True)
    mids = [mid(q["p"]["ringLL"]) for q in lots]
    for k, rel in FILES.items():
        src = os.path.join(REPO, rel)
        if not os.path.exists(src):
            continue
        with open(src) as f:
            j = json.load(f)
        if k in LAYERS:   # only the shapes under a test lot: the engine reads the one at the lot's middle
            j = dict(j, features=[ft for ft in j.get("features", []) if any(covers(ft, x, y) for x, y in mids)])
        if k == "performance":   # the card reads its submarkets only
            j = {x: j[x] for x in ("built", "submarkets") if x in j}
        with open(os.path.join(FIX, "inputs", os.path.basename(rel)), "w") as f:
            json.dump(j, f, separators=(",", ":"), sort_keys=True)
    for k, rel in REPORTS.items():
        j = load(os.path.join(REPO, rel))
        dst = os.path.join(FIX, "inputs", os.path.basename(rel))
        if j is None:
            if os.path.exists(dst):
                os.remove(dst)
            continue
        if k == "pick":   # the summary; the rows are refit monthly
            j = {"asOf": j.get("asOf"), "version": j.get("version"), "permits": {x: v for x, v in (j.get("permits") or {}).items() if x != "rows"}}
        with open(dst, "w") as f:
            json.dump(j, f, separators=(",", ":"), sort_keys=True)
    meta = {"frozen": TODAY, "commit": git("rev-parse", "--short", "HEAD"),
            "sources": {k: {"path": rel, "sha": sha(os.path.join(REPO, rel))} for k, rel in FILES.items()}}
    with open(LOTS, "w") as f:
        json.dump({"_about": "Frozen lots for tools/replay.py (public data plan, session 1). Observed lots come from the Atlas "
                   "capacity tiles by address; synthetic ones are labeled and never count as outcomes. Inputs in inputs/ are "
                   "copies of the files named in meta.sources at that commit (layers cut to the shapes under these lots).",
                   "meta": meta, "lots": lots}, f, indent=1)
        f.write("\n")


def mid(ring):
    n = max(1, len(ring) - 1)
    return sum(p[0] for p in ring[:n]) / n, sum(p[1] for p in ring[:n]) / n


def covers(ft, x, y):
    from performance import inside
    g = ft.get("geometry") or {}
    polys = [g["coordinates"]] if g.get("type") == "Polygon" else g.get("coordinates", []) if g.get("type") == "MultiPolygon" else []
    return any(inside(x, y, poly) for poly in polys)


# ---- the run ----------------------------------------------------------------------------------------------------
def inputs(live, without):
    files = {}
    for k, rel in FILES.items():
        path = os.path.join(REPO, rel) if live else os.path.join(FIX, "inputs", os.path.basename(rel))
        files[k] = None if k in without or not os.path.exists(path) else path
    return files


def engine(files, lots, today, decisions=False):
    payload = {"files": files, "today": today, "lots": lots, "decisions": decisions}
    r = subprocess.run(["node", SCRIPT], input=json.dumps(payload), capture_output=True, text=True, cwd=REPO, timeout=900)
    if r.returncode:
        sys.exit("replay.js: " + r.stderr.strip()[-2000:])
    return json.loads(r.stdout)


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def register_audit(read, evidence):
    """The register's evidence ids against what the engine read on these lots (and the evidence file itself)."""
    reg = load(os.path.join(REPO, "proforma", "register.json")) or {"rows": []}
    named = {i for r in reg["rows"] for i in r.get("evidence") or []}
    items = (evidence or {}).get("items") or {}
    used = sorted(read)
    return {
        "engineRead": {k: read[k] for k in used},
        "readNotInRegister": [k for k in used if k not in named],
        "registerNotInEvidence": sorted(i for i in named if items and i not in items),
        "registerNotRead": sorted(i for i in named if i not in read),
        "evidenceNotRead": sorted(k for k in items if k not in read and not k.startswith("check.")),
        "tuneCost": "tune.cost.* is published by evidence.py but the engine no longer applies it (costTune is exported, never called, since PR 403); "
                    + ("the register still names it" if any(i.startswith("tune.") for i in named) else "the register names no tune id"),
        "note": "engineRead lists lookups in the evidence file only; sales, buyers, rates, Zillow and the survey also reach the engine from their own files (see run.dates)",
        "overrides": "none: every lot runs with an empty reader scenario (ov {}), as the card opens",
        "evidencePath": "data/evidence.json is generated by evidence.py in market.yml (monthly) and refreshed by no PR",
        "evidenceBuilt": (evidence or {}).get("built"),
    }


# Rows a merged PR corrected after an error was found (by issue 336's numbering), with the PR that did it.
CORRECTED = {
    "A1-4": "PR 383: HUD Small Area FMR by bedroom replaced Zillow's ZIP ratio (a South Hill studio priced near a two-bed)",
    "E41-45": "PR 403: building cost a sq. ft. from public sources; the cost tune (x0.6) no longer applied",
    "C26-28": "PR 359: the new-home premium dropped from sales after the holdout (plain median 8.5% vs 8.7% error)",
}


def crosswalk():
    """Issue 336's nine work packages (A-I) from the register: existing (in the model with observed evidence),
    corrected (changed by a PR after a found error), scenario (a stated assumption), deferred (not started)."""
    reg = load(os.path.join(REPO, "proforma", "register.json")) or {"rows": []}
    out = {}
    for r in reg["rows"]:
        pk = r["items"][0]
        state, basis = r.get("state"), r.get("basis")
        call = "corrected" if r["items"] in CORRECTED else ("deferred" if state == "not started" else "scenario" if basis in ("scenario", "unsupported")
                else "existing" if state in ("calibrated", "validated") or basis == "observed" else "scenario" if basis == "proxy" else "existing")
        out.setdefault(pk, []).append(dict({"items": r["items"], "topic": r["topic"], "state": state, "basis": basis, "call": call},
                                           **({"by": CORRECTED[r["items"]]} if r["items"] in CORRECTED else {})))
    return {pk: {"rows": rows, "calls": sorted({x["call"] for x in rows})} for pk, rows in sorted(out.items())}


def scoring(files, live, without=()):
    """The scoring reports as they stand (frozen copies, or today's with --live). Missing is 'unmeasured', never zero."""
    items = (load(files["evidence"]) or {}).get("items") or {} if files.get("evidence") else {}
    out = {}
    for k, rel in REPORTS.items():
        path = os.path.join(REPO, rel) if live else os.path.join(FIX, "inputs", os.path.basename(rel))
        j = None if k in without else load(path)
        if j is None:
            out[k] = {"path": rel, "state": "unmeasured", "why": "left out of this run" if k in without else "no file: performance.py makes it in a scheduled workflow, and none was on main at the freeze" if not live else "no file on this branch"}
        elif k == "pick":
            m = (j.get("permits") or {}).get("margin") or {}
            out[k] = {"path": rel, "state": "present", "asOf": j.get("asOf"), "n": (j.get("permits") or {}).get("n"), "order": m.get("order"),
                      "type": m.get("type"), "pickIsBuilt": m.get("pickIsBuilt"), "measures": "pick vs permits filed (went ahead or not), margin method"}
        else:
            out[k] = {"path": rel, "state": "present", "asOf": j.get("asOf")}
    p = items.get("check.proforma")
    out["check.proforma"] = {"state": "unmeasured", "why": "not in the evidence file"} if not p else {
        "state": p.get("status"), "order": p.get("value"), "n": p.get("n"), "went": (p.get("went") or {}).get("n"),
        "stalled": (p.get("stalled") or {}).get("n"), "stalledAt": p.get("stalledAt"), "observed": p.get("observed"),
        "measures": "the backtest margin's ordering of projects that went ahead vs stalled, as proposed; not developer profit"}
    h = items.get("check.newHomes")
    out["check.newHomes"] = {"state": "unmeasured", "why": "not in the evidence file"} if not h else {
        "state": h.get("status"), "holdout": h.get("holdout"), "plainError": (h.get("plain") or {}).get("absError"),
        "adjustedError": (h.get("model") or {}).get("absError"), "n": (h.get("plain") or {}).get("n"), "adjustedBetter": h.get("better"),
        "measures": "nearby sale median vs held-out new house sales; validates neither condos nor individual townhome sales"}
    return out


def report(args):
    lf = load(LOTS)
    if not lf:
        sys.exit("no frozen lots: run python3 tools/replay.py --freeze")
    files = inputs(args.live, set(args.without or []))
    rules = load(os.path.join(REPO, "proforma", "scoring.json"))
    out = engine(files, lf["lots"], TODAY)
    return {
        "about": "tools/replay.py: the card's search and pick on frozen lots (public data plan, session 1)",
        "run": {"today": TODAY, "inputs": "live data/ and layers/" if args.live else "frozen tests/fixtures/replay/inputs/",
                "frozenAt": lf["meta"], "missing": sorted(k for k, v in files.items() if v is None),
                "inputSha": {k: sha(v) for k, v in files.items() if v}, "engineSha": sha(os.path.join(REPO, "proforma", "engine.js")),
                "seed": out["seed"], "search": out["search"], "dates": out["dates"]},
        "lots": out["lots"],
        "register": register_audit(out["read"], load(files["evidence"]) if files.get("evidence") else None),
        "workPackages": crosswalk(),
        "scoring": scoring(files, args.live, set(args.without or [])),
        "rules": {"path": "proforma/scoring.json", "sha": sha(os.path.join(REPO, "proforma", "scoring.json")), "frozen": (rules or {}).get("frozen")},
    }


def comparable(r):
    r = copy.deepcopy(r or {})
    (r.get("run") or {}).pop("engineSha", None)   # a comment in engine.js changes no answer
    return r


def compare(base, now):
    """What differs from the baseline: each lot's winner first, then any other section."""
    if base is None:
        return ["no baseline: run python3 tools/replay.py --freeze"]
    base, now = comparable(base), comparable(now)
    out = []
    B = {q["key"]: q for q in base.get("lots", [])}
    for q in now.get("lots", []):
        b = B.pop(q["key"], None)
        if b is None:
            out.append(f"{q['key']}: new lot")
        elif b != q:
            w0, w1 = (b.get("leading") or {}), (q.get("leading") or {})
            pick = lambda w: f"{w.get('type')}/{w.get('tenure')}/{w.get('prog')} {w.get('units')} homes at {w.get('margin')}" if w else b.get("skip")
            out.append(f"{q['key']}: {pick(w0)} -> {pick(w1)}" if w0 != w1 else f"{q['key']}: same winner, other numbers changed")
    out += [f"{k}: lot dropped" for k in B]
    out += [f"{k} changed" for k in sorted(set(base) | set(now)) if k != "lots" and base.get(k) != now.get(k)]
    return out


def money(x):
    return "" if x is None else f"${x / 1e6:.2f}M" if abs(x) >= 1e6 else f"${x / 1e3:.0f}k"


def table(r):
    lines = [f"Replay {r['run']['today']}, {r['run']['inputs']}; engine {r['run']['engineSha']}; missing: {', '.join(r['run']['missing']) or 'none'}"]
    for q in r["lots"]:
        if q.get("skip"):
            lines.append(f"  {q['key']:<34} no design: {q['skip']}")
            continue
        b, o = q["leading"], q.get("alternative")
        lines.append(f"  {q['key']:<34} {b['type']}/{b['tenure']}/{b['prog']} {b['units']} homes, beds {b['beds']}, {b['stalls']} stalls, "
                     f"margin {b['margin']:.1%} vs {b['target']:.0%}, land up to {money(b['maxLand'])}; tested {q['tested']}"
                     + (f"; alt {o['type']}/{o['tenure']} {o['units']} at {o['margin']:.1%}" if o else "; no alternative"))
    lines.append(f"Register: engine read {len(r['register']['engineRead'])} evidence ids; not in register: {', '.join(r['register']['readNotInRegister']) or 'none'}")
    lines.append("Scoring: " + "; ".join(f"{k} {v['state']}" + (f" {v['value']}" if v.get("value") is not None else "") for k, v in r["scoring"].items()))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--decisions", action="store_true", help="offline Session 4 comparison as JSON")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--freeze", action="store_true")
    ap.add_argument("--without", action="append", choices=sorted(FILES) + sorted(REPORTS))
    args = ap.parse_args()
    if args.decisions:
        if args.freeze or args.check or args.live:
            ap.error("--decisions uses frozen inputs only and never rewrites the baseline")
        files = inputs(False, set(args.without or []))
        out = engine(files, load(LOTS)["lots"], TODAY, decisions=True)
        print(json.dumps(out, indent=1))
        return
    if args.freeze:
        freeze()
        r = report(argparse.Namespace(live=False, without=None))
        with open(BASELINE, "w") as f:
            json.dump(r, f, indent=1, sort_keys=True)
            f.write("\n")
        print(table(r))
        return
    r = report(args)
    if args.check:
        diffs = compare(load(BASELINE), json.loads(json.dumps(r, sort_keys=True)))
        print("matches the frozen baseline" if not diffs else "DIFFERS from tests/fixtures/replay/baseline.json:\n  " + "\n  ".join(diffs)
              + "\nIf the change is meant, run python3 tools/replay.py --freeze and list the changed winners in the PR.")
        sys.exit(1 if diffs else 0)
    print(json.dumps(r, indent=1, sort_keys=True) if args.json else table(r))


if __name__ == "__main__":
    main()
