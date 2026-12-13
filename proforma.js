/* The Development Atlas pro forma (issue 314, beta): two tabs on a lot's card.
   "Does it pencil?" picks a building that fits the lot, sizes it, and shows the
   profit, the timeline, and a recommendation. "Your numbers" lets a reader type
   over any assumption. Assumptions live in data/proforma.json, each with its
   source; the lot's MFTE area and Qualified Census Tract come from layers/.
   Every choice and slider stays inside what the lot's zoning allows (the
   Atlas's own envelope: floors, footprint, and floor area). atlas.js calls
   ProForma.attach(parcel, card) when a lot's card opens. */
(function () {
  "use strict";

  // ---- format (house style: "$410,000", "$4.2 million", homes not units) --------
  const n0 = (v) => Math.round(v).toLocaleString("en-US");
  const usd = (v) => {
    const a = Math.abs(v), s = v < 0 ? "−" : "";
    if (a >= 1e6) return `${s}$${(a / 1e6).toFixed(a >= 1e8 ? 0 : 1)} million`;
    if (a >= 1e4) return `${s}$${n0(Math.round(a / 1000) * 1000)}`;
    return `${s}$${n0(a)}`;
  };
  const pct = (v, d = 0) => `${(v * 100).toFixed(d)}%`;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // ---- data: assumptions and the two map layers, loaded once ----------------------
  let D = null, MFTE = null, QCT = null, RENTS = null, MARKET = null, TIFS = null, ZIPS = null;
  const json = (u) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  let loading = null;   // fetched when the first lot opens, not on page load
  const ready = () => loading || (loading = Promise.all([json("/data/proforma.json"), json("/layers/mfte.geojson"), json("/layers/qct.geojson"), json("/data/benefits.json"),
    json("/data/rates.json"), json("/data/market.json"), json("/layers/impact-fees.geojson"), json("/layers/zips.geojson")])
    .then(([d, m, q, b, r, mk, t, z]) => {
      D = d; MFTE = m; QCT = q; RENTS = rentTrend(b); MARKET = mk && mk.zip ? mk : null; TIFS = t; ZIPS = z;
      if (D && r && r.sofr && r.t10) Object.assign(D.rates, { sofr: r.sofr, t10: r.t10, asOf: r.sofrOn > r.t10On ? r.t10On : r.sofrOn, live: true });   // market.py, weekly
    }));

  // Zillow by ZIP code (market.py): how this lot's ZIP compares with the city, for rents ("rent") and prices ("value", "condo").
  function zipRatio(key) {
    const z = MARKET && lot.zip && MARKET.zip[lot.zip], c = MARKET && MARKET.city[key];
    if (!z || !z[key] || !c) return null;
    return { ratio: clamp(z[key] / c, 0.7, 1.5), here: z[key], city: c };
  }
  const saleKey = () => (st.type === "town" ? "value" : "condo");

  // Rent growth from Zillow's rent index for the city (benefits.py keeps it monthly): yearly change over 5 and 10 years.
  function rentTrend(b) {
    const rows = (b && b.rentMonthly && b.rentMonthly.rows) || [];
    if (rows.length < 61) return null;
    const by = new Map(rows.map((r) => [r.month, r.rent])), last = rows[rows.length - 1];
    const back = (n) => by.get(`${+last.month.slice(0, 4) - n}${last.month.slice(4)}`);
    const g = (n) => (back(n) ? Math.pow(last.rent / back(n), 1 / n) - 1 : null);
    return { five: g(5), ten: g(10), month: last.month, rent: last.rent };
  }
  const dayName = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."][m - 1]} ${d}, ${y}`; };
  const monthName = (ym) => { const [y, m] = ym.split("-").map(Number); return `${["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."][m - 1]} ${y}`; };

  // The city's transportation impact fee service areas (SMC 17D.075, Appendix B) are only a PDF map,
  // so the area is estimated from where the lot is: downtown zones, then the river and Division Street.
  function tifArea(p, ll) {
    const [x, y] = ll;
    if (p.fam === "dt") return "Downtown";
    if (x < -117.48 && y < 47.665) return "West Plains";
    if (x < -117.425 && x > -117.48 && y < 47.645 && y > 47.6) return "Latah Valley";
    const river = [[-117.5, 47.72], [-117.475, 47.695], [-117.46, 47.678], [-117.447, 47.668], [-117.427, 47.662], [-117.405, 47.663], [-117.395, 47.672], [-117.37, 47.678], [-117.3, 47.69]];
    let ry = river[river.length - 1][1];
    for (let i = 1; i < river.length; i++) if (x <= river[i][0]) { const [a, b] = [river[i - 1], river[i]]; ry = a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]); break; }
    if (y < ry) return "South";
    return x > -117.4113 ? "Northeast" : "Northwest";
  }
  function permitFee(value) {   // the city's 2026 building permit fee by value, plus plan review and the technology fee
    const f = D.permitFee, row = [...f.table].reverse().find((r) => value > r[0]) || f.table[0];
    const fee = row[1] + Math.max(0, value - row[3]) / 1000 * row[2];
    return Math.round((fee * (1 + f.planReview) * (1 + f.tech) + f.flat) / 100) * 100;
  }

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

  const TIER = { Spokane: ["Spokane", "local"], "Wash.": ["Wash.", "state"], "U.S.": ["U.S.", "us"], est: ["Placeholder", "est"] };
  const tag = (k) => {
    const t = typeOf(st.type), s = k === "cost" ? ["Wash.", t.costSrc] : k === "land" && P.landValue ? ["Spokane", "County assessed land value for this lot; sale prices often run higher"]
      : k === "tif" ? ["Spokane", `${D.sources.tif[1]}: ${lot.tif}${lot.tifMapped ? "" : " (estimated from the lot’s location; the city’s map decides)"}`]
      : k === "rent" && zipRatio("rent") ? ((z) => ["Spokane", `A placeholder level for new apartments, adjusted for ZIP code ${lot.zip}: Zillow’s typical rent there is $${n0(z.here)}, against $${n0(z.city)} citywide (${monthName(MARKET.month.rent)})`])(zipRatio("rent"))
      : k === "sale" && zipRatio(saleKey()) ? ((z) => ["Spokane", `A placeholder level for new homes, adjusted for ZIP code ${lot.zip}: Zillow’s typical ${saleKey() === "condo" ? "condo" : "home"} value there is ${usd(z.here)}, against ${usd(z.city)} citywide${MARKET.newHome ? `. New homes in the Spokane area sold for a median ${usd(MARKET.newHome.price)} in ${monthName(MARKET.newHome.month)}` : ""}`])(zipRatio(saleKey()))
      : (k === "rate" || k === "perm") && D.rates.live ? ["U.S.", `${k === "rate" ? `SOFR (New York Fed), ${pct(D.rates.sofr, 2)}, plus ${D.rates.constructionSpread * 100} points` : `10-year Treasury, ${pct(D.rates.t10, 2)}, plus ${D.rates.permSpread * 100} points`}; updated weekly, as of ${dayName(D.rates.asOf)}`]
      : k === "growth" && RENTS ? ["Spokane", `${D.sources.growth[1]}: ${pct(RENTS.five, 1)} a year over the five years to ${monthName(RENTS.month)}${RENTS.ten ? `, ${pct(RENTS.ten, 1)} over 10` : ""}`]
      : D.sources[k];
    if (!s) return "";
    const [name, cls] = TIER[s[0]] || TIER.est;
    return `<span class="pf__src"><b class="pf__tier pf__tier--${cls}">${name}</b> ${esc(s[1])}</span>`;
  };

  // ---- state ---------------------------------------------------------------------
  const st = { ov: {} };
  let P = null, lot = null, card = null, tab = "z";
  const TYPES = () => D.types;
  const typeOf = (id) => D.types.find((x) => x.id === id);

  // ---- what the lot allows (the Atlas's own envelope) ---------------------------------
  const noLimit = () => P.fam === "dt" && !P.limitFt;   // the Atlas draws these at 12 floors; a tower can go higher
  const zFloors = () => (noLimit() ? 30 : P.floors || 0);
  const gfaMax = (floors) => (noLimit() ? (P.footprintSqFt || 0) * floors : Math.min(P.floorAreaSqFt || 0, (P.footprintSqFt || 0) * floors));
  function maxHomes(t, floors, size) {
    let u = Math.floor(gfaMax(floors) * t.eff / size);
    if (t.lotPerHome) u = Math.min(u, Math.floor((P.lotSqFt || 0) / t.lotPerHome));
    return Math.min(u, t.units[1]);
  }
  function why(t) {   // "" when the type can fit
    if (t.onlyDowntown && P.fam !== "dt") return "downtown only";
    const top = Math.min(t.floors[1], zFloors());
    if (top < t.floors[0]) return `zoning allows ${zFloors()} floors; it needs ${t.floors[0]}`;
    if (maxHomes(t, top, t.size[0]) < t.units[0]) return "too little floor area";
    return "";
  }
  function bounds() {
    const t = typeOf(st.type), top = Math.min(t.floors[1], zFloors());
    const sizeTop = Math.min(t.size[1], Math.floor(gfaMax(top) * t.eff / t.units[0] / 10) * 10);
    return { t, floors: [t.floors[0], top], size: [t.size[0], Math.max(t.size[0], sizeTop)], units: [t.units[0], Math.max(t.units[0], maxHomes(t, st.floors, st.size))] };
  }
  function settle() {
    let b = bounds();
    st.floors = clamp(Math.round(st.floors), b.floors[0], b.floors[1]);
    st.size = clamp(Math.round(st.size / 10) * 10, b.size[0], b.size[1]);
    while (st.floors < b.floors[1] && maxHomes(b.t, st.floors, st.size) < b.t.units[0]) st.floors++;
    while (st.size > b.size[0] && maxHomes(b.t, st.floors, st.size) < b.t.units[0]) st.size -= 10;
    b = bounds();
    st.units = clamp(Math.round(st.units), b.units[0], b.units[1]);
  }

  const PROGRAMS = [
    { id: "market", name: "Market rate" },
    { id: "mfte12", name: "12-year MFTE", no: () => !lot.mfte ? "outside the MFTE areas" : st.units < 4 ? "needs 4 or more homes" : st.tenure === "sell" && "rentals only" },
    { id: "mfte8", name: "8-year MFTE", no: () => lot.mfte !== "STIA" ? "only in the Targeted Investment Area" : st.units < 4 ? "needs 4 or more homes" : st.tenure === "sell" && "rentals only" },
    { id: "lihtc", name: "4% LIHTC tax credits", no: () => st.tenure === "sell" ? "rentals only" : st.units < 20 && "rarely works under about 20 homes" },
    { id: "p2p", name: "Parking 2 People", no: () => "only on lots that were public parking in June 2022" },
  ];
  const progNo = (g) => (g.no ? g.no() : "") || "";
  // Options this estimate can't price yet (issue 320): condos need warranty and liability insurance, tax credits need an award.
  // They are listed, never recommended ahead of an option we can price.
  const cond = (tenure, id, prog) => (tenure === "sell" && id !== "town" ? "condo" : prog === "lihtc" ? "lihtc" : "");
  const COND = {
    condo: ["Needs a warranty quote", "Condos carry warranty and defect-liability costs this estimate doesn’t include yet. Buildings of up to 12 homes and four floors may qualify for a cheaper insured warranty under recent state law. Get a quote before relying on these numbers."],
    lihtc: ["Needs a tax-credit award", "Tax credits are awarded competitively by the Washington State Housing Finance Commission. This assumes an award."],
  };

  // ---- assumptions: ours, then the reader's own on top ---------------------------------
  function defaults() {
    const t = typeOf(st.type), u = st.units, d = D.defaults, r = D.rates;
    return {
      land: P.landValue || Math.round((P.lotSqFt || 0) * (D.landPerLotSqFt[P.fam] || 12) / 1000) * 1000,
      cost: t.cost, soft: d.soft, permits: permitFee(u * st.size / t.eff * (st.ov.cost || t.cost)),
      tif: Math.round(D.trafficFeePerHome.areas[lot.tif][st.floors >= 3 ? 1 : 0] * u),
      hookups: (D.hookups.find(([n]) => u <= n) || D.hookups[D.hookups.length - 1])[1],
      rentHome: Math.round(D.rentPerSqFt750 * Math.pow(750 / st.size, 0.35) * st.size * ((zipRatio("rent") || {}).ratio || 1) / 5) * 5,
      saleHome: Math.round(D.salePerSqFt1400 * Math.pow(1400 / st.size, 0.2) * st.size * ((zipRatio(saleKey()) || {}).ratio || 1) / 1000) * 1000,
      vac: d.vac, opex: u <= 6 ? d.opexSmall : d.opexLarge, tax: d.tax, sellCost: d.sellCost,
      ltc: d.ltc, rate: r.sofr + r.constructionSpread, perm: r.t10 + r.permSpread, cap: d.cap, exit: d.exit,
      predev: t.predev, build: t.build + Math.min(10, u > 40 ? Math.round((u - 40) / 25) : 0),
      lease: Math.min(st.tenure === "rent" ? 24 : 30, Math.max(2, Math.ceil(u / (st.tenure === "rent" ? d.leasePerMonth : d.salesPerMonth)))),
      hold: d.hold, growth: RENTS && RENTS.five != null ? Math.round(RENTS.five * 1000) / 1000 : d.growth, margin: d.margin,
    };
  }
  const A = (ov = st.ov) => Object.assign(defaults(), ov);

  // ---- the money, month by month ----------------------------------------------------
  function irr(flows) {
    const npv = (r) => flows.reduce((a, f, i) => a + f / Math.pow(1 + r, i), 0);
    let lo = -0.5, hi = 0.2;
    if (npv(lo) * npv(hi) > 0) return null;
    for (let i = 0; i < 80; i++) { const m = (lo + hi) / 2; if (npv(lo) * npv(m) <= 0) hi = m; else lo = m; }
    return Math.pow(1 + lo, 12) - 1;
  }

  function model(a = A()) {
    const t = typeOf(st.type), rent = st.tenure === "rent";
    const units = st.units, gfa = units * st.size / t.eff;
    const hard = gfa * a.cost, soft = hard * a.soft, fees = a.tif + a.hookups + a.permits;
    const land = a.land, P0 = Math.max(1, Math.round(a.predev)), C = Math.max(1, Math.round(a.build)), L = Math.max(1, Math.round(a.lease));
    const holdYrs = Math.max(1, Math.round(a.hold));
    const mfteYrs = st.prog === "mfte12" ? 12 : st.prog === "mfte8" ? 8 : 0;
    const afford = st.prog === "lihtc" ? 1 : st.prog === "mfte12" ? (units >= 12 ? 0.3 : 0.25) : 0;
    const capRent = (st.prog === "lihtc" ? D.affordableRentPerSqFt.lihtc60 : D.affordableRentPerSqFt.mfte80) * st.size;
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
      if (st.prog === "lihtc") credits = (hard + soft) * 0.9 * (lot.qct ? 1.3 : 1) * 0.04 * 10 * 0.85;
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
      t, a, rent, units, gfa, used: gfa / (P.floorAreaSqFt || 1), hard, soft, fees, land, interest, holding, tdc, value, sales, credits, worth,
      noi: mfteYrs ? noiEx : noiFull, profit, margin: profit / tdc, yoc: (mfteYrs ? noiEx : noiFull) / tdc,
      maxLand: worth / (1 + a.margin) - (tdc - land), P0, C, L, holdYrs, eqIn, back, mult: back / eqIn, irr: irr(flows), peakLoan, short,
    };
  }

  // ---- the recommendation: every option the lot allows, at the reader's target ------------
  // Each option is scored on exactly the scenario "Show it" loads (issue 320): the reader's own numbers, the
  // land price included, carry to every option; numbers that follow the building (cost, rent, fees, timing)
  // stay with this building type and reset on another, as picking that type by hand does.
  const FOLLOW = ["cost", "rentHome", "saleHome", "tif", "hookups", "permits", "predev", "build", "lease", "opex"];
  function best() {
    const keep = JSON.stringify(st), cur = st.type, out = [];
    for (const t of TYPES()) {
      if (why(t)) continue;
      const ov = Object.assign({}, st.ov);
      if (t.id !== cur) FOLLOW.forEach((k) => delete ov[k]);
      for (const tenure of ["rent", "sell"]) for (const prog of ["market", "mfte12", "mfte8", "lihtc"]) {
        for (const size of [t.size[0], t.size[2], t.size[1]]) {
          Object.assign(st, { type: t.id, tenure, prog, size, units: 1e6, floors: Math.min(t.floorsStart || t.floors[1], zFloors()), ov: Object.assign({}, ov) });
          settle();
          if (progNo(PROGRAMS.find((g) => g.id === prog))) continue;   // eligibility after sizing
          const m = model();
          out.push({ id: t.id, name: t.name, tenure, prog, size: st.size, units: st.units, floors: st.floors, margin: m.margin, cond: cond(tenure, t.id, prog) });
        }
      }
    }
    Object.assign(st, JSON.parse(keep));
    out.sort((x, y) => (!!x.cond - !!y.cond) || y.margin - x.margin);   // options we can price first
    const seen = new Set();
    return out.filter((o) => { const k = o.id + o.tenure + o.cond; return !seen.has(k) && seen.add(k); });
  }
  const PROG_SHORT = { market: "", mfte12: ", with a 12-year MFTE", mfte8: ", with an 8-year MFTE", lihtc: ", with tax credits" };
  const optName = (o) => (["tri", "four"].includes(o.id) ? `A ${o.name.toLowerCase()}` : o.id === "town" ? `${o.units} townhomes` : `${o.units} homes in ${o.id === "walk" ? "walk-up flats" : o.id === "pod" ? "a 5-over-1" : o.id === "high" ? "a high-rise" : "a mid-rise"}`) +
    ` ${o.tenure === "rent" ? "to rent" : o.id === "town" ? "to sell" : "sold as condos"}${PROG_SHORT[o.prog]}`;
  function applyOpt(o) { if (o.id !== st.type) pickType(o.id); Object.assign(st, { tenure: o.tenure, prog: o.prog, size: o.size, units: o.units, floors: o.floors }); settle(); }

  // ---- pieces -------------------------------------------------------------------------
  function verdict(m, small) {
    const good = m.margin >= m.a.margin;
    const head = m.profit >= 0 ? `${usd(m.profit)} profit, ${pct(m.margin)} of cost` : `A loss of ${usd(-m.profit)}, ${pct(-m.margin)} of cost`;
    return `<div class="pf__verdict ${good ? "is-good" : "is-bad"}${small ? " is-small" : ""}">
      <p class="pf__vk">${good ? "Pencils" : "Doesn’t pencil"} <span>against a ${pct(m.a.margin)} target</span></p>
      <p class="pf__big"><strong>${head}</strong></p>
      ${small ? "" : `<p class="pf__vs">${m.maxLand > 0 ? `It could pay up to <strong>${usd(m.maxLand)}</strong> for the land, which we put at ${usd(m.land)}.` : `It falls short even if the land were free.`}</p>`}
    </div>`;
  }
  function costBar(m) {
    const need = m.tdc * (1 + m.a.margin), top = Math.max(need, m.worth) * 1.04;
    const w = (v) => `${(Math.max(0, v) / top * 100).toFixed(2)}%`;
    const segs = [["land", m.land, "Land"], ["hard", m.hard, "Building"], ["soft", m.soft + m.fees, "Design and fees"], ["fin", m.interest + m.holding, "Interest"], ["profit", need - m.tdc, "Profit needed"]];
    const right = m.worth / top > 0.55;
    return `<figure class="pf__cb">
      <div class="pf__cbbar" role="img" aria-label="Costs of ${usd(m.tdc)} plus ${usd(need - m.tdc)} of profit needed, against ${m.rent ? "a value" : "sales"} of ${usd(m.worth)}">${segs.map(([c, v, l]) => `<i class="pf__seg pf__seg--${c}" style="width:${w(v)}" title="${l}: ${usd(v)}"></i>`).join("")}
        <b class="pf__cbmark${right ? " is-right" : ""}" style="left:${w(m.worth)}"><span>${m.rent ? "Value when leased" : "Sales"}, ${usd(m.worth)}</span></b></div>
      <figcaption class="pf__key">${segs.map(([c, , l]) => `<span><i class="pf__seg--${c}"></i>${l}</span>`).join("")}</figcaption>
    </figure>`;
  }
  function slider(k, label, val, min, max, step, value, note) {   // a number the reader moves stays put, marked, until Undo
    const locked = min >= max, id = `pf-sl-${k.replace("ov.", "")}`, key = k.startsWith("ov.") && k.slice(3), mine = key && key in st.ov;
    return `<div class="pf__sl${locked ? " is-locked" : ""}${mine ? " is-mine" : ""}"><span class="pf__sll"><label for="${id}">${label}</label> <b>${val}</b>${note ? ` <em class="pf__note">${note}</em>` : ""}${mine ? ` <button type="button" class="pf__link pf__undo" data-reset="${key}">Undo</button>` : ""}</span>
      <input type="range" id="${id}" data-k="${k}" min="${min}" max="${locked ? min + step : max}" step="${step}" value="${value}" ${locked ? "disabled" : ""}></div>`;
  }
  const target = () => ("margin" in st.ov ? st.ov.margin : D.defaults.benchmark);   // the reader's margin, or the industry's

  // ---- tab: Does it pencil? -------------------------------------------------------------
  function notAvail(progs) {   // "Not available: 12-year MFTE and 8-year MFTE (rentals only); …", grouped by reason
    const by = new Map();
    progs.filter(([, no]) => no).forEach(([g, no]) => by.set(no, (by.get(no) || []).concat(g.name)));
    if (!by.size) return "";
    const list = (a) => a.length < 3 ? a.join(" and ") : `${a.slice(0, -1).join(", ")}, and ${a[a.length - 1]}`;
    return `Not available: ${[...by].map(([no, names]) => `${list(names)} (${no})`).join("; ")}.`;
  }
  function simpleHtml() {
    settle();
    const b = bounds(), m = model(), t = m.t, a = m.a, rent = m.rent, d = defaults();
    const goal = target(), theirs = "margin" in st.ov, r = best(), top = r[0], ok = top && !top.cond && top.margin >= goal;
    const beat = top && !top.cond && r.find((o) => o.cond && o.margin > top.margin);   // an option we can't price that looks better
    const showing = top && top.id === st.type && top.tenure === st.tenure && top.prog === st.prog && top.units === st.units && top.size === st.size;
    const rec = top ? `<div class="pf__rec ${ok ? "is-good" : ""}">
        <div class="pf__rectop"><div>
          <p class="pf__reck">${ok ? "Most likely to pencil" : top.cond && top.margin >= goal ? "Might pencil" : "Closest to penciling"}</p>
          <p class="pf__recm">${optName(top)}: ${pct(top.margin, !ok && Math.round(top.margin * 100) >= Math.round(goal * 100) ? 1 : 0)} profit on cost${ok || top.margin >= goal ? "" : `, short of ${theirs ? "your" : "the usual"} ${pct(goal)}`}.${top.cond ? ` ${COND[top.cond][0]}.` : ""}</p></div>
          ${showing ? `<span class="pf__recon">Shown below</span>` : `<button type="button" class="pf__try" data-try="0">Show it</button>`}</div>
        ${beat ? `<p class="pf__fine2">${optName(beat)} might reach ${pct(beat.margin)}, but it ${COND[beat.cond][0].toLowerCase()}, which this estimate leaves out.</p>` : ""}
        ${r.length > 1 ? `<details class="pf__recmore"><summary>See the other options</summary><ol>${r.slice(1, 5).map((o, i) => `<li><button type="button" class="pf__link" data-try="${i + 1}">${optName(o)}</button><span class="pf__recp">${pct(o.margin)}</span>${o.cond ? `<em>${COND[o.cond][0]}</em>` : ""}</li>`).join("")}</ol>
        <p class="pf__fine2">Every building this lot allows, ranked by profit on cost against ${theirs ? `your ${pct(goal)} target` : `a ${pct(goal)} benchmark`}. Condos and tax-credit projects come after the rest: their warranty insurance and credit awards aren’t priced here, so treat them as possibilities, not answers.</p></details>` : ""}
      </div>` : "";
    const fit = TYPES().filter((x) => !why(x)), nofit = TYPES().filter((x) => why(x) && !(x.onlyDowntown && P.fam !== "dt"));
    const progs = PROGRAMS.map((g) => [g, progNo(g)]);
    const used = Math.round(m.used * 100);
    const span = m.P0 + m.C + m.L + (rent ? m.holdYrs * 12 : 0);
    const tl = [["Design and permits", m.P0, "pre"], ["Construction", m.C, "build"], [rent ? "Lease-up" : "Sales", m.L, "lease"]];
    if (rent) tl.push(["Own and rent", m.holdYrs * 12, "hold"]);
    const unitsNote = t.units[0] === t.units[1] ? "set by type" : b.units[1] === t.units[1] ? "most for this type" : `${b.units[1]} fit`;
    const ret = m.back <= 0 ? `Investors would put in ${usd(m.eqIn)} and lose it.`
      : m.back < m.eqIn ? `Investors put in ${usd(m.eqIn)} and get back ${usd(m.back)} over ${(span / 12).toFixed(1)} years: a loss.`
      : `Investors put in ${usd(m.eqIn)} and get back ${usd(m.back)} over ${(span / 12).toFixed(1)} years${m.irr == null ? "" : `, a return of about <strong>${pct(m.irr)}</strong> a year`}.`;
    const sale = rent && m.back > 0 ? ` That includes selling the building after ${m.holdYrs} years, at a cap rate ${pct(a.exit, 2)} higher than today’s.` : "";
    const nOv = Object.keys(st.ov).length;
    return `
      ${rec}
      <section class="pf__sec"><h3 class="pf__h"><span>1</span>What to build</h3>
        <div class="pf__chips" role="group" aria-label="Building">${fit.map((x) => `<button type="button" class="pf__chip" data-type="${x.id}" aria-pressed="${x.id === st.type}">${x.name}</button>`).join("")}</div>
        <p class="pf__what"><b>${t.name}.</b> ${esc(t.what)}</p>
        <div class="pf__row2">
          <div class="pf__seg2" role="group" aria-label="Rent or sell"><button type="button" data-ten="rent" aria-pressed="${rent}">Rent</button><button type="button" data-ten="sell" aria-pressed="${!rent}">${t.id === "town" ? "Sell" : "Sell as condos"}</button></div>
          <label class="pf__selw"><span class="visually-hidden">Program</span><select class="pf__sel" data-prog>${progs.filter(([, no]) => !no).map(([g]) => `<option value="${g.id}"${g.id === st.prog ? " selected" : ""}>${g.name}</option>`).join("")}</select></label>
        </div>
        ${cond(st.tenure, t.id, st.prog) ? `<p class="pf__no pf__no--warn">${COND[cond(st.tenure, t.id, st.prog)][1]}</p>` : ""}
        <p class="pf__no">${nofit.length ? `Won’t fit here: ${nofit.map((x) => `${x.name.toLowerCase()} (${why(x)})`).join("; ")}. ` : ""}${notAvail(progs)}</p>
      </section>
      <section class="pf__sec"><h3 class="pf__h"><span>2</span>How big</h3>
        ${noLimit() ? `<p class="pf__use">${n0(st.units)} homes of about ${n0(st.size)} sq. ft. on ${st.floors} floors. Zoning sets no height limit here.</p>`
          : `<p class="pf__use">${n0(st.units)} homes of about ${n0(st.size)} sq. ft. use ${used}% of the floor area zoning allows.${used >= 97 ? ` <span class="pf__max">Maxed out</span>` : ""}</p>
        <div class="pf__usebar" aria-hidden="true"><i style="width:${Math.min(100, used)}%"></i></div>`}
        <div class="pf__sliders pf__sliders--3">
          ${slider("units", "Homes", n0(st.units), b.units[0], b.units[1], 1, st.units, unitsNote)}
          ${slider("size", "Size", n0(st.size), b.size[0], b.size[1], 10, st.size, "sq. ft. each")}
          ${slider("floors", "Floors", st.floors, b.floors[0], b.floors[1], 1, st.floors, b.floors[1] < t.floors[1] ? "zoning’s limit" : "")}
        </div>
      </section>
      <section class="pf__sec"><h3 class="pf__h"><span>3</span>Does it pencil?</h3>
        ${verdict(m)}
        ${costBar(m)}
        <div class="pf__sliders">
          ${slider("ov.cost", "Building cost", `$${n0(a.cost)}`, 120, 500, 5, a.cost, "a sq. ft.")}
          ${rent ? slider("ov.rentHome", "Rent", `$${n0(a.rentHome)}`, Math.round(d.rentHome * 0.5 / 25) * 25, Math.round(d.rentHome * 1.6 / 25) * 25, 25, a.rentHome, "a month")
                 : slider("ov.saleHome", "Sale price", usd(a.saleHome), Math.round(d.saleHome * 0.5 / 5000) * 5000, Math.round(d.saleHome * 1.6 / 5000) * 5000, 5000, a.saleHome, "a home")}
          ${rent ? slider("ov.cap", "Cap rate", pct(a.cap, 2), 0.045, 0.08, 0.0025, a.cap, "a typical assumption") : ""}
          ${slider("ov.margin", "Profit needed", pct(a.margin), 0.05, 0.3, 0.01, a.margin, "of cost")}
        </div>
      </section>
      <section class="pf__sec"><h3 class="pf__h"><span>4</span>Timeline and return</h3>
        <div class="pf__tlbar" aria-hidden="true">${tl.map(([, v, c]) => `<i class="pf__tl pf__tl--${c}" style="width:${(v / span * 100).toFixed(2)}%"></i>`).join("")}</div>
        <p class="pf__key">${tl.map(([l, v, c]) => `<span><i class="pf__tl--${c}"></i>${l}, ${c === "hold" ? `${m.holdYrs} years` : `${v} months`}</span>`).join("")}</p>
        <p class="pf__ret">${ret}${sale}</p>
        ${rent ? `<div class="pf__sliders">${slider("ov.hold", "Sell after", `${m.holdYrs} years`, 3, 15, 1, m.holdYrs, "changes the investors’ return, not the verdict")}</div>` : ""}
      </section>
      <button type="button" class="pf__go" data-tab-go="a">${nOv ? `Edit your ${nOv === 1 ? "own number" : `${nOv} own numbers`}` : "Use your own numbers"}</button>
      <p class="atlas__fine">A rough, beta estimate for curious readers, not financial advice or an appraisal. Several inputs are placeholders until local figures arrive; each is labeled in Your numbers.</p>`;
  }

  // ---- tab: Your numbers ------------------------------------------------------------------
  // [key, label, unit, step, source, rent/sell only]
  const FIELDS = [
    ["The site", [["units", "Homes", "", 1, "site"], ["size", "Average home", "sq. ft.", 10, "site"], ["floors", "Floors", "", 1, "site"], ["land", "Land price", "$", 1000, "land"]]],
    ["Building costs", [["cost", "Building cost", "$ a sq. ft.", 1, "cost"], ["soft", "Design, engineering, and legal", "% of building", 0.5, "soft"],
      ["permits", "Building permit and plan review", "$", 100, "permits"], ["tif", "Traffic impact fees", "$", 100, "tif"], ["hookups", "Water and sewer hookups", "$", 100, "gfc"]]],
    ["Income", [["rentHome", "Rent", "$ a month a home", 5, "rent", "rent"], ["vac", "Vacancy", "%", 0.5, "vac", "rent"], ["opex", "Upkeep, insurance, management", "$ a home a year", 50, "opex", "rent"],
      ["tax", "Property tax", "% of value", 0.01, "tax", "rent"], ["cap", "Cap rate", "%", 0.05, "cap", "rent"], ["saleHome", "Sale price", "$ a home", 1000, "sale", "sell"], ["sellCost", "Selling costs", "%", 0.5, "sellcost", "sell"]]],
    ["Financing", [["ltc", "Loan, share of cost", "%", 1, "ltc"], ["rate", "Construction loan rate", "%", 0.05, "rate"], ["perm", "Long-term loan rate", "%", 0.05, "perm", "rent"]]],
    ["Timeline and return", [["predev", "Design and permits", "months", 1, "predev"], ["build", "Construction", "months", 1, "time"], ["lease", "Lease-up or sales", "months", 1, "lease"],
      ["hold", "Sell after", "years", 1, "hold", "rent"], ["growth", "Rent growth", "% a year", 0.1, "growth", "rent"], ["exit", "Cap rate rise by the sale", "points", 0.05, "exit", "rent"], ["margin", "Profit needed", "% of cost", 0.5, "margin"]]],
  ];
  const isPct = (k) => ["soft", "vac", "tax", "cap", "sellCost", "ltc", "rate", "perm", "growth", "exit", "margin"].includes(k);
  function advHtml() {
    settle();
    const b = bounds(), d = defaults(), a = A(), m = model(a), rent = m.rent;
    const show = (k, v) => isPct(k) ? +(v * 100).toFixed(2) : Math.round(v);
    const fmt = (k, unit, v) => isPct(k) ? `${show(k, v)}%` : unit.startsWith("$") ? `$${n0(v)}` : n0(v);
    const row = ([k, label, unit, step, src, only]) => {
      if (only && only !== st.tenure) return "";
      if (src === "site") {
        const [lo, hi] = b[k];
        return `<tr><th scope="row"><label for="pf-${k}">${label}</label></th><td><span class="pf__inw"><input class="pf__in" id="pf-${k}" type="number" inputmode="numeric" data-site="${k}" value="${st[k]}" min="${lo}" max="${hi}" step="${step}"${lo === hi ? " disabled" : ""}><span class="pf__u">${unit}</span></span>
          <span class="pf__src">${lo === hi ? "Set by the building type and the lot" : `This lot allows ${n0(lo)}–${n0(hi)}`}</span></td></tr>`;
      }
      const mine = k in st.ov;
      return `<tr class="${mine ? "is-mine" : ""}"><th scope="row"><label for="pf-${k}">${label}</label></th><td><span class="pf__inw"><input class="pf__in" id="pf-${k}" type="number" inputmode="decimal" data-ov="${k}" value="${show(k, a[k])}" step="${step}"><span class="pf__u">${unit}</span></span>
        ${mine ? `<span class="pf__src"><b class="pf__tier pf__tier--mine">Yours</b> Ours is ${fmt(k, unit, d[k])}. <button type="button" class="pf__link" data-reset="${k}">Undo</button></span>` : tag(src)}</td></tr>`;
    };
    const nOv = Object.keys(st.ov).length;
    const res = [
      ["Total cost", `${usd(m.tdc)}, or ${usd(m.tdc / m.units)} a home`],
      ["Land, building, design and fees", `${usd(m.land)}; ${usd(m.hard)}; ${usd(m.soft + m.fees)}`],
      ["Interest and holding", usd(m.interest + m.holding)],
      ...(rent ? [["Net operating income", `${usd(m.noi)} a year`], ["Value when leased", usd(m.value)], ["Yield on cost", pct(m.yoc, 1)]] : [["Sales, after costs", usd(m.sales)]]),
      ...(m.credits ? [["Tax-credit equity", usd(m.credits)]] : []),
      ["Investors", `${usd(m.eqIn)} in; ${usd(Math.max(0, m.back))} back${m.irr != null && m.back > m.eqIn ? `; ${pct(m.irr, 1)} a year` : ""}`],
      ["Most it could pay for land", m.maxLand > 0 ? usd(m.maxLand) : "Nothing"],
    ];
    return `
      <div class="pf__pin">${verdict(m, true)}<p class="pf__pinsub">${optName({ id: st.type, name: m.t.name, units: st.units, tenure: st.tenure, prog: st.prog })}</p></div>
      <p class="pf__intro">Type over any number. Yours are marked, and every tab uses them, the recommendation included. The site’s numbers can’t go past what the lot allows.${nOv ? ` <button type="button" class="pf__link" data-reset="*">Undo all ${nOv}</button>` : ""}</p>
      ${FIELDS.map(([h, rows]) => `<h3 class="pf__h pf__h--adv">${h}</h3><table class="pf__adv"><tbody>${rows.map(row).join("")}</tbody></table>`).join("")}
      <h3 class="pf__h pf__h--adv">Results</h3>
      <table class="atlas__rules pf__res"><tbody>${res.map(([k, v]) => `<tr><th scope="row">${k}</th><td>${v}</td></tr>`).join("")}</tbody></table>
      <p class="atlas__fine">Loan rates as of ${new Date(D.rates.asOf + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }).replace(/^(Jan|Feb|Aug|Sep|Oct|Nov|Dec) /, "$1. ").replace(/^Sep\./, "Sept.")}: SOFR ${pct(D.rates.sofr, 2)}, 10-year Treasury ${pct(D.rates.t10, 2)}. ${lot.mfte === "STIA" ? "In the Targeted Investment Area for MFTE." : lot.mfte ? "In the Affordable Housing Emphasis Area for MFTE." : "Outside the MFTE areas."} ${lot.qct ? "In a Qualified Census Tract (30% more tax credits)." : "Not in a Qualified Census Tract."}</p>`;
  }

  // ---- wiring ------------------------------------------------------------------------
  function draw() {
    const body = card.querySelector(".pf"), y = card.scrollTop;
    const focus = document.activeElement && document.activeElement.id;
    body.innerHTML = tab === "a" ? advHtml() : simpleHtml();
    card.scrollTop = y;
    if (focus && focus.startsWith("pf-")) { const el = document.getElementById(focus); if (el) el.focus(); }
    body.querySelectorAll("[data-try]").forEach((x) => x.addEventListener("click", () => { applyOpt(best()[+x.dataset.try]); draw(); }));
    body.querySelectorAll("[data-type]").forEach((x) => x.addEventListener("click", () => { pickType(x.dataset.type); draw(); }));
    body.querySelectorAll("select[data-prog]").forEach((x) => x.addEventListener("change", () => { st.prog = x.value; draw(); }));
    body.querySelectorAll("[data-ten]").forEach((x) => x.addEventListener("click", () => { st.tenure = x.dataset.ten; if (progNo(PROGRAMS.find((g) => g.id === st.prog))) st.prog = "market"; draw(); }));
    body.querySelectorAll("input[type=range]").forEach((r) => {
      r.addEventListener("input", () => { const lab = r.parentNode.querySelector(".pf__sll b"); if (lab && r.dataset.k === "units") lab.textContent = n0(r.value); });
      r.addEventListener("change", () => {
        const k = r.dataset.k, v = Number(r.value);
        if (k.startsWith("ov.")) st.ov[k.slice(3)] = v; else st[k] = v;
        settle(); draw();
      });
    });
    body.querySelectorAll("input[data-site]").forEach((r) => r.addEventListener("change", () => { st[r.dataset.site] = Number(r.value) || 0; settle(); draw(); }));
    body.querySelectorAll("input[data-ov]").forEach((r) => r.addEventListener("change", () => {
      const v = Number(r.value);
      if (r.value !== "" && Number.isFinite(v)) st.ov[r.dataset.ov] = isPct(r.dataset.ov) ? v / 100 : v;
      draw();
    }));
    body.querySelectorAll("[data-reset]").forEach((x) => x.addEventListener("click", () => { if (x.dataset.reset === "*") st.ov = {}; else delete st.ov[x.dataset.reset]; draw(); }));
    body.querySelectorAll("[data-tab-go]").forEach((x) => x.addEventListener("click", () => setTab(x.dataset.tabGo)));
  }
  function pickType(id) {
    const t = typeOf(id);
    Object.assign(st, { type: id, tenure: t.tenure, prog: "market", size: t.size[2], floors: Math.min(t.floorsStart || t.floors[1], zFloors()), units: 1e6 });
    ["cost", "rentHome", "saleHome", "tif", "hookups", "permits", "predev", "build", "lease", "opex"].forEach((k) => delete st.ov[k]);   // these follow the building
    settle();
  }
  function setTab(k) {
    tab = k;
    card.querySelectorAll(".pf__tabs [role=tab]").forEach((x) => { const on = x.dataset.tab === k; x.setAttribute("aria-selected", String(on)); x.tabIndex = on ? 0 : -1; });
    card.querySelector(".pf__zoning").hidden = k !== "z";
    card.querySelector(".pf").hidden = k === "z";
    if (k !== "z") { draw(); card.scrollTop = 0; }
  }

  function attach(p, el) {
    if (!p || p.skip || !p.floorAreaSqFt || p.fam === "ind") return;
    ready().then(() => {
      if (!D || !el.isConnected || el.dataset.lot !== String(p.id) || el.querySelector(".pf__tabs")) return;
      P = p;
      const fits = D.types.filter((t) => !why(t));
      if (!fits.length) return;
      card = el;
      el.classList.add("pf-on");   // one width for every tab
      delete st.ov.land;   // a reader's other numbers (rates, margin, and so on) follow them from lot to lot
      const ring = p.ringLL || [], n = Math.max(1, ring.length - 1);
      const mid = ring.slice(0, n).reduce((s, q) => [s[0] + q[0] / n, s[1] + q[1] / n], [0, 0]);
      const mf = featureAt(MFTE, mid);
      const tf = featureAt(TIFS, mid), mapped = tf && D.trafficFeePerHome.areas[(tf.properties || {}).area];
      const zp = featureAt(ZIPS, mid);
      lot = { mfte: mf ? (mf.properties || {}).area : null, qct: !!featureAt(QCT, mid), tif: mapped ? tf.properties.area : tifArea(p, mid), tifMapped: !!mapped,
        zip: zp ? String((zp.properties || {}).zip) : null };
      pickType(fits[fits.length - 1].id);
      const top = best()[0];
      if (top) applyOpt(top);   // open on the option most likely to pencil
      const head = el.querySelector(".atlas__sub");
      if (!head) return;
      const rest = document.createElement("div");
      rest.className = "pf__zoning";
      while (head.nextSibling) rest.appendChild(head.nextSibling);
      const tabs = document.createElement("div");
      tabs.className = "pf__tabs"; tabs.setAttribute("role", "tablist"); tabs.setAttribute("aria-label", "This lot");
      tabs.innerHTML = [["z", "Zoning"], ["p", "Does it pencil?"], ["a", "Your numbers"]]
        .map(([k, l]) => `<button type="button" role="tab" data-tab="${k}" id="pf-tab-${k}" aria-selected="${k === "z"}" tabindex="${k === "z" ? 0 : -1}">${l}</button>`).join("");
      const pf = document.createElement("div");
      pf.className = "pf"; pf.hidden = true; pf.setAttribute("role", "tabpanel");
      head.after(tabs, rest, pf);
      tabs.addEventListener("click", (e) => { const b = e.target.closest("[data-tab]"); if (b) setTab(b.dataset.tab); });
      tabs.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
        const keys = ["z", "p", "a"], i = (keys.indexOf(tab) + (e.key === "ArrowRight" ? 1 : 2)) % 3;
        setTab(keys[i]); tabs.querySelector(`[data-tab="${keys[i]}"]`).focus();
      });
      if (tab !== "z") setTab(tab);   // stay on the tab the reader was using
    });
  }

  window.ProForma = { attach, ready, _state: () => ({ st, lot, model: () => model(), best }) };
})();
