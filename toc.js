// The contents (Stats and Glossary, Dec 2026). Wide screens (1180px+): a
// sidebar that follows the reader, opens the section they're in and marks the
// item they're on. Narrower: a slim bar names the section ("3/6 Location");
// its Contents button opens the same list as a sheet under the bar.
//
// The page holds the list, <aside class="toc" id="toc"> (each section an
// li[data-sec] with a link and a list of item links), and the bar's button,
// .toc__where.
//
//   Toc.init({ under, carry, home, slot, beforeCarry, shown, reveal })
//     under         what the sheet opens beneath on narrow screens
//     carry         moves into the sidebar's `slot` on wide screens and back
//                   after `home` when narrower (Stats' key, Glossary's search);
//                   beforeCarry() runs first
//     shown(el)     whether an item's target is on the page (default: not hidden)
//     reveal        narrow screens: the bar (`under`) shows once this reaches the top
//   Toc.update()    re-mark after the page changes (a filter, a late chart)
(function () {
  "use strict";
  let update = () => {};
  const gone = (el) => !el || !!el.closest("[hidden]");

  function init(o) {
    const toc = document.getElementById("toc"), where = document.querySelector(".toc__where");
    if (!toc || !where) return;
    const wide = matchMedia("(min-width: 1180px)");
    const shown = o.shown || ((el) => !gone(el));
    const secs = [...toc.querySelectorAll(":scope > ol > li")].map((li, i) => {
      const el = document.getElementById(li.dataset.sec);
      return { li, n: i + 1, el: el && (el.closest("section") || el), name: li.firstElementChild.lastChild.textContent };
    });
    const links = [...toc.querySelectorAll("ol ol a")].map((a) => ({ a, el: document.getElementById(decodeURIComponent(a.hash.slice(1))) }));
    const open = (on) => { toc.classList.toggle("is-open", on); where.setAttribute("aria-expanded", on); };
    const place = () => {
      if (o.carry && wide.matches && !o.slot.contains(o.carry)) { if (o.beforeCarry) o.beforeCarry(); o.slot.append(o.carry); }
      if (o.carry && !wide.matches && o.slot.contains(o.carry)) o.home.after(o.carry);
      open(false);
    };
    let busy = false;
    update = () => {
      busy = false;
      // Items whose target isn't drawn or is filtered out leave the list.
      for (const { a, el } of links) a.parentElement.hidden = !shown(el);
      for (const s of secs) s.li.hidden = gone(s.el);
      if (o.reveal) o.under.classList.toggle("is-on", !wide.matches && o.reveal.getBoundingClientRect().top < o.under.offsetHeight + 8);
      const masthead = document.querySelector(".masthead");
      const top = wide.matches ? Math.max(0, masthead.getBoundingClientRect().bottom) : o.under.getBoundingClientRect().bottom;
      document.documentElement.style.setProperty("--toc-top", `${Math.round(top)}px`);
      const line = innerHeight * 0.35;
      const live = secs.filter((s) => !s.li.hidden);
      let cur = live[0] || secs[0], item = null;
      for (const s of live) if (s.el.getBoundingClientRect().top < line) cur = s;
      for (const l of links) if (!l.a.parentElement.hidden && cur.el && cur.el.contains(l.el) && l.el.getBoundingClientRect().top < line) item = l;
      for (const s of secs) s.li.classList.toggle("is-open", s === cur);
      for (const l of links) l === item ? l.a.setAttribute("aria-current", "true") : l.a.removeAttribute("aria-current");
      // Keep the marked item in view in a long sidebar.
      if (item && wide.matches) {
        const r = item.a.getBoundingClientRect(), t = toc.getBoundingClientRect();
        if (r.top < t.top || r.bottom > t.bottom) toc.scrollTop += r.top - t.top - t.height / 3;
      }
      where.querySelector("b").textContent = `${cur.n}/${secs.length}`;
      where.querySelector("span").textContent = cur.name;
    };
    const soon = () => { if (!busy) { busy = true; requestAnimationFrame(update); } };
    where.addEventListener("click", () => { update(); open(!toc.classList.contains("is-open")); });
    toc.addEventListener("click", (e) => { if (e.target.closest("a") && !wide.matches) open(false); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && toc.classList.contains("is-open")) { open(false); where.focus(); } });
    wide.addEventListener("change", () => { place(); update(); });
    addEventListener("scroll", soon, { passive: true });
    addEventListener("resize", soon);
    place(); update();
  }

  window.Toc = { init, update: () => update() };
})();
