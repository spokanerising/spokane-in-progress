"""Explore more designs (issue 329, step 4), on the engine alone (golden data, fixture lots):
- it never loses a quick result: every design the quick search scored is in the wider list at the same margin;
- each physical layout is counted once, apart from its priced versions;
- every lock holds for every candidate (homes, tenure, parking);
- with no budget cap it finds the best design an exhaustive search of the same grid finds;
- it finds the tradeoff where more homes cut the margin, and a design the quick search missed;
- the same lot gives the same answer, and nothing changes the scenario it is given."""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO, HERE

ENGINE = os.path.join(REPO, "proforma", "engine.js")
GOLDEN = os.path.join(HERE, "fixtures", "proforma-golden.json")

JS = r"""
const E = require(process.argv[2]), G = require(process.argv[3]);
const out = [], check = (ok, msg) => out.push([!!ok, msg]);
const ctxOf = (L) => ({ snap: { D: G.D, market: L.market, rents: L.rents }, site: Object.assign({ P: L.P }, L.lot) });
const start = (L) => Object.assign({}, L.runs[0].sc, { ov: {} });
const sk = (sc) => JSON.stringify([sc.type, sc.tenure, sc.prog, sc.size, sc.floors, sc.units, sc.park, sc.ground || "", sc.plat || "", sc.mix || ""]);
const ok = (o) => !o.short && !o.cond;

for (const id of ["b2418", "b2318", "b2411"]) {
  const L = G.lots[id], ctx = ctxOf(L), sc0 = start(L), frozen = JSON.stringify(sc0);
  const quick = E.search(sc0, ctx), X = E.explore(sc0, ctx);
  const at = new Map(X.list.map((o) => [sk(o.scenario), o.margin]));
  check(quick.every((o) => at.get(sk(o.scenario)) === o.margin), `${id}: every quick result is kept at its margin (${quick.length} of ${X.list.length})`);
  const qb = E.pick(quick).best;
  check(X.best && X.best.margin >= qb.margin && X.quickBest.margin === qb.margin, `${id}: the best explored is at least the quick pick (${X.best.margin.toFixed(4)} vs ${qb.margin.toFixed(4)})`);
  check(X.counts.layouts === new Set(X.list.map(E.physKey)).size && X.counts.layouts <= X.counts.priced && X.counts.priced === X.list.length
    && X.counts.eligible === X.list.filter(ok).length, `${id}: ${X.counts.layouts} layouts, ${X.counts.priced} priced, ${X.counts.eligible} eligible, ${X.counts.hits} at the target`);
  check(X.counts.priced > quick.length * 3, `${id}: wider than the quick search (${X.counts.priced} vs ${quick.length})`);
  const F = X.frontier;
  check(F.every((o, i) => i === 0 || (o.units > F[i - 1].units && o.margin < F[i - 1].margin)), `${id}: the tradeoff runs from fewer homes and more profit to more homes and less (${F.length})`);
  check(F.every((o) => !E.demand(o.scenario, ctx).miss && !X.list.some((y) => ok(y) && !E.demand(y.scenario, ctx).miss && y.units >= o.units && y.margin > o.margin)), `${id}: nothing that suits local demand beats a tradeoff design on both homes and margin`);
  check(!F.length || !X.best || F.every((o) => o.margin <= X.best.margin + 1e-9), `${id}: no tradeoff row earns more than the best explored`);
  check(JSON.stringify(E.explore(sc0, ctx).counts) === JSON.stringify(X.counts) && JSON.stringify(sc0) === frozen, `${id}: the same answer twice, and the scenario unchanged`);
}

// Locks hold for every candidate.
const L = G.lots.b2418, ctx = ctxOf(L), sc0 = start(L);
const lu = E.explore(sc0, ctx, { units: 4 });
check(lu.list.length && lu.list.every((o) => o.units === 4), `locked at 4 homes: every design has 4 (${lu.list.length})`);
const lt = E.explore(sc0, ctx, { tenure: "sell" });
check(lt.list.length && lt.list.every((o) => o.tenure === "sell"), "locked to selling: every design is for sale");
const parked = Object.assign({}, sc0, { type: "walk", park: { per: 1, count: null, where: "surface" } });
const lp = E.explore(parked, ctx, { park: true });
check(lp.list.filter((o) => o.id !== "town").every((o) => JSON.stringify(o.scenario.park) === JSON.stringify(E.carryPark(parked.park, o.id))), "parking locked: the reader's parking on every design");
const free = E.explore(parked, ctx, {}), wheres = new Set(free.list.filter((o) => o.id === "walk").map((o) => o.scenario.park.where + o.scenario.park.per));
check(wheres.size >= 8, `parking unlocked: none to 2 a home, surface, garage and underground (${wheres.size} kinds)`);

// With no cap it matches an exhaustive search of the same grid: townhomes on b2418, every floor count, 50 sq. ft.
// sizes, every home count, rent and sell, every program, every townhome parking, both plats.
const big = { layouts: 1e9, variants: 1e9, refine: 0 };
const T = E.explore(sc0, ctx, { type: "town" }, { budget: big });
const t = G.D.types.find((x) => x.id === "town");
let best = -Infinity;
for (let f = t.floors[0]; f <= t.floors[1]; f++) for (let z = Math.ceil(t.size[0] / 50) * 50; z <= t.size[1]; z += 50)
  for (let u = t.units[0]; u <= t.units[1]; u++) for (const tenure of ["rent", "sell"]) for (const prog of tenure === "rent" ? E.PROGRAMS.map((g) => g.id) : ["market"])
    for (const where of E.TOWN_PARK) for (const plat of tenure === "sell" && G.D.plat ? ["lots", "condo"] : [null]) {
      const ov = Object.assign({}, sc0.ov); E.FOLLOW.forEach((k) => delete ov[k]);
      const sc = E.settle({ type: "town", tenure, prog, size: z, units: u, floors: f, ov, park: { where }, ...(plat ? { plat } : {}) }, ctx);
      if (sc.floors !== f || sc.size !== z || sc.units !== u || E.progNo(E.PROGRAMS.find((g) => g.id === prog), sc, ctx) || E.cond(sc)) continue;
      const m = E.evaluate(sc, ctx);
      if (!m.pk.short && m.margin > best) best = m.margin;
    }
check(T.best && Math.abs(T.best.margin - best) < 1e-12, `uncapped, it finds the exhaustive best (${T.best && T.best.margin.toFixed(4)} vs ${best.toFixed(4)})`);

// A design the quick search missed: fewer homes than the lot holds.
const any = ["b2418", "b2318", "b2411"].some((id) => { const c = ctxOf(G.lots[id]), s = start(G.lots[id]), q = E.pick(E.search(s, c)).best, x = E.explore(s, c).best; return x.margin > q.margin + 1e-9; });
check(any, "on at least one fixture lot it finds a better design than the quick search");

console.log(JSON.stringify(out));
"""

with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "check.js")
    open(path, "w").write(JS)
    r = subprocess.run(["node", path, ENGINE, GOLDEN], capture_output=True, text=True)
if r.returncode:
    raise AssertionError(r.stderr)
res = json.loads(r.stdout.strip().splitlines()[-1])
fails = [m for ok_, m in res if not ok_]
if fails:
    raise AssertionError(f"{len(fails)} of {len(res)} failed:\n" + "\n".join(fails))
print(f"test_proforma_explore: {len(res)} checks passed")
