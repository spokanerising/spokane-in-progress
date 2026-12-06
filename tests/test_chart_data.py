"""The chart builder's counting engine (issue 217, phase 0, chartdata.js).

Its constants match stats.js; its counts match projects.json's totals (the
header and Stats) and the same counts done here in Python; houses and ADUs
count only as homes and drop out, with a note, where a variable can't place
them; filters, dates, sorting, limits and the Not known row; medians and the
60% coverage rule; small numbers flagged; incentives and areas counted in
each; and which chart types fit which settings."""
import os, statistics, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

site, data = make_site(with_facts=True)
P = data["projects"]
H = __import__("json").load(open(os.path.join(site, "houses.json")))["homes"] if os.path.exists(os.path.join(site, "houses.json")) else []
T = data.get("totals") or {}
units = lambda p: p["units"] if (p.get("units") or 0) > 0 else 0
first = lambda p: min([x["opened"] for x in p.get("permits") or [] if x.get("opened")] or [""])

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    pg.goto(f"{SITE}/stats")
    pg.wait_for_selector("#chart-hood .bars__row, #chart-hood svg, #chart-hood figcaption, #chart-hood *", state="attached")
    pg.add_script_tag(url=f"{SITE}/chartdata.js")
    pg.wait_for_function("window.ChartData && typeof STAGE_ORDER !== 'undefined'")
    pg.evaluate("""async () => {
      window.P = (await (await fetch('projects.json')).json()).projects;
      const h = await fetch('houses.json'); window.H = h.ok ? (await h.json()).homes : [];
    }""")
    X = lambda opts: pg.evaluate("o => ChartData.crosstab(P, H, o)", opts)
    rowmap = lambda res: {r["key"]: r for r in res["rows"]}

    # 1. In step with stats.js.
    for name in ["STAGE_ORDER", "MIDDLE_TYPES", "OTHER_TYPES", "UNKNOWN_TYPE", "ZONE_GROUPS"]:
        check(pg.evaluate(f"JSON.stringify(ChartData.{name}) === JSON.stringify({name})"), f"{name} matches stats.js")
    check(pg.evaluate("JSON.stringify(ChartData.SIZES.map(s => s.label)) === JSON.stringify(SIZES.map(s => s.label).filter(l => l !== 'Size not reported'))"), "size bands match stats.js")
    check(pg.evaluate("STAGE_ORDER.every(s => ChartData.VARIABLES.stage.name(s) === stageName(s))"), "stage names read as on Stats")
    check(pg.evaluate("P.every(p => ChartData.firstFiled(p) === firstFiled(p))"), "first filing date as on Stats")

    # 2. Stages: the header's totals, houses on and off; projects.
    city = T["city"]
    res = X({"by": "stage"})
    got = rowmap(res)
    for s, v in city.items():
        check((got[s]["value"] if s in got else 0) == v["homes"], f"{s}: homes with houses = header ({v['homes']})")
    check(res["total"]["value"] == sum(v["homes"] for v in city.values()), "total homes = header")
    check(res["notes"]["houses"] == len(H), "every house and ADU counted once")
    got = rowmap(X({"by": "stage", "houses": False}))
    check(all((got[s]["value"] if s in got else 0) == v["projectHomes"] for s, v in city.items()), "houses off: project homes only")
    res = X({"by": "stage", "measure": "projects"})
    got = rowmap(res)
    check(all((got[s]["value"] if s in got else 0) == v["projects"] for s, v in city.items()), "projects by stage = header")
    check(res["notes"]["houses"] == 0 and res["total"]["value"] == len(P), "houses are never projects")
    check(X({"by": "stage"})["notes"]["noValue"] == T.get("unknownUnits", sum(1 for p in P if not units(p))), "projects with no unit count noted")
    check([r["key"] for r in X({"by": "stage", "measure": "projects"})["rows"]] == [s for s in city if any(p["status"] == s for p in P)], "stages in their natural order")

    # 3. Crosstabs: neighborhood × stage and district × stage = the header's tables.
    for by, key in (("hood", "hoods"), ("district", "districts")):
        res = X({"by": by, "split": "stage"})
        for r in res["rows"]:
            if r["unknown"]:
                continue
            want = T[key][r["key"]]
            for c in r["cells"]:
                check(c["value"] == want[c["key"]]["homes"], f"{by} {r['key']} × {c['key']}: {c['value']} vs {want[c['key']]['homes']}")
            check(r["value"] == sum(v["homes"] for v in want.values()), f"{by} {r['key']} row total")
    check(all(r["label"].startswith("District ") for r in X({"by": "district"})["rows"] if not r["unknown"]), "districts read 'District N'")

    # 4. The other variables, counted here the same way.
    def same(by, keyf, msg, measure="projects", houses=False):
        res = X({"by": by, "measure": measure, "houses": houses})
        want = Counter()
        for p in P:
            k = keyf(p)
            for x in (k if isinstance(k, list) else [k]):
                want[x if x is not None else "__unknown"] += 1 if measure == "projects" else units(p)
        got = {r["key"]: r["value"] for r in res["rows"]}
        check(got == dict(want), f"{msg}: {got} vs {dict(want)}")
        return res
    same("type", lambda p: p.get("buildingType") or "Not yet known", "building type")
    same("type", lambda p: p.get("buildingType") or "Not yet known", "building type, homes", measure="homes")
    same("zone", lambda p: (p.get("zoneGroup") or "Other") if p.get("zoneBase") else None, "zoning (zoned projects as on Stats; the rest Not known)")
    def size(p):
        u = units(p)
        return None if not u else "1 new home" if u == 1 else "2–4 homes" if u <= 4 else "5–19 homes" if u <= 19 else "20–99 homes" if u <= 99 else "100 or more homes"
    same("size", size, "project size")
    def band(p):
        m = p.get("transitMiles")
        if not isinstance(m, (int, float)): return None
        return "Within ¼ mile" if m <= .25 else "¼ to ½ mile" if m <= .5 else "½ to 1 mile" if m <= 1 else "More than 1 mile"
    same("transit", band, "distance to frequent transit")
    names = {"mfte": "MFTE", "p2p": "Parking 2 People", "conversion": "Commercial Conversion"}
    def inc(p):
        got = sorted({names[e["program"]] for e in p.get("incentives") or [] if e and e.get("status") != "applied" and e.get("program") in names})
        return got or ["None"]
    res = same("incentive", inc, "incentives (approvals only)")
    check(res["notes"]["multi"], "incentives flagged as multi")
    check(sum(r["value"] for r in res["rows"]) >= res["total"]["value"] == len(P), "a project counts once in the total, in each incentive it holds")
    def area(p):
        got = [k for k, t in (("Opportunity Zone", p.get("oz2") is True), ("Qualified Census Tract", p.get("qct") is True),
               ("Local historic district", bool(p.get("historicDistrict"))), ("MFTE Targeted Investment Area", p.get("mfteArea") == "STIA"),
               ("MFTE Affordable Housing Emphasis Area", p.get("mfteArea") == "AHEA")) if t]
        return got or ["None of these"]
    same("area", area, "designated areas")
    q = lambda p: f"{first(p)[:4]}-Q{(int(first(p)[5:7]) - 1) // 3 + 1}" if first(p) else None
    res = X({"by": "quarter", "measure": "projects"})
    want = Counter(q(p) or "__unknown" for p in P)
    got = {r["key"]: r["value"] for r in res["rows"]}
    check(all(got.get(k, 0) == v for k, v in want.items()), "projects by quarter filed")
    ks = [r["key"] for r in res["rows"] if not r["unknown"]]
    check(ks == sorted(ks) and len(ks) == len(set(ks)), "quarters in order")
    yq = lambda k: int(k[:4]) * 4 + int(k[6]) - 1
    check(all(yq(b2) - yq(a) == 1 for a, b2 in zip(ks, ks[1:])), "every quarter from first to last, empty ones too")
    check(all(r["value"] == 0 for r in res["rows"] if r["key"] not in want), "empty quarters count zero")
    check(res["rows"][0]["label"].startswith("Q"), f"quarters read 'Q3 2025': {res['rows'][0]['label']}")

    # 5. Houses and ADUs: one home each, by their own stage, place and kind; left out, with a note, where they can't be placed.
    if H:
        res = X({"by": "type"})
        got = rowmap(res)
        check(got.get("House built on its own", {}).get("value", 0) == sum(1 for h in H if h["kind"] != "adu"), "houses get their own building type")
        check(got["ADU"]["value"] == sum(1 for h in H if h["kind"] == "adu") + sum(units(p) for p in P if p.get("buildingType") == "ADU"), "lone ADUs count as ADUs")
        for v in ("size", "area"):
            res = X({"by": v})
            check(res["notes"]["housesLeftOut"] == len(H) and res["notes"]["houses"] == 0, f"{v}: houses left out and noted")
        res = X({"by": "stage", "split": "size"})
        check(res["notes"]["housesLeftOut"] == len(H), "a split houses can't take leaves them out")
        res = X({"by": "stage", "filters": {"area": ["Opportunity Zone"]}})
        check(res["notes"]["housesLeftOut"] == len(H), "so does a filter")
        check(X({"by": "hood"})["notes"]["housesLeftOut"] == 0, "neighborhoods place houses")

    # 6. Filters, dates, sorting, limits, Not known.
    pipe = ["Applied", "Approved", "Under Construction"]
    res = X({"by": "hood", "filters": {"stage": pipe}})
    check(res["total"]["value"] == sum(city[s]["homes"] for s in pipe), "a stage filter keeps those stages' homes")
    check(all(c not in rowmap(X({"by": "stage", "filters": {"stage": pipe}})) for c in ("Pre-Application", "Complete", "Stalled")), "filtered stages gone")
    t1 = X({"by": "type", "measure": "projects", "filters": {"stage": ["Applied"], "district": ["1"]}})["total"]["value"]
    check(t1 == sum(1 for p in P if p["status"] == "Applied" and str(p.get("councilDistrict")) == "1"), "two filters combine")
    dates = sorted(first(p) for p in P if first(p))
    mid = dates[len(dates) // 2]
    res = X({"by": "stage", "measure": "projects", "from": mid})
    check(res["total"]["value"] == sum(1 for p in P if first(p) and first(p) >= mid), "from date")
    res = X({"by": "stage", "measure": "projects", "from": dates[0], "to": mid})
    check(res["total"]["value"] == sum(1 for p in P if first(p) and dates[0] <= first(p) <= mid), "date range, inclusive")
    res = X({"by": "hood", "limit": 3})
    real = [r for r in res["rows"] if not r["unknown"]]
    check(len(real) <= 3 and [r["value"] for r in real] == sorted([r["value"] for r in real], reverse=True), "top 3, largest first")
    check(res["total"]["value"] == X({"by": "hood"})["total"]["value"], "the total covers rows a limit hides")
    res = X({"by": "hood", "sort": "label"})
    labels = [r["label"] for r in res["rows"] if not r["unknown"]]
    check(labels == sorted(labels), "A–Z")
    res = X({"by": "zone", "measure": "projects"})
    check(not any(r["unknown"] for r in res["rows"][:-1]), "Not known always last")
    unk = [r for r in res["rows"] if r["unknown"]]
    check(not unk or unk[0]["label"] == "Not known", "Not known labeled")
    if any(not units(p) for p in P):
        check(X({"by": "size", "measure": "projects"})["rows"][-1]["label"] == "Size not reported", "size's Not known row reads 'Size not reported'")

    # 7. Medians and coverage.
    res = X({"by": "stage", "measure": "medianHomes"})
    vals = [units(p) for p in P if units(p)]
    check(res["total"]["value"] == statistics.median(vals), "median homes per project")
    check(abs(res["coverage"] - len(vals) / len(P)) < 1e-9 and not res["blocked"], "coverage = share with a unit count")
    for r in res["rows"]:
        vs = [units(p) for p in P if p["status"] == r["key"] and units(p)]
        check(r["value"] == (statistics.median(vs) if vs else None) and r["n"] == len(vs), f"median for {r['key']}")
    check(res["notes"]["houses"] == 0, "medians leave houses out")
    res = pg.evaluate("""() => { const p = P.map(x => ({...x, stories: null})); p[0].stories = 3; return ChartData.crosstab(p, H, {by: 'stage', measure: 'medianStories'}); }""")
    check(res["blocked"] and res["coverage"] < 0.6, "a median from too few projects is blocked")
    st = [p["stories"] for p in P if (p.get("stories") or 0) > 0]
    res = X({"by": "stage", "measure": "medianStories"})
    check(res["blocked"] == (len(st) / len(P) < 0.6), "stories blocked only under 60% coverage")

    # 8. Small numbers.
    res = X({"by": "hood", "split": "stage", "measure": "projects"})
    for r in res["rows"]:
        check(r["thin"] == (0 < r["n"] < 3), f"{r['label']}: thin flag")
        for c in r["cells"]:
            check(c["thin"] == (0 < c["n"] < 3), f"{r['label']} × {c['label']}: thin flag")
    check(res["notes"]["thin"] == any(r["thin"] or any(c["thin"] for c in r["cells"]) for r in res["rows"]), "notes.thin")

    # 9. Chart types.
    fits = lambda t, o: pg.evaluate("([t, o]) => ChartData.fits(t, ChartData.crosstab(P, H, o))", [t, o])
    sug = lambda o: pg.evaluate("o => ChartData.suggest(ChartData.crosstab(P, H, o))", o)
    check(fits("bars", {"by": "hood"})["ok"] and not fits("bars", {"by": "hood", "split": "stage"})["ok"], "bars: no split")
    check(fits("stacked", {"by": "hood", "split": "stage"})["ok"] and not fits("stacked", {"by": "hood"})["ok"], "stacked needs a split")
    check(not fits("stacked", {"by": "hood", "split": "stage", "measure": "medianHomes"})["ok"], "medians don't stack")
    check(not fits("stacked100", {"by": "hood", "split": "incentive"})["ok"], "multi splits don't stack")
    check(fits("multiples", {"by": "hood", "split": "incentive"})["ok"], "multi splits as small multiples")
    check(not fits("multiples", {"by": "stage", "split": "hood"})["ok"], "too many panels")
    check(fits("waffle", {"by": "district"})["ok"] and not fits("waffle", {"by": "hood"})["ok"], "waffle: six or fewer")
    check(not fits("waffle", {"by": "district", "measure": "medianHomes"})["ok"] and not fits("waffle", {"by": "incentive"})["ok"], "waffle: shares of a whole only")
    check(fits("time", {"by": "quarter"})["ok"] and not fits("time", {"by": "hood"})["ok"], "over time needs quarter filed")
    check(fits("table", {"by": "hood"})["ok"] and fits("heatmap", {"by": "hood", "split": "type"})["ok"] and not fits("heatmap", {"by": "hood"})["ok"], "table always; heatmap with a split")
    check(fits("map", {"by": "hood"})["ok"] and fits("map", {"by": "district", "measure": "medianHomes"})["ok"], "map: neighborhoods or districts")
    check(not fits("map", {"by": "stage"})["ok"] and not fits("map", {"by": "hood", "split": "stage"})["ok"], "map: no other breakdown, no split")
    w = fits("time", {"by": "hood"})
    check(w["why"] == "Needs quarter filed as the breakdown.", "a reason for each greyed-out type")
    check(sug({"by": "hood"}) == "bars" and sug({"by": "quarter"}) == "time" and sug({"by": "district", "split": "stage"}) == "stacked", "suggestions")
    check(sug({"by": "hood", "split": "type"}) == "heatmap", "big crosstabs suggest a heatmap")
    check(sug({"by": "stage", "split": "incentive"}) == "multiples", "multi splits suggest small multiples")

    # 10. Mistakes are loud.
    for bad in ({"by": "nope"}, {"by": "hood", "split": "hood"}, {"by": "hood", "measure": "nope"}, {"by": "hood", "filters": {"nope": ["x"]}}):
        check(pg.evaluate("o => { try { ChartData.crosstab(P, H, o); return false } catch (e) { return true } }", bad), f"refused: {bad}")

    check(not errors, f"no script errors: {errors}")
    b.close()

print(f"{ok} checks passed")
