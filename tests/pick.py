"""Which test files cover a set of changed files (issue 247, A3). Used by
`tests/run.py --changed`. Works the map out from the code each time, so it
can't go stale:
  - a Python module → the tests that import it, directly or through other modules
  - a page's script or stylesheet → the pages that load it → the tests that open those pages
  - any file a test names outright (functions/edit.js, data/glossary.json …)
Anything it can't place runs every test: missing a test is the failure that
matters, so the unsure answer is always "all of them". The full suite still
runs on every pull request before merge.

  python3 tests/pick.py              explain the choice for this branch's changes
  python3 tests/pick.py app.js       explain it for named files"""
import ast, glob, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ALL = "all"
SMOKE = "test_smoke.py"

# Changes that touch every test.
EVERYTHING = re.compile(r"^(tests/(harness|run|pick)\.py|tests/fixtures/|requirements-|\.github/workflows/tests\.yml|vendor/|brand\.css|theme\.js)")
# Never code: docs, generated data and pages (pull requests carry no data, tools/drop_generated.sh).
IGNORE = re.compile(r"(\.md$|^data/|^p/|^n/|^d/|^by/|^cards/|^wrapped/|^month/|^open-data/|^projects\.(json|csv)$|^sitemap\.xml$|^permit-reports/|^accela-exports/|^sepa-checklists/|^tools/(?!lint\.sh|eslint))")

# Page paths a test opens → the HTML file that is that page. Project, area and
# developer pages are written by pages.py from page.js/page.css.
PAGE_FILES = {"": "index.html", "index.html": "index.html", "stats": "stats.html", "stats.html": "stats.html",
              "about.html": "about.html", "glossary.html": "glossary.html", "privacy.html": "privacy.html",
              "admin": "admin/index.html", "charts": "charts/index.html", "latest.html": "latest.html", "wrapped.html": "wrapped.html",
              "p": "@pages", "n": "@pages", "d": "@pages", "by": "@pages", "projects": "@pages", "month": "@pages", "no-such-page": "404.html"}


def tests():
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(HERE, "test_*.py")))


def read(path):
    try:
        return open(os.path.join(REPO, path), encoding="utf-8").read()
    except OSError:
        return ""


def py_imports(src):
    """Top-level module names a Python file imports."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module.split(".")[0])
    return names


def local_modules():
    return {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(REPO, "*.py"))}


def module_closure(test):
    """Every repo module a test reaches through imports."""
    mods = local_modules()
    seen, todo = set(), list(py_imports(read(f"tests/{test}")) & mods)
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen.add(m)
        todo += list((py_imports(read(f"{m}.py")) & mods) - seen)
    return seen


def assets(html_path):
    """Local scripts and stylesheets a page loads, and the scripts those import."""
    src = read(html_path) if html_path != "@pages" else page_template()
    found = {u.lstrip("/").split("?")[0] for u in re.findall(r'(?:src|href)="(/?[a-zA-Z0-9_./-]+\.(?:js|css))', src)
             if not u.startswith("//")}
    for js in list(found):
        found |= {m.lstrip("./") for m in re.findall(r'import[^"\']*["\'](\.?/?[\w./-]+\.js)["\']', read(js))}
    return found


def page_template():
    """What pages.py writes: its own source names the assets it links."""
    return read("pages.py") + read("project_facts.py")


def opened_pages(test):
    """Page files a test opens: every site address it writes ({SITE}/stats, SITE + "/charts/" …)
    that names a page. None (unsure) if it opens pages but writes no address we can read."""
    src = read(f"tests/{test}")
    out = set()
    for path in re.findall(r'(?:\{SITE\}|SITE \+ ["\']|https://site\.test)(/[^"\'\s)]*)', src):
        first = path.lstrip("/").split("?")[0].split("#")[0].split("/")[0]
        if first in PAGE_FILES:
            out.add(PAGE_FILES[first])
    if "goto(" in src and not out:
        return None
    return out


def pick(changed):
    """(set of test files or ALL, reasons)"""
    every = tests()
    why = []
    chosen = set()
    opened = {t: opened_pages(t) for t in every}
    mods = local_modules()
    page_assets = {p: assets(p) for p in set(PAGE_FILES.values())}
    for f in changed:
        if IGNORE.search(f):
            why.append(f"{f}: not code, no tests")
            continue
        if EVERYTHING.search(f):
            return ALL, why + [f"{f}: shared by every test → all"]
        hits = set()
        base = os.path.basename(f)
        if f.startswith("functions/"):   # Cloudflare functions: run in Node by test_functions, faked elsewhere
            hits |= {t for t in every if "functions" in read(f"tests/{t}")}
        if f.startswith("tests/test_"):
            hits.add(base)
        if f.endswith(".py") and base[:-3] in mods:
            hits |= {t for t in every if base[:-3] in module_closure(t)}
        pages_with = {p for p, a in page_assets.items() if f in a or f in (p,)}
        if f in ("page.js", "page.css") or f.startswith(("pages.py", "project_facts.py")):
            pages_with.add("@pages")
        if pages_with:
            hits |= {t for t in every if opened[t] and opened[t] & pages_with}
            # Tests that open pages by addresses we can't read might open these too.
            unsure = [t for t in every if opened[t] is None]
            hits |= set(unsure)
        hits |= {t for t in every if f in read(f"tests/{t}") or (base != f and f"/{base}" in read(f"tests/{t}"))}
        if not hits:
            return ALL, why + [f"{f}: no test is known to cover it → all, to be safe"]
        why.append(f"{f} → {len(hits)}: {', '.join(sorted(hits))}")
        chosen |= hits
    return chosen | {SMOKE}, why


def changed_files():
    """Files changed on this branch since main, committed or not."""
    def git(*a):
        r = subprocess.run(["git", *a], cwd=REPO, capture_output=True, text=True)
        return r.stdout.split() if r.returncode == 0 else []
    base = (git("merge-base", "HEAD", "origin/main") or git("merge-base", "HEAD", "main") or ["HEAD"])[0]
    files = set(git("diff", "--name-only", base)) | set(git("ls-files", "--others", "--exclude-standard"))
    return sorted(files)


if __name__ == "__main__":
    files = sys.argv[1:] or changed_files()
    chosen, why = pick(files)
    print("\n".join(why) or "no changes")
    print(f"\n→ {'every test' if chosen == ALL else f'{len(chosen)} of {len(tests())} files: ' + ', '.join(sorted(chosen))}")
