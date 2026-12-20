// Spokane in Progress — Build your own chart (charts/, issue 217, phase 1).
//
// A reader picks what to count, what to break it down and split it by, filters
// and a chart type; chartdata.js does the counting. Every chart is one SVG,
// drawn from the same numbers on the page and in the downloads: on the page at
// the width of its box, in an image or SVG at 1200 wide with the headline,
// note, the locked lines and the site's name around it (frame).
//
// The locked lines (projects with no unit count, houses left out, small
// numbers, the source) come from the engine and can't be edited or removed;
// the reader owns the headline, the subtitle and the note. Every setting,
// edited text included, lives in the address, so a link brings back the chart.
//
// The same file draws the embeds (issue 335) other sites show in an iframe:
// /embed/chart/?<the same settings> is any chart from here, without the
// controls; /embed/map/ is homes in the pipeline per 1,000 households by
// neighborhood council (or ?by=district), with the list beside it.
(function () {
  "use strict";

  const CD = window.ChartData;
  const V = CD.VARIABLES, M = CD.MEASURES;
  const $ = (sel) => document.querySelector(sel);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n, dp = 0) => Number(n).toLocaleString("en-US", { maximumFractionDigits: dp });
  const plural = (n, one, many) => `${fmt(n)} ${n === 1 ? one : many}`;
  const AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const apDate = (d) => `${AP_MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
  const isoDate = (s) => (/^\d{4}-\d{2}-\d{2}$/.test(s || "") ? s : "");
  // "chart" or "map" inside an embed (embed/chart/, embed/map/), "" on the builder.
  const EMBED = ["chart", "map"].includes(document.body.dataset.embed) ? document.body.dataset.embed : "";
  const PIPELINE = ["Applied", "Approved", "Under Construction"];   // the counter's pipeline (embed/embed.js)
  const STALE_DAYS = 3;

  let PROJECTS = [], HOMES = [], BUILT = null;
  // The map (phase 3): neighborhood and district outlines, and households per
  // area from layers/meta.json (ACS, shared out from tracts by land area).
  let GEO = null, HH = null;

  // Series colors for splits other than stage: --cat-1 to --cat-7 in brand.css
  // (brand/brand.json), in a fixed order, checked for color-vision separation
  // in light and dark. Seven at most; the rest fold into "Other". Stages keep their own.
  const MAX_COLORS = 7;
  const COLOR_NAMES = ["ink", "ink-2", "muted", "rule", "other", "paper", "chart", "accent", "surface",
    "paper-2", "layer-seq-1", "layer-seq-2", "layer-seq-3", "layer-seq-4", "layer-seq-5", ...CD.STAGE_ORDER.map((_s, i) => `stage-${i}`), "stalled-explore",
    ...[1, 2, 3, 4, 5, 6, 7].map((i) => `cat-${i}`)];
  function colors(light) {
    const css = getComputedStyle(document.documentElement);
    const got = light && window.Theme ? Theme.light(COLOR_NAMES) : Object.fromEntries(COLOR_NAMES.map((n) => [n, css.getPropertyValue(`--${n}`).trim()]));
    return {
      ink: got.ink, ink2: got["ink-2"], paper2: got["paper-2"], muted: got.muted, rule: got.rule, other: got.other, paper: got.paper,
      chart: got.chart, accent: got.accent, surface: got.surface,
      seq: [1, 2, 3, 4, 5].map((i) => got[`layer-seq-${i}`]),
      // By the stage variable's keys (CD.STAGE_KEYS): the two kinds of Stalled
      // take their own colors, as on the map (issue 194).
      stage: CD.STAGE_KEYS.map((k) => {
        const kind = Stages.stalled.find((x) => x.key === k);
        if (kind) return kind.from === "Pre-Application" ? got["stalled-explore"] : got[`stage-${CD.STAGE_ORDER.indexOf("Stalled")}`];
        return got[`stage-${CD.STAGE_ORDER.indexOf(k)}`];
      }),
      cat: [1, 2, 3, 4, 5, 6, 7].map((i) => got[`cat-${i}`]),
    };
  }

  // ---- settings, in the address ------------------------------------------------

  const DEFAULTS = { by: "hood", split: "stage", m: "homes", type: "", n: "10", sort: "", run: "each",
    houses: true, stalled: true, from: "", to: "", filters: {}, h: "", d: "", note: "" };
  let S = null;

  function readState() {
    const q = new URLSearchParams(location.search);
    const s = JSON.parse(JSON.stringify(DEFAULTS));
    if (V[q.get("by")]) s.by = q.get("by");
    const split = q.get("split");
    if (split === "none") s.split = null;
    else if (V[split]) s.split = split;
    if (s.split === s.by) s.split = null;
    if (M[q.get("m")]) s.m = q.get("m");
    if (CD.TYPES.includes(q.get("type"))) s.type = q.get("type");
    if (["10", "25", "all"].includes(q.get("n"))) s.n = q.get("n");
    if (["natural", "value", "label"].includes(q.get("sort"))) s.sort = q.get("sort");
    if (q.get("run") === "total") s.run = "total";
    if (q.get("houses") === "0") s.houses = false;
    if (q.get("stalled") === "hide") s.stalled = false;
    s.from = isoDate(q.get("from"));
    s.to = isoDate(q.get("to"));
    for (const k of Object.keys(V)) {
      const keep = q.getAll(`f_${k}`).filter(Boolean);
      if (keep.length) s.filters[k] = keep;
    }
    // Old links filtered on one Stalled; it's two now (issue 247 part B).
    if (s.filters.stage && s.filters.stage.includes("Stalled")) {
      s.filters.stage = [...new Set(s.filters.stage.flatMap((x) => (x === "Stalled" ? Stages.stalled.map((k) => k.key) : [x])))];
    }
    s.h = (q.get("h") || "").slice(0, 200);
    s.d = (q.get("d") || "").slice(0, 300);
    s.note = (q.get("note") || "").slice(0, 400);
    if (EMBED === "map") {
      // One fixed question: homes in the pipeline per 1,000 households, by area.
      const by = q.get("by") === "district" ? "district" : "hood";
      return { ...JSON.parse(JSON.stringify(DEFAULTS)), by, split: null, type: "map", n: "all", filters: { stage: [...PIPELINE] } };
    }
    return s;
  }

  function query() {
    const q = new URLSearchParams();
    if (S.by !== DEFAULTS.by) q.set("by", S.by);
    if (S.split !== DEFAULTS.split) q.set("split", S.split || "none");
    if (S.m !== DEFAULTS.m) q.set("m", S.m);
    if (S.type) q.set("type", S.type);
    if (S.n !== DEFAULTS.n) q.set("n", S.n);
    if (S.sort) q.set("sort", S.sort);
    if (S.run !== DEFAULTS.run) q.set("run", S.run);
    if (!S.houses) q.set("houses", "0");
    if (!S.stalled) q.set("stalled", "hide");
    if (S.from) q.set("from", S.from);
    if (S.to) q.set("to", S.to);
    for (const [k, keep] of Object.entries(S.filters)) keep.forEach((x) => q.append(`f_${k}`, x));
    if (S.h) q.set("h", S.h);
    if (S.d) q.set("d", S.d);
    if (S.note) q.set("note", S.note);
    const s = q.toString();
    return s ? `?${s}` : "";
  }

  function saveState() {
    history.replaceState(null, "", `${location.pathname}${query()}`);
    $("#link").value = location.href;
    $("#embed-code").value = embedCode();
  }

  // The iframe snippet for this chart (issue 335): the same settings, at the
  // height it draws now plus room for its footer.
  function embedCode() {
    const fig = $("#figure");
    const h = Math.max(320, Math.ceil(((fig ? fig.offsetHeight : 480) + 60) / 10) * 10);
    const title = $("#hed").textContent.trim() || "Chart";
    return `<iframe src="${location.origin}/embed/chart/${query()}" title="${esc(title)}" width="100%" height="${h}" style="border:0" loading="lazy"></iframe>`;
  }

  // ---- counting -------------------------------------------------------------------

  const ranked = () => !V[S.by].order && !V[S.by].time;   // only these get Top 10 / 25 / All

  // Hide stalled (as on Stats): the projects and houses the chart counts.
  function counted() {
    if (S.stalled) return [PROJECTS, HOMES];
    return [PROJECTS.filter((p) => p.status !== "Stalled"), HOMES.filter((h) => h.stage !== "Stalled")];
  }

  function compute() {
    const opts = { by: S.by, split: S.split, measure: S.m, filters: S.filters, from: S.from, to: S.to, houses: S.houses };
    if (S.sort && !(S.sort === "natural" && ranked())) opts.sort = S.sort;
    if (ranked() && S.n !== "all" && S.type !== "map") opts.limit = +S.n;
    const [projects, homes] = counted();
    const res = CD.crosstab(projects, homes, opts);
    res.all = ranked() ? CD.crosstab(projects, homes, { ...opts, limit: 0 }).rows.filter((r) => !r.unknown).length : res.rows.length;
    res.stalledOut = S.stalled ? 0 : PROJECTS.length - projects.length;
    return res;
  }

  function fitsNow(type, res) {
    if (type === "map" && !(GEO && HH)) return { ok: false, why: "The neighborhood and district outlines haven’t loaded." };
    return CD.fits(type, res);
  }
  function chartType(res) {
    if (S.type && fitsNow(S.type, res).ok) return S.type;
    return CD.suggest(res);
  }

  const additive = (res) => M[res.measure].kind !== "median";
  const stackable = (res) => !!res.split && additive(res) && !V[res.split].multi;

  // Series for the split: at most seven colors, the rest folded into "Other".
  // A series' color follows its key, never its rank, where the variable has an order.
  function series(res, c, fold) {
    const v = V[res.split];
    let cols = res.cols.map((col) => ({ ...col }));
    let folded = [];
    const named = cols.filter((x) => !x.unknown);
    if (fold && named.length > MAX_COLORS) {
      const total = (key) => res.rows.reduce((s, r) => s + (r.cells.find((x) => x.key === key)?.value || 0), 0);
      const keep = new Set([...named].sort((a, b) => total(b.key) - total(a.key)).slice(0, MAX_COLORS - 1).map((x) => x.key));
      folded = named.filter((x) => !keep.has(x.key)).map((x) => x.key);
      cols = cols.filter((x) => keep.has(x.key) || x.unknown);
      cols.splice(cols.findIndex((x) => x.unknown) < 0 ? cols.length : cols.findIndex((x) => x.unknown), 0, { key: "__other", label: "Other", other: true });
    }
    cols.forEach((col, i) => {
      if (col.unknown) col.color = c.rule;
      else if (col.other) col.color = c.other;
      else if (res.split === "stage") col.color = c.stage[CD.STAGE_KEYS.indexOf(col.key)] || c.other;
      else if (v.order && v.order.includes(col.key)) col.color = c.cat[v.order.indexOf(col.key) % MAX_COLORS];
      else col.color = c.cat[i % MAX_COLORS];
    });
    const cellsOf = (row) => cols.map((col) => {
      if (!col.other) return { ...(row.cells.find((x) => x.key === col.key) || { value: 0, n: 0 }), color: col.color, label: col.label, key: col.key };
      const parts = row.cells.filter((x) => folded.includes(x.key));
      return { key: "__other", label: "Other", color: col.color, value: parts.reduce((s, x) => s + (x.value || 0), 0), n: parts.reduce((s, x) => s + x.n, 0) };
    });
    return { cols, cellsOf, folded: folded.length };
  }

  // One color per row, for bars and the waffle: stages by stage, the rest teal or in order.
  function rowColor(res, row, c, i, many) {
    if (row.unknown) return c.rule;
    if (res.by === "stage") return c.stage[CD.STAGE_KEYS.indexOf(row.key)] || c.other;
    if (!many) return c.chart;
    const v = V[res.by];
    return v.order && v.order.includes(row.key) ? c.cat[v.order.indexOf(row.key) % MAX_COLORS] : c.cat[i % MAX_COLORS];
  }

  // ---- words -------------------------------------------------------------------------

  const unitOf = (m) => ({ homes: ["home", "homes"], projects: ["project", "projects"] }[m] || null);
  const dpOf = (m) => (m === "medianDensity" ? 1 : M[m].kind === "median" ? 1 : 0);
  const valueText = (v, m) => (v == null ? "–" : fmt(v, dpOf(m)));

  // What the chart measures: "Homes by neighborhood and stage".
  function measured() {
    const m = { homes: "Homes", projects: "Projects", medianHomes: "Median homes per project", medianStories: "Median stories", medianDensity: "Median homes per acre" }[S.m];
    const by = V[S.by].label.toLowerCase(), split = S.split ? V[S.split].label.toLowerCase() : "";
    const run = V[S.by].time && S.run === "total" && additive({ measure: S.m }) ? "Running total of " + m.toLowerCase() : m;
    if (TYPE_NOW === "map" && additive({ measure: S.m })) return `${m} per 1,000 households, by ${by}`;
    return `${run} by ${by}${split ? ` and ${split}` : ""}`;
  }

  // The suggested headline states the finding (house style, claude/style-guide.md);
  // the subtitle says what's measured. With no clear finding (a tie, a blocked
  // median, a single bar), the headline names what's measured instead.
  function finding(res) {
    if (!res || res.blocked) return "";
    const m = M[res.measure], noun = unitOf(res.measure);
    const rows = res.rows.filter((r) => !r.unknown && r.value != null);
    if (rows.length < 2) return "";
    const byValue = (xs) => [...xs].sort((a, b) => b.value - a.value);
    if (V[res.by].time) {
      if (m.kind === "median") return "";
      if (S.run === "total") return `${plural(rows.reduce((t, r) => t + r.value, 0), noun[0], noun[1])} filed since ${rows[0].label}`;
      const top = byValue(rows);
      return top[0].value === top[1].value ? "" : `Filings peaked in ${top[0].label}, at ${plural(top[0].value, noun[0], noun[1])}`;
    }
    if (TYPE_NOW === "map" && additive(res)) {
      // Areas with few households don't lead: one project swings their rate.
      const rated = rows.map((r) => ({ ...r, rate: rateOf(res, r) })).filter((r) => r.rate != null && hhOf(res, r.key) >= SMALL_HH).sort((a, b) => b.rate - a.rate);
      if (rated.length < 2 || rated[0].rate === rated[1].rate) return "";
      return `${rated[0].label} leads, with ${rateText(rated[0].rate)} ${noun[1]} per 1,000 households`;
    }
    const pool = V[res.by].multi ? rows.filter((r) => !/^None/.test(r.key)) : rows;
    const top = byValue(pool);
    if (!top.length || (top[1] && top[0].value === top[1].value)) return "";
    const lead = top[0];
    if (m.kind === "median") {
      const [what, unit] = { medianHomes: ["the largest projects", "homes"], medianStories: ["the tallest projects", "stories"], medianDensity: ["the densest projects", "homes per acre"] }[res.measure];
      return `${lead.label} has ${what}, at a median of ${fmt(lead.value, dpOf(res.measure))} ${unit}`;
    }
    if (V[res.by].multi) return `${lead.label} leads, with ${plural(lead.value, noun[0], noun[1])}`;
    const share = res.total.value ? Math.round((100 * lead.value) / res.total.value) : 0;
    if (res.by === "stage") return `${share}% of the ${noun[1]} are ${CD.STAGE_ORDER.includes(lead.key) ? Stages.phrase(lead.key) : lead.label.toLowerCase()}`;
    return `${lead.label} leads, with ${share}% of the ${noun[1]}`;
  }
  const suggestedHed = (res) => finding(res) || measured();

  function listWords(xs) {
    return xs.length <= 2 ? xs.join(" and ") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
  }

  function suggestedSub(res) {
    const parts = [];
    if (finding(res)) parts.push(measured());
    for (const [k, keep] of Object.entries(S.filters)) {
      const names = keep.map((x) => labelOf(k, x));
      parts.push(k === "stage" ? listWords(names) : `${V[k].label}: ${names.length > 3 ? `${names.length} picked` : listWords(names)}`);
    }
    if (S.from || S.to) {
      const d = (s) => apDate(new Date(`${s}T12:00:00`));
      parts.push(S.from && S.to ? `Filed ${d(S.from)} to ${d(S.to)}` : S.from ? `Filed since ${d(S.from)}` : `Filed by ${d(S.to)}`);
    }
    if (ranked() && S.n !== "all" && TYPE_NOW !== "map" && res.all > +S.n) parts.push(`Top ${S.n} of ${fmt(res.all)} ${V[S.by].label.toLowerCase()}s`);
    if (!S.stalled) parts.push(`${Stages.label("Stalled")} projects left out`);
    else if (parts.length < 2 && !Object.keys(S.filters).length && !S.from && !S.to) parts.push(S.m === "homes" && S.houses ? "Every tracked project, plus houses and ADUs built one at a time" : "Every tracked project");
    return parts.join(" · ");
  }

  function labelOf(k, key) {
    if (key === CD.UNKNOWN) return V[k].unknownName || "Not known";
    return V[k].name ? V[k].name(key) : key;
  }

  // The locked lines: what the engine says must travel with the chart.
  function lockedLines(res, extra) {
    const out = [];
    const n = res.notes, m = M[res.measure];
    if (m.kind === "median") out.push(`Medians count the ${plural(n.projects - n.noValue, "project", "projects")} with a value (${Math.round(100 * res.coverage)}%). Houses and ADUs built one at a time aren’t projects, so they’re left out.`);
    else if (res.measure === "homes" && n.noValue) out.push(`Not shown: ${plural(n.noValue, "project", "projects")} with no home count yet. Counts are a floor.`);
    if (n.housesLeftOut) out.push(`Not included: ${plural(n.housesLeftOut, "house or ADU", "houses and ADUs")} built one at a time, since ${[res.by, res.split, ...Object.keys(S.filters)].filter((k) => k && !V[k].house).map((k) => V[k].label.toLowerCase())[0] || "that"} isn’t known for them.`);
    else if (n.houses) out.push(`Includes ${plural(n.houses, "house or ADU", "houses and ADUs")} built one at a time.`);
    if (res.stalledOut) out.push(`Leaves out ${plural(res.stalledOut, `${Stages.phrase("Stalled")} project`, `${Stages.phrase("Stalled")} projects`)}.`);
    if (n.multi) {
      const k = V[res.by].multi ? res.by : res.split;
      out.push(`A project can count in more than one ${V[k].label.toLowerCase()}, so these add up to more than the total.`);
    }
    if (extra.folded) out.push(`“Other” combines the ${fmt(extra.folded)} smaller ${V[res.split].label.toLowerCase()} groups.`);
    if (extra.noDate) out.push(`Not shown: ${plural(extra.noDate, "record", "records")} with no filing date.`);
    if (extra.map) {
      if (additive(res)) out.push(`Households: ${HH.source}${HH.vintage ? ` (${HH.vintage})` : ""}. Rates are estimates.`);
      const away = res.rows.find((r) => r.unknown);
      if (away && away.value) out.push(`Not mapped: ${plural(away.value, unitOf(res.measure) ? unitOf(res.measure)[0] : "value", unitOf(res.measure) ? unitOf(res.measure)[1] : "values")} outside any ${res.by === "hood" ? "neighborhood council" : "council district"}.`);
      if (extra.small && extra.small.length) out.push(`${listWords(extra.small)} ${extra.small.length === 1 ? "has" : "have"} fewer than ${fmt(SMALL_HH)} households, so ${extra.small.length === 1 ? "its rate swings" : "their rates swing"} widely.`);
    }
    if (n.thin) out.push("‡ Fewer than 3 projects.");
    return out;
  }
  const sourceLine = () => `Source: City of Spokane permit records, compiled by Spokane in Progress (projects.spokanerising.com). Data as of ${BUILT ? apDate(BUILT) : "today"}. CC BY 4.0.`;

  // ---- drawing (SVG) ------------------------------------------------------------------

  // The embeds don't load share.js (it adds markup their policy refuses), so they read the fonts from brand.css.
  const cssVar = (n, d) => getComputedStyle(document.documentElement).getPropertyValue(`--${n}`).trim() || d;
  const TYPE = window.Share ? Share.brandFonts() : { sans: cssVar("sans", "sans-serif"), display: cssVar("display", "serif"), displayWeight: cssVar("display-weight", "600") };
  const measurer = document.createElement("canvas").getContext("2d");
  function tw(text, size, weight = 400) {
    measurer.font = `${weight} ${size}px ${TYPE.sans}`;
    return measurer.measureText(String(text)).width;
  }
  function fitText(text, size, maxW, weight = 400) {
    let out = String(text);
    if (tw(out, size, weight) <= maxW) return out;
    while (out.length > 1 && tw(`${out}…`, size, weight) > maxW) out = out.slice(0, -1);
    return `${out.trimEnd()}…`;
  }
  function wrapText(text, size, maxW, weight = 400) {
    const lines = [];
    let line = "";
    String(text).split(/\s+/).filter(Boolean).forEach((word) => {
      const next = line ? `${line} ${word}` : word;
      if (line && tw(next, size, weight) > maxW) { lines.push(line); line = word; } else line = next;
    });
    if (line) lines.push(line);
    return lines;
  }
  const T = (x, y, text, { size, weight = 400, fill, anchor = "start", family = TYPE.sans }) =>
    `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" font-family="${esc(family)}" font-size="${size}" font-weight="${weight}" fill="${fill}" text-anchor="${anchor}">${esc(text)}</text>`;
  const R = (x, y, w, h, fill, title = "") => (w > 0 && h > 0
    ? `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="${fill}"${title ? `><title>${esc(title)}</title></rect>` : "/>"}`
    : "");

  function niceMax(v) {
    if (!(v > 0)) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v))), f = v / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
  }

  // Each drawer gets (res, ctx) and returns { h, svg }. ctx: W (width), fs (base
  // font size), c (colors). They draw only the chart; frame() adds the rest.
  const valueLabel = (row, m) => `${valueText(row.value, m)}${row.thin ? " ‡" : ""}`;

  function labelColumn(rows, fs, W) {
    return Math.min(Math.max(...rows.map((r) => tw(r.label, fs)), 40) + 8, W * 0.38);
  }

  function drawBars(res, { W, fs, c }) {
    const rows = res.rows, m = res.measure;
    const labelW = labelColumn(rows, fs, W);
    const valW = Math.max(...rows.map((r) => tw(valueLabel(r, m), fs, 700))) + 10;
    const barW = Math.max(40, W - labelW - valW - 8);
    const max = Math.max(...rows.map((r) => r.value || 0), 0) || 1;
    const rowH = Math.round(fs * 1.9), barH = Math.round(fs * 1.15);
    let svg = "", y = 0;
    rows.forEach((r, i) => {
      const w = ((r.value || 0) / max) * barW;
      svg += T(0, y + rowH / 2 + fs * 0.35, fitText(r.label, fs, labelW - 8), { size: fs, fill: r.unknown ? c.muted : c.ink });
      svg += R(labelW, y + (rowH - barH) / 2, Math.max(w, r.value ? 2 : 0), barH, rowColor(res, r, c, i, false), `${r.label}: ${valueText(r.value, m)}`);
      svg += T(labelW + w + 6, y + rowH / 2 + fs * 0.35, valueLabel(r, m), { size: fs, weight: 700, fill: c.ink });
      y += rowH;
    });
    return { h: y, svg };
  }

  function drawStacked(res, { W, fs, c }, pct) {
    const ser = series(res, c, true);
    const rows = res.rows, m = res.measure;
    const labelW = labelColumn(rows, fs, W);
    const totals = rows.map((r) => ser.cellsOf(r).reduce((s, x) => s + (x.value || 0), 0));
    const lab = (r, i) => `${valueText(totals[i], m)}${r.thin ? " ‡" : ""}`;
    const valW = Math.max(...rows.map((r, i) => tw(lab(r, i), fs, 700))) + 10;
    const barW = Math.max(40, W - labelW - valW - 8);
    const max = pct ? 1 : Math.max(...totals, 0) || 1;
    const rowH = Math.round(fs * 1.9), barH = Math.round(fs * 1.15);
    let svg = "", y = 0;
    if (pct) {
      const axisY = fs * 0.9;
      [0, 0.5, 1].forEach((t) => {
        svg += T(labelW + t * barW, axisY, `${t * 100}%`, { size: fs * 0.82, fill: c.muted, anchor: t === 0 ? "start" : t === 1 ? "end" : "middle" });
      });
      y = fs * 1.4;
      svg += `<line x1="${(labelW + barW / 2).toFixed(1)}" x2="${(labelW + barW / 2).toFixed(1)}" y1="${y}" y2="${y + rows.length * rowH}" stroke="${c.rule}" stroke-dasharray="3 3"/>`;
    }
    rows.forEach((r, i) => {
      svg += T(0, y + rowH / 2 + fs * 0.35, fitText(r.label, fs, labelW - 8), { size: fs, fill: r.unknown ? c.muted : c.ink });
      let x = labelW;
      const whole = pct ? totals[i] || 1 : max;
      ser.cellsOf(r).forEach((cell) => {
        const w = ((cell.value || 0) / whole) * barW;
        if (w > 0) {
          svg += R(x, y + (rowH - barH) / 2, Math.max(w - 2, 1), barH, cell.color, `${r.label}, ${cell.label}: ${valueText(cell.value, m)}`);
          x += w;
        }
      });
      const end = pct ? labelW + barW : x;
      svg += T(end + 6, y + rowH / 2 + fs * 0.35, lab(r, i), { size: fs, weight: 700, fill: c.ink });
      y += rowH;
    });
    return { h: y, svg, folded: ser.folded };
  }

  // Small multiples: one panel per split value, all on the same scale. Wide,
  // the panels sit side by side and share the row labels; narrow, they stack.
  function drawMultiples(res, { W, fs, c }) {
    const ser = series(res, c, false);
    const rows = res.rows, m = res.measure, k = ser.cols.length;
    const labelW = labelColumn(rows, fs, W);
    const all = rows.flatMap((r) => ser.cellsOf(r).map((x) => x.value || 0));
    const max = Math.max(...all, 0) || 1;
    const rowH = Math.round(fs * 1.75), barH = Math.round(fs * 1.05), gap = fs * 1.2;
    const side = (W - labelW - gap * (k - 1)) / k >= Math.max(90, fs * 7);
    const colorOf = (col) => (res.split === "stage" || col.unknown ? col.color : c.chart);
    let svg = "", y = 0;
    const cellLabel = (cell) => `${valueText(cell.value, m)}${cell.thin ? "‡" : ""}`;
    if (side) {
      const pw = (W - labelW - gap * (k - 1)) / k;
      const titleLines = ser.cols.map((col) => wrapText(col.label, fs * 0.9, pw, 700).slice(0, 2));
      const titleH = Math.max(...titleLines.map((l) => l.length)) * fs * 1.15 + fs * 0.5;
      ser.cols.forEach((col, j) => {
        const x0 = labelW + j * (pw + gap);
        titleLines[j].forEach((line, li) => { svg += T(x0, fs + li * fs * 1.15, line, { size: fs * 0.9, weight: 700, fill: c.ink }); });
        svg += `<line x1="${x0.toFixed(1)}" x2="${x0.toFixed(1)}" y1="${titleH - 4}" y2="${titleH + rows.length * rowH}" stroke="${c.rule}"/>`;
      });
      y = titleH;
      rows.forEach((r) => {
        svg += T(0, y + rowH / 2 + fs * 0.35, fitText(r.label, fs, labelW - 8), { size: fs, fill: r.unknown ? c.muted : c.ink });
        ser.cellsOf(r).forEach((cell, j) => {
          const x0 = labelW + j * (pw + gap);
          const valW = tw(cellLabel(cell), fs * 0.85, 700) + 4;
          const w = ((cell.value || 0) / max) * Math.max(10, pw - valW - 4);
          svg += R(x0, y + (rowH - barH) / 2, Math.max(w, cell.value ? 2 : 0), barH, colorOf(ser.cols[j]));
          if (cell.value != null && (cell.value || cell.n)) svg += T(x0 + w + 4, y + rowH / 2 + fs * 0.32, cellLabel(cell), { size: fs * 0.85, weight: 700, fill: c.ink2 });
        });
        y += rowH;
      });
      return { h: y, svg };
    }
    ser.cols.forEach((col, j) => {
      svg += T(0, y + fs, col.label, { size: fs, weight: 700, fill: c.ink });
      y += fs * 1.6;
      const valW = Math.max(...rows.map((r) => tw(cellLabel(ser.cellsOf(r)[j]), fs * 0.9, 700))) + 8;
      const barW = Math.max(30, W - labelW - valW);
      rows.forEach((r) => {
        const cell = ser.cellsOf(r)[j];
        const w = ((cell.value || 0) / max) * barW;
        svg += T(0, y + rowH / 2 + fs * 0.35, fitText(r.label, fs * 0.9, labelW - 8), { size: fs * 0.9, fill: r.unknown ? c.muted : c.ink2 });
        svg += R(labelW, y + (rowH - barH) / 2, Math.max(w, cell.value ? 2 : 0), barH, colorOf(col));
        svg += T(labelW + w + 4, y + rowH / 2 + fs * 0.33, cellLabel(cell), { size: fs * 0.9, weight: 700, fill: c.ink2 });
        y += rowH;
      });
      y += gap;
    });
    return { h: y - gap, svg };
  }

  // The waffle: one square per 10 homes (as on Stats) or per project, scaled
  // up when there would be more than 600 squares. Squares go to each group by
  // largest remainder, so they add up to the rounded total.
  function waffleUnit(res) {
    const total = res.rows.reduce((s, r) => s + (r.value || 0), 0);
    let unit = res.measure === "homes" ? 10 : 1;
    while (total / unit > 600) unit *= unit === 1 || String(unit)[0] === "1" ? 5 : 2;
    return unit;
  }
  function drawWaffle(res, { W, fs, c }) {
    const unit = waffleUnit(res);
    const rows = res.rows;
    const raw = rows.map((r) => (r.value || 0) / unit);
    const counts = raw.map(Math.floor);
    let left = Math.round(raw.reduce((s, v) => s + v, 0)) - counts.reduce((s, v) => s + v, 0);
    raw.map((v, i) => [v - Math.floor(v), i]).sort((a, b) => b[0] - a[0]).forEach(([, i]) => { if (left > 0) { counts[i]++; left--; } });
    const perRow = W >= 560 ? 30 : 20;
    const cell = Math.min(fs * 1.4, W / perRow), sq = cell - 2;
    let svg = "", i = 0;
    rows.forEach((r, ri) => {
      const col = rowColor(res, r, c, ri, true);
      for (let k = 0; k < counts[ri]; k++, i++) {
        svg += R((i % perRow) * cell, Math.floor(i / perRow) * cell, sq, sq, col);
      }
    });
    const h = Math.ceil(i / perRow) * cell;
    return { h, svg, unit, counts };
  }

  // Over time: a column per quarter, stacked by the split when it adds up;
  // a running total is a line (one per series when split).
  function drawTime(res, { W, fs, c }) {
    const rows = res.rows.filter((r) => !r.unknown), m = res.measure;
    const ser = stackable(res) ? series(res, c, true) : null;
    const running = S.run === "total" && additive(res);
    const n = rows.length;
    const vals = rows.map((r) => (ser ? ser.cellsOf(r).map((x) => x.value || 0) : [r.value || 0]));
    let lines = null;
    if (running) {
      const k = vals[0] ? vals[0].length : 1;
      lines = Array.from({ length: k }, (_x, j) => { let s = 0; return vals.map((v) => (s += v[j])); });
    }
    const top = running ? Math.max(...lines.map((l) => l[l.length - 1] || 0)) : Math.max(...vals.map((v) => v.reduce((s, x) => s + x, 0)), 0);
    const yMax = niceMax(top);
    const axisW = tw(fmt(yMax), fs * 0.85) + 8;
    const H = Math.max(160, Math.min(320, W * 0.45));
    const x0 = axisW, pw = W - axisW, step = pw / Math.max(1, n);
    const Y = (v) => H - (v / yMax) * H;
    let svg = "";
    [0, 0.5, 1].forEach((t) => {
      svg += `<line x1="${x0}" x2="${W}" y1="${Y(t * yMax).toFixed(1)}" y2="${Y(t * yMax).toFixed(1)}" stroke="${t ? c.rule : c.ink}"${t ? ' stroke-dasharray="2 3"' : ""}/>`;
      svg += T(x0 - 6, Y(t * yMax) + fs * 0.3, fmt(t * yMax, dpOf(m)), { size: fs * 0.85, fill: c.muted, anchor: "end" });
    });
    if (running) {
      lines.forEach((l, j) => {
        const color = ser ? ser.cols[j].color : c.chart;
        const pts = l.map((v, i) => `${(x0 + step * (i + 0.5)).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
        svg += `<polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2.5" stroke-linejoin="round"/>`;
        const last = l[l.length - 1];
        if (!ser) svg += T(x0 + step * (n - 0.5), Y(last) - 8, fmt(last), { size: fs, weight: 700, fill: c.ink, anchor: "end" });
      });
    } else {
      const bw = Math.max(2, step * 0.72);
      rows.forEach((r, i) => {
        let y = H;
        const x = x0 + step * i + (step - bw) / 2;
        vals[i].forEach((v, j) => {
          const h = (v / yMax) * H;
          if (h > 0) svg += R(x, y - h, bw, Math.max(h - (ser ? 1 : 0), 1), ser ? ser.cols[j].color : c.chart, `${r.label}${ser ? `, ${ser.cols[j].label}` : ""}: ${valueText(v, m)}`);
          y -= h;
        });
      });
    }
    // Quarter labels: the year under each first quarter, and Q-numbers when there's room.
    const qRoom = step >= tw("Q4", fs * 0.8) + 4;
    rows.forEach((r, i) => {
      const cx = x0 + step * (i + 0.5), q = r.key.slice(6), yr = r.key.slice(0, 4);
      if (qRoom) svg += T(cx, H + fs * 1.1, `Q${q}`, { size: fs * 0.8, fill: c.muted, anchor: "middle" });
      if (q === "1" || i === 0) svg += T(qRoom ? cx : cx, H + fs * (qRoom ? 2.3 : 1.2), yr, { size: fs * 0.85, weight: 600, fill: c.ink2, anchor: qRoom ? "middle" : "start" });
    });
    return { h: H + fs * 2.8, svg, folded: ser ? ser.folded : 0 };
  }

  // Table and heatmap. The heatmap shades each cell by its value (the slate
  // ramp of the map's Census layers, so it never reads as a stage).
  function tableModel(res) {
    const m = res.measure;
    if (TYPE_NOW === "map" && additive(res) && HH) {
      const body = res.rows.map((r) => {
        const hh = r.unknown ? null : hhOf(res, r.key), rate = r.unknown ? null : rateOf(res, r);
        return { label: r.label, unknown: r.unknown, cells: [{ v: r.value, n: r.n || 1, thin: r.thin }, { v: hh, n: hh ? 1 : 0 }],
          total: { v: rate == null ? null : Math.round(rate * 10) / 10, n: rate == null ? 0 : 1 } };
      });
      return { head: [V[res.by].label, M[m].label, "Households (est.)", "Per 1,000 households"], body, max: 1 };
    }
    const head = [V[res.by].label, ...(res.split ? res.cols.map((x) => x.label) : []), res.split ? "Total" : M[m].label];
    const body = res.rows.map((r) => ({
      label: r.label, unknown: r.unknown,
      cells: res.split ? r.cells.map((x) => ({ v: x.value, n: x.n, thin: x.thin })) : [],
      total: { v: r.value, n: r.n, thin: r.thin },
    }));
    const cellVals = body.flatMap((r) => r.cells.map((x) => x.v || 0));
    return { head, body, max: Math.max(...cellVals, 0) || 1 };
  }
  // The heatmap's five bins: a cell's shade and the key's ranges agree.
  function heatBins(max, m) {
    const dp = dpOf(m), q = dp ? 10 : 1;
    return [0, 1, 2, 3, 4].map((i) => {
      const lo = i ? Math.ceil((q * i * max) / 5) / q : Math.min(1, max);
      const hi = i === 4 ? max : Math.ceil((q * (i + 1) * max) / 5) / q - 1 / q;
      return hi <= lo ? fmt(lo, dp) : `${fmt(lo, dp)}–${fmt(hi, dp)}`;
    });
  }
  const shade = (v, max) => (v > 0 ? Math.min(4, Math.floor((5 * v) / (max + 1e-9))) : -1);
  // An empty cell stays blank, so the numbers that exist stand out.
  const cellText = (x, m) => (!x.n ? "" : `${valueText(x.v, m)}${x.thin ? "‡" : ""}`);

  function tableHtml(res, heat) {
    const t = tableModel(res), m = res.measure;
    const td = (x) => {
      const s = heat ? shade(x.v, t.max) : -1;
      return `<td${s >= 0 ? ` class="hm hm-${s + 1}"` : ""}>${esc(cellText(x, m))}</td>`;
    };
    return `<div class="btable" role="region" aria-label="${esc(t.head[0])} table" tabindex="0"><table class="table">
      <thead><tr>${t.head.map((h, i) => `<th scope="col"${i ? ' class="num"' : ""}>${esc(h)}</th>`).join("")}</tr></thead>
      <tbody>${t.body.map((r) => `<tr${r.unknown ? ' class="is-unknown"' : ""}><th scope="row">${esc(r.label)}</th>${r.cells.map(td).join("")}<td class="num total">${esc(cellText(r.total, m))}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function drawTable(res, { W, fs, c }, heat) {
    const t = tableModel(res), m = res.measure;
    const k = t.head.length;
    const labelW = Math.min(Math.max(...t.body.map((r) => tw(r.label, fs)), tw(t.head[0], fs, 700)) + 14, W * 0.3);
    const colW = (W - labelW) / (k - 1);
    const rowH = fs * 1.9;
    let svg = "", y = 0;
    const headLines = t.head.map((h, i) => (i ? wrapText(h, fs * 0.85, colW - 6, 700).slice(0, 3) : [h]));
    const headH = Math.max(...headLines.map((l) => l.length)) * fs * 1.1 + fs * 0.4;
    headLines.forEach((lines, i) => lines.forEach((line, li) => {
      svg += T(i ? labelW + colW * i - 4 : 0, headH - (lines.length - 1 - li) * fs * 1.1 - fs * 0.4, line, { size: fs * 0.85, weight: 700, fill: c.ink, anchor: i ? "end" : "start" });
    }));
    y = headH + 4;
    svg += `<line x1="0" x2="${W}" y1="${y}" y2="${y}" stroke="${c.ink}"/>`;
    t.body.forEach((r) => {
      svg += T(0, y + rowH / 2 + fs * 0.35, fitText(r.label, fs, labelW - 8), { size: fs, fill: r.unknown ? c.muted : c.ink });
      r.cells.concat([r.total]).forEach((x, j) => {
        const isTotal = j === r.cells.length;
        const s = heat && !isTotal ? shade(x.v, t.max) : -1;
        const x1 = labelW + colW * j;
        if (s >= 0) svg += R(x1 + 1, y + 1, colW - 2, rowH - 2, c.seq[s]);
        svg += T(x1 + colW - 5, y + rowH / 2 + fs * 0.35, cellText(x, m), { size: fs, weight: isTotal ? 700 : 400, fill: s >= 4 ? c.paper : c.ink, anchor: "end" });
      });
      y += rowH;
      svg += `<line x1="0" x2="${W}" y1="${y}" y2="${y}" stroke="${c.rule}"/>`;
    });
    return { h: y + 2, svg };
  }

  // ---- the map ------------------------------------------------------------------------

  const hhOf = (res, key) => (HH ? HH[res.by === "hood" ? "hoods" : "districts"][key] : null);
  // Homes (or projects) per 1,000 households; a median is shaded as it is.
  function rateOf(res, row) {
    if (!additive(res)) return row.value;
    const hh = hhOf(res, row.key);
    return hh > 0 ? (1000 * (row.value || 0)) / hh : null;
  }
  const SMALL_HH = 500;   // fewer households than this and a rate swings on one project
  const rateText = (v) => fmt(v, v >= 10 ? 0 : 1);

  function nice(v) {
    if (!(v > 0)) return 0;
    const p = Math.pow(10, Math.floor(Math.log10(v)) - 1);
    return Math.round(v / p) * p;
  }
  // Up to five bins from the quantiles of the areas that have any, rounded; zero is its own class.
  function mapBins(values) {
    const xs = values.filter((v) => v > 0).sort((a, b) => a - b);
    if (!xs.length) return [];
    const cuts = [...new Set([0.2, 0.4, 0.6, 0.8].map((q) => nice(xs[Math.min(xs.length - 1, Math.floor(q * xs.length))])))]
      .filter((v) => v > 0 && v < xs[xs.length - 1]);
    return cuts;
  }
  const binOf = (v, cuts) => (v > 0 ? cuts.filter((x) => v >= x).length : -1);

  function mapFeatures(res) {
    const kind = res.by === "hood" ? "hood" : "district";
    return (GEO.features || []).filter((f) => f.properties.kind === kind);
  }
  function rings(geom) {
    return geom.type === "Polygon" ? [geom.coordinates] : geom.type === "MultiPolygon" ? geom.coordinates : [];
  }
  function ringArea(r) {
    let a = 0;
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) a += (r[j][0] + r[i][0]) * (r[j][1] - r[i][1]);
    return a / 2;
  }
  function ringCentroid(r) {
    let x = 0, y = 0, a = 0;
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
      const f = r[j][0] * r[i][1] - r[i][0] * r[j][1];
      x += (r[j][0] + r[i][0]) * f; y += (r[j][1] + r[i][1]) * f; a += f;
    }
    return a ? [x / (3 * a), y / (3 * a)] : r[0];
  }

  function drawMap(res, { W, fs, c }) {
    const feats = mapFeatures(res);
    const K = Math.cos((47.66 * Math.PI) / 180);
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    feats.forEach((f) => rings(f.geometry).forEach((poly) => poly[0].forEach(([x, y]) => {
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    })));
    const spanX = (x1 - x0) * K, spanY = y1 - y0;
    const scale = Math.min(W / spanX, (W * 1.05) / spanY);
    const H = spanY * scale, off = (W - spanX * scale) / 2;
    const P = ([x, y]) => [off + (x - x0) * K * scale, (y1 - y) * scale];
    const rowFor = new Map(res.rows.map((r) => [r.key, r]));
    const rates = feats.map((f) => {
      const row = rowFor.get(String(f.properties.name));
      return row ? rateOf(res, row) : (additive(res) ? 0 : null);
    });
    const cuts = mapBins(rates.filter((v) => v != null));
    const dp = additive(res) ? 1 : dpOf(res.measure);
    let svg = "";
    const labels = [];
    feats.forEach((f, i) => {
      const key = String(f.properties.name), row = rowFor.get(key), rate = rates[i], hh = hhOf(res, key);
      const label = res.by === "district" ? `District ${key}` : key;
      const fill = rate == null ? c.paper2 : rate > 0 ? c.seq[Math.min(4, binOf(rate, cuts))] : c.paper2;
      const d = rings(f.geometry).map((poly) => poly.map((ring) => `M${ring.map((pt) => P(pt).map((v) => v.toFixed(1)).join(",")).join("L")}Z`).join("")).join("");
      const what = additive(res)
        ? `${label}: ${rate == null ? "no household count" : `${fmt(rate, 1)} per 1,000 households`} (${valueText(row ? row.value : 0, res.measure)} ${unitOf(res.measure)[1]}${hh ? `, about ${fmt(hh)} households` : ""})`
        : `${label}: ${row ? valueText(row.value, res.measure) : "none"}`;
      svg += `<path d="${d}" fill="${fill}" stroke="${c.surface}" stroke-width="1" fill-rule="evenodd"><title>${esc(what)}${row && row.thin ? " ‡" : ""}${additive(res) && hh && hh < SMALL_HH ? " (few households: the rate swings widely)" : ""}</title></path>`;
      const biggest = rings(f.geometry).map((poly) => poly[0]).sort((a, b) => Math.abs(ringArea(b)) - Math.abs(ringArea(a)))[0];
      if (biggest) labels.push({ label, rate, small: additive(res) && !(hh >= SMALL_HH), at: P(ringCentroid(biggest)) });
    });
    // Label every district, or the top three neighborhoods by rate.
    const show = res.by === "district" ? labels : labels.filter((l) => l.rate > 0 && !l.small).sort((a, b) => b.rate - a.rate).slice(0, 3);
    // A label that would sit on one already drawn is left off (phones, the
    // small neighborhoods at the center); the title on each shape still says it.
    const placed = [];
    show.forEach((l) => {
      const val = l.rate == null ? "" : additive(res) ? rateText(l.rate) : fmt(l.rate, dp);
      const w = tw(l.label, fs * 0.9, 600) + 4, top = l.at[1] - 2 - fs, bottom = l.at[1] + fs * 1.2;
      const box = [l.at[0] - w / 2, top, l.at[0] + w / 2, bottom];
      if (placed.some((p) => box[0] < p[2] && box[2] > p[0] && box[1] < p[3] && box[3] > p[1])) return;
      placed.push(box);
      const halo = `stroke="${c.surface}" stroke-width="3.5" stroke-linejoin="round" paint-order="stroke"`;
      svg += `<text x="${l.at[0].toFixed(1)}" y="${(l.at[1] - 2).toFixed(1)}" font-family="${esc(TYPE.sans)}" font-size="${fs * 0.9}" font-weight="600" fill="${c.ink}" text-anchor="middle" ${halo}>${esc(l.label)}</text>`;
      if (val) svg += `<text x="${l.at[0].toFixed(1)}" y="${(l.at[1] + fs * 0.95).toFixed(1)}" font-family="${esc(TYPE.sans)}" font-size="${fs * 0.9}" font-weight="700" fill="${c.ink}" text-anchor="middle" ${halo}>${esc(val)}</text>`;
    });
    const bounds = [0, ...cuts];
    const legend = [{ label: additive(res) ? "None" : "No data", color: c.paper2 }].concat(bounds.map((lo, i) => ({
      label: i === bounds.length - 1 ? `${fmt(lo || 0, dp)}+` : i === 0 ? `Under ${fmt(bounds[1], dp)}` : `${fmt(lo, dp)}–${fmt(bounds[i + 1], dp)}`,
      color: c.seq[Math.min(4, i)],
    })));
    const small = additive(res) ? feats.map((f) => String(f.properties.name)).filter((k) => { const h = hhOf(res, k); return h > 0 && h < SMALL_HH; }) : [];
    return { h: H, svg, legend, small };
  }

  const DRAW = {
    bars: drawBars, stacked: (r, x) => drawStacked(r, x, false), stacked100: (r, x) => drawStacked(r, x, true),
    multiples: drawMultiples, waffle: drawWaffle, time: drawTime,
    table: (r, x) => drawTable(r, x, false), heatmap: (r, x) => drawTable(r, x, true), map: drawMap,
  };

  // The key: split series, or the waffle's groups with their shares.
  function legendItems(res, type, c, drawn) {
    if (type === "waffle") {
      const total = res.rows.reduce((s, r) => s + (r.value || 0), 0) || 1;
      return res.rows.map((r, i) => ({ label: `${r.label} ${valueText(r.value, res.measure)} (${Math.round((100 * (r.value || 0)) / total)}%)`, color: rowColor(res, r, c, i, true) }));
    }
    if (type === "stacked" || type === "stacked100" || (type === "time" && stackable(res))) {
      return series(res, c, true).cols.map((x) => ({ label: x.label, color: x.color }));
    }
    if (type === "multiples" && res.split === "stage") return [];
    if (type === "bars" && res.by === "stage") return [];
    return drawn && drawn.legend ? drawn.legend : [];
  }

  // ---- the page ----------------------------------------------------------------------

  let RES = null, TYPE_NOW = "bars";

  function render() {
    if (!PROJECTS.length) return;
    let res;
    try { res = compute(); } catch (e) { console.warn(e); return; }
    RES = res;
    TYPE_NOW = chartType(res);
    if (EMBED) { drawPage(res); return; }
    syncControls(res);
    drawPage(res);
    saveState();
    $("#sheet-sum").textContent = [M[S.m].label, `${V[S.by].label}${S.split ? ` × ${V[S.split].label}` : ""}`, TYPE_LABELS[TYPE_NOW],
      Object.keys(S.filters).length ? plural(Object.keys(S.filters).length, "filter", "filters") : "",
      S.stalled ? "" : `No ${Stages.phrase("Stalled")}`].filter(Boolean).join(" · ");
    clearTimeout(render.timer);
    render.timer = setTimeout(() => { $("#status").textContent = `Chart updated: ${$("#hed").textContent}`; }, 700);
  }

  // Phones: the settings open as a sheet over the chart (issue 217, phase 2).
  const PHONE = window.matchMedia("(max-width: 860px), (max-width: 960px) and (max-height: 520px)");
  function sheet(open, focus = true) {
    const form = $("#controls");
    form.classList.toggle("is-open", open);
    form.inert = PHONE.matches && !open;
    $("#scrim").hidden = !open;
    $("#sheet-open").setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("has-sheet", open);
    if (focus) (open ? form : $("#sheet-open")).focus();
  }

  function setEditable(el, text, suggested) {
    if (document.activeElement === el) return;   // never under the reader's cursor
    el.textContent = text || suggested;
    el.classList.toggle("is-edited", !!text);
  }

  function drawPage(res) {
    const c = colors(false);
    setEditable($("#hed"), S.h, suggestedHed(res));
    setEditable($("#sub"), S.d, suggestedSub(res));
    setEditable($("#note"), S.note, "");
    if (!EMBED) $("#text-reset").hidden = !(S.h || S.d);
    const plot = $("#plot");
    const blocked = res.blocked;
    plot.classList.toggle("is-blocked", blocked);
    document.querySelectorAll("[data-dl]").forEach((b) => { b.disabled = blocked || !res.rows.length; });
    let extra = { folded: 0, noDate: 0 };
    if (blocked) {
      plot.innerHTML = `<p class="builder__blocked">Too few of these projects have ${esc(M[res.measure].label.replace(/^Median /, "").toLowerCase())} recorded for a fair median: ${Math.round(100 * res.coverage)}%, and it takes ${Math.round(100 * CD.MIN_COVERAGE)}%. Pick another count, or widen the filters.</p>`;
      $("#legend").innerHTML = "";
    } else if (!res.rows.length) {
      plot.innerHTML = `<p class="builder__blocked">Nothing matches these filters.</p>`;
      $("#legend").innerHTML = "";
    } else if (TYPE_NOW === "table" || TYPE_NOW === "heatmap") {
      plot.innerHTML = tableHtml(res, TYPE_NOW === "heatmap");
      $("#legend").innerHTML = TYPE_NOW === "heatmap" ? heatLegend(res, c) : "";
      paintSwatches();
    } else {
      const W = Math.max(260, Math.floor(plot.clientWidth || 600));
      const fs = W < 480 ? 12.5 : 13.5;
      const drawn = DRAW[TYPE_NOW](res, { W, fs, c });
      extra.folded = drawn.folded || 0;
      if (TYPE_NOW === "map") { extra.map = true; extra.small = drawn.small; }
      const listed = EMBED === "map" && additive(res) && HH;
      const aria = `${TYPE_LABELS[TYPE_NOW]} chart: ${$("#hed").textContent}. The table ${listed ? "under the map" : "below"} gives every number.`;
      plot.innerHTML = `<svg class="builder__svg" role="img" aria-label="${esc(aria)}" width="${W}" height="${Math.ceil(drawn.h)}" viewBox="0 0 ${W} ${Math.ceil(drawn.h)}">${drawn.svg}</svg>` +
        (listed ? "" : `<div class="visually-hidden">${tableHtml(res, false)}</div>`);
      const items = legendItems(res, TYPE_NOW, c, drawn);
      $("#legend").innerHTML = items.map((x) => `<li><i data-swatch="${esc(x.color)}"></i>${esc(x.label)}</li>`).join("") +
        (TYPE_NOW === "waffle" ? `<li class="legend__unit">Each square: ${plural(drawn.unit, unitOf(res.measure)[0], unitOf(res.measure)[1])}</li>` : "");
      paintSwatches();
    }
    if (EMBED === "map") mapList(res);
    if (TYPE_NOW === "time") extra.noDate = (res.rows.find((r) => r.unknown) || {}).n || 0;
    if (!blocked && (TYPE_NOW === "stacked" || TYPE_NOW === "stacked100")) extra.folded = series(res, c, true).folded;
    const locked = lockedLines(res, extra);
    $("#locked").innerHTML = `<p>${locked.map(esc).join(" ")}</p><p>${esc(sourceLine())}</p>`;
    RES.locked = locked;
    if (EMBED) embedFoot();
  }

  // Colors go in through the style object, not a style attribute, which the
  // embeds' security policy refuses.
  function paintSwatches() {
    document.querySelectorAll("#legend [data-swatch]").forEach((i) => { i.style.background = i.dataset.swatch; });
  }

  // ---- the embeds (issue 335) ---------------------------------------------------------

  // The map's list: every area, in the map's order (highest rate first), the
  // first five showing and the rest one button away. A real table, so a
  // screen reader gets every number the map shades.
  function mapList(res) {
    const box = $("#list");
    if (!box) return;
    if (!(additive(res) && HH) || TYPE_NOW !== "map") { box.innerHTML = ""; return; }
    const district = res.by === "district";
    const rows = mapFeatures(res).map((f) => {
      const key = String(f.properties.name), row = res.rows.find((r) => r.key === key);
      const hh = hhOf(res, key);
      return { label: district ? `District ${key}` : key, value: row ? row.value || 0 : 0, rate: row ? rateOf(res, row) : (hh > 0 ? 0 : null), few: hh > 0 && hh < SMALL_HH };
    }).sort((a, b) => (b.rate ?? -1) - (a.rate ?? -1) || b.value - a.value || a.label.localeCompare(b.label));
    const SHOW = 5, open = box.dataset.open === "1";
    const what = district ? "Council district" : "Neighborhood council";
    box.innerHTML = `<table class="table elist"><caption class="visually-hidden">${esc($("#hed").textContent)}: ${esc(what.toLowerCase())}s, highest rate first</caption>
      <thead><tr><th scope="col">${what}</th><th scope="col">Homes</th><th scope="col">Per 1,000 households</th></tr></thead>
      <tbody>${rows.map((r, i) => `<tr${i >= SHOW && !open ? " hidden" : ""}><th scope="row">${esc(r.label)}${r.few ? ' <small class="few">few households</small>' : ""}</th><td>${fmt(r.value)}</td><td>${r.rate == null ? "–" : rateText(r.rate)}</td></tr>`).join("")}</tbody></table>` +
      (rows.length > SHOW ? `<button type="button" class="linkbtn emore" aria-expanded="${open}">${open ? "Show the top five" : `Show all ${rows.length} ${district ? "districts" : "neighborhood councils"}`}</button>` : "");
    const more = box.querySelector(".emore");
    if (more) more.addEventListener("click", () => { box.dataset.open = open ? "" : "1"; mapList(res); box.querySelector(".emore").focus(); });
  }

  // The footer: the site's name, how fresh the numbers are when they're old,
  // and a link to the full view (opens outside the frame).
  function embedFoot() {
    const foot = $("#foot");
    if (!foot) return;
    const old = BUILT && Date.now() - BUILT.getTime() > STALE_DAYS * 86400000;
    const href = EMBED === "map" ? `${location.origin}/` : `${location.origin}/charts/${query()}`;
    foot.innerHTML = `<span>Spokane in Progress${old ? ` · <b class="stale">Last updated ${esc(apDate(BUILT))}</b>` : ""}</span>` +
      `<a href="${esc(href)}" target="_blank" rel="noopener">${EMBED === "map" ? "See every project on the map" : "Open in the chart builder"} ↗</a>`;
  }

  function heatLegend(res, c) {
    const bins = heatBins(tableModel(res).max, res.measure);
    return c.seq.map((col, i) => `<li><i data-swatch="${esc(col)}"></i>${esc(bins[i])}</li>`).join("");
  }

  // ---- controls ----------------------------------------------------------------------

  const TYPE_LABELS = { bars: "Bars", stacked: "Stacked", stacked100: "100% stacked", multiples: "Small multiples", waffle: "Waffle",
    time: "Over time", table: "Table", heatmap: "Heatmap", map: "Map · later" };
  const TYPE_ICONS = {
    bars: '<rect x="0" y="1" width="24" height="4"/><rect x="0" y="7" width="17" height="4"/><rect x="0" y="13" width="10" height="3"/>',
    stacked: '<rect x="0" y="1" width="10" height="4" opacity=".55"/><rect x="11" y="1" width="13" height="4"/><rect x="0" y="7" width="7" height="4" opacity=".55"/><rect x="8" y="7" width="9" height="4"/><rect x="0" y="13" width="4" height="3" opacity=".55"/><rect x="5" y="13" width="5" height="3"/>',
    stacked100: '<rect x="0" y="1" width="11" height="4" opacity=".55"/><rect x="12" y="1" width="16" height="4"/><rect x="0" y="7" width="17" height="4" opacity=".55"/><rect x="18" y="7" width="10" height="4"/><rect x="0" y="13" width="6" height="3" opacity=".55"/><rect x="7" y="13" width="21" height="3"/>',
    multiples: '<rect x="0" y="2" width="7" height="3"/><rect x="0" y="8" width="4" height="3"/><rect x="10" y="2" width="5" height="3"/><rect x="10" y="8" width="8" height="3"/><rect x="21" y="2" width="6" height="3"/><rect x="21" y="8" width="3" height="3"/>',
    waffle: '<path d="M2 2h3v3H2zM7 2h3v3H7zM12 2h3v3h-3zM17 2h3v3h-3zM22 2h3v3h-3zM2 7h3v3H2zM7 7h3v3H7zM12 7h3v3h-3zM17 7h3v3h-3z"/><path d="M22 7h3v3h-3zM2 12h3v3H2zM7 12h3v3H7zM12 12h3v3h-3zM17 12h3v3h-3zM22 12h3v3h-3z" opacity=".4"/>',
    time: '<path d="M1 16V10h4v6zM7 16V6h4v10zM13 16V12h4v4zM19 16V3h4v13z"/>',
    table: '<path d="M0 1H28M0 6H28M0 11H28M0 16H28M10 1V16" fill="none" stroke="currentColor"/>',
    heatmap: '<rect width="9" height="5" opacity=".9"/><rect x="9.5" width="9" height="5" opacity=".45"/><rect x="19" width="9" height="5" opacity=".25"/><rect y="5.5" width="9" height="5" opacity=".45"/><rect x="9.5" y="5.5" width="9" height="5" opacity=".7"/><rect x="19" y="5.5" width="9" height="5" opacity=".15"/><rect y="11" width="9" height="5" opacity=".25"/><rect x="9.5" y="11" width="9" height="5" opacity=".15"/><rect x="19" y="11" width="9" height="5" opacity=".7"/>',
    map: '<path d="M3 2L14 1L25 3L26 13L15 15L4 14Z M14 1L15 15 M3.5 8H25.5" fill="none" stroke="currentColor" stroke-width="1.3"/>',
  };

  function buildControls() {
    const opts = (keys, extra = "") => extra + keys.map((k) => `<option value="${k}">${esc(V[k].label)}</option>`).join("");
    $("#by").innerHTML = opts(Object.keys(V));
    $("#types").innerHTML = CD.TYPES.map((t) => `<button type="button" class="btype" data-type="${t}" aria-pressed="false"><svg width="28" height="16" viewBox="0 0 28 16" aria-hidden="true" fill="currentColor">${TYPE_ICONS[t]}</svg><span>${TYPE_LABELS[t]}</span></button>`).join("");

    document.querySelectorAll("[data-count]").forEach((b) => b.addEventListener("click", () => {
      const c = b.dataset.count;
      S.m = c === "median" ? $("#median").value : c;
      render();
    }));
    $("#median").addEventListener("change", () => { S.m = $("#median").value; render(); });
    $("#by").addEventListener("change", () => {
      S.by = $("#by").value;
      if (S.split === S.by) S.split = null;
      S.sort = "";
      render();
    });
    $("#split").addEventListener("change", () => { S.split = $("#split").value || null; render(); });
    $("#houses").addEventListener("change", () => { S.houses = $("#houses").checked; render(); });
    $("#stalled").addEventListener("click", () => { S.stalled = !S.stalled; render(); });
    ["from", "to"].forEach((k) => $(`#${k}`).addEventListener("change", () => { S[k] = isoDate($(`#${k}`).value); render(); }));
    $("#types").addEventListener("click", (e) => {
      const b = e.target.closest(".btype");
      if (!b) return;
      const fit = fitsNow(b.dataset.type, RES);
      if (!fit.ok) { $("#why").textContent = `${TYPE_LABELS[b.dataset.type]}: ${fit.why}`; return; }
      $("#why").textContent = "";
      S.type = b.dataset.type;
      render();
    });
    $("#types").addEventListener("mouseover", (e) => {
      const b = e.target.closest(".btype[aria-disabled='true']");
      if (b) $("#why").textContent = `${TYPE_LABELS[b.dataset.type]}: ${fitsNow(b.dataset.type, RES).why}`;
    });
    $("#show").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-k]");
      if (!b) return;
      S[b.dataset.k] = b.dataset.v;
      render();
    });
    $("#chips").addEventListener("click", (e) => {
      const x = e.target.closest("[data-remove]");
      if (x) { delete S.filters[x.dataset.remove]; closeFilter(); render(); return; }
      const open = e.target.closest("[data-edit]");
      if (open) openFilter(open.dataset.edit);
    });
    $("#reset").addEventListener("click", () => {
      S = JSON.parse(JSON.stringify(DEFAULTS));
      closeFilter();
      render();
    });

    // Editable text: the reader's words win; the suggestion comes back when cleared.
    const editors = [["#hed", "h", 200], ["#sub", "d", 300], ["#note", "note", 400]];
    editors.forEach(([sel, key, max]) => {
      const el = $(sel);
      if (el.contentEditable !== "plaintext-only") el.contentEditable = "true";   // older Firefox
      el.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); el.blur(); } });
      el.addEventListener("paste", (e) => {
        e.preventDefault();
        document.execCommand("insertText", false, (e.clipboardData || window.clipboardData).getData("text/plain").replace(/\s+/g, " "));
      });
      el.addEventListener("input", () => {
        const text = el.textContent.replace(/\s+/g, " ").trim().slice(0, max);
        const suggested = key === "h" ? suggestedHed(RES) : key === "d" ? suggestedSub(RES) : "";
        S[key] = text === suggested ? "" : text;
        el.classList.toggle("is-edited", !!S[key]);
        $("#text-reset").hidden = !(S.h || S.d);
        saveState();
      });
      el.addEventListener("blur", () => { if (!el.textContent.trim()) { S[key] = ""; render(); } });
    });
    $("#text-reset button").addEventListener("click", () => { S.h = ""; S.d = ""; render(); });

    document.querySelectorAll("[data-dl]").forEach((b) => b.addEventListener("click", () => download(b.dataset.dl, b)));
    $("#copy").addEventListener("click", async () => {
      const url = location.href;
      try { await navigator.clipboard.writeText(url); Share.toast("Link copied"); } catch (e) { $("#link").select(); Share.toast("Press Ctrl+C (or ⌘C) to copy the link"); }
    });
    $("#link").addEventListener("focus", () => $("#link").select());
    $("#embed-copy").addEventListener("click", async () => {
      const code = embedCode();
      $("#embed-code").value = code;
      try { await navigator.clipboard.writeText(code); Share.toast("Embed code copied"); } catch (e) { $("#embed-code").select(); Share.toast("Press Ctrl+C (or ⌘C) to copy the code"); }
    });
    $("#embed-code").addEventListener("focus", () => $("#embed-code").select());
    $("#sheet-open").addEventListener("click", () => sheet(true));
    $("#sheet-done").addEventListener("click", () => sheet(false));
    $("#scrim").addEventListener("click", () => sheet(false));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && $("#controls").classList.contains("is-open") && !e.defaultPrevented) {
        if (!$("#filter-panel").hidden && $("#filter-panel").contains(document.activeElement)) { closeFilter(); $("#chips .bchip--add")?.focus(); return; }
        sheet(false);
      }
    });
    const phoneChange = () => { if (!PHONE.matches) sheet(false, false); else $("#controls").inert = !$("#controls").classList.contains("is-open"); };
    PHONE.addEventListener ? PHONE.addEventListener("change", phoneChange) : PHONE.addListener(phoneChange);
    phoneChange();
  }

  function syncControls(res) {
    const count = M[S.m].kind === "median" ? "median" : S.m;
    document.querySelectorAll("[data-count]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.count === count)));
    $("#median-wrap").hidden = count !== "median";
    if (count === "median") $("#median").value = S.m;
    $("#by").value = S.by;
    $("#split").innerHTML = `<option value="">None</option>` + Object.keys(V).filter((k) => k !== S.by).map((k) => `<option value="${k}">${esc(V[k].label)}</option>`).join("");
    $("#split").value = S.split || "";
    const housesOk = S.m === "homes";
    $("#houses").checked = S.houses && housesOk;
    $("#houses").disabled = !housesOk;
    $("#houses").closest("label").classList.toggle("is-off", !housesOk);
    $("#houses").closest("label").title = housesOk ? "" : "Houses and ADUs built one at a time count as homes, never as projects.";
    $("#stalled").setAttribute("aria-pressed", String(!S.stalled));
    $("#stalled span").textContent = `Hide ${Stages.phrase("Stalled")}`;
    $("#from").value = S.from;
    $("#to").value = S.to;

    // Filter chips.
    $("#chips").innerHTML = Object.entries(S.filters).map(([k, keep]) => {
      const total = filterValues(k).length;
      const what = keep.length === 1 ? labelOf(k, keep[0]) : `${keep.length} of ${total}`;
      return `<span class="bchip"><button type="button" class="bchip__edit" data-edit="${k}">${esc(V[k].label)}: ${esc(what)}<span class="visually-hidden"> (change)</span></button><button type="button" class="bchip__x" data-remove="${k}" aria-label="Remove the ${esc(V[k].label.toLowerCase())} filter">✕</button></span>`;
    }).join("") + `<button type="button" class="bchip bchip--add" data-edit="">+ Add a filter</button>`;

    // Chart types.
    document.querySelectorAll(".btype").forEach((b) => {
      const fit = fitsNow(b.dataset.type, res);
      b.setAttribute("aria-pressed", String(b.dataset.type === TYPE_NOW));
      b.setAttribute("aria-disabled", String(!fit.ok));
      b.title = fit.ok ? "" : fit.why;
      if (fit.ok) b.removeAttribute("aria-describedby"); else b.setAttribute("aria-describedby", "why");
    });

    // Show: Top N and sorting for ranked breakdowns; each quarter or a running total over time.
    const show = [];
    if (V[S.by].time) {
      if (additive(res)) show.push(group("Over time", "run", S.run, [["each", "Each quarter"], ["total", "Running total"]]));
    } else {
      if (ranked()) show.push(group("How many", "n", S.n, [["10", "Top 10"], ["25", "Top 25"], ["all", "All"]]));
      const sorts = V[S.by].order ? [["natural", "In order"], ["value", "Largest"], ["label", "A–Z"]] : [["value", "Largest"], ["label", "A–Z"]];
      show.push(group("Sort", "sort", res.sort, sorts));
    }
    $("#show").innerHTML = show.join("");
    $("#show-wrap").hidden = !show.length;
  }

  function group(label, k, value, options) {
    return `<div class="measure" role="group" aria-label="${esc(label)}">${options.map(([v, l]) =>
      `<button type="button" data-k="${k}" data-v="${v}" aria-pressed="${v === value}">${esc(l)}</button>`).join("")}</div>`;
  }

  // The filter panel: a variable, then its values as checkboxes, with counts.
  function filterValues(k) {
    const res = CD.crosstab(PROJECTS, HOMES, { by: k, measure: "projects", houses: false, sort: V[k].order || V[k].time ? "natural" : "label" });
    return res.rows.filter((r) => r.n > 0 || !V[k].time).map((r) => ({ key: r.key, label: r.label, n: r.n }));
  }
  function openFilter(k) {
    const panel = $("#filter-panel");
    const keys = Object.keys(V);
    const pick = k || keys.find((x) => !S.filters[x] && x !== "quarter") || "stage";
    const vals = filterValues(pick);
    const keep = new Set(S.filters[pick] || []);
    panel.innerHTML = `<label class="select"><span class="select__label">Filter by</span><select id="filter-var">${keys.filter((x) => x !== "quarter").map((x) => `<option value="${x}"${x === pick ? " selected" : ""}>${esc(V[x].label)}</option>`).join("")}</select></label>
      <div class="bfilter__list" role="group" aria-label="${esc(V[pick].label)} values to keep">${vals.map((v) =>
        `<label class="bcheck"><input type="checkbox" value="${esc(v.key)}"${keep.has(v.key) ? " checked" : ""}> <span>${esc(v.label)} <small>${fmt(v.n)}</small></span></label>`).join("")}</div>
      <p class="bfilter__foot"><button type="button" class="linkbtn" id="filter-all">All</button> · <button type="button" class="linkbtn" id="filter-none">None</button> <button type="button" class="button bfilter__done" id="filter-done">Done</button></p>`;
    panel.hidden = false;
    panel.dataset.var = pick;
    const apply = () => {
      const got = [...panel.querySelectorAll("input[type=checkbox]:checked")].map((x) => x.value);
      if (!got.length || got.length === vals.length) delete S.filters[pick];
      else S.filters[pick] = got;
      render();
    };
    panel.querySelectorAll("input[type=checkbox]").forEach((x) => x.addEventListener("change", apply));
    $("#filter-var").addEventListener("change", () => openFilter($("#filter-var").value));
    $("#filter-all").addEventListener("click", () => { panel.querySelectorAll("input").forEach((x) => { x.checked = true; }); apply(); });
    $("#filter-none").addEventListener("click", () => { panel.querySelectorAll("input[type=checkbox]").forEach((x) => { x.checked = false; }); delete S.filters[pick]; render(); });
    $("#filter-done").addEventListener("click", () => { closeFilter(); $("#chips .bchip--add")?.focus(); });
    (panel.querySelector("input[type=checkbox]") || panel.querySelector("select")).focus();
  }
  function closeFilter() { const p = $("#filter-panel"); p.hidden = true; p.innerHTML = ""; }

  // ---- downloads ------------------------------------------------------------------------

  const SVG_W = 1200, PAD = 48, DFS = 17;
  let LOGO_INNER = "", fontCss = null;

  function frame() {
    const c = colors(true), res = RES;
    const W = SVG_W - 2 * PAD;
    const parts = [];
    let y = PAD + 6;
    wrapText($("#hed").textContent, 30, W, 700).forEach((line) => { y += 30; parts.push(T(PAD, y, line, { size: 30, weight: 700, fill: c.ink })); y += 6; });
    const sub = $("#sub").textContent.trim();
    if (sub) wrapText(sub, 18, W).forEach((line) => { y += 26; parts.push(T(PAD, y, line, { size: 18, fill: c.ink2 })); });
    y += 20;
    const isTable = TYPE_NOW === "table" || TYPE_NOW === "heatmap";
    const drawn = DRAW[TYPE_NOW](res, { W, fs: DFS, c });
    let items = isTable ? [] : legendItems(res, TYPE_NOW, c, drawn);
    if (TYPE_NOW === "waffle") items = items.concat([{ label: `Each square: ${plural(drawn.unit, unitOf(res.measure)[0], unitOf(res.measure)[1])}`, color: null }]);
    if (TYPE_NOW === "heatmap") {
      const bins = heatBins(tableModel(res).max, res.measure);
      items = c.seq.map((col, i) => ({ label: bins[i], color: col }));
    }
    if (items.length) {
      let x = PAD;
      y += 6;
      items.forEach((it) => {
        const w = (it.color ? 20 : 0) + tw(it.label, 16) + 24;
        if (x + w > SVG_W - PAD && x > PAD) { x = PAD; y += 26; }
        if (it.color) parts.push(R(x, y - 12, 13, 13, it.color));
        parts.push(T(x + (it.color ? 20 : 0), y, it.label, { size: 16, fill: c.ink2 }));
        x += w;
      });
      y += 24;
    }
    parts.push(`<g transform="translate(${PAD},${y.toFixed(1)})">${drawn.svg}</g>`);
    y += drawn.h + 26;
    const note = $("#note").textContent.trim();
    const lines = [note ? `Note: ${note}` : "", ...(RES.locked || []), sourceLine()].filter(Boolean);
    lines.forEach((text) => wrapText(text, 15, W).forEach((line) => { parts.push(T(PAD, y, line, { size: 15, fill: c.muted })); y += 21; }));
    y += 16;
    parts.push(R(PAD, y, W, 1.5, c.ink));
    y += 40;
    let x = PAD;
    if (LOGO_INNER) { parts.push(`<svg x="${PAD}" y="${y - 29}" width="38" height="38" viewBox="0 0 1000 1000">${LOGO_INNER}</svg>`); x += 50; }
    parts.push(T(x, y, "Spokane in Progress", { size: 22, weight: TYPE.displayWeight || 600, fill: c.ink, family: TYPE.display }));
    parts.push(T(SVG_W - PAD, y, "PROJECTS.SPOKANERISING.COM", { size: 15, weight: 600, fill: c.ink2, anchor: "end" }));
    const h = Math.ceil(y + PAD - 8);
    return { h, body: parts.join(""), c };
  }

  function chartSvg(fonts = "") {
    const { h, body, c } = frame();
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${SVG_W}" height="${h}" viewBox="0 0 ${SVG_W} ${h}">` +
      (fonts ? `<style>${fonts}</style>` : "") +
      `<rect width="100%" height="100%" fill="${c.paper}"/><rect width="100%" height="8" fill="${c.accent}"/>${body}</svg>`;
  }

  // The site's typefaces inside the image, so a PNG never falls back to a system font.
  async function embeddedFonts() {
    if (fontCss !== null) return fontCss;
    fontCss = "";
    try {
      const href = [...document.querySelectorAll('link[rel="stylesheet"]')].map((l) => l.href).find((h) => /\/fonts\.css$/.test(h));
      if (!href) return fontCss;
      const css = await (await fetch(href)).text();
      const blocks = css.match(/@font-face\s*\{[^}]*\}/g) || [];
      const faces = await Promise.all(blocks.map(async (b) => {
        const file = (/url\(\.?\/?([^)]+-latin-[a-z]+-normal\.woff2)\)/.exec(b) || [])[1];
        if (!file) return "";
        const buf = await (await fetch(new URL(file, href))).arrayBuffer();
        let bin = "";
        new Uint8Array(buf).forEach((ch) => { bin += String.fromCharCode(ch); });
        return b.replace(/src:[^;]+;/, `src: url(data:font/woff2;base64,${btoa(bin)}) format('woff2');`);
      }));
      fontCss = faces.join("\n");
    } catch (e) { fontCss = ""; }
    return fontCss;
  }

  async function chartPng() {
    await Share.fontsReady();
    const fonts = await Promise.race([embeddedFonts(), new Promise((r) => setTimeout(() => r(""), 4000))]);
    const svg = chartSvg(fonts);
    const img = new Image();
    const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
    try {
      await new Promise((resolve, reject) => {
        img.onload = resolve;
        img.onerror = () => reject(new Error("the chart image didn't draw"));
        setTimeout(() => reject(new Error("the chart image took too long")), 10000);
        img.src = url;
      });
      const canvas = document.createElement("canvas");
      canvas.width = img.width * 2;
      canvas.height = img.height * 2;
      const ctx = canvas.getContext("2d");
      ctx.scale(2, 2);
      ctx.drawImage(img, 0, 0);
      return canvas;
    } finally { URL.revokeObjectURL(url); }
  }

  function csvText() {
    const res = RES, m = res.measure;
    const cols = [{ label: V[res.by].label, value: (r) => r.label }];
    if (res.split) res.cols.forEach((col, j) => cols.push({ label: col.label, value: (r) => (r.cells[j].value == null ? "" : r.cells[j].value) }));
    cols.push({ label: res.split ? `Total (${M[m].label.toLowerCase()})` : M[m].label, value: (r) => (r.value == null ? "" : r.value) });
    if (TYPE_NOW === "map" && additive(res) && HH) {
      cols.push({ label: "Households (estimate)", value: (r) => (r.unknown ? "" : hhOf(res, r.key) ?? "") });
      cols.push({ label: "Per 1,000 households", value: (r) => { const v = r.unknown ? null : rateOf(res, r); return v == null ? "" : Math.round(v * 10) / 10; } });
    }
    cols.push({ label: "Records", value: (r) => r.n });
    cols.push({ label: "Fewer than 3", value: (r) => (r.thin ? "yes" : "") });
    // A plain table, header row first, nothing else: notes above or below the
    // rows break spreadsheets and scripts (claude/plan-downloads.md). The
    // source, date and license travel in the image, the SVG and the filename.
    return Share.toCsv(res.rows, cols);
  }

  const fileName = (ext) => Share.filename(["chart", S.by, S.split ? `by-${S.split}` : ""], ext, BUILT || new Date());

  async function download(kind, button) {
    if (!RES || RES.blocked) return;
    try {
      button.setAttribute("aria-busy", "true");
      if (kind === "png") { await Share.downloadCanvas(await chartPng(), fileName("png"), "image/png"); Share.toast("Chart image saved"); }
      else if (kind === "svg") { Share.downloadText(chartSvg(), fileName("svg"), "image/svg+xml"); Share.toast("Chart SVG saved"); }
      else { Share.downloadText(csvText(), fileName("csv"), "text/csv"); Share.toast("Chart data saved"); }
    } catch (e) {
      console.warn(e);
      Share.toast("Couldn’t save the chart. Please try again.");
    } finally { button.removeAttribute("aria-busy"); }
  }

  // ---- start ----------------------------------------------------------------------------

  async function start() {
    S = readState();
    if (EMBED) {
      const theme = new URLSearchParams(location.search).get("theme");
      if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
    } else buildControls();
    try {
      const [p, h] = await Promise.all([
        fetch("/projects.json", { cache: "no-store" }).then((r) => r.json()),
        fetch("/houses.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : { homes: [] })).catch(() => ({ homes: [] })),
      ]);
      PROJECTS = p.projects || [];
      HOMES = h.homes || [];
      BUILT = p.builtAt ? new Date(p.builtAt) : null;
    } catch (e) {
      $("#plot").innerHTML = `<p class="builder__blocked">Couldn’t load the data. Check your connection and reload the page.</p>`;
      return;
    }
    if (EMBED !== "map") render();   // the map embed waits for its outlines
    const unmapped = () => { if (EMBED === "map") $("#plot").innerHTML = `<p class="builder__blocked">Couldn’t load the map. Reload the page to try again.</p>`; };
    Promise.all([
      fetch("/boundaries.geojson").then((r) => (r.ok ? r.json() : null)),
      fetch("/layers/meta.json").then((r) => (r.ok ? r.json() : null)),
    ]).then(([geo, meta]) => {
      const hh = meta && meta._households;
      if (geo && hh && Object.keys(hh.hoods || {}).length) { GEO = geo; HH = hh; render(); } else unmapped();
    }).catch(unmapped);
    const logo = getComputedStyle(document.documentElement).getPropertyValue("--logo-src").trim().replace(/^["']|["']$/g, "");
    if (logo && !EMBED) fetch(logo).then((r) => (r.ok ? r.text() : "")).then((svg) => { LOGO_INNER = svg.trim().replace(/^<svg[^>]*>/, "").replace(/<\/svg>$/, ""); }).catch(() => {});
    let width = $("#plot").clientWidth;
    if ("ResizeObserver" in window) {
      new ResizeObserver(() => {
        const w = $("#plot").clientWidth;
        if (Math.abs(w - width) > 4 && RES) { width = w; drawPage(RES); }
      }).observe($("#plot"));
    }
    document.addEventListener("themechange", () => { if (RES) drawPage(RES); });
  }

  window.ChartBuilder = { state: () => S, result: () => RES, type: () => TYPE_NOW, svg: () => chartSvg(), csv: () => csvText() };
  start();
})();
