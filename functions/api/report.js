// POST /api/report?kind=weekly&date=2026-11-23   (the date in the city's file name)
// POST /api/report?kind=monthly&month=2026-10    (the month the report covers)
// The body is the PDF itself.
//
// Commits the city's permit report to permit-reports/ (weekly) or
// permit-reports/monthly/ (monthly) on GitHub, the same as uploading it on
// GitHub by hand. The commit starts the "Refresh project data" build, which
// reads the report, and the reminder workflow, which closes the "report due"
// issue. The sign-in check runs first (_middleware.js).
//
// Settings: the same GITHUB_TOKEN (Contents: read and write), GITHUB_REPO and
// GITHUB_BRANCH as /api/edit.

const MAX_BYTES = 10 * 1024 * 1024;
const DATE = /^(\d{4})-(\d{2})-(\d{2})$/;
const MONTH = /^(\d{4})-(\d{2})$/;

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

function base64(bytes) {
  let out = "";
  for (let i = 0; i < bytes.length; i += 0x8000) out += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(out);
}

const yearOk = (y) => y >= 2015 && y <= new Date().getUTCFullYear() + 1;

// Returns [path, commit message] or [null, problem].
function target(params) {
  const kind = params.get("kind");
  if (kind === "weekly") {
    const m = DATE.exec(params.get("date") || "");
    const day = m && new Date(`${m[0]}T12:00:00Z`);
    if (!m || !yearOk(+m[1]) || isNaN(day) || day.toISOString().slice(0, 10) !== m[0]) {
      return [null, "Pick the date in the city's file name (e.g. 2026-11-23)."];
    }
    return [`permit-reports/daily-activity-report-${m[0]}.pdf`, `Weekly permit report ${m[0]}`];
  }
  if (kind === "monthly") {
    const m = MONTH.exec(params.get("month") || "");
    if (!m || !yearOk(+m[1]) || +m[2] < 1 || +m[2] > 12) return [null, "Pick the month the report covers."];
    return [`permit-reports/monthly/monthly-permit-report-${m[0]}.pdf`, `Monthly permit report ${m[0]}`];
  }
  return [null, "Say whether it's the weekly or the monthly report."];
}

export async function onRequestPost({ request, env, data }) {
  if (!env.GITHUB_TOKEN) return json({ error: "The editor isn't set up yet: GITHUB_TOKEN is missing." }, 503);
  const [path, message] = target(new URL(request.url).searchParams);
  if (!path) return json({ error: message }, 400);
  if (Number(request.headers.get("content-length") || 0) > MAX_BYTES) return json({ error: "That PDF is over 10 MB." }, 413);

  const bytes = new Uint8Array(await request.arrayBuffer());
  if (!bytes.length) return json({ error: "The file was empty." }, 400);
  if (bytes.length > MAX_BYTES) return json({ error: "That PDF is over 10 MB." }, 413);
  if (String.fromCharCode(...bytes.subarray(0, 5)) !== "%PDF-") return json({ error: "That file isn't a PDF." }, 415);

  const repo = env.GITHUB_REPO || "spokanerising/spokane-in-progress";
  const res = await fetch(`https://api.github.com/repos/${repo}/contents/${path}`, {
    method: "PUT",
    signal: AbortSignal.timeout(20000),   // don't hang the editor if GitHub doesn't answer (#79)
    headers: {
      authorization: `Bearer ${env.GITHUB_TOKEN}`,
      accept: "application/vnd.github+json",
      "x-github-api-version": "2022-11-28",
      "user-agent": "spokane-in-progress-editor",
      "content-type": "application/json",
    },
    body: JSON.stringify({ message: `${message} (uploaded by ${data.email || "the editor"})`,
                           content: base64(bytes), branch: env.GITHUB_BRANCH || "main" }),
  });
  // Without a "sha", GitHub refuses to replace a file that's already there.
  if (res.status === 422) return json({ error: "That report is already uploaded.", path }, 409);
  if (!res.ok) {
    const detail = (await res.text()).slice(0, 300);
    return json({ error: `GitHub didn't save the report (HTTP ${res.status}). ${detail}` }, 502);
  }
  const saved = await res.json();
  return json({ ok: true, path, bytes: bytes.length, commit: saved.commit && saved.commit.sha });
}
