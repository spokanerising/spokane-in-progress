"""The reader's model settings (issue 396, PR 7): numbers the engine reads straight from data/proforma.json that a
reader can now type over in the spreadsheet (TUNE in proforma/engine.js).
- each setting's default is the data's own figure, and typing that same figure changes nothing
- typing another figure moves the answer, the parking, the demand checks, the buyers or the stress test somewhere
- the data as loaded is never changed, and a setting never leaks into a scenario that didn't set it
- every setting is a field in the spreadsheet, and its register row (proforma/assumptions.json) names it"""
import json, os, re, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO, HERE

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

ENGINE = os.path.join(REPO, "proforma", "engine.js")
GOLDEN = os.path.join(HERE, "fixtures", "proforma-golden.json")
DATA = os.path.join(REPO, "data", "proforma.json")

JS = r"""
const E = require(process.argv[2]), G = require(process.argv[3]), RAW = require(process.argv[4]);
const out = [], check = (ok, msg) => out.push([!!ok, msg]);
const before = JSON.stringify(RAW);
// A made-up tract and nearby sales, so the demand fit, cars and buyers have something to work on.
const tract = { name: "test", carsRent: [80, 300, 250, 120, 30, 20], carsRentMoe: [20, 40, 40, 30, 15, 10], carsOwn: [10, 150, 400, 250, 80, 40], carsOwnMoe: [5, 30, 40, 30, 20, 10],
  bedsRent: [40, 120, 200, 150, 40, 20] };
const sales = { from: "2025-12", to: "2026-11", newSince: 2021, rows: [] };
const ctxOf = (L) => {
  const ll = [-117.4, 47.65];
  if (!sales.rows.length) for (let i = 0; i < 40; i++) sales.rows.push([ll[0] + (i % 7) * 0.001, ll[1] + (i % 5) * 0.001, 300000 + i * 9000, ["h", "s", "c"][i % 3], 0, i % 4 === 0]);
  const snap = Object.assign(E.snapshot({ proforma: RAW, rates: null, market: L.market, benefits: null }, "2026-12-18"), { sales });
  return { snap, site: Object.assign({ P: L.P, ll, tract }, L.lot) };
};
const designs = [];
for (const L of Object.values(G.lots)) {
  const ctx = ctxOf(L);
  for (const r of L.runs) designs.push([E.settle(JSON.parse(JSON.stringify(Object.assign({}, r.sc, { ov: {} }))), ctx), ctx]);
  for (const [type, where, tenure] of [["walk", "tuck", "rent"], ["walk", "under", "rent"], ["pod", "podium", "rent"], ["walk", "surface", "sell"], ["town", "garage2", "sell"], ["town", "garage1", "rent"], ["town", "pad", "sell"], ["four", "surface", "rent"]]) {
    try {
      const sc = E.pickType({ ov: {}, park: { per: 1, count: null, where } }, type, ctx);
      if (!sc) continue;
      sc.tenure = tenure; sc.park = { per: 1, count: null, where };
      designs.push([E.settle(sc, ctx), ctx]);
    } catch (e) { /* a type this lot can't take */ }
  }
  const pod = E.pickType({ ov: {}, park: { per: 0, count: null, where: "surface" } }, "pod", ctx);
  if (pod && E.retailOk(pod, ctx)) designs.push([E.settle(Object.assign(pod, { ground: "retail" }), ctx), ctx]);
}
check(designs.length >= 20, `test designs: ${designs.length}`);
// What each kind of setting can move: buyers and the stress test are slow, so only their own settings look at them.
const print = (sc, ctx, k) => {
  const m = E.evaluate(sc, ctx);
  if (/^buy/.test(k)) return JSON.stringify([m, E.buyers(sc, ctx)], (x, v) => (x === "rateLive" || x === "week" ? undefined : v));   // a typed rate is the reader's, not the survey's
  if (/^st[A-Z]/.test(k)) { const s = E.stress(sc, ctx); return JSON.stringify([m, s, E.verdict(sc, ctx, m, s)]); }
  return JSON.stringify([m, E.bounds(sc, ctx), E.parking(sc, ctx), E.fit(sc, ctx), E.demand(sc, ctx)]);
};
const at = (sc, ov) => Object.assign({}, sc, { ov });
for (const k of E.TUNE.map((x) => x[0])) {
  let applies = 0, same = true, moved = false, leak = false;
  for (const [sc, ctx] of designs) {
    const d = E.defaults(sc, ctx);
    if (typeof d[k] !== "number") continue;
    if (++applies > 3 && moved) break;
    const base = print(sc, ctx, k);
    if (applies <= 2 && print(at(sc, { [k]: d[k] }), ctx, k) !== base) same = false;
    if (moved) continue;
    for (const f of [0.5, 1.6]) {
      const v = k === "buyRate" ? d[k] + 0.02 : /^(bath|pkLevels|townRow|pkRampMin|densFrom|stMonths)/.test(k) ? Math.max(1, Math.round(d[k] * f + (f > 1 ? 1 : -1))) : d[k] * f;
      if (print(at(sc, { [k]: v }), ctx, k) === base) continue;
      moved = true;
      leak = print(sc, E.tuneCtx(at(sc, { [k]: v }), ctx), k) !== base;   // a context tuned for one scenario, used for another without the setting
      break;
    }
  }
  check(applies > 0, `${k}: applies to some test design`);
  check(same, `${k}: typing the default changes nothing`);
  check(moved, `${k}: typing another figure moves something`);
  check(!leak, `${k}: a scenario without the setting is priced on the data's own figure`);
}
check(JSON.stringify(RAW) === before, "the data as loaded is never changed");
console.log(JSON.stringify({ out, tune: E.TUNE.map((x) => [x[0], x[1]]) }));
"""
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "check.js")
    open(path, "w").write(JS)
    r = subprocess.run(["node", path, ENGINE, GOLDEN, DATA], capture_output=True, text=True)
if r.returncode:
    raise AssertionError(r.stderr)
res = json.loads(r.stdout.strip().splitlines()[-1])
fails = [m for ok_, m in res["out"] if not ok_]
check(not fails, "; ".join(fails[:8]))
ok += len(res["out"]) - 1

# Each setting is a field in the spreadsheet, and its register row names it with the same path.
JSF = open(os.path.join(REPO, "proforma.js"), encoding="utf-8").read()
block = JSF[JSF.index("const FIELDS = ["):JSF.index("const isPct")]
FIELDS = set(re.findall(r'\["(\w+)", "', block))
A = json.load(open(os.path.join(REPO, "proforma", "assumptions.json")))
named = {r["field"]: r["path"] for r in A["rows"] if "field" in r}
for k, path in res["tune"]:
    check(k in FIELDS, f"{k}: a field in the spreadsheet")
    reg = re.sub(r"\.\d+$", "[]", path.replace(".[type].", "[*]."))
    if k in named:
        check(named[k] == reg or (k == "buyRate" and named[k] == "buyers.rateSpread"), f"{k}: its register row is {reg}, not {named[k]}")
    else:
        check(re.search(r"[1-9]$", k) and any(r.get("field", "")[:-1] == k[:-1] for r in A["rows"]), f"{k}: named by a register row")

print(f"test_atlas_settings: {ok} checks passed ({len(res['tune'])} settings)")
