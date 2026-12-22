// Combine lots, the money (issue 331, step 3): made-up lots in South Perry's R1, priced both ways on frozen data.
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path");
const E = require("../proforma/engine.js"), A = require("../proforma/answer.js"), C = require("../atlas-combine.js");
const json = (f) => JSON.parse(fs.readFileSync(path.join(__dirname, f), "utf8")), read = (f) => json("fixtures/replay/inputs/" + f);
const F = { proforma: "proforma.json", rates: "rates.json", market: "market.json", benefits: "benefits.json", uw: "uw-rents.json",
  sales: "sales.json", buyers: "buyers.json", evidence: "evidence.json", performance: "performance.json" };
const snap = E.snapshot(Object.fromEntries(Object.entries(F).map(([k, f]) => [k, read(f)])), "2026-12-17");
const layers = { mfte: read("mfte.geojson"), qct: read("qct.geojson"), tifs: read("impact-fees.geojson"), zips: read("zips.geojson"), tracts: read("tracts.geojson") };
const rules = json("../data/zoning-rules.json"), FT = 0.3048, O = C.toM([-117.3893, 47.6466]);

// Lots side by side along one street, `w` feet wide and 140 deep, each with its own zoning envelope.
function row(widths, extra) {
  let x = 0;
  return widths.map((w, i) => {
    const ring = [[x, 0], [x + w, 0], [x + w, 140], [x, 140]].map(([a, b]) => [O[0] + a * FT, O[1] + b * FT]);
    x += w;
    const ll = ring.map(C.toDeg);
    const env = C.envelope({ ring: C.ccw(ring) }, [], C.resolve("R1", null, rules), rules, false) || {};
    return Object.assign({ id: "L" + i, addr: `${100 + i} E TEST AVE`, label: "R1", fam: "res", ringLL: ll.concat([ll[0]]), landValue: 80000, sd: "81" }, env, { lotSqFt: w * 140 }, extra ? extra[i] : {});
  });
}
const house = (o) => Object.assign({ bldgSqFt: 1400, bldgHomes: 1, bldgUse: "Single Unit" }, o);
const near = (a, b, d, msg) => assert(Math.abs(a - b) <= d, `${msg}: ${a} vs ${b}`);
// joined(), with each site the engine was asked about in order (the lots, then the joined site last).
function run(lots, opts) {
  const whole = C.combine(lots, lots, rules);
  assert(whole.ok, whole.why);
  const before = JSON.stringify(lots), seen = [], site = E.site;
  E.site = (...a) => { const s = site(...a); seen.push(s); return s; };
  let r;
  try { r = A.joined(lots, whole.site, snap, layers, opts); } finally { E.site = site; }
  assert.equal(JSON.stringify(lots), before, "the lots themselves are not changed");
  // Totals reconcile: Separately is the lots added up.
  for (const k of ["homes", "cost", "profit"]) assert.equal(r.apart[k], r.parts.reduce((t, p) => t + p[k], 0), "Separately's " + k);
  assert.equal(r.apart.of, lots.length);
  const ctx = { snap, site: seen[seen.length - 1] };
  return { r, ctx, model: r.whole.design ? E.evaluate(r.whole.answer.design.scenario, ctx) : null };
}
// A lot's own card: what it opens on.
function card(p) {
  const ctx = { snap, site: E.site(p, layers, snap) }, fits = snap.D.types.filter((t) => !E.why(t, ctx.site.P));
  const a = A.run(E.pickType({ ov: {}, park: { per: null, count: null, where: "surface" } }, fits[fits.length - 1].id, ctx), ctx, {});
  return { a, m: E.evaluate(a.design.scenario, ctx) };
}

// Existing houses: each lot is its own card, and the joined site buys and clears both houses once.
{
  const lots = row([50, 50], [house(), house({ bldgSqFt: 2100, bldgHomes: 2, salePrice: 350000, saleYear: 2022 })]);
  const { r, model } = run(lots), cards = lots.map(card);
  cards.forEach((c, i) => {
    assert.equal(r.parts[i].homes, c.m.units);
    assert.equal(r.parts[i].cost, Math.round(c.m.tdc));
    assert.equal(r.parts[i].profit, Math.round(c.m.profit));
  });
  for (const k of ["land", "demo", "abate", "reloc"]) {
    const sum = cards.reduce((t, c) => t + (c.m.a[k] || 0), 0);
    assert(sum > 0, k + " is priced");
    near(model.a[k], sum, 0.01, "joined, " + k + " is the two houses' once");
  }
  assert.equal(r.shared.length, 0, "two different sales");
  // The same assumptions both ways: nothing about the market or the loan moves because lots are joined.
  for (const k of ["rate", "ltc", "salesTax", "tax", "sellCost", "hold"]) assert.equal(model.a[k], cards[0].m.a[k], "same " + k);
}

// One sale that covered both lots: the county records its full price on each, so it counts once.
{
  const sale = { salePrice: 900000, saleYear: 2026 };
  const one = run(row([50, 50], [house(sale), house(Object.assign({ bldgSqFt: 2800 }, sale))])).r;
  assert.deepEqual(one.shared, [{ ids: ["L0", "L1"], price: 900000, year: 2026 }]);
  near(one.land, 900000, 2000, "one sale, counted once");
  const two = run(row([50, 50], [house(sale), house({ bldgSqFt: 2800, salePrice: 900000, saleYear: 2025 })])).r;
  assert.equal(two.shared.length, 0, "different years are two sales");
  assert(two.land >= 1800000, "two sales, both counted: " + two.land);
  // A third lot outside the sale keeps its own price.
  const three = run(row([50, 50, 50], [house(sale), house(sale), house({ salePrice: 400000, saleYear: 2026 })])).r;
  near(three.land, 1300000, 3000, "the third lot's own sale is added");
  // Never less than the lots are worth without it.
  const cheap = { salePrice: 5000, saleYear: 2026 };
  near(run(row([50, 50], [house(cheap), house(cheap)])).r.land, run(row([50, 50], [house(), house()])).r.land, 2000, "a tiny shared sale doesn't cut the price");
}

// The cost to join, and the reader's price: Together only.
{
  const lots = row([50, 50]), base = run(lots), paid = run(lots, { join: 25000 }), dear = run(lots, { price: 500000 });
  assert.equal(base.r.join, 0);
  assert.equal(paid.r.join, 25000);
  assert.deepEqual(paid.r.apart, base.r.apart, "Separately doesn't pay to join");
  assert.deepEqual(dear.r.apart, base.r.apart, "Separately keeps the lots' own prices");
  assert.equal(paid.model.a.consolidate, 25000);
  assert(paid.r.whole.profit < base.r.whole.profit, "joining costs profit");
  // The same design with and without it: the cost goes up by the $25,000 and its interest, no more.
  const sc = base.r.whole.answer.design.scenario, with25 = E.evaluate(Object.assign({}, sc, { ov: Object.assign({}, sc.ov, { consolidate: 25000 }) }), base.ctx);
  const more = with25.tdc - base.model.tdc;
  assert(more >= 25000 && more < 30000, "cost to join: " + more);
  assert.equal(dear.model.a.land, 500000);
  assert.equal(base.model.a.land, base.r.land);
}

// A lot nothing fits on: both ways still buy it, and Separately builds nothing there.
{
  const lots = row([12, 50]), { r, model } = run(lots), idle = r.parts[0];
  assert.equal(idle.status, "no fit");
  assert(!idle.design && idle.homes === 0, "nothing is built on the sliver");
  assert.equal(idle.cost, 80000);
  assert.equal(idle.profit, -80000);
  assert.equal(r.land, 160000, "both lots' land");
  assert.equal(model.a.land, r.land, "Together pays for both too");
  assert.equal(r.apart.homes, card(lots[1]).m.units);
  assert(r.apart.passes <= 1 && r.apart.of === 2);
  // A house on it is bought at its own price and left standing; joined, it is cleared.
  const h = run(row([12, 50], [house(), {}]));
  assert(!h.r.parts[0].design && h.r.parts[0].cost > 80000, "the sliver's house is paid for");
  assert(h.model.a.demo > 0 && h.model.a.reloc > 0, "joined, the house is cleared");
  // No homes at all one by one: the totals are still there to compare.
  const none = run(row([12, 12, 12])).r;
  assert.equal(none.apart.homes, 0);
  assert.equal(none.apart.cost, 240000);
  assert.equal(none.apart.passes, 0);
}

// Lots on two sides of an incentive line, and a lot with no county value, are named.
{
  const lots = row([50, 50], [{}, { landValue: null }]), mid = (O[0] + 50 * FT), [lng] = C.toDeg([mid, O[1]]);
  const west = { type: "Polygon", coordinates: [[[lng - 0.01, 47.6], [lng, 47.6], [lng, 47.7], [lng - 0.01, 47.7], [lng - 0.01, 47.6]]] };
  const mfte = layers.mfte, plain = run(lots).r;
  assert.deepEqual(plain.split, []);
  assert.deepEqual(plain.guess, ["L1"]);
  assert(plain.parts[1].cost > 0 && plain.land > 80000, "still priced");
  layers.mfte = { type: "FeatureCollection", features: [{ type: "Feature", properties: { area: "TEST" }, geometry: west }] };
  try { assert.deepEqual(run(lots).r.split, ["mfte"]); } finally { layers.mfte = mfte; }
}

// Fees by size are worked out again for the joined project, not added up: the hookup fee steps with the homes.
{
  const lots = row([60, 60, 60]), { r, model } = run(lots), hook = (u) => (snap.D.hookups.find(([n]) => u <= n) || snap.D.hookups[snap.D.hookups.length - 1])[1];
  const apart = r.parts.reduce((t, p) => t + hook(p.homes), 0);
  assert.equal(model.a.hookups, hook(r.whole.homes));
  assert.notEqual(hook(r.whole.homes), hook(r.parts[0].homes), "the joined project crosses a hookup step");
  assert.notEqual(model.a.hookups, apart, "not the lots' fees added up");
}
console.log("combine-money: all checks passed");
