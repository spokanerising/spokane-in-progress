"""The editor's Cloudflare functions (functions/api/), run in Node with fake
Cloudflare Access keys and a fake GitHub. No browser or network needed."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FUNCS = os.path.join(HERE, "..", "functions", "api")

SCRIPT = r"""
import { generateKeyPairSync, createSign } from "node:crypto";
const mw = await import("./_middleware.mjs");
const edit = await import("./edit.mjs");
const me = await import("./me.mjs");
const up = await import("./upload.mjs");
const media = await import("./media.mjs");
const proj = await import("./project.mjs");
const merge = await import("./merge.mjs");
const split = await import("./split.mjs");
const rep = await import("./report.mjs");
const oops = await import("./oops.mjs");
const errs = await import("./errors.mjs");
const cn = await import("./chart-notes.mjs");
const pt = await import("./page-text.mjs");
let ok = 0;
const check = (cond, what) => { if (!cond) { console.log("FAIL: " + what); process.exit(1); } ok++; };

const { publicKey, privateKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
const other = generateKeyPairSync("rsa", { modulusLength: 2048 });
const jwk = { ...publicKey.export({ format: "jwk" }), kid: "k1", alg: "RS256", use: "sig" };
const TEAM = "team.cloudflareaccess.com", AUD = "aud123";
const env = { ACCESS_TEAM_DOMAIN: TEAM, ACCESS_AUD: AUD, GITHUB_TOKEN: "ghtok" };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
function token(claims, { key = privateKey, kid = "k1" } = {}) {
  const head = b64({ alg: "RS256", kid, typ: "JWT" });
  const body = b64({ aud: [AUD], iss: `https://${TEAM}`, email: "SpokaneRising@gmail.com",
                     exp: Math.floor(Date.now() / 1000) + 3600, ...claims });
  const sig = createSign("RSA-SHA256").update(`${head}.${body}`).sign(key).toString("base64url");
  return `${head}.${body}.${sig}`;
}

let github = [];
globalThis.fetch = async (url, init = {}) => {
  url = String(url);
  if (url === `https://${TEAM}/cdn-cgi/access/certs`) return new Response(JSON.stringify({ keys: [jwk] }));
  if (url.startsWith("https://api.github.com/")) {
    github.push({ url, init, body: JSON.parse(init.body) });
    if (env.FAIL_GITHUB) return new Response("nope", { status: 403 });
    if (env.DOWN_GITHUB) throw new TypeError("fetch failed");
    if (!init.signal) throw new Error("GitHub asked without a timeout");
    if (env.EXISTS && (env.EXISTS === 1 || url.includes(env.EXISTS))) return new Response('{"message":"sha wasn\'t supplied"}', { status: 422 });
    return new Response(JSON.stringify({ commit: { sha: "abc" } }), { status: 201 });
  }
  throw new Error("unexpected fetch " + url);
};

async function call(handler, { tok, method = "GET", body, e = env, cookie } = {}) {
  const headers = {};
  if (tok) headers["cf-access-jwt-assertion"] = tok;
  if (cookie) headers.cookie = cookie;
  const request = new Request("https://projects.spokanerising.com/api/x", { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  const context = { request, env: e, data: {}, next: () => handler({ request, env: e, data: context.data }) };
  const res = await mw.onRequest(context);
  return { status: res.status, body: await res.json() };
}

// Sign-in
let r = await call(me.onRequestGet, { tok: token({}) });
check(r.status === 200 && r.body.email === "spokanerising@gmail.com", "editor signed in " + JSON.stringify(r));
r = await call(me.onRequestGet, { cookie: "x=1; CF_Authorization=" + token({}) });
check(r.status === 200, "token from the cookie");
check((await call(me.onRequestGet, {})).status === 401, "no token");
check((await call(me.onRequestGet, { tok: token({ email: "someone@else.com" }) })).status === 401, "wrong email");
check((await call(me.onRequestGet, { tok: token({ aud: ["other"] }) })).status === 401, "wrong application");
check((await call(me.onRequestGet, { tok: token({ iss: "https://evil.cloudflareaccess.com" }) })).status === 401, "wrong team");
check((await call(me.onRequestGet, { tok: token({ exp: 1000 }) })).status === 401, "expired");
check((await call(me.onRequestGet, { tok: token({}, { key: other.privateKey }) })).status === 401, "forged signature");
check((await call(me.onRequestGet, { tok: token({}, { kid: "nope" }) })).status === 401, "unknown key");
const t = token({}).split("."); t[1] = b64({ aud: [AUD], iss: `https://${TEAM}`, email: "spokanerising@gmail.com", exp: 9e9 });
check((await call(me.onRequestGet, { tok: t.join(".") })).status === 401, "tampered claims");
r = await call(me.onRequestGet, { tok: token({}), e: { GITHUB_TOKEN: "x" } });
check(r.status === 503 && /set up/.test(r.body.error), "not set up says so");

// Saving
const good = { project: "city-b2404005bldc", name: "Corner Flats", permits: ["B2404005BLDC"],
               set: { units: "1,048", status: "Complete", sourceUrls: ["https://a.example"] },
               was: { units: 44, status: "Applied", sneaky: 1 }, unset: ["stories"], note: "From the developer" };
r = await call(edit.onRequestPost, { tok: token({}), method: "POST", body: good });
check(r.status === 200 && r.body.ok, "saved " + JSON.stringify(r));
check(github.length === 1, "one commit");
const g = github[0];
check(/\/repos\/spokanerising\/spokane-in-progress\/contents\/data\/edits\/\d{4}\/\d{2}\/\d{8}T\d{6}Z-city-b2404005bldc-[0-9a-f]{6}\.json$/.test(g.url), "path " + g.url);
check(g.init.method === "PUT" && g.init.headers.authorization === "Bearer ghtok", "PUT with the token");
check(g.body.branch === "main" && g.body.message === "Edit: Corner Flats (units, status, sourceUrls, reset stories)", "message " + g.body.message);
const rec = JSON.parse(Buffer.from(g.body.content, "base64").toString("utf8"));
check(rec.set.units === 1048 && rec.set.status === "Complete" && rec.by === "spokanerising@gmail.com", "record " + JSON.stringify(rec));
check(rec.unset.join() === "stories" && !("sneaky" in rec.was) && rec.note === "From the developer", "unset, was, note");
check(r.body.path.endsWith(".json") && r.body.at === rec.at, "reply names the file");

// Refused edits never reach GitHub
github = [];
const bad = async (body, what) => {
  const res = await call(edit.onRequestPost, { tok: token({}), method: "POST", body });
  check(res.status === 400 && res.body.error, what + " " + JSON.stringify(res));
};
await bad({ project: "../../x", set: { units: 1 } }, "bad project id");
await bad({ project: "p", set: { colour: "red" } }, "unknown field");
await bad({ project: "p", set: { docUrl: "javascript:alert(1)" } }, "javascript link");
await bad({ project: "p", set: { sourceUrls: ["https://ok", "data:text/html,x"] } }, "bad link in a list");
await bad({ project: "p", set: { status: "Soon" } }, "bad stage");
await bad({ project: "p", set: { units: "lots" } }, "bad number");
await bad({ project: "p", set: {} }, "nothing changed");
await bad({ project: "p", set: { name: "x".repeat(6000) } }, "too long");
await bad({ project: "p", set: { addPermits: ["B1 BLDC; DROP"] } }, "addPermits: not a permit number");
await bad({ project: "p", set: { addPermits: [] } }, "addPermits: none");
// In the news (#88): up to 3 links, web addresses only, dates as dates.
await bad({ project: "p", set: { news: [{ url: "javascript:alert(1)" }] } }, "news: bad link");
await bad({ project: "p", set: { news: [1, 2, 3, 4].map((i) => ({ url: `https://n.example/${i}` })) } }, "news: four links");
await bad({ project: "p", set: { news: [{ url: "https://n.example/a", date: "last week" }] } }, "news: bad date");
await bad({ project: "p", set: { news: "https://n.example/a" } }, "news: not a list");
check(github.length === 0, "nothing committed for refused edits");
github = [];
r = await call(edit.onRequestPost, { tok: token({}), method: "POST", body: { project: "p", set: { news: [
  { url: " https://www.inlander.com/news/spokane-rising-x ", headline: " A column ", outlet: "The Inlander", date: "2026-11-03", column: true },
  { url: "", headline: "blank slot" }] } } });
const newsRec = JSON.parse(Buffer.from(github[0].body.content, "base64").toString("utf8"));
check(r.status === 200 && newsRec.set.news.length === 1 && newsRec.set.news[0].url === "https://www.inlander.com/news/spokane-rising-x"
      && newsRec.set.news[0].headline === "A column" && newsRec.set.news[0].column === true, "news saved, blank slot dropped " + JSON.stringify(newsRec.set.news));
github = [];
r = await call(edit.onRequestPost, { tok: token({ email: "x@y.z" }), method: "POST", body: good });
check(r.status === 401 && github.length === 0, "only the editor can save");
// Accepted shapes
r = await call(edit.onRequestPost, { tok: token({}), method: "POST", body: { project: "p", set: { hidden: true, units: "", imageUrl: "/media/p/a.jpg", imagePermission: "granted" } } });
check(r.status === 200, "hide, blank, site path " + JSON.stringify(r));
const rec2 = JSON.parse(Buffer.from(github[0].body.content, "base64").toString("utf8"));
check(rec2.set.hidden === true && rec2.set.units === null && rec2.set.imageUrl === "/media/p/a.jpg", "values " + JSON.stringify(rec2.set));
// GitHub failure is reported
env.FAIL_GITHUB = 1;
r = await call(edit.onRequestPost, { tok: token({}), method: "POST", body: good });
check(r.status === 502 && /GitHub/.test(r.body.error), "GitHub failure reported");
delete env.FAIL_GITHUB;
// GitHub not answering: a clear message in JSON, not Cloudflare's error page,
// which the editor would take for a sign-in that ran out (#79).
env.DOWN_GITHUB = 1;
r = await call(edit.onRequestPost, { tok: token({}), method: "POST", body: good });
check(r.status === 502 && /server had a problem/.test(r.body.error) && /fetch failed/.test(r.body.error), "GitHub down " + JSON.stringify(r));
delete env.DOWN_GITHUB;
r = await call(edit.onRequestPost, { tok: token({}), method: "POST", body: good, e: { ...env, GITHUB_TOKEN: "" } });
check(r.status === 503, "no token says so");
// ---- uploads (phase 2) ----
const store = new Map();
const MEDIA = {
  async put(key, bytes, opts) { store.set(key, { bytes: new Uint8Array(bytes), opts }); },
  async head(key) { return store.has(key) ? { key } : null; },
  async get(key, opts) {
    const hit = store.get(key);
    if (!hit) return null;
    const etag = '"e-' + key.length + '"';
    const obj = { httpEtag: etag, customMetadata: hit.opts.customMetadata,
                  writeHttpMetadata: (h) => h.set("content-type", hit.opts.httpMetadata.contentType) };
    const inm = opts && opts.onlyIf && opts.onlyIf.get && opts.onlyIf.get("if-none-match");
    if (inm === etag) return obj;           // precondition failed: no body
    return { ...obj, body: new Blob([hit.bytes]).stream() };
  },
};
const menv = { ...env, MEDIA };
async function send(query, bytes, e = menv, tok = token({})) {
  const headers = { "content-type": "application/octet-stream" };
  if (tok) headers["cf-access-jwt-assertion"] = tok;
  const request = new Request("https://projects.spokanerising.com/api/upload" + query, { method: "POST", headers, body: bytes });
  const context = { request, env: e, data: {}, next: () => up.onRequestPost({ request, env: e, data: context.data }) };
  const res = await mw.onRequest(context);
  return { status: res.status, body: await res.json() };
}
const jpeg = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 4]);
const pdf = new TextEncoder().encode("%PDF-1.7\n...");
r = await send("?project=city-b1&name=Site%20plan.pdf", pdf);
check(r.status === 200 && /^https:\/\/projects\.spokanerising\.com\/media\/city-b1\/\d{8}T\d{6}Z-[0-9a-f]{8}\.pdf$/.test(r.body.url), "pdf stored " + JSON.stringify(r));
const pdfKey = r.body.key;
check(store.get(pdfKey).opts.httpMetadata.contentType === "application/pdf" && store.get(pdfKey).opts.customMetadata.by === "spokanerising@gmail.com", "pdf type and uploader");
r = await send("?project=city-b1&name=photo.png", jpeg);
check(r.status === 200 && r.body.url.endsWith(".jpg"), "type from the bytes, not the name");
const jpgKey = r.body.key;
check((await send("?project=city-b1", new TextEncoder().encode("<html><script>"))).status === 415, "html refused");
check((await send("?project=../x", jpeg)).status === 400, "bad project");
check((await send("?project=p", new Uint8Array(0))).status === 400, "empty");
check((await send("?project=p", new Uint8Array(25 * 1024 * 1024 + 1).fill(0xff))).status === 413, "over 25 MB");
{ const big = new Uint8Array(10 * 1024 * 1024 + 1); big.set(new TextEncoder().encode("%PDF-1.7")); check((await send("?project=p&name=big.pdf", big)).status === 413, "PDF over 10 MB refused"); }
check((await send("?project=p", jpeg, env)).status === 503, "no bucket says so");
check((await send("?project=p", jpeg, menv, token({ email: "x@y.z" }))).status === 401, "only the editor uploads");
const n = store.size;
check(n === 2, "only good files stored");

// Serving
async function get(path, headers = {}) {
  const request = new Request("https://projects.spokanerising.com/media/" + path, { headers });
  return media.onRequestGet({ params: { path: path.split("/") }, env: menv, request });
}
let res = await get(pdfKey);
check(res.status === 200 && res.headers.get("content-type") === "application/pdf", "pdf served");
check(/immutable/.test(res.headers.get("cache-control")) && res.headers.get("x-content-type-options") === "nosniff", "cached, nosniff");
check(/inline; filename="Site plan.pdf"/.test(res.headers.get("content-disposition")), "pdf keeps its name");
check(new TextDecoder().decode(await res.arrayBuffer()).startsWith("%PDF-"), "pdf bytes");
res = await get(jpgKey);
check(res.status === 200 && res.headers.get("content-type") === "image/jpeg" && !res.headers.get("content-disposition"), "photo served");
res = await get(jpgKey, { "if-none-match": '"e-' + jpgKey.length + '"' });
check(res.status === 304, "304 when unchanged");
check((await get("city-b1/20261127T191705Z-deadbeef.jpg")).status === 404, "missing file 404");
check((await get("../secret")).status === 404 && (await get("city-b1/notes.txt")).status === 404, "odd paths 404");
// ---- smaller photo copies (issue 234) ----
{
  const webp = new Uint8Array([0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0, 0x57, 0x45, 0x42, 0x50, 1, 2]);
  const stem = jpgKey.replace(/\.jpg$/, "");
  r = await send(`?project=city-b1&variant=${encodeURIComponent(jpgKey)}&w=480`, webp);
  check(r.status === 200 && r.body.key === `${stem}-w480.webp` && store.get(`${stem}-w480.webp`).opts.httpMetadata.contentType === "image/webp", "copy saved beside the photo " + JSON.stringify(r));
  check((await send(`?project=city-b1&variant=${encodeURIComponent(jpgKey)}&w=500`, webp)).status === 400, "only the set widths");
  check((await send(`?project=city-b2&variant=${encodeURIComponent(jpgKey)}&w=480`, webp)).status === 400, "copy must match its project");
  check((await send(`?project=city-b1&variant=${encodeURIComponent(jpgKey)}&w=960`, jpeg)).status === 415, "copies are WebP");
  check((await send(`?project=city-b1&variant=city-b1/20261127T191705Z-deadbeef.jpg&w=960`, webp)).status === 404, "no copy of a missing photo");
  check((await send(`?project=city-b1&variant=${encodeURIComponent(jpgKey)}&w=480`, webp, menv, token({ email: "x@y.z" }))).status === 401, "only the editor makes copies");
  let v = await get(`${stem}-w480.webp`);
  check(v.status === 200 && v.headers.get("content-type") === "image/webp" && v.headers.get("x-sip-variant") === "ok" && /immutable/.test(v.headers.get("cache-control")), "copy served");
  v = await get(`${stem}-w960.webp`);
  check(v.status === 200 && v.headers.get("content-type") === "image/jpeg" && v.headers.get("x-sip-variant") === "missing" && !/immutable/.test(v.headers.get("cache-control")), "the original stands in for a missing copy, briefly cached");
  check((await get(`${stem}-w960.jpg`)).status === 404 && (await get(`${stem}-w700.webp`)).status === 404, "only real copy names");
  check((await get("city-b1/20261127T191705Z-deadbeef-w480.webp")).status === 404, "no copy, no original: 404");
  for (const k of [...store.keys()]) if (/-w\d+\.webp$/.test(k)) store.delete(k);
}

// ---- chart notes (issue 236): one file, read and written back with its sha ----
{
  const realFetch = globalThis.fetch;
  let file = null, puts = [];
  globalThis.fetch = async (url, init = {}) => {
    url = String(url);
    if (url === `https://${TEAM}/cdn-cgi/access/certs`) return new Response(JSON.stringify({ keys: [jwk] }));
    if (!url.startsWith("https://api.github.com/repos/spokanerising/spokane-in-progress/contents/data/chart-notes.json")) throw new Error("unexpected " + url);
    if (!init.signal) throw new Error("GitHub asked without a timeout");
    if ((init.method || "GET") === "GET") {
      return file ? new Response(JSON.stringify({ sha: file.sha, content: Buffer.from(file.text).toString("base64") })) : new Response("{}", { status: 404 });
    }
    const body = JSON.parse(init.body);
    puts.push(body);
    if (file && body.sha !== file.sha) return new Response("{}", { status: 409 });
    file = { sha: "s" + puts.length, text: Buffer.from(body.content, "base64").toString("utf8") };
    return new Response(JSON.stringify({ commit: { sha: "c" } }), { status: 200 });
  };
  const notes = (b, tok = token({})) => call(cn.onRequestPost, { tok, method: "POST", body: b });
  let r = await notes({ note: { chart: "quarter", at: "2025-Q3", text: "  City Line   opens " } });
  check(r.status === 200 && r.body.notes.length === 1 && r.body.note.text === "City Line opens" && /^[0-9]{14}-[a-z0-9]+$/.test(r.body.note.id), "note added " + JSON.stringify(r));
  check(!("sha" in puts[0]) && JSON.parse(file.text).notes[0].at === "2025-Q3" && !JSON.stringify(file.text).includes("gmail"), "new file, no email in it");
  const id = r.body.note.id;
  r = await notes({ note: { chart: "type", at: "Apartments", text: "Two" } });
  check(r.status === 200 && r.body.notes.length === 2 && puts[1].sha === "s1", "second note sent with the file's sha");
  r = await notes({ note: { id, chart: "quarter", at: "2025-Q4", text: "Moved" } });
  check(r.status === 200 && r.body.notes.find((n) => n.id === id).at === "2025-Q4" && r.body.notes.length === 2, "note changed");
  check((await notes({ note: { chart: "quarter", at: "x", text: "y".repeat(81) } })).status === 400, "81 characters refused");
  check((await notes({ note: { chart: "Bad Chart!", at: "x", text: "y" } })).status === 400, "odd chart refused");
  check((await notes({ note: { chart: "quarter", at: "", text: "y" } })).status === 400, "needs a place");
  check((await notes({ note: { id: "nope", chart: "quarter", at: "x", text: "y" } })).status === 404, "changing a missing note");
  r = await notes({ remove: id });
  check(r.status === 200 && r.body.notes.length === 1 && !r.body.notes.some((n) => n.id === id), "note removed");
  check((await notes({ remove: id })).status === 404, "removing twice");
  check((await notes({ note: { chart: "quarter", at: "x", text: "y" } }, token({ email: "x@y.z" }))).status === 401, "only the editor");
  globalThis.fetch = realFetch;
}

// ---- words rewritten in place on Stats and About (text-editor.js) ----
{
  const realFetch = globalThis.fetch;
  const files = {
    "about.html": { sha: "a0", text: '<main>\n<p data-edit="how-2">Old <strong>words</strong>.</p>\n<li data-edit="limits-3" id="x">Item</li>\n<p data-edit="twice">a</p><p data-edit="twice">b</p>\n</main>\n' },
  };
  let puts = [];
  globalThis.fetch = async (url, init = {}) => {
    url = String(url);
    if (url === `https://${TEAM}/cdn-cgi/access/certs`) return new Response(JSON.stringify({ keys: [jwk] }));
    const m = url.match(/^https:\/\/api\.github\.com\/repos\/spokanerising\/spokane-in-progress\/contents\/([^?]+)/);
    if (!m) throw new Error("unexpected " + url);
    if (!init.signal) throw new Error("GitHub asked without a timeout");
    const f = files[m[1]];
    if ((init.method || "GET") === "GET") {
      return f ? new Response(JSON.stringify({ sha: f.sha, content: Buffer.from(f.text).toString("base64") })) : new Response("{}", { status: 404 });
    }
    const body = JSON.parse(init.body);
    puts.push({ path: m[1], body });
    if (f && body.sha !== f.sha) return new Response("{}", { status: 409 });
    files[m[1]] = { sha: "s" + puts.length, text: Buffer.from(body.content, "base64").toString("utf8") };
    return new Response(JSON.stringify({ commit: { sha: "c" } }), { status: 200 });
  };
  const save = (b, tok = token({})) => call(pt.onRequestPost, { tok, method: "POST", body: b });
  const stats = () => JSON.parse(files["data/page-text.json"].text).stats;

  // Stats: a new file, then changes sent with its sha; null goes back to automatic.
  let r = await save({ page: "stats", chart: "top", field: "title", text: "  Big   projects " });
  check(r.status === 200 && r.body.stats.top.title === "Big projects" && !("sha" in puts[0].body), "stats headline saved in a new file " + JSON.stringify(r));
  r = await save({ page: "stats", chart: "top", field: "note", text: "" });
  check(r.status === 200 && stats().top.note === "" && puts[1].body.sha === "s1", "an empty note is kept (hides the line), sent with the sha");
  r = await save({ page: "stats", chart: "top", field: "title", text: null });
  check(r.status === 200 && !("title" in stats().top), "back to automatic");
  r = await save({ page: "stats", chart: "top", field: "note", text: null });
  check(r.status === 200 && !("top" in stats()), "a chart with nothing left drops out");
  check((await save({ page: "stats", chart: "top", field: "title", text: "" })).status === 400, "a headline can't be empty");
  check((await save({ page: "stats", chart: "top", field: "title", text: "x".repeat(161) })).status === 400, "headline length");
  check((await save({ page: "stats", chart: "Bad!", field: "title", text: "x" })).status === 400, "odd chart refused");
  check((await save({ page: "stats", chart: "top", field: "color", text: "x" })).status === 400, "odd field refused");
  check((await save({ page: "nope" })).status === 400, "odd page refused");

  // This month in housing: a month's own headline and note, beside the Stats words.
  await save({ page: "stats", chart: "top", field: "title", text: "Mine" });
  const words = (key, text, month = "2026-10") => save({ page: "month", month, key, text });
  const kept = () => JSON.parse(files["data/page-text.json"].text);
  r = await words("title", " A  slow <month> ");
  check(r.status === 200 && r.body.words.title === "A slow <month>", "a month's headline saved " + JSON.stringify(r));
  await words("note", "One.\r\n\r\nTwo.");
  r = await words("one-B2610856BLDC", 'It <b>grew</b>.<script>x()</script> <a href="javascript:x">Why</a> <a href="/p/a/">See</a>');
  check(r.body.words.text["one-B2610856BLDC"] === 'It <strong>grew</strong>. Why <a href="/p/a/">See</a>', "a paragraph keeps only light markup " + JSON.stringify(r));
  check(kept().month["2026-10"].note === "One.\n\nTwo." && kept().month["2026-10"].title, "each save leaves the month's other words");
  check(stats().top.title === "Mine", "saving a month leaves the Stats words alone");
  await save({ page: "stats", chart: "top", field: "title", text: null });
  check(kept().month["2026-10"].title === "A slow <month>", "saving Stats leaves the month's words alone");
  r = await words("one-B2610856BLDC", null);
  check(r.status === 200 && !("text" in r.body.words), "back to automatic drops his words");
  await words("title", null); await words("note", "");
  check(!("2026-10" in kept().month), "nothing left: the month goes");
  check((await words("title", "x", "2026-13")).status === 400, "odd month refused");
  check((await words("no spaces", "x")).status === 400 && (await words("dek", " ")).status === 400, "odd key and empty words refused");
  check((await words("note", "x".repeat(3001))).status === 400 && (await words("title", "x".repeat(161))).status === 400, "too long refused");
  check((await save({ page: "month", month: "2026-10", key: "title", text: "x" }, token({ email: "x@y.z" }))).status === 401, "only the editor changes a month");

  // About: the one block with the key gets the cleaned words; the rest of the page is untouched.
  r = await save({ page: "about", key: "how-2", html: 'New <b>bold</b> and <i>it</i>, <a href="https://x.org/a?b=1&amp;c=2" onclick="evil()">a link</a><script>alert(1)</script>, <b class="num">12</b>&nbsp;homes <img src=x onerror=alert(1)><a href="javascript:alert(1)">bad</a>' });
  const page = files["about.html"].text;
  check(r.status === 200 && page.includes('<p data-edit="how-2">New <strong>bold</strong> and <em>it</em>, <a href="https://x.org/a?b=1&amp;c=2">a link</a>, <strong>12</strong> homes bad</p>'), "about block saved, cleaned " + page);
  check(page.includes('<li data-edit="limits-3" id="x">Item</li>') && page.startsWith("<main>"), "the rest of the page untouched");
  r = await save({ page: "about", key: "limits-3", html: "One <span id=\"asof-x\" class=\"y\" style=\"color:red\">May 1</span>" });
  check(r.status === 200 && files["about.html"].text.includes('<li data-edit="limits-3" id="x">One <span id="asof-x" class="y">May 1</span></li>'), "a list item, its date span kept, style dropped");
  check((await save({ page: "about", key: "twice", html: "x" })).status === 409, "a key twice is refused");
  check((await save({ page: "about", key: "gone", html: "x" })).status === 409, "a missing key is refused");
  check((await save({ page: "about", key: "how-2", html: "<b> </b>" })).status === 400, "empty words refused");
  check((await save({ page: "about", key: "how-2", html: "x" }, token({ email: "x@y.z" }))).status === 401, "only the editor");
  check(pt.cleanHtml("a < b > c") === "a &lt; b > c", "a lone < stays words");
  globalThis.fetch = realFetch;
}
// ---- adding a project: an anchor and an edit (issue 186) ----
github = [];
const add = (body, e = env, tok = token({})) => call(proj.onRequestPost, { tok, method: "POST", body, e });
const decode = (g) => JSON.parse(Buffer.from(g.body.content, "base64").toString("utf8"));
r = await add({ name: "Corner Flats Phase 2!", address: "1 W Main Ave", status: "Applied", units: "24",
                lat: 47.6588, lng: -117.4260, permits: "b2600001bldc; B26M0001PDEV", parcelId: "35192.0101",
                sourceUrls: "https://news.example/a", developer: "Acme", statusUpdated: "2026-11-01" });
check(r.status === 200 && r.body.id === "city-b2600001bldc", "added " + JSON.stringify(r));
check(github.length === 2 && !("sha" in github[0].body) && !("sha" in github[1].body), "two new files, never overwrites");
let ed = github[0], an = github[1];
check(/\/contents\/data\/edits\/\d{4}\/\d{2}\/\d{8}T\d{6}Z-city-b2600001bldc-[a-z0-9]+\.json$/.test(ed.url), "the edit first: " + ed.url);
check(an.url.endsWith("/contents/data/anchors/B2600001BLDC.json") && an.body.message === "Add project: Corner Flats Phase 2!",
      "then the anchor, which starts the build");
let anchor = decode(an), saved = decode(ed);
check(anchor.permit === "B2600001BLDC" && JSON.stringify(anchor.permits) === '["B26M0001PDEV"]' && anchor.own === true
      && anchor.parcel === "35192.0101" && anchor.lat === 47.6588 && anchor.address === "1 W Main Ave"
      && anchor.added_by === "spokanerising@gmail.com", "anchor " + JSON.stringify(anchor));
check(saved.project === "city-b2600001bldc" && JSON.stringify(saved.permits) === '["B2600001BLDC","B26M0001PDEV"]'
      && saved.set.name === "Corner Flats Phase 2!" && saved.set.units === 24 && saved.set.status === "Applied"
      && saved.set.statusUpdated === "2026-11-01" && saved.set.lat === 47.6588 && saved.set.developer === "Acme"
      && JSON.stringify(saved.set.sourceUrls) === '["https://news.example/a"]' && !("permits" in saved.set)
      && !("parcelId" in saved.set), "edit " + JSON.stringify(saved));
github = [];
r = await add({ name: "Permit Only", permits: "B26M0002PDEV" });
saved = decode(github[0]);
check(r.status === 200 && saved.set.status === "Pre-Application" && Object.keys(saved.set).length === 2, "permit only, defaults");
github = [];
const refuse = async (body, what) => {
  const res = await add(body);
  check(res.status === 400 && res.body.error, what + " " + JSON.stringify(res));
};
await refuse({ address: "1 W Main", permits: "B1" }, "no name");
await refuse({ name: "Nowhere", lat: 47.66, lng: -117.42, parcelId: "35192.0101" }, "no permit number");
await refuse({ name: "Half pin", permits: "B1", lat: 47.66 }, "half a pin");
await refuse({ name: "Seattle", permits: "B1", lat: 47.6, lng: -122.3 }, "outside Spokane");
await refuse({ name: "Bad permit", permits: "B26<script>" }, "bad permit");
await refuse({ name: "Bad link", permits: "B1", permitUrl: "javascript:x" }, "bad link");
await refuse({ name: "Bad stage", permits: "B1", status: "Soon" }, "bad stage");
check(github.length === 0, "nothing committed for refused projects");
env.EXISTS = "/data/anchors/";
r = await add({ name: "Corner Flats Phase 2", permits: "B2600001BLDC" });
check(r.status === 409 && /already anchored/.test(r.body.error), "an anchor that exists isn't overwritten");
delete env.EXISTS;
check((await add({ name: "X", permits: "B1" }, env, token({ email: "x@y.z" }))).status === 401, "only the editor adds");
// ---- Merge and Split off (issue 201): new anchor files, never overwriting ----
github = [];
const merging = (body, tok = token({})) => call(merge.onRequestPost, { tok, method: "POST", body, e: env });
r = await merging({ into: "city-b2400001bldc", intoName: "Riverside Lofts", intoPermits: ["B2400001BLDC"],
                    from: "city-b2400005bldc", fromName: "Maple Court", permits: "b2400005bldc; B2400001BLDC, B24M0002PDEV",
                    set: { name: "Maple Court", lat: 47.66, lng: -117.42 } });
check(r.status === 200 && JSON.stringify(r.body.moved) === '["B2400005BLDC","B24M0002PDEV"]', "merged " + JSON.stringify(r));
check(github.length === 2 && !("sha" in github[0].body) && !("sha" in github[1].body), "two new files, never overwriting");
ed = decode(github[0]); an = decode(github[1]);
check(/\/contents\/data\/edits\/\d{4}\/\d{2}\/\d{8}T\d{6}Z-city-b2400001bldc-merge-[a-z0-9]+\.json$/.test(github[0].url)
      && ed.project === "city-b2400001bldc" && JSON.stringify(ed.set) === '{"name":"Maple Court","lat":47.66,"lng":-117.42}'
      && JSON.stringify(ed.permits) === '["B2400001BLDC","B2400005BLDC","B24M0002PDEV"]' && ed.note === "Merged Maple Court into Riverside Lofts",
      "the fields you chose: an edit to the project that stays " + JSON.stringify(ed));
check(/\/contents\/data\/anchors\/merge-\d{8}T\d{6}Z-[a-z0-9]+\.json$/.test(github[1].url) && an.via === "merge"
      && an.into === "city-b2400001bldc" && an.by === "spokanerising@gmail.com" && /^\d{4}-\d\d-\d\dT/.test(an.at)
      && JSON.stringify(an.anchors) === '[{"permit":"B2400005BLDC","join":"city-b2400001bldc"},{"permit":"B24M0002PDEV","join":"city-b2400001bldc"}]'
      && github[1].body.message === "Merge: Maple Court into Riverside Lofts", "then the anchors, which start the build " + JSON.stringify(an));
github = [];
r = await merging({ into: "mfte-1-w-main-ave", permits: ["B2400009BLDC"] });
check(r.status === 200 && github.length === 1 && r.body.edit === "" && decode(github[0]).anchors[0].join === "mfte-1-w-main-ave",
      "nothing chosen: no edit, just the anchors");
github = [];
r = await merging({ into: "city-b2400001bldc", intoPermits: ["B2400001BLDC"], contract: "mfte-2517-e-upriver-dr",
                    fromName: "Woodbee Apartments", set: { name: "Woodbee Apartments" } });
an = decode(github[1]);
check(r.status === 200 && JSON.stringify(an.contracts) === '["mfte-2517-e-upriver-dr"]' && JSON.stringify(an.anchors) === "[]"
      && an.fromName === "Woodbee Apartments" && decode(github[0]).set.name === "Woodbee Apartments",
      "same as: a contract project with no permits " + JSON.stringify(an));
github = [];
const refuseMerge = async (body, what) => { const res = await merging(body); check(res.status === 400 && res.body.error, what + " " + JSON.stringify(res)); };
await refuseMerge({ permits: ["B1"] }, "no project to keep");
await refuseMerge({ into: "city-b1", from: "city-b1", permits: ["B2"] }, "a project into itself");
await refuseMerge({ into: "city-b1", intoPermits: ["B1"], permits: ["B1"] }, "nothing would move");
await refuseMerge({ into: "city-b1", permits: ["B<1>"] }, "a bad permit");
await refuseMerge({ into: "city-b1", permits: ["B2"], set: { lat: 47.66 } }, "half a pin");
await refuseMerge({ into: "city-b1", permits: ["B2"], set: { lat: 47.6, lng: -122.3 } }, "a pin in Seattle");
await refuseMerge({ into: "City B1!", permits: ["B2"] }, "an odd id");
await refuseMerge({ into: "city-b1", contract: "city-b1" }, "a contract into itself");
await refuseMerge({ into: "city-b1", contract: "Bad Id" }, "an odd contract id");
check(github.length === 0, "nothing committed for refused merges");
check((await merging({ into: "city-b1", permits: ["B2"] }, token({ email: "x@y.z" }))).status === 401, "only the editor merges");
const splitting = (body, tok = token({})) => call(split.onRequestPost, { tok, method: "POST", body, e: env });
r = await splitting({ permit: "b2400007bldc", project: "city-b2400006bldc", name: "Elm Row" });
an = decode(github[0]);
check(r.status === 200 && /\/contents\/data\/anchors\/split-\d{8}T\d{6}Z-B2400007BLDC\.json$/.test(github[0].url)
      && !("sha" in github[0].body) && JSON.stringify(an.anchors) === '[{"permit":"B2400007BLDC","separate":true}]'
      && an.via === "split" && an.from === "city-b2400006bldc" && github[0].body.message === "Split off: B2400007BLDC from Elm Row",
      "split off: one new anchor file " + JSON.stringify(an));
check((await splitting({ permit: "B<7>" })).status === 400 && (await splitting({ permit: "B7", project: "Nope!" })).status === 400, "split checks its input");
check((await splitting({ permit: "B7" }, token({ email: "x@y.z" }))).status === 401, "only the editor splits");
// Permit reports (/api/report)
async function report(query, bytes, tok = token({}), e = env) {
  const request = new Request(`https://projects.spokanerising.com/api/report?${query}`, {
    method: "POST", headers: tok ? { "cf-access-jwt-assertion": tok } : {}, body: bytes });
  const context = { request, env: e, data: {}, next: () => rep.onRequestPost({ request, env: e, data: context.data }) };
  const res = await mw.onRequest(context);
  return { status: res.status, body: await res.json() };
}
const reportPdf = new TextEncoder().encode("%PDF-1.7\nfake report");
github = [];
r = await report("kind=weekly&date=2026-11-30", reportPdf);
check(r.status === 200 && r.body.path === "permit-reports/daily-activity-report-2026-11-30.pdf", "weekly report saved " + JSON.stringify(r));
check(github[0].url.endsWith("/contents/permit-reports/daily-activity-report-2026-11-30.pdf") && github[0].init.method === "PUT", "weekly report committed to permit-reports/");
check(Buffer.from(github[0].body.content, "base64").toString() === "%PDF-1.7\nfake report", "PDF bytes committed unchanged");
check(/Weekly permit report 2026-11-30/.test(github[0].body.message), "commit message names the report");
r = await report("kind=monthly&month=2026-11", reportPdf);
check(r.status === 200 && r.body.path === "permit-reports/monthly/monthly-permit-report-2026-11.pdf", "monthly report saved");
r = await report("kind=gazette&date=2026-09-30", reportPdf);
check(r.status === 200 && r.body.path === "permit-reports/agendas/official-gazette-2026-09-30.pdf", "Gazette saved for agendas.py");
check(/Official Gazette 2026-09-30/.test(github[github.length - 1].body.message), "commit message names the Gazette");
github = [];
check((await report("kind=weekly&date=2026-02-30", reportPdf)).status === 400, "impossible date refused");
check((await report("kind=weekly", reportPdf)).status === 400, "weekly needs a date");
check((await report("kind=monthly&month=2026-13", reportPdf)).status === 400, "bad month refused");
check((await report("kind=gazette", reportPdf)).status === 400, "Gazette needs a date");
check((await report("kind=gazette&date=2026-09-30", new Uint8Array(12 * 1024 * 1024).fill(37))).status !== 413,
      "a 12 MB Gazette is fine (limit 25 MB)");
check((await report("kind=gazette&date=2026-09-30", new Uint8Array(25 * 1024 * 1024 + 1).fill(37))).status === 413,
      "over 25 MB refused");
check((await report("kind=other&date=2026-11-30", reportPdf)).status === 400, "unknown kind refused");
check((await report("kind=weekly&date=../../x", reportPdf)).status === 400, "path tricks refused");
check((await report("kind=weekly&date=2026-11-30", new TextEncoder().encode("hello"))).status === 415, "non-PDF refused");
check((await report("kind=weekly&date=2026-11-30", new Uint8Array(10 * 1024 * 1024 + 1).fill(37))).status === 413, "over 10 MB refused");
check((await report("kind=weekly&date=2026-11-30", reportPdf, token({ email: "x@y.z" }))).status === 401, "only the editor uploads reports");
check(github.length === 0, "nothing committed for refused reports");
// Accela exports (issue 158)
github = [];
const csvBody = new TextEncoder().encode('\uFEFF"Date","Record Number","Record Type",\n"11/11/2026","D26-185INCT","Parking to People",\n');
r = await report("kind=accela&name=RecordList20261204-10.csv", csvBody);
check(r.status === 200 && /^accela-exports\/20\d\d-\d\d-\d\d-recordlist20261204-10\.csv$/.test(r.body.path), "Accela export saved by date " + JSON.stringify(r));
check(github.length === 1 && /Accela export/.test(github[0].body.message), "Accela export committed");
github = [];
check((await report("kind=accela&name=x.csv", new TextEncoder().encode("a,b,c\n1,2,3\n"))).status === 415, "a CSV without Record Number refused");
check((await report("kind=accela&name=x.csv", reportPdf)).status === 415, "a PDF isn't an export");
check(github.length === 0, "nothing committed for refused exports");
// SEPA checklists (issue 156)
github = [];
r = await report("kind=sepa&name=b2606838sepa-timberline-apartments-environmental-checklist.pdf", reportPdf);
check(r.status === 200 && r.body.path === "sepa-checklists/b2606838sepa-timberline-apartments-environmental-checklist.pdf", "SEPA checklist saved by its city name " + JSON.stringify(r));
r = await report("kind=sepa&name=My%20Scan%20(final).PDF&project=B2607178BLDC", reportPdf);
check(r.status === 200 && r.body.path === "sepa-checklists/B2607178BLDC--my-scan-final.pdf", "a renamed checklist filed under its project " + JSON.stringify(r));
check(/SEPA checklist .* for B2607178BLDC/.test(github[github.length - 1].body.message), "commit message names the project");
github = [];
check((await report("kind=sepa&name=scan.pdf", reportPdf)).status === 400, "a checklist with no SEPA number needs a project");
check((await report("kind=sepa&name=b2606838sepa.pdf&project=../x", reportPdf)).status === 400, "bad project id refused");
check((await report("kind=sepa&name=b2606838sepa.pdf", new TextEncoder().encode("hello"))).status === 415, "a non-PDF checklist refused");
check(github.length === 0, "nothing committed for refused checklists");
env.EXISTS = 1;
r = await report("kind=weekly&date=2026-11-23", reportPdf);
check(r.status === 409 && /already uploaded/.test(r.body.error), "existing report not replaced");
delete env.EXISTS;

// ---- reader error reports (#79): /oops is public, /api/errors isn't ----
const errStore = new Map();
const EMEDIA = {
  async put(key, body) { errStore.set(key, typeof body === "string" ? body : new TextDecoder().decode(body)); },
  async get(key) { return errStore.has(key) ? { text: async () => errStore.get(key) } : null; },
  async list({ prefix, limit }) { return { objects: [...errStore.keys()].filter((k) => k.startsWith(prefix)).slice(0, limit).map((key) => ({ key })) }; },
};
const post = (body, headers) => oops.onRequestPost({ env: { MEDIA: EMEDIA },
  request: new Request("https://projects.spokanerising.com/oops", { method: "POST", headers, body: typeof body === "string" ? body : JSON.stringify(body) }) });
const site = { origin: "https://projects.spokanerising.com", "content-type": "application/json" };
check((await post({ message: "TypeError: x is undefined", source: "/app.js", line: 12, page: "/", ua: "Test" }, site)).status === 204, "a report is kept");
check((await post({ message: "from elsewhere" }, { ...site, origin: "https://evil.example" })).status === 403, "other sites' reports refused");
check((await post("x".repeat(5000), site)).status === 413, "big reports refused");
check((await post("not json", site)).status === 400, "junk refused");
check((await post({ message: "" }, site)).status === 400, "empty refused");
check((await post({ message: "TypeError: x is undefined", page: "/stats" }, { ...site, origin: "https://abc123.spokane-in-progress.pages.dev" })).status === 204, "previews may report");
check((await post({ "csp-report": { "document-uri": "https://projects.spokanerising.com/?q=secret", "effective-directive": "connect-src", "blocked-uri": "https://new.example" } },
                  { "content-type": "application/csp-report" })).status === 204, "a CSP report is kept");
const keys = [...errStore.keys()];
check(keys.length === 3 && keys.every((k) => /^_errors\/\d{4}-\d\d-\d\d\/\w+-[0-9a-f]{6}\.json$/.test(k)), "kept under _errors/<day>/ " + keys);
check(!/secret/.test([...errStore.values()].join("")), "no query strings kept");
r = await call(errs.onRequestGet, { tok: token({}), e: { ...env, MEDIA: EMEDIA } });
check(r.status === 200 && r.body.reports === 3, "listed for the editor " + JSON.stringify(r.body));
const top = r.body.errors.find((e) => e.message === "TypeError: x is undefined");
check(top && top.count === 2 && top.pages.join() === "/,/stats", "grouped by message " + JSON.stringify(top));
check(r.body.errors.some((e) => e.kind === "csp" && /connect-src: https:\/\/new\.example/.test(e.message)), "CSP reports listed");
check((await call(errs.onRequestGet, { e: { ...env, MEDIA: EMEDIA } })).status === 401, "the list needs the editor's sign-in");
// ---- reports kept 90 days (#96): the first report of a day sweeps older ones ----
const sw = new Map([["_errors/2026-01-01/a.json", "{}"], ["_errors/2026-03-04/b.json", "{}"], ["_errors/2026-03-05/c.json", "{}"],
                    ["_errors/2026-06-01/d.json", "{}"], ["_errors/.swept/2026-06-02", ""], ["photo.jpg", "x"]]);
const SB = {
  async head(k) { return sw.has(k) ? {} : null; },
  async put(k, v) { sw.set(k, v); },
  async list({ prefix }) { return { objects: [...sw.keys()].filter((k) => k.startsWith(prefix)).map((key) => ({ key })), truncated: false }; },
  async delete(ks) { for (const k of [].concat(ks)) sw.delete(k); },
};
const june3 = new Date("2026-06-03T12:00:00Z");   // 90 days back: March 5
check((await oops.sweep(SB, june3)) === 3, "three old things swept");
check(!sw.has("_errors/2026-01-01/a.json") && !sw.has("_errors/2026-03-04/b.json") && sw.has("_errors/2026-03-05/c.json") && sw.has("_errors/2026-06-01/d.json"), "older than 90 days gone, the rest kept " + [...sw.keys()]);
check(sw.has("photo.jpg") && sw.has("_errors/.swept/2026-06-03") && !sw.has("_errors/.swept/2026-06-02"), "photos untouched; one marker, today's");
check((await oops.sweep(SB, june3)) === 0, "once a day");
check(oops.KEEP_DAYS === 90, "90 days, as /privacy says");
// ---- /api/linkinfo (#88): the article's own tags, for "Fill in from link" ----
const li = await import("./linkinfo.mjs");
const page = `<html><head><title>Old title | The Inlander</title>
  <meta content="Spokane Rising: The &#8216;missing middle&#8217; arrives | The Inlander" property="og:title">
  <meta property="og:site_name" content="The Inlander">
  <meta property="article:published_time" content="2026-11-03T08:00:00-08:00"></head><body>…</body></html>`;
let tg = li.readTags(page);
check(tg.headline === "Spokane Rising: The ‘missing middle’ arrives" && tg.outlet === "The Inlander" && tg.date === "2026-11-03", "tags read " + JSON.stringify(tg));
tg = li.readTags(`<title>Plain page</title><script type="application/ld+json">{"datePublished":"2025-06-01T00:00:00Z"}</script>`);
check(tg.headline === "Plain page" && tg.date === "2025-06-01" && tg.outlet === "", "title and JSON-LD date " + JSON.stringify(tg));
const realFetch = globalThis.fetch;
let asked = [];
globalThis.fetch = async (url) => { asked.push(String(url)); return new Response(page, { headers: { "content-type": "text/html" } }); };
const ask = async (url) => { const res = await li.onRequestPost({ request: new Request("https://x/api/linkinfo", { method: "POST", body: JSON.stringify({ url }) }) }); return [res.status, await res.json()]; };
let [st, got] = await ask("https://www.inlander.com/news/x");
check(st === 200 && got.date === "2026-11-03" && asked.length === 1, "linkinfo answers " + JSON.stringify(got));
for (const badUrl of ["http://localhost/x", "http://169.254.169.254/latest", "file:///etc/passwd", "https://[::1]/", "not a url"]) {
  [st] = await ask(badUrl);
  check(st === 400, "refused " + badUrl);
}
check(asked.length === 1, "refused links are never fetched");
globalThis.fetch = async () => new Response("nope", { status: 403 });
[st, got] = await ask("https://paywalled.example/a");
check(st === 502 && /403/.test(got.error), "a site that refuses says so");
globalThis.fetch = async () => new Response("<html><body>no tags</body></html>");
[st] = await ask("https://bare.example/a");
check(st === 422, "no tags: nothing to fill");
globalThis.fetch = realFetch;

console.log(`${ok} checks passed`);
"""

d = tempfile.mkdtemp(prefix="funcs-")
for name in ("_middleware", "edit", "me", "upload", "project", "report", "merge", "chart-notes", "page-text"):
    shutil.copy(os.path.join(FUNCS, f"{name}.js"), os.path.join(d, f"{name}.mjs"))
open(os.path.join(d, "split.mjs"), "w").write(open(os.path.join(FUNCS, "split.js")).read().replace('"./merge.js"', '"./merge.mjs"'))
shutil.copy(os.path.join(FUNCS, "..", "media", "[[path]].js"), os.path.join(d, "media.mjs"))
shutil.copy(os.path.join(FUNCS, "..", "oops.js"), os.path.join(d, "oops.mjs"))
shutil.copy(os.path.join(FUNCS, "errors.js"), os.path.join(d, "errors.mjs"))
shutil.copy(os.path.join(FUNCS, "linkinfo.js"), os.path.join(d, "linkinfo.mjs"))
open(os.path.join(d, "run.mjs"), "w").write(SCRIPT)
result = subprocess.run(["node", "run.mjs"], cwd=d, capture_output=True, text=True)
print(result.stdout.strip() or result.stderr.strip())
sys.exit(result.returncode or (0 if "checks passed" in result.stdout else 1))
