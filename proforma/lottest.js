// The citywide lot test (issue 381, step 1): does the card's pick tell lots where 3+ homes were built from lots
// where nothing was, pick what was built, and say "pencils" about as rarely as Spokane builds? Command line only:
//   node proforma/lottest.js <input.json>
// input: { files (as backtest.js), today, lots: [{ key, p (a capacity tile parcel with ringLL and fam), built,
//          type, units }] }. Every lot is scored empty, at today's conditions and the live evidence (tuning
//          included), exactly as the card would show it today.
// Prints { rows: [{ key, built, type, units, pick, pickUnits, tenure, margin, pass, own }] } as JSON. margin is the
// picked design's profit on cost; pass, whether it meets the industry benchmark; own, for a built lot, the margin of
// the building that went up (its type and homes, settled to what the lot allows).
const fs = require("fs");
const path = require("path");
const E = require(path.join(__dirname, "engine.js"));

const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const read = (f) => { try { return f ? JSON.parse(fs.readFileSync(f, "utf8")) : null; } catch (e) { return null; } };
const F = {};
for (const [k, f] of Object.entries(input.files)) F[k] = read(f);
const snap = E.snapshot(F, input.today), bar = snap.D.defaults.benchmark;
const layers = { mfte: F.mfte, qct: F.qct, tifs: F.tifs, zips: F.zips, tracts: F.tracts };
const ORDER = ["four", "walk", "town", "tri", "pod", "mid", "high"];   // the first type that fits starts the search
const round = (x) => Math.round(x * 1000) / 1000;
const rows = [];
for (const q of input.lots) {
  try {
    const site = E.site(q.p, layers, snap);
    site.B = null; site.mode = null;
    const ctx = { snap, site }, fits = (id) => !E.why(snap.D.types.find((t) => t.id === id), site.P);
    const first = ORDER.find(fits);
    if (!first) { rows.push({ key: q.key, built: q.built, skip: "no type fits" }); continue; }
    const P = E.pick(E.search(E.settle(E.pickType({ ov: {} }, first, ctx), ctx), ctx, {}), ctx);
    if (!P) { rows.push({ key: q.key, built: q.built, skip: "nothing could be tested" }); continue; }
    const m = E.evaluate(P.best.scenario, ctx).margin;
    const row = { key: q.key, built: !!q.built, pick: P.best.id, pickUnits: P.best.units, tenure: P.best.tenure, margin: round(m), pass: m >= bar };
    if (q.built && q.type && fits(q.type)) {
      let sc = E.pickType({ ov: {} }, q.type, ctx);
      sc.units = q.units;
      sc = E.settle(sc, ctx);
      row.own = round(E.evaluate(sc, Object.assign({}, ctx, { parkUnknown: true })).margin);
    }
    if (q.built) Object.assign(row, { type: q.type, units: q.units });
    rows.push(row);
  } catch (e) {
    rows.push({ key: q.key, built: !!q.built, skip: String(e.message || e) });
  }
}
process.stdout.write(JSON.stringify({ rows, bar }));
