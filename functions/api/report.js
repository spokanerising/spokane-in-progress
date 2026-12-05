// POST /api/report?kind=weekly&date=2026-11-23   (the date in the city's file name)
// POST /api/report?kind=monthly&month=2026-10    (the month the report covers)
// POST /api/report?kind=gazette&date=2026-09-30  (the Official Gazette's date)
// POST /api/report?kind=accela&name=<file name>
//   A CSV downloaded from the city's permit portal's search (issue 158),
//   saved to accela-exports/ as "<today>-<name>.csv". accela.py reads it.
// POST /api/report?kind=sepa&name=<city file name>&project=<id, optional>
//   A SEPA environmental checklist (issue 156), saved to sepa-checklists/ as
//   "<project>--<name>.pdf" (or just the name). sepa.py reads it.
// The body is the PDF itself.
//
// Commits the city's permit report to permit-reports/ (weekly) or
// permit-reports/monthly/ (monthly), or the weekly Official Gazette to
// permit-reports/agendas/ (agendas.py reads its MFTE contracts), on GitHub,
// the same as uploading it on GitHub by hand. The commit starts the "Refresh project data" build, which
// reads the report, and the reminder workflow, which closes the "report due"
// issue. The sign-in check runs first (_middleware.js).
//
// Settings: the same GITHUB_TOKEN (Contents: read and write), GITHUB_REPO and
// GITHUB_BRANCH as /api/edit.

const MAX_BYTES = 10 * 1024 * 1024;
const MAX_GAZETTE_BYTES = 25 * 1024 * 1024;   // a Gazette with ordinances and maps runs bigger
const DATE = /^(\d{4})-(\d{2})-(\d{2})$/;
const MONTH = /^(\d{4})-(\d{2})$/;
const ID = /^[A-Za-z0-9._-]{1,120}$/;
const SEPA_TOKEN = /b\d{6,8}sepa/i;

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
  if (kind === "gazette") {
    const m = DATE.exec(params.get("date") || "");
    const day = m && new Date(`${m[0]}T12:00:00Z`);
    if (!m || !yearOk(+m[1]) || isNaN(day) || day.toISOString().slice(0, 10) !== m[0]) {
      return [null, "Pick the Gazette's date (e.g. 2026-09-30)."];
    }
    return [`permit-reports/agendas/official-gazette-${m[0]}.pdf`, `Official Gazette ${m[0]}`];
  }
  if (kind === "sepa") {
    const project = params.get("project") || "";
    if (project && !ID.test(project)) return [null, "That project id doesn't look right."];
    const name = (params.get("name") || "").replace(/\.pdf$/i, "").toLowerCase()
      .replace(/[^a-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 120);
    if (!name) return [null, "The file needs a name."];
    if (!project && !SEPA_TOKEN.test(name)) {
      return [null, "Pick the project: the file name doesn't have the city's SEPA number (like b2606838sepa) to find it by."];
    }
    return [`sepa-checklists/${project ? `${project}--` : ""}${name}.pdf`, `SEPA checklist ${name}${project ? ` for ${project}` : ""}`];
  }
  if (kind === "accela") {
    const name = (params.get("name") || "").replace(/\.csv$/i, "").toLowerCase()
      .replace(/[^a-z0-9._-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80) || "export";
    const today = new Date(Date.now() - 8 * 3600 * 1000).toISOString().slice(0, 10);   // Spokane's date
    return [`accela-exports/${today}-${name}.csv`, `Accela export ${name}`];
  }
  return [null, "Say whether it's the weekly report, the monthly report, the Official Gazette, a SEPA checklist or an Accela export."];
}

export async function onRequestPost({ request, env, data }) {
  if (!env.GITHUB_TOKEN) return json({ error: "The editor isn't set up yet: GITHUB_TOKEN is missing." }, 503);
  const params = new URL(request.url).searchParams;
  const [path, message] = target(params);
  if (!path) return json({ error: message }, 400);
  const max = params.get("kind") === "gazette" ? MAX_GAZETTE_BYTES : MAX_BYTES;
  const tooBig = `That ${params.get("kind") === "accela" ? "file" : "PDF"} is over ${max / 1024 / 1024} MB.`;
  if (Number(request.headers.get("content-length") || 0) > max) return json({ error: tooBig }, 413);

  const bytes = new Uint8Array(await request.arrayBuffer());
  if (!bytes.length) return json({ error: "The file was empty." }, 400);
  if (bytes.length > max) return json({ error: tooBig }, 413);
  if (params.get("kind") === "accela") {
    // The city's CSV starts with its column names: "Date","Record Number",...
    const head = new TextDecoder().decode(bytes.subarray(0, 300)).replace(/^\uFEFF/, "");
    if (!/record number/i.test(head.split(/\r?\n/)[0])) {
      return json({ error: "That isn't an export from the permit portal's search (no Record Number column)." }, 415);
    }
  } else if (String.fromCharCode(...bytes.subarray(0, 5)) !== "%PDF-") return json({ error: "That file isn't a PDF." }, 415);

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
  if (res.status === 422) {
    const what = { gazette: "Gazette", sepa: "checklist", accela: "export (same name today)" }[params.get("kind")] || "report";
    return json({ error: `That ${what} is already uploaded.`, path }, 409);
  }
  if (!res.ok) {
    const detail = (await res.text()).slice(0, 300);
    return json({ error: `GitHub didn't save the report (HTTP ${res.status}). ${detail}` }, 502);
  }
  const saved = await res.json();
  return json({ ok: true, path, bytes: bytes.length, commit: saved.commit && saved.commit.sha });
}
