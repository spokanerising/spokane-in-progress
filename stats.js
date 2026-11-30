// Spokane in Progress — Stats page (stats.html).
// Reads the same projects.json as the map and draws plain HTML charts, so the
// numbers here always match the map's. No chart library.

const STAGE_ORDER = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete", "Stalled"];
const PIPELINE = ["Applied", "Approved", "Under Construction"];

const MIDDLE_TYPES = ["Duplex", "Triplex or fourplex", "Fiveplex or sixplex", "Townhomes", "Cottage housing"];
const OTHER_TYPES = ["Apartments", "House + ADU", "Conversion or addition", "Senior & group living"];
const UNKNOWN_TYPE = "Not yet known";
// Same order as the map's zoning filter (app.js).
const ZONE_GROUPS = ["Residential", "Centers & Corridors", "Commercial & mixed use", "Downtown", "Industrial", "Other"];

const SIZES = [
  { label: "2–4 homes", test: (u) => u >= 2 && u <= 4 },
  { label: "5–19 homes", test: (u) => u >= 5 && u <= 19 },
  { label: "20–99 homes", test: (u) => u >= 20 && u <= 99 },
  { label: "100 or more homes", test: (u) => u >= 100 },
  { label: "Size not reported", test: (u) => !(u > 0) },
];

const AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];

// Replaced by the stages in projects.json once it loads; until then, the brand.css copies.
let STAGES = STAGE_ORDER.map((name, i) => ({ name, color: getComputedStyle(document.documentElement).getPropertyValue(`--stage-${i}`).trim() }));
let projects = [];
let builtAt = null;

// --------------------------------------------------------------------------

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => Number(n).toLocaleString("en-US");
const plural = (n, one, many) => `${fmt(n)} ${n === 1 ? one : many}`;
const units = (p) => (p.units > 0 ? p.units : 0);
const sumUnits = (list) => list.reduce((s, p) => s + units(p), 0);
// An unknown stage falls back to the last stage color (Stalled's gray), as on the map.
const colorOf = (stage) => (STAGES.find((s) => s.name === stage) || {}).color || getComputedStyle(document.documentElement).getPropertyValue("--stage-5").trim();
const typeOf = (p) => p.buildingType || UNKNOWN_TYPE;

// What the bars count (issue #98): homes, as always, or projects (?count=projects),
// since a few very large buildings dominate the homes view.
let COUNT = new URLSearchParams(location.search).get("count") === "projects" ? "projects" : "homes";
const byProjects = (list) => list.length;
const byCount = () => (COUNT === "projects" ? byProjects : sumUnits);
const countNoun = () => COUNT;                       // "homes" / "projects"
const countWord = (n, m = COUNT) => (m === "projects" ? plural(n, "project", "projects") : plural(n, "home", "homes"));
// How the ranked charts are ordered and how many rows they show.
const VIEW = { hood: "homes", hoodAll: false, top: 10, zone: "grouped" };
const stageSlug = (name) => String(name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const firstFiled = (p) => ((p.permits || []).map((x) => x.opened).filter(Boolean).sort()[0] || "");

function apDate(value) {
  if (!value) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value));
  const d = m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(value);
  return isNaN(d) ? String(value) : `${AP_MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
}

// A chart's numbers as a table for screen readers; the drawing beside it is
// marked aria-hidden. (WCAG 1.1.1: a picture's text alternative carries its data.)
function srTable(caption, head, rows) {
  // Wrapped: a table ignores the 1px width of .visually-hidden and would widen the page.
  return `<div class="visually-hidden"><table><caption>${esc(caption)}</caption>
    <thead><tr>${head.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((r) => `<tr><th scope="row">${esc(r[0])}</th>${r.slice(1).map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

const sourceLine = () =>
  `Source: City of Spokane permit records, compiled by Spokane in Progress. Data as of ${apDate(builtAt)}.`;

// --------------------------------------------------------------------------
// Stacked horizontal bars: one row per group, segments by stage, homes.

function stackedBars({ id, slug, title, rows, note, counts = true, measure = byCount(), controls = "" }) {
  const homesOnly = measure === sumUnits;
  const unit = homesOnly ? "homes" : COUNT;
  if (id) {
    // Each row's group, for the data download ("Middle housing" for a duplex).
    let group = "";
    const tagged = rows.map((r) => { if (r.header) group = r.label; return { ...r, group: r.indent ? group : "" }; });
    CHARTS[id] = { kind: "stacked", slug, title, rows: tagged, note, counts, measure, unit, csv: stackedCsv(tagged),
      dek: unit === "projects" ? "Bars count projects, not homes." : "" };
  }
  const max = Math.max(1, ...rows.filter((r) => !r.header).map((r) => measure(r.items)));
  const body = rows
    .map((r, ri) => {
      if (r.header) {
        return `<div class="bars__group">${esc(r.label)}<span>${plural(sumUnits(r.items), "home", "homes")} · ${plural(r.items.length, "project", "projects")}</span></div>`;
      }
      const total = measure(r.items);
      const segs = STAGES.map((s, si) => {
        const n = measure(r.items.filter((p) => p.status === s.name));
        return n
          ? `<span class="bars__seg" data-row="${ri}" data-s="${si}" style="width:${(100 * n) / max}%;background:${s.color}"></span>`
          : "";
      }).join("");
      const split = STAGES.map((st) => [st.name, measure(r.items.filter((p) => p.status === st.name))]).filter(([, n]) => n)
        .map(([name, n]) => `${fmt(n)} ${name.toLowerCase()}`).join(", ");
      const missing = unit === "homes" ? r.items.filter((p) => !(p.units > 0)).length : 0;
      const label = r.href ? `<a href="${esc(r.href)}">${esc(r.label)}</a>` : esc(r.label);
      // The side column gives the other count: projects beside homes, homes beside projects.
      const side = unit === "projects" ? plural(sumUnits(r.items), "home", "homes") : plural(r.items.length, "project", "projects");
      const one = unit === "projects" ? "project" : "home", many = unit;
      return `<div class="bars__row${r.indent ? " bars__row--indent" : ""}${counts ? "" : " bars__row--nocount"}" data-key="${esc(r.label)}">
          <div class="bars__label">${label}${r.sub ? `<small>${esc(r.sub)}</small>` : ""}</div>
          <div class="bars__track">${segs}<span class="bars__value"><b>${fmt(total)}</b><span class="visually-hidden"> ${total === 1 ? one : many}${split ? ` (${split})` : ""}</span>${missing ? `<small> +${missing} not reported</small>` : ""}</span></div>
          ${counts ? `<div class="bars__n">${side}</div>` : ""}
        </div>`;
    })
    .join("");
  // One tab stop per chart; the arrow keys move between its bars (Card, below).
  const explore = id ? ` data-chart="${esc(id)}" tabindex="0" aria-describedby="bars-help"` : "";
  return `<figcaption class="chart__title">${esc(title)}</figcaption>
    ${controls}
    <div class="bars"${explore}>${body}</div>
    <p class="source">${note ? `Note: ${esc(note)} ` : ""}${esc(sourceLine())}</p>`;
}

// Columns: projects first filed each quarter.
function quarterColumns() {
  const quarter = (iso) => `${iso.slice(0, 4)}-Q${Math.floor((+iso.slice(5, 7) - 1) / 3) + 1}`;
  const dated = projects.filter((p) => firstFiled(p));
  if (!dated.length) return "";
  const keys = [];
  const first = firstFiled(dated.reduce((a, b) => (firstFiled(a) < firstFiled(b) ? a : b)));
  let y = +first.slice(0, 4);
  let q = Math.floor((+first.slice(5, 7) - 1) / 3) + 1;
  const last = quarter(builtAt.toISOString().slice(0, 10));
  for (;;) {
    const k = `${y}-Q${q}`;
    keys.push(k);
    if (k === last || keys.length > 40) break;
    q += 1;
    if (q > 4) { q = 1; y += 1; }
  }
  const byQ = Object.fromEntries(keys.map((k) => [k, dated.filter((p) => quarter(firstFiled(p)) === k)]));
  const max = Math.max(1, ...keys.map((k) => byQ[k].length));
  const partialFirst = !/-(01|04|07|10)-0[1-7]$/.test(first) ? keys[0] : null;
  const missingDates = projects.length - dated.length;
  CHARTS.quarter = {
    kind: "quarter", slug: "filings-by-quarter",
    title: "Projects first filed with the city, by quarter",
    note: `Counts projects still on the map, by the date of their earliest city record (a pre-development meeting counts). The city’s public permit map keeps about three years of records; the first and last quarters shown are partial (lighter), and ${plural(missingDates, "project has", "projects have")} no filing date.`,
    cols: keys.map((k) => {
      const [yy, qq] = k.split("-");
      const list = byQ[k];
      return { key: k, q: qq, year: yy, showYear: qq === "Q1" || k === keys[0], projects: list.length,
               middle: list.filter((p) => p.middleHousing).length, homes: sumUnits(list), partial: k === last || k === partialFirst };
    }),
  };
  CHARTS.quarter.csv = { rows: CHARTS.quarter.cols, columns: [
    { label: "quarter", value: (c) => c.key }, { label: "projects", value: (c) => c.projects },
    { label: "middle_housing_projects", value: (c) => c.middle }, { label: "homes", value: (c) => c.homes },
    { label: "partial_quarter", value: (c) => (c.partial ? "yes" : "no") }] };
  const cols = keys
    .map((k) => {
      const list = byQ[k];
      const mid = list.filter((p) => p.middleHousing).length;
      const partial = k === last || k === partialFirst;
      const [yy, qq] = k.split("-");
      return `<div class="cols__col${partial ? " cols__col--partial" : ""}" title="${qq} ${yy}: ${plural(list.length, "project", "projects")}, ${plural(sumUnits(list), "home", "homes")}${partial ? " (partial quarter)" : ""}">
          <span class="cols__n">${list.length || ""}</span>
          <span class="cols__bar" style="height:${(100 * list.length) / max}%">
            <span class="cols__mid" style="height:${list.length ? (100 * mid) / list.length : 0}%"></span>
          </span>
          <span class="cols__q">${qq}${qq === "Q1" || k === keys[0] ? `<br>${yy}` : ""}</span>
        </div>`;
    })
    .join("");
  return `<figcaption class="chart__title">Projects first filed with the city, by quarter</figcaption>
    <ul class="legend legend--small">
      <li><i style="background:var(--chart)"></i>Middle housing</li>
      <li><i style="background:var(--other)"></i>Other housing</li>
    </ul>
    <div class="cols" aria-hidden="true">${cols}</div>
    ${srTable("Projects first filed with the city, by quarter", ["Quarter", "Projects", "Middle housing projects", "Homes"],
      CHARTS.quarter.cols.map((c) => [`${c.q} ${c.year}${c.partial ? " (partial)" : ""}`, fmt(c.projects), fmt(c.middle), fmt(c.homes)]))}
    <p class="source">Note: Counts projects still on the map, by the date of their earliest city record (a pre-development meeting counts). The city’s public permit map keeps about three years of records; the first and last quarters shown are partial, and ${plural(projects.length - dated.length, "project has", "projects have")} no filing date. ${esc(sourceLine())}</p>`;
}

function sizeTable() {
  const total = sumUnits(projects);
  CHARTS.size = {
    kind: "size", slug: "by-size", title: "Projects and homes by project size",
    note: "Size counts every home in a project, across all its buildings, at every stage.",
    rows: SIZES.map((s) => {
      const list = projects.filter((p) => s.test(p.units));
      const homes = sumUnits(list);
      return { label: s.label, projects: list.length, homes, share: total ? homes / total : 0 };
    }),
  };
  CHARTS.size.csv = { rows: CHARTS.size.rows, columns: [
    { label: "size", value: (r) => r.label }, { label: "projects", value: (r) => r.projects },
    { label: "homes", value: (r) => r.homes }, { label: "share_of_homes", value: (r) => r.share.toFixed(4) }] };
  const rows = SIZES.map((s) => {
    const list = projects.filter((p) => s.test(p.units));
    const homes = sumUnits(list);
    return `<tr><th scope="row">${esc(s.label)}</th><td>${fmt(list.length)}</td><td>${list.length && homes ? fmt(homes) : "–"}</td>
      <td class="share"><span style="width:${total ? (100 * homes) / total : 0}%"></span>${total && homes ? `${Math.round((100 * homes) / total)}%` : ""}</td></tr>`;
  }).join("");
  return `<figcaption class="chart__title">Projects and homes by project size</figcaption>
    <table class="table">
      <thead><tr><th scope="col">Size</th><th scope="col">Projects</th><th scope="col">Homes</th><th scope="col">Share of homes</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <p class="source">Note: Size counts every home in a project, across all its buildings, at every stage. ${esc(sourceLine())}</p>`;
}

// "Residential zones hold 49% of the homes; commercial and mixed-use zones, 34%"
function zoneTitle(groupHomes, total, noun = "homes") {
  const pct = (n) => Math.round((100 * n) / Math.max(1, total));
  const name = (g) => g.replace(" & ", " and ").replace(/^[A-Z]/, (c) => c).replace(/(?<=.)\b([A-Z])/g, (c) => c.toLowerCase());
  const [a, b] = groupHomes.filter(([, n]) => n > 0);
  if (!a) return `${noun[0].toUpperCase()}${noun.slice(1)} by zoning`;
  if (pct(a[1]) > 50 || !b) return `${pct(a[1])}% of the ${noun} are in ${name(a[0]).toLowerCase()} zones`;
  return `${name(a[0])} zones hold ${pct(a[1])}% of the ${noun}; ${name(b[0]).toLowerCase()} zones, ${pct(b[1])}%`;
}

// --------------------------------------------------------------------------
// Density: one dot per project on a log scale of homes per acre.

const DENSITY_TICKS = [2, 5, 10, 20, 50, 100, 200, 500, 1000];

function densityScale(values) {
  const lo = Math.min(...values), hi = Math.max(...values);
  const min = [...DENSITY_TICKS].reverse().find((v) => v <= lo) || DENSITY_TICKS[0];
  const max = DENSITY_TICKS.find((v) => v >= hi) || DENSITY_TICKS[DENSITY_TICKS.length - 1];
  const a = Math.log(min), b = Math.log(max);
  return { min, max, x: (v) => (Math.log(Math.min(Math.max(v, min), max)) - a) / (b - a),
           ticks: DENSITY_TICKS.filter((v) => v >= min && v <= max) };
}

// Dots that would overlap stack up and down from the center line.
function beeswarm(items, x, binW) {
  const bins = new Map();
  return items.map((it) => {
    const pos = x(it.value);
    const k = Math.round(pos / binW);
    const n = bins.get(k) || 0;
    bins.set(k, n + 1);
    return { ...it, pos, row: n === 0 ? 0 : (n % 2 ? 1 : -1) * Math.ceil(n / 2) };
  });
}

const median = (list) => {
  const v = [...list].sort((a, b) => a - b), m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
};

function densityStrip() {
  const list = projects.filter((p) => Number.isFinite(p.homesPerAcre) && p.homesPerAcre > 0)
    .sort((a, b) => a.homesPerAcre - b.homesPerAcre);
  if (list.length < 5) return "";
  const values = list.map((p) => p.homesPerAcre);
  const sc = densityScale(values);
  const med = median(values);
  const round = (v) => (v >= 20 ? Math.round(v) : Math.round(v * 10) / 10);
  const title = `Half of these projects build fewer than ${fmt(round(med))} homes per acre`;
  const note = `One dot per project with both a unit count and a known site size (${plural(list.length, "project", "projects")} of ${fmt(projects.length)}). Site size is the combined area of the project’s county parcels. The scale is logarithmic: each step is a multiple, not an equal amount.`;
  const dots = beeswarm(list.map((p) => ({ p, value: p.homesPerAcre })), sc.x, 0.012);
  CHARTS.density = { kind: "strip", slug: "homes-per-acre", title, note, dots, scale: sc, median: med,
    csv: { rows: list, columns: [
      { label: "project", value: (p) => p.name }, { label: "id", value: (p) => p.id },
      { label: "stage", value: (p) => p.status }, { label: "homes", value: (p) => p.units },
      { label: "acres", value: (p) => p.acres }, { label: "homes_per_acre", value: (p) => p.homesPerAcre },
      { label: "zone", value: (p) => p.zoneBase || "" }] } };
  const rows = Math.max(1, ...dots.map((d) => Math.abs(d.row)));
  const step = 9;
  const height = Math.max(60, (2 * rows + 1) * step + 12);
  const pts = dots.map((d) => `<a class="strip__dot" href="p/${encodeURIComponent(d.p.id)}/" tabindex="-1" data-id="${esc(d.p.id)}" data-s="${STAGES.findIndex((st) => st.name === d.p.status)}" style="left:${(100 * d.pos).toFixed(2)}%;top:calc(50% + ${d.row * step}px);background:${colorOf(d.p.status)}"></a>`).join("");
  // The same projects as a list of links: the way in for keyboards and screen
  // readers, and a full-size target for every dot (WCAG 2.5.8).
  const listing = `<details class="explain strip__list"><summary>All ${plural(list.length, "project", "projects")}, by homes per acre</summary>
    <ol>${list.map((p) => `<li><a href="p/${encodeURIComponent(p.id)}/">${esc(p.name)}</a> <span>${fmt(round(p.homesPerAcre))} homes per acre · ${plural(p.units, "home", "homes")} on ${fmt(p.acres)} acres</span></li>`).join("")}</ol>
  </details>`;
  const ticks = sc.ticks.map((v) => `<span class="strip__tick" style="left:${(100 * sc.x(v)).toFixed(2)}%">${fmt(v)}</span>`).join("");
  return `<figcaption class="chart__title">${esc(title)}</figcaption>
    <p class="visually-hidden">Median: ${fmt(round(med))} homes per acre, across ${plural(list.length, "project", "projects")}, from ${fmt(round(values[0]))} to ${fmt(round(values[values.length - 1]))}. The projects are listed below.</p>
    <div class="strip" aria-hidden="true">
      <div class="strip__plot" style="height:${height}px">
        <span class="strip__median" style="left:${(100 * sc.x(med)).toFixed(2)}%"><span>Median ${fmt(round(med))}</span></span>
        ${pts}
      </div>
      <div class="strip__axis">${ticks}</div>
      <p class="strip__unit">Homes per acre</p>
    </div>
    ${listing}
    <p class="source">Note: ${esc(note)} ${esc(sourceLine())}</p>`;
}

function stripSvg(spec) {
  const w = SVG_W - 2 * PAD - 20, x0 = PAD + 10;
  const rows = Math.max(1, ...spec.dots.map((d) => Math.abs(d.row)));
  const step = 15, r = 6.5;
  const plotH = Math.max(90, (2 * rows + 1) * step + 30);
  return frame(spec, (parts, y) => {
    const present = STAGES.filter((s) => spec.dots.some((d) => d.p.status === s.name));
    y = legendRow(parts, y, present.map((s) => ({ label: s.name, color: s.color }))) + 16;
    const mid = y + plotH / 2;
    const mx = x0 + w * spec.scale.x(spec.median);
    parts.push(`<rect x="${mx.toFixed(1)}" y="${y}" width="1.5" height="${plotH}" fill="${INK}"/>`);
    parts.push(t(mx + 6, y + 14, `Median ${fmt(Math.round(spec.median))}`, { size: 15, weight: 600 }));
    spec.dots.forEach((d) => {
      parts.push(`<circle cx="${(x0 + w * d.pos).toFixed(1)}" cy="${(mid + d.row * step).toFixed(1)}" r="${r}" fill="${colorOf(d.p.status)}" stroke="${PAPER}" stroke-width="1"/>`);
    });
    const base = y + plotH;
    parts.push(`<rect x="${PAD}" y="${base}" width="${SVG_W - 2 * PAD}" height="1.5" fill="${INK}"/>`);
    spec.scale.ticks.forEach((v) => {
      const tx = x0 + w * spec.scale.x(v);
      parts.push(`<rect x="${tx.toFixed(1)}" y="${base}" width="1" height="7" fill="${INK}"/>`);
      parts.push(t(tx, base + 26, fmt(v), { size: 15, fill: MUTED, anchor: "middle" }));
    });
    parts.push(t(x0 + w / 2, base + 50, "Homes per acre", { size: 15, fill: MUTED, anchor: "middle" }));
    return base + 56;
  });
}

// --------------------------------------------------------------------------
// Middle housing: its share of projects against its share of homes.

function middleShare() {
  const counted = projects.filter((p) => p.units > 0);
  if (!counted.length) return "";
  const mid = counted.filter((p) => p.middleHousing);
  const shareP = mid.length / counted.length, shareH = sumUnits(mid) / Math.max(1, sumUnits(counted));
  const pct = (v) => Math.round(100 * v);
  const title = `Middle housing is ${pct(shareP)}% of projects but ${pct(shareH)}% of homes`;
  const note = `Counts the ${plural(counted.length, "project", "projects")} with a unit count, at every stage. Middle housing follows Washington’s definition: duplexes through sixplexes, townhouses, stacked flats, courtyard apartments and cottage housing.`;
  const rows = [
    { label: "Share of projects", part: mid.length, whole: counted.length, share: shareP, unit: ["project", "projects"] },
    { label: "Share of homes", part: sumUnits(mid), whole: sumUnits(counted), share: shareH, unit: ["home", "homes"] },
  ];
  CHARTS.middle = { kind: "share", slug: "middle-housing-share", title, note, rows,
    csv: { rows, columns: [
      { label: "measure", value: (r) => r.label }, { label: "middle_housing", value: (r) => r.part },
      { label: "total", value: (r) => r.whole }, { label: "share", value: (r) => r.share.toFixed(4) }] } };
  const body = rows.map((r) => `<div class="share__row">
      <div class="share__label">${esc(r.label)}</div>
      <div class="share__track"><span class="share__part" style="width:${(100 * r.share).toFixed(1)}%"></span></div>
      <div class="share__value"><b>${pct(r.share)}%</b> <small>${fmt(r.part)} of ${plural(r.whole, ...r.unit)}</small></div>
    </div>`).join("");
  return `<figcaption class="chart__title">${esc(title)}</figcaption>
    <ul class="legend legend--small">
      <li><i style="background:var(--chart)"></i>Middle housing</li>
      <li><i style="background:var(--other)"></i>Other housing</li>
    </ul>
    <div class="share">${body}</div>
    <p class="source">Note: ${esc(note)} ${esc(sourceLine())}</p>`;
}

function shareSvg(spec) {
  const labelW = 260, valueW = 300, barW = SVG_W - 2 * PAD - labelW - valueW;
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, [{ label: "Middle housing", color: CHART, square: true }, { label: "Other housing", color: OTHER, square: true }]) + 12;
    spec.rows.forEach((r) => {
      parts.push(t(PAD, y + 24, r.label, { size: 18 }));
      const x = PAD + labelW, w = barW * r.share;
      parts.push(`<rect x="${x}" y="${y + 4}" width="${barW}" height="28" fill="${OTHER}"/>`);
      parts.push(`<rect x="${x}" y="${y + 4}" width="${w.toFixed(1)}" height="28" fill="${CHART}"/>`);
      parts.push(t(x + barW + 14, y + 25, `${Math.round(100 * r.share)}%`, { size: 20, weight: 700 }));
      parts.push(t(x + barW + 70, y + 25, `${fmt(r.part)} of ${plural(r.whole, ...r.unit)}`, { size: 15, fill: MUTED }));
      y += 46;
    });
    return y;
  });
}

// --------------------------------------------------------------------------
// The pipeline over time, from the daily log (data/pipeline-history.csv).
// Hidden until the log covers HISTORY_MIN_DAYS, so it never shows a stub.

const HISTORY_MIN_DAYS = 30;
const HISTORY_SERIES = [
  { key: "pipeline", label: "In the permit process", value: (r) => r.applied_homes + r.approved_homes + r.under_construction_homes, color: "ink" },
  { key: "building", label: "Under construction", stage: "Under Construction", value: (r) => r.under_construction_homes },
  { key: "proposed", label: "Proposed (pre-application)", stage: "Pre-Application", value: (r) => r.pre_application_homes },
];

function parseHistory(text) {
  const lines = text.trim().split(/\r?\n/);
  const head = lines.shift().split(",");
  return lines.map((line) => {
    const cells = line.split(",");
    const row = {};
    head.forEach((h, i) => { row[h] = h === "date" ? cells[i] : Number(cells[i]) || 0; });
    return row;
  }).filter((r) => /^\d{4}-\d{2}-\d{2}$/.test(r.date)).sort((a, b) => (a.date < b.date ? -1 : 1));
}

const seriesColor = (s) => (s.stage ? colorOf(s.stage) : "var(--ink)");

async function historyLine() {
  const fig = document.getElementById("chart-history");
  if (!fig) return;
  let rows = [];
  try {
    const res = await fetch("data/pipeline-history.csv", { cache: "no-store" });
    if (res.ok) rows = parseHistory(await res.text());
  } catch (error) { /* no log, no chart */ }
  const days = rows.length ? (new Date(rows[rows.length - 1].date) - new Date(rows[0].date)) / 864e5 + 1 : 0;
  if (days < HISTORY_MIN_DAYS) { fig.hidden = true; return; }
  const first = rows[0], last = rows[rows.length - 1];
  const p0 = HISTORY_SERIES[0].value(first), p1 = HISTORY_SERIES[0].value(last);
  const change = p1 - p0;
  const title = change === 0
    ? `Homes in the permit process have held at ${fmt(p1)} since ${apDate(first.date)}`
    : `Homes in the permit process have ${change > 0 ? "risen" : "fallen"} by ${fmt(Math.abs(change))} since ${apDate(first.date)}`;
  const note = "Counted each morning from the map. Homes without a reported unit count aren’t included. A jump can mean a large project changed stage or was added, or a change in how the map reads the city’s records.";
  CHARTS.history = { kind: "line", slug: "pipeline-over-time", title, note, rows,
    csv: { rows, columns: [{ label: "date", value: (r) => r.date },
      ...HISTORY_SERIES.map((s) => ({ label: `homes_${s.key}`, value: (r) => s.value(r) }))] } };
  fig.hidden = false;
  fig.innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <ul class="legend legend--small">${HISTORY_SERIES.map((s) => `<li><i style="background:${seriesColor(s)}"></i>${esc(s.label)}</li>`).join("")}</ul>
    <div class="linechart" aria-hidden="true">${lineSvgInner(rows, 640, 240, 13, true)}</div>
    ${srTable(`${title} (weekly)`, ["Date", ...HISTORY_SERIES.map((x) => x.label)],
      rows.filter((r, i) => i % 7 === 0 || i === rows.length - 1).map((r) => [apDate(r.date), ...HISTORY_SERIES.map((x) => fmt(x.value(r)))]))}
    <p class="source">Note: ${esc(note)} ${esc(sourceLine())}</p>`;
  chartTools("history");
}

// The plot itself: shared by the page (viewBox scales it) and the download.
function lineSvgInner(rows, w, h, size, standalone) {
  const left = 52, right = 16, top = 10, bottom = 28;
  const pw = w - left - right, ph = h - top - bottom;
  const max = Math.max(10, ...rows.flatMap((r) => HISTORY_SERIES.map((s) => s.value(r))));
  const stepY = [10, 20, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000].find((v) => max / v <= 5) || 10000;
  const yMax = Math.ceil(max / stepY) * stepY;
  const t0 = +new Date(rows[0].date), t1 = Math.max(t0 + 864e5, +new Date(rows[rows.length - 1].date));
  const X = (d) => left + (pw * (+new Date(d) - t0)) / (t1 - t0);
  const Y = (v) => top + ph - (ph * v) / yMax;
  const parts = [];
  for (let v = 0; v <= yMax; v += stepY) {
    parts.push(`<line x1="${left}" x2="${w - right}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" stroke="${v ? RULE : INK}" stroke-width="${v ? 1 : 1.5}"/>`);
    parts.push(`<text x="${left - 8}" y="${(Y(v) + size / 3).toFixed(1)}" font-family="${esc(SANS)}" font-size="${size}" fill="${MUTED}" text-anchor="end">${fmt(v)}</text>`);
  }
  // Month ticks.
  const d = new Date(rows[0].date); d.setDate(1); d.setMonth(d.getMonth() + 1);
  for (; +d <= t1; d.setMonth(d.getMonth() + 1)) {
    const iso = d.toISOString().slice(0, 10), x = X(iso);
    const lab = d.getMonth() === 0 ? `${AP_MONTHS[0]} ${d.getFullYear()}` : AP_MONTHS[d.getMonth()];
    parts.push(`<text x="${x.toFixed(1)}" y="${h - 8}" font-family="${esc(SANS)}" font-size="${size}" fill="${MUTED}" text-anchor="middle">${esc(lab)}</text>`);
  }
  HISTORY_SERIES.forEach((s) => {
    const color = s.stage ? colorOf(s.stage) : INK;
    const path = rows.map((r, i) => `${i ? "L" : "M"}${X(r.date).toFixed(1)},${Y(s.value(r)).toFixed(1)}`).join("");
    parts.push(`<path d="${path}" fill="none" stroke="${color}" stroke-width="${s.stage ? 2 : 2.5}" stroke-linejoin="round"/>`);
  });
  const body = parts.join("");
  return standalone ? `<svg viewBox="0 0 ${w} ${h}" width="100%" preserveAspectRatio="xMidYMid meet" aria-hidden="true">${body}</svg>` : body;
}

function lineSvg(spec) {
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, HISTORY_SERIES.map((s) => ({ label: s.label, color: s.stage ? colorOf(s.stage) : INK, square: true }))) + 8;
    parts.push(`<g transform="translate(${PAD - 10},${y})">${lineSvgInner(spec.rows, SVG_W - 2 * PAD + 10, 380, 16, false)}</g>`);
    return y + 380;
  });
}

// --------------------------------------------------------------------------

// The count switch, sort buttons and "show all" under a chart title.
function ctlGroup(label, name, value, options) {
  return `<div class="measure chartctl" role="group" aria-label="${esc(label)}">${options.map(([v, text]) =>
    `<button type="button" data-ctl="${name}" data-value="${esc(v)}" aria-pressed="${String(String(v) === String(value))}">${esc(text)}</button>`).join("")}</div>`;
}

function draw() {
  const inStages = (names) => projects.filter((p) => names.includes(p.status));
  const m = byCount(), N = countNoun();
  const Nc = N[0].toUpperCase() + N.slice(1);
  const pipeline = m(inStages(PIPELINE));
  const building = m(inStages(["Under Construction"]));
  const proposed = m(inStages(["Pre-Application"]));
  const middle = m(inStages(PIPELINE).filter((p) => p.middleHousing));
  const missing = projects.filter((p) => !(p.units > 0)).length;

  document.getElementById("dek").innerHTML = COUNT === "projects"
    ? `<b>${fmt(pipeline)}</b> housing projects are working their way through Spokane’s permit process, <b>${fmt(building)}</b> of them under construction. Developers have proposed <b>${fmt(proposed)}</b> more. Here is where they are and what kind of housing they are.`
    : `At least <b>${fmt(pipeline)}</b> homes are working their way through Spokane’s permit process, <b>${fmt(building)}</b> of them under construction. Developers have proposed <b>${fmt(proposed)}</b> more. Here is where they are and what kind of housing they are.`;
  document.getElementById("asof").textContent = `Data as of ${apDate(builtAt)}. Updated every morning from the city’s permit records.`;

  const stat = (n, label) => `<div class="stat"><b>${fmt(n)}</b><span>${label}</span></div>`;
  document.getElementById("stats").innerHTML =
    stat(pipeline, `${N} in the permit pipeline`) +
    stat(building, "under construction") +
    stat(proposed, "proposed in pre-application") +
    stat(middle, `in the pipeline are middle housing (${pipeline ? Math.round((100 * middle) / pipeline) : 0}%)`) +
    (COUNT === "projects" ? stat(sumUnits(projects), "homes in these projects") : stat(projects.length, "projects tracked"));
  const intro = document.getElementById("charts-intro");
  if (intro) intro.textContent = `Every bar below counts ${COUNT === "projects" ? "housing projects" : "homes in projects"} this map tracks, colored by how far along each project is. Darker means further along.`;

  STAGES.forEach((st, i) => document.body.style.setProperty(`--s${i}`, st.color));

  // The key doubles as a highlighter: pick a stage to pick it out on every chart.
  document.getElementById("legend").innerHTML = STAGES.map((s, i) => [s, i]).filter(([s]) => projects.some((p) => p.status === s.name))
    .map(([s, i]) => `<li><button type="button" class="legend__btn" data-s="${i}" aria-pressed="${String(Card.highlight === i)}"><i style="background:${s.color}"></i>${esc(s.name)}</button></li>`)
    .join("");
  syncCountSwitch();

  // Building type, grouped.
  const typeRows = (list) => list.map((t) => ({ label: t, indent: true, map: `type=${stageSlug(t)}`, items: projects.filter((p) => typeOf(p) === t) })).filter((r) => r.items.length);
  const middleItems = projects.filter((p) => p.middleHousing);
  const otherItems = projects.filter((p) => OTHER_TYPES.includes(typeOf(p)));
  document.getElementById("chart-type").innerHTML = stackedBars({
    id: "type", slug: "by-building-type",
    title: `${Nc} by building type`,
    rows: [
      { header: true, label: "Middle housing", items: middleItems },
      ...typeRows(MIDDLE_TYPES),
      { header: true, label: "Other housing", items: otherItems },
      ...typeRows(OTHER_TYPES),
      ...typeRows([UNKNOWN_TYPE]).map((r) => ({ ...r, label: "Type not yet known", indent: false })),
    ],
    note: COUNT === "projects"
      ? "Bars count projects of every size. Building types are inferred from permit descriptions and unit counts."
      : `Bars count homes; ${plural(missing, "project", "projects")} with no reported unit count are listed as “not reported.” Building types are inferred from permit descriptions and unit counts.`,
  });

  // Council district.
  const districts = [...new Set(projects.map((p) => p.councilDistrict).filter((d) => d != null))].sort();
  document.getElementById("chart-district").innerHTML = stackedBars({
    id: "district", slug: "by-council-district",
    title: `${Nc} by City Council district`,
    rows: districts.map((d) => ({ label: `District ${d}`, map: `district=${d}`, items: projects.filter((p) => p.councilDistrict === d) })),
    note: "Districts are found from each project’s map point.",
  });

  drawHood();
  document.getElementById("chart-quarter").innerHTML = quarterColumns();
  document.getElementById("chart-size").innerHTML = sizeTable();

  // Where things stand: every stage as its own bar.
  const byStage = (name) => projects.filter((p) => p.status === name);
  const permitted = m([...byStage("Approved"), ...byStage("Under Construction")]);
  const stageRow = (name, label, sub) => ({ label, sub, indent: true, items: byStage(name) });
  const stageRows = [
    { header: true, label: "Only proposed", items: byStage("Pre-Application") },
    stageRow("Pre-Application", "Pre-application", "A meeting with the city, no permit yet"),
    { header: true, label: "In the permit process", items: inStages(PIPELINE) },
    stageRow("Applied", "Applied", "Plans in city review"),
    stageRow("Approved", "Approved", "Permit issued, no sign of work yet"),
    stageRow("Under Construction", "Under construction", "Estimated from trade permits"),
    { header: true, label: "Finished or stopped", items: [...byStage("Complete"), ...byStage("Stalled")] },
    stageRow("Complete", "Complete"),
    stageRow("Stalled", "Stalled"),
  ].filter((r) => r.items.length).map((r) => (r.header ? r : { ...r, map: "" }));
  document.getElementById("chart-stage").innerHTML = stackedBars({
    id: "stage", slug: "by-stage",
    title: `${fmt(permitted)} ${N} are approved or under construction; ${fmt(proposed)} more are only proposed`,
    rows: stageRows,
    note: "“Complete” undercounts finished housing: projects already done when the map first found them are left off.",
  });

  drawTop();
  drawZone();

  // Distance to frequent transit.
  const nearT = projects.filter((p) => Number.isFinite(p.transitMiles));
  const bands = [
    { label: "Within ¼ mile", map: "transit=quarter", test: (mi) => mi <= 0.25 },
    { label: "¼ to ½ mile", map: "transit=half", test: (mi) => mi > 0.25 && mi <= 0.5 },
    { label: "½ to 1 mile", test: (mi) => mi > 0.5 && mi <= 1 },
    { label: "More than 1 mile", test: (mi) => mi > 1 },
  ];
  const halfMile = m(nearT.filter((p) => p.transitMiles <= 0.5));
  document.getElementById("chart-transit").innerHTML = stackedBars({
    id: "transit", slug: "distance-to-frequent-transit",
    title: `${m(nearT) ? Math.round((100 * halfMile) / m(nearT)) : 0}% of the ${N} are within half a mile of a frequent bus stop`,
    rows: bands.map((b) => ({ label: b.label, map: b.map, items: nearT.filter((p) => b.test(p.transitMiles)) })),
    note: "Straight-line distance from each project’s map point to the nearest stop where at least one route runs every 15 minutes or better, 10 a.m. to 2 p.m. on weekdays, from Spokane Transit’s schedules.",
  });

  const layerCharts = designationCharts();

  document.getElementById("chart-middle").innerHTML = middleShare();
  document.getElementById("chart-density").innerHTML = densityStrip();
  ["stage", "top", "size", "type", "middle", "density", "district", "hood", "zone", "transit", ...layerCharts, "quarter"].forEach(chartTools);
  Card.refresh();
}

// Neighborhood councils: the 12 with the most homes (or projects), or all of them.
function drawHood() {
  const hoods = [...new Set(projects.map((p) => p.neighborhoodCouncil).filter(Boolean))]
    .map((h) => ({ label: h, map: `hood=${stageSlug(h)}`, items: projects.filter((p) => p.neighborhoodCouncil === h) }));
  const byHomes = (a, b) => sumUnits(b.items) - sumUnits(a.items) || b.items.length - a.items.length || a.label.localeCompare(b.label);
  const byProj = (a, b) => b.items.length - a.items.length || sumUnits(b.items) - sumUnits(a.items) || a.label.localeCompare(b.label);
  let rows = [...hoods].sort(VIEW.hood === "projects" ? byProj : byHomes);
  if (!VIEW.hoodAll) rows = rows.slice(0, 12);
  if (VIEW.hood === "az") rows.sort((a, b) => a.label.localeCompare(b.label));
  const most = VIEW.hood === "projects" ? "projects" : "homes";
  const title = VIEW.hoodAll
    ? `All ${hoods.length} neighborhood councils with a project on the map${VIEW.hood === "az" ? ", A to Z" : `, by ${most}`}`
    : `The 12 neighborhood councils with the most ${most}${VIEW.hood === "az" ? ", A to Z" : ""}`;
  document.getElementById("chart-hood").innerHTML = stackedBars({
    id: "hood", slug: VIEW.hoodAll ? "neighborhoods" : "top-neighborhoods",
    title,
    rows,
    controls: `<div class="chartctls">${ctlGroup("Sort", "hood", VIEW.hood, [["homes", "Most homes"], ["projects", "Most projects"], ["az", "A–Z"]])}${ctlGroup("How many", "hoodAll", VIEW.hoodAll ? "all" : "12", [["12", "Top 12"], ["all", `All ${hoods.length}`]])}</div>`,
    note: `${hoods.length} of the city’s 29 neighborhood councils have at least one project on the map.`,
  });
}

// The largest projects, each linked to its page. Always sized by homes.
function drawTop() {
  const n = VIEW.top;
  const biggest = projects.filter((p) => p.units > 0).sort((a, b) => b.units - a.units || a.name.localeCompare(b.name)).slice(0, n);
  const topShare = sumUnits(projects) ? Math.round((100 * sumUnits(biggest)) / sumUnits(projects)) : 0;
  document.getElementById("chart-top").innerHTML = stackedBars({
    id: "top", slug: "largest-projects",
    title: `The ${n} largest projects hold ${topShare}% of the homes on the map`,
    rows: biggest.map((p) => ({ label: p.name, href: `p/${encodeURIComponent(p.id)}/`, sub: p.neighborhood || p.neighborhoodCouncil || "", items: [p] })),
    counts: false,
    measure: sumUnits,
    controls: `<div class="chartctls">${ctlGroup("How many", "top", n, [["10", "Top 10"], ["25", "Top 25"]])}</div>`,
    note: "Counts every home in a project, at every stage, including proposals.",
  });
}

// Zoning: grouped by family (the city's own order), or every zone by size.
function drawZone() {
  const m = byCount();
  const zoned = projects.filter((p) => p.zoneBase);
  const bigFirst = (a, b) => m(b.items) - m(a.items) || b.items.length - a.items.length || a.z.localeCompare(b.z);
  const zoneRow = ({ z, items }, indent, g) => {
    const name = items[0].zoneName || "";
    return { label: name && name !== g ? `${z} · ${name}` : z, indent, map: `zone=${stageSlug(z)}`, items };
  };
  const zoneRows = [];
  if (VIEW.zone === "size") {
    [...new Set(zoned.map((p) => p.zoneBase))]
      .map((z) => ({ z, items: zoned.filter((p) => p.zoneBase === z) }))
      .sort(bigFirst)
      .forEach((r) => zoneRows.push(zoneRow(r, false, "")));
  } else {
    ZONE_GROUPS.forEach((g) => {
      const inGroup = zoned.filter((p) => (p.zoneGroup || "Other") === g);
      if (!inGroup.length) return;
      zoneRows.push({ header: true, label: g, items: inGroup });
      [...new Set(inGroup.map((p) => p.zoneBase))]
        .map((z) => ({ z, items: inGroup.filter((p) => p.zoneBase === z) }))
        .sort(bigFirst)
        .forEach((r) => zoneRows.push(zoneRow(r, true, g)));
    });
  }
  const groupCounts = ZONE_GROUPS.map((g) => [g, m(zoned.filter((p) => (p.zoneGroup || "Other") === g))]).sort((a, b) => b[1] - a[1]);
  document.getElementById("chart-zone").innerHTML = stackedBars({
    id: "zone", slug: "by-zoning",
    title: zoneTitle(groupCounts, m(zoned), countNoun()),
    rows: zoneRows,
    controls: `<div class="chartctls">${ctlGroup("Order", "zone", VIEW.zone, [["grouped", "By zone family"], ["size", `Most ${countNoun()}`]])}</div>`,
    note: "Each project’s zone is the city zoning at its map point. Zone codes are the city’s own; see the Spokane Municipal Code for what each allows.",
  });
}

// --------------------------------------------------------------------------
// Designated areas and tract fifths (map layers, issue #5).

let layerMeta = null;
const tractFacts = {};   // tract GEOID -> its Census figures (layers/tracts.geojson)

// Returns the ids of the charts it drew.
function designationCharts() {
  const drawn = [];
  const m = byCount(), N = countNoun();
  const all = m(projects);
  const share = (n) => Math.round((100 * n) / Math.max(1, all));
  const land = (k) => {
    const v = layerMeta && layerMeta._cityShare && layerMeta._cityShare[k];
    if (v === undefined || v === null) return "";
    return `${v < 0.01 ? "under 1" : Math.round(100 * v)}% of the city’s land`;
  };

  const desigFig = document.getElementById("chart-desig");
  if (projects.some((p) => p.oz2 !== undefined)) {
    const oz = projects.filter((p) => p.oz2 === true);
    const rows = [
      { label: "Local historic districts", sub: land("historic"), map: "desig=historic", items: projects.filter((p) => p.historicDistrict) },
      { label: "Opportunity Zones (from 2027)", sub: land("oz"), map: "desig=oz", items: oz },
      { label: "HUD Qualified Census Tracts", sub: land("qct"), map: "desig=qct", items: projects.filter((p) => p.qct === true) },
      { header: true, label: "MFTE (tax exemption) areas", items: projects.filter((p) => p.mfteArea) },
      { label: "Targeted Investment Area", sub: land("stia"), indent: true, map: "mfte=stia", items: projects.filter((p) => p.mfteArea === "STIA") },
      { label: "Affordable Housing Emphasis Area", sub: land("ahea"), indent: true, map: "mfte=ahea", items: projects.filter((p) => p.mfteArea === "AHEA") },
    ];
    const ozLand = layerMeta && layerMeta._cityShare && layerMeta._cityShare.oz;
    desigFig.innerHTML = stackedBars({
      id: "desig", slug: "designated-areas",
      title: ozLand !== undefined
        ? `Opportunity Zones cover ${Math.round(100 * ozLand)}% of the city and hold ${share(m(oz))}% of the ${N} on this map`
        : `${share(m(oz))}% of the ${N} on this map are in Opportunity Zones`,
      rows,
      note: "A project can be in more than one area, and counts where its map point falls. Land shares are within the city limits. Designations show where a program applies, not whether a project uses it. Areas: City of Spokane, U.S. Treasury (Opportunity Zones from Jan. 1, 2027) and HUD.",
    });
    drawn.push("desig");
  } else {
    desigFig.hidden = true;
  }

  // Wildfire (issue #56): the city's wildland-urban interface and DNR's
  // hazard ratings. Point-in-polygon, so it doesn't lean on the city's
  // permit data being complete.
  const fireFig = document.getElementById("chart-wildfire");
  if (fireFig && projects.some((p) => p.wui !== undefined || p.fireHazard !== undefined)) {
    const rows = [];
    const levels = ["Very low", "Low", "Moderate", "High", "Very high"];
    const inWui = projects.filter((p) => p.wui);
    if (projects.some((p) => p.wui !== undefined)) {
      rows.push({ label: "Wildland-urban interface", sub: land("wui"), items: inWui });
      const kinds = new Set(inWui.map((p) => p.wui));
      if (kinds.has("interface") && kinds.has("intermix")) {
        rows.push({ label: "Interface", indent: true, items: inWui.filter((p) => p.wui === "interface") });
        rows.push({ label: "Intermix", indent: true, items: inWui.filter((p) => p.wui === "intermix") });
      }
    }
    const draft = !(layerMeta && layerMeta["wildfire-hazard"] && layerMeta["wildfire-hazard"].draft === false);
    if (projects.some((p) => p.fireHazard !== undefined)) {
      rows.push({ header: true, label: `Wildfire hazard${draft ? " (DNR draft map)" : ""}`, items: projects.filter((p) => Number.isInteger(p.fireHazard)) });
      // Only the ratings that hold projects; the note says which hold none.
      [4, 3, 2, 1, 0].filter((r) => projects.some((p) => p.fireHazard === r))
        .forEach((r) => rows.push({ label: levels[r], indent: true, items: projects.filter((p) => p.fireHazard === r) }));
    }
    const empty = [2, 3, 4].filter((r) => projects.some((p) => p.fireHazard !== undefined) && !projects.some((p) => p.fireHazard === r))
      .map((r) => levels[r].toLowerCase());
    const none = empty.length === 3 ? " None are in areas DNR rates moderate, high or very high."
      : empty.length ? ` None are in areas DNR rates ${empty.join(" or ")}.` : "";
    const wuiLand = layerMeta && layerMeta._cityShare && layerMeta._cityShare.wui;
    const homes = share(m(inWui));
    fireFig.innerHTML = stackedBars({
      id: "wildfire", slug: "wildfire",
      title: projects.some((p) => p.wui !== undefined)
        ? (wuiLand !== undefined
          ? `The wildland-urban interface covers ${Math.round(100 * wuiLand)}% of the city and holds ${homes}% of the ${N} on this map`
          : `${homes}% of the ${N} on this map are in the wildland-urban interface`)
        : `${N[0].toUpperCase()}${N.slice(1)} on this map by wildfire hazard`,
      rows,
      note: `A project counts where its map point falls. The wildland-urban interface is where homes meet or mix with wildland vegetation, from Washington DNR’s 2019 map, which the state’s WUI code uses. Hazard is Washington DNR’s rating for each neighborhood-sized area${draft ? ", from its draft map" : ""}; it describes the area, not any one building.${none} Areas: Washington DNR.`,
    });
    drawn.push("wildfire");
  } else if (fireFig) {
    fireFig.hidden = true;
  }

  const tractFig = document.getElementById("chart-tracts");
  const measures = layerMeta && layerMeta.tracts && layerMeta.tracts.measures;
  const placed = projects.filter((p) => tractFacts[p.tract]);
  if (measures && placed.length) {
    const money = (v) => `$${Math.round(v / 1000)}k`;
    const percent = (v) => `${Math.round(100 * v)}%`;
    const fifths = (m, names, format) => {
      const breaks = (measures[m] && measures[m].breaks) || [];
      if (breaks.length !== 4) return [];
      const cls = (p) => {
        const v = tractFacts[p.tract][m];
        return v === null || v === undefined ? -1 : breaks.filter((b) => v > b).length;
      };
      const ranges = [`under ${format(breaks[0])}`, ...[1, 2, 3].map((i) => `${format(breaks[i - 1])} to ${format(breaks[i])}`), `${format(breaks[3])} and up`];
      const rows = names.map((label, i) => ({ label, sub: ranges[i], indent: true, items: placed.filter((p) => cls(p) === i) }));
      const none = placed.filter((p) => cls(p) === -1);
      if (none.length) rows.push({ label: "No estimate for the tract", indent: true, items: none });
      return rows;
    };
    const incomeRows = fifths("medianIncome", ["Lowest-income fifth", "Second fifth", "Middle fifth", "Fourth fifth", "Highest-income fifth"], money);
    const burdenRows = fifths("rentBurden", ["Least rent-burdened fifth", "Second fifth", "Middle fifth", "Fourth fifth", "Most rent-burdened fifth"], percent);
    if (incomeRows.length && burdenRows.length) {
      const lower = m([...incomeRows[0].items, ...incomeRows[1].items]);
      const vintage = (layerMeta.tracts.vintage || "ACS").replace("ACS ", "");
      tractFig.innerHTML = stackedBars({
        id: "tracts", slug: "by-census-tract-fifth",
        title: `${Math.round((100 * lower) / Math.max(1, m(placed)))}% of the ${N} are in the two lower-income fifths of the city’s census tracts`,
        rows: [
          { header: true, label: "Tracts by median household income", items: placed },
          ...incomeRows,
          { header: true, label: "Tracts by share of renters paying 30%+ of income on rent", items: placed },
          ...burdenRows,
        ],
        note: `The ${Object.keys(tractFacts).length} tracts that share ground with the city are split into five equal-count groups by American Community Survey ${vintage} 5-year estimates, which have margins of error. A project counts in the tract its map point falls in. Census figures: U.S. Census Bureau.`,
      });
      drawn.push("tracts");
    } else {
      tractFig.hidden = true;
    }
  } else {
    tractFig.hidden = true;
  }
  return drawn;
}

// --------------------------------------------------------------------------
// Charts as images and data.
//
// Each chart on this page gets "Download: image · SVG · data". The page's
// charts are HTML that rearranges itself on phones, so the downloads are
// drawn separately: a fixed 1200-wide SVG from the same numbers, with the
// chart's title, key, note and source and the site's address, in the site's
// typefaces (embedded, so the PNG doesn't fall back to a system font).
// CHARTS holds what each chart shows; draw() fills it.

const CHARTS = {};
const SVG_W = 1200;
const PAD = 48;
// Colors come from brand.css (written by tools/make_brand.py from brand/brand.json).
const brandColor = (name) => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
// Read again when the page switches between light and dark (#97). Downloaded
// charts are always light, like the share cards: see inLight.
const COLOR_NAMES = ["ink", "ink-2", "muted", "rule", "other", "paper", "chart", "accent"];
let INK, INK2, MUTED, RULE, OTHER, PAPER, CHART, ACCENT;
function readColors(light = false) {
  const names = [...COLOR_NAMES, ...STAGES.map((_s, i) => `stage-${i}`)];
  const got = light && window.Theme ? Theme.light(names) : Object.fromEntries(names.map((n) => [n, brandColor(n)]));
  [INK, INK2, MUTED, RULE, OTHER, PAPER, CHART, ACCENT] = COLOR_NAMES.map((n) => got[n]);
  STAGES = STAGES.map((s, i) => ({ ...s, color: got[`stage-${i}`] || s.color }));
}
readColors();
function inLight(fn) {
  if (!(window.Theme && Theme.current() === "dark")) return fn();
  const keep = [INK, INK2, MUTED, RULE, OTHER, PAPER, CHART, ACCENT, STAGES];
  readColors(true);
  try { return fn(); } finally { [INK, INK2, MUTED, RULE, OTHER, PAPER, CHART, ACCENT, STAGES] = keep; }
}

// The Spokane Rising logo, fetched once and drawn into downloaded charts.
let LOGO_INNER = "";
const LOGO_SRC = brandColor("logo-src").replace(/^["']|["']$/g, "");
if (LOGO_SRC) {
  fetch(LOGO_SRC).then((r) => (r.ok ? r.text() : "")).then((svg) => {
    LOGO_INNER = svg.trim().replace(/^<svg[^>]*>/, "").replace(/<\/svg>$/, "");
  }).catch(() => {});
}
// Type from brand.css (brand/brand.json), via share.js.
const TYPE = Share.brandFonts();
const SANS = TYPE.sans;

const measurer = document.createElement("canvas").getContext("2d");
function textWidth(text, size, weight = 400, family = SANS, stretchWord = "") {
  measurer.font = `${stretchWord ? stretchWord + " " : ""}${weight} ${size}px ${family}`;
  return measurer.measureText(text).width;
}
function wrap(text, size, maxW, weight = 400) {
  const lines = [];
  let line = "";
  String(text).split(/\s+/).forEach((word) => {
    const next = line ? `${line} ${word}` : word;
    if (line && textWidth(next, size, weight) > maxW) { lines.push(line); line = word; }
    else line = next;
  });
  if (line) lines.push(line);
  return lines;
}
const t = (x, y, text, { size = 16, weight = 400, fill = INK, anchor = "start", family = SANS, style = "", stretch = "" } = {}) =>
  `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" font-family="${esc(family)}" font-size="${size}" font-weight="${weight}"${style ? ` font-style="${style}"` : ""}${stretch ? ` style="font-stretch:${stretch}"` : ""} fill="${fill}" text-anchor="${anchor}">${esc(text)}</text>`;

// Title at the top; note, source and the site's name at the bottom. body()
// draws the chart from y and returns the y where it ends.
function frame(spec, body) {
  let y = PAD + 6;
  const parts = [];
  wrap(spec.title, 30, SVG_W - 2 * PAD, 700).forEach((line) => {
    y += 30;
    parts.push(t(PAD, y, line, { size: 30, weight: 700 }));
    y += 6;
  });
  // A line under the title when the chart counts something other than its default.
  if (spec.dek) { y += 28; parts.push(t(PAD, y, spec.dek, { size: 18, fill: INK2 })); }
  y += 30;
  y = body(parts, y);
  y += 26;
  const note = `${spec.note ? `Note: ${spec.note} ` : ""}${spec.source || sourceLine()}`;
  wrap(note, 16, SVG_W - 2 * PAD).forEach((line) => {
    parts.push(t(PAD, y, line, { size: 16, fill: MUTED }));
    y += 22;
  });
  y += 18;
  parts.push(`<rect x="${PAD}" y="${y}" width="${SVG_W - 2 * PAD}" height="1.5" fill="${INK}"/>`);
  y += 40;
  // The logo, then the site's name, as on the site's header.
  let x = PAD;
  if (LOGO_INNER) {
    parts.push(`<svg x="${PAD}" y="${y - 29}" width="38" height="38" viewBox="0 0 1000 1000">${LOGO_INNER}</svg>`);
    x += 50;
  }
  const head = { size: 22, weight: TYPE.displayWeight, family: TYPE.display, stretch: TYPE.displayStretch };
  parts.push(t(x, y, "Spokane ", head));
  parts.push(t(x + textWidth("Spokane ", 22, TYPE.displayWeight, TYPE.display, TYPE.stretchWord), y, "in Progress",
    { ...head, weight: TYPE.emWeight, style: TYPE.emStyle === "normal" ? "" : TYPE.emStyle }));
  parts.push(t(SVG_W - PAD, y, "PROJECTS.SPOKANERISING.COM", { size: 15, weight: 600, fill: INK2, anchor: "end" }));
  const h = Math.ceil(y + PAD - 8);
  return { h, body: parts.join("") };
}

// Shorten a label with an ellipsis so it fits maxW.
function fitText(text, size, maxW, weight = 400) {
  let out = String(text);
  if (textWidth(out, size, weight) <= maxW) return out;
  while (out.length > 1 && textWidth(`${out}…`, size, weight) > maxW) out = out.slice(0, -1);
  return `${out.trimEnd()}…`;
}

function legendRow(parts, y, items) {
  let x = PAD;
  items.forEach(({ label, color, square, dash }) => {
    parts.push(dash
      ? `<line x1="${x}" x2="${x + 14}" y1="${y - 5.5}" y2="${y - 5.5}" stroke="${color}" stroke-width="2" stroke-dasharray="4 3"/>`
      : square
      ? `<rect x="${x}" y="${y - 12}" width="13" height="13" fill="${color}"/>`
      : `<circle cx="${x + 6.5}" cy="${y - 5.5}" r="6.5" fill="${color}"/>`);
    parts.push(t(x + 20, y, label, { size: 17, fill: INK2 }));
    x += 20 + textWidth(label, 17) + 26;
  });
  return y + 26;
}

function stackedSvg(spec) {
  const labelW = 300, countW = 140, valueW = 150;
  const barW = SVG_W - 2 * PAD - labelW - countW - valueW;
  const plain = spec.rows.filter((r) => !r.header);
  const m = spec.measure || sumUnits;
  const max = Math.max(1, ...plain.map((r) => m(r.items)));
  return frame(spec, (parts, y) => {
    const present = STAGES.filter((s) => spec.rows.some((r) => r.items.some((p) => p.status === s.name)));
    y = legendRow(parts, y, present.map((s) => ({ label: s.name, color: s.color }))) + 8;
    spec.rows.forEach((r) => {
      if (r.header) {
        y += 14;
        parts.push(t(PAD, y + 14, r.label.toUpperCase(), { size: 14, weight: 700, fill: MUTED }));
        parts.push(t(PAD + textWidth(r.label.toUpperCase(), 14, 700) + 12, y + 14,
          `${plural(sumUnits(r.items), "home", "homes")} · ${plural(r.items.length, "project", "projects")}`, { size: 14, fill: MUTED }));
        y += 28;
        return;
      }
      const rowY = y;
      parts.push(t(PAD + (r.indent ? 18 : 0), rowY + 19, fitText(r.label, 18, labelW - 16 - (r.indent ? 18 : 0)), { size: 18 }));
      let x = PAD + labelW;
      STAGES.forEach((s) => {
        const n = m(r.items.filter((p) => p.status === s.name));
        if (!n) return;
        const w = Math.max(2, (barW * n) / max);
        parts.push(`<rect x="${x.toFixed(1)}" y="${rowY + 2}" width="${w.toFixed(1)}" height="22" fill="${s.color}"/>`);
        x += w + 2;
      });
      const projectsMode = spec.unit === "projects";
      const missing = projectsMode ? 0 : r.items.filter((p) => !(p.units > 0)).length;
      parts.push(t(x + 8, rowY + 19, fmt(m(r.items)), { size: 17, weight: 700 }));
      if (missing) {
        parts.push(t(x + 14 + textWidth(fmt(m(r.items)), 17, 700), rowY + 19, `+${missing} not reported`, { size: 14, fill: MUTED }));
      }
      const side = projectsMode ? plural(sumUnits(r.items), "home", "homes") : plural(r.items.length, "project", "projects");
      if (spec.counts !== false) parts.push(t(SVG_W - PAD, rowY + 19, side, { size: 15, fill: MUTED, anchor: "end" }));
      y += 34;
    });
    return y;
  });
}

function quarterSvg(spec) {
  const chartH = 300, n = spec.cols.length;
  const gap = 6, colW = (SVG_W - 2 * PAD - gap * (n - 1)) / n;
  const max = Math.max(1, ...spec.cols.map((c) => c.projects));
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, [{ label: "Middle housing", color: CHART, square: true }, { label: "Other housing", color: OTHER, square: true }]) + 22;
    const base = y + chartH;
    spec.cols.forEach((c, i) => {
      const x = PAD + i * (colW + gap);
      const bw = Math.min(colW, 64), bx = x + (colW - bw) / 2;
      const h = (chartH * c.projects) / max, hm = c.projects ? (h * c.middle) / c.projects : 0;
      const op = c.partial ? ' opacity="0.45"' : "";
      if (h) {
        parts.push(`<rect x="${bx.toFixed(1)}" y="${(base - h).toFixed(1)}" width="${bw.toFixed(1)}" height="${(h - hm).toFixed(1)}" fill="${OTHER}"${op}/>`);
        parts.push(`<rect x="${bx.toFixed(1)}" y="${(base - hm).toFixed(1)}" width="${bw.toFixed(1)}" height="${hm.toFixed(1)}" fill="${CHART}"${op}/>`);
        parts.push(t(x + colW / 2, base - h - 8, String(c.projects), { size: 16, weight: 600, anchor: "middle" }));
      }
      parts.push(t(x + colW / 2, base + 24, c.q, { size: 15, fill: MUTED, anchor: "middle" }));
      if (c.showYear) parts.push(t(x + colW / 2, base + 44, c.year, { size: 15, fill: MUTED, anchor: "middle" }));
    });
    parts.push(`<rect x="${PAD}" y="${base}" width="${SVG_W - 2 * PAD}" height="1.5" fill="${INK}"/>`);
    return base + 52;
  });
}

function sizeSvg(spec) {
  const cols = [PAD, PAD + 420, PAD + 590, PAD + 760];
  return frame(spec, (parts, y) => {
    ["Size", "Projects", "Homes", "Share of homes"].forEach((h, i) =>
      parts.push(t(cols[i] + (i === 1 || i === 2 ? 110 : 0), y + 14, h.toUpperCase(), { size: 14, weight: 700, fill: MUTED, anchor: i === 1 || i === 2 ? "end" : "start" })));
    y += 26;
    parts.push(`<rect x="${PAD}" y="${y}" width="${SVG_W - 2 * PAD}" height="1.5" fill="${INK}"/>`);
    spec.rows.forEach((r) => {
      y += 40;
      parts.push(t(cols[0], y, r.label, { size: 18 }));
      parts.push(t(cols[1] + 110, y, fmt(r.projects), { size: 18, anchor: "end" }));
      parts.push(t(cols[2] + 110, y, r.homes ? fmt(r.homes) : "–", { size: 18, anchor: "end" }));
      const w = (SVG_W - PAD - cols[3] - 70) * r.share;
      if (w > 0) parts.push(`<rect x="${cols[3]}" y="${y - 16}" width="${w.toFixed(1)}" height="18" fill="${CHART}"/>`);
      if (r.homes) parts.push(t(cols[3] + w + 10, y, `${Math.round(100 * r.share)}%`, { size: 16, fill: INK2 }));
      parts.push(`<rect x="${PAD}" y="${y + 14}" width="${SVG_W - 2 * PAD}" height="1" fill="${RULE}"/>`);
    });
    return y + 20;
  });
}

const SVG_FOR = { target: targetSvg, stacked: stackedSvg, quarter: quarterSvg, size: sizeSvg, strip: stripSvg, share: shareSvg, line: lineSvg };

// The site's typefaces, embedded so a drawn image uses them. Read once from
// the site's own copy (vendor/fonts-*/fonts.css, latin files only); if that
// fails the image still draws, in Georgia and Arial.
let fontCss = null;
function embeddedFonts() {
  // Never let a slow download hold up an image: 4 seconds, then without.
  return Promise.race([loadEmbeddedFonts(), new Promise((r) => setTimeout(() => r(""), 4000))]);
}
async function loadEmbeddedFonts() {
  if (fontCss !== null) return fontCss;
  fontCss = "";
  try {
    const href = [...document.querySelectorAll('link[rel="stylesheet"]')].map((l) => l.href).find((h) => /\/fonts\.css$/.test(h));
    if (!href) return fontCss;
    const css = await (await fetch(href)).text();
    const blocks = css.match(/@font-face\s*\{[^}]*\}/g) || [];
    const faces = await Promise.all(blocks.map(async (b) => {
      const file = (/url\(\.?\/?([^)]+-latin-[a-z]+-normal\.woff2)\)/.exec(b) || [])[1];
      if (!file) return "";  // latin-ext and the rest stay out
      const buf = await (await fetch(new URL(file, href))).arrayBuffer();
      let bin = "";
      new Uint8Array(buf).forEach((c) => { bin += String.fromCharCode(c); });
      const data = `url(data:font/woff2;base64,${btoa(bin)}) format('woff2')`;
      return b.replace(/src:[^;]+;/, `src: ${data};`);
    }));
    fontCss = faces.join("\n");
  } catch (error) {
    fontCss = "";
  }
  return fontCss;
}

function chartSvg(id, fonts = "") {
  const spec = CHARTS[id];
  const { h, body } = SVG_FOR[spec.kind](spec);
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${SVG_W}" height="${h}" viewBox="0 0 ${SVG_W} ${h}">` +
    (fonts ? `<style>${fonts}</style>` : "") +
    `<rect width="100%" height="100%" fill="${PAPER}"/><rect width="100%" height="8" fill="${ACCENT}"/>${body}</svg>`;
}

async function chartPng(id) {
  await Share.fontsReady();
  const fonts = await embeddedFonts();
  const svg = inLight(() => chartSvg(id, fonts));
  const img = new Image();
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  try {
    await new Promise((resolve, reject) => {
      img.onload = resolve;
      img.onerror = () => reject(new Error("the chart image didn't draw"));
      setTimeout(() => reject(new Error("the chart image took too long")), 10000);
      img.src = url;
    });
    const scale = 2; // sharp on high-resolution screens and in print
    const canvas = document.createElement("canvas");
    canvas.width = img.width * scale;
    canvas.height = img.height * scale;
    const ctx = canvas.getContext("2d");
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0);
    return canvas;
  } finally {
    URL.revokeObjectURL(url);
  }
}

const chartFile = (id, ext) => Share.filename(["chart", CHARTS[id].slug], ext, builtAt || new Date());

async function downloadChart(id, format, button) {
  try {
    button.setAttribute("aria-busy", "true");
    if (format === "png") {
      await Share.downloadCanvas(await chartPng(id), chartFile(id, "png"), "image/png");
      Share.toast("Chart image saved");
    } else if (format === "svg") {
      Share.downloadText(inLight(() => chartSvg(id)), chartFile(id, "svg"), "image/svg+xml");
      Share.toast("Chart SVG saved");
    } else {
      Share.downloadText(Share.toCsv(CHARTS[id].csv.rows, CHARTS[id].csv.columns), chartFile(id, "csv"), "text/csv");
      Share.toast("Chart data saved");
    }
  } catch (error) {
    console.warn(error);
    Share.toast("Couldn’t save the chart. Please try again.");
  } finally {
    button.removeAttribute("aria-busy");
  }
}

function chartTools(id) {
  const fig = document.getElementById(`chart-${id}`);
  if (!fig || !CHARTS[id]) return;
  fig.querySelector(":scope > .chart__tools")?.remove();   // drawn again on a light/dark switch
  const p = document.createElement("p");
  p.className = "chart__tools";
  p.innerHTML = `<button type="button" class="iconbtn" aria-label="Download this chart" aria-haspopup="menu" aria-expanded="false">${Share.icon("download")}</button>`;
  const button = p.querySelector("button");
  button.addEventListener("click", () => {
    if (button.getAttribute("aria-busy") === "true") return;
    Share.menu(button, [
      { id: "png", label: "Image (PNG)", note: "For posts and slides", onSelect: () => downloadChart(id, "png", button) },
      { id: "svg", label: "Vector (SVG)", note: "For print and editing", onSelect: () => downloadChart(id, "svg", button) },
      { id: "csv", label: "Data (CSV)", note: "The numbers behind the chart", onSelect: () => downloadChart(id, "csv", button) },
    ], { label: "Download this chart" });
  });
  fig.appendChild(p);
}

// Data behind each kind of chart, as CSV.
function stackedCsv(rows) {
  const stageCols = STAGES.map((s) => ({ label: `homes_${s.name.toLowerCase().replace(/[^a-z]+/g, "_")}`,
    value: (r) => sumUnits(r.items.filter((p) => p.status === s.name)) }));
  return {
    rows,
    columns: [
      { label: "group", value: (r) => (r.header ? r.label : r.group || "") },
      { label: "label", value: (r) => (r.header ? "(all)" : r.label) },
      { label: "homes", value: (r) => sumUnits(r.items) },
      { label: "projects", value: (r) => r.items.length },
      { label: "projects_without_unit_count", value: (r) => r.items.filter((p) => !(p.units > 0)).length },
      ...stageCols,
    ],
  };
}

// --------------------------------------------------------------------------
// Toward the 2046 housing target (issue #19). The city's own monthly totals
// (every new home, houses and ADUs included), not the map's projects:
// homes permitted January through the latest report's month, each year,
// against the same months' share of the target's yearly need.

const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

async function targetSection() {
  const sec = document.getElementById("target");
  if (!sec) return;
  let target, totals;
  try {
    [target, totals] = await Promise.all(["data/housing-target.json", "data/housing-totals.json"].map((u) =>
      fetch(u, { cache: "no-store" }).then((r) => (r.ok ? r.json() : null))));
  } catch (error) { /* no files, no section */ }
  const months = Object.keys((totals && totals.reports) || {}).sort();
  if (!target || !target.units || !months.length) return;
  const month = months[months.length - 1];
  const report = totals.reports[month];
  const year = month.slice(0, 4), m = +month.slice(5, 7);
  const through = MONTH_NAMES[m - 1];
  const span = m === 12 ? "the full year" : `January through ${through}`;
  const perYear = Math.round(target.units / (target.to - target.from));
  const pace = Math.round((perYear * m) / 12);
  const years = Object.keys(report.permitted).filter((y) => +y >= target.from).sort();
  const cols = years.map((y) => ({ year: y, homes: report.permitted[y].Totals, current: y === year,
    multi: report.permitted[y]["Multi-Family Residences"] || 0 }));
  const now = report.permitted[year].Totals;
  const pct = Math.round((100 * now) / pace);
  const onPace = Math.round((now * 12) / m / 10) * 10;
  const occupied = report.occupied && report.occupied.Totals;
  const aff = target.affordable;

  // Full years from December reports, for a running total once 2022 on is in.
  const full = {};
  months.filter((k) => k.endsWith("-12")).forEach((k) =>
    Object.entries(totals.reports[k].permitted).forEach(([y, r]) => { if (+y < +k.slice(0, 4) || y === k.slice(0, 4)) full[y] = r.Totals; }));
  let sinceStart = null;
  const needed = []; for (let y = target.from; y < +year; y++) needed.push(String(y));
  if (needed.every((y) => full[y] != null)) sinceStart = needed.reduce((n, y) => n + full[y], 0) + (full[year] ?? now);

  const reportName = `City of Spokane Development Services Center, monthly permit report (${AP_MONTHS[m - 1]} ${year})`;
  const source = `Sources: ${reportName}; ${target.source}.`;
  document.getElementById("target-intro").innerHTML =
    `${esc(target.name)} commits the city to plan for <b>${fmt(target.units)}</b> more homes from ${target.from} to ${target.to}, about <b>${fmt(perYear)}</b> a year. ` +
    (m === 12
      ? `In ${year}, the city permitted <b>${fmt(now)}</b>, <b>${pct}%</b> of that.`
      : `From ${span}, the city permitted <b>${fmt(now)}</b> homes in ${year}, on pace for about ${fmt(onPace)} this year: <b>${pct}%</b> of the yearly need.`) +
    (sinceStart != null ? ` Since ${target.from}, it has permitted <b>${fmt(sinceStart)}</b>, ${Math.round((100 * sinceStart) / target.units)}% of the ${target.to} target.` : "");
  document.getElementById("target-caveats").innerHTML =
    `A permit isn’t a finished home. ` +
    (occupied ? `So far in ${year}, <b>${fmt(occupied)}</b> homes have been cleared for move-in (certificates of occupancy). ` : "") +
    `The city’s counts don’t subtract homes torn down. ` +
    (aff ? `And the target is split by income: of the ${fmt(aff.of)} homes the state says Spokane needs from ${esc(aff.years)}, <b>${fmt(aff.units)}</b> should be affordable to households earning ${aff.ami}% of area median income or less. These totals don’t say which homes are.` : "");

  const title = `${year} permits are running at ${pct}% of the pace the ${target.to} target needs`;
  const note = `Homes the city permitted ${span} of each year, all types, including ADUs and conversions. The line is the target’s yearly need (${fmt(target.units)} homes over ${target.to - target.from} years) for the same ${m === 12 ? "12" : m} months: ${fmt(pace)} homes.`;
  CHARTS.target = { kind: "target", slug: "housing-target-pace", title, note, source, cols, pace, through,
    csv: { rows: cols, columns: [{ label: "year", value: (c) => c.year }, { label: `homes_permitted_jan_${through.slice(0, 3).toLowerCase()}`, value: (c) => c.homes },
      { label: "multifamily_homes", value: (c) => c.multi }, { label: "target_pace", value: () => pace }] } };
  const max = Math.max(pace, ...cols.map((c) => c.homes)) * 1.08;
  const fig = document.getElementById("chart-target");
  fig.innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <ul class="legend legend--small">
      <li><i style="background:var(--chart)"></i>${esc(year)}</li>
      <li><i style="background:var(--other)"></i>Earlier years</li>
      <li><i class="legend__line"></i>Target pace (${fmt(pace)})</li>
    </ul>
    <div class="cols cols--target" aria-hidden="true">
      <span class="cols__ref" style="bottom:calc(28px + (100% - 28px) * ${(pace / max).toFixed(4)})"></span>
      ${cols.map((c) => `<div class="cols__col${c.current ? " cols__col--current" : ""}" title="${c.year}, ${esc(span)}: ${plural(c.homes, "home", "homes")} permitted">
          <span class="cols__n">${fmt(c.homes)}</span>
          <span class="cols__bar" style="height:${(100 * c.homes) / max}%"></span>
          <span class="cols__q">${c.year}</span>
        </div>`).join("")}
    </div>
    ${srTable(title, ["Year", `Homes permitted, ${span}`], [...cols.map((c) => [c.year, fmt(c.homes)]), ["Target pace", fmt(pace)]])}
    <p class="source">Note: ${esc(note)} ${esc(source)} <a href="${esc(target.url)}">About the target</a></p>`;
  sec.hidden = false;
  chartTools("target");
}

function targetSvg(spec) {
  const chartH = 300, n = spec.cols.length, gap = 24;
  const colW = (SVG_W - 2 * PAD - gap * (n - 1)) / n;
  const max = Math.max(spec.pace, ...spec.cols.map((c) => c.homes)) * 1.08;
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, [{ label: spec.cols[n - 1].year, color: CHART, square: true }, { label: "Earlier years", color: OTHER, square: true },
      { label: `Target pace (${fmt(spec.pace)})`, color: INK, dash: true }]) + 22;
    const base = y + chartH, ry = base - (chartH * spec.pace) / max;
    const labels = [];
    spec.cols.forEach((c, i) => {
      const x = PAD + i * (colW + gap), bw = Math.min(colW, 120), bx = x + (colW - bw) / 2, cx = x + colW / 2;
      const h = (chartH * c.homes) / max;
      parts.push(`<rect x="${bx.toFixed(1)}" y="${(base - h).toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" fill="${c.current ? CHART : OTHER}"/>`);
      labels.push(t(cx, base + 26, c.year, { size: 16, fill: MUTED, anchor: "middle" }));
      const ly = base - h - 8;
      // A value label the pace line would strike through gets a paper backing.
      if (Math.abs(ly - 6 - ry) < 14) labels.push(`<rect x="${(cx - 30).toFixed(1)}" y="${(ly - 19).toFixed(1)}" width="60" height="24" fill="${PAPER}"/>`);
      labels.push(t(cx, ly, fmt(c.homes), { size: 18, weight: 700, anchor: "middle" }));
    });
    parts.push(`<line x1="${PAD}" x2="${SVG_W - PAD}" y1="${ry.toFixed(1)}" y2="${ry.toFixed(1)}" stroke="${INK}" stroke-width="2" stroke-dasharray="6 5"/>`);
    parts.push(...labels);
    parts.push(`<rect x="${PAD}" y="${base}" width="${SVG_W - 2 * PAD}" height="1.5" fill="${INK}"/>`);
    return base + 36;
  });
}

// --------------------------------------------------------------------------
// CSV download, built in the browser from the same data.

function downloadCsv() {
  // Same columns as the map page's download (see share.js).
  Share.downloadText(Share.projectsCsv(projects), Share.filename([], "csv", builtAt || new Date()), "text/csv");
  Share.toast(`Downloaded ${projects.length} projects`);
}

// --------------------------------------------------------------------------

// Hover and tap cards, the stage highlighter, sorting and the count switch (issue #98).
//
// Hover a bar segment (or a density dot) for its numbers and largest projects;
// tap it on a phone to pin the card. Each bar chart is one tab stop: the arrow
// keys step through its segments, Enter follows the card's link, Escape closes.
// The card can be hovered and stays put while the pointer is on it (WCAG 1.4.13).

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const sheetMode = () => matchMedia("(max-width: 600px), (pointer: coarse)").matches;

const Card = {
  el: null,
  highlight: null,   // the stage index picked in the key, or null
  preview: null,     // a stage the pointer is resting on in the key
  pinned: false,
  anchor: null,      // the segment or dot the card describes
  offsetX: null,     // where along the anchor the pointer was
  href: "",          // where Enter goes
  timer: 0,

  init() {
    const el = document.createElement("div");
    el.className = "chartcard";
    el.hidden = true;
    document.body.appendChild(el);
    this.el = el;
    const help = document.createElement("p");
    help.id = "bars-help";
    help.className = "visually-hidden";
    help.textContent = "Use the arrow keys to step through the bars. Enter opens the selected projects; Escape closes the details.";
    document.body.appendChild(help);

    document.addEventListener("pointerover", (e) => {
      const t = e.target.closest(".bars__seg, .strip__dot");
      if (!t || e.pointerType !== "mouse" || this.pinned) return;
      clearTimeout(this.timer);
      this.show(t, { x: e.clientX });
    });
    document.addEventListener("pointerout", (e) => {
      if (e.pointerType !== "mouse" || this.pinned || !e.target.closest(".bars__seg, .strip__dot")) return;
      if (e.relatedTarget && this.el.contains(e.relatedTarget)) return;
      this.later();
    });
    this.el.addEventListener("pointerenter", () => clearTimeout(this.timer));
    this.el.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse" && !this.pinned) this.later(); });

    document.addEventListener("click", (e) => {
      if (e.target.closest(".chartcard__close")) { this.hide(true); return; }
      const seg = e.target.closest(".bars__seg");
      if (seg) { this.show(seg, { x: e.clientX, pin: true }); return; }
      if (this.pinned && !this.el.contains(e.target)) this.hide();
      const ctl = e.target.closest("[data-ctl]");
      if (ctl) setView(ctl.dataset.ctl, ctl.dataset.value);
      const key = e.target.closest(".legend__btn");
      if (key) { this.highlight = this.highlight === +key.dataset.s ? null : +key.dataset.s; this.preview = null; this.applyHighlight(); }
      const count = e.target.closest("[data-count]");
      if (count) setCount(count.dataset.count);
    });
    // Resting on a stage in the key previews it.
    document.addEventListener("pointerover", (e) => {
      const key = e.target.closest(".legend__btn");
      if (key && e.pointerType === "mouse") { this.preview = +key.dataset.s; this.applyHighlight(); }
    });
    document.addEventListener("pointerout", (e) => {
      if (e.target.closest(".legend__btn") && this.preview !== null) { this.preview = null; this.applyHighlight(); }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !this.el.hidden) {
        const back = this.anchor && this.anchor.closest(".bars[data-chart]");
        this.hide(true);
        if (back && this.el.contains(document.activeElement)) back.focus();
        return;
      }
      const bars = e.target.closest && e.target.matches(".bars[data-chart]") ? e.target : null;
      if (bars) this.step(bars, e);
    });
    document.addEventListener("focusout", (e) => {
      if (!e.target.matches || !e.target.matches(".bars[data-chart]")) return;
      if (e.relatedTarget && this.el.contains(e.relatedTarget)) return;
      this.hide();
    });
    addEventListener("scroll", () => { if (!this.el.hidden && !this.el.classList.contains("is-sheet")) this.place(); }, { passive: true });
    addEventListener("resize", () => { if (!this.el.hidden) this.place(); });
  },

  later() {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.hide(), 250);
  },

  // Arrow keys within one chart: up and down between bars, left and right along one.
  step(bars, e) {
    const keys = ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "Enter"];
    if (!keys.includes(e.key)) return;
    const segs = [...bars.querySelectorAll(".bars__seg")];
    if (!segs.length) return;
    const cur = segs.includes(this.anchor) ? this.anchor : null;
    if (e.key === "Enter") {
      if (cur && this.href) { e.preventDefault(); location.href = this.href; }
      return;
    }
    e.preventDefault();
    const rows = [...new Set(segs.map((s) => s.dataset.row))];
    let next;
    if (!cur || e.key === "Home") next = segs[0];
    else if (e.key === "End") next = segs[segs.length - 1];
    else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      const i = segs.indexOf(cur) + (e.key === "ArrowRight" ? 1 : -1);
      next = segs[Math.max(0, Math.min(segs.length - 1, i))];
    } else {
      const r = rows.indexOf(cur.dataset.row) + (e.key === "ArrowDown" ? 1 : -1);
      const row = rows[Math.max(0, Math.min(rows.length - 1, r))];
      const inRow = segs.filter((s) => s.dataset.row === row);
      next = inRow.find((s) => s.dataset.s === cur.dataset.s) || inRow[0];
    }
    this.show(next, { kb: true });
  },

  show(target, { x = null, pin = false, kb = false } = {}) {
    const html = target.classList.contains("strip__dot") ? this.dotHtml(target) : this.segHtml(target);
    if (!html) return;
    document.querySelectorAll(".bars__seg.is-on").forEach((s) => s.classList.remove("is-on"));
    if (target.classList.contains("bars__seg")) target.classList.add("is-on");
    this.anchor = target;
    this.pinned = pin;
    const r = target.getBoundingClientRect();
    this.offsetX = x === null ? null : x - r.left;
    this.el.innerHTML = (pin ? `<button type="button" class="chartcard__close" aria-label="Close">×</button>` : "") + html;
    this.el.classList.toggle("is-pinned", pin);
    // Read aloud when reached from the keyboard; quiet under the mouse.
    this.el.setAttribute("aria-live", kb ? "polite" : "off");
    this.el.hidden = false;
    this.place();
  },

  hide(clear = false) {
    clearTimeout(this.timer);
    if (this.el) this.el.hidden = true;
    this.pinned = false;
    document.querySelectorAll(".bars__seg.is-on").forEach((s) => s.classList.remove("is-on"));
    if (clear) this.anchor = null;
  },

  // Above what it describes (below if there's no room), never on top of it;
  // pinned on a phone, a sheet along the bottom of the screen.
  place() {
    const el = this.el, a = this.anchor;
    if (!a || !a.isConnected) return this.hide(true);
    const sheet = this.pinned && sheetMode();
    el.classList.toggle("is-sheet", sheet);
    if (sheet) { el.style.left = ""; el.style.top = ""; return; }
    const r = a.getBoundingClientRect();
    const w = el.offsetWidth, h = el.offsetHeight;
    const cx = this.offsetX === null ? r.left + r.width / 2 : r.left + Math.min(Math.max(this.offsetX, 0), r.width);
    const left = Math.max(8, Math.min(cx - w / 2, innerWidth - w - 8));
    let top = r.top - h - 10;
    if (top < 8) top = r.bottom + 10;
    el.style.left = `${Math.round(left)}px`;
    el.style.top = `${Math.round(top)}px`;
  },

  segHtml(seg) {
    const bars = seg.closest(".bars[data-chart]");
    const spec = bars && CHARTS[bars.dataset.chart];
    const row = spec && spec.rows[+seg.dataset.row];
    const stage = STAGES[+seg.dataset.s];
    if (!row || !stage) return "";
    const m = spec.measure || sumUnits;
    const items = row.items.filter((p) => p.status === stage.name);
    const homes = sumUnits(items), unknown = items.filter((p) => !(p.units > 0)).length;
    const share = Math.round((100 * m(items)) / Math.max(1, m(row.items)));
    const big = items.filter((p) => p.units > 0).sort((a, b) => b.units - a.units || a.name.localeCompare(b.name));
    const single = items.length === 1 ? items[0] : null;
    const count = `<b>${plural(homes, "home", "homes")}</b> in ${plural(items.length, "project", "projects")}${unknown ? ` (${fmt(unknown)} without a unit count)` : ""}`;
    const shareLine = row.items.length > items.length ? ` · ${share}% of the ${spec.unit} in this bar` : "";
    const largest = !single && big.length
      ? `<p class="chartcard__top">Largest: ${big.slice(0, 3).map((p) => `<a href="p/${encodeURIComponent(p.id)}/">${esc(p.name)}</a> (${fmt(p.units)})`).join(", ")}${big.length > 3 ? "…" : ""}</p>` : "";
    this.href = single ? `p/${encodeURIComponent(single.id)}/`
      : row.map !== undefined ? `./?${[row.map, `stage=${stageSlug(stage.name)}`].filter(Boolean).join("&")}` : "";
    const more = single ? `<a class="chartcard__more" href="${esc(this.href)}">${esc(single.name)}: project page →</a>`
      : this.href ? `<a class="chartcard__more" href="${esc(this.href)}">See these on the map →</a>` : "";
    // A bar that is all one stage (the stage chart) doesn't need it named twice.
    const whole = items.length === row.items.length;
    const head = single && row.items.length === 1 ? "" : whole
      ? `<p class="chartcard__head chartcard__stage"><i style="background:${stage.color}"></i>${esc(row.label)}</p>`
      : `<p class="chartcard__head">${esc(row.label)}</p>`;
    return `${head}${whole && head ? "" : `<p class="chartcard__stage"><i style="background:${stage.color}"></i>${esc(stage.name)}</p>`}
      <p class="chartcard__n">${count}${shareLine}</p>${largest}${more}`;
  },

  dotHtml(dot) {
    const p = projects.find((x) => x.id === dot.dataset.id);
    if (!p) return "";
    this.href = `p/${encodeURIComponent(p.id)}/`;
    const hpa = p.homesPerAcre >= 20 ? Math.round(p.homesPerAcre) : Math.round(p.homesPerAcre * 10) / 10;
    return `<p class="chartcard__head">${esc(p.name)}</p>
      <p class="chartcard__stage"><i style="background:${colorOf(p.status)}"></i>${esc(p.status)}</p>
      <p class="chartcard__n"><b>${fmt(hpa)} homes per acre</b> · ${plural(p.units, "home", "homes")} on ${fmt(p.acres)} acres</p>`;
  },

  applyHighlight() {
    const on = this.preview !== null ? this.preview : this.highlight;
    document.querySelectorAll(".bars__seg[data-s], .strip__dot[data-s]").forEach((el) =>
      el.classList.toggle("is-dim", on !== null && +el.dataset.s !== on));
    document.querySelectorAll(".legend__btn").forEach((b) => b.setAttribute("aria-pressed", String(+b.dataset.s === this.highlight)));
  },

  // After a redraw: the old anchor is gone.
  refresh() {
    this.hide(true);
    this.applyHighlight();
  },
};

// Sort and "show all" on the ranked charts. Rows that stay slide to their new
// places (200 ms, none under reduced motion).
function setView(ctl, value) {
  if (ctl === "hood") VIEW.hood = value;
  else if (ctl === "hoodAll") VIEW.hoodAll = value === "all";
  else if (ctl === "top") VIEW.top = +value;
  else if (ctl === "zone") VIEW.zone = value;
  else return;
  const id = ctl === "hoodAll" ? "hood" : ctl;
  const fig = document.getElementById(`chart-${id}`);
  const before = new Map([...fig.querySelectorAll(".bars__row[data-key]")].map((r) => [r.dataset.key, r.getBoundingClientRect().top]));
  ({ hood: drawHood, top: drawTop, zone: drawZone })[id]();
  chartTools(id);
  Card.refresh();
  fig.querySelector(`[data-ctl="${ctl}"][data-value="${value}"]`)?.focus();
  if (reducedMotion() || !Element.prototype.animate) return;
  fig.querySelectorAll(".bars__row[data-key]").forEach((r) => {
    const old = before.get(r.dataset.key);
    if (old === undefined) { r.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200 }); return; }
    const dy = old - r.getBoundingClientRect().top;
    if (Math.abs(dy) > 1) r.animate([{ transform: `translateY(${dy}px)` }, { transform: "none" }], { duration: 200, easing: "ease-out" });
  });
}

// Homes | Projects, for the whole page; kept in the address (?count=projects).
function setCount(value) {
  const next = value === "projects" ? "projects" : "homes";
  if (next === COUNT) return;
  COUNT = next;
  const url = new URL(location.href);
  if (COUNT === "projects") url.searchParams.set("count", "projects");
  else url.searchParams.delete("count");
  history.replaceState(history.state, "", `${url.pathname}${url.search}${url.hash}`);
  draw();
  document.querySelector(`[data-count="${COUNT}"]`)?.focus();
}

function syncCountSwitch() {
  document.querySelectorAll("[data-count]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.count === COUNT)));
}

// --------------------------------------------------------------------------

// The map layers' facts (issue #5), for the designated-area and tract charts:
// layers/meta.json (land shares, class breaks, vintages) and the tracts'
// Census figures. Missing files just leave those two charts out.
async function loadLayerFacts() {
  try {
    const [meta, tracts] = await Promise.all(["layers/meta.json", "layers/tracts.geojson"].map((u) =>
      fetch(u).then((r) => (r.ok ? r.json() : null))));
    layerMeta = meta;
    (tracts ? tracts.features : []).forEach((f) => { tractFacts[f.properties.geoid] = f.properties; });
  } catch (error) {
    console.warn(error);
  }
}

async function start() {
  try {
    const layersReady = loadLayerFacts();
    const response = await fetch("projects.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`projects.json returned HTTP ${response.status}`);
    const payload = await response.json();
    await layersReady;
    if (Array.isArray(payload.stages) && payload.stages.length) STAGES = payload.stages;
    readColors();   // the brand's colors for this theme, over the data's (light) ones
    projects = payload.projects || [];
    builtAt = payload.builtAt ? new Date(payload.builtAt) : new Date();
    Card.init();
    draw();
    historyLine();
    targetSection();
    document.getElementById("download").addEventListener("click", downloadCsv);
    // Light/dark switch: redraw in the new colors.
    document.addEventListener("themechange", () => { readColors(); draw(); historyLine(); targetSection(); });
  } catch (error) {
    document.getElementById("dek").textContent = `Could not load the project data. ${error.message}`;
    console.error(error);
  }
}

start();
