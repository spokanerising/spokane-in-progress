// The frozen replay (public data plan, session 1): the card's own search and pick on fixed lots, with every number a
// later session needs to compare against. Command line only, never loaded by a page; tools/replay.py writes the input:
//   node proforma/replay.js < input.json
// input: { files: { proforma, rates, market, benefits, uw, sales, buyers, evidence, performance, mfte, qct, tifs, zips,
//          tracts } (paths; null when left out), today, lots: [{ key, role, observed, synthetic, p (a capacity tile parcel
//          with ringLL and fam) }] }.
// As the card opens (proforma.js attach()): the lot as it stands, the last building type that fits, no reader numbers,
// E.search then E.pick. The engine is deterministic: no random draws are made here (the Monte Carlo's seed is reported).
const fs = require("fs");
const path = require("path");
const E = require(path.join(__dirname, "engine.js"));

const input = JSON.parse(fs.readFileSync(0, "utf8"));
const read = (f) => { try { return f ? JSON.parse(fs.readFileSync(f, "utf8")) : null; } catch (e) { return null; } };
const F = {};
for (const [k, f] of Object.entries(input.files)) F[k] = read(f);
// The accuracy run must not use outcomes to set either arm's costs.
if (input.accuracy && F.evidence?.items) {
  for (const key of Object.keys(F.evidence.items)) if (key.startsWith("tune.cost.")) delete F.evidence.items[key];
}
const snap0 = E.snapshot(F, input.today);
if (!snap0) { process.stdout.write(JSON.stringify({ error: "no proforma.json" })); process.exit(0); }

// Every evidence id the engine reads, with what it found: the register audit compares these with proforma/register.json.
const seen = {};
const ev = snap0.ev ? new Proxy(snap0.ev, {
  get(t, k) {
    if (typeof k === "string" && !(k in seen)) { const it = t[k]; seen[k] = it ? { status: it.status ?? null, value: it.value ?? null } : { status: "absent", value: null }; }
    return t[k];
  },
}) : null;
const snap = Object.assign({}, snap0, { ev });
const layers = { mfte: F.mfte, qct: F.qct, tifs: F.tifs, zips: F.zips, tracts: F.tracts };
const r0 = (x) => (x == null || !Number.isFinite(x) ? null : Math.round(x));
const r4 = (x) => (x == null || !Number.isFinite(x) ? null : Math.round(x * 1e4) / 1e4);

function design(o, ctx) {
  if (!o) return null;
  const sc = o.scenario, m = E.evaluate(sc, ctx), a = m.a, g = E.groups(sc, ctx), A = E.assess(sc, ctx, m);
  const beds = [0, 1, 2, 3].map((b) => (g[b] ? g[b].count : 0));
  const sqft = E.sqftCost(sc.type, ctx), bm = E.buildMonths(sc.type, ctx), rb = sc.tenure === "rent" ? E.rentBenchmark(sc, ctx) : null;
  const cost = m.margin ? m.profit / m.margin : null;
  return {
    type: o.id, tenure: o.tenure, prog: o.prog, units: sc.units, size: sc.size, floors: sc.floors, mix: sc.mix || null,
    beds, stalls: m.pk ? m.pk.have : 0, stallsWanted: m.pk ? m.pk.want : 0, parking: m.pk ? m.pk.where : null,
    rentMonth: sc.tenure === "rent" ? r0(g.reduce((t, x) => t + x.count * x.rent, 0)) : null,
    vacancy: sc.tenure === "rent" ? r4(a.vac) : null,
    salePerHome: sc.tenure === "sell" ? r0(a.sale ?? (m.units ? m.worth / m.units : null)) : null,
    value: r0(m.value), cost: r0(cost), profit: r0(m.profit), margin: r4(m.margin), target: r4(a.margin),
    maxLand: r0(m.maxLand), land: r0(a.land), cond: m.cond || null,
    checks: Object.fromEntries(["fit", "return", "market", "financing", "resilience"].map((k) => [k, A[k] ? A[k].s : null])),
    evidence: {
      rents: sc.tenure === "rent" ? g.filter((x) => x.count).map((x) => ({ beds: x.beds, id: x.id, kind: x.kind, market: x.market, zip: r4(x.zip), zipBy: x.zipBy, newRatio: r4(x.newRatio) })) : [],
      cost: { perSqFt: sqft.cost, id: sqft.id || "assume.types" }, months: { value: bm.months, id: bm.id, kind: bm.kind },
      benchmark: rb ? rb.kind : null,
    },
  };
}

const ORDER_NOTE = "the last building type that fits, as proforma.js attach() opens the card";
const out = { lots: [], seed: "none: the search and pick draw no random numbers", search: { start: ORDER_NOTE, reader: "no reader numbers (ov {})", parkingStart: "none set (surface, per null)" },
  dates: Object.fromEntries(Object.entries(snap0.prov).map(([k, v]) => [k, { live: v.live, observed: v.observed || null, stale: !!v.stale }])) };
for (const q of input.lots) {
  const row = { key: q.key, role: q.role, observed: !!q.observed, synthetic: !!q.synthetic };
  try {
    const site = E.site(q.p, layers, snap), ctx = { snap, site };
    if (q.proposal && input.accuracy) { site.B = null; site.mode = null; }
    row.site = { lotSqFt: site.P.lotSqFt, zone: q.p.label || null, fam: site.P.fam, zip: site.zip, tract: site.tract ? site.tract.geoid : null,
      mfte: site.mfte, qct: site.qct, tif: site.tif, standing: site.B ? { homes: site.B.homes ?? null, mode: site.mode } : null };
    const types = snap.D.types, why = (t) => E.why(t, site.P);
    row.excluded = types.filter((t) => why(t)).map((t) => ({ type: t.id, why: why(t) }));
    const fits = types.filter((t) => !why(t));
    if (input.decisions) {
      const D = require("./decision.js");
      row.decision = D.report({ ov: {}, park: { where: "surface" } }, ctx);
      if (q.key === "synthetic:west-central-12000") row.worked = D.worked(ctx);
    }
    if (!fits.length) { row.skip = "no building type fits"; out.lots.push(row); continue; }
    const st = { ov: {}, park: { per: null, count: null, where: "surface" } };
    const sc0 = E.pickType(st, fits[fits.length - 1].id, ctx), list = E.search(sc0, ctx, {}), P = E.pick(list, ctx);
    row.tested = list.length;
    row.left = { short: list.filter((o) => o.short).length, cond: list.filter((o) => o.cond).length, priced: list.filter((o) => !o.short && !o.cond).length };
    if (!P) { row.skip = "nothing could be tested"; out.lots.push(row); continue; }
    row.leading = design(P.best, ctx);
    if (input.accuracy && row.leading) {
      row.leading.margin = P.best.margin;
      row.leading.id = require("./decision.js").identity(P.best.scenario, E.parking(P.best.scenario, ctx));
    }
    row.alternative = design(P.other || P.runner, ctx);
    row.alternativeKind = P.other ? "another type or tenure" : P.runner ? "the same type done another way" : null;
    row.unpriced = P.cond ? { type: P.cond.id, tenure: P.cond.tenure, margin: r4(P.cond.margin), cond: P.cond.cond } : null;
    row.setAside = P.aside ? { type: P.aside.id, tenure: P.aside.tenure, units: P.aside.units, margin: r4(P.aside.margin), why: "misses local demand (E.demand)" } : null;
  } catch (e) {
    if (input.decisions) throw e;
    row.skip = "error: " + String(e.message || e);
  }
  out.lots.push(row);
}
out.read = Object.fromEntries(Object.keys(seen).sort().map((k) => [k, seen[k]]));
process.stdout.write(JSON.stringify(out));
