"""IndexNow (issue #89, phase 4): the key file is live at the site root, page
files map to their addresses, only changed pages are sent (deleted ones too,
not a page whose only change is its "Last checked" date),
nothing is sent on a quiet day, and the refresh runs it after saving."""
import os, re, subprocess, sys, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
import indexnow as ix

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

# The key file: at the root, holding just the key, in IndexNow's allowed form.
key_file = os.path.join(REPO, f"{ix.KEY}.txt")
check(os.path.isfile(key_file) and open(key_file).read().strip() == ix.KEY, "key file at the site root holds the key")
check(8 <= len(ix.KEY) <= 128 and ix.KEY.isalnum(), "key is 8-128 letters and digits")

# Files to addresses.
O = ix.ORIGIN
for path, url in [("p/B2607178BLDC/index.html", f"{O}/p/B2607178BLDC/"), ("n/logan/index.html", f"{O}/n/logan/"),
                  ("d/2/index.html", f"{O}/d/2/"), ("by/trek-architecture/index.html", f"{O}/by/trek-architecture/"),
                  ("projects/index.html", f"{O}/projects/"), ("index.html", f"{O}/"), ("about.html", f"{O}/about"),
                  ("stats.html", f"{O}/stats"), ("glossary.html", f"{O}/glossary"), ("privacy.html", f"{O}/privacy")]:
    check(ix.url_for(path) == url, f"{path} -> {url}: {ix.url_for(path)}")
for path in ["p/B2607178BLDC/full.html", "p/x/card-1234abcd.jpg", "projects.json", "projects.csv", "sitemap.xml",
             "404.html", "styleguide.html", "admin/index.html", "data/projects/x.json", "p/a/b/index.html"]:
    check(ix.url_for(path) is None, f"{path} isn't a page")

# Changed pages between two commits, in a scratch repo.
work = tempfile.mkdtemp()
def sh(*a):
    return subprocess.run(a, cwd=work, check=True, capture_output=True, text=True).stdout.strip()
def put(path, text):
    os.makedirs(os.path.dirname(os.path.join(work, path)) or work, exist_ok=True)
    open(os.path.join(work, path), "w").write(text)
sh("git", "init", "-q"); sh("git", "config", "user.email", "t@t"); sh("git", "config", "user.name", "t")
for p in ["p/a/index.html", "p/b/index.html", "p/gone/index.html", "n/logan/index.html"]:
    put(p, "old")
put("p/b/index.html", "<p>Facts. Last checked against city records Dec. 3, 2026.</p>")
put("p/a/full.html", "old"); put("projects.json", "{}")
sh("git", "add", "-A"); sh("git", "commit", "-qm", "one"); one = sh("git", "rev-parse", "HEAD")
put("p/a/index.html", "new"); put("p/a/full.html", "new");
put("p/b/index.html", "<p>Facts. Last checked against city records Dec. 4, 2026.</p>")  # only the date: not sent
put("p/new/index.html", "new"); put("projects.json", "{1}")
os.remove(os.path.join(work, "p/gone/index.html"))
sh("git", "add", "-A"); sh("git", "commit", "-qm", "two"); two = sh("git", "rev-parse", "HEAD")
here = os.getcwd(); os.chdir(work)
try:
    got = {u: kept for _, u, kept in ix.changed(one, two)}
    check(got == {f"{O}/p/a/": True, f"{O}/p/new/": True, f"{O}/p/gone/": False}, f"changed pages: {got}")
    check(ix.changed(two, two) == [], "nothing changed, nothing listed")
    out = subprocess.run([sys.executable, os.path.join(REPO, "indexnow.py"), one, two, "--dry-run"],
                         capture_output=True, text=True, check=True).stdout
    check("3 changed page(s)" in out and f"{O}/p/a/" in out, f"dry run lists the pages: {out}")
    out = subprocess.run([sys.executable, os.path.join(REPO, "indexnow.py"), two, two],
                         capture_output=True, text=True, check=True).stdout
    check("Nothing to send" in out, "a quiet day sends nothing")
finally:
    os.chdir(here); shutil.rmtree(work)

# The refresh pings after saving, can't fail because of it, and saves the
# outputs the pages link to.
wf = open(os.path.join(REPO, ".github/workflows/build.yml"), encoding="utf-8").read()
step = wf[wf.index("- name: Ping search engines"):]
check(wf.index("bash tools/save_refresh.sh") < wf.index("indexnow.py"), "ping comes after saving")
check("continue-on-error: true" in step[:400] and "indexnow.py HEAD~1 HEAD" in step, "ping can't fail the refresh")
save = open(os.path.join(REPO, "tools/save_refresh.sh"), encoding="utf-8").read()
outputs = save[save.index("OUTPUTS=("):].split(")", 1)[0].split()
for f in ["projects.csv", "projects", "cards", "_redirects", "p", "n", "d", "by", "sitemap.xml"]:
    check(f in outputs, f"the refresh saves {f}")
# Every folder the PR check says the refresh owns must actually be saved, or
# its pages never reach the site (issue 282: /wrapped/<neighborhood>/ 404ed).
gen = open(os.path.join(REPO, "tools/check_generated.sh"), encoding="utf-8").read()
owned = re.search(r"\|\(([a-z|-]+)\)/", gen).group(1).split("|")
check("wrapped" in owned, "the PR check owns wrapped/")
for f in owned:
    check(f in outputs, f"the refresh saves {f}/ (owned in check_generated.sh)")

print(f"{ok} checks passed")
