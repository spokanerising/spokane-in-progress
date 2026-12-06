// The merge panel's logic (issue 201), shared by /admin/ and the map's pencil editor (editor.js).
// Two records are one project; for each field that differs you choose which side shows.
(() => {
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  // How far along a side's permits are: a building permit beats a pre-dev meeting; no permit, nothing.
  const rank = (permits) => Math.max(0, ...(permits || []).map((n) => (/BLD[CR]$/i.test(n) ? 3 : /PDEV$/i.test(n) ? 1 : 2)));
  const alike = (a, b) => String(a ?? "").trim().toLowerCase() === String(b ?? "").trim().toLowerCase();
  const short = (t, n = 180) => (String(t || "").length > n ? `${String(t).slice(0, n - 1)}…` : String(t || ""));
  const permitsOf = (x) => x.permits && typeof x.permits[0] === "string" ? x.permits : x.permitNumbers || [];

  // The fields that differ, each with its default: your own edit, else the side with the more trusted permit.
  function choices(other, keep) {
    const edited = (x, f) => (x.edited || []).some((e) => (f === "address" ? ["address", "lat", "lng"].includes(e) : e === f));
    const pick = (f) => (edited(keep, f) ? "keep" : edited(other, f) ? "other" : rank(permitsOf(other)) > rank(permitsOf(keep)) ? "other" : "keep");
    const usable = (f, v) => v && !(f === "address" && /unassigned/i.test(v));   // "0 Unassigned Address" is no address
    return [["name", "Name"], ["description", "Description"], ["address", "Address and pin"]]
      .filter(([f]) => usable(f, other[f]) && !alike(other[f], keep[f]))
      .map(([f, label]) => ({ field: f, label, other: other[f], keep: keep[f] || "", pick: pick(f) }));
  }

  function fieldsHtml(key, rows, otherLabel, keepLabel) {
    if (!rows.length) return `<p class="mergepick__none">They agree on the name, description and address: nothing to choose.</p>`;
    return rows.map((r) => `<fieldset class="mergepick"><legend>${r.label}</legend>
      ${[["other", r.other, otherLabel], ["keep", r.keep, keepLabel]].map(([v, text, who]) => `<label>
        <input type="radio" name="m-${esc(key)}-${r.field}" value="${v}"${r.pick === v ? " checked" : ""}>
        <span>${esc(short(text)) || "None"}</span> <small>${esc(who)}</small></label>`).join("")}</fieldset>`).join("");
  }

  // What to save on the project that stays. A name is always saved when the two differ: the build
  // would otherwise name a project after a permit's record. A description or address only when it
  // comes from the other side, so issue 204's rewrites keep running on a description you didn't change.
  function chosenSet(root, key, rows, keep, other) {
    const set = {};
    for (const r of rows) {
      const side = root.querySelector(`input[name="m-${CSS.escape(key)}-${r.field}"]:checked`)?.value || r.pick;
      if (r.field === "name") set.name = side === "other" ? other.name : keep.name;
      else if (side === "other" && r.field === "description") set.description = other.description;
      else if (side === "other" && r.field === "address") {
        set.address = other.address;
        if (Number.isFinite(other.lat) && Number.isFinite(other.lng)) Object.assign(set, { lat: other.lat, lng: other.lng });
      }
    }
    return set;
  }

  // Two projects on the map: which keeps its page. One with no permits (from a contract or an
  // award) attaches by Same as…; a project not built from city records (a plat, a contract with
  // permits) takes the other's permits; of two city projects, the older keeps its page, as the
  // build does (the one whose earliest permit came first).
  function arrange(a, b) {
    const none = (p) => !(p.permitNumbers || []).length;
    if (none(a) !== none(b)) {
      const [contract, keep] = none(a) ? [a, b] : [b, a];
      return { keep, other: contract, mode: "contract" };
    }
    const city = (p) => p.id.startsWith("city-");
    if (city(a) !== city(b)) return city(a) ? { keep: b, other: a, mode: "project" } : { keep: a, other: b, mode: "project" };
    const first = (p) => (p.permits || []).map((x) => x.opened || "").filter(Boolean).sort()[0] || "9999";
    return first(b) < first(a) ? { keep: b, other: a, mode: "project" } : { keep: a, other: b, mode: "project" };
  }

  function body(set, keep, other, mode) {
    const out = { into: keep.id, intoName: keep.name, intoPermits: keep.permitNumbers || [], fromName: other.name,
                  permits: permitsOf(other), set };
    if (mode === "contract") Object.assign(out, { from: other.id, contract: other.id, permits: [] });
    else if (mode === "project") out.from = other.id;
    return out;
  }

  window.MergePanel = { rank, choices, fieldsHtml, chosenSet, arrange, body };
})();
