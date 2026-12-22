// Project, neighborhood, district and developer pages (pages.py, issue #89).
// The pages are complete without this script. It adds:
//   - Share and Copy link (share.js)
//   - the picture box's tabs: photo, satellite (Esri imagery) and Street View,
//     which loads nothing from Google until its tab is opened
//   - live maps in place of the drawn ones: the project ringed with its five
//     nearest neighbors numbered, or an area's outline and every project
// If the map library or the basemap can't load, the drawn map stays.
(function () {
  "use strict";

  const MAPLIBRE = "/vendor/maplibre-gl-4.7.1/maplibre-gl";
  const BASEMAP = "https://tiles.openfreemap.org/styles/positron";
  const SATELLITE_TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
  const SATELLITE_CREDIT = 'Imagery &copy; <a href="https://www.esri.com/" rel="noopener">Esri</a>, Maxar, Earthstar Geographics';
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  // The basemap is drawn light (dark mode inverts the whole canvas), so lines
  // on it take the light theme's colors.
  const lightCss = (name) => {
    const probe = document.createElement("span");
    probe.className = "theme-light";
    probe.hidden = true;
    document.body.appendChild(probe);
    const v = getComputedStyle(probe).getPropertyValue(name).trim();
    probe.remove();
    return v;
  };

  // ---- the map library, loaded once and only when a map needs it --------------
  let loading = null;
  function maplibre() {
    if (window.maplibregl) return Promise.resolve(window.maplibregl);
    return (loading ||= new Promise((resolve, reject) => {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = `${MAPLIBRE}.css`;
      document.head.appendChild(link);
      const s = document.createElement("script");
      s.src = `${MAPLIBRE}.js`;
      s.onload = () => (window.maplibregl ? resolve(window.maplibregl) : reject(new Error("no maplibregl")));
      s.onerror = () => reject(new Error("maplibre didn't load"));
      document.head.appendChild(s);
    }));
  }
  const webgl = () => {
    try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); }
    catch (e) { return false; }
  };

  // ---- Save to My list (issue 445, mylist.js) -----------------------------------
  function wireSave() {
    const b = document.querySelector("[data-save]");
    if (!b || !window.MyList || !MyList.on || !window.Share) return;
    const p = JSON.parse(b.dataset.save);
    const draw = () => {
      const on = MyList.has(p.id);
      b.innerHTML = `${Share.icon("star")}${on ? "Saved" : "Save"}`;
      b.setAttribute("aria-pressed", String(on));
    };
    b.addEventListener("click", () => {
      const on = MyList.toggle(p);
      Share.toast(on === null ? "This browser couldn’t save that." : on ? "Saved. Find it under My list on the map." : "Removed from My list");
      draw();
    });
    window.addEventListener("pageshow", draw);   // back from the map, where it may have changed
    draw();
    b.hidden = false;
  }

  // ---- Share and Copy link ------------------------------------------------------
  function wireShare() {
    const url = (document.querySelector('link[rel="canonical"]') || {}).href || location.href;
    const desc = (document.querySelector('meta[name="description"]') || {}).content || "";
    document.querySelectorAll("[data-share]").forEach((b) => {
      if (!window.Share) return;
      b.hidden = false;
      b.setAttribute("aria-haspopup", "menu");
      b.setAttribute("aria-expanded", "false");
      b.addEventListener("click", () => Share.share(b, { url, title: b.dataset.title, text: `${b.dataset.title}: ${desc}`, copied: b.dataset.title }));
    });
    document.querySelectorAll("[data-copy]").forEach((b) => {
      if (!window.Share) return;
      b.hidden = false;
      b.addEventListener("click", async () => {
        if (await Share.copyText(url)) Share.toast("Link copied");
        else Share.toast(`Copy this link: ${url}`, 8000);
      });
    });
  }

  // ---- the picture box ------------------------------------------------------------
  let satMap = null;
  function pictureBox() {
    const fig = document.querySelector(".spview");
    if (!fig) return;
    const d = fig.dataset;
    const frame = fig.querySelector(".pview__frame");
    const caption = fig.querySelector("figcaption");
    const tabs = [...fig.querySelectorAll("[role=tab]")];
    const show = (view) => {
      if (satMap) { satMap.remove(); satMap = null; }
      fig.dataset.view = view;
      frame.setAttribute("aria-labelledby", `pview-tab-${view}`);
      tabs.forEach((t) => {
        const on = t.dataset.view === view;
        t.setAttribute("aria-selected", String(on));
        t.tabIndex = on ? 0 : -1;
      });
      if (view === "image") {
        frame.innerHTML = window.Share && Share.photo ? Share.photo(d.image, `Rendering of ${d.name}`) : `<img src="${esc(d.image)}" alt="Rendering of ${esc(d.name)}">`;
        caption.textContent = d.credit ? `Image: ${d.credit}` : "";
      } else if (view === "street") {
        const q = new URLSearchParams({ key: d.svKey, pano: d.svPano, heading: d.svHeading || 0, pitch: 5, fov: 80 });
        frame.innerHTML = `<iframe class="pview__street" src="https://www.google.com/maps/embed/v1/streetview?${esc(q.toString())}" title="Google Street View of the site of ${esc(d.name)}" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>`;
        caption.textContent = `Google Street View${d.svWhen || ""}. It may show the site before work began.`;
      } else {
        frame.innerHTML = `<div class="sitemap__map" role="img" aria-label="Satellite view of the site of ${esc(d.name)}"></div>`;
        caption.innerHTML = `Satellite view of the site; the ring marks the map point. ${SATELLITE_CREDIT}`;
        satellite(frame.firstChild, +d.lng, +d.lat, d.stage).catch(() => drop("satellite"));
      }
    };
    // A view that can't be drawn leaves: its tab goes, and the box if nothing is left.
    const drop = (view) => {
      const tab = tabs.find((t) => t.dataset.view === view);
      const i = tabs.indexOf(tab);
      if (i >= 0) { tabs.splice(i, 1); tab.remove(); }
      if (!tabs.length || (tabs.length === 1 && tabs[0].dataset.view === "street")) { fig.remove(); return; }
      if (tabs.length === 1) fig.querySelector(".pview__tabs").hidden = true;
      if (fig.dataset.view === view) show(tabs[0].dataset.view);
    };
    if (tabs.length > 1) fig.querySelector(".pview__tabs").hidden = false;
    tabs.forEach((t) => {
      t.addEventListener("click", () => show(t.dataset.view));
      t.addEventListener("keydown", (ev) => {
        const i = tabs.indexOf(t);
        const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[ev.key];
        if (to === undefined) return;
        ev.preventDefault();
        const next = tabs[(to + tabs.length) % tabs.length];
        next.focus();
        show(next.dataset.view);
      });
    });
    if (fig.dataset.view === "satellite") {
      if (!webgl()) { fig.remove(); return; }
      fig.hidden = false;
      show("satellite");
    }
  }

  async function satellite(box, lng, lat, stage) {
    if (!webgl()) throw new Error("no WebGL");
    const ml = await maplibre();
    satMap = new ml.Map({
      container: box,
      style: {
        version: 8,
        sources: { sat: { type: "raster", tiles: [SATELLITE_TILES], tileSize: 256, maxzoom: 19 } },
        layers: [{ id: "paper", type: "background", paint: { "background-color": css("--map-bg") } },
                 { id: "sat", type: "raster", source: "sat" }],
      },
      center: [lng, lat], zoom: 17.6, interactive: false, attributionControl: false, fadeDuration: 0,
    });
    const ring = document.createElement("div");
    ring.className = "sitemap__pin";
    ring.style.setProperty("--stage", `var(--stage-${stage})`);
    new ml.Marker({ element: ring }).setLngLat([lng, lat]).addTo(satMap);
    ring.removeAttribute("aria-label");
    ring.setAttribute("aria-hidden", "true");
  }

  // ---- live maps ----------------------------------------------------------------------
  function boundsOf(coords) {
    const xs = coords.map((c) => c[0]), ys = coords.map((c) => c[1]);
    return [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]];
  }
  function ringsOf(g) {
    if (!g) return [];
    return g.type === "Polygon" ? g.coordinates : g.type === "MultiPolygon" ? g.coordinates.flat() : [];
  }

  async function liveMap(box, data) {
    if (!webgl()) return;
    const ml = await maplibre();
    const dots = data.kind === "near" ? [...data.dots, data.me] : data.dots;
    const coords = dots.map((d) => [d.lng, d.lat]).concat(ringsOf(data.outline).flat());
    if (!coords.length) return;
    const holder = document.createElement("div");
    holder.className = "smap__live";
    holder.setAttribute("aria-hidden", "true");   // the drawn map below keeps its label; the list is the text version
    box.appendChild(holder);
    const map = new ml.Map({
      container: holder, style: BASEMAP, bounds: boundsOf(coords),
      fitBoundsOptions: { padding: 36, maxZoom: 16 }, attributionControl: { compact: true },
      cooperativeGestures: true, dragRotate: false, pitchWithRotate: false, fadeDuration: 0,
    });
    map.touchZoomRotate.disableRotation();
    map.addControl(new ml.NavigationControl({ showCompass: false }), "top-right");
    // Hidden from screen readers (the list is its text version), so its canvas,
    // zoom buttons and credit link stay out of the Tab order too (issue 247).
    const unfocus = () => holder.querySelectorAll("a, button, canvas, [tabindex]").forEach((n) => { n.tabIndex = -1; });
    map.on("load", unfocus);
    map.on("idle", unfocus);
    let shown = false;
    const giveUp = setTimeout(() => { if (!shown) { map.remove(); holder.remove(); } }, 9000);
    map.on("error", (ev) => { if (!shown && /style|source/i.test(String(ev && ev.error && ev.error.message))) { clearTimeout(giveUp); map.remove(); holder.remove(); } });
    map.on("load", () => {
      if (data.outline) {
        map.addSource("area", { type: "geojson", data: { type: "Feature", properties: {}, geometry: data.outline } });
        map.addLayer({ id: "area-fill", type: "fill", source: "area", paint: { "fill-color": lightCss("--ink"), "fill-opacity": 0.05 } });
        map.addLayer({ id: "area-line", type: "line", source: "area", paint: { "line-color": lightCss("--ink"), "line-width": 1.5 } });
      }
      const marker = (d, me) => {
        const a = document.createElement("a");
        a.href = `/p/${encodeURIComponent(d.id)}/`;
        a.className = `mdot${me ? " mdot--me" : ""}`;
        a.tabIndex = -1;
        a.title = d.name;
        a.style.setProperty("--stage", d.c || `var(--stage-${d.s})`);   // the project's own color (issue 194)
        if (data.kind === "area") {
          const size = Math.round(24 + Math.min(14, Math.sqrt(d.u || 1) * 1.4));
          a.style.width = a.style.height = `${size}px`;
        }
        if (d.n) a.textContent = d.n;
        new ml.Marker({ element: a }).setLngLat([d.lng, d.lat]).addTo(map);
        a.removeAttribute("aria-label");
        a.setAttribute("aria-hidden", "true");
      };
      // Biggest first, so small projects sit on top and stay clickable.
      [...data.dots].sort((a, b) => (b.u || 0) - (a.u || 0)).forEach((d) => marker(d, false));
      if (data.me) marker(data.me, true);
      shown = true;
      clearTimeout(giveUp);
      const svg = box.querySelector(".smap__svg");
      if (svg) svg.style.visibility = "hidden";
    });
  }

  function maps() {
    const el = document.getElementById("page-data");
    const box = document.querySelector(".smap[data-map]");
    if (!el || !box) return;
    let data;
    try { data = JSON.parse(el.textContent); } catch (e) { return; }
    const go = () => liveMap(box, data).catch((err) => console.warn(err));
    // Start the map when it's near the screen, so a phone reading the top of
    // a project doesn't download the map library first.
    if ("IntersectionObserver" in window) {
      const io = new IntersectionObserver((entries) => {
        if (entries.some((x) => x.isIntersecting)) { io.disconnect(); go(); }
      }, { rootMargin: "300px" });
      io.observe(box);
    } else go();
  }

  // The pinned section links (issue 164): the section being read is marked.
  function sectionNav() {
    const links = [...document.querySelectorAll(".psnav a")];
    if (!links.length || !("IntersectionObserver" in window)) return;
    const seen = new Set();
    let held = 0;   // after a click, the clicked link stays marked while the page scrolls there
    const set = (cur) => {
      links.forEach((a) => (a === cur ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current")));
      // Keep the marked link in view inside the row (never scrolls the page).
      const row = cur && cur.closest("ul");
      if (row && (cur.offsetLeft < row.scrollLeft || cur.offsetLeft + cur.offsetWidth > row.scrollLeft + row.clientWidth)) {
        row.scrollLeft = cur.offsetLeft - 8;
      }
    };
    const mark = () => {
      if (Date.now() < held) return;
      const atEnd = innerHeight + scrollY >= document.documentElement.scrollHeight - 2;
      const visible = links.filter((a) => seen.has(a.hash.slice(1)));
      set(atEnd ? visible[visible.length - 1] : visible[0]);
    };
    links.forEach((a) => a.addEventListener("click", () => { set(a); held = Date.now() + 900; }));
    const io = new IntersectionObserver((entries) => {
      entries.forEach((en) => (en.isIntersecting ? seen.add(en.target.id) : seen.delete(en.target.id)));
      mark();
    }, { rootMargin: "-60px 0px -55% 0px" });
    links.forEach((a) => { const s = document.getElementById(a.hash.slice(1)); if (s) io.observe(s); });
    addEventListener("scroll", () => { if (Date.now() >= held) mark(); }, { passive: true });
  }

  // Print (issue 235): a Print button, and ?print (the map panel's print
  // icon opens the page that way) prints as soon as the page has settled.
  // The foot gets the page's address and the day it was printed.
  function printing() {
    const url = (document.querySelector('link[rel="canonical"]') || {}).href || location.href.split("?")[0];
    const main = document.querySelector(".spage__main") || document.querySelector("main");
    addEventListener("beforeprint", () => {
      document.querySelectorAll(".ptable__all").forEach((d) => (d.open = true));   // every permit, folded or not
      if (!main) return;
      let line = document.querySelector(".printline");
      if (!line) {
        line = document.createElement("p"); line.className = "printline";
        const foot = document.querySelector("footer.colophon");
        foot ? foot.before(line) : main.appendChild(line);
      }
      const d = new Date();
      const mon = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."][d.getMonth()];
      line.textContent = `Printed ${mon} ${d.getDate()}, ${d.getFullYear()}, from ${url.replace(/^https?:\/\//, "")}`;
    });
    document.querySelectorAll("[data-print]").forEach((b) => {
      if (typeof window.print !== "function") return;
      b.hidden = false;
      b.addEventListener("click", () => window.print());
    });
    if (new URLSearchParams(location.search).has("print")) {
      history.replaceState(null, "", location.pathname + location.hash);
      addEventListener("load", () => setTimeout(() => window.print(), 600), { once: true });
    }
  }

  function start() {
    wireSave(); wireShare(); pictureBox(); maps(); sectionNav(); printing();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
