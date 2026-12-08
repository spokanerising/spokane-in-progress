"""Permit numbers link to their record in the city's permit portal wherever
the build knows the record's address. The rest show plain, with a note under
the permit list pointing to the portal's search."""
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
SEARCH = F.e(cr.ACA_SEARCH)

# The build fills a link the city's map knows, and leaves the rest blank.
projects = [{"id": "a", "permits": [{"id": "B2512951BLDR", "url": ""}, {"id": "B25M0055PDEV", "url": ""},
                                    {"id": "Z25-421BLA", "url": "https://example.org/x"}]}]
build.link_permits(projects, {"B2512951BLDR": {"aca": REC}})
urls = [x["url"] for x in projects[0]["permits"]]
check(urls == [REC, "", "https://example.org/x"], urls)

# The permits table: direct links only, and a search note when any lack one.
p = {"id": "a", "permits": [{"id": "B2512951BLDR", "url": REC, "type": "Residential Building Permit"},
                            {"id": "B25M0055PDEV", "url": ""}]}
tbl = F.permits_table(p)
check(f'href="{F.e(REC)}"' in tbl and ">B2512951BLDR</a>" in tbl, "a known record links")
check(">B25M0055PDEV</a>" not in tbl and "B25M0055PDEV" in tbl, "an unknown one is plain")
check(tbl.count(SEARCH) == 1 and "No direct link to 1 of these permits’ records. Search for it on the" in tbl, tbl)
check(SEARCH not in F.permits_table({"permits": [p["permits"][0]]}), "no note when every number links")
check("No direct link to this permit’s record." in F.permits_table({"permits": [p["permits"][1]]}), "one permit")
both = F.permits_table({"permits": [p["permits"][1], {"id": "B2600350BLDC", "url": ""}]})
check("No direct link to these permits’ records. Search for them" in both, both)

# Running text: numbers the project has a record link for.
text = F.link_numbers("See B2512951BLDR & B25M0055PDEV (P2601316WARE), not B25 or Z25-325", p)
check(text.count("</a>") == 1 and f'href="{F.e(REC)}"' in text, text)
check("&amp;" in text and "B25M0055PDEV" in text, "the rest stays escaped and plain")
desc = F.description_html({"id": "a", "description": "Plans under B2512951BLDR.", "permits": p["permits"]})
check(">B2512951BLDR</a>" in desc, desc)
lines = F.changes_list([("2026-10-02", "Building permit filed (B2512951BLDR)")], p=p)
check(">B2512951BLDR</a>" in lines, lines)

# The real data: every permit with a link renders as one, and every list with
# an unlinked permit carries the note.
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
data = json.load(open(os.path.join(here, "tests", "fixtures", "projects.json"), encoding="utf-8"))
for proj in data["projects"]:
    html_ = F.permits_table(proj)
    rows = proj.get("permits") or []
    check(all(f">{x['id']}</a>" in html_ for x in rows if x.get("url")), f"{proj['id']}: a known link is missing")
    check((SEARCH in html_) == any(not x.get("url") for x in rows), f"{proj['id']}: search note")

print(f"test_permit_links: {ok} checks passed")
