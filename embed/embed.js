// Embeds (issue 335): the pipeline counter (/embed/counter/) and the project
// card (/embed/project/), drawn from the public data in /open-data/v1/, the
// same snapshot the site's numbers come from. No tracking, no map library,
// nothing from other sites. Every word from the data goes in as text, never
// as HTML, and every parameter is checked against the data before use.
//
//   /embed/counter/                    Spokane's permit pipeline
//   /embed/counter/?area=n/hillyard    one neighborhood council (or d/1, a district)
//   /embed/project/?id=<project id>    one project
//   &theme=light|dark                  instead of following the reader's device
(function () {
  "use strict";
  const DATA = "/open-data/v1/";
  const STALE_DAYS = 3;
  const ID = /^[A-Za-z0-9._-]{1,80}$/;
  const AREA = /^(n\/[a-z0-9-]{1,60}|d\/[0-9]{1,2})$/;
  const PIPELINE = ["applied", "approved", "construction"];
  const MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const box = document.getElementById("embed");
  const kind = document.body.dataset.embed;
  const q = new URLSearchParams(location.search);
  const site = location.origin + "/";

  const theme = q.get("theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;

  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "style") Object.assign(e.style, v);
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) e.append(k);
    return e;
  }
  const comma = (n) => Number(n).toLocaleString("en-US");
  // Only links back to this site, or the city's own pages, are drawn.
  const safe = (u) => (typeof u === "string" && /^https:\/\/[^\s<>"']+$/.test(u) ? u : null);
  function link(href, text, cls) {
    return el("a", { href: safe(href) || site, target: "_blank", rel: "noopener", class: cls }, text);
  }

  function day(iso) {
    // A date (YYYY-MM-DD) as the site writes it: "Dec. 20, 2026".
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
    return m ? `${MONTHS[+m[2] - 1]} ${+m[3]}, ${m[1]}` : "";
  }
  function pacific(iso) {
    // The build time (UTC) as a Pacific date, YYYY-MM-DD.
    const t = new Date(iso);
    if (isNaN(t)) return "";
    return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit", day: "2-digit" }).format(t);
  }

  async function get(name, fresh) {
    const res = await fetch(DATA + name, fresh ? { cache: "reload" } : {});
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`${name}: ${res.status}`);
    return res.json();
  }
  // Files from one snapshot. Caught mid-refresh, ask again for fresh copies.
  async function load(names) {
    for (const fresh of [false, true]) {
      const got = await Promise.all(names.map((n) => get(n, fresh)));
      const snaps = new Set(got.filter(Boolean).map((x) => x.snapshot));
      if (snaps.size <= 1 || fresh) return got;
    }
  }

  function foot(manifest, href, text) {
    const built = pacific(manifest && manifest.generated);
    const old = built && (Date.now() - Date.parse(built + "T12:00:00-08:00")) / 864e5 > STALE_DAYS;
    const credit = el("span", { class: old ? "stale" : null },
      "Spokane in Progress" + (built ? ` · ${old ? "Last updated " : ""}${day(built)}` : ""));
    return el("div", { class: "foot" }, credit, link(href, text));
  }

  function color(stages, code) {
    // The stage's color from brand.css, through stages.js.
    const s = stages.find((x) => x.code === code);
    if (!s || !window.Stages) return "var(--muted)";
    const stalled = window.Stages.stalled.find((k) => k.key === code);
    return stalled ? stalled.css : (window.Stages.list[s.step] || {}).css || "var(--muted)";
  }

  function notice(title, text, href, more) {
    show(el("div", { class: "w" }, el("p", { class: "kick" }, title), el("p", { class: "lede" }, text),
      el("div", { class: "foot" }, el("span", {}, "Spokane in Progress"), link(href || site, more || "Browse the map"))));
  }

  function show(node) {
    box.replaceChildren(node);
    box.removeAttribute("aria-busy");
    tellHeight();
  }

  // An optional courtesy for host pages that want to size the frame to fit.
  function tellHeight() {
    if (window.parent === window) return;
    const h = Math.ceil(document.documentElement.getBoundingClientRect().height);
    window.parent.postMessage({ type: "spokane-in-progress-embed", height: h }, "*");
  }
  window.addEventListener("resize", tellHeight);

  // ---- the pipeline counter -------------------------------------------------
  async function counter() {
    const area = q.get("area");
    if (area !== null && !AREA.test(area)) return notice("Area not found", "That neighborhood or district isn’t one Spokane in Progress tracks.");
    const [manifest, summary, areas] = await load(["manifest.json", "summary.json"].concat(area ? ["areas.json"] : []));
    let by = summary.byStage, place = "Spokane", title = "Spokane housing pipeline", href = site;
    if (area) {
      const a = ((areas && areas.areas) || []).find((x) => x.id === area);
      if (!a) return notice("Area not found", "That neighborhood or district isn’t one Spokane in Progress tracks.");
      by = a.byStage;
      place = a.name;
      title = a.kind === "councilDistrict" ? `Council ${a.name}` : a.name;
      href = a.url;
    }
    const total = PIPELINE.reduce((n, c) => n + by[c].homes, 0);
    const label = (c) => (summary.stages.find((s) => s.code === c) || {}).label || c;
    const segs = PIPELINE.filter((c) => by[c].homes).map((c) =>
      el("span", { style: { flex: String(by[c].homes), background: color(summary.stages, c) } }));
    const key = PIPELINE.map((c) => el("li", {}, el("i", { style: { background: color(summary.stages, c) } }), `${label(c)} `, el("b", {}, comma(by[c].homes))));
    const words = `${comma(total)} ${total === 1 ? "home is" : "homes are"} working ${total === 1 ? "its" : "their"} way through ${place}’s permits`;
    show(el("div", { class: "w", role: "group", "aria-label": words },
      el("p", { class: "kick" }, title),
      el("p", { class: "big" }, comma(total)),
      el("p", { class: "lede" }, `${total === 1 ? "home is" : "homes are"} working ${total === 1 ? "its" : "their"} way through ${place}’s permits`),
      segs.length ? el("div", { class: "bar", "aria-hidden": "true" }, segs) : null,
      el("ul", { class: "key", "aria-label": "By stage" }, key),
      foot(manifest, href, "See the map")));
  }

  // ---- the project card -----------------------------------------------------
  async function project(id, hops) {
    if (!id || !ID.test(id)) return notice("No project chosen", "This embed needs a project. Copy it from the project’s page on Spokane in Progress.");
    const [manifest, summary, file] = await load(["manifest.json", "summary.json", `projects/${id}.json`]);
    if (!file) {
      const ids = await get("ids.json");
      const to = ids && ids.moved && ids.moved[id];
      if (to && hops < 2 && ID.test(to)) return project(to, hops + 1);
      return notice("Project no longer tracked", "This project isn’t on Spokane in Progress any more. It may have been merged with another or withdrawn.");
    }
    const p = file.project;
    let hood = null;
    if (p.neighborhoodCouncil) {
      const areas = await get("areas.json");
      const a = ((areas && areas.areas) || []).find((x) => x.id === p.neighborhoodCouncil);
      hood = a ? a.name : null;
    }
    const stages = summary.stages;
    const stage = stages.find((s) => s.code === p.stage.code) || { step: 0 };
    const steps = stages.filter((s) => !/^stalled/.test(s.code));
    const facts = [["Homes", p.units, true], ["Stories", p.stories], ["Type", p.buildingType]].filter((f) => f[1] !== null && f[1] !== undefined);
    const tidied = p.descriptionTidiedByAI && p.description && p.cityDescription;
    show(el("article", { class: "w", "aria-label": p.name },
      el("span", { class: "chip", style: { background: color(stages, p.stage.code) } }, p.stage.label),
      el("h2", { class: "name" }, link(p.url, p.name)),
      el("p", { class: "sub" }, [p.address, hood].filter(Boolean).join(" · ")),
      facts.length ? el("dl", { class: "facts" }, facts.map(([k, v, bold]) =>
        el("div", {}, el("dt", {}, k), el("dd", {}, bold ? el("b", {}, comma(v)) : String(v))))) : null,
      p.description ? el("p", { class: "desc" }, p.description) : null,
      tidied ? el("details", { class: "ai" },
        el("summary", {}, "✦ Tidied by AI"),
        el("p", {}, "An open-source AI model rewrote the city’s permit description in plain English. Automatic checks made sure it kept every number and added none."),
        el("p", {}, el("span", {}, "The city’s text: "), p.cityDescription)) : null,
      el("div", { class: "track", "aria-hidden": "true" }, steps.map((s) =>
        el("span", { style: s.step <= stage.step ? { background: color(stages, p.stage.code) } : {} }))),
      el("ol", { class: "steps", "aria-label": "Progress" }, steps.map((s) =>
        el("li", { "aria-current": s.step === stage.step ? "step" : null }, s.short))),
      p.firstFiled ? el("p", { class: "sub", style: { margin: "8px 0 0" } }, `First permit filed ${day(p.firstFiled)}`) : null,
      foot(manifest, p.url, "Full project")));
  }

  const run = kind === "project" ? project(q.get("id"), 0) : counter();
  run.catch(() => notice("Couldn’t load", "Spokane in Progress didn’t answer just now. Try again in a minute.", site, "Go to the site"));
})();
