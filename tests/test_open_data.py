"""The public data API (open_data.py, issue 335): the files match the site's
numbers, only allowlisted fields get out, missing and estimated values read
honestly, merged and retired ids are listed, hostile text stays text, a bad
build keeps the last good snapshot, the v1 fields never disappear, and only
/open-data/ is readable from other sites. No network."""
import copy, csv, io, json, os, re, shutil, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
import open_data as O
import prerender, projects_csv

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

DATA = json.load(open(os.path.join(HERE, "fixtures", "projects.json"), encoding="utf-8"))
HOMES = json.load(open(os.path.join(HERE, "fixtures", "houses.json"), encoding="utf-8"))["homes"]
files = O.build(DATA, HOMES, today="2026-12-20")
check(O.validate(files, DATA["totals"]) == [], f"the fixture snapshot is valid: {O.validate(files, DATA['totals'])[:3]}")

# ---- the same numbers as the site ------------------------------------------
summary, city = files["summary.json"], DATA["totals"]["city"]
check(summary["groups"]["pipeline"]["homes"] == prerender.in_stages(city, prerender.PIPELINE),
      "pipeline homes = the headline")
check(summary["groups"]["exploring"]["homes"] == prerender.in_stages(city, ["Pre-Application"]), "exploring = the site")
check(summary["groups"]["complete"]["homes"] == prerender.in_stages(city, ["Complete"]), "complete = the site")
stalled = summary["groups"]["stalledExploring"]["homes"] + summary["groups"]["stalledApplied"]["homes"]
check(stalled == prerender.in_stages(city, ["Stalled"]), "both kinds of stalled add up to Stalled")
check(sum(summary["byStage"][c]["houses"] for c in O.ALL_CODES) == prerender.in_stages(city, list(city), "houses"), "houses")
check(sum(summary["byStage"][c]["adus"] for c in O.ALL_CODES) == prerender.in_stages(city, list(city), "adus"), "ADUs")
check(summary["byStage"]["construction"]["houses"] > 0, "the fixture has houses to count")
check(all(c in ("applied", "approved", "construction", "complete", "exploring") for c in O.ALL_CODES[:5]), "codes")
rows = list(csv.DictReader(io.StringIO(projects_csv.to_csv(DATA["projects"]))))
check(len(rows) == files["projects.json"]["count"], "as many projects as projects.csv")
check(sum(int(r["units"] or 0) for r in rows) == sum(p["units"] or 0 for p in files["projects.json"]["projects"]),
      "the same homes as projects.csv")
areas = {a["id"]: a for a in files["areas.json"]["areas"]}
for name, bucket in DATA["totals"]["hoods"].items():
    a = areas["n/" + O.slug(name)]
    check(sum(v["homes"] for v in a["byStage"].values()) == sum(v["homes"] for v in bucket.values()), f"{name} homes")
for n in DATA["totals"]["districts"]:
    check(f"d/{n}" in areas and areas[f"d/{n}"]["url"].endswith(f"/d/{n}/"), f"district {n}")
check(all(a["url"].endswith(f"/{a['id']}/") for a in areas.values()), "area ids are the site's paths")

# A total that doesn't match the site stops the snapshot.
wrong = copy.deepcopy(DATA["totals"])
wrong["city"]["Applied"]["homes"] += 1
check(any("Applied" in e for e in O.validate(files, wrong)), "a mismatch with the site is caught")

# ---- only allowlisted fields -------------------------------------------------
CANARY = "CANARY-7f3a"
hostile = copy.deepcopy(DATA)
p = hostile["projects"][0]
p.update({"notes": CANARY, "adminNote": CANARY, "imageUrl": f"https://x.test/{CANARY}.jpg", "imageCredit": CANARY,
          "newsAuto": [{"title": CANARY, "url": "https://news.test/"}], "edited": [CANARY], "svPano": CANARY,
          "landValue": 4_000_000, "lastSale": {"price": 1, "buyer": CANARY}, "_draft": CANARY,
          "name": 'Tower <script>alert(1)</script>\x07 "quoted"',
          "people": [{"role": "Owner", "name": CANARY}, {"role": "Developer", "name": "Acme", "email": f"{CANARY}@x.test", "phone": CANARY}],
          "sourceUrls": ["javascript:alert(1)", f"/admin/{CANARY}", "https://records.test/a"],
          "fields": [{"label": "Owner", "value": CANARY}]})
p["permits"] = (p.get("permits") or []) + [{"id": "X1", "url": "javascript:alert(1)", "storage": CANARY}]
hfiles = O.build(hostile, HOMES + [{**HOMES[0], "id": "H-CANARY", "owner": CANARY, "phone": CANARY}])
text = "".join(O.dump(v) for v in hfiles.values())
check(CANARY not in text, "no private field, owner, photo, news item, draft or admin path gets out")
check(O.validate(hfiles) == [], f"the hostile snapshot still validates: {O.validate(hfiles)[:3]}")
d = hfiles[f"projects/{p['id']}.json"]["project"]
check(d["name"] == 'Tower <script>alert(1)</script> "quoted"', "hostile text stays text, control characters gone")
check("javascript:" not in text, "no javascript: links")
check(d["sources"][-1] == "https://records.test/a" and all(u.startswith("https://") for u in d["sources"]), "only web links")
check(d["people"] == [{"role": "Developer", "name": "Acme"}], "people: role and name only, never owners")
check(any(x["number"] == "X1" and x["url"] is None for x in d["permits"]), "a bad permit link becomes null")
bad = copy.deepcopy(files)
bad["projects.json"]["projects"][0]["email"] = "x@y.z"
check(any("not allowed" in e for e in O.validate(bad)), "an extra field stops the snapshot")

# ---- null, zero and estimates ------------------------------------------------
odd = copy.deepcopy(DATA)
q = odd["projects"][1]
q.update({"units": None, "unitsEstimated": True, "stories": 0, "stageSinceExact": False, "address": "  ",
          "zone": "", "acres": None, "statusUpdated": "not a date",
          "milestones": [{"date": "2026-01-02", "label": "Permit issued", "estimated": True}, {"date": "", "label": "x"}]})
d = O.build(odd, HOMES)[f"projects/{q['id']}.json"]["project"]
check(d["units"] is None and d["unitsEstimated"] is True, "unknown units are null, and an estimate says so")
check(d["stories"] is None and d["address"] is None and d["zoning"] is None and d["lotAcres"] is None, "blanks are null")
check(d["stageSince"] is None and d["stageSinceEstimated"] is True, "a bad date is null; an inferred one is marked")
check(d["milestones"] == [{"date": "2026-01-02", "label": "Permit issued", "estimated": True}], "estimated milestones kept")
check(O.build(odd, HOMES)["summary.json"]["unknownUnits"] >= 1, "projects with unknown units are counted")

# ---- "Tidied by AI", as on the project page ---------------------------------
ai = copy.deepcopy(DATA)
ai["projects"][0].update(description="Four homes.", descriptionCity="NEW 4PLEX")
ai["projects"][1].update(description="Same words.", descriptionCity="Same words.")
ai["projects"][2].pop("descriptionCity", None)
fa = O.build(ai, HOMES)
one = lambda i: fa[f"projects/{ai['projects'][i]['id']}.json"]["project"]
check(one(0)["descriptionTidiedByAI"] is True and one(0)["cityDescription"] == "NEW 4PLEX", "AI rewrite flagged, city text kept")
check(one(1)["descriptionTidiedByAI"] is False and one(1)["cityDescription"] is None, "city text as is: no flag")
check(one(2)["descriptionTidiedByAI"] is False and one(2)["cityDescription"] is None, "no city text: no flag")
st_list = files["summary.json"]["stages"]
check([x["code"] for x in st_list] == O.ALL_CODES and [x["step"] for x in st_list] == [0, 1, 2, 3, 4, 0, 1], "stage steps")

# ---- stages ------------------------------------------------------------------
st = copy.deepcopy(DATA)
for x, frm in zip(st["projects"][:3], ["Pre-Application", "Applied", None]):
    x["status"] = "Stalled"
    x.pop("stalledFrom", None)
    if frm:
        x["stalledFrom"] = frm
sf = O.build(st, HOMES)
for x, want in zip(st["projects"][:3], ["stalled-exploring", "stalled-applied", "stalled-applied"]):
    check(sf[f"projects/{x['id']}.json"]["project"]["stage"]["code"] == want, f"{x['id']}: {want}")
g = sf["summary.json"]["groups"]
check(g["stalledExploring"]["projects"] == 1 and g["stalledApplied"]["projects"] == 2, "the two kinds counted apart")
check(O.stage("Stalled") == {"code": "stalled-applied", "label": "Stalled after applying"}, "no stalledFrom: after applying")
check(set(O.LABELS) == set(O.ALL_CODES), "every code has a label")

# ---- ids: merged, retired, back again ----------------------------------------
ids = [x["id"] for x in DATA["projects"]]
prev = {"current": ids + ["gone-1", "merged-1"], "retired": {"old-2": "2026-11-01", ids[0]: "2026-10-01"}}
f2 = O.build(DATA, HOMES, moved={"merged-1": ids[0], "dead-target": "nowhere"}, previous_ids=prev, today="2026-12-20")
m = f2["ids.json"]
check(m["moved"] == {"merged-1": ids[0]}, "a merged id points to the project that has it now")
check(m["retired"] == {"gone-1": "2026-12-20", "old-2": "2026-11-01"}, "retired ids keep their date")
check(ids[0] not in m["retired"], "a project that comes back is current again")

# ---- snapshot ids and revisions ------------------------------------------------
snaps = {v["snapshot"] for k, v in files.items() if k not in ("schema.json", "changelog.json")}
check(len(snaps) == 1, "one snapshot id across the files")
check(O.build(DATA, HOMES)["manifest.json"]["snapshot"] == files["manifest.json"]["snapshot"], "same data, same snapshot")
changed = copy.deepcopy(DATA)
changed["projects"][2]["name"] = "Renamed"
f3 = O.build(changed, HOMES)
check(f3["manifest.json"]["snapshot"] != files["manifest.json"]["snapshot"], "new data, new snapshot")
same = [k for k in files if k.startswith("projects/") and files[k]["project"] == f3[k]["project"]]
check(len(same) == len(DATA["projects"]) - 1, "only the changed project's detail file changes")
mixed = copy.deepcopy(files)
mixed["areas.json"]["snapshot"] = "other"
check(any("mixed" in e for e in O.validate(mixed)), "mixed snapshots are caught")

# ---- the v1 contract never loses a field ---------------------------------------
V1 = {
    "project": "id name address url stage stageSince stageSinceEstimated units unitsEstimated buildingType middleHousing "
               "stories neighborhoodCouncil councilDistrict lat lng parcel firstFiled lastActivity revision",
    "projectDetail": "description descriptionTidiedByAI cityDescription zoning lotAcres homesPerAcre milesToFrequentTransit people permits milestones incentives sources",
    "home": "id kind stage address lat lng filed neighborhoodCouncil councilDistrict permitUrl",
}
sch = files["schema.json"]["definitions"]
for kind, names in V1.items():
    have = set(sch[kind]["properties"])
    check(set(names.split()) <= have, f"{kind}: v1 fields still there")
check(set(V1["project"].split()) <= set(sch["projectDetail"]["properties"]), "a detail has every list field")
check(set(sch["byStage"]["required"]) >= {"exploring", "applied", "approved", "construction", "complete",
                                         "stalled-exploring", "stalled-applied"}, "v1 stage codes stay")
check(set(files) >= {"manifest.json", "summary.json", "projects.json", "areas.json", "homes.json", "ids.json",
                     "schema.json", "changelog.json"}, "v1 files")
man = files["manifest.json"]
check(man["license"]["name"] == "CC BY 4.0" and man["generated"] == DATA["builtAt"] and man["sourceFreshness"], "manifest")
check(files["changelog.json"]["versions"][0]["version"] == O.SCHEMA_VERSION == files["schema.json"]["version"], "changelog")

# ---- writing: last good snapshot stays ---------------------------------------
root = tempfile.mkdtemp()
try:
    for name, src in (("projects.json", "projects.json"), ("houses.json", "houses.json")):
        shutil.copy(os.path.join(HERE, "fixtures", src), os.path.join(root, name))
    out = os.path.join(root, "open-data", "v1")
    check(O.write(root) == [], "first write")
    first = open(os.path.join(out, "manifest.json")).read()
    check(os.path.isfile(os.path.join(out, "projects", DATA["projects"][0]["id"] + ".json")), "detail files written")
    check(json.loads(open(os.path.join(out, "summary.json")).read())["groups"] == summary["groups"], "written = built")
    mtime = os.path.getmtime(os.path.join(out, "manifest.json"))
    check(O.write(root) == [] and os.path.getmtime(os.path.join(out, "manifest.json")) == mtime, "unchanged: untouched")

    broken = copy.deepcopy(DATA)
    broken["totals"]["city"]["Complete"]["homes"] += 5
    json.dump(broken, open(os.path.join(root, "projects.json"), "w"))
    warns = O.write(root)
    check(warns and "yesterday" in warns[0], "a bad build says so")
    check(open(os.path.join(out, "manifest.json")).read() == first, "and the last good snapshot stays")
    check(not os.path.exists(out + ".new"), "no half-written folder left")

    # Cut off between the two renames: v1 gone, v1.old there.
    os.rename(out, out + ".old")
    O.write(root)
    check(open(os.path.join(out, "manifest.json")).read() == first, "an interrupted swap is put back")
    check(not os.path.exists(out + ".old"), "and tidied")
finally:
    shutil.rmtree(root, ignore_errors=True)

# ---- headers: only /open-data/ is open to other sites ------------------------
headers = open(os.path.join(REPO, "_headers"), encoding="utf-8").read()
blocks = re.findall(r"^(/\S*)\n((?:  .+\n?)+)", headers, re.M)
open_paths = [path for path, body in blocks if "Access-Control-Allow-Origin" in body]
check(open_paths == ["/open-data/*"], f"only /open-data/* allows other origins: {open_paths}")
body = dict(blocks)["/open-data/*"]
check("Access-Control-Allow-Origin: *" in body and "ETag" in body, "any origin, ETag readable")
check("Access-Control-Allow-Credentials" not in headers, "never with credentials")
routes = json.load(open(os.path.join(REPO, "_routes.json")))
check(not any(r.startswith("/open-data") for r in routes["include"]), "the data skips the Functions")
check("open-data" in open(os.path.join(REPO, "tools", "save_refresh.sh")).read(), "the refresh saves it")
check("open-data" in open(os.path.join(REPO, "tools", "check_generated.sh")).read(), "PRs can't carry it")

print(f"test_open_data: {ok} checks passed")
