// In-place text editor for Stats, About and This month in housing. Loaded only in a browser where
// you've signed in at /admin/ (stats.js, about.js and month.js check), so the public
// never downloads it.
//
// This month in housing uses it too (month.js, window.MonthText): any heading or
// paragraph, with "Back to automatic"; saved to data/page-text.json.
//
// "Edit text" (the editor's ink button, under the byline) turns editing on:
// every headline, subhead and note is outlined. Click one, type, and Save.
//   Stats: a chart's headline, subhead and note, as plain words. Saved to
//          data/page-text.json; "Back to automatic" brings the numbers' words
//          back. stats.js applies them (window.PageText).
//   About: any heading or paragraph, with bold, italic and links. Saved into
//          about.html itself, at the block's data-edit key.
// Saves go to /api/page-text, which commits to GitHub; the live site has the
// change in about a minute, and this page shows it at once.
(function () {
  "use strict";
  const STATS = !!window.PageText;
  const PT = window.PageText;
  const MT = window.MonthText;
  const AUTO = STATS || !!MT;   // pages whose words are written from the numbers
  const PENCIL = '<svg class="icon" viewBox="0 0 20 20" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M4 16l.8-3.6L13 4.2 15.8 7l-8.2 8.2z"/><path d="M11.4 5.8l2.8 2.8"/></svg>';
  const FIELDS = { title: "headline", dek: "subhead", note: "note" };
  const main = document.querySelector("main");
  if (!main) return;
  let editing = false, active = null;

  // ---- the button and the bar ---------------------------------------------
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "editbtn textedit__btn";
  btn.innerHTML = `${PENCIL}<span>Edit text</span>`;
  const byline = main.querySelector(".byline");
  if (MT) MT.tools.prepend(btn); else (byline || main.firstElementChild).after(btn);

  const bar = document.createElement("div");
  bar.className = "textedit__bar";
  bar.setAttribute("role", "region");
  bar.setAttribute("aria-label", "Editing text");
  bar.hidden = true;
  bar.innerHTML = `<p><b>Editing text.</b> ${STATS ? "Click any chart headline, subhead or note to change it." : "Click any heading or paragraph to change it."}</p>
    <button type="button" class="textedit__done">Done</button>`;
  document.body.append(bar);

  function setEditing(on) {
    if (!on && active) close();
    editing = on;
    document.body.classList.toggle("is-textediting", on);
    bar.hidden = !on;
    btn.hidden = on;
    if (STATS) document.querySelectorAll("figure.chart").forEach(decorate);
    if (!on) (btn.focus());
  }
  btn.addEventListener("click", () => setEditing(true));
  bar.querySelector("button").addEventListener("click", () => setEditing(false));

  // ---- what can be edited ---------------------------------------------------
  const blockOf = (el) => (STATS
    ? el.closest("figure.chart > .chart__title, figure.chart > .chart__dek, figure.chart [data-text='note']")
    : el.closest("main [data-edit]"));
  const fieldOf = (el) => (el.matches(".chart__title") ? "title" : el.matches(".chart__dek") ? "dek" : "note");
  const chartOf = (el) => (el.closest("figure.chart") || { id: "" }).id.replace(/^chart-/, "");

  // Stats: an empty subhead or note to fill in, while editing. unmark() takes
  // the blanks away again (stats.js calls it before it applies new words).
  function unmark(fig) {
    fig.querySelectorAll(".textedit__empty").forEach((e) => {
      if (e.dataset.made) { (e.closest(".source") || e).remove(); return; }
      e.classList.remove("textedit__empty");
      delete e.dataset.placeholder;
      if (e.matches(".chart__dek")) e.hidden = !e.textContent.trim();
      else {
        e.parentElement.hidden = !e.textContent.trim();
        const p = e.closest(".source");
        p.hidden = !e.textContent.trim() && !p.textContent.replace(/Note:/, "").trim();
      }
    });
  }
  function decorate(fig) {
    if (!STATS || !fig.id) return;
    unmark(fig);
    if (!editing || fig.hidden) return;
    const title = fig.querySelector(":scope > .chart__title");
    if (!title) return;
    const blank = (e, words) => { e.classList.add("textedit__empty"); e.dataset.placeholder = words; };
    const dek = fig.querySelector(":scope > .chart__dek");
    if (!dek) {
      title.insertAdjacentHTML("afterend", `<p class="chart__dek" data-made="1"></p>`);
      blank(title.nextElementSibling, "Add a subhead");
    } else if (dek.hidden || !dek.textContent.trim()) { dek.hidden = false; blank(dek, "Add a subhead"); }
    const note = fig.querySelector("[data-text='note']");
    if (!note) {
      const p = document.createElement("p");
      p.className = "source";
      p.innerHTML = `<span class="chart__note">Note: <span data-text="note" data-made="1"></span></span>`;
      const tools = fig.querySelector(":scope > .chart__tools");
      if (tools) tools.before(p); else fig.append(p);
      blank(p.querySelector("[data-text='note']"), "Add a note");
    } else if (note.parentElement.hidden || !note.textContent.trim()) {
      note.parentElement.hidden = false;
      note.closest(".source").hidden = false;
      blank(note, "Add a note");
    }
  }

  document.addEventListener("click", (e) => {
    if (!editing) return;
    const el = blockOf(e.target);
    if (!el || el === active) return;
    if (e.target.closest("a")) e.preventDefault();   // a click on a link inside a block edits it
    if (active && changed()) { flash(); return; }
    if (active) close();
    open(el);
  }, true);

  // ---- one block at a time ----------------------------------------------------
  let before = "", actions = null, linkBox = null, savedRange = null;
  const PLAIN = (el) => STATS || (!!MT && el.dataset.edit === "title");   // words only, no bold or links
  const valueOf = (el) => (PLAIN(el) ? el.textContent.replace(/\s+/g, " ").trim() : tidy(el.innerHTML));
  const changed = () => active && valueOf(active) !== before;

  // The markup as the page will keep it: numbers.js's bold wrappers unwrapped.
  function tidy(html) {
    const box = document.createElement("div");
    box.innerHTML = html;
    box.querySelectorAll("b.num, .num").forEach((n) => n.replaceWith(...n.childNodes));
    return box.innerHTML.replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();
  }

  function open(el) {
    active = el;
    if (!PLAIN(el)) el.innerHTML = tidy(el.innerHTML);
    before = valueOf(el);
    el.contentEditable = "true";
    el.spellcheck = true;
    el.classList.add("textedit__on");
    el.addEventListener("keydown", onKey);
    el.addEventListener("paste", onPaste);
    actions = document.createElement("div");
    actions.className = "textedit__actions";
    const auto = AUTO ? autoNote(el) : "";
    actions.innerHTML = `${PLAIN(el) ? "" : `<span class="textedit__fmt">
        <button type="button" class="btn" data-cmd="bold" aria-label="Bold"><b>B</b></button>
        <button type="button" class="btn" data-cmd="italic" aria-label="Italic"><i>I</i></button>
        <button type="button" class="btn" data-cmd="link">Link</button></span>`}
      <p class="textedit__msg" role="status" aria-live="polite">${auto}</p>
      ${AUTO && hasMine(el) ? `<button type="button" class="linkbtn" data-auto>Back to automatic</button>` : ""}
      <button type="button" class="btn" data-cancel>Cancel</button>
      <button type="button" class="btn btn--ink" data-save>Save</button>`;
    // The bar goes under the block; a note's sits under its line.
    (el.closest(".source") || el).after(actions);
    actions.addEventListener("mousedown", (e) => { if (e.target.closest("[data-cmd]")) e.preventDefault(); });   // keep the selection
    actions.addEventListener("click", onAction);
    el.focus();
    const r = document.createRange();
    r.selectNodeContents(el);
    r.collapse(false);
    const sel = getSelection();
    sel.removeAllRanges();
    sel.addRange(r);
  }

  function hasMine(el) {
    if (MT) return MT.mine(el.dataset.edit);
    return typeof PT.mine(chartOf(el))[fieldOf(el)] === "string";
  }
  function autoNote(el) {
    if (MT) return hasMine(el) ? "You wrote this. Back to automatic brings back the site’s own words." : "Yours stays as you write it, even if the numbers behind it change.";
    const id = chartOf(el), field = fieldOf(el);
    const words = FIELDS[field];
    if (hasMine(el)) return `You wrote this ${words}. Back to automatic brings back the one written from the numbers.`;
    const auto = PT.auto(id)[field];
    if (!auto) return `This chart has no ${words} of its own. Yours will show on every view of it.`;
    return `This ${words} is written from the numbers each morning. Yours stays as you write it, on every view of this chart.`;
  }

  function close(restore = true) {
    const el = active;
    if (!el) return;
    el.removeAttribute("contenteditable");
    el.classList.remove("textedit__on");
    el.removeEventListener("keydown", onKey);
    el.removeEventListener("paste", onPaste);
    if (restore && changed()) {
      if (PLAIN(el)) el.textContent = before; else el.innerHTML = before;
    }
    if (actions) actions.remove();
    actions = null; linkBox = null; active = null;
  }

  function flash() {
    const m = actions && actions.querySelector(".textedit__msg");
    if (m) { m.textContent = "Save or cancel this change first."; m.classList.add("is-bad"); }
    active.focus();
  }
  const say = (msg, bad) => { const m = actions.querySelector(".textedit__msg"); m.textContent = msg; m.classList.toggle("is-bad", !!bad); };
  const busy = (on) => actions.querySelectorAll("button, input").forEach((b) => { b.disabled = on; });

  function onKey(e) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); save(); return; }
    if (e.key === "Enter") e.preventDefault();   // one paragraph is one paragraph
    if (e.key === "Escape") { e.preventDefault(); close(); }
  }
  function onPaste(e) {
    e.preventDefault();
    const text = (e.clipboardData || window.clipboardData).getData("text/plain").replace(/\s+/g, " ");
    document.execCommand("insertText", false, text);
  }

  function onAction(e) {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.hasAttribute("data-cancel")) { close(); return; }
    if (b.hasAttribute("data-save")) { save(); return; }
    if (b.hasAttribute("data-auto")) { save(null); return; }
    if (b.dataset.cmd === "bold" || b.dataset.cmd === "italic") { document.execCommand(b.dataset.cmd); active.focus(); return; }
    if (b.dataset.cmd === "link") { askLink(); return; }
    if (b.hasAttribute("data-link-ok")) { setLink(); return; }
    if (b.hasAttribute("data-link-cancel")) { linkBox.remove(); linkBox = null; return; }
  }

  // Link: select words, press Link, paste the address. An empty address takes the link off.
  function askLink() {
    const sel = getSelection();
    if (!sel.rangeCount || !active.contains(sel.anchorNode)) { say("Select the words to link first.", true); return; }
    savedRange = sel.getRangeAt(0).cloneRange();
    const node = sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement;
    const a = node.closest("a");
    if (savedRange.collapsed && !a) { say("Select the words to link first.", true); return; }
    if (linkBox) linkBox.remove();
    linkBox = document.createElement("span");
    linkBox.className = "textedit__link";
    linkBox.innerHTML = `<label class="visually-hidden" for="textedit-url">Link address</label>
      <input id="textedit-url" type="url" placeholder="https://…" value="${a ? a.getAttribute("href").replace(/"/g, "&quot;") : ""}">
      <button type="button" class="btn" data-link-ok>${a ? "Change link" : "Add link"}</button>
      <button type="button" class="linkbtn" data-link-cancel>Cancel</button>`;
    actions.querySelector(".textedit__fmt").after(linkBox);
    const input = linkBox.querySelector("input");
    input.addEventListener("keydown", (k) => { if (k.key === "Enter") { k.preventDefault(); setLink(); } });
    input.focus();
  }
  function setLink() {
    const url = linkBox.querySelector("input").value.trim();
    if (url && !/^(https?:\/\/|mailto:|\/|#)/i.test(url)) { say("Start the address with https://, mailto: or /.", true); return; }
    active.focus();
    const sel = getSelection();
    sel.removeAllRanges();
    sel.addRange(savedRange);
    if (savedRange.collapsed) {   // the cursor sits in a link: act on the whole link
      const node = savedRange.startContainer.nodeType === 1 ? savedRange.startContainer : savedRange.startContainer.parentElement;
      const a = node.closest("a");
      if (a) { const r = document.createRange(); r.selectNodeContents(a); sel.removeAllRanges(); sel.addRange(r); }
    }
    document.execCommand("unlink");
    if (url) document.execCommand("createLink", false, url);
    linkBox.remove();
    linkBox = null;
    say("");
  }

  // ---- saving ---------------------------------------------------------------
  async function send(body) {
    let res, reply = null;
    try {
      res = await fetch("/api/page-text", { method: "POST", credentials: "same-origin", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      reply = await res.json().catch(() => null);
    } catch { throw new Error("Couldn't reach the server. Check the connection and try again."); }
    if (res.status === 401 || res.status === 403 || (!reply && res.status < 500)) {
      throw new Error("Your sign-in has run out. Open /admin/ in a new tab, sign in, and try again.");
    }
    if (!res.ok || !reply || !reply.ok) throw new Error((reply && reply.error) || `That didn't save (HTTP ${res.status}).`);
    return reply;
  }

  async function save(back) {
    const el = active;
    if (!el) return;
    const goBack = back === null;
    if (!goBack && !changed()) { close(); return; }
    const value = valueOf(el);
    if (STATS && fieldOf(el) === "title" && !value && !goBack) { say("A chart needs a headline. Back to automatic brings back the one from the numbers.", true); return; }
    if (!STATS && !value.replace(/<[^>]*>/g, "").trim()) { say("Write something, or cancel to keep what was there.", true); return; }
    busy(true);
    say("Saving…");
    try {
      if (STATS) {
        const id = chartOf(el), field = fieldOf(el);
        const reply = await send({ page: "stats", chart: id, field, text: goBack ? null : value });
        close(false);
        PT.set(reply.stats);
        PT.apply(id);
        done(document.getElementById(`chart-${id}`), goBack ? "Back to automatic. The live site follows in about a minute." : "Saved. The live site has it in about a minute.");
      } else if (MT) {
        const reply = await send({ page: "month", month: MT.month, key: el.dataset.edit, text: goBack ? null : value });
        close(false);
        MT.set(reply.words);
        done(el, goBack ? "Back to automatic. Readers see it in about a minute." : "Saved. Readers see it in about a minute.");
      } else {
        const reply = await send({ page: "about", key: el.dataset.edit, html: value });
        before = reply.html;
        el.innerHTML = reply.html;
        close(false);
        done(el, "Saved. The live site has it in about a minute.");
      }
    } catch (error) {
      busy(false);
      say(error.message, true);
    }
  }

  // A short "Saved" line under what changed, gone after a few seconds.
  function done(where, msg) {
    if (!where) return;
    const p = document.createElement("p");
    p.className = "textedit__saved";
    p.setAttribute("role", "status");
    p.textContent = msg;
    (STATS ? where.querySelector(":scope > .chart__title") || where : where).after(p);
    setTimeout(() => p.remove(), 5000);
  }

  window.TextEditor = { decorate, unmark };
})();
