// POST /api/linkinfo {"url": "https://…"}: reads an article's headline, outlet
// and date from the page's own tags, for the editor's "Fill in from link"
// button on news links (#88). Signed-in only (_middleware.js).
//
// It only reads: nothing is saved here. Sites that block it, or pages
// without the tags, just leave the boxes for typing.

const MAX_BYTES = 600_000;
const TIMEOUT_MS = 8000;
const UA = "Mozilla/5.0 (compatible; SpokaneInProgress/1.0; +https://projects.spokanerising.com/about)";

const json = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

const ENTITIES = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", rsquo: "’", lsquo: "‘", rdquo: "”", ldquo: "“", mdash: "—", ndash: "–", hellip: "…" };
export function decode(text) {
  return String(text || "")
    .replace(/&#x([0-9a-f]+);/gi, (_, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/&#(\d+);/g, (_, d) => String.fromCodePoint(Number(d)))
    .replace(/&([a-z]+);/gi, (m, n) => ENTITIES[n.toLowerCase()] ?? m)
    .replace(/\s+/g, " ")
    .trim();
}

// The content of the first <meta> whose property, name or itemprop is one of names.
export function meta(html, names) {
  for (const name of names) {
    const esc = name.replace(/[.:]/g, "\\$&");
    for (const tag of html.match(/<meta\b[^>]*>/gi) || []) {
      if (!new RegExp(`\\b(?:property|name|itemprop)\\s*=\\s*["']${esc}["']`, "i").test(tag)) continue;
      const m = /\bcontent\s*=\s*(?:"([^"]*)"|'([^']*)')/i.exec(tag);
      if (m) return decode(m[1] ?? m[2]);
    }
  }
  return "";
}

export function readTags(html) {
  let headline = meta(html, ["og:title", "twitter:title"]);
  if (!headline) {
    const t = /<title[^>]*>([\s\S]*?)<\/title>/i.exec(html);
    headline = t ? decode(t[1]) : "";
  }
  const outlet = meta(html, ["og:site_name", "application-name"]);
  // "Headline | The Inlander" -> "Headline"
  if (outlet && headline.length > outlet.length + 3) {
    for (const sep of [" | ", " - ", " – ", " — "]) {
      if (headline.endsWith(sep + outlet)) headline = headline.slice(0, -(sep.length + outlet.length));
    }
  }
  let when = meta(html, ["article:published_time", "datePublished", "parsely-pub-date", "pubdate", "date", "sailthru.date", "dc.date"]);
  if (!when) {
    const ld = /"datePublished"\s*:\s*"([^"]+)"/.exec(html);
    when = ld ? ld[1] : "";
  }
  const date = (/^\d{4}-\d{2}-\d{2}/.exec(when) || [""])[0];
  return { headline: headline.slice(0, 300), outlet: outlet.slice(0, 100), date };
}

function publicUrl(raw) {
  let u;
  try { u = new URL(String(raw || "").trim()); } catch { return null; }
  if (!/^https?:$/.test(u.protocol)) return null;
  const host = u.hostname.toLowerCase();
  if (!host.includes(".") || host === "localhost" || host.endsWith(".local") || host.endsWith(".internal")) return null;
  if (/^[\d.]+$/.test(host) || host.startsWith("[")) return null;   // bare IP addresses
  return u;
}

export async function onRequestPost({ request }) {
  let body;
  try { body = await request.json(); } catch { return json({ error: "Send a link." }, 400); }
  const url = publicUrl(body && body.url);
  if (!url) return json({ error: "That isn't a public web address." }, 400);

  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS);
  let res;
  try {
    res = await fetch(url.toString(), { headers: { "user-agent": UA, accept: "text/html" }, redirect: "follow", signal: ctl.signal });
  } catch {
    clearTimeout(timer);
    return json({ error: "The site didn't answer. Type the details in instead." }, 502);
  }
  if (!res.ok) {
    clearTimeout(timer);
    return json({ error: `The site answered ${res.status}. Type the details in instead.` }, 502);
  }
  // Read the top of the page only; the tags live in <head>.
  let html = "";
  try {
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let bytes = 0;
    while (bytes < MAX_BYTES) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.length;
      html += dec.decode(value, { stream: true });
      if (/<\/head>/i.test(html)) break;
    }
    reader.cancel().catch(() => {});
  } catch {
    // whatever arrived is still worth reading
  } finally {
    clearTimeout(timer);
  }
  const found = readTags(html);
  if (!found.headline && !found.outlet && !found.date) {
    return json({ error: "The page has no headline or date tags. Type them in instead." }, 422);
  }
  return json(found);
}
