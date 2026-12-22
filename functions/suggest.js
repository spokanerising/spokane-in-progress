// POST /suggest: a reader's suggested edit, with up to 3 photos (issue 269).
// Public on purpose, like /oops: the form on every project page sends it.
// Nothing a reader sends is shown anywhere until Anthony publishes it from
// /admin/'s From readers tab (/api/inbox).
//
// The body is multipart form data: project, name, changes (JSON: field ->
// {from, to}), note, source, credit, email, permission ("yes" when photos
// come along), the Turnstile token (cf-turnstile-response) and 0 to 3 "photo"
// files. Photos arrive already shrunk and re-saved as JPEG by suggest.js in
// the reader's browser (iPhones can't write WebP), which drops their location
// and camera data; stripJpeg() cuts any that's left. Anything else is refused.
//
// Kept in the R2 bucket bound as MEDIA, under _inbox/, which /media/ never
// serves:
//   _inbox/s/<id>.json          waiting for review
//   _inbox/p/<id>-<n>.jpg       its photos (n = 1 to 3)
//   _inbox/d/<day>/<id>.json    published or rejected (the "Done today" list)
//   _inbox/seen/<project>.json  which waiting card holds the project's quick
//                               answers, or what you last settled
//   _inbox/checked/<project>    empty: a reader answered about it lately
//   _inbox/.rate/<day>/<hash>   how many a visitor sent today (a hash, never the address)
// sweep() (below) clears yesterday's done list and counts, and anything older
// than 90 days, as the Privacy page promises.
//
// Settings (Cloudflare Pages > the project > Settings > Variables and secrets):
//   TURNSTILE_SECRET   secret: the Turnstile widget's secret key. The site key
//                      goes in suggest.js (SITE_KEY), which shows the form
//                      only when it's set.

export const KEEP_DAYS = 90;
export const PER_DAY = 8;          // suggestions per visitor per day
export const MAX_WAITING = 300;    // the inbox is full past this
export const MAX_PHOTOS = 3;
export const MAX_PHOTO_BYTES = 3 * 1024 * 1024;
export const FIELDS = ["status", "units", "stories", "developer", "architect"];
// Quick checks (issue 452): "What's on the site right now?", each answer as a
// stage. The last two are what the question's first version (issue 441) sent.
export const SEEN = { nothing: "", digging: "Under Construction", up: "Under Construction", finished: "Complete",
                      construction: "Under Construction", open: "Complete" };
const FLOORS = /^[1-6]$/;          // "How many stories is it?"; 6 means 6 or more
const CHECKED = "_inbox/checked/";
export const SEEN_PER_DAY = 50;    // quick answers per visitor per day
const SETTLED_DAYS = 60;           // an answer you've dealt with stays quiet this long
const STATUSES = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete", "Stalled"];
const ORIGINS = /^https:\/\/(projects\.spokanerising\.com|[a-z0-9-]+\.spokane-in-progress\.pages\.dev)$/;
const ID = /^[A-Za-z0-9._-]{1,120}$/;
const EMAIL = /^[^\s@<>]{1,100}@[^\s@<>]{1,100}\.[^\s@<>]{2,30}$/;

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
const text = (v, n) => String(v == null ? "" : v).replace(/[\u0000-\u0008\u000b-\u001f]+/g, " ").trim().slice(0, n);

// The Pacific day, so "today" on /admin/ is Anthony's today.
export const day = (d = new Date()) => d.toLocaleDateString("en-CA", { timeZone: "America/Los_Angeles" });

// A JPEG without its metadata. suggest.js re-saves every photo in the
// reader's browser, which already drops it; this makes sure, whatever sent
// it: APP1 (EXIF, with any location, and XMP) and APP13 (IPTC) segments are
// cut. Anything that isn't a JPEG returns null.
export function stripJpeg(b) {
  if (b.length < 4 || b[0] !== 0xff || b[1] !== 0xd8) return null;
  const keep = [b.subarray(0, 2)];
  let i = 2;
  while (i + 4 <= b.length) {
    if (b[i] !== 0xff) return null;
    const marker = b[i + 1];
    if (marker === 0xda) { keep.push(b.subarray(i)); break; }    // start of the image data
    const len = (b[i + 2] << 8) | b[i + 3];
    if (len < 2 || i + 2 + len > b.length) return null;
    if (marker !== 0xe1 && marker !== 0xed) keep.push(b.subarray(i, i + 2 + len));
    i += 2 + len;
  }
  if (keep.length < 2) return null;
  const out = new Uint8Array(keep.reduce((n, k) => n + k.length, 0));
  let at = 0;
  for (const k of keep) { out.set(k, at); at += k.length; }
  return out;
}

async function sha(textIn) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(textIn));
  return [...new Uint8Array(buf)].slice(0, 12).map((x) => x.toString(16).padStart(2, "0")).join("");
}

async function human(env, token, ip) {
  if (!token) return false;
  const form = new FormData();
  form.append("secret", env.TURNSTILE_SECRET);
  form.append("response", token);
  if (ip) form.append("remoteip", ip);
  try {
    const res = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify",
                            { method: "POST", body: form, signal: AbortSignal.timeout(10000) });
    return !!(await res.json()).success;
  } catch {
    return false;
  }
}

function changesFrom(raw) {
  let given;
  try { given = JSON.parse(raw || "{}"); } catch { return null; }
  if (!given || typeof given !== "object" || Array.isArray(given)) return null;
  const out = {};
  for (const key of FIELDS) {
    const c = given[key];
    if (!c || typeof c !== "object") continue;
    const from = text(c.from, 200), to = text(c.to, 200);
    if (to === from) continue;
    if ((key === "units" || key === "stories") && to && !/^\d{1,5}$/.test(to.replace(/,/g, ""))) return null;
    out[key] = { from, to: key === "units" || key === "stories" ? to.replace(/,/g, "") : to };
  }
  return out;
}

const load = async (bucket, key) => {
  const o = await bucket.get(key);
  if (!o) return null;
  try { return JSON.parse(await o.text()); } catch { return null; }
};
const save = (bucket, key, data) => bucket.put(key, JSON.stringify(data), { httpMetadata: { contentType: "application/json" } });
const newId = (now) => {
  const rand = crypto.getRandomValues(new Uint8Array(4)).reduce((s, b) => s + b.toString(16).padStart(2, "0"), "");
  return `${now.toISOString().replace(/\.\d+Z$/, "Z").replace(/[-:]/g, "")}-${rand}`;
};

// What an answer would change the stage to; "" when the site already says so.
// "Nothing yet" only disagrees with a project shown as under construction, and
// not when part of it is finished (part).
export function seenStage(answer, status, part) {
  const to = answer === "nothing" ? (status === "Under Construction" && !part ? "Approved" : "") : SEEN[answer];
  return to === status ? "" : to;
}

// The answer most readers gave, counting answers that mean the same together.
function most(tally, means) {
  const sum = {};
  for (const [k, n] of Object.entries(tally || {})) {
    const v = means(k);
    if (v) sum[v] = (sum[v] || 0) + n;
  }
  return Object.keys(sum).sort((a, b) => sum[b] - sum[a])[0] || "";
}

// One quick answer (issue 452): added to the project's waiting card, or starts
// one. An answer that agrees with the site, or repeats one settled lately,
// needs nobody. answer: what's on the site; floors: how many stories.
async function keepAnswer(bucket, { project, name, answer, floors, status, part }, now) {
  const key = `_inbox/seen/${project}.json`, at = now.toISOString().replace(/\.\d+Z$/, "Z");
  const mark = await load(bucket, key) || {};
  let card = mark.id ? await load(bucket, `_inbox/s/${mark.id}.json`) : null;
  if (!card) {
    const to = answer ? seenStage(answer, status, part) : floors;
    const settled = answer ? mark.settled : mark.floors;
    if (!to || (settled === to && now - new Date(mark.at) < SETTLED_DAYS * 86400000)) return null;
    card = { id: newId(now), at, project, name, seen: {}, changes: {}, note: "", source: "", credit: "", email: "", photos: [] };
    await save(bucket, key, { ...mark, id: card.id });
  }
  if (answer) card.seen[answer] = (card.seen[answer] || 0) + 1;
  else card.floors = { ...card.floors, [floors]: ((card.floors || {})[floors] || 0) + 1 };
  card.last = at;
  // The card suggests what most readers said, of the answers that change something.
  const stage = most(card.seen, (k) => seenStage(k, status, part)), tall = most(card.floors, (k) => k);
  if (stage) card.changes.status = { from: status, to: stage };
  if (tall) card.changes.stories = { from: "", to: tall };
  return save(bucket, `_inbox/s/${card.id}.json`, card);
}

// The projects readers have checked in the last KEEP_DAYS: one empty file for
// each, holding nothing about who.
async function checkedLately(bucket, now) {
  const out = [];
  let cursor;
  do {
    const page = await bucket.list({ prefix: CHECKED, cursor, limit: 1000 });
    for (const o of page.objects) if (now - new Date(o.uploaded) < KEEP_DAYS * 86400000) out.push(o.key.slice(CHECKED.length));
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);
  return out;
}

export async function onRequestPost({ request, env, waitUntil }) {
  if (!ORIGINS.test(request.headers.get("origin") || "")) return json({ error: "Send this from the site." }, 403);
  if (!env.MEDIA || !env.TURNSTILE_SECRET) return json({ error: "Suggestions aren't switched on yet." }, 503);
  if (Number(request.headers.get("content-length") || 0) > MAX_PHOTOS * MAX_PHOTO_BYTES + 100000) {
    return json({ error: "That's too much to send at once." }, 413);
  }
  let form;
  try { form = await request.formData(); } catch { return json({ error: "That couldn't be read." }, 400); }

  const project = text(form.get("project"), 120);
  if (!ID.test(project)) return json({ error: "Unknown project." }, 400);
  const answer = text(form.get("seen"), 20), floors = text(form.get("floors"), 20), status = text(form.get("status"), 40);
  const quick = answer || floors;
  if (quick && ((answer && floors) || (answer ? !Object.hasOwn(SEEN, answer) : !FLOORS.test(floors)) || !STATUSES.includes(status))) {
    return json({ error: "That answer couldn't be read." }, 400);
  }
  const changes = changesFrom(form.get("changes"));
  if (!changes) return json({ error: "Homes and stories should be whole numbers." }, 400);
  const note = text(form.get("note"), 2000), source = text(form.get("source"), 500);
  const email = text(form.get("email"), 200);
  if (email && !EMAIL.test(email)) return json({ error: "That email address doesn't look right." }, 400);
  const files = form.getAll("photo").filter((f) => f && typeof f === "object" && f.size);
  if (files.length > MAX_PHOTOS) return json({ error: `Up to ${MAX_PHOTOS} photos at a time.` }, 400);
  if (files.length && form.get("permission") !== "yes") {
    return json({ error: "Tick the box to say you took the photos and may share them." }, 400);
  }
  if (!quick && !Object.keys(changes).length && !note && !files.length) return json({ error: "Nothing to send yet." }, 400);
  const photos = [];
  for (const f of files) {
    if (f.size > MAX_PHOTO_BYTES) return json({ error: "A photo is too big." }, 413);
    const bytes = new Uint8Array(await f.arrayBuffer());
    const clean = stripJpeg(bytes);
    if (!clean) return json({ error: "A photo couldn't be read. Try another." }, 415);
    photos.push(clean);
  }

  const ip = request.headers.get("cf-connecting-ip") || "";
  if (!(await human(env, form.get("cf-turnstile-response"), ip))) {
    return json({ error: "The spam check didn't pass. Reload the page and try again." }, 403);
  }
  const now = new Date(), today = day(now);
  const visitor = await sha(`${today}|${ip}|${env.TURNSTILE_SECRET}`);
  const rateKey = `_inbox/.rate/${today}/${visitor}${quick ? "-seen" : ""}`;
  const seen = await env.MEDIA.get(rateKey);
  const count = seen ? Number(await seen.text()) || 0 : 0;
  if (count >= (quick ? SEEN_PER_DAY : PER_DAY)) return json({ error: "That's a lot for one day. Try again tomorrow." }, 429);
  const waiting = await env.MEDIA.list({ prefix: "_inbox/s/", limit: MAX_WAITING });
  if (waiting.objects.length >= MAX_WAITING) return json({ error: "The inbox is full right now. Try again in a few days." }, 503);

  if (quick) {
    // One answer a day per visitor to each question; a second tap changes nothing.
    const once = `_inbox/.rate/${today}/${visitor}-${project}${floors ? "-floors" : ""}`;
    if (!(await env.MEDIA.head(once))) {
      await env.MEDIA.put(once, "1");
      await env.MEDIA.put(rateKey, String(count + 1));
      await env.MEDIA.put(CHECKED + project, "");
      await keepAnswer(env.MEDIA, { project, name: text(form.get("name"), 200), answer, floors, status, part: form.get("part") === "yes" }, now);
    }
    const tidy = sweep(env.MEDIA, now);
    if (waitUntil) waitUntil(tidy); else await tidy;
    return json({ ok: true, checked: await checkedLately(env.MEDIA, now) });
  }

  const at = now.toISOString().replace(/\.\d+Z$/, "Z"), id = newId(now);
  for (let i = 0; i < photos.length; i++) {
    await env.MEDIA.put(`_inbox/p/${id}-${i + 1}.jpg`, photos[i], { httpMetadata: { contentType: "image/jpeg" } });
  }
  const record = { id, at, project, name: text(form.get("name"), 200), changes, note, source,
                   credit: text(form.get("credit"), 80), email, photos: photos.map((b, i) => ({ n: i + 1, bytes: b.length })) };
  await env.MEDIA.put(`_inbox/s/${id}.json`, JSON.stringify(record), { httpMetadata: { contentType: "application/json" } });
  await env.MEDIA.put(rateKey, String(count + 1));
  const job = sweep(env.MEDIA, now);
  if (waitUntil) waitUntil(job); else await job;
  return json({ ok: true });
}

// Once a day: drops earlier days' done lists (and their photos) and visitor
// counts, and anything still waiting after KEEP_DAYS. A marker,
// _inbox/.swept/<day>, says today's sweep is done.
export async function sweep(bucket, now = new Date()) {
  try {
    const today = day(now);
    const mark = `_inbox/.swept/${today}`;
    if (await bucket.head(mark)) return 0;
    await bucket.put(mark, "");
    const cutoff = new Date(now.getTime() - KEEP_DAYS * 86400000).toISOString().replace(/[-:]/g, "").slice(0, 15);
    const gone = [];
    const all = async (prefix, each) => {
      let cursor;
      do {
        const page = await bucket.list({ prefix, cursor, limit: 1000 });
        for (const o of page.objects) await each(o.key, o);
        cursor = page.truncated ? page.cursor : undefined;
      } while (cursor && gone.length < 5000);
    };
    const photosOf = async (id) => {
      for (let n = 1; n <= MAX_PHOTOS; n++) gone.push(`_inbox/p/${id}-${n}.jpg`);
    };
    await all("_inbox/d/", async (key) => {
      const m = key.match(/^_inbox\/d\/(\d{4}-\d{2}-\d{2})\/(.+)\.json$/);
      if (m && m[1] < today) { gone.push(key); await photosOf(m[2]); }
    });
    await all("_inbox/s/", async (key) => {
      const m = key.match(/^_inbox\/s\/((\d{8}T\d{6})Z-[0-9a-f]+)\.json$/);
      if (m && m[2] < cutoff) { gone.push(key); await photosOf(m[1]); }
    });
    await all("_inbox/seen/", async (key) => {
      const mark = await load(bucket, key) || {};
      const when = (mark.id || (mark.at || "").replace(/[-:]/g, "")).slice(0, 15);
      if (when < cutoff) gone.push(key);
    });
    await all(CHECKED, async (key, o) => {
      if (now - new Date(o.uploaded) >= KEEP_DAYS * 86400000) gone.push(key);
    });
    for (const prefix of ["_inbox/.rate/", "_inbox/.swept/"]) {
      await all(prefix, async (key) => {
        const m = key.match(/^_inbox\/\.(?:rate|swept)\/(\d{4}-\d{2}-\d{2})/);
        if (m && m[1] < today) gone.push(key);
      });
    }
    for (let i = 0; i < gone.length; i += 1000) await bucket.delete(gone.slice(i, i + 1000));
    return gone.length;
  } catch {
    return 0; // retried tomorrow; never lose a suggestion over it
  }
}
