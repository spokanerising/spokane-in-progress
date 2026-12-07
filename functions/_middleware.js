// Runs before every page request (issue #89, phase 4): AI training crawlers
// get a 403 and a one-line note; everyone else, search engines and AI answer
// bots included, gets the page. robots.txt asks the same crawlers to stay
// away; this catches the ones that don't ask. A crawler that lies about its
// name gets through, which only Cloudflare's IP-based bot checks could stop,
// and those need the domain's DNS on Cloudflare.
//
// The list is ai_bots.json's "blocked" tokens, less the robots.txt-only
// switches (Google-Extended, Applebot-Extended), which never fetch pages.
// tests/test_bots.py checks the two match. _routes.json says which addresses
// run this: pages, not images, scripts or map tiles.

const TRAINING_BOTS = ["GPTBot", "ClaudeBot", "CCBot", "Bytespider", "meta-externalagent", "cohere-training-data-crawler", "CohereBot"];

// A token counts only as a whole word in the user agent, so "ClaudeBot" never
// catches "Claude-SearchBot" or "Claude-User".
const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const PATTERN = new RegExp(`(^|[^A-Za-z0-9-])(${TRAINING_BOTS.map(escape).join("|")})(?=$|[^A-Za-z0-9-])`, "i");

export const isTrainingBot = (ua) => PATTERN.test(ua || "");

// The home page, Stats and the Glossary draw their numbers and terms with
// JavaScript. As they're served, each spot marked <!--pre:key-->…<!--/pre:key-->
// gets its block from data/prerender.json (prerender.py, issue #89), so
// readers and crawlers without JavaScript get the same numbers and words.
// Anything missing or failing: the page goes out as it is.
const PRERENDERED = new Set(["/", "/index.html", "/stats", "/stats.html", "/glossary", "/glossary.html", "/latest", "/latest.html", "/wrapped", "/wrapped.html"]);
const MARK = /<!--pre:([a-z-]+)-->([\s\S]*?)<!--\/pre:\1-->/g;

export const fill = (page, blocks) =>
  page.replace(MARK, (whole, key, inner) => `<!--pre:${key}-->${Object.hasOwn(blocks, key) ? blocks[key] : inner}<!--/pre:${key}-->`);

async function prerendered(context) {
  // Ask for the whole page every time: the file's own ETag doesn't change
  // when only the numbers do.
  const headers = new Headers(context.request.headers);
  headers.delete("if-none-match");
  headers.delete("if-modified-since");
  const res = await context.next(new Request(context.request, { headers }));
  if (res.status !== 200 || !(res.headers.get("content-type") || "").includes("text/html")) return res;
  try {
    const data = await context.env.ASSETS.fetch(new URL("/data/prerender.json", context.request.url));
    if (!data.ok) return res;
    const { blocks } = await data.json();
    const out = new Headers(res.headers);
    ["content-length", "etag", "last-modified"].forEach((h) => out.delete(h));
    return new Response(fill(await res.text(), blocks || {}), { status: 200, headers: out });
  } catch (err) {
    return res;
  }
}

// /p/<id>/full.html is the chunk of a project page the map panel loads, not
// a page. Search engines are told not to list it, so it can't compete with
// the real page.
const FRAGMENT = /^\/p\/[^/]+\/full(\.html)?$/;

function noindex(res) {
  const out = new Response(res.body, res);
  out.headers.set("x-robots-tag", "noindex");
  return out;
}

export async function onRequest(context) {
  const path = new URL(context.request.url).pathname;
  if (path !== "/robots.txt" && isTrainingBot(context.request.headers.get("user-agent"))) {
    return new Response("Spokane in Progress doesn't allow AI training crawlers. Data: /projects.csv, CC BY 4.0.\n", {
      status: 403,
      headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" },
    });
  }
  if (context.request.method === "GET" && PRERENDERED.has(path)) return prerendered(context);
  if (FRAGMENT.test(path)) return noindex(await context.next());
  return context.next();
}
