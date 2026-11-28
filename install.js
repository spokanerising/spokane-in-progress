// Spokane in Progress as an installed app (issue #45, phase 2). Loaded on
// every page.
//   - Starts the offline copy (sw.js).
//   - In the installed app (opened from the Home Screen), links to other
//     websites open in Safari's in-app browser instead of replacing the app,
//     which has no address bar or Back button to return with.
//   - The installed app can sit open in the background for days. Coming back
//     after half an hour or more reloads the page, so the projects are the
//     morning's, not last week's.
//   - Not installed, in Safari on an iPhone or iPad: on the map page, from
//     the second visit on, a tip says how to add it to the Home Screen. It
//     shows once, ever.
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

  if (!standalone) { tip(); return; }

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

  function tip() {
    const ua = navigator.userAgent;
    const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
    const safari = /Safari/.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|GSA\//.test(ua);
    const box = document.querySelector(".mapwrap");
    if (!ios || !safari || !box) return;
    const store = window.localStorage;
    try {
      if (store.getItem("sip-a2hs")) return;
      // Count visits, not page loads: once per browser session.
      if (!sessionStorage.getItem("sip-visit")) {
        sessionStorage.setItem("sip-visit", "1");
        store.setItem("sip-visits", String(+(store.getItem("sip-visits") || 0) + 1));
      }
      if (+store.getItem("sip-visits") < 2) return;
    } catch {
      return; // storage blocked: we couldn't keep it to once
    }
    setTimeout(() => {
      if (document.body.dataset.detail === "open" || document.body.dataset.filters === "open") return;
      try { store.setItem("sip-a2hs", "shown"); } catch { /* fine */ }
      const card = document.createElement("aside");
      card.className = "a2hs";
      card.setAttribute("aria-labelledby", "a2hs-head");
      card.innerHTML = `<img class="a2hs__icon" src="/apple-touch-icon.png" alt="" width="44" height="44">
        <div class="a2hs__text">
          <p class="a2hs__head" id="a2hs-head">Add Spokane to your Home Screen</p>
          <p class="a2hs__how">In Safari, tap <b>Share</b> (it may be under <b>•••</b>), then <b>Add to Home Screen</b>. It opens full screen and works offline.</p>
        </div>
        <button type="button" class="a2hs__close" aria-label="Close the Home Screen tip"><svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M5 5l10 10M15 5 5 15"/></svg></button>`;
      card.querySelector("button").addEventListener("click", () => card.remove());
      box.append(card);
    }, 2500);
  }
})();
