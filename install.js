// Spokane in Progress as an installed app (issue #45, phase 2). Loaded on
// every page.
//   - Starts the offline copy (sw.js).
//   - In the installed app (opened from the Home Screen), links to other
//     websites open in Safari's in-app browser instead of replacing the app,
//     which has no address bar or Back button to return with.
//   - The installed app can sit open in the background for days. Coming back
//     after half an hour or more reloads the page, so the projects are the
//     morning's, not last week's.
(() => {
  const standalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  document.documentElement.classList.toggle("is-app", standalone);

  // The tests serve the site through request interception, which a service
  // worker would bypass; they set __SIP_NO_SW (tests/harness.py).
  if ("serviceWorker" in navigator && !window.__SIP_NO_SW && window.isSecureContext) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => { /* the site works without it */ });
    });
  }

  if (!standalone) return;

  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.target || a.hasAttribute("download")) return;
    const url = new URL(a.href, location.href);
    if (url.origin === location.origin || !/^https?:$/.test(url.protocol)) return;
    a.target = "_blank";
    a.rel = "noopener";
  }, true);

  let hiddenAt = 0;
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { hiddenAt = Date.now(); return; }
    const away = hiddenAt ? Date.now() - hiddenAt : 0;
    const busy = document.querySelector("dialog[open]") || document.body.dataset.filters === "open";
    if (away > 30 * 60 * 1000 && !busy) location.reload();
  });
})();
