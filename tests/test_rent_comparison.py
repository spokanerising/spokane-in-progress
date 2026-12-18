"""Session 2. Exercise the engine with Session 1's public snapshot, offline."""
import subprocess
from pathlib import Path

subprocess.run(["node", "-e", r"""
const assert = require("node:assert/strict");
const E = require("./proforma/engine.js");
const read = name => require("./tests/fixtures/replay/inputs/" + name + ".json");
const files = { proforma: read("proforma"), uw: read("uw-rents"), evidence: read("evidence"), market: read("market") };
const snap = E.snapshot(files, "2026-12-17");
const lot = require("./tests/fixtures/replay/lots.json").lots.find(l => l.key === "817 S PERRY ST");
const site = E.site(lot.p, { zips: JSON.parse(require("fs").readFileSync("tests/fixtures/replay/inputs/zips.geojson")) }, snap);
const ctx = { snap, site };
const sc = { ...E.pickType({ ov: {} }, "walk", ctx), tenure: "rent", units: 12, size: 675, mix: [0,12,0,0], rentCase: "neutral" };
const raw = snap.ev["rent.1"].value;
assert.equal(E.rentBenchmark(sc, ctx).rent, raw * E.zipRent(ctx, 1).ratio);
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-7, actual + " vs " + expected);
const report = E.compareRents(sc, ctx);
near(report.reference, raw * E.zipRent(ctx, 1).ratio);
near(report.acs.rent, report.reference * 1.193);
near(E.rentBenchmark({ ...sc, rentCase: "acs" }, ctx).rent, report.reference);
assert.equal(E.groups({ ...sc, rentCase: undefined }, ctx)[1].market, 1300);
assert.match(report.geography[0], /metro/);

// Synthetic rents on the same parcel with no ZIP. Hold everything else fixed.
const ev = { ...snap.ev,
  "rent.1": { ...snap.ev["rent.1"], value: 1200, vacancy: .05 },
  "rent.2": { ...snap.ev["rent.2"], value: 1600, vacancy: .10 } };
const local = { site: { ...site, zip: null }, snap: { ...snap, ev } };
const mix = { ...sc, mix: [0,8,4,0], size: 9100 / 12 };
const m = E.evaluate(mix, local), q = E.compareRents(mix, local);
near(q.neutral.monthly, 14880);
near(q.netArea, 9100);
near(m.gfa * m.t.eff, q.netArea);
near(m.units * m.rentAvg * (1 - m.a.vac), 14880);
assert.match(q.geography[0], /no compatible/);
// Check the actual operating statement, including a separate initial lease-up scenario.
const lease = { ...local, snap: { ...local.snap, D: { ...snap.D, leaseUp: { vacancy: .2, concession: 1 } } } };
const leased = E.evaluate({ ...mix, ov: { parkFee: 0, growth: .04 } }, lease);
near(leased.concessions, 16000);
near(leased.noi * (1 + leased.a.tax / leased.a.cap) + leased.ops.total, 14880 * 12);
near(E.compareRents(mix, lease).neutral.monthly, 14880);
const goal = E.evaluate({ ...sc, ov: { rentHome: 1350 } }, local).margin;
const threshold = E.compareRents({ ...sc, ov: { margin: goal } }, local);
near(threshold.reference, 1200);
near(threshold.need, 1350);
near(threshold.gap, .125);
assert.equal(threshold.dependsOnACS, true);
near(threshold.acs.rent, 1431.6);

const lock = { ...sc, ov: { rentHome: 1270, margin: goal } };
const locked = E.compareRents(lock, local);
near(locked.gap, .125);
assert.equal(locked.dependsOnACS, false);
near(locked.neutral.lockGap, 1350 / 1270 - 1);
assert.equal(E.compareRents({ ...sc, ov: { rentBy: { 1: 0 } } }, local).neutral.monthly, 0);
for (const ov of [{ rentHome: 6000 }, { rentBy: { 1: 6000 } }]) {
  const cap = E.compareRents({ ...sc, ov }, local).neutral.maxLand;
  assert.ok(cap > 0);
  const at = land => E.evaluate({ ...sc, ov: { ...ov, land } }, local);
  assert.ok(at(cap).margin >= at(cap).a.margin && at(cap + 2).margin < at(cap).a.margin);
}
assert.equal(locked.acs.rent, 1270);
assert.equal(E.stress(lock, local).good.a.rentHome, 1270);
const partial = { ...mix, ov: { rentBy: { 1: 1550 } } };
const before = JSON.stringify(partial);
const p = E.compareRents(partial, local);
near(p.neutral.monthly, 8 * 1550 * .95 + 4 * 1600 * .9);
near(p.acs.monthly, 8 * 1550 * .95 + 4 * 1600 * 1.193 * .9);
near(p.need, q.need);
near(E.stress(partial, local).bad.a.rentHome, (8 * 1550 + 4 * 1600 * (1 - snap.D.stress.price)) / 12);
assert.equal(JSON.stringify(partial), before);

const studio = E.compareRents({ ...sc, mix: [12,0,0,0] }, ctx);
assert.deepEqual(studio.proxyBeds, [0]);
assert.equal(studio.far[0].beds, 0);
const old = { site, snap: E.snapshot(files, "2027-07-01") };
assert.equal(E.resolveRent(1, old).kind, "est");
assert.equal(E.compareRents(sc, old).reference, null);
assert.equal(E.compareRents(sc, { site, snap: E.snapshot({ ...files, evidence: null }, "2027-07-01") }).neutral, null);
assert.equal(E.compareRents(sc, { site, snap: { ...snap, ev: null } }).acs, null);
const fallback = { site, snap: { ...snap, D: { ...snap.D, rentZip: null } } };
near(E.compareRents(sc, fallback).reference, raw * E.zipRatio("rent", ctx, "county").ratio);
fallback.snap.market = { ...snap.market, county: { rent: 1487, month: "2025-10" } };
near(E.compareRents(sc, fallback).reference, raw);
console.log("Independent rent comparison passed");
"""], cwd=Path(__file__).resolve().parents[1], check=True)
