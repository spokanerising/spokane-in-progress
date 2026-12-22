"""news_check.py (issue 442): what a story claims about a project, and when that's a conflict."""
import os, sys, json, tempfile
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import edits, news, news_check as nc

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

# Home counts
for text, want in (("A 43-unit apartment building is planned.", [43]), ("It has 1,200 homes.", [1200]),
                   ("Plans call for 12 new townhomes.", [12]), ("The fourplex has four units.", [4]),
                   ("The $32 million project has 156 affordable apartments.", [156]),
                   ("Eight units per building.", []), ("The first phase has 60 units.", []),
                   ("The city issued permits for 900 units.", []), ("A $43 home.", []), ("About 43% of units.", []),
                   ("The 2026 homes tour.", []), ("One unit is vacant.", [])):
    check(nc.unit_counts(text) == want, f"{text} -> {nc.unit_counts(text)}")
# Stages: only what has happened
for text, want in (("The building is now open.", "Complete"), ("Residents moved in last week.", "Complete"),
                   ("The building will open in May.", ""), ("It is expected to be under construction by fall.", ""),
                   ("Crews broke ground in June.", "Under Construction"), ("Work has started on the site.", "Under Construction"),
                   ("Construction hasn't started.", ""), ("The project was completed in 2025.", "Complete")):
    check(nc.stage(text) == want, f"{text} -> {nc.stage(text)}")

P = [{"id": "a", "name": "The Threshold", "address": "1727 E Hartson Ave", "units": 43, "status": "Applied"},
     {"id": "b", "name": "Dalke Commons", "address": "20 E Dalke Ave", "units": 12, "status": "Under Construction"}]
PKS = news.project_keys(P)
NAMES = {"the threshold", "dalke commons"}
TODAY = date(2026, 12, 21)

def run(text, when="2026-11-01", kept=(), projects=P):
    index = {"u": {"claims": nc.claims(text, news.facts, NAMES)}}
    m = [{"project": p["id"], "url": "u", "link": "u", "headline": "h", "outlet": "o", "date": when} for p in projects]
    return [(r["project"], r["field"], r["says"], r["ours"]) for r in nc.conflicts(m, index, projects, PKS, kept, TODAY)]

ROUNDUP = "A 54-unit building is planned at 1727 E. Hartson Ave.\nThe developer is local.\nDalke Commons is now open at 20 E. Dalke Ave. It has 12 units."
check(run(ROUNDUP) == [("a", "units", 54, 43), ("b", "status", "Complete", "Under Construction")], f"each claim goes to its own project {run(ROUNDUP)}")
check(run(ROUNDUP, "2025-11-01") == [], "a story over a year old isn't a conflict")
check(run(ROUNDUP, kept={("a", "units", "54"), ("b", "status", "complete")}) == [], "what you kept stays settled")
check(run("1727 E. Hartson Ave. will hold 43 units.") == [], "the same count is no conflict")
check(run("1727 E. Hartson Ave. has 20 units and 30 townhomes.") == [], "several counts, none ours: can't tell")
check(run("Crews broke ground at 20 E. Dalke Ave.") == [], "a stage we already have")
check(run("Homes at 1727 E. Hartson Ave. and 20 E. Dalke Ave. total 90 units.") == [], "two addresses in one paragraph")
check(run("The site is 1727 E. Hartson Ave.\nIt has 50 units.\nElsewhere, 80 units are planned.") == [("a", "units", 50, 43)], "the next paragraph counts, the one after doesn't")
check(run("The developer has built an 89-unit building at 1727 E. Hartson Ave.\nNext, it plans a 145-unit building downtown.") == [], "the next paragraph moved on")
check(run("South of The Threshold, at 4911 S. Freya, a 29-unit complex is planned.") == [], "another address outweighs a name")

# Keep on /admin/ is an edit that isn't for a project
with tempfile.TemporaryDirectory() as d:
    json.dump({"project": "news-keep-a--status--under-construction", "at": "2026-12-21T00:00:00Z", "set": {"hidden": True}},
              open(os.path.join(d, "20261221T000000Z-x.json"), "w"))
    check(edits.kept_over_news(d) == {("a", "status", "under-construction")}, f"kept {edits.kept_over_news(d)}")
# A site that refuses us can't use up every night's re-reads: the stories never
# tried go first the next night.
class Refusing(news.Web):
    def get(self, url, *a, **k):
        return (403, "") if "shut" in url else (200, "<p>Forty homes.</p>")

idx = {f"https://shut.test/{n}": {"read": "ok", "image": "", "outlet": "Shut", "date": f"2026-12-{n + 1:02d}"} for n in range(news.IMAGE_OPENS)}
idx["https://open.test/1"] = {"read": "ok", "image": "", "outlet": "Open", "date": "2026-11-01"}
real, news.TODAY = news.TODAY, date(2026, 12, 22)
for night in (22, 23):
    check("claims" not in idx["https://open.test/1"], "the older story waits its turn")
    news.TODAY = date(2026, 12, night)
    news.image_pass(Refusing(), idx, [{"url": u} for u in idx], {"outlets": []}, {"names": set()}, [])
check("claims" in idx["https://open.test/1"], "refused stories step aside the next night")
check(not any("claims" in r for u, r in idx.items() if "shut" in u), "a refused story is still tried again")
news.TODAY = real

print(f"news_check: {ok} checks passed")
