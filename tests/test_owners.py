"""owners.py (issue 157): Owner and Builder from permit reports and incentive
contracts, only where no developer is listed, company names only, never a
private person. No network."""
import os, sys
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import owners
import project_facts

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

# Companies vs people
for name in ["ICP SPOKANE II, LLC", "LEXINGTON HOMES - DRH LLC", "BOUTEN CONSTRUCTION COMPANY", "HUG CONSTRUCTION",
             "YOST GALLAGHER CONST LLC", "SPOKANE, CITY OF", "WASHINGTON TRUST BANK", "Urban Empire Homes LLC",
             "SPOKANE HOUSING AUTHORITY", "J & S CARPENTRY INC"]:
    check(owners.is_company(name), f"company: {name}")
for name in ["ANDREAS, CAMILLE & BRETT", "SMITH, JOHN", "OWNER", "OWNER BUILDER", "Owner/Builder", "",
             "JONES FAMILY TRUST", "SMITH JOHN TRUSTEE", "DOE, JANE ET AL", "HOMEOWNER"]:
    check(not owners.is_company(name), f"person: {name!r}")

check(owners.pick("QUARTZITE VENTURES LLC/THRONE ESTATES LL") == "QUARTZITE VENTURES LLC", "first of two")
check(owners.pick("AJ HEATING & A/C INC") == "AJ HEATING & A/C INC", "a slash inside one name")
check(owners.pick("OWNER/BUILDER") == "", "owner-builder")
check(owners.tidy("B&B HOMES") == "B&B Homes", owners.tidy("B&B HOMES"))

# Tidy
check(owners.tidy("ICP SPOKANE II, LLC") == "ICP Spokane II", owners.tidy("ICP SPOKANE II, LLC"))
check(owners.tidy("SPOKANE, CITY OF") == "City of Spokane", owners.tidy("SPOKANE, CITY OF"))
check(owners.tidy("YOST GALLAGHER CONST LLC") == "Yost Gallagher Construction", owners.tidy("YOST GALLAGHER CONST LLC"))
check(owners.tidy("J & S CARPENTRY INC") == "J & S Carpentry", owners.tidy("J & S CARPENTRY INC"))
check(owners.tidy("ROB'S DEMOLITION INC") == "Rob's Demolition", owners.tidy("ROB'S DEMOLITION INC"))
check(owners.tidy("Urban Empire Homes LLC") == "Urban Empire Homes", "mixed case left alone, ending dropped")

city = {
    "B2600001BLDC": {"permit": "B2600001BLDC", "issue_date": "03/01/2026", "units": "24", "owner": "ALVCO, LLC", "contractor": "WALKER CONSTRUCTION INC"},
    "B2500001BLDC": {"permit": "B2500001BLDC", "issue_date": "11/01/2025", "owner": "OLD OWNER LLC", "contractor": "OLD BUILDER INC"},
    "B2600002ELEC": {"permit": "B2600002ELEC", "issue_date": "05/01/2026", "owner": "ALVCO, LLC", "contractor": "SPARKY ELECTRIC INC"},
    "B2600004BLDC": {"permit": "B2600004BLDC", "issue_date": "06/01/2026", "units": "0", "owner": "ALVCO, LLC", "contractor": "AJ HEATING & A/C INC"},
    "B2600003BLDR": {"permit": "B2600003BLDR", "issue_date": "04/01/2026", "owner": "SMITH, JOHN", "contractor": "OWNER"},
}
def proj(pid, permits, fields=(), applicants=None):
    p = {"id": pid, "name": pid, "permitNumbers": permits,
         "fields": [{"label": l, "value": v, "kind": "text"} for l, v in fields]}
    if applicants:
        p["_applicants"] = applicants
    return p

a = proj("a", ["B2500001BLDC", "B2600001BLDC", "B2600002ELEC", "B2600004BLDC"],
         [("Stage", "Applied"), ("Architect", "Some Architects"), ("Permit application", "x")])
b = proj("b", ["B2600001BLDC"], [("Developer", "Real Developer"), ("Stage", "Applied")])
c = proj("c", ["B2600003BLDR"], [("Stage", "Applied")])
d = proj("d", [], [("Stage", "Approved")], applicants=["Smith, John", "Nodo Spokane LLC"])
e = proj("e", ["B2600003BLDR"], [("Owner", "Stale Owner"), ("Stage", "Applied")])
f = proj("f", ["B2600005BLDC"], [("Stage", "Applied")])
city["B2600005BLDC"] = {"permit": "B2600005BLDC", "issue_date": "06/01/2026", "units": "8",
                        "owner": "URBAN EMPIRE HOMES, LLC", "contractor": "Urban Empire Homes LLC"}
n = owners.assign([a, b, c, d, e, f], city)
labels = lambda p: [f["label"] for f in p["fields"]]
val = lambda p, l: next((f["value"] for f in p["fields"] if f["label"] == l), None)
check(val(a, "Owner") == "Alvco" and val(a, "Builder") == "Walker Construction", "newest building permit, not the trade permit")
check(labels(a) == ["Stage", "Owner", "Builder", "Architect", "Permit application"], labels(a))
check(val(b, "Owner") is None and val(b, "Builder") is None, "a developer listed: nothing added")
check(val(c, "Owner") is None and val(c, "Builder") is None, "a private owner-builder: nothing")
check(val(d, "Owner") == "Nodo Spokane" and val(d, "Builder") is None, "incentive applicant, company only")
check("_applicants" not in d, "private note removed")
check(val(e, "Owner") is None, "last build's owner doesn't linger")
check([(x["label"], x["value"]) for x in f["fields"]][1:] == [("Owner and builder", "Urban Empire Homes")], f["fields"])
check(n == 3, n)

# Project page: rows under Who's behind it, with a source line
lead, sections, foot = project_facts.body({"id": "a", "name": "A", "status": "Applied", "fields": a["fields"]},
                                         project_facts.Links())
who = sections[sections.index('id="people"'):].split("</section>")[0]
check("<dt>Owner</dt><dd>Alvco</dd><dt>Builder</dt><dd>Walker Construction</dd>" in who, who)
check("permit reports and incentive contracts" in who, "source line")
check(sections.count("Alvco") == 1, "not repeated under The building")
lead, sections, foot = project_facts.body({"id": "b", "name": "B", "status": "Applied", "fields": b["fields"]},
                                         project_facts.Links())
check("permit reports and incentive contracts" not in sections, "no source line without an owner or builder")

print(f"test_owners: {ok} checks passed")
