"""Issue 156, step 1 (test only): can a GitHub runner reach the city's SEPA
pages and PDFs, and can the Environmental Checklist be read? Changes nothing.
Writes sepa-probe.json and a Summary table."""
import io, json, os, re, sys, urllib.request, urllib.parse
from html.parser import HTMLParser

UA = "SpokaneInProgress/1.0 (+https://projects.spokanerising.com; spokanerising@gmail.com)"
START = ["https://my.spokanecity.org/business/commercial/sepa/"]
out = {"pages": [], "pdfs": []}

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read()
    except Exception as e:
        return 0, repr(e)[:120], b""

class Links(HTMLParser):
    def __init__(s, base): super().__init__(); s.base, s.links = base, []
    def handle_starttag(s, tag, a):
        h = dict(a).get("href")
        if tag == "a" and h: s.links.append(urllib.parse.urljoin(s.base, h))

seen, queue, pdfs = set(), list(START), []
while queue and len(seen) < 25:
    u = queue.pop(0)
    if u in seen: continue
    seen.add(u)
    code, ctype, body = get(u)
    text = body.decode("utf-8", "replace")
    blocked = bool(re.search(r"incapsula|incident_id|captcha|access denied|cf-chl", text, re.I))
    p = Links(u); p.feed(text)
    out["pages"].append({"url": u, "status": code, "type": ctype, "bytes": len(body), "blocked_marker": blocked, "links": len(p.links)})
    for l in p.links:
        l = l.split("#")[0]
        if l.lower().endswith(".pdf") and l not in pdfs: pdfs.append(l)
        elif "my.spokanecity.org/business/commercial/sepa/" in l and l not in seen and len(l) < 200: queue.append(l)

def score(l):  # checklists first, then notices
    l = l.lower(); return (0 if "checklist" in l else 1 if "notice" in l else 2)
pdfs.sort(key=score)
out["pdf_links_found"] = len(pdfs)

try:
    import pypdf
except ImportError:
    pypdf = None
KEYS = re.compile(r"unit|height|stor|park|square|sq\.? ?ft|proponent|applicant|contact|name", re.I)
for l in pdfs[:12]:
    code, ctype, body = get(l)
    rec = {"url": l, "status": code, "type": ctype, "bytes": len(body), "is_pdf": body[:4] == b"%PDF"}
    if rec["is_pdf"] and pypdf:
        try:
            r = pypdf.PdfReader(io.BytesIO(body))
            f = r.get_fields() or {}
            filled = {k: str(v.get("/V"))[:80] for k, v in f.items() if v.get("/V") not in (None, "", "/Off")}
            rec.update(pages=len(r.pages), form_fields=len(f), filled_fields=len(filled),
                       sample_fields={k: v for k, v in filled.items() if KEYS.search(k)} or dict(list(filled.items())[:8]),
                       text_chars_p1=len((r.pages[0].extract_text() or "").strip()),
                       text_sample=re.sub(r"\s+", " ", (r.pages[0].extract_text() or ""))[:300])
        except Exception as e:
            rec["read_error"] = repr(e)[:200]
    out["pdfs"].append(rec)

json.dump(out, open("sepa-probe.json", "w"), indent=1)
lines = ["## SEPA probe (#156)", "", f"Pages fetched: {len(out['pages'])} · PDF links found: {len(pdfs)}", "",
         "| page | status | bytes | blocked? |", "|---|---|---|---|"]
lines += [f"| {p['url'][-70:]} | {p['status']} | {p['bytes']} | {p['blocked_marker']} |" for p in out["pages"]]
lines += ["", "| pdf | status | real PDF | fields (filled) | text chars p1 |", "|---|---|---|---|---|"]
lines += [f"| {d['url'][-70:]} | {d['status']} | {d['is_pdf']} | {d.get('form_fields','-')} ({d.get('filled_fields','-')}) | {d.get('text_chars_p1','-')} |" for d in out["pdfs"]]
s = "\n".join(lines); print(s); print(json.dumps(out["pdfs"], indent=1)[:6000])
if os.environ.get("GITHUB_STEP_SUMMARY"): open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(s + "\n")
