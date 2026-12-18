const assert = require("node:assert/strict");
const E = require("../proforma/engine.js");
const read = name => require("./fixtures/replay/inputs/" + name + ".json");
const snap = E.snapshot({ proforma: read("proforma"), uw: read("uw-rents"), evidence: read("evidence"), sales: read("sales") }, "2026-12-17");
const lots = require("./fixtures/replay/lots.json").lots;
const ctx = { snap, site: E.site(lots.find(l => l.key === "817 S PERRY ST").p, {}, snap) };
const start = E.pickType({ ov: {} }, "walk", ctx);
const D = require("../proforma/decision.js");
const rows = E.search(start, ctx).filter(o => !o.short);
const candidates = D.finalists(start, ctx).designs;
for (const key of new Set(rows.filter(o => o.id !== "town").map(o => o.id + o.tenure))) {
  assert(candidates.some(o => o.type + o.tenure === key && E.parking(o, ctx).have > 0), key);
}

const locked = { type: "walk", tenure: "rent", prog: "market", units: 13, park: true };
const options = park => D.finalists({ ...start, park }, ctx, locked).designs;
assert.equal(options({ where: "surface", per: 0.5 }).length, 1);
assert.equal(E.parking(options({ where: "surface", per: 0.5 })[0], ctx).have, 7);
assert.equal(options({ where: "surface", count: 10000 }).length, 0);
const exact = options({ where: "surface", count: 12 })[0];
const paid = { ...exact, ov: { parkFee: 60, parkTake: 7 / 12, vac: 0.1 } };
const cash = D.financial(paid, ctx, false, true);
assert.equal(cash.monthlyParking, 420);
assert.equal(cash.collectedParking, 378);
assert.deepEqual(D.financial(paid, ctx, false, false), cash);
assert.equal(D.financial(exact, ctx, false, false).monthlyParking, 0);
const vehicles = carsRent => ({ snap, site: { ...ctx.site, tract: { carsRent } } });
const few = D.record(exact, vehicles([100, 0, 0, 0, 0, 0]));
const many = D.record(exact, vehicles([0, 0, 100, 0, 0, 0]));
assert.notEqual(few.context.park.cars, many.context.park.cars);
assert.deepEqual(few.cases, many.cases);

// Synthetic financial outcomes isolate ordering from changes to the cost data.
const outcome = (margin, downside = 0.01) => ({ margin, target: 0.15, downside,
  meets: margin >= 0.15 && downside >= 0, financingGap: 0 });
const small = { id: "a", units: 6, type: "town", tenure: "rent", stalls: 0, reasons: [],
  cases: { bundled: outcome(0.16), paid: outcome(0.16) } };
const big = { ...small, id: "b", units: 12, type: "walk", stalls: 12,
  cases: { bundled: outcome(0.12), paid: outcome(0.25) } };
const choose = rows => D.rank(rows, "both", true);
assert.equal(choose([big, small]).best.id, "a");
assert.equal(choose([big, small]).rawLeader, "b");
assert.equal(D.rank([small, big], "paid").best.id, "b");
assert.equal(choose([{ ...small, reasons: ["approval"] }]).status, "conditional");
assert.equal(choose([{ ...small, cases: { bundled: outcome(0.2, -0.01), paid: outcome(0.2, -0.01) } }]).status, "shortfall");
assert.equal(choose([]).status, "no fit");
assert.equal(choose([{ ...small, id: "z" }, small]).best.id, "a");
const site = key => ({ snap, site: E.site(lots.find(l => l.key === key).p, {}, snap) });
assert.equal(D.report(start, site("synthetic:no-fit")).overall.status, "no fit");
const west = site("synthetic:west-central-12000"), worked = D.worked(west);
for (const tenure of ["rent", "sell"]) {
  const rows = worked.fixed.records.filter(r => r.tenure === tenure);
  assert.deepEqual(rows.map(r => r.stalls), [3, 6, 8]);
  assert.equal(rows[1].netArea, 9100);
  const t = worked.fixed[tenure].threshold;
  assert(t.below < t.goal && t.at >= t.goal);
  assert(worked.redesign.records.filter(r => r.tenure === tenure).every(r => r.units === r.stalls));
}
const refit = D.finalists({ ...start, park: { where: "surface", per: 1 } }, west,
  { type: "walk", tenure: "rent", prog: "market", park: true });
assert(refit.rejected.some(r => r.reason === "parking" && r.units > refit.designs[0].units));
assert.equal(E.parking(refit.designs[0], west).short, 0);
const empty = { ...exact, park: { where: "surface", count: 0 }, ov: { rentHome: 10000 } };
assert(D.record(empty, ctx).cases.bundled.meets);
const held = D.compare([empty], ctx);
assert.equal(held.rent.threshold.unavailable, "locked income");
assert.equal(held.records[0].stalls, 0);
const testSnap = { ...snap, D: { ...snap.D, parking: { ...snap.D.parking, fee: 10000 } } };
const dependent = D.record(exact, { ...ctx, snap: testSnap });
assert(dependent.required.includes("parking receipts"));
assert(dependent.cases.paid.meets);
assert.equal(worked.fixed.records[4].cases.bundled.parkingPerSale, 0);
assert(worked.fixed.records[4].reasons.includes("unknown condo quote"));
console.log("Session 4 comparison passed");
