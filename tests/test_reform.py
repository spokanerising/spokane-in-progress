"""Homes enabled by zoning reform (issue 295): reform.py tests each project
filed since the 2022 pilot against the July 2022 zoning rules
(data/old-zoning-rules.json); your yes/no wins; Stats, the project page and
the chart builder show the same numbers."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import reform  # noqa: E402
import project_facts as pf  # noqa: E402
from harness import make_site, wire, SITE  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

R = reform.load()
for key, rule in R["rules"].items():
    check(rule["cite"].startswith("SMC") and rule["label"], f"rule {key} has a label and a code citation")

def proj(zone, kind, units, acres=None, stories=None, filed="2024-03-01", **more):
    p = {"id": "x", "zoneBase": zone, "buildingType": kind, "units": units, "acres": acres, "stories": stories,
         "permits": [{"opened": filed}], "status": "Under Construction"}
    p.update(more)
    return p

def run(p):
    reform.assign([p], R)
    return p

# Building types the old zones banned.
check(run(proj("R1", "Duplex", 2))["reformRules"] == ["type"], "a duplex in R1 (old RSF) is enabled")
check(run(proj("R1", "Townhomes", 2))["reformEnabled"] is False, "2 attached houses were allowed in RSF")
check(run(proj("R1", "Townhomes", 3))["reformRules"] == ["type"], "3 attached houses weren't, without a PUD")
check(run(proj("R2", "Duplex", 2))["reformEnabled"] is False, "RTF was two-family: duplexes allowed")
check(run(proj("R2", "Triplex or fourplex", 4))["reformRules"] == ["type"], "a fourplex in R2 (old RTF) is enabled")
check(run(proj("R2", "Townhomes", 8))["reformEnabled"] is False and run(proj("R2", "Townhomes", 9))["reformRules"] == ["type"],
      "RTF allowed 8 attached houses, not 9")
check(run(proj("RMF", "Apartments", 20))["reformEnabled"] is False, "apartments were allowed in RMF")

# Density: 4,350 sq ft a home in RSF, fractions down, at least one home a lot.
check(run(proj("R1", "Short plat", 2, acres=0.2))["reformEnabled"] is False, "2 homes on 0.2 acre in RSF: within 10 an acre")
check(run(proj("R1", "Short plat", 3, acres=0.2))["reformRules"] == ["density"], "3 homes on 0.2 acre: over the cap")
check(run(proj("R1", "House + ADU", 2, acres=0.1))["reformEnabled"] is False, "ADUs never counted toward density")
check(run(proj("RMF", "Apartments", 31, acres=1.0))["reformRules"] == ["density"], "31 homes an acre in RMF: over 30")
check(run(proj("RHD", "Apartments", 300, acres=1.0, stories=8))["reformEnabled"] is False, "RHD had no density cap, its own heights")

# Height: 35 ft, so 4 stories, in RSF, RTF and RMF.
check(run(proj("RMF", "Apartments", 40, stories=4))["reformRules"] == ["height"], "4 stories in RMF broke the 35-ft limit")
check(run(proj("RMF", "Apartments", 40, stories=3))["reformEnabled"] is False, "3 stories fit")
check(run(proj("R1", "Apartments", 30, acres=0.5, stories=4))["reformRules"] == ["type", "height", "density"],
      "rules come in the file's order")

# Not tested: other zones, filed before the pilot, no filing date.
check(run(proj("CC1", "Apartments", 90))["reformEnabled"] is False, "commercial zones: nothing to break (parking not tested)")
check("reformEnabled" not in run(proj("R1", "Duplex", 2, filed="2022-07-31")), "filed before Aug. 1, 2022: not tested")
check("reformEnabled" not in run(proj("R1", "Duplex", 2, filed=None)), "no filing date: not tested")

# Your call wins, either way, even for a project the tests skip.
check(run(proj("R1", "Duplex", 2, reformSet="no"))["reformEnabled"] is False, "a hand 'no' wins over the tests")
p = run(proj("CC1", "Apartments", 90, filed="2021-05-01", reformSet="yes"))
check(p["reformEnabled"] is True and p["reformRules"] == [], "a hand 'yes' wins, with no rules listed")
check("could not have been built by right" in pf.reform_line(p), "a hand 'yes' explains itself on the page")

# The project page row and tag.
p = run(proj("R1", "Townhomes", 4, acres=0.23, homesPerAcre=17.4))
line = pf.reform_line(p)
check("RSF (single-family)" in line and "two attached houses" in line and "10 homes an acre (this one has 17)" in line,
      f"the row says which rules, in words: {line}")
check("17C.110.310" in line and "Table 17C.110-3" in line and "as of July 2022" in line, "the row cites the code")
check(any(label == "Zoning reform" for label, _ in pf.site_rows(p)), "The site lists it")
check("Enabled by zoning reform" in pf.designation_tags(p), "and tags it")
q = run(proj("R1", "Townhomes", 2))
check(not any(label == "Zoning reform" for label, _ in pf.site_rows(q)) and "zoning reform" not in pf.designation_tags(q),
      "nothing shown when the old rules allowed it")

# Stats: the same numbers as reform.summary on the served data.
site, data = make_site(with_facts=True)
P = data["projects"]
want = reform.summary(P)
check(want["enabled"] > 0, "the fixture has homes enabled by reform")
with sync_playwright() as pw:
    b = pw.chromium.launch()
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900})
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        wire(pg, site)
        pg.goto(f"{SITE}/stats.html")
        pg.wait_for_selector("#chart-reform .mix__row")
        title = pg.inner_text("#chart-reform .chart__title")
        check(f"{want['enabled']:,} of the {want['homes']:,} homes" in title, f"Stats headline matches reform.py ({want}): {title}")
        check("could not have been built" in title, "the headline says plainly they weren't possible before")
        rows = pg.evaluate("[...document.querySelectorAll('#chart-reform .mix__n')].map(e => +e.textContent.replace(/,/g, ''))")
        check(sum(rows) == want["homes"], f"the year rows add up to the headline: {rows}")
        rules = pg.evaluate("[...document.querySelectorAll('#chart-reformrules .mix__n')].map(e => +e.textContent.replace(/,/g, ''))")
        check(0 < sum(rules) <= want["enabled"], f"the old-rules chart counts enabled homes: {rules}")
        check(want["complete"] == 0 or f"{want['complete']:,} of the {want['enabled']:,} are finished" in pg.inner_text("#chart-reform .source"),
              "the note says how many are finished")
        # The Stalled switch doesn't change it: only permitted stages count.
        if width == 1280:
            pg.evaluate("document.querySelector('#stalled-toggle, [data-stalled], .stalled-switch input')?.click()")
            pg.wait_for_timeout(300)
            check(f"{want['enabled']:,} of the {want['homes']:,} homes" in pg.inner_text("#chart-reform .chart__title"), "same after the Stalled switch")
        check(not errors, f"no page errors: {errors}")
        pg.close()

    # The chart builder can break homes down by it.
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    wire(pg, site)
    pg.goto(f"{SITE}/charts/?by=reform")
    pg.wait_for_timeout(1500)
    body = pg.inner_text("body")
    check("Enabled by zoning reform" in body and "Allowed under the old rules" in body, "chart builder has the Zoning reform breakdown")
    b.close()

print(f"test_reform: {ok} checks passed")
