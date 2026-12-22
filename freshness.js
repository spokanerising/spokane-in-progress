// Data freshness (issue #38). The daily build reads the city's permit map
// every morning; projects.json says when that last worked
// (sourceDates.cityRecords). If it's 3+ days old, either the city's map is
// down or the build is, and readers get a quiet note saying so, rather than
// a silent failure that looks like "nothing happened."
//
// Used by the map (in the offline note's spot), Stats and About (after the
// date line). Also gives the latest weekly permit report's end date, and About's
// table of how current each source is (issue 444).
(function () {
  "use strict";

  const STALE_DAYS = 3;
  const AP_MONTHS = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  // A bare date ("2026-11-22") is read as noon Pacific-ish, so it never slips a day.
  const parse = (v) => new Date(/^\d{4}-\d{2}-\d{2}$/.test(v || "") ? `${v}T12:00:00` : v || "");
  const ap = (d) => `${AP_MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;

  // The note, or "" when the city records are fresh (or the date is unknown).
  function staleNote(payload, now = Date.now()) {
    const read = parse((payload && payload.sourceDates || {}).cityRecords);
    if (isNaN(read) || now - read < STALE_DAYS * 864e5) return "";
    return `City records last read ${ap(read)}; the city’s permit map may be down.`;
  }

  // "the latest weekly permit report runs through Nov. 22, 2026", or "".
  function weeklyLine(payload) {
    const to = parse((payload && payload.sourceDates || {}).weeklyReport);
    return isNaN(to) ? "" : `the latest weekly permit report runs through ${ap(to)}`;
  }

  // "How current each source is" on About (issue 444): one row per source we
  // have a date for. every: how many days old it can be before it's behind
  // (weekly reports count whole weeks instead); note: what to say when
  // there's no schedule to be behind.
  const SOURCES = [
    { key: "cityRecords", name: "City permit map", what: "Every permit on a project’s site; read every morning", every: STALE_DAYS },
    { key: "plats", name: "City plat map", what: "Townhome and duplex subdivisions; read every morning", every: STALE_DAYS },
    { key: "weeklyReport", name: "Weekly permit reports", what: "Exact home counts; added by hand", weekly: true },
    { key: "monthlyTables", name: "Monthly report to the City Council", what: "Home counts for large projects; added by hand", note: "Updated irregularly" },
    { key: "portal", name: "Permit portal exports", what: "Fuller descriptions and older records; added by hand", note: "Added as needed" },
    { key: "finishDates", name: "Regional finish dates (SRTC)", what: "The day a finished building was signed off", note: "Updated yearly" },
    { key: "county", name: "County Assessor", what: "Land value, site use, and sales; read monthly", every: 45 },
    { key: "zoning", name: "City zoning map", what: "Each project’s zone", note: "Read when it changes" },
    { key: "transit", name: "Spokane Transit schedules", what: "Distance to frequent transit", every: 45 },
    { key: "news", name: "Local news", what: "Nine outlets; read every morning", every: 7 },
  ];
  const behind = (n, unit) => `${n} ${unit}${n === 1 ? "" : "s"} behind`;

  function sourceRows(payload, now = Date.now()) {
    const dates = payload && payload.sourceDates || {};
    return SOURCES.map((s) => {
      const at = parse(dates[s.key]);
      if (isNaN(at)) return null;
      const days = Math.floor((now - at) / 864e5);
      let status = s.note || "Up to date", late = false;
      if (s.weekly) {
        // A week's report comes out the Monday after it ends, on a Sunday.
        const weeks = Math.floor((days - 1) / 7);
        if (weeks >= 1) { status = behind(weeks, "week"); late = true; }
      } else if (s.every && days >= s.every) { status = behind(days, "day"); late = true; }
      return { name: s.name, what: s.what, through: ap(at), status, late };
    }).filter(Boolean);
  }

  window.Freshness = { staleNote, weeklyLine, sourceRows, STALE_DAYS };
})();
