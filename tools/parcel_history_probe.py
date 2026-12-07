"""Can this machine reach the county's sales records and SCOUT's value table?
Asks for three real parcels and prints what came back (also to the run's
Summary page on GitHub). Fails if either source gives nothing. Changes nothing.

    python3 tools/parcel_history_probe.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import parcel_facts as pf  # noqa: E402

PINS = ["25014.2107", "35212.1916", "35212.1917"]

answers, notes = pf.ask_history(PINS)
lines = ["## Parcel history probe", ""]
for pin in PINS:
    a = answers.get(pin) or {}
    sales = ", ".join(f"{s['date']} ${s['price']:,.0f}" for s in a.get("sales") or []) or "none"
    values = ", ".join(f"{v['year']} ${v['total']:,}" for v in a.get("values") or []) or "none"
    lines.append(f"- **{pin}**: sales {sales}; values {values}")
lines += [""] + [f"- {n}" for n in notes]
text = "\n".join(lines)
print(text)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write(text + "\n")
got_sales = any(a.get("sales") for a in answers.values())
got_values = any(a.get("values") for a in answers.values())
sys.exit(0 if got_sales and got_values else 1)
