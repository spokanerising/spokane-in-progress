"""citydocs.py (issue 290): Hearing Examiner decisions, the city's land-use
project pages and Design Review Board records, read from the city's pages
(no network here), matched to projects by record number, parcel or name, shown
as "City documents" on project pages (with the SEPA checklist), and posted to
Latest only when a decision is new and recent."""
import json, os, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import citydocs
import latest
import project_facts

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

tmp = tempfile.mkdtemp()
os.chdir(tmp)
os.makedirs("data")

S = "https://static.spokanecity.org/documents/"
HE = f"""<h2>2025</h2>
<a href="{S}hearingexaminer/decisions/2025/z250062pplt-decision.pdf">North Grove Preliminary Long Plat</a>
<a href="{S}hearingexaminer/decisions/2024/z240329cup3-decision.pdf">Illinois Assisted Living (PDF 1 MB)</a>
<a href="{S}hearingexaminer/decisions/2020/z19-0145pplt-decision-final-2020-02-12.pdf">Old plat</a>
<a href="{S}hearingexaminer/decisions/2019/normandie-z190083cup3-decision.pdf">Normandie</a>
<a href="{S}hearingexaminer/annual-reports/2024-hearing-examiner-annual-report.pdf">Annual report</a>"""
DRB = f"""<a href="{S}bcc/boards/design-review-board/agendas/2025/09/drb-agenda-2025-09-24.pdf">September 24, 2025 Agenda Packet</a>
<a href="{S}bcc/boards/design-review-board/advisory-actions/2023/2306-cw-the-falls-tower-advisory-actions-signed.pdf">2306 CW The Falls Tower Signed Advisory Actions</a>
<a href="{S}bcc/boards/design-review-board/advisory-actions/2020/2001-ad-1803-w-5th-avenue-signed-recommendations.pdf">2001 AD 1803 W 5th Avenue Signed Recommendations (PDF 300 KB)</a>"""
LAND = """<a href="/projects/jones-preliminary-short-plat/">Jones Preliminary Short Plat</a>
<a href="https://my.spokanecity.org/projects/old-plat">Old Plat</a><a href="/projects/land-use/">All</a>"""
JONES = f"""<h1>Jones Preliminary Short Plat</h1><p>File Number: Z25-397PSP. Parcel: 25233.0513.
The Planning Director issued a decision on September 4, 2025.</p>
<a href="{S}projects/jones-preliminary-short-plat/jones-preliminary-short-plat-decision.pdf">Decision</a>
<a href="{S}projects/jones-preliminary-short-plat/jones-preliminary-short-plat-map-2025-08-20.pdf">Preliminary Plat Map (Updated)</a>
<a href="{S}projects/jones-preliminary-short-plat/jones-preliminary-short-plat-site-plan.pdf">Site Development Plan</a>
<a href="{S}projects/jones-preliminary-short-plat/jones-preliminary-short-plat-notice-of-application.pdf">Notice of Application</a>
<a href="{S}projects/jones-preliminary-short-plat/jones-preliminary-short-plat-general-application.pdf">General Application</a>"""
OLD = "<h1>Old Plat</h1><p>File Z2009-09-PPLT, parcel 35042.4516.</p>" \
      f'<a href="{S}projects/old-plat/old-plat-decision.pdf">Decision</a>'
PAGES = {citydocs.HE_URL: HE, citydocs.DRB_URL: DRB, citydocs.LAND_URL: LAND,
         "https://my.spokanecity.org/projects/jones-preliminary-short-plat/": JONES,
         "https://my.spokanecity.org/projects/old-plat/": OLD}

# --- reading the city's pages ---------------------------------------------------------------
he = citydocs.read_he(HE)
check([citydocs.record_label(tuple(x["key"])) for x in he] == ["Z25-062PPLT", "Z24-329CUP3", "Z19-145PPLT", "Z19-083CUP3"],
      f"record numbers from the file names, not the annual report: {he}")
check(he[2]["date"] == "2020-02-12" and he[1]["date"] == "2024", "a date in the file name, else the year folder")
drb = citydocs.read_drb(DRB)
check([(x["code"], x["name"], x["title"]) for x in drb] == [("2306", "The Falls Tower", "Signed advisory actions"),
                                                           ("2001", "1803 W 5th Avenue", "Signed recommendations")],
      f"board files, not agenda packets: {drb}")
check(citydocs.read_land_index(LAND) == ["https://my.spokanecity.org/projects/jones-preliminary-short-plat/",
                                         "https://my.spokanecity.org/projects/old-plat/"], "project pages listed")
jones = citydocs.read_land_page(JONES, "https://my.spokanecity.org/projects/jones-preliminary-short-plat/")
check(jones["docs"][1]["title"] == "Preliminary plat map (updated)", "sentence case")
check(jones["record"] == "Z25-397PSP" and jones["parcels"] == ["25233.0513"] and len(jones["docs"]) == 5, "the page's record, parcel and documents")
check(jones["docs"][0]["date"] == "2025-09-04" and jones["docs"][1]["date"] == "2025-08-20", "the decision's date from the page; a map's from its name")
check(citydocs.record_key("Z25-0062PPLT") == citydocs.record_key("z250062pplt") == ("25", 62, "PPLT"), "leading zeros don't matter")

# --- the cache ------------------------------------------------------------------------------
cache, notes = citydocs.load(fetch=PAGES.__getitem__, today="2026-12-09")
check(not notes and len(cache["he"]) == 4 and len(cache["land"]) == 2 and cache["land"][
      "https://my.spokanecity.org/projects/jones-preliminary-short-plat/"]["checked"] == "2026-12-09", "read and saved")
def down(url):
    raise OSError("city down")
cache2, notes = citydocs.load(fetch=down, today="2026-12-10")
check(len(cache2["he"]) == 4 and len(cache2["land"]) == 2 and len(notes) == 1 and "2026-12-09" in notes[0], "the saved copy when the city is down")
check(json.load(open(citydocs.CACHE))["checked"] == "2026-12-09", "a day the city is down doesn't touch the saved copy")
seen = []
citydocs.load(fetch=lambda u: (seen.append(u), PAGES[u])[1], today="2026-12-11")
check(not any("/projects/jones" in u for u in seen), "a project page read this week isn't read again")

# --- matching -------------------------------------------------------------------------------
P = lambda pid, **kw: dict({"id": pid, "name": pid.title(), "neighborhood": "Logan", "status": "Applied", "units": 12, "permits": []}, **kw)
projects = [
    P("illinois", permits=[{"id": "Z24-329CUP3", "opened": "2024-07-02"}]),
    P("jones", parcelId="25233.0513", permits=[{"id": "Z25-397PSP", "opened": "2025-06-01"}]),
    P("falls", name="Falls Tower", address="", permits=[{"id": "B2500821BLDC", "opened": "2025-01-10"}]),
    P("fifth", name="Fifth Ave Flats", address="1803 W 5th Ave"),
    P("same-parcel-later", parcelId="35042.4516", permits=[{"id": "B2600001BLDC", "opened": "2026-01-01"}]),
    P("nothing", permits=[{"id": "Z24-330CUP3"}], cityDocs=[{"source": "he"}]),
]
check(citydocs.link(projects, cache) == 4, "four projects matched")
by = {p["id"]: p for p in projects}
check(by["illinois"]["cityDocs"] == [{"source": "he", "record": "Z24-329CUP3",
                                      "docs": [{"title": "Decision", "url": f"{S}hearingexaminer/decisions/2024/z240329cup3-decision.pdf", "date": "2024"}]}],
      "a Hearing Examiner decision by record number")
g = by["jones"]["cityDocs"][0]
check(g["source"] == "landuse" and g["count"] == 5 and len(g["docs"]) == citydocs.DOCS_SHOWN and g["docs"][0]["title"] == "Decision",
      "a land-use page: decision first, the rest on the city's page")
check(by["falls"]["cityDocs"][0]["record"] == "2306" and by["fifth"]["cityDocs"][0]["record"] == "2001", "board files by name and by address")
check("cityDocs" not in by["same-parcel-later"], "a 2009 page on the same parcel isn't this project's")
check("cityDocs" not in by["nothing"], "a different record number matches nothing, and old links go")

# --- the project page -----------------------------------------------------------------------
html = project_facts.docs_section(dict(by["jones"], sepa=[{"record": "B2606838SEPA", "checklist": "https://x/checklist.pdf"}]))
check('id="documents"' in html and "City documents" in html, "the section")
check("The city issued a land-use decision on it on Sept. 4, 2025." in html, f"its summary: {html}")
check("City project page, 5 documents" in html and "Land-use review" in html and "Z25-397PSP" in html, "the group's head")
check("Environmental review (SEPA)" in html and "Environmental checklist" in html, "the SEPA checklist is one of the groups")
check("land-use project pages and SEPA review pages" in html, "the sources named")
check(project_facts.docs_section(P("bare")) == "", "no documents, no section")
check("Hearing Examiner issued a decision on it in 2024" in project_facts.docs_section(by["illinois"]), "a year when that's all the city gives")
check(project_facts.docs_section(P("bad", cityDocs=[{"source": "he", "docs": [{"title": "x", "url": "javascript:alert(1)"}]}])) == "",
      "only https links")

# --- Latest ---------------------------------------------------------------------------------
state = {}
day = "2026-12-09"
latest.observe(projects, state, day)                               # first run: takes note only
fresh = {"title": "Decision", "url": f"{S}hearingexaminer/decisions/2026/z260100cup3-decision.pdf", "date": "2026"}
by["illinois"]["cityDocs"][0]["docs"].insert(0, fresh)
by["jones"]["cityDocs"][0]["docs"].append({"title": "Amended decision", "url": "https://x/old.pdf", "date": "2024-01-01"})
posts, held = latest.observe(projects, state, "2026-12-10")
check([(x["kind"], x["project"], x["docSource"]) for x in posts] == [("document", "illinois", "he")], f"a new, recent decision posts: {posts}")
check(posts[0]["text"] == "Hearing Examiner decision posted for Illinois, 12 homes in Logan." and posts[0]["url"] == fresh["url"],
      "its sentence and link")
posts, _ = latest.observe(projects, state, "2026-12-11")
check(posts == [], "once")
old = {"snapshot": {p["id"]: {k: v for k, v in latest.snap(p).items() if k != "docs"} for p in projects}, "since": "2026-12-01"}
posts, _ = latest.observe(projects, old, "2026-12-11")
check(not [x for x in posts if x["kind"] == "document"], "a snapshot from before this feature posts nothing")

print(f"test_citydocs: {ok} checks passed")
