/* Real roofs for the Development Atlas's buildings (issue 298, LoD 2.2).

   roofs.py saves each building's roof as triangles in data/roofs/<x>-<y>.json,
   keyed by its place in the capacity tile's "today" list. MapLibre's own 3D
   layers only draw flat-topped boxes, so this is a small WebGL layer of its
   own: roofs shaded by the way each face points, and a wall dropped from every
   outer roof edge to the ground (which also draws the steps between roofs: a
   wall's lower part hides inside the building below). No library.

   atlas.js makes one with AtlasRoofs(map, css), adds .layer to the map, hands
   it each tile's roofs (.add) and asks which buildings have one (.has), so the
   flat box under a roof can give way. Colors come only from brand tokens. */
(function () {
  "use strict";

  const SUN = [-0.5, 0.45, 0.74];   // light from the south-west, high (x east, y north, z up)

  window.AtlasRoofs = function (map, css) {
    const tiles = new Map();         // "x-y" -> {corner, roofs: [[i, verts, tris], ...], has: Set of i}
    let origin = null, scale = 1;     // Mercator point the vertices are measured from; Mercator units per metre
    let gl = null, prog = null, buf = null, count = 0, dirty = true, visible = true;

    const rgb = (token) => {
      const probe = document.createElement("i");
      probe.style.color = css(token);
      document.body.appendChild(probe);
      const m = (getComputedStyle(probe).color.match(/[\d.]+/g) || [0, 0, 0]).map(Number);
      probe.remove();
      return m.slice(0, 3).map((v) => v / 255);
    };

    // One building -> triangles in Mercator units from origin, with a color each.
    function building(c, verts, tris, roofColor, wallColor, out) {
      const P = [], M = [];
      let x = 0, y = 0;
      for (let i = 0; i < verts.length; i += 3) {
        x += verts[i]; y += verts[i + 1];
        const m = maplibregl.MercatorCoordinate.fromLngLat([c[0] + x / 1e6, c[1] - y / 1e6], 0);
        P.push([m.x - origin.x, m.y - origin.y, verts[i + 2] / 10 * scale]);
        M.push([x, y]);
      }
      const lit = (n, base) => {
        const d = n[0] * SUN[0] - n[1] * SUN[1] + n[2] * SUN[2];   // Mercator y runs south
        return base.map((v) => Math.min(1, v * (0.72 + 0.5 * Math.max(0, d))));
      };
      const push = (a, b, c2, col) => { [a, b, c2].forEach((p) => out.push(p[0], p[1], p[2], col[0], col[1], col[2])); };
      const edges = new Map();       // "a-b" -> times seen: an edge on one roof triangle only is an outer edge
      for (let t = 0; t < tris.length; t += 3) {
        const a = P[tris[t]], b = P[tris[t + 1]], d = P[tris[t + 2]];
        const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], w = [d[0] - a[0], d[1] - a[1], d[2] - a[2]];
        let n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
        const len = Math.hypot(n[0], n[1], n[2]) || 1;
        n = n.map((v) => v / len);
        if (n[2] < 0) n = n.map((v) => -v);
        push(a, b, d, lit(n, roofColor));
        [[tris[t], tris[t + 1]], [tris[t + 1], tris[t + 2]], [tris[t + 2], tris[t]]].forEach(([i, j]) => {
          const k = i < j ? `${i}-${j}` : `${j}-${i}`;
          edges.set(k, (edges.get(k) || 0) + 1);
        });
      }
      edges.forEach((times, k) => {
        if (times !== 1) return;
        const [i, j] = k.split("-").map(Number);
        const a = P[i], b = P[j], a0 = [a[0], a[1], 0], b0 = [b[0], b[1], 0];
        const ex = M[j][0] - M[i][0], ey = M[j][1] - M[i][1], el = Math.hypot(ex, ey) || 1;
        const shade = lit([Math.abs(ey / el), Math.abs(ex / el), 0], wallColor);   // walls: lit by how square they face the sun
        push(a, b, b0, shade);
        push(a, b0, a0, shade);
      });
    }

    function rebuild() {
      dirty = false;
      if (!gl) return;
      const roof = rgb("ink-2").map((v, i) => v * 0.7 + rgb("paper")[i] * 0.3), wall = rgb("ink-2");
      const out = [];
      tiles.forEach((t) => t.roofs.forEach(([, verts, tris]) => building(t.corner, verts, tris, roof, wall, out)));
      const data = new Float32Array(out);
      count = data.length / 6;
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    }

    const layer = {
      id: "atlas-roofs", type: "custom", renderingMode: "3d",
      onAdd(m, context) {
        gl = context;
        const shader = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
        prog = gl.createProgram();
        gl.attachShader(prog, shader(gl.VERTEX_SHADER,
          "uniform mat4 m; attribute vec3 p; attribute vec3 c; varying vec3 v; void main() { v = c; gl_Position = m * vec4(p, 1.0); }"));
        gl.attachShader(prog, shader(gl.FRAGMENT_SHADER,
          "precision mediump float; varying vec3 v; void main() { gl_FragColor = vec4(v, 1.0); }"));
        gl.linkProgram(prog);
        buf = gl.createBuffer();
        dirty = true;
      },
      onRemove() { gl = null; },
      render(context, matrix) {
        if (!visible || !origin) return;
        if (dirty) rebuild();
        if (!count) return;
        // The map's matrix times a shift to origin: vertices stay small, so 32-bit floats keep them to the centimetre.
        const t = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, origin.x, origin.y, 0, 1], mm = new Float32Array(16);
        for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
          let s = 0;
          for (let k = 0; k < 4; k++) s += matrix[k * 4 + i] * t[j * 4 + k];
          mm[j * 4 + i] = s;
        }
        gl.useProgram(prog);
        gl.uniformMatrix4fv(gl.getUniformLocation(prog, "m"), false, mm);
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        const p = gl.getAttribLocation(prog, "p"), c = gl.getAttribLocation(prog, "c");
        gl.enableVertexAttribArray(p);
        gl.vertexAttribPointer(p, 3, gl.FLOAT, false, 24, 0);
        gl.enableVertexAttribArray(c);
        gl.vertexAttribPointer(c, 3, gl.FLOAT, false, 24, 12);
        gl.enable(gl.DEPTH_TEST);
        gl.depthFunc(gl.LEQUAL);
        gl.depthMask(true);
        gl.disable(gl.CULL_FACE);
        gl.drawArrays(gl.TRIANGLES, 0, count);
      },
    };

    return {
      layer,
      // A tile's roofs; corner is its top-left [lng, lat].
      add(key, corner, roofs) {
        if (!origin) {
          origin = maplibregl.MercatorCoordinate.fromLngLat(corner, 0);
          scale = origin.meterInMercatorCoordinateUnits();
        }
        tiles.set(key, { corner, roofs, has: new Set(roofs.map((r) => r[0])) });
        dirty = true;
        map.triggerRepaint();
      },
      has: (key, i) => !!(tiles.get(key) && tiles.get(key).has.has(i)),
      count: () => [...tiles.values()].reduce((s, t) => s + t.roofs.length, 0),
      show(on) { visible = on; map.triggerRepaint(); },
      recolor() { dirty = true; map.triggerRepaint(); },
    };
  };
})();
