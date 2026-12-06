// GET /media/<project>/<file>: photos and PDFs uploaded through the editor,
// served from the R2 bucket bound as MEDIA. Public, like the rest of the site.
// File names are chosen by /api/upload and never reused, so they're cached for
// a year.

//
// Smaller copies of photos (issue 234) are <stem>-w<width>.webp. Pages ask for
// them for every uploaded photo; until a copy exists, the original stands in,
// cached for an hour only (and marked x-sip-variant: missing), so the copy
// shows up once it's made.
const KEY = /^[A-Za-z0-9._-]{1,120}\/[0-9TZ]{16}-[0-9a-f]{8}(-w(?:32|480|960|1600))?\.(jpg|png|webp|pdf)$/;

export async function onRequestGet({ params, env, request }) {
  const key = Array.isArray(params.path) ? params.path.join("/") : String(params.path || "");
  const m = KEY.exec(key);
  if (!env.MEDIA || !m || (m[1] && m[2] !== "webp")) return new Response("Not found", { status: 404 });
  let object = await env.MEDIA.get(key, { onlyIf: request.headers });
  let standIn = false;
  if (!object && m[1]) {
    const stem = key.slice(0, -(m[1].length + 5));
    for (const ext of ["jpg", "png", "webp"]) {
      object = await env.MEDIA.get(`${stem}.${ext}`);
      if (object) { standIn = true; break; }
    }
  }
  if (!object) return new Response("Not found", { status: 404 });
  const headers = new Headers();
  object.writeHttpMetadata(headers);
  headers.set("etag", object.httpEtag);
  headers.set("cache-control", standIn ? "public, max-age=3600" : "public, max-age=31536000, immutable");
  if (m[1]) headers.set("x-sip-variant", standIn ? "missing" : "ok");
  headers.set("x-content-type-options", "nosniff");
  if (key.endsWith(".pdf")) {
    const name = (object.customMetadata && object.customMetadata.name) || "document.pdf";
    headers.set("content-disposition", `inline; filename="${name.replace(/"/g, "")}"`);
  }
  // A conditional request that matched: the browser's copy is current.
  if (!("body" in object) || !object.body) return new Response(null, { status: 304, headers });
  return new Response(object.body, { headers });
}

export const onRequestHead = onRequestGet;
