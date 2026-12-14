// The editor (issue #1, phase 1). Loaded by app.js only in a browser where
// you've signed in at /admin/ (which sets localStorage "sip-editor"), so the
// public never downloads it.
//
// A pencil in the project's top bar opens a form with every field. Save sends
// only what you changed to /api/edit, which commits one file to data/edits/.
// The next build applies it (edits.py) and the site updates a few minutes
// later; until then the pencil shows a dot.
(function () {
  "use strict";
  const App = window.SIPApp;
  const PENDING_KEY = "sip-editor-pending";
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  let session = { state: "checking", email: "" };

  // Open a form as a modal, and when it closes (Save, the ×, or Escape) put
  // keyboard focus back on whatever opened it, e.g. the pencil.
  function openDialog(dialog) {
    const opener = document.activeElement;
    dialog.onclose = () => {
      if (dialog.dataset.picking) { delete dialog.dataset.picking; return; }  // closed only to pick a spot on the map
      if (opener && opener.isConnected && opener !== document.body && !document.querySelector("dialog[open]")) opener.focus();
    };
    dialog.showModal();
  }

  // ---- the fields --------------------------------------------------------
  const fieldValue = (p, label) => ((p.fields || []).find((f) => f.label === label) || {}).value;
  const digits = (v) => (v === undefined || v === null || v === "" ? "" : String(v).replace(/[^0-9.]/g, "").replace(/\.0+$/, ""));

  // key, label, input type, how to read the current value, section
  const FIELDS = [
    ["name", "Name", "text", (p) => p.name, "Basics"],
    ["address", "Address", "text", (p) => p.address, "Basics"],
    ["description", "Description", "textarea", (p) => p.description, "Basics"],
    ["status", "Stage", "stage", (p) => p.status, "Stage"],
    ["statusUpdated", "Reached this stage on", "date", (p) => p.statusUpdated, "Stage"],
    ["units", "Housing units", "int", (p) => digits(p.units), "The building"],
    ["stories", "Stories", "int", (p) => digits(p.stories), "The building"],
    ["sqft", "Floor area (sq ft)", "int", (p) => digits(fieldValue(p, "Floor area")), "The building"],
    ["parking", "Parking stalls", "int", (p) => digits(fieldValue(p, "Parking stalls")), "The building"],
    ["estCost", "Estimated cost ($)", "int", (p) => digits(fieldValue(p, "Estimated cost")), "The building"],
    ["projectType", "Type (as you'd describe it)", "text", (p) => p.projectType, "The building"],
    ["reformSet", "Enabled by zoning reform", "reform", (p) => p.reformSet || "", "The building"],
    ["developer", "Developer", "text", (p) => fieldValue(p, "Developer"), "Who's behind it"],
    ["architect", "Architect", "text", (p) => fieldValue(p, "Architect"), "Who's behind it"],
    ["permitUrl", "Permit application link", "url", (p) => fieldValue(p, "Permit application"), "Links"],
    ["sourceUrls", "Sources (one link per line)", "urls", (p) => (p.sourceUrls || []).join("\n"), "Links"],
    ["news", "Coverage of this project, up to three links (Spokane Rising columns too)", "news", (p) => JSON.stringify(p.news || []), "In the news"],
    // Automatic links (#15): read-only rows with Keep and Remove; this field saves the removed ones.
    ["newsHidden", "Found automatically from local news", "autonews", (p) => (p.newsHidden || []).join("\n"), "In the news"],
    ["incentives", "Council-approved contracts, one per program", "incentives",
      (p) => JSON.stringify(incentiveList(p.incentives || [])), "Incentives"],
    ["imageUrl", "Picture (link)", "url", (p) => p.imageUrl, "Picture and PDF"],
    ["imageCredit", "Picture credit", "text", (p) => p.imageCredit, "Picture and PDF"],
    ["imagePermission", "Picture permission", "permission", (p) => (p.imageUrl ? "granted" : ""), "Picture and PDF"],
    ["docUrl", "PDF (link)", "url", (p) => p.docUrl, "Picture and PDF"],
    ["docLabel", "PDF label", "text", (p) => p.docLabel, "Picture and PDF"],
    ["lat", "Latitude", "float", (p) => p.lat ?? "", "Location"],
    ["lng", "Longitude", "float", (p) => p.lng ?? "", "Location"],
  ];
  const PERMISSIONS = [
    ["", "Not set"], ["granted", "My photo, or the owner gave permission"],
    ["public-record", "Public record (e.g. a city filing)"], ["not-sure", "Not sure (saved, not shown)"],
  ];
  // Where the current value came from.
  const handTyped = (s) => (s === "sheet" ? "typed in by hand" : s);
  const SOURCE_NOTE = { units: (p) => handTyped(p.unitsSource), status: (p) => handTyped(p.stageSource) };

  // In the news (#88): the hidden input holds the slots as JSON; blank slots
  // drop out, so an untouched form compares equal to what was loaded.
  const NEWS_KEYS = ["url", "headline", "outlet", "date"];
  const newsList = (v) => {
    let list = [];
    try { list = JSON.parse(String(v || "[]")); } catch { list = []; }
    return (Array.isArray(list) ? list : []).filter((n) => n && String(n.url || "").trim()).map((n) => {
      const out = {};
      NEWS_KEYS.forEach((k) => { const t = String(n[k] || "").trim(); if (t) out[k] = t; });
      if (n.column === true) out.column = true;
      return out;
    });
  };
  // Incentives (issue 139): the same hidden-JSON pattern as news, three slots.
  const INC_KEYS = ["program", "term", "status", "date", "url"];
  function incentiveList(v) {
    let list = v;
    if (typeof v === "string") { try { list = JSON.parse(v || "[]"); } catch { list = []; } }
    return (Array.isArray(list) ? list : []).filter((e) => e && String(e.program || "").trim()).map((e) => {
      const out = {};
      INC_KEYS.forEach((k) => { const t = String(e[k] ?? "").trim(); if (t && !(k === "status" && t === "approved")) out[k] = t; });
      if (out.program !== "mfte") delete out.term;
      return out;
    });
  }
  const norm = (type, v) => {
    if (type === "incentives") return JSON.stringify(incentiveList(v));
    if (type === "news") return JSON.stringify(newsList(v));
    const s = String(v ?? "").trim();
    if (type === "int") return digits(s);
    if (type === "float") return s === "" ? "" : String(Number(s));
    if (type === "urls" || type === "autonews") return s.split(/\s*\n\s*/).filter(Boolean).join("\n");
    return s;
  };
  const outgoing = (type, v) => {
    if (type === "news") return JSON.parse(v);
    if (type === "incentives") return JSON.parse(v).map((e) => ({ ...e, term: e.term ? Number(e.term) : null, status: e.status || "approved" }));
    if (type === "urls" || type === "autonews") return norm(type, v).split("\n").filter(Boolean);
    if (type === "int" || type === "float") return v === "" ? null : Number(v);
    return v === "" ? null : v;
  };

  // ---- saved edits waiting for the next build ----------------------------
  function pending() {
    try { return JSON.parse(localStorage.getItem(PENDING_KEY) || "[]"); } catch { return []; }
  }
  function setPending(list) {
    try { localStorage.setItem(PENDING_KEY, JSON.stringify(list)); } catch { /* private mode */ }
  }
  const pendingFor = (id) => pending().filter((e) => e.id === id);

  let polling = 0;
  function poll() {
    clearTimeout(polling);
    if (!pending().length) return;
    polling = setTimeout(async () => {
      try {
        const res = await fetch("projects.json", { cache: "no-store" });
        const data = await res.json();
        const byId = new Map((data.projects || []).map((p) => [p.id, p]));
        const builtAt = data.builtAt || "";
        const still = [];
        const before = pending().length;
        for (const e of pending()) {
          const p = byId.get(e.id);
          const live = e.hide ? !p : e.add ? !!p : p && (p.editedAt || "") >= e.at;
          if (live || (builtAt > e.at && Date.now() - Date.parse(e.at) > 30 * 60e3)) {
            Share.toast(`Your edit to ${e.name} is live. Reload the page to see it.`, 10000);
          } else still.push(e);
        }
        setPending(still);
        if (still.length !== before) loadSide();
        App.redrawTools();
      } catch { /* try again next time */ }
      poll();
    }, 45000);
  }

  // ---- history and build notes (phase 3) ---------------------------------------
  // data/edit-history.json: project id -> every edit applied, oldest first.
  // data/build-notes.json: the last build's "things to look at", by project.
  let side = { history: {}, notes: {}, other: [], builtAt: "", candidates: [] };
  async function loadSide() {
    const get = async (url) => { try { const r = await fetch(url, { cache: "no-store" }); return r.ok ? r.json() : null; } catch { return null; } };
    const [history, notes, candidates] = await Promise.all(
      [get("data/edit-history.json"), get("data/build-notes.json"), get("data/candidates.json")]);
    side = { history: history || {}, notes: (notes && notes.projects) || {}, other: (notes && notes.other) || [],
             builtAt: (notes && notes.builtAt) || "", candidates: Array.isArray(candidates) ? candidates : [] };
  }

  const LABELS = Object.fromEntries(FIELDS.map(([k, l]) => [k, l]));
  LABELS.hidden = "Hidden from map";
  LABELS.addPermits = "Permits added";
  const day = (iso) => (iso ? new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : "");
  const shown = (v) => (v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length) ? "blank"
    : Array.isArray(v) ? v.join(", ") : v === true ? "yes" : v === false ? "no" : String(v));
  const touches = (e, key) => key in (e.set || {}) || (e.unset || []).includes(key);

  // What Undo would send for list[i]: each field it changed that nothing
  // later changed goes back to what it was before. "Before" is the last
  // earlier edit's value, or the automatic value if there wasn't one.
  function undoFor(list, i) {
    const e = list[i], set = {}, unset = [], was = {};
    const latest = (key) => !list.slice(i + 1).some((later) => touches(later, key));
    for (const key of Object.keys(e.set || {})) {
      if (!latest(key) || key === "addPermits") continue;   // added permits add up; no one-step undo
      was[key] = e.set[key];
      const prev = list.slice(0, i).reverse().find((x) => touches(x, key));
      if (prev && key in (prev.set || {})) set[key] = prev.set[key];
      else unset.push(key);
    }
    for (const key of e.unset || []) {
      if (!latest(key) || !(key in (e.was || {}))) continue;
      set[key] = e.was[key];
      was[key] = null;
    }
    return { set, unset, was, any: Object.keys(set).length + unset.length > 0 };
  }

  function historyHtml(p) {
    const list = side.history[p.id] || [];
    if (!list.length) return `<p class="edhist__none">No edits yet. Edits you save show up here after the next build.</p>`;
    return `<ol class="edhist">${list.map((e, i) => {
      const rows = [
        ...Object.entries(e.set || {}).map(([k, v]) => `<li><b>${esc(LABELS[k] || k)}</b>: ${esc(shown((e.was || {})[k]))} → ${esc(shown(v))}</li>`),
        ...(e.unset || []).map((k) => `<li><b>${esc(LABELS[k] || k)}</b>: reset to automatic</li>`),
      ].join("");
      const undo = undoFor(list, i);
      return `<li class="edhist__item">
        <div class="edhist__head"><span class="edhist__date">${esc(day(e.at))}</span>
          ${undo.any ? `<button type="button" class="linkbtn" data-undo="${i}">Undo</button>` : `<span class="edhist__later">Changed again since</span>`}</div>
        <ul>${rows}</ul>${e.note ? `<p class="edhist__note">${esc(e.note)}</p>` : ""}
      </li>`;
    }).reverse().join("")}</ol>`;
  }

  function notesHtml(p) {
    const notes = side.notes[p.id] || [];
    if (!notes.length) return "";
    return `<div class="ednotes"><p class="label">Notes from the last build${side.builtAt ? `, ${esc(day(side.builtAt))}` : ""}</p>
      <ul>${notes.map((n) => `<li>${esc(n.replace(/^[^:]*:\s*/, ""))}</li>`).join("")}</ul></div>`;
  }

  // ---- the pencil ---------------------------------------------------------
  function tools(p, box) {
    const waiting = pendingFor(p.id).length > 0;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "editbtn" + (waiting ? " is-pending" : "");
    btn.dataset.editProject = "";
    btn.setAttribute("aria-label", waiting ? "Edit this project (your last edit is on its way)" : "Edit this project");
    btn.innerHTML = `${Share.icon("pencil")}<span aria-hidden="true">Edit</span>`;
    btn.addEventListener("click", () => open(p));
    // One pencil: signed in, the readers' "Suggest an edit" pencil gives way
    // to this labeled, ink-filled Edit button (the readers' buttons under the
    // picture stay, so the form can still be tried).
    box.querySelector("[data-correction]")?.remove();
    box.append(btn);
  }

  // ---- uploads (phase 2) -----------------------------------------------------
  // Photos are shrunk here to 2,400 px on the long side (and turned the right
  // way up) before they go anywhere; PDFs go as they are. /api/upload stores
  // the file and answers with its address, which goes into the field. Nothing
  // changes on the project until Save.
  // PDFs are link-first: paste the city's or developer's copy when there is
  // one, and upload only when there isn't. PDF uploads are capped at 10 MB.
  const MB = 1024 * 1024;
  const LONG_SIDE = 2400;
  const UPLOADS = {
    imageUrl: { label: "Upload a photo…", accept: "image/jpeg,image/png,image/webp,image/heic,image/*", max: 25 * MB },
    docUrl: { label: "Or upload a PDF (10 MB max)", accept: "application/pdf,.pdf", max: 10 * MB, quiet: true },
  };
  const kb = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

  function uploadHtml(key) {
    const u = UPLOADS[key];
    return `<div class="edupload">
        <label class="${u.quiet ? "linkbtn" : "btn btn--small"}"><input type="file" class="visually-hidden" data-upload="${key}" accept="${u.accept}">${esc(u.label)}</label>
        <span class="edupload__status" aria-live="polite"></span>
      </div>`;
  }

  async function shrink(file) {
    let bitmap;
    try {
      bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
    } catch {
      throw new Error("Couldn't read that photo. Try a JPEG or PNG.");
    }
    const scale = Math.min(1, LONG_SIDE / Math.max(bitmap.width, bitmap.height));
    const w = Math.round(bitmap.width * scale), h = Math.round(bitmap.height * scale);
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#fff";           // transparent PNGs get a white background (photo handling, not a brand color: brand-exempt)
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(bitmap, 0, 0, w, h);
    bitmap.close && bitmap.close();
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.85));
    if (!blob) throw new Error("Couldn't shrink that photo.");
    // A small JPEG that needed no shrinking goes as it is.
    if (scale === 1 && file.type === "image/jpeg" && file.size <= blob.size) return { blob: file, w, h };
    return { blob, w, h };
  }

  async function upload(p, key, file, status, form, say) {
    const photo = key === "imageUrl";
    status.classList.remove("is-bad");
    try {
      if (!photo && !/\.pdf$/i.test(file.name) && file.type !== "application/pdf") throw new Error("That isn't a PDF.");
      let body = file, size = "";
      if (photo) {
        status.textContent = "Shrinking…";
        const s = await shrink(file);
        body = s.blob;
        size = `${s.w}×${s.h}, `;
      }
      const max = UPLOADS[key].max;
      if (body.size > max) {
        throw new Error(photo
          ? `That file is ${kb(body.size)}; the limit is ${kb(max)}.`
          : `That PDF is ${kb(body.size)}; the limit is ${kb(max)}. Paste a link to it instead, or compress it first.`);
      }
      status.textContent = `Uploading ${kb(body.size)}…`;
      const res = await fetch(`/api/upload?project=${encodeURIComponent(p.id)}&name=${encodeURIComponent(file.name)}`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "content-type": body.type || "application/octet-stream" },
        body,
      });
      const { problem, reply } = await readReply(res);
      if (problem === "signin") {
        session.state = "out";
        throw new Error("Your sign-in has run out. Open /admin/ in a new tab, sign in, and upload again.");
      }
      if (problem === "server") throw new Error(SERVER_TROUBLE);
      if (!res.ok) throw new Error(reply.error || `The upload failed (HTTP ${res.status}).`);
      form.elements[key].value = reply.url;
      status.textContent = `Uploaded (${size}${kb(reply.bytes || body.size)}). Press Save to add it to the project.`;
      // Smaller copies for phones and the panel (issue 234). Best effort: the
      // original stands in for any that fail.
      if (photo && reply.key && window.Share && Share.makeVariants) {
        Share.makeVariants(body, reply.key, p.id).catch(() => {});
      }
      if (photo) {
        const old = status.parentElement.querySelector(".edupload__preview");
        if (old) old.remove();
        const img = new Image();
        img.className = "edupload__preview";
        img.alt = "The uploaded photo";
        img.src = URL.createObjectURL(body);
        status.parentElement.append(img);
        if (!form.elements.imagePermission.value) {
          say("Now pick a picture permission, then Save.");
          form.elements.imagePermission.focus();
        }
      }
    } catch (error) {
      status.textContent = error.message;
      status.classList.add("is-bad");
    }
  }

  // ---- the form -------------------------------------------------------------
  let dialog = null;

  function inputHtml(key, type, value, p) {
    const id = `ed-${key}`;
    if (type === "news") {
      const list = newsList(value);
      const slot = (n, i) => `
        <div class="ednews__item" data-slot="${i}">
          <p class="ednews__n">Link ${i + 1}</p>
          <input type="url" placeholder="https://" data-n="url" aria-label="Link ${i + 1}: web address" value="${esc(n.url || "")}">
          <button type="button" class="linkbtn" data-fill>Fill in from link</button>
          <input type="text" placeholder="Headline" data-n="headline" aria-label="Link ${i + 1}: headline" value="${esc(n.headline || "")}">
          <div class="ednews__row">
            <input type="text" placeholder="Outlet" data-n="outlet" aria-label="Link ${i + 1}: outlet" value="${esc(n.outlet || "")}">
            <input type="date" data-n="date" aria-label="Link ${i + 1}: date" value="${esc(n.date || "")}">
          </div>
          <label class="ednews__col"><input type="checkbox" data-n="column"${n.column ? " checked" : ""}> A Spokane Rising column</label>
          <p class="ednews__msg" role="status"></p>
        </div>`;
      return `<input type="hidden" id="${id}" name="${key}" value="${esc(JSON.stringify(list))}">
        <div class="ednews">${[0, 1, 2].map((i) => slot(list[i] || {}, i)).join("")}</div>`;
    }
    if (type === "autonews") {
      const auto = (p.newsAuto || []).filter((n) => n && n.url);
      const row = (n) => `
        <li class="edauto__item" data-url="${esc(n.url)}">
          <a href="${esc(n.url)}" target="_blank" rel="noopener">${esc(n.headline || n.url)}</a>
          <small>${esc([n.outlet, n.date].filter(Boolean).join(" · "))}</small>
          <span class="edauto__btns">
            <button type="button" class="linkbtn" data-keep>Keep</button>
            <button type="button" class="linkbtn" data-remove>Remove</button>
          </span>
          <p class="ednews__msg" role="status"></p>
        </li>`;
      const gone = (p.newsHidden || []).length;
      return `<input type="hidden" id="${id}" name="${key}" value="${esc(value)}">
        ${auto.length ? `<ul class="edauto">${auto.map(row).join("")}</ul>` : `<p class="edfield__hint">None found yet.</p>`}
        <p class="edfield__hint">Keep copies a link into an empty slot above. Remove takes it off the page for good${gone ? ` (${gone} removed so far)` : ""}.</p>`;
    }
    if (type === "incentives") {
      const list = incentiveList(value);
      const opt = (pairs, cur) => pairs.map(([v, l]) => `<option value="${v}"${String(cur || "") === v ? " selected" : ""}>${esc(l)}</option>`).join("");
      const slot = (e, i) => `
        <div class="ednews__item edinc__item" data-slot="${i}">
          <div class="ednews__row">
            <select data-i="program" aria-label="Incentive ${i + 1}: program">${opt([["", "No incentive"], ["mfte", "MFTE"], ["p2p", "Parking 2 People"], ["conversion", "Commercial Conversion"]], e.program)}</select>
            <select data-i="term" aria-label="Incentive ${i + 1}: MFTE term">${opt([["", "MFTE term not stated"], ["8", "MFTE 8 years"], ["12", "MFTE 12 years"], ["20", "MFTE 20 years"]], e.term)}</select>
          </div>
          <div class="ednews__row">
            <select data-i="status" aria-label="Incentive ${i + 1}: status">${opt([["applied", "Applied, not approved yet"], ["", "Approved by council"], ["final", "Final (built)"]], e.status)}</select>
            <input type="date" data-i="date" aria-label="Incentive ${i + 1}: date approved" value="${esc(e.date || "")}">
          </div>
          <input type="url" placeholder="Agenda or Gazette link (https://)" data-i="url" aria-label="Incentive ${i + 1}: source link" value="${esc(e.url || "")}">
        </div>`;
      return `<input type="hidden" id="${id}" name="${key}" value="${esc(JSON.stringify(list))}">
        <div class="ednews edinc">${[0, 1, 2].map((i) => slot(list[i] || {}, i)).join("")}</div>`;
    }
    if (type === "textarea" || type === "urls") {
      return `<textarea id="${id}" name="${key}" rows="${type === "urls" ? 3 : 4}">${esc(value)}</textarea>`;
    }
    if (type === "stage") {
      const names = App.stages().map((s) => s.name);
      return `<select id="${id}" name="${key}">${names.map((n) => `<option${n === value ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>`;
    }
    if (type === "reform") {
      const auto = p && "reformEnabled" in p ? (p.reformEnabled ? "yes" : "no") : "not tested";
      return `<select id="${id}" name="${key}">${[["", `Automatic (${auto})`], ["yes", "Yes"], ["no", "No"]].map(([v, l]) => `<option value="${v}"${v === value ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    }
    if (type === "permission") {
      return `<select id="${id}" name="${key}">${PERMISSIONS.map(([v, l]) => `<option value="${v}"${v === value ? " selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    }
    const attrs = {
      int: 'inputmode="numeric" autocomplete="off"', float: 'inputmode="decimal" autocomplete="off"',
      date: 'type="date"', url: 'type="url" placeholder="https://"', text: 'type="text"',
    }[type] || 'type="text"';
    return `<input id="${id}" name="${key}" ${attrs} value="${esc(value)}">`;
  }

  function fieldsHtml(p) {
    const edited = new Set(p.edited || []);
    let section = "";
    let html = "";
    for (const [key, label, type, read, sec] of FIELDS) {
      if (sec !== section) {
        html += `${section ? "</fieldset>" : ""}<fieldset><legend class="label">${esc(sec)}</legend>`;
        section = sec;
      }
      const note = SOURCE_NOTE[key] && SOURCE_NOTE[key](p);
      html += `<div class="edfield" data-key="${key}">
        <label for="ed-${key}">${esc(label)}</label>
        ${inputHtml(key, type, read(p) ?? "", p)}
        ${UPLOADS[key] ? uploadHtml(key) : ""}
        ${note && !edited.has(key) ? `<p class="edfield__note">From: ${esc(note)}</p>` : ""}
        ${edited.has(key) ? `<p class="edfield__note">You edited this. <button type="button" class="linkbtn" data-reset="${key}">Reset to automatic</button></p>` : ""}
      </div>`;
      if (key === "docUrl") html += `<p class="edfield__hint">Link to the PDF where it already lives (the city's permit portal, a design review packet, the developer's site) when you can. Upload only when there's no stable link.</p>`;
      if (key === "imagePermission") html += `<p class="edfield__hint">This also decides whether the PDF's first page is shown as a preview.</p>`;
      if (key === "lng") html += `<p class="edfield__hint">Clear both to have the map place the project from its address. If the city can't find the address, the old pin stays and the build notes say so. Picking a spot on the map is surer.</p>`;
      if (key === "status") html += `<p class="edfield__hint">The city's permit records can still move the stage forward from what you pick, but never back and never off Stalled.</p>`;
    }
    return html + "</fieldset>";
  }

  // "city-b2404005bldc · B2404005BLDC, B2404006BLDC…", without repeating the id.
  function idLine(p) {
    const permits = (p.permitNumbers || []).filter((n) => n.toLowerCase() !== p.id.toLowerCase());
    const shown = permits.slice(0, 4).join(", ") + (permits.length > 4 ? "…" : "");
    return shown ? `${p.id} · ${shown}` : p.id;
  }

  // ---- Permits and merge (issue 201, phase 3) ---------------------------------
  // Split off: a building or pre-dev permit becomes its own project, and the build never groups it
  // with another again (functions/api/split.js). Merge with…: this project and another on the map
  // are one; the choices and what gets saved come from /merge-panel.js, shared with /admin/.
  const splittable = (x) => /(BLD[CR]|PDEV)$/i.test(x.id) || /Building New|Pre-Development|Change of Use/i.test(x.type || "");
  function mergeTabHtml(p) {
    const own = (p.permits || []).filter(splittable), rest = (p.permitNumbers || []).length - own.length;
    const many = (p.permitNumbers || []).length > 1;
    const others = (App.projects ? App.projects() : []).filter((q) => q.id !== p.id);
    return `
      <fieldset class="edmerge__set"><legend class="label">Permits</legend>
        <ul class="edpermits">${own.map((x) => `<li data-permit="${esc(x.id)}">
          <span><b>${esc(x.id)}</b> ${esc([x.type, x.status].filter(Boolean).join(" · "))}</span>
          ${many ? `<button type="button" class="btn btn--quiet" data-split="${esc(x.id)}">Split off</button>` : ""}</li>`).join("")
          || "<li>None from the city's permit map.</li>"}</ul>
        ${rest > 0 ? `<p class="edfield__note">Plus ${rest} trade, utility and other permit${rest === 1 ? "" : "s"}, which follow their building.</p>` : ""}
        <p class="edfield__note">Split off makes a permit its own project for good, even on a parcel this one shares.</p>
      </fieldset>
      <fieldset class="edmerge__set"><legend class="label">Merge with another project</legend>
        <div class="edmerge__find" data-merge-find>
          <label class="visually-hidden" for="ed-merge">Project on the map</label>
          <input type="text" id="ed-merge" list="ed-merge-list" placeholder="Search by name or address" autocomplete="off">
          <datalist id="ed-merge-list">${others.map((q) => `<option value="${esc(`${q.name} · ${q.address || q.id}`)}">`).join("")}</datalist>
          <button type="button" class="btn" data-merge-compare>Compare</button>
        </div>
        <div data-merge-panel></div>
      </fieldset>
      <p class="edmerge__msg" data-merge-msg role="status" aria-live="polite"></p>`;
  }
  async function postApi(url, body) {
    const res = await fetch(url, { method: "POST", credentials: "same-origin", headers: { "content-type": "application/json" },
                                   body: JSON.stringify(body) });
    const { problem, reply } = await readReply(res);
    if (problem === "signin") { session.state = "out"; throw new Error("Your sign-in has run out. Open the editor page in a new tab to sign in again."); }
    if (problem === "server") throw new Error(SERVER_TROUBLE);
    if (!res.ok) throw new Error(reply.error || `That didn't save (HTTP ${res.status}).`);
    session.state = "in";
    return reply;
  }
  function wireMerge(p) {
    const box = dialog.querySelector('[data-panel="merge"]'), note = box.querySelector("[data-merge-msg]");
    const tell = (text, bad = false) => { note.textContent = text; note.classList.toggle("is-bad", bad); };
    box.addEventListener("click", async (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      const li = b.closest("[data-permit]");
      if (b.dataset.split) {          // first press asks, with what goes with it
        const named = p.id === `city-${b.dataset.split.toLowerCase()}`;
        li.querySelector("[data-split]").outerHTML = `<span class="edpermits__ask">${named ? "This project's page goes with it; the rest get a new page. " : ""}Split it off?
          <button type="button" class="btn btn--ink" data-split-yes="${esc(b.dataset.split)}">Split off</button>
          <button type="button" class="btn" data-split-no>Keep</button></span>`;
        li.querySelector("[data-split-yes]").focus();
      } else if (b.dataset.splitNo !== undefined) {
        li.querySelector(".edpermits__ask").outerHTML = `<button type="button" class="btn btn--quiet" data-split="${esc(li.dataset.permit)}">Split off</button>`;
      } else if (b.dataset.splitYes) {
        b.disabled = true;
        try {
          await postApi("/api/split", { permit: b.dataset.splitYes, project: p.id, name: p.name });
          li.querySelector(".edpermits__ask").outerHTML = `<span class="edpermits__done">Split off. On its own after the next build.</span>`;
          tell("");
        } catch (error) { b.disabled = false; tell(error.message, true); }
      } else if (b.dataset.mergeCancel !== undefined) {
        box.querySelector("[data-merge-panel]").innerHTML = "";
      } else if (b.dataset.mergeYes !== undefined) {
        const m = box._merge;
        const body = window.MergePanel.body(window.MergePanel.chosenSet(box, "ed", m.rows, m.keep, m.other), m.keep, m.other, m.mode);
        b.disabled = true;
        try {
          await postApi("/api/merge", body);
          dialog.close();
          Share.toast(`Merged into ${m.keep.name}. The map updates in a few minutes.`, 6000);
        } catch (error) { b.disabled = false; tell(error.message, true); }
      }
    });
    // Inside the editor's own form, so a plain box: Compare, or Enter in the search.
    box.querySelector("#ed-merge").addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); compare(); }
    });
    box.querySelector("[data-merge-compare]").addEventListener("click", compare);
    function compare() {
      const text = box.querySelector("#ed-merge").value.trim();
      const q = (App.projects ? App.projects() : []).find((x) => x.id !== p.id && `${x.name} · ${x.address || x.id}` === text);
      if (!q) { tell("Pick a project from the list.", true); return; }
      if (!window.MergePanel) { tell("The merge panel is still loading. Try again in a moment.", true); return; }
      tell("");
      const m = window.MergePanel.arrange(p, q);
      m.rows = window.MergePanel.choices(m.other, m.keep);
      box._merge = m;
      const label = (x) => (x.id === p.id ? "This project" : "The other project");
      box.querySelector("[data-merge-panel]").innerHTML = `
        <p class="edmerge__note"><b>${esc(m.keep.name)}</b> keeps its page; ${esc(m.other.name)}${/s$/i.test(m.other.name) ? "'" : "'s"} page redirects to it.
          Every permit, link and document from both stays; homes follow the most trusted permit.</p>
        ${window.MergePanel.fieldsHtml("ed", m.rows, label(m.other), label(m.keep))}
        <div class="edmerge__bar"><button type="button" class="btn btn--ink" data-merge-yes>Merge</button>
          <button type="button" class="btn" data-merge-cancel>Cancel</button></div>`;
      box.querySelector("[data-merge-panel] input, [data-merge-yes]").focus();
    }
  }

  function formHtml(p) {
    return `
      <form method="dialog" class="editor__form" novalidate>
        <header class="editor__head">
          <div>
            <p class="label">Edit project</p>
            <h2>${esc(p.name)}</h2>
            <p class="editor__id">${esc(idLine(p))}</p>
          </div>
          <button type="button" class="iconbtn" data-close aria-label="Close without saving">${Share.icon("close")}</button>
        </header>
        <div class="edtabs" role="tablist">
          <button type="button" role="tab" aria-selected="true" data-tab="edit">Edit</button>
          <button type="button" role="tab" aria-selected="false" data-tab="history">History (${(side.history[p.id] || []).length})</button>
          <button type="button" role="tab" aria-selected="false" data-tab="merge">Permits and merge</button>
        </div>
        <div class="editor__body editor__history" data-panel="history" hidden>${historyHtml(p)}</div>
        <div class="editor__body" data-panel="merge" hidden>${mergeTabHtml(p)}</div>
        <div class="editor__body" data-panel="edit">
          ${notesHtml(p)}
          ${session.state === "out" ? `<p class="editor__alert" role="alert">You're signed out. <a href="/admin/" target="_blank" rel="noopener">Sign in again</a> in a new tab, then press Save.</p>` : ""}
          ${fieldsHtml(p)}
          <fieldset><legend class="label">Note</legend>
            <div class="edfield"><label for="ed-note">Where this came from (kept with the edit's history)</label>
            <textarea id="ed-note" name="note" rows="2"></textarea></div>
          </fieldset>
        </div>
        <footer class="editor__foot">
          <p class="editor__msg" role="status" aria-live="polite"></p>
          <div class="editor__actions">
            <button type="button" class="btn btn--quiet" data-hide>Hide from map</button>
            <span class="editor__spacer"></span>
            <button type="button" class="btn" data-close>Cancel</button>
            <button type="submit" class="btn btn--ink" data-save>Save</button>
          </div>
        </footer>
      </form>`;
  }

  // Outlets by web address, filled in when the box is empty.
  const OUTLETS = {
    "spokesman.com": "The Spokesman-Review", "inlander.com": "The Inlander", "spokanejournal.com": "Spokane Journal of Business",
    "rangemedia.co": "RANGE", "krem.com": "KREM", "kxly.com": "KXLY", "4newsnow.com": "KXLY", "khq.com": "KHQ",
    "spokanepublicradio.org": "Spokane Public Radio", "nwpb.org": "Northwest Public Broadcasting",
    "seattletimes.com": "The Seattle Times", "spokanecity.org": "City of Spokane", "my.spokanecity.org": "City of Spokane",
  };
  function outletFor(url) {
    let host = "";
    try { host = new URL(url).hostname.toLowerCase().replace(/^www\./, ""); } catch { return ""; }
    const hit = Object.keys(OUTLETS).find((d) => host === d || host.endsWith("." + d));
    return hit ? OUTLETS[hit] : "";
  }

  // Keeps the hidden JSON in step with the three slots, fills the outlet from
  // the address, and asks /api/linkinfo for the headline and date on request.
  function wireNews(box) {
    const hidden = box.closest(".edfield").querySelector('input[name="news"]');
    const slots = [...box.querySelectorAll(".ednews__item")];
    const read = () => slots.map((s) => {
      const n = {};
      s.querySelectorAll("[data-n]").forEach((el) => { n[el.dataset.n] = el.type === "checkbox" ? el.checked : el.value.trim(); });
      return n;
    });
    const sync = () => (hidden.value = JSON.stringify(read()));
    slots.forEach((s) => {
      const field = (n) => s.querySelector(`[data-n="${n}"]`);
      const msg = s.querySelector(".ednews__msg");
      s.addEventListener("input", sync);
      s.addEventListener("change", sync);
      field("url").addEventListener("change", () => {
        if (!field("outlet").value.trim()) field("outlet").value = outletFor(field("url").value.trim());
        if (/inlander\.com\/.*spokane-rising/i.test(field("url").value)) field("column").checked = true;
        sync();
      });
      s.querySelector("[data-fill]").addEventListener("click", async () => {
        const url = field("url").value.trim();
        if (!/^https?:\/\//i.test(url)) { msg.textContent = "Paste the link first."; return; }
        msg.textContent = "Reading the page…";
        try {
          const res = await fetch("/api/linkinfo", {
            method: "POST", credentials: "same-origin", headers: { "content-type": "application/json" },
            body: JSON.stringify({ url }),
          });
          const got = await res.json().catch(() => ({}));
          if (!res.ok) { msg.textContent = got.error || "Couldn't read that page. Type the details in instead."; return; }
          if (got.headline) field("headline").value = got.headline;
          if (got.date) field("date").value = got.date;
          if (!field("outlet").value.trim()) field("outlet").value = outletFor(url) || got.outlet || "";
          msg.textContent = got.date ? "Filled in. Check the headline and date." : "Filled in. The page has no date, so add it.";
          sync();
        } catch {
          msg.textContent = "Couldn't reach the server. Type the details in instead.";
        }
      });
    });
  }

  // Automatic links (#15). Remove adds the address to newsHidden (saved with
  // the form); Keep copies the link into the first empty hand slot.
  function wireAutoNews(list) {
    const hidden = list.closest(".edfield").querySelector('input[name="newsHidden"]');
    const urls = () => hidden.value.split("\n").filter(Boolean);
    list.querySelectorAll(".edauto__item").forEach((row) => {
      const url = row.dataset.url, msg = row.querySelector(".ednews__msg");
      const remove = row.querySelector("[data-remove]");
      remove.addEventListener("click", () => {
        const on = !urls().includes(url);
        hidden.value = (on ? [...urls(), url] : urls().filter((u) => u !== url)).join("\n");
        row.classList.toggle("is-removed", on);
        remove.textContent = on ? "Undo" : "Remove";
        msg.textContent = on ? "Comes off the page when you save." : "";
      });
      row.querySelector("[data-keep]").addEventListener("click", () => {
        const box = dialog.querySelector(".ednews:not(.edinc)");
        const slots = [...box.querySelectorAll(".ednews__item")];
        const field = (s, n) => s.querySelector(`[data-n="${n}"]`);
        if (slots.some((s) => field(s, "url").value.trim() === url)) { msg.textContent = "Already in your links."; return; }
        const slot = slots.find((s) => !field(s, "url").value.trim());
        if (!slot) { msg.textContent = "All three slots are full. Clear one first."; return; }
        const a = row.querySelector("a"), when = row.querySelector("small").textContent.split(" · ");
        field(slot, "url").value = url;
        field(slot, "headline").value = a.textContent === url ? "" : a.textContent;
        field(slot, "outlet").value = outletFor(url) || (when.length > 1 ? when[0] : "");
        field(slot, "date").value = when.find((x) => /^\d{4}-\d{2}-\d{2}$/.test(x)) || "";
        field(slot, "column").checked = /inlander\.com\/.*spokane-rising/i.test(url);
        slot.dispatchEvent(new Event("input", { bubbles: true }));
        msg.textContent = `Copied into link ${slots.indexOf(slot) + 1}. Press Save to keep it.`;
      });
    });
  }

  function open(p) {
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.className = "editor";
      dialog.setAttribute("aria-label", "Edit project");
      document.body.append(dialog);
    }
    dialog.innerHTML = formHtml(p);
    const form = dialog.querySelector("form");
    const resets = new Set();
    const msg = dialog.querySelector(".editor__msg");
    const say = (text, bad = false) => { msg.textContent = text; msg.classList.toggle("is-bad", bad); };

    dialog.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => dialog.close()));
    wireMerge(p);
    dialog.querySelectorAll("[data-reset]").forEach((b) => b.addEventListener("click", () => {
      const key = b.dataset.reset;
      const row = b.closest(".edfield");
      const on = !resets.has(key);
      on ? resets.add(key) : resets.delete(key);
      row.classList.toggle("is-reset", on);
      row.querySelectorAll("input, select, textarea, button:not([data-reset])").forEach((x) => (x.disabled = on));
      b.textContent = on ? "Keep my edit" : "Reset to automatic";
      say(on ? `${row.querySelector("label").textContent} goes back to the automatic value when you save.` : "");
    }));

    dialog.querySelectorAll("[data-tab]").forEach((tab) => tab.addEventListener("click", () => {
      dialog.querySelectorAll("[data-tab]").forEach((t) => t.setAttribute("aria-selected", String(t === tab)));
      dialog.querySelectorAll("[data-panel]").forEach((panel) => (panel.hidden = panel.dataset.panel !== tab.dataset.tab));
      dialog.querySelector(".editor__actions").hidden = tab.dataset.tab !== "edit";
      say("");
    }));
    dialog.querySelectorAll("[data-undo]").forEach((b) => b.addEventListener("click", () => {
      const list = side.history[p.id] || [];
      const i = Number(b.dataset.undo);
      const u = undoFor(list, i);
      if (!b.classList.contains("is-armed")) {
        dialog.querySelectorAll("[data-undo].is-armed").forEach((x) => { x.classList.remove("is-armed"); x.textContent = "Undo"; });
        b.classList.add("is-armed");
        b.textContent = "Press again to undo";
        return;
      }
      send(p, u.set, u.unset, u.was, `Undo of the edit on ${day(list[i].at)}`, false, say);
    }));

    dialog.querySelectorAll(".ednews:not(.edinc)").forEach(wireNews);
    dialog.querySelectorAll(".edauto").forEach(wireAutoNews);
    dialog.querySelectorAll(".edinc").forEach((box) => {
      const hidden = box.closest(".edfield").querySelector('input[name="incentives"]');
      const slots = [...box.querySelectorAll(".edinc__item")];
      const sync = () => (hidden.value = JSON.stringify(slots.map((s) => {
        const e = {};
        s.querySelectorAll("[data-i]").forEach((el) => { e[el.dataset.i] = el.value.trim(); });
        s.querySelector('[data-i="term"]').disabled = e.program !== "mfte";
        return e;
      })));
      slots.forEach((s) => { s.addEventListener("input", sync); s.addEventListener("change", sync); });
      sync();
    });

    dialog.querySelectorAll("[data-upload]").forEach((input) => input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      if (!file) return;
      const status = input.closest(".edupload").querySelector(".edupload__status");
      upload(p, input.dataset.upload, file, status, form, say).finally(() => (input.value = ""));
    }));

    let hideArmed = false;
    const hideBtn = dialog.querySelector("[data-hide]");
    hideBtn.addEventListener("click", () => {
      if (!hideArmed) {
        hideArmed = true;
        hideBtn.textContent = "Press again to hide";
        hideBtn.classList.add("is-armed");
        say("This takes the project off the map and the list. You can put it back from the editor page (/admin/).");
        return;
      }
      send(p, { hidden: true }, [], { hidden: false }, form.note.value, true, say);
    });

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const set = {}, was = {};
      for (const [key, , type, read] of FIELDS) {
        const el = form.elements[key];
        if (!el || resets.has(key)) continue;
        const before = norm(type, read(p) ?? "");
        const now = norm(type, el.value);
        if (now !== before) { set[key] = outgoing(type, now); was[key] = outgoing(type, before); }
      }
      if ("imageUrl" in set && !("imagePermission" in set)) set.imagePermission = form.elements.imagePermission.value;
      if (set.imageUrl && !set.imagePermission) {
        form.elements.imagePermission.focus();
        return say("Pick a picture permission first. \"Not sure\" saves the picture without showing it.", true);
      }
      for (const key of resets) {
        const [, , type, read] = FIELDS.find((f) => f[0] === key);
        was[key] = outgoing(type, norm(type, read(p) ?? ""));
      }
      if (!Object.keys(set).length && !resets.size) return say("Nothing has changed yet.");
      send(p, set, [...resets], was, form.note.value, false, say);
    });

    openDialog(dialog);
    const first = dialog.querySelector('[data-panel="edit"] :is(input, textarea, select)');
    if (first) first.focus();
  }

  // ---- adding a project (phase 3) ----------------------------------------------
  // A new project, anchored on city records (issue 186): /api/project writes
  // data/anchors/<PERMIT>.json (its permits, parcel and pin) and an edit with
  // the rest. It needs a name and at least one permit number; the build makes
  // the project from the city's records of those permits.
  const ADD_FIELDS = [
    ["name", "Name", "text", "Basics"], ["address", "Address", "text", "Basics"],
    ["description", "Description", "textarea", "Basics"],
    ["parcelId", "Parcel number (e.g. 35192.0101)", "text", "Where"],
    ["permits", "Permit numbers (separate with ;)", "text", "Where"],
    ["status", "Stage", "stage", "Stage"], ["statusUpdated", "Reached this stage on", "date", "Stage"],
    ["units", "Housing units", "int", "The building"], ["stories", "Stories", "int", "The building"],
    ["sqft", "Floor area (sq ft)", "int", "The building"], ["parking", "Parking stalls", "int", "The building"],
    ["estCost", "Estimated cost ($)", "int", "The building"], ["projectType", "Type (as you'd describe it)", "text", "The building"],
    ["developer", "Developer", "text", "Who's behind it"], ["architect", "Architect", "text", "Who's behind it"],
    ["permitUrl", "Permit application link", "url", "Links"], ["sourceUrls", "Sources (one link per line)", "urls", "Links"],
  ];

  function addHtml() {
    let section = "", html = "";
    for (const [key, label, type, sec] of ADD_FIELDS) {
      if (sec !== section) {
        html += `${section ? "</fieldset>" : ""}<fieldset><legend class="label">${esc(sec)}</legend>`;
        if (sec === "Where") {
          html += `<div class="edfield edpin" data-key="pin">
            <span class="edfield__label">Location</span>
            <div class="edupload"><button type="button" class="btn btn--small" data-pick>Pick on map</button>
            <span class="edupload__status" data-pin-status>No pin yet. The build places it from its permit or parcel number below.</span></div>
            <input type="hidden" name="lat"><input type="hidden" name="lng"></div>`;
        }
        section = sec;
      }
      html += `<div class="edfield" data-key="${key}"><label for="ed-${key}">${esc(label)}${key === "name" ? " (required)" : ""}</label>
        ${inputHtml(key, type, key === "status" ? "Pre-Application" : "", {})}</div>`;
    }
    return `
      <form method="dialog" class="editor__form" novalidate>
        <header class="editor__head">
          <div><p class="label">Add a project</p><h2>New project</h2>
            <p class="editor__id">It appears on the map after the next build, in a minute or two.</p></div>
          <button type="button" class="iconbtn" data-close aria-label="Close without saving">${Share.icon("close")}</button>
        </header>
        <div class="editor__body">${fromPermitHtml()}${html}</fieldset></div>
        <footer class="editor__foot">
          <p class="editor__msg" role="status" aria-live="polite"></p>
          <div class="editor__actions"><span class="editor__spacer"></span>
            <button type="button" class="btn" data-close>Cancel</button>
            <button type="submit" class="btn btn--ink" data-save>Add project</button></div>
        </footer>
      </form>`;
  }

  // "Start from a permit": housing permits in the city's reports that aren't on
  // the map (data/candidates.json). Picking one fills the form; the permit
  // numbers let the build place it, and claim it from then on.
  const candidateLabel = (c) => [c.name || c.address || c.key, c.address && c.address !== c.name ? c.address : "",
    c.units ? `${c.units} homes` : "", c.key].filter(Boolean).join(" · ");

  function fromPermitHtml() {
    const picks = side.candidates.filter((c) => !["fix", "contract", "orphan"].includes(c.kind) && !c.published);   // permits only
    if (!picks.length) return "";
    return `<fieldset class="edfrom"><legend class="label">Start from a permit</legend>
      <div class="edfield" data-key="fromPermit"><label for="ed-fromPermit">Housing permits in the city's reports that aren't on the map (${picks.length})</label>
        <select id="ed-fromPermit" name="fromPermit"><option value="">Start from scratch</option>
          ${picks.map((c) => `<option value="${esc(c.key)}">${esc(candidateLabel(c))}</option>`).join("")}</select>
        <p class="edfield__note" data-from-note></p></div></fieldset>`;
  }

  function fillFrom(form, c) {
    const set = (k, v) => { if (form.elements[k]) form.elements[k].value = v ?? ""; };
    set("name", c.name); set("address", c.address); set("description", c.description);
    set("parcelId", c.parcelId); set("permits", (c.permits || []).join("; "));
    set("status", c.status || "Pre-Application"); set("statusUpdated", c.date);
    set("units", c.units); set("estCost", c.estCost);
    set("sourceUrls", c.reportUrl || "");
    set("permitUrl", c.url && c.kind !== "fix" ? c.url : "");
    set("projectType", c.projectType); set("stories", c.stories ?? "");
    set("lat", c.lat ?? ""); set("lng", c.lng ?? "");
  }

  function openAdd(startKey = "") {
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.className = "editor";
      document.body.append(dialog);
    }
    dialog.setAttribute("aria-label", "Add a project");
    dialog.innerHTML = addHtml();
    const form = dialog.querySelector("form");
    const msg = dialog.querySelector(".editor__msg");
    const say = (text, bad = false) => { msg.innerHTML = text; msg.classList.toggle("is-bad", bad); };
    dialog.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => dialog.close()));
    const pinStatus = dialog.querySelector("[data-pin-status]");
    const from = form.elements.fromPermit;
    const fromNote = dialog.querySelector("[data-from-note]");
    const pickCandidate = (key) => {
      const c = side.candidates.find((x) => x.key === key);
      if (!c) return;
      fillFrom(form, c);
      pinStatus.textContent = c.lat ? `Pin at ${Number(c.lat).toFixed(5)}, ${Number(c.lng).toFixed(5)}, from the city's permit map. Pick again to move it.`
        : "No pin yet. The build places it from its permit or parcel number below.";
      fromNote.textContent = `From the ${c.source}. Check the name and details, then Add project. The build finds it on the map from its permit${c.parcelId ? " and parcel" : ""} number.`;
    };
    if (from) {
      from.addEventListener("change", () => (from.value ? pickCandidate(from.value) : (fromNote.textContent = "")));
      if (startKey && side.candidates.some((c) => c.key === startKey)) { from.value = startKey; pickCandidate(startKey); }
    }
    dialog.querySelector("[data-pick]").addEventListener("click", () => {
      dialog.dataset.picking = "1";
      dialog.close();
      App.pickPoint((point) => {
        if (point) {
          form.elements.lat.value = point.lat.toFixed(6);
          form.elements.lng.value = point.lng.toFixed(6);
          pinStatus.textContent = `Pin at ${point.lat.toFixed(5)}, ${point.lng.toFixed(5)}. Pick again to move it.`;
          say("");
        }
        // After this event is done: an Escape that cancelled picking would
        // otherwise go on to close the form it just reopened.
        setTimeout(() => dialog.showModal(), 0);
      }, "Click the map where the new project is");
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = {};
      for (const [key, , type] of ADD_FIELDS) {
        if (!form.elements[key]) continue;
        const v = norm(type, form.elements[key].value);
        if (v !== "") body[key] = type === "urls" ? v.split("\n") : v;
      }
      if (form.elements.lat.value) { body.lat = Number(form.elements.lat.value); body.lng = Number(form.elements.lng.value); }
      if (!body.name) { form.elements.name.focus(); return say("Give it a name first.", true); }
      if (!body.permits) return say("Give at least one permit number: every project is built from the city's records of it.", true);
      const save = dialog.querySelector("[data-save]");
      save.disabled = true;
      save.setAttribute("aria-busy", "true");
      say("Adding…");
      try {
        const res = await fetch("/api/project", {
          method: "POST", credentials: "same-origin",
          headers: { "content-type": "application/json" }, body: JSON.stringify(body),
        });
        const { problem, reply } = await readReply(res);
        if (problem === "signin") {
          session.state = "out";
          throw new Error('Your sign-in has run out. Open <a href="/admin/" target="_blank" rel="noopener">the editor page</a> in a new tab, then press Add project again.');
        }
        if (problem === "server") throw new Error(SERVER_TROUBLE);
        if (!res.ok) throw new Error(esc(reply.error || `That didn't save (HTTP ${res.status}).`));
        session.state = "in";
        setPending([...pending(), { id: reply.id, name: body.name, at: reply.at, add: true }]);
        dialog.close();
        Share.toast(`${body.name} added. It appears on the map in a minute or two.`, 7000);
        poll();
      } catch (error) {
        say(error.message, true);
      } finally {
        save.disabled = false;
        save.removeAttribute("aria-busy");
      }
    });
    openDialog(dialog);
    form.elements.name.focus();
  }

  function addButton() {
    const box = document.querySelector(".listtools__actions");
    if (!box || box.querySelector("[data-add-project]")) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "iconbtn";
    btn.dataset.addProject = "";
    btn.setAttribute("aria-label", "Add a project");
    btn.innerHTML = Share.icon("plus");
    btn.addEventListener("click", () => openAdd());
    box.prepend(btn);
  }

  // News to review (#15, Phase 3): how many stories wait in /admin/, beside
  // the add button, so you see them without visiting the editor page.
  async function reviewCount() {
    const box = document.querySelector(".listtools__actions");
    if (!box || box.querySelector(".edreview")) return;
    for (let i = 0; i < 40 && !App.projects().length; i++) await new Promise((r) => setTimeout(r, 250));   // data still loading
    try {
      const res = await fetch("data/news-candidates.json", { cache: "no-store" });
      if (!res.ok) return;
      const open = (await res.json()).filter((c) => {
        const p = App.projectById(c.project);
        return p && ![...(p.newsApproved || []), ...(p.newsHidden || [])].includes(c.url);
      });
      if (!open.length) return;
      const a = document.createElement("a");
      a.className = "edreview";
      a.href = "/admin/?f=news";
      a.textContent = `${open.length} ${open.length === 1 ? "story" : "stories"} to review`;
      box.prepend(a);
    } catch { /* the count is a nicety */ }
  }

  async function send(p, set, unset, was, note, hide, say) {
    const save = dialog.querySelector("[data-save]");
    dialog.querySelectorAll(".editor__actions button").forEach((b) => (b.disabled = true));
    save.setAttribute("aria-busy", "true");
    say("Saving…");
    try {
      const res = await fetch("/api/edit", {
        method: "POST",
        credentials: "same-origin",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ project: p.id, name: p.name, permits: p.permitNumbers || [], set, unset, was, note }),
      });
      const { problem, reply: body } = await readReply(res);
      if (problem === "signin") {
        session.state = "out";
        throw new Error('Your sign-in has run out. Open <a href="/admin/" target="_blank" rel="noopener">the editor page</a> in a new tab to sign in again, then press Save.');
      }
      if (problem === "server") throw new Error(SERVER_TROUBLE);
      if (!res.ok) throw new Error(body.error || `The save failed (HTTP ${res.status}).`);
      session.state = "in";
      setPending([...pending(), { id: p.id, name: p.name, at: body.at, hide }]);
      dialog.close();
      Share.toast(hide ? `${p.name} will leave the map in a few minutes.` : `Saved. The site updates in a few minutes.`, 6000);
      App.redrawTools();
      poll();
    } catch (error) {
      const m = dialog.querySelector(".editor__msg");
      m.innerHTML = error.message.includes("<a ") ? error.message : esc(error.message);
      m.classList.add("is-bad");
      if (/Failed to fetch|NetworkError|Load failed/i.test(error.message)) {
        session.state = "out";
        m.innerHTML = 'Couldn\'t reach the editor. Your sign-in may have run out: open <a href="/admin/" target="_blank" rel="noopener">the editor page</a> in a new tab, then press Save again.';
      }
    } finally {
      dialog.querySelectorAll(".editor__actions button").forEach((b) => (b.disabled = false));
      save.removeAttribute("aria-busy");
    }
  }

  // What a reply from /api/ means (#79). A 401/403, or a page that isn't JSON
  // (Cloudflare's sign-in page), means the sign-in ran out. A 5xx that isn't
  // JSON means the server had a problem: not a reason to sign in again.
  async function readReply(res) {
    let reply = null;
    try { reply = await res.json(); } catch { /* not JSON */ }
    if (res.status === 401 || res.status === 403 || (!reply && res.status < 500)) return { problem: "signin", reply: {} };
    if (!reply) return { problem: "server", reply: {} };
    return { problem: null, reply };
  }
  const SERVER_TROUBLE = "The server had a problem, so this may not have saved. Wait a minute, check, and try again.";

  // ---- start ---------------------------------------------------------------
  async function checkSession() {
    try {
      const res = await fetch("/api/me", { credentials: "same-origin", cache: "no-store" });
      const body = res.ok ? await res.json() : {};
      session = body.email ? { state: "in", email: body.email } : { state: "out", email: "" };
    } catch {
      session = { state: "out", email: "" };
    }
    document.body.dataset.editor = session.state;
  }

  window.SIPEditor = { tools, open, openAdd, session: () => session, undoFor, loaded: () => loadSide() };
  if (!window.MergePanel) {          // the merge panel's logic, shared with /admin/ (issue 201)
    const s = document.createElement("script");
    s.src = "/merge-panel.js";
    document.head.append(s);
  }
  document.body.dataset.editor = "checking";
  checkSession();
  addButton();
  reviewCount();
  // "Add to the map" on /admin/ hands over a permit to start from.
  loadSide().then(() => {
    let key = "";
    try { key = sessionStorage.getItem("sip-add") || ""; sessionStorage.removeItem("sip-add"); } catch { /* storage blocked */ }
    if (key) openAdd(key);
  });
  App.redrawTools();
  poll();
})();
