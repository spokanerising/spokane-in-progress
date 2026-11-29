// Reader error reports (issue #79, Anthony's decision 2). An uncaught script
// error or failed promise on the site is sent to /oops (functions/oops.js),
// at most 3 per page view, never the same message twice, and only for the
// site's own scripts (not browser extensions). What's sent: the message,
// where in the code, the page's path (no query, so no search terms), the
// browser and the time. Nothing personal. They're listed on /admin/.
// Loaded first on each page, so it hears errors from the scripts after it.
(function () {
  if (window.__SIP_NO_OOPS || !/^https:$/.test(location.protocol)) return;
  let sent = 0;
  const seen = new Set();
  function send(message, source, line, col, stack) {
    message = String(message || "").slice(0, 300);
    if (!message || sent >= 3 || seen.has(message)) return;
    seen.add(message);
    sent += 1;
    const body = JSON.stringify({
      message,
      source: String(source || "").replace(location.origin, "").slice(0, 200),
      line: line | 0,
      col: col | 0,
      stack: String(stack || "").split(location.origin).join("").slice(0, 1200),
      page: location.pathname.slice(0, 200),
      ua: navigator.userAgent.slice(0, 200),
      at: new Date().toISOString(),
    });
    try {
      const blob = new Blob([body], { type: "application/json" });
      if (!(navigator.sendBeacon && navigator.sendBeacon("/oops", blob))) {
        fetch("/oops", { method: "POST", body, headers: { "content-type": "application/json" }, keepalive: true }).catch(() => {});
      }
    } catch (error) {
      /* never let the reporter itself cause trouble */
    }
  }
  window.addEventListener("error", (e) => {
    // Only the site's own scripts; a failed image or an extension's error isn't ours.
    if (e.target && e.target !== window) return;
    if (!e.filename || !e.filename.startsWith(location.origin)) return;
    send(e.message, e.filename, e.lineno, e.colno, e.error && e.error.stack);
  });
  window.addEventListener("unhandledrejection", (e) => {
    const r = e.reason;
    const stack = (r && r.stack) || "";
    if (stack && !stack.includes(location.origin)) return;
    send((r && r.message) || String(r), "", 0, 0, stack);
  });
})();
