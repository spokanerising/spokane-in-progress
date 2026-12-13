/* The Development Atlas pro forma's math (issue 320, step B): one estimate behind every number.
   No page, no network, no globals: everything comes in as arguments and goes out as new objects.
     snapshot(files, today)  the data files, checked and dated, once per page
     site(parcel, layers, snap)  one lot's facts: its envelope, MFTE area, tax-credit tract, fee area, ZIP code
     a scenario  { type, tenure, prog, size, units, floors, ov }: what to build, and the reader's own numbers (ov)
     evaluate(sc, ctx)  the money, month by month, and the most the project could pay for land
     options(sc, ctx)  every building the lot allows, ranked, each with the exact scenario "Show it" loads
   ctx is { snap, site }. proforma.js draws the card; tests/test_proforma_engine.py checks this file on its own. */
(function (root) {
  "use strict";
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const copy = (sc) => Object.assign({}, sc, { ov: Object.assign({}, sc.ov) });

  // ---- the data, checked and dated ----------------------------------------------------
  const days = (a, b) => (Date.parse(b) - Date.parse(a)) / 864e5;
  const months = (ym, today) => { const [y, m] = ym.split("-").map(Number), [ty, tm] = today.split("-").map(Number); return (ty - y) * 12 + tm - m; };
  // How old a figure may get before we say so: rates refresh weekly, Zillow monthly (a month or two behind).
  const STALE = { rates: 21, market: 4, growth: 4 };

  function rentTrend(b) {   // Zillow's city rent index (benefits.py): yearly change over 5 and 10 years
    const rows = (b && b.rentMonthly && b.rentMonthly.rows) || [];
    if (rows.length < 61) return null;
    const by = new Map(rows.map((r) => [r.month, r.rent])), last = rows[rows.length - 1];
    const back = (n) => by.get(`${+last.month.slice(0, 4) - n}${last.month.slice(4)}`);
    const g = (n) => (back(n) ? Math.pow(last.rent / back(n), 1 / n) - 1 : null);
    return { five: g(5), ten: g(10), month: last.month, rent: last.rent };
  }

  // files: { proforma, rates, market, benefits }, each the parsed file or null if it failed to load.
  // Returns null without proforma.json. Any other file may be missing: its figures fall back, and say so.
  function snapshot(files, today) {
    const D0 = files.proforma;
    if (!D0 || !D0.types) return null;
    const r = files.rates, live = !!(r && Number.isFinite(r.sofr) && Number.isFinite(r.t10) && r.sofrOn && r.t10On);
    const rates = Object.assign({}, D0.rates, live ? { sofr: r.sofr, t10: r.t10, asOf: r.sofrOn > r.t10On ? r.t10On : r.sofrOn, live: true } : { live: false });
    const mk = files.market && files.market.zip && files.market.city ? files.market : null;
    const rents = rentTrend(files.benefits);
    const mkMonth = mk && mk.month ? Object.values(mk.month).sort()[0] : null;
    const prov = {
      rates: { live, observed: rates.asOf, fetched: live ? r.fetched || null : null, stale: days(rates.asOf, today) > STALE.rates },
      market: { live: !!mk, observed: mkMonth, fetched: mk ? mk.fetched || null : null, stale: !mkMonth || months(mkMonth, today) > STALE.market },
      growth: { live: !!(rents && rents.five != null), observed: rents ? rents.month : null, stale: !rents || months(rents.month, today) > STALE.growth },
    };
    return { D: Object.assign({}, D0, { rates }), market: mk, rents, prov, today };
  }

  // ---- one lot ----------------------------------------------------------------------------
  function inRing(pt, ring) {
    let c = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if ((yi > pt[1]) !== (yj > pt[1]) && pt[0] < (xj - xi) * (pt[1] - yi) / (yj - yi) + xi) c = !c;
    }
    return c;
  }
  function featureAt(fc, pt) {
    if (!fc) return null;
    return (fc.features || []).find((f) => {
      const g = f.geometry || {}, polys = g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : [];
      return polys.some((poly) => inRing(pt, poly[0]) && !poly.slice(1).some((hole) => inRing(pt, hole)));
    }) || null;
  }
  // Without the city's map of impact fee areas (layers.py), the area is estimated from where the lot is:
  // downtown zones, then the river and Division Street.
  function tifArea(fam, ll) {
    const [x, y] = ll;
    if (fam === "dt") return "Downtown";
    if (x < -117.48 && y < 47.665) return "West Plains";
    if (x < -117.425 && x > -117.48 && y < 47.645 && y > 47.6) return "Latah Valley";
    const river = [[-117.5, 47.72], [-117.475, 47.695], [-117.46, 47.678], [-117.447, 47.668], [-117.427, 47.662], [-117.405, 47.663], [-117.395, 47.672], [-117.37, 47.678], [-117.3, 47.69]];
    let ry = river[river.length - 1][1];
    for (let i = 1; i < river.length; i++) if (x <= river[i][0]) { const [a, b] = [river[i - 1], river[i]]; ry = a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]); break; }
    if (y < ry) return "South";
    return x > -117.4113 ? "Northeast" : "Northwest";
  }
  // layers: { mfte, qct, tifs, zips }, each a GeoJSON FeatureCollection or null.
  function site(p, layers, snap) {
    const ring = p.ringLL || [], n = Math.max(1, ring.length - 1);
    const mid = ring.slice(0, n).reduce((s, q) => [s[0] + q[0] / n, s[1] + q[1] / n], [0, 0]);
    const mf = featureAt(layers.mfte, mid), tf = featureAt(layers.tifs, mid), zp = featureAt(layers.zips, mid);
    const mapped = tf && snap.D.trafficFeePerHome.areas[(tf.properties || {}).area];
    const P = { id: p.id, fam: p.fam, limitFt: p.limitFt, floors: p.floors, footprintSqFt: p.footprintSqFt, floorAreaSqFt: p.floorAreaSqFt, lotSqFt: p.lotSqFt, landValue: p.landValue };
    return { P, mfte: mf ? (mf.properties || {}).area : null, qct: !!featureAt(layers.qct, mid), tif: mapped ? tf.properties.area : tifArea(p.fam, mid), tifMapped: !!mapped,
      zip: zp ? String((zp.properties || {}).zip) : null, layers: { mfte: !!layers.mfte, qct: !!layers.qct, tifs: !!layers.tifs, zips: !!layers.zips } };
  }

  // ---- what the lot allows (the Atlas's own envelope) ---------------------------------------
  const typeOf = (ctx, id) => ctx.snap.D.types.find((x) => x.id === id);
  const noLimit = (P) => P.fam === "dt" && !P.limitFt;   // the Atlas draws these at 12 floors; a tower can go higher
  const zFloors = (P) => (noLimit(P) ? 30 : P.floors || 0);
  const gfaMax = (P, floors) => (noLimit(P) ? (P.footprintSqFt || 0) * floors : Math.min(P.floorAreaSqFt || 0, (P.footprintSqFt || 0) * floors));
  function maxHomes(P, t, floors, size) {
    let u = Math.floor(gfaMax(P, floors) * t.eff / size);
    if (t.lotPerHome) u = Math.min(u, Math.floor((P.lotSqFt || 0) / t.lotPerHome));
    return Math.min(u, t.units[1]);
  }
  function why(t, P) {   // "" when the type can fit
    if (t.onlyDowntown && P.fam !== "dt") return "downtown only";
    const top = Math.min(t.floors[1], zFloors(P));
    if (top < t.floors[0]) return `zoning allows ${zFloors(P)} floors; it needs ${t.floors[0]}`;
    if (maxHomes(P, t, top, t.size[0]) < t.units[0]) return "too little floor area";
    return "";
  }
  function bounds(sc, ctx) {
    const P = ctx.site.P, t = typeOf(ctx, sc.type), top = Math.min(t.floors[1], zFloors(P));
    const sizeTop = Math.min(t.size[1], Math.floor(gfaMax(P, top) * t.eff / t.units[0] / 10) * 10);
    return { t, floors: [t.floors[0], top], size: [t.size[0], Math.max(t.size[0], sizeTop)], units: [t.units[0], Math.max(t.units[0], maxHomes(P, t, sc.floors, sc.size))] };
  }
  function settle(sc0, ctx) {   // the nearest scenario the lot allows
    const sc = copy(sc0), P = ctx.site.P;
    let b = bounds(sc, ctx);
    sc.floors = clamp(Math.round(sc.floors), b.floors[0], b.floors[1]);
    sc.size = clamp(Math.round(sc.size / 10) * 10, b.size[0], b.size[1]);
    while (sc.floors < b.floors[1] && maxHomes(P, b.t, sc.floors, sc.size) < b.t.units[0]) sc.floors++;
    while (sc.size > b.size[0] && maxHomes(P, b.t, sc.floors, sc.size) < b.t.units[0]) sc.size -= 10;
    b = bounds(sc, ctx);
    sc.units = clamp(Math.round(sc.units), b.units[0], b.units[1]);
    return sc;
  }
  // Numbers that follow the building: they reset when the type changes, and stay with it otherwise.
  const FOLLOW = ["cost", "rentHome", "saleHome", "tif", "hookups", "permits", "predev", "build", "lease", "opex"];
  function pickType(sc, id, ctx) {
    const t = typeOf(ctx, id), ov = Object.assign({}, sc.ov);
    FOLLOW.forEach((k) => delete ov[k]);
    return settle({ type: id, tenure: t.tenure, prog: "market", size: t.size[2], floors: Math.min(t.floorsStart || t.floors[1], zFloors(ctx.site.P)), units: 1e6, ov }, ctx);
  }

  const PROGRAMS = [
    { id: "market", name: "Market rate" },
    { id: "mfte12", name: "12-year MFTE", no: (sc, s) => !s.mfte ? "outside the MFTE areas" : sc.units < 4 ? "needs 4 or more homes" : sc.tenure === "sell" && "rentals only" },
    { id: "mfte8", name: "8-year MFTE", no: (sc, s) => s.mfte !== "STIA" ? "only in the Targeted Investment Area" : sc.units < 4 ? "needs 4 or more homes" : sc.tenure === "sell" && "rentals only" },
    { id: "lihtc", name: "4% LIHTC tax credits", no: (sc) => sc.tenure === "sell" ? "rentals only" : sc.units < 20 && "rarely works under about 20 homes" },
    { id: "p2p", name: "Parking 2 People", no: () => "only on lots that were public parking in June 2022" },
  ];
  const progNo = (g, sc, ctx) => (g.no ? g.no(sc, ctx.site) : "") || "";
  // Options this estimate can't price yet (issue 320): condos need warranty and liability insurance,
  // tax credits need an award. They are listed, never recommended ahead of an option we can price.
  const cond = (sc) => (sc.tenure === "sell" && sc.type !== "town" ? "condo" : sc.prog === "lihtc" ? "lihtc" : "");
  const target = (sc, ctx) => ("margin" in sc.ov ? sc.ov.margin : ctx.snap.D.defaults.benchmark);   // the reader's margin, or the industry's

  // ---- assumptions: ours, then the reader's own on top ---------------------------------------
  function zipRatio(key, ctx) {   // how this lot's ZIP code compares with the city on Zillow, for rents ("rent") and prices ("value", "condo")
    const mk = ctx.snap.market, z = mk && ctx.site.zip && mk.zip[ctx.site.zip], c = mk && mk.city[key];
    if (!z || !z[key] || !c) return null;
    return { ratio: clamp(z[key] / c, 0.7, 1.5), here: z[key], city: c };
  }
  const saleKey = (sc) => (sc.type === "town" ? "value" : "condo");
  function permitFee(D, value) {   // the city's 2026 building permit fee by value, plus plan review and the technology fee
    const f = D.permitFee, row = [...f.table].reverse().find((r) => value > r[0]) || f.table[0];
    const fee = row[1] + Math.max(0, value - row[3]) / 1000 * row[2];
    return Math.round((fee * (1 + f.planReview) * (1 + f.tech) + f.flat) / 100) * 100;
  }
  function defaults(sc, ctx) {
    const D = ctx.snap.D, P = ctx.site.P, t = typeOf(ctx, sc.type), u = sc.units, d = D.defaults, r = D.rates, R = ctx.snap.rents;
    return {
      land: P.landValue || Math.round((P.lotSqFt || 0) * (D.landPerLotSqFt[P.fam] || 12) / 1000) * 1000,
      cost: t.cost, soft: d.soft, permits: permitFee(D, u * sc.size / t.eff * (sc.ov.cost || t.cost)),
      tif: Math.round(D.trafficFeePerHome.areas[ctx.site.tif][sc.floors >= 3 ? 1 : 0] * u),
      hookups: (D.hookups.find(([n]) => u <= n) || D.hookups[D.hookups.length - 1])[1],
      rentHome: Math.round(D.rentPerSqFt750 * Math.pow(750 / sc.size, 0.35) * sc.size * ((zipRatio("rent", ctx) || {}).ratio || 1) / 5) * 5,
      saleHome: Math.round(D.salePerSqFt1400 * Math.pow(1400 / sc.size, 0.2) * sc.size * ((zipRatio(saleKey(sc), ctx) || {}).ratio || 1) / 1000) * 1000,
      vac: d.vac, opex: u <= 6 ? d.opexSmall : d.opexLarge, tax: d.tax, sellCost: d.sellCost,
      ltc: d.ltc, rate: r.sofr + r.constructionSpread, perm: r.t10 + r.permSpread, cap: d.cap, exit: d.exit,
      predev: t.predev, build: t.build + Math.min(10, u > 40 ? Math.round((u - 40) / 25) : 0),
      lease: Math.min(sc.tenure === "rent" ? 24 : 30, Math.max(2, Math.ceil(u / (sc.tenure === "rent" ? d.leasePerMonth : d.salesPerMonth)))),
      hold: d.hold, growth: R && R.five != null ? Math.round(R.five * 1000) / 1000 : d.growth, margin: d.margin,
    };
  }
  const assumptions = (sc, ctx) => Object.assign(defaults(sc, ctx), sc.ov);

  // ---- the money, month by month ------------------------------------------------------------
  function irr(flows) {
    const npv = (r) => flows.reduce((a, f, i) => a + f / Math.pow(1 + r, i), 0);
    let lo = -0.5, hi = 0.2;
    if (npv(lo) * npv(hi) > 0) return null;
    for (let i = 0; i < 80; i++) { const m = (lo + hi) / 2; if (npv(lo) * npv(m) <= 0) hi = m; else lo = m; }
    return Math.pow(1 + lo, 12) - 1;
  }

  function model(sc, ctx, a) {
    const D = ctx.snap.D, t = typeOf(ctx, sc.type), rent = sc.tenure === "rent";
    const units = sc.units, gfa = units * sc.size / t.eff;
    const hard = gfa * a.cost, soft = hard * a.soft, fees = a.tif + a.hookups + a.permits;
    const land = a.land, P0 = Math.max(1, Math.round(a.predev)), C = Math.max(1, Math.round(a.build)), L = Math.max(1, Math.round(a.lease));
    const holdYrs = Math.max(1, Math.round(a.hold));
    const mfteYrs = sc.prog === "mfte12" ? 12 : sc.prog === "mfte8" ? 8 : 0;
    const afford = sc.prog === "lihtc" ? 1 : sc.prog === "mfte12" ? (units >= 12 ? 0.3 : 0.25) : 0;
    const capRent = (sc.prog === "lihtc" ? D.affordableRentPerSqFt.lihtc60 : D.affordableRentPerSqFt.mfte80) * sc.size;
    const rentHome = a.rentHome * (1 - afford) + Math.min(a.rentHome, capRent) * afford;
    const budget = land + hard + soft + fees;
    const done = P0 + C, months = done + L + (rent ? holdYrs * 12 : 0);
    const spend = new Array(months + 1).fill(0);
    spend[0] += land;
    for (let m = 1; m <= P0; m++) spend[m] += soft * 0.4 / P0;
    for (let m = P0 + 1; m <= done; m++) spend[m] += (hard + soft * 0.6 + fees) / C;
    const eqNeed = budget * (1 - a.ltc);
    let noiEx = 0, noiFull = 0, value = 0, sales = 0, credits = 0;
    if (rent) {
      const pre = units * rentHome * 12 * (1 - a.vac) - units * a.opex;
      noiFull = pre / (1 + a.tax / a.cap);             // the tax follows the value, which follows the income
      noiEx = pre - land * a.tax;                      // MFTE: only the land is taxed
      value = noiFull / a.cap + (mfteYrs ? (noiEx - noiFull) * (1 - Math.pow(1.07, -mfteYrs)) / 0.07 : 0);
      if (sc.prog === "lihtc") credits = (hard + soft) * 0.9 * (ctx.site.qct ? 1.3 : 1) * 0.04 * 10 * 0.85;
    } else sales = units * a.saleHome * (1 - a.sellCost);
    let eqIn = 0, loan = 0, interest = 0, holding = 0, cost = 0, peakLoan = 0, short = 0;
    const flows = new Array(months + 1).fill(0);
    const put = (m, v) => { eqIn += v; flows[m] -= v; };   // investors pay
    for (let m = 0; m <= months; m++) {
      let need = spend[m];
      if (m <= done) { holding += land * a.tax / 12; need += land * a.tax / 12; }
      const building = !rent || m <= done + L;   // a sale project pays the construction rate until its sales repay the loan
      const intM = loan * (building ? a.rate : a.perm) / 12;
      if (building) { interest += intM; need += intM; } else flows[m] -= intM;
      cost += need;
      const fromEq = Math.min(need, Math.max(0, eqNeed - eqIn));
      const room = Math.max(0, a.ltc * cost - loan), fromLoan = Math.min(need - fromEq, room);   // the lender never lends past its share of cost
      put(m, need - fromLoan); loan += fromLoan;
      if (rent && m > done) {
        const yrs = (m - done - L) / 12, grow = Math.pow(1 + a.growth, Math.max(0, yrs));
        const n = (mfteYrs && yrs < mfteYrs ? noiEx : noiFull) * grow * Math.min(1, (m - done) / L) / 12;
        if (m > done + L) flows[m] += n;
        else if (n < 0) put(m, -n);
        else { const pay = Math.min(loan, n); loan -= pay; flows[m] += n - pay; }
        if (m === done + L && credits) { const pay = Math.min(loan, credits); loan -= pay; flows[m] += credits - pay; }
      }
      if (!rent && m > done) { const s = sales / L, pay = Math.min(loan, s); loan -= pay; flows[m] += s - pay; }
      peakLoan = Math.max(peakLoan, loan);
    }
    if (rent) flows[months] += noiFull * Math.pow(1 + a.growth, holdYrs) / (a.cap + a.exit) * 0.98 - loan;
    else if (loan > 0) { short = loan; put(months, loan); loan = 0; }   // sales fell short of the loan: investors pay off the rest
    const tdc = budget + interest + holding, worth = rent ? value + credits : sales, profit = worth - tdc;
    const back = flows.reduce((s, f, i) => s + (f > 0 || i > done + L ? f : 0), 0);
    return {
      t, a, rent, units, gfa, used: gfa / (ctx.site.P.floorAreaSqFt || 1), hard, soft, fees, land, interest, holding, tdc, value, sales, credits, worth,
      noi: mfteYrs ? noiEx : noiFull, profit, margin: profit / tdc, yoc: (mfteYrs ? noiEx : noiFull) / tdc,
      P0, C, L, holdYrs, eqIn, back, mult: back / eqIn, irr: irr(flows), peakLoan, short,
    };
  }

  // The most the project could pay for land and still make its target: the whole model is rerun at each
  // trial price, so interest, property tax, and MFTE's land tax move with it. 0 when even free land falls short.
  function maxLand(sc, ctx, a) {
    const goal = a.margin, at = (land) => model(sc, ctx, Object.assign({}, a, { land })).margin;
    if (!(at(0) >= goal)) return 0;
    let lo = 0, hi = Math.max(1e5, a.land);
    for (let i = 0; i < 40 && at(hi) >= goal; i++) hi *= 2;
    if (at(hi) >= goal) return hi;   // no sensible limit found
    for (let i = 0; i < 60 && hi - lo > 1; i++) { const mid = (lo + hi) / 2; if (at(mid) >= goal) lo = mid; else hi = mid; }
    return lo;
  }

  function evaluate(sc, ctx) {
    const a = assumptions(sc, ctx), m = model(sc, ctx, a);
    return Object.assign(m, { maxLand: maxLand(sc, ctx, a), cond: cond(sc) });
  }

  // ---- the recommendation: every option the lot allows, at the reader's target ------------------
  // Each option carries the scenario it was scored on, so "Show it" loads exactly that. The reader's own
  // numbers, the land price included, carry to every option; numbers that follow the building stay with
  // this building type and reset on another, as picking that type by hand does.
  function options(sc0, ctx) {
    const out = [], P = ctx.site.P;
    for (const t of ctx.snap.D.types) {
      if (why(t, P)) continue;
      const ov = Object.assign({}, sc0.ov);
      if (t.id !== sc0.type) FOLLOW.forEach((k) => delete ov[k]);
      for (const tenure of ["rent", "sell"]) for (const prog of ["market", "mfte12", "mfte8", "lihtc"]) {
        for (const size of [t.size[0], t.size[2], t.size[1]]) {
          const sc = settle({ type: t.id, tenure, prog, size, units: 1e6, floors: Math.min(t.floorsStart || t.floors[1], zFloors(P)), ov }, ctx);
          if (progNo(PROGRAMS.find((g) => g.id === prog), sc, ctx)) continue;   // eligibility after sizing
          const m = model(sc, ctx, assumptions(sc, ctx));
          out.push({ id: t.id, name: t.name, tenure, prog, size: sc.size, units: sc.units, floors: sc.floors, margin: m.margin, cond: cond(sc), scenario: sc });
        }
      }
    }
    out.sort((x, y) => (!!x.cond - !!y.cond) || y.margin - x.margin);   // options we can price first
    const seen = new Set();
    return out.filter((o) => { const k = o.id + o.tenure + o.cond; return !seen.has(k) && seen.add(k); });
  }

  const E = { snapshot, site, settle, bounds, pickType, why, noLimit, zFloors, PROGRAMS, progNo, cond, target, zipRatio, saleKey, defaults, assumptions, evaluate, options, maxLand, FOLLOW };
  if (typeof module !== "undefined" && module.exports) module.exports = E;
  else root.ProFormaEngine = E;
})(this);
