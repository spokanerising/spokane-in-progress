// Spokane in Progress — Housing Wrapped (/wrapped, wrapped.html).
// Reads data/wrapped.json, which wrapped.py writes on every refresh: each
// card's HTML (the same HTML the share images are drawn from), its alt text
// and its image. Plays them as a story, one full-screen slide at a time, and
// lists them below with Share and Save image. /wrapped/<neighborhood>/ is the
// same page with that neighborhood's card picked (body data-hood).

(() => {
  const $ = (id) => document.getElementById(id);
  const story = $("story"), stage = $("story-stage"), bars = $("story-bars");
  const SECONDS = 7;            // per slide; lists and charts get a little longer
  const LONG = new Set(["biggest", "busiest", "peers", "finished", "pace"]);
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  let data = null, slides = [], at = 0, paused = false, opener = null;

  // ---- the slides -----------------------------------------------------------
  // The city's cards, then a last slide that picks a neighborhood. Picking
  // one adds its card after the city's and plays it.
  function outro() {
    const year = data.year;
    const pills = [...data.hoods].sort((a, b) => a.name.localeCompare(b.name))
      .map((h) => `<li><button type="button" class="wpill" data-hood="${esc(h.key)}">${esc(h.name)}</button></li>`).join("");
    return `<article class="wcard wcard--outro theme-light" style="--wbg:var(--wrapped-navy);--wpop:var(--wrapped-pink)"><div class="wcard__in">
      <i class="wsh wsh--a" aria-hidden="true"></i><i class="wsh wsh--b" aria-hidden="true"></i>
      <p class="wcard__kicker"><span>Housing Wrapped ${year}</span><em>Your turn</em></p>
      <h2 class="wcard__hed">Now, your neighborhood</h2>
      <div class="wcard__body"><p class="wsub">Pick one to see its year.</p><ul class="wpills">${pills}</ul>
      <p class="wagain"><button type="button" class="wbtn" data-all>See every card</button> <button type="button" class="wbtn wbtn--ghost" data-again>Watch again</button></p></div>
      <footer class="wcard__foot"><span class="wcard__brand"><img src="/brand/logo-primary.svg" alt=""><span>Spokane <em>in Progress</em></span></span>
      <span class="wcard__url">projects.spokanerising.com/wrapped</span></footer></div></article>`;
  }

  function buildSlides(hoodKey) {
    slides = data.cards.map((c) => ({ ...c, kind: "city" }));
    const h = hoodKey && data.hoods.find((x) => x.key === hoodKey);
    if (h) slides.push({ ...h, kind: "hood" });
    else slides.push({ key: "outro", html: outro(), alt: "Pick a neighborhood to see its year.", kind: "outro" });
    bars.innerHTML = slides.map(() => "<span><i></i></span>").join("");
  }

  // ---- numbers that count up --------------------------------------------------
  function countUp(root) {
    if (reduce.matches) return;
    root.querySelectorAll(".wbig b[data-n]").forEach((b) => {
      const to = +b.dataset.n, pct = b.hasAttribute("data-pct"), t0 = performance.now(), dur = 1300;
      const fmt = (n) => n.toLocaleString("en-US") + (pct ? "%" : "");
      const tick = (t) => {
        const k = Math.min(1, (t - t0) / dur), eased = 1 - Math.pow(1 - k, 3);
        b.textContent = fmt(Math.round(to * eased));
        if (k < 1 && b.isConnected) requestAnimationFrame(tick);
      };
      b.textContent = fmt(0);
      setTimeout(() => requestAnimationFrame(tick), 200);
    });
  }

  // ---- the player ---------------------------------------------------------------
  function show(i) {
    at = Math.max(0, Math.min(slides.length - 1, i));
    const s = slides[at];
    stage.innerHTML = s.html;
    const card = stage.firstElementChild;
    card.setAttribute("aria-label", s.alt || "");
    card.classList.add("play");
    // The page behind the slide takes its color, so the edges match on wide screens.
    const bg = card.style.getPropertyValue("--wbg");
    story.style.setProperty("--wbg", bg);
    countUp(card);
    [...bars.children].forEach((b, j) => {
      b.className = j < at ? "done" : j === at ? "now" : "";
      b.style.setProperty("--dur", `${LONG.has(s.key) ? SECONDS + 3 : SECONDS}s`);
    });
    const now = bars.children[at];
    now.querySelector("i").onanimationend = () => { if (at < slides.length - 1) show(at + 1); };
    $("story-save").hidden = !s.image;
    $("story-act").hidden = s.kind === "outro";
    card.querySelectorAll(".wpill").forEach((b) => b.addEventListener("click", () => pickInStory(b.dataset.hood)));
    const again = card.querySelector("[data-again]");
    if (again) again.addEventListener("click", () => show(0));
    const all = card.querySelector("[data-all]");
    if (all) all.addEventListener("click", finish);
    story.classList.toggle("at-outro", s.kind === "outro");
    if (s.kind === "outro") fitPills(card);
    // The last slide waits for a choice.
    story.classList.toggle("at-end", at === slides.length - 1);
  }

  // Every neighborhood on one screen: shrink the buttons until the slide fits.
  function fitPills(card) {
    const ul = card.querySelector(".wpills"), last = card.querySelector(".wagain"), foot = card.querySelector(".wcard__foot");
    if (!ul || !last || !foot) return;
    const over = () => last.getBoundingClientRect().bottom > foot.getBoundingClientRect().top - 8;
    for (let f = 3.4; f >= 2.2 && over(); f -= 0.2) ul.style.setProperty("--pf", `${f.toFixed(1)}cqw`);
  }

  function pickInStory(key) {
    const h = data.hoods.find((x) => x.key === key);
    if (!h) return;
    slides = slides.filter((s) => s.kind === "city").concat({ ...h, kind: "hood" });
    bars.innerHTML = slides.map(() => "<span><i></i></span>").join("");
    show(slides.length - 1);
  }

  function pause(on) {
    paused = on;
    story.classList.toggle("paused", on);
    $("story-pause").setAttribute("aria-label", on ? "Play" : "Pause");
  }

  function open(start = 0, hoodKey = "") {
    opener = document.activeElement;
    buildSlides(hoodKey);
    story.hidden = false;
    document.documentElement.classList.add("story-open");
    pause(false);
    show(start);
    story.focus();                 // the dialog, not the X: no ring on open; Tab reaches the buttons
  }

  // A downward swipe (phones) leaves Wrapped for the map. On the page itself
  // only from the very top, so it never fights ordinary scrolling.
  function swipeDown(el, ok) {
    let x0 = 0, y0 = 0, on = false;
    el.addEventListener("touchstart", (e) => {
      on = e.touches.length === 1 && ok();
      if (on) { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }
    }, { passive: true });
    el.addEventListener("touchend", (e) => {
      if (!on) return;
      on = false;
      const t = e.changedTouches[0], dy = t.clientY - y0, dx = Math.abs(t.clientX - x0);
      if (dy > 90 && dy > dx * 1.5 && ok()) toMap();
    }, { passive: true });
  }
  function toMap() {
    let back = false;
    try { const r = new URL(document.referrer); back = r.origin === location.origin && (r.pathname === "/" || r.pathname === "/index.html"); } catch (e) { /* no referrer */ }
    if (back && history.length > 1) history.back();
    else location.href = "/";
  }

  // Past the last slide: the page with every card, ready to save or share.
  function finish() {
    close();
    const one = $("hood-one"), to = one && !one.hidden ? one : $("wall");
    if (to && !to.hidden) to.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }

  function close() {
    story.hidden = true;
    stage.innerHTML = "";
    document.documentElement.classList.remove("story-open");
    if (opener && opener.focus) opener.focus();
  }

  // Tap the left third to go back, anywhere else to go on; hold to pause.
  let held = null, wasPaused = false;
  function wire() {
    $("story-prev").addEventListener("click", () => show(at - 1));
    $("story-next").addEventListener("click", () => (at < slides.length - 1 ? show(at + 1) : finish()));
    // On the last slide (no tap zones, so its buttons work) a tap anywhere else ends the story too.
    stage.addEventListener("click", (e) => { if (story.classList.contains("at-outro") && !e.target.closest("button, a")) finish(); });
    $("story-close").addEventListener("click", close);
    $("story-pause").addEventListener("click", () => pause(!paused));
    ["story-prev", "story-next"].forEach((id) => {
      const el = $(id);
      el.addEventListener("pointerdown", () => { wasPaused = paused; held = setTimeout(() => { held = "held"; pause(true); }, 250); });
      el.addEventListener("pointerup", (e) => {
        if (held === "held") { e.preventDefault(); pause(wasPaused); el.dataset.skip = "1"; }
        else clearTimeout(held);
        held = null;
      });
      el.addEventListener("click", (e) => { if (el.dataset.skip) { delete el.dataset.skip; e.stopImmediatePropagation(); } }, true);
    });
    // Swipe down anywhere, as in Instagram or Snapchat stories: back to the map.
    swipeDown(story, () => true);
    story.addEventListener("keydown", (e) => {
      if (e.key === "Escape") close();
      else if (e.key === "ArrowRight") (at < slides.length - 1 ? show(at + 1) : finish());
      else if (e.key === "ArrowLeft") show(at - 1);
      else if (e.key === " " && e.target.tagName !== "BUTTON") { e.preventDefault(); pause(!paused); }
      else if (e.key === "Tab") {      // keep focus in the story
        const f = [...story.querySelectorAll("button:not([hidden])")].filter((b) => b.offsetParent);
        if (!f.length) return;
        const i = f.indexOf(document.activeElement);
        if (e.shiftKey && i <= 0) { e.preventDefault(); f.at(-1).focus(); }
        else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus(); }
      }
    });
    document.addEventListener("visibilitychange", () => { if (document.hidden && !story.hidden) pause(true); });
    $("story-share").addEventListener("click", (e) => shareCard(slides[at], e.currentTarget));
    $("story-save").addEventListener("click", () => saveCard(slides[at]));
  }

  // ---- share and save ---------------------------------------------------------
  const pageUrl = (c) => (c.kind === "hood" || c.rank ? `${location.origin}/wrapped/${c.key}/` : `${location.origin}/wrapped`);
  const fileName = (c) => `spokane-housing-wrapped-${data.year}-${c.key}.jpg`;
  async function imageFile(c) {
    if (!c.image) return null;
    try {
      const r = await fetch(c.image);
      if (!r.ok) return null;
      return new File([await r.blob()], fileName(c), { type: "image/jpeg" });
    } catch (err) { return null; }
  }

  async function shareCard(c, anchor) {
    const url = pageUrl(c);
    const text = `${c.alt.replace(/^Housing Wrapped \d+: /, "")} #HousingWrapped`;
    const title = `Housing Wrapped ${data.year}`;
    // Phones: the share sheet, with the picture attached, so it posts as an image.
    if (window.Share && Share.prefersNativeShare() && navigator.canShare) {
      pause(true);
      const file = await imageFile(c);
      if (file && navigator.canShare({ files: [file] })) {
        try { await navigator.share({ files: [file], title, text: `${text} ${url}` }); return; }
        catch (err) { if (err && err.name === "AbortError") return; }
      }
    }
    if (window.Share) { pause(true); Share.share(anchor, { url, title, text, copied: "this card" }); }
  }

  async function saveCard(c) {
    const file = await imageFile(c);
    if (file && window.Share) Share.downloadBlob(file, fileName(c));
    else if (window.Share) Share.toast("The image isn’t ready yet. Try again tomorrow.");
  }

  // ---- the page ---------------------------------------------------------------
  function tile(c, kind) {
    const el = document.createElement("figure");
    el.className = "wtile";
    el.innerHTML = c.html + `<figcaption class="wtile__act">
      <button type="button" class="wbtn wbtn--small" data-act="play">Play</button>
      <button type="button" class="wbtn wbtn--small wbtn--ghost" data-act="share">Share</button>
      ${c.image ? '<button type="button" class="wbtn wbtn--small wbtn--ghost" data-act="save">Save image</button>' : ""}</figcaption>`;
    el.firstElementChild.setAttribute("role", "img");
    el.firstElementChild.setAttribute("aria-label", c.alt || "");
    const item = { ...c, kind };
    el.querySelector('[data-act="play"]').addEventListener("click", () => {
      if (kind === "hood") open(data.cards.length, c.key);
      else open(Math.max(0, data.cards.findIndex((x) => x.key === c.key)));
    });
    el.querySelector('[data-act="share"]').addEventListener("click", (e) => shareCard(item, e.currentTarget));
    const save = el.querySelector('[data-act="save"]');
    if (save) save.addEventListener("click", () => saveCard(item));
    return el;
  }

  function showHood(key, push) {
    const box = $("hood-one");
    const h = data.hoods.find((x) => x.key === key);
    box.innerHTML = "";
    box.hidden = !h;
    if (!h) return;
    box.append(tile(h, "hood"));
    $("hood-pick").value = key;
    if (push) history.replaceState(null, "", `/wrapped/${key}/`);
  }

  async function init() {
    try {
      const r = await fetch("/data/wrapped.json", { cache: "no-cache" });
      data = r.ok ? await r.json() : null;
    } catch (err) { data = null; }
    if (!data || !data.cards || !data.cards.length) {
      $("whero-dek").textContent = "Housing Wrapped isn’t ready yet. Check back after the morning refresh.";
      return;
    }
    if (data.through && data.throughMonth && !data.throughMonth.endsWith("-12")) {
      $("whero-dek").textContent = `The homes, the biggest projects and the busiest neighborhoods of ${data.year}, in a few taps. City totals run through ${data.through}; the rest is up to date as of this morning.`;
    }
    const pick = $("hood-pick");
    [...data.hoods].sort((a, b) => a.name.localeCompare(b.name)).forEach((h) => pick.add(new Option(h.name, h.key)));
    pick.disabled = false;
    pick.addEventListener("change", () => showHood(pick.value, true));
    const grid = $("grid");
    data.cards.filter((c) => c.file).forEach((c) => grid.append(tile(c, "city")));
    $("wall").hidden = false;
    const play = $("play");
    play.disabled = false;
    const hood = document.body.dataset.hood;
    const h = hood && data.hoods.find((x) => x.key === hood);
    play.addEventListener("click", () => open(0, h ? h.key : ""));
    wire();
    if (h) {
      $("whero-hed").innerHTML = `${esc(h.name)}’s <b>${data.year}</b> in housing`;
      play.textContent = "Play the year";
      showHood(hood, false);
    }
    if (location.hash === "#play") open(0);
  }

  swipeDown(document, () => story.hidden && window.scrollY <= 0);
  init();
})();
