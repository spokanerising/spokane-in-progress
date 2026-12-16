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
  if (v === "profiles" || v === "chance") continue;   // scored on the measured and live snapshots, below
  if (v === "live") { snaps[v] = E.snapshot(F, input.today); continue; }
  const ev = F.evidence && F.evidence.items && M.tune === false
    ? Object.assign({}, F.evidence, { items: Object.fromEntries(Object.entries(F.evidence.items).filter(([k]) => !k.startsWith("tune."))) }) : F.evidence;
  const snap = E.snapshot(Object.assign({}, F, { evidence: ev }), input.today);
  snaps[v] = Object.assign({}, snap, { D: Object.assign({}, snap.D, M.leaseUp ? { leaseUp: M.leaseUp } : {}, { chance: null }) });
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
    if (v === "profiles" || v === "chance") continue;
    try { row[v] = score(q, snaps[v]); } catch (e) { row[v] = { skip: String(e.message || e) }; }
  }
  rows.push(row);
}
let bars = null;
if (variants.includes("profiles") && snaps.measured) {
  bars = barsFrom(rows);
  rows.forEach((row, i) => { try { row.profiles = profile(input.lots[i], snaps.measured, bars); } catch (e) { row.profiles = { skip: String(e.message || e) }; } });
}
// "chance" (step 4): the chance of building, refitted here on half the built lots (every other one, in the input's
// order) and scored on the other half and on the random lots, with the live inputs (the card's). fit: the same fit
// on every built lot, for data/proforma.json "chance" (performance.py keeps it in data/performance-lots.json, and a
// person copies it in by hand after reading the scores). For "chance", margin is the pick's margin above its bar
// (so where ranks lots by it), pass is whether it clears the bar, and p is its chance of building.
let fit = null;
if (variants.includes("chance") && snaps.live) {
  const C0 = snaps.live.D.chance || {}, years = input.years || C0.years, every = input.every || 128;
  const base = Object.assign({}, snaps.live, { D: Object.assign({}, snaps.live.D, { chance: Object.assign({ lotSqFt: 7000, horizon: 5 }, C0, { years }) }) });
  const lots = input.lots.map((q) => {
    try {
      const site = E.site(q.p, layers, base);
      if (q.built || !site.B) { site.B = null; site.mode = null; }
      const ctx = { snap: base, site }, fits = (id) => !E.why(base.D.types.find((t) => t.id === id), site.P);
      const first = ORDER.find(fits);
      if (!first) return null;
      const L = E.search(E.settle(E.pickType({ ov: {} }, first, ctx), ctx), ctx, {}).filter((o) => !o.short && !o.cond)
        .map((o) => ({ id: o.id, tenure: o.tenure, units: o.units, margin: o.margin, miss: !!E.demand(o.scenario, ctx).miss }));
      let own = null;
      if (q.built && q.type && fits(q.type)) {
        let sc = E.pickType({ ov: {} }, q.type, ctx);
        sc.units = q.units;
        sc = E.settle(sc, ctx);
        own = { id: q.type, tenure: sc.tenure, units: sc.units, margin: E.evaluate(sc, Object.assign({}, ctx, { parkUnknown: true })).margin, miss: false };
      }
      return L.length ? { q, ctx, L, own } : null;
    } catch (e) { return null; }
  });
  const builtIx = input.lots.map((q, i) => (q.built ? i : -1)).filter((i) => i >= 0);
  const calSet = new Set(builtIx.filter((i, k) => k % 2 === 0));
  const fitOn = (ix) => {
    const B = ix.map((i) => lots[i]).filter((x) => x && x.own);
    const keys = [...new Set(B.map((x) => x.own.id + "|" + x.own.tenure))].sort();
    const NB = 4, NT = keys.length * 3, n = NB + NT, w0 = (C0.w || [1])[0];
    const feat = (o, x) => {   // the score's parts after the margin, then one-hot type x zone group
      const X = E.chanceX(o, x.ctx, o.miss).slice(1), k = keys.indexOf(o.id + "|" + o.tenure);
      const v = X.concat(new Array(NT).fill(0));
      if (k >= 0) v[NB + k * 3 + E.zoneGroup(x.ctx.site.P)] = 1;
      return k >= 0 ? { v, off: w0 * o.margin } : null;
    };
    const data = B.map((x) => x.L.concat([x.own]).map((o) => feat(o, x)).filter(Boolean)).filter((d) => d.length > 1);
    const ridge = Array.from({ length: n }, (_, i) => (i < NB ? 0.01 : 0.3));
    let th = new Array(n).fill(0);
    const ll = (t) => data.reduce((s, d) => { const u = d.map((f) => f.off + f.v.reduce((a, x, i) => a + x * t[i], 0)), m = Math.max(...u);
      return s + u[u.length - 1] - m - Math.log(u.reduce((a, x) => a + Math.exp(x - m), 0)); }, 0) - t.reduce((a, x, i) => a + ridge[i] * x * x / 2, 0);
    for (let it = 0; it < 60; it++) {
      const g = th.map((t, i) => -ridge[i] * t), H = Array.from({ length: n }, (_, i) => Array.from({ length: n }, (_, j) => (i === j ? -ridge[i] : 0)));
      for (const d of data) {   // the built design is the last in each lot's list
        const u = d.map((f) => f.off + f.v.reduce((s, x, i) => s + x * th[i], 0)), m = Math.max(...u);
        const e = u.map((x) => Math.exp(x - m)), S = e.reduce((a, b) => a + b, 0), p = e.map((x) => x / S);
        const xb = new Array(n).fill(0);
        d.forEach((f, k) => f.v.forEach((x, i) => { xb[i] += p[k] * x; }));
        d[d.length - 1].v.forEach((x, i) => { g[i] += x - xb[i]; });
        d.forEach((f, k) => { for (let i = 0; i < n; i++) if (f.v[i]) for (let j = 0; j < n; j++) if (f.v[j]) H[i][j] -= p[k] * f.v[i] * f.v[j]; });
        for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) H[i][j] += xb[i] * xb[j];
      }
      const step = solve(H, g), was = ll(th);
      let f = 1, next = th.map((t, i) => t - step[i]);
      while (f > 1e-3 && !(ll(next) >= was - 1e-12)) { f /= 2; next = th.map((t, i) => t - f * step[i]); }   // halve a step that loses ground
      th = next;
      if (Math.max(...step.map(Math.abs)) * f < 1e-7) break;
    }
    const C = Object.assign({}, base.D.chance, { w: [w0].concat(th.slice(0, NB).map(r4)),
      types: keys.map((k, j) => k.split("|").concat([0, 1, 2].map((g) => r4(th[NB + j * 3 + g])))) });
    // the builders' bars: the median margin of the buildings that went up, by type and tenure (3 or more), else all
    const T = {};
    for (const x of B) (T[x.own.id + "|" + x.own.tenure] = T[x.own.id + "|" + x.own.tenure] || []).push(x.own.margin);
    C.bars = Object.entries(T).filter(([, v]) => v.length >= 3).map(([k, v]) => k.split("|").concat([r4(median(v))]))
      .concat([["*", "*", r4(median(B.map((x) => x.own.margin)))]]);
    // the level: built lots (this fit's) against random lots, each random lot standing for `every` lots, scaled to
    // the share of the built lots in this fit, so the chance averages the share of lots built over the window
    const best = (x) => bestOf(x, C), xs = [], ys = [], ws = [], k = every * B.length / builtIx.length;
    for (const i of ix) { const b = lots[i] && best(lots[i]); if (b) { xs.push(b.margin - E.chanceBar(b, C)); ys.push(1); ws.push(1); } }
    lots.forEach((x, i) => { if (x && !x.q.built) { const b = best(x); if (b) { xs.push(b.margin - E.chanceBar(b, C)); ys.push(0); ws.push(k); } } });
    C.level = logit(xs, ys, ws).map(r4);
    C.lots = B.length;
    return C;
  };
  const C = fitOn([...calSet]);
  input.lots.forEach((q, i) => {
    const x = lots[i];
    if (!x) { rows[i].chance = { skip: "nothing could be tested" }; return; }
    const b = bestOf(x, C);
    if (!b) { rows[i].chance = { skip: "no type built here" }; return; }
    const c = E.chance(b, x.ctx, C);
    rows[i].chance = { pick: b.id, pickUnits: b.units, tenure: b.tenure, margin: round(c.above), pass: c.pencils, p: Math.round(c.p * 1e5) / 1e5, empty: !x.ctx.site.B, ...(calSet.has(i) ? { cal: true } : {}) };
  });
  fit = Object.assign(fitOn(builtIx), { fitted: input.today });
}
function r4(x) { return Math.round(x * 1e4) / 1e4; }
function bestOf(x, C) {
  let best = null, bs = -Infinity;
  for (const o of x.L) { const s = E.chanceScore(o, x.ctx, o.miss, C); if (s != null && s > bs) { bs = s; best = o; } }
  return best;
}
function solve(A, b) {   // Gaussian elimination with partial pivoting
  const n = b.length, M = A.map((r, i) => r.concat([b[i]]));
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
    [M[c], M[p]] = [M[p], M[c]];
    for (let r = c + 1; r < n; r++) { const f = M[r][c] / M[c][c]; for (let j = c; j <= n; j++) M[r][j] -= f * M[c][j]; }
  }
  const x = new Array(n).fill(0);
  for (let r = n - 1; r >= 0; r--) { let s = M[r][n]; for (let j = r + 1; j < n; j++) s -= M[r][j] * x[j]; x[r] = s / M[r][r]; }
  return x;
}
function logit(xs, ys, ws) {   // weighted logistic regression of ys on xs: [a, b]
  let a = 0, b = 0;
  for (let it = 0; it < 100; it++) {
    let ga = 0, gb = 0, haa = 0, hab = 0, hbb = 0;
    xs.forEach((x, i) => { const p = 1 / (1 + Math.exp(-(a + b * x))), v = ws[i] * p * (1 - p); ga += ws[i] * (ys[i] - p); gb += ws[i] * (ys[i] - p) * x; haa += v; hab += v * x; hbb += v * x * x; });
    const det = haa * hbb - hab * hab, da = (hbb * ga - hab * gb) / det, db = (haa * gb - hab * ga) / det;
    a += da; b += db;
    if (Math.abs(da) + Math.abs(db) < 1e-9) break;
  }
  return [a, b];
}
process.stdout.write(JSON.stringify({ rows, bar, variants, bars, ...(fit ? { fit } : {}) }));

