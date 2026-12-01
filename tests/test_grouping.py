"""How permits are grouped into projects (city_records.group_records, #79):
links chain, and permits on one row of the city's monthly report are one
project even across parcels. Found in the bug sweep: "The Vistas Townhomes -
Phase 3" was split in two, and both halves counted its 43 homes."""
import os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import city_records as cr  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

def rec(id, parcel="", notes="", address="", opened="2026-01-01", monthly_key="", plat=""):
    return {"id": id, "parcel": parcel, "notes": notes, "address": address, "opened": opened,
            "monthly_key": monthly_key, "plat": plat}

def ids(groups):
    return sorted(sorted(r["id"] for r in g["records"]) for g in groups)

# A and B share a parcel; C shares B's specific name but sits on another parcel.
# Before: if C came first, it formed its own group and never joined. Now: one.
g = cr.group_records([rec("C", "2", "Maple Court Apartments Bldg 2", opened="2026-01-01"),
                      rec("A", "1", "Duplex", opened="2026-02-01"),
                      rec("B", "1", "Maple Court Apartments Bldg 1", opened="2026-03-01")])
check(ids(g) == [["A", "B", "C"]], f"links chain: {ids(g)}")

# The Vistas case: two parcels, the same monthly-report row.
g = cr.group_records([rec("B2406546BLDC", "35022.0101", "Vistas Townhomes Bldg 1", monthly_key="B2406546"),
                      rec("B2406547BLDC", "35022.0101", "Vistas Townhomes Bldg 2", monthly_key="B2406546"),
                      rec("B2405741BLDC", "35022.0114", "Vistas Apartments at Beacon Hill Bldg A"),
                      rec("B2406548BLDC", "35022.0114", "Townhouse", monthly_key="B2406546")])
check(len(g) == 1, f"one monthly-report row, one project: {ids(g)}")

# Unrelated permits stay apart.
g = cr.group_records([rec("X", "9", "Single family residence"), rec("Y", "8", "Fourplex")])
check(len(g) == 2, f"unrelated stay apart: {ids(g)}")
check(all({"records", "parcels", "stems", "loose", "plats"} <= set(x) for x in g), "same shape as before")

# Electrical wording isn't a project name: two "wire new fourplex" permits on
# different parcels stay apart (issue 109).
E = "Electrical ePermit-New Bldgs & Addtns"
a = dict(rec("E1", "1", "new service and wire new fourplex"), type=E, kind="building")
b = dict(rec("E2", "2", "new service and wire new fourplex"), type=E, kind="building")
check(len(cr.group_records([a, b])) == 2, "electrical descriptions don't merge projects")
print(f"{ok} checks passed")
