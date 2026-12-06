// POST /api/merge: two projects are one (issue 201).
//
// Body: { into, intoName, intoPermits, from, fromName, permits, contract, set }
//   into      the project that keeps its page (the one already on the map;
//             of two on the map, the older)
//   permits   the other side's permit numbers: a project's, or a new permit's
//   contract  Same as…: the id of a project added from an incentive contract
//             that's really "into" (it usually has no permits to move). The
//             contract then attaches to "into" and no project is made for it.
//   set       what you chose to show from the other side: name, description,
//             address and the pin (lat/lng together). Optional.
//
// Two new files on GitHub, never overwriting one:
//   data/edits/...json                   the fields you chose, as an edit to "into"
//                                         (only when there are any)
//   data/anchors/merge-<time>-<rand>.json each permit joins "into" (anchors.py).
//                                         The newest anchor for a permit wins, so
//                                         this beats any older one; its commit
//                                         starts the build.
// The other project's page redirects on its own once its permits move (pages.py).
//
// The sign-in check runs first (_middleware.js).

const PERMIT = /^[A-Za-z0-9-]{1,40}$/;
const ID = /^[a-z0-9][a-z0-9-]{0,80}$/;
const BOUNDS = { minLat: 47.5, maxLat: 47.85, minLng: -117.7, maxLng: -117.15 };

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

const permitList = (value) => {
  const list = (Array.isArray(value) ? value : String(value || "").split(/[;,\s]+/)).map((x) => String(x).trim()).filter(Boolean);
  return list.every((x) => PERMIT.test(x)) && list.length <= 60 ? [...new Set(list.map((x) => x.toUpperCase()))] : null;
};
const text = (v, max) => (typeof v === "string" && v.trim() && v.length <= max ? v.trim() : "");

export function validate(body) {
  const problems = [];
  const into = String(body.into || ""), from = String(body.from || "");
  if (!ID.test(into)) problems.push("Say which project keeps its page.");
  if (from && (!ID.test(from) || from === into)) problems.push("The other project isn't a different project.");
  const permits = permitList(body.permits || []), intoPermits = permitList(body.intoPermits || []);
  const contract = String(body.contract || "");
  if (contract && (!ID.test(contract) || contract === into)) problems.push("The contract project isn't a different project.");
  if (!permits || !intoPermits) problems.push("A permit number doesn't look like one.");
  const moving = (permits || []).filter((p) => !(intoPermits || []).includes(p));
  if (permits && !moving.length && !contract) problems.push("Give the other side's permit numbers: nothing would move.");
  const set = {}, s = body.set && typeof body.set === "object" ? body.set : {};
  for (const [field, max] of [["name", 300], ["description", 5000], ["address", 300]]) {
    if (field in s) { const v = text(s[field], max); if (v) set[field] = v; else problems.push(`The ${field} can't be used.`); }
  }
  if ("lat" in s || "lng" in s) {
    const lat = Number(s.lat), lng = Number(s.lng);
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || lat < BOUNDS.minLat || lat > BOUNDS.maxLat
        || lng < BOUNDS.minLng || lng > BOUNDS.maxLng) problems.push("The pin needs both coordinates, inside Spokane.");
    else Object.assign(set, { lat, lng });
  }
  const names = { into: text(body.intoName, 300) || into, from: text(body.fromName, 300) || from || contract || moving[0] };
  return problems.length ? [null, problems] : [{ into, from, permits: moving, intoPermits, contract, set, names }, []];
}

function base64Utf8(textValue) {
  const bytes = new TextEncoder().encode(textValue);
  let out = "";
  for (let i = 0; i < bytes.length; i += 0x8000) out += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(out);
}

export function putter(env) {
  const repo = env.GITHUB_REPO || "spokanerising/spokane-in-progress";
  return (path, content, message) => fetch(`https://api.github.com/repos/${repo}/contents/${path}`, {
    method: "PUT",
    signal: AbortSignal.timeout(20000),
    headers: {
      authorization: `Bearer ${env.GITHUB_TOKEN}`,
      accept: "application/vnd.github+json",
      "x-github-api-version": "2022-11-28",
      "user-agent": "spokane-in-progress-editor",
      "content-type": "application/json",
    },
    // No "sha": a new file each time, so nothing is overwritten.
    body: JSON.stringify({ message, content: base64Utf8(JSON.stringify(content, null, 2) + "\n"),
                           branch: env.GITHUB_BRANCH || "main" }),
  });
}

export async function readBody(request) {
  const raw = await request.text();
  if (raw.length > 50000) return [null, json({ error: "That's too much text." }, 413)];
  try {
    const body = JSON.parse(raw);
    if (body && typeof body === "object") return [body, null];
  } catch {}
  return [null, json({ error: "That couldn't be read." }, 400)];
}

export async function onRequestPost({ request, env, data }) {
  if (!env.GITHUB_TOKEN) return json({ error: "The editor isn't set up yet: GITHUB_TOKEN is missing." }, 503);
  const [body, refused] = await readBody(request);
  if (refused) return refused;
  const [m, problems] = validate(body);
  if (!m) return json({ error: problems.join(" "), problems }, 400);

  const at = new Date().toISOString().replace(/\.\d+Z$/, "Z");
  const stamp = at.replace(/[-:]/g, ""), rand = Math.random().toString(36).slice(2, 8), by = data.email || "";
  const put = putter(env);
  const title = `Merge: ${m.names.from} into ${m.names.into}`.slice(0, 120);
  let editPath = "";
  if (Object.keys(m.set).length) {
    // The edit first: on its own it changes only fields you picked, on the project that stays.
    editPath = `data/edits/${at.slice(0, 4)}/${at.slice(5, 7)}/${stamp}-${m.into}-merge-${rand}.json`;
    const e = await put(editPath, { project: m.into, permits: [...m.intoPermits, ...m.permits], at, by, set: m.set,
                                    was: {}, unset: [], note: `Merged ${m.names.from} into ${m.names.into}` }, `${title} (details)`);
    if (!e.ok) return json({ error: `GitHub didn't save the merge (HTTP ${e.status}). ${(await e.text()).slice(0, 300)}` }, 502);
  }
  const path = `data/anchors/merge-${stamp}-${rand}.json`;
  const a = await put(path, { via: "merge", at, by, into: m.into, intoName: m.names.into, intoPermits: m.intoPermits,
                              from: m.from, fromName: m.names.from, ...(m.contract ? { contracts: [m.contract] } : {}),
                              anchors: m.permits.map((permit) => ({ permit, join: m.into })) }, title);
  if (!a.ok) {
    const detail = (await a.text()).slice(0, 300);
    return json({ error: `GitHub ${editPath ? "saved what you chose but not the merge" : "didn't save the merge"} (HTTP ${a.status}). ${detail}` }, 502);
  }
  return json({ ok: true, path, edit: editPath, at, moved: m.permits });
}
