/* Explore more designs (issue 329, step 4): the wider search (engine explore()), run off the page's main thread so
   the card stays responsive. The page posts { id, sc, snap, site, locks, quick }; the worker answers with
   { id, progress } as each building type finishes, then { id, done } (the result trimmed to what the card shows) or
   { id, error }. The page stops a run it no longer needs (another lot, lock or number) with terminate(). */
/* global importScripts */
importScripts("/proforma/engine.js");
self.onmessage = (e) => {
  const { id, sc, snap, site, locks, quick } = e.data, E = self.ProFormaEngine;
  try {
    const X = E.explore(sc, { snap, site }, locks, { quick, progress: (f) => self.postMessage({ id, progress: f }) });
    self.postMessage({ id, done: { best: X.best, quickBest: X.quickBest, frontier: X.frontier, counts: X.counts, goal: X.goal } });
  } catch (err) {
    self.postMessage({ id, error: String((err && err.message) || err) });
  }
};
