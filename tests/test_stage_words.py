"""Stage words and colors are the same on every page (issue 247, part B).

One list, brand/brand.json, names each stage and the two kinds of Stalled and
gives each its color; pages read it through branding.py and stages.js. This
checks that:
  1. no script or page types a stage name of its own, and old names are gone;
  2. stages.js is what brand.json says (make_brand.py --check covers the file);
  3. on the map, Stats, the chart builder, an area page, a project page, About
     and the how-to-read panel, both kinds of Stalled appear with their own
     name and color, and every stage's name sits beside its own color.
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
from playwright.sync_api import sync_playwright

sys.path.insert(0, REPO)
import branding  # noqa: E402

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1


# ---- 1. no stage words typed outside brand.json ---------------------------------
LABELS = sorted({s["label"] for s in branding.BRAND["stages"]} | {k["label"] for k in branding.STALLED} | {"Under Construction"}, key=len, reverse=True)
OLD = ["Stalled, exploring", "Stalled, applied", "Stalled while exploring", "In permit review"]
QUOTED = re.compile(r"""["'`](%s)["'`]""" % "|".join(re.escape(x) for x in LABELS if " " in x and x != "Under Construction"))
CODE = [f for f in os.listdir(REPO) if f.endswith((".js", ".py"))] + ["charts/index.html", "index.html", "stats.html", "latest.html"]
for f in sorted(CODE):
    if f in ("stages.js", "branding.py", "sw.js") or f.startswith("test"):
        continue
    text = open(os.path.join(REPO, f), encoding="utf-8").read()
    for n, line in enumerate(text.splitlines(), 1):
        code = line.split("//")[0] if f.endswith((".js", ".html")) else line.split("#")[0]
        hit = QUOTED.search(code)
        if hit:
            check(False, f"{f}:{n} types the stage name {hit.group(1)!r}; use Stages.label() or branding.STAGE_LABEL")
        for old in OLD:
            if old in code:
                check(False, f"{f}:{n} still says {old!r}")
    check(True, f)

# ---- 2. stages.js says what brand.json says -------------------------------------
js = open(os.path.join(REPO, "stages.js"), encoding="utf-8").read()
for k in branding.STALLED:
    check(json.dumps(k["label"]) in js and json.dumps(k["css"]) in js, f"stages.js has {k['label']}")
check([k["label"] for k in branding.STALLED] == ["Stalled after exploring", "Stalled after applying"], "Anthony's names for the two kinds (Dec. 6)")

# ---- 3. on the pages -------------------------------------------------------------
site, data = make_site()
# The fixture predates stalling: stall two projects of each kind, then redraw
# the project and area pages from it.
P = data["projects"]
hood = max({p.get("neighborhoodCouncil") for p in P if p.get("neighborhoodCouncil")},
           key=lambda h: sum(1 for p in P if p.get("neighborhoodCouncil") == h))
stall = [p for p in P if p.get("neighborhoodCouncil") == hood and p.get("status") in ("Pre-Application", "Applied") and (p.get("units") or 0) > 1][:4]
check(len(stall) == 4, f"four projects to stall in {hood}")
T = data["totals"]
for i, p in enumerate(stall):
    for bucket in (T["city"], T["hoods"][hood], T["districts"].get(str(p.get("councilDistrict")), {})):
        if p["status"] in bucket and "Stalled" in bucket:   # move it in the header's totals too
            for k in ("projects", "projectHomes", "homes"):
                d = 1 if k == "projects" else p["units"]
                bucket[p["status"]][k] -= d
                bucket["Stalled"][k] += d
    p["stalledFrom"] = "Pre-Application" if i % 2 == 0 else "Applied"
    p["status"] = "Stalled"
json.dump(data, open(os.path.join(site, "projects.json"), "w"))
import pages  # noqa: E402
pages.write_all(P, site, SITE, data.get("totals"), data.get("streetViewKey"), (data.get("builtAt") or "")[:10])
hood_slug = pages.slug(hood)

# Every swatch beside a stage word: [word, the swatch's computed color].
PAIRS = """(sel) => [...document.querySelectorAll(sel)].map((el) => {
  const sw = el.querySelector('i, b[style]');
  const text = [...el.childNodes].filter((n) => n.nodeType === 3 || (n.nodeType === 1 && !n.matches('i, b, small, span.num'))).map((n) => n.textContent).join('').replace(/\\s+/g, ' ').trim();
  return [text, sw ? getComputedStyle(sw).backgroundColor : ''];
})"""
COLOR = "(css) => { const e = document.createElement('i'); e.style.background = css; document.body.append(e); const c = getComputedStyle(e).backgroundColor; e.remove(); return c; }"


def expect(pg):
    """{word: color} for every stage word, in this page's theme."""
    want = {s["label"]: pg.evaluate(COLOR, f"var(--stage-{i})") for i, s in enumerate(branding.BRAND["stages"]) if s["name"] != "Stalled"}
    want.update({k["label"]: pg.evaluate(COLOR, k["css"]) for k in branding.STALLED})
    return want


def agree(pg, where, sel, need_both=True):
    want = expect(pg)
    pairs = pg.evaluate(PAIRS, sel)
    seen = set()
    for text, color in pairs:
        word = next((w for w in sorted(want, key=len, reverse=True) if text == w or text.startswith(w + " ")), None)
        if word:
            seen.add(word)
            check(color == want[word], f"{where}: {word!r} is {color}, not {want[word]}")
    check("Stalled" not in [t for t, _c in pairs], f"{where}: a bare 'Stalled' entry: {pairs}")
    if need_both:
        for k in branding.STALLED:
            check(k["label"] in seen, f"{where}: no {k['label']!r} entry in {pairs}")


with sync_playwright() as pw:
    b = pw.chromium.launch()
    for scheme in ("light", "dark"):
        ctx = b.new_context(viewport={"width": 1440, "height": 900}, color_scheme=scheme)
        pg = ctx.new_page()
        wire(pg, site)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))

        pg.goto(f"{SITE}/")
        pg.wait_for_function("typeof map !== 'undefined' && map && map.loaded() && state.list")
        agree(pg, f"map key ({scheme})", "#spine-key li")
        agree(pg, f"stage chips ({scheme})", '.picker[data-picker="stage"] .chip, .chip[data-key]', need_both=False)
        chips = pg.eval_on_selector_all(".chip[data-key^='stalled']", "els => els.map(e => e.dataset.key)")
        check(chips == [k["key"] for k in branding.STALLED], f"a chip for each kind of Stalled: {chips}")
        pg.locator("#how-to-read").click()
        agree(pg, f"how to read ({scheme})", "#howto-stages li")
        # A stalled project's card says how far it got, in its own color.
        for p in stall[:2]:
            want = branding.stalled_kind(p)["label"]
            got = pg.evaluate("(id) => Stages.of(state.projects.find((p) => p.id === id))", p["id"])
            check(got == want, f"map card for {p['name']}: {got!r}")

        pg.goto(f"{SITE}/stats")
        pg.wait_for_selector("#legend .legend__btn")
        agree(pg, f"Stats key ({scheme})", "#legend .legend__btn")
        check("houses and ADUs built one at a time that the totals at the top include" in pg.inner_text("#chart-flow"),
              "the pipeline flow says it leaves out houses and ADUs (#247 finding 4)")
        flow = pg.eval_on_selector_all(".flow__key li, [class*='flow'] li[data-s]", "els => els.map(e => e.textContent)")
        check(any(k["label"] in " ".join(flow) for k in branding.STALLED), f"Stats flow names the stalled kinds: {flow[:8]}")

        pg.goto(f"{SITE}/charts/?by=stage&split=none")
        pg.wait_for_function("window.ChartBuilder && ChartBuilder.result && ChartBuilder.result()")
        rows = pg.evaluate("ChartBuilder.result().rows.map((r) => [r.key, r.label])")
        for k in branding.STALLED:
            check([k["key"], k["label"]] in [list(r) for r in rows], f"chart builder has {k['label']}: {rows}")
        pg.goto(f"{SITE}/charts/?by=hood&split=stage")
        pg.wait_for_selector("#legend li")
        agree(pg, f"chart builder key ({scheme})", "#legend li", need_both=False)
        pg.goto(f"{SITE}/charts/?f_stage=Stalled")
        pg.wait_for_function("window.ChartBuilder")
        check(sorted(pg.evaluate("ChartBuilder.state().filters.stage")) == sorted(k["key"] for k in branding.STALLED), "an old Stalled filter link keeps both kinds")

        pg.goto(f"{SITE}/n/{hood_slug}/")
        agree(pg, f"area page key ({scheme})", ".spine__key--page li")
        heads = pg.eval_on_selector_all(".ptab__group th", "els => els.map(e => e.textContent)")
        for k in branding.STALLED:
            check(any(h.startswith(k["label"]) for h in heads), f"area table has a {k['label']} group: {heads}")

        for p in stall[:2]:
            pg.goto(f"{SITE}/p/{p['id']}/")
            label = pg.locator(".track__label b").first.inner_text()
            check(label == branding.stalled_kind(p)["label"], f"{p['name']}: track says {label!r}")
            track = pg.evaluate("document.querySelector('.track').style.getPropertyValue('--stage').trim()")
            check(track == branding.stalled_kind(p)["css"], f"{p['name']}: track color {track}")
            # Its dot on the page's small map, in the project's own color (#247 finding 1).
            fills = pg.eval_on_selector_all(".smap__dot", "els => els.map(e => e.style.fill)")
            check(any(branding.stalled_kind(p)["css"].replace(" ", "") in f.replace(" ", "") for f in fills), f"{p['name']}: small map dot colors {set(fills)}")

        pg.goto(f"{SITE}/about.html")
        agree(pg, f"About ({scheme})", "#stage-list dt:not(.deflist__kinds), #stage-list .deflist__kinds span")

        check(not errors, f"script errors ({scheme}): {errors}")
        ctx.close()
    b.close()

print(f"{ok} checks passed")
