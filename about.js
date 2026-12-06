// Spokane in Progress — About page (about.html).
// The page reads fine without this script. It adds three live touches:
//   - the "Data as of" date and the stage colors, from projects.json
//   - when the monthly tables, zoning and transit were last updated
//   - the count in "N projects have no unit count yet", from projects.json
//   - the stage definitions, from glossary.json, so they always match the
//     Glossary page and the map's popovers (the HTML holds a copy as a fallback)

(function () {
  "use strict";

  const STAGE_IDS = ["pre-application", "applied", "approved", "under-construction", "complete", "stalled"];
  const AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];

  const esc = (v) =>
    String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n).toLocaleString("en-US");

  function apDate(value) {
    const d = new Date(value);
    return isNaN(d) ? "" : `${AP_MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
  }

  async function projectFacts() {
    try {
      const response = await fetch("projects.json", { cache: "no-store" });
      if (!response.ok) throw new Error(`projects.json returned HTTP ${response.status}`);
      const payload = await response.json();
      (payload.stages || []).forEach((_st, i) => document.body.style.setProperty(`--s${i}`, `var(--stage-${i})`));   // follows light and dark (#97)
      const when = apDate(payload.builtAt);
      const F = window.Freshness;
      const weekly = F ? F.weeklyLine(payload) : "";
      const stale = F ? F.staleNote(payload) : "";
      const asof = document.getElementById("asof");
      if (when) asof.textContent = `Data as of ${when}. Updated every morning from the city’s permit records${weekly ? `; ${weekly}` : ""}.`;
      if (stale) {
        const note = document.createElement("strong");
        note.className = "stale";
        note.textContent = stale;
        asof.append(" ", note);
      }
      const dates = payload.sourceDates || {};
      const monthly = apDate(`${dates.monthlyTables || ""}T12:00:00`);
      if (monthly) document.getElementById("asof-monthly").textContent = monthly;
      for (const key of ["zoning", "transit"]) {
        const d = apDate(`${dates[key] || ""}T12:00:00`), el = document.getElementById(`asof-${key}`);
        if (d && el) el.textContent = `; last read ${d}`;
      }
      const missing = (payload.projects || []).filter((p) => !(p.units > 0)).length;
      const unitsLimit = document.getElementById("limit-units");
      if (unitsLimit && missing) {
        unitsLimit.querySelector("strong").textContent =
          `${fmt(missing)} ${missing === 1 ? "project has" : "projects have"} no unit count yet.`;
      }
    } catch (error) {
      console.warn(error);   // the page still reads fine with its default text
    }
  }

  // The map layers' vintages (layers/meta.json, written monthly by layers.py).
  async function layerFacts() {
    try {
      const response = await fetch("layers/meta.json", { cache: "no-store" });
      if (!response.ok) return;
      const meta = await response.json();
      const tracts = document.getElementById("asof-tracts");
      if (tracts && meta.tracts && meta.tracts.vintage) tracts.textContent = `; now ${meta.tracts.vintage.replace("ACS ", "the ")} estimates`;
      const qct = document.getElementById("asof-qct");
      if (qct && meta.qct && meta.qct.year) qct.textContent = `, ${meta.qct.year} list`;
      const trees = document.getElementById("asof-trees");
      if (trees && meta.trees && /^\d{4}$/.test(meta.trees.vintage || "")) trees.textContent = meta.trees.vintage;
      const fire = document.getElementById("asof-wildfire");
      const fv = meta["wildfire-hazard"] && meta["wildfire-hazard"].vintage;
      if (fire && /^\d{4}-\d\d-\d\d$/.test(fv || "")) {
        const ap = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
        const [y, m, d] = fv.split("-").map(Number);
        fire.textContent = `; DNR last updated it ${ap[m - 1]} ${d}, ${y}`;
      }
    } catch (error) {
      console.warn(error);
    }
  }

  async function stageList() {
    const box = document.getElementById("stage-list");
    if (!box || !window.Gloss) return;
    try {
      const data = await Gloss.load();
      const group = data.groups.find((g) => g.id === "stages");
      if (!group) return;
      box.innerHTML = group.terms.map((t) => {
        const i = STAGE_IDS.indexOf(t.id);
        const dot = i >= 0 ? `<i style="--c:var(--s${i})"></i>` : "";
        return `<dt id="stage-${esc(t.id)}">${dot}${esc(t.term)}</dt><dd>${esc(t.definition)}</dd>`;
      }).join("");
    } catch (error) {
      console.warn(error);   // keep the copy in the HTML
    }
  }

  projectFacts();
  layerFacts();
  stageList();
})();
