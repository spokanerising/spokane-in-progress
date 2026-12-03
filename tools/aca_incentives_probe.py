#!/usr/bin/env python3
"""Issue #139: read incentive applications from the Accela portal's
Development module ("Historic Preservation and MFTE"): record types
Incentives, MFTE Incentives, Parking to People. Changes nothing.

Opens the module's search page, lists its record types, then searches each
incentive type over a wide date range (ASP.NET postback with the page's own
hidden fields) and reads every results page. Writes aca-incentives.json and a
summary to the run's Summary page.
"""

import html as htmlmod
import http.cookiejar
import json
import os
import re
import urllib.parse
import urllib.request

BASE = "https://aca.spokanepermits.org/CitizenAccess/Cap/CapHome.aspx"
URL = BASE + "?ShowMyPermitList=N&module=Development&TabName=Development"
WANT = re.compile(r"incentive|mfte|parking|people|conver|tax", re.I)
START, END = "01/01/2015", "12/31/2026"

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
opener.addheaders = [("User-Agent", "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"),
                     ("Accept", "text/html,application/xhtml+xml"), ("Accept-Language", "en-US,en")]


ASYNC = os.environ.get("ACA_ASYNC", "1") == "1"


def fetch(url, data=None):
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, body)
    if data is not None and data.get("__ASYNCPOST"):
        req.add_header("X-MicrosoftAjax", "Delta=true")
        req.add_header("X-Requested-With", "XMLHttpRequest")
    with opener.open(req, timeout=90) as r:
        return r.read().decode("utf-8", "replace")


def hidden(page):
    out = {}
    for m in re.finditer(r'<input[^>]+type="hidden"[^>]*>', page):
        tag = m.group(0)
        n = re.search(r'name="([^"]+)"', tag)
        v = re.search(r'value="([^"]*)"', tag)
        if n:
            out[n.group(1)] = htmlmod.unescape(v.group(1)) if v else ""
    return out


def defaults(page):
    """Every select's selected (or first) value and every text input's value."""
    out = {}
    for m in re.finditer(r'<select[^>]+name="([^"]+)"[^>]*>(.*?)</select>', page, re.S):
        sel = re.search(r'<option[^>]*selected[^>]*value="([^"]*)"', m.group(2)) or re.search(r'<option[^>]*value="([^"]*)"', m.group(2))
        out[m.group(1)] = sel.group(1) if sel else ""
    for m in re.finditer(r'<input[^>]+type="text"[^>]*>', page):
        n = re.search(r'name="([^"]+)"', m.group(0)); v = re.search(r'value="([^"]*)"', m.group(0))
        if n:
            out[n.group(1)] = htmlmod.unescape(v.group(1)) if v else ""
    return out


def selects(page):
    out = {}
    for m in re.finditer(r'<select[^>]+name="([^"]+)"[^>]*>(.*?)</select>', page, re.S):
        opts = re.findall(r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)</option>', m.group(2))
        out[m.group(1)] = [(v, htmlmod.unescape(t).strip()) for v, t in opts]
    return out


def text(cell):
    cell = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", cell, flags=re.S | re.I)
    return re.sub(r"\s+", " ", htmlmod.unescape(re.sub(r"<[^>]+>", " ", cell))).strip()


def rows(page):
    """Results grid rows: list of cell-text lists, plus the header."""
    grid = re.search(r'<table[^>]+id="[^"]*(?:gdvPermitList|PermitList)[^"]*"[^>]*>(.*?)</table>\s*</div>', page, re.S) \
        or re.search(r'<table[^>]+class="[^"]*ACA_GridView[^"]*"[^>]*>(.*)', page, re.S)
    if not grid:
        return [], []
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", grid.group(1), re.S)
    head, out = [], []
    for tr in trs:
        ths = re.findall(r"<th[^>]*>(.*?)</th>", tr, re.S)
        if ths and not head:
            head = [text(t) for t in ths]
            continue
        tds = [text(t) for t in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len([t for t in tds if t]) >= 3 and re.search(r"\d", " ".join(tds)):
            out.append(tds)
    return head, out


def main():
    report = {"types": [], "fields": [], "searches": {}}
    import time
    for attempt in range(6):
        try:
            page = fetch(URL)
        except Exception as e:  # noqa: BLE001
            page = f"error {e}"
        if "ddlGSPermitType" in page:
            break
        report.setdefault("retries", []).append(text(page)[:300])
        time.sleep(20 + 20 * attempt)
    sel = selects(page)
    report["fields"] = sorted(n for n in re.findall(r'name="(ctl00\$PlaceHolderMain\$[^"]+)"', page))
    type_field = next((n for n in sel if re.search(r"PermitType|RecordType|ddlGSPermitType", n)), None)
    report["typeField"] = type_field
    types = sel.get(type_field, []) if type_field else []
    report["types"] = types
    start_f = next((n for n in report["fields"] if re.search(r"StartDate$", n)), None)
    end_f = next((n for n in report["fields"] if re.search(r"EndDate$", n)), None)
    report["buttons"] = re.findall(r'<a[^>]+id="[^"]*(?:btnNewSearch|btnSearch)[^"]*"[^>]*>', page)[:3]
    report["date_fields"] = [start_f, end_f] if False else None
    search_btn = next((n for n in re.findall(r"(ctl00\$PlaceHolderMain\$btnNewSearch)", page)), "ctl00$PlaceHolderMain$btnNewSearch")
    for value, label in types:
        if not value or not WANT.search(label):
            continue
        form = hidden(page)
        form.update(defaults(page))
        form.update({type_field: value, "__EVENTTARGET": search_btn, "__EVENTARGUMENT": ""})
        sm = re.search(r"PageRequestManager\._initialize\('([^']+)',\s*'[^']+',\s*\[([^\]]*)\]", page)
        if sm and ASYNC:
            panels = [x.strip("'t") for x in sm.group(2).split(",") if "updatePanel" in x or "UpdatePanel" in x]
            form[sm.group(1)] = (panels[0] if panels else "ctl00$PlaceHolderMain$updatePanel") + "|" + search_btn
            form["__ASYNCPOST"] = "true"
            report["scriptManager"] = [sm.group(1), sm.group(2)[:300]]
        if start_f:
            form[start_f] = START
        if end_f:
            form[end_f] = END
        res = fetch(URL, form)
        report.setdefault("debug", {})[label] = {
            "msgs": [text(m) for m in re.findall(r'<div[^>]+class="[^"]*(?:ACA_Message|ACA_Error|ACA_Notice)[^"]*"[^>]*>(.*?)</div>', res, re.S)][:5],
            "tables": re.findall(r'<table[^>]+id="([^"]+)"', res)[:30],
            "len": len(res), "head": text(res)[:600] if len(res) < 20000 else ""}
        head, got = rows(res)
        all_rows, seen_pages = list(got), 1
        # Pager: __doPostBack('...gdvPermitList','Page$N')
        while seen_pages < 40:
            nxt = re.search(r"__doPostBack\(&#39;([^&]+gdvPermitList[^&]*)&#39;,&#39;(Page\$%d)&#39;\)" % (seen_pages + 1), res) \
                or re.search(r"__doPostBack\('([^']+gdvPermitList[^']*)','(Page\$%d)'\)" % (seen_pages + 1), res)
            if not nxt:
                break
            form = hidden(res)
            form.update({"__EVENTTARGET": nxt.group(1), "__EVENTARGUMENT": nxt.group(2)})
            res = fetch(URL, form)
            _, more = rows(res)
            if not more:
                break
            all_rows += more
            seen_pages += 1
        count = re.search(r"Showing\s+[\d-]+\s+of\s+([\d,+]+)", text(res))
        report["searches"][label] = {"header": head, "rows": all_rows, "pages": seen_pages,
                                     "showing": count.group(1) if count else None,
                                     "sample": "" if all_rows else text(res)[:1500]}

    with open("aca-incentives.json", "w") as f:
        json.dump(report, f, indent=1)
    lines = ["# Accela Development module (#139)", "",
             f"Type field: `{report['typeField']}`", "",
             "Record types: " + "; ".join(t for _, t in report["types"]), ""]
    for label, s in report["searches"].items():
        lines += [f"## {label}: {len(s['rows'])} rows ({s['pages']} pages; site says {s['showing']})", "",
                  "Columns: " + " | ".join(s["header"]), ""]
        lines += ["- " + " | ".join(r) for r in s["rows"]]
        if s["sample"]:
            lines += ["", "No rows read. Page text: " + s["sample"]]
        lines.append("")
    lines += ["Retries: " + json.dumps(report.get("retries", []))[:1500], "Form fields: " + ", ".join(report["fields"][:120]), "", "Buttons: " + " || ".join(report.get("buttons", [])),
              "", "Debug: " + json.dumps(report.get("debug", {}))]
    out = "\n".join(lines)
    print(out)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(out + "\n")


if __name__ == "__main__":
    main()
