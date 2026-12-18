"""sales.py (issue 336, step 3): county sales tidied into one row per home sale, new homes matched to
permits, Freddie Mac's rate from either file form, and the city's incomes, all offline."""
import io, os, sys, zipfile
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
import sales

ok = 0
def check(cond, msg):
    global ok
    assert cond, msg
    ok += 1

MS = lambda iso: int(__import__("datetime").datetime.fromisoformat(iso + "T12:00:00+00:00").timestamp() * 1000)  # noqa: E731
sq = lambda x, y, d=0.0001: {"rings": [[[x, y], [x + d, y], [x + d, y + d], [x, y + d], [x, y]]]}  # noqa: E731
def f(pin, deed, price, code, day, x=-117.4, y=47.66):
    return {"attributes": {"Parcel": pin, "excise_nbr": deed, "gross_sale_price": price, "prop_use_code": code, "document_date": MS(day)}, "geometry": sq(x, y)}

feats = [f("1.01", "A", 350000, "11", "2026-03-01"),
         f("1.01", "A", 350000, "11", "2026-03-01"),                       # listed twice: once
         f("2.01", "B", 1310000, "91", "2026-02-01"), f("2.02", "B", 1310000, "11", "2026-02-01"),   # one deed, two lots: bulk
         f("3.01", "C", 480000, "12", "2026-04-01"), f("4.01", "D", 290000, "14", "2026-05-01"),
         f("5.01", "E", 60000, "11", "2026-05-01"),                         # under $100,000
         f("6.01", "F", 2000000, "13", "2026-05-01"),                       # five or more homes: not a home sale
         f("7.01", "G", 400000, "11", "2025-01-01")]                        # before the window
excluded = {}
rows = sales.tidy(feats, "2025-12-01", excluded)
check(excluded["duplicate"] == 1 and excluded["bulk"] == 2 and excluded["belowFloor"] == 1
      and sum(excluded.values()) + len(rows) == len(feats), excluded)
check(not sales.tidy([feats[0], f("1.01", "A", 400000, "14", "2026-03-01"),
                      f("2", "", 300000, "11", "2026-03-01"), f("", "H", 300000, "11", "2026-03-01")],
                     "2025-12-01"), "conflicting or unidentified sales")
check(len(rows) == 3 and sorted(r[3] for r in rows) == ["c", "h", "s"], rows)
h = next(r for r in rows if r[3] == "h")
check(h[2] == 350000 and h[4] == "2026-03-01" and h[5] == "1.01" and abs(h[0] - -117.39995) < 1e-6 and abs(h[1] - 47.66005) < 1e-6, f"a house sale, placed at its lot: {h}")

projects = [{"units": 4, "parcels": ["1.01"], "permits": [{"opened": "2024-05-01"}], "lat": 47.70, "lng": -117.45},
            {"units": 2, "parcels": ["3.01"], "permits": [{"opened": "2019-05-01"}]}]            # permitted before 2021: not new
houses = [{"kind": "house", "filed": "2025-06-01", "lat": 47.66005, "lng": -117.38995},
          {"kind": "adu", "filed": "2025-06-01", "lat": 47.6, "lng": -117.5}]
parcels, points = sales.permitted(projects, houses)
check(parcels == {"1.01": "2024-05-01"} and len(points) == 2, (parcels, points))
near = [[-117.39, 47.66, 500000, "h", "2026-01-02", "9.01"], [-117.39, 47.6604, 300000, "h", "2026-01-02", "9.02"],
        [-117.39, 47.66, 500000, "h", "2025-05-01", "9.03"]]
matches = {}
marked = sales.mark_new(rows + near, parcels, points, matches)
check(matches == {"parcel": 1, "proximityOnly": 1, "unmatched": 4}, matches)
check(marked[len(rows)][5] == 0, "an adjacent permit is not a parcel match")
check([r[5] for r in marked] == [1, 0, 0, 0, 0, 0] and all(len(r) == 6 for r in marked),
      f"permit on the same parcel only: {[r[5] for r in marked]}")
check(round(sales.metres((-117.39, 47.66), (-117.39, 47.6604))) == 44, "distances in metres")

csv_text = "date,pmms30,pmms15\n12/03/2026,7.19,6.40\n12/10/2026,7.23,6.44\n,,\n"
check(sales.pmms_csv(csv_text) == (0.0723, "2026-12-10"), sales.pmms_csv(csv_text))
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("xl/worksheets/sheet1.xml", '<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
               '<row r="2"><c r="A2"><v>46359</v></c><c r="B2"><v>7.19</v></c></row><row r="3"><c r="A3"><v>46366</v></c><c r="B3" s="2"><v>7.23</v></c></row></sheetData></worksheet>')
check(sales.pmms_xlsx(buf.getvalue()) == (0.0723, "2026-12-10"), sales.pmms_xlsx(buf.getvalue()))
calls = []
def fake(url):
    calls.append(url)
    if url.endswith(".csv"):
        raise OSError("404")
    return buf.getvalue()
r = sales.mortgage_rate(fetch=fake)
check(r and r["rate"] == 0.0723 and r["url"].endswith(".xlsx") and len(calls) == 2, f"the CSV fails, the workbook answers: {r}")
check(sales.mortgage_rate(fetch=lambda u: (_ for _ in ()).throw(OSError("down"))) is None, "neither answers: None, and the old file stays")

names = [f"B19001_{i:03d}{s}" for i in range(1, 18) for s in ("E", "M")]
vals = ["99109", "2493"] + [str(v) for i in range(16) for v in (1000 + i, 100)]
def census(url):
    if "/2025/" in url:
        raise OSError("not released")
    return [names + ["state", "place"], vals + ["53", "67000"]]
inc = sales.incomes(fetch=census, year=2025)
check(inc["year"] == 2024 and inc["households"] == 99109 and len(inc["brackets"]) == 16 and inc["brackets"][0] == [0, 10000, 1000, 100]
      and inc["brackets"][-1] == [200000, None, 1015, 100], f"the newest release that answers: {inc['year']}")

# New homes' rents vs. all homes (B25111): the newest release that answers.
nn = [f"B25111_{i:03d}{s}" for i in (1, 2) for s in ("E", "M")]
def census2(url):
    if "/2025/" in url:
        raise OSError("not released")
    return [nn + ["state", "place"], ["1341", "59", "1779", "153", "53", "67000"]]
nr = sales.new_rents(fetch=census2, year=2025)
check(nr["year"] == 2024 and nr["all"] == 1341 and nr["new"] == 1779 and nr["newMoe"] == 153 and nr["table"] == "B25111", f"new-home rents: {nr}")
check(sales.new_rents(fetch=lambda u: (_ for _ in ()).throw(OSError("down"))) is None, "none answer: None, and the old figure stays")

# The yearly sales layers: found in the service list, or, when the list comes back bare, layer by layer.
LIST = {"layers": [{"id": 4, "name": "Sales", "parentLayerId": -1}, {"id": 20, "name": "2026", "parentLayerId": 4},
                   {"id": 19, "name": "2025", "parentLayerId": 4}, {"id": 18, "name": "2024", "parentLayerId": 4}, {"id": 2, "name": "Lots", "parentLayerId": -1}]}
real = sales.site_facts.get_json
try:
    sales.site_facts.get_json = lambda url, params=None, timeout=45: LIST
    check(sorted(sales.sales_layers({"2026", "2025"})) == [19, 20], "sales layers from the service list")
    def bare(url, params=None, timeout=45):
        tail = url.rsplit("/", 1)[-1]
        if not tail.isdigit():
            return {}
        one = {20: "2026", 19: "2025", 18: "2024"}.get(int(tail))
        if one is None:
            raise RuntimeError("Invalid layer")
        return {"type": "Feature Layer", "name": one, "parentLayer": {"id": 4, "name": "Sales"}}
    sales.site_facts.get_json = bare
    check(sorted(sales.sales_layers({"2026", "2025"})) == [19, 20], "a bare list: each layer asked for its name")
finally:
    sales.site_facts.get_json = real

print(f"test_sales: {ok} checks passed")
