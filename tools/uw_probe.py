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
    """Tables are pictures in these PDFs, so read them with OCR (tesseract)."""
    for url in (FIXTURE, BASE + "/wp-content/uploads/sites/60/2026/11/Washington-Apartment-Market-Report-3rd-Quarter-2026.pdf"):
        open("/tmp/r.pdf", "wb").write(get(url, 120))
        print("FILE", url)
        print(subprocess.run(["pdfimages", "-list", "/tmp/r.pdf"], capture_output=True, text=True).stdout)
        text = subprocess.run(["pdftotext", "-layout", "/tmp/r.pdf", "-"], capture_output=True, text=True).stdout
        pages = [i + 1 for i, pg in enumerate(text.split("\f")) if "Table " in pg]
        print("PAGES with tables", pages)
        for pg in pages:
            subprocess.run(["pdftoppm", "-r", "300", "-gray", "-f", str(pg), "-l", str(pg), "-png", "/tmp/r.pdf", "/tmp/pg"])
        import glob
        for png in sorted(glob.glob("/tmp/pg*.png")):
            out = subprocess.run(["tesseract", png, "-", "--psm", "6"], capture_output=True, text=True).stdout
            print("=== OCR", png)
            for ln in out.splitlines():
                if ln.strip():
                    print("  |", ln)
        subprocess.run("rm -f /tmp/pg*.png", shell=True)


if __name__ == "__main__":
    main()
