// POST /api/page-text: saves words Anthony rewrote in place (text-editor.js).
//
// Body: { page: "stats", chart, field: "title" | "dek" | "note", text }
//         A Stats chart's headline, subhead or note. text "" hides that line;
//         text null goes back to the automatic words. Kept in
//         data/page-text.json: { stats: { <chart>: { title, dek, note } } }.
//       { page: "about", key, html }
//         One block of the About page: the element in about.html that carries
//         data-edit="<key>" gets the new words, so the page stays plain HTML.
//
//       { page: "month", month: "2026-10", key, text }
//         This month in housing (month.py, month.js). key "title" is the month's
//         headline, "note" Anthony's own note (plain words, blank lines between
//         paragraphs), and anything else the block with that data-edit key, as
//         light HTML. text null (or an empty note) goes back to automatic. Kept
//         in the same file: { month: { "2026-10": { title, note, text: {} } } }.
//
// Each save reads the file from GitHub, changes the one thing, and writes it
// back with the sha it read, so two saves at once can't silently undo each
// other. The commit redeploys the site; no build is needed.
//
// The sign-in check runs first (_middleware.js).

const STATS_PATH = "data/page-text.json";
const ABOUT_PATH = "about.html";
const CHARTS = /^[a-z][a-z0-9-]{0,30}$/;
const KEYS = /^[a-z][a-z0-9-]{0,30}$/;
const MONTH_KEYS = /^[a-z][A-Za-z0-9-]{0,120}$/;
const MAX = { title: 160, dek: 400, note: 800 };
const MAX_HTML = 6000;
const MAX_NOTE = 3000;   // a month's note
// The About page's blocks are leaves: none holds another of its own kind.
const BLOCK_TAGS = ["h1", "h2", "h3", "p", "li", "dt", "dd"];

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

function base64Utf8(text) {
  const bytes = new TextEncoder().encode(text);
  let out = "";
  for (let i = 0; i < bytes.length; i += 0x8000) out += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(out);
}
const fromBase64Utf8 = (b64) => new TextDecoder().decode(Uint8Array.from(atob(b64.replace(/\s/g, "")), (c) => c.charCodeAt(0)));
const escAttr = (v) => String(v).replace(/&(?![a-z]+;|#\d+;)/gi, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

// The inline markup a paragraph may keep: bold, italic, links, the page's
// date spans. Everything else is dropped, keeping its words.
const KEEP = {
  strong: [], em: [], br: [], small: [], abbr: ["title"],
  a: ["href", "class", "target", "rel"], span: ["id", "class", "aria-hidden"],
};
const RENAME = { b: "strong", i: "em" };
const SAFE_HREF = /^(https?:\/\/|mailto:|\/|#)/i;

export function cleanHtml(html) {
  let out = String(html || "")
    .replace(/<!--[\s\S]*?-->/g, "")
    .replace(/<(script|style|template|iframe|object|svg|math)\b[\s\S]*?<\/\1\s*>/gi, "")
    .replace(/&nbsp;| /g, " ");
  out = out.replace(/<\/?([a-zA-Z][a-zA-Z0-9]*)\b([^>]*)>/g, (tag, rawName, rawAttrs) => {
    let name = rawName.toLowerCase();
    if (RENAME[name]) name = RENAME[name];
    if (!KEEP[name]) return "";
    if (tag[1] === "/") return name === "br" ? "" : `</${name}>`;
    const attrs = [];
    for (const m of rawAttrs.matchAll(/([a-zA-Z-]+)\s*=\s*("([^"]*)"|'([^']*)'|([^\s"'>]+))/g)) {
      const k = m[1].toLowerCase(), v = m[3] ?? m[4] ?? m[5] ?? "";
      if (!KEEP[name].includes(k)) continue;
      if (k === "href" && !SAFE_HREF.test(v.trim())) continue;
      if (k === "class" && /\bnum\b/.test(v)) continue;
      attrs.push(` ${k}="${escAttr(v)}"`);
    }
    if (name === "a" && !attrs.some((a) => a.startsWith(" href="))) return "<a>";
    return `<${name}${attrs.join("")}>`;
  });
  // Links that lost their address keep their words; empty wrappers go.
  out = out.replace(/<a>([\s\S]*?)<\/a>/g, "$1").replace(/<(strong|em|span|small)>\s*<\/\1>/g, "");
  // A lone < or > in the words stays words.
  out = out.replace(/<(?![a-z/])/gi, "&lt;");
  return out.replace(/\s+/g, " ").trim();
}

// Finds the block with data-edit="key" in the page. Returns [start, end] of
// its inner HTML, or null when it isn't there exactly once.
export function findBlock(page, key) {
  const hits = [];
  const open = new RegExp(`<(${BLOCK_TAGS.join("|")})\\b[^>]*\\sdata-edit="${key}"[^>]*>`, "g");
  for (const m of page.matchAll(open)) {
    const start = m.index + m[0].length;
    const end = page.indexOf(`</${m[1]}>`, start);
    if (end < 0) return null;
    hits.push([start, end]);
  }
  return hits.length === 1 ? hits[0] : null;
}

async function readFile(url, branch, headers) {
  const got = await fetch(`${url}?ref=${encodeURIComponent(branch)}`, { headers, signal: AbortSignal.timeout(15000) });
  if (got.status === 404) return { sha: undefined, text: null };
  if (!got.ok) throw new Error(`GitHub didn't send the file (HTTP ${got.status}).`);
  const file = await got.json();
  return { sha: file.sha, text: fromBase64Utf8(file.content || "") };
}

export async function onRequestPost({ request, env }) {
  if (!env.GITHUB_TOKEN) return json({ error: "The editor isn't set up yet: GITHUB_TOKEN is missing." }, 503);
  const raw = await request.text();
  if (raw.length > 20000) return json({ error: "That's too much text." }, 413);
  let body;
  try { body = JSON.parse(raw); } catch { return json({ error: "That couldn't be read." }, 400); }
  if (!body || typeof body !== "object") return json({ error: "That couldn't be read." }, 400);

  const repo = env.GITHUB_REPO || "spokanerising/spokane-in-progress";
  const branch = env.GITHUB_BRANCH || "main";
  const headers = {
    authorization: `Bearer ${env.GITHUB_TOKEN}`,
    accept: "application/vnd.github+json",
    "x-github-api-version": "2022-11-28",
    "user-agent": "spokane-in-progress-editor",
  };

  let path, sha, content, message, reply;
  try {
    if (body.page === "stats") {
      const chart = String(body.chart || ""), field = String(body.field || "");
      if (!CHARTS.test(chart)) return json({ error: "Unknown chart." }, 400);
      if (!MAX[field]) return json({ error: "Unknown line." }, 400);
      const back = body.text === null;
      const text = back ? null : typeof body.text === "string" ? body.text.replace(/\s+/g, " ").trim() : undefined;
      if (text === undefined) return json({ error: "That couldn't be read." }, 400);
      if (field === "title" && text === "") return json({ error: "A chart needs a headline." }, 400);
      if (text && text.length > MAX[field]) return json({ error: `Keep it to ${MAX[field]} characters (it's ${text.length}).` }, 400);
      path = STATS_PATH;
      const file = await readFile(`https://api.github.com/repos/${repo}/contents/${path}`, branch, headers);
      sha = file.sha;
      let data = {};
      try { data = file.text ? JSON.parse(file.text) : {}; } catch { data = {}; }
      const stats = (data.stats && typeof data.stats === "object") ? data.stats : {};
      const mine = { ...(stats[chart] || {}) };
      if (back) delete mine[field]; else mine[field] = text;
      if (Object.keys(mine).length) stats[chart] = mine; else delete stats[chart];
      data.stats = stats;
      content = JSON.stringify(data, null, 2) + "\n";
      message = `Stats text: ${chart} ${field}${back ? " back to automatic" : ""}`;
      reply = { ok: true, stats };
    } else if (body.page === "month") {
      const month = String(body.month || "");
      if (!/^20\d{2}-(0[1-9]|1[0-2])$/.test(month)) return json({ error: "Unknown month." }, 400);
      const key = String(body.key || ""), back = body.text === null;
      if (!MONTH_KEYS.test(key)) return json({ error: "Unknown part of the page." }, 400);
      if (!back && typeof body.text !== "string") return json({ error: "That couldn't be read." }, 400);
      const text = back ? "" : key === "title" ? body.text.replace(/\s+/g, " ").trim()
        : key === "note" ? body.text.replace(/\r\n?/g, "\n").trim() : cleanHtml(body.text);
      if (!text && !back && key !== "note") return json({ error: "Write something, or go back to the automatic words." }, 400);
      const most = key === "title" ? MAX.title : key === "note" ? MAX_NOTE : MAX_HTML;
      if (text.length > most) return json({ error: `Keep it to ${most} characters (it's ${text.length}).` }, 400);
      path = STATS_PATH;
      const file = await readFile(`https://api.github.com/repos/${repo}/contents/${path}`, branch, headers);
      sha = file.sha;
      let data = {};
      try { data = file.text ? JSON.parse(file.text) : {}; } catch { return json({ error: "The saved words couldn't be read, so nothing was changed." }, 502); }
      const months = (data.month && typeof data.month === "object") ? data.month : {};
      const words = { ...(months[month] || {}) };
      if (key === "title" || key === "note") {
        if (text) words[key] = text; else delete words[key];
      } else {
        words.text = { ...(words.text || {}) };
        if (text) words.text[key] = text; else delete words.text[key];
        if (!Object.keys(words.text).length) delete words.text;
      }
      if (Object.keys(words).length) months[month] = words; else delete months[month];
      data.month = months;
      content = JSON.stringify(data, null, 2) + "\n";
      message = `This month in housing: ${month} ${key}${back ? " back to automatic" : ""}`;
      reply = { ok: true, words };
    } else if (body.page === "about") {
      const key = String(body.key || "");
      if (!KEYS.test(key)) return json({ error: "Unknown part of the page." }, 400);
      if (typeof body.html !== "string") return json({ error: "That couldn't be read." }, 400);
      const html = cleanHtml(body.html);
      if (!html) return json({ error: "Write something, or keep what was there." }, 400);
      if (html.length > MAX_HTML) return json({ error: "That's too long for one paragraph." }, 400);
      path = ABOUT_PATH;
      const file = await readFile(`https://api.github.com/repos/${repo}/contents/${path}`, branch, headers);
      if (!file.text) return json({ error: "GitHub didn't send the About page." }, 502);
      sha = file.sha;
      const at = findBlock(file.text, key);
      if (!at) return json({ error: "That part of the page has moved. Reload the page and try again." }, 409);
      content = file.text.slice(0, at[0]) + html + file.text.slice(at[1]);
      message = `About page text: ${key}`;
      reply = { ok: true, html };
    } else {
      return json({ error: "Unknown page." }, 400);
    }
  } catch (error) {
    return json({ error: `The server had a problem reaching GitHub (${error.message}).` }, 502);
  }

  const put = await fetch(`https://api.github.com/repos/${repo}/contents/${path}`, {
    method: "PUT",
    headers: { ...headers, "content-type": "application/json" },
    signal: AbortSignal.timeout(20000),
    body: JSON.stringify({ message: message.slice(0, 120), branch, ...(sha ? { sha } : {}), content: base64Utf8(content) }),
  });
  if (put.status === 409 || put.status === 422) return json({ error: "The page changed while you were saving. Reload and try again." }, 409);
  if (!put.ok) return json({ error: `GitHub didn't save it (HTTP ${put.status}). ${(await put.text()).slice(0, 200)}` }, 502);
  return json(reply);
}
