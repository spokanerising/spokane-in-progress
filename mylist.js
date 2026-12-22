// My list (issue 445): the projects and places a reader saves, and what each
// project looked like the last time they looked. All of it stays in this
// browser (localStorage "sip-list"): no account, no cookie, nothing sent.
// The map draws it (app.js, "My list"); project pages use it for Save (page.js).
//
// Two "last looked" records are kept, because they're different questions:
//   all   the whole map, looked at whenever the map opens
//   list  the reader's own list, looked at only when My list opens
// Each holds `last` (the latest look) and `base` (the look before today's), so
// changes stay on screen all day and through reloads, not just once.
(function () {
  "use strict";
  const KEY = "sip-list";
  const MILES = 0.5;         // how far a saved place reaches
  const MAX_PLACES = 10;

  const day = (t) => { const d = new Date(t); return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`; };
  const obj = (x) => (x && typeof x === "object" && !Array.isArray(x) ? x : {});
  const cleanPlace = (x) => {
    const lat = Number(x && x.lat), lng = Number(x && x.lng);
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) return null;
    return { name: String(x.name || "Saved place").trim().slice(0, 40), lat: +lat.toFixed(5), lng: +lng.toFixed(5) };
  };

  // Read fresh every time, so two open tabs don't undo each other's changes.
  function read() {
    let raw = {};
    try { raw = obj(JSON.parse(localStorage.getItem(KEY) || "{}")); } catch { /* blocked, or not ours */ }
    const look = (x) => (x && x.at && x.p && typeof x.p === "object" ? x : null);
    const pair = (x) => ({ base: look(obj(x).base), last: look(obj(x).last) });
    return {
      stars: Array.isArray(raw.stars) ? raw.stars.filter((s) => typeof s === "string") : [],
      places: (Array.isArray(raw.places) ? raw.places : []).map(cleanPlace).filter(Boolean),
      all: pair(raw.all),
      list: pair(raw.list),
    };
  }
  function write(data) {
    try { localStorage.setItem(KEY, JSON.stringify(data)); return true; } catch { return false; }
  }
  const works = (() => {
    try {
      localStorage.setItem("sip-list-test", "1");
      localStorage.removeItem("sip-list-test");
      return true;
    } catch { return false; }
  })();

  // What's compared: stage, how far a stalled project got, homes, homes finished.
  const sig = (p) => [p.status || "", p.status === "Stalled" ? p.stalledFrom || "" : "", p.units > 0 ? p.units : 0, p.homesDone > 0 ? p.homesDone : 0];

  // A project joining the list starts from how it looks now, so an older
  // change doesn't show as news.
  function startFrom(data, projects) {
    if (!data.list.last) data.list.last = { at: Date.now(), p: {} };
    for (const look of [data.list.last, data.list.base]) {
      if (look) projects.forEach((p) => { if (!look.p[p.id]) look.p[p.id] = sig(p); });
    }
  }

  function toggle(p) {
    const data = read();
    const on = !data.stars.includes(p.id);
    if (on) {
      data.stars.push(p.id);
      startFrom(data, [p]);
    } else {
      data.stars = data.stars.filter((id) => id !== p.id);
      // With places saved, it may still be on the list as a neighbor.
      if (!data.places.length) for (const look of [data.list.last, data.list.base]) if (look) delete look.p[p.id];
    }
    return write(data) ? on : null;
  }

  // Several at once: a saved place with its projects, or a copied list.
  function add({ ids = [], places = [] }, projects) {
    const data = read();
    const before = JSON.stringify(data);
    const newIds = ids.filter((id) => !data.stars.includes(id));
    const newPlaces = places.map(cleanPlace).filter((x) => x && !data.places.some((y) => y.lat === x.lat && y.lng === x.lng))
      .slice(0, Math.max(0, MAX_PLACES - data.places.length));
    data.stars.push(...newIds);
    data.places.push(...newPlaces);
    startFrom(data, projects);
    if (!write(data)) return null;
    return { ids: newIds.length, places: newPlaces.length, undo: () => write(JSON.parse(before)) };
  }

  function removePlace(i) {
    const data = read();
    data.places.splice(i, 1);
    write(data);
  }
  function dropStars(ids) {
    const data = read();
    data.stars = data.stars.filter((id) => !ids.includes(id));
    write(data);
  }

  // Project ids can change when permits join up. resolve(id) gives the
  // current id, or null when the project is gone (its star is kept, in case
  // it comes back).
  function follow(known, resolve) {
    const data = read();
    let moved = false;
    const to = (id) => (known.has(id) ? id : resolve(id) || id);
    const stars = [...new Set(data.stars.map(to))];
    if (stars.join() !== data.stars.join()) { data.stars = stars; moved = true; }
    for (const look of [data.all.base, data.all.last, data.list.base, data.list.last]) {
      if (!look) continue;
      for (const id of Object.keys(look.p)) {
        const now = to(id);
        if (now === id) continue;
        if (!look.p[now]) look.p[now] = look.p[id];
        delete look.p[id];
        moved = true;
      }
    }
    if (moved) write(data);
  }

  // The look to compare with: the latest one before today, or null.
  function since(kind, data = read()) {
    const { base, last } = data[kind];
    return last && day(last.at) !== day(Date.now()) ? last : base;
  }
  const seenToday = (kind) => { const { last } = read()[kind]; return !!last && day(last.at) === day(Date.now()); };

  // Record a look. built: when the data was built; an older copy (offline)
  // never overwrites a newer look.
  function look(kind, projects, built) {
    const data = read();
    const { last } = data[kind];
    if (last && last.built && built && built < last.built) return;
    const base = since(kind, data);
    // Projects missing today are kept, so one that drops out for a day and
    // comes back isn't called new.
    const p = { ...(last ? last.p : {}) };
    projects.forEach((x) => { p[x.id] = sig(x); });
    data[kind] = { base, last: { at: Date.now(), built: built || "", p } };
    write(data);
  }

  // ---- what changed, in words ---------------------------------------------
  const WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
  const num = (n) => WORDS[n] || n.toLocaleString("en-US");

  // [bold part, the rest] for each change from `was` (a sig) to the project now.
  function changes(was, p) {
    const now = sig(p), out = [];
    if (was[0] !== now[0] || was[1] !== now[1]) {
      const before = Stages.phrase(was[0]);
      if (now[0] === "Stalled" && was[0] === "Stalled") out.push([`Now ${Stages.of(p).toLowerCase()}.`, ""]);
      else out.push([`Now ${Stages.phrase(now[0])}.`, `It was ${before}${now[0] === "Stalled" ? `; ${Stages.stalledOf(p).why}` : ""}.`]);
    }
    if (now[2] && was[2] !== now[2]) {
      const homes = `Now ${num(now[2])} ${now[2] === 1 ? "home" : "homes"}`;
      out.push(was[2] ? [`${homes},`, `${now[2] > was[2] ? "up" : "down"} from ${num(was[2])}.`] : [`${homes}.`, "The number wasn’t reported before."]);
    }
    if (p.status === "Under Construction" && now[3] > was[3] && now[2] > now[3]) {
      const done = `${now[3].toLocaleString("en-US")} of ${now[2].toLocaleString("en-US")} homes finished`;
      out.push(was[3] ? [`${done},`, `up from ${num(was[3])}.`] : [`${done}.`, ""]);
    }
    return out;
  }

  // ---- "Copy my list": everything rides after the #, which browsers never
  // send to a server, so the list isn't in anyone's logs.
  function link(withPlaces) {
    const { stars, places } = read();
    const q = new URLSearchParams();
    q.set("mylist", stars.join(","));
    if (withPlaces) places.forEach((x) => q.append("place", `${x.lat},${x.lng},${x.name}`));
    return `${location.origin}/#${q.toString().replace(/%2C/g, ",")}`;
  }
  // A copied list in this page's address, taken out of it at once; or null.
  function takeLink() {
    if (!/^#mylist=/.test(location.hash)) return null;
    const q = new URLSearchParams(location.hash.slice(1));
    history.replaceState(history.state, "", location.pathname + location.search);
    return {
      ids: [...new Set(q.get("mylist").split(",").filter((id) => /^[\w.-]{1,80}$/.test(id)))].slice(0, 500),
      places: q.getAll("place").slice(0, MAX_PLACES).map((t) => {
        const [lat, lng, ...name] = t.split(",");
        return cleanPlace({ lat, lng, name: name.join(",") });
      }).filter(Boolean),
    };
  }

  window.MyList = {
    on: works, KEY, MILES, MAX_PLACES,
    read, toggle, add, removePlace, dropStars, follow, since, seenToday, look, changes, link, takeLink,
    has: (id) => read().stars.includes(id),
  };
})();
