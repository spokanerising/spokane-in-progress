"""charges.py (issue 324, step 3): the pro forma's fees and taxes read from the documents that set them.
- each parser reads the saved copy of its source (tests/fixtures/charges/), and refuses a layout it doesn't know
- each charge on the test lots matches a figure worked by hand from the source document
- an unchanged source changes nothing; a changed one is applied and flagged; a misread is held, last good kept
- the city's fee PDFs (which refuse scripts) are watched: a newer schedule is flagged, never silently used
- capacity.py gives each parcel its school district, which picks its levy rate."""
import json, os, shutil, sys, tempfile
from datetime import date
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F = os.path.join(REPO, "tests", "fixtures", "charges")
sys.path.insert(0, REPO)
os.chdir(REPO)
import charges as C
import capacity

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

raw = lambda f: open(os.path.join(F, f), "rb").read()
D = json.load(open(os.path.join(REPO, "data", "proforma.json")))

# ---- the parsers, on the real pages -------------------------------------------------------------------
_, gfc = C.parse_gfc(raw("gfc.html"))
check(gfc["water"]["2026"]['1"'] == 8688 and gfc["sewer"]["2026"]['1"'] == 12216 and gfc["water"]["2027"]['4"'] == 106584,
      "water and sewer charges by meter and year, each from its own table")
check(set(gfc["water"]["2026"]) == {'5/8"', '3/4"', '1"', '1.5"', '2"', '3"', '4"', '6"'}, "every metered size, none of the to-be-calculated ones")
_, st = C.parse_sales(raw("lsu.csv"), raw("lsu-page.html"))
check(st == {"from": "2026-10-01", "rate": 0.091}, f"Spokane's combined sales tax this quarter ({st})")
_, reet = C.parse_reet_state(raw("reet-page.html"))
check([r["from"] for r in reet] == ["2023-01-01", "2027-01-01"] and reet[1]["brackets"][0] == [551000, 0.011] and reet[1]["brackets"][3] == [None, 0.03],
      "both bracket tables, with the thresholds that reset Jan. 1, 2027")
_page = raw("reet-page.html").decode().replace("Sale price thresholds", "Sale price thresholds (a $5 fee applies)", 1)   # Dec. 2026: the live page names a $5 fee near the table
_, reet5 = C.parse_reet_state(_page.encode())
check(reet5 == reet, "a small fee near the brackets isn't read as a threshold")
check(C.reet_list_url(raw("reet-page.html")).endswith("/2026-03/84-0013-May26_REET.pdf"), "the newest local REET list, by upload folder")
_, loc = C.parse_reet_local(raw("reet-local.txt").decode())
check(loc == {"from": "2026-05-01", "rate": 0.005}, "Spokane (City), not the county or Spokane Valley")
lv = C.parse_levy(raw("scout-levy.html"))
check(lv["tca"] == "0010" and lv["sd"] == "81" and lv["year"] == 2026 and lv["rate"] == 0.010144 and lv["levies"] == 11,
      f"every levy on tax code area 0010 adds to the page's $10.14 per $1,000 ({lv})")
bad = raw("scout-levy.html").decode().replace(">0.7038<", ">0.9038<")
try:
    C.parse_levy(bad); check(False, "a misread levy must not add up")
except ValueError as e:
    check("page says" in str(e), "a row that doesn't add up to the page's total is refused")
for f, args in ((C.parse_gfc, (b"<p>Water rates</p>",)), (C.parse_sales, (b"a,b\n1,2", raw("lsu-page.html"))), (C.parse_reet_state, (b"<p>nothing</p>",))):
    try:
        f(*args); check(False, f"{f.__name__} accepted a page it doesn't know")
    except ValueError:
        check(True, "")

# ---- hand-worked charges on the test lots (817 S Perry: South impact-fee area, Spokane Public Schools) ----
# Permit, 2026 development fee schedule p. 2-3: a $1,200,000 job is $4,972 + $3 a $1,000 over $1,000,000 = $5,572;
# plan review 65% (multi-family over 2 units, p. 3) and technology 2.5% (p. 1) on top, then $65 processing + $119 review.
pf = D["permitFee"]
check(pf["table"] == [[0, 73, 13, 2000], [25000, 372, 10, 25000], [50000, 622, 7, 50000], [100000, 972, 5, 100000], [500000, 2972, 4, 500000], [1000000, 4972, 3, 1000000]]
      and pf["planReview"] == 0.65 and pf["tech"] == 0.025 and pf["flat"] == 65 + 119, "the permit table is the 2026 schedule's")
row = [r for r in pf["table"] if 1200000 > r[0]][-1]
fee = (row[1] + (1200000 - row[3]) / 1000 * row[2]) * 1.65 * 1.025 + 184
check(abs(fee - (5572 * 1.65 * 1.025 + 184)) < 0.01 and round(fee / 100) * 100 == 9600, f"permit on a $1.2M fourplex: $9,600 ({fee:.2f})")
# Impact fee, Appendix A 2026: multi-family 1-2 levels (ITE 220), South, $1,678.52 a home; 3-10 levels (221) $1,283.57.
check(D["trafficFeePerHome"]["areas"]["South"] == [1678.52, 1283.57] and round(4 * 1678.52, 2) == 6714.08, "impact fee, fourplex in the South area: $6,714.08")
check(D["trafficFeePerHome"]["areas"]["Downtown"] == [135.45, 103.58] and D["trafficFeePerHome"]["areas"]["Latah Valley"] == [4271.78, 3266.65], "Downtown and Latah rows too")
# Water and sewer, 2026: a 1" meter (up to 4 homes) is $8,688 + $12,216 = $20,904; 1.5" (12 homes) $17,376 + $24,434.
y, hk = C.hookups_from(gfc, D, date(2026, 12, 14))
check(y == "2026" and hk == D["hookups"] and hk[0] == [4, 20904] and hk[1] == [12, 41810], f"hookups are the 2026 charges by meter ({hk})")
check(C.hookups_from(gfc, D, date(2027, 2, 1))[1][0] == [4, 8882 + 12489], "in 2027 the 2027 column")
# Excise tax on a $450,000 home sold in 2026: 1.1% state + 0.5% Spokane = $7,200.
T = D["taxes"]
st26 = [r for r in T["reet"] if r["from"] <= "2026-12-14"][-1]["brackets"]
check(450000 * st26[0][1] + 450000 * T["reetLocal"] == 7200 and st26 == reet[0]["brackets"] and T["reet"][-1]["brackets"] == reet[1]["brackets"], "REET on $450,000: $7,200")
# Sales tax on a $1,000,000 contract built now: 9.1%.
check([r["rate"] for r in T["sales"] if r["from"] <= "2026-12-14"][-1] == st["rate"] and round(1e6 * st["rate"]) == 91000, "sales tax: $91,000 on $1M")
# Property tax on $1,000,000 of value in tax code area 0010: $10,144 a year.
check(D["defaults"]["tax"] == lv["rate"] and round(1e6 * D["defaults"]["tax"]) == 10144 and D["levy"]["rates"][0] == {"sd": "81", "tca": "0010", "rate": 0.010144},
      "property tax: $10,144 on $1M, Spokane Public Schools' rate")

# ---- the run: unchanged, changed, misread, failed ------------------------------------------------------
FEE_PAGE = b'<a href="//static.spokanecity.org/documents/smc/attachments/development-fee-schedule-2026.pdf">2026</a>'
PAGES = {C.GFC_URL: raw("gfc.html"), C.LSU_CSV: raw("lsu.csv"), C.LSU_PAGE: raw("lsu-page.html"), C.REET_PAGE: raw("reet-page.html"),
         C.DOR + "/sites/default/files/2026-03/84-0013-May26_REET.pdf": b"%PDF", C.SCOUT + "25014.2107": raw("scout-levy.html"),
         C.TIF_PAGE: raw("impact-fees.html"), C.FEE_PAGES[0]: FEE_PAGE, C.FEE_PAGES[1]: b""}
C.sample_parcels = lambda: {"?": ["25014.2107"]}
tmp = tempfile.mkdtemp()
C.PROFORMA, C.STATE = os.path.join(tmp, "proforma.json"), os.path.join(tmp, "charges.json")
shutil.copy(os.path.join(REPO, "data", "proforma.json"), C.PROFORMA)
before = open(C.PROFORMA).read()
C.comment = lambda flags, today: None

def go(pages=PAGES, today=date(2026, 12, 14)):
    def fetch(url, timeout=0):
        if url not in pages:
            raise OSError(f"no {url}")
        return pages[url]
    return C.run(today, fetch=fetch, pdftext=lambda b: raw("reet-local.txt").decode())

S, _ = go()
check(open(C.PROFORMA).read() == before, "every source matches what's saved: data/proforma.json is left byte for byte")
check(all(S["sources"][k]["status"] == "ok" for k in ("gfc", "salesTax", "reet", "reetLocal", "levy", "permits", "tif")) and S["flags"] == [],
      f"all sources read, nothing flagged ({ {k: v['status'] for k, v in S['sources'].items()} }, {S['flags']})")
check(all(len(S["sources"][k]["sha256"]) == 64 for k in S["sources"]), "each source is hashed")

# A new year's charges on the city's page: applied, listed, flagged; the rest of the file untouched.
changed = dict(PAGES, **{C.GFC_URL: raw("gfc.html").replace(b"$8,688", b"$9,100")})
S, Dn = go(changed)
check(Dn["hookups"][0] == [4, 9100 + 12216] and S["sources"]["gfc"]["status"] == "ok", "a changed charge is applied")
check(any("connection charges: updated" in f and "20904 -> 21316" in f for f in S["flags"]), f"and flagged with its diff ({S['flags']})")
after = open(C.PROFORMA).read()
check(after.replace("21316", "20904") == before, "only that number moved in data/proforma.json")
# A misread (a number tripled) is held: the last good table stays, the proposal is written down.
tripled = dict(PAGES, **{C.GFC_URL: raw("gfc.html").replace(b"$12,216", b"$36,648")})
S, Dn = go(tripled)
check(S["sources"]["gfc"]["status"] == "held" and Dn["hookups"][0] == [4, 21316] and "proposed" in S["sources"]["gfc"], "an implausible jump is held")
check(any("held for a person" in f for f in S["flags"]), "and flagged")
# A page the parser no longer follows: failed, last good kept.
gone = dict(PAGES, **{C.GFC_URL: b"<h2>Utility rates</h2>"})
S, Dn = go(gone)
check(S["sources"]["gfc"]["status"] == "failed" and Dn["hookups"][0] == [4, 21316] and S["sources"]["gfc"]["table"]["water"]["2026"]['1"'] == 9100, "a broken layout keeps the last good table")
# An unreachable source fails alone; the others still run.
down = {k: v for k, v in PAGES.items() if k != C.LSU_CSV}
S, _ = go(down)
check(S["sources"]["salesTax"]["status"] == "failed" and S["sources"]["levy"]["status"] == "ok", "one source down doesn't stop the rest")
# The city posts a 2027 impact fee schedule: flagged for a person (scripts can't read it), numbers unchanged.
newer = dict(PAGES, **{C.TIF_PAGE: raw("impact-fees.html") + b'<a href="//static.spokanecity.org/documents/business/commercial/impact-fees/appendix-a-2027-impact-fee-rate-schedules-effective-2027-01-01.pdf">2027</a>'})
S, Dn = go(newer)
check(S["sources"]["tif"]["status"] == "new-document" and any("appendix-a-2027" in f for f in S["flags"]) and Dn["trafficFeePerHome"] == D["trafficFeePerHome"],
      "a newer impact fee schedule is flagged, and the 2026 figures stand")
S, _ = go(newer)
check(not any("appendix-a-2027" in f for f in S["flags"]), "flagged once, not every month")
S, _ = go(today=date(2027, 2, 1))
check(S["sources"]["permits"]["status"] == "stale" and any("hasn't posted a newer schedule" in f for f in S["flags"]), "a new year with no new schedule says so")
# A second school district's parcel is added; Spokane Public Schools still sets the default. Start from Spokane
# Public Schools' row alone: the live file may already list other districts (the monthly refresh reads them).
P0 = json.load(open(C.PROFORMA))
P0["levy"]["rates"] = [r for r in P0["levy"]["rates"] if r["sd"] == "81"]
json.dump(P0, open(C.PROFORMA, "w"), indent=1)
mead = raw("scout-levy.html").decode().replace("SD081 Spokane", "SD354 Mead").replace(">0010<", ">0215<")
C.sample_parcels = lambda: {"81": ["25014.2107"], "354": ["36011.0001"]}
S, Dn = go(dict(PAGES, **{C.SCOUT + "36011.0001": mead.encode()}))
check([r["sd"] for r in Dn["levy"]["rates"]] == ["81", "354"] and Dn["levy"]["rates"][1]["tca"] == "0215" and Dn["defaults"]["tax"] == 0.010144,
      "a new district is added as it's read; the default stays Spokane Public Schools'")
json.loads(open(C.PROFORMA).read())
shutil.rmtree(tmp)

# ---- sales tax and REET dated lists ----
check(C.upsert_dated([{"from": "2025-04-01", "rate": 0.091}, {"from": "2027-01-01", "rate": 0.092}], {"from": "2026-10-01", "rate": 0.091})
      == [{"from": "2025-04-01", "rate": 0.091}, {"from": "2027-01-01", "rate": 0.092}], "a quarter at the same rate adds nothing")
check(C.upsert_dated([{"from": "2025-04-01", "rate": 0.091}], {"from": "2027-01-01", "rate": 0.093})[-1] == {"from": "2027-01-01", "rate": 0.093}, "a new rate gets its date")

# ---- capacity.py: each parcel's school district, by its centre ----
sq = lambda x0, y0, x1, y1: {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}
areas = [{"properties": {"DISTRCTNAME": "Spokane #81"}, "geometry": sq(-117.45, 47.60, -117.35, 47.70)},
         {"properties": {"DISTRCTNAME": "Mead #354"}, "geometry": sq(-117.45, 47.70, -117.35, 47.80)}]
lot = lambda lng, lat: {"ring": [capacity.to_m(lng, lat), capacity.to_m(lng + 0.0002, lat), capacity.to_m(lng + 0.0002, lat + 0.0002), capacity.to_m(lng, lat + 0.0002)]}
ps = [lot(-117.40, 47.65), lot(-117.40, 47.75), lot(-117.20, 47.65)]
capacity.school_districts(ps, None, fetch=lambda *a: areas)
check([p["sd"] for p in ps] == ["81", "354", None], f"district by the parcel's centre ({[p['sd'] for p in ps]})")
check("sd" in capacity.KEEP, "and the tiles keep it")

print(f"test_charges: {ok} checks passed")
