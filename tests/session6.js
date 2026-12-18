// Public data plan, session 6: one answer for the card, the worker and the downloads.
const assert = require("node:assert/strict");
const fs = require("fs"), path = require("path"), vm = require("vm");
const E = require("../proforma/engine.js");
const A = require("../proforma/answer.js");
const read = name => JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures/replay/inputs", name), "utf8"));
// The frozen replay's inputs, as tools/replay.py passes them.
const F = { proforma: "proforma.json", rates: "rates.json", market: "market.json", benefits: "benefits.json", uw: "uw-rents.json",
  sales: "sales.json", buyers: "buyers.json", evidence: "evidence.json", performance: "performance.json" };
const snap = E.snapshot(Object.fromEntries(Object.entries(F).map(([k, f]) => [k, read(f)])), "2026-12-17");
const layers = { mfte: read("mfte.geojson"), qct: read("qct.geojson"), tifs: read("impact-fees.geojson"), zips: read("zips.geojson"), tracts: read("tracts.geojson") };
const lots = require("./fixtures/replay/lots.json").lots;
const baseline = require("./fixtures/replay/baseline.json").lots;
const startOf = ctx => {
  const fits = snap.D.types.filter(t => !E.why(t, ctx.site.P));
  return fits.length ? E.pickType({ ov: {}, park: { per: null, count: null, where: "surface" } }, fits[fits.length - 1].id, ctx) : null;
};

// Session 5 held every ranking change: the incumbent stays the default.
assert.equal(A.DEFAULT, "incumbent");
assert.deepEqual(Object.keys(A.POLICIES).sort(), ["decision", "incumbent"]);

let priced = 0;
for (const q of lots) {
  const ctx = { snap, site: E.site(q.p, layers, snap) }, start = startOf(ctx), base = baseline.find(b => b.key === q.key);
  if (!start) continue;
  const inc = A.run(start, ctx, {});
  // Rollback: the incumbent reproduces the frozen pick exactly.
  if (base && base.leading) {
    assert.equal(inc.design.type, base.leading.type, q.key);
    assert.equal(inc.design.tenure, base.leading.tenure, q.key);
    assert.equal(inc.design.units, base.leading.units, q.key);
  }
  assert.equal(inc.policy, "incumbent");
  assert.equal(inc.snap, A.snapKey(snap));
  for (const policy of ["incumbent", "decision"]) {
    const a = A.run(start, ctx, {}, policy);
    // No failed design is labeled a winner.
    if (a.status !== "passes") assert.notEqual(a.label, "pick", q.key + " " + policy);
    if (a.status === "shortfall") assert.doesNotMatch(A.say(a, snap), /meets your target|pencils/);
    // The switching value is verified at the solved amount and the next step down.
    const s = a.switching;
    if (s && s.value != null) {
      priced++;
      assert(s.at >= s.goal && s.below < s.goal, q.key + " " + policy + " threshold");
    }
  }
}
assert(priced >= 6, "switching values solved: " + priced);

// The worker answers with the page's own policy and snapshot.
const ctx0 = { snap, site: E.site(lots[0].p, layers, snap) }, s0 = startOf(ctx0);
const posted = [];
const self = { postMessage: m => posted.push(m) };
const sandbox = { self, importScripts: (...f) => f.forEach(p => vm.runInContext(fs.readFileSync(path.join(__dirname, "..", p.replace(/^\//, "")), "utf8"), sandbox)) };
sandbox.self = sandbox; sandbox.postMessage = m => posted.push(m);
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(__dirname, "../proforma/explore.js"), "utf8"), sandbox);
for (const policy of ["incumbent", "decision"]) {
  posted.length = 0;
  sandbox.onmessage({ data: { id: 1, sc: s0, snap, site: ctx0.site, locks: {}, quick: E.search(s0, ctx0, {}), policy, answer: true } });
  const done = posted.find(m => m.done);
  assert(done, "worker finished: " + JSON.stringify(posted.find(m => m.error)));
  assert.equal(done.done.policy, policy);
  assert.equal(done.done.snap, A.snapKey(snap));
  assert.deepEqual(JSON.parse(JSON.stringify(done.done.answer)), JSON.parse(JSON.stringify(A.run(s0, ctx0, {}, policy))));
}

// Downloads carry the same answer, policy and data dates.
const rows = A.rows(A.run(s0, ctx0, {}), ctx0);
for (const k of ["Answer", "Version", "Data", "Reason", "Alternative"]) assert(rows.some(r => r[0] === k), k);

// The plan's synthetic sentence.
const synth = { status: "shortfall", label: "closest miss", design: { type: "walk", tenure: "rent", units: 12 },
  switching: { value: 1350, units: "$/home/month" }, benchmark: { value: 1200 }, premium: 1.125 };
assert.equal(A.say(synth, snap), "The walk-up apartments need $1,350 a month to meet your target. The local benchmark is $1,200. The result depends on a 12.5% premium.");
assert.equal(A.say({ status: "no fit" }, snap), "No design fits this lot with these settings.");
console.log("session 6 ok");
