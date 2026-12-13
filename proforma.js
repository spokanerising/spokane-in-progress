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
  const st = { ov: {}, park: { per: null, count: null, where: "surface" } };   // parking: none set until the reader picks
  let parkCustom = false, RING = null;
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
    condo: ["Needs a warranty quote", "Condos carry warranty and defect-liability costs this estimate doesn’t include yet. Buildings of up to 12 homes and four floors may qualify for a cheaper insured warranty under recent state law (see “Rent or sell?” below). Get a quote before relying on these numbers."],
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
    const short = m.pk && m.pk.short, good = !short && m.margin >= m.a.margin;
    const head = m.profit >= 0 ? `${usd(m.profit)} profit, ${pct(m.margin)} of cost` : `A loss of ${usd(-m.profit)}, ${pct(-m.margin)} of cost`;
    const tone = good ? "is-good" : short || m.profit < 0 ? "is-bad" : "is-close";
    return `<div class="pf__verdict ${tone}${small ? " is-small" : ""}">
      <p class="pf__vk">${short ? `Can’t be built as drawn <span>${short} parking ${short === 1 ? "space" : "spaces"} short; these numbers count the ${m.pk.have} that fit</span>` : `${good ? "Pencils" : "Doesn’t pencil"} <span>against a ${pct(m.a.margin)} target</span>`}</p>
      <p class="pf__big"><strong>${head}</strong></p>
      ${small ? "" : `<p class="pf__vs">${m.maxLand > 0 ? `It could pay up to <strong>${usd(m.maxLand)}</strong> for the land, which we put at ${usd(m.land)}.` : `It falls short even if the land were free.`}</p>`}
    </div>`;
  }
  function costBar(m) {
    const need = m.tdc * (1 + m.a.margin), top = Math.max(need, m.worth) * 1.04;
    const w = (v) => `${(Math.max(0, v) / top * 100).toFixed(2)}%`;
    const segs = [["land", m.land, "Land"], ["hard", m.hard, "Building"], ...(m.park ? [["park", m.park, "Parking"]] : []), ["soft", m.soft + m.fees, "Design and fees"], ["fin", m.interest + m.holding, "Interest"], ["profit", need - m.tdc, "Profit needed"]];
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


  // ---- parking (issue 320, step C) -----------------------------------------------------------
  const PER = [0, 0.5, 0.75, 1, 1.5];
  const WHERE = { surface: "Surface lot", inside: "Garage in the building", under: "Underground" };
  const TOWNW = { none: ["None", "Cars on the street"], pad: ["Driveway pad", "A paved space beside each home"], garage1: ["1-car garage, ground floor", "Built into each home, below the rooms"], garage2: ["2-car garage, ground floor", "Takes most of the ground floor"] };
  const spaces = (n) => `${n0(n)} ${n === 1 ? "space" : "spaces"}`;
  const perTxt = (v) => String(+v.toFixed(2));

  // A rough plan of the lot: the building, rows of spaces along a driveway, open land. Drawn from areas, not a survey.
  function sketch(m) {
    const k = m.pk, lot = k.lotSqFt, foot = k.buildSqFt, outN = k.have - (k.inN || 0);
    if (!lot || !foot || k.where === "under") return "";
    const ring = RING || [];
    let w = 140, h = 100;
    if (ring.length > 2) {   // the lot's own proportions, from its outline
      const xs = ring.map((q) => q[0] * 245000), ys = ring.map((q) => q[1] * 364000);
      w = Math.max(...xs) - Math.min(...xs); h = Math.max(...ys) - Math.min(...ys);
      if (h > w) [w, h] = [h, w];   // drawn wide, the building on the left and the spaces on the right
    }
    const sc = Math.sqrt(lot / (w * h)); w *= sc; h *= sc;
    const per = Math.max(1, Math.floor((h - 10) / 9));
    const bh = h - 2, bw = Math.max(10, Math.min(w - 2, foot / bh));
    if (outN && w - bw - 4 < 42) return "";   // too narrow to draw rows; the words above say it
    const st2 = [], miss = [];
    let x = bw + 4, left = outN;
    while (left > 0) {
      for (const side of [0, 1]) {
        const n = Math.min(per, left); left -= n;
        for (let i = 0; i < n; i++) st2.push(`<rect class="pk-stall" x="${(x + side * 42).toFixed(1)}" y="${(8 + i * 9).toFixed(1)}" width="18" height="9"/>`);
        if (!left) break;
      }
      st2.unshift(`<rect class="pk-aisle" x="${(x + 18).toFixed(1)}" y="2" width="24" height="${(h - 2).toFixed(1)}"/>`);
      x += 60;
    }
    for (let i = 0; i < k.short; i++) miss.push(`<rect class="pk-miss" x="${(w + 4 + (i % 3) * 19).toFixed(1)}" y="${(6 + Math.floor(i / 3) * 10).toFixed(1)}" width="18" height="9"/>`);
    const extra = k.short ? 62 : 0, fs = Math.max(4, w / 30);
    const label = (txt, dy) => {   // across the building if it fits, up its side if not, or not at all
      const need = txt.length * fs * 0.56, cx = 1 + bw / 2, cy = h - bh / 2 - 1 + dy;
      if (need < bw - 4) return `<text class="pk-t pk-t--w" x="${cx.toFixed(1)}" y="${cy.toFixed(1)}" text-anchor="middle" style="font-size:${fs}px">${txt}</text>`;
      if (need < bh - 4 && bw > fs * 2.6) return `<text class="pk-t pk-t--w" x="${(cx + dy).toFixed(1)}" y="${(h - bh / 2 - 1).toFixed(1)}" text-anchor="middle" transform="rotate(-90 ${(cx + dy).toFixed(1)} ${(h - bh / 2 - 1).toFixed(1)})" style="font-size:${fs}px">${txt}</text>`;
      return "";
    };
    const inTxt = k.inN ? label(`${spaces(k.inN)} on the ground floor`, fs * 1.3) : "";
    const area = (v) => `${n0(Math.round(v / 100) * 100)} sq. ft. (${Math.round(v / lot * 100)}%)`;
    const open = Math.max(0, lot - foot - k.landSqFt);
    return `<figure class="pk__sketch"><svg viewBox="-2 -2 ${(w + 4 + extra).toFixed(1)} ${(h + 4).toFixed(1)}" role="img" aria-label="A rough sketch of the lot: the building, ${spaces(outN)} outside${k.inN ? ` and ${k.inN} inside` : ""}${k.short ? `, and ${k.short} that don’t fit` : ""}">
        <rect class="pk-open" x="0" y="0" width="${w.toFixed(1)}" height="${h.toFixed(1)}"/>
        <rect class="pk-bld" x="1" y="${(h - bh - 1).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}"/>
        ${label(`${n0(m.units)} homes, ${st.floors} floors`, 0)}${inTxt}
        ${st2.join("")}${miss.join("")}
        ${k.short ? `<text class="pk-t pk-t--alert" x="${(w + 33).toFixed(1)}" y="${(Math.ceil(k.short / 3) * 10 + 14).toFixed(1)}" text-anchor="middle" style="font-size:${fs}px">${k.short} short</text>` : ""}
        <rect class="pk-lot" x="0" y="0" width="${w.toFixed(1)}" height="${h.toFixed(1)}"/>
      </svg>
      <figcaption class="pk__key"><span><i class="pk-k-bld"></i>Building</span>${outN ? `<span><i class="pk-k-stall"></i>Parking</span><span><i class="pk-k-aisle"></i>Driveway</span>` : ""}<span><i class="pk-k-open"></i>Open land</span></figcaption>
      <details class="pk__cap"><summary>A rough sketch, not a site plan</summary>We fit 9-by-18-foot spaces along 24-foot driveways on the land the building and some open space leave (about ${n0(D.parking.sqFt.surface)} sq. ft. a space), before checking stormwater, fire access, or accessible spaces. Building ${area(foot)}; parking and driveways ${area(k.landSqFt)}; open land ${area(open)}.</details></figure>`;
  }

  function parkHtml(m) {
    if (!D.parking) return "";
    const k = m.pk, p = st.park || {}, t = m.t, town = t.id === "town";
    if (town) {
      const rows = E.TOWN_PARK.map((w) => { const sc = Object.assign({}, st, { park: { where: w } }), r = E.evaluate(E.settle(sc, ctx()), ctx()); return [w, r]; });
      const cur = p.where || "none", g = D.parking.garageSqFt[cur];
      const res = cur === "none" ? "No parking: cars on the street."
        : cur === "pad" ? `Each of the ${n0(st.units)} townhomes has a paved driveway pad beside it.`
        : `Each of the ${n0(st.units)} townhomes has a <strong>${cur === "garage1" ? "1-car" : "2-car"} garage</strong> on the ground floor (${n0(g)} sq. ft.), wood-framed like the rest, at garage cost: about $${n0(m.a.parkGarage)} a sq. ft. against $${n0(m.a.cost)} for the rooms above. Each home keeps its ${n0(st.size)} sq. ft.`;
      return `<div class="pk"><p class="pk__h">Parking</p>
        <div class="pk__row"><span class="pk__lab">Where cars go</span><div class="pf__chips" role="group" aria-label="Where cars go">${E.TOWN_PARK.map((w) => `<button type="button" class="pf__chip" data-pwhere="${w}" aria-pressed="${w === cur}">${TOWNW[w][0]}</button>`).join("")}</div></div>
        <p class="pk__res">${res}${k.short ? ` <span class="pk__short">The garages don’t fit in the floor area zoning allows.</span>` : ""}</p>
        <table class="pk__alts"><thead><tr><th scope="col">Parking</th><th scope="col">Spaces</th><th scope="col">Parking cost</th><th scope="col">Profit</th></tr></thead><tbody>
        ${rows.map(([w, r]) => `<tr${w === cur ? ` class="is-mine"` : ""}><th scope="row">${TOWNW[w][0]}<em>${w === cur ? "Shown here" : TOWNW[w][1]}</em>${w === cur ? "" : `<button type="button" class="pf__link" data-pwhere="${w}">Show it</button>`}</th><td>${r.pk.short ? "Won’t fit" : n0(r.pk.have)}</td><td>${r.park ? usd(r.park) : "—"}</td><td>${pct(r.margin, 1)}</td></tr>`).join("")}
        </tbody></table></div>`;
    }
    const mode = p.count != null ? "count" : "per", set = p.per != null || p.count != null;
    const custom = parkCustom || (p.per != null && !PER.includes(p.per));
    const res = !set ? `No parking set. Spokane sets <b>no minimum</b> in most zones (SMC 17C.230.110); pick a number to see what fits and what it costs.`
      : !k.want ? "No parking: no spaces and no cost."
      : `${mode === "per" ? `${n0(st.units)} homes × ${perTxt(p.per)} = <strong>${spaces(k.want)}</strong>.` : `<strong>${spaces(k.want)}</strong> for ${n0(st.units)} homes, ${perTxt(k.want / st.units)} a home.`} `
        + (k.short ? `${k.where === "inside" ? "A garage in the building and the land beside it fit" : k.where === "under" ? "One level underground fits" : "A surface lot here fits"} ${n0(k.fit)}: <span class="pk__short">${spaces(k.short)} short</span>. Your plan stays as you set it; below are ways to get there.`
          : k.where === "inside" ? (k.inN ? `${n0(k.inN)} in a garage on the ground floor, ${n0(k.have - k.inN)} outside.` : `All ${n0(k.have)} fit outside, so none need to go inside.`)
          : k.where === "under" ? `All ${n0(k.have)} fit on one level underground, which adds ${D.parking.underMonths} months to construction.`
          : `All ${n0(k.have)} fit in a surface lot beside the building.`);
    let fixes = "";
    if (k.short) {
      const f = E.parkFixes(st, ctx()), mine = mode === "per" ? `${perTxt(p.per)} per home` : `${spaces(p.count)}`;
      const lab = (x) => x.kind === "fewer" ? ["Fewer homes", `A smaller building leaves room. Keeps your ${mine}.`]
        : x.kind === "taller" ? ["A taller building", `${x.floors} floors on a smaller footprint leaves more land. Keeps your ${mine}.`]
        : x.kind === "inside" ? ["A garage in the building", `${spaces(E.parking(x.scenario, ctx()).inN)} on the ground floor${x.floors > st.floors ? `, adding a floor` : ""}. Keeps your ${mine}.`]
        : x.kind === "under" ? ["Underground", `One level under the lot. Keeps your ${mine}.`]
        : [x.scenario.park.per != null ? `${perTxt(x.scenario.park.per)} per home` : `${spaces(x.spaces)}`, `Fits, but relaxes your ${mine}.`];
      fixes = `<table class="pk__alts"><thead><tr><th scope="col">Ways to get there</th><th scope="col">Homes</th><th scope="col">Spaces</th><th scope="col">Parking cost</th><th scope="col">Profit</th></tr></thead><tbody>
        <tr class="is-mine"><th scope="row">Your plan as set<em>${spaces(k.short)} short; can’t be built as drawn</em></th><td>${n0(st.units)}</td><td>${n0(k.have)} of ${n0(k.want)}</td><td>—</td><td>—</td></tr>
        ${f.map((x, i) => { const [a1, a2] = lab(x); return `<tr><th scope="row">${a1}<em>${a2}</em><button type="button" class="pf__link" data-pfix="${i}">Show it</button></th><td>${n0(x.units)}</td><td>${n0(x.spaces)}</td><td>${usd(x.park)}</td><td>${pct(x.margin, 1)}</td></tr>`; }).join("")}
        </tbody></table>`;
    }
    return `<div class="pk"><p class="pk__h">Parking${set ? ` <button type="button" class="pf__link pk__undo" data-preset>Clear</button>` : ""}</p>
      <div class="pk__row"><span class="pk__lab" id="pk-per">${mode === "per" ? "Spaces per home" : "Spaces in all"}</span>
        ${mode === "per" ? `<div class="pf__chips" role="group" aria-labelledby="pk-per">${PER.map((v) => `<button type="button" class="pf__chip" data-pper="${v}" aria-pressed="${!custom && p.per === v}">${v === 0 ? "None" : perTxt(v)}</button>`).join("")}<button type="button" class="pf__chip" data-pcustom aria-pressed="${custom}">Custom</button></div>` : ""}
        ${mode === "count" || custom ? `<span class="pf__inw"><input class="pf__in pk__num" id="pf-pnum" type="number" inputmode="decimal" min="0" step="${mode === "per" ? 0.05 : 1}" value="${mode === "per" ? (p.per ?? "") : p.count}" data-pnum aria-labelledby="pk-per"><span class="pf__u">${mode === "per" ? "a home" : "spaces"}</span></span>` : ""}</div>
      <div class="pk__row"><span class="pk__lab" id="pk-where">Where cars go</span>
        <label class="pf__selw"><span class="visually-hidden">Where cars go</span><select class="pf__sel" data-pwhere-sel>${Object.entries(WHERE).map(([w, l]) => `<option value="${w}"${w === k.where ? " selected" : ""}>${l}</option>`).join("")}</select></label>
        <div class="pf__seg2" role="group" aria-label="Count parking"><button type="button" data-pmode="per" aria-pressed="${mode === "per"}">Per home</button><button type="button" data-pmode="count" aria-pressed="${mode === "count"}">Total spaces</button></div></div>
      <p class="pk__res">${res}</p>
      ${set && k.want ? sketch(m) : ""}${fixes}
    </div>`;
  }
  function parkMoney(m) {   // under the verdict: what parking costs and earns, and the fee or premium that pays it back
    if (!m.pk || !m.pk.have) return "";
    const be = E.parkBreakEven(st, ctx()), k = m.pk, each = m.park / k.have;
    const zero = E.evaluate(Object.assign({}, st, { ov: Object.assign({}, st.ov, { [m.rent ? "parkFee" : "parkSale"]: 0 }) }), ctx());
    const pay = !be ? `Even a high ${m.rent ? "fee" : "price"} wouldn’t pay them back.`
      : be.value === 0 ? "They pay for themselves even at no charge."
      : m.rent ? `A fee of <b>$${n0(Math.ceil(be.value))} a month</b> pays back what they cost; at $0, profit would be ${pct(zero.margin, 1)} of cost.`
      : `They pay for themselves if buyers pay about <b>${usd(Math.round(be.value / 100) * 100)} more</b> for each home. We don’t assume they will; move the slider if your sales evidence says so.`;
    return `<p class="pk__note"><b>Parking:</b> ${spaces(k.have)} cost <b>${usd(m.park)}</b> to build, ${usd(each)} each.${m.rent && m.a.parkFee ? ` At $${n0(m.a.parkFee)} a month they bring in about ${usd(k.have * m.a.parkFee * 12 * (1 - m.a.vac))} a year.` : ""} ${pay}${be ? ` With no parking at all, profit would be ${pct(be.noParking, 1)}.` : ""}</p>`;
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
    const goal = target(), theirs = "margin" in st.ov, r = best(), top = r[0], ok = top && !top.cond && !top.short && top.margin >= goal;
    const beat = top && !top.cond && r.find((o) => o.cond && o.margin > top.margin);   // an option we can't price that looks better
    const showing = top && top.id === st.type && top.tenure === st.tenure && top.prog === st.prog && top.units === st.units && top.size === st.size;
    const rec = top ? `<div class="pf__rec ${ok ? "is-good" : ""}">
        <div class="pf__rectop"><div>
          <p class="pf__reck">${ok ? "Most likely to pencil" : top.cond && top.margin >= goal ? "Might pencil" : "Closest to penciling"}</p>
          <p class="pf__recm">${optName(top)}: ${pct(top.margin, !ok && Math.round(top.margin * 100) >= Math.round(goal * 100) ? 1 : 0)} profit on cost${ok || top.margin >= goal ? "" : `, short of ${theirs ? "your" : "the usual"} ${pct(goal)}`}.${top.cond ? ` ${COND[top.cond][0]}.` : ""}</p></div>
          ${showing ? `<span class="pf__recon">Shown below</span>` : `<button type="button" class="pf__try" data-try="0">Show it</button>`}</div>
        ${beat ? `<p class="pf__fine2">${optName(beat)} might reach ${pct(beat.margin)}, but it ${COND[beat.cond][0].toLowerCase()}, which this estimate leaves out.</p>` : ""}
        ${r.length > 1 ? `<details class="pf__recmore"><summary>See the other options</summary><ol>${r.slice(1, 5).map((o, i) => `<li><button type="button" class="pf__link" data-try="${i + 1}">${optName(o)}</button><span class="pf__recp">${pct(o.margin)}</span>${o.cond ? `<em>${COND[o.cond][0]}</em>` : ""}${o.short ? `<em>Parking ${o.short} short</em>` : ""}</li>`).join("")}</ol>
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
        ${parkHtml(m)}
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
          ${m.pk && m.pk.have ? (rent ? slider("ov.parkFee", "Parking fee", `$${n0(a.parkFee)}`, 0, 300, 5, a.parkFee, "a space a month")
            : slider("ov.parkSale", "Parking adds to each sale", usd(a.parkSale), 0, 80000, 1000, a.parkSale, a.parkSale ? "a home" : "a home, until you know")) : ""}
        </div>
        ${parkMoney(m)}
      </section>
      ${compareHtml()}
      <section class="pf__sec"><h3 class="pf__h"><span>${D.condo ? 5 : 4}</span>Timeline and return</h3>
        <div class="pf__tlbar" aria-hidden="true">${tl.map(([, v, c]) => `<i class="pf__tl pf__tl--${c}" style="width:${(v / span * 100).toFixed(2)}%"></i>`).join("")}</div>
        <p class="pf__key">${tl.map(([l, v, c]) => `<span><i class="pf__tl--${c}"></i>${l}, ${c === "hold" ? `${m.holdYrs} years` : `${v} months`}</span>`).join("")}</p>
        <p class="pf__ret">${ret}${sale}</p>
        ${rent ? `<div class="pf__sliders">${slider("ov.hold", "Sell after", `${m.holdYrs} years`, 3, 15, 1, m.holdYrs, "changes the investors’ return, not the verdict")}</div>` : ""}
      </section>
      <button type="button" class="pf__go" data-tab-go="a">${nOv ? `Edit your ${nOv === 1 ? "own number" : `${nOv} own numbers`}` : "Use your own numbers"}</button>
      <p class="atlas__fine">A rough, beta estimate for curious readers, not financial advice or an appraisal. Several inputs are placeholders until local figures arrive; each is labeled in Your numbers.</p>`;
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
      <section class="pf__sec"><h3 class="pf__h"><span>4</span>Rent or sell? The same building, two ways</h3>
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
        <p class="cmp__fine">A screening aid with the statutes cited, not legal advice. Washington counsel should review before you rely on it. ${c.rentSc.prog !== "market" ? "The rental keeps your program; condos sell at market. " : ""}Condo papers and the enclosure inspection are placeholders, labeled in Your numbers.</p>
      </section>`;
  }

  // ---- tab: Your numbers ------------------------------------------------------------------
  // [key, label, unit, step, source, rent/sell only]
  const FIELDS = [
    ["The site", [["units", "Homes", "", 1, "site"], ["size", "Average home", "sq. ft.", 10, "site"], ["floors", "Floors", "", 1, "site"], ["land", "Land price", "$", 1000, "land"]]],
    ["Building costs", [["cost", "Building cost", "$ a sq. ft.", 1, "cost"], ["soft", "Design, engineering, and legal", "% of building", 0.5, "soft"],
      ["permits", "Building permit and plan review", "$", 100, "permits"], ["tif", "Traffic impact fees", "$", 100, "tif"], ["hookups", "Water and sewer hookups", "$", 100, "gfc"]]],
    ["Income", [["rentHome", "Rent", "$ a month a home", 5, "rent", "rent"], ["vac", "Vacancy", "%", 0.5, "vac", "rent"], ["opex", "Upkeep, insurance, management", "$ a home a year", 50, "opex", "rent"],
      ["tax", "Property tax", "% of value", 0.01, "tax", "rent"], ["cap", "Cap rate", "%", 0.05, "cap", "rent"], ["saleHome", "Sale price", "$ a home", 1000, "sale", "sell"], ["sellCost", "Selling costs", "%", 0.5, "sellcost", "sell"]]],
    ["Parking", [["parkSurface", "A surface space", "$", 100, "parkSurface"], ["parkInside", "A space in a garage in the building", "$", 100, "parkInside"], ["parkUnder", "An underground space", "$", 100, "parkUnder"],
      ["parkPad", "A townhome driveway pad", "$", 100, "parkPad"], ["parkGarage", "A townhome garage", "$ a sq. ft.", 1, "parkGarage"],
      ["parkFee", "Parking fee", "$ a space a month", 5, "parkFee", "rent"], ["parkSale", "Parking adds to each sale", "$ a home", 1000, "parkSale", "sell"]]],
    ["Washington condo law", [["condoSetup", "Condo papers and association setup", "$", 1000, "condoSetup", "sell"], ["enclosure", "Building-enclosure inspection, if required", "$", 1000, "enclosure"],
      ["quote", "Warranty or liability insurance quote", "$", 1000, "quote", "sell"]]],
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
    body.querySelectorAll("select[data-pwhere-sel]").forEach((x) => x.addEventListener("change", () => park({ where: x.value })));
    body.querySelectorAll("[data-pwhere]").forEach((x) => x.addEventListener("click", () => park({ where: x.dataset.pwhere })));
    body.querySelectorAll("[data-preset]").forEach((x) => x.addEventListener("click", () => { parkCustom = false; park(st.type === "town" ? { where: "none" } : { per: null, count: null }); }));
    body.querySelectorAll("[data-pfix]").forEach((x) => x.addEventListener("click", () => { Object.assign(st, E.settle(E.parkFixes(st, ctx())[+x.dataset.pfix].scenario, ctx())); parkCustom = false; draw(); }));
    body.querySelectorAll("[data-cmpu]").forEach((x) => x.addEventListener("click", () => { st.units = Number(x.dataset.cmpu); settle(); draw(); }));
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
      RING = p.ringLL || null;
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

  window.ProForma = { attach, ready, _state: () => ({ st, lot, snap: SNAP, model: () => model(), best, bounds: () => bounds(), compare: () => E.compare(st, ctx()), draw }) };
})();
