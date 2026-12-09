"""sepa.py (issue 156): the city's SEPA page (checklist links by record
number, a digit missing from the city's folder name, the saved copy when the
city is down), reading checklists (typed text, fillable forms; real PDFs in
sepa-checklists/ when present), filling blanks only, matching a checklist to
its project, and /admin/'s list of numbers that disagree. No network."""
import json, os, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import sepa

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

tmp = tempfile.mkdtemp()
os.chdir(tmp)
os.makedirs("data")

# --- the city's SEPA page ----------------------------------------------------------------
BASE = "https://static.spokanecity.org/documents/business/commercial/sepa/"
PAGE = f"""<html><body><h1>SEPA</h1>
<a href="{BASE}b2606838sepa-timberline-apartments/b2606838sepa-timberline-apartments-notice-of-application.pdf">Notice</a>
<a href="{BASE}b2606838sepa-timberline-apartments/b2606838sepa-timberline-apartments-environmental-checklist.pdf">Checklist</a>
<a href="{BASE}b250976sepa-bethany-village/b250976sepa-bethany-village-checklist.pdf">Bethany</a>
<a href="{BASE}b2612652-threshold-apartments-and-ben-burr-townhomes/b2612652sepa-threshold-apartments-and-ben-burr-townhomes-environmental-checklist.pdf">Threshold</a>
<a href="{BASE}b2610421sepa-market-st-market/b2610421sepa-market-st-market-dns.pdf">Decision only</a>
<a href="/business/commercial/sepa/2025/">2025</a>
</body></html>"""
reviews = sepa.read_index(PAGE)
check(reviews["2606838"]["checklist"].endswith("timberline-apartments-environmental-checklist.pdf"), "the checklist, not the notice")
check(reviews["2606838"]["files"] == 2, "a review's files counted")
check("2612652" in reviews, "record number from the file when the folder lacks 'sepa'")
check("2610421" not in reviews, "a review with no checklist isn't listed")
check(sepa.find("2520976", reviews)["checklist"].endswith("bethany-village-checklist.pdf"), "a digit missing from the city's name still matches")
check(sepa.find("2520977", reviews) is None, "but not a different record")

got, note = sepa.load_index(fetch=lambda url: PAGE, today="2026-12-04")
check(len(got) == 3 and not note, "today's page read")
saved = json.load(open(sepa.INDEX_CACHE))
check(saved["checked"] == "2026-12-04", "saved for later")
def down(url):
    raise OSError("city down")
got, note = sepa.load_index(fetch=down, today="2026-12-05")
check(len(got) == 3 and "didn't load" in note and "2026-12-04" in note, "the saved copy when the city is down")
got, note = sepa.load_index(fetch=lambda url: "<html>maintenance</html>", today="2026-12-06")
check(len(got) == 3 and note, "an empty page doesn't wipe the saved copy")

projects = [
    {"id": "B2607178BLDC", "name": "The Timberline Apartments", "permits": [
        {"id": "B2607178BLDC", "type": "Commercial Building New"},
        {"id": "B2606838SEPA", "type": "SEPA Review"}], "units": None, "fields": [{"label": "Stage", "value": "Applied"}]},
    {"id": "hand-bethany", "name": "Bethany Village", "permits": [{"id": "B2520976SEPA"}], "units": 22,
     "fields": [{"label": "Housing units", "value": "22"}]},
    {"id": "other", "name": "Other", "permits": [{"id": "B2600000BLDC"}], "sepa": [{"record": "X", "checklist": "old"}]},
]
check(sepa.link(projects, reviews) == 2, "two projects linked")
check(projects[0]["sepa"] == [{"record": "B2606838SEPA", "checklist": reviews["2606838"]["checklist"]}], "link to the city's copy")
check(projects[1]["sepa"][0]["record"] == "B2520976SEPA", "linked despite the city's typo")
check("sepa" not in projects[2], "an old link goes when the review does")

# --- reading a checklist's answers -------------------------------------------------------------
TEXT = """1 OF 20 Evaluation for Agency Use Only A. BACKGROUND
1. Name of proposed project: Moody Apartments
2. Applicant: Whipple Consulting Engineers, Inc.
4. Location of Project: Address: 5408 S. Freya Street Tax Parcel Number(s): 34032.0402
5. Date checklist prepared: February 4, 2026
12. Give brief, complete description of your proposal, including the proposed uses and the size of the project and
site. There are several questions later in this checklist that ask you to describe certain aspects of your
proposal. You do not need to repeat those answers on this page.
This project proposes the development of one 24-unit apartment complex on approximately 0.71 acres in the
R1 Zone. Building the 3-story, 24-unit structure.
13. Location of the proposal: Give sufficient information
9. Housing a. Approximately how many units would be provided, if any? Indicate whether high, middle, or low-income
housing. Approximately 24 additional middle-income housing units are proposed to be provided with this project.
b. Approximately how many units, if any, would be eliminated? None.
10. Aesthetics a. What is the tallest height of any proposed structure(s), not including antennas; what is the principal
exterior building material(s) proposed? Maximum height as allowed by code, 40'. Exteriors may be wood.
b. What views in the immediate vicinity would be altered?
c. How many additional parking spaces would the completed project or non-project proposal have? How
many would the project or proposal eliminate? The project proposes approximately 36 parking spaces, of which
one is proposed to be a standard ADA parking space. No formal spaces will be eliminated.
d. Will the proposal require any new roads?"""
found = sepa.parse(sepa.answers_from_text(TEXT))
check(found["units"] == 24, f"homes from the Housing answer: {found}")
check(found["stories"] == 3, "stories from the description")
check(found["parking"] == 36, "parking from its answer")
check("heightFt" not in found, "'maximum allowed by code' isn't a height")
check(found["parcels"] == ["34032.0402"], "parcel")
check(found["name"] == "Moody Apartments", "name")
check("additional middle-income housing units" in found["evidence"]["units"], "the words it came from")

FIELDS = [("Name of proposed project", "NEPDA Mixed-Use Wellesley"), ("Tax Parcel Numbers", "36343.3007"),
          ("aspects of your proposal You do not need to repeat those answers on this page 1", "0.48 acre site that will house a 3 story, 27,000sf mixed use building."),
          ("aspects of your proposal You do not need to repeat those answers on this page 2", "A 5,800sf tenant space for a child care facility."),
          ("income housing 1", "The project will provide 28 one-bedroom and 7 two-bedroom residential units that will be a mix of workfoce"),
          ("income housing 2", "and affordable housing."), ("income housing 1_2", "None"),
          ("exterior building materials proposed 1", "48ft.  Exterior building materials will be concrete"),
          ("How many would the project proposal eliminate 1", "Project will add 9 parking spaces.  There is currently no parking on the site.")]
found = sepa.parse(sepa.answers_from_fields(FIELDS))
check(found["units"] == 35 and found["unitMix"] == "28 one-bedroom, 7 two-bedroom", f"a bedroom mix adds up: {found}")
check(found["sqft"] == 27000, "the building's floor area, not the tenant space")
check(found["stories"] == 3 and found["parking"] == 9 and found["heightFt"] == 48, "stories, parking, a real height")
found = sepa.parse({"housing": "This project proposes approximately 54 housing units (43 apartment units + 11 townhomes).",
                    "parking": "The apartment project will construct 13 onsite parking stalls to complement the existing 10"})
check(found["units"] == 54 and found["parking"] == 13, "the OCR'd Threshold answers")
check(sepa.parse({"description": "Construction of a 2.98 acre site"}).get("sqft") is None, "acres aren't floor area")
check(sepa.project_hint("B2607178BLDC--scan.pdf") == "B2607178BLDC" and sepa.project_hint("b2606838sepa-x.pdf") == "", "upload's project")

# --- reading the folder: once per file, retried when it failed ----------------------------------
os.makedirs("inbox")
open("inbox/b2606838sepa-timberline.pdf", "wb").write(b"%PDF-1 a")
open("inbox/B2607178BLDC--scan.pdf", "wb").write(b"%PDF-1 b")
calls = []
def reader(path):
    calls.append(os.path.basename(path))
    if "scan" in path:
        raise RuntimeError("it's a scan and OCR isn't available here")
    return {"method": "text", "units": 29, "parking": 40, "stories": 3, "evidence": {}}
out = sepa.read_all("inbox", "data/x.json", reader)
check(out["b2606838sepa-timberline.pdf"]["record"] == "B2606838SEPA", "record from the file name")
check(out["B2607178BLDC--scan.pdf"]["project"] == "B2607178BLDC" and "OCR" in out["B2607178BLDC--scan.pdf"]["error"], "a failure noted")
calls.clear()
sepa.read_all("inbox", "data/x.json", reader)
check(calls == ["B2607178BLDC--scan.pdf"], "read once; a failure is tried again")

# --- filling blanks, never overwriting; the admin list -------------------------------------------
extracts = {
    "b2606838sepa-timberline.pdf": {"record": "B2606838SEPA", "units": 29, "stories": 3, "parking": 40, "sqft": 30000},
    "hand-bethany--b250976sepa.pdf": {"project": "hand-bethany", "units": 24, "parking": 30},
    "b2699999sepa-nowhere.pdf": {"record": "B2699999SEPA", "units": 10, "parcels": ["99999.9999"]},
    "broken.pdf": {"error": "couldn't be read yet (bad file)"},
}
n, notes = sepa.fill(projects, extracts)
t = projects[0]
check(t["units"] == 29 and t["unitsSource"] == sepa.SOURCE and t["stories"] == 3, "blank homes and stories filled")
labels = [f["label"] for f in t["fields"]]
check(labels == ["Stage", "Housing units", "Stories", "Floor area", "Parking stalls"], f"fields in the page's order: {labels}")
check(next(f for f in t["fields"] if f["label"] == "Floor area") == {"label": "Floor area", "value": "30,000 sq ft", "kind": "text", "source": sepa.SOURCE}, "with their source")
b = projects[1]
check(b["units"] == 22, "a number already on the map stays")
check(any(f["label"] == "Parking stalls" and f["value"] == "30" for f in b["fields"]), "the blank parking filled")
check(any("broken.pdf" in x for x in notes), "an unreadable file noted")
rows = sepa.review(projects, extracts, "data/review.json")
by = {r["file"]: r for r in rows}
check(by["hand-bethany--b250976sepa.pdf"]["differs"] == [{"key": "units", "label": "Housing units", "map": 22, "checklist": 24}], "the disagreement listed")
check(by["b2606838sepa-timberline.pdf"]["differs"] == [], "nothing to decide once filled")
check(by["b2699999sepa-nowhere.pdf"]["project"] == "", "an unmatched checklist listed without a project")
check(by["broken.pdf"]["error"], "and an unreadable one")
check(json.load(open("data/review.json")) == rows, "written for /admin/")
rows = sepa.review(projects, extracts, "data/review.json", kept={("hand-bethany", "units", 24)})
check({r["file"]: r for r in rows}["hand-bethany--b250976sepa.pdf"]["differs"] == [], "a number you kept isn't listed")

# Keep, saved as an edit with no project (edits.py)
import edits
os.makedirs("edits/2026/12")
def save(name, body):
    json.dump(dict({"at": "2026-12-05T08:00:00Z", "by": "x", "set": {}, "was": {}, "unset": [], "note": ""}, **body),
              open(f"edits/2026/12/{name}.json", "w"))
save("a", {"project": "sepa-keep-B2606909BLDC--units--54", "set": {"hidden": True}})
save("b", {"project": "sepa-keep-hand-x--parking--13", "set": {"hidden": True}})
save("c", {"project": "sepa-keep-hand-x--parking--13", "unset": ["hidden"]})
check(edits.kept_checklist_numbers("edits") == {("B2606909BLDC", "units", 54)}, "kept numbers read; an undone one dropped")
kept_out, warns = edits.apply([], lambda s: s, lambda s: 0, edits_dir="edits")
check(not any("sepa-keep" in w for w in warns), f"not treated as a missing project: {warns}")

# --- on the project page ----------------------------------------------------------------------
import project_facts as pf
html = pf.docs_section(projects[0])
check('id="documents"' in html and 'href="https://static.spokanecity.org/' in html and "Environmental checklist" in html
      and 'href="/glossary#g-sepa"' in html, f"the page links the city's checklist under City documents (issue 290): {html}")
check(pf.docs_section({"sepa": [{"record": "B1SEPA", "checklist": "javascript:alert(1)"}]}) == "", "only https links")
two = pf.docs_section({"sepa": [{"record": "B2600001SEPA", "checklist": "https://a/1.pdf"}, {"record": "B2600002SEPA", "checklist": "https://a/2.pdf"}]})
check("B2600001SEPA" in two and "B2600002SEPA" in two, "two reviews named by record")
park = next(f for f in t["fields"] if f["label"] == "Parking stalls")
check("From the SEPA environmental checklist" in pf.field_value(park, t), "filled numbers say where they came from")
check(pf.units_note(t) == ("From the SEPA environmental checklist", False), "and homes too")
lead, sections, foot = pf.body(dict(t, permits=t["permits"], autoAdded=True), pf.Links())
check('id="documents"' in sections and "Environmental checklist" in sections.split('id="documents"')[1], "under City documents")

# --- the real checklists, when they're in the repository -------------------------------------
REAL = {"b2601651sepa-moody-apartments-environmental-checklist.pdf": dict(units=24, stories=3, parking=36),
        "b2606838sepa-timberline-apartments-environmental-checklist.pdf": dict(units=29, stories=3, parking=40),
        "b2504980sepa-mixed-use-wellesley-environmental-checklist.pdf": dict(units=35, stories=3, parking=9, sqft=27000, heightFt=48)}
try:
    import pdfplumber, pikepdf  # noqa: F401
    have = True
except ImportError:
    have = False
for name, want in REAL.items():
    path = os.path.join(REPO, "sepa-checklists", name)
    if have and os.path.exists(path):
        got = sepa.read_checklist(path)
        check(all(got.get(k) == v for k, v in want.items()), f"{name}: {got}")

print(f"{ok} checks passed")
