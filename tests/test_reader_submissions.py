"""Readers' suggested edits and photos (issue 269): /suggest (public) and
/api/inbox (the editor's) run in Node with a fake bucket, Turnstile and
GitHub; the readerPhotos field in edits.py; the Photos from readers strip and
the Suggest an edit button on project pages; the reader's form (suggest.js)
and the From readers tab on /admin/ (admin/readers.js) in a browser."""
import io, json, os, re, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import make_site, wire, SITE, REPO
sys.path.insert(0, REPO)
import edits
import pages
from playwright.sync_api import sync_playwright
from PIL import Image

ok = 0
def check(cond, msg):
    global ok
    if not cond:
        raise AssertionError(msg)
    ok += 1

FUNCS = os.path.join(REPO, "functions")

# ---- the functions, in Node ------------------------------------------------------
SCRIPT = r"""
const sg = await import("./suggest.mjs");
const inbox = await import("./inbox.mjs");
let ok = 0;
const check = (cond, what) => { if (!cond) { console.log("FAIL: " + what); process.exit(1); } ok++; };

const store = new Map();
const bucket = {
  async put(key, body) { store.set(key, typeof body === "string" ? new TextEncoder().encode(body) : new Uint8Array(body instanceof ArrayBuffer ? body : body.buffer ? body.buffer.slice(body.byteOffset, body.byteOffset + body.byteLength) : body)); },
  async get(key) {
    if (!store.has(key)) return null;
    const b = store.get(key);
    return { text: async () => new TextDecoder().decode(b), arrayBuffer: async () => b.slice().buffer, body: b };
  },
  async head(key) { return store.has(key) ? {} : null; },
  async delete(keys) { for (const k of [].concat(keys)) store.delete(k); },
  async list({ prefix, limit = 1000 }) { return { objects: [...store.keys()].filter((k) => k.startsWith(prefix)).sort().slice(0, limit).map((key) => ({ key })), truncated: false }; },
};
let human = true, github = [];
globalThis.fetch = async (url, init = {}) => {
  url = String(url);
  if (url.includes("turnstile/v0/siteverify")) return new Response(JSON.stringify({ success: human && init.body.get("response") === "tok" }));
  if (url.startsWith("https://api.github.com/")) {
    github.push({ url, method: init.method, body: JSON.parse(init.body) });
    return new Response(JSON.stringify({ commit: { sha: "c1" }, content: { sha: "f1" } }), { status: init.method === "PUT" ? 201 : 200 });
  }
  throw new Error("unexpected fetch " + url);
};
const env = { MEDIA: bucket, TURNSTILE_SECRET: "s3cret", GITHUB_TOKEN: "gh" };
const SITE = "https://projects.spokanerising.com";

// A JPEG with an EXIF segment holding a made-up GPS tag.
const jpeg = (extra = 0) => new Uint8Array([0xff, 0xd8,
  0xff, 0xe0, 0, 6, 0x4a, 0x46, 0x49, 0x46,                         // APP0 JFIF
  0xff, 0xe1, 0, 12, 0x45, 0x78, 0x69, 0x66, 0, 0, 0x47, 0x50, 0x53, 0x21,  // APP1 "Exif..GPS!"
  0xff, 0xdb, 0, 4, 1, 2,                                          // a table
  0xff, 0xda, 0, 4, 9, 9, ...new Array(extra).fill(7), 0xff, 0xd9]);
function post(fields, { origin = SITE, photos = [], e = env } = {}) {
  const form = new FormData();
  for (const [k, v] of Object.entries(fields)) form.append(k, v);
  photos.forEach((b, i) => form.append("photo", new Blob([b], { type: "image/jpeg" }), `p${i}.jpg`));
  const request = new Request(SITE + "/suggest", { method: "POST", headers: { origin, "cf-connecting-ip": "203.0.113.9" }, body: form });
  return sg.onRequestPost({ request, env: e });
}
const base = { project: "city-b1", name: "Clarke Avenue Apartments", "cf-turnstile-response": "tok",
               changes: JSON.stringify({ stories: { from: "3", to: "4" }, units: { from: "30", to: "30" } }), note: "Framing is up" };

// stripJpeg: the EXIF segment goes, the rest stays.
const clean = sg.stripJpeg(jpeg());
check(clean && !new TextDecoder("latin1").decode(clean).includes("Exif") && clean[0] === 0xff && clean[1] === 0xd8, "EXIF cut from a JPEG");
check(new TextDecoder("latin1").decode(clean).includes("JFIF"), "the rest kept");
check(sg.stripJpeg(new TextEncoder().encode("RIFF....WEBP")) === null, "not a JPEG: refused");

check((await post(base, { origin: "https://evil.example" })).status === 403, "other sites refused");
check((await post(base, { e: { MEDIA: bucket } })).status === 503, "off until the Turnstile secret is set");
check((await post({ ...base, "cf-turnstile-response": "nope" })).status === 403, "failed spam check refused");
check((await post({ ...base, changes: "{}", note: "" })).status === 400, "nothing to send");
check((await post({ ...base, changes: JSON.stringify({ units: { from: "30", to: "lots" } }) })).status === 400, "homes must be a number");
check((await post({ ...base, email: "not an email" })).status === 400, "bad email refused");
check((await post(base, { photos: [jpeg()] })).status === 400, "photos need the permission tick");
check((await post({ ...base, permission: "yes" }, { photos: [jpeg(), jpeg(), jpeg(), jpeg()] })).status === 400, "at most 3 photos");
check((await post({ ...base, permission: "yes" }, { photos: [new TextEncoder().encode("GIF89a")] })).status === 415, "only JPEGs");
check(![...store.keys()].some((k) => k.startsWith("_inbox/s/")), "nothing kept from refused ones");

let r = await post({ ...base, permission: "yes", credit: "Maya R.", email: "maya@example.com" }, { photos: [jpeg(), jpeg(5)] });
check(r.status === 200, "a good suggestion is kept " + r.status);
const subKey = [...store.keys()].find((k) => k.startsWith("_inbox/s/"));
const sub = JSON.parse(new TextDecoder().decode(store.get(subKey)));
check(/^_inbox\/s\/\d{8}T\d{6}Z-[0-9a-f]{8}\.json$/.test(subKey), "kept under _inbox/s/ " + subKey);
check(JSON.stringify(sub.changes) === JSON.stringify({ stories: { from: "3", to: "4" } }), "only real changes kept " + JSON.stringify(sub.changes));
check(sub.photos.length === 2 && sub.credit === "Maya R." && sub.email === "maya@example.com", "photos, credit and email kept");
const photoKey = `_inbox/p/${sub.id}-1.jpg`;
check(store.has(photoKey) && !new TextDecoder("latin1").decode(store.get(photoKey)).includes("Exif"), "photo kept without its EXIF");
check(![...store.keys()].some((k) => /^[^_]/.test(k)), "nothing where /media/ serves it");
const rate = [...store.keys()].find((k) => k.startsWith("_inbox/.rate/"));
check(rate && !rate.includes("203.0.113.9"), "the visitor count is a hash, never the address");
for (let i = 0; i < 7; i++) await post(base);
check((await post(base)).status === 429, "8 a day per visitor");
for (const k of [...store.keys()]) if (k.startsWith("_inbox/s/") && k !== subKey) store.delete(k);

// /api/inbox
const call = async (method, body, q = "") => {
  const request = new Request(SITE + "/api/inbox" + q, { method, body: body ? JSON.stringify(body) : undefined });
  const res = await (method === "GET" ? inbox.onRequestGet : inbox.onRequestPost)({ request, env, data: { email: "spokanerising@gmail.com" } });
  return { status: res.status, body: res.headers.get("content-type").includes("json") ? await res.json() : await res.arrayBuffer() };
};
r = await call("GET");
check(r.status === 200 && r.body.waiting.length === 1 && r.body.waiting[0].id === sub.id && r.body.done.length === 0, "waiting listed");
r = await call("GET", null, `?photo=${sub.id}-1`);
check(r.status === 200 && r.body.byteLength > 10, "a waiting photo shows on /admin/");
check((await call("GET", null, "?photo=../../x")).status === 404, "only inbox photos");
check((await call("POST", { action: "publish", id: sub.id, set: {}, photos: [] })).status === 400, "nothing ticked, nothing published");
check((await call("POST", { action: "publish", id: "x" })).status === 400, "unknown id");

const before = [{ url: "/media/city-b1/20261101T000000Z-aaaaaaaa.jpg", credit: "Dan", date: "2026-11-01" }];
r = await call("POST", { action: "publish", id: sub.id, set: { stories: "4", hidden: true }, was: { stories: 3 }, photos: [2], main: 2, base: before });
check(r.status === 200 && r.body.photos.length === 1 && r.body.photos[0].n === 2, "published " + JSON.stringify(r.body));
const pub = r.body.photos[0];
check(/^city-b1\/[0-9TZ]{16}-[0-9a-f]{8}\.jpg$/.test(pub.key) && store.has(pub.key), "photo copied where /media/ serves it " + pub.key);
const put = github.at(-1);
check(put.method === "PUT" && /data\/edits\/\d{4}\/\d{2}\/.+-city-b1-[0-9a-f]{6}\.json$/.test(put.url), "saved as an edit file");
const rec = JSON.parse(Buffer.from(put.body.content, "base64").toString());
check(rec.set.stories === 4 && !("hidden" in rec.set) && rec.was.stories === 3, "the ticked change, nothing else " + JSON.stringify(rec.set));
check(rec.set.readerPhotos.length === 2 && rec.set.readerPhotos[1].url === pub.url && rec.set.readerPhotos[1].credit === "Maya R."
      && JSON.stringify(rec.was.readerPhotos) === JSON.stringify(before), "the photo added to the project's reader photos");
check(rec.set.imageUrl === pub.url && rec.set.imagePermission === "granted" && rec.set.imageCredit === "Maya R.", "and made the main photo");
check(/From a reader \(Maya R\.\)/.test(rec.note) && /Framing is up/.test(rec.note) && !rec.note.includes("maya@"), "the note says where it came from, without the email");
check(!store.has(subKey), "no longer waiting");
r = await call("GET");
check(r.body.waiting.length === 0 && r.body.done.length === 1 && r.body.done[0].action === "published" && /stories, 1 photo/.test(r.body.done[0].summary), "done today " + JSON.stringify(r.body.done));

r = await call("POST", { action: "undo", id: sub.id });
const del = github.at(-1);
check(r.status === 200 && del.method === "DELETE" && del.body.sha === "f1" && del.url === put.url, "undo takes the edit back");
r = await call("GET");
check(r.body.waiting.length === 1 && r.body.done.length === 0, "and it waits again");
check((await call("POST", { action: "reject", id: sub.id })).status === 200, "rejected");
r = await call("GET");
check(r.body.waiting.length === 0 && r.body.done[0].action === "rejected", "rejected is done too");
check((await call("POST", { action: "undo", id: sub.id })).status === 200 && (await call("GET")).body.waiting.length === 1, "and can be undone");

// The daily sweep: yesterday's done list and counts go; old waiting ones too.
await call("POST", { action: "reject", id: sub.id });
const tomorrow = new Date(Date.now() + 86400000);
check((await sg.sweep(bucket, tomorrow)) > 0 && ![...store.keys()].some((k) => k.startsWith("_inbox/d/") || k.startsWith("_inbox/.rate/") || k.startsWith("_inbox/p/")),
      "next day: done list, its photos and counts swept " + [...store.keys()]);
await bucket.put("_inbox/s/20260101T000000Z-0000aaaa.json", "{}");
await bucket.put("_inbox/p/20260101T000000Z-0000aaaa-1.jpg", "x");
await sg.sweep(bucket, new Date("2026-06-01T12:00:00Z"));
check(!store.has("_inbox/s/20260101T000000Z-0000aaaa.json") && !store.has("_inbox/p/20260101T000000Z-0000aaaa-1.jpg"), "waiting over 90 days: deleted");

// Seen this site lately? (issue 441)
store.clear(); github = [];
let ipn = 10;
const tap = (seen, status = "Pre-Application", ip = `203.0.113.${ipn++}`) => {
  const form = new FormData();
  for (const [k, v] of Object.entries({ project: "city-b9", name: "Stirling Heights", seen, status, "cf-turnstile-response": "tok" })) form.append(k, v);
  return sg.onRequestPost({ request: new Request(SITE + "/suggest", { method: "POST", headers: { origin: SITE, "cf-connecting-ip": ip }, body: form }), env });
};
const cards = async () => (await call("GET")).body.waiting;
check((await tap("maybe")).status === 400 && (await tap("open", "Nonsense")).status === 400, "only the three answers, on a real stage");
check((await tap("nothing")).status === 200 && (await cards()).length === 0, "an answer that agrees with the site makes no card");
await tap("construction"); await tap("construction", "Pre-Application", "203.0.113.200"); await tap("open", "Pre-Application", "203.0.113.200");
await tap("nothing");
let c = await cards();
check(c.length === 1 && c[0].seen.construction === 2 && c[0].seen.nothing === 1 && !c[0].seen.open, "one card per project; one answer a day per visitor " + JSON.stringify(c));
check(c[0].changes.status.from === "Pre-Application" && c[0].changes.status.to === "Under Construction", "suggests what most said");
check(!JSON.stringify([...store.keys()]).includes("203.0.113"), "no addresses kept");
await call("POST", { action: "reject", id: c[0].id });
await tap("construction");
check((await cards()).length === 0, "a rejected answer doesn't come straight back");
await call("POST", { action: "undo", id: c[0].id });
await tap("construction");
c = await cards();
check(c.length === 1 && c[0].seen.construction === 3, "after Undo, answers join the same card");
r = await call("POST", { action: "publish", id: c[0].id, set: { status: "Under Construction" }, was: { status: "Pre-Application" } });
const said = JSON.parse(Buffer.from(github.at(-1).body.content, "base64").toString());
check(r.status === 200 && said.set.status === "Under Construction" && said.note === "From readers who've seen the site: 3 said under construction, 1 said nothing yet.", "published as an edit " + JSON.stringify(said));
check(sg.seenStage("nothing", "Under Construction") === "Approved" && sg.seenStage("nothing", "Stalled") === "", "nothing yet only disagrees with under construction");
await sg.sweep(bucket, new Date(Date.now() + 100 * 86400000));
check(![...store.keys()].some((k) => k.startsWith("_inbox/seen/")), "its marks are swept too");
console.log(`${ok} checks passed`);
"""

d = tempfile.mkdtemp(prefix="suggest-")
shutil.copy(os.path.join(FUNCS, "suggest.js"), os.path.join(d, "suggest.mjs"))
shutil.copy(os.path.join(FUNCS, "api", "edit.js"), os.path.join(d, "edit.mjs"))
open(os.path.join(d, "inbox.mjs"), "w").write(open(os.path.join(FUNCS, "api", "inbox.js")).read()
                                             .replace('"./edit.js"', '"./edit.mjs"').replace('"../suggest.js"', '"./suggest.mjs"'))
open(os.path.join(d, "run.mjs"), "w").write(SCRIPT)
res = subprocess.run(["node", "run.mjs"], cwd=d, capture_output=True, text=True)
out = res.stdout.strip() or res.stderr.strip()
check(res.returncode == 0 and "checks passed" in res.stdout, out)
node_checks = int(re.search(r"(\d+) checks passed", out).group(1))
check(open(os.path.join(REPO, "_routes.json")).read().count('"/suggest"') == 1, "/suggest runs its function")

# ---- edits.py: readerPhotos ------------------------------------------------------
good = [{"url": "/media/city-b1/20261207T081453Z-0a1b2c3d.jpg", "credit": "", "date": "2026-12-06"}]
check(edits.read_value("readerPhotos", good, None) == [{"url": good[0]["url"], "credit": "a reader", "date": "2026-12-06"}], "blank credit reads 'a reader'")
for bad in ([{"url": "https://evil.example/x.jpg"}], [{"url": "/media/city-b1/../x.jpg"}], "nope"):
    try:
        edits.read_value("readerPhotos", bad, None); check(False, f"refused {bad}")
    except edits.Bad:
        check(True, "")
check(edits.read_value("readerPhotos", None, None) == [], "blank: none")
p = {"id": "city-b1", "name": "Clarke"}
edits.apply_to(p, {"readerPhotos": good}, {"readerPhotos": "2026-12-07T08:00:00Z"}, lambda s: 0)
check(p["readerPhotos"] == good, "applied to the project")

# ---- the project page's markup ---------------------------------------------------
check(pages.reader_photos({"id": "x", "name": "X"}) == "" and pages.reader_photos({"readerPhotos": [{"url": "https://evil.example/a.jpg"}]}) == "",
      "no strip without a reader photo of the site's own")
two = pages.reader_photos({"id": "x", "name": "Clarke", "readerPhotos": [
    {"url": "/media/x/20261101T000000Z-aaaaaaaa.jpg", "credit": "Dan", "date": "2026-11-01"},
    {"url": "/media/x/20261204T000000Z-bbbbbbbb.jpg", "credit": "Maya R.", "date": "2026-12-04"}]})
check(two.index("Maya R.") < two.index("Dan") and "Dec. 4, 2026 · Photo: Maya R." in two and "-w480.webp" in two, "newest first, dated and credited")
check('loading="lazy"' in two and 'alt="Photo of Clarke from a reader"' in two and "data-suggest-photo hidden" in two, "lazy, described, Add a photo hidden until the script")
btn = pages.suggest_button({"id": "x", "name": "Clarke", "status": "Under Construction", "units": 30, "stories": 3,
                            "fields": [{"label": "Developer", "value": "Brian Walters"}]})
info = json.loads(__import__("html").unescape(re.search(r"data-suggest='([^']+)'", btn).group(1)))
check(info["units"] == "30" and info["developer"] == "Brian Walters" and info["architect"] == "" and " hidden>" in btn
      and ["Pre-Application", "Under exploration"] in info["stages"], "the button carries what the page shows")

# ---- in a browser ----------------------------------------------------------------
def photo_with_exif():
    im = Image.new("RGB", (3000, 2000), (90, 120, 160))
    exif = Image.Exif(); exif[0x010F] = "SECRETCAMERA"
    buf = io.BytesIO(); im.save(buf, "JPEG", exif=exif.tobytes()); return buf.getvalue()

FAKE_TURNSTILE = "window.turnstile={render(el,o){setTimeout(()=>o.callback('tok'),20);return 'w1'},reset(){}};"
site, _ = make_site()
with sync_playwright() as pw:
    b = pw.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844})
    pg = ctx.new_page(); errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    wire(pg, site)
    pid = next(x for x in os.listdir(os.path.join(site, "p")) if os.path.isfile(os.path.join(site, "p", x, "index.html")))
    # Off (a blank site key): the button stays hidden; the email link stands.
    js = open(os.path.join(site, "suggest.js")).read()
    key = re.findall(r'const SITE_KEY = "([^"]*)";', js)
    check(len(key) == 1 and re.fullmatch(r"(0x[0-9A-Za-z_-]{10,})?", key[0]), "one site key to set, a Turnstile one")
    open(os.path.join(site, "suggest.js"), "w").write(js.replace(f'const SITE_KEY = "{key[0]}";', 'const SITE_KEY = "";'))
    pg.goto(f"{SITE}/p/{pid}/")
    check(pg.locator("[data-suggest]").count() == 1 and pg.locator("[data-suggest]").is_hidden(), "off: no button")
    check(pg.locator(".pfoot__fix a").inner_text() == "Send a correction", "off: the email link stands")

    # On: the reader's form.
    open(os.path.join(site, "suggest.js"), "w").write(js.replace(f'const SITE_KEY = "{key[0]}";', 'const SITE_KEY = "test-key";'))
    pg.route("https://challenges.cloudflare.com/**", lambda r: r.fulfill(status=200, body=FAKE_TURNSTILE, content_type="text/javascript"))
    sent = []
    def suggest(route):
        sent.append(route.request.post_data_buffer)
        route.fulfill(status=200, content_type="application/json", body='{"ok":true}')
    pg.route(f"{SITE}/suggest", suggest)
    pg.goto(f"{SITE}/p/{pid}/")
    check(pg.locator("[data-suggest]").is_visible() and pg.locator(".pfoot__fix a").inner_text() == "Suggest an edit", "on: button, and the foot link opens the form")
    pg.click("[data-suggest]")
    check(pg.locator("dialog.sg[open]").is_visible(), "the form opens")
    pg.click(".sg__send")
    check("Change a field" in pg.inner_text(".sg__err") and not sent, "nothing to send: says so")
    was = pg.input_value("#sg-stories")
    pg.fill("#sg-stories", "17")
    check(pg.locator('[data-key="stories"].is-changed').count() == 1 and f"Was {was or 'blank'}" in pg.inner_text('[data-key="stories"] .sg__was'), "a changed field is marked")
    pg.click('[data-key="stories"] .sg__undo')
    check(pg.input_value("#sg-stories") == was and pg.locator('[data-key="stories"] .sg__was').is_hidden(), "undo puts it back")
    pg.fill("#sg-stories", "17")
    pg.fill("#sg-note", "Framing is up.")
    pg.set_input_files(".sg input[type=file]", [{"name": "a.jpg", "mimeType": "image/jpeg", "buffer": photo_with_exif()}] * 4)
    pg.wait_for_function("document.querySelectorAll('.sg__thumbs li').length === 3")
    check("Up to 3" in pg.inner_text(".sg__err") and pg.locator(".sg__add").is_hidden(), "three photos at most")
    pg.click(".sg__thumbs li:first-child button")
    check(pg.locator(".sg__thumbs li").count() == 2 and pg.locator(".sg__add").is_visible(), "a photo can be removed")
    pg.click(".sg__body .sg__send")
    check("Tick the box" in pg.inner_text(".sg__err") and not sent, "photos need the tick")
    pg.check(".sg input[name=permission]")
    pg.fill("#sg-credit", "Maya R.")
    pg.click(".sg__body .sg__send")
    pg.wait_for_selector(".sg__done:not([hidden])")
    body = sent[0]
    check(b"SECRETCAMERA" not in body and b"Exif" not in body, "photos leave without their camera data")
    check(body.count(b'name="photo"') == 2 and b'"stories":{"from":"' + was.encode() + b'","to":"17"}' in body, "two photos and the change sent")
    check(b"Maya R." in body and b"tok" in body and b'name="permission"' in body, "credit, permission and the spam check sent")
    shot = pg.evaluate("Math.max(...[...document.querySelectorAll('.sg *')].map(e => e.getBoundingClientRect().right))")
    check(shot <= 391, f"the form fits a phone ({shot})")
    pg.click(".sg__close")
    check(pg.locator(".sacts [data-suggest-photo]").is_visible(), "Add a photo beside Suggest an edit on the page")
    with pg.expect_file_chooser() as fc:
        pg.click(".sacts [data-suggest-photo]")
    check(fc.value.is_multiple() and pg.locator("dialog.sg[open]").is_visible(), "Add a photo opens the form and the photo picker")
    pg.keyboard.press("Escape")

    # The map's project panel, on a phone (from the list or a pin): the same form.
    pg.goto(f"{SITE}/?p={pid}")
    pg.wait_for_selector("#detail-body .pacts")
    name = pg.locator("#detail-body h2").first.inner_text()
    check(pg.locator(".pacts [data-suggest-act=photo]").is_visible() and pg.locator(".pacts [data-suggest-act=edit]").is_visible(), "both buttons in the panel")
    with pg.expect_file_chooser() as fc:
        pg.click(".pacts [data-suggest-act=photo]")
    check(pg.locator("dialog.sg[open]").is_visible() and name in pg.inner_text("dialog.sg .sg__bar"), "Add a photo in the panel: the form for that project, picker open")
    fc.value.set_files([{"name": "a.jpg", "mimeType": "image/jpeg", "buffer": photo_with_exif()}])
    pg.wait_for_selector(".sg__thumbs li")
    check(pg.locator(".sg__perm").is_visible(), "the chosen photo is in the form")
    pg.keyboard.press("Escape")
    pg.click("#detail-tools [data-correction]")
    check(pg.locator("dialog.sg[open]").is_visible() and pg.locator(".sg__thumbs li").count() == 1, "the envelope opens the same form, photo kept")
    pg.keyboard.press("Escape")
    pg.wait_for_selector("#pfull .pfoot__fix a")
    check(pg.locator("#pfull .pfoot__fix a").inner_text() == "Suggest an edit", "Full details' foot link opens the form too")
    wide = pg.evaluate("Math.max(...[...document.querySelectorAll('.pacts *')].map(e => e.getBoundingClientRect().right))")
    check(wide <= 390, f"the buttons fit a phone ({wide})")

    # Seen this site lately? (issue 441): only on quiet projects; one tap sends it.
    data = json.load(open(os.path.join(site, "projects.json")))
    a, c = [p for p in data["projects"] if p["status"] == "Pre-Application"][:2]
    today = data["builtAt"][:10]
    a["lastFiling"], c["lastFiling"] = f"{int(today[:4]) - 1}{today[4:8]}01", today
    json.dump(data, open(os.path.join(site, "projects.json"), "w"))
    pages.write_all(data["projects"], site, SITE, data.get("totals"))
    pg.goto(f"{SITE}/p/{c['id']}/")
    check(pg.locator("[data-seen]").count() == 0, "not asked on a project the city filed on lately")
    pg.goto(f"{SITE}/p/{a['id']}/")
    check(pg.locator("[data-seen]").is_visible() and "Quiet for 1" in pg.inner_text(".track__fresh"), "asked on a quiet one, under how long it's been quiet")
    check(pg.locator("script[src*=turnstile]").count() == 0, "the spam check waits for a tap")
    n = len(sent)
    pg.locator("[data-seen]").screenshot(path=os.path.join(REPO, "tests", ".shots", "seen-phone.png"))
    pg.click("[data-say=construction]")
    pg.wait_for_function("document.querySelector('.seen__note').textContent.startsWith('Thanks')")
    check(len(sent) == n + 1 and b'name="seen"' in sent[-1] and b"construction" in sent[-1] and b"Pre-Application" in sent[-1], "the answer sent, once")
    check(pg.get_attribute("[data-say=construction]", "aria-pressed") == "true" and pg.locator("[data-say=open]").is_disabled(), "it stays picked")
    wide = pg.evaluate("Math.max(...[...document.querySelectorAll('.seen *')].map(e => e.getBoundingClientRect().right))")
    check(wide <= 390, f"it fits a phone ({wide})")

    # /admin/'s From readers tab.
    admin = b.new_context(viewport={"width": 1280, "height": 900}).new_page()
    wire(admin, site)
    shutil.copytree(os.path.join(REPO, "admin"), os.path.join(site, "admin"), dirs_exist_ok=True)
    W = [{"id": "20261207T060000Z-0a0b0c0d", "at": "2026-12-07T06:00:00Z", "project": pid, "name": "Clarke Avenue Apartments",
          "changes": {"stories": {"from": "3", "to": "4"}, "developer": {"from": "Brian Walters", "to": "Walters Development"}},
          "note": "Framing is up", "source": "", "credit": "Maya R.", "email": "maya@example.com",
          "photos": [{"n": 1, "bytes": 9}, {"n": 2, "bytes": 9}]},
         {"id": "20261207T070000Z-0e0f0a0b", "at": "2026-12-07T07:00:00Z", "project": pid, "name": "Hamblen Condos",
          "changes": {}, "note": "This one isn't happening.", "source": "https://example.org/x", "credit": "", "email": "", "photos": []}]
    state = {"waiting": W, "done": []}
    posted = []
    grey = open(os.path.join(REPO, "og-card.png"), "rb").read()
    def api(route):
        url = route.request.url
        if url.endswith("/api/me"):
            return route.fulfill(status=200, content_type="application/json", body='{"email":"spokanerising@gmail.com"}')
        if "/api/inbox?photo=" in url:
            return route.fulfill(status=200, content_type="image/png", body=grey)
        if "/api/inbox" in url and route.request.method == "POST":
            body = json.loads(route.request.post_data); posted.append(body)
            state["waiting"] = [x for x in state["waiting"] if x["id"] != body["id"]]
            state["done"] = [{"id": body["id"], "action": "published", "at": "2026-12-07T08:00:00Z", "project": pid, "name": "Clarke Avenue Apartments", "summary": "stories, 1 photo"}]
            return route.fulfill(status=200, content_type="application/json", body='{"ok":true,"photos":[]}')
        if "/api/inbox" in url:
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(state))
        route.fulfill(status=200, content_type="application/json", body="{}")
    admin.route(f"{SITE}/api/**", api)
    admin.goto(f"{SITE}/admin/")
    admin.wait_for_selector(".rv .card")
    check(admin.get_attribute("#tab-readers", "aria-selected") == "true" and admin.url.endswith("#readers"), "opens on From readers when some are waiting")
    check(admin.inner_text("#n-readers") == "2" and admin.inner_text("#rv-h") == "2 suggestions to review", "counted")
    first = admin.locator(".rv .card").first
    check("Stories" in first.inner_text() and first.locator(".chg").count() == 2 and first.locator(".ph li").count() == 2, "changes and photos on one card")
    check(first.locator("a[href^='mailto:maya@example.com']").count() == 1, "reply by email when they gave one")
    second = admin.locator(".rv .card").nth(1)
    check(second.locator("text=Open the project to edit").count() == 1 and second.locator("text=Dismiss").count() == 1, "a note alone: open the project, or dismiss")
    first.locator('.chg[data-key="developer"] .chg__use input').uncheck()
    first.locator('.ph li[data-n="1"] [data-leave]').check()
    first.locator('.ph li[data-n="2"] [data-main]').check()
    first.locator("[data-act=tweak]").click()
    first.locator('.chg[data-key="stories"] .chg__edit input').fill("5")
    first.locator("[data-act=publish]").click()
    admin.wait_for_selector(".rv .done")
    sent_admin = posted[0]
    check(sent_admin["set"] == {"stories": "5"} and sent_admin["was"] == {"stories": 3}, "publishes the ticked change, as changed " + json.dumps(sent_admin))
    check(sent_admin["photos"] == [2] and sent_admin["main"] == 2, "the kept photo, as the main photo")
    check("Undo" in admin.inner_text("#rv-done") and admin.locator(".rv .card").count() == 1, "moves to Done today, with Undo")
    check(not errors, f"no script errors: {errors}")
    b.close()

print(f"{ok + node_checks - 1} checks passed")
