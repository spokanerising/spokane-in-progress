// Spokane in Progress — Stats page (stats.html).
// Reads the same projects.json as the map and draws plain HTML charts, so the
// numbers here always match the map's. No chart library.

const STAGE_ORDER = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete", "Stalled"];
const PIPELINE = ["Applied", "Approved", "Under Construction"];

const MIDDLE_TYPES = ["Duplex", "Triplex or fourplex", "Fiveplex or sixplex", "Townhomes", "Cottage housing", "Short plat"];
const OTHER_TYPES = ["Apartments", "House + ADU", "ADU", "Conversion or addition", "Senior & group living"];
const UNKNOWN_TYPE = "Not yet known";
// Same order as the map's zoning filter (app.js).
const ZONE_GROUPS = ["Residential", "Centers & Corridors", "Commercial & mixed use", "Downtown", "Industrial", "Other"];

const SIZES = [
  { label: "1 new home", test: (u) => u === 1 },   // a short plat that keeps its old house (issue 123)
  { label: "2–4 homes", test: (u) => u >= 2 && u <= 4 },
  { label: "5–19 homes", test: (u) => u >= 5 && u <= 19 },
  { label: "20–99 homes", test: (u) => u >= 20 && u <= 99 },
  { label: "100 or more homes", test: (u) => u >= 100 },
  { label: "Size not reported", test: (u) => !(u > 0) },
];

const pct = (v) => Math.round(100 * v);
// Headline shares in words where a plain fraction is close ("three-quarters",
// "just over half"), the way The Economist writes them; else a percentage.
const FRACTIONS = [[1, "all"], [0.9, "nine-tenths"], [0.8, "four-fifths"], [0.75, "three-quarters"], [2 / 3, "two-thirds"],
  [0.6, "three-fifths"], [0.5, "half"], [0.4, "two-fifths"], [1 / 3, "a third"], [0.25, "a quarter"], [0.2, "a fifth"], [0.1, "a tenth"]];
function shareWords(v) {
  const [f, words] = FRACTIONS.reduce((best, c) => (Math.abs(c[0] - v) < Math.abs(best[0] - v) ? c : best));
  const gap = v - f;
  if (f === 1 && gap < 0 && v < 0.995) return `${pct(v)}%`;
  if (Math.abs(gap) <= 0.008) return words;
  if (Math.abs(gap) <= 0.03) return `${gap > 0 ? "just over" : "nearly"} ${words}`;
  return `${pct(v)}%`;
}
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
// A ratio in words: "twice", "more than twice", "three times".
function timesWords(r) {
  const whole = Math.round(r), near = Math.abs(r - whole) <= 0.1;
  const word = whole === 2 ? "twice" : `${["", "", "", "three", "four", "five", "six", "seven", "eight", "nine"][whole] || fmt(whole)} times`;
  if (near) return word;
  return r > whole ? `more than ${word}` : `nearly ${word}`;
}
const AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];

// Replaced by the stages in projects.json once it loads; until then, the brand.css copies.
let STAGES = STAGE_ORDER.map((name, i) => ({ name, color: getComputedStyle(document.documentElement).getPropertyValue(`--stage-${i}`).trim() }));
let projects = [];   // what the charts count: every project, or all but the stalled ones
let ALL = [];        // every project in projects.json
let builtAt = null;
let sourceDates = {};   // projects.json's sourceDates, for the freshness note (#38)

// --------------------------------------------------------------------------

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => Number(n).toLocaleString("en-US");
const plural = (n, one, many) => `${fmt(n)} ${n === 1 ? one : many}`;
// The chart card's contents for anything pointed at (Card.tipHtml): a heading and
// lines of text, each with an optional color dot. rows: [[color or "", text]].
const tipAttr = (head, rows) => ` data-tip="${esc(JSON.stringify({ h: head, r: rows.filter(Boolean).map(([c, t]) => [c || "", t]) }))}"`;
const pctOf = (n, total) => `${Math.round((100 * n) / Math.max(1, total))}%`;
const units = (p) => (p.units > 0 ? p.units : 0);
const sumUnits = (list) => list.reduce((s, p) => s + units(p), 0);
// An unknown stage falls back to the last stage color (Stalled's gray), as on the map.
// Stage names read in sentence case on this page and its images ("Under
// construction"); the data and the CSVs keep the city's names.
// On screen, Pre-Application reads "Under exploration" (issue 194); data keeps
// the key. The words come from brand/brand.json through stages.js.
const stageName = (name) => Stages.label(name);
// The pieces every stage chart draws, and the key that highlights them: the
// five stages, then the two kinds of Stalled in their own colors, as on the map
// (issue 247 part B). A piece's index is its data-s. name is for downloads.
function stageSegs() {
  const gray = (STAGES.find((s) => s.name === "Stalled") || {}).color;
  return [...STAGES.filter((s) => s.name !== "Stalled").map((s) => ({ ...s, label: stageName(s.name), test: (p) => p.status === s.name })),
    ...Stages.stalled.map((k) => ({ name: k.label, label: k.label, key: k.key,
      color: k.from === "Pre-Application" ? fadingGold() : gray,
      test: (p) => p.status === "Stalled" && Stages.stalledOf(p).key === k.key }))];
}
const segOf = (p) => stageSegs().findIndex((s) => s.test(p));
const colorOf = (stage) => (STAGES.find((s) => s.name === stage) || {}).color || getComputedStyle(document.documentElement).getPropertyValue("--stage-5").trim();
const typeOf = (p) => p.buildingType || UNKNOWN_TYPE;

// What the bars count (issue #98): homes, as always, or projects (?count=projects),
// since a few very large buildings dominate the homes view.
let COUNT = new URLSearchParams(location.search).get("count") === "projects" ? "projects" : "homes";
const byProjects = (list) => list.length;
const byCount = () => (COUNT === "projects" ? byProjects : sumUnits);
const countNoun = () => COUNT;                       // "homes" / "projects"
const countWord = (n, m = COUNT) => (m === "projects" ? plural(n, "project", "projects") : plural(n, "home", "homes"));
// Leave out stalled projects (?stalled=hide), for the charts that count the
// map's projects; the city-total charts (pace, peers) are unchanged.
let HIDE_STALLED = new URLSearchParams(location.search).get("stalled") === "hide";
const stalledOut = (stage) => HIDE_STALLED && stage === "Stalled";
function applyStalled() { projects = HIDE_STALLED ? ALL.filter((p) => p.status !== "Stalled") : ALL; }
// How the ranked charts are ordered and how many rows they show.
const VIEW = { place: "hood", hood: "most", hoodAll: false, top: 10, zone: "grouped", tract: "income" };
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
// On the page a chart carries only its own caveat; the source and the shared
// definitions sit once in "About these numbers". Downloads keep both (frame()).
const noteSpan = (note) => `<span class="chart__note">Note: <span data-text="note">${esc(note)}</span></span>`;
const pageNote = (note) => (note ? `<p class="source">${noteSpan(note)}</p>` : "");
const chartDek = (dek) => (dek ? `<p class="chart__dek">${esc(dek)}</p>` : "");

// --------------------------------------------------------------------------
// Stacked horizontal bars: one row per group, segments by stage, homes.

function stackedBars({ id, slug, title, dek = "", rows, note, short, counts = true, measure = byCount(), controls = "" }) {
  const homesOnly = measure === sumUnits;
  const unit = homesOnly ? "homes" : COUNT;
  if (id) {
    // Each row's group, for the data download ("Middle housing" for a duplex).
    let group = "";
    const tagged = rows.map((r) => { if (r.header) group = r.label; return { ...r, group: r.indent ? group : "" }; });
    CHARTS[id] = { kind: "stacked", slug, title, rows: tagged, note, counts, measure, unit, csv: stackedCsv(tagged),
      dek: [dek, unit === "projects" ? "Bars count projects, not homes." : ""].filter(Boolean).join(" ") };
  }
  // A row's `single`: houses and ADUs built one at a time (issue 123), drawn
  // as a hatched gray end on the bar, in the homes view only.
  const extra = (r) => (homesOnly && r.single ? r.single : 0);
  const max = Math.max(1, ...rows.filter((r) => !r.header).map((r) => measure(r.items) + extra(r)));
  const body = rows
    .map((r, ri) => {
      if (r.header) {
        return `<div class="bars__group">${esc(r.label)}<span>${plural(sumUnits(r.items), "home", "homes")} · ${plural(r.items.length, "project", "projects")}</span></div>`;
      }
      const total = measure(r.items) + extra(r);
      const pieces = stageSegs().map((s, si) => {
        const n = measure(r.items.filter(s.test));
        return n
          ? `<span class="bars__seg" data-row="${ri}" data-s="${si}" style="width:${(100 * n) / max}%;background:${s.color}"></span>`
          : "";
      }).join("") + (extra(r) ? `<span class="bars__single" style="width:${(100 * extra(r)) / max}%"${tipAttr(r.label || "", [["", `${plural(extra(r), "house or ADU", "houses and ADUs")} built one at a time`]])}></span>` : "");
      const split = stageSegs().map((st) => [st.label, measure(r.items.filter(st.test))]).filter(([, n]) => n)
        .map(([label, n]) => `${fmt(n)} ${label.toLowerCase()}`).concat(extra(r) ? [`${fmt(extra(r))} in houses and ADUs`] : []).join(", ");
      const missing = unit === "homes" ? r.items.filter((p) => !(p.units > 0)).length : 0;
      const label = r.href ? `<a href="${esc(r.href)}">${esc(r.label)}</a>` : esc(r.label);
      // The side column gives the other count: projects beside homes, homes beside projects.
      const side = unit === "projects" ? plural(sumUnits(r.items), "home", "homes") : plural(r.items.length, "project", "projects");
      const one = unit === "projects" ? "project" : "home", many = unit;
      return `<div class="bars__row${r.indent ? " bars__row--indent" : ""}${counts ? "" : " bars__row--nocount"}" data-key="${esc(r.label)}">
          <div class="bars__label">${label}${r.sub ? `<small>${esc(r.sub)}</small>` : ""}</div>
          <div class="bars__track">${pieces}<span class="bars__value"><b>${fmt(total)}</b><span class="visually-hidden"> ${total === 1 ? one : many}${split ? ` (${split})` : ""}</span>${missing ? `<small> +${missing} not reported</small>` : ""}</span></div>
          ${counts ? `<div class="bars__n">${side}</div>` : ""}
        </div>`;
    })
    .join("");
  // One tab stop per chart; the arrow keys move between its bars (Card, below).
  const explore = id ? ` data-chart="${esc(id)}" tabindex="0" aria-describedby="bars-help"` : "";
  return `<figcaption class="chart__title">${esc(title)}</figcaption>
    ${chartDek(dek)}${controls}
    <div class="bars"${explore}>${body}</div>
    ${pageNote(short ?? note)}`;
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
  // Past 12 months against the 12 before, when the records reach back that far.
  const dayISO = (d) => new Date(builtAt.getTime() - d * 864e5).toISOString().slice(0, 10);
  const inWindow = (from, to) => dated.filter((p) => firstFiled(p) > dayISO(from) && firstFiled(p) <= dayISO(to)).length;
  const recent = inWindow(365, 0), before = inWindow(730, 365);
  const title = first <= dayISO(730) && recent && before
    ? recent === before
      ? `New filings held steady: ${fmt(recent)} projects reached the city in the past 12 months, as in the year before`
      : `New filings ${recent > before ? "rose" : "fell"} to ${fmt(recent)} projects in the past 12 months, from ${fmt(before)} the year before`
    : "Projects first filed with the city, by quarter";
  CHARTS.quarter = {
    kind: "quarter", slug: "filings-by-quarter",
    title,
    note: `By the date of each project’s earliest city record, a pre-development meeting included. The city’s permit map keeps about three years, so the first and last quarters are partial (lighter); ${plural(missingDates, "project has", "projects have")} no filing date.`,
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
      return `<div class="cols__col${partial ? " cols__col--partial" : ""}" data-at="${k}"${tipAttr(`${QUARTER_NAMES[qq]} ${yy}${partial ? " (so far)" : ""}`, [["var(--chart)", plural(list.length, "project", "projects")], mid ? ["", `${fmt(mid)} of them middle housing`] : null, ["", plural(sumUnits(list), "home", "homes")]])}>
          <span class="cols__n">${list.length || ""}</span>
          <span class="cols__bar" style="height:${(100 * list.length) / max}%">
            <span class="cols__mid" style="height:${list.length ? (100 * mid) / list.length : 0}%"></span>
          </span>
          <span class="cols__q">${qq}${qq === "Q1" || k === keys[0] ? `<br>${yy}` : ""}</span>
        </div>`;
    })
    .join("");
  return `<figcaption class="chart__title">${esc(title)}</figcaption>
    <ul class="legend legend--small">
      <li><i style="background:var(--chart)"></i>Middle housing</li>
      <li><i style="background:var(--other)"></i>Other housing</li>
    </ul>
    <div class="cols" aria-hidden="true">${cols}</div>
    ${srTable(title, ["Quarter", "Projects", "Middle housing projects", "Homes"],
      CHARTS.quarter.cols.map((c) => [`${c.q} ${c.year}${c.partial ? " (partial)" : ""}`, fmt(c.projects), fmt(c.middle), fmt(c.homes)]))}
    ${pageNote(CHARTS.quarter.note)}`;
}

function sizeTable() {
  const total = sumUnits(projects);
  const sized = projects.filter((p) => p.units > 0), big = sized.filter((p) => p.units >= 20);
  const title = sized.length && big.length
    ? `Big projects, of 20 homes or more, are ${shareWords(big.length / sized.length)} of the total but hold ${shareWords(sumUnits(big) / total)} of the homes`
    : "Projects and homes by project size";
  CHARTS.size = {
    kind: "size", slug: "by-size", title,
    note: "Size counts every home in a project, across all its buildings, at every stage.",
    rows: SIZES.filter((s) => s.label !== "1 new home" || projects.some((p) => p.units === 1)).map((s) => {
      const list = projects.filter((p) => s.test(p.units));
      const homes = sumUnits(list);
      return { label: s.label, projects: list.length, homes, share: total ? homes / total : 0 };
    }),
  };
  CHARTS.size.csv = { rows: CHARTS.size.rows, columns: [
    { label: "size", value: (r) => r.label }, { label: "projects", value: (r) => r.projects },
    { label: "homes", value: (r) => r.homes }, { label: "share_of_homes", value: (r) => r.share.toFixed(4) }] };
  const rows = SIZES.filter((s) => s.label !== "1 new home" || projects.some((p) => p.units === 1)).map((s) => {
    const list = projects.filter((p) => s.test(p.units));
    const homes = sumUnits(list);
    return `<tr><th scope="row">${esc(s.label)}</th><td>${fmt(list.length)}</td><td>${list.length && homes ? fmt(homes) : "–"}</td>
      <td class="share"><span style="width:${total ? (100 * homes) / total : 0}%"></span>${total && homes ? `${Math.round((100 * homes) / total)}%` : ""}</td></tr>`;
  }).join("");
  return `<figcaption class="chart__title">${esc(title)}</figcaption>
    <table class="table">
      <thead><tr><th scope="col">Size</th><th scope="col">Projects</th><th scope="col">Homes</th><th scope="col">Share of homes</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>
    ${pageNote(CHARTS.size.note)}`;
}

// "Residential zones hold 49% of the homes; commercial and mixed-use zones, 34%"
function zoneTitle(groupHomes, total, noun = "homes") {
  const pct = (n) => Math.round((100 * n) / Math.max(1, total));
  const name = (g) => g.replace(" & ", " and ").replace(/^[A-Z]/, (c) => c).replace(/(?<=.)\b([A-Z])/g, (c) => c.toLowerCase());
  const [a, b] = groupHomes.filter(([, n]) => n > 0);
  if (!a) return `${noun[0].toUpperCase()}${noun.slice(1)} by zoning`;
  if (pct(a[1]) > 50 || !b) return `${shareWords(a[1] / Math.max(1, total)).replace(/^./, (c) => c.toUpperCase())} of the ${noun} are going up in ${name(a[0]).toLowerCase()} zones`;
  return `${name(a[0])} zones hold ${pct(a[1])}% of the ${noun}; ${name(b[0]).toLowerCase()} zones, ${pct(b[1])}%`.replace(/mixed use/gi, (w) => w.replace(" ", "-"));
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

const median = (list) => {
  const v = [...list].sort((a, b) => a - b), m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
};

// --------------------------------------------------------------------------
// Phase 2 of issue #98: the pipeline flow, density against transit, and the
// middle-housing waffle. Each draws HTML on the page and its own SVG for the
// download, from the same CHARTS spec.

const hpaRound = (v) => (v >= 20 ? Math.round(v) : Math.round(v * 10) / 10);
const milesText = (m) => (m < 0.1 ? "under 0.1 mile" : `${m.toFixed(1)} ${m.toFixed(1) === "1.0" ? "mile" : "miles"}`);
// One step through the arrow keys (Card.step) for charts that aren't bars.
const navAttrs = (id, label) =>
  ` data-chart="${esc(id)}" tabindex="0" role="group" aria-label="${esc(label)}" aria-describedby="bars-help"`;

// Rounds parts to whole squares that add up to the rounded whole (largest remainder).
function apportion(values, per) {
  const q = values.map((v) => v / per);
  const out = q.map(Math.floor);
  let left = Math.round(q.reduce((a, b) => a + b, 0)) - out.reduce((a, b) => a + b, 0);
  q.map((v, i) => [v - Math.floor(v), i]).sort((a, b) => b[0] - a[0] || a[1] - b[1])
    .forEach(([, i]) => { if (left > 0) { out[i] += 1; left -= 1; } });
  return out;
}

// B. Pipeline flow: every project from proposal to built, left to right, as
// one bar whose pieces are as wide as each stage's homes (or projects).
// Issue 194: three groups, not one sequence. Stalled projects sit at the end
// of the group they stalled from.
const stalledFrom = (p) => (p.stalledFrom === "Pre-Application" ? "Pre-Application" : "Applied");
const FLOW = [
  { key: "explore", stage: "Pre-Application", label: Stages.label("Pre-Application"), test: (p) => p.status === "Pre-Application" },
  { key: "explore-stalled", stage: "Stalled", label: Stages.stalledOf({ stalledFrom: "Pre-Application" }).label, test: (p) => p.status === "Stalled" && stalledFrom(p) === "Pre-Application" },
  { key: "applied", stage: "Applied", label: Stages.label("Applied"), test: (p) => p.status === "Applied" },
  { key: "approved", stage: "Approved", label: Stages.label("Approved"), test: (p) => p.status === "Approved" },
  { key: "building", stage: "Under Construction", label: Stages.label("Under Construction"), test: (p) => p.status === "Under Construction" },
  { key: "applied-stalled", stage: "Stalled", label: Stages.stalledOf({ stalledFrom: "Applied" }).label, test: (p) => p.status === "Stalled" && stalledFrom(p) === "Applied" },
  { key: "complete", stage: "Complete", label: Stages.label("Complete"), test: (p) => p.status === "Complete" },
];
const FLOW_GROUPS = [
  { label: Stages.label("Pre-Application"), keys: ["explore", "explore-stalled"] },
  { label: "In the pipeline", keys: ["applied", "approved", "building", "applied-stalled"] },
  { label: "Built", keys: ["complete"] },
];
const flowStep = (p) => FLOW.find((f) => f.test(p));
// Stalled while exploring is the exploration gold, fading (issue 194).
const fadingGold = () => FADING || getComputedStyle(document.documentElement).getPropertyValue("--stalled-explore").trim();

function flowChart() {
  delete CHARTS.flow;
  const m = byCount(), N = countNoun(), one = N === "projects" ? "project" : "home";
  const items = projects.filter((p) => flowStep(p));
  const total = m(items);
  if (!total) return "";
  const steps = FLOW.map((f) => {
    const list = items.filter((p) => f.test(p));
    // The piece's index in stageSegs(), so the key highlights it with the rest.
    const sample = { status: f.stage, stalledFrom: f.key === "explore-stalled" ? "Pre-Application" : "Applied" };
    const si = stageSegs().findIndex((s) => s.test(sample));
    return { ...f, si, color: (stageSegs()[si] || {}).color, items: list, n: m(list), homes: sumUnits(list), share: m(list) / total };
  }).filter((f) => f.n > 0 && f.si >= 0);
  let at = 0;
  const groups = FLOW_GROUPS.map((g) => {
    const inGroup = items.filter((p) => g.keys.includes(flowStep(p).key));
    const n = m(inGroup), stalled = m(inGroup.filter((p) => p.status === "Stalled"));
    const out = { ...g, n, stalled, share: n / total, from: at };
    at += n / total;
    return out;
  }).filter((g) => g.n > 0);
  const built = m(items.filter((p) => ["Under Construction", "Complete"].includes(p.status)));
  const stalledAll = m(items.filter((p) => p.status === "Stalled"));
  const paper = total - built - stalledAll, r = built ? paper / built : 0;
  const ratio = r >= 10 ? fmt(Math.round(r)) : Number.isInteger(Math.round(r * 10) / 10) ? NUMBER_WORDS[Math.round(r)] : String(Math.round(r * 10) / 10);
  const title = !built ? `None of the ${N} on this map are under construction yet`
    : r >= 1 ? `For every ${one} being built, ${ratio} more ${ratio === "one" ? "is" : "are"} still on paper`
    : `${pct(built / total)}% of the ${N} on this map are already being built`;
  const done = items.filter((p) => p.status === "Complete").length;
  const left = HIDE_STALLED ? ALL.filter((p) => p.status === "Stalled").length : 0;
  const missing = COUNT === "homes" ? items.filter((p) => !(p.units > 0)).length : 0;
  // Projects only: say so, so the stage numbers don't look like they disagree
  // with the totals at the top, which add houses and ADUs (issue 247, finding 4).
  const singles = COUNT === "homes" && TOTALS ? Object.entries(TOTALS).filter(([st]) => !stalledOut(st)).reduce((n, [, s]) => n + (s.houses || 0) + (s.adus || 0), 0) : 0;
  const apart = singles ? `Counts projects of two or more homes, so it leaves out the ${fmt(singles)} houses and ADUs built one at a time that the totals at the top include. ` : "";
  const note = apart + `${COUNT === "projects" ? "Widths count projects of every size." : "Widths count homes."} “On paper” means under exploration, applied for or approved; stalled projects (no city filings in 18 months, or every building permit expired) aren’t counted as either; “being built” includes ${done ? plural(done, "finished project", "finished projects") : "finished projects"}. ` +
    `${missing ? `${plural(missing, "project has", "projects have")} no home count yet. ` : ""}${left ? `Leaves out ${plural(left, "stalled project", "stalled projects")}. ` : ""}` +
    "A snapshot of where projects stand today: it doesn’t show how many proposals go on to be built.";
  CHARTS.flow = { kind: "flow", slug: "pipeline-flow", title, note, steps, groups, measure: m, unit: N,
    rows: [{ label: "", map: "", items }], shareOf: () => `the ${N} shown`,
    dek: COUNT === "projects" ? "Widths count projects, not homes." : "",
    csv: { rows: steps, columns: [
      { label: "stage", value: (f) => f.label }, { label: "group", value: (f) => FLOW_GROUPS.find((g) => g.keys.includes(f.key)).label },
      { label: "homes", value: (f) => f.homes }, { label: "projects", value: (f) => f.items.length },
      { label: `share_of_${N}`, value: (f) => f.share.toFixed(4) }] } };
  const segs = steps.map((f, i) =>
    `<span class="flow__seg" data-row="0" data-s="${f.si}" data-f="${f.key}" data-k="${i}" style="flex-grow:${f.n};background:${f.color}"></span>`).join("");
  const brackets = groups.map((g) =>
    `<div class="flow__group" style="left:${(100 * g.from).toFixed(2)}%;width:${(100 * g.share).toFixed(2)}%"><span class="flow__glabel"><b>${pct(g.share)}%</b>${g.share >= 0.08 ? ` <span>${esc(g.label.toLowerCase())}${g.stalled ? ` · ${fmt(g.stalled)} stalled` : ""}</span>` : ""}</span></div>`).join("");
  const other = (f) => (N === "projects" ? plural(f.homes, "home", "homes") : plural(f.items.length, "project", "projects"));
  const key = steps.map((f) => `<li data-s="${f.si}"><i style="background:${f.color}"></i>${esc(f.label)} <b>${fmt(f.n)}</b> <small>${other(f)}</small></li>`).join("");
  const short = apart + `“On paper” is under exploration, applied for or approved; stalled is neither; “being built” includes ${done ? plural(done, "finished project", "finished projects") : "finished projects"}.` +
    `${missing ? ` ${plural(missing, "project has", "projects have")} no home count yet.` : ""} A snapshot, not a forecast of how many proposals get built.`;
  return `<figcaption class="chart__title">${esc(title)}</figcaption>
    <div class="flow"${navAttrs("flow", title)}>
      <div aria-hidden="true">
        <div class="flow__groups">${brackets}</div>
        <div class="flow__bar">${segs}</div>
        <ul class="flow__key">${key}</ul>
      </div>
    </div>
    ${srTable(title, ["Stage", "Homes", "Projects", `Share of ${N}`], steps.map((f) => [f.label, fmt(f.homes), fmt(f.items.length), `${pct(f.share)}%`]))}
    ${pageNote(short)}`;
}

function flowSvg(spec) {
  const x0 = PAD, w = SVG_W - 2 * PAD, barH = 56, notch = 16;
  return frame(spec, (parts, y) => {
    // Brackets: each group's share over its part of the bar.
    y += 30;
    spec.groups.forEach((g) => {
      const gx = x0 + w * g.from, gw = w * g.share;
      parts.push(t(gx + 4, y, `${pct(g.share)}%`, { size: 24, weight: 700 }));
      parts.push(t(gx + 10 + textWidth(`${pct(g.share)}%`, 24, 700), y, fitText(g.label.toLowerCase(), 17, Math.max(10, gw - textWidth(`${pct(g.share)}%`, 24, 700) - 20)), { size: 17, fill: INK2 }));
      parts.push(`<path d="M${(gx + 2).toFixed(1)},${y + 20} v-8 h${(gw - 4).toFixed(1)} v8" fill="none" stroke="${INK}" stroke-width="1.5"/>`);
    });
    y += 28;
    // The bar: chevrons, each as wide as its stage's share.
    let x = x0;
    const total = spec.steps.reduce((a, f) => a + f.n, 0);
    const at = [];
    spec.steps.forEach((f, i) => {
      const sw = Math.max(notch + 4, (w * f.n) / total);
      const last = i === spec.steps.length - 1;
      const pts = [[x, y], [x + sw - (last ? 0 : notch), y], [x + sw, y + barH / 2], [x + sw - (last ? 0 : notch), y + barH], [x, y + barH]];
      if (i) pts.push([x + notch, y + barH / 2]);
      if (last) pts.splice(2, 1);
      parts.push(`<polygon points="${pts.map((p) => p.map((v) => v.toFixed(1)).join(",")).join(" ")}" fill="${stageSegs()[f.si].color}" stroke="${PAPER}" stroke-width="3" stroke-linejoin="round"/>`);
      at.push(x + (i ? notch : 0));
      x += sw;
    });
    // Labels under the bar: a second line when they would run into each other.
    y += barH + 30;
    const ends = [-Infinity, -Infinity];
    let lines = 1;
    spec.steps.forEach((f, i) => {
      const n = fmt(f.n), lw = Math.max(textWidth(f.label, 16), textWidth(n, 22, 700));
      let lx = Math.min(at[i] + 4, SVG_W - PAD - lw);
      let row = lx < ends[0] + 16 ? 1 : 0;
      if (row === 1) { lx = Math.max(lx, ends[1] + 16); lines = 2; }
      const ly = y + row * 52;
      if (row) parts.push(`<line x1="${(at[i] + 4).toFixed(1)}" x2="${(at[i] + 4).toFixed(1)}" y1="${y - 26}" y2="${ly - 16}" stroke="${MUTED}" stroke-width="1"/>`);
      parts.push(t(lx, ly, f.label, { size: 16, fill: INK2 }));
      parts.push(t(lx, ly + 24, n, { size: 22, weight: 700 }));
      ends[row] = lx + lw;
    });
    return y + (lines - 1) * 52 + 40;
  });
}

// C. Density against transit: one dot per project, sized by homes.
const DOT_R = (u, k = 1) => k * Math.min(22, Math.max(3, Math.sqrt(u)));
const SIZE_KEY = [10, 50, 200];
const fracMile = (v) => (v === 0 ? "0" : `${Math.floor(v) || ""}${v % 1 ? "½" : ""}`);

function scatterChart() {
  delete CHARTS.scatter;
  const list = projects.filter((p) => Number.isFinite(p.homesPerAcre) && p.homesPerAcre > 0 && Number.isFinite(p.transitMiles));
  if (list.length < 5) return "";
  const sc = densityScale(list.map((p) => p.homesPerAcre));
  const xMax = Math.max(1, Math.ceil(Math.max(...list.map((p) => p.transitMiles)) * 2) / 2);
  const X = (mi) => Math.min(Math.max(mi, 0), xMax) / xMax;
  const near = list.filter((p) => p.transitMiles <= 0.5), far = list.filter((p) => p.transitMiles > 0.5);
  const mid = (l) => fmt(hpaRound(median(l.map((p) => p.homesPerAcre))));
  const ratio = near.length >= 3 && far.length >= 3 ? median(near.map((p) => p.homesPerAcre)) / median(far.map((p) => p.homesPerAcre)) : 0;
  const title = ratio >= 1.5
    ? `Projects near frequent buses are ${timesWords(ratio)} as dense as those farther out`
    : ratio
    ? `Near frequent buses, the typical project builds ${mid(near)} homes per acre; farther out, ${mid(far)}`
    : "Homes per acre and distance to frequent transit";
  const note = `One dot per project with both a home count and a known site size (${plural(list.length, "project", "projects")} of ${fmt(projects.length)}), sized by its homes. “Near” is within half a mile in a straight line of a stop where a bus runs every 15 minutes or better, 10 a.m. to 2 p.m. on weekdays; “typical” is the median. Homes per acre is on a logarithmic scale: each step is a multiple.`;
  const byMiles = [...list].sort((a, b) => a.transitMiles - b.transitMiles || a.homesPerAcre - b.homesPerAcre);
  const order = new Map(byMiles.map((p, i) => [p.id, i]));
  const m = byCount(), N = countNoun(), placed = projects.filter((p) => Number.isFinite(p.transitMiles));
  const near2 = m(placed.filter((p) => p.transitMiles <= 0.5));
  const dek = [ratio >= 1.5 ? `The typical project within half a mile of a frequent bus has ${mid(near)} homes per acre; farther out, ${mid(far)}.` : "",
    m(placed) ? `Across the map, ${pct(near2 / m(placed))}% of the ${N} are within half a mile of a frequent bus stop.` : ""].filter(Boolean).join(" ");
  const short = `One dot per project with a home count and a known site size (${fmt(list.length)} of ${fmt(projects.length)}), sized by its homes. “Typical” is the median. Homes per acre is on a logarithmic scale.`;
  CHARTS.scatter = { kind: "scatter", slug: "density-vs-transit", title, dek, note, list, scale: sc, xMax,
    csv: { rows: byMiles, columns: [
      { label: "project", value: (p) => p.name }, { label: "id", value: (p) => p.id }, { label: "stage", value: (p) => p.status },
      { label: "homes", value: (p) => p.units }, { label: "homes_per_acre", value: (p) => p.homesPerAcre },
      { label: "miles_to_frequent_transit", value: (p) => p.transitMiles }, { label: "stop", value: (p) => p.transitStop || "" }] } };
  // A little room top and bottom so the end dots don't sit on the axis.
  const top = (v) => (5 + 90 * (1 - sc.x(v))).toFixed(2);
  const left = (mi) => (100 * X(mi)).toFixed(2);
  const dots = [...list].sort((a, b) => b.units - a.units).map((p) => {
    const d = 2 * DOT_R(p.units);
    return `<span class="scatter__dot" data-id="${esc(p.id)}" data-s="${segOf(p)}" data-k="${order.get(p.id)}" style="left:${left(p.transitMiles)}%;top:${top(p.homesPerAcre)}%;width:${d}px;height:${d}px;background:${(stageSegs()[segOf(p)] || {}).color || colorOf(p.status)}"></span>`;
  }).join("");
  const grid = sc.ticks.map((v) => `<span class="scatter__grid" style="top:${top(v)}%"><span>${fmt(v)}</span></span>`).join("");
  const xticks = [];
  for (let v = 0; v <= xMax + 1e-9; v += 0.5) xticks.push(`<span class="scatter__tick" style="left:${left(v)}%">${fracMile(v)}</span>`);
  const refs = [0.25, 0.5].map((v) => `<span class="scatter__ref" style="left:${left(v)}%"><span>${v === 0.25 ? "¼" : "½"} mi</span></span>`).join("");
  const sizes = SIZE_KEY.map((u) => `<i style="width:${2 * DOT_R(u)}px;height:${2 * DOT_R(u)}px"></i>${fmt(u)}`).join(" ");
  return `<figcaption class="chart__title">${esc(title)}</figcaption>
    ${chartDek(dek)}
    <div class="scatter"${navAttrs("scatter", title)}>
      <div aria-hidden="true">
        <p class="scatter__key"><span>Homes per acre</span><span class="scatter__sizes">Dot size: ${sizes} homes</span></p>
        <div class="scatter__plot">
          <span class="scatter__near" style="width:${left(0.5)}%"></span>
          ${grid}${refs}${dots}
        </div>
        <div class="scatter__axis">${xticks.join("")}</div>
        <p class="scatter__unit">Miles to the nearest frequent bus stop</p>
      </div>
    </div>
    ${srTable(title, ["Project", "Stage", "Homes", "Homes per acre", "Miles to frequent transit"],
      byMiles.map((p) => [p.name, Stages.of(p), fmt(p.units), fmt(hpaRound(p.homesPerAcre)), p.transitMiles.toFixed(2)]))}
    ${pageNote(short)}`;
}

function scatterSvg(spec) {
  const left = PAD + 56, right = SVG_W - PAD - 10, plotH = 480, k = 1.4;
  const w = right - left;
  const X = (mi) => left + (w * Math.min(mi, spec.xMax)) / spec.xMax;
  return frame(spec, (parts, y) => {
    const present = stageSegs().filter((s) => spec.list.some(s.test));
    y = legendRow(parts, y, present.map((s) => ({ label: s.label, color: s.color })));
    // Dot sizes.
    let sx = PAD;
    parts.push(t(sx, y + 8, "Dot size:", { size: 16, fill: INK2 }));
    sx += textWidth("Dot size:", 16) + 14;
    SIZE_KEY.forEach((u) => {
      const r = DOT_R(u, k);
      parts.push(`<circle cx="${(sx + r).toFixed(1)}" cy="${y + 2}" r="${r.toFixed(1)}" fill="none" stroke="${INK2}" stroke-width="1.2"/>`);
      parts.push(t(sx + 2 * r + 6, y + 8, fmt(u), { size: 16, fill: INK2 }));
      sx += 2 * r + 14 + textWidth(fmt(u), 16);
    });
    parts.push(t(sx, y + 8, "homes", { size: 16, fill: INK2 }));
    y += 52;
    parts.push(t(PAD, y - 14, "Homes per acre", { size: 16, weight: 600, fill: INK2 }));
    const top = y, base = y + plotH;
    const Y = (v) => base - 0.05 * plotH - 0.9 * plotH * spec.scale.x(v);
    parts.push(`<rect x="${left}" y="${top}" width="${(X(0.5) - left).toFixed(1)}" height="${plotH}" fill="${RULE}" opacity="0.35"/>`);
    spec.scale.ticks.forEach((v) => {
      parts.push(`<rect x="${left}" y="${Y(v).toFixed(1)}" width="${w}" height="1" fill="${RULE}"/>`);
      parts.push(t(left - 10, Y(v) + 5, fmt(v), { size: 15, fill: MUTED, anchor: "end" }));
    });
    [0.25, 0.5].forEach((v) => {
      parts.push(`<line x1="${X(v).toFixed(1)}" x2="${X(v).toFixed(1)}" y1="${top}" y2="${base}" stroke="${INK2}" stroke-width="1.2" stroke-dasharray="5 4"/>`);
      parts.push(t(X(v) + 5, top + 16, `${v === 0.25 ? "¼" : "½"} mile`, { size: 14, weight: 600, fill: INK2 }));
    });
    [...spec.list].sort((a, b) => b.units - a.units).forEach((p) => {
      parts.push(`<circle cx="${X(p.transitMiles).toFixed(1)}" cy="${Y(p.homesPerAcre).toFixed(1)}" r="${DOT_R(p.units, k).toFixed(1)}" fill="${colorOf(p.status)}" fill-opacity="0.9" stroke="${PAPER}" stroke-width="1.2"/>`);
    });
    parts.push(`<rect x="${left}" y="${base}" width="${w}" height="1.5" fill="${INK}"/>`);
    for (let v = 0; v <= spec.xMax + 1e-9; v += 0.5) {
      parts.push(`<rect x="${X(v).toFixed(1)}" y="${base}" width="1" height="7" fill="${INK}"/>`);
      parts.push(t(X(v), base + 26, fracMile(v), { size: 15, fill: MUTED, anchor: "middle" }));
    }
    parts.push(t(left + w / 2, base + 52, "Miles to the nearest frequent bus stop", { size: 15, fill: MUTED, anchor: "middle" }));
    return base + 60;
  });
}

// D. Middle housing as a waffle: each square is 10 homes (or one project),
// shaded by stage, middle housing beside everything else.
const WAFFLE_COLS = 20;

function waffleChart() {
  delete CHARTS.middle;
  const counted = projects.filter((p) => p.units > 0);
  if (!counted.length) return "";
  const mid = counted.filter((p) => p.middleHousing);
  const shareP = mid.length / counted.length, shareH = sumUnits(mid) / Math.max(1, sumUnits(counted));
  const title = shareP > 0.5 && shareH < 0.5
    ? `Middle housing is most of the projects but only ${pct(shareH)}% of the homes`
    : `Middle housing is ${pct(shareP)}% of the projects and ${pct(shareH)}% of the homes`;
  const unsized = projects.filter((p) => !(p.units > 0)), unsizedMid = unsized.filter((p) => p.middleHousing).length;
  const left = unsized.length ? ` Leaves out ${plural(unsized.length, "project", "projects")} with no home count yet${!unsizedMid ? "" : unsized.length === 1 ? ", a middle housing project" : `, ${fmt(unsizedMid)} of them middle housing`}.` : "";
  const byP = COUNT === "projects", per = byP ? 1 : 10, m = byP ? byProjects : sumUnits, N = countNoun();
  const scale = byP ? "Each square is one project" : `Each square is ${per} homes`;
  const groups = [
    { label: "Middle housing", map: "type=middle", items: mid },
    { label: "Other housing", map: `type=${[...OTHER_TYPES, UNKNOWN_TYPE].map(stageSlug).join(",")}`, items: counted.filter((p) => !p.middleHousing) },
  ].map((g) => {
    const stages = stageSegs().map((s, si) => ({ si, items: g.items.filter(s.test) })).filter((b) => b.items.length);
    const squares = apportion(stages.map((b) => m(b.items)), per);
    return { ...g, n: m(g.items), share: m(g.items) / Math.max(1, m(counted)), blocks: stages.map((b, i) => ({ ...b, squares: squares[i] })) };
  });
  const note = `Counts the ${plural(counted.length, "project", "projects")} with a home count, at every stage.${left}${byP ? "" : " Squares are rounded to the nearest 10 homes, so a stage with fewer than 5 homes in a group may have none."} Middle housing follows Washington’s definition: duplexes through sixplexes, townhouses, stacked flats, courtyard apartments and cottage housing.`;
  const short = `Counts the ${plural(counted.length, "project", "projects")} with a home count.${left}${byP ? "" : " Squares are rounded to the nearest 10 homes."}`;
  const csvRows = groups.flatMap((g) => g.blocks.map((b) => ({ g, b })));
  CHARTS.middle = { kind: "waffle", slug: "middle-housing-share", title, note, groups, per, scale, measure: m, unit: N,
    rows: groups, shareOf: (row) => `${row.label.toLowerCase()}’s ${N}`,
    dek: byP ? "Squares count projects, not homes." : "",
    csv: { rows: csvRows, columns: [
      { label: "group", value: (r) => r.g.label }, { label: "stage", value: (r) => stageSegs()[r.b.si].name },
      { label: "homes", value: (r) => sumUnits(r.b.items) }, { label: "projects", value: (r) => r.b.items.length },
      { label: byP ? "squares_one_project_each" : `squares_${per}_homes_each`, value: (r) => r.b.squares }] } };
  let k = 0;
  const panels = groups.map((g, gi) => {
    const cells = g.blocks.flatMap((b) => Array.from({ length: b.squares }, (_v, j) =>
      `<span class="waffle__cell" data-row="${gi}" data-s="${b.si}"${j ? "" : ` data-k="${k++}"`} style="background:${stageSegs()[b.si].color}"></span>`)).join("");
    return `<div class="waffle__panel">
        <p class="waffle__head"><b>${esc(g.label)}</b> ${countWord(g.n)} · ${pct(g.share)}%</p>
        <div class="waffle__grid" style="--cols:${WAFFLE_COLS}">${cells}</div>
      </div>`;
  }).join("");
  return `<figcaption class="chart__title">${esc(title)}</figcaption>
    <div class="waffle"${navAttrs("middle", title)}>
      <div class="waffle__panels" aria-hidden="true">${panels}</div>
    </div>
    <p class="waffle__scale" aria-hidden="true"><i></i>${esc(scale)}</p>
    ${srTable(`${title} (${byP ? "projects" : "homes"} by stage)`, ["Group and stage", "Homes", "Projects"],
      groups.flatMap((g) => [[`${g.label}, all stages`, fmt(sumUnits(g.items)), fmt(g.items.length)],
        ...g.blocks.map((b) => [`${g.label}, ${stageSegs()[b.si].label.toLowerCase()}`, fmt(sumUnits(b.items)), fmt(b.items.length)])]))}
    ${pageNote(short)}`;
}

function waffleSvg(spec) {
  const cell = 22, gap = 3, step = cell + gap, panelW = WAFFLE_COLS * step - gap, between = 60;
  return frame(spec, (parts, y) => {
    const all = stageSegs();
    const present = all.filter((s, si) => spec.groups.some((g) => g.blocks.some((b) => b.si === si && b.squares)));
    y = legendRow(parts, y, [...present.map((s) => ({ label: s.label, color: s.color, square: true }))]);
    parts.push(t(PAD, y + 4, spec.scale, { size: 17, fill: INK2 }));
    y += 40;
    let bottom = y;
    spec.groups.forEach((g, gi) => {
      const x = PAD + gi * (panelW + between);
      parts.push(t(x, y, g.label, { size: 20, weight: 700 }));
      parts.push(t(x + textWidth(g.label, 20, 700) + 12, y, `${countWord(g.n, spec.unit)} · ${pct(g.share)}%`, { size: 17, fill: INK2 }));
      let i = 0;
      g.blocks.forEach((b) => {
        for (let j = 0; j < b.squares; j++, i++) {
          const cx = x + (i % WAFFLE_COLS) * step, cy = y + 16 + Math.floor(i / WAFFLE_COLS) * step;
          parts.push(`<rect x="${cx}" y="${cy}" width="${cell}" height="${cell}" fill="${stageSegs()[b.si].color}"/>`);
        }
      });
      bottom = Math.max(bottom, y + 16 + Math.ceil(i / WAFFLE_COLS) * step);
    });
    return bottom;
  });
}

// --------------------------------------------------------------------------
// The pipeline over time, from the daily log (data/pipeline-history.csv).
// Hidden until the log covers HISTORY_MIN_DAYS, so it never shows a stub.

const HISTORY_MIN_DAYS = 30;
const HISTORY_SERIES = [
  { key: "pipeline", label: "In the permit process", value: (r) => r.applied_homes + r.approved_homes + r.under_construction_homes, color: "ink" },
  { key: "building", label: Stages.label("Under Construction"), stage: "Under Construction", value: (r) => r.under_construction_homes },
  { key: "proposed", label: Stages.label("Pre-Application"), stage: "Pre-Application", value: (r) => r.pre_application_homes },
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
  const note = "Counted each morning from the map. Projects with no reported number of homes aren’t included. A jump can mean a large project changed stage or was added, or a change in how the map reads the city’s records.";
  CHARTS.history = { kind: "line", slug: "pipeline-over-time", title, note, rows,
    csv: { rows, columns: [{ label: "date", value: (r) => r.date },
      ...HISTORY_SERIES.map((s) => ({ label: `homes_${s.key}`, value: (r) => s.value(r) }))] } };
  fig.hidden = false;
  fig.innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <ul class="legend legend--small">${HISTORY_SERIES.map((s) => `<li><i style="background:${seriesColor(s)}"></i>${esc(s.label)}</li>`).join("")}</ul>
    ${lineBox("history", title, lineSvgInner(rows, 640, 240, 13, true, notesFor("history")))}
    ${srTable(`${title} (weekly)`, ["Date", ...HISTORY_SERIES.map((x) => x.label)],
      rows.filter((r, i) => i % 7 === 0 || i === rows.length - 1).map((r) => [apDate(r.date), ...HISTORY_SERIES.map((x) => fmt(x.value(r)))]))}
    ${pageNote(note)}`;
  chartTools("history");
}

// The plot itself: shared by the page (viewBox scales it) and the download.
function lineSvgInner(rows, w, h, size, standalone, notes = []) {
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
  // Chart notes (issue 236): a dashed rule at the date, the words at its top.
  notes.forEach((n) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(n.at) || +new Date(n.at) < t0 || +new Date(n.at) > t1) return;
    const x = X(n.at), right = x > left + pw * 0.7;
    parts.push(`<line x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${top}" y2="${top + ph}" stroke="${INK2}" stroke-width="1" stroke-dasharray="3 3"/>`);
    parts.push(`<text x="${(x + (right ? -5 : 5)).toFixed(1)}" y="${(top + size).toFixed(1)}" font-family="${esc(SANS)}" font-size="${size}" fill="${INK2}" text-anchor="${right ? "end" : "start"}">${esc(n.text)}</text>`);
  });
  if (standalone) parts.push(lineStops(rows.map((r) => ({ x: X(r.date), head: apDate(r.date),
    rows: HISTORY_SERIES.map((s) => ({ color: s.stage ? colorOf(s.stage) : INK, text: `${s.label}: ${plural(s.value(r), "home", "homes")}`, y: Y(s.value(r)) })) })), top, ph));
  const body = parts.join("");
  return standalone ? `<svg viewBox="0 0 ${w} ${h}" width="100%" preserveAspectRatio="xMidYMid meet" aria-hidden="true">${body}</svg>` : body;
}

function lineSvg(spec) {
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, HISTORY_SERIES.map((s) => ({ label: s.label, color: s.stage ? colorOf(s.stage) : INK, square: true }))) + 8;
    parts.push(`<g transform="translate(${PAD - 10},${y})">${lineSvgInner(spec.rows, SVG_W - 2 * PAD + 10, 380, 16, false, notesFor("history"))}</g>`);
    return y + 380;
  });
}

// --------------------------------------------------------------------------

// The count switch, sort buttons and "show all" under a chart title.
function ctlGroup(label, name, value, options) {
  return `<div class="measure chartctl" role="group" aria-label="${esc(label)}">${options.map(([v, text]) =>
    `<button type="button" data-ctl="${name}" data-value="${esc(v)}" aria-pressed="${String(String(v) === String(value))}">${esc(text)}</button>`).join("")}</div>`;
}

// Every new home, counted once by the build (issue 123): homes in projects
// plus houses and ADUs built one at a time. The homes headline reads these,
// so it matches the map's. The charts below count projects of 2+ homes.
let TOTALS = null, TOTALS_ALL = null;
const totalIn = (names, field = "homes") => names.filter((name) => !stalledOut(name)).reduce((n, name) => n + ((TOTALS && TOTALS[name] || {})[field] || 0), 0);

function draw() {
  const inStages = (names) => projects.filter((p) => names.includes(p.status));
  const m = byCount(), N = countNoun();
  const homesMode = COUNT !== "projects" && TOTALS;
  const pipeline = homesMode ? totalIn(PIPELINE) : m(inStages(PIPELINE));
  const building = homesMode ? totalIn(["Under Construction"]) : m(inStages(["Under Construction"]));
  const proposed = homesMode ? totalIn(["Pre-Application"]) : m(inStages(["Pre-Application"]));
  const allStages = STAGES.map((st) => st.name);
  const houses = totalIn(allStages, "houses"), adus = totalIn(allStages, "adus");
  const single = [houses ? plural(houses, "house", "houses") : "", adus ? plural(adus, "ADU", "ADUs") : ""].filter(Boolean).join(" and ");
  const singleNote = single ? ` The homes count ${single} built one at a time; the charts below are about projects of two or more homes.` : "";
  const missing = projects.filter((p) => !(p.units > 0)).length;

  document.getElementById("dek").innerHTML = COUNT === "projects"
    ? `<b>${fmt(pipeline)}</b> housing projects are working their way through Spokane’s permits, <b>${fmt(building)}</b> of them already under construction; developers are exploring <b>${fmt(proposed)}</b> more. Here’s what they are and where.`
    : `At least <b>${fmt(pipeline)}</b> homes are working their way through Spokane’s permits, <b>${fmt(building)}</b> of them already under construction; developers are exploring <b>${fmt(proposed)}</b> more. Here’s what they are and where.${singleNote}`;
  document.getElementById("asof").textContent = `Data as of ${apDate(builtAt)}, covering ${plural(ALL.length, "project", "projects")}. Updated every morning from the city’s permit records.`;
  const stale = window.Freshness ? window.Freshness.staleNote({ sourceDates }) : "";
  if (stale) document.getElementById("asof").insertAdjacentHTML("beforeend", ` <strong class="stale">${stale}</strong>`);
  const notesAsof = document.getElementById("notes-asof");
  if (notesAsof) notesAsof.textContent = `, as of ${apDate(builtAt)}`;
  drawStats(pipeline, building);
  const intro = document.getElementById("charts-intro");
  if (intro) intro.textContent = `Bars count ${COUNT === "projects" ? "projects" : "homes"}, colored by stage; darker is further along.${HIDE_STALLED ? ` ${cap(Stages.phrase("Stalled"))} projects are left out.` : ""}`;

  STAGES.forEach((st, i) => document.body.style.setProperty(`--s${i}`, st.color));

  // The key doubles as a highlighter: pick a stage to pick it out on every chart.
  // Stalled is two keys, one per color, as on the map (issue 194).
  document.getElementById("legend").innerHTML = stageSegs().map((s, i) => [s, i]).filter(([s]) => projects.some(s.test))
    .map(([s, i]) => `<li><button type="button" class="legend__btn" data-s="${i}" aria-pressed="${String(Card.highlight === i)}"><i style="background:${s.color}"></i>${esc(s.label)}</button></li>`)
    .join("");
  syncCountSwitch();
  syncStalledSwitch();

  // Building type, grouped.
  const typeRows = (list) => list.map((t) => ({ label: t, indent: true, map: `type=${stageSlug(t)}`, items: projects.filter((p) => typeOf(p) === t) })).filter((r) => r.items.length);
  const middleItems = projects.filter((p) => p.middleHousing);
  const otherItems = projects.filter((p) => OTHER_TYPES.includes(typeOf(p)));
  const share = (n) => pct(n / Math.max(1, m(projects)));
  const apts = projects.filter((p) => typeOf(p) === "Apartments");
  document.getElementById("chart-type").innerHTML = stackedBars({
    id: "type", slug: "by-building-type",
    title: m(apts) >= m(middleItems)
      ? `Apartments account for ${shareWords(m(apts) / Math.max(1, m(projects)))} of the ${N}`
      : `Middle housing accounts for ${shareWords(m(middleItems) / Math.max(1, m(projects)))} of the ${N}`,
    rows: [
      { header: true, label: "Middle housing", items: middleItems },
      ...typeRows(MIDDLE_TYPES),
      { header: true, label: "Other housing", items: otherItems },
      ...typeRows(OTHER_TYPES),
      ...typeRows([UNKNOWN_TYPE]).map((r) => ({ ...r, label: "Type not yet known", indent: false })),
    ],
    note: COUNT === "projects"
      ? "Bars count projects of every size. Building types are inferred from permit descriptions and home counts."
      : `Bars count homes; ${plural(missing, "project", "projects")} with no reported home count are listed as “not reported.” Building types are inferred from permit descriptions and home counts.`,
    short: COUNT === "projects" ? "" : `${plural(missing, "project", "projects")} with no reported home count show as “not reported.”`,
  });

  drawHood();
  document.getElementById("chart-quarter").innerHTML = quarterColumns();
  document.getElementById("chart-size").innerHTML = sizeTable();
  drawTop();
  drawZone();
  const layerCharts = designationCharts();

  document.getElementById("chart-flow").innerHTML = flowChart();
  document.getElementById("chart-middle").innerHTML = waffleChart();
  document.getElementById("chart-scatter").innerHTML = scatterChart();
  ["flow", "top", "type", "middle", "size", "hood", "zone", "scatter", ...layerCharts, "quarter"].forEach(chartTools);
  drawBenefitsFromProjects();
  Card.refresh();
}

// The key numbers: the pipeline, what's being built, and the 2046 target's
// pace once its files load (targetSection sets TARGET_STAT).
let TARGET_STAT = null;
let STAT_NUMS = [0, 0];
function drawStats(pipeline = STAT_NUMS[0], building = STAT_NUMS[1]) {
  STAT_NUMS = [pipeline, building];
  const stat = (n, label) => `<div class="stat"><b>${n}</b><span>${label}</span></div>`;
  document.getElementById("stats").innerHTML =
    stat(fmt(pipeline), `${countNoun()} in the permit pipeline`) +
    stat(fmt(building), "under construction") +
    (TARGET_STAT ? stat(`${TARGET_STAT.pct}%`, `of the yearly pace the ${TARGET_STAT.to} housing target needs <small>(city permits, all homes)</small>`) : "");
}

// Where: neighborhood councils (the 12 with the most homes or projects, or
// all of them) or City Council districts, one chart with a switch (issue 110).
function drawHood() {
  const m = byCount(), N = countNoun();
  // Houses and ADUs built one at a time count in each place's homes (issue
  // 123), from the build's totals, so a place's homes here match its page.
  const homesView = COUNT !== "projects";
  const singleIn = (kind, key) => {
    const b = homesView && TOTALS_ALL && (TOTALS_ALL[kind] || {})[key];
    return b ? Object.entries(b).filter(([st]) => !stalledOut(st)).reduce((n, [, x]) => n + (x.houses || 0) + (x.adus || 0), 0) : 0;
  };
  const rowTotal = (r) => m(r.items) + (r.single || 0);
  const allSingles = (kind) => (homesView && TOTALS_ALL ? Object.keys(TOTALS_ALL[kind] || {}).reduce((n, k) => n + singleIn(kind, k), 0) : 0);
  const dek = homesView && TOTALS_ALL ? "Gray ends: houses and ADUs built one at a time." : "";
  const place = `<div class="chartctls">${ctlGroup("Show", "place", VIEW.place, [["hood", "Neighborhoods"], ["district", "Council districts"]])}`;
  if (VIEW.place === "district") {
    const districts = [...new Set(projects.map((p) => p.councilDistrict).filter((d) => d != null))].sort();
    const rows = districts.map((d) => ({ label: `District ${d}`, map: `district=${d}`, items: projects.filter((p) => p.councilDistrict === d),
      single: singleIn("districts", String(d)) }));
    const top = [...rows].sort((a, b) => rowTotal(b) - rowTotal(a))[0];
    const all = Math.max(1, m(projects) + allSingles("districts"));
    document.getElementById("chart-hood").innerHTML = stackedBars({
      id: "hood", slug: "by-council-district",
      title: top ? `${top.label} has the most ${N}, ${pct(rowTotal(top) / all)}% of the city’s total` : `${N} by City Council district`,
      dek,
      rows,
      controls: `${place}</div>`,
      note: "Districts are found from each project’s map point.",
      short: "",
    });
    return;
  }
  const names = new Set(projects.map((p) => p.neighborhoodCouncil).filter(Boolean));
  if (homesView && TOTALS_ALL) Object.keys(TOTALS_ALL.hoods || {}).forEach((h) => { if (singleIn("hoods", h)) names.add(h); });
  const hoods = [...names]
    .map((h) => ({ label: h, map: `hood=${stageSlug(h)}`, items: projects.filter((p) => p.neighborhoodCouncil === h), single: singleIn("hoods", h) }));
  const byHomes = (a, b) => rowTotal(b) - rowTotal(a) || b.items.length - a.items.length || a.label.localeCompare(b.label);
  const byProj = (a, b) => b.items.length - a.items.length || sumUnits(b.items) - sumUnits(a.items) || a.label.localeCompare(b.label);
  const ranked = [...hoods].sort(COUNT === "projects" ? byProj : byHomes);
  let rows = VIEW.hoodAll ? ranked : ranked.slice(0, 12);
  if (VIEW.hood === "az") rows = [...rows].sort((a, b) => a.label.localeCompare(b.label));
  // The headline names the leaders; A to Z and the full list are reference views.
  const lead = ranked.slice(0, 3), total = Math.max(1, m(projects) + allSingles("hoods"));
  const title = VIEW.hood !== "az" && !VIEW.hoodAll && lead.length === 3
    ? `${lead[0].label}, ${lead[1].label} and ${lead[2].label} hold ${pct(lead.reduce((n, r) => n + rowTotal(r), 0) / total)}% of the ${N}`
    : VIEW.hoodAll
    ? `All ${hoods.length} neighborhood councils with new ${homesView ? "homes" : "projects"}${VIEW.hood === "az" ? ", A to Z" : `, by ${N}`}`
    : `The 12 neighborhood councils with the most ${N}${VIEW.hood === "az" ? ", A to Z" : ""}`;
  document.getElementById("chart-hood").innerHTML = stackedBars({
    id: "hood", slug: VIEW.hoodAll ? "neighborhoods" : "top-neighborhoods",
    title,
    dek,
    rows,
    controls: `${place}${ctlGroup("Sort", "hood", VIEW.hood, [["most", "Largest"], ["az", "A–Z"]])}${ctlGroup("How many", "hoodAll", VIEW.hoodAll ? "all" : "12", [["12", "Top 12"], ["all", `All ${hoods.length}`]])}</div>`,
    note: hoods.length >= 29
      ? `Every one of the city’s 29 neighborhood councils has new ${homesView ? "homes" : "projects"} on the map.`
      : `${hoods.length} of the city’s 29 neighborhood councils have new ${homesView ? "homes" : "projects"} on the map.`,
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
    // By default, one bar per zone family (issue 110); "Every zone" lists the codes.
    ZONE_GROUPS.forEach((g) => {
      const inGroup = zoned.filter((p) => (p.zoneGroup || "Other") === g);
      if (inGroup.length) zoneRows.push({ label: g, items: inGroup });
    });
  }
  const groupCounts = ZONE_GROUPS.map((g) => [g, m(zoned.filter((p) => (p.zoneGroup || "Other") === g))]).sort((a, b) => b[1] - a[1]);
  document.getElementById("chart-zone").innerHTML = stackedBars({
    id: "zone", slug: "by-zoning",
    title: zoneTitle(groupCounts, m(zoned), countNoun()),
    rows: zoneRows,
    controls: `<div class="chartctls">${ctlGroup("Order", "zone", VIEW.zone, [["grouped", "By zone family"], ["size", "Every zone"]])}</div>`,
    note: "Each project’s zone is the city zoning at its map point. Zone codes are the city’s own; see the Spokane Municipal Code for what each allows.",
    short: "Zone codes are the city’s own; the Spokane Municipal Code says what each allows.",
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
      short: "A project can be in more than one area. Designations show where a program applies, not whether a project uses it.",
    });
    drawn.push("desig");
  } else {
    desigFig.hidden = true;
  }

  // Incentives received (issue 139): council-approved contracts by program.
  // Programs stack, so the rows add up to more than the "any" total.
  const incFig = document.getElementById("chart-incentives");
  const incOf = (p) => (Array.isArray(p.incentives) ? p.incentives.filter((e) => e && e.status !== "applied") : []);   // approvals only
  const withInc = projects.filter((p) => incOf(p).length);
  if (incFig && withInc.length) {
    incFig.hidden = false;
    const has = (program, term) => projects.filter((p) => incOf(p).some((e) => e.program === program && (term === undefined || (e.term || null) === term)));
    const mfteRows = [[8, "8-year: market rate"], [12, "12-year: affordable rental"], [20, "20-year: affordable ownership"], [null, "Term not stated"]]
      .map(([t, label]) => ({ label, indent: true, map: `incentive=mfte${t || ""}`, items: has("mfte", t) }))
      .filter((row) => row.items.length);
    const rows = [
      { header: true, label: "MFTE (tax exemption)", items: has("mfte") },
      ...mfteRows,
      { label: "Parking 2 People", sub: "Homes on a former parking lot", map: "incentive=p2p", items: has("p2p") },
      { label: "Commercial Conversion", sub: "Office or retail turned into homes", map: "incentive=conversion", items: has("conversion") },
    ].filter((row) => row.header || row.items.length);
    const pct = share(m(withInc));
    incFig.innerHTML = stackedBars({
      id: "incentives", slug: "housing-incentives",
      title: `${pct < 1 ? "Under 1" : pct}% of the ${N} on this map come with a tax break`,
      rows,
      note: "Projects with a conditional contract the City Council has approved, from council agendas, the Official Gazette and city reports. Some older contracts haven’t been found, so these are floors. Programs stack, so a project can be in two rows.",
      short: "Council-approved contracts on record; some older ones haven’t been found. A project can be in two rows.",
    });
    drawn.push("incentives");
  } else if (incFig) {
    incFig.hidden = true;
  }

  // Wildfire (issues #56, issue 110): DNR's hazard rating only, all five tiers in
  // order, so the empty high-risk tiers show. Point-in-polygon, so it doesn't
  // lean on the city's permit data being complete.
  const fireFig = document.getElementById("chart-wildfire");
  const rated = projects.filter((p) => Number.isInteger(p.fireHazard));
  if (fireFig && rated.length) {
    fireFig.hidden = false;
    const levels = ["Very low", "Low", "Moderate", "High", "Very high"];
    const draft = !(layerMeta && layerMeta["wildfire-hazard"] && layerMeta["wildfire-hazard"].draft === false);
    const risky = rated.filter((p) => p.fireHazard >= 2);
    const riskShare = m(risky) / Math.max(1, m(rated));
    const title = !m(risky)
      ? `None of the ${N} on this map are in areas Washington DNR rates moderate or higher for wildfire hazard`
      : riskShare < 0.1
      ? `Very few ${N}, ${riskShare < 0.01 ? "under 1" : pct(riskShare)}%, are going up where Washington DNR rates wildfire hazard moderate or higher`
      : `${pct(riskShare)}% of the ${N} on this map are in areas DNR rates moderate or higher for wildfire hazard`;
    fireFig.innerHTML = stackedBars({
      id: "wildfire", slug: "wildfire-hazard",
      title,
      rows: levels.map((label, r) => ({ label, items: rated.filter((p) => p.fireHazard === r) })),
      note: `A project counts where its map point falls. Hazard is Washington DNR’s rating for each neighborhood-sized area${draft ? ", from its draft map" : ""}; it describes the area, not any one building. Areas: Washington DNR.`,
      short: `Washington DNR’s rating for each neighborhood-sized area${draft ? ", from its draft map" : ""}; it describes the area, not any one building.`,
    });
    drawn.push("wildfire");
  } else if (fireFig) {
    fireFig.hidden = true;
  }

  const tractFig = document.getElementById("chart-tracts");
  const measures = layerMeta && layerMeta.tracts && layerMeta.tracts.measures;
  const placed = projects.filter((p) => tractFacts[p.tract]);
  if (measures && placed.length) {
    const money = (v) => `$${(Math.round(v / 1000) * 1000).toLocaleString("en-US")}`;   // "$51,000", never "$51k" (house style)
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
      const income = VIEW.tract !== "burden";
      const rows = income ? incomeRows : burdenRows;
      const two = (a, b) => pct(m([...rows[a].items, ...rows[b].items]) / Math.max(1, m(placed)));
      const vintage = (layerMeta.tracts.vintage || "ACS").replace("ACS ", "");
      tractFig.hidden = false;
      tractFig.innerHTML = stackedBars({
        id: "tracts", slug: income ? "by-census-tract-income" : "by-census-tract-rent-burden",
        title: income
          ? `${cap(shareWords(two(0, 1) / 100))} of the ${N} are in the poorer two-fifths of the city’s census tracts`
          : `${cap(shareWords(two(3, 4) / 100))} of the ${N} are in the most rent-burdened two-fifths of the city’s census tracts`,
        dek: income ? "Tracts by median household income" : "Tracts by share of renters paying 30% or more of income on rent",
        rows: rows.map((r) => ({ ...r, indent: false })),
        controls: `<div class="chartctls">${ctlGroup("Tracts by", "tract", VIEW.tract, [["income", "Income"], ["burden", "Rent burden"]])}</div>`,
        note: `The ${Object.keys(tractFacts).length} tracts that share ground with the city are split into five equal-count groups by American Community Survey ${vintage} 5-year estimates, which have margins of error. A project counts in the tract its map point falls in. Census figures: U.S. Census Bureau.`,
        short: `${Object.keys(tractFacts).length} tracts in five equal-count groups, from American Community Survey ${vintage} 5-year estimates, which have margins of error.`,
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
let INK, INK2, MUTED, RULE, OTHER, PAPER, CHART, ACCENT, FADING;
function readColors(light = false) {
  const names = [...COLOR_NAMES, "stalled-explore", ...STAGES.map((_s, i) => `stage-${i}`)];
  const got = light && window.Theme ? Theme.light(names) : Object.fromEntries(names.map((n) => [n, brandColor(n)]));
  [INK, INK2, MUTED, RULE, OTHER, PAPER, CHART, ACCENT] = COLOR_NAMES.map((n) => got[n]);
  FADING = got["stalled-explore"];
  STAGES = STAGES.map((s, i) => ({ ...s, color: got[`stage-${i}`] || s.color }));
}
readColors();
function inLight(fn) {
  if (!(window.Theme && Theme.current() === "dark")) return fn();
  const keep = [INK, INK2, MUTED, RULE, OTHER, PAPER, CHART, ACCENT, STAGES, FADING];
  readColors(true);
  try { return fn(); } finally { [INK, INK2, MUTED, RULE, OTHER, PAPER, CHART, ACCENT, STAGES, FADING] = keep; }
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
  // One text with a tspan, so the words sit together in whatever font draws them:
  // two measured pieces left a gap when the image's font differed from the page's.
  const em = `<tspan font-weight="${TYPE.emWeight}"${TYPE.emStyle === "normal" ? "" : ` font-style="${TYPE.emStyle}"`}>in Progress</tspan>`;
  parts.push(t(x, y, "Spokane ", head).replace("Spokane </text>", `Spokane ${em}</text>`));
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
  items.forEach(({ label, color, square, dash, rng }) => {
    parts.push(rng
      ? `<line x1="${x + 6.5}" x2="${x + 6.5}" y1="${y - 13}" y2="${y + 1}" stroke="${color}" stroke-width="2"/>`
      : dash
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
  spec = { ...spec, notes: notesFor(Object.keys(CHARTS).find((k) => CHARTS[k] === spec)) };
  const labelW = 300, countW = 140, valueW = 150;
  const barW = SVG_W - 2 * PAD - labelW - countW - valueW;
  const plain = spec.rows.filter((r) => !r.header);
  const m = spec.measure || sumUnits;
  const one = (r) => (spec.unit === "homes" && r.single ? r.single : 0);
  const max = Math.max(1, ...plain.map((r) => m(r.items) + one(r)));
  return frame(spec, (parts, y) => {
    const present = stageSegs().filter((s) => spec.rows.some((r) => r.items.some(s.test)));
    y = legendRow(parts, y, present.map((s) => ({ label: s.label, color: s.color }))
      .concat(plain.some(one) ? [{ label: "Houses and ADUs", color: OTHER }] : [])) + 8;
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
      stageSegs().forEach((s) => {
        const n = m(r.items.filter(s.test));
        if (!n) return;
        const w = Math.max(2, (barW * n) / max);
        parts.push(`<rect x="${x.toFixed(1)}" y="${rowY + 2}" width="${w.toFixed(1)}" height="22" fill="${s.color}"/>`);
        x += w + 2;
      });
      if (one(r)) {
        const w = Math.max(2, (barW * one(r)) / max);
        parts.push(`<rect x="${x.toFixed(1)}" y="${rowY + 2}" width="${w.toFixed(1)}" height="22" fill="${OTHER}"/>`);
        x += w + 2;
      }
      const projectsMode = spec.unit === "projects";
      const missing = projectsMode ? 0 : r.items.filter((p) => !(p.units > 0)).length;
      const shown = m(r.items) + one(r);
      parts.push(t(x + 8, rowY + 19, fmt(shown), { size: 17, weight: 700 }));
      if (missing) {
        parts.push(t(x + 14 + textWidth(fmt(shown), 17, 700), rowY + 19, `+${missing} not reported`, { size: 14, fill: MUTED }));
      }
      const side = projectsMode ? plural(sumUnits(r.items), "home", "homes") : plural(r.items.length, "project", "projects");
      if (spec.counts !== false) parts.push(t(SVG_W - PAD, rowY + 19, side, { size: 15, fill: MUTED, anchor: "end" }));
      y += 34;
      const note = spec.notes && spec.notes.find((n) => n.at === r.label);
      if (note) { parts.push(t(PAD + labelW, y + 10, note.text, { size: 15, fill: INK2 })); y += 24; }
    });
    return y;
  });
}

// Notes over columns (issue 236): the words in a band above the plot, a thin
// rule down to the column's number. Right-hand columns read right to left.
function columnNotes(parts, notes, cols, xOf, topOf, bandY) {
  (notes || []).forEach((n) => {
    const i = cols.findIndex((c) => c.at === n.at);
    if (i < 0) return;
    const cx = xOf(i), right = cx > SVG_W * 0.62;
    parts.push(t(cx + (right ? 4 : -4), bandY, n.text, { size: 15, fill: INK2, anchor: right ? "end" : "start" }));
    parts.push(`<line x1="${cx.toFixed(1)}" x2="${cx.toFixed(1)}" y1="${bandY + 6}" y2="${(topOf(i) - 4).toFixed(1)}" stroke="${INK2}" stroke-width="1"/>`);
  });
}

function quarterSvg(spec) {
  const chartH = 300, n = spec.cols.length;
  const gap = 6, colW = (SVG_W - 2 * PAD - gap * (n - 1)) / n;
  const max = Math.max(1, ...spec.cols.map((c) => c.projects));
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, [{ label: "Middle housing", color: CHART, square: true }, { label: "Other housing", color: OTHER, square: true }]) + 22;
    const notes = notesFor("quarter");
    if (notes.length) y += 40;
    const base = y + chartH;
    columnNotes(parts, notes, spec.cols.map((c) => ({ at: c.key })), (i) => PAD + i * (colW + gap) + colW / 2,
      (i) => base - (chartH * spec.cols[i].projects) / max - 26, y - 18);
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

const SVG_FOR = { mix: mixSvg, target: targetSvg, forecast: forecastSvg, stacked: stackedSvg, quarter: quarterSvg, size: sizeSvg, line: lineSvg,
  flow: flowSvg, scatter: scatterSvg, waffle: waffleSvg, peerdots: peerDotsSvg, peertrend: peerTrendSvg, peermix: peerMixSvg, rent: rentSvg,
  lines: linesSvg, duo: duoSvg };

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

// ---- chart notes (issue 236) ------------------------------------------------
//
// Short notes on charts ("City Line opens", "HB 1110 takes effect"), written
// by Anthony in the Stats page's editor (chart-notes-editor.js) and kept in
// data/chart-notes.json: { notes: [{ id, chart, at, text }] }. `at` is a bar's
// label on bar charts, "2025-Q3" or "2025" on column charts, a date on the line
// chart. Drawn on the page and in the PNG and SVG downloads; never automatic.
let NOTES = [];
const NOTE_KINDS = ["stacked", "quarter", "target", "line"];
const notesFor = (id) => (id ? NOTES.filter((n) => n.chart === id) : []);
async function loadNotes() {
  try {
    const res = await fetch("data/chart-notes.json", { cache: "no-store" });
    if (res.ok) NOTES = ((await res.json()).notes || []).filter((n) => n && n.chart && n.at && n.text);
  } catch (error) { /* no notes */ }
}
function paintNotes(id) {
  const fig = document.getElementById(`chart-${id}`);
  const kind = CHARTS[id] && CHARTS[id].kind;
  if (!fig || !NOTE_KINDS.includes(kind) || kind === "line") return;   // the line chart draws its own
  fig.querySelectorAll(".cnote, .cnote__rule").forEach((n) => n.remove());
  const list = notesFor(id);
  const columns = kind === "quarter" || kind === "target";
  fig.classList.toggle("has-colnotes", columns && list.some((n) => [...fig.querySelectorAll(".cols__col")].some((c) => c.dataset.at === n.at)));
  list.forEach((n) => {
    if (!columns) {
      const row = [...fig.querySelectorAll(".bars__row")].find((r) => r.dataset.key === n.at);
      if (row) row.insertAdjacentHTML("beforeend", `<p class="cnote cnote--row">${esc(n.text)}</p>`);
      return;
    }
    const col = [...fig.querySelectorAll(".cols__col")].find((c) => c.dataset.at === n.at);
    if (!col) return;
    const label = document.createElement("span");
    label.className = "cnote cnote--col";
    label.textContent = n.text;
    const rule = document.createElement("span");
    rule.className = "cnote__rule";
    col.append(label, rule);
    const box = fig.querySelector(".cols").getBoundingClientRect(), c = col.getBoundingClientRect();
    if (c.left + c.width / 2 - box.left > box.width * 0.62) label.classList.add("cnote--right");
    const num = col.querySelector(".cols__n") || col.querySelector(".cols__bar");
    const gap = num.getBoundingClientRect().top - c.top;
    if (gap > 0) rule.style.height = `${gap + 4}px`;
  });
}

// "Remix this chart" (issue 217): the chart builder's settings for the Stats
// charts it can make, following the Homes | Projects switch and the
// neighborhood/district switch. Charts it can't make (largest projects, the
// scatter, Census tracts, pace, peers) get no remix.
const REMIX = {
  flow: "by=stage&split=none", type: "by=type", middle: "by=type&split=none", size: "by=size",
  zone: "by=zone", desig: "by=area", incentives: "by=incentive", quarter: "by=quarter", reform: "by=reform",
};
function remixUrl(id) {
  const base = id === "hood" ? (VIEW.place === "district" ? "by=district" : VIEW.hoodAll ? "n=all" : "") : REMIX[id];
  if (base === undefined) return "";
  const q = [base, COUNT === "projects" ? "m=projects" : "", HIDE_STALLED ? "stalled=hide" : ""].filter(Boolean).join("&");
  return `/charts/${q ? `?${q}` : ""}`;
}

// ---- Anthony's own words for a chart -------------------------------------------
//
// A chart's headline, subhead and note are written from the numbers each
// morning. Anthony can rewrite any of them in place (text-editor.js, signed in
// only); his words are kept in data/page-text.json, { stats: { <chart>: {
// title, dek, note } } }, and win over the automatic ones on the page and in the
// downloads. An empty string hides that line. "Back to automatic" removes it.
let TEXT = {};
async function loadText() {
  try {
    const res = await fetch("data/page-text.json", { cache: "no-store" });
    if (res.ok) TEXT = ((await res.json()) || {}).stats || {};
  } catch (error) { /* none */ }
}
const AUTO = {};   // each chart's automatic words, as last drawn
function applyText(id) {
  const fig = document.getElementById(`chart-${id}`);
  if (!fig || !CHARTS[id]) return;
  if (window.TextEditor) window.TextEditor.unmark(fig);
  const title = fig.querySelector(":scope > .chart__title");
  let dek = fig.querySelector(":scope > .chart__dek");
  let note = fig.querySelector(":scope [data-text='note']");
  if (!AUTO[id] || AUTO[id].el !== title) {   // a fresh drawing: remember what the numbers say
    AUTO[id] = { el: title, title: title ? title.textContent : "", dek: dek ? dek.textContent : "", note: note ? note.textContent : "",
      spec: { title: CHARTS[id].title, dek: CHARTS[id].dek, note: CHARTS[id].note } };
  }
  const auto = AUTO[id], mine = TEXT[id] || {};
  const pick = (k) => (typeof mine[k] === "string" ? mine[k] : auto[k]);
  CHARTS[id].title = typeof mine.title === "string" && mine.title ? mine.title : auto.spec.title;
  CHARTS[id].dek = typeof mine.dek === "string" ? mine.dek : auto.spec.dek;
  CHARTS[id].note = typeof mine.note === "string" ? mine.note : auto.spec.note;
  if (title) title.textContent = pick("title") || auto.title;
  if (pick("dek") && !dek && title) {
    title.insertAdjacentHTML("afterend", `<p class="chart__dek"></p>`);
    dek = title.nextElementSibling;
  }
  if (dek) { dek.textContent = pick("dek"); dek.hidden = !pick("dek"); }
  if (pick("note") && !note) {
    const p = document.createElement("p");
    p.className = "source";
    p.innerHTML = noteSpan("");
    fig.querySelector(":scope > .chart__tools") ? fig.querySelector(":scope > .chart__tools").before(p) : fig.append(p);
    note = p.querySelector("[data-text='note']");
  }
  if (note) {
    note.textContent = pick("note");
    note.parentElement.hidden = !pick("note");
    const p = note.closest(".source");
    p.hidden = !pick("note") && !p.textContent.replace(/Note:/, "").trim();
  }
  if (window.TextEditor) window.TextEditor.decorate(fig);
}

function chartTools(id) {
  const fig = document.getElementById(`chart-${id}`);
  if (!fig || !CHARTS[id]) return;
  if (HIDE_STALLED && id !== "flow" && CHARTS[id].note && !CHARTS[id].stalledNote) {
    CHARTS[id].note += ` Leaves out ${Stages.phrase("Stalled")} projects.`;
    CHARTS[id].stalledNote = true;
  }
  paintNotes(id);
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
    ].concat(remixUrl(id) ? [{ divider: true },
      { id: "remix", label: "Remix this chart", note: "Change it in the chart builder", onSelect: () => { location.href = remixUrl(id); } }] : []),
    { label: "Download this chart" });
  });
  fig.appendChild(p);
  applyText(id);
  if (window.ChartNotesEditor && NOTE_KINDS.includes(CHARTS[id].kind)) window.ChartNotesEditor.tools(id, p);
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
      { label: "homes", value: (r) => sumUnits(r.items) + (r.single || 0) },
      { label: "projects", value: (r) => r.items.length },
      { label: "projects_without_unit_count", value: (r) => r.items.filter((p) => !(p.units > 0)).length },
      ...stageCols,
      ...(rows.some((r) => r.single) ? [{ label: "houses_and_adus", value: (r) => r.single || 0 }] : []),
    ],
  };
}

// --------------------------------------------------------------------------
// When the homes will open (issue 293), from data/forecast.json (forecast.py,
// rebuilt every morning): homes likely to open each quarter, with the range
// that holds 8 times in 10, and how long each step takes in Spokane.

const QUARTER_NAMES = { Q1: "January to March", Q2: "April to June", Q3: "July to September", Q4: "October to December" };
const tens = (n) => Math.round(n / 10) * 10;

async function forecastSection() {
  const sec = document.getElementById("forecast");
  if (!sec) return;
  let f, totals;
  try {
    [f, totals] = await Promise.all(["data/forecast.json", "data/housing-totals.json"].map((u) =>
      fetch(u, { cache: "no-store" }).then((r) => (r.ok ? r.json() : null))));
  } catch (error) { /* no file, no section */ }
  if (!f || !f.quarters || !f.quarters.length || !f.fit) return;
  const qs = f.quarters, ny = f.nextYear, firstYear = qs[0].quarter.slice(0, 4);
  // For scale: homes in buildings of 2 or more cleared for move-in so far this year (the monthly report).
  let scale = "";
  const months = Object.keys((totals && totals.reports) || {}).sort();
  const last = months.length ? totals.reports[months[months.length - 1]] : null;
  const occ = last && last.occupied;
  if (occ && occ.Totals) {
    const m = months[months.length - 1];
    const multi = occ.Totals - (occ["Single-Family Residences"] || 0);
    scale = ` For scale, the city cleared ${fmt(multi)} homes in buildings of two or more for move-in from January through ${MONTH_NAMES[+m.slice(5, 7) - 1]} ${m.slice(0, 4)}.`;
  }
  document.getElementById("forecast-intro").innerHTML =
    `About <b>${fmt(tens(ny.p50))}</b> homes now in permit review or under construction are likely to open in ${firstYear}, ` +
    `and probably between ${fmt(tens(ny.p10))} and ${fmt(tens(ny.p90))}.${scale}`;

  const max = Math.max(1, ...qs.map((q) => q.p90));
  const title = "Homes likely to open each quarter, for projects with a building permit filed";
  const cols = qs.map((q, i) => {
    const [y, n] = q.quarter.split("-");
    return `<div class="cols__col" data-at="${q.quarter}"${tipAttr(`${QUARTER_NAMES[n]} ${y}`, [["var(--chart)", `${plural(q.p50, "home", "homes")} most likely`], ["", `8 in 10 chance of ${fmt(q.p10)} to ${fmt(q.p90)}`]])}>
        <span class="cols__rng" style="bottom:${(100 * q.p10) / max}%;height:${(100 * (q.p90 - q.p10)) / max}%"></span>
        <span class="cols__bar" style="height:${(100 * q.p50) / max}%"><span class="cols__mid" style="height:100%"></span><span class="cols__in">${fmt(q.p50)}</span></span>
        <span class="cols__q">${n}${n === "Q1" || i === 0 ? `<br>${y}` : ""}</span>
      </div>`;
  }).join("");
  const note = `Each project is played forward ${fmt(f.sims)} times using how long Spokane permits have taken, given how long it has already waited. A few big buildings can land in one quarter or the next, so the ranges are wide.`;
  CHARTS.forecast = { kind: "forecast", slug: "homes-likely-to-open", title, note, qs,
    source: `Source: City of Spokane permit records, the Spokane Regional Transportation Council and the Census Bureau's Survey of Construction, forecast by Spokane in Progress. Data as of ${apDate(builtAt)}.`,
    csv: { rows: qs, columns: [{ label: "quarter", value: (q) => q.quarter }, { label: "homes_most_likely", value: (q) => q.p50 },
      { label: "homes_low_8_in_10", value: (q) => q.p10 }, { label: "homes_high_8_in_10", value: (q) => q.p90 }] } };
  document.getElementById("chart-forecast").innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <ul class="legend legend--small">
      <li><i style="background:var(--chart)"></i>Most likely</li>
      <li><i class="legend__rng"></i>8 in 10 chance the number lands in this range</li>
    </ul>
    <div class="cols cols--forecast" aria-hidden="true">${cols}</div>
    ${srTable(title, ["Quarter", "Most likely", "Low end", "High end"], qs.map((q) => {
      const [y, n] = q.quarter.split("-"); return [`${n} ${y}`, fmt(q.p50), fmt(q.p10), fmt(q.p90)]; }))}
    ${pageNote(note)}`;
  chartTools("forecast");

  const a = f.fit["2-4"], b = f.fit["5+"];
  const mo = (x) => `${Math.round(x)} months`;
  const rows = [
    ["Permit review, filed to issued (median)", mo(a.review.medianMonths), mo(b.review.medianMonths)],
    ["Applications that get a permit", `${Math.round(100 * a.review.p)}%`, `${Math.round(100 * b.review.p)}%`],
    ["Construction, issued to final inspection (median)", `${mo(a.build.medianMonths)} (${Math.round(a.build.medianLow)} to ${Math.round(a.build.medianHigh)})`,
      `${mo(b.build.medianMonths)} (${Math.round(b.build.medianLow)} to ${Math.round(b.build.medianHigh)})`],
    ["The same, nationally (Census, 2025)", mo(a.censusMonths), mo(b.censusMonths)],
    ["Spokane projects timed, permits issued since 2024", ...[a, b].map((x) => `${fmt(x.buildProjects)} (${fmt(x.finished)} finished${x.dated ? `, ${fmt(x.dated)} with exact dates` : ""})`)],
  ];
  document.getElementById("forecast-steps").innerHTML = `<h4 class="chart__title">How long each step takes in Spokane</h4>
    <div class="peers__table" role="region" aria-label="How long each step takes in Spokane" tabindex="0"><table class="table no-num">
      <thead><tr><th scope="col"><span class="visually-hidden">Step</span></th><th scope="col">Duplexes to fourplexes</th><th scope="col">5 or more homes</th></tr></thead>
      <tbody>${rows.map((r) => `<tr><th scope="row">${esc(r[0])}</th><td>${esc(r[1])}</td><td>${esc(r[2])}</td></tr>`).join("")}</tbody></table></div>`;

  const explore = f.pipeline && f.pipeline["Pre-Application"];
  const tr = (f.trackRecord || []).filter((t) => t.quarter);
  const record = tr.length
    ? ` How past forecasts did: ${tr.map((t) => `for ${t.quarter.replace("-", " ").replace(/(\d{4}) (Q\d)/, "$2 $1")}, the forecast made ${esc(t.made)} said ${fmt(t.p50)} homes (${fmt(t.p10)} to ${fmt(t.p90)}); <b>${fmt(t.actual)}</b> opened`).join("; ")}.`
    : " Every forecast is saved, and once a forecast’s first quarter has passed, this section shows how it did.";
  document.getElementById("forecast-caveats").innerHTML =
    (explore ? `Not counted: ${fmt(explore.homes)} homes still under exploration, stalled projects, houses and ADUs. ` : "") +
    `Spokane has few finished buildings of 5 or more homes since 2024, so their construction time starts from the national figure and leans on Spokane’s own permits as more of them finish.` +
    record + ` <a href="/about#h-forecast">How the forecast works</a>`;
  sec.hidden = false;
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

  TARGET_STAT = { pct, to: target.to };
  drawStats();
  const title = `Permits in ${year} are running at ${pct}% of the pace the ${target.to} target needs`;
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
      ${cols.map((c) => `<div class="cols__col${c.current ? " cols__col--current" : ""}" data-at="${c.year}"${tipAttr(String(c.year), [[c.current ? "var(--chart)" : "var(--other)", `${plural(c.homes, "home", "homes")} permitted`], ["", span], ["", `Target pace: ${fmt(pace)} a year`]])}>
          <span class="cols__n">${fmt(c.homes)}</span>
          <span class="cols__bar" style="height:${(100 * c.homes) / max}%"></span>
          <span class="cols__q">${c.year}</span>
        </div>`).join("")}
    </div>
    ${srTable(title, ["Year", `Homes permitted, ${span}`], [...cols.map((c) => [c.year, fmt(c.homes)]), ["Target pace", fmt(pace)]])}
    <p class="source">${noteSpan(note)} ${esc(source)} <a href="${esc(target.url)}">About the target</a></p>`;
  sec.hidden = false;
  chartTools("target");
  drawMix(report, year, span);
}

// What became of proposals (issue 194, phase 4): housing pre-development
// conferences by the year they were held, and where those projects stand
// today, from data/stage-odds.json (stage_odds.py, rebuilt every morning).
// A year joins once its meetings are all 18 months old; years with fewer
// than 30 meetings are left out, like every number from that file. Shares
// are printed on the stage colors only: on the gray and the fading gold no
// text color passes in both themes, and the right column gives the rest.
const COHORT = [
  { key: "built", label_: true, label: "Under construction or built", css: "var(--stage-3)", ink: "var(--paper)", svg: () => (STAGES[3] || {}).color },
  { key: "approved", label_: true, label: "Approved", css: "var(--stage-2)", ink: "var(--paper)", svg: () => (STAGES[2] || {}).color },
  { key: "applied", label_: true, label: "Applied", css: "var(--stage-1)", ink: "var(--paper)", svg: () => (STAGES[1] || {}).color },
  { key: "permitDead", label: "Permit expired or withdrawn", css: "var(--stage-5)", ink: "var(--paper)", svg: () => (STAGES[5] || {}).color },
  { key: "noPermit", label: "Never reached a permit", css: "var(--stalled-explore)", ink: "var(--ink)", svg: () => FADING },
];
let ODDS = null;
async function cohortChart() {
  const fig = document.getElementById("chart-cohort");
  if (!fig) return;
  try {
    ODDS = ODDS || await fetch("data/stage-odds.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null));
  } catch (_e) { ODDS = null; }
  const asOf = ODDS && ODDS.asOf ? new Date(`${ODDS.asOf}T12:00:00`) : null;
  const min = (ODDS && ODDS.minGroup) || 30;
  const ripe = (y) => asOf && new Date(y + 2, 5, 30) <= asOf;     // Dec. 31 + 18 months
  const rows = ((ODDS && ODDS.preApplication && ODDS.preApplication.cohorts) || [])
    .filter((c) => c.n >= min && ripe(c.year))
    .map((c) => ({ year: String(c.year), n: c.n, parts: [c.built + c.issued, c.approved, c.applied, c.permitDead, c.noPermit], total: c.n,
      reached: c.n - c.noPermit }));
  if (!rows.length) { fig.hidden = true; return; }
  const all = rows.reduce((a, r) => a + r.n, 0), reached = rows.reduce((a, r) => a + r.reached, 0);
  const share = reached / all;
  const title = share < 0.5 ? "Most housing proposals never reach a building permit" : "Most housing proposals go on to a building permit";
  const dek = `Housing pre-development conferences with the city, by year held, and where those projects stand today. ` +
    `Of the ${fmt(all)} held from ${rows[0].year} to ${rows[rows.length - 1].year}, ${Math.round(100 * share)}% have reached a building permit.`;
  const note = "A meeting is linked to a later building permit on the same parcel, at the same address or under the same project name. " +
    "A year appears once its meetings are all 18 months old. Counts are a floor: some links are missed.";
  CHARTS.cohort = { kind: "mix", slug: "what-became-of-proposals", title, dek, note, rows, cats: COHORT, valueW: 150,
    value: (r) => `${Math.round((100 * r.reached) / r.n)}%`,
    source: "Source: City of Spokane permit records (Accela), linked by Spokane in Progress.",
    csv: { rows, columns: [{ label: "year_held", value: (r) => r.year }, { label: "meetings", value: (r) => r.n },
      ...COHORT.map((c, i) => ({ label: c.key.replace(/[A-Z]/g, (x) => `_${x.toLowerCase()}`), value: (r) => r.parts[i] })),
      { label: "reached_permit", value: (r) => r.reached }] } };
  fig.innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <p class="chart__dek">${esc(dek)}</p>
    <ul class="legend legend--small">${COHORT.map((c) => `<li><i style="background:${c.css}"></i>${esc(c.label)}</li>`).join("")}</ul>
    <div class="mix mix--cohort" aria-hidden="true">
      ${rows.map((r) => `<div class="mix__row">
          <span class="mix__year">${esc(r.year)}</span>
          <span class="mix__bar">${r.parts.map((n, i) => (n ? `<span class="mix__seg" style="flex-grow:${n};background:${COHORT[i].css};color:${COHORT[i].ink}" ${tipAttr(String(r.year), r.parts.map((m, j) => (m ? [COHORT[j].css, `${COHORT[j].label}: ${fmt(m)} of ${fmt(r.n)} (${pctOf(m, r.n)})`] : null)))}>${(100 * n) / r.n >= 9 && COHORT[i].label_ ? `${Math.round((100 * n) / r.n)}%` : ""}</span>` : "")).join("")}</span>
          <span class="mix__n">${Math.round((100 * r.reached) / r.n)}%<small>reached a permit</small></span>
        </div>`).join("")}
    </div>
    ${srTable(title, ["Year held", "Meetings", ...COHORT.map((c) => c.label), "Reached a permit"],
      rows.map((r) => [r.year, fmt(r.n), ...r.parts.map(fmt), `${Math.round((100 * r.reached) / r.n)}%`]))}
    <p class="source">${noteSpan(note)}</p>`;
  fig.hidden = false;
  chartTools("cohort");
}

// What kind of homes (issue 123): each year's homes permitted, split by the
// city's own categories, from the same monthly report as the target. Every
// home counts here, houses included; the report doesn't break out ADUs.
const MIX = [
  { key: "Multi-Family Residences", label: "Apartments and other multifamily", css: "var(--chart)", ink: "var(--paper)", svg: () => CHART },
  { key: "Duplex Units", label: "Duplexes", css: "color-mix(in srgb, var(--chart) 50%, var(--paper))", ink: "var(--ink)", svg: () => mixColor(CHART, PAPER, 0.5) },
  { key: "Single-Family Residences", label: "Single-family houses", css: "var(--ink-2)", ink: "var(--paper)", svg: () => INK2 },
  { key: "Changes of Use", label: "Conversions of existing buildings", css: "var(--other)", ink: "var(--ink)", svg: () => OTHER },
];
function mixColor(a, b, w) {
  const hex = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  if (!/^#[0-9a-f]{6}$/i.test(a) || !/^#[0-9a-f]{6}$/i.test(b)) return a;
  const [x, y] = [hex(a), hex(b)];
  return `#${x.map((v, i) => Math.round(v * w + y[i] * (1 - w)).toString(16).padStart(2, "0")).join("")}`;
}

function drawMix(report, year, span) {
  const box = document.getElementById("mix");
  if (!box) return;
  const years = Object.keys(report.permitted).filter((y) => +y >= 2022).sort();
  const rows = years.map((y) => {
    const r = report.permitted[y];
    const parts = MIX.map((c) => r[c.key] || 0);
    const total = parts.reduce((a, b) => a + b, 0);
    return { year: y, parts, total, current: y === year };
  }).filter((r) => r.total > 0);
  if (!rows.length) return;
  const now = rows[rows.length - 1];
  const share = (i) => Math.round((100 * now.parts[i]) / now.total);
  const partial = span !== "the full year";
  const title = `Apartments were ${share(0)}% of the homes Spokane permitted ${partial ? "so far " : ""}in ${now.year}; single-family houses, ${share(2)}%`;
  const note = `Homes the city permitted each year, by the city’s own categories; ${now.year} is ${span}. ` +
    "Single-family includes houses rebuilt after fires. The city’s report doesn’t break out ADUs. Every home counts here, not just projects.";
  CHARTS.mix = { kind: "mix", slug: "homes-by-kind", title, note, rows,
    source: `Source: City of Spokane Development Services Center, monthly permit reports.`,
    csv: { rows, columns: [{ label: "year", value: (r) => r.year },
      ...MIX.map((c, i) => ({ label: c.key.toLowerCase().replace(/[^a-z]+/g, "_").replace(/_$/, ""), value: (r) => r.parts[i] })),
      { label: "total", value: (r) => r.total }] } };
  const fig = document.getElementById("chart-mix");
  fig.innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <ul class="legend legend--small">${MIX.map((c) => `<li><i style="background:${c.css}"></i>${esc(c.label)}</li>`).join("")}</ul>
    <div class="mix" aria-hidden="true">
      ${rows.map((r) => `<div class="mix__row${r.current ? " mix__row--current" : ""}">
          <span class="mix__year">${esc(r.year)}${r.current && partial ? "<small>so far</small>" : ""}</span>
          <span class="mix__bar">${r.parts.map((n, i) => (n ? `<span class="mix__seg" style="flex-grow:${n};background:${MIX[i].css};color:${MIX[i].ink}" ${tipAttr(`${r.year}${r.current && partial ? " (so far)" : ""}`, [...r.parts.map((m, j) => (m ? [MIX[j].css, `${MIX[j].label}: ${fmt(m)} (${pctOf(m, r.total)})`] : null)), ["", `${plural(r.total, "home", "homes")} in all`]])}>${(100 * n) / r.total >= 9 ? `${Math.round((100 * n) / r.total)}%` : ""}</span>` : "")).join("")}</span>
          <span class="mix__n">${fmt(r.total)}</span>
        </div>`).join("")}
    </div>
    ${srTable(title, ["Year", ...MIX.map((c) => c.label), "Total"], rows.map((r) => [r.year, ...r.parts.map(fmt), fmt(r.total)]))}
    <p class="source">${noteSpan(note)}</p>`;
  box.hidden = false;
  chartTools("mix");
}

// Enabled by zoning reform (issue 295): homes with a building permit in
// projects first filed since the 2022 pilot, split by whether the zoning code
// of July 2022 would have allowed them (reform.py writes reformEnabled).
// Only Approved, Under Construction and Complete count, so the Stalled switch
// doesn't change it.
const PERMITTED = ["Approved", "Under Construction", "Complete"];
const REFORM = [
  { key: "enabled", label: "Enabled by zoning reform", label_: true, css: "var(--chart)", ink: "var(--paper)", svg: () => CHART },
  { key: "allowed", label: "Allowed under the old rules too", css: "color-mix(in srgb, var(--chart) 22%, var(--paper))", ink: "var(--ink)", svg: () => mixColor(CHART, PAPER, 0.22) },
];
const REFORM_RULES = [
  { key: "type", label: "Building type", long: "A building type the old zone banned", detail: "Duplexes and larger in RSF; 3+ homes in a building in RTF; more than 2 attached houses in RSF, or 8 in RTF" },
  { key: "height", label: "Height", long: "Taller than the old 35-foot limit", detail: "Buildings of 4 or more stories in RSF, RTF or RMF" },
  { key: "density", label: "Density", long: "More homes per acre than the old cap", detail: "10 an acre in RSF, 20 in RTF, 30 in RMF" },
];
// The numbers, for Stats and its tests: homes with a building permit since the pilot, and those enabled.
function reformCounts(list) {
  const tested = list.filter((p) => PERMITTED.includes(p.status) && typeof p.reformEnabled === "boolean");
  const enabled = tested.filter((p) => p.reformEnabled);
  const year = (p) => firstFiled(p).slice(0, 4);
  const years = [...new Set(tested.map(year))].filter(Boolean).sort();
  const firstRule = (p) => (p.reformRules || [])[0] || "";
  return {
    homes: sumUnits(tested), enabled: sumUnits(enabled),
    complete: sumUnits(enabled.filter((p) => p.status === "Complete")),
    years: years.map((y) => {
      const e = sumUnits(enabled.filter((p) => year(p) === y)), t = sumUnits(tested.filter((p) => year(p) === y));
      return { year: y, parts: [e, t - e], total: t };
    }).filter((r) => r.total > 0),
    rules: REFORM_RULES.map((r) => ({ ...r, homes: sumUnits(enabled.filter((p) => firstRule(p) === r.key)) })),
    byHand: sumUnits(enabled.filter((p) => !firstRule(p))),
  };
}
function reformSection() {
  const box = document.getElementById("reform");
  if (!box) return;
  const c = reformCounts(ALL);
  if (!c.enabled || !c.years.length) { box.hidden = true; return; }
  const share = Math.round((100 * c.enabled) / c.homes);
  const now = new Date(builtAt).getFullYear().toString();
  const rows = c.years.map((r) => ({ ...r, current: r.year === now,
    sub: r.year === "2022" ? "Aug.–Dec." : r.year === now ? "so far" : "" }));
  const title = `${fmt(c.enabled)} of the ${fmt(c.homes)} homes permitted since the 2022 pilot, ${share}%, could not have been built under Spokane’s old zoning code`;
  const note = `Homes in projects with a building permit, by the year the project first reached the city. ${fmt(c.complete)} of the ${fmt(c.enabled)} are finished. ` +
    "Each project is tested against the zoning code as it stood in July 2022, before the Building Opportunity and Choices for All pilot (ordinance C36232) and Building Opportunity for Housing (ordinance C36459). " +
    "Today’s zone stands in for the old one (R1 was RSF, R2 was RTF). Parking is not counted.";
  CHARTS.reform = { kind: "mix", slug: "enabled-by-zoning-reform", title, note, rows, cats: REFORM, stalledNote: true,
    source: "Source: City of Spokane permit records and zoning; Spokane Municipal Code 17C.110 (2022), tested by Spokane in Progress.",
    csv: { rows, columns: [{ label: "year_filed", value: (r) => r.year },
      { label: "homes_enabled_by_reform", value: (r) => r.parts[0] }, { label: "homes_allowed_before", value: (r) => r.parts[1] },
      { label: "homes_permitted", value: (r) => r.total }] } };
  const fig = document.getElementById("chart-reform");
  fig.innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <ul class="legend legend--small">${REFORM.map((k) => `<li><i style="background:${k.css}"></i>${esc(k.label)}</li>`).join("")}</ul>
    <div class="mix" aria-hidden="true">
      ${rows.map((r) => `<div class="mix__row${r.current ? " mix__row--current" : ""}">
          <span class="mix__year">${esc(r.year)}${r.sub ? `<small>${esc(r.sub)}</small>` : ""}</span>
          <span class="mix__bar">${r.parts.map((n, i) => (n ? `<span class="mix__seg" style="flex-grow:${n};background:${REFORM[i].css};color:${REFORM[i].ink}" ${tipAttr(`${r.year}${r.sub ? ` (${r.sub})` : ""}`, [...r.parts.map((m, j) => (m ? [REFORM[j].css, `${REFORM[j].label}: ${fmt(m)} (${pctOf(m, r.total)})`] : null)), ["", `${plural(r.total, "home", "homes")} in all`]])}>${i === 0 && (100 * n) / r.total >= 9 ? `${Math.round((100 * n) / r.total)}%` : ""}</span>` : "")).join("")}</span>
          <span class="mix__n">${fmt(r.total)}</span>
        </div>`).join("")}
    </div>
    ${srTable(title, ["Year filed", REFORM[0].label, REFORM[1].label, "Homes permitted"], rows.map((r) => [r.year, ...r.parts.map(fmt), fmt(r.total)]))}
    <p class="source">${noteSpan(note)}</p>`;
  chartTools("reform");

  const rules = c.rules.filter((r) => r.homes);
  const top = rules.reduce((a, b) => (b.homes > a.homes ? b : a), rules[0]);
  const rtitle = top && top.key === "type" ? "Most of them are building types the old zones banned"
    : `Most of them are ${top ? top.long.toLowerCase() : ""}`;
  const max = Math.max(1, ...rules.map((r) => r.homes));
  const rnote = `Homes enabled by zoning reform, by the first old rule each project would have broken.${c.byHand ? ` ${fmt(c.byHand)} more were marked by hand.` : ""} ` +
    "Spokane Municipal Code 17C.110.115, 17C.110.310 and Table 17C.110-3, as of July 2022.";
  const rrows = rules.map((r) => ({ year: r.label, parts: [r.homes, max - r.homes], total: max, homes: r.homes }));
  CHARTS.reformrules = { kind: "mix", slug: "zoning-reform-old-rules", title: rtitle, note: rnote, rows: rrows, stalledNote: true, labelW: 170,
    cats: [{ label: "Homes enabled", css: "var(--chart)", ink: "var(--paper)", svg: () => CHART }, { label: "", css: "transparent", ink: "var(--ink)", svg: () => "none" }],
    value: (r) => fmt(r.homes), noLegend: true,
    source: CHARTS.reform.source,
    csv: { rows: rules, columns: [{ label: "old_rule", value: (r) => r.long }, { label: "homes_enabled", value: (r) => r.homes }] } };
  document.getElementById("chart-reformrules").innerHTML = `<figcaption class="chart__title">${esc(rtitle)}</figcaption>
    <div class="mix mix--rules" aria-hidden="true">
      ${rules.map((r) => `<div class="mix__row">
          <span class="mix__year">${esc(r.long)}<small>${esc(r.detail)}</small></span>
          <span class="mix__bar"><span class="mix__seg" style="flex-grow:${r.homes};background:var(--chart)"${tipAttr(r.long, [["var(--chart)", plural(r.homes, "home", "homes")], ["", r.detail]])}></span><span class="mix__seg" style="flex-grow:${max - r.homes}"></span></span>
          <span class="mix__n">${fmt(r.homes)}</span>
        </div>`).join("")}
    </div>
    ${srTable(rtitle, ["Old rule", "Homes enabled"], rules.map((r) => [r.long, fmt(r.homes)]))}
    <p class="source">${noteSpan(rnote)}</p>`;
  chartTools("reformrules");
  box.hidden = false;
}

function mixSvg(spec) {
  const cats = spec.cats || MIX;
  const labelW = spec.labelW || 110, valueW = spec.valueW || 110, barW = SVG_W - 2 * PAD - labelW - valueW, rowH = 34;
  return frame(spec, (parts, y) => {
    if (!spec.noLegend) y = legendRow(parts, y, cats.map((c) => ({ label: c.label, color: c.svg(), square: true }))) + 14;
    spec.rows.forEach((r) => {
      parts.push(t(PAD, y + 20, r.year, { size: 18, weight: r.current ? 700 : 400 }));
      let x = PAD + labelW;
      r.parts.forEach((n, i) => {
        if (!n) return;
        const w = (barW * n) / r.total;
        const fill = cats[i].svg();
        if (fill === "none") { x += w; return; }
        parts.push(`<rect x="${x.toFixed(1)}" y="${y + 2}" width="${Math.max(1, w - 2).toFixed(1)}" height="26" fill="${fill}"/>`);
        const onDark = spec.cats ? cats[i].ink === "var(--paper)" : i === 0 || i === 2;
        if (n / r.total >= 0.09 && (!spec.cats || cats[i].label_)) parts.push(t(x + 8, y + 21, `${Math.round((100 * n) / r.total)}%`, { size: 15, weight: 700, fill: onDark ? PAPER : INK }));
        x += w;
      });
      parts.push(t(SVG_W - PAD, y + 21, spec.value ? spec.value(r) : fmt(r.total), { size: 17, weight: 700, anchor: "end" }));
      y += rowH + 8;
    });
    return y;
  });
}

function forecastSvg(spec) {
  const chartH = 300, n = spec.qs.length, gap = 24;
  const colW = (SVG_W - 2 * PAD - gap * (n - 1)) / n;
  const max = Math.max(1, ...spec.qs.map((q) => q.p90));
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, [{ label: "Most likely", color: CHART, square: true }, { label: "8 in 10 chance the number lands in this range", color: INK, rng: true }]) + 22;
    const base = y + chartH;
    spec.qs.forEach((q, i) => {
      const x = PAD + i * (colW + gap), bw = Math.min(colW * 0.66, 90), bx = x + (colW - bw) / 2;
      const h = (chartH * q.p50) / max, lx = bx + bw + 8;
      const top = base - (chartH * q.p90) / max, bot = base - (chartH * q.p10) / max;
      parts.push(`<rect x="${bx.toFixed(1)}" y="${(base - h).toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" fill="${CHART}"/>`);
      parts.push(`<line x1="${lx.toFixed(1)}" x2="${lx.toFixed(1)}" y1="${top.toFixed(1)}" y2="${bot.toFixed(1)}" stroke="${INK}" stroke-width="2"/>`);
      [top, bot].forEach((yy) => parts.push(`<line x1="${(lx - 5).toFixed(1)}" x2="${(lx + 5).toFixed(1)}" y1="${yy.toFixed(1)}" y2="${yy.toFixed(1)}" stroke="${INK}" stroke-width="2"/>`));
      parts.push(t(bx + bw / 2, base - h + 22, fmt(q.p50), { size: 17, weight: 700, fill: PAPER, anchor: "middle" }));
      const [yr, qq] = q.quarter.split("-");
      parts.push(t(x + colW / 2, base + 26, qq === "Q1" || i === 0 ? `${qq} ${yr}` : qq, { size: 16, fill: MUTED, anchor: "middle" }));
    });
    parts.push(`<rect x="${PAD}" y="${base}" width="${SVG_W - 2 * PAD}" height="1.5" fill="${INK}"/>`);
    return base + 36;
  });
}

function targetSvg(spec) {
  const chartH = 300, n = spec.cols.length, gap = 24;
  const colW = (SVG_W - 2 * PAD - gap * (n - 1)) / n;
  const max = Math.max(spec.pace, ...spec.cols.map((c) => c.homes)) * 1.08;
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, [{ label: spec.cols[n - 1].year, color: CHART, square: true }, { label: "Earlier years", color: OTHER, square: true },
      { label: `Target pace (${fmt(spec.pace)})`, color: INK, dash: true }]) + 22;
    const notes = notesFor("target");
    if (notes.length) y += 40;
    const base = y + chartH, ry = base - (chartH * spec.pace) / max;
    columnNotes(parts, notes, spec.cols.map((c) => ({ at: String(c.year) })), (i) => PAD + i * (colW + gap) + colW / 2,
      (i) => base - (chartH * spec.cols[i].homes) / max - 26, y - 18);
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
// Compared with what? (issue #8): homes permitted per 1,000 households (or
// residents) in Spokane and eight Western peers, from Census figures that
// peers.py collects once a month (data/peer-permits.json). Seattle is there
// for scale. Three charts share one Per household | Per resident switch.

let PEERS = null;
let PEER_BY = "perHousehold";
const PEER_UNITS = { perHousehold: ["household", "households"], perResident: ["resident", "residents"] };
const NUM_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const numWord = (n) => NUM_WORDS[n] || fmt(n);
const ordinal = (n) => `${n}${n % 100 >= 11 && n % 100 <= 13 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th"}`;
const one1 = (v) => (v == null ? "–" : Number(v).toFixed(1));
const peerName = (c) => (c.outlier ? `${c.name} (for scale)` : c.name);
const midValue = (list) => { const s = [...list].sort((a, b) => a - b), h = s.length >> 1; return s.length % 2 ? s[h] : (s[h - 1] + s[h]) / 2; };
// A round axis maximum and step (5s and 10s) for a largest value.
function niceMax(v) {
  const step = v > 40 ? 20 : v > 16 ? 10 : 5;
  return { max: Math.max(step, Math.ceil(v / step) * step), step };
}
const PEER_MIX = [
  { key: "5+", label: "Buildings of 5 or more homes", css: "var(--chart)", ink: "var(--paper)", svg: () => CHART, inkSvg: () => PAPER },
  { key: "2-4", label: "2 to 4 homes", css: "color-mix(in srgb, var(--chart) 50%, var(--paper))", ink: "var(--ink)", svg: () => mixColor(CHART, PAPER, 0.5), inkSvg: () => INK },
  { key: "1", label: "Houses and townhouses", css: "var(--ink-2)", ink: "var(--paper)", svg: () => INK2, inkSvg: () => PAPER },
];

async function peerSection() {
  const sec = document.getElementById("peers");
  if (!sec) return;
  if (!PEERS) {
    try {
      PEERS = await fetch("data/peer-permits.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null));
    } catch (error) {
      console.warn(error);
    }
  }
  if (!PEERS || !Array.isArray(PEERS.cities) || !PEERS.cities.some((c) => c.spokane)) return;
  drawPeers();
  sec.hidden = false;
  drawRent();
}

function peerSource() {
  const v = PEERS.populationVintage ? ` (Vintage ${PEERS.populationVintage})` : "";
  return `Sources: U.S. Census Bureau, Building Permits Survey; American Community Survey 1-year estimates; Population Estimates Program${v}.`;
}

function drawPeers() {
  const by = PEER_BY, [unit, units] = PEER_UNITS[by];
  const [y0, y1] = PEERS.window, span = `${y0}–${String(y1).slice(2)}`;
  const all = [...PEERS.cities].sort((a, b) => b.window[by] - a.window[by]);
  const sp = all.find((c) => c.spokane), peers = all.filter((c) => !c.spokane);
  const rank = all.indexOf(sp) + 1;

  // The switch, once, above the first chart.
  document.getElementById("peers-ctl").innerHTML = ctlGroup("Count homes per", "peer", by,
    [["perHousehold", "Per household"], ["perResident", "Per resident"]]);

  // Intro.
  const leader = all[0];
  const sameOrder = ["perHousehold", "perResident"].map((k) => [...PEERS.cities].sort((a, b) => b.window[k] - a.window[k]).map((c) => c.key).join()).reduce((a, b) => a === b);
  document.getElementById("peers-intro").innerHTML =
    `From ${y0} to ${y1}, Spokane permitted about <b>${fmt(Math.round(sp.window.units / (y1 - y0 + 1)))}</b> homes a year: ` +
    `<b>${one1(sp.window[by])}</b> for every 1,000 ${units}. ` +
    (leader.spokane ? "" : `${esc(leader.name)}, the leader, permitted <b>${one1(leader.window[by])}</b> per 1,000, and the median of its eight peers was <b>${one1(midValue(peers.map((c) => c.window[by])))}</b>. `) +
    (sameOrder ? "Counted per household or per resident, the nine cities fall in the same order." : "");

  drawPeerDots(all, sp, rank, by, unit, units, span, y1);
  drawPeerTrend(all, sp, by, units);
  drawPeerMix(sp, span);
  drawPeerTable(all, span);
  ["peers", "peertrend", "peermix"].forEach(chartTools);
}

function drawPeerDots(all, sp, rank, by, unit, units, span, y1) {
  const n = all.length, others = numWord(n - 1);
  const title = rank === n ? `Spokane permits fewer homes per ${unit} than any of its ${others} Western peers`
    : rank === 1 ? `Spokane permits more homes per ${unit} than any of its ${others} Western peers`
    : `Spokane ranks ${ordinal(rank)} of ${numWord(n)} Western cities in homes permitted per ${unit}`;
  const dek = `Homes permitted per 1,000 ${units} a year, ${span} average. Ticks mark ${y1} alone.`;
  const { max, step } = niceMax(Math.max(...all.flatMap((c) => [c.window[by], c.latest[by] || 0])) * 1.04);
  const at = (v) => `${((100 * v) / max).toFixed(2)}%`;
  const rows = all.map((c) => ({ name: peerName(c), spokane: c.spokane, outlier: c.outlier, value: c.window[by], latest: c.latest[by], units: c.window.units }));
  CHARTS.peers = { kind: "peerdots", slug: `peer-cities-homes-per-${unit}`, title, dek, rows, max, step, y1, span,
    note: `Seattle is shown for scale, not as a peer of Spokane’s size. Permits are homes authorized by building permits, in city limits; not all get built.`,
    source: peerSource(),
    csv: { rows, columns: [{ label: "city", value: (r) => r.name.replace(" (for scale)", "") },
      { label: `homes_per_1000_${units}_${span.replace("–", "_")}`, value: (r) => r.value },
      { label: `homes_per_1000_${units}_${y1}`, value: (r) => r.latest }, { label: "homes_permitted", value: (r) => r.units }] } };
  const ticks = []; for (let v = 0; v <= max; v += step) ticks.push(v);
  document.getElementById("chart-peers").innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <p class="chart__dek">${esc(dek)}</p>
    <div class="dots" aria-hidden="true" style="--grid:${((100 * step) / max).toFixed(3)}%">
      <div class="dots__row dots__row--axis"><span></span><span class="dots__axis">${ticks.map((v) => `<span style="left:${at(v)}">${v}</span>`).join("")}</span><span></span></div>
      ${rows.map((r) => `<div class="dots__row${r.spokane ? " dots__row--spokane" : ""}${r.outlier ? " dots__row--outlier" : ""}">
          <span class="dots__name">${esc(r.name)}</span>
          <span class="dots__track">
            ${r.latest != null ? `<span class="dots__tick" style="left:${at(r.latest)}"></span>` : ""}
            <span class="dots__dot" style="left:${at(r.value)}"${tipAttr(r.name, [[r.spokane ? "var(--chart)" : r.outlier ? "var(--other)" : "var(--ink-2)", `${one1(r.value)} homes a year per 1,000 ${units}, ${span} average`], ["", `${plural(r.units, "home", "homes")} permitted`], r.latest != null ? ["var(--ink)", `${y1} alone: ${one1(r.latest)}`] : null])}></span>
          </span>
          <span class="dots__n">${one1(r.value)}</span>
        </div>`).join("")}
    </div>
    <ul class="legend legend--small legend--after"><li><i class="legend__dot"></i>${esc(span)} average</li><li><i class="legend__tick"></i>${y1}</li></ul>
    <p class="source">${noteSpan(CHARTS.peers.note)} ${esc(CHARTS.peers.source)}</p>`;
}

function drawPeerTrend(all, sp, by, units) {
  const years = sp.trend.map((t) => t.year);
  const first = years[0], last = years[years.length - 1];
  const value = (c, y) => (c.trend.find((t) => t.year === y) || {})[by];
  const back = last - 5;
  const change = (c) => (value(c, back) ? value(c, last) / value(c, back) - 1 : 0);
  const peerChange = midValue(all.filter((c) => !c.spokane).map(change)), spChange = change(sp);
  const title = spChange > 0 && peerChange < 0 ? "Spokane has narrowed the gap as its peers slowed"
    : spChange > 0 ? "Permitting has picked up across the West, Spokane included"
    : peerChange < 0 ? "Permitting has slowed across the West, Spokane included"
    : "Spokane has fallen further behind its peers";
  const dek = `Homes permitted per 1,000 ${units} a year, three-year rolling average, ${first}–${last}`;
  const { max, step } = niceMax(Math.max(...all.flatMap((c) => c.trend.map((t) => t[by]))));
  CHARTS.peertrend = { kind: "peertrend", slug: `peer-cities-trend-per-${PEER_UNITS[by][0]}`, title, dek, by, max, step, first, last,
    cities: all.map((c) => ({ name: peerName(c), spokane: c.spokane, trend: c.trend.map((t) => ({ year: t.year, v: t[by] })) })),
    spTrend: sp.trend.map((t) => ({ year: t.year, v: t[by] })),
    note: `Each point averages three years, so one big apartment permit doesn’t swing a year. The faint line in each panel is Spokane.`,
    source: peerSource() };
  CHARTS.peertrend.csv = { rows: CHARTS.peertrend.cities.flatMap((c) => c.trend.map((t) => ({ city: c.name.replace(" (for scale)", ""), ...t }))),
    columns: [{ label: "city", value: (r) => r.city }, { label: "year", value: (r) => r.year },
      { label: `homes_per_1000_${units}_3yr_avg`, value: (r) => r.v }] };
  const W = 240, H = 130, L = 26, R = 8, T = 8, B = 20;
  const X = (y) => L + ((W - L - R) * (y - first)) / Math.max(1, last - first);
  const Y = (v) => T + (H - T - B) * (1 - v / max);
  const path = (tr) => tr.map((t, i) => `${i ? "L" : "M"}${X(t.year).toFixed(1)},${Y(t.v).toFixed(1)}`).join("");
  // Every panel shares one scale, so a point in time sits at the same x in each:
  // hovering one year draws the hairline in every panel (Card.cross).
  const yearsAll = [...new Set(all.flatMap((c) => c.trend.map((t) => t.year)))].sort((a, b) => a - b);
  const at = (c, y) => (c.trend.find((t) => t.year === y) || {})[by];
  const panel = (c, ci) => {
    const tr = c.trend.map((t) => ({ year: t.year, v: t[by] }));
    const stops = lineStops(yearsAll.map((y) => ({ x: X(y), head: `${y}, homes a year per 1,000 ${units}`,
      rows: all.filter((o) => at(o, y) != null).sort((p, q) => at(q, y) - at(p, y)).map((o) => ({ color: o.spokane ? CHART : INK2, text: `${peerName(o)}: ${one1(at(o, y))}`,
        y: o === c ? Y(at(o, y)) : undefined })) })), T, H - T - B, ci === 0);
    const grid = []; for (let v = step; v <= max; v += step) grid.push(v);
    return `<div class="trend__panel${c.spokane ? " trend__panel--spokane" : ""}" aria-hidden="true">
      <p class="trend__name">${esc(peerName(c))} <b>${one1(value(c, last))}</b></p>
      <svg viewBox="0 0 ${W} ${H}" role="presentation" focusable="false">
        ${grid.map((v) => `<line x1="${L}" x2="${W - R}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" class="trend__grid"/><text x="${L - 4}" y="${(Y(v) + 3.5).toFixed(1)}" class="trend__y">${v}</text>`).join("")}
        <line x1="${L}" x2="${W - R}" y1="${Y(0)}" y2="${Y(0)}" class="trend__base"/>
        <text x="${X(first)}" y="${H - 5}" class="trend__x" text-anchor="start">${first}</text>
        <text x="${X(last)}" y="${H - 5}" class="trend__x" text-anchor="end">${last}</text>
        ${c.spokane ? "" : `<path d="${path(CHARTS.peertrend.spTrend)}" class="trend__ref"/>`}
        <path d="${path(tr)}" class="trend__line"/>
        ${stops}
      </svg></div>`;
  };
  document.getElementById("chart-peertrend").innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <p class="chart__dek">${esc(dek)}</p>
    <div class="trend" data-chart="peertrend" tabindex="0" role="group" aria-label="${esc(title)}" aria-describedby="bars-help">${all.map(panel).join("")}</div>
    ${srTable(title, ["City", ...years.map(String)], all.map((c) => [peerName(c), ...years.map((y) => one1(value(c, y)))]))}
    <p class="source">${noteSpan(CHARTS.peertrend.note)} ${esc(CHARTS.peertrend.source)}</p>`;
}

function drawPeerMix(sp, span) {
  const rows = [...PEERS.cities].sort((a, b) => b.window.mix["5+"] - a.window.mix["5+"])
    .map((c) => ({ name: peerName(c), spokane: c.spokane, units: c.window.units, parts: PEER_MIX.map((m) => c.window.mix[m.key]) }));
  const p5 = Math.round(100 * sp.window.mix["5+"]);
  const mid = Math.round(100 * midValue(PEERS.cities.filter((c) => !c.spokane).map((c) => c.window.mix["5+"])));
  const title = `${p5}% of the homes Spokane permitted were in buildings of five or more, ` +
    (p5 < mid - 2 ? "a smaller share than in most of its peers" : p5 > mid + 2 ? "a larger share than in most of its peers" : "about the same share as its typical peer");
  const dek = `Share of homes permitted, by size of building, ${span}`;
  CHARTS.peermix = { kind: "peermix", slug: "peer-cities-building-size", title, dek, rows,
    note: `“Houses and townhouses” are one-home buildings, as the Census counts them; townhouses that share walls count here.`,
    source: peerSource(),
    csv: { rows, columns: [{ label: "city", value: (r) => r.name.replace(" (for scale)", "") }, { label: "homes_permitted", value: (r) => r.units },
      ...PEER_MIX.map((m, i) => ({ label: `share_${m.key === "1" ? "1_unit" : m.key === "2-4" ? "2_4_units" : "5_plus_units"}`, value: (r) => r.parts[i] }))] } };
  document.getElementById("chart-peermix").innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    <p class="chart__dek">${esc(dek)}</p>
    <ul class="legend legend--small">${PEER_MIX.map((m) => `<li><i style="background:${m.css}"></i>${esc(m.label)}</li>`).join("")}</ul>
    <div class="mix mix--peers" aria-hidden="true">
      ${rows.map((r) => `<div class="mix__row${r.spokane ? " mix__row--current" : ""}">
          <span class="mix__year">${esc(r.name)}</span>
          <span class="mix__bar">${r.parts.map((s, i) => (s ? `<span class="mix__seg" style="flex-grow:${s};background:${PEER_MIX[i].css};color:${PEER_MIX[i].ink}" ${tipAttr(r.name, r.parts.map((m, j) => (m ? [PEER_MIX[j].css, `${PEER_MIX[j].label}: ${Math.round(100 * m)}%`] : null)))}>${s >= 0.09 ? `${Math.round(100 * s)}%` : ""}</span>` : "")).join("")}</span>
        </div>`).join("")}
    </div>
    ${srTable(title, ["City", ...PEER_MIX.map((m) => m.label)], rows.map((r) => [r.name, ...r.parts.map((s) => `${Math.round(100 * s)}%`)]))}
    <p class="source">${noteSpan(CHARTS.peermix.note)} ${esc(CHARTS.peermix.source)}</p>`;
}

function drawPeerTable(all, span) {
  const [y0, y1] = PEERS.window, years = y1 - y0 + 1;
  document.getElementById("peers-table").innerHTML = `<caption>The numbers, ${esc(span)}</caption>
    <thead><tr><th scope="col">City</th><th scope="col">Households</th><th scope="col">Residents</th><th scope="col">Homes<br>a year</th>
      <th scope="col">Per 1,000<br>households</th><th scope="col">Per 1,000<br>residents</th><th scope="col">In 5+ unit<br>buildings</th></tr></thead>
    <tbody>${all.map((c) => `<tr${c.spokane ? ' class="is-spokane"' : ""}><th scope="row">${esc(c.name)}, ${esc(c.state)}</th>
      <td>${fmt(c.households)}</td><td>${fmt(c.population)}</td><td>${fmt(Math.round(c.window.units / years))}</td>
      <td>${one1(c.window.perHousehold)}</td><td>${one1(c.window.perResident)}</td><td>${Math.round(100 * c.window.mix["5+"])}%</td></tr>`).join("")}</tbody>`;
  const ck = PEERS.check;
  const off = ck && ck.years ? ck.years.filter((r) => r.city && Math.abs(r.census / r.city - 1) > 0.1) : [];
  document.getElementById("peers-caveats").innerHTML =
    `Households and residents are ${PEERS.householdsYear || y1} figures; homes a year and the rates average ${esc(span)}. ` +
    `Permits aren’t finished homes, and demolitions aren’t subtracted. ` +
    `Per household leads because high housing costs keep people from forming households of their own; the same squeeze can flatter a city that builds too little, so per resident is a click away. ` +
    `Household counts come from a yearly survey, which skipped 2020; that year is filled in from the years either side. ` +
    (ck && ck.gap != null ? `For January–${MONTH_NAMES[ck.month - 1]} of ${ck.years[0].year}–${String(ck.years[ck.years.length - 1].year).slice(2)}, the Census count for Spokane is within ${Math.max(1, Math.round(Math.abs(100 * ck.gap)))}% of the city’s own monthly reports` +
      (off.length ? `; ${off.map((r) => r.year).join(" and ")} ${off.length > 1 ? "run" : "runs"} ${off.every((r) => r.census < r.city) ? "lower" : "differently"}.` : ".") : "");
}

// --------------------------------------------------------------------------
// Rents and building: Spokane's median rent in today's dollars (line, right
// scale) over the homes it permitted each year (bars, left scale), from the
// same monthly Census download (peers.py rent_vs_permits). Two scales on one
// chart, at Anthony's request (Dec. 8, 2026); the gridlines are shared.

const RENT_BARS = [
  { key: "u2plus", label: "Homes in buildings of 2+", svg: () => CHART, css: "var(--chart)" },
  { key: "u1", label: "Single-unit homes", svg: () => OTHER, css: "var(--other)" },
];

// Gridlines both scales share: N steps of a round size on each side.
function rentScales(rows) {
  const homes = Math.max(10, ...rows.map((r) => (r.u1 || 0) + (r.u2plus || 0)));
  const real = rows.filter((r) => r.real);
  const lo = Math.min(...real.map((r) => r.real)), hi = Math.max(...real.map((r) => r.real));
  const nice = [10, 20, 25, 50, 100, 200, 250, 300, 400, 500, 1000, 2000, 2500, 5000];
  let best = null;
  for (let n = 4; n <= 7; n++) {
    const hStep = nice.find((s) => s * n >= homes);
    const rStep = nice.find((s) => Math.floor(lo / s) * s + s * n >= hi);
    if (!hStep || !rStep) continue;
    const rLo = Math.floor(lo / rStep) * rStep;
    const waste = (hStep * n - homes) / (hStep * n) + (rLo + rStep * n - hi + lo - rLo) / (rStep * n);
    if (!best || waste < best.waste - 0.02) best = { n, hStep, rStep, rLo, waste };
  }
  return best;
}

function drawRent() {
  const fig = document.getElementById("chart-rent"), box = document.getElementById("rent");
  const data = PEERS && PEERS.rent;
  const rows = data && Array.isArray(data.rows) ? data.rows : [];
  const real = rows.filter((r) => r.real);
  if (!fig || real.length < 5 || !rows.some((r) => r.u1 != null)) return;
  const first = real[0], last = real[real.length - 1], base = data.base;
  const narrow = window.matchMedia("(max-width: 560px)").matches;   // fewer, bigger labels on phones
  const change = Math.round(100 * (last.real / first.real - 1));
  const title = `After inflation, median rent in Spokane is ${change >= 0 ? "up" : "down"} ${Math.abs(change)}% since ${first.year}`;
  const dek = `Median gross rent in ${base} dollars (line, right scale) and homes permitted each year (bars, left scale), city of Spokane`;
  const missing = [];
  for (let y = first.year; y <= last.year; y++) if (!real.some((r) => r.year === y)) missing.push(y);
  const note = `Rents are adjusted for inflation with the Chained Consumer Price Index (C-CPI-U), the measure the Census Bureau uses for its own income figures. ` +
    `The rent scale doesn’t start at zero. ` +
    (missing.length ? `The Census released no standard one-year figures for ${missing.join(" and ")}. ` : "") +
    `Permits are homes authorized, not homes built.`;
  const source = "Sources: U.S. Census Bureau, American Community Survey 1-year estimates (table B25064) and Building Permits Survey; U.S. Bureau of Labor Statistics.";
  CHARTS.rent = { kind: "rent", slug: "rent-and-homes-permitted", title, dek, rows, base, note, source,
    csv: { rows, columns: [{ label: "year", value: (r) => r.year },
      { label: "median_gross_rent", value: (r) => r.rent ?? "" }, { label: "margin_of_error", value: (r) => r.moe ?? "" },
      { label: `median_gross_rent_${base}_dollars`, value: (r) => r.real ?? "" },
      { label: "homes_permitted_2_plus_units", value: (r) => r.u2plus ?? "" }, { label: "homes_permitted_1_unit", value: (r) => r.u1 ?? "" }] } };
  document.getElementById("rent-intro").innerHTML =
    `The typical rent in Spokane was <b>$${fmt(last.real)}</b> a month in ${last.year}, against $${fmt(first.real)} in ${first.year} in today’s money. ` +
    `The bars are the homes the city permitted each year; the lower part of each is homes in buildings of two or more units.`;
  fig.innerHTML = `<figcaption class="chart__title">${esc(title)}</figcaption>
    ${chartDek(dek)}
    <ul class="legend legend--small">${RENT_BARS.map((b) => `<li><i style="background:${b.css}"></i>${esc(b.label)}</li>`).join("")}<li><i class="legend__line" style="border-top-style:solid;border-top-width:2.5px"></i>Median rent, ${base} dollars</li></ul>
    ${lineBox("rent", title, narrow ? rentSvgInner(rows, 420, 300, 12, true) : rentSvgInner(rows, 640, 300, 12, true))}
    ${srTable(title, ["Year", `Median rent (${base} dollars)`, "Homes in buildings of 2+", "Single-unit homes"],
      rows.map((r) => [String(r.year), r.real ? `$${fmt(r.real)}` : "–", r.u2plus != null ? fmt(r.u2plus) : "–", r.u1 != null ? fmt(r.u1) : "–"]))}
    <p class="source">${noteSpan(note)} ${esc(source)}</p>`;
  box.hidden = false;
  chartTools("rent");
}

// The plot: shared by the page (viewBox scales it) and the download.
function rentSvgInner(rows, w, h, size, standalone) {
  const sc = rentScales(rows);
  const left = size * 3.6, right = size * 4.2, top = size * 1.8, bottom = size * 2.2;
  const pw = w - left - right, ph = h - top - bottom;
  const y0 = rows[0].year, y1 = rows[rows.length - 1].year, slot = pw / (y1 - y0 + 1);
  const X = (y) => left + slot * (y - y0 + 0.5);
  const H = (v) => top + ph - (ph * v) / (sc.hStep * sc.n);
  const R = (v) => top + ph - (ph * (v - sc.rLo)) / (sc.rStep * sc.n);
  const txt = (x, y, s, anchor, fill = MUTED, weight = 400) =>
    `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" font-family="${esc(SANS)}" font-size="${size}" font-weight="${weight}" fill="${fill}" text-anchor="${anchor}">${esc(s)}</text>`;
  const parts = [];
  for (let i = 0; i <= sc.n; i++) {
    const y = H(sc.hStep * i);
    parts.push(`<line x1="${left}" x2="${w - right}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${i ? RULE : INK}" stroke-width="${i ? 1 : 1.5}"/>`);
    parts.push(txt(left - size * 0.5, y + size / 3, fmt(sc.hStep * i), "end"));
    parts.push(txt(w - right + size * 0.5, y + size / 3, `$${fmt(sc.rLo + sc.rStep * i)}`, "start"));
  }
  parts.push(txt(left - size * 0.5, top - size * 0.8, "Homes permitted", "start", INK2, 600));
  parts.push(txt(w - right + size * 3.6, top - size * 0.8, "Median rent", "end", INK2, 600));
  const bw = Math.min(slot * 0.64, size * 3);
  rows.forEach((r) => {
    let v = 0;
    RENT_BARS.forEach((b, i) => {
      const n = r[b.key] || 0;
      if (!n) return;
      const yTop = H(v + n), yBot = H(v) - (i ? 1.5 : 0);   // a hairline of paper between the two parts
      parts.push(`<rect x="${(X(r.year) - bw / 2).toFixed(1)}" y="${yTop.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(0.5, yBot - yTop).toFixed(1)}" fill="${b.svg()}"/>`);
      v += n;
    });
    const every = slot < size * 3.2 ? (r.year % 5 === 0 || r.year === y0 || r.year === y1) : true;
    if (every) parts.push(txt(X(r.year), h - size * 0.7, r.year === y0 || r.year === y1 || r.year % 5 === 0 ? String(r.year) : `’${String(r.year).slice(2)}`, "middle"));
  });
  // The rent line: unbroken runs, a dotted bridge over a missing year.
  const pts = rows.filter((r) => r.real);
  const runs = [];
  pts.forEach((p, i) => { if (!i || p.year - pts[i - 1].year > 1) runs.push([]); runs[runs.length - 1].push(p); });
  const line = (run) => run.map((p, i) => `${i ? "L" : "M"}${X(p.year).toFixed(1)},${R(p.real).toFixed(1)}`).join("");
  runs.slice(1).forEach((run, i) => {
    const a = runs[i][runs[i].length - 1], b = run[0];
    parts.push(`<path d="M${X(a.year).toFixed(1)},${R(a.real).toFixed(1)}L${X(b.year).toFixed(1)},${R(b.real).toFixed(1)}" fill="none" stroke="${INK}" stroke-width="1.5" stroke-dasharray="2 4"/>`);
  });
  runs.forEach((run) => {
    parts.push(`<path d="${line(run)}" fill="none" stroke="${PAPER}" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"/>`);
    parts.push(`<path d="${line(run)}" fill="none" stroke="${INK}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>`);
  });
  pts.forEach((p) => parts.push(`<circle cx="${X(p.year).toFixed(1)}" cy="${R(p.real).toFixed(1)}" r="${(size * 0.3).toFixed(1)}" fill="${INK}" stroke="${PAPER}" stroke-width="1.5"/>`));
  const a = pts[0], z = pts[pts.length - 1];
  parts.push(txt(X(a.year) - size * 0.4, R(a.real) - size * 0.9, `$${fmt(a.real)}`, "start", INK));
  parts.push(txt(X(z.year), R(z.real) - size * 0.9, `$${fmt(z.real)}`, "end", INK, 700));
  // Hover: one strip per year with its numbers.
  if (standalone) parts.push(lineStops(rows.map((r) => {
    const prev = pts.filter((p) => p.year < r.year).pop();
    const ch = r.real && prev ? Math.round(100 * (r.real / prev.real - 1)) : null;
    const out = [r.real
      ? { color: INK, text: `Median rent $${fmt(r.real)} in today’s dollars`, y: R(r.real) }
      : { text: "No standard rent survey this year" }];
    if (r.real && r.rent) out.push({ text: `$${fmt(r.rent)} at the time${r.moe ? ` (±$${fmt(r.moe)})` : ""}` });
    if (ch !== null) out.push({ text: ch ? `${ch > 0 ? "Up" : "Down"} ${Math.abs(ch)}% from ${prev.year}, after inflation` : `No change from ${prev.year}, after inflation` });
    if (r.u2plus != null) out.push({ color: CHART, text: `${plural(r.u2plus, "home", "homes")} permitted in buildings of 2+` });
    if (r.u1 != null) out.push({ color: OTHER, text: `${plural(r.u1, "single-unit home", "single-unit homes")} permitted` });
    return { x: X(r.year), head: String(r.year), rows: out };
  }), top, ph));
  const body = parts.join("");
  return standalone ? `<svg viewBox="0 0 ${w} ${h}" width="100%" preserveAspectRatio="xMidYMid meet" aria-hidden="true">${body}</svg>` : body;
}

function rentSvg(spec) {
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, [...RENT_BARS.map((b) => ({ label: b.label, color: b.svg(), square: true })),
      { label: `Median rent, ${spec.base} dollars`, color: INK }]) + 8;
    parts.push(`<g transform="translate(${PAD - 10},${y})">${rentSvgInner(spec.rows, SVG_W - 2 * PAD + 20, 440, 16, false)}</g>`);
    return y + 440;
  });
}

// --------------------------------------------------------------------------
// The benefits (section 6, Dec. 2026): what the building is doing for the
// people who live here. Rents, what renting costs, room for new neighbors,
// everyday needs and value per acre. benefits.py writes the Census, Zillow
// and city-wide figures (data/benefits.json); the rest comes from the
// projects. Positive framing, but every headline says what the numbers say.

let BENEFITS = null;
async function loadBenefits() {
  try {
    BENEFITS = await fetch("data/benefits.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null));
  } catch (error) {
    console.warn(error);
  }
}

const one = (v) => (Math.round(v * 10) / 10).toFixed(1);
const money = (v) => `$${fmt(Math.round(v))}`;
const bigMoney = (v) => (v >= 1e6 ? `$${(v / 1e6).toFixed(v >= 1e7 ? 0 : 1)} million` : money(v >= 1e4 ? Math.round(v / 1000) * 1000 : v));
const monthName = (m) => `${AP_MONTHS[Number(m.slice(5, 7)) - 1]} ${m.slice(0, 4)}`;

// Readouts for line charts on the page: one invisible strip per point in time.
// Hovering, tapping or arrowing onto a strip draws a hairline and rings there
// and opens the chart card with every line's number (Card.tipHtml).
// stops: [{ x (px), head, rows: [{ color, text, y (px, for a ring) }] }].
function lineStops(stops, top, ph, keys = true) {
  const xs = stops.map((s) => s.x);
  const parts = [`<g class="lc"><line class="lc__cross" x1="0" x2="0" y1="${top}" y2="${(top + ph).toFixed(1)}"/><g class="lc__rings"></g>`];
  stops.forEach((s, i) => {
    const a = i ? (xs[i - 1] + s.x) / 2 : s.x - 6, b = i < xs.length - 1 ? (s.x + xs[i + 1]) / 2 : s.x + 6;
    const tip = { h: s.head, r: s.rows.map((r) => [r.color || "", r.text]) };
    const rings = s.rows.filter((r) => Number.isFinite(r.y)).map((r) => `${r.y.toFixed(1)} ${r.color}`).join(",");
    parts.push(`<rect class="lc__hit"${keys ? ` data-k="${i}"` : ""} data-cx="${s.x.toFixed(1)}" data-rings="${esc(rings)}" data-tip="${esc(JSON.stringify(tip))}" x="${a.toFixed(1)}" y="${top}" width="${Math.max(1, b - a).toFixed(1)}" height="${ph.toFixed(1)}" fill="transparent"/>`);
  });
  return parts.join("") + "</g>";
}
// "2019: $1,234 …" → head "2019", text "$1,234 …".
const splitTip = (tip) => { const i = tip.indexOf(": "); return i < 0 ? ["", tip] : [tip.slice(0, i), tip.slice(i + 2)]; };
// The wrapper of a line chart on the page: one tab stop, read as a group.
const lineBox = (id, label, svg) =>
  `<div class="linechart" data-chart="${esc(id)}" tabindex="0" role="group" aria-label="${esc(label)}" aria-describedby="bars-help">${svg}</div>`;

// A line chart from a few series: the page (viewBox scales it) and the downloads.
// spec.lines: [{ label, color: () => color, pts: [{ x, y, tip }] }]; a gap in x
// over spec.gap is bridged with dots. spec.ticks: [{ x, label }].
function linesSvgInner(spec, w, h, size, standalone) {
  const left = size * 4.2, right = size * 1.5, top = size * 1.2, bottom = size * 2.2;
  const pw = w - left - right, ph = h - top - bottom;
  const all = spec.lines.flatMap((l) => l.pts);
  const x0 = Math.min(...all.map((p) => p.x)), x1 = Math.max(...all.map((p) => p.x));
  let lo = spec.zero ? 0 : Math.min(...all.map((p) => p.y)), hi = Math.max(...all.map((p) => p.y));
  const nice = [0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000];
  const step = nice.find((s) => (Math.ceil(hi / s) - Math.floor(lo / s)) <= 5) || nice[nice.length - 1];
  lo = Math.floor(lo / step) * step; hi = Math.max(lo + step, Math.ceil(hi / step) * step);
  const X = (x) => left + (x1 > x0 ? (pw * (x - x0)) / (x1 - x0) : pw / 2);
  const Y = (v) => top + ph - (ph * (v - lo)) / (hi - lo);
  const txt = (x, y, s, anchor, fill = MUTED, weight = 400) =>
    `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" font-family="${esc(SANS)}" font-size="${size}" font-weight="${weight}" fill="${fill}" text-anchor="${anchor}">${esc(s)}</text>`;
  const parts = [];
  for (let v = lo; v <= hi + 1e-9; v += step) {
    const y = Y(v);
    parts.push(`<line x1="${left}" x2="${w - right}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" stroke="${v === lo && spec.zero ? INK : RULE}" stroke-width="${v === lo && spec.zero ? 1.5 : 1}"/>`);
    parts.push(txt(left - size * 0.5, y + size / 3, spec.yFmt(v), "end"));
  }
  spec.ticks.forEach((tk) => parts.push(txt(X(tk.x), h - size * 0.7, tk.label, tk.x === x0 ? "start" : tk.x === x1 ? "end" : "middle")));
  spec.lines.forEach((l, li) => {
    const color = l.color(), pts = l.pts;
    const runs = [];
    pts.forEach((p, i) => { if (!i || p.x - pts[i - 1].x > (spec.gap || 1)) runs.push([]); runs[runs.length - 1].push(p); });
    const d = (run) => run.map((p, i) => `${i ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`).join("");
    runs.slice(1).forEach((run, i) => {
      const a = runs[i][runs[i].length - 1], b = run[0];
      parts.push(`<path d="M${X(a.x).toFixed(1)},${Y(a.y).toFixed(1)}L${X(b.x).toFixed(1)},${Y(b.y).toFixed(1)}" fill="none" stroke="${color}" stroke-width="1.5" stroke-dasharray="2 4"/>`);
    });
    runs.forEach((run) => {
      parts.push(`<path d="${d(run)}" fill="none" stroke="${PAPER}" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"/>`);
      parts.push(`<path d="${d(run)}" fill="none" stroke="${color}" stroke-width="${li ? 2 : 2.5}" stroke-linejoin="round" stroke-linecap="round"/>`);
    });
    if (pts.length <= 30) pts.forEach((p) => parts.push(`<circle cx="${X(p.x).toFixed(1)}" cy="${Y(p.y).toFixed(1)}" r="${(size * 0.28).toFixed(1)}" fill="${color}" stroke="${PAPER}" stroke-width="1.5"/>`));
    const z = pts[pts.length - 1];
    parts.push(txt(X(z.x), Y(z.y) - size * 0.9, spec.endFmt ? spec.endFmt(z.y) : spec.yFmt(z.y), "end", color === OTHER ? INK2 : INK, 700));
  });
  if (standalone) {
    const xs = [...new Set(all.map((p) => p.x))].sort((a, b) => a - b);
    parts.push(lineStops(xs.map((x) => {
      let head = "";
      const rows = spec.lines.map((l) => {
        const p = l.pts.find((q) => q.x === x);
        if (!p || !p.tip) return null;
        const [h, text] = splitTip(p.tip);
        head = head || h;
        return { color: l.color(), text, y: Y(p.y) };
      }).filter(Boolean);
      return { x: X(x), head, rows };
    }).filter((s) => s.rows.length), top, ph));
  }
  const body = parts.join("");
  return standalone ? `<svg viewBox="0 0 ${w} ${h}" width="100%" preserveAspectRatio="xMidYMid meet" aria-hidden="true">${body}</svg>` : body;
}
function linesSvg(spec) {
  return frame(spec, (parts, y) => {
    if (spec.lines.length > 1) y = legendRow(parts, y, spec.lines.map((l) => ({ label: l.label, color: l.color() }))) + 8;
    parts.push(`<g transform="translate(${PAD - 10},${y})">${linesSvgInner(spec, SVG_W - 2 * PAD + 20, 400, 16, false)}</g>`);
    return y + 400;
  });
}
function linesFigure(id, spec, srHead, srRows) {
  const narrow = window.matchMedia("(max-width: 560px)").matches;
  CHARTS[id] = { kind: "lines", ...spec };
  const fig = document.getElementById(`chart-${id}`);
  fig.innerHTML = `<figcaption class="chart__title">${esc(spec.title)}</figcaption>
    ${chartDek(spec.dek)}
    ${spec.lines.length > 1 ? `<ul class="legend legend--small">${spec.lines.map((l) => `<li><i class="legend__line" style="border-top:2.5px solid ${l.color()}"></i>${esc(l.label)}</li>`).join("")}</ul>` : ""}
    ${lineBox(id, spec.title, linesSvgInner(spec, narrow ? 420 : 640, narrow ? 280 : 260, 12, true))}
    ${srTable(spec.title, srHead, srRows)}
    <p class="source">${noteSpan(spec.note)} ${esc(spec.source)}</p>`;
  fig.hidden = false;
  chartTools(id);
}

// Two bars a row, new homes against something to compare them with.
// spec.rows: [{ label, sub, a, b, aText, bText }]; spec.keys: [label a, label b].
function duoHtml(spec) {
  const max = spec.max || Math.max(1, ...spec.rows.flatMap((r) => [r.a, r.b || 0]));
  return `<ul class="legend legend--small">${spec.keys.map((k, i) => `<li><i style="background:${i ? "var(--other)" : "var(--chart)"}"></i>${esc(k)}</li>`).join("")}</ul>
    <div class="duo" aria-hidden="true">${spec.rows.map((r) => `<div class="duo__row">
      <span class="duo__label">${esc(r.label)}${r.sub ? `<small>${esc(r.sub)}</small>` : ""}</span>
      <span class="duo__bars">
        <span class="duo__bar"><i style="width:${((100 * r.a) / max).toFixed(1)}%;background:var(--chart)"></i><b>${esc(r.aText)}</b></span>
        ${r.b != null ? `<span class="duo__bar duo__bar--b"><i style="width:${((100 * r.b) / max).toFixed(1)}%;background:var(--other)"></i><b>${esc(r.bText)}</b></span>` : ""}
      </span></div>`).join("")}</div>`;
}
function duoSvg(spec) {
  const labelW = spec.labelW || 280, valueW = 150, barW = SVG_W - 2 * PAD - labelW - valueW;
  const max = spec.max || Math.max(1, ...spec.rows.flatMap((r) => [r.a, r.b || 0]));
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, spec.keys.map((k, i) => ({ label: k, color: i ? OTHER : CHART, square: true }))) + 14;
    spec.rows.forEach((r) => {
      parts.push(t(PAD, y + 20, fitText(r.label, 18, labelW - 12), { size: 18 }));
      [[r.a, r.aText, CHART], [r.b, r.bText, OTHER]].forEach(([v, s, c], i) => {
        if (v == null) return;
        const yy = y + i * 24;
        parts.push(`<rect x="${PAD + labelW}" y="${yy + 4}" width="${Math.max(1, (barW * v) / max).toFixed(1)}" height="18" fill="${c}"/>`);
        parts.push(t(PAD + labelW + (barW * v) / max + 8, yy + 19, s, { size: 16, weight: i ? 400 : 700, fill: i ? INK2 : INK }));
      });
      y += (r.b != null ? 52 : 30) + 10;
    });
    return y;
  });
}
function duoFigure(id, spec, srHead, srRows) {
  CHARTS[id] = { kind: "duo", ...spec };
  const fig = document.getElementById(`chart-${id}`);
  fig.innerHTML = `<figcaption class="chart__title">${esc(spec.title)}</figcaption>
    ${chartDek(spec.dek)}
    ${duoHtml(spec)}
    ${srTable(spec.title, srHead, srRows)}
    <p class="source">${noteSpan(spec.note)} ${esc(spec.source)}</p>`;
  fig.hidden = false;
  chartTools(id);
}

// Zillow's monthly rent, after inflation.
function drawRentMonthly() {
  const data = BENEFITS && BENEFITS.rentMonthly, fig = document.getElementById("chart-rentmonthly");
  if (!fig) return;
  const rows = data && Array.isArray(data.rows) ? data.rows : [];
  if (rows.length < 24) { fig.hidden = true; return; }
  const last = rows[rows.length - 1], yearAgo = rows[rows.length - 13];
  const peak = rows.reduce((a, b) => (b.real > a.real ? b : a), rows[0]);
  const fromPeak = Math.round(100 * (last.real / peak.real - 1)), yoy = Math.round(100 * (last.real / yearAgo.real - 1));
  const title = fromPeak <= -2
    ? `After inflation, the typical asking rent in Spokane is ${-fromPeak}% below its peak in ${monthName(peak.month)}`
    : yoy <= 0 ? `After inflation, the typical asking rent in Spokane is ${yoy ? `${-yoy}% lower than` : "no higher than"} a year ago`
      : `After inflation, the typical asking rent in Spokane is up ${yoy}% from a year ago`;
  const dek = `Typical rent asked for a home in the city of Spokane, each month, in ${monthName(data.base)} dollars`;
  const note = "The Zillow Observed Rent Index: the typical rent asked for homes listed that month, smoothed, adjusted for inflation with the Chained Consumer Price Index. Asking rents for new leases move faster than the rents tenants already pay (the chart above).";
  const source = "Sources: Zillow Observed Rent Index (ZORI); U.S. Bureau of Labor Statistics.";
  const yr = (m) => Number(m.slice(0, 4)) + (Number(m.slice(5, 7)) - 1) / 12;
  const years = [...new Set(rows.map((r) => r.month.slice(0, 4)))].filter((y) => rows.some((r) => r.month === `${y}-01`));
  const every = years.length > 8 ? 2 : 1;
  linesFigure("rentmonthly", {
    slug: "spokane-monthly-rent", title, dek, note, source, gap: 0.2,
    lines: [{ label: "Typical asking rent", color: () => INK, pts: rows.map((r) => ({ x: yr(r.month), y: r.real, tip: `${monthName(r.month)}: ${money(r.real)} in today’s dollars (${money(r.rent)} at the time)` })) }],
    ticks: years.filter((_y, i) => i % every === 0).map((y) => ({ x: Number(y), label: y })),
    yFmt: money,
    csv: { rows, columns: [{ label: "month", value: (r) => r.month }, { label: "typical_rent", value: (r) => r.rent }, { label: `typical_rent_${data.base}_dollars`, value: (r) => r.real }] },
  }, ["Month", `Rent (${monthName(data.base)} dollars)`], rows.filter((_r, i) => (rows.length - 1 - i) % 6 === 0).map((r) => [monthName(r.month), money(r.real)]));
}

const acsRows = (key) => ((BENEFITS && BENEFITS.acs) || []).filter((r) => r[key] != null);
const ACS_SOURCE = "Source: U.S. Census Bureau, American Community Survey 1-year estimates";
function yearTicks(rows) {
  const y0 = rows[0].year, y1 = rows[rows.length - 1].year;
  return rows.filter((r) => r.year === y0 || r.year === y1 || r.year % 5 === 0).map((r) => ({ x: r.year, label: String(r.year) }));
}
function missingYears(rows) {
  const out = [];
  for (let y = rows[0].year; y <= rows[rows.length - 1].year; y++) if (!rows.some((r) => r.year === y)) out.push(y);
  return out.length ? ` The Census released no standard one-year figures for ${out.join(" and ")}.` : "";
}

// Rent's share of income, and rental vacancy (more homes for rent, more choice).
function drawRenting() {
  const box = document.getElementById("renting");
  if (!box) return;
  const share = acsRows("rentShare"), vac = acsRows("vacancy");
  let any = false;
  if (share.length >= 5) {
    const last = share[share.length - 1], back = share.find((r) => r.year >= last.year - 3) || share[0];
    const moe = Math.max(last.rentShareMoe || 0, back.rentShareMoe || 0), diff = last.rentShare - back.rentShare;
    const title = Math.abs(diff) <= moe
      ? `The typical renter spends ${one(last.rentShare)}% of income on rent, about the same as in ${back.year}`
      : diff < 0 ? `Rent takes a smaller bite: ${one(last.rentShare)}% of the typical renter’s income, down from ${one(back.rentShare)}% in ${back.year}`
        : `Rent takes ${one(last.rentShare)}% of the typical renter’s income, up from ${one(back.rentShare)}% in ${back.year}`;
    linesFigure("rentshare", {
      slug: "rent-share-of-income", title, dek: "Median gross rent as a share of household income, renters in the city of Spokane",
      note: `Half of renters spend more than this share, half less. Rent includes utilities. Each year is a survey estimate with a margin of error of about ±${one(moe || 2.5)} points, so small changes may be noise.${missingYears(share)}`,
      source: `${ACS_SOURCE} (table B25071).`, gap: 1,
      lines: [{ label: "Rent’s share of income", color: () => INK, pts: share.map((r) => ({ x: r.year, y: r.rentShare, tip: `${r.year}: ${one(r.rentShare)}%${r.rentShareMoe != null ? ` (±${one(r.rentShareMoe)})` : ""}` })) }],
      ticks: yearTicks(share), yFmt: (v) => `${v}%`, endFmt: (v) => `${one(v)}%`,
      csv: { rows: share, columns: [{ label: "year", value: (r) => r.year }, { label: "rent_share_of_income_pct", value: (r) => r.rentShare }, { label: "margin_of_error", value: (r) => r.rentShareMoe ?? "" }] },
    }, ["Year", "Rent’s share of income"], share.map((r) => [String(r.year), `${one(r.rentShare)}%`]));
    any = true;
  }
  if (vac.length >= 5) {
    const last = vac[vac.length - 1], back = vac.find((r) => r.year >= last.year - 3) || vac[0];
    const moe = Math.max(last.vacancyMoe || 0, back.vacancyMoe || 0, 0.5), diff = last.vacancy - back.vacancy;
    const title = diff > moe
      ? `Renters have more to choose from: ${one(last.vacancy)}% of Spokane’s rental homes were open for rent in ${last.year}, up from ${one(back.vacancy)}% in ${back.year}`
      : Math.abs(diff) <= moe ? `${one(last.vacancy)}% of Spokane’s rental homes were open for rent in ${last.year}, about the same as in ${back.year}`
        : `${one(last.vacancy)}% of Spokane’s rental homes were open for rent in ${last.year}, against ${one(back.vacancy)}% in ${back.year}`;
    linesFigure("vacancy", {
      slug: "rental-vacancy-rate", title, dek: "Rental vacancy rate, city of Spokane. Higher means more choice for renters, and more pressure on landlords to hold rents down",
      note: `Homes empty and for rent, as a share of all rental homes (those rented, for rent, or rented but not yet moved into): the Census Bureau’s own measure. A survey estimate${last.vacancyMoe != null ? `, with a margin of error of about ±${one(last.vacancyMoe)} points in ${last.year}` : ""}: small changes may be noise.${missingYears(vac)}`,
      source: `${ACS_SOURCE} (data profile DP04).`, gap: 1,
      lines: [{ label: "Rental vacancy rate", color: () => CHART, pts: vac.map((r) => ({ x: r.year, y: r.vacancy, tip: `${r.year}: ${one(r.vacancy)}% of rental homes open for rent${r.vacancyMoe != null ? ` (±${one(r.vacancyMoe)})` : ""}` })) }],
      ticks: yearTicks(vac), yFmt: (v) => `${v}%`, endFmt: (v) => `${one(v)}%`, zero: true,
      csv: { rows: vac, columns: [{ label: "year", value: (r) => r.year }, { label: "rental_vacancy_rate_pct", value: (r) => r.vacancy }, { label: "margin_of_error", value: (r) => r.vacancyMoe ?? "" }] },
    }, ["Year", "Rental vacancy rate"], vac.map((r) => [String(r.year), `${one(r.vacancy)}%`]));
    any = true;
  }
  box.hidden = !any;
}

// Residents added since 2020, and the people the homes permitted since could hold.
function drawNeighbors() {
  const box = document.getElementById("neighbors"), nb = BENEFITS && BENEFITS.neighbors;
  if (!box) return;
  const rows = nb && Array.isArray(nb.rows) ? nb.rows : [];
  if (rows.length < 2) { box.hidden = true; return; }
  const last = rows[rows.length - 1], from = nb.from;
  const ratio = last.people > 0 ? last.room / last.people : 0;
  const title = ratio >= 1.5
    ? `Homes permitted since ${from + 1} have room for ${timesWords(ratio)} as many people as Spokane has added`
    : ratio >= 1.05 ? `Homes permitted since ${from + 1} have room for more people than Spokane has added: ${fmt(last.room)}, against ${fmt(last.people)}`
      : `Homes permitted since ${from + 1} have room for ${fmt(last.room)} people; Spokane added ${fmt(last.people)} residents`;
  const dek = `Running totals since ${from}: residents added (Census estimates, each July) and the people the homes permitted could hold at ${nb.hhSize} to a home, Spokane’s average`;
  const note = `Homes are those authorized by building permits from ${from + 1} through ${last.year}; most are built within two years. ` +
    `Room is homes times the city’s average household (${nb.hhSize} people in ${nb.hhSizeYear}). When homes outpace newcomers, there’s slack that eases rents.`;
  const lines = [
    { label: "Room in homes permitted", color: () => CHART, pts: rows.map((r) => ({ x: r.year, y: r.room, tip: `${r.year}: ${fmt(r.homes)} homes permitted since ${from + 1}, room for ${fmt(r.room)} people` })) },
    { label: "Residents added", color: () => OTHER, pts: rows.map((r) => ({ x: r.year, y: r.people, tip: `${r.year}: ${fmt(r.people)} more residents than in ${from}` })) },
  ];
  linesFigure("neighbors", {
    slug: "room-for-new-neighbors", title, dek, note, zero: true, gap: 1,
    source: `Sources: U.S. Census Bureau, Building Permits Survey, Population Estimates Program${nb.vintage ? ` (Vintage ${nb.vintage})` : ""} and American Community Survey (table B25010).`,
    lines, ticks: rows.map((r) => ({ x: r.year, label: String(r.year) })), yFmt: fmt,
    csv: { rows, columns: [{ label: "year", value: (r) => r.year }, { label: `homes_permitted_since_${from + 1}`, value: (r) => r.homes },
      { label: "room_for_people", value: (r) => r.room }, { label: `residents_added_since_${from}`, value: (r) => r.people }] },
  }, ["Year", "Room in homes permitted", "Residents added"], rows.map((r) => [String(r.year), fmt(r.room), fmt(r.people)]));
  box.hidden = false;
}

// New homes within a 10-minute walk of a frequent bus, a park, a grocery store
// and a school, against every home in the city (2020 Census blocks).
const NEEDS = [
  { key: "bus", label: "A frequent bus", near: (p) => Number.isFinite(p.transitMiles) && p.transitMiles <= 0.5 },
  { key: "park", label: "A park", near: (p) => (p.walk || {}).park > 0 },
  { key: "grocery", label: "A grocery store", near: (p) => (p.walk || {}).grocery > 0 },
  { key: "school", label: "A school", near: (p) => (p.walk || {}).school > 0 },
];
function needsCounts(list) {
  // The same homes as the density chart's "within half a mile" figure.
  const placed = list.filter((p) => Number.isFinite(p.transitMiles));
  const homes = sumUnits(placed);
  const shares = Object.fromEntries(NEEDS.map((n) => [n.key, homes ? sumUnits(placed.filter(n.near)) / homes : 0]));
  shares.all = homes ? sumUnits(placed.filter((p) => NEEDS.every((n) => n.near(p)))) / homes : 0;
  return { homes, projects: placed.filter((p) => units(p) > 0).length, shares };
}
function drawNeeds() {
  const fig = document.getElementById("chart-needs"), city = BENEFITS && BENEFITS.city;
  if (!fig) return;
  const c = needsCounts(projects);
  if (!c.homes || !city || !city.homes) { fig.hidden = true; return; }
  const cityShare = (k) => city[k] / city.homes;
  const rows = [...NEEDS, { key: "all", label: "All four" }].map((n) => ({ label: n.label, a: pct(c.shares[n.key]), b: pct(cityShare(n.key)),
    aText: `${pct(c.shares[n.key])}%`, bText: `${pct(cityShare(n.key))}%` }));
  const ahead = rows.filter((r) => r.a > r.b);
  const best = ahead.reduce((a, b) => (b.a - b.b > (a ? a.a - a.b : -1) ? b : a), null);
  const title = ahead.length >= 3 ? `New homes are closer to everyday needs than Spokane’s homes overall: ${rows[4].a}% are a short walk from all four, against ${rows[4].b}%`
    : best ? `New homes are more likely to be a short walk from ${best.label.toLowerCase()}: ${best.a}%, against ${best.b}% of Spokane’s homes`
      : `${rows[1].a}% of new homes are a short walk from a park, and ${rows[0].a}% from a frequent bus`;
  const dek = "Share of homes within a 10-minute walk (half a mile)";
  const note = `New homes: the ${fmt(c.homes)} homes in ${plural(c.projects, "project", "projects")} on the map with a home count${HIDE_STALLED ? `, leaving out ${Stages.phrase("Stalled")} projects` : ""}. ` +
    `Every home: the ${fmt(city.homes)} homes in the city in the ${city.census} Census, by block. Distances are straight lines from each project or block center; a park counts from its nearest edge. ` +
    "A frequent bus runs every 15 minutes or better, 10 a.m. to 2 p.m. on weekdays.";
  duoFigure("needs", {
    slug: "close-to-everyday-needs", title, dek, note, max: 100, keys: ["New homes", "Every home in Spokane"], rows,
    source: "Sources: Spokane Transit schedules; OpenStreetMap contributors; U.S. Census Bureau, 2020 Census blocks; City of Spokane permit records.",
    csv: { rows, columns: [{ label: "within_half_a_mile_of", value: (r) => r.label }, { label: "new_homes_pct", value: (r) => r.a }, { label: "every_home_pct", value: (r) => r.b }] },
  }, ["Within half a mile of", "New homes", "Every home in Spokane"], rows.map((r) => [r.label, r.aText, r.bText]));
}

// Finished projects: assessed value per acre before and after (County Assessor).
function landValueRows(list) {
  return list.filter((p) => p.status === "Complete" && p.acres > 0 && (p.parcels || []).length <= 1 && Array.isArray(p.values) && p.values.length >= 2)
    .map((p) => {
      const vals = [...p.values].sort((a, b) => a.year - b.year);
      const filed = Number(firstFiled(p).slice(0, 4)) || 0;
      const before = vals.filter((v) => v.year <= filed + 1).pop(), now = vals[vals.length - 1];
      return before && now.year > before.year && now.total > before.total * 1.5
        ? { p, label: p.name, homes: units(p), acres: p.acres, before: before.total, beforeYear: before.year, now: now.total, nowYear: now.year } : null;
    }).filter(Boolean);
}
function drawLandValue() {
  const box = document.getElementById("landvalue");
  if (!box) return;
  const list = landValueRows(projects).sort((a, b) => b.now / b.acres - a.now / a.acres);
  if (list.length < 3) { box.hidden = true; return; }
  const acres = list.reduce((s, r) => s + r.acres, 0), before = list.reduce((s, r) => s + r.before, 0), now = list.reduce((s, r) => s + r.now, 0);
  const ratio = now / before;
  const worth = ratio >= 1.5 ? `${timesWords(ratio)} what their land was before` : `${pct(ratio - 1)}% more than their land was before`;
  const title = `Finished projects are worth ${worth}: ${bigMoney(now / acres)} an acre, up from ${bigMoney(before / acres)}`;
  const shown = list.slice(0, 12);
  const rows = shown.map((r) => ({ label: r.label, sub: `${plural(r.homes, "home", "homes")} on ${r.acres} acres`, a: r.now / r.acres, b: r.before / r.acres,
    aText: bigMoney(r.now / r.acres), bText: bigMoney(r.before / r.acres) }));
  const note = `Assessed market value per acre of land, buildings included, for the ${plural(list.length, "finished project", "finished projects")} the Spokane County Assessor has valued both before and after building: its newest value against its last one from before the project was filed` +
    `${list.length > shown.length ? ` (the ${shown.length} most valuable per acre shown; the totals count all ${list.length})` : ""}. ` +
    "More value on the same land means a bigger tax base without new roads or pipes. Some new apartments pay reduced property tax for 8 to 20 years under the city’s Multifamily Tax Exemption.";
  duoFigure("landvalue", {
    slug: "value-per-acre", title, dek: "Assessed value per acre, before building and now", note, keys: ["Now", "Before"], rows, labelW: 360,
    source: "Sources: Spokane County Assessor; City of Spokane permit records.",
    csv: { rows: list, columns: [{ label: "project", value: (r) => r.label }, { label: "homes", value: (r) => r.homes }, { label: "acres", value: (r) => r.acres },
      { label: "value_before", value: (r) => r.before }, { label: "year_before", value: (r) => r.beforeYear }, { label: "value_now", value: (r) => r.now }, { label: "year_now", value: (r) => r.nowYear }] },
  }, ["Project", "Value per acre now", "Before"], rows.map((r) => [r.label, r.aText, r.bText]));
  box.hidden = false;
}

// The section's three numbers. Each says what it measures; one that has no
// data yet is left out.
function benefitStats() {
  const el = document.getElementById("benefit-stats");
  if (!el) return;
  const stat = (n, label) => `<div class="stat"><b>${n}</b><span>${label}</span></div>`;
  const out = [];
  const real = ((PEERS && PEERS.rent && PEERS.rent.rows) || []).filter((r) => r.real);
  const by = Object.fromEntries(real.map((r) => [r.year, r.real]));
  const y = real.length ? real[real.length - 1].year : 0;
  if (by[y] && by[y - 2] && by[y - 4]) {
    const now = Math.round(100 * (by[y] / by[y - 2] - 1)), before = Math.round(100 * (by[y - 2] / by[y - 4] - 1));
    out.push(stat(`${now > 0 ? "+" : ""}${now}%`, `change in rent after inflation, ${y - 2}–${String(y).slice(2)}, after ${before > 0 ? "+" : ""}${before}% in ${y - 4}–${String(y - 2).slice(2)} <small>(Census)</small>`));
  }
  const c = needsCounts(projects);
  if (c.homes) out.push(stat(`${pct(c.shares.bus)}%`, "of new homes are within half a mile of a frequent bus"));
  const nb = BENEFITS && BENEFITS.neighbors, last = nb && nb.rows && nb.rows[nb.rows.length - 1];
  const share = acsRows("rentShare");
  if (last && last.people > 0 && last.room > last.people) out.push(stat(fmt(last.room), `people could live in the homes permitted since ${nb.from + 1}; Spokane added ${fmt(last.people)} residents`));
  else if (share.length) out.push(stat(`${one(share[share.length - 1].rentShare)}%`, `of income goes to rent for the typical renter (${share[share.length - 1].year}) <small>(Census)</small>`));
  el.innerHTML = out.join("");
  el.hidden = !out.length;
}

async function benefitsSection() {
  if (!BENEFITS) await loadBenefits();
  drawRentMonthly();
  drawRenting();
  drawNeighbors();
  drawBenefitsFromProjects();
  dispatchEvent(new Event("scroll"));   // the contents list catches up with the charts that just arrived
}
// The parts that count projects, so the Stalled switch redraws them.
function drawBenefitsFromProjects() {
  drawNeeds();
  drawLandValue();
  benefitStats();
}

function peerDotsSvg(spec) {
  const labelW = 300, valueW = 90, trackW = SVG_W - 2 * PAD - labelW - valueW, rowH = 36;
  const X = (v) => PAD + labelW + (trackW * v) / spec.max;
  return frame(spec, (parts, y) => {
    const avg = `${spec.span} average`, lx = PAD + 20 + textWidth(avg, 17) + 26;
    parts.push(`<circle cx="${PAD + 6.5}" cy="${y - 5.5}" r="6.5" fill="${INK2}"/>`, t(PAD + 20, y, avg, { size: 17, fill: INK2 }));
    parts.push(`<line x1="${lx + 3}" x2="${lx + 3}" y1="${y - 14}" y2="${y + 2}" stroke="${INK}" stroke-width="2.5"/>`, t(lx + 14, y, String(spec.y1), { size: 17, fill: INK2 }));
    y += 36;
    for (let v = 0; v <= spec.max; v += spec.step) parts.push(t(X(v), y, String(v), { size: 15, fill: MUTED, anchor: "middle" }));
    y += 12;
    const top = y;
    spec.rows.forEach((r, i) => {
      const cy = y + rowH / 2, col = r.spokane ? CHART : r.outlier ? OTHER : INK2;
      parts.push(t(PAD, cy + 6, r.name, { size: 18, weight: r.spokane ? 700 : 400, fill: r.outlier ? MUTED : INK }));
      parts.push(`<line x1="${X(0)}" x2="${X(spec.max)}" y1="${cy}" y2="${cy}" stroke="${RULE}" stroke-width="1"/>`);
      if (r.latest != null) parts.push(`<line x1="${X(r.latest).toFixed(1)}" x2="${X(r.latest).toFixed(1)}" y1="${cy - 10}" y2="${cy + 10}" stroke="${INK}" stroke-width="2.5"/>`);
      parts.push(`<circle cx="${X(r.value).toFixed(1)}" cy="${cy}" r="${r.spokane ? 10 : 8}" fill="${col}"/>`);
      parts.push(t(SVG_W - PAD, cy + 6, one1(r.value), { size: 18, weight: r.spokane ? 700 : 400, anchor: "end" }));
      y += rowH;
    });
    for (let v = spec.step; v <= spec.max; v += spec.step) parts.unshift(`<line x1="${X(v)}" x2="${X(v)}" y1="${top}" y2="${y}" stroke="${RULE}" stroke-width="1" stroke-dasharray="2 4"/>`);
    return y;
  });
}

function peerTrendSvg(spec) {
  const cols = 3, gap = 36, pw = (SVG_W - 2 * PAD - gap * (cols - 1)) / cols, ph = 170, head = 30;
  return frame(spec, (parts, y) => {
    const top = y;
    spec.cities.forEach((c, i) => {
      const x0 = PAD + (i % cols) * (pw + gap), y0 = top + Math.floor(i / cols) * (ph + head + 40);
      const L = 34, B = 24, X = (yr) => x0 + L + ((pw - L) * (yr - spec.first)) / Math.max(1, spec.last - spec.first);
      const Y = (v) => y0 + head + (ph - B) * (1 - v / spec.max);
      const line = (tr) => tr.map((p, j) => `${j ? "L" : "M"}${X(p.year).toFixed(1)},${Y(p.v).toFixed(1)}`).join("");
      const lastV = (c.trend[c.trend.length - 1] || {}).v;
      parts.push(t(x0, y0 + 18, c.name, { size: 18, weight: c.spokane ? 700 : 600 }));
      parts.push(t(x0 + pw, y0 + 18, one1(lastV), { size: 18, weight: 700, anchor: "end" }));
      for (let v = spec.step; v <= spec.max; v += spec.step) {
        parts.push(`<line x1="${x0 + L}" x2="${x0 + pw}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" stroke="${RULE}" stroke-width="1"/>`);
        parts.push(t(x0 + L - 6, Y(v) + 5, String(v), { size: 13, fill: MUTED, anchor: "end" }));
      }
      parts.push(`<line x1="${x0 + L}" x2="${x0 + pw}" y1="${Y(0)}" y2="${Y(0)}" stroke="${INK}" stroke-width="1.5"/>`);
      parts.push(t(X(spec.first), Y(0) + 19, String(spec.first), { size: 13, fill: MUTED }));
      parts.push(t(X(spec.last), Y(0) + 19, String(spec.last), { size: 13, fill: MUTED, anchor: "end" }));
      if (!c.spokane) parts.push(`<path d="${line(spec.spTrend)}" fill="none" stroke="${OTHER}" stroke-width="2"/>`);
      parts.push(`<path d="${line(c.trend)}" fill="none" stroke="${c.spokane ? CHART : INK2}" stroke-width="3"/>`);
    });
    return top + Math.ceil(spec.cities.length / cols) * (ph + head + 40) - 30;
  });
}

function peerMixSvg(spec) {
  const labelW = 300, barW = SVG_W - 2 * PAD - labelW, rowH = 34;
  return frame(spec, (parts, y) => {
    y = legendRow(parts, y, PEER_MIX.map((m) => ({ label: m.label, color: m.svg(), square: true }))) + 14;
    spec.rows.forEach((r) => {
      parts.push(t(PAD, y + 20, r.name, { size: 18, weight: r.spokane ? 700 : 400 }));
      let x = PAD + labelW;
      r.parts.forEach((s, i) => {
        if (!s) return;
        const w = barW * s;
        parts.push(`<rect x="${x.toFixed(1)}" y="${y + 2}" width="${Math.max(1, w - 2).toFixed(1)}" height="26" fill="${PEER_MIX[i].svg()}"/>`);
        if (s >= 0.09) parts.push(t(x + 8, y + 21, `${Math.round(100 * s)}%`, { size: 15, weight: 700, fill: PEER_MIX[i].inkSvg() }));
        x += w;
      });
      y += rowH + 8;
    });
    return y;
  });
}

// --------------------------------------------------------------------------
// CSV download, built in the browser from the same data.

// Houses and ADUs built one at a time (issue 123), from houses.json.
async function downloadHomesCsv() {
  try {
    const data = await fetch("houses.json", { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))));
    const rows = data.homes || [];
    const csv = Share.toCsv(rows, [
      { label: "permit", value: (h) => h.id }, { label: "kind", value: (h) => (h.kind === "adu" ? "ADU" : "House") },
      { label: "stage", value: (h) => h.stage }, { label: "address", value: (h) => h.address },
      { label: "neighborhood_council", value: (h) => h.hood }, { label: "council_district", value: (h) => h.district ?? "" },
      { label: "subdivision", value: (h) => h.subdivision || "" }, { label: "fire_rebuild", value: (h) => (h.rebuild ? "yes" : "") },
      { label: "filed", value: (h) => h.filed }, { label: "latitude", value: (h) => h.lat }, { label: "longitude", value: (h) => h.lng },
      { label: "permit_url", value: (h) => h.url }]);
    const name = Share.filename([], "csv", builtAt || new Date()).replace(/\.csv$/, "-houses-and-adus.csv");
    Share.downloadText(csv, name, "text/csv");
    Share.toast(`Downloaded ${rows.length} houses and ADUs`);
  } catch (error) {
    Share.toast("Couldn’t load the houses and ADUs. Try again in a minute.");
  }
}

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
// What can be pointed at, and what a tap pins (density dots are links already).
const PIN = ".bars__seg, .flow__seg, .scatter__dot, .waffle__cell, [data-tip]";
const HOT = `${PIN}, .strip__dot`;
const NAV = "[data-chart][tabindex]";
// A waffle square stands for its whole block: same group, same stage.
const blockOf = (cell) => [...cell.closest("[data-chart]").querySelectorAll(`.waffle__cell[data-row="${cell.dataset.row}"][data-s="${cell.dataset.s}"]`)];
const sameSpot = (a, b) => a === b || (!!a && !!b && a.classList.contains("waffle__cell") && blockOf(a).includes(b));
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
    help.textContent = "Use the arrow keys to step through the chart. Enter opens the selected projects; Escape closes the details.";
    document.body.appendChild(help);
    // Charts drawn as plain HTML (columns, split bars, peer dots) become one tab
    // stop each, whenever they're drawn or redrawn: the arrow keys step through
    // what has a card, in reading order.
    const arm = () => document.querySelectorAll("figure.chart").forEach((fig) => {
      if (fig.querySelector(NAV)) return;
      const tips = [...fig.querySelectorAll("[data-tip]")];
      if (!tips.length) return fig.matches(NAV) && fig.removeAttribute("tabindex");
      tips.forEach((t, i) => { t.dataset.k = i; });
      Object.assign(fig.dataset, { chart: fig.id.replace(/^chart-/, "") });
      fig.tabIndex = 0;
      fig.setAttribute("role", "group");
      fig.setAttribute("aria-label", fig.querySelector(".chart__title")?.textContent || "Chart");
      fig.setAttribute("aria-describedby", "bars-help");
    });
    let queued = false;
    new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; arm(); }); } })
      .observe(document.querySelector("main") || document.body, { childList: true, subtree: true });
    arm();

    document.addEventListener("pointerover", (e) => {
      const t = e.target.closest(HOT);
      // Not while a menu is open (share.js adds .menu only then): the card sits
      // above menus, and a pointer on it kept it open over the menu's items.
      if (!t || e.pointerType !== "mouse" || this.pinned || document.querySelector(".menu")) return;
      clearTimeout(this.timer);
      if (!sameSpot(t, this.anchor) || this.el.hidden) this.show(t, { x: e.clientX });
    });
    document.addEventListener("pointerout", (e) => {
      if (e.pointerType !== "mouse" || this.pinned || !e.target.closest(HOT)) return;
      if (e.relatedTarget && (this.el.contains(e.relatedTarget) || sameSpot(e.relatedTarget.closest?.(HOT), this.anchor))) return;
      this.later();
    });
    this.el.addEventListener("pointerenter", () => clearTimeout(this.timer));
    this.el.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse" && !this.pinned) this.later(); });

    document.addEventListener("click", (e) => {
      if (e.target.closest(".chartcard__close")) { this.hide(true); return; }
      if (e.target.closest(".chart__tools")) { this.hide(true); return; }   // its menu opens; the card makes way
      const seg = e.target.closest(PIN);
      // A tap pins the card; a second tap on the same thing closes it.
      if (seg) { if (this.pinned && sameSpot(seg, this.anchor)) this.hide(true); else this.show(seg, { x: e.clientX, pin: true }); return; }
      if (this.pinned && !this.el.contains(e.target)) this.hide();
      const ctl = e.target.closest("[data-ctl]");
      if (ctl) setView(ctl.dataset.ctl, ctl.dataset.value);
      const key = e.target.closest(".legend__btn");
      if (key) { this.highlight = this.highlight === +key.dataset.s ? null : +key.dataset.s; this.preview = null; this.applyHighlight(); }
      const count = e.target.closest("[data-count]");
      if (count) setCount(count.dataset.count);
      if (e.target.closest("[data-stalled]")) setStalled(!HIDE_STALLED);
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
        const back = this.anchor && this.anchor.closest(NAV);
        this.hide(true);
        if (back && this.el.contains(document.activeElement)) back.focus();
        return;
      }
      const box = e.target.matches && e.target.matches(NAV) ? e.target : null;
      if (box) this.step(box, e);
    });
    document.addEventListener("focusout", (e) => {
      if (!e.target.matches || !e.target.matches(NAV)) return;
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

  // Arrow keys within one chart: up and down between bars, left and right
  // along one. Other charts step through their stops (data-k) in order.
  step(box, e) {
    const keys = ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "Enter"];
    if (!keys.includes(e.key)) return;
    if (!box.querySelector(".bars__seg")) return this.stepStops(box, e);
    const bars = box;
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

  stepStops(box, e) {
    const stops = [...box.querySelectorAll("[data-k]")].sort((a, b) => a.dataset.k - b.dataset.k);
    if (!stops.length) return;
    // With no card open, start from the first stop, not where the mouse last was.
    const cur = this.el.hidden ? null : stops.find((s) => sameSpot(s, this.anchor)) || null;
    if (e.key === "Enter") {
      if (cur && this.href) { e.preventDefault(); location.href = this.href; }
      return;
    }
    e.preventDefault();
    const i = cur ? stops.indexOf(cur) : -1;
    const next = e.key === "Home" ? stops[0] : e.key === "End" ? stops[stops.length - 1] : !cur ? stops[0]
      : stops[Math.max(0, Math.min(stops.length - 1, i + (e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : -1)))];
    this.show(next, { kb: true });
  },

  // The box the card describes: a waffle square's whole block.
  rect(a) {
    if (!a.classList.contains("waffle__cell")) return a.getBoundingClientRect();
    const rs = blockOf(a).map((c) => c.getBoundingClientRect());
    const l = Math.min(...rs.map((r) => r.left)), tp = Math.min(...rs.map((r) => r.top));
    const rt = Math.max(...rs.map((r) => r.right)), b = Math.max(...rs.map((r) => r.bottom));
    return { left: l, top: tp, right: rt, bottom: b, width: rt - l, height: b - tp };
  },

  show(target, { x = null, pin = false, kb = false } = {}) {
    const html = target.matches("[data-tip]") ? this.tipHtml(target) : target.matches(".strip__dot, .scatter__dot") ? this.dotHtml(target) : this.segHtml(target);
    if (!html) return;
    this.clearOn();
    (target.classList.contains("waffle__cell") ? blockOf(target) : [target]).forEach((el) => el.classList.add("is-on"));
    target.closest("[data-chart]")?.classList.add("has-on");
    if (target.matches(".lc__hit")) this.cross(target);
    this.anchor = target;
    this.pinned = pin;
    const r = this.rect(target);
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
    this.clearOn();
    if (clear) this.anchor = null;
  },

  clearOn() {
    document.querySelectorAll(".chart .is-on").forEach((s) => s.classList.remove("is-on"));
    document.querySelectorAll(".chart .has-on").forEach((s) => s.classList.remove("has-on"));
    document.querySelectorAll(".lc__rings").forEach((g) => { g.innerHTML = ""; });
  },

  // A line chart's hairline and rings at the point in time the card describes.
  cross(hit) {
    // Peer cities over time: the same year in every panel.
    const trend = hit.closest(".trend");
    if (trend) {
      trend.querySelectorAll(`.lc__hit[data-cx="${hit.dataset.cx}"]`).forEach((h) => this.ring(h));
      trend.classList.add("has-on");
    } else this.ring(hit);
  },
  ring(hit) {
    const g = hit.parentNode, x = hit.dataset.cx;
    const line = g.querySelector(".lc__cross");
    line.setAttribute("x1", x);
    line.setAttribute("x2", x);
    g.classList.add("is-on");
    g.querySelector(".lc__rings").innerHTML = (hit.dataset.rings || "").split(",").filter(Boolean).map((r) => {
      const [y, ...c] = r.split(" ");
      return `<circle cx="${x}" cy="${y}" r="4.5" fill="${esc(c.join(" "))}" stroke="${PAPER}" stroke-width="2"/>`;
    }).join("");
  },

  // A line chart's card: the date, then each line's number by its color.
  tipHtml(hit) {
    let tip;
    try { tip = JSON.parse(hit.dataset.tip); } catch (error) { return ""; }
    this.href = "";
    const dots = tip.r.some(([c]) => c);   // with no color dots, plain lines need no indent
    return `${tip.h ? `<p class="chartcard__head">${esc(tip.h)}</p>` : ""}${tip.r.map(([c, text]) =>
      c ? `<p class="chartcard__stage chartcard__row"><i style="background:${esc(c)}"></i>${esc(text)}</p>`
        : `<p class="chartcard__sub${dots ? "" : " chartcard__sub--flush"}">${esc(text)}</p>`).join("")}`;
  },

  // Above what it describes (below if there's no room), never on top of it;
  // pinned on a phone, a sheet along the bottom of the screen.
  place() {
    const el = this.el, a = this.anchor;
    if (!a || !a.isConnected) return this.hide(true);
    const sheet = this.pinned && sheetMode();
    el.classList.toggle("is-sheet", sheet);
    if (sheet) { el.style.left = ""; el.style.top = ""; return; }
    const r = this.rect(a);
    const w = el.offsetWidth, h = el.offsetHeight;
    // A line chart's card sits beside the hairline, level with the top of the plot.
    if (a.matches(".lc__hit")) {
      const x = r.left + r.width / 2;
      const left = x + 14 + w <= innerWidth - 8 ? x + 14 : Math.max(8, x - 14 - w);
      el.style.left = `${Math.round(left)}px`;
      el.style.top = `${Math.round(Math.max(8, Math.min(r.top, innerHeight - h - 8)))}px`;
      return;
    }
    const cx = this.offsetX === null ? r.left + r.width / 2 : r.left + Math.min(Math.max(this.offsetX, 0), r.width);
    const left = Math.max(8, Math.min(cx - w / 2, innerWidth - w - 8));
    let top = r.top - h - 10;
    if (top < 8) top = r.bottom + 10;
    el.style.left = `${Math.round(left)}px`;
    el.style.top = `${Math.round(top)}px`;
  },

  segHtml(seg) {
    const bars = seg.closest("[data-chart]");
    const spec = bars && CHARTS[bars.dataset.chart];
    const row = spec && spec.rows && spec.rows[+seg.dataset.row];
    const stage = stageSegs()[+seg.dataset.s];
    if (!row || !stage) return "";
    const m = spec.measure || sumUnits;
    // A flow piece names its step: two pieces are Stalled (issue 194).
    const step = seg.dataset.f ? FLOW.find((f) => f.key === seg.dataset.f) : null;
    const items = row.items.filter((p) => (step ? step.test(p) : stage.test(p)));
    const stageText = step ? step.label : stage.label;
    const dot = stage.color;
    const homes = sumUnits(items), unknown = items.filter((p) => !(p.units > 0)).length;
    const share = Math.round((100 * m(items)) / Math.max(1, m(row.items)));
    const big = items.filter((p) => p.units > 0).sort((a, b) => b.units - a.units || a.name.localeCompare(b.name));
    const single = items.length === 1 ? items[0] : null;
    const count = `<b>${plural(homes, "home", "homes")}</b> in ${plural(items.length, "project", "projects")}${unknown ? ` (${fmt(unknown)} without a home count)` : ""}`;
    const shareLine = row.items.length > items.length ? ` · ${share}% of ${spec.shareOf ? spec.shareOf(row) : `the ${spec.unit} in this bar`}` : "";
    const largest = !single && big.length
      ? `<p class="chartcard__top">Largest: ${big.slice(0, 3).map((p) => `<a href="p/${encodeURIComponent(p.id)}/">${esc(p.name)}</a> (${fmt(p.units)})`).join(", ")}${big.length > 3 ? "…" : ""}</p>` : "";
    this.href = single ? `p/${encodeURIComponent(single.id)}/`
      : row.map !== undefined ? `./?${[row.map, `stage=${stageSlug(stage.name)}`].filter(Boolean).join("&")}` : "";
    const more = single ? `<a class="chartcard__more" href="${esc(this.href)}">${esc(single.name)}: project page →</a>`
      : this.href ? `<a class="chartcard__more" href="${esc(this.href)}">See these on the map →</a>` : "";
    // A bar that is all one stage (the stage chart) doesn't need it named twice.
    // The flow chart's one bar has no name: the stage is the heading.
    const whole = items.length === row.items.length;
    const head = single && row.items.length === 1 ? "" : whole || !row.label
      ? `<p class="chartcard__head chartcard__stage"><i style="background:${dot}"></i>${esc(row.label || stageText)}</p>`
      : `<p class="chartcard__head">${esc(row.label)}</p>`;
    return `${head}${(whole || !row.label) && head ? "" : `<p class="chartcard__stage"><i style="background:${dot}"></i>${esc(stageText)}</p>`}
      <p class="chartcard__n">${count}${shareLine}</p>${largest}${more}`;
  },

  dotHtml(dot) {
    const p = projects.find((x) => x.id === dot.dataset.id);
    if (!p) return "";
    this.href = `p/${encodeURIComponent(p.id)}/`;
    const hpa = hpaRound(p.homesPerAcre);
    // Scatter dots aren't links themselves, so their card carries one.
    const scatter = dot.classList.contains("scatter__dot");
    const transit = scatter && Number.isFinite(p.transitMiles)
      ? `<p class="chartcard__top">${esc(milesText(p.transitMiles).replace(/^u/, "U"))} to a frequent bus stop${p.transitStop ? ` (${esc(p.transitStop)})` : ""}</p>` : "";
    return `<p class="chartcard__head">${esc(p.name)}</p>
      <p class="chartcard__stage"><i style="background:${(stageSegs()[segOf(p)] || {}).color || colorOf(p.status)}"></i>${esc(Stages.of(p))}</p>
      <p class="chartcard__n"><b>${fmt(hpa)} homes per acre</b> · ${plural(p.units, "home", "homes")} on ${fmt(p.acres)} acres</p>${transit}
      ${scatter ? `<a class="chartcard__more" href="${esc(this.href)}">Project page →</a>` : ""}`;
  },

  applyHighlight() {
    const on = this.preview !== null ? this.preview : this.highlight;
    document.querySelectorAll(".chart [data-s]").forEach((el) =>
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
  if (ctl === "peer") {   // Per household | Per resident (issue #8)
    if (!PEER_UNITS[value] || value === PEER_BY) return;
    PEER_BY = value;
    drawPeers();
    document.querySelector(`[data-ctl="peer"][data-value="${value}"]`)?.focus();
    return;
  }
  if (ctl === "place") VIEW.place = value;
  else if (ctl === "tract") VIEW.tract = value;
  else if (ctl === "hood") VIEW.hood = value;
  else if (ctl === "hoodAll") VIEW.hoodAll = value === "all";
  else if (ctl === "top") VIEW.top = +value;
  else if (ctl === "zone") VIEW.zone = value;
  else return;
  const id = ctl === "hoodAll" || ctl === "place" ? "hood" : ctl === "tract" ? "tracts" : ctl;
  const fig = document.getElementById(`chart-${id}`);
  const before = new Map([...fig.querySelectorAll(".bars__row[data-key]")].map((r) => [r.dataset.key, r.getBoundingClientRect().top]));
  const drawn = ({ hood: drawHood, top: drawTop, zone: drawZone, tracts: designationCharts })[id]();
  (Array.isArray(drawn) ? drawn : [id]).forEach(chartTools);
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
  keepPlace(draw);
  document.querySelector(`[data-count="${COUNT}"]`)?.focus();
}

// Redrawing changes the charts' heights; keep the first heading or chart below
// the pinned key where it was, so a switch doesn't move the reader's place.
function keepPlace(redraw) {
  const key = document.querySelector(".chartkey");
  const below = key ? key.getBoundingClientRect().bottom : 0;
  const anchor = [...document.querySelectorAll("main .section__hed, main .section__sub, main .chart")]
    .find((el) => el.getClientRects().length && el.getBoundingClientRect().top >= below);
  const was = anchor ? anchor.getBoundingClientRect().top : 0;
  redraw();
  const moved = anchor && anchor.isConnected ? anchor.getBoundingClientRect().top - was : 0;
  if (Math.abs(moved) > 1) scrollTo({ top: scrollY + moved, behavior: "instant" });
}

// Hide stalled, for the whole page; kept in the address (?stalled=hide).
function setStalled(hide) {
  HIDE_STALLED = hide;
  applyStalled();
  // A highlighted stalled key has nothing left to pick out.
  const seg = stageSegs()[Card.highlight];
  if (hide && seg && seg.key) Card.highlight = null;
  const url = new URL(location.href);
  if (hide) url.searchParams.set("stalled", "hide");
  else url.searchParams.delete("stalled");
  history.replaceState(history.state, "", `${url.pathname}${url.search}${url.hash}`);
  keepPlace(draw);
}

function syncStalledSwitch() {
  const b = document.querySelector("[data-stalled]");
  if (!b) return;
  b.setAttribute("aria-pressed", String(HIDE_STALLED));
  b.querySelector("span").textContent = `Hide ${Stages.phrase("Stalled")}`;
  b.hidden = !ALL.some((p) => p.status === "Stalled");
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

// The notes editor loads only where Anthony has signed in at /admin/.
function loadNotesEditor() {
  let on = false;
  try { on = localStorage.getItem("sip-editor") === "1"; } catch { /* storage blocked */ }
  if (!on) return;
  window.ChartNotes = {
    all: () => NOTES, set: (list) => { NOTES = list; }, kinds: NOTE_KINDS,
    kindOf: (id) => CHARTS[id] && CHARTS[id].kind,
    redraw: (id) => (CHARTS[id] && CHARTS[id].kind === "line" ? historyLine() : paintNotes(id)),
  };
  // The text editor: headlines, subheads and notes, rewritten in place.
  window.PageText = {
    page: "stats",
    mine: (id) => TEXT[id] || {}, auto: (id) => AUTO[id] || {},
    set: (stats) => { TEXT = stats || {}; },
    apply: applyText,
  };
  const t = document.createElement("script");
  t.src = "text-editor.js";
  document.head.append(t);
  const s = document.createElement("script");
  s.src = "chart-notes-editor.js";
  s.onload = () => Object.keys(CHARTS).forEach((id) => {
    const p = document.querySelector(`#chart-${id} > .chart__tools`);
    if (p && NOTE_KINDS.includes(CHARTS[id].kind)) window.ChartNotesEditor.tools(id, p);
  });
  document.head.append(s);
}

async function start() {
  try {
    const layersReady = loadLayerFacts();
    const notesReady = loadNotes();
    const textReady = loadText();
    loadNotesEditor();
    const response = await fetch("projects.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`projects.json returned HTTP ${response.status}`);
    const payload = await response.json();
    await layersReady;
    if (Array.isArray(payload.stages) && payload.stages.length) STAGES = payload.stages;
    readColors();   // the brand's colors for this theme, over the data's (light) ones
    ALL = payload.projects || [];
    applyStalled();
    TOTALS = (payload.totals && payload.totals.city) || null;
    TOTALS_ALL = payload.totals || null;
    builtAt = payload.builtAt ? new Date(payload.builtAt) : new Date();
    sourceDates = payload.sourceDates || {};
    await notesReady;
    await textReady;
    Card.init();
    draw();
    historyLine();
    cohortChart();
    reformSection();
    targetSection();
    forecastSection();
    peerSection().then(benefitsSection);
    document.getElementById("download").addEventListener("click", downloadCsv);
    document.getElementById("download-homes")?.addEventListener("click", downloadHomesCsv);
    pinChartKey();
    contents();
    document.documentElement.classList.remove("vt-wait");   // the crossfade can go (theme-boot)
    // Light/dark switch: redraw in the new colors.
    document.addEventListener("themechange", () => { readColors(); draw(); historyLine(); cohortChart(); reformSection(); targetSection(); peerSection().then(benefitsSection); });
  } catch (error) {
    document.getElementById("dek").textContent = `Could not load the project data. ${error.message}`;
    console.error(error);
    document.documentElement.classList.remove("vt-wait");
  }
}

// The key and the Homes | Projects switch stay on screen once the reader
// scrolls past them (issue 110). A marker just above the key says when it has
// stuck, so the stuck bar can drop its hint and take a rule.
function pinChartKey() {
  const key = document.querySelector(".chartkey"), pin = document.querySelector(".chartkey-pin");
  if (!key || !pin || !("IntersectionObserver" in window)) return;
  // On phones the top bar stays on screen too (issue 116) and the key sticks under it.
  const top = () => (getComputedStyle(key).position === "sticky" ? parseFloat(getComputedStyle(key).top) || 0 : 0);
  let io = null;
  // Stuck, the key is shorter (no hint). It keeps the room it had as a bottom
  // margin, so the charts below don't jump up: that jump moved the page back
  // past the marker, which unstuck the key, which pushed the charts down
  // again, over and over, for a reader who stopped just past the key (Dec. 2026).
  const setStuck = (on) => {
    on = on && !key.closest(".toc");   // in the sidebar, the key doesn't pin
    if (on === key.classList.contains("is-stuck")) return;
    const before = key.offsetHeight;
    key.classList.toggle("is-stuck", on);
    // The margin merges with the next block's top margin, so it carries that too.
    const next = key.nextElementSibling ? parseFloat(getComputedStyle(key.nextElementSibling).marginTop) || 0 : 0;
    key.style.marginBottom = on ? `${Math.max(0, before - key.offsetHeight) + next}px` : "";
  };
  const watch = () => {
    const t = Math.round(top());
    if (io) io.disconnect();
    io = new IntersectionObserver(([e]) => setStuck(!e.isIntersecting && e.boundingClientRect.top < t),
      { rootMargin: `-${t}px 0px 0px 0px` });
    io.observe(pin);
  };
  watch();
  document.addEventListener("topbarchange", watch);   // theme.js
}

// The contents (Dec 2026; toc.js). Wide screens: the stage key moves into the
// sidebar. Narrower: the pinned key's top row names the section ("3/6
// Location") and opens the list.
function contents() {
  const key = document.querySelector(".chartkey");
  if (!key || !window.Toc) return;
  Toc.init({
    under: key, carry: key, home: document.querySelector(".chartkey-pin"), slot: document.querySelector(".toc__key"),
    beforeCarry: () => { key.classList.remove("is-stuck"); key.style.marginBottom = ""; },
    shown: (el) => !!el && el.childElementCount > 0 && !el.closest("[hidden]"),   // charts not drawn leave the list
  });
  setTimeout(Toc.update, 1500);   // the target, peer and rent charts arrive later
}

start();
