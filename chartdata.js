// Spokane in Progress — the chart builder's counting engine (issue 217, phase 0).
//
// Pure functions, no page: give it projects.json's projects and houses.json's
// homes plus a reader's settings, and it returns the rows, cells, totals and
// notes a chart is drawn from. The builder page (phase 1) draws them; the
// tests check them against the numbers Stats and the header already show.
//
// What it counts
// - Homes, projects, or a median per project (homes, stories, homes per acre).
// - Houses and ADUs built one at a time (houses.json, issue 123) count as one
//   home each, only when counting homes and only with `houses: true`. They are
//   never projects, so projects and medians leave them out.
// - Every record lands in exactly one category of a variable, or in its "Not
//   known" row. Incentives and designated areas are the exceptions: a project
//   can hold several, so it counts in each (the result says so in notes.multi).
//
// The guardrails phase 1 shows on every chart are computed here, so they can't
// be skipped: notes.noValue (projects with no unit count), notes.housesLeftOut
// (a variable houses don't carry), coverage and blocked (a median from under
// 60% of the projects), and `thin` on any bar or cell built on fewer than 3.
(function () {
  "use strict";

  // Kept in step with stats.js (tests/test_chart_data.py compares them).
  const STAGE_ORDER = ["Pre-Application", "Applied", "Approved", "Under Construction", "Complete", "Stalled"];
  const MIDDLE_TYPES = ["Duplex", "Triplex or fourplex", "Fiveplex or sixplex", "Townhomes", "Cottage housing", "Short plat"];
  const OTHER_TYPES = ["Apartments", "House + ADU", "ADU", "Conversion or addition", "Senior & group living"];
  const UNKNOWN_TYPE = "Not yet known";
  const ZONE_GROUPS = ["Residential", "Centers & Corridors", "Commercial & mixed use", "Downtown", "Industrial", "Other"];
  const SIZES = [
    { label: "1 new home", test: (u) => u === 1 },
    { label: "2–4 homes", test: (u) => u >= 2 && u <= 4 },
    { label: "5–19 homes", test: (u) => u >= 5 && u <= 19 },
    { label: "20–99 homes", test: (u) => u >= 20 && u <= 99 },
    { label: "100 or more homes", test: (u) => u >= 100 },
  ];
  const TRANSIT = [
    { label: "Within ¼ mile", max: 0.25 },
    { label: "¼ to ½ mile", max: 0.5 },
    { label: "½ to 1 mile", max: 1 },
    { label: "More than 1 mile", max: Infinity },
  ];
  const HOUSE = "House built on its own";   // houses.json kind "house"
  const MIN_COVERAGE = 0.6;   // a median needs a value for 60% of the projects
  const SMALL_N = 3;          // fewer records than this and a bar is flagged
  const UNKNOWN = "__unknown";

  const units = (p) => (p.units > 0 ? p.units : null);
  const pos = (v) => (Number.isFinite(v) && v > 0 ? v : null);
  // On screen, Pre-Application reads "Under exploration" (issue 194); the words
  // come from brand/brand.json through stages.js, as on Stats and the map.
  // Stalled is two categories, one per color (issue 247 part B): a project
  // stalled after exploring, and one stalled after applying.
  const STALLED_KEYS = Object.fromEntries(Stages.stalled.map((k) => [k.key, k]));
  const STAGE_KEYS = [...STAGE_ORDER.filter((s) => s !== "Stalled"), ...Stages.stalled.map((k) => k.key)];
  const stageName = (s) => (STALLED_KEYS[s] ? STALLED_KEYS[s].label : Stages.label(s));
  const stageKey = (p) => (p.status === "Stalled" ? Stages.stalledOf(p).key : p.status || null);
  const firstFiled = (p) => (p.permits || []).map((x) => x.opened).filter(Boolean).sort()[0] || "";
  const quarterOf = (iso) => (iso ? `${iso.slice(0, 4)}-Q${Math.floor((+iso.slice(5, 7) - 1) / 3) + 1}` : null);
  const quarterName = (k) => `Q${k.slice(6)} ${k.slice(0, 4)}`;
  const band = (mi) => (Number.isFinite(mi) ? TRANSIT.find((b) => mi <= b.max).label : null);
  const approvals = (p) => (Array.isArray(p.incentives) ? p.incentives.filter((e) => e && e.status !== "applied") : []);
  const PROGRAMS = { mfte: "MFTE", p2p: "Parking 2 People", conversion: "Commercial Conversion" };

  // The variables a reader can break a chart down, split or filter by.
  // of(project) and house(home) return a key, a list of keys (multi), or null
  // for "Not known". A variable without house() can't place houses and ADUs.
  // order: the natural order (stages, sizes, bands); none means largest first.
  const VARIABLES = {
    stage: {
      label: "Stage", order: STAGE_KEYS, name: stageName,
      of: stageKey, house: (h) => h.stage || null,
    },
    type: {
      label: "Building type", order: [...MIDDLE_TYPES, ...OTHER_TYPES, HOUSE, UNKNOWN_TYPE],
      of: (p) => p.buildingType || UNKNOWN_TYPE, house: (h) => (h.kind === "adu" ? "ADU" : HOUSE),
    },
    hood: {
      label: "Neighborhood", unknownName: "Outside a neighborhood council",
      of: (p) => p.neighborhoodCouncil || null, house: (h) => h.hood || null,
    },
    district: {
      label: "Council district", order: ["1", "2", "3"], name: (k) => `District ${k}`,
      of: (p) => (p.councilDistrict == null ? null : String(p.councilDistrict)),
      house: (h) => (h.district == null ? null : String(h.district)),
    },
    zone: {
      label: "Zoning", order: ZONE_GROUPS,
      of: (p) => (p.zoneBase ? p.zoneGroup || "Other" : null),
      house: (h) => (h.zoneBase ? h.zoneGroup || "Other" : null),
    },
    incentive: {
      label: "Incentive", multi: true, order: ["MFTE", "Parking 2 People", "Commercial Conversion", "None"],
      of: (p) => {
        const got = [...new Set(approvals(p).map((e) => PROGRAMS[e.program]).filter(Boolean))];
        return got.length ? got : ["None"];
      },
      house: () => ["None"],
    },
    area: {
      label: "Designated area", multi: true,
      order: ["Opportunity Zone", "Qualified Census Tract", "Local historic district", "MFTE Targeted Investment Area", "MFTE Affordable Housing Emphasis Area", "None of these"],
      of: (p) => {
        const got = [];
        if (p.oz2 === true) got.push("Opportunity Zone");
        if (p.qct === true) got.push("Qualified Census Tract");
        if (p.historicDistrict) got.push("Local historic district");
        if (p.mfteArea === "STIA") got.push("MFTE Targeted Investment Area");
        if (p.mfteArea === "AHEA") got.push("MFTE Affordable Housing Emphasis Area");
        return got.length ? got : ["None of these"];
      },
    },
    reform: {
      label: "Zoning reform", order: ["Enabled by zoning reform", "Allowed under the old rules"],
      unknownName: "Not tested (filed before Aug. 2022, or no filing date)",
      of: (p) => (typeof p.reformEnabled === "boolean" ? (p.reformEnabled ? "Enabled by zoning reform" : "Allowed under the old rules") : null),
    },
    transit: {
      label: "Distance to frequent transit", order: TRANSIT.map((b) => b.label),
      of: (p) => band(p.transitMiles), house: (h) => band(h.transitMiles),
    },
    size: {
      label: "Project size", order: SIZES.map((s) => s.label), unknownName: "Size not reported",
      of: (p) => (units(p) ? SIZES.find((s) => s.test(p.units)).label : null),
    },
    quarter: {
      label: "Quarter filed", time: true, name: quarterName, unknownName: "No filing date",
      of: (p) => quarterOf(firstFiled(p)), house: (h) => quarterOf(h.filed),
    },
  };

  const MEASURES = {
    homes: { label: "Homes", kind: "sum", value: units },
    projects: { label: "Projects", kind: "count" },
    medianHomes: { label: "Median homes per project", kind: "median", value: units },
    medianStories: { label: "Median stories", kind: "median", value: (p) => pos(p.stories) },
    medianDensity: { label: "Median homes per acre", kind: "median", value: (p) => pos(p.homesPerAcre) },
  };

  // Each record, once: a project, or a house/ADU when counting homes.
  // keysOf(variable, record) → the list of keys it counts under.
  function keysOf(v, r) {
    const fn = r.isHouse ? v.house : v.of;
    if (!fn) return null;   // the variable can't place this record
    const k = fn(r.data);
    if (Array.isArray(k)) return k.length ? k : [UNKNOWN];
    return [k == null || k === "" ? UNKNOWN : k];
  }

  function median(list) {
    if (!list.length) return null;
    const s = [...list].sort((a, b) => a - b), m = s.length >> 1;
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  }

  // The measure over a list of records: { value, n }. n is how many records
  // the value rests on (for a median, those with a value).
  function measureOf(m, recs) {
    if (m.kind === "count") return { value: recs.length, n: recs.length };
    if (m.kind === "sum") {
      let value = 0;
      for (const r of recs) value += r.isHouse ? 1 : m.value(r.data) || 0;
      return { value, n: recs.length };
    }
    const vals = recs.map((r) => m.value(r.data)).filter((v) => v != null);
    return { value: median(vals), n: vals.length };
  }

  function labelOf(v, key) {
    if (key === UNKNOWN) return v.unknownName || "Not known";
    return v.name ? v.name(key) : key;
  }

  // Natural order for a variable, given the keys present.
  function ordered(v, keys) {
    if (v.time) {
      // Every quarter from the first to the last, empty ones too, so a gap shows.
      const qs = keys.filter((k) => k !== UNKNOWN).sort();
      if (!qs.length) return keys;
      const out = [];
      let [y, q] = [+qs[0].slice(0, 4), +qs[0].slice(6)];
      const last = qs[qs.length - 1];
      for (;;) {
        const k = `${y}-Q${q}`;
        out.push(k);
        if (k === last) break;
        if (++q > 4) { q = 1; y++; }
      }
      return out;
    }
    if (!v.order) return keys.filter((k) => k !== UNKNOWN).sort();
    const rank = (k) => (v.order.includes(k) ? v.order.indexOf(k) : v.order.length);
    return keys.filter((k) => k !== UNKNOWN).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
  }

  // The main call. opts:
  //   by       variable key (required)
  //   split    variable key, or null
  //   measure  measure key (default "homes")
  //   filters  { variableKey: [keys] }, each a list of keys to keep ("__unknown" for Not known)
  //   from, to ISO dates; keep records first filed in that range (inclusive)
  //   houses   count houses and ADUs built one at a time (homes only; default true)
  //   sort     "natural" | "value" | "label" (default: natural if the variable has an order, else value)
  //   limit    keep only the first N rows (the "Not known" row is never cut)
  function crosstab(projects, homes, opts) {
    const by = VARIABLES[opts.by];
    if (!by) throw new Error(`Unknown variable: ${opts.by}`);
    const split = opts.split ? VARIABLES[opts.split] : null;
    if (opts.split && !split) throw new Error(`Unknown variable: ${opts.split}`);
    if (split && opts.split === opts.by) throw new Error("Split by a different variable");
    const mKey = opts.measure || "homes";
    const m = MEASURES[mKey];
    if (!m) throw new Error(`Unknown measure: ${mKey}`);
    const filters = opts.filters || {};
    const useHouses = m.kind === "sum" && opts.houses !== false;

    let recs = (projects || []).map((p) => ({ data: p, isHouse: false }));
    let houseRecs = useHouses ? (homes || []).map((h) => ({ data: h, isHouse: true })) : [];

    // Houses drop out of a chart whose variables or filters can't place them.
    const needs = [opts.by, opts.split, ...Object.keys(filters)].filter(Boolean);
    let housesLeftOut = 0;
    if (houseRecs.length && needs.some((k) => !VARIABLES[k] || !VARIABLES[k].house)) {
      housesLeftOut = houseRecs.length;
      houseRecs = [];
    }
    recs = recs.concat(houseRecs);

    // Filters and the date range.
    const filed = (r) => (r.isHouse ? r.data.filed || "" : firstFiled(r.data));
    recs = recs.filter((r) => {
      for (const [k, keep] of Object.entries(filters)) {
        const v = VARIABLES[k];
        if (!v) throw new Error(`Unknown filter: ${k}`);
        const ks = keysOf(v, r);
        if (!ks || !ks.some((x) => keep.includes(x))) return false;
      }
      if (opts.from || opts.to) {
        const d = filed(r);
        if (!d || (opts.from && d < opts.from) || (opts.to && d > opts.to)) return false;
      }
      return true;
    });

    // Group: row key → records; row key → split key → records.
    const rowsMap = new Map(), cellsMap = new Map(), colKeys = new Set();
    for (const r of recs) {
      for (const rk of keysOf(by, r)) {
        if (!rowsMap.has(rk)) { rowsMap.set(rk, []); cellsMap.set(rk, new Map()); }
        rowsMap.get(rk).push(r);
        if (split) {
          for (const ck of keysOf(split, r)) {
            colKeys.add(ck);
            const cells = cellsMap.get(rk);
            if (!cells.has(ck)) cells.set(ck, []);
            cells.get(ck).push(r);
          }
        }
      }
    }

    const thin = (n) => n > 0 && n < SMALL_N;
    const cols = split ? [...ordered(split, [...colKeys]), ...(colKeys.has(UNKNOWN) ? [UNKNOWN] : [])]
      .map((k) => ({ key: k, label: labelOf(split, k), unknown: k === UNKNOWN })) : [];

    let rowKeys = [...rowsMap.keys()];
    const sort = opts.sort || (by.order || by.time ? "natural" : "value");
    if (sort === "natural") rowKeys = ordered(by, rowKeys);
    let rows = rowKeys.filter((k) => k !== UNKNOWN).map((k) => {
      const items = rowsMap.get(k) || [];
      const { value, n } = measureOf(m, items);
      const cells = cols.map((c) => {
        const cr = (cellsMap.get(k) && cellsMap.get(k).get(c.key)) || [];
        const got = measureOf(m, cr);
        return { key: c.key, label: c.label, value: cr.length ? got.value : (m.kind === "median" ? null : 0), n: got.n, thin: thin(got.n) };
      });
      return { key: k, label: labelOf(by, k), value: items.length ? value : (m.kind === "median" ? null : 0), n, thin: thin(n), unknown: false, cells };
    });
    if (sort === "value") rows.sort((a, b) => (b.value ?? -1) - (a.value ?? -1) || b.n - a.n || a.label.localeCompare(b.label));
    if (sort === "label") rows.sort((a, b) => a.label.localeCompare(b.label));
    if (opts.limit > 0) rows = rows.slice(0, opts.limit);
    if (rowsMap.has(UNKNOWN)) {
      const items = rowsMap.get(UNKNOWN), got = measureOf(m, items);
      rows.push({ key: UNKNOWN, label: labelOf(by, UNKNOWN), value: got.value, n: got.n, thin: thin(got.n), unknown: true,
        cells: cols.map((c) => {
          const cr = cellsMap.get(UNKNOWN).get(c.key) || [], g = measureOf(m, cr);
          return { key: c.key, label: c.label, value: cr.length ? g.value : (m.kind === "median" ? null : 0), n: g.n, thin: thin(g.n) };
        }) });
    }

    // Totals and guardrails, over every record kept (not just the rows shown).
    const projectRecs = recs.filter((r) => !r.isHouse);
    const total = measureOf(m, recs);
    const withValue = m.value ? projectRecs.filter((r) => m.value(r.data) != null).length : projectRecs.length;
    const coverage = projectRecs.length ? withValue / projectRecs.length : 1;
    return {
      by: opts.by, split: opts.split || null, measure: mKey, sort,
      rows, cols, total,
      coverage,
      blocked: m.kind === "median" && coverage < MIN_COVERAGE,
      notes: {
        projects: projectRecs.length,
        houses: recs.length - projectRecs.length,
        noValue: m.value ? projectRecs.length - withValue : 0,   // e.g. projects with no unit count
        housesLeftOut,
        multi: !!(by.multi || (split && split.multi)),
        thin: rows.some((r) => r.thin || r.cells.some((c) => c.thin)),
      },
    };
  }

  // Which chart types suit these settings: { ok, why }. `why` is the one line
  // the builder shows beside a greyed-out type.
  const TYPES = ["bars", "stacked", "stacked100", "multiples", "waffle", "time", "table", "heatmap", "map"];
  function fits(type, res) {
    const m = MEASURES[res.measure], by = VARIABLES[res.by], split = res.split ? VARIABLES[res.split] : null;
    const additive = m.kind !== "median";
    const no = (why) => ({ ok: false, why });
    switch (type) {
      case "bars": return split ? no("Shows one breakdown. Remove the split, or pick stacked bars.") : { ok: true };
      case "stacked":
      case "stacked100":
        if (!split) return no("Needs a split.");
        if (!additive) return no("Medians don’t add up. Try small multiples or a heatmap.");
        if (split.multi) return no(`A project can count in more than one ${split.label.toLowerCase()}, so the pieces would double-count. Try small multiples.`);
        return { ok: true };
      case "multiples":
        if (!split) return no("Needs a split.");
        return res.cols.length > 8 ? no("Too many panels. Try a heatmap.") : { ok: true };
      case "waffle":
        if (split) return no("Shows one breakdown, with no split.");
        if (!additive || by.multi) return no("Shows shares of a whole.");
        return res.rows.length > 6 ? no("Works with six categories or fewer.") : { ok: true };
      case "time": return by.time ? { ok: true } : no("Needs quarter filed as the breakdown.");
      case "table": return { ok: true };
      case "heatmap": return split ? { ok: true } : no("Needs a split.");
      case "map":
        if (res.by !== "hood" && res.by !== "district") return no("Needs neighborhood or council district as the breakdown.");
        return split ? no("Shows one breakdown, with no split.") : { ok: true };
      default: return no("Unknown chart type.");
    }
  }

  // The type the builder picks first for these settings.
  function suggest(res) {
    if (fits("time", res).ok) return "time";
    if (!res.split) return "bars";
    if (res.cols.length > 8) return "heatmap";   // too many series to tell apart by color
    if (fits("stacked", res).ok) return "stacked";
    return fits("multiples", res).ok ? "multiples" : "heatmap";
  }

  const api = { VARIABLES, MEASURES, TYPES, STAGE_ORDER, STAGE_KEYS, MIDDLE_TYPES, OTHER_TYPES, UNKNOWN_TYPE, ZONE_GROUPS,
    SIZES, MIN_COVERAGE, SMALL_N, UNKNOWN, crosstab, fits, suggest, firstFiled };
  window.ChartData = api;
})();
