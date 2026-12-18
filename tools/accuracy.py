"""Session 5. python3 tools/accuracy.py [--records] from repo root, JSON to stdout.
No refresh or writes. --records also joins cached city filings to capacity tiles.
Frozen contrasts: UW trailing four published quarters vs last, adaptive vs
fixed outer-radius matched median, Session 4 tier order vs card margin.
All inspections are regressions. No default changes or parameter fitting.
"""
import argparse
import calendar
import json
import math
import random
import subprocess
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from statistics import median

import replay

ROOT = Path(replay.REPO)
RULES = replay.load(ROOT / "proforma/scoring.json")
STABILITY = RULES["stability"]
TODAY = date.fromisoformat(replay.TODAY)


def day(s):
    try:
        return date.fromisoformat(s)
    except (ValueError, TypeError):
        return None


def years(d, n):
    return d.replace(year=d.year+n, day=min(d.day, calendar.monthrange(d.year+n, d.month)[1]))


def order(rows):
    yes = [v for went, v in rows if went]
    no = [v for went, v in rows if not went]
    if yes and no:
        return sum((x > y) + .5 * (x == y) for x in yes for y in no) / (len(yes)*len(no))


def interval(rows, metric):
    """One draw per development, keeping both predictions and all its homes together."""
    groups = defaultdict(list)
    for r in rows:
        groups[r["project"]].append(r)
    out = dict(developments=len(groups), valid=0, middle95=None)
    if len(groups) < 2:
        return out
    rng = random.Random(STABILITY["seed"])
    blocks = list(groups.values())
    diffs = []
    for _ in range(STABILITY["resamples"]):
        sample = [r for group in rng.choices(blocks, k=len(blocks)) for r in group]
        a, b = (metric(sample, key) for key in ("old", "new"))
        if a is not None and b is not None:
            diffs.append(b-a)
    out["valid"] = len(diffs)
    if diffs:
        diffs.sort()
        out["middle95"] = [diffs[round(p*(len(diffs)-1))] for p in (.025, .975)]
    return out


def mdape(rows, key):
    return median(100*abs(r[key]-r["actual"])/r["actual"] for r in rows)


def errors(rows, key):
    if not rows:
        return None
    delta = [r[key]-r["actual"] for r in rows]
    return dict(medianAbsoluteDollars=median(map(abs, delta)), mdapePct=mdape(rows, key),
                medianSignedDollars=median(delta), meanSignedDollars=sum(delta)/len(delta))


def rent(history, bed):
    obs, lost, pairs = [], Counter(), []
    for q, item in sorted(history.items()):
        end = day(item.get("observed"))
        published = day(item.get("published") or item.get("released"))
        value = item.get("groups", {}).get(bed, {}).get("rent")
        if not end or not value or value <= 0:
            lost["missing observation"] += 1
        elif not published or not end <= published <= TODAY:
            lost["missing or unusable release date"] += 1
        else:
            # Forecast before this quarter begins. Never use a later backfill.
            start = end.replace(month=1+3*((end.month-1)//3), day=1)
            prior = [v for d, pub, v in sorted(obs) if d < start and pub < start]
            if len(prior) >= 4:
                pairs.append(dict(quarter=q, actual=value, old=prior[-1], new=median(prior[-4:])))
            else:
                lost["fewer than four prior releases"] += 1
            obs.append((end, published, value))
    a, b = errors(pairs, "old"), errors(pairs, "new")
    improves = len(pairs) >= RULES["rent"]["minimum"]["unseenQuarters"] and b["mdapePct"] < a["mdapePct"]
    return dict(n=len(pairs), exclusions=lost, quarters=[p["quarter"] for p in pairs], old=a, new=b,
                decision="descriptive improvement only" if improves else "hold")


def sales(rows, end, radius, minimum):
    """Single-home rows with project/transaction/parcel IDs and public availability dates."""
    start, cut = years(end, -2), years(end, -1)
    lost, accepted = Counter(), []
    counts = Counter((r.get("transaction"), d > cut) for r in rows
                     if (d := day(r.get("date"))) and start < d <= end)
    for r in rows:
        d, pub = day(r.get("date")), day(r.get("published"))
        if not d or not start < d <= end:
            lost["outside window or missing date"] += 1
        elif r.get("kind") not in ("h", "c"):
            lost["not a known house or condo"] += 1
        elif not all(r.get(k) for k in ("project", "transaction", "parcel")) or not pub:
            lost["missing project, transaction, parcel or publication"] += 1
        elif counts[r["transaction"], d > cut] > 1:
            lost["duplicate or bulk transaction"] += 1
        elif not d <= pub <= (cut if d <= cut else end):
            lost["unavailable at cutoff"] += 1
        elif (r.get("price") or 0) <= 0 or None in (r.get("lng"), r.get("lat")):
            lost["missing price or location"] += 1
        else:
            accepted.append((d, r))
    test = [r for d, r in accepted if d > cut]
    reserved = {k: {r[k] for r in test} for k in ("project", "transaction", "parcel")}
    train = [r for d, r in accepted if d <= cut and not any(r[k] in ids for k, ids in reserved.items())]
    lost["held-out identity"] += len(accepted)-len(test)-len(train)
    out = dict(startExclusive=str(start), trainThrough=str(cut), testThrough=str(end), exclusions=lost,
               training=len(train), test=len(test), inputRows=len(rows), decision="hold")
    for kind in ("h", "c"):
        targets = [r for r in test if r["kind"] == kind]
        pairs = []
        for r in targets:
            kx = 69.05*math.cos(math.radians(r["lat"]))
            near = [(math.hypot((t["lng"]-r["lng"])*kx, (t["lat"]-r["lat"])*69.05), t["price"])
                    for t in train if t["kind"] == kind]
            outer = [p for d, p in near if d <= 2*radius]
            inner = [p for d, p in near if d <= radius]
            if len(outer) >= minimum:
                def price(values):
                    return 1000*math.floor(median(values)/1000+.5)
                pairs.append(dict(project=r["project"], actual=r["price"], old=price(outer),
                                  new=price(inner if len(inner) >= minimum else outer)))
        a, b = errors(pairs, "old"), errors(pairs, "new")
        ci = interval(pairs, mdape)
        # Both arms abstain on exactly the same outer-radius minimum.
        passes = (ci["developments"] >= RULES["sales"]["minimum"]["developmentsPerCohort"]
                  and ci["middle95"][1] < 0 and abs(b["medianSignedDollars"]) <= abs(a["medianSignedDollars"])
                  and b["mdapePct"] < a["mdapePct"])
        out[kind] = dict(n=len(pairs), abstentionsEach=len(targets)-len(pairs), old=a, new=b, deltaMdape=ci,
                         decision="reserve for confirmation" if passes else "hold")
    return out


def archive(saved):
    out = {}
    for name in ("site", "permits"):
        group = saved.get(name) or {}
        rows = group.get("rows") or []
        out[name] = dict(reported=group.get("margin", {}).get("order"), n=group.get("n"),
                         advanced=group.get("went"), stalled=group.get("stalled"),
                         rerunRoundedMargins=order([(r["went"], r["margin"]) for r in rows]),
                         paired=None, reason="no dated outcomes or parcel geometry in saved scores")
    return dict(asOf=saved.get("asOf"), series=out, comparable381=False, decision="hold")


def outcome(r, today):
    filed, issued = r.get("filed"), r.get("issued")
    if not filed or filed < date(2020, 1, 1):
        return None, "missing or early filing"
    horizon = years(filed, 2)
    if horizon > today:
        return None, "incomplete follow-up"
    if issued and filed <= issued <= today:
        return issued <= horizon, None
    if not issued and r["outcome"] == "dead":
        return False, None
    return None, "unknown advancement date"


def concordance(rows, key):
    return order([(r["went"], r[key]["score"]) for r in rows])


def compare(rows):
    ci = interval(rows, concordance)
    result = dict(n=len(rows), advanced=sum(r["went"] for r in rows), deltaOrder=ci, decision="hold")
    for key in ("old", "new"):
        matched = [r for r in rows if r.get("type")]
        result[key] = dict(order=concordance(rows, key), familyN=len(matched),
                           exactFamily=sum(r[key]["type"] == r["type"] for r in matched)/len(matched) if matched else None,
                           medianAbsoluteUnits=median(abs(r[key]["units"]-r["units"]) for r in rows) if rows else None,
                           conditional=sum(r[key]["conditional"] for r in rows)/len(rows) if rows else None)
    if (result["old"]["order"] is not None and result["new"]["order"] > result["old"]["order"]
            and ci["middle95"] and ci["middle95"][0] > 0 and ci["valid"] == STABILITY["resamples"]):
        result["decision"] = "reserve for confirmation"
    return result


def run_lots(lots):
    payload = dict(files=replay.inputs(False, set()), today=replay.TODAY, lots=lots, decisions=True, accuracy=True)
    run = subprocess.run(["node", replay.SCRIPT], input=json.dumps(payload), text=True,
                         capture_output=True, cwd=ROOT, timeout=900)
    if run.returncode:
        raise RuntimeError(run.stderr[-1000:])
    return json.loads(run.stdout)["lots"]


def winners(row):
    return row.get("leading") or {}, row.get("decision", {}).get("overall", {}).get("best") or {}


def fixtures():
    lots = run_lots(replay.load(replay.LOTS)["lots"])
    changes = []
    for row in lots:
        a, b = winners(row)
        if a.get("id") != b.get("id"):
            changes.append(dict(key=row["key"], synthetic=row["synthetic"], old=a.get("id"), new=b.get("id"),
                                status=row["decision"]["overall"]["status"], reasons=b.get("reasons")))
    return dict(n=len(lots), changed=len(changes), changes=changes,
                candidateStatus=Counter(row["decision"]["overall"]["status"] for row in lots))


def proposals(records, original=()):
    lost, selected = Counter(), {}
    archived = {r["key"]: r for r in original}
    matched = {}

    for r in records:
        if r["key"] in archived and r["p"]:
            saved = archived[r["key"]]
            matched[r["key"]] = dict(key=r["key"], p=r["p"], proposal=True, went=saved["went"],
                                     type=saved["type"], units=saved["units"], filed=None)
        went, reason = outcome(r, TODAY)
        if reason:
            lost[reason] += 1
        elif r["homes"] < 3 or r["repeated"]:
            lost["no duplex model or ambiguous units"] += 1
        elif not r["p"]:
            lost["no matched lot or unresolved permit"] += 1
        else:
            selected[r["key"]] = dict(key=r["key"], p=r["p"], proposal=True, went=went,
                                      type=r["type"], units=r["homes"], filed=str(r["filed"]))
    lots = list({**matched, **selected}.values())
    scores = {}

    for i in range(0, len(lots), 20):
        for row in run_lots(lots[i:i+20]):
            a, b = winners(row)
            if not a or not b:
                if row["key"] in selected:
                    lost["one or both policies abstained"] += 1
                continue
            scores[row["key"]] = dict(
                old=dict(a, score=a["margin"], conditional=bool(a["cond"])),
                new=dict(b, score=(-b["tier"], -b["shortfall"], b["margin"], b["downside"]),
                         conditional=b["tier"] in (2, 3)))

    def paired(group):
        return [dict(project=k, went=q["went"], type=q["type"], units=q["units"], filed=q["filed"], **scores[k])
                for k, q in group.items() if k in scores]

    pairs = paired(selected)
    regression = paired(matched)
    dates = sorted(r["filed"] for r in pairs)
    return dict(filingRange=[dates[0], dates[-1]] if dates else None, exclusions=lost,
                permits=compare(pairs), preApplications=None, comparable381=False,
                archivedPermitReplay=dict(scores=compare(regression), missingLot=len(archived)-len(matched),
                                          abstained=len(matched)-len(regression), basis="saved outcomes, current conditions"),
                preApplicationReason="no verified dated pre-application cohort",
                tenureBasis="same winning tenure in both arms, descriptive only",
                byTenure={t: compare([r for r in pairs if r["old"]["tenure"] == r["new"]["tenure"] == t])
                          for t in ("rent", "sell")},
                switchedTenure=sum(r["old"]["tenure"] != r["new"]["tenure"] for r in pairs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", action="store_true", help="also read local public permit caches and tiles")
    parser.add_argument("--pick", type=Path, default=ROOT / "data/performance-pick.json")
    parser.add_argument("--uw", type=Path, help="UW history with verified published dates")
    parser.add_argument("--sales", type=Path, help="public single-parcel history in fields/sales format")
    args = parser.parse_args()
    files = replay.inputs(False, set())
    saved = replay.load(args.pick) or replay.load(Path(replay.FIX)/"inputs/performance-pick.json") or {}
    uw = (replay.load(args.uw or files["uw"]) or {}).get("history", {}) if args.uw or files["uw"] else {}
    source = (replay.load(args.sales or files["sales"]) or {}) if args.sales or files["sales"] else {}
    buyers = replay.load(files["proforma"])["buyers"]
    rows = [dict(zip(source["fields"], r)) for r in source.get("sales", [])]
    end = day(source.get("to"))
    dated = dict(decision="hold", permits=None, preApplications=None, reason="requires --records and cached permit dates and tiles")
    if args.records:
        try:
            import performance
            dated = proposals(performance.accuracy_cases(TODAY), (saved.get("permits") or {}).get("rows", []))
        except (ModuleNotFoundError, FileNotFoundError) as e:
            dated["missing"] = str(e)
    report = dict(asOf=replay.TODAY, rulesFrozen=RULES["frozen"], stability=STABILITY,
                  scope="present-day replay, tuning off, inspected regression only. Reserve next untouched period.",
                  decision="hold ranking, retain explanation and alternatives offline",
                  archive=archive(saved), dated=dated, fixtures=fixtures(),
                  target381=dict(eligible=False, reason="original comparable cohort and conditions not verified"),
                  ranking="card margin vs Session 4 tier, shortfall, margin and downside. Ties count half.",
                  confirmation="reserve filings from 2026-12-18 after full 24-month follow-up",
                  rent=dict(scope="UW county only, last published vs trailing four median. No ZIP or premium validation",
                            dates=sorted(uw), bedrooms={k: rent(uw, k) for k in ("studio", "1br", "2br", "3br")}),
                  saleContrast="fixed double radius vs adaptive matched median, h house proxy, c condo",
                  sales=sales(rows, min(end, TODAY), buyers["radiusMi"], buyers["minSales"]) if end else
                  dict(decision="hold", reason="missing sales end date"))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
