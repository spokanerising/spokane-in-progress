// The citywide lot test (issue 381, step 1): does the card's pick tell lots where 3+ homes were built from lots
// where nothing was, pick what was built, and say "pencils" about as rarely as Spokane builds? Command line only:
//   node proforma/lottest.js <input.json>
// input: { files (as backtest.js), today, lots: [{ key, p (a capacity tile parcel with ringLL and fam), built,
//          type, units }], variants }. A random lot is scored as it stands, as the card shows it (what stands on it
// is bought at its price); a built lot is scored empty, since what stood there before isn't recorded.
// Variants (step 2): "live", the data and evidence as the card uses them today, cost tune included; "measured", the
// same without the cost tune and with the measured inputs in proforma/measured.json. Every variant at today's
// conditions.
// Prints { bar, rows: [{ key, built, empty, type, units, [variant]: { pick, pickUnits, tenure, margin, pass, own } }] }.
// margin is the picked design's profit on cost; pass, whether it meets the industry benchmark; own, for a built
// lot, the margin of the building that went up (its type and homes, settled to what the lot allows).
const fs = require("fs");
const path = require("path");
const E = require(path.join(__dirname, "engine.js"));

const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const read = (f) => { try { return f ? JSON.parse(fs.readFileSync(f, "utf8")) : null; } catch (e) { return null; } };
const F = {};
for (const [k, f] of Object.entries(input.files)) F[k] = read(f);
const M = read(path.join(__dirname, "measured.json")) || {};
const variants = input.variants || ["live"];
const snaps = {};
for (const v of variants) {
  if (v === "live") { snaps[v] = E.snapshot(F, input.today); continue; }
  const ev = F.evidence && F.evidence.items && M.tune === false
    ? Object.assign({}, F.evidence, { items: Object.fromEntries(Object.entries(F.evidence.items).filter(([k]) => !k.startsWith("tune."))) }) : F.evidence;
  const snap = E.snapshot(Object.assign({}, F, { evidence: ev }), input.today);
  snaps[v] = Object.assign({}, snap, { D: Object.assign({}, snap.D, M.leaseUp ? { leaseUp: M.leaseUp } : {}) });
}
const bar = snaps[variants[0]].D.defaults.benchmark;
const layers = { mfte: F.mfte, qct: F.qct, tifs: F.tifs, zips: F.zips, tracts: F.tracts };
const ORDER = ["four", "walk", "town", "tri", "pod", "mid", "high"];   // the first type that fits starts the search
const round = (x) => Math.round(x * 1000) / 1000;
function score(q, snap) {
  const site = E.site(q.p, layers, snap);
  if (q.built || !site.B) { site.B = null; site.mode = null; }
  const ctx = { snap, site }, fits = (id) => !E.why(snap.D.types.find((t) => t.id === id), site.P);
  const first = ORDER.find(fits);
  if (!first) return { skip: "no type fits" };
  const P = E.pick(E.search(E.settle(E.pickType({ ov: {} }, first, ctx), ctx), ctx, {}), ctx);
  if (!P) return { skip: "nothing could be tested" };
  const m = E.evaluate(P.best.scenario, ctx).margin;
  const row = { pick: P.best.id, pickUnits: P.best.units, tenure: P.best.tenure, margin: round(m), pass: m >= bar, empty: !site.B };
  if (q.built && q.type && fits(q.type)) {
    let sc = E.pickType({ ov: {} }, q.type, ctx);
    sc.units = q.units;
    sc = E.settle(sc, ctx);
    row.own = round(E.evaluate(sc, Object.assign({}, ctx, { parkUnknown: true })).margin);
  }
  return row;
}
const rows = [];
for (const q of input.lots) {
  const row = { key: q.key, built: !!q.built, ...(q.built ? { type: q.type, units: q.units } : {}) };
  for (const v of variants) {
    try { row[v] = score(q, snaps[v]); } catch (e) { row[v] = { skip: String(e.message || e) }; }
  }
  rows.push(row);
}
process.stdout.write(JSON.stringify({ rows, bar, variants }));
