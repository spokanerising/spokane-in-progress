// The pro forma's backtest (issue 336, performance model step 4): run the engine on real Spokane projects
// as they were proposed (their lot, building type and homes) and report each one's margin and verdict.
// Command line only, never loaded by a page:
//   node proforma/backtest.js <input.json>
// input: { files: { proforma, rates, market, benefits, uw, sales, buyers, evidence, mfte, qct, tifs, zips, tracts,
//          rateHistory, history } (paths; missing ones are null), today, projects: [{ key, p (a capacity tile parcel
//          with ringLL and fam), type, units, floors, went (true: went ahead, false: stalled), on (filing date) }] }.
// Prints { rows: [{ key, margin, verdict, tuned, checks, units, asked, type, as }], tune: { small, large } } as JSON.
// A project with a filing date is scored at that month's loan rates, rents and nearby sales (past.js; "as" says
// which of them were found for the month); one without, at today's.
// checks: the five assessments (E.assess) at the tuned costs, each pass, condition or fail.
//
// Tuning (Anthony, Dec 14: "tune to what got built"): the building cost isn't measured for Spokane, so for each size
// group it is scaled until the median project that went ahead breaks even. The rows are scored without any earlier
// tuning ("margin") and with this run's ("tuned"); evidence.py publishes the factors as tune.cost.small and .large.
// The lot is treated as empty: a finished project's building is on it now, and it wasn't when it was proposed.
const fs = require("fs");
const path = require("path");
const E = require(path.join(__dirname, "engine.js"));
const past = require(path.join(__dirname, "past.js"));

const LIMITS = [0.6, 1.2], MIN_WENT = 5;
const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const read = (f) => { try { return f ? JSON.parse(fs.readFileSync(f, "utf8")) : null; } catch (e) { return null; } };
const F = {};
for (const [k, f] of Object.entries(input.files)) F[k] = read(f);
if (F.evidence && F.evidence.items) {   // score untuned: the factors are what this run finds
  F.evidence = Object.assign({}, F.evidence, { items: Object.fromEntries(Object.entries(F.evidence.items).filter(([k]) => !k.startsWith("tune."))) });
}
const snaps = {};
const snapOf = (on) => {   // one snapshot a month: the 15th stands for the month
  const k = on ? `${on.slice(0, 7)}-15` : "today";
  if (!snaps[k]) {
    const p = on ? past.at(F, k) : null;
    snaps[k] = { snap: E.snapshot(p ? p.files : F, p ? k : input.today), as: p ? p.as : null };
  }
  return snaps[k];
};
const layers = { mfte: F.mfte, qct: F.qct, tifs: F.tifs, zips: F.zips, tracts: F.tracts };
const rows = [], runs = [];
for (const q of input.projects) {
  try {
    const { snap, as } = snapOf(q.on && q.on < input.today ? q.on : null);
    const site = E.site(q.p, layers, snap);
    site.B = null; site.mode = null;   // empty, as it was when proposed
    const ctx = { snap, site };
    if (E.why(snap.D.types.find((t) => t.id === q.type), site.P)) { rows.push({ key: q.key, skip: "type doesn't fit the lot under today's zoning" }); continue; }
    let sc = E.pickType({ ov: {} }, q.type, ctx);
    if (q.floors) sc.floors = q.floors;
    sc.units = q.units;
    sc = E.settle(sc, ctx);
    const m = E.evaluate(sc, ctx), s = E.stress(sc, ctx), a = E.assumptions(sc, ctx);
    const at = (k) => E.evaluate(Object.assign({}, sc, { ov: Object.assign({}, sc.ov, E.tuned(a, k)) }), ctx).margin;
    const row = { key: q.key, type: sc.type, tenure: sc.tenure, units: sc.units, asked: q.units, margin: m.margin, verdict: E.verdict(sc, ctx, m, s), ...(as ? { as } : {}) };
    rows.push(row);
    runs.push({ row, at, sc, a, ctx, group: E.COST_EV[sc.type], went: !!q.went });
  } catch (e) {
    rows.push({ key: q.key, skip: String(e.message || e) });
  }
}
const median = (xs) => { const v = xs.slice().sort((a, b) => a - b), n = v.length; return n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2; };
const tune = {};
for (const g of ["small", "large"]) {
  const went = runs.filter((r) => r.group === g && r.went);
  if (went.length < MIN_WENT) { tune[g] = { k: null, n: went.length, why: `fewer than ${MIN_WENT} projects went ahead` }; continue; }
  const mid = (k) => median(went.map((r) => r.at(k)));
  let lo = LIMITS[0], hi = LIMITS[1], k;
  if (mid(hi) >= 0) k = hi;
  else if (mid(lo) < 0) k = lo;
  else { for (let i = 0; i < 40; i++) { const c = (lo + hi) / 2; if (mid(c) >= 0) lo = c; else hi = c; } k = lo; }
  tune[g] = { k: Math.round(k * 1000) / 1000, n: went.length, before: mid(1), after: mid(k), limit: k === LIMITS[0] || k === LIMITS[1] };
}
for (const r of runs) {
  const k = tune[r.group] && tune[r.group].k;
  r.row.tuned = k ? r.at(k) : r.row.margin;
  // The five assessments, at the tuned costs (untuned, almost nothing passes the return check).
  try {
    const sc = k ? Object.assign({}, r.sc, { ov: Object.assign({}, r.sc.ov, E.tuned(r.a, k)) }) : r.sc, A = E.assess(sc, r.ctx);
    r.row.checks = Object.fromEntries(["fit", "return", "market", "financing", "resilience"].map((c) => [c, A[c].s]));
    if (r.row.units !== r.row.asked && r.row.checks.fit === "pass") r.row.checks.fit = "condition";   // the homes asked for don't fit as drawn
  } catch (e) { r.row.checks = null; }
}
process.stdout.write(JSON.stringify({ rows, tune }));
