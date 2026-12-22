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
import houses, pages, prerender, projects_csv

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

# The same in every neighborhood and district, stage by stage, with houses, ADUs
# and both kinds of stalled. The fixture has no stalled projects, so make some.
mixed_st = copy.deepcopy(DATA)
for i, x in enumerate([x for x in mixed_st["projects"] if x.get("units") and x.get("neighborhoodCouncil")][:6]):
    x.update(status="Stalled", stalledFrom=("Pre-Application", "Applied")[i % 2])
site_totals = houses.totals(mixed_st["projects"], HOMES, list(DATA["totals"]["city"]))
mf = O.build(mixed_st, HOMES)
check(O.validate(mf, site_totals) == [], f"stalled snapshot matches the site: {O.validate(mf, site_totals)[:3]}")
mg = mf["summary.json"]["groups"]
check(mg["stalledExploring"]["projects"] == mg["stalledApplied"]["projects"] == 3
      and mg["stalledExploring"]["homes"] and mg["stalledApplied"]["homes"], "both kinds of stalled are there")
mrows = list(csv.DictReader(io.StringIO(projects_csv.to_csv(mixed_st["projects"]))))
csv_codes = {n: [c] for n, c in O.STAGE_CODES.items()} | {"Stalled": list(O.STALLED_CODES.values())}
places = [("city", mf["summary.json"]["byStage"], mrows)]
for a in mf["areas.json"]["areas"]:
    col = "neighborhood_council" if a["kind"] == "neighborhoodCouncil" else "council_district"
    name = a["name"].replace("District ", "") if col == "council_district" else a["name"]
    places.append((a["id"], a["byStage"], [r for r in mrows if r[col].strip() == name]))
for where, by, rs in places:
    for name, codes in csv_codes.items():
        rr = [r for r in rs if r["stage"] == name]
        check(sum(by[c]["projects"] for c in codes) == len(rr)
              and sum(by[c]["projectHomes"] for c in codes) == sum(int(r["units"] or 0) for r in rr),
              f"{where} {name}: the same as projects.csv")
# Each kind of slip is caught, even where the area's total homes still add up.
hood = next(n for n, b in site_totals["hoods"].items() if b["Stalled"]["homes"])
for field, stage_name in (("houses", "Under Construction"), ("adus", "Applied"), ("projectHomes", "Stalled")):
    slip = copy.deepcopy(site_totals)
    slip["hoods"][hood][stage_name][field] += 1
    check(any(O.slug(hood) in e and stage_name in e for e in O.validate(mf, slip)), f"{hood}: a {field} slip is caught")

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

# ---- the v1 contract: nothing a reader relies on goes away ---------------------
FROZEN = os.path.join(HERE, "fixtures", "open-data-v1.json")
KINDS = {type(None): "null", bool: "boolean", int: "integer", float: "number", str: "string", dict: "object", list: "array"}

def contract(files):
    """What a v1 reader can rely on: the record schemas (types, no prose), and
    the top-level keys and types of each file."""
    def bare(x):
        if isinstance(x, dict):
            return {k: bare(v) for k, v in x.items() if not (k == "description" and isinstance(v, str))}
        return x
    names = [k for k in files if "/" not in k] + [next(k for k in files if k.startswith("projects/"))]
    return {"definitions": bare(files["schema.json"]["definitions"]),
            "groups": O.GROUPS,
            "files": {("projects/{id}.json" if "/" in k else k): {f: KINDS[type(v)] for f, v in files[k].items()}
                      for k in sorted(names)}}

def breaks(old, new, where=""):
    """Every way new would break a reader written for old."""
    out = []
    if isinstance(old, dict) and isinstance(new, dict):
        for k, v in old.items():
            if k not in new:
                out.append(f"{where}/{k} removed")
            else:
                out += breaks(v, new[k], f"{where}/{k}")
    elif where.endswith("/type"):       # fewer types is safe, a new one (or null) isn't
        listed = lambda x: set(x if isinstance(x, list) else [x])
        extra = listed(new) - listed(old) - ({"integer"} if "number" in listed(old) else set())
        if extra:
            out.append(f"{where} may now be {sorted(extra)}")
    elif where.endswith(("/required", "/enum")) and isinstance(old, list) and isinstance(new, list):
        gone = [x for x in old if x not in new]
        if gone:
            out.append(f"{where} lost {gone}")
    elif old != new:
        out.append(f"{where} was {old}, now {new}")
    return out

now = contract(files)
frozen = json.load(open(FROZEN, encoding="utf-8")) if os.path.exists(FROZEN) else {}
check(breaks(frozen, now) == [], f"breaks v1 readers; it needs /open-data/v2/ (see POLICY): {breaks(frozen, now)[:5]}")
if "--freeze" in sys.argv:
    with open(FROZEN, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(now, indent=1, sort_keys=True) + "\n")
    frozen = now
check(frozen == now, "v1 grew: note it in open_data.CHANGELOG, then run python3 tests/test_open_data.py --freeze")

def tampered(change):
    c = copy.deepcopy(now)
    change(c)
    return breaks(now, c)
props = lambda c, kind="project": c["definitions"][kind]["properties"]
check(tampered(lambda c: props(c).pop("units")), "a removed field is caught")
check(tampered(lambda c: props(c, "projectDetail")["permits"]["items"]["properties"].pop("filed")), "and one inside a list")
check(tampered(lambda c: props(c)["units"].update(type="string")), "a changed type is caught")
check(tampered(lambda c: props(c)["lat"].update(type=["number", "null"])), "a field that can newly be null is caught")
check(tampered(lambda c: c["definitions"]["byStage"]["required"].remove("stalled-applied")), "a dropped stage is caught")
check(tampered(lambda c: props(c)["stage"]["properties"]["code"]["enum"].remove("approved")), "a renamed code is caught")
check(tampered(lambda c: c["files"]["ids.json"].pop("moved")), "a missing part of a file is caught")
check(tampered(lambda c: c.update(groups={**O.GROUPS, "pipeline": ["applied"]})), "a changed meaning of pipeline is caught")
check(not tampered(lambda c: props(c).update(extra={"type": "string"})), "a new field breaks nobody")
check(set(props(now)) <= set(props(now, "projectDetail")), "a detail has every list field")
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

    # Stopped while still writing the new folder, then run again the next day.
    renamed = copy.deepcopy(DATA)
    gone_id, kept_id = DATA["projects"][0]["id"], DATA["projects"][1]["id"]
    renamed["projects"] = renamed["projects"][1:]
    renamed["totals"] = houses.totals(renamed["projects"], HOMES, list(DATA["totals"]["city"]))
    json.dump(renamed, open(os.path.join(root, "projects.json"), "w"))
    real_dump, calls = O.dump, []
    size_checks = len(O.build(renamed, HOMES))      # validate() dumps each file once before any is written
    def dies(obj):
        calls.append(1)
        if len(calls) > size_checks + 5:
            raise KeyboardInterrupt
        return real_dump(obj)
    O.dump = dies
    try:
        O.write(root)
        check(False, "the write was meant to stop")
    except KeyboardInterrupt:
        pass
    finally:
        O.dump = real_dump
    check(os.path.isdir(out + ".new"), "it stopped partway through the new folder")
    check(open(os.path.join(out, "manifest.json")).read() == first, "readers still have the whole last snapshot")
    # The next run finishes the job, and reads the merge from the site's own redirects.
    with open(os.path.join(root, "_redirects"), "w") as handle:
        handle.write(f"{pages.REDIRECTS_START}\n/p/{gone_id}/* /p/{kept_id}/ 301\n")
    check(O.write(root) == [] and not os.path.exists(out + ".new"), "the next run publishes and tidies up")
    ids_now = json.load(open(os.path.join(out, "ids.json")))
    check(ids_now["moved"] == {gone_id: kept_id} and gone_id not in ids_now["retired"], "a merged id forwards to its new project")
    check(not os.path.exists(os.path.join(out, "projects", gone_id + ".json")), "and its old file is gone")
    first = open(os.path.join(out, "manifest.json")).read()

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
