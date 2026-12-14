"""One-time check (issue 336): can GitHub reach the UW apartment market reports,
and what do the Spokane County tables look like as text? Prints to the log.
Changes nothing; never fails the run. Delete after the parser lands.

    python3 tools/uw_probe.py
"""
import re
import subprocess
import urllib.request

UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
BASE = "https://wcrer.be.uw.edu"
FIXTURE = BASE + "/wp-content/uploads/sites/60/2026/02/Washington-Apartment-Market-Report-Q4-2025.pdf"


def get(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def main():
    pdfs = set()
    for page in ("/", "/apartment-market-report/", "/data-and-reports/", "/research/", "/reports/"):
        try:
            html = get(BASE + page).decode("utf-8", "replace")
            found = set(re.findall(r'href="([^"]+\.pdf)"', html, re.I))
            links = sorted(set(re.findall(r'href="(https://wcrer[^"#]+)"', html)))
            print(f"PAGE {page}: OK, {len(found)} pdf links, {len(links)} site links")
            for u in links:
                print("  LINK", u)
            pdfs |= found
        except Exception as e:  # noqa: BLE001
            print(f"PAGE {page}: FAILED {e}")
    for u in sorted(pdfs):
        print("PDF", u)
    apt = sorted(u for u in pdfs if "partment" in u)
    for url in [FIXTURE] + apt[-2:]:
        try:
            data = get(url, 120)
        except Exception as e:  # noqa: BLE001
            print(f"FETCH {url}: FAILED {e}")
            continue
        open("/tmp/r.pdf", "wb").write(data)
        text = subprocess.run(["pdftotext", "-layout", "/tmp/r.pdf", "-"], capture_output=True,
                              text=True).stdout
        print(f"FETCH {url}: {len(data)} bytes, {len(text)} chars of text")
        lines = text.splitlines()
        hits = [i for i, ln in enumerate(lines) if "Spokane" in ln]
        print(f"  'Spokane' on {len(hits)} lines")
        shown = set()
        for i in hits:
            for j in range(max(0, i - 6), min(len(lines), i + 30)):
                if j not in shown:
                    shown.add(j)
                    print(f"  {j:5d}| {lines[j]}")
        if url == FIXTURE:
            print("  ---- first 120 lines ----")
            for j, ln in enumerate(lines[:120]):
                print(f"  {j:5d}| {ln}")


if __name__ == "__main__":
    main()
