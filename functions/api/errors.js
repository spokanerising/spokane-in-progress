// GET /api/errors: the errors readers' browsers reported in the last 7 days
// (functions/oops.js), grouped by message, newest first. For /admin/. Behind
// the editor sign-in (_middleware.js), like the rest of /api/ (issue #79).

const DAYS = 7;
const MAX_READ = 200;

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

export async function onRequestGet({ env }) {
  if (!env.MEDIA) return json({ error: "The photo store (MEDIA) isn't set up." }, 503);
  const keys = [];
  for (let d = 0; d < DAYS && keys.length < MAX_READ; d++) {
    const day = new Date(Date.now() - d * 86400e3).toISOString().slice(0, 10);
    const listed = await env.MEDIA.list({ prefix: `_errors/${day}/`, limit: MAX_READ - keys.length });
    keys.push(...listed.objects.map((o) => o.key));
  }
  const groups = new Map();
  for (const key of keys) {
    const object = await env.MEDIA.get(key);
    if (!object) continue;
    let r;
    try { r = JSON.parse(await object.text()); } catch { continue; }
    const id = `${r.kind}|${r.message}`;
    const g = groups.get(id) || { kind: r.kind, message: r.message, count: 0, pages: [], last: "", example: r };
    g.count += 1;
    if (r.page && !g.pages.includes(r.page) && g.pages.length < 5) g.pages.push(r.page);
    if ((r.at || "") > g.last) { g.last = r.at || ""; g.example = r; }
    groups.set(id, g);
  }
  const errors = [...groups.values()].sort((a, b) => (a.last < b.last ? 1 : -1));
  return json({ days: DAYS, reports: keys.length, capped: keys.length >= MAX_READ, errors });
}
