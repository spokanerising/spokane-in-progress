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
    const ctx = { snap, site, parkUnknown: true };   // what a proposal planned for parking isn't recorded: judged without it
    if (E.why(snap.D.types.find((t) => t.id === q.type), site.P)) { rows.push({ key: q.key, skip: "type doesn't fit the lot under today's zoning" }); continue; }
    let sc = E.pickType({ ov: {} }, q.type, ctx);
    if (q.floors) sc.floors = q.floors;
    sc.units = q.units;
    sc = E.settle(sc, ctx);
    const m = E.evaluate(sc, ctx), s = E.stress(sc, ctx), a = E.assumptions(sc, ctx);
    const at = (k) => E.evaluate(Object.assign({}, sc, { ov: Object.assign({}, sc.ov, E.tuned(a, k)) }), ctx).margin;
    const row = { key: q.key, type: sc.type, tenure: sc.tenure, units: sc.units, asked: q.units, margin: m.margin, verdict: E.verdict(sc, ctx, m, s), ...(as ? { as } : {}) };
    rows.push(row);
    runs.push({ row, at, sc, a, ctx, q, group: E.costGroup(sc.type, sc.tenure), went: !!q.went });
  } catch (e) {
    rows.push({ key: q.key, skip: String(e.message || e) });
  }
}
const median = (xs) => { const v = xs.slice().sort((a, b) => a - b), n = v.length; return n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2; };
const tune = {};
for (const g of ["small", "large", "sell"]) {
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

// ---- The pick, two ways (issue 329, step 6) --------------------------------------------------------------------
// Each lot is searched as the card searches it, at the costs tuned above and the conditions of its filing month.
// "margin" is today's pick: designs ranked by profit on cost. "futures" is the futures test: the card's short list
// (best, runner-up, something different, then the next best; any that clearly miss local demand set aside) ranked by
// the draws that met the target, then the bad-case (10th percentile) profit. Three scores, for each:
//   type: among projects that went ahead, the share whose building type is in the method's top three types;
//   size: among those, the share whose home count is inside the range of designs of that type the search tried
//         ("quick": the card's search; "explore": Explore more designs, at a smaller budget to keep the run short);
//   order: the chance a project that went ahead scores above one that stalled, its own design scored by the method
//          (margin, or draws meeting the target with a clear demand miss scored lowest); 0.5 is a coin toss.
// The draws are the first PICK_DRAWS of the card's seeded 1,000 (the same stream, so the same futures); the
// pipeline of competing homes isn't known as of a past month, so the demand check leaves that part out.
const PICK_DRAWS = input.draws || 200, EXPLORE_BUDGET = { layouts: 300, variants: 4, refine: 2 };
function picks() {
  const ev = Object.assign({}, F.evidence || {}, { items: Object.assign({}, (F.evidence || {}).items) });
  for (const g of ["small", "large", "sell"]) if (tune[g] && tune[g].k) ev.items[`tune.cost.${g}`] = { value: tune[g].k, status: "proxy", n: tune[g].n };
  F.evidence = ev;
  for (const k of Object.keys(snaps)) delete snaps[k];
  const out = [];
  for (const r of runs) {
    try {
      const { snap } = snapOf(r.q.on && r.q.on < input.today ? r.q.on : null), site = E.site(r.q.p, layers, snap);
      site.B = null; site.mode = null;
      const ctx = { snap, site }, sc0 = Object.assign({}, r.sc, { ov: {} }), ds = E.draws(ctx, PICK_DRAWS);
      const list = E.search(sc0, ctx, {}), ok = list.filter((o) => !o.short && !o.cond), P = E.pick(list, ctx);
      if (!P) { out.push({ key: r.row.key, skip: "nothing could be tested" }); continue; }
      const key = (o) => JSON.stringify([o.id, o.tenure, o.prog, o.units, o.size, o.floors, o.spaces, o.where, o.ground, o.plat]);
      const short = [], seen = new Set();
      for (const o of [P.best, P.runner, P.other, ...ok]) {
        if (!o || short.length >= 6 || seen.has(key(o))) continue;
        seen.add(key(o));
        if (!E.demand(o.scenario, ctx).miss) short.push(o);
      }
      const ranked = short.length ? E.order(short.map((o) => Object.assign({ o }, E.simulate(o.scenario, ctx, ds))), ds.length) : null;
      const types = (os) => [...new Set(os.map((o) => o.id))];
      const byMargin = types(ok), byFutures = types([...(ranked ? ranked.rows.map((x) => x.o) : []), ...ok]);
      const mine = ok.filter((o) => o.id === r.sc.type).map((o) => o.units);
      const X = E.explore(sc0, ctx, {}, { quick: list, budget: EXPLORE_BUDGET }), wide = X.list.filter((o) => !o.short && !o.cond && o.id === r.sc.type).map((o) => o.units);
      const asked = Object.assign({}, ctx, { parkUnknown: true }), own = E.simulate(r.sc, asked, ds), miss = E.demand(r.sc, asked).miss;
      out.push({ key: r.row.key, went: r.went, type: r.sc.type, units: r.q.units,
        margin: { top: byMargin.slice(0, 3), pick: P.best.id, score: E.evaluate(r.sc, asked).margin },
        futures: { top: byFutures.slice(0, 3), pick: ranked ? ranked.likely.o.id : null, met: own.met, miss, score: miss ? -1 : own.met + (own.p10 || 0) / 1e3 },
        range: mine.length ? [Math.min(...mine), Math.max(...mine)] : null, wide: wide.length ? [Math.min(...wide), Math.max(...wide)] : null,
        explored: X.counts.layouts, draws: ds.length });
    } catch (e) { out.push({ key: r.row.key, skip: String(e.message || e) }); }
  }
  const done = out.filter((x) => !x.skip), went = done.filter((x) => x.went), stalled = done.filter((x) => !x.went);
  const share = (xs, f) => (xs.length ? Math.round((xs.filter(f).length / xs.length) * 1000) / 1000 : null);
  const auc = (m) => { const a = went.map((x) => x[m].score), b = stalled.map((x) => x[m].score);
    return a.length && b.length ? Math.round((a.reduce((s, x) => s + b.reduce((t, y) => t + (x > y) + 0.5 * (x === y), 0), 0) / (a.length * b.length)) * 1000) / 1000 : null; };
  const score = (m) => ({ type: share(went, (x) => x[m].top.includes(x.type)), pickIsBuilt: share(went, (x) => x[m].pick === x.type), order: auc(m) });
  return { n: done.length, went: went.length, stalled: stalled.length, draws: PICK_DRAWS,
    size: { quick: share(went, (x) => x.range && x.units >= x.range[0] && x.units <= x.range[1]),
      explore: share(went, (x) => x.wide && x.units >= x.wide[0] && x.units <= x.wide[1]) },
    margin: score("margin"), futures: score("futures"), rows: done.map((x) => ({ key: x.key, went: x.went, type: x.type, units: x.units, range: x.range, wide: x.wide,
      margin: x.margin, futures: x.futures })), skipped: out.length - done.length };
}
const result = { rows, tune };
if (input.pick) result.pick = picks();
process.stdout.write(JSON.stringify(result));
