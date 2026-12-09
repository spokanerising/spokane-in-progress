"""What serves the City Clerk's documents? Runs one search on
publicdocs.spokanecity.org, opens the first result, and reports where it
leads (final URL, type, any viewer or API names in the page). Changes nothing."""
import http.cookiejar
import os
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

BASE = "https://publicdocs.spokanecity.org/cityclerkrecords/"
jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
opener.addheaders = [("User-Agent", "spokane-in-progress (projects.spokanerising.com)")]
out = []


def say(s):
    print(s)
    out.append(s)


class Form(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields, self.options, self._sel = {}, {}, None

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "input" and a.get("name") and a.get("type") in ("hidden", "text", None):
            self.fields[a["name"]] = a.get("value") or ""
        if tag == "input" and a.get("type") == "radio" and "checked" in a:
            self.fields[a["name"]] = a.get("value") or ""
        if tag == "select":
            self._sel = a.get("name")
            self.fields.setdefault(self._sel, "")
        if tag == "option" and self._sel:
            self._opt = a.get("value") or ""

    def handle_data(self, d):
        if self._sel and getattr(self, "_opt", None) is not None and d.strip():
            self.options.setdefault(self._sel, {})[d.strip()] = self._opt
            self._opt = None

    def handle_endtag(self, tag):
        if tag == "select":
            self._sel = None


def fetch(data=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    with opener.open(urllib.request.Request(BASE, data=body), timeout=90) as r:
        return r.geturl(), r.headers.get("Content-Type", ""), r.read()


def form_of(html):
    f = Form()
    f.feed(html)
    return f


url, ctype, raw = fetch()
html = raw.decode("utf-8", "replace")
f = form_of(html)
say(f"## City Clerk search probe\n\nStart page: {url} ({ctype}, {len(raw):,} bytes)")
say("Scripts/iframes on the start page: " + ", ".join(sorted(set(re.findall(r'(?:src|href)="([^"]+\.(?:js|aspx|asmx|svc)[^"]*)"', html)))[:20]))
types = f.options.get("drpDocType", {})
say("Document types: " + "; ".join(list(types)[:60]))

searches = [("OPR - Agenda Contracts", "tax exemption"), ("CPR - Gazette", ""), ("", "multifamily tax exemption")]
for kind, word in searches:
    data = dict(f.fields)
    data.update({"__EVENTTARGET": "", "__EVENTARGUMENT": "", "txtKeyword": word,
                 "drpDocType": types.get(kind, ""), "txtStartDay": "", "txtEndDay": "", "btnSearch": "Search"})
    try:
        url2, ct2, raw2 = fetch(data)
    except Exception as e:
        say(f"\nSearch {kind!r}/{word!r}: FAILED {type(e).__name__}: {e}")
        continue
    h2 = raw2.decode("utf-8", "replace")
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", h2, re.S)
    text = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r)).strip() for r in rows]
    text = [t for t in text if re.search(r"20\d\d", t)][:5]
    say(f"\nSearch {kind!r}/{word!r}: {len(raw2):,} bytes; delay message: {'delay' in h2.lower()}; "
        f"no-match: {'No documents matched' in h2}")
    for t in text:
        say(f"- {t[:220]}")
    links = re.findall(r'href="([^"]+)"', h2)
    say("Links in results: " + ", ".join(sorted(set(l for l in links if not l.startswith("#")))[:15]))
    targets = re.findall(r"__doPostBack\(&#39;(dgResults[^&]+)&#39;|__doPostBack\('(dgResults[^']+)'", h2)
    targets = [a or b for a, b in targets]
    if not targets:
        continue
    f2 = form_of(h2)
    d2 = dict(f2.fields)
    d2.update({"__EVENTTARGET": targets[0], "__EVENTARGUMENT": ""})
    d2.pop("btnSearch", None)
    try:
        url3, ct3, raw3 = fetch(d2)
        h3 = raw3[:400000].decode("utf-8", "replace")
        say(f"Opened first result ({targets[0]}): {url3} — {ct3}, {len(raw3):,} bytes, starts {raw3[:12]!r}")
        hints = sorted(set(re.findall(r"(?:https?:)?//[^\s\"'<>]+|[\w/.-]+\.(?:aspx|ashx|asmx|svc)[^\s\"'<>]*|window\.open\([^)]*\)", h3)))
        say("URLs and viewers in that answer: " + ", ".join(hints[:25]))
    except Exception as e:
        say(f"Opening first result FAILED {type(e).__name__}: {e}")
    break

if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
        fh.write("\n".join(out) + "\n")
