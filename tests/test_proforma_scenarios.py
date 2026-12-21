"""Plan 3 of the Development Atlas (issue 329): scenarios, sensitivity and Monte Carlo, on the engine alone.
- step 1, a frozen baseline: each fixture lot's winner, margin and count, priced with the golden data, so a later
  change in the winner shows up here and must be explained in its pull request. Lots: a small residential lot, a
  townhome site, a corridor apartment site, a downtown high-rise site (made from the corridor lot), a lot too small
  for anything, and one where a smaller building of the same kind beats a larger one.
- step 2, sensitivity: each bar reproduces when its numbers are typed in by hand; biggest swing first.
- step 3, named scenarios: each reruns the whole model, and typing its numbers reproduces it.
- step 5, Monte Carlo: zero-width ranges give the single answer exactly; the same seed gives the same result in any
  order; a number the reader typed stays fixed; percentiles, target ties and losses check by hand.
- nothing changes the scenario it is given."""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO, HERE

ENGINE = os.path.join(REPO, "proforma", "engine.js")
GOLDEN = os.path.join(HERE, "fixtures", "proforma-golden.json")

JS = r"""
const E = require(process.argv[2]), G = require(process.argv[3]);
const out = [], check = (ok, msg) => out.push([!!ok, msg]);
const ctxOf = (L, P, D) => ({ snap: { D: D || G.D, market: L.market, rents: L.rents }, site: Object.assign({ P: P || L.P }, L.lot) });
const start = (L) => Object.assign({}, L.runs[0].sc, { ov: {} });
const r3 = (v) => Math.round(v * 1000) / 1000;

// 1. The baseline (Dec 14, 2026, golden data; Dec 15: +16 designs each, parking tried on the best eight, issue 381;
// +2 for a pad and a one-car garage on the best townhomes, PR B).
// [lot, designs tested, winner type, tenure, program, homes, margin]
const BASE = [["b2418", 152, "town", "rent", "mfte8", 4, 0.123], ["b2318", 174, "town", "sell", "market", 40, 0.008], ["b2411", 171, "walk", "rent", "mfte8", 60, 0.086]];
for (const [id, n, type, tenure, prog, units, margin] of BASE) {
  const L = G.lots[id], list = E.search(start(L), ctxOf(L)), b = E.pick(list).best;
  check(list.length === n && b.id === type && b.tenure === tenure && b.prog === prog && b.units === units && r3(b.margin) === margin,
    `${id}: ${n} designs, best ${type}/${tenure}/${prog} ${units} homes at ${margin} (now ${list.length}, ${b.id}/${b.tenure}/${b.prog} ${b.units} at ${r3(b.margin)})`);
}
const L2 = G.lots.b2418, small = E.search(start(L2), ctxOf(L2)).filter((o) => !o.short && !o.cond && o.id === "walk" && o.tenure === "rent" && o.prog === "mfte8");
const s18 = small.find((o) => o.units === 18), bigger = small.filter((o) => o.units > 18);
check(s18 && bigger.some((o) => o.margin < s18.margin), `b2418: more homes can cut the margin: 18 walk-up apartments beat a larger walk-up (${s18 && r3(s18.margin)} vs ${bigger.map((o) => r3(o.margin))})`);
const L3 = G.lots.b2411, dtP = Object.assign({}, L3.P, { fam: "dt", limitFt: null, floors: 30, floorAreaSqFt: L3.P.footprintSqFt * 30 });
const dt = E.search(start(L3), ctxOf(L3, dtP));
check(dt.some((o) => o.id === "high") && !E.search(start(L3), ctxOf(L3)).some((o) => o.id === "high"), `downtown: high-rises are tested (${dt.filter((o) => o.id === "high").length}), and only downtown`);
const tiny = Object.assign({}, L2.P, { lotSqFt: 300, footprintSqFt: 200, floorAreaSqFt: 400, floors: 1, limitFt: 12 });
check(E.pick(E.search(start(L2), ctxOf(L2, tiny))) === null, "a lot too small for anything: no pick");

// 2-3. Sensitivity and scenarios reproduce by hand, through the whole model.
const ctx = ctxOf(L3), sc = E.settle(E.pick(E.search(start(L3), ctx)).best.scenario, ctx), frozen = JSON.stringify(sc);
const by = (ov) => E.marginOf(Object.assign({}, sc, { ov: Object.assign({}, sc.ov, ov) }), ctx);
const w = E.swings(sc, ctx);
check(w.length === 6 && w.every((x, i) => i === 0 || x.swing <= w[i - 1].swing), `six bars for a rental, biggest first (${w.map((x) => x.key)})`);
check(w.every((x) => by(x.low.ov) === x.low.margin && by(x.high.ov) === x.high.margin), "each bar reproduces when its numbers are typed in");
check(w.find((x) => x.key === "cost").high.margin < w[0].base && w.find((x) => x.key === "price").high.margin > w[0].base, "costs up hurt; prices up help");
const sell = E.settle(Object.assign({}, sc, { tenure: "sell", prog: "market" }), ctx);
check(!E.swings(sell, ctx).some((x) => x.key === "cap"), "homes for sale have no cap-rate bar");
for (const k of ["downturn", "upturn", "slow", "rates"]) {
  const s = E.scenario(sc, ctx, k);
  check(by(s.ov) === s.m.margin && Object.keys(s.ov).length, `${k}: typing its numbers reproduces it (${r3(s.m.margin)})`);
}
const dn = E.scenario(sc, ctx, "downturn"), a = E.assumptions(sc, ctx);
check(dn.m.margin < E.marginOf(sc, ctx) && E.scenario(sc, ctx, "upturn").m.margin > E.marginOf(sc, ctx), "a downturn hurts, an upturn helps");
const hiRate = a.rgRateHi, follow = a.rgCapFollow;
check(Math.abs(dn.ov.rate - a.rate - hiRate) < 1e-12 && Math.abs(dn.ov.perm - a.perm - hiRate) < 1e-12 && Math.abs(dn.ov.cap - a.cap - hiRate * follow) < 1e-12, "linked rates: both loans move together and the cap rate follows");
check(Math.abs(dn.ov.cost - a.cost * (1 + a.rgCostHi)) < 1e-9 && E.scenario(sc, ctx, "upturn").ov.cost === a.cost * (1 + a.rgCostLo), "a downturn takes each driver to its bad end, an upturn to its good end");
check(E.scenario(sc, ctx, "x", { cost: 0.2 }).m.margin === by({ cost: a.cost * 1.2 }), "a reader's own sizes");

// 5. Monte Carlo.
const zero = { ranges: { cost: [0, 0], price: [0, 0], build: [0, 0], lease: [0, 0], rate: [0, 0], cap: [0, 0] } };
const zc = ctxOf(L3, null, Object.assign({}, G.D, { uncertainty: zero })), z = E.simulate(sc, zc, E.draws(zc, 20));
const zov = Object.fromEntries(Object.keys(E.UKIND).flatMap((k) => [`rg${k[0].toUpperCase()}${k.slice(1)}Lo`, `rg${k[0].toUpperCase()}${k.slice(1)}Hi`]).map((k) => [k, 0]));
const zr = E.simulate(Object.assign({}, sc, { ov: zov }), ctx, E.draws(ctx, 20, undefined, zov));
check(zr.p10 === E.marginOf(sc, ctx) && zr.p90 === zr.p10, "a reader who sets every range to zero gets the single answer");
check(z.n === 20 && z.p10 === E.marginOf(sc, ctx) && z.p90 === z.p10, "zero-width ranges give the single answer exactly");
const list = E.search(start(L3), ctx).filter((o) => !o.short && !o.cond).slice(0, 4);
const r1 = E.rank(list, ctx, { n: 200 }), r2 = E.rank(list.slice().reverse(), ctx, { n: 200 });
const key = (r) => JSON.stringify(r.rows.map((x) => [x.o.id, x.o.units, x.o.prog, x.o.size, x.o.floors, x.met, x.lost, x.p10, x.p50, x.p90]));
check(key(r1) === key(r2) && r1.rows.length === 4, "the same seed gives the same result in any order");
check(JSON.stringify(E.draws(ctx, 50)) === JSON.stringify(E.draws(ctx, 50)) && JSON.stringify(E.draws(ctx, 50, 1)) !== JSON.stringify(E.draws(ctx, 50)), "draws repeat by seed and change with it");
check(r1.rows.every((x, i) => i === 0 || x.met < r1.rows[i - 1].met || (x.met === r1.rows[i - 1].met && x.p10 <= r1.rows[i - 1].p10)), "ranked by draws meeting the target, then by the 10th percentile");
const ds = E.draws(ctx, 300), mine = Object.assign({}, sc, { ov: { cost: a.cost } });
const noCost = ctxOf(L3, null, Object.assign({}, G.D, { uncertainty: { ranges: Object.assign({}, E.unc(ctx).ranges, { cost: [0, 0] }) } }));
check(JSON.stringify(E.simulate(mine, ctx, ds)) === JSON.stringify(E.simulate(sc, noCost, E.draws(noCost, 300))), "a number the reader typed stays fixed");
// By hand: five draws that move only cost, at known sizes; margin falls as cost rises.
const hand = [-0.1, -0.05, 0, 0.05, 0.1].map((c) => ({ cost: c })), H = E.simulate(sc, ctx, hand), ms = hand.map((d) => by({ cost: a.cost * (1 + d.cost) }));
check(H.n === 5 && H.p50 === ms[2] && Math.abs(H.p10 - (ms[4] + (ms[3] - ms[4]) * 0.4)) < 1e-12, "percentiles check by hand");
check(H.met === ms.filter((m) => m >= a.margin).length && H.lost === hand.filter((d) => E.evaluate(Object.assign({}, sc, { ov: { cost: a.cost * (1 + d.cost) } }), ctx).profit < 0).length, "draws meeting the target (ties count) and losing money");
const tie = E.simulate(Object.assign({}, sc, { ov: { margin: E.marginOf(sc, ctx) } }), ctx, [{}]);
check(tie.met === 1, "a draw landing exactly on the target meets it");
check(JSON.stringify(sc) === frozen, "nothing changes the scenario it is given");

// 5b. The demand check: renters nearby mostly in one- and two-bedroom homes (made up), and the ZIP code's pipeline.
const tract = { name: "Census tract 31", bedsRent: [130, 470, 410, 90, 20, 0], carsRent: [80, 715, 378, 27, 19, 0], carsRentMoe: [72, 335, 177, 40, 30, 19] };
const dctx = (perf) => ({ snap: { D: G.D, market: L2.market, rents: L2.rents, perf }, site: Object.assign({ P: L2.P, tract }, L2.lot, { zip: "99203" }) });
const dc = dctx({ "99203": { pipelineHomes: 60, renters: 2160, households: 8842 } });
const studios = E.settle(Object.assign(start(L2), { type: "walk", tenure: "rent", prog: "market", size: 450, units: 1e6, floors: 4 }), dc);
const ds1 = E.demand(studios, dc);
check(ds1.beds.top === 0 && ds1.beds.s === "miss" && ds1.miss, `mostly studios where 12% of renter homes are studios: set aside (${ds1.beds.s})`);
const mixed = Object.assign({}, studios, { size: 720, mix: E.localMix(dc, studios.units) }), dm = E.demand(E.settle(mixed, dc), dc);
check(dm.beds.s === "ok" && !dm.miss && E.localMix(dc, 10).reduce((x, y) => x + y, 0) === 10, `mixed like the tract's renter homes: fits (${E.localMix(dc, 10)})`);
check(dm.market.s === "ok" && E.demand(studios, dctx({ "99203": { pipelineHomes: 600, renters: 2160 } })).market.s === "miss", "room in the market: a ZIP code already full of new homes sets it aside");
check(dm.park && dm.park.s === "watch", "no parking where renters own cars: worth a look, never set aside");
// Parking builders plan (issue 381; proforma/sepa-plans.json): market-rate rentals of 20+ homes outside downtown.
const PL = JSON.parse(require("fs").readFileSync(require("path").join(require("path").dirname(process.argv[2]), "sepa-plans.json"), "utf8")).plans;
const LIVE = JSON.parse(require("fs").readFileSync("data/proforma.json", "utf8")), floor = LIVE.demand.parkPlan, from = LIVE.demand.parkPlanHomes;
const held = PL.filter((p) => p.kind === "market" && !p.downtown);
check(held.length >= 10 && held.every((p) => p.parking / p.homes >= floor && p.homes >= from), "every market-rate checklist outside downtown clears the parking limit, and none is smaller than the buildings held to it");
const parkOf = (units, per, more, fam) => { const c = Object.assign({}, dc, { snap: Object.assign({}, dc.snap, { D: Object.assign({}, G.D, { parking: LIVE.parking, demand: LIVE.demand }) }), site: Object.assign({}, dc.site, { P: Object.assign({}, dc.site.P, { lotSqFt: 1e6 }, fam ? { fam } : {}) }) });
  return E.demand(Object.assign({}, mixed, { units, mix: null, park: { per, count: null, where: "surface" } }, more), c).park; };
check(parkOf(24, 0).s === "miss" && parkOf(24, 0).plan === floor && parkOf(24, floor).s !== "miss", "24 rentals with no parking are set aside; with half a space each they aren't");
check(!parkOf(19, 0).plan && !parkOf(24, 0, { prog: "lihtc" }).plan && !parkOf(24, 0, null, "dt").plan, "small, tax-credit and downtown buildings aren't held to it");
const bare = E.demand(studios, { snap: { D: G.D, market: L2.market, rents: L2.rents }, site: Object.assign({ P: L2.P }, L2.lot) });
check(!bare.beds && !bare.market && !bare.park && !bare.miss, "without the tract or pipeline data, those checks don't show and nothing is set aside");
const found2 = E.search(start(L2), dc), loc = found2.filter((o) => o.mix);
check(loc.length > 0 && loc.every((o) => o.tenure === "rent" && o.mix.reduce((x, y) => x + y, 0) === o.units), `the search adds homes mixed like the tract's renters (${loc.length})`);
const fl = E.fitList(found2.slice(0, 40), dc);
check(fl.aside.every((o) => o.demand.miss) && fl.fit.every((o) => !o.demand.miss) && fl.fit.length + fl.aside.length === 40, `fit and set aside split the list (${fl.fit.length} and ${fl.aside.length})`);

console.log(JSON.stringify(out));
"""

with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "check.js")
    open(path, "w").write(JS)
    r = subprocess.run(["node", path, ENGINE, GOLDEN], capture_output=True, text=True)
if r.returncode:
    raise AssertionError(r.stderr)
res = json.loads(r.stdout.strip().splitlines()[-1])
fails = [m for ok_, m in res if not ok_]
if fails:
    raise AssertionError(f"{len(fails)} of {len(res)} failed:\n" + "\n".join(fails))
print(f"test_proforma_scenarios: {len(res)} checks passed")
