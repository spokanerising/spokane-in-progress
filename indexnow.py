"""Tell search engines which pages a data refresh changed (issue #89, phase 4).

IndexNow is one ping shared by Bing, Yandex, Seznam, Naver and others. Bing's
index also feeds ChatGPT search and Copilot. Instead of waiting days for a
crawler to come back, the pages a refresh rewrote get looked at again soon.

A page counts as changed only when its facts changed: the build leaves a file
alone unless its text changed (pages.write_if_changed), and a project page
whose only change is its daily "Last checked against city records" date
doesn't count (pages.content_key). A quiet day pings nothing.

The key is public by design: the file <KEY>.txt at the site root proves the
pings come from whoever runs the site. It isn't a secret.

    python3 indexnow.py FROM TO            # pages changed between two commits
    python3 indexnow.py FROM TO --dry-run  # list them, send nothing

"Refresh project data" (.github/workflows/build.yml) runs it after saving,
once Cloudflare has published the new pages. It never fails the refresh.

Standard library only.
"""

import difflib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

from pages import content_key

ORIGIN = os.environ.get("SITE_ORIGIN", "https://projects.spokanerising.com").rstrip("/")
KEY = "39c467c18d514422ac410139a4312b68"
ENDPOINT = "https://api.indexnow.org/indexnow"
AGENT = "SpokaneInProgress-IndexNow/1.0 (+https://projects.spokanerising.com/about)"

# Pages with their own address: a project, neighborhood, district, developer
# or architect, and the full list. full.html is the panel's fragment, not a page.
FOLDER_PAGE = re.compile(r"^(p|n|d|by)/[^/]+/index\.html$|^projects/index\.html$")
TOP_PAGES = {"index.html": "/", "stats.html": "/stats", "charts/index.html": "/charts/", "about.html": "/about",
             "glossary.html": "/glossary", "privacy.html": "/privacy",
             "use-the-data.html": "/use-the-data", "corrections.html": "/corrections"}


def url_for(path):
    """The page address for a file in the repo, or None if it isn't a page."""
    if path in TOP_PAGES:
        return ORIGIN + TOP_PAGES[path]
    if FOLDER_PAGE.match(path):
        return f"{ORIGIN}/{path[:-len('index.html')]}"
    return None


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def changed(before, after):
    """[(path, url, kept)] for pages that differ between two commits. kept is
    False for a page that was deleted. Engines are told about those too, so
    they drop them."""
    out = []
    for line in git("diff", "--name-status", "--no-renames", before, after).splitlines():
        status, path = line.split("\t", 1)
        url = url_for(path)
        if not url:
            continue
        if status == "M" and content_key(git("show", f"{before}:{path}")) == content_key(git("show", f"{after}:{path}")):
            continue  # only the "Last checked" date moved
        out.append((path, url, status != "D"))
    return out


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return res.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def published(path, url, before, after):
    """True once the live page looks more like the new version than the old.
    Not an exact match, since Cloudflare adds its analytics script."""
    live = fetch(url)
    if live is None:
        return False
    new = git("show", f"{after}:{path}")
    try:
        old = git("show", f"{before}:{path}")
    except subprocess.CalledProcessError:
        return True  # a new page that answers is the new page
    def like(a):
        return difflib.SequenceMatcher(None, live, a, autojunk=False).quick_ratio()
    return live == new or (live != old and like(new) >= like(old))


def wait_for_deploy(pages, before, after, minutes=15, every=30):
    """Wait until Cloudflare serves the new pages (a deploy takes a minute or
    two), checking up to three of them. Gives up quietly after `minutes`."""
    sample = [(p, u) for p, u, kept in pages if kept][:3]
    deadline = time.time() + minutes * 60
    while sample and time.time() < deadline:
        sample = [(p, u) for p, u in sample if not published(p, u, before, after)]
        if sample:
            time.sleep(every)
    if sample:
        print(f"Cloudflare hadn't published {len(sample)} page(s) after {minutes} minutes. Sending anyway.")


def send(urls):
    body = json.dumps({"host": ORIGIN.split("//", 1)[1], "key": KEY,
                       "keyLocation": f"{ORIGIN}/{KEY}.txt", "urlList": urls}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return res.status
    except urllib.error.HTTPError as err:
        return err.code


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 2:
        sys.exit(__doc__)
    before, after = args
    pages = changed(before, after)
    urls = [u for _, u, _ in pages][:10000]  # IndexNow's limit per ping
    if not urls:
        print("No pages changed. Nothing to send.")
        return 0
    print(f"{len(urls)} changed page(s):", *urls[:20], "..." if len(urls) > 20 else "", sep="\n  ")
    if "--dry-run" in argv:
        return 0
    wait_for_deploy(pages, before, after)
    status = send(urls)
    # 200 and 202 are both success (202: key not checked yet). 403 means the
    # key file isn't live; 422, an address outside the site; 429, too often.
    print(f"IndexNow answered {status}.")
    if status not in (200, 202):
        print(f"::warning::IndexNow answered {status}. The pages are still live; search engines find them on their next crawl.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
