// Use the data (/use-the-data, issue 335): a live preview and a copyable
// iframe snippet for each embed (embed/), with pickers for the area, the
// map's areas and the project. Area and project lists come from the public
// data (/open-data/v1/), the same snapshot the embeds draw.
(function () {
  "use strict";
  const ORIGIN = "https://projects.spokanerising.com";
  const DATA = "/open-data/v1/";
  const $ = (s) => document.querySelector(s);
  const MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const attr = (v) => String(v).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const get = (name) => fetch(DATA + name).then((r) => (r.ok ? r.json() : null)).catch(() => null);

  // Each embed: its path for the current picks, the snippet's title and height.
  const EMBEDS = {
    counter: () => {
      const area = $("#pick-area");
      const name = area.value ? area.selectedOptions[0].textContent : "";
      return { path: `/embed/counter/${area.value ? `?area=${area.value}` : ""}`, title: `Housing pipeline${name ? `: ${name}` : ", Spokane"}`, height: 240 };
    },
    map: () => {
      const d = $("#pick-map").value === "district";
      return { path: `/embed/map/${d ? "?by=district" : ""}`, title: `Homes in the pipeline, by ${d ? "council district" : "neighborhood"}`, height: 1060 };
    },
    chart: () => ({ path: "/embed/chart/?by=type", title: "Homes by building type and stage", height: 760 }),
    project: () => {
      const p = projectPicked();
      return p ? { path: `/embed/project/?id=${encodeURIComponent(p.id)}`, title: p.name, height: 440 } : null;
    },
  };

  let PROJECTS = [];
  function projectPicked() {
    const v = $("#pick-project").value.trim().toLowerCase();
    return PROJECTS.find((p) => label(p).toLowerCase() === v) || PROJECTS.find((p) => p.name.toLowerCase() === v) || PROJECTS[0] || null;
  }
  const label = (p) => (p.address && p.address !== p.name ? `${p.name} · ${p.address}` : p.name);

  function show(kind) {
    const card = document.querySelector(`[data-embed-kind="${kind}"]`);
    const e = EMBEDS[kind]();
    if (!card || !e) return;
    const frame = card.querySelector("iframe");
    if (frame.getAttribute("src") !== e.path) frame.src = e.path;
    frame.title = e.title;
    card.querySelector("textarea").value =
      `<iframe src="${ORIGIN}${e.path}" title="${attr(e.title)}" width="100%" height="${e.height}" style="border:0" loading="lazy"></iframe>`;
  }

  document.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", async () => {
    const box = document.getElementById(b.dataset.copy);
    try { await navigator.clipboard.writeText(box.value); window.Share && Share.toast("Embed code copied"); } catch (e) {
      box.focus(); box.select(); window.Share && Share.toast("Press Ctrl+C (or ⌘C) to copy the code");
    }
  }));
  document.querySelectorAll(".ud-snip textarea").forEach((t) => t.addEventListener("focus", () => t.select()));
  $("#pick-area").addEventListener("change", () => show("counter"));
  $("#pick-map").addEventListener("change", () => show("map"));
  $("#pick-project").addEventListener("change", () => show("project"));
  ["counter", "map", "chart"].forEach(show);

  // The pickers' choices and the as-of line, from the public data.
  get("areas.json").then((d) => {
    if (!d) return;
    const sel = $("#pick-area");
    const add = (label, list) => {
      const g = document.createElement("optgroup");
      g.label = label;
      list.forEach((a) => g.append(new Option(a.name, a.id)));
      if (list.length) sel.append(g);
    };
    add("Neighborhood councils", d.areas.filter((a) => a.kind === "neighborhoodCouncil"));
    add("Council districts", d.areas.filter((a) => a.kind !== "neighborhoodCouncil"));
  });
  get("projects.json").then((d) => {
    if (!d) return;
    // Projects under way first, biggest first: the likeliest to be embedded.
    const order = { construction: 0, approved: 1, applied: 2, exploring: 3, complete: 4 };
    PROJECTS = d.projects.slice().sort((a, b) => (order[a.stage.code] ?? 5) - (order[b.stage.code] ?? 5) || (b.units || 0) - (a.units || 0));
    const list = $("#projects-list");
    PROJECTS.forEach((p) => list.append(new Option(label(p))));
    if (PROJECTS[0]) $("#pick-project").value = label(PROJECTS[0]);
    show("project");
  });
  get("manifest.json").then((m) => {
    const t = m && new Date(m.generated);
    if (!t || isNaN(t)) return;
    const [y, mo, day] = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit", day: "2-digit" }).format(t).split("-");
    $("#asof").textContent = `Data as of ${MONTHS[+mo - 1]} ${+day}, ${y}. Updated every morning.`;
  });
})();
