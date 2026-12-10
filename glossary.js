// Glossary: dotted-underlined terms that open a short definition, and the
// full list on the Glossary page (/glossary, glossary.html). Definitions live in glossary.json.
//
// Each term has a `definition` (the lede). Optional, Glossary page only:
// `points` (bullets), `table` ({head, rows}), `see` (related term ids) and
// `sources` ([{label, url}], "Read more") and `map` ({label, href}, a link
// to the site's own map with a layer on, such as /?lines=mfte). The popover shows `short`, a teaser;
// a definition longer than LONG characters with no `short` shows its first
// sentence instead (issue 160).
//
//   Gloss.term(id, html)   wrap already-escaped html in a term button
//   Gloss.stage(status) / Gloss.type(buildingType) / Gloss.permitKind(type) /
//   Gloss.permitStatus(status)   the glossary id for a value, or ""
//   Gloss.list(box)        draw every term into box (Glossary page)
//   Gloss.load()           the glossary data, once loaded (About's stage list)
(function () {
  "use strict";

  const LONG = 280;
  let data = null, loading = null;
  const byId = {};
  function load() {
    if (data) return Promise.resolve(data);
    return (loading ||= fetch("glossary.json")
      .then((r) => { if (!r.ok) throw new Error(`glossary.json: ${r.status}`); return r.json(); })
      .then((json) => {
        data = json;
        json.groups.forEach((g) => g.terms.forEach((t) => { byId[t.id] = t; }));
        return data;
      })
      .catch((err) => { loading = null; throw err; }));
  }

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const term = (id, html) =>
    id ? `<button type="button" class="gloss" data-gloss="${esc(id)}" aria-expanded="false">${html}</button>` : html;

  // Values in the data mapped to glossary ids.
  const STAGE = Object.fromEntries(Stages.list.map((s) => [s.name, s.glossary]));   // brand/brand.json
  const TYPE = {
    Townhomes: "townhomes", "Cottage housing": "cottage-housing", "House + ADU": "house-adu", ADU: "adu",
    "Conversion or addition": "conversion", "Senior & group living": "senior-group", "Middle housing": "middle-housing",
  };
  const KIND = {
    "Pre-Development Conference": "pre-development-conference", "SEPA Review": "sepa",
    "Design Review Board": "design-review", "Commercial Change of Use": "change-of-use",
    "Private Development": "private-development", "Final Short Plat": "short-plat",
    "Boundary Line Adjustment": "lot-line-adjustment", "Grading Permit": "grading",
  };
  function permitStatus(s) {
    const v = String(s || "").toLowerCase();
    if (!v) return "";
    if (v.startsWith("co final")) return "co-final";
    if (v.startsWith("final") || v === "completed") return "finaled";
    if (v.startsWith("issued")) return "issued";
    if (v.startsWith("plan review approved")) return "plan-review-approved";
    if (v.startsWith("plan review")) return "plan-review";
    if (v.startsWith("revisions")) return "revisions-required";
    if (v.startsWith("recording")) return "recording";
    if (v === "pending") return "pending";
    if (v === "closed") return "closed";
    return "";
  }

  // The popover's text: the teaser, or the first sentence of a long definition.
  // Abbreviations (U.S., Jan.) don't end a sentence.
  function firstSentence(text) {
    const re = /[.!?](?=\s+[A-Z“"(])/g;
    let m;
    while ((m = re.exec(text))) {
      const before = text.slice(0, m.index + 1);
      if (/(?:\b[A-Z]\.|\b(?:Jan|Feb|Mar|Apr|Aug|Sept|Oct|Nov|Dec|St|No|Mr|Ms|Dr)\.)$/.test(before)) continue;
      return before;
    }
    return text;
  }
  const teaser = (t) => t.short || (t.definition.length > LONG ? firstSentence(t.definition) : t.definition);
  const hasMore = (t) => teaser(t) !== t.definition || !!(t.points || t.table || t.see || t.sources || t.map);

  // ---- the popover ---------------------------------------------------------
  let pop = null, openFor = null, pinned = false, hoverTimer = 0, leaveTimer = 0, openAt = null;
  const canHover = () => window.matchMedia("(hover: hover)").matches;
  const onGlossaryPage = () => !!document.getElementById("glossary");

  function ensurePop() {
    if (pop) return pop;
    pop = document.createElement("div");
    pop.className = "glosspop";
    pop.id = "glosspop";
    pop.setAttribute("role", "dialog");
    pop.hidden = true;
    pop.addEventListener("mouseenter", () => clearTimeout(leaveTimer));
    pop.addEventListener("mouseleave", () => { if (!pinned) leaveTimer = setTimeout(close, 200); });
    document.body.appendChild(pop);
    return pop;
  }

  function place(button) {
    const r = button.getBoundingClientRect(), gap = 6, edge = 8;
    pop.style.left = "0px"; pop.style.top = "0px";
    const w = pop.offsetWidth, h = pop.offsetHeight;
    let left = Math.min(Math.max(edge, r.left), window.innerWidth - w - edge);
    let top = r.bottom + gap;
    if (top + h > window.innerHeight - edge && r.top - gap - h > edge) top = r.top - gap - h;
    pop.style.left = `${Math.round(left + window.scrollX)}px`;
    pop.style.top = `${Math.round(top + window.scrollY)}px`;
  }

  async function open(button, pin) {
    clearTimeout(leaveTimer);
    if (openFor === button) { if (pin) pinned = true; return; }
    try { await load(); } catch (e) { return; }
    const t = byId[button.dataset.gloss];
    if (!t) return;
    close();
    ensurePop();
    const more = onGlossaryPage() ? `#g-${t.id}` : `/glossary#g-${t.id}`;
    pop.setAttribute("aria-label", t.term);
    const label = hasMore(t) ? "Read more" : "All terms";
    pop.innerHTML = `<p class="glosspop__term">${esc(t.term)}</p>
      <p class="glosspop__def">${esc(teaser(t))}</p>
      <a class="glosspop__more" href="${more}">${label} <span aria-hidden="true">→</span></a>`;
    pop.hidden = false;
    place(button);
    openFor = button;
    openAt = button.getBoundingClientRect();
    pinned = !!pin;
    button.setAttribute("aria-expanded", "true");
    button.setAttribute("aria-controls", "glosspop");
  }

  function close(returnFocus) {
    clearTimeout(hoverTimer); clearTimeout(leaveTimer);
    if (!openFor) return;
    const b = openFor;
    openFor = null; pinned = false;
    if (pop) pop.hidden = true;
    b.setAttribute("aria-expanded", "false");
    b.removeAttribute("aria-controls");
    if (returnFocus && document.contains(b)) b.focus();
  }

  function wire() {
    document.addEventListener("click", (e) => {
      const b = e.target.closest(".gloss");
      if (b) {
        e.preventDefault();
        e.stopPropagation();
        if (openFor === b && pinned) close();
        else open(b, true);
        return;
      }
      if (openFor && pop && !pop.contains(e.target)) close();
    }, true);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && openFor) {
        const focusInside = pop.contains(document.activeElement) || document.activeElement === openFor;
        e.stopPropagation();
        close(focusInside);
      }
    }, true);
    document.addEventListener("mouseover", (e) => {
      if (!canHover()) return;
      const b = e.target.closest && e.target.closest(".gloss");
      if (!b) return;
      clearTimeout(hoverTimer); clearTimeout(leaveTimer);
      if (openFor !== b) hoverTimer = setTimeout(() => open(b, false), 350);
    });
    document.addEventListener("mouseout", (e) => {
      const b = e.target.closest && e.target.closest(".gloss");
      if (!b || b.contains(e.relatedTarget)) return;
      clearTimeout(hoverTimer);
      if (openFor === b && !pinned) leaveTimer = setTimeout(close, 200);
    });
    // Scrolling the page or a panel moves the term away from its popover. A
    // scroll that leaves the term where it was (the browser keeping it in place
    // while a picture above it loads) changes nothing.
    document.addEventListener("scroll", (e) => {
      if (!openFor || (pop && pop.contains(e.target))) return;
      const r = openFor.getBoundingClientRect();
      if (openAt && Math.abs(r.top - openAt.top) < 2 && Math.abs(r.left - openAt.left) < 2) return;
      close();
    }, true);
    window.addEventListener("resize", () => close());
  }

  // ---- the Glossary page list ----------------------------------------------
  // Jump links to each group, then each group as a section with its own
  // heading. Every term has an anchor (#g-finaled) so popovers, project pages
  // and readers can link straight to it.
  async function list(box) {
    if (!box) return;
    try { await load(); } catch (e) {
      box.innerHTML = `<p>The glossary didn’t load. Please refresh the page.</p>`;
      return;
    }
    const jumps = document.getElementById("glossary-jumps");
    if (jumps) {
      jumps.innerHTML = data.groups.map((g) =>
        `<li><a href="#${esc(g.id)}">${esc(g.title)}</a> <span>${g.terms.length}</span></li>`).join("");
    }
    // The contents (toc.js): each group, numbered, with its terms.
    const toc = document.getElementById("toc-list");
    if (toc) {
      toc.innerHTML = data.groups.map((g, i) =>
        `<li data-sec="${esc(g.id)}"><a href="#${esc(g.id)}"><b>${i + 1}</b>${esc(g.title)}</a><ol>${
          g.terms.map((t) => `<li><a href="#g-${esc(t.id)}">${esc(t.term)}</a></li>`).join("")}</ol></li>`).join("");
    }
    box.innerHTML = data.groups.map((g, i) => `
      <section class="section" aria-labelledby="${esc(g.id)}">
        <h2 class="section__hed" id="${esc(g.id)}"><span class="section__num" aria-hidden="true">${i + 1}</span>${esc(g.title)}</h2>
        <dl class="deflist deflist--gloss">${g.terms.map((t) =>
          `<dt id="g-${esc(t.id)}">${esc(t.term)}</dt><dd>${entry(t)}</dd>`).join("")}</dl>
      </section>`).join("");
    filter(box);
    if (toc && window.Toc) {
      Toc.init({ under: document.querySelector(".tocbar"), reveal: box, carry: document.querySelector(".glossfind"),
        home: document.querySelector(".jumps"), slot: document.querySelector(".toc__find") });
    }
    // Arriving from a link to a term or group: the target exists only now.
    // Later jumps within the page highlight the term they land on.
    const mark = (scroll) => {
      const el = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
      if (!el || !box.contains(el)) return;
      if (scroll) el.scrollIntoView();
      box.querySelectorAll("dt.is-target").forEach((d) => d.classList.remove("is-target"));
      if (el.tagName === "DT") el.classList.add("is-target");
    };
    mark(true);
    window.addEventListener("hashchange", () => mark(false));
  }

  // One term's full entry (issue 160): lede, then any table, bullets, related
  // terms, and a "Learn more" list (the map link, then sources). Sources and
  // related terms are also linked where the text first mentions them: a
  // source's `cite` (or its label), the map link's `cite`, a related term's name.
  const NEW_TAB = `<span class="visually-hidden"> (opens in a new tab)</span>`;
  const extLink = (url, html) => `<a class="no-num" href="${esc(url)}" rel="noopener" target="_blank">${html}${NEW_TAB}</a>`;
  function entry(t) {
    const see = (t.see || []).filter((id) => byId[id]);
    const src = (t.sources || []).filter((x) => x && x.label && /^https:\/\//.test(x.url || ""));
    const map = t.map && t.map.label && /^\/\?[\w=&,.-]+$/.test(t.map.href || "") ? t.map : null;
    // Inline links: each phrase linked once, at its first mention in the entry.
    const todo = [
      ...(map && map.cite ? [{ text: map.cite, wrap: (h) => `<a href="${esc(map.href)}">${h}</a>` }] : []),
      ...src.map((x) => ({ text: x.cite || x.label, wrap: (h) => extLink(x.url, h) })),
      ...see.map((id) => ({ text: byId[id].term, wrap: (h) => `<a href="#g-${esc(id)}">${h}</a>` })),
    ].filter((x) => x.text && x.text.length > 2);
    const linked = (text) => {
      let html = esc(text);
      for (const x of todo) {
        if (x.done) continue;
        const re = new RegExp(`(^|[^\\w-])(${esc(x.text).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})(?![\\w-])`, "i");
        // Only in text that isn't already a link.
        const parts = html.split(/(<a\b[^>]*>[\s\S]*?<\/a>)/);
        for (let i = 0; i < parts.length && !x.done; i += 2) {
          if (re.test(parts[i])) { parts[i] = parts[i].replace(re, (m, pre, hit) => pre + x.wrap(hit)); x.done = true; }
        }
        html = parts.join("");
      }
      return html;
    };
    let html = `<p class="gentry__lede">${linked(t.definition)}</p>`;
    if (t.table && t.table.head && t.table.rows) {
      const head = t.table.head;
      html += `<table class="gentry__table"><thead><tr>${head.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>
        <tbody>${t.table.rows.map((r) => `<tr>${r.map((c, i) => i
          ? `<td data-label="${esc(head[i] || "")}">${linked(c)}</td>`
          : `<th scope="row">${esc(c)}</th>`).join("")}</tr>`).join("")}</tbody></table>`;
    }
    if (t.points && t.points.length) html += `<ul class="gentry__points">${t.points.map((x) => `<li>${linked(x)}</li>`).join("")}</ul>`;
    if (see.length) {
      html += `<p class="gentry__see"><span class="gentry__label">Related</span> ${see.map((id) => `<a href="#g-${esc(id)}">${esc(byId[id].term)}</a>`).join(", ")}</p>`;
    }
    if (map || src.length) {
      html += `<div class="gentry__more"><p class="gentry__label">Learn more</p><ul>${
        map ? `<li><a href="${esc(map.href)}">${esc(map.label)} <span aria-hidden="true">→</span></a></li>` : ""}${
        src.map((x) => `<li>${extLink(x.url, `${esc(x.label)} <span aria-hidden="true">↗</span>`)}</li>`).join("")}</ul></div>`;
    }
    return html;
  }

  // The Glossary page's filter box: hides terms (and whole groups) that don't
  // match. Matches the term and every word of its entry.
  function filter(box) {
    const input = document.getElementById("glossary-filter");
    const note = document.getElementById("glossary-count");
    if (!input) return;
    const total = box.querySelectorAll("dt").length;
    const run = () => {
      const words = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      let shown = 0;
      box.querySelectorAll("section").forEach((sec) => {
        let any = false;
        sec.querySelectorAll("dt").forEach((dt) => {
          const dd = dt.nextElementSibling;
          const text = `${dt.textContent} ${dd.textContent}`.toLowerCase();
          const hit = words.every((w) => text.includes(w));
          dt.hidden = dd.hidden = !hit;
          if (hit) { any = true; shown++; }
        });
        sec.hidden = !any;
      });
      if (window.Toc) Toc.update();
      if (note) note.textContent = words.length ? (shown ? `${shown} of ${total} terms` : "No terms match.") : "";
    };
    input.addEventListener("input", run);
    if (input.value) run();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();

  window.Gloss = {
    load, term, list, teaser, LONG,
    stage: (s) => STAGE[s] || "",
    type: (t) => TYPE[t] || "",
    permitKind: (t) => KIND[t] || "",
    permitStatus,
  };
})();
