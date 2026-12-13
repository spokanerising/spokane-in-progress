"""The Atlas pro forma's engine on its own (proforma/engine.js, issue 320, step B), no page:
- it reproduces every frozen number from before the split (fixtures/proforma-golden.json)
- each option "Show it" loads scores exactly as ranked, with the reader's numbers kept
- "most it could pay for land" reruns the whole model and lands on the target
- missing or stale data falls back and says so; a missing fee map never means a zero fee
- it never changes the scenario it is given."""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO, HERE

ENGINE = os.path.join(REPO, "proforma", "engine.js")
GOLDEN = os.path.join(HERE, "fixtures", "proforma-golden.json")
DATA = os.path.join(REPO, "data", "proforma.json")

JS = r"""
const E = require(process.argv[2]), G = require(process.argv[3]), RAW = require(process.argv[4]);
const out = [];
const check = (ok, msg) => out.push([!!ok, msg]);
const close = (x, y, tol) => x === y || (x != null && y != null && Math.abs(x - y) <= tol * Math.max(1, Math.abs(y)));
const ctxOf = (L) => ({ snap: { D: G.D, market: L.market, rents: L.rents }, site: Object.assign({ P: L.P }, L.lot) });

// 1. Every frozen number, to a millionth.
let n = 0, bad = [];
for (const [id, L] of Object.entries(G.lots)) {
  const ctx = ctxOf(L);
  for (const r of L.runs) {
    const before = JSON.stringify(r.sc), m = E.evaluate(r.sc, ctx);
    for (const k of Object.keys(r.m)) { n++; if (!close(m[k], r.m[k], 1e-6)) bad.push(`${id} ${r.sc.type}/${r.sc.tenure}/${r.sc.prog} ${k}: ${m[k]} vs ${r.m[k]}`); }
    check(JSON.stringify(r.sc) === before, `${id}: evaluate leaves the scenario alone`);
  }
}
check(n > 300 && !bad.length, `golden: ${n} numbers match (${bad.slice(0, 5).join("; ")})`);

// 2. Options: each one's scenario scores as ranked; priced options first; the reader's numbers carry.
for (const [id, L] of Object.entries(G.lots)) {
  const ctx = ctxOf(L), sc = L.runs[0].sc;
  for (const ov of [{}, { land: 3000000 }, { cost: 260, margin: 0.1 }]) {
    const s = Object.assign({}, sc, { ov }), before = JSON.stringify(s), opts = E.options(s, ctx);
    check(JSON.stringify(s) === before, `${id}: options leaves the scenario alone`);
    const conds = opts.map((o) => !!o.cond);
    check(conds.every((c, i) => !i || c >= conds[i - 1]), `${id} ${JSON.stringify(ov)}: priced options first`);
    for (const o of opts) {
      const m = E.evaluate(E.settle(o.scenario, ctx), ctx);
      check(close(m.margin, o.margin, 1e-12), `${id} ${JSON.stringify(ov)}: ${o.id}/${o.tenure}/${o.prog} ranks at ${o.margin}, shows ${m.margin}`);
      if ("land" in ov) check(o.scenario.ov.land === 3000000, `${id}: your land price carries to ${o.id}`);
      if ("cost" in ov) check((o.scenario.ov.cost === 260) === (o.id === sc.type), `${id}: your building cost stays with ${sc.type} only (${o.id}: ${o.scenario.ov.cost})`);
      check(o.scenario.ov.margin === ov.margin, `${id}: your margin carries to ${o.id}`);
    }
  }
}

// 3. Most it could pay for land: put it back in, and the project makes its target exactly.
for (const [id, L] of Object.entries(G.lots)) {
  const ctx = ctxOf(L);
  for (const r of L.runs) {
    const m = E.evaluate(r.sc, ctx), goal = m.a.margin;
    if (m.maxLand > 0) {
      const again = E.evaluate(Object.assign({}, r.sc, { ov: Object.assign({}, r.sc.ov, { land: m.maxLand }) }), ctx);
      check(Math.abs(again.margin - goal) < 1e-4, `${id} ${r.sc.type}: at the most it could pay (${Math.round(m.maxLand)}), ${again.margin} against ${goal}`);
    } else {
      const free = E.evaluate(Object.assign({}, r.sc, { ov: Object.assign({}, r.sc.ov, { land: 0 }) }), ctx);
      check(free.margin < goal, `${id} ${r.sc.type}: "short even with free land" is true (${free.margin})`);
    }
  }
}

// 4. Loans: never past their share of cost; no loan, no interest.
for (const [id, L] of Object.entries(G.lots)) {
  const ctx = ctxOf(L);
  for (const r of L.runs) {
    const m = E.evaluate(r.sc, ctx);
    check(m.peakLoan <= m.a.ltc * m.tdc + 1, `${id} ${r.sc.type}: loan ${m.peakLoan} within ${m.a.ltc} of ${m.tdc}`);
    const z = E.evaluate(Object.assign({}, r.sc, { ov: Object.assign({}, r.sc.ov, { ltc: 0 }) }), ctx);
    check(z.peakLoan === 0 && z.interest === 0, `${id} ${r.sc.type}: no loan, no interest`);
  }
}

// 5. The data: this week's rates, fallbacks, and dates.
const today = "2026-12-13";
const rates = { fetched: "2026-12-12", sofr: 0.0415, sofrOn: "2026-12-10", t10: 0.0488, t10On: "2026-12-11" };
const L = G.lots.b2418, site = (snap) => Object.assign({ P: L.P }, L.lot), sc = L.runs[0].sc;
const full = E.snapshot({ proforma: RAW, rates, market: Object.assign({ fetched: "2026-12-12" }, L.market), benefits: null }, today);
const a = E.defaults(sc, { snap: full, site: site(full) });
check(close(a.rate, 0.0715, 1e-12) && close(a.perm, 0.0663, 1e-12), `Dec 12 rates: 7.15% and 6.63% (${a.rate}, ${a.perm})`);
check(full.prov.rates.live && full.prov.rates.observed === "2026-12-10" && !full.prov.rates.stale, `rates dated by the older of the two: ${JSON.stringify(full.prov.rates)}`);
check(full.prov.market.observed === "2026-10" && !full.prov.market.stale, `Zillow dated October: ${JSON.stringify(full.prov.market)}`);
check(!full.prov.growth.live && a.growth === RAW.defaults.growth, "no rent history: growth falls back to ours");
const old = E.snapshot({ proforma: RAW, rates, market: L.market, benefits: null }, "2027-03-01");
check(old.prov.rates.stale && old.prov.market.stale, "three months on with no refresh: both flagged old");
const none = E.snapshot({ proforma: RAW, rates: null, market: null, benefits: null }, today);
check(!none.prov.rates.live && none.D.rates.sofr === RAW.rates.sofr && !none.prov.market.live, "no rates or Zillow files: our own figures, marked");
const b = E.defaults(sc, { snap: none, site: site(none) });
check(b.rate === RAW.rates.sofr + RAW.rates.constructionSpread && b.rentHome > 0 && b.saleHome > 0, "no Zillow: rents and prices still set");
check(RAW.rates.live === undefined, "the snapshot never changes the file it was given");
check(E.snapshot({ proforma: null }, today) === null, "no proforma.json: no estimate");

// 6. One lot from its parcel and the map layers; a missing fee map is an estimate, never a zero fee.
const parcel = Object.assign({}, L.P);
const noLayers = E.site(parcel, { mfte: null, qct: null, tifs: null, zips: null }, full);
check(!noLayers.tifMapped && noLayers.tif && RAW.trafficFeePerHome.areas[noLayers.tif], `no fee map: area estimated (${noLayers.tif})`);
const s2 = E.settle(Object.assign({}, sc, { ov: {} }), { snap: full, site: noLayers });
check(E.defaults(s2, { snap: full, site: noLayers }).tif > 0, "no fee map: the fee is still charged");
check(noLayers.mfte === null && !noLayers.qct && noLayers.zip === null, "no layers: no MFTE area, tract, or ZIP claimed");

console.log(JSON.stringify(out));
"""

with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "check.js")
    open(path, "w").write(JS)
    r = subprocess.run(["node", path, ENGINE, GOLDEN, DATA], capture_output=True, text=True)
if r.returncode:
    raise AssertionError(r.stderr)
res = json.loads(r.stdout.strip().splitlines()[-1])
fails = [m for ok_, m in res if not ok_]
if fails:
    raise AssertionError(f"{len(fails)} of {len(res)} failed:\n" + "\n".join(fails[:20]))
print(f"test_proforma_engine: {len(res)} checks passed")
