/* global module */
/* Joining neighboring lots into one hypothetical site on the Development Atlas (issue 331, step 2).
   The most building zoning allows on a lot is worked out each month by capacity.py; a set of lots
   the reader picks can't be known in advance, so this file carries the same math to the page:
   capacity.py's envelope() and its geometry, line for line, and zoning_rules.resolve().
   tests/test_atlas_combine.py runs both on the same lots and checks they agree.

     AtlasCombine.combine(lots, near, rules)  lots: the picked parcels as the page holds them
       (ringLL, label, skip, bonus, overlays, center, id); near: every loaded parcel around them;
       rules: data/zoning-rules.json. Returns { ok: true, site } with a record shaped like a tile
       parcel (lotSqFt, footprintSqFt, floors, heightFt, floorAreaSqFt, homes, setbacksFt, blocks
       in lng/lat, flags, ringLL), or { ok: false, why, ringLL? } with the reason in plain words.
     AtlasCombine.envelope(lot, near, rules, data, bonus)  one lot, in metres, as capacity.py.

   No page, no network, no globals beyond AtlasCombine. Never adds envelopes together: the joined
   lot is traced as one outline and every setback, step-down and limit is measured from it. */
(function (root) {
  "use strict";

  const FT = 0.3048, SQFT = 1 / (FT * FT), LAT0 = 47.66, M_LAT = 111194.9;
  const M_LNG = M_LAT * Math.cos(LAT0 * Math.PI / 180);
  const SKIP_LARGE_R_SQM = 8094;        // capacity.py: R lots over 2 acres are left out
  const MOST = 6;                       // lots joined at once (the page's limit, for speed)
  const SNAP = 0.3;                     // metres: lot corners this close are one point
  const SHARE_M = 1;                    // metres of shared lot line that make two lots neighbors

  const toM = ([lng, lat]) => [lng * M_LNG, lat * M_LAT];
  const toDeg = ([x, y]) => [Math.round(x / M_LNG * 1e7) / 1e7, Math.round(y / M_LAT * 1e7) / 1e7];
  const dist = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]);
  const same = (p, q) => p[0] === q[0] && p[1] === q[1];

  // ---- plane geometry (metres), as capacity.py -------------------------------------------

  function area(ring) {
    if (!ring.length) return 0;
    const [ox, oy] = ring[0];
    let s = 0;
    for (let i = 0; i < ring.length; i++) {
      const p = ring[i], q = ring[(i + 1) % ring.length];
      s += (p[0] - ox) * (q[1] - oy) - (q[0] - ox) * (p[1] - oy);
    }
    return s / 2;
  }
  function ccw(ring) {
    let r = ring.map((p) => [p[0], p[1]]);
    if (r.length > 1 && same(r[0], r[r.length - 1])) r = r.slice(0, -1);
    return area(r) >= 0 ? r : r.reverse();
  }
  function centroid(ring) {
    const a = area(ring);
    if (Math.abs(a) < 1e-9) return [ring.reduce((s, p) => s + p[0], 0) / ring.length, ring.reduce((s, p) => s + p[1], 0) / ring.length];
    const [ox, oy] = ring[0];
    let cx = 0, cy = 0;
    for (let i = 0; i < ring.length; i++) {
      const x1 = ring[i][0] - ox, y1 = ring[i][1] - oy, q = ring[(i + 1) % ring.length], x2 = q[0] - ox, y2 = q[1] - oy;
      const f = x1 * y2 - x2 * y1;
      cx += (x1 + x2) * f; cy += (y1 + y2) * f;
    }
    return [ox + cx / (6 * a), oy + cy / (6 * a)];
  }
  function inside([x, y], ring) {
    let c = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i], [xj, yj] = ring[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c;
    }
    return c;
  }
  function clip(ring, a, n, d) {
    const out = [], f = ring.map((q) => (q[0] - a[0]) * n[0] + (q[1] - a[1]) * n[1] - d);
    for (let i = 0; i < ring.length; i++) {
      const j = (i + 1) % ring.length, p = ring[i], q = ring[j], fp = f[i], fq = f[j];
      if (fp >= 0) out.push(p);
      if ((fp >= 0) !== (fq >= 0)) { const t = fp / (fp - fq); out.push([p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])]); }
    }
    return out.length >= 3 && area(out) > 0.01 ? out : [];
  }
  function bbox(ring) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const [x, y] of ring) { if (x < x0) x0 = x; if (y < y0) y0 = y; if (x > x1) x1 = x; if (y > y1) y1 = y; }
    return [x0, y0, x1, y1];
  }
  const turn = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const at = (arr, i) => arr[((i % arr.length) + arr.length) % arr.length];   // Python's arr[i], negative i included

  function tidy(ring, tol = 0.005) {
    const pts = ring.filter((p, i) => dist(p, at(ring, i - 1)) > 1e-6);
    let changed = true;
    while (changed && pts.length > 3) {
      changed = false;
      for (let i = 0; i < pts.length; i++) {
        const a = at(pts, i - 1), p = pts[i], b = at(pts, i + 1), L = dist(a, b);
        if (L < 1e-9 || Math.abs(turn(a, p, b)) / L < tol) { pts.splice(i, 1); changed = true; break; }
      }
    }
    return pts;
  }
  const convex = (ring) => ring.every((p, i) => turn(at(ring, i - 1), p, at(ring, i + 1)) >= -1e-9);

  function convexParts(ring0) {
    const ring = tidy(ring0);
    if (ring.length < 3 || convex(ring)) return ring.length >= 3 ? [ring] : [];
    const idx = ring.map((_, i) => i), tris = [];
    while (idx.length > 3) {
      const n = idx.length;
      let cut = false;
      for (let k = 0; k < n; k++) {
        const i = at(idx, k - 1), j = idx[k], m = at(idx, k + 1), a = ring[i], b = ring[j], c = ring[m];
        if (turn(a, b, c) <= 1e-12) continue;
        if (idx.some((q) => q !== i && q !== j && q !== m && !same(ring[q], a) && !same(ring[q], b) && !same(ring[q], c)
            && turn(a, b, ring[q]) >= 0 && turn(b, c, ring[q]) >= 0 && turn(c, a, ring[q]) >= 0)) continue;
        tris.push([i, j, m]);
        idx.splice(k, 1);
        cut = true;
        break;
      }
      if (!cut) {                      // no ear (a self-touching ring): cut the flattest corner
        let best = 0;
        for (let k = 1; k < n; k++) {
          const f = (kk) => Math.abs(turn(ring[at(idx, kk - 1)], ring[idx[kk]], ring[at(idx, kk + 1)]));
          if (f(k) < f(best)) best = k;
        }
        idx.splice(best, 1);
      }
    }
    tris.push(idx.slice());
    const parts = tris.filter((t) => area(t.map((q) => ring[q])) > 1e-9);
    let joined = true;
    while (joined) {                   // Hertel-Mehlhorn: drop a shared diagonal when the join is convex
      joined = false;
      outer: for (let x = 0; x < parts.length; x++) {
        for (let y = x + 1; y < parts.length; y++) {
          const P = parts[x], Q = parts[y];
          for (let i = 0; i < P.length; i++) {
            const u = P[i], v = P[(i + 1) % P.length], qv = Q.indexOf(v);
            if (qv >= 0 && Q[(qv + 1) % Q.length] === u) {
              const j = Q.indexOf(u), mid = [];
              for (let k = 1; k < Q.length - 1; k++) mid.push(Q[(j + k) % Q.length]);
              const merged = P.slice(0, i + 1).concat(mid, P.slice(i + 1));
              if (convex(merged.map((q) => ring[q]))) { parts[x] = merged; parts.splice(y, 1); joined = true; break outer; }
            }
          }
        }
      }
    }
    return parts.map((p) => p.map((q) => ring[q]));
  }

  function strip(a, b, nin, d, arc = 3) {
    const L = dist(a, b), u = [(b[0] - a[0]) / L, (b[1] - a[1]) / L], pts = [];
    for (let k = 0; k <= arc; k++) {
      const t = Math.PI / 2 * k / arc, c = Math.cos(t), s = Math.sin(t);
      pts.push([a[0] + d * (-u[0] * c + nin[0] * s), a[1] + d * (-u[1] * c + nin[1] * s)]);
    }
    for (let k = 0; k <= arc; k++) {
      const t = Math.PI / 2 * k / arc, c = Math.cos(t), s = Math.sin(t);
      pts.push([b[0] + d * (nin[0] * c + u[0] * s), b[1] + d * (nin[1] * c + u[1] * s)]);
    }
    return ccw(pts);
  }

  function minus(parts, cut) {
    const cb = bbox(cut), out = [];
    for (const P of parts) {
      const pb = bbox(P);
      if (pb[0] >= cb[2] || pb[2] <= cb[0] || pb[1] >= cb[3] || pb[3] <= cb[1]) { out.push(P); continue; }
      let rest = P;
      for (let i = 0; i < cut.length; i++) {
        if (!rest.length) break;
        const a = cut[i], b = cut[(i + 1) % cut.length], L = dist(a, b);
        if (L < 1e-9) continue;
        const nin = [-(b[1] - a[1]) / L, (b[0] - a[0]) / L];
        const outside = clip(rest, a, [-nin[0], -nin[1]], 0);
        if (outside.length) out.push(outside);
        rest = clip(rest, a, nin, 0);
      }
    }
    return out;
  }

  // Pieces that touch along edges -> the outer rings of their union (capacity.outline).
  function outline(parts) {
    const key = (p) => `${Math.round(p[0] * 1000) / 1000},${Math.round(p[1] * 1000) / 1000}`;
    const pts = new Map();
    parts.forEach((P) => P.forEach((p) => pts.set(key(p), p)));
    const tally = (segs) => {
      const count = new Map();
      for (const [s, e] of segs) if (s !== e) { const k = `${s}|${e}`; count.set(k, (count.get(k) || 0) + 1); }
      for (const k of [...count.keys()]) {
        const [s, e] = k.split("|"), r = `${e}|${s}`;
        if (count.has(k) && count.has(r)) {
          const n = Math.min(count.get(k), count.get(r));
          for (const kk of [k, r]) { count.set(kk, count.get(kk) - n); if (!count.get(kk)) count.delete(kk); }
        }
      }
      const out = [];
      count.forEach((n, k) => { for (let i = 0; i < n; i++) out.push(k.split("|")); });
      return out;
    };
    const segs = [];
    parts.forEach((P) => P.forEach((p, i) => segs.push([key(p), key(P[(i + 1) % P.length])])));
    const left = tally(segs);
    const ends = [...new Set(left.flat())];
    const split = [];
    for (const [ka, kb] of left) {
      const a = pts.get(ka), b = pts.get(kb), L = dist(a, b);
      const x0 = Math.min(a[0], b[0]) - 0.01, x1 = Math.max(a[0], b[0]) + 0.01, y0 = Math.min(a[1], b[1]) - 0.01, y1 = Math.max(a[1], b[1]) + 0.01;
      const on = [];
      for (const k of ends) {
        if (k === ka || k === kb) continue;
        const q = pts.get(k);
        if (q[0] >= x0 && q[0] <= x1 && q[1] >= y0 && q[1] <= y1 && Math.abs(turn(a, b, q)) / L < 0.005) {
          const t = ((q[0] - a[0]) * (b[0] - a[0]) + (q[1] - a[1]) * (b[1] - a[1])) / L / L;
          if (t > 1e-6 && t < 1 - 1e-6) on.push([t, k]);
        }
      }
      on.sort((p, q) => p[0] - q[0] || (p[1] < q[1] ? -1 : 1));
      const chain = [ka, ...on.map((o) => o[1]), kb];
      for (let i = 0; i + 1 < chain.length; i++) split.push([chain[i], chain[i + 1]]);
    }
    const edges = new Map();
    for (const [s, e] of tally(split)) { if (!edges.has(s)) edges.set(s, []); edges.get(s).push(e); }
    const rings = [];
    while (edges.size) {
      const s = edges.keys().next().value, ring = [];
      let cur = s;
      while (edges.has(cur)) {
        ring.push(pts.get(cur));
        const list = edges.get(cur), nxt = list.pop();
        if (!list.length) edges.delete(cur);
        cur = nxt;
        if (cur === s) break;
      }
      const t = tidy(ring);
      if (t.length >= 3 && area(t) > 0.01) rings.push(t);
    }
    return rings;
  }

  // ---- joining lots (capacity.merge_lots) --------------------------------------------------

  function mergeLots(rings, tol = SNAP) {
    const reps = [];
    const rep = (p) => {
      for (const q of reps) if (Math.abs(q[0] - p[0]) <= tol && Math.abs(q[1] - p[1]) <= tol && dist(p, q) <= tol) return q;
      reps.push(p);
      return p;
    };
    const snap = rings.map((r) => {
      const out = [];
      for (const p of r) { const q = rep([p[0], p[1]]); if (!out.length || out[out.length - 1] !== q) out.push(q); }
      if (out.length > 1 && out[0] === out[out.length - 1]) out.pop();
      return out;
    });
    const split = snap.map((r, i) => {
      const ring = [];
      for (let k = 0; k < r.length; k++) {
        const a = r[k], b = r[(k + 1) % r.length], L = dist(a, b);
        ring.push(a);
        if (L < 1e-9) continue;
        const on = [];
        snap.forEach((o, j) => { if (j !== i) o.forEach((q) => {
          if (q !== a && q !== b && Math.abs(turn(a, b, q)) / L <= tol) {
            const t = ((q[0] - a[0]) * (b[0] - a[0]) + (q[1] - a[1]) * (b[1] - a[1])) / L / L;
            if (t > 0 && t < 1) on.push([t, q]);
          }
        }); });
        on.sort((p, q) => p[0] - q[0]);
        on.forEach(([, q]) => { if (!ring.includes(q)) ring.push(q); });
      }
      return ring;
    });
    const segs = new Map(), id = new Map();
    const kid = (p) => { if (!id.has(p)) id.set(p, id.size); return id.get(p); };
    split.forEach((r, i) => r.forEach((p, k) => {
      const q = r[(k + 1) % r.length], s = `${kid(p)}|${kid(q)}`;
      if (!segs.has(s)) segs.set(s, { a: p, b: q, who: new Set() });
      segs.get(s).who.add(i);
    }));
    const shared = new Map();
    segs.forEach(({ a, b, who }) => {
      const back = segs.get(`${kid(b)}|${kid(a)}`);
      if (back) back.who.forEach((j) => who.forEach((i) => {
        if (i < j) shared.set(`${i}|${j}`, (shared.get(`${i}|${j}`) || 0) + dist(a, b));
      }));
    });
    return { rings: outline(split).map((r) => tidy(r, tol)).filter((r) => r.length >= 3), shared };   // and the few-centimetre jogs left smoothed out
  }

  // ---- the rules (zoning_rules.py) -------------------------------------------------------

  function parse(label) {
    const m = /^\s*([A-Z]+\d?)(?:-(\d+|NC|DC|EC|CO))?\s*$/.exec(String(label || "").toUpperCase());
    if (!m) return [null, null, null];
    const suffix = m[2];
    return suffix && /^\d+$/.test(suffix) ? [m[1], +suffix, null] : [m[1], null, suffix || null];
  }

  function resolve(label, center, data) {
    const [code, suffixFt, labelCenter] = parse(label), zone = data.zones[code];
    if (!zone) return null;
    const clone = (o) => JSON.parse(JSON.stringify(o));
    const rules = {};
    if (zone.family === "Commercial & mixed use") Object.assign(rules, clone(data.commercial));
    Object.assign(rules, clone(zone));
    delete rules._about;
    Object.assign(rules, { code, label: String(label || "").trim(), flags: [] });
    if (!("modeled" in rules)) rules.modeled = true;
    rules.cite = Object.assign({}, zone.family === "Commercial & mixed use" ? data.commercial.cite : {}, zone.cite || {});
    if (suffixFt != null) {
      if (!rules.heightFromLabel) rules.flags.push(`${code} doesn't take a height suffix in the code, but the map says ${label}`);
      let allowed = data.allowedHeightSuffixes[code];
      if (allowed && zone.heightFt) allowed = [...new Set([...allowed, zone.heightFt])].sort((a, b) => a - b);
      let height = suffixFt;
      if (allowed && !allowed.includes(suffixFt)) {
        const up = allowed.filter((a) => a >= suffixFt);
        height = up.length ? Math.min(...up) : Math.max(...allowed);
        rules.flags.push(`map says ${label}; ${suffixFt} ft isn't a height the code lists for ${code}, so using ${height} ft`);
      }
      rules.heightFt = height;
      delete rules.heightStories;
    } else if (zone.heightByCenter) {
      const field = String(center || "").trim().toUpperCase();
      let c = labelCenter || field || null;
      if (labelCenter && field && field !== labelCenter) rules.flags.push(`label says ${labelCenter}, the layer's Center field says ${field}`);
      if (!(c in zone.heightByCenter)) {
        rules.flags.push(`no center type for ${label}`);
        c = Object.keys(zone.heightByCenter).reduce((x, y) => (zone.heightByCenter[y] < zone.heightByCenter[x] ? y : x));
      }
      rules.center = c;
      rules.heightFt = zone.heightByCenter[c];
      if ((zone.amenityBonusCenters || []).includes(c)) rules.bonusHeightFt = rules.heightFt + zone.amenityBonusFt;
    }
    delete rules.heightByCenter;
    delete rules.amenityBonusCenters;
    if (rules.heightStories && rules.heightFt == null) rules.heightFt = data.groundStoryFt + (rules.heightStories - 1) * data.storyFt;
    return rules;
  }

  // ---- one lot (capacity.edges, setback_ft, floor_tops, transition_edges, envelope) ------------

  // near: [{ ring (metres, ccw), zone }], every lot around this one (not the lot itself).
  function edges(lot, near) {
    const ring = lot.ring, out = [];
    for (let i = 0; i < ring.length; i++) {
      const a = ring[i], b = ring[(i + 1) % ring.length], dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy);
      if (L < 0.3) continue;
      const nin = [-dy / L, dx / L];
      const probe = [(a[0] + b[0]) / 2 - nin[0] * 2, (a[1] + b[1]) / 2 - nin[1] * 2];
      const other = near.find((o) => o.box[0] <= probe[0] && probe[0] <= o.box[2] && o.box[1] <= probe[1] && probe[1] <= o.box[3] && inside(probe, o.ring));
      out.push({ a, b, len: L, nin, street: !other, zone: other ? other.zone : null });
    }
    if (!out.length) return out;
    const streets = out.filter((e) => e.street && e.len > 3).sort((x, y) => x.len - y.len);
    const front = streets.length ? streets[0] : out.reduce((x, y) => (y.len < x.len ? y : x));
    let rear = null, best = 1;
    for (const e of out) {
      const dot = e.nin[0] * front.nin[0] + e.nin[1] * front.nin[1];
      if (e !== front && !e.street && dot < best) { best = dot; rear = e; }
    }
    out.forEach((e) => { e.kind = e === front ? "front" : e === rear ? "rear" : e.street ? "streetSide" : "side"; });
    return out;
  }

  function setbackFt(e, rules, narrow) {
    const s = rules.setbacks || {}, kind = e.kind;
    let ft = s[kind === "side" && narrow && "sideNarrow" in s ? "sideNarrow" : kind] || 0;
    const z = e.zone || "";
    if (!e.street) {
      if (["R1", "R2"].includes(z) && "nextToR1R2" in s) ft = Math.max(ft, s.nextToR1R2);
      if (["RA", "R1", "R2", "RMF", "RHD"].includes(z) && "nextToR" in s) ft = Math.max(ft, s.nextToR);
      if (["RMF", "RHD"].includes(z) && "nextToRMF" in s) ft = Math.max(ft, s.nextToRMF);
    }
    return ft;
  }

  function floorTops(rules, data) {
    const h = rules.heightFt, story = data.storyFt, ground = rules.mixedUse ? data.groundStoryFt : data.storyFt;
    if (h == null) { const n = rules.baseStories || 12; return Array.from({ length: n }, (_, k) => ground + story * k); }
    const tops = [];
    for (let top = ground; top <= h + 1e-6; top += story) tops.push(top);
    return tops;
  }

  function transitionEdges(lot, near, rules) {
    const t = rules.transition;
    if (!t) return [];
    const reach = t.withinFt * FT, b = bbox(lot.ring), [cx, cy] = centroid(lot.ring), out = [];
    // capacity.py finds these through a grid of 100 m cells: every lot in a cell the padded box touches.
    const cell = (v) => Math.floor(v / 100), q = [b[0] - reach, b[1] - reach, b[2] + reach, b[3] + reach].map(cell);
    for (const o of near) {
      const c = o.box.map(cell);
      if (c[0] > q[2] || c[2] < q[0] || c[1] > q[3] || c[3] < q[1]) continue;
      if (!t.fromZones.includes(o.zone)) continue;
      const r = o.ring;
      for (let i = 0; i < r.length; i++) {
        const a = r[i], c = r[(i + 1) % r.length], dx = c[0] - a[0], dy = c[1] - a[1], L = Math.hypot(dx, dy);
        if (L < 1) continue;
        const nout = [dy / L, -dx / L];
        if ((cx - a[0]) * nout[0] + (cy - a[1]) * nout[1] > 0) out.push([a, nout]);
      }
    }
    return out;
  }

  const size = (parts) => parts.reduce((s, p) => s + area(p), 0);

  function envelope(lot, near, rules, data, bonus) {
    near = near.map((o) => (o.box ? o : Object.assign({ box: bbox(o.ring) }, o)));
    const flags = [...(rules.flags || [])], lotSqm = area(lot.ring), E = edges(lot, near);
    if (!E.length) return null;
    const front = E.find((e) => e.kind === "front");
    const narrow = front.len / FT <= (rules.narrowLotFt || 0) + 0.5;
    const parts = convexParts(lot.ring), exact = parts.length === 1;
    const push = (ps, e, d) => {
      if (exact) return ps.map((p) => clip(p, e.a, e.nin, d)).filter((r) => r.length);
      const { a, nin: n, len: L } = e, u = [n[1], -n[0]], out = [], rest = [];
      for (const p of ps) {
        const off = p.map((q) => (q[0] - a[0]) * n[0] + (q[1] - a[1]) * n[1]);
        if (Math.min(...off) >= d || Math.max(...off) <= 0) { out.push(p); continue; }
        const run = p.map((q) => (q[0] - a[0]) * u[0] + (q[1] - a[1]) * u[1]);
        if (Math.min(...off) >= -1e-6 && Math.min(...run) >= -1e-6 && Math.max(...run) <= L + 1e-6) {
          const r = clip(p, a, n, d);
          if (r.length) out.push(r);
        } else rest.push(p);
      }
      return out.concat(rest.length ? minus(rest, strip(e.a, e.b, n, d)) : []);
    };
    const none = (why) => ({ flags: flags.concat([why]), blocks: [], floorAreaSqFt: 0, floors: 0, lotSqFt: Math.round(lotSqm * SQFT) });
    let base = parts;
    for (const e of E) {
      e.setback = setbackFt(e, rules, narrow) * FT;
      if (e.setback > 0) {
        base = push(base, e, e.setback);
        if (!base.length) return none("setbacks leave no room to build");
      }
    }
    const plane = rules.anglePlane, trans = rules.transition, tEdges = transitionEdges(lot, near, rules), tops = floorTops(rules, data);
    if (rules.heightFt == null) flags.push(`no height limit; drawn at ${tops.length} floors`);
    const floors = [];
    let steppedIn = false, steppedDown = false;
    for (const top of tops) {
      let here = base;
      if (plane && top > plane.startFt) {
        const extra = (top - plane.startFt) * plane.run / plane.rise * FT;
        for (const e of E) if (e.kind === "side" && here.length) { here = push(here, e, e.setback + extra); steppedIn = true; }
      }
      if (trans && tEdges.length && top > trans.startFt) {
        const need = (top - trans.startFt) * trans.run / trans.rise * FT, before = size(here);
        for (const [a, nout] of tEdges) if (here.length) here = here.map((p) => clip(p, a, nout, need)).filter((r) => r.length);
        steppedDown = steppedDown || !here.length || size(here) < before - 0.05;
      }
      if (!here.length) break;
      floors.push([top, here]);
    }
    if (!floors.length) return none("no full floor fits");
    const groundSqm = size(floors[0][1]);
    const cover = bonus && rules.coverageBonus ? rules.coverageBonus : (rules.coverage != null ? rules.coverage : 1);
    const scale = groundSqm ? Math.min(1, cover * lotSqm / groundSqm) : 0;
    const totalSqm = floors.reduce((s, [, r]) => s + size(r), 0) * scale;
    const resSqm = totalSqm - (rules.mixedUse && floors.length > 1 ? size(floors[0][1]) * scale : 0);
    const h = data.homes;
    let homes = null;
    if (rules.homes === "limited") flags.push("homes allowed only in limited cases (near the river, caretakers)");
    else { const net = resSqm * SQFT * h.efficiency; homes = [Math.floor(net / h.largeUnitSqFt), Math.floor(net / h.smallUnitSqFt)]; }
    const blocks = [];
    let bottom = 0;
    floors.forEach(([top, here], i) => {
      const nxt = i + 1 < floors.length ? floors[i + 1][1] : null;
      if (nxt === null || Math.abs(size(nxt) - size(here)) > 0.05) {
        for (const ring of exact ? here : outline(here)) blocks.push({ ring, base: Math.round(bottom * FT * 100) / 100, top: Math.round(top * FT * 100) / 100 });
        bottom = top;
      }
    });
    if (scale < 0.999) flags.push(`coverage limit: ${Math.round(cover * 100)}% of the lot`);
    const setbacksFt = {};
    for (const k of ["front", "side", "streetSide", "rear"]) {
      const these = E.filter((e) => e.kind === k);
      if (these.length) setbacksFt[k] = Math.max(...these.map((e) => Math.round(e.setback / FT)));
    }
    return {
      lotSqFt: Math.round(lotSqm * SQFT), footprintSqFt: Math.round(groundSqm * scale * SQFT), floors: floors.length,
      heightFt: floors[floors.length - 1][0], floorAreaSqFt: Math.round(totalSqm * SQFT), homes,
      coverMax: Math.round(Math.min(1, cover) * 100) / 100, setbacksFt, stepIn: steppedIn, stepDown: steppedDown,
      bonus: !!(bonus && rules.coverageBonus), blocks, flags,
    };
  }

  // capacity.overlay_rules: the North River Overlay's cap on big sites, and the CC3 overlay's choice.
  function overlayRules(rules, names, lot, data) {
    const ov = data.overlays || {}, nr = ov["N River"];
    if (names.includes("N River") && nr && nr.effect === "coverage") {
      const b = bbox(lot.ring);
      if (area(lot.ring) * SQFT > nr.minSiteSqFt || (b[2] - b[0]) / FT > nr.minEastWestFt) {
        rules = Object.assign({}, rules, { flags: [...(rules.flags || [])] });
        rules.coverage = Math.min(rules.coverage != null ? rules.coverage : 1, nr.coverage);
        if (rules.coverageBonus) rules.coverageBonus = Math.min(rules.coverageBonus, nr.coverage);
        rules.flags.push(`North River Overlay: buildings may cover at most ${Math.round(nr.coverage * 100)}% of the site `
          + `and span at most ${Math.round(nr.eastWestShare * 100)}% of its east-west width (${nr.cite})`);
      }
    }
    const cc = ov.CC3;
    const alt = names.includes("CC3") && cc && ["choice", "stricter"].includes(cc.effect) && rules.family !== "Centers & Corridors"
      ? resolve(cc.standards, lot.center, data) : null;
    return { rules, alt, effect: cc && cc.effect };
  }

  // ---- the joined site ---------------------------------------------------------------------

  const fail = (why, extra) => Object.assign({ ok: false, why }, extra || {});

  // Which picked lots are joined by a shared lot line: true if all of them are, one chain.
  function connected(n, shared) {
    const seen = new Set([0]), todo = [0];
    while (todo.length) {
      const i = todo.pop();
      shared.forEach((m, k) => {
        if (m < SHARE_M) return;
        const [a, b] = k.split("|").map(Number), j = a === i ? b : b === i ? a : -1;
        if (j >= 0 && !seen.has(j)) { seen.add(j); todo.push(j); }
      });
    }
    return seen.size === n;
  }

  // lots: picked parcels; near: every loaded parcel (the picked ones may be in it); data: zoning-rules.json.
  function combine(lots, near, data) {
    if (!data || !data.zones) return fail("The zoning rules didn't load.");
    if (lots.length < 2) return fail("Pick at least two neighboring lots.");
    if (lots.length > MOST) return fail(`Join at most ${MOST} lots at a time.`);
    const ids = new Set(lots.map((p) => String(p.id)));
    if (ids.size !== lots.length) return fail("A lot is picked twice.");
    const off = lots.find((p) => p.skip || !p.label);
    if (off) return fail(`One lot isn't modeled (${off.skip || "outside the city's zoning"}), so the joined site can't be either.`);
    const labels = [...new Set(lots.map((p) => p.label))];
    const rings = lots.map((p) => ccw(p.ringLL.map(toM)));
    const sum = rings.reduce((s, r) => s + area(r), 0);
    const { rings: out, shared } = mergeLots(rings);
    const outlineLL = (r) => r.map(toDeg).concat([toDeg(r[0])]);
    const deep = (p, r) => inside(p, r) && r.every((q, k) => { const b = r[(k + 1) % r.length], L = dist(q, b);
      const t = L ? Math.max(0, Math.min(1, ((p[0] - q[0]) * (b[0] - q[0]) + (p[1] - q[1]) * (b[1] - q[1])) / L / L)) : 0;
      return dist(p, [q[0] + t * (b[0] - q[0]), q[1] + t * (b[1] - q[1])]) > SNAP; });
    const probes = (r) => r.flatMap((p, k) => { const q = r[(k + 1) % r.length]; return [p, [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2]]; });
    if (rings.some((r, i) => rings.some((o, j) => i !== j && probes(r).some((p) => deep(p, o))))) {
      return fail("These lots overlap on the county's map, so their joined size isn't reliable.");
    }
    if (!connected(lots.length, shared)) return fail("These lots don't all share a lot line. Lots that touch only at a corner, or sit across a street or alley, can't be joined here.");
    if (out.length !== 1) return fail("The joined lots don't make one outline.");
    const ring = out[0], joined = area(ring);
    if (Math.abs(joined - sum) > 0.01 * sum + 1) {
      return fail(joined > sum ? "These lots surround a lot that isn't picked. Add it, or pick lots that don't wrap around another."
        : "These lots overlap on the county's map, so their joined size isn't reliable.", { ringLL: outlineLL(ring) });
    }
    if (labels.length > 1) return fail(`These lots are in different zones (${labels.join(", ")}). Joining lots across zones isn't modeled.`, { ringLL: outlineLL(ring) });
    const label = labels[0], code = parse(label)[0];
    const center = (lots.find((p) => p.center) || {}).center || null;
    let rules = resolve(label, center, data);
    const rec = { ids: lots.map((p) => String(p.id)), label, ringLL: outlineLL(ring), sharedFt: 0 };
    shared.forEach((m) => { rec.sharedFt += m / FT; });
    rec.sharedFt = Math.round(rec.sharedFt);
    if (!rules || rules.modeled === false) return fail("This zone isn't modeled.", { ringLL: rec.ringLL });
    Object.assign(rec, { zoneName: rules.name, limitFt: rules.heightFt, cite: (rules.cite || {}).all });
    if (["RA", "R1", "R2"].includes(code) && joined > SKIP_LARGE_R_SQM) {
      return fail("Joined, these lots pass 2 acres. The Atlas leaves residential sites that big out, because density limits apply there.", { ringLL: rec.ringLL });
    }
    // The bonus areas and overlays go by the site's centre (capacity.compute): use the lot that holds it.
    const c = centroid(ring), mid = lots[rings.findIndex((r) => inside(c, r))] || lots[rings.reduce((k, r, i) => (area(r) > area(rings[k]) ? i : k), 0)];
    const names = mid.overlays || [];
    const site = { ring, center: mid.center || center };
    const o = overlayRules(rules, names, site, data);
    rules = o.rules;
    const pickedIds = ids;
    const around = near.filter((p) => !pickedIds.has(String(p.id)) && p.label && p.ringLL && p.ringLL.length > 3)
      .map((p) => ({ ring: ccw(p.ringLL.map(toM)), zone: parse(p.label)[0] }));
    let env = envelope(site, around, rules, data, !!mid.bonus);
    if (o.alt) {
      const other = envelope(site, around, o.alt, data, !!mid.bonus);
      const pickAlt = other && env && (other.floorAreaSqFt > env.floorAreaSqFt) === (o.effect === "choice");
      if (pickAlt) { env = other; rec.limitFt = o.alt.heightFt; }
      if (env) {
        const how = o.effect === "choice" ? `development may use the base zone or ${o.alt.code} standards` : `the stricter of the base zone and ${o.alt.code} standards applies`;
        env.flags.push(`Center and Corridor overlay (CC3): ${how} (${data.overlays.CC3.cite}); shown with ${pickAlt ? o.alt.code + " standards" : "the base zone"}`);
      }
    }
    if (!env) return fail("The joined outline is too odd a shape to model.", { ringLL: rec.ringLL });
    if (names.length) rec.overlays = names.slice().sort();
    if (lots.some((p) => p.ovKnown === false)) env.flags.push("this month's map data doesn't list overlay zones yet, so no overlay rule is applied");
    Object.assign(rec, env);
    rec.blocks = env.blocks.map((b) => ({ base: b.base, top: b.top, ring: b.ring.map(toDeg).concat([toDeg(b.ring[0])]) }));
    return { ok: true, site: rec };
  }

  const api = { combine, envelope, mergeLots, resolve, parse, area, ccw, toM, toDeg, MOST };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.AtlasCombine = api;
})(typeof self !== "undefined" ? self : this);
