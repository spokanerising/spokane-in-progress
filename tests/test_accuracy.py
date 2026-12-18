"""Offline Session 5 checks."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import accuracy

assert accuracy.order([(True, 1), (False, 1)]) == 0.5
assert accuracy.order([(True, 1)]) is None
assert accuracy.order([(True, 2), (False, 1), (False, 3)]) == .5

D = accuracy.date
assert accuracy.outcome(dict(filed=D(2024, 2, 29), issued=D(2026, 2, 28)), D(2026, 2, 28))[0]
assert accuracy.outcome(dict(filed=D(2024, 2, 29), issued=D(2026, 3, 1)), D(2026, 3, 2))[0] is False
assert accuracy.outcome(dict(filed=D(2025, 1, 1), issued=D(2025, 2, 1)), accuracy.TODAY)[0] is None
assert accuracy.outcome(dict(filed=D(2021, 1, 1), outcome="built"), accuracy.TODAY)[0] is None

history = {}
for i in range(9):
    end = D(2022+i//4, (1+i%4)*3, 28)
    history[str(i)] = dict(observed=str(end), published=str(end), groups={"1br": {"rent": 1000+i}})
del history["1"]["published"]
history["1"]["fetched"] = "2022-06-29"
rent = accuracy.rent(history, "1br")
assert rent["n"] == 4 and rent["old"]["medianSignedDollars"] == -1
assert rent["new"]["mdapePct"] > rent["old"]["mdapePct"] and rent["decision"] == "hold"
history["2"]["published"] = "2026-01-01"
assert accuracy.rent(history, "1br")["n"] == 3


def sale(i, when="2025-06-01", x=0):
    return dict(project=i, transaction=i, parcel=i, date=when, published=when, kind="c",
                lng=x, lat=0, price=100000)


train = [sale(i) for i in range(1, 6)] + [dict(sale(6, x=.01), price=200000)]
test = sale(7, "2026-06-01")
leaks = [dict(sale(8+i), **{k: 7}) for i, k in enumerate(("project", "parcel", "transaction"))]
sc = accuracy.sales(train + leaks + [test, sale(11, "2026-06-01", 2)], accuracy.TODAY, .5, 5)
assert sc["training"] == 6 and sc["exclusions"]["held-out identity"] == 3
assert sc["c"]["n"] == sc["c"]["abstentionsEach"] == 1 and sc["c"]["decision"] == "hold"
assert sc["c"]["old"]["mdapePct"] == 0 and sc["h"]["new"] is None
assert accuracy.sales([test, test], accuracy.TODAY, .5, 5)["test"] == 0

sample = [dict(project=i//2, went=i<10, old=0, new=int(i<10)) for i in range(20)]
ci = accuracy.interval(sample, lambda rows, k: accuracy.order([(r["went"], r[k]) for r in rows]))
assert ci["developments"] == 10 and ci["middle95"] == [.5, .5]
assert ci == accuracy.interval(sample, lambda rows, k: accuracy.order([(r["went"], r[k]) for r in rows]))

lots = accuracy.replay.load(accuracy.replay.LOTS)["lots"]
records = [dict(key=q["key"], filed=D(2021, 1, 1), issued=D(2022, 1, 1) if i else None,
                outcome="issued" if i else "dead", homes=5, repeated=False, type="town", p=q["p"])
           for i, q in enumerate(lots[:2])]
result = accuracy.proposals(records, [dict(key=records[0]["key"], went=True, units=5, type="town")])
assert result["permits"]["n"] == 2 and result["permits"]["advanced"] == 1
assert result["archivedPermitReplay"]["scores"]["n"] == 1
assert result["permits"]["old"]["order"] is not None and not result["comparable381"]
assert accuracy.archive({})["series"]["permits"]["rerunRoundedMargins"] is None
print("Session 5 offline checks passed")

# Five inner comps, six more expensive outer ones. No claims under 30 projects.
wide = [dict(sale(i, x=.01), price=200000) for i in range(20, 26)]
sc = accuracy.sales(train[:5]+wide+[test], accuracy.TODAY, .5, 5)
assert sc["c"]["old"]["mdapePct"] == 100 and sc["c"]["new"]["mdapePct"] == 0
assert sc["c"]["decision"] == "hold"
