// GET /api/visitors?days=7|30|90: how many people read the site, for
// /admin/visitors/ and the "visits this week" link in the Editor's header.
//
// The numbers come from Cloudflare Web Analytics (the cookieless counter on
// every page, issue 100) through Cloudflare's GraphQL API. Only the editor gets
// here (_middleware.js). Real readers only: the live address, bots left out.
// The tests and the preview sites report to the same counter, which is why the
// Cloudflare dashboard's own totals look far bigger.
//
// Settings (Cloudflare Pages > the project > Settings > Variables and secrets):
//   CF_ANALYTICS_TOKEN  secret: an API token with Account > Account Analytics > Read
//   CF_ACCOUNT_ID       optional; defaults to the site's account

const ACCOUNT = "90766a823eaa4ab8bb6a0153b7d6c6eb";
const HOST = "projects.spokanerising.com";
const ZONE = "America/Los_Angeles";
const RANGES = [7, 30, 90];

const json = (body, status = 200, cache = "no-store") =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": cache },
  });

const QUERY = `query($a: string, $f: AccountRumPageloadEventsAdaptiveGroupsFilter_InputObject,
  $p: AccountRumPageloadEventsAdaptiveGroupsFilter_InputObject, $s: AccountRumPerformanceEventsAdaptiveGroupsFilter_InputObject) {
  viewer { accounts(filter: {accountTag: $a}) {
    total: rumPageloadEventsAdaptiveGroups(filter: $f, limit: 1) { count sum { visits } }
    prev: rumPageloadEventsAdaptiveGroups(filter: $p, limit: 1) { count sum { visits } }
    hours: rumPageloadEventsAdaptiveGroups(filter: $f, limit: 5000, orderBy: [datetimeHour_ASC]) { count sum { visits } dimensions { datetimeHour } }
    paths: rumPageloadEventsAdaptiveGroups(filter: $f, limit: 40, orderBy: [count_DESC]) { count dimensions { requestPath } }
    sources: rumPageloadEventsAdaptiveGroups(filter: $f, limit: 15, orderBy: [sum_visits_DESC]) { sum { visits } dimensions { refererHost } }
    countries: rumPageloadEventsAdaptiveGroups(filter: $f, limit: 8, orderBy: [sum_visits_DESC]) { sum { visits } dimensions { countryName } }
    devices: rumPageloadEventsAdaptiveGroups(filter: $f, limit: 5, orderBy: [count_DESC]) { count dimensions { deviceType } }
    speed: rumPerformanceEventsAdaptiveGroups(filter: $s, limit: 1) { count quantiles { pageLoadTimeP50 } }
  } }
}`;

const iso = (t) => new Date(t).toISOString().slice(0, 19) + "Z";
const filter = (from, to) => ({ AND: [{ datetime_geq: iso(from), datetime_leq: iso(to) }, { bot: 0 }, { requestHost: HOST }] });
const localDay = new Intl.DateTimeFormat("en-CA", { timeZone: ZONE, year: "numeric", month: "2-digit", day: "2-digit" });

// "/stats.html", "/stats" and "/stats/" are one page; so are "/" and "/index.html".
export function cleanPath(p) {
  p = String(p || "/").split(/[?#]/)[0].replace(/\/index\.html$/, "/").replace(/\.html$/, "");
  if (p.startsWith("/p/") || p.startsWith("/n/") || p.startsWith("/d/") || p.startsWith("/by/")) return p.endsWith("/") ? p : p + "/";
  return p.length > 1 ? p.replace(/\/$/, "") : "/";
}

// Cloudflare's answer, turned into what the page shows.
export function shape(acct, days, now) {
  const n = (g) => (g && g[0] ? g[0] : {});
  const total = n(acct.total), prev = n(acct.prev);
  // Days in Spokane's time, not UTC, with the empty ones kept.
  const daily = new Map();
  for (let t = now - (days - 1) * 864e5; t <= now; t += 864e5) daily.set(localDay.format(t), { date: localDay.format(t), visits: 0, views: 0 });
  for (const h of acct.hours || []) {
    const d = daily.get(localDay.format(new Date(h.dimensions.datetimeHour)));
    if (d) { d.visits += h.sum.visits; d.views += h.count; }
  }
  const pages = new Map();
  for (const g of acct.paths || []) {
    const p = cleanPath(g.dimensions.requestPath);
    pages.set(p, (pages.get(p) || 0) + g.count);
  }
  const views = total.count || 0;
  const devices = (acct.devices || []).map((g) => ({ type: g.dimensions.deviceType || "unknown", views: g.count }));
  const phone = devices.filter((d) => d.type === "mobile").reduce((s, d) => s + d.views, 0);
  const sp = n(acct.speed);
  return {
    days,
    visits: (total.sum || {}).visits || 0,
    views,
    prevVisits: (prev.sum || {}).visits || 0,
    prevViews: prev.count || 0,
    phoneShare: views ? phone / views : null,
    loadMs: sp.count ? Math.round(sp.quantiles.pageLoadTimeP50) : null,
    daily: [...daily.values()],
    pages: [...pages].map(([path, v]) => ({ path, views: v })).sort((a, b) => b.views - a.views).slice(0, 10),
    // Moving between the site's own pages isn't a source.
    sources: (acct.sources || []).map((g) => ({ host: g.dimensions.refererHost || "", visits: g.sum.visits }))
      .filter((s) => s.visits > 0 && s.host !== HOST).slice(0, 8),
    countries: (acct.countries || []).map((g) => ({ code: g.dimensions.countryName || "", visits: g.sum.visits })).filter((c) => c.visits > 0),
    devices,
  };
}

export async function onRequestGet({ request, env }) {
  const days = Number(new URL(request.url).searchParams.get("days")) || 30;
  if (!RANGES.includes(days)) return json({ error: "days must be 7, 30 or 90" }, 400);
  if (!env.CF_ANALYTICS_TOKEN) return json({ error: "setup", message: "The Visitors page needs its Cloudflare key (CF_ANALYTICS_TOKEN)." }, 503);
  const now = Date.now(), from = now - days * 864e5;
  const body = { query: QUERY, variables: {
    a: env.CF_ACCOUNT_ID || ACCOUNT, f: filter(from, now), p: filter(from - days * 864e5, from), s: filter(from, now),
  } };
  let res, out;
  try {
    res = await fetch("https://api.cloudflare.com/client/v4/graphql", {
      method: "POST",
      headers: { authorization: `Bearer ${env.CF_ANALYTICS_TOKEN}`, "content-type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(15000),
    });
    out = await res.json();
  } catch {
    return json({ error: "Couldn't reach Cloudflare's analytics. Try again in a minute." }, 502);
  }
  if (!res.ok || out.errors?.length || !out.data?.viewer?.accounts?.[0]) {
    const why = (out.errors || []).map((e) => e.message).join("; ") || `HTTP ${res.status}`;
    return json({ error: `Cloudflare said no: ${why}. Check that the key can read Account Analytics.` }, 502);
  }
  // Ten minutes in the editor's browser: switching ranges back and forth stays quick.
  return json(shape(out.data.viewer.accounts[0], days, now), 200, "private, max-age=600");
}
