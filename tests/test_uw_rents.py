"""uw_rents.py (issue 336): Spokane County rents by bedroom from the UW apartment
reports, parsed offline from real OCR text of the Q4 2025 and Q3 2026 reports."""
import os, sys
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import uw_rents as uw

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

HEAD = "County Number of Units Average SF Average Rent RentPerSF RentGrowth/Year VacancyUnits Vacancy Percent Vacancy Growth/Year\n"
def page(n, kind, spokane, extra=""):
    return (f"Table {n}. Statistics for {kind}\n" + HEAD + "Adams - - - - - - - -\n"
            + "Snohomish 19,130 689 $1,742 $2.52 0.3% 1,106 5.8% 0.3%\n" + spokane + "\n" + extra
            + "Total 212,099 965 $1,973 $2.04 1.0% 12,130 5.7% 0.4%\n")

# Real OCR lines, Q4 2025 (the issue's known figures: 683 sq ft, $1,129, 6.0%; 976 sq ft, $1,356, 5.6%).
q4 = [page(1, "All Types of Units", "Spokane 37,835 901 $1,317 $1.46 1.1% 2,198 5.8% 0.2%"),
      page(2, "One-Bedroom Units", "Spokane 12,002 683 $1,129 $1.65 1.0% 711 6.0% 0.1%"),
      page(3, "Two-Bedroom Units", "Spokane 18,438 976 $1,356 $1.39 1.4% 1,025 5.6% 0.3%",
           "Yakima 1,925 921 $1,135 $1.22 44% 34 1.8% 0.1%\n")]   # OCR dropped a decimal point here
q4url = "https://wcrer.be.uw.edu/wp-content/uploads/sites/60/2026/02/Washington-Apartment-Market-Report-Q4-2025.pdf"
e = uw.entry(q4url, "WASHINGTON STATE\nAPARTMENT MARKET REPORT\n4th Quarter 2025\n", q4, date(2026, 12, 14))
g = e["groups"]
check(e["quarter"] == "2025-Q4" and e["observed"] == "2025-12-31", e)
check(g["1br"] == {"units": 12002, "sqft": 683, "rent": 1129, "rentPsf": 1.65, "growth": 0.01, "vacant": 711,
                   "vacancy": 0.06, "vacancyChange": 0.001}, g["1br"])
check(g["2br"]["rent"] == 1356 and g["2br"]["sqft"] == 976 and g["2br"]["vacancy"] == 0.056, g["2br"])
check(g["all"]["units"] == 37835, g["all"])
check(e["staleAfter"] == "2026-09-27", e["staleAfter"])

# A misread digit is caught, never shipped: rent per sq ft and vacancy must agree with the row's own counts.
for bad in ("Spokane 12,002 683 $7,129 $1.65 1.0% 711 6.0% 0.1%",     # 7 for 1
            "Spokane 12,002 683 $1,129 $1.65 1.0% 711 9.0% 0.1%",     # 6 read as 9
            "Spokane 12,002 683 $1,129 $1.65 1.0% 117 6.0% 0.1%"):    # digits swapped
    try:
        uw.row(bad)
        check(False, f"should fail: {bad}")
    except ValueError:
        check(True, "caught")
check(uw.row("Adams - - - - - - - -", "Adams") is None, "a county with no figures")

# A dropped decimal point the row's own counts confirm is repaired (Q3 2023: 1,556 of 35,255 vacant, "44%").
check(uw.row("Spokane 35,255 901 $1,265 $1.40 0.7% 1,556 44% 0.5%")["vacancy"] == 0.044, "44% -> 4.4%")
# The report's rate isn't always vacant / units (Q3 2022: 343 of 9,441 is 3.6%, printed 3.8%): kept as printed.
check(uw.row("Spokane 9,441 694 $1,113 $1.60 3.9% 343 3.8% 0.7%")["vacancy"] == 0.038, "3.8% kept")

# Two tables on one page (older reports): each keeps its own row.
two = page(2, "One-Bedroom Units", "Spokane 9,441 694 $1,113 $1.60 3.9% 343 3.8% 0.7%") + \
      page(3, "Two-Bedroom Units", "Spokane 14,100 950 $1,300 $1.37 3.0% 600 4.3% 0.5%")
t = uw.tables([two])
check(t["1br"]["rent"] == 1113 and t["2br"]["rent"] == 1300, t)

# Q3 2026: 'Nth Quarter' wording; the newest quarter becomes the headline; older quarters stay.
q3 = [page(2, "One-Bedroom Units", "Spokane 12,491 684 $1,172 $1.71 1.6% 734 5.9% 0.1%"),
      page(3, "Two-Bedroom Units", "Spokane 19,086 975 $1,389 $1.43 1.0% 890 4.7% 0.5%")]
e3 = uw.entry("https://x/2026/11/Washington-Apartment-Market-Report-3rd-Quarter-2026.pdf",
              "APARTMENT MARKET REPORT\n3rd Quarter 2026", q3)
check(e3["quarter"] == "2026-Q3" and "all" not in e3["groups"], e3["groups"].keys())
data = uw.merge(uw.merge(None, [e]), [e3])
check(data["latest"] == "2026-Q3" and list(data["history"]) == ["2025-Q4", "2026-Q3"], data["latest"])
check(data["history"]["2025-Q4"]["groups"]["1br"]["rent"] == 1129, "old quarter kept")

# Both bedroom tables are required; a report missing one fails, so the last good file stays.
try:
    uw.entry(q4url, "Q4 2025", q4[:2])
    check(False, "missing two-bedroom table must fail")
except ValueError:
    check(True, "fails")
check(uw.quarter("Q1 2026 report") == "2026-Q1" and uw.quarter("Spring 2021") is None, "quarter wording")
check(uw.quarter_end("2026-Q1").isoformat() == "2026-03-31", "quarter end")

# Report list: only quarterly apartment reports, oldest first by upload folder.
html = ('<a href="https://wcrer.be.uw.edu/wp-content/uploads/sites/60/2026/11/Washington-Apartment-Market-Report-3rd-Quarter-2026.pdf">'
        '<a href="https://wcrer.be.uw.edu/wp-content/uploads/sites/60/2026/02/Washington-Apartment-Market-Report-Q4-2025.pdf">'
        '<a href="https://wcrer.be.uw.edu/wp-content/uploads/sites/60/2026/11/Washington-Housing-Market-Report-Q3-2026.pdf">')
r = uw.reports(html)
check(len(r) == 2 and r[-1].endswith("3rd-Quarter-2026.pdf"), r)

print(f"test_uw_rents: {ok} checks passed")
