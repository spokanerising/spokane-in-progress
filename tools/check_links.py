"""Monthly check of the site's outside links (issue #79). Run by
.github/workflows/links.yml; opens or updates one "Broken outside links"
issue, assigned to Anthony, and closes it once they all work.

What's checked: every link typed by hand (a project's sources, design PDF,
photo, MFTE contract; the links on About, the Glossary and the other pages),
and one sample of each kind the build writes for every project (the city's
permit page, the county's parcel page, Google Maps), since those follow one
pattern and checking hundreds would hammer the city's servers.

Only a definite "not there" counts as broken: HTTP 404 or 410, or a site
that no longer exists. Sites that refuse robots (403, 429) or are briefly
down (5xx, timeouts) are listed separately as "couldn't check".

    python3 tools/check_links.py            check, print, update the issue
    python3 tools/check_links.py --dry-run  check and print only
"""
import glob, json, os, re, socket, subprocess, sys, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = ("projects.spokanerising.com",)
SAMPLED = ("aca.spokanepermits.org", "cp.spokanecounty.org", "www.google.com")   # one of each is enough
UA = "Mozilla/5.0 (compatible; spokane-in-progress link check; +https://projects.spokanerising.com)"
LABEL, TITLE = "links-alert", "Broken outside links"


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href") if tag == "a" else None
        if href and href.startswith("http"):
            self.found.append(href)


def host(url):
    return re.sub(r"^https?://([^/:]+).*", r"\1", url)


def gather():
    """{url: where it appears}"""
    where = {}
    def add(url, place):
        url = url.split("#")[0]
        if host(url) in SITE or not url.startswith("http"):
            return
        where.setdefault(url, place)
    for path in sorted(glob.glob(os.path.join(ROOT, "*.html"))):
        parser = Links(); parser.feed(open(path, encoding="utf-8").read())
        for url in parser.found:
            add(url, os.path.basename(path))
    data = json.load(open(os.path.join(ROOT, "projects.json"), encoding="utf-8"))
    for p in data["projects"]:
        label = f'{p.get("name") or p["id"]} ({p["id"]})'
        for key in ("docUrl", "imageUrl", "permitUrl"):
            if isinstance(p.get(key), str):
                add(p[key], label)
        for url in p.get("sourceUrls") or []:
            add(url, label)
        if isinstance(p.get("mfteContract"), dict) and p["mfteContract"].get("url"):
            add(p["mfteContract"]["url"], label)
        for e in p.get("incentives") or []:
            if isinstance(e, dict) and e.get("url"):
                add(e["url"], label)
        for permit in p.get("permits") or []:
            if permit.get("url"):
                add(permit["url"], label)
    glossary = json.load(open(os.path.join(ROOT, "glossary.json"), encoding="utf-8"))
    for url in re.findall(r'https?://[^\s"<>)]+', json.dumps(glossary)):
        add(url, "the glossary")
    # The patterned ones: keep one per site.
    kept, sampled = {}, set()
    for url, place in where.items():
        h = host(url)
        if h in SAMPLED:
            if h in sampled:
                continue
            sampled.add(h)
        kept[url] = place
    return kept


def check(url):
    """'ok', 'broken: …' or 'unsure: …'"""
    for method in ("HEAD", "GET"):
        request = urllib.request.Request(url, method=method, headers={"User-Agent": UA, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                return "ok" if response.status < 400 else f"unsure: HTTP {response.status}"
        except urllib.error.HTTPError as error:
            if error.code in (404, 410):
                if method == "HEAD":
                    continue                    # some servers only answer GET properly
                return f"broken: HTTP {error.code}"
            if error.code in (405, 501) and method == "HEAD":
                continue
            return f"unsure: HTTP {error.code}"
        except urllib.error.URLError as error:
            reason = error.reason
            if isinstance(reason, socket.gaierror):
                return "broken: the site no longer exists"
            if method == "HEAD":
                continue
            return f"unsure: {str(reason)[:80]}"
        except Exception as error:  # noqa: BLE001 - timeouts and the like
            if method == "HEAD":
                continue
            return f"unsure: {type(error).__name__}"
    return "unsure: no answer"


def gh(*args, data=None):
    out = subprocess.run(["gh", "api", *args] + (["--input", "-"] if data is not None else []),
                         input=json.dumps(data) if data is not None else None, capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(out.stderr.strip() or out.stdout.strip())
    return json.loads(out.stdout) if out.stdout.strip() else None


def report(broken, unsure, total):
    repo = os.environ.get("GITHUB_REPOSITORY", "spokanerising/spokane-in-progress")
    open_issues = gh(f"repos/{repo}/issues?labels={LABEL}&state=open&per_page=5") or []
    if not broken:
        for issue in open_issues:
            gh("-X", "POST", f"repos/{repo}/issues/{issue['number']}/comments",
               data={"body": f"All {total} outside links checked work now. Closing."})
            gh("-X", "PATCH", f"repos/{repo}/issues/{issue['number']}", data={"state": "closed"})
        return
    lines = [f"- {url}: {result.split(': ', 1)[1]}. On: {place}" for url, place, result in broken]
    body = (f"The monthly link check found **{len(broken)} broken outside link(s)** (of {total} checked). "
            "Fix them in the editor (a project's links), or ask Claude (links on About and the Glossary).\n\n"
            + "\n".join(lines))
    if unsure:
        body += (f"\n\n<details><summary>{len(unsure)} couldn't be checked (the site refused robots or was "
                 "slow). Usually fine.</summary>\n\n" + "\n".join(f"- {u}: {r.split(': ', 1)[1]}" for u, _, r in unsure)
                 + "\n</details>")
    body += "\n\nThis issue closes itself once a monthly check finds none broken."
    if open_issues:
        gh("-X", "PATCH", f"repos/{repo}/issues/{open_issues[0]['number']}", data={"body": body})
        return
    try:
        gh("-X", "POST", f"repos/{repo}/labels", data={"name": LABEL, "color": "fbca04",
           "description": "Outside links that stopped working (opened and closed automatically)"})
    except RuntimeError:
        pass
    gh("-X", "POST", f"repos/{repo}/issues", data={"title": TITLE, "body": body, "labels": [LABEL],
                                                   "assignees": [os.environ.get("ALERT_ASSIGNEE", repo.split("/")[0])]})


def main(dry):
    links = gather()
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(check, links))
    rows = [(url, place, result) for (url, place), result in zip(links.items(), results)]
    broken = [r for r in rows if r[2].startswith("broken")]
    unsure = [r for r in rows if r[2].startswith("unsure")]
    print(f"{len(rows)} outside links: {len(rows) - len(broken) - len(unsure)} work, {len(broken)} broken, {len(unsure)} couldn't check.")
    for url, place, result in broken + unsure:
        print(f"  {result}: {url} ({place})")
    if not dry:
        report(broken, unsure, len(rows))


if __name__ == "__main__":
    main("--dry-run" in sys.argv[1:])
