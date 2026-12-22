"""An independent check of the Atlas pro forma's math (issue 324, step 8; #320 step D leftover).

A second worksheet, written here in Python apart from proforma/engine.js, prices five buildings from the same
inputs a reader sees in Your numbers (the resolved assumptions) and the lot's facts. It works out on its own:
construction by part, site work, surface parking, sales tax, Washington's condo warranty and enclosure rules,
real estate excise tax, the month-by-month draw of equity and the construction loan, lease-up, the permanent loan,
the sale or the exit, and the investors' return. The cases:
- a fourplex to rent, refinanced once full;
- a 12-home and a 13-home condo pair on four floors (the 13th home loses the cheaper insured warranty);
- 60 walk-up apartments to rent with surface parking, refinanced;
- 40 townhomes to sell on their own lots, which lose money.
Done when totals match to $1 and returns to one basis point, and raising any cost never raises profit
(checked through the engine itself, one cost at a time).

Covers market-rate buildings with no retail, no tax credits and no MFTE, on lots with nothing standing: the
programs and the improved-lot paths have their own hand-worked tests in test_proforma_engine.py."""
import json, math, os, subprocess, sys, tempfile
from datetime import date
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO, HERE

TODAY = "2026-12-15"
D = json.load(open(os.path.join(REPO, "data", "proforma.json")))
G = json.load(open(os.path.join(HERE, "fixtures", "proforma-golden.json")))

# The engine's side: each case settled on its lot, the reader's numbers it resolves, and its answers.
JS = r"""
const E = require(process.argv[2]), RAW = require(process.argv[3]), G = require(process.argv[4]), today = process.argv[5];
const rates = { sofr: 0.0418, sofrOn: "2026-12-10", t10: 0.0412, t10On: "2026-12-09" };
const ctxOf = (id) => { const L = G.lots[id], snap = E.snapshot({ proforma: RAW, rates, market: L.market, benefits: null }, today); return { snap, site: Object.assign({ P: L.P }, L.lot) }; };
const CASES = [
  ["fourplex to rent", "b2418", { type: "four", tenure: "rent", prog: "market", size: 950, units: 4, floors: 2, ov: {} }],
  ["12 condos", "b2411", { type: "walk", tenure: "sell", prog: "market", size: 900, units: 12, floors: 4, ov: {} }],
  ["13 condos", "b2411", { type: "walk", tenure: "sell", prog: "market", size: 900, units: 13, floors: 4, ov: {} }],
  ["walk-ups to rent, refinanced", "b2411", { type: "walk", tenure: "rent", prog: "market", size: 720, units: 60, floors: 4, ov: {}, park: { where: "surface", per: 0.5 } }],
  ["townhomes that lose money", "b2318", { type: "town", tenure: "sell", prog: "market", size: 1000, units: 40, floors: 3, ov: { saleHome: 250000 } }],
];
const KEYS = ["tdc", "hard", "soft", "fees", "stax", "legal", "park", "interest", "holding", "value", "sales", "worth", "profit", "margin", "irr", "eqIn", "back", "peakLoan", "short", "noi"];
const out = { cases: [], mono: [] };
for (const [name, id, sc0] of CASES) {
  const ctx = ctxOf(id), sc = E.settle(sc0, ctx), a = E.assumptions(sc, ctx), m = E.evaluate(sc, ctx);
  const pick = {}; KEYS.forEach((k) => { pick[k] = m[k]; });
  pick.refi = m.refi ? { amount: m.refi.amount, gap: m.refi.gap } : null;
  pick.warranty = m.wa ? m.wa.warranty : null; pick.enclosure = m.wa ? m.wa.enclosure : null;
  pick.site = m.site ? m.site.total : 0; pick.build = m.build ? m.build.total : null; pick.parkHave = m.pk.have;
  out.cases.push({ name, sc, a, P: G.lots[id].P, lot: G.lots[id].lot, m: pick });
  // Raising any cost never raises profit: each cost the reader can type, 10% higher, the rest held.
  const COSTS = ["land", "cost", "soft", "permits", "tif", "hookups", "rate", "perm", "tax", "sellCost", "salesTax", "condoSetup", "enclosure", "quote", "platCost",
    "dens", "bStart", "bBldg", "bKitchen", "bBath", "bSystems", "bWall", "bRoof", "bRest", "siteSurvey", "siteSurveyHome", "siteStorm", "siteExtra", "parkSurface",
    "opMgmt", "opWsg", "opRepairs", "opTurnCost", "opIns", "opElecFixed", "opElecHome", "opStorm", "opAdmin", "opLand", "opReserve", "permClose", "vac", "cap", "exit", "predev", "build", "lease"];   // costs, and what works like one
  for (const k of COSTS) {
    if (!(k in a) || a[k] == null) continue;
    const small = a[k] < 1 && !["predev", "build", "lease"].includes(k);   // a rate or share
    const up = a[k] ? a[k] * 0.1 : small ? 0.01 : 50000, step = ["predev", "build", "lease"].includes(k) ? Math.max(1, up) : up;
    const hi = E.evaluate(Object.assign({}, sc, { ov: Object.assign({}, sc.ov, { [k]: a[k] + step }) }), ctx);
    out.mono.push([name, k, m.profit, hi.profit]);
  }
}
console.log(JSON.stringify(out));
"""


def engine():
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(JS)
    try:
        r = subprocess.run(["node", f.name, os.path.join(REPO, "proforma", "engine.js"), os.path.join(REPO, "data", "proforma.json"),
                            os.path.join(HERE, "fixtures", "proforma-golden.json"), TODAY], capture_output=True, text=True, timeout=120)
    finally:
        os.unlink(f.name)
    if r.returncode:
        raise SystemExit(r.stderr)
    return json.loads(r.stdout)


# ---- the worksheet --------------------------------------------------------------------------------------
def rnd(x):   # a whole number, halves up (as a spreadsheet's ROUND does for positive numbers)
    return math.floor(x + 0.5)


def add_months(iso, n):
    y, m, d = map(int, iso.split("-"))
    m0 = y * 12 + (m - 1) + n
    return date(m0 // 12, m0 % 12 + 1, d).isoformat()


def building_shape(t, units, size, floors, eff):
    """Floor area, footprint, outside wall area and number of buildings for a design."""
    B, P = D["build"], D["build"]["types"][t]
    gfa = units * size / eff
    foot = gfa / max(1, floors)
    if t == "town":   # rows of up to townRow homes, townDepth deep, sharing side walls
        rows, wide, per, left = max(1, math.ceil(units / B["townRow"])), size / max(1, floors) / B["townDepth"], 0, units
        for _ in range(rows):
            per += 2 * (min(B["townRow"], left) * wide + B["townDepth"])
            left -= B["townRow"]
        return gfa, foot, per * floors * B["floorH"], rows
    w = math.sqrt(foot / P["aspect"])
    return gfa, foot, 2 * (w + w * P["aspect"]) * floors * B["floorH"], 1


def bed_mix(units, size):
    """Homes by bedrooms (studio, 1, 2, 3) when the reader set no mix: the two bedroom counts whose usual sizes
    bracket the average size, weighted so the floor area adds up, split into whole homes by largest remainder."""
    S = D["bedrooms"]["sizes"]
    s = min(max(size, S[0]), S[3])
    i = 0 if s <= S[1] else 1 if s <= S[2] else 2
    f = (s - S[i]) / (S[i + 1] - S[i])
    share = [0.0] * 4
    share[i], share[i + 1] = 1 - f, f
    raw = [x * units for x in share]
    homes = [math.floor(x) for x in raw]
    order = sorted(range(4), key=lambda j: (-(raw[j] - homes[j] + (1e-9 if share[j] > 0 else 0)), j))
    for j in order[:units - sum(homes)]:
        homes[j] += 1
    return homes


def waRules(sell, town, platted, units, stories, created):
    """RCW 64.90.675(4) (insured warranty) and RCW 64.55.010 (building enclosure), as they read on `created`."""
    K, warranty = D["condo"], None
    small = units <= K["maxUnits"]
    if sell and not platted:
        if created < K["insuredFrom"]:
            warranty = "review"
        else:
            a = small and (stories <= 2 or town)   # (a): two stories or fewer, or not stacked (no parking story in these cases)
            four = created >= K["fourStoryFrom"] and small and stories <= 4
            warranty = "insured" if a or four else "implied"
    exempt = units <= 2 or (town and platted) or (not sell) or (small and stories <= 2)
    return warranty, not exempt


def reet(price, on):
    T = D["taxes"]
    table = [r for r in T["reet"] if r["from"] <= on][-1]
    tax, lo = 0.0, 0.0
    for hi, r in table["brackets"]:
        top = math.inf if hi is None else hi
        if price > lo:
            tax += (min(price, top) - lo) * r
        lo = top
    return tax + price * T["reetLocal"]


def annual_irr(flows):
    """Monthly internal rate of return by Newton's method from a bracket, as a yearly rate; None if no sign change."""
    def npv(r):
        return sum(f / (1 + r) ** i for i, f in enumerate(flows))
    lo, hi = -0.5, 0.2
    if npv(lo) * npv(hi) > 0:
        return None
    r = 0.005
    for _ in range(200):
        f, df = npv(r), sum(-i * fl / (1 + r) ** (i + 1) for i, fl in enumerate(flows))
        nr = r - f / df if df else r
        if not (lo < nr < hi):
            nr = (lo + hi) / 2
        if npv(lo) * npv(nr) <= 0:
            hi = nr
        else:
            lo = nr
        if abs(nr - r) < 1e-13:
            break
        r = nr
    return (1 + r) ** 12 - 1


def worksheet(case):
    sc, a, P = case["sc"], case["a"], case["P"]
    t = next(x for x in D["types"] if x["id"] == sc["type"])
    rent, units, town = sc["tenure"] == "rent", sc["units"], sc["type"] == "town"
    assert sc.get("prog", "market") == "market" and not sc.get("ground"), "the worksheet prices market-rate buildings without retail"
    out = {}

    # Construction by part: every part scaled by the reader's cost a sq. ft. against the type's.
    gfa, foot, wall, bldgs = building_shape(sc["type"], units, sc["size"], sc["floors"], t["eff"])
    k = a["cost"] / t["cost"]
    baths = sum(n * b for n, b in zip(bed_mix(units, sc["size"]), D["build"]["baths"]))
    build = k * (a["bStart"] + a["bBldg"] * bldgs + (a["bKitchen"] + a.get("bSystems", 0)) * units + a["bBath"] * baths + (a["bWall"] * wall + a["bRoof"] * foot + a["bRest"] * gfa) * a.get("dens", 1))   # density: structure only (issue 381)

    # Parking on the surface: what fits on the land the building and the open space leave.
    have, paved = 0, 0
    pk = sc.get("park")
    if pk and pk["where"] == "surface":
        want = math.ceil(round(pk["per"] * units * 1e6) / 1e6)
        K = D["parking"]
        free = max(0, P["lotSqFt"] - P["lotSqFt"] * K["openShare"] - foot)
        # Accessible spaces (issue 329): 2%, at least one, one in six van-sized, each wider than an ordinary space.
        A = K["accessible"]
        def extra(n):
            if not n or units < A["fromHomes"] or sc["type"] == "town":
                return 0
            acc = max(1, math.ceil(n * A["share"] - 1e-9)); van = math.ceil(acc / A["vanEvery"])
            return math.ceil(((acc - van) * (A["carFt"] - A["stallFt"]) + van * (A["vanFt"] - A["stallFt"])) / A["stallFt"] - 1e-9)
        raw = math.floor(free / K["sqFt"]["surface"])
        fit = max([h for h in range(raw + 1) if h + extra(h) <= raw] or [0])
        have = min(want, fit)
        paved = (have + extra(have)) * K["sqFt"]["surface"]
    park = have * a["parkSurface"]

    # Site prep: survey always; grading, water and sewer, and the sidewalk only where the map measured them.
    S = D["site"]
    site = a["siteSurvey"] + a["siteSurveyHome"] * units + (foot + paved) * a["siteStorm"] + a.get("siteExtra", 0)
    if P.get("groundFallFt") is not None:
        site += foot * a["siteGrade"] * max(0, P["groundFallFt"] - S["flatFt"])
    for w in ("water", "sewer"):
        d = P.get(f"{w}MainFt")
        if d is not None:
            site += (min(d, S["farFt"]) + S["toBuilding"]) * a["siteService"] * bldgs + max(0, d - S["farFt"]) * a["siteExtend"]
    if P.get("sidewalkGapFt") is not None:
        site += P["sidewalkGapFt"] * a["siteSidewalk"]

    hard = build + site
    soft = (hard + park) * a["soft"]
    stax = (hard + park) * a["salesTax"]

    # Months: planning (plus the plat for townhomes on their own lots), building, then leasing or selling.
    platted = town and not rent and sc.get("plat") != "condo"
    P0 = max(1, rnd(a["predev"]) + (rnd(a["platMonths"]) if platted else 0))
    C, L = max(1, rnd(a["build"])), max(1, rnd(a["lease"]))
    done = P0 + C
    warranty, enclosure = waRules(not rent, town, platted, units, sc["floors"], add_months(TODAY, done))
    legal = (a["condoSetup"] if warranty else 0) + (a["enclosure"] if enclosure else 0) + a.get("quote", 0) + (a["platCost"] if platted else 0)
    fees = a["tif"] + a["hookups"] + a["permits"] + legal + stax
    land = a["land"]
    budget = land + hard + park + soft + fees
    hold = max(1, rnd(a["hold"]))
    months = done + L + (hold * 12 if rent else 0)

    # Income: a rental's operating statement, or each home's sale net of costs and excise tax.
    value = sales = noi = 0
    reserve = 0
    if rent:
        collected = units * a["rentHome"] * 12 * (1 - a["vac"]) + have * a["parkFee"] * 12 * (1 - a["vac"]) * a.get("parkTake", 1)
        kS = a.get("opScale", 1)
        open_ = P["lotSqFt"] - foot - paved
        ops = kS * (collected * a["opMgmt"] + (a["opWsg"] * units if a.get("wsgBy") != "tenant" else 0) + a["opRepairs"] * units + a["opTurnRate"] * a["opTurnCost"] * units
                    + a["opIns"] * (build + park) + a["opElecFixed"] + (a["opElecHome"] * units if a.get("elecBy") != "tenant" else 0)
                    + a["opAdmin"] + a["opLand"] * max(0, open_) + a.get("opStorm", 0) * (foot + paved) / 43560)   # stormwater: per acre of roof and paving
        reserve = a["opReserve"] * units
        noi = (collected - ops) / (1 + a["tax"] / a["cap"])   # the tax is on the value, and the value on the income
        value = noi / a["cap"]
    else:
        price = a["saleHome"]
        sales = units * (price * (1 - a["sellCost"]) - reet(price, add_months(TODAY, done + L)))

    # Cash, month by month: land at closing; design spread over planning (40%); the rest spread over building.
    spend = [0.0] * (months + 1)
    spend[0] += land
    for mo in range(1, P0 + 1):
        spend[mo] += soft * 0.4 / P0
    for mo in range(P0 + 1, done + 1):
        spend[mo] += (hard + park + soft * 0.6 + fees) / C
    eq_need = budget * (1 - a["ltc"])
    eq_in = loan = interest = holding = spent = peak = short = 0.0
    flows = [0.0] * (months + 1)
    refi = None

    def invest(mo, v):
        nonlocal eq_in
        eq_in += v
        flows[mo] -= v
    for mo in range(months + 1):
        need = spend[mo]
        if mo <= done:   # property tax on the land until the building is done
            holding += land * a["tax"] / 12
            need += land * a["tax"] / 12
        if not rent or mo <= done + L:   # the construction loan's interest is borrowed too
            i = loan * a["rate"] / 12
            interest += i
            need += i
        spent += need
        equity = min(need, max(0, eq_need - eq_in))   # investors first, up to their share
        borrow = min(need - equity, max(0, a["ltc"] * spent - loan))   # the lender never past its share of cost
        invest(mo, need - borrow)
        loan += borrow
        if rent and mo > done:
            n = noi * (1 + a["growth"]) ** max(0, (mo - done - L) / 12) * min(1, (mo - done) / L) / 12
            if mo > done + L:
                i = loan * a["perm"] / 12
                pay = min(loan + i, refi["pay"])
                loan = max(0, loan + i - pay)
                flows[mo] += n - pay - reserve / 12
            else:
                pay = min(loan, n)
                loan -= pay
                flows[mo] += n - pay
            if mo == done + L:   # full: the permanent loan, sized by value and by rent, repays construction
                r, yrs = a["perm"] / 12, a["permYears"]
                kc = 12 * r / (1 - (1 + r) ** (-yrs * 12))
                qual = noi - reserve
                most = max(0, min(value * a["permLtv"], qual / (a["permDscr"] * kc) if qual > 0 else 0))
                amount = min(most, loan / (1 - a["permClose"]))
                gap = max(0, loan + a["permClose"] * amount - amount)
                if gap > 0:
                    invest(mo, gap)
                loan = amount
                refi = {"amount": amount, "gap": gap, "pay": amount * kc / 12}
        if not rent and mo > done:   # sales repay the loan first
            s = sales / L
            pay = min(loan, s)
            loan -= pay
            flows[mo] += s - pay
        peak = max(peak, loan)
    if rent:
        exit_ = noi * (1 + a["growth"]) ** hold / (a["cap"] + a["exit"])
        flows[months] += exit_ * 0.98 - reet(exit_, add_months(TODAY, months)) - loan
    elif loan > 0:
        short = loan
        invest(months, loan)
    tdc = budget + interest + holding
    worth = value if rent else sales
    back = sum(f for i, f in enumerate(flows) if f > 0 or i > done + L)
    out.update(tdc=tdc, hard=hard, soft=soft, fees=fees, stax=stax, legal=legal, park=park, interest=interest, holding=holding, value=value,
               sales=sales, worth=worth, profit=worth - tdc, margin=(worth - tdc) / tdc, irr=annual_irr(flows), eqIn=eq_in, back=back,
               peakLoan=peak, short=short, noi=noi, refi=refi and {"amount": refi["amount"], "gap": refi["gap"]}, warranty=warranty,
               enclosure=enclosure, site=site, build=build, parkHave=have)
    return out


ok = 0


def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1


R = engine()
DOLLARS = ["tdc", "hard", "soft", "fees", "stax", "legal", "park", "interest", "holding", "value", "sales", "worth", "profit", "eqIn", "back",
           "peakLoan", "short", "noi", "site", "build"]
by = {}
for c in R["cases"]:
    w, m = worksheet(c), c["m"]
    by[c["name"]] = (w, m)
    for k in DOLLARS:
        check(abs(w[k] - m[k]) <= 1, f"{c['name']}: {k} {w[k]:,.2f} by hand, {m[k]:,.2f} in the Atlas")
    check(abs(w["margin"] - m["margin"]) <= 1e-4, f"{c['name']}: margin {w['margin']} vs {m['margin']}")
    check((w["irr"] is None) == (m["irr"] is None) and (w["irr"] is None or abs(w["irr"] - m["irr"]) <= 1e-4), f"{c['name']}: return {w['irr']} vs {m['irr']}")
    check((w["warranty"], w["enclosure"], w["parkHave"]) == (m["warranty"], m["enclosure"], m["parkHave"]), f"{c['name']}: condo rules and parking {w['warranty'], w['enclosure'], w['parkHave']} vs {m['warranty'], m['enclosure'], m['parkHave']}")
    if w["refi"] or m["refi"]:
        check(abs(w["refi"]["amount"] - m["refi"]["amount"]) <= 1 and abs(w["refi"]["gap"] - m["refi"]["gap"]) <= 1, f"{c['name']}: permanent loan {w['refi']} vs {m['refi']}")

# The cases cover what they say.
four, c12, c13, walk, town = (by[n][0] for n in ("fourplex to rent", "12 condos", "13 condos", "walk-ups to rent, refinanced", "townhomes that lose money"))
check(four["refi"] and walk["refi"] and walk["parkHave"] > 0, "both rentals refinance; the walk-ups park on the surface")
check(c12["warranty"] == "insured" and c12["enclosure"] and c13["warranty"] == "implied" and c13["enclosure"], f"the 13th condo changes the law: {c12['warranty'], c12['enclosure']} vs {c13['warranty'], c13['enclosure']}")
check(c13["legal"] > c12["legal"], "and costs more in legal and inspection")
check(town["profit"] < 0 and town["short"] >= 0, f"the townhomes lose money: {town['profit']:,.0f}")

# Raising a cost never raises profit.
bad = [f"{n} {k}: {lo:,.0f} -> {hi:,.0f}" for n, k, lo, hi in R["mono"] if hi > lo + 0.01]
check(len(R["mono"]) > 150 and not bad, f"raising a cost never raises profit ({len(R['mono'])} tried): {bad[:5]}")
print(f"ok: {ok} checks")
