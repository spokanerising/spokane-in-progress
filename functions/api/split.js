// POST /api/split: a permit is its own project (issue 201), the undo for a merge.
//
// Body: { permit, project, name }   the permit, and the project it leaves
//
// One new file on GitHub: data/anchors/split-<time>-<PERMIT>.json, which marks
// the permit "separate" (anchors.py). The newest anchor for a permit wins, so
// this beats a merge or any older anchor, and the build never groups it with
// another project again, whatever parcel or name they share. Its commit starts
// the build.
//
// The sign-in check runs first (_middleware.js).

import { putter, readBody } from "./merge.js";

const PERMIT = /^[A-Za-z0-9-]{1,40}$/;
const ID = /^[a-z0-9][a-z0-9-]{0,80}$/;

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

export async function onRequestPost({ request, env, data }) {
  if (!env.GITHUB_TOKEN) return json({ error: "The editor isn't set up yet: GITHUB_TOKEN is missing." }, 503);
  const [body, refused] = await readBody(request);
  if (refused) return refused;
  const permit = String(body.permit || "").trim().toUpperCase(), project = String(body.project || "");
  if (!PERMIT.test(permit)) return json({ error: "That doesn't look like a permit number." }, 400);
  if (project && !ID.test(project)) return json({ error: "That isn't a project." }, 400);
  const name = (typeof body.name === "string" ? body.name.trim() : "").slice(0, 300) || project || permit;

  const at = new Date().toISOString().replace(/\.\d+Z$/, "Z");
  const path = `data/anchors/split-${at.replace(/[-:]/g, "")}-${permit}.json`;
  const res = await putter(env)(path, { via: "split", at, by: data.email || "", from: project, fromName: name,
                                       anchors: [{ permit, separate: true }] },
                                `Split off: ${permit} from ${name}`.slice(0, 120));
  if (!res.ok) return json({ error: `GitHub didn't save the split (HTTP ${res.status}). ${(await res.text()).slice(0, 300)}` }, 502);
  return json({ ok: true, path, at, permit });
}
