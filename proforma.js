/* The Development Atlas pro forma (issue 314, beta): tabs on a lot’s card. The math is
   proforma/engine.js (issue 320, step B); this file only draws the card and keeps its scenario.
   "Find what pencils" searches every design the lot allows and shows the best fit, a runner-up,
   something different and an option needing a quote (step E). "Test my building" sizes the
   reader's own building and shows the profit, its range, what if, and the timeline. "Spreadsheet"
   lists every input and how it works out, with CSV and Excel downloads; "Compare" sets up to three pinned
   designs side by side. Assumptions live in data/proforma.json, each with its source; the lot's
   MFTE area and Qualified Census Tract come from layers/. Every choice and slider stays inside
   what the lot's zoning allows. atlas.js calls ProForma.attach(parcel, card) when a lot's card opens. */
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
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));


  // ---- data: loaded once, when the first lot opens; the math is proforma/engine.js -----------
  const E = window.ProFormaEngine;
  // Public data plan, session 6: one answer (proforma/answer.js) for Find what pencils, the worker and the downloads.
  // The version switch: ?policy=decision previews session 4's comparison; otherwise answer.js DEFAULT (the incumbent).
  const AN = window.ProFormaAnswer;
  const POLICY = AN ? AN.policyOf(new URLSearchParams(location.search).get("policy")) : "incumbent";
  let SNAP = null, LAYERS = null, D = null;
  const json = (u) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  let loading = null;
  const ready = () => loading || (loading = Promise.all(["/data/proforma.json", "/data/rates.json", "/data/market.json", "/data/benefits.json", "/data/uw-rents.json",
    "/layers/mfte.geojson", "/layers/qct.geojson", "/layers/impact-fees.geojson", "/layers/zips.geojson", "/layers/tracts.geojson", "/data/sales.json", "/data/buyers.json", "/data/evidence.json", "/data/performance.json"].map(json))
    .then(([proforma, rates, market, benefits, uw, mfte, qct, tifs, zips, tracts, sales, buyers, evidence, performance]) => {
      SNAP = E && E.snapshot({ proforma, rates, market, benefits, uw, sales, buyers, evidence, performance }, today());   // evidence: evidence.py, every market figure with its source and status   // sales, buyers: sales.py (issue 336, step 3)   // uw: Spokane rents by bedroom (uw_rents.py, quarterly)   // market.py's rates (weekly) and Zillow (monthly), each dated
      D = SNAP && SNAP.D;
      LAYERS = { mfte, qct, tifs, zips, tracts };   // tracts: cars by tenure (layers.py, issue 336)
    }));

  const dayName = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."][m - 1]} ${d}, ${y}`; };
  const monthName = (ym) => { const [y, m] = ym.split("-").map(Number); return `${["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."][m - 1]} ${y}`; };

  // ---- state: the scenario on the card; every number comes from the engine -------------------
  const st = { ov: {}, park: { per: null, count: null, where: "surface" } };   // parking: none set until the reader picks
  let parkCustom = false, RING = null;
  let lot = null, card = null, tab = "z", BACK = "p";   // tabs: z, f (Find what pencils), p (Test my building); views: a (Spreadsheet), c (Compare)
  const ctx = () => E.tuneCtx(st, { snap: SNAP, site: lot });   // with the reader's model settings (issue 396, PR 7)
  const TYPES = () => D.types;
  const typeOf = (id) => D.types.find((x) => x.id === id);
  const why = (t) => E.why(t, lot.P);
  const noLimit = () => E.noLimit(lot.P);
  const bounds = () => E.bounds(st, ctx());
  const settle = () => { Object.assign(st, E.settle(st, ctx())); };
  const pickType = (id) => {   // a locked choice or number stays put (issue 396, PR 5)
    const keep = lockOv(), sf = MLK.has("cost") ? costSf(model()) : null, hold = {};
    ["tenure", "prog", "units", "size", "floors"].forEach((k) => { if (locks[k] != null) hold[k] = st[k]; });
    delete st.mix; Object.assign(st, E.pickType(st, id, ctx()));
    ["tenure", "units", "size", "floors"].forEach((k) => { if (hold[k] != null) st[k] = hold[k]; });
    Object.assign(st.ov, keep);
    Object.assign(st, E.settle(st, ctx()));
    if (hold.prog && !E.progNo(PROGRAMS.find((g) => g.id === hold.prog), st, ctx())) st.prog = hold.prog;
    if (sf != null) setCostSf(sf, model());
  };
  const applyOpt = (o) => { delete st.mix; Object.assign(st, E.settle(o.scenario, ctx())); };   // exactly the scenario it was ranked on
  const defaults = () => E.defaults(st, ctx());
  const A = () => E.assumptions(st, ctx());
  const model = () => E.evaluate(st, ctx());
  const best = () => E.options(st, ctx());
  const target = () => E.target(st, ctx());
  const PROGRAMS = E ? E.PROGRAMS : [];
  const cond = () => E.cond(st);
  const zipRatio = (key) => E.zipRatio(key, ctx());
  const saleKey = () => E.saleKey(st);
  const COND = {
    condo: ["Needs a warranty quote", "Condos carry warranty and defect-liability costs this estimate doesn’t include yet. Buildings of up to 12 homes and four floors may qualify for a cheaper insured warranty under recent state law (see “Rent or sell?” below). Get a quote before relying on these numbers."],
    lihtc: ["Needs a tax-credit award", "4% tax credits come with tax-exempt bonds from the Washington State Housing Finance Commission, and every home rents at or below the limit for 60% of median income. Most deals also need public loans. This assumes the bonds are awarded."],
    p2p: ["Needs the city’s approval", "Parking 2 People needs the city to confirm the lot was public surface parking on or before June 9, 2022. Half the homes (at least two) must rent at or below the city’s limit for moderate incomes (115% of median income) for 10 years. This assumes it qualifies."],
  };

  const TIER = { Spokane: ["Spokane", "local"], "Wash.": ["Wash.", "state"], "U.S.": ["U.S.", "us"], est: ["Placeholder", "est"] };
  const OLD = " Older than usual: the latest refresh may have failed.";
  // A model setting's source, from the register (proforma/assumptions.json), once the spreadsheet has loaded it.
  const regSrc = (k) => { const r = REG && REG.rows.find((x) => x.field === k); return r ? [r.tier, r.source] : null; };
  // What Spokane's new townhomes sold for (evidence.py, issue 324), beside the townhome price it doesn't set yet.
  const townSold = () => {
    const s = SNAP.ev && SNAP.ev["sale.sqft.town"], c = SNAP.ev && SNAP.ev["check.townSale"];
    if (st.type !== "town" || !s || s.status !== "observed") return "";
    return ` For comparison, ${n0(s.n)} new townhomes in ${n0(s.projects)} Spokane developments sold for a middle price of $${n0(s.value)} a sq. ft. (half between $${n0(s.lo)} and $${n0(s.hi)}), from the county’s parcel pages${c && c.status === "observed" ? `; our figure is typically ${pct(c.absError)} off those sales` : ""}.`;
  };
  const tag = (k) => {
    const t = typeOf(st.type), P = lot.P, MARKET = SNAP.market, RENTS = SNAP.rents, pv = SNAP.prov;
    const s = k === "cost" ? ((u) => u.id ? ["Spokane", `The middle of ${u.n} public sources, moved to today’s prices: ${u.sources.map((x) => `${x.label}, $${n0(x.value)}`).join("; ")}. Before design, fees, sales tax, site work, parking and land`] : ["Wash.", t.costSrc])(E.sqftCost(st.type, ctx())) : k === "land" && P.landValue ? ["Spokane", "County assessed land value for this lot; sale prices often run higher"]
      : k === "tax" && E.levyOf(ctx()) ? ((L) => ["Spokane", `Spokane County levy rates for ${D.levy.year}: $${(L.rate * 1000).toFixed(2)} per $1,000 of value, all levies together, in this lot’s tax code area (${L.tca}, school district ${L.sd}), from the county’s parcel pages; refreshed monthly`])(E.levyOf(ctx()))
      : k === "tif" ? ["Spokane", `${D.sources.tif[1]}: ${lot.tif}${lot.tifMapped ? "" : " (estimated from the lot’s location; the city’s map decides)"}`]
      : k === "rent" && SNAP.uw ? ["Spokane", `The average of the homes by bedroom above: Spokane County apartment rents from the University of Washington’s survey (${quarterName(SNAP.uw.quarter)})${E.zipRent(ctx(), 1) ? `, adjusted for ZIP code ${lot.zip} by bedrooms with HUD’s Small Area Fair Market Rents (${D.rentZip.year})` : zipRatio("rent") ? `, adjusted for ZIP code ${lot.zip} with Zillow’s typical rents` : ""}.${pv.uw.stale ? OLD : ""}`]
      : k === "rent" && zipRatio("rent") ? ((z) => ["Spokane", `A placeholder level for new apartments, adjusted for ZIP code ${lot.zip}: Zillow’s typical rent there is $${n0(z.here)}, against $${n0(z.city)} citywide (${monthName(MARKET.month.rent)}).${pv.market.stale ? OLD : ""}`])(zipRatio("rent"))
      : k === "sale" && zipRatio(saleKey()) ? ((z) => ["Spokane", `Our price level for new homes, adjusted for ZIP code ${lot.zip}: Zillow’s typical ${saleKey() === "condo" ? "condo" : "home"} value there is ${usd(z.here)}, against ${usd(z.city)} citywide${MARKET.newHome ? `. New homes in the Spokane area sold for a median ${usd(MARKET.newHome.price)} in ${monthName(MARKET.newHome.month)}` : ""}.${townSold()}${pv.market.stale ? OLD : ""}`])(zipRatio(saleKey()))
      : (k === "rate" || k === "perm") && D.rates.live ? ["U.S.", `${k === "rate" ? `SOFR (New York Fed), ${pct(D.rates.sofr, 2)}, plus ${D.rates.constructionSpread * 100} points` : `10-year Treasury, ${pct(D.rates.t10, 2)}, plus ${D.rates.permSpread * 100} points`}; updated weekly, as of ${dayName(D.rates.asOf)}.${pv.rates.stale ? OLD : ""}`]
      : (k === "rate" || k === "perm") ? ["est", `This week’s rates didn’t load, so this uses ${k === "rate" ? "SOFR" : "the 10-year Treasury"} as of ${dayName(D.rates.asOf)}`]
      : k === "time" && E.buildMonths(st.type, ctx()).kind === "observed" ? ((b) => { const it = SNAP.ev[b.id], g = b.id.endsWith("small") ? "2 to 4" : "5 or more";
        return ["Spokane", `Construction: the median from Spokane’s own building permits since 2024 for buildings of ${g} homes, ${it.value} months from permit to final inspection (likely ${it.lo} to ${it.hi}; ${n0(it.projects)} projects, ${n0(it.finished)} finished). Design and permit time is still our estimate.`]; })(E.buildMonths(st.type, ctx()))
      : k === "growth" && RENTS && RENTS.five != null ? ["Spokane", `${D.sources.growth[1]}: ${pct(RENTS.five, 1)} a year over the five years to ${monthName(RENTS.month)}${RENTS.ten ? `, ${pct(RENTS.ten, 1)} over 10` : ""}.${pv.growth.stale ? OLD : ""}`]
      : k === "capRent" && D.rentLimits && D.rentLimits.from ? ["Spokane", `${D.sources.capRent[1]}. These limits took effect ${dayName(D.rentLimits.from)}.${pv.limits && pv.limits.stale ? " A newer year’s limits are due; these are the last we have." : ""}`]
      : D.sources[k] || regSrc(k);
    if (!s) return "";
    const [name, cls] = TIER[s[0]] || TIER.est;
    return `<span class="pf__src"><b class="pf__tier pf__tier--${cls}">${name}</b> ${esc(s[1])}</span>`;
  };

  const PROG_SHORT = { market: "", mfte12: ", with a 12-year MFTE", mfte8: ", with an 8-year MFTE", lihtc: ", with tax credits", p2p: ", with Parking 2 People",
    "mfte12+p2p": ", with a 12-year MFTE and Parking 2 People", "mfte8+p2p": ", with an 8-year MFTE and Parking 2 People" };
  // Walk-ups of five to eight homes go by the name Spokane uses for them (a sixplex); larger ones are walk-up apartments.
  const PLEX = { 5: "A fiveplex", 6: "A sixplex", 7: "A sevenplex", 8: "An eightplex" };
  const walkName = (u) => PLEX[u] || `${u} walk-up apartments`;
  // Fourplexes: one building of four, or several on one site ("Three fourplexes"; "10 homes in three small buildings").
  const WORD = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"];
  const cap = (x) => x[0].toUpperCase() + x.slice(1);
  const fourName = (u) => { const n = Math.ceil(u / 4), w = WORD[n] || String(n);
    return u <= 4 ? "A fourplex" : u % 4 === 0 ? `${cap(w)} fourplexes` : `${u} homes in ${w} small buildings`; };
  const plexName = (o) => (o.id === "four" ? fourName(o.units) : `A ${TYPE_NOUN[o.id]}`);
  const optName = (o) => (["tri", "four"].includes(o.id) ? plexName(o) : o.id === "town" ? `${o.units} townhomes` : o.id === "walk" ? walkName(o.units) : `${o.units} homes in ${o.id === "pod" ? "a 5-over-1" : o.id === "high" ? "a high-rise" : "a mid-rise"}`) +
    ` ${o.tenure === "rent" ? "to rent" : o.id === "town" ? "to sell" : "sold as condos"}${PROG_SHORT[o.prog]}`;


  // ---- pieces -------------------------------------------------------------------------
  function verdict(m, small) {
    const short = m.pk && m.pk.short, good = !short && m.margin >= m.a.margin;
    const head = m.profit >= 0 ? `${usd(m.profit)} profit, ${pct(m.margin)} of cost` : `A loss of ${usd(-m.profit)}, ${pct(-m.margin)} of cost`;
    const tone = good ? "is-good" : short || m.profit < 0 ? "is-bad" : "is-close";
    return `<div class="pf__verdict ${tone}${small ? " is-small" : ""}">
      <p class="pf__vk">${short ? `Can’t be built as drawn <span>${short} parking ${short === 1 ? "space" : "spaces"} short; these numbers count the ${m.pk.have} that fit</span>` : `${good ? "Pencils" : "Doesn’t pencil"} <span>against a ${pct(m.a.margin)} target</span>`}</p>
      <p class="pf__big"><strong>${head}</strong></p>
      ${small ? "" : `<p class="pf__vs">${m.maxLand > 0 ? `It could pay up to <strong>${usd(m.maxLand)}</strong> for ${landWord()}, which we put at ${usd(m.land)}.` : `It falls short even if ${landWord()} were free.`}</p>`}
    </div>`;
  }
  // ---- step E: the answer, its range, and what would flip it -----------------------------------
  const VERD = { meets: ["Meets the target", "is-good"], depends: ["Depends on assumptions", "is-close"], below: ["Below target", "is-bad"],
    needs: ["Needs more information", "is-close"], short: ["Can’t be built as drawn", "is-bad"] };
  const WHERE_SHORT = { surface: "surface", tuck: "tuck-under", podium: "podium", inside: "garage", under: "underground", garage1: "garage", garage2: "two-car garage", pad: "driveway" };
  const TYPE_NOUN = { tri: "triplex", four: "fourplex", town: "townhomes", walk: "walk-up apartments", pod: "5-over-1", mid: "mid-rise", high: "high-rise" };
  function describe(o) {   // "20 walk-up apartments to rent: 750 sq. ft. homes on 3 floors, 15 surface spaces"
    const town = o.id === "town", homes = ["tri", "four"].includes(o.id) ? plexName(o) : o.id === "walk" ? walkName(o.units) : `${o.units} ${town ? "townhomes" : `homes in a ${TYPE_NOUN[o.id]}`}`;
    const ten = o.tenure === "rent" ? "to rent" : town ? (o.plat === "condo" ? "sold as condos" : "to sell, on their own lots") : "sold as condos";
    const park = !o.spaces ? "no parking" : town ? `${o.where === "pad" ? "a driveway" : "a garage"} each` : `${o.spaces} ${WHERE_SHORT[o.where] || ""} ${o.spaces === 1 ? "space" : "spaces"}`;
    return { head: `${homes} ${ten}${o.ground === "retail" ? ", over retail" : ""}${PROG_SHORT[o.prog]}`, rest: `${n0(o.size)} sq. ft. homes on ${o.floors} floors, ${park}` };
  }
  const asOpt = (sc, m) => ({ id: sc.type, tenure: sc.tenure, prog: sc.prog, units: sc.units, size: sc.size, floors: sc.floors, spaces: m.pk.have, where: m.pk.where, ground: sc.ground || null, plat: sc.plat || null });
  function rangeHtml(m, s) {   // a dot on an axis: expected, with the bad-to-good band and the target marked
    const v = [s.bad.margin, m.margin, s.good.margin, m.a.margin], lo = Math.min(-0.1, Math.floor(Math.min(...v) * 10) / 10), hi = Math.max(0.4, Math.ceil(Math.max(...v) * 10) / 10);
    const x = (t) => `${((t - lo) / (hi - lo) * 100).toFixed(2)}%`, ticks = [];
    for (let t = lo; t <= hi + 1e-9; t += (hi - lo) > 0.6 ? 0.2 : 0.1) ticks.push(Math.round(t * 10) / 10);
    const tl = (t, i) => `<span class="pf__rgl" style="left:${x(t)}${i === 0 ? ";transform:none" : i === ticks.length - 1 ? ";transform:translateX(-100%)" : ""}">${t < 0 ? "−" : ""}${Math.abs(Math.round(t * 100))}%</span>`;
    return `<div class="pf__rg" role="img" aria-label="Profit on cost: ${pct(m.margin, 1)} expected, ${pct(s.bad.margin)} if things go badly, ${pct(s.good.margin)} if they go well; target ${pct(m.a.margin)}">
        <i class="pf__rgax"></i>${ticks.map((t, i) => `<i class="pf__rgt" style="left:${x(t)}"></i>${tl(t, i)}`).join("")}
        <i class="pf__rgb" style="left:${x(Math.min(s.bad.margin, s.good.margin))};width:${(Math.abs(s.good.margin - s.bad.margin) / (hi - lo) * 100).toFixed(2)}%"></i>
        <i class="pf__rgg" style="left:${x(m.a.margin)}"></i><span class="pf__rggl" style="left:${x(m.a.margin)}">Target ${pct(m.a.margin)}</span><i class="pf__rgd" style="left:${x(m.margin)}"></i></div>
      <p class="pf__rgk">Profit on cost: <b>${pct(m.margin, 1)}</b> expected, ${pct(s.bad.margin)} if things go badly, ${pct(s.good.margin)} if they go well.</p>`;
  }
  function flipText(sc, m) {
    const f = E.flip(sc, ctx()), goal = pct(m.a.margin), what = sc.tenure === "rent" ? "rents" : "sale prices", out = [];
    if (f.cost != null) out.push(`building costs ${f.cost > 0 ? "rise" : "fall"} ${pct(Math.abs(f.cost))}`);
    if (f.price != null) out.push(`${what} ${f.price > 0 ? "rise" : "fall"} ${pct(Math.abs(f.price))}`);
    const head = out.length ? `${f.meets ? `It drops below ${goal}` : `It reaches ${goal}`} if ${out.join(" or ")}.` : `${f.meets ? "It stays above" : "It stays below"} ${goal} even if costs or ${what} move by 60%.`;
    const r = Math.abs(f.rate - m.margin) < 0.01 ? " Loan rates matter little." : ` A point higher on loan rates takes it to ${pct(f.rate, 1)}.`;
    return head + r;
  }
  function answerHtml(sc, m, title, extra) {
    const s = E.stress(sc, ctx()), v = E.verdict(sc, ctx(), m, s), [word, tone] = VERD[v];
    const sub = v === "short" ? `${m.pk.short} parking ${m.pk.short === 1 ? "space" : "spaces"} short; these numbers count the ${m.pk.have} that fit`
      : v === "needs" ? COND[m.cond][0].toLowerCase() : `against a ${pct(m.a.margin)} target`;
    return `<div class="pf__verdict pf__ans ${tone}">
      <p class="pf__vk">${title ? `${title} · ` : ""}${word} <span>${sub}</span></p>
      ${title ? `<h3 class="pf__ansh">${esc(describe(asOpt(sc, m)).head)}: ${esc(describe(asOpt(sc, m)).rest)}</h3>` : ""}
      <div class="pf__figs"><div><b>${pct(m.margin, 1)}</b><span>profit on cost (${m.profit >= 0 ? usd(m.profit) : `a loss of ${usd(-m.profit)}`})</span></div>
        <div><b>${m.maxLand > 0 ? usd(m.maxLand) : "Nothing"}</b><span>the most it could pay for ${landWord()}${m.maxLand > 0 ? `; we put it at ${usd(m.land)}` : `, even free`}</span></div></div>
      ${rangeHtml(m, s)}
      ${m.gap ? `<p class="pf__note2">It would take about <b>${usd(m.gap)}</b> of public money, such as state Housing Trust Fund or city loans, to break even. Most 4% tax-credit deals need some.</p>` : ""}
      ${extra || ""}
      <p class="pf__why"><b>What would change it.</b> ${flipText(sc, m)}</p>
    </div>`;
  }
  // Stale figures, said once (issue 324, step 7): any source the snapshot marks older than usual, with its last date.
  // The estimate still runs on the last good figure; each one's own source note says so too.
  const STALE_NAME = { rates: "loan rates", market: "Zillow rents and prices by ZIP code", growth: "Zillow’s rent growth", uw: "the UW apartment survey",
    sales: "county home sales", mortgage: "the weekly mortgage rate", income: "Census household incomes", evidence: "the Atlas’s evidence file", limits: "the city’s affordable rent limits", utilities: "the housing authority’s utility allowances" };
  function staleHtml() {
    const pv = SNAP.prov || {}, when = (k, o) => !o || !pv[k].live ? "didn’t load" : k === "uw" ? `last ${quarterName(SNAP.uw ? SNAP.uw.quarter : o)}`
      : /^\d{4}$/.test(o) ? `last ${o}` : /^\d{4}-\d{2}$/.test(o) ? `last ${monthName(o)}` : `last updated ${dayName(o.slice(0, 10))}`;
    const old = Object.keys(STALE_NAME).filter((k) => pv[k] && (pv[k].stale ? pv[k].observed || k === "evidence" : !pv[k].live && (k === "rates" || k === "market")));
    if (!old.length) return "";
    const list = old.map((k) => `${STALE_NAME[k]} (${when(k, pv[k].observed)})`);
    return `<p class="pf__stale"><b>${old.length === 1 ? "One figure is" : `${old.length} figures are`} older than usual:</b> ${list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}` : list[0]}. The estimate uses the last good ${old.length === 1 ? "figure" : "figures"}.</p>`;
  }
  function whyLeads(b, r) {   // one plain reason the best fit beats the runner-up
    if (!r) return "";
    const dt = r.tdc - b.tdc, dw = b.worth - r.worth;
    const small = (v) => Math.abs(v) < 10000;
    const reason = small(dw) ? (dt > 0 ? `it costs ${usd(dt)} less to build for about the same value` : `it is worth about the same, for ${usd(-dt)} more`)
      : dt > 0 && dw >= 0 ? `it costs ${usd(dt)} less to build and is worth ${usd(dw)} more`
      : dt > 0 ? `it costs ${usd(dt)} less to build, more than the ${usd(-dw)} of value it gives up`
      : dw > 0 ? `it costs ${usd(-dt)} more, but is worth ${usd(dw)} more` : "its costs and value balance better";
    return `<p class="pf__why"><b>Why it leads.</b> It beats ${esc(describe(r).rest.replace(/^/, "the version with "))} (${pct(r.margin, 1)}): ${reason}.</p>`;
  }

  // ---- retail on the ground floor, and how townhomes are sold (issue 320, step F) ---------------------
  const cmpTable = (cols, rows) => `<table class="pf__cmpx"><thead><tr><th></th>${cols.map((c) => `<th scope="col">${c}</th>`).join("")}</tr></thead><tbody>
    ${rows.map(([h, ...v]) => `<tr><th scope="row">${h}</th>${v.map((x) => `<td>${x}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  const sm = (t) => (t ? `<small>${t}</small>` : "");
  const win = (a, b) => [a >= b ? `<b class="pf__win">${pct(a, 1)}</b>` : `<b>${pct(a, 1)}</b>`, b > a ? `<b class="pf__win">${pct(b, 1)}</b>` : `<b>${pct(b, 1)}</b>`];
  function groundHtml(m) {
    if (!E.retailOk(st, ctx())) return "";
    const on = st.ground === "retail", a = m.a;
    const pick = `<p class="pf__mode">Ground floor${[["homes", "homes"], ["retail", "retail"]].map(([k, l]) => ` <button type="button" class="pf__qb${(on ? "retail" : "homes") === k ? " is-on" : ""}" data-ground="${k}" aria-pressed="${(on ? "retail" : "homes") === k}">${l}</button>`).join("")}</p>`;
    if (!on) return `${pick}<p class="pf__note">Spokane’s code doesn’t require retail here; try it to see whether it helps.</p>`;
    const other = E.settle(Object.assign({}, st, { ground: "homes", units: 1e6 }), ctx()), h = E.evaluate(other, ctx()), r = m.retail;
    const homeInc = (other.units - st.units) * h.a.rentHome * 12 * (1 - h.a.vac);
    const [wh, wr] = win(h.margin, m.margin);
    const inp = (k, label, unit, step) => `<label class="pf__gin"><span class="pf__lbl">${label}</span><span class="pf__inw"><input class="pf__in" id="pf-g-${k}" type="number" inputmode="decimal" data-ov="${k}" value="${a[k]}" step="${step}"><span class="pf__u">${unit}</span></span></label>`;
    // the retail rent at which the two come out even, by bisection on the reader's own numbers
    let lo = 0, hi = 200;
    for (let i = 0; i < 30; i++) { const mid = (lo + hi) / 2, x = E.marginOf(Object.assign({}, st, { ov: Object.assign({}, st.ov, { retailRent: mid }) }), ctx()); if (x >= h.margin) hi = mid; else lo = mid; }
    const even = Math.ceil(hi);
    return `${pick}
      <p class="pf__note">The ground floor becomes about ${n0(r.sqft)} sq. ft. of retail, and the homes move up. Spokane’s code doesn’t require it here.</p>
      <div class="pf__gins">${inp("retailRent", "Retail rent", "$ a sq. ft. a year", 0.5)}${inp("retailTi", "Fit-out allowance", "$ a sq. ft.", 1)}${inp("retailMonths", "Time to fill", "months", 1)}</div>
      <p class="pf__note">Rent is net: tenants pay taxes, insurance and upkeep. Spokane retail asked about $17 a sq. ft. a year in 2026, $21 downtown (CoStar). Valued at a cap rate one point above apartments.</p>
      <div class="pf__plat"><p class="pf__lbl">Does retail help?</p>${cmpTable(["Homes on the ground floor", "Retail on the ground floor"], [
        ["Homes", n0(other.units), n0(st.units)],
        ["Ground-floor income", `${usd(homeInc)} a year${sm(`${other.units - st.units} more homes`)}`, `${usd(r.noi)} a year${sm(`${n0(r.sqft)} sq. ft. at ${usd(a.retailRent)}, less ${pct(a.retailVac)} empty`)}`],
        ["Extra cost", "–", `${usd(r.cost - r.gross * a.cost)}${sm("fit-out, plus a taller first floor")}`],
        ["Profit on cost", wh, wr]])}
      <p class="pf__note">${m.margin >= h.margin ? `Retail adds about <b>${pct(m.margin - h.margin, 1)}</b> here.` : `Retail costs about <b>${pct(h.margin - m.margin, 1)}</b> here.`} ${even < 200 ? `It comes out even at about <b>${usd(even)} a sq. ft.</b>` : ""}</p></div>`;
  }
  function platHtml(sc) {
    if (sc.type !== "town" || sc.tenure !== "sell" || !D.plat) return "";
    const c = ctx(), L = E.settle(Object.assign({}, sc, { plat: "lots" }), c), K = E.settle(Object.assign({}, sc, { plat: "condo" }), c);
    const l = E.evaluate(L, c), k = E.evaluate(K, c), [wl, wk] = win(l.margin, k.margin);
    const warr = k.wa && k.wa.warranty === "insured" ? `Needs a quote${sm("may use the cheaper insured warranty (RCW 64.90.675(4))")}` : `Full implied warranties${sm("RCW 64.90.670; get a quote")}`;
    return `<div class="pf__plat"><p class="pf__lbl">Their own lots, or condos?</p>
      <p class="pf__note">Townhomes can be sold two ways. The building is the same; the paperwork, the timing and the risk differ.</p>
      ${cmpTable(["On their own lots", "As condos"], [
        ["What buyers get", `The house and the land under it${sm("a unit lot subdivision, plus a small HOA for shared walls and drives")}`, `The home; the land is shared${sm("a condo association owns the rest")}`],
        ["Paperwork", `${usd(l.a.platCost)}${sm("city plat fees, survey and engineering")}`, `${usd(k.legal - (k.a.quote || 0))}${sm(`condo papers and association${k.wa && k.wa.enclosure ? ", plus a building-enclosure inspection" : ""}`)}`],
        ["Time", `+${l.a.platMonths} months${sm("the plat is approved before sales close")}`, "–"],
        ["Warranty and liability", "None extra", warr],
        ["Price", `${usd(l.a.saleHome)} each${sm("Zillow home values")}`, `${usd(k.a.saleHome)} each${sm("Zillow condo values")}`],
        ["Profit on cost", wl, wk]])}
      <p class="pf__note">${l.margin >= k.margin ? "Their own lots win here." : "Condos win here, before a warranty quote."} <button type="button" class="pf__link" data-plat="${sc.plat === "condo" ? "lots" : "condo"}" data-plat-from="${tab}">Show ${sc.plat === "condo" ? "own lots" : "condos"}</button></p></div>`;
  }

  // ---- lots with a building on them (issue 320, step F) ---------------------------------------------
  const landWord = () => (lot && lot.B ? "the property" : "the land");
  const MODES = [["buy", "buying it"], ["own", "already the owner"], ["keep", "keeping the building"]];
  function setMode(k) {
    lot = E.lotMode(lot, k);
    if (k === "own") delete st.ov.land;   // an owner's figure is what the property would sell for: ours, unless they change it
    settle(); WI = null;
  }
  function lotHtml(m) {
    const B = lot && lot.B;
    if (!B) return "";
    const P = lot.base || lot.P, a = m.a, use = B.use ? B.use.toLowerCase() : "";
    const kind = use.includes("single") ? "A house" : use.includes("two-to-four") ? `A building with about ${B.homes} homes` : B.homes >= 5 ? `An apartment building, about ${B.homes} homes` : B.homes ? "A building" : `A building${B.use ? ` (${esc(use)})` : ""}`;
    const what = `${kind}${B.built ? ` built in ${B.built}` : ""}, about ${n0(B.sqft)} sq. ft. by the city’s footprint and height maps.`;
    const figs = [[P.landValue && usd(P.landValue), "assessed land"], B.value != null ? [usd(B.value), `assessed building${B.valueYear ? `, ${B.valueYear}` : ""}`] : [`${n0(B.sqft)} sq. ft.`, "of building, roughly"], ...(B.sale ? [[usd(B.sale.price), `last sale${B.sale.year ? `, ${B.sale.year}` : ""}`]] : [])].filter(([v]) => v).slice(0, 3);
    const modes = `<p class="pf__mode">You are${MODES.map(([k, l]) => ` <button type="button" class="pf__qb${k === lot.mode ? " is-on" : ""}" data-mode="${k}" aria-pressed="${k === lot.mode}">${l}</button>`).join("")}</p>`;
    let ask = "";
    if (lot.mode === "own") {
      const c = m.cash;
      ask = `<p class="pf__note">You won’t pay for the property, but it isn’t free: you could sell it for about <b>${usd(m.land)}</b> instead (<button type="button" class="pf__qb" data-tab-go="a">change</button>). So there are two answers.</p>
        <div class="pf__two"><div><p class="pf__lbl">Counting what you give up</p><b>${pct(m.margin, 1)}</b><p>profit on cost, with the property at ${usd(m.land)}. This is how a lender or buyer would see it.</p></div>
          <div><p class="pf__lbl">On the new cash you put in</p><b>${c && c.margin != null ? pct(c.margin, 1) : "–"}</b><p>${c ? `${c.profit >= 0 ? `${usd(c.profit)} profit` : `a loss of ${usd(-c.profit)}`} on ${usd(c.spend)} of new spending, because the property’s value is already yours.` : ""}</p></div></div>`;
    } else {
      const gap = m.maxLand - m.land;
      const be = m.maxLand > 0 ? `${lot.mode === "keep" ? "Keeping the building, this design" : "This design"} could pay up to <b>${usd(m.maxLand)}</b> for the property${m.clear > 0 ? `, after <b>${usd(m.clear - m.closing)}</b> to clear it` : ""}. At ${usd(m.land)} ${gap >= 0 ? `there’s <b>${usd(gap)}</b> to spare` : `you’d pay <span class="pf__dn">${usd(-gap)} too much</span>`}.`
        : `Even if the property were free, this design falls short of the target${m.clear > 0 ? ` once it pays ${usd(m.clear - m.closing)} to clear the lot` : ""}.`;
      ask = `<div class="pf__pay"><p class="pf__lbl"><label for="pf-pay">What would you pay for the whole property?</label></p>
          <span class="pf__inw"><span class="pf__u">$</span><input class="pf__in pf__in--pay" id="pf-pay" type="number" inputmode="numeric" data-ov="land" value="${Math.round(a.land)}" step="1000"></span>
          <p class="pf__be">${be}</p>
          ${"land" in st.ov ? "" : `<p class="pf__note">We start from ${B.sale && B.sale.year ? `the ${B.sale.year} sale, grown 4% a year, or ${B.total ? "the county’s assessed value" : `the land plus ${usd(D.improved.bldgPerSqFt)} a sq. ft. for the building`} if that’s higher` : B.total ? "the county’s assessed value" : `the assessed land plus ${usd(D.improved.bldgPerSqFt)} a sq. ft. for the building`}. A building that earns rent is never priced as bare land.</p>`}</div>
        ${lot.mode === "keep" ? `<p class="pf__note">The building keeps about ${n0(lot.P.keptSqFt)} sq. ft. of the lot; new homes go on the other ${n0(lot.P.lotSqFt)}. Its rent, about ${usd(a.oldRent)} a month a home, is worth about <b>${usd(m.kept)}</b> to you, counted with the new homes’ value.</p>` : ""}`;
    }
    return `<div class="pf__now"><p class="pf__lbl">On the lot now</p><p class="pf__nows">${what}</p>
      <div class="pf__trio">${figs.map(([v, l]) => `<div><b>${v}</b><span>${l}</span></div>`).join("")}</div></div>${modes}${ask}`;
  }
  function clearHtml(m) {
    if (!lot || !lot.B) return "";
    const a = m.a, B = lot.B, rows = [];
    if (lot.mode !== "own") rows.push(["Closing on the purchase", `${pct(a.closeRate, 1)} of the price`, m.closing]);
    if (lot.mode !== "keep") {
      rows.push(["Tearing down the building", B.sqft ? `${n0(B.sqft)} sq. ft. × ${usd(a.demo / B.sqft)}, hauling included` : "", a.demo]);
      if (a.abate) rows.push(["Asbestos and lead check and removal", B.built ? `Built before ${D.improved.abateBefore}, so we assume some` : `Year built unknown; most older buildings have some`, a.abate]);
      if (B.homes) {
        rows.push(["Helping tenants move", `${B.homes} ${B.homes === 1 ? "home" : "homes"}; empty? Set it to zero in the spreadsheet`, a.reloc]);
        rows.push(["Rent lost once tenants leave", `${a.empty} months × ${usd(a.oldRent)}${B.homes > 1 ? ` × ${B.homes} homes` : ""}`, m.lostRent]);
      }
    }
    if (!rows.length) return "";
    return `<div class="pf__clear"><p class="pf__lbl">Getting the lot ready</p><table class="pf__clr">${rows.map(([l, d, v]) => `<tr><td>${l}${d ? `<small>${d}</small>` : ""}</td><td>${usd(v)}</td></tr>`).join("")}
      ${rows.length > 1 ? `<tr class="pf__clrt"><td>Total</td><td>${usd(m.clear)}</td></tr>` : ""}</table></div>`;
  }

  // ---- step E: Find what pencils ------------------------------------------------------------------
  let FOUND = null, FOUNDKEY = "", FOUNDLIST = [], FANS = null;
  const locks = { units: null, park: null, tenure: null, type: null, prog: null, size: null, floors: null };   // park: null until the reader sets parking, then locked by default
  // Issue 396, PR 5: locks. A locked design choice holds in Find what pencils; a locked number (MLK) also stays put in
  // Make it pencil and when the building type changes. The reader can still type over either; the lock follows.
  const DLK = ["type", "tenure", "prog", "units", "size", "floors"], MLK = new Set();   // MLK: cost, land, soft, price, rate
  const lkOvKey = (k) => (k === "price" ? (st.tenure === "rent" ? "rentHome" : "saleHome") : k);
  const isLocked = (k) => (DLK.includes(k) ? locks[k] != null : k === "park" ? !!parkOn() : MLK.has(k));
  function lockOv() { if (!MLK.size) return {}; const a = A(), o = {}; MLK.forEach((k) => { const key = lkOvKey(k); o[key] = a[key]; }); return o; }   // in the engine's units
  const searchSc = () => Object.assign({}, st, { ov: Object.assign({}, st.ov, lockOv()) });
  const searchLocks = (park) => ({ units: locks.units, park, tenure: locks.tenure, type: locks.type, prog: locks.prog, size: locks.size, floors: locks.floors,
    keep: [...MLK].map(lkOvKey).filter((k) => E.FOLLOW.includes(k)) });
  const syncLocks = () => DLK.forEach((k) => { if (locks[k] != null) locks[k] = st[k]; });   // a locked choice the reader changes stays locked
  function toggleLock(k) {
    if (DLK.includes(k)) locks[k] = locks[k] != null ? null : st[k];
    else if (k === "park") locks.park = !parkOn();
    else if (MLK.has(k)) MLK.delete(k); else MLK.add(k);
  }
  const LOCK_SVG = `<svg class="pf__lki" viewBox="0 0 12 14" aria-hidden="true"><rect x="1" y="6" width="10" height="7.5" rx="1.2"/><path d="M3.2 6V4.2a2.8 2.8 0 0 1 5.6 0V6" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>`;
  const UNLOCK_SVG = `<svg class="pf__lki" viewBox="0 0 12 14" aria-hidden="true"><rect x="1.6" y="6.6" width="8.8" height="6.4" rx="1" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M3.2 6.6V4.2a2.8 2.8 0 0 1 5.6 0" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>`;
  const PEN_SVG = `<svg class="pf__pni" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><circle cx="8" cy="8" r="3.2"/><circle cx="8" cy="8" r="1" fill="currentColor"/></svg>`;
  // Issue 409: a lock is an icon in a row's second action slot, the same everywhere; its name is for screen readers.
  const lockBtn = (k, name) => { const on = isLocked(k);
    return `<button type="button" class="pf__lock pf__ib${on ? " is-on" : ""}" data-lk="${k}" aria-pressed="${on}" aria-label="${on ? "Unlock" : "Lock"} ${esc(name)}" title="${on ? "Locked: Make it pencil, Find what pencils and a new building type leave it alone" : "Lock, so Make it pencil, Find what pencils and a new building type leave it alone"}">${on ? LOCK_SVG : UNLOCK_SVG}</button>`; };
  const SLOT = `<span class="pf__ib" aria-hidden="true"></span>`;   // an empty action slot, so every lock lines up
  // A row that holds a choice rather than a number: its label and note, the control, and the same two action slots.
  const choiceRow = (key, label, note, ctl, lock, wide) => `<div class="pf__nr pf__nr--ch${wide ? " pf__nr--wide" : ""}" data-row="${key}">
      <div class="pf__nrl"><span class="pf__nrt">${label}</span>${note ? `<em>${note}</em>` : ""}</div>
      ${ctl ? `<div class="pf__nrc">${ctl}</div>` : ""}<span class="pf__nra">${SLOT}${lock || SLOT}</span></div>`;
  const parkOn = () => (locks.park == null ? E.parking(st, ctx()).set : locks.park);
  const foundKey = () => JSON.stringify([lot && lot.P.id, lot && lot.mode, lot && lot.B && lot.B.total, st.ov, st.park, locks, parkOn(), [...MLK], MLK.size ? [st.type, st.tenure, lockOv()] : 0]);
  function found() {
    const parkLocked = parkOn(), key = foundKey();
    if (key !== FOUNDKEY) {
      FOUNDLIST = E.search(searchSc(), ctx(), searchLocks(parkLocked)); FOUND = E.pick(FOUNDLIST, ctx()); FOUNDKEY = key;
      FANS = AN ? AN.run(searchSc(), ctx(), searchLocks(parkLocked), POLICY, FOUNDLIST) : null;
    }
    return { r: FOUND, parkLocked, ans: FANS };
  }
  // Session 6: the answer in one sentence, its one reason and one alternative; "Why" opens income, land, checks and data dates.
  const SRC = { sales: "County sales", mortgage: "Mortgage rate", income: "Incomes", uw: "UW rent survey", rates: "Loan rates", market: "Zillow",
    growth: "Rent growth", evidence: "Evidence", limits: "Rent limits", utilities: "Utility allowances" };
  const when = (v) => (/^\d{4}-\d\d-\d\d$/.test(v) ? dayName(v) : /^\d{4}-\d\d$/.test(v) ? monthName(v) : v);
  let WHY = false;   // "Why" open: its figures are worked out only then
  function whyHtml(a) {
    const d = AN.details(a, ctx()), CHK = { fit: "fits the lot", return: "return", market: "market", financing: "financing", resilience: "holds up if things go badly" };
    const ch = (s) => Object.entries(d.checks || {}).filter(([, v]) => v === s).map(([k]) => CHK[k]).join(", ");
    const checks = [["Passes", ch("pass")], ["Fails", ch("fail")], ["Depends on a condition", ch("condition")]].filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`).join(". ");
    const dates = Object.entries(d.dates || {}).filter(([, v]) => v).map(([k, v]) => `${SRC[k] || k} ${v === "missing" ? "missing" : v.startsWith("expired ") ? `expired (${when(v.slice(8))})` : when(v)}`).join(" · ");
    return `${d.income ? `<li>Income: ${usd(d.income.value)} ${d.income.units === "$/home" ? "a home" : "a month, collected"}</li>` : ""}
        ${d.maxLand != null ? `<li>Most it could pay for land: ${d.maxLand > 0 ? usd(d.maxLand) : "nothing"}</li>` : ""}
        ${a.downside != null ? `<li>If things go badly: ${minus(pct(a.downside, 1))} profit on cost</li>` : ""}
        ${checks ? `<li>${esc(checks)}.</li>` : ""}
        ${dates ? `<li>Data: ${esc(dates)}</li>` : ""}
        <li>Version: ${esc(AN.POLICIES[a.policy])}</li>`;
  }
  function oneHtml(a) {
    if (!a || a.status === "no fit") return "";
    return `<div class="pf__one" data-answer="${esc(a.policy)}">
      ${a.policy !== AN.DEFAULT ? `<p class="pf__mlp"><span class="pf__flag">Preview.</span> A ranking that is not live yet (${esc(AN.POLICIES[a.policy])}); the box above is today’s pick.</p>` : ""}
      <p class="pf__mlp"><b>${esc(a.label === "pick" ? "Pick" : a.label === "conditional" ? "Conditional" : "Closest miss")}:</b> ${esc(AN.describe(a.design, SNAP))}. ${esc(AN.say(a, SNAP))}</p>
      <p class="pf__mlp">${esc(AN.reason(a))}.${a.alternative ? ` Alternative: ${esc(AN.describe(a.alternative, SNAP))}.` : ""}</p>
      <details class="pf__why"${WHY ? " open" : ""}><summary>Why</summary><ul>${WHY ? whyHtml(a) : ""}</ul></details></div>`;
  }
  let FCHIP = null;   // the Find chip whose menu is open
  function findHtml() {
    settle();
    const { r, parkLocked, ans } = found(), goal = target(), k = E.parking(st, ctx()), a = A();
    if (!r) return `<p class="pf__no">Nothing this lot allows could be tested.</p>`;
    const b = r.best, bm = E.evaluate(b.scenario, ctx());
    const lk = (on) => (on ? ` <span class="pf__lk">(locked)</span>` : "");
    // Issue 396, PR 6: the search's settings as a row of chips; each opens a small menu under the row (FCHIP: which one).
    const pk = st.type === "town" ? "yours" : st.park.count != null ? `${st.park.count} spaces` : `${perTxt(st.park.per)} a home`;
    const chips = [
      ["units", "Homes", locks.units ? `exactly ${n0(locks.units)}` : "any", !!locks.units, [["any", "Any number", !locks.units], ["fix", `Exactly ${n0(locks.units || st.units)}`, !!locks.units]]],
      k.set ? ["park", "Parking", parkLocked ? pk : "any", parkLocked, [["any", "Any parking", !parkLocked], ["fix", `Yours: ${pk}`, parkLocked]]] : null,
      ["tenure", "Rent or sell", locks.tenure === "rent" ? "rent only" : locks.tenure === "sell" ? "sell only" : "either", !!locks.tenure, [["any", "Either", !locks.tenure], ["rent", "Rent only", locks.tenure === "rent"], ["sell", "Sell only", locks.tenure === "sell"]]],
      ["margin", "Target", pct(goal), false, null],
      ["land", landWord() === "the land" ? "Land" : "Property", usd(a.land), false, null],
    ].filter(Boolean);
    const open = chips.find((c) => c[0] === FCHIP);
    const menu = !open ? "" : open[4] ? `<div class="pf__fmenu" role="group" aria-label="${open[1]}">${open[4].map(([v, l, on]) => `<button type="button" class="pf__chip${on ? " is-on" : ""}" aria-pressed="${on}" data-fset="${open[0]}:${v}">${esc(l)}</button>`).join("")}</div>`
      : `<div class="pf__fmenu"><label for="pf-f-${open[0]}">${open[0] === "margin" ? "Profit needed, % of cost" : `What the ${landWord().replace("the ", "")} costs, $`}</label>
        <input class="pf__in" id="pf-f-${open[0]}" type="number" inputmode="decimal" data-ov="${open[0]}" value="${open[0] === "margin" ? +(goal * 100).toFixed(2) : Math.round(a.land)}" step="${open[0] === "margin" ? 1 : 10000}" min="0"></div>`;
    const q = `<div class="pf__q"><div class="pf__fchips" role="group" aria-label="Search settings">${chips.map(([key, l, v, on]) => `<button type="button" class="pf__fchip${on ? " is-lk" : ""}" data-fchip="${key}" aria-expanded="${FCHIP === key}">${l}: <b>${esc(v)}</b>${on ? LOCK_SVG : ""}</button>`).join("")}
      ${k.set ? "" : `<button type="button" class="pf__fchip" data-tab-go="p">Parking: none set</button>`}</div>
      ${menu}<p class="pf__fn">Best of ${r.tested} designs tested.</p></div>
      ${heldHtml()}`;
    const alt = (lbl, o, note, i) => {
      const d = describe(o);
      return `<div class="pf__alt"><p class="pf__lbl">${lbl}</p><div><p class="pf__altn">${esc(d.head)}</p><p class="pf__altd">${esc(d.rest)}. ${note}</p></div>
        <div class="pf__altv"><b>${pct(o.margin, 1)}</b><span>${o.cond ? "before insurance" : ""}</span></div>
        <p class="pf__altgo"><button type="button" class="pf__link" data-show="${i}">Show it</button><button type="button" class="pf__link" data-pin-opt="${i}">Pin</button></p></div>`;
    };
    const shortBy = (o) => o.margin < goal ? ` About ${usd((goal - o.margin) * o.tdc)} short of the target.` : "";
    const cm = r.cond && E.compare(r.cond.scenario, ctx());
    return `${lotHtml(bm)}${q}
      ${answerHtml(b.scenario, bm, "Best fit", whyLeads(b, r.runner))}${oneHtml(ans)}${staleHtml()}
      ${clearHtml(bm)}
      <div class="pf__acts"><button type="button" class="pf__btn" data-show="best">Edit this building</button><button type="button" class="pf__link" data-pin-opt="best">Pin to compare</button><button type="button" class="pf__link" data-math="best">Spreadsheet</button></div>
      <div class="pf__alts">
        ${r.runner ? alt("Runner-up", r.runner, `The same kind of building, done another way.${shortBy(r.runner)}`, "runner") : ""}
        ${r.other ? alt("Something different", r.other, `Done in ${E.evaluate(r.other.scenario, ctx()).P0 + E.evaluate(r.other.scenario, ctx()).C + E.evaluate(r.other.scenario, ctx()).L} months.${shortBy(r.other)}`, "other") : ""}
        ${r.cond ? alt(r.cond.cond === "lihtc" ? "Could do better, with tax credits" : r.cond.cond === "p2p" ? "Could do better, with Parking 2 People" : "Could do better, if insurable", r.cond, r.cond.cond !== "condo" ? COND[r.cond.cond][1]
          : `<span class="pf__flag">Needs a warranty quote.</span> ${cm.ceiling > 0 ? `It could spend up to ${usd(cm.ceiling)} on insurance and still make ${pct(goal)}.` : ""}`, "cond") : ""}
      </div>
      ${adv() ? `<div class="pf__ex" data-ex>${exHtml()}</div><div class="pf__ml" data-ml aria-live="polite">${mlHtml(mlRun())}</div>` : ""}
      <p class="atlas__fine">The range tests each design with building costs 10% higher, rents or prices 5% lower and three months’ delay, and with the reverse. These are tests, not odds. Placeholder figures are labeled in the spreadsheet.</p>`;
  }

  // ---- issue 329, step 4: Explore more designs (Advanced; opt-in) ---------------------------------------------
  // The wider search runs in a worker (proforma/explore.js) and never replaces the quick answer above: it adds the
  // best design it found, if better, and the tradeoff between more homes and more profit. A change of lot, lock or
  // number makes a run stale: it is stopped and the button comes back. Without workers it runs here, once.
  let EX = null, EXJOB = 0, WK = null;
  const exStop = () => { EXJOB++; if (WK) { WK.terminate(); WK = null; } };
  function exRun() {
    const { parkLocked } = found(), c = ctx(), key = FOUNDKEY, id = ++EXJOB;
    if (WK) { WK.terminate(); WK = null; }
    const L = searchLocks(parkLocked), sc0 = searchSc();
    const finish = (res, err) => { if (id !== EXJOB) return;
      if (res && AN && res.snap && res.snap !== AN.snapKey(c.snap)) { res = null; err = "it used different data"; }   // never mix in another snapshot's result
      EX = { key, busy: false, res, err }; if (WK) { WK.terminate(); WK = null; } draw(); };
    const here = () => setTimeout(() => { try { const X = E.explore(sc0, c, L, { quick: FOUNDLIST }); finish({ best: X.best, quickBest: X.quickBest, frontier: X.frontier, counts: X.counts, goal: X.goal }); } catch (e) { finish(null, String(e.message || e)); } }, 0);
    EX = { key, busy: true, f: 0 };
    try {
      WK = new Worker("/proforma/explore.js");
      WK.onmessage = (e) => { const d = e.data; if (d.id !== id) return; if (d.progress != null) { EX.f = d.progress; paintEx(); } else finish(d.done, d.error); };
      WK.onerror = (e) => { e.preventDefault(); if (WK) WK.terminate(); WK = null; if (id === EXJOB) here(); };
      WK.postMessage({ id, sc: JSON.parse(JSON.stringify(sc0)), snap: c.snap, site: c.site, locks: L, quick: FOUNDLIST, policy: POLICY });
    } catch (e) { WK = null; here(); }
  }
  function paintEx() { const el = card && card.querySelector("[data-ex] [data-exf]"); if (el && EX) el.textContent = `${Math.round(EX.f * 100)}%`; }
  function exHtml() {
    if (EX && EX.key !== FOUNDKEY) { if (EX.busy) exStop(); EX = null; }
    const intro = `<h3 class="pf__mlh">Explore more designs</h3>`;
    if (!EX) return `${intro}<p class="pf__mlp">Tries every floor count, home sizes in 50 sq. ft. steps, fewer homes than the lot holds, and every parking and program choice. It takes a few seconds and keeps your locks.</p>
      <p><button type="button" class="pf__btn" data-explore>Explore more designs</button></p>`;
    if (EX.busy) return `${intro}<p class="pf__mlwait" role="status">Exploring… <span data-exf>${Math.round(EX.f * 100)}%</span> <button type="button" class="pf__link" data-explore-stop>Stop</button></p>`;
    if (EX.err || !EX.res) return `${intro}<p class="pf__mlp">This search couldn’t finish here${EX.err ? ` (${esc(EX.err)})` : ""}. The answer above stands. <button type="button" class="pf__link" data-explore>Try again</button></p>`;
    const R = EX.res, C = R.counts, b = R.best, q = R.quickBest, better = b && (!q || b.margin > q.margin + 1e-9);
    const head = `<p class="pf__mlp">Tested <b>${n0(C.layouts)}</b> building layouts (${n0(C.priced)} priced versions); ${n0(C.hits)} ${C.hits === 1 ? "meets" : "meet"} your ${pc(R.goal)} target as expected.</p>`;
    const best = !b ? `<p class="pf__mlp">None of them can be built and priced here.</p>`
      : better ? `<div class="pf__alts"><div class="pf__alt"><p class="pf__lbl">Best explored</p><div><p class="pf__altn">${esc(describe(b).head)}</p><p class="pf__altd">${esc(describe(b).rest)}. ${q ? `${((b.margin - q.margin) * 100).toFixed(1)} points above the best fit.` : ""}</p></div>
          <div class="pf__altv"><b>${pct(b.margin, 1)}</b></div><p class="pf__altgo"><button type="button" class="pf__link" data-show="xbest">Show it</button><button type="button" class="pf__link" data-pin-opt="xbest">Pin</button></p></div></div>`
      : `<p class="pf__mlp">None beat the best fit above.</p>`;
    const F = R.frontier || [];
    const trade = F.length > 1 ? `<p class="pf__lbl">More homes, or more profit</p><table class="pf__mlt"><thead><tr><th scope="col">Design</th><th scope="col">Homes</th><th scope="col">Profit on cost</th><th scope="col"><span class="visually-hidden">Load</span></th></tr></thead><tbody>
        ${F.map((o, i) => `<tr><td>${esc(describe(o).head)}<span>${esc(describe(o).rest)}</span></td><td>${n0(o.units)}</td><td>${pct(o.margin, 1)}</td><td><button type="button" class="pf__link" data-show="xf${i}">Show it</button></td></tr>`).join("")}</tbody></table>
        <p class="atlas__fine">Each is the most profitable design found that suits local demand with at least that many homes. Fewer homes never earns more than the row above.</p>` : "";
    return `${intro}${head}${best}${trade}`;
  }

  // ---- issue 329: the futures test and what it means; what moves it most; named scenarios (Advanced only) ----------
  // Up to six designs (the best fit, runner-up, something different, pins, then the next best the search found) each
  // face the same 1,000 futures, a slice at a time so the card stays responsive. The card says what the result means
  // in words; the numbers sit behind "See all designs tested". A test of the numbers, never the odds of getting built.
  let ML = null, MLJOB = 0;
  const pc = (v, d) => pct(v, d).replace("-", "−");
  const optKey = (o) => JSON.stringify([o.id, o.tenure, o.prog, o.units, o.size, o.floors, o.spaces, o.where, o.ground, o.plat]);
  function shortList() {   // designs that fit local demand (issue 329, 5b), up to six; the best set aside comes back too
    const out = [], aside = [], seen = new Set(), c = ctx();
    const add = (o) => {
      if (!o || o.short || o.cond || out.length >= 6 || seen.has(optKey(o))) return;
      seen.add(optKey(o));
      const d = E.demand(o.scenario, c), x = Object.assign({}, o, { demand: d });
      (d.miss ? aside : out).push(x);
    };
    if (!FOUND) return { list: out, aside };
    [FOUND.best, FOUND.runner, FOUND.other].forEach(add);
    PINS.filter((p) => p.mode === lot.mode && !E.cond(p.sc)).forEach((p) => { const m = E.evaluate(p.sc, c); if (!m.pk.short) add(Object.assign(asOpt(p.sc, m), { margin: m.margin, mix: p.sc.mix || null, scenario: p.sc })); });
    FOUNDLIST.forEach(add);
    if (FOUND.aside && !aside.some((x) => optKey(x) === optKey(FOUND.aside))) aside.push(FOUND.aside);   // the pick passed it over (issue 381)
    return { list: out, aside: aside.sort((x, y) => y.margin - x.margin) };
  }
  function mlRun() {
    const { list, aside } = shortList(), key = JSON.stringify([FOUNDKEY, list.map(optKey), aside.length]);
    if (ML && ML.key === key) return ML;
    if (!list.length) { ML = { key, busy: false, rows: [], aside, n: 0 }; return ML; }
    const job = ++MLJOB, c = ctx(), ds = E.draws(c, undefined, undefined, st.ov), acc = list.map((o) => E.simStart(o.scenario, c));
    ML = { key, busy: true, done: 0, total: ds.length * list.length, size: list.length };
    let i = 0, from = 0;
    const step = () => {
      if (job !== MLJOB) return;   // the lot, a lock or a number changed: this run is stale
      const t0 = performance.now();
      while (i < acc.length && performance.now() - t0 < 25) { E.simRun(acc[i], c, ds, from, from + 20); from += 20; if (from >= ds.length) { i++; from = 0; } }
      if (i < acc.length) { ML.done = i * ds.length + from; paintMl(); setTimeout(step, 0); return; }
      ML = Object.assign(E.order(acc.map((a, j) => Object.assign({ o: list[j] }, E.simEnd(a))), ds.length), { key, busy: false, aside });
      paintMl();
    };
    setTimeout(step, 0);
    return ML;
  }
  function paintMl() { const el = card && card.querySelector("[data-ml]"); if (el && tab === "f") el.innerHTML = mlHtml(ML); mlBusy(); }
  function mlBusy() { const el = card && card.querySelector("[data-ml]"); if (el) el.setAttribute("aria-busy", String(!!(ML && ML.busy))); }   // a screen reader waits for the result
  const theName = (o) => { const h = describe(o).head + (o.mix && o.demand && o.demand.beds && localLike(o) ? ", mixed like the homes renters live in nearby" : ""); return h.startsWith("A ") ? `the ${h.slice(2)}` : `the ${h}`; };
  const localLike = (o) => { const L = E.localMix(ctx(), o.units); return L && o.mix && L.every((v, i) => v === o.mix[i]); };
  const BED1 = ["studio", "one-bedroom", "two-bedroom", "three-bedroom"], BEDN = ["studios", "one-beds", "two-beds", "three-beds"];
  const shr = (x) => `${Math.round(x * 100)}%`;
  function demandRows(d, o) {   // the four checks, in words; a check without its data doesn't show
    const icon = { ok: ["✓", "is-ok", "fits"], watch: ["!", "is-watch", "worth a look"], miss: ["✕", "is-miss", "set aside"] }, rows = [];
    const rent = o.tenure === "rent", list = (n) => n.map((v, i) => (v ? `${n0(v)} ${v === 1 ? BED1[i].replace("one-bedroom", "one-bed").replace("two-bedroom", "two-bed").replace("three-bedroom", "three-bed") : BEDN[i]}` : "")).filter(Boolean);
    if (d.beds) { const b = d.beds, l = list(b.mix);
      rows.push([b.s, "Bedrooms", `${l.length > 1 ? `${l.slice(0, -1).join(", ")} and ${l[l.length - 1]}` : l[0]}. Renter homes nearby: ${shr(b.renters[0])} studios, ${shr(b.renters[1])} one-beds, ${shr(b.renters[2])} two-beds, ${shr(b.renters[3])} three or more.`]); }
    if (d.price) { const p = d.price;
      rows.push([p.s, rent ? "Rent" : "Price", `${rent ? `About $${n0(p.asks)} a month` : `About ${usd(p.asks)} a home`}, ${Math.abs(p.gap) < 0.05 ? "in line with" : `${shr(Math.abs(p.gap))} ${p.gap > 0 ? "above" : "below"}`} similar homes nearby (${rent ? `$${n0(p.nearby)}` : usd(p.nearby)}).`]); }
    if (d.park) { const k = d.park, street = Math.max(0, Math.round(k.cars - k.have));
      rows.push([k.s, "Parking", `${k.have ? `${n0(k.have)} ${k.have === 1 ? "space" : "spaces"}` : "No spaces"}. ${rent ? "Renters" : "Owners"} here have about ${k.perHome.toFixed(1)} cars a home${street ? `, so about ${n0(street)} would park on the street` : ""}.`]); }
    if (d.market) { const q = d.market;
      rows.push([q.s, "Room in the market", `${q.pipeline ? `About ${n0(q.pipeline)} homes are already coming in ZIP code ${q.zip}` : `Few homes are coming in ZIP code ${q.zip}`}; with these, ${shr(q.share)} of its ${q.who === "renter" ? "renter households" : "households"}.`]); }
    return rows.length ? `<p class="pf__mlsub">Does it fit what ${rent ? "renters" : "buyers"} here want?</p><ul class="pf__dm">${rows.map(([s, h, t]) => `<li><span class="pf__dmi ${icon[s][1]}" role="img" aria-label="${icon[s][2]}">${icon[s][0]}</span><b>${h}</b><span>${t}</span></li>`).join("")}</ul>` : "";
  }
  function asideHtml(x, L) {   // the best design set aside, if it looks better on paper, and why
    if (!x || (L && x.margin <= L.o.margin)) return "";
    const d = x.demand, why = d.beds && d.beds.s === "miss" ? `only about ${shr(d.beds.renters[d.beds.top])} of renter homes nearby are ${BEDN[d.beds.top].replace("one-beds", "one-bedrooms").replace("two-beds", "two-bedrooms").replace("three-beds", "three or more bedrooms")}, so they would likely fill slowly`
      : d.park && d.park.plan ? `it has ${d.park.have ? `only ${n0(d.park.have)} ${d.park.have === 1 ? "space" : "spaces"}` : "no parking"}, and the market-rate apartment plans we’ve read outside downtown all had more than ${Math.round(d.park.plan * 100) / 100} a home`
      : d.park && d.park.s === "miss" ? `${x.tenure === "rent" ? "renters" : "owners"} nearby keep about ${d.park.perHome.toFixed(1)} cars a home and it has ${d.park.have ? `only ${n0(d.park.have)} ${d.park.have === 1 ? "space" : "spaces"}` : "no parking"}`
      : d.market && d.market.s === "miss" ? `the homes already coming in ZIP code ${d.market.zip} would be ${shr(d.market.share)} of its ${d.market.who === "renter" ? "renter households" : "households"} with these`
      : d.price ? `${x.units === 1 ? "it asks" : "they ask"} ${shr(Math.abs(d.price.gap))} more than similar homes nearby` : "it misses local demand";
    return `<div class="pf__aside"><b>Set aside:</b> ${theName(x)} ${L ? `look${x.units === 1 ? "s" : ""} better on paper (${pc(x.margin, 1)} against ${pc(L.o.margin, 1)} profit on cost)` : `would ${x.margin >= A().margin ? "meet your target" : "come closest"} on paper (${pc(x.margin, 1)})`}, but ${why}.</div>`;
  }
  function mlHtml(R) {
    const head = `<h3 class="pf__mlh">Most likely to pencil</h3>`;
    if (!R) return "";
    if (R.busy) return `${head}<p class="pf__mlwait">Testing ${R.size} ${R.size === 1 ? "design" : "designs"} in 1,000 possible futures… ${Math.round(R.done / R.total * 100)}%</p>`;
    if (!R.rows.length) return R.aside.length ? `${head}<p class="pf__mlv"><b>Nothing fits local demand.</b> Every design we tested here clearly misses what people nearby rent or buy.</p>${asideHtml(R.aside[0], null)}` : "";
    const L = R.likely, T = R.top, n = R.n, goal = L.goal, sc = L.o.scenario, p = L.met / n, mid = n - L.met - L.lost;
    const [word, gist] = p >= 0.8 ? ["A solid bet.", "meets your target in most of the futures we tested"] : p >= 0.5 ? ["More likely than not.", "meets your target in more than half the futures we tested"]
      : p >= 0.2 ? ["Possible, but risky.", "meets your target in some futures, and misses in more"] : p >= 0.05 ? ["A stretch.", "meets your target only if most things go its way"]
      : L.met ? ["A long shot.", "meets your target only if nearly everything goes right"] : ["Doesn’t pencil.", L.lost > n / 2 ? "lose money in most of the futures we tested" : "didn’t meet your target in any future we tested"];
    const of10 = (k) => { const x = Math.round(k / n * 10); return x === 0 ? (k ? (k / n < 0.03 ? `rarely (${k} in ${n0(n)})` : "fewer than 1 in 10") : "never") : x === 10 ? (k === n ? "always" : "more than 9 in 10") : `about ${x} in 10`; };
    const cap = (t) => t[0].toUpperCase() + t.slice(1);
    const f = E.flip(sc, ctx()), what = sc.tenure === "rent" ? "rents" : "sale prices", need = [];
    if (f.price != null) need.push(`${what} about ${Math.round(Math.abs(f.price) * 100)}% ${f.price > 0 ? "above" : "below"} today’s`);
    if (f.cost != null) need.push(`building costs about ${Math.round(Math.abs(f.cost) * 100)}% ${f.cost < 0 ? "lower" : "higher"}`);
    const hinge = !need.length ? "" : f.meets ? `It stops meeting the target if ${need.join(", or ")}.` : `To meet it as things stand, it needs ${need.join(", or ")}.`;
    const next = R.rows.find((y) => y !== L && describe(y.o).head !== describe(L.o).head);
    const others = T !== L && T.o.margin > L.o.margin ? `${cap(theName(T.o))} earns more as expected (${pc(T.o.margin, 1)} on cost), but meets the target less often: in ${n0(T.met)} of ${n0(n)} futures.`
      : next ? (next.met === 0 && L.met === 0 ? "None of the other designs we tested does better." : `Next best: ${theName(next.o)}, which meets it in ${n0(next.met)} of ${n0(n)} futures.`) : "";
    const big = L.o.units >= 5, od = SNAP.ev && SNAP.ev[big ? "odds.built.large" : "odds.built.small"];
    const seg = (k, c) => (k ? `<i class="pf__ml${c}" style="flex:${k}"></i>` : "");
    const sub = (o) => `${n0(o.size)} sq. ft., ${o.floors} floors${o.spaces ? `, ${n0(o.spaces)} parking` : ""}`;
    return `${head}
      <p class="pf__mlv"><b>${word}</b> ${cap(theName(L.o))}${describe(L.o).head.includes(",") ? "," : ""} ${L.o.units === 1 ? "is" : "are"} the best bet on this lot${R.aside.length ? " that fits local demand" : ""}${p >= 0.5 ? ", and" : ", but"} ${L.o.units === 1 ? "it" : "they"} ${L.o.units === 1 ? gist.replace(/^lose /, "loses ") : gist.replace(/^meets/, "meet")}.</p>
      <div class="pf__mlbar" role="img" aria-label="Of ${n0(n)} futures: meets the target in ${L.met}, makes money below the target in ${mid}, loses money in ${L.lost}">${seg(L.met, "m")}${seg(mid, "b")}${seg(L.lost, "x")}</div>
      <p class="pf__mlkey"><span><i class="pf__mlm"></i>Meets your ${pc(goal)} target: ${of10(L.met)}</span><span><i class="pf__mlb"></i>Makes money, but less: ${of10(mid)}</span><span><i class="pf__mlx"></i>Loses money: ${of10(L.lost)}</span></p>
      ${L.o.demand ? demandRows(L.o.demand, L.o) : ""}
      ${asideHtml(R.aside[0], L)}
      ${hinge || others ? `<p class="pf__mlp">${hinge} ${others}</p>` : ""}
      ${od && od.value != null ? `<p class="pf__mlp">For scale: <b>${pc(od.value)}</b> of Spokane projects of ${big ? "5 or more" : "2 to 4"} homes that filed for a building permit since ${(od.years || [2020])[0]} got built.</p>` : ""}
      <p class="atlas__fine">We ran each design through ${n0(n)} possible futures, with building costs, ${what}, timing and loan rates each moving within a likely range (<button type="button" class="pf__link" data-tab-go="a">see the ranges</button>). Designs that clearly miss what people here rent or buy are set aside first. A test of the numbers, not the odds of getting built.</p>
      <details class="pf__fold" data-fold="ml-all"${OPEN.has("ml-all") ? " open" : ""}><summary><span class="pf__ft">See all ${R.rows.length} designs tested</span></summary><div class="pf__fb">
        <table class="pf__mlt"><thead><tr><th scope="col">Design</th><th scope="col">Met target</th><th scope="col">Lost money</th><th scope="col">Typical</th></tr></thead><tbody>
        ${R.rows.map((y) => `<tr><td>${esc(describe(y.o).head)}<span>${sub(y.o)}</span></td><td>${n0(y.met)}</td><td>${n0(y.lost)}</td><td>${pc(y.p50, 1)}</td></tr>`).join("")}</tbody></table>
        <p class="atlas__fine">Of ${n0(n)} futures each. Typical is the middle result, profit on cost.</p></div></details>`;
  }
  // What moves it most: each driver to the ends of its range, one at a time. Each end is a button that tries it.
  let TRY = [];
  const DRV_NAME = { cost: () => "Building cost", price: (sc) => (sc.tenure === "rent" ? "Rents" : "Sale prices"), build: () => "Construction time", lease: (sc) => (sc.tenure === "rent" ? "Lease-up" : "Sales pace"), rate: () => "Loan rates", cap: () => "Cap rate" };
  const rangeTxt = ([, kind, lo, hi]) => (kind === "factor" ? `${pc(lo)} to +${pc(hi)}` : kind === "months" ? `${lo} to +${hi} months` : `${(lo * 100).toFixed(2).replace(/\.?0+$/, "")} to +${(hi * 100).toFixed(2).replace(/\.?0+$/, "")} points`).replace(/^-/, "−");
  function movesHtml() {
    const c = ctx(), w = E.swings(st, c).slice(0, 5), U = E.unc(c, st.ov, st), goal = A().margin;
    if (!w.length) return "";
    const base = w[0].base, v = w.flatMap((x) => [x.low.margin, x.high.margin]).concat([goal, base]);
    const lo = Math.floor(Math.min(...v) * 10) / 10, hi = Math.ceil(Math.max(...v) * 10) / 10, x = (t) => `${((t - lo) / (hi - lo) * 100).toFixed(2)}%`;
    const ticks = []; for (let t = lo; t <= hi + 1e-9; t += (hi - lo) > 0.6 ? 0.2 : 0.1) ticks.push(Math.round(t * 10) / 10);
    const nm = (d) => DRV_NAME[d.key](st);
    const rows = w.map((d) => {
      const worse = d.low.margin <= d.high.margin ? d.low : d.high, better = worse === d.low ? d.high : d.low, iw = TRY.push(worse.ov) - 1, ib = TRY.push(better.ov) - 1;
      return `<div class="pf__mvl">${nm(d)}<small>${rangeTxt(U.drivers.find((u) => u[0] === d.key))}</small></div><div class="pf__mvb">
        <button type="button" class="pf__mvx" style="left:${x(worse.margin)};width:calc(${x(base)} - ${x(worse.margin)})" data-try-ov="${iw}" aria-label="${nm(d)} at worst: ${pc(worse.margin, 1)}. Try it"></button>
        <button type="button" class="pf__mvg" style="left:${x(base)};width:calc(${x(better.margin)} - ${x(base)})" data-try-ov="${ib}" aria-label="${nm(d)} at best: ${pc(better.margin, 1)}. Try it"></button>
        <i class="pf__mvbase" style="left:${x(base)}"></i><i class="pf__mvgoal" style="left:${x(goal)}"></i></div>`;
    }).join("");
    const t0 = w[0], t1 = w[1];
    return `<div class="pf__mv"><p class="pf__lbl">What moves it most</p>
      <p class="pf__mvp">${t1 ? `${nm(t0)} and ${nm(t1).toLowerCase()} matter most: across their likely ranges, they move profit on cost by about <b>${Math.round(t0.swing * 100)}</b> and <b>${Math.round(t1.swing * 100)}</b> points.` : `${nm(t0)} matters most.`}</p>
      <div class="pf__mvt">${rows}<div></div><div class="pf__mvax" aria-hidden="true">${ticks.map((t, i) => `<span style="left:${x(t)}${i === 0 ? ";transform:none" : i === ticks.length - 1 ? ";transform:translateX(-100%)" : ""}">${pc(t)}</span>`).join("")}</div></div>
      <p class="atlas__fine">Each bar moves one number to the ends of its range, the rest held; red is worse, green better. The line is today’s ${pc(base, 1)}, the dashes your ${pc(goal)} target. Click a bar to try it.</p></div>`;
  }
  // Which ranges Spokane's record measures (issue 336: 10th to 90th percentile between filing and opening), and which are ours.
  function rangesSay(U) {
    const ms = Object.entries(U.from || {}).filter(([, f]) => f.startsWith("range.")).map(([k]) => DRV_NAME[k](st).toLowerCase());
    const and = (xs) => (xs.length < 3 ? xs.join(" and ") : `${xs.slice(0, -1).join(", ")}, and ${xs[xs.length - 1]}`);
    return ms.length ? `The ranges for ${and(ms)} are what Spokane’s record shows between filing and opening (the middle 80%); the rest are illustrative` : "The ranges are illustrative until Spokane’s record measures them";
  }
  // Named scenarios: linked changes, each driver at an end of its range; each reruns the whole model.
  const SCN = [["downturn", "Downturn"], ["upturn", "Upturn"], ["slow", "Slow sales"], ["rates", "Rate shock"]];
  function scenHtml(m) {
    const c = ctx(), goal = m.a.margin, U = E.unc(c, st.ov, st), what = (k) => Object.entries(U.scenarios[k]).filter(([, d]) => d).map(([d, v]) => {
      const kind = E.UKIND[d], nm = DRV_NAME[d](st).toLowerCase();
      return kind === "factor" ? `${nm} ${v > 0 ? "+" : "−"}${pc(Math.abs(v))}` : kind === "months" ? `${nm} ${v > 0 ? "+" : "−"}${Math.abs(v)} months` : `${nm} ${v > 0 ? "+" : "−"}${+(Math.abs(v) * 100).toFixed(2)} ${Math.abs(v) === 0.01 ? "point" : "points"}`;
    }).join(", ");
    const word = (x) => (x.profit < 0 ? `<span class="pf__dn">loses money</span>` : x.margin >= goal ? "meets the target" : "below the target");
    const rows = SCN.map(([k, l]) => { const s = E.scenario(st, c, k), i = TRY.push(s.ov) - 1;
      return `<tr><th scope="row"><b>${l}</b><span>${what(k)}</span></th><td><b>${pc(s.m.margin, 1)}</b></td><td>${word(s.m)}</td><td><button type="button" class="pf__link" data-try-ov="${i}">Try it</button></td></tr>`; }).join("");
    return `<table class="pf__scn"><thead><tr><th scope="col">Scenario</th><th scope="col">Profit on cost</th><th scope="col"></th><th></th></tr></thead><tbody>
      <tr class="is-base"><th scope="row"><b>Today’s numbers</b></th><td><b>${pc(m.margin, 1)}</b></td><td>${word(m)}</td><td></td></tr>${rows}</tbody></table>
      <p class="atlas__fine">A downturn takes every number to the bad end of its range at once; an upturn, the good end. Each reruns the whole model: fees, interest and value. ${rangesSay(U)}; change them in the <button type="button" class="pf__link" data-tab-go="a">spreadsheet</button>.</p>`;
  }

  // ---- step E: what if, and pinned designs to compare -------------------------------------------
  let WI = null;   // the what-if the reader is looking at
  const WHATIF = [
    ["cost", "Costs rise 10%", (sc, a) => ({ ov: { cost: a.cost * 1.1 } })],
    ["lease", "Lease-up or sales take 6 months longer", (sc, a) => ({ ov: { lease: a.lease + 6 } })],
    ["fewer", "Fewer homes", (sc) => ({ units: Math.max(bounds().units[0], Math.round(sc.units * 0.8)) })],
    ["rate", "Rates rise a point", (sc, a) => ({ ov: { rate: a.rate + 0.01, perm: (a.perm || 0) + 0.01 } })],
    ["price", "Rents or prices 5% lower", (sc, a) => ({ ov: sc.tenure === "rent" ? { rentHome: a.rentHome * 0.95 } : { saleHome: a.saleHome * 0.95 } })],
  ];
  const wiScenario = (key) => {
    const w = WHATIF.find((x) => x[0] === key), ch = w[2](st, A());
    return E.settle(Object.assign({}, st, ch.units ? { units: ch.units } : {}, { ov: Object.assign({}, st.ov, ch.ov || {}), park: Object.assign({}, st.park) }), ctx());
  };
  function whatIfHtml(m) {
    const opts = WHATIF.filter(([k]) => k !== "fewer" || bounds().units[0] < st.units);
    const row = (l, a, b, d, bad) => `<tr><th scope="row">${l}</th><td>${a}</td><td>${b}</td><td class="${bad ? "pf__dn" : ""}">${d}</td></tr>`;
    let body = "";
    if (WI) {
      const sc = wiScenario(WI), w = E.evaluate(sc, ctx()), lab = WHATIF.find((x) => x[0] === WI)[1] + (WI === "fewer" ? ` (${sc.units})` : "");
      const sg = (v, f) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${f(Math.abs(v))}`;
      body = `<table class="pf__ba"><thead><tr><th></th><th scope="col">Your building</th><th scope="col">${lab}</th><th scope="col">Change</th></tr></thead><tbody>
        ${row("Profit on cost", pct(m.margin, 1), pct(w.margin, 1), `${sg(Math.round((w.margin - m.margin) * 1000) / 10, (x) => x.toFixed(1))} pts`, w.margin < m.margin)}
        ${row("Profit", usd(m.profit), usd(w.profit), sg(w.profit - m.profit, usd), w.profit < m.profit)}
        ${row("Total cost", usd(m.tdc), usd(w.tdc), sg(w.tdc - m.tdc, usd), false)}
        ${row("Most it could pay for land", m.maxLand > 0 ? usd(m.maxLand) : "Nothing", w.maxLand > 0 ? usd(w.maxLand) : "Nothing", sg(w.maxLand - m.maxLand, usd), w.maxLand < m.maxLand)}
        ${WI === "fewer" ? row("Homes", n0(m.units), n0(w.units), sg(w.units - m.units, n0), false) : ""}
      </tbody></table>
      <p class="pf__note2">${w.margin >= m.a.margin ? `It still makes the ${pct(m.a.margin)} target.` : `It misses the ${pct(m.a.margin)} target${w.maxLand > 0 ? ` unless the land costs ${usd(w.maxLand)} or less` : ", even with free land"}.`}
        <button type="button" class="pf__link" data-wi-keep>Keep this change</button> <button type="button" class="pf__link" data-wi="">Undo</button></p>`;
    }
    return `<div class="pf__wi"><p class="pf__lbl">What if</p><p class="pf__wio">${opts.map(([k, l]) => `<button type="button" class="pf__wib" data-wi="${k}" aria-pressed="${WI === k}">${l}</button>`).join("")}</p>${body}</div>`;
  }

  const PINS = [];   // up to three designs on this lot, each a whole scenario
  function pin(sc) {
    const key = JSON.stringify([lot.mode, sc.type, sc.tenure, sc.prog, sc.units, sc.size, sc.floors, sc.park, sc.ov, sc.mix || null]);
    if (PINS.some((p) => p.key === key)) return;
    if (PINS.length >= 3) PINS.shift();
    PINS.push({ key, sc: JSON.parse(JSON.stringify(sc)), mode: lot.mode });
  }
  function cmpRows() {
    return PINS.map((p) => {   // each pin keeps the lot as it was when pinned: bought, owned, or kept
      const c = { snap: SNAP, site: E.lotMode(lot, p.mode) }, m = E.evaluate(p.sc, c), s = E.stress(p.sc, c);
      return { sc: p.sc, mode: p.mode, m, s, v: E.verdict(p.sc, c, m, s), d: describe(asOpt(p.sc, m)) };
    });
  }
  function cmpHtml() {
    const R = cmpRows();
    if (!R.length) return `<p class="pf__back"><button type="button" class="pf__link" data-tab-go="${BACK}">← Back</button></p><p class="pf__no">Nothing pinned yet. Use “Pin to compare” on a design.</p>`;
    const priced = R.filter((r) => r.v !== "needs");
    const bestOf = (f, hi) => { const v = priced.map(f); return v.length > 1 && new Set(v).size > 1 ? (hi ? Math.max(...v) : Math.min(...v)) : null; };
    const b = { margin: bestOf((r) => r.m.margin, true), land: bestOf((r) => r.m.maxLand, true), eq: bestOf((r) => r.m.eqIn, false), mo: bestOf((r) => r.m.P0 + r.m.C + r.m.L, false) };
    const cell = (r, v, x, isBest, sub) => `<td>${isBest && r.v !== "needs" ? `<b class="pf__best">${v}</b>` : x ? `<b>${v}</b>` : v}${sub ? `<small>${sub}</small>` : ""}</td>`;
    const rows = [
      ["Verdict", (r) => `<td><span class="pf__vd ${VERD[r.v][1]}"><i></i>${VERD[r.v][0]}</span></td>`],
      ["Profit on cost", (r) => cell(r, pct(r.m.margin, 1), true, r.m.margin === b.margin, `${pct(r.s.bad.margin)} to ${pct(r.s.good.margin)}${r.v === "needs" ? ", before insurance" : ""}`)],
      ["Homes and parking", (r) => cell(r, `${r.m.units} of ${n0(r.sc.size)} sq. ft.`, false, false, r.m.pk.have ? `${r.m.pk.have} ${WHERE_SHORT[r.m.pk.where] || ""} ${r.m.pk.have === 1 ? "space" : "spaces"}${r.m.pk.short ? `, ${r.m.pk.short} short` : ""}` : "no parking")],
      ["Total cost", (r) => cell(r, usd(r.m.tdc), false, false, `${usd(r.m.tdc / r.m.units)} a home`)],
      ["Value or sales", (r) => cell(r, usd(r.m.worth), false, false, r.m.rent ? "value once leased" : "sales, after costs")],
      [`Most it could pay for ${landWord()}`, (r) => cell(r, r.m.maxLand > 0 ? usd(r.m.maxLand) : "Nothing", true, r.m.maxLand === b.land, r.m.maxLand < r.m.land ? `below the ${usd(r.m.land)} we assume` : "")],
      ["Investors’ cash in", (r) => cell(r, usd(r.m.eqIn), false, r.m.eqIn === b.eq, r.m.irr != null && r.m.back > r.m.eqIn ? `about ${pct(r.m.irr)} a year` : "")],
      ["Time to finish", (r) => cell(r, `${r.m.P0 + r.m.C + r.m.L} months`, false, r.m.P0 + r.m.C + r.m.L === b.mo, r.m.rent ? `then ${r.m.holdYrs} years owning` : "including sales")],
      ["Needed before an offer", (r) => `<td>${r.v === "needs" ? `<span class="pf__flag">${COND[r.m.cond][0]}</span>` : r.m.rent ? "Local rent comparables" : "Local sale prices"}</td>`],
      ["", (r, i) => `<td><button type="button" class="pf__link" data-load="${i}">Load on the card</button> <button type="button" class="pf__link" data-unpin="${i}">Remove</button></td>`],
    ];
    return `<div class="pf__ctop"><p class="pf__back"><button type="button" class="pf__link" data-tab-go="${BACK}">← Back</button></p><p><button type="button" class="pf__link" data-csv>Export CSV</button></p></div>
      <h3 class="pf__h pf__h--adv">Compare designs</h3>
      <p class="pf__q">${R.length} pinned, up to 3. The same land price, rates and assumptions for each.</p>
      <div class="pf__cmpw"><table class="pf__cmp2"><thead><tr><th></th>${R.map((r, i) => `<th scope="col"><span class="pf__lbl">Design ${i + 1}</span><span class="pf__cmpn">${esc(r.d.head)}</span><small>${esc(r.d.rest)}${lot.B ? `; ${{ buy: "tearing it down", own: "already owned", keep: "keeping the building" }[r.mode]}` : ""}</small></th>`).join("")}</tr></thead>
        <tbody>${rows.map(([l, f]) => `<tr><th scope="row">${l}</th>${R.map((r, i) => f(r, i)).join("")}</tr>`).join("")}</tbody></table></div>
      <p class="atlas__fine">Underlined: the best on that row among designs we can price. Every design gets the same tests for things going badly or well.</p>`;
  }
  function csv() {
    const R = cmpRows(), q = (v) => `"${String(v).replace(/"/g, '""')}"`;
    const lines = [["Design", "Homes", "Size (sq. ft.)", "Floors", "Parking spaces", "Total cost", "Value or sales", "Profit", "Profit on cost", "If things go badly", "If they go well", "Most for land", "Investors' cash in", "Months to finish", "Verdict"]];
    R.forEach((r) => lines.push([`${r.d.head}: ${r.d.rest}`, r.m.units, r.sc.size, r.sc.floors, r.m.pk.have, Math.round(r.m.tdc), Math.round(r.m.worth), Math.round(r.m.profit), r.m.margin.toFixed(4), r.s.bad.margin.toFixed(4), r.s.good.margin.toFixed(4), Math.round(r.m.maxLand), Math.round(r.m.eqIn), r.m.P0 + r.m.C + r.m.L, VERD[r.v][0]]));
    const blob = new Blob([lines.map((l) => l.map(q).join(",")).join("\n")], { type: "text/csv" }), a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = `atlas-${lot.P.id}-compare.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  function costBar(m) {
    const need = m.tdc * (1 + m.a.margin), top = Math.max(need, m.worth) * 1.04;
    const w = (v) => `${(Math.max(0, v) / top * 100).toFixed(2)}%`;
    const segs = [["land", m.land, "Land"], ["hard", m.hard, "Building"], ...(m.park ? [["park", m.park, "Parking"]] : []), ["soft", m.soft + m.fees, "Design, fees and tax"], ["fin", m.interest + m.holding, "Interest"], ["profit", need - m.tdc, "Profit needed"]];
    const right = m.worth / top > 0.55;
    return `<figure class="pf__cb">
      <div class="pf__cbbar" role="img" aria-label="Costs of ${usd(m.tdc)} plus ${usd(need - m.tdc)} of profit needed, against ${m.rent ? "a value" : "sales"} of ${usd(m.worth)}">${segs.map(([c, v, l]) => `<i class="pf__seg pf__seg--${c}" style="width:${w(v)}" title="${l}: ${usd(v)}"></i>`).join("")}
        <b class="pf__cbmark${right ? " is-right" : ""}" style="left:${w(m.worth)}"><span>${m.rent ? "Value when leased" : "Sales"}, ${usd(m.worth)}</span></b></div>
      <figcaption class="pf__key">${segs.map(([c, , l]) => `<span><i class="pf__seg--${c}"></i>${l}</span>`).join("")}</figcaption>
    </figure>`;
  }
  // Issue 396, PR 3: every number is one row: its label and a note, the figure (tap and type), a dot and Undo once it's
  // the reader's own, and, for the numbers that move the answer most, a slider under it.
  const figure = (v, pc, step) => (pc ? String(+(v * 100).toFixed(2)) : step < 1 ? String(+v.toFixed(2)) : n0(v));   // a row's typed figure: 1,806,000; 20 (%)
  function numRow(k, label, note, value, unit, min, max, step, ovKey, range) {
    const key = ovKey || (k.startsWith("ov.") ? k.slice(3) : k), mine = (k.startsWith("ov.") || ovKey) && key in st.ov, pc = isPct(key), locked = max != null && min >= max;
    const id = `pf-n-${k.replace("ov.", "")}`, shown = figure(value, pc, step);
    const pre = k === "costSf" || (unit === "" && (k === "ov.land" || /^ov\.(rentHome|saleHome|parkSale)$/.test(k))) ? "$" : "";
    const lk = ROWLOCK[key], pk = lk && PENS[lk] && !MLK.has(lk) && !locked ? lk : null, below = pk && model().margin < target();
    // Issue 409: two fixed action slots (Make it pencil, then the lock); a change marks the box and puts Undo on the note's
    // line, so nothing on the row moves when the reader types, changes, locks or undoes.
    const tools = `${below ? `<button type="button" class="pf__ib pf__penb${PEN === pk ? " is-on" : ""}" data-pen="${pk}" aria-expanded="${PEN === pk}" aria-label="Make it pencil: ${esc(label.toLowerCase())}" title="Make it pencil: what this number would need to be">${PEN_SVG}</button>` : SLOT}${lk && !locked ? lockBtn(lk, label) : SLOT}`;
    const sub = [note, mine ? `Yours <button type="button" class="pf__link pf__undo" data-reset="${key}">Undo</button>` : ""].filter(Boolean).join(" · ");
    return `<div class="pf__nr${mine ? " is-mine" : ""}${locked ? " is-locked" : ""}${lk && isLocked(lk) ? " is-held" : ""}" data-row="${key}">
      <div class="pf__nrl"><label class="pf__nrt" for="${id}">${label}</label>${sub ? `<em>${sub}</em>` : ""}</div>
      <span class="pf__nrv">${pre ? `<span class="pf__u">${pre}</span>` : ""}<input class="pf__nri" id="${id}" type="text" inputmode="decimal" size="${Math.max(2, shown.length)}" data-k="${k}"${pc ? " data-pct" : ""} value="${shown}"${min != null && !pc ? ` min="${min}"` : ""}${max != null && !pc ? ` max="${max}"` : ""} step="${pc ? step * 100 : step}"${locked ? " disabled" : ""}>${unit && unit !== "$" ? `<span class="pf__u">${unit === "%" ? "%" : unit}</span>` : ""}</span>
      <span class="pf__nra">${tools}</span>${range || ""}${pk && PEN === pk ? penBox(pk) : ""}</div>`;
  }
  const ROWLOCK = { units: "units", size: "size", floors: "floors", land: "land", cost: "cost", soft: "soft", rentHome: "price", saleHome: "price", rate: "rate" };
  function slider(k, label, val, min, max, step, value, note, ovKey) {   // a number row with a slider (val: the old label's figure, unused)
    const locked = min >= max, key = ovKey || k.slice(3);
    const range = `<input type="range" class="pf__nrr" id="pf-sl-${k.replace("ov.", "")}" data-k="${k}" min="${min}" max="${locked ? min + step : max}" step="${step}" value="${value}" aria-label="${esc(label)}"${locked ? " disabled" : ""}>`;
    return numRow(k, label, note, value, isPct(key) ? "%" : k === "costSf" ? "a sq. ft." : "", locked ? 0 : null, locked ? 0 : null, step, ovKey, range).replace('class="pf__nr', 'class="pf__nr pf__nr--sl');
  }


  // ---- homes by bedroom (issue 336) ----------------------------------------------------------
  // Rentals only, once the UW survey file has loaded. Changing the mix changes the homes and their average size;
  // the table under it compares the building with how it stood before the reader's last change.
  const BEDS = ["Studio", "1 bed", "2 bed", "3 bed"];
  const MIXES = [["Mostly one-bed", [0, 2, 1, 0]], ["Half and half", [0, 1, 1, 0]], ["Family-sized", [0, 2, 2, 1]], ["Studios", [1, 1, 0, 0]]];
  const QN = ["Jan. to March", "April to June", "July to Sept.", "Oct. to Dec."];
  const quarterName = (q) => `${QN[+q.slice(-1) - 1]} ${q.slice(0, 4)}`;
  let PREV = null;   // { label, net, margin, maxLand } before the reader's last mix change
  const mixName = (c) => { const i = MIXES.findIndex(([, w]) => w.every((x, j) => (x > 0) === (c[j] > 0)) && E.mix({ units: st.units, mix: w }, ctx()).every((x, j) => x === c[j])); return i < 0 ? null : MIXES[i][0]; };
  const net = (m) => st.units * m.a.rentHome * (1 - m.a.vac);
  function remember() { const m = model(); PREV = { label: mixName(E.mix(st, ctx())) || "Before", net: net(m), margin: m.margin, maxLand: m.maxLand }; }
  function setMix(c) {
    const n = c.reduce((x, y) => x + y, 0), S = E.bedSizes(D);
    if (!n) return;
    remember();
    st.mix = c; st.units = n; st.size = Math.round(c.reduce((t, x, b) => t + x * S[b], 0) / n / 10) * 10;
    settle(); draw();
  }
  function mixHtml(m) {
    if (st.tenure !== "rent" || !SNAP.uw) return "";
    const G = E.groups(st, ctx()), a = m.a, uw = SNAP.uw, F = D.rentLimits && D.rentLimits.fmr, c = G.map((g) => g.count), name = mixName(c);
    const nb = G[1].newRatio || 1, nev = SNAP.ev && SNAP.ev["rent.new"], RZ = D.rentZip;
    const zipOf = (g) => (Math.abs(g.zip - 1) >= 0.005 ? `, ${g.zip > 1 ? "+" : "−"}${Math.round(Math.abs(g.zip - 1) * 100)}% for ZIP code ${lot.zip} (${g.zipBy === "safmr" ? `HUD’s ${RZ.year} Small Area Fair Market Rent for this size, $${n0(E.zipRent(ctx(), g.beds).here)} vs. $${n0(RZ.metro[g.beds])} for the metro` : "Zillow"})` : "")
      + (nb !== 1 && nev ? `, +${Math.round((nb - 1) * 100)}% for a new building (Spokane homes built since 2020 rent for $${n0(nev.newRent)}, all homes $${n0(nev.allRent)}; Census ${nev.observed})` : "");
    const src = (g) => {
      const [nm, cls, txt] = g.src === "uw" ? ["Spokane", "local", `Spokane County apartments average <b>$${n0(g.survey.rent)}</b> (${n0(g.survey.sqft)} sq. ft., ${n0(g.survey.units)} homes, ${quarterName(uw.quarter)}, UW)${zipOf(g)}${SNAP.prov.uw.stale ? "." + OLD : ""}`]
        : g.src === "proxy" ? ["Estimate", "est", `No Spokane survey of ${g.beds ? "three-bedroom" : "studio"} rents: the ${g.from}-bedroom figure ${g.beds === 3 && (D.bedrooms || {}).threeOverTwo ? `times ${D.bedrooms.threeOverTwo}, what newer Spokane-area buildings ask for a third bedroom` : `scaled by HUD’s Fair Market Rents ($${n0(F[g.beds])} vs. $${n0(F[g.from])})`}${zipOf(g)}`]
        : g.src === "mine" ? ["Yours", "mine", `Your number. The market benchmark is $${n0(g.market)} (${g.kind === "uw" ? "UW survey" : "estimate"}). <button type="button" class="pf__link" data-rentby-reset="${g.beds}">Undo</button>`]
        : ["Placeholder", "est", "A placeholder level for new apartments"];
      const far = g.far ? ` The evidence describes homes of about ${n0(Math.round(g.ref / 10) * 10)} sq. ft.; these are ${n0(Math.round(g.size / 10) * 10)}. The rent isn’t scaled for size, so any premium a ${g.far} home earns is part of the gap.` : "";
      return `<span class="pf__src"><b class="pf__tier pf__tier--${cls}">${nm}</b> ${txt}${far}</span>`;
    };
    const row = (g) => `<tr class="${g.count ? "is-on" : "is-off"}"><th scope="row">${BEDS[g.beds]}</th>
      <td><span class="pf__step"><button type="button" data-bed="${g.beds}" data-d="-1" aria-label="One fewer: ${BEDS[g.beds]}"${g.count ? "" : " disabled"}>−</button><b>${g.count}</b><button type="button" data-bed="${g.beds}" data-d="1" aria-label="One more: ${BEDS[g.beds]}">+</button></span></td>
      <td>${g.count ? n0(Math.round(g.size / 10) * 10) : ""}</td>
      <td>${g.count ? `<input class="pf__in pf__in--rent" type="number" min="0" step="5" value="${g.rent}" data-rentby="${g.beds}" aria-label="Rent a month, ${BEDS[g.beds]}">` : ""}</td>
      <td>${g.count ? pct(g.vac, 1) : ""}</td></tr>${g.count ? `<tr class="is-src"><td colspan="5">${src(g)}</td></tr>` : ""}`;
    const R = E.mixRent(G) || { gross: 0, vac: 0 }, sq = G.reduce((t, g) => t + g.count * g.size, 0);
    const goal = a.margin, need = E.rentNeeded(st, ctx(), goal), even = E.rentNeeded(st, ctx(), 0);
    const say = m.margin >= goal ? (need ? `Rents could average as little as <strong>$${n0(need)}</strong> a month and still meet the ${pct(goal)} target.` : "")
      : need ? `To meet the ${pct(goal)} target, these homes would need to average <strong>$${n0(need)}</strong> a month, ${pct(need / a.rentHome - 1)} more than now${m.margin < 0 && even && even < need ? `, or $${n0(even)} to break even` : ""}.`
      : "Even four times these rents wouldn’t meet the target.";
    const chg = (x, y, f) => { const d = y - x; return Math.abs(d) < 1e-9 ? "" : `<td class="${d < 0 ? "is-neg" : ""}">${d > 0 ? "+" : "−"}${f(Math.abs(d))}</td>`; };
    const now = { net: net(m), margin: m.margin, maxLand: m.maxLand };
    const cmp = PREV ? `<p class="pf__lbl">What the change did</p>
      <table class="pf__mixcmp"><thead><tr><th></th><th scope="col">${esc(PREV.label)}</th><th scope="col">${name || "This mix"}</th><th scope="col">Change</th></tr></thead><tbody>
        <tr><th scope="row">Rent a month, after vacancy</th><td>$${n0(PREV.net)}</td><td>$${n0(now.net)}</td>${chg(PREV.net, now.net, (v) => `$${n0(v)}`) || "<td></td>"}</tr>
        <tr><th scope="row">Profit on cost</th><td>${pct(PREV.margin, 1)}</td><td>${pct(now.margin, 1)}</td>${chg(PREV.margin, now.margin, (v) => `${(v * 100).toFixed(1)} pts`) || "<td></td>"}</tr>
        <tr><th scope="row">Most it could pay for ${landWord()}</th><td>${usd(Math.max(0, PREV.maxLand))}</td><td>${usd(Math.max(0, now.maxLand))}</td>${chg(Math.max(0, PREV.maxLand), Math.max(0, now.maxLand), usd) || "<td></td>"}</tr>
      </tbody></table>` : "";
    return `<div class="pf__mix">
      <p class="pf__lbl">Homes by bedroom</p>
      <div class="pf__chips" role="group" aria-label="Bedroom mix">${MIXES.map(([l], i) => `<button type="button" class="pf__chip" data-mixp="${i}" aria-pressed="${name === l}">${l}</button>`).join("")}</div>
      <table class="pf__mixt"><thead><tr><th scope="col">Type</th><th scope="col">Homes</th><th scope="col">Sq. ft.</th><th scope="col">Rent</th><th scope="col">Vacant</th></tr></thead>
        <tbody>${G.map(row).join("")}
        <tr class="is-tot"><th scope="row">All homes</th><td>${n0(st.units)}</td><td>${n0(sq)}</td><td>$${n0(R.gross)}</td><td>${pct(R.vac, 1)}</td></tr></tbody></table>
      ${"rentHome" in st.ov ? `<p class="pf__no pf__no--warn">Your rent of $${n0(a.rentHome)} a home, set below, is used instead of these. <button type="button" class="pf__link" data-reset="rentHome">Use these</button></p>` : ""}
      ${say ? `<p class="pf__need">${say}</p>` : ""}
      ${cmp}
    </div>`;
  }

  // ---- parking (issue 320, step C) -----------------------------------------------------------
  const PER = [0, 0.5, 0.75, 1, 1.5];
  const WHERE = { surface: "Surface lot", tuck: "Tuck-under", podium: "Podium", under: "Underground" };
  const TOWNW = { none: ["None", "Cars on the street"], pad: ["Driveway pad", "A paved space beside each home"], garage1: ["1-car garage, ground floor", "Built into each home, below the rooms"], garage2: ["2-car garage, ground floor", "Takes most of the ground floor"] };
  const spaces = (n) => `${n0(n)} ${n === 1 ? "space" : "spaces"}`;
  const perTxt = (v) => String(+v.toFixed(2));

  // A rough plan of the lot (issue 329): the building, spaces in rows along driveways (outside, tucked under the back,
  // or on a podium's deck), the ramp down to underground levels, and the accessible spaces. Drawn from areas, not a survey.
  function sketch(m) {
    const k = m.pk, lot = k.lotSqFt, foot = k.buildSqFt, w0 = k.where;
    if (!lot || !foot) return "";
    const ring = RING || [];
    let w = 140, h = 100;
    if (ring.length > 2) {   // the lot's own proportions, from its outline
      const xs = ring.map((q) => q[0] * 245000), ys = ring.map((q) => q[1] * 364000);
      w = Math.max(...xs) - Math.min(...xs); h = Math.max(...ys) - Math.min(...ys);
      if (h > w) [w, h] = [h, w];   // drawn wide, the building on the left and the spaces on the right
    }
    const sc = Math.sqrt(lot / (w * h)); w *= sc; h *= sc;
    const per = Math.max(1, Math.floor((h - 10) / 9)), bh = h - 2, bw = Math.max(10, Math.min(w - 2, foot / bh));
    const under = w0 === "under", inside = w0 === "tuck" || w0 === "podium" ? k.inN : 0, outN = under ? 0 : k.have - inside;
    // Slots in order: accessible spaces and their wider aisles first, then the rest. Outside if any park outside.
    const A = E.accessible(st, k.have, D.parking), slots = [];
    for (let i = 0; i < A.acc; i++) slots.push("ada");
    for (let i = 0; i < A.extra; i++) slots.push("hatch");
    const rect = (c, x, y, ww, hh) => `<rect class="${c}" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${ww.toFixed(1)}" height="${hh.toFixed(1)}"/>`;
    const slot = (t, x, y) => t === "hatch" ? rect("pk-hatch", x, y, 18, 9) : rect(t === "ada" ? "pk-stall pk-ada" : t === "in" ? "pk-stall pk-in" : t === "spare" ? "pk-spare" : "pk-stall", x, y, 18, 9);
    const parts = [], cols = (list, x, perCol) => {   // columns of spaces along driveways: stall, aisle, stall, gap
      let i = 0;
      while (i < list.length) {
        for (const side of [0, 1]) {
          const n = Math.min(perCol, list.length - i);
          for (let j = 0; j < n; j++) parts.push(slot(list[i + j], x + side * 42, 8 + j * 9));
          i += n;
          if (i >= list.length) break;
        }
        parts.unshift(rect("pk-aisle", x + 18, 2, 24, h - 2));
        x += 60;
      }
      return x;
    };
    const outList = [...(outN ? slots : []), ...Array(Math.max(0, outN - (outN ? A.acc : 0))).fill("out")];
    if (!under && outN && w - bw - 4 < 42) return "";   // too narrow to draw rows; the words above say it
    let bldExtra = "";
    if (w0 === "tuck" && inside) {   // a column under the back of the building, its driveway, and spaces facing it
      const inPer = Math.max(1, Math.floor((bh - 4) / 9)), inList = Array(inside).fill("in");
      if (!outN) for (let i = 0; i < slots.length && i < inList.length; i++) inList[i] = slots[i] === "ada" ? "ada" : "in";
      inList.forEach((t, i) => { bldExtra += slot(t, 1 + bw - 18 * (1 + Math.floor(i / inPer)), 4 + (i % inPer) * 9); });
      parts.push(rect("pk-aisle", bw + 1, 2, 24, h - 2));
      const face = outList.splice(0, Math.min(inPer, outList.length));
      face.forEach((t, i) => parts.push(slot(t, bw + 25, 4 + i * 9)));
      cols(outList, bw + 47, per);
    } else if (w0 === "podium") {   // the deck: rows on the ground floor, the lobby and stairs on the left
      const inPer = Math.max(1, Math.floor((bh - 4) / 9)), deck = Array(k.deck).fill("spare").map((t, i) => (i < inside ? "in" : t));
      if (!outN) for (let i = 0; i < Math.min(A.acc, inside); i++) deck[i] = "ada";
      const right = 1 + bw, core = 1 + bw * D.parking.podiumCore;   // modules of stall, driveway, stall from the right; the core on the left
      let aisles = "";
      for (let c = 0, i = 0; i < deck.length; c++) {
        const m2 = Math.floor(c / 2), x = right - 18 - m2 * 60 - (c % 2) * 42;
        if (x < core) break;
        if (c % 2 === 0) aisles += rect("pk-aisle", Math.max(core, x - 24), 2, Math.min(24, x - core), bh - 2);
        for (let j = 0; j < inPer && i < deck.length; j++, i++) bldExtra += slot(deck[i], x, 4 + j * 9);
      }
      bldExtra = rect("pk-deck", 1, h - bh - 1, bw, bh) + aisles + bldExtra;
      cols(outList, bw + 4, per);
    } else if (under) {   // a ramp down beside the building; the levels below take most of the lot
      const len = Math.min(h - 6, 100), rw = 12;
      parts.push(rect("pk-under", 3, 3, w - 6, h - 6), rect("pk-ramp", bw + 3, h - len - 1, rw, len));
    } else cols(outList, bw + 4, per);
    const miss = [];
    for (let i = 0; i < Math.min(k.short, 12); i++) miss.push(`<rect class="pk-miss" x="${(w + 4 + (i % 3) * 19).toFixed(1)}" y="${(6 + Math.floor(i / 3) * 10).toFixed(1)}" width="18" height="9"/>`);
    const extra = k.short ? 62 : 0, fs = Math.max(4, w / 30);
    const tuckW = w0 === "tuck" && inside ? 18 * Math.ceil(inside / Math.max(1, Math.floor((bh - 4) / 9))) : 0, lw = Math.max(0, bw - tuckW);   // room left of a tuck-under row
    const label = (txt, dy, c = "pk-t pk-t--w") => {   // across the building if it fits, up its side if not, or not at all
      const need = txt.length * fs * 0.56, cx = 1 + lw / 2, cy = h - bh / 2 - 1 + dy, bw = lw;
      if (need < bw - 4) return `<text class="${c}" x="${cx.toFixed(1)}" y="${cy.toFixed(1)}" text-anchor="middle" style="font-size:${fs}px">${txt}</text>`;
      if (need < bh - 4 && bw > fs * 2.6) return `<text class="${c}" x="${(cx + dy).toFixed(1)}" y="${(h - bh / 2 - 1).toFixed(1)}" text-anchor="middle" transform="rotate(-90 ${(cx + dy).toFixed(1)} ${(h - bh / 2 - 1).toFixed(1)})" style="font-size:${fs}px">${txt}</text>`;
      return "";
    };
    const homesTxt = w0 === "podium" ? "" : label(`${n0(m.units)} homes, ${st.floors} floors`, 0);
    const inTxt = w0 === "podium" ? label(`${spaces(inside)} on the ground floor`, 0, "pk-t pk-t--w") : under ? label(`${spaces(k.have)}, ${k.levels} ${k.levels === 1 ? "level" : "levels"} down`, fs * 1.3) : "";
    const area = (v) => `${n0(Math.round(v / 100) * 100)} sq. ft. (${Math.round(v / lot * 100)}%)`;
    const open = Math.max(0, lot - foot - k.landSqFt), keyIn = w0 === "podium" ? `<span><i class="pk-k-deck"></i>Concrete floor</span>` : "";
    const about = w0 === "tuck" ? `Tuck-under spaces sit in a row under the back of the building, open to a 24-foot driveway outside (${n0(D.parking.sqFt.tuck)} sq. ft. of the ground floor each); surface spaces can face them across it.`
      : w0 === "podium" ? `A podium makes the whole ground floor parking in concrete, less ${Math.round(D.parking.podiumCore * 100)}% for the lobby, stairs, and trash (about ${n0(D.parking.sqFt.podium)} sq. ft. a space); the homes start a floor up. The whole deck is paid for, used or not.`
      : under ? `Each level below takes ${Math.round(D.parking.underShare * 100)}% of the lot, less about ${n0(D.parking.rampSqFt)} sq. ft. for the ramp (12%, about 100 feet of run), at about ${n0(D.parking.sqFt.under)} sq. ft. a space; the ramp’s mouth takes ${n0(D.parking.rampGround)} sq. ft. of the ground floor. A level must hold at least ${D.parking.rampMin} spaces to be worth a ramp; at most ${D.parking.maxLevels} levels.`
      : `We fit 9-by-18-foot spaces along 24-foot driveways on the land the building and some open space leave (about ${n0(D.parking.sqFt.surface)} sq. ft. a space).`;
    const acc = A.acc ? ` The building code asks for ${spaces(A.acc)} that ${A.acc === 1 ? "is" : "are"} accessible (2% of them, at least one), ${A.van === A.acc ? (A.acc === 1 ? "van-sized" : "all van-sized") : `${A.van} van-sized`}, with a wider aisle beside ${A.acc === 1 ? "it" : "each"} (IBC 1106).` : "";
    return `<figure class="pk__sketch"><div class="pk__figs"><div><p class="pk__ft">From above</p><svg class="pk__plan" viewBox="-2 -2 ${(w + 4 + extra).toFixed(1)} ${(h + 4).toFixed(1)}" role="img" aria-label="A rough plan of the lot: the building, ${under ? `a ramp to ${spaces(k.have)} underground` : `${spaces(outN)} outside${inside ? ` and ${inside} in the building` : ""}`}${A.acc ? `, ${A.acc} accessible` : ""}${k.short ? `, and ${k.short} that don’t fit` : ""}">
        <defs><pattern id="pk-hatch" width="2.4" height="2.4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="2.4" class="pk-hl"/></pattern></defs>
        <rect class="pk-open" x="0" y="0" width="${w.toFixed(1)}" height="${h.toFixed(1)}"/>
        <rect class="pk-bld" x="1" y="${(h - bh - 1).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}"/>
        ${bldExtra}${homesTxt}${inTxt}
        ${parts.join("")}${miss.join("")}
        ${k.short ? `<text class="pk-t pk-t--alert" x="${(w + 33).toFixed(1)}" y="${(Math.ceil(Math.min(k.short, 12) / 3) * 10 + 14).toFixed(1)}" text-anchor="middle" style="font-size:${fs}px">${k.short} short</text>` : ""}
        <rect class="pk-lot" x="0" y="0" width="${w.toFixed(1)}" height="${h.toFixed(1)}"/>
      </svg></div><div><p class="pk__ft">From the side</p>${side(m)}</div></div>
      <figcaption class="pk__key"><span><i class="pk-k-bld"></i>Homes</span>${keyIn}${k.have ? `<span><i class="pk-k-stall"></i>Parking</span>` : ""}${A.acc && !under ? `<span><i class="pk-k-ada"></i>Accessible</span>` : ""}${under ? `<span><i class="pk-k-ramp"></i>Ramp</span>` : `<span><i class="pk-k-aisle"></i>Driveway</span>`}<span><i class="pk-k-open"></i>Open land</span></figcaption>
      <details class="pk__cap"><summary>A rough sketch, not a site plan</summary>${about}${acc} We don’t check storm water, fire access, or soil. Building ${area(foot)}; parking and driveways outside ${area(k.landSqFt)}; open land ${area(open)}.</details></figure>`;
  }
  // The same building from the side: its floors, and where the cars go.
  function side(m) {
    const k = m.pk, w0 = k.where, F = Math.max(1, st.floors), fl = Math.min(8, 44 / F), G = 50, W = 100, bw = 62;
    const flo = (y0, n, x = 6) => Array.from({ length: n }, (_, i) => `<rect class="pk-bld" x="${x}" y="${(y0 - (i + 1) * fl).toFixed(1)}" width="${bw}" height="${fl.toFixed(1)}"/><line class="pk-flr" x1="${x}" x2="${x + bw}" y1="${(y0 - (i + 1) * fl).toFixed(1)}" y2="${(y0 - (i + 1) * fl).toFixed(1)}"/>`).join("");
    const car = (x, y) => `<rect class="pk-stall" x="${x}" y="${y.toFixed(1)}" width="11" height="4.2" rx="1.2"/>`, ch = Math.min(4.2, fl - 1.5);
    const t = (txt) => `<text class="pk-t" x="6" y="${G + (w0 === "under" ? 6 + 11 * Math.max(1, k.levels) : 7)}" style="font-size:4.4px">${txt}</text>`;
    let s = "", depth = 0;
    if (w0 === "under" && k.have) {
      depth = 11 * k.levels;
      s += `<rect class="pk-earth" x="0" y="${G}" width="${W}" height="${depth + 10}"/>` + flo(G, F);
      for (let l = 0; l < k.levels; l++) s += `<rect class="pk-deck" x="3" y="${G + 1 + l * 11}" width="80" height="10"/>` + car(10, G + 5 + l * 11) + car(30, G + 5 + l * 11) + car(50, G + 5 + l * 11);
      s += `<path class="pk-rampl" d="M83 ${G} L97 ${G + 11}"/>` + t(`${k.levels === 1 ? "One level" : "Two levels"} down a ramp`);
    } else if (w0 === "podium" && k.have) {
      s += `<rect class="pk-deck" x="6" y="${(G - fl).toFixed(1)}" width="${bw}" height="${fl.toFixed(1)}"/>` + flo(G - fl, F - 1) + car(12, G - ch - 0.5) + car(28, G - ch - 0.5) + car(44, G - ch - 0.5)
        + (k.have > k.inN ? car(76, G - 4.7) : "") + t("Parking in concrete, homes above");
    } else if (w0 === "tuck" && k.have) {
      s += flo(G, F) + (k.inN ? `<rect class="pk-tuck" x="${6 + bw - 22}" y="${(G - fl).toFixed(1)}" width="22" height="${fl.toFixed(1)}"/>` + car(6 + bw - 16, G - ch - 0.5) : "") + car(76, G - 4.7)
        + t(k.inN ? "Stalls open to a driveway at the back" : "All fit outside");
    } else s += flo(G, F) + (k.have ? car(76, G - 4.7) + t("Cars beside the building") : "");
    s += `<line class="pk-ground" x1="0" y1="${G}" x2="${W}" y2="${G}"/>`;
    const top = G - F * fl - 4, bot = G + (w0 === "under" && k.have ? depth + 10 : 10);
    return `<svg class="pk__side" viewBox="0 ${top.toFixed(1)} ${W} ${(bot - top).toFixed(1)}" role="img" aria-label="The building from the side: ${F} floors${w0 === "podium" ? ", the first parking" : w0 === "under" && k.have ? `, over ${k.levels} ${k.levels === 1 ? "level" : "levels"} of parking` : ""}">${s}</svg>`;
  }

  // Four ways to park the same cars (issue 329): each layout as it would be built, cheapest that fits named first.
  const LAYOUT_SUB = { surface: "Paved, beside the building", tuck: "Open stalls under the back of the building", podium: "A concrete ground floor; the homes start a floor up", under: "Below the lot, down a ramp" };
  function layoutIcon(w) {
    const g = `<line class="pk-ground" x1="0" y1="18" x2="46" y2="18"/>`, car = (x, y) => `<rect class="pk-stall" x="${x}" y="${y}" width="7" height="3.2" rx=".8"/>`;
    const fl = (x, y0, ww, n) => Array.from({ length: n }, (_, i) => `<rect class="pk-bld" x="${x}" y="${y0 - (i + 1) * 3.6}" width="${ww}" height="3.6"/><line class="pk-flr" x1="${x}" x2="${x + ww}" y1="${y0 - (i + 1) * 3.6}" y2="${y0 - (i + 1) * 3.6}"/>`).join("");
    const body = w === "surface" ? `${fl(2, 18, 24, 4)}${car(29, 14.8)}${car(37, 14.8)}`
      : w === "tuck" ? `${fl(2, 18, 28, 4)}<rect class="pk-tuck" x="19" y="14.4" width="11" height="3.6"/>${car(21, 14.8)}${car(36, 14.8)}`
      : w === "podium" ? `${fl(2, 14.4, 28, 4)}<rect class="pk-deck" x="2" y="14.4" width="28" height="3.6"/>${car(6, 14.8)}${car(16, 14.8)}${car(36, 14.8)}`
      : `<rect class="pk-earth" x="0" y="18" width="46" height="6"/>${fl(2, 18, 28, 4)}<rect class="pk-deck" x="2" y="18.6" width="40" height="4.6"/>${car(8, 19.6)}${car(18, 19.6)}<path class="pk-rampl" d="M33 18 L42 23"/>`;
    return `<svg class="pk__icon" viewBox="0 0 46 24" aria-hidden="true">${body}${g}</svg>`;
  }
  function layoutsHtml(m) {
    const L = E.parkLayouts(st, ctx()), cur = m.pk.where, goal = m.a.margin;
    if (L.length < 2 || !m.pk.want) return "";
    const fits = L.filter((r) => !r.short).sort((x, y) => x.park - y.park), cheap = fits[0], best = fits.slice().sort((x, y) => y.margin - x.margin)[0];
    const name = (w) => WHERE[w].toLowerCase();
    let say = "";
    if (!fits.length) say = `<b>None of the four layouts fits all ${spaces(m.pk.want)} here.</b> Fewer homes or fewer spaces would.`;
    else {
      const meets = fits.filter((r) => r.margin >= goal);
      say = (fits.length === 1 ? `<b>Only ${name(cheap.where)} parking fits everyone here</b>` : `<b>${WHERE[cheap.where]} is the cheapest way to park everyone here</b>`) + `, at about ${usd(Math.round(cheap.each / 100) * 100)} a space.`
        + (best !== cheap ? ` ${WHERE[best.where]} earns the most${best.margin >= goal ? ", and meets your target" : ""}.` : meets.length ? " It meets your target." : "")
        + (!meets.length ? ` None of them meets your ${pct(goal)} target with this many spaces.` : meets.length === 1 && best === cheap ? ` It is the only one that meets your ${pct(goal)} target.` : "");
    }
    return `<p class="pk__lab2 pk__lay-h">Four ways to park ${spaces(m.pk.want).replace("spaces", "cars").replace("space", "car")} here</p>
      <table class="pk__alts pk__lay"><thead><tr><th scope="col">Layout</th><th scope="col">Spaces</th><th scope="col">A space</th><th scope="col">Floors</th><th scope="col">Profit</th></tr></thead><tbody>
      ${L.map((r, i) => { const mine = r.where === cur && r.floors === st.floors;
        return `<tr${mine ? ` class="is-mine"` : ""}><th scope="row"><div class="pk__lw">${layoutIcon(r.where)}<span>${WHERE[r.where]}${(r.where === "tuck" || r.where === "podium") && r.pk.inN && r.pk.have > r.pk.inN ? ", plus a lot" : ""}<em>${mine ? "Shown here" : r.where === "tuck" && !r.pk.inN && r.have ? "None needed: all fit outside" : LAYOUT_SUB[r.where]}</em>${mine ? "" : `<button type="button" class="pf__link pk__use" data-playout="${i}" aria-label="Use ${name(r.where)} parking">Use</button>`}</span></div></th>
          <td${r.short ? ` class="pk__no"` : ""}>${r.short ? `${n0(r.have)} of ${n0(r.want)}` : `all ${n0(r.want)}`}</td><td>${r.have ? usd(Math.round(r.each / 100) * 100) : "—"}</td><td>${r.floors}${r.months > 0 ? `<em>+${r.months} mo.</em>` : ""}</td>
          <td${!r.short && r.margin >= goal ? ` class="pk__ok"` : ""}>${r.short ? "can’t be built" : pct(r.margin, 1)}</td></tr>`; }).join("")}
      </tbody></table>
      <p class="pk__lsay">${say}</p>`;
  }

  // ---- cars nearby and what parking earns (issue 336, step 2) ---------------------------------
  const pctW = (x) => `${Math.round(x * 100)}%`;
  function carsHtml() {
    const c = E.cars(st, ctx());
    if (!c) return "";
    const who = c.tenure === "rent" ? "Renters" : "Owners", s = c.share, three = s[3] + s[4] + s[5];
    const tract = String(c.tract || "").replace(/^Census tract /, "");
    return `<div class="pk__cars"><p class="pk__lab2">Cars nearby</p>
      <p class="pk__res">${who} in this tract have about <b>${c.perHome.toFixed(1)} cars</b> a home: ${pctW(s[0])} have none, ${pctW(s[1])} one, ${pctW(s[2])} two, and ${pctW(three)} three or more.</p>
      ${c.units ? `<p class="pk__res">If these ${n0(c.units)} homes matched, residents would have about <b>${n0(Math.round(c.cars))} cars</b>${c.hi > c.lo ? `, likely between ${n0(c.lo)} and ${n0(c.hi)}` : ""}.</p>` : ""}
      <span class="pf__src"><b class="pf__tier pf__tier--local">Spokane</b> Census, American Community Survey 5-year estimates, ${c.tenure === "rent" ? "renter" : "owner"} homes by vehicles available, tract ${esc(tract)} (${n0(c.homes)} ${c.tenure === "rent" ? "renter" : "owner"} homes; the margins are wide).</span></div>`;
  }
  const TAKE = [[1, "All"], [0.75, "Three in four"], [0.5, "Half"]];
  function paidHtml(m) {   // rentals: parking included in the rent, or rented separately for a fee
    const a = m.a, paid = (a.parkFee || 0) > 0, take = a.parkTake ?? 1;
    return `<div class="pk__row"><span class="pk__lab" id="pk-paid">Parking is</span>
        <div class="pf__seg2" role="group" aria-labelledby="pk-paid"><button type="button" data-ppaid="0" aria-pressed="${!paid}">Included in the rent</button><button type="button" data-ppaid="1" aria-pressed="${paid}">Rented separately</button></div></div>
      ${paid ? `<div class="pk__row"><label class="pk__lab" for="pf-pfee">Fee</label><span class="pf__inw"><span class="pf__u">$</span><input class="pf__in pk__num" id="pf-pfee" type="number" inputmode="numeric" min="0" step="5" value="${n0(a.parkFee)}" data-ov="parkFee"><span class="pf__u">a space a month</span></span></div>
      <div class="pk__row"><span class="pk__lab" id="pk-take">Spaces rented</span><div class="pf__chips" role="group" aria-labelledby="pk-take">${TAKE.map(([v, l]) => `<button type="button" class="pf__chip" data-ptake="${v}" aria-pressed="${take === v}">${l}</button>`).join("")}</div></div>` : ""}`;
  }
  function stepsHtml(m) {   // the same building at each spaces-per-home step
    const rows = E.parkSteps(st, ctx(), PER), p = st.park || {}, cur = p.count == null ? p.per : null;
    if (!rows.length || !st.units) return "";
    const fit = rows[rows.length - 1].fit;
    return `<table class="pk__alts pk__steps"><thead><tr><th scope="col">Spaces per home</th><th scope="col">Spaces</th><th scope="col">Fit</th><th scope="col">Cost</th><th scope="col">Profit on cost</th></tr></thead><tbody>
      ${rows.map((r) => `<tr${r.per === cur ? ` class="is-mine"` : ""}><th scope="row">${r.per === 0 ? "None" : perTxt(r.per)}${r.per === cur ? "" : ` <button type="button" class="pf__link pk__use" data-pper="${r.per}">Use</button>`}</th><td>${n0(r.want)}</td><td>${r.short ? `<span class="pk__short">${n0(r.short)} short</span>` : "fits"}</td><td>${usd(r.park)}</td><td>${pct(r.margin, 1)}</td></tr>`).join("")}
      </tbody></table>
      <p class="pk__fine">${(p.where || "surface") === "surface" ? `${n0(fit)} surface ${fit === 1 ? "space fits" : "spaces fit"} beside the building.` : ""} Shortfalls are counted, never priced as if they fit.</p>`;
  }
  function parkSay(m) {   // one sentence on what the spaces cost or earn, in dollars of profit against no parking at all
    if (!m.rent || !m.pk || !m.pk.have) return "";
    const ev = (ov) => E.evaluate(Object.assign({}, st, { ov: Object.assign({}, st.ov, ov) }), ctx()).profit;
    const none = E.evaluate(Object.assign({}, st, { park: { per: null, count: null, where: (st.park || {}).where || "surface" } }), ctx()).profit;
    const be = E.parkBreakEven(Object.assign({}, st, { ov: Object.assign({}, st.ov, { parkTake: 1 }) }), ctx());
    const n = m.pk.have, fee = be && be.value ? `$${n0(Math.ceil(be.value))}` : "";
    const by = (x) => `${x >= 0 ? "adds" : "takes"} about ${usd(Math.round(Math.abs(x) / 1000) * 1000)} ${x >= 0 ? "to" : "from"} profit`;
    if (!(m.a.parkFee > 0)) return `<p class="pk__say"><b>Included parking ${by(m.profit - none)}</b> at ${spaces(n)}: ${usd(m.park)} to build and nothing back.${fee ? ` Rented at about <b>${fee}</b> a month each, the same ${spaces(n)} would pay for themselves.` : ""}</p>`;
    const lead = !be ? "Even a high fee wouldn’t pay these spaces back. " : fee ? `<b>Paid parking pays for itself at about ${fee} a month</b> if every space rents. ` : "Paid parking pays for itself even at no charge. ";
    return `<p class="pk__say">${lead}At $${n0(m.a.parkFee)} with all ${n0(n)} rented, it ${by(ev({ parkTake: 1 }) - none)}; with half rented, it ${by(ev({ parkTake: 0.5 }) - none)}.</p>`;
  }

  function parkHtml(m) {
    if (!D.parking) return "";
    const k = m.pk, p = st.park || {}, t = m.t, town = t.id === "town";
    if (town) {
      const rows = E.TOWN_PARK.map((w) => { const sc = Object.assign({}, st, { park: { where: w } }), r = E.evaluate(E.settle(sc, ctx()), ctx()); return [w, r]; });
      const cur = p.where || "none", g = D.parking.garageSqFt[cur];
      const res = cur === "none" ? "No parking: cars on the street."
        : cur === "pad" ? `Each of the ${n0(st.units)} townhomes has a paved driveway pad beside it.`
        : `Each of the ${n0(st.units)} townhomes has a <strong>${cur === "garage1" ? "1-car" : "2-car"} garage</strong> on the ground floor (${n0(g)} sq. ft.), wood-framed like the rest, at garage cost: about $${n0(m.a.parkGarage)} a sq. ft. against $${n0(costSf(m))} for the rooms above. Each home keeps its ${n0(st.size)} sq. ft.`;
      return `<div class="pk"><p class="pk__h">Parking</p>${carsHtml()}
        <div class="pk__row"><span class="pk__lab">Where cars go</span><div class="pf__chips" role="group" aria-label="Where cars go">${E.TOWN_PARK.map((w) => `<button type="button" class="pf__chip" data-pwhere="${w}" aria-pressed="${w === cur}">${TOWNW[w][0]}</button>`).join("")}</div></div>
        <p class="pk__res">${res}${k.short ? ` <span class="pk__short">The garages don’t fit in the floor area zoning allows.</span>` : ""}</p>
        <table class="pk__alts"><thead><tr><th scope="col">Parking</th><th scope="col">Spaces</th><th scope="col">Parking cost</th><th scope="col">Profit</th></tr></thead><tbody>
        ${rows.map(([w, r]) => `<tr${w === cur ? ` class="is-mine"` : ""}><th scope="row">${TOWNW[w][0]}<em>${w === cur ? "Shown here" : TOWNW[w][1]}</em>${w === cur ? "" : `<button type="button" class="pf__link pk__use" data-pwhere="${w}">Use</button>`}</th><td>${r.pk.short ? "Won’t fit" : n0(r.pk.have)}</td><td>${r.park ? usd(r.park) : "—"}</td><td>${pct(r.margin, 1)}</td></tr>`).join("")}
        </tbody></table>${sellParkHtml(m)}</div>`;
    }
    const mode = p.count != null ? "count" : "per", set = p.per != null || p.count != null;
    const custom = parkCustom || (p.per != null && !PER.includes(p.per));
    const res = !set ? `No parking set. Spokane sets <b>no minimum</b> in most zones (SMC 17C.230.110); pick a number to see what fits and what it costs.`
      : !k.want ? "No parking: no spaces and no cost."
      : `${mode === "per" ? `${n0(st.units)} homes × ${perTxt(p.per)} = <strong>${spaces(k.want)}</strong>.` : `<strong>${spaces(k.want)}</strong> for ${n0(st.units)} homes, ${perTxt(k.want / st.units)} a home.`} `
        + (k.short ? (k.where === "podium" && !k.fit ? `A podium needs a floor of parking under the homes, and this building has no room for one: <span class="pk__short">${spaces(k.short)} short</span>. Below are ways to get there.`
            : k.where === "under" && !k.fit ? `This lot is too small for a ramp and ${D.parking.rampMin} spaces a level: <span class="pk__short">${spaces(k.short)} short</span>. Below are ways to get there.`
            : `${k.where === "tuck" ? "Tuck-under spaces and the land beside them fit" : k.where === "podium" ? "A podium and the land beside it fit" : k.where === "under" ? `${D.parking.maxLevels} levels underground fit` : "A surface lot here fits"} ${n0(k.fit)}: <span class="pk__short">${spaces(k.short)} short</span>. Your plan stays as you set it; below are ways to get there.`)
          : k.where === "tuck" ? (k.inN ? `A row of <b>${n0(k.inN)}</b> tucked under the back of the building and <b>${n0(k.have - k.inN)}</b> in a lot beside it.` : `All ${n0(k.have)} fit in a lot beside the building, so none need tucking under.`)
          : k.where === "podium" ? `The concrete ground floor holds <b>${n0(k.deck)}</b>${k.have > k.inN ? `, the lot beside it the other ${n0(k.have - k.inN)}` : k.deck > k.have ? `, ${n0(k.deck - k.have)} more than you asked for` : ""}. The homes are on the ${st.floors - 1} ${st.floors - 1 === 1 ? "floor" : "floors"} above.`
          : k.where === "under" ? `All ${n0(k.have)} fit on <b>${k.levels === 1 ? "one level" : `${k.levels} levels`}</b> underground (${n0(k.perLevel)} a level, after the ramp), which adds <b>${k.levels * D.parking.underMonths} months</b> to construction.`
          : `All ${n0(k.have)} fit in a surface lot beside the building.`)
        + (k.acc ? ` ${k.acc === 1 ? "One is" : `${n0(k.acc)} are`} accessible${k.van ? `, ${k.van === k.acc ? (k.acc === 1 ? "wide enough for a van" : "all van-sized") : `${n0(k.van)} van-sized`}` : ""}.` : "");
    let fixes = "";
    if (k.short) {
      const f = E.parkFixes(st, ctx()).map((x, i) => Object.assign({ i }, x)).filter((x) => !E.LAYOUTS.includes(x.kind)), mine = mode === "per" ? `${perTxt(p.per)} per home` : `${spaces(p.count)}`;
      const lab = (x) => x.kind === "fewer" ? ["Fewer homes", `A smaller building leaves room. Keeps your ${mine}.`]
        : x.kind === "taller" ? ["A taller building", `${x.floors} floors on a smaller footprint leaves more land. Keeps your ${mine}.`]
        : [x.scenario.park.per != null ? `${perTxt(x.scenario.park.per)} per home` : `${spaces(x.spaces)}`, `Fits, but relaxes your ${mine}.`];
      fixes = `<table class="pk__alts"><thead><tr><th scope="col">Ways to get there</th><th scope="col">Homes</th><th scope="col">Spaces</th><th scope="col">Parking cost</th><th scope="col">Profit</th></tr></thead><tbody>
        <tr class="is-mine"><th scope="row">Your plan as set<em>${spaces(k.short)} short; can’t be built as drawn</em></th><td>${n0(st.units)}</td><td>${n0(k.have)} of ${n0(k.want)}</td><td>—</td><td>—</td></tr>
        ${f.map((x) => { const [a1, a2] = lab(x); return `<tr><th scope="row">${a1}<em>${a2}</em><button type="button" class="pf__link pk__use" data-pfix="${x.i}">Use</button></th><td>${n0(x.units)}</td><td>${n0(x.spaces)}</td><td>${usd(x.park)}</td><td>${pct(x.margin, 1)}</td></tr>`; }).join("")}
        </tbody></table>`;
    }
    return `<div class="pk"><p class="pk__h">Parking${set ? ` <button type="button" class="pf__link pk__undo" data-preset>Clear</button>` : ""}</p>
      ${carsHtml()}
      <div class="pk__row"><span class="pk__lab" id="pk-per">${mode === "per" ? "Spaces per home" : "Spaces in all"}</span>
        ${mode === "per" ? `<div class="pf__chips" role="group" aria-labelledby="pk-per">${PER.map((v) => `<button type="button" class="pf__chip" data-pper="${v}" aria-pressed="${!custom && p.per === v}">${v === 0 ? "None" : perTxt(v)}</button>`).join("")}<button type="button" class="pf__chip" data-pcustom aria-pressed="${custom}">Custom</button></div>` : ""}
        ${mode === "count" || custom ? `<span class="pf__inw"><input class="pf__in pk__num" id="pf-pnum" type="number" inputmode="decimal" min="0" step="${mode === "per" ? 0.05 : 1}" value="${mode === "per" ? (p.per ?? "") : p.count}" data-pnum aria-labelledby="pk-per"><span class="pf__u">${mode === "per" ? "a home" : "spaces"}</span></span>` : ""}</div>
      <div class="pk__row"><span class="pk__lab" id="pk-where">Where cars go</span>
        <div class="pf__chips" role="group" aria-labelledby="pk-where">${Object.entries(WHERE).map(([w, l]) => `<button type="button" class="pf__chip" data-pwhere="${w}" aria-pressed="${w === k.where}">${l}</button>`).join("")}</div>
        <div class="pf__seg2" role="group" aria-label="Count parking"><button type="button" data-pmode="per" aria-pressed="${mode === "per"}">Per home</button><button type="button" data-pmode="count" aria-pressed="${mode === "count"}">Total spaces</button></div></div>
      <p class="pk__res">${res}</p>
      ${m.rent && set && k.want ? paidHtml(m) : ""}
      ${set && k.want ? sketch(m) : ""}${fixes}
      ${set && k.want ? layoutsHtml(m) : ""}
      ${stepsHtml(m)}
      ${parkSay(m)}${sellParkHtml(m)}
    </div>`;
  }
  // Issue 396, PR 2: say each number once. The building cost a sq. ft. on the card is this design's own, the one its
  // parts add up to. The engine keeps a.cost, the typical figure for the type that scales every part, so a reader's
  // figure for this design is turned into that scale (exactly: every part is in proportion to it).
  const costSf = (m) => (m.build ? m.build.total / m.build.gfa : m.a.cost);
  const setCostSf = (v, m) => { st.ov.cost = m.build ? v * m.a.cost / costSf(m) : v; };
  function sellParkHtml(m) {   // for sale: what buyers might pay for parking, set in Parking, with what the spaces cost
    if (m.rent || !m.pk || !m.pk.have) return "";
    const a = m.a;
    return `<div class="pf__sliders">${slider("ov.parkSale", "Parking adds to each sale", usd(a.parkSale || 0), 0, 80000, 1000, a.parkSale || 0, a.parkSale ? "a home" : "a home, until you know")}</div>${parkMoney(m)}`;
  }
  function parkMoney(m) {   // for sale: what parking costs, and the premium that pays it back (rentals: parkSay)
    if (!m.pk || !m.pk.have) return "";
    const be = E.parkBreakEven(st, ctx()), k = m.pk, each = m.park / k.have;
    const zero = E.evaluate(Object.assign({}, st, { ov: Object.assign({}, st.ov, { [m.rent ? "parkFee" : "parkSale"]: 0 }) }), ctx());
    const pay = !be ? `Even a high ${m.rent ? "fee" : "price"} wouldn’t pay them back.`
      : be.value === 0 ? "They pay for themselves even at no charge."
      : m.rent ? `A fee of <b>$${n0(Math.ceil(be.value))} a month</b> pays back what they cost; at $0, profit would be ${pct(zero.margin, 1)} of cost.`
      : `They pay for themselves if buyers pay about <b>${usd(Math.round(be.value / 100) * 100)} more</b> for each home. We don’t assume they will; move the slider if your sales evidence says so.`;
    return `<p class="pk__note"><b>Parking:</b> ${spaces(k.have)} cost <b>${usd(m.park)}</b> to build, ${usd(each)} each.${m.rent && m.a.parkFee ? ` At $${n0(m.a.parkFee)} a month they bring in about ${usd(k.have * m.a.parkFee * 12 * (1 - m.a.vac) * (m.a.parkTake ?? 1))} a year.` : ""} ${pay}${be ? ` With no parking at all, profit would be ${pct(be.noParking, 1)}.` : ""}</p>`;
  }

  // ---- issue 396, PR 1: the answer, always on screen ---------------------------------------
  // A bar pinned to the top of Test my building and the spreadsheet: the verdict in one line, what the reader's last
  // change did to it (with Undo), and every change since the card opened (with Reset all). A change is any edit
  // to the design or a number; moving the same thing twice is still one change, and moving it back drops it.
  let BASE = null, LAST = null, STEP = null, LOG = [];   // BASE: as the card opened; LAST: as last drawn
  const snap = () => { const m = model(); return { st: JSON.parse(JSON.stringify(st)), lot, margin: m.margin, spaces: m.pk ? m.pk.have : 0, costSf: costSf(m) }; };
  const restore = (s) => { Object.keys(st).forEach((k) => delete st[k]); Object.assign(st, JSON.parse(JSON.stringify(s.st))); lot = s.lot; WI = null; };
  const STKEYS = [["type", "Building type"], ["tenure", "Rent or sell"], ["prog", "Incentives"], ["ground", "Ground floor"], ["plat", "Own lots or condos"],
    ["units", "Homes"], ["size", "Size"], ["floors", "Floors"], ["park", "Parking"], ["mix", "Homes by bedroom"]];
  const OVNAME = { rentBy: "Rent by bedroom", parkTake: "Spaces rented", hold: "Sell after" };
  const minus = (s) => s.replace("-", "−");
  const field = (k) => { for (const [, rows] of FIELDS) { const r = rows.find((x) => x[0] === k); if (r) return r; } return null; };
  function stepKeys(a, b) {   // what changed between two snapshots, most telling first
    const J = JSON.stringify, out = [];
    if (a.lot.mode !== b.lot.mode) out.push("mode");
    if (!!a.lot.p2p !== !!b.lot.p2p && a.st.prog === b.st.prog) out.push("prog");
    STKEYS.forEach(([k]) => { if (J(a.st[k]) !== J(b.st[k])) out.push(k); });
    Object.keys(b.st).forEach((k) => { if (k !== "ov" && !STKEYS.some(([x]) => x === k) && J(a.st[k]) !== J(b.st[k])) out.push(k); });
    new Set([...Object.keys(a.st.ov || {}), ...Object.keys(b.st.ov || {})]).forEach((k) => { if (J(a.st.ov[k]) !== J(b.st.ov[k])) out.push(`ov.${k}`); });
    return out;
  }
  const keyName = (k) => k === "mode" ? "You are" : k.startsWith("ov.") ? OVNAME[k.slice(3)] || (field(k.slice(3)) || [, "A number"])[1] : (STKEYS.find(([x]) => x === k) || [, (field(k) || [, "A number"])[1]])[1];
  function keyVal(k, s) {   // a snapshot's value for one key, in words; "" when it has no short form
    const v = k.startsWith("ov.") ? s.st.ov[k.slice(3)] : s.st[k];
    if (k === "mode") return (MODES.find(([x]) => x === s.lot.mode) || [, ""])[1];
    if (k === "type") return (typeOf(v) || {}).name || "";
    if (k === "tenure") return v === "rent" ? "Rent" : "Sell";
    if (k === "prog") return (PROGRAMS.find((g) => g.id === v) || { name: "" }).name.replace("Market rate", "None");
    if (k === "size") return `${n0(v)} sq. ft.`;
    if (k === "park") return `${n0(s.spaces)} ${s.spaces === 1 ? "space" : "spaces"}`;
    if (k === "ground") return v === "retail" ? "Retail" : "Homes";
    if (k === "plat") return v === "condo" ? "Condos" : "Own lots";
    if (k === "ov.cost") return `$${n0(s.costSf)} a sq. ft.`;
    if (typeof v !== "number") return "";
    if (k === "ov.hold") return `${v} years`;
    const f = k.startsWith("ov.") ? field(k.slice(3)) : field(k), key = k.replace("ov.", ""), unit = f ? f[2] : "";
    if (!f) return n0(v);
    return isPct(key) ? `${+(v * 100).toFixed(2)}%` : unit.startsWith("$") ? `$${n0(v)}${unit.includes("sq. ft.") && !unit.includes("wall") ? " a sq. ft." : unit.includes("month") ? " a month" : unit === "$ a home" ? " a home" : ""}`
      : `${n0(v)}${unit && !unit.startsWith("%") ? ` ${unit}` : ""}`;
  }
  function track() {   // called by draw(): did the reader change something since the last draw?
    const now = snap();
    if (!BASE) { BASE = LAST = now; STEP = null; LOG = []; return; }
    const ks = stepKeys(LAST, now);
    if (!ks.length) { LAST = now; return; }
    const k = ks[0], log = LOG.map((x) => Object.assign({}, x)), at = log.findIndex((x) => x.k === k);
    STEP = { k, prev: LAST, log: LOG, from: keyVal(k, LAST), to: keyVal(k, now), m0: LAST.margin, m1: now.margin };
    if (at < 0) log.push({ k, from: STEP.from, to: STEP.to, first: LAST });
    else log[at].to = STEP.to;
    LOG = log.filter((x) => stepKeys(x.first, now).includes(x.k));
    LAST = now;
  }
  function barHtml(m) {
    const s = E.stress(st, ctx()), v = E.verdict(st, ctx(), m, s), [word, tone] = VERD[v];
    const loss = m.profit >= 0 ? `a profit of ${usd(m.profit)}` : `a loss of ${usd(-m.profit)}`;
    const step = STEP && STEP.m1 === m.margin ? (() => {
      const what = STEP.from && STEP.to ? `${esc(keyName(STEP.k))} ${esc(STEP.from)} → <b>${esc(STEP.to)}</b>` : esc(keyName(STEP.k));
      const moved = Math.abs(STEP.m1 - STEP.m0) < 0.0005 ? `left profit on cost at ${minus(pct(m.margin, 1))}` : `moved profit on cost ${minus(pct(STEP.m0, 1))} → <b>${minus(pct(STEP.m1, 1))}</b>`;
      return `<p class="pf__did">${what} ${moved} <button type="button" class="pf__link" data-undo-step>Undo</button></p>`;
    })() : "";
    const n = LOG.length, list = n ? `<details class="pf__chg"${CHG_OPEN ? " open" : ""}><summary>${n} ${n === 1 ? "change" : "changes"}</summary><ul>${LOG.map((x) => `<li>${esc(keyName(x.k))}${x.from && x.to ? `: ${esc(x.from)} → ${esc(x.to)}` : ""}</li>`).join("")}</ul></details>
      <button type="button" class="pf__link" data-reset-all>Reset all</button>` : "";
    // on phones the bar is one line (.pf__barp); beside the answer column (1,200 px and up) only what changed shows (is-quiet: nothing has)
    return `<div class="pf__bar ${tone}${step || n ? "" : " is-quiet"}" data-v="${v}">
      <div class="pf__barh"><p class="pf__barl"><b>${minus(pct(m.margin, 1))}</b> <span class="pf__barw">profit on cost · ${loss}</span><span class="pf__barp">on cost · ${word.toLowerCase()}</span></p>${tab === "p" ? `<button type="button" class="pf__link pf__bard" data-details aria-expanded="${ANS_OPEN}">${ANS_OPEN ? "Hide details" : "Details"}</button>` : ""}</div>
      <p class="pf__bars">${word} · target ${pct(m.a.margin)}</p>
      <div class="pf__barx"></div>
      ${step}${n ? `<div class="pf__chgs">${list}</div>` : ""}
    </div>`;
  }
  let CHG_OPEN = false, ANS_OPEN = false;   // ANS_OPEN: on phones the full answer opens from the bar (issue 409, PR 3)
  const PHONE = window.matchMedia ? window.matchMedia("(max-width: 640px)") : { matches: false };
  const SEC = new Set(["b"]);

  // ---- issue 396, PR 5: Make it pencil, one number at a time ---------------------------------------
  // What one number would need to be to meet the target, every other number held as it is. Costs round down and prices
  // up, so the value offered always gets there. Locked numbers are never changed: they say so, with Unlock.
  let PEN = null;   // the row whose Make it pencil box is open
  const PENS = { price: () => (st.tenure === "rent" ? "Rent" : "Sale price"), cost: () => "Building cost", land: () => "Land", soft: () => "Design, engineering, and legal", rate: () => "Construction loan rate" };
  const penKeys = () => Object.keys(PENS).filter((k) => !(k === "land" && lot.B));
  function pencil(k) {
    const key = lkOvKey(k), r = E.solveFor(st, ctx(), key), m = model(), a = m.a;
    if (!r) return null;
    const sfOf = (v) => costSf(m) * v / a.cost, raw = k === "cost" ? sfOf(r.v) : r.v, from = k === "cost" ? costSf(m) : r.from;
    const up = k === "price";
    const step = k === "cost" ? 1 : k === "land" ? 1000 : k === "soft" ? 0.001 : k === "rate" ? 0.0001 : st.tenure === "rent" ? 5 : 1000;
    const v = r.ok ? (up ? Math.ceil(raw / step) * step : Math.floor(raw / step + 1e-9) * step) : raw;
    const show = k === "cost" ? `$${n0(v)} a sq. ft.` : k === "soft" ? pct(v, 1) + " of building cost" : k === "rate" ? pct(v, 2) : k === "price" ? `$${n0(v)} ${st.tenure === "rent" ? "a month" : "a home"}` : `$${n0(v)}`;
    return { k, name: PENS[k](), from, v, ok: r.ok, already: !!r.already, margin: r.margin, show, chg: from ? v / from - 1 : 0, locked: MLK.has(k) };
  }
  const fromShow = (p) => (p.k === "cost" ? `$${n0(p.from)} a sq. ft.` : p.k === "soft" ? pct(p.from, 1) : p.k === "rate" ? pct(p.from, 2) : `$${n0(p.from)}`);
  const chgTxt = (c) => `${c < 0 ? "−" : "+"}${Math.round(Math.abs(c) * 100)}%`;
  function usePencil(k) {
    const p = pencil(k);
    if (!p || !p.ok || p.locked) return;
    if (k === "cost") setCostSf(p.v, model()); else st.ov[lkOvKey(k)] = p.v;
  }
  function penBox(k) {   // under a row: what it would take, with Use it
    const p = pencil(k), goal = target();
    if (!p) return "";
    const out = p.already ? `<p class="pf__penv">It already meets the target.</p>`
      : p.ok ? `<p class="pf__penv"><b>${esc(p.show)}</b>, ${chgTxt(p.chg)}</p><p class="pf__penq">Everything else held as it is.</p>`
      : `<p class="pf__penv">Out of reach: even at ${esc(p.show)}, profit on cost only reaches ${minus(pct(p.margin, 1))}.</p>`;
    return `<div class="pf__pen" role="group" aria-label="Make it pencil: ${esc(p.name.toLowerCase())}">
      <p class="pf__penh">Make it pencil: ${esc(p.name.toLowerCase())}</p>
      <p class="pf__penq">What it would need to be for ${pct(goal)} profit on cost.</p>${out}
      <p class="pf__pena">${p.ok && !p.already ? `<button type="button" class="pf__btn" data-pen-use="${k}">Use it</button>` : ""}<button type="button" class="pf__link" data-pen-x>${p.ok && !p.already ? "Cancel" : "Close"}</button></p></div>`;
  }
  function pensHtml(m) {   // the answer's top three
    if (m.margin >= m.a.margin) return "";
    const all = penKeys().map(pencil).filter((p) => p && !p.already);
    all.sort((x, y) => (x.ok ? Math.abs(x.chg) : 9) - (y.ok ? Math.abs(y.chg) : 9));
    const li = (p) => p.locked ? `<li class="is-held">${LOCK_SVG}<span>${esc(p.name)} is locked at ${fromShow(p)}, so it isn’t changed</span><button type="button" class="pf__link" data-lk="${p.k}">Unlock</button></li>`
      : p.ok ? `<li><span>${esc(p.name)} <b>${esc(p.show)}</b> (${chgTxt(p.chg)})</span><button type="button" class="pf__link" data-pen-try="${p.k}">Try</button></li>`
      : `<li class="is-out"><span>${esc(p.name)}: ${Math.abs(p.margin) < 0.0005 ? "breaks even" : minus(pct(p.margin, 1))} even ${p.k === "land" ? "if free" : `at ${esc(p.show)}`}</span></li>`;
    return `<div class="pf__pens"><p class="pf__lbl">What would make it pencil</p><ul>${all.slice(0, 3).map(li).join("")}</ul></div>`;
  }
  function heldHtml() {   // Find what pencils: what the reader locked on Test my building
    const t = locks.type && typeOf(locks.type), out = [];
    if (t) out.push(t.name.toLowerCase());
    if (locks.prog) out.push((PROGRAMS.find((g) => g.id === locks.prog) || { name: "" }).name.replace("Market rate", "no incentives"));
    if (locks.size) out.push(`${n0(locks.size)} sq. ft. homes`);
    if (locks.floors) out.push(`${locks.floors} ${locks.floors === 1 ? "floor" : "floors"}`);
    MLK.forEach((k) => { const p = pencil(k); if (p) out.push(`${p.name.toLowerCase()} ${fromShow(p)}`); });
    return out.length ? `<p class="pf__q pf__held">${LOCK_SVG}Also locked: ${esc(out.join(", "))}${/\.$/.test(out[out.length - 1]) ? "" : "."} <button type="button" class="pf__qb" data-tab-go="p">Change on Test my building</button></p>` : "";
  }   // the sections the reader has open (Simple); Building opens first

  // ---- tab: Does it pencil? -------------------------------------------------------------

  // ---- Guided (issue 363, then 396): every part but the answer folds into a line carrying its key figure; "Open every
  // section" (stored as "adv", as Advanced was) opens them all and shows the extras: what moves it most, the named scenarios
  // and the wider search. The choice is remembered on the reader's device; folds the reader opens stay open.
  let MODE = (() => { try { return localStorage.getItem("pfMode") === "adv" ? "adv" : "simple"; } catch (e) { return "simple"; } })();
  const OPEN = new Set();
  const adv = () => MODE === "adv";
  const fold = (key, title, sum, html) => (html ? `<details class="pf__fold" data-fold="${key}"${adv() || OPEN.has(key) ? " open" : ""}><summary><span class="pf__ft">${title}</span><span class="pf__fs">${sum}</span><span class="pf__chev" aria-hidden="true"></span></summary><div class="pf__fb">${html}</div></details>` : "");
  function foldSec(html, key, sum) {   // a whole section as one fold, its heading (to the question mark) the title; Advanced keeps the section
    if (adv()) return html || "";
    const x = /^\s*<section class="([^"]*)"><h3 class="pf__h"><span>[^<]*<\/span>([^<]*)<\/h3>([\s\S]*)<\/section>\s*$/.exec(html || "");
    return x ? `<section class="${x[1]} pf__sec--fold">${fold(key, x[2].replace(/\?.*/, "?"), sum, x[3])}</section>` : html || "";
  }

  // ---- incentives (issue 363, step 4b): MFTE and Parking 2 People can both apply; tax credits stand alone --------
  // st.prog joins the picked programs with "+" (see PROGRAMS in the engine); these turn it into checkboxes and back.
  const incParts = () => { const p = (st.prog || "market").split("+"); return { mfte: p.find((x) => x.startsWith("mfte")) || null, p2p: p.includes("p2p"), lihtc: p.includes("lihtc") }; };
  const incId = (o) => o.lihtc ? "lihtc" : [o.mfte, o.p2p && "p2p"].filter(Boolean).join("+") || "market";
  const progOf = (id) => PROGRAMS.find((g) => g.id === id);
  const progOpen = (id, site) => !!progOf(id) && !E.progNo(progOf(id), st, site ? { snap: SNAP, site } : ctx());
  function incSet(o) {   // pick a set of programs, dropping any part this building can't use
    if (!progOpen(incId(o))) { if (o.mfte && !progOpen(o.mfte)) o.mfte = null; if (o.p2p && !progOpen("p2p")) o.p2p = false; if (o.lihtc && !progOpen("lihtc")) o.lihtc = false; }
    st.prog = progOpen(incId(o)) ? incId(o) : "market";
  }
  function incHtml(m) {
    if (!m.rent) return `<section class="pf__sec pf__inc"><h3 class="pf__h"><span>3</span>Incentives</h3><p class="pf__no">MFTE, Parking 2 People, and tax credits apply to rentals in this estimate.</p></section>`;
    const o = incParts(), u = m.units, c = ctx(), as = (id) => E.evaluate(Object.assign({}, st, { prog: id }), c);
    const without = (k) => as(incId(Object.assign({}, o, { [k]: k === "mfte" ? null : false })));
    const gain = (k) => { const d = m.profit - without(k).profit; return `<span class="inc__fx ${d < 0 ? "is-neg" : "is-pos"}">${d < 0 ? "−" : "+"}${usd(Math.abs(d)).replace("−", "")}</span>`; };
    const bed = ["studio", "one-bedroom", "two-bedroom", "three-bedroom"][E.beds(st.size)], L = D.rentLimits || {}, ua = Math.round(E.tenantUtil(m.a));
    const paid = m.a.elecBy === "tenant" ? (m.a.wsgBy === "tenant" ? "utilities" : "electricity") : "water, sewer, and garbage";
    const lim = (row, pctOf) => ua > 0 ? `$${n0(row[E.beds(st.size)] - ua)} for a ${bed} (the city’s limit at ${pctOf}, $${n0(row[E.beds(st.size)])}, less $${n0(ua)} for the ${paid} its tenant pays)`
      : `$${n0(row[E.beds(st.size)])} for a ${bed} (${pctOf})`;
    const parkSite = Object.assign({}, lot, { p2p: true });
    const row = (k, on, open, why, title, sub, body) => `<div class="inc__row${open ? "" : " is-off"}">
        <label class="inc__top"><input type="checkbox" data-inc="${k}"${on ? " checked" : ""}${open ? "" : " disabled"}><span class="inc__t"><b>${title}</b> ${sub}</span>${on ? gain(k) : `<span class="inc__fx">${open ? "Not picked" : "Not here"}</span>`}</label>
        ${on || adv() ? `<div class="inc__body">${open ? body : `<p class="inc__say">Not here: ${why}.</p>`}</div>` : ""}</div>`;   // Simple: a sentence only for what's picked
    // MFTE: 12 years with homes set aside, or 8 in the targeted area with none
    const m12 = progOpen("mfte12"), m8 = progOpen("mfte8"), yrs = o.mfte || (m12 ? "mfte12" : "mfte8");
    const nM = o.mfte === "mfte12" ? (o.p2p ? as("mfte12").setAside : m.setAside) : 0;
    const mBody = `${m12 && m8 ? `<div class="pf__seg2 inc__yrs" role="group" aria-label="MFTE term">${[["mfte8", "8 years"], ["mfte12", "12 years"]].map(([id, t]) => `<button type="button" data-mfte="${id}" aria-pressed="${yrs === id}">${t}</button>`).join("")}</div>` : ""}
        <p class="inc__say">${yrs === "mfte8" ? "No affordable homes needed for 8 years in this targeted area." : `${o.mfte ? `${n0(nM)} of ${n0(u)} homes` : "About a quarter of the homes"} rent at or below ${L.mfte80 ? lim(L.mfte80, "80% of median income") : "the limit (80% of median income)"} for 12 years.`} Property tax is on the land only while it lasts.</p>`;
    // Parking 2 People: no sales tax on the homes; half rent at or below 115% of median income for 10 years
    const pOpen = progOpen("p2p", parkSite), saved = o.p2p ? without("p2p").stax - m.stax : 0;
    const nP = o.p2p ? (o.mfte ? as("p2p").setAside : m.setAside) : Math.max(2, Math.ceil(u * ((D.p2p && D.p2p.share) || 0.5)));
    const pBody = `<p class="inc__say">${o.p2p ? `Defers ${usd(saved)} of sales tax. ` : "No sales tax on building the homes. "}Half the homes (${n0(nP)}) rent at or below ${L.mod115 ? lim(L.mod115, "115% of median income") : "the limit (115% of median income)"} for 10 years.</p>
        <p class="inc__fine">Only for lots that were public surface parking on or before June 9, 2022. Ticking this says this one was.</p>`;
    const lOpen = progOpen("lihtc");
    const lBody = `<p class="inc__say">Every home rents at or below the 60% limit, and it needs a bond award. Not combined with the others in this estimate.</p>`;
    const mWhy = E.progNo(progOf("mfte12"), st, c), pWhy = E.progNo(progOf("p2p"), st, { snap: SNAP, site: parkSite }), lWhy = E.progNo(progOf("lihtc"), st, c);
    const both = o.mfte && o.p2p, none = both ? as("market") : null;
    return `<section class="pf__sec pf__inc"><h3 class="pf__h"><span>3</span>Incentives</h3>
      ${row("mfte", !!o.mfte, m12 || m8, mWhy, "MFTE", "property tax break", mBody)}
      ${row("p2p", o.p2p, pOpen, pWhy, "Parking 2 People", "sales tax deferral", pBody)}
      ${row("lihtc", o.lihtc, lOpen, lWhy, "4% tax credits", "", lBody)}
      ${both ? `<p class="inc__tog"><b>Together:</b> ${n0(m.setAside)} of ${n0(u)} homes affordable${m.setAsideBoth ? `, ${n0(m.setAsideBoth)} of them counting for both programs at the lower MFTE rent` : ""}; profit about <strong>${usd(m.profit)}</strong> (${pct(m.margin, 1).replace("-", "−")} on cost), against ${usd(none.profit)} with neither.</p>` : ""}
    </section>`;
  }
  function simpleHtml() {
    settle();
    const b = bounds(), m = model(), t = m.t, a = m.a, rent = m.rent, d = defaults();
    const fit = TYPES().filter((x) => !why(x)), nofit = TYPES().filter((x) => why(x) && !(x.onlyDowntown && lot.P.fam !== "dt"));
    const used = Math.round(m.used * 100);
    const cmpH = compareHtml(), byH = buyersHtml(m, cmpH ? 6 : 5);
    const span = m.P0 + m.C + m.L + (rent ? m.holdYrs * 12 : 0);
    const tl = [["Design and permits", m.P0, "pre"], ["Construction", m.C, "build"], [rent ? "Lease-up" : "Sales", m.L, "lease"]];
    if (rent) tl.push(["Own and rent", m.holdYrs * 12, "hold"]);
    const unitsNote = t.units[0] === t.units[1] ? "set by type" : b.units[1] === t.units[1] ? "most for this type" : `${b.units[1]} fit`;
    const ret = m.back <= 0 ? `Investors would put in ${usd(m.eqIn)} and lose it.`
      : m.back < m.eqIn ? `Investors put in ${usd(m.eqIn)} and get back ${usd(m.back)} over ${(span / 12).toFixed(1)} years: a loss.`
      : `Investors put in ${usd(m.eqIn)} and get back ${usd(m.back)} over ${(span / 12).toFixed(1)} years${m.irr == null ? "" : `, a return of about <strong>${pct(m.irr)}</strong> a year`}.`;
    const sale = rent && m.back > 0 ? ` That includes selling the building after ${m.holdYrs} years, at a cap rate ${pct(a.exit, 2)} higher than today’s.` : "";
    const nOv = Object.keys(st.ov).length;
    // The line each fold shows while closed: its key figure.
    const k = m.pk || {}, mixC = rent && SNAP.uw ? E.mix(st, ctx()) : null, bx = SNAP.sales || SNAP.income ? E.buyers(st, ctx(), { down: BDOWN ?? (D.buyers || {}).down ?? 0.1 }) : null;
    const cx = cmpH ? E.compare(st, ctx()) : null;
    const sum = {
      ground: st.ground === "retail" && m.retail ? `Retail, ${n0(m.retail.sqft)} sq. ft.` : "Homes on the ground floor",
      plat: st.plat === "condo" ? "Sold as condos" : "Each on its own lot",
      park: k.have ? `${n0(k.have)} ${k.have === 1 ? "space" : "spaces"}, ${usd(m.park)}${k.short ? `, ${n0(k.short)} short` : ""}` : "None set",
      mix: mixC ? `${mixName(mixC) || mixC.map((c, i) => c ? `${c} ${["studios", "one-beds", "two-beds", "three-beds"][i]}` : "").filter(Boolean).join(", ")}, about $${n0(a.rentHome)} a month` : "",
      build: m.build ? `${usd(m.build.total)}, $${n0(costSf(m))} a sq. ft.` : "",
      site: m.site ? usd(m.site.total) : "",
      ops: m.ops ? `About $${n0(Math.round(m.ops.total / 100) * 100)} a year` : "",
      more: rent ? `Cap rate ${pct(a.cap, 2)}` : "",
      wi: "Costs, sales, size, rates",
      cmp: cx ? `Rent ${pct(cx.rent.margin, 1).replace("-", "−")}, sell ${pct(cx.sell.margin, 1).replace("-", "−")} on cost` : "",
      by: bx && bx.need ? (bx.tenure === "sell" ? `Needs about ${usd(bx.need)} a home${bx.gap != null ? `, ${pct(Math.abs(bx.gap))} ${bx.gap < 0 ? "below" : "above"} ${bx.proxy ? "nearby house sales (proxy)" : "nearby condo sales"}` : ""}` : `Rent needed about $${n0(bx.need)} a month`) : "",
      tl: `${m.P0 + m.C + m.L} months to ${rent ? "fill" : "sell"}; ${m.back <= m.eqIn ? "investors lose money" : m.irr == null ? `${usd(m.back)} back` : `about ${pct(m.irr)} a year`}`,
    };
    // Issue 396, PR 3: seven sections in a developer's order, each a heading with its key figure; every part of the
    // old card is in one of them. Simple opens Building; Advanced opens all.
    const sv = E.stress(st, ctx()), months = m.P0 + m.C + m.L;
    const inner = (html, key, sum) => {   // a part that was its own numbered section, now a fold inside one
      const x = /^\s*<section class="([^"]*)"><h3 class="pf__h"><span>[^<]*<\/span>([^<]*)<\/h3>([\s\S]*)<\/section>\s*$/.exec(html || "");
      return x ? `<div class="${x[1].replace("pf__sec", "pf__sub")}">${fold(key, x[2].replace(/\?.*/, "?"), sum, x[3])}</div>` : "";
    };
    const incB = (/^\s*<section class="[^"]*"><h3 class="pf__h"><span>[^<]*<\/span>[^<]*<\/h3>([\s\S]*)<\/section>\s*$/.exec(incHtml(m)) || [, ""])[1];
    const S = [
      ["b", "Building", `${n0(st.units)} ${st.units === 1 ? "home" : "homes"} · ${n0(m.gfa)} sq. ft.`, "type, rent or sell, size, floors, bedrooms, ground floor, lots", `
        ${choiceRow("type", "Building type", nofit.length ? `Crossed out: ${nofit.map((x) => `${x.name.toLowerCase()} (${why(x)})`).join("; ")}.` : "", `<div class="pf__chips pf__chips--grid" role="group" aria-label="Building type">${fit.map((x) => `<button type="button" class="pf__chip" data-type="${x.id}" aria-pressed="${x.id === st.type}">${x.name}</button>`).join("")}${nofit.map((x) => `<button type="button" class="pf__nofit" disabled title="${esc(why(x))}">${x.name}</button>`).join("")}</div>`, lockBtn("type", "building type"), true)}
        ${adv() ? `<p class="pf__what"><b>${t.name}.</b> ${esc(t.what)}</p>` : ""}
        ${choiceRow("tenure", "Rent or sell", "", `<div class="pf__seg2" role="group" aria-label="Rent or sell"><button type="button" data-ten="rent" aria-pressed="${rent}">Rent</button><button type="button" data-ten="sell" aria-pressed="${!rent}">${t.id === "town" ? "Sell" : "Sell as condos"}</button></div>`, lockBtn("tenure", rent ? "renting" : "selling"))}
        ${cond() ? `<p class="pf__no pf__no--warn">${COND[cond()][1]}</p>` : ""}
        ${noLimit() ? `<p class="pf__use">Zoning sets no height limit here.</p>`
          : `<p class="pf__use">${n0(st.units)} homes of about ${n0(st.size)} sq. ft. use ${used}% of the floor area zoning allows.${used >= 97 ? ` <span class="pf__max">Maxed out</span>` : ""}</p>
        <div class="pf__usebar" aria-hidden="true"><i style="width:${Math.min(100, used)}%"></i></div>`}
        <div class="pf__rows">
          ${numRow("units", "Homes", unitsNote, st.units, "", b.units[0], b.units[1], 1)}
          ${numRow("size", "Size", "a home, on average", st.size, "sq. ft.", b.size[0], b.size[1], 10)}
          ${numRow("floors", "Floors", b.floors[1] < t.floors[1] ? `zoning allows ${b.floors[1]}` : "", st.floors, "", b.floors[0], b.floors[1], 1)}
        </div>
        ${fold("mix", "Homes by bedroom", sum.mix, mixHtml(m))}
        ${fold("ground", "Ground floor", sum.ground, groundHtml(m))}
        ${fold("plat", "Own lots or condos", sum.plat, platHtml(st))}`],
      ["p", "Parking", k.have ? `${n0(k.have)} ${k.have === 1 ? "space" : "spaces"} · ${usd(m.park)}` : "None set", "where cars go, spaces, cost, cars nearby", `${k.set ? choiceRow("park", "Keep my parking choices", "", "", lockBtn("park", "parking")) : ""}${parkHtml(m).replace(/<p class="pk__h">Parking(.*?)<\/p>/, (x, b) => (b ? `<p class="pk__h pk__h--clr">${b.trim()}</p>` : ""))}`],
      ["i", "Incentives", !rent ? "Rentals only" : PROG_SHORT[st.prog] ? (PROGRAMS.find((g) => g.id === st.prog) || {}).name : "None picked", "MFTE, Parking 2 People, tax credits", rent ? `${choiceRow("prog", "Keep my incentives", "", "", lockBtn("prog", "incentives"))}<div class="pf__inc">${incB}</div>`
        : `<p class="pf__no pf__no--rent">MFTE, Parking 2 People and tax credits apply to rentals; this design is for sale. <button type="button" class="pf__link" data-ten="rent">Switch to rent</button></p>`],
      ["c", "Costs", usd(m.tdc), "land, building cost, design, construction parts, site prep", `${lotHtml(m)}<div class="pf__rows">
          ${lot.B ? "" : numRow("ov.land", "Land", "the lot’s price", a.land ?? m.land, "", 0, null, 1000)}
          ${((c) => slider("costSf", "Building cost", "", 120, Math.max(500, Math.ceil(c / 5) * 5), 5, c, "a sq. ft. of floor, this design", "cost"))(costSf(m))}
          ${numRow("ov.soft", "Design, engineering, and legal", "of building cost", a.soft, "%", 0, null, 0.5)}
        </div>
        ${fold("build", "Construction", sum.build, buildHtml(m))}
        ${fold("site", "Site prep", sum.site, siteHtml(m))}`],
      ["n", "Income", rent ? `$${n0(a.rentHome)} a month` : `${usd(a.saleHome)} a home`, rent ? "rent, cap rate, running costs, who could rent it" : "sale price, who could buy it", `<div class="pf__rows">
          ${rent ? slider("ov.rentHome", "Rent", `$${n0(a.rentHome)}`, Math.round(d.rentHome * 0.5 / 25) * 25, Math.round(d.rentHome * 1.6 / 25) * 25, 25, a.rentHome, "a month, on average")
                 : slider("ov.saleHome", "Sale price", usd(a.saleHome), Math.round(d.saleHome * 0.5 / 5000) * 5000, Math.round(d.saleHome * 1.6 / 5000) * 5000, 5000, a.saleHome, "a home")}
          ${rent ? slider("ov.cap", "Cap rate", pct(a.cap, 2), 0.045, 0.08, 0.0025, a.cap, "a typical assumption") : ""}
        </div>
        ${fold("ops", "Operating costs", sum.ops, opsHtml(m))}
        ${inner(byH, "by", sum.by)}`],
      ["m", "Money and time", `${months} months`, `loan rate, profit needed${rent ? ", sell after" : ""}, timeline, returns`, `
        <div class="pf__tlbar" aria-hidden="true">${tl.map(([, v, c]) => `<i class="pf__tl pf__tl--${c}" style="width:${(v / span * 100).toFixed(2)}%"></i>`).join("")}</div>
        <p class="pf__key">${tl.map(([l, v, c]) => `<span><i class="pf__tl--${c}"></i>${l}, ${c === "hold" ? `${m.holdYrs} years` : `${v} months`}</span>`).join("")}</p>
        <p class="pf__ret">${ret}${sale}</p>
        <div class="pf__rows">
          ${slider("ov.rate", "Construction loan rate", pct(a.rate, 2), 0.03, 0.14, 0.0025, a.rate, "a year")}
          ${slider("ov.margin", "Profit needed", pct(a.margin), 0.05, 0.3, 0.01, a.margin, "of cost")}
          ${rent ? slider("ov.hold", "Sell after", `${m.holdYrs} years`, 3, 15, 1, m.holdYrs, "changes the investors’ return, not the verdict") : ""}
        </div>
        ${refiHtml(m)}`],
      ["s", "Stress test", `${minus(pct(Math.min(sv.bad.margin, sv.good.margin)))} to ${minus(pct(Math.max(sv.bad.margin, sv.good.margin)))}`, "what if, good and bad times, rent or sell", `
        ${adv() ? movesHtml() : ""}
        ${adv() ? fold("scn", "Scenarios", "Downturn, upturn, slow sales, rate shock", scenHtml(m)) : fold("wi", "What if", sum.wi, whatIfHtml(m))}
        ${inner(cmpH, "cmp", sum.cmp)}`],
    ];
    const secOpen = (key) => adv() || SEC.has(key);
    // Issue 396, PR 6: two columns at 1,200 px and up (inputs left, the answer right, each scrolling on its own); narrower,
    // the wrappers fold away (display: contents) and CSS order puts the bar, jump links, answer and sections in one column.
    return `${viewHtml()}
      <div class="pf__cols">
      <div class="pf__left">
      <nav class="pf__jump" aria-label="Sections">${S.map(([key, title], i) => `<button type="button" class="pf__link" data-jump="${key}"><b>${i + 1}</b> ${title === "Money and time" ? "Money" : title}</button>`).join("")}</nav>
      <div class="pf__tmb${adv() ? " is-adv" : ""}">
      ${S.map(([key, title, fig, what, body], i) => `<details class="pf__sx" data-sec="${key}" id="pf-sec-${key}"${secOpen(key) ? " open" : ""}>
        <summary class="pf__sxh"><span class="pf__sxn" aria-hidden="true">${i + 1}</span><span class="pf__sxt">${title}</span><span class="pf__sxf">${fig}</span><span class="pf__chev" aria-hidden="true"></span><span class="pf__sxw"><span class="pf__sxi">Inside:</span> ${what}</span></summary>
        <div class="pf__sxb">${body}</div></details>`).join("")}
      </div>
      <div class="pf__acts"><button type="button" class="pf__btn" data-pin>Pin to compare</button><button type="button" class="pf__link" data-tab-go="a">${nOv ? `Spreadsheet (${nOv} of your own ${nOv === 1 ? "number" : "numbers"})` : "Spreadsheet"}</button><button type="button" class="pf__link" data-tab-go="f">Find something better</button>${PINS.length ? `<button type="button" class="pf__link" data-tab-go="c">Compare ${PINS.length} pinned</button>` : ""}</div>
      <p class="atlas__fine">A rough, beta estimate for curious readers, not financial advice or an appraisal. Several inputs are placeholders until local figures arrive; each is labeled in the spreadsheet. <a href="/atlas-methods">How the Atlas works: sources, checks and what changed</a>.</p>
      </div>
      <aside class="pf__right" aria-label="The answer">${barHtml(m)}
      <section class="pf__sec pf__sec--ans"><div id="pf-ans" class="pf__answ" tabindex="-1">${answerHtml(st, m)}</div>${staleHtml()}${costBar(m)}${pensHtml(m)}</section>
      </aside>
      </div>`;
  }

  // ---- Site prep (issue 336, step 5b): measured from city maps and 2022 lidar, priced as placeholders ----
  let SITE_OPEN = false;
  const MEAS = `<span class="ops__mine bp__meas">Measured</span>`;
  function siteHtml(m) {
    const s = m.site;
    if (!s) return "";
    const a = m.a, ft = (v) => `${n0(Math.round(v))} ft`, mine = (key) => (key in st.ov ? `<span class="ops__mine">Yours</span>` : "");
    const far = (d) => (d >= 330 ? "330 ft or more" : ft(d));
    const name = {
      survey: ["Survey and soil test", "before design", "siteSurvey"],
      grade: ["Grading", s.fallFt != null ? `the ground falls ${s.fallFt < 1 ? "less than a foot" : ft(s.fallFt)} across the lot (2022 lidar); priced past the first ${n0(D.site.flatFt)} ft` : "", "siteGrade"],
      water: ["Water line", `to the nearest mapped water main, ${far(s.waterFt)} from the lot, plus ${n0(D.site.toBuilding)} ft to the building`, "siteService"],
      sewer: ["Sewer line", `to the nearest mapped sewer main, ${far(s.sewerFt)} from the lot, plus ${n0(D.site.toBuilding)} ft to the building`, "siteService"],
      waterExtend: ["Extending the water main", `the main is more than ${n0(D.site.farFt)} ft away; the city decides what’s needed`, "siteExtend"],
      sewerExtend: ["Extending the sewer main", `the main is more than ${n0(D.site.farFt)} ft away; the city decides what’s needed`, "siteExtend"],
      storm: ["Storm water", `${n0(Math.round((s.foot + s.paved) / 100) * 100)} sq. ft. of roof and paving, kept on the lot`, "siteStorm"],
      sidewalk: ["Sidewalk and curb", s.gapFt ? `missing along ${ft(s.gapFt)} of the street, on the city’s map` : "already along the street, on the city’s map", "siteSidewalk"],
      extra: ["Your allowance for other site work", "", "siteExtra"],
    };
    const rows = s.lines.map(([id, c, measured]) => `<tr><td>${name[id][0]}${mine(name[id][2]) || (measured ? MEAS : EST)}${name[id][1] ? `<em>${name[id][1]}</em>` : ""}</td><td${c ? "" : ` class="pf__mut"`}>${c ? usdH(c) : "None"}</td></tr>`).join("");
    const before = E.evaluate(Object.assign({}, st, { ov: Object.assign({}, st.ov, { siteSurvey: 0, siteSurveyHome: 0, siteGrade: 0, siteService: 0, siteExtend: 0, siteStorm: 0, siteSidewalk: 0, siteExtra: 0 }) }), ctx()).margin;
    const unsure = [s.flags.includes("waterFar") || s.flags.includes("sewerFar") ? "how far a main must be extended" : "",
      s.flags.includes("steep") ? "retaining walls on a steep lot, not priced here" : ""].filter(Boolean);
    const maps = [`Whether the sewer has room for ${n0(st.units)} more ${st.units === 1 ? "home" : "homes"}: only the city can say.`,
      s.flood ? `The lot is in a mapped floodplain (FEMA zone ${s.flood}): building there needs flood permits and raised floors, not priced here.` : "No mapped floodplain touches the lot.",
      lot.B ? "Clearing what’s there now is counted once, under On the lot now." : "",
      s.missing.length ? `Not yet measured for this lot: ${s.missing.map((k) => ({ grade: "the ground’s fall", water: "the water main", sewer: "the sewer main", sidewalk: "the sidewalk" })[k]).join(", ")}. Those lines are left out, not set to zero.` : ""].filter(Boolean).join(" ");
    const most = E.maxSite(st, ctx(), a.margin);
    return `<div class="ops bp"><p class="by__lab">Site prep</p>
      <p class="by__say">Site prep adds about <strong>${usd(Math.round(s.total / 1000) * 1000)}</strong>, taking profit on cost from ${pct(before, 1)} to ${pct(m.margin, 1)}.${unsure.length ? ` It depends on ${unsure.join(" and ")}.` : ""}</p>
      <details class="bp__more"${SITE_OPEN ? " open" : ""} data-open="site"><summary>Show the parts</summary>
      <table class="by__kv ops__wf"><tbody>${rows}
        <tr class="is-tot"><td>Site prep</td><td>${usdH(s.total)}</td></tr></tbody></table>
      ${tag("siteWork")}
      <p class="by__lab">What maps can’t tell us</p>
      <p class="by__say">${maps}</p></details>
      <div class="by__box"><p>${most == null ? `<strong>The most it could spend</strong> on other site work and still meet your ${pct(a.margin)} target: none, since it falls short already.`
        : `<strong>The most it could spend</strong> on site work no map shows, such as bad soil or a longer pipe, and still meet your ${pct(a.margin)} target: about <strong>${usd(most)}</strong>.`}</p></div>
    </div>`;
  }

  // ---- Construction by part (issue 336, step 5): the answer first, the parts behind "Show the parts" ----------
  let PARTS = false;   // the reader opened the parts; kept across redraws
  const k000 = (v) => `$${n0(Math.round(v / 1000) * 1000)}`;
  const typeLabel = () => (TYPES().find((x) => x.id === st.type) || { name: "building" }).name.toLowerCase().replace(/s$/, "");
  function buildHtml(m) {
    const b = m.build;
    if (!b) return "";
    const a = m.a, k = a.cost / E.sqftCost(st.type, ctx()).cost, mine = (key) => (key in st.ov ? `<span class="ops__mine">Yours</span>` : EST);
    const per = Math.round(b.total / b.gfa), diff = b.total - b.flat, sq = (v) => n0(Math.round(v)), town = st.type === "town";
    const name = { start: ["Starting up the job", "site office, supervision, temporary power", "bStart"],
      bldg: [b.bldgs > 1 ? `Each building, ${b.bldgs}` : "The building", town ? "fire walls and an electric service for each row" : "stairs, electrical room, fire alarm", "bBldg"],
      kitchen: ["Kitchens", `${n0(st.units)} at $${n0(a.bKitchen * k)}`, "bKitchen"],
      bath: ["Bathrooms", `${n0(Math.round(b.baths))} at $${n0(a.bBath * k)}, by bedrooms`, "bBath"],
      systems: ["Each home’s systems", `${n0(st.units)} at $${n0((a.bSystems || 0) * k)}: heat, hot water, electrical panel, doors`, "bSystems"],
      wall: ["Outside walls and windows", `${sq(b.wall)} sq. ft. of wall at $${n0(a.bWall * k)}`, "bWall"],
      roof: ["Roof and foundation", `${sq(b.foot)} sq. ft. of footprint at $${n0(a.bRoof * k)}`, "bRoof"],
      rest: ["Everything else", `${sq(b.gfa)} sq. ft. of floor at $${n0(a.bRest * k)}`, "bRest"] };
    const rows = b.lines.map(([id, , , c]) => `<tr><td>${name[id][0]}${mine(name[id][2])}<em>${name[id][1]}</em></td><td>${k000(c)}</td></tr>`).join("");
    const same = [0.7, 1.4].map((f) => {
      const size = Math.round(st.size * f / 10) * 10, units = Math.max(1, Math.round(st.units * st.size / size));
      if (units === st.units) return "";
      const x = E.evaluate(Object.assign({}, st, { units, size, mix: null }), ctx()).build;
      return x ? `<tr><td>${n0(units)} ${f < 1 ? "smaller" : "larger"} homes, ${n0(size)} sq. ft.: ${n0(Math.abs(units - st.units))} ${units > st.units ? "more" : "fewer"} kitchens</td><td>${k000(x.total)}</td></tr>` : "";
    }).join("");
    const bar = (lab, v, cls) => `<div class="bp__r"><span>${lab}</span><i${cls ? ` class="${cls}"` : ""} style="width:${(v / b.gfa * 100).toFixed(1)}%"></i><span>${n0(Math.round(v / 10) * 10)}</span></div>`;
    const rest = b.gfa - b.homes - b.stairs, typ = typeLabel();
    const why = diff > 0 ? "start-up costs, stairs, and outside walls are spread over less floor" : "start-up costs, stairs, and walls are spread over more floor";
    return `<div class="ops bp"><p class="by__lab">What it costs to build</p>
      <p class="by__say">Built up from its parts, this ${st.units === 1 ? "home" : "building"} costs about <strong>${k000(b.total)}</strong>, or $${n0(per)} a sq. ft.${Math.abs(diff / b.flat) >= 0.005 ? ` That is ${pct(Math.abs(diff / b.flat))} ${diff > 0 ? "more" : "less"} a sq. ft. than a typical ${typ}: ${why}.` : ""}</p>
      <details class="bp__more"${PARTS ? " open" : ""} data-open="parts"><summary>Show the parts</summary>
      <p class="by__lab">Cost by part, ${n0(st.units)} ${st.units === 1 ? "home" : "homes"}</p>
      <table class="by__kv ops__wf"><tbody>${rows}
        <tr class="is-tot"><td>Construction</td><td>${k000(b.total)}</td></tr></tbody></table>
      ${tag("parts")}${"cost" in st.ov ? `<span class="pf__src">Every part is scaled to your $${n0(per)} a sq. ft.</span>` : ""}
      ${b.homes < b.gfa - 1 ? `<p class="by__lab">Where the floor goes</p>
      <div class="bp__bars">${bar("Homes", b.homes)}${b.stairs ? bar("Stairs", b.stairs, "o") : ""}${rest > 1 ? bar(b.stairs ? "Halls, walls, and shafts" : "Halls and walls", rest, "o") : ""}</div>
      <span class="pf__src">Sq. ft.; ${pct(b.homes / b.gfa)} of the floor is in homes. Rules on a second stair, an elevator, and accessible homes will be used only once confirmed, with the date each took effect.</span>` : ""}
      ${same ? `<p class="by__lab">Same floor, different homes</p>
      <table class="by__kv"><tbody><tr><td>${n0(st.units)} homes, ${n0(st.size)} sq. ft. (this design)</td><td>${k000(b.total)}</td></tr>${same}</tbody></table>` : ""}
      </details></div>`;
  }

  // ---- Operating costs and the permanent loan (issue 336, step 4) ----------------------------------------
  const EST = `<span class="ops__est">Estimate</span>`;
  const usdH = (v) => `$${n0(Math.round(v / 100) * 100)}`;   // operating costs to the nearest $100, as on a budget
  function opsHtml(m) {
    if (!m.rent || !m.ops || !D.operations) return "";
    const a = m.a, o = m.ops, n = m.units, flat = st.ov.opex != null;
    const tagOf = (...ks) => (ks.some((k) => k in st.ov) ? `<span class="ops__mine">Yours</span>` : tag(ks[0] === "opTurnRate" ? "opTurn" : ks[0]));
    const L = Object.fromEntries(o.lines);
    const label = {
      mgmt: `Management, ${pct(a.opMgmt)} of rent collected${tagOf("opMgmt")}`,
      wsg: `Water, sewer, and garbage, $${n0(a.opWsg / 12)} a home a month${tagOf("opWsg")}`,
      repairs: `Repairs and upkeep, $${n0(a.opRepairs)} a home${tagOf("opRepairs")}`,
      turn: `Turnover: ${n0(a.opTurnRate * 10)} in 10 homes a year at $${n0(a.opTurnCost)} each${tagOf("opTurnRate", "opTurnCost")}`,
      ins: `Insurance, ${pct(a.opIns, 2)} of what it would cost to rebuild${tagOf("opIns")}`,
      elec: a.elecBy === "tenant" ? `Common electricity for halls and outside lights${tagOf("opElecFixed")}` : `Common electricity, $${n0(a.opElecFixed)}${tagOf("opElecFixed")}, and each home’s, $${n0(a.opElecHome / 12)} a month${tagOf("opElecHome")}`,
      admin: `Accounting and legal${tagOf("opAdmin")}`,
      land: `Landscaping and snow, by open area${tagOf("opLand")}`,
      storm: `Stormwater, on ${n0(Math.round(o.paved / 100) * 100)} sq. ft. of roof and paving${tagOf("opStorm")}`,
    };
    const mfte = st.prog === "mfte12" || st.prog === "mfte8";
    const taxAmt = mfte ? m.land * a.tax : m.value * a.tax;
    const rows = flat ? `<tr><td>Your figure, $${n0(a.opex)} a home</td><td>${usdH(o.total)}</td></tr>`
      : o.lines.filter(([k]) => !(k === "wsg" && a.wsgBy === "tenant")).map(([k, v]) => `<tr><td>${label[k]}</td><td>${usdH(v)}</td></tr>`).join("");
    const sw = (k, lab) => `<div class="pk__row"><span class="pk__lab" id="ops-${k}">${lab}</span><div class="pf__seg2" role="group" aria-labelledby="ops-${k}">${["owner", "tenant"].map((w) => `<button type="button" data-util="${k}" data-who="${w}" aria-pressed="${(a[k + "By"] || "owner") === w}">${w === "owner" ? "Owner pays" : "Tenants pay"}</button>`).join("")}</div></div>`;
    const most = flat ? null : E.maxRunCosts(st, ctx(), a.margin);
    return `<div class="ops"><p class="by__lab">Operating costs</p>
      <p class="by__say">Operating costs for ${n0(n)} ${n === 1 ? "home" : "homes"} come to about <strong>${usdH(o.total)} a year</strong>, ${usd(o.total / n)} a home, before property tax.</p>
      ${flat ? "" : sw("wsg", "Water, sewer, and garbage") + (a.wsgBy === "tenant" && !("wsgBy" in st.ov) ? tag("wsgBy") : "") + sw("elec", "Electricity in each home")}
      <p class="by__lab">One year, ${n0(n)} ${n === 1 ? "home" : "homes"}</p>
      <table class="by__kv"><tbody>${rows}
        <tr class="is-tot"><td>Operating costs</td><td>${usdH(o.total)}</td></tr>
        <tr><td>Property tax, ${pct(a.tax, 2)} of ${mfte ? "the land’s value while MFTE lasts" : "value"}</td><td>${usdH(taxAmt)}</td></tr>
        ${o.reserve ? `<tr><td>Set aside for replacements, $${n0(a.opReserve)} a home <span class="pf__mut">(after net income, as lenders count it)</span>${tagOf("opReserve")}</td><td>${usdH(o.reserve)}</td></tr>` : ""}
      </tbody></table>
      ${flat ? "" : `<div class="by__box"><p>${most == null ? `<strong>The most it could spend</strong> on operating costs and still meet your ${pct(a.margin)} target: none. Even at zero it falls short, so rents, not operating costs, decide this one.`
        : `<strong>The most it could spend</strong> on operating costs and still meet your ${pct(a.margin)} target: about <strong>${usd(Math.round(most.total / 100) * 100)} a year</strong>${most.scale >= 4 ? " or more" : ""}, ${usd(most.total / n)} a home.`}</p>
        <p>Lines marked Placeholder are scenarios: no free Spokane source exists yet, and each one’s Source gives the usual range. Change any in the spreadsheet.</p></div>`}
    </div>`;
  }
  function refiHtml(m) {
    const r = m.refi;
    if (!m.rent || !r) return "";
    const a = m.a, k = (v) => `$${n0(Math.round(v / 1000) * 1000)}`;
    const lead = r.gap > 0 ? `When the building is full, a permanent loan pays off the construction loan. That loan is limited by the rent, not just the value: here it covers <strong>${k(r.amount)}</strong> of a <strong>${k(r.balance)}</strong> balance, so investors must add about <strong>${k(Math.round(r.gap / 1000) * 1000)}</strong> more.`
      : `When the building is full, a permanent loan of <strong>${k(r.amount)}</strong> pays off the whole construction loan.`;
    const need = r.gap > 0 ? E.refiRent(st, ctx()) : null;
    const ltvGap = r.byValue < r.balance ? r.balance + a.permClose * r.byValue - r.byValue : 0;
    const close = r.gap > 0 ? `<p class="by__lab">What would close the gap</p><p class="by__say">${need ? `Rents of about <strong>$${n0(need)}</strong> a month would close it${ltvGap > 0 ? ", since they raise both limits" : ""}.` : "No rent we tested closes it."}${ltvGap > 0 ? ` A cheaper loan alone wouldn’t: the ${pct(a.permLtv)}-of-value limit would still leave about <strong>${k(Math.round(ltvGap / 1000) * 1000)}</strong> to find.` : r.byRent < r.byValue ? " So would a cheaper loan or a lender accepting less coverage." : ""} A lender’s terms here are a typical scenario, not a loan offer.</p>` : "";
    return `<div class="ops"><p class="by__lab">Paying off the construction loan</p><p class="by__say">${lead}</p>
      <table class="by__kv ops__wf"><tbody>
        <tr><td>Construction loan when full<em>${pct(a.ltc)} of cost, plus interest while building and leasing</em></td><td>${k(r.balance)}</td></tr>
        <tr><td>Permanent loan, by value<em>${pct(a.permLtv)} of ${k(m.value)}</em></td><td${r.byValue > r.byRent ? ` class="pf__mut"` : ""}>${k(r.byValue)}</td></tr>
        <tr><td>Permanent loan, by rent<em>net income ${k(Math.round(r.qual / 1000) * 1000)}${m.ops && m.ops.reserve ? " after reserves" : ""} covers payments ${+a.permDscr.toFixed(2)} times, at ${pct(a.perm, 2)} over ${a.permYears} years</em></td><td${r.byRent >= r.byValue ? ` class="pf__mut"` : ""}>${k(r.byRent)}</td></tr>
        <tr><td>Closing costs, ${pct(a.permClose, 1)}</td><td>${k(r.closing)}</td></tr>
        <tr class="is-tot"><td>Cash investors add at payoff</td><td>${k(r.gap)}</td></tr></tbody></table>
      ${close}${tag("lender")}
      ${r.gap > 0 && m.margin >= 0 ? `<div class="by__box"><p><strong>A design can pencil and still need more cash.</strong> Profit on cost compares value with cost; the payoff gap is about how much a lender will lend on the rent.</p></div>` : ""}
    </div>`;
  }

  // ---- Who could buy (issue 336, step 3): nearby sales, the price or rent needed, and who could pay it ----
  let BDOWN = null;   // the reader's down payment for the buyer example; the default until they pick
  function designName(sc) {
    const t = TYPES().find((x) => x.id === sc.type) || { name: sc.type };
    return `${n0(sc.units)} ${t.name.toLowerCase()} ${sc.tenure === "rent" ? "to rent" : sc.type === "town" ? "for sale" : "as condos"}`;
  }
  function buyersHtml(m, num) {
    if (st.tenure !== "sell" && !SNAP.sales && !SNAP.income) return "";
    const B = D.buyers || {}, down = BDOWN ?? B.down ?? 0.1, b = E.buyers(st, ctx(), { down }), near = b.near || E.nearby(ctx());
    const span = near ? `${dayName(near.from)} to ${dayName(near.to)}` : "";
    const who = (w) => (w ? `About <strong>${pct(w.share)}</strong> of Spokane households earn that much, roughly ${n0(Math.round(w.count / 1000) * 1000)} of ${n0(Math.round(w.total / 1000) * 1000)}.` : "");
    const srcInc = SNAP.income ? `<span class="pf__src"><b class="pf__tier pf__tier--local">Spokane</b> Census, American Community Survey ${SNAP.income.year}, household income, city of Spokane.</span>` : "";
    const rr = E.buyerRate(ctx());
    const srcRate = rr.mine ? `<span class="pf__src"><b class="pf__tier pf__tier--mine">Yours</b> The buyer’s mortgage rate you typed in the spreadsheet.</span>` : rr.live ? `<span class="pf__src"><b class="pf__tier pf__tier--us">U.S.</b> Freddie Mac weekly 30-year rate, ${dayName(rr.week)}.${SNAP.prov.mortgage.stale ? OLD : ""}</span>`
      : `<span class="pf__src"><b class="pf__tier pf__tier--est">Estimate</b> The 10-year Treasury plus ${n0((B.rateSpread ?? 0.017) * 100 * 10) / 10} points, until this week’s mortgage rate loads.</span>`;
    let body = "";
    if (b.tenure === "sell") {
      const row = (lab, x) => `<tr><td>${lab} · ${x.miles} mi</td><td>${n0(x.n)}</td>${x.med ? `<td>${usd(x.lo)}–${usd(x.hi)}</td><td><strong>${usd(x.med)}</strong></td>` : `<td colspan="2" class="pf__mut">${SNAP.prov.sales.stale ? "Older records" : x.n ? "Too few to summarize" : "No matching records"}</td>`}</tr>`;
      const table = near ? `<p class="by__lab">What homes sell for nearby</p>
        <table class="by__t"><thead><tr><th scope="col">Property and radius</th><th scope="col">Sales</th><th scope="col">Middle half</th><th scope="col">Median</th></tr></thead><tbody>
        ${row("Houses", near.house)}${row("Two to four homes (whole lot)", near.small)}${row("Condos", near.condo)}</tbody></table>
        <span class="pf__src"><b class="pf__tier pf__tier--local">Spokane</b> Spokane County Assessor, sales recorded ${span}: prices of $100,000 or more; a deed covering several lots is left out, since it has no price per home. County records don’t list a home’s size, so there’s no price per square foot. ${near.audit ? `Across the full area, we excluded ${n0(near.audit.inputRows - SNAP.sales.rows.length)} records, including ${n0(near.audit.excluded.belowFloor)} below $100,000, ${n0(near.audit.excluded.bulk)} on bulk deeds and ${n0(near.audit.excluded.duplicate)} duplicates.` : ""}${SNAP.prov.sales.stale ? OLD : ""}</span>` : "";
      const ev = near && near[b.evidenceKind], evName = b.evidenceKind === "house" ? "house" : "condo";
      const lo = ev && ev.med ? Math.min(ev.lo, b.need || ev.lo) : 0, hi = ev && ev.med ? Math.max(ev.hi, b.need || ev.hi) : 0, at = (v) => `${((v - lo) / ((hi - lo) || 1) * 84 + 8).toFixed(1)}%`;
      const lab = (v, text, cls) => { const x = (v - lo) / ((hi - lo) || 1) * 84 + 8; return `<span${cls ? ` class="${cls}"` : ""} style="left:${x.toFixed(1)}%;transform:translateX(${x > 75 ? -100 : x < 25 ? 0 : -50}%)">${text}</span>`; };
      const bar = b.evidence && b.need ? `<div class="by__bar" aria-hidden="true"><div class="by__bl">${lab(ev.med, `Median ${usd(ev.med)}`)}${lab(b.need, `Needed ${usd(b.need)}`, "is-need")}</div>
          <div class="by__track"><i class="by__rng" style="left:${at(ev.lo)};width:calc(${at(ev.hi)} - ${at(ev.lo)})"></i><i class="by__med" style="left:${at(ev.med)}"></i><i class="by__dot" style="left:${at(b.need)}"></i></div>
          <div class="by__bl">${lab(ev.lo, usd(ev.lo))}${lab(ev.hi, usd(ev.hi))}</div></div>` : "";
      const needTxt = !b.need ? `<p class="by__say">No price we tested reaches your ${pct(m.a.margin)} target.</p>`
        : `<p class="by__say">Your ${n0(st.units)} ${st.units === 1 ? "home needs" : "homes need"} to sell for <strong>${usd(b.need)}</strong> each to clear your ${pct(m.a.margin)} target${b.gap != null ? `: <strong>${pct(Math.abs(b.gap))} ${b.gap >= 0 ? "more" : "less"}</strong> than the typical ${evName} sold nearby${b.above ? ", and more than three in four of them" : ""}.` : `. There are too few current ${evName} sales nearby to compare.`}</p>`;
      const c = b.cost;
      const afford = c ? `<p class="by__lab">Who could afford it</p>
        <div class="pk__row"><span class="pk__lab" id="by-down">Down payment</span><div class="pf__chips" role="group" aria-labelledby="by-down">${(B.downs || [0.05, 0.1, 0.2]).map((v) => `<button type="button" class="pf__chip" data-bdown="${v}" aria-pressed="${v === down}">${pct(v)}</button>`).join("")}</div></div>
        <table class="by__kv"><tbody>
          <tr><td>Mortgage, ${pct(c.rate, 2)} for 30 years on ${usd(c.loan)}</td><td>${usd(c.pi)}</td></tr>
          <tr><td>Property tax</td><td>${usd(c.tax)}</td></tr>
          <tr><td>Insurance</td><td>${usd(c.ins)}</td></tr>
          ${c.pmi ? `<tr><td>Mortgage insurance, under 20% down</td><td>${usd(c.pmi)}</td></tr>` : ""}
          ${c.dues ? `<tr><td>Condo dues</td><td>${usd(c.dues)}</td></tr>` : ""}
          <tr class="is-tot"><td>A month</td><td>${usd(c.month)}</td></tr></tbody></table>
        <p class="by__say">At ${pct(B.share || 0.3)} of income, that takes about <strong>${usd(Math.round(c.income / 1000) * 1000)} a year</strong>. ${who(b.who)} Buyers also need about <strong>${usd(Math.round(c.cash / 1000) * 1000)}</strong> in cash at closing.</p>
        ${b.base ? `<p class="by__fine">The typical ${evName} nearby, at ${usd(b.base.price)}, takes about ${usd(Math.round(b.base.income / 1000) * 1000)} a year${b.baseWho ? `: ${pct(b.baseWho.share)} of households` : ""}.</p>` : ""}
        ${srcRate} ${srcInc}` : "";
      const depth = b.evidence ? `<div class="by__box"><p><strong>${n0(st.units)} ${st.units === 1 ? "sale is" : "sales are"}</strong> ${pct(st.units / ev.n)} of the ${n0(ev.n)} ${evName === "house" ? "houses" : "condos"} sold nearby in the last 12 months.</p></div>` : "";
      const proxy = b.proxy ? '<p class="by__fine">House sales are a proxy for separately platted townhomes.</p>' : "";
      const quote = b.unquoted ? `<p class="by__fine">The target excludes an outstanding condo warranty or liability insurance quote. At the assumed sale price, the project has ${b.ceiling > 0 ? usd(Math.floor(b.ceiling)) : "no room"} for that cost.</p>` : "";
      body = `${table}${proxy}<p class="by__lab">Price needed</p>${needTxt}${quote}${bar}${b.need ? `<p class="by__fine">A premium the design needs, not a forecast that buyers will pay it.</p>` : ""}${afford}${depth}`;
    } else if (b.need) {
      body = `<p class="by__lab">Rent needed</p>
        <p class="by__say">Your homes need to rent for an average of <strong>$${n0(b.need)} a month</strong> to clear your ${pct(m.a.margin)} target. At ${pct(B.share || 0.3)} of income, that takes about <strong>${usd(Math.round(b.income / 1000) * 1000)} a year</strong>. ${who(b.who)}</p>
        <table class="by__kv"><tbody>
          <tr><td>Rent required</td><td><strong>$${n0(b.need)}</strong></td></tr>
          ${b.evidence ? `<tr><td>Market benchmark, ${b.evidenceKind === "uw" ? "Spokane survey" : "partly estimated"}</td><td>$${n0(b.evidence)} <em>${b.gap >= 0 ? "+" : "−"}${pct(Math.abs(b.gap))} needed</em></td></tr>` : ""}
          ${b.mine ? `<tr><td>Your assumption</td><td>$${n0(b.mine)} <em>${b.mineGap >= 0 ? "+" : "−"}${pct(Math.abs(b.mineGap))} needed</em></td></tr>` : ""}
        </tbody></table>
        ${b.far && b.far.length ? `<p class="by__fine">The market evidence describes smaller or larger homes than these, and isn’t scaled for size. Treat the premium as the question, not the answer.</p>` : ""}${srcInc}`;
    }
    const rows = productRows(down);
    const cmp = rows.length > 1 ? `<p class="by__lab">Designs compared</p>
      <p class="by__fine" style="margin-top:0">Each at the price or rent that clears your ${pct(m.a.margin)} target.</p>
      <table class="by__t by__cmp"><thead><tr><th scope="col">Design</th><th scope="col">Needs</th><th scope="col">Nearby evidence</th><th scope="col">Gap</th><th scope="col">Could pay it</th></tr></thead><tbody>
      ${rows.map(([sc, r]) => `<tr${sc === st ? ` class="is-mine"` : ""}><td>${designName(sc)}</td><td>${!r.need ? "Out of reach" : r.tenure === "rent" ? `$${n0(r.need)} a month` : usd(r.need)}</td>
        <td>${r.evidence ? `${r.tenure === "rent" ? (r.evidenceKind === "uw" ? "Survey" : "Estimate") : r.evidenceKind === "house" ? "Houses (proxy)" : "Condos"}: ${r.tenure === "rent" ? `$${n0(r.evidence)}` : usd(r.evidence)}` : `<span class="pf__mut">${r.tenure === "rent" ? "No survey rent" : `Too few current ${r.evidenceKind} sales nearby`}</span>`}</td>
        <td>${r.gap == null ? `<span class="pf__mut">Unknown</span>` : `<span class="${r.gap > 0 ? "by__neg" : ""}">${r.gap >= 0 ? "+" : "−"}${pct(Math.abs(r.gap))}</span>`}</td>
        <td>${r.who ? `<strong>${pct(r.who.share)}</strong><em>${usd(Math.round(r.income / 1000) * 1000)}${r.cost && r.cost.dues ? `, with ${usd(r.cost.dues)} dues` : " income"}</em>` : "—"}</td></tr>`).join("")}
      </tbody></table>
      <p class="by__fine">Shares assume ${pct(down)} down for buyers and ${pct(B.share || 0.3)} of income on housing for everyone. A budget comparison, not loan approval.</p>` : "";
    if (!body && !cmp) return "";
    return `<section class="pf__sec pf__by"><h3 class="pf__h"><span>${num}</span>Who could ${st.tenure === "rent" ? "rent" : "buy"} it</h3>${body}${cmp}</section>`;
  }
  // The reader's design, the same building the other way, and the best fit from Find what pencils if it differs.
  function productRows(down) {
    const c = E.compare(st, ctx()), list = [st, st.tenure === "rent" ? c.sellSc : c.rentSc];
    const f = found().r, alt = f && [f.best, f.other].map((o) => o && o.scenario).find((sc) => sc && !list.some((x) => x.type === sc.type && x.tenure === sc.tenure));
    if (alt) list.push(alt);
    return list.filter((sc) => sc && sc.units > 0).map((sc) => [sc, E.buyers(sc, ctx(), { down })]);
  }

  // ---- Rent or sell? (issue 320, step D): the same building, two ways, with Washington's condo rules --------
  function compareHtml() {
    const c = E.compare(st, ctx()), r = c.rent, s = c.sell, w = s.wa, town = st.type === "town", b = bounds();
    if (!w) return "";
    const n = st.units, K = D.condo, insured = w.warranty === "insured";
    const inv = (m) => {
      const yrs = (m.P0 + m.C + m.L + (m.rent ? m.holdYrs * 12 : 0)) / 12;
      return m.back <= m.eqIn ? `${usd(m.eqIn)} in; a loss` : `${usd(m.eqIn)} in; ${m.irr == null ? `${usd(m.back)} back` : `about ${pct(m.irr)} a year`} over ${yrs.toFixed(1)} years`;
    };
    const land = (m) => (m.maxLand > 0 ? usd(m.maxLand) : "Nothing");
    const encl = (m) => m.wa.enclosure ? `<span class="is-flag">Required</span><em>design documents and inspection by a qualified inspector (RCW 64.55); about ${usd(m.a.enclosure || 0)}, included above</em>`
      : `<span class="is-ok">Not required</span><em>${esc(m.wa.enclosureWhy.replace(/^Not required: /, ""))}${m.rent ? "; the covenant must be recorded" : ""}</em>`;
    const warr = town ? `<span class="is-ok">No condo warranty</span><em>each townhome sells on its own lot</em>`
      : w.warranty === "review" ? `<span class="is-flag">Check with a lawyer</span><em>${esc(w.warrantyWhy)}</em>`
      : `<span class="${insured ? "is-ok" : "is-flag"}">${insured ? "Insured warranty allowed" : "Full implied warranties"}</span><em>${esc(w.warrantyWhy.replace(/: [^(]*\(/, " (").replace(/^./, (x) => x.toUpperCase()))}</em>`;
    const before = town ? "" : `<em>before warranty insurance</em>`;
    const fits = (u) => u >= b.units[0] && u <= b.units[1];
    const tog = !town && (n === K.maxUnits || n === K.maxUnits + 1) && fits(K.maxUnits) && fits(K.maxUnits + 1)
      ? `<div class="pf__row2 cmp__seg"><span class="cmp__lab">Homes</span><div class="pf__seg2" role="group" aria-label="Homes">${[K.maxUnits, K.maxUnits + 1].map((u) => `<button type="button" data-cmpu="${u}" aria-pressed="${n === u}">${u}</button>`).join("")}</div><span class="cmp__note">Washington’s condo rules change at ${K.maxUnits} homes and 4 floors</span></div>` : "";
    const call = town ? ""
      : insured && n === K.maxUnits && fits(n + 1) ? `<p class="cmp__call"><b>Try ${n + 1} homes:</b> the ${n + 1}th home takes this building past Washington’s ${K.maxUnits}-home line for the cheaper insured warranty.</p>`
      : w.warranty === "implied" && n > K.maxUnits && fits(K.maxUnits) ? `<p class="cmp__call"><b>${n === K.maxUnits + 1 ? "One more home changes the law, not just the math." : `${K.maxUnits} homes or fewer would change the law, not just the math.`}</b> Past ${K.maxUnits} homes the builder carries the full implied warranties instead of the cheaper insured one. Neither insurance cost is priced here, so a quote decides it.</p>`
      : w.warranty === "implied" && n <= K.maxUnits && st.floors > 4 ? `<p class="cmp__call"><b>At four floors or fewer</b>, ${n} homes could use the cheaper insured warranty instead of the full implied warranties.</p>` : "";
    const ceil = c.ceiling == null ? "" : `<tr><th scope="row">Insurance it can afford</th><td>—</td><td>${c.ceiling > 0 ? `<b>Up to ${usd(c.ceiling)}</b>, ${usd(c.ceiling / n)} a home, and still make ${pct(s.a.margin)}` : `<b>Nothing</b>: it misses ${pct(s.a.margin)} before any insurance`}<em>Needs a quote. We don’t guess the premium.</em></td></tr>`;
    return `
      <section class="pf__sec"><h3 class="pf__h"><span>5</span>Rent or sell? The same building, two ways</h3>
        ${tog}
        <table class="cmp"><thead><tr><th></th><th scope="col">Rent</th><th scope="col">${town ? "Sell" : "Sell as condos"}</th></tr></thead><tbody>
          <tr><th scope="row">Total cost</th><td>${usd(r.tdc)}</td><td>${usd(s.tdc)}${s.legal ? `<em>includes ${usd(s.legal)} for ${town ? "" : "condo papers"}${!town && s.wa.enclosure ? " and " : ""}${s.wa.enclosure ? "the enclosure inspection" : ""}${s.a.quote ? `${town ? "" : ", plus "}your insurance quote` : ""}</em>` : ""}</td></tr>
          <tr><th scope="row">Value or sales</th><td>${usd(r.worth)}<em>value when leased</em></td><td>${usd(s.worth)}<em>sales, after selling costs</em></td></tr>
          <tr><th scope="row">Profit on cost</th><td><b>${pct(r.margin)}</b></td><td><b>${pct(s.margin)}</b>${before}</td></tr>
          <tr><th scope="row">Most it could pay for land</th><td>${land(r)}</td><td>${land(s)}${before}</td></tr>
          <tr><th scope="row">Investors</th><td>${inv(r)}</td><td>${inv(s)}</td></tr>
          <tr><th scope="row">Warranty</th><td>—<em>Rentals carry no condo warranty</em></td><td>${warr}</td></tr>
          <tr><th scope="row">Building enclosure</th><td>${encl(r)}</td><td>${encl(s)}</td></tr>
          ${ceil}
        </tbody></table>
        ${call}
        <p class="cmp__fine">A screening aid with the statutes cited, not legal advice. Washington counsel should review before you rely on it. ${c.rentSc.prog !== "market" ? "The rental keeps your program; condos sell at market. " : ""}Condo papers and the enclosure inspection are placeholders, labeled in the spreadsheet.</p>
      </section>`;
  }

  // ---- the spreadsheet's numbers ------------------------------------------------------------------
  // [key, label, unit, step, source, rent/sell only]
  const FIELDS = [
    // Issue 396, PR 7: how the model draws the building; they move what fits and how the parts add up.
    ["Building shape", [["eff", "Share of the floor in homes", "%", 0.5, "eff"], ["lotPerHome", "Lot a townhome needs", "sq. ft.", 50, "lotPerHome"],
      ["bedSize0", "A studio", "sq. ft.", 5, "bedSize0"], ["bedSize1", "A one-bedroom", "sq. ft.", 5, "bedSize0"], ["bedSize2", "A two-bedroom", "sq. ft.", 5, "bedSize0"], ["bedSize3", "A three-bedroom", "sq. ft.", 5, "bedSize0"],
      ["bath0", "Bathrooms in a studio", "", 0.5, "bath0"], ["bath1", "Bathrooms in a one-bedroom", "", 0.5, "bath0"], ["bath2", "Bathrooms in a two-bedroom", "", 0.5, "bath0"], ["bath3", "Bathrooms in a three-bedroom", "", 0.5, "bath0"],
      ["floorH", "Floor to floor", "feet", 0.5, "floorH"], ["stairSqFt", "Stairs, each floor", "sq. ft.", 10, "stairSqFt"], ["townDepth", "Townhome depth", "feet", 1, "townDepth"], ["townRow", "Townhomes in a row", "", 1, "townRow"]]],
    ["The site", [["units", "Homes", "", 1, "siteWork"], ["size", "Average home", "sq. ft.", 10, "siteWork"], ["floors", "Floors", "", 1, "siteWork"], ["land", "Land price", "$", 1000, "land"]]],
    ["The building there now", [["closeRate", "Closing on the purchase", "% of price", 0.5, "closing"], ["demo", "Tearing it down", "$", 100, "demo"], ["abate", "Asbestos and lead", "$", 100, "abate"],
      ["reloc", "Helping tenants move", "$", 100, "reloc"], ["oldRent", "Its rent today", "$ a month a home", 5, "oldrent"], ["empty", "Months empty before it comes down", "months", 1, "oldrent"]]],
    ["Building costs", [["cost", "Building cost", "$ a sq. ft.", 1, "cost"], ["soft", "Design, engineering, and legal", "% of building", 0.5, "soft"],
      ["salesTax", "Sales tax on construction", "%", 0.1, "salestax"], ["permits", "Building permit and plan review", "$", 100, "permits"], ["tif", "Traffic impact fees", "$", 100, "tif"], ["hookups", "Water and sewer hookups", "$", 100, "gfc"],
      ["densStep", "Commercial rules for a fifth home", "% more on the structure", 1, "densStep"], ["densFloor", "Each floor above the limit", "% more on the structure", 1, "densFloor"], ["densFrom", "Floors before it costs more", "floors", 1, "densFloor"]]],
    ["Construction by part", [["bStart", "Starting up the job", "$", 1000, "parts"], ["bBldg", "Each building", "$", 1000, "parts"], ["bKitchen", "Each kitchen", "$", 100, "parts"],
      ["bBath", "Each bathroom", "$", 100, "parts"], ["bSystems", "Each home’s systems", "$", 100, "parts"], ["bWall", "Outside walls and windows", "$ a sq. ft. of wall", 1, "parts"], ["bRoof", "Roof and foundation", "$ a sq. ft. of footprint", 1, "parts"],
      ["bRest", "Everything else", "$ a sq. ft. of floor", 1, "parts"]]],
    ["Site prep", [["siteSurvey", "Survey and soil test", "$", 500, "siteWork"], ["siteSurveyHome", "Survey, more for each home", "$", 10, "siteWork"], ["siteGrade", "Grading", "$ a sq. ft. of footprint a foot of fall", 0.05, "siteWork"],
      ["siteService", "Water or sewer line", "$ a foot", 5, "siteWork"], ["siteExtend", "Extending a main", "$ a foot", 10, "siteWork"], ["siteStorm", "Storm water", "$ a sq. ft. of roof and paving", 0.1, "siteWork"],
      ["siteSidewalk", "Sidewalk and curb", "$ a foot", 5, "siteWork"], ["siteExtra", "Your allowance for other site work", "$", 1000, "siteWork"]]],
    ["Income", [["rentHome", "Rent", "$ a month a home", 5, "rent", "rent"], ["vac", "Vacancy", "%", 0.5, "vac", "rent"], ["opex", "Upkeep, insurance, management", "$ a home a year", 50, "opex", "rent"],
      ["tax", "Property tax", "% of value", 0.01, "tax", "rent"], ["cap", "Cap rate", "%", 0.05, "cap", "rent"], ["saleHome", "Sale price", "$ a home", 1000, "sale", "sell"], ["sellCost", "Selling costs", "%", 0.5, "sellcost", "sell"]]],
    ["Parking", [["parkSurface", "A surface space", "$", 100, "parkSurface"], ["parkTuck", "A tuck-under space", "$", 100, "parkTuck"], ["parkPodium", "A podium space", "$", 100, "parkPodium"], ["parkUnder", "An underground space", "$", 100, "parkUnder"],
      ["parkPad", "A townhome driveway pad", "$", 100, "parkPad"], ["parkGarage", "A townhome garage", "$ a sq. ft.", 1, "parkGarage"],
      ["parkFee", "Parking fee", "$ a space a month", 5, "parkFee", "rent"], ["parkSale", "Parking adds to each sale", "$ a home", 1000, "parkSale", "sell"]]],
    ["Parking layouts", [["pkSurface", "A surface space, with its driveway", "sq. ft.", 5, "pkSurface"], ["pkTuck", "A tuck-under space", "sq. ft.", 5, "pkSurface"], ["pkTuckAisle", "Its share of the driveway behind", "sq. ft.", 5, "pkSurface"],
      ["pkTuckFacing", "A space across that driveway", "sq. ft.", 5, "pkSurface"], ["pkPodium", "A podium space", "sq. ft.", 5, "pkSurface"], ["pkUnder", "An underground space", "sq. ft.", 5, "pkSurface"], ["pkPad", "A driveway pad", "sq. ft.", 5, "pkSurface"],
      ["pkGarage1", "A one-car garage", "sq. ft.", 10, "pkSurface"], ["pkGarage2", "A two-car garage", "sq. ft.", 10, "pkSurface"], ["pkOpen", "Lot kept open, not for parking", "%", 1, "pkSurface"],
      ["pkUnderShare", "Lot an underground level can use", "%", 1, "pkSurface"], ["pkUnderMonths", "Months each underground level adds", "months", 1, "pkSurface"], ["pkLevels", "Most underground levels", "", 1, "pkSurface"],
      ["pkRamp", "Room a ramp takes below", "sq. ft.", 50, "pkSurface"], ["pkRampGround", "Room a ramp takes on the lot", "sq. ft.", 50, "pkSurface"], ["pkRampMin", "Fewest spaces worth a ramp", "spaces", 1, "pkSurface"],
      ["pkTuckDepth", "Deepest building, to find its long side", "feet", 1, "pkSurface"], ["pkCore", "Podium floor kept for lobby and stairs", "%", 1, "pkSurface"]]],
    ["Retail on the ground floor", [["retailRent", "Retail rent", "$ a sq. ft. a year", 0.5, "retailRent"], ["retailVac", "Retail vacancy", "%", 0.5, "retailVac"], ["retailTi", "Fit-out allowance", "$ a sq. ft.", 1, "retailTi"], ["retailMonths", "Time to fill", "months", 1, "retailMonths"],
      ["retailEff", "Retail floor a tenant rents", "% of the floor", 0.5, "retailEff"], ["retailPremium", "A taller ground floor costs more", "%", 0.5, "retailPremium"], ["retailCap", "Retail cap rate over the homes’", "points", 0.05, "retailCap"]]],
    ["Affordable homes and tax credits", [["capRent", "Most an affordable home may rent for", "$ a month", 5, "capRent", "rent"], ["creditPrice", "Price of tax credits", "¢ per $1 of credit", 0.5, "creditPrice", "rent"],
      ["bondCost", "Bond and agency costs", "% of cost", 0.1, "bondCost", "rent"], ["bondMonths", "Months the bonds add", "months", 1, "bondMonths", "rent"],
      ["mfteFees", "MFTE contract and certificate fees", "$", 100, "mfteFees", "rent"], ["p2pFees", "Parking 2 People fees", "$", 100, "p2pFees", "rent"]]],
    ["Townhome lots", [["platCost", "Unit lot subdivision", "$", 500, "platCost", "sell"], ["platMonths", "Months it adds", "months", 1, "platMonths", "sell"]]],
    ["Washington condo law", [["condoSetup", "Condo papers and association setup", "$", 1000, "condoSetup", "sell"], ["enclosure", "Building-enclosure inspection, if required", "$", 1000, "enclosure"],
      ["quote", "Warranty or liability insurance quote", "$", 1000, "quote", "sell"]]],
    ["Operating costs", [["opMgmt", "Management", "% of rent collected", 0.5, "opMgmt", "rent"], ["opWsg", "Water, sewer, and garbage, a home", "$ a year", 10, "opWsg", "rent"],
      ["opRepairs", "Repairs and upkeep", "$ a home a year", 10, "opRepairs", "rent"], ["opTurnRate", "Homes turning over", "% a year", 1, "opTurn", "rent"], ["opTurnCost", "Cost of each turnover", "$", 50, "opTurn", "rent"],
      ["opIns", "Insurance", "% of rebuilding cost", 0.01, "opIns", "rent"], ["opElecFixed", "Common electricity", "$ a year", 50, "opElecFixed", "rent"], ["opElecHome", "Electricity in each home", "$ a home a year", 10, "opElecHome", "rent"],
      ["opStorm", "Stormwater", "$ an acre of roof and paving a year", 10, "opStorm", "rent"],
      ["opAdmin", "Accounting and legal", "$ a year", 50, "opAdmin", "rent"], ["opLand", "Landscaping and snow", "$ a sq. ft. of open land", 0.05, "opLand", "rent"], ["opReserve", "Reserves for replacements", "$ a home a year", 10, "opReserve", "rent"]]],
    ["Financing", [["ltc", "Loan, share of cost", "%", 1, "ltc"], ["rate", "Construction loan rate", "%", 0.05, "rate"], ["perm", "Long-term loan rate", "%", 0.05, "perm", "rent"],
      ["permLtv", "Long-term loan, most of value", "%", 1, "lender", "rent"], ["permDscr", "Income must cover payments", "times", 0.05, "lender", "rent"], ["permClose", "Long-term loan closing costs", "%", 0.1, "lender", "rent"], ["permYears", "Long-term loan, years to pay off", "years", 1, "lender", "rent"]]],
    ["Timeline and return", [["predev", "Design and permits", "months", 1, "predev"], ["build", "Construction", "months", 1, "time"], ["lease", "Lease-up or sales", "months", 1, "lease"],
      ["hold", "Sell after", "years", 1, "hold", "rent"], ["growth", "Rent growth", "% a year", 0.1, "growth", "rent"], ["exit", "Cap rate rise by the sale", "points", 0.05, "exit", "rent"], ["margin", "Profit needed", "% of cost", 0.5, "margin"]]],
    // Issue 336, step 3: who could buy or rent it. A budget comparison, not loan approval.
    ["Who could buy", [["buyShare", "Share of income on housing", "%", 1, "buyShare"], ["buyRate", "Buyer’s mortgage rate", "%", 0.05, "buyRate", "sell"], ["buyDown", "Down payment", "%", 1, "buyShare", "sell"],
      ["buyPmi", "Mortgage insurance, under 20% down", "% of the loan a year", 0.05, "buyShare", "sell"], ["buyIns", "Home insurance", "$ a month", 5, "buyShare", "sell"], ["buyDues", "Condo dues", "$ a month", 5, "buyShare", "sell"],
      ["buyClose", "Closing costs", "% of price", 0.5, "buyShare", "sell"], ["buyMiles", "Nearby sales, within", "miles", 0.05, "buyMiles", "sell"]]],
    // Issue 320, step E: the same badly and well tests for every design.
    ["Badly or well", [["stCost", "Building cost moves by", "%", 1, "stCost"], ["stPrice", "Rents or prices move by", "%", 1, "stCost"], ["stMonths", "Construction and lease-up move by", "months", 1, "stCost"],
      ["stNear", "Close to the target, within", "points", 0.5, "stCost"]]],
    // Issue 329: how far each driver may move in What moves it most, the scenarios and the futures test; illustrative.
    ["Ranges for the futures test", [["rgCostLo", "Building cost, at best", "% change", 1, "range"], ["rgCostHi", "Building cost, at worst", "% change", 1, "range"],
      ["rgPriceLo", "Rents or prices, at worst", "% change", 1, "range"], ["rgPriceHi", "Rents or prices, at best", "% change", 1, "range"],
      ["rgBuildLo", "Construction, at best", "months", 1, "range"], ["rgBuildHi", "Construction, at worst", "months", 1, "range"],
      ["rgLeaseLo", "Lease-up or sales, at best", "months", 1, "range"], ["rgLeaseHi", "Lease-up or sales, at worst", "months", 1, "range"],
      ["rgRateLo", "Loan rates, at best", "points", 0.25, "range"], ["rgRateHi", "Loan rates, at worst", "points", 0.25, "range"],
      ["rgCapLo", "Cap rate, at best", "points", 0.25, "range", "rent"], ["rgCapHi", "Cap rate, at worst", "points", 0.25, "range", "rent"],
      ["rgCapFollow", "Cap rate moves with loan rates", "points per point", 0.05, "range", "rent"]]],
    // Issue 329, step 5b: when a design is watched or set aside for local demand.
    ["Demand checks", [["dmBedsMiss", "Set aside if most homes are a size this few renters nearby live in", "% of renter homes", 1, "demand", "rent"],
      ["dmBedsWatch", "Watch if this few", "% of renter homes", 1, "demand", "rent"],
      ["dmPipeWatch", "Watch if homes coming in the ZIP code reach", "% of households", 1, "demand"], ["dmPipeMiss", "Set aside if they reach", "% of households", 1, "demand"],
      ["dmCars", "Set aside where households average this many cars", "cars", 0.05, "demand"], ["dmCover", "and it has spaces for fewer than", "% of their cars", 1, "demand"],
      ["dmPlan", "Outside downtown, set aside rentals with fewer spaces than", "a home", 0.05, "parkPlan", "rent"], ["dmPlanHomes", "in buildings of at least", "homes", 1, "parkPlan", "rent"],
      // Issue 381: the demand fit. These steer which design the card picks, not just this one's profit.
      ["fitBeds", "Fit: weight on bedrooms", "weight", 0.05, "demandFit"], ["fitPark", "Fit: weight on parking", "weight", 0.05, "demandFit"], ["fitLocal", "Fit: weight on the tract’s renters over new buildings’", "%", 1, "demandFit", "rent"],
      ["fitLease", "A poor fit slows leasing or sales by", "times", 0.05, "demandFit"], ["fitVac", "A poor fit adds vacancy of", "%", 0.5, "demandFit", "rent"], ["fitPrice", "A poor fit cuts the rent or price by", "%", 0.5, "demandFit"],
      ["newBeds0", "Renters in new buildings: studios", "%", 0.5, "newRenters", "rent"], ["newBeds1", "One-bedrooms", "%", 0.5, "newRenters", "rent"], ["newBeds2", "Two-bedrooms", "%", 0.5, "newRenters", "rent"], ["newBeds3", "Three-bedrooms", "%", 0.5, "newRenters", "rent"],
      ["newCars", "Their cars, against all renters’", "times", 0.01, "newRenters", "rent"]]],
  ];
  const isPct = (k) => ["eff", "retailEff", "retailPremium", "retailCap", "densStep", "densFloor", "pkOpen", "pkUnderShare", "pkCore", "buyShare", "buyRate", "buyDown", "buyPmi", "buyClose",
    "stCost", "stPrice", "stNear", "dmCover", "fitLocal", "fitVac", "fitPrice", "newBeds0", "newBeds1", "newBeds2", "newBeds3", "opMgmt", "opTurnRate", "opIns", "permLtv", "permClose", "creditPrice", "bondCost", "retailVac", "closeRate", "salesTax", "soft", "vac", "tax", "cap", "sellCost", "ltc", "rate", "perm", "growth", "exit", "margin", "rgCostLo", "rgCostHi", "rgPriceLo", "rgPriceHi", "rgRateLo", "rgRateHi", "rgCapLo", "rgCapHi", "dmBedsMiss", "dmBedsWatch", "dmPipeWatch", "dmPipeMiss"].includes(k);
  // The numbers that move profit most for the design on the card: each moved 20% up and down on its own.
  let DRV = null;
  const NODRV = new Set(["site", "range", "demand", "newRenters", "stCost", "buyShare", "buyRate", "buyMiles"]);   // tests and checks, not profit
  function drivers(rows, a) {
    const key = JSON.stringify([lot.P.id, lot.mode || "", st.type, st.tenure, st.prog, st.units, st.size, st.floors, st.park, st.ov, st.mix || null, st.ground || "", st.plat || ""]);
    if (DRV && DRV.key === key) return DRV.top;
    const c = ctx(), at = (k, v) => E.evaluate(Object.assign({}, st, { ov: Object.assign({}, st.ov, { [k]: v }) }), c).profit;
    const top = rows.filter(([k, , , , src]) => !NODRV.has(src) && k !== "margin" && typeof a[k] === "number" && a[k] !== 0)
      .map((x) => [x, Math.abs(at(x[0], a[x[0]] * 1.2) - at(x[0], a[x[0]] * 0.8))]).filter(([, sw]) => sw >= 1000)
      .sort((x, y) => y[1] - x[1]).slice(0, 4);
    DRV = { key, top };
    return top;
  }
  // Every number in data/proforma.json, with its status (proforma/assumptions.json, issue 324), loaded for the worksheet.
  let REG = null, regAsked = false;
  const loadReg = () => { if (regAsked) return; regAsked = true; fetch("/proforma/assumptions.json").then((r) => (r.ok ? r.json() : null)).then((j) => { if (j && j.rows) { REG = j; if (tab === "a") draw(); } }).catch(() => {}); };
  let CE = null;   // proforma/cost-evidence.json (issue 324, step 5), loaded with the register
  const loadCe = () => fetch("/proforma/cost-evidence.json").then((r) => (r.ok ? r.json() : null)).then((j) => { if (j && j.items) { CE = j; if (tab === "a") draw(); } }).catch(() => {});
  const MON = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const ym = (s) => `${MON[+s.slice(5, 7) - 1]} ${s.slice(0, 4)}`;
  // What public figures say: this design's cost a sq. ft. beside the public projects' (moved to today's dollars), all in
  // and the building alone, with the national materials index and Spokane's construction pay as checks.
  function costHtml(m) {
    const ev = SNAP.ev || {}, c = E.costCheck(m, CE, SNAP.today, { materials: ev["cost.materials"], labor: ev["cost.labor"] });   // costs.py's fresh BLS checks, through evidence.py
    if (!c || c.lo == null) return "";
    const all = c.rows.filter((x) => x.basis === "allin").sort((x, y) => x.today - y.today), blds = c.rows.filter((x) => x.basis === "building");
    const top = Math.max(500, Math.ceil(Math.max(c.allin, ...all.map((x) => x.today)) / 100) * 100), x = (v) => `${Math.min(100, Math.max(0, v / top * 100)).toFixed(1)}%`;
    const strip = (label, v, me) => `<div class="pf__ce${me ? " is-me" : ""}"><span>${label}</span><span class="pf__cet"><i style="left:${x(v)}"></i></span><span>$${n0(v)}</span></div>`;
    const band = (label, lo, hi) => `<div class="pf__ce"><span>${label}</span><span class="pf__cet"><b style="left:${x(lo)};width:calc(${x(hi)} - ${x(lo)})"></b></span><span>$${n0(lo)}–${n0(hi)}</span></div>`;
    const axis = `<div class="pf__ce"><span></span><span class="pf__cet pf__cex">${[0, top / 2, top].map((t, i) => `<span style="left:${x(t)}${i === 0 ? ";transform:none" : i === 2 ? ";transform:translateX(-100%)" : ""}">$${n0(t)}</span>`).join("")}</span><span></span></div>`;
    const says = { below: "This design comes in well below them. Affordable projects carry costs a market-rate building may not (prevailing wages that come with public money, space for services, longer financing), so a market-rate building can cost less, but a gap this wide is worth a second look at the building cost.",
      above: "This design costs well above them: check the building cost and the land price.", near: "This design is close to what recent public projects cost." }[c.says];
    const yr = (o) => o.slice(0, 4), proto = blds[0];
    const region = c.region ? ` In Pasco and Yakima, the nearest other cities with public figures, they ran $${n0(c.region[0])}–${n0(c.region[1])}.` : "";
    const bline = [proto ? `the downtown prototypes priced theirs at $${n0(proto.today)}` : "", c.est ? `if two-thirds of their cost went to construction, as it did across the commission’s projects, the Spokane-area projects’ buildings ran about $${n0(c.est[0])}–${n0(c.est[1])}` : ""].filter(Boolean).join("; ");
    const mt = c.materials, lb = c.labor;
    const checks = [mt ? `Prices of the materials that go into new apartment buildings rose <b>${pct(mt.change, 1)}</b> in the year to ${ym(mt.observed)}, nationally (labor not included).` : "",
      lb ? `Construction workers in Spokane earned $${lb.spokane.toFixed(2)} an hour in ${ym(lb.observed)}: ${pct(lb.vsSeattle)} of Seattle’s pay${lb.vsUs ? ` and ${pct(lb.vsUs)} of the U.S. average` : ""}. The Washington median leans on Puget Sound projects, so expect Spokane’s to run lower.` : ""].filter(Boolean);
    const src = (o, what) => o ? `<li>${what}. <a href="${esc(o.url)}" target="_blank" rel="noopener">${esc(o.source)}</a></li>` : "";
    return `<div class="pf__cev"><p class="pf__drvh">What public figures say</p>
      <p class="pf__drvp">All in (land, building, design, fees and interest), this design costs <b>$${n0(c.allin)}</b> a sq. ft. of floor. Recent affordable projects nearby, the only local buildings whose full costs are public, ran <b>$${n0(c.lo)}–${n0(c.hi)}</b> in today’s dollars.${region}</p>
      <p class="pf__ceh">All in, a sq. ft.</p>
      <div class="pf__ces" role="img" aria-label="Cost a sq. ft., all in: this design $${n0(c.allin)}; ${all.map((r) => `${r.label} $${n0(r.today)}`).join("; ")}">${strip("<b>This design</b>", c.allin, true)}${all.map((r) => strip(`${esc(r.label)}, ${yr(r.observed)}`, r.today)).join("")}${axis}</div>
      <p class="pf__drvp">${says}</p>
      <p class="pf__ceh">The building alone, a sq. ft.</p>
      <div class="pf__ces" role="img" aria-label="Building alone a sq. ft.: this design $${n0(c.building)}${proto ? `; ${proto.label} $${n0(proto.today)}` : ""}${c.est ? `; Spokane-area projects, estimated, $${n0(c.est[0])} to $${n0(c.est[1])}` : ""}">${strip("<b>This design</b>", c.building, true)}${proto ? strip(`${esc(proto.label)}, ${yr(proto.observed)}`, proto.today) : ""}${c.est ? band("Spokane area, est.", c.est[0], c.est[1]) : ""}${axis}</div>
      <p class="pf__drvp">This design’s building, with its site work and parking, comes to <b>$${n0(c.building)}</b> a sq. ft.${bline ? `; ${bline}.` : "."}</p>
      ${checks.length ? `<p class="pf__drvp">${checks.join(" ")}</p>` : ""}
      <ul class="pf__cel">${c.rows.map((r) => `<li><b>$${n0(r.today)}${r.basis === "building" ? " building" : ""}</b> ${esc(r.what)}. <a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.source)}</a></li>`).join("")}
        ${src(CE.share, `About ${pct(c.sh || 0)} of all-in cost was construction, ${esc(CE.share ? CE.share.what : "")}`)}${src(mt, `Materials: ${esc(mt ? mt.what : "")}`)}${src(lb, `Pay: ${esc(lb ? lb.what : "")}`)}</ul>
      ${CE.escalation ? `<p class="atlas__fine">Each figure is moved from its own year to today’s dollars at ${pct(c.g, 1)} a year: ${esc(CE.escalation.what)} (${esc(CE.escalation.source)}).</p>` : ""}</div>`;
  }
  // ---- Spreadsheet (issue 396, PR 4): every input in the card's seven sections, how it works out, and two downloads ----
  // Guided is the card, with every explanation; Spreadsheet is every number in a table with little to read. The
  // downloads carry the same inputs and lines: the Excel file with live formulas, so an input changed there moves
  // every line that follows from it. Lines the model works out month by month (interest, value) stay fixed there.
  const SHEET = [["b", "Building", ["Design", "The site", "Building shape", "Retail on the ground floor"]], ["p", "Parking", ["Parking", "Parking layouts"]], ["i", "Incentives", ["Incentives", "Affordable homes and tax credits"]],
    ["c", "Costs", ["Land", "The building there now", "Building costs", "Construction by part", "Site prep", "Townhome lots", "Washington condo law"]],
    ["n", "Income", ["Income", "Operating costs", "Who could buy"]], ["m", "Money and time", ["Financing", "Timeline and return"]], ["s", "Stress test", ["Badly or well", "Ranges for the futures test", "Demand checks"]]];
  const SSEC = new Set();   // spreadsheet sections the reader has closed; all start open
  const TWO = new Set(["permDscr", "rgCapFollow", "opLand", "siteGrade", "siteStorm", "dmCars", "dmPlan", "fitBeds", "fitPark", "fitLease", "newCars", "floorH", "bath0", "bath1", "bath2", "bath3", "buyMiles"]);   // shown to two decimals
  const plain = (h) => h.replace(/<[^>]+>/g, "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/\s+/g, " ").trim();
  function sheetItems(m) {   // every input, in order: { sec, group, k, label, value, show, unit, step, pc, sel, text, site, lo, hi, mine, note, src }
    const a = m.a, d = defaults(), b = bounds(), rent = m.rent, out = [];
    const secOf = (g) => (SHEET.find(([, , gs]) => gs.includes(g)) || ["b"])[0];
    const add = (group, o) => out.push(Object.assign({ sec: secOf(group), group, unit: "", note: "" }, o));
    const pick = (k, label, sel, value, note) => add(k === "prog" || k === "progNo" ? "Incentives" : k === "where" ? "Parking" : "Design", { k, label, sel, value, text: (sel.find(([v]) => v === value) || sel[0])[1], note, src: note });
    pick("type", "Building type", TYPES().filter((x) => !why(x)).map((x) => [x.id, x.name]), st.type, "Those that fit this lot");
    pick("tenure", "Rent or sell", [["rent", "Rent"], ["sell", st.type === "town" ? "Sell" : "Sell as condos"]], st.tenure, "Your design");
    const town = st.type === "town";
    pick("where", "Where cars go", town ? E.TOWN_PARK.map((w) => [w, TOWNW[w][0]]) : Object.entries(WHERE), m.pk.where || (town ? "none" : "surface"), "Your design");
    if (!town) add("Parking", { k: "per", label: "Spaces a home", value: st.park.count != null ? st.park.count / Math.max(1, st.units) : st.park.per ?? 0, step: 0.05, show: +(st.park.count != null ? st.park.count / Math.max(1, st.units) : st.park.per ?? 0).toFixed(2), note: `${n0(m.pk.have)} ${m.pk.have === 1 ? "space" : "spaces"} fit${m.pk.short ? `; ${n0(m.pk.short)} short` : ""}`, src: "Your design" });
    const progs = rent ? PROGRAMS.filter((g) => g.id === st.prog || progOpen(g.id) || progOpen(g.id, Object.assign({}, lot, { p2p: true }))).map((g) => [g.id, g.id === "market" ? "None" : g.name]) : [["market", "None"]];
    pick(rent ? "prog" : "progNo", "Programs", progs, rent ? st.prog : "market", rent ? "City of Spokane, WSHFC" : "Rentals only in this estimate");
    FIELDS.forEach(([h, rows]) => rows.forEach(([k, label, unit, step, src, only]) => {
      if (only && only !== st.tenure) return;
      if (!(k in a || k in st)) return;
      if (b[k] && ["units", "size", "floors"].includes(k)) {   // the design's own figures, inside what the lot allows
        const [lo, hi] = b[k];
        add("The site", { k, label, unit, step, site: true, lo, hi, value: st[k], show: st[k], note: lo === hi ? "Set by the building type and the lot" : `This lot allows ${n0(lo)}–${n0(hi)}` });
        out[out.length - 1].src = plain(out[out.length - 1].note);
        return;
      }
      if (k === "empty" && lot.mode === "keep") return;
      if (k === "opex" && D.operations && !("opex" in st.ov)) return;
      if (/^b[A-Z]/.test(k) && a[k] == null) return;
      if (typeof a[k] !== "number") return;
      let g = h;
      if (k === "land") { g = "Land"; if (lot.B) { label = lot.mode === "own" ? "What the property would sell for" : "Price of the whole property"; src = "price"; } }
      const sf = k === "cost" ? costSf(m) / a.cost : 1, v = a[k] * sf, pc = isPct(k) && k !== "creditPrice", mine = k in st.ov;
      const show = isPct(k) ? +(v * 100).toFixed(2) : TWO.has(k) ? +v.toFixed(2) : Math.round(v);
      const ours = k === "creditPrice" ? `${show}¢` : isPct(k) ? `${+(d[k] * sf * 100).toFixed(2)}%` : unit.startsWith("$") ? `$${n0(d[k] * sf)}` : n0(d[k] * sf);
      const note = mine ? `<span class="pf__src"><b class="pf__tier pf__tier--mine">Yours</b> Ours is ${ours}. <button type="button" class="pf__link" data-reset="${k}">Undo</button></span>` : tag(src);
      add(g, { k, label, unit, step, pc, value: v, show, mine, note, src: mine ? `Yours; ours is ${ours}` : plain(note) });
    }));
    return out;
  }
  function sheetRow(x) {
    const id = x.sel ? `pf-ss-${x.k}` : `pf-${x.k}`;
    const cell = x.sel ? `<select class="pf__ssel" id="${id}" data-ss="${x.k}"${x.sel.length < 2 ? " disabled" : ""}>${x.sel.map(([v, l]) => `<option value="${esc(v)}"${v === x.value ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>`
      : `<span class="pf__inw"><input class="pf__in" id="${id}" type="number" inputmode="decimal" ${x.site ? `data-site="${x.k}" min="${x.lo}" max="${x.hi}"${x.lo === x.hi ? " disabled" : ""}` : x.k === "per" ? `data-ss="per" min="0"` : `data-ov="${x.k}"`} value="${x.show}" step="${x.step}">${x.unit ? `<span class="pf__u">${x.unit}</span>` : ""}</span>`;
    return `<tr class="${x.mine ? "is-mine" : ""}"><th scope="row"><label for="${id}">${x.label}</label></th><td class="pf__ssv">${cell}</td><td class="pf__ssn">${x.sel || x.site || x.k === "per" ? `<span class="pf__ssd">${esc(x.note)}</span>` : x.note}</td></tr>`;
  }
  // How it works out: each line a formula over the inputs ({key}) and the lines above it ([id]); the card shows what the
  // formula gives, which a test holds to the engine's own figures, and the Excel file keeps the formula.
  function calc(f, val) {   // + − × ÷ and brackets over numbers, {input} and [line]
    const tk = f.match(/\{\w+\}|\[\w+\]|\d+(?:\.\d+)?(?:e[+-]?\d+)?|[-+*/()]/g);
    let i = 0;
    const atom = () => { const t = tk[i++]; if (t === "(") { const v = sum(); i++; return v; } if (t === "-") return -atom(); return t[0] === "{" || t[0] === "[" ? val(t) : Number(t); };
    const prod = () => { let v = atom(); while (tk[i] === "*" || tk[i] === "/") v = tk[i++] === "*" ? v * atom() : v / atom(); return v; };
    const sum = () => { let v = prod(); while (tk[i] === "+" || tk[i] === "-") v = tk[i++] === "+" ? v + prod() : v - prod(); return v; };
    return sum();
  }
  function works(m, items) {
    const a = m.a, rent = m.rent, u = m.units, pk = m.pk, rows = [];
    const num = (v) => String(+v.toPrecision(12)), lit = (v) => (v < 0 ? `(0-${num(-v)})` : num(v));
    const add = (sec, id, label, f, say, o) => rows.push(Object.assign({ sec, id, label, f, say }, o));
    const ids = (sec) => rows.filter((r) => r.sec === sec && !r.sum).map((r) => `[${r.id}]`).join("+");
    const model = "from the model, month by month";
    add("Costs", "land", lot.B ? "The property" : "Land", "{land}", lot.B ? (lot.mode === "own" ? "what it would sell for" : "its price") : "the lot’s price");
    if (m.clear) add("Costs", "clear", "Clearing the lot", `{land}*{closeRate}+{demo}+{abate}+{reloc}+${lit(lot.B.homes)}*{oldRent}*{empty}`, "closing, demolition, tenants, months empty");
    const sf = costSf(m), g = m.build ? m.build.gfa : m.gfa * (a.dens || 1);
    add("Costs", "build", "Construction", `${lit(g)}*{cost}`, `${n0(m.build ? m.build.gfa : m.gfa)} sq. ft. × $${n0(sf)}`);
    if (m.retail) add("Costs", "retail", "Retail floor and fit-out", lit(m.retail.cost), `${n0(m.retail.gross)} sq. ft.`);
    if (m.site && m.site.total) add("Costs", "site", "Site prep", lit(m.site.total), "measured from city maps");
    if (m.park) add("Costs", "park", "Parking", lit(m.park), `${n0(pk.have)} ${pk.have === 1 ? "space" : "spaces"}`);
    const hard = ["build", "retail", "site", "park"].filter((k) => rows.some((r) => r.id === k)).map((k) => `[${k}]`).join("+");
    add("Costs", "soft", "Design and soft costs", `(${hard})*{soft}`, `${+(a.soft * 100).toFixed(2)}% of construction`);
    add("Costs", "fees", "Permits, impact fees, hookups", "{permits}+{tif}+{hookups}", "city schedules");
    const other = m.fees - m.stax - m.bond - a.tif - a.hookups - a.permits;
    if (other > 0.5) add("Costs", "other", "Legal and program fees", lit(other), "condo papers, lots, MFTE and other fees");
    if (m.stax) add("Costs", "stax", "Sales tax on construction", incParts().p2p && D.p2p ? "[retail]*{salesTax}" : `(${hard})*{salesTax}`, `${+(a.salesTax * 100).toFixed(2)}%`);
    if (m.bond) add("Costs", "bond", "Bond and agency costs", `([land]+${hard}+[soft])*{bondCost}`, `${pct(a.bondCost, 1)} of cost`);
    if (m.concessions) add("Costs", "conc", "Free months to fill", `${lit(u)}*{rentHome}*${lit(a.concede)}`, "concessions while it leases");
    add("Costs", "int", "Interest and holding", lit(m.interest + m.holding), `${pct(a.rate, 2)} on the drawn loan; ${model}`);
    add("Costs", "total", "Total cost", ids("Costs"), "sum", { sum: true });
    if (rent) {
      const avg = m.rentAvg, own = Math.abs(avg - a.rentHome) < 1e-6, take = a.parkTake ?? 1, pin = pk.have * (a.parkFee || 0) * 12 * (1 - a.vac) * take;
      add("Income", "rentin", "Rent collected a year", `${lit(u)}*${own ? "{rentHome}" : lit(avg)}*12*(1-{vac})`, `${n0(u)} × $${n0(avg)} a month, less ${pct(a.vac, 1)} vacancy${own ? "" : "; capped homes at their limit"}`);
      if (pin) add("Income", "parkin", "Parking fees a year", `${lit(pk.have)}*{parkFee}*12*(1-{vac})*${lit(take)}`, `${n0(pk.have)} spaces × $${n0(a.parkFee)} a month`);
      if (m.ops) add("Income", "ops", "Running costs a year", lit(-m.ops.total), "Operating costs, in Income");
      add("Income", "noi", "Net operating income", `(${["rentin", "parkin", "ops"].filter((k) => rows.some((r) => r.id === k)).map((k) => `[${k}]`).join("+")})/(1+{tax}/{cap})`, "after property tax, which follows the value");
      const noiF = ((u * avg * 12 * (1 - a.vac) + pin - (m.ops ? m.ops.total : 0)) / (1 + a.tax / a.cap)), adj = m.value - noiF / a.cap;
      add("Income", "value", "Value when leased", "[noi]/{cap}", `at a ${pct(a.cap, 2)} cap rate`);
      if (Math.abs(adj) > 0.5) add("Income", "adj", m.retail ? "Retail and tax exemption" : "Tax exemption", lit(adj), model);
      if (m.credits) add("Income", "cred", "Tax-credit equity", lit(m.credits), "10 years of credits, sold to investors");
      if (m.kept) add("Income", "kept", "The building you keep", lit(m.kept), "its rent, after costs and tax");
      add("Income", "worth", "Worth when done", ids("Income").split("+").filter((x) => !["[rentin]", "[parkin]", "[ops]", "[noi]"].includes(x)).join("+"), "sum", { sum: true });
    } else {
      const price = a.saleHome + (pk.have ? a.parkSale || 0 : 0), rv = m.retail ? m.retail.value : 0;
      add("Income", "gross", "Sales", `${lit(u)}*${pk.have && a.parkSale ? "({saleHome}+{parkSale})" : "{saleHome}"}`, `${n0(u)} × $${n0(price)}`);
      if (rv) add("Income", "rsale", "Retail, once leased", lit(rv), model);
      add("Income", "sellc", "Selling costs", `(0-(${rv ? "[gross]+[rsale]" : "[gross]"}))*{sellCost}`, `${pct(a.sellCost, 1)} of sales`);
      const reet = (u * price + rv) * (1 - a.sellCost) - m.sales;
      if (Math.abs(reet) > 0.5) add("Income", "reet", "Real estate excise tax", lit(-reet), "Washington’s tax on each sale");
      if (m.kept) add("Income", "kept", "The building you keep", lit(m.kept), "its rent, after costs and tax");
      add("Income", "worth", m.kept ? "Worth when done" : "Net sales", ids("Income"), "sum", { sum: true });
    }
    add("Result", "profit", "Profit", "[worth]-[total]", `${rent ? "worth" : "net sales"} − total cost`, { sum: true });
    add("Result", "margin", "Profit on cost", "[profit]/[total]", "profit ÷ total cost", { sum: true, pc: true });
    add("Result", "maxland", `Most it could pay for ${landWord()}`, lit(Math.max(0, m.maxLand)), `at ${pct(a.margin)} on cost`, { sum: true });
    const iv = {}, vals = {};
    (items || []).forEach((x) => { if (!x.sel) iv[x.k] = x.value; });
    const val = (t) => (t[0] === "[" ? vals[t.slice(1, -1)] ?? 0 : t.slice(1, -1) in iv ? iv[t.slice(1, -1)] : a[t.slice(1, -1)] ?? 0);
    rows.forEach((r) => { r.v = calc(r.f, val); vals[r.id] = r.v; });
    return rows;
  }
  const money = (v) => `${v < 0 ? "−" : ""}$${n0(Math.round(Math.abs(v) / 1000) * 1000)}`;
  const lineFig = (r) => (r.pc ? minus(pct(r.v, 1)) : money(r.v));

  // The downloads: a CSV of the same tables, and an .xlsx written here (a zip of XML files, each stored as is).
  function save(blob, name) { const el = document.createElement("a"); el.href = URL.createObjectURL(blob); el.download = name; el.click(); setTimeout(() => URL.revokeObjectURL(el.href), 1000); }
  const secName = (k) => (SHEET.find(([x]) => x === k) || [, ""])[1];
  const unitText = (x) => (x.k === "creditPrice" ? "cents per $1 of credit" : x.unit);
  function sheetCsv() {
    const m = model(), items = sheetItems(m), W = works(m, items), q = (v) => `"${String(v).replace(/"/g, '""')}"`;
    const lines = [["Section", "Number", "Value", "Units", "Where it comes from"], ...items.map((x) => [secName(x.sec), x.label, x.sel ? x.text : x.pc ? `${x.show}%` : x.k === "creditPrice" ? x.show : +(+x.value).toPrecision(12), x.sel ? "" : unitText(x), x.src || ""]),
      [], ["How it works out", "Amount", "Worked out"], ...W.map((r) => [r.label, r.pc ? `${(r.v * 100).toFixed(1)}%` : Math.round(r.v), r.say]), ...ansRows()];
    save(new Blob([lines.map((l) => l.map(q).join(",")).join("\n")], { type: "text/csv" }), `atlas-${lot.P.id}-spreadsheet.csv`);
  }
  // Session 6: the lot's answer, as Find what pencils shows it, at the end of both downloads.
  const ansRows = () => { const a = AN && found().ans; return a ? [[], ["The lot's answer (Find what pencils)", ""], ...AN.rows(a, ctx())] : []; };
  const XE = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  let CRC = null;
  function crc32(b) {
    if (!CRC) CRC = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
    let c = 0xFFFFFFFF;
    for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8);
    return (c ^ 0xFFFFFFFF) >>> 0;
  }
  function zip(files) {   // [[name, text]]
    const enc = new TextEncoder(), out = [], dir = [];
    let off = 0;
    files.forEach(([name, text]) => {
      const n = enc.encode(name), d = enc.encode(text), crc = crc32(d), h = new DataView(new ArrayBuffer(30)), c = new DataView(new ArrayBuffer(46));
      [[0, 0x04034b50, 4], [4, 20, 2], [12, 33, 2], [14, crc, 4], [18, d.length, 4], [22, d.length, 4], [26, n.length, 2]].forEach(([o, v, s]) => (s === 4 ? h.setUint32(o, v, true) : h.setUint16(o, v, true)));
      [[0, 0x02014b50, 4], [4, 20, 2], [6, 20, 2], [14, 33, 2], [16, crc, 4], [20, d.length, 4], [24, d.length, 4], [28, n.length, 2], [42, off, 4]].forEach(([o, v, s]) => (s === 4 ? c.setUint32(o, v, true) : c.setUint16(o, v, true)));
      out.push(h, n, d); dir.push(c, n); off += 30 + n.length + d.length;
    });
    const size = dir.reduce((s, x) => s + x.byteLength, 0), e = new DataView(new ArrayBuffer(22));
    e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, size, true); e.setUint32(16, off, true);
    return new Blob([...out, ...dir, e], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
  }
  // cell styles in xl/styles.xml: 1 bold, 2 dollars, 3 dollars bold, 4 percent, 5 percent bold, 6 0,000, 7 0.00, 8 0.00%
  function xmlSheet(rows, widths) {
    const cell = (c, r, i) => {
      if (c == null || c === "") return "";
      const o = typeof c === "object" ? c : { v: c }, ref = `${"ABCDEF"[i]}${r}`, s = o.s ? ` s="${o.s}"` : "";
      if (typeof o.v === "string") return `<c r="${ref}"${s} t="inlineStr"><is><t xml:space="preserve">${XE(o.v)}</t></is></c>`;
      return `<c r="${ref}"${s}>${o.f ? `<f>${XE(o.f)}</f>` : ""}<v>${+(+o.v).toPrecision(15)}</v></c>`;
    };
    return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cols>${widths.map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("")}</cols><sheetData>${rows.map((r, j) => `<row r="${j + 1}">${r.map((c, i) => cell(c, j + 1, i)).join("")}</row>`).join("")}</sheetData></worksheet>`;
  }
  function sheetXlsx() {
    const m = model(), items = sheetItems(m), W = works(m, items), at = {}, line = {};
    const inRows = [[{ v: "Section", s: 1 }, { v: "Number", s: 1 }, { v: "Value", s: 1 }, { v: "Units", s: 1 }, { v: "Where it comes from", s: 1 }]];
    items.forEach((x) => {
      at[x.k] = inRows.length + 1;
      const s = x.sel ? 0 : x.pc ? 8 : (x.unit || "").startsWith("$") ? 2 : TWO.has(x.k) || x.k === "per" || x.k === "creditPrice" ? 7 : 6;
      inRows.push([secName(x.sec), x.label, x.sel ? x.text : { v: x.value, s }, x.sel ? "" : unitText(x), x.src || ""]);
    });
    const outRows = [[{ v: `${((card.querySelector(".atlas__addr") || {}).textContent || "").trim().replace(/(.+)/, "$1: ")}${optName({ id: st.type, units: st.units, tenure: st.tenure, prog: st.prog })}`, s: 1 }],
      ["Change a number on the Inputs sheet and the lines with formulas follow. Lines the Atlas works out month by month are fixed here."], []];
    ["Costs", "Income", "Result"].forEach((h) => {
      outRows.push([{ v: h, s: 1 }, { v: "Amount", s: 1 }, { v: "Worked out", s: 1 }]);
      W.filter((r) => r.sec === h).forEach((r) => { line[r.id] = outRows.length + 1; outRows.push([r.sum ? { v: r.label, s: 1 } : r.label, { v: r.v, f: "", s: r.pc ? (r.sum ? 5 : 4) : r.sum ? 3 : 2, r }, r.say]); });
      outRows.push([]);
    });
    ansRows().forEach((r, i) => outRows.push(i === 1 ? [{ v: r[0], s: 1 }] : r));
    const a = m.a, ref = (t) => { const k = t.slice(1, -1); return t[0] === "[" ? `B${line[k]}` : at[k] ? `Inputs!C${at[k]}` : String(+(a[k] ?? 0)); };
    outRows.forEach((r) => { const c = r[1]; if (c && c.r) { if (/[{[]/.test(c.r.f) || /[-+*/]/.test(c.r.f.replace(/^\(0-/, ""))) c.f = c.r.f.replace(/\{\w+\}|\[\w+\]/g, ref); delete c.r; } });
    const styles = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="2"><numFmt numFmtId="164" formatCode="&quot;$&quot;#,##0;\\-&quot;$&quot;#,##0"/><numFmt numFmtId="165" formatCode="0.0%"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="9">${[[0, 0], [0, 1], [164, 0], [164, 1], [165, 0], [165, 1], [3, 0], [2, 0], [10, 0]].map(([n, f]) => `<xf numFmtId="${n}" fontId="${f}" fillId="0" borderId="0" xfId="0"${n ? ' applyNumberFormat="1"' : ""}${f ? ' applyFont="1"' : ""}/>`).join("")}</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;
    const R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships", CT = "application/vnd.openxmlformats-officedocument.spreadsheetml";
    save(zip([
      ["[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="${CT}.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="${CT}.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="${CT}.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="${CT}.styles+xml"/></Types>`],
      ["_rels/.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="${R}/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
      ["xl/workbook.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="${R}"><sheets><sheet name="How it works out" sheetId="1" r:id="rId1"/><sheet name="Inputs" sheetId="2" r:id="rId2"/></sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>`],
      ["xl/_rels/workbook.xml.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="${R}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="${R}/worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="${R}/styles" Target="styles.xml"/></Relationships>`],
      ["xl/styles.xml", styles],
      ["xl/worksheets/sheet1.xml", xmlSheet(outRows, [34, 16, 52])],
      ["xl/worksheets/sheet2.xml", xmlSheet(inRows, [16, 44, 14, 26, 80])],
    ]), `atlas-${lot.P.id}-spreadsheet.xlsx`);
  }
  const VIEW_ICON = {
    p: `<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.5" y="2.5" width="11" height="11" rx="1.5" fill="none" stroke="currentColor"/><path d="M5 6h6M5 8.5h6M5 11h4" stroke="currentColor"/></svg>`,
    a: `<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.5" y="2.5" width="11" height="11" fill="none" stroke="currentColor"/><path d="M2.5 6.2h11M2.5 9.8h11M6.2 2.5v11" stroke="currentColor"/></svg>`,
  };
  function viewHtml() {   // Guided | Spreadsheet, and each view's tools
    const nOv = Object.keys(st.ov).length;
    return `<div class="pf__modebar"><div class="pf__view" role="group" aria-label="View">${[["p", "Guided"], ["a", "Spreadsheet"]].map(([k, l]) => `<button type="button" data-sheet="${k}" aria-pressed="${(tab === "a") === (k === "a")}">${VIEW_ICON[k]}${l}</button>`).join("")}</div>
      <div class="pf__vtools">${tab === "a" ? `${nOv ? `<button type="button" class="pf__link" data-reset="*">Reset all ${nOv}</button>` : ""}<button type="button" class="pf__link" data-csv-sheet>Download CSV</button><button type="button" class="pf__link" data-xlsx>Download Excel</button>`
        : `<span class="pf__keyl" aria-hidden="true"><span>${PEN_SVG}Make it pencil</span><span>${UNLOCK_SVG}Lock</span></span><button type="button" class="pf__link" data-view="${adv() ? "simple" : "adv"}">${adv() ? "Close every section" : "Open every section"}</button>`}</div></div>`;
  }
  // The read-only numbers, one row for each kind (the site prep thresholds, each type's drawing), with a count.
  const gapRows = (gaps) => { const by = new Map(); gaps.forEach((x) => { const k = x.what + "|" + x.gap; by.set(k, [by.has(k) ? by.get(k)[0] : x, (by.has(k) ? by.get(k)[1] : 0) + 1]); }); return [...by.values()]; };
  function advHtml() {
    loadReg();
    if (!CE) loadCe();
    settle();
    const m = model(), items = sheetItems(m), W = works(m, items);
    const secs = SHEET.map(([key, title], i) => [key, title, i + 1, items.filter((x) => x.sec === key)]).filter(([, , , xs]) => xs.length);
    const nums = FIELDS.flatMap(([, rows]) => rows).filter((r) => items.some((x) => x.k === r[0] && !x.site));
    const top = drivers(nums, m.a), gaps = REG && REG.rows.filter((x) => x.gap);
    const secHtml = ([key, title, i, xs]) => {
      const groups = [...new Set(xs.map((x) => x.group))], mine = xs.filter((x) => x.mine).length;
      return `<details class="pf__ssx" data-ssec="${key}"${SSEC.has(key) ? "" : " open"}><summary class="pf__ssh"><span class="pf__sxn" aria-hidden="true">${i}</span><span class="pf__sxt">${title}</span><span class="pf__ssc">${xs.length} ${xs.length === 1 ? "number" : "numbers"}${mine ? `, ${mine} yours` : ""}</span></summary>
        <table class="pf__adv pf__sst"><tbody>${groups.map((g) => `${groups.length > 1 ? `<tr class="pf__ssg"><th colspan="3" scope="colgroup">${g}</th></tr>` : ""}${xs.filter((x) => x.group === g).map(sheetRow).join("")}`).join("")}</tbody></table>${key === "c" ? costHtml(m) : ""}</details>`;
    };
    return `${viewHtml()}${BACK === "f" ? `<p class="pf__back"><button type="button" class="pf__link" data-tab-go="f">← Back to Find what pencils</button></p>` : ""}${staleHtml()}
      <div class="pf__ss">
        <div class="pf__ssin"><h3 class="pf__ssh2">Inputs, all ${items.length}</h3><p class="pf__intro">Type over any figure. Yours are marked, and every tab uses them. The site’s can’t go past what the lot allows.</p>${secs.map(secHtml).join("")}</div>
        <div class="pf__ssout"><h3 class="pf__ssh2">How it works out</h3>
          <table class="pf__adv pf__how"><thead><tr><td></td><th scope="col">Amount</th><th scope="col">Worked out</th></tr></thead>${["Costs", "Income", "Result"].map((h) => `<tbody><tr class="pf__ssg"><th colspan="3" scope="colgroup">${h}</th></tr>${W.filter((r) => r.sec === h).map((r) => `<tr class="${r.sum ? "is-sum" : ""}" data-line="${r.id}"><th scope="row">${r.label}</th><td>${lineFig(r)}</td><td>${esc(r.say)}</td></tr>`).join("")}</tbody>`).join("")}</table>
          <p class="atlas__fine">The Excel download keeps these as formulas over the inputs; lines worked out month by month stay fixed there.</p>
          ${top.length ? `<div class="pf__drv"><p class="pf__drvh">What moves the answer most</p><p class="pf__drvp">The ${top.length} numbers that change profit most when each moves 20% either way.</p>
            <ol class="pf__drvl">${top.map(([x, sw]) => { const [k, label, unit] = x, it = items.find((y) => y.k === k); return `<li><span>${label}</span><span>${it && it.pc ? `${it.show}%` : unit.startsWith("$") ? `$${n0(it ? it.value : 0)}` : n0(it ? it.value : 0)}${unit.startsWith("$ ") ? ` ${unit.slice(2)}` : ""}</span><span>${secName(it ? it.sec : "")}; about ${usd(sw / 2)} either way</span></li>`; }).join("")}</ol></div>` : ""}
          ${gaps && gaps.length ? `<details class="pf__fold pf__wfold" data-fold="w-model-settings"${OPEN.has("w-model-settings") ? " open" : ""}><summary><span class="pf__ft">Model settings</span><span class="pf__fs">${gaps.length} numbers the model fixes</span></summary><div class="pf__fb"><p class="pf__drvp">Rules for measuring the lot and grading the result, and how each building type is drawn. Each says why it isn’t a field.</p><table class="atlas__rules pf__res pf__gaps"><tbody>${gapRows(gaps).map(([x, n]) => `<tr><th scope="row">${esc(x.what)}${n > 1 ? ` <span class="pf__mut">(${n})</span>` : ""}</th><td>${esc(x.gap.replace(/^Read-only: (.)/, (_, c) => c.toUpperCase()))}. <b class="pf__tier pf__tier--${(TIER[x.tier] || TIER.est)[1]}">${(TIER[x.tier] || TIER.est)[0]}</b></td></tr>`).join("")}</tbody></table></div></details>` : ""}
        </div>
      </div>
      <p class="atlas__fine">Loan rates as of ${new Date(D.rates.asOf + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }).replace(/^(Jan|Feb|Aug|Sep|Oct|Nov|Dec) /, "$1. ").replace(/^Sep\./, "Sept.")}: SOFR ${pct(D.rates.sofr, 2)}, 10-year Treasury ${pct(D.rates.t10, 2)}. ${lot.mfte === "STIA" ? "In the Targeted Investment Area for MFTE." : lot.mfte ? "In the Affordable Housing Emphasis Area for MFTE." : "Outside the MFTE areas."} ${lot.qct ? "In a Qualified Census Tract (30% more tax credits)." : "Not in a Qualified Census Tract."} <a href="/atlas-methods">How the Atlas works</a>.</p>`;
  }

  // ---- wiring ------------------------------------------------------------------------
  function tryOv(e) {   // a bar of What moves it most, or a scenario: its numbers become the reader's own
    const ov = TRY[+e.currentTarget.dataset.tryOv];
    if (!ov) return;
    Object.assign(st.ov, ov); draw();
  }
  function draw() {
    const body = card.querySelector(".pf"), y = card.scrollTop, ae = document.activeElement;
    const cols = [".pf__left", ".pf__right"].map((c) => { const x = body.querySelector(c); return x ? x.scrollTop : 0; });   // two columns scroll on their own
    const focus = ae && ae.id, inside = ae && ae !== body && body.contains(ae);
    // a pressed button is drawn anew: find it again by its first data- attribute, or else keep focus on the panel
    const dk = inside && !(focus && focus.startsWith("pf-")) && Array.from(ae.attributes).find((x) => x.name.startsWith("data-"));
    const again = dk ? `${ae.tagName.toLowerCase()}[${dk.name}="${CSS.escape(dk.value)}"]` : null;
    TRY = [];
    if ("pa".includes(tab)) { settle(); track(); syncLocks(); }
    body.innerHTML = tab === "a" ? `${barHtml(model())}${advHtml()}` : tab === "c" ? cmpHtml() : tab === "f" ? findHtml() : simpleHtml();
    card.classList.toggle("pf-wide", tab === "c" || tab === "a");
    card.classList.toggle("pf-two", tab === "p");   // two columns on wide screens (proforma.css)
    if (tab === "f") railDraw();
    card.scrollTop = y;
    [".pf__left", ".pf__right"].forEach((c, i) => { const x = body.querySelector(c); if (x) x.scrollTop = cols[i]; });
    if (focus && focus.startsWith("pf-")) { const el = document.getElementById(focus); if (el) el.focus(); }
    else if (inside) ((again && body.querySelector(again)) || body).focus({ preventScroll: true });
    mlBusy();
    body.querySelectorAll(".pf__src").forEach((x) => {   // say each thing once: a source is a small tag; its note opens on request
      const t = x.querySelector(".pf__tier");
      if (!t || t.classList.contains("pf__tier--mine") || x.querySelector("button, a")) return;
      const note = document.createElement("span"); note.className = "pf__srct"; note.hidden = true;
      while (t.nextSibling) note.appendChild(t.nextSibling);
      if (!note.textContent.trim()) return;
      const btn = document.createElement("button"); btn.type = "button"; btn.className = "pf__srcbtn"; btn.textContent = "Source"; btn.setAttribute("aria-expanded", "false");
      btn.addEventListener("click", () => { note.hidden = !note.hidden; btn.setAttribute("aria-expanded", String(!note.hidden)); });
      x.append(" ", btn, note);
    });
    body.querySelectorAll("[data-view]").forEach((x) => x.addEventListener("click", () => { MODE = x.dataset.view; try { localStorage.setItem("pfMode", MODE); } catch (e) { /* private mode */ } OPEN.clear(); draw(); }));
    body.querySelectorAll("details[data-fold]").forEach((x) => x.addEventListener("toggle", () => { if (x.open) OPEN.add(x.dataset.fold); else OPEN.delete(x.dataset.fold); }));
    body.querySelectorAll("[data-try-ov]").forEach((x) => x.addEventListener("click", tryOv));
    body.querySelectorAll("[data-try]").forEach((x) => x.addEventListener("click", () => { applyOpt(best()[+x.dataset.try]); draw(); }));
    const opt = (k) => (k === "xbest" ? EX.res.best : k.startsWith("xf") ? EX.res.frontier[+k.slice(2)] : FOUND && (k === "best" ? FOUND.best : FOUND[k]));
    body.querySelectorAll("[data-explore]").forEach((x) => x.addEventListener("click", () => { exRun(); draw(); }));
    body.querySelectorAll("[data-explore-stop]").forEach((x) => x.addEventListener("click", () => { exStop(); EX = null; draw(); }));
    const load = (sc) => { delete st.mix; Object.assign(st, E.settle(JSON.parse(JSON.stringify(sc)), ctx())); WI = null; };
    body.querySelectorAll("[data-show]").forEach((x) => x.addEventListener("click", () => { load(opt(x.dataset.show).scenario); setTab("p"); }));
    body.querySelectorAll("[data-math]").forEach((x) => x.addEventListener("click", () => { load(opt(x.dataset.math).scenario); BACK = "f"; setTab("a"); }));
    body.querySelectorAll("[data-pin-opt]").forEach((x) => x.addEventListener("click", () => { pin(opt(x.dataset.pinOpt).scenario); BACK = tab; setTab("c"); }));
    body.querySelectorAll("[data-pin]").forEach((x) => x.addEventListener("click", () => { pin(st); BACK = tab; setTab("c"); }));
    body.querySelectorAll("[data-fchip]").forEach((x) => x.addEventListener("click", () => { FCHIP = FCHIP === x.dataset.fchip ? null : x.dataset.fchip; draw(); }));
    body.querySelectorAll("[data-fset]").forEach((x) => x.addEventListener("click", () => {
      const [k, v] = x.dataset.fset.split(":");
      if (k === "units") locks.units = v === "fix" ? locks.units || st.units : null;
      if (k === "park") locks.park = v === "fix";
      if (k === "tenure") locks.tenure = v === "any" ? null : v;
      FCHIP = null; draw();
      const c = body.querySelector(`[data-fchip="${k}"]`); if (c) c.focus();
    }));
    body.querySelectorAll("[data-lk]").forEach((x) => x.addEventListener("click", () => { toggleLock(x.dataset.lk); if (PEN === x.dataset.lk) PEN = null; draw(); }));
    body.querySelectorAll("[data-pen]").forEach((x) => x.addEventListener("click", () => { PEN = PEN === x.dataset.pen ? null : x.dataset.pen; draw(); }));
    body.querySelectorAll("[data-pen-x]").forEach((x) => x.addEventListener("click", () => { const k = PEN; PEN = null; draw(); const b = body.querySelector(`[data-pen="${k}"]`); if (b) b.focus(); }));
    body.querySelectorAll("[data-pen-use], [data-pen-try]").forEach((x) => x.addEventListener("click", () => { usePencil(x.dataset.penUse || x.dataset.penTry); PEN = null; draw(); }));
    body.querySelectorAll("[data-ground]").forEach((x) => x.addEventListener("click", () => { st.ground = x.dataset.ground; st.units = 1e6; settle(); draw(); }));
    body.querySelectorAll("[data-plat]").forEach((x) => x.addEventListener("click", () => {
      if (tab === "f") { const b = found().r.best; Object.assign(st, E.settle(Object.assign(JSON.parse(JSON.stringify(b.scenario)), { plat: x.dataset.plat }), ctx())); setTab("p"); return; }
      st.plat = x.dataset.plat; settle(); draw();
    }));
    body.querySelectorAll("[data-mode]").forEach((x) => x.addEventListener("click", () => { setMode(x.dataset.mode); draw(); }));
    body.querySelectorAll("[data-wi]").forEach((x) => x.addEventListener("click", () => { WI = x.dataset.wi && WI !== x.dataset.wi ? x.dataset.wi : null; draw(); }));
    body.querySelectorAll("[data-wi-keep]").forEach((x) => x.addEventListener("click", () => { const sc = wiScenario(WI); st.units = sc.units; st.ov = sc.ov; WI = null; settle(); draw(); }));
    body.querySelectorAll("[data-load]").forEach((x) => x.addEventListener("click", () => { load(PINS[+x.dataset.load].sc); setTab("p"); }));
    body.querySelectorAll("[data-unpin]").forEach((x) => x.addEventListener("click", () => { PINS.splice(+x.dataset.unpin, 1); draw(); }));
    body.querySelectorAll("[data-csv]").forEach((x) => x.addEventListener("click", csv));
    body.querySelectorAll("[data-csv-sheet]").forEach((x) => x.addEventListener("click", sheetCsv));
    body.querySelectorAll("[data-xlsx]").forEach((x) => x.addEventListener("click", sheetXlsx));
    body.querySelectorAll("[data-sheet]").forEach((x) => x.addEventListener("click", () => { const k = x.dataset.sheet; if (k === tab) return; if (k === "a" && "fp".includes(tab)) BACK = tab; setTab(k); }));
    body.querySelectorAll("details[data-ssec]").forEach((x) => x.addEventListener("toggle", () => { if (x.open) SSEC.delete(x.dataset.ssec); else SSEC.add(x.dataset.ssec); }));
    body.querySelectorAll("select[data-ss]").forEach((x) => x.addEventListener("change", () => {   // the spreadsheet's design choices
      const k = x.dataset.ss, v = x.value;
      if (k === "type") pickType(v);
      if (k === "tenure") { st.tenure = v; incSet(incParts()); }
      if (k === "where") { parkCustom = false; st.park = Object.assign({}, st.park, { where: v }); }
      if (k === "prog") { const p = v.split("+"); if (p.includes("p2p")) lot = Object.assign({}, lot, { p2p: true }); incSet({ mfte: p.find((y) => y.startsWith("mfte")) || null, p2p: p.includes("p2p"), lihtc: p.includes("lihtc") }); }
      settle(); draw();
    }));
    body.querySelectorAll("input[data-ss=per]").forEach((x) => x.addEventListener("change", () => {
      const v = Number(x.value);
      if (x.value === "" || !Number.isFinite(v) || v < 0) return;
      st.park = Object.assign({}, st.park, { per: v, count: null }); settle(); draw();
    }));
    body.querySelectorAll("[data-type]").forEach((x) => x.addEventListener("click", () => { pickType(x.dataset.type); draw(); }));
    body.querySelectorAll("[data-mixp]").forEach((x) => x.addEventListener("click", () => setMix(E.mix({ units: st.units, mix: MIXES[+x.dataset.mixp][1] }, ctx()))));
    body.querySelectorAll("[data-bed]").forEach((x) => x.addEventListener("click", () => { const c = E.mix(st, ctx()), b = +x.dataset.bed; c[b] = Math.max(0, c[b] + Number(x.dataset.d)); setMix(c); }));
    body.querySelectorAll("input[data-rentby]").forEach((r) => r.addEventListener("change", () => {
      const v = Number(r.value);
      if (r.value === "" || !Number.isFinite(v) || v < 0) return;
      remember(); st.ov.rentBy = Object.assign({}, st.ov.rentBy, { [r.dataset.rentby]: Math.round(v) }); draw();
    }));
    body.querySelectorAll("[data-rentby-reset]").forEach((x) => x.addEventListener("click", () => {
      remember(); const by = Object.assign({}, st.ov.rentBy); delete by[x.dataset.rentbyReset];
      if (Object.keys(by).length) st.ov.rentBy = by; else delete st.ov.rentBy;
      draw();
    }));
    const park = (o) => { st.park = Object.assign({}, st.park, o); draw(); };
    body.querySelectorAll("[data-pper]").forEach((x) => x.addEventListener("click", () => { parkCustom = false; park({ per: Number(x.dataset.pper), count: null }); }));
    body.querySelectorAll("[data-pcustom]").forEach((x) => x.addEventListener("click", () => { parkCustom = true; draw(); const el = document.getElementById("pf-pnum"); if (el) el.focus(); }));
    body.querySelectorAll("input[data-pnum]").forEach((x) => x.addEventListener("change", () => {
      const v = Number(x.value);
      if (x.value === "" || !Number.isFinite(v) || v < 0) return;
      park(st.park.count != null ? { count: Math.round(v) } : { per: v });
    }));
    body.querySelectorAll("[data-pmode]").forEach((x) => x.addEventListener("click", () => {
      const k = model().pk;
      if (x.dataset.pmode === "count" && st.park.count == null) park({ count: k.want, per: null });
      if (x.dataset.pmode === "per" && st.park.count != null) park({ per: st.units ? Math.round(st.park.count / st.units * 100) / 100 : 0, count: null });
    }));
    body.querySelectorAll("[data-util]").forEach((x) => x.addEventListener("click", () => { const k = `${x.dataset.util}By`; delete st.ov[k]; if (E.defaults(st, ctx())[k] !== x.dataset.who) st.ov[k] = x.dataset.who; draw(); }));
    body.querySelectorAll(".bp__more").forEach((x) => x.addEventListener("toggle", () => { if (x.dataset.open === "site") SITE_OPEN = x.open; else PARTS = x.open; }));
    body.querySelectorAll("[data-bdown]").forEach((x) => x.addEventListener("click", () => { BDOWN = Number(x.dataset.bdown); draw(); }));
    body.querySelectorAll("[data-ppaid]").forEach((x) => x.addEventListener("click", () => { if (x.dataset.ppaid === "1") { if (st.ov.parkFee === 0) delete st.ov.parkFee; if (!(E.assumptions(st, ctx()).parkFee > 0)) st.ov.parkFee = D.parking.fee || 60; } else st.ov.parkFee = 0; draw(); }));
    body.querySelectorAll("[data-ptake]").forEach((x) => x.addEventListener("click", () => { const v = Number(x.dataset.ptake); if (v === 1) delete st.ov.parkTake; else st.ov.parkTake = v; draw(); }));
    body.querySelectorAll("[data-playout]").forEach((x) => x.addEventListener("click", () => { Object.assign(st, E.settle(E.parkLayouts(st, ctx())[+x.dataset.playout].scenario, ctx())); parkCustom = false; draw(); }));
    body.querySelectorAll("[data-pwhere]").forEach((x) => x.addEventListener("click", () => park({ where: x.dataset.pwhere })));
    body.querySelectorAll("[data-preset]").forEach((x) => x.addEventListener("click", () => { parkCustom = false; park(st.type === "town" ? { where: "none" } : { per: null, count: null }); }));
    body.querySelectorAll("[data-pfix]").forEach((x) => x.addEventListener("click", () => { Object.assign(st, E.settle(E.parkFixes(st, ctx())[+x.dataset.pfix].scenario, ctx())); parkCustom = false; draw(); }));
    body.querySelectorAll("[data-cmpu]").forEach((x) => x.addEventListener("click", () => { st.units = Number(x.dataset.cmpu); settle(); draw(); }));
    body.querySelectorAll("input[data-inc]").forEach((x) => x.addEventListener("change", () => {
      const o = incParts(), k = x.dataset.inc;
      if (k === "p2p") lot = Object.assign({}, lot, { p2p: x.checked });   // ticking it says the lot was public parking
      if (k === "lihtc") Object.assign(o, x.checked ? { mfte: null, p2p: false, lihtc: true } : { lihtc: false });
      else Object.assign(o, { lihtc: false, [k]: k === "mfte" ? (x.checked ? (progOpen("mfte12") ? "mfte12" : "mfte8") : null) : x.checked });
      incSet(o); settle(); draw();
    }));
    body.querySelectorAll("[data-mfte]").forEach((x) => x.addEventListener("click", () => { incSet(Object.assign(incParts(), { mfte: x.dataset.mfte, lihtc: false })); settle(); draw(); }));
    body.querySelectorAll("[data-ten]").forEach((x) => x.addEventListener("click", () => { st.tenure = x.dataset.ten; incSet(incParts()); draw(); }));
    body.querySelectorAll("input[data-k]").forEach((r) => {   // a number row: its typed figure, or its slider
      const typed = r.type !== "range", row = r.closest(".pf__nr"), twin = row && row.querySelector(typed ? ".pf__nrr" : ".pf__nri");
      if (!typed && twin) r.addEventListener("input", () => { twin.value = figure(Number(r.value), "pct" in twin.dataset, Number(r.step)); });
      r.addEventListener("change", () => {
        const k = r.dataset.k, raw = r.value.replace(/[^\d.\-−]/g, "").replace("−", "-");
        let v = Number(raw);
        if (raw === "" || !Number.isFinite(v)) return;
        if ("pct" in r.dataset) v /= 100;
        if (typed && r.min !== "" && r.max !== "") v = Math.min(Number(r.max), Math.max(Number(r.min), v));   // a design figure stays inside what the lot allows
        if (k === "costSf") setCostSf(v, model()); else if (k.startsWith("ov.")) st.ov[k.slice(3)] = v; else st[k] = Math.round(v);
        if (k === "size") delete st.mix;   // a new average size: the mix follows it again
        settle(); draw();
      });
    });
    body.querySelectorAll("details[data-sec]").forEach((x) => x.addEventListener("toggle", () => { if (x.open) SEC.add(x.dataset.sec); else SEC.delete(x.dataset.sec); }));
    body.querySelectorAll("[data-jump]").forEach((x) => x.addEventListener("click", () => {
      const sec = body.querySelector(`details[data-sec="${x.dataset.jump}"]`);
      if (!sec) return;
      sec.open = true; SEC.add(x.dataset.jump);
      sec.scrollIntoView({ block: "start" }); sec.querySelector("summary").focus({ preventScroll: true });
    }));
    body.querySelectorAll("input[data-site]").forEach((r) => r.addEventListener("change", () => { st[r.dataset.site] = Number(r.value) || 0; settle(); draw(); }));
    body.querySelectorAll("input[data-ov]").forEach((r) => r.addEventListener("change", () => {
      const v = Number(r.value);
      if (r.value !== "" && Number.isFinite(v)) { if (r.dataset.ov === "cost") setCostSf(v, model()); else st.ov[r.dataset.ov] = isPct(r.dataset.ov) ? v / 100 : v; }
      draw();
    }));
    body.querySelectorAll("[data-undo-step]").forEach((x) => x.addEventListener("click", () => { if (!STEP) return; restore(STEP.prev); LOG = STEP.log; STEP = null; parkCustom = false; settle(); LAST = snap(); draw(); }));
    body.querySelectorAll("[data-reset-all]").forEach((x) => x.addEventListener("click", () => { restore(BASE); LOG = []; STEP = null; parkCustom = false; settle(); LAST = snap(); CHG_OPEN = false; draw(); }));
    body.querySelectorAll(".pf__chg").forEach((x) => x.addEventListener("toggle", () => { CHG_OPEN = x.open; }));
    body.querySelectorAll(".pf__why").forEach((x) => x.addEventListener("toggle", () => { WHY = x.open; if (WHY && FANS && !x.querySelector("li")) x.querySelector("ul").innerHTML = whyHtml(FANS); }));
    body.querySelectorAll("[data-details]").forEach((x) => x.addEventListener("click", () => {
      if (PHONE.matches) { ANS_OPEN = !ANS_OPEN; card.classList.toggle("pf-ans", ANS_OPEN); draw(); if (!ANS_OPEN) return; }
      const a = body.querySelector("#pf-ans"); if (a) { a.scrollIntoView({ block: "start" }); a.focus({ preventScroll: true }); }
    }));
    body.querySelectorAll("[data-reset]").forEach((x) => x.addEventListener("click", () => { if (x.dataset.reset === "*") st.ov = {}; else delete st.ov[x.dataset.reset]; draw(); }));
    body.querySelectorAll("[data-tab-go]").forEach((x) => x.addEventListener("click", () => { if ("ac".includes(x.dataset.tabGo) && "fp".includes(tab)) BACK = tab; setTab(x.dataset.tabGo); }));
  }
  // Each tab keeps its own scroll (issue 409, PR 2), so going back to a tab returns the reader where they were.
  let SCROLL = {};
  const scrollers = () => [card, ...card.querySelectorAll(".pf__main, .pf__left, .pf__right, .pf__rail")];
  const keepScroll = () => { SCROLL[tab] = scrollers().map((x) => x.scrollTop); };
  const putScroll = () => { const v = SCROLL[tab] || []; scrollers().forEach((x, i) => { x.scrollTop = v[i] || 0; }); };
  const WIDE = window.matchMedia ? window.matchMedia("(min-width: 1200px)") : { matches: false };
  if (WIDE.addEventListener) WIDE.addEventListener("change", () => { if (card && card.isConnected) railDraw(); });
  function railDraw() {   // the answer beside Zoning and Find what pencils, at 1,200 px and up
    const rail = card && card.querySelector(".pf__rail");
    if (!rail) return;
    const on = WIDE.matches && "zf".includes(tab);
    rail.hidden = !on;
    card.classList.toggle("pf-rail", on);
    if (!on) { rail.innerHTML = ""; return; }
    settle();
    const m = model();
    rail.innerHTML = `<div class="pf__answ">${answerHtml(st, m, tab === "z" ? "Likeliest to pencil" : "Your design")}</div>${costBar(m)}
      <p class="pf__acts"><button type="button" class="pf__btn" data-tab-go="p">Test this building</button></p>`;
  }
  function fadeIn() {   // a quick fade as a tab's page changes; none for readers who ask for less motion (proforma.css)
    const main = card.querySelector(".pf__main");
    if (!main) return;
    main.classList.remove("pf-in"); void main.offsetWidth; main.classList.add("pf-in");
  }
  function setTab(k) {
    if (card && k !== tab) keepScroll();
    const was = tab;
    tab = k;
    const shown = "ac".includes(k) ? BACK : k;   // The spreadsheet and Compare open from a tab, which stays marked
    card.querySelectorAll(".pf__tabs [role=tab]").forEach((x) => { const on = x.dataset.tab === shown; x.setAttribute("aria-selected", String(on)); x.tabIndex = on ? 0 : -1; });
    card.classList.toggle("pf-two", k === "p");
    card.querySelector(".pf__zoning").hidden = k !== "z";
    card.querySelector(".pf").hidden = k === "z";
    card.querySelector(".pf").setAttribute("aria-labelledby", `pf-tab-${shown}`);
    if (was !== k) fadeIn();
    railDraw();
    if (k === "f" && foundKey() !== FOUNDKEY) {   // the search takes a moment on a phone: show the tab first, then search
      const body = card.querySelector(".pf");
      body.innerHTML = `<p class="pf__mlwait" role="status">Searching designs…</p>`;
      requestAnimationFrame(() => setTimeout(() => { if (tab === "f" && card.querySelector(".pf") === body) { found(); draw(); putScroll(); } }, 0));
      return;
    }
    if (k !== "z") draw();
    putScroll();
  }

  // The county's map data has only the land value; its SCOUT page also has the market total, so the
  // building's assessed value is fetched for the one lot opened (functions/scout.js). Without it, the
  // card keeps its estimate.
  const SCOUTS = new Map();
  function assessed(B, id) {
    const got = SCOUTS.get(id) || fetch(`/scout?pid=${encodeURIComponent(id)}`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    SCOUTS.set(id, got);
    got.then((v) => {
      if (!v || !v.found || v.building == null || !lot || lot.B !== B) return;
      Object.assign(B, { value: v.building, total: v.total, valueYear: v.year });
      if (card && tab !== "z") draw();
    });
  }

  function attach(p, el) {
    exStop(); EX = null; MLJOB++; ML = null;   // another lot: this lot's futures test and wider search stop
    if (!p || p.skip || !p.floorAreaSqFt || p.fam === "ind") return;
    ready().then(() => {
      if (!SNAP || !el.isConnected || el.dataset.lot !== String(p.id) || el.querySelector(".pf__tabs")) return;
      lot = E.site(p, LAYERS, SNAP);
      RING = p.ringLL || null;
      if (lot.B) assessed(lot.B, p.id);
      const fits = D.types.filter((t) => !why(t));
      if (!fits.length) return;
      card = el;
      el.classList.add("pf-on");   // one width for every tab
      delete st.ov.land;   // a reader's other numbers (rates, margin, and so on) follow them from lot to lot
      delete st.mix; PREV = null; BASE = null; CHG_OPEN = false; PEN = null; ANS_OPEN = false; el.classList.remove("pf-ans");
      DLK.forEach((x) => { locks[x] = null; }); MLK.clear();
      pickType(fits[fits.length - 1].id);
      PINS.length = 0; WI = null;
      const r = POLICY === "decision" ? null : E.pick(E.search(st, ctx(), {}), ctx());
      if (r) applyOpt(r.best);   // open on the best fit of every design tested
      else if (POLICY === "decision") { const d = AN.run(st, ctx(), {}, POLICY); if (d.design) applyOpt({ scenario: d.design.scenario }); }
      const head = el.querySelector(".atlas__sub");
      if (!head) return;
      const rest = document.createElement("div");
      rest.className = "pf__zoning";
      while (head.nextSibling) rest.appendChild(head.nextSibling);
      const tabs = document.createElement("div");
      tabs.className = "pf__tabs"; tabs.setAttribute("role", "tablist"); tabs.setAttribute("aria-label", "This lot");
      tabs.innerHTML = [["z", "Zoning"], ["f", "Find what pencils"], ["p", "Test my building"]]
        .map(([k, l]) => `<button type="button" role="tab" data-tab="${k}" id="pf-tab-${k}" aria-controls="${k === "z" ? "pf-zoning" : "pf-panel"}" aria-selected="${k === "z"}" tabindex="${k === "z" ? 0 : -1}">${l}</button>`).join("");
      const pf = document.createElement("div");
      pf.className = "pf"; pf.hidden = true; pf.id = "pf-panel"; pf.tabIndex = -1; pf.setAttribute("role", "tabpanel");
      rest.id = "pf-zoning"; rest.setAttribute("role", "tabpanel"); rest.setAttribute("aria-labelledby", "pf-tab-z");
      // Issue 409, PR 2: one frame for every tab. At 1,200 px and up the card keeps one size: the tab's page on the left,
      // the answer on the right (Test my building brings its own; Zoning and Find what pencils get the rail).
      const frame = document.createElement("div"), main = document.createElement("div"), rail = document.createElement("aside");
      frame.className = "pf__body"; main.className = "pf__main"; rail.className = "pf__rail"; rail.setAttribute("aria-label", "The answer"); rail.hidden = true;
      main.append(rest, pf); frame.append(main, rail);
      head.after(tabs, frame);
      rail.addEventListener("click", (e) => { const b = e.target.closest("[data-tab-go]"); if (b) setTab(b.dataset.tabGo); });
      SCROLL = {};
      tabs.addEventListener("click", (e) => { const b = e.target.closest("[data-tab]"); if (b) setTab(b.dataset.tab); });
      tabs.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
        const keys = ["z", "f", "p"], i = (Math.max(0, keys.indexOf("ac".includes(tab) ? BACK : tab)) + (e.key === "ArrowRight" ? 1 : 2)) % 3;
        setTab(keys[i]); tabs.querySelector(`[data-tab="${keys[i]}"]`).focus();
      });
      if (tab !== "z") setTab("ac".includes(tab) ? BACK : tab);   // stay on the tab the reader was using
      else railDraw();
    });
  }

  // Combine lots (issue 331, step 4): the lots one by one against the joined site, on the card's own data and answer.
  const joined = (lots, whole, opts) => ready().then(() => (SNAP && AN ? AN.joined(lots, whole, SNAP, LAYERS, Object.assign({ policy: POLICY }, opts)) : null));
  window.ProForma = { attach, ready, joined, _state: () => ({ st, lot, snap: SNAP, model: () => model(), best, found: () => found().r, answer: () => found().ans, policy: POLICY, pins: PINS, locks, bounds: () => bounds(), compare: () => E.compare(st, ctx()), draw }) };
})();
