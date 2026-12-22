// The Atlas methods page (/atlas-methods, issue 324, step 9): the register's counts by kind and status, the same
// freshness the card uses (the engine's snapshot), and the backtest's score. Everything is read from the files the
// Atlas itself loads, so the page and the card can't disagree.
(function () {
  "use strict";
  const E = window.ProFormaEngine, $ = (id) => document.getElementById(id);
  const n0 = (v) => Math.round(v).toLocaleString("en-US");
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const dayName = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."][m - 1]} ${d}, ${y}`; };
  const KINDS = [
    ["fee", "Fees and charges", "City permit and impact fees, water and sewer charges, sales, excise and property tax"],
    ["law", "Washington law", "Condo warranty and building-enclosure rules"],
    ["program", "Programs", "MFTE, Parking 2 People and tax-credit rent limits"],
    ["market", "Rents, prices and vacancy", "The UW apartment survey, county sales, Zillow by ZIP code"],
    ["finance", "Loans", "SOFR and Treasury rates weekly; lender spreads are typical terms"],
    ["timing", "Timelines", "Months to plan, build, lease and sell"],
    ["cost", "Construction costs", "Tuned to Spokane projects that went ahead; the parts are placeholders"],
    ["design", "Design rules of thumb", "Floor efficiency, stairs, parking space sizes"],
    ["method", "Model settings", "Ranges for the futures test, demand limits"],
  ];
  const CLASS = { observed: "o", calibrated: "o", validated: "o", rule: "o", proxy: "p", setting: "s", backup: "s", placeholder: "e" };
  const get = (u) => fetch(u).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const FILES = { proforma: "/data/proforma.json", rates: "/data/rates.json", market: "/data/market.json", benefits: "/data/benefits.json",
    uw: "/data/uw-rents.json", sales: "/data/sales.json", buyers: "/data/buyers.json", evidence: "/data/evidence.json" };
  const NAMES = { rates: "loan rates", market: "Zillow rents and prices by ZIP code", growth: "Zillow’s rent growth", uw: "the UW apartment survey",
    sales: "county home sales", mortgage: "the weekly mortgage rate", income: "Census household incomes", evidence: "the Atlas’s evidence file" };

  function register(A) {
    const rows = A.rows, by = (k) => rows.filter((r) => r.kind === k);
    const tally = (rs) => ["o", "p", "s", "e"].map((c) => rs.filter((r) => CLASS[r.status] === c).length);
    const [o, p, s, e] = tally(rows), matter = rows.filter((r) => CLASS[r.status] === "e" && r.flips).length;
    $("am-count").innerHTML = `The estimate for a building uses <b>${n0(rows.length)}</b> numbers. ${n0(o)} are measured, published or set by law; ${n0(p)} are stand-ins drawn from wider or indirect evidence; ${n0(s)} are settings we chose, or backups used only when a live figure is missing; and <b>${n0(e)}</b> are placeholders, reasonable figures we haven’t found a source for.${A.flips ? ` We moved each placeholder up and down by about ${Math.round(A.flips.step * 100)}% and searched again on ${n0(A.flips.lots)} test lots: <b>${n0(matter)}</b> of them clearly changed which building wins on at least one lot, and we look for sources for those first. A monthly check watches for more. The settings, such as the home sizes and floor counts we try, can change the winner too, but they are our choices, not facts to look up.` : ""} A reader can change most numbers in See the math. Each card lists first the numbers that move its answer most.`;
    $("am-table").querySelector("tbody").innerHTML = KINDS.filter(([k]) => by(k).length).map(([k, label, what]) => {
      const t = tally(by(k)), n = by(k).length;
      return `<tr><th scope="row">${label}<small>${what}</small></th><td><span class="amethods__bar" role="img" aria-label="${t[0]} measured or set by law, ${t[1]} stand-ins, ${t[2]} settings and backups, ${t[3]} placeholders">${t.map((v, i) => `<i class="is-${"opse"[i]}" style="width:${(v / n * 100).toFixed(1)}%"></i>`).join("")}</span></td><td class="amethods__n">${n0(n)}</td></tr>`;
    }).join("");
    if (A.asOf) $("am-asof").textContent = `Register updated ${dayName(A.asOf)}.`;
    $("am-csv").hidden = false;
    $("am-dl").addEventListener("click", () => {
      const q = (v) => `"${String(v == null ? "" : v).replace(/"/g, '""')}"`;
      const csv = [["number", "what", "units", "kind", "where from", "status", "source", "refresh", "you can change it", "test lots where moving it changes the winner"]]
        .concat(rows.map((r) => [r.path, r.what, r.units, r.kind, r.tier, r.status, r.source, r.refresh || "", r.field ? "yes" : r.rule ? `law: ${r.rule}` : "not yet", r.flips]))
        .map((r) => r.map(q).join(",")).join("\n");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      a.download = "atlas-numbers.csv";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    });
  }

  function fresh(files) {
    const today = new Date().toISOString().slice(0, 10), snap = E && E.snapshot(files, today);
    if (!snap) return;
    const pv = snap.prov, old = Object.keys(NAMES).filter((k) => pv[k] && (pv[k].stale ? pv[k].observed || k === "evidence" : !pv[k].live && (k === "rates" || k === "market")));
    $("am-fresh").innerHTML = old.length ? `Older than usual today: ${old.map((k) => esc(NAMES[k])).join(", ")}.` : "Today every source is current.";
  }

  function backtest(ev) {
    const c = ev && ev.items && ev.items["check.proforma"];
    if (!c || !(c.n > 0)) return;
    const pct = Math.round(c.value * 100);
    $("am-backtest").innerHTML = `<b>Spokane’s own record.</b> The model is also run on <b>${n0(c.n)}</b> local projects proposed since 2020. Given one that went ahead and one that stalled, it scores the one that went ahead higher ${pct}% of the time${c.value < 0.55 ? ", no better than a coin toss so far. Prices and zoning have changed since many were proposed, and some stalled for reasons no spreadsheet sees, but it is why the card calls itself a screen, not a forecast" : ""}.`;
  }

  get("/proforma/assumptions.json").then((A) => { if (A && A.rows) register(A); });
  Promise.all(Object.values(FILES).map(get)).then((vals) => {
    const files = {};
    Object.keys(FILES).forEach((k, i) => { files[k] = vals[i]; });
    fresh(files);
    backtest(files.evidence);
  });
})();
