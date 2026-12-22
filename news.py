"""Automatic "In the news" links (#15), Phase 1: finding and matching.

Once a day (.github/workflows/news.yml) this reads each outlet's short list of
newest stories (data/news-sources.json), opens only the stories whose
headline looks like housing, and matches them to projects in projects.json.
A little of each outlet's archive (the last two years) is read each night
until it's done. Nothing here changes the site: Phase 2 has the build use
the results.

Writes:
  data/news-index.json       every story looked at: address, headline, outlet,
                             date, and the facts a match can rest on (street
                             addresses, permit numbers, links). Never the
                             article's text: the repo is public.
  data/news-matches.json     sure matches: would be included automatically
  data/news-candidates.json  unsure matches: would wait in admin for review
  data/news-conflicts.json   where a story's home count or stage isn't ours
                             (news_check.py, issue 442), for /admin/
  data/news-archive.json     how far the archive pass has got

Tiers (see claude/plan-news-auto-issue-15.md):
  certain   the story links our project page, names a permit number, or links
            the permit on the city's portal
  strong    the exact street address (or a distinctive project name with
            "Spokane") plus a housing word
  possible  everything weaker; also any match on a story we couldn't open,
            a story with crime or accident words, or one from more than two
            years before the project's first permit
City press releases are trusted: any match is included. Letters to the
editor are skipped.

    python3 news.py              the daily run
    python3 news.py --no-archive skip the archive pass
    python3 news.py --rematch    match the saved index again, no network

Standard library only.
"""
import argparse
import gzip
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from email.utils import parsedate_to_datetime

import edits
import news_check

SOURCES = os.path.join("data", "news-sources.json")
INDEX = os.path.join("data", "news-index.json")
MATCHES = os.path.join("data", "news-matches.json")
CANDIDATES = os.path.join("data", "news-candidates.json")
ARCHIVE = os.path.join("data", "news-archive.json")
CONFLICTS = os.path.join("data", "news-conflicts.json")

UA = "Mozilla/5.0 (compatible; SpokaneInProgress/1.0; +https://projects.spokanerising.com/about)"
SITE = "projects.spokanerising.com"
DAILY_OPENS = 40          # article pages opened per run for new stories
ARCHIVE_OPENS = 60        # and for the archive pass
ARCHIVE_MAPS = 6          # archive sitemaps read per outlet per run
ARCHIVE_YEARS = 2
RETRIES = 3               # a page that fails is tried again on later days
IMAGE_OPENS = 20          # matched stories re-opened per run for their share image (issue 242)
LEAD_PARAS = 3            # a roundup's first item: its first paragraphs
LEAD_CHARS = 1200
CANDIDATE_DAYS = 60       # unreviewed suggestions expire

# Opening a page: the headline, summary or address must look like housing.
LOOKS_HOUSING = re.compile(
    r"\b(apartments?|housing|townho(?:mes?|uses?)|condo(?:s|miniums?)?|duplex(?:es)?|triplex(?:es)?|"
    r"fourplex(?:es)?|four-plex|sixplex(?:es)?|multifamily|multi-family|mixed[- ]use|lofts?|infill|"
    r"(?:re)?develop(?:er|ers|ment|ments)|rezon\w*|middle housing|the dirt|affordable|units?|subdivision|"
    r"mfte|tax exemption|groundbreaking|breaks ground)\b", re.I)
# Housing words in the story itself, needed for a strong match.
HOUSING = re.compile(
    r"\b(apartments?|housing|homes|townho(?:mes?|uses?)|condo(?:s|miniums?)?|duplex(?:es)?|triplex(?:es)?|"
    r"fourplex(?:es)?|sixplex(?:es)?|multifamily|multi-family|mixed[- ]use|units|develop(?:er|ers|ment)|"
    r"rezon\w*|building permits?|construction|middle housing|lofts)\b", re.I)
# Near an address, a stricter list: "The Dirt" and similar roundups cover a
# restaurant, a gym and an apartment building in one column, so a housing word
# anywhere in the story doesn't make every address in it housing. "Construction"
# and "developer" fit any project, so they don't count here.
HOUSING_NEAR = re.compile(
    r"\b(apartments?|housing|homes|townho(?:mes?|uses?)|condo(?:s|miniums?)?|duplex(?:es)?|triplex(?:es)?|"
    r"fourplex(?:es)?|four-plex|sixplex(?:es)?|multifamily|multi-family|mixed[- ]use|units|lofts|"
    r"residential|residences|dwellings?|middle housing|studios|bedrooms?)\b", re.I)
NEAR_CHARS = 300          # in a long paragraph, how far from the address to look
# A standalone story (not a roundup column) needs one of these in its headline
# for an address match to publish without review. From the Dec. 5 dry-run
# review: every standalone story Anthony approved had one; the two he sent to
# admin (10 N Post mentioned in passing) didn't.
HEAD_HOUSING = re.compile(
    r"\b(apartments?|housing|homes|townho(?:mes?|uses?)|condo(?:s|miniums?)?|duplex(?:es)?|triplex(?:es)?|"
    r"fourplex(?:es)?|four-plex|sixplex(?:es)?|multifamily|multi-family|mixed[- ]use|units|lofts|"
    r"residential|residences|dwellings?|middle housing|assisted living|senior living|nursing home|dorm\w*)\b", re.I)
# Roundup columns cover several projects; the headline names only the first,
# so an address anywhere in one is enough.
ROUNDUP = re.compile(r"\bthe dirt\b", re.I)
# Place names that are also project names ("Garden Springs") match stories
# about the area, not the project. Official neighborhoods are added from
# projects.json at run time.
PLACES = {"garden springs", "kendall yards", "university district", "perry district", "south perry",
          "south hill", "east sprague", "sprague union", "garland", "garland district", "hamilton",
          "liberty park", "iron bridge", "riverpoint", "west plains", "five mile", "indian trail",
          "nevada lidgerwood", "lidgerwood", "downtown", "gonzaga", "spokane", "millwood", "airway heights"}
CRIME = re.compile(r"\b(shooting|shot|stabb\w*|arrest\w*|police|homicide|murder\w*|crash\w*|fire|blaze|"
                   r"obituary|died|dies|killed|sheriff|suspect|burglar\w*)\b", re.I)
LETTER_SLUG = re.compile(r"\bletters\b|\bletter to the editor\b", re.I)
LETTER_HEAD = re.compile(r"^letters?\b|letter to the editor", re.I)


def is_letter(url, headline=""):
    return bool(LETTER_SLUG.search(slug_words(url)) or LETTER_HEAD.search(headline or ""))

DIRS = {"n": "n", "s": "s", "e": "e", "w": "w", "north": "n", "south": "s", "east": "e", "west": "w"}
DIR = r"(N|S|E|W|North|South|East|West)\.?"
STREET = r"(\d{1,3}(?:st|nd|rd|th)|[A-Z][A-Za-z'’]+)"
SUFFIXES = r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct|Way|Place|Pl|Parkway|Pkwy)\b"
ADDR = re.compile(rf"\b(\d{{1,5}})(?:\s*[-–]\s*(\d{{1,5}}))?\s+{DIR}\s+{STREET}")
ADDR_NODIR = re.compile(rf"\b(\d{{2,5}})\s+{STREET}\s+{SUFFIXES}")
PERMIT = re.compile(r"\b[A-Z]\d{7}[A-Z]{3,4}\b")
CAPID = re.compile(r"capID1=(\w+)&(?:amp;)?capID2=(\w+)&(?:amp;)?capID3=(\w+)", re.I)
OUR_LINK = re.compile(rf"{re.escape(SITE)}/(?:p/([\w.-]+)|\?(?:[^\"'\s<>]*&)?p=([\w.-]+))", re.I)
HREF = re.compile(r"""<a\b[^>]*\bhref\s*=\s*["']([^"']+)""", re.I)
P_TAG = re.compile(r"<p\b[^>]*>(.*?)</p>", re.I | re.S)
GENERIC = re.compile(r"\b(st|street|ave|avenue|rd|blvd|dr|ln|ct|way|pl|pkwy)\b|^\d", re.I)
# Words that say what a project is, not which one. A name made only of these
# ("Senior Housing", "Cottage Homes") can't identify a project.
KIND_WORDS = set("""the a an at on in of and & + - / apartments apartment homes home housing townhomes townhouses
townhome condos condo duplex duplexes triplex fourplex sixplex multifamily multi-family mixed-use mixed use
building buildings senior student cottage cottages lofts flats complex development conversion infill phase
unit units lot subdivision two four new a b c d 1 2 3 luxury affordable modern urban tiny micro workforce family
residential residences plat""".split())

TODAY = date.today()


# ---------- reading the web ----------

class Web:
    """Polite fetching: robots.txt, a gap between hits to one site, a cap."""

    def __init__(self, spacing=None):
        self.spacing = spacing or {}
        self.last = {}
        self.robots = {}
        self.log = []

    def allowed(self, url):
        parts = urllib.parse.urlsplit(url)
        root = f"{parts.scheme}://{parts.netloc}"
        if root not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            status, text = self._get(root + "/robots.txt", 300_000)
            rp.parse(text.splitlines() if status == 200 else [])
            self.robots[root] = rp
        return self.robots[root].can_fetch(UA, url)

    def get(self, url, limit=8_000_000, retry=False):
        if not self.allowed(url):
            return "robots", ""
        status, text = self._get(url, limit)
        if retry and status in (403, 429, 500, 502, 503, 504):
            time.sleep(45)   # a busy or wary site often answers a minute later
            status, text = self._get(url, limit)
        return status, text

    def _get(self, url, limit):
        host = urllib.parse.urlsplit(url).hostname or ""
        gap = self.spacing.get(host.removeprefix("www."), 2)
        wait = gap - (time.time() - self.last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        self.last[host] = time.time()
        req = urllib.request.Request(url, headers={
            "User-Agent": UA, "Accept-Encoding": "gzip", "Accept-Language": "en-US,en;q=0.8",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/rss+xml;q=0.9,*/*;q=0.8"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read(limit)
                charset = r.headers.get_content_charset() or "utf-8"
                status = r.status
        except urllib.error.HTTPError as e:
            return e.code, ""
        except Exception as e:  # timeouts, DNS, TLS
            return f"{type(e).__name__}", ""
        if raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.decompress(raw)
            except (OSError, EOFError):
                return "bad gzip", ""
        return status, raw.decode(charset, "replace")


def canon(url):
    """One spelling per story: https, no www, no query or fragment, no trailing slash."""
    p = urllib.parse.urlsplit(html.unescape(url.strip()))
    host = (p.hostname or "").lower().removeprefix("www.")
    return f"https://{host}{p.path.rstrip('/') or '/'}"


def outlet_for(url, outlets):
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    for o in outlets:
        if any(host == d or host.endswith("." + d) for d in o["domains"]):
            return o
    return None


def day(text):
    """A date from RSS, sitemap or meta tags, as YYYY-MM-DD, or ''."""
    text = (text or "").strip()
    if not text:
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:10]
    try:
        return parsedate_to_datetime(text).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return ""


def clean(text):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def parse_list(kind, text, base=""):
    """Stories in an outlet's list: [{url, headline, summary, date, body?}]."""
    if kind == "city":
        out = {}
        for m in re.finditer(r'<a\b[^>]*href="(/news/releases/(\d{4})/(\d{2})/(\d{2})/[^"]+/)"[^>]*>(.*?)</a>', text, re.S):
            headline = clean(m.group(5))
            if headline:
                url = urllib.parse.urljoin(base, m.group(1))
                out[url] = {"url": url, "headline": headline, "summary": "", "date": "-".join(m.group(2, 3, 4))}
        return list(out.values())
    try:
        root = ET.fromstring(text.encode("utf-8", "replace").lstrip())
    except ET.ParseError:
        return None
    out = []
    if kind == "rss":
        for it in root.iter("item"):
            body = ""
            for c in it:
                if c.tag.endswith("}encoded"):
                    body = c.text or ""
            out.append({"url": (it.findtext("link") or "").strip(), "headline": clean(it.findtext("title")),
                        "summary": clean(it.findtext("description"))[:1000], "date": day(it.findtext("pubDate")),
                        **({"body": body} if body else {})})
        for it in root.iter("{http://www.w3.org/2005/Atom}entry"):
            link = it.find("{http://www.w3.org/2005/Atom}link")
            out.append({"url": link.get("href", "") if link is not None else "",
                        "headline": clean(it.findtext("{http://www.w3.org/2005/Atom}title")),
                        "summary": clean(it.findtext("{http://www.w3.org/2005/Atom}summary"))[:1000],
                        "date": day(it.findtext("{http://www.w3.org/2005/Atom}published") or it.findtext("{http://www.w3.org/2005/Atom}updated"))})
        return out
    # sitemaps: a Google News sitemap carries headlines; an archive one may not
    sm = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    for u in root.iter(sm + "url"):
        rec = {"url": (u.findtext(sm + "loc") or "").strip(), "headline": "", "summary": "", "date": day(u.findtext(sm + "lastmod"))}
        for el in u.iter():
            if el.tag.endswith("}title") and el.text:
                rec["headline"] = clean(el.text)
            elif el.tag.endswith("}publication_date") and el.text:
                rec["date"] = day(el.text)
        out.append(rec)
    return out


def sub_sitemaps(text):
    try:
        root = ET.fromstring(text.encode("utf-8", "replace").lstrip())
    except ET.ParseError:
        return []
    sm = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    return [((s.findtext(sm + "loc") or "").strip(), day(s.findtext(sm + "lastmod"))) for s in root.iter(sm + "sitemap")]


def slug_words(url):
    return urllib.parse.unquote(urllib.parse.urlsplit(url).path).replace("-", " ").replace("_", " ").replace("/", " ")


def meta(page, names):
    for name in names:
        m = re.search(rf"""<meta\b[^>]*(?:property|name|itemprop)\s*=\s*["']{re.escape(name)}["'][^>]*>""", page, re.I)
        if m:
            c = re.search(r"""content\s*=\s*["']([^"']*)""", m.group(0), re.I)
            if c:
                return clean(c.group(1))
    return ""


# A share image that's the outlet's logo or a stock fallback says nothing
# about the story, so it's left out.
STOCK_IMAGE = re.compile(r"logo|default|placeholder|fallback|og-image\.|share-image\.|social[-_]?share", re.I)


def share_image(page, url):
    """The story's share image (og:image), as a full https address, or ""."""
    src = meta(page, ["og:image", "og:image:secure_url", "twitter:image", "twitter:image:src"])
    if not src:
        return ""
    src = urllib.parse.urljoin(url, html.unescape(src).strip())
    if src.startswith("http://"):
        src = "https://" + src[7:]
    if not src.startswith("https://") or STOCK_IMAGE.search(urllib.parse.urlsplit(src).path):
        return ""
    return src


def lead_facts(text):
    """The addresses in the story's opening paragraphs: in a roundup like The
    Dirt, its first item, the one the share image shows (issue 242)."""
    opening = "\n".join(text.split("\n")[:LEAD_PARAS])[:LEAD_CHARS]
    f = facts("", opening)
    return {"addresses": f["addresses"], "addressesNoDir": f["addressesNoDir"], "text": opening.lower()}


LD_DATE = re.compile(r'"datePublished"\s*:\s*"([^"]+)"')
TIME_TAG = re.compile(r"<time\b[^>]*\bdatetime\s*=\s*[\"']([^\"']+)", re.I)


def published(page):
    """The story's publish date from its page: meta tags, structured data, or <time>."""
    found = day(meta(page, ["article:published_time", "datePublished", "pubdate", "parsely-pub-date", "sailthru.date"]))
    for pattern in (LD_DATE, TIME_TAG):
        if not found:
            m = pattern.search(page)
            found = day(m.group(1)) if m else ""
    return found


# ---------- facts from a story ----------

def addr_key(num, d, street):
    return f"{int(num)} {DIRS[d.lower().rstrip('.')]} {street.lower().replace('’', chr(39))}"


def street_key(num, street):
    return f"{int(num)} {street.lower().replace('’', chr(39))}"


def facts(body_html, text):
    """What a match can rest on. Kept in the index instead of the text."""
    keys, nodir, streets, near = set(), set(), set(), set()
    for m in ADDR.finditer(text):
        a, b, d, st = m.groups()
        found = {addr_key(a, d, st)}
        streets.add(st.lower())
        if b and int(b) > int(a) and int(b) - int(a) <= 400:
            found |= {f"{int(a)}-{int(b)} {DIRS[d.lower().rstrip('.')]} {st.lower()}", addr_key(b, d, st)}
        keys |= found
        if HOUSING_NEAR.search(around(text, m.start(), m.end())):
            near |= found
    for m in ADDR_NODIR.finditer(text):
        nodir.add(street_key(*m.groups()))
        streets.add(m.group(2).lower())
    links, caps = set(), set()
    for href in HREF.findall(body_html or ""):
        href = html.unescape(href)
        m = OUR_LINK.search(href)
        if m:
            links.add(m.group(1) or m.group(2))
        m = CAPID.search(href)
        if m:
            caps.add("-".join(x.upper() for x in m.groups()))
    return {"addresses": sorted(keys), "addressesNoDir": sorted(nodir), "streets": sorted(streets),
            "permits": sorted(set(PERMIT.findall(text.upper()))), "ourLinks": sorted(links), "capIds": sorted(caps),
            "housing": bool(HOUSING.search(text)), "housingNear": sorted(near), "spokane": "spokane" in text.lower()}


def around(text, start, end):
    """The address's own paragraph (paragraphs are split by newlines), or
    NEAR_CHARS either side of it when the paragraph is long or there are none."""
    a, b = text.rfind("\n", 0, start) + 1, text.find("\n", end)
    b = len(text) if b < 0 else b
    return text[max(a, start - NEAR_CHARS):min(b, end + NEAR_CHARS)]


ARTICLE_TAG = re.compile(r"<article\b[^>]*>(.*?)</article>", re.I | re.S)
LD_BODY = re.compile(r'"articleBody"\s*:\s*"((?:[^"\\]|\\.)*)"')


def article_body(page):
    """The story itself, not the page around it: "related stories" and
    "most read" teasers elsewhere on the page would otherwise lend it their
    addresses. The story's own structured data first, then the biggest
    <article>, then the whole page's paragraphs."""
    m = LD_BODY.search(page)
    if m:
        try:
            body = json.loads(f'"{m.group(1)}"')
        except ValueError:
            body = ""
        if len(body) >= 400:
            return body, ""
    blocks = ARTICLE_TAG.findall(page)
    if blocks:
        best = max(blocks, key=lambda b: len(" ".join(P_TAG.findall(b))))
        if len(" ".join(P_TAG.findall(best))) >= 400:
            return best, "article"
    return page, "page"


def article_text(page):
    """The story's text, one paragraph per line (matching looks for housing
    words in an address's own paragraph)."""
    body, _ = article_body(page)
    if "<" not in body[:200] and not P_TAG.search(body):
        paras = [clean(t) for t in body.split("\n")]
        return "\n".join(t for t in paras if t)
    paras = [clean(t) for t in P_TAG.findall(body)]
    return "\n".join(t for t in paras if len(t) > 40)


# ---------- projects ----------

def project_keys(projects):
    """Per project: what a story would have to contain to be about it."""
    out = []
    places = set(PLACES)
    for p in projects:
        for k in ("neighborhood", "neighborhoodCouncil"):
            places |= {n.strip().lower() for n in (p.get(k) or "").split("/") if n.strip()}
    for p in projects:
        keys, nodir, streets = set(), set(), set()
        for part in re.split(r"\s*(?:&|;|\band\b)\s*", p.get("address") or ""):
            m = re.match(rf"\s*(\d{{1,5}})\s+{DIR}\s+{STREET}", part)
            if m:
                keys.add(addr_key(*m.groups()))
                nodir.add(street_key(m.group(1), m.group(3)))
                streets.add(m.group(3).lower())
        caps = set()
        for permit in p.get("permits") or []:
            m = CAPID.search(permit.get("url") or "")
            if m:
                caps.add("-".join(x.upper() for x in m.groups()))
        dates = [x.get("opened") for x in p.get("permits") or [] if x.get("opened")]
        dates += [x.get("date") for x in p.get("milestones") or [] if x.get("date") and not x.get("estimated")]
        name = (p.get("name") or "").strip()
        own = [w for w in re.findall(r"[\w'’-]+", name.lower()) if w not in KIND_WORDS]
        distinctive = len(name) >= 8 and bool(own) and not GENERIC.search(name) and name.lower() not in places
        devs = [x["name"] for x in p.get("people") or [] if x.get("role") == "Developer" and len(x.get("name", "")) >= 5]
        out.append({"id": p["id"], "permits": [x.upper() for x in p.get("permitNumbers") or []],
                    "keys": keys, "nodir": nodir, "streets": streets, "caps": caps,
                    "first": min(dates) if dates else "", "name": name if distinctive else "",
                    "devs": devs, "units": p.get("units")})
    return out


def in_range(key, pk):
    """'115-127 w mission' covers '119 w mission' (same side of the street)."""
    m = re.match(r"^(\d+)-(\d+) (\w) (.+)$", key)
    if not m:
        return False
    a, b, d, st = int(m.group(1)), int(m.group(2)), m.group(3), m.group(4)
    for k in pk["keys"]:
        n, d2, st2 = k.split(" ", 2)
        if d2 == d and st2 == st and a <= int(n) <= b and int(n) % 2 == a % 2:
            return True
    return False


def match(story, pks):
    """[(project id, tier, why)] for one indexed story."""
    out = []
    readable = story.get("read") == "ok"
    # No headline (some archive pages): the story's web address stands in.
    words = (story.get("headline") or slug_words(story.get("link", ""))).lower()
    crime = story.get("crime", False)
    for pk in pks:
        tier, why = None, ""
        if pk["id"] in story.get("ourLinks", []):
            tier, why = "certain", "links its Spokane in Progress page"
        elif set(pk["permits"]) & set(story.get("permits", [])):
            tier, why = "certain", "permit " + sorted(set(pk["permits"]) & set(story["permits"]))[0]
        elif pk["caps"] & set(story.get("capIds", [])):
            tier, why = "certain", "links its permit on the city's site"
        else:
            hit = sorted(pk["keys"] & set(story.get("addresses", [])))
            ranged = [k for k in story.get("addresses", []) if "-" in k.split(" ")[0] and in_range(k, pk)]
            nodir = sorted(pk["nodir"] & set(story.get("addressesNoDir", [])))
            named = pk["name"] and pk["name"].lower()
            street = pk["streets"] & set(story.get("streets", []))
            if hit or ranged or nodir:
                # The project is already housing, so the address is the test.
                # Rules from the Dec. 5 dry-run review on #15.
                why = ("address " + (hit or ranged)[0]) if hit or ranged else "address without a direction " + nodir[0]
                if ROUNDUP.search(words):
                    tier = "strong"
                elif HEAD_HOUSING.search(words):
                    tier = "strong"
                else:
                    tier, why = "possible", why + ", in a story whose headline isn't about housing"
            elif named and named in words:
                tier, why = "strong", "name " + pk["name"] + " in the headline"
            elif named and named in (story.get("names") or []) and street:
                tier, why = "strong", "name " + pk["name"] + " and street " + sorted(street)[0]
            # A name in the text without the street, or a developer and a
            # street, matched the wrong project almost every time: dropped.
        if not tier:
            continue
        if tier != "possible" and not readable:
            tier, why = "possible", why + " (headline only)"
        if tier == "strong" and crime:
            tier, why = "possible", why + ", but crime or accident words"
        out.append((pk["id"], tier, why))
    return out


# ---------- the run ----------

def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def look_housing(s):
    return bool(LOOKS_HOUSING.search(f"{s.get('headline', '')} {s.get('summary', '')} {slug_words(s.get('url', ''))}"))


def read_story(web, s, outlet, index, known):
    """Index one story: open it if we may, and keep the facts."""
    url = canon(s["url"])
    rec = index.get(url) or {"outlet": outlet["name"], "firstSeen": TODAY.isoformat(), "tries": 0}
    rec["headline"] = s.get("headline") or rec.get("headline", "")
    rec["date"] = s.get("date") or rec.get("date", "")
    rec["link"] = s["url"]
    page, text = "", ""
    if s.get("body"):
        page, text, rec["read"] = s["body"], "\n".join(clean(t) for t in P_TAG.findall(s["body"])) or clean(s["body"]), "ok"
        rec.setdefault("image", "")   # full text from the feed: the page isn't opened, even for a photo
    elif outlet.get("read") is False:
        rec["read"] = "headline only"
    else:
        rec["tries"] += 1
        status, page = web.get(s["url"])
        text = article_text(page) if status == 200 else ""
        if status == 200 and len(text) >= 400:
            rec["read"] = "ok"
            rec["image"] = share_image(page, s["url"])
            rec["headline"] = rec["headline"] or meta(page, ["og:title", "twitter:title"])
            # The page's own publish date beats an archive sitemap's "last changed".
            rec["date"] = published(page) or rec["date"]
            rec["scope"] = article_body(page)[1] or "structured data"
            body, _ = article_body(page)
            page = body if "<" in body[:2000] else page   # links count only inside the story
        elif status == 200:
            rec["read"] = "too short"   # paywall or a page we can't read
        else:
            rec["read"] = f"failed: {status}"
    whole = "\n".join([rec["headline"], s.get("summary", ""), text])
    rec.update(facts(page, whole))
    if text:
        lead = lead_facts(text)
        rec["lead"] = {"addresses": lead["addresses"], "addressesNoDir": lead["addressesNoDir"],
                       "names": sorted(n for n in known["names"] if n in lead["text"])}
        rec["claims"] = news_check.claims(text, facts, known["names"])
    low = whole.lower()
    rec["names"] = sorted(n for n in known["names"] if n in low)
    rec["devs"] = sorted(d for d in known["devs"] if d in low)
    rec["streets"] = sorted(set(rec["streets"]) | {st for st in known["streets"] if re.search(rf"\b{re.escape(st)}\b", low)})
    rec["crime"] = bool(CRIME.search(rec["headline"] + " " + text[:600]))   # headline and opening lines
    if outlet["name"] == "The Inlander" and re.search(r"spokane[- ]rising", s["url"] + " " + rec["headline"], re.I):
        rec["column"] = True
    index[url] = rec
    return rec


def daily(web, sources, index, known, log):
    opens = 0
    for o in sources["outlets"]:
        status, text = web.get(o["list"]["url"], retry=True)
        stories = parse_list(o["list"]["kind"], text, o["list"]["url"]) if status == 200 else None
        if not stories:
            log.append(f"{o['name']}: couldn't read its list ({status})")
            continue
        new = 0
        for s in stories:
            if not s.get("url") or is_letter(s["url"], s.get("headline")):
                continue
            url = canon(s["url"])
            done = index.get(url)
            if done and (done.get("read") in ("ok", "headline only", "too short") or done.get("tries", 0) >= RETRIES):
                continue
            # City releases are few and trusted: all of them are read.
            if not (o.get("trusted") or look_housing(s)) or (opens >= DAILY_OPENS and not s.get("body")):
                continue
            read_story(web, s, o, index, known)
            opens += 0 if s.get("body") or o.get("read") is False else 1
            new += 1
        log.append(f"{o['name']}: {len(stories)} in its list, {new} looked at")
    return opens


FIRST = re.compile(r"\b(apartments?|housing|townho\w+|condo\w*|duplex\w*|triplex\w*|fourplex\w*|multi-?family|mixed use)\b", re.I)


# Archive sitemaps carry no headlines, only addresses, so only plainly
# housing-worded addresses are opened ("units" alone finds missile units).
ARCHIVE_WORTHY = re.compile(r"\bthe dirt\b|\b(apartments?|housing|townho\w+|condo\w*|duplex\w*|triplex\w*|"
                            r"fourplex\w*|multi-?family|mixed use|lofts|infill|rezon\w*|subdivision|developer)\b", re.I)
SKIP_MAPS = re.compile(r"(image|video|tag|author|page|categor|section|subject|topic|gnews|news-sitemap)", re.I)


def map_too_old(url, since):
    """Sitemaps named by year or month (?p=2019-04, ?year=2019, -2019.xml) before the window."""
    m = re.search(r"(?<!\d)(19|20)(\d{2})(?:-(\d{2}))?(?!\d)", urllib.parse.unquote(url.rsplit("/", 1)[-1]))
    if not m:
        return False
    stamp = f"{m.group(1)}{m.group(2)}-{m.group(3) or '12'}"
    return stamp < since[:7]


def priority(s):
    """Archive stories most likely to be about a project first: "The Dirt", then housing words."""
    words = slug_words(s["url"])
    return (0 if "the dirt" in words.lower() else 1 if FIRST.search(words) else 2, s.get("date") or "")


def archive_pass(web, sources, index, state, known, log):
    """A little of each outlet's archive each night, until it's done."""
    since = (TODAY - timedelta(days=365 * ARCHIVE_YEARS)).isoformat()
    opens = 0
    for o in sources["outlets"]:
        if not o.get("archive"):
            continue
        st = state.setdefault(o["name"], {"todo": list(o["archive"]), "done": [], "queue": []})
        maps_read = 0
        while st["todo"] and maps_read < ARCHIVE_MAPS:
            url = st["todo"].pop(0)
            maps_read += 1
            status, text = web.get(url, limit=40_000_000, retry=True)
            if status != 200:
                # Back to the front of the line; this outlet waits until tomorrow.
                # After RETRIES nights of failing, the map is skipped.
                fails = st.setdefault("fails", {})
                fails[url] = fails.get(url, 0) + 1
                if fails[url] < RETRIES:
                    st["todo"].insert(0, url)
                    log.append(f"{o['name']} archive: {url} answered {status}; trying again tomorrow")
                    break
                log.append(f"{o['name']} archive: {url} answered {status} {RETRIES} nights running; skipped")
                st["done"].append(url)
                continue
            subs = sub_sitemaps(text)
            if subs:
                for sub, mod in subs:
                    if sub not in st["done"] and sub not in st["todo"] and (not mod or mod >= since) \
                            and not SKIP_MAPS.search(sub.rsplit("/", 1)[-1]) and not map_too_old(sub, since):
                        st["todo"].append(sub)
            else:
                for s in parse_list("sitemap", text) or []:
                    if s["url"] and (not s["date"] or s["date"] >= since) and ARCHIVE_WORTHY.search(slug_words(s["url"])) \
                            and canon(s["url"]) not in index and not is_letter(s["url"]):
                        st["queue"].append({k: s[k] for k in ("url", "date")})
                st["queue"].sort(key=priority)
            st["done"].append(url)
        while st["queue"] and opens < ARCHIVE_OPENS:
            s = st["queue"].pop(0)
            if canon(s["url"]) in index:
                continue
            read_story(web, s, o, index, known)
            opens += 1
        st["finished"] = not st["todo"] and not st["queue"]
        log.append(f"{o['name']} archive: {len(st['todo'])} maps and {len(st['queue'])} stories to go")
    return opens


def is_lead(story, pk):
    """Is the story about this project, so its share image shows it? Yes for a
    standalone story; for a roundup, only when the project is its first item.
    None until the story's opening has been read (issue 242)."""
    words = (story.get("headline") or slug_words(story.get("link", ""))).lower()
    if not ROUNDUP.search(words):
        return True
    lead = story.get("lead")
    if lead is None:
        return None
    return bool(pk["keys"] & set(lead.get("addresses", [])) or pk["nodir"] & set(lead.get("addressesNoDir", []))
                or (pk["name"] and pk["name"].lower() in lead.get("names", [])))


def image_pass(web, index, matches, sources, known, log):
    """Matched stories read before share images were kept, and the last year's
    read before claims were (issue 442): open each again, a few a night, for
    its image, opening and claims (issue 242)."""
    by_name = {o["name"]: o for o in sources["outlets"]}
    recent = (TODAY - timedelta(days=news_check.DAYS)).isoformat()
    todo = sorted({m["url"] for m in matches if index.get(m["url"], {}).get("read") == "ok"
                   and ("image" not in index[m["url"]]
                        or ("claims" not in index[m["url"]] and index[m["url"]].get("date", "") >= recent))}, key=lambda u: index[u].get("date", ""), reverse=True)
    # Newest first, but the ones never tried go ahead of any a site refused, so
    # an outlet that turns us away can't use up every night.
    todo.sort(key=lambda u: index[u].get("reread", ""))
    for url in todo[:IMAGE_OPENS]:
        rec, o = index[url], by_name.get(index[url].get("outlet"), {})
        rec["reread"] = TODAY.isoformat()
        if o.get("read") is False:
            rec["image"], rec["claims"] = "", []
            continue
        status, page = web.get(rec.get("link") or url)
        if status != 200:
            continue                   # tried again another night
        rec["image"] = share_image(page, rec.get("link") or url)
        text = article_text(page)
        rec["claims"] = news_check.claims(text, facts, known["names"])
        if text:
            lead = lead_facts(text)
            rec["lead"] = {"addresses": lead["addresses"], "addressesNoDir": lead["addressesNoDir"],
                           "names": sorted(n for n in known["names"] if n in lead["text"])}
    left = max(0, len(todo) - IMAGE_OPENS)
    if todo:
        log.append(f"Share images and claims: {min(len(todo), IMAGE_OPENS)} matched stories checked, {left} to go")


def rematch(index, projects, sources, old_candidates):
    """Every story against every project. Returns (matches, candidates)."""
    pks = project_keys(projects)
    by_name = {o["name"]: o for o in sources["outlets"]}
    first_seen = {(c["project"], c["url"]): c.get("firstSeen", TODAY.isoformat()) for c in old_candidates}
    permits = {pk["id"]: pk["permits"] for pk in pks}
    pk_by_id = {pk["id"]: pk for pk in pks}
    # Your calls in /admin/'s News to review (Phase 3): Include and Reject,
    # saved as edits, reach projects.json with the next build.
    included = {p["id"]: {canon(u) for u in p.get("newsApproved") or []} for p in projects}
    rejected = {p["id"]: {canon(u) for u in p.get("newsHidden") or []} for p in projects}
    matches, candidates = [], []
    for url, s in index.items():
        o = by_name.get(s.get("outlet"), {})
        for pid, tier, why in match(s, pks):
            if url in rejected.get(pid, ()):
                continue
            if tier == "possible" and url in included.get(pid, ()):
                tier, why = "included", why + " (you included it)"
            rec = {"project": pid, "permits": permits[pid], "url": url, "link": s.get("link", url),
                   "headline": s.get("headline", ""), "outlet": s.get("outlet", ""), "date": s.get("date", ""),
                   "tier": tier, "why": why}
            if s.get("image"):
                rec["image"] = s["image"]
            lead = is_lead(s, pk_by_id[pid])
            if lead is not None:
                rec["lead"] = lead
            if ROUNDUP.search((s.get("headline") or slug_words(s.get("link", ""))).lower()):
                rec["roundup"] = True
            if s.get("column"):
                rec["column"] = True
            if o.get("tv"):
                rec["tv"] = True
            if tier != "possible" or o.get("trusted"):
                if o.get("trusted") and tier == "possible":
                    rec["why"] += " (city release: always included)"
                matches.append(rec)
            else:
                rec["firstSeen"] = first_seen.get((pid, url), TODAY.isoformat())
                if rec["firstSeen"] >= (TODAY - timedelta(days=CANDIDATE_DAYS)).isoformat():
                    candidates.append(rec)
    key = lambda r: (r["project"], r.get("date") or "", r["url"])
    return sorted(matches, key=key), sorted(candidates, key=key)


def summary(matches, candidates, projects, log):
    """For the Actions run page: what would be published, and what would wait."""
    names = {p["id"]: p["name"] for p in projects}
    lines = ["## News links (dry run, #15)", "", *[f"- {x}" for x in log], ""]
    for title, rows in (("Would be included automatically", matches), ("Would wait for review in admin", candidates)):
        lines += [f"### {title} ({len(rows)})", "", "| Project | Story | Outlet | Date | Why |", "|---|---|---|---|---|"]
        for r in rows:
            head = (r["headline"] or r["url"]).replace("|", "/")
            lines.append(f"| {names.get(r['project'], r['project'])} | [{head}]({r['link']}) | {r['outlet']} | {r['date']} | {r['why']} |")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-archive", action="store_true")
    ap.add_argument("--rematch", action="store_true", help="no network: match the saved index again")
    args = ap.parse_args(argv)

    sources = load(SOURCES, None)
    data = load("projects.json", None)
    if not sources or not data:
        print("news.py: data/news-sources.json or projects.json is missing.", file=sys.stderr)
        return 1
    projects = data["projects"]
    index = load(INDEX, {})
    state = load(ARCHIVE, {})
    pks = project_keys(projects)
    known = {"names": {pk["name"].lower() for pk in pks if pk["name"]},
             "devs": {d.lower() for pk in pks for d in pk["devs"]},
             "streets": {st for pk in pks for st in pk["streets"] if not st[0].isdigit()}}
    log = []
    if not args.rematch:
        web = Web({d: o["spacing"] for o in sources["outlets"] if o.get("spacing") for d in o["domains"]})
        daily(web, sources, index, known, log)
        if not args.no_archive:
            archive_pass(web, sources, index, state, known, log)
        save(INDEX, index)
        save(ARCHIVE, state)
    matches, candidates = rematch(index, projects, sources, load(CANDIDATES, []))
    if not args.rematch and matches:
        image_pass(web, index, matches, sources, known, log)
        save(INDEX, index)
        matches, candidates = rematch(index, projects, sources, load(CANDIDATES, []))
    save(MATCHES, matches)
    save(CANDIDATES, candidates)
    disagree = news_check.conflicts(matches, index, projects, project_keys(projects), edits.kept_over_news(), TODAY)
    save(CONFLICTS, disagree)
    log.append(f"Where the news and the site disagree: {len(disagree)}")
    report = summary(matches, candidates, projects, log)
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
