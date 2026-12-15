// The citywide lot test (issue 381, step 1): does the card's pick tell lots where 3+ homes were built from lots
// where nothing was, pick what was built, and say "pencils" about as rarely as Spokane builds? Command line only:
//   node proforma/lottest.js <input.json>
// input: { files (as backtest.js), today, lots: [{ key, p (a capacity tile parcel with ringLL and fam), built,
//          type, units }], variants }. A random lot is scored as it stands, as the card shows it (what stands on it
// is bought at its price); a built lot is scored empty, since what stood there before isn't recorded.
// Variants (step 2): "live", the data and evidence as the card uses them today, cost tune included; "measured", the
// same without the cost tune and with the measured inputs in proforma/measured.json; "profiles" (step 3, needs
// "measured"), the measured inputs judged against the margins Spokane's builders actually went ahead at. Every
// variant at today's conditions. For "profiles", margin is the design's margin above its bar.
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
  if (v === "profiles") continue;   // scored on the measured snapshot, below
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
    row.ownUnits = sc.units; row.ownTenure = sc.tenure;
  }
  return row;
}
// "profiles" (step 3): the measured inputs, judged against what Spokane builders actually built rather than one bar
// for every builder. The bar is a line through the margins of the buildings that went up (own designs, measured
// inputs) against the log of their homes: builders of small buildings went ahead at lower margins than builders of
// large ones (their own labor, no developer's fee, a long hold). Rentals and homes for sale get a line each (homes
// for sale: their median, under 8 built). The pick is the design furthest above its bar; it "pencils" above it.
function barsFrom(rows) {
  const fit = (pts) => {
    if (pts.length < 8) return pts.length ? { a: median(pts.map((p) => p[1])), b: 0, n: pts.length } : null;
    const xs = pts.map((p) => Math.log(p[0])), ys = pts.map((p) => p[1]), mx = mean(xs), my = mean(ys);
    const b = xs.reduce((t, x, i) => t + (x - mx) * (ys[i] - my), 0) / xs.reduce((t, x) => t + (x - mx) ** 2, 0);
    return { a: round(my - b * mx), b: round(b), n: pts.length };
  };
  const pts = (ten) => rows.filter((r) => r.measured && r.measured.own != null && r.measured.ownTenure === ten).map((r) => [r.measured.ownUnits, r.measured.own]);
  return { rent: fit(pts("rent")), sell: fit(pts("sell")) };
}
const mean = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;
const median = (xs) => { const v = xs.slice().sort((a, b) => a - b), n = v.length; return n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2; };
const barOf = (B, o) => { const L = B[o.tenure === "sell" ? "sell" : "rent"]; return L ? L.a + L.b * Math.log(Math.max(1, o.units)) : null; };
function profile(q, snap, B) {
  const site = E.site(q.p, layers, snap);
  if (q.built || !site.B) { site.B = null; site.mode = null; }
  const ctx = { snap, site }, fits = (id) => !E.why(snap.D.types.find((t) => t.id === id), site.P);
  const first = ORDER.find(fits);
  if (!first) return { skip: "no type fits" };
  const list = E.search(E.settle(E.pickType({ ov: {} }, first, ctx), ctx), ctx, {}).filter((o) => !o.short && !o.cond);
  let best = null;
  for (const o of list) { const b = barOf(B, o); if (b != null && (!best || o.margin - b > best.x)) best = { o, x: o.margin - b, b }; }
  if (!best) return { skip: "nothing could be tested" };
  return { pick: best.o.id, pickUnits: best.o.units, tenure: best.o.tenure, margin: round(best.x), pass: best.x >= 0, empty: !site.B, bar: round(best.b) };
}
const rows = [];
for (const q of input.lots) {
  const row = { key: q.key, built: !!q.built, ...(q.built ? { type: q.type, units: q.units } : {}) };
  for (const v of variants) {
    if (v === "profiles") continue;
    try { row[v] = score(q, snaps[v]); } catch (e) { row[v] = { skip: String(e.message || e) }; }
  }
  rows.push(row);
}
let bars = null;
if (variants.includes("profiles") && snaps.measured) {
  bars = barsFrom(rows);
  rows.forEach((row, i) => { try { row.profiles = profile(input.lots[i], snaps.measured, bars); } catch (e) { row.profiles = { skip: String(e.message || e) }; } });
}
process.stdout.write(JSON.stringify({ rows, bar, variants, bars }));
