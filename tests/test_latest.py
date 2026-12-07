"""latest.py (issue 242, Phase 0): the Latest page's feed. Posts dated by the
city, posts the daily build notices (and the guards on them), news stories,
and the dry-run list. No site pages yet."""
import copy, json, os, sys, tempfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import latest

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1


def proj(pid, **kw):
    base = {"id": pid, "name": pid.title(), "neighborhood": "Logan", "status": "Applied", "units": 12, "permits": [], "milestones": []}
    base.update(kw)
    return base


BLDG = {"id": "B2600001BLDC", "type": "Commercial Building New", "status": "Plan Review", "opened": "2026-10-01"}
DEMO = {"id": "B2600002DEMO", "type": "Demolition Permit", "status": "Pending", "opened": "2026-10-01"}
TRADE = {"id": "B2600003ELEC", "type": "Electrical ePermit", "status": "Pending", "opened": "2026-10-01"}
PROJECTS = [
    proj("alpha", permits=[BLDG, DEMO, TRADE], milestones=[
        {"date": "2026-11-05", "label": "Pre-development conference filed (B26M0001PDEV)"},
        {"date": "2026-11-12", "label": "First of 3 building permits filed"},
        {"date": "2026-11-20", "label": "First trade permit filed; construction likely under way", "estimated": True},
        {"date": "2024-01-01", "label": "Pre-development conference filed (B24M0001PDEV)"}]),
    proj("beta", status="Under Construction", units=4, neighborhood="Browne's Addition",
         milestones=[{"date": "2026-11-16", "label": "Building permit issued (B2600010BLDC)"}],
         incentives=[{"program": "mfte", "date": "2026-11-11", "status": "approved"},
                     {"program": "p2p", "date": "", "status": "approved"}]),
    proj("gamma", status="Under Construction", units=40),
    proj("delta", status="Applied", units=None, neighborhood=""),
]
MATCHES = [
    {"project": "alpha", "url": "https://spokesman.com/a", "link": "https://www.spokesman.com/a", "headline": "The Dirt: Gym; Alpha",
     "outlet": "The Spokesman-Review", "date": "2026-11-29", "roundup": True, "lead": False, "image": "https://img/a.jpg"},
    {"project": "beta", "url": "https://spokesman.com/a", "link": "https://www.spokesman.com/a", "headline": "The Dirt: Gym; Alpha",
     "outlet": "The Spokesman-Review", "date": "2026-11-29", "roundup": True, "lead": True, "image": "https://img/a.jpg"},
    {"project": "gamma", "url": "https://spokanejournal.com/b", "headline": "Apartments planned", "outlet": "Spokane Journal of Business",
     "date": "2026-10-01", "lead": True},
    {"project": "gone", "url": "https://spokesman.com/c", "headline": "X", "outlet": "The Spokesman-Review", "date": "2026-10-01"},
    {"project": "alpha", "url": "https://spokesman.com/old", "headline": "Old", "outlet": "The Spokesman-Review", "date": "2020-01-01"},
]

# --- words
check(latest.num(4) == "four" and latest.num(10) == "10" and latest.num(1200) == "1,200", "AP numbers in sentences")
check(latest.sentence("predev", PROJECTS[0]) == "Pre-development conference filed for Alpha, 12 homes in Logan.", "predev sentence")
check(latest.sentence("filed", PROJECTS[0], {"of": 3}) == "First of three building permits filed for Alpha, 12 homes in Logan.", "first of several")
check(latest.sentence("issued", PROJECTS[3]) == "Building permit issued for Delta.", "no homes, no neighborhood: left out, no filler")
check(latest.sentence("stalled", PROJECTS[2], {"from": "Applied"}).endswith("has stalled: its building permits expired or were withdrawn."), "stall after applying")
check("no city filings in 18 months" in latest.sentence("stalled", PROJECTS[2], {"from": "Pre-Application"}), "stall while exploring")
check(latest.sentence("homes", PROJECTS[2], {"from": 43, "to": 195}) == "The city’s records now show 195 homes for Gamma in Logan, up from 43.", "revised count")
check(latest.sentence("council", PROJECTS[1], {"program": "mfte"}).startswith("City Council approved a multifamily tax exemption (MFTE) contract"),
      "council: the program spelled out")
check(latest.sentence("demolition", PROJECTS[0]) == "Demolition permit issued for Alpha, clearing the site for 12 homes in Logan.", "demolition")
check(latest.sentence("finished", PROJECTS[1]) == "Construction finished on Beta, four homes in Browne’s Addition.", "curly apostrophes")

with tempfile.TemporaryDirectory() as tmp:
    paths = {k: os.path.join(tmp, k) for k in ("feed_path", "state_path", "news_path", "dry_path")}
    json.dump(MATCHES, open(paths["news_path"], "w"))
    run = lambda projects, day: latest.update(projects, day=day, **paths)

    # Day 1: the first run starts watching; only city-dated posts and news.
    feed = run(PROJECTS, "2026-12-01")
    kinds = sorted((x["kind"], x["project"] if "project" in x else x["headline"]) for x in feed["posts"])
    check(feed["since"] == "2026-12-01", "watching since the first run")
    check(("predev", "alpha") in kinds and ("filed", "alpha") in kinds and ("issued", "beta") in kinds and ("council", "beta") in kinds,
          f"posts dated by the city: {kinds}")
    check(not any(x["date"] < "2025-12-01" for x in feed["posts"]), "nothing older than a year")
    check(not any(x.get("detected") for x in feed["posts"]), "first run: nothing noticed")
    check(sum(x["kind"] == "council" for x in feed["posts"]) == 1, "an incentive with no date isn't posted")
    news = [x for x in feed["posts"] if x["kind"] == "news"]
    dirt = next(x for x in news if x["url" if "url" in x else "id"].endswith("/a"))
    check(dirt["projects"] == ["alpha", "beta"] and dirt["names"] == ["Alpha", "Beta"], f"one post per story, every project: {dirt}")
    check(dirt["photo"] == "https://img/a.jpg" and dirt.get("roundup"), "the photo, because the roundup leads with one of its projects")
    jb = next(x for x in news if "spokanejournal" in x["id"])
    check("photo" not in jb, "no share image, no photo")
    check(not any("spokesman.com/c" in x["id"] for x in news), "a story about a project no longer on the map: left out")
    check([x["date"] for x in feed["posts"]] == sorted([x["date"] for x in feed["posts"]], reverse=True), "newest first")
    check(not any("First trade permit" in x.get("text", "") for x in feed["posts"]), "estimated milestones aren't posted")

    # Day 2: a permit issued, a demolition, a stage and a home count change.
    p2 = copy.deepcopy(PROJECTS)
    p2[0]["permits"][0]["status"] = "Issued"
    p2[0]["permits"][1]["status"] = "Issued"
    p2[0]["permits"][2]["status"] = "Issued"          # electrical: not news
    p2[2]["status"] = "Complete"
    p2[2]["units"] = 80
    p2[3]["status"] = "Stalled"
    p2[3]["stalledFrom"] = "Applied"
    p2.append(proj("epsilon", status="Complete"))       # new to the map: not news here
    feed = run(p2, "2026-12-02")
    noticed = sorted((x["kind"], x["project"]) for x in feed["posts"] if x.get("detected"))
    check(noticed == [("demolition", "alpha"), ("issued", "alpha")], f"permits post at once; stages and counts wait a build: {noticed}")
    issued = next(x for x in feed["posts"] if x["kind"] == "issued" and x["project"] == "alpha")
    check(issued["date"] == "2026-12-02" and issued["text"].startswith("Building permit issued for Alpha"), "dated the day it was noticed")

    # Day 3: the stage and count held, so they post, dated the day first seen.
    feed = run(p2, "2026-12-03")
    noticed = sorted((x["kind"], x["project"], x["date"]) for x in feed["posts"] if x.get("detected"))
    check(("finished", "gamma", "2026-12-02") in noticed and ("stalled", "delta", "2026-12-02") in noticed
          and ("homes", "gamma", "2026-12-02") in noticed, f"held for two builds, dated when first seen: {noticed}")
    stalled = next(x for x in feed["posts"] if x["kind"] == "stalled")
    check(stalled["stalledFrom"] == "Applied" and "expired or were withdrawn" in stalled["text"], "stall reason")
    check(not any(x["project"] == "epsilon" for x in feed["posts"] if "project" in x), "a project new to the map brings no posts")
    check(len([x for x in feed["posts"] if x.get("detected")]) == 5, "posts aren't repeated on later builds")

    # A stage that flips and flips back posts nothing.
    p3 = copy.deepcopy(p2)
    p3[0]["status"] = "Complete"
    run(p3, "2026-12-04")
    run(p2, "2026-12-05")
    feed = run(p2, "2026-12-06")
    check(not any(x["kind"] == "finished" and x["project"] == "alpha" for x in feed["posts"]), "a flip-flop never posts")

    # A small home-count change isn't news.
    p4 = copy.deepcopy(p2)
    p4[2]["units"] = 84
    run(p4, "2026-12-07")
    feed = run(p4, "2026-12-08")
    check(not any(x["kind"] == "homes" and x.get("to") == 84 for x in feed["posts"]), "80 to 84 homes: not posted")

    # A noticed issue date that a weekly report also dates: one post.
    p5 = copy.deepcopy(p4)
    p5[1]["permits"] = [dict(BLDG, id="B2600010BLDC", status="Pending")]
    run(p5, "2026-12-09")
    p5[1]["permits"][0]["status"] = "Issued"
    p5[1]["milestones"].append({"date": "2026-12-08", "label": "Building permit issued (B2600010BLDC)"})
    feed = run(p5, "2026-12-10")
    check(sum(x["kind"] == "issued" and x["project"] == "beta" and x["date"] >= "2026-12-01" for x in feed["posts"]) == 1,
          "the report's date wins over the day noticed")

    # More than HOLD_OVER of one kind in a build (a rule change): held, not posted.
    many = [proj(f"p{i}", status="Applied") for i in range(latest.HOLD_OVER + 5)]
    run(p5 + many, "2026-12-11")
    for p in many:
        p["status"], p["stalledFrom"] = "Stalled", "Applied"
    run(p5 + many, "2026-12-12")
    feed = run(p5 + many, "2026-12-13")
    check(not any(x["kind"] == "stalled" and x["project"].startswith("p") for x in feed["posts"] if "project" in x), "a flood is held back")
    check(feed["held"] and feed["held"][-1]["kind"] == "stalled" and feed["held"][-1]["count"] == latest.HOLD_OVER + 5, f"...and listed: {feed['held']}")

    # What the page needs: today's project cards, the tally, hidden posts gone.
    check(feed["projects"]["gamma"] == {"name": "Gamma", "stage": "Complete", "homes": 84, "neighborhood": "Logan"}, f"cards: {feed['projects'].get('gamma')}")
    check(set(feed["tally"]) >= {"permitted", "finished", "filed", "proposals", "stories", "covered"}, "the tally")
    recent = [x for x in feed["posts"] if x["date"] >= feed["tally"]["from"]]
    check(feed["tally"]["finished"] == sum(x.get("homes") or 0 for x in recent if x["kind"] == "finished"), "tally = the posts")
    victim = next(x for x in feed["posts"] if x["kind"] == "predev")
    p6 = copy.deepcopy(p5 + many)
    next(p for p in p6 if p["id"] == victim["project"])["latestHidden"] = [victim["id"]]
    feed = run(p6, "2026-12-14")
    check(not any(x["id"] == victim["id"] for x in feed["posts"]), "a post hidden in the editor is gone")
    check(feed["projects"][victim["project"]]["latestHidden"] == [victim["id"]], "...and the page knows the list, to add to it")
    gone = [p for p in p6 if p["id"] != "gamma"]
    feed = run(gone, "2026-12-15")
    check(not any(x.get("project") == "gamma" for x in feed["posts"]), "a project no longer on the map: its posts go")

    md = open(paths["dry_path"]).read()
    check(md.startswith("# Latest: dry run (2026-12-15)") and "(noticed)" in md and "Held back" in md, "the dry-run list")

# --- context lines and threads (Phase 2)
def mk(pid, hood, units, ms, permits=None, status="Applied", btype="Apartments"):
    return proj(pid, neighborhood=hood, units=units, status=status, buildingType=btype, milestones=ms,
                permits=permits or [])
F = lambda d, n=None: {"date": d, "label": "Building permit filed" if not n else f"First of {n} building permits filed"}
PD = lambda d: {"date": d, "label": "Pre-development conference filed (X)"}
C = [mk("old", "Logan", 200, [F("2026-02-01")]),
     mk("mid", "Logan", 60, [F("2026-05-01")]),
     mk("big", "Hillyard", 80, [F("2026-11-01")]),          # largest since "old" (200)? no: 80 < 200
     mk("huge", "Hillyard", 300, [F("2026-10-01")]),         # the largest in 2026
     mk("first", "Peaceful Valley", 4, [F("2026-09-01")]),   # first in its neighborhood, 8 months in
     mk("early", "Bemiss", 4, [F("2026-02-15")]),            # first, but too early in the records to say so
     mk("pre2025", "Logan", 500, [F("2025-06-01")]),         # before the records are complete: not compared
     mk("iss", "Logan", 12, [{"date": "2026-08-01", "label": "Building permit issued (B1)"}], btype="Duplex",
        permits=[{"id": "B1", "type": "Residential Building Permit", "status": "Issued", "opened": "2026-05-01"}])]
posts = latest.dated_posts(C, "2025-01-01")
latest.context(posts, C)
ctx = {x["project"]: x.get("context", "") for x in posts}
check(ctx["huge"] == "The largest housing permit filed in 2026.", f"largest this year: {ctx['huge']}")
check(ctx["big"] == "", f"80 homes after a 300 a month before: nothing to say: {ctx['big']}")
check(ctx["first"] == "The first housing permit filed in Peaceful Valley in 2026.", f"first in a neighborhood: {ctx['first']}")
check(ctx["early"] == "", "too early in the year to call anything the first")
check(ctx["pre2025"] == "", "before the complete records: no claims")
check(ctx["mid"] == "", "60 homes, three months after 200: nothing")
check(ctx["iss"] == "Issued 3 months after its first permit was filed.", f"issued: time since filing: {ctx['iss']}")
later = latest.dated_posts([mk("next", "Logan", 250, [F("2027-03-01")])] + C, "2025-01-01")
latest.context(later, C + [mk("next", "Logan", 250, [F("2027-03-01")])])
nxt = next(x for x in later if x["project"] == "next")
check(nxt["context"] == "The largest housing permit filed since Huge (300 homes) in October 2026.", f"largest since, across a year end: {nxt['context']}")
homes_post = latest.post("homes", "2026-12-01", C[0], True, {"from": 43, "to": 195})
latest.context([homes_post], C)
check(homes_post["context"] == "The map and its totals now use the new number.", "revised count")

story = {"id": "news:x", "kind": "news", "date": "2026-11-29", "projects": ["mid", "first"]}
old_post = latest.post("filed", "2026-05-01", C[1], False)        # too long before the story
near = [latest.post("predev", f"2026-11-0{i}", C[4], False) for i in range(1, 6)]
feed_posts = [story, old_post] + near
latest.threads(feed_posts)
check(story["thread"] == [x["id"] for x in near[-3:]], f"a story gathers its projects' recent posts, three at most, oldest first: {story.get('thread')}")
check(all(x.get("inThread") == "news:x" for x in near[-3:]) and "inThread" not in old_post and "inThread" not in near[0], "...and only those")

# --- Phase 3: the weekly wrap-up, Most covered, RSS, the held-back note
WEEK = [{"id": "a", "kind": "issued", "date": "2026-12-05", "homes": 31}, {"id": "b", "kind": "finished", "date": "2026-12-03", "homes": 48},
        {"id": "c", "kind": "predev", "date": "2026-12-01", "homes": None}, {"id": "d", "kind": "issued", "date": "2026-11-20", "homes": 9},
        {"id": "e", "kind": "filed", "date": "2026-11-12", "homes": 18}, {"id": "f", "kind": "filed", "date": "2026-10-02", "homes": 30},
        {"id": "g", "kind": "filed", "date": "2026-09-02", "homes": 30}, {"id": "h", "kind": "filed", "date": "2025-12-02", "homes": 99}]
w = latest.wrapup(WEEK, "2026-12-06")
check((w["from"], w["permitted"], w["finished"], w["proposals"]) == ("2026-11-30", 31, 48, 1), f"the week: {w}")
check(w["filed"][0]["month"] == "2026-01" and w["filed"][-1]["month"] == "2026-12", "months from January (complete records) to now")
check(sum(m["homes"] for m in w["filed"]) == 78, "2025 filings left out of the chart")
check(w["sentence"] == "November’s 18 homes filed is above the monthly average of 7 since January.", f"sentence: {w.get('sentence')}")
NEWS3 = [{"project": "alpha", "url": f"https://x/{i}", "headline": "H", "outlet": "O", "date": "2026-0%d-01" % (i + 1)} for i in range(3)]
NEWS3 += [{"project": "beta", "url": "https://x/9", "headline": "H", "outlet": "O", "date": "2026-05-01"},
          {"project": "gamma", "url": "https://x/old", "headline": "H", "outlet": "O", "date": "2023-01-01"},
          {"project": "gamma", "url": "https://x/old2", "headline": "H", "outlet": "O", "date": "2026-02-01"}]
mc = latest.most_covered(NEWS3, {"alpha": "Alpha", "beta": "Beta", "gamma": "Gamma"}, "2026-12-06")
check(mc == [{"project": "alpha", "stories": 3}], f"two stories or more, in the past two years: {mc}")
feedx = {"posts": [{"id": "news:https://x/1", "kind": "news", "date": "2026-12-01", "outlet": "The Spokesman-Review", "headline": "A & B",
                    "link": "https://x/1", "projects": ["alpha"], "roundup": True},
                   {"id": "issued:alpha:2026-11-30", "kind": "issued", "date": "2026-11-30", "project": "alpha", "text": "Building permit issued for Alpha.",
                    "context": "Issued 3 months after its first permit was filed."}], "projects": {"alpha": {"name": "Alpha"}}}
x = latest.rss(feedx)
check(x.startswith('<?xml') and x.count("<item>") == 2 and "A &amp; B" in x and "/p/alpha/" in x and "In this roundup: Alpha" in x, "RSS")
import xml.dom.minidom
xml.dom.minidom.parseString(x.encode())
check(True, "RSS parses")
with tempfile.TemporaryDirectory() as tmp:
    paths = {k: os.path.join(tmp, k) for k in ("feed_path", "state_path", "news_path", "dry_path")}
    json.dump([], open(paths["news_path"], "w"))
    latest.update(PROJECTS, day="2026-12-01", **paths)
    check(os.path.exists(os.path.join(tmp, "latest.xml")), "data/latest.xml written beside the feed")
    real_update = latest.update
    latest.update = lambda projects: {"built": "2026-12-10", "held": [{"day": "2026-12-09", "kind": "stalled", "count": 71},
                                                                      {"day": "2026-11-01", "kind": "issued", "count": 30}]}
    notes = latest.run(PROJECTS)
    latest.update = real_update
    check(len(notes) == 1 and notes[0].startswith("Latest: 71 projects stalled were held back on Dec. 9"), f"a build note for /admin/, past week only: {notes}")

print(f"latest: {ok} checks passed")
