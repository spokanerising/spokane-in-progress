"""Joining neighboring lots on the Development Atlas (atlas-combine.js, issue 331, step 2), no page:
- parity: the page's copy of the zoning envelope gives the same answer as capacity.py on all
  177 South Perry lots, and on every pair of neighboring lots there joined into one site
- joining: shared lot lines found (partial, a few centimetres apart, across tiles); corner touches,
  street gaps, overlaps, a wrapped-around lot, mixed zones and a broken chain refused with a reason
- two side-by-side lots lose the setbacks between them only when joined; an L and a T come out whole
- the joined site is checked by its own size: over 2 acres in R1 is left out, as capacity.py does."""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO, HERE
sys.path.insert(0, REPO)
import capacity as cap
import zoning_rules as zr

JSF = os.path.join(REPO, "atlas-combine.js")
D = zr.load()
FT, SQFT = cap.FT, cap.SQFT
ok = 0


def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1


def node(script, payload):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as h:
        json.dump(payload, h)
    try:
        r = subprocess.run(["node", "-e", script, JSF, h.name], capture_output=True, text=True, timeout=120)
    finally:
        os.unlink(h.name)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout)


# ---- South Perry: the same lots through both copies ---------------------------------------
F = json.load(open(os.path.join(HERE, "fixtures", "capacity-south-perry.json")))
ox, oy = cap.to_m(*F["origin"])


def dec(a):
    pts = [(a[0], a[1])]
    for i in range(2, len(a), 2):
        pts.append((pts[-1][0] + a[i], pts[-1][1] + a[i + 1]))
    return [(ox + x, oy + y) for x, y in pts]


center = lambda label: "NC" if label.startswith("CC") else ""   # noqa: E731
lots = [{"id": p[0], "label": p[2], "ring": cap.ccw(dec(p[3]))} for p in F["parcels"]]
lots = [L for L in lots if len(L["ring"]) >= 3 and cap.area(L["ring"]) >= 1]
zones = [{"label": L["label"], "center": center(L["label"]), "rings": [L["ring"]]} for L in lots]
py = {r["id"]: r for r in cap.compute([{"id": L["id"], "ring": L["ring"]} for L in lots], zones, [], [], D)}

# Neighboring pairs in the same zone, joined in Python: the reference answer.
pairs = []
for i in range(len(lots)):
    for j in range(i + 1, len(lots)):
        A, B = lots[i], lots[j]
        a, b = cap.bbox(A["ring"]), cap.bbox(B["ring"])
        if a[0] > b[2] + 1 or b[0] > a[2] + 1 or a[1] > b[3] + 1 or b[1] > a[3] + 1 or A["label"] != B["label"]:
            continue
        rings, shared = cap.merge_lots([A["ring"], B["ring"]])
        if shared.get((0, 1), 0) >= 1 and len(rings) == 1:
            pairs.append((i, j, rings[0]))
check(len(pairs) >= 100, f"South Perry has plenty of neighboring pairs to join: {len(pairs)}")
ref = []
for i, j, ring in pairs:
    rest = [L for k, L in enumerate(lots) if k not in (i, j)]
    merged = {"id": "J", "ring": ring}
    z = [{"label": L["label"], "center": center(L["label"]), "rings": [L["ring"]]} for L in rest] + \
        [{"label": lots[i]["label"], "center": center(lots[i]["label"]), "rings": [ring]}]
    rec = next(r for r in cap.compute([{"id": L["id"], "ring": L["ring"]} for L in rest] + [merged], z, [], [], D) if r["id"] == "J")
    ref.append(rec)

JS = r"""
const C = require(process.argv[1]), IN = require(process.argv[2]);
const lots = IN.lots, D = IN.rules, out = { one: {}, pairs: [] };
const zone = (L) => C.parse(L.label)[0];
const nearOf = (skip) => lots.filter((_, k) => !skip.includes(k)).map((L) => ({ ring: L.ring, zone: zone(L) }));
const strip = (e) => e && { floorAreaSqFt: e.floorAreaSqFt, footprintSqFt: e.footprintSqFt, floors: e.floors, homes: e.homes,
  setbacksFt: e.setbacksFt, stepIn: e.stepIn, stepDown: e.stepDown, lotSqFt: e.lotSqFt, blocks: e.blocks.length };
lots.forEach((L, k) => {
  const rules = C.resolve(L.label, L.label.startsWith("CC") ? "NC" : "", D);
  if (!rules || rules.modeled === false) return;
  out.one[L.id] = strip(C.envelope({ ring: L.ring }, nearOf([k]), rules, D, false));
});
for (const [i, j] of IN.pairs) {
  const m = C.mergeLots([lots[i].ring, lots[j].ring]);
  const L = lots[i], rules = C.resolve(L.label, L.label.startsWith("CC") ? "NC" : "", D);
  out.pairs.push({ n: m.rings.length, shared: m.shared.get("0|1") || 0,
                   env: rules && rules.modeled !== false ? strip(C.envelope({ ring: m.rings[0] }, nearOf([i, j]), rules, D, false)) : null });
}
process.stdout.write(JSON.stringify(out));
"""
J = node(JS, {"lots": lots, "rules": D, "pairs": [[i, j] for i, j, _ in pairs]})


def same(p, j, what):
    if "floorAreaSqFt" not in p:
        return
    check(j is not None, f"{what}: modeled on the page too")
    for k in ("floors", "homes", "setbacksFt", "stepIn", "stepDown", "lotSqFt"):
        check(p[k] == j[k] or (k == "homes" and p[k] and j[k] and all(abs(x - y) <= 1 for x, y in zip(p[k], j[k]))),
              f"{what}: {k} {p[k]} vs {j[k]}")
    for k in ("floorAreaSqFt", "footprintSqFt"):
        check(abs(p[k] - j[k]) <= max(2, 0.002 * p[k]), f"{what}: {k} {p[k]} vs {j[k]}")


n = 0
for L in lots:
    p = py[L["id"]]
    if "floorAreaSqFt" in p:
        same(p, J["one"].get(L["id"]), L["id"])
        n += 1
check(n >= 170, f"every modeled South Perry lot agrees: {n}")
for (i, j, ring), p, got in zip(pairs, ref, J["pairs"]):
    what = f"{lots[i]['id']}+{lots[j]['id']}"
    check(got["n"] == 1, f"{what}: one outline on the page too")
    _, sh = cap.merge_lots([lots[i]["ring"], lots[j]["ring"]])
    check(abs(got["shared"] - sh[(0, 1)]) < 0.01, f"{what}: same shared lot line")
    same(p, got["env"], what)
gain = sum(1 for (i, j, _), p in zip(pairs, ref) if "floorAreaSqFt" in p and "floorAreaSqFt" in py[lots[i]["id"]] and "floorAreaSqFt" in py[lots[j]["id"]]
           and p["floorAreaSqFt"] > py[lots[i]["id"]]["floorAreaSqFt"] + py[lots[j]["id"]]["floorAreaSqFt"])
check(gain >= len(pairs) // 3, f"joining usually adds room (the setbacks between lots go): {gain} of {len(pairs)} pairs")

# ---- joining, refusing, and what changes: hand-built lots in lng/lat ------------------------
X0, Y0 = -117.40, 47.65


def lot(id_, x, y, w, h, label="R1", **kw):
    """A w x h foot lot, lower-left corner x, y feet from a fixed point, as the page holds it (lng/lat)."""
    ring = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    return dict({"id": id_, "label": label, "ringLL": [[X0 + px * FT / cap.M_LNG, Y0 + py_ * FT / cap.M_LAT] for px, py_ in ring]}, **kw)


def poly(id_, pts, label="R1", **kw):
    pts = list(pts) + [pts[0]]
    return dict({"id": id_, "label": label, "ringLL": [[X0 + px * FT / cap.M_LNG, Y0 + py_ * FT / cap.M_LAT] for px, py_ in pts]}, **kw)


A, B = lot("A", 0, 0, 50, 140), lot("B", 50, 0, 50, 140)
CASES = {
    "pair0": [A, B],
    "reversed": [A, dict(B, ringLL=B["ringLL"][::-1])],
    "nudged": [A, dict(B, ringLL=[[p[0] + 1e-6, p[1] - 1e-6] for p in B["ringLL"]])],   # another tile's rounding: ~10 cm
    "partial": [A, lot("P", 50, 40, 60, 140)],
    "L": [A, B, lot("C", 0, 140, 50, 100)],
    "T": [lot("T1", 0, 0, 150, 60), lot("T2", 50, 60, 50, 100)],
    "corner": [A, lot("K", 50, 140, 50, 140)],
    "street": [A, lot("S", 70, 0, 50, 140)],
    "chain": [A, lot("C3", 100, 0, 50, 140)],   # A and the third lot without the one between
    "mixed": [A, lot("M", 50, 0, 50, 140, "RMF")],
    "overlap": [A, lot("O", 40, 0, 50, 140)],
    "ring": [lot("W1", 0, 0, 150, 50), lot("W2", 0, 50, 50, 50), lot("W3", 100, 50, 50, 50), lot("W4", 0, 100, 150, 50)],
    "skip": [A, lot("Z", 50, 0, 50, 140, skip="zone not modeled")],
    "one": [A],
    "seven": [lot(f"s{i}", 50 * i, 0, 50, 140) for i in range(7)],
    "big": [lot("G1", 0, 0, 200, 250), lot("G2", 200, 0, 200, 250)],   # 2.3 acres of R1 together, 1.15 each
}
# A block: a lot either side of A and B, and a row behind, so each lot has a front, two sides and a rear.
ROW = [lot("N1", -50, 0, 50, 140), lot("N2", 100, 0, 50, 140)] + [lot(f"b{i}", -50 + 50 * i, 140, 50, 140) for i in range(4)]
NEAR = [lot("C", 0, 140, 50, 100), lot("C3", 100, 0, 50, 140), lot("W5", 50, 50, 50, 50)]
JS2 = r"""
const C = require(process.argv[1]), IN = require(process.argv[2]), out = {};
for (const [k, lots] of Object.entries(IN.cases)) {
  const r = C.combine(lots, lots.concat(IN.near), IN.rules);
  out[k] = r.ok ? { ok: true, s: Object.assign({}, r.site, { blocks: r.site.blocks.length }) } : r;
}
for (const L of IN.single.slice(0, 2)) {
  const rules = C.resolve(L.label, "", IN.rules);
  out["single-" + L.id] = C.envelope({ ring: C.ccw(L.ringLL.map(C.toM)) }, IN.single.filter((o) => o !== L).map((o) => ({ ring: C.ccw(o.ringLL.map(C.toM)), zone: C.parse(o.label)[0] })), rules, IN.rules, false);
}
process.stdout.write(JSON.stringify(out));
"""
R = node(JS2, {"cases": CASES, "near": NEAR, "rules": D, "single": [A, B] + ROW})
R.update(node(JS2.replace("for (const L of IN.single)", "for (const L of [])"), {"cases": {"pair": [A, B]}, "near": ROW, "rules": D, "single": []}))

pair, sa, sb = R["pair"], R["single-A"], R["single-B"]
check(pair["ok"] and abs(pair["s"]["lotSqFt"] - 14000) <= 3, f"two 50 x 140 lots join into 14,000 sq ft: {pair}")
check(pair["s"]["sharedFt"] == 140, "they share 140 ft of lot line")
check(sa["setbacksFt"]["side"] == 5 and pair["s"]["setbacksFt"]["side"] == 5, "R1 side setbacks: 5 ft on each lot, 5 ft on the joined site's outside")
check(pair["s"]["footprintSqFt"] == sa["footprintSqFt"] + sb["footprintSqFt"], "R1's 65% coverage caps the ground floor either way")
check(pair["s"]["floorAreaSqFt"] > 1.05 * (sa["floorAreaSqFt"] + sb["floorAreaSqFt"]),
      "joined, the side yards and angled planes between them go, so more floor area fits upstairs")
check(len(pair["s"]["ringLL"]) == 5, "the joined outline is a plain rectangle again (the shared line is gone)")
check(R["reversed"]["ok"] and R["reversed"]["s"]["floorAreaSqFt"] == R["pair0"]["s"]["floorAreaSqFt"], "a lot drawn clockwise joins the same")
check(R["nudged"]["ok"] and abs(R["nudged"]["s"]["floorAreaSqFt"] - R["pair0"]["s"]["floorAreaSqFt"]) <= 0.01 * R["pair0"]["s"]["floorAreaSqFt"],
      "a neighbor 10 cm off (another tile's rounding) still joins")
p = R["partial"]
check(p["ok"] and p["s"]["sharedFt"] == 100 and abs(p["s"]["lotSqFt"] - (7000 + 8400)) <= 3, "lots that share only part of a line join, outline kept concave")
check(R["L"]["ok"] and abs(R["L"]["s"]["lotSqFt"] - (14000 + 5000)) <= 3, "an L of three lots")
check(R["T"]["ok"] and abs(R["T"]["s"]["lotSqFt"] - (9000 + 5000)) <= 3, "a T junction")
check(not R["corner"]["ok"] and "corner" in R["corner"]["why"], "lots touching at a corner only: refused")
check(not R["street"]["ok"] and "street" in R["street"]["why"], "lots across a gap: refused")
check(not R["chain"]["ok"], "taking out the lot that joins two others breaks the chain: refused")
check(not R["mixed"]["ok"] and "different zones" in R["mixed"]["why"] and R["mixed"].get("ringLL"), "mixed zones: refused, outline still given")
check(not R["overlap"]["ok"] and "overlap" in R["overlap"]["why"], "overlapping lots: refused")
check(not R["ring"]["ok"] and "surround" in R["ring"]["why"], "lots wrapped round one that isn't picked: refused, never filled in")
check(not R["skip"]["ok"] and "isn't modeled" in R["skip"]["why"], "a lot the Atlas skips can't be joined")
check(not R["one"]["ok"] and not R["seven"]["ok"], "two to six lots")
check(not R["big"]["ok"] and "2 acres" in R["big"]["why"], "two R1 lots that pass 2 acres together are left out, as capacity.py does")

# Next to R1, an RMF site steps down; joined, the step-down is measured from the joined outline.
R1row = [lot(f"r{i}", 50 * i, 140, 50, 140) for i in range(4)]
M1, M2 = lot("M1", 0, 0, 100, 140, "RMF-40"), lot("M2", 100, 0, 100, 140, "RMF-40")
R = node(JS2.replace("for (const L of IN.single)", "for (const L of [])"), {"cases": {"rmf": [M1, M2]}, "near": R1row, "rules": D, "single": []})
s = R["rmf"]["s"]
check(R["rmf"]["ok"] and s["label"] == "RMF-40" and s["zoneName"], "the joined site keeps the zone's facts")
check(abs(s["lotSqFt"] - 28000) <= 3 and s["floors"] >= 3, f"28,000 sq ft of RMF joined: {s['floors']} floors")

# The monthly tiles carry what the page needs to rerun a lot's rules: its overlays and the zoning layer's center type.
packed = cap.pack({"id": "x", "ring": [(-117.4, 47.65), (-117.399, 47.65), (-117.399, 47.651)], "overlays": ["CC3"], "center": "DC"}, (-117.41, 47.66))
check(packed.get("overlays") == ["CC3"] and packed.get("center") == "DC", "tiles keep a lot's overlays and center type")

print(f"test_atlas_combine: {ok} checks passed")
