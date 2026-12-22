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
  const copy = (sc) => Object.assign({}, sc, { ov: Object.assign({}, sc.ov) }, sc.park ? { park: Object.assign({}, sc.park) } : {});

  // ---- the data, checked and dated ----------------------------------------------------
  const days = (a, b) => (Date.parse(b) - Date.parse(a)) / 864e5;
  const months = (ym, today) => { const [y, m] = ym.split("-").map(Number), [ty, tm] = today.split("-").map(Number); return (ty - y) * 12 + tm - m; };
  // How old a figure may get before we say so: rates refresh weekly, Zillow monthly (a month or two behind).
  const STALE = { rates: 21, market: 4, growth: 4, sales: 120, income: 900, limits: 410 };   // limits: a year, plus six weeks for the city to post the new chart
  // Program limits and utility allowances by date (issue 324, step 4): each list's newest entry on or before `today`
  // (the oldest before the first). rentLimits comes out flat, as every reader of it expects: { from, mfte80, lihtc60,
  // mod115, fmr, fmrFrom }; utilities as { from, elec, wsg }. Older files with flat limits pass through unchanged.
  const onDate = (list, today) => (today && list.filter((r) => r.from <= today).pop()) || list[0];
  function limitsOn(D, today) {
    const R = D.rentLimits;
    if (!R || !Array.isArray(R.years)) return null;
    const y = onDate(R.years, today), f = R.fmr && R.fmr.length ? onDate(R.fmr, today) : null, U = D.utilities && D.utilities.years;
    return { from: y.from, rentLimits: Object.assign({}, y, f ? { fmr: f.rents, fmrFrom: f.from } : {}), utilities: U && U.length ? onDate(U, today) : null };
  }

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
    const uw = uwRents(files.uw);
    const sl = files.sales && Array.isArray(files.sales.sales) && files.sales.to ? files.sales : null;
    const bf = files.buyers || {}, mo = bf.mortgage && bf.mortgage.rate > 0.01 && bf.mortgage.rate < 0.2 && bf.mortgage.week ? bf.mortgage : null;
    const inc = bf.income && Array.isArray(bf.income.brackets) && bf.income.households > 0 ? bf.income : null;
    const prov = {
      sales: { live: !!sl, observed: sl ? sl.to : null, stale: !sl || days(sl.to, today) > STALE.sales },
      mortgage: { live: !!mo, observed: mo ? mo.week : null, stale: !mo || days(mo.week, today) > STALE.rates },
      income: { live: !!inc, observed: inc ? String(inc.year) : null, stale: !inc || days(`${inc.year}-12-31`, today) > STALE.income },
      uw: { live: !!uw, observed: uw ? uw.observed : null, stale: !uw || today > uw.staleAfter },
      rates: { live, observed: rates.asOf, fetched: live ? r.fetched || null : null, stale: days(rates.asOf, today) > STALE.rates },
      market: { live: !!mk, observed: mkMonth, fetched: mk ? mk.fetched || null : null, stale: !mkMonth || months(mkMonth, today) > STALE.market },
      growth: { live: !!(rents && rents.five != null), observed: rents ? rents.month : null, stale: !rents || months(rents.month, today) > STALE.growth },
    };
    const ev = files.evidence && files.evidence.version === 1 && files.evidence.items ? files.evidence.items : null;
    prov.evidence = { live: !!ev, observed: ev ? files.evidence.built : null, stale: !ev };
    const perf = files.performance && files.performance.submarkets ? files.performance.submarkets : null;   // performance.py (issue 336): pipeline and renters by ZIP
    const lim = limitsOn(D0, today);
    if (lim) prov.limits = { live: true, observed: lim.from, stale: !!today && days(lim.from, today) > STALE.limits };
    if (lim && lim.utilities) prov.utilities = { live: true, observed: lim.utilities.from, stale: !!today && days(lim.utilities.from, today) > STALE.limits };
    return { D: Object.assign({}, D0, { rates }, lim ? { rentLimits: lim.rentLimits, utilities: lim.utilities } : {}), market: mk, rents, prov, today, uw, ev, perf,
      sales: sl ? { from: sl.from, to: sl.to, newSince: sl.newSince, audit: sl.audit, parcelPermit: sl.fields?.[5] === "parcelPermit", rows: sl.sales } : null, mortgage: mo, income: inc };
  }
  // uw_rents.py's file: the newest quarter's Spokane County rents and vacancy for one- and two-bedroom apartments.
  function uwRents(f) {
    const q = f && f.history && f.latest && f.history[f.latest], g = q && q.groups;
    if (!g || !g["1br"] || !g["2br"] || !(g["1br"].rent > 0) || !(g["2br"].rent > 0)) return null;
    return { quarter: q.quarter, observed: q.observed, staleAfter: q.staleAfter, url: q.url, groups: { 1: g["1br"], 2: g["2br"] } };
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
  // layers: { mfte, qct, tifs, zips, tracts }, each a GeoJSON FeatureCollection or null.
  function site(p, layers, snap) {
    const ring = p.ringLL || [], n = Math.max(1, ring.length - 1);
    const mid = ring.slice(0, n).reduce((s, q) => [s[0] + q[0] / n, s[1] + q[1] / n], [0, 0]);
    const mf = featureAt(layers.mfte, mid), tf = featureAt(layers.tifs, mid), zp = featureAt(layers.zips, mid);
    const mapped = tf && snap.D.trafficFeePerHome.areas[(tf.properties || {}).area];
    const P = { id: p.id, fam: p.fam, limitFt: p.limitFt, floors: p.floors, footprintSqFt: p.footprintSqFt, floorAreaSqFt: p.floorAreaSqFt, lotSqFt: p.lotSqFt, landValue: p.landValue,
      groundFallFt: p.groundFallFt, sidewalkGapFt: p.sidewalkGapFt, waterMainFt: p.waterMainFt, sewerMainFt: p.sewerMainFt, flood: p.flood,   // lot_site.py (issue 336, step 5b)
      sd: p.sd != null ? String(p.sd) : null };   // school district, which sets the tax code area (capacity.py; issue 324, step 3)
    const B = building(p), tr = featureAt(layers.tracts, mid), tp = tr ? tr.properties || {} : null;
    return { P, B, ll: mid, mode: B ? "buy" : null, mfte: mf ? (mf.properties || {}).area : null, qct: !!featureAt(layers.qct, mid), tif: mapped ? tf.properties.area : tifArea(p.fam, mid), tifMapped: !!mapped,
      zip: zp ? String((zp.properties || {}).zip) : null,
      tract: tp ? { geoid: tp.geoid, name: tp.name, carsRent: tp.carsRent, carsRentMoe: tp.carsRentMoe, carsOwn: tp.carsOwn, carsOwnMoe: tp.carsOwnMoe, bedsRent: tp.bedsRent, bedsRentMoe: tp.bedsRentMoe } : null,
      layers: { mfte: !!layers.mfte, qct: !!layers.qct, tifs: !!layers.tifs, zips: !!layers.zips, tracts: !!layers.tracts } };
  }

  // ---- a lot with a building on it (issue 320, step F) ----------------------------------------
  // What stands on the lot (capacity.py): floor area from the building footprints and their lidar heights,
  // homes from the assessor's use, and the last sale. The county's map services carry no building value or
  // year built, so those are left out unless given. Without floor area, the lot is priced as land, as before.
  function building(p) {
    const sq = p.bldgSqFt || 0;
    if (sq < 200) return null;
    return { sqft: sq, homes: p.bldgHomes == null ? 1 : p.bldgHomes, use: p.bldgUse || null, built: p.built || null, value: p.bldgValue || null,
      total: p.bldgTotal || null, sale: p.salePrice ? { price: p.salePrice, year: p.saleYear || null } : null, cover: p.coverToday || 0 };
  }
  // "buy" (the default), "own" (already the owner: no purchase, but the property's value still counts), or
  // "keep" (buy it, keep the building and build on the rest of the lot). Keeping it takes the building's
  // footprint and as much again for its yard, at least 2,500 sq. ft. and at most 60% of the lot.
  function lotMode(s, mode) {
    if (!s.B) return s;
    const out = Object.assign({}, s, { mode }), P = s.P;
    if (mode !== "keep") return Object.assign(out, { P: s.base || P, base: undefined });
    const base = s.base || P, lot = base.lotSqFt || 0;
    const foot = s.B.cover ? s.B.cover * lot : s.B.sqft / 1.3;
    const keep = Math.min(0.6 * lot, Math.max(2500, 2 * foot)), f = lot ? (lot - keep) / lot : 0;
    out.base = base;
    out.P = Object.assign({}, base, { lotSqFt: Math.round(lot - keep), footprintSqFt: Math.round((base.footprintSqFt || 0) * f), floorAreaSqFt: Math.round((base.floorAreaSqFt || 0) * f), keptSqFt: Math.round(keep) });
    return out;
  }
  // What the whole property would sell for today: the last sale grown with home prices, or the land plus
  // an estimate for the building if that is higher. Never the land alone when a building stands on it.
  function propertyPrice(ctx) {
    const s = ctx.site, B = s.B, P = s.base || s.P, I = ctx.snap.D.improved, now = Number((ctx.snap.today || "").slice(0, 4)) || null;
    const assessed = B.total || (P.landValue || 0) + (B.value != null ? B.value : B.sqft * I.bldgPerSqFt);   // total: SCOUT's market total, when the card has fetched it
    const grown = B.sale && B.sale.year && now ? B.sale.price * Math.pow(1 + I.priceGrowth, Math.max(0, now - B.sale.year)) : 0;
    return Math.round(Math.max(assessed, grown) / 1000) * 1000;
  }

  // ---- what the lot allows (the Atlas's own envelope) ---------------------------------------
  const typeOf = (ctx, id) => ctx.snap.D.types.find((x) => x.id === id);
  const noLimit = (P) => P.fam === "dt" && !P.limitFt;   // the Atlas draws these at 12 floors; a tower can go higher
  const zFloors = (P) => (noLimit(P) ? 30 : P.floors || 0);
  const gfaMax = (P, floors) => (noLimit(P) ? (P.footprintSqFt || 0) * floors : Math.min(P.floorAreaSqFt || 0, (P.footprintSqFt || 0) * floors));
  function maxHomes(P, t, floors, size, less = 0) {   // less: floor area kept for retail
    let u = Math.floor(Math.max(0, gfaMax(P, floors) - less) * t.eff / size);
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
  // Retail on the ground floor (issue 320, step F): 5-over-1s, mid-rises and towers in commercial, center and
  // downtown zones. Spokane's code doesn't require it there; the reader or the search chooses. The retail takes
  // one floor of the building, so the homes get the rest.
  const RETAIL_TYPES = ["pod", "mid", "high"], RETAIL_FAMS = ["cc", "com", "dt"];
  const retailOk = (sc, ctx) => !!ctx.snap.D.retail && RETAIL_TYPES.includes(sc.type) && RETAIL_FAMS.includes(ctx.site.P.fam);
  function retailGross(sc, ctx) {
    if (sc.ground !== "retail" || !retailOk(sc, ctx)) return 0;
    const P = ctx.site.P;
    return Math.min(P.footprintSqFt || 0, gfaMax(P, sc.floors) / Math.max(1, sc.floors));
  }
  // Townhomes sold on their own lots (a unit lot subdivision: plat fees and months) or as condos (no plat, but
  // Washington's condo rules). Lots unless the reader or the search says condo.
  const townCondo = (sc) => sc.type === "town" && sc.tenure === "sell" && sc.plat === "condo";

  function bounds(sc, ctx) {
    ctx = tuneCtx(sc, ctx);
    const P = ctx.site.P, t = typeOf(ctx, sc.type), top = Math.min(t.floors[1], zFloors(P));
    const sizeTop = Math.min(t.size[1], Math.floor(gfaMax(P, top) * t.eff / t.units[0] / 10) * 10);
    return { t, floors: [t.floors[0], top], size: [t.size[0], Math.max(t.size[0], sizeTop)], units: [t.units[0], Math.max(t.units[0], maxHomes(P, t, sc.floors, sc.size, retailGross(sc, ctx)))] };
  }
  function settle(sc0, ctx) {   // the nearest scenario the lot allows
    const sc = copy(sc0), P = ctx.site.P;
    let b = bounds(sc, ctx);
    sc.floors = clamp(Math.round(sc.floors), b.floors[0], b.floors[1]);
    sc.size = clamp(Math.round(sc.size / 10) * 10, b.size[0], b.size[1]);
    if (sc.ground === "retail" && !retailOk(sc, ctx)) delete sc.ground;
    if (sc.plat && !(sc.type === "town" && sc.tenure === "sell")) delete sc.plat;
    while (sc.floors < b.floors[1] && maxHomes(P, b.t, sc.floors, sc.size, retailGross(sc, ctx)) < b.t.units[0]) sc.floors++;
    while (sc.size > b.size[0] && maxHomes(P, b.t, sc.floors, sc.size, retailGross(sc, ctx)) < b.t.units[0]) sc.size -= 10;
    b = bounds(sc, ctx);
    sc.units = clamp(Math.round(sc.units), b.units[0], b.units[1]);
    return sc;
  }
  // Numbers that follow the building: they reset when the type changes, and stay with it otherwise.
  const FOLLOW = ["cost", "rentHome", "saleHome", "tif", "hookups", "permits", "predev", "build", "lease", "opex", "eff", "lotPerHome"];
  // ---- the reader's model settings (issue 396, PR 7) --------------------------------------------------------------
  // Numbers the model reads straight from data/proforma.json, wherever it needs them: a reader's figure (sc.ov[key])
  // replaces the one at its path in a copy of the data, so every part of the model that reads it follows. [key, path,
  // when it applies]; "[type]" in a path is the design's own building type. The defaults come from the data as loaded.
  const TUNE = [
    ["buyDown", "buyers.down"], ["buyIns", "buyers.insurance"], ["buyPmi", "buyers.pmi"], ["buyClose", "buyers.closing"], ["buyDues", "buyers.condoDues"],
    ["buyShare", "buyers.share"], ["buyRate", "buyers.rate"], ["buyMiles", "buyers.radiusMi"],
    ["dmCars", "demand.parkMissCars"], ["dmCover", "demand.parkMissCover"], ["dmPlan", "demand.parkPlan"], ["dmPlanHomes", "demand.parkPlanHomes"], ["fitBeds", "demand.fit.beds"], ["fitPark", "demand.fit.park"], ["fitLocal", "demand.fit.local"],
    ["fitLease", "demand.fit.lease"], ["fitVac", "demand.fit.vac"], ["fitPrice", "demand.fit.price"],
    ["newBeds0", "demand.newRenters.beds.0"], ["newBeds1", "demand.newRenters.beds.1"], ["newBeds2", "demand.newRenters.beds.2"], ["newBeds3", "demand.newRenters.beds.3"], ["newCars", "demand.newRenters.carsRatio"],
    ["stCost", "stress.cost"], ["stPrice", "stress.price"], ["stMonths", "stress.months"], ["stNear", "stress.near"],
    ["densStep", "build.density.step.cost", (sc, D) => (D.build.density.step.types || []).includes(sc.type)],
    ["densFloor", "build.density.floors.each", (sc, D) => (D.build.density.floors.types || []).includes(sc.type)],
    ["densFrom", "build.density.floors.from", (sc, D) => (D.build.density.floors.types || []).includes(sc.type)],
    ["retailEff", "retail.eff"], ["retailPremium", "retail.groundPremium"], ["retailCap", "retail.capPremium"], ["mfteFees", "mfte.fees"],
    ["eff", "types.[type].eff"], ["lotPerHome", "types.[type].lotPerHome"],
    ["bedSize0", "bedrooms.sizes.0"], ["bedSize1", "bedrooms.sizes.1"], ["bedSize2", "bedrooms.sizes.2"], ["bedSize3", "bedrooms.sizes.3"],
    ["bath0", "build.baths.0"], ["bath1", "build.baths.1"], ["bath2", "build.baths.2"], ["bath3", "build.baths.3"],
    ["floorH", "build.floorH"], ["stairSqFt", "build.stairSqFt"], ["townDepth", "build.townDepth", (sc) => sc.type === "town"], ["townRow", "build.townRow", (sc) => sc.type === "town"],
    ["pkSurface", "parking.sqFt.surface"], ["pkTuck", "parking.sqFt.tuck"], ["pkTuckAisle", "parking.sqFt.tuckAisle"], ["pkTuckFacing", "parking.sqFt.tuckFacing"],
    ["pkPodium", "parking.sqFt.podium"], ["pkUnder", "parking.sqFt.under"], ["pkPad", "parking.sqFt.pad"], ["pkGarage1", "parking.garageSqFt.garage1"], ["pkGarage2", "parking.garageSqFt.garage2"],
    ["pkOpen", "parking.openShare"], ["pkUnderShare", "parking.underShare"], ["pkUnderMonths", "parking.underMonths"], ["pkTuckDepth", "parking.tuckDepth"], ["pkCore", "parking.podiumCore"],
    ["pkRamp", "parking.rampSqFt"], ["pkRampGround", "parking.rampGround"], ["pkRampMin", "parking.rampMin"], ["pkLevels", "parking.maxLevels"],
  ];
  const TUNE_BY = new Map(TUNE.map((x) => [x[0], x]));
  const tunePath = (path, sc, D) => path.split(".").map((k) => (k === "[type]" ? D.types.findIndex((t) => t.id === sc.type) : /^\d+$/.test(k) ? +k : k));
  const getAt = (o, ks) => ks.reduce((x, k) => (x == null ? undefined : x[k]), o);
  function setAt(o, ks, v) {   // a copy of o with v at ks; only the objects on the way are copied
    const c = Array.isArray(o) ? o.slice() : Object.assign({}, o);
    c[ks[0]] = ks.length === 1 ? v : setAt(o[ks[0]] == null ? {} : o[ks[0]], ks.slice(1), v);
    return c;
  }
  const TUNED = typeof WeakMap === "function" ? new WeakMap() : null;
  // The context with the reader's model settings applied to the data; the same context when there are none. The
  // snapshot as loaded stays at snap.S0, so the defaults (and a reader's Undo) are always the data's own figures.
  function tuneCtx(sc, ctx) {
    if (!ctx || !ctx.snap) return ctx;
    const S = ctx.snap.S0 || ctx.snap, ov = (sc && sc.ov) || {};
    const keys = Object.keys(ov).filter((k) => TUNE_BY.has(k) && typeof ov[k] === "number" && Number.isFinite(ov[k])).sort();
    const sig = keys.length ? (keys.some((k) => TUNE_BY.get(k)[1].includes("[type]")) ? sc.type : "") + "|" + keys.map((k) => `${k}=${ov[k]}`).join("|") : "";
    if ((ctx.snap.tuneSig || "") === sig) return ctx;
    if (!sig) return Object.assign({}, ctx, { snap: S });
    let memo = TUNED && TUNED.get(S);
    if (TUNED && !memo) TUNED.set(S, (memo = new Map()));
    let snap = memo && memo.get(sig);
    if (!snap) {
      let D = S.D;
      for (const k of keys) {
        const ks = tunePath(TUNE_BY.get(k)[1], sc, D);
        if (ks.some((x) => x === -1)) continue;
        D = setAt(D, ks, ov[k]);
      }
      snap = Object.assign({}, S, { D, S0: S, tuneSig: sig });
      if (memo) { if (memo.size > 64) memo.clear(); memo.set(sig, snap); }
    }
    return Object.assign({}, ctx, { snap });
  }
  function tuneDefaults(sc, ctx) {   // the data's own figure for each setting that applies to this design
    const S = ctx.snap.S0 || ctx.snap, D = S.D, out = {};
    for (const [k, path, when] of TUNE) {
      if (k === "buyRate") continue;
      const v = getAt(D, tunePath(path, sc, D));
      if (typeof v === "number" && (!when || when(sc, D))) out[k] = v;
    }
    if (D.buyers) out.buyRate = buyerRate(Object.assign({}, ctx, { snap: S })).rate;
    return out;
  }
  function pickType(sc, id, ctx) {
    const t = typeOf(ctx, id), ov = Object.assign({}, sc.ov);
    FOLLOW.forEach((k) => delete ov[k]);
    return settle({ type: id, tenure: t.tenure, prog: "market", size: t.size[2], floors: Math.min(t.floorsStart || t.floors[1], zFloors(ctx.site.P)), units: 1e6, ov, park: carryPark(sc.park, id) }, ctx);
  }

  const PROGRAMS = [
    { id: "market", name: "Market rate" },
    { id: "mfte12", name: "12-year MFTE", no: (sc, s) => !s.mfte ? "outside the MFTE areas" : sc.units < 4 ? "needs 4 or more homes" : sc.tenure === "sell" && "rentals only" },
    { id: "mfte8", name: "8-year MFTE", no: (sc, s) => s.mfte !== "STIA" ? "only in the Targeted Investment Area" : sc.units < 4 ? "needs 4 or more homes" : sc.tenure === "sell" && "rentals only" },
    { id: "lihtc", name: "4% LIHTC tax credits", no: (sc) => sc.tenure === "sell" ? "rentals only" : sc.units < 20 && "rarely works under about 20 homes" },
    { id: "p2p", name: "Parking 2 People", no: (sc, s) => !s.p2p ? "only on lots that were public parking in June 2022" : sc.tenure === "sell" ? "rentals only, in this estimate" : sc.units < 4 && "needs 4 or more homes" },
  ];
  // Incentives that stack (issue 363, step 4b): MFTE (a property tax break) with Parking 2 People (a sales tax
  // deferral). A combined program's id joins its parts with "+"; it is open only where every part is.
  for (const m of ["mfte12", "mfte8"]) {
    const parts = [m, "p2p"].map((id) => PROGRAMS.find((g) => g.id === id));
    PROGRAMS.push({ id: `${m}+p2p`, name: parts.map((g) => g.name).join(" + "), parts: parts.map((g) => g.id), no: (sc, s) => parts.map((g) => g.no(sc, s)).find(Boolean) || "" });
  }
  const PROG_IDS = PROGRAMS.map((g) => g.id);
  const has = (sc, id) => (sc.prog || "market").split("+").includes(id);   // does the scenario's program include this one?
  const progNo = (g, sc, ctx) => (g.no ? g.no(sc, ctx.site) : "") || "";
  // Options this estimate can't price yet (issue 320): condos need warranty and liability insurance,
  // tax credits need an award. They are listed, never recommended ahead of an option we can price.
  const cond = (sc) => (sc.tenure === "sell" && (sc.type !== "town" || sc.plat === "condo") ? "condo" : has(sc, "lihtc") ? "lihtc" : has(sc, "p2p") ? "p2p" : "");
  const target = (sc, ctx) => ("margin" in sc.ov ? sc.ov.margin : ctx.snap.D.defaults.benchmark);   // the reader's margin, or the industry's

  // ---- assumptions: ours, then the reader's own on top ---------------------------------------
  // How this lot's ZIP code compares on Zillow, for rents ("rent") and prices ("value", "condo"): with the city, or
  // with base "county", with Spokane County (for a county-wide figure such as the UW survey; issue 336). Without
  // Zillow's county index the city stands in, and `base` says so.
  function zipRatio(key, ctx, base) {
    const mk = ctx.snap.market, z = mk && ctx.site.zip && mk.zip[ctx.site.zip];
    const cty = base === "county" && mk && mk.county && mk.county[key], c = cty || (mk && mk.city[key]);
    if (!z || !z[key] || !c) return null;
    return { ratio: clamp(z[key] / c, 0.7, 1.5), here: z[key], city: c, base: cty ? "county" : "city" };
  }
  const saleKey = (sc) => (sc.type === "town" && sc.plat !== "condo" ? "value" : "condo");
  function permitFee(D, value) {   // the city's 2026 building permit fee by value, plus plan review and the technology fee
    const f = D.permitFee, row = [...f.table].reverse().find((r) => value > r[0]) || f.table[0];
    const fee = row[1] + Math.max(0, value - row[3]) / 1000 * row[2];
    return Math.round((fee * (1 + f.planReview) * (1 + f.tech) + f.flat) / 100) * 100;
  }
  // ---- homes by bedroom (issue 336) ------------------------------------------------------------
  // sc.mix: homes by bedrooms [studio, 1, 2, 3], the reader's; without it, the two bedroom counts whose usual sizes
  // bracket the scenario's average size, so the mix always reconciles with the floor area. Counts always sum to sc.units.
  const BED_SIZE = [450, 675, 925, 1150];
  const bedSizes = (D) => (D.bedrooms && D.bedrooms.sizes) || BED_SIZE;
  function mix(sc, ctx) {
    const S = bedSizes(ctx.snap.D), u = Math.max(0, Math.round(sc.units || 0));
    let w = [0, 0, 0, 0];
    if (Array.isArray(sc.mix) && sc.mix.some((n) => n > 0)) w = sc.mix.map((n) => Math.max(0, +n || 0));
    else {
      const s = clamp(sc.size, S[0], S[3]);
      let i = 0;
      while (i < 2 && s > S[i + 1]) i++;
      const f = (s - S[i]) / (S[i + 1] - S[i]);
      w[i] = 1 - f; w[i + 1] = f;
    }
    const tot = w.reduce((x, y) => x + y, 0), raw = w.map((x) => x / tot * u), out = raw.map(Math.floor);
    const left = u - out.reduce((x, y) => x + y, 0);
    raw.map((x, i) => [x - out[i] + (w[i] > 0 ? 1e-9 : 0), i]).sort((x, y) => y[0] - x[0] || x[1] - y[1]).slice(0, left).forEach(([, i]) => out[i]++);
    return out;
  }
  // Rent and vacancy for each bedroom count. Two numbers, kept apart (issue 336): the market benchmark, from evidence
  // only, and the rent the model uses, which is the reader's own (ov.rentBy) where they set one. The benchmark is the
  // UW survey's Spokane County figure for one- and two-bedrooms, adjusted once for the ZIP code; studios and
  // three-bedrooms, which the survey doesn't cover, are scaled from the nearest survey figure: studios by HUD's Fair
  // Market Rent ratio, three-bedrooms by what newer Spokane buildings ask (data
  // bedrooms.threeOverTwo; issue 381). Without the survey file, the old placeholder rent per sq. ft. at each size.
  // Sizes: each group's homes are the design's own (the reference sizes scaled so the groups add up to units x size,
  // the floor area the cost and fit use). The benchmark is NOT scaled up or down with size: it stays the rent of the
  // home the evidence describes (ref sq. ft.), and `far` flags a home well off that size, so a gap shows as a gap.
  const FAR = 0.15;
  // The one place market rent evidence is resolved (issue 336): for a bedroom count, the county figure before any
  // location adjustment, its vacancy and the home size it describes, how it was found ("uw" measured, "proxy" carried
  // over, "est" the old placeholder), and the evidence id. Prefers evidence.py's file; without it, the survey file
  // directly, by the same rule. Readers' numbers never come in here.
  // Construction months for a type (issue 336, calibration): Spokane's own median from its permits (evidence.py, from
  // the delivery forecast) where a type matches what was measured: duplex to fourplex and townhomes against buildings
  // of 2-4 homes, walk-ups against buildings of 5+. Larger types keep our placeholder: too few have finished here.
  const BUILD_EV = { tri: "small", four: "small", town: "small", walk: "large" };
  function buildMonths(type, ctx) {
    const t = typeOf(ctx, type), k = BUILD_EV[type], it = k && ctx.snap.ev && ctx.snap.ev[`time.build.${k}`];
    return it && it.status === "observed" && it.value > 0 ? { months: it.value, id: `time.build.${k}`, kind: "observed" } : { months: t.build, id: "assume.types", kind: "scenario" };
  }
  // Costs tuned to what got built (performance.py's backtest; Anthony, Dec 14): Spokane has no public survey of
  // building, design, or operating costs, so for each size group one factor scales all three until the median
  // project that went ahead breaks even.
  // Homes for sale are their own group (issue 381 follow-up): the factor for rentals also covers what the pro forma
  // gets wrong about rents, and carried over to sales it made townhomes for sale look 40-50 points too profitable.
  // Until enough for-sale projects have gone ahead to tune them, they keep the untuned cost, at which those that
  // went ahead about break even.
  const COST_EV = { tri: "small", four: "small", town: "small", walk: "large", pod: "large", mid: "large", high: "large" };
  const costGroup = (type, tenure) => (tenure === "sell" ? "sell" : COST_EV[type]);
  function costTune(type, ctx, tenure) {
    const k = costGroup(type, tenure), it = k && ctx.snap.ev && ctx.snap.ev[`tune.cost.${k}`];
    return it && (it.status === "proxy" || it.status === "observed") && it.value >= 0.5 && it.value <= 1.2 ? { k: it.value, id: `tune.cost.${k}`, n: it.n } : { k: 1, id: null };
  }
  const tuned = (a, k) => ({ cost: a.cost * k, soft: a.soft * k, opScale: (a.opScale ?? 1) * k });
  // The building's cost a sq. ft. the card and the pick start from (Anthony, Dec 16, 2026: real costs, no cut):
  // evidence.py's median of the public sources in proforma/cost-evidence.json (sqft), moved to today, else the type's
  // own figure. The tune above is no longer applied; the backtest still reports it, as how far costs would have to
  // fall for the projects that went ahead to break even at today's rents.
  function sqftCost(type, ctx) {
    const t = typeOf(ctx, type), it = ctx.snap.ev && ctx.snap.ev[`cost.sqft.${type}`];
    return it && (it.status === "observed" || it.status === "proxy") && it.value > 50 && it.value < 1500
      ? { cost: Math.round(it.value), id: `cost.sqft.${type}`, n: it.n, lo: it.lo, hi: it.hi, sources: it.sources || [] }
      : { cost: t ? t.cost : 0, id: null };
  }
  // Costs that rise with density (issue 381, step 3b; data build.density): `homes` or more homes on a lot are
  // financed by a commercial lender, which the types priced as small buildings don't carry; and each floor above
  // `from` costs more in a wood building (structure, fire ratings, hoisting, stairs). Returns the factor on the
  // building's structure (walls, roof and everything else a sq. ft.; kitchens, baths and the like cost the same): 1
  // without the data.
  function density(sc, ctx) {
    const Z = ctx.snap.D.build && ctx.snap.D.build.density, t = typeOf(ctx, sc.type);
    if (!Z || !t) return 1;
    const step = (Z.step.types || []).includes(sc.type) && sc.units >= Z.step.homes;   // homes on the lot: lenders count the property
    const up = (Z.floors.types || []).includes(sc.type) ? Math.max(0, sc.floors - Z.floors.from) : 0;
    return (1 + (step ? Z.step.cost : 0)) * (1 + up * Z.floors.each);
  }
  const current = (it, snap) => it && (!it.expires || snap.today <= it.expires);
  const freshSurvey = (snap) => snap.uw && snap.uw.staleAfter && snap.today <= snap.uw.staleAfter ? snap.uw : null;
  function hasRents({ snap }) {
    const it = snap.ev && snap.ev["rent.1"];
    return !!(freshSurvey(snap) || (current(it, snap) && it.status === "observed" && it.value > 0));
  }
  function resolveRent(b, ctx) {
    const D = ctx.snap.D, S = bedSizes(D), ev = ctx.snap.ev, it = ev && ev[`rent.${b}`], near = [1, 1, 2, 2][b];
    if (current(it, ctx.snap) && it.value > 0 && Number.isFinite(it.vacancy) && (it.status === "observed" || it.status === "proxy")) {
      const obs = it.status === "observed";
      return { rent: it.value, vac: it.vacancy ?? D.defaults.vac, ref: it.sqft || S[b], kind: obs ? "uw" : "proxy", id: `rent.${b}`, from: obs ? null : near,
        survey: obs ? { rent: it.value, sqft: it.sqft, units: it.n, vacancy: it.vacancy } : null };
    }
    const uw = freshSurvey(ctx.snap), g = uw && uw.groups[b], base = uw && uw.groups[near], fmr = D.rentLimits && D.rentLimits.fmr;
    if (g && Number.isFinite(g.vacancy)) return { rent: g.rent, vac: g.vacancy, ref: g.sqft || S[b], kind: "uw", id: `rent.${b}`, from: null, survey: g };
    if (base && Number.isFinite(base.vacancy) && fmr) return { rent: base.rent * ((b === 3 && (D.bedrooms || {}).threeOverTwo) || fmr[b] / fmr[near]), vac: base.vacancy, ref: S[b], kind: "proxy", id: `rent.${b}`, from: near, survey: null };
    return { rent: D.rentPerSqFt750 * Math.pow(750 / S[b], 0.35) * S[b], vac: base ? base.vacancy : D.defaults.vac, ref: S[b], kind: "est", id: "assume.rentPerSqFt750", from: null, survey: null };
  }
  // ACS B25111 mixes products and utilities. Only the legacy card assumes this premium.
  function vintage(ctx) {
    const it = ctx.snap.ev && ctx.snap.ev["rent.new"];
    return current(it, ctx.snap) && it.status === "observed" && Number.isFinite(it.value) && it.value > 0.8 && it.value < 2 ? it.value : null;
  }
  const newRatio = (ctx) => vintage(ctx) ?? 1;
  // Unmarked scenarios retain the frozen card calculation until the release checks.
  const comparing = (sc) => sc.rentCase === "neutral" || sc.rentCase === "acs";
  // The ZIP code's rent against the metro's, for a bedroom count (issue 381): HUD's Small Area Fair Market Rent for the
  // ZIP code over the metro's Fair Market Rent for the same year (data/proforma.json "rentZip", safmr.py). It replaces
  // Zillow's rent index, which mostly follows rented houses and put a South Hill studio near a two-bed's rent. null
  // without the table or the ZIP code; the Zillow ratio stands in.
  function zipRent(ctx, b) {
    const Z = ctx.snap.D.rentZip, row = Z && ctx.site.zip && Array.isArray(Z.zips) && Z.zips.find((r) => r[0] === ctx.site.zip), m = Z && Z.metro;
    if (!row || !m || !(row[b + 1] > 0) || !(m[b] > 0)) return null;
    return { ratio: clamp(row[b + 1] / m[b], 0.7, 1.5), here: row[b + 1], metro: m[b], year: Z.year, id: "rentZip" };
  }
  function groups(sc, ctx) {
    const D = ctx.snap.D, S = bedSizes(D), by = (sc.ov && sc.ov.rentBy) || {}, nr = sc.rentCase === "neutral" ? 1 : newRatio(ctx);
    const county = zipRatio("rent", ctx, "county"), mk = ctx.snap.market;
    const compatible = county && county.base === "county" && mk.month && mk.month.rent &&
      mk.month.rent === mk.county.month && !ctx.snap.prov.market.stale;
    const fallback = comparing(sc) && !compatible ? null : county;
    const n = mix(sc, ctx), u = n.reduce((x, y) => x + y, 0);
    const avgRef = u ? n.reduce((t, c, b) => t + c * S[b], 0) / u : 0, k = avgRef && sc.size > 0 ? sc.size / avgRef : 1;
    return n.map((count, b) => {
      const r = resolveRent(b, ctx), zb = zipRent(ctx, b);
      const hud = r.kind !== "est" && zb && (!comparing(sc) || zb.year);
      const index = r.kind === "est" ? zipRatio("rent", ctx) : fallback;
      const z = hud ? zb.ratio : index ? index.ratio : 1;
      const zipBy = hud ? "safmr" : index || !comparing(sc) ? "zillow" : "neutral";
      const nb = r.kind === "est" ? 1 : nr;   // the placeholder was already a new-building level
      const mine = by[b] != null && Number.isFinite(+by[b]), reference = r.rent * z;
      const market = comparing(sc) ? reference * nb : Math.round(reference * nb / 5) * 5;
      const size = S[b] * k, off = size / r.ref - 1;
      return { beds: b, count, size, ref: r.ref, far: Math.abs(off) > FAR ? (off > 0 ? "bigger" : "smaller") : null, market, rent: mine ? +by[b] : market,
        vac: r.vac, src: mine ? "mine" : r.kind, kind: r.kind, id: r.id, survey: r.survey, from: r.from, zip: z, zipBy, raw: r.rent, reference, sizeScale: k, newRatio: nb };
    });
  }
  // The building's rent per home (before vacancy) and vacancy, from its bedroom groups: the rents the model uses, or
  // with key "market" the evidence alone.
  function mixRent(G, key, precise = false) {
    const r = (g) => g[key || "rent"], n = G.reduce((t, g) => t + g.count, 0), gross = G.reduce((t, g) => t + g.count * r(g), 0);
    if (precise && n && gross === 0) {
      return { rentHome: 0, vac: G.reduce((t, g) => t + g.count * g.vac, 0) / n, gross, net: 0 };
    }
    if (!n || !gross) return null;
    const net = G.reduce((t, g) => t + g.count * r(g) * (1 - g.vac), 0);
    if (precise) return { rentHome: gross / n, vac: 1 - net / gross, gross, net };
    return { rentHome: Math.round(gross / n), vac: Math.round((1 - net / gross) * 10000) / 10000, gross, net };
  }
  // What the market evidence says this design's homes rent for, independent of anything the reader typed: the
  // average benchmark, how it was found (all "uw" survey groups, or "proxy"/"est" if any group is estimated), and
  // the homes whose size is well off the evidence's. null without the survey file.
  function rentBenchmark(sc, ctx) {
    if (!hasRents(ctx) || !(sc.units > 0)) return null;
    const G = groups(sc, ctx), on = G.filter((g) => g.count), r = mixRent(G, comparing(sc) ? "reference" : "market", comparing(sc));
    if (!r) return null;
    const kind = on.every((g) => g.kind === "uw") ? "uw" : on.some((g) => g.kind === "est") ? "est" : "proxy";
    if (comparing(sc) && kind === "est") return null;
    return { rent: r.rentHome, vac: r.vac, kind, far: on.filter((g) => g.far).map((g) => ({ beds: g.beds, size: g.size, ref: g.ref, far: g.far })), groups: G };
  }
  // The average rent a home needs for the building to reach a profit on cost of `goal` (0 to break even), with every
  // other number held; null if even four times today's rent won't do it.
  function rentNeeded(sc, ctx, goal) {
    // Solve the evidence case before rent locks, including its rent-weighted vacancy.
    if (comparing(sc)) {
      const ov = { ...sc.ov };
      delete ov.rentHome;
      delete ov.rentBy;
      sc = { ...sc, rentCase: "neutral", ov };
    }
    const a = assumptions(sc, ctx), at = (r) => model(sc, ctx, Object.assign({}, a, { rentHome: r })).margin;
    let lo = 0, hi = Math.max(500, a.rentHome) * 4;
    if (at(hi) < goal) return null;
    for (let i = 0; i < 40; i++) { const mid = (lo + hi) / 2; if (at(mid) < goal) lo = mid; else hi = mid; }
    return comparing(sc) ? hi : Math.ceil(hi / 5) * 5;
  }

  // Fixed design, same financial model. A threshold crossing in the evidence can differ
  // from a change in the modeled result when the reader has locked some or all rents.
  function compareRents(sc, ctx) {
    if (sc.tenure !== "rent" || !(sc.units > 0)) return null;
    const base = { ...sc, rentCase: "neutral" };
    const bm = rentBenchmark(base, ctx), goal = assumptions(base, ctx).margin;
    const need = rentNeeded(base, ctx, goal);
    if (!bm) return { need, reference: null, neutral: null, acs: null, dependsOnACS: null,
      reason: ctx.snap.uw && ctx.snap.prov.uw.stale ? "expired survey" : "missing rent evidence" };
    const active = bm.groups.filter(g => g.count);
    const locked = sc.ov.rentHome != null || active.some(g => g.src === "mine");
    const run = (design) => {
      const m = evaluate(design, ctx);
      return { rent: m.a.rentHome, monthly: m.units * m.rentAvg * (1 - m.a.vac),
        lockGap: locked && need != null && m.a.rentHome > 0 ? need / m.a.rentHome - 1 : null,
        margin: m.margin, maxLand: m.maxLand, meets: m.margin >= goal };
    };
    const ratio = vintage(ctx), neutral = run(base), acs = ratio == null ? null : run({ ...sc, rentCase: "acs" });
    return { reference: bm.rent, need, gap: need == null ? null : need / bm.rent - 1,
      goal, neutral, acs, ratio, extrapolated: true, belowSurveySize: sc.units < 20,
      dependsOnACS: acs ? !neutral.meets && acs.meets : null,
      netArea: active.reduce((sum, g) => sum + g.count * g.size, 0),
      buildingLock: sc.ov.rentHome ?? null, groups: active, far: bm.far,
      proxyBeds: active.filter(g => g.kind === "proxy").map(g => g.beds),
      geography: [...new Set(active.map(g => g.zipBy === "safmr" ? "HUD ZIP/metro on county survey" :
        g.zipBy === "zillow" ? "ZORI ZIP/county fallback" : "no compatible ZIP adjustment"))] };
  }

  function defaults(sc, ctx) {
    ctx = tuneCtx(sc, ctx);
    const D = ctx.snap.D, P = ctx.site.P, t = typeOf(ctx, sc.type), u = sc.units, d = D.defaults, r = D.rates, R = ctx.snap.rents;
    const B = ctx.site.B, I = D.improved, mode = ctx.site.mode, base = sqftCost(sc.type, ctx).cost;
    const lot = B && I ? (() => {
      const keep = mode === "keep", oldRent = (ctx.snap.market && ctx.snap.market.city && ctx.snap.market.city.rent) || I.oldRent;
      return { land: propertyPrice(ctx), closeRate: mode === "own" ? 0 : I.closing,
        demo: keep ? 0 : Math.round(B.sqft * I.demoPerSqFt / 100) * 100,
        abate: keep || (B.built && B.built >= I.abateBefore) ? 0 : Math.max(I.abateMin, Math.round(B.sqft * I.abatePerSqFt / 100) * 100),
        reloc: keep ? 0 : B.homes * I.relocPerHome, oldRent: Math.round(oldRent / 5) * 5, empty: keep ? 0 : I.emptyMonths };
    })() : null;
    const o = {
      ...(lot || {}),
      ...(lot ? {} : { land: P.landValue || Math.round((P.lotSqFt || 0) * (D.landPerLotSqFt[P.fam] || 12) / 1000) * 1000 }),
      cost: base, soft: d.soft, dens: density(sc, ctx), permits: permitFee(D, u * sc.size / t.eff * (sc.ov.cost || base) * density(sc, ctx)),
      tif: Math.round(((sc.type === "town" && (D.trafficFeePerHome.townhouse || {})[ctx.site.tif]) || D.trafficFeePerHome.areas[ctx.site.tif][sc.floors >= 3 ? 1 : 0]) * u),   // townhomes have their own row (ITE 215)
      hookups: (D.hookups.find(([n]) => u <= n) || D.hookups[D.hookups.length - 1])[1],
      rentHome: Math.round(D.rentPerSqFt750 * Math.pow(750 / sc.size, 0.35) * sc.size * ((zipRatio("rent", ctx) || {}).ratio || 1) / 5) * 5,
      saleHome: Math.round(D.salePerSqFt1400 * Math.pow(1400 / sc.size, 0.2) * sc.size * ((zipRatio(saleKey(sc), ctx) || {}).ratio || 1) / 1000) * 1000,
      vac: d.vac, opex: u <= 6 ? d.opexSmall : d.opexLarge, tax: (levyOf(ctx) || {}).rate ?? d.tax, sellCost: d.sellCost,
      ...(D.operations ? ((O, U) => ({ opMgmt: O.mgmt, opWsg: U ? 12 * U.wsg[beds(sc.size)] : O.wsg, opRepairs: O.repairs, opTurnRate: O.turnRate, opTurnCost: O.turnCost, opIns: O.ins,
        opElecFixed: O.elecFixed, opElecHome: U ? 12 * U.elec[sc.floors >= 3 ? "apt" : "low"][beds(sc.size)] : O.elecHome, opStorm: O.storm || 0,
        opAdmin: O.admin, opLand: O.land, opReserve: O.reserve, opScale: 1, wsgBy: O.wsgBy || "owner", elecBy: U ? "tenant" : "owner",
        permLtv: O.perm.ltv, permDscr: O.perm.dscr, permClose: O.perm.closing, permYears: O.perm.years }))(D.operations, D.utilities) : {}),
      ...(D.build && D.build.types[sc.type] ? ((B, P) => ({ bStart: P.start, bBldg: P.bldg, bKitchen: B.kitchen, bBath: B.bath, ...(B.systems != null ? { bSystems: B.systems } : {}), bWall: P.wall, bRoof: P.roof,
        bRest: restPerSqFt(D, sc.type, base) }))(D.build, D.build.types[sc.type]) : {}),
      ...(D.site ? ((S) => ({ siteSurvey: S.survey, siteSurveyHome: S.surveyHome, siteGrade: S.grade, siteService: S.service, siteExtend: S.extend,
        siteStorm: S.storm, siteSidewalk: S.sidewalk, siteExtra: 0 }))(D.site) : {}),
      ...((r) => (r ? { rentHome: r.rentHome, vac: r.vac } : {}))(hasRents(ctx) && u > 0 ? mixRent(groups(sc, ctx), "rent", comparing(sc)) : null),
      ltc: d.ltc, rate: r.sofr + r.constructionSpread, perm: r.t10 + r.permSpread, cap: d.cap, exit: d.exit,
      predev: t.predev, build: Math.round(buildMonths(sc.type, ctx).months) + Math.min(10, u > 40 ? Math.round((u - 40) / 25) : 0),
      lease: Math.min(sc.tenure === "rent" ? 24 : 30, Math.max(2, Math.ceil(u / (sc.tenure === "rent" ? d.leasePerMonth : d.salesPerMonth)))),
      ...rangeDefaults(D, ctx.snap.ev, sc), ...demandDefaults(D), ...tuneDefaults(sc, ctx),
      hold: d.hold, growth: R && R.five != null ? Math.round(R.five * 1000) / 1000 : d.growth, margin: d.margin,
      ...(D.parking ? { parkSurface: D.parking.surface, parkTuck: D.parking.tuck, parkPodium: D.parking.podium, parkUnder: D.parking.under, parkPad: D.parking.pad,
        parkGarage: D.parking.garagePerSqFt, parkFee: D.parking.fee, parkTake: 1, parkSale: D.parking.sale } : {}),
      ...(D.taxes ? { salesTax: rateOn(D.taxes.sales, addMonths(ctx.snap.today || D.taxes.sales[0].from, t.predev + Math.round(Math.round(buildMonths(sc.type, ctx).months) / 2))) } : {}),
      ...(D.retail && retailOk(sc, ctx) ? { retailRent: P.fam === "dt" ? D.retail.rentDowntown : D.retail.rent, retailVac: D.retail.vac, retailTi: D.retail.ti, retailMonths: D.retail.months } : {}),
      ...(capRent(sc, ctx) ? { capRent: capRent(sc, ctx) } : {}),
      ...(D.lihtc && has(sc, "lihtc") ? { creditPrice: D.lihtc.price, bondCost: D.lihtc.bondCost, bondMonths: D.lihtc.months } : {}),
      ...(D.p2p && has(sc, "p2p") ? { p2pFees: D.p2p.fees } : {}),
      ...(sc.prog === "mfte12+p2p" && capRent(sc, ctx, "p2p") ? { capRentP2p: capRent(sc, ctx, "p2p") } : {}),
      ...(D.plat && sc.type === "town" && sc.tenure === "sell" ? { platCost: D.plat.fees + D.plat.perLot * u, platMonths: D.plat.months } : {}),
      ...(D.condo ? { condoSetup: D.condo.setupFixed + D.condo.setupPerHome * u, enclosure: D.condo.enclosureFixed + D.condo.enclosurePerHome * u, quote: 0 } : {}),
    };
    return withFit(marketNow(D, sc, o), sc, ctx);
  }
  // Today's rental market where the data has it (issue 381, step 2; data "leaseUp"): the survey's vacancy is older
  // buildings, full; a new building leases into the market as it is now, more vacant, at the citywide pace, and
  // gives concessions (months of free rent) to fill. Without "leaseUp" nothing changes.
  function marketNow(D, sc, o) {
    const L = D.leaseUp;
    if (!L || sc.tenure !== "rent") return o;
    if (L.perMonth) o.lease = Math.min(24, Math.max(2, Math.ceil(sc.units / L.perMonth)));
    if (L.vacancy && !comparing(sc)) o.vac = Math.max(o.vac, L.vacancy);
    o.concede = L.concession || 0;
    return o;
  }
  // The demand fit (issue 381) on the base numbers: slower lease-up or sales, more vacancy, a lower rent or price.
  function withFit(o, sc, ctx) {
    // The public comparison keeps observed vacancy separate from initial lease-up
    // and does not apply the card's assumed demand penalties.
    if (comparing(sc)) return o;
    const f = fit(sc, ctx);
    if (!f || !f.gap) return o;
    const own = sc.ov && sc.ov.rentBy && Object.keys(sc.ov.rentBy).length;   // rents the reader typed stand as typed
    return Object.assign(o, { lease: Math.min(sc.tenure === "rent" ? 24 : 30, Math.max(2, Math.round(o.lease * f.lease))),
      vac: Math.round(Math.min(0.5, o.vac + f.vac) * 10000) / 10000, rentHome: own ? o.rentHome : Math.round(o.rentHome * f.price / 5) * 5,
      saleHome: Math.round(o.saleHome * f.price / 1000) * 1000, fitScore: Math.round(f.fit * 1000) / 1000 });
  }
  // The most an affordable home may rent for: the city's limits by bedroom count (rents at 80% of median income for
  // MFTE, 60% for tax credits, 115% for Parking 2 People), the bedrooms guessed from the home's size. With MFTE and
  // Parking 2 People together, homes that count for both must meet both, so the lower (MFTE) limit; `only` asks for
  // one program's limit. 8-year MFTE sets no homes aside, so with Parking 2 People only that program's limit applies.
  const beds = (size) => (size < 550 ? 0 : size < 800 ? 1 : size < 1100 ? 2 : 3);
  function capRent(sc, ctx, only) {
    const D = ctx.snap.D, L = D.rentLimits, LIM = { mfte12: "mfte80", mfte8: "mfte80", lihtc: "lihtc60", p2p: "mod115" };
    const k = LIM[only || (sc.prog === "mfte8+p2p" ? "p2p" : (sc.prog || "").split("+")[0])];   // 8-year MFTE sets nothing aside
    if (!k || sc.tenure !== "rent") return null;
    if (L && L[k]) return L[k][beds(sc.size)];
    const ps = D.affordableRentPerSqFt;   // older snapshots priced the limit per sq. ft.
    return ps && (k === "lihtc60" ? ps.lihtc60 : ps.mfte80) * sc.size;
  }
  // The city's limits exclude utilities, but rent plus utilities may not pass 30% of income, so an affordable home
  // rents for the limit less what its tenant pays for utilities: the housing authority's allowance, the same monthly
  // figure the owner would pay (opWsg, opElecHome are a year). Nothing comes off where the owner pays.
  const tenantUtil = (a) => ((a.wsgBy === "tenant" ? a.opWsg || 0 : 0) + (a.elecBy === "tenant" ? a.opElecHome || 0 : 0)) / 12;
  const assumptions = (sc, ctx) => Object.assign(defaults(sc, ctx), sc.ov);   // defaults() applies the reader's model settings
  // Property tax: the lot's own tax code area, found by its school district (issue 324, step 3); null where the
  // district's rate isn't read yet, and the default (Spokane Public Schools) stands in.
  const levyOf = (ctx) => { const L = ctx.snap.D.levy, sd = ctx.site.P && ctx.site.P.sd; return (L && sd && (L.rates || []).find((x) => String(x.sd) === sd)) || null; };

  // ---- parking (issue 320, step C; layouts issue 329) --------------------------------------------
  // sc.park: { per, count, where }. per is spaces per home, count a total (one or the other, or neither:
  // "none set", no spaces and no cost). where: "surface" (a lot beside the building), "tuck" (tuck-under: open stalls
  // in a row under the back of the building), "podium" (the whole ground floor in concrete, the homes above), or
  // "under" (one or two levels below the lot, down a ramp); "inside", saved before issue 329, reads as "podium". For
  // townhomes "none", "pad", "garage1", "garage2" (a garage on the ground floor of each home). A rough fit on lot
  // areas and the building code's accessible spaces, not a site plan.
  const TOWN_PARK = ["none", "pad", "garage1", "garage2"], LAYOUTS = ["surface", "tuck", "podium", "under"];
  const isTown = (sc) => sc.type === "town";
  const whereOf = (sc) => { const w = sc.park ? sc.park.where : "none"; return w === "inside" ? "podium" : w; };
  const parkSet = (sc) => !!sc.park && (isTown(sc) && !sc.park.shared ? sc.park.where !== "none" && TOWN_PARK.includes(sc.park.where) : sc.park.per != null || sc.park.count != null);
  function wanted(sc) {   // spaces the reader asked for: a ratio rounds up to whole spaces (13 homes × 0.75 → 10)
    const k = sc.park;
    if (!parkSet(sc)) return 0;
    if (isTown(sc) && !k.shared) return sc.units * (k.where === "garage2" ? 2 : 1);
    if (k.count != null) return Math.max(0, Math.round(k.count));
    return Math.max(0, Math.ceil(Math.round(k.per * sc.units * 1e6) / 1e6));
  }
  // Accessible spaces (IBC 1106.2 and 1106.5, as Washington adopts them): 2% of the spaces, at least one, for a
  // building with Type B homes (4 or more, not townhomes); one in six of them van-sized. Each is wider than an
  // ordinary space, so together they take `extra` ordinary spaces' room.
  function accessible(sc, n, K) {
    const A = K && K.accessible;
    if (!A || !n || isTown(sc) || sc.units < A.fromHomes) return { acc: 0, van: 0, extra: 0 };
    const acc = Math.max(1, Math.ceil(Math.round(n * A.share * 1e6) / 1e6)), van = Math.ceil(acc / A.vanEvery);
    return { acc, van, extra: Math.ceil(((acc - van) * (A.carFt - A.stallFt) + van * (A.vanFt - A.stallFt)) / A.stallFt - 1e-9) };
  }
  function parking(sc, ctx) {
    ctx = tuneCtx(sc, ctx);
    const K = ctx.snap.D.parking, P = ctx.site.P, t = typeOf(ctx, sc.type), fl = Math.max(1, sc.floors);
    const gfa = sc.units * sc.size / t.eff, want = wanted(sc), where = whereOf(sc);
    const out = { set: parkSet(sc) && !!K, where, want, fit: 0, have: 0, short: 0, inN: 0, inSqFt: 0, landSqFt: 0, lotSqFt: P.lotSqFt || 0, buildSqFt: gfa / fl,
      acc: 0, van: 0, levels: 0, perLevel: 0, deck: 0 };
    if (!out.set) return Object.assign(out, { want: 0 });
    const lot = P.lotSqFt || 0, open = lot * K.openShare, Q = K.sqFt, A = accessible(sc, want, K), need = want + A.extra;
    const done = (fit) => {   // fit in ordinary spaces' room: the most spaces whose accessible ones fit with them
      let f = Math.max(0, fit);
      while (f > 0 && f + accessible(sc, f, K).extra > fit) f--;
      out.fit = f;
      out.have = Math.min(want, out.fit);
      out.short = want - out.have;
      if (out.have) Object.assign(out, accessible(sc, out.have, K));
      return out;
    };
    if (where === "garage1" || where === "garage2") {   // inside each townhome, on the ground floor
      const g = K.garageSqFt[where] * sc.units, foot = (gfa + g) / fl;
      out.fit = foot <= (P.footprintSqFt || 0) && gfa + g <= gfaMax(P, sc.floors) + 1 ? want : 0;
      out.inSqFt = out.fit ? g : 0;
      out.buildSqFt = foot;
      out.have = Math.min(want, out.fit);
      out.short = want - out.have;
      return out;
    }
    if (where === "tuck") {   // a row of open stalls under the back of the building, off a driveway outside
      // Each one takes floor area the homes can't use and needs its stretch of driveway; surface spaces can face them
      // across it. Only as many under the building as the lot needs.
      const foot0 = gfa / fl, row = Math.floor(foot0 / Math.min(K.tuckDepth, Math.sqrt(foot0)) / 9);
      const room = Math.min(P.footprintSqFt || 0, (P.footprintSqFt || 0) * fl - gfa, gfaMax(P, sc.floors) - gfa);
      const inCap = Math.max(0, Math.min(row, Math.floor(room / Q.tuck)));
      const outside = (n) => {   // surface spaces beside n tuck-under ones: { n, facing, rest }, or null if their driveway won't fit
        let F = lot - open - (gfa + n * Q.tuck) / fl - n * Q.tuckAisle;
        if (F < 0) return null;
        const facing = Math.min(n, Math.floor(F / Q.tuckFacing));
        F -= facing * Q.tuckFacing;
        return { facing, rest: Math.floor(F / Q.surface) };
      };
      const tot = (i) => { const o = outside(i); return o ? i + o.facing + o.rest : -1; };
      let n = 0, best = -1, bestN = 0;
      for (let i = 0; i <= inCap; i++) if (tot(i) > best) { best = tot(i); bestN = i; }
      if (best < 0) return done(0);   // the building leaves no land for a driveway
      while (n < inCap && tot(n) < need) n++;
      if (tot(n) < need) n = bestN;
      const o = outside(n);
      done(best);
      const outN = Math.max(0, Math.min(out.have + (out.extra || 0), n + o.facing + o.rest) - n), f = Math.min(outN, o.facing);
      out.inN = Math.min(n, out.have);
      out.inSqFt = n * Q.tuck;
      out.buildSqFt = (gfa + out.inSqFt) / fl;
      out.landSqFt = n * Q.tuckAisle + f * Q.tuckFacing + (outN - f) * Q.surface;
      return out;
    }
    if (where === "podium") {   // the ground floor is all parking (less the lobby and stairs); the homes start a floor up
      const foot = sc.floors >= 2 ? gfa / (sc.floors - 1) : Infinity;
      if (foot > (P.footprintSqFt || 0) + 1 || gfa + foot > gfaMax(P, sc.floors) + 1) return done(0);   // no room for the extra floor
      const deck = Math.floor(foot * (1 - K.podiumCore) / Q.podium), free = Math.max(0, lot - open - foot), outCap = Math.floor(free / Q.surface);
      done(deck + outCap);
      out.deck = deck;
      out.inN = Math.min(deck, out.have);   // the deck fills first: it's built whether or not every space is used
      out.inSqFt = foot;
      out.buildSqFt = foot;
      out.landSqFt = Math.max(0, Math.min(out.have + (out.extra || 0), deck + outCap) - deck) * Q.surface;
      return out;
    }
    if (where === "under") {   // levels below the lot, each less the ramp; the ramp's mouth takes some of the ground floor
      const per = Math.max(0, Math.floor((lot * K.underShare - K.rampSqFt) / Q.under)), ok = per >= K.rampMin;
      out.perLevel = ok ? per : 0;
      done(ok ? per * K.maxLevels : 0);
      out.levels = out.have ? Math.min(K.maxLevels, Math.ceil((out.have + (out.extra || 0)) / per)) : 0;
      out.inN = out.have;
      out.inSqFt = out.have ? K.rampGround : 0;
      out.buildSqFt = (gfa + out.inSqFt) / fl;
      return out;
    }
    // surface or driveway pads: the land the building and some open space leave
    const free = Math.max(0, lot - open - out.buildSqFt), per = where === "pad" ? Q.pad : Q.surface;
    if (where === "pad") { out.fit = Math.floor(free / per); out.have = Math.min(want, out.fit); out.short = want - out.have; out.landSqFt = out.have * per; return out; }
    done(Math.floor(free / per));
    out.landSqFt = (out.have + (out.extra || 0)) * per;
    return out;
  }
  function parkCost(k, sc, ctx, a) {
    if (!k.set || !k.have) return 0;
    if (k.where === "garage1" || k.where === "garage2") return k.inSqFt * a.parkGarage;
    if (k.where === "tuck") return k.inN * a.parkTuck + (k.have - k.inN) * a.parkSurface;
    if (k.where === "podium") return k.deck * a.parkPodium + (k.have - k.inN) * a.parkSurface;   // the whole deck, used or not
    return k.have * (k.where === "under" ? a.parkUnder : k.where === "pad" ? a.parkPad : a.parkSurface);
  }
  // A reader's parking carries to other buildings: townhome garages become a ratio elsewhere, and back.
  function carryPark(park, id) {
    if (!park) return park;
    const town = id === "town", fromTown = TOWN_PARK.includes(park.where);
    if (town === fromTown) return Object.assign({}, park);
    if (town) {
      const per = park.count != null ? null : park.per;
      return { per: null, count: null, where: per == null && park.count == null ? "none" : per === 0 ? "none" : per >= 2 ? "garage2" : "garage1" };
    }
    return { per: park.where === "none" ? null : park.where === "garage2" ? 2 : 1, count: null, where: park.where === "pad" || park.where === "none" ? "surface" : "tuck" };
  }

  // ---- Washington condo rules (issue 320, step D) --------------------------------------------------
  // Two separate questions, for one building (b: { tenure, town, units, stories, parkingStory, retailStory,
  // stacked, platted, covenant, created }):
  //  1. Warranty, condos only (RCW 64.90.670/.675(4), HB 2304): may the builder give an insured 2-10 express
  //     warranty instead of the full implied warranties? Possible is not secured: it still needs a quote.
  //  2. Building enclosure, any tenure (RCW 64.55.010(6)): does the building need enclosure design documents
  //     and inspection? Exclusions: two or fewer attached homes; each home on its own platted lot; one owner
  //     with a recorded covenant not to sell as condos; 12 or fewer homes on two or fewer stories; 12 or fewer
  //     on three if one story is parking or retail, unless the builder uses the insured warranty.
  // A screening aid with the statutes cited, not legal advice; Washington counsel should review before relying on it.
  function waRules(b, K) {
    const out = { warranty: null, warrantyWhy: "", enclosure: false, enclosureWhy: "" };
    const n = b.units, st = b.stories, small = n <= K.maxUnits;
    if (b.tenure === "sell" && !b.platted) {
      if (!b.created || b.created < K.insuredFrom) { out.warranty = "review"; out.warrantyWhy = "condos created before July 27, 2025 follow older rules"; }
      else {
        const a = small && (st <= 2 || (st <= 3 && b.parkingStory) || !b.stacked);
        const four = b.created >= K.fourStoryFrom && small && st <= 4;
        out.warranty = a || four ? "insured" : "implied";
        out.warrantyWhy = a || four ? `${n} homes on ${st} ${st === 1 ? "story" : "stories"}: an insured warranty may replace the implied warranties (RCW 64.90.675(4)${four && !a ? "(b)" : "(a)"})`
          : !small ? `more than ${K.maxUnits} homes in one building: the full implied warranties apply (RCW 64.90.670)`
          : `${st} stories${b.created < K.fourStoryFrom ? ", created before June 11, 2026" : ""}: the full implied warranties apply (RCW 64.90.670)`;
      }
    }
    const insuredUsed = out.warranty === "insured";
    const ex = n <= 2 ? "two or fewer attached homes"
      : !b.stacked && b.platted ? "each home is on its own platted lot"
      : b.tenure === "rent" && b.covenant ? "one owner, with a recorded covenant not to sell the homes as condos"
      : small && st <= 2 ? `${K.maxUnits} or fewer homes on two or fewer stories`
      : small && st <= 3 && (b.parkingStory || b.retailStory) && !insuredUsed ? `${K.maxUnits} or fewer homes on three stories, one of them parking or retail`
      : "";
    out.enclosure = !ex;
    out.enclosureWhy = ex ? `Not required: ${ex} (RCW 64.55.010)` : "Required: enclosure design documents and inspection by a qualified inspector (RCW 64.55)";
    return out;
  }
  // ---- Washington taxes (issue 320, step F): sales tax on construction, and real estate excise tax on sales -------
  // A speculative builder pays retail sales tax on the whole construction contract (DOR, speculative building); the
  // sale of the finished homes pays real estate excise tax instead: the state's graduated rates plus Spokane's 0.5%.
  const rateOn = (table, iso) => (table.filter((r) => r.from <= iso).pop() || table[0]).rate;
  function reet(price, iso, T) {
    const st = T.reet.filter((r) => r.from <= iso).pop() || T.reet[0];
    let tax = 0, lo = 0;
    for (const [hi, r] of st.brackets) { const top = hi == null ? Infinity : hi; if (price > lo) tax += (Math.min(price, top) - lo) * r; lo = top; }
    return tax + price * T.reetLocal;
  }
  const addMonths = (iso, m) => { const d = new Date(`${iso}T12:00:00Z`); d.setUTCMonth(d.getUTCMonth() + m); return d.toISOString().slice(0, 10); };
  function rules(sc, ctx, months) {
    const K = ctx.snap.D.condo;
    if (!K) return null;
    const k = parking(sc, ctx), town = sc.type === "town";
    return Object.assign(waRules({ tenure: sc.tenure, units: sc.units, stories: sc.floors, parkingStory: k.where === "podium" && k.inN > 0 || (k.where === "garage1" || k.where === "garage2") && k.have > 0,
      retailStory: sc.ground === "retail", stacked: !town, platted: town && sc.tenure === "sell" && !townCondo(sc), covenant: sc.covenant !== false,
      created: ctx.snap.today ? addMonths(ctx.snap.today, months) : K.fourStoryFrom }, K), { created: ctx.snap.today ? addMonths(ctx.snap.today, months) : null });
  }

  // ---- the money, month by month ------------------------------------------------------------
  function irr(flows) {
    const npv = (r) => flows.reduce((a, f, i) => a + f / Math.pow(1 + r, i), 0);
    let lo = -0.5, hi = 0.2;
    if (npv(lo) * npv(hi) > 0) return null;
    for (let i = 0; i < 80; i++) { const m = (lo + hi) / 2; if (npv(lo) * npv(m) <= 0) hi = m; else lo = m; }
    return Math.pow(1 + lo, 12) - 1;
  }

  // ---- operating costs (issue 336, step 4) --------------------------------------------------------
  // Line by line, a year: management on rent collected, owner-paid utilities, repairs, turnover, insurance on what the
  // building would cost to rebuild, common electricity, accounting, and landscaping by open area. A flat figure a home
  // the reader typed (ov.opex) wins, as before. Reserves are set aside after net operating income.
  // ---- site prep (issue 336, step 5b) ---------------------------------------------------
  // Site work from the lot's map measurements (capacity.py / lot_site.py) at placeholder prices. A measurement the
  // tiles don't have yet leaves its line out; it is never priced at zero. siteExtra: room the reader adds for a cost
  // no map shows (maxSite solves for it). Returns { lines: [[id, cost, measured]], total, flags, missing }.
  function siteWork(sc, ctx, a, x) {
    const S = ctx.snap.D.site, P = ctx.site.P || {};
    if (!S || a.siteSurvey == null) return null;
    const lines = [], flags = [], missing = [], u = sc.units, bl = x.bldgs || 1;
    lines.push(["survey", a.siteSurvey + a.siteSurveyHome * u, false]);
    if (P.groundFallFt != null) {
      lines.push(["grade", x.foot * a.siteGrade * Math.max(0, P.groundFallFt - S.flatFt), true]);
      if (P.lotSqFt && P.groundFallFt / Math.sqrt(P.lotSqFt) > S.steep) flags.push("steep");
    } else missing.push("grade");
    for (const k of ["water", "sewer"]) {
      const d = P[`${k}MainFt`];
      if (d == null) { missing.push(k); continue; }
      lines.push([k, (Math.min(d, S.farFt) + S.toBuilding) * a.siteService * bl, true]);
      if (d > S.farFt) { lines.push([`${k}Extend`, (d - S.farFt) * a.siteExtend, true]); flags.push(`${k}Far`); }
    }
    lines.push(["storm", (x.foot + (x.paved || 0)) * a.siteStorm, false]);
    if (P.sidewalkGapFt != null) lines.push(["sidewalk", P.sidewalkGapFt * a.siteSidewalk, true]);
    else missing.push("sidewalk");
    if (a.siteExtra) lines.push(["extra", a.siteExtra, false]);
    if (P.flood) flags.push("flood");
    return { lines, total: lines.reduce((t, l) => t + l[1], 0), flags, missing, fallFt: P.groundFallFt, gapFt: P.sidewalkGapFt, waterFt: P.waterMainFt, sewerFt: P.sewerMainFt, flood: P.flood || null, paved: x.paved || 0, foot: x.foot };
  }
  // The most extra site work (dollars, beyond what's priced) the design can take and still meet goal; null if it misses already.
  function maxSite(sc, ctx, goal) {
    const a = assumptions(sc, ctx), at = (v) => model(sc, ctx, Object.assign({}, a, { siteExtra: v }));
    const m0 = at(0);
    if (a.siteSurvey == null || !(m0.margin >= goal)) return null;
    let lo = 0, hi = Math.max(1e5, m0.tdc);
    if (at(hi).margin >= goal) return hi;
    for (let i = 0; i < 40; i++) { const mid = (lo + hi) / 2; if (at(mid).margin >= goal) lo = mid; else hi = mid; }
    return Math.floor(lo / 1000) * 1000;
  }

  // ---- construction by part (issue 336, step 5) ------------------------------------------------------
  // The building's shape, roughly: one rectangle (aspect = length / width), or townhomes in rows of up to
  // townRow homes, each townDepth deep, with shared side walls. Outside wall = perimeter × floors × floorH.
  function shape(D, type, units, size, floors, eff) {
    const B = D.build, P = B.types[type], gfa = units * size / eff, foot = gfa / Math.max(1, floors);
    if (type === "town") {
      const rows = Math.max(1, Math.ceil(units / B.townRow)), wide = size / Math.max(1, floors) / B.townDepth;
      let per = 0;
      for (let r = 0, left = units; r < rows; r++, left -= B.townRow) per += 2 * (Math.min(B.townRow, left) * wide + B.townDepth);
      return { gfa, foot, wall: per * floors * B.floorH, bldgs: rows };
    }
    const t = D.types.find((x) => x.id === type), n = t && t.perBuilding ? Math.max(1, Math.ceil(units / t.perBuilding)) : 1;   // fourplexes: several buildings on one site
    const w = Math.sqrt(foot / n / P.aspect);
    return { gfa, foot, wall: n * 2 * (w + w * P.aspect) * floors * B.floorH, bldgs: n };
  }
  // Bathrooms: by bedrooms (data "baths": studio, 1, 2, 3+), from the reader's mix or the one their size implies.
  function bathsOf(D, sc) {
    const n = mix(sc, { snap: { D } });
    return n.reduce((t, c, b) => t + c * D.build.baths[b], 0);
  }
  // "Everything else" a sq. ft.: what's left of the type's typical design once its named parts are priced,
  // so that design adds up to the type's cost a sq. ft. (`cost`: the public sources' figure, else the type's own).
  // Never below zero.
  function restPerSqFt(D, type, cost) {
    const B = D.build, P = B.types[type], t = D.types.find((x) => x.id === type), [u, size, floors] = P.ref;
    const g = shape(D, type, u, size, floors, t.eff);
    const named = P.start + P.bldg * g.bldgs + (B.kitchen + (B.systems || 0)) * u + B.bath * bathsOf(D, { units: u, size }) + P.wall * g.wall + P.roof * g.foot;
    return Math.max(0, Math.round(((cost || t.cost) * g.gfa - named) / g.gfa * 100) / 100);
  }
  // The parts for this design, or null without the data (old files) or the reader's numbers. The type's cost a sq. ft.
  // (a.cost) against the figure the parts were set to (sqftCost) scales every part, so "costs rise 10%" still means 10%
  // and a reader's own kitchen price stays exact. Returns lines [id, quantity, unit cost, cost].
  function parts(sc, ctx, a) {
    const D = ctx.snap.D, t = typeOf(ctx, sc.type);
    if (!D.build || !D.build.types[sc.type] || a.bRest == null) return null;
    const g = shape(D, sc.type, sc.units, sc.size, sc.floors, t.eff), k = a.cost / sqftCost(sc.type, ctx).cost, baths = bathsOf(D, sc);
    const lines = [["start", 1, a.bStart], ["bldg", g.bldgs, a.bBldg], ["kitchen", sc.units, a.bKitchen], ["bath", baths, a.bBath],
      ...(a.bSystems != null ? [["systems", sc.units, a.bSystems]] : []),   // issue 381: what every home needs whatever its size
      ["wall", g.wall, a.bWall * (a.dens || 1)], ["roof", g.foot, a.bRoof * (a.dens || 1)], ["rest", g.gfa, a.bRest * (a.dens || 1)]].map(([id, q, c]) => [id, q, c * k, q * c * k]);
    const stairs = Math.min(g.gfa - sc.units * sc.size, D.build.types[sc.type].stairs * sc.floors * D.build.stairSqFt);
    return { lines, total: lines.reduce((x, l) => x + l[3], 0), flat: g.gfa * a.cost, gfa: g.gfa, foot: g.foot, wall: g.wall, bldgs: g.bldgs, baths,
      homes: sc.units * sc.size, stairs: Math.max(0, stairs) };
  }

  function runCosts(sc, a, x) {
    if (sc.ov && sc.ov.opex != null || a.opMgmt == null) {
      const t = x.units * a.opex;
      return { lines: [["opex", t]], total: t, reserve: 0 };
    }
    const u = x.units, k = a.opScale ?? 1;
    const lines = [
      ["mgmt", x.collected * a.opMgmt],
      ["wsg", a.wsgBy === "tenant" ? 0 : a.opWsg * u],
      ["repairs", a.opRepairs * u],
      ["turn", a.opTurnRate * a.opTurnCost * u],
      ["ins", a.opIns * x.rebuild],
      ["elec", a.elecBy === "tenant" ? a.opElecFixed : a.opElecFixed + a.opElecHome * u],
      ["admin", a.opAdmin],
      ["land", a.opLand * Math.max(0, x.open)],
      ["storm", (a.opStorm || 0) * Math.max(0, x.paved || 0) / 43560],   // the city's charge is per acre of roof and paving
    ].map(([key, v]) => [key, v * k]);
    return { lines, total: lines.reduce((t, l) => t + l[1], 0), reserve: (a.opReserve || 0) * u, paved: Math.max(0, x.paved || 0) };
  }
  // Annual payments on $1 of a loan: the monthly payment times 12; interest-free loans repay evenly.
  const constant = (rate, years) => { const r = rate / 12, n = years * 12; return 12 * (r > 0 ? r / (1 - Math.pow(1 + r, -n)) : 1 / n); };

  function model(sc, ctx, a) {
    ctx = tuneCtx(sc, ctx);
    const D = ctx.snap.D, t = typeOf(ctx, sc.type), rent = sc.tenure === "rent";
    const units = sc.units, gfa = units * sc.size / t.eff, pk = parking(sc, ctx), park = parkCost(pk, sc, ctx, a);
    const underM = pk.have && pk.where === "under" ? D.parking.underMonths * pk.levels : 0;
    const lots = sc.type === "town" && sc.tenure === "sell" && !townCondo(sc) && D.plat;   // a unit lot subdivision
    const lihtc = has(sc, "lihtc"), p2p = has(sc, "p2p") && D.p2p, m12 = has(sc, "mfte12"), m8 = has(sc, "mfte8");
    const land = a.land, P0 = Math.max(1, Math.round(a.predev) + (lots ? Math.round(a.platMonths || 0) : 0) + (lihtc ? Math.round(a.bondMonths || 0) : 0)), C = Math.max(1, Math.round(a.build) + underM), L = Math.max(1, Math.round(a.lease));
    const wa = rules(sc, ctx, P0 + C), condo = wa && wa.warranty != null;
    const legal = (condo ? a.condoSetup || 0 : 0) + (wa && wa.enclosure ? a.enclosure || 0 : 0) + (a.quote || 0) + (lots ? a.platCost || 0 : 0) + (a.consolidate || 0);   // consolidate: joining lots into one site (issue 331), reader's figure   // quote: a warranty or liability insurance quote, if the reader has one
    const T = D.taxes, M = D.mfte, mfteFee = M && (m12 || m8) ? M.fees : 0;
    // Retail: a taller first floor at the building's cost per sq. ft., plus an allowance to fit out each tenant's space.
    const R = D.retail, rg = retailGross(sc, ctx), rl = rg * (R ? R.eff : 0);
    const retailCost = rg ? rg * a.cost * (1 + R.groundPremium) + rl * (a.retailTi || 0) : 0;
    const rnoi = rg ? rl * (a.retailRent || 0) * (1 - (a.retailVac || 0)) : 0;   // net leases: tenants pay tax, insurance and upkeep
    const RM = Math.max(0, Math.round(a.retailMonths || 0));
    const rvalue = rg ? rnoi / (a.cap + R.capPremium) - rnoi * RM / 12 : 0;      // worth once leased, less the rent lost filling it
    const build = parts(sc, ctx, a), foot = build ? build.foot : gfa / Math.max(1, sc.floors);
    const site = siteWork(sc, ctx, a, { foot, bldgs: build ? build.bldgs : 1, paved: pk.landSqFt || 0 }), siteCost = site ? site.total : 0;
    const hard = (build ? build.total : gfa * a.cost * (a.dens || 1)) + retailCost + siteCost, soft = (hard + park) * a.soft;
    // Sales tax on the construction contract. Parking 2 People defers it on the homes for good (RCW 82.92), not on retail.
    const stax = T ? (p2p ? retailCost : hard + park) * (a.salesTax || 0) : 0;
    const bond = lihtc ? (land + hard + park + soft) * (a.bondCost || 0) : 0;   // tax-exempt bonds: issuer, lender, and agency fees
    const fees = a.tif + a.hookups + a.permits + legal + mfteFee + stax + bond + (p2p ? a.p2pFees || 0 : 0);
    const concessions = rent ? units * a.rentHome * (a.concede || 0) : 0;   // free months to fill a new building (leaseUp)
    const holdYrs = Math.max(1, Math.round(a.hold));
    const mfteYrs = m12 ? 12 : m8 ? 8 : 0;
    // Set-asides are whole homes: MFTE rounds up, and Parking 2 People needs at least two. With both, a home may
    // count for both programs (Anthony, Dec 14, 2026): the set-aside is the larger of the two, the overlap rents at
    // the lower (MFTE) limit, and Parking 2 People's extra homes at its own.
    const mShare = m12 ? (units >= 12 ? 0.3 : 0.25) : 0;
    const mAff = M && m12 ? Math.ceil(mShare * units - 1e-9) / units : mShare;
    const pAff = p2p ? Math.max(2, Math.ceil(D.p2p.share * units - 1e-9)) / units : 0;
    const afford = lihtc ? 1 : Math.max(mAff, pAff), both = m12 && p2p ? Math.min(mAff, pAff) : afford;
    const ua = tenantUtil(a), cap0 = a.capRent != null ? a.capRent - ua : a.rentHome, cap1 = a.capRentP2p != null ? a.capRentP2p - ua : cap0;
    const rentHome = a.rentHome * (1 - afford) + Math.min(a.rentHome, cap0) * both + Math.min(a.rentHome, cap1) * (afford - both);
    const B = ctx.site.B, mode = ctx.site.mode, homesNow = B ? B.homes : 0;
    // Clearing the lot: closing on the purchase, tearing down, asbestos and lead, helping tenants move, and
    // the rent lost while the building sits empty. Keeping the building costs none of that, and its value
    // (what its rent is worth, after costs and tax) stays with the owner.
    const closing = B ? land * (a.closeRate || 0) : 0, lostRent = B ? homesNow * (a.oldRent || 0) * (a.empty || 0) : 0;
    const clear = B ? closing + (a.demo || 0) + (a.abate || 0) + (a.reloc || 0) + lostRent : 0;
    const kept = B && mode === "keep" ? Math.max(0, homesNow * ((a.oldRent || 0) * 12 * (1 - a.vac) - a.opex)) / (a.cap + a.tax) : 0;
    const budget = land + clear + hard + park + soft + fees + concessions;
    const done = P0 + C, months = done + L + (rent ? holdYrs * 12 : 0);
    const spend = new Array(months + 1).fill(0);
    spend[0] += land + closing;
    spend[P0] += clear - closing;   // the building comes down at the end of planning
    for (let m = 1; m <= P0; m++) spend[m] += soft * 0.4 / P0;
    for (let m = P0 + 1; m <= done; m++) spend[m] += (hard + park + soft * 0.6 + fees) / C;
    if (concessions) spend[Math.min(months, done + 1)] += concessions;
    const eqNeed = budget * (1 - a.ltc);
    let noiEx = 0, noiFull = 0, value = 0, sales = 0, credits = 0, ops = null, refi = null;
    if (rent) {
      const parkIn = pk.have * (a.parkFee || 0) * 12 * (1 - a.vac) * (a.parkTake ?? 1);   // spaces rented separately, the share that rent
      const collected = units * rentHome * 12 * (1 - a.vac) + parkIn;
      ops = runCosts(sc, a, { units, collected, rebuild: hard - retailCost - siteCost + park, open: (pk.lotSqFt || 0) - (pk.buildSqFt || 0) - (pk.landSqFt || 0),
        paved: (pk.buildSqFt || 0) + (pk.landSqFt || 0) });
      const pre = collected - ops.total;
      noiFull = pre / (1 + a.tax / a.cap);             // the tax follows the value, which follows the income
      noiEx = pre - land * a.tax;                      // MFTE: only the land is taxed
      value = rvalue + noiFull / a.cap + (mfteYrs ? (noiEx - noiFull) * (1 - Math.pow(1.07, -mfteYrs)) / 0.07 : 0);
      // 4% credits: ten years of 4% of the eligible basis (building, parking, and design, not land or retail),
      // 30% more in a Qualified Census Tract, sold to investors at the credit price.
      if (lihtc) credits = D.lihtc ? (hard - retailCost + park + soft) * D.lihtc.basis * (ctx.site.qct ? D.lihtc.boost : 1) * D.lihtc.rate * 10 * (a.creditPrice || 0)
        : (hard + soft) * 0.9 * (ctx.site.qct ? 1.3 : 1) * 0.04 * 10 * 0.85;
    } else {
      const price = a.saleHome + (pk.have ? a.parkSale || 0 : 0);
      sales = rvalue * (1 - a.sellCost) + units * (price * (1 - a.sellCost) - (T ? reet(price, addMonths(ctx.snap.today || T.reet[0].from, P0 + C + L), T) : 0));   // each closing pays its own excise tax
    }
    // MFTE starts the January after the final certificate is recorded (at completion), and runs 8 or 12 years from then.
    const exFrom = M && ctx.snap.today ? done + 12 - new Date(`${addMonths(ctx.snap.today, done)}T12:00:00Z`).getUTCMonth() : null;
    let eqIn = 0, loan = 0, interest = 0, holding = 0, cost = 0, peakLoan = 0, short = 0;
    const flows = new Array(months + 1).fill(0);
    const put = (m, v) => { eqIn += v; flows[m] -= v; };   // investors pay
    for (let m = 0; m <= months; m++) {
      let need = spend[m];
      if (m <= done) { holding += land * a.tax / 12; need += land * a.tax / 12; }
      const building = !rent || m <= done + L;   // a sale project pays the construction rate until its sales repay the loan
      const intM = building ? loan * a.rate / 12 : 0;   // a rental's permanent loan is paid below, once it is full
      if (building) { interest += intM; need += intM; }
      cost += need;
      const fromEq = Math.min(need, Math.max(0, eqNeed - eqIn));
      const room = Math.max(0, a.ltc * cost - loan), fromLoan = Math.min(need - fromEq, room);   // the lender never lends past its share of cost
      put(m, need - fromLoan); loan += fromLoan;
      if (rent && m > done) {
        const yrs = (m - done - L) / 12, grow = Math.pow(1 + a.growth, Math.max(0, yrs));
        const ex = mfteYrs && (exFrom != null ? m >= exFrom && m < exFrom + mfteYrs * 12 : yrs < mfteYrs);
        const n = (ex ? noiEx : noiFull) * grow * Math.min(1, (m - done) / L) / 12 + (m > done + RM ? rnoi * grow / 12 : 0);
        if (m > done + L) {   // the permanent loan's payment and the reserve come out of each month's income
          const i = loan * a.perm / 12, pay = refi ? Math.min(loan + i, refi.pay) : i;   // without lender terms (old files): interest only, as before
          loan = Math.max(0, loan + i - pay);
          flows[m] += n - pay - (ops ? ops.reserve / 12 : 0);
        } else if (n < 0) put(m, -n);
        else { const pay = Math.min(loan, n); loan -= pay; flows[m] += n - pay; }
        if (m === done + L && credits) { const pay = Math.min(loan, credits); loan -= pay; flows[m] += credits - pay; }
        if (m === done + L && a.permDscr != null) {   // full: a permanent loan pays off the construction loan; investors cover any gap
          const k = constant(a.perm, a.permYears || 30), qual = noiFull - (ops ? ops.reserve : 0), close = a.permClose || 0;
          const byValue = value * (a.permLtv ?? 0.75), byRent = qual > 0 && a.permDscr > 0 ? qual / (a.permDscr * k) : 0;
          const most = Math.max(0, Math.min(byValue, byRent)), balance = loan;
          const amount = Math.min(most, balance / (1 - close)), gap = Math.max(0, balance + close * amount - amount);
          if (gap > 0) put(m, gap);
          loan = amount;
          refi = { balance, byValue, byRent, most, amount, closing: close * amount, gap, pay: amount * k / 12, qual, k, dscr: amount > 0 ? qual / (amount * k) : null };
        }
      }
      if (!rent && m > done) { const s = sales / L, pay = Math.min(loan, s); loan -= pay; flows[m] += s - pay; }
      peakLoan = Math.max(peakLoan, loan);
    }
    if (rent) {
      const exit = noiFull * Math.pow(1 + a.growth, holdYrs) / (a.cap + a.exit) + (rnoi ? rnoi * Math.pow(1 + a.growth, holdYrs) / (a.cap + R.capPremium + a.exit) : 0);
      flows[months] += exit * 0.98 - (T ? reet(exit, addMonths(ctx.snap.today || T.reet[0].from, months), T) : 0) - loan;
    }
    else if (loan > 0) { short = loan; put(months, loan); loan = 0; }   // sales fell short of the loan: investors pay off the rest
    const tdc = budget + interest + holding, worth = (rent ? value + credits : sales) + kept, profit = worth - tdc;
    // An owner pays nothing for the property, so there are two answers: one counts what they give up by not
    // selling it (the margin above), and one counts only the new cash they put in.
    const cash = B && mode === "own" ? { profit: profit + land, spend: tdc - land, margin: tdc > land ? (profit + land) / (tdc - land) : null } : null;
    // gap: for tax-credit deals, the public money it would take to break even.
    const back = flows.reduce((s, f, i) => s + (f > 0 || i > done + L ? f : 0), 0);
    return {
      t, a, rent, units, gfa, used: gfa / (ctx.site.P.floorAreaSqFt || 1), hard, build, site, park, pk, wa, legal, stax, bond, retail: rg ? { sqft: Math.round(rl), gross: Math.round(rg), cost: retailCost, noi: rnoi, value: rvalue } : null, lots: !!lots, clear, closing, lostRent, kept, cash, setAside: Math.round(afford * units), setAsideBoth: m12 && p2p ? Math.round(both * units) : 0, rentAvg: rentHome, exFrom, soft, fees, concessions, land, interest, holding, tdc, value, sales, credits, worth,
      noi: mfteYrs ? noiEx : noiFull, profit, gap: lihtc && profit < 0 ? -profit : 0, margin: profit / tdc, yoc: (mfteYrs ? noiEx : noiFull) / tdc,
      P0, C, L, holdYrs, eqIn, back, mult: back / eqIn, irr: irr(flows), peakLoan, short, ops, refi,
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

  const marginOf = (sc, ctx) => model(sc, ctx, assumptions(sc, ctx)).margin;   // the margin alone, for quick solving
  function evaluate(sc, ctx) {
    ctx = tuneCtx(sc, ctx);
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
      for (const tenure of ["rent", "sell"]) for (const prog of PROG_IDS) {
        for (const size of [t.size[0], t.size[2], t.size[1]]) {
          const sc = settle({ type: t.id, tenure, prog, size, units: 1e6, floors: Math.min(t.floorsStart || t.floors[1], zFloors(P)), ov, park: carryPark(sc0.park, t.id) }, ctx);
          if (progNo(PROGRAMS.find((g) => g.id === prog), sc, ctx)) continue;   // eligibility after sizing
          const m = model(sc, ctx, assumptions(sc, ctx));
          out.push({ id: t.id, name: t.name, tenure, prog, size: sc.size, units: sc.units, floors: sc.floors, margin: m.margin, cond: cond(sc), short: m.pk.short, scenario: sc });
        }
      }
    }
    // Options we can price first, then the unpriced ones; any that can't park what the reader asked for come last.
    out.sort((x, y) => (!!x.short - !!y.short) || (!!x.cond - !!y.cond) || y.margin - x.margin);
    const seen = new Set();
    return out.filter((o) => { const k = o.id + o.tenure + o.cond; return !seen.has(k) && seen.add(k); });
  }

  // When the parking asked for doesn't fit: ways to get there, each a scenario, saying whether it relaxes the reader's choice.
  // The plan as set is never changed.
  function parkFixes(sc0, ctx) {
    const k0 = parking(sc0, ctx), out = [], t = typeOf(ctx, sc0.type);
    if (!k0.short) return out;
    const add = (kind, sc, relaxes) => { const m = evaluate(sc, ctx); if (!m.pk.short) out.push({ kind, scenario: sc, relaxes, units: sc.units, floors: sc.floors, spaces: m.pk.have, park: m.park, margin: m.margin }); };
    for (let u = sc0.units - 1; u >= t.units[0]; u--) {   // fewer homes: a smaller building leaves more room
      const sc = settle(Object.assign(copy(sc0), { units: u }), ctx);
      if (sc.units === u && !parking(sc, ctx).short) { add("fewer", sc, false); break; }
    }
    for (let f = sc0.floors + 1; f <= bounds(sc0, ctx).floors[1]; f++) {   // a taller building on a smaller footprint leaves more land
      const sc = settle(Object.assign(copy(sc0), { floors: f }), ctx);
      if (sc.units === sc0.units && !parking(sc, ctx).short) { add("taller", sc, false); break; }
    }
    for (const w of isTown(sc0) ? [] : ["tuck", "podium"]) {   // spaces in the building, adding a floor if it needs one
      if (k0.where === w) continue;
      for (let f = sc0.floors; f <= bounds(sc0, ctx).floors[1]; f++) {
        const sc = settle(Object.assign(copy(sc0), { floors: f, park: Object.assign({}, sc0.park, { where: w }) }), ctx), k = parking(sc, ctx);
        if (sc.units === sc0.units && !k.short) { if (k.inN) add(w, sc, false); break; }   // none inside: the same as "taller"
      }
    }
    if (!isTown(sc0) && k0.where !== "under") {
      const sc = Object.assign(copy(sc0), { park: Object.assign({}, sc0.park, { where: "under" }) });
      if (!parking(sc, ctx).short) add("under", sc, false);
    }
    if (isTown(sc0)) { if (sc0.park.where === "garage2") add("lower", Object.assign(copy(sc0), { park: { where: "garage1" } }), true); add("lower", Object.assign(copy(sc0), { park: { where: "pad" } }), true); }
    else if (sc0.park.per != null) {   // the most spaces per home that fit: relaxes the reader's ratio
      const per = [1.5, 1, 0.75, 0.5, 0.25].find((r) => r < sc0.park.per && !parking(Object.assign(copy(sc0), { park: Object.assign({}, sc0.park, { per: r }) }), ctx).short);
      if (per != null) add("lower", Object.assign(copy(sc0), { park: Object.assign({}, sc0.park, { per }) }), true);
    } else add("lower", Object.assign(copy(sc0), { park: Object.assign({}, sc0.park, { count: k0.fit }) }), true);
    return out;
  }

  // The four layouts (issue 329) for the same homes and spaces, each as it would be built: a tuck-under row or a podium
  // adds a floor when the one it has can't hold them. Returns one row per layout: { where, scenario, floors, want,
  // have, short, park, each, months (added to construction), margin }.
  function parkLayouts(sc0, ctx) {
    if (isTown(sc0) || !parkSet(sc0)) return [];
    const base = evaluate(Object.assign(copy(sc0), { park: { per: null, count: null, where: "surface" } }), ctx);
    return LAYOUTS.map((where) => {
      let sc = settle(Object.assign(copy(sc0), { park: Object.assign({}, sc0.park, { where }) }), ctx), k = parking(sc, ctx);
      if (k.short && (where === "tuck" || where === "podium")) {
        for (let f = sc0.floors + 1; f <= bounds(sc0, ctx).floors[1]; f++) {
          const s2 = settle(Object.assign(copy(sc), { floors: f }), ctx), k2 = parking(s2, ctx);
          if (s2.units === sc0.units && s2.floors === f && !k2.short) { sc = s2; k = k2; break; }
        }
      }
      const m = evaluate(sc, ctx);
      return { where, scenario: sc, floors: sc.floors, want: k.want, have: k.have, short: k.short, park: m.park, each: k.have ? m.park / k.have : 0, months: m.C - base.C, margin: m.margin, pk: k };
    });
  }

  // The most the operating costs could be (all lines scaled together) and still meet a target: { scale, total },
  // or null when even no operating costs fall short. Each trial reruns the whole model.
  function maxRunCosts(sc, ctx, goal) {
    const a = assumptions(sc, ctx), at = (k) => model(sc, ctx, Object.assign({}, a, { opScale: k }));
    if (a.opMgmt == null || sc.tenure !== "rent" || !(at(0).margin >= goal)) return null;
    let lo = 0, hi = 4;
    if (at(hi).margin >= goal) return { scale: hi, total: at(hi).ops.total };
    for (let i = 0; i < 40; i++) { const mid = (lo + hi) / 2; if (at(mid).margin >= goal) lo = mid; else hi = mid; }
    return { scale: lo, total: at(lo).ops.total };
  }
  // The average rent at which the permanent loan pays off the whole construction loan; null if 4x isn't enough.
  function refiRent(sc, ctx) {
    const a = assumptions(sc, ctx), gap = (r) => { const m = model(sc, ctx, Object.assign({}, a, { rentHome: r })); return m.refi ? m.refi.gap : 0; };
    if (sc.tenure !== "rent" || a.permDscr == null || gap(a.rentHome) <= 0) return null;
    let lo = a.rentHome, hi = a.rentHome * 4;
    if (gap(hi) > 0) return null;
    for (let i = 0; i < 40; i++) { const mid = (lo + hi) / 2; if (gap(mid) > 0) lo = mid; else hi = mid; }
    return Math.ceil(hi / 5) * 5;
  }

  // ---- who could buy (issue 336, step 3) ------------------------------------------------------
  // One date window. Each product widens independently and only when the inner sample is sparse.
  const saleProduct = sc => saleKey(sc) === "value" ? "house" : "condo";
  const quant = (xs, q) => { const a = xs.slice().sort((x, y) => x - y), i = (a.length - 1) * q, lo = Math.floor(i); return a[lo] + (a[Math.min(lo + 1, a.length - 1)] - a[lo]) * (i - lo); };
  function nearby(ctx, miles) {
    const S = ctx.snap.sales, ll = ctx.site && ctx.site.ll, B = ctx.snap.D.buyers || {};
    if (!S || !ll) return null;
    const r = miles ?? B.radiusMi ?? 0.5, min = B.minSales ?? 5, kx = 69.05 * Math.cos(ll[1] * Math.PI / 180);
    const house = [], small = [], condo = [];
    // Legacy callers read new.n. Count flags at the original radius only, never pool prices.
    const permits = { n: 0, miles: r, match: S.parcelPermit ? "parcel" : "unverified" };
    for (const [x, y, price, kind, day, flag] of S.rows) {
      const group = kind === "h" ? house : kind === "s" ? small : kind === "c" ? condo : null;
      if (!group || !day || day < S.from || day > S.to || !(price > 0)) continue;
      const distance = Math.hypot((x - ll[0]) * kx, (y - ll[1]) * 69.05);
      if (distance <= r && flag) permits.n++;
      if (distance <= 2 * r) group.push([distance, price]);
    }
    function summary(group) {
      const inner = group.filter(([d]) => d <= r), wider = inner.length < min;
      const prices = (wider ? group : inner).map(([, price]) => price);
      const result = { n: prices.length, miles: wider ? 2 * r : r, innerN: inner.length };
      const q = f => Math.round(quant(prices, f) / 1000) * 1000;
      return ctx.snap.prov.sales.stale || prices.length < min ? result : { ...result, lo: q(.25), med: q(.5), hi: q(.75) };
    }
    return { miles: r, from: S.from, to: S.to, audit: S.audit, new: permits,
      house: summary(house), small: summary(small), condo: summary(condo) };
  }
  // The sale price a home must fetch for the design to meet a profit target; null if 4x today's doesn't.
  function priceNeeded(sc, ctx, goal) {
    const a = assumptions(sc, ctx), at = (p) => model(sc, ctx, Object.assign({}, a, { saleHome: p })).margin;
    let lo = 0, hi = Math.max(50000, a.saleHome) * 4;
    if (at(hi) < goal) return null;
    for (let i = 0; i < 40; i++) { const mid = (lo + hi) / 2; if (at(mid) < goal) lo = mid; else hi = mid; }
    return Math.ceil(hi / 1000) * 1000;
  }
  function buyerRate(ctx) {
    const M = ctx.snap.mortgage, B = ctx.snap.D.buyers || {}, R = ctx.snap.D.rates;
    if (B.rate > 0) return { rate: B.rate, week: null, live: false, mine: true };   // the reader's own (issue 396, PR 7)
    return M ? { rate: M.rate, week: M.week, live: true } : { rate: Math.round((R.t10 + (B.rateSpread ?? 0.017)) * 1e4) / 1e4, week: R.asOf, live: false };
  }
  const homeDues = (sc, ctx) => (sc.tenure === "sell" && saleProduct(sc) === "condo" ? (ctx.snap.D.buyers || {}).condoDues || 0 : 0);
  // A buyer's month at a price: 30-year loan, property tax, insurance, mortgage insurance under 20% down, dues;
  // the income that takes at the housing share, and the cash at closing. A budget comparison, not loan approval.
  function buyerCost(price, ctx, o) {
    const B = ctx.snap.D.buyers || {}, d = (o && o.down) ?? B.down ?? 0.1, rr = buyerRate(ctx), r = rr.rate / 12, n = 360;
    const loan = price * (1 - d), pi = r > 0 ? loan * r / (1 - Math.pow(1 + r, -n)) : loan / n;
    const tax = price * ((o && o.tax) ?? ctx.snap.D.defaults.tax) / 12, ins = B.insurance || 0, pmi = d < 0.2 ? loan * (B.pmi || 0) / 12 : 0, dues = (o && o.dues) || 0;
    const month = pi + tax + ins + pmi + dues;
    return { price, down: d, rate: rr.rate, rateLive: rr.live, week: rr.week, loan, pi, tax, ins, pmi, dues, month, income: month * 12 / (B.share || 0.3), cash: price * (d + (B.closing || 0)) };
  }
  // The city's households earning at least this much (ACS B19001), spread evenly within each bracket and over
  // $200,000 to $400,000 in the open top one. null without the file.
  function households(income, ctx) {
    const I = ctx.snap.income;
    if (!I) return null;
    let n = 0;
    for (const [lo, hi0, c] of I.brackets) {
      const hi = hi0 ?? lo * 2;
      n += income <= lo ? c : income < hi ? c * (hi - income) / (hi - lo) : 0;
    }
    return { count: n, total: I.households, share: n / I.households, year: I.year };
  }
  // For one design: what it must sell (or rent) for to meet the target, the nearby evidence, and who could pay it.
  function buyers(sc, ctx, o) {
    ctx = tuneCtx(sc, ctx);
    const a = assumptions(sc, ctx), goal = (o && o.goal) ?? a.margin, B = ctx.snap.D.buyers || {}, near = nearby(ctx);
    if (sc.tenure === "rent") {
      // Three numbers, never mixed: the market benchmark (evidence only), the reader's assumption (if theirs differs),
      // and the rent required. The premium the market would have to pay is need vs. the benchmark.
      const need = rentNeeded(sc, ctx, goal), bm = rentBenchmark(sc, ctx), base = bm ? bm.rent : null;
      const mine = sc.ov && (sc.ov.rentHome != null || (sc.ov.rentBy && Object.keys(sc.ov.rentBy).length)) ? a.rentHome : null;
      const income = need ? need * 12 / (B.share || 0.3) : null;
      return { tenure: "rent", need, evidence: base, evidenceKind: bm ? bm.kind : null, far: bm ? bm.far : [], gap: need && base ? need / base - 1 : null,
        mine, mineGap: need && mine ? need / mine - 1 : null, income, who: income ? households(income, ctx) : null };
    }
    const need = priceNeeded(sc, ctx, goal), kind = saleProduct(sc), ev = near && near[kind];
    const med = ev?.med ?? null, dues = homeDues(sc, ctx);
    const cost = need ? buyerCost(need, ctx, { down: o && o.down, dues }) : null;
    const base = med ? buyerCost(med, ctx, { down: o && o.down, dues: kind === "condo" ? dues : 0 }) : null;
    const unquoted = kind === "condo" && sc.ov?.quote == null;
    return { tenure: "sell", need, near, proxy: kind === "house", unquoted,
      ceiling: unquoted && !o?.skipCeiling ? quoteCeiling(sc, ctx, goal) : null, evidenceKind: kind, evidence: med, gap: need && med ? need / med - 1 : null, cost, income: cost ? cost.income : null,
      who: cost ? households(cost.income, ctx) : null, base, baseWho: base ? households(base.income, ctx) : null,
      above: need && med && ev.hi ? need > ev.hi : null, share: med ? sc.units / ev.n : null };
  }

  // Cars nearby (issue 336, step 2): homes by vehicles available in the lot's Census tract (ACS B25044, via layers.py),
  // renters for a rental, owners for a sale. For this building's homes: the expected cars and a 90% range that adds
  // how much a small group of households varies to the survey's own margin on the tract's average.
  function cars(sc, ctx) {
    const T = ctx.site && ctx.site.tract, key = sc.tenure === "sell" ? "carsOwn" : "carsRent";
    const n = T && T[key], moe = (T && T[key + "Moe"]) || [];
    if (!Array.isArray(n) || n.length !== 6) return null;
    const homes = n.reduce((s, v) => s + v, 0);
    if (homes < 1) return null;
    const mean = n.reduce((s, v, k) => s + k * v, 0) / homes;
    const varHome = n.reduce((s, v, k) => s + v * (k - mean) ** 2, 0) / homes;
    const se = moe.map((m) => (m || 0) / 1.645);   // the published margins are 90%
    const seX = Math.sqrt(se.reduce((s, v, k) => s + (k * v) ** 2, 0)), seN = Math.sqrt(se.reduce((s, v) => s + v * v, 0));
    const inner = seX ** 2 - mean ** 2 * seN ** 2;   // the Census Bureau's ratio formula; the sum form when this goes negative
    const seMean = Math.sqrt(inner > 0 ? inner : seX ** 2 + mean ** 2 * seN ** 2) / homes;
    const u = Math.max(0, sc.units || 0), sd = Math.sqrt(u * varHome + (u * seMean) ** 2), exp = u * mean;
    return { tenure: sc.tenure === "sell" ? "own" : "rent", tract: T.name, geoid: T.geoid, homes, perHome: mean,
      share: n.map((v) => v / homes), units: u, cars: exp, lo: Math.max(0, Math.floor(exp - 1.645 * sd)), hi: Math.ceil(exp + 1.645 * sd) };
  }
  // The same building at each spaces-per-home step (where cars go as the reader set it): spaces wanted and fitted, cost, profit.
  function parkSteps(sc, ctx, steps) {
    if (isTown(sc)) return [];
    const where = (sc.park && sc.park.where) || "surface";
    return (steps || [0, 0.5, 0.75, 1, 1.5]).map((per) => {
      const s = Object.assign(copy(sc), { park: { per, count: null, where } }), m = evaluate(s, ctx);
      return { per, want: m.pk.want, have: m.pk.have, fit: m.pk.fit, short: m.pk.short, park: m.park, margin: m.margin };
    });
  }

  // What parking must earn to pay for itself: the monthly fee (rentals) or the price added to each home (sales)
  // at which profit matches the same plan with no parking. null when there are no spaces or no answer under the cap.
  function parkBreakEven(sc, ctx) {
    const m = evaluate(sc, ctx);
    if (!m.pk.have) return null;
    const none = Object.assign(copy(sc), { park: isTown(sc) ? { where: "none" } : { per: null, count: null, where: sc.park.where } });
    const goal = model(none, ctx, assumptions(none, ctx)).profit, key = m.rent ? "parkFee" : "parkSale";
    const at = (v) => model(sc, ctx, Object.assign(assumptions(sc, ctx), { [key]: v })).profit;
    let lo = 0, hi = m.rent ? 2000 : 500000;
    if (at(lo) >= goal) return { key, value: 0, noParking: model(none, ctx, assumptions(none, ctx)).margin };
    if (at(hi) < goal) return null;
    for (let i = 0; i < 50 && hi - lo > 0.01; i++) { const mid = (lo + hi) / 2; if (at(mid) >= goal) hi = mid; else lo = mid; }
    return { key, value: hi, noParking: model(none, ctx, assumptions(none, ctx)).margin };
  }

  // The most a project could pay for a cost nobody has quoted (condo warranty or liability insurance) and still make
  // its target: the whole model rerun at each trial. 0 when it misses the target already.
  function quoteCeiling(sc, ctx, targetMargin) {
    const a0 = assumptions(sc, ctx), goal = targetMargin ?? a0.margin, at = (q) => model(sc, ctx, Object.assign({}, a0, { quote: q })).margin;
    if (!(at(0) >= goal)) return 0;
    let lo = 0, hi = 1e5;
    for (let i = 0; i < 40 && at(hi) >= goal; i++) hi *= 2;
    for (let i = 0; i < 60 && hi - lo > 1; i++) { const mid = (lo + hi) / 2; if (at(mid) >= goal) lo = mid; else hi = mid; }
    return lo;
  }

  // Rent or sell (issue 320, step D): the same building, both ways. The rental keeps the reader's program if it's a
  // rental one; condos sell at market. Each side is the full evaluation, so its numbers match the card's own.
  function compare(sc, ctx) {
    const side = (tenure, prog) => settle(Object.assign({}, sc, { tenure, prog, park: Object.assign({}, sc.park) }), ctx);
    const r0 = side("rent", sc.tenure === "rent" ? sc.prog : "market");
    const rent = progNo(PROGRAMS.find((g) => g.id === r0.prog), r0, ctx) ? side("rent", "market") : r0, sell = side("sell", "market");
    const ms = evaluate(sell, ctx);
    return { rent: evaluate(rent, ctx), sell: ms, rentSc: rent, sellSc: sell, ceiling: ms.wa && ms.wa.warranty != null ? quoteCeiling(sell, ctx) : null };
  }

  // ---- Step E: stress cases, what flips the answer, and a wider search -------------------------------
  // "Badly" and "well": the same tests for every design (data/proforma.json "stress"). Tests, not odds.
  function stressOv(sc, ctx, dir) {
    ctx = tuneCtx(sc, ctx);
    const K = ctx.snap.D.stress || { cost: 0.1, price: 0.05, months: 3 }, a = assumptions(sc, ctx), s = dir === "bad" ? 1 : -1;
    const price = 1 - s * K.price;
    const ov = Object.assign({}, sc.ov, { cost: a.cost * (1 + s * K.cost), rentHome: a.rentHome * price, saleHome: a.saleHome * price,
      build: Math.max(1, a.build + s * K.months), lease: Math.max(1, a.lease + s * K.months) });
    if (comparing(sc) && sc.tenure === "rent") {
      if (sc.ov.rentHome != null) ov.rentHome = sc.ov.rentHome;
      else if (sc.ov.rentBy) {
        const stressed = groups(sc, ctx).map(g => g.src === "mine" ? g : { ...g, rent: g.rent * price });
        const mix = mixRent(stressed, "rent", true);
        if (mix) {
          ov.rentHome = mix.rentHome;
          ov.vac = sc.ov.vac ?? mix.vac;
        }
      }
    }
    return ov;
  }
  const atOv = (sc, ov) => Object.assign({}, sc, { ov });
  function stress(sc, ctx) {
    ctx = tuneCtx(sc, ctx);
    return { bad: model(sc, ctx, assumptions(atOv(sc, stressOv(sc, ctx, "bad")), ctx)), good: model(sc, ctx, assumptions(atOv(sc, stressOv(sc, ctx, "good")), ctx)) };
  }
  // One word for the answer (Anthony, Dec 13: it mustn't always be "depends"):
  //  meets: clears the target as expected, and still makes money if things go badly;
  //  below: misses the target by more than a few points as expected (stress.near, 5 points);
  //  depends: in between; needs: an option we can't price yet; short: its parking doesn't fit.
  function verdict(sc, ctx, m, s) {
    ctx = tuneCtx(sc, ctx);
    const goal = m.a.margin, near = (ctx.snap.D.stress || {}).near ?? 0.05;
    if (m.pk && m.pk.short) return "short";
    if (cond(sc)) return "needs";
    if (m.margin >= goal && s.bad.profit >= 0) return "meets";
    if (m.margin < goal - near) return "below";
    return "depends";
  }
  // How far one number can move before the answer flips: building cost up (or down) and rent or sale price down (or up),
  // as a share of today's figure, solved on the whole model. null when no change within ±60% flips it.
  function flip(sc, ctx) {
    const a = assumptions(sc, ctx), goal = a.margin, rent = sc.tenure === "rent", base = model(sc, ctx, a).margin >= goal;
    const solve = (key) => {
      const at = (f) => model(sc, ctx, Object.assign({}, a, { [key]: a[key] * (1 + f) })).margin >= goal;
      const dir = (key === "cost") === base ? 1 : -1;   // costs up or prices down to fail; the reverse to pass
      let lo = 0, hi = 0.6 * dir;
      if (at(hi) === base) return null;
      for (let i = 0; i < 50; i++) { const mid = (lo + hi) / 2; if (at(mid) === base) lo = mid; else hi = mid; }
      return hi;
    };
    const rate = model(sc, ctx, Object.assign({}, a, { rate: a.rate + 0.01, perm: (a.perm || 0) + 0.01 })).margin;
    return { meets: base, cost: solve("cost"), price: solve(rent ? "rentHome" : "saleHome"), rate };
  }
  // Make it pencil (issue 396, PR 5): the one value of a number that meets the target, every other number held.
  // { from, v, ok }: v is the value that just meets it (ok), or the far end of the range when even that misses (ok false;
  // margin says where it lands). Prices and rents can rise to five times today's; costs, rates and land can fall to zero.
  const UPKEYS = ["rentHome", "saleHome"];
  function solveFor(sc, ctx, key, goal) {
    const a = assumptions(sc, ctx), g = goal == null ? a.margin : goal, from = a[key], up = UPKEYS.includes(key);
    const at = (v) => model(sc, ctx, Object.assign({}, a, { [key]: v })).margin;
    if (!Number.isFinite(from)) return null;
    if (at(from) >= g) return { from, v: from, ok: true, already: true };
    let lo = from, hi = up ? Math.max(from, 1) * 5 : 0;   // lo misses; hi is the far end
    if (at(hi) < g) return { from, v: hi, ok: false, margin: at(hi) };
    for (let i = 0; i < 50; i++) { const mid = (lo + hi) / 2; if (at(mid) >= g) hi = mid; else lo = mid; }
    return { from, v: hi, ok: true };
  }
  // Five separate assessments (issue 336, step 7): physical fit, financial return, market support, financing under the
  // selected terms, and resilience. Each is { s: "pass" | "condition" | "fail", why, ...numbers }; never blended into
  // one score. Evidence confidence sits beside them ("evidence"), not inside. Thresholds: data/proforma.json "assess".
  const LEVEL = { pass: 2, condition: 1, fail: 0 };
  function assess(sc, ctx, m, s) {
    ctx = tuneCtx(sc, ctx);
    m = m || evaluate(sc, ctx); s = s || stress(sc, ctx);
    const K = ctx.snap.D.assess || {}, goal = m.a.margin, near = (ctx.snap.D.stress || {}).near ?? 0.05;
    const band = K.marketBand ?? 0.1, far = K.marketFar ?? 0.3, gapMost = K.gapShare ?? 0.1, depth = K.depthShare ?? 0.25;
    const out = {}, no = why(typeOf(ctx, sc.type), ctx.site.P), c = cond(sc);
    out.fit = no ? { s: "fail", why: no }
      : m.pk && m.pk.short ? { s: "fail", why: "parking doesn't fit", short: m.pk.short }
      : c ? { s: "condition", why: c === "condo" ? "condo warranty and liability insurance need a quote" : "needs a public program's award" }
      : { s: "pass", why: "fits the lot under today's zoning" };
    out.return = { s: m.margin >= goal ? "pass" : m.margin >= goal - near ? "condition" : "fail", margin: m.margin, goal,
      why: m.margin >= goal ? "meets the profit target" : m.margin >= goal - near ? "within a few points of the target" : "misses the profit target" };
    const b = buyers(sc, ctx, { goal, skipCeiling: true }), weak = sc.tenure === "rent" ? b.evidenceKind !== "uw" : b.proxy;
    if (b.need == null) out.market = { s: "fail", why: "no price within reach meets the target" };
    else if (b.evidence == null) out.market = { s: "condition", why: "no market evidence nearby", need: b.need };
    else {
      const thin = sc.tenure === "sell" && b.share != null && b.share > depth;
      const lvl = b.gap <= band ? (weak || thin ? "condition" : "pass") : b.gap <= far ? "condition" : "fail";
      out.market = { s: lvl, need: b.need, evidence: b.evidence, gap: b.gap, kind: b.evidenceKind,
        why: b.gap <= band ? (thin ? "the price is in range, but the building is large for nearby sales" : weak ? "in range of an estimated benchmark" : "in range of what nearby homes fetch")
          : b.gap <= far ? "needs a premium over nearby homes" : "needs far more than nearby homes fetch" };
    }
    const gap = m.rent ? (m.refi ? m.refi.gap : 0) : m.short || 0, share = m.tdc > 0 ? gap / m.tdc : 0;
    out.financing = { s: gap <= 0 ? "pass" : share <= gapMost ? "condition" : "fail", gap, share,
      why: gap <= 0 ? (m.rent ? "the permanent loan pays off construction" : "sales pay off the construction loan") : m.rent ? "investors add cash at payoff" : "sales fall short of the loan" };
    out.resilience = { s: s.bad.profit >= 0 ? "pass" : s.bad.margin >= -near ? "condition" : "fail", bad: s.bad.margin,
      why: s.bad.profit >= 0 ? "still makes money if things go badly" : s.bad.margin >= -near ? "about breaks even if things go badly" : "loses money if things go badly" };
    const ev = sc.tenure === "rent" ? b.evidenceKind : b.evidence != null ? "sales" : null;
    return Object.assign(out, { evidence: ev });
  }
  // Scores a candidate once (by its whole scenario) into `out`, after the program and lock checks. Shared by the quick
  // search and Explore more designs, so a design scores the same in both.
  function scorer(ctx, locks, out, seen = new Set()) {
    const push = (sc, t) => {
      const key = scKey(sc);
      if (seen.has(key)) return null;
      seen.add(key);
      if (progNo(PROGRAMS.find((g) => g.id === sc.prog), sc, ctx)) return null;   // eligibility after sizing
      if (locks.units && sc.units !== locks.units) return null;
      if ((locks.size && sc.size !== locks.size) || (locks.floors && sc.floors !== locks.floors) || (locks.prog && sc.prog !== locks.prog)) return null;
      const m = model(sc, ctx, assumptions(sc, ctx));
      const o = { id: t.id, name: t.name, tenure: sc.tenure, prog: sc.prog, size: sc.size, units: sc.units, floors: sc.floors, margin: m.margin, profit: m.profit, tdc: m.tdc, worth: m.worth,
        cond: cond(sc), short: m.pk.short, spaces: m.pk.have, where: m.pk.where, ground: sc.ground || null, plat: sc.plat || null, mix: sc.mix || null, scenario: sc };
      out.push(o);
      return o;
    };
    return push;
  }
  const PARK_TRY = [0.5, 1], PARK_TOP = 8;   // spaces a home the search tries when the reader set none, on its best designs (issue 381)
  const scKey = (sc) => JSON.stringify([sc.type, sc.tenure, sc.prog, sc.size, sc.floors, sc.units, sc.park, sc.ground || "", sc.plat || "", sc.mix || ""]);
  // Every design worth trying on this lot, scored with the reader's numbers. locks: { units, park, tenure, type, prog,
  // size, floors, keep }: a locked choice holds for every candidate; keep names numbers that follow the building but
  // stay put on every type (issue 396, PR 5: the reader locked them). Returns all scored candidates, best first; the card picks from them.
  function search(sc0, ctx, locks = {}) {
    const P = ctx.site.P, out = [], push = scorer(ctx, locks, out);
    for (const t of ctx.snap.D.types) {
      if (why(t, P) || (locks.type && t.id !== locks.type)) continue;
      const ov = Object.assign({}, sc0.ov);
      if (t.id !== sc0.type) FOLLOW.forEach((k) => { if (!(locks.keep || []).includes(k)) delete ov[k]; });
      const top = Math.min(t.floors[1], zFloors(P));
      let floors = [];
      for (let f = t.floors[0]; f <= top; f++) floors.push(f);
      if (floors.length > 6) floors = [...new Set([t.floors[0], t.floorsStart || t.floors[0], Math.round((t.floors[0] + top) / 2), top].filter((f) => f <= top))];
      if (locks.floors) floors = locks.floors >= t.floors[0] && locks.floors <= top ? [locks.floors] : [];
      const parks = !locks.park && parkSet(sc0) && t.id !== "town" ? LAYOUTS.map((w) => Object.assign(carryPark(sc0.park, t.id), { where: w }))
        : !locks.park && t.id === "town" ? ["none", "pad", "garage1"].map((w) => ({ where: w })) : [carryPark(sc0.park, t.id)];
      for (const tenure of locks.tenure ? [locks.tenure] : ["rent", "sell"]) for (const prog of locks.prog ? [locks.prog] : PROG_IDS) {
        if (tenure === "sell" && prog !== "market") continue;
        for (const size of locks.size ? [locks.size] : [t.size[0], t.size[2], t.size[1]]) for (const f of floors) for (const park of parks) {
          const sc = settle({ type: t.id, tenure, prog, size, units: locks.units || 1e6, floors: f, ov, park, ...(locks.ground ? { ground: locks.ground } : {}) }, ctx);
          if (sc.floors !== f) continue;
          push(sc, t);
          if (tenure === "rent" && size === t.size[0] && t.id !== "town" && renterBeds(ctx)) {   // homes mixed like the tract's renter homes (issue 329, 5b)
            const S = bedSizes(ctx.snap.D), R = renterBeds(ctx).shares, avg = Math.round(R.reduce((x, r, i) => x + r * S[i], 0) / 10) * 10;
            const l = settle({ type: t.id, tenure, prog, size: avg, units: locks.units || 1e6, floors: f, ov, park, ...(locks.ground ? { ground: locks.ground } : {}) }, ctx);
            if (l.floors === f && l.units > 0) push(Object.assign(l, { mix: localMix(ctx, l.units) }), t);
          }
          if (!locks.ground && retailOk(sc, ctx)) { const r = settle(Object.assign({}, sc, { ground: sc.ground === "retail" ? "homes" : "retail", units: locks.units || 1e6 }), ctx); if (r.floors === f) push(r, t); }
          if (t.id === "town" && tenure === "sell" && ctx.snap.D.plat) push(settle(Object.assign({}, sc, { plat: sc.plat === "condo" ? "lots" : "condo" }), ctx), t);
          if (tenure === "sell" && t.id !== "town" && sc.units > ctx.snap.D.condo?.maxUnits && f <= 4)   // the condo warranty line
            push(settle(Object.assign({}, sc, { units: ctx.snap.D.condo.maxUnits }), ctx), t);
          const k = parking(sc, ctx);
          if (k.short && !locks.units) {   // the most homes whose parking fits
            for (let u = sc.units - 1; u >= t.units[0]; u--) { const s2 = settle(Object.assign({}, sc, { units: u }), ctx); if (!parking(s2, ctx).short) { push(s2, t); break; } }
          }
        }
      }
    }
    // With no parking set (issue 381): the best designs again with half a space and a space a home, on the surface, or in
    // a garage in the building where the surface can't hold them. Only the best few, to keep the search quick.
    if (!locks.park && !parkSet(sc0)) {
      const byMargin = out.filter((o) => !o.short && !o.cond && o.id !== "town").sort((x, y) => y.margin - x.margin), done = new Set();
      // Townhomes: a driveway pad or a one-car garage in each home (PR B: the fit counts the cars owners keep).
      for (const o of out.filter((x) => !x.short && !x.cond && x.id === "town").sort((x, y) => y.margin - x.margin).slice(0, 2)) {
        for (const where of ["pad", "garage1"]) {
          const sc = settle(Object.assign({}, o.scenario, { park: { per: null, count: null, where }, units: locks.units || 1e6 }), ctx);
          if (sc.floors === o.floors && sc.units > 0) push(sc, typeOf(ctx, o.id));
        }
      }
      for (const o of byMargin) {
        if (done.size >= PARK_TOP) break;
        const k = JSON.stringify([o.id, o.tenure, o.size, o.floors, o.mix]);
        if (done.has(k)) continue;
        done.add(k);
        const t = typeOf(ctx, o.id);
        for (const per of PARK_TRY) for (const where of ["surface", "tuck", "podium"]) {
          const sc = settle(Object.assign({}, o.scenario, { park: { per, count: null, where }, units: locks.units || 1e6, ...(o.mix ? { mix: null } : {}) }), ctx);
          if (sc.floors !== o.floors) continue;
          if (o.mix) sc.mix = localMix(ctx, sc.units);
          const got = push(sc, t);
          if (got && !got.short) break;   // the cheaper layout holds them: no need to try a dearer one
          if (got && got.short && !locks.units) {   // the most homes whose parking fits
            for (let u = sc.units - 1; u >= t.units[0]; u--) { const s2 = settle(Object.assign({}, sc, { units: u }), ctx); if (!parking(s2, ctx).short) { if (o.mix) s2.mix = localMix(ctx, u); push(s2, t); break; } }
          }
        }
      }
    }
    out.sort((x, y) => (!!x.short - !!y.short) || (!!x.cond - !!y.cond) || y.margin - x.margin);
    return out;
  }
  // The card's answer from a search: the best we can price; a runner-up (the same kind of building, done another way);
  // something different (another type or tenure); and the best option we can't price yet, if it looks better.
  // With ctx, the pick is demand-aware (issue 381): designs that clearly miss local demand (demand().miss) are passed
  // over for the best that fits, and the best set aside comes back as `aside`. The card, the map and the backtest all
  // open on this one answer.
  function pick(list, ctx) {
    const seen = new Map(), fits = (o) => { if (!ctx) return true; if (!seen.has(o)) seen.set(o, demand(o.scenario, ctx)); return !seen.get(o).miss; };
    const ok = list.filter((o) => !o.short && !o.cond), best = ok.find(fits) || ok[0] || list[0];
    if (!best) return null;
    const same = (o) => o.id === best.id && o.tenure === best.tenure, good = (o) => o !== best && fits(o);
    const aside = ctx ? ok.find((o) => o.margin > best.margin && !fits(o)) || null : null;
    return {
      best,
      runner: ok.find((o) => good(o) && same(o) && (o.size !== best.size || o.floors !== best.floors || o.where !== best.where || o.prog !== best.prog || o.spaces !== best.spaces)) || null,
      other: ok.find((o) => good(o) && !same(o)) || null,
      cond: list.find((o) => o.cond && !o.short && o.margin > best.margin) || null,
      aside: aside && Object.assign({}, aside, { demand: seen.get(aside) }),
      tested: list.length,
    };
  }


  // ---- Explore more designs (issue 329, step 4): a wider search, run off the main thread (proforma/explore.js) ----
  // Starts from every quick-search result, so it never loses one, then for each building type the lot allows:
  //  1. layouts: every allowed floor count, home sizes in 50 sq. ft. steps (with the ends and the usual size), and
  //     home counts below capacity: every count when there are 30 or fewer, otherwise 60, 75, 85 and 95% of capacity
  //     and both sides of each threshold in the rules (MFTE and Parking 2 People need 4, tax credits about 20, the
  //     condo line), to rent and to sell, with the reader's parking;
  //  2. the best layouts of each type again with every program and parking choice (none, then 0.5 to 2 a home on the
  //     surface, in a garage or podium, or underground; townhome driveways and garages), retail or homes below, and
  //     a townhome plat as lots or condos;
  //  3. the best few refined: sizes 10 to 50 sq. ft. either side and a home or two either side.
  // Work is capped by a fixed number of candidates per type, thinned evenly and never by the clock, so a lot always
  // gives the same answer. Locks hold for every candidate. Counts: layouts are physical buildings (type, floors, homes,
  // size, mix, parking as built, ground floor, plat), each counted once; priced versions add tenure and program;
  // eligible ones can be priced and park what they ask for; hits are layouts with an eligible version at the target.
  const EXPLORE = { layouts: 900, variants: 12, refine: 4 };
  const PARK_PER = [0.5, 1, 1.5, 2], PARK_WHERE = LAYOUTS;
  function thin(xs, n, keep) {   // n values spread evenly over xs, always keeping `keep`
    if (xs.length <= n) return xs;
    const out = new Set(keep.filter((x) => xs.includes(x)));
    for (let i = 0; out.size < n && i < n; i++) out.add(xs[Math.round(i * (xs.length - 1) / Math.max(1, n - 1))]);
    return [...out].sort((a, b) => a - b);
  }
  const physKey = (o) => JSON.stringify([o.id, o.floors, o.units, o.size, o.mix || null, o.spaces, o.where, o.ground || null, o.plat || null]);
  function explore(sc0, ctx, locks = {}, opts = {}) {
    const B = Object.assign({}, EXPLORE, opts.budget || {}), P = ctx.site.P, out = [], seen = new Set(), push = scorer(ctx, locks, out, seen), tick = opts.progress || (() => {});
    const quick = opts.quick || search(sc0, ctx, locks);
    for (const o of quick) if (!seen.has(scKey(o.scenario))) { seen.add(scKey(o.scenario)); out.push(o); }
    const goal = target(sc0, ctx), D = ctx.snap.D, marks = [4, 20, D.condo && D.condo.maxUnits].filter(Boolean);
    const types = D.types.filter((t) => !why(t, P) && !(locks.type && t.id !== locks.type));
    const rank = (xs) => xs.filter((o) => !o.short && !o.cond).sort((x, y) => y.margin - x.margin);
    types.forEach((t, ti) => {
      const ov = Object.assign({}, sc0.ov);
      if (t.id !== sc0.type) FOLLOW.forEach((k) => { if (!(locks.keep || []).includes(k)) delete ov[k]; });
      const park0 = carryPark(sc0.park, t.id), extra = locks.ground ? { ground: locks.ground } : {};
      const b0 = bounds({ type: t.id, floors: t.floors[0], size: t.size[0], units: 1, ov, park: park0 }, ctx);
      let floors = [], sizes = [];
      for (let f = b0.floors[0]; f <= b0.floors[1]; f++) floors.push(f);
      for (let z = Math.ceil(b0.size[0] / 50) * 50; z <= b0.size[1]; z += 50) sizes.push(z);
      for (const z of [b0.size[0], b0.size[1], t.size[2]]) if (z >= b0.size[0] && z <= b0.size[1] && !sizes.includes(z)) sizes.push(z);
      sizes.sort((a, b) => a - b);
      const tenures = locks.tenure ? [locks.tenure] : ["rent", "sell"], per = 8 * tenures.length;
      while (floors.length * sizes.length * per > B.layouts && sizes.length > 3) sizes = thin(sizes, sizes.length - 1, [t.size[2]]);
      while (floors.length * sizes.length * per > B.layouts && floors.length > 2) floors = thin(floors, floors.length - 1, [t.floorsStart || t.floors[0]]);
      // 1. layouts
      for (const f of floors) for (const z of sizes) {
        const cap = settle({ type: t.id, tenure: "rent", prog: "market", size: z, units: 1e6, floors: f, ov, park: park0, ...extra }, ctx);
        if (cap.floors !== f || cap.size !== z) continue;
        const lo = t.units[0], hi = cap.units;
        let counts = [];
        if (locks.units) counts = [locks.units];
        else if (hi - lo < 30) for (let u = lo; u <= hi; u++) counts.push(u);
        else counts = [lo, hi, ...[0.6, 0.75, 0.85, 0.95].map((x) => Math.round(hi * x)), ...marks.flatMap((m) => [m - 1, m, m + 1])];
        counts = [...new Set(counts)].filter((u) => u >= lo && u <= hi);
        for (const tenure of tenures) for (const u of counts) {
          const sc = settle({ type: t.id, tenure, prog: "market", size: z, units: u, floors: f, ov, park: park0, ...extra }, ctx);
          if (sc.floors === f && sc.units === u) push(sc, t);
        }
      }
      // 2. programs, parking, ground floor and plat on the best layouts
      const parks = locks.park ? [park0] : t.id === "town" ? TOWN_PARK.map((w) => ({ where: w }))
        : [{ per: 0, count: null, where: "surface" }, ...PARK_PER.flatMap((r) => PARK_WHERE.map((w) => ({ per: r, count: null, where: w })))];
      const lay = new Set(), best = [];
      for (const o of rank(out.filter((x) => x.id === t.id))) {
        const k = JSON.stringify([o.tenure, o.floors, o.units, o.size]);
        if (!lay.has(k) && best.length < B.variants) { lay.add(k); best.push(o); }
      }
      for (const o of best) {
        const s0 = o.scenario;
        for (const prog of s0.tenure === "rent" ? PROG_IDS : ["market"]) for (const park of parks) {
          const sc = settle(Object.assign({}, s0, { prog, park, units: s0.units }), ctx);
          if (sc.units !== s0.units) continue;
          push(sc, t);
          if (!locks.ground && retailOk(sc, ctx)) { const r = settle(Object.assign({}, sc, { ground: sc.ground === "retail" ? "homes" : "retail" }), ctx); if (r.floors === sc.floors) push(r, t); }
          if (t.id === "town" && sc.tenure === "sell" && D.plat) push(settle(Object.assign({}, sc, { plat: sc.plat === "condo" ? "lots" : "condo" }), ctx), t);
        }
      }
      // 3. refine the best few
      for (const o of rank(out.filter((x) => x.id === t.id)).slice(0, B.refine)) {
        for (const dz of [-50, -20, -10, 10, 20, 50]) push(settle(Object.assign({}, o.scenario, { size: o.size + dz }), ctx), t);
        if (!locks.units) for (const du of [-2, -1, 1, 2]) { const sc = settle(Object.assign({}, o.scenario, { units: o.units + du }), ctx); if (sc.units === o.units + du) push(sc, t); }
      }
      tick((ti + 1) / types.length, out.length);
    });
    out.sort((x, y) => (!!x.short - !!y.short) || (!!x.cond - !!y.cond) || y.margin - x.margin);
    const ok = out.filter((o) => !o.short && !o.cond);
    // The tradeoff between homes and margin: designs no other eligible one beats on both (ties go to the first found).
    // Only designs that suit local demand, as the pick's, so no row shows more profit than "Best explored".
    const frontier = [];
    let top = -Infinity;
    for (const o of ok.slice().sort((x, y) => y.units - x.units || y.margin - x.margin)) if (o.margin > top && !demand(o.scenario, ctx).miss) { frontier.push(o); top = o.margin; }
    const PK = pick(ok, ctx);   // demand-aware, as the quick search's pick (issue 381)
    return { list: out, best: PK ? PK.best : null, quickBest: (pick(quick, ctx) || {}).best || null, frontier: frontier.reverse(), goal,
      counts: { layouts: new Set(out.map(physKey)).size, priced: out.length, eligible: ok.length, hits: new Set(ok.filter((o) => o.margin >= goal).map(physKey)).size, types: types.length } };
  }

  // ---- Demand check (issue 329, step 5b; Anthony, Dec 14): does a design fit what people here rent or buy? -------
  // Four checks, each "ok", "watch" or "miss", and none when its data is missing: bedrooms (rentals: the kind of home
  // that makes up most of the building, against renter homes by bedrooms in the tract, Census B25042 via layers.py);
  // price (what the design charges against similar homes nearby); parking (spaces against the cars the tract's
  // households own, B25044; watch only, since Spokane sets no minimum); room in the market (homes coming in the ZIP
  // code, this one included, against its renter or all households, performance.py). A design with a miss is set aside
  // by the pick (rankFit). Thresholds: data/proforma.json "demand", the reader's to change.
  const DEM0 = { bedsWatch: 0.25, bedsMiss: 0.15, pipelineWatch: 0.1, pipelineMiss: 0.25, parkMissCars: 1.5, parkMissCover: 0.25, parkPlan: 0.5, parkPlanHomes: 20 };
  const demandDefaults = (D) => { const K = Object.assign({}, DEM0, D.demand || {}); return { dmBedsWatch: K.bedsWatch, dmBedsMiss: K.bedsMiss, dmPipeWatch: K.pipelineWatch, dmPipeMiss: K.pipelineMiss }; };
  // Demand fit (issue 381, PR B): one score from 0 to 1 for how well a design suits the people who live nearby.
  // Bedrooms (rentals): one less half the gap between the building's mix and the tract's renter homes (B25042), so
  // the same mix scores 1 and one with no overlap 0. Parking: spaces against the cars the tract's renters (or owners,
  // for homes for sale) own on average (B25044), capped at 1. The weighted mean of the parts that have data; null
  // with none. A shortfall (1 - fit) slows lease-up or sales, adds vacancy and trims the rent or price a home gets,
  // each by its own weight: data/proforma.json "demand.fit" (calibrated on SEPA checklists and the pick backtest).
  const FIT0 = { beds: 0.5, park: 0.5, lease: 1, vac: 0.05, price: 0.1, local: 0.5 };
  function fit(sc, ctx) {
    ctx = tuneCtx(sc, ctx);
    const K = Object.assign({}, FIT0, (ctx.snap.D.demand || {}).fit), u = Math.max(0, Math.round(sc.units || 0)), parts = {};
    if (!u) return null;
    const T = sc.tenure === "rent" && fitBeds(ctx, K);
    if (T) { const n = mix(sc, ctx); parts.beds = 1 - 0.5 * n.reduce((s, x, i) => s + Math.abs(x / u - T[i]), 0); }
    const c = !ctx.parkUnknown && cars(sc, ctx), N = (ctx.snap.D.demand || {}).newRenters;
    const want = c && c.cars * (sc.tenure === "rent" && N && N.carsRatio > 0 ? N.carsRatio : 1);
    if (want > 0) parts.park = Math.min(1, parking(sc, ctx).have / want);
    const w = { beds: K.beds, park: K.park }, keys = Object.keys(parts).filter((k) => w[k] > 0), tw = keys.reduce((s, k) => s + w[k], 0);
    if (!tw) return null;
    const f = keys.reduce((s, k) => s + w[k] * parts[k], 0) / tw;
    // Homes for sale have no vacancy to carry the shortfall, so their price takes both parts.
    const cut = sc.tenure === "rent" ? K.price : K.price + K.vac;
    return { fit: f, parts, gap: 1 - f, lease: 1 + K.lease * (1 - f), vac: K.vac * (1 - f), price: 1 - cut * (1 - f) };
  }
  // The bedroom mix a new rental here should match: the tract's renter homes (most of them in houses and older
  // buildings) blended with renters in Spokane's newer apartment buildings (demand.newRenters, Census PUMS), K.local
  // of the first. Either alone when the other is missing; null with neither.
  function fitBeds(ctx, K) {
    const R = renterBeds(ctx), N = (ctx.snap.D.demand || {}).newRenters, nb = N && Array.isArray(N.beds) && N.beds.length === 4 ? N.beds : null;
    if (!R && !nb) return null;
    if (!nb) return R.shares;
    if (!R) return nb;
    const w = K.local ?? 0.5;
    return R.shares.map((x, i) => w * x + (1 - w) * nb[i]);
  }
  function renterBeds(ctx) {   // renter homes in the tract: shares of studios, 1, 2, and 3 or more bedrooms; null if thin
    const T = ctx.site && ctx.site.tract, n = T && T.bedsRent;
    if (!Array.isArray(n) || n.length !== 6) return null;
    const q = [n[0], n[1], n[2], n[3] + n[4] + n[5]], tot = q.reduce((x, y) => x + y, 0);
    return tot >= 100 ? { shares: q.map((x) => x / tot), homes: tot, tract: T.name } : null;
  }
  function localMix(ctx, u) {   // u homes split like the tract's renter homes, as whole counts
    const R = renterBeds(ctx);
    if (!R || !(u > 0)) return null;
    const raw = R.shares.map((x) => x * u), out = raw.map(Math.floor);
    raw.map((x, i) => [x - Math.floor(x), i]).sort((a, b) => b[0] - a[0]).slice(0, u - out.reduce((x, y) => x + y, 0)).forEach(([, i]) => out[i]++);
    return out;
  }
  function demand(sc, ctx) {
    ctx = tuneCtx(sc, ctx);
    const a = assumptions(sc, ctx), rent = sc.tenure === "rent", u = sc.units, out = {};
    const lvl = (v, watch, miss, up) => (up ? (v >= miss ? "miss" : v >= watch ? "watch" : "ok") : (v < miss ? "miss" : v < watch ? "watch" : "ok"));
    const R = rent && renterBeds(ctx);
    if (R) {
      const n = mix(sc, ctx), top = n.indexOf(Math.max(...n)), share = n[top] / u, r = R.shares[top];
      out.beds = { s: share >= 0.5 ? lvl(r, a.dmBedsWatch, a.dmBedsMiss, false) : "ok", mix: n, top, share, renters: R.shares, homes: R.homes, tract: R.tract };
    }
    const bm = rent ? (rentBenchmark(sc, ctx) || {}).rent : ((nearby(ctx) || {})[saleProduct(sc)] || {}).med;
    if (bm) {
      const K = ctx.snap.D.assess || {}, v = rent ? a.rentHome : a.saleHome, gap = v / bm - 1;
      out.price = { s: lvl(gap, K.marketBand ?? 0.1, K.marketFar ?? 0.3, true), asks: v, nearby: bm, gap };
    }
    const c = cars(sc, ctx);
    if (c && !ctx.parkUnknown) {   // a miss (issue 381): next to no parking where households nearby keep many cars
      const have = parking(sc, ctx).have, K = Object.assign({}, DEM0, ctx.snap.D.demand || {});
      // Fewer spaces than Spokane's builders plan (their SEPA checklists, proforma/sepa-plans.json): a market-rate rental
      // of parkPlanHomes homes or more, outside downtown.
      const thin = rent && !has(sc, "lihtc") && ctx.site.P.fam !== "dt" && u >= K.parkPlanHomes && have < K.parkPlan * u;
      const miss = thin || (c.perHome >= K.parkMissCars && have < K.parkMissCover * c.cars);
      out.park = { plan: thin ? K.parkPlan : null, s: miss ? "miss" : have < c.lo ? "watch" : "ok", have, cars: c.cars, lo: c.lo, perHome: c.perHome, tract: c.tract };
    }
    const S = ctx.snap.perf && ctx.site.zip && ctx.snap.perf[ctx.site.zip], base = S && (rent ? S.renters : S.households);
    if (base > 0) { const coming = (S.pipelineHomes || 0) + u, share = coming / base;
      out.market = { s: lvl(share, a.dmPipeWatch, a.dmPipeMiss, true), coming, pipeline: S.pipelineHomes || 0, base, share, zip: ctx.site.zip, who: rent ? "renter" : "all" }; }
    const ks = Object.values(out);
    return Object.assign(out, { miss: ks.some((x) => x.s === "miss"), watch: ks.some((x) => x.s === "watch") });
  }

  // ---- Plan 3 (issue 329): one set of ranges for the sensitivity chart, the named scenarios and the Monte Carlo ----
  // data/proforma.json "uncertainty": each driver's low and high change from today's figure. "factor" moves a number by
  // a share of itself, "months" adds whole months, "points" adds to a rate. Prices are rents for a rental and sale
  // prices for homes sold; "rate" moves the construction and long-term loan rates together (one shock, spreads kept),
  // and the cap rate follows it by capPerRatePoint. Every change goes in as the reader's own number (sc.ov), so the
  // whole model reruns (fees, interest, value) and typing the same numbers by hand gives the same answer.
  const UNC0 = { ranges: { cost: [-0.1, 0.15], price: [-0.1, 0.1], build: [-2, 4], lease: [-2, 6], rate: [-0.01, 0.02], cap: [-0.005, 0.0075] }, capPerRatePoint: 0.5 };
  const UKIND = { cost: "factor", price: "factor", build: "months", lease: "months", rate: "points", cap: "points" };
  const RG = (k) => `rg${k[0].toUpperCase()}${k.slice(1)}`;   // the reader's fields: rgCostLo, rgCostHi, ... rgCapFollow
  // Measured ranges (issue 336's hand-off): where Spokane's record shows how far a driver really moved between filing
  // and opening, the 10th to 90th percentile replaces the illustrative range (evidence.py range.*, from performance.py).
  // Construction time differs by size of building and prices by tenure, but the futures test draws one set of changes
  // for every design, so the draws use the reference (small buildings, rents) and shiftOv() rescales each side of the
  // range to the design's own. Cost, lease-up and the cap rate stay illustrative: no public record measures them.
  const MEASURED = { build: { small: "range.build.small", large: "range.build.large" }, price: { rent: "range.price.rent", sell: "range.price.sale" }, rate: { all: "range.rate" } };
  const usable = (it) => it && (it.status === "observed" || it.status === "proxy") && Number.isFinite(it.lo) && Number.isFinite(it.hi);
  function measured(ev, k, sc) {   // { range, id } for the design (or the reference without one), or null
    const m = MEASURED[k];
    if (!m || !ev) return null;
    const g = k === "build" ? (sc && COST_EV[sc.type]) || "small" : k === "price" ? (sc && sc.tenure === "sell" ? "sell" : "rent") : "all", it = ev[m[g]];
    return usable(it) ? { range: [it.lo, it.hi], id: m[g] } : null;
  }
  function rangeDefaults(D, ev, sc) {   // for defaults(): every range as a number the reader can type over
    const U = Object.assign({}, UNC0, D.uncertainty || {}), out = { rgCapFollow: U.capPerRatePoint };
    for (const k of Object.keys(UKIND)) {
      const r = (measured(ev, k, sc) || {}).range || U.ranges[k];
      if (r) { out[RG(k) + "Lo"] = r[0]; out[RG(k) + "Hi"] = r[1]; }
    }
    return out;
  }
  // The ranges in use: ours, with the reader's own on top (a scenario's ov, or a design's).
  const SEED = 329, DRAWS = 1000;   // the method, not the market: change the seed and the draws change, and nothing else
  // sc (optional): the design, so its own measured ranges show; without it, the reference the draws use.
  function unc(ctx, ov, sc) {
    const o = ov || {}, a = Object.assign(rangeDefaults(ctx.snap.D, ctx.snap.ev, sc), o);
    const drivers = Object.keys(UKIND).filter((k) => a[RG(k) + "Lo"] != null).map((k) => [k, UKIND[k], Math.min(0, a[RG(k) + "Lo"]), Math.max(0, a[RG(k) + "Hi"])]);
    const R = Object.fromEntries(drivers.map(([k, , lo, hi]) => [k, [lo, hi]]));
    // Which ranges are Spokane's measure (evidence id) rather than illustrative; a range the reader typed is theirs.
    const from = Object.fromEntries(drivers.map(([k]) => [k, RG(k) + "Lo" in o || RG(k) + "Hi" in o ? "reader" : (measured(ctx.snap.ev, k, sc) || {}).id || "illustrative"]));
    // Named scenarios, each driver at an end of its range: a downturn has everything go wrong at once, an upturn right.
    const scenarios = { downturn: { cost: R.cost[1], price: R.price[0], lease: R.lease[1], rate: R.rate[1] }, upturn: { cost: R.cost[0], price: R.price[1], lease: R.lease[0], rate: R.rate[0] },
      slow: { build: R.build[1], lease: R.lease[1] }, rates: { rate: R.rate[1] } };
    return { drivers, ranges: R, from, ev: ctx.snap.ev, capPerRatePoint: a.rgCapFollow, seed: SEED, draws: DRAWS, scenarios };
  }
  // The reader's numbers that one change sets, given today's assumptions `a`; drivers that don't apply are left out.
  // A change drawn on U's range, moved onto this design's measured range side by side (the same percentile, near enough):
  // a walk-up's construction stretches further than a fourplex's, and sale prices moved less than rents.
  function rescale(k, d, sc, U) {
    if (!U.ranges[k] || !(U.from[k] || "").startsWith("range.")) return d;
    const own = measured(U.ev, k, sc), [lo, hi] = U.ranges[k];
    if (!own || own.id === U.from[k]) return d;
    return d >= 0 ? (hi > 0 ? d * Math.max(0, own.range[1]) / hi : 0) : (lo < 0 ? d * Math.min(0, own.range[0]) / lo : 0);
  }
  function shiftOv(sc, a, ch0, U) {
    const ov = {}, rent = sc.tenure === "rent", ch = {};
    for (const [k, d] of Object.entries(ch0)) ch[k] = U.from ? rescale(k, d, sc, U) : d;
    for (const [k, d] of Object.entries(ch)) {
      if (!d) continue;
      if (k === "cost") ov.cost = a.cost * (1 + d);
      else if (k === "price") ov[rent ? "rentHome" : "saleHome"] = a[rent ? "rentHome" : "saleHome"] * (1 + d);
      else if (k === "build" || k === "lease") ov[k] = Math.max(1, Math.round(a[k] + d));
      else if (k === "rate") { ov.rate = Math.max(0, a.rate + d); ov.perm = Math.max(0, a.perm + d); if (rent) ov.cap = Math.max(0.01, (ov.cap ?? a.cap) + d * U.capPerRatePoint); }
      else if (k === "cap" && rent) ov.cap = Math.max(0.01, (ov.cap ?? a.cap) + d);
    }
    if (ch.cap && ch.rate && rent) ov.cap = Math.max(0.01, a.cap + ch.rate * U.capPerRatePoint + ch.cap);
    return ov;
  }
  const withOv = (sc, ov) => Object.assign({}, sc, { ov: Object.assign({}, sc.ov, ov) });
  const priced = (sc, ctx) => model(sc, ctx, assumptions(sc, ctx));
  // Sensitivity: each driver to its low and its high, one at a time, the rest held. Biggest swing first.
  function swings(sc, ctx) {
    const U = unc(ctx, sc.ov, sc), a = assumptions(sc, ctx), base = model(sc, ctx, a).margin;
    return U.drivers.filter(([k]) => !(k === "cap" && sc.tenure !== "rent")).map(([k, kind, lo, hi]) => {
      const run = (d) => { const ov = shiftOv(sc, a, { [k]: d }, U); return { ov, margin: priced(withOv(sc, ov), ctx).margin }; };
      const L = run(lo), H = run(hi);
      return { key: k, kind, lo, hi, low: L, high: H, base, swing: Math.abs(H.margin - L.margin) };
    }).sort((x, y) => y.swing - x.swing);
  }
  // Named scenarios: linked changes, sizes from data/proforma.json (readers may pass their own sizes).
  function scenario(sc, ctx, name, sizes) {
    const U = unc(ctx, sc.ov, sc), ch = sizes || U.scenarios[name] || {}, a = assumptions(sc, ctx), ov = shiftOv(sc, a, ch, U), sc2 = withOv(sc, ov);
    return { name, changes: ch, ov, m: priced(sc2, ctx) };
  }
  // Monte Carlo: n seeded draws, the same draws for every design and in any order (one stream per driver, by name).
  // Each driver is triangular between its low and high, most likely at no change. Ranges are illustrative until
  // measured. A number the reader typed stays fixed. Returns, per design, the draws that met the target, the draws
  // that lost money, and the 10th, 50th and 90th percentile profit on cost.
  function rng(seed) {   // mulberry32
    let t = seed >>> 0;
    return () => { t = (t + 0x6D2B79F5) >>> 0; let r = Math.imul(t ^ (t >>> 15), 1 | t); r ^= r + Math.imul(r ^ (r >>> 7), 61 | r); return ((r ^ (r >>> 14)) >>> 0) / 4294967296; };
  }
  const hash = (s) => { let h = 2166136261; for (const c of s) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; };
  const tri = (u, lo, hi) => { if (lo === hi) return lo; const f = -lo / (hi - lo); return u < f ? lo + Math.sqrt(u * (hi - lo) * -lo) : hi - Math.sqrt((1 - u) * (hi - lo) * hi); };
  function draws(ctx, n, seed, ov) {
    const U = unc(ctx, ov), N = n || U.draws, S = seed ?? U.seed, out = Array.from({ length: N }, () => ({}));
    for (const [k, , lo, hi] of U.drivers) { const r = rng(S ^ hash(k)); for (let i = 0; i < N; i++) out[i][k] = tri(r(), lo, hi); }
    return out;
  }
  // In three parts, so the card can run the draws a slice at a time and stay responsive: start, run, finish.
  const simStart = (sc, ctx) => { const a = assumptions(sc, ctx); return { sc, a, U: unc(ctx, sc.ov), goal: a.margin, ms: [], met: 0, lost: 0, bad: 0, done: 0 }; };
  function simRun(acc, ctx, ds, from = 0, to = ds.length) {
    const { sc, a, U, goal } = acc;
    for (let i = from; i < Math.min(to, ds.length); i++) {
      const d = ds[i], ch = {};
      for (const k of Object.keys(d)) if (!(KEYS[k] || [k]).some((x) => x in sc.ov && !(k === "price" && x !== (sc.tenure === "rent" ? "rentHome" : "saleHome")))) ch[k] = d[k];
      const m = priced(withOv(sc, shiftOv(sc, a, ch, U)), ctx);
      acc.done++;
      if (!Number.isFinite(m.margin)) { acc.bad++; continue; }
      acc.ms.push(m.margin); if (m.margin >= goal) acc.met++; if (m.profit < 0) acc.lost++;
    }
    return acc;
  }
  const simEnd = (acc) => { const ms = acc.ms, q = (x) => (ms.length ? quant(ms, x) : null);
    return { n: ms.length, met: acc.met, lost: acc.lost, invalid: acc.bad, goal: acc.goal, p10: q(0.1), p50: q(0.5), p90: q(0.9) }; };
  const simulate = (sc, ctx, ds) => simEnd(simRun(simStart(sc, ctx), ctx, ds));
  const KEYS = { cost: ["cost"], price: ["rentHome", "saleHome"], build: ["build"], lease: ["lease"], rate: ["rate", "perm"], cap: ["cap"] };
  // The short list (up to six: the pick, its runner-up, something different, then pins) tested on the same draws, and
  // ranked by draws meeting the target, then by the 10th percentile. The highest-margin design is kept as `top`.
  function order(rows, n) {
    const id = (o) => JSON.stringify([o.id, o.tenure, o.prog, o.units, o.size, o.floors, o.spaces, o.where, o.ground, o.plat]);   // a last, order-free tie-break
    rows.sort((x, y) => y.met - x.met || y.p10 - x.p10 || y.o.margin - x.o.margin || (id(x.o) < id(y.o) ? -1 : id(x.o) > id(y.o) ? 1 : 0));
    const top = rows.reduce((b, x) => (!b || x.o.margin > b.o.margin ? x : b), null);
    return { rows, likely: rows[0] || null, top, n };
  }
  // The short list without designs that clearly miss local demand; those come back as `aside`, best first.
  function fitList(list, ctx) {
    const fit = [], aside = [];
    for (const o of list) { const d = demand(o.scenario, ctx); (d.miss ? aside : fit).push(Object.assign({}, o, { demand: d })); }
    return { fit, aside };
  }
  function rank(list, ctx, opts = {}) {
    const ds = draws(ctx, opts.n, opts.seed, list[0] && list[0].scenario.ov);
    return order(list.slice(0, 6).map((o) => Object.assign({ o }, simulate(o.scenario, ctx, ds))), ds.length);
  }

  // Public cost evidence beside the estimate (issue 324, step 5): this design's cost a sq. ft. of floor, all in and the
  // building alone, against the public figures in proforma/cost-evidence.json, each moved from its own year to today at
  // the escalation rate. Never an input. near: within 15% of the local all-in range; below or above it otherwise.
  // region: the eastern Washington projects' range. est: the local projects' building alone, estimated as the share of
  // all-in cost that went to construction (ce.share). materials and labor: the BLS checks, from data/costs.json (fresh)
  // when given, else the hand-checked values in the file.
  function costCheck(m, CE, today, fresh) {
    if (!CE || !Array.isArray(CE.items) || !m || !(m.gfa > 0)) return null;
    const g = CE.escalation && CE.escalation.rate > -0.2 && CE.escalation.rate < 0.3 ? CE.escalation.rate : 0;
    const rows = CE.items.filter((x) => x.value > 0 && x.observed && (x.basis === "allin" || x.basis === "building")).map((x) => {
      const yrs = today ? Math.max(0, months(x.observed, today)) / 12 : 0;
      return Object.assign({}, x, { yrs, today: x.value * Math.pow(1 + g, yrs) });
    });
    const allin = m.tdc / m.gfa, building = (m.hard + m.park) / m.gfa;
    const span = (t) => { const v = rows.filter((x) => x.basis === "allin" && x.tier === t).map((x) => x.today); return v.length ? [Math.min(...v), Math.max(...v)] : null; };
    const local = span("Spokane"), region = span("Inland NW");
    const sh = CE.share && CE.share.construction > 0.3 && CE.share.construction < 0.9 ? CE.share.construction : null;
    const est = local && sh ? [local[0] * sh, local[1] * sh] : null;
    const f = fresh || {}, pick = (k) => (f[k] && f[k].observed && (!CE[k] || f[k].observed >= CE[k].observed) ? Object.assign({}, CE[k], f[k]) : CE[k] || null);
    const mat = pick("materials"), lab = pick("labor");
    const materials = mat && mat.value > 0 && mat.yearAgo > 0 ? Object.assign({}, mat, { change: mat.value / mat.yearAgo - 1 }) : null;
    const labor = lab && lab.spokane > 0 && lab.seattle > 0 ? Object.assign({}, lab, { vsSeattle: lab.spokane / lab.seattle, vsUs: lab.us > 0 ? lab.spokane / lab.us : null }) : null;
    const base = { allin, building, rows, g, region, est, sh, materials, labor };
    if (!local) return Object.assign(base, { lo: null, hi: null, says: null });
    const [lo, hi] = local;
    return Object.assign(base, { lo, hi, says: allin < lo * 0.85 ? "below" : allin > hi * 1.15 ? "above" : "near" });
  }

  const E = { vintage, stressOv, maxHomes, saleProduct, compareRents, density, LAYOUTS, accessible, parkLayouts, fit, withFit, limitsOn, tenantUtil, explore, physKey, EXPLORE, costCheck, measured, MEASURED, demand, renterBeds, localMix, fitList, UKIND, unc, swings, scenario, draws, simulate, simStart, simRun, simEnd, order, rank, levyOf, assess, LEVEL, hasProg: has, mix, groups, newRatio, costTune, costGroup, tuned, sqftCost, COST_EV, resolveRent, buildMonths, mixRent, rentBenchmark, rentNeeded, bedSizes, capRent, beds, marginOf, retailOk, retailGross, townCondo, zipRent, snapshot, building, lotMode, propertyPrice, reet, rateOn, stress, verdict, flip, solveFor, search, pick, compare, waRules, rules, quoteCeiling, parking, parkFixes, parkBreakEven, cars, parkSteps, parts, restPerSqFt, siteWork, maxSite, runCosts, constant, maxRunCosts, refiRent, nearby, priceNeeded, buyerRate, buyerCost, households, buyers, carryPark, TOWN_PARK, site, settle, bounds, pickType, why, noLimit, zFloors, PROGRAMS, progNo, cond, target, zipRatio, saleKey, defaults, assumptions, evaluate, options, maxLand, FOLLOW, TUNE, tuneCtx };
  if (typeof module !== "undefined" && module.exports) module.exports = E;
  else root.ProFormaEngine = E;
})(this);
