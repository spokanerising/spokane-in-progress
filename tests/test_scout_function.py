"""functions/scout.js (issue 320, step F): one parcel's assessed values from the
county's SCOUT page, for the Atlas card. Run in Node with a fake county site:
it reads the same table parcel_facts.py reads for project pages, refuses
anything that isn't a parcel number, and says so when SCOUT doesn't answer."""
import json, os, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO, HERE
sys.path.insert(0, REPO)
import parcel_facts  # noqa: E402

PAGE = open(os.path.join(HERE, "fixtures", "scout-assessed-value.html")).read()
WANT = parcel_facts.parse_values(PAGE)

JS = r"""
const f = await import("./scout.mjs");
const page = process.argv[2], want = JSON.parse(process.argv[3]);
const out = [];
const check = (ok, msg) => out.push([!!ok, msg]);
const got = f.parseValues(page);
check(JSON.stringify(got.map((v) => [v.year, v.total, v.land])) === JSON.stringify(want.map((v) => [v.year, v.total, v.land])), "reads the table as parcel_facts.py does");
check(f.parseValues("<html>no table</html>").length === 0, "no table, no values");
let asked = [], mode = "ok";
globalThis.fetch = async (url, init) => {
  asked.push(String(url));
  if (!init.signal) throw new Error("no timeout");
  if (mode === "down") throw new TypeError("fetch failed");
  if (mode === "500") return new Response("x", { status: 500 });
  return new Response(page.replace("<td>2027</td><td>80,000</td><td>80,000</td>", "<td>2027</td><td>80,000</td><td>240,000</td>").replace(/(<td>2027<\/td>(?:<td>[^<]*<\/td>){3})<td>0<\/td>/, "$1<td>150,000</td>"));
};
const call = async (pid) => { const r = await f.onRequestGet({ request: new Request(`https://x.test/scout?pid=${encodeURIComponent(pid)}`) }); return [r.status, await r.json(), r.headers.get("cache-control")]; };
let [s, b, c] = await call("35212.1916");
check(s === 200 && b.found && b.year === want[0].year && b.total === 240000 && b.land === want[0].land && b.building === 150000, `the newest year, and its Dwelling/Structure value: ${JSON.stringify(b)}`);
check(asked.length === 1 && asked[0].endsWith("Summary.aspx?PID=35212.1916") && /max-age=604800/.test(c), "asks SCOUT once for that parcel; kept a week");
for (const bad of ["", "35212", "35212.1916&x=1", "../etc", "3521a.1916"]) { [s] = await call(bad); check(s === 400, `refuses ${JSON.stringify(bad)}`); }
check(asked.length === 1, "never asks SCOUT for anything but a parcel number");
mode = "down"; [s, b, c] = await call("35212.1916");
check(s === 502 && b.error && c === "no-store", "SCOUT down: says so, not cached");
mode = "500"; [s] = await call("35212.1916");
check(s === 502, "SCOUT error: 502");
console.log(JSON.stringify(out));
"""

with tempfile.TemporaryDirectory() as d:
    shutil.copy(os.path.join(REPO, "functions", "scout.js"), os.path.join(d, "scout.mjs"))
    open(os.path.join(d, "t.mjs"), "w").write(JS)
    r = subprocess.run(["node", "t.mjs", PAGE, json.dumps(WANT)], cwd=d, capture_output=True, text=True)
if r.returncode:
    raise AssertionError(r.stderr)
res = json.loads(r.stdout.strip().splitlines()[-1])
fails = [m for ok_, m in res if not ok_]
if fails:
    raise AssertionError("\n".join(fails))
print(f"test_scout_function: {len(res)} checks passed")
