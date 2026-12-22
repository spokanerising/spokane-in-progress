// Spokane in Progress: offline mode (issue #45, phase 2).
//
// The site's own files and projects.json come from the network first, as
// they would without this file, so a deploy or the morning's data shows up on
// the next visit. A copy of each is kept, and used when the network is gone or
// takes longer than a few seconds. Responses served from that copy carry an
// "X-SIP-Offline: 1" header; app.js uses it to say the data may be old.
//
// /vendor/ files never change (the version is in the folder name), so they
// come from the copy first. Map tiles from OpenFreeMap are kept for the areas
// you've looked at recently, up to TILE_LIMIT of them.
//
// Never touched: the editor (/admin/, /api/), uploaded photos and PDFs
// (/media/), Cloudflare's own paths, anything but GET, other websites.
//
// Change VERSION only when this file's behaviour changes; the browser picks up
// a new sw.js by itself, and old copies are cleared when it takes over.

const VERSION = "1";

// The kill switch (issue #79). If a bad deploy ever gets stuck in readers'
// offline copies, set OFF = true and deploy: on their next visit, every
// installed copy deletes its kept files, stops answering for the site, and
// reloads the page from the network. Set it back to false (and bump VERSION)
// to turn offline mode on again. tests/test_offline.py checks it.
const OFF = false;
const SHELL = `sip-shell-${VERSION}`;
const TILES = `sip-tiles-${VERSION}`;
const TILE_LIMIT = 400;
const SLOW_MS = 4000;

// Kept on install, so the app opens offline even before you've visited every page.
const PRECACHE = [
  "/", "/latest", "/stats", "/charts/", "/about", "/glossary",
  "/styles.css", "/brand.css", "/stages.js",
  "/app.js", "/latest.js", "/share.js", "/mylist.js", "/numbers.js", "/freshness.js", "/glossary.js", "/glossary.json", "/toc.js", "/stats.js", "/chartdata.js", "/chart-builder.js", "/about.js", "/install.js", "/oops.js", "/theme.js",
  "/projects.json", "/boundaries.geojson",
  "/site.webmanifest", "/favicon.svg", "/apple-touch-icon.png", "/brand/logo-primary.svg",
  "/vendor/maplibre-gl-4.7.1/maplibre-gl.js", "/vendor/maplibre-gl-4.7.1/maplibre-gl.css",
  "/vendor/fonts-5.3.0-sip1/fonts.css",
];

const SKIP = /^\/(admin|api|media|cdn-cgi)(\/|$)|^\/sw\.js$/;

self.addEventListener("install", (event) => {
  if (OFF) return event.waitUntil(self.skipWaiting());
  event.waitUntil((async () => {
    const cache = await caches.open(SHELL);
    // One at a time, so one missing file doesn't stop the rest.
    await Promise.all(PRECACHE.map((path) =>
      fetch(path, { cache: "no-cache" }).then((r) => (r.ok ? cache.put(path, r) : null)).catch(() => null)));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  if (OFF) {
    return event.waitUntil((async () => {
      for (const key of await caches.keys()) if (key.startsWith("sip-")) await caches.delete(key);
      await self.registration.unregister();
      for (const client of await self.clients.matchAll({ type: "window" })) client.navigate(client.url);
    })());
  }
  event.waitUntil((async () => {
    const keep = new Set([SHELL, TILES]);
    for (const key of await caches.keys()) if (key.startsWith("sip-") && !keep.has(key)) await caches.delete(key);
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (OFF || req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin === self.location.origin) {
    if (SKIP.test(url.pathname)) return;
    if (url.pathname.startsWith("/vendor/")) return event.respondWith(cacheFirst(req));
    return event.respondWith(networkFirst(req, event));
  }
  if (url.hostname === "tiles.openfreemap.org") return event.respondWith(tile(req, event));
});

// The key a response is kept under: pages without their ?filters (so /?p=…
// finds the map page), everything else as asked.
function keyFor(req) {
  const url = new URL(req.url);
  if (req.mode === "navigate") return url.pathname === "/index.html" ? "/" : url.pathname;
  return url.pathname;
}

function marked(res) {
  const headers = new Headers(res.headers);
  headers.set("X-SIP-Offline", "1");
  return new Response(res.body, { status: res.status, statusText: res.statusText, headers });
}

async function networkFirst(req, event) {
  const cache = await caches.open(SHELL);
  const key = keyFor(req);
  const network = fetch(req).then((res) => {
    if (res.ok && res.type === "basic") event.waitUntil(cache.put(key, res.clone()));
    return res;
  });
  let timer;
  const slow = new Promise((resolve) => { timer = setTimeout(resolve, SLOW_MS, "slow"); });
  try {
    const first = await Promise.race([network, slow]);
    if (first !== "slow") { clearTimeout(timer); return first; }
    // Slow: answer from the copy if there is one; the download still refreshes it.
    const kept = await cache.match(key);
    if (kept) { event.waitUntil(network.catch(() => null)); return marked(kept); }
    return await network;
  } catch (error) {
    clearTimeout(timer);
    const kept = (await cache.match(key)) || (req.mode === "navigate" ? await cache.match("/") : null);
    if (kept) return marked(kept);
    throw error;
  }
}

async function cacheFirst(req) {
  const cache = await caches.open(SHELL);
  const kept = await cache.match(req, { ignoreSearch: true });
  if (kept) return kept;
  const res = await fetch(req);
  if (res.ok) cache.put(new URL(req.url).pathname, res.clone());
  return res;
}

// Tiles: the kept copy first (tiles change rarely), else the network, keeping
// the newest TILE_LIMIT. The map style itself comes from the network first.
async function tile(req, event) {
  const cache = await caches.open(TILES);
  const isStyle = /\/styles\//.test(new URL(req.url).pathname);
  const kept = await cache.match(req);
  if (kept && !isStyle) return kept;
  try {
    const res = await fetch(req);
    if (res.ok) event.waitUntil(cache.put(req, res.clone()).then(() => trim(cache)));
    return res;
  } catch (error) {
    if (kept) return kept;
    throw error;
  }
}

let trimming = false;
async function trim(cache) {
  if (trimming) return;
  trimming = true;
  try {
    const keys = await cache.keys();
    for (let i = 0; i < keys.length - TILE_LIMIT; i++) await cache.delete(keys[i]);   // oldest first
  } finally {
    trimming = false;
  }
}
