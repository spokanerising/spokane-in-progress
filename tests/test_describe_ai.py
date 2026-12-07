"""describe_ai.py (issue 204): the model's description rewrites and the checks they must pass."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import describe_ai as D

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# Numbers: digits, words, ordinals and plex words all count; permit numbers don't.
check(D.numbers("New 3 story 4-Unit Townhome") == {"3", "4"}, D.numbers("New 3 story 4-Unit Townhome"))
check(D.numbers("A new three-story building with four homes") == {"3", "4"}, "spelled out")
check(D.numbers("twenty-four homes on the first floor") == {"24", "1"}, D.numbers("twenty-four homes on the first floor"))
check(D.numbers("Cook St 6-Plex") == D.numbers("a sixplex") == {"6"}, "plex words")
check(D.numbers("12,000 sq. ft. for $3.3 million, B25M0032PDEV") == {"12000", "3.3"}, D.numbers("12,000 sq. ft. for $3.3 million, B25M0032PDEV"))
check(D.numbers("Duplexes and a 2nd duplex") == {"2"}, "plural plex, ordinal")

src = "New 2 story 4-Unit Townhome."
check(D.check(src, "A new two-story townhouse building with four homes.") is None, "a good rewrite passes")
check("dropped number 4" == D.check(src, "A new two-story townhouse building."), "a dropped number")
check("added number 6" == D.check(src, "A new two-story townhouse building with four homes and six garages."), "an added number")
check(D.check(src, "A new two-story townhome building with four homes.").startswith("word not allowed"), "townhomes")
check(D.check(src, "A luxury two-story townhouse building with four homes.").startswith("word not allowed"), "sales words")
check(D.check(src, "An affordable two-story townhouse building with four homes.").startswith("added word"), "affordable not in source")
check(D.check("Affordable 4-unit building.", "An affordable building with four homes.") is None, "affordable in source is fine")
check(D.check(src, "Here is the rewrite: a two-story building with four homes.").startswith("word not allowed"), "chatter")
check(D.check(src, "") == "empty", "empty")
check(D.check(src, "A two-story building with four homes.\nSecond paragraph.") == "more than one paragraph", "two paragraphs")
check(D.check(src, "A two-story building with four homes. " * 6) == "too long", "too long")
check(D.check("New 12 unit building.", "12 homes in a new building.") == "starts with a numeral", "numeral first")
three = "New 3 story 3 unit residential building. New 2 story 4 unit residential building. New 3 story 4 unit residential building."
check(D.check(three, "Three new residential buildings: a three-story building with three homes, a two-story building with four, and a three-story building with four.") is None,
      "a count of the city's lines may be added")
two = "New 2 story 4 unit building. New 2 story 4 unit building."
check(D.check(two, "Two new two-story buildings with four homes each.") is None, "two lines, two buildings")
check(D.check(two, "Three new two-story buildings with four homes each.") == "added number 3", "a wrong building count")
check(D.check("MONROE LOFTS Renovation of a funeral home to apartments", "Converts a former funeral home into apartments.",
              "1 W Monroe", "Monroe Lofts") is None, "a name from the text")
check(D.check("Renovation of a funeral home", "Converts a former funeral home.", "1 W Monroe", "Monroe Lofts").startswith("name"),
      "a name not in the text")

check(D.check("Phase I of a 3 story building.", "Phase I of a three-story building.") is None, "Phase I isn't the model talking")
check(D.check("New 3 story building.", "I made a three-story building.").startswith("word not allowed"), "but I still is")

# Parsing the model's two lines.
check(D.parse("NAME: none\nTEXT: A new duplex.") == (None, "A new duplex."), "plain")
check(D.parse("<think>hmm</think>\n**NAME:** Monroe Lofts\n**TEXT:** \"Converts a funeral home.\"") == ("Monroe Lofts", "Converts a funeral home."), "bold, quotes, thinking")
check(D.parse("A new duplex.") == (None, "A new duplex."), "no labels")

# Rewriting: who's eligible, the cache, names, errors and Stop.
calls = []
def fake(reply):
    def ask(model, msgs):
        calls.append(msgs[-1]["content"])
        if isinstance(reply, Exception):
            raise reply
        return reply
    return ask

p = {"id": "a", "name": "1915 N Cook St", "autoAdded": True, "description": "Cook St 6-Plex New 6-Plex apartment building."}
check(D.eligible(p), "auto-added with a description")
check(not D.eligible(dict(p, edited=["description"])), "Anthony's description is never sent")
check(not D.eligible(dict(p, autoAdded=False)), "only automatic projects")
check(not D.eligible(dict(p, description=" ")), "no description, nothing to do")

cache = {}
r = D.rewrite(p, "m", cache, fake("NAME: Cook St 6-Plex\nTEXT: A new sixplex apartment building."))
check(r["reason"] is None and r["name"] == "Cook St 6-Plex" and r["output"] == "A new sixplex apartment building.", r)
check("1915 N Cook St" in calls[-1] and "Cook St 6-Plex New" in calls[-1], "name and text sent")
n = len(calls)
D.rewrite(p, "m", cache, fake("unused"))
check(len(calls) == n, "cached: not sent again")
D.rewrite(dict(p, description=p["description"] + " Two stories."), "m", cache, fake("NAME: none\nTEXT: x"))
check(len(calls) == n + 1, "changed text is sent again")
check(D.rewrite(dict(p, name="Cook Street Sixplex"), "m", {}, fake("NAME: Cook St 6-Plex\nTEXT: A new sixplex apartment building."))["name"] is None,
      "no name offered when the project already has a real one")
check(D.rewrite(dict(p, edited=["name"]), "m", {}, fake("NAME: Cook St 6-Plex\nTEXT: A new sixplex apartment building."))["name"] is None,
      "no name offered when Anthony edited it")
check(D.rewrite(p, "m", {}, fake(RuntimeError("timeout")))["reason"].startswith("error"), "a failed call is a rejected rewrite")
try:
    D.rewrite(p, "m", {}, fake(D.Stop("429")))
    check(False, "Stop should pass through")
except D.Stop:
    ok += 1
try:
    D.rewrite(p, "m", {}, fake("NAME: none\nTEXT: x"), budget=[0])
    check(False, "an empty budget stops")
except D.Stop:
    ok += 1
check("/no_think" in D.messages("@cf/qwen/qwen3-30b-a3b-fp8", "n", "s")[-1]["content"], "Qwen3 answers without thinking")
check("/no_think" not in D.messages("@cf/meta/llama-3.1-8b-instruct-fp8-fast", "n", "s")[-1]["content"], "Llama gets the plain prompt")

# The dry run: both models side by side, edited descriptions skipped, Stop ends one model only.
tmp = tempfile.mkdtemp()
projects = [p, dict(p, id="b", name="2 E Main Ave", description="New 2 story 4-Unit Townhome."),
            dict(p, id="c", edited=["description"]), {"id": "d", "autoAdded": True, "name": "x"}]
def ask(model, msgs):
    if model == "bad":
        raise D.Stop("Cloudflare 429")
    text = msgs[-1]["content"]
    return ("NAME: Cook St 6-Plex\nTEXT: A new sixplex apartment building." if "6-Plex" in text
            else "NAME: none\nTEXT: A new two-story townhome building with four homes.")
res = D.dry_run(projects, ["good", "bad"], ask, os.path.join(tmp, "cache.json"), os.path.join(tmp, "out"), log=lambda *a: None)
check(res["skippedEdited"] == 1 and res["skippedOurs"] == 0 and len(res["projects"]) == 2, res)
check(res["stats"]["good"] == {"ok": 1, "rejected": 1} and "bad" in res["stopped"], res["stats"])
md = open(os.path.join(tmp, "out.md")).read()
check("| [1915 N Cook St](https://projects.spokanerising.com/p/a/)" in md and "**Name:** Cook St 6-Plex" in md, md)
check("✗ A new two-story townhome" in md and "word not allowed" in md, "rejections shown with the reason")
check(json.load(open(os.path.join(tmp, "cache.json"))), "cache saved")

# Phase 0 round 2: numbers given twice must survive twice; no invented "single-family"; our own plat sentences skipped.
check(D.check("A 4-lot short plat, dividing land for 4 new homes.", "A four-lot short plat, dividing land for new homes.") == "dropped number 4", "a doubled number dropped once")
check(D.check("Cook St 6-Plex New 6-Plex apartment building.", "A new sixplex apartment building.", "1915 N Cook St", "Cook St 6-Plex") is None, "the cut name's number doesn't count twice")
check(D.check("A 2-lot plat for 1 new home.", "A two-lot plat for one new single-family house.").startswith("added word"), "single-family not in source")
check(not D.eligible({"autoAdded": True, "description": "A 2-lot short plat, dividing land for 1 new home."}), "the build's own plat sentence is skipped")
check(D.eligible({"autoAdded": True, "description": "A 2-lot short plat, dividing land for 1 new home. Plus a garage."}), "only the exact sentence")

# Round 3: SFR means single-family; ADU stays ADU; repeated building types count once.
check(D.check("New 3 Bedroom SFR with garage.", "A new single-family house with three bedrooms and a garage.") is None, "SFR allows single-family")
check(D.check("New SFR and attached ADU.", "A new single-family house with a detached ADU.").startswith("added word"), "detached not in source")
check(D.check("New SFR and attached ADU.", "A new single-family house with an attached accessory dwelling unit.").startswith("added word"), "ADU spelled out")
check(D.check("New Duplex - Owner Builder 6 Bedroom New Duplex with garage.", "A new owner-built duplex with six bedrooms and a garage.") is None, "duplex said twice is one fact")
check(D.check("Cook St 6-Plex New 6-Plex apartment building.", "A new sixplex apartment building.", "Cook St Sixplex") is None, "6-Plex said twice is one fact")

check(D.numbers("a future 30,000sf building") == D.numbers("a future 30,000-square-foot building") == {"30000"}, "units run into the number")
check(D.check("New 3 Bedroom SFR - One family house detached with garage.", "A new three-bedroom detached single-family house with a garage.") is None, "one-family isn't a count")
check(D.check("New 3 story, 12 unit apartment building. New 3 story, 10 unit apartment building.",
              "Two new three-story apartment buildings, one with 12 homes and one with 10 homes.") is None, "one as a pronoun")

check(D.check("1830 E 5th Fourplex New construction. Fourplex.", "A new fourplex.", "5th Avenue Fourplex") is None, "a street address may go")
check(D.check("720 S Lincoln Place Duplex to Triplex COU Convert basement.", "A change of use converting a duplex into a triplex.", "x", None, "720 S Lincoln Pl") is None, "the address may go")
check(D.check("007 Project A 2 leveled parking garage.", "A two-level parking garage.", "007 Project") is None, "the project name's numbers may go")
check(D.check("OT-FIRE-26 Build a new 4 to 6 unit development.", "A new development with four to six homes.") is None, "codes aren't counts")
check(D.check("One (1) 8-unit building; two (2) 3-unit buildings.", "One eight-unit building and two three-unit buildings.") is None, "legal-style numbers count once")
check(D.check("1830 E 5th Fourplex New fourplex.", "A new fourplex at 1830 E. 5th Ave.") is None, "an address kept is fine")
check(D.check("New 4 unit building.", "A new building with four homes at 1830 E 5th Ave.") == "added number 5, 1830", "an address not in the text is added")

# Phase 1: the build's step.
check(D.finish("A 10,000sf hotel remodel.") == "A 10,000 sq. ft. hotel remodel.", D.finish("A 10,000sf hotel remodel."))
check(D.finish("About 30,000 sq ft. of space.") == "About 30,000 sq. ft. of space.", D.finish("About 30,000 sq ft. of space."))
check(D.finish("A 30,000-square-foot building.") == "A 30,000-square-foot building.", "square-foot left alone")
import houses
check(houses.plat_sentence(2, "short plat", 1) == "A two-lot short plat, dividing land for one new home.", houses.plat_sentence(2, "short plat", 1))
check(houses.plat_sentence(8, "short plat", 8) == "An eight-lot short plat, dividing land for eight new homes.", "an eight")
check(houses.plat_sentence(11, "unit lot subdivision", 11) == "An 11-lot unit lot subdivision, dividing land for 11 new homes.", "an 11")
check(all(D.OURS.match(houses.plat_sentence(n, "short plat", n)) for n in (1, 2, 8, 10, 11, 25)), "the model skips the plat sentence")

tmp2 = tempfile.mkdtemp()
cpath = os.path.join(tmp2, "c.json")
def build_projects():
    return [
        {"id": "a", "name": "1915 N Cook St", "autoAdded": True, "description": "Cook St 6-Plex New 6-Plex apartment building."},
        {"id": "b", "name": "Mine", "autoAdded": True, "description": "My words.", "edited": ["description"]},
        {"id": "c", "name": "2 E Main Ave", "autoAdded": True, "description": "New 2 story 4-Unit Townhome."},
        {"id": "d", "name": "Plat", "autoAdded": True, "description": houses.plat_sentence(2, "short plat", 1)},
        {"id": "e", "name": "3 W Elm St", "autoAdded": True, "description": "New 2 story 4 unit building.", "edited": ["name"]},
    ]
sent = []
def ask2(model, msgs):
    sent.append(msgs[-1]["content"])
    t = msgs[-1]["content"]
    if "6-Plex" in t:
        return "NAME: Cook St 6-Plex\nTEXT: A new sixplex apartment building."
    if "Townhome" in t:
        return "NAME: none\nTEXT: A new two-story building with six homes."   # wrong number: rejected
    return "NAME: Elm Fourplex\nTEXT: A new two-story building with four homes."
ps = build_projects()
ask3 = ask2
n = D.apply(ps, ask3, cache_path=cpath, review_path=None, log=lambda *a: None)
check(n == 2, n)
check(ps[0]["description"] == "A new sixplex apartment building." and ps[0]["descriptionCity"].startswith("Cook St 6-Plex"), ps[0])
check(ps[0]["name"] == "Cook St 6-Plex", "a clear name replaces an address-only name")
check(ps[1]["description"] == "My words." and "descriptionCity" not in ps[1], "your description always wins")
check(ps[2]["description"] == "New 2 story 4-Unit Townhome." and "descriptionCity" not in ps[2], "a rejected rewrite keeps the city text")
check(ps[3]["description"].startswith("A two-lot") and len(sent) == 4 and sent[2].startswith("Your rewrite left out facts"),
      "the plat sentence is never sent; the rejected rewrite gets one second try")
check(ps[4]["name"] == "3 W Elm St" and ps[4]["description"] == "A new two-story building with four homes.", "your name stays even when the model offers one")

# Next build: everything from the cache, nothing sent, even without a key.
sent.clear()
ps = build_projects()
D.apply(ps, None, cache_path=cpath, review_path=None, log=lambda *a: None)
check(not sent and ps[0]["description"] == "A new sixplex apartment building.", "cache only without a key")
# Your later edit wins over an earlier rewrite; clearing it brings the rewrite back.
ps = build_projects(); ps[0]["description"] = "Typed by Anthony."; ps[0]["edited"] = ["description"]
D.apply(ps, ask3, cache_path=cpath, review_path=None, log=lambda *a: None)
check(ps[0]["description"] == "Typed by Anthony." and "descriptionCity" not in ps[0], "edit after the rewrite wins")
# A stale descriptionCity from a previous build is cleared.
ps = build_projects(); ps[1]["descriptionCity"] = "old"
D.apply(ps, None, cache_path=cpath, review_path=None, log=lambda *a: None)
check("descriptionCity" not in ps[1], "stale city text cleared")
# Limits: no more than BUILD_CALLS a build; a Cloudflare refusal stops asking but keeps the cache.
notes = []
ps = [dict(p, id=str(i), description=f"New {i + 10} unit building.") for i, p in enumerate([build_projects()[2]] * 5)]
old = D.BUILD_CALLS; D.BUILD_CALLS = 2
sent.clear()
D.apply(ps, lambda m, msgs: (sent.append(1), "NAME: none\nTEXT: A new building.")[1], cache_path=os.path.join(tmp2, "c2.json"), review_path=None, log=notes.append)
D.BUILD_CALLS = old
check(len(sent) == 2 and "2 sent today" in notes[-1], notes)
def refuse(m, msgs):
    raise D.Stop("Cloudflare 429: out of neurons")
D.apply(build_projects(), refuse, cache_path=os.path.join(tmp2, "c3.json"), review_path=None, log=notes.append)
check("stopped asking: Cloudflare 429" in notes[-1], notes[-1])

# The page: a fold with the city's words, only when the text was rewritten.
import project_facts
html = project_facts.description_html({"id": "city-b1", "description": "A new sixplex.", "descriptionCity": "Cook St 6-Plex <New>"})
check(html.startswith('<p class="pdesc">A new sixplex.</p><button type="button" class="aimark" aria-expanded="false" aria-controls="pdesc-city-city-b1">')
      and "Tidied by AI</button>" in html and html.count("<path") == 3 and '<div class="pdesc__city" id="pdesc-city-city-b1" hidden>' in html
      and "kept every number" in html and "Cook St 6-Plex &lt;New&gt;" in html, html)
check("aimark" not in project_facts.description_html({"description": "Same.", "descriptionCity": "Same."}), "no sparkle when nothing changed")

# The review list for /admin/.
rp = os.path.join(tmp2, "review.json")
D.apply(build_projects(), None, cache_path=cpath, review_path=rp, log=lambda *a: None)
rv = json.load(open(rp))
check([r["id"] for r in rv] == ["e", "a"] and rv[1]["name"] == "Cook St 6-Plex" and rv[1]["city"].startswith("Cook St 6-Plex New")
      and rv[1]["ai"] == "A new sixplex apartment building." and rv[1]["since"], rv)
check(project_facts.description_html({"description": ""}) == "", "nothing without a description")

# Issue 229: numbers that aren't facts about the building may be dropped.
C = D.check
check(C("25th Ave Apartments 8-unit walk-up apartment building.", "An eight-unit walk-up apartment building.", "25th Avenue Apartments") is None, "numbered street in the name")
check(C("29th & Garfield Townhomes Construct 4 new townhomes.", "Four new townhouses.", "29th & Garfield Townhouses") is None, "intersection")
check(C("Excelsior 2303 NW Blvd New 3 story building.", "A new three-story building.") is None, "NW street address")
check(C("Clarke Ave Multi-Family 2.0 3 story building, 6 units.", "A new three-story building with six homes.", "Clarke Ave Multifamily 2.0") is None, "name matched loosely")
check(C("New Duplex - 2018 IRC Review - New 6 Bedroom Duplex. OWNER-BUILDER: CANNOT SELL WITHIN 1 YEAR OF CO ISSUANCE.", "A new six-bedroom duplex.") is None, "years and resale boilerplate")
check(C("Attached SFR on Parcel 36323.3001, subdivided under Z26-105FSP on 2/18/26Created as 3 bedroom.", "An attached single-family house with three bedrooms.") is None, "parcel, code, date")
check(C("New 5 Bedroom Duplex - One Duplex with air conditioning.", "A new five-bedroom duplex with air conditioning.") is None, "One Duplex = a duplex")
check(C("Toliver 4-plex Construct of a new 4-unit building.", "A new fourplex building.") is None, "4-unit = fourplex")
check(C("Basement retail, L2/L3 apartments.", "Retail in the basement and apartments on the second and third levels.") is None, "L2/L3 floors")
check(C("Each unit has x3 bedrooms.", "Each home has three bedrooms.") is None, "x3")
# ...but real facts still have to stay.
check(C("New 2 story duplex.", "A new duplex.") == "dropped number 2", "stories dropped from a duplex")
check(C("New 3 story building, 2000 sq ft.", "A new three-story building.") == "dropped number 2000", "square footage isn't a year")
check(C("New building, 1 bathroom per unit.", "A new building.") == "dropped number 1", "a digit 1 still counts")
check(C("New 4-unit building.", "A new building.") == "dropped number 4", "unit count dropped")

# A rewrite that fails a check gets one second try, told why; every check still applies.
nodo = {"id": "n", "name": "NODO Normandie", "autoAdded": True,
        "description": "New 3 story building with 24 units. New 4 story building with 40 units."}
tries = []
def fixer(model, msgs):
    tries.append(msgs)
    if len(tries) == 1:
        return "NAME: none\nTEXT: Two new buildings with 24 and 40 homes."
    return "NAME: none\nTEXT: Two new buildings: a three-story one with 24 homes and a four-story one with 40."
c2 = {}
r = D.rewrite(nodo, "m", c2, fixer, budget=[5])
check(r["reason"] is None and r["output"].startswith("Two new buildings: a three-story") and r["retried"]
      and r["firstReason"] == "dropped number 3, 4", r)
check(tries[1][-2] == {"role": "assistant", "content": "NAME: none\nTEXT: Two new buildings with 24 and 40 homes."}
      and "3, 4" in tries[1][-1]["content"], "the second try sees its answer and the reason")
D.rewrite(nodo, "m", c2, fixer, budget=[5])
check(len(tries) == 2, "a fixed rewrite comes from the cache")
tries.clear()
c3 = {}
bad = lambda m, msgs: (tries.append(1), "NAME: none\nTEXT: Two new buildings with 24 and 40 homes.")[1]
r = D.rewrite(nodo, "m", c3, bad, budget=[5])
check(r["reason"] == "dropped number 3, 4" and r["retried"] and r["retryReason"] and len(tries) == 2, r)
D.rewrite(nodo, "m", c3, bad, budget=[5])
check(len(tries) == 2, "one second try per rewrite, ever")
tries.clear()
c4 = {}
r = D.rewrite(nodo, "m", c4, bad, budget=[1])
check(len(tries) == 1 and not r.get("retried"), "no second try without budget")
D.rewrite(nodo, "m", c4, bad, budget=[1])
check(len(tries) == 2 and c4[next(iter(c4))]["retried"], "an old rejection gets its second try on a later run")
check(D.rewrite(nodo, "m", {}, bad)["reason"] and len(tries) == 3, "no second try outside a budgeted run")
check("single-family" in D.feedback("added word: 'single-family'"), D.feedback("added word: 'single-family'"))

print(f"test_describe_ai: {ok} checks passed")
