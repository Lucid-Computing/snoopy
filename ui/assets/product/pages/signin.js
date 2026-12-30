// Snoopy, sign-in: the veil. Strands of ciphered marks hang in folds with a light behind them.
// The pointer lights them, parts them and passes through; behind them hangs more cipher, and
// they close again. A press sends a pass of light. Now and then one mark turns plain, a small
// amber square, and falls out under the hem: a few agreed values leave, the rest stays sealed.
// The pointer has no part in that, as in the product.
//
// It draws in .veil, over a still picture of itself (img/veil-*.webp, made by tools/product/signin.cjs
// with this script): the still is the first paint, and all there is without scripts or WebGL.
// The strands are simulated here, as hanging chains; folds, light and marks are in the shader.
// Under prefers-reduced-motion it draws one composed frame and answers nothing.
(function () {
  "use strict";

  const room = document.querySelector(".veil");
  if (!room) return;

  const ACROSS = 4.6, DOWN = 7;     // CSS pixels between two strands, and between two marks of one
  const MOST = 26000;                 // marks of the front veil at most: a larger window spaces them out
  const OVER = 0.12;                  // how far the veil runs past each side, as a part of the width
  const STEP = 1 / 120;               // seconds in a step of the simulation
  const STILL = 21.4;                 // the moment of the composed frame, in seconds
  const LEAVE = 11, GONE = 10;        // seconds between two departures, and after which one is out of sight
  const CHARS = "0123456789ABCDEF#%&$@+=*/<>?!;:";

  const VERTEX = `
precision highp float;
attribute vec4 at;     // across 0..1, down 0..1, two random numbers
attribute vec4 moved;  // x and z off the rest, slope, heat
attribute float id;
uniform vec4 size;     // width, height, pixel ratio, unit
uniform vec3 lamp;     // x, y, reach
uniform vec4 rings[4]; // x, y, radius, strength
uniform vec3 gone[3];  // id, seconds since it began, reach of the fall
uniform float time, back;
varying vec4 vTone;    // tone, opacity, glyph, plain
const float TAU = 6.2831853;

float hash(float n) { return fract(sin(n * 12.9898) * 43758.5453); }

void main() {
  float u = at.x, v = at.y, W = size.x, H = size.y;
  float t = time;
  // the folds: gathered at the top, loose at the hem, never quite still. Near ones are broad, far ones narrow
  float w1 = 0.62 * sin(TAU * (0.8 * u + 0.12) + t * 0.11) + 0.30 * sin(TAU * 2.1 * u - t * 0.07);
  float lean = v * v * (0.95 * sin(TAU * 0.7 * u + t * 0.13 + 1.0) + 0.5) + 0.35 * sin(v * 3.0 + u * 5.0 + t * 0.09);
  float n = back > 0.5 ? 6.5 : 4.1;
  float p1 = TAU * (n * u + back * 0.37) + w1 * 1.9 + lean + t * 0.05;
  float p2 = TAU * (n * 2.3 * u) - w1 * 2.0 + v * 1.4 - t * 0.09;
  float p3 = TAU * (1.15 * v - 0.9 * u) + w1 * 1.6 + 1.4 * sin(p1 * 0.5) + t * 0.10;   // a slow swell across the folds
  float open = mix(0.62, 1.0, smoothstep(0.0, 0.8, v));
  float z = open * (0.80 * sin(p1) + 0.16 * sin(p2)) + 0.22 * sin(p3);
  float slope = open * (0.82 * cos(p1) + 0.36 * cos(p2));
  float wide = 1.0 + open * 0.70 * sin(p1);                 // how far apart the strands are here
  z += moved.y;
  float x = u * W - open * cos(p1) * W * 0.70 / (TAU * n) + moved.x;
  float hang = H * (back > 0.5 ? 0.80 : 0.86);
  float y = v * hang;
  float near = 1.0 / (1.0 - 0.075 * z + back * 0.10);
  x = W * 0.5 + (x - W * 0.5) * near;
  y = H * 0.30 + (y - H * 0.30) * near;

  // a pass of light: a front that brightens, turns the marks and shifts them a little
  float pass = 0.0;
  for (int k = 0; k < 4; k++) {
    if (rings[k].w <= 0.0) continue;
    vec2 d = vec2(x, y) - rings[k].xy; float r = length(d);
    float behind = rings[k].z - r;
    float e = exp(-behind * behind / (behind > 0.0 ? 2600.0 : 160.0)) * rings[k].w;
    pass += e; x += d.x / max(r, 1.0) * e * 7.0; y += d.y / max(r, 1.0) * e * 7.0;
  }

  // the light: it falls across the folds as on silk, and comes through the cloth near where it stands
  vec2 to = (lamp.xy - vec2(x, y)) / lamp.z;
  float far = dot(to, to);
  vec3 face = normalize(vec3(-slope * 1.25 / (0.35 + 0.65 * wide) - moved.z, 0.55 * cos(p3), 1.0));
  vec3 ray = normalize(vec3(to.x * 1.3 + 0.12, to.y * 0.9, 0.62));
  float lit = max(dot(face, ray), 0.0);
  float sheen = pow(max(dot(face, normalize(ray + vec3(0.0, 0.0, 1.0))), 0.0), 26.0);
  float fall = exp(-far * 0.75);
  float tone = 0.085 + 0.21 * lit * (0.35 + 0.65 * exp(-far * 0.2)) + fall * (0.42 * lit * lit + 0.34 * sheen) + 0.16 * exp(-far * 5.0);
  tone *= 0.62 + 0.38 * smoothstep(-1.0, 0.2, z);
  tone *= 0.70 + 0.60 * at.z;
  tone += moved.w * 0.20 + pass * 0.50;
  if (back > 0.5) tone *= 0.42;
  float thin = mix(0.42, 1.0, clamp(wide, 0.0, 1.0));       // where strands crowd, each gives less

  // which mark: each changes in its own time, and faster where one looks
  float stir = clamp(moved.w + pass, 0.0, 1.0);
  float turn = floor(t * (0.05 + 0.22 * at.w) + at.z * 9.0);
  if (stir > 0.30) turn = floor(t * 9.0 + at.w * 7.0);
  float pick = hash(id * 0.017 + turn * 3.31 + back);
  float glyph = floor(pick * 31.0);
  bool read = at.w < 0.52 * smoothstep(0.26, 0.70, tone) + stir * 1.4;   // cipher where light falls, else a small square
  if (!read) glyph = 31.0;
  float s = size.w * near * (read ? 0.92 + 0.36 * clamp(tone, 0.0, 1.0) : 0.24 + 0.62 * clamp(tone, 0.0, 1.0));

  // one that leaves: it reads as a plain square, rests, then falls
  float plain = 0.0;
  for (int k = 0; k < 3; k++) if (back < 0.5 && abs(id - gone[k].x) < 0.5) {
    float a = gone[k].y;
    plain = smoothstep(0.0, 1.2, a);
    float f = max(0.0, a - 2.0);
    y += H * 0.022 * f * f + H * 0.004 * f;
    if (a < 0.9) glyph = floor(hash(floor(t * 12.0)) * 31.0); else glyph = 31.0;
    s = size.w * mix(1.2, 1.0, smoothstep(0.9, 1.6, a));
  }
  vTone = vec4(tone, clamp(0.16 + tone * 1.35, 0.0, 1.0) * thin, glyph, plain);
  if (plain > 0.0) vTone.y = 1.0;
  gl_Position = vec4(x / W * 2.0 - 1.0, 1.0 - y / H * 2.0, 0.0, 1.0);
  gl_PointSize = s * size.z;
}`;

  const FRAGMENT = `
precision mediump float;
uniform sampler2D marks;
uniform vec3 ramp[5];
uniform vec3 plainInk;
uniform float over;    // 1: ink laid on a light ground, 0: light added to the night
varying vec4 vTone;
void main() {
  float g = floor(vTone.z + 0.5);
  vec2 cell = vec2(mod(g, 8.0), floor(g / 8.0));
  float a = texture2D(marks, (cell + gl_PointCoord) / vec2(8.0, 4.0)).a * vTone.y;
  if (a < 0.01) discard;
  float t = clamp(vTone.x, 0.0, 1.0) * 4.0;
  vec3 c = mix(ramp[0], ramp[1], clamp(t, 0.0, 1.0));
  c = mix(c, ramp[2], clamp(t - 1.0, 0.0, 1.0));
  c = mix(c, ramp[3], clamp(t - 2.0, 0.0, 1.0));
  c = mix(c, ramp[4], clamp(t - 3.0, 0.0, 1.0));
  c = mix(c, plainInk, vTone.w);
  gl_FragColor = vec4(c * a, a * max(over, vTone.w));
}`;

  // ------------------------------------------------------------------ the picture

  const canvas = document.createElement("canvas");
  const gl = canvas.getContext("webgl", { alpha: false, antialias: false, depth: false, stencil: false, powerPreference: "low-power", preserveDrawingBuffer: false });
  if (!gl) return;

  let prog, where, buffers, W = 0, H = 0, ratio = 1, unit = 9;
  let cols = 0, rows = 0, count = 0, backCount = 0;
  let X, Z, VX, VZ, heat, sent;       // the strands: how far each mark is off its rest, and how fast it moves

  function shader(kind, text) {
    const s = gl.createShader(kind);
    gl.shaderSource(s, text); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }

  // The marks as one texture: 31 characters, then a square.
  function atlas() {
    const c = document.createElement("canvas"), k = 64;
    c.width = k * 8; c.height = k * 4;
    const x = c.getContext("2d");
    x.fillStyle = "#fff"; x.textAlign = "center"; x.textBaseline = "middle";
    x.font = `500 ${k * 0.94}px "Commit Mono", ui-monospace, Menlo, monospace`;
    for (let n = 0; n <= 31; n++) {
      const cx = (n % 8 + 0.5) * k, cy = (Math.floor(n / 8) + 0.5) * k;
      if (n === 31) x.fillRect(cx - 25, cy - 25, 50, 50);
      else x.fillText(CHARS[n], cx, cy + k * 0.04);
    }
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  }

  function build() {
    prog = gl.createProgram();
    gl.attachShader(prog, shader(gl.VERTEX_SHADER, VERTEX));
    gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FRAGMENT));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    gl.useProgram(prog);
    where = {};
    for (const n of ["size", "lamp", "rings", "gone", "time", "back", "ramp", "plainInk", "over"]) where[n] = gl.getUniformLocation(prog, n);
    for (const n of ["at", "moved", "id"]) where[n] = gl.getAttribLocation(prog, n);
    buffers = { front: gl.createBuffer(), back: gl.createBuffer(), moved: gl.createBuffer() };
    atlas();
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.enableVertexAttribArray(where.at); gl.enableVertexAttribArray(where.id);
  }

  // Colours are the page's own: --veil-* of signin.css, for the theme in force.
  function colours() {
    const cs = getComputedStyle(room);
    const rgb = (n) => { const h = cs.getPropertyValue(n).trim().slice(1); return [0, 2, 4].map((k) => parseInt(h.slice(k, k + 2), 16) / 255); };
    gl.clearColor(...rgb("--veil-ground"), 1);
    gl.uniform3fv(where.ramp, [0, 1, 2, 3, 4].flatMap((n) => rgb("--veil-" + n)));
    gl.uniform3fv(where.plainInk, rgb("--veil-plain"));
    gl.uniform1f(where.over, Number(cs.getPropertyValue("--veil-over")));
  }

  let seed = 1;
  const random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };

  function strands(c, r) {
    const a = new Float32Array(c * r * 5);
    for (let i = 0, k = 0; i < c; i++) for (let j = 0; j < r; j++) {
      a[k++] = -OVER + (1 + 2 * OVER) * (i + 0.5) / c; a[k++] = (j + (i % 2) * 0.5) / (r - 0.5);
      a[k++] = random(); a[k++] = random(); a[k++] = i * r + j;
    }
    return a;
  }

  function fit() {
    const w = room.clientWidth, h = room.clientHeight;
    if (!w || !h) { W = 0; return false; }
    const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
    if (w === W && h === H && dpr === ratio) return true;
    W = w; H = h; ratio = dpr;
    canvas.width = Math.round(W * ratio); canvas.height = Math.round(H * ratio);
    gl.viewport(0, 0, canvas.width, canvas.height);
    const wide = W * (1 + 2 * OVER), long = H * 0.86, was = [cols, rows];
    const loose = Math.max(1, Math.sqrt(wide * long / (ACROSS * DOWN) / MOST));
    unit = 8 * loose;
    cols = Math.round(wide / (ACROSS * loose)); rows = Math.round(long / (DOWN * loose));
    count = cols * rows;
    const old = [X, Z, VX, VZ], oldCols = was[0], oldRows = was[1];
    seed = 7;
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers.front); gl.bufferData(gl.ARRAY_BUFFER, strands(cols, rows), gl.STATIC_DRAW);
    const bc = Math.round(cols * 0.8), br = Math.round(rows * 0.9);
    backCount = bc * br;
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers.back); gl.bufferData(gl.ARRAY_BUFFER, strands(bc, br), gl.STATIC_DRAW);
    X = new Float32Array(count); Z = new Float32Array(count); VX = new Float32Array(count); VZ = new Float32Array(count);
    // a new size keeps the shape the strands had
    if (oldCols) for (let i = 0, n = 0; i < cols; i++) for (let j = 0; j < rows; j++, n++) {
      const o = Math.floor(i * oldCols / cols) * oldRows + Math.floor(j * oldRows / rows);
      X[n] = old[0][o]; Z[n] = old[1][o]; VX[n] = old[2][o]; VZ[n] = old[3][o];
    }
    heat = new Float32Array(count); sent = new Float32Array(count * 4);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers.moved); gl.bufferData(gl.ARRAY_BUFFER, sent.byteLength, gl.DYNAMIC_DRAW);
    leaving.length = 0;
    return true;
  }

  // ------------------------------------------------------------------ the strands

  const hand = { on: false, at: 0, x: 0, y: 0, px: 0, py: 0, vx: 0, vy: 0, weight: 0 };
  const REST = 5;                     // seconds after which a pointer that does not move lets go
  const rings = [], leaving = [];
  let time = STILL, owed = 0, nextLeave = STILL + 3, lampX = 0, lampY = 0;

  // A hanging chain: what pulls a mark back is the weight of the marks below it, so a push runs up
  // fast and down slowly, and the hem swings last. Neighbouring strands hold each other a little.
  function step(now) {
    const G = 5200 / rows, tie = 210, back = 0.9, drag = Math.exp(-STEP * 1.5), R = Math.max(80, Math.min(130, W * 0.15));
    const dx = W * (1 + 2 * OVER) / cols, dy = H * 0.86 / rows, x0 = -OVER * W + dx / 2;
    // what parts the strands: the pointer, and while there is none a draught that walks along them
    const near = [[hand.x, hand.y, hand.weight, hand.vx * 5], [W * (0.52 + 0.36 * Math.sin(now * 0.10 + 4.5)), H * (0.50 + 0.12 * Math.sin(now * 0.17)), 0.5 * (1 - hand.weight), 0]].filter((p) => p[2] > 0.01);
    const reach = Math.ceil(R * 1.5 / dx) + 14;
    for (let i = 0; i < cols; i++) {
      const o = i * rows, l = i ? -rows : 0, r = i < cols - 1 ? rows : 0;
      const u = i / cols;
      const air = 26 * Math.sin(u * 5.1 - now * 0.52) * Math.sin(now * 0.31 + u * 2.2), airZ = 0.16 * Math.sin(u * 8.3 + now * 0.43);
      const close = near.filter((p) => Math.abs(i - (p[0] - x0) / dx) < reach);
      for (let j = 1; j < rows; j++) {
        const n = o + j, w = rows - j - 0.5, up = n - 1, dn = j < rows - 1 ? n + 1 : n, f = j / rows;
        const x = X[n], z = Z[n];
        let ax = G * (w * (X[dn] - 2 * x + X[up]) + (X[dn] - X[up]) * -0.5) + tie * (X[n + l] - 2 * x + X[n + r]) - back * x + air * f;
        let az = G * (w * (Z[dn] - 2 * z + Z[up]) + (Z[dn] - Z[up]) * -0.5) + tie * (Z[n + l] - 2 * z + Z[n + r]) - back * z + airZ * f;
        for (let k = 0; k < close.length; k++) {
          const h = close[k], hx = x0 + i * dx + x - h[0], hy = j * dy - h[1], q = (hx * hx + hy * hy * 0.7) / (R * R);
          if (q < 1) {
            const p = (1 - q) * (1 - q) * h[2];
            ax += (hx < 0 ? -1 : 1) * p * 2600 + h[3] * p; az -= p * 9;
          }
        }
        VX[n] = (VX[n] + ax * STEP) * drag; VZ[n] = (VZ[n] + az * STEP) * drag;
      }
    }
    for (let n = 0; n < count; n++) { X[n] += VX[n] * STEP; Z[n] += VZ[n] * STEP; }
  }

  // Heat: it rises round the pointer and fades behind it. The marks there are lit, and change.
  function warm(dt) {
    const keep = Math.exp(-dt * 2.2), R = 96, dx = W * (1 + 2 * OVER) / cols, dy = H * 0.86 / rows, x0 = -OVER * W + dx / 2;
    for (let n = 0; n < count; n++) heat[n] *= keep;
    if (hand.weight < 0.01) return;
    for (let i = Math.max(0, Math.floor((hand.x - R * 2 - x0) / dx)), e = Math.min(cols, (hand.x + R * 2 - x0) / dx); i < e; i++)
      for (let j = Math.max(0, Math.floor((hand.y - R) / dy)), g = Math.min(rows, (hand.y + R) / dy); j < g; j++) {
        const n = i * rows + j, v = hand.weight * (1 - Math.hypot(x0 + i * dx + X[n] - hand.x, j * dy - hand.y) / R);
        if (v > heat[n]) heat[n] = v;
      }
  }

  function press(x, y) {
    rings.push({ x, y, t: time });
    if (rings.length > 4) rings.shift();
    const dx = W * (1 + 2 * OVER) / cols, dy = H * 0.86 / rows, R = 170;
    for (let i = 0; i < cols; i++) for (let j = 1; j < rows; j++) {
      const n = i * rows + j, hx = -OVER * W + (i + 0.5) * dx + X[n] - x, hy = j * dy - y, q = Math.hypot(hx, hy) / R;
      if (q < 1) { VX[n] += hx / R * (1 - q) * 520; VZ[n] += (1 - q) * 3.4; }
    }
  }

  // ------------------------------------------------------------------ a frame

  const ease = (k, dt) => 1 - Math.exp(-dt * k);

  function advance(dt) {
    time += dt;
    const on = hand.on && time - hand.at < REST;
    hand.weight += ((on ? 1 : 0) - hand.weight) * ease(on ? 7 : 2.4, dt);
    const vx = (hand.x - hand.px) / Math.max(dt, 0.004), vy = (hand.y - hand.py) / Math.max(dt, 0.004);
    hand.vx += (Math.max(-900, Math.min(900, vx)) - hand.vx) * ease(14, dt); hand.vy = vy;
    hand.px = hand.x; hand.py = hand.y;
    owed = Math.min(owed + dt, STEP * 4);
    while (owed >= STEP) { step(time); owed -= STEP; }
    warm(dt);
    place(ease(on ? 2.6 : 0.7, dt));
    if (time > nextLeave) {
      const i = Math.floor(cols * (0.18 + 0.64 * Math.random())), j = Math.floor(rows * (0.72 + 0.2 * Math.random()));
      leaving.push({ id: i * rows + j, t: time });
      if (leaving.length > 3) leaving.shift();
      nextLeave = time + LEAVE * (0.8 + 0.5 * Math.random());
    }
    while (leaving.length && time - leaving[0].t > GONE) leaving.shift();
    while (rings.length && time - rings[0].t > 3.2) rings.shift();
  }

  // Where the light is: its own slow round, or behind the pointer.
  function place(k) {
    const x = W * (0.60 + 0.16 * Math.sin(time * 0.083 + 5.2)), y = H * (0.40 + 0.12 * Math.sin(time * 0.061 + 4.4)), w = hand.weight;
    lampX += (x + (hand.x - x) * w * 0.85 - lampX) * k; lampY += (y + (hand.y - y) * w * 0.85 - lampY) * k;
  }

  function draw() {
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniform4f(where.size, W, H, ratio, unit);
    gl.uniform3f(where.lamp, lampX, lampY, Math.min(W, H * 0.8) * 0.62);
    gl.uniform1f(where.time, time);
    const q = new Float32Array(16), far = Math.hypot(W, H);
    rings.forEach((r, k) => { const a = time - r.t, rho = 40 + a * 430 + a * a * 40; q.set([r.x, r.y, rho, Math.max(0, 1 - rho / far) * Math.min(1, a * 9)], k * 4); });
    gl.uniform4fv(where.rings, q);
    const o = new Float32Array(9).fill(-9);
    leaving.forEach((l, k) => o.set([l.id, time - l.t, 0], k * 3));
    gl.uniform3fv(where.gone, o);

    const bind = (b) => { gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.vertexAttribPointer(where.at, 4, gl.FLOAT, false, 20, 0); gl.vertexAttribPointer(where.id, 1, gl.FLOAT, false, 20, 16); };
    gl.uniform1f(where.back, 1); bind(buffers.back);
    gl.disableVertexAttribArray(where.moved); gl.vertexAttrib4f(where.moved, 0, 0, 0, 0);
    gl.drawArrays(gl.POINTS, 0, backCount);

    for (let i = 0, n = 0, k = 0; i < cols; i++) {
      const l = i ? -rows : 0, r = i < cols - 1 ? rows : 0;
      for (let j = 0; j < rows; j++, n++) { sent[k++] = X[n]; sent[k++] = Z[n]; sent[k++] = (Z[n + r] - Z[n + l]) * 3 + (X[n + r] - X[n + l]) * 0.05; sent[k++] = heat[n]; }
    }
    gl.uniform1f(where.back, 0); bind(buffers.front);
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers.moved); gl.bufferSubData(gl.ARRAY_BUFFER, 0, sent);
    gl.enableVertexAttribArray(where.moved); gl.vertexAttribPointer(where.moved, 4, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.POINTS, 0, count);
    for (const l of leaving) gl.drawArrays(gl.POINTS, l.id, 1);   // over the others
  }

  // The composed frame: the first one, and the only one under reduced motion. The strands need a few
  // hundred steps to hang as they should: done in slices, so that the form answers meanwhile.
  async function compose() {
    settling = true; composed = 0;
    for (const a of [X, Z, VX, VZ, heat]) a.fill(0);
    time = STILL; place(1); rings.length = leaving.length = 0;
    for (let k = 260; k > 0;) {
      const from = performance.now();
      for (const end = Math.max(0, k - 32); k > end; k--) step(time - k * STEP);
      composed = Math.max(composed, performance.now() - from);
      if (!calm.matches) await new Promise((r) => setTimeout(r));
    }
    leave();
    settling = false;
    draw();
  }

  // Three on their way out, in the composed frame.
  function leave() {
    leaving.length = 0;
    for (const [u, v, a] of [[0.34, 0.90, 4.1], [0.61, 0.86, 3.3], [0.70, 0.93, 1.6]]) leaving.push({ id: Math.floor(cols * u) * rows + Math.floor(rows * v), t: time - a });
  }

  // ------------------------------------------------------------------ when it runs

  const calm = matchMedia("(prefers-reduced-motion: reduce)"), dark = matchMedia("(prefers-color-scheme: dark)");
  let frame = 0, last = 0, seen = true, lost = false;
  let settling = false, composed = 0;   // composed: the longest slice, in milliseconds
 
  const spent = [];                   // the last 240 frame times, for tools/product/signin.cjs

  function loop(now) {
    frame = requestAnimationFrame(loop);
    const dt = Math.min((now - last) / 1000, 0.05); last = now;
    const from = performance.now();
    advance(dt); draw();
    spent.push(performance.now() - from); if (spent.length > 240) spent.shift();
  }
  function run() {
    const on = !lost && !settling && W > 0 && seen && !document.hidden && !calm.matches;
    if (on && !frame) { last = performance.now(); frame = requestAnimationFrame(loop); }
    if (!on && frame) { cancelAnimationFrame(frame); frame = 0; }
  }
  // The size changed, or the half has just appeared.
  function again() {
    if (lost || settling) return;
    const first = !cols;
    if (fit()) { if (first) { compose().then(show); return; } if (calm.matches) leave(); draw(); }
    run();
  }
  function show() { canvas.classList.add("is-on"); fit(); draw(); run(); }

  function point(e) {
    const b = room.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
    if (!hand.on) { hand.px = x; hand.py = y; hand.vx = 0; }
    hand.x = x; hand.y = y; hand.at = time;
    return [x, y];
  }

  function start() {
    build(); colours();
    room.append(canvas);
    new ResizeObserver(again).observe(room);
    new IntersectionObserver((e) => { seen = e[e.length - 1].isIntersecting; run(); }).observe(room);
    document.addEventListener("visibilitychange", run);
    calm.addEventListener("change", () => { hand.on = false; rings.length = 0; if (W && calm.matches && !settling) compose(); run(); });
    const theme = () => { colours(); if (W && !frame && !settling) draw(); };
    dark.addEventListener("change", theme);
    new MutationObserver(theme).observe(document.documentElement, { attributeFilter: ["data-theme"] });
    room.addEventListener("pointermove", (e) => { if (e.pointerType === "touch" && !e.pressure) return; point(e); hand.on = true; }, { passive: true });
    room.addEventListener("pointerleave", () => { hand.on = false; });
    room.addEventListener("pointercancel", () => { hand.on = false; });
    room.addEventListener("pointerdown", (e) => { if (!calm.matches && !settling && W) press(...point(e)); }, { passive: true });
    room.addEventListener("mousedown", (e) => e.preventDefault());   // the cursor stays in the form
    canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); lost = true; canvas.classList.remove("is-on"); run(); });
    canvas.addEventListener("webglcontextrestored", () => { lost = false; build(); colours(); W = 0; again(); canvas.classList.add("is-on"); });
    room.veil = { spent, composed: () => composed, marks: () => count + backCount };
    run();
  }

  // The marks are drawn with the page's own mono: wait for it, not for ever.
  Promise.race([document.fonts.load('500 40px "Commit Mono"', CHARS), new Promise((r) => setTimeout(r, 1500))]).then(start, start);
})();
