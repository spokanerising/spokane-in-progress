"""Which numbers can change the Atlas's answer (issue 324, part 2).

For each of the Atlas's own figures in proforma/assumptions.json (tier "est": placeholders, settings and backups), move
it 20% down and up, one at a time (or by the row's own "range"), and redo the card's whole search and pick on the 11
lots of tools/replay.py with today's data. "flips" is how many of those lots get a clearly different winner: another
building type, or for sale instead of for rent, ahead of the old winner by at least LEAD in profit on cost. Without
that, a lot whose two best designs are a virtual tie would flip on almost anything (on Dec. 21, 2026, two did). tools/sensitivity.py ranks dollars on fixed designs; this asks what matters to a
reader, which building wins.

    python3 tools/flips.py            # print the numbers that change a winner
    python3 tools/flips.py --write    # also store "flips" on each row
    python3 tools/flips.py --check    # placeholders and backups only: say which now change a winner and didn't before;
                                      # on GitHub, comment on issue 324 (monthly, market.yml)

What it can't see: two numbers moving together, and parts of buildings these lots never pick (towers, garages below
ground). About five minutes on four cores."""
import json, os, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [REPO, os.path.join(REPO, "tools")]
import replay

REG = os.path.join(REPO, "proforma", "assumptions.json")
STEP = 0.2
LEAD = 0.01   # a point of profit on cost


def scale(x, f):
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    if isinstance(x, (int, float)):
        return round(x * f, 9)
    if isinstance(x, list):
        return [scale(v, f) for v in x]
    return {k: scale(v, f) for k, v in x.items()}


def moved(D, path, f):
    """A copy of the data with every number under a register path ("a.b[*].c[]") times f."""
    def go(x, keys):
        if not keys:
            return scale(x, f)
        if keys[0] == "*":
            return [go(v, keys[1:]) for v in x] if isinstance(x, list) else {k: go(v, keys[1:]) for k, v in x.items()}
        return {**x, keys[0]: go(x[keys[0]], keys[1:])}
    return go(D, path.replace("[]", "").replace("[*]", ".*").split("."))


def winners(D, files, lots, today):
    """{lot: [(building type, tenure, margin), ...]}: the card's pick, then its best other type or tenure; [] where nothing fits."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as t:
        json.dump(D, t)
    try:
        out = replay.engine(dict(files, proforma=t.name), lots, today)
    finally:
        os.unlink(t.name)
    return {q["key"]: [(o["type"], o["tenure"], o["margin"]) for o in (q.get("leading"), q.get("alternative")) if o] for q in out["lots"]}


def changed(was, now):
    """Whether the winner is clearly another one. The old winner, if it is now second, must trail by LEAD."""
    if not was or not now:
        return bool(was) != bool(now)
    if now[0][:2] == was[0][:2]:
        return False
    old = next((o for o in now[1:] if o[:2] == was[0][:2]), None)
    return old is None or now[0][2] - old[2] >= LEAD


def flips(rows, D, files, lots, today, pick=winners):
    """{path: lots whose winner clearly changes}."""
    base = pick(D, files, lots, today)
    def one(r):
        hit = set()
        for f in r.get("range") or (1 - STEP, 1 + STEP):
            now = pick(moved(D, r["path"], f), files, lots, today)
            hit |= {k for k in base if changed(base[k], now.get(k))}
        return r["path"], sorted(hit)
    with ThreadPoolExecutor(os.cpu_count() or 2) as ex:
        return dict(ex.map(one, rows))


def newly(rows, found):
    """Lines for numbers that change a winner now and didn't when the register was last written."""
    return [f"{r['what']} (`{r['path']}`): changes the winner on {len(found[r['path']])} of the test lots"
            for r in rows if found.get(r["path"]) and not r.get("flips")]


def main(argv):
    with open(REG, encoding="utf-8") as f:
        reg = json.load(f)
    today = date.today()
    rows = [r for r in reg["rows"] if r["tier"] == "est" and ("--check" not in argv or r["status"] != "setting")]
    files = replay.inputs(True, ())
    found = flips(rows, replay.load(files["proforma"]), files, replay.load(replay.LOTS)["lots"], today.isoformat())
    for r in sorted(rows, key=lambda r: -len(found[r["path"]])):
        if found[r["path"]]:
            print(f"{len(found[r['path']]):3} lots  {r['status']:<11} {r['what']}  [{r['path']}]")
    print(f"{sum(1 for v in found.values() if v)} of {len(rows)} change a winner")
    if "--write" in argv:
        for r in reg["rows"]:
            r.pop("flips", None)
            if r["path"] in found:
                r["flips"] = len(found[r["path"]])
        reg["flips"] = {"asOf": today.isoformat(), "step": STEP, "lead": LEAD, "lots": len(replay.load(replay.LOTS)["lots"])}
        with open(REG, "w", encoding="utf-8") as f:
            json.dump(reg, f, indent=1, ensure_ascii=False)
            f.write("\n")
    if "--check" in argv:
        new = newly(rows, found)
        print("\n".join(new) or "flips: no placeholder matters that didn't before")
        import atlas_health
        atlas_health.comment(new, today, "Placeholders that now change which building wins", "tools/flips.py",
                             "These need a real source now. `python3 tools/flips.py --write` records them.")


if __name__ == "__main__":
    main(sys.argv[1:])
