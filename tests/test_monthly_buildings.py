"""The monthly report's Raw Data tab lists each building on its own line, so a
project with several buildings adds them up (River Family Haven showed 32 homes, not 72)."""
import os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import build


def line(permit, units, as_of="2026-08-01", table="Raw Data", permits=None):
    return {"key": permit, "permits": permits or permit, "title": "", "address": "2752 W ELLIOTT CT",
            "units": str(units), "table": table, "as_of": as_of}


def rec(permit, status="Issued"):
    return {"id": permit, "status": status, "address": "2752 W ELLIOTT CT", "notes": ""}


A, B, C = "B2515748BLDC", "B2515749BLDC", "B2515757BLDC"
RAW = {A: [line(A, 32)], B: [line(B, 28)], C: [line(C, 12)]}


def units(records, monthly):
    return build.monthly_match(records, monthly)["units"]


assert units([rec(A), rec(B), rec(C)], RAW) == "72", "three buildings add up"
assert units([rec(A)], RAW) == "32", "one building is its own count"
assert units([rec(A), rec(B, "Expired"), rec(C, "Withdrawn")], RAW) == "32", "dead permits don't count"
assert units([rec(A), rec(B)], {**RAW, A: [line(A, 30, "2026-03-01"), line(A, 32)]}) == "60", "newest line per permit"
whole = line(A[:8], 72, "2026-10-01", "Largest Projects Issued", f"{A[:8]};{B[:8]}")
assert units([rec(A), rec(B)], {**RAW, A[:8]: [whole], B[:8]: [whole]}) == "72", "a whole-project line isn't added to"
print("Buildings on the monthly report add up")
