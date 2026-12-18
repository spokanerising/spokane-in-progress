// Session 4's comparison. The card uses it only when proforma/answer.js selects the "decision" policy;
// search and pick stay the default (session 5 held every ranking change). Loads in Node and in the browser.
(function (root, factory) {
  if (typeof module !== "undefined" && module.exports) module.exports = factory(require("./engine.js"));
  else root.ProFormaDecision = factory(root.ProFormaEngine);
})(this, function (E) {
"use strict";
const family = s => s.type + "/" + s.tenure;
const identity = (s, k) => JSON.stringify([s.type, s.tenure, s.prog, s.floors, s.units, s.size,
  s.mix || null, s.ground || "homes", s.type === "town" && s.tenure === "sell" ? s.plat || "lots" : null, k.have, k.have ? k.where : "none"]);
const stable = (a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0;

function invalid(s, ctx, locks) {
  const { t, floors, size } = E.bounds(s, ctx);
  for (const key of ["type", "tenure", "prog", "size", "floors", "units", "ground"]) {
    if (locks[key] && locks[key] !== (key === "ground" ? s.ground || "homes" : s[key])) return "locked " + key;
  }
  if (s.ground === "retail" && !E.retailOk(s, ctx)) return "retail";
  if (s.floors < floors[0] || s.floors > floors[1] || s.size < size[0] || s.size > size[1] ||
      s.units < t.units[0] || s.units > E.maxHomes(ctx.site.P, t, s.floors, s.size, E.retailGross(s, ctx))) return "capacity";
  const program = E.PROGRAMS.find(p => p.id === s.prog);
  if (!program || (s.tenure === "sell" && s.prog !== "market")) return "program";
  return E.why(t, ctx.site.P) || E.progNo(program, s, ctx) || (E.parking(s, ctx).short ? "parking" : "");
}

function layouts(s, requested, locked) {
  const town = s.type === "town", p = requested || { where: "surface" };
  const exact = E.TOWN_PARK.includes(p.where) ? E.carryPark(p, s.type)
    : town ? { ...p, where: "surface", shared: true } : p;
  if (locked) {
    // A locked garage/pad is not interchangeable with a different structure.
    if (E.TOWN_PARK.includes(p.where) && p.where !== "none" && !town) return [];
    if (town && !E.TOWN_PARK.includes(p.where) && p.where && p.where !== "surface") return [];
    return [exact];
  }
  const choices = [0, 0.5, 1].map(per => ({ per }));
  if (exact.count != null || exact.per != null) choices.push(exact);
  const result = town ? [{ where: "none" }, { where: "pad" }, { where: "garage1" }] : [];
  if (town && exact.where === "garage2") result.push(exact);
  for (const p of choices) {
    const where = town || !(p.count ?? p.per) ? ["surface"] : E.LAYOUTS;
    for (const w of where) result.push({ ...p, where: w, shared: town });
  }
  return result;
}

// Start with unparked designs so the requested count cannot prune a family.
// Keep separate seeds for programs requiring approval and for different sale products.
function finalists(start, ctx, locks = {}) {
  const seeds = new Map(), out = new Map(), rejected = [];
  const initial = { ...start, park: E.carryPark({ where: "none" }, start.type) };
  for (const o of E.search(initial, ctx, { ...locks, park: true })) {
    const s = { ...o.scenario, rentCase: "neutral" };
    const reason = invalid(s, ctx, locks);
    if (reason) {
      rejected.push({ family: family(s), units: s.units, reason });
      continue;
    }
    const key = family(s) + "/" + o.cond;
    const margin = E.marginOf(s, ctx), id = identity(s, E.parking(s, ctx)), old = seeds.get(key);
    if (!old || margin > old.margin || (margin === old.margin && id < old.id)) seeds.set(key, { s, margin, id });
  }
  for (const { s } of seeds.values()) {
    const parks = layouts(s, start.park, locks.park);
    if (!parks.length) rejected.push({ family: family(s), reason: "locked layout" });
    for (const park of parks) {
      const min = locks.units || E.bounds(s, ctx).t.units[0];
      for (let units = s.units; units >= min; units--) {
        const sc = { ...s, units, park };
        if (s.mix) sc.mix = E.mix(sc, ctx);
        const reason = invalid(sc, ctx, locks);
        if (reason) {
          if (units === s.units) rejected.push({ family: family(s), units, park, reason });
          if (reason !== "parking") break;
          continue;
        }
        const k = E.parking(sc, ctx);
        out.set(identity(sc, k), sc);
        break;
      }
    }
  }
  return { designs: [...out.values()], rejected };
}

function financial(sc, ctx, premium, paid) {
  const rent = sc.tenure === "rent", key = rent ? "parkFee" : "parkSale";
  const ov = { ...sc.ov };
  if (!paid && ov[key] == null) ov[key] = 0;
  const s = { ...sc, ov, rentCase: premium ? "acs" : "neutral" };
  const m = E.evaluate(s, ctx), a = m.a;
  const bad = E.evaluate({ ...s, ov: E.stressOv(s, ctx, "bad") }, ctx);
  const gap = rent ? m.refi?.gap ?? 0 : m.short;
  const extra = m.pk.have ? a[key] ?? 0 : 0;
  const monthlyParking = rent ? m.pk.have * extra * (a.parkTake ?? 1) : null;
  return { margin: m.margin, target: a.margin, downside: bad.margin, financingGap: gap,
    meets: m.margin >= a.margin && bad.profit >= 0, cost: m.tdc, maxLand: m.maxLand,
    parkingCost: m.park, monthlyParking, collectedParking: rent ? monthlyParking * (1 - a.vac) : null,
    collectedRent: rent ? m.units * m.rentAvg * (1 - a.vac) : null,
    salePerHome: rent ? null : a.saleHome, parkingPerSale: rent ? null : extra };
}

function record(sc, ctx) {
  const rent = sc.tenure === "rent", k = E.parking(sc, ctx), condition = E.cond(sc);
  const cases = { bundled: financial(sc, ctx, false, false), paid: financial(sc, ctx, false, true) };
  if (rent && E.vintage(ctx) != null) {
    cases.premium = financial(sc, ctx, true, false);
    cases.both = financial(sc, ctx, true, true);
  }
  const benchmark = rent ? E.rentBenchmark(sc, ctx) : null;
  const product = rent ? null : E.saleProduct(sc), sales = rent ? null : E.nearby(ctx)?.[product];
  const source = ctx.snap.prov[rent ? "uw" : "sales"];
  const support = rent ? benchmark?.kind : sales?.med ? product === "house" ? "proxy" : "matched" : null;
  const reasons = [];
  if (condition === "condo" && sc.ov.quote == null) reasons.push("unknown condo quote");
  if (condition && condition !== "condo") reasons.push(condition + " approval");
  if (!support || support === "proxy") reasons.push("weak " + (product || "rent") + " evidence");
  const active = cases.both || cases.paid;
  // A matched median cannot substantiate an assumed higher sale price.
  if (!rent && sales?.med && active.salePerHome > sales.med) reasons.push("sale price above median");
  const required = [];
  const clears = c => c.meets && !(c.financingGap > 0);
  if (active.meets && (!cases.bundled.meets || (clears(active) && !clears(cases.bundled)))) {
    const enough = clears(active) ? clears : c => c.meets;
    if (!enough(cases.paid)) required.push("new-building premium");
    if (!enough(cases.premium || cases.bundled)) required.push("parking receipts");
    if (!required.length) required.push("either premium");
  }
  return { id: identity(sc, k), type: sc.type, tenure: sc.tenure, units: sc.units, netArea: sc.size * sc.units,
    stalls: k.have, layout: k.where, cases, reasons, required, context: E.demand(sc, ctx),
    support: support || (source?.live && source.stale ? "expired" : "missing"),
    parkingSource: sc.ov[rent ? "parkFee" : "parkSale"] != null ? "override" : "scenario",
    vintageRatio: rent ? E.vintage(ctx) : null,
    overrides: Object.keys(sc.ov), saleMedian: sales?.med ?? null,
    evidence: [...new Set([E.sqftCost(sc.type, ctx).id || "assume.types",
      ...(rent ? E.groups(sc, ctx).filter(g => g.count).map(g => g.id) : ["check.sales"]),
      ...(cases.both ? ["rent.new"] : [])].filter(Boolean))] };
}

// A case leader answers "what wins under these assumptions?" The recommendation
// additionally gives priority to passing under neutral rents and no extra receipts.
function rank(rows, name, preferRobust = false) {
  const scored = rows.map(r => {
    const m = r.cases[name] || r.cases[name === "both" ? "paid" : "bundled"];
    const reasons = [...r.reasons];
    if (preferRobust && m.meets) reasons.push(...(r.required || []));
    if (m.financingGap > 0) reasons.push("financing gap");
    const base = r.cases.bundled;
    const robust = base.meets && !base.financingGap;
    const tier = !m.meets ? 4 : (reasons.length ? 2 : 0) + Number(preferRobust && !robust);
    return { id: r.id, type: r.type, tenure: r.tenure, units: r.units, reasons, tier,
      margin: m.margin, downside: m.downside, shortfall: Math.max(0, m.target - m.margin, -m.downside) };
  });
  const marginOrder = (a, b) => b.margin - a.margin || b.downside - a.downside || stable(a, b);
  const raw = scored.sort(marginOrder)[0];
  scored.sort((a, b) => a.tier - b.tier || a.shortfall - b.shortfall || marginOrder(a, b));
  const best = scored[0];
  if (!best) return { status: "no fit" };
  const alternate = scored.find(r => r.type !== best.type || r.tenure !== best.tenure) ||
    scored.find(r => r.units !== best.units) || scored[1];
  return { status: best.tier === 4 ? "shortfall" : best.tier >= 2 ? "conditional" : "passes",
    best, alternative: alternate?.id ?? null, rawLeader: raw.id !== best.id ? raw.id : null };
}

// Solve only for the selected fixed building. Sale prices from priceNeeded are
// rounded to thousands, so refine the bracket before reporting a dollar crossing.
function threshold(s, ctx) {
  const rent = s.tenure === "rent", key = rent ? "rentHome" : "saleHome";
  const fee = rent ? "parkFee" : "parkSale";
  const sc = { ...s, rentCase: "neutral", ov: { [fee]: 0, ...s.ov } };
  const goal = E.target(sc, ctx);
  const result = { kind: "target margin", goal, case: "bundled", units: rent ? "$/home/month" : "$/home" };
  if (s.ov[key] != null || (rent && Object.keys(s.ov.rentBy || {}).length)) return { ...result, unavailable: "locked income" };
  const need = (rent ? E.rentNeeded : E.priceNeeded)(sc, ctx, goal);
  if (need == null) return { ...result, unavailable: "no crossing in search range" };
  const at = value => E.marginOf({ ...sc, ov: { ...sc.ov, [key]: value } }, ctx);
  let hi = Math.ceil(need), lo = Math.max(0, hi - (rent ? 2 : 1001));
  if (at(lo) >= goal || at(hi) < goal) return { ...result, unavailable: "unverified crossing" };
  while (hi - lo > 1) {
    const mid = Math.floor((lo + hi) / 2);
    if (at(mid) >= goal) hi = mid;
    else lo = mid;
  }
  return { ...result, value: hi, below: at(lo), at: at(hi) };
}

function compare(designs, ctx) {
  designs = designs.filter(s => !invalid(s, ctx, {}));
  const records = designs.map(s => record(s, ctx)), byId = new Map(records.map((r, i) => [r.id, designs[i]]));
  const summarize = rows => {
    const choice = rank(rows, "both", true);
    if (!choice.best) return choice;
    const names = rows.some(r => r.cases.both) ? ["bundled", "paid", "premium", "both"] : ["bundled", "paid"];
    const leaders = Object.fromEntries(names.map(n => [n, rank(rows, n).best.id]));
    const switches = [...new Set(Object.values(leaders))];
    const chosen = rows.find(r => r.id === choice.best.id);
    return { ...choice, baseline: chosen.cases.bundled, support: chosen.support,
      evaluatedCase: chosen.cases.both ? "both" : "paid", leaders, sensitive: switches.length > 1,
      switchesTo: switches.filter(id => id !== choice.best.id),
      threshold: threshold(byId.get(choice.best.id), ctx) };
  };
  return { rent: summarize(records.filter(r => r.tenure === "rent")),
    sell: summarize(records.filter(r => r.tenure === "sell")), overall: summarize(records), records };
}

function report(start, ctx, locks) {
  const { designs, rejected } = finalists(start, ctx, locks);
  return { ...compare(designs, ctx), rejected };
}

// Worked example. Keep fractional average area so the 8/4 mix costs exactly 9,100 sf.
function worked(ctx) {
  const designs = [], rejected = [];
  for (const tenure of ["rent", "sell"]) {
    for (const [type, units, size, mix] of [["town", 6, 1400], ["walk", 12, 9100 / 12, [0, 8, 4, 0]], ["walk", 16, 650]]) {
      const s = { type, tenure, units, size, mix, floors: 3, prog: "market", ov: {}, rentCase: "neutral" };
      for (const per of [0, 0.5, 1]) {
        const sc = { ...s, park: { where: "surface", shared: type === "town", per } };
        const reason = invalid(sc, ctx, {});
        if (reason) rejected.push({ type, tenure, units, per, reason });
        else designs.push(sc);
      }
    }
  }
  const unparked = compare(designs.filter(s => s.park.per === 0), ctx);
  const fixed = compare(designs.filter(s => s.park.per === 0.5), ctx);
  const binding = compare(designs.filter(s => s.park.per === 1), ctx);
  const redesign = report({ ov: {}, park: { per: 1, where: "surface" } }, ctx, { park: true });
  return { unparked, fixed, binding, redesign, rejected, changes: fixed.records.map(r => {
    const b = binding.records.find(x => x.type === r.type && x.units === r.units && x.tenure === r.tenure);
    const a = r.cases;
    return { id: r.id, parkingIncomeUnits: r.tenure === "rent" ? "$/month" : "$/sale", premiumIncome: a.both ? a.both.collectedRent - a.paid.collectedRent : null,
      parkingIncome: a.paid.collectedParking ?? a.paid.parkingPerSale,
      extraParkingCost: b ? b.cases.bundled.parkingCost - a.bundled.parkingCost : null,
      lostFit: !b, homesChange: (redesign[r.tenure].best?.units ?? 0) - r.units };
  }) };
}
return { identity, finalists, financial, record, rank, compare, report, worked, threshold };
});
