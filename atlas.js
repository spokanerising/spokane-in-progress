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
  let wantLots = null;           // a shared link's ?lots= (issue 331): the lots to join, opened once their tiles arrive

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
    if (!keys.length) { if (wantLot && byId.has(wantLot)) select(wantLot); openWanted(); return; }
    keys.forEach((k) => loaded.set(k, []));   // claimed, so a second pan doesn't fetch it again
    await Promise.all(keys.map(async (k) => {
      try {
        const r = await fetch(`${DATA}${k}.json`);
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const t = await r.json();
        const c = corner(t.x, t.y);
        t.parcels.forEach((p) => {
          p.fam = family(p.label);
          p.ovKnown = !!t.ov;   // the tile lists overlays (capacity.py, issue 331); older tiles don't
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
    openWanted();
    if (combo) { comboCompute(); redraw(); comboRender(); }   // more lots around: the step-downs and the lots next door may change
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
    const joined = combo && combo.res && combo.res.ok && combo.view === "together" ? new Set(combo.ids) : null;
    loaded.forEach((ps) => ps.forEach((p) => {
      const id = String(p.id);
      lots.push({ type: "Feature", properties: { id, fam: p.fam, skip: p.skip ? 1 : 0 },
                  geometry: { type: "Polygon", coordinates: [p.ringLL] } });
      if (joined && joined.has(id)) return;   // joined lots: one site's blocks stand in for theirs
      p.blocksLL.forEach((b) => blocks.push({ type: "Feature", properties: { id, fam: p.fam, base: b.base, top: b.top },
                                              geometry: { type: "Polygon", coordinates: [b.ring] } }));
    }));
    const site = combo && combo.res && (combo.res.ok ? combo.res.site : combo.res);
    if (site && site.ringLL) {
      const fam = family(site.label || (byId.get(combo.ids[0]) || {}).label);
      lots.push({ type: "Feature", properties: { id: JOINED, fam, skip: 0 }, geometry: { type: "Polygon", coordinates: [site.ringLL] } });
      if (joined) site.blocks.forEach((b) => blocks.push({ type: "Feature", properties: { id: JOINED, fam, base: b.base, top: b.top },
                                                           geometry: { type: "Polygon", coordinates: [b.ring] } }));
    }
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
      if (hit) { if (combo) comboToggle(String(hit.id)); else select(String(hit.id)); return; }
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
    if (combo) {   // leaving Combine lots (issue 331)
      combo = null;
      redraw();
      const q = new URLSearchParams(location.search);
      q.delete("lots"); q.delete("view");
      history.replaceState(null, "", `${location.pathname}${q.toString() ? `?${q}` : ""}`);
    }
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
      <p class="atlas__cmbgo"><button type="button" class="cmb__btn" data-cmb="start">Combine with lots next door</button></p>
      <table class="atlas__rules"><tbody>${rows.map(([a, b]) => `<tr><th scope="row">${a}</th><td>${b}</td></tr>`).join("")}</tbody></table>
      ${p.coverMax ? `<p class="atlas__barl">Land covered by buildings</p>
      <div class="atlas__bar" role="img" aria-label="Buildings cover ${today}% of the lot today; zoning allows ${cap}%"><i style="width:${Math.min(100, today)}%"></i><u style="left:${Math.min(100, cap)}%"></u></div>
      <p class="atlas__barkey"><span>Today: ${today}%</span><span class="atlas__allowed">Allowed: ${cap}%</span></p>` : ""}
      ${flags.length ? `<ul class="atlas__flags">${flags.map((f) => `<li>${esc(f[0].toUpperCase() + f.slice(1))}.</li>`).join("")}</ul>` : ""}
      <p class="atlas__fine">An estimate from the zoning code and county parcel lines, not a legal finding. Overlays, easements, slopes, parking, building and fire codes, and cost all shrink what fits. Homes assume 650–1,000 sq ft each.</p>`;
  }

  // ---- combining lots (issue 331) -------------------------------------------------------
  // "Combine with lots next door" on a lot's card: the reader picks 2 to 6 neighboring lots and
  // sees what zoning allows on them apart and joined as one site. atlas-combine.js does the math
  // (the same as capacity.py's) and loads, with the zoning rules, only the first time it's used.

  const JOINED = "joined";       // the joined site's id on the map
  let combo = null;              // { ids, undo: [[ids]], view: "together" | "apart", res, note }
  let comboLib = null;           // Promise of { C: AtlasCombine, rules }

  function comboLoad() {
    if (!comboLib) {
      comboLib = new Promise((ok, no) => {
        if (window.AtlasCombine) { ok(); return; }
        const s = document.createElement("script");
        s.src = "/atlas-combine.js";
        s.onload = ok; s.onerror = no;
        document.head.appendChild(s);
      }).then(() => fetchJson("/data/zoning-rules.json")).then((rules) => ({ C: window.AtlasCombine, rules }))
        .catch((error) => { comboLib = null; throw error; });
    }
    return comboLib;
  }

  const bboxLL = (ring) => ring.reduce((b, [x, y]) => [Math.min(b[0], x), Math.min(b[1], y), Math.max(b[2], x), Math.max(b[3], y)], [Infinity, Infinity, -Infinity, -Infinity]);
  const near = (b, c, pad) => c[0] <= b[2] + pad && c[2] >= b[0] - pad && c[1] <= b[3] + pad * 0.67 && c[3] >= b[1] - pad * 0.67;   // pad in degrees of longitude

  // Loaded lots around the picked ones: everything capacity.py could have looked at (its grid reaches ~250 m).
  function comboAround(lots) {
    const b = lots.map((p) => bboxLL(p.ringLL)).reduce((a, c) => [Math.min(a[0], c[0]), Math.min(a[1], c[1]), Math.max(a[2], c[2]), Math.max(a[3], c[3])]);
    const out = [];
    loaded.forEach((ps) => ps.forEach((p) => { if (near(b, p.box || (p.box = bboxLL(p.ringLL)), 0.0034)) out.push(p); }));
    return out;
  }

  function comboCompute() {
    if (!combo || !combo.lib) return;
    const lots = combo.ids.map((id) => byId.get(id)).filter(Boolean);
    combo.res = lots.length >= 2 ? combo.lib.C.combine(lots, comboAround(lots), combo.lib.rules) : null;
    // Lots next door that could join: modeled, in a loaded tile, sharing a lot line with a picked lot.
    const { C } = combo.lib, picked = new Set(combo.ids), next = [];
    if (lots.length && lots.length < C.MOST) {
      const boxes = lots.map((p) => p.box || (p.box = bboxLL(p.ringLL)));
      comboAround(lots).forEach((q) => {
        const id = String(q.id);
        if (picked.has(id) || q.skip || !q.label) return;
        const qb = q.box || (q.box = bboxLL(q.ringLL));
        const touch = lots.some((p, i) => near(boxes[i], qb, 0.00002)
          && [...C.mergeLots([C.ccw(p.ringLL.map(C.toM)), C.ccw(q.ringLL.map(C.toM))]).shared.values()].some((m) => m >= 1));
        if (touch) next.push(q);
      });
    }
    combo.next = next.sort((a, b) => lotName(a).localeCompare(lotName(b), "en", { numeric: true })).slice(0, 8);
  }

  const lotName = (p) => titleCase(p.addr) || `Lot ${p.id}`;

  async function comboStart(ids, view, note) {
    let lib;
    try { lib = await comboLoad(); } catch (error) { $("card").querySelector("[data-cmb=start]")?.replaceWith(Object.assign(document.createElement("span"), { textContent: "Couldn’t load the tool for joining lots. Try again in a moment." })); return; }
    const p = byId.get(ids[0]);
    wantLot = null;
    selected = null;
    combo = { ids: ids.filter((id) => byId.has(id)), undo: [], view: view || "together", lib, note };
    introFit(true);
    comboCompute();
    redraw();
    comboRender();
    const pts = combo.ids.flatMap((id) => byId.get(id).ringLL);
    if (p && pts.length) {   // the lots in view beside the card (or above the sheet), as select() does for one lot
      const mid = pts.reduce((a, q) => [a[0] + q[0] / pts.length, a[1] + q[1] / pts.length], [0, 0]), card = $("card");
      if (phone()) map.easeTo({ center: mid, offset: [0, ($("intro").offsetHeight + 8 - card.offsetHeight) / 2], duration: 400 });
      else {
        const left = card.getBoundingClientRect().left - map.getContainer().getBoundingClientRect().left;
        map.easeTo({ center: mid, offset: [-(map.getContainer().clientWidth - left) / 2, 0], duration: 400 });
      }
    }
  }

  function openWanted() {
    if (!wantLots) return;
    const found = wantLots.ids.filter((id) => byId.has(id));
    if (found.length < wantLots.ids.length && wanted().length) return;   // tiles still coming
    const w = wantLots, gone = w.ids.length - found.length;
    wantLots = null;
    if (!found.length) return;
    comboStart(found, w.view, gone ? `${gone === 1 ? "One lot" : `${gone} lots`} in this link ${gone === 1 ? "is" : "are"} no longer on the map, so ${gone === 1 ? "it was" : "they were"} left out.` : null);
  }

  function comboToggle(id) {
    const p = byId.get(id);
    if (!combo || !p) return;
    if (!combo.ids.includes(id) && combo.ids.length >= combo.lib.C.MOST) { combo.note = `Join at most ${combo.lib.C.MOST} lots at a time.`; comboRender(); return; }
    combo.undo.push(combo.ids.slice());
    combo.ids = combo.ids.includes(id) ? combo.ids.filter((x) => x !== id) : combo.ids.concat(id);
    combo.price = 0;   // a price was for the lots it named
    combo.note = null;
    comboCompute(); redraw(); comboRender();
  }

  function comboClick(e) {
    const b = e.target.closest("[data-cmb]");
    if (!b) return;
    const act = b.dataset.cmb;
    if (act === "start") { comboStart([$("card").dataset.lot]); return; }
    if (!combo) return;
    if (act === "add" || act === "remove") { comboToggle(b.dataset.id); return; }
    if (act === "undo" && combo.undo.length) { combo.ids = combo.undo.pop(); combo.price = 0; }
    else if (act === "clear" && combo.ids.length) { combo.undo.push(combo.ids.slice()); combo.ids = []; combo.price = 0; }
    else if (act === "view") combo.view = b.dataset.view;
    else if (act === "close") { select(null); return; }
    combo.note = null;
    comboCompute(); redraw(); comboRender();
    const again = $("card").querySelector(`[data-cmb="${act}"]${act === "view" ? `[data-view="${combo.view}"]` : ""}`);
    if (again) again.focus();   // keyboard users stay where they were
  }

  function comboRender() {
    const card = $("card");
    if (!combo) return;
    const lots = combo.ids.map((id) => byId.get(id)).filter(Boolean), r = combo.res, site = r && r.ok ? r.site : null;
    card.classList.remove("pf-on", "pf-two", "pf-wide", "pf-rail", "pf-will");
    card.dataset.lot = "";
    card.hidden = false;
    const ids = combo.ids;
    const ok = !!site, view = combo.view;
    const f = ok && view === "together" ? ["==", ["get", "id"], JOINED] : ["in", ["get", "id"], ["literal", ids]];
    map.setFilter("atlas-sel", f);
    map.setFilter("atlas-selline", ok && view === "together" ? ["in", ["get", "id"], ["literal", ids.concat(JOINED)]] : ["in", ["get", "id"], ["literal", ids.concat(r && r.ringLL ? [JOINED] : [])]]);
    const sum = (k) => lots.reduce((a, p) => a + (p[k] || 0), 0);
    const street = (() => {
      const names = new Set(lots.map((p) => titleCase(String(p.addr || "").replace(/^\d+\s+/, ""))).filter(Boolean));
      return names.size === 1 ? [...names][0] : "";
    })();
    const head = lots.length < 2 ? "Combine lots" : `${lots.length} lots${street ? ` on ${esc(street)}` : ""}`;
    const sub = site ? [site.label, site.zoneName].filter(Boolean).map(esc).join(" · ") + ` · ${r100(site.lotSqFt)} sq ft together` : "";
    const chips = lots.map((p) => `<li><span>${esc(lotName(p))}</span><button type="button" data-cmb="remove" data-id="${esc(p.id)}" aria-label="Remove ${esc(lotName(p))}">×</button></li>`).join("");
    const next = (combo.next || []).map((p) => `<button type="button" class="cmb__btn" data-cmb="add" data-id="${esc(p.id)}" aria-label="Add ${esc(lotName(p))}">+ ${esc(lotName(p))}</button>`).join("");
    const tools = [combo.undo.length ? `<button type="button" data-cmb="undo">Undo</button>` : "", ids.length ? `<button type="button" data-cmb="clear">Clear</button>` : ""].join("");
    let body = "";
    if (r && !r.ok) body = `<p class="cmb__why" role="status">${esc(r.why)}</p>`;
    if (ok) {
      const fa0 = sum("floorAreaSqFt"), fa1 = site.floorAreaSqFt, pct = fa0 ? Math.round((fa1 / fa0 - 1) * 100) : null;
      const fp0 = sum("footprintSqFt"), fl0 = Math.max(...lots.map((p) => p.floors || 0));
      const sign = (x) => (x > 0 ? `+${x}` : x < 0 ? `−${-x}` : "Same");
      const hasHomes = site.homes && lots.every((p) => p.homes);
      const h0 = hasHomes ? lots.reduce((a, p) => [a[0] + p.homes[0], a[1] + p.homes[1]], [0, 0]) : null;
      const row = (k, a, b, c) => `<tr><th scope="row">${k}</th><td>${a}</td><td><strong>${b}</strong></td><td class="cmb__d">${c}</td></tr>`;
      const lines = lots.length - 1;
      const gain = fa1 > fa0;
      const stepIn = lots.some((p) => p.stepIn);
      const cover = (site.flags || []).some((x) => /^coverage limit/.test(x)) ? ` The ${Math.round(site.coverMax * 100)}% coverage limit still caps the ground floor.` : "";
      const why = gain
        ? `Joined, the ${lines === 1 ? "lot line" : `${lines} lot lines`} between them (${n0(site.sharedFt)} ft) stop counting as edges, so the setbacks along ${lines === 1 ? "it" : "them"}${stepIn ? ", and the walls that must step in above the side yards," : ""} go.${cover}`
        : "Joining them adds no room here: the zoning allows as much on the lots one by one.";
      const flags = (site.flags || []).filter((x) => !/^coverage limit/.test(x));
      body = `<div class="cmb__seg" role="group" aria-label="Show on the map">
          <button type="button" data-cmb="view" data-view="apart" aria-pressed="${view === "apart"}">Separately</button><button type="button" data-cmb="view" data-view="together" aria-pressed="${view === "together"}">Together</button></div>
        <table class="cmb__t"><thead><tr><th></th><th scope="col">Separately</th><th scope="col">Together</th><th scope="col">Change</th></tr></thead><tbody>
          ${row("Floor area, sq ft", r100(fa0), r100(fa1), pct == null ? "" : pct ? `${pct > 0 ? "+" : "−"}${Math.abs(pct)}%` : "Same")}
          ${hasHomes ? row("Homes that fit", `${n0(h0[0])}–${n0(h0[1])}`, `${n0(site.homes[0])}–${n0(site.homes[1])}`, site.homes[1] === h0[1] && site.homes[0] === h0[0] ? "Same" : `${sign(site.homes[0] - h0[0])} to ${sign(site.homes[1] - h0[1]).replace(/^\+/, "")}`) : ""}
          ${row("Ground floor, sq ft", r100(fp0), r100(site.footprintSqFt), fp0 ? (Math.round((site.footprintSqFt / fp0 - 1) * 100) ? `${site.footprintSqFt > fp0 ? "+" : "−"}${Math.abs(Math.round((site.footprintSqFt / fp0 - 1) * 100))}%` : "Same") : "")}
          ${row("Floors", `About ${fl0}`, `About ${site.floors}`, sign(site.floors - fl0))}
        </tbody></table>
        <p class="cmb__why"><strong>Why it changes.</strong> ${why}</p>
        ${flags.length ? `<ul class="atlas__flags">${flags.map((x) => `<li>${esc(x[0].toUpperCase() + x.slice(1))}.</li>`).join("")}</ul>` : ""}
        ${comboMoneyHtml()}`;
    }
    card.innerHTML = `<button type="button" class="atlas__close" data-cmb="close" aria-label="Close">×</button>
      <p class="kicker">Development Atlas · Combine lots <span class="atlas__est">Beta</span></p>
      <h2 class="atlas__addr">${head}</h2>
      ${sub ? `<p class="atlas__sub">${sub}</p>` : ""}
      ${combo.note ? `<p class="cmb__why" role="status">${esc(combo.note)}</p>` : ""}
      ${chips ? `<ul class="cmb__lots" aria-label="Lots picked">${chips}</ul>` : ""}
      <p class="cmb__tools"><span>${lots.length < 2 ? "Tap a lot next door on the map, or pick one below, to join it." : `Tap a lot next door to add it (up to ${combo.lib.C.MOST}).`}</span>${tools}</p>
      ${next ? `<div class="cmb__next" role="group" aria-label="Lots next door">${next}</div>` : ""}
      ${body}
      <p class="atlas__fine">A what-if, not a claim that these lots are for sale or can be joined. Building across lot lines needs a boundary line adjustment or a lot consolidation from the city; easements, access, and utilities aren’t checked.</p>`;
    if (ok) comboMoney();
    const q = new URLSearchParams(location.search);
    q.delete("lot");
    if (ids.length) {
      const c = lots[0].ringLL[0];
      q.set("lots", ids.join(","));
      q.set("ll", `${c[0].toFixed(6)},${c[1].toFixed(6)}`);
    } else q.delete("lots");
    if (view === "apart") q.set("view", "apart"); else q.delete("view");
    history.replaceState(null, "", `${location.pathname}?${q}`);
  }

  // The money, both ways (step 4): proforma/answer.js runs each lot as its own card opens it, and the joined site, with
  // every property priced once. Worked out after the zoning shows, and kept until the lots or the reader's figures change.
  const usd = (v) => (v < 0 ? "−" : "") + (Math.abs(v) >= 1e6 ? `$${(Math.abs(v) / 1e6).toFixed(1)} million` : `$${n0(Math.abs(v))}`);
  const k1 = (v) => Math.round(v / 1000) * 1000;
  const signUsd = (v) => (Math.round(v / 1000) === 0 ? "Same" : `${v > 0 ? "+" : "−"}${usd(k1(Math.abs(v)))}`);
  const needOf = (r) => (r.need == null ? "" : r.tenure === "rent" ? `$${n0(r.need)} a month` : `${usd(Math.ceil(r.need / 1000) * 1000)} each`);
  const comboKey = () => [combo.ids.join(","), combo.price || 0, combo.join || 0].join("|");

  function comboMoney() {
    if (!window.ProForma || !window.ProForma.joined || !combo || !combo.res || !combo.res.ok) return;
    const key = comboKey();
    if (combo.money && combo.money.key === key) return;
    combo.money = { key, busy: true };
    const lots = combo.ids.map((id) => byId.get(id)), site = combo.res.site;
    setTimeout(() => {   // let the zoning paint first
      window.ProForma.joined(lots, site, { fam: family(site.label), price: combo.price, join: combo.join }).then((r) => {
        if (!combo || !combo.money || combo.money.key !== key) return;
        combo.money = { key, r };
        comboRender();
      }).catch(() => { if (combo && combo.money && combo.money.key === key) { combo.money = { key }; comboRender(); } });
    }, 30);
  }

  function comboMoneyHtml() {
    const m = combo.money;
    if (!m) return "";
    if (m.busy || m.key !== comboKey()) return `<p class="cmb__busy" role="status">Working out the money…</p>`;   // other lots or figures: comboMoney() starts again
    const r = m.r, w = r && r.whole, a = r && r.apart;
    if (!w || !a) return "";
    // Lots nothing fits on by itself: Separately buys them too, so both ways pay for the same lots.
    const nameOf = (id) => esc(lotName(byId.get(id))), list = (xs) => (xs.length > 2 ? `${xs.slice(0, -1).join(", ")}, and ${xs[xs.length - 1]}` : xs.join(" and "));
    const idle = r.parts.map((x, i) => ({ x, id: combo.ids[i] })).filter((q) => !q.x.design), idleCost = idle.reduce((t, q) => t + q.x.cost, 0);
    const idleSay = idle.length ? `No design fits ${list(idle.map((q) => nameOf(q.id)))} ${idle.length > 1 ? "on their own" : "by itself"}. ` : "";
    if (!w.design) return `<h3 class="cmb__h">Does it pencil?</h3>
      <p class="cmb__why">${idle.length === r.parts.length ? "No design fits these lots, one by one or joined" : `${idleSay}No design fits the joined site`}, so there is no money to compare.</p>`;
    const pass = (x) => (x.status === "passes" ? "Yes" : x.status === "conditional" ? "If approved" : "No");
    const row = (k, x, y, c) => `<tr><th scope="row">${k}</th><td>${x}</td><td><strong>${y}</strong></td><td class="cmb__d">${c}</td></tr>`;
    const per0 = a.cost / a.homes, per1 = w.cost / w.homes, pc = Math.round((per1 / per0 - 1) * 100);
    const parts = r.parts.filter((x) => x.design);
    const ten = new Set(parts.map((x) => x.tenure)), needs = parts.map((x) => x.need).filter((x) => x != null);
    const need0 = ten.size === 1 && needs.length === parts.length
      ? (() => { const lo = Math.min(...needs), hi = Math.max(...needs), one = parts[0];
          return lo === hi ? needOf(one) : `${needOf(Object.assign({}, one, { need: lo })).replace(/ (a month|each)$/, "")}–${needOf(Object.assign({}, one, { need: hi }))}`; })()
      : parts.map(needOf).filter(Boolean).join("; ");
    const needC = ten.size === 1 && needs.length === parts.length && Math.min(...needs) === Math.max(...needs) && w.tenure === parts[0].tenure && w.need != null
      ? (Math.round(w.need - needs[0]) ? `${w.need > needs[0] ? "+" : "−"}$${n0(Math.abs(w.tenure === "rent" ? w.need - needs[0] : Math.ceil(w.need / 1000) * 1000 - Math.ceil(needs[0] / 1000) * 1000))}` : "Same") : "";
    const same = ten.size === 1 && parts[0].tenure === w.tenure, bare = (x) => x.replace(/ (a month|each)$/, "").replace(/–\$/, "–");
    const passes0 = a.passes === a.of ? (a.of === 2 ? "Both lots" : `All ${a.of} lots`) : a.passes ? `${a.passes} of ${a.of} lots` : "No";
    const cap = (x) => x[0].toUpperCase() + x.slice(1);
    const gain = w.profit - a.profit;
    const verdict = w.status === "passes" && a.passes < a.of ? `Joined, the lots pencil${a.passes ? " as a whole" : ""}; ${a.passes ? "one by one, not all of them do" : "one by one, none does"}.`
      : w.status !== "passes" && a.passes ? "One by one does better here: joined, the site misses the target."
      : Math.round(gain / 1000) === 0 ? "Joining changes little here."
      : w.profit < 0 && gain > 0 ? `Joined, the loss shrinks by about <strong>${usd(k1(gain))}</strong>, but neither way pencils.`
      : w.status !== "passes" && a.passes === 0 ? `Joining ${gain > 0 ? "earns" : "loses"} about <strong>${usd(k1(Math.abs(gain)))}</strong> ${gain > 0 ? "more" : ""}, but neither way pencils.`.replace(" ,", ",")
      : `Joining earns about <strong>${usd(k1(Math.abs(gain)))}</strong> ${gain > 0 ? "more" : "less"}.`;
    const priceSet = combo.price > 0, joinSet = combo.join > 0;
    return `<h3 class="cmb__h">Does it pencil?</h3>
      <table class="cmb__mt"><thead><tr><th></th><th scope="col">Separately</th><th scope="col">Together</th><th scope="col">Change</th></tr></thead><tbody>
        ${row("Homes", n0(a.homes), n0(w.homes), w.homes === a.homes ? "Same" : `${w.homes > a.homes ? "+" : "−"}${Math.abs(w.homes - a.homes)}`)}
        ${a.homes ? row("Cost per home", usd(Math.round(per0 / 1000) * 1000), usd(Math.round(per1 / 1000) * 1000), pc ? `${pc > 0 ? "+" : "−"}${Math.abs(pc)}%` : "Same") : ""}
        ${need0 && needOf(w) ? (same ? row(w.tenure === "rent" ? "Rent needed, a month" : "Price needed, each", bare(need0), bare(needOf(w)), needC) : row("Rent or price needed", need0, needOf(w), needC)) : ""}
        ${row("Profit", usd(Math.round(a.profit / 1000) * 1000), usd(Math.round(w.profit / 1000) * 1000), signUsd(gain))}
        ${row("Pencils", passes0, pass(w), "")}
      </tbody></table>
      <p class="cmb__why">${verdict}</p>
      ${idle.length ? `<p class="cmb__why cmb__idle">${idleSay}Separately still counts about <strong>${usd(k1(idleCost))}</strong> to buy ${idle.length > 1 ? "them" : "it"}, with nothing built, so both ways pay for the same lots.</p>` : ""}
      ${r.split.length ? `<p class="cmb__why cmb__split">The line for ${list(r.split.map((k) => ({ mfte: "the property tax exemption", qct: "the tax credit bonus", tif: "traffic fees" }[k])))} runs between these lots. Together goes by the middle of the joined site; the city may see it differently.</p>` : ""}
      <p class="cmb__how">Together: ${esc(cap(w.name))}. Separately: ${r.parts.map((x, i) => `${nameOf(combo.ids[i])}, ${x.design ? esc(x.name) : "nothing built"}`).join("; ")}.</p>
      <div class="cmb__in">
        <label>Price for all ${combo.ids.length} lots <span>$<input type="text" inputmode="numeric" data-cmb-in="price" value="${priceSet ? n0(combo.price) : ""}" placeholder="${n0(r.land)}" aria-describedby="cmb-in-note"></span></label>
        <label>Cost to join them <span>$<input type="text" inputmode="numeric" data-cmb-in="join" value="${joinSet ? n0(combo.join) : ""}" placeholder="0" aria-describedby="cmb-in-note"></span></label>
      </div>
      <p class="atlas__fine" id="cmb-in-note">${r.shared.map((g) => `The county records the same ${usd(g.price)} sale in ${g.year} on ${list(g.ids.map(nameOf))}, so it counts once, split between them. `).join("")}${r.guess.length ? `The county gives no land value for ${list(r.guess.map(nameOf))}, so the price there is an estimate from lot size and zone. ` : ""}${r.shared.reduce((t, g) => t + g.ids.length, 0) === r.parts.length ? "That comes to" : `Each ${r.shared.length ? "other " : ""}lot is priced as its own card prices it,`} ${usd(r.land)} for all ${combo.ids.length}${priceSet ? `; together uses your ${usd(combo.price)}` : ""}${joinSet ? `, plus ${usd(combo.join)} to join them` : ""}. Owners often ask more for lots a builder needs to join: enter a price to test that. The cost to join is the survey and the city’s fees for a boundary line adjustment.</p>`;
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
    window.atlasCombo = () => combo;
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    let styled = false, plain = false;
    const fallBack = () => { if (styled || plain) return; plain = true; map.setStyle(plainStyle()); };
    map.on("error", () => { if (!styled) fallBack(); });
    setTimeout(fallBack, 8000);
    map.on("style.load", () => { styled = true; captureBase(); addLayers(); paintBase(); loadTiles(); });
    map.on("moveend", () => { hint(); loadTiles(); loadRoofs(); });
    const clickable = ["atlas-blocks", "atlas-lot"];
    map.on("click", (e) => {
      const hits = map.queryRenderedFeatures(e.point, { layers: clickable.filter((l) => map.getLayer(l)) });
      if (combo) {   // joining lots: a tap adds or removes a lot (the joined site's own outline is never one)
        const hit = hits.find((f) => f.properties.id !== JOINED);
        if (hit) comboToggle(hit.properties.id);
        else pickAt([e.lngLat.lng, e.lngLat.lat]);
        return;
      }
      const hit = hits[0];
      if (hit) select(hit.properties.id); else select(null);
    });
    $("card").addEventListener("click", comboClick);
    $("card").addEventListener("change", (e) => {   // the price for all the lots, and the cost to join them (issue 331, step 4)
      const k = e.target.dataset && e.target.dataset.cmbIn;
      if (!k || !combo) return;
      combo[k] = Number(String(e.target.value).replace(/[^\d.]/g, "")) || 0;
      comboRender();
      $("card").querySelector(`[data-cmb-in="${k}"]`)?.focus();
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
      const many = (q.get("lots") || "").split(",").filter(Boolean);
      if (many.length) { wantLots = { ids: many.slice(0, 12), view: q.get("view") === "apart" ? "apart" : "together" }; wantLot = null; }
      if (map.getSource("lots")) loadTiles();
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
