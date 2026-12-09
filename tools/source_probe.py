"""Which outside data sources can GitHub's machines reach? (thread: automatic
data sources, Dec 2026). Asks each source once and prints the answer (also to
the run's Summary page). Changes nothing; never fails the run.

    python3 tools/source_probe.py
"""
import os
import urllib.request

AGENT = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
GIS = "https://services.spokanegis.org/arcgis/rest/services/Public/MapSpokane_WM_Dynamic/MapServer"
SOURCES = [
    ("City rental registry", GIS + "/115/query?where=1%3D1&returnCountOnly=true&f=json"),
    ("City water meters", GIS + "/16/query?where=1%3D1&returnCountOnly=true&f=json"),
    ("WSHFC board meetings page", "https://wshfc.org/about-us/commission-meetings-and-hearings"),
    ("WSHFC hearing notice PDF",
     "https://wshfc.org/sites/default/files/2026-11/20261210PublicHearingNoticeFicus.pdf"),
    ("WSHFC 9% allocation lists", "https://wshfc.org/multifamily-development/9-housing-credit/9-lihtc-allocation-lists"),
    ("HUD insured loans (Excel)", "https://www.hud.gov/sites/default/files/Housing/documents/FHA-BF90-RM-A.xlsx"),
    ("HUD tax credit database", "https://www.huduser.gov/lihtc/"),
    ("Spokane Housing Authority feed", "https://www.spokanehousing.org/news-events/press-releases/feed/"),
    ("Commerce feed", "https://www.commerce.wa.gov/feed/"),
    ("Commerce award list on Box", "https://deptofcommerce.box.com/s/jiqctqs8zfnvi6zb42nd5q7wwqr0n1xc"),
    ("City news releases", "https://my.spokanecity.org/news/releases/"),
    ("City Clerk records search", "https://publicdocs.spokanecity.org/cityclerkrecords/"),
    ("City document site (Gazette)",
     "https://static.spokanecity.org/documents/officialgazettes/2026/09/official-gazette-2026-09-02.pdf"),
    ("L&I prevailing wage (data.wa.gov)", "https://data.wa.gov/resource/t9je-9qwa.json?$limit=1"),
]


def ask(url):
    try:
        req = urllib.request.Request(url, headers=AGENT)
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read(2_000_000)
            return f"OK {r.status}, {len(body):,} bytes, {r.headers.get('Content-Type', '?')}", body[:120]
    except Exception as e:  # report every kind of failure, never stop
        return f"FAILED: {type(e).__name__}: {e}"[:200], b""


lines = ["## Source reachability", "", "| Source | Answer | Starts with |", "| --- | --- | --- |"]
for name, url in SOURCES:
    answer, head = ask(url)
    start = head.decode("utf-8", "replace").replace("|", "/").replace("\n", " ")[:60]
    lines.append(f"| [{name}]({url}) | {answer} | `{start}` |")
text = "\n".join(lines)
print(text)
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write(text + "\n")
