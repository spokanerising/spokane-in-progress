// Spokane in Progress — map, list, filters, detail panel.
// Reads projects.json, which build.py generates from your sheet.

// Colors come from brand.css, which tools/make_brand.py writes from
// brand/brand.json. Nothing in this file names a color itself. They're read
// again when the page switches between light and dark (theme.js, #97).
// readBrand(true): the light colors, whatever the page shows, for saved images.
function readBrand(light = false) {
  const css = getComputedStyle(light && window.Theme ? lightProbe() : document.documentElement);
  const get = (name) => css.getPropertyValue(`--${name}`).trim();
  const names = ["ink", "ink-2", "muted", "paper", "link", "surface", "map-bg", "other"];
  const out = {};
  names.forEach((n) => { out[n] = get(n); });
  out.stages = [0, 1, 2, 3, 4, 5].map((i) => get(`stage-${i}`));
  out.accent = get("accent");
  out.logoSrc = get("logo-src").replace(/^["']|["']$/g, "");
  out["map-land"] = get("map-land");
  return out;
}
let BRAND = readBrand();
// A hidden element in light colors (brand.css's .theme-light), kept for reads.
let probe = null;
function lightProbe() {
  if (!probe) {
    probe = document.createElement("div");
    probe.className = "theme-light";
    probe.hidden = true;
    document.body.appendChild(probe);
  }
  return probe;
}

// The Spokane Rising logo, loaded once for the saved map image.
const LOGO = new Image();
if (BRAND.logoSrc) LOGO.src = BRAND.logoSrc;

// A brand color at some opacity, for canvas and map paints.
function withAlpha(hex, alpha) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

// Stages travel with the data (projects.json, from brand/brand.json via
// build.py), so this list is only a fallback for when the data fails to load.
const STAGE_NAMES = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete", "Stalled"];
// Each stage's .color is the current hex (for the map and drawn images); .css
// is its brand.css variable, for HTML, so pages follow light and dark by themselves.
const withStageColors = (list) => list.map((s, i) => ({ ...s, color: BRAND.stages[i] || s.color, css: `var(--stage-${i})` }));
let STAGES = withStageColors(STAGE_NAMES.map((name) => ({ name })));

// Roughly the City of Spokane limits. The map opens here.
const CITY_BOUNDS = [[-117.545, 47.598], [-117.300, 47.748]];

// Aerial imagery for the satellite view. Esri's World Imagery needs no key or
// account and covers Spokane to z19. The attribution is required and rides on
// the source, so MapLibre shows it whenever the layer is drawn.
const SATELLITE_TILES =
  "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const SATELLITE_CREDIT =
  'Imagery &copy; <a href="https://www.esri.com/" target="_blank" rel="noopener">Esri</a>, Maxar, Earthstar Geographics';

const stageOf = (status) => STAGES.find((s) => s.name === status) || STAGES[STAGES.length - 1];
const colorOf = (status) => stageOf(status).color;
const stageCss = (status) => stageOf(status).css;
// Issue 194: a project stalled while under exploration is the exploration
// gold, fading; stalled after applying keeps the Stalled gray.
const fading = (p) => p && p.status === "Stalled" && p.stalledFrom === "Pre-Application";
const projectColor = (p) => (fading(p) ? LAYER_COLOR["stalled-explore"] : colorOf(p.status));
const projectCss = (p) => (fading(p) ? "var(--stalled-explore)" : stageCss(p.status));
// A stage's color on the map, by name.
const stageColorExpr = () =>
  ["case", ["==", ["get", "stalledFrom"], "Pre-Application"], LAYER_COLOR["stalled-explore"],
    ["match", ["get", "status"], ...STAGES.flatMap((s) => [s.name, s.color]), STAGES[STAGES.length - 1].color]];
const indexOf = (status) => STAGES.findIndex((s) => s.name === status);

// Building types, in the order the filter lists them. These names come from
// housing_types.py, which assigns them during the build.
const MIDDLE_TYPES = ["Duplex", "Triplex or fourplex", "Fiveplex or sixplex", "Townhomes", "Cottage housing", "Short plat"];
const OTHER_TYPES = ["Apartments", "House + ADU", "ADU", "Conversion or addition", "Senior & group living"];
const UNKNOWN_TYPE = "Not yet known";
const ALL_TYPES = [...MIDDLE_TYPES, ...OTHER_TYPES, UNKNOWN_TYPE];

const typeOf = (p) => p.buildingType || UNKNOWN_TYPE;
const councilOf = (p) => p.neighborhoodCouncil ?? "";
const slug = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

// Project size, by every home in the project.
const SIZES = [
  // A short plat that keeps its old house can add a single new home (issue 123).
  { key: "1", label: "1 new home", test: (u) => u === 1 },
  { key: "2-4", label: "2–4 homes", test: (u) => u >= 2 && u <= 4 },
  { key: "5-19", label: "5–19 homes", test: (u) => u >= 5 && u <= 19 },
  { key: "20-99", label: "20–99 homes", test: (u) => u >= 20 && u <= 99 },
  { key: "100", label: "100 or more homes", test: (u) => u >= 100 },
  { key: "unknown", label: "Size not reported", test: (u) => !(u > 0) },
];

// ---- dates ----------------------------------------------------------------

const DAY = 24 * 60 * 60 * 1000;
const isoToTime = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) : null;
};

// The earliest city record for the project (a pre-development meeting counts).
function firstFiled(p) {
  const dates = (p.permits || []).map((x) => x.opened).filter(Boolean).sort();
  return dates.length ? dates[0] : "";
}

// Ages are measured from the day the data was built, not today, so the
// filter means the same thing however long a page sits open.
function ageInDays(iso) {
  const t = isoToTime(iso);
  if (t === null) return null;
  const ref = state.builtAt ? state.builtAt.getTime() : Date.now();
  return Math.max(0, Math.floor((ref - t) / DAY));
}

// Age buckets that don't overlap, so ticking two of them never double-counts.
const ageOptions = (dateOf, buckets) =>
  buckets.map(([key, label, lo, hi]) => ({
    key,
    label,
    test: key === "unknown"
      ? (p) => ageInDays(dateOf(p)) === null
      : (p) => { const a = ageInDays(dateOf(p)); return a !== null && a >= lo && a <= hi; },
  }));

// ---- the filters -----------------------------------------------------------
//
// Every filter is a checklist. Each option has a key (used in the address
// bar) and a test. All options ticked means the filter is off; within one
// filter, options combine with OR; different filters combine with AND.
// Options that depend on the data (neighborhoods, zones) are filled in by
// setUpFilters() once projects.json has loaded.

const FILTERS = {
  stage: {
    param: "stage",
    // Stalled is two chips, one per color, the same split as the stage bar's
    // key (issue 194): stalled while exploring (fading gold) and stalled after
    // applying (gray). Old ?stage=stalled links tick both.
    options: () => STAGES.flatMap((s) => (s.name !== "Stalled"
      ? [{ key: slug(s.name), label: stageName(s.name), css: s.css, test: (p) => p.status === s.name }]
      : Stages.stalled.map((k) => ({ key: k.key, label: k.label, css: k.css,
        test: (p) => p.status === "Stalled" && stalledFromOf(p) === k.from })))),
    legacy: (values) => (values.includes("stalled")
      ? [...values.filter((v) => v !== "stalled"), "stalled-exploring", "stalled-applied"] : null),
  },
  type: {
    param: "type",
    noun: "types",
    groups: [
      { key: "middle", label: "Middle housing" },
      { key: "other", label: "Other housing" },
    ],
    options: () =>
      ALL_TYPES.map((t) => ({
        key: slug(t),
        label: t === UNKNOWN_TYPE ? "Type not yet known" : t,
        short: t === UNKNOWN_TYPE ? "Type unknown" : t,
        group: MIDDLE_TYPES.includes(t) ? "middle" : OTHER_TYPES.includes(t) ? "other" : null,
        test: (p) => typeOf(p) === t,
      })),
    // ?type=middle is how the site has always written "just middle housing".
    legacy: (values) => (values.includes("middle") ? MIDDLE_TYPES.map(slug) : null),
  },
  size: {
    param: "size",
    noun: "sizes",
    // "1 new home" only when some project has one (issue 123).
    options: () => SIZES.filter((s) => s.key !== "1" || state.projects.some((p) => p.units === 1))
      .map((s) => ({ key: s.key, label: s.label, test: (p) => s.test(p.units) })),
  },
  filed: {
    param: "filed",
    noun: "date ranges",
    short: "Filed",
    options: () =>
      ageOptions(firstFiled, [
        ["30", "In the past 30 days", 0, 30],
        ["90", "1 to 3 months ago", 31, 91],
        ["365", "3 to 12 months ago", 92, 365],
        ["730", "1 to 2 years ago", 366, 730],
        ["old", "More than 2 years ago", 731, Infinity],
        ["unknown", "Filing date not known"],
      ]),
  },
  since: {
    param: "since",
    noun: "date ranges",
    short: "New stage",
    options: () =>
      ageOptions((p) => p.statusUpdated, [
        ["30", "In the past 30 days", 0, 30],
        ["90", "1 to 3 months ago", 31, 91],
        ["365", "3 to 12 months ago", 92, 365],
        ["old", "More than a year ago", 366, Infinity],
        ["unknown", "Date not known"],
      ]),
  },
  district: {
    param: "district",
    noun: "districts",
    options: () => {
      const ds = [...new Set(state.projects.map((p) => p.councilDistrict).filter((d) => d != null))].sort();
      const opts = ds.map((d) => ({ key: String(d), label: `District ${d}`, test: (p) => p.councilDistrict === d }));
      if (state.projects.some((p) => p.councilDistrict == null)) {
        opts.push({ key: "outside", label: "Outside the city", test: (p) => p.councilDistrict == null });
      }
      return opts;
    },
  },
  hood: {
    param: "hood",
    noun: "neighborhoods",
    options: () => {
      const names = [...new Set(state.projects.map(councilOf).filter(Boolean))].sort((a, b) => a.localeCompare(b));
      const opts = names.map((n) => ({ key: slug(n), label: n, test: (p) => councilOf(p) === n }));
      if (state.projects.some((p) => !councilOf(p))) {
        opts.push({ key: "outside", label: "No neighborhood council", test: (p) => !councilOf(p) });
      }
      return opts;
    },
  },
  transit: {
    param: "transit",
    noun: "distances",
    needs: "transitMiles",
    options: () => {
      const mi = (p) => (Number.isFinite(p.transitMiles) ? p.transitMiles : null);
      return [
        { key: "quarter", label: "Within ¼ mile", test: (p) => mi(p) !== null && mi(p) <= 0.25 },
        { key: "half", label: "¼ to ½ mile", test: (p) => mi(p) !== null && mi(p) > 0.25 && mi(p) <= 0.5 },
        { key: "far", label: "More than ½ mile", test: (p) => mi(p) !== null && mi(p) > 0.5 },
        { key: "unknown", label: "Not known", test: (p) => mi(p) === null },
      ];
    },
  },
  zone: {
    param: "zone",
    noun: "zones",
    needs: "zone",
    groups: () => ZONE_GROUP_ORDER.filter((g) => state.projects.some((p) => p.zone && (p.zoneGroup || "Other") === g))
      .map((g) => ({ key: slug(g), label: g })),
    options: () => {
      const bases = new Map();
      state.projects.forEach((p) => {
        if (p.zone) bases.set(p.zoneBase || p.zone, { group: p.zoneGroup || "Other", name: p.zoneName || "" });
      });
      const order = (b) => ZONE_GROUP_ORDER.indexOf(bases.get(b).group);
      const opts = [...bases.keys()]
        .sort((a, b) => order(a) - order(b) || a.localeCompare(b, "en", { numeric: true }))
        .map((b) => ({
          key: slug(b),
          // "RMF · Residential Multifamily", but just "DTC" under a Downtown heading.
          label: bases.get(b).name && bases.get(b).name !== bases.get(b).group ? `${b} · ${bases.get(b).name}` : b,
          short: b,
          group: slug(bases.get(b).group),
          test: (p) => (p.zoneBase || p.zone) === b,
        }));
      if (state.projects.some((p) => !p.zone)) {
        opts.push({ key: "unknown", label: "Zoning not known", short: "Zoning unknown", test: (p) => !p.zone });
      }
      return opts;
    },
  },
  density: {
    param: "density",
    noun: "ranges",
    needs: "homesPerAcre",
    options: () => {
      const d = (p) => (Number.isFinite(p.homesPerAcre) ? p.homesPerAcre : null);
      const band = (lo, hi) => (p) => d(p) !== null && d(p) >= lo && d(p) < hi;
      return [
        { key: "under20", label: "Under 20 homes per acre", short: "Under 20/acre", test: band(0, 20) },
        { key: "20", label: "20 to 49", short: "20–49/acre", test: band(20, 50) },
        { key: "50", label: "50 to 99", short: "50–99/acre", test: band(50, 100) },
        { key: "100", label: "100 or more", short: "100+/acre", test: band(100, Infinity) },
        { key: "unknown", label: "Not known", short: "Density unknown", test: (p) => d(p) === null },
      ];
    },
  },
  // Designated areas from the map layers (issue #5; tags set by designations.py).
  // A project can be in several, so "None of these" completes the list.
  desig: {
    param: "desig",
    noun: "areas",
    needs: "oz2",
    options: () => {
      const hd = (p) => !!p.historicDistrict, oz = (p) => p.oz2 === true, qct = (p) => p.qct === true;
      return [
        { key: "historic", label: "Local historic district", short: "Historic district", test: hd },
        { key: "oz", label: "Opportunity Zone (from 2027)", short: "Opportunity Zone", test: oz },
        { key: "qct", label: "HUD Qualified Census Tract", short: "QCT", test: qct },
        { key: "unlisted", label: "None of these", short: "No designation", test: (p) => !hd(p) && !oz(p) && !qct(p) },
      ];
    },
  },
  // Where a project could use the city's Multi-Family Tax Exemption, not whether it does.
  mfte: {
    param: "mfte",
    noun: "areas",
    needs: "mfteArea",
    options: () => {
      const opts = [
        { key: "stia", label: "Targeted Investment Area (8, 12 or 20 years)", short: "MFTE: targeted area", test: (p) => p.mfteArea === "STIA" },
        { key: "ahea", label: "Affordable Housing Emphasis Area (12 or 20 years)", short: "MFTE: emphasis area", test: (p) => p.mfteArea === "AHEA" },
      ];
      if (state.projects.some((p) => !p.mfteArea)) {
        opts.push({ key: "outside", label: "Outside both", short: "Outside MFTE areas", test: (p) => !p.mfteArea });
      }
      return opts;
    },
  },
  // Incentives the project has received (issue 139): a conditional contract
  // the City Council approved, by program and MFTE term. Any of the ticked.
  incentive: {
    param: "incentive",
    noun: "incentives",
    listUpTo: 1,          // the names are long: "2 incentives" past one
    options: () => {
      const has = (k) => (p) => incentivesOf(p).some((e) => e.status !== "applied" && incentiveKey(e) === k);
      const opts = INCENTIVE_OPTIONS.filter(([k]) => state.projects.some(has(k)))
        .map(([key, label, short]) => ({ key, label, short, test: has(key) }));
      // An application in the city's permit portal with no approval found (issue 158)
      const applied = (p) => incentivesOf(p).some((e) => e.status === "applied");
      if (state.projects.some(applied)) {
        opts.push({ key: "applied", label: "Applied, no approval on record", short: "Applied for an incentive", test: applied });
      }
      if (opts.length) {
        opts.push({ key: "norecord", label: "No incentive on record", short: "No incentive on record", test: (p) => !incentivesOf(p).length });
      }
      return opts;
    },
  },
};

// Housing incentives (issue 139; incentives.py): the program's name, its
// glossary entry and its color (brand.json). One entry per program a project
// has: {program, term, status, date, units, affordable, url}.
const INCENTIVES = {
  mfte: { name: "MFTE", gloss: "mfte", color: "--inc-mfte", short: "MFTE",
    gives: "Property-tax break on the new homes" },
  p2p: { name: "Parking 2 People", gloss: "parking-2-people", color: "--inc-p2p", short: "P2P",
    gives: "Sales-tax deferral for homes built on a parking lot; half must stay affordable for 10 years" },
  conversion: { name: "Commercial Conversion", gloss: "commercial-conversion", color: "--inc-conversion", short: "Conversion",
    gives: "Sales-tax deferral for turning office or retail space into homes; 10% must stay affordable for 10 years" },
};
const MFTE_TERMS = {
  8: "for 8 years; no income limits",
  12: "for 12 years; 25% to 30% of homes income-restricted",
  20: "for 20 years; a quarter of homes sold to lower-income buyers",
};
const INCENTIVE_OPTIONS = [
  ["mfte8", "MFTE 8-year (market rate)", "MFTE 8-year"],
  ["mfte12", "MFTE 12-year (affordable rental)", "MFTE 12-year"],
  ["mfte20", "MFTE 20-year (affordable ownership)", "MFTE 20-year"],
  ["mfte", "MFTE, term not stated", "MFTE, term not stated"],
  ["p2p", "Parking 2 People", "Parking 2 People"],
  ["conversion", "Commercial Conversion", "Commercial Conversion"],
];
const incentivesOf = (p) => (Array.isArray(p.incentives) ? p.incentives.filter((e) => e && INCENTIVES[e.program]) : []);
const incentiveKey = (e) => (e.program === "mfte" ? (e.term ? `mfte${e.term}` : "mfte") : e.program);
const incentiveName = (e) => (e.program === "mfte" ? (e.term ? `MFTE ${e.term}-year` : "MFTE") : INCENTIVES[e.program].name);

const ZONE_GROUP_ORDER = ["Residential", "Centers & Corridors", "Commercial & mixed use", "Downtown", "Industrial", "Other"];

// The dropdowns, in the order they appear. A dropdown can hold more than one
// filter (Timeline holds "first filed" and "reached its stage"; Where holds
// districts and neighborhoods), and those combine with AND.
const PICKERS = [
  { id: "type", label: "Building type", parts: [{ f: "type" }], all: "All building types",
    quick: [["All types", () => setAll("type", true)], ["Only middle housing", () => { state.sel.type = new Set(MIDDLE_TYPES.map(slug)); }]] },
  { id: "size", label: "Project size", parts: [{ f: "size" }], all: "All sizes" },
  { id: "time", label: "Timeline", parts: [{ f: "filed", head: "First filed with the city" }, { f: "since", head: "Reached its current stage" }], all: "Any time" },
  { id: "place", label: "Where", parts: [{ f: "district", head: "City Council district" }, { f: "hood", head: "Neighborhood council", search: "Find a neighborhood" }], all: "All of Spokane" },
  { id: "near", label: "Near", custom: true, all: "Anywhere" },
  { id: "transit", label: "Frequent transit", parts: [{ f: "transit", head: "Walk to a frequent bus stop", note: "Straight-line distance to the nearest stop with a bus every 15 minutes or better on weekdays." }], all: "Any distance" },
  { id: "zone", label: "Zoning", parts: [{ f: "zone" }], all: "All zones" },
  { id: "density", label: "Homes per acre", parts: [{ f: "density" }], all: "Any density" },
  { id: "desig", label: "Designations", all: "Any designation", parts: [
    { f: "desig", head: "Designated areas" },
    { f: "mfte", head: "MFTE (tax exemption) areas", note: "Where a project could use the Multi-Family Tax Exemption, and for how long. Incentives shows which projects have one." },
  ] },
  { id: "incentive", label: "Incentives", all: "Any or none", parts: [
    { f: "incentive", head: "Incentives received", note: "Projects with a conditional contract the City Council approved. Programs stack, so a project can be in two. “No incentive on record” may still have one the site hasn't found." },
  ] },
];

const state = {
  projects: [],
  sel: {},          // filter key -> Set of option keys that are ticked
  query: "",
  near: null,       // { lat, lng, miles, label } or null
  who: null,        // a developer's or architect's slug (issue #54), or null
  inViewOnly: false,
  selected: null,
  builtAt: null,
  streetViewKey: "",
  measure: "homes", // what the stage bar is sized by: "homes" or "projects"
  sort: "recent",   // list order; see SORTS
  shade: null,      // the shaded map layer's key (SHADES), or null; see "Map layers"
  lines: new Set(), // outline layer keys (LINES) that are on
  mine: null,       // "mine" (My list), "changed" (since the last visit) or null; see "My list"
};

// Fills in each filter's options from the data, ticks them all, and drops
// filters the data can't support yet (zoning before the first lookup, say).
function setUpFilters() {
  Object.entries(FILTERS).forEach(([key, f]) => {
    f.key = key;
    const available = !f.needs || state.projects.some((p) => p[f.needs] !== undefined && p[f.needs] !== null && p[f.needs] !== "");
    f.opts = available ? f.options() : [];
    f.groupList = typeof f.groups === "function" ? f.groups() : f.groups || [];
    state.sel[key] = new Set(f.opts.map((o) => o.key));
  });
}

const filterOn = (key) => FILTERS[key].opts.length > 0 && state.sel[key].size < FILTERS[key].opts.length;
const setAll = (key, on) => { state.sel[key] = new Set(on ? FILTERS[key].opts.map((o) => o.key) : []); };
const pickerOn = (pk) => (pk.custom ? !!state.near : pk.parts.some((part) => filterOn(part.f)));

function passes(p, key) {
  if (!filterOn(key)) return true;
  const sel = state.sel[key];
  return FILTERS[key].opts.some((o) => sel.has(o.key) && o.test(p));
}

// ---- the other narrowing tools: search, distance from a point, map view ----

const MILES_PER_DEG_LAT = 69.055;
function milesBetween(a, b) {
  const rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad, dLng = (b.lng - a.lng) * rad;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLng / 2) ** 2;
  return 2 * 3958.7613 * Math.asin(Math.sqrt(h));
}

const RADII = [[0.25, "¼ mile"], [0.5, "½ mile"], [1, "1 mile"], [2, "2 miles"]];
const radiusLabel = (mi) => (RADII.find((r) => r[0] === mi) || [mi, `${mi} miles`])[1];

const nearOk = (p) =>
  !state.near || (Number.isFinite(p.lat) && milesBetween(state.near, p) <= state.near.miles);

function inMapView(p) {
  if (!state.inViewOnly || !map || !map.getSource("projects")) return true;
  return Number.isFinite(p.lng) && map.getBounds().contains([p.lng, p.lat]);
}

// Does a project pass everything except `skip` (a filter key, or "q",
// "near", "inview")? Leaving one filter out is how each option's count is
// worked out: the number you'd get if you ticked it, given everything else.
function matches(p, skip = null) {
  const skips = [].concat(skip);
  for (const key in FILTERS) {
    if (!skips.includes(key) && !passes(p, key)) return false;
  }
  if (!skips.includes("near") && !nearOk(p)) return false;
  if (!skips.includes("who") && !whoOk(p)) return false;
  if (!skips.includes("inview") && !inMapView(p)) return false;
  return skips.includes("q") || searchHit(p, state.query);
}

const optionCount = (key, option) =>
  state.projects.filter((p) => matches(p, key) && option.test(p)).length;

// Stages that count toward "in the pipeline": filed, not finished, not stalled.
// Pre-Application is reported separately, as "under exploration".
const PIPELINE = ["Applied", "Approved", "Under Construction"];

const unitsOf = (list) => list.reduce((sum, p) => sum + (p.units > 0 ? p.units : 0), 0);

// Every new home, counted once by the build (issue 123): homes in projects,
// plus houses and ADUs built one at a time, by stage. The headline and the
// stage key read these, so they match Stats and the neighborhood pages. An
// older projects.json without totals falls back to the projects alone.
function cityTotals() {
  const t = state.totals && state.totals.city;
  if (t) return t;
  const out = {};
  STAGES.forEach((s) => {
    const inStage = state.projects.filter((p) => p.status === s.name);
    out[s.name] = { projects: inStage.length, projectHomes: unitsOf(inStage), houses: 0, adus: 0, homes: unitsOf(inStage) };
  });
  return out;
}
const homesInStages = (names, field = "homes") =>
  names.reduce((n, name) => n + ((cityTotals()[name] || {})[field] || 0), 0);
const unknownUnits = (list) => list.filter((p) => !(p.units > 0)).length;

const el = {
  cards: document.getElementById("cards"),
  chips: document.getElementById("status-chips"),
  spine: document.getElementById("spine"),
  spineKey: document.getElementById("spine-key"),
  tally: document.getElementById("tally"),
  empty: document.getElementById("empty"),
  search: document.getElementById("search"),
  panel: document.getElementById("panel"),
  detail: document.getElementById("detail"),
  detailBody: document.getElementById("detail-body"),
  countStamp: document.getElementById("count-stamp"),
};

let map;

// Positron's label layers, with the halo width they ship with, captured at
// load so the satellite view can thicken them and the map view can put them
// back. (Their halo color comes from baseHalo, which knows light and dark.)
let labelLayers = [];

// ---- helpers: escaping and number formats ---------------------------------

const escapeHtml = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );

const numberWithCommas = (n) => n.toLocaleString("en-US");

// Counting numbers (issue 232): when a count changes, its digits run from
// the old number to the new one over ~250 ms instead of jumping. Only when the
// words around the numbers stay the same ("12 projects with 450 homes" →
// "9 projects with 301 homes"); anything else is just set. Live regions are
// marked busy while they count, so screen readers hear the final text once.
const NUM_RE = /\d[\d,]*/g;
const REDUCED_MOTION = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)");
function countText(node, text) {
  if (!node) return;
  const from = node.textContent;
  if (from === text) return;
  cancelAnimationFrame(node._count || 0);
  const a = from.match(NUM_RE) || [], b = text.match(NUM_RE) || [];
  // Automated browsers (the tests) read counts at once, so they skip it unless a test asks.
  const still = (REDUCED_MOTION && REDUCED_MOTION.matches) || (navigator.webdriver && !window.SIP_ANIMATE);
  if (!from || still || !b.length || a.length !== b.length
      || from.replace(NUM_RE, "#") !== text.replace(NUM_RE, "#")) {
    node.textContent = text;
    return;
  }
  const n0 = a.map((x) => +x.replace(/,/g, "")), n1 = b.map((x) => +x.replace(/,/g, ""));
  const live = node.hasAttribute("aria-live");
  if (live) node.setAttribute("aria-busy", "true");
  const start = performance.now(), ms = 250;
  const step = (now) => {
    const t = Math.min(1, (now - start) / ms), k = 1 - Math.pow(1 - t, 3);
    let i = 0;
    node.textContent = t < 1 ? text.replace(NUM_RE, () => { const v = Math.round(n0[i] + (n1[i] - n0[i]) * k); i++; return numberWithCommas(v); }) : text;
    if (t < 1) node._count = requestAnimationFrame(step);
    else if (live) node.removeAttribute("aria-busy");
  };
  node._count = requestAnimationFrame(step);
}

// "Address · Neighborhood", without a stray dot when either is missing.
const where = (p) => [p.address, p.neighborhood].filter(Boolean).join(" · ");

const plural = (n, one, many) => `${numberWithCommas(n)} ${n === 1 ? one : many}`;

// Dates in newspaper (AP) style: "Nov. 18, 2026", "March 4, 2026".
const AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
function apDate(value) {
  if (!value) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value));
  const d = m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(value);
  if (isNaN(d)) return String(value);
  return `${AP_MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
}

// Circle area is proportional to housing units. The same numbers drive the map
// layer (as a MapLibre expression) and the map key (as plain JavaScript), so
// the key always matches the map. Each stop: [zoom, pixels per sqrt(unit), smallest radius].
const SIZE_STOPS = [
  [10, 0.75, 3],
  [13, 1.1, 4.5],
  [17, 1.8, 7],
];
const UNKNOWN_BOOST = 0.5; // hollow rings get a touch more radius so they read as rings

function radiusAt(zoom, units) {
  const stops = SIZE_STOPS;
  let lo = stops[0], hi = stops[stops.length - 1];
  if (zoom <= lo[0]) hi = lo;
  else if (zoom >= hi[0]) lo = hi;
  else {
    for (let i = 0; i < stops.length - 1; i++) {
      if (zoom >= stops[i][0] && zoom <= stops[i + 1][0]) { lo = stops[i]; hi = stops[i + 1]; break; }
    }
  }
  const at = (s) => (units > 0 ? Math.max(s[2], s[1] * Math.sqrt(units)) : s[2] + UNKNOWN_BOOST);
  if (lo === hi) return at(lo);
  const t = (zoom - lo[0]) / (hi[0] - lo[0]);
  return at(lo) + t * (at(hi) - at(lo));
}

// extra: pixels added at every zoom (the invisible tap ring uses +8). Zoom has
// to stay the outermost interpolate in a MapLibre expression, so the extra is
// added inside each stop rather than around the whole thing.
function radiusExpression(extra = 0) {
  const units = ["get", "units"];
  const at = (s) => [
    "+",
    extra,
    ["case", [">", units, 0], ["max", s[2], ["*", s[1], ["sqrt", units]]], s[2] + UNKNOWN_BOOST],
  ];
  return ["interpolate", ["linear"], ["zoom"], ...SIZE_STOPS.flatMap((s) => [s[0], at(s)])];
}

// ---- search (issues #52, #53) -------------------------------------------------
// Word by word, in any order: every word typed must start a word somewhere in
// the project ("cedar apart" finds "619 South Cedar Apartments"). Street words
// count as their short forms both ways (E/East, St/Street, Ave/Avenue), and a
// word with digits in it can match inside a longer one (part of a permit
// number). Developer, architect, cost and the rest arrive inside fields[], so
// search reads the field values; links are skipped so a query can't match a URL.

const SHORT = {
  east: "e", west: "w", north: "n", south: "s", northeast: "ne", northwest: "nw", southeast: "se", southwest: "sw",
  street: "st", avenue: "ave", av: "ave", boulevard: "blvd", road: "rd", drive: "dr", lane: "ln", court: "ct",
  place: "pl", parkway: "pkwy", highway: "hwy", terrace: "ter", circle: "cir",
  apartment: "apartments", apts: "apartments", apt: "apartments",
  townhome: "townhomes", townhouse: "townhomes", townhouses: "townhomes", duplexes: "duplex", triplexes: "triplex",
};
const words = (s) =>
  String(s || "").toLowerCase().replace(/['’]/g, "").split(/[^a-z0-9]+/).filter(Boolean).map((w) => SHORT[w] || w);

const searchIndex = new WeakMap();
function searchText(p) {
  let text = searchIndex.get(p);
  if (text === undefined) {
    text = ` ${words([
      p.name, p.address, p.neighborhood, councilOf(p), p.buildingType, p.projectType,
      p.middleHousing ? "middle housing" : "", p.zone, p.zoneName, p.description, p.parcelId,
      p.councilDistrict ? `district ${p.councilDistrict}` : "",
      ...(p.permitNumbers || []), ...(p.people || []).map((x) => x.name),
      ...(p.fields || []).filter((f) => f.kind !== "link").map((f) => f.value),
      ...incentivesOf(p).map((e) => `${incentiveName(e)} ${INCENTIVES[e.program].name} ${
        { mfte: "tax exemption incentive", p2p: "p2p pavement to people incentive", conversion: "office conversion incentive" }[e.program]}`),
    ].join(" ")).join(" ")} `;
    searchIndex.set(p, text);
  }
  return text;
}
function searchHit(p, query) {
  // "District 2" means that council district, not any "district" and any "2".
  const d = /\bdistrict\s*(\d)\b/i.exec(query);
  if (d && String(p.councilDistrict) !== d[1]) return false;
  const want = words(d ? query.replace(d[0], " ") : query);
  if (!want.length) return true;
  const text = searchText(p);
  return want.every((w) => text.includes(` ${w}`) || (/\d/.test(w) && w.length >= 4 && text.includes(w)));
}

// ---- developers and architects (issue #54) ---------------------------------
// build.py (names.py) gives each project people: [{role, name, slug}], one
// spelling per firm. ?who=<slug> narrows the map to one of them.
const whoOk = (p) => !state.who || (p.people || []).some((x) => x.slug === state.who);
function whoInfo(s) {
  const roles = new Set();
  let name = "";
  state.projects.forEach((p) => (p.people || []).forEach((x) => { if (x.slug === s) { name = x.name; roles.add(x.role); } }));
  return name ? { slug: s, name, roles: [...roles] } : null;
}
function setWho(s) {
  state.who = s && whoInfo(s) ? s : null;
  render();
}

// ---- list order -------------------------------------------------------------

const SORTS = {
  recent: (a, b) => (b.statusUpdated || "").localeCompare(a.statusUpdated || ""),
  homes: (a, b) => (b.units > 0 ? b.units : -1) - (a.units > 0 ? a.units : -1),
  stage: (a, b) => {
    // Furthest along first; Stalled sorts last rather than past Complete.
    const rank = (p) => (p.status === "Stalled" ? -1 : indexOf(p.status));
    return rank(b) - rank(a) || (b.units || 0) - (a.units || 0);
  },
  filed: (a, b) => (firstFiled(b) || "").localeCompare(firstFiled(a) || ""),
  density: (a, b) => (b.homesPerAcre > 0 ? b.homesPerAcre : -1) - (a.homesPerAcre > 0 ? a.homesPerAcre : -1),
  name: (a, b) => a.name.localeCompare(b.name, "en", { numeric: true }),
};

const sorted = (list) => [...list].sort((a, b) => SORTS[state.sort](a, b) || a.name.localeCompare(b.name));

// Everything that passes the filters, before "only what's in map view": the
// map always draws these, so panning can reveal more.
const forMap = () => state.projects.filter((p) => matches(p, "inview"));
const visible = () => state.projects.filter((p) => matches(p));

// ---- the stage bar (issue 194) --------------------------------------------

// The stage bar (issue 194): three groups, not one sequence. A pre-development
// meeting is exploring an idea, so "Under exploration" stands apart from the
// permit pipeline, and Built (Complete) sits on its own. Stalled projects sit
// in gray at the end of the group they stalled from.
const SPINE_GROUPS = [
  { label: Stages.label("Pre-Application"), stages: ["Pre-Application"], stalled: "Pre-Application", stalledCss: Stages.stalledOf({ stalledFrom: "Pre-Application" }).css },
  { label: "In the pipeline", stages: ["Applied", "Approved", "Under Construction"], stalled: "Applied" },
  { label: "Built", stages: ["Complete"] },
];
const stalledFromOf = (p) => (p.stalledFrom === "Pre-Application" ? "Pre-Application" : "Applied");

function drawSpine() {
  const homes = state.measure === "homes";
  const totals = cityTotals();
  const stalledColor = (STAGES.find((s) => s.name === "Stalled") || {}).css;
  const counts = STAGES.map((s) => {
    const t = totals[s.name] || {};
    return { ...s, projects: t.projects || 0, homes: t.homes || 0 };
  });
  const byName = Object.fromEntries(counts.map((s) => [s.name, s]));
  const value = (s) => (homes ? s.homes : s.projects);
  const noun = homes ? "homes" : "projects";
  const all = (k) => counts.reduce((n, s) => n + s[k], 0);
  const stalledFrom = (from) => {
    const list = state.projects.filter((p) => p.status === "Stalled" && stalledFromOf(p) === from);
    return homes ? unitsOf(list) : list.length;
  };

  countText(el.countStamp, homes
    ? `${numberWithCommas(all("homes"))} homes, by stage`
    : `${numberWithCommas(all("projects"))} projects, by stage`);
  el.spine.setAttribute("aria-label", homes ? "Homes by stage" : "Projects by stage");

  const seg = (n, css, what) => (n > 0
    ? `<div class="spine__seg" style="flex-grow:${n};background:${css}" title="${numberWithCommas(n)} ${noun}: ${escapeHtml(what)}"></div>` : "");
  const spineHtml = SPINE_GROUPS.map((g) => {
    const stalled = g.stalled ? stalledFrom(g.stalled) : 0;
    const total = g.stages.reduce((n, name) => n + value(byName[name] || {}), 0) + stalled;
    if (!total) return "";
    const segs = g.stages.map((name) => seg(value(byName[name] || {}), (byName[name] || {}).css, stageName(name).toLowerCase())).join("")
      + seg(stalled, g.stalledCss || stalledColor, Stages.stalledOf({ stalledFrom: g.stalled }).label.toLowerCase());
    return `<div class="spine__grp" style="flex-grow:${total}">
      <span class="spine__lbl">${escapeHtml(g.label)}${total > stalled ? ` <b>${numberWithCommas(total - stalled)}</b>` : ""}</span>
      <div class="spine__bar">${segs}</div>
      <span class="spine__stall">${stalled ? `${numberWithCommas(stalled)} stalled` : ""}</span>
    </div>`;
  }).join("");
  // Same groups and segments as before (the Homes | Projects switch): change
  // sizes in place so the bars slide (CSS transition), not redraw (issue 232).
  const next = document.createElement("div");
  next.innerHTML = spineHtml;
  const shape = (root) => [...root.querySelectorAll(".spine__grp")].map((g) => g.querySelectorAll(".spine__seg").length).join();
  if (el.spine.children.length && shape(next) === shape(el.spine)) {
    const olds = el.spine.querySelectorAll(".spine__grp, .spine__seg, .spine__stall, .spine__lbl b");
    next.querySelectorAll(".spine__grp, .spine__seg, .spine__stall, .spine__lbl b").forEach((n, i) => {
      const o = olds[i];
      if (n.matches(".spine__stall, b")) { countText(o, n.textContent); return; }
      o.style.flexGrow = n.style.flexGrow;
      if (n.title) o.title = n.title;
    });
  } else {
    el.spine.innerHTML = spineHtml;
  }

  // Stalled is two entries, one per color.
  const keyRows = counts.flatMap((s) => (s.name !== "Stalled" ? [[s.css, stageName(s.name), value(s)]]
    : Stages.stalled.map((k) => [k.css, k.label, stalledFrom(k.from)])));
  const keyHtml = keyRows
    .map(([css, label, n]) => `<li><i style="background:${css}"></i>${escapeHtml(label)} <b>${numberWithCommas(n)}</b></li>`)
    .join("");
  const oldNums = el.spineKey.querySelectorAll("b");
  if (oldNums.length === keyRows.length) keyRows.forEach(([, , n], i) => countText(oldNums[i], numberWithCommas(n)));
  else el.spineKey.innerHTML = keyHtml;

  document.querySelectorAll("#measure button").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.measure === state.measure))
  );
}

// The headline sentence. "At least" because projects with no reported unit
// count add nothing to the totals.
function drawLede() {
  const box = document.getElementById("lede");
  if (!box || !state.projects.length) return;
  const pipeline = homesInStages(PIPELINE);
  const building = homesInStages(["Under Construction"]);
  const proposed = homesInStages(["Pre-Application"]);
  const n = (x) => `<b>${numberWithCommas(x)}</b>`;
  box.classList.remove("is-loading");
  box.innerHTML =
    `At least ${n(pipeline)} homes are working their way through Spokane’s permit process, ` +
    `${n(building)} of them under construction.` +
    (proposed ? ` Developers are exploring ${n(proposed)} more.` : "");
}

function drawNote() {
  const note = document.getElementById("spine-source");
  if (!note) return;
  const missing = unknownUnits(state.projects);
  const houses = STAGES.reduce((n, st) => n + ((cityTotals()[st.name] || {}).houses || 0), 0);
  const adus = STAGES.reduce((n, st) => n + ((cityTotals()[st.name] || {}).adus || 0), 0);
  const totalHomes = STAGES.reduce((n, st) => n + ((cityTotals()[st.name] || {}).homes || 0), 0);
  const single = [houses ? plural(houses, "house", "houses") : "", adus ? plural(adus, "ADU", "ADUs") : ""].filter(Boolean).join(" and ");
  note.textContent =
    "Note: " +
    (single ? `Homes include ${single} built one at a time, shown under Layers → New homes; ` +
      `the project list counts only the ${plural(totalHomes - houses - adus, "home", "homes")} in projects of two or more. ` : "") +
    (missing ? `Home totals leave out ${plural(missing, "project", "projects")} with no reported home count. ` : "") +
    `Construction status is estimated from permit activity. ${sourceLine()}`;
}

// ---- stage chips -------------------------------------------------------------
//
// Each chip toggles one stage. "Only" (shown on hover, or by double-clicking
// or long-pressing a chip) shows just that stage; using it again brings every
// stage back.

function drawChips() {
  el.chips.innerHTML = FILTERS.stage.opts
    .map((o) => {
      return `<span class="chipwrap">
          <button class="chip" type="button" aria-pressed="true" data-key="${escapeHtml(o.key)}" style="--stage:${o.css}">
            <i></i>${escapeHtml(o.label)}<span class="chip__n"></span>
          </button>
          <button type="button" class="only only--chip" data-only="${escapeHtml(o.key)}" aria-label="Show only ${escapeHtml(o.label)}">only</button>
        </span>`;
    })
    .join("");
}

function syncChips() {
  el.chips.querySelectorAll(".chip").forEach((chip) => {
    const o = FILTERS.stage.opts.find((x) => x.key === chip.dataset.key);
    if (!o) return;
    const n = optionCount("stage", o);
    chip.setAttribute("aria-pressed", String(state.sel.stage.has(o.key)));
    countText(chip.querySelector(".chip__n"), numberWithCommas(n));
    chip.classList.toggle("is-zero", n === 0);
  });
}

// Show only one option; if that is already the case, show them all again.
function only(key, optionKey) {
  const sel = state.sel[key];
  state.sel[key] = sel.size === 1 && sel.has(optionKey)
    ? new Set(FILTERS[key].opts.map((o) => o.key))
    : new Set([optionKey]);
}

function wireChips() {
  let pressTimer = null;
  let longPressed = false;
  el.chips.addEventListener("click", (e) => {
    const onlyBtn = e.target.closest("[data-only]");
    const chip = e.target.closest(".chip");
    if (onlyBtn) {
      only("stage", onlyBtn.dataset.only);
    } else if (chip) {
      if (longPressed) { longPressed = false; return; }
      const sel = state.sel.stage;
      sel.has(chip.dataset.key) ? sel.delete(chip.dataset.key) : sel.add(chip.dataset.key);
    } else return;
    render();
  });
  el.chips.addEventListener("dblclick", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    state.sel.stage = new Set([chip.dataset.key]);
    render();
  });
  // Phones: press and hold a chip for "only".
  el.chips.addEventListener("pointerdown", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip || e.pointerType === "mouse") return;
    clearTimeout(pressTimer);
    pressTimer = setTimeout(() => {
      longPressed = true;
      only("stage", chip.dataset.key);
      render();
      haptic();
    }, 550);
  });
  ["pointerup", "pointercancel", "pointerleave"].forEach((t) =>
    el.chips.addEventListener(t, () => clearTimeout(pressTimer))
  );
  el.chips.addEventListener("contextmenu", (e) => { if (e.target.closest(".chip")) e.preventDefault(); });
  // Phones: fade whichever edge has more chips past it, so the row reads as swipeable.
  const edges = () => {
    const c = el.chips, more = c.scrollWidth - c.clientWidth;
    c.classList.toggle("has-more-left", more > 2 && c.scrollLeft > 2);
    c.classList.toggle("has-more-right", more > 2 && c.scrollLeft < more - 2);
  };
  el.chips.addEventListener("scroll", edges, { passive: true });
  if (window.ResizeObserver) {
    const ro = new ResizeObserver(edges);   // the sheet opening, counts changing width
    ro.observe(el.chips);
    el.chips.querySelectorAll(".chipwrap").forEach((w) => ro.observe(w));
  }
}

// ---- dropdown checklists -----------------------------------------------------

const pickerAvailable = (pk) => pk.custom || pk.parts.some((part) => FILTERS[part.f].opts.length > 0);
const pickerEl = (id) => document.querySelector(`.picker[data-picker="${id}"]`);

function drawPickers() {
  const box = document.getElementById("pickers");
  box.innerHTML = PICKERS.filter(pickerAvailable)
    .map(
      (pk) => `<div class="select">
          <span class="select__label" id="${pk.id}-label">${escapeHtml(pk.label)}</span>
          <details class="picker" data-picker="${pk.id}">
            <summary class="picker__button" aria-describedby="${pk.id}-label"><span class="picker__summary">${escapeHtml(pk.all)}</span></summary>
            <div class="picker__panel" role="group" aria-labelledby="${pk.id}-label"></div>
          </details>
        </div>`
    )
    .join("");
}

function optionRow(key, o) {
  return `<label class="picker__item" data-text="${escapeHtml(o.label.toLowerCase())}">
      <input type="checkbox" data-f="${key}" data-o="${escapeHtml(o.key)}">
      <span class="picker__text">${escapeHtml(o.label)}</span>
      <button type="button" class="only" data-f="${key}" data-only="${escapeHtml(o.key)}" aria-label="Only ${escapeHtml(o.label)}">only</button>
      <span class="picker__n" data-n="${key}:${escapeHtml(o.key)}"></span>
    </label>`;
}

function partHtml(pk, part) {
  const F = FILTERS[part.f];
  if (!F.opts.length) return "";
  let body;
  if (F.groupList.length) {
    const grouped = F.groupList.map((g) => {
      const items = F.opts.filter((o) => o.group === g.key);
      if (!items.length) return "";
      return `<div class="picker__group">
          <label class="picker__item picker__item--group">
            <input type="checkbox" data-f="${part.f}" data-group="${escapeHtml(g.key)}">
            <span class="picker__text">${escapeHtml(g.label)}</span>
            <span class="picker__n" data-n="${part.f}:group:${escapeHtml(g.key)}"></span>
          </label>
          ${items.map((o) => optionRow(part.f, o)).join("")}
        </div>`;
    });
    const loose = F.opts.filter((o) => !o.group);
    if (loose.length) grouped.push(`<div class="picker__group">${loose.map((o) => optionRow(part.f, o)).join("")}</div>`);
    body = grouped.join("");
  } else {
    body = `<div class="picker__group">${F.opts.map((o) => optionRow(part.f, o)).join("")}</div>`;
  }
  return `<div class="picker__part" data-part="${part.f}">
      ${part.head && pk.parts.length > 1
        ? `<label class="picker__item picker__item--head"><input type="checkbox" data-f="${part.f}" data-all="1"><span class="picker__text">${escapeHtml(part.head)}</span></label>`
        : part.head ? `<p class="picker__head">${escapeHtml(part.head)}</p>` : ""}
      ${part.note ? `<p class="picker__note">${escapeHtml(part.note)}</p>` : ""}
      ${part.search ? `<input type="search" class="picker__search" data-search="${part.f}" placeholder="${escapeHtml(part.search)}" aria-label="${escapeHtml(part.search)}" autocomplete="off">` : ""}
      ${body}
      <p class="picker__nomatch" hidden>No neighborhood by that name.</p>
    </div>`;
}

function drawPanel(pk) {
  const details = pickerEl(pk.id);
  if (!details) return;
  const panel = details.querySelector(".picker__panel");
  if (pk.custom) {
    panel.innerHTML = nearPanelHtml();
    syncNearPanel();
    return;
  }
  const quick = [["All", () => pk.parts.forEach((part) => setAll(part.f, true))],
                 ["None", () => pk.parts.forEach((part) => setAll(part.f, false))], ...(pk.quick || [])];
  panel.innerHTML = `
    <div class="picker__quick">${quick.map(([label], i) => `<button type="button" data-quick="${i}">${escapeHtml(label)}</button>`).join("")}</div>
    ${pk.parts.map((part) => partHtml(pk, part)).join("")}`;
  panel._quick = quick;
  syncPanel(pk);
}

// Ticks, half-ticks and counts, updated in place so focus and scroll stay put.
function syncPanel(pk) {
  const details = pickerEl(pk.id);
  if (!details || !details.open || pk.custom) return;
  const panel = details.querySelector(".picker__panel");
  pk.parts.forEach((part) => {
    const F = FILTERS[part.f];
    const sel = state.sel[part.f];
    const others = state.projects.filter((p) => matches(p, part.f));
    const count = (test) => others.filter(test).length;
    F.opts.forEach((o) => {
      const input = panel.querySelector(`input[data-f="${part.f}"][data-o="${CSS.escape(o.key)}"]`);
      if (input) input.checked = sel.has(o.key);
      const n = count(o.test);
      const cell = panel.querySelector(`[data-n="${part.f}:${CSS.escape(o.key)}"]`);
      if (cell) {
        cell.textContent = numberWithCommas(n);
        cell.closest(".picker__item").classList.toggle("is-zero", n === 0);
      }
    });
    F.groupList.forEach((g) => {
      const items = F.opts.filter((o) => o.group === g.key);
      const box = panel.querySelector(`input[data-f="${part.f}"][data-group="${CSS.escape(g.key)}"]`);
      if (!box) return;
      const on = items.filter((o) => sel.has(o.key)).length;
      box.checked = on === items.length;
      box.indeterminate = on > 0 && on < items.length;
      const cell = panel.querySelector(`[data-n="${part.f}:group:${CSS.escape(g.key)}"]`);
      if (cell) cell.textContent = numberWithCommas(count((p) => items.some((o) => o.test(p))));
    });
    const head = panel.querySelector(`input[data-f="${part.f}"][data-all]`);
    if (head) {
      head.checked = sel.size === F.opts.length;
      head.indeterminate = sel.size > 0 && sel.size < F.opts.length;
    }
  });
}

function partSummary(key) {
  const F = FILTERS[key];
  if (!filterOn(key)) return "";
  const on = F.opts.filter((o) => state.sel[key].has(o.key));
  if (!on.length) return "None";
  const same = (keys) => keys.length === on.length && keys.every((k) => state.sel[key].has(k));
  if (key === "type" && same(MIDDLE_TYPES.map(slug))) return "Middle housing";
  if (key === "type" && same(OTHER_TYPES.map(slug))) return "Other housing";
  const group = F.groupList.find((g) => same(F.opts.filter((o) => o.group === g.key).map((o) => o.key)));
  if (group) return group.label;
  if (on.length <= (F.listUpTo ?? 2)) return on.map((o) => o.short || o.label).join(", ");
  return `${on.length} ${F.noun || "selected"}`;
}

function pickerSummary(pk) {
  if (pk.custom) return state.near ? `Within ${radiusLabel(state.near.miles)} of ${state.near.label}` : pk.all;
  const parts = pk.parts.filter((part) => filterOn(part.f));
  if (!parts.length) return pk.all;
  return parts
    .map((part) => {
      const s = partSummary(part.f);
      return pk.parts.length > 1 && FILTERS[part.f].short ? `${FILTERS[part.f].short}: ${s.toLowerCase()}` : s;
    })
    .join(" · ");
}

function syncPickers() {
  PICKERS.filter(pickerAvailable).forEach((pk) => {
    const details = pickerEl(pk.id);
    if (!details) return;
    details.querySelector(".picker__summary").textContent = pickerSummary(pk);
    details.classList.toggle("is-on", pickerOn(pk));
    syncPanel(pk);
  });
}

// Keeps a panel inside the filter column: a dropdown on the right-hand side
// opens leftwards.
function placePanel(details) {
  const panel = details.querySelector(".picker__panel");
  details.classList.remove("picker--right");
  const bound = document.getElementById("panel").getBoundingClientRect();
  const r = panel.getBoundingClientRect();
  if (r.right > Math.min(bound.right, window.innerWidth) - 4) details.classList.add("picker--right");
}

function wirePickers() {
  const box = document.getElementById("pickers");

  box.addEventListener("toggle", (e) => {
    const details = e.target;
    if (!details.classList || !details.classList.contains("picker")) return;
    if (details.open) {
      box.querySelectorAll(".picker[open]").forEach((d) => { if (d !== details) d.open = false; });
      const pk = PICKERS.find((x) => x.id === details.dataset.picker);
      drawPanel(pk);
      placePanel(details);
    }
  }, true);

  box.addEventListener("change", (e) => {
    const input = e.target;
    const key = input.dataset.f;
    if (!key || input.type !== "checkbox") return;
    const sel = state.sel[key];
    if (input.dataset.o !== undefined) {
      input.checked ? sel.add(input.dataset.o) : sel.delete(input.dataset.o);
    } else if (input.dataset.group !== undefined) {
      FILTERS[key].opts.filter((o) => o.group === input.dataset.group)
        .forEach((o) => (input.checked ? sel.add(o.key) : sel.delete(o.key)));
    } else if (input.dataset.all) {
      setAll(key, input.checked);
    }
    afterFilterChange(key);
  });

  box.addEventListener("click", (e) => {
    const onlyBtn = e.target.closest("button[data-only]");
    if (onlyBtn) {
      e.preventDefault();
      only(onlyBtn.dataset.f, onlyBtn.dataset.only);
      afterFilterChange(onlyBtn.dataset.f);
      return;
    }
    const quick = e.target.closest("button[data-quick]");
    if (quick) {
      const panel = quick.closest(".picker__panel");
      panel._quick[+quick.dataset.quick][1]();
      const pk = PICKERS.find((x) => x.id === quick.closest(".picker").dataset.picker);
      afterFilterChange(pk.parts[pk.parts.length - 1].f);
    }
  });

  // Type-to-find in long lists (neighborhoods).
  box.addEventListener("input", (e) => {
    const input = e.target.closest("[data-search]");
    if (!input) return;
    const q = input.value.trim().toLowerCase();
    const part = input.closest(".picker__part");
    let shown = 0;
    part.querySelectorAll(".picker__item:not(.picker__item--head)").forEach((item) => {
      const hit = !q || (item.dataset.text || "").includes(q);
      item.hidden = !hit;
      if (hit) shown++;
    });
    part.querySelector(".picker__nomatch").hidden = shown > 0;
  });

  // Close on a click outside or Escape, like a normal dropdown.
  document.addEventListener("click", (e) => {
    // composedPath() still lists the picker when the clicked element has just
    // been redrawn and detached, so a click inside never counts as outside.
    const path = e.composedPath();
    box.querySelectorAll(".picker[open]").forEach((d) => { if (!path.includes(d)) d.open = false; });
  });
  box.addEventListener("keydown", (e) => {
    const details = e.target.closest(".picker[open]");
    if (e.key === "Escape" && details) {
      e.stopPropagation();
      details.open = false;
      details.querySelector("summary").focus();
    }
  });
}

function afterFilterChange(key) {
  render();
  if (key === "district" || key === "hood") drawOutlines(true);
}

// ---- "Near": a distance from an address, your location or a spot on the map --

let nearMiles = 0.5;   // remembered between uses, even before a point is set

function nearPanelHtml() {
  return `<form class="near" data-near-form novalidate>
      <label class="picker__head" for="near-address">Address or intersection</label>
      <div class="near__row">
        <input type="search" id="near-address" class="picker__search" placeholder="e.g. 10 N Post St" autocomplete="off" enterkeyhint="search">
        <button type="submit" class="near__find">Find</button>
      </div>
      <div class="near__alt">
        <button type="button" data-near="me">Use my location</button>
        <button type="button" data-near="pick">Pick a spot on the map</button>
      </div>
      <fieldset class="near__radius">
        <legend class="picker__head">Within</legend>
        <div class="seg" role="radiogroup">
          ${RADII.map(([mi, label]) => `<label><input type="radio" name="near-miles" value="${mi}"><span>${label}</span></label>`).join("")}
        </div>
      </fieldset>
      <p class="near__status" aria-live="polite"></p>
      <button type="button" class="near__clear" data-near="clear">Remove this filter</button>
    </form>`;
}

function syncNearPanel(message) {
  const form = document.querySelector("[data-near-form]");
  if (!form) return;
  const miles = state.near ? state.near.miles : nearMiles;
  form.querySelectorAll('input[name="near-miles"]').forEach((r) => (r.checked = +r.value === miles));
  form.querySelector(".near__clear").hidden = !state.near;
  const status = form.querySelector(".near__status");
  if (message !== undefined) status.textContent = message;
  else status.textContent = state.near
    ? `Showing projects within ${radiusLabel(state.near.miles)} of ${state.near.label}.`
    : "";
}

function setNear(point, fit = true) {
  state.near = point ? { ...point, miles: point.miles || nearMiles } : null;
  render();
  drawNear(fit);
  syncNearPanel();
}

const titleCase = (s) =>
  String(s).toLowerCase().replace(/\b([a-z])/g, (c) => c.toUpperCase())
    .replace(/\b(Ne|Nw|Se|Sw)\b/g, (c) => c.toUpperCase()).replace(/, Spokane.*$/i, "");

async function fetchJson(url, ms = 8000) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), ms);
  try {
    const r = await fetch(url, { signal: ctl.signal });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return await r.json();
  } finally {
    clearTimeout(timer);
  }
}

// The city's own address locators first (they know every Spokane address),
// then OpenStreetMap's search, held to the Spokane area, for intersections
// and landmarks.
async function geocode(text) {
  const q = encodeURIComponent(text);
  const city = (name) =>
    `https://services.spokanegis.org/arcgis/rest/services/Locator/${name}/GeocodeServer/findAddressCandidates?SingleLine=${q}&outSR=4326&maxLocations=1&f=json`;
  for (const url of [city("AddressPoint"), city("CompositeAddress")]) {
    try {
      const c = ((await fetchJson(url)).candidates || [])[0];
      if (c && c.score >= 85 && c.location) return { lat: c.location.y, lng: c.location.x, label: titleCase(c.address) };
    } catch (error) {
      /* try the next one */
    }
  }
  try {
    const url = `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&countrycodes=us&bounded=1&viewbox=-117.62,47.80,-117.24,47.55&q=${encodeURIComponent(`${text}, Spokane, WA`)}`;
    const hit = (await fetchJson(url))[0];
    if (hit) return { lat: +hit.lat, lng: +hit.lon, label: text.trim() };
  } catch (error) {
    /* nothing found anywhere */
  }
  return null;
}

let picking = false;
let pickedAt = 0;   // when a spot was last picked for "Near"

// Someone else waiting for the picked spot (the editor's "Add a project"),
// instead of Near. Called with {lat, lng}, or null when picking is cancelled.
let pickFor = null;

function setPicking(on) {
  if (!on && pickFor) { const done = pickFor; pickFor = null; if (picking) done(null); }
  picking = on;
  document.body.dataset.picking = on ? "on" : "off";
  const hint = document.getElementById("pickhint");
  if (hint) hint.hidden = !on;
  if (map) map.getCanvas().style.cursor = on ? "crosshair" : "";
}

function wireNear() {
  const box = document.getElementById("pickers");
  box.addEventListener("submit", async (e) => {
    const form = e.target.closest("[data-near-form]");
    if (!form) return;
    e.preventDefault();
    const text = form.querySelector("#near-address").value.trim();
    if (!text) return;
    syncNearPanel("Looking that up…");
    const hit = await geocode(text);
    if (hit) setNear(hit);
    else syncNearPanel("Couldn’t find that address. Try adding N, S, E or W, or pick a spot on the map.");
  });
  box.addEventListener("change", (e) => {
    if (e.target.name !== "near-miles") return;
    nearMiles = +e.target.value;
    if (state.near) setNear({ ...state.near, miles: nearMiles });
  });
  box.addEventListener("click", (e) => {
    const b = e.target.closest("[data-near]");
    if (!b) return;
    const what = b.dataset.near;
    if (what === "clear") setNear(null, false);
    if (what === "me") {
      if (!navigator.geolocation) return syncNearPanel("This browser can’t share your location.");
      syncNearPanel("Finding you…");
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          // mine: kept out of the address bar (urlFromState), so a copied or
          // shared link never carries where the reader is (Privacy, #96).
          const point = { lat: pos.coords.latitude, lng: pos.coords.longitude, label: "your location", mine: true };
          setNear(point);
          if (milesBetween(point, { lat: 47.6588, lng: -117.426 }) > 25) {
            syncNearPanel("You seem to be outside Spokane, so nothing may be close by.");
          }
        },
        () => syncNearPanel("Couldn’t get your location. Check that location access is allowed for this site."),
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
      );
    }
    if (what === "pick") {
      b.closest(".picker").open = false;
      setView("map");
      writeUrl();
      setPicking(true);
    }
  });
  document.getElementById("pickhint-cancel").addEventListener("click", () => setPicking(false));
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && picking) setPicking(false); });
}

// ---- active-filter pills -------------------------------------------------------
//
// One removable pill per filter that's on, so you can see what's narrowing
// the list without opening every dropdown (on phones they're behind "More
// filters"). The × puts that one filter back to everything.

function stageSummary() {
  const on = FILTERS.stage.opts.filter((o) => state.sel.stage.has(o.key)).map((o) => o.label);
  const off = FILTERS.stage.opts.filter((o) => !state.sel.stage.has(o.key)).map((o) => o.label);
  if (!on.length) return "None";
  return on.length <= 3 ? on.join(", ") : `All but ${off.join(", ")}`;
}

function drawPills() {
  const box = document.getElementById("pills");
  const pills = [];
  if (state.query.trim()) pills.push(["q", "Search", `“${state.query.trim()}”`]);
  const who = state.who && whoInfo(state.who);
  if (who) pills.push(["who", "By", who.name]);
  if (filterOn("stage")) pills.push(["stage", "Stage", stageSummary()]);
  PICKERS.filter((pk) => pickerAvailable(pk) && pickerOn(pk)).forEach((pk) =>
    pk.custom
      ? pills.push([`picker:${pk.id}`, "Within", `${radiusLabel(state.near.miles)} of ${state.near.label}`])
      : pills.push([`picker:${pk.id}`, pk.label, pickerSummary(pk)])
  );
  if (state.inViewOnly) pills.push(["inview", "Map", "Only what’s in view"]);
  box.innerHTML = pills
    .map(([key, label, value]) =>
      `<li><button type="button" class="pill" data-pill="${escapeHtml(key)}" aria-label="Remove filter: ${escapeHtml(label)}, ${escapeHtml(value)}">
          <span><b>${escapeHtml(label)}</b> ${key === "picker:incentive" ? `<span class="no-num">${escapeHtml(value)}</span>` : escapeHtml(value)}</span><span class="pill__x" aria-hidden="true">×</span>
        </button></li>`)
    .join("");
  box.hidden = !pills.length;
}

function wirePills() {
  document.getElementById("pills").addEventListener("click", (e) => {
    const pill = e.target.closest("[data-pill]");
    if (!pill) return;
    const key = pill.dataset.pill;
    if (key === "q") { state.query = ""; el.search.value = ""; }
    else if (key === "who") state.who = null;
    else if (key === "stage") setAll("stage", true);
    else if (key === "inview") setInViewOnly(false);
    else if (key.startsWith("picker:")) {
      const pk = PICKERS.find((x) => x.id === key.slice(7));
      if (pk.custom) { setNear(null, false); return; }
      pk.parts.forEach((part) => setAll(part.f, true));
      if (pk.id === "place") drawOutlines(false);
    }
    render();
    // Keep keyboard focus in the row after the pill disappears.
    const next = document.querySelector("#pills .pill") || el.search;
    next.focus();
  });
}

function setInViewOnly(on) {
  state.inViewOnly = on;
  const box = document.getElementById("inview-only");
  if (box) box.checked = on;
}

// Label the "More filters" button with how many of the filters it hides are
// on: every filter on phones; on wide screens all but the first two (building
// type and size), which stay out. Wide screens remember whether it was left
// open, and open it when a shared link turns on a filter it hides.
const ALWAYS_OUT = 2;
let moreFiltersSeen = false;
function drawMoreFilters() {
  const button = document.getElementById("more-filters");
  if (!button) return;
  const phone = Sheets.phone();
  const on = PICKERS.filter(pickerAvailable).slice(phone ? 0 : ALWAYS_OUT).filter(pickerOn).length;
  if (!phone && !moreFiltersSeen && state.projects.length) {
    moreFiltersSeen = true;
    let kept = null;
    try { kept = localStorage.getItem("morefilters"); } catch (e) { /* private mode */ }
    if (on || kept === "open") document.body.dataset.filters = "open";
  }
  const open = document.body.dataset.filters === "open";
  button.textContent = phone ? `Filters${on ? ` · ${on} on` : ""}` : `${open ? "Fewer" : "More"} filters${on ? ` · ${on} on` : ""}`;
  button.setAttribute("aria-expanded", String(open));
  syncFiltersPage();
}

// Phones (issue #45): the filters open as a page of their own over everything,
// with a Done button and the live count. Everything behind is inert until it
// closes, and focus comes back to the Filters button.
const filtersInerted = [];
function syncFiltersPage() {
  const panel = document.getElementById("more-filters-panel");
  if (!panel) return;
  const open = Sheets.phone() && document.body.dataset.filters === "open";
  filtersInerted.splice(0).forEach((n) => n.removeAttribute("inert"));
  if (!open) {
    panel.removeAttribute("role");
    panel.removeAttribute("aria-modal");
    syncDetailInert();
    return;
  }
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-modal", "true");
  for (let node = panel; node && node !== document.body; node = node.parentElement) {
    for (const sib of node.parentElement.children) {
      if (sib === node || sib.hasAttribute("inert") || sib.matches(KEEP_LIVE)) continue;
      sib.setAttribute("inert", "");
      filtersInerted.push(sib);
    }
  }
  const count = document.getElementById("filters-count");
  if (count) count.innerHTML = el.tally.innerHTML;
}

function setFiltersOpen(open) {
  document.body.dataset.filters = open ? "open" : "closed";
  drawMoreFilters();
  if (open && Sheets.phone()) document.getElementById("h-filters").focus({ preventScroll: true });
  if (!open) document.getElementById("more-filters").focus({ preventScroll: true });
}

const filtersActive = () =>
  Object.keys(FILTERS).some(filterOn) || !!state.near || !!state.who || state.inViewOnly || state.query.trim() !== "";

function clearFilters() {
  Object.keys(FILTERS).forEach((key) => setAll(key, true));
  state.query = "";
  el.search.value = "";
  setInViewOnly(false);
  state.near = null;
  state.who = null;
  render();
  drawNear(false);
  drawOutlines(false);
  syncNearPanel();
}

function drawCards(list) {
  el.cards.removeAttribute("aria-busy");
  el.cards.innerHTML = list
    .map((p) => {
      const facts = [
        p.units ? `<b>${numberWithCommas(p.units)}</b> ${p.units === 1 ? "home" : "homes"}` : null,
        typeOf(p) !== UNKNOWN_TYPE ? escapeHtml(typeOf(p)) : null,
        p.stories ? escapeHtml(plural(p.stories, "story", "stories")) : null,
      ].filter(Boolean);
      const tag = (p.middleHousing ? `<small class="tag">Middle housing</small>` : "") +
        incentivesOf(p).map((e) => `<small class="tag tag--inc no-num${e.status === "applied" ? " is-applied" : ""}" style="--inc:var(${INCENTIVES[e.program].color})" title="${escapeHtml(incentiveName(e) + (e.status === "applied" ? ", applied" : ""))}">${
          escapeHtml(e.program === "mfte" ? incentiveName(e).replace("-year", "") : INCENTIVES[e.program].short)}</small>`).join("");

      return `<li>
        <button class="card" data-id="${escapeHtml(p.id)}">
          <div class="card__stage"><i style="background:${projectCss(p)}"></i>${escapeHtml(Stages.of(p))}${stageInferred(p) ? ` ${est()}` : ""}</div>
          <h3 class="card__name">${escapeHtml(p.name)}</h3>
          <div class="card__where">${escapeHtml(where(p))}</div>
          ${facts.length || tag ? `<div class="card__facts">${facts.map((f) => `<span>${f}</span>`).join("")}${tag}</div>` : ""}
        </button>
      </li>`;
    })
    .join("");

  el.cards.querySelectorAll(".card").forEach((card) => {
    card.addEventListener("click", () => select(card.dataset.id, true));
    card.addEventListener("mouseenter", () => setHover(card.dataset.id, "list"));
    card.addEventListener("mouseleave", () => setHover(null, "list"));
    card.addEventListener("focus", () => setHover(card.dataset.id, "list"));
    card.addEventListener("blur", () => setHover(null, "list"));
  });
  if (state.selected) {
    const active = el.cards.querySelector(`.card[data-id="${CSS.escape(state.selected)}"]`);
    if (active) active.classList.add("is-active");
  }

  el.empty.hidden = list.length > 0;
  const homes = unitsOf(list);
  countText(el.tally,
    (list.length === state.projects.length
      ? plural(list.length, "project", "projects")
      : `${numberWithCommas(list.length)} of ${plural(state.projects.length, "project", "projects")}`) +
    (homes ? ` with ${plural(homes, "home", "homes")}` : ""));
  document.getElementById("clear-filters").hidden = !filtersActive();
  drawMoreFilters();
}

let lastMapKey = "";

function render() {
  // My list (issue 445) stands in for the filters until one of them is touched.
  if (state.mine) {
    if (mineKey === null) mineKey = filterKey();
    else if (mineKey !== filterKey()) setMine(null, { quiet: true });
  }
  const mine = state.mine ? mineRows() : null;
  const rowsOf = (rows) => rows.map((r) => r.p);
  const onMap = mine ? rowsOf([...mine.changed, ...mine.same, ...mine.near]) : forMap();
  const list = mine ? rowsOf([...mine.changed, ...mine.same, ...(mineMore ? mine.near : [])])
    : sorted(state.inViewOnly ? onMap.filter(inMapView) : onMap);
  state.list = list;
  state.onMap = onMap;
  drawCards(list);
  dressCards(mine);
  drawMine(mine);
  drawSpine();
  syncChips();
  syncPickers();
  drawPills();

  // setData() redraws every dot and clears hover rings, so only when the set
  // of dots actually changed (not on every pan with "only in view" on).
  // With a search on, the projects it leaves out (that pass everything
  // else) stay on the map in grey, so you can see where the matches are (#55).
  const shown = mine && new Set(onMap);
  const faded = mine ? state.projects.filter((p) => !shown.has(p)) : state.query.trim()
    ? state.projects.filter((p) => !searchHit(p, state.query) && matches(p, ["q", "inview"]))
    : [];
  const key = onMap.map((p) => p.id).join("|") + "~" + faded.map((p) => p.id).join("|") + "~" + (mine ? rowsOf(mine.changed).map((p) => p.id).join("|") : "");
  if (map && map.getSource("projects") && key !== lastMapKey) {
    lastMapKey = key;
    map.getSource("projects").setData(toGeoJson(onMap, faded, mine ? new Set(rowsOf(mine.changed)) : null));
    markSelected();
  }
  drawPlaces();
  drawInView();
  syncHomeDots();
  syncLayersPanel();
  drawMapKey();
  writeUrl();
}

// ---- My list, and "since you last looked" (issue 445) ----------------------
//
// mylist.js keeps the list in this browser and says what changed; this draws
// it. state.mine is null (all projects), "mine" (My list) or "changed" (every
// project that changed since the last visit). While it's set, the list and
// the map show those projects and leave the filters alone; touching a filter
// or the search goes back to all projects.

const starIcon = () => Share.icon("star");
let mineKey = null;        // the filters as they were when My list opened
let mineMore = false;      // "Show 7 more near Home" was pressed
let mineAdded = null;      // a copied list just added: { text, undo }
let placeMarkers = [];

const listOn = () => !!window.MyList && MyList.on && state.projects.length > 0;
const filterKey = () => JSON.stringify([state.query.trim(), state.near, state.who, state.inViewOnly,
  Object.keys(FILTERS).map((k) => (filterOn(k) ? [...state.sel[k]].sort() : 0))]);
// "Dec. 12", with the year only when it isn't this one.
const lookedOn = (t) => { const d = new Date(t); return apDate(d).replace(new RegExp(`, ${new Date().getFullYear()}$`), "").replace(" ", "\u00a0"); };
const builtIso = () => (state.builtAt ? state.builtAt.toISOString() : "");
// The first saved place a project is within reach of, or null.
const placeOf = (p, places) => places.find((x) => Number.isFinite(p.lat) && milesBetween(x, p) <= MyList.MILES) || null;

// The line under a changed project's name.
function changeHtml(p, was, at, place) {
  if (!was) return `<b>${place ? `New near ${escapeHtml(place.name)}.` : "New on the map."}</b>`;
  const bits = MyList.changes(was, p);
  if (!bits.length) return "";
  // The latest dated step from the permits, when it came after the last look.
  const day = new Date(at), from = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
  const step = (p.milestones || []).filter((m) => !m.estimated && m.date > from).pop();
  return bits.map(([b, rest]) => `<b>${escapeHtml(b)}</b>${rest ? ` ${escapeHtml(rest)}` : ""}`).join(" ") +
    (step ? ` ${escapeHtml(step.label.replace(/[;.].*$/, ""))} ${escapeHtml(lookedOn(isoToTime(step.date) + DAY / 2))}.` : "") +
    (place ? ` <span class="mlwhy">Near ${escapeHtml(place.name)}.</span>` : "");
}

// Everything the views need, from one read of the saved list. kind: "all"
// compares every project with the last visit; "list" only the reader's own.
function mineData(kind) {
  const saved = MyList.read();
  const stars = new Set(saved.stars);
  const since = MyList.since(kind, saved);
  // Data no newer than the last look (an old offline copy) can't have news.
  const fresh = since && !(since.built && builtIso() && builtIso() < since.built);
  const rows = [];
  for (const p of state.projects) {
    const starred = stars.has(p.id);
    const place = kind === "list" && !starred ? placeOf(p, saved.places) : null;
    if (kind === "list" && !starred && !place) continue;
    const was = since && since.p[p.id];
    const change = fresh && (was || !starred || kind === "all") ? changeHtml(p, was, since.at, place) : "";
    rows.push({ p, starred, place, change });
  }
  return { saved, since, rows, changed: rows.filter((r) => r.change), gone: saved.stars.filter((id) => !projectById(id)) };
}

// What the list and the map show while state.mine is set.
function mineRows() {
  const data = mineData(state.mine === "mine" ? "list" : "all");
  const byDate = (rows) => sorted(rows.map((r) => r.p)).map((p) => rows.find((r) => r.p === p));
  const changed = byDate(data.changed);
  const same = state.mine === "mine" ? byDate(data.rows.filter((r) => !r.change && r.starred)) : [];
  const near = state.mine === "mine" ? byDate(data.rows.filter((r) => !r.change && !r.starred)) : [];
  return { ...data, changed, same, near };
}

function setMine(mode, { quiet = false } = {}) {
  if (mode && !listOn()) return;
  state.mine = mode || null;
  mineKey = null;
  mineMore = false;
  if (!mode) mineAdded = null;
  openPlaceForm(false);
  if (mode === "mine") {
    const saved = MyList.read();
    if (saved.stars.length || saved.places.length) MyList.look("list", mineData("list").rows.map((r) => r.p), builtIso());
  }
  if (!quiet) { render(); el.panel.scrollTop = 0; }
}

// The switch, the "14 projects changed" line, and what's above and below the list.
function drawMine(mine) {
  const on = listOn();
  const box = document.getElementById("mlswitch");
  box.hidden = !on;
  if (state.mine) document.body.dataset.mylist = state.mine; else delete document.body.dataset.mylist;
  const note = document.getElementById("mlnote"), head = document.getElementById("mlhead"), foot = document.getElementById("mlfoot");
  note.hidden = head.hidden = foot.hidden = true;
  if (!on) return;
  box.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mylist === (state.mine === "mine" ? "mine" : ""))));
  const news = state.mine === "mine" || MyList.seenToday("list") ? 0 : mineData("list").changed.length;
  document.getElementById("mlswitch-n").textContent = news ? `${news} changed` : "";
  document.body.classList.toggle("has-mlnews", news > 0);

  if (!state.mine) {
    const all = mineData("all");
    if (all.changed.length) {
      note.innerHTML = `<b>${plural(all.changed.length, "project", "projects")}</b> changed since you last looked on ${escapeHtml(lookedOn(all.since.at))}. <button type="button" class="mllink" data-ml="changed">Show ${all.changed.length === 1 ? "it" : "them"}</button>`;
      note.hidden = false;
    }
    return;
  }

  const { saved, since, changed, same, near, gone } = mine;
  const total = changed.length + same.length + near.length;
  const text = document.getElementById("mlhead-text");
  const set = (node, html) => { if (node.innerHTML !== html && node.dataset.html !== html) { node.innerHTML = html; node.dataset.html = html; } };
  head.hidden = false;
  if (state.mine === "changed") {
    set(text, `<p class="mllede"><b>${plural(changed.length, "project", "projects")}</b> changed since you last looked${since ? ` on ${escapeHtml(lookedOn(since.at))}` : ""}.</p>
      <button type="button" class="mllink" data-ml="all">Show all projects</button>`);
    return;
  }
  const added = mineAdded ? `<p class="mladded" role="status">${escapeHtml(mineAdded.text)} <button type="button" class="mllink" data-ml="undo">Undo</button></p>` : "";
  const promise = "No account or cookies necessary. Your list lives on your device.";
  if (!saved.stars.length && !saved.places.length) {
    set(text, `${added}<div class="mlempty">${starIcon()}<h3>Keep an eye on the projects you care about</h3>
      <p>Tap the star on any project, or save a place. Next time, you’ll see what changed since you last looked.</p>
      <button type="button" data-ml="all">Browse all projects</button>
      <button type="button" data-ml="place">Save a place near me</button>
      <p>${promise}</p></div>`);
    return;
  }
  const lede = changed.length
    ? `<b>${changed.length}</b> ${changed.length === 1 ? "project on your list has" : "projects on your list have"} changed since you last looked on ${escapeHtml(lookedOn(since.at))}.`
    : since ? `Nothing on your list has changed since you last looked on ${escapeHtml(lookedOn(since.at))}.`
      : `You’re following <b>${plural(total, "project", "projects")}</b>. Next time, you’ll see what changed.`;
  set(text, `${added}<p class="mllede">${lede}</p>
    <div class="mlplaces">${saved.places.map((x, i) => `<button type="button" data-place="${i}" aria-haspopup="menu" aria-expanded="false">${escapeHtml(x.name)}, within ½ mile</button>`).join("")}${
      saved.places.length < MyList.MAX_PLACES ? `<button type="button" class="is-add" data-ml="place">+ Save a place</button>` : ""}</div>`);
  const names = [...new Set(near.map((r) => r.place.name))];
  foot.innerHTML = [
    near.length && !mineMore ? `<p><button type="button" class="mllink" data-ml="more">Show ${near.length} more near ${escapeHtml(names.length === 1 ? names[0] : "your places")}, no change</button></p>` : "",
    gone.length ? `<p>${plural(gone.length, "project", "projects")} you saved ${gone.length === 1 ? "is" : "are"} no longer on the map. <button type="button" class="mllink" data-ml="gone">Remove</button></p>` : "",
    `<p><button type="button" class="mllink" data-ml="copy">Copy my list</button> to open it on another device. ${promise}</p>`,
  ].join("");
  foot.hidden = false;
}

// Stars and change lines on the rows drawCards() just drew, and the
// "Changed" and "No change" headings between them.
function dressCards(mine) {
  if (!listOn()) return;
  const stars = new Set(MyList.read().stars);
  const info = mine ? new Map([...mine.changed, ...mine.same, ...mine.near].map((r) => [r.p.id, r])) : null;
  el.cards.querySelectorAll(".card").forEach((card) => {
    const id = card.dataset.id, on = stars.has(id);
    const b = document.createElement("button");
    b.type = "button";
    b.className = "mlstar";
    b.dataset.star = id;
    b.setAttribute("aria-pressed", String(on));
    b.setAttribute("aria-label", `Save ${projectById(id).name} to My list`);
    b.innerHTML = starIcon();
    card.after(b);
    const change = info && info.get(id).change;
    if (change) {
      card.querySelector(".card__facts")?.remove();
      card.insertAdjacentHTML("beforeend", `<div class="mlwhat">${change}</div>`);
    }
  });
  if (!mine || state.mine !== "mine" || !mine.changed.length) return;
  const heading = (text) => `<li class="mlhed"><h3>${text}</h3></li>`;
  const rows = [...el.cards.children];
  if (rows[mine.changed.length]) rows[mine.changed.length].insertAdjacentHTML("beforebegin", heading("No change"));
  rows[0].insertAdjacentHTML("beforebegin", heading("Changed"));
}

// Saved places on the map, only while My list is showing.
function drawPlaces() {
  placeMarkers.forEach((m) => m.remove());
  placeMarkers = [];
  if (!map || state.mine !== "mine") return;
  MyList.read().places.forEach((x) => {
    const pin = document.createElement("div");
    pin.innerHTML = `<span class="mlpin">${escapeHtml(x.name)}</span>`;
    const m = new maplibregl.Marker({ element: pin, anchor: "bottom", offset: [0, -6] }).setLngLat([x.lng, x.lat]).addTo(map);
    pin.setAttribute("aria-label", `Saved place: ${x.name}`);
    placeMarkers.push(m);
  });
}

function toggleStar(p) {
  const on = MyList.toggle(p);
  if (on === null) return Share.toast("This browser couldn’t save that.");
  haptic();
  Share.toast(on ? "Saved to My list" : "Removed from My list");
  syncStars();
}
// Stars change in place. A row unstarred in My list stays until the list is
// next drawn, so a slip of the thumb is one more tap to fix.
function syncStars() {
  const stars = new Set(MyList.read().stars);
  el.cards.querySelectorAll("[data-star]").forEach((b) => b.setAttribute("aria-pressed", String(stars.has(b.dataset.star))));
  const save = document.querySelector("#detail-tools [data-save-project]");
  if (save) drawSave(save, stars.has(state.selected));
}
function drawSave(b, on) {
  b.setAttribute("aria-pressed", String(on));
  b.innerHTML = `${starIcon()}${on ? "Saved" : "Save"}`;
}

function openPlaceForm(open) {
  const form = document.getElementById("mlplace");
  if (form.hidden === !open) return;
  form.hidden = !open;
  document.getElementById("mlplace-status").textContent = "";
  if (open) { form.reset(); document.getElementById("mlplace-address").focus(); }
}
function savePlace(point) {
  const name = document.getElementById("mlplace-name").value.trim() || point.label;
  const place = { name, lat: point.lat, lng: point.lng };
  const near = state.projects.filter((p) => Number.isFinite(p.lat) && milesBetween(place, p) <= MyList.MILES);
  const done = MyList.add({ places: [place] }, near);
  if (!done || !done.places) {
    document.getElementById("mlplace-status").textContent = done ? "That place is already on your list." : "This browser couldn’t save that.";
    return;
  }
  openPlaceForm(false);
  Share.toast(near.length ? `Saved, with ${plural(near.length, "project", "projects")} nearby` : "Saved. No projects are within ½ mile yet.");
  render();
  showPlace(place);
}
const showPlace = (x) => fitTo(boundsOf([{ geometry: { coordinates: circlePolygon(x, MyList.MILES) } }]));

async function copyList(withPlaces) {
  const url = MyList.link(withPlaces);
  if (await Share.copyText(url)) Share.toast(withPlaces ? "Link copied. It includes your saved places." : "Link to your list copied", 4000);
  else Share.toast(`Copy this link: ${url}`, 8000);
}

// A copied list opened here joins whatever is already saved, with an Undo.
function addCopied(copied) {
  if (!copied || !listOn()) return;
  const ids = [...new Set(copied.ids.map(resolveId).filter(Boolean))];
  const near = state.projects.filter((p) => ids.includes(p.id) || placeOf(p, copied.places));
  const done = MyList.add({ ids, places: copied.places }, near);
  if (!done) return;
  const bits = [done.ids ? plural(done.ids, "project", "projects") : "", done.places ? plural(done.places, "place", "places") : ""].filter(Boolean);
  setMine("mine", { quiet: true });
  mineAdded = bits.length ? { text: `Added ${bits.join(" and ")} from the link.`, undo: done.undo } : null;
}

function wireMine() {
  if (!window.MyList || !MyList.on) return;
  document.getElementById("mlswitch").addEventListener("click", (e) => {
    const b = e.target.closest("[data-mylist]");
    if (!b) return;
    if (Sheets.phone() && Sheets.at === "peek") setView("list");
    setMine(b.dataset.mylist);
  });
  el.cards.addEventListener("click", (e) => {
    const b = e.target.closest("[data-star]");
    if (b) toggleStar(projectById(b.dataset.star));
  });
  const act = {
    changed: () => { setMine("changed"); el.cards.focus({ preventScroll: true }); },   // the button just left
    all: () => { setMine(null); el.cards.focus({ preventScroll: true }); },
    more: () => { mineMore = true; render(); },
    gone: () => { MyList.dropStars(mineData("list").gone); render(); },
    place: () => openPlaceForm(true),
    cancel: () => openPlaceForm(false),
    undo: () => { mineAdded.undo(); mineAdded = null; render(); syncStars(); },
    copy: (b) => {
      const { places } = MyList.read();
      if (!places.length) return copyList(false);
      Share.menu(b, [
        { id: "both", label: "Projects and places", note: `Anyone with the link can see where ${places.length === 1 ? `${places[0].name} is` : "your places are"}`, onSelect: () => copyList(true) },
        { id: "projects", label: "Projects only", onSelect: () => copyList(false) },
      ], { label: "Copy my list" });
    },
    me: () => {
      const status = document.getElementById("mlplace-status");
      if (!navigator.geolocation) { status.textContent = "This browser can’t share your location."; return; }
      status.textContent = "Finding you…";
      navigator.geolocation.getCurrentPosition(
        (pos) => savePlace({ lat: pos.coords.latitude, lng: pos.coords.longitude, label: "My location" }),
        () => { status.textContent = "Couldn’t get your location. Check that location access is allowed for this site."; },
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
    },
  };
  el.panel.addEventListener("click", (e) => {
    const b = e.target.closest("[data-ml]");
    if (b) return act[b.dataset.ml](b);
    const chip = e.target.closest("[data-place]");
    if (!chip) return;
    const i = +chip.dataset.place, x = MyList.read().places[i];
    if (!x) return;
    Share.menu(chip, [
      { id: "show", label: "Show on the map", onSelect: () => { if (Sheets.phone()) setView("map"); showPlace(x); } },
      { id: "remove", label: "Remove", onSelect: () => { MyList.removePlace(i); render(); } },
    ], { label: x.name });
  });
  document.getElementById("mlplace").addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = document.getElementById("mlplace-status");
    const text = document.getElementById("mlplace-address").value.trim();
    if (!text) { status.textContent = "Type an address first."; return; }
    status.textContent = "Looking that up…";
    const hit = await geocode(text);
    if (hit) savePlace(hit);
    else status.textContent = "Couldn’t find that address. Try adding N, S, E or W.";
  });
  // Another tab, or a project page this one comes back from, may have changed the list.
  const refresh = () => { if (state.mine) render(); else { syncStars(); drawMine(null); } };
  window.addEventListener("storage", (e) => { if (e.key === MyList.KEY || e.key === null) refresh(); });
  window.addEventListener("pageshow", (e) => { if (e.persisted) refresh(); });
  // A copied list pasted into a tab that already has the map open.
  window.addEventListener("hashchange", () => { const copied = MyList.takeLink(); if (copied) { addCopied(copied); render(); } });
}

// Once the data is in: ids that moved, then this visit's look at the map.
function startMine() {
  if (!listOn()) return;
  MyList.follow(new Set(state.projects.map((p) => p.id)), resolveId);
  MyList.look("all", state.projects, builtIso());
}

// ---- map <-> list highlighting --------------------------------------------

let hovered = null;

function setHover(id, from) {
  prefetchFull(id);
  if (hovered === id) return;
  if (map && map.getSource("projects")) {
    if (hovered) map.setFeatureState({ source: "projects", id: hovered }, { hover: false });
    if (id) map.setFeatureState({ source: "projects", id }, { hover: true });
  }
  if (from === "map") {
    el.cards.querySelectorAll(".card.is-hover").forEach((c) => c.classList.remove("is-hover"));
    if (id) {
      const card = el.cards.querySelector(`.card[data-id="${CSS.escape(id)}"]`);
      if (card) card.classList.add("is-hover");
    }
  }
  hovered = id;
}

// The open project keeps a dark ring on the map. setData() clears feature
// state, so this runs after every redraw.
function markSelected() {
  if (!map || !map.getSource("projects")) return;
  map.removeFeatureState({ source: "projects" });
  if (state.selected) map.setFeatureState({ source: "projects", id: state.selected }, { selected: true });
  hovered = null;
}

// ---- "N projects in view" ---------------------------------------------------

function drawInView() {
  const box = document.getElementById("inview");
  if (!box) return;
  if (!map || !map.getSource("projects") || !state.list) {
    box.textContent = "";
    return;
  }
  const bounds = map.getBounds();
  const shown = state.mine ? state.onMap : state.list;   // My list folds some rows the map still shows
  const inView = shown.filter((p) => Number.isFinite(p.lng) && bounds.contains([p.lng, p.lat]));
  const homes = unitsOf(inView);
  countText(box,
    !shown.length ? "No matching projects"
      : !inView.length ? "No projects in view"
      : inView.length === shown.length
      ? `All ${plural(inView.length, "project", "projects")} in view`
      : `${plural(inView.length, "project", "projects")}${homes ? ` with ${plural(homes, "home", "homes")}` : ""} in view`);
}

// ---- the map's data: projects as GeoJSON ----------------------------------

function toGeoJson(list, faded = [], changed = null) {
  return {
    type: "FeatureCollection",
    features: list.concat(faded).map((p, i) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [p.lng, p.lat] },
      id: p.id,
      properties: {
        id: p.id,
        name: p.name,
        color: projectColor(p),
        status: p.status,
        stalledFrom: p.status === "Stalled" ? p.stalledFrom || "" : "",
        units: p.units > 0 ? p.units : 0,
        faded: i >= list.length,
        changed: !!changed && changed.has(p),   // ringed (My list, issue 445)
      },
    })),
  };
}

// "How to read this map": a panel over the map, opened by the ? button.
function wireHowTo() {
  const button = document.getElementById("how-to-read");
  const panel = document.getElementById("howto");
  if (!button || !panel) return;
  const show = (on, returnFocus) => {
    panel.hidden = !on;
    button.setAttribute("aria-expanded", String(on));
    if (on) {
      // Stalled is two entries, one per color, as in the key and the chips.
      document.getElementById("howto-stages").innerHTML = STAGES.flatMap((s) => (s.name !== "Stalled"
        ? [`<li><i style="background:${s.css}"></i>${glossed("stage", s.name, stageName(s.name))}</li>`]
        : Stages.stalled.map((k) => `<li><i style="background:${k.css}"></i>${glossed("stage", s.name, k.label)}</li>`))).join("");
      panel.focus();
    } else if (returnFocus) button.focus();
  };
  button.addEventListener("click", () => show(panel.hidden));
  document.getElementById("howto-close").addEventListener("click", () => show(false, true));
  panel.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.stopPropagation(); show(false, true); }
  });
}
// How each stage is named on screen (issue 194: a pre-development meeting is
// exploring an idea, not applying for anything). Data and URLs keep the keys.
// The words come from brand/brand.json through stages.js, the same everywhere.
function stageName(name) { return Stages.label(name); }

// The card that shows when a dot is hovered or stepped to with [ and ]:
// stage, name, homes and building type, address. Empty lines don't render.
function tipHtml(p) {
  const facts = [
    p.units > 0 ? plural(p.units, "home", "homes") : "",
    typeOf(p) !== UNKNOWN_TYPE ? typeOf(p) : "",
  ].filter(Boolean).join(" · ");
  return `<div class="tipcard">
    <div class="tipcard__stage"><i style="background:${projectCss(p)}"></i>${escapeHtml(Stages.of(p))}</div>
    <div class="tipcard__name">${escapeHtml(p.name)}</div>
    ${facts ? `<div class="tipcard__facts">${escapeHtml(facts)}</div>` : ""}
    ${where(p) ? `<div class="tipcard__where">${escapeHtml(where(p))}</div>` : ""}
  </div>`;
}

const projectById = (id) => state.projects.find((x) => x.id === id);

// A term with a glossary entry becomes a dotted-underlined button (glossary.js).
// kind: "stage", "type", "permitKind" or "permitStatus"; value is the raw data
// value, shown as text unless text is given.
function glossed(kind, value, text = value) {
  const html = escapeHtml(text);
  if (!window.Gloss || !value) return html;
  return Gloss.term(Gloss[kind](value), html);
}

// A term by its glossary id (glossary.json), e.g. glossId("mfte", "MFTE").
function glossId(id, text) {
  const html = escapeHtml(text);
  return window.Gloss ? Gloss.term(id, html) : html;
}

// build.py leaves out fields with no value, so every field here has one.
// ---- provenance: which numbers are estimates ------------------------------

const EST_TITLE = "Estimated from permit records. See About for how.";
const est = (title = EST_TITLE) => `<abbr class="est" title="${escapeHtml(title)}">est.</abbr>`;

// Under Construction from the city's records is inferred from trade permits;
// a stage typed into the sheet is not.
const stageInferred = (p) => p.status === "Under Construction" && /trade permit/i.test(p.stageSource || "");

function unitsNote(p) {
  const src = (p.unitsSource || "").toLowerCase();
  if (src.includes("weekly")) return { text: "From the city’s weekly permit report", estimated: false };
  if (src.includes("monthly")) {
    const asOf = /as of (\d{4}-\d{2}-\d{2})/.exec(p.unitsSource || "");
    return {
      text: `From the city’s monthly report${asOf ? `, last updated ${apDate(asOf[1])}` : ""}; may have changed`,
      estimated: true,
    };
  }
  if (src.includes("description")) return { text: "From the permit description", estimated: false };
  if (src.includes("checklist")) return { text: "From the SEPA environmental checklist", estimated: false };
  if (src.includes("plat map") && src.includes("estimated"))
    return { text: "Estimated from the plat’s lots, less the house already there", estimated: true };
  if (src.includes("plat map")) return { text: "From the city’s plat map (lots on the plat)", estimated: false };
  return null;
}

// Incentives received (issue 139), as solid tags in the program's color at
// the top of the page, and as a section of plain-English lines. The outlined
// designation tags below say where a project could apply; these say it has.
function incentiveTags(p) {
  const list = incentivesOf(p);
  if (!list.length) return "";
  return `<ul class="itags" aria-label="Incentives">${list.map((e) =>
    `<li class="no-num${e.status === "applied" ? " is-applied" : ""}" style="--inc:var(${INCENTIVES[e.program].color})">${
      glossId(INCENTIVES[e.program].gloss, incentiveName(e))}${e.status === "applied" ? " <span>applied</span>" : ""}</li>`).join("")}</ul>`;
}

// Share, copy link and report a correction: icon buttons in the project's top bar.
function correctionMail(p) {
  const url = Share.projectUrl(p.id);
  const subject = `Correction: ${p.name} (${p.id})`;
  const body = [
    `Project: ${p.name}`,
    `Page: ${url}`,
    state.builtAt ? `Data as of: ${apDate(state.builtAt)}` : "",
    "",
    "What's wrong:",
    "",
    "What it should say:",
    "",
    "Source, if you have one:",
    "",
  ].filter((line, i, all) => line !== "" || all[i - 1] !== "").join("\n");
  return `mailto:spokanerising@gmail.com?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

function drawDetailTools(p) {
  const box = document.getElementById("detail-tools");
  if (!box) return;
  box.innerHTML = `${listOn() ? `<button type="button" class="mlsave" data-save-project></button>` : ""}
    <button type="button" class="iconbtn" data-share-project aria-label="Share this project" aria-haspopup="menu" aria-expanded="false">${Share.icon("share")}</button>
    <button type="button" class="iconbtn" data-copy-project aria-label="Copy link to this project">${Share.icon("link")}</button>
    <a class="iconbtn" data-correction href="${escapeHtml(correctionMail(p))}" aria-label="${window.SIPSuggest ? "Suggest an edit" : "Report a correction"}">${Share.icon(window.SIPSuggest ? "pencil" : "mail")}</a>
    <a class="iconbtn" data-print-project href="/p/${encodeURIComponent(p.id)}/?print" target="_blank" rel="noopener" aria-label="Print this project">${Share.icon("print")}</a>`;
  // The editor's pencil, only in a signed-in browser (editor.js).
  if (window.SIPEditor) window.SIPEditor.tools(p, box);
  const save = box.querySelector("[data-save-project]");
  if (save) {
    drawSave(save, MyList.has(p.id));
    save.addEventListener("click", () => toggleStar(p));
  }
  box.querySelector("[data-share-project]").addEventListener("click", (e) => Share.share(e.currentTarget, projectShare(p)));
  box.querySelector("[data-copy-project]").addEventListener("click", async () => {
    const url = Share.projectUrl(p.id);
    if (await Share.copyText(url)) Share.toast(`Link to ${p.name} copied`);
    else Share.toast(`Copy this link: ${url}`, 8000);
  });
  // Readers' suggestions and photos (issue 269, suggest.js): the panel's two
  // buttons and the envelope open the form; without it, the envelope emails.
  if (window.SIPSuggest) {
    box.querySelector("[data-correction]")?.addEventListener("click", (e) => { e.preventDefault(); SIPSuggest.open(p, false); });
    el.detail.querySelectorAll("[data-suggest-act]").forEach((b) => {   // onclick: the tools can be redrawn
      b.onclick = () => SIPSuggest.open(p, b.dataset.suggestAct === "photo");
    });
  }
}

// ---- the project panel (issue 164) -------------------------------------------
//
// A lean look: kicker, name, stage, picture, key numbers and incentive tags
// (issue 231: no by-line or outside map links), then the full record, loaded straight away from the
// project page's facts (pages.py writes /p/<id>/full.html).

// Key numbers in the lean panel (issue 164): homes, stories, and distance to
// frequent transit. Shows with at least one.
function statStrip(p) {
  const fieldNum = (label) => {
    const f = (p.fields || []).find((x) => x.label === label);
    const n = f ? Number(String(f.value).replace(/[^0-9.]/g, "")) : NaN;
    return Number.isFinite(n) && n > 0 ? n : null;
  };
  const stats = [];
  if (p.units > 0) {
    const note = unitsNote(p);
    stats.push([numberWithCommas(p.units), p.units === 1 ? "home" : "homes", note && note.estimated ? note.text : ""]);
  }
  const stories = p.stories > 0 ? p.stories : fieldNum("Stories");
  if (stories) stats.push([numberWithCommas(stories), stories === 1 ? "story" : "stories"]);
  const rank = projectRank(p);
  if (rank) stats.push([`${rank.tied ? "=" : ""}${ordinal(rank.n)}`, rank.hood ? `largest in ${rank.hood}` : "largest in the pipeline", "",
    `${rank.tied ? "Tied for " : ""}${ordinal(rank.n)}-largest of ${rank.of} projects ${rank.hood ? `in ${rank.hood}’s` : "in Spokane’s"} pipeline (applied, approved or under construction), by homes`]);
  else if (Number.isFinite(p.transitMiles)) {
    stats.push([p.transitMiles < 0.1 ? "<0.1 mi" : `${p.transitMiles.toFixed(1)} mi`, "to frequent transit"]);
  }
  if (!stats.length) return "";
  return `<dl class="pstats">${stats.map(([n, label, estTitle, title]) =>
    `<div class="pstat"${title ? ` title="${escapeHtml(title)}"` : ""}><dt>${escapeHtml(label)}</dt><dd><b class="num">${escapeHtml(n)}</b>${estTitle ? ` ${est(estTitle)}` : ""}</dd></div>`).join("")}</dl>`;
}

// Rank by homes among projects in the pipeline (applied, approved, under
// construction): top 10 citywide, else top 3 in its neighborhood. The same
// rule as pages.py rank_of(), which writes it on the project's page.
const RANK_PIPELINE = ["Applied", "Approved", "Under Construction"];
function projectRank(p) {
  if (!RANK_PIPELINE.includes(p.status) || !(p.units > 0)) return null;
  const pool = state.projects.filter((q) => RANK_PIPELINE.includes(q.status) && q.units > 0);
  const place = (list) => ({ n: list.filter((q) => q.units > p.units).length + 1, tied: list.filter((q) => q.units === p.units).length > 1, of: list.length });
  const city = place(pool);
  if (city.n <= 10) return { ...city, hood: null };
  const hood = p.neighborhoodCouncil;
  const local = pool.filter((q) => hood && q.neighborhoodCouncil === hood);
  if (local.length < 3) return null;
  const here = place(local);
  return here.n <= 3 ? { ...here, hood } : null;
}
const ordinal = (n) => `${n}${n % 100 >= 10 && n % 100 <= 20 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th"}`;

// The picture box: the project's image, the satellite view and (from #88
// phase 6) Street View. With more than one, readers flip between them with
// tabs; the image comes first when there is one. Only the view on show is
// drawn, so the satellite map starts only when its tab is open.
const VIEW_LABEL = { image: "Image", satellite: "Satellite", street: "Street View" };
const MONTHS = ["January", "February", "March", "April", "May", "June", "July",
                "August", "September", "October", "November", "December"];

function pictureViews(p) {
  const views = [];
  if (p.imageUrl) views.push("image");
  if (Number.isFinite(p.lat) && Number.isFinite(p.lng)) views.push("satellite");
  // Street View needs the page key (projects.json) and a panorama near the
  // point (streetview.py). Never the first view, so the page loads nothing
  // from Google until a reader opens the tab.
  if (state.streetViewKey && p.svPano && views.length) views.push("street");
  return views;
}

function viewFrame(p, view) {
  if (view === "image") {
    return {
      html: Share.photo(p.imageUrl, `Rendering of ${p.name}`, "(max-width: 860px) 100vw, 480px"),
      caption: p.imageCredit ? `Image: ${escapeHtml(p.imageCredit)}` : "",
    };
  }
  if (view === "street") {
    const q = new URLSearchParams({ key: state.streetViewKey, pano: p.svPano, heading: p.svHeading ?? 0, pitch: 5, fov: 80 });
    const m = /^(\d{4})-(\d{2})/.exec(p.svDate || "");
    const when = m ? `, ${MONTHS[+m[2] - 1]} ${m[1]}` : "";
    return {
      html: `<iframe class="pview__street" src="https://www.google.com/maps/embed/v1/streetview?${escapeHtml(q.toString())}" title="Google Street View of the site of ${escapeHtml(p.name)}" allowfullscreen referrerpolicy="strict-origin-when-cross-origin"></iframe>`,
      caption: `Google Street View${when}. It may show the site before work began.`,
    };
  }
  return {
    html: `<div class="sitemap__map" id="site-map" role="img" aria-label="Satellite view of the site of ${escapeHtml(p.name)}"></div>`,
    caption: `Satellite view of the site; the ring marks the map point. ${SATELLITE_CREDIT}`,
  };
}

function pictureBox(p) {
  const views = pictureViews(p);
  if (!views.length) return "";
  const first = views[0];
  const frame = viewFrame(p, first);
  const tabs = views.length > 1
    ? `<div class="pview__tabs" role="tablist" aria-label="Picture">${views.map((v) =>
        `<button type="button" role="tab" id="pview-tab-${v}" data-view="${v}" aria-controls="pview-frame" aria-selected="${v === first}" tabindex="${v === first ? 0 : -1}">${VIEW_LABEL[v]}</button>`).join("")}</div>`
    : "";
  return `<figure class="pfig pview" data-view="${first}">
      ${tabs}
      <div class="pview__frame" id="pview-frame"${tabs ? ` role="tabpanel" aria-labelledby="pview-tab-${first}"` : ""}>${frame.html}</div>
      <figcaption>${frame.caption}</figcaption>
    </figure>`;
}

function showView(p, view) {
  const fig = el.detailBody.querySelector(".pview");
  if (!fig || fig.dataset.view === view) return;
  stopSiteView();
  const frame = viewFrame(p, view);
  fig.dataset.view = view;
  const box = fig.querySelector(".pview__frame");
  box.innerHTML = frame.html;
  if (box.hasAttribute("role")) box.setAttribute("aria-labelledby", `pview-tab-${view}`);
  fig.querySelector("figcaption").innerHTML = frame.caption;
  fig.querySelectorAll("[role=tab]").forEach((t) => {
    const on = t.dataset.view === view;
    t.setAttribute("aria-selected", String(on));
    t.tabIndex = on ? 0 : -1;
  });
  if (view === "satellite") startSiteView(p);
}

// A view that can't be drawn (no WebGL for the satellite map) leaves: its tab
// goes, and so does the whole box when nothing is left.
function dropView(view) {
  const fig = el.detailBody.querySelector(".pview");
  if (!fig) return;
  const tab = fig.querySelector(`[role=tab][data-view="${view}"]`);
  const rest = [...fig.querySelectorAll("[role=tab]")].filter((t) => t !== tab);
  if (!rest.length) { fig.remove(); return; }
  tab.remove();
  if (rest.length === 1) fig.querySelector(".pview__tabs").remove();
  if (fig.dataset.view === view) showView(state.projects.find((x) => x.id === state.selected), rest[0].dataset.view);
}

function wirePictureBox(p) {
  const tabs = [...el.detailBody.querySelectorAll(".pview [role=tab]")];
  tabs.forEach((t) => {
    t.addEventListener("click", () => showView(p, t.dataset.view));
    t.addEventListener("keydown", (e) => {
      const live = [...el.detailBody.querySelectorAll(".pview [role=tab]")];
      const i = live.indexOf(t);
      const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: live.length - 1 }[e.key];
      if (to === undefined) return;
      e.preventDefault();
      const next = live[(to + live.length) % live.length];
      next.focus();
      showView(p, next.dataset.view);
    });
  });
  if (el.detailBody.querySelector(".pview")?.dataset.view === "satellite") startSiteView(p);
}

// "146 of 226 homes finished, in 11 of 26 buildings" for a partly finished project (finals.py), or null.
// project_facts.py says the same on the project's page (homes_done()).
function homesDone(p) {
  if (p.status !== "Under Construction" || !p.homesDone || !p.units || p.homesDone >= p.units) return null;
  const n = (x) => x.toLocaleString("en-US");
  return [`${n(p.homesDone)} of ${n(p.units)}`,
    ` homes finished${p.buildingsDone ? `, in ${n(p.buildingsDone[0])} of ${n(p.buildingsDone[1])} buildings` : ""}`];
}

// "Last city filing March 17, 2026. Quiet for nine months." (issue 440), as
// project_facts.py's filing_line() writes it on the project's page.
const SMALL = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
function filingLine(p) {
  if (!p.lastFiling || p.status === "Complete") return "";
  const [y, m, d] = p.lastFiling.split("-").map(Number), now = new Date();
  const n = (now.getFullYear() - y) * 12 + now.getMonth() + 1 - m - (now.getDate() < d ? 1 : 0);
  const quiet = n >= 6 && p.status !== "Stalled" ? ` <b>Quiet for ${n < 10 ? SMALL[n] : n} months.</b>` : "";
  if (!quiet && p.lastFiling === p.statusUpdated) return "";   // the stage line above just gave this date
  return `<p class="track__fresh">Last city filing ${escapeHtml(apDate(p.lastFiling))}.${quiet}</p>`;
}

function projectPage(project, stage, color) {
  const part = homesDone(project);
  // The lean panel (issue 164): a one-screen look. Everything else is in
  // Full details, loaded from the project's own page (pages.py writes
  // /p/<id>/full.html), so the panel and the page never say different things.
  const kicker = [project.buildingType && project.buildingType !== UNKNOWN_TYPE ? glossed("type", project.buildingType) : "Housing project",
    project.middleHousing ? glossed("type", "Middle housing") : ""].filter(Boolean).join(" · ");
  return `
    <p class="kicker pkicker">${kicker}</p>
    <h2>${escapeHtml(project.name)}</h2>
    <p class="detail__where">${escapeHtml(where(project))}</p>

    <div class="track" style="--stage:${color}" role="img" aria-label="Stage: ${escapeHtml(Stages.of(project) + (part ? `, ${part.join("")}` : ""))}">
      ${STAGES.slice(0, part ? 4 : 5).map((_, i) => `<span class="${i <= stage && stage < 5 ? "on" : ""}"></span>`).join("")}${
        part ? `<span class="part" style="--done:${Math.round(100 * project.homesDone / project.units)}%"></span>` : ""}
    </div>
    <p class="track__label"><b>${glossed("stage", project.status, Stages.of(project))}</b>${project.statusUpdated ? `${["Approved", "Complete"].includes(project.status) ? "" : " since"} ${escapeHtml(apDate(project.statusUpdated))}` : ""}${
      stageInferred(project) || (project.statusUpdated && !project.stageSinceExact)
        ? ` ${est(stageInferred(project) ? EST_TITLE : "This date comes from permit records, not from a build that saw the change happen.")}`
        : ""
    }</p>${part ? `<p class="track__done"><b>${part[0]}</b>${part[1]}</p>` : ""}${filingLine(project)}

    ${pictureBox(project)}
    ${window.SIPSuggest ? `<div class="pacts">
      <button type="button" class="pact" data-suggest-act="photo">${Share.icon("camera")}Add a photo</button>
      <button type="button" class="pact" data-suggest-act="edit">${Share.icon("pencil")}Suggest an edit</button></div>` : ""}
    ${statStrip(project)}
    ${incentiveTags(project)}

    <div class="pfull" id="pfull"></div>`;
}

// The satellite view: a small, still MapLibre map of Esri imagery centered
// on the project, drawn live (not saved), with a ring at the map point.
let siteView = null;
function stopSiteView() {
  if (siteView) { try { siteView.remove(); } catch (e) { /* already gone */ } siteView = null; }
}
function startSiteView(p) {
  stopSiteView();
  const box = document.getElementById("site-map");
  if (!box) return;
  if (typeof maplibregl === "undefined") { dropView("satellite"); return; }
  try {
    siteView = new maplibregl.Map({
      container: box,
      style: {
        version: 8,
        sources: { sat: { type: "raster", tiles: [SATELLITE_TILES], tileSize: 256, maxzoom: 19 } },
        layers: [{ id: "paper", type: "background", paint: { "background-color": BRAND["map-bg"] } },
                 { id: "sat", type: "raster", source: "sat" }],
      },
      center: [p.lng, p.lat],
      zoom: 17.6,
      interactive: false,
      attributionControl: false,
      fadeDuration: 0,
    });
    const ring = document.createElement("div");
    ring.className = "sitemap__pin";
    ring.style.setProperty("--stage", stageCss(p.status));
    new maplibregl.Marker({ element: ring }).setLngLat([p.lng, p.lat]).addTo(siteView);
    // MapLibre labels every marker "Map marker"; this one is decoration inside
    // the labelled satellite picture, so screen readers skip it.
    ring.removeAttribute("aria-label");
    ring.setAttribute("aria-hidden", "true");
  } catch (error) {
    console.warn(error);
    dropView("satellite");
  }
}

// ---- Full details, in place (issue 164 follow-up) --------------------------------
//
// Opening a project loads /p/<id>/full.html (written by pages.py from the
// same code as the project's own page) under the lean look straight away, so
// a tap on a pin shows everything. Wider screens: the panel is wide enough
// for the tables. Section headings stay pinned while their section scrolls.
let fullFor = null;          // the project whose details are in the panel
let fullLoad = null;         // its load, so a section link can wait for it
const FULL_SECTIONS = ["building", "incentives", "people", "progress", "permits", "documents", "site", "neighborhood", "news"];
// Printing shows every permit, folded or not.
window.addEventListener("beforeprint", () => document.querySelectorAll(".ptable__all").forEach((d) => (d.open = true)));

function wireFull(p) {
  document.body.dataset.full = "open";
  fullFor = null;
  pinUnderBar();
  if (!Sheets.phone()) requestAnimationFrame(() => map && map.resize());
  fullLoad = loadFull(p);
}
const openFull = () => fullLoad || Promise.resolve();

// Glossary links in the loaded HTML become the panel's pop-up terms, and
// links out open in a new tab like the rest of the panel.
function adoptFull(box) {
  if (window.Gloss) {
    box.querySelectorAll('a.gterm[href^="/glossary#g-"]').forEach((a) => {
      const t = document.createElement("template");
      t.innerHTML = Gloss.term(decodeURIComponent(a.getAttribute("href").slice("/glossary#g-".length)), a.innerHTML);
      a.replaceWith(t.content);
    });
  }
  box.querySelectorAll('a[href^="http"]').forEach((a) => { a.target = "_blank"; a.rel = "noopener"; });
}

// Full details load as soon as a pointer rests on a project (issue 234), so
// they're usually there by the time it's opened. One fetch per project.
const fullCache = new Map();
let fullHoverTimer = 0;
function fetchFull(id) {
  if (!fullCache.has(id)) {
    fullCache.set(id, fetch(`/p/${encodeURIComponent(id)}/full.html`)
      .then((res) => (res.ok ? res.text() : null))
      .then((html) => { if (!html) fullCache.delete(id); return html; }, () => { fullCache.delete(id); return null; }));
  }
  return fullCache.get(id);
}
function prefetchFull(id) {
  clearTimeout(fullHoverTimer);
  if (id && !fullCache.has(id)) fullHoverTimer = setTimeout(() => fetchFull(id), 150);
}

async function loadFull(p) {
  const box = document.getElementById("pfull");
  if (!box || (fullFor === p.id && box.querySelector(".pfull__body"))) return;
  box.setAttribute("aria-busy", "true");
  box.innerHTML = '<p class="pfull__note">Loading the full details…</p>';
  const html = await fetchFull(p.id);
  if (state.selected !== p.id || !document.contains(box)) return;   // another project opened meanwhile
  box.removeAttribute("aria-busy");
  if (!html || !html.includes("pfull__body")) {
    box.innerHTML = `<p class="pfull__note">The full details didn’t load. <a href="/p/${encodeURIComponent(p.id)}/">Open the project’s own page</a>.</p>`;
    return;
  }
  box.innerHTML = html;
  fullFor = p.id;
  adoptFull(box);
  if (window.SIPSuggest) SIPSuggest.adopt(box, p);
}

// Section headings pin just under the panel's top bar.
function pinUnderBar() {
  const bar = el.detail.querySelector(".detail__bar");
  if (!bar) return;
  const top = (parseFloat(getComputedStyle(bar).top) || 0) + bar.offsetHeight;
  el.detail.style.setProperty("--bar-h", `${Math.round(top)}px`);
}
window.addEventListener("resize", () => { if (!el.detail.hidden) pinUnderBar(); });

function select(id, flyTo, fromHistory = false) {
  const project = state.projects.find((p) => p.id === id);
  if (!project) return;

  const wasOpen = !!state.selected;
  const hash = location.hash;                    // read before writeUrl can change the address
  // Where focus goes back to when the project closes (a list row, the map).
  const from = document.activeElement;
  if (!wasOpen || !el.detail.contains(from)) {
    detailOpener = from && from !== document.body && !el.detail.contains(from) ? from : null;
  }
  state.selected = id;
  markSelected();
  if (!fromHistory) writeUrl(!wasOpen); // a new history step when a project opens, so Back closes it

  el.cards.querySelectorAll(".card").forEach((card) => {
    card.classList.toggle("is-active", card.dataset.id === id);
  });

  // A stalled project's track shows how far it got, in gray (issue 194).
  const stage = indexOf(project.status === "Stalled" && project.stalledFrom ? project.stalledFrom : project.status);
  const color = projectCss(project);

  el.detailBody.innerHTML = projectPage(project, stage, color);

  drawDetailTools(project);
  wireFull(project);

  const wasHidden = el.detail.hidden;
  el.detail.hidden = false;
  el.detail.dataset.url = Share.projectUrl(project.id);   // printed at the foot
  el.detail.scrollTop = 0;
  document.body.dataset.detail = "open";
  if (wasHidden) Sheets.detailOpened();
  wirePictureBox(project);  // once the panel is showing, so the satellite view knows its size
  pinUnderBar();
  syncDetailInert();
  syncTitle();
  // Focus moves to Close for keyboard and screen-reader users; after a tap or
  // a page load, skip the ring so the panel doesn't open with a teal box.
  const close = document.getElementById("detail-close");
  close.classList.toggle("no-ring", !lastInputWasKey);
  close.addEventListener("blur", () => close.classList.remove("no-ring"), { once: true });
  close.focus();

  if (flyTo) flyToProject(project);
  // A link to a section (?p=…#permits) scrolls the project to it.
  // Sections live in Full details (issue 164), so a link to one opens it.
  const want = hash.length > 1 ? hash.slice(1) : "";
  const target = want && el.detailBody.querySelector(`[id="${CSS.escape(want)}"]`);
  if (target) requestAnimationFrame(() => target.scrollIntoView({ block: "start" }));
  else if (FULL_SECTIONS.includes(want)) {
    openFull().then(() => {
      const t = el.detailBody.querySelector(`[id="${CSS.escape(want)}"]`);
      if (t) requestAnimationFrame(() => t.scrollIntoView({ block: "start" }));
    });
  }
}

// Fly after the layout settles: on wide screens the detail column opens and the
// map narrows, and flying first would leave the project off-center.
function flyToProject(project) {
  if (!map || !Number.isFinite(project.lng)) return;
  const go = () =>
    map.flyTo({ center: [project.lng, project.lat], zoom: Math.max(map.getZoom(), 15), speed: 0.9 });
  requestAnimationFrame(() => requestAnimationFrame(() => {
    map.resize();
    go();
  }));
}

// ---- collapsible project list (wide screens) -------------------------------

function setPanel(open, remember = true) {
  document.body.dataset.panel = open ? "open" : "closed";
  const button = document.getElementById("panel-toggle");
  const label = open ? "Hide project list" : "Show project list";
  button.setAttribute("aria-expanded", String(open));
  button.setAttribute("aria-label", label);
  button.title = label;
  if (remember) {
    try {
      localStorage.setItem("panel", open ? "open" : "closed");
    } catch (error) {
      /* the choice just does not persist */
    }
  }
}

function wirePanelToggle() {
  let saved = "open";
  try {
    saved = localStorage.getItem("panel") || "open";
  } catch (error) {
    /* private browsing */
  }
  setPanel(saved !== "closed", false);
  document.getElementById("panel-toggle").addEventListener("click", () =>
    setPanel(document.body.dataset.panel === "closed")
  );
}

let detailOpener = null;

// When the project covers the whole screen (phones), everything behind it is
// made inert: Tab, screen readers and taps stay in the project instead of
// wandering through controls hidden underneath (WCAG 2.4.11, 2.4.3). Where the
// panel sits beside or over part of the map, the map stays usable.
const inerted = [];
const KEEP_LIVE = ".glosspop, .menu, .toast, .tip-label, dialog, script, style";
function coversScreen() {
  if (el.detail.hidden) return false;
  const r = el.detail.getBoundingClientRect();
  return r.left <= 1 && r.width >= window.innerWidth - 1;
}
function syncDetailInert() {
  // Phones (issue #45): an open project hides the list sheet under it, and at
  // full height the map and header too; the tab bar stays live.
  if (Sheets.phone() && document.body.dataset.filters !== "open") {
    inerted.splice(0).forEach((n) => n.removeAttribute("inert"));
    if (el.detail.hidden) return;
    const hide = [el.panel];
    if (Sheets.detailAt === "full") hide.push(document.querySelector(".mapwrap"), document.querySelector(".masthead"));
    hide.forEach((n) => { if (n && !n.hasAttribute("inert")) { n.setAttribute("inert", ""); inerted.push(n); } });
    return;
  }
  if (document.body.dataset.filters === "open" && Sheets.phone()) return;
  const want = coversScreen();
  if (!want) {
    inerted.splice(0).forEach((n) => n.removeAttribute("inert"));
    return;
  }
  if (inerted.length) return;
  for (let node = el.detail; node && node !== document.body; node = node.parentElement) {
    for (const sib of node.parentElement.children) {
      if (sib === node || sib.hasAttribute("inert") || sib.matches(KEEP_LIVE)) continue;
      sib.setAttribute("inert", "");
      inerted.push(sib);
    }
  }
}
window.addEventListener("resize", () => syncDetailInert());

// Tablet widths: the panel floats over part of the map, so Tab wraps around
// inside it rather than reaching controls hidden underneath. The visible map
// still takes clicks; Escape or × closes the panel.
document.addEventListener("keydown", (e) => {
  if (e.key !== "Tab" || el.detail.hidden || document.querySelector(".menu, dialog[open]")) return;
  if (getComputedStyle(el.detail).position !== "fixed") return;
  const stops = [...el.detail.querySelectorAll('a[href], button:not([disabled]), input, select, textarea, summary, [tabindex]:not([tabindex="-1"])')]
    .filter((n) => n.getClientRects().length && !n.closest("[hidden], [inert]"));
  if (!stops.length) return;
  const first = stops[0], last = stops[stops.length - 1], at = document.activeElement;
  if (!el.detail.contains(at)) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
  else if (e.shiftKey && at === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && at === last) { e.preventDefault(); first.focus(); }
});

// ---- keyboard shortcuts (issue 233) ---------------------------------------
//
// / search (wired in wireSuggest), Esc close, j / k the next or previous
// project in the list, ? this card. Never while typing in a field, with a
// menu or dialog open, or with a modifier key held.
const SHORTCUTS = [["/", "Search"], ["j", "Next project in the list"], ["k", "Previous project in the list"],
  ["Esc", "Close the project or menu"], ["?", "Show these shortcuts"]];
function stepProject(by) {
  const list = state.list || [];
  if (!list.length) return;
  const at = list.findIndex((p) => p.id === state.selected);
  const next = list[at < 0 ? (by > 0 ? 0 : list.length - 1) : Math.min(list.length - 1, Math.max(0, at + by))];
  if (!next || next.id === state.selected) return;
  select(next.id, true);
  const card = el.cards.querySelector(`.card[data-id="${CSS.escape(next.id)}"]`);
  if (card) card.scrollIntoView({ block: "nearest" });
}
function showShortcuts() {
  let d = document.getElementById("shortcuts");
  if (!d) {
    d = document.createElement("dialog");
    d.id = "shortcuts";
    d.className = "shortcuts";
    d.setAttribute("aria-labelledby", "shortcuts-hed");
    d.innerHTML = `<h2 id="shortcuts-hed">Keyboard shortcuts</h2>
      <dl>${SHORTCUTS.map(([k, what]) => `<div><dt><kbd>${k}</kbd></dt><dd>${what}</dd></div>`).join("")}</dl>
      <p>On the map itself: arrow keys pan, + and − zoom, [ and ] step through the projects in view.</p>
      <form method="dialog"><button class="btn">Close</button></form>`;
    d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
    document.body.append(d);
  }
  d.showModal();
}
document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey || e.defaultPrevented) return;
  if (e.target.closest("input, textarea, select, [contenteditable], .maplibregl-canvas")) return;
  if (document.querySelector(".menu, dialog[open]")) return;
  if (e.key === "?") { e.preventDefault(); showShortcuts(); }
  else if (e.key === "j" || e.key === "k") { e.preventDefault(); stepProject(e.key === "j" ? 1 : -1); }
});

// Close from the × or Escape, and put focus back where it came from: the row
// (redrawn rows are found again by id) or the map.
function closeDetailAndReturn() {
  const id = state.selected;
  closeDetail();
  let target = detailOpener && document.contains(detailOpener) ? detailOpener : null;
  if (!target && id) target = el.cards.querySelector(`.card[data-id="${CSS.escape(id)}"]`);
  detailOpener = null;
  if (target) target.focus({ preventScroll: false });
}

function closeDetail(fromHistory = false) {
  document.body.dataset.full = "closed";
  stopSiteView();
  el.detailBody.querySelector(".pview__street")?.remove();   // Google stops with the panel
  el.detail.hidden = true;
  document.body.dataset.detail = "closed";
  Sheets.detailClosed();
  syncDetailInert();
  syncTitle();
  state.selected = null;
  el.cards.querySelectorAll(".card").forEach((c) => c.classList.remove("is-active"));
  markSelected();
  if (!fromHistory) writeUrl();
}

// ---- shareable links ---------------------------------------------------------
//
// The address bar always describes the current view, so copying it shares it:
//   ?p=<project id>  &q=<search>  &stage=applied,approved  &type=middle | duplex,townhomes
//   &size=20-99,100  &filed=30,90  &since=30  &district=2  &hood=logan,riverside
//   &transit=quarter  &zone=rmf,cc2  &density=50,100  &desig=historic,oz  &mfte=stia
//   &near=47.65750,-117.42330,0.5
//   &list=mine (the reader's own My list, from their browser)
//   &nearlabel=10 N Post St  &layer=rent-burden  &lines=historic,oz  &sort=homes  &view=list
// Each filter lists the options that are ticked ("none" if none are).
// Anything at its default is left out. Opening a project adds a history step
// (so Back closes it); filter changes just replace the current address.
//
// Links shared before the filters became checklists still work: ?time=filed:90
// and ?place=district:2 / ?place=hood:Logan are read and rewritten.

const FILTER_ORDER = ["stage", "type", "size", "filed", "since", "district", "hood", "transit", "zone", "density", "desig", "mfte", "incentive"];

function urlFromState() {
  const params = new URLSearchParams();
  if (state.selected) params.set("p", state.selected);
  if (state.query.trim()) params.set("q", state.query.trim());
  if (state.who) params.set("who", state.who);
  FILTER_ORDER.forEach((key) => {
    if (!filterOn(key)) return;
    const on = FILTERS[key].opts.filter((o) => state.sel[key].has(o.key)).map((o) => o.key);
    const middle = MIDDLE_TYPES.map(slug);
    const isMiddle = key === "type" && on.length === middle.length && middle.every((k) => on.includes(k));
    params.set(FILTERS[key].param, isMiddle ? "middle" : on.join(",") || "none");
  });
  if (state.near && !state.near.mine) {
    params.set("near", `${state.near.lat.toFixed(5)},${state.near.lng.toFixed(5)},${state.near.miles}`);
    if (state.near.label) params.set("nearlabel", state.near.label);
  }
  if (state.mine === "mine") params.set("list", "mine");
  if (state.shade) params.set("layer", state.shade);
  if (state.lines.size) params.set("lines", LINES.filter((l) => state.lines.has(l.key)).map((l) => l.key).join(","));
  if (state.sort !== "recent") params.set("sort", state.sort);
  if (document.body.dataset.view === "list") params.set("view", "list");
  const query = params.toString().replace(/%3A/g, ":").replace(/%2C/g, ",");
  const path = location.pathname.startsWith("/p/") ? "/" : location.pathname;   // leaving Full details
  return `${path}${query ? `?${query}` : ""}`;
}

let urlReady = false; // don't write the address until it has been read

// The browser tab names what's on screen: an open project, or the one or two
// neighborhoods or districts the map is narrowed to (WCAG 2.4.2).
const SITE_TITLE = "Spokane in Progress";
function syncTitle() {
  let title = SITE_TITLE;
  const open = state.selected && !el.detail.hidden && projectById(state.selected);
  if (open) title = `${open.name} · ${SITE_TITLE}`;
  else if (state.who && whoInfo(state.who)) title = `${whoInfo(state.who).name} · ${SITE_TITLE}`;
  else {
    for (const key of ["hood", "district"]) {
      if (!FILTERS[key] || !state.sel[key] || !filterOn(key) || !state.sel[key].size || state.sel[key].size > 2) continue;
      const names = FILTERS[key].opts.filter((o) => state.sel[key].has(o.key)).map((o) => o.label);
      if (names.length) { title = `${names.join(" and ")} · ${SITE_TITLE}`; break; }
    }
  }
  if (document.title !== title) document.title = title;
}

function writeUrl(push = false) {
  if (!urlReady) return;
  syncTitle();
  const next = urlFromState();
  if (next === `${location.pathname}${location.search}`) return;
  history[push ? "pushState" : "replaceState"]({}, "", next);
  Memory.saveUrl();
}

// Old single-choice links, as ticks in the new checklists.
const LEGACY_TIME = {
  "filed:30": ["filed", ["30"]], "filed:90": ["filed", ["30", "90"]], "filed:365": ["filed", ["30", "90", "365"]],
  "filed:old": ["filed", ["730", "old"]], "filed:none": ["filed", ["unknown"]],
  "stage:30": ["since", ["30"]], "stage:90": ["since", ["30", "90"]], "stage:365": ["since", ["30", "90", "365"]],
};

// A link to a project id that's gone. Ids come from a permit number
// ("city-b2604501bldc"), and an id can change: an older permit joins the
// project, or an anchor joins it to another. Open whichever project now
// carries that permit; null if none does.
function resolveId(id) {
  if (!id || state.projects.some((p) => p.id === id)) return id;
  const permit = String(id).replace(/^(city|monthly)-/, "").toUpperCase();
  if (permit.length < 8) return null;
  const match = state.projects.find((p) => (p.permitNumbers || []).some((n) => {
    const u = String(n).toUpperCase();
    return u === permit || u.startsWith(permit);
  }));
  return match ? match.id : null;
}

function readUrl() {
  const params = new URLSearchParams(location.search);
  const list = (key) => (params.get(key) || "").split(",").map((v) => v.trim()).filter(Boolean);

  state.query = params.get("q") || "";
  el.search.value = state.query;
  state.who = whoInfo(params.get("who") || "") ? params.get("who") : null;

  const wanted = {};
  FILTER_ORDER.forEach((key) => {
    const F = FILTERS[key];
    if (params.has(F.param)) wanted[key] = list(F.param);
  });
  // ?mfte=contract (before issue 139) is now every MFTE term under Incentives.
  if (wanted.mfte && wanted.mfte.includes("contract")) {
    if (!wanted.incentive) wanted.incentive = ["mfte8", "mfte12", "mfte20", "mfte"];
    wanted.mfte = wanted.mfte.filter((k) => k !== "contract");
    if (!wanted.mfte.length) delete wanted.mfte;
  }
  const legacyTime = LEGACY_TIME[params.get("time")];
  if (legacyTime && !wanted[legacyTime[0]]) wanted[legacyTime[0]] = legacyTime[1];
  const place = /^(district|hood):(.*)$/s.exec(params.get("place") || "");
  if (place && !wanted[place[1]]) wanted[place[1]] = [place[2] ? (place[1] === "hood" ? slug(place[2]) : place[2]) : "outside"];

  Object.keys(FILTERS).forEach((key) => {
    setAll(key, true);
    const values = wanted[key];
    if (!values || !FILTERS[key].opts.length) return;
    if (values[0] === "none") return setAll(key, false);
    const known = new Set(FILTERS[key].opts.map((o) => o.key));
    const keys = (FILTERS[key].legacy && FILTERS[key].legacy(values)) || values;
    const on = keys.filter((k) => known.has(k));
    if (on.length) state.sel[key] = new Set(on); // nothing recognisable: leave the filter off
  });

  // "Use my location" isn't in the address (#96), so Back keeps it.
  const mine = state.near && state.near.mine ? state.near : null;
  state.near = null;
  const near = list("near").map(Number);
  if (near.length >= 2 && near.slice(0, 2).every(Number.isFinite) && Math.abs(near[0]) <= 90) {
    const miles = RADII.some((r) => r[0] === near[2]) ? near[2] : 0.5;
    nearMiles = miles;
    state.near = { lat: near[0], lng: near[1], miles, label: (params.get("nearlabel") || "a point on the map").slice(0, 80) };
  }
  if (!state.near && mine) state.near = mine;

  state.sort = SORTS[params.get("sort")] ? params.get("sort") : "recent";
  document.getElementById("sort").value = state.sort;

  // My list (issue 445). "Changed" isn't in the address, so Back keeps it.
  if (params.get("list") === "mine") { if (state.mine !== "mine") setMine("mine", { quiet: true }); }
  else if (state.mine === "mine") setMine(null, { quiet: true });

  // Map layers: ?layer=rent-burden&lines=historic,oz
  state.shade = shadeDef(params.get("layer")) ? params.get("layer") : null;
  state.lines = new Set(list("lines").filter((k) => lineDef(k)));
  syncLayers();

  if (params.get("view") === "list") setView("list");
  return params.get("p");
}

// ---- sharing and downloads (share.js does the work) -------------------------


// Press and hold a project in the list (touch screens) for a quick menu:
// open it on the map, share it, or copy its link (issue 116), like a long-press in
// a phone's own lists. A scroll or a lift before half a second is an ordinary
// tap or scroll, and the lift after the menu opens doesn't also open the project.
function wireCardMenu() {
  let timer = null, start = null, fired = false;
  const cancel = () => { clearTimeout(timer); timer = null; start = null; };
  el.cards.addEventListener("pointerdown", (e) => {
    const card = e.target.closest(".card");
    fired = false;
    if (!card || e.pointerType !== "touch") return;
    cancel();
    start = { x: e.clientX, y: e.clientY };
    timer = setTimeout(() => { timer = null; fired = true; cardMenu(card); }, 500);
  });
  el.cards.addEventListener("pointermove", (e) => {
    if (start && Math.hypot(e.clientX - start.x, e.clientY - start.y) > 10) cancel();
  });
  ["pointerup", "pointercancel"].forEach((t) => el.cards.addEventListener(t, cancel));
  el.cards.addEventListener("click", (e) => {
    if (fired && e.target.closest(".card")) { e.stopImmediatePropagation(); e.preventDefault(); fired = false; }
  }, true);
  el.cards.addEventListener("contextmenu", (e) => { if (e.target.closest(".card") && (timer || fired)) e.preventDefault(); });
}
function cardMenu(card) {
  const p = state.projects.find((x) => x.id === card.dataset.id);
  if (!p) return;
  haptic();
  const box = Share.menu(card, [
    { id: "open", label: "Open on map", onSelect: () => select(p.id, true) },
    { id: "share", label: "Share…", onSelect: () => Share.share(card, projectShare(p)) },
    { id: "copy", label: "Copy link", onSelect: async () => {
        const url = Share.projectUrl(p.id);
        if (await Share.copyText(url)) Share.toast(`Link to ${p.name} copied`);
        else Share.toast(`Copy this link: ${url}`, 8000);
      } },
  ], { label: p.name });
  if (!box) return;
  box.classList.add("menu--press");
  card.classList.add("is-pressed");
  // The card stays pressed in while its menu is open.
  const gone = new MutationObserver(() => {
    if (box.isConnected) return;
    card.classList.remove("is-pressed");
    gone.disconnect();
  });
  gone.observe(document.body, { childList: true });
}

function projectShare(p) {
  const place = p.neighborhood || councilOf(p);
  const what = [
    p.units > 0 ? plural(p.units, "home", "homes") : "",
    [Stages.phrase(p.status), place ? `in ${place}` : ""].filter(Boolean).join(" "),
  ].filter(Boolean).join(", ");
  return {
    url: Share.projectUrl(p.id),
    copied: p.name,
    title: `${p.name} · ${Share.SITE_NAME}`,
    text: `${p.name}${what ? `: ${what}` : ""}. Via ${Share.SITE_NAME}`,
  };
}

// The filters in words, from the pills: "Riverside, Middle housing".
function filtersInWords() {
  const bits = [];
  if (state.query.trim()) bits.push(`“${state.query.trim()}”`);
  if (filterOn("stage")) bits.push(stageSummary());
  PICKERS.filter((pk) => pickerAvailable(pk) && pickerOn(pk)).forEach((pk) =>
    bits.push(pk.custom ? `within ${radiusLabel(state.near.miles)} of ${state.near.label}` : pickerSummary(pk))
  );
  if (state.inViewOnly) bits.push("in one part of the map");
  return bits.join(", ");
}

// When the only thing narrowing the map is one neighborhood council or one
// council district, share that area's own page, which previews with its name
// and numbers. Anything else shares the full address of the view.
function areaPageUrl() {
  const others = Object.keys(FILTERS).filter((k) => k !== "hood" && k !== "district" && filterOn(k));
  if (others.length || state.query.trim() || state.near || state.inViewOnly) return null;
  const one = (key) => (filterOn(key) && state.sel[key].size === 1 ? [...state.sel[key]][0] : null);
  const hood = one("hood"), district = one("district");
  if (hood && hood !== "outside" && !filterOn("district")) return Share.hoodUrl(hood);
  if (district && district !== "outside" && !filterOn("hood")) return Share.districtUrl(district);
  return null;
}

function viewShare() {
  const list = state.list || [];
  const homes = unitsOf(list);
  const tally = `${plural(list.length, "project", "projects")}${homes ? ` with ${plural(homes, "home", "homes")}` : ""}`;
  const filters = filtersInWords();
  return {
    url: areaPageUrl() || new URL(urlFromState(), location.href).href,
    copied: "this view",
    title: Share.SITE_NAME,
    text: filters
      ? `Spokane housing projects, ${filters}: ${tally}. Via ${Share.SITE_NAME}`
      : `Spokane’s housing pipeline: ${tally}. Via ${Share.SITE_NAME}`,
  };
}

// Download what the list is showing now: every filter, and "only what's in
// map view" too.
function downloadList(anchor) {
  const list = state.list || [];
  const filtered = list.length !== state.projects.length;
  const date = state.builtAt || new Date();
  const label = `${filtered ? "these " : "all "}${plural(list.length, "project", "projects")}`;
  Share.menu(anchor, [
    { id: "csv", label: "Spreadsheet (CSV)", note: label, onSelect: () => {
        Share.downloadText(Share.projectsCsv(list), Share.filename(filtered ? ["filtered"] : [], "csv", date), "text/csv");
        Share.toast(`Downloaded ${label}`);
      } },
    { id: "geojson", label: "Map data (GeoJSON)", note: "For GIS tools", onSelect: () => {
        const meta = {
          dataAsOf: state.builtAt ? state.builtAt.toISOString() : null,
          view: new URL(urlFromState(), location.href).href,
          filters: filtersInWords() || "none",
        };
        Share.downloadText(Share.projectsGeoJson(list, meta), Share.filename(filtered ? ["filtered"] : [], "geojson", date), "application/geo+json");
        Share.toast(`Downloaded ${label}`);
      } },
  ], { label: "Download" });
}

// "list" or "map". On phones (issue #45) both are always there: "list" is the
// list sheet at full height, "map" is anything lower. The address bar keeps
// ?view=list either way, so old links still open the list.
function setView(view) {
  document.body.dataset.view = view;
  if (Sheets.phone()) {
    if (view === "list" && Sheets.at !== "full") Sheets.set("full");
    if (view === "map" && Sheets.at === "full") Sheets.set("peek");
  }
  Sheets.syncTabs();
}

// ---- the installed app (issue #45, phase 3) ----------------------------------
//
// Opened from the Home Screen, the app picks up where you left it: a launch
// with a bare address brings back last time's filters, sort and layers (not an
// open project) and the map's last view. In Safari a bare address is always
// the plain map, as a shared or typed link should be.
// The phone layout: narrow screens, plus phones held sideways (up to a Pro Max, 932px).
let lastInputWasKey = false;
addEventListener("keydown", (e) => { if (e.key === "Tab" || e.key === "Enter" || e.key === " ") lastInputWasKey = true; }, true);
addEventListener("pointerdown", () => { lastInputWasKey = false; }, true);
const PHONE = "(max-width: 860px), (max-width: 960px) and (max-height: 520px)";

// A light tap you can feel, where the phone allows it (issue 116): Android,
// through navigator.vibrate. iPhones don't let web pages do this (an iOS 18
// switch-control workaround was tried and didn't work on a real iPhone).
// Used sparingly: the sheet settling on a new height, and press-and-hold menus.
function haptic() {
  if (navigator.vibrate) navigator.vibrate(10);
}

const IS_APP = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const Memory = (() => {
  const get = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
  const set = (k, v) => { try { localStorage.setItem(k, v); } catch { /* storage blocked */ } };
  let resumeView = null;
  return {
    // Before the address is read.
    restore() {
      if (!IS_APP || location.search || location.hash) return;
      const last = get("sip-last");
      if (last) history.replaceState(null, "", `${location.pathname}${last}`);
      try { resumeView = JSON.parse(get("sip-view") || "null"); } catch { resumeView = null; }
    },
    // After the map loads: back to where it was.
    resumeMap() {
      if (resumeView && map && Array.isArray(resumeView.c)) map.jumpTo({ center: resumeView.c, zoom: resumeView.z });
      resumeView = null;
    },
    saveUrl() {
      if (!IS_APP) return;
      const params = new URLSearchParams(location.search);
      params.delete("p");
      params.delete("view");
      const q = params.toString();
      set("sip-last", q ? `?${q}` : "");
    },
    saveView() {
      if (!IS_APP || !map) return;
      const c = map.getCenter();
      set("sip-view", JSON.stringify({ c: [+c.lng.toFixed(5), +c.lat.toFixed(5)], z: +map.getZoom().toFixed(2) }));
    },
  };
})();

// Swiping in from the left edge closes an open project, as Back does in iPhone
// apps. Only in the installed app: in Safari that swipe is Safari's own Back,
// which closes the project anyway (opening one adds a history step).
function wireEdgeBack() {
  if (!IS_APP) return;
  let s = null;
  document.addEventListener("touchstart", (e) => {
    if (!Sheets.phone() || el.detail.hidden || e.touches.length !== 1 || e.touches[0].clientX > 24) return;
    s = { x: e.touches[0].clientX, y: e.touches[0].clientY, dx: 0, t: performance.now(), on: false };
  }, { passive: true });
  document.addEventListener("touchmove", (e) => {
    if (!s) return;
    const dx = e.touches[0].clientX - s.x, dy = e.touches[0].clientY - s.y;
    if (!s.on) {
      if (Math.abs(dx) < 10 && Math.abs(dy) < 10) return;
      if (dx <= Math.abs(dy)) { s = null; return; }   // not a sideways swipe
      s.on = true;
      el.detail.classList.add("is-dragging");
    }
    e.preventDefault();
    s.dx = Math.max(0, dx);
    el.detail.style.transform = `translateX(${s.dx}px)`;
  }, { passive: false });
  const end = () => {
    if (!s) return;
    const was = s;
    s = null;
    if (!was.on) return;
    el.detail.classList.remove("is-dragging");
    const fast = was.dx / (performance.now() - was.t) > 0.5;
    if (was.dx > window.innerWidth * 0.3 || (fast && was.dx > 40)) {
      el.detail.style.transform = "translateX(100%)";
      setTimeout(() => { el.detail.style.transform = ""; closeDetailAndReturn(); }, 200);
    } else el.detail.style.transform = "";
  };
  document.addEventListener("touchend", end);
  document.addEventListener("touchcancel", end);
}

// ---- phones: the list and project sheets, and the tab bar (issue #45) ------
//
// Under 861px the map fills the screen. The project list is a sheet over it
// with three heights: "peek" (about a sixth of the screen: the handle, the
// search box and the stage chips), "half" and "full". A project opens in a
// second sheet above it, at "half" so the map shows where it is, or "full".
// Either sheet moves by dragging its handle (or, below full height, the sheet
// itself), and by tapping the handle, which steps through the heights so the
// sheets work without dragging too (WCAG 2.5.7). The arrow keys on a focused
// handle do the same.
const Sheets = (() => {
  const mq = window.matchMedia(PHONE);
  const LIST = ["peek", "half", "full"];
  const DETAIL = ["half", "full"];
  const body = document.body;
  const out = { at: "peek", detailAt: "half" };
  let listBefore = null;      // the list's height before a project opened over it

  out.phone = () => mq.matches;
  const box = () => document.querySelector(".layout").getBoundingClientRect().height;
  // Heights in pixels for each stop, from the space between the top bar and the tab bar.
  function heights(kind) {
    const h = box();
    // Short screens (landscape phones) keep the map's top half in view.
    if (kind === "detail") return { half: Math.round(h < 480 ? h * 0.55 : Math.min(h, Math.max(h * 0.55, 260))), full: Math.round(h) };
    const peek = Math.round(Math.min(h * 0.6, Math.max(window.innerHeight / 6, 132)));
    return { peek, half: Math.round(Math.max(peek + 40, h * 0.5)), full: Math.round(h) };
  }

  function label(kind, stop) {
    if (kind === "detail") return stop === "full" ? "Show the map above the project" : "Show all of the project";
    return { peek: "Show more of the project list", half: "Show the full project list", full: "Show the map" }[stop];
  }

  // How much of the map's bottom the sheets cover. MapLibre is told too, so a
  // project flown to lands in the middle of the map that can be seen.
  function cover() {
    if (!out.phone()) {
      body.style.removeProperty("--cover");
      if (typeof map !== "undefined" && map) map.setPadding(keyCardPadding());
      return;
    }
    const open = !el.detail.hidden;
    const px = open ? heights("detail")[out.detailAt] : heights("list")[out.at];
    const full = px >= box() - 1;
    body.style.setProperty("--cover", `${full ? 0 : px}px`);
    if (typeof map !== "undefined" && map && !full) map.setPadding(out.mapPad(px));
  }

  // The map runs under the frosted top bar and tab bar (issue 116). Their heights,
  // as --top-h and --bot-h, extend the map under them; MapLibre is told too.
  let barsWas = "";
  function bars() {
    const m = document.querySelector(".masthead"), t = document.querySelector(".tabbar");
    return { top: m ? Math.round(m.getBoundingClientRect().height) : 0, bottom: t ? Math.round(t.getBoundingClientRect().height) : 0 };
  }
  out.mapPad = (px) => {
    const b = out.phone() ? bars() : { top: 0, bottom: 0 };
    return { top: b.top, left: 0, right: 0, bottom: px + b.bottom };
  };
  function syncBars() {
    const b = bars();
    if (`${b.top},${b.bottom}` === barsWas) return;
    barsWas = `${b.top},${b.bottom}`;
    body.style.setProperty("--top-h", `${b.top}px`);
    body.style.setProperty("--bot-h", `${b.bottom}px`);
    if (typeof map !== "undefined" && map) map.resize();
  }

  function apply() {
    if (!out.phone()) return;
    syncBars();
    body.style.setProperty("--sheet-h", `${heights("list")[out.at]}px`);
    body.style.setProperty("--detail-h", `${heights("detail")[out.detailAt]}px`);
    body.dataset.sheet = out.at;
    body.dataset.dsheet = out.detailAt;
    document.getElementById("sheet-handle").setAttribute("aria-label", label("list", out.at));
    document.getElementById("detail-handle").setAttribute("aria-label", label("detail", out.detailAt));
    // Below full height the list doesn't scroll; start it at the top.
    if (out.at !== "full") el.panel.scrollTop = 0;
    if (out.detailAt !== "full") el.detail.scrollTop = 0;
    cover();
    if (typeof syncDetailInert === "function") syncDetailInert();
  }

  out.set = (stop) => {
    out.at = stop;
    body.dataset.view = stop === "full" ? "list" : "map";
    apply();
    out.syncTabs();
    if (typeof writeUrl === "function") writeUrl();
  };
  out.setDetail = (stop) => {
    if (stop === "closed") return closeDetailAndReturn();
    out.detailAt = stop;
    apply();
  };

  // A project opening: the list tucks away under it, and comes back on close.
  out.detailOpened = () => {
    if (!out.phone()) return;
    if (listBefore === null) listBefore = out.at;
    out.at = "peek";
    out.detailAt = "half";
    const d = el.detail;
    d.classList.add("is-entering");
    apply();
    requestAnimationFrame(() => requestAnimationFrame(() => d.classList.remove("is-entering")));
  };
  out.detailClosed = () => {
    if (!out.phone()) return;
    if (listBefore !== null) out.at = listBefore;
    listBefore = null;
    body.dataset.view = out.at === "full" ? "list" : "map";
    apply();
    out.syncTabs();
  };

  // The Map and List tabs switch the sheet in place rather than reloading.
  out.syncTabs = () => {
    const tab = body.dataset.view === "list" ? "list" : "map";
    document.querySelectorAll('.tabbar__tab[data-tab="map"], .tabbar__tab[data-tab="list"]').forEach((a) => {
      if (a.dataset.tab === tab) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
  };

  // ---- dragging ----
  function wire(kind) {
    const sheet = kind === "detail" ? el.detail : el.panel;
    const handle = document.getElementById(kind === "detail" ? "detail-handle" : "sheet-handle");
    const stops = kind === "detail" ? DETAIL : LIST;
    const current = () => (kind === "detail" ? out.detailAt : out.at);
    const go = (stop) => (kind === "detail" ? out.setDetail(stop) : out.set(stop));
    let drag = null;
    let movedRecently = false;

    // Past the top or bottom stop the sheet keeps following the finger, with
    // more and more resistance (iOS's rubber band), and springs back on release.
    const RUBBER = (d) => (1 - 1 / (d * 0.55 / 300 + 1)) * 300;
    const FLICK = 0.45;   // px per ms: faster than this moves one stop that way

    const begin = (y) => {
      drag = { y0: y, h0: sheet.getBoundingClientRect().height, moved: false, trail: [{ y, t: performance.now() }] };
    };
    const move = (y) => {
      if (!drag) return;
      const now = performance.now();
      drag.trail.push({ y, t: now });
      while (drag.trail.length > 2 && now - drag.trail[0].t > 100) drag.trail.shift();
      if (!drag.moved && Math.abs(y - drag.y0) < 6) return;
      drag.moved = true;
      sheet.classList.add("is-dragging");
      const hs = heights(kind);
      const lo = kind === "detail" ? 0 : hs.peek;
      let hgt = drag.h0 - (y - drag.y0);
      if (hgt > hs.full) hgt = hs.full + RUBBER(hgt - hs.full);
      else if (hgt < lo) hgt = lo - RUBBER(lo - hgt);
      body.style.setProperty(kind === "detail" ? "--detail-h" : "--sheet-h", `${Math.max(0, hgt)}px`);
    };
    // Speed over the last ~80ms of movement, not just the last two samples,
    // which are often near zero as a finger lifts. A finger that stopped
    // before lifting has no speed. Down is positive.
    const speed = (trail) => {
      const now = performance.now();
      const last = trail[trail.length - 1];
      if (now - last.t > 60) return 0;
      const first = trail.find((p) => last.t - p.t <= 80) || trail[0];
      return last.t > first.t ? (last.y - first.y) / (last.t - first.t) : 0;
    };
    const end = () => {
      if (!drag) return;
      const was = drag;
      drag = null;
      sheet.classList.remove("is-dragging");
      if (!was.moved) return false;
      movedRecently = true;
      setTimeout(() => { movedRecently = false; }, 50);
      const hs = heights(kind);
      const v = speed(was.trail);
      const now = sheet.getBoundingClientRect().height;
      let best;
      if (Math.abs(v) > FLICK) {
        // A flick: the next stop in its direction, from where the sheet is or
        // from the stop it was last sent to, whichever is further along (so
        // two quick flicks go two stops even if the first is still sliding).
        const i = stops.indexOf(current());
        if (v < 0) {
          const past = stops.findIndex((st) => hs[st] > now + 8);
          best = stops[Math.min(stops.length - 1, Math.max(past < 0 ? stops.length - 1 : past, i + 1))];
        } else {
          let past = -1;
          stops.forEach((st, j) => { if (hs[st] < now - 8) past = j; });
          const j = Math.min(past, i - 1);
          if (j < 0 && kind === "detail") { haptic(); go("closed"); return true; }
          best = stops[Math.max(0, j)];
        }
        sheet.classList.add("is-flung");
        setTimeout(() => sheet.classList.remove("is-flung"), 300);
      } else {
        // A slow drag: where it would come to rest.
        const h = now - v * 180;
        if (kind === "detail" && h < hs.half * 0.6) { haptic(); go("closed"); return true; }
        best = stops[0];
        stops.forEach((st) => { if (Math.abs(hs[st] - h) < Math.abs(hs[best] - h)) best = st; });
      }
      if (best !== current()) haptic();
      go(best);
      if (best === current()) apply();   // same stop: spring back
      return true;
    };

    // The handle: mouse, pen and touch.
    handle.addEventListener("pointerdown", (e) => {
      if (!out.phone() || e.button > 0) return;
      handle.setPointerCapture(e.pointerId);
      begin(e.clientY);
    });
    handle.addEventListener("pointermove", (e) => move(e.clientY));
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
    // A tap steps up through the heights; at the top it goes back down.
    handle.addEventListener("click", () => {
      if (!out.phone() || movedRecently) return;
      const i = stops.indexOf(current());
      go(i < stops.length - 1 ? stops[i + 1] : stops[0]);
    });
    handle.addEventListener("keydown", (e) => {
      if (!out.phone() || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
      e.preventDefault();
      const i = stops.indexOf(current()) + (e.key === "ArrowUp" ? 1 : -1);
      if (i >= 0 && i < stops.length) go(stops[i]);
      else if (i < 0 && kind === "detail") go("closed");
    });

    // The sheet itself, by touch: below full height a vertical swipe anywhere
    // moves it; at full height, pulling down from the top of the list does.
    // Sideways swipes (the stage chips) and form fields are left alone.
    let t0 = null;
    sheet.addEventListener("touchstart", (e) => {
      if (!out.phone() || e.touches.length !== 1 || handle.contains(e.target)) return;
      if (e.target.closest("input, select, textarea, .picker__panel, .maplibregl-map, .pview, .glosspop")) return;
      const t = e.touches[0];
      t0 = { x: t.clientX, y: t.clientY, decided: false, mine: false };
    }, { passive: true });
    sheet.addEventListener("touchmove", (e) => {
      if (!t0) return;
      const t = e.touches[0];
      const dx = t.clientX - t0.x, dy = t.clientY - t0.y;
      if (!t0.decided) {
        if (Math.abs(dx) < 8 && Math.abs(dy) < 8) return;
        t0.decided = true;
        const vertical = Math.abs(dy) > Math.abs(dx);
        const top = current() === stops[stops.length - 1];
        t0.mine = vertical && (!top || (dy > 0 && sheet.scrollTop <= 0));
        if (t0.mine) begin(t0.y);
      }
      if (!t0.mine) return;
      e.preventDefault();
      move(t.clientY);
    }, { passive: false });
    const touchEnd = () => { if (t0 && t0.mine) end(); t0 = null; };
    sheet.addEventListener("touchend", touchEnd);
    sheet.addEventListener("touchcancel", touchEnd);
  }

  // The stage chart rides in the list sheet on phones. On wider screens it goes
  // into the key card over the map with the size key (issue #65); on phones the
  // size key goes back to its own corner of the map.
  let keyHome = null;
  function placeFigure() {
    const fig = document.querySelector(".figure");
    const key = document.getElementById("mapkey");
    const card = document.getElementById("keycard-body");
    if (!fig) return;
    if (key && !keyHome) keyHome = { parent: key.parentElement, next: key.nextElementSibling };
    if (out.phone()) {
      const chips = document.getElementById("status-chips");
      if (chips && fig.previousElementSibling !== chips) chips.after(fig);
      if (key && keyHome && key.parentElement !== keyHome.parent) keyHome.parent.insertBefore(key, keyHome.next);
    } else if (card) {
      if (fig.parentElement !== card) card.prepend(fig);
      if (key && key.parentElement !== card) card.append(key);
    } else {
      const bar = document.querySelector(".masthead__bar");
      if (bar && fig.parentElement !== bar) bar.append(fig);
    }
    fig.classList.remove("figure--unplaced");
    if (key && key.innerHTML) drawMapKey();
  }

  out.refresh = () => { if (out.phone()) apply(); else cover(); };
  out.start = () => {
    if (!document.getElementById("sheet-handle")) return;
    wire("list");
    wire("detail");
    wireEdgeBack();
    // Searching is a list thing: the sheet comes up to meet the keyboard. It
    // jumps up (no slide) as the finger lifts, and only then is the field
    // focused: if the field is still low when the keyboard opens, Safari
    // scrolls the whole page up to show it, and once the sheet has risen the
    // top of the app is left off the screen (issue 117).
    const raise = () => {
      if (!out.phone() || out.at === "full") return;
      el.panel.classList.add("is-dragging");   // no transition
      out.set("full");
      void el.panel.offsetHeight;
      el.panel.classList.remove("is-dragging");
    };
    el.search.addEventListener("touchend", (e) => {
      if (!out.phone() || out.at === "full" || document.activeElement === el.search) return;
      e.preventDefault();   // stop Safari's own focus, which would scroll first
      raise();
      el.search.focus({ preventScroll: true });
    }, { passive: false });
    el.search.addEventListener("focus", () => {
      raise();
      // Undo any scroll Safari did anyway; the app never scrolls the page itself.
      const unpan = () => { if (window.scrollY || document.documentElement.scrollTop) window.scrollTo(0, 0); };
      unpan();
      setTimeout(unpan, 350);   // after the keyboard has finished opening
    });
    if (window.visualViewport) {
      window.visualViewport.addEventListener("resize", () => {
        if (document.activeElement === el.search && window.scrollY) window.scrollTo(0, 0);
      });
    }
    document.querySelectorAll('.tabbar__tab[data-tab="map"], .tabbar__tab[data-tab="list"]').forEach((a) => {
      a.addEventListener("click", (e) => {
        if (!out.phone() || e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        if (!el.detail.hidden) closeDetail();
        const want = a.dataset.tab === "list" ? "full" : "peek";
        if (a.dataset.tab === "map" && out.at !== "full" && el.detail.hidden) out.set(out.at);
        else out.set(want);
        if (a.dataset.tab === "list") (el.cards.querySelector(".card") || el.cards).focus({ preventScroll: true });
      });
    });
    wireCardMenu();
    placeFigure();
    const onChange = () => {
      placeFigure();
      if (out.phone()) {
        out.at = body.dataset.view === "list" ? "full" : (out.at === "full" ? "peek" : out.at);
        apply();
      } else {
        delete body.dataset.sheet;
        delete body.dataset.dsheet;
        ["--sheet-h", "--detail-h", "--top-h", "--bot-h"].forEach((v) => body.style.removeProperty(v));
        barsWas = "";
        cover();
        if (typeof syncDetailInert === "function") syncDetailInert();
      }
    };
    mq.addEventListener("change", onChange);
    let t;
    window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => out.phone() && apply(), 100); });
    onChange();
    out.syncTabs();
  };
  return out;
})();

// ---- basemaps and the map itself ------------------------------------------

function savedBasemap() {
  try {
    return localStorage.getItem("basemap") === "satellite" ? "satellite" : "map";
  } catch (error) {
    return "map"; // private browsing, or storage turned off
  }
}

// The imagery sits above the vector fills and roads but below the labels, so a
// switch is one layer's visibility and street names keep drawing on top. Those
// labels are tuned for a pale background, so over imagery they get a heavier
// halo to stay readable.
function setBasemap(mode) {
  if (!map || !map.getLayer("satellite")) return;
  const on = mode === "satellite";

  map.setLayoutProperty("satellite", "visibility", on ? "visible" : "none");
  setShadeOpacity(map, on);

  labelLayers.forEach((layer) => {
    try {
      map.setPaintProperty(layer.id, "text-halo-width", on ? 1.8 : layer.haloWidth);
      map.setPaintProperty(
        layer.id,
        "text-halo-color",
        on ? withAlpha(BRAND.surface, 0.95) : baseHalo(layer.id)
      );
    } catch (error) {
      /* a label layer without a halo is not worth failing the switch over */
    }
  });

  document.querySelectorAll(".basemap button").forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset.basemap === mode))
  );

  try {
    localStorage.setItem("basemap", mode);
  } catch (error) {
    /* the choice just does not persist */
  }
}

// The key's sample circles are drawn at the map's current zoom, so they are
// the same size as the circles on screen.
function drawMapKey() {
  const box = document.getElementById("mapkey");
  if (!box) return;
  const zoom = map ? map.getZoom() : 12;
  const inCard = !!box.closest(".keycard");
  const samples = [10, 50, 200];
  const dot = (r, cls = "") =>
    `<span class="mapkey__dot ${cls}" style="width:${(2 * r).toFixed(1)}px;height:${(2 * r).toFixed(1)}px"></span>`;
  box.innerHTML = `
    <p class="mapkey__title">Circle size shows homes</p>
    <ul class="mapkey__sizes">
      ${samples.map((n) => `<li>${dot(radiusAt(zoom, n))}<span>${n}</span></li>`).join("")}
      <li>${dot(radiusAt(zoom, 0), "mapkey__dot--unknown")}<span>Not reported</span></li>
    </ul>
    ${layerKeyHtml()}
    <p class="source">${inCard ? "" : escapeHtml(sourceLine())}${layerCredits().length ? `${inCard ? "" : " "}Layers: ${escapeHtml(layerCredits().join("; "))}.` : ""}</p>`;
}

// ---- the key card over the map (wide screens; issue #65) --------------------
//
// It folds down to the stage bar. Open on first visit at every wide-screen
// width; a choice made with its button is remembered. While it's open the map is told to keep projects clear of it, so
// "whole city", fitting to a filter and flying to a project all center in the
// part of the map that can be seen.

function keyCardSaved() {
  try { return localStorage.getItem("keycard"); } catch { return null; }
}

function keyCardOpen() {
  const card = document.getElementById("keycard");
  return !!card && card.dataset.open === "open" && card.offsetParent !== null;
}

// Map padding for the card: its right edge plus a gap while open, else none.
function keyCardPadding() {
  const none = { top: 0, bottom: 0, left: 0, right: 0 };
  const mapEl = document.getElementById("map");
  if (!keyCardOpen() || !mapEl) return none;
  const card = document.getElementById("keycard").getBoundingClientRect();
  const box = mapEl.getBoundingClientRect();
  const left = Math.round(card.right - box.left + 12);
  // Leave the map at least 240px to center in.
  return left > 0 && box.width - left >= 240 ? { ...none, left } : none;
}

function setKeyCard(open, { remember = false, animate = false } = {}) {
  const card = document.getElementById("keycard");
  const button = document.getElementById("keycard-toggle");
  if (!card || !button) return;
  card.dataset.open = open ? "open" : "closed";
  const label = open ? "Hide the key" : "Show the key";
  button.setAttribute("aria-expanded", String(open));
  button.setAttribute("aria-label", label);
  button.title = label;
  if (remember) {
    try { localStorage.setItem("keycard", open ? "open" : "closed"); } catch { /* storage blocked */ }
  }
  if (typeof map === "undefined" || !map || Sheets.phone()) return;
  const padding = keyCardPadding();
  if (animate) map.easeTo({ padding, duration: 350 });
  else map.setPadding(padding);
}

function wireKeyCard() {
  const button = document.getElementById("keycard-toggle");
  if (!button) return;
  const saved = keyCardSaved();
  setKeyCard(saved !== "closed");
  button.addEventListener("click", () =>
    setKeyCard(document.getElementById("keycard").dataset.open !== "open", { remember: true, animate: true }));
}

function sourceLine() {
  return `Source: City of Spokane permit records${state.builtAt ? `. Data as of ${apDate(state.builtAt)}` : ""}.`;
}

// ---- map overlays: the "Near" circle and neighborhood outlines --------------

function circlePolygon(center, miles, steps = 72) {
  const dLat = miles / MILES_PER_DEG_LAT;
  const dLng = dLat / Math.cos((center.lat * Math.PI) / 180);
  const ring = [];
  for (let i = 0; i <= steps; i++) {
    const a = (i / steps) * 2 * Math.PI;
    ring.push([center.lng + dLng * Math.cos(a), center.lat + dLat * Math.sin(a)]);
  }
  return ring;
}

const EMPTY = { type: "FeatureCollection", features: [] };

function boundsOf(features) {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  const walk = (c) => {
    if (typeof c[0] === "number") {
      minX = Math.min(minX, c[0]); maxX = Math.max(maxX, c[0]);
      minY = Math.min(minY, c[1]); maxY = Math.max(maxY, c[1]);
    } else c.forEach(walk);
  };
  features.forEach((f) => walk(f.geometry.coordinates));
  return Number.isFinite(minX) ? [[minX, minY], [maxX, maxY]] : null;
}

function fitTo(bounds) {
  if (!map || !bounds) return;
  const wide = !window.matchMedia(PHONE).matches;
  map.fitBounds(bounds, { padding: wide ? 48 : 28, maxZoom: 15.5, duration: 600 });
}

function drawNear(fit = false) {
  if (!map || !map.getSource("near")) return;
  if (!state.near) {
    map.getSource("near").setData(EMPTY);
    return;
  }
  const ring = circlePolygon(state.near, state.near.miles);
  map.getSource("near").setData({
    type: "FeatureCollection",
    features: [
      { type: "Feature", geometry: { type: "Polygon", coordinates: [ring] }, properties: { part: "circle" } },
      { type: "Feature", geometry: { type: "Point", coordinates: [state.near.lng, state.near.lat] }, properties: { part: "center" } },
    ],
  });
  if (fit) fitTo(boundsOf([{ geometry: { coordinates: ring } }]));
}

let outlines = null;          // boundaries.geojson, once loaded
let outlinesLoading = null;

function loadOutlines() {
  if (!outlinesLoading) {
    outlinesLoading = fetch("boundaries.geojson")
      .then((r) => (r.ok ? r.json() : EMPTY))
      .catch(() => EMPTY)
      .then((data) => (outlines = data));
  }
  return outlinesLoading;
}

// Draws the edges of the neighborhoods (or, failing that, the council
// districts) the Where filter is narrowed to.
function selectedAreas() {
  if (!outlines) return [];
  const pick = (kind, key) =>
    outlines.features.filter((f) => f.properties.kind === kind && state.sel[key].has(kind === "hood" ? slug(f.properties.name) : String(f.properties.name)));
  if (filterOn("hood")) return pick("hood", "hood");
  if (filterOn("district")) return pick("district", "district");
  return [];
}

async function drawOutlines(fit = false) {
  if (!map || !map.getSource("areas")) return;
  if (!filterOn("hood") && !filterOn("district")) {
    map.getSource("areas").setData(EMPTY);
    return;
  }
  await loadOutlines();
  const features = selectedAreas();
  map.getSource("areas").setData({ type: "FeatureCollection", features });
  if (fit && features.length) fitTo(boundsOf(features));
}

function addOverlayLayers() {
  map.addSource("areas", { type: "geojson", data: EMPTY });
  map.addSource("near", { type: "geojson", data: EMPTY });
  const below = "project-dot";
  map.addLayer({ id: "areas-fill", type: "fill", source: "areas", paint: { "fill-color": BRAND.ink, "fill-opacity": 0.035 } }, below);
  map.addLayer({ id: "areas-line", type: "line", source: "areas", paint: { "line-color": BRAND.ink, "line-width": 1.6, "line-dasharray": [3, 2] } }, below);
  map.addLayer({ id: "near-fill", type: "fill", source: "near", filter: ["==", ["get", "part"], "circle"],
    paint: { "fill-color": BRAND.link, "fill-opacity": 0.06 } }, below);
  map.addLayer({ id: "near-line", type: "line", source: "near", filter: ["==", ["get", "part"], "circle"],
    paint: { "line-color": BRAND.link, "line-width": 1.6 } }, below);
  map.addLayer({ id: "near-center", type: "circle", source: "near", filter: ["==", ["get", "part"], "center"],
    paint: { "circle-radius": 4, "circle-color": BRAND.link, "circle-stroke-color": BRAND.surface, "circle-stroke-width": 1.5 } });
}

// ---- map layers (issue #5) ------------------------------------------------------
//
// Optional layers under the project dots, all off until someone turns one on:
// one shaded layer at a time (a Census measure, zoning or the 1938 HOLC
// grades) and any number of outlines (historic districts, MFTE areas,
// Opportunity Zones, QCTs, centers and corridors, frequent transit). The
// files are the site's own copies in layers/, refreshed monthly by layers.py,
// so the browser never asks the city, the Census Bureau or HUD for anything.
// A layer's file is fetched the first time it's turned on.
//
// The Layers button opens a panel built from the filters' checklist parts
// (radio rows for the shaded layers, since only one can show). The map key
// and the saved map image both carry a legend and a credit for whatever is on.

const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
const LAYER_TOKENS = ["layer-seq-1", "layer-seq-2", "layer-seq-3", "layer-seq-4", "layer-seq-5", "layer-loss", "layer-nodata",
  "zone-res", "zone-cc", "zone-com", "zone-dt", "zone-ind", "holc-a", "holc-b", "holc-c", "holc-d",
  "line-historic", "line-mfte", "line-oz", "line-qct", "line-centers", "line-transit",
  "fire-1", "fire-2", "fire-3", "fire-4", "fire-5", "line-wui", "line-hood", "line-district", "line-hpt", "dot-house", "dot-adu", "stalled-explore",
  "ehd-1", "ehd-2", "ehd-3", "ehd-4", "ehd-5", "canopy-1", "canopy-2", "canopy-3", "canopy-4", "canopy-5",
  "heat-1", "heat-2", "heat-3", "heat-4", "heat-5"];
const readLayerColors = (light = false) => {
  const css = getComputedStyle(light && window.Theme ? lightProbe() : document.documentElement);
  return Object.fromEntries(LAYER_TOKENS.map((n) => [n, css.getPropertyValue(`--${n}`).trim()]));
};
// Read again on a light/dark switch (#97).
let LAYER_COLOR = readLayerColors();
let SEQ = [1, 2, 3, 4, 5].map((i) => LAYER_COLOR[`layer-seq-${i}`]);

// Census measures: key (in the address bar), the property in tracts.geojson,
// the label, and how its numbers read. Population change uses fixed classes
// so "lost people" is its own color; the rest use the five equal-count
// classes layers.py works out (meta.json).
const CENSUS = [
  { key: "renters", m: "renterShare", label: "Homes rented, not owned", unit: "share", group: "Renters and rent" },
  { key: "rent", m: "medianRent", label: "Median gross rent", unit: "dollars", group: "Renters and rent" },
  { key: "rent-burden", m: "rentBurden", label: "Renters paying 30%+ of income on rent", unit: "share", group: "Renters and rent" },
  { key: "income", m: "medianIncome", label: "Median household income", unit: "dollars", group: "Income and poverty" },
  { key: "poverty", m: "poverty", label: "People below the poverty line", unit: "share", group: "Income and poverty" },
  { key: "growth", m: "popChange", label: "Population change, 2010–2020", unit: "change", group: "People",
    breaks: [0, 0.05, 0.1, 0.25], colors: () => [LAYER_COLOR["layer-loss"], SEQ[1], SEQ[2], SEQ[3], SEQ[4]] },
  { key: "pre-1940", m: "pre1940", label: "Homes built before 1940", unit: "share", group: "Age of homes" },
];
// Other shaded measures drawn the Census way (issue 106): one value per area,
// five classes. file: the layers/ file; m: its property. Breaks come from
// meta.json unless fixed here.
const ramp = (name) => () => [1, 2, 3, 4, 5].map((i) => LAYER_COLOR[`${name}-${i}`]);
const MEASURES = [
  { key: "ehd", file: "ehd", m: "rank", label: "Environmental health disparities", unit: "rank",
    breaks: [2, 4, 6, 8], colors: ramp("ehd"), ticks: ["2", "4", "6", "8"],
    note: "Washington rank, 1 (least) to 10 (most), by tract" },
  { key: "canopy", file: "trees", m: "canopy", label: "Tree canopy", unit: "share", colors: ramp("canopy"),
    note: "Share of the ground under trees, by block group" },
  { key: "heat", file: "trees", m: "heat", label: "Summer heat", unit: "degrees", colors: ramp("heat"),
    note: "Summer surface heat vs. the Spokane-area average" },
];
const MEASURE_FILES = new Set(MEASURES.map((d) => d.file));
const ZONE_FAMILIES = [
  ["Residential", "zone-res"], ["Centers & Corridors", "zone-cc"], ["Commercial & mixed use", "zone-com"],
  ["Downtown", "zone-dt"], ["Industrial", "zone-ind"],
];
const HOLC_GRADES = [["A", "Best", "holc-a"], ["B", "Still desirable", "holc-b"], ["C", "Declining", "holc-c"], ["D", "Hazardous", "holc-d"]];
// DNR's wildfire hazard ratings (issue #56), rank 0 to 4, as layers.py writes them.
const FIRE_LEVELS = ["Very low", "Low", "Moderate", "High", "Very high"];
const fireColor = (rank) => LAYER_COLOR[`fire-${rank + 1}`];
// DNR's map is a draft until it says otherwise (layers/meta.json).
const fireDraft = () => !layerMeta || !layerMeta["wildfire-hazard"] || layerMeta["wildfire-hazard"].draft !== false;
const WUI_WORDS = { interface: "wildland-urban interface", intermix: "wildland-urban intermix", wui: "wildland-urban interface" };
const cap = (t) => (t ? t[0].toUpperCase() + t.slice(1) : t);

// Every shaded layer, in panel order. file: the layers/ file it draws from.
const SHADES = [
  ...CENSUS.map((c) => ({ ...c, file: "tracts", census: true, group: "Who lives here" })),
  { key: "zoning", file: "zoning", label: "Zoning", group: "Rules and incentives" },
  { key: "redlining", file: "holc", label: "1938 redlining grades", group: "History" },
  // Environment: the physical measures first, then hazard, then the composite.
  ...["canopy", "heat"].map((k) => ({ ...MEASURES.find((d) => d.key === k), measure: true, group: "Environment" })),
  { key: "wildfire", file: "wildfire-hazard", label: "Wildfire hazard", group: "Environment" },
  { ...MEASURES.find((d) => d.key === "ehd"), measure: true, group: "Environment" },
];
// Outline layers. count: how many projects (with the current filters) sit
// inside, where the build tags it (tag: the project field it sets).
const LINES = [
  // Houses and ADUs built one at a time (issue 123): dots, not outlines, from
  // houses.json. No pages and no search; tap one for its permit.
  { key: "houses", file: "houses", label: "Single-family homes", group: "New homes", dots: "house" },
  { key: "adus", file: "adus", label: "ADUs", group: "New homes", dots: "adu" },
  { key: "hoods", file: "neighborhoods", label: "Neighborhood councils", group: "Places" },
  { key: "districts", file: "council-districts", label: "City Council districts", group: "Places" },
  { key: "historic", file: "historic-districts", label: "Local historic districts", group: "Rules and incentives",
    tag: "historicDistrict", count: (p) => !!p.historicDistrict },
  { key: "mfte", file: "mfte", label: "MFTE target areas", group: "Rules and incentives" },
  { key: "oz", file: "oz2", label: "Opportunity Zones (from 2027)", group: "Rules and incentives", tag: "oz2", count: (p) => p.oz2 === true },
  { key: "qct", file: "qct", label: "HUD Qualified Census Tracts", group: "Rules and incentives", tag: "qct", count: (p) => p.qct === true },
  { key: "centers", file: "centers", label: "Centers and corridors", group: "Rules and incentives" },
  { key: "transit", file: "transit", label: "Frequent transit, ¼ mile", group: "Getting around", tag: "transitMiles",
    count: (p) => Number.isFinite(p.transitMiles) && p.transitMiles <= 0.25 },
  { key: "hpt", file: "hpt", label: "High-performance transit lines", group: "Getting around" },
  { key: "wui", file: "wui", label: "Wildland-urban interface", group: "Environment", tag: "wui", count: (p) => !!p.wui },
];
// The panel's sections, in order (issue 106): by the question a reader is asking.
const LAYER_SECTIONS = ["New homes", "Places", "Rules and incentives", "Getting around", "Who lives here", "Environment", "History"];
// Layers drawn from a file the site already has, not from layers/ (issue 106).
const LOCAL_LAYERS = { neighborhoods: "hood", "council-districts": "district" };
// The two layers drawn from houses.json, by the kind of home each shows.
const HOME_LAYERS = { houses: "house", adus: "adu" };
const LINE_STYLE = {
  houses: { color: "dot-house" },
  adus: { color: "dot-adu" },
  hoods: { color: "line-hood", width: 1.1, dash: null, fill: 0 },
  hpt: { color: "line-hpt", width: 4, dash: null, fill: 0, plannedDash: [1.6, 1.2] },
  districts: { color: "line-district", width: 3, dash: null, fill: 0, opacity: 0.45 },
  historic: { color: "line-historic", width: 2.2, dash: null, fill: 0.1 },
  mfte: { color: "line-mfte", width: 2, dash: null, fill: 0.05 },
  oz: { color: "line-oz", width: 2, dash: [5, 2], fill: 0.06 },
  qct: { color: "line-qct", width: 2.2, dash: [0.2, 2], fill: 0 },
  centers: { color: "line-centers", width: 1.6, dash: [3, 2], fill: 0.05 },
  transit: { color: "line-transit", width: 2.5, dash: null, fill: 0.13 },
  wui: { color: "line-wui", width: 2, dash: [2.5, 1.5], fill: 0.08 },
};
const SHADE_OPACITY = { map: 0.62, satellite: 0.5 };

let layerMeta = null;            // layers/meta.json, once loaded
const layerFiles = {};           // file -> Promise of its GeoJSON
let firstLabelId = null;         // shaded layers sit under the base map's labels
const areaTip = { popup: null };

const shadeDef = (key) => SHADES.find((s) => s.key === key) || null;
const lineDef = (key) => LINES.find((l) => l.key === key) || null;
const layerReady = (file) => !!(LOCAL_LAYERS[file] || (HOME_LAYERS[file] && homesCount(HOME_LAYERS[file]))
  || (layerMeta && layerMeta[file] && layerMeta[file].file));
const activeLines = () => LINES.filter((l) => state.lines.has(l.key) && layerReady(l.file));
const activeShade = () => (state.shade && layerReady(shadeDef(state.shade)?.file) ? shadeDef(state.shade) : null);

function loadLayerMeta() {
  return fetch("layers/meta.json")
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null)
    .then((meta) => {
      layerMeta = meta;
      showLayersButton();
      syncLayers();
    });
}

// Places alone (from boundaries.geojson) don't show the button: no meta.json
// and no houses or ADUs, no layers. Run again once the project data is in,
// since the house and ADU counts come with it: without that, a quick
// meta.json failure could hide the button for good.
function showLayersButton() {
  const any = [...SHADES, ...LINES].some((d) => !LOCAL_LAYERS[d.file] && layerReady(d.file));
  document.getElementById("layers").hidden = !any;
}

// ---- houses and ADUs (issue 123) ----
//
// houses.json is fetched the first time either layer is switched on. The
// dots follow the stage, neighborhood, district and Near filters; a filter
// only projects have (type, size, zoning, search, a developer...) hides them,
// and the key says so.

// How many the build counted, from the totals in projects.json.
const homesCount = (kind) => STAGES.reduce((n, s) => n + ((cityTotals()[s.name] || {})[kind === "adu" ? "adus" : "houses"] || 0), 0);
let homesFile = null;
function loadHomes() {
  homesFile ||= fetch("houses.json")
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`houses.json: ${r.status}`))))
    .then((data) => { state.homes = data.homes || []; return state.homes; });
  homesFile.catch(() => { homesFile = null; });
  return homesFile;
}
// The filters houses and ADUs follow: stage, place, and (from the build's
// zoning and transit lookups) Zoning and Frequent transit. The rest are
// about projects (type, size, dates, density, designations) and hide them.
const HOME_FILTERS = ["stage", "hood", "district", "zone", "transit"];
const listJoin = (xs) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
// What's hiding the dots, in the words on screen: ["Building type", "your search"].
function homesHiddenBy() {
  const out = PICKERS.filter((pk) => (pk.parts || []).some((part) => !HOME_FILTERS.includes(part.f) && filterOn(part.f))).map((pk) => pk.label);
  if (state.query.trim()) out.push("your search");
  if (state.who) out.push("the developer or architect picked");
  return out;
}
const homesHiddenByFilters = () =>
  Object.keys(FILTERS).some((k) => !HOME_FILTERS.includes(k) && filterOn(k)) || !!state.query.trim() || !!state.who;
const asProject = (h) => ({ status: h.stage, neighborhoodCouncil: h.hood || null, councilDistrict: h.district ?? null, lat: h.lat, lng: h.lng,
  zone: h.zone || "", zoneBase: h.zoneBase || "", zoneGroup: h.zoneGroup || "", transitMiles: Number.isFinite(h.transitMiles) ? h.transitMiles : null });
function homesShown(kind) {
  if (homesHiddenByFilters()) return [];
  return (state.homes || []).filter((h) => h.kind === kind && nearOk(h)
    && HOME_FILTERS.every((k) => passes(asProject(h), k)));
}
const homeFeatures = (kind) => ({ type: "FeatureCollection", features: homesShown(kind).map((h) => ({ type: "Feature",
  properties: { id: h.id, kind: h.kind, stage: h.stage, address: h.address, url: h.url, subdivision: h.subdivision || "", rebuild: !!h.rebuild },
  geometry: { type: "Point", coordinates: [h.lng, h.lat] } })) });
let homesKey = "";
function syncHomeDots(force = false) {
  if (!map || !state.homes) return;
  const key = HOME_FILTERS.map((k) => [...(state.sel[k] || [])].join(",")).join("|") + JSON.stringify(state.near || null)
    + homesHiddenByFilters();
  if (!force && key === homesKey) return;
  homesKey = key;
  Object.entries(HOME_LAYERS).forEach(([file, kind]) => {
    const src = map.getSource(`lyr-${file}`);
    if (src) src.setData(homeFeatures(kind));
  });
}

function loadLayerFile(file) {
  if (HOME_LAYERS[file]) return loadHomes().then(() => homeFeatures(HOME_LAYERS[file]));
  if (!layerFiles[file]) {
    const kind = LOCAL_LAYERS[file];
    const url = kind ? "boundaries.geojson" : `layers/${file}.geojson`;
    layerFiles[file] = fetch(url)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${url}: ${r.status}`))))
      .then((data) => (file === "tracts" ? prepTracts(data) : MEASURE_FILES.has(file) ? prepMeasures(data, file)
        : kind ? localLayer(data, kind) : data));
    layerFiles[file].catch(() => { delete layerFiles[file]; }); // try again next time
  }
  return layerFiles[file];
}

// Neighborhoods or council districts out of boundaries.geojson, named for labels.
function localLayer(data, kind) {
  const features = data.features.filter((f) => f.properties.kind === kind).map((f) => ({ ...f,
    properties: { ...f.properties, name: kind === "district" ? `District ${f.properties.name}` : String(f.properties.name) } }));
  return { type: "FeatureCollection", features };
}

// Class breaks for a Census measure: fixed for population change, else the
// five equal-count classes from meta.json.
function breaksOf(c) {
  if (c.breaks) return c.breaks;
  const f = layerMeta && layerMeta[c.file || "tracts"];
  const m = f && f.measures && f.measures[c.m];
  return (m && m.breaks) || [];
}
const colorsOf = (c) => (c.colors ? c.colors() : SEQ);
const classOf = (value, breaks) => (value === null || value === undefined ? -1 : breaks.filter((b) => value > b).length);

// Each tract gets c_<measure> (its class, -1 for no estimate) and
// lr_<measure> (1 when the estimate's margin is wide), so the map can color
// and hatch it with plain expressions.
function prepTracts(data) {
  data.features.forEach((f) => {
    const p = f.properties;
    const low = new Set(p.lowReliability || []);
    CENSUS.forEach((c) => {
      p[`c_${c.m}`] = classOf(p[c.m], breaksOf(c));
      p[`lr_${c.m}`] = low.has(c.m) ? 1 : 0;
    });
    delete p.lowReliability;
  });
  return data;
}

// The same c_<measure> classes for the other measure files (issue 106).
function prepMeasures(data, file) {
  const defs = MEASURES.filter((d) => d.file === file);
  data.features.forEach((f) => defs.forEach((d) => { f.properties[`c_${d.m}`] = classOf(f.properties[d.m], breaksOf(d)); }));
  return data;
}

// Numbers as the key and the hover card show them.
function layerNumber(value, unit, short = false) {
  if (value === null || value === undefined) return "no estimate";
  if (unit === "share") return `${Math.round(value * 100)}%`;
  if (unit === "change") return `${value < 0 ? "−" : "+"}${Math.abs(Math.round(value * 100))}%`;
  if (unit === "dollars") return short && value >= 1000 ? `$${Math.round(value / 1000)}k` : `$${numberWithCommas(Math.round(value))}`;
  if (unit === "count") return short && value >= 1000 ? `${(value / 1000).toFixed(1)}k` : numberWithCommas(Math.round(value));
  if (unit === "year") return String(Math.round(value));
  if (unit === "degrees") return `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(Math.round(value))}°`;
  if (unit === "rank") return `${Math.round(value)} of 10`;
  return String(value);
}
function layerMargin(moe, unit) {
  if (moe === null || moe === undefined) return "";
  if (unit === "share") return ` (±${Math.max(1, Math.round(moe * 100))} pts)`;
  if (unit === "dollars") return ` (±$${numberWithCommas(Math.round(moe))})`;
  if (unit === "year") return "";
  return ` (±${numberWithCommas(Math.round(moe))})`;
}

// A diagonal hatch for tracts whose estimate is unreliable.
function hatchImage() {
  const size = 16;
  const c = document.createElement("canvas");
  c.width = c.height = size;
  const ctx = c.getContext("2d");
  ctx.strokeStyle = withAlpha(BRAND.ink, 0.42);
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  for (let o = -size; o <= size; o += 8) { ctx.moveTo(o, size); ctx.lineTo(o + size, 0); }
  ctx.stroke();
  return { width: size, height: size, data: ctx.getImageData(0, 0, size, size).data };
}

// The paint for the shaded tracts under a measure.
function censusFill(c) {
  const colors = colorsOf(c);
  return ["match", ["get", `c_${c.m}`], 0, colors[0], 1, colors[1], 2, colors[2], 3, colors[3], 4, colors[4], LAYER_COLOR["layer-nodata"]];
}

// The map layers for one file, added the first time it's needed. Shaded
// layers go under the base map's labels; outlines go above them but under
// the Where outline, the Near circle and the dots.
function addLayerFile(file, data) {
  if (map.getSource(`lyr-${file}`)) return;
  map.addSource(`lyr-${file}`, { type: "geojson", data });
  const shadeBelow = firstLabelId && map.getLayer(firstLabelId) ? firstLabelId : "areas-fill";
  const lineBelow = "areas-fill";
  const hidden = { visibility: "none" };
  if (file === "tracts") {
    map.addLayer({ id: "lyr-tracts-fill", type: "fill", source: "lyr-tracts", layout: hidden,
      paint: { "fill-color": censusFill(CENSUS[0]), "fill-opacity": SHADE_OPACITY.map } }, shadeBelow);
    if (!map.hasImage("hatch")) map.addImage("hatch", hatchImage(), { pixelRatio: 2 });
    map.addLayer({ id: "lyr-tracts-hatch", type: "fill", source: "lyr-tracts", layout: hidden,
      filter: ["==", ["get", "lr_renterShare"], 1], paint: { "fill-pattern": "hatch" } }, shadeBelow);
    map.addLayer({ id: "lyr-tracts-line", type: "line", source: "lyr-tracts", layout: hidden,
      paint: { "line-color": BRAND.surface, "line-width": 0.8, "line-opacity": 0.9 } }, shadeBelow);
  } else if (file === "zoning") {
    map.addLayer({ id: "lyr-zoning-fill", type: "fill", source: "lyr-zoning", layout: hidden,
      paint: { "fill-color": ["match", ["get", "family"], ...ZONE_FAMILIES.flatMap(([f, c]) => [f, LAYER_COLOR[c]]), LAYER_COLOR["layer-nodata"]],
        "fill-opacity": SHADE_OPACITY.map } }, shadeBelow);
  } else if (file === "holc") {
    map.addLayer({ id: "lyr-holc-fill", type: "fill", source: "lyr-holc", layout: hidden,
      paint: { "fill-color": ["match", ["get", "grade"], ...HOLC_GRADES.flatMap(([g, , c]) => [g, LAYER_COLOR[c]]), LAYER_COLOR["layer-nodata"]],
        "fill-opacity": SHADE_OPACITY.map } }, shadeBelow);
    map.addLayer({ id: "lyr-holc-line", type: "line", source: "lyr-holc", layout: hidden,
      paint: { "line-color": BRAND.surface, "line-width": 0.8 } }, shadeBelow);
  } else if (file === "wildfire-hazard") {
    map.addLayer({ id: "lyr-wildfire-hazard-fill", type: "fill", source: "lyr-wildfire-hazard", layout: hidden,
      paint: { "fill-color": ["match", ["get", "rank"], ...FIRE_LEVELS.flatMap((_l, i) => [i, fireColor(i)]), LAYER_COLOR["layer-nodata"]],
        "fill-opacity": SHADE_OPACITY.map } }, shadeBelow);
  } else if (MEASURE_FILES.has(file)) {
    map.addLayer({ id: `lyr-${file}-fill`, type: "fill", source: `lyr-${file}`, layout: hidden,
      paint: { "fill-color": censusFill(MEASURES.find((d) => d.file === file)), "fill-opacity": SHADE_OPACITY.map } }, shadeBelow);
    map.addLayer({ id: `lyr-${file}-line`, type: "line", source: `lyr-${file}`, layout: hidden,
      paint: { "line-color": BRAND.surface, "line-width": file === "trees" ? 0.5 : 0.8, "line-opacity": 0.9 } }, shadeBelow);
  } else if (HOME_LAYERS[file]) {
    // Small, faint and the same size at every count: behind the projects,
    // which stay the story (issue 123).
    map.addLayer({ id: `lyr-${file}-dot`, type: "circle", source: `lyr-${file}`, layout: hidden,
      paint: {
        "circle-color": LAYER_COLOR[LINE_STYLE[file].color],
        // Readable at the city-wide zoom on top of the street map, still
        // smaller than the smallest project (Dec. 2 fix: too faint to see).
        "circle-opacity": 0.85,
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 2.6, 11, 3.2, 13, 4.2, 16, 6],
        "circle-stroke-color": BRAND.paper, "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 9, 0.6, 14, 1],
      } }, lineBelow);
  } else {
    const def = LINES.find((l) => l.file === file);
    const st = LINE_STYLE[def.key];
    const color = LAYER_COLOR[st.color];
    const polys = ["==", ["geometry-type"], "Polygon"];
    // An invisible fill makes the whole area answer the pointer (hover card).
    map.addLayer({ id: `lyr-${file}-fill`, type: "fill", source: `lyr-${file}`, layout: hidden, filter: polys,
      paint: { "fill-color": color, "fill-opacity": def.key === "mfte" ? ["case", ["==", ["get", "area"], "STIA"], st.fill, 0] : st.fill } }, lineBelow);
    const line = { "line-color": color, "line-width": st.width };
    if (st.opacity) line["line-opacity"] = st.opacity;
    if (st.dash) line["line-dasharray"] = st.dash;
    if (def.key === "mfte") {
      // The Targeted Investment Area solid; the Emphasis Area (the rest of the city) dotted and lighter.
      map.addLayer({ id: `lyr-${file}-line`, type: "line", source: `lyr-${file}`, layout: { ...hidden, "line-cap": "round" },
        filter: ["==", ["get", "area"], "STIA"], paint: line }, lineBelow);
      map.addLayer({ id: `lyr-${file}-line2`, type: "line", source: `lyr-${file}`, layout: { ...hidden, "line-cap": "round" },
        filter: ["==", ["get", "area"], "AHEA"], paint: { ...line, "line-width": 1.4, "line-dasharray": [0.2, 2.2], "line-opacity": 0.8 } }, lineBelow);
    } else if (def.key === "hpt") {
      // Open lines solid, planned ones dashed; names along the line up close (issue 106).
      const lay = { ...hidden, "line-cap": "butt", "line-join": "round" };
      map.addLayer({ id: "lyr-hpt-line", type: "line", source: "lyr-hpt", layout: lay,
        filter: ["==", ["get", "status"], "open"], paint: { ...line, "line-opacity": 0.9 } }, lineBelow);
      map.addLayer({ id: "lyr-hpt-line2", type: "line", source: "lyr-hpt", layout: lay,
        filter: ["==", ["get", "status"], "planned"], paint: { ...line, "line-dasharray": st.plannedDash, "line-opacity": 0.9 } }, lineBelow);
      if (map.getStyle().glyphs && labelLayers.length) {
        const font = map.getLayoutProperty(labelLayers[0].id, "text-font");
        map.addLayer({ id: "lyr-hpt-name", type: "symbol", source: "lyr-hpt", minzoom: 12.5,
          layout: { ...hidden, "symbol-placement": "line", "text-field": ["get", "name"], "text-size": 11.5, ...(font ? { "text-font": font } : {}) },
          paint: { "text-color": color, "text-halo-color": BRAND.paper, "text-halo-width": 1.6 } }, lineBelow);
      }
    } else if (def.key === "transit") {
      // The 1/4-mile area as a tint, the routes as lines.
      map.addLayer({ id: `lyr-${file}-line`, type: "line", source: `lyr-${file}`, layout: { ...hidden, "line-cap": "round", "line-join": "round" },
        filter: ["==", ["get", "part"], "route"], paint: { ...line, "line-opacity": 0.85 } }, lineBelow);
    } else {
      map.addLayer({ id: `lyr-${file}-line`, type: "line", source: `lyr-${file}`,
        layout: { ...hidden, "line-cap": st.dash && st.dash[0] < 1 ? "round" : "butt" }, filter: polys, paint: line }, lineBelow);
    }
    // Names once zoomed in (only where the base map has fonts): historic
    // districts and neighborhoods up close, council districts from further out.
    const nameZoom = { historic: 13.5, hoods: 12.5, districts: 10 }[def.key];
    if (nameZoom && map.getStyle().glyphs && labelLayers.length) {
      const font = map.getLayoutProperty(labelLayers[0].id, "text-font");
      map.addSource(`lyr-${def.key}-names`, { type: "geojson", data: labelPoints(data) });
      map.addLayer({ id: `lyr-${file}-name`, type: "symbol", source: `lyr-${def.key}-names`, minzoom: nameZoom,
        layout: { ...hidden, "text-field": ["get", "name"], "text-size": 11.5, "text-max-width": 8, ...(font ? { "text-font": font } : {}) },
        paint: { "text-color": color, "text-halo-color": BRAND.paper, "text-halo-width": 1.6 } }, lineBelow);
    }
  }
}

// A point inside each polygon's biggest ring, for its name.
function labelPoints(data) {
  const features = data.features.map((f) => {
    const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    const ring = polys.map((p) => p[0]).sort((a, b) => b.length - a.length)[0];
    const n = ring.length - 1;
    const x = ring.slice(0, n).reduce((s, c) => s + c[0], 0) / n;
    const y = ring.slice(0, n).reduce((s, c) => s + c[1], 0) / n;
    return { type: "Feature", properties: { name: f.properties.name }, geometry: { type: "Point", coordinates: [x, y] } };
  });
  return { type: "FeatureCollection", features };
}

// The map layer ids that draw each file, for showing, hiding and hovering.
const fileLayerIds = (m, file) => (m.getStyle().layers || []).map((l) => l.id)
  .filter((id) => id.startsWith(`lyr-${file}-`));
const hoverLayerIds = () => [
  ...(activeShade() ? [`lyr-${activeShade().file}-fill`] : []),
  ...activeLines().flatMap((l) => (l.dots ? [`lyr-${l.file}-dot`] : l.key === "transit" ? [`lyr-transit-fill`, `lyr-transit-line`]
    : l.key === "hpt" ? ["lyr-hpt-line", "lyr-hpt-line2"] : [`lyr-${l.file}-fill`])),
].filter((id) => map && map.getLayer(id));

function setShadeOpacity(m, satellite) {
  ["lyr-tracts-fill", "lyr-zoning-fill", "lyr-holc-fill", "lyr-wildfire-hazard-fill", ...[...MEASURE_FILES].map((f) => `lyr-${f}-fill`)].forEach((id) => {
    if (m.getLayer(id)) m.setPaintProperty(id, "fill-opacity", satellite ? SHADE_OPACITY.satellite : SHADE_OPACITY.map);
  });
}

// Shows what state.shade and state.lines ask for: loads files as needed,
// sets visibility, recolors the tracts, and redraws the key and the button.
let layerSync = 0;
async function syncLayers() {
  drawLayersButton();
  syncLayersPanel();
  if (!map || !map.getSource("projects") || !layerMeta) { drawMapKey(); return; }
  const run = ++layerSync;
  const shade = activeShade();
  const lines = activeLines();
  const wanted = new Set([...(shade ? [shade.file] : []), ...lines.map((l) => l.file)]);
  try {
    await Promise.all([...wanted].map((file) => loadLayerFile(file).then((data) => {
      if (run === layerSync && map.getSource("projects")) addLayerFile(file, data);
    })));
  } catch (error) {
    console.warn(error);
    Share.toast("Couldn’t load that map layer. Please try again.");
  }
  if (run !== layerSync) return; // a newer change is on its way
  syncHomeDots(true);
  [...SHADES.map((s) => s.file), ...LINES.map((l) => l.file)].forEach((file) => {
    const on = wanted.has(file);
    fileLayerIds(map, file).forEach((id) => map.setLayoutProperty(id, "visibility", on ? "visible" : "none"));
  });
  if (shade && shade.census && map.getLayer("lyr-tracts-fill")) {
    map.setPaintProperty("lyr-tracts-fill", "fill-color", censusFill(shade));
    map.setFilter("lyr-tracts-hatch", ["==", ["get", `lr_${shade.m}`], 1]);
  }
  if (shade && shade.measure && map.getLayer(`lyr-${shade.file}-fill`)) {
    map.setPaintProperty(`lyr-${shade.file}-fill`, "fill-color", censusFill(shade));
  }
  setShadeOpacity(map, savedBasemap() === "satellite");
  if (!hoverLayerIds().length && areaTip.popup) areaTip.popup.remove();
  drawMapKey();
}

function setShade(key) {
  state.shade = key && shadeDef(key) ? key : null;
  syncLayers();
  writeUrl();
}
function setLine(key, on) {
  if (on) state.lines.add(key); else state.lines.delete(key);
  syncLayers();
  writeUrl();
}

// ---- the Layers panel ----

function drawLayersButton() {
  const n = activeLines().length + (activeShade() ? 1 : 0);
  const box = document.getElementById("layers");
  const count = document.getElementById("layers-count");
  if (!box || !count) return;
  count.textContent = n ? String(n) : "";
  count.hidden = !n;
  box.classList.toggle("is-on", n > 0);
  box.querySelector("summary").setAttribute("aria-label", n ? `Layers, ${n} on` : "Layers");
}

function layerRow(type, def, name) {
  const ready = layerReady(def.file);
  return `<label class="picker__item${ready ? "" : " is-zero"}" data-text="${escapeHtml(def.label.toLowerCase())}">
      <input type="${type}" ${type === "radio" ? `name="${name}" value="${escapeHtml(def.key)}"` : `data-line="${escapeHtml(def.key)}"`}${ready ? "" : " disabled"}>
      <span class="picker__text">${escapeHtml(def.label)}</span>
      ${type === "radio" ? "" : `<span class="picker__n" data-layer-n="${escapeHtml(def.key)}"></span>`}
    </label>`;
}

// Which sections are open (issue 106).
const layerSectOpen = {};
// Every section starts closed, so the panel opens as a short list of
// headings; one holding a layer that's on opens.
const sectIsOpen = (g) => layerSectOpen[g] ?? (SHADES.some((d) => d.group === g && d.key === state.shade) || LINES.some((d) => d.group === g && state.lines.has(d.key)));

function drawLayersPanel() {
  const panel = document.getElementById("layers-panel");
  const vintage = layerMeta && layerMeta.tracts && layerMeta.tracts.vintage ? `${layerMeta.tracts.vintage} estimates` : "estimates";
  const notes = {
    "Who lives here": `Census ${escapeHtml(vintage)} by tract. Hatching marks the least reliable.`,
    Places: "Names appear as you zoom in.",
    Environment: "Canopy and heat by block group (American Forests); heat is summer surface temperature vs. the Spokane-area average. Health disparities: Washington DOH’s draft 1-to-10 rank, by tract.",
    "New homes": "Houses and ADUs built one at a time, shown as small dots; tap one for its permit. Search and some filters hide them.",
  };
  const sect = (g) => {
    const shades = SHADES.filter((d) => d.group === g);
    const lines = LINES.filter((d) => d.group === g);
    return `<details class="layersect" data-sect="${escapeHtml(g)}"${sectIsOpen(g) ? " open" : ""}>
        <summary class="layersect__head"><span>${escapeHtml(g)}</span><span class="layersect__on" data-sect-on="${escapeHtml(g)}"></span></summary>
        <div class="picker__group">
          ${shades.map((d) => layerRow("radio", d, "shade")).join("")}
          ${lines.map((d) => layerRow("checkbox", d)).join("")}
        </div>
        ${lines.some((d) => d.dots) ? `<p class="picker__note picker__note--why" data-homes-why hidden></p>` : ""}
        ${notes[g] ? `<p class="picker__note">${notes[g]}</p>` : ""}
      </details>`;
  };
  panel.innerHTML = `
    <div class="layers__top" data-layers-top>
      <div class="layers__on" data-layers-on></div>
      <button type="button" class="layers__clear" data-layers-clear>Turn all off</button>
    </div>
    <p class="picker__note">Round buttons shade the map, one at a time. Boxes add outlines and dots. Numbers count the projects inside, with your filters.</p>
    ${LAYER_SECTIONS.map(sect).join("")}`;
  panel.querySelectorAll("details.layersect").forEach((d) => d.addEventListener("toggle", () => { layerSectOpen[d.dataset.sect] = d.open; }));
  syncLayersPanel();
}

function syncLayersPanel() {
  const panel = document.getElementById("layers-panel");
  const details = document.getElementById("layers");
  if (!panel || !details || !details.open) return;
  // Single-family homes and ADUs: say right here when filters hide them. On a
  // phone this panel covers the map key, which says it too.
  const why = panel.querySelector("[data-homes-why]");
  if (why) {
    const dotsOn = LINES.some((l) => l.dots && state.lines.has(l.key));
    const by = dotsOn && state.homes ? homesHiddenBy() : [];
    const none = dotsOn && state.homes && !by.length && filtersActive()
      && !Object.values(HOME_LAYERS).some((k) => homesShown(k).length);
    why.hidden = !(by.length || none);
    why.innerHTML = by.length
      ? `Hidden by ${escapeHtml(listJoin(by))}. <button type="button" class="linkbtn" data-homes-clear>Clear filters</button>`
      : none ? `None match your filters. <button type="button" class="linkbtn" data-homes-clear>Clear filters</button>` : "";
  }
  panel.querySelectorAll('input[name="shade"]').forEach((input) => { input.checked = input.value === (state.shade || ""); });
  const shown = state.onMap || [];
  LINES.forEach((l) => {
    const input = panel.querySelector(`input[data-line="${CSS.escape(l.key)}"]`);
    if (input) input.checked = state.lines.has(l.key);
    const cell = panel.querySelector(`[data-layer-n="${CSS.escape(l.key)}"]`);
    // A count only once the build has tagged projects for it; until then "0" would mislead.
    const tagged = l.count && state.projects.some((p) => p[l.tag] !== undefined);
    if (cell && l.dots) cell.textContent = numberWithCommas(state.homes ? homesShown(l.dots).length : homesCount(l.dots));
    else if (cell) cell.textContent = tagged ? numberWithCommas(shown.filter(l.count).length) : "";
  });
  const on = [activeShade(), ...activeLines()].filter(Boolean);
  const summary = panel.querySelector("[data-layers-on]");
  // What's on, each with its own off button, in a bar that stays at the top
  // of the panel however far it's scrolled (issue 106).
  if (summary) {
    summary.innerHTML = on.length ? on.map((d) => {
      const off = d === activeShade() ? "shade" : `line:${d.key}`;
      return `<button type="button" class="layers__chip" data-layer-off="${escapeHtml(off)}" aria-label="Turn off ${escapeHtml(d.label)}">${escapeHtml(d.label)}<span aria-hidden="true">×</span></button>`;
    }).join("") : `<span class="layers__none">No layers on</span>`;
  }
  const top = panel.querySelector("[data-layers-top]");
  if (top) top.classList.toggle("is-on", on.length > 0);
  panel.querySelectorAll("[data-sect-on]").forEach((cell) => {
    const n = on.filter((d) => d.group === cell.dataset.sectOn).length;
    cell.textContent = n ? `${n} on` : "";
  });
}

// Keeps the open panel inside the map, which is short on phones.
function placeLayersPanel() {
  const details = document.getElementById("layers");
  const panel = document.getElementById("layers-panel");
  const wrap = details.closest(".mapwrap") || document.body;
  const top = panel.getBoundingClientRect().top;
  const bottom = wrap.getBoundingClientRect().bottom;
  panel.style.maxHeight = `${Math.max(200, Math.min(520, bottom - top - 12))}px`;
}

function wireLayers() {
  const details = document.getElementById("layers");
  const panel = document.getElementById("layers-panel");
  if (!details) return;
  details.addEventListener("toggle", () => {
    if (!details.open) return;
    drawLayersPanel();
    placeLayersPanel();
  });
  panel.addEventListener("click", (e) => {
    if (e.target.closest("[data-homes-clear]")) { clearFilters(); syncLayersPanel(); }
  });
  panel.addEventListener("change", (e) => {
    const input = e.target;
    if (input.name === "shade") return setShade(input.value || null);
    if (input.dataset.line) return setLine(input.dataset.line, input.checked);
  });
  // A shading that's already on turns off when it's picked again (issue 106).
  panel.addEventListener("pointerdown", (e) => {
    const radio = e.target.closest("label")?.querySelector('input[name="shade"]');
    if (radio) radio.dataset.was = radio.checked && radio.value ? "1" : "";
  }, true);
  panel.addEventListener("keydown", (e) => {
    const t = e.target;
    if ((e.key === " " || e.key === "Enter") && t.name === "shade" && t.value && t.checked) {
      e.preventDefault();
      setShade(null);
    }
  });
  panel.addEventListener("click", (e) => {
    const t = e.target;
    if (t.name === "shade" && t.dataset.was === "1") {
      t.dataset.was = "";
      setShade(null);
      return;
    }
    const off = e.target.closest("[data-layer-off]");
    if (off) {
      const what = off.dataset.layerOff;
      if (what === "shade") setShade(null); else setLine(what.slice(5), false);
      return;
    }
    if (!e.target.closest("[data-layers-clear]")) return;
    state.shade = null;
    state.lines.clear();
    syncLayers();
    writeUrl();
  });
  // Closes like the filter checklists: a click outside, or Escape.
  document.addEventListener("click", (e) => {
    if (details.open && !e.composedPath().includes(details)) details.open = false;
  });
  details.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && details.open) {
      e.stopPropagation();
      details.open = false;
      details.querySelector("summary").focus();
    }
  });
}

// ---- the key, the hover card and the saved image ----

// Short credits for whatever layers are on, for the key and saved images.
function layerCredits() {
  const files = [...new Set([...(activeShade() ? [activeShade().file] : []), ...activeLines().map((l) => l.file)])];
  const credit = {
    tracts: () => `U.S. Census Bureau, ${(layerMeta.tracts && layerMeta.tracts.vintage) || "ACS"} 5-year estimates`,
    zoning: () => "City of Spokane", "historic-districts": () => "City of Spokane", mfte: () => "City of Spokane",
    centers: () => "City of Spokane", holc: () => "Mapping Inequality, University of Richmond (CC BY-NC)",
    oz2: () => "U.S. Treasury", qct: () => `HUD${layerMeta.qct && layerMeta.qct.year ? ` (${layerMeta.qct.year})` : ""}`,
    transit: () => "Spokane Transit", hpt: () => "Spokane Transit", neighborhoods: () => "City of Spokane", "council-districts": () => "City of Spokane",
    "wildfire-hazard": () => `Washington DNR ${fireDraft() ? "draft " : ""}hazard map`, wui: () => "Washington DNR WUI map (2019)",
    houses: () => "City of Spokane permit map", adus: () => "City of Spokane permit map",
    ehd: () => `Washington DOH${layerMeta.ehd && layerMeta.ehd.draft === false ? "" : " (draft)"}`,
    trees: () => `Tree Equity Score, American Forests${layerMeta.trees && layerMeta.trees.vintage ? ` (${layerMeta.trees.vintage})` : ""}`,
  };
  return [...new Set(files.map((f) => credit[f]()))];
}

// Legend entries: for the shaded layer, its swatches and labels; for each
// outline, its line style. Shared by the map key and the saved image.
function shadeLegend() {
  const s = activeShade();
  if (!s) return null;
  if (s.census) {
    const breaks = breaksOf(s);
    const colors = colorsOf(s);
    const ticks = s.key === "growth" ? ["0%", "+5%", "+10%", "+25%"] : breaks.map((b) => layerNumber(b, s.unit, true));
    return { kind: "ramp", title: s.label, colors, ticks, note: s.key === "growth" ? "Darkest grew most; tan lost people" : "Estimates; hatched where least reliable" };
  }
  if (s.measure) {
    const ticks = s.ticks || breaksOf(s).map((b) => layerNumber(b, s.unit, true));
    return { kind: "ramp", title: s.label, colors: colorsOf(s), ticks, note: s.note };
  }
  if (s.key === "zoning") return { kind: "cats", title: "Zoning", items: ZONE_FAMILIES.map(([f, c]) => [f, LAYER_COLOR[c]]) };
  if (s.key === "wildfire") {
    return { kind: "cats", title: "Wildfire hazard", items: FIRE_LEVELS.map((l, i) => [l, fireColor(i)]) };
  }
  return { kind: "cats", title: "1938 HOLC grades", items: HOLC_GRADES.map(([g, word, c]) => [`${g} “${word}”`, LAYER_COLOR[c]]) };
}
const lineLegend = () => activeLines().flatMap((l) => {
  const st = LINE_STYLE[l.key];
  const color = LAYER_COLOR[st.color];
  if (l.dots) return [{ label: l.dots === "adu" ? "ADU added to a home" : "Single-family home, built one at a time", color, dot: true }];
  if (l.key === "hpt") return [{ label: "Rapid transit, open", color, dash: null }, { label: "Rapid transit, planned", color, dash: st.plannedDash }];
  return [{ label: l.label, color, dash: st.dash, fill: l.key === "transit" }];
});

function layerKeyHtml() {
  const sh = shadeLegend();
  const lines = lineLegend();
  if (!sh && !lines.length) return "";
  let html = "";
  if (sh && sh.kind === "ramp") {
    html += `<div class="mapkey__layer"><p class="mapkey__title">${escapeHtml(sh.title)}</p>
      <div class="ramp">${sh.colors.map((c) => `<span style="background:${c}"></span>`).join("")}</div>
      <div class="ramp__ticks">${sh.ticks.map((t, i) => `<span style="left:${(i + 1) * 20}%">${escapeHtml(t)}</span>`).join("")}</div>
      <p class="mapkey__note">${escapeHtml(sh.note)}</p></div>`;
  } else if (sh) {
    html += `<div class="mapkey__layer"><p class="mapkey__title">${escapeHtml(sh.title)}</p>
      <ul class="mapkey__cats">${sh.items.map(([label, c]) => `<li><span class="mapkey__swatch" style="background:${c}"></span>${escapeHtml(label)}</li>`).join("")}</ul></div>`;
  }
  if (lines.length) {
    html += `<ul class="mapkey__lines">${lines.map((l) => `<li><span class="mapkey__line${l.dot ? " is-dot" : l.dash ? (l.dash[0] < 1 ? " is-dotted" : " is-dashed") : ""}${l.fill ? " is-tint" : ""}" style="color:${l.color}"></span>${escapeHtml(l.label)}</li>`).join("")}</ul>`;
    if (lines.some((l) => l.dot) && state.homes) {
      const by = homesHiddenBy();
      const shown = Object.values(HOME_LAYERS).reduce((n, k) => n + homesShown(k).length, 0);
      if (by.length) {
        html += `<p class="mapkey__note mapkey__note--homes">Single-family homes and ADUs are hidden by ${escapeHtml(listJoin(by))}. Clear ${by.length > 1 ? "those" : "it"} to see them.</p>`;
      } else if (!shown) {
        html += `<p class="mapkey__note mapkey__note--homes">No single-family homes or ADUs match the stages, places, distance, zoning or transit picked.</p>`;
      }
    }
  }
  return html;
}

// What's under the pointer, in words: the shaded layer's value there and the
// names of any outlined areas.
function areaLines(features) {
  const out = [];
  const seen = new Set();
  features.forEach((f) => {
    const p = f.properties;
    const src = f.source.replace(/^lyr-/, "");
    const key = `${src}:${p.geoid || p.name || p.family || p.label || p.area || p.part || p.rank || p.kind || ""}`;
    if (seen.has(key)) return;
    seen.add(key);
    const s = activeShade();
    if (src === "tracts" && s && s.census) {
      const low = p[`lr_${s.m}`] === 1 ? " <span class=\"tip__low\">(less reliable)</span>" : "";
      out.push(`<b>${escapeHtml(p.name)}</b><br>${escapeHtml(s.label)}: ${escapeHtml(layerNumber(p[s.m], s.unit))}${escapeHtml(layerMargin(p[`${s.m}Moe`], s.unit))}${low}`);
    } else if (s && s.measure && src === s.file) {
      const where = p.name ? `<b>${escapeHtml(p.name)}</b><br>` : "";
      out.push(`${where}${escapeHtml(s.label)}: <b>${escapeHtml(layerNumber(p[s.m], s.unit))}</b>`
        + (s.key === "ehd" && p.impacted ? "<br>A highly impacted community (state list)" : ""));
    } else if (src === "zoning") out.push(`Zoning: <b>${escapeHtml(p.family)}</b>`);
    else if (src === "holc") {
      const g = HOLC_GRADES.find(([x]) => x === p.grade);
      out.push(`1938 grade <b>${escapeHtml(p.grade)}</b>${g ? ` (“${escapeHtml(g[1])}”)` : ""}${p.label ? ` · area ${escapeHtml(p.label)}` : ""}`);
    } else if (src === "historic-districts") out.push(`<b>${escapeHtml(p.name)}</b> Local Historic District`);
    else if (src === "mfte") out.push(`MFTE: <b>${escapeHtml(p.name)}</b> (${escapeHtml(p.terms)})`);
    else if (src === "oz2") out.push("<b>Opportunity Zone</b> from Jan. 1, 2027");
    else if (src === "qct") out.push(`<b>HUD Qualified Census Tract</b>${p.year ? ` (${p.year})` : ""}`);
    else if (src === "centers") out.push(`<b>${escapeHtml(p.name)}</b>${p.kind ? ` · ${escapeHtml(p.kind)}` : ""}`);
    else if (src === "transit") out.push(p.part === "route" ? `Frequent bus: <b>Route ${escapeHtml(p.route)}</b>` : "Within ¼ mile of a frequent bus stop");
    else if (src === "wildfire-hazard") out.push(`Wildfire hazard: <b>${escapeHtml(FIRE_LEVELS[p.rank] || "")}</b>`);
    else if (src === "hpt") out.push(`<b>${escapeHtml(p.name)}</b> · ${p.status === "planned" ? "planned" : "open"}${p.note ? `<br>${escapeHtml(p.note)}` : ""}`);
    else if (src === "neighborhoods") out.push(`<b>${escapeHtml(p.name)}</b> neighborhood`);
    else if (src === "council-districts") out.push(`City Council <b>${escapeHtml(p.name)}</b>`);
    else if (src === "houses" || src === "adus") out.push(homeCard(p));
    else if (src === "wui") out.push(`<b>${escapeHtml(cap(WUI_WORDS[p.kind] || WUI_WORDS.wui))}</b>`);
  });
  return out;
}

// A house or ADU's card: what, the stage, where, and its city permit.
const HOME_STAGE = { Applied: "permit applied for", Approved: "permit approved", "Under Construction": "under construction", Complete: "finished" };
function homeCard(p) {
  const what = p.kind === "adu" ? "ADU" : "Single-family home";
  return `<b>${escapeHtml(what)}</b> · ${escapeHtml(HOME_STAGE[p.stage] || String(p.stage).toLowerCase())}`
    + (p.address ? `<br>${escapeHtml(p.address)}` : "")
    + (p.subdivision ? `<br>In the ${escapeHtml(String(p.subdivision).replace(/^the\s+/i, ""))} subdivision` : "")
    + (p.rebuild ? "<br>Rebuilding a home lost to fire" : "")
    + (p.url ? `<br><a href="${escapeHtml(p.url)}" target="_blank" rel="noopener">Permit ${escapeHtml(p.id)}</a>` : `<br>Permit ${escapeHtml(p.id)}`);
}

// A click on a house or ADU dot keeps its card open, so the permit link can
// be followed (hover cards move with the pointer).
const homeTip = { popup: null };
function wireHomeClicks() {
  map.on("click", (e) => {
    const ids = Object.keys(HOME_LAYERS).map((f) => `lyr-${f}-dot`).filter((id) => map.getLayer(id));
    if (!ids.length || picking) return;
    if (map.queryRenderedFeatures(e.point, { layers: ["project-hit"] }).length) return; // the projects win
    const hit = map.queryRenderedFeatures(e.point, { layers: ids })[0];
    if (!hit) return;
    if (areaTip.popup) areaTip.popup.remove();
    homeTip.popup ||= new maplibregl.Popup({ closeButton: true, closeOnClick: true, offset: 8, maxWidth: "260px", className: "tip tip--home" });
    homeTip.popup.setLngLat(hit.geometry.coordinates).setHTML(homeCard(hit.properties)).addTo(map);
  });
}

function showAreaTip(e) {
  const ids = hoverLayerIds();
  const hideTip = () => { if (areaTip.popup) areaTip.popup.remove(); };
  if (!ids.length || picking) return hideTip();
  if (map.queryRenderedFeatures(e.point, { layers: ["project-hit"] }).length) return hideTip(); // the dots win
  const lines = areaLines(map.queryRenderedFeatures(e.point, { layers: ids }));
  if (!lines.length) return hideTip();
  areaTip.popup ||= new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10, maxWidth: "260px", className: "tip tip--area" });
  areaTip.popup.setLngLat(e.lngLat).setHTML(lines.join("<br>")).addTo(map);
}

function wireAreaTips() {
  wireHomeClicks();
  const canHover = window.matchMedia("(hover: hover)").matches;
  if (canHover) {
    map.on("mousemove", showAreaTip);
    map.getCanvas().addEventListener("mouseleave", () => { if (areaTip.popup) areaTip.popup.remove(); });
  } else {
    // Phones: a tap on the map (not on a dot) says what's there.
    map.on("click", (e) => {
      if (picking || Date.now() - pickedAt < 400) return;
      if (homeTip.popup && homeTip.popup.isOpen()) return;   // a house or ADU card opened instead
      showAreaTip(e);
    });
  }
}

// Saved map image: how much room the layer legend needs (output pixels per
// 1,000 of width), and drawing it.
const exportRows = () => (activeShade() ? 1 : 0) + (activeLines().length ? 1 : 0);
const exportBand = () => ({ top: BAND.top, bottom: BAND.bottom + (exportRows() ? exportRows() * 34 + 17 : 0) });

function drawLayerLegend(ctx, u, side, outW, y0) {
  const type = Share.brandFonts();
  let y = y0;
  const sh = shadeLegend();
  if (sh) {
    y += 34 * u;
    ctx.font = `600 ${14 * u}px ${type.sans}`;
    ctx.fillStyle = BRAND.ink;
    const title = fitText(ctx, sh.title, outW * 0.42);
    ctx.fillText(title, side, y - 6 * u);
    let x = side + ctx.measureText(title).width + 16 * u;
    if (sh.kind === "ramp") {
      const w = 40 * u, h = 10 * u;
      sh.colors.forEach((c, i) => { ctx.fillStyle = c; ctx.fillRect(x + i * w, y - 15 * u, w, h); });
      ctx.font = `500 ${11 * u}px ${type.sans}`;
      ctx.fillStyle = BRAND["ink-2"];
      ctx.textAlign = "center";
      sh.ticks.forEach((t, i) => ctx.fillText(t, x + (i + 1) * w, y + 8 * u));
      ctx.textAlign = "left";
      ctx.font = `500 ${11.5 * u}px ${type.sans}`;
      ctx.fillStyle = BRAND.muted;
      ctx.fillText(fitText(ctx, sh.note, outW - side - (x + 5 * w + 14 * u)), x + 5 * w + 14 * u, y - 6 * u);
    } else {
      ctx.font = `500 ${13 * u}px ${type.sans}`;
      sh.items.forEach(([label, c]) => {
        const w = 16 * u + ctx.measureText(label).width + 16 * u;
        if (x + w > outW - side) return;
        ctx.fillStyle = c;
        ctx.fillRect(x, y - 16 * u, 11 * u, 11 * u);
        ctx.fillStyle = BRAND.ink;
        ctx.fillText(label, x + 16 * u, y - 6 * u);
        x += w;
      });
    }
  }
  const lines = lineLegend();
  if (lines.length) {
    y += 34 * u;
    let x = side;
    ctx.font = `500 ${13 * u}px ${type.sans}`;
    lines.forEach((l) => {
      const w = 24 * u + ctx.measureText(l.label).width + 18 * u;
      if (x + w > outW - side) return;
      if (l.fill) { ctx.fillStyle = withAlpha(l.color, 0.18); ctx.fillRect(x, y - 16 * u, 18 * u, 12 * u); }
      if (l.dot) {
        ctx.fillStyle = withAlpha(l.color, 0.85);
        ctx.beginPath(); ctx.arc(x + 9 * u, y - 10 * u, 4.5 * u, 0, 2 * Math.PI); ctx.fill();
        ctx.fillStyle = BRAND.ink;
        ctx.fillText(l.label, x + 24 * u, y - 6 * u);
        x += w;
        return;
      }
      ctx.strokeStyle = l.color;
      ctx.lineWidth = 2.2 * u;
      ctx.setLineDash(l.dash ? (l.dash[0] < 1 ? [1.2 * u, 3.5 * u] : [6 * u, 3 * u]) : []);
      ctx.beginPath(); ctx.moveTo(x, y - 10 * u); ctx.lineTo(x + 18 * u, y - 10 * u); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = BRAND.ink;
      ctx.fillText(l.label, x + 24 * u, y - 6 * u);
      x += w;
    });
  }
}

// ---- saving the map as an image ------------------------------------------------
//
// "Save image" offers the current view or three sizes made for social posts.
// The picture is drawn by a hidden second map of exactly that size (the
// visible map's WebGL drawing is cleared after every frame, and resizing it
// would make the page jump), using the visible map's style: same dots,
// filters, outlines and Near circle. Always the plain map: Esri's terms for
// saving satellite imagery haven't been checked. Then a title band, a key
// and the required map credits are drawn around it, and it's saved as a
// JPEG (on phones, offered to the share sheet so it can go to Photos).

const EXPORT_SIZES = [
  { id: "view", label: "Current view", note: "The map as you see it" },
  { id: "square", label: "Square", note: "1080 × 1080, for Instagram", w: 1080, h: 1080 },
  { id: "landscape", label: "Landscape", note: "1200 × 630, for links and X", w: 1200, h: 630 },
  { id: "portrait", label: "Portrait", note: "1080 × 1350, for Instagram", w: 1080, h: 1350 },
];

// Required credits for the base map (OpenFreeMap's tiles, built from
// OpenMapTiles and OpenStreetMap data).
const MAP_CREDIT = "Map: OpenFreeMap, © OpenMapTiles, data © OpenStreetMap contributors";

// Room the title band and the key take, in output pixels per 1,000 pixels of
// width; the hidden map leaves that much padding so no dot hides under them.
const BAND = { top: 112, bottom: 78 };

function waitForIdle(m, ms = 9000) {
  return new Promise((resolve) => {
    let done = false;
    const finish = () => { if (!done) { done = true; resolve(); } };
    m.once("idle", finish);
    setTimeout(finish, ms); // a tile that never arrives shouldn't block the save
  });
}

// Draws the visible map's style into a hidden map of cssW x cssH at the given
// pixel ratio, covering the visible map's view. Returns its canvas, the area
// it shows, and a function to clean up.
async function renderMapCopy(cssW, cssH, ratio, pad) {
  const box = document.createElement("div");
  box.style.cssText = `position:fixed;left:-10000px;top:0;width:${cssW}px;height:${cssH}px;`;
  document.body.appendChild(box);
  const style = map.getStyle();
  style.layers = style.layers.map((l) =>
    l.id === "satellite" ? { ...l, layout: { ...(l.layout || {}), visibility: "none" } } : l
  );
  // Saved images are always light (#97), like the share cards: the base map's
  // colors as shipped, and the site's layers in their light colors.
  if (isDark()) {
    const shipped = new Map(baseColors.map((c) => [`${c.id}|${c.prop}`, c.value]));
    const swap = swapTable(mapTokens(), lightMapTokens());
    style.layers = style.layers.map((l) => {
      if (!l.paint) return l;
      const paint = { ...l.paint };
      Object.keys(paint).forEach((k) => {
        if (!k.endsWith("-color")) return;
        const key = `${l.id}|${k}`;
        paint[k] = shipped.has(key) ? shipped.get(key) : swapColors(paint[k], swap);
      });
      return { ...l, paint };
    });
  }
  const copy = new maplibregl.Map({
    container: box, style, interactive: false, attributionControl: false,
    preserveDrawingBuffer: true, pixelRatio: ratio, fadeDuration: 0,
    bounds: map.getBounds(), fitBoundsOptions: { padding: pad },
  });
  // The hatch for unreliable Census estimates is an image the style names
  // but doesn't carry; give the copy its own.
  copy.on("styleimagemissing", (e) => {
    if (e.id === "hatch" && !copy.hasImage("hatch")) copy.addImage("hatch", hatchImage(), { pixelRatio: 2 });
  });
  await new Promise((resolve, reject) => {
    copy.once("load", resolve);
    setTimeout(() => reject(new Error("the map copy didn't load")), 15000);
  });
  setShadeOpacity(copy, false); // the copy is always the plain map
  // Plain-map label halos, in case the visible map is on satellite.
  labelLayers.forEach((layer) => {
    try {
      copy.setPaintProperty(layer.id, "text-halo-width", layer.haloWidth);
      const shipped = baseColors.find((c) => c.id === layer.id && c.prop === "text-halo-color");
      if (shipped) copy.setPaintProperty(layer.id, "text-halo-color", shipped.value);
    } catch (error) { /* not every label has a halo */ }
  });
  if (state.selected && copy.getSource("projects")) {
    copy.setFeatureState({ source: "projects", id: state.selected }, { selected: true });
  }
  await waitForIdle(copy);
  return { canvas: copy.getCanvas(), bounds: copy.getBounds(), done: () => { copy.remove(); box.remove(); } };
}

function fitText(ctx, text, maxW) {
  if (ctx.measureText(text).width <= maxW) return text;
  let t = text;
  while (t.length > 1 && ctx.measureText(`${t}…`).width > maxW) t = t.slice(0, -1);
  return `${t.trimEnd()}…`;
}

// Title band, key and credits around the map picture.
function composeMapImage(mapCanvas, outW, outH, inView) {
  const out = document.createElement("canvas");
  out.width = outW;
  out.height = outH;
  const ctx = out.getContext("2d");
  const u = outW / 1000; // layout unit: everything scales with the width
  ctx.fillStyle = BRAND.paper;
  ctx.fillRect(0, 0, outW, outH);
  ctx.drawImage(mapCanvas, 0, 0, outW, outH);

  const band = exportBand();
  const top = band.top * u, bottom = band.bottom * u, side = 32 * u;
  ctx.fillStyle = withAlpha(BRAND.paper, 0.95);
  ctx.fillRect(0, 0, outW, top);
  ctx.fillRect(0, outH - bottom, outW, bottom);
  ctx.fillStyle = BRAND.ink;
  ctx.fillRect(0, top - Math.max(1, u), outW, Math.max(1, u));
  ctx.fillRect(0, outH - bottom, outW, Math.max(1, u));
  // The Spokane Rising teal across the top, as on the site.
  ctx.fillStyle = BRAND.accent;
  ctx.fillRect(0, 0, outW, Math.max(2, 5 * u));

  // The logo, then the title: "Spokane in Progress", then what's shown.
  let tx = side;
  if (LOGO.complete && LOGO.naturalWidth) {
    const ls = 70 * u;
    ctx.drawImage(LOGO, side, 22 * u, ls, ls);
    tx = side + ls + 18 * u;
  }
  ctx.fillStyle = BRAND.ink;
  ctx.textBaseline = "alphabetic";
  const type = Share.brandFonts();
  ctx.font = type.canvas(34 * u);
  ctx.fillText("Spokane ", tx, 52 * u);
  const w1 = ctx.measureText("Spokane ").width;
  ctx.font = type.canvas(34 * u, true);
  ctx.fillText("in Progress", tx + w1, 52 * u);

  const homes = unitsOf(inView);
  const tally = `${plural(inView.length, "housing project", "housing projects")}${homes ? ` with at least ${plural(homes, "home", "homes")}` : ""}`;
  const filters = filtersInWords();
  const line = filters ? `${filters[0].toUpperCase()}${filters.slice(1)}: ${tally}` : `${tally[0].toUpperCase()}${tally.slice(1)} on this map`;
  ctx.font = `500 ${21 * u}px ${type.sans}`;
  ctx.fillStyle = BRAND["ink-2"];
  ctx.fillText(fitText(ctx, line, outW - side - tx), tx, 86 * u);

  // Key: the stages on this map.
  const present = STAGES.filter((s) => inView.some((p) => p.status === s.name));
  ctx.font = `500 ${15 * u}px ${type.sans}`;
  let x = side;
  const ky = outH - bottom + 28 * u;
  present.forEach((s) => {
    const label = stageName(s.name);
    const w = 14 * u + ctx.measureText(label).width + 18 * u;
    if (x + w > outW - side) return;
    ctx.fillStyle = s.color;
    ctx.beginPath();
    ctx.arc(x + 5 * u, ky - 5 * u, 5 * u, 0, 2 * Math.PI);
    ctx.fill();
    ctx.fillStyle = BRAND.ink;
    ctx.fillText(label, x + 14 * u, ky);
    x += w;
  });
  // The map layers that are on: the shaded layer's key, then the outlines.
  drawLayerLegend(ctx, u, side, outW, ky);

  // Credits: the site and data date, then the map's required credit.
  ctx.fillStyle = BRAND.muted;
  ctx.font = `500 ${12.5 * u}px ${type.sans}`;
  if (exportRows()) ctx.fillText(fitText(ctx, `Layers: ${layerCredits().join("; ")}`, outW - 2 * side), side, outH - 47 * u);
  ctx.fillText(fitText(ctx, `${Share.creditLine(state.builtAt)} · Circle size shows homes`, outW - 2 * side), side, outH - 30 * u);
  ctx.fillText(fitText(ctx, MAP_CREDIT, outW - 2 * side), side, outH - 13 * u);
  return out;
}

async function saveMapImage(size, button) {
  // Only the style needs to be in; the copy waits for its own tiles.
  if (!map || !map.isStyleLoaded() || !map.getSource("projects")) {
    return Share.toast("The map is still loading. Try again in a moment.");
  }
  button.setAttribute("aria-busy", "true");
  button.dataset.tip = "Saving…";
  Share.retip(button);
  let copy = null;
  try {
    await Share.fontsReady();
    const container = map.getContainer();
    const outW = size.w || Math.round(container.clientWidth * Math.min(2, window.devicePixelRatio || 1));
    const outH = size.h || Math.round(container.clientHeight * Math.min(2, window.devicePixelRatio || 1));
    // Draw the map at a size where labels read naturally: a 1080-wide image
    // gets a ~540-wide map at twice the detail.
    const ratio = size.w ? 2 : Math.min(2, window.devicePixelRatio || 1);
    const cssW = Math.round(outW / ratio), cssH = Math.round(outH / ratio);
    const band = exportBand();
    const pad = { top: (band.top * outW / 1000) / ratio + 8, bottom: (band.bottom * outW / 1000) / ratio + 8, left: 12, right: 12 };
    copy = await renderMapCopy(cssW, cssH, ratio, pad);
    const inView = (state.onMap || []).filter((p) => Number.isFinite(p.lng) && copy.bounds.contains([p.lng, p.lat]));
    const image = inLight(() => composeMapImage(copy.canvas, outW, outH, inView));
    const name = Share.filename(["map", size.id === "view" ? "" : size.id], "jpg", state.builtAt || new Date());
    const blob = await new Promise((resolve, reject) =>
      image.toBlob((b) => (b ? resolve(b) : reject(new Error("no image"))), "image/jpeg", 0.92)
    );
    // Phones: the share sheet, which can save to Photos. Elsewhere: a download.
    const file = new File([blob], name, { type: "image/jpeg" });
    if (Share.prefersNativeShare() && navigator.canShare && navigator.canShare({ files: [file] })) {
      try {
        await navigator.share({ files: [file], title: Share.SITE_NAME });
        return;
      } catch (error) {
        if (error && error.name === "AbortError") return;
      }
    }
    Share.downloadBlob(blob, name);
    Share.toast("Map image saved");
  } catch (error) {
    console.warn(error);
    Share.toast("Couldn’t save the map image. Please try again.");
  } finally {
    if (copy) copy.done();
    button.removeAttribute("aria-busy");
    delete button.dataset.tip;
    Share.retip(button);
  }
}

function wireSaveMap() {
  const button = document.getElementById("save-map");
  if (!button) return;
  button.addEventListener("click", () => {
    if (button.getAttribute("aria-busy") === "true") return;
    Share.menu(button, EXPORT_SIZES.map((s) => ({
      id: s.id, label: s.label, note: s.note, onSelect: () => saveMapImage(s, button),
    })), { label: "Save the map as an image" });
  });
}

// ---- whole city, and getting around the map by keyboard ----------------------

// The city's outer edge, from the council districts in boundaries.geojson;
// the fixed box until (or unless) that file loads.
function cityBounds() {
  const districts = outlines ? outlines.features.filter((f) => f.properties.kind === "district") : [];
  if (!districts.length) return CITY_BOUNDS;
  const b = new maplibregl.LngLatBounds();
  districts.forEach((f) => {
    const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
    polys.forEach((poly) => poly[0].forEach((pt) => b.extend(pt)));
  });
  return b.toArray();
}

function showWholeCity() {
  if (!map) return;
  loadOutlines().then(() => map.fitBounds(cityBounds(), { padding: 24, duration: 700 }));
}

// A map button under + and −: zoom out to the whole city.
// Scale bar in miles (issue 233): "¼ mi", "½ mi", "1 mi", never feet. The
// longest of these steps that fits in 110px, measured across the map's middle.
const MILE_STEPS = [[1 / 8, "⅛"], [1 / 4, "¼"], [1 / 2, "½"], [1, "1"], [2, "2"], [5, "5"], [10, "10"], [20, "20"]];
class MilesScale {
  onAdd(m) {
    this.map = m;
    this.box = document.createElement("div");
    this.box.className = "maplibregl-ctrl maplibregl-ctrl-scale mscale";
    this.box.setAttribute("aria-hidden", "true");
    this.draw = () => {
      const h = m.getContainer().clientHeight / 2;
      const a = m.unproject([0, h]), b = m.unproject([100, h]);
      const pxPerMile = 100 / (a.distanceTo(b) / 1609.344);
      if (!Number.isFinite(pxPerMile) || pxPerMile <= 0) return;
      const fit = MILE_STEPS.filter(([mi]) => mi * pxPerMile <= 110);
      const [mi, label] = fit.length ? fit[fit.length - 1] : MILE_STEPS[0];
      this.box.style.width = `${Math.round(mi * pxPerMile)}px`;
      this.box.textContent = `${label} mi`;
    };
    m.on("move", this.draw);
    m.on("resize", this.draw);
    this.draw();
    return this.box;
  }
  onRemove() { this.map.off("move", this.draw); this.map.off("resize", this.draw); this.box.remove(); }
}

class WholeCityControl {
  onAdd() {
    this.box = document.createElement("div");
    this.box.className = "maplibregl-ctrl maplibregl-ctrl-group";
    this.box.innerHTML = `<button type="button" class="iconbtn citybtn" id="whole-city" aria-label="Show the whole city">${Share.icon("city")}</button>`;
    this.box.querySelector("button").addEventListener("click", showWholeCity);
    return this.box;
  }
  onRemove() { this.box.remove(); }
}

// On the focused map: arrows pan and + / − zoom (MapLibre's own), [ and ]
// step through the projects in view from the middle outward, Enter opens the
// one stepped to, 0 shows the whole city. A hint shows while the map has
// keyboard focus, and a hidden live line reads out each project.
let stepList = [], stepAt = -1;
const stepTip = () => (stepTip.popup ||= new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, maxWidth: "280px", className: "tip" }));

function projectsInView() {
  const b = map.getBounds(), c = map.project(map.getCenter());
  return (state.onMap || [])
    .filter((p) => Number.isFinite(p.lng) && b.contains([p.lng, p.lat]))
    .map((p) => ({ p, d: map.project([p.lng, p.lat]).dist(c) }))
    .sort((a, z) => a.d - z.d)
    .map((x) => x.p);
}

function step(by) {
  if (stepAt < 0 || !stepList.length) { stepList = projectsInView(); stepAt = by > 0 ? -1 : 0; }
  if (!stepList.length) return announce("No projects in this part of the map. Zoom out with the minus key, or press 0 for the whole city.");
  stepAt = (stepAt + by + stepList.length) % stepList.length;
  const p = stepList[stepAt];
  setHover(p.id, "map");
  stepTip().setLngLat([p.lng, p.lat]).setHTML(tipHtml(p)).addTo(map);
  const homes = p.units > 0 ? `, ${plural(p.units, "home", "homes")}` : "";
  const addr = p.address ? `, ${p.address}` : "";
  announce(`${p.name}${homes}${addr}, ${p.status}. ${stepAt + 1} of ${stepList.length} in view. Press Enter to open.`);
}

function stopStepping() {
  stepList = []; stepAt = -1;
  if (stepTip.popup) stepTip.popup.remove();
}

function announce(text) {
  const box = document.getElementById("map-live");
  if (box) box.textContent = text;
}

function wireMapKeys() {
  const canvas = map.getCanvas();
  canvas.setAttribute("aria-label", "Map of projects. Arrow keys move, plus and minus zoom, square brackets step through projects, Enter opens one, 0 shows the whole city.");
  canvas.setAttribute("aria-describedby", "map-live");
  canvas.addEventListener("keydown", (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "]" || e.key === "[") { e.preventDefault(); step(e.key === "]" ? 1 : -1); }
    else if (e.key === "Enter" && stepAt >= 0 && stepList[stepAt]) { e.preventDefault(); const p = stepList[stepAt]; stopStepping(); select(p.id, true); }
    else if (e.key === "0") { e.preventDefault(); showWholeCity(); }
    else if (e.key === "Escape" && stepAt >= 0) { e.stopPropagation(); stopStepping(); setHover(null, "map"); announce(""); }
  });
  canvas.addEventListener("focus", () => { if (canvas.matches(":focus-visible")) document.body.dataset.mapkeys = "on"; });
  canvas.addEventListener("blur", () => { delete document.body.dataset.mapkeys; stopStepping(); setHover(null, "map"); });
  map.on("movestart", () => { if (stepAt >= 0) { stopStepping(); setHover(null, "map"); } });
}

// Skip links: past the filters to the list, or straight to the map.
function wireSkipLinks() {
  document.getElementById("skip-list").addEventListener("click", (e) => {
    e.preventDefault();
    if (window.matchMedia(PHONE).matches) setView("list");
    const first = el.cards.querySelector(".card");
    (first || el.cards).focus();
  });
  document.getElementById("skip-map").addEventListener("click", (e) => {
    e.preventDefault();
    if (window.matchMedia(PHONE).matches) setView("map");
    if (map) map.getCanvas().focus();
  });
}

// ---- light and dark on the map (issue #97) ----------------------------------------
//
// The base map (OpenFreeMap's Positron) ships light. In dark mode each of its
// colors is turned dark in place, rather than loading a second style: lightness
// is flipped (keeping a little of each color's hue), land matches the brand's
// dark map color, water sits a little darker than land, roads a little lighter,
// and labels stay light enough to read. The colors it ships with are kept, so
// switching back puts them back exactly.
//
// The site's own layers (dots, outlines, Near, the map layers) take every color
// from a brand token, so a switch swaps each token's old color for its new one.

let baseColors = [];   // [{ id, type, prop, value }]: the base map's colors as shipped
function captureBase() {
  baseColors = [];
  (map.getStyle().layers || []).forEach((l) => {
    if (l.id.startsWith("plain-")) return;   // the fallback map is drawn from tokens already
    Object.entries(l.paint || {}).forEach(([prop, value]) => {
      if (prop.endsWith("-color")) baseColors.push({ id: l.id, type: l.type, prop, value });
    });
  });
}
const isDark = () => !!(window.Theme && Theme.current() === "dark");
function baseColor(c) {
  if (!isDark()) return c.value;
  if (c.prop === "background-color" || c.prop === "text-halo-color") return BRAND["map-land"];
  const mode = c.type === "symbol" ? "text"
    : /water|ocean|lake|river|sea\b/i.test(c.id) ? "water"
    : c.type === "line" && /road|street|highway|motorway|trunk|primary|secondary|tertiary|minor|service|path|track|bridge|tunnel|rail|transport|aeroway/i.test(c.id) ? "road"
    : "fill";
  return mapColors(c.value, (rgba) => darken(rgba, mode));
}
function paintBase() {
  baseColors.forEach((c) => {
    try { map.setPaintProperty(c.id, c.prop, baseColor(c)); } catch (error) { /* a layer the style removed */ }
  });
}
const baseHalo = (id) => {
  const c = baseColors.find((b) => b.id === id && b.prop === "text-halo-color");
  return c ? baseColor(c) : isDark() ? BRAND["map-land"] : BRAND.surface;
};

// Every color string inside a paint value (plain, or inside an expression).
function mapColors(value, fn) {
  if (Array.isArray(value)) return value.map((v) => mapColors(v, fn));
  if (typeof value !== "string") return value;
  const c = parseColor(value);
  return c ? fn(c) : value;
}
function parseColor(str) {
  const s = str.trim().toLowerCase();
  let m;
  if (s === "white") return [255, 255, 255, 1];
  if (s === "black") return [0, 0, 0, 1];
  if ((m = s.match(/^#([0-9a-f]{3,8})$/))) {
    let h = m[1];
    if (h.length <= 4) h = [...h].map((x) => x + x).join("");
    const n = (i) => parseInt(h.slice(i, i + 2), 16);
    return [n(0), n(2), n(4), h.length === 8 ? n(6) / 255 : 1];
  }
  if ((m = s.match(/^rgba?\(([^)]*)\)$/))) {
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(parseFloat);
    return p.length >= 3 ? [p[0], p[1], p[2], p.length > 3 ? p[3] : 1] : null;
  }
  if ((m = s.match(/^hsla?\(([^)]*)\)$/))) {
    const p = m[1].split(/[\s,/]+/).filter(Boolean).map(parseFloat);
    if (p.length < 3) return null;
    const h = (((p[0] % 360) + 360) % 360) / 360, sat = p[1] / 100, lig = p[2] / 100;
    const q = lig < 0.5 ? lig * (1 + sat) : lig + sat - lig * sat, pp = 2 * lig - q;
    const ch = (t) => {
      t = (t + 1) % 1;
      const v = t < 1 / 6 ? pp + (q - pp) * 6 * t : t < 1 / 2 ? q : t < 2 / 3 ? pp + (q - pp) * (2 / 3 - t) * 6 : pp;
      return Math.round(v * 255);
    };
    return [ch(h + 1 / 3), ch(h), ch(h - 1 / 3), p.length > 3 ? p[3] : 1];
  }
  return null;
}
// sRGB <-> OKLab (Björn Ottosson's matrices).
const toLin = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
const fromLin = (v) => Math.round(255 * Math.min(1, Math.max(0, v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055)));
function toLab([r, g, b]) {
  [r, g, b] = [r, g, b].map(toLin);
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}
function fromLab([L, a, b]) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s].map(fromLin);
}
// Positron's land is near L 0.96; ours goes to the brand's dark land color.
function darken(rgba, mode) {
  const [L, a, b] = toLab(rgba);
  const land = toLab(parseColor(BRAND["map-land"]))[0];
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const flip = land + (0.96 - L) * 0.85;   // light -> dark, dark -> light
  const L2 = mode === "water" ? clamp(land - (0.96 - L) * 0.3, 0.1, land)
    : mode === "road" ? land + Math.max(0, L - 0.8) * 0.6
    : mode === "text" ? clamp(flip, 0.62, 0.88)
    : clamp(flip, 0.12, 0.9);
  const [r, g, bl] = fromLab([L2, a * 0.7, b * 0.7]);
  return rgba[3] < 1 ? `rgba(${r}, ${g}, ${bl}, ${rgba[3]})` : `rgb(${r}, ${g}, ${bl})`;
}

// The token colors the site's own map layers use, now.
const mapTokens = () => ({
  ink: BRAND.ink, "ink-2": BRAND["ink-2"], muted: BRAND.muted, paper: BRAND.paper, surface: BRAND.surface,
  link: BRAND.link, other: BRAND.other, "map-bg": BRAND["map-bg"],
  ...Object.fromEntries(STAGES.map((s, i) => [`stage-${i}`, s.color])),
  ...LAYER_COLOR,
});
// The light versions, for saved images.
function lightMapTokens() {
  const b = readBrand(true), lc = readLayerColors(true);
  return {
    ink: b.ink, "ink-2": b["ink-2"], muted: b.muted, paper: b.paper, surface: b.surface,
    link: b.link, other: b.other, "map-bg": b["map-bg"],
    ...Object.fromEntries(STAGES.map((s, i) => [`stage-${i}`, b.stages[i] || s.color])),
    ...lc,
  };
}
// Runs fn with the light colors in place (the saved map image's frame and key).
function inLight(fn) {
  if (!isDark()) return fn();
  const keep = [BRAND, LAYER_COLOR, SEQ, STAGES];
  BRAND = readBrand(true);
  LAYER_COLOR = readLayerColors(true);
  SEQ = [1, 2, 3, 4, 5].map((i) => LAYER_COLOR[`layer-seq-${i}`]);
  STAGES = STAGES.map((s, i) => ({ ...s, color: BRAND.stages[i] || s.color }));
  try { return fn(); } finally { [BRAND, LAYER_COLOR, SEQ, STAGES] = keep; }
}
// old color -> new color, for each token whose color changes.
function swapTable(before, after) {
  const swap = {};
  Object.keys(after).forEach((k) => {
    const a = (before[k] || "").toLowerCase();
    if (a && a !== after[k].toLowerCase() && !(a in swap)) swap[a] = after[k];
  });
  return swap;
}
function applyMapTheme(before, after) {
  if (!map || !map.getStyle()) return;
  const swap = swapTable(before, after);
  const base = new Set(baseColors.map((c) => c.id));
  (map.getStyle().layers || []).forEach((l) => {
    if (base.has(l.id) || l.id === "satellite") return;
    Object.entries(l.paint || {}).forEach(([prop, value]) => {
      if (!prop.endsWith("-color")) return;
      const swapped = swapColors(value, swap);
      if (JSON.stringify(swapped) !== JSON.stringify(value)) map.setPaintProperty(l.id, prop, swapped);
    });
  });
  paintBase();
  if (map.getLayer("satellite")) setBasemap(map.getLayoutProperty("satellite", "visibility") === "visible" ? "satellite" : "map");
  if (map.hasImage && map.hasImage("hatch")) map.updateImage("hatch", hatchImage());
}
const swapColors = (v, swap) =>
  Array.isArray(v) ? v.map((x) => swapColors(x, swap)) : typeof v === "string" && swap[v.toLowerCase()] ? swap[v.toLowerCase()] : v;

document.addEventListener("themechange", () => {
  const before = mapTokens();
  BRAND = readBrand();
  LAYER_COLOR = readLayerColors();
  SEQ = [1, 2, 3, 4, 5].map((i) => LAYER_COLOR[`layer-seq-${i}`]);
  STAGES = withStageColors(STAGES);
  applyMapTheme(before, mapTokens());
  if (map && map.getStyle()) syncLayers();
});

// The street map comes from OpenFreeMap. If it doesn't answer within a few
// seconds, the map switches to a plain one drawn from the site's own city
// limits, so the dots, list and filters keep working (#79).
const BASEMAP = "https://tiles.openfreemap.org/styles/positron";
const BASEMAP_WAIT_MS = 8000;
function plainStyle() {
  return {
    version: 8,
    sources: { city: { type: "geojson", data: "/layers/city-limits.geojson" } },
    layers: [
      { id: "plain-bg", type: "background", paint: { "background-color": BRAND["map-bg"] || BRAND.paper } },
      { id: "plain-city", type: "fill", source: "city", paint: { "fill-color": BRAND.surface, "fill-opacity": 0.7 } },
      { id: "plain-city-line", type: "line", source: "city", paint: { "line-color": BRAND.muted, "line-width": 1 } },
    ],
  };
}

// Can this browser draw the map at all? (Old phones, or WebGL turned off.)
function canDrawMaps() {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch (error) {
    return false;
  }
}

function mapNote(text) {
  let note = document.getElementById("mapnote");
  if (!note) {
    note = document.createElement("p");
    note.id = "mapnote";
    note.className = "mapnote";
    note.setAttribute("role", "status");
    document.getElementById("map").after(note);
  }
  note.textContent = text;
}

function startMap() {
  if (!canDrawMaps()) {
    throw new Error("This browser can’t draw the map. The list, search and project pages all still work.");
  }
  map = new maplibregl.Map({
    container: "map",
    style: BASEMAP,
    bounds: CITY_BOUNDS,
    fitBoundsOptions: { padding: 24 },
    attributionControl: { compact: true },
  });
  // The crossfade from the last page waits for this first full draw (theme-boot).
  map.once("idle", () => document.documentElement.classList.remove("vt-wait"));
  let styled = false;
  let plain = false;
  const fallBack = () => {
    if (styled || plain) return;
    plain = true;
    map.setStyle(plainStyle());
    mapNote("The street map isn’t loading right now, so this is a plain map. Projects, filters and search work as usual.");
  };
  map.once("style.load", () => { styled = true; });
  // Dark mode (#97): turn the base map dark before its first tiles draw.
  map.on("style.load", () => { captureBase(); if (isDark()) paintBase(); });
  map.on("error", () => { if (!styled) fallBack(); });   // before the style loads, an error means the style didn't
  setTimeout(fallBack, BASEMAP_WAIT_MS);
  // Wide screens with the key card open: fit the city beside it, not under it.
  const keyPad = Sheets.phone() ? null : keyCardPadding();
  if (keyPad && keyPad.left) {
    map.setPadding(keyPad);
    map.fitBounds(CITY_BOUNDS, { padding: 24, duration: 0 });
  }
  // Phones: fit the city above the project sheet, not under it (sideways
  // phones, where the sheet covers almost half the map, issue #70).
  const sheetPx = Sheets.phone() ? parseFloat(getComputedStyle(document.body).getPropertyValue("--cover")) || 0 : 0;
  if (sheetPx > 0) {
    map.setPadding(Sheets.mapPad(sheetPx));
    map.fitBounds(CITY_BOUNDS, { padding: 24, duration: 0 });
  }

  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.addControl(new WholeCityControl(), "top-right");
  map.addControl(new MilesScale(), "bottom-right");
  wireMapKeys();

  map.on("load", () => {
    const styleLayers = map.getStyle().layers || [];
    const firstSymbol = styleLayers.find((l) => l.type === "symbol");
    firstLabelId = firstSymbol ? firstSymbol.id : null;

    labelLayers = styleLayers
      .filter((l) => l.type === "symbol" && map.getLayoutProperty(l.id, "text-field"))
      .map((l) => ({
        id: l.id,
        haloWidth: map.getPaintProperty(l.id, "text-halo-width"),
      }));

    map.addSource("satellite", {
      type: "raster",
      tiles: [SATELLITE_TILES],
      tileSize: 256,
      maxzoom: 19,
      attribution: SATELLITE_CREDIT,
    });

    map.addLayer(
      { id: "satellite", type: "raster", source: "satellite", layout: { visibility: "none" } },
      firstSymbol && firstSymbol.id
    );

    map.addSource("projects", { type: "geojson", data: toGeoJson(state.list || visible()), promoteId: "id" });

    // One layer. Filled circles sized by homes; projects with no home count
    // are hollow rings at the smallest size rather than a guessed size.
    // Bigger projects draw first so small ones on top stay clickable.
    const known = [">", ["get", "units"], 0];
    // Search misses (#55): grey, see-through and drawn underneath.
    const faded = ["boolean", ["get", "faded"], false];
    map.addLayer({
      id: "project-dot",
      type: "circle",
      source: "projects",
      layout: { "circle-sort-key": ["-", ["case", faded, -1e6, 0], ["get", "units"]] },
      paint: {
        "circle-radius": radiusExpression(),
        "circle-color": ["case", faded, BRAND.other, known, stageColorExpr(), BRAND.paper],
        "circle-opacity": ["case", faded, 0.45, known, 0.9, 1],
        "circle-stroke-opacity": ["case", faded, 0.6, 1],
        "circle-stroke-color": [
          "case",
          ["any", ["boolean", ["feature-state", "selected"], false], ["boolean", ["feature-state", "hover"], false]],
          BRAND.ink,
          faded, BRAND.surface,
          known, BRAND.surface,
          stageColorExpr(),
        ],
        "circle-stroke-width": [
          "case",
          ["boolean", ["feature-state", "selected"], false], 3,
          ["boolean", ["feature-state", "hover"], false], 2.5,
          known, 1,
          1.8,
        ],
      },
    });
    // My list (issue 445): a ring around each project that changed.
    map.addLayer({
      id: "project-changed",
      type: "circle",
      source: "projects",
      filter: ["get", "changed"],
      paint: { "circle-radius": radiusExpression(5), "circle-opacity": 0, "circle-stroke-color": BRAND.ink, "circle-stroke-width": 2 },
    });
    // An invisible ring 8px wider than each dot, so small dots are easy to tap.
    map.addLayer({
      id: "project-hit",
      type: "circle",
      source: "projects",
      paint: { "circle-radius": radiusExpression(8), "circle-opacity": 0 },
    });
    addOverlayLayers();
    wireAreaTips();
    syncLayers();
    lastMapKey = "";
    if (state.mine) render();   // a list opened before the map was ready
    markSelected();
    drawInView();
    drawNear(false);
    drawOutlines(false);
    // With "only what's in map view" on, the list follows the map.
    map.on("moveend", () => { (state.inViewOnly ? render() : drawInView()); Memory.saveView(); });
    Memory.resumeMap();

    // Picking a spot for "Near".
    map.on("click", (e) => {
      if (!picking) return;
      // The same click also reaches the dot layer's handler; pickedAt tells
      // it to ignore this one, so picking a spot never opens a project.
      pickedAt = Date.now();
      if (pickFor) {
        const done = pickFor;
        pickFor = null;
        setPicking(false);
        done({ lat: e.lngLat.lat, lng: e.lngLat.lng });
        return;
      }
      setPicking(false);
      setNear({ lat: e.lngLat.lat, lng: e.lngLat.lng, label: "the spot you picked" });
    });

    map.on("zoomend", drawMapKey);
    drawMapKey();

    document.querySelectorAll(".basemap button").forEach((button) => {
      button.addEventListener("click", () => setBasemap(button.dataset.basemap));
    });
    setBasemap(savedBasemap());

    // A dot under the pointer wins; otherwise the nearest ring around one.
    const pick = (e) => {
      const dots = map.queryRenderedFeatures(e.point, { layers: ["project-dot"] });
      if (dots.length) return dots[0];
      const near = (f) => map.project(f.geometry.coordinates).dist(e.point);
      return [...e.features].sort((a, b) => near(a) - near(b))[0];
    };
    map.on("click", "project-hit", (e) => {
      if (picking || Date.now() - pickedAt < 400) return;
      select(pick(e).properties.id, false);
    });
    // Hovering a dot rings it, highlights its row and shows its card.
    // Only on devices that can hover: a tap opens the project instead.
    const tip = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, maxWidth: "280px", className: "tip" });
    const canHover = window.matchMedia("(hover: hover)").matches;
    let tipFor = null;
    map.on("mousemove", "project-hit", (e) => {
      const f = pick(e);
      map.getCanvas().style.cursor = "pointer";
      setHover(f.properties.id, "map");
      if (!canHover) return;
      const p = projectById(f.properties.id);
      if (!p) return;
      if (tipFor !== p.id) { tip.setHTML(tipHtml(p)); tipFor = p.id; }
      tip.setLngLat(f.geometry.coordinates).addTo(map);
    });
    map.on("mouseleave", "project-hit", () => {
      map.getCanvas().style.cursor = "";
      setHover(null, "map");
      tip.remove();
      tipFor = null;
    });

    // A shared link that opened a project: center on it now the map exists.
    if (state.selected) {
      const p = state.projects.find((x) => x.id === state.selected);
      if (p) map.jumpTo({ center: [p.lng, p.lat], zoom: 15 });
    }
  });
}

// ---- loading the data, and what readers see when it fails -----------------

function showProblem(message) {
  el.countStamp.textContent = "Something is wrong";
  el.tally.textContent = "";
  el.cards.innerHTML = "";
  el.cards.removeAttribute("aria-busy");
  const lede = document.getElementById("lede");
  if (lede) { lede.classList.remove("is-loading"); lede.textContent = ""; }
  el.empty.hidden = false;
  el.empty.textContent = message;
  console.error(message);
}

async function loadData() {
  // The browser's own check with the server (Cloudflare says max-age=0,
  // must-revalidate), so an unchanged file costs a "not modified" reply, and
  // the copy index.html preloads is the one used (#79).
  const response = await fetch("/projects.json", { credentials: "same-origin" });
  if (!response.ok) {
    throw new Error(
      `projects.json returned HTTP ${response.status}. The file is probably missing from the deployment.`
    );
  }
  const payload = await response.json();
  // The offline copy answered (sw.js): say how old the projects are.
  if (response.headers.get("X-SIP-Offline")) showOffline(payload.builtAt);
  else showStale(payload);
  return payload;
}

// The city's permit map hasn't been read in 3+ days (issue #38): a quiet
// note in the offline note's spot, which the offline note replaces.
function showStale(payload) {
  const note = document.getElementById("offline");
  const text = window.Freshness ? window.Freshness.staleNote(payload) : "";
  if (!note || !text) return;
  note.textContent = text;
  note.classList.add("is-stale");
  note.hidden = false;
}

function showOffline(builtAt) {
  const note = document.getElementById("offline");
  if (!note) return;
  const when = builtAt ? ` as of ${apDate(builtAt)}` : " from your last visit";
  note.classList.remove("is-stale");
  note.textContent = `You’re offline. Showing projects${when}.`;
  note.hidden = false;
  window.addEventListener("online", () => {
    note.innerHTML = `Back online. <button type="button" class="offline__reload">Get the latest</button>`;
    note.querySelector("button").addEventListener("click", () => location.reload());
  }, { once: true });
}

// The editor (issue #1): loaded only in a browser that signed in at /admin/,
// so the public never downloads it. editor.js uses these few hooks.
window.SIPApp = {
  stages: () => STAGES,
  projectById: (id) => projectById(id),
  projects: () => state.projects,          // the editor's Merge with… search (issue 201)
  redrawTools: () => { const p = state.selected && projectById(state.selected); if (p) drawDetailTools(p); },
  // One click on the map for the editor: done({lat, lng}), or done(null) on Cancel/Escape.
  pickPoint: (done, text = "Click the map where the project is") => {
    if (!map) return done(null);
    setView("map");
    const hint = document.querySelector("#pickhint span");
    const old = hint ? hint.textContent : "";
    if (hint) hint.textContent = text;
    pickFor = (point) => { if (hint) hint.textContent = old; done(point); };
    setPicking(true);
  },
};
function loadEditor() {
  let on = false;
  try { on = localStorage.getItem("sip-editor") === "1"; } catch { /* storage blocked */ }
  if (!on) return;
  const s = document.createElement("script");
  s.src = "editor.js";
  document.head.append(s);
}

// ---- search suggestions (issue #53) ------------------------------------------
// A short list under the search box as you type, in groups: an address to
// search near, projects, places, developers and architects, glossary terms.
// Typing still narrows the list and map as before; a suggestion is a shortcut.
// The ARIA 1.2 combobox pattern: focus stays in the box, arrows move the
// highlighted option, Enter picks it, Escape closes.

const SUGGEST_MAX = { projects: 5, places: 3, people: 3, terms: 2 };
const looksLikeAddress = (q) => /^\d+\s+[a-z]/i.test(q) || /\S\s+(&|and|at)\s+\S/i.test(q);
// Every typed word starts a word of the text.
const wordsHit = (text, q) => {
  const have = ` ${words(text).join(" ")} `;
  return words(q).every((w) => have.includes(` ${w}`));
};
let glossTerms = [];

function suggestions(q) {
  const out = [];
  if (!q) return askOn ? ASK_EXAMPLES.map((x) => ({ group: "Try asking the map", kind: "ask", label: x, value: x })) : [];
  if (looksLikeAddress(q)) out.push({ group: "Near an address", kind: "near", label: `Projects near ${q}`, value: q });
  const name = (p) => words(p.name).join(" ");
  const first = words(q)[0] || "";
  const hits = state.projects.filter((p) => searchHit(p, q))
    .sort((x, y) => (name(y).startsWith(first) - name(x).startsWith(first)) || (wordsHit(y.name, q) - wordsHit(x.name, q)) || ((y.units || 0) - (x.units || 0)));
  hits.slice(0, SUGGEST_MAX.projects).forEach((p) =>
    out.push({ group: "Projects", kind: "project", label: p.name, note: [p.address, p.status && Stages.of(p)].filter(Boolean).join(" · "), value: p.id }));
  const places = [];
  (FILTERS.district.opts || []).forEach((o) => { if (o.key !== "outside" && wordsHit(`${o.label} council district`, q)) places.push({ f: "district", o }); });
  (FILTERS.hood.opts || []).forEach((o) => { if (o.key !== "outside" && wordsHit(o.label, q)) places.push({ f: "hood", o }); });
  places.slice(0, SUGGEST_MAX.places).forEach(({ f, o }) =>
    out.push({ group: "Places", kind: f, label: o.label, note: plural(state.projects.filter(o.test).length, "project", "projects"), value: o.key }));
  const people = new Map();
  state.projects.forEach((p) => (p.people || []).forEach((x) => {
    if (!wordsHit(x.name, q)) return;
    const e = people.get(x.slug) || { name: x.name, roles: new Set(), n: new Set() };
    e.roles.add(x.role.toLowerCase()); e.n.add(p.id);
    people.set(x.slug, e);
  }));
  [...people].sort((x, y) => y[1].n.size - x[1].n.size).slice(0, SUGGEST_MAX.people).forEach(([s, e]) =>
    out.push({ group: "Developers and architects", kind: "who", label: e.name,
      note: `${[...e.roles].sort().reverse().join(" and ")} · ${plural(e.n.size, "project", "projects")}`, value: s }));
  glossTerms.filter((t) => wordsHit(t.term, q)).slice(0, SUGGEST_MAX.terms).forEach((t) =>
    out.push({ group: "Glossary", kind: "term", label: t.term, note: "What it means", value: t.id }));
  if (askOn && looksLikeQuestion(q)) {
    const ask = { group: "Ask the map", kind: "ask", label: `Ask: “${q}”`, note: "Sets the filters for you", value: q };
    if (hits.length) out.push(ask); else out.unshift(ask);   // first when word search finds nothing
  }
  return out;
}

// ---- Ask the map (issue 296) ----------------------------------------------------
// A question in plain English ("apartments over 100 homes approved this year
// near Division") goes to /ask (functions/ask.js), which answers only with
// filters chosen from the ones below. They're set like any other, so the
// pills show what was picked and the reader can change it. The model never
// writes an answer. If /ask is off or fails, the words become a plain search.

const ASK_LABELS = {
  stage: "Stage", type: "Building type", size: "Number of homes", filed: "First filed",
  since: "Reached its current stage", district: "City council district", hood: "Neighborhood council",
  transit: "Distance to frequent transit", zone: "Zoning", density: "Homes per acre",
  desig: "Special areas", mfte: "Tax-exemption (MFTE) areas", incentive: "Incentives",
};
const ASK_EXAMPLES = [
  "Apartments with 100 or more homes approved this year",
  "Middle housing filed in the past 3 months",
  "Projects near Division and Wellesley, biggest first",
];
const looksLikeQuestion = (q) => q.trim().split(/\s+/).length >= 3;
let askOn = null;   // null until /ask says whether it's switched on
let asking = false;

let askCheck = null;
function checkAsk() {
  askCheck = askCheck || fetch("/ask", { signal: AbortSignal.timeout(5000) }).then((r) => (r.ok ? r.json() : {}))
    .then((a) => { askOn = !!a.on; }).catch(() => { askOn = false; });
  return askCheck;
}

function askCatalog() {
  const out = {};
  FILTER_ORDER.forEach((key) => {
    const F = FILTERS[key];
    if (F.opts && F.opts.length) out[key] = { param: F.param, label: ASK_LABELS[key] || key, options: F.opts.map((o) => [o.key, o.label]) };
  });
  return out;
}

async function askMap(q) {
  if (asking) return;
  asking = true;
  el.search.setAttribute("aria-busy", "true");
  Share.toast("Choosing filters for your question…", 15000);
  try {
    const r = await fetch("/ask", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ q, filters: askCatalog() }), signal: AbortSignal.timeout(15000),
    });
    const a = await r.json().catch(() => ({}));
    if (!r.ok || typeof a.params !== "string") throw new Error(a.error || "");
    await applyAsk(a);
  } catch (error) {
    state.query = q; el.search.value = q; render();
    Share.toast(`${error.message || "Asking didn’t work just now."} Showing a word search instead.`, 4000);
  } finally {
    asking = false;
    el.search.removeAttribute("aria-busy");
  }
}

// /ask's answer, as filters: everything else is cleared first, so the map
// shows just what the question asked for. Map layers and the view stay.
async function applyAsk(a) {
  const params = new URLSearchParams(a.params);
  state.query = ""; el.search.value = "";
  state.who = null; state.near = null;
  setInViewOnly(false);
  FILTER_ORDER.forEach((key) => {
    const F = FILTERS[key];
    setAll(key, true);
    const known = new Set(F.opts.map((o) => o.key));
    const on = (params.get(F.param) || "").split(",").filter((k) => known.has(k));
    if (on.length) state.sel[key] = new Set(on);
  });
  if (a.sort && SORTS[a.sort]) { state.sort = a.sort; document.getElementById("sort").value = a.sort; }
  render();
  let note = "Filters set from your question. Change or clear them any time.";
  const place = a.near ? await geocode(a.near) : null;
  if (place) setNear({ ...place, miles: RADII.some((x) => x[0] === a.miles) ? a.miles : 0.5 });
  else {
    if (a.near) note = `Filters set, but “${a.near}” couldn’t be found on the map.`;
    drawNear(false);
    syncNearPanel();
    if (filterOn("hood") || filterOn("district")) drawOutlines(true);
    else { drawOutlines(false); fitProjects(visible()); }
  }
  Share.toast(note, 4000);
}

function fitProjects(list) {
  const pts = list.filter((p) => Number.isFinite(p.lng));
  if (!pts.length) return;
  const xs = pts.map((p) => p.lng), ys = pts.map((p) => p.lat);
  fitTo([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]]);
}

// A developer's or architect's projects: the filter, then the map fits them.
function showWho(s) {
  state.query = ""; el.search.value = "";
  setWho(s);
  if (state.who) fitProjects(state.projects.filter(whoOk));
}

function wireSuggest() {
  const input = el.search, box = document.getElementById("search-suggest");
  if (!box) return;
  let items = [], at = -1;
  if (window.Gloss) Gloss.load().then((g) => { glossTerms = g.groups.flatMap((x) => x.terms); }).catch(() => {});

  const close = () => {
    box.hidden = true; box.innerHTML = ""; items = []; at = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  };
  const mark = (i) => {
    at = i;
    box.querySelectorAll("[role=option]").forEach((o, j) => o.setAttribute("aria-selected", String(j === i)));
    if (i < 0) return input.removeAttribute("aria-activedescendant");
    input.setAttribute("aria-activedescendant", `sg-${i}`);
    document.getElementById(`sg-${i}`).scrollIntoView({ block: "nearest" });
  };
  const open = () => {
    const q = input.value.trim();
    items = q.length >= 2 || !q ? suggestions(q) : [];
    if (!items.length) return close();
    let html = "", group = "";
    items.forEach((s, i) => {
      if (s.group !== group) {
        if (group) html += "</div>";
        group = s.group;
        html += `<div role="group" aria-labelledby="sgh-${i}"><div class="suggest__head" id="sgh-${i}" role="presentation">${escapeHtml(group)}</div>`;
      }
      html += `<div class="suggest__item" role="option" id="sg-${i}" aria-selected="false" data-i="${i}">
          <span class="suggest__label">${escapeHtml(s.label)}</span>${s.note ? `<small class="suggest__note">${escapeHtml(s.note)}</small>` : ""}
        </div>`;
    });
    box.innerHTML = html + "</div>";
    box.hidden = false;
    input.setAttribute("aria-expanded", "true");
    at = -1;
  };
  const pick = (s) => {
    close();
    if (s.kind === "project") return select(s.value, true);
    if (s.kind === "term") { location.href = `/glossary#g-${encodeURIComponent(s.value)}`; return; }
    if (s.kind === "ask") { input.value = s.value; return askMap(s.value); }
    state.query = ""; input.value = "";
    if (s.kind === "who") return showWho(s.value);
    if (s.kind === "district" || s.kind === "hood") {
      Object.keys(FILTERS).forEach((k) => { if (k === "district" || k === "hood") setAll(k, true); });
      state.sel[s.kind] = new Set([s.value]);
      render();
      drawOutlines(true);
      return;
    }
    if (s.kind === "near") {
      render();
      geocode(s.value).then((hit) => {
        if (hit) setNear(hit);
        else { state.query = s.value; input.value = s.value; render(); Share.toast("Couldn’t find that address. Try adding N, S, E or W."); }
      });
    }
  };

  input.addEventListener("input", open);
  input.addEventListener("focus", () => {
    if (input.value.trim().length >= 2) open();
    checkAsk().then(() => { if (askOn && document.activeElement === input) open(); });   // a question typed before /ask answered
  });
  input.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== input) close(); }, 120));
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (box.hidden) open();
      if (!items.length) return;
      e.preventDefault();
      const n = items.length;
      mark(e.key === "ArrowDown" ? (at + 1) % n : (at <= 0 ? n - 1 : at - 1));
    } else if (e.key === "Enter") {
      if (at >= 0 && items[at]) { e.preventDefault(); pick(items[at]); }
      else {
        close();
        const q = input.value.trim();
        if (looksLikeQuestion(q) && !visible().length) checkAsk().then(() => { if (askOn && input.value.trim() === q) askMap(q); });
      }
    } else if (e.key === "Escape" && !box.hidden) {
      e.preventDefault(); e.stopPropagation(); close();
    }
  });
  // mousedown, not click: picking mustn't blur the box first.
  box.addEventListener("mousedown", (e) => {
    const o = e.target.closest("[data-i]");
    e.preventDefault();
    if (o) pick(items[+o.dataset.i]);
  });

  // "/" jumps to the search box, as on most sites with search (#52).
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.target.closest("input, textarea, select, [contenteditable]") || document.querySelector("dialog[open]")) return;
    e.preventDefault();
    input.focus();
    input.select();
  });

  // Developer and architect links on project pages filter in place.
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[data-who]");
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    closeDetailAndReturn();
    showWho(a.dataset.who);
  });
}

async function start() {
  const copied = window.MyList && MyList.on ? MyList.takeLink() : null;   // before anything else reads the address
  Memory.restore();
  wireSuggest();
  el.search.addEventListener("input", (e) => {
    state.query = e.target.value;
    render();
  });

  document.getElementById("detail-close").addEventListener("click", () => closeDetailAndReturn());
  wireSkipLinks();
  document.getElementById("sort").addEventListener("change", (e) => {
    state.sort = e.target.value;
    render();
  });
  // Phones: the list's tools come up near the top of the sheet first, so their
  // menus open downward instead of over the Sort box (issue #45).
  const roomForMenu = (button) => {
    if (!Sheets.phone()) return;
    const top = button.getBoundingClientRect().top - el.panel.getBoundingClientRect().top;
    if (top > 120) el.panel.scrollTop += top - 90;
  };
  document.getElementById("share-view").addEventListener("click", (e) => { roomForMenu(e.currentTarget); Share.share(e.currentTarget, viewShare()); });
  document.getElementById("download-list").addEventListener("click", (e) => { roomForMenu(e.currentTarget); downloadList(e.currentTarget); });
  window.addEventListener("popstate", () => {
    // /p/<id>/ in the address (history from before the issue 164 follow-up): that project.
    const page = /^\/p\/([^/]+)\/$/.exec(location.pathname);
    if (page) {
      const pid = resolveId(decodeURIComponent(page[1]));
      if (pid && (state.selected !== pid || el.detail.hidden)) select(pid, true, true);
      return;
    }
    const id = resolveId(readUrl());
    if (id) select(id, true, true);
    else if (!el.detail.hidden) closeDetail(true);
    render();
  });

  wirePickers();
  wireNear();
  wirePills();
  wireChips();
  wireMine();
  wireSaveMap();
  wireLayers();
  loadLayerMeta();
  document.getElementById("inview-only").addEventListener("change", (e) => {
    setInViewOnly(e.target.checked);
    render();
  });
  document.getElementById("clear-filters").addEventListener("click", clearFilters);
  wirePanelToggle();
  document.getElementById("more-filters").addEventListener("click", () => {
    const open = document.body.dataset.filters !== "open";
    if (Sheets.phone()) return setFiltersOpen(open);
    document.body.dataset.filters = open ? "open" : "closed";
    try { localStorage.setItem("morefilters", open ? "open" : "closed"); } catch (e) { /* private mode */ }
    drawMoreFilters();
  });
  document.getElementById("more-filters-done").addEventListener("click", () => setFiltersOpen(false));
  // The count beside Done follows the list's.
  new MutationObserver(() => {
    const count = document.getElementById("filters-count");
    if (count && document.body.dataset.filters === "open") count.innerHTML = el.tally.innerHTML;
  }).observe(el.tally, { childList: true, characterData: true, subtree: true });
  // Phones: Escape inside the open "More filters" closes it and returns to the
  // button. (An open checklist inside takes the first Escape itself.)
  document.addEventListener("keydown", (e) => {
    const toggle = document.getElementById("more-filters");
    const panel = document.getElementById("more-filters-panel");
    if (e.key !== "Escape" || document.body.dataset.filters !== "open" || !toggle.offsetParent) return;
    if (!panel.contains(document.activeElement) && document.activeElement !== toggle) return;
    if (Sheets.phone()) return setFiltersOpen(false);
    document.body.dataset.filters = "closed";
    drawMoreFilters();
    toggle.focus();
  });

  document.querySelectorAll("#measure button").forEach((button) => {
    button.addEventListener("click", () => {
      state.measure = button.dataset.measure;
      drawSpine();
    });
  });
  document.addEventListener("keydown", (e) => {
    // An open form (the editor) takes its own Escape; the project stays open.
    if (e.key === "Escape" && !el.detail.hidden && !document.querySelector(".menu, dialog[open]")) {
      closeDetailAndReturn();
    }
  });

  document.body.dataset.view = "map";
  document.body.dataset.detail = "closed";
  Sheets.start();
  wireKeyCard();

  // MapLibre measures its container once, when the map is constructed, and does
  // not follow it afterwards. Every later change to the map box has to say so:
  // the cards rendering below, the detail column opening on wide screens, the
  // view switch on narrow ones, window resizes and rotation. One observer on the
  // box covers all of them.
  const mapBox = document.querySelector(".mapwrap");
  if (mapBox && window.ResizeObserver) {
    let pending;
    new ResizeObserver(() => {
      cancelAnimationFrame(pending);
      pending = requestAnimationFrame(() => {
        if (!map) return;
        map.resize();
        if (!Sheets.phone()) map.setPadding(keyCardPadding());
      });
    }).observe(mapBox);
  } else {
    let resizeTimer;
    window.addEventListener("resize", () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(() => map && map.resize(), 120);
    });
  }

  // Data and map are loaded separately, so a failure in one does not look like
  // a failure in the other.
  let payload = null;
  try {
    payload = await loadData();
    if (Array.isArray(payload.stages) && payload.stages.length) STAGES = withStageColors(payload.stages);
    state.projects = payload.projects || [];
    state.totals = payload.totals || null;
    showLayersButton();
  } catch (error) {
    showProblem(`Could not load the project data. ${error.message}`);
  }

  setUpFilters();
  wireHowTo();
  loadEditor();
  drawChips();
  drawPickers();
  if (!FILTERS.density.opts.length) document.querySelector('#sort option[value="density"]')?.remove();

  try {
    if (typeof maplibregl === "undefined") {
      throw new Error("The map library did not load. Check your connection or an ad blocker.");
    }
    startMap();
    Sheets.refresh();   // the map now exists, so it can be told about the sheet
  } catch (error) {
    document.getElementById("map").innerHTML =
      `<p class="maperror">${escapeHtml(error.message)}</p>`;
    console.error(error);
    // Phones open on the map; with no map, open on the list instead.
    if (Sheets.phone()) setView("list");
  }

  if (payload) {
    state.builtAt = payload.builtAt ? new Date(payload.builtAt) : null;
    state.streetViewKey = typeof payload.streetViewKey === "string" ? payload.streetViewKey : "";
    drawLede();
    drawNote();
    drawMapKey();
    startMine();
    const askedFor = readUrl();
    addCopied(copied);
    const openId = resolveId(askedFor);
    const known = !!openId;
    // Set before the first render, whose address-bar update would otherwise
    // drop ?p= (and any #section) from a shared link.
    if (known) state.selected = openId;
    urlReady = true;
    render();
    if (known) select(openId, false, true);
    if (askedFor && askedFor !== openId) writeUrl(); // the project's current id, or none if it's gone
  }
}

start();
