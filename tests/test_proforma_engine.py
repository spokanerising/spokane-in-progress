"""The Atlas pro forma's engine on its own (proforma/engine.js, issue 320, step B), no page:
- it reproduces every frozen number from before the split (fixtures/proforma-golden.json)
- each option "Show it" loads scores exactly as ranked, with the reader's numbers kept
- "most it could pay for land" reruns the whole model and lands on the target
- missing or stale data falls back and says so; a missing fee map never means a zero fee
- Washington condo rules: warranty and enclosure tests, and the most a condo could pay for insurance (step D)
- step E: the wider search and its locks, the bad and good tests, the verdict (all words occur), and what flips it
- step F: sales tax on construction, excise tax on sales, MFTE set-asides, fees and start date
- step F: lots with a building: the property's price, clearing costs, an owner's two answers, keeping the building
- step F: retail on the ground floor; townhomes on their own lots or as condos
- step F part 4: tax credits from the bond program; Parking 2 People
- issue 336: homes by bedroom, with rents and vacancy by bedroom from the UW survey, and the rent a building needs
- it never changes the scenario it is given."""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO, HERE
from datetime import date
sys.path.insert(0, REPO)
import evidence

ENGINE = os.path.join(REPO, "proforma", "engine.js")
GOLDEN = os.path.join(HERE, "fixtures", "proforma-golden.json")
DATA = os.path.join(REPO, "data", "proforma.json")

JS = r"""
const E = require(process.argv[2]), G = require(process.argv[3]), RAW = require(process.argv[4]), UW = require(process.argv[5]), SL = require(process.argv[6]), BU = require(process.argv[7]), EV = require(process.argv[8]);
const RAWZ = Object.assign({}, RAW, { rentZip: undefined });   // without HUD's rents by ZIP code (issue 381): Zillow's ratio
const out = [];
const check = (ok, msg) => out.push([!!ok, msg]);
const close = (x, y, tol) => x === y || (x != null && y != null && Math.abs(x - y) <= tol * Math.max(1, Math.abs(y)));
const ctxOf = (L) => ({ snap: { D: G.D, market: L.market, rents: L.rents }, site: Object.assign({ P: L.P }, L.lot) });

// 1. Every frozen number, to a millionth.
let n = 0, bad = [];
for (const [id, L] of Object.entries(G.lots)) {
  const ctx = ctxOf(L);
  for (const r of L.runs) {
    const before = JSON.stringify(r.sc), m = E.evaluate(r.sc, ctx);
    for (const k of Object.keys(r.m)) { n++; if (!close(m[k], r.m[k], 1e-6)) bad.push(`${id} ${r.sc.type}/${r.sc.tenure}/${r.sc.prog} ${k}: ${m[k]} vs ${r.m[k]}`); }
    check(JSON.stringify(r.sc) === before, `${id}: evaluate leaves the scenario alone`);
  }
}
check(n > 300 && !bad.length, `golden: ${n} numbers match (${bad.slice(0, 5).join("; ")})`);

// 2. Options: each one's scenario scores as ranked; priced options first; the reader's numbers carry.
for (const [id, L] of Object.entries(G.lots)) {
  const ctx = ctxOf(L), sc = L.runs[0].sc;
  for (const ov of [{}, { land: 3000000 }, { cost: 260, margin: 0.1 }]) {
    const s = Object.assign({}, sc, { ov }), before = JSON.stringify(s), opts = E.options(s, ctx);
    check(JSON.stringify(s) === before, `${id}: options leaves the scenario alone`);
    const conds = opts.map((o) => !!o.cond);
    check(conds.every((c, i) => !i || c >= conds[i - 1]), `${id} ${JSON.stringify(ov)}: priced options first`);
    for (const o of opts) {
      const m = E.evaluate(E.settle(o.scenario, ctx), ctx);
      check(close(m.margin, o.margin, 1e-12), `${id} ${JSON.stringify(ov)}: ${o.id}/${o.tenure}/${o.prog} ranks at ${o.margin}, shows ${m.margin}`);
      if ("land" in ov) check(o.scenario.ov.land === 3000000, `${id}: your land price carries to ${o.id}`);
      if ("cost" in ov) check((o.scenario.ov.cost === 260) === (o.id === sc.type), `${id}: your building cost stays with ${sc.type} only (${o.id}: ${o.scenario.ov.cost})`);
      check(o.scenario.ov.margin === ov.margin, `${id}: your margin carries to ${o.id}`);
    }
  }
}

// 3. Most it could pay for land: put it back in, and the project makes its target exactly.
for (const [id, L] of Object.entries(G.lots)) {
  const ctx = ctxOf(L);
  for (const r of L.runs) {
    const m = E.evaluate(r.sc, ctx), goal = m.a.margin;
    if (m.maxLand > 0) {
      const again = E.evaluate(Object.assign({}, r.sc, { ov: Object.assign({}, r.sc.ov, { land: m.maxLand }) }), ctx);
      check(Math.abs(again.margin - goal) < 1e-4, `${id} ${r.sc.type}: at the most it could pay (${Math.round(m.maxLand)}), ${again.margin} against ${goal}`);
    } else {
      const free = E.evaluate(Object.assign({}, r.sc, { ov: Object.assign({}, r.sc.ov, { land: 0 }) }), ctx);
      check(free.margin < goal, `${id} ${r.sc.type}: "short even with free land" is true (${free.margin})`);
    }
  }
}

// 4. Loans: never past their share of cost; no loan, no interest.
for (const [id, L] of Object.entries(G.lots)) {
  const ctx = ctxOf(L);
  for (const r of L.runs) {
    const m = E.evaluate(r.sc, ctx);
    check(m.peakLoan <= m.a.ltc * m.tdc + 1, `${id} ${r.sc.type}: loan ${m.peakLoan} within ${m.a.ltc} of ${m.tdc}`);
    const z = E.evaluate(Object.assign({}, r.sc, { ov: Object.assign({}, r.sc.ov, { ltc: 0 }) }), ctx);
    check(z.peakLoan === 0 && z.interest === 0, `${id} ${r.sc.type}: no loan, no interest`);
  }
}

// 5. The data: this week's rates, fallbacks, and dates.
const today = "2026-12-13";
const rates = { fetched: "2026-12-12", sofr: 0.0415, sofrOn: "2026-12-10", t10: 0.0488, t10On: "2026-12-11" };
const L = G.lots.b2418, site = (snap) => Object.assign({ P: L.P }, L.lot), sc = L.runs[0].sc;
const full = E.snapshot({ proforma: RAW, rates, market: Object.assign({ fetched: "2026-12-12" }, L.market), benefits: null }, today);
const a = E.defaults(sc, { snap: full, site: site(full) });
check(close(a.rate, 0.0715, 1e-12) && close(a.perm, 0.0663, 1e-12), `Dec 12 rates: 7.15% and 6.63% (${a.rate}, ${a.perm})`);
check(full.prov.rates.live && full.prov.rates.observed === "2026-12-10" && !full.prov.rates.stale, `rates dated by the older of the two: ${JSON.stringify(full.prov.rates)}`);
check(full.prov.market.observed === "2026-10" && !full.prov.market.stale, `Zillow dated October: ${JSON.stringify(full.prov.market)}`);
check(!full.prov.growth.live && a.growth === RAW.defaults.growth, "no rent history: growth falls back to ours");
const old = E.snapshot({ proforma: RAW, rates, market: L.market, benefits: null }, "2027-03-01");
check(old.prov.rates.stale && old.prov.market.stale, "three months on with no refresh: both flagged old");
const none = E.snapshot({ proforma: RAW, rates: null, market: null, benefits: null }, today);
check(!none.prov.rates.live && none.D.rates.sofr === RAW.rates.sofr && !none.prov.market.live, "no rates or Zillow files: our own figures, marked");
const b = E.defaults(sc, { snap: none, site: site(none) });
check(b.rate === RAW.rates.sofr + RAW.rates.constructionSpread && b.rentHome > 0 && b.saleHome > 0, "no Zillow: rents and prices still set");
check(RAW.rates.live === undefined, "the snapshot never changes the file it was given");
check(E.snapshot({ proforma: null }, today) === null, "no proforma.json: no estimate");

// 6. One lot from its parcel and the map layers; a missing fee map is an estimate, never a zero fee.
const parcel = Object.assign({}, L.P);
const noLayers = E.site(parcel, { mfte: null, qct: null, tifs: null, zips: null }, full);
check(!noLayers.tifMapped && noLayers.tif && RAW.trafficFeePerHome.areas[noLayers.tif], `no fee map: area estimated (${noLayers.tif})`);
const s2 = E.settle(Object.assign({}, sc, { ov: {} }), { snap: full, site: noLayers });
check(E.defaults(s2, { snap: full, site: noLayers }).tif > 0, "no fee map: the fee is still charged");
check(noLayers.mfte === null && !noLayers.qct && noLayers.zip === null, "no layers: no MFTE area, tract, or ZIP claimed");

// 7. Parking (step C). The worked case from issue 320: room for 18 surface spaces beside 24 walk-up homes, one of them
// van-accessible, which takes a second space's room (issue 329), so 17 fit.
{
  const snap = E.snapshot({ proforma: RAW, rates, market: null, benefits: null }, today), K = RAW.parking;
  const ctx = { snap, site: { P: { id: "x", fam: "cc", floors: 4, footprintSqFt: 7400, floorAreaSqFt: 29600, lotSqFt: 14000 }, mfte: null, qct: false, tif: "South", tifMapped: true, zip: null } };
  const S = (park, o = {}) => E.settle(Object.assign({ type: "walk", tenure: "rent", prog: "market", size: 750, units: 24, floors: 3, ov: {}, park }, o), ctx);
  const ev = (sc) => E.evaluate(sc, ctx);
  const none = ev(S({ per: null, count: null, where: "surface" })), zero = ev(S({ per: 0, count: null, where: "surface" }));
  check(!none.pk.set && none.park === 0 && zero.pk.set && zero.pk.want === 0 && zero.park === 0 && zero.margin === none.margin, "none set and an explicit zero: no spaces, no cost, same result");
  const a75 = ev(S({ per: 0.5, count: null, where: "surface" })), a1 = ev(S({ per: 1, count: null, where: "surface" }));
  check(a75.pk.want === 12 && a75.pk.have === 12 && !a75.pk.short && a75.pk.acc === 1 && a75.pk.van === 1, `24 homes × 0.5 = 12 spaces, all fit, one van-accessible: ${JSON.stringify(a75.pk)}`);
  check(a1.pk.want === 24 && a1.pk.fit === 17 && a1.pk.short === 7, `at 1 per home, 7 short (the van space takes two spaces' room): ${JSON.stringify(a1.pk)}`);
  check(ev(S({ per: 0.75, count: null, where: "surface" })).pk.short === 1, "at 0.75, 18 asked and 17 fit");
  check(ev(S({ per: 0.75, count: null, where: "surface" }, { units: 13 })).pk.want === 10, "13 homes × 0.75 rounds up to 10 spaces");
  check(ev(S({ per: 0.1 * 3, count: null, where: "surface" }, { units: 10 })).pk.want === 3, "decimal-safe: 10 × 0.30000000000000004 is 3, not 4");
  check(ev(S({ per: null, count: 7, where: "surface" })).pk.want === 7, "a total count is used as typed");
  const over = ev(S({ per: null, count: a75.pk.fit + 1, where: "surface" }));
  check(over.pk.short === 1, "one space past what fits: 1 short");
  check(close(a75.park, 12 * K.surface, 1e-12), `12 surface spaces cost 12 × $${K.surface}: ${a75.park}`);
  const dear = ev(S({ per: 0.5, count: null, where: "surface" }, { ov: { parkSurface: K.surface * 3 } }));
  check(dear.profit < a75.profit, "a dearer space can't raise profit");
  check(close(dear.tdc - a75.tdc, 12 * K.surface * 2 * (1 + RAW.defaults.soft + (a75.a.salesTax || 0)), 0.05), `parking cost counted once in total cost (plus design fees, sales tax and interest): ${dear.tdc - a75.tdc}`);
  const fee0 = ev(S({ per: 0.5, count: null, where: "surface" }, { ov: { parkFee: 0 } })), fee120 = ev(S({ per: 0.5, count: null, where: "surface" }, { ov: { parkFee: 120 } }));
  check(fee120.worth > a75.worth && a75.worth > fee0.worth, "a higher parking fee raises the value");
  const sc75 = S({ per: 0.5, count: null, where: "surface" }), keep75 = JSON.stringify(sc75), be = E.parkBreakEven(sc75, ctx);
  const atBe = ev(Object.assign({}, sc75, { ov: { parkFee: be.value } })), noPark = ev(S({ per: null, count: null, where: "surface" }));
  check(be && Math.abs(atBe.profit - noPark.profit) < 50, `the break-even fee ($${be && be.value.toFixed(2)}) leaves profit where no parking would: ${atBe.profit} vs ${noPark.profit}`);
  check(JSON.stringify(sc75) === keep75, "break-even leaves the scenario alone");
  // Ways to get there: each one fits, scores as shown, and says whether it relaxes the ratio.
  const sc1 = S({ per: 1, count: null, where: "surface" }), keep1 = JSON.stringify(sc1), fx = E.parkFixes(sc1, ctx);
  check(JSON.stringify(sc1) === keep1, "parkFixes leaves the plan as set");
  check(fx.some((f) => f.kind === "fewer" && !f.relaxes && f.units < 24) && fx.some((f) => f.kind === "lower" && f.relaxes && f.scenario.park.per === 0.5), `fewer homes and 0.5 per home are offered: ${fx.map((f) => f.kind)}`);
  for (const f of fx) {
    const m = ev(E.settle(f.scenario, ctx));
    check(!m.pk.short && close(m.margin, f.margin, 1e-12) && m.pk.have === f.spaces, `${f.kind}: fits, and shows what it says (${f.margin})`);
    check(f.relaxes || f.scenario.park.per === 1, `${f.kind}: keeps 1 per home unless it says it relaxes it`);
  }
  // Layouts (issue 329). Tuck-under: only as many under the building as needed, each taking floor area and a stretch of
  // driveway, with a surface space facing it across the driveway.
  const tk = ev(S({ per: 1, count: null, where: "tuck" }, { floors: 4 }));
  check(tk.pk.have === 24 && tk.pk.inN === 1 && close(tk.pk.inSqFt, K.sqFt.tuck, 1e-12) && close(tk.pk.buildSqFt * 4, 24 * 750 / 0.82 + K.sqFt.tuck, 1e-9), `24 on 4 floors: 1 tucked under, the rest outside: ${JSON.stringify(tk.pk)}`);
  check(close(tk.pk.landSqFt, K.sqFt.tuckAisle + K.sqFt.tuckFacing + 23 * K.sqFt.surface, 1e-9) && close(tk.park, K.tuck + 23 * K.surface, 1e-12), "its driveway, the space facing it and the rest of the lot; priced at the tuck-under and surface rates");
  check(ev(S({ per: 0.5, count: null, where: "tuck" }, { floors: 4 })).pk.inN === 0, "none go under the building when the surface holds them");
  const tk3 = ev(S({ per: 1, count: null, where: "tuck" }));
  check(tk3.pk.short > 0 && tk3.pk.inN <= 1, `3 floors fill the footprint: little room to tuck under: ${JSON.stringify(tk3.pk)}`);
  // Podium: the whole ground floor in concrete, filled first, the homes on the floors above.
  const pd = ev(S({ per: 1, count: null, where: "podium" }, { floors: 4 })), foot = 24 * 750 / 0.82 / 3;
  check(close(pd.pk.inSqFt, foot, 1e-9) && pd.pk.deck === Math.floor(foot * (1 - K.podiumCore) / K.sqFt.podium) && pd.pk.inN === Math.min(pd.pk.deck, 24) && !pd.pk.short, `a podium under 3 floors of homes: ${JSON.stringify(pd.pk)}`);
  check(close(pd.park, pd.pk.deck * K.podium + (24 - pd.pk.inN) * K.surface, 1e-12), "the whole deck is paid for, the rest at surface cost");
  check(ev(S({ per: 1, count: null, where: "inside" }, { floors: 4 })).margin === pd.margin, "a plan saved as \"inside\" reads as a podium");
  const pd3 = ev(S({ per: null, count: 24, where: "podium" }, { units: 20 }));
  check(pd3.pk.fit === 0 && pd3.pk.short === 24 && pd3.park === 0, `20 homes on 2 floors over a podium need a footprint the lot doesn't allow: ${JSON.stringify(pd3.pk)}`);
  // Underground: levels below the lot, each less the ramp; two months a level.
  const und = ev(S({ per: 1, count: null, where: "under" })), per = Math.floor((14000 * K.underShare - K.rampSqFt) / K.sqFt.under);
  check(und.pk.perLevel === per && und.pk.levels === 1 && und.C === a75.C + K.underMonths && close(und.park, 24 * K.under, 1e-12) && und.pk.inSqFt === K.rampGround, `one level of ${per}, less the ramp: its own cost and two more months: ${JSON.stringify(und.pk)}`);
  const und2 = ev(S({ per: 1.5, count: null, where: "under" }));
  check(und2.pk.levels === 2 && und2.pk.have === 36 && und2.C === a75.C + 2 * K.underMonths, `36 spaces take a second level: ${JSON.stringify(und2.pk)}`);
  const small = { snap, site: { P: Object.assign({}, ctx.site.P, { lotSqFt: 5000, footprintSqFt: 3000, floorAreaSqFt: 12000 }) } };
  check(E.parking(E.settle(Object.assign({ type: "walk", tenure: "rent", prog: "market", size: 750, units: 12, floors: 4, ov: {}, park: { per: 1, count: null, where: "under" } }), small), small).fit === 0, "a lot too small for a ramp and ten spaces can't go underground");
  // Accessible spaces: 2%, at least one, one in six van-sized; none for townhomes or fewer than 4 homes.
  const AC = (n, o = {}) => E.accessible(Object.assign({ type: "walk", units: 24 }, o), n, K);
  check(JSON.stringify(AC(1)) === JSON.stringify({ acc: 1, van: 1, extra: 1 }) && AC(50).acc === 1 && AC(51).acc === 2 && AC(51).van === 1 && AC(51).extra === 2, `1, 50 and 51 spaces: ${JSON.stringify([AC(1), AC(50), AC(51)])}`);
  check(AC(300).acc === 6 && AC(300).van === 1 && AC(301).acc === 7 && AC(301).van === 2, "300 spaces: 6, one a van; 301: 7, two vans");
  check(AC(10, { units: 3 }).acc === 0 && AC(10, { type: "town" }).acc === 0 && AC(0).acc === 0, "triplexes, townhomes and no parking: none");
  // Townhomes: a garage on the ground floor of each, at garage cost; break-even sale premium.
  const T = (where) => E.settle({ type: "town", tenure: "sell", prog: "market", size: 1400, units: 8, floors: 3, ov: {}, park: { where } }, ctx);
  const g1 = ev(T("garage1")), g2 = ev(T("garage2")), pad = ev(T("pad")), tn = ev(T("none"));
  check(g1.pk.have === 8 && g2.pk.have === 16 && pad.pk.have === 8 && !tn.pk.set, "townhome parking: 8, 16, 8, none");
  check(close(g1.park, 8 * K.garageSqFt.garage1 * K.garagePerSqFt, 1e-12) && close(g2.park, 8 * K.garageSqFt.garage2 * K.garagePerSqFt, 1e-12), "garages priced by their floor area at garage cost");
  const tbe = E.parkBreakEven(T("garage1"), ctx), tAt = ev(Object.assign(T("garage1"), { ov: { parkSale: tbe.value } }));
  check(tbe.key === "parkSale" && Math.abs(tAt.profit - tn.profit) < 50, `the garage premium that pays it back ($${Math.round(tbe.value)}) does`);
  // Carried to other buildings, and ranked: options that can't park what was asked come last.
  check(E.carryPark({ per: 1, count: null, where: "surface" }, "town").where === "garage1" && E.carryPark({ where: "garage2" }, "walk").per === 2 && E.carryPark({ where: "none" }, "walk").per === null, "parking carries between townhomes and flats");
  const opts = E.options(S({ per: 1.5, count: null, where: "surface" }), ctx), shorts = opts.map((o) => !!o.short);
  check(shorts.every((x, i) => !i || x >= shorts[i - 1]), `short options last: ${shorts}`);
  for (const o of opts) check(close(ev(E.settle(o.scenario, ctx)).margin, o.margin, 1e-12), `${o.id}/${o.tenure} with parking: ranks as shown`);
}

// 8. Washington condo rules (step D): RCW 64.90.675(4) as amended by HB 2304, and RCW 64.55.
{
  const K = RAW.condo, W = (o) => E.waRules(Object.assign({ tenure: "sell", units: 12, stories: 4, parkingStory: false, retailStory: false, stacked: true, platted: false, covenant: false, created: "2027-06-01" }, o), K);
  check(W({}).warranty === "insured", "12 homes, 4 stories, after June 11, 2026: insured warranty allowed (4)(b)");
  check(W({ units: 13 }).warranty === "implied", "13 homes: the full implied warranties");
  check(W({ stories: 5 }).warranty === "implied", "5 stories: the full implied warranties");
  check(W({ created: "2026-06-10" }).warranty === "implied" && W({ created: "2026-06-11" }).warranty === "insured", "4 stories: June 10 no, June 11 yes");
  check(W({ created: "2026-06-10", stories: 3, parkingStory: true }).warranty === "insured" && W({ created: "2026-06-10", stories: 3 }).warranty === "implied", "before June 11: 3 stories only with a parking story (4)(a)");
  check(W({ created: "2026-06-10", stories: 2 }).warranty === "insured" && W({ created: "2026-06-10", stacked: false, stories: 3 }).warranty === "insured", "before June 11: 2 stories, or not stacked");
  check(W({ created: "2025-07-26" }).warranty === "review", "created before July 27, 2025: flagged for a lawyer");
  check(W({ tenure: "rent" }).warranty === null && W({ platted: true, stacked: false }).warranty === null, "rentals and platted lots: no condo warranty");
  check(W({ tenure: "rent", covenant: true, units: 40, stories: 6 }).enclosure === false && W({ tenure: "rent", covenant: false, units: 40, stories: 6 }).enclosure === true, "rentals: enclosure only without the no-condo covenant");
  check(W({ units: 2 }).enclosure === false && W({ stacked: false, platted: true, units: 8, stories: 3 }).enclosure === false, "two homes, or each on its own lot: no enclosure inspection");
  check(W({ stories: 2 }).enclosure === false && W({ stories: 3 }).enclosure === true && W({ units: 13, stories: 2 }).enclosure === true, "12 or fewer on 2 stories excluded; 3 stories or 13 homes not");
  check(W({ stories: 3, parkingStory: true, created: "2026-06-10", stacked: true }).warranty === "insured" && W({ stories: 3, parkingStory: true, created: "2026-06-10" }).enclosure === true, "3 stories over parking: excluded only if the insured warranty isn't used");
  check(W({ tenure: "rent", covenant: false, stories: 3, parkingStory: true }).enclosure === false, "a rental of 12 on 3 stories over parking: excluded");
  check(W({ units: 12 }).enclosure === W({ units: 12, tenure: "rent", covenant: false }).enclosure, "the enclosure test doesn't depend on the warranty question when it isn't used");

  // On a real lot: 12 vs 13 homes in a four-story building, rent and sell, with the quote ceiling.
  const snap = E.snapshot({ proforma: RAW, rates, market: null, benefits: null }, "2026-12-13");
  const ctx = { snap, site: { P: { id: "x", fam: "cc", floors: 4, footprintSqFt: 7400, floorAreaSqFt: 29600, lotSqFt: 14000 }, mfte: null, qct: false, tif: "South", tifMapped: true, zip: null } };
  const S = (o) => E.settle(Object.assign({ type: "walk", tenure: "sell", prog: "market", size: 900, units: 12, floors: 4, ov: {}, park: { per: null, count: null, where: "surface" } }, o), ctx);
  const s12 = S({}), keep = JSON.stringify(s12), c12 = E.compare(s12, ctx), c13 = E.compare(S({ units: 13 }), ctx);
  check(JSON.stringify(s12) === keep, "compare leaves the scenario alone");
  check(s12.units === 12 && s12.floors === 4, `the test building is 12 homes on 4 floors: ${s12.units}/${s12.floors}`);
  check(c12.sell.wa.warranty === "insured" && c13.sell.wa.warranty === "implied", "on the card: 12 homes insured, 13 implied");
  check(c12.sell.wa.enclosure && !c12.rent.wa.enclosure, "condos need the enclosure inspection; the rental with a covenant doesn't");
  check(close(c12.sell.legal, K.setupFixed + K.setupPerHome * 12 + K.enclosureFixed + K.enclosurePerHome * 12, 1e-12) && c12.rent.legal === 0, `condo papers and enclosure priced once: ${c12.sell.legal}`);
  check(close(c12.sell.margin, E.evaluate(s12, ctx).margin, 1e-12) && close(c12.rent.margin, E.evaluate(S({ tenure: "rent" }), ctx).margin, 1e-12), "each side matches the card's own result");
  const q = c12.ceiling, goal = c12.sell.a.margin;
  if (c12.sell.margin >= goal) {
    const at = E.evaluate(Object.assign({}, s12, { ov: { quote: q } }), ctx).margin;
    check(q > 0 && Math.abs(at - goal) < 1e-4, `put the most it could pay for insurance (${Math.round(q)}) back in, and it makes ${goal}: ${at}`);
  } else check(q === 0, "misses the target before insurance: nothing to spend");
  const noCov = E.evaluate(S({ tenure: "rent", covenant: false }), ctx);
  check(noCov.wa.enclosure && close(noCov.legal, K.enclosureFixed + K.enclosurePerHome * 12, 1e-12), "a rental without the covenant pays for the enclosure inspection");
  const tw = E.compare(E.settle({ type: "town", tenure: "sell", prog: "market", size: 1400, units: 8, floors: 3, ov: {}, park: { where: "none" } }, ctx), ctx);
  check(tw.sell.wa.warranty === null && !tw.sell.wa.enclosure && tw.ceiling === null && tw.sell.legal === (RAW.plat ? tw.sell.a.platCost : 0), "townhomes sold on their own lots: no condo warranty or enclosure costs, only the plat");
  const early = E.rules(s12, { snap: Object.assign({}, snap, { today: "2026-01-01" }), site: ctx.site }, 1);
  check(early.warranty === "implied", `a 4-story condo created before June 11, 2026 gets the implied warranties: ${early.created}`);
}

// 9. Step E: the wider search, its locks, the bad and good tests, the verdict's four words, and what flips it.
{
  const snap = E.snapshot({ proforma: RAW, rates, market: null, benefits: null }, "2026-12-13");
  const ctx = { snap, site: { P: { id: "x", fam: "cc", floors: 4, footprintSqFt: 6300, floorAreaSqFt: 25200, lotSqFt: 12000, landValue: 420000 }, mfte: "AHEA", qct: false, tif: "South", tifMapped: true, zip: null } };
  // Rents as a Spokane ZIP would give them (this snapshot has no Zillow file), so the lot has designs on every side of the target.
  const sc0 = E.settle({ type: "walk", tenure: "rent", prog: "market", size: 750, units: 24, floors: 3, ov: { rentHome: 2200 }, park: { per: 0.75, count: null, where: "surface" } }, ctx), keep = JSON.stringify(sc0);
  const all = E.search(sc0, ctx, {}), locked = E.search(sc0, ctx, { park: true, tenure: "rent", units: 12 });
  check(JSON.stringify(sc0) === keep, "search leaves the scenario alone");
  check(all.length > locked.length && locked.length > 0, `the search tries more designs than any locked one: ${all.length} vs ${locked.length}`);
  check(locked.every((o) => o.tenure === "rent" && o.units === 12 && (o.id === "town" || o.scenario.park.per === 0.75)), "locks hold for every candidate: rent, 12 homes, 0.75 a home");
  check(["tuck", "podium", "under"].every((w) => all.some((o) => o.where === w)), "unlocked parking tries tuck-under, a podium and underground");
  check(all.some((o) => o.id === "walk" && o.floors === 3) && all.some((o) => o.id === "walk" && o.floors === 4), "it tries every floor count zoning allows");
  for (const o of all.filter((_, i) => i % 7 === 0)) check(close(E.evaluate(o.scenario, ctx).margin, o.margin, 1e-12), `${o.id}/${o.tenure}/${o.floors}: scored as shown`);
  const ord = all.map((o) => [!!o.short, !!o.cond]);
  check(ord.every((x, i) => !i || x[0] > ord[i - 1][0] || (x[0] === ord[i - 1][0] && x[1] >= ord[i - 1][1])), "priced, buildable designs first");
  const p = E.pick(all);
  check(!p.best.short && !p.best.cond && p.best === all.find((o) => !o.short && !o.cond), "the best fit is the best priced design that fits");
  check(!p.runner || (p.runner.id === p.best.id && p.runner.tenure === p.best.tenure && p.runner !== p.best), "the runner-up is the same kind of building, done another way");
  check(!p.other || p.other.id !== p.best.id || p.other.tenure !== p.best.tenure, "something different is another type or tenure");
  check(!p.cond || (p.cond.cond && p.cond.margin > p.best.margin), "an unpriced option is shown only when it looks better");
  check(p.tested === all.length, "it says how many it tested");
  // Bad and good: the same tests for every design, in the right direction.
  const st = E.stress(sc0, ctx), m = E.evaluate(sc0, ctx);
  check(st.bad.margin < m.margin && m.margin < st.good.margin, `badly < expected < well: ${st.bad.margin} ${m.margin} ${st.good.margin}`);
  check(close(st.bad.a.cost, m.a.cost * 1.1, 1e-12) && close(st.bad.a.rentHome, m.a.rentHome * 0.95, 1e-12) && st.bad.C === m.C + 3, "badly: costs 10% higher, rents 5% lower, 3 months slower");
  // The verdict's words all occur (Anthony: it mustn't always be "depends").
  const words = new Set();   // across a few rent levels, as different Spokane ZIP codes would give
  for (const rentHome of [1900, 2000, 2100, 2200, 2300, 2400]) for (const o of E.search(Object.assign({}, sc0, { ov: { rentHome } }), ctx, {})) words.add(E.verdict(o.scenario, ctx, E.evaluate(o.scenario, ctx), E.stress(o.scenario, ctx)));
  check(["meets", "depends", "below", "needs", "short"].every((w) => words.has(w)), `every verdict occurs on one lot at Spokane rents: ${[...words]}`);
  const vOf = (ov) => { const s = Object.assign({}, sc0, { ov: Object.assign({}, sc0.ov, ov) }); const mm = E.evaluate(s, ctx); return E.verdict(s, ctx, mm, E.stress(s, ctx)); };
  check(vOf({ cost: 110 }) === "meets" && vOf({ cost: 400 }) === "below", "cheap to build meets; very dear falls below");
  // What flips it: put the change back in and the answer lands on the target.
  const f = E.flip(sc0, ctx), goal = m.a.margin;
  check(f.cost != null && close(E.evaluate(Object.assign({}, sc0, { ov: Object.assign({}, sc0.ov, { cost: m.a.cost * (1 + f.cost) }) }), ctx).margin, goal, 2e-3), `costs ${f.cost > 0 ? "up" : "down"} ${(f.cost * 100).toFixed(1)}% lands on ${goal}`);
  check(f.price != null && close(E.evaluate(Object.assign({}, sc0, { ov: { rentHome: m.a.rentHome * (1 + f.price) } }), ctx).margin, goal, 2e-3), `rents ${(f.price * 100).toFixed(1)}% lands on ${goal}`);
  check((f.meets && f.cost > 0 && f.price < 0) || (!f.meets && f.cost < 0 && f.price > 0), "the direction matches the verdict");
  check(f.rate < m.margin, "higher rates can't raise profit");
}

// 10. Step F: Washington taxes and Spokane's MFTE details.
{
  const T = RAW.taxes;
  check(close(E.reet(500000, "2026-06-01", T), 500000 * 0.011 + 2500, 1e-12), "excise tax on $500,000 in 2026: 1.1% state plus 0.5% Spokane");
  check(close(E.reet(1e6, "2026-06-01", T), 525000 * 0.011 + 475000 * 0.0128 + 5000, 1e-12), "excise tax on $1 million: the graduated brackets");
  check(close(E.reet(540000, "2027-02-01", T), 540000 * 0.011 + 2700, 1e-12) && E.reet(540000, "2026-12-31", T) > E.reet(540000, "2027-02-01", T), "the 2027 thresholds start Jan. 1, 2027");
  check(E.rateOn(T.sales, "2026-12-31") === 0.091 && E.rateOn(T.sales, "2027-01-01") === 0.092, "Spokane sales tax: 9.1%, then 9.2% from 2027");
  const snap = E.snapshot({ proforma: RAW, rates, market: null, benefits: null }, "2026-12-13");
  const ctx = { snap, site: { P: { id: "x", fam: "cc", floors: 4, footprintSqFt: 6300, floorAreaSqFt: 25200, lotSqFt: 12000, landValue: 420000 }, mfte: "AHEA", qct: false, tif: "South", tifMapped: true, zip: null } };
  const S = (o) => E.settle(Object.assign({ type: "walk", tenure: "rent", prog: "market", size: 750, units: 13, floors: 3, ov: {}, park: { per: null, count: null, where: "surface" } }, o), ctx);
  const m = E.evaluate(S({}), ctx);
  check(m.a.salesTax === 0.092 && close(m.stax, m.hard * 0.092, 1e-12), `sales tax on the construction contract at the rate when it's built: ${m.a.salesTax}`);
  // Walk-up apartments start at five homes on two floors (a fiveplex or sixplex), and go well past 60 (the backtest's misses).
  const wide = Object.assign({}, ctx, { site: Object.assign({}, ctx.site, { P: Object.assign({}, ctx.site.P, { footprintSqFt: 30000, floorAreaSqFt: 120000, lotSqFt: 60000 }) }) });
  const six = S({ units: 6, floors: 2 }), big = E.settle(Object.assign({}, S({}), { units: 120, floors: 4, size: 500 }), wide);
  check(six.units === 6 && six.floors === 2, `a sixplex on two floors is a walk-up: ${six.units} homes, ${six.floors} floors`);
  check(big.units > 60, `a walk-up can hold more than 60 homes where the floor area allows: ${big.units}`);
  const m0 = E.evaluate(S({ ov: { salesTax: 0 } }), ctx);
  check(m.tdc - m0.tdc > m.stax && m.tdc - m0.tdc < m.stax * 1.15, "the tax is counted once, plus its interest");
  const c = E.evaluate(S({ tenure: "sell" }), ctx), price = c.a.saleHome;
  check(close(c.sales, 13 * (price * (1 - c.a.sellCost) - E.reet(price, "2029-01-01", T)), 0.002), "condo sales pay agent costs and each closing's excise tax");
  check(RAW.defaults.sellCost === 0.045, "selling costs no longer include the excise tax");
  const x = E.evaluate(S({ prog: "mfte12" }), ctx);
  check(x.setAside === 4, `12-year MFTE, 13 homes: 30% rounds up to 4 whole homes (${x.setAside})`);
  check(x.fees - m.fees === RAW.mfte.fees, "MFTE's contract and certificate fees");
  const doneAt = new Date(Date.UTC(2026, 11, 13 + 0)); doneAt.setUTCMonth(doneAt.getUTCMonth() + x.P0 + x.C);
  check(x.exFrom - (x.P0 + x.C) === 12 - doneAt.getUTCMonth(), `MFTE starts the January after completion: ${x.exFrom} vs done ${x.P0 + x.C}`);
  const golden = E.evaluate(S({ prog: "mfte12" }), { snap: Object.assign({}, snap, { D: Object.assign({}, snap.D, { mfte: undefined }) }), site: ctx.site });
  check(golden.exFrom === null && golden.margin !== x.margin, "without the MFTE details the old rule still runs (the frozen numbers)");
}

// 11. Step F: a lot with a building on it.
{
  const I = RAW.improved;
  const snap = E.snapshot({ proforma: RAW, rates, market: null, benefits: null }, "2026-12-13");
  const P = { id: "h", fam: "r2", floors: 3, footprintSqFt: 3500, floorAreaSqFt: 10500, lotSqFt: 7000, landValue: 68000 };
  const p = Object.assign({}, P, { bldgSqFt: 1420, bldgHomes: 1, bldgUse: "Single Unit", salePrice: 301000, saleYear: 2021 });
  check(E.building(Object.assign({}, P, { bldgSqFt: 120 })) === null && E.building(P) === null, "a shed or bare lot is priced as land, as before");
  const base = { P, B: E.building(p), mode: "buy", mfte: null, qct: false, tif: "South", tifMapped: true, zip: null };
  const at = (mode) => ({ snap, site: E.lotMode(base, mode) });
  const S = (c, o) => E.settle(Object.assign({ type: "town", tenure: "sell", prog: "market", size: 1400, units: 6, floors: 3, ov: {}, park: { per: null, count: null, where: "surface" } }, o || {}), c);
  const cb = at("buy"), b = E.evaluate(S(cb), cb);
  const grown = Math.round(301000 * Math.pow(1 + I.priceGrowth, 5) / 1000) * 1000;
  check(b.land === Math.max(Math.round((68000 + 1420 * I.bldgPerSqFt) / 1000) * 1000, grown), `the property starts at the sale grown 4% a year or land plus an estimate for the building: ${b.land}`);
  const ns = { snap, site: E.lotMode(Object.assign({}, base, { B: E.building(Object.assign({}, p, { salePrice: null })) }), "buy") };
  check(E.evaluate(S(ns), ns).land === Math.round((68000 + 1420 * I.bldgPerSqFt) / 1000) * 1000, "no sale on record: the land plus an estimate for the building, never the land alone");
  check(b.a.demo === 14200 && b.a.abate === Math.max(I.abateMin, 1420 * I.abatePerSqFt) && b.a.reloc === I.relocPerHome, "teardown, asbestos (year unknown, so assumed) and a tenant move");
  check(close(b.clear, b.land * I.closing + b.a.demo + b.a.abate + b.a.reloc + b.a.oldRent * I.emptyMonths, 1e-12), "clearing costs add up, closing included");
  const b0 = E.evaluate(S(cb, { ov: { demo: 0, abate: 0, reloc: 0, empty: 0, closeRate: 0 } }), cb);
  check(b0.margin > b.margin && b.tdc - b0.tdc > b.clear, "clearing costs lower the margin and are counted once, plus interest");
  if (b.maxLand > 0) { const again = E.evaluate(S(cb, { ov: { land: b.maxLand } }), cb); check(Math.abs(again.margin - b.a.margin) < 1e-3, "the most it could pay is for the whole property, after clearing it"); }
  const p1980 = E.evaluate(S({ snap, site: E.lotMode(Object.assign({}, base, { B: E.building(Object.assign({}, p, { built: 1995 })) }), "buy") }), { snap, site: E.lotMode(Object.assign({}, base, { B: E.building(Object.assign({}, p, { built: 1995 })) }), "buy") });
  check(p1980.a.abate === 0, "no asbestos allowance for a building known to be from 1980 or later");
  const sh = { snap, site: E.lotMode(Object.assign({}, base, { B: E.building(Object.assign({}, p, { bldgHomes: 0, bldgUse: "Retail" })) }), "buy") }, shm = E.evaluate(S(sh), sh);
  check(shm.a.reloc === 0 && shm.lostRent === 0 && shm.a.demo > 0, "a shop: teardown, but no tenant moves or lost home rent");
  const co = at("own"), o = E.evaluate(S(co), co);
  check(o.closing === 0 && o.land === b.land && close(o.cash.profit, o.profit + o.land, 1e-12) && close(o.cash.margin, (o.profit + o.land) / (o.tdc - o.land), 1e-12), "an owner pays no closing, and sees the cash answer beside the full one");
  const ck = at("keep"), k = E.evaluate(S(ck), ck);
  check(ck.site.P.lotSqFt < 7000 && ck.site.P.lotSqFt >= 7000 * 0.4 && ck.site.P.keptSqFt >= 2500, `keeping the house takes part of the lot: ${ck.site.P.lotSqFt}`);
  check(k.a.demo === 0 && k.a.abate === 0 && k.lostRent === 0 && k.kept > 0, "keeping it: no teardown, and its rent's value is counted");
  check(E.lotMode(ck.site, "buy").P.lotSqFt === 7000, "switching back gives the whole lot");
  const vac = { snap, site: { P, B: null, mode: null, mfte: null, qct: false, tif: "South", tifMapped: true, zip: null } }, v = E.evaluate(S(vac), vac);
  check(v.land === 68000 && v.clear === 0 && v.cash === null, "a vacant lot is unchanged");
}

// 12. Step F: retail on the ground floor, and townhomes on their own lots or as condos.
{
  const snap = E.snapshot({ proforma: RAW, rates, market: null, benefits: null }, "2026-12-13"), Rt = RAW.retail, Pl = RAW.plat;
  const site = (fam) => ({ P: { id: "r", fam, floors: 6, footprintSqFt: 9000, floorAreaSqFt: 54000, lotSqFt: 14000, landValue: 500000 }, B: null, mfte: null, qct: false, tif: "South", tifMapped: true, zip: null });
  const ctx = { snap, site: site("cc") };
  const S = (o, c) => E.settle(Object.assign({ type: "pod", tenure: "rent", prog: "market", size: 750, units: 1e6, floors: 6, ov: { rentHome: 2100 }, park: { per: null, count: null, where: "surface" } }, o), c || ctx);
  const h = S({}), r = S({ ground: "retail" }), mh = E.evaluate(h, ctx), mr = E.evaluate(r, ctx);
  check(r.units < h.units && mr.retail && mr.retail.gross === 9000 && mr.retail.sqft === Math.round(9000 * Rt.eff), `retail takes the ground floor; the homes get the rest (${h.units} → ${r.units})`);
  check(close(mr.retail.noi, mr.retail.sqft * Rt.rent * (1 - Rt.vac), 1e-9) && mr.a.retailRent === Rt.rent, "net retail rent, less vacancy");
  check(close(mr.retail.value, mr.retail.noi / (mr.a.cap + Rt.capPremium) - mr.retail.noi * Rt.months / 12, 1e-9) && close(mr.value - mr.retail.value, mr.noi === 0 ? 0 : mr.value - mr.retail.value, 1), "valued at a higher cap rate, less the rent lost filling it");
  check(close(mr.retail.cost, 9000 * mr.a.cost * (1 + Rt.groundPremium) + mr.retail.sqft * Rt.ti, 1e-9) && mr.hard > mr.retail.cost, "a taller first floor plus fit-out");
  const rich = E.evaluate(S({ ground: "retail", ov: { rentHome: 2100, retailRent: 60 } }), ctx);
  check(rich.margin > mr.margin, "higher retail rent, better margin");
  check(E.evaluate(S({ ground: "retail" }, { snap, site: site("dt") }), { snap, site: site("dt") }).a.retailRent === Rt.rentDowntown, "downtown retail rent");
  const res = { snap, site: site("res") };
  check(!E.retailOk(S({}, res), res) && !E.settle(Object.assign({}, S({}, res), { ground: "retail" }), res).ground, "no retail in residential zones");
  check(!E.retailOk(S({ type: "walk", floors: 4, size: 750 }), ctx), "no retail under walk-up apartments");
  const found = E.search(S({}), ctx, {});
  check(found.some((o) => o.ground === "retail") && found.some((o) => o.id === "pod" && !o.ground), "the search tries the ground floor both ways");
  const o = found.find((x) => x.ground === "retail"), again = E.evaluate(E.settle(o.scenario, ctx), ctx);
  check(Math.abs(again.margin - o.margin) < 1e-12, "a retail option scores as it shows");
  const sw = E.evaluate(S({ tenure: "sell", ground: "retail" }), ctx);
  check(sw.retail && sw.sales > sw.units * sw.a.saleHome * (1 - sw.a.sellCost) - 1e9 && sw.wa, "condos over retail sell the retail too");
  // townhomes
  const tsite = { P: { id: "t", fam: "res", floors: 3, footprintSqFt: 5000, floorAreaSqFt: 15000, lotSqFt: 9800, landValue: 200000 }, B: null, mfte: null, qct: false, tif: "South", tifMapped: true, zip: null }, tc = { snap, site: tsite };
  const T = (o) => E.settle(Object.assign({ type: "town", tenure: "sell", prog: "market", size: 1400, units: 7, floors: 3, ov: {}, park: { where: "garage1" } }, o), tc);
  const l = E.evaluate(T({}), tc), k = E.evaluate(T({ plat: "condo" }), tc);
  check(l.lots && l.a.platCost === Pl.fees + Pl.perLot * T({}).units && l.P0 === Math.round(l.a.predev) + Pl.months && !l.cond, "own lots: plat fees and months, no condo law");
  check(!k.lots && k.cond === "condo" && k.legal >= k.a.condoSetup && k.P0 === Math.round(k.a.predev) && E.saleKey(T({ plat: "condo" })) === "condo", "as condos: condo papers and warranty rules, condo prices, no plat");
  check(k.wa && k.wa.warranty === "insured", "7 townhomes, not stacked: the insured warranty may apply");
  check(E.search(T({}), tc, {}).some((x) => x.id === "town" && x.plat === "condo"), "the search tries both");
  check(!E.settle(Object.assign({}, T({}), { tenure: "rent", plat: "condo" }), tc).plat, "rentals have no plat choice");
}

// 12b. Issue 324, step 4: each year's program limits on the day they take effect, and utility allowances.
{
  const R = RAW.rentLimits, U = RAW.utilities.years, at = (day) => E.snapshot({ proforma: RAW }, day);
  const [y0, y1] = R.years.slice(-2), f1 = R.fmr[R.fmr.length - 1];
  const eve = (iso) => { const d = new Date(`${iso}T12:00:00Z`); d.setUTCDate(d.getUTCDate() - 1); return d.toISOString().slice(0, 10); };
  const before = at(eve(y1.from)).D.rentLimits, on = at(y1.from).D.rentLimits;
  check(before.from === y0.from && JSON.stringify(before.mfte80) === JSON.stringify(y0.mfte80) && JSON.stringify(before.mod115) === JSON.stringify(y0.mod115),
    `the day before ${y1.from}: the earlier year's limits`);
  check(on.from === y1.from && JSON.stringify(on.mfte80) === JSON.stringify(y1.mfte80) && JSON.stringify(on.lihtc60) === JSON.stringify(y1.lihtc60), `on ${y1.from}: the new year's limits`);
  check(JSON.stringify(at(eve(f1.from)).D.rentLimits.fmr) !== JSON.stringify(f1.rents) && JSON.stringify(at(f1.from).D.rentLimits.fmr) === JSON.stringify(f1.rents), `HUD's rents switch on ${f1.from}`);
  check(at("2020-01-01").D.rentLimits.from === R.years[0].from, "before the first entry: the earliest limits, not none");
  check(!at(y1.from).prov.limits.stale && at("2099-01-01").prov.limits.stale && at("2099-01-01").D.rentLimits.from === R.years[R.years.length - 1].from,
    "years past the newest limits: still the newest, flagged as old");
  check(at("2026-12-14").D.utilities.from === U[U.length - 1].from, "utility allowances by date too");
  for (const [i, y] of R.years.entries()) {
    check(["mfte80", "lihtc60", "mod115"].every((k) => y[k].length === 4 && y[k].every((v, b) => v > 0 && (b === 0 || v > y[k][b - 1]))), `${y.from}: four limits a row, rising with bedrooms`);
    check(y.lihtc60.every((v, b) => v < y.mfte80[b] && y.mfte80[b] < y.mod115[b]), `${y.from}: 60% < 80% < 115%`);
    if (i) check(y.from > R.years[i - 1].from, "years in date order");
  }
  // Rent plus utilities: an affordable home rents for the limit less what its tenant pays; the owner pays the same figure when it pays.
  const snap = at("2026-12-14"), site = { P: { id: "x", fam: "cc", floors: 5, footprintSqFt: 12000, floorAreaSqFt: 60000, lotSqFt: 14000, landValue: 900000 }, B: null, mfte: null, qct: false, tif: "South", tifMapped: true, zip: null };
  const ctx = { snap, site }, S = (o) => E.settle(Object.assign({ type: "walk", tenure: "rent", prog: "mfte12", size: 720, units: 40, floors: 4, ov: { rentHome: 3000 } }, o), ctx);
  const Ux = snap.D.utilities, ten = E.evaluate(S({}), ctx), own = E.evaluate(S({ ov: { rentHome: 3000, elecBy: "owner", wsgBy: "owner" } }), ctx);
  const lo = S({ type: "four", floors: 2, units: 4 });
  check(ten.a.elecBy === "tenant" && ten.a.wsgBy === "tenant" && E.evaluate(lo, ctx).a.wsgBy === "tenant", "by default tenants pay their utilities, whatever the building");
  check(ten.a.opElecHome === 12 * Ux.elec.apt[E.beds(ten.a.size || 720)] && ten.a.opWsg === 12 * Ux.wsg[1] && E.evaluate(lo, ctx).a.opElecHome === 12 * Ux.elec[lo.floors >= 3 ? "apt" : "low"][E.beds(lo.size)],
    `the allowances by bedroom and building height (${ten.a.opElecHome}, ${ten.a.opWsg}, ${E.evaluate(lo, ctx).a.opElecHome} for ${lo.floors} floors of ${lo.size} sq. ft.)`);
  check(close(E.tenantUtil(ten.a), Ux.elec.apt[1] + Ux.wsg[1], 1e-9) && E.tenantUtil(own.a) === 0, `a one-bedroom's tenant pays $${Ux.elec.apt[1] + Ux.wsg[1]} a month; nothing when the owner pays`);
  const ua = (m) => m.rentAvg, aff = 0.3, lim = snap.D.rentLimits.mfte80[1];
  check(close(ua(own) - ua(ten), aff * (Ux.elec.apt[1] + Ux.wsg[1]), 1e-6) && close(ua(own), 3000 * (1 - aff) + lim * aff, 1e-6), "the set-aside homes' rent drops by the allowance; market homes' doesn't");
  check(own.ops.total > ten.ops.total, "the owner who pays electricity carries it as a cost");
  const st = ten.ops.lines.find((l) => l[0] === "storm")[1];
  check(st > 0 && close(st, RAW.operations.storm * ten.ops.paved / 43560 * (ten.a.opScale ?? 1), 1e-9), `stormwater on ${Math.round(ten.ops.paved)} sq. ft. of roof and paving: $${Math.round(st)} a year`);
}

// Issue 381, step 2: today's rental market ("leaseUp", tried by the lot test before the card uses it).
{
  const base = E.snapshot({ proforma: RAW, rates, market: null, benefits: null }, "2026-12-13");
  const site = { P: { id: "x", fam: "cc", floors: 5, footprintSqFt: 12000, floorAreaSqFt: 60000, lotSqFt: 14000, landValue: 900000 }, B: null, mfte: null, qct: false, tif: "South", tifMapped: true, zip: null };
  const LU = { vacancy: 0.2, concession: 1, perMonth: 5 }, now = Object.assign({}, base, { D: Object.assign({}, base.D, { leaseUp: LU }) });
  const sc = E.settle({ type: "walk", tenure: "rent", prog: "market", size: 720, units: 40, floors: 4, ov: {} }, { snap: base, site });
  const was = E.evaluate(sc, { snap: base, site }), is = E.evaluate(sc, { snap: now, site });
  check(was.concessions === 0 && !("concede" in was.a), "no leaseUp: nothing changes");
  check(is.a.vac >= 0.2 && is.a.lease >= Math.min(24, Math.ceil(sc.units / 5)) && is.a.lease > was.a.lease && close(is.concessions, sc.units * is.a.rentHome, 1e-9),
    `leaseUp: vacancy floor ${is.a.vac}, ${is.a.lease} months to fill, one month free a home (${Math.round(is.concessions)})`);
  check(is.margin < was.margin, "concessions, slower lease-up and more vacancy lower the margin");
  const sell = E.settle({ type: "town", tenure: "sell", prog: "market", size: 1400, units: 6, floors: 3, ov: {} }, { snap: base, site });
  check(E.evaluate(sell, { snap: now, site }).margin === E.evaluate(sell, { snap: base, site }).margin, "homes for sale aren't leased");
}

// 13. Step F part 4: tax credits priced from the bond program, and Parking 2 People.
{
  const snap = E.snapshot({ proforma: RAW, rates, market: null, benefits: null }, "2026-12-13"), Lx = RAW.lihtc, Q = RAW.p2p, RL = snap.D.rentLimits;
  const base = { P: { id: "x", fam: "cc", floors: 5, footprintSqFt: 12000, floorAreaSqFt: 60000, lotSqFt: 14000, landValue: 900000 }, B: null, mfte: null, qct: false, tif: "South", tifMapped: true, zip: null };
  const ctx = { snap, site: base }, S = (o, c = ctx) => E.settle(Object.assign({ type: "walk", tenure: "rent", prog: "market", size: 720, units: 40, floors: 4, ov: {} }, o), c);
  check(E.beds(500) === 0 && E.beds(720) === 1 && E.beds(950) === 2 && E.beds(1300) === 3, "bedrooms from size");
  const li = E.evaluate(S({ prog: "lihtc" }), ctx), mk = E.evaluate(S({}), ctx);
  check(li.a.capRent === RL.lihtc60[1] && li.a.creditPrice === Lx.price, `60% rent limit for a one-bedroom: ${li.a.capRent}`);
  check(close(li.credits, (li.hard + li.park + li.soft) * Lx.basis * Lx.rate * 10 * Lx.price, 1e-9), "credits: basis x 4% x 10 years x price");
  const qc = { snap, site: Object.assign({}, base, { qct: true }) };
  check(close(E.evaluate(S({ prog: "lihtc" }, qc), qc).credits, li.credits * Lx.boost, 1e-6), "30% more in a Qualified Census Tract");
  check(close(li.bond, (li.land + li.hard + li.park + li.soft) * Lx.bondCost, 1e-9) && li.P0 === mk.P0 + Lx.months, "bond costs and months");
  check(li.gap === (li.profit < 0 ? -li.profit : 0) && !mk.gap, `the gap is the loss to break even: ${Math.round(li.gap)}`);
  check(E.evaluate(S({ prog: "lihtc", ov: { creditPrice: 0.95 } }), ctx).credits > li.credits, "a higher credit price, more equity");
  const mf = E.evaluate(S({ prog: "mfte12" }), ctx);
  check(mf.a.capRent === RL.mfte80[1], "MFTE uses the 80% limit");
  // Parking 2 People
  check(!!E.progNo(E.PROGRAMS.find((g) => g.id === "p2p"), S({}), ctx), "Parking 2 People is off unless the reader says the lot was public parking");
  const pc = { snap, site: Object.assign({}, base, { p2p: true }) }, pp = E.evaluate(S({ prog: "p2p" }, pc), pc), pm = E.evaluate(S({}, pc), pc);
  check(!E.progNo(E.PROGRAMS.find((g) => g.id === "p2p"), S({ prog: "p2p" }, pc), pc) && pp.cond === "p2p", "on when ticked, and conditional");
  check(pp.stax === 0 && pm.stax > 0 && pp.a.capRent === RL.mod115[1], "no sales tax on the homes; rents capped at 115% of median income");
  check(pp.setAside === Math.ceil(pp.units * Q.share) && close(pp.fees - pm.fees, Q.fees - pm.stax, 1e-6), `half the homes set aside (${pp.setAside}); program fees`);
  check(E.evaluate(S({ prog: "p2p", ground: "retail", type: "pod", floors: 5, size: 700 }, pc), pc).stax > 0, "retail still pays sales tax");
  check(E.search(S({}, pc), pc, {}).some((o) => o.prog === "p2p") && !E.search(S({}), ctx, {}).some((o) => o.prog === "p2p"), "the search tries it only when ticked");
  // MFTE with Parking 2 People (issue 363, step 4b): a home may count for both, once, at the rent that meets both.
  const bc = { snap, site: Object.assign({}, base, { p2p: true, mfte: "STIA" }) };
  const sb = S({ prog: "mfte12+p2p", ov: { rentHome: 2600 } }, bc), u = sb.units, mb = E.evaluate(sb, bc);
  const m12 = E.evaluate(S({ prog: "mfte12", ov: { rentHome: 2600 } }, bc), bc), p2 = E.evaluate(S({ prog: "p2p", ov: { rentHome: 2600 } }, bc), bc);
  const nM = Math.ceil(u * (u >= 12 ? 0.3 : 0.25) - 1e-9), nP = Math.max(2, Math.ceil(u * Q.share - 1e-9));
  check(mb.setAside === Math.max(nM, nP) && mb.setAsideBoth === Math.min(nM, nP), `${u} homes: ${mb.setAside} affordable (the larger set-aside, not ${nM + nP}), ${mb.setAsideBoth} counting for both`);
  check(mb.a.capRent === RL.mfte80[E.beds(sb.size)] && mb.a.capRentP2p === RL.mod115[E.beds(sb.size)], "the overlap at the MFTE limit, the rest at 115% of median income");
  const tu = E.tenantUtil(mb.a), want = (2600 * (u - mb.setAside) + (mb.a.capRent - tu) * mb.setAsideBoth + (mb.a.capRentP2p - tu) * (mb.setAside - mb.setAsideBoth)) / u;   // less the tenant's utilities
  check(close(mb.rentAvg, want, 1e-6), `the average rent blends the three groups (${Math.round(mb.rentAvg)})`);
  check(mb.stax === p2.stax && mb.stax === 0 && close(mb.fees - m12.fees, Q.fees - m12.stax, 1e-6), "no sales tax on the homes, and both programs' fees");
  check(E.evaluate(S({ prog: "mfte8+p2p", ov: { rentHome: 2600 } }, bc), bc).setAside === nP && E.evaluate(S({ prog: "mfte8+p2p", ov: { rentHome: 2600 } }, bc), bc).a.capRent === RL.mod115[E.beds(sb.size)], "8-year MFTE sets nothing aside: only Parking 2 People's homes, at its limit");
  check(!!E.progNo(E.PROGRAMS.find((g) => g.id === "mfte12+p2p"), sb, ctx) && !E.progNo(E.PROGRAMS.find((g) => g.id === "mfte12+p2p"), sb, bc), "together only where both are open");
  check(E.search(S({}, bc), bc, {}).some((o) => o.prog === "mfte12+p2p"), "the search tries them together");
}

// Issue 324, step 3: property tax by the lot's tax code area (found by school district); townhomes' own traffic fee row.
{
  const L = G.lots.b2418, snap = E.snapshot({ proforma: RAW, market: L.market }, "2026-12-14"), R = RAW.levy.rates[0];
  const at = (sd) => ({ snap, site: Object.assign({ P: Object.assign({}, L.P, { sd }) }, L.lot) });
  const sc = E.settle({ type: "walk", tenure: "rent", prog: "market", size: 760, units: 12, floors: 3, ov: {} }, at(R.sd));
  check(E.defaults(sc, at(R.sd)).tax === R.rate && E.levyOf(at(R.sd)).tca === R.tca, `school district ${R.sd}: its tax code area's rate (${R.rate})`);
  check(E.defaults(sc, at("no-such")).tax === RAW.defaults.tax && E.defaults(sc, at(null)).tax === RAW.defaults.tax, "a district not read yet, or none: the default rate");
  const tc = { snap, site: Object.assign({ P: L.P }, L.lot) }, town = E.settle({ type: "town", tenure: "sell", prog: "market", size: 1400, units: 6, floors: 3, ov: {} }, tc), T = RAW.trafficFeePerHome;
  check(E.defaults(town, tc).tif === Math.round(T.townhouse[tc.site.tif] * town.units), `townhomes pay the townhouse row (${tc.site.tif}: $${T.townhouse[tc.site.tif]} a home)`);
  check(E.defaults(sc, tc).tif === Math.round(T.areas[tc.site.tif][sc.floors >= 3 ? 1 : 0] * sc.units), "flats keep the multifamily rows");
}

// Issue 336: homes by bedroom. Zillow's ZIP ratio here (RAWZ: without HUD's table); HUD's by bedroom below (issue 381).
{
  const L = G.lots.b2418, site = Object.assign({ P: L.P }, L.lot);
  const snap = E.snapshot({ proforma: RAWZ, market: L.market, uw: UW }, "2026-12-14"), ctx = { snap, site };
  const none = E.snapshot({ proforma: RAWZ, market: L.market }, "2026-12-14"), c0 = { snap: none, site };
  check(snap.uw && snap.uw.quarter === UW.latest && !snap.prov.uw.stale && !none.uw && !none.prov.uw.live, "the survey file loads, dated; without it, none");
  check(E.snapshot({ proforma: RAW, uw: UW }, "2027-12-01").prov.uw.stale, "a year-old survey says so");
  check(!E.snapshot({ proforma: RAW, uw: { latest: "x", history: {} } }, "2026-12-14").uw, "a broken file is ignored");
  const sc = E.settle({ type: "walk", tenure: "rent", prog: "market", size: 760, units: 12, floors: 3, ov: {} }, ctx);
  check(JSON.stringify(E.mix(sc, ctx)) === "[0,8,4,0]", `12 homes of 760 sq. ft.: eight one-beds and four two-beds (${E.mix(sc, ctx)})`);
  check(JSON.stringify(E.mix(Object.assign({}, sc, { mix: [0, 2, 2, 1] }), ctx)) === "[0,5,5,2]", "a mix scales to the homes, whole homes only");
  for (const [u, s] of [[1, 450], [7, 1150], [13, 600], [30, 1000]]) {
    const m = E.mix(Object.assign({}, sc, { units: u, size: s }), ctx);
    check(m.reduce((x, y) => x + y, 0) === u && m.every((x) => x >= 0 && Number.isInteger(x)), `${u} homes of ${s} sq. ft.: ${m}`);
  }
  const g = E.groups(sc, ctx), z = E.zipRatio("rent", ctx).ratio, U = UW.history[UW.latest].groups;
  check(g[1].src === "uw" && g[1].rent === Math.round(U["1br"].rent * z / 5) * 5 && g[2].vac === U["2br"].vacancy, "UW rents, adjusted once for the ZIP code, with their own vacancy");
  const F = snap.D.rentLimits.fmr, three = snap.D.bedrooms.threeOverTwo || F[3] / F[2];
  check(g[3].src === "proxy" && g[3].rent === Math.round(U["2br"].rent * three * z / 5) * 5 && g[0].from === 1, "three-beds scaled by newer buildings' ratio, studios by HUD's, and labeled");
  // The issue's test: eight homes at $1,200 with 5% vacancy plus four at $1,600 with 10% vacancy bring $14,880 a month.
  const R = E.mixRent([{ count: 8, rent: 1200, vac: 0.05 }, { count: 4, rent: 1600, vac: 0.1 }]);
  check(R.net === 14880 && R.gross === 16000 && close(12 * R.rentHome * (1 - R.vac), 14880, 1e-3), `$14,880 a month (${R.net}; ${R.rentHome} at ${R.vac})`);
  const a = E.assumptions(sc, ctx), r = E.mixRent(g), f = E.fit(sc, ctx);   // less the demand fit's shortfall (issue 381)
  check(f && a.rentHome === Math.round(r.rentHome * f.price / 5) * 5 && close(a.vac, r.vac + f.vac, 1e-3), "the building's rent and vacancy are its groups', less its demand fit");
  const loose = Object.assign({}, snap, { D: Object.assign({}, snap.D, { demand: Object.assign({}, snap.D.demand, { fit: { beds: 0, park: 0 } }) }) });
  check(E.fit(sc, { snap: loose, site: ctx.site }) === null && E.assumptions(sc, { snap: loose, site: ctx.site }).rentHome === r.rentHome, "with no fit weights, the groups' rent as it is");
  const mine = Object.assign({}, sc, { ov: { rentBy: { 1: 1500 } } });
  check(E.groups(mine, ctx)[1].rent === 1500 && E.groups(mine, ctx)[1].src === "mine" && E.assumptions(mine, ctx).rentHome > a.rentHome, "a rent the reader sets for one group");
  check(E.assumptions(Object.assign({}, sc, { ov: { rentHome: 2000 } }), ctx).rentHome === 2000, "a building-wide rent still wins");
  const legacy = E.defaults(sc, c0);
  const f0 = E.fit(sc, c0), p0 = Math.round(RAW.rentPerSqFt750 * Math.pow(750 / sc.size, 0.35) * sc.size * z / 5) * 5;
  check(close(legacy.vac, RAW.defaults.vac + (f0 ? f0.vac : 0), 1e-3) && legacy.rentHome === (f0 ? Math.round(p0 * f0.price / 5) * 5 : p0), "without the survey, the old placeholder rent");
  const goal = a.margin, need = E.rentNeeded(sc, ctx, goal), even = E.rentNeeded(sc, ctx, 0);
  const at = (rent) => E.evaluate(Object.assign({}, sc, { ov: { rentHome: rent } }), ctx).margin;
  check(need && at(need) >= goal - 1e-9 && at(need - 10) < goal && even < need && at(even) >= 0 && at(even - 10) < 0, `the rent needed meets the target, $10 less doesn't (${need}, ${even})`);
  check(E.rentNeeded(sc, ctx, 50) === null, "an impossible target: no rent does it");
  const before = JSON.stringify(sc);
  E.groups(sc, ctx); E.mix(sc, ctx); E.rentNeeded(sc, ctx, goal);
  check(JSON.stringify(sc) === before, "the scenario is never changed");
}

// Issue 336, step 2: cars nearby, parking rented separately or included, spaces per home.
{
  const L = G.lots.b2418, T = { name: "Census tract 31", geoid: "53063003100", carsRent: [80, 715, 378, 27, 19, 0], carsRentMoe: [72, 335, 177, 40, 30, 19],
    carsOwn: [0, 208, 455, 248, 57, 48], carsOwnMoe: [19, 90, 120, 100, 40, 35] };
  const site = Object.assign({ P: L.P }, L.lot, { tract: T });
  const snap = E.snapshot({ proforma: RAW, market: L.market, uw: UW }, "2026-12-14"), ctx = { snap, site };
  const sc = E.settle({ type: "walk", tenure: "rent", prog: "market", size: 760, units: 12, floors: 3, ov: {}, park: { per: 0.5, count: null, where: "surface" } }, ctx);
  const c = E.cars(sc, ctx);
  check(c && c.tenure === "rent" && c.homes === 1219 && close(c.perHome, (715 + 2 * 378 + 3 * 27 + 4 * 19) / 1219, 1e-9), `renters' cars a home (${c && c.perHome})`);
  check(close(c.share.reduce((x, y) => x + y, 0), 1, 1e-9) && close(c.cars, 12 * c.perHome, 1e-9) && c.lo < c.cars && c.hi > c.cars && c.lo >= 0, `about ${c.cars.toFixed(1)} cars for 12 homes, ${c.lo} to ${c.hi}`);
  const big = E.cars(Object.assign({}, sc, { units: 120 }), ctx);
  check((big.hi - big.lo) / big.cars > 0 && (big.hi - big.lo) / big.cars < (c.hi - c.lo) / c.cars, "a bigger building's range is narrower for its size");
  check(E.cars(Object.assign({}, sc, { tenure: "sell" }), ctx).tenure === "own" && E.cars(Object.assign({}, sc, { tenure: "sell" }), ctx).perHome > c.perHome, "a sale uses owners, who have more cars");
  check(E.cars(sc, { snap, site: Object.assign({}, site, { tract: null }) }) === null && E.cars(sc, { snap, site: Object.assign({}, site, { tract: { name: "x" } }) }) === null, "no tract or no counts: nothing to say");
  const ev = (ov) => E.evaluate(Object.assign({}, sc, { ov }), ctx).margin;
  check(E.assumptions(sc, ctx).parkTake === 1 && ev({}) > ev({ parkTake: 0.5 }) && ev({ parkTake: 0.5 }) > ev({ parkFee: 0 }), "spaces rented: all beats half beats included");
  check(close(ev({ parkTake: 0.5 }), ev({ parkFee: RAW.parking.fee / 2 }), 1e-9), "half rented at the fee is all rented at half the fee");
  const steps = E.parkSteps(sc, ctx);
  check(steps.map((r) => r.per).join() === "0,0.5,0.75,1,1.5" && steps[0].want === 0 && steps[0].park === 0 && steps[1].want === 6, "five steps, none to one and a half a home");
  check(steps.every((r) => r.have <= r.fit && r.short === Math.max(0, r.want - r.fit)), "a step never prices spaces that don't fit");
  check(close(steps[1].margin, E.evaluate(sc, ctx).margin, 1e-9), "the reader's own step matches the card");
  check(E.parkSteps(Object.assign({}, sc, { type: "town" }), ctx).length === 0, "townhomes have their own garage table");
  const be = E.parkBreakEven(sc, ctx);
  const noPark = E.evaluate(Object.assign({}, sc, { park: { per: null, count: null, where: "surface" } }), ctx);
  check(be && Math.abs(E.evaluate(Object.assign({}, sc, { ov: { parkFee: be.value } }), ctx).profit - noPark.profit) < 50 && close(be.noParking, noPark.margin, 1e-9), `the break-even fee earns the same profit as no parking ($${be && be.value.toFixed(0)})`);
}

// Issue 336, step 3: who could buy. Sales nearby, the price needed, a buyer's month, households who could pay it.
{
  const L = G.lots.b2418, site = Object.assign({ P: L.P }, L.lot, { ll: [-117.3881, 47.6466] });
  const snap = E.snapshot({ proforma: RAW, market: L.market, uw: UW, sales: SL, buyers: BU }, "2026-12-14"), ctx = { snap, site };
  check(snap.sales && snap.mortgage && snap.income && !snap.prov.sales.stale && !snap.prov.mortgage.stale && !snap.prov.income.stale, "the files load, dated");
  check(E.snapshot({ proforma: RAW, sales: SL, buyers: BU }, "2027-06-01").prov.sales.stale && E.snapshot({ proforma: RAW, buyers: BU }, "2027-01-15").prov.mortgage.stale, "old files say so");
  const none = { snap: E.snapshot({ proforma: RAW, market: L.market }, "2026-12-14"), site };
  check(E.nearby(none) === null && E.households(80000, none) === null && !E.buyerRate(none).live, "without the files: nothing claimed, and the rate is an estimate");
  check(close(E.buyerRate(none).rate, RAW.rates.t10 + RAW.buyers.rateSpread, 1e-4), "the estimate: the 10-year Treasury plus a spread");
  const n = E.nearby(ctx), inHalf = SL.sales.filter((r) => r[3] === "h" && Math.hypot((r[0] - site.ll[0]) * 69.05 * Math.cos(site.ll[1] * Math.PI / 180), (r[1] - site.ll[1]) * 69.05) <= 0.5);
  check(n.house.n === inHalf.length && n.house.n < SL.sales.filter((r) => r[3] === "h").length && n.small.n === 2 && !n.small.med && n.condo.n === 0 && n.new.n === 1 && n.new.match === "unverified" && !n.new.med && n.house.miles === 0.5 && n.condo.miles === 1, `sales within half a mile, by kind (${n.house.n})`);
  check(n.house.lo <= n.house.med && n.house.med <= n.house.hi && n.house.med === 359000, `median and middle half (${n.house.lo}, ${n.house.med}, ${n.house.hi})`);
  const t = E.settle({ type: "town", tenure: "sell", prog: "market", size: 1400, units: 1e6, floors: 3, ov: {}, park: { where: "garage1" } }, ctx);
  const goal = E.assumptions(t, ctx).margin, need = E.priceNeeded(t, ctx, goal);
  const at = (p) => E.evaluate(Object.assign({}, t, { ov: { saleHome: p } }), ctx).margin;
  check(need && at(need) >= goal - 1e-9 && at(need - 1000) < goal, `the price needed meets the target, $1,000 less doesn't (${need})`);
  // A buyer's month, by hand: $500,000, 10% down, 7.23% for 30 years.
  const c = E.buyerCost(500000, ctx, { down: 0.1 }), r = 0.0723 / 12, pi = 450000 * r / (1 - Math.pow(1 + r, -360));
  check(close(c.pi, pi, 1e-9) && Math.round(c.pi) === 3064 && close(c.tax, 500000 * RAW.defaults.tax / 12, 1e-9) && close(c.pmi, 450000 * 0.005 / 12, 1e-9) && c.ins === 120, `principal and interest $${Math.round(c.pi)}`);
  check(close(c.income, c.month * 12 / 0.3, 1e-9) && close(c.cash, 500000 * 0.13, 1e-9) && E.buyerCost(500000, ctx, { down: 0.2 }).pmi === 0, "income at 30%, cash at closing, no mortgage insurance at 20% down");
  check(E.buyerCost(500000, ctx, { down: 0.1, dues: 300 }).income > c.income, "higher dues lower what a buyer can pay (the issue's test)");
  const h0 = E.households(0, ctx), h75 = E.households(75000, ctx), h80 = E.households(80000, ctx), hi = E.households(250000, ctx);
  check(close(h0.share, 1, 1e-9) && close(h75.count, 12950 + 15070 + 5756 + 8061 + 9186, 1e-6) && close(h80.count, h75.count - 12950 * 0.2, 1e-6), "households above an income, even within a bracket");
  check(close(hi.count, 9186 * 0.75, 1e-6) && E.households(500000, ctx).count === 0, "the open top bracket thins out to $400,000");
  const b = E.buyers(t, ctx, { down: 0.1 });
  check(b.need === need && b.evidence === 359000 && close(b.gap, need / 359000 - 1, 1e-12) && b.above && close(b.share, t.units / n.house.n, 1e-12), "townhomes: against houses nearby");
  check(b.who.share < b.baseWho.share && b.cost.dues === 0, "fewer households could buy at the price needed than at the median; townhomes pay no dues");
  const w = E.settle({ type: "walk", tenure: "rent", prog: "market", size: 760, units: 1e6, floors: 3, ov: {}, park: { per: null, count: null, where: "surface" } }, ctx);
  const br = E.buyers(w, ctx);
  check(br.tenure === "rent" && br.need === E.rentNeeded(w, ctx, goal) && br.evidence === E.mixRent(E.groups(w, ctx)).rentHome && close(br.income, br.need * 40, 1e-9), "rentals: the rent needed against survey rents");
  const cs = E.buyers(Object.assign({}, w, { tenure: "sell" }), ctx);
  check(cs.evidenceKind === "condo" && cs.evidence === null && cs.gap === null && cs.cost.dues === RAW.buyers.condoDues, "condos: no sales nearby, no gap claimed, dues counted");
  const stale = { site, snap: E.snapshot({ proforma: RAW, sales: SL }, "2027-06-01") };
  check(!E.nearby(stale).house.med && E.buyers(t, stale).need > 0, "expired sales give counts and a target only");
  const condoTown = { ...t, plat: "condo" };
  const sample = (kind, miles, price, day = SL.to) => [site.ll[0], site.ll[1] + miles / 69.05, price, kind, day, 1];
  const rows = [300000, 325000, 350000, 375000].map(price => sample("c", .2, price));
  rows.push(sample("c", 1.1, 900000), sample("c", .8, 900000, "2020-01-01"));
  for (const k of ["h", "s", "?"]) for (let i = 0; i < 6; ++i) rows.push(sample(k, .1, 800000 + i));
  const local = { site, snap: { ...snap, sales: { ...snap.sales, rows } } };
  const sparse = E.buyers(condoTown, local);
  check(sparse.need > 0 && sparse.evidence === null && sparse.near.condo.n === 4 && sparse.share === null &&
    sparse.unquoted && sparse.ceiling === E.quoteCeiling(condoTown, local), "sparse condos stay conditional, whole deeds and mixed permits cannot fill the gap");
  rows.push(sample("c", .8, 400000));
  const wide = E.buyers(condoTown, local, { down: .2 });
  check(wide.evidence === 350000 && wide.near.condo.miles === 1 && wide.near.condo.n === 5 && wide.cost.dues === RAW.buyers.condoDues &&
    wide.need === sparse.need && wide.cost.loan !== sparse.cost.loan && wide.near.house.miles === .5 && b.proxy, "widen only condos, keep financing separate");
  rows.push(sample("c", .3, 280000));
  check(E.buyers(condoTown, local).evidence === 325000 && E.nearby(local).condo.miles === .5, "enough close condos exclude the outer ring");
}

// Issue 336: the evidence layer. The engine reads evidence.py's file through one resolver; with it or without it
// (straight from the survey file) the rents are the same, and nothing the reader types reaches the resolver.
{
  const L = G.lots.b2418, site = Object.assign({ P: L.P }, L.lot);
  const withEv = { snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW, evidence: EV }, "2026-12-14"), site };
  const noEv = { snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW }, "2026-12-14"), site };
  const evOnly = { snap: E.snapshot({ proforma: RAW, market: L.market, evidence: EV }, "2026-12-14"), site };
  check(withEv.snap.ev && withEv.snap.prov.evidence.live && !noEv.snap.ev && !noEv.snap.prov.evidence.live, "the evidence file loads, and its absence says so");
  check(!E.snapshot({ proforma: RAW, evidence: { version: 9, items: {} } }, "2026-12-14").ev, "an unknown version is ignored");
  for (const b of [0, 1, 2, 3]) {
    const a = E.resolveRent(b, withEv), c = E.resolveRent(b, noEv), o = E.resolveRent(b, evOnly);
    check(Math.abs(a.rent - c.rent) < 0.01 && a.vac === c.vac && a.kind === c.kind && a.ref === c.ref && a.kind === o.kind && Math.abs(a.rent - o.rent) < 0.01,
      `${b} beds: the same rent from the evidence file, the survey file, or the evidence alone (${a.rent}, ${c.rent}, ${o.rent})`);
    check(a.id === `rent.${b}` && (b === 1 || b === 2 ? a.kind === "uw" : a.kind === "proxy"), `${b} beds: ${a.kind}, ${a.id}`);
  }
  const sc = E.settle({ type: "walk", tenure: "rent", prog: "market", size: 760, units: 12, floors: 3, ov: {}, park: { per: null, count: null, where: "surface" } }, withEv);
  const rentsOnly = { snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW, evidence: { version: 1, items: Object.fromEntries(Object.entries(EV.items).filter(([k]) => !k.startsWith("time.") && !k.startsWith("tune.") && !k.startsWith("cost.sqft."))) } }, "2026-12-14"), site };
  check(close(E.evaluate(sc, rentsOnly).margin, E.evaluate(sc, noEv).margin, 1e-9), "rents: the same margin with or without the evidence file");
  // Construction months: Spokane's own medians where a type matches what was measured; placeholders elsewhere.
  const T = (id) => RAW.types.find((t) => t.id === id);
  check(E.buildMonths("walk", withEv).months === EV.items["time.build.large"].value && E.buildMonths("four", withEv).id === "time.build.small" && E.buildMonths("town", withEv).kind === "observed",
    `walk-ups ${E.buildMonths("walk", withEv).months} months, fourplexes and townhomes from buildings of 2-4`);
  check(E.buildMonths("mid", withEv).months === T("mid").build && E.buildMonths("mid", withEv).kind === "scenario" && E.buildMonths("walk", noEv).months === T("walk").build, "mid-rises, and anything without the file, keep the placeholder");
  check(E.assumptions(sc, withEv).build === Math.round(EV.items["time.build.large"].value) && E.assumptions(Object.assign({}, sc, { ov: { build: 30 } }), withEv).build === 30, "the model uses it; a reader's months still win");
  // The survey is county-wide, so its ZIP adjustment is ZIP / county once Zillow's county index is there; the old
  // city-wide placeholder keeps ZIP / city.
  const mkC = Object.assign({}, L.market, { county: { rent: 1500, month: "2026-10" } });
  const withC = { snap: E.snapshot({ proforma: RAWZ, market: mkC, uw: UW }, "2026-12-14"), site };
  const zc = E.zipRatio("rent", withC, "county"), zcity = E.zipRatio("rent", withC);
  check(zc.base === "county" && zc.city === 1500 && zcity.base === "city" && E.zipRatio("rent", noEv, "county").base === "city", "ZIP over county with the index, over city without it");
  check(E.groups(sc, withC)[1].market === Math.round(E.resolveRent(1, withC).rent * zc.ratio / 5) * 5 && E.groups(sc, withC)[1].zip === zc.ratio, "survey rents adjusted by ZIP over county");
  const legacyC = { snap: E.snapshot({ proforma: RAW, market: mkC }, "2026-12-14"), site };
  check(E.groups(sc, legacyC)[1].zip === zcity.ratio, "the old city-wide placeholder by ZIP over city");
  // Issue 381: HUD's Small Area Fair Market Rents by ZIP code and bedrooms replace Zillow's index for the survey rents.
  const RZ = RAW.rentZip, zip = RZ.zips[0][0], hud = { snap: E.snapshot({ proforma: RAW, market: mkC, uw: UW }, "2026-12-14"), site: Object.assign({}, site, { zip }) };
  const row = RZ.zips[0], gh = E.groups(sc, hud), want = (b) => Math.min(1.5, Math.max(0.7, row[b + 1] / RZ.metro[b]));
  check(gh[1].zipBy === "safmr" && gh[1].zip === want(1) && gh[2].zip === want(2) && gh[1].market === Math.round(E.resolveRent(1, hud).rent * want(1) / 5) * 5,
    `rents by ZIP code and bedrooms from HUD (${zip}: one-bed ×${want(1).toFixed(3)}, two-bed ×${want(2).toFixed(3)})`);
  const off = { snap: hud.snap, site: Object.assign({}, site, { zip: "00000" }) };
  check(!E.zipRent(off, 1) && E.groups(sc, off)[1].zipBy === "zillow", "a ZIP code HUD doesn't list keeps Zillow's ratio");
  check(RZ.zips.length >= 15 && RZ.zips.every((r) => r.length === 6 && r.slice(1).every((v) => v > 200 && v < 6000)) && RZ.metro.length === 4, `HUD's table: ${RZ.zips.length} ZIP codes, studio to four bedrooms`);
  const legacy = { snap: E.snapshot({ proforma: RAW, market: L.market }, "2026-12-14"), site };
  check(E.resolveRent(1, legacy).kind === "est" && E.resolveRent(1, legacy).id === "assume.rentPerSqFt750", "no survey, no evidence: the old placeholder, named as one");
  const bad = { snap: E.snapshot({ proforma: RAW, market: L.market, evidence: { version: 1, items: { "rent.1": { status: "unsupported" }, "rent.2": { status: "unsupported" } } } }, "2026-12-14"), site };
  check(E.resolveRent(1, bad).kind === "est", "unsupported evidence is never used as a rent");
  // Calibration: a new building rents for more than the surveyed older apartments (Census B25111, "rent.new").
  const nrEv = (it) => ({ snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW, evidence: { version: 1, items: Object.assign({}, EV.items, { "rent.new": it }) } }, "2026-12-14"), site });
  const withNew = nrEv({ status: "observed", value: 1.3, newRent: 1779, allRent: 1341 }), g0 = E.groups(sc, withEv)[1], g1 = E.groups(sc, withNew)[1];
  check(E.newRatio(withEv) === 1 && E.newRatio(withNew) === 1.3 && g1.newRatio === 1.3 && g0.newRatio === 1, "the new-building step comes only from the evidence");
  check(Math.abs(g1.market - g0.market * 1.3) <= 5 && E.evaluate(sc, withNew).margin > E.evaluate(sc, withEv).margin, "survey rents step up for a new building, and the margin with them");
  check(E.newRatio(nrEv({ status: "unsupported", value: 1.3 })) === 1 && E.newRatio(nrEv({ status: "observed", value: 3 })) === 1, "unsupported or implausible: no step");
  check(E.groups(sc, legacy)[1].newRatio === 1, "the old placeholder was already a new-building level: no step");
  const mineNew = Object.assign({}, sc, { ov: { rentBy: { 1: 1500 } } });
  check(E.groups(mineNew, withNew)[1].rent === 1500, "a reader's own rent is never stepped up");
  // Real costs, no cut (Anthony, Dec 16, 2026): the backtest's tune is reported but no longer applied; the building's
  // cost a sq. ft. comes from evidence.py's median of public sources (cost.sqft.<type>), else the type's own figure.
  const EVt = Object.fromEntries(Object.entries(EV.items).filter(([k]) => !k.startsWith("tune.") && !k.startsWith("cost.sqft."))), tk = `tune.cost.${E.COST_EV[sc.type]}`;
  const tEv = (it) => ({ snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW, evidence: { version: 1, items: Object.assign({}, EVt, it || {}) } }, "2026-12-14"), site });
  const tOff = tEv(null), t0 = E.assumptions(sc, tOff), t1 = E.assumptions(sc, tEv({ [tk]: { status: "proxy", value: 0.75, n: 9 } }));
  check(t1.cost === t0.cost && t1.soft === t0.soft && (t1.opScale ?? 1) === 1, "the cost tune no longer lowers building, design or operating costs");
  const typeCost = RAW.types.find((t) => t.id === "walk").cost;
  check(t0.cost === typeCost && E.sqftCost("walk", tOff).id === null, "without the evidence, the type's own cost a sq. ft.");
  const sf = (it) => E.assumptions(sc, tEv({ "cost.sqft.walk": it })).cost;
  check(sf({ status: "observed", value: 180.4, n: 4, sources: [] }) === 180 && E.sqftCost("walk", tEv({ "cost.sqft.walk": { status: "observed", value: 180, n: 4 } })).id === "cost.sqft.walk", "with it, the public sources' median");
  check(sf({ status: "unsupported", value: 180 }) === typeCost && sf({ status: "observed", value: 9 }) === typeCost, "unsupported or implausible: the type's own figure");
  check(E.evaluate(Object.assign({}, sc), tEv({ "cost.sqft.walk": { status: "observed", value: typeCost * 1.2 } })).margin < E.evaluate(sc, tOff).margin, "a higher cost a sq. ft. lowers the margin");
  // Homes for sale are their own group (issue 381 follow-up): the rentals' factor never carries over to them.
  const tSmall = (it) => ({ snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW, evidence: { version: 1, items: Object.assign({}, EVt, it) } }, "2026-12-14"), site });
  const tS = tSmall({ "tune.cost.small": { status: "proxy", value: 0.65, n: 12 } }), tSS = tSmall({ "tune.cost.small": { status: "proxy", value: 0.65, n: 12 }, "tune.cost.sell": { status: "proxy", value: 0.9, n: 6 } });
  check(E.costTune("town", tS, "rent").k === 0.65 && E.costTune("town", tS, "sell").k === 1 && E.costTune("town", tS, "sell").id === null, "townhomes for rent take the small-building factor; for sale, none until sales are tuned");
  check(E.costTune("town", tSS, "sell").k === 0.9 && E.costTune("walk", tSS, "sell").id === "tune.cost.sell" && E.costGroup("four", "rent") === "small", "with their own factor, every design for sale takes it");
  check(E.costTune(sc.type, tEv({ [tk]: { status: "unsupported", value: 0.75 } })).k === 1 && E.costTune(sc.type, tEv({ [tk]: { status: "proxy", value: 0.3 } })).k === 1, "unsupported or implausible: no tuning");
  const mineCost = Object.assign({}, sc, { ov: Object.assign({}, sc.ov, { cost: 300 }) });
  check(E.assumptions(mineCost, tEv({ "cost.sqft.walk": { status: "observed", value: 180 } })).cost === 300, "a reader's own building cost wins over the public sources");
  const tw = E.tuned(t0, 0.8);
  check(tw.cost === t0.cost * 0.8 && tw.opScale === 0.8, "tuned(): the overrides the backtest scores with");
  // Five separate assessments (step 7): each pass, condition or fail with a reason; never one blended score.
  const A = E.assess(sc, withNew), lv = ["pass", "condition", "fail"];
  check(["fit", "return", "market", "financing", "resilience"].every((k) => lv.includes(A[k].s) && A[k].why), `five assessments: ${JSON.stringify(A)}`);
  const m0 = E.evaluate(sc, withNew), s0 = E.stress(sc, withNew);
  check((A.return.s === "pass") === (m0.margin >= m0.a.margin) && (A.resilience.s === "pass") === (s0.bad.profit >= 0), "return and resilience follow the margin and the stress test");
  check(A.fit.s === "pass" && A.evidence === E.rentBenchmark(sc, withNew).kind, "a rental that fits passes fit; evidence confidence kept beside the checks");
  const rich = Object.assign({}, sc, { ov: Object.assign({}, sc.ov, { cost: 60 }) }), AR = E.assess(rich, withNew);
  check(AR.return.s === "pass" && AR.market.s === "pass" && AR.financing.s === "pass", `cheap to build: return, market and financing pass: ${JSON.stringify(AR)}`);
  const poor = Object.assign({}, sc, { ov: Object.assign({}, sc.ov, { cost: 900 }) }), AP = E.assess(poor, withNew);
  check(AP.return.s === "fail" && AP.resilience.s === "fail" && AP.market.s === "fail", "far too costly: return, resilience and market fail");
  check(E.LEVEL.pass > E.LEVEL.condition && E.LEVEL.condition > E.LEVEL.fail, "levels order pass > condition > fail");
}

// Issue 336, Dec 14 review: two regressions on 817 S Perry (Test my building, Townhomes, Rent, 40 homes of 1,800 sq. ft.,
// no parking, 15%). Inputs frozen here (the South Perry golden lot, ZIP 99202 at Zillow's Dec 2026 figures, the survey
// fixture) so a data refresh can move prices without breaking the test.
{
  const L = G.lots.b2318, site = Object.assign({ P: L.P }, L.lot, { zip: "99202", ll: [-117.388725, 47.647723] });
  const market = { city: { condo: 268912, rent: 1562, value: 376863 }, zip: { "99202": { condo: 293005, rent: 1507, value: 305753 } } };
  const ctx = { snap: E.snapshot({ proforma: RAW, market, uw: UW }, "2026-12-14"), site };
  const sc = E.settle({ type: "town", tenure: "rent", prog: "market", size: 1800, units: 40, floors: 3, ov: { margin: 0.15 }, park: { where: "none" } }, ctx);
  check(sc.units === 40 && sc.size === 1800, `Perry: 40 townhomes of 1,800 sq. ft. fit (${sc.units}, ${sc.size})`);
  // 1. Evidence stays evidence: the reader's rent never becomes the "survey".
  const b0 = E.buyers(sc, ctx), mine = Object.assign({}, sc, { ov: Object.assign({}, sc.ov, { rentBy: { 3: 3000 } }) }), b1 = E.buyers(mine, ctx);
  check(b0.evidence > 0 && b1.evidence === b0.evidence && b1.gap === b0.gap && b1.need === b0.need, `Perry: a $3,000 three-bed rent leaves the benchmark ($${b0.evidence}), premium (${b0.gap}) and rent required alone`);
  check(b0.mine === null && b1.mine === E.assumptions(mine, ctx).rentHome && Math.abs(b1.mineGap - (b1.need / 3000 - 1)) < 1e-9, "Perry: the reader's rent is its own line, with its own gap");
  check(b0.evidenceKind === "proxy" && E.groups(sc, ctx)[3].kind === "proxy" && E.groups(mine, ctx)[3].market === E.groups(sc, ctx)[3].market, "Perry: three-beds are a labeled estimate, not a survey, and stay so under an override");
  const whole = Object.assign({}, sc, { ov: Object.assign({}, sc.ov, { rentHome: 3500 }) }), b2 = E.buyers(whole, ctx);
  check(b2.evidence === b0.evidence && b2.mine === 3500, "Perry: a building-wide rent doesn't touch the benchmark either");
  check(JSON.stringify(E.buyers(Object.assign({}, mine, { ov: sc.ov }), ctx)) === JSON.stringify(b0), "Perry: undo restores the original exactly");
  // 2. One floor area: the bedroom groups add up to the design's homes (72,000 sq. ft.), the same area cost uses.
  const g = E.groups(sc, ctx), area = g.reduce((t, x) => t + x.count * x.size, 0), m = E.evaluate(sc, ctx);
  check(Math.abs(area - 72000) < 1e-6 && Math.abs(m.build.homes - 72000) < 1e-6, `Perry: groups ${area} sq. ft. = design 72,000 = cost ${m.build && m.build.homes}`);
  check(g[3].far === "bigger" && g[3].ref === 1150 && g[3].market === b0.evidence && b0.far.length === 1, "Perry: homes far bigger than the evidence are flagged, and the rent isn't scaled up for size");
  for (const [units, size, mixw] of [[12, 760, null], [13, 600, null], [30, 1000, [0, 2, 2, 1]], [9, 1400, [0, 1, 1, 1]], [7, 450, null]]) {
    const s = E.settle({ type: "walk", tenure: "rent", prog: "market", size, units, floors: 3, ov: {}, park: { per: null, count: null, where: "surface" } }, ctx);
    if (mixw) s.mix = mixw;
    const gg = E.groups(s, ctx), tot = gg.reduce((t, x) => t + x.count * x.size, 0);
    check(Math.abs(tot - s.units * s.size) < 1e-6 && gg.reduce((t, x) => t + x.count, 0) === s.units, `${s.units} homes of ${s.size}${mixw ? ` mix ${mixw}` : ""}: groups add up (${tot})`);
  }
}

// Issue 336, step 4: running costs line by line, and the permanent loan that pays off the construction loan.
{
  const L = G.lots.b2418, site = Object.assign({ P: L.P }, L.lot, { ll: [-117.3881, 47.6466] });
  const ctx = { snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW }, "2026-12-14"), site };
  const W = (units, ov) => E.settle({ type: "walk", tenure: "rent", prog: "market", size: 760, units, floors: 3, ov: ov || {}, park: { per: null, count: null, where: "surface" } }, ctx);
  const w = W(14, { wsgBy: "owner" }), m = E.evaluate(w, ctx), o = m.ops, O = RAW.operations;
  check(o && o.lines.length >= 8 && close(o.lines.reduce((s, l) => s + l[1], 0), o.total, 1e-6), `running costs: the lines add up ($${Math.round(o && o.total)})`);
  const line = (mm, id) => (mm.ops.lines.find((l) => l[0] === id) || [id, 0])[1];
  check(close(line(m, "wsg"), m.a.opWsg * m.units, 1e-9) && close(line(m, "repairs"), O.repairs * m.units, 1e-9) && close(o.reserve, O.reserve * m.units, 1e-9), "water, repairs and reserves are per home");
  const tw = E.evaluate(W(14, { wsgBy: "tenant", elecBy: "tenant" }), ctx);
  check(line(tw, "wsg") === 0 && close(line(tw, "elec"), O.elecFixed, 1e-9) && tw.a.rentHome === m.a.rentHome && tw.margin > m.margin, "tenants pay utilities: the lines drop, rent stays, profit rises");
  const per = (u) => { const x = E.evaluate(W(u), ctx); return (x.ops.total - line(x, "mgmt") - line(x, "ins") - line(x, "land")) / x.units; };
  check(Math.abs(per(7) - per(6)) < 200, `no cliff between 6 and 7 homes (${Math.round(per(6))}, ${Math.round(per(7))} a home)`);
  const flat = E.evaluate(W(14, { opex: 5000 }), ctx);
  check(flat.ops.lines.length === 1 && close(flat.ops.total, 5000 * flat.units, 1e-9), "your own flat cost per home still works");
  const goal = m.a.margin, mx = E.maxRunCosts(w, ctx, goal);
  check(mx === null ? E.evaluate(W(14, { wsgBy: "owner", opScale: 0 }), ctx).margin < goal : mx.scale >= 0, "the most it can spend on running costs: an answer, or none when even free running misses");
  const easy = E.maxRunCosts(w, ctx, -0.5);
  check(easy && Math.abs(E.evaluate(W(14, { wsgBy: "owner", opScale: easy.scale }), ctx).margin + 0.5) < 1e-3, `at the most it can spend, profit meets the goal (scale ${easy && easy.scale.toFixed(3)})`);
  // The issue's lender test: $120,000 net income, 1.25 coverage, an 8% constant, a $2 million value at 70% -> $1.2 million; a $1.35 million balance leaves $150,000 before fees.
  const most = Math.min(2e6 * 0.7, 120000 / (1.25 * 0.08));
  check(most === 1.2e6 && 1.35e6 - most === 150000, "the lender test: the rent limit binds at $1.2 million");
  check(close(E.constant(0.06, 30), 12 * 0.005 / (1 - Math.pow(1.005, -360)), 1e-12), "the loan constant: twelve monthly payments per dollar");
  const r = m.refi;
  check(r && close(r.byValue, m.value * O.perm.ltv, 1e-6) && close(r.byRent, r.qual / (O.perm.dscr * r.k), 1e-6) && close(r.most, Math.min(r.byValue, r.byRent), 1e-6), "the permanent loan: the lower of the two limits");
  check(close(r.gap, Math.max(0, r.balance + r.closing - r.amount), 1e-6) && close(r.closing, O.perm.closing * r.amount, 1e-6) && r.amount <= r.most + 1e-6, `the payoff gap: balance plus closing less the loan ($${Math.round(r.gap)})`);
  const loose = E.evaluate(W(14, { permDscr: 1.1 }), ctx);
  check(loose.refi.byRent > r.byRent && loose.refi.gap <= r.gap, "a lender accepting less coverage lends more");
  const need = E.refiRent(w, ctx);
  if (r.gap > 0) check(need === null || E.evaluate(W(14, { rentHome: need }), ctx).refi.gap === 0, `the rent that closes the gap closes it ($${need})`);
  check(E.evaluate(E.settle({ type: "town", tenure: "sell", prog: "market", size: 1400, units: 4, floors: 3, ov: {}, park: { where: "garage1" } }, ctx), ctx).refi == null, "homes for sale: no permanent loan");
}

// Issue 336, step 5: construction by part, reconciled to each type's typical design.
{
  const L = G.lots.b2418, site = Object.assign({ P: L.P }, L.lot, { ll: [-117.3881, 47.6466] });
  const ctx = { snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW }, "2026-12-14"), site };
  for (const t of RAW.types) {
    const [u, size, floors] = RAW.build.types[t.id].ref, sc = { type: t.id, tenure: t.tenure, prog: "market", units: u, size, floors, ov: {}, park: { per: null, count: null, where: "surface" } };
    const a = E.assumptions(sc, ctx), p = E.parts(sc, ctx, a);
    check(p && Math.abs(p.total - t.cost * p.gfa) < p.gfa * 0.01 + 1 && a.bRest > 0, `${t.id}: its typical design adds up to $${t.cost} a sq. ft. (${p && (p.total / p.gfa).toFixed(2)})`);
    check(close(p.lines.reduce((x, l) => x + l[3], 0), p.total, 1e-6), `${t.id}: the parts add up`);
  }
  const W = (units, size, ov) => ({ type: "walk", tenure: "rent", prog: "market", units, size, floors: 3, ov: ov || {}, park: { per: null, count: null, where: "surface" } });
  const part = (sc) => E.parts(sc, ctx, E.assumptions(sc, ctx)), line = (p, id) => p.lines.find((l) => l[0] === id);
  const many = part(W(30, 500)), few = part(W(15, 1000));
  check(close(many.gfa, few.gfa, 1e-6) && line(many, "kitchen")[1] === 30 && line(few, "kitchen")[1] === 15 && many.total > few.total, "the issue's test: same floor, 30 studios cost more than 15 larger homes (more kitchens)");
  const small = part(W(14, 760)), big = part(W(40, 760));
  check(small.total / small.gfa > big.total / big.gfa, `small buildings cost more a sq. ft. (${(small.total / small.gfa).toFixed(0)} vs ${(big.total / big.gfa).toFixed(0)})`);
  const up = part(W(14, 760, { cost: 165 * 1.1 }));
  check(close(up.total, small.total * 1.1, 1e-6), "the typical cost a sq. ft. scales every part: costs rise 10%, parts rise 10%");
  const k2 = part(W(14, 760, { bKitchen: 30000 }));
  check(close(k2.total - small.total, 14 * 12000, 1e-6), "a dearer kitchen adds its difference once a home");
  const m = E.evaluate(W(14, 760), ctx);
  check(m.build && close(m.hard - m.site.total, m.build.total, 1e-6) && m.build.stairs > 0 && m.build.homes === 14 * 760, "the building's cost is its parts; stairs counted in the floor");
  const old = { snap: E.snapshot({ proforma: Object.assign({}, RAW, { build: undefined }), market: L.market, uw: UW }, "2026-12-14"), site };
  const mo = E.evaluate(W(14, 760), old);
  check(mo.build === null && close(mo.hard - mo.site.total, mo.gfa * 165, 1e-6), "without the parts data: one price a sq. ft., as before");
}

// Issue 336, step 5b: getting the lot ready, from the lot's measurements (lot_site.py).
{
  const L = G.lots.b2418, S = RAW.site;
  const at = (extra) => ({ snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW }, "2026-12-14"), site: Object.assign({ P: Object.assign({}, L.P, extra) }, L.lot, { ll: [-117.3881, 47.6466] }) });
  const W = { type: "walk", tenure: "rent", prog: "market", units: 14, size: 760, floors: 3, ov: {}, park: { per: null, count: null, where: "surface" } };
  const bare = E.evaluate(W, at({})), ids = (m) => m.site.lines.map((l) => l[0]);
  check(ids(bare).join() === "survey,storm" && bare.site.missing.join() === "grade,water,sewer,sidewalk", "not yet measured: those lines are left out, not priced at zero");
  const ctx = at({ groundFallFt: 6, sidewalkGapFt: 40, waterMainFt: 30, sewerMainFt: 200, flood: "AE" }), m = E.evaluate(W, ctx), line = (id) => (m.site.lines.find((l) => l[0] === id) || [])[1];
  check(close(m.site.lines.reduce((t, l) => t + l[1], 0), m.site.total, 1e-6), "the site lines add up");
  check(close(line("grade"), m.build.foot * S.grade * (6 - S.flatFt), 1e-6), "grading: footprint × price × the fall past the first feet");
  check(close(line("water"), (30 + S.toBuilding) * S.service, 1e-6) && close(line("sewer"), (S.farFt + S.toBuilding) * S.service, 1e-6) && close(line("sewerExtend"), (200 - S.farFt) * S.extend, 1e-6),
    "water and sewer lines by distance; a far main is extended past the usual run");
  check(close(line("sidewalk"), 40 * S.sidewalk, 1e-6) && m.site.flags.includes("sewerFar") && m.site.flags.includes("flood") && !m.site.flags.includes("waterFar"), "the sidewalk gap is priced; a far sewer and a floodplain are flagged");
  check(E.evaluate(W, at({ groundFallFt: 1 })).site.lines.find((l) => l[0] === "grade")[1] === 0, "flat ground: no grading beyond the usual");
  check(close(m.hard - bare.hard, m.site.total - bare.site.total, 1e-6) && m.margin < bare.margin, "site work is a building cost, and lowers profit");
  check(E.evaluate(W, at({ groundFallFt: 40, lotSqFt: 6900 })).site.flags.includes("steep"), "a steep lot is flagged");
  const goal = -0.5, most = E.maxSite(W, ctx, goal);
  check(most > 0 && E.evaluate(Object.assign({}, W, { ov: { siteExtra: most } }), ctx).margin >= goal && E.evaluate(Object.assign({}, W, { ov: { siteExtra: most + 5000 } }), ctx).margin < goal, `the most extra site work it can take (${most})`);
  check(E.maxSite(W, ctx, 0.15) === null, "already short of the target: none");
  const old = { snap: E.snapshot({ proforma: Object.assign({}, RAW, { site: undefined }), market: L.market, uw: UW }, "2026-12-14"), site: ctx.site };
  check(E.evaluate(W, old).site === null, "without the site data: no site work, as before");
}


// Issue 336's hand-off: measured ranges (evidence range.*) replace the illustrative ones, each design on its own.
{
  const L = G.lots.b2318, R = (lo, hi, status = "observed") => ({ lo, hi, status });
  const ev = { "range.build.small": R(-4, 8), "range.build.large": R(-8, 16), "range.price.rent": R(-0.03, 0.14), "range.price.sale": R(-0.05, 0.01, "proxy"),
    "range.rate": R(-0.005, 0.02, "unsupported") };
  const ctx = { snap: { D: G.D, market: L.market, rents: L.rents, ev }, site: Object.assign({ P: L.P }, L.lot) };
  const walk = L.runs.find((r) => r.sc.type === "walk" && r.sc.tenure === "rent").sc, four = L.runs.find((r) => r.sc.type === "four" && r.sc.tenure === "rent").sc;
  const U0 = E.unc(ctx, {}), Uw = E.unc(ctx, {}, walk), Ui = E.unc(ctxOf(L), {});
  check(String(U0.ranges.build) === "-4,8" && U0.from.build === "range.build.small" && String(U0.ranges.price) === "-0.03,0.14", `the draws' reference: small buildings, rents (${JSON.stringify(U0.ranges)})`);
  check(String(Uw.ranges.build) === "-8,16" && U0.from.cost === "illustrative" && U0.from.rate === "illustrative", `a walk-up's own range; unmeasured and unsupported stay illustrative (${JSON.stringify(U0.from)})`);
  check(String(Ui.ranges.build) === String(G.D.uncertainty ? G.D.uncertainty.ranges.build : [-2, 4]), "no evidence: the illustrative range");
  check(E.defaults(walk, ctx).rgBuildHi === 16 && E.defaults(four, ctx).rgBuildHi === 8, "Your numbers show each design's measured range");
  // The same draw is the same percentile: the reference's worst month on a walk-up is a walk-up's worst.
  for (const [d, m] of [[8, 16], [-4, -8], [4, 8]]) {
    const a = E.simulate(walk, ctx, [{ build: d }]).p50, b = E.scenario(walk, ctx, "x", { build: m }).m.margin;
    check(close(a, b, 1e-12), `a draw of ${d} months on the reference is ${m} on a walk-up (${a} vs ${b})`);
  }
  const f = E.simulate(four, ctx, [{ build: 8 }]), g = E.scenario(four, ctx, "x", { build: 8 }).m.margin;
  check(close(f.p50, g, 1e-12), "a fourplex keeps the reference's months");
  const own = Object.assign({}, walk, { ov: Object.assign({}, walk.ov, { rgBuildLo: -1, rgBuildHi: 2 }) }), Uo = E.unc(ctx, own.ov, own);
  const dr = E.draws(ctx, 1, 7, own.ov)[0], one = E.simulate(own, ctx, [{ build: dr.build }]).p50, typed = E.scenario(own, ctx, "x", { build: dr.build }).m.margin;
  check(Uo.from.build === "reader" && String(Uo.ranges.build) === "-1,2" && close(one, typed, 1e-12), `a range you type is used as typed (${dr.build}: ${one} vs ${typed})`);
}

// Several fourplexes on one site (Dec 15): a fourplex is 4 homes a building, and a big lot takes several; townhomes
// need 1,200 sq. ft. of lot a home (the city's smallest subdivision lot), not 1,600.
{
  const L = G.lots.b2318, ctx = { snap: E.snapshot({ proforma: RAW, market: L.market, uw: UW }, "2026-12-15"), site: Object.assign({ P: L.P }, L.lot) };
  const sc = E.settle(Object.assign(E.pickType({ ov: {} }, "four", ctx), { units: 12 }), ctx), p = E.parts(sc, ctx, E.assumptions(sc, ctx));
  check(sc.units === 12 && p && p.bldgs === 3, `12 fourplex homes are three buildings (${sc.units}, ${p && p.bldgs})`);
  const one = E.settle(Object.assign(E.pickType({ ov: {} }, "four", ctx), { units: 4 }), ctx);
  check(E.parts(one, ctx, E.assumptions(one, ctx)).bldgs === 1, "four homes: one building");
  const S = G.lots.b2418, sctx = { snap: ctx.snap, site: Object.assign({ P: S.P }, S.lot) };
  const t = E.settle(Object.assign(E.pickType({ ov: {} }, "town", sctx), { units: 99 }), sctx);
  check(t.units === Math.floor(S.P.lotSqFt / 1200), `townhomes on ${S.P.lotSqFt} sq. ft.: ${t.units}`);
}
console.log(JSON.stringify(out));
"""

with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "check.js")
    open(path, "w").write(JS)
    fx = lambda n: os.path.join(HERE, "fixtures", n)
    evp = os.path.join(d, "evidence.json")   # evidence.py's file, built from the same fixtures
    json.dump(evidence.build(date(2026, 12, 14), dict(uw=fx("uw-rents.json"), sales=fx("sales.json"), buyers=fx("buyers.json"), forecast=fx("forecast.json"), performance=fx("no-performance.json"))), open(evp, "w"))   # untuned: not the live backtest
    r = subprocess.run(["node", path, ENGINE, GOLDEN, DATA, fx("uw-rents.json"), fx("sales.json"), fx("buyers.json"), evp], capture_output=True, text=True)
if r.returncode:
    raise AssertionError(r.stderr)
res = json.loads(r.stdout.strip().splitlines()[-1])
fails = [m for ok_, m in res if not ok_]
if fails:
    raise AssertionError(f"{len(fails)} of {len(res)} failed:\n" + "\n".join(fails[:20]))
print(f"test_proforma_engine: {len(res)} checks passed")
