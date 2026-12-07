// Suggest an edit (issue 269): the reader's form on a project page. It starts
// from what the page shows; readers change what's wrong, add a note, a source
// and up to 3 photos, and send it to /suggest (functions/suggest.js). Nothing
// is published until Anthony does, from /admin/'s From readers tab.
//
// Photos are shrunk and re-saved as JPEG here, in the reader's browser, which
// leaves their location and camera data behind (the server strips any that's
// left). Cloudflare Turnstile checks for spam, usually without a puzzle.
//
// Off when SITE_KEY is blank (the Turnstile widget's site key; its secret is
// TURNSTILE_SECRET in Cloudflare): then the page keeps its "Send a
// correction" email link and nothing here shows.
(function () {
  "use strict";
  const SITE_KEY = "0x4AAAAAAGj-OrjM_CXWxnYJ";
  const MAX_PHOTOS = 3;
  const LONG_SIDE = 2000;
  const TURNSTILE = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

  const btn = document.querySelector("[data-suggest]");
  if (!SITE_KEY || !btn || !window.fetch || !window.FormData || typeof HTMLDialogElement !== "function") return;
  let info;
  try { info = JSON.parse(btn.dataset.suggest); } catch { return; }

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const FIELDS = [
    { key: "status", label: "Stage", kind: "stage" },
    { key: "units", label: "Homes", kind: "number", half: true },
    { key: "stories", label: "Stories", kind: "number", half: true },
    { key: "developer", label: "Developer" },
    { key: "architect", label: "Architect" },
  ];
  const stageLabel = (v) => ((info.stages || []).find((s) => s[0] === v) || [v, v])[1];

  let dialog, photos = [], widget = null, token = "", tokenWait = null;

  function field(f) {
    const now = info[f.key] || "";
    const id = `sg-${f.key}`;
    const input = f.kind === "stage"
      ? `<select id="${id}" name="${f.key}">${(info.stages || []).map(([v, l]) => `<option value="${esc(v)}"${v === now ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>`
      : `<input id="${id}" name="${f.key}" type="text"${f.kind === "number" ? ' inputmode="numeric" pattern="[0-9,]*"' : ""} value="${esc(now)}" autocomplete="off">`;
    return `<div class="sg__f${f.half ? " sg__f--half" : ""}" data-key="${f.key}"><label for="${id}">${esc(f.label)}</label>${input}`
      + `<p class="sg__was" hidden>Was ${esc(f.kind === "stage" ? stageLabel(now) : now || "blank")} · <button type="button" class="sg__undo">undo</button></p></div>`;
  }

  function build() {
    dialog = document.createElement("dialog");
    dialog.className = "sg";
    dialog.setAttribute("aria-labelledby", "sg-h");
    dialog.innerHTML = `<form class="sg__form" novalidate>
      <div class="sg__bar"><div><h2 id="sg-h">Suggest an edit</h2><p>${esc(info.name)}</p></div>
        <button type="button" class="sg__x" aria-label="Close">×</button></div>
      <div class="sg__body">
        <p class="sg__intro">Change anything that’s wrong or missing. Anthony checks every suggestion before it appears on the site.</p>
        <div class="sg__grid">${FIELDS.map(field).join("")}</div>
        <div class="sg__f"><label for="sg-note">Anything else?</label><textarea id="sg-note" name="note" rows="3" maxlength="2000"></textarea></div>
        <div class="sg__f"><label for="sg-source">How do you know?</label><input id="sg-source" name="source" type="text" maxlength="500" placeholder="A link, if you have one">
          <p class="sg__hint">A news story, the developer’s site, a sign on the fence, or “I walk past it every day” all help.</p></div>
        <h3 class="sg__h">Photos <span>up to ${MAX_PHOTOS}</span></h3>
        <div class="sg__photos"><ul class="sg__thumbs"></ul>
          <label class="sg__add"><input type="file" accept="image/*" multiple class="visually-hidden"><span>+ Add photos</span></label></div>
        <div class="sg__perm" hidden>
          <label class="sg__tick"><input type="checkbox" name="permission" value="yes"><span>I took ${MAX_PHOTOS > 1 ? "these photos" : "this photo"}, and Spokane in Progress may publish them with credit.</span></label>
          <div class="sg__f"><label for="sg-credit">Credit photos to</label><input id="sg-credit" name="credit" type="text" maxlength="80" autocomplete="name">
            <p class="sg__hint">Leave blank to be credited as “a reader.”</p></div></div>
        <h3 class="sg__h">Want to hear back?</h3>
        <div class="sg__f"><label for="sg-email">Email <span>(optional)</span></label><input id="sg-email" name="email" type="email" maxlength="200" autocomplete="email" placeholder="you@example.com">
          <p class="sg__hint">Only used to reply to you. Never shown, and deleted within 90 days.</p></div>
        <div class="sg__check"></div>
        <p class="sg__err" role="alert"></p>
        <button type="submit" class="sg__send">Send suggestion</button>
        <p class="sg__fine">Location data is removed from photos before they leave your device.</p>
      </div>
      <div class="sg__done" hidden><h3>Thanks.</h3><p>Anthony reads every suggestion and will publish it if it checks out.</p>
        <button type="button" class="sg__send sg__close">Close</button></div>
    </form>`;
    document.body.appendChild(dialog);
    const form = dialog.querySelector("form");
    dialog.querySelector(".sg__x").addEventListener("click", () => dialog.close());
    dialog.querySelector(".sg__close").addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", (ev) => { if (ev.target === dialog) dialog.close(); });
    for (const f of FIELDS) {
      const box = dialog.querySelector(`[data-key="${f.key}"]`);
      const input = box.querySelector("input, select");
      const mark = () => {
        const changed = input.value.trim() !== (info[f.key] || "");
        box.classList.toggle("is-changed", changed);
        box.querySelector(".sg__was").hidden = !changed;
      };
      input.addEventListener("input", mark);
      input.addEventListener("change", mark);
      box.querySelector(".sg__undo").addEventListener("click", () => { input.value = info[f.key] || ""; mark(); input.focus(); });
    }
    const file = dialog.querySelector('input[type="file"]');
    file.addEventListener("change", () => { addPhotos([...file.files]); file.value = ""; });
    form.addEventListener("submit", (ev) => { ev.preventDefault(); send(form); });
  }

  async function shrink(f) {
    const bitmap = await createImageBitmap(f, { imageOrientation: "from-image" });
    const scale = Math.min(1, LONG_SIDE / Math.max(bitmap.width, bitmap.height));
    const w = Math.round(bitmap.width * scale), h = Math.round(bitmap.height * scale);
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    const ctx = c.getContext("2d");
    ctx.drawImage(bitmap, 0, 0, w, h);
    bitmap.close && bitmap.close();
    const blob = await new Promise((done) => c.toBlob(done, "image/jpeg", 0.85));
    if (!blob) throw new Error("shrink");
    return blob;
  }

  async function addPhotos(files) {
    const err = dialog.querySelector(".sg__err");
    err.textContent = "";
    for (const f of files) {
      if (photos.length >= MAX_PHOTOS) { err.textContent = `Up to ${MAX_PHOTOS} photos at a time.`; break; }
      try {
        const blob = await shrink(f);
        photos.push({ blob, url: URL.createObjectURL(blob) });
      } catch {
        err.textContent = "One photo couldn’t be read. Try a JPEG or a screenshot of it.";
      }
    }
    drawPhotos();
  }

  function drawPhotos() {
    const list = dialog.querySelector(".sg__thumbs");
    list.innerHTML = photos.map((p, i) => `<li><img src="${p.url}" alt="Photo ${i + 1}"><button type="button" aria-label="Remove photo ${i + 1}" data-i="${i}">×</button></li>`).join("");
    list.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      const [gone] = photos.splice(Number(b.dataset.i), 1);
      URL.revokeObjectURL(gone.url);
      drawPhotos();
    }));
    dialog.querySelector(".sg__add").hidden = photos.length >= MAX_PHOTOS;
    dialog.querySelector(".sg__add span").textContent = photos.length ? "+ Add another" : "+ Add photos";
    dialog.querySelector(".sg__perm").hidden = !photos.length;
  }

  function loadCheck() {
    if (widget !== null) return;
    widget = "loading";
    const go = () => {
      widget = window.turnstile.render(dialog.querySelector(".sg__check"), {
        sitekey: SITE_KEY, appearance: "interaction-only", action: "suggest",
        callback: (t) => { token = t; if (tokenWait) tokenWait(t); },
        "expired-callback": () => { token = ""; },
        "error-callback": () => { token = ""; },
      });
    };
    if (window.turnstile) return go();
    const s = document.createElement("script");
    s.src = TURNSTILE;
    s.async = true;
    s.onload = go;
    s.onerror = () => { widget = null; };
    document.head.appendChild(s);
  }

  const waitForToken = () => token ? Promise.resolve(token)
    : new Promise((done) => { tokenWait = done; setTimeout(() => done(token), 15000); });

  async function send(form) {
    const err = dialog.querySelector(".sg__err"), go = dialog.querySelector(".sg__body .sg__send");
    err.textContent = "";
    const changes = {};
    for (const f of FIELDS) {
      const v = form.elements[f.key].value.trim();
      if (v !== (info[f.key] || "")) changes[f.key] = { from: info[f.key] || "", to: v };
    }
    for (const k of ["units", "stories"]) {
      if (changes[k] && changes[k].to && !/^[\d,]+$/.test(changes[k].to)) { err.textContent = "Homes and stories should be whole numbers."; return; }
    }
    const note = form.elements.note.value.trim();
    if (!Object.keys(changes).length && !note && !photos.length) { err.textContent = "Change a field, write a note, or add a photo first."; return; }
    if (photos.length && !form.elements.permission.checked) { err.textContent = "Tick the box to say you took the photos and they may be published."; return; }
    const email = form.elements.email.value.trim();
    if (email && !form.elements.email.checkValidity()) { err.textContent = "That email address doesn’t look right."; return; }
    go.disabled = true;
    go.textContent = "Sending…";
    try {
      const t = await waitForToken();
      if (!t) throw new Error("The spam check didn’t load. Check your connection and try again.");
      const body = new FormData();
      body.append("project", info.id);
      body.append("name", info.name);
      body.append("changes", JSON.stringify(changes));
      body.append("note", note);
      body.append("source", form.elements.source.value.trim());
      body.append("credit", photos.length ? form.elements.credit.value.trim() : "");
      body.append("email", email);
      if (photos.length) body.append("permission", "yes");
      photos.forEach((p, i) => body.append("photo", p.blob, `photo-${i + 1}.jpg`));
      body.append("cf-turnstile-response", t);
      const res = await fetch("/suggest", { method: "POST", body });
      const reply = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(reply.error || "That didn’t send. Try again in a minute.");
      dialog.querySelector(".sg__body").hidden = true;
      dialog.querySelector(".sg__done").hidden = false;
      dialog.querySelector(".sg__close").focus();
    } catch (e) {
      err.textContent = e.message;
      token = "";
      if (window.turnstile && widget && widget !== "loading") window.turnstile.reset(widget);
    } finally {
      go.disabled = false;
      go.textContent = "Send suggestion";
    }
  }

  function open(pickPhoto) {
    if (!dialog) build();
    if (!dialog.querySelector(".sg__done").hidden) {   // sent one already: start a fresh form
      dialog.remove(); dialog = null; photos = []; widget = null; token = "";
      build();
    }
    dialog.showModal();
    loadCheck();
    if (pickPhoto) dialog.querySelector('input[type="file"]').click();
  }

  btn.hidden = false;
  btn.addEventListener("click", () => open(false));
  const add = document.querySelector("[data-suggest-photo]");
  if (add) { add.hidden = false; add.addEventListener("click", () => open(true)); }
  const mail = document.querySelector(".pfoot__fix a[href^='mailto:']");
  if (mail) {
    mail.textContent = "Suggest an edit";
    mail.addEventListener("click", (ev) => { ev.preventDefault(); open(false); });
  }
  if (location.hash === "#suggest") open(false);
})();
