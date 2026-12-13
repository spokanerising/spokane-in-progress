/* The Development Atlas pro forma (issue 314, beta): two tabs on a lot’s card. The math is
   proforma/engine.js (issue 320, step B); this file only draws the card and keeps its scenario.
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
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));


  // ---- data: loaded once, when the first lot opens; the math is proforma/engine.js -----------
  const E = window.ProFormaEngine;
  let SNAP = null, LAYERS = null, D = null;
  const json = (u) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  let loading = null;
  const ready = () => loading || (loading = Promise.all(["/data/proforma.json", "/data/rates.json", "/data/market.json", "/data/benefits.json",
    "/layers/mfte.geojson", "/layers/qct.geojson", "/layers/impact-fees.geojson", "/layers/zips.geojson"].map(json))
    .then(([proforma, rates, market, benefits, mfte, qct, tifs, zips]) => {
      SNAP = E && E.snapshot({ proforma, rates, market, benefits }, today());   // market.py's rates (weekly) and Zillow (monthly), each dated
      D = SNAP && SNAP.D;
      LAYERS = { mfte, qct, tifs, zips };
    }));

  const dayName = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."][m - 1]} ${d}, ${y}`; };
  const monthName = (ym) => { const [y, m] = ym.split("-").map(Number); return `${["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."][m - 1]} ${y}`; };

  // ---- state: the scenario on the card; every number comes from the engine -------------------
  const st = { ov: {} };
  let lot = null, card = null, tab = "z";
  const ctx = () => ({ snap: SNAP, site: lot });
  const TYPES = () => D.types;
  const typeOf = (id) => D.types.find((x) => x.id === id);
  const why = (t) => E.why(t, lot.P);
  const noLimit = () => E.noLimit(lot.P);
  const bounds = () => E.bounds(st, ctx());
  const settle = () => { Object.assign(st, E.settle(st, ctx())); };
  const pickType = (id) => { Object.assign(st, E.pickType(st, id, ctx())); };
  const applyOpt = (o) => { Object.assign(st, E.settle(o.scenario, ctx())); };   // exactly the scenario it was ranked on
  const defaults = () => E.defaults(st, ctx());
  const A = () => E.assumptions(st, ctx());
  const model = () => E.evaluate(st, ctx());
  const best = () => E.options(st, ctx());
  const target = () => E.target(st, ctx());
  const PROGRAMS = E ? E.PROGRAMS : [];
  const progNo = (g) => E.progNo(g, st, ctx());
  const cond = () => E.cond(st);
  const zipRatio = (key) => E.zipRatio(key, ctx());
  const saleKey = () => E.saleKey(st);
  const COND = {
    condo: ["Needs a warranty quote", "Condos carry warranty and defect-liability costs this estimate doesn’t include yet. Buildings of up to 12 homes and four floors may qualify for a cheaper insured warranty under recent state law. Get a quote before relying on these numbers."],
    lihtc: ["Needs a tax-credit award", "Tax credits are awarded competitively by the Washington State Housing Finance Commission. This assumes an award."],
  };

  const TIER = { Spokane: ["Spokane", "local"], "Wash.": ["Wash.", "state"], "U.S.": ["U.S.", "us"], est: ["Placeholder", "est"] };
  const OLD = " Older than usual: the latest refresh may have failed.";
  const tag = (k) => {
    const t = typeOf(st.type), P = lot.P, MARKET = SNAP.market, RENTS = SNAP.rents, pv = SNAP.prov;
    const s = k === "cost" ? ["Wash.", t.costSrc] : k === "land" && P.landValue ? ["Spokane", "County assessed land value for this lot; sale prices often run higher"]
      : k === "tif" ? ["Spokane", `${D.sources.tif[1]}: ${lot.tif}${lot.tifMapped ? "" : " (estimated from the lot’s location; the city’s map decides)"}`]
      : k === "rent" && zipRatio("rent") ? ((z) => ["Spokane", `A placeholder level for new apartments, adjusted for ZIP code ${lot.zip}: Zillow’s typical rent there is $${n0(z.here)}, against $${n0(z.city)} citywide (${monthName(MARKET.month.rent)}).${pv.market.stale ? OLD : ""}`])(zipRatio("rent"))
      : k === "sale" && zipRatio(saleKey()) ? ((z) => ["Spokane", `A placeholder level for new homes, adjusted for ZIP code ${lot.zip}: Zillow’s typical ${saleKey() === "condo" ? "condo" : "home"} value there is ${usd(z.here)}, against ${usd(z.city)} citywide${MARKET.newHome ? `. New homes in the Spokane area sold for a median ${usd(MARKET.newHome.price)} in ${monthName(MARKET.newHome.month)}` : ""}.${pv.market.stale ? OLD : ""}`])(zipRatio(saleKey()))
      : (k === "rate" || k === "perm") && D.rates.live ? ["U.S.", `${k === "rate" ? `SOFR (New York Fed), ${pct(D.rates.sofr, 2)}, plus ${D.rates.constructionSpread * 100} points` : `10-year Treasury, ${pct(D.rates.t10, 2)}, plus ${D.rates.permSpread * 100} points`}; updated weekly, as of ${dayName(D.rates.asOf)}.${pv.rates.stale ? OLD : ""}`]
      : (k === "rate" || k === "perm") ? ["est", `This week’s rates didn’t load, so this uses ${k === "rate" ? "SOFR" : "the 10-year Treasury"} as of ${dayName(D.rates.asOf)}`]
      : k === "growth" && RENTS && RENTS.five != null ? ["Spokane", `${D.sources.growth[1]}: ${pct(RENTS.five, 1)} a year over the five years to ${monthName(RENTS.month)}${RENTS.ten ? `, ${pct(RENTS.ten, 1)} over 10` : ""}.${pv.growth.stale ? OLD : ""}`]
      : D.sources[k];
    if (!s) return "";
    const [name, cls] = TIER[s[0]] || TIER.est;
    return `<span class="pf__src"><b class="pf__tier pf__tier--${cls}">${name}</b> ${esc(s[1])}</span>`;
  };

  const PROG_SHORT = { market: "", mfte12: ", with a 12-year MFTE", mfte8: ", with an 8-year MFTE", lihtc: ", with tax credits" };
  const optName = (o) => (["tri", "four"].includes(o.id) ? `A ${o.name.toLowerCase()}` : o.id === "town" ? `${o.units} townhomes` : `${o.units} homes in ${o.id === "walk" ? "walk-up flats" : o.id === "pod" ? "a 5-over-1" : o.id === "high" ? "a high-rise" : "a mid-rise"}`) +
    ` ${o.tenure === "rent" ? "to rent" : o.id === "town" ? "to sell" : "sold as condos"}${PROG_SHORT[o.prog]}`;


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
    const fit = TYPES().filter((x) => !why(x)), nofit = TYPES().filter((x) => why(x) && !(x.onlyDowntown && lot.P.fam !== "dt"));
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
        ${cond() ? `<p class="pf__no pf__no--warn">${COND[cond()][1]}</p>` : ""}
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
    const b = bounds(), d = defaults(), a = A(), m = model(), rent = m.rent;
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
      if (!SNAP || !el.isConnected || el.dataset.lot !== String(p.id) || el.querySelector(".pf__tabs")) return;
      lot = E.site(p, LAYERS, SNAP);
      const fits = D.types.filter((t) => !why(t));
      if (!fits.length) return;
      card = el;
      el.classList.add("pf-on");   // one width for every tab
      delete st.ov.land;   // a reader's other numbers (rates, margin, and so on) follow them from lot to lot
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

  window.ProForma = { attach, ready, _state: () => ({ st, lot, snap: SNAP, model: () => model(), best }) };
})();
