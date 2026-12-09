#!/usr/bin/env python3
"""
City documents (issue 290): links to the city's own papers on a project.

Three city pages list land-use documents. Scripts can read the pages but not
the PDFs on static.spokanecity.org, which refuse them, so, as with SEPA
checklists (sepa.py), the build only reads the pages and links to the city's
copies. Nothing is downloaded.

- Hearing Examiner decisions (HE_URL): one page, PDFs named by the Accela
  record (z240329cup3-decision.pdf is Z24-329CUP3).
- Land-use project pages (LAND_URL): an index of the city's project pages;
  each page names its file number, parcels and documents. Pages are read a
  few at a time and kept in the cache, each one rechecked weekly.
- Design Review Board signed advisory actions and recommendations (DRB_URL).
  The board was dissolved March 11, 2026, so this is an archive. It numbers
  files its own way (2306 = The Falls Tower), so these match by name or
  street address. Agenda packets cover many projects and aren't linked.

Each matched project gets p["cityDocs"]: a list of groups, newest first,
    {"source": "he" | "landuse" | "drb", "record": "Z24-329CUP3", "title",
     "page": city page url, "count": documents on that page,
     "docs": [{"title", "url", "date"}]}
Standard library only; everything read is cached in data/city-docs.json for
days the city is down.
"""

import json
import os
import re
import urllib.request
from datetime import date, timedelta
from html.parser import HTMLParser

HE_URL = "https://my.spokanecity.org/hearingexaminer/decisions/"
LAND_URL = "https://my.spokanecity.org/projects/land-use/"
DRB_URL = "https://my.spokanecity.org/bcc/boards/design-review-board/"
CACHE = os.path.join("data", "city-docs.json")
AGENT = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
PAGES_PER_RUN = 40          # land-use project pages read per build
RECHECK_DAYS = 7            # how often each land-use page is read again
DOCS_SHOWN = 4              # documents listed per group; the rest are on the city's page

MONTHS = {m: i + 1 for i, m in enumerate(
    "january february march april may june july august september october november december".split())}

# Z24-329CUP3, Z25-0062PPLT, Z2024-09-PPLT. Record numbers compare by year,
# number and kind, so leading zeros and dashes don't matter.
RECORD = re.compile(r"\bZ(?:20)?(\d{2})-?0*(\d{1,5})-?([A-Z]{2,5}\d?)\b", re.I)
# In a file name: z240329cup3, z2500371pplt, z21-042pplt, z19-0145pplt.
FILE_RECORD = re.compile(r"(?:^|[-_/])z(\d{2})-?(\d{3,5})([a-z]{2,5}\d?)(?=[-_.])", re.I)
PARCEL = re.compile(r"\b(\d{5}\.\d{4})\b")


def record_key(text):
    """(year, number, kind) for a record number, or None."""
    m = RECORD.search(text or "")
    return (m.group(1), int(m.group(2)), m.group(3).upper()) if m else None


def record_label(key):
    return f"Z{key[0]}-{key[1]:03d}{key[2]}"


def file_key(name):
    """The record in a Hearing Examiner file name: z240329cup3-decision.pdf."""
    m = FILE_RECORD.search(name.lower())
    if not m:
        return None
    digits = m.group(2)
    return (m.group(1), int(digits), m.group(3).upper())


def date_in(text):
    """An ISO date from a file name or label: 2025-08-20, 04-17-2025, Sept. 4, 2025."""
    t = (text or "").lower()
    m = re.search(r"(20\d{2})-(\d{2})-(\d{2})", t)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"\b(\d{2})-(\d{2})-(20\d{2})\b", t)
    if m:
        return f"{m.group(3)}-{m.group(1)}-{m.group(2)}"
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2}),\s+(20\d{2})", t)
    if m:
        month = next(v for k, v in MONTHS.items() if k.startswith(m.group(1)))
        return f"{m.group(3)}-{month:02d}-{int(m.group(2)):02d}"
    return ""


class _Page(HTMLParser):
    """Links with their text, the first <h1>, and the page's text."""

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.links, self.text, self.h1 = base, [], [], ""
        self._a = None
        self._in_h1 = False
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "a" and dict(attrs).get("href"):
            self._a = [urllib.request.urljoin(self.base, dict(attrs)["href"]).split("#")[0], ""]
        elif tag == "h1" and not self.h1:
            self._in_h1 = True

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag == "a" and self._a:
            self.links.append((self._a[0], re.sub(r"\s+", " ", self._a[1]).strip()))
            self._a = None
        elif tag == "h1":
            self._in_h1 = False

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self._a:
            self._a[1] += data
        if self._in_h1:
            self.h1 += data


def parse(html, base):
    page = _Page(base)
    page.feed(html)
    return page


def bare(text):
    """A link's text without "(PDF 2 MB)" and the like."""
    t = re.sub(r"\s*\((?:pdf|PDF)[^)]*\)\s*$", "", text or "").strip()
    return re.sub(r"\s+\d+(?:\.\d+)?\s*[KM]B\s*$", "", t, flags=re.I).strip()


def tidy_title(text):
    t = bare(text)
    # Sentence case, as on the rest of the site; acronyms (SEPA, ADU) stay.
    words = [w if (i == 0 or re.fullmatch(r"[A-Z0-9-]{2,}", w)) else w.lower() for i, w in enumerate(t.split(" "))]
    t = " ".join(words)
    return t[:1].upper() + t[1:] if t else ""


# ---------------------------------------------------------------------------
# Reading the three pages.
# ---------------------------------------------------------------------------

def read_he(html, base=HE_URL):
    """[{"key", "title", "url", "date"}] for each decision PDF."""
    out, seen = [], set()
    for url, text in parse(html, base).links:
        if not url.lower().endswith(".pdf") or "/hearingexaminer/" not in url.lower():
            continue
        name = url.rsplit("/", 1)[-1]
        key = file_key(name) or record_key(text)
        if not key or url in seen:
            continue
        seen.add(url)
        year = re.search(r"/decisions/(20\d{2})/", url)
        kind = "Appeal decision" if "appeal" in name.lower() else "Decision"
        out.append({"key": list(key), "title": kind, "url": url,
                    "date": date_in(name) or date_in(text) or (year.group(1) if year else "")})
    return out


def read_land_index(html, base=LAND_URL):
    """The city's land-use project pages: [url]."""
    urls = []
    for url, _ in parse(html, base).links:
        m = re.match(r"^https://my\.spokanecity\.org/projects/([a-z0-9-]+)/?$", url, re.I)
        if m and m.group(1).lower() not in ("land-use",) and url.rstrip("/") + "/" not in urls:
            urls.append(url.rstrip("/") + "/")
    return urls


def read_land_page(html, url):
    """One land-use project page: title, record, parcels, documents."""
    page = parse(html, url)
    text = re.sub(r"\s+", " ", " ".join(page.text))
    key = record_key(text)
    m = RECORD.search(text)
    docs = []
    for link, label in page.links:
        if link.lower().endswith(".pdf") and "/documents/projects/" in link.lower() and not any(d["url"] == link for d in docs):
            docs.append({"title": tidy_title(label) or "Document", "url": link, "date": date_in(link.rsplit("/", 1)[-1]) or date_in(label)})
    decided = re.search(r"decision (?:was issued |on |dated )?(?:on )?((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2}, 20\d{2})", text, re.I)
    for d in docs:
        if not d["date"] and decided and re.search(r"\bdecision\b", d["title"], re.I):
            d["date"] = date_in(decided.group(1))
    return {"title": re.sub(r"\s+", " ", page.h1).strip(), "key": list(key) if key else None,
            "record": m.group(0).upper() if m else "", "parcels": sorted(set(PARCEL.findall(text))), "docs": docs}


def read_drb(html, base=DRB_URL):
    """Signed advisory actions and recommendations: [{"code", "name", "title", "url", "date"}]."""
    out = []
    for url, text in parse(html, base).links:
        if not url.lower().endswith(".pdf") or "/advisory-actions/" not in url.lower():
            continue
        m = re.match(r"^\s*([\d-]{4,9})\s+(?:(?:CW|RM|AD|CM|[A-Z]{2})\s+)?(.+?)\s+(?:Signed\s+)?(Advisory Actions|Recommendations?)\b", bare(text), re.I)
        if not m:
            continue
        year = re.search(r"/advisory-actions/(20\d{2})/", url)
        out.append({"code": m.group(1), "name": m.group(2).strip(),
                    "title": ("Signed " if "signed" in text.lower() else "") + m.group(3).lower(),
                    "url": url, "date": year.group(1) if year else ""})
    for x in out:
        x["title"] = x["title"][:1].upper() + x["title"][1:]
    return out


# ---------------------------------------------------------------------------
# The cache, and one day's reading.
# ---------------------------------------------------------------------------

def _fetch(url):
    import net
    with net.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as res:
        return res.read().decode("utf-8", "replace")


def load(fetch=None, today=None):
    """Today's documents, or the last good copy of any page the city didn't serve.
    Returns (cache, notes)."""
    today = today or date.today().isoformat()
    fetch = fetch or _fetch
    try:
        with open(CACHE, encoding="utf-8") as handle:
            cache = json.load(handle)
    except (OSError, ValueError):
        cache = {}
    cache.setdefault("he", []), cache.setdefault("drb", []), cache.setdefault("land", {})
    notes, read = [], 0

    for name, url, reader in (("he", HE_URL, read_he), ("drb", DRB_URL, read_drb)):
        try:
            found = reader(fetch(url))
            if not found and cache[name]:
                raise ValueError("the page listed no documents")
            cache[name] = found
            read += 1
        except Exception as error:      # never stop the build over this
            notes.append(f"the {'Hearing Examiner' if name == 'he' else 'Design Review Board'} page ({type(error).__name__})")

    try:
        listed = read_land_index(fetch(LAND_URL))
        if not listed and cache["land"]:
            raise ValueError("the page listed no projects")
        for url in listed:
            cache["land"].setdefault(url, {"checked": ""})
        for url in list(cache["land"]):
            if url not in listed:
                cache["land"][url]["unlisted"] = True
            else:
                cache["land"][url].pop("unlisted", None)
        read += 1
    except Exception as error:
        notes.append(f"the land-use project list ({type(error).__name__})")
        listed = []

    stale = (date.fromisoformat(today) - timedelta(days=RECHECK_DAYS)).isoformat()
    due = sorted((u for u in listed if (cache["land"][u].get("checked") or "") <= stale),
                 key=lambda u: cache["land"][u].get("checked") or "")
    for url in due[:PAGES_PER_RUN]:
        try:
            item = read_land_page(fetch(url), url)
            item["checked"] = today
            cache["land"][url] = item
        except Exception:
            break                       # the city is struggling; try the rest tomorrow

    if notes:
        notes = [f"City documents: {', '.join(notes)} didn't load; using the copy from {cache.get('checked') or 'never'}."]
    if not read:                        # nothing new: leave the saved copy alone
        return cache, notes
    cache["checked"] = today
    with open(CACHE, "w", encoding="utf-8") as handle:
        json.dump(cache, handle, indent=1, sort_keys=True)
    return cache, notes


# ---------------------------------------------------------------------------
# Matching.
# ---------------------------------------------------------------------------

STOP = {"the", "a", "an", "and", "of", "at", "on", "apartments", "apartment", "townhomes", "townhouses",
        "building", "project", "multifamily", "mixed", "use", "mixed-use", "lofts", "tower", "phase"}


def _words(name):
    return [w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if w not in STOP]


def _street(text):
    """'1803 W 5th Avenue' -> ('1803', '5th')."""
    m = re.search(r"\b(\d{2,6})\s+(?:[NSEW]\.?\s+)?([A-Za-z0-9]+)", text or "")
    return (m.group(1), m.group(2).lower()) if m else None


def project_keys(p):
    """{record key: the record number as the project has it}."""
    keys = {}
    for n in [x.get("id") for x in p.get("permits") or []] + [str(n) for n in p.get("permitNumbers") or []]:
        k = record_key(n)
        if k and k not in keys:
            keys[k] = n.upper()
    return keys


def _same(a, b):
    """Two record keys are the same record: year and number, and kind when both say."""
    return a[0] == b[0] and a[1] == b[1] and (not a[2] or not b[2] or a[2] == b[2])


def _first_year(p):
    years = [x.get("opened", "")[:4] for x in p.get("permits") or [] if re.match(r"^20\d{2}", x.get("opened") or "")]
    return int(min(years)) if years else None


def _plain(name):
    return [w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if w not in ("the", "a", "an")]


def _drb_hit(p, x):
    """A board file names the project, or its street address."""
    if len(_plain(x["name"])) >= 2 and _plain(x["name"]) == _plain(p.get("name")):
        return True
    mine, theirs = _words(p.get("name")), _words(x["name"])
    if len(theirs) >= 2 and len(mine) >= 2 and (" ".join(mine) in " ".join(theirs) or " ".join(theirs) in " ".join(mine)):
        return True
    a, b = _street(p.get("address")), _street(x["name"])
    return bool(a and b and a == b)


def _sorted_docs(docs):
    """Decisions first, then newest first, undated last."""
    docs = sorted(docs, key=lambda d: d.get("date") or "", reverse=True)
    return sorted(docs, key=lambda d: not re.search(r"\bdecision\b", d["title"], re.I))


def link(projects, cache):
    """p["cityDocs"] for every project the city's documents name. Returns how many."""
    he = cache.get("he") or []
    land = {u: v for u, v in (cache.get("land") or {}).items() if v.get("checked")}
    drb = cache.get("drb") or []
    n = 0
    for p in projects:
        keys = project_keys(p)
        parcels = set(p.get("parcels") or []) | ({p["parcelId"]} if p.get("parcelId") else set())
        first = _first_year(p)
        groups = []

        for k in keys:
            docs = [{"title": d["title"], "url": d["url"], "date": d["date"]} for d in he if _same(tuple(d["key"]), k)]
            if docs:
                groups.append({"source": "he", "record": keys[k], "docs": _sorted_docs(docs)})

        for url, page in land.items():
            key = tuple(page["key"]) if page.get("key") else None
            by_record = key and any(_same(key, k) for k in keys)
            # A page about the same parcel counts if it isn't from long before the project.
            by_parcel = (not key or not first or 2000 + int(key[0]) >= first - 3) and parcels & set(page.get("parcels") or [])
            if (by_record or by_parcel) and page.get("docs"):
                groups.append({"source": "landuse", "record": next((keys[k] for k in keys if key and _same(key, k)), page.get("record") or ""), "title": page.get("title") or "",
                               "page": url, "count": len(page["docs"]), "docs": _sorted_docs(page["docs"])[:DOCS_SHOWN]})

        hits = [x for x in drb if _drb_hit(p, x)]
        for code in dict.fromkeys(x["code"] for x in hits):
            mine = [x for x in hits if x["code"] == code]
            groups.append({"source": "drb", "record": code, "docs": [{"title": x["title"], "url": x["url"], "date": x["date"]} for x in mine]})

        if groups:
            groups.sort(key=lambda g: max(d.get("date") or "" for d in g["docs"]), reverse=True)
            p["cityDocs"] = groups
            n += 1
        else:
            p.pop("cityDocs", None)
    return n
