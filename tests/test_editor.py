"""The editor (editor.js, admin/): the pencil only in a signed-in browser, the
form's values, what Save sends, errors, Hide, Reset, the pending dot, phones,
and the /admin/ page. /api/ is faked; the real functions are tested in
test_functions.py."""
import json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

SHOTS = os.path.join(os.path.dirname(__file__), ".shots")
os.makedirs(SHOTS, exist_ok=True)

site, data = make_site(with_facts=True)
shutil.copy(os.path.join(REPO, "editor.js"), site)
shutil.copy(os.path.join(REPO, "merge-panel.js"), site)   # the merge panel (issue 201)
shutil.copytree(os.path.join(REPO, "admin"), os.path.join(site, "admin"))
os.makedirs(os.path.join(site, "data"), exist_ok=True)
projects = data["projects"]
# Real edits on the live site mark projects "edited". Start with none, so the
# projects picked below can't change when someone edits the site (a pick by
# position once landed on the project holding the fake history: issue #41).
for p in projects:
    p.pop("edited", None)
    p.pop("editedAt", None)
detailed = next(p for p in projects if any(f["label"] == "Floor area" for f in p["fields"]))
# One project already edited, one with a picture, for Reset and permissions:
# never the detailed one, which gets its own history and notes below.
edited, pictured = [p for p in projects if p["id"] != detailed["id"]][:2]
edited["edited"] = ["units"]
edited["unitsSource"] = "edited by hand on 2026-11-20"
pictured["imageUrl"] = "/media/x.jpg"
# The project the "Part of" rows point at (merge, issue 201).
projects.append({"id": "some-project", "name": "Dalke Commons", "address": "2700 E Dalke Ln", "lat": 47.7120, "lng": -117.3650,
                 "status": "Applied", "units": 44, "permitNumbers": ["B25M0001PDEV"], "description": "Townhouses on Dalke Lane",
                 "fields": [], "permits": [],
                 # Automatic news links (#15, Phase 2): read-only rows with Keep and Remove.
                 "newsAuto": [{"url": "https://spokesman.com/stories/2026/may/01/the-dirt-dalke", "headline": "The Dirt: Townhomes on Dalke",
                               "outlet": "The Spokesman-Review", "date": "2026-05-01"},
                              {"url": "https://khq.com/news/dalke", "headline": "Dalke townhomes", "outlet": "KHQ", "date": "2026-04-01"}]})
json.dump(data, open(os.path.join(site, "projects.json"), "w"))
json.dump([{"id": "gone-one", "name": "Gone One", "at": "2026-11-20T10:00:00Z"}], open(os.path.join(site, "data", "hidden.json"), "w"))
# History and build notes for the detailed project (phase 3).
HIST = [
    {"at": "2026-11-20T10:00:00Z", "file": "a.json", "set": {"units": 50}, "was": {"units": 44}, "unset": [], "note": "First count"},
    {"at": "2026-11-21T10:00:00Z", "file": "b.json", "set": {"units": 60, "stories": 4}, "was": {"units": 50, "stories": None}, "unset": [], "note": ""},
    {"at": "2026-11-22T10:00:00Z", "file": "c.json", "set": {}, "was": {"stories": 4}, "unset": ["stories"], "note": "Back to the city's"},
]
json.dump({detailed["id"]: HIST}, open(os.path.join(site, "data", "edit-history.json"), "w"))
CANDS = [
    {"key": "B2610907BLDC", "source": "weekly permit report", "permits": ["B2610907BLDC"], "name": "Khinda 4-unit Apartments",
     "address": "3133 N Stuart", "units": 3, "estCost": 250000, "date": "2026-07-27", "status": "Approved",
     "description": "Change of use from a house to 4 apartments.", "parcelId": "35084.1234", "reportUrl": "https://example.gov/r.pdf",
     "confidence": "sure", "unsure": []},
    {"key": "B25M0067PDEV", "source": "monthly permit report (Significant PDEV & MFTEs, as of 2026-05-31)", "permits": ["B25M0067PDEV"],
     "name": "Canyon Bluff Apartments", "address": "", "units": 168, "estCost": None, "date": "2026-05-31", "status": "Pre-Application",
     "description": "", "parcelId": "", "reportUrl": "", "confidence": "likely", "unsure": ["no parcel"]},
    {"key": "FILE-X", "kind": "fix", "source": "your project file: no map location", "permits": [], "name": "Unplaced File",
     "address": "", "units": 4, "date": "", "status": "Applied", "url": "https://github.com/x", "confidence": "hand", "unsure": []},
    # Grouped, filled in from the city's map, and near a project on the map (issue 124).
    {"key": "B2503736BLDC", "source": "monthly permit report (Raw Data, as of 2026-08-01)", "permits": ["B2503736BLDC", "B2503879BLDR"],
     "name": "Kodiak Lacey Townhouses", "address": "2715 E Dalke Ln", "units": 4, "estCost": None, "date": "2026-08-01",
     "status": "Approved", "description": "", "parcelId": "36321.0101", "reportUrl": "", "projectType": "Townhomes",
     "url": "https://aca.spokanepermits.org/CitizenAccess/Cap/CapDetail.aspx?capID3=00123", "lat": 47.7123456, "lng": -117.3654321,
     "members": [{"permit": "B2503736BLDC", "address": "2715 E Dalke Ln", "units": 3}, {"permit": "B2503879BLDR", "address": "2778 E Dalke Ln", "units": 1}],
     "partOf": {"id": "some-project", "name": "Dalke Commons"}, "stories": 3, "confidence": "likely", "unsure": ["may be part of Dalke Commons"],
     "found": [{"label": "Pin from the address"}, {"label": "MFTE contract (2025-02, 4 homes)", "url": "https://example.gov/agenda.pdf"}]},
    # Merge (issue 201, phase 2): another permit near Dalke Commons, and another contract project.
    {"key": "B2503999BLDC", "source": "monthly permit report (Raw Data, as of 2026-08-01)", "permits": ["B2503999BLDC"],
     "name": "Dalke Commons Phase 2", "address": "2730 E Dalke Ln", "units": 6, "date": "2026-08-01", "status": "Applied",
     "description": "New 6-unit townhouse building", "reportUrl": "", "lat": 47.7121, "lng": -117.3641,
     "partOf": {"id": "some-project", "name": "Dalke Commons"}, "confidence": "likely", "unsure": ["may be part of Dalke Commons"]},
    {"key": "CONTRACT-P2P-308-W-5TH-AVE", "kind": "contract", "projectId": "p2p-308-w-5th-ave", "name": "Koz on West 5th",
     "address": "308 W 5th Ave", "units": 210, "date": "2026-10-07", "status": "Pre-Application", "permits": [], "unsure": [],
     "source": "added from its city Parking 2 People contract", "url": ""},
    # No pin (issue 197, phase 3): one with a permit to place here, one award with none.
    {"key": "B2699999BLDC", "source": "monthly permit report (Raw Data, as of 2026-11-01)", "permits": ["B2699999BLDC"],
     "name": "Post Street Flats", "address": "10 N Post St", "units": 12, "date": "2026-11-01", "status": "Applied",
     "description": "", "parcelId": "", "reportUrl": "https://example.gov/m.pdf", "confidence": "hand", "unsure": ["no pin"], "lat": None},
    {"key": "AWARD-CHALICE", "kind": "place", "source": "affordable-housing award: no address to place it", "permits": [],
     "name": "Chalice Place", "address": "", "units": None, "date": "2026", "status": "Applied", "unsure": []},
    # Build notes as rows (issue 197, phase 4): a project added from a contract, an edit whose project is gone.
    {"key": "CONTRACT-MFTE-1-W-MAIN-AVE", "kind": "contract", "projectId": "mfte-1-w-main-ave", "name": "1 W Main Ave Multifamily",
     "address": "1 W Main Ave", "units": 8, "date": "2026-11-02", "status": "Pre-Application", "permits": [], "unsure": [],
     "source": "added from its city MFTE contract", "url": "https://example.gov/c.pdf"},
    {"key": "EDIT-2026-12-20261204T021953Z-plat-york", "kind": "orphan", "name": 'Edit for "plat-york"', "address": "", "units": None,
     "date": "2026-12-04", "status": "", "permits": [], "unsure": [], "description": "units",
     "source": "no project has that id, and the edit lists no permit numbers, so it changes nothing on the map",
     "url": "https://github.com/x/blob/main/data/edits/2026/12/20261204T021953Z-plat-york.json"},
]
json.dump(CANDS, open(os.path.join(site, "data", "candidates.json"), "w"))
json.dump({"dropped": {"detached single-family houses (issue 123)": 54, "report total lines": 1},
           "autoPublish": {"on": False, "reviewBy": "2026-12-16"}},
          open(os.path.join(site, "data", "candidate-report.json"), "w"))
json.dump({"builtAt": "2026-11-27T19:00:00Z", "projects": {detailed["id"]: [f"{detailed['name']}: you set 60 units; city permit report says 44. Yours is shown."]},
           "other": ["Monthly: Canyon Bluff Apartments (168 units) has no street address. Not mapped."]},
          open(os.path.join(site, "data", "build-notes.json"), "w"))

# Permit reports on /admin/ (issues #38, #57).
import datetime as _dt
_last = (_dt.date.today() - _dt.timedelta(days=6)).isoformat()
REPORTS = {"indexUrl": "https://example.gov/",
           "weekly": {"latest": {"week": _last, "file": f"daily-activity-report-{_last}.pdf", "to": _last, "url": f"https://example.gov/w-{_last}.pdf"}, "count": 5,
                      "next": {"week": "2026-11-29", "links": [{"date": "2026-11-29", "label": "Sun., Nov. 29", "url": "https://example.gov/w-2026-11-29.pdf"},
                                                                {"date": "2026-11-30", "label": "Mon., Nov. 30", "url": "https://example.gov/w-2026-11-30.pdf"}]},
                      "expected": "2026-11-29", "overdue": True,
                      "missing": [{"week": "2026-11-15", "label": "Week ending Nov. 15", "links": [
                          {"date": "2026-11-15", "label": "Sun., Nov. 15", "url": "https://example.gov/a.pdf"},
                          {"date": "2026-11-16", "label": "Mon., Nov. 16", "url": "https://example.gov/b.pdf"}]}]},
           "monthly": {"latest": "2026-10", "count": 1, "expected": "2026-10", "overdue": False, "missing": [],
                       "latestUrl": "https://example.gov/m-2026-10.pdf", "next": {"month": "2026-11", "url": "https://example.gov/m-2026-11.pdf"}},
           "gazette": {"indexUrl": "https://example.gov/g/", "latest": "2026-11-18", "count": 1, "expected": "2026-11-25",
                       "latestUrl": "https://example.gov/g-2026-11-18.pdf", "next": {"date": "2026-11-25", "url": "https://example.gov/g-2026-11-25.pdf"},
                       "overdue": True, "missing": [{"date": "2026-10-07", "label": "Oct. 7, 2026", "url": "https://example.gov/g1.pdf"},
                                                    {"date": "2026-11-25", "label": "Nov. 25, 2026", "url": "https://example.gov/g2.pdf"}]}}
json.dump(REPORTS, open(os.path.join(site, "data", "report-status.json"), "w"))
json.dump([{"id": "some-project", "name": "Dalke Commons", "yours": 44, "city": 52, "since": "2026-12-01",
            "source": "city permit report", "editedAt": "2026-11-27T10:00:00Z"}],
          open(os.path.join(site, "data", "unit-updates.json"), "w"))
# AI descriptions (issue 204): two new this fortnight, one too old to list.
_today = _dt.date.today().isoformat()
json.dump([{"id": "desc-a", "name": "Cook St Sixplex", "ai": "A new sixplex apartment building.", "city": "Cook St 6-Plex New 6-Plex apartment building.", "since": _today},
           {"id": "desc-b", "name": "Riverpoint", "ai": "A new five-story apartment building with 64 homes.", "city": "New 5 Story Apartment Building 64 Residences.", "since": _today},
           {"id": "desc-old", "name": "Old One", "ai": "Old.", "city": "OLD.", "since": "2026-01-01"}],
          open(os.path.join(site, "data", "description-review.json"), "w"))
# News to review (#15, Phase 3): story A might fit two projects; story B was
# already rejected for the detailed project, so it doesn't list.
STORY_A, STORY_B = "https://spokesman.com/stories/2026/may/03/the-dirt-a", "https://spokanejournal.com/articles/9-b"
detailed["newsHidden"] = [STORY_B]
json.dump(data, open(os.path.join(site, "projects.json"), "w"))
json.dump([{"project": "some-project", "permits": [], "url": STORY_A, "link": STORY_A, "headline": "The Dirt: Two projects on Dalke",
            "outlet": "The Spokesman-Review", "date": "2026-05-03", "tier": "possible", "why": "address 2700 e dalke, in a story whose headline isn't about housing", "firstSeen": _today},
           {"project": detailed["id"], "permits": [], "url": STORY_A, "link": STORY_A, "headline": "The Dirt: Two projects on Dalke",
            "outlet": "The Spokesman-Review", "date": "2026-05-03", "tier": "possible", "why": "address 1 n x (headline only)", "firstSeen": _today},
           {"project": detailed["id"], "permits": [], "url": STORY_B, "link": STORY_B, "headline": "Old news",
            "outlet": "Spokane Journal of Business", "date": "2026-04-01", "tier": "possible", "why": "address 1 n x", "firstSeen": _today}],
          open(os.path.join(site, "data", "news-candidates.json"), "w"))
# The news says otherwise (issue 442): a home count, and one settled since the list was made.
json.dump([{"project": "some-project", "url": STORY_A, "link": STORY_A, "headline": "Dalke grows", "outlet": "The Spokesman-Review",
            "date": "2026-11-03", "field": "units", "says": 61, "ours": next(p for p in data["projects"] if p["id"] == "some-project")["units"]},
           {"project": "some-project", "url": STORY_B, "link": STORY_B, "headline": "Settled", "outlet": "KREM",
            "date": "2026-11-02", "field": "status", "says": "Complete", "ours": "Not its stage"}],
          open(os.path.join(site, "data", "news-conflicts.json"), "w"))
# Accela exports (issue 158)
json.dump({"types": {"Commercial Building New": {"records": 1120, "asOf": "2026-12-04"},
                     "SEPA Review": {"records": 151, "asOf": "2026-09-01"}}, "files": {}},
          open(os.path.join(site, "data", "accela-exports.json"), "w"))
# SEPA checklists (issue 156): one that disagrees with the map, one not matched.
json.dump([{"file": "b2612652sepa-threshold.pdf", "read": "2026-12-04", "method": "ocr", "error": "", "record": "B2612652SEPA",
            "project": "sepa-project", "name": "The Threshold", "found": {"units": 54, "parking": 13}, "unitMix": "",
            "heightFt": None, "evidence": {}, "differs": [{"key": "units", "label": "Housing units", "map": 43, "checklist": 54},
                                                           {"key": "parking", "label": "Parking stalls", "map": 10, "checklist": 13}]},
           {"file": "scan.pdf", "read": "2026-12-03", "method": "text", "error": "", "record": "", "project": "", "name": "",
            "found": {"units": 8}, "unitMix": "", "heightFt": None, "evidence": {}, "differs": []}],
          open(os.path.join(site, "data", "sepa-review.json"), "w"))

posts = []
linkinfo = []
uploads = []
reports = []
api = {"me": (200, {"email": "spokanerising@gmail.com"}), "edit": (200, None), "upload": (200, None)}

def fake_api(route):
    url = route.request.url
    if "/api/project" in url:
        posts.append({"add": json.loads(route.request.post_data)})
        status, reply = api.get("project", (200, None))
        reply = reply or {"ok": True, "id": "hand-new-place", "at": "2026-11-27T19:30:00Z"}
        return route.fulfill(status=status, content_type="application/json", body=json.dumps(reply))
    if "/api/report" in url:
        reports.append({"url": url, "body": route.request.post_data_buffer})
        q = url.split("?", 1)[1]
        name = (q.split("date=")[1] + ".pdf" if "date=" in q else q.split("month=")[1] + ".pdf" if "month=" in q
                else "sepa.pdf")
        return route.fulfill(status=200, content_type="application/json",
                             body=json.dumps({"ok": True, "path": f"permit-reports/x-{name}", "bytes": 9}))
    if "/api/upload" in url:
        body = route.request.post_data_buffer
        uploads.append({"url": url, "type": route.request.headers.get("content-type"), "body": body})
        status, reply = api["upload"]
        if reply is None:
            ext = "pdf" if body[:5] == b"%PDF-" else "jpg"
            reply = {"ok": True, "url": f"https://site.test/media/x/20261127T190000Z-0000000{len(uploads)}.{ext}", "bytes": len(body)}
        return route.fulfill(status=status, content_type="application/json", body=json.dumps(reply))
    if "/api/linkinfo" in url:   # "Fill in from link" (#88)
        linkinfo.append(json.loads(route.request.post_data))
        return route.fulfill(status=200, content_type="application/json",
                             body=json.dumps({"headline": "The missing middle arrives", "outlet": "The Inlander", "date": "2026-11-03"}))
    if "/api/inbox" in url:    # From readers (issue 269), tested in test_reader_submissions.py
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"waiting": [], "done": []}))
    if "/api/visitors" in url:   # the header's "visits this week" link, tested in test_visitors.py
        return route.fulfill(status=503, content_type="application/json", body='{"error":"setup"}')
    if "/api/errors" in url:   # the admin page's reader-error list (#79)
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"days": 7, "reports": 0, "errors": []}))
    name = "me" if url.endswith("/api/me") else "edit"
    status, body = api[name]
    if name == "edit":
        posts.append(json.loads(route.request.post_data))
        if body is None:
            body = {"ok": True, "at": "2026-11-27T18:00:00Z", "path": "data/edits/x.json"}
        if body == "HTML":   # Cloudflare's own error page, not the function's JSON
            return route.fulfill(status=status, content_type="text/html", body="<h1>Error 1101</h1>")
    route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

with sync_playwright() as pw:
    b = pw.chromium.launch()

    # ---- not signed in: no editor at all --------------------------------
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    wire(pg, site)
    asked = []
    pg.on("request", lambda r: asked.append(r.url))
    pg.goto(f"{SITE}/?p={detailed['id']}")
    pg.wait_for_selector("#detail-tools [data-copy-project]")
    check(pg.locator("[data-edit-project]").count() == 0, "no pencil for the public")
    check(not any("editor.js" in u or "/api/" in u for u in asked), "editor.js and /api/ never requested")
    ctx.close()

    # ---- signed in ---------------------------------------------------------
    ctx = b.new_context(viewport={"width": 1280, "height": 900})
    ctx.add_init_script("localStorage.setItem('sip-editor', '1')")
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    pg.route(f"{SITE}/api/**", fake_api)
    pg.goto(f"{SITE}/?p={detailed['id']}")
    pg.wait_for_selector("[data-edit-project]")
    check(pg.locator("#detail-tools [data-edit-project]").get_attribute("aria-label") == "Edit this project", "pencil labelled")
    pg.wait_for_function("document.body.dataset.editor === 'in'")

    # Opening and saving without changes sends nothing, for every project.
    spurious = pg.evaluate("""async () => {
      const res = await fetch('projects.json'); const data = await res.json();
      const bad = [];
      for (const p of data.projects) {
        SIPEditor.open(p);
        const d = document.querySelector('dialog.editor');
        d.querySelector('form').requestSubmit();
        const msg = d.querySelector('.editor__msg').textContent;
        if (!/Nothing has changed/.test(msg)) bad.push(p.id + ': ' + msg);
        d.close();
      }
      return bad; }""")
    check(spurious == [] and posts == [], f"no spurious changes: {spurious[:5]}")

    # The form shows the project's values.
    pg.click("[data-edit-project]")
    dlg = pg.locator("dialog.editor")
    check(dlg.is_visible(), "dialog open")
    check(pg.evaluate("document.activeElement.id") == "ed-name", "focus on the first field")
    val = lambda k: pg.input_value(f"#ed-{k}")
    check(val("name") == detailed["name"], "name filled")
    check(val("status") == detailed["status"], "stage filled")
    check(val("units") == (str(detailed["units"]) if detailed.get("units") is not None else ""), "units filled")
    sqft = next(f["value"] for f in detailed["fields"] if f["label"] == "Floor area")
    check(val("sqft") == "".join(c for c in sqft if c.isdigit()), f"floor area filled from {sqft}")
    stage_options = pg.eval_on_selector_all("#ed-status option", "os => os.map(o => o.textContent)")
    check(stage_options == [s["name"] for s in data["stages"]], "six stages offered")
    pg.screenshot(path=os.path.join(SHOTS, "editor-desktop.png"))

    # Save sends only what changed, with the old values and the permits.
    pg.fill("#ed-units", "1,234")
    pg.select_option("#ed-status", "Complete")
    pg.fill("#ed-sourceUrls", "https://a.example\n\nhttps://b.example ")
    pg.fill("#ed-note", "Checked with the developer")
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    check(len(posts) == 1, "one save")
    sent = posts[-1]
    check(sent["project"] == detailed["id"] and sent["permits"] == detailed["permitNumbers"], "id and permits sent")
    check(sent["set"] == {"units": 1234, "status": "Complete", "sourceUrls": ["https://a.example", "https://b.example"]}, f"set {sent['set']}")
    check(sent["was"]["status"] == detailed["status"] and sent["unset"] == [] and sent["note"] == "Checked with the developer", f"was/unset/note {sent}")
    check("live" not in pg.locator("#toast").inner_text() and "Saved" in pg.locator("#toast").inner_text(), "saved notice")
    check(pg.locator("[data-edit-project].is-pending").count() == 1, "pending dot after save")
    pending = pg.evaluate("JSON.parse(localStorage.getItem('sip-editor-pending'))")
    check(pending and pending[0]["id"] == detailed["id"], "pending remembered")

    # Errors stay in the form.
    api["edit"] = (400, {"error": "units should be a whole number."})
    pg.click("[data-edit-project]")
    pg.fill("#ed-stories", "7")
    pg.click("[data-save]")
    pg.wait_for_function("document.querySelector('.editor__msg').textContent.includes('whole number')")
    check(dlg.is_visible() and pg.locator(".editor__msg.is-bad").count() == 1, "server error shown, form kept")
    api["edit"] = (503, {"error": "The editor isn't set up yet: GITHUB_TOKEN is missing."})
    pg.click("[data-save]")
    pg.wait_for_function("document.querySelector('.editor__msg').textContent.includes('GITHUB_TOKEN')")
    check(pg.locator(".editor__msg").inner_text() == "The editor isn't set up yet: GITHUB_TOKEN is missing.", "error text shown once-escaped")
    # A server crash isn't a sign-in that ran out (#79).
    api["edit"] = (500, "HTML")
    pg.click("[data-save]")
    pg.wait_for_function("document.querySelector('.editor__msg').textContent.includes('server had a problem')")
    check(pg.locator(".editor__msg a[href='/admin/']").count() == 0, "a server crash doesn't send you to sign in")
    api["edit"] = (401, {"error": "Not signed in."})
    pg.click("[data-save]")
    pg.wait_for_selector(".editor__msg a[href='/admin/']")
    check(pg.locator(".editor__msg a[target=_blank]").count() == 1, "sign-in link opens in a new tab")
    check(val("stories") == "7", "typed value kept after an error")
    api["edit"] = (200, None)
    pg.click("[data-close] >> nth=0")

    # In the news (#88): three slots; the outlet fills from the address, a
    # Spokane Rising address ticks the column box, "Fill in from link" reads
    # the page, and Save sends only the filled slots.
    n = len(posts)
    pg.evaluate("SIPEditor.open(SIPApp.projectById(arguments[0]))".replace("arguments[0]", json.dumps(detailed["id"])))
    check(pg.locator(".ednews:not(.edinc) .ednews__item").count() == 3, "three news slots")
    slot = pg.locator(".ednews:not(.edinc) .ednews__item").first
    slot.locator("[data-n=url]").fill("https://www.inlander.com/news/spokane-rising-the-missing-middle")
    slot.locator("[data-n=url]").dispatch_event("change")
    check(slot.locator("[data-n=outlet]").input_value() == "The Inlander" and slot.locator("[data-n=column]").is_checked(), "outlet and column filled from the address")
    slot.locator("[data-fill]").click()
    pg.wait_for_function("document.querySelector('.ednews__msg').textContent.startsWith('Filled in')")
    check(linkinfo[-1]["url"].endswith("spokane-rising-the-missing-middle"), "asked /api/linkinfo for the link")
    check(slot.locator("[data-n=headline]").input_value() == "The missing middle arrives" and slot.locator("[data-n=date]").input_value() == "2026-11-03", "headline and date filled")
    second = pg.locator(".ednews:not(.edinc) .ednews__item").nth(1)
    second.locator("[data-n=url]").fill("https://www.spokesman.com/stories/2026/oct/01/x")
    second.locator("[data-n=url]").dispatch_event("change")
    check(second.locator("[data-n=outlet]").input_value() == "The Spokesman-Review" and not second.locator("[data-n=column]").is_checked(), "another outlet")
    pg.locator(".edfield[data-key=news]").screenshot(path=os.path.join(SHOTS, "editor-news.png"))
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    sent = posts[-1]
    check(len(posts) == n + 1 and list(sent["set"]) == ["news"], f"only news sent {sent['set']}")
    check(sent["set"]["news"] == [
        {"url": "https://www.inlander.com/news/spokane-rising-the-missing-middle", "headline": "The missing middle arrives",
         "outlet": "The Inlander", "date": "2026-11-03", "column": True},
        {"url": "https://www.spokesman.com/stories/2026/oct/01/x", "outlet": "The Spokesman-Review"}], sent["set"]["news"])
    check(sent["was"]["news"] == (detailed.get("news") or []), "was: the old list")

    # Automatic news links (#15, Phase 2): Keep copies one into an empty
    # slot; Remove saves it in newsHidden, and Undo takes that back.
    n = len(posts)
    pg.evaluate("SIPEditor.open(SIPApp.projectById('some-project'))")
    check(pg.inner_text(".edreview") == "2 stories to review" and pg.get_attribute(".edreview", "href") == "/admin/?f=news",
          "the map counts stories waiting in /admin/")
    rows = pg.locator(".edauto__item")
    check(rows.count() == 2 and "The Dirt: Townhomes on Dalke" in rows.first.inner_text(), "automatic links listed")
    rows.first.locator("[data-keep]").click()
    slot = pg.locator(".ednews:not(.edinc) .ednews__item").first
    check(slot.locator("[data-n=url]").input_value().endswith("the-dirt-dalke") and slot.locator("[data-n=date]").input_value() == "2026-05-01"
          and slot.locator("[data-n=outlet]").input_value() == "The Spokesman-Review", "Keep fills the first empty slot")
    rows.first.locator("[data-keep]").click()
    check("Already in your links" in rows.first.inner_text(), "Keep twice doesn't copy twice")
    rows.nth(1).locator("[data-remove]").click()
    rows.nth(1).locator("[data-remove]").click()
    check(pg.locator("input[name=newsHidden]").input_value() == "", "Undo takes a Remove back")
    rows.nth(1).locator("[data-remove]").click()
    pg.locator(".edfield[data-key=newsHidden]").screenshot(path=os.path.join(SHOTS, "editor-news-auto.png"))
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    sent = posts[-1]
    check(len(posts) == n + 1 and sorted(sent["set"]) == ["news", "newsHidden"], f"news and newsHidden sent: {sent['set']}")
    check(sent["set"]["newsHidden"] == ["https://khq.com/news/dalke"] and sent["was"]["newsHidden"] == [], f"removed link saved: {sent}")
    check(sent["set"]["news"][0]["url"].endswith("the-dirt-dalke"), "kept link saved as yours")

    # Incentives (issue 139): three slots; untouched, nothing is sent; the
    # MFTE term only applies to MFTE; Save sends the filled slots.
    n = len(posts)
    pg.evaluate("SIPEditor.open(SIPApp.projectById(arguments[0]))".replace("arguments[0]", json.dumps(detailed["id"])))
    check(pg.locator(".edinc .edinc__item").count() == 3, "three incentive slots")
    first = pg.locator(".edinc .edinc__item").first
    first.locator("[data-i=program]").select_option("p2p")
    check(first.locator("[data-i=term]").is_disabled(), "term only for MFTE")
    first.locator("[data-i=date]").fill("2026-03-16")
    first.locator("[data-i=url]").fill("https://static.spokanecity.org/documents/officialgazettes/2026/03/official-gazette-2026-03-25.pdf")
    second = pg.locator(".edinc .edinc__item").nth(1)
    second.locator("[data-i=program]").select_option("mfte")
    second.locator("[data-i=term]").select_option("12")
    second.locator("[data-i=status]").select_option("final")
    pg.locator(".edfield[data-key=incentives]").screenshot(path=os.path.join(SHOTS, "editor-incentives.png"))
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    sent = posts[-1]
    check(len(posts) == n + 1 and list(sent["set"]) == ["incentives"], f"only incentives sent {sent['set']}")
    check(sent["set"]["incentives"] == [
        {"program": "p2p", "term": None, "status": "approved", "date": "2026-03-16",
         "url": "https://static.spokanecity.org/documents/officialgazettes/2026/03/official-gazette-2026-03-25.pdf"},
        {"program": "mfte", "term": 12, "status": "final"}], sent["set"]["incentives"])

    # Picture needs a permission choice.
    n = len(posts)
    pg.evaluate("SIPEditor.open(SIPApp.projectById(arguments[0]))".replace("arguments[0]", json.dumps(detailed["id"])))
    pg.fill("#ed-imageUrl", "https://example.com/r.jpg")
    pg.click("[data-save]")
    check(len(posts) == n and "permission" in pg.locator(".editor__msg").inner_text(), "picture without permission stopped")
    pg.select_option("#ed-imagePermission", "public-record")
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    check(posts[-1]["set"] == {"imageUrl": "https://example.com/r.jpg", "imagePermission": "public-record"}, f"picture saved {posts[-1]['set']}")

    # Uploads: photos shrink to 2,400 px and turn the right way up; PDFs go as
    # they are; the address lands in the field; Save sends it.
    import io
    from PIL import Image
    def jpeg(w, h, orientation=None):
        buf = io.BytesIO()
        img = Image.new("RGB", (w, h), (180, 90, 40))
        if orientation:
            exif = Image.Exif(); exif[0x0112] = orientation
            img.save(buf, "JPEG", exif=exif)
        else:
            img.save(buf, "JPEG")
        return buf.getvalue()
    def png_alpha():
        buf = io.BytesIO(); Image.new("RGBA", (300, 200), (0, 0, 0, 0)).save(buf, "PNG"); return buf.getvalue()
    def dims(b):
        return Image.open(io.BytesIO(b)).size

    pg.evaluate(f"SIPEditor.open(SIPApp.projectById({json.dumps(detailed['id'])}))")
    check(pg.locator('[data-upload="imageUrl"]').count() == 1 and pg.locator('[data-upload="docUrl"]').count() == 1, "upload buttons")
    status = lambda k: pg.locator(f'.edfield[data-key="{k}"] .edupload__status')
    pg.set_input_files('[data-upload="imageUrl"]', files=[{"name": "big.jpg", "mimeType": "image/jpeg", "buffer": jpeg(4000, 3000)}])
    pg.wait_for_function("document.querySelector('[data-key=imageUrl] .edupload__status').textContent.includes('Press Save')")
    u = uploads[-1]
    check(u["body"][:3] == b"\xff\xd8\xff" and dims(u["body"]) == (2400, 1800), f"big photo shrunk to {dims(u['body'])}")
    check("project=" + detailed["id"] in u["url"] and "name=big.jpg" in u["url"], "upload names the project and file")
    check(val("imageUrl").startswith("https://site.test/media/") and "2400×1800" in status("imageUrl").inner_text(), "address in the field")
    check(pg.locator(".edupload__preview").count() == 1, "preview shown")
    check("permission" in pg.locator(".editor__msg").inner_text() and pg.evaluate("document.activeElement.id") == "ed-imagePermission", "asks for permission next")
    pg.set_input_files('[data-upload="imageUrl"]', files=[{"name": "phone.jpg", "mimeType": "image/jpeg", "buffer": jpeg(300, 200, orientation=6)}])
    pg.wait_for_function("document.querySelector('[data-key=imageUrl] .edupload__status').textContent.includes('Press Save')")
    check(dims(uploads[-1]["body"]) == (200, 300), f"phone photo turned upright {dims(uploads[-1]['body'])}")
    check(pg.locator(".edupload__preview").count() == 1, "one preview at a time")
    pg.set_input_files('[data-upload="imageUrl"]', files=[{"name": "clear.png", "mimeType": "image/png", "buffer": png_alpha()}])
    pg.wait_for_function("document.querySelector('[data-key=imageUrl] .edupload__status').textContent.includes('Press Save')")
    check(Image.open(io.BytesIO(uploads[-1]["body"])).convert("RGB").getpixel((5, 5)) == (255, 255, 255), "transparent PNG on white")
    n = len(uploads)
    pg.set_input_files('[data-upload="imageUrl"]', files=[{"name": "fake.jpg", "mimeType": "image/jpeg", "buffer": b"not a picture"}])
    pg.wait_for_selector('[data-key=imageUrl] .edupload__status.is-bad')
    check(len(uploads) == n and "Couldn't read" in status("imageUrl").inner_text(), "broken photo not uploaded")
    pdf = b"%PDF-1.4\n" + b"x" * 5000
    pg.set_input_files('[data-upload="docUrl"]', files=[{"name": "plans.pdf", "mimeType": "application/pdf", "buffer": pdf}])
    pg.wait_for_function("document.querySelector('[data-key=docUrl] .edupload__status').textContent.includes('Press Save')")
    check(uploads[-1]["body"] == pdf and uploads[-1]["type"] == "application/pdf", "PDF sent unchanged")
    check(val("docUrl").endswith(".pdf"), "PDF address in the field")
    pg.set_input_files('[data-upload="docUrl"]', files=[{"name": "notes.txt", "mimeType": "text/plain", "buffer": b"hi"}])
    pg.wait_for_selector('[data-key=docUrl] .edupload__status.is-bad')
    check("isn't a PDF" in status("docUrl").inner_text(), "non-PDF refused")
    api["upload"] = (503, {"error": "File storage isn't set up yet: the MEDIA bucket isn't connected."})
    pg.set_input_files('[data-upload="docUrl"]', files=[{"name": "plans.pdf", "mimeType": "application/pdf", "buffer": pdf}])
    pg.wait_for_selector('[data-key=docUrl] .edupload__status.is-bad')
    check("MEDIA bucket" in status("docUrl").inner_text() and val("docUrl").endswith(".pdf"), "server error shown, field kept")
    api["upload"] = (200, None)
    pg.screenshot(path=os.path.join(SHOTS, "editor-uploads.png"))
    pg.select_option("#ed-imagePermission", "granted")
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    sent = posts[-1]["set"]
    check(sent["imageUrl"].endswith(".jpg") and sent["docUrl"].endswith(".pdf") and sent["imagePermission"] == "granted", f"Save sends the uploads {sent}")

    # ---- phase 3: build notes, History and Undo ----
    pg.evaluate(f"SIPEditor.open(SIPApp.projectById({json.dumps(detailed['id'])}))")
    notes = pg.locator(".ednotes")
    check(notes.count() == 1 and "you set 60 units; city permit report says 44" in notes.inner_text(), "build notes at the top")
    check(detailed["name"] + ":" not in notes.inner_text(), "note shown without the name prefix")
    check(pg.locator('[data-tab="history"]').inner_text() == "History (3)", "history count")
    pg.click('[data-tab="history"]')
    check(pg.locator('[data-panel="edit"]').is_hidden() and pg.locator(".editor__actions").is_hidden(), "edit form hidden on History")
    items = pg.locator(".edhist__item")
    check(items.count() == 3 and "Nov 22, 2026" in items.nth(0).inner_text(), "newest first")
    check("Stories: reset to automatic" in items.nth(0).inner_text() and "Back to the city's" in items.nth(0).inner_text(), "reset and note shown")
    check("Housing units: 50 → 60" in items.nth(1).inner_text() and "Stories: blank → 4" in items.nth(1).inner_text(), "old → new")
    check("Changed again since" in items.nth(2).inner_text() and items.nth(2).locator("[data-undo]").count() == 0, "older edit can't be undone")
    n = len(posts)
    items.nth(1).locator("[data-undo]").click()
    check(len(posts) == n and items.nth(1).locator("[data-undo]").inner_text() == "Press again to undo", "undo arms first")
    items.nth(1).locator("[data-undo]").click()
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    u = posts[-1]
    check(u["set"] == {"units": 50} and u["unset"] == [] and u["was"] == {"units": 60}, f"undo goes back to the earlier edit, skips later-changed {u}")
    check(u["note"] == "Undo of the edit on Nov 21, 2026", "undo note")
    pg.evaluate(f"SIPEditor.open(SIPApp.projectById({json.dumps(detailed['id'])}))")
    pg.click('[data-tab="history"]')
    pg.locator(".edhist__item").nth(0).locator("[data-undo]").click()
    pg.locator(".edhist__item").nth(0).locator("[data-undo]").click()
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    check(posts[-1]["set"] == {"stories": 4} and posts[-1]["unset"] == [], f"undoing a reset puts the value back {posts[-1]}")
    first_only = pg.evaluate("SIPEditor.undoFor([{set:{units:50},was:{units:44},unset:[]}], 0)")
    check(first_only["unset"] == ["units"] and first_only["set"] == {}, "undoing the only edit goes back to automatic")
    # A project nobody has edited (real edits land in projects.json as "edited").
    untouched = next(p for p in projects if p["id"] not in (detailed["id"], pictured["id"]) and not p.get("edited"))
    pg.evaluate(f"SIPEditor.open(SIPApp.projectById({json.dumps(untouched['id'])}))")
    pg.click('[data-tab="history"]')
    check("No edits yet" in pg.locator(".editor__history").inner_text() and pg.locator(".ednotes").count() == 0, "no history, no notes")
    pg.keyboard.press("Escape")

    # ---- Permits and merge (issue 201, phase 3): Split off and Merge with… in the pencil editor ----
    import re as _re
    nodo = next(p for p in projects if p["id"] == "city-b2400924bldc")
    own = [x["id"] for x in nodo["permits"] if _re.search(r"(BLD[CR]|PDEV)$", x["id"], _re.I)
           or _re.search(r"Building New|Pre-Development|Change of Use", x.get("type") or "")]
    pg.evaluate(f"SIPEditor.open(SIPApp.projectById({json.dumps(nodo['id'])}))")
    pg.click('[data-tab="merge"]')
    check(pg.locator(".edpermits [data-split]").count() == len(own) >= 2 and pg.locator(".editor__actions").is_hidden(),
          f"each building permit can be split off; no Save on this tab {own}")
    pg.click(f'[data-split="{own[1]}"]')
    ask = pg.locator(f'[data-permit="{own[1]}"] .edpermits__ask').inner_text()
    check("Split it off?" in ask and "page goes with it" not in ask, ask)
    pg.click(f'[data-permit="{own[1]}"] [data-split-no]')
    check(pg.locator(f'[data-split="{own[1]}"]').count() == 1, "Keep puts the button back")
    pg.click('[data-split="B2400924BLDC"]')
    check("This project's page goes with it" in pg.inner_text('[data-permit="B2400924BLDC"]'), "splitting the permit the page is named for says so")
    pg.click('[data-split-yes="B2400924BLDC"]')
    pg.wait_for_selector('[data-permit="B2400924BLDC"] .edpermits__done')
    check(posts[-1] == {"permit": "B2400924BLDC", "project": "city-b2400924bldc", "name": nodo["name"]}, f"split sent {posts[-1]}")
    pg.fill("#ed-merge", "Nowhere at all")
    pg.press("#ed-merge", "Enter")
    check("Pick a project from the list" in pg.inner_text("[data-merge-msg]"), "an unknown project is refused")
    pg.fill("#ed-merge", "Dalke Commons · 2700 E Dalke Ln")
    pg.click("[data-merge-compare]")
    panel = pg.locator("[data-merge-panel]")
    check("Dalke Commons keeps its page" in panel.inner_text() and "NODO Normandie's page redirects to it" in panel.inner_text(),
          "a project not built from city records keeps its page and takes the permits")
    picked = pg.eval_on_selector_all("[data-merge-panel] input:checked", "is => is.map(i => i.name.split('-').pop() + ':' + i.value)")
    check(picked and all(x.endswith(":other") for x in picked), f"NODO's building permits beat a pre-dev meeting {picked}")
    pg.click("[data-merge-yes]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    want = {"name": nodo["name"]}
    if nodo.get("description") and nodo["description"] != "Townhouses on Dalke Lane":
        want["description"] = nodo["description"]
    if nodo.get("address"):
        want.update({"address": nodo["address"], "lat": nodo["lat"], "lng": nodo["lng"]})
    check(posts[-1] == {"into": "some-project", "intoName": "Dalke Commons", "intoPermits": ["B25M0001PDEV"], "fromName": nodo["name"],
                        "permits": nodo["permitNumbers"], "set": want, "from": "city-b2400924bldc"}, f"merge sent {posts[-1]}")

    # ---- phase 3: adding a project ----
    add = pg.locator("[data-add-project]")
    check(add.count() == 1 and add.get_attribute("aria-label") == "Add a project", "Add a project button")
    add.click()
    check(pg.evaluate("document.activeElement.name") == "name", "name field first")
    n = len(posts)
    pg.click("[data-save]")
    check(len(posts) == n and "name" in pg.locator(".editor__msg").inner_text(), "name required")
    pg.fill("#ed-name", "New Place Townhomes")
    pg.click("[data-save]")
    check(len(posts) == n and "permit number" in pg.locator(".editor__msg").inner_text(), "a permit number required")
    pg.click("[data-pick]")
    check(not dlg.is_visible() and pg.evaluate("document.body.dataset.picking") == "on", "picking on the map")
    check("new project" in pg.inner_text("#pickhint"), "pick hint says what for")
    pg.keyboard.press("Escape")
    pg.wait_for_function("document.querySelector('dialog.editor').open")
    check(pg.input_value("#ed-name") == "New Place Townhomes" and "No pin yet" in pg.inner_text("[data-pin-status]"), "cancel keeps the form, no pin")
    check(pg.inner_text("#pickhint span") == "Click the map to choose a spot", "hint text restored")
    pg.click("[data-pick]")
    mb = pg.locator("#map canvas").bounding_box()
    pg.mouse.click(mb["x"] + mb["width"] / 2 + 40, mb["y"] + mb["height"] / 2 + 30)
    pg.wait_for_function("document.querySelector('dialog.editor').open")
    check("Pin at 47." in pg.inner_text("[data-pin-status]"), "pin placed " + pg.inner_text("[data-pin-status]"))
    check(pg.locator("#ed-near").count() == 0 and pg.evaluate("document.body.dataset.picking") == "off", "Near not touched, picking off")
    pg.fill("#ed-permits", "b2600001bldc")
    pg.fill("#ed-units", "8")
    pg.select_option("#ed-status", "Applied")
    pg.fill("#ed-sourceUrls", "https://news.example/a\nhttps://news.example/b")
    pg.screenshot(path=os.path.join(SHOTS, "editor-add.png"))
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    body = posts[-1]["add"]
    check(body["name"] == "New Place Townhomes" and body["units"] == "8" and body["status"] == "Applied" and body["permits"] == "b2600001bldc", f"add sends {body}")
    check(isinstance(body["lat"], float) and 47.5 < body["lat"] < 47.8 and -117.6 < body["lng"] < -117.2, "add sends the pin")
    check(body["sourceUrls"] == ["https://news.example/a", "https://news.example/b"] and "address" not in body, "blank fields left out")
    check("added" in pg.locator("#toast").inner_text(), "added notice")
    check(any(e.get("add") and e["id"] == "hand-new-place" for e in pg.evaluate("JSON.parse(localStorage.getItem('sip-editor-pending'))")), "add remembered until live")
    api["project"] = (409, {"error": "Permit B2600001BLDC is already anchored, so the project is on the map (or on its way)."})
    add.click()
    pg.fill("#ed-name", "New Place Townhomes")
    pg.fill("#ed-permits", "B2600001BLDC")
    pg.click("[data-save]")
    pg.wait_for_selector(".editor__msg.is-bad")
    check("already anchored" in pg.locator(".editor__msg").inner_text() and dlg.is_visible(), "duplicate refused, form kept")
    pg.keyboard.press("Escape")
    del api["project"]

    # Start from a permit: the picker fills the form from the city's report.
    add.click()
    opts = pg.eval_on_selector_all("#ed-fromPermit option", "os => os.map(o => o.textContent)")
    check(len(opts) == 7 and opts[0] == "Start from scratch" and "Khinda 4-unit Apartments · 3133 N Stuart · 3 homes · B2610907BLDC" == opts[1], f"permit picker {opts}")
    pg.select_option("#ed-fromPermit", "B2610907BLDC")
    check(val("name") == "Khinda 4-unit Apartments" and val("address") == "3133 N Stuart" and val("permits") == "B2610907BLDC", "filled basics")
    check(val("units") == "3" and val("estCost") == "250000" and val("status") == "Approved" and val("statusUpdated") == "2026-07-27", "filled numbers, stage, date")
    check(val("parcelId") == "35084.1234" and val("sourceUrls") == "https://example.gov/r.pdf" and "weekly permit report" in pg.inner_text("[data-from-note]"), "filled parcel, source, note")
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    sent_add = posts[-1]["add"]
    check(sent_add["permits"] == "B2610907BLDC" and sent_add["parcelId"] == "35084.1234" and "lat" not in sent_add and "fromPermit" not in sent_add, f"sent from a permit {sent_add}")
    # A grouped one from the city's map: pin, portal link and type come along (issue 124).
    add.click()
    pg.select_option("#ed-fromPermit", "B2503736BLDC")
    check(val("permits") == "B2503736BLDC; B2503879BLDR" and val("projectType") == "Townhomes"
          and val("permitUrl").endswith("capID3=00123") and val("sourceUrls") == "" and val("stories") == "3", "grouped permits, type, stories and portal link")
    check("47.71235, -117.36543" in pg.inner_text("[data-pin-status]"), "pin from the city's map")
    pg.select_option("#ed-fromPermit", "B25M0067PDEV")
    check(pg.inner_text("[data-pin-status]").startswith("No pin yet") and val("permitUrl") == "", "switching permits clears the pin and link")
    pg.select_option("#ed-fromPermit", "B2503736BLDC")
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    sent_add = posts[-1]["add"]
    check(sent_add["lat"] == 47.7123456 and sent_add["lng"] == -117.3654321 and sent_add["projectType"] == "Townhomes", f"sent with its pin {sent_add}")
    # Escape during picking also closes an open project, as it always has; reopen it.
    pg.goto(f"{SITE}/?p={detailed['id']}")
    pg.wait_for_selector("[data-edit-project]")

    # Hide takes two presses.
    n = len(posts)
    pg.click("[data-edit-project]")
    pg.click("[data-hide]")
    check(len(posts) == n and pg.locator("[data-hide]").inner_text() == "Press again to hide", "first press only arms")
    pg.click("[data-hide]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    check(posts[-1]["set"] == {"hidden": True}, "hide sent")

    # Reset to automatic on an edited field.
    pg.evaluate(f"SIPEditor.open(SIPApp.projectById({json.dumps(edited['id'])}))")
    check("You edited this" in pg.locator('.edfield[data-key="units"]').inner_text(), "edited field marked")
    pg.click('[data-reset="units"]')
    check(pg.locator("#ed-units").is_disabled(), "reset disables the field")
    pg.click("[data-save]")
    pg.wait_for_function("!document.querySelector('dialog.editor').open")
    check(posts[-1]["unset"] == ["units"] and posts[-1]["set"] == {}, f"reset sent {posts[-1]}")

    # An existing picture starts as "granted", so it isn't re-sent.
    pg.evaluate(f"SIPEditor.open(SIPApp.projectById({json.dumps(pictured['id'])}))")
    check(val("imagePermission") == "granted", "existing picture shown as granted")
    pg.keyboard.press("Escape")
    check(not dlg.is_visible(), "Escape closes")

    # Phones: the form fills the screen, nothing wider than it.
    pg.set_viewport_size({"width": 375, "height": 740})
    pg.evaluate(f"SIPEditor.open(SIPApp.projectById({json.dumps(detailed['id'])}))")
    box = dlg.bounding_box()
    check(box["width"] >= 374 and box["height"] >= 700, f"full screen on phones {box}")
    wide = pg.evaluate("[...document.querySelectorAll('dialog.editor *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).map(e => e.className || e.tagName).slice(0, 5)")
    check(wide == [], f"no overflow on phones {wide}")
    foot = pg.locator(".editor__foot").bounding_box()
    check(foot["y"] + foot["height"] <= 741, "Save visible without scrolling the page")
    pg.screenshot(path=os.path.join(SHOTS, "editor-phone.png"))
    check(not errors, f"no page errors {errors}")
    ctx.close()

    # ---- /admin/ ---------------------------------------------------------------
    ctx = b.new_context(viewport={"width": 1000, "height": 800})
    pg = ctx.new_page()
    pg.add_init_script("window.SIP_UNDO_MS = 150")   # Undo's wait, shortened
    wire(pg, site)
    pg.route(f"{SITE}/api/**", fake_api)
    pg.goto(f"{SITE}/admin/")
    pg.wait_for_selector("#actions:not([hidden])")
    check("spokanerising@gmail.com" in pg.inner_text("#status"), "admin shows who's signed in")
    check(pg.evaluate("localStorage.getItem('sip-editor')") == "1", "admin turns the editor on")
    # Tabs (issue 197): Needs you first; the address keeps the tab; arrow keys move along.
    check(pg.get_attribute("#tab-needs", "aria-selected") == "true" and pg.locator("#panel-upload").is_hidden() and pg.locator("#panel-log").is_hidden(), "opens on Needs you")
    pg.click("#tab-log")
    check(pg.url.endswith("/admin/#log") and pg.locator("#panel-log").is_visible() and pg.locator("#panel-needs").is_hidden() and pg.evaluate("scrollY") == 0, "Log tab, in the address")
    pg.keyboard.press("ArrowLeft")
    check(pg.url.endswith("#upload") and pg.evaluate("document.activeElement.id") == "tab-upload", "arrow keys move between tabs")
    pg.keyboard.press("ArrowRight")
    pg.wait_for_selector("[data-unhide]")
    check("Gone One" in pg.inner_text("#hidden"), "hidden list")
    pg.click("[data-unhide]")
    pg.wait_for_function("document.querySelector('[data-unhide]').textContent.includes('few minutes')")
    check(posts[-1]["unset"] == ["hidden"] and posts[-1]["project"] == "gone-one", "put back sent")
    check("Canyon Bluff" in pg.inner_text("#notes") and "1 note(s) about 1 project(s)" in pg.inner_text("#notes"), "admin shows build notes")
    # Permit reports: status, missing reports (newest first), upload with the date read from the file name.
    check("build note" in pg.inner_text("#s-log") and "0 reader errors" in pg.inner_text("#s-log"), pg.inner_text("#s-log"))
    pg.click("#tab-upload")
    check("2 reports due" in pg.inner_text("#s-upload") and "1 Accela export over 35 days old" in pg.inner_text("#s-upload")
          and pg.inner_text("#n-upload") == "2", pg.inner_text("#s-upload"))
    # Upload (issue 197, phase 2): what the site has, one row per source.
    have = {k: " ".join(pg.inner_text(f"#have-{k}").split()) for k in ("weekly", "monthly", "gazette", "sepa", "accela")}
    check("6 days ago" in have["weekly"] and "Week ending Nov. 29 is due" in have["weekly"] and "Reports page" in have["weekly"], have["weekly"])
    check("October 2026" in have["monthly"] and "November 2026" in have["monthly"], have["monthly"])
    check("Nov. 18" in have["gazette"] and "Nov. 25 is out" in have["gazette"], have["gazette"])
    check("Sun., Nov. 29 or Mon., Nov. 30" in have["weekly"], have["weekly"])
    hrefs = pg.eval_on_selector_all(".admin__table--have a", "as => as.map(a => a.getAttribute('href'))")
    check({f"https://example.gov/w-{_last}.pdf", "https://example.gov/w-2026-11-29.pdf", "https://example.gov/w-2026-11-30.pdf",
           "https://example.gov/m-2026-10.pdf", "https://example.gov/m-2026-11.pdf", "https://example.gov/g-2026-11-18.pdf",
           "https://example.gov/g-2026-11-25.pdf"} <= set(hrefs), f"straight to the city's PDFs {hrefs}")
    check("2 checklists read" in have["sepa"] and "newest Dec. 4" in have["sepa"], have["sepa"])
    check("Dec. 4" in have["accela"] and "2 record types" in have["accela"] and "1 type is over 35 days old" in have["accela"], have["accela"])
    pg.click("#acc-types summary")
    acc = pg.inner_text("#acc-rows")
    check("Commercial Building New" in acc and "1,120" in acc and "days ago" in pg.inner_text("#acc-rows tr:nth-child(2)")
          and "days ago" not in pg.inner_text("#acc-rows tr:nth-child(1)"), f"an old export is flagged {acc!r}")
    # The box: six files at once, each read from its name; it asks only when it can't tell.
    check(pg.locator("#queue").is_hidden(), "no queue until files come")
    pdf = lambda name, body: {"name": name, "mimeType": "application/pdf", "buffer": body}
    pg.set_input_files("#up-file", files=[
        pdf("daily-activity-report-2026-11-30.pdf", b"%PDF-1.7 x"),
        pdf("official-gazette-2026-11-25.pdf", b"%PDF-1.7 g"),
        pdf("b2606838sepa-timberline-apartments-environmental-checklist.pdf", b"%PDF-1.7 s"),
        {"name": "RecordList20261204.csv", "mimeType": "text/csv", "buffer": b'"Date","Record Number"\n'},
        pdf("my scan.pdf", b"%PDF-1.7 t"),
        pdf("monthly-permit-report.pdf", b"%PDF-1.7 m")])
    rows = pg.eval_on_selector_all("#queue-rows tr", "rs => rs.map(r => r.cells[1].innerText.replace(/\\s+/g, ' ').trim())")
    check(rows[0] == "Weekly report file dated Nov. 30 Change" and rows[1] == "Official Gazette Nov. 25 Change"
          and rows[2] == "SEPA checklist found by its number, B2606838SEPA Change" and rows[3] == "Accela export", rows)
    check(pg.input_value('[data-q="5"] [data-f="kind"]') == "", "an unknown file asks which it is")
    check(pg.locator('[data-q="6"] [data-f="month"]').count() == 1, "a monthly report without a month asks for one")
    check(pg.inner_text("#up-send") == "Upload 4 files" and pg.inner_text("#up-msg") == "2 files need an answer first.",
          (pg.inner_text("#up-send"), pg.inner_text("#up-msg")))
    pg.select_option('[data-q="5"] [data-f="kind"]', "sepa")
    check(pg.locator('[data-q="5"] [data-f="project"]').count() == 1, "a renamed checklist asks for its project")
    pg.wait_for_function("document.querySelectorAll('#sepa-projects option').length > 0")
    first = pg.eval_on_selector("#sepa-projects option", "o => o.value")
    pg.fill('[data-q="5"] [data-f="project"]', first)
    month = pg.eval_on_selector('[data-q="6"] [data-f="month"] option:nth-child(2)', "o => o.value")
    pg.select_option('[data-q="6"] [data-f="month"]', month)
    check(pg.inner_text("#up-send") == "Upload 6 files" and pg.inner_text("#up-msg") == "", pg.inner_text("#up-send"))
    pg.click('[data-q="1"] [data-change]')
    check(pg.input_value('[data-q="1"] [data-f="kind"]') == "weekly" and pg.input_value('[data-q="1"] [data-f="date"]') == "2026-11-30",
          "Change shows what it read, ready to correct")
    n = len(reports)
    pg.click("#up-send")
    pg.wait_for_function("document.getElementById('up-msg').textContent.includes('Uploaded 6 files')")
    sent = [r["url"].split("?")[1] for r in reports[n:]]
    check(sent[:4] == ["kind=weekly&date=2026-11-30", "kind=gazette&date=2026-11-25",
                       "kind=sepa&name=b2606838sepa-timberline-apartments-environmental-checklist.pdf", "kind=accela&name=RecordList20261204.csv"]
          and sent[4].startswith("kind=sepa&name=my+scan.pdf&project=") and sent[5] == f"kind=monthly&month={month}", sent)
    check([r["body"] for r in reports[n:n + 2]] == [b"%PDF-1.7 x", b"%PDF-1.7 g"], "the files themselves are sent")
    check(pg.locator("#queue-rows tr.is-done").count() == 6 and "Uploaded as x-" in pg.inner_text("#queue-rows"), "each row says it's done")
    pg.set_input_files("#up-file", files=[pdf("daily-activity-report-2026-12-07.pdf", b"x" * (10 * 1024 * 1024 + 1))])
    check(pg.locator("#queue-rows tr").count() == 1 and "Over 10 MB" in pg.inner_text("#queue-rows") and pg.locator("#up-send").is_disabled(),
          "done rows clear; a file over the limit can't go")
    pg.click("#queue-rows [data-remove]")
    check(pg.locator("#queue").is_hidden(), "Remove empties the queue")

    # SEPA checklists (issue 156): differences under Needs you; Use the checklist's number.
    pg.click("#tab-needs")
    check(pg.inner_text('#chips [data-f="sepa"] b') == "3", "two differences and one unmatched checklist")
    sepa_text = pg.inner_text("#sepa-rows")
    check("The Threshold" in sepa_text and "54 homes · 13 parking spaces" in sepa_text and "map 43, checklist 54" in sepa_text
          and "scan, read by OCR" in sepa_text, f"checklist listed {sepa_text!r}")
    check("Upload it again with the project picked" in sepa_text, "an unmatched checklist says what to do")
    pg.click("#tab-needs")
    check(pg.locator('[data-keep-map^="s:sepa-project:units"]').inner_text() == "Keep 43", "Keep shows the map's number")
    pg.click('[data-keep-map^="s:sepa-project:parking"]')
    pg.wait_for_function("document.querySelectorAll('#sepa-rows .admin__diff')[1].classList.contains('is-done')")
    check(posts[-1] == {"project": "sepa-keep-sepa-project--parking--13",
                        "name": "Keep The Threshold's 10 over the SEPA checklist's 13", "set": {"hidden": True},
                        "note": "Kept the map's number over the SEPA checklist's"}, f"keep sent {posts[-1]}")
    check(pg.inner_text('#chips [data-f="sepa"] b') == "2", "Keep counts it down")
    pg.click('[data-use^="s:sepa-project:units"]')
    pg.wait_for_function("document.querySelector('#sepa-rows .admin__diff').classList.contains('is-done')")
    check(posts[-1] == {"project": "sepa-project", "name": "The Threshold", "set": {"units": 54}, "was": {"units": 43},
                        "note": "From the SEPA environmental checklist"}, f"use sent {posts[-1]}")
    check(pg.inner_text('#chips [data-f="sepa"] b') == "1", "Use counts it down")

    # Checked, not out (issue 145): Undo first, then for real.
    n = len(posts)
    pg.click('[data-check="report-weekly-2026-11-15"]')
    pg.click("#rep-rows [data-undo]")
    pg.wait_for_timeout(250)
    check(len(posts) == n and pg.locator('[data-check="report-weekly-2026-11-15"]').count() == 1, "undo keeps it")
    pg.click('[data-check="report-weekly-2026-11-15"]')
    pg.wait_for_function("[...document.querySelectorAll('#rep-rows .admin__state')].some(s => s.textContent === 'Cleared')")
    check(posts[-1]["project"] == "report-weekly-2026-11-15" and posts[-1]["set"] == {"hidden": True}, f"cleared sent {posts[-1]}")

    # To review (issues 124, 145): one table, grouped by what to decide.
    heads = pg.eval_on_selector_all("#cands .admin__grouphead button", "bs => bs.map(b => b.textContent.trim())")
    check(heads == ["Unit updates 1", "Part of a project on the map? 2", "Ready to approve 1", "Checklist differences 1", "The news says otherwise 1", "News to review 2", "Missing reports 2",
                    "Found only in a city contract 2", "Would publish on their own 1", "AI descriptions 2", "No pin yet 2", "Edits that point nowhere 1", "Fix a file 1"], heads)
    chips = pg.eval_on_selector_all("#chips [data-f]", "bs => bs.map(b => b.dataset.f)")
    check(chips == ["all", "units", "part", "likely", "sepa", "newsays", "news", "reports", "contract", "sure", "desc", "pin", "orphan", "fix"], chips)
    pg.click('#chips [data-f="part"]')
    shown = pg.eval_on_selector_all("#cands .admin__group", "gs => gs.filter(g => g.offsetParent).map(g => g.dataset.group)")
    check(shown == ["part"] and pg.get_attribute('#chips [data-f="part"]', "aria-pressed") == "true", f"a chip filters {shown}")
    pg.click('#chips [data-f="all"]')
    check("Dry run" in pg.inner_text("#cands") and "around Dec. 16" in pg.inner_text("#cands"), "dry run said")
    check(pg.locator("text=Unplaced File").is_hidden(), "fix a file starts closed")
    check(pg.inner_text("#n-needs") == "16" and pg.inner_text("#s-needs") == "to decide · plus 1 that would publish, 2 AI descriptions to check", (pg.inner_text("#n-needs"), pg.inner_text("#s-needs")))
    kodiak = pg.locator('#cands tr[data-key="B2503736BLDC"]')
    check("Part of Dalke Commons?" in kodiak.text_content() and "Kodiak Lacey Townhouses" in kodiak.text_content(), kodiak.text_content())
    check(pg.locator("#d-B2503736BLDC").is_hidden(), "details start closed")
    kodiak.locator(".admin__open").click()
    more = pg.inner_text("#d-B2503736BLDC")
    check("Pin from the address · MFTE contract (2025-02, 4 homes)" in more and "2 grouped" in more and "Townhomes · 3 stories" in more, more)
    check(pg.locator("#d-B2503736BLDC a[href='https://example.gov/agenda.pdf']").count() == 1
          and pg.locator("#d-B2503736BLDC a[href='/p/some-project/']").count() == 1
          and pg.locator("#d-B2503736BLDC a", has_text="The city's permit page").count() == 1, "links to the project and the city's page")
    check("no parcel" in pg.inner_text('#cands tr[data-key="B25M0067PDEV"] + tr'), "why it isn't automatic")
    check(pg.inner_text("#cands-left") == "Left out on purpose: 54 detached single-family houses (issue 123); 1 report total lines.", pg.inner_text("#cands-left"))
    check(pg.locator('[data-act="approve"][data-key="B2610907BLDC"]').inner_text() == "Approve"
          and pg.locator('[data-act="merge"][data-key="B2503736BLDC"]').inner_text() == "Add to Dalke Commons", "the main buttons")
    # Approve: Undo, then for real.
    n = len(posts)
    pg.click('[data-act="approve"][data-key="B2610907BLDC"]')
    pg.click("#cands [data-undo]")
    pg.wait_for_timeout(250)
    check(len(posts) == n and pg.locator('[data-act="approve"][data-key="B2610907BLDC"]').count() == 1, "undo approve")
    pg.click('[data-act="approve"][data-key="B2610907BLDC"]')
    pg.wait_for_function("document.querySelector('tr[data-key=B2610907BLDC]').classList.contains('is-done')")
    sent = posts[-1]["add"]
    check(sent["name"] == "Khinda 4-unit Apartments" and sent["permits"] == "B2610907BLDC" and sent["parcelId"] == "35084.1234"
          and sent["units"] == 3 and sent["status"] == "Approved" and sent["statusUpdated"] == "2026-07-27"
          and sent["sourceUrls"] == ["https://example.gov/r.pdf"], f"approve sent {sent}")
    check(pg.inner_text("#n-needs") == "16" and pg.inner_text("#s-needs") == "to decide · plus 2 AI descriptions to check", "approving a dry-run row counts down 'would publish'")
    pg.click('[data-act="merge"][data-key="B2503736BLDC"]')
    pg.wait_for_function("document.querySelector('tr[data-key=B2503736BLDC]').classList.contains('is-done')")
    check(posts[-1]["project"] == "some-project" and posts[-1]["set"] == {"addPermits": ["B2503736BLDC", "B2503879BLDR"]},
          f"add to sent {posts[-1]}")
    pg.click('tr[data-key="B25M0067PDEV"] .admin__menu summary')
    pg.click('[data-act="skip"][data-key="B25M0067PDEV"]')
    pg.wait_for_function("document.querySelector('tr[data-key=B25M0067PDEV]').classList.contains('is-done')")
    check(posts[-1]["project"] == "candidate-B25M0067PDEV" and posts[-1]["set"] == {"hidden": True}, f"skip sent {posts[-1]}")
    # Place it (issue 197, phase 3): find the address here, then Place it sends the pin with the project.
    pg.click('[data-group="pin"] .admin__grouphead button')
    check(pg.locator('[data-act="add"][data-key="AWARD-CHALICE"]').inner_text() == "Add to the map", "no permit: still added on the map")
    pg.click('[data-act="place"][data-key="B2699999BLDC"]')
    check(pg.locator("#d-B2699999BLDC").is_visible() and pg.evaluate("document.activeElement.id") == "pa-B2699999BLDC"
          and pg.input_value("#pa-B2699999BLDC") == "10 N Post St", "Place it opens the row with the address ready")
    check(pg.locator('[data-act="placeit"][data-key="B2699999BLDC"]').is_disabled(), "no pin, no Place it")
    pg.fill("#pa-B2699999BLDC", "nowhere at all")
    pg.press("#pa-B2699999BLDC", "Enter")
    pg.wait_for_function("document.querySelector('#d-B2699999BLDC [data-pin-status]').textContent.includes('Couldn')")
    pg.fill("#pa-B2699999BLDC", "10 N Post St")
    pg.click('[data-find="B2699999BLDC"] button')
    pg.wait_for_function("document.querySelector('#d-B2699999BLDC [data-pin-status]').textContent.startsWith('Pin at')")
    check("47.65760, -117.42330, from the city's address locator" in pg.inner_text("#d-B2699999BLDC [data-pin-status]"), pg.inner_text("#d-B2699999BLDC [data-pin-status]"))
    pg.click('[data-act="placeit"][data-key="B2699999BLDC"]')
    pg.wait_for_function("document.querySelector('tr[data-key=B2699999BLDC]').classList.contains('is-done')")
    sent = posts[-1]["add"]
    check(sent["lat"] == 47.6576 and sent["lng"] == -117.4233 and sent["permits"] == "B2699999BLDC" and sent["address"] == "10 N Post St"
          and sent["name"] == "Post Street Flats" and sent["units"] == 12, f"place sent {sent}")
    check("Placed" in pg.inner_text('tr[data-key="B2699999BLDC"]') and pg.locator("#d-B2699999BLDC").is_hidden(), "the row says it's placed")

    # Build notes as rows (issue 197, phase 4).
    contract = pg.locator('#cands tr[data-key="CONTRACT-MFTE-1-W-MAIN-AVE"]')
    check(pg.locator('[data-act="new"][data-key="CONTRACT-MFTE-1-W-MAIN-AVE"]').inner_text() == "Keep as its own project"
          and pg.locator('[data-act="sameas"][data-key="CONTRACT-MFTE-1-W-MAIN-AVE"]').inner_text() == "Link to a project on the map"
          and "On the map already?" in contract.text_content(), "a contract project asks if it's on the map already")
    contract.locator(".admin__open").click()
    check(pg.locator("#d-CONTRACT-MFTE-1-W-MAIN-AVE a[href='/p/mfte-1-w-main-ave/']").count() == 1
          and pg.locator("#d-CONTRACT-MFTE-1-W-MAIN-AVE a", has_text="The contract").count() == 1, "links to it on the map and the contract")
    row_c = pg.locator('tr[data-key="CONTRACT-MFTE-1-W-MAIN-AVE"]')
    check(row_c.locator(".admin__menu").count() == 0 and row_c.locator('[data-act="dup"], [data-act="skip"]').count() == 0,
          "a contract has two plain buttons and no way to hide it by accident")
    pg.click('[data-act="new"][data-key="CONTRACT-MFTE-1-W-MAIN-AVE"]')
    pg.wait_for_function("document.querySelector('tr[data-key=CONTRACT-MFTE-1-W-MAIN-AVE]').classList.contains('is-done')")
    check(posts[-1] == {"project": "candidate-CONTRACT-MFTE-1-W-MAIN-AVE", "name": "Own project: 1 W Main Ave Multifamily", "set": {"hidden": True},
                        "note": "Checked: not on the map twice"}, f"kept as its own project {posts[-1]}")
    pg.click('[data-group="orphan"] .admin__grouphead button')
    orphan = pg.locator('#cands tr[data-key="EDIT-2026-12-20261204T021953Z-plat-york"]')
    check(orphan.locator(".admin__menu").count() == 0 and "Points nowhere" in orphan.text_content(), "an orphan edit has one button")
    pg.click('[data-act="drop"][data-key="EDIT-2026-12-20261204T021953Z-plat-york"]')
    pg.wait_for_function("document.querySelector('tr[data-key=\"EDIT-2026-12-20261204T021953Z-plat-york\"]').classList.contains('is-done')")
    check(posts[-1] == {"project": "candidate-EDIT-2026-12-20261204T021953Z-plat-york", "name": 'Drop: Edit for "plat-york"',
                        "set": {"hidden": True}, "note": "Dropped an edit whose project is gone"}, f"orphan dropped {posts[-1]}")

    # Merge (issue 201, phase 2): choose what shows; the project on the map keeps its page.
    pg.click('tr[data-key="B2503999BLDC"] .admin__menu summary')
    pg.click('[data-act="mergepanel"][data-key="B2503999BLDC"]')
    panel = pg.locator('[data-merge="B2503999BLDC"]')
    legends = panel.locator("legend").all_inner_texts()
    check(legends == ["Name", "Description", "Address and pin"] and "Dalke Commons keeps its page" in panel.inner_text(), legends)
    picked = pg.eval_on_selector_all('[data-merge="B2503999BLDC"] input:checked', "is => is.map(i => i.name.split('-').pop() + ':' + i.value)")
    check(picked == ["name:other", "description:other", "address:other"], f"a building permit beats a pre-dev meeting {picked}")
    pg.click('[data-act="mergecancel"][data-key="B2503999BLDC"]')
    check(pg.locator('[data-merge="B2503999BLDC"]').count() == 0, "Cancel closes the panel")
    pg.click('tr[data-key="B2503999BLDC"] .admin__menu summary')
    pg.click('[data-act="mergepanel"][data-key="B2503999BLDC"]')
    pg.check('[data-merge="B2503999BLDC"] input[name="m-B2503999BLDC-name"][value="keep"]')
    pg.check('[data-merge="B2503999BLDC"] input[name="m-B2503999BLDC-description"][value="keep"]')
    pg.click('[data-act="mergeit"][data-key="B2503999BLDC"]')
    pg.wait_for_function("document.querySelector('tr[data-key=B2503999BLDC]').classList.contains('is-done')")
    merged = [x for x in posts if x.get("into")][-1]
    check(merged == {"into": "some-project", "intoName": "Dalke Commons", "intoPermits": ["B25M0001PDEV"], "fromName": "Dalke Commons Phase 2",
                     "permits": ["B2503999BLDC"], "set": {"name": "Dalke Commons", "address": "2730 E Dalke Ln", "lat": 47.7121, "lng": -117.3641}},
          f"merge sent: the name always, the description only from the other side {merged}")
    check("Merged into Dalke Commons" in pg.inner_text('tr[data-key="B2503999BLDC"]'), "the row says it's merged")
    # Same as… on a contract row: pick the project, compare, merge.
    pg.click('[data-act="sameas"][data-key="CONTRACT-P2P-308-W-5TH-AVE"]')
    check(pg.evaluate("document.activeElement.id") == "sa-CONTRACT-P2P-308-W-5TH-AVE", "Same as opens a project search")
    pg.fill("#sa-CONTRACT-P2P-308-W-5TH-AVE", "nonsense")
    pg.press("#sa-CONTRACT-P2P-308-W-5TH-AVE", "Enter")
    pg.wait_for_function("/No project on the map matches/.test(document.querySelector('[data-merge=CONTRACT-P2P-308-W-5TH-AVE]').innerText)")
    # Typing part of the name and address is enough; a pick from the list is not required (the bug was that it was).
    pg.fill("#sa-CONTRACT-P2P-308-W-5TH-AVE", "dalke commons 2700")
    pg.click('[data-same="CONTRACT-P2P-308-W-5TH-AVE"] button')
    sa = pg.locator('[data-merge="CONTRACT-P2P-308-W-5TH-AVE"]')
    check("own page will send visitors to Dalke Commons" in sa.inner_text() and "Link them" in sa.inner_text() and sa.locator("legend").all_inner_texts() == ["Name", "Address and pin"]
          and pg.is_checked('input[name="m-CONTRACT-P2P-308-W-5TH-AVE-name"][value="keep"]'), "a contract has no permit: the map's facts by default")
    pg.click('[data-act="mergeit"][data-key="CONTRACT-P2P-308-W-5TH-AVE"]')
    pg.wait_for_function("document.querySelector('tr[data-key=CONTRACT-P2P-308-W-5TH-AVE]').classList.contains('is-done')")
    merged = [x for x in posts if x.get("into")][-1]
    check(merged == {"into": "some-project", "intoName": "Dalke Commons", "intoPermits": ["B25M0001PDEV"], "fromName": "Koz on West 5th",
                     "permits": [], "set": {"name": "Dalke Commons"}, "from": "p2p-308-w-5th-ave", "contract": "p2p-308-w-5th-ave"},
          f"same as sent {merged}")

    # Unit updates (issue 145): Keep sends your number back, with the city's as "was".
    check("Dalke Commons" in pg.inner_text("#unit-rows"), "unit updates listed")
    pg.click('[data-keep="some-project"]')
    pg.wait_for_function("document.querySelector('#unit-rows tr').classList.contains('is-done')")
    check(posts[-1] == {"project": "some-project", "name": "Dalke Commons", "set": {"units": 44}, "was": {"units": 52},
                        "note": "Kept my unit count over the city's 52"}, f"keep sent {posts[-1]}")
    check(pg.inner_text('#chips [data-f="units"] b') == "0", "the chip counts it down")

    # The news says otherwise (issue 442): Keep and Use, like the checklists.
    says = pg.inner_text("#newsays-rows")
    check("Story: 61 homes" in says and "Settled" not in says, f"a difference listed, a settled one not {says!r}")
    pg.locator("#newsays-group").screenshot(path=os.path.join(SHOTS, "admin-newsays.png"))
    check(pg.evaluate("""() => { const g = document.querySelector('#newsays-group').getBoundingClientRect();
        return [...document.querySelectorAll('#newsays-rows .btn')].every((b) => b.getBoundingClientRect().right <= g.right + 1); }"""),
          "both buttons fit in the table")
    pg.click("#newsays-rows [data-ours]")
    pg.wait_for_function("document.querySelector('#newsays-rows .admin__diff').classList.contains('is-done')")
    check(posts[-1]["project"] == "news-keep-some-project--units--61" and posts[-1]["set"] == {"hidden": True}, f"keep sent {posts[-1]}")

    # News to review (#15, Phase 3): one story, a row per project; Include and
    # Reject save the project's whole list, with the old one as "was".
    rows = pg.locator("#news-rows tr")
    check(rows.count() == 2 and pg.locator("#news-rows td[rowspan='2']").count() == 1 and "Old news" not in pg.inner_text("#news-rows"),
          "a story shows once for both projects; a rejected one doesn't list")
    pg.locator("#news-group").screenshot(path=os.path.join(SHOTS, "admin-news.png"))
    pg.click(f'[data-include="n:some-project:{STORY_A}"]')
    pg.wait_for_function("document.querySelector('#news-rows tr').classList.contains('is-done')")
    check(posts[-1]["set"] == {"newsApproved": [STORY_A]} and posts[-1]["was"] == {"newsApproved": []} and posts[-1]["project"] == "some-project",
          f"include sent {posts[-1]}")
    pg.click(f'[data-reject="n:{detailed["id"]}:{STORY_A}"]')
    pg.wait_for_function("document.querySelectorAll('#news-rows tr.is-done').length === 2")
    check(posts[-1]["set"] == {"newsHidden": [STORY_B, STORY_A]} and posts[-1]["was"] == {"newsHidden": [STORY_B]},
          f"reject keeps the earlier rejection {posts[-1]}")
    check(pg.inner_text('#chips [data-f="news"] b') == "0", "the news chip counts down")

    # AI descriptions (issue 204): the rewrite over the city's text; Looks right
    # just clears it here; Use city text saves the city's words as your edit.
    rows = pg.inner_text("#desc-rows")
    check("A new sixplex apartment building." in rows and "Cook St 6-Plex New 6-Plex" in rows and "Old One" not in rows, rows)
    n = len(posts)
    pg.click('[data-ok="desc-a"]')
    check(len(posts) == n and "Looks right" in pg.inner_text("#desc-rows tr:first-child"), "looks right sends nothing")
    pg.click('[data-city="desc-b"]')
    pg.wait_for_function("document.querySelectorAll('#desc-rows tr.is-done').length === 2")
    check(posts[-1] == {"project": "desc-b", "name": "Riverpoint", "set": {"description": "New 5 Story Apartment Building 64 Residences."},
                        "was": {"description": "A new five-story apartment building with 64 homes."},
                        "note": "Used the city's description instead of the AI rewrite"}, f"city text sent {posts[-1]}")
    check(pg.inner_text('#chips [data-f="desc"] b') == "0", "the AI chip counts down")
    pg.reload()
    pg.wait_for_selector('tr[data-key="B2610907BLDC"]')
    pg.wait_for_selector("#rep-rows tr.is-done", state="attached")   # the report list loads after the permits
    check(pg.locator("tr.is-done").count() == 14 and "Skipped" in pg.inner_text('tr[data-key="B25M0067PDEV"]'), f"done rows stay done after a reload {pg.eval_on_selector_all('tr.is-done', 'rs => rs.map(r => r.dataset.key || r.id || r.parentNode.id)')}")
    pg.evaluate("localStorage.removeItem('sip-admin-done')")
    pg.evaluate("localStorage.setItem('sip-editor', '1')")
    pg.goto(f"{SITE}/admin/")
    pg.click('tr[data-key="B2610907BLDC"] .admin__menu summary')
    pg.click('[data-act="add"][data-key="B2610907BLDC"]')
    pg.wait_for_url(f"{SITE}/")
    pg.wait_for_function("document.querySelector('dialog.editor') && document.querySelector('dialog.editor').open")
    check(pg.input_value("#ed-fromPermit") == "B2610907BLDC" and pg.input_value("#ed-name") == "Khinda 4-unit Apartments", "lands on the map with the form filled")
    check(pg.evaluate("sessionStorage.getItem('sip-add')") is None, "handoff used once")
    pg.keyboard.press("Escape")
    pg.goto(f"{SITE}/admin/")
    pg.screenshot(path=os.path.join(SHOTS, "editor-admin.png"))
    api["me"] = (401, {"error": "Not signed in."})
    pg.evaluate("localStorage.removeItem('sip-editor')")
    pg.reload()
    pg.wait_for_function("!document.getElementById('status').textContent.includes('Checking')")
    check(pg.evaluate("localStorage.getItem('sip-editor')") is None and pg.locator("#actions").is_hidden(), "signed out: editor stays off")
    ctx.close()
    b.close()

print(f"{ok} checks passed")
