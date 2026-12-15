"""Which pro forma assumptions move the answer most (issue 324, step 2).

For each row of proforma/assumptions.json, every number under its path in data/proforma.json is moved 20% down
and 20% up, one row at a time, and each test design is re-run with the design held fixed. The swing is the change
in profit, in dollars, between the low and the high run, added up over the designs. Profit is used rather than
"the most it could pay for land" because that figure stops at zero on a design that loses money, which hides the
swing. Inputs that come from live files rather than proforma.json (rents, sale prices, land, loan rates, months)
are moved the same way through the reader's own numbers, so they rank beside the rest. A row may set its own
"range" (low and high factors) where 20% is out of reach: a share of floor area can't rise 20% past 0.88.
This is a first, even-handed pass to decide which sources to chase first (issue 324); realistic ranges for each
input come with the scenarios of issue 329.

    python3 tools/sensitivity.py            # print the ranking
    python3 tools/sensitivity.py --write    # also store each row's swing in proforma/assumptions.json

The designs are each test lot's best option (tests/fixtures/proforma-golden.json: 817 S Perry, 1503 E 10th Ave,
907 S Perry) plus a fourplex for rent on 1503 E 10th, priced with today's data files."""
import json, os, subprocess, sys, tempfile
from datetime import date

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REG = os.path.join(REPO, "proforma", "assumptions.json")
FILES = {"proforma": "proforma.json", "rates": "rates.json", "market": "market.json", "benefits": "benefits.json",
         "uw": "uw-rents.json", "sales": "sales.json", "buyers": "buyers.json", "evidence": "evidence.json"}
# Read from live files, not proforma.json: (the reader's number that holds it, what it is, its status). The sale
# price is left out: it is salePerSqFt1400 scaled by Zillow's ZIP ratio, already a row of its own.
LIVE = [("rentHome", "Rent a home (UW survey of older county apartments, by bedroom and ZIP)", "proxy"),
        ("land", "Land price (county assessed land value)", "observed"), ("rate", "Construction loan rate (SOFR + spread)", "observed"),
        ("perm", "Permanent loan rate (10-year Treasury + spread)", "observed"), ("build", "Construction months (Spokane permits)", "calibrated"),
        ("growth", "Rent growth (Zillow city index)", "observed")]

JS = r"""
const E = require(process.argv[2]), G = require(process.argv[3]), F = require(process.argv[4]), REG = require(process.argv[5]), today = process.argv[6], LIVE = JSON.parse(process.argv[7]);
const STEP = 0.2;
const files = {};
for (const [k, p] of Object.entries(F)) { try { files[k] = require(p); } catch (e) { files[k] = null; } }
const base = E.snapshot(files, today);
const ctxFor = (L, snap) => ({ snap, site: Object.assign({ P: L.P, B: null, mode: null }, L.lot) });
// The designs: each lot's best option, then a fourplex for rent on 1503 E 10th Ave.
const designs = [];
for (const [id, L] of Object.entries(G.lots)) {
  const ctx = ctxFor(L, base), sc = Object.assign({}, L.runs[0].sc, { ov: {} });
  const top = E.options(sc, ctx).find((o) => !o.cond && !o.short);
  if (top) designs.push({ lot: id, L, sc: E.settle(top.scenario, ctx), label: `${id} ${top.id} ${top.tenure} ${top.units} homes` });
}
{ const L = G.lots.b2418, ctx = ctxFor(L, base);
  const sc = E.settle({ type: "four", tenure: "rent", prog: "market", size: 950, units: 4, floors: 2, ov: {} }, ctx);
  designs.push({ lot: "b2418", L, sc, label: "b2418 four rent 4 homes" }); }
const profit = (sc, snap, L) => { const m = E.evaluate(sc, ctxFor(L, snap)); return { p: m.worth - m.tdc, land: m.maxLand, margin: m.margin }; };
const baseRuns = designs.map((d) => profit(d.sc, base, d.L));
// Move every number under a path ("a.b[*].c[]") by a factor, on a copy of the data. A table (a list of rows)
// moves whole, its thresholds with its dollars: close enough to rank it.
const deep = (x, f) => (typeof x === "number" ? x * f : Array.isArray(x) ? x.map((v) => deep(v, f)) : x && typeof x === "object" ? Object.fromEntries(Object.entries(x).map(([k, v]) => [k, deep(v, f)])) : x);
function apply(x, toks, f) {
  if (!toks.length) return deep(x, f);
  if (x == null) return x;
  const [k, ...rest] = toks;
  if (k === "*") return Array.isArray(x) ? x.map((v) => apply(v, rest, f)) : x;
  return Object.assign(Array.isArray(x) ? [...x] : Object.assign({}, x), { [k]: apply(x[k], rest, f) });
}
// Dated lists (rent limits, utility allowances) reach the engine already resolved to today's entry (snapshot).
const resolved = (path) => path.replace(/^(rentLimits|utilities)\.years\[\*\]\./, "$1.").replace(/^rentLimits\.fmr\[\*\]\.rents/, "rentLimits.fmr");
const scaled = (D, path, f) => apply(D, resolved(path).replace(/\[\]$/, "").replace(/\[\*\]/g, ".*").split("."), f);
const rows = [];
const swingOf = (run, range) => {
  let sum = 0; const per = [];
  const [fl, fh] = range || [1 - STEP, 1 + STEP];
  designs.forEach((d, i) => { const lo = run(d, fl), hi = run(d, fh); const s = Math.abs(hi.p - lo.p); sum += s;
    per.push({ design: d.label, low: Math.round(lo.p), high: Math.round(hi.p), marginLow: lo.margin, marginHigh: hi.margin }); });
  return { swing: Math.round(sum), per };
};
for (const r of REG.rows) {
  if (r.kind === "law") continue;
  const s = swingOf((d, f) => profit(d.sc, Object.assign({}, base, { D: scaled(base.D, r.path, f) }), d.L), r.range);
  rows.push(Object.assign({ path: r.path, what: r.what, kind: r.kind, status: r.status, range: r.range || [1 - STEP, 1 + STEP] }, s));
}
for (const [k, what, status] of LIVE) {
  const s = swingOf((d, f) => { const a = E.assumptions(d.sc, ctxFor(d.L, base)); return profit(Object.assign({}, d.sc, { ov: Object.assign({}, d.sc.ov, { [k]: a[k] * f }) }), base, d.L); });
  rows.push(Object.assign({ path: "live:" + k, what, kind: "live", status, range: [1 - STEP, 1 + STEP] }, s));
}
rows.sort((a, b) => b.swing - a.swing);
console.log(JSON.stringify({ today, step: STEP, designs: designs.map((d, i) => ({ design: d.label, profit: Math.round(baseRuns[i].p), margin: baseRuns[i].margin })), rows }));
"""


def run(today):
    files = {k: os.path.join(REPO, "data", v) for k, v in FILES.items()}
    with tempfile.TemporaryDirectory() as tmp:
        fp, js = os.path.join(tmp, "files.json"), os.path.join(tmp, "s.js")
        json.dump(files, open(fp, "w"))
        open(js, "w").write(JS)
        out = subprocess.run(["node", js, os.path.join(REPO, "proforma", "engine.js"), os.path.join(REPO, "tests", "fixtures", "proforma-golden.json"),
                              fp, REG, today, json.dumps(LIVE)], capture_output=True, text=True, timeout=900)
    if out.returncode:
        sys.exit(out.stderr)
    return json.loads(out.stdout)


def main():
    today = date.today().isoformat()
    res = run(today)
    print(f"Designs, priced {today} (profit at today's numbers):")
    for d in res["designs"]:
        print(f"  {d['design']}: ${d['profit']:,}, {d['margin'] * 100:.1f}% on cost")
    print(f"\nSwing in profit when each input moves {res['step']:.0%} down and up, summed over the designs:")
    for i, r in enumerate(res["rows"][:40], 1):
        print(f"{i:3}. ${r['swing']:>12,}  {r['status']:<11} {r['kind']:<7} {r['what']}  [{r['path']}]")
    if "--write" in sys.argv:
        reg = json.load(open(REG))
        by = {r["path"]: (i, r["swing"]) for i, r in enumerate(res["rows"], 1)}
        for r in reg["rows"]:
            if r["path"] in by:
                r["rank"], r["swing"] = by[r["path"]]
            else:
                r.pop("rank", None), r.pop("swing", None)
        reg["live"] = [{"path": r["path"], "what": r["what"], "rank": i, "swing": r["swing"]} for i, r in enumerate(res["rows"], 1) if r["kind"] == "live"]
        reg["sensitivity"] = {"asOf": today, "step": res["step"], "designs": res["designs"]}
        json.dump(reg, open(REG, "w"), indent=1, ensure_ascii=False)
        open(REG, "a").write("\n")
        print(f"\nWrote swings and ranks to {os.path.relpath(REG, REPO)}")


if __name__ == "__main__":
    main()
