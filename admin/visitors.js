// /admin/visitors/: who reads the site, from /api/visitors (Cloudflare Web Analytics, real readers only).
(function () {
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const fmt = (n) => Math.round(n).toLocaleString("en-US");
  const pct = (x) => (x > 0 && x < 0.005 ? "<1%" : `${Math.round(x * 100)}%`);
  const AP = ["Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."];
  const nice = (iso) => { const [, m, d] = iso.split("-").map(Number); return `${AP[m - 1]} ${d}`; };
  const country = (() => { try { const dn = new Intl.DisplayNames(["en"], { type: "region" }); return (c) => (c ? dn.of(c) || c : "Unknown"); } catch { return (c) => c || "Unknown"; } })();

  // Page addresses as names: the map, Stats, or a project's own name.
  const PAGES = { "/": "Map", "/stats": "Stats", "/latest": "Latest", "/atlas": "Development Atlas", "/about": "About", "/glossary": "Glossary",
    "/privacy": "Privacy", "/wrapped": "Housing Wrapped", "/charts": "Chart builder", "/projects": "Every project" };
  let names = null;
  const projectNames = () => names || (names = fetch("/projects.json").then((r) => r.json())
    .then((d) => Object.fromEntries((d.projects || []).map((p) => [p.id, p.name]))).catch(() => ({})));
  const pageName = (path, known) => {
    if (PAGES[path]) return PAGES[path];
    const m = path.match(/^\/p\/([^/]+)\//);
    if (m && known[m[1]]) return known[m[1]];
    return path;
  };
  const source = (host) => {
    if (!host) return "Direct, or the site that sent them is hidden";
    const h = host.replace(/^(www|m|l|lm|go|out)\./, "");
    return { "bing.com": "Bing", "google.com": "Google", "duckduckgo.com": "DuckDuckGo", "facebook.com": "Facebook", "bsky.app": "Bluesky",
      "reddit.com": "Reddit", "substack.com": "Substack", "spokanerising.com": "Spokane Rising", "t.co": "X (Twitter)", "linkedin.com": "LinkedIn",
      "instagram.com": "Instagram", "threads.net": "Threads" }[h] || h;
  };
  const DEVICES = { mobile: "Phone", desktop: "Computer", tablet: "Tablet" };

  function table(rows, label, total) {
    if (!rows.length) return "";
    return `<table class="admin__table vz__table"><thead><tr><th scope="col"><span class="visually-hidden">Name</span></th>
      <th scope="col" class="num">${label}</th><th scope="col" class="num">Share</th></tr></thead><tbody>${rows.map(([name, n, href]) =>
      `<tr><th scope="row">${href ? `<a href="${esc(href)}">${esc(name)}</a>` : esc(name)}</th><td class="num">${fmt(n)}</td><td class="num">${total ? pct(n / total) : ""}</td></tr>`).join("")}</tbody></table>`;
  }

  function chart(daily) {
    const W = 1000, H = 180, gap = daily.length > 40 ? 1 : 3, bw = W / daily.length;
    const max = Math.max(1, ...daily.map((d) => d.visits));
    const peak = daily.reduce((a, d) => (d.visits > a.visits ? d : a), daily[0]);
    const bars = daily.map((d, i) => {
      const h = Math.max(d.visits ? 1 : 0, (d.visits / max) * (H - 24));
      return `<rect x="${(i * bw).toFixed(1)}" y="${(H - h).toFixed(1)}" width="${Math.max(1, bw - gap).toFixed(1)}" height="${h.toFixed(1)}"><title>${nice(d.date)}: ${fmt(d.visits)} visits, ${fmt(d.views)} page views</title></rect>`;
    }).join("");
    const pi = daily.indexOf(peak);
    const px = Math.min(W - 4, Math.max(4, pi * bw + bw / 2));
    const anchor = px > W * 0.85 ? "end" : px < W * 0.15 ? "start" : "middle";
    const label = peak.visits ? `<text x="${px.toFixed(1)}" y="${(H - (peak.visits / max) * (H - 24) - 6).toFixed(1)}" text-anchor="${anchor}">${nice(peak.date)}: ${fmt(peak.visits)}</text>` : "";
    const ticks = [daily[0], daily[Math.floor(daily.length / 2)], daily[daily.length - 1]];
    return `<svg class="vz__chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Visits a day, ${nice(daily[0].date)} to ${nice(daily[daily.length - 1].date)}. Busiest: ${nice(peak.date)}, ${fmt(peak.visits)} visits.">${bars}${label}</svg>
      <div class="vz__axis" aria-hidden="true">${ticks.map((d) => `<span>${nice(d.date)}</span>`).join("")}</div>`;
  }

  function change(now, before, days) {
    if (!before) return `in the last ${days} days`;
    const c = (now - before) / before;
    if (Math.abs(c) < 0.005) return `the same as the ${days} days before`;
    if (c > 2) return `up from ${fmt(before)} in the ${days} days before`;
    return `${c > 0 ? "up" : "down"} ${pct(Math.abs(c))} on the ${days} days before`;
  }

  async function load(days) {
    document.querySelectorAll(".vz__btn").forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.days) === days)));
    const msg = $("vz-msg");
    msg.hidden = false; msg.textContent = "Loading…";
    let r, d;
    try { r = await fetch(`/api/visitors?days=${days}`, { credentials: "same-origin" }); d = await r.json(); }
    catch { msg.textContent = "Couldn't reach the visitor numbers. Reload to try again."; return; }
    if (d.error === "setup") {
      msg.innerHTML = "The Visitors page isn't switched on yet: it needs a read-only Cloudflare key, saved in Cloudflare Pages as <b>CF_ANALYTICS_TOKEN</b>. The steps are in the pull request that added this page.";
      $("vz-body").hidden = true; return;
    }
    if (!r.ok) { msg.textContent = d.error || `Something went wrong (HTTP ${r.status}).`; $("vz-body").hidden = true; return; }
    const known = await projectNames();
    msg.hidden = true;
    $("vz-body").hidden = false;
    const k = [
      ["Visits", d.visits, change(d.visits, d.prevVisits, days)],
      ["Page views", d.views, d.visits ? `${(d.views / d.visits).toFixed(1)} pages a visit` : ""],
    ];
    let html = k.map(([t, n, s]) => `<p>${t}<b class="num">${fmt(n)}</b><small>${esc(s)}</small></p>`).join("");
    if (d.phoneShare != null) html += `<p>On phones<b class="num">${pct(d.phoneShare)}</b><small>of page views</small></p>`;
    if (d.loadMs != null) html += `<p>Typical load time<b class="num">${(d.loadMs / 1000).toFixed(1)} s</b><small>half of pages load faster</small></p>`;
    $("vz-kpis").innerHTML = html;
    $("vz-daily").innerHTML = d.daily.length ? chart(d.daily) : "";
    $("vz-pages").innerHTML = table(d.pages.map((p) => [pageName(p.path, known), p.views, p.path]), "Views", d.views);
    $("vz-sources").innerHTML = table(d.sources.map((s) => [source(s.host), s.visits]), "Visits", d.visits);
    $("vz-countries").innerHTML = table(d.countries.map((c) => [country(c.code), c.visits]), "Visits", d.visits);
    $("vz-devices").innerHTML = table(d.devices.map((v) => [DEVICES[v.type] || "Other", v.views]), "Views", d.views);
  }

  document.querySelector(".vz__range").addEventListener("click", (e) => {
    const b = e.target.closest(".vz__btn");
    if (!b) return;
    const days = Number(b.dataset.days);
    history.replaceState(null, "", days === 30 ? location.pathname : `?days=${days}`);
    load(days);
  });
  const start = Number(new URLSearchParams(location.search).get("days"));
  load([7, 30, 90].includes(start) ? start : 30);
})();
