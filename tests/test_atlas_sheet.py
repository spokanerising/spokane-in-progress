"""The Atlas spreadsheet (issue 396, PR 4). On 817 S Perry St, for walk-ups to rent and townhomes for sale, at 1280 and 390 px:
- Guided | Spreadsheet switches views; the spreadsheet lists every input in the card's seven sections, and How it works
  out ends on the same total cost, profit and profit on cost as the engine (and the answer bar);
- a figure typed or a choice picked there is the reader's own and moves the answer; Guided goes back to the card;
- the Excel download is a real .xlsx: every formula, worked out from its inputs, gives the figure stored beside it,
  those figures are the engine's, and changing the building cost on the Inputs sheet moves construction and profit;
- the CSV download carries the same inputs and lines; at 390 px nothing scrolls sideways."""
import csv, io, os, re, sys, zipfile
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atlas_site import site, recs, READY, wire, SITE
from playwright.sync_api import sync_playwright

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
def read_xlsx(path):   # {sheet: {ref: (value, formula)}}
    z = zipfile.ZipFile(path)
    check(z.testzip() is None, "the .xlsx is a sound zip")
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    names = [s.get("name") for s in wb.find("m:sheets", NS)]
    out = {}
    for i, name in enumerate(names, 1):
        cells = {}
        for c in ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml")).iter(f"{{{NS['m']}}}c"):
            f, v, t = c.find("m:f", NS), c.find("m:v", NS), c.find("m:is/m:t", NS)
            cells[c.get("r")] = (t.text if t is not None else float(v.text) if v is not None else None, f.text if f is not None else None)
        out[name] = cells
    return out

def evaluate(book, sheet, ref, over=None, seen=None):   # a cell's value, working out formulas (+ - * / and brackets)
    over = over or {}
    if (sheet, ref) in over:
        return over[(sheet, ref)]
    v, f = book[sheet][ref]
    if not f:
        return v
    tk = re.findall(r"Inputs!C\d+|[A-Z]\d+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[-+*/()]", f)
    i = 0
    def atom():
        nonlocal i
        t = tk[i]; i += 1
        if t == "(":
            x = add(); i += 1; return x
        if t == "-":
            return -atom()
        if t.startswith("Inputs!"):
            return evaluate(book, "Inputs", t[7:], over)
        if t[0].isalpha():
            return evaluate(book, sheet, t, over)
        return float(t)
    def mul():
        nonlocal i
        x = atom()
        while i < len(tk) and tk[i] in "*/":
            op = tk[i]; i += 1; y = atom(); x = x * y if op == "*" else x / y
        return x
    def add():
        nonlocal i
        x = mul()
        while i < len(tk) and tk[i] in "+-":
            op = tk[i]; i += 1; y = mul(); x = x + y if op == "+" else x - y
        return x
    return add()

q = recs["b2318"]["ring"][0]
with sync_playwright() as p:
    b = p.chromium.launch()
    for width in (1280, 390):
        pg = b.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        wire(pg, site, simple=True)
        pg.goto(SITE + f"/atlas.html?lot=b2318&ll={q[0]},{q[1]}")
        pg.wait_for_function(READY, timeout=30000)
        pg.wait_for_selector(".pf__tabs [data-tab=p]")
        pg.click(".pf__tabs [data-tab=p]")
        for design, ten in (("walk", "rent"), ("town", "sell")):
            label = f"{width}px, {design} to {ten}"
            pg.click(f".pf__chip[data-type={design}]")
            pg.click(f"[data-ten={ten}]")
            pg.click("[data-sheet=a]")
            pg.wait_for_selector(".pf__ss")
            check(pg.get_attribute("[data-sheet=a]", "aria-pressed") == "true" and pg.locator(".pf__bar").count() == 1, f"{label}: Spreadsheet is pressed, the answer bar stays")
            secs = pg.evaluate("[...document.querySelectorAll('details[data-ssec]')].map(d => [d.dataset.ssec, d.open, d.querySelectorAll('input, select').length])")
            check([s[0] for s in secs] == list("bpicnms") and all(s[1] and s[2] for s in secs), f"{label}: seven sections, open, each with its inputs: {secs}")
            n = pg.locator(".pf__ss input, .pf__ss select").count()
            check(f"Inputs, all {pg.locator('.pf__sst tr:not(.pf__ssg)').count()}" in pg.text_content(".pf__ssin h3") and n >= 40, f"{label}: {n} inputs, counted in the heading")
            check(pg.locator(".pf__ss input:visible, .pf__ss select:visible").count() == n, f"{label}: every input is on screen, none hidden in a fold")
            m = pg.evaluate("(() => { const m = ProForma._state().model(); return { tdc: m.tdc, profit: m.profit, margin: m.margin, worth: m.worth }; })()")
            line = lambda k: pg.text_content(f"[data-line={k}] td").strip()
            money = lambda v: ("−" if v < 0 else "") + f"${round(abs(v) / 1000) * 1000:,.0f}"
            check(line("total") == money(m["tdc"]) and line("profit") == money(m["profit"]) and line("worth") == money(m["worth"]), f"{label}: How it works out ends on the engine's cost, worth and profit ({line('total')}, {line('profit')})")
            pct = f"{m['margin'] * 100:.1f}%".replace("-", "−")
            check(line("margin") == pct and pct in pg.text_content(".pf__barl"), f"{label}: profit on cost {pct}, the same as the bar")
            if width == 390:
                over = pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                check(over <= 1, f"{label}: the spreadsheet scrolls sideways by {over}px")
            # Excel: formulas that work out to their stored figures, the engine's, and follow the inputs
            with pg.expect_download() as dl:
                pg.click("[data-xlsx]")
            check(dl.value.suggested_filename == "atlas-b2318-spreadsheet.xlsx", f"{label}: Excel file name")
            book = read_xlsx(dl.value.path())
            out, ins = book["How it works out"], book["Inputs"]
            rows = {out[f"A{r}"][0]: f"B{r}" for r in range(1, 80) if f"A{r}" in out and f"B{r}" in out}
            forms = [r for r, (v, f) in out.items() if f]
            for r in forms:
                got, want = evaluate(book, "How it works out", r), out[r][0]
                check(abs(got - want) <= 1e-6 * max(1, abs(want)), f"{label}: {r} ={out[r][1]} works out to {got}, stored {want}")
            total, profit, margin = (out[rows[k]][0] for k in ("Total cost", "Profit", "Profit on cost"))
            check(abs(total - m["tdc"]) < 1 and abs(profit - m["profit"]) < 1 and abs(margin - m["margin"]) < 1e-9, f"{label}: the file's total, profit and margin are the engine's")
            check(len(forms) >= 8 and "Inputs!C" in out[rows["Construction"]][1], f"{label}: {len(forms)} live formulas; construction follows the inputs")
            cost = next(r for r, (v, f) in ins.items() if r.startswith("B") and v == "Building cost")
            c = "C" + cost[1:]
            more = {("Inputs", c): ins[c][0] * 1.1}
            b0, b1 = out[rows["Construction"]][0], evaluate(book, "How it works out", rows["Construction"], more)
            check(abs(b1 - b0 * 1.1) < 1 and evaluate(book, "How it works out", rows["Profit"], more) < profit - b0 * 0.1, f"{label}: 10% more building cost on the Inputs sheet adds 10% to construction and takes more than that from profit")
            # CSV: the same inputs and lines
            with pg.expect_download() as dl:
                pg.click("[data-csv-sheet]")
            data = list(csv.reader(io.StringIO(open(dl.value.path(), encoding="utf-8").read())))
            check(data[0] == ["Section", "Number", "Value", "Units", "Where it comes from"] and len([r for r in data if len(r) == 5]) - 1 == n, f"{label}: the CSV has every input ({n})")
            check(["Profit on cost", f"{m['margin'] * 100:.1f}%", "profit ÷ total cost"] in data, f"{label}: the CSV ends on profit on cost")
            # Typing and picking in the spreadsheet
            pg.fill("#pf-cost", "300"); pg.press("#pf-cost", "Tab")
            pg.wait_for_selector(".pf__ss tr.is-mine #pf-cost")
            b300 = pg.evaluate("ProForma._state().model().build")
            check(abs(b300["total"] / b300["gfa"] - 300) < 0.5 and "Building cost" in pg.text_content(".pf__did"), f"{label}: a typed building cost is the reader's, and the bar says what it did")
            pg.click(".pf__ss [data-reset=cost]")
            pg.select_option("#pf-ss-tenure", "rent" if ten == "sell" else "sell")
            check(pg.evaluate("ProForma._state().st.tenure") != ten and pg.locator(".pf__ss").count() == 1, f"{label}: Rent or sell picked in the spreadsheet")
            pg.select_option("#pf-ss-tenure", ten)
            pg.click("[data-sheet=p]")
            pg.wait_for_selector("details[data-sec=b]")
            check(pg.get_attribute("[data-sheet=p]", "aria-pressed") == "true" and pg.locator(".pf__ss").count() == 0, f"{label}: Guided goes back to the card")
        check(not errs, f"{width}px: {errs}")
        pg.close()
    b.close()
print(f"test_atlas_sheet: {ok} checks passed")
