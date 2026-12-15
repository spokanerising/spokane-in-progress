// The pro forma's data files as they stood on a past date (issue 336: score a project at the conditions of the
// month it filed, not today's). Command line only (backtest.js); the Atlas card always uses today's files.
//   at(F, on) -> { files, as: { rates, rents, sales } }   F: the files backtest.js reads, plus
//     rateHistory (data/rates-history.json) and history (data/sales-history.json); on: "YYYY-MM-DD".
// What moves with the date:
//   rates     SOFR and the 10-year yield (construction and permanent loans), and the buyers' mortgage rate:
//             that month's averages. Without the month in the file, today's (as.rates "today").
//   rents     every rent level (UW survey rents, the evidence's rent.0-3, Zillow's) scaled by Zillow's city
//             rent index then vs. now (benefits.json rentMonthly), so ratios between them hold.
//   sales     the county's sales in the 12 months before the date (sales-history.json starts in 2021, so an
//             earlier date takes 2021's sales, as.sales "earliest").
//   today     the date itself (fees and taxes in force, staleness).
// Building costs stay today's: no free Spokane cost history (the backtest's tuning carries them).
const DAY = 86400000;
const ym = (d) => d.slice(0, 7);
const iso = (t) => new Date(t).toISOString().slice(0, 10);

function rentIndex(benefits) {
  const rows = benefits && benefits.rentMonthly && benefits.rentMonthly.rows;
  if (!Array.isArray(rows) || !rows.length) return null;
  const by = Object.fromEntries(rows.filter((r) => r.rent > 0).map((r) => [r.month, r.rent]));
  const months = Object.keys(by).sort();
  const near = (m) => by[m] || by[months.filter((k) => k <= m).pop()] || by[months[0]];
  return { now: by[months[months.length - 1]], near };
}

function scaleRents(F, k) {
  const out = {};
  if (F.uw && F.uw.history && F.uw.latest && F.uw.history[F.uw.latest]) {
    const q = F.uw.history[F.uw.latest];
    const groups = Object.fromEntries(Object.entries(q.groups || {}).map(([g, v]) => [g, v && v.rent > 0 ? Object.assign({}, v, { rent: v.rent * k }) : v]));
    out.uw = Object.assign({}, F.uw, { history: Object.assign({}, F.uw.history, { [F.uw.latest]: Object.assign({}, q, { groups }) }) });
  }
  if (F.evidence && F.evidence.items) {
    const items = Object.assign({}, F.evidence.items);
    for (const b of [0, 1, 2, 3]) {
      const it = items[`rent.${b}`];
      if (it && it.value > 0) items[`rent.${b}`] = Object.assign({}, it, { value: it.value * k });
    }
    out.evidence = Object.assign({}, F.evidence, { items });
  }
  if (F.market && F.market.zip && F.market.city) {
    const r = (o) => (o && o.rent > 0 ? Object.assign({}, o, { rent: o.rent * k }) : o);
    out.market = Object.assign({}, F.market, { city: r(F.market.city), county: r(F.market.county),
      zip: Object.fromEntries(Object.entries(F.market.zip).map(([z, v]) => [z, r(v)])) });
  }
  return out;
}

function at(F, on) {
  const files = Object.assign({}, F), as = { rates: "today", rents: "today", sales: "today" };
  const m = ym(on), H = F.rateHistory && F.rateHistory.months, h = H && H[m];
  if (h && h.sofr > 0 && h.t10 > 0) {
    files.rates = { sofr: h.sofr, t10: h.t10, sofrOn: `${m}-15`, t10On: `${m}-15`, fetched: on };
    as.rates = m;
  }
  if (h && h.mortgage > 0 && F.buyers && F.buyers.mortgage) {
    files.buyers = Object.assign({}, F.buyers, { mortgage: Object.assign({}, F.buyers.mortgage, { rate: h.mortgage, week: `${m}-15` }) });
  }
  const R = rentIndex(F.benefits);
  if (R) {
    Object.assign(files, scaleRents(F, R.near(m) / R.now));
    as.rents = m;
  }
  const S = F.history;
  if (S && Array.isArray(S.sales) && S.from) {
    let end = Date.parse(on), start = end - 365 * DAY;
    if (start < Date.parse(S.from)) { start = Date.parse(S.from); end = start + 365 * DAY; as.sales = "earliest"; } else as.sales = m;
    const lo = iso(start), hi = iso(end);
    files.sales = Object.assign({}, S, { from: lo, to: hi, sales: S.sales.filter((r) => r[4] >= lo && r[4] <= hi) });
  }
  return { files, as };
}

module.exports = { at };
