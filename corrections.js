// Corrections (issue 443): draws data/corrections.json, which corrections.py
// writes on every refresh. Signed in at /admin/, the lines that came from an
// edit get a Hide button.
(async function () {
  "use strict";
  const list = document.getElementById("corr"), note = document.getElementById("corr-note");
  const AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const ap = (v) => { const [y, m, d] = v.split("-").map(Number); return `${AP_MONTHS[m - 1]} ${d}, ${y}`; };
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  let editor = false;
  try { editor = localStorage.getItem("sip-editor") === "1"; } catch { /* storage blocked */ }

  try {
    const res = await fetch("/data/corrections.json", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    list.innerHTML = (await res.json()).map((c) => {
      const name = c.project ? `<a href="/p/${encodeURIComponent(c.project)}/">${esc(c.name)}</a>` : esc(c.name);
      return `<li><time datetime="${esc(c.date)}">${esc(ap(c.date))}</time><p><b>${name}</b> ${esc(c.text)}${
        editor && c.key ? ` <button type="button" class="linkbtn" data-hide="${esc(c.key)}">Hide</button>` : ""}</p></li>`;
    }).join("");
  } catch (e) {
    console.warn(e);
    note.textContent = "The list couldn’t load. Try again in a minute.";
  }

  list.addEventListener("click", async (ev) => {
    const b = ev.target.closest("[data-hide]");
    if (!b) return;
    b.disabled = true;
    try {
      const res = await fetch("/api/edit", { method: "POST", credentials: "same-origin", headers: { "content-type": "application/json" },
        body: JSON.stringify({ project: `correction-${b.dataset.hide}`, name: "A line on Corrections", set: { hidden: true }, note: "Hidden on Corrections" }) });
      if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || `HTTP ${res.status}`);
      b.closest("li").remove();
    } catch (e) {
      b.disabled = false;
      note.textContent = `Couldn’t hide it: ${e.message}`;
    }
  });
})();
