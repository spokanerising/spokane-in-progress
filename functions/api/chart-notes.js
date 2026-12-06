// POST /api/chart-notes: adds, changes or removes one note on a Stats chart
// (issue 236). Notes are written by hand on the Stats page (chart-notes-editor.js),
// never automatically.
//
// Body: { note: { id?, chart, at, text } }   add (no id) or change (with id)
//       { remove: "<id>" }                    take one off
//
// The notes live in one file, data/chart-notes.json. This reads it from
// GitHub, changes the one note, and writes it back with the sha it read, so
// two saves at once can't silently undo each other (the second is refused and
// can be retried). The commit redeploys the site; no build is needed.
//
// The sign-in check runs first (_middleware.js).

const PATH = "data/chart-notes.json";
const CHARTS = /^[a-z][a-z0-9-]{0,30}$/;
const MAX_TEXT = 80;
const MAX_NOTES = 200;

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

// Returns [note, problem].
export function checkNote(n) {
  if (!n || typeof n !== "object") return [null, "That isn't a note."];
  const chart = String(n.chart || ""), at = typeof n.at === "string" ? n.at.trim() : "";
  const text = typeof n.text === "string" ? n.text.replace(/\s+/g, " ").trim() : "";
  if (!CHARTS.test(chart)) return [null, "Unknown chart."];
  if (!at || at.length > 200) return [null, "Pick where the note goes."];
  if (!text) return [null, "Write the note."];
  if (text.length > MAX_TEXT) return [null, `Keep it to ${MAX_TEXT} characters (it's ${text.length}).`];
  const id = n.id === undefined || n.id === null || n.id === "" ? "" : String(n.id);
  if (id && !/^[a-z0-9-]{1,40}$/.test(id)) return [null, "Unknown note."];
  return [{ id, chart, at, text }, null];
}

export async function onRequestPost({ request, env }) {
  if (!env.GITHUB_TOKEN) return json({ error: "The editor isn't set up yet: GITHUB_TOKEN is missing." }, 503);
  const raw = await request.text();
  if (raw.length > 5000) return json({ error: "That's too much text." }, 413);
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
  const url = `https://api.github.com/repos/${repo}/contents/${PATH}`;

  let sha, notes = [];
  try {
    const got = await fetch(`${url}?ref=${encodeURIComponent(branch)}`, { headers, signal: AbortSignal.timeout(15000) });
    if (got.ok) {
      const file = await got.json();
      sha = file.sha;
      notes = (JSON.parse(fromBase64Utf8(file.content || "")).notes || []).filter((n) => n && n.id);
    } else if (got.status !== 404) {
      return json({ error: `GitHub didn't send the notes (HTTP ${got.status}).` }, 502);
    }
  } catch (error) {
    return json({ error: `The server had a problem reaching GitHub (${error.message}).` }, 502);
  }

  let message, saved = null;
  if (typeof body.remove === "string") {
    const gone = notes.find((n) => n.id === body.remove);
    if (!gone) return json({ error: "That note is already gone." }, 404);
    notes = notes.filter((n) => n.id !== body.remove);
    message = `Chart note removed: ${gone.chart}, ${gone.at}`;
  } else {
    const [note, problem] = checkNote(body.note);
    if (!note) return json({ error: problem }, 400);
    const at = new Date().toISOString().replace(/\.\d+Z$/, "Z");
    if (note.id) {
      const i = notes.findIndex((n) => n.id === note.id);
      if (i < 0) return json({ error: "That note is gone; add it again." }, 404);
      saved = { ...notes[i], ...note, updated: at };
      notes[i] = saved;
      message = `Chart note changed: ${note.chart}, ${note.at}`;
    } else {
      if (notes.length >= MAX_NOTES) return json({ error: "That's a lot of notes; take some off first." }, 400);
      const id = `${at.replace(/[-:TZ]/g, "").slice(0, 14)}-${Math.random().toString(36).slice(2, 6)}`;
      saved = { ...note, id, added: at };
      notes.push(saved);
      message = `Chart note: ${note.chart}, ${note.at}`;
    }
  }

  const put = await fetch(url, {
    method: "PUT",
    headers: { ...headers, "content-type": "application/json" },
    signal: AbortSignal.timeout(20000),
    body: JSON.stringify({ message: message.slice(0, 120), branch, ...(sha ? { sha } : {}),
                           content: base64Utf8(JSON.stringify({ notes }, null, 2) + "\n") }),
  });
  if (put.status === 409 || put.status === 422) return json({ error: "The notes changed while you were saving. Reload the page and try again." }, 409);
  if (!put.ok) return json({ error: `GitHub didn't save the note (HTTP ${put.status}). ${(await put.text()).slice(0, 200)}` }, 502);
  return json({ ok: true, note: saved, notes });
}
