#!/usr/bin/env python3
"""Issue #139: read incentive applications from the Accela portal's
Development module with a headless browser. Record types: Incentives,
MFTE Incentives, Parking to People. Changes nothing.

For each type: pick it, set a wide date range, search, read every results
page. Then open each record's detail page for its description, address and
status. Writes aca-incentives.json and a summary to the run's Summary page.
"""

import json
import os
import re

from playwright.sync_api import sync_playwright

URL = ("https://aca.spokanepermits.org/CitizenAccess/Cap/CapHome.aspx"
       "?ShowMyPermitList=N&module=Development&TabName=Development")
TYPES = ["Incentives", "MFTE Incentives", "Parking to People"]
P = "#ctl00_PlaceHolderMain_"


def grid(page):
    table = page.locator("table[id$='gdvPermitList']")
    if not table.count():
        return [], []
    head = [t.strip() for t in table.locator("tr.ACA_TabRow_Header th, tr th").all_inner_texts()]
    out = []
    for tr in table.locator("tr").all()[1:]:
        cells = [re.sub(r"\s+", " ", c).strip() for c in tr.locator("td").all_inner_texts()]
        link = tr.locator("a[href*='CapDetail']")
        href = link.first.get_attribute("href") if link.count() else ""
        if len([c for c in cells if c]) >= 3:
            out.append({"cells": cells, "href": href})
    return head, out


def main():
    report = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36")
        for kind in TYPES:
            entry = report[kind] = {"rows": [], "head": [], "error": ""}
            try:
                for attempt in range(4):
                    page.goto(URL, wait_until="networkidle", timeout=90000)
                    if page.locator(P + "generalSearchForm_ddlGSPermitType").count():
                        break
                    entry.setdefault("seen", []).append(page.url + " :: " + page.title() + " :: "
                                                        + re.sub(r"\s+", " ", page.locator("body").inner_text())[:400])
                    page.wait_for_timeout(15000 * (attempt + 1))
                page.select_option(P + "generalSearchForm_ddlGSPermitType", label=kind)
                page.wait_for_load_state("networkidle")
                for f, v in (("generalSearchForm_txtGSStartDate", "01/01/2015"), ("generalSearchForm_txtGSEndDate", "12/31/2026")):
                    box = page.locator(P + f)
                    box.click()
                    box.fill(v)
                page.click(P + "btnNewSearch")
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(2500)
                head, rows = grid(page)
                entry["head"] = head
                entry["rows"] += rows
                # A single match opens the record itself.
                if not rows and "CapDetail" in page.url:
                    entry["rows"].append({"cells": [page.title()], "href": page.url})
                for n in range(2, 40):
                    nxt = page.locator(f"table[id$='gdvPermitList'] a:text-is('{n}'), table[id$='gdvPermitList'] a:text-is('Next >')")
                    if not nxt.count():
                        break
                    nxt.first.click()
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(1500)
                    _, more = grid(page)
                    if not more:
                        break
                    entry["rows"] += more
                entry["message"] = (page.locator(".ACA_Message, .ACA_Error, .ACA_Notice").all_inner_texts() or [""])[:3]
            except Exception as e:  # noqa: BLE001
                entry["error"] = f"{type(e).__name__}: {e}"[:400]
                try:
                    page.screenshot(path=f"aca-{kind.replace(' ', '-')}.png", full_page=True)
                except Exception:  # noqa: BLE001
                    pass
        # Detail pages: description, address, status, project name.
        for kind, entry in report.items():
            for row in entry["rows"][:120]:
                href = row.get("href") or ""
                if not href:
                    continue
                url = href if href.startswith("http") else "https://aca.spokanepermits.org" + href
                row["url"] = url
                try:
                    page.goto(url, wait_until="networkidle", timeout=60000)
                    body = page.locator("#divRecordDetail, .ACA_Page, body").first.inner_text()
                    row["detail"] = re.sub(r"\s+", " ", body)[:1500]
                except Exception as e:  # noqa: BLE001
                    row["detail"] = f"error {e}"[:200]
        browser.close()

    with open("aca-incentives.json", "w") as f:
        json.dump(report, f, indent=1)
    lines = ["# Accela Development module, browser (#139)", ""]
    for kind, e in report.items():
        lines += [f"Seen instead of the form: {e.get('seen')}"]
        lines += [f"## {kind}: {len(e['rows'])} records" + (f" (error: {e['error']})" if e["error"] else ""), "",
                  "Columns: " + " | ".join(e["head"]), "Message: " + " / ".join(e.get("message") or []), ""]
        for r in e["rows"]:
            lines.append("- " + " | ".join(r["cells"]))
            if r.get("detail"):
                lines.append("    - detail: " + r["detail"][:900])
        lines.append("")
    out = "\n".join(lines)
    print(out)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(out + "\n")


if __name__ == "__main__":
    main()
