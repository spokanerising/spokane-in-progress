"""One-time probe for issue 324 step 3 (public charges): fetches each source
document from GitHub's machines and saves its text, so the parsers can be
written against the real layout. Temporary; removed before merge."""
import hashlib
import json
import os
import re
import subprocess
import urllib.request

OUT = "tools/charges-probe-out"
UA = {"User-Agent": "spokane-in-progress (projects.spokanerising.com)"}
os.makedirs(OUT, exist_ok=True)
log = []


def get(url, timeout=90):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            b = r.read()
            log.append(f"OK {len(b)} {r.status} {r.headers.get('Content-Type')} {url}")
            return b
    except Exception as e:  # noqa: BLE001
        log.append(f"FAIL {e!r} {url}")
        return None


def save(name, b):
    if b is None:
        return
    with open(os.path.join(OUT, name), "wb") as f:
        f.write(b)
    log.append(f"  sha256 {hashlib.sha256(b).hexdigest()} -> {name}")


def pdf(name, url, ocr_pages=()):
    b = get(url, 180)
    if not b:
        return
    p = os.path.join("/tmp", name + ".pdf")
    open(p, "wb").write(b)
    log.append(f"  sha256 {hashlib.sha256(b).hexdigest()} {name}.pdf")
    subprocess.run(["pdftotext", "-layout", p, os.path.join(OUT, name + ".txt")], check=False)
    for n in ocr_pages:
        subprocess.run(["pdftoppm", "-r", "300", "-f", str(n), "-l", str(n), "-png", p, f"/tmp/{name}-{n}"], check=False)
        pngs = sorted(x for x in os.listdir("/tmp") if x.startswith(f"{name}-{n}") and x.endswith(".png"))
        if pngs:
            subprocess.run(["tesseract", "/tmp/" + pngs[0], os.path.join(OUT, f"{name}-ocr-{n}"), "--psm", "6"], check=False)


def page(name, url):
    b = get(url)
    if b:
        t = re.sub(rb"<script.*?</script>|<style.*?</style>", b"", b, flags=re.S)
        save(name + ".html", t)
    return b


# 1 permit fee schedule
pdf("fee-schedule-2026", "https://static.spokanecity.org/documents/smc/attachments/development-fee-schedule-2026.pdf")
get("https://static.spokanecity.org/documents/smc/attachments/development-fee-schedule-2027.pdf")
# 2 impact fees
h = page("impact-fees", "https://my.spokanecity.org/business/commercial/impact-fees/")
pdf("impact-2026", "https://static.spokanecity.org/documents/business/commercial/impact-fees/appendix-a-2026-impact-fee-rate-schedules-effective-2026-01-01.pdf")
# 3 GFC
page("gfc", "https://my.spokanecity.org/publicworks/general-facilities-charges/")
# 4 county levy report
pdf("levy-2026", "https://www.spokanecounty.gov/ArchiveCenter/ViewFile/Item/8989", ocr_pages=(9, 11, 30))
page("county-archive", "https://www.spokanecounty.gov/Archive.aspx")
# 5 county GIS: anything about tax code areas
base = "https://gismo.spokanecounty.org/arcgis/rest/services"
root = get(base + "?f=json")
found = {}
if root:
    j = json.loads(root)
    folders = j.get("folders", [])
    services = list(j.get("services", []))
    for fo in folders:
        b = get(f"{base}/{fo}?f=json")
        if b:
            services += json.loads(b).get("services", [])
    found["services"] = [f"{s['name']} {s['type']}" for s in services]
    for s in services:
        if s["type"] != "MapServer":
            continue
        b = get(f"{base}/{s['name']}/MapServer?f=json", 30)
        if not b:
            continue
        try:
            layers = json.loads(b).get("layers", [])
        except ValueError:
            continue
        found[s["name"]] = [f"{x['id']} {x['name']}" for x in layers]
        for x in layers:
            if re.search(r"tax|tca|levy|district", x["name"], re.I) or (s["name"].endswith("SCOUTSimple") and x["id"] == 0):
                fb = get(f"{base}/{s['name']}/MapServer/{x['id']}?f=json", 30)
                if fb:
                    fj = json.loads(fb)
                    found[f"{s['name']}/{x['id']} fields"] = [f"{f['name']}:{f['type']}" for f in fj.get("fields") or []]
                    q = get(f"{base}/{s['name']}/MapServer/{x['id']}/query?where=1%3D1&outFields=*&returnGeometry=false&resultRecordCount=3&f=json", 30)
                    if q:
                        found[f"{s['name']}/{x['id']} sample"] = json.loads(q).get("features", [])[:3]
save("county-gis.json", json.dumps(found, indent=1).encode())
# 6 DOR sales tax
page("dor-rate-table", "https://dor.wa.gov/taxes-rates/sales-use-tax-rates/local-sales-use-tax/local-sales-use-tax-rate-table")
page("dor-url-interface", "https://dor.wa.gov/wa-sales-tax-rate-lookup-url-interface")
for u in ["https://webgis.dor.wa.gov/webapi/addressrates.aspx?output=xml&addr=808%20W%20Spokane%20Falls%20Blvd&city=Spokane&zip=99201",
          "https://webgis.dor.wa.gov/webapi/addressrates.aspx?output=text&addr=817%20S%20Perry%20St&city=Spokane&zip=99202"]:
    save("dor-addr-" + ("xml" if "xml" in u else "text") + ".txt", get(u))
# 7 REET
pdf("reet-local-may26", "https://dor.wa.gov/sites/default/files/2026-03/84-0013-May26_REET.pdf")
page("reet-state", "https://dor.wa.gov/about/statistics-reports/tax-manuals/tax-reference-manual/real-estate-excise-tax")
page("reet-rates", "https://dor.wa.gov/taxes-rates/other-taxes/real-estate-excise-tax")

open(os.path.join(OUT, "log.txt"), "w").write("\n".join(log) + "\n")
print("\n".join(log))
