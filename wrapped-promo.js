// Spokane in Progress — Housing Wrapped's way in, through Jan. 15 (theme.js
// loads this file only until then; wrapped-promo.css styles it).
//   Wide screens: a gradient "2026 Wrapped" pill just left of the site menu.
//   Phones, on the map: the first visit gets a welcome card. Playing or
//   closing it shrinks it into a story bubble at the top of the map, which
//   stays there from then on. (localStorage "wrappedWelcomed")
// Neighborhood pages get their own button from pages.py.

(() => {
  const YEAR = 2026;
  const KEY = "wrappedWelcomed";
  const phone = () => window.matchMedia("(max-width: 860px), (max-width: 960px) and (max-height: 520px)").matches;
  const seen = () => { try { return localStorage.getItem(KEY) === "1"; } catch (e) { return true; } };
  const remember = () => { try { localStorage.setItem(KEY, "1"); } catch (e) { /* private mode: card again next time */ } };

  // ---- the header pill ----------------------------------------------------------
  document.querySelectorAll(".masthead__nav, .pagenav").forEach((nav) => {
    const a = document.createElement("a");
    a.className = "wpromo-pill";
    a.href = "/wrapped";
    a.innerHTML = `<span class="wpromo-pill__y">${YEAR}</span><span class="wpromo-pill__w">Wrapped</span>`;
    a.setAttribute("aria-label", `Housing Wrapped ${YEAR}`);
    // Hung just left of the menu, so nothing already on the page moves when it arrives.
    if (getComputedStyle(nav).position === "static") nav.style.position = "relative";
    nav.prepend(a);
    fit(a);
  });
  // Where the header is tight, drop to the "2026" chip alone, and if even that
  // would sit on the title or tagline, leave it out at that width.
  function fit(a) {
    const head = a.closest("header") || document.body;  // text boxes, not the full-width blocks:
    const clash = () => {
      const r = a.getBoundingClientRect();
      return [...head.querySelectorAll("h1, p, .masthead__title")]
        .some((e) => { const t = document.createRange(); t.selectNodeContents(e); const q = t.getBoundingClientRect(); return q.width && q.right > r.left - 8 && q.left < r.right && q.bottom > r.top && q.top < r.bottom; });
    };
    const check = () => {
      // Same line and same gap as the menu's own links.
      const nav = a.parentElement, link = nav.querySelector("a:not(.wpromo-pill)");
      if (link) {
        const n = nav.getBoundingClientRect(), l = link.getBoundingClientRect();
        a.style.top = `${l.top + l.height / 2 - n.top}px`;
      }
      a.style.right = `calc(100% + ${parseFloat(getComputedStyle(nav).columnGap) || 18}px)`;
      a.classList.remove("wpromo-pill--mini", "wpromo-pill--off");
      if (clash()) a.classList.add("wpromo-pill--mini");
      if (clash()) a.classList.add("wpromo-pill--off");
    };
    check();
    // Measure again once its stylesheet and the fonts are in.
    const sheet = document.querySelector('link[href="/wrapped-promo.css"]');
    if (sheet && !sheet.sheet) sheet.addEventListener("load", check);
    if (document.fonts) document.fonts.ready.then(check);
    window.addEventListener("resize", check, { passive: true });
    // The menu can grow after this runs (the light/dark button joins it).
    if (window.ResizeObserver) new ResizeObserver(check).observe(a.parentElement);
  }

  // ---- phones, on the map ---------------------------------------------------------
  const tools = document.querySelector(".maptools");
  if (!tools) return;

  function bubble(from) {
    if (document.querySelector(".wpromo-bubble")) return;
    const a = document.createElement("a");
    a.className = "wpromo-bubble";
    a.href = "/wrapped#play";
    a.innerHTML = `<span class="wpromo-bubble__ring"><span>${YEAR}</span></span><span class="wpromo-bubble__label">Wrapped</span>`;
    a.setAttribute("aria-label", `Play Housing Wrapped ${YEAR}`);
    tools.parentElement.append(a);
    // Below the map buttons and "N projects in view", measured from where they
    // really are, and again whenever they move or the page comes back (closing
    // Wrapped returns here from the back/forward cache, before layout settles).
    const inview = document.getElementById("inview");
    const place = () => {
      const box = a.offsetParent;
      if (!box) return;
      let bottom = tools.getBoundingClientRect().bottom;
      if (inview && inview.offsetHeight && inview.textContent.trim()) bottom = Math.max(bottom, inview.getBoundingClientRect().bottom);
      a.style.top = `${Math.round(bottom - box.getBoundingClientRect().top + 10)}px`;
    };
    place();
    requestAnimationFrame(place);
    window.addEventListener("resize", place, { passive: true });
    window.addEventListener("pageshow", () => requestAnimationFrame(place));
    if (window.ResizeObserver) { const ro = new ResizeObserver(place); ro.observe(tools); if (inview) ro.observe(inview); ro.observe(a.offsetParent || document.body); }
    // The card shrinks into the bubble: start the bubble where the card was.
    if (from && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const b = a.getBoundingClientRect();
      const dx = from.left + from.width / 2 - (b.left + b.width / 2), dy = from.top + from.height / 2 - (b.top + b.height / 2);
      a.animate([{ transform: `translate(${dx}px, ${dy}px) scale(2.4)`, opacity: 0 }, { transform: "none", opacity: 1 }],
        { duration: 520, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" });
    }
  }

  function welcome() {
    const card = document.createElement("section");
    card.className = "wpromo-card";
    card.setAttribute("role", "dialog");
    card.setAttribute("aria-labelledby", "wpromo-hed");
    card.innerHTML = `<button type="button" class="wpromo-card__x" aria-label="Close">
        <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 5l10 10M15 5 5 15"/></svg></button>
      <p class="wpromo-card__k">Housing Wrapped</p>
      <h2 class="wpromo-card__hed" id="wpromo-hed">Spokane’s <b>${YEAR}</b> in housing is here</h2>
      <p class="wpromo-card__s">The year’s homes, biggest projects and busiest neighborhoods, in a few taps.</p>
      <p class="wpromo-card__r"><a class="wpromo-card__go" href="/wrapped#play">Play the year</a>
        <button type="button" class="wpromo-card__no">Not now</button></p>`;
    document.body.append(card);
    const close = () => {
      remember();
      const r = card.getBoundingClientRect();
      card.remove();
      bubble(r);
    };
    card.querySelector(".wpromo-card__x").addEventListener("click", close);
    card.querySelector(".wpromo-card__no").addEventListener("click", close);
    card.querySelector(".wpromo-card__go").addEventListener("click", remember);
  }

  if (!phone()) return;
  if (seen()) bubble();
  else setTimeout(whenMapIsClear, 900);   // after the map has drawn, so it reads as news, not a wall

  // A reader who came for one project (a shared link) reads it first: the card
  // waits until the project is closed and the map is back.
  function whenMapIsClear() {
    const busy = () => document.body.dataset.detail === "open";
    if (!busy() && !new URLSearchParams(location.search).has("p")) return welcome();
    let opened = busy();
    const watch = new MutationObserver(() => {
      if (busy()) { opened = true; return; }
      if (!opened) return;
      watch.disconnect();
      welcome();
    });
    watch.observe(document.body, { attributes: true, attributeFilter: ["data-detail"] });
  }
})();
