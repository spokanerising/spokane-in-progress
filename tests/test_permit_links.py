"""Every permit number on the site links to the city's permit portal: the
record's own page when the build knows it, else the portal's record search."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build
import city_records as cr
import project_facts as F

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

REC = cr.ACA.format(module="Building", id1="25BRN", id2="00000", id3="01234")

# The shared rule.
check(cr.permit_url("B2512951BLDR", REC) == REC, "a known record keeps its own page")
check(cr.permit_url("B2512951BLDR").endswith("module=Building&TabName=Building"), "B: Building search")
check(cr.permit_url("P2601316WARE").endswith("module=Engineering&TabName=Engineering"), "P: Engineering search")
check(cr.permit_url("Z25-421BLA").endswith("module=Planning&TabName=Planning"), "Z: Planning search")
check(cr.permit_url("PROJ-26-0035").endswith("module=Building&TabName=Building"), "PROJ: Building search")
check(cr.permit_url("D26-043INCT") == cr.ACA_HOME, "anything else: the portal's home page")
check(cr.permit_url("") == "", "no number, no link")
check(cr.is_record_url(REC) and not cr.is_record_url(cr.permit_url("B2512951BLDR")), "record vs search")

# The build fills every link, from the city's map when it has the record.
projects = [{"id": "a", "permits": [{"id": "B2512951BLDR", "url": ""}, {"id": "B25M0055PDEV", "url": ""},
                                    {"id": "Z25-421BLA", "url": "https://example.org/x"}]}]
build.link_permits(projects, {"B2512951BLDR": {"aca": REC}})
urls = [x["url"] for x in projects[0]["permits"]]
check(urls[0] == REC, "the city's record page, when the map has it")
check(urls[1] == cr.permit_url("B25M0055PDEV"), "the portal's search, when it doesn't")
check(urls[2] == "https://example.org/x", "a link already there stays")

# Rendering: the permits table, the plain number list, and numbers in running text.
p = {"id": "a", "permits": [{"id": "B2512951BLDR", "url": REC, "type": "Residential Building Permit"},
                            {"id": "B25M0055PDEV", "url": ""}]}
tbl = F.permits_table(p)
check(f'href="{F.e(REC)}"' in tbl and ">B2512951BLDR</a>" in tbl, "the table links a known record")
check(">B25M0055PDEV</a>" in tbl and "Search the city’s permit portal for B25M0055PDEV" in tbl, "and searches for the rest")
text = F.link_numbers("See B2512951BLDR & Z24-329CUP3 (P2601316WARE), not B25 or Z25-325", p)
check(text.count("</a>") == 3, text)
check(f'href="{F.e(REC)}"' in text, "a number the project knows uses its record page")
check("&amp;" in text, "the rest of the text stays escaped")
desc = F.description_html({"id": "a", "description": "Plans under B2510598BLDR.", "permits": []})
check(">B2510598BLDR</a>" in desc, desc)
lines = F.changes_list([("2026-10-02", "Demolition permit filed (B2615671DEMO)")], p=p)
check(">B2615671DEMO</a>" in lines, lines)

# The real data: every permit in projects.json has a link.
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = json.load(open(os.path.join(here, "tests", "fixtures", "projects.json"), encoding="utf-8"))
for proj in data["projects"]:
    html_ = F.permits_table(proj)
    unlinked = [x["id"] for x in proj.get("permits") or [] if f">{x['id']}</a>" not in html_]
    check(not unlinked, f"{proj['id']}: unlinked permits {unlinked}")

print(f"test_permit_links: {ok} checks passed")
