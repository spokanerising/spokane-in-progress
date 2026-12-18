/* Explore more designs (issue 329, step 4): the wider search (engine explore()), run off the page's main thread so
   the card stays responsive. The page posts { id, sc, snap, site, locks, quick }; the worker answers with
   { id, progress } as each building type finishes, then { id, done } (the result trimmed to what the card shows) or
   { id, error }. Session 6: done also carries the page's policy and data key, and with answer: true the same
   proforma/answer.js answer the card shows, so a result from other data or another policy is never mixed in. The page stops a run it no longer needs (another lot, lock or number) with terminate(). */
/* global importScripts */
importScripts("/proforma/engine.js", "/proforma/decision.js", "/proforma/answer.js");
self.onmessage = (e) => {
  const { id, sc, snap, site, locks, quick, policy, answer } = e.data, E = self.ProFormaEngine, A = self.ProFormaAnswer;
  try {
    const X = E.explore(sc, { snap, site }, locks, { quick, progress: (f) => self.postMessage({ id, progress: f }) });
    const done = { best: X.best, quickBest: X.quickBest, frontier: X.frontier, counts: X.counts, goal: X.goal, policy: A.policyOf(policy), snap: A.snapKey(snap) };
    if (answer) done.answer = A.run(sc, { snap, site }, locks, policy);
    self.postMessage({ id, done });
  } catch (err) {
    self.postMessage({ id, error: String((err && err.message) || err) });
  }
};
