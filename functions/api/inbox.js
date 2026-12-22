// /api/inbox: what readers sent from project pages (/suggest, issue 269), for
// /admin/'s From readers tab. Behind the editor sign-in (_middleware.js).
//
// GET                    { waiting: [oldest first], done: [today's, newest first] }
// GET ?photo=<id>-<n>    one of a waiting suggestion's photos
// POST { action: "publish", id, set, was, photos: [n, ...], main: n | null, base: [readerPhotos now] }
//   Saves the suggestion as one of your edits (edit.js saveEdit), with the
//   kept photos copied to /media/<project>/ and added to the project's
//   readerPhotos ("base" plus these). "main" also makes one the main photo.
// POST { action: "reject", id }
// POST { action: "undo", id }   today's only: puts it back to wait, and takes
//   back a published edit.
//
// Settings: MEDIA (the R2 bucket) and the same GITHUB_TOKEN as /api/edit.

import { validate, saveEdit, dropEdit } from "./edit.js";
import { day, sweep, MAX_PHOTOS, SEEN } from "../suggest.js";

const ID = /^\d{8}T\d{6}Z-[0-9a-f]{8}$/;
const READ_MAX = 300;

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

async function read(bucket, key) {
  const o = await bucket.get(key);
  if (!o) return null;
  try { return JSON.parse(await o.text()); } catch { return null; }
}

async function keys(bucket, prefix) {
  const out = [];
  let cursor;
  do {
    const page = await bucket.list({ prefix, cursor, limit: 1000 });
    out.push(...page.objects.map((o) => o.key));
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor && out.length < READ_MAX);
  return out.slice(0, READ_MAX);
}

export async function onRequestGet({ request, env, waitUntil }) {
  if (!env.MEDIA) return json({ error: "The photo store (MEDIA) isn't set up." }, 503);
  const url = new URL(request.url);
  const photo = url.searchParams.get("photo");
  if (photo !== null) {
    const m = /^(\d{8}T\d{6}Z-[0-9a-f]{8})-([1-3])$/.exec(photo);
    const o = m && await env.MEDIA.get(`_inbox/p/${m[1]}-${m[2]}.jpg`);
    if (!o) return new Response("Not found", { status: 404 });
    return new Response(o.body, { headers: { "content-type": "image/jpeg", "cache-control": "private, max-age=3600",
                                             "x-content-type-options": "nosniff" } });
  }
  const job = sweep(env.MEDIA);
  if (waitUntil) waitUntil(job); else await job;
  const waiting = [];
  for (const key of (await keys(env.MEDIA, "_inbox/s/")).sort()) {
    const s = await read(env.MEDIA, key);
    if (s) waiting.push(s);
  }
  const done = [];
  for (const key of (await keys(env.MEDIA, `_inbox/d/${day()}/`)).sort().reverse()) {
    const d = await read(env.MEDIA, key);
    if (d) done.push({ id: d.sub.id, action: d.action, at: d.at, project: d.sub.project, name: d.sub.name,
                       summary: d.summary || "" });
  }
  done.sort((a, b) => (a.at < b.at ? 1 : -1));
  return json({ waiting, done });
}

function summary(set, kept) {
  const parts = Object.keys(set).filter((k) => !["readerPhotos", "imageUrl", "imageCredit", "imagePermission"].includes(k));
  if (kept) parts.push(kept === 1 ? "1 photo" : `${kept} photos`);
  return parts.join(", ");
}

async function finish(env, sub, action, extra = {}) {
  const at = new Date().toISOString();
  await env.MEDIA.put(`_inbox/d/${day()}/${sub.id}.json`, JSON.stringify({ action, at, sub, ...extra }),
                      { httpMetadata: { contentType: "application/json" } });
  await env.MEDIA.delete(`_inbox/s/${sub.id}.json`);
  // Quick checks: the same answer stays quiet for a while (suggest.js).
  if (sub.seen) {
    const { settled, floors } = await read(env.MEDIA, `_inbox/seen/${sub.project}.json`) || {};
    const to = (key) => (sub.changes[key] || {}).to;
    await mark(env, sub, { settled: to("status") || settled, floors: to("stories") || floors, at });
  }
}

const mark = (env, sub, what) => env.MEDIA.put(`_inbox/seen/${sub.project}.json`, JSON.stringify(what),
                                               { httpMetadata: { contentType: "application/json" } });

// "2 said going up, 1 said nothing yet, 2 said 3 stories"
const SAID = { nothing: "nothing yet", digging: "digging", up: "going up", finished: "looks finished",
               construction: "under construction", open: "open" };
const ranked = (tally, keys) => keys.filter((k) => tally[k]).sort((a, b) => tally[b] - tally[a]);
const tally = ({ seen, floors = {} }) => [
  ...ranked(seen, Object.keys(SEEN)).map((k) => `${seen[k]} said ${SAID[k]}`),
  ...ranked(floors, Object.keys(floors)).map((k) => `${floors[k]} said ${k === "6" ? "6 or more" : k} ${k === "1" ? "story" : "stories"}`),
].join(", ");

async function publish(env, sub, body, email) {
  if (!env.GITHUB_TOKEN) return json({ error: "The editor isn't set up yet: GITHUB_TOKEN is missing." }, 503);
  const set = body.set && typeof body.set === "object" && !Array.isArray(body.set) ? { ...body.set } : {};
  const was = body.was && typeof body.was === "object" && !Array.isArray(body.was) ? { ...body.was } : {};
  for (const k of ["readerPhotos", "imageUrl", "imageCredit", "imagePermission", "hidden", "addPermits"]) delete set[k];
  const keep = [...new Set((Array.isArray(body.photos) ? body.photos : []).map(Number))]
    .filter((n) => (sub.photos || []).some((p) => p.n === n)).slice(0, MAX_PHOTOS);
  const main = keep.includes(Number(body.main)) ? Number(body.main) : null;
  if (!Object.keys(set).length && !keep.length) return json({ error: "Nothing is ticked to publish." }, 400);

  // Copy the kept photos to where /media/ serves them, named like /api/upload's.
  const credit = sub.credit || "a reader";
  const date = (sub.at || "").slice(0, 10);
  const added = [];
  for (const n of keep) {
    const o = await env.MEDIA.get(`_inbox/p/${sub.id}-${n}.jpg`);
    if (!o) return json({ error: `Photo ${n} is missing from the inbox.` }, 404);
    const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
    const rand = crypto.getRandomValues(new Uint8Array(4)).reduce((s, b) => s + b.toString(16).padStart(2, "0"), "");
    const key = `${sub.project}/${stamp}-${rand}.jpg`;
    await env.MEDIA.put(key, await o.arrayBuffer(), {
      httpMetadata: { contentType: "image/jpeg" },
      customMetadata: { by: "reader", credit, project: sub.project, from: sub.id },
    });
    added.push({ n, key, url: `/media/${key}` });
  }
  if (added.length) {
    const base = Array.isArray(body.base) ? body.base : [];
    set.readerPhotos = [...base, ...added.map((a) => ({ url: a.url, credit, date }))];
    was.readerPhotos = base;
  }
  if (main !== null) {
    const pick = added.find((a) => a.n === main);
    set.imageUrl = pick.url;
    set.imageCredit = credit;
    set.imagePermission = "granted";
  }
  const note = sub.seen ? `From readers who've seen the site: ${tally(sub)}.` : `From a reader (${credit}), sent ${date}${sub.note ? `: ${sub.note}` : ""}${sub.source ? ` Source: ${sub.source}` : ""}`;
  const [edit, problems] = validate({ project: sub.project, set, was, note });
  if (!edit) return json({ error: problems.join(" "), problems }, 400);
  const saved = await saveEdit(env, edit, { by: email, name: sub.name || sub.project });
  if (saved.error) return json({ error: saved.error }, saved.status);
  await finish(env, sub, "published", { edit: { path: saved.path, sha: saved.sha }, summary: summary(set, added.length) });
  return json({ ok: true, path: saved.path, photos: added });
}

export async function onRequestPost({ request, env, data }) {
  if (!env.MEDIA) return json({ error: "The photo store (MEDIA) isn't set up." }, 503);
  const raw = await request.text();
  if (raw.length > 100000) return json({ error: "That's too big." }, 413);
  let body;
  try { body = JSON.parse(raw); } catch { return json({ error: "That couldn't be read." }, 400); }
  const id = String(body && body.id || "");
  if (!ID.test(id)) return json({ error: "Unknown suggestion." }, 400);

  if (body.action === "undo") {
    const key = `_inbox/d/${day()}/${id}.json`;
    const done = await read(env.MEDIA, key);
    if (!done) return json({ error: "Only today's can be undone." }, 404);
    if (done.action === "published" && done.edit && done.edit.path) {
      const dropped = await dropEdit(env, done.edit.path, done.edit.sha, `Undo: ${done.sub.name || done.sub.project} (from a reader)`);
      if (dropped.error) return json({ error: dropped.error }, dropped.status);
    }
    await env.MEDIA.put(`_inbox/s/${id}.json`, JSON.stringify(done.sub), { httpMetadata: { contentType: "application/json" } });
    await env.MEDIA.delete(key);
    if (done.sub.seen) await mark(env, done.sub, { ...await read(env.MEDIA, `_inbox/seen/${done.sub.project}.json`), id });
    return json({ ok: true });
  }

  const sub = await read(env.MEDIA, `_inbox/s/${id}.json`);
  if (!sub) return json({ error: "That suggestion isn't waiting any more." }, 404);
  if (body.action === "reject") {
    await finish(env, sub, "rejected", { summary: "" });
    return json({ ok: true });
  }
  if (body.action === "publish") return publish(env, sub, body, data.email || "");
  return json({ error: "Unknown action." }, 400);
}
