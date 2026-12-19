"""functions/ask.js (issue 296, "Ask the map"): a question becomes the map's
filters. Run in Node with a fake Workers AI and a fake R2 bucket: the model's
answer is kept only where it names real filters and options, the daily limits
hold, nothing about the question is stored, and every failure is an error the
page can fall back from."""
import json, os, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import REPO

JS = r"""
const f = await import("./ask.mjs");
const out = [];
const check = (ok, msg) => out.push([!!ok, msg]);

const FILTERS = {
  stage: { param: "stage", label: "Stage", options: [["exploring", "Exploring"], ["applied", "Applied"], ["approved", "Approved"], ["building", "Under construction"]] },
  size: { param: "size", label: "Number of homes", options: [["2-4", "2–4 homes"], ["20-99", "20–99 homes"], ["100", "100 or more homes"]] },
  since: { param: "since", label: "Reached its stage", options: [["30", "In the past 30 days"], ["90", "1 to 3 months ago"], ["365", "3 to 12 months ago"], ["old", "More than a year ago"]] },
  hood: { param: "hood", label: "Neighborhood council", options: [["logan", "Logan"], ["peaceful-valley", "Peaceful Valley"]] },
};

// catalog(): only well-formed filters reach the model.
const cat = f.catalog({ ...FILTERS, "bad key!": FILTERS.stage, x: { param: "x", options: "nope" }, y: { param: "y", options: [["<b>", "x"]] } });
check(JSON.stringify(Object.keys(cat)) === JSON.stringify(["stage", "size", "since", "hood"]), `catalog keeps good filters only: ${Object.keys(cat)}`);
check(f.catalog(null) && !Object.keys(f.catalog([])).length, "catalog of nothing is empty");
const p = f.prompt(cat, "2026-12-19");
check(p.includes("2026-12-19") && p.includes("100=100 or more homes") && p.includes("logan=Logan"), "the prompt lists every option with its key");

// checked(): the reply, kept only where it's real.
let c = f.checked('Sure! {"stage":["approved"],"size":["100"],"since":["30","90","365"]}', cat);
check(c && c.params === "stage=approved&size=100&since=30,90,365" && !c.near, `a good answer becomes filters: ${JSON.stringify(c)}`);
c = f.checked({ stage: ["approved", "demolished"], hood: "logan", zone: ["rmf"] }, cat);
check(c.params === "stage=approved&hood=logan", `made-up options and filters are dropped: ${c.params}`);
c = f.checked({ stage: ["exploring", "applied", "approved", "building"], size: ["2-4"] }, cat);
check(c.params === "size=2-4", `every option ticked leaves that filter off: ${c.params}`);
c = f.checked({ near: "Division St & Wellesley Ave", miles: 3, sort: "homes" }, cat);
check(c.near === "Division St & Wellesley Ave" && c.miles === 0.5 && c.sort === "homes" && c.params === "", `near, an unknown radius (½ mile), sort: ${JSON.stringify(c)}`);
c = f.checked({ near: "<script>alert(1)</script> Monroe", miles: 1 }, cat);
check(!/[<>]/.test(c.near) && c.miles === 1, `near is cleaned: ${c.near}`);
check(f.checked("{}", cat) === null && f.checked("no json here", cat) === null && f.checked("{bad", cat) === null
      && f.checked({ sort: "fastest" }, cat) === null && f.checked([1], cat) === null, "nothing usable: null");
check(f.replyText({ response: "a" }) === "a" && f.replyText({ choices: [{ message: { content: "b" } }] }) === "b" && f.replyText(null) === "", "reads both reply shapes");

// The handler.
const bucket = () => { const m = new Map(); return { m,
  get: async (k) => (m.has(k) ? { text: async () => m.get(k) } : null),
  put: async (k, v) => { m.set(k, String(v)); }, head: async (k) => (m.has(k) ? {} : null),
  list: async ({ prefix }) => ({ objects: [...m.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })), truncated: false }),
  delete: async (ks) => { for (const k of [].concat(ks)) m.delete(k); } }; };
let asked = [], reply = '{"stage":["approved"],"size":["100"]}', fail = false;
const AI = { run: async (model, input) => { asked.push({ model, input }); if (fail) throw new Error("down"); return { response: reply }; } };
const call = async ({ env, body = { q: "big apartments approved", filters: FILTERS }, origin = "https://projects.spokanerising.com", ip = "1.2.3.4", raw } = {}) => {
  const r = await f.onRequestPost({ env, request: new Request("https://projects.spokanerising.com/ask", {
    method: "POST", headers: { origin, "content-type": "application/json", "cf-connecting-ip": ip }, body: raw ?? JSON.stringify(body) }) });
  return [r.status, await r.json(), r.headers.get("cache-control")];
};
let env = { AI, MEDIA: bucket() };
let [s, b, cc] = await call({ env });
check(s === 200 && b.params === "stage=approved&size=100" && cc === "no-store", `asks and answers with filters: ${s} ${JSON.stringify(b)}`);
check(asked.length === 1 && asked[0].model === f.MODEL && asked[0].input.messages[1].content === "big apartments approved"
      && asked[0].input.messages[0].content.includes("approved=Approved"), "the model gets the question and the real options");
const stored = [...env.MEDIA.m.entries()];
check(stored.every(([k, v]) => k.startsWith("_inbox/.") && !/apartments/.test(k + v)), `only counts are kept, never the question: ${JSON.stringify(stored)}`);
check(!stored.some(([k]) => k.includes("1.2.3.4")), "the address isn't kept");

[s] = await call({ env, origin: "https://evil.test" }); check(s === 403, "other sites are refused");
[s] = await call({ env: { MEDIA: bucket() } }); check(s === 503, "no AI binding: off, 503");
[s] = await call({ env, body: { q: "hi", filters: FILTERS } }); check(s === 400, "too short a question: 400");
[s] = await call({ env, body: { q: "big apartments approved", filters: {} } }); check(s === 400, "no filters: 400");
[s] = await call({ env, raw: "not json" }); check(s === 400, "unreadable: 400");
[s] = await call({ env, raw: JSON.stringify({ q: "x".repeat(30000), filters: FILTERS }) }); check(s === 413, "too long: 413");
const n = asked.length;
reply = "I can't help with that."; [s, b] = await call({ env }); check(s === 422 && b.error, "a muddled answer: 422 with a message");
fail = true; [s, b] = await call({ env }); check(s === 502 && b.error, "AI down: 502 with a message");
fail = false; reply = '{"stage":["approved"]}';
check(asked.length === n + 2, "refused requests never reach the model");

// Limits: per visitor, then for everyone.
env = { AI, MEDIA: bucket() };
for (let i = 0; i < f.PER_DAY; i++) await call({ env, ip: "9.9.9.9" });
[s, b] = await call({ env, ip: "9.9.9.9" }); check(s === 429, `${f.PER_DAY} a day per visitor, then 429`);
[s] = await call({ env, ip: "8.8.8.8" }); check(s === 200, "another visitor still can");
const all = [...env.MEDIA.m.keys()].find((k) => k.endsWith("/ask-all"));
env.MEDIA.m.set(all, String(f.ALL_PER_DAY));
[s] = await call({ env, ip: "7.7.7.7" }); check(s === 429, "the daily cap for everyone holds");
check([...env.MEDIA.m.keys()].every((k) => /^_inbox\/\.(rate|swept)\/\d{4}-\d{2}-\d{2}/.test(k)), "counts live where suggest.js's sweep clears them daily");
[s] = await call({ env: { AI } }); check(s === 200, "no bucket: still answers (no limit)");

const g = f.onRequestGet({ env: { AI } }); const gb = await g.json();
check(gb.on === true && (await f.onRequestGet({ env: {} }).json()).on === false, "GET says whether asking is on");
console.log(JSON.stringify(out));
"""

with tempfile.TemporaryDirectory() as d:
    src = open(os.path.join(REPO, "functions", "ask.js")).read().replace('from "./suggest.js"', 'from "./suggest.mjs"')
    open(os.path.join(d, "ask.mjs"), "w").write(src)
    shutil.copy(os.path.join(REPO, "functions", "suggest.js"), os.path.join(d, "suggest.mjs"))
    open(os.path.join(d, "t.mjs"), "w").write(JS)
    r = subprocess.run(["node", "t.mjs"], cwd=d, capture_output=True, text=True)
if r.returncode:
    raise AssertionError(r.stderr)
res = json.loads(r.stdout.strip().splitlines()[-1])
fails = [m for ok_, m in res if not ok_]
if fails:
    raise AssertionError("\n".join(fails))
print(f"test_ask_function: {len(res)} checks passed")
