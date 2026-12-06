// POST /api/upload?project=<id>&name=<original file name>
// The body is the file itself. Photos arrive already shrunk by editor.js.
//
// Saves the file to the R2 bucket bound as MEDIA and answers with its web
// address (/media/<project>/<stamp>-<random>.<ext>). Uploading doesn't change
// the project: the address goes into the edit form, and Save records it.
//
// Setting (Cloudflare Pages > the project > Settings > Bindings):
//   MEDIA   an R2 bucket binding (the bucket is sip-media)

const MAX_BYTES = 25 * 1024 * 1024;     // photos (already shrunk in the browser)
const MAX_PDF_BYTES = 10 * 1024 * 1024; // PDFs: link first, upload only small ones
const ID = /^[A-Za-z0-9._-]{1,120}$/;
const TYPES = {
  jpg: { type: "image/jpeg", test: (b) => b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff },
  png: { type: "image/png", test: (b) => b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4e && b[3] === 0x47 },
  webp: { type: "image/webp", test: (b) => ascii(b, 0, 4) === "RIFF" && ascii(b, 8, 12) === "WEBP" },
  pdf: { type: "application/pdf", test: (b) => ascii(b, 0, 5) === "%PDF-" },
};

function ascii(bytes, from, to) {
  return String.fromCharCode(...bytes.subarray(from, to));
}

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

// Smaller copies of an uploaded photo (issue 234), made in the browser:
// ?project=<id>&variant=<the original's key>&w=<width>, body a WebP. Saved
// next to the original as <stem>-w<width>.webp. Never overwrites the original.
const WIDTHS = [32, 480, 960, 1600];
const ORIGINAL = /^([A-Za-z0-9._-]{1,120})\/([0-9TZ]{16}-[0-9a-f]{8})\.(jpg|png|webp)$/;

async function saveVariant({ url, env, data, bytes, project }) {
  const m = ORIGINAL.exec(url.searchParams.get("variant") || "");
  const w = Number(url.searchParams.get("w"));
  if (!m || m[1] !== project || !WIDTHS.includes(w)) return json({ error: "Unknown photo or size." }, 400);
  if (!TYPES.webp.test(bytes)) return json({ error: "Smaller copies must be WebP." }, 415);
  if (bytes.length > 4 * 1024 * 1024) return json({ error: "That copy is too big." }, 413);
  if (!(await env.MEDIA.head(`${m[1]}/${m[2]}.${m[3]}`))) return json({ error: "The original photo isn't there." }, 404);
  const key = `${m[1]}/${m[2]}-w${w}.webp`;
  await env.MEDIA.put(key, bytes, {
    httpMetadata: { contentType: "image/webp" },
    customMetadata: { by: data.email || "", project, variantOf: m[0] },
  });
  return json({ ok: true, url: `${url.origin}/media/${key}`, key, bytes: bytes.length });
}

export async function onRequestPost({ request, env, data }) {
  if (!env.MEDIA) return json({ error: "File storage isn't set up yet: the MEDIA bucket isn't connected." }, 503);
  const url = new URL(request.url);
  const project = url.searchParams.get("project") || "";
  if (!ID.test(project)) return json({ error: "Unknown project." }, 400);
  const declared = Number(request.headers.get("content-length") || 0);
  if (declared > MAX_BYTES) return json({ error: "That file is over 25 MB." }, 413);

  const bytes = new Uint8Array(await request.arrayBuffer());
  if (!bytes.length) return json({ error: "The file was empty." }, 400);
  if (url.searchParams.has("variant")) return saveVariant({ url, env, data, bytes, project });
  if (bytes.length > MAX_BYTES) return json({ error: "That file is over 25 MB." }, 413);
  // What the file really is, from its first bytes, not its name.
  const ext = Object.keys(TYPES).find((k) => TYPES[k].test(bytes));
  if (!ext) return json({ error: "Only JPEG, PNG or WebP photos and PDFs can be uploaded." }, 415);
  if (ext === "pdf" && bytes.length > MAX_PDF_BYTES) {
    return json({ error: "That PDF is over 10 MB. Paste a link to it instead, or compress it first." }, 413);
  }

  const original = (url.searchParams.get("name") || "").replace(/[^\w .()-]/g, "").slice(0, 120);
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z");
  const rand = crypto.getRandomValues(new Uint8Array(4)).reduce((s, b) => s + b.toString(16).padStart(2, "0"), "");
  const key = `${project}/${stamp}-${rand}.${ext}`;
  await env.MEDIA.put(key, bytes, {
    httpMetadata: { contentType: TYPES[ext].type },
    customMetadata: { by: data.email || "", name: original, project },
  });
  return json({ ok: true, url: `${url.origin}/media/${key}`, key, type: TYPES[ext].type, bytes: bytes.length });
}
