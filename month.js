// This month in housing (month.py, issue 60). Three jobs:
//   - Anthony's own words, from data/page-text.json, so a save shows at once. (The
//     daily build also writes them into the page, the newsletter and the pictures.)
//   - Where he has signed in at /admin/: "Edit text" (text-editor.js) for any heading
//     or paragraph, and a note of his own.
//   - "Copy for Substack", which copies the newsletter version with its links and pictures.
(function () {
  "use strict";
  const month = document.body.dataset.month, title = document.body.dataset.auto;
  const loaded = fetch("/data/page-text.json", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : null)).then((d) => d && (d.month || {})).catch(() => null);
  if (!month) {   // the list of months: his headlines
    loaded.then((all) => Object.entries(all || {}).forEach(([m, w]) => {
      const a = document.querySelector(`.mpast a[href="/month/${m}/"]`);
      if (a && w.title) a.textContent = w.title;
    }));
    return;
  }
  const hed = document.querySelector(".spage__hed"), box = document.getElementById("note");
  if (!hed || !box) return;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const paragraphs = (t) => String(t || "").split(/\n\s*\n/).map((x) => x.trim()).filter(Boolean).map((x) => `<p>${esc(x)}</p>`).join("");
  let words = {};

  // Each block's automatic words: as built, or from #month-auto where his were built in.
  function blocks(doc) {
    let auto = {};
    try { auto = JSON.parse(doc.getElementById("month-auto").textContent); } catch { /* none replaced */ }
    return [...doc.querySelectorAll("[data-edit]")].filter((el) => el.dataset.edit !== "title")
      .map((el) => ({ el, key: el.dataset.edit, auto: auto[el.dataset.edit] ?? el.innerHTML }));
  }
  const fill = (list) => list.forEach(({ el, key, auto }) => {
    const html = (words.text || {})[key] || auto;
    if (el.innerHTML !== html) el.innerHTML = html;
  });
  const mine = blocks(document);
  function show(w) {
    words = w || {};
    hed.textContent = words.title || title;
    fill(mine);
    box.innerHTML = paragraphs(words.note);
    box.hidden = !box.innerHTML;
  }
  const ready = loaded.then((all) => { if (all) show(all[month]); });

  let signedIn = false;
  try { signedIn = localStorage.getItem("sip-editor") === "1"; } catch { /* storage blocked */ }
  if (!signedIn) return;

  const tools = document.createElement("div");
  tools.className = "medit";
  tools.innerHTML = `<div class="medit__row">
      <button type="button" class="editbtn" data-do="note" aria-expanded="false">Your note</button>
      <button type="button" class="editbtn" data-do="copy">Copy for Substack</button>
      <a href="/month/${esc(month)}/newsletter">Preview the newsletter</a></div>
    <form hidden>
      <label for="medit-note">Your note, shown above The big picture</label><textarea id="medit-note" rows="5" maxlength="3000"></textarea>
      <div class="medit__row"><button class="editbtn">Save note</button></div>
    </form>
    <p role="status" hidden></p>`;
  box.before(tools);
  const form = tools.querySelector("form"), note = tools.querySelector("textarea"), status = tools.querySelector("[role=status]");
  const say = (html) => { status.innerHTML = html; status.hidden = false; };
  const opener = tools.querySelector('[data-do="note"]');

  ready.then(() => {
    window.MonthText = { month, tools: tools.querySelector(".medit__row"), set: show,
      mine: (key) => (key === "title" ? !!words.title : !!(words.text || {})[key]) };
    const s = document.createElement("script");
    s.src = "/text-editor.js";
    document.body.append(s);
  });

  opener.addEventListener("click", async () => {
    await ready;
    form.hidden = !form.hidden;
    opener.setAttribute("aria-expanded", String(!form.hidden));
    if (form.hidden) return;
    note.value = words.note || "";
    note.focus();
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    say("Saving…");
    try {
      const r = await fetch("/api/page-text", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ page: "month", month, key: "note", text: note.value.trim() }) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || (r.status === 401 ? "Sign in again at /admin/, then save." : `It didn’t save (HTTP ${r.status}).`));
      show(d.words);
      form.hidden = true;
      opener.setAttribute("aria-expanded", "false");
      say("Saved. Readers see it in about a minute.");
    } catch (err) {
      say(esc(err.message));
    }
  });

  // The newsletter version with his words as they are now.
  async function letter() {
    await ready;
    const r = await fetch(`/month/${month}/newsletter`, { cache: "no-store" });
    if (!r.ok) throw new Error(`The newsletter version didn’t load (HTTP ${r.status}).`);
    const doc = new DOMParser().parseFromString(await r.text(), "text/html");
    const list = blocks(doc);
    fill(list);
    list.forEach(({ el }) => (el.tagName === "SPAN" ? el.replaceWith(...el.childNodes) : el.removeAttribute("data-edit")));
    doc.body.querySelectorAll('a[href^="/"]').forEach((a) => a.setAttribute("href", location.origin + a.getAttribute("href")));
    const spot = doc.getElementById("note");
    if (spot) spot.outerHTML = paragraphs(words.note);
    return { html: doc.body.innerHTML, text: doc.body.innerText || doc.body.textContent };
  }
  tools.querySelector('[data-do="copy"]').addEventListener("click", async () => {
    try {
      // The promises go inside the clipboard item, so Safari still counts this as the click's doing.
      const got = letter();
      const part = (type, key) => got.then((x) => new Blob([x[key]], { type }));
      await navigator.clipboard.write([new ClipboardItem({ "text/html": part("text/html", "html"), "text/plain": part("text/plain", "text") })]);
      say(`Copied. In Substack, start a new post, use <b>${esc(hed.textContent)}</b> as the title, and paste into the body.`);
    } catch (err) {
      say(`That didn’t copy. Open the preview, select everything, and copy it by hand. (${esc(err.message)})`);
    }
  });
})();
