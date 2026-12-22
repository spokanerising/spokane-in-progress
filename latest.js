// Spokane in Progress — the Latest page (latest.html, issue 242).
// Reads data/latest.json, which latest.py writes on every refresh, and draws
// it as a feed: one post per news story or city action, newest first.
// Signed in, each post gets Hide (saved as latestHidden on its project).

(() => {
  const feed = document.getElementById("feed");
  const more = document.getElementById("feed-more");
  const PAGE = 25;
  const AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const STAGES = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete"];
  // Stage words and the stalled kinds come from brand/brand.json (stages.js).
  const TRACK = STAGES.map((s) => Stages.short(s));
  const WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
  const PROGRAM = { mfte: "MFTE", p2p: "Parking 2 People", conversion: "Commercial Conversion" };
  // Outlets' initials for their badges (no outlet logos).
  const INITIALS = { "The Spokesman-Review": "S-R", "Spokane Journal of Business": "JB", "The Inlander": "IN",
    RANGE: "RA", "Spokane Public Radio": "SPR", KREM: "KREM", KXLY: "KXLY", KHQ: "KHQ", "City of Spokane": "CITY" };
  const ICON = {
    predev: '<path d="M4 5h11v8H9l-4 3v-3H4zM15 9h5v8h-1v3l-4-3h-4v-2"/>',
    filed: '<path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"/>',
    issued: '<path d="M6 3h8l4 4v14H6zM14 3v4h4M9 14l2.2 2.2L15.5 12"/>',
    demolition: '<path d="M4 20h16M6 20v-6h6v6M15 4l5 5M14 10l-3-3 4-4 3 3zM16 8l-4 4"/>',
    finished: '<path d="M4 11l8-6 8 6v9H4zM9 15l2 2 4-4"/>',
    stalled: '<circle cx="12" cy="12" r="9"/><path d="M10 9v6M14 9v6"/>',
    homes: '<path d="M7 20V5M3 9l4-4 4 4M17 4v15M13 15l4 4 4-4"/>',
    plat: '<path d="M4 4h16v16H4zM4 12h16M12 4v16"/>',
    meters: '<path d="M12 3s6 6.6 6 11a6 6 0 0 1-12 0c0-4.4 6-11 6-11z"/>',
    rental: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3M18 5l2 2"/>',
    document: '<path d="M4 21h16M5 21V10l7-5 7 5v11M9 21v-6h6v6"/>',
    council: '<path d="M14 3l7 7M11 6l7 7M12.5 4.5l-5 5 7 7 5-5M10 12l-7 7M4 21h9"/>',
    context: '<path d="M4 20V10M10 20V4M16 20v-7M21 20H3"/>',
    share: '<path d="M12 4v11M8 8l4-4 4 4M5 13v6h14v-6"/>',
    map: '<path d="M12 21s-6-6.2-6-11a6 6 0 0 1 12 0c0 4.8-6 11-6 11z"/><circle cx="12" cy="10" r="2.5"/>',
    hide: '<path d="M3 3l18 18M10.6 6.1A9.8 9.8 0 0 1 12 6c5 0 9 6 9 6a17 17 0 0 1-2.6 3.2M6.6 6.6C4.4 8.1 3 12 3 12s4 6 9 6a9 9 0 0 0 4.4-1.1"/>',
  };

  let data = null, shown = PAGE, show = "all", signedIn = false;

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const svg = (name, cls = "latest__icon") => `<svg class="${cls}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICON[name] || ""}</svg>`;
  const num = (n) => (n >= 0 && n < 10 ? WORDS[n] : n.toLocaleString("en-US"));
  const homes = (n) => `${n.toLocaleString("en-US")} home${n === 1 ? "" : "s"}`;
  function apDate(iso, year = true) {
    const [y, m, d] = iso.split("-").map(Number);
    const thisYear = new Date().getFullYear();
    return `${AP_MONTHS[m - 1]} ${d}${year && y !== thisYear ? `, ${y}` : ""}`;
  }
  const stageVar = (p) => (p.stage === "Stalled" ? Stages.stalledOf(p).css
    : `var(--stage-${Math.max(0, STAGES.indexOf(p.stage))})`);

  // ---- the opening numbers ------------------------------------------------
  function dek() {
    const t = data.tally || {};
    const parts = [];
    if (t.permitted) parts.push(`the city issued permits for <b>${t.permitted.toLocaleString("en-US")}</b> homes`);
    if (t.finished) parts.push(`crews finished <b>${t.finished.toLocaleString("en-US")}</b>`);
    if (t.filed) parts.push(`developers filed for <b>${t.filed.toLocaleString("en-US")}</b> ${parts.length ? "more" : "homes"}`);
    if (t.proposals) parts.push(`<b>${num(t.proposals)}</b> new project${t.proposals === 1 ? "" : "s"} came in for a first meeting with the city`);
    let text = "";
    if (parts.length) {
      const list = parts.length > 2 ? `${parts.slice(0, -1).join(", ")}, and ${parts.at(-1)}` : parts.join(" and ");
      text = `In the past four weeks, ${list}.`;
    }
    if (t.covered) text += ` Local news covered <b>${num(t.covered)}</b> project${t.covered === 1 ? "" : "s"} on the map.`;
    if (text) document.getElementById("latest-dek").innerHTML = text.trim();
    document.getElementById("latest-byline").textContent =
      `Updated every morning from city records and local news. Data as of ${apDate(data.built)}, ${data.built.slice(0, 4)}.`;
  }

  // ---- posts --------------------------------------------------------------
  function track(p) {
    const at = STAGES.indexOf(p.stage === "Stalled" ? p.stalledFrom : p.stage);
    const color = stageVar(p);
    return `<span class="pcard__track" aria-hidden="true">${TRACK.map((_, i) =>
      `<i${i <= at ? ` style="background:${color}"` : ""}></i>`).join("")}</span>` +
      `<span class="pcard__steps" aria-hidden="true">${TRACK.map((t) => `<span>${t}</span>`).join("")}</span>`;
  }

  function projectCard(id, extra = "") {
    const p = data.projects[id];
    if (!p) return "";
    const stage = Stages.of({ status: p.stage, stalledFrom: p.stalledFrom });
    const where = [p.neighborhood, stage].filter(Boolean).map(esc).join(" · ");
    return `<a class="pcard" href="/p/${encodeURIComponent(id)}/">
      <span class="pcard__name"><i class="pcard__dot" style="background:${stageVar(p)}"></i>${esc(p.name)}</span>
      ${p.homes ? `<span class="pcard__homes"><b>${p.homes.toLocaleString("en-US")}</b><small>${p.homes === 1 ? "home" : "homes"}</small></span>` : ""}
      <span class="pcard__where">${where}${extra}</span>
      ${track(p)}
    </a>`;
  }

  function chip(id) {
    const p = data.projects[id];
    if (!p) return "";
    return `<a class="lchip" href="/p/${encodeURIComponent(id)}/"><i class="pcard__dot" style="background:${stageVar(p)}"></i>` +
      `${esc(p.name)}${p.homes ? ` <b>${p.homes.toLocaleString("en-US")}</b>` : ""}</a>`;
  }

  function actions(x, shareUrl, title, mapId) {
    return `<div class="post__acts">
      <button type="button" class="post__act" data-share="${esc(shareUrl)}" data-title="${esc(title)}">${svg("share")}Share</button>
      ${mapId ? `<a class="post__act" href="/?p=${encodeURIComponent(mapId)}">${svg("map")}Show on map</a>` : ""}
      ${signedIn ? `<button type="button" class="post__act post__hide" data-hide="${esc(x.id)}">${svg("hide")}Hide</button>` : ""}
    </div>`;
  }

  // A story's thread (Phase 2): the city posts about its projects from the
  // months before it, oldest first, as one line each.
  function threadOf(x) {
    const rows = (x.thread || []).map((id) => data.posts.find((p) => p.id === id)).filter(Boolean);
    if (!rows.length) return "";
    const many = new Set(rows.map((r) => r.project)).size > 1;
    return `<p class="thread__lab">Earlier on ${many ? "these projects" : "this project"}</p>` + rows.map((r) => {
      const p = data.projects[r.project] || {};
      const color = r.kind === "council" ? `var(--inc-${r.program || "mfte"})` : stageVar(p.stage ? p : { stage: r.stage, stalledFrom: r.stalledFrom });
      return `<div class="tpost" data-id="${esc(r.id)}">
        <div class="post__av post__av--${r.kind === "council" ? "council" : "city"} post__av--small" style="--av:${color}">${svg(r.kind)}</div>
        <p class="tpost__body"><b>${who(r)}</b> <span>· ${apDate(r.date)}</span><br>${esc(r.text)}</p>
      </div>`;
    }).join("");
  }

  function newsPost(x) {
    const host = (() => { try { return new URL(x.link).hostname.replace(/^www\./, ""); } catch { return ""; } })();
    const ini = INITIALS[x.outlet] || x.outlet.split(/\s+/).filter((w) => !/^the$/i.test(w)).map((w) => w[0]).join("").slice(0, 3).toUpperCase();
    const photo = x.photo
      ? `<span class="lcard__photo"><img src="${esc(x.photo)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer" width="1200" height="675"></span>` : "";
    return `<article class="post post--news${x.thread ? " post--thread" : ""}" data-id="${esc(x.id)}">
      ${threadOf(x)}
      <div class="post__av post__av--news" aria-hidden="true">${esc(ini)}</div>
      <div class="post__body">
        <p class="post__who"><b>${esc(x.outlet)}</b> <span>· ${apDate(x.date)}</span></p>
        <a class="lcard" href="${esc(x.link)}" rel="noopener">
          ${photo}
          <span class="lcard__text"><span class="lcard__host">${esc(host)} ↗</span><span class="lcard__hed">${esc(x.headline)}</span>
          ${x.photo ? `<span class="lcard__credit">Photo: ${esc(x.outlet)}</span>` : ""}</span>
        </a>
        <p class="post__chips"><span>${x.roundup ? "In this roundup:" : "Mentions:"}</span>${x.projects.map(chip).join("")}</p>
        ${actions(x, x.link, x.headline, x.projects[0])}
      </div>
    </article>`;
  }

  // Who posted a city document (issue 290).
  const DOC_WHO = { he: "City Hearing Examiner", landuse: "City land-use review", drb: "Design Review Board" };
  const WHO = { council: "Spokane City Council", meters: "City water records", rental: "City rental registry" };
  const who = (x) => WHO[x.kind] || (x.kind === "document" && DOC_WHO[x.docSource]) || "City permit records";

  function cityPost(x) {
    const p = data.projects[x.project] || {};
    const council = x.kind === "council";
    const color = council ? `var(--inc-${x.program || "mfte"})` : stageVar(p.stage ? p : { stage: x.stage, stalledFrom: x.stalledFrom });
    const extra = council && PROGRAM[x.program] ? ` · <span class="pcard__inc" style="color:${color}">${esc(PROGRAM[x.program])}: approved</span>` : "";
    return `<article class="post post--city" data-id="${esc(x.id)}">
      <div class="post__av post__av--${council ? "council" : "city"}" style="--av:${color}">${svg(x.kind)}</div>
      <div class="post__body">
        <p class="post__who"><b>${who(x)}</b> <span>· ${apDate(x.date)}</span></p>
        <p class="post__text">${esc(x.text)}</p>
        ${x.kind === "document" && /^https:\/\//.test(x.url || "") ? `<p class="post__doc"><a href="${esc(x.url)}" rel="noopener">${x.docSource === "drb" ? "Recommendations" : "Decision"}${x.record ? `, ${esc(x.record)}` : ""} (PDF, City of Spokane)&nbsp;↗</a></p>` : ""}
        ${x.context ? `<p class="post__context">${svg("context")}<span>${esc(x.context)}</span></p>` : ""}
        ${projectCard(x.project, extra)}
        ${actions(x, `${location.origin}/p/${encodeURIComponent(x.project)}/`, p.name || x.name, x.project)}
      </div>
    </article>`;
  }

  function visible() {
    return data.posts.filter((x) => (show === "all" ? !x.inThread : show === "news" ? x.kind === "news" : x.kind !== "news") &&
      !(x.kind === "news" ? x.projects.some((id) => (data.projects[id]?.latestHidden || []).includes(x.id))
        : (data.projects[x.project]?.latestHidden || []).includes(x.id)));
  }

  function draw() {
    const list = visible();
    feed.innerHTML = list.length
      ? list.slice(0, shown).map((x) => (x.kind === "news" ? newsPost(x) : cityPost(x))).join("")
      : `<p class="feed__empty">${show === "news" ? "No news stories in the past year." : "Nothing here yet."}</p>`;
    more.hidden = list.length <= shown;
    feed.querySelectorAll(".lcard__photo img").forEach((img) => {
      img.addEventListener("error", () => img.closest(".lcard__photo").remove(), { once: true });
    });
  }

  // ---- the sidebar: the week, and the most-covered projects (Phase 3) ------
  function rail() {
    const w = data.week, box = document.getElementById("wrapup");
    if (w && box) {
      const bars = w.filed || [];
      const top = Math.max(1, ...bars.map((b) => b.homes));
      const month = (k) => `${MONTHS[+k.slice(5, 7) - 1]} ${k.slice(0, 4)}`;
      box.innerHTML = `<div class="rail__hed"><h2>This week</h2><small>${apDate(w.from, false)}–${apDate(w.to, false)}</small></div>
        <p class="wrapup__who"><img src="/brand/logo-primary.svg" alt="" width="28" height="28"><b>Spokane in Progress</b><span>· Weekly wrap-up</span></p>
        <div class="wrapup__tiles"><div><b>${w.permitted.toLocaleString("en-US")}</b><span>homes permitted</span></div>
          <div><b>${w.finished.toLocaleString("en-US")}</b><span>homes finished</span></div>
          <div><b>${w.proposals.toLocaleString("en-US")}</b><span>new ${w.proposals === 1 ? "proposal" : "proposals"}</span></div></div>
        ${bars.length > 1 ? `<p><b>Homes filed by month.</b> ${esc(month(bars.at(-1).month))} so far is outlined.</p>
        <div class="wrapup__chart" role="img" aria-label="${esc(bars.map((b) => `${month(b.month)}: ${b.homes}`).join("; "))}">
          ${bars.map((b, i) => `<i class="${i === bars.length - 1 ? "is-partial" : i === bars.length - 2 ? "is-last" : ""}" style="height:${Math.max(1.5, (100 * b.homes) / top)}%"></i>`).join("")}</div>
        <p class="wrapup__ends" aria-hidden="true"><span>${esc(month(bars[0].month))}</span><span>${esc(month(bars.at(-1).month))}</span></p>` : ""}
        ${w.sentence ? `<p>${esc(w.sentence)}</p>` : ""}`;
      box.hidden = false;
    }
    const rows = (data.mostCovered || []).filter((r) => data.projects[r.project]);
    const list = document.getElementById("covered");
    if (rows.length && list) {
      const most = rows[0].stories;
      list.innerHTML = `<div class="rail__hed"><h2>Most covered</h2><small>Past two years</small></div><ol>${rows.map((r) =>
        `<li><span><a href="/p/${encodeURIComponent(r.project)}/">${esc(data.projects[r.project].name)}</a>` +
        `<span class="covered__bar" style="width:${(100 * r.stories) / most}%"></span></span><b>${r.stories}</b></li>`).join("")}</ol>
        <p>Local news stories matched to each project.</p>`;
      list.hidden = false;
    }
  }

  // ---- the editor's Hide --------------------------------------------------
  async function hide(button) {
    const id = button.dataset.hide;
    const x = data.posts.find((p) => p.id === id);
    if (!x) return;
    if (button.dataset.confirm !== "yes") {
      button.dataset.confirm = "yes";
      button.lastChild.textContent = "Hide for good?";
      setTimeout(() => { if (button.isConnected) { delete button.dataset.confirm; button.lastChild.textContent = "Hide"; } }, 5000);
      return;
    }
    const project = x.kind === "news" ? x.projects[0] : x.project;
    const p = data.projects[project];
    const list = [...new Set([...(p.latestHidden || []), id])];
    button.disabled = true;
    try {
      const res = await fetch("/api/edit", {
        method: "POST", credentials: "same-origin", headers: { "content-type": "application/json" },
        body: JSON.stringify({ project, name: p.name, set: { latestHidden: list }, note: "Hidden on Latest" }),
      });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || `HTTP ${res.status}`);
      p.latestHidden = list;
      draw();
      window.Share?.toast("Hidden. It’s gone for everyone after the next build, in a minute or two.", 6000);
    } catch (err) {
      button.disabled = false;
      window.Share?.toast(`Couldn’t hide it: ${err.message}`, 8000);
    }
  }

  feed.addEventListener("click", (e) => {
    const share = e.target.closest("[data-share]");
    if (share) {
      window.Share?.share(share, { url: share.dataset.share, title: share.dataset.title, text: share.dataset.title });
      return;
    }
    const h = e.target.closest("[data-hide]");
    if (h) hide(h);
  });
  more.addEventListener("click", () => { shown += PAGE; draw(); });
  document.querySelectorAll('input[name="show"]').forEach((input) => input.addEventListener("change", () => {
    show = input.value;
    shown = PAGE;
    const url = new URL(location.href);
    if (show === "all") url.searchParams.delete("show"); else url.searchParams.set("show", show);
    history.replaceState(null, "", url);
    draw();
  }));

  async function start() {
    const asked = new URLSearchParams(location.search).get("show");
    if (["news", "city"].includes(asked)) {
      show = asked;
      document.querySelector(`input[name="show"][value="${asked}"]`).checked = true;
    }
    try {
      const res = await fetch("/data/latest.json", { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      data = await res.json();
    } catch {
      feed.innerHTML = '<p class="feed__empty">The latest updates didn’t load. Try reloading the page.</p>';
      return;
    }
    data.projects ||= {};
    dek();
    rail();
    draw();
    // Hide is for the editor: only a browser that signed in at /admin/ asks.
    let editor = false;
    try { editor = localStorage.getItem("sip-editor") === "1"; } catch { /* storage blocked */ }
    if (!editor) return;
    try {
      const me = await fetch("/api/me", { credentials: "same-origin", cache: "no-store" });
      signedIn = me.ok && !!(await me.json()).email;
    } catch { signedIn = false; }
    if (signedIn) draw();
  }

  // This month in housing (month.py, issue 60): the newest month's card. In the
  // side column on wide screens; above the feed, shorter, on phones.
  async function monthCard() {
    const box = document.getElementById("monthcard"), side = document.querySelector(".latest__rail");
    if (!box || !side) return;
    let m;
    try {
      const res = await fetch("/data/month.json", { cache: "no-store" });
      if (!res.ok) return;
      m = await res.json();
    } catch { return; }
    if (!m || !m.title || !/^\/month\/\d{4}-\d{2}\/$/.test(m.url || "")) return;
    try {   // his own headline, if he changed it since this morning
      const own = ((await (await fetch("/data/page-text.json", { cache: "no-store" })).json()).month || {})[m.month];
      if (own && own.title) m.title = own.title;
    } catch { /* the one the build wrote */ }
    box.innerHTML = `<div class="rail__hed"><h2>This month in housing</h2><small>${esc(m.label.split(" ")[0])}</small></div>
      <p class="monthcard__hed"><a href="${m.url}">${esc(m.title)}</a></p>
      <div class="wrapup__tiles">${(m.figures || []).map((f) => `<div><b>${esc(f.n)}</b><span>${esc(f.what)}</span></div>`).join("")}</div>
      <p><a href="${m.url}">Read ${esc(m.label.split(" ")[0])}</a> · <a href="/month/">All months</a></p>`;
    box.hidden = false;
    const cols = document.querySelector(".latest__cols"), wide = matchMedia("(min-width: 1000px)");
    const place = () => (wide.matches ? side.prepend(box) : cols.before(box));
    place();
    wide.addEventListener("change", place);
  }

  start();
  monthCard();
})();
