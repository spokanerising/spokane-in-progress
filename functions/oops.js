// POST /oops: a script error a reader's browser hit (oops.js), or a Content
// Security Policy report (the report-only policy in _headers). Public on
// purpose: anyone's browser may send one. Kept small and dull: one JSON file
// per report in the R2 bucket bound as MEDIA, under _errors/<day>/, which
// /media/ never serves. /api/errors lists them for /admin/ (issue #79).

const MAX_BYTES = 4096;
const ORIGINS = /^https:\/\/(projects\.spokanerising\.com|[a-z0-9-]+\.spokane-in-progress\.pages\.dev)$/;
const text = (v, n) => String(v == null ? "" : v).replace(/[\u0000-\u001f]+/g, " ").slice(0, n);

export async function onRequestPost({ request, env }) {
  const origin = request.headers.get("origin") || "";
  const type = (request.headers.get("content-type") || "").toLowerCase();
  const csp = type.includes("csp-report") || type.includes("reports+json");
  // Browsers send an Origin with script reports; CSP reports may not have one.
  if (!csp && !ORIGINS.test(origin)) return new Response(null, { status: 403 });
  if (!env.MEDIA) return new Response(null, { status: 204 });
  const raw = await request.text();
  if (!raw || raw.length > MAX_BYTES) return new Response(null, { status: 413 });
  let body;
  try { body = JSON.parse(raw); } catch { return new Response(null, { status: 400 }); }

  let record;
  if (csp) {
    const r = Array.isArray(body) ? (body[0] && body[0].body) || {} : body["csp-report"] || body;
    record = {
      kind: "csp",
      message: `Blocked ${text(r["effective-directive"] || r.effectiveDirective || r["violated-directive"], 60)}: `
             + text(r["blocked-uri"] || r.blockedURL, 200),
      page: text(r["document-uri"] || r.documentURL, 200).replace(/^https?:\/\/[^/]+/, "").replace(/\?.*$/, ""),
      source: text(r["source-file"] || r.sourceFile, 200),
      line: Number(r["line-number"] || r.lineNumber) || 0,
    };
  } else {
    record = {
      kind: "script",
      message: text(body.message, 300),
      source: text(body.source, 200),
      line: Number(body.line) || 0,
      col: Number(body.col) || 0,
      stack: text(body.stack, 1200),
      page: text(body.page, 200),
      ua: text(body.ua, 200),
    };
    if (!record.message) return new Response(null, { status: 400 });
  }
  const now = new Date();
  record.at = now.toISOString();
  const day = record.at.slice(0, 10);
  const rand = crypto.getRandomValues(new Uint8Array(3)).reduce((s, b) => s + b.toString(16).padStart(2, "0"), "");
  await env.MEDIA.put(`_errors/${day}/${record.at.replace(/[-:.]/g, "")}-${rand}.json`, JSON.stringify(record),
                      { httpMetadata: { contentType: "application/json" } });
  return new Response(null, { status: 204 });
}
