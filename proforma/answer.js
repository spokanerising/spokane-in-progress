/* One answer for every surface (public data plan, session 6). The card, Find what pencils, the Explore worker and the
   downloads all call run() with the same snapshot, scenario and locks, so they show the same design, one reason, one
   alternative and one switching value (the rent or sale price that meets the target, checked at that amount and one
   step below). Two policies share the evidence:
     incumbent  search + pick, as frozen on Dec 17, 2026 (tests/fixtures/replay/baseline.json)
     decision   session 4's comparison (proforma/decision.js), held by session 5 until it beats the incumbent
   DEFAULT is the one version switch: change it to roll forward or back. Nothing else is deleted either way. */
(function (root, factory) {
  if (typeof module !== "undefined" && module.exports) module.exports = factory(require("./engine.js"), require("./decision.js"));
  else root.ProFormaAnswer = factory(root.ProFormaEngine, root.ProFormaDecision);
})(this, function (E, D) {
  "use strict";
  const POLICIES = { incumbent: "search and pick, frozen Dec 17, 2026", decision: "session 4 comparison, held by session 5" };
  const DEFAULT = "incumbent";
  const policyOf = (p) => (POLICIES[p] ? p : DEFAULT);
  const usd = (v) => "$" + Math.round(v).toLocaleString("en-US");

  // The data each answer used: every source's date, or "none", with "!" when stale. Two surfaces agree only on the same key.
  const snapKey = (snap) => Object.keys(snap.prov).sort().map((k) => {
    const p = snap.prov[k];
    return k + "=" + (p.live ? p.observed || "?" : "none") + (p.stale ? "!" : "");
  }).join(";") + "@" + snap.today;

  // The rent (a home, a month) or sale price (a home) that meets `goal`, verified at that amount and one step below.
  function solve(sc, ctx, goal) {
    const rent = sc.tenure === "rent", key = rent ? "rentHome" : "saleHome", step = rent ? 5 : 1000;
    const out = { goal, units: rent ? "$/home/month" : "$/home", step };
    if (sc.ov[key] != null || (rent && Object.keys(sc.ov.rentBy || {}).length)) return Object.assign(out, { unavailable: "locked income" });
    const v = (rent ? E.rentNeeded : E.priceNeeded)(sc, ctx, goal);
    if (v == null) return Object.assign(out, { unavailable: "no crossing in search range" });
    const at = (x) => E.marginOf(Object.assign({}, sc, { ov: Object.assign({}, sc.ov, { [key]: x }) }), ctx);
    const hi = at(v), lo = at(v - step);
    if (!(hi >= goal && lo < goal)) return Object.assign(out, { unavailable: "unverified crossing" });
    return Object.assign(out, { value: v, at: hi, below: lo });
  }

  function benchmark(sc, ctx) {
    if (sc.tenure === "rent") {
      const b = E.rentBenchmark(Object.assign({}, sc, { rentCase: "neutral" }), ctx);
      return b ? { value: Math.round(b.rent), kind: b.kind, units: "$/home/month" } : null;
    }
    const product = E.saleProduct(sc), n = E.nearby(ctx), med = n && n[product] && n[product].med;
    return med ? { value: med, kind: product === "house" ? "proxy" : "matched", units: "$/home" } : null;
  }

  // What the card opens behind "Why": income, land ceiling, the five checks and the data dates. Worked out only when
  // asked (details(a, ctx)), since the five checks cost as much again as the search (session 6 speed check).
  function more(sc, ctx) {
    const m = E.evaluate(sc, ctx), a = m.a, A = E.assess(sc, ctx, m);
    return {
      income: sc.tenure === "rent" ? { value: Math.round(m.units * m.rentAvg * (1 - a.vac)), units: "$/month collected" } : { value: Math.round(a.saleHome), units: "$/home" },
      maxLand: Math.round(m.maxLand),
      cost: Math.round(m.tdc),
      checks: Object.fromEntries(["fit", "return", "market", "financing", "resilience"].map((k) => [k, A[k] ? A[k].s : null])),
      dates: Object.fromEntries(Object.entries(ctx.snap.prov).map(([k, p]) => [k, p.live ? (p.stale ? "expired " : "") + (p.observed || "") : "missing"])),
    };
  }

  const brief = (s) => ({ type: s.type, tenure: s.tenure, units: s.units });

  function incumbent(start, ctx, locks, list) {
    list = list || E.search(start, ctx, locks);
    const P = E.pick(list, ctx);
    if (!P || P.best.short) return { status: "no fit", label: "no fit", tested: list.length };
    const o = P.best, sc = o.scenario, goal = E.target(sc, ctx), margin = E.marginOf(sc, ctx);
    const bad = E.evaluate(Object.assign({}, sc, { ov: E.stressOv(sc, ctx, "bad") }), ctx);
    const status = o.cond ? "conditional" : margin >= goal ? "passes" : "shortfall";
    const alt = P.other || P.runner;
    return {
      status, design: Object.assign(brief(sc), { scenario: sc }), margin, target: goal, downside: bad.margin,
      reason: o.cond ? o.cond + " approval" : status === "passes" ? "clears target" : "below target",
      alternative: alt ? brief(alt.scenario) : null, switching: solve(sc, ctx, goal), benchmark: benchmark(sc, ctx),
      premium: sc.tenure === "rent" ? E.vintage(ctx) : null, tested: list.length,
    };
  }

  function decision(start, ctx, locks) {
    const { designs, rejected } = D.finalists(start, ctx, locks), R = D.compare(designs, ctx), c = R.overall;
    if (!c.best) return { status: "no fit", label: "no fit", rejected: rejected.length };
    const ids = designs.map((s) => D.identity(s, E.parking(s, ctx)));
    const sc = designs[ids.indexOf(c.best.id)], rec = R.records.find((r) => r.id === c.best.id);
    const alt = R.records.find((r) => r.id === c.alternative);
    const t = c.threshold;
    const switching = t.value != null ? { goal: t.goal, units: t.units, step: 1, value: t.value, at: t.at, below: t.below }
      : { goal: t.goal, units: t.units, unavailable: t.unavailable };
    return {
      status: c.status, design: Object.assign(brief(sc), { scenario: sc }), margin: c.best.margin, target: rec.cases.bundled.target,
      downside: c.best.downside, reason: c.best.reasons[0] || (c.status === "passes" ? "clears target" : "below target"),
      alternative: alt ? brief(alt) : null, switching, benchmark: benchmark(sc, ctx),
      premium: rec.required.includes("new-building premium") ? rec.vintageRatio : null,
      support: c.support, evaluated: c.evaluatedCase === "both" ? "acs" : "neutral", rejected: rejected.length,
    };
  }

  const details = (a, ctx) => (a && a.design ? more(a.policy === "decision" ? Object.assign({}, a.design.scenario, { rentCase: a.evaluated }) : a.design.scenario, ctx) : {});

  // list: the card's own E.search result for these settings, so the incumbent is not searched twice.
  function run(start, ctx, locks, policy, list) {
    policy = policyOf(policy);
    locks = locks || {};
    const a = policy === "decision" ? decision(start, ctx, locks) : incumbent(start, ctx, locks, list);
    // A design that misses is never called the pick.
    if (!a.label) a.label = a.status === "passes" ? "pick" : a.status === "conditional" ? "conditional" : "closest miss";
    return Object.assign({ policy, snap: snapKey(ctx.snap), settings: { ov: Object.assign({}, start.ov), locks: Object.assign({}, locks) } }, a);
  }

  // "6 townhomes to sell", "the walk-up apartments"
  const typeName = (snap, id) => { const t = snap.D.types.find((x) => x.id === id); return t ? t.name.toLowerCase() : id; };
  const describe = (d, snap) => { const n = typeName(snap, d.type);
    return (/s$/.test(n) ? d.units + " " + n : "a " + n + " of " + d.units + " homes") + (d.tenure === "sell" ? " to sell" : " to rent"); };

  function say(a, snap) {
    if (a.status === "no fit") return "No design fits this lot with these settings.";
    const name = typeName(snap, a.design.type), plural = /s$/.test(name), need = plural ? "need" : "needs";
    const rent = a.design.tenure === "rent", s = a.switching || {}, out = [];
    // A sale price shows rounded up to $1,000 (a higher price only raises the margin); rents show to the dollar.
    if (s.value != null) out.push(rent ? `The ${name} ${need} ${usd(s.value)} a month to meet your target.` : `The ${name} ${need} to sell for ${usd(Math.ceil(s.value / 1000) * 1000)} each to meet your target.`);
    else if (s.unavailable === "locked income") out.push(`Your own ${rent ? "rent" : "price"} is set, so there is no switching value.`);
    else out.push(`No ${rent ? "rent" : "sale price"} in the search range brings the ${name} to your target.`);
    if (a.benchmark) out.push(rent ? `The local benchmark is ${usd(a.benchmark.value)}.` : `The nearby median sale is ${usd(a.benchmark.value)}.`);
    else out.push(rent ? "There is no survey rent to compare it with." : "There are too few nearby sales of this kind to compare.");
    if (a.premium) out.push(`The result depends on a ${+((a.premium - 1) * 100).toFixed(1)}% premium.`);
    return out.join(" ");
  }

  // The one reason, in words.
  function reason(a) {
    const r = a.reason || "";
    if (r === "clears target") return "Meets your target with the card’s own rents and prices";
    if (r === "below target") return "Misses your target";
    if (r === "unknown condo quote") return "Condo warranty insurance has no public quote";
    if (r === "financing gap") return "The loan would not cover the cost";
    if (r === "sale price above median") return "Assumes a price above nearby sales";
    if (/ approval$/.test(r)) return "Needs " + ({ lihtc: "tax credits", p2p: "Parking 2 People", mfte: "the tax exemption" }[r.split(" ")[0]] || r.split(" ")[0]) + " to qualify";
    if (/^weak /.test(r)) return "Few comparable " + (r === "weak rent evidence" ? "rents" : r.split(" ")[1] + " sales") + " nearby";
    return r;
  }

  // The same answer as rows for the CSV and Excel downloads; empty fields are left out.
  function rows(a, ctx) {
    const snap = ctx.snap, pct = (x) => (x == null ? null : (x * 100).toFixed(1) + "%"), d = details(a, ctx), s = a.switching || {};
    return [
      ["Answer", say(a, snap)], ["Version", a.policy + ": " + POLICIES[a.policy]], ["Data", a.snap],
      ["Design", a.design ? describe(a.design, snap) : null], ["Status", a.label], ["Reason", a.status === "no fit" ? null : reason(a)],
      ["Alternative", a.alternative ? describe(a.alternative, snap) : null],
      ["Switching value", s.value != null ? usd(s.value) + " " + s.units : s.unavailable || null],
      ["Margin", pct(a.margin)], ["Target", pct(a.target)], ["Downside margin", pct(a.downside)],
      ["Most for land", d.maxLand != null ? usd(d.maxLand) : null],
      ...Object.entries(d.checks || {}).map(([k, v]) => ["Check: " + k, v]),
    ].filter((r) => r[1] != null && r[1] !== "");
  }

  // Lots joined into one site (issue 331, step 4). Each lot opens as its own card would (the last building type that
  // fits, no reader numbers, E.search then the pick) and so does the joined site. Every property is priced once, on the
  // same assumptions both ways: the joined site pays the sum of what each lot's card pays for it (land, or the house and
  // the cost of clearing it), unless the reader names a price for all of them, plus an optional cost to join the lots.
  // Both ways buy the same lots: where no design fits a lot by itself, Separately still pays for it and leaves it as it is.
  const START = { per: null, count: null, where: "surface" };
  function opening(p, snap, layers, ov, policy) {
    const site = E.site(p, layers, snap), ctx = { snap, site };
    const fits = snap.D.types.filter((t) => !E.why(t, site.P));
    if (!fits.length) return { ctx, a: { status: "no fit", label: "no fit" } };
    const sc0 = E.pickType({ ov: Object.assign({}, ov), park: Object.assign({}, START) }, fits[fits.length - 1].id, ctx);
    return { ctx, sc0, a: run(sc0, ctx, {}, policy) };
  }
  function money(o) {
    const a = o.a;
    if (!a.design) return { status: a.status, label: a.label };
    const sc = a.design.scenario, m = E.evaluate(sc, o.ctx), s = a.switching || {};
    return { status: a.status, label: a.label, design: brief(sc), homes: m.units, cost: Math.round(m.tdc), profit: Math.round(m.profit),
      margin: a.margin, target: a.target, need: s.value != null ? s.value : null, tenure: sc.tenure, name: describe(brief(sc), o.ctx.snap), answer: a };
  }
  // One sale can cover several lots, and the county records its full price on each. Picked lots with the same price and
  // year count as one sale, shared out by what each would be worth without it (so never less than that in total).
  function oneSale(lots, snap, layers) {
    const groups = new Map(), shared = [], out = lots.slice();
    lots.forEach((p, i) => {
      if (!((p.bldgSqFt || 0) >= 200 && p.salePrice && p.saleYear)) return;
      const k = p.salePrice + "|" + p.saleYear;
      groups.set(k, (groups.get(k) || []).concat(i));
    });
    groups.forEach((g) => {
      if (g.length < 2) return;
      const alone = g.map((i) => { const p = Object.assign({}, lots[i], { salePrice: null }); return E.propertyPrice({ snap, site: E.site(p, layers, snap) }); });
      const all = alone.reduce((t, v) => t + v, 0), price = lots[g[0]].salePrice;
      g.forEach((i, n) => { out[i] = Object.assign({}, lots[i], { salePrice: price * (all ? alone[n] / all : 1 / g.length) }); });
      shared.push({ ids: g.map((i) => String(lots[i].id)), price, year: lots[g[0]].saleYear });
    });
    return { lots: out, shared };
  }
  // What buying and clearing a lot costs, as its card prices it: the same whichever building type is asked about.
  const buying = (o) => E.defaults(o.sc0 || E.pickType({ ov: {}, park: Object.assign({}, START) }, o.ctx.snap.D.types[0].id, o.ctx), o.ctx);
  // lots: tile parcels (with ringLL); whole: atlas-combine.js's joined site; opts: { fam, price, join, policy }.
  function joined(lots, whole, snap, layers, opts) {
    opts = opts || {};
    const sale = oneSale(lots, snap, layers);
    lots = sale.lots;
    const parts = lots.map((p) => {
      const o = opening(p, snap, layers, {}, opts.policy), d = buying(o), r = money(o);
      if (!r.design) Object.assign(r, { homes: 0, cost: Math.round(d.land * (1 + (d.closeRate || 0))), profit: -Math.round(d.land * (1 + (d.closeRate || 0))) });
      return { o, d, r };
    });
    const sum = (f) => lots.reduce((t, p) => t + (f(p) || 0), 0), area = sum((p) => p.lotSqFt) || 1;
    const built = lots.filter((p) => (p.bldgSqFt || 0) >= 200);
    const P = { id: "joined", fam: opts.fam || lots[0].fam, ringLL: whole.ringLL, limitFt: whole.limitFt, floors: whole.floors, footprintSqFt: whole.footprintSqFt,
      floorAreaSqFt: whole.floorAreaSqFt, lotSqFt: whole.lotSqFt, landValue: sum((p) => p.landValue) || null,
      groundFallFt: Math.max(0, ...lots.map((p) => p.groundFallFt || 0)) || null, sidewalkGapFt: sum((p) => p.sidewalkGapFt) || null,
      waterMainFt: Math.min(...lots.map((p) => (p.waterMainFt == null ? Infinity : p.waterMainFt))), sewerMainFt: Math.min(...lots.map((p) => (p.sewerMainFt == null ? Infinity : p.sewerMainFt))),
      flood: lots.some((p) => p.flood) || null, sd: lots.find((p) => p.sd != null)?.sd ?? null };
    ["waterMainFt", "sewerMainFt"].forEach((k) => { if (!Number.isFinite(P[k])) P[k] = null; });
    if (built.length) Object.assign(P, { bldgSqFt: built.reduce((t, p) => t + p.bldgSqFt, 0), bldgHomes: built.reduce((t, p) => t + (p.bldgHomes == null ? 1 : p.bldgHomes), 0),
      built: Math.min(...built.map((p) => p.built || 9999)) < 9999 ? Math.min(...built.map((p) => p.built || 9999)) : null, coverToday: sum((p) => (p.coverToday || 0) * (p.lotSqFt || 0)) / area });
    // What the lots cost one by one, as their own cards price them, carried over whole.
    const D0 = parts.map((x) => x.d), add = (k) => D0.reduce((t, d) => t + (d[k] || 0), 0);
    const land = add("land"), closing = D0.reduce((t, d) => t + (d.land || 0) * (d.closeRate || 0), 0);
    const price = opts.price > 0 ? opts.price : land;
    const ov = { land: price, closeRate: land ? closing / land : 0, demo: add("demo"), abate: add("abate"), reloc: add("reloc") };
    if (opts.join > 0) ov.consolidate = opts.join;
    const whole1 = money(opening(P, snap, layers, ov, opts.policy));
    const total = (k) => parts.reduce((t, x) => t + x.r[k], 0);
    return {
      parts: parts.map((x) => x.r), whole: whole1, land, price, join: opts.join > 0 ? opts.join : 0, shared: sale.shared,
      // What the reader should know: lines the lots straddle (the joined site goes by its middle), and lots the county gives no value.
      split: ["mfte", "qct", "tif"].filter((k) => new Set(parts.map((x) => x.o.ctx.site[k])).size > 1),
      guess: lots.filter((p) => !p.landValue).map((p) => String(p.id)),
      apart: { homes: total("homes"), cost: total("cost"), profit: total("profit"), passes: parts.filter((x) => x.r.status === "passes").length, of: lots.length },
    };
  }

  return { POLICIES, DEFAULT, policyOf, snapKey, solve, run, details, say, reason, rows, describe, joined };
});
