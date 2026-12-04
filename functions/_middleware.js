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

export async function onRequest(context) {
  const path = new URL(context.request.url).pathname;
  if (path !== "/robots.txt" && isTrainingBot(context.request.headers.get("user-agent"))) {
    return new Response("Spokane in Progress doesn't allow AI training crawlers. Data: /projects.csv, CC BY 4.0.\n", {
      status: 403,
      headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" },
    });
  }
  return context.next();
}
