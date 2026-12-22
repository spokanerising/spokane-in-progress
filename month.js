// A month's page (month.py, issue 60). Two jobs:
//   - Anthony's own headline and note, from data/page-text.json, so a save shows
//     at once. (The daily build also writes them into the page.)
//   - Where he has signed in at /admin/: a box to change them, and "Copy for
//     Substack", which copies the newsletter version with its links and pictures.
(function () {
  "use strict";
  const month = document.body.dataset.month, auto = document.body.dataset.auto;
  const hed = document.querySelector(".spage__hed"), box = document.getElementById("note");
  if (!month || !hed || !box) return;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const paragraphs = (t) => String(t || "").split(/\n\s*\n/).map((x) => x.trim()).filter(Boolean).map((x) => `<p>${esc(x)}</p>`).join("");
  let words = {};

  function show(mine) {
    words = mine || {};
    hed.textContent = words.title || auto;
    box.innerHTML = paragraphs(words.note);
    box.hidden = !box.innerHTML;
  }
  const ready = fetch("/data/page-text.json", { cache: "no-store" })
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => { if (d) show((d.month || {})[month]); })
    .catch(() => { /* the page keeps the words it came with */ });

  let signedIn = false;
  try { signedIn = localStorage.getItem("sip-editor") === "1"; } catch { /* storage blocked */ }
  if (!signedIn) return;

  const tools = document.createElement("div");
  tools.className = "medit";
  tools.innerHTML = `<div class="medit__row">
      <button type="button" class="editbtn" data-do="edit" aria-expanded="false">Edit headline and note</button>
      <button type="button" class="editbtn" data-do="copy">Copy for Substack</button>
      <a href="/month/${esc(month)}/newsletter">Preview the newsletter</a></div>
    <form hidden>
      <label for="medit-title">Headline</label><input id="medit-title" maxlength="160">
      <label for="medit-note">Your note</label><textarea id="medit-note" rows="5" maxlength="3000"></textarea>
      <div class="medit__row"><button class="editbtn">Save</button><button type="button" class="editbtn" data-do="auto">Use the automatic headline</button></div>
    </form>
    <p role="status" hidden></p>`;
  box.before(tools);
  const form = tools.querySelector("form"), title = tools.querySelector("input"), note = tools.querySelector("textarea"), status = tools.querySelector("[role=status]");
  const say = (html) => { status.innerHTML = html; status.hidden = false; };
  const opener = tools.querySelector('[data-do="edit"]');

  opener.addEventListener("click", async () => {
    await ready;
    form.hidden = !form.hidden;
    opener.setAttribute("aria-expanded", String(!form.hidden));
    if (form.hidden) return;
    title.value = words.title || auto;
    note.value = words.note || "";
    title.focus();
  });
  tools.querySelector('[data-do="auto"]').addEventListener("click", () => { title.value = auto; });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    say("Saving…");
    const own = title.value.trim();
    try {
      const r = await fetch("/api/page-text", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ page: "month", month, title: own === auto ? "" : own, note: note.value.trim() }) });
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

  // The newsletter version with the headline and note as they are now.
  async function letter() {
    await ready;
    const r = await fetch(`/month/${month}/newsletter`, { cache: "no-store" });
    if (!r.ok) throw new Error(`The newsletter version didn’t load (HTTP ${r.status}).`);
    const doc = new DOMParser().parseFromString(await r.text(), "text/html");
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
