// Light and dark (issue #97). Loaded on every page.
//
// The site follows the device's light or dark setting (Auto), unless the
// reader picks Light or Dark, which is saved in this browser ("theme" in
// localStorage). The colors themselves are CSS: brand.css has a dark set,
// used under prefers-color-scheme: dark or <html data-theme="dark">. A line
// in each page's <head> (tools/make_brand.py) puts a saved choice back before
// the page paints; this file does the rest:
//   - the Appearance switch: in the site menu on wide screens, and wherever a
//     page has <div data-theme-switch></div> (the About page)
//   - a "themechange" event on document, with detail { theme, choice }, when
//     the colors change: a pick here, or the device flipping at sunset.
//     Anything that reads colors in JavaScript (the map, charts) listens.
//   - Theme.light(names): the light colors, for images drawn in the browser,
//     which stay light whatever the page is showing.
// iPhone and iPad: stop Safari zooming the page when a field (search, filters)
// gets focus. Fields are already 16px on phones, but Safari still zooms if the
// reader's text-size or page-zoom setting makes them render smaller. On iOS,
// maximum-scale=1 only turns off that auto-zoom; pinch zoom keeps working.
// Android would block pinch zoom too, so it's iOS only.
(() => {
  const ios = /iP(hone|ad|od)/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const vp = document.querySelector('meta[name="viewport"]');
  if (ios && vp && !/maximum-scale/.test(vp.content)) vp.content += ", maximum-scale=1";
})();

(() => {
  const KEY = "theme";
  const CHOICES = [["auto", "Auto"], ["light", "Light"], ["dark", "Dark"]];
  const root = document.documentElement;
  const media = window.matchMedia("(prefers-color-scheme: dark)");

  const choice = () => {
    try {
      const v = localStorage.getItem(KEY);
      return v === "light" || v === "dark" ? v : "auto";
    } catch (e) { return "auto"; }
  };
  const current = () => {
    const c = choice();
    return c === "auto" ? (media.matches ? "dark" : "light") : c;
  };

  let last = current();
  function changed() {
    const theme = current();
    syncSwitches();
    if (theme === last) return;
    last = theme;
    document.dispatchEvent(new CustomEvent("themechange", { detail: { theme, choice: choice() } }));
  }

  function set(c) {
    try {
      if (c === "auto") localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, c);
    } catch (e) { /* private browsing: works for this page only */ }
    if (c === "auto") delete root.dataset.theme;
    else root.dataset.theme = c;
    changed();
  }

  media.addEventListener("change", () => { if (choice() === "auto") changed(); });
  // Another tab changed it.
  window.addEventListener("storage", (e) => {
    if (e.key !== KEY) return;
    const c = choice();
    if (c === "auto") delete root.dataset.theme;
    else root.dataset.theme = c;
    changed();
  });

  // ---- the switch -------------------------------------------------------------
  let n = 0;
  function switchHtml() {
    const name = `theme-${++n}`;
    return `<div class="seg themeswitch" role="radiogroup" aria-label="Appearance">${CHOICES.map(([v, label]) =>
      `<label><input type="radio" name="${name}" value="${v}"><span>${label}</span></label>`).join("")}</div>`;
  }
  function wire(box) {
    box.innerHTML = switchHtml();
    box.addEventListener("change", (e) => { if (e.target.name && e.target.checked) set(e.target.value); });
  }
  function syncSwitches() {
    const c = choice();
    document.querySelectorAll(".themeswitch input").forEach((r) => { r.checked = r.value === c; });
    document.querySelectorAll(".themebtn").forEach((b) => b.setAttribute("aria-label", `Appearance: ${c === "auto" ? "Auto" : c === "dark" ? "Dark" : "Light"}`));
  }

  // On wide screens: a small button at the end of the site menu, opening the
  // switch in a pop-over. Smaller than the .iconbtn buttons, to sit in a line
  // of small-caps links, so it has its own style. (Phones use the About page; their menu is the tab bar.)
  function navButton(nav) {
    if (!HTMLElement.prototype.hasOwnProperty("popover")) return;
    const id = `themepop-${++n}`;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "themebtn";
    btn.setAttribute("popovertarget", id);
    btn.innerHTML = '<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false"><circle cx="10" cy="10" r="6.5"/><path d="M10 3.5a6.5 6.5 0 0 1 0 13z" class="icon__fill"/></svg>';
    const pop = document.createElement("div");
    pop.id = id;
    pop.className = "themepop";
    pop.setAttribute("popover", "");
    pop.innerHTML = `<p class="themepop__head">Appearance</p>${switchHtml()}<p class="themepop__note">Auto follows your device.</p>`;
    pop.addEventListener("change", (e) => { if (e.target.name && e.target.checked) set(e.target.value); });
    pop.addEventListener("toggle", (e) => {
      btn.setAttribute("aria-expanded", String(e.newState === "open"));
      if (e.newState !== "open") return;
      const r = btn.getBoundingClientRect();
      pop.style.top = `${r.bottom + 6}px`;
      pop.style.left = `${Math.max(8, Math.min(r.right - pop.offsetWidth, window.innerWidth - pop.offsetWidth - 8))}px`;
      (pop.querySelector("input:checked") || pop.querySelector("input")).focus();
    });
    btn.setAttribute("aria-expanded", "false");
    nav.append(btn, pop);
  }

  function init() {
    document.querySelectorAll("[data-theme-switch]").forEach(wire);
    document.querySelectorAll(".masthead__nav, .pagenav").forEach(navButton);
    syncSwitches();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();

  // ---- light colors for drawn images ------------------------------------------
  // light(["ink", "paper"]) -> { ink: <light ink>, paper: <light paper> }
  function light(names) {
    const probe = document.createElement("div");
    probe.className = "theme-light";
    probe.hidden = true;
    document.body.appendChild(probe);
    const css = getComputedStyle(probe);
    const out = {};
    names.forEach((name) => { out[name] = css.getPropertyValue(`--${name}`).trim(); });
    probe.remove();
    return out;
  }

  window.Theme = { choice, current, set, light };
})();

// Phones, on Stats, About and the Glossary (issue 116): the top bar stays on screen,
// and once the page's headline has scrolled up under it, the bar's title
// changes from "Spokane in Progress" to the page's name, the way an iPhone
// app's large title collapses into its top bar. --top-h (the bar's height)
// lets anything else that sticks, like the Stats key, sit just under it.
(() => {
  const bar = document.querySelector(".masthead--page");
  const hed = document.querySelector(".article__hed");
  const kicker = document.querySelector(".article .kicker");
  const home = bar && bar.querySelector(".masthead__home");
  if (!bar || !hed || !kicker || !home || !("IntersectionObserver" in window)) return;
  const name = document.createElement("span");
  name.className = "masthead__now";
  name.setAttribute("aria-hidden", "true");   // the page's own headline is the real one
  name.textContent = kicker.textContent.trim();
  home.append(name);
  const root = document.documentElement;
  let io = null;
  let was = -1;
  const watch = () => {
    const h = Math.round(bar.getBoundingClientRect().height);
    if (h === was) return;
    was = h;
    root.style.setProperty("--top-h", `${h}px`);
    document.dispatchEvent(new CustomEvent("topbarchange"));
    if (io) io.disconnect();
    io = new IntersectionObserver(([e]) => {
      root.toggleAttribute("data-condensed", !e.isIntersecting && e.boundingClientRect.top < h);
    }, { rootMargin: `-${h}px 0px 0px 0px` });
    io.observe(hed);
  };
  watch();
  if ("ResizeObserver" in window) new ResizeObserver(watch).observe(bar);
})();

// iPhone, back from another app (Dec. 2026): iOS can bring the page back with
// its fixed and sticky parts laid out for the wrong screen height, so the tab
// bar floats halfway up and the top bar is gone until the reader scrolls. A
// one-pixel scroll there and back makes iOS measure again. Only on touch
// screens, only on return, never while someone is typing.
(() => {
  if (!("ontouchend" in document) || !document.querySelector(".tabbar")) return;
  const typing = () => {
    const a = document.activeElement;
    return a && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName));
  };
  const nudge = () => {
    if (document.hidden || typing()) return;
    const x = scrollX, y = scrollY;
    scrollTo(x, y > 0 ? y - 1 : y + 1);
    scrollTo(x, y);
    // The bar, too: a fresh layer puts it back at the bottom of the screen.
    document.querySelectorAll(".tabbar, .masthead--page").forEach((el) => {
      el.style.transform = "translateZ(0)";
      requestAnimationFrame(() => { el.style.transform = ""; });
    });
  };
  // iOS settles the screen size a moment after the page shows, so try again.
  const back = () => [0, 120, 500].forEach((ms) => setTimeout(nudge, ms));
  document.addEventListener("visibilitychange", () => { if (!document.hidden) back(); });
  addEventListener("pageshow", (e) => { if (e.persisted) back(); });
  addEventListener("focus", back);
})();

// Pages with nothing drawn later let the crossfade from the last page run at
// once; the map (app.js) and Stats (stats.js) wait until they're drawn (issue 116).
if (!document.getElementById("map") && !document.getElementById("dek")) {   // #dek: Stats
  document.documentElement.classList.remove("vt-wait");
}

// Prefetch (issue 234): pages a reader is about to open load while the pointer
// rests on the link (or as a finger presses it), so the next page appears at
// once. Pages only, never the admin or API; nothing runs, it's only fetched.
(function () {
  try {
    if (!HTMLScriptElement.supports || !HTMLScriptElement.supports("speculationrules")) return;
    const s = document.createElement("script");
    s.type = "speculationrules";
    s.textContent = JSON.stringify({ prefetch: [{
      where: { and: [
        { href_matches: "/*" },
        { not: { href_matches: "/admin/*" } }, { not: { href_matches: "/api/*" } }, { not: { href_matches: "/media/*" } },
      ] },
      eagerness: "moderate",
    }] });
    document.head.append(s);
  } catch (e) { /* older browsers just load pages as before */ }
})();

// Housing Wrapped's way in (wrapped-promo.js): the header pill, and on phones
// the welcome card and story bubble. Loaded only through WRAPPED_UNTIL
// (Pacific time; keep in step with wrapped.py PROMO_END), so after that every
// page is back to normal with no code left running.
(() => {
  const WRAPPED_UNTIL = "2027-01-15";
  try {
    const today = new Date().toLocaleDateString("en-CA", { timeZone: "America/Los_Angeles" });
    if (today > WRAPPED_UNTIL || /^\/(wrapped|admin)/.test(location.pathname) || window.__SIP_NO_PROMO) return;
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = "/wrapped-promo.css";
    document.head.append(css);
    const js = document.createElement("script");
    js.src = "/wrapped-promo.js";
    js.defer = true;
    document.head.append(js);
  } catch (e) { /* no way in, no harm */ }
})();

// (pagereveal is caught in the theme-boot line in each page's head.)
// A page change that's cut short (a quick second click, Back mid-fade) ends its
// transition early; that's expected, not an error worth reporting.
["pageswap"].forEach((type) => addEventListener(type, (e) => {
  const vt = e.viewTransition;
  if (vt) [vt.ready, vt.finished, vt.updateCallbackDone].forEach((pr) => pr && pr.catch(() => {}));
}));
