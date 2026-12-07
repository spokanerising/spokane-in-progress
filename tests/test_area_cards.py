"""Share cards for neighborhood, district, developer and architect pages,
and Stats (issue #89, phase 3).

pages.py lists what every area card and the Stats card draw in
data/area-cards.json; a page uses its card only once it's drawn; the file
name changes when anything drawn changes, and not otherwise; cards.py
counts and draws the missing ones at 1200 x 630, removes replaced ones, and
the pages and Stats' share tags then point at them. Without a card, pages
fall back to the site card."""
import glob, json, os, re, shutil, sys
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
import cards, pages, prerender
from harness import make_site, SITE

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

def og_image(path):
    return re.search(r'<meta property="og:image" content="([^"]+)">', open(path, encoding="utf-8").read()).group(1)

site, data = make_site(with_facts=False)
specs = json.load(open(os.path.join(site, cards.AREA_CARDS), encoding="utf-8"))
check(cards.STATS_DIR in specs, "the Stats card is listed")
for kind in ("n/", "d/", "by/"):
    check(any(k.startswith(kind) for k in specs), f"{kind} cards are listed")
for folder in specs:
    if folder not in (cards.STATS_DIR, cards.LATEST_KEY):
        check(os.path.exists(os.path.join(site, folder, "index.html")), f"{folder}: a card for a page that exists")

hood = next(k for k in specs if k.startswith("n/"))
spec = specs[hood]
check(spec["outline"] and spec["dots"] and spec["homes"] >= 0 and spec["projects"] > 0, f"{hood}: outline, dots, numbers")
check(og_image(os.path.join(site, hood, "index.html")) == f"{SITE}/og-card.png", "no card yet: the site card")
st = specs[cards.STATS_DIR]
city = data["totals"]["city"]
check(st["pipeline"] == sum(city[s]["homes"] for s in prerender.PIPELINE) and len(st["dots"]) == sum(1 for p in data["projects"] if pages.placed(p)),
      "Stats card: the pipeline and every dot")

# Names follow what's drawn, nothing else.
name = cards.area_card_name(spec)
check(name == cards.area_card_name(json.loads(json.dumps(spec))) and re.match(r"^card-[0-9a-f]{8}\.jpg$", name), "stable name")
check(cards.area_card_name({**spec, "homes": spec["homes"] + 1}) != name, "a changed number, a new name")
check(cards.stats_card_name(st).startswith("stats-"), "the Stats card's name")
check(hood.split("/")[1].replace("-", " ").lower()[:4] in cards.area_card_alt(spec).lower() and "dot" in cards.area_card_alt(spec), "alt text")

# The drawer: counts the missing ones, draws them, removes old ones.
todo, _ = cards.needed(site)
area, keep = cards.area_targets(site)
check(len(area) == len(specs) and todo >= len(area), "every area card is missing at first")
open(os.path.join(site, hood, "card-00000000.jpg"), "wb").write(b"old")
os.makedirs(os.path.join(site, cards.STATS_DIR), exist_ok=True)
open(os.path.join(site, cards.STATS_DIR, "stats-00000000.jpg"), "wb").write(b"old")
cards.render(data["projects"], data["stages"], json.load(open(os.path.join(site, "boundaries.geojson"))), [],
             [(s, p) for s, p in area if p.endswith(keep[hood]) or p.endswith(keep[cards.STATS_DIR])])
# The rest as stand-ins, then the same clean-up and rewrite cards.run() does.
for s, p in area:
    if not os.path.exists(p):
        open(p, "wb").write(open(os.path.join(site, hood, keep[hood]), "rb").read())
from PIL import Image
im = Image.open(os.path.join(site, hood, keep[hood]))
check(im.size == (1200, 630) and im.format == "JPEG", f"a 1200 x 630 JPEG: {im.size} {im.format}")
check(im.convert("L").getextrema()[0] < 60, "something dark is drawn on it")
for folder, k in keep.items():
    pattern = "stats-*.jpg" if folder == cards.STATS_DIR else "card-*"
    for old in glob.glob(os.path.join(site, folder, pattern)):
        if os.path.basename(old) != k:
            os.remove(old)
pages.write_all(data["projects"], site, SITE, data.get("totals"))
prerender.write(site, data)
check(not os.path.exists(os.path.join(site, hood, "card-00000000.jpg")), "the old card is gone")
check(og_image(os.path.join(site, hood, "index.html")) == f"{SITE}/{hood}/{keep[hood]}", "the page points at its card")
page = open(os.path.join(site, hood, "index.html"), encoding="utf-8").read()
check('content="image/jpeg"' in page and cards.area_card_alt(spec).split(",")[0] in page, "card type and alt")
check(cards.area_targets(site)[0] == [], "no area card left to draw")
blocks = json.load(open(os.path.join(site, prerender.OUT)))["blocks"]
stats_url = f"{prerender.ORIGIN}/{cards.STATS_DIR}/{keep[cards.STATS_DIR]}"
check(f'content="{stats_url}"' in blocks["stats-card"] and blocks["stats-card"].count(stats_url) == 2, "Stats' share tags use its card")

# The Latest page's card (issue 242): drawn into cards/ as latest-<hash>.jpg
# from data/latest.json, and Latest's share tags use it once it exists.
feed = json.load(open(os.path.join(REPO, "tests", "fixtures", "latest.json")))
os.makedirs(os.path.join(site, "data"), exist_ok=True)
json.dump(feed, open(os.path.join(site, "data", "latest.json"), "w"))
pages.write_all(data["projects"], site, SITE, data.get("totals"))
lspec = json.load(open(os.path.join(site, cards.AREA_CARDS)))[cards.LATEST_KEY]
check(lspec == cards.latest_spec(feed, data["projects"]) and lspec["permitted"] == feed["tally"]["permitted"], "the Latest card's numbers are the page's")
area, keep = cards.area_targets(site)
lpath = os.path.join(site, cards.STATS_DIR, keep[cards.LATEST_KEY])
check(keep[cards.LATEST_KEY].startswith("latest-"), "the Latest card is listed, in cards/")
cards.render(data["projects"], data["stages"], json.load(open(os.path.join(site, "boundaries.geojson"))), [], [(lspec, lpath)])
check(Image.open(lpath).size == (1200, 630), "drawn")
prerender.write(site, data)
blocks = json.load(open(os.path.join(site, prerender.OUT)))["blocks"]
check(f"{prerender.ORIGIN}/{cards.STATS_DIR}/{keep[cards.LATEST_KEY]}" in blocks["latest-card"], "Latest's share tags use its card")
check(os.path.exists(os.path.join(site, cards.STATS_DIR, keep[cards.STATS_DIR])), "the Stats card is still there")

# cards.run() wiring: it rewrites the pages and Stats' tags after drawing.
src = open(os.path.join(REPO, "cards.py"), encoding="utf-8").read()
run = src[src.index("def run("):src.index("def main(")]
check("area_targets(root, redraw_all)" in run and "prerender.write(root, data)" in run, "run() draws area cards and refreshes Stats' tags")
hdr = open(os.path.join(REPO, "_headers"), encoding="utf-8").read()
for rule in ("/n/*.jpg", "/d/*.jpg", "/by/*.jpg", "/cards/*"):
    check(f"{rule}\n  Cache-Control: public, max-age=31536000, immutable" in hdr, f"{rule} cached for a year")
shutil.rmtree(site)
print(f"{ok} checks passed")
