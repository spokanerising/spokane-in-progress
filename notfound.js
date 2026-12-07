// The "page not found" page (issue 235): a search over every project, with a
// first guess from the mistyped address, and a small map of the city where
// every dot opens its project. The page works without this script.
(function () {
  "use strict";
  const STAGE = { "Pre-Application": 0, Applied: 1, Approved: 2, "Under Construction": 3, Complete: 4, Stalled: 5 };
  // A project's dot: the stalled kinds keep their own colors, as on the map (issue 194).
  const dot = (p) => (p.status === "Stalled" ? Stages.stalledOf(p).css : `var(--stage-${STAGE[p.status] ?? 5})`);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
  const box = document.getElementById("nf-search");
  const input = document.getElementById("nf-q");
  const out = document.getElementById("nf-results");
  const mapBox = document.getElementById("nf-map");
  if (!box || !input || !out) return;

  let projects = [];
  const words = (p) => norm([p.name, p.address, p.neighborhoodCouncil, p.buildingType,
    ...(p.people || []).map((x) => x.name)].join(" "));

  function search(q) {
    const terms = norm(q).split(" ").filter((t) => t.length > 1);
    if (!terms.length) { out.innerHTML = ""; return; }
    const hits = projects
      .map((p) => ({ p, score: terms.filter((t) => p._w.includes(t)).length + (norm(p.name).startsWith(terms[0]) ? 0.5 : 0) }))
      .filter((x) => x.score >= Math.max(1, terms.length - (terms.length > 2 ? 1 : 0)))
      .sort((a, b) => b.score - a.score || (b.p.units || 0) - (a.p.units || 0))
      .slice(0, 8);
    out.innerHTML = hits.length
      ? hits.map(({ p }) => `<li><a href="/p/${encodeURIComponent(p.id)}/"><i style="--stage:${dot(p)}" aria-hidden="true"></i>${esc(p.name)}</a><small>${[
        p.units > 0 ? `${p.units.toLocaleString("en-US")} ${p.units === 1 ? "home" : "homes"}` : "",
        p.neighborhoodCouncil || ""].filter(Boolean).map(esc).join(" · ")}</small></li>`).join("")
      : `<li class="nf__none">No project matches “${esc(q)}”. Try a street name or neighborhood.</li>`;
  }

  // The city's council districts with every project on top, as plain SVG.
  function drawMap(geo) {
    if (!mapBox) return;
    const W = 560, H = 420, pad = 12;
    const rings = [];
    (geo.features || []).filter((f) => f.properties && f.properties.kind === "district").forEach((f) => {
      const g = f.geometry || {};
      (g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : []).forEach((poly) => rings.push(poly[0]));
    });
    const pts = projects.filter((p) => Number.isFinite(p.lat) && Number.isFinite(p.lng));
    const all = rings.flat().concat(pts.map((p) => [p.lng, p.lat]));
    if (!all.length) return;
    const k = Math.cos((47.66 * Math.PI) / 180);
    const xs = all.map((c) => c[0] * k), ys = all.map((c) => c[1]);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const s = Math.min((W - 2 * pad) / (x1 - x0), (H - 2 * pad) / (y1 - y0));
    const ox = (W - s * (x1 - x0)) / 2, oy = (H - s * (y1 - y0)) / 2;
    const X = (lng) => (ox + (lng * k - x0) * s).toFixed(1), Y = (lat) => (oy + (y1 - lat) * s).toFixed(1);
    const paths = rings.map((r) => `<path d="M${r.map((c) => `${X(c[0])},${Y(c[1])}`).join("L")}Z"/>`).join("");
    const dots = pts.sort((a, b) => (b.units || 0) - (a.units || 0)).map((p) =>
      `<a href="/p/${encodeURIComponent(p.id)}/"><title>${esc(p.name)}</title><circle cx="${X(p.lng)}" cy="${Y(p.lat)}" r="${(2.2 + Math.min(7, Math.sqrt(p.units || 1) * 0.55)).toFixed(1)}" style="fill:${dot(p)}"/></a>`).join("");
    mapBox.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="Map of Spokane with every tracked project; each dot opens its project."><g class="nf__city">${paths}</g><g class="nf__dots">${dots}</g></svg>`;
  }

  input.addEventListener("input", () => search(input.value));
  box.addEventListener("submit", (e) => {
    e.preventDefault();
    const first = out.querySelector("a");
    if (first) location.href = first.href;
    else location.href = `/?q=${encodeURIComponent(input.value)}`;
  });

  Promise.all([
    fetch("/projects.json").then((r) => r.json()),
    fetch("/boundaries.geojson").then((r) => r.json()).catch(() => ({})),
  ]).then(([data, geo]) => {
    projects = (data.projects || []).map((p) => Object.assign(p, { _w: words(p) }));
    box.hidden = false;
    // A first guess from the address that wasn't found: /p/riverview-heights → "riverview heights".
    const guess = decodeURIComponent(location.pathname).split("/").filter(Boolean).pop() || "";
    const g = norm(guess.replace(/\.html?$/, "")).replace(/\b(p|n|d|by|city|index)\b/g, " ").replace(/\s+/g, " ").trim();
    if (g && !/^b\d|pdev|bld/.test(g)) { input.value = g; search(g); }
    drawMap(geo);
  }).catch(() => { /* the plain page stands */ });
})();
