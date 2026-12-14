// The pro forma's backtest (issue 336, performance model step 4): run the engine on real Spokane projects
// as they were proposed (their lot, building type and homes) and report each one's margin and verdict.
// Command line only, never loaded by a page:
//   node proforma/backtest.js <input.json>
// input: { files: { proforma, rates, market, benefits, uw, sales, buyers, evidence, mfte, qct, tifs, zips, tracts }
//          (paths; missing ones are null), today, projects: [{ key, p (a capacity tile parcel with ringLL and fam),
//          type, units, floors }] }. Prints [{ key, margin, verdict, units, type }] as JSON.
// The lot is treated as empty: a finished project's building is on it now, and it wasn't when it was proposed.
const fs = require("fs");
const path = require("path");
const E = require(path.join(__dirname, "engine.js"));

const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const read = (f) => { try { return f ? JSON.parse(fs.readFileSync(f, "utf8")) : null; } catch (e) { return null; } };
const F = {};
for (const [k, f] of Object.entries(input.files)) F[k] = read(f);
const snap = E.snapshot(F, input.today);
const layers = { mfte: F.mfte, qct: F.qct, tifs: F.tifs, zips: F.zips, tracts: F.tracts };
const out = [];
for (const q of input.projects) {
  try {
    const site = E.site(q.p, layers, snap);
    site.B = null; site.mode = null;   // empty, as it was when proposed
    const ctx = { snap, site };
    if (E.why(snap.D.types.find((t) => t.id === q.type), site.P)) { out.push({ key: q.key, skip: "type doesn't fit the lot under today's zoning" }); continue; }
    let sc = E.pickType({ ov: {} }, q.type, ctx);
    if (q.floors) sc.floors = q.floors;
    sc.units = q.units;
    sc = E.settle(sc, ctx);
    const m = E.evaluate(sc, ctx), s = E.stress(sc, ctx);
    out.push({ key: q.key, type: sc.type, tenure: sc.tenure, units: sc.units, asked: q.units, margin: m.margin, verdict: E.verdict(sc, ctx, m, s) });
  } catch (e) {
    out.push({ key: q.key, skip: String(e.message || e) });
  }
}
process.stdout.write(JSON.stringify(out));
