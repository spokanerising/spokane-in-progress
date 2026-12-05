// POST /api/project: adds a project, anchored on city records (issue 186).
//
// Two new files on GitHub:
//   data/anchors/<PERMIT>.json  the permit numbers (one project), plus the
//                               parcel, address and pin, so the build always
//                               makes it from the city's records (anchors.py)
//   data/edits/...json          everything else typed in the form (name,
//                               stage, homes...), as an edit (edits.py), so
//                               it's yours and the city's records don't
//                               overwrite it
// It needs a name and at least one permit number. Never overwrites a file:
// an anchor that already exists means the project is already on the map.
//
// The sign-in check runs first (_middleware.js).
// Uses the same settings as /api/edit (GITHUB_TOKEN, GITHUB_REPO, GITHUB_BRANCH).

const STAGES = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete", "Stalled"];
const PERMIT = /^[A-Za-z0-9-]{1,40}$/;
const SAFE_URL = /^(https?:\/\/|\/)/i;
const BOUNDS = { minLat: 47.5, maxLat: 47.85, minLng: -117.7, maxLng: -117.15 };

// Form field -> how to check it. Each goes into the edit, except parcelId,
// permits and the pin, which go into the anchor (lat/lng into both).
const FIELDS = {
  name: "text", address: "text", description: "text",
  status: "stage", statusUpdated: "date",
  projectType: "text", units: "int", stories: "int",
  sqft: "int", parking: "int", estCost: "int",
  developer: "text", architect: "text", permitUrl: "url",
  parcelId: "parcel", permits: "permits",
  lat: "float", lng: "float", sourceUrls: "urls",
};
const ANCHOR_ONLY = ["parcelId", "permits"];

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

function read(kind, value) {
  if (value === null || value === undefined || (typeof value === "string" && !value.trim())) return [""];
  const text = String(value).trim();
  if (kind === "text") return text.length <= 5000 ? [text] : [null, "is too long"];
  if (kind === "stage") return STAGES.includes(text) ? [text] : [null, "isn't one of the six stages"];
  if (kind === "date") return /^\d{4}-\d{2}-\d{2}$/.test(text) ? [text] : [null, "should be a date"];
  if (kind === "int") {
    const n = Number(text.replace(/[,$\s]/g, ""));
    return Number.isFinite(n) && n >= 0 && n < 1e12 ? [Math.round(n)] : [null, "should be a whole number"];
  }
  if (kind === "float") return Number.isFinite(Number(text)) ? [Number(text)] : [null, "should be a number"];
  if (kind === "url") return SAFE_URL.test(text) && text.length <= 2000 ? [text] : [null, "should be a web address"];
  if (kind === "parcel") return /^[0-9.\-]{5,20}$/.test(text) ? [text] : [null, "should look like 35192.0101"];
  if (kind === "permits" || kind === "urls") {
    const list = (Array.isArray(value) ? value : text.split(/[;,\s]+/)).map((x) => String(x).trim()).filter(Boolean);
    if (kind === "permits") {
      const bad = list.find((x) => !PERMIT.test(x));
      return bad ? [null, `has "${bad}", which doesn't look like a permit number`] : [[...new Set(list.map((x) => x.toUpperCase()))]];
    }
    const bad = list.find((x) => !SAFE_URL.test(x));
    return bad ? [null, "has a link that isn't a web address"] : [list];
  }
  return [null, "can't be set"];
}

function validate(body) {
  const problems = [];
  const row = {};
  for (const [field, kind] of Object.entries(FIELDS)) {
    const [value, problem] = read(kind, body[field]);
    if (problem) problems.push(`${field} ${problem}.`);
    else if (value !== "" && !(Array.isArray(value) && !value.length)) row[field] = value;
  }
  if (!row.name) problems.push("A name is needed.");
  if (!row.status) row.status = "Pre-Application";
  if (("lat" in row) !== ("lng" in row)) problems.push("The pin needs both latitude and longitude.");
  if ("lat" in row && "lng" in row) {
    if (row.lat < BOUNDS.minLat || row.lat > BOUNDS.maxLat || row.lng < BOUNDS.minLng || row.lng > BOUNDS.maxLng) {
      problems.push("The pin is outside the Spokane area.");
    }
  }
  if (!row.permits) {
    problems.push("Give at least one permit number: every project is built from the city's records of it.");
  }
  return [problems.length ? null : row, problems];
}

function base64Utf8(text) {
  const bytes = new TextEncoder().encode(text);
  let out = "";
  for (let i = 0; i < bytes.length; i += 0x8000) out += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(out);
}

export async function onRequestPost({ request, env, data }) {
  if (!env.GITHUB_TOKEN) return json({ error: "The editor isn't set up yet: GITHUB_TOKEN is missing." }, 503);
  const text = await request.text();
  if (text.length > 100000) return json({ error: "That's too much text." }, 413);
  let body;
  try { body = JSON.parse(text); } catch { return json({ error: "That couldn't be read." }, 400); }
  if (!body || typeof body !== "object") return json({ error: "That couldn't be read." }, 400);
  const [row, problems] = validate(body);
  if (!row) return json({ error: problems.join(" "), problems }, 400);

  const permit = row.permits[0];
  const id = `city-${permit.toLowerCase()}`;
  const at = new Date().toISOString().replace(/\.\d+Z$/, "Z");
  const anchor = { permit, name: row.name, own: true };
  if (row.permits.length > 1) anchor.permits = row.permits.slice(1);
  if (row.address) anchor.address = row.address;
  if (row.parcelId) anchor.parcel = row.parcelId;
  if ("lat" in row) { anchor.lat = row.lat; anchor.lng = row.lng; }
  anchor.added_by = data.email || "";
  anchor.added_at = at;

  const set = {};
  for (const [field, value] of Object.entries(row)) if (!ANCHOR_ONLY.includes(field)) set[field] = value;
  const edit = { project: id, permits: row.permits, at, by: data.email || "", set, was: {}, unset: [],
                 note: "Added with Add project" };

  const repo = env.GITHUB_REPO || "spokanerising/spokane-in-progress";
  const put = (path, content, message) => fetch(`https://api.github.com/repos/${repo}/contents/${path}`, {
    method: "PUT",
    signal: AbortSignal.timeout(20000),   // don't hang the editor if GitHub doesn't answer (#79)
    headers: {
      authorization: `Bearer ${env.GITHUB_TOKEN}`,
      accept: "application/vnd.github+json",
      "x-github-api-version": "2022-11-28",
      "user-agent": "spokane-in-progress-editor",
      "content-type": "application/json",
    },
    // No "sha": GitHub refuses (422) if the file already exists, so nothing is overwritten.
    body: JSON.stringify({ message, content: base64Utf8(JSON.stringify(content, null, 2) + "\n"),
                           branch: env.GITHUB_BRANCH || "main" }),
  });

  // The edit first: on its own it waits harmlessly for its project. The
  // anchor's commit then starts the build with both in place.
  const stamp = at.replace(/[-:]/g, "");
  const rand = Math.random().toString(36).slice(2, 8);
  const editPath = `data/edits/${at.slice(0, 4)}/${at.slice(5, 7)}/${stamp}-${id}-${rand}.json`;
  const anchorPath = `data/anchors/${permit}.json`;
  const e = await put(editPath, edit, `Add project (details): ${row.name.slice(0, 80)}`);
  if (!e.ok) {
    const detail = (await e.text()).slice(0, 300);
    return json({ error: `GitHub didn't save the project (HTTP ${e.status}). ${detail}` }, 502);
  }
  const a = await put(anchorPath, anchor, `Add project: ${row.name.slice(0, 80)}`);
  if (a.status === 422) {
    return json({ error: `Permit ${permit} is already anchored, so the project is on the map (or on its way). ` +
                         "Your details (and pin, if you picked one) were saved as an edit to it." }, 409);
  }
  if (!a.ok) {
    const detail = (await a.text()).slice(0, 300);
    return json({ error: `GitHub saved the details but not the project's anchor (HTTP ${a.status}). ${detail}` }, 502);
  }
  return json({ ok: true, id, path: anchorPath, edit: editPath, at });
}
