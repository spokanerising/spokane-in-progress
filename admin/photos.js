// Photo copies (issue 234). Every uploaded photo should have small WebP
// copies beside it (-w32, -w480, -w960, -w1600); the editor makes them at
// upload. This row on Upload counts the photos still missing them and makes
// them on request, in this browser, through /api/upload.
(function () {
  "use strict";
  const row = document.getElementById("have-photos");
  if (!row || !window.Share || !Share.makeVariants) return;
  const cell = row.querySelector("td");
  const KEY = /\/media\/([A-Za-z0-9._-]+\/[0-9TZ]{16}-[0-9a-f]{8}\.(?:jpg|png|webp))$/;

  async function missing(list) {
    const out = [];
    for (const p of list) {
      const stem = p.imageUrl.replace(/\.(jpg|png|webp)$/, "");
      try {
        const r = await fetch(`${stem}-w480.webp`, { method: "HEAD", cache: "no-store" });
        if (r.headers.get("x-sip-variant") !== "ok") out.push(p);
      } catch { out.push(p); }
    }
    return out;
  }

  async function draw() {
    let projects = [];
    try { projects = (await (await fetch("/projects.json", { cache: "no-store" })).json()).projects || []; } catch { /* below */ }
    const photos = projects.filter((p) => KEY.test(new URL(p.imageUrl || "x:", location.origin).pathname));
    if (!photos.length) { cell.textContent = "No uploaded photos yet."; return; }
    const todo = await missing(photos);
    if (!todo.length) { cell.textContent = `All ${photos.length} uploaded photos have their small copies.`; cell.className = ""; return; }
    cell.className = "";
    cell.innerHTML = `${todo.length} of ${photos.length} uploaded photos need small copies (faster on phones). <button type="button" class="btn btn--small">Make them</button> <span class="admin__note" role="status"></span>`;
    const btn = cell.querySelector("button"), note = cell.querySelector("[role=status]");
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      let done = 0;
      for (const p of todo) {
        note.textContent = `Working on ${done + 1} of ${todo.length}…`;
        try {
          const blob = await (await fetch(p.imageUrl, { cache: "no-store" })).blob();
          const key = KEY.exec(new URL(p.imageUrl, location.origin).pathname)[1];
          await Share.makeVariants(blob, key, p.id);
          done++;
        } catch { /* left for next time */ }
      }
      note.textContent = `Made copies for ${done} of ${todo.length}.`;
      setTimeout(draw, 1500);
    });
  }
  draw();
})();
