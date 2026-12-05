// Data freshness (issue #38). The daily build reads the city's permit map
// every morning; projects.json says when that last worked
// (sourceDates.cityRecords). If it's 3+ days old, either the city's map is
// down or the build is, and readers get a quiet note saying so, rather than
// a silent failure that looks like "nothing happened."
//
// Used by the map (in the offline note's spot), Stats and About (after the
// date line). Also gives the latest weekly permit report's end date.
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

  window.Freshness = { staleNote, weeklyLine, STALE_DAYS };
})();
