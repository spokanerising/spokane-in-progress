"""performance.py (issue 336): the development performance model's outcomes, from synthetic permits."""
import os, sys
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import performance as pf

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

def permit(pid, key, units, outcome, filed):
    return {"id": pid, "key": key, "units": units, "outcome": outcome, "filed": date.fromisoformat(filed)}

S = [
    # A refiled duplex: dead, then built. One project, built, two homes.
    permit("A1", "a", 2, "dead", "2021-03-01"), permit("A2", "a", 2, "built", "2021-09-01"),
    # Three buildings of 4: 12 homes, so a 5+ project.
    permit("B1", "b", 4, "built", "2022-01-01"), permit("B2", "b", 4, "built", "2022-01-01"), permit("B3", "b", 4, "issued", "2022-02-01"),
    # Only dead refilings: the largest, not the sum.
    permit("C1", "c", 3, "dead", "2023-05-01"), permit("C2", "c", 3, "dead", "2023-06-01"),
    # The same big count on every building: a total or a misread unit number; left out of home totals.
    permit("D1", "d", 336, "built", "2022-07-01"), permit("D2", "d", 336, "built", "2022-07-01"), permit("D3", "d", 36, "built", "2022-07-01"),
    # On the site: the site's trusted count wins (40, not 336).
    permit("E1", "e", 336, "issued", "2025-01-01"), permit("E2", "e", 336, "issued", "2025-01-01"),
]
R = {r["key"]: r for r in pf.projects_of(S, {"E1": 40})}
check(R["a"]["outcome"] == "built" and R["a"]["homes"] == 2 and R["a"]["group"] == "2-4", "refiled: best outcome, homes once")
check(R["b"]["homes"] == 12 and R["b"]["group"] == "5+" and R["b"]["outcome"] == "built", "buildings add up")
check(R["c"]["outcome"] == "dead" and R["c"]["homes"] == 3, "dead refilings: largest, not the sum")
check(R["d"]["repeated"] and R["e"]["homes"] == 40 and not R["e"]["repeated"] and R["e"]["tracked"], "repeated counts flagged; the site's count wins")
check(len(R) == 5, "one row per project")

table, rates = pf.cohorts(list(R.values()), date(2026, 12, 14))
s, b = rates["2-4"], rates["5+"]
check(s["years"] == [2021, 2023] and s["projects"] == 2 and s["share"]["built"] == 0.5 and s["share"]["dead"] == 0.5, "small: resolved years only")
check(b["projects"] == 2 and b["homes"] == 12 and b["share"]["built"] == 1.0, "large: the repeated project counts as a project, not its homes")
check(s["thin"] and b["thin"], "under 20 projects is thin")
check(not any(r["year"] > 2023 for r in table if r["group"] == "2-4") and any(r["year"] == 2025 for r in table), "every year listed; 2025 not in the base rates")
check(sum(r["projects"] for r in table) == 5, "the table counts every project once")

T = pf.tracked([{"buildingType": "Apartments", "units": 50, "status": "Stalled"}, {"buildingType": "Apartments", "units": 10, "status": "Complete"},
                {"buildingType": "Duplex", "units": 2, "status": "Applied"}, {"buildingType": "House", "units": 1, "status": "Complete"}])
check([t["type"] for t in T] == ["Apartments", "Duplex"] and T[0]["homes"] == 60 and T[0]["stalledShare"] == 0.5, "tracked: 2+ homes, by type, stalled share")

print(f"test_performance: {ok} checks passed")
