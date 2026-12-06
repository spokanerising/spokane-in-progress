// Chart notes editor (issue 236). Loaded by stats.js only in a browser where
// you've signed in at /admin/, so the public never downloads it.
//
// A pencil beside each chart's download button opens a box with the chart's
// notes: add one (pick where, write a few words), change or remove one. Saves
// go to /api/chart-notes, which commits data/chart-notes.json; the live site
// has it about a minute later, and this page shows it at once.
(function () {
  "use strict";
  const N = window.ChartNotes;
  if (!N) return;
  const MAX = 80;
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const dateWords = (iso) => { const [y, m, d] = iso.split("-").map(Number); return `${MONTHS[m - 1]} ${d}, ${y}`; };

  // Where a note can go on this chart: [value, words].
  function places(id) {
    const fig = document.getElementById(`chart-${id}`);
    const kind = N.kindOf(id);
    if (kind === "stacked") return [...fig.querySelectorAll(".bars__row[data-key]")].map((r) => [r.dataset.key, r.dataset.key]);
    if (kind === "quarter") return [...fig.querySelectorAll(".cols__col[data-at]")].map((c) => [c.dataset.at, c.dataset.at.replace(/^(\d{4})-(Q\d)$/, "$2 $1")]);
    if (kind === "target") return [...fig.querySelectorAll(".cols__col[data-at]")].map((c) => [c.dataset.at, c.dataset.at]);
    return null;   // the line chart: a date
  }
  const placeWords = (id, at) => (N.kindOf(id) === "line" && /^\d{4}-\d{2}-\d{2}$/.test(at) ? dateWords(at) : ((places(id) || []).find(([v]) => v === at) || [, at])[1]);

  async function send(body) {
    let res, reply = null;
    try {
      res = await fetch("/api/chart-notes", { method: "POST", credentials: "same-origin", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
      reply = await res.json().catch(() => null);
    } catch { throw new Error("Couldn't reach the server. Check the connection and try again."); }
    if (res.status === 401 || res.status === 403 || (!reply && res.status < 500)) {
      throw new Error("Your sign-in has run out. Open /admin/ in a new tab, sign in, and try again.");
    }
    if (!res.ok || !reply || !reply.ok) throw new Error((reply && reply.error) || `That didn't save (HTTP ${res.status}).`);
    return reply;
  }

  function open(id, opener) {
    const title = (document.querySelector(`#chart-${id} .chart__title`) || {}).textContent || "";
    const where = places(id);
    let editing = null;
    const d = document.createElement("dialog");
    d.className = "editor cnedit";
    d.setAttribute("aria-labelledby", "cnedit-h");
    const draw = () => {
      const mine = N.all().filter((n) => n.chart === id);
      d.innerHTML = `<form method="dialog" class="editor__form" novalidate>
        <header class="editor__head"><div><p class="label">Notes on this chart</p><h2 id="cnedit-h">${esc(title)}</h2></div>
          <button type="button" class="iconbtn" data-close aria-label="Close">${Share.icon("close")}</button></header>
        <div class="editor__body">
          ${mine.length ? `<ul class="cnedit__list">${mine.map((n) => `<li><span><b>${esc(placeWords(id, n.at))}</b> ${esc(n.text)}</span>
            <button type="button" class="linkbtn" data-edit="${esc(n.id)}">Change</button>
            <button type="button" class="linkbtn" data-remove="${esc(n.id)}">Remove</button></li>`).join("")}</ul>`
            : `<p class="edfield__note">No notes yet. Notes are a few words on the chart itself, like “City Line opens” or “HB 1110 takes effect.”</p>`}
          <fieldset><legend class="label">${editing ? "Change the note" : "Add a note"}</legend>
            <div class="edfield"><label for="cn-at">Where</label>
              ${where ? `<select id="cn-at" name="at"><option value="">Pick a ${N.kindOf(id) === "stacked" ? "bar" : "column"}…</option>
                ${where.map(([v, w]) => `<option value="${esc(v)}"${editing && editing.at === v ? " selected" : ""}>${esc(w)}</option>`).join("")}</select>`
              : `<input id="cn-at" name="at" type="date" value="${esc(editing ? editing.at : "")}">`}</div>
            <div class="edfield"><label for="cn-text">Note (${MAX} characters at most)</label>
              <input id="cn-text" name="text" maxlength="${MAX}" value="${esc(editing ? editing.text : "")}" autocomplete="off">
              <p class="edfield__note" data-count></p></div>
          </fieldset>
        </div>
        <footer class="editor__foot"><p class="editor__msg" role="status" aria-live="polite"></p>
          <div class="editor__actions"><span class="editor__spacer"></span>
            ${editing ? `<button type="button" class="btn" data-new>Cancel change</button>` : `<button type="button" class="btn" data-close>Close</button>`}
            <button type="submit" class="btn btn--ink">${editing ? "Save change" : "Add note"}</button></div></footer>
      </form>`;
      const text = d.querySelector("#cn-text"), count = d.querySelector("[data-count]");
      const tally = () => { count.textContent = `${text.value.length} of ${MAX}`; };
      text.addEventListener("input", tally); tally();
    };
    const say = (msg, bad) => { const m = d.querySelector(".editor__msg"); m.textContent = msg; m.classList.toggle("is-bad", !!bad); };
    const busy = (on) => d.querySelectorAll("button, input, select").forEach((b) => { b.disabled = on; });
    const done = (reply, msg) => {
      N.set(reply.notes);
      N.redraw(id);
      editing = null;
      draw();
      say(msg);
    };
    d.addEventListener("click", async (e) => {
      const b = e.target.closest("button");
      if (e.target === d || (b && b.hasAttribute("data-close"))) { d.close(); return; }
      if (!b) return;
      if (b.dataset.edit) { editing = N.all().find((n) => n.id === b.dataset.edit) || null; draw(); d.querySelector("#cn-text").focus(); return; }
      if (b.hasAttribute("data-new")) { editing = null; draw(); return; }
      if (b.dataset.remove) {
        const n = N.all().find((x) => x.id === b.dataset.remove);
        if (!n || !confirmRemove(b)) return;
        busy(true); say("Removing…");
        try { done(await send({ remove: n.id }), "Removed. The live site drops it in about a minute."); }
        catch (error) { busy(false); say(error.message, true); }
      }
    });
    d.addEventListener("submit", async (e) => {
      e.preventDefault();
      const at = d.querySelector("#cn-at").value.trim(), text = d.querySelector("#cn-text").value.trim();
      if (!at) { say(where ? "Pick where the note goes." : "Pick a date.", true); return; }
      if (!text) { say("Write the note.", true); return; }
      busy(true); say("Saving…");
      try {
        done(await send({ note: { id: editing ? editing.id : "", chart: id, at, text } }),
          "Saved. It’s on the chart here now, and on the live site in about a minute.");
      } catch (error) { busy(false); say(error.message, true); }
    });
    d.addEventListener("close", () => { d.remove(); if (opener) opener.focus(); });
    draw();
    document.body.append(d);
    d.showModal();
  }

  // Remove asks once: the button turns into "Remove? Yes" for a few seconds.
  function confirmRemove(b) {
    if (b.dataset.sure) return true;
    b.dataset.sure = "1";
    b.textContent = "Sure? Remove";
    setTimeout(() => { if (document.contains(b)) { delete b.dataset.sure; b.textContent = "Remove"; } }, 4000);
    return false;
  }

  window.ChartNotesEditor = {
    tools(id, p) {
      if (p.querySelector("[data-notes]")) return;
      const b = document.createElement("button");
      b.type = "button";
      b.className = "iconbtn";
      b.dataset.notes = id;
      b.setAttribute("aria-label", "Notes on this chart");
      b.title = "Notes on this chart";
      b.innerHTML = Share.icon("pencil");
      b.addEventListener("click", () => open(id, b));
      p.prepend(b);
    },
  };
})();
