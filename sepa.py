#!/usr/bin/env python3
"""
SEPA environmental checklists (issue 156).

Two parts:

1. Links. The city lists every SEPA review's documents on one page
   (INDEX_URL). Scripts can read that page but not the PDFs on
   static.spokanecity.org, which refuse them (as with the weekly permit
   reports). Readers' browsers open them fine. So the build reads the page,
   finds each review's checklist by the SEPA record number in its address
   (b2606838sepa -> B2606838SEPA), and a project with that SEPA record gets
   a link to the city's copy. Nothing is downloaded. Standard library only;
   the page is cached in data/sepa-index.json for days the city is down.

2. Uploaded checklists. Checklists downloaded by hand and uploaded in /admin/
   land in sepa-checklists/ (named "<project id>--<city file name>.pdf" when
   a project was picked). `python3 sepa.py` reads each new one, from its text,
   its form fields (a fillable checklist keeps its answers there) or, for a
   scan, by OCR (tesseract), and saves what it found to
   data/sepa-checklists.json. The build (fill()) then fills a matched
   project's blank homes, stories, floor area and parking, and lists numbers
   that disagree with the map for /admin/ to decide. It never overwrites.

    python3 sepa.py          read new checklists in sepa-checklists/

Reading needs pdfplumber and pikepdf (requirements-build.txt); OCR needs the
tesseract and pdftoppm programs. Each is optional: a checklist that can't be
read yet is tried again on the next run.
"""

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from datetime import date
from html.parser import HTMLParser

INDEX_URL = "https://my.spokanecity.org/business/commercial/sepa/"
INDEX_CACHE = os.path.join("data", "sepa-index.json")
INBOX = "sepa-checklists"
EXTRACTS = os.path.join("data", "sepa-checklists.json")
REVIEW = os.path.join("data", "sepa-review.json")
READER_VERSION = 1          # bump to re-read every checklist after changing the parsing
AGENT = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
SOURCE = "SEPA environmental checklist"

TOKEN = re.compile(r"\bb(\d{6,8})sepa", re.I)
RECORD = re.compile(r"^B(\d{6,8})SEPA$", re.I)


# ---------------------------------------------------------------------------
# 1. The city's SEPA page: which reviews have a checklist, and where.
# ---------------------------------------------------------------------------

class _Links(HTMLParser):
    def __init__(self, base):
        super().__init__()
        self.base, self.links = base, []

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.links.append(urllib.request.urljoin(self.base, href))


def read_index(html, base=INDEX_URL):
    """{digits: {"checklist": url, "files": n}} from the SEPA page's links.
    A review's folder holds its notice, checklist and decision; the
    checklist is the PDF with "checklist" in its name."""
    parser = _Links(base)
    parser.feed(html)
    found = {}
    for url in parser.links:
        clean = url.split("#")[0]
        if not clean.lower().endswith(".pdf") or "/sepa/" not in clean.lower():
            continue
        m = TOKEN.search(clean.rsplit("/", 1)[-1]) or TOKEN.search(clean)
        if not m:
            continue
        item = found.setdefault(m.group(1), {"checklist": "", "files": 0})
        item["files"] += 1
        if "checklist" in clean.rsplit("/", 1)[-1].lower() and not item["checklist"]:
            item["checklist"] = clean
    return {k: v for k, v in found.items() if v["checklist"]}


def load_index(fetch=None, today=None):
    """Today's SEPA page, or the last good copy if the city is down."""
    today = today or date.today().isoformat()
    try:
        with open(INDEX_CACHE, encoding="utf-8") as handle:
            cached = json.load(handle)
    except (OSError, ValueError):
        cached = {"checked": "", "reviews": {}}
    try:
        html = (fetch or _fetch)(INDEX_URL)
        reviews = read_index(html)
        if not reviews and cached.get("reviews"):
            raise ValueError("the page listed no checklists")
        cached = {"checked": today, "reviews": reviews}
        with open(INDEX_CACHE, "w", encoding="utf-8") as handle:
            json.dump(cached, handle, indent=1, sort_keys=True)
        return cached["reviews"], ""
    except Exception as error:      # never stop the build over this
        note = (f"SEPA checklists: the city's SEPA page didn't load ({type(error).__name__}); "
                f"using the copy from {cached.get('checked') or 'never'}.")
        return cached.get("reviews") or {}, note


def _fetch(url):
    import net
    with net.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as res:
        return res.read().decode("utf-8", "replace")


def find(digits, reviews):
    """The review for a record's digits. The city's folder names sometimes
    drop a digit (b250976sepa for B2520976SEPA), so one missing digit
    matches too, if only one review fits."""
    if digits in reviews:
        return reviews[digits]
    hits = [v for k, v in reviews.items()
            if len(k) == len(digits) - 1 and any(digits[:i] + digits[i + 1:] == k for i in range(len(digits)))]
    return hits[0] if len(hits) == 1 else None


def link(projects, reviews):
    """Each project with a SEPA record on the city's page gets
    p["sepa"] = [{"record", "checklist"}]."""
    n = 0
    for p in projects:
        out = []
        for x in p.get("permits") or []:
            m = RECORD.match(x.get("id") or "")
            hit = m and find(m.group(1), reviews)
            if hit and not any(o["record"] == x["id"] for o in out):
                out.append({"record": x["id"].upper(), "checklist": hit["checklist"]})
        if out:
            p["sepa"] = out
            n += 1
        else:
            p.pop("sepa", None)
    return n


# ---------------------------------------------------------------------------
# 2. Reading an uploaded checklist.
#
# The state form's questions don't change, so each answer is the text
# between its question and the next one.
# ---------------------------------------------------------------------------

QUESTIONS = {
    "name": (r"Name of proposed project:?", [r"\b2\.\s*Applicant", r"\bApplicant:"]),
    "parcels": (r"Tax Parcel Number\(?s?\)?:?", [r"\b5\.\s*Date", r"Date checklist prepared"]),
    "description": (r"Give brief, complete description of your proposal.{0,400}?repeat those answers on this page\.?",
                    [r"\b1[23]\.\s*Location of the proposal", r"Location of the proposal:"]),
    "housing": (r"Approximately how many units would be provided, if any\?\s*Indicate whether high, middle, or\s*low-?\s*income\s*housing\.?",
                [r"\bb\.\s*Approximately how many units, if any, would be eliminated"]),
    "height": (r"What is the tallest height of any proposed structure\(s\).{0,120}?material\(s\) proposed\??",
               [r"\bb\.\s*What views"]),
    "parking": (r"How many additional parking spaces would the completed project or non-?\s*project proposal have\?\s*How\s*many would the project or proposal eliminate\??",
                [r"\b[cd]\.\s*Will the proposal require", r"\b[cd]\.\s*Are there any landmarks"]),
}
# A fillable checklist's field names are the questions' last words.
FORM_FIELDS = {
    "name": [r"^name of proposed project"],
    "parcels": [r"tax parcel"],
    "description": [r"aspects of your proposal you do not need to repeat those answers on this page \d+$"],
    "housing": [r"^income housing \d+$"],
    "height": [r"exterior building materials? proposed \d+$"],
    "parking": [r"how many would the project proposal eliminate", r"additional parking spaces"],
}
NUMBER_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())}


def tidy(text):
    text = (text or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"Evaluation for\s+Agency Use Only", " ", text, flags=re.I)
    text = re.sub(r"\b\d{1,2}\s+OF\s+\d{1,2}\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def answers_from_text(text):
    text = tidy(text)
    out = {}
    for key, (start, ends) in QUESTIONS.items():
        m = re.search(start, text, re.I | re.S)
        if not m:
            continue
        rest = text[m.end():]
        stop = min([e.start() for e in (re.search(x, rest, re.I) for x in ends) if e] + [min(len(rest), 1500)])
        answer = rest[:stop].strip(" :_")
        if answer:
            out[key] = answer
    return out


def answers_from_fields(fields):
    """fields: [(name, value)] in the form's order."""
    out = {}
    for key, patterns in FORM_FIELDS.items():
        values = [v for n, v in fields
                  if v and any(re.search(p, re.sub(r"\s+", " ", n.lower()).strip()) for p in patterns)]
        if values:
            out[key] = tidy(" ".join(values))
    return out


def _int(s):
    s = (s or "").lower().replace(",", "")
    return NUMBER_WORDS[s] if s in NUMBER_WORDS else (int(s) if s.isdigit() else None)


BEDS = r"(?:studios?|micro[- ]units?|(?:one|two|three|four|1|2|3|4)[- ]?(?:bed(?:room)?s?|br|bd))"


def parse(answers):
    """The numbers in a checklist's answers, each with the words it came from."""
    desc, housing = answers.get("description", ""), answers.get("housing", "")
    found, evidence = {}, {}

    # Homes: the Housing answer, else the description. A bedroom mix
    # ("28 one-bedroom and 7 two-bedroom") adds up.
    for where in (housing, desc):
        mix = re.findall(rf"\(?(\d{{1,4}})\)?\s+({BEDS})", where, re.I)
        if len(mix) >= 2:
            found["units"] = sum(int(n) for n, _ in mix)
            found["unitMix"] = ", ".join(f"{n} {re.sub(r'[- ]?bed(room)?s?$', '-bedroom', k.lower())}" for n, k in mix)
            evidence["units"] = where[:200]
            break
        m = re.search(r"(\d[\d,]{0,5})[- ](?:additional\s+|new\s+|total\s+)?(?:[a-z-]+\s+){0,3}?"
                      r"(?:housing\s+|dwelling\s+|residential\s+|apartment\s+|multi-?family\s+)?units?\b", where, re.I)
        if m and (_int(m.group(1)) or 0) >= 1:
            found["units"] = _int(m.group(1))
            evidence["units"] = where[max(0, m.start() - 40):m.end() + 60]
            break

    m = re.search(r"\b(\d{1,2}|" + "|".join(NUMBER_WORDS) + r")[- ]stor(?:y|ies)\b", desc, re.I)
    if m and _int(m.group(1)):
        found["stories"] = _int(m.group(1))
        evidence["stories"] = desc[max(0, m.start() - 40):m.end() + 40]

    m = re.search(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d{4,7})\s*(?:sf\b|s\.f\.|sq\.?\s*f(?:ee)?t\.?|square[- ]f(?:ee|oo)t)", desc, re.I)
    if m and _int(m.group(1)) and _int(m.group(1)) >= 1000:
        found["sqft"] = _int(m.group(1))
        evidence["sqft"] = desc[max(0, m.start() - 40):m.end() + 40]

    park = answers.get("parking", "")
    m = re.search(r"(\d{1,4})\s+(?:additional\s+|new\s+|on-?site\s+|surface\s+|total\s+)?(?:parking\s+)?(?:spaces|stalls)\b", park, re.I)
    if m:
        found["parking"] = int(m.group(1))
        evidence["parking"] = park[max(0, m.start() - 40):m.end() + 60]

    height = answers.get("height", "")
    if height and not re.search(r"allow|permit|maximum|max\b|code", height, re.I):
        m = re.search(r"(\d{2,3})\s*(?:ft\b|feet|foot|')", height, re.I)
        if m:
            found["heightFt"] = int(m.group(1))
            evidence["heightFt"] = height[:120]

    parcels = sorted(set(re.findall(r"\b\d{5}\.\d{4}\b", answers.get("parcels", "") + " " + desc)))
    if parcels:
        found["parcels"] = parcels
    name = re.sub(r"\s+", " ", answers.get("name", "")).strip(" .:_")
    if name and len(name) <= 120:
        found["name"] = name
    found["evidence"] = evidence
    return found


def _pdf_text(path):
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        return "\n".join((page.extract_text() or "") for page in pdf.pages)


def _pdf_fields(path):
    import pikepdf
    out = []
    with pikepdf.open(path) as pdf:
        form = pdf.Root.get("/AcroForm")
        if not form:
            return out

        def walk(field, prefix=""):
            name = str(field.get("/T", "")) or prefix
            if "/Kids" in field and not field.get("/V"):
                for kid in field.Kids:
                    walk(kid, name)
                return
            value = field.get("/V")
            if value is not None and str(value) not in ("", "/Off"):
                out.append((name, str(value)))
        for f in form.get("/Fields", []):
            walk(f)
    return out


def _ocr(path):
    if not (shutil.which("tesseract") and shutil.which("pdftoppm")):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", "200", "-l", "24", "-png", path, os.path.join(tmp, "p")],
                       check=True, capture_output=True, timeout=600)
        parts = []
        for img in sorted(glob.glob(os.path.join(tmp, "p*.png"))):
            got = subprocess.run(["tesseract", img, "-", "--psm", "4"], capture_output=True, text=True, timeout=120)
            parts.append(got.stdout)
        return "\n".join(parts)


def read_checklist(path):
    """{"method", numbers..., "evidence"} for one PDF, or raises."""
    text = ""
    try:
        text = _pdf_text(path)
    except Exception:
        pass
    fields = []
    try:
        fields = _pdf_fields(path)
    except Exception:
        pass
    if len(fields) >= 20:
        answers, method = answers_from_fields(fields), "form"
        for k, v in answers_from_text(text).items():   # anything typed outside the boxes
            answers.setdefault(k, v)
    elif len(tidy(text)) >= 2000:
        answers, method = answers_from_text(text), "text"
    else:
        scanned = _ocr(path)
        if scanned is None:
            raise RuntimeError("it's a scan and OCR isn't available here")
        answers, method = answers_from_text(scanned), "ocr"
    found = parse(answers)
    found["method"] = method
    return found


def project_hint(filename):
    """The project id an /admin/ upload was filed under, if any."""
    stem = os.path.basename(filename)
    return stem.split("--", 1)[0] if "--" in stem else ""


def read_all(inbox=INBOX, out=EXTRACTS, reader=read_checklist):
    try:
        with open(out, encoding="utf-8") as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        saved = {}
    files = sorted(glob.glob(os.path.join(inbox, "*.pdf")))
    result, new = {}, 0
    for path in files:
        name = os.path.basename(path)
        with open(path, "rb") as handle:
            sha = hashlib.sha256(handle.read()).hexdigest()[:16]
        old = saved.get(name)
        if old and old.get("sha") == sha and old.get("version") == READER_VERSION and not old.get("error"):
            result[name] = old
            continue
        try:
            found = reader(path)
            new += 1
        except Exception as error:
            found = {"error": f"couldn't be read yet ({error})"}
        m = TOKEN.search(name)
        found.update(sha=sha, version=READER_VERSION, read=date.today().isoformat(),
                     record=f"B{m.group(1)}SEPA" if m else "", project=project_hint(name))
        result[name] = found
        print(f"{name}: {found.get('method', 'not read')} "
              + ", ".join(f"{k} {found[k]}" for k in ("units", "stories", "sqft", "parking", "heightFt") if k in found))
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=1, sort_keys=True, ensure_ascii=False)
    print(f"SEPA checklists: {len(files)} in {inbox}/, {new} read today.")
    return result


# ---------------------------------------------------------------------------
# 3. In the build: fill blanks, list disagreements.
# ---------------------------------------------------------------------------

# key in the extract -> (project key, field label, field text)
FIELDS = [
    ("units", "units", "Housing units", lambda v: f"{v:,}"),
    ("stories", "stories", "Stories", lambda v: str(v)),
    ("sqft", "sqft", "Floor area", lambda v: f"{v:,} sq ft"),
    ("parking", "parking", "Parking stalls", lambda v: f"{v:,}"),
]
FIELD_ORDER = ["Stage", "Building type", "Housing units", "Stories", "Floor area", "Parking stalls"]


def load_extracts(path=EXTRACTS):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def match(item, projects):
    """The project a checklist belongs to: the one it was uploaded for, else
    the one with its SEPA record, else the one on its parcel."""
    by_id = {p["id"]: p for p in projects}
    if item.get("project") in by_id:
        return by_id[item["project"]]
    rec = (item.get("record") or "").upper()
    if rec:
        hits = [p for p in projects if any((x.get("id") or "").upper() == rec for x in p.get("permits") or [])
                or rec in (p.get("permitNumbers") or [])]
        if len(hits) == 1:
            return hits[0]
    parcels = set(item.get("parcels") or [])
    if parcels:
        hits = [p for p in projects if parcels & ({p.get("parcelId")} | set(p.get("parcels") or []))]
        if len(hits) == 1:
            return hits[0]
    return None


def value_of(p, label):
    f = next((f for f in p.get("fields") or [] if f.get("label") == label), None)
    if not f:
        return None
    digits = re.sub(r"[^\d]", "", str(f.get("value") or ""))
    return int(digits) if digits else None


def _set_field(p, label, text):
    fields = p.setdefault("fields", [])
    for f in fields:
        if f.get("label") == label:
            f.update(value=text, source=SOURCE)
            return
    rank = FIELD_ORDER.index(label)
    at = next((i for i, f in enumerate(fields)
               if f.get("label") in FIELD_ORDER and FIELD_ORDER.index(f["label"]) > rank)
              or f.get("label") not in FIELD_ORDER, len(fields))
    fields.insert(at, {"label": label, "value": text, "kind": "text", "source": SOURCE})


def fill(projects, extracts):
    """Blank fields only. Returns (filled count, warnings)."""
    filled, notes = 0, []
    for name, item in sorted(extracts.items()):
        if item.get("error"):
            notes.append(f"SEPA checklist {name} {item['error']}.")
            continue
        p = match(item, projects)
        if not p:
            continue
        p.setdefault("sepaFiles", []).append(name)
        for key, pkey, label, fmt in FIELDS:
            v = item.get(key)
            if not v or (key == "units" and v < 2):
                continue
            current = p.get("units") if key == "units" else value_of(p, label)
            if current is not None:
                continue
            if key == "units":
                p["units"], p["unitsSource"] = v, SOURCE
            elif key == "stories":
                p["stories"] = v
            _set_field(p, label, fmt(v))
            filled += 1
    return filled, notes


def review(projects, extracts, path=REVIEW, kept=()):
    """For /admin/: every uploaded checklist, its project, and each number
    that disagrees with what the map now shows (after your edits). kept:
    {(project, field, checklist number)} where you kept the map's number."""
    rows = []
    for name, item in sorted(extracts.items(), key=lambda kv: kv[1].get("read", ""), reverse=True):
        p = None if item.get("error") else match(item, projects)
        row = {"file": name, "read": item.get("read", ""), "method": item.get("method", ""),
               "error": item.get("error", ""), "record": item.get("record", ""),
               "project": p["id"] if p else "", "name": p["name"] if p else (item.get("name") or ""),
               "found": {k: item[k] for k, *_ in FIELDS if item.get(k)},
               "unitMix": item.get("unitMix", ""), "heightFt": item.get("heightFt"),
               "evidence": item.get("evidence", {}), "differs": []}
        if p:
            for key, pkey, label, fmt in FIELDS:
                v = item.get(key)
                current = p.get("units") if key == "units" else value_of(p, label)
                if v and current is not None and current != v and (p["id"], pkey, v) not in kept:
                    row["differs"].append({"key": pkey, "label": label, "map": current, "checklist": v})
        rows.append(row)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(rows, handle, indent=1, ensure_ascii=False)
    return rows


if __name__ == "__main__":
    read_all()
