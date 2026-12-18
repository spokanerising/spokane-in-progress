/* The Development Atlas (/atlas, issues 298 and 314; called the Zoning Atlas until Dec. 2026): the most building Spokane's zoning
   allows on every city lot, drawn in 3D beside the buildings standing today.

   Data: capacity.py writes data/capacity/index.json (date, city totals, the
   list of tiles) and one file per zoom-15 map tile. The page loads only the
   tiles on screen. Each ring is packed as whole millionths of a degree from
   the tile's top-left corner, each point a step from the last (unpack()).
   Buildings today: the county's outlines with heights from the USGS's 2022
   lidar (lidar_heights.py), saved in each tile as "today"; until those
   exist, OpenStreetMap's, from the base map's own tiles. Real roofs (roofs.py,
   data/roofs/) load from zoom ROOFS_FROM in and are drawn by atlas-roofs.js;
   a building with a roof leaves the flat boxes.
   Colors come only from brand tokens (brand.css). */
(function () {
  "use strict";

  const DATA = "/data/capacity/";
  const ROOFS = "/data/roofs/";
  const ROOFS_FROM = 16;        // roofs load from this zoom in (they are bigger than the boxes)
  const BASEMAP = "https://tiles.openfreemap.org/styles/positron";
  const Z = 15;                 // the tiles' zoom (capacity.Z)
  const LOTS_FROM = 14;         // lots load and draw from this zoom in
  const START = { center: [-117.3893, 47.6466], zoom: 16.4, bearing: -12 };   // South Perry
  const PITCH = 55;
  const phone = () => matchMedia("(max-width: 640px)").matches;

  const FAMILIES = [
    ["res", "Residential", /^(RA|RMF|RHD|R\d)/],
    ["cc", "Centers and corridors", /^(CC|CA)\d/],
    ["com", "Commercial and mixed use", /^(NR|NMU|O|OR|CB|GC)\b/],
    ["dt", "Downtown", /^DT/],
    ["ind", "Industrial", /^(LI|HI)/],
  ];
  const family = (label) => (FAMILIES.find((f) => f[2].test(label || "")) || FAMILIES[2])[0];
  const familyOfName = { "Residential": "res", "Centers & Corridors": "cc", "Commercial & mixed use": "com", "Downtown": "dt", "Industrial": "ind" };

  const $ = (id) => document.getElementById(id);
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
  const n0 = (x) => Math.round(x).toLocaleString("en-US");
  const r100 = (x) => n0(Math.round(x / 100) * 100);
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const titleCase = (s) => String(s || "").toLowerCase().replace(/\b[a-z]/g, (c) => c.toUpperCase())
    .replace(/\b(\d+)(St|Nd|Rd|Th)\b/g, (m, a, b) => a + b.toLowerCase())
    .replace(/\b(Ne|Nw|Se|Sw)\b/g, (m) => m.toUpperCase());

  let map = null;
  let index = null;
  const available = new Set();   // "x-y" tiles that exist
  const loaded = new Map();      // "x-y" -> [parcel]
  const todayByTile = new Map(); // "x-y" -> [GeoJSON feature]: buildings today, with lidar heights
  const roofTiles = new Set();   // "x-y" tiles with roofs (data/roofs/index.json)
  const roofsAsked = new Set();  // "x-y" roofs fetched or on their way
  let roofs = null;              // AtlasRoofs: the roof layer
  const UNKNOWN_M = 4;           // a building the lidar didn't see (built since 2022): drawn one storey
  const byId = new Map();        // id -> parcel
  let selected = null;
  let pendingPoint = null;       // [lng, lat] to select once its tile arrives
  let wantLot = null;            // a shared link's ?lot=, opened as soon as its tile arrives (before, only at the map's first idle, which can come first)

  // ---- tiles --------------------------------------------------------------------

  function tileOf(lng, lat) {
    const n = 2 ** Z;
    return [Math.floor((lng + 180) / 360 * n),
            Math.floor((1 - Math.asinh(Math.tan(lat * Math.PI / 180)) / Math.PI) / 2 * n)];
  }
  function corner(x, y) {
    const n = 2 ** Z;
    return [x / n * 360 - 180, Math.atan(Math.sinh(Math.PI * (1 - 2 * y / n))) * 180 / Math.PI];
  }
  function unpack(flat, c) {
    const ring = [];
    let x = 0, y = 0;
    for (let i = 0; i < flat.length; i += 2) {
      x += flat[i]; y += flat[i + 1];
      ring.push([c[0] + x / 1e6, c[1] - y / 1e6]);
    }
    if (ring.length) ring.push(ring[0]);
    return ring;
  }

  function wanted() {
    if (!map || !map.getSource("lots") || map.getZoom() < LOTS_FROM) return [];
    const b = map.getBounds();
    const [x0, y0] = tileOf(b.getWest(), b.getNorth());
    const [x1, y1] = tileOf(b.getEast(), b.getSouth());
    const out = [];
    for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) {
      const k = `${x}-${y}`;
      if (available.has(k) && !loaded.has(k)) out.push(k);
    }
    return out.slice(0, 24);
  }

  async function loadTiles() {
    const keys = wanted();
    if (!keys.length) { if (wantLot && byId.has(wantLot)) select(wantLot); return; }
    keys.forEach((k) => loaded.set(k, []));   // claimed, so a second pan doesn't fetch it again
    await Promise.all(keys.map(async (k) => {
      try {
        const r = await fetch(`${DATA}${k}.json`);
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const t = await r.json();
        const c = corner(t.x, t.y);
        t.parcels.forEach((p) => {
          p.fam = family(p.label);
          p.ringLL = unpack(p.ring, c);
          p.blocksLL = (p.blocks || []).map(([base, top, ring]) => ({ base, top, ring: unpack(ring, c) }));
          byId.set(String(p.id), p);
        });
        todayByTile.set(k, (t.today || []).map(([dm, ring], i) => ({ type: "Feature",
          properties: { h: dm ? dm / 10 : UNKNOWN_M, known: dm ? 1 : 0, r: roofs && roofs.has(k, i) ? 1 : 0 },
          geometry: { type: "Polygon", coordinates: [unpack(ring, c)] } })));
        loaded.set(k, t.parcels);
      } catch (error) {
        loaded.delete(k);   // try again on the next pan
      }
    }));
    redraw();
    loadRoofs();
    if (wantLot && byId.has(wantLot)) { const id = wantLot; wantLot = null; pendingPoint = null; select(id); }
    else if (pendingPoint) pickAt(pendingPoint);
  }

  // Roofs for the loaded tiles on screen, once zoomed in. A tile's roofs are used only while its
  // building count still matches the capacity tile's (roofs.py redoes a tile when its outlines change).
  async function loadRoofs() {
    if (!roofs || !map || map.getZoom() < ROOFS_FROM) return;
    const b = map.getBounds();
    const [x0, y0] = tileOf(b.getWest(), b.getNorth());
    const [x1, y1] = tileOf(b.getEast(), b.getSouth());
    const keys = [];
    for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) {
      const k = `${x}-${y}`;
      if (roofTiles.has(k) && todayByTile.has(k) && !roofsAsked.has(k)) keys.push(k);
    }
    if (!keys.length) return;
    keys.forEach((k) => roofsAsked.add(k));
    await Promise.all(keys.slice(0, 12).map(async (k) => {
      try {
        const r = await fetch(`${ROOFS}${k}.json`);
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const t = await r.json();
        const today = todayByTile.get(k) || [];
        if (t.n !== today.length || !t.roofs.length) return;
        roofs.add(k, corner(t.x, t.y), t.roofs);
        today.forEach((f, i) => { f.properties.r = roofs.has(k, i) ? 1 : 0; });
      } catch (error) {
        roofsAsked.delete(k);   // try again on the next pan
      }
    }));
    keys.slice(12).forEach((k) => roofsAsked.delete(k));
    if (map.getSource("today")) map.getSource("today").setData({ type: "FeatureCollection", features: [...todayByTile.values()].flat() });
  }

  function redraw() {
    const lots = [], blocks = [];
    loaded.forEach((ps) => ps.forEach((p) => {
      const id = String(p.id);
      lots.push({ type: "Feature", properties: { id, fam: p.fam, skip: p.skip ? 1 : 0 },
                  geometry: { type: "Polygon", coordinates: [p.ringLL] } });
      p.blocksLL.forEach((b) => blocks.push({ type: "Feature", properties: { id, fam: p.fam, base: b.base, top: b.top },
                                              geometry: { type: "Polygon", coordinates: [b.ring] } }));
    }));
    map.getSource("lots").setData({ type: "FeatureCollection", features: lots });
    map.getSource("blocks").setData({ type: "FeatureCollection", features: blocks });
    map.getSource("today").setData({ type: "FeatureCollection", features: [...todayByTile.values()].flat() });
  }
  const ownToday = () => !!(index && index.today && index.today.buildings);

  // ---- the map --------------------------------------------------------------------

  const famColor = () => ["match", ["get", "fam"], ...FAMILIES.flatMap((f) => [f[0], css(`zone-${f[0]}`)]), css("zone-com")];

  function plainStyle() {
    return { version: 8, sources: {}, layers: [{ id: "plain-bg", type: "background", paint: { "background-color": css("map-bg") } }] };
  }

  let baseColors = [];
  function captureBase() {
    baseColors = [];
    (map.getStyle().layers || []).forEach((l) => {
      if (l.id.startsWith("plain-") || l.id.startsWith("atlas-")) return;
      Object.entries(l.paint || {}).forEach(([prop, value]) => {
        if (prop.endsWith("-color")) baseColors.push({ id: l.id, type: l.type, prop, value });
      });
    });
  }
  // Dark mode: the base map in brand tokens (land, rules, muted labels).
  function paintBase() {
    const dark = !!(window.Theme && Theme.current() === "dark");
    baseColors.forEach((c) => {
      let v = c.value;
      if (dark) {
        v = c.prop === "background-color" || c.prop === "text-halo-color" ? css("map-land")
          : c.type === "symbol" ? css("muted")
          : c.type === "line" ? css("rule")
          : css("map-bg");
      }
      try { map.setPaintProperty(c.id, c.prop, v); } catch (error) { /* gone */ }
    });
  }

  function addLayers() {
    const style = map.getStyle();
    const firstLabel = (style.layers || []).find((l) => l.type === "symbol");
    const before = firstLabel ? firstLabel.id : undefined;
    // The base map's own flat buildings give way to ours, in 3D.
    (style.layers || []).filter((l) => l["source-layer"] === "building").forEach((l) => map.setLayoutProperty(l.id, "visibility", "none"));
    const omt = Object.entries(style.sources || {}).find(([, s]) => s.type === "vector");

    map.addSource("zoning", { type: "geojson", data: "/layers/zoning.geojson" });
    map.addSource("lots", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("blocks", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addSource("today", { type: "geojson", data: { type: "FeatureCollection", features: [] } });

    map.addLayer({ id: "atlas-zoning", type: "fill", source: "zoning", maxzoom: LOTS_FROM + 1,
      paint: { "fill-color": ["match", ["get", "family"], ...Object.entries(familyOfName).flatMap(([k, f]) => [k, css(`zone-${f}`)]), css("other")],
               "fill-opacity": ["interpolate", ["linear"], ["zoom"], LOTS_FROM, 0.7, LOTS_FROM + 1, 0] } }, before);
    map.addLayer({ id: "atlas-lot", type: "fill", source: "lots", minzoom: LOTS_FROM,
      paint: { "fill-color": ["case", ["==", ["get", "skip"], 1], css("layer-nodata"), famColor()], "fill-opacity": 0.35 } }, before);
    map.addLayer({ id: "atlas-lotline", type: "line", source: "lots", minzoom: LOTS_FROM + 1,
      paint: { "line-color": css("other"), "line-width": 0.6 } }, before);
    if (omt) {
      map.addLayer({ id: "atlas-today", type: "fill-extrusion", source: omt[0], "source-layer": "building", minzoom: LOTS_FROM,
        paint: { "fill-extrusion-color": css("ink-2"),
                 "fill-extrusion-height": ["max", ["coalesce", ["get", "render_height"], 0], 4],
                 "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0], "fill-extrusion-opacity": 0.9 } });
    }
    map.addLayer({ id: "atlas-today-own", type: "fill-extrusion", source: "today", minzoom: LOTS_FROM, filter: ["!=", ["get", "r"], 1],
      paint: { "fill-extrusion-color": css("ink-2"), "fill-extrusion-height": ["get", "h"], "fill-extrusion-opacity": 0.9 } });
    if (window.AtlasRoofs) {
      roofs = roofs || window.AtlasRoofs(map, css);
      map.addLayer(roofs.layer);   // after the boxes, under the see-through "allowed" blocks
    }
    map.addLayer({ id: "atlas-blocks", type: "fill-extrusion", source: "blocks", minzoom: LOTS_FROM,
      paint: { "fill-extrusion-color": famColor(), "fill-extrusion-base": ["get", "base"],
               "fill-extrusion-height": ["get", "top"], "fill-extrusion-opacity": 0.6 } });
    map.addLayer({ id: "atlas-sel", type: "fill-extrusion", source: "blocks", filter: ["==", ["get", "id"], ""],
      paint: { "fill-extrusion-color": css("link"), "fill-extrusion-base": ["get", "base"],
               "fill-extrusion-height": ["get", "top"], "fill-extrusion-opacity": 0.75 } });
    map.addLayer({ id: "atlas-selline", type: "line", source: "lots", filter: ["==", ["get", "id"], ""],
      paint: { "line-color": css("link"), "line-width": 2.5 } });
    show(document.querySelector("input[name=show]:checked").value);
  }

  function repaint() {
    if (!map || !map.getLayer("atlas-lot")) return;
    paintBase();
    map.setPaintProperty("atlas-lot", "fill-color", ["case", ["==", ["get", "skip"], 1], css("layer-nodata"), famColor()]);
    map.setPaintProperty("atlas-lotline", "line-color", css("other"));
    map.setPaintProperty("atlas-blocks", "fill-extrusion-color", famColor());
    map.setPaintProperty("atlas-sel", "fill-extrusion-color", css("link"));
    map.setPaintProperty("atlas-selline", "line-color", css("link"));
    if (map.getLayer("atlas-today")) map.setPaintProperty("atlas-today", "fill-extrusion-color", css("ink-2"));
    map.setPaintProperty("atlas-today-own", "fill-extrusion-color", css("ink-2"));
    if (roofs) roofs.recolor();
  }

  function show(v) {
    if (!map || !map.getLayer("atlas-blocks")) return;
    const vis = (id, on) => map.getLayer(id) && map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
    vis("atlas-blocks", v !== "today");
    vis("atlas-sel", v !== "today");
    vis("atlas-today", v !== "allowed" && !ownToday());
    vis("atlas-today-own", v !== "allowed" && ownToday());
    if (roofs) roofs.show(v !== "allowed" && ownToday());
  }

  function hint() {
    const h = $("hint");
    if (!index) { h.hidden = false; h.textContent = "Lot-by-lot estimates are on their way. The city’s zoning is shown for now."; return; }
    h.hidden = !map || map.getZoom() >= LOTS_FROM;
    h.textContent = "Zoom in to see each lot";
  }

  function setTilt(on) {
    $("tilt").setAttribute("aria-pressed", String(on));
    $("tilt").textContent = on ? "2D" : "3D";
    $("tilt").setAttribute("aria-label", on ? "Show the map flat" : "Show the map in 3D");
    map.easeTo({ pitch: on ? PITCH : 0, duration: 600 });
  }

  // ---- picking a lot ---------------------------------------------------------------

  function inRing(pt, ring) {
    let c = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if ((yi > pt[1]) !== (yj > pt[1]) && pt[0] < (xj - xi) * (pt[1] - yi) / (yj - yi) + xi) c = !c;
    }
    return c;
  }

  function pickAt(pt) {
    const k = tileOf(pt[0], pt[1]).join("-");
    if (available.has(k) && !(loaded.get(k) || []).length) { pendingPoint = pt; return; }
    pendingPoint = null;
    for (const ps of loaded.values()) {
      const hit = ps.find((p) => inRing(pt, p.ringLL));
      if (hit) { select(String(hit.id)); return; }
    }
  }

  // Issue 396, PR 6: while a lot is open, the intro shrinks to a button, so the map isn't squeezed between two panels.
  // The button opens it again; it stays open until the lot is closed.
  let introOpen = false;
  function introFit(lotOpen) {
    if (!lotOpen) introOpen = false;
    const mini = lotOpen && !introOpen;
    $("intro").classList.toggle("is-lot", lotOpen);
    $("intro").classList.toggle("is-mini", mini);
    $("intro-pill").setAttribute("aria-expanded", String(!mini));
  }
  $("intro-pill").addEventListener("click", () => { introOpen = !introOpen; introFit(true); });

  function select(id) {
    wantLot = null;   // the reader chose; a shared link waits no longer
    const p = byId.get(id);
    selected = p ? id : null;
    const f = ["==", ["get", "id"], selected || ""];
    map.setFilter("atlas-sel", f);
    map.setFilter("atlas-selline", f);
    const card = $("card");
    introFit(!!p);
    if (!p) { card.hidden = true; card.innerHTML = ""; return; }
    card.innerHTML = cardHtml(p);
    card.dataset.lot = id;
    // Issue 409, PR 2: a lot the pro forma can price opens at the card's full size, so it doesn't grow once the tabs arrive
    card.classList.remove("pf-on", "pf-two", "pf-wide", "pf-rail");   // proforma.js sets them again for a lot it prices
    card.classList.toggle("pf-will", !!window.ProForma && !p.skip && !!p.floorAreaSqFt && p.fam !== "ind");
    card.hidden = false;
    if (window.ProForma) window.ProForma.attach(p, card);   // the pro forma tabs (proforma.js, issue 314)
    card.querySelector(".atlas__close").addEventListener("click", () => select(null));
    const c = p.ringLL[0];
    const mid = p.ringLL.slice(1).reduce((a, q) => [a[0] + q[0] / (p.ringLL.length - 1), a[1] + q[1] / (p.ringLL.length - 1)], [0, 0]);
    if (phone()) {   // keep the lot in view between the intro and the sheet
      map.easeTo({ center: mid, offset: [0, ($("intro").offsetHeight + 8 - card.offsetHeight) / 2], duration: 400 });
    } else {   // issue 409, PR 2: a lot under the card eases into the space beside it
      const left = card.getBoundingClientRect().left - map.getContainer().getBoundingClientRect().left;
      if (map.project(mid).x > left - 40) map.easeTo({ center: mid, offset: [-(map.getContainer().clientWidth - left) / 2, 0], duration: 400 });
    }
    const q = new URLSearchParams(location.search);
    q.set("lot", id);
    q.set("ll", `${c[0].toFixed(6)},${c[1].toFixed(6)}`);
    history.replaceState(null, "", `${location.pathname}?${q}`);
  }

  function cardHtml(p) {
    const addr = titleCase(p.addr) || "Address not listed";
    const zone = [p.label, p.zoneName].filter(Boolean).map(esc).join(" · ");
    const lot = p.lotSqFt ? `${r100(p.lotSqFt)} sq ft lot` : "";
    const head = `<button type="button" class="atlas__close" aria-label="Close">×</button>
      <p class="kicker">Development Atlas <span class="atlas__est">Beta</span></p>
      <h2 class="atlas__addr">${esc(addr)}</h2>
      <p class="atlas__sub">${[zone, lot].filter(Boolean).join(" · ")}</p>`;
    if (p.skip) return `${head}<p class="atlas__skip">Not estimated: ${esc(p.skip)}.</p>`;
    const rows = [];
    const limit = p.limitFt ? `${p.limitFt} ft` : "No limit (drawn at 12 floors)";
    rows.push(["Height limit", `${limit}${p.stepIn ? "; walls step in above 25 ft at the sides" : ""}${p.stepDown ? "; lower near homes next door" : ""}`]);
    const s = p.setbacksFt || {};
    const names = { front: "front", side: "side", streetSide: "street side", rear: "rear" };
    const sb = Object.keys(names).filter((k) => k in s);
    if (sb.length) rows.push(["Setbacks", sb.every((k) => !s[k]) ? "None" : sb.map((k) => `${names[k]} ${s[k]}`).join(", ") + " ft"]);
    if (p.coverMax) rows.push(["Building coverage", `Up to ${Math.round(p.coverMax * 100)}% of the lot${p.bonus ? " (bonus near transit or a center)" : ""}`]);
    if (p.floors) rows.push(["Floors", `About ${p.floors}`]);
    if (p.tallTodayFt) rows.push(["Tallest building today", `About ${p.tallTodayFt} ft (2022 lidar)`]);
    if (p.cite) rows.push(["Code", `<a href="https://my.spokanecity.org/smc/?Section=${encodeURIComponent(p.cite)}" rel="noopener">SMC ${esc(p.cite)}</a>`]);
    const flags = (p.flags || []).filter((f) => !/^coverage limit/.test(f));   // the coverage row says it
    const today = Math.round((p.coverToday || 0) * 100), cap = Math.round((p.coverMax || 0) * 100);
    const homes = p.homes && p.homes[1] ? ` Room for roughly ${n0(p.homes[0])}–${n0(p.homes[1])} homes.` : "";
    return `${head}
      <p class="atlas__big"><strong>${r100(p.floorAreaSqFt || 0)}</strong> sq ft</p>
      <p class="atlas__bigl">of floor area the zoning allows.${homes}</p>
      <table class="atlas__rules"><tbody>${rows.map(([a, b]) => `<tr><th scope="row">${a}</th><td>${b}</td></tr>`).join("")}</tbody></table>
      ${p.coverMax ? `<p class="atlas__barl">Land covered by buildings</p>
      <div class="atlas__bar" role="img" aria-label="Buildings cover ${today}% of the lot today; zoning allows ${cap}%"><i style="width:${Math.min(100, today)}%"></i><u style="left:${Math.min(100, cap)}%"></u></div>
      <p class="atlas__barkey"><span>Today: ${today}%</span><span class="atlas__allowed">Allowed: ${cap}%</span></p>` : ""}
      ${flags.length ? `<ul class="atlas__flags">${flags.map((f) => `<li>${esc(f[0].toUpperCase() + f.slice(1))}.</li>`).join("")}</ul>` : ""}
      <p class="atlas__fine">An estimate from the zoning code and county parcel lines, not a legal finding. Overlays, easements, slopes, parking, building and fire codes, and cost all shrink what fits. Homes assume 650–1,000 sq ft each.</p>`;
  }

  // ---- search ------------------------------------------------------------------------

  async function fetchJson(url) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 8000);
    try {
      const r = await fetch(url, { signal: ctl.signal });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return await r.json();
    } finally {
      clearTimeout(timer);
    }
  }
  // The city's address locators, as on the main map's search.
  async function geocode(text) {
    const q = encodeURIComponent(text);
    for (const name of ["AddressPoint", "CompositeAddress"]) {
      try {
        const url = `https://services.spokanegis.org/arcgis/rest/services/Locator/${name}/GeocodeServer/findAddressCandidates?SingleLine=${q}&outSR=4326&maxLocations=1&f=json`;
        const c = ((await fetchJson(url)).candidates || [])[0];
        if (c && c.score >= 85 && c.location) return { lng: c.location.x, lat: c.location.y, label: titleCase(c.address) };
      } catch (error) { /* try the next one */ }
    }
    return null;
  }

  function wireSearch() {
    $("search").addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = $("q").value.trim();
      const found = $("found");
      if (!text) return;
      found.hidden = false;
      found.textContent = "Looking…";
      const hit = await geocode(text);
      if (!hit) { found.textContent = "No Spokane address matched. Try a street number and name."; return; }
      found.textContent = hit.label;
      map.flyTo({ center: [hit.lng, hit.lat], zoom: Math.max(map.getZoom(), 17.5), duration: 900 });
      pendingPoint = [hit.lng, hit.lat];
      map.once("moveend", () => { loadTiles(); pickAt([hit.lng, hit.lat]); });
    });
  }

  // ---- totals and legend --------------------------------------------------------------

  function legend() {
    $("legend").innerHTML = FAMILIES.map(([k, name]) => `<li><span class="atlas__sw atlas__sw--${k}"></span>${name}</li>`).join("")
      + `<li><span class="atlas__sw atlas__sw--today"></span>Buildings today</li>`
      + `<li><span class="atlas__sw atlas__sw--skip"></span>Not estimated</li>`;
  }

  function totals() {
    const t = index && index.totals;
    if (!t || !t.modeled) return;
    const sq = t.floorAreaSqFt / 1e6;
    const homes = t.homes && t.homes[1] ? `, in theory room for ${r100(t.homes[0])}–${r100(t.homes[1])} homes` : "";
    $("totals").innerHTML = `Across ${n0(t.modeled)} city lots, zoning allows about <strong>${sq >= 100 ? n0(sq) : sq.toFixed(1)} million sq ft</strong> of floor area${homes}.`;
    $("totals").hidden = false;
  }

  // ---- start ---------------------------------------------------------------------------

  function start() {
    legend();
    let canDraw = false;
    try { const c = document.createElement("canvas"); canDraw = !!(c.getContext("webgl2") || c.getContext("webgl")); } catch (e) { /* no */ }
    if (!canDraw || typeof maplibregl === "undefined") {
      $("hint").hidden = false;
      $("hint").textContent = "This browser can’t draw the map.";
      return;
    }
    const q = new URLSearchParams(location.search);
    const ll = (q.get("ll") || "").split(",").map(Number);
    const at = ll.length === 2 && ll.every(Number.isFinite) ? ll : null;
    const cv = (q.get("c") || "").split(",").map(Number);   // a view with no lot picked: an area page's link
    const view = !at && cv.length === 2 && cv.every(Number.isFinite) ? cv : null;
    const vz = Number(q.get("z"));
    const tilt = !phone();
    map = new maplibregl.Map({
      container: "map", style: BASEMAP, attributionControl: { compact: true },
      center: at || view || START.center, zoom: at ? 17.5 : view ? (vz >= 11 && vz <= 18 ? vz : 15) : START.zoom, bearing: START.bearing,
      pitch: tilt ? PITCH : 0, maxPitch: 70,
    });
    window.atlasMap = map;
    window.atlasRoofs = () => roofs;   // for tests
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    let styled = false, plain = false;
    const fallBack = () => { if (styled || plain) return; plain = true; map.setStyle(plainStyle()); };
    map.on("error", () => { if (!styled) fallBack(); });
    setTimeout(fallBack, 8000);
    map.on("style.load", () => { styled = true; captureBase(); addLayers(); paintBase(); loadTiles(); });
    map.on("moveend", () => { hint(); loadTiles(); loadRoofs(); });
    const clickable = ["atlas-blocks", "atlas-lot"];
    map.on("click", (e) => {
      const hit = map.queryRenderedFeatures(e.point, { layers: clickable.filter((l) => map.getLayer(l)) })[0];
      if (hit) select(hit.properties.id); else select(null);
    });
    clickable.forEach((l) => {
      map.on("mouseenter", l, () => { map.getCanvas().style.cursor = "pointer"; });
      map.on("mouseleave", l, () => { map.getCanvas().style.cursor = ""; });
    });
    $("tilt").setAttribute("aria-pressed", String(tilt));
    $("tilt").textContent = tilt ? "2D" : "3D";
    $("tilt").addEventListener("click", () => setTilt($("tilt").getAttribute("aria-pressed") !== "true"));
    document.querySelectorAll("input[name=show]").forEach((r) => r.addEventListener("change", () => show(r.value)));
    document.addEventListener("themechange", repaint);
    wireSearch();
    fetch(`${DATA}index.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null).then((ix) => {
      index = ix;
      (ix && ix.tiles || []).forEach(([x, y]) => available.add(`${x}-${y}`));
      fetch(`${ROOFS}index.json`).then((r) => (r.ok ? r.json() : null)).catch(() => null).then((ri) => {
        (ri && ri.tiles || []).forEach(([x, y, nr]) => { if (nr) roofTiles.add(`${x}-${y}`); });
        loadRoofs();
      });
      totals();
      hint();
      show(document.querySelector("input[name=show]:checked").value);
      if (at) pendingPoint = at;
      wantLot = q.get("lot");
      if (map.getSource("lots")) loadTiles();
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
