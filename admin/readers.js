// From readers (issue 269): what readers sent from project pages, one card per
// suggestion, oldest first. Publish saves it as your own edit (through
// /api/inbox, which uses /api/edit's saving), Reject drops it, and both can be
// undone for the rest of the day. Nothing a reader sends is public until it's
// published.
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const cards = $("rv-cards"), doneBox = $("rv-done"), heading = $("rv-h");
  if (!cards) return;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const LABEL = { status: "Stage", units: "Homes", stories: "Stories", developer: "Developer", architect: "Architect" };
  const NUMBER = new Set(["units", "stories"]);
  const shown = (key, v) => (v === "" || v == null ? "blank" : key === "status" && window.Stages ? Stages.label(v) : v);
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

  function ago(iso) {
    const mins = Math.round((Date.now() - new Date(iso)) / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins} min ago`;
    const hours = Math.round(mins / 60);
    if (hours < 24) return plural(hours, "hour ago", "hours ago");
    const days = Math.round(hours / 24);
    return days === 1 ? "yesterday" : `${days} days ago`;
  }

  // Quick checks (issue 452): "2 readers tapped “Going up.” 1 tapped “Nothing yet.”"
  const SAID = { nothing: "Nothing yet", digging: "Digging", up: "Going up", finished: "Looks finished", construction: "Under construction", open: "Open" };
  const FLOORS = { 1: "1 story", 2: "2 stories", 3: "3 stories", 4: "4 stories", 5: "5 stories", 6: "6 or more stories" };
  const said = (tally, words) => Object.keys(words).filter((k) => tally[k]).sort((a, b) => tally[b] - tally[a])
    .map((k, i) => `${i ? tally[k] : plural(tally[k], "reader", "readers")} tapped “${words[k]}.”`).join(" ");
  const count = (tally) => Object.values(tally || {}).reduce((n, x) => n + x, 0);
  const AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const apDate = (v) => { const [y, m, d] = v.split("-").map(Number); return `${AP_MONTHS[m - 1]} ${d}, ${y}`; };

  let waiting = [], done = [], projects = new Map();

  async function api(body) {
    const res = await fetch("/api/inbox", { method: "POST", credentials: "same-origin", cache: "no-store",
      headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    const reply = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(reply.error || `HTTP ${res.status}`);
    return reply;
  }

  function changeRows(s) {
    return Object.entries(s.changes || {}).map(([k, c]) => `<div class="chg" data-key="${esc(k)}">
        <label class="chg__use"><input type="checkbox" checked aria-label="Publish the ${esc(LABEL[k] || k)} change"></label>
        <span class="chg__k">${esc(LABEL[k] || k)}</span>
        <span class="chg__v"><del>${esc(shown(k, c.from))}</del><span class="chg__arr" aria-label="to">→</span><ins>${esc(shown(k, c.to))}</ins>
          <span class="chg__edit" hidden>${k === "status" && window.Stages
            ? `<select aria-label="${esc(LABEL[k])}">${Stages.list.map((st) => `<option value="${esc(st.name)}"${st.name === c.to ? " selected" : ""}>${esc(st.label)}</option>`).join("")}</select>`
            : `<input type="text" value="${esc(c.to)}" aria-label="${esc(LABEL[k] || k)}"${NUMBER.has(k) ? ' inputmode="numeric"' : ""}>`}</span></span>
      </div>`).join("");
  }

  function photoTiles(s) {
    return `<ul class="ph">${(s.photos || []).map((p) => `<li data-n="${p.n}">
        <img src="/api/inbox?photo=${esc(s.id)}-${p.n}" alt="Photo ${p.n} from ${esc(s.credit || "a reader")}" loading="lazy">
        <label><input type="checkbox" data-leave> Leave out</label>
        <label><input type="checkbox" data-main> Make it the main photo</label></li>`).join("")}</ul>
      <p class="ph__ok">Credit: <b>${esc(s.credit || "a reader")}</b> · ✓ They took ${s.photos.length === 1 ? "it" : "them"} and allow publishing · ✓ Location data removed</p>`;
  }

  function card(s) {
    const changes = Object.keys(s.changes || {}).length, photos = (s.photos || []).length;
    const readers = Math.max(count(s.seen), count(s.floors));
    const who = s.seen ? `${plural(readers, "reader", "readers")} · last one ${esc(ago(s.last || s.at))}` : `${esc(s.credit || "A reader")} · ${esc(ago(s.at))}${s.email ? " · can reply by email" : ""}`;
    const filed = (projects.get(s.project) || {}).lastFiling;
    const quote = s.seen ? `<blockquote class="quote">${esc([said(s.seen, SAID), said(s.floors || {}, FLOORS)].filter(Boolean).join(" "))}${filed ? `<small>Last city filing ${esc(apDate(filed))}.</small>` : ""}</blockquote>`
      : s.note || s.source ? `<blockquote class="quote">${s.note ? esc(s.note) : ""}<small>${s.source
      ? `Source: ${/^https?:\/\//i.test(s.source) ? `<a href="${esc(s.source)}" target="_blank" rel="noopener">${esc(s.source.replace(/^https?:\/\//, "").slice(0, 60))}</a>` : esc(s.source)}`
      : "No source given."}</small></blockquote>` : "";
    const mail = s.email ? `<a href="mailto:${esc(s.email)}?subject=${encodeURIComponent(`Your suggestion for ${s.name || "Spokane in Progress"}`)}">Reply by email</a>` : "";
    const actions = changes || photos
      ? `<button type="button" class="btn btn--ink" data-act="publish">Publish</button><button type="button" class="btn" data-act="reject">Reject</button>
         <span class="sp"></span>${changes ? '<button type="button" class="linkbtn" data-act="tweak">Change something first</button>' : ""}${mail}`
      : `<a class="btn btn--ink" href="/?p=${encodeURIComponent(s.project)}" target="_blank" rel="noopener">Open the project to edit</a>
         <button type="button" class="btn" data-act="reject">Dismiss</button><span class="sp"></span>${mail}`;
    return `<article class="card" data-id="${esc(s.id)}">
      <div class="card__head"><h3><a href="/p/${encodeURIComponent(s.project)}/" target="_blank" rel="noopener">${esc(s.name || s.project)}</a></h3><span class="card__who">${who}</span></div>
      <div class="card__body">
        ${changes ? `<p class="card__lbl">${s.seen ? "From quick checks" : changes === 1 ? "Suggested change" : "Suggested changes"}</p>${changeRows(s)}` : ""}
        ${quote ? `${changes ? "" : '<p class="card__lbl">Note</p>'}${quote}` : ""}
        ${photos ? `<p class="card__lbl">${photos === 1 ? "Photo" : `${photos} photos`}</p>${photoTiles(s)}` : ""}
      </div>
      <div class="card__foot">${actions}</div>
      <p class="card__err" role="alert"></p>
    </article>`;
  }

  function doneRow(d) {
    const what = d.action === "published" ? `${d.summary ? `${esc(d.summary)} · ` : ""}published` : "rejected";
    return `<div class="done" data-id="${esc(d.id)}"><span><b>${esc(d.name || d.project)}</b> · ${what}</span>
      <button type="button" class="linkbtn" data-act="undo">Undo</button></div>`;
  }

  function draw() {
    const n = waiting.length;
    heading.textContent = n ? `${plural(n, "suggestion", "suggestions")} to review` : "From readers";
    cards.innerHTML = n ? waiting.map(card).join("")
      : '<p class="rv__empty">Nothing waiting. Suggestions and photos readers send from project pages show up here.</p>';
    doneBox.innerHTML = done.length ? `<p class="card__lbl rv__donehed">Done today</p>${done.map(doneRow).join("")}` : "";
    $("n-readers").textContent = n ? String(n) : "";
    $("s-readers").textContent = [n ? `${n} to review` : "Nothing to review", done.length ? `${done.length} done today` : ""].filter(Boolean).join(" · ");
  }

  async function load() {
    try {
      const [inbox, data] = await Promise.all([
        fetch("/api/inbox", { credentials: "same-origin", cache: "no-store" }).then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))),
        fetch("/projects.json", { cache: "no-store" }).then((r) => r.json()).catch(() => ({})),
      ]);
      waiting = inbox.waiting || [];
      done = inbox.done || [];
      projects = new Map(((data && data.projects) || []).map((p) => [p.id, p]));
      draw();
      if (waiting.length && !location.hash) $("tab-readers").click();
    } catch (e) {
      cards.innerHTML = `<p class="rv__empty">Couldn’t load readers’ suggestions (${esc(e.message)}).</p>`;
      $("s-readers").textContent = "Couldn’t load";
    }
  }

  // What the card says to publish: the ticked changes (as typed, if changed
  // first), the photos not left out, and at most one main photo.
  function collect(el, s) {
    const set = {}, was = {};
    el.querySelectorAll(".chg").forEach((row) => {
      if (!row.querySelector(".chg__use input").checked) return;
      const k = row.dataset.key, c = s.changes[k];
      const box = row.querySelector(".chg__edit");
      const to = box.hidden ? c.to : box.querySelector("input, select").value.trim();
      set[k] = to === "" ? null : NUMBER.has(k) ? to.replace(/,/g, "") : to;
      was[k] = NUMBER.has(k) && /^\d+$/.test(c.from) ? Number(c.from) : c.from;
    });
    const photos = [], main = [];
    el.querySelectorAll(".ph li").forEach((li) => {
      const n = Number(li.dataset.n);
      if (li.querySelector("[data-leave]").checked) return;
      photos.push(n);
      if (li.querySelector("[data-main]").checked) main.push(n);
    });
    const p = projects.get(s.project);
    return { set, was, photos, main: main[0] ?? null, base: (p && p.readerPhotos) || [] };
  }

  function sync(el, s) {
    const what = collect(el, s);
    const btn = el.querySelector('[data-act="publish"]');
    if (btn) btn.disabled = !Object.keys(what.set).length && !what.photos.length;
  }

  cards.addEventListener("change", (ev) => {
    const el = ev.target.closest(".card");
    if (!el) return;
    const s = waiting.find((x) => x.id === el.dataset.id);
    if (ev.target.matches("[data-main]") && ev.target.checked) {
      el.querySelectorAll("[data-main]").forEach((b) => { if (b !== ev.target) b.checked = false; });
      ev.target.closest("li").querySelector("[data-leave]").checked = false;
    }
    if (ev.target.matches("[data-leave]") && ev.target.checked) ev.target.closest("li").querySelector("[data-main]").checked = false;
    if (ev.target.matches("[data-leave]")) ev.target.closest("li").classList.toggle("is-out", ev.target.checked);
    if (ev.target.matches(".chg__use input")) ev.target.closest(".chg").classList.toggle("is-out", !ev.target.checked);
    sync(el, s);
  });

  cards.addEventListener("click", async (ev) => {
    const b = ev.target.closest("[data-act]");
    const el = b && b.closest(".card");
    if (!el) return;
    const s = waiting.find((x) => x.id === el.dataset.id);
    const err = el.querySelector(".card__err");
    err.textContent = "";
    if (b.dataset.act === "tweak") {
      el.querySelectorAll(".chg").forEach((row) => {
        row.querySelector(".chg__edit").hidden = false;
        row.querySelector("ins").hidden = true;
      });
      b.hidden = true;
      const first = el.querySelector(".chg__edit input, .chg__edit select");
      if (first) first.focus();
      return;
    }
    el.querySelectorAll("button").forEach((x) => { x.disabled = true; });
    try {
      if (b.dataset.act === "publish") {
        b.textContent = "Publishing…";
        const what = collect(el, s);
        const reply = await api({ action: "publish", id: s.id, ...what });
        // Small copies for phones (issue 234), made here as the editor does; best effort.
        if (window.Share && Share.makeVariants) {
          for (const ph of reply.photos || []) {
            const img = el.querySelector(`.ph li[data-n="${ph.n}"] img`);
            fetch(img.src, { credentials: "same-origin" }).then((r) => r.blob())
              .then((blob) => Share.makeVariants(blob, ph.key, s.project)).catch(() => {});
          }
        }
      } else {
        await api({ action: "reject", id: s.id });
      }
      await load();
    } catch (e) {
      err.textContent = `${e.message} Nothing was changed.`;
      el.querySelectorAll("button").forEach((x) => { x.disabled = false; });
      if (b.dataset.act === "publish") b.textContent = "Publish";
    }
  });

  doneBox.addEventListener("click", async (ev) => {
    const b = ev.target.closest('[data-act="undo"]');
    if (!b) return;
    b.disabled = true;
    b.textContent = "Undoing…";
    try {
      await api({ action: "undo", id: b.closest(".done").dataset.id });
      await load();
    } catch (e) {
      b.disabled = false;
      b.textContent = `Undo (${e.message})`;
    }
  });

  load();
})();
