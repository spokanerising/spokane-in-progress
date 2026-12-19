// POST /ask: "Ask the map" (issue 296). A reader's question in plain English
// becomes the map's own filters. The model only picks filters; it never
// writes an answer. The map and list then show real projects, and the filter
// pills show what it picked, so the reader can change any of it.
//
// The page sends {q, filters}: the question, and every filter as the map
// has it right now ({stage: {param, options: [[key, label], ...]}, ...}), so
// the model can only choose options that exist. The answer is checked against
// that list again here, and once more by the page when it reads it back
// (readUrl ignores anything it doesn't know).
//
// Answer: {params: "stage=approved&size=100", near: "Division St & Wellesley Ave",
// miles: 0.5, sort: "homes"}; near, miles and sort only when asked for.
// Anything wrong (no AI, too many questions, a muddled answer) is a 4xx or 5xx
// with {error}, and the page falls back to plain word search.
//
// Questions are not kept or logged. The daily counts are a hash of the visitor
// (never the address), cleared each day with the suggestion counts (suggest.js).
//
// Settings (Cloudflare Pages > the project > Settings > Bindings):
//   AI      Workers AI binding (required; without it /ask says it's off)
//   MEDIA   the R2 bucket (already bound): the daily counts. Without it, no limit.

import { day, sweep } from "./suggest.js";

export const MODEL = "@cf/google/gemma-4-26b-a4b-it";
export const PER_DAY = 40;        // questions per visitor per day
export const ALL_PER_DAY = 400;   // questions from everyone per day (keeps Workers AI inside its free daily allowance)
export const RADII = [0.25, 0.5, 1, 2];
export const SORTS = ["recent", "homes", "stage", "filed", "density", "name"];
const MAX_Q = 200, MAX_BODY = 24000;
const ORIGINS = /^https:\/\/(projects\.spokanerising\.com|[a-z0-9-]+\.spokane-in-progress\.pages\.dev)$/;
const KEY = /^[a-z0-9][a-z0-9._-]{0,60}$/;

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
const clean = (v, n) => String(v == null ? "" : v).replace(/[\u0000-\u001f<>]+/g, " ").replace(/\s+/g, " ").trim().slice(0, n);

// The filters the page sent, cut to what's safe to show a model: known shape,
// short keys and labels, at most 200 options each.
export function catalog(given) {
  const out = {};
  if (!given || typeof given !== "object" || Array.isArray(given)) return out;
  for (const [name, f] of Object.entries(given).slice(0, 20)) {
    if (!KEY.test(name) || !f || !KEY.test(String(f.param || "")) || !Array.isArray(f.options)) continue;
    const options = f.options.slice(0, 200)
      .filter((o) => Array.isArray(o) && KEY.test(String(o[0])))
      .map((o) => [String(o[0]), clean(o[1], 60)]);
    if (options.length) out[name] = { param: String(f.param), label: clean(f.label, 40) || name, options };
  }
  return out;
}

export function prompt(filters, today = day()) {
  const lines = Object.entries(filters).map(([name, f]) =>
    `${name} (${f.label}): ${f.options.map(([k, l]) => (k === l ? k : `${k}=${l}`)).join("; ")}`);
  return `You turn a question about building projects in Spokane, Washington into filters for a map. Today is ${today}.
Reply with one JSON object and nothing else. Its keys are filter names from the list below; each value is a list of option keys (the part before "=") from that filter. Leave out any filter the question doesn't touch. Never invent keys.
Extra keys you may add:
- "near": a place in Spokane to measure from (an address, an intersection like "Division St & Wellesley Ave", a street, or a landmark), only if the question names one that isn't a neighborhood or council district in the list.
- "miles": one of 0.25, 0.5, 1, 2 (only with "near"; default 0.5).
- "sort": one of recent, homes (most homes first), stage (furthest along first), filed (newest filing first), density (most homes per acre), name.
Hints: "approved" or "permitted" means that stage. "This year" or "lately" about a stage means the "since" filter, all ranges up to 12 months. "Big" means 20 or more homes. "Apartments" means the apartment types. "Middle housing" means every middle-housing type. If nothing fits, reply {}.
Filters:
${lines.join("\n")}`;
}

// The model's reply, kept only where it names real filters and options.
export function checked(reply, filters) {
  let raw = reply;
  if (typeof raw === "string") {
    const m = /\{[\s\S]*\}/.exec(raw);
    if (!m) return null;
    try { raw = JSON.parse(m[0]); } catch { return null; }
  }
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const params = new URLSearchParams();
  let picked = 0;
  for (const [name, f] of Object.entries(filters)) {
    const want = raw[name] ?? raw[f.param];
    if (want == null) continue;
    const known = new Set(f.options.map((o) => o[0]));
    const on = [...new Set((Array.isArray(want) ? want : [want]).map(String))].filter((k) => known.has(k));
    if (!on.length || on.length === known.size) continue;   // nothing real, or everything: the filter stays off
    params.set(f.param, on.join(","));
    picked++;
  }
  const out = { params: params.toString().replace(/%2C/g, ",") };
  const near = clean(raw.near, 80);
  if (near && /[a-z]/i.test(near)) {
    out.near = near;
    const miles = Number(raw.miles);
    out.miles = RADII.includes(miles) ? miles : 0.5;
    picked++;
  }
  if (SORTS.includes(raw.sort) && raw.sort !== "recent") out.sort = raw.sort;
  return picked || out.sort ? out : null;
}

export function replyText(res) {
  if (!res || typeof res !== "object") return "";
  if (typeof res.response === "string") return res.response;
  if (res.response && typeof res.response === "object") return res.response;   // JSON already parsed
  const c = res.choices && res.choices[0];
  return (c && c.message && c.message.content) || "";
}

async function sha(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].slice(0, 12).map((x) => x.toString(16).padStart(2, "0")).join("");
}

async function count(bucket, key) {
  const seen = await bucket.get(key);
  return seen ? Number(await seen.text()) || 0 : 0;
}

// GET /ask: whether asking is switched on, so the page shows it only then.
export const onRequestGet = ({ env }) =>
  new Response(JSON.stringify({ on: !!env.AI }), {
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "public, max-age=300" },
  });

export async function onRequestPost({ request, env, waitUntil }) {
  if (!ORIGINS.test(request.headers.get("origin") || "")) return json({ error: "Ask from the site." }, 403);
  if (!env.AI) return json({ error: "Asking isn't switched on yet." }, 503);
  if (Number(request.headers.get("content-length") || 0) > MAX_BODY) return json({ error: "That's too long." }, 413);
  let body;
  try {
    const raw = await request.text();
    if (raw.length > MAX_BODY) return json({ error: "That's too long." }, 413);
    body = JSON.parse(raw);
  } catch { return json({ error: "That couldn't be read." }, 400); }
  const q = clean(body && body.q, MAX_Q);
  if (q.length < 3) return json({ error: "Ask a question." }, 400);
  const filters = catalog(body.filters);
  if (!Object.keys(filters).length) return json({ error: "No filters to choose from." }, 400);

  const now = new Date(), today = day(now);
  let counts = null;
  if (env.MEDIA) {
    const ip = request.headers.get("cf-connecting-ip") || "";
    const mine = `_inbox/.rate/${today}/ask-${await sha(`${today}|ask|${ip}|${env.TURNSTILE_SECRET || ""}`)}`;
    const all = `_inbox/.rate/${today}/ask-all`;
    counts = { mine, all, n: await count(env.MEDIA, mine), total: await count(env.MEDIA, all) };
    if (counts.n >= PER_DAY) return json({ error: "That's a lot of questions for one day. Try again tomorrow." }, 429);
    if (counts.total >= ALL_PER_DAY) return json({ error: "Asking is resting until tomorrow." }, 429);
  }

  let result;
  try {
    const res = await env.AI.run(MODEL, {
      messages: [{ role: "system", content: prompt(filters, today) }, { role: "user", content: q }],
      max_tokens: 400, max_completion_tokens: 400, temperature: 0,
      chat_template_kwargs: { enable_thinking: false },
    });
    result = checked(replyText(res), filters);
  } catch {
    return json({ error: "Asking didn't work just now." }, 502);
  } finally {
    if (counts) {
      const job = Promise.all([env.MEDIA.put(counts.mine, String(counts.n + 1)), env.MEDIA.put(counts.all, String(counts.total + 1)),
                               sweep(env.MEDIA, now)]).catch(() => {});
      if (waitUntil) waitUntil(job); else await job;
    }
  }
  if (!result) return json({ error: "No filters fit that question." }, 422);
  return json(result);
}
