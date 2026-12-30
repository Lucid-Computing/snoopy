// Snoopy, the product pages: how the application moves and answers. The rules that need no script
// are in juice.css; this file holds the pieces that do, and wires those of the shell. The
// pieces, and what each is for:
//
//   Juice.still()                 true: nothing may move (reduced motion, a hidden tab). Every piece
//                                 asks it by itself and then does nothing, so a page need not
//   Juice.light(el, o)            the pass of light: a front of small squares and cipher crosses el
//   Juice.settle(el, o)           a word or a figure comes out of cipher marks, from left to right
//   Juice.draw(el, o)             an icon draws itself; a seal mark closes on its square
//   Juice.arrive(list, o)         things that belong together arrive in a short stagger
//   Juice.enter(el)               a new item takes its place in its list, the others make room
//   Juice.leave(el)               a thing goes: a promise, after which the caller removes it
//   Juice.flash(el, tone)         this is what changed
//   Juice.tick(el)                a counter, or a word of state, has another value
//   Juice.slide(from, to)         the mark of what is chosen goes from one item to the next
//   Juice.refuse(el), press(el)   no; and: heard
//   Juice.progress(was, row)      a run in a table goes on to its next stage
//   Juice.result(row, o)          a run in a table ended
//   Juice.moment(el, o)           a big moment: the light, and what it wakes as it passes
//   Juice.once(name)              true the first time only, and never at a reload or at Back
//   Juice.changes(old, now)       what is new and what differs between two drawings of one part
//
// All of them are safe on nothing (null), end by themselves, never move the layout, the scroll or
// the focus, and leave the document as they found it: what they draw lies over the page, in the
// body or in the open dialog, and goes when it is over. Positions are given with Element.animate:
// no style attribute is written.
//
// After flow.js replaced something, "product:updated" carries what, in event.detail:
//   why      "refresh" (the page looked again), "form" (an act was sent), "ended" (a run ended)
//   pairs    [old, now] for each part that was replaced, <main> included
//   action   the address the form was sent to; moved: the answer is another page
//   take(el) "this part is mine": the kit then leaves it alone
// What nobody takes gets the plain answer: new items enter, what differs flashes.
(function (root) {
  "use strict";

  // ------------------------------------------------------------------ decisions

  const PITCH = 9; // the lattice of the texture (tools/product/texture.py): every light keeps to it
  const CIPHER = "#&@*=/<>?!;:^~{}"; // no digit and no letter: never a value that could be true

  // A stable number from 0 to 1 for a cell.
  function hash(i, j, s = 0) {
    let h = (Math.imul(i, 374761393) + Math.imul(j, 668265263) + Math.imul(s, 1442695041)) | 0;
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }

  // How far the front of a light is at p of its time, 0 to 1, and the time at which it is there.
  const front = (p) => 1 - (1 - p) ** 1.7;
  const reaches = (d) => 1 - (1 - Math.min(1, Math.max(0, d))) ** (1 / 1.7);

  // How one page follows another: "new", "in" (deeper), "out" (back up), "next" and "prev" (the
  // tabs of one object), "same" (this page again: a filter, a version, a reload). tabs: the
  // addresses of the tabs of this page, in order. back: Back was pressed.
  function way(from, to, tabs = [], back = false) {
    if (!from) return "new";
    const [a, b] = [new URL(from), new URL(to)];
    if (a.origin !== b.origin) return "new";
    const full = (at) => at.pathname + at.search;
    if (full(a) === full(b)) return "same";
    const place = (at) => {
      const whole = tabs.indexOf(full(at));
      return whole >= 0 ? whole : tabs.findIndex((tab) => tab.split("?")[0] === at.pathname);
    };
    const [i, j] = [place(a), place(b)];
    if (i >= 0 && j >= 0 && i !== j) return j > i ? "next" : "prev";
    if (a.pathname === b.pathname) return "same";
    if (back) return "out";
    const under = (up, down) => up.pathname !== "/" && down.pathname.startsWith(`${up.pathname}/`);
    if (under(a, b)) return "in";
    return under(b, a) ? "out" : "new";
  }

  root.JuiceParts = { hash, front, reaches, way, CIPHER };
  if (typeof document === "undefined") return;

  // ------------------------------------------------------------------ the one guard

  const html = document.documentElement;
  const calm = root.matchMedia ? root.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  const able = typeof Element.prototype.animate === "function";
  const still = () => !able || calm.matches || document.hidden;

  // ------------------------------------------------------------------ small tools

  const words = getComputedStyle(html);
  const token = (name) => words.getPropertyValue(name).trim();
  const SEAT = token("--seat") || "ease-out"; // lands, and sits down
  const SNAP = token("--snap") || "ease-out"; // a small thing that clicks
  const GLIDE = token("--ease") || "ease-out";
  const OFF = token("--ease-off") || "ease-in";
  const STEP = 30; // between two things that arrive together
  const list = (what) => (!what ? [] : what instanceof Element ? [what] : [...what]);
  const colour = (el, name) => getComputedStyle(el).getPropertyValue(name).trim();
  const seen = (box) => box.width > 0 && box.height > 0 && box.bottom > 0 && box.top < root.innerHeight;

  // An animation that ends, whatever ends it: the page never waits for one that was cancelled.
  function play(el, frames, time) {
    if (!el || still()) return Promise.resolve();
    return el.animate(frames, { duration: 240, easing: GLIDE, fill: "backwards", ...time }).finished.catch(() => {});
  }

  // It comes from there to what it is at rest: a thing that is half there at rest (the half of a seal
  // mark that has not signed, a control that is off) is never shown whole on the way.
  const comes = (el, start, time) => play(el, [{ offset: 0, ...start }], time);

  // Where what is drawn over the page lies: in the open dialog, else in the body. It scrolls with it.
  function over(el, box, name) {
    const dialog = el.closest("dialog[open]");
    const at = dialog ? dialog.getBoundingClientRect() : { left: -root.scrollX, top: -root.scrollY };
    const canvas = document.createElement("canvas");
    const ratio = Math.min(2, root.devicePixelRatio || 1);
    canvas.className = `juice-over ${name}`;
    canvas.setAttribute("aria-hidden", "true");
    canvas.width = Math.ceil(box.width * ratio);
    canvas.height = Math.ceil(box.height * ratio);
    (dialog || document.body).append(canvas);
    // from there to there: with one value alone it would start where the page puts it, for one frame
    const px = (value) => [`${value}px`, `${value}px`];
    const [dx, dy] = dialog ? [dialog.scrollLeft - dialog.clientLeft, dialog.scrollTop - dialog.clientTop] : [0, 0];
    canvas.animate(
      { left: px(box.left - at.left + dx), top: px(box.top - at.top + dy), width: px(box.width), height: px(box.height) },
      { duration: 1, fill: "both" },
    );
    const ink = canvas.getContext("2d");
    ink.scale(ratio, ratio);
    return { canvas, ink };
  }

  // Draws until paint says it is over (false), once a frame, and stops when the tab is hidden.
  function frames(canvas, paint) {
    return new Promise((done) => {
      const start = performance.now();
      const frame = (now) => {
        if (still() || !canvas.isConnected || paint(Math.max(0, now - start)) === false) {
          canvas.remove();
          done();
          return;
        }
        requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    });
  }

  // Light on a dark ground, ink on a light one: a colour is added to what it crosses or laid under
  // it, so the words it passes stay as they are.
  function bright(value) {
    const m = /^#(..)(..)(..)$/.exec(value);
    return m ? 0.3 * parseInt(m[1], 16) + 0.59 * parseInt(m[2], 16) + 0.11 * parseInt(m[3], 16) > 120 : false;
  }

  // ------------------------------------------------------------------ the pass of light

  // from: "left" (default), "right", "top", "corner" (where the texture is), an event, an element,
  // or [x, y] in the window. tone: a colour token without its dashes. ms: until the front is out.
  // strength: 0 to 1. The front leaves nothing behind. As it is, for something big; for a small thing
  // or a press: { ...Juice.SHORT }.
  const SHORT = { ms: 620, strength: 0.7, band: 150 };
  function light(el, o = {}) {
    if (!el || still()) return Promise.resolve();
    const whole = el.getBoundingClientRect();
    if (!seen(whole)) return Promise.resolve();
    const { from = "left", tone = "blue", ms = 860, strength = 0.9, band = 220 } = o;
    // only what is in the window is drawn
    const top = Math.max(whole.top, 0);
    const box = { left: whole.left, top, width: whole.width, height: Math.min(whole.bottom, root.innerHeight) - top };
    const ink = colour(el, `--${tone}`) || tone;
    const adds = bright(ink);
    const { canvas, ink: pen } = over(el, box, adds ? "juice-adds" : "juice-inks");
    const [w, h] = [box.width, box.height];
    const [ox, oy] = origin(from, box, whole);
    const far = Math.max(...[[0, 0], [w, 0], [0, h], [w, h]].map(([x, y]) => Math.hypot(x - ox, y - oy)));
    const reach = Math.min(band, far * 0.6 + 40);
    // the cells of the texture are counted from the top right corner, inside the edge of the block
    const edge = el.clientLeft || 0;
    const right = w - edge;
    const up = whole.top + (el.clientTop || 0) - box.top;
    const cells = [];
    for (let x = right - PITCH / 2, i = 0; x > edge; x -= PITCH, i += 1) {
      for (let y = up + PITCH / 2, j = 0; y < h - edge; y += PITCH, j += 1) {
        if (y < 0 || hash(i, j, 1) > 0.62) continue;
        cells.push({ x, y, d: Math.hypot(x - ox, y - oy) + (hash(i, j, 2) - 0.5) * 46, r: hash(i, j, 3), i, j });
      }
    }
    const round = Math.min(parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0, h / 2);
    pen.beginPath();
    pen.roundRect(edge, up - (el.clientTop || 0) + edge, w - 2 * edge, whole.height - 2 * edge, Math.max(0, round - edge));
    pen.clip();
    pen.fillStyle = ink;
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    pen.font = `500 9px ${token("--mono") || "monospace"}`;
    return frames(canvas, (at) => {
      const p = at / ms;
      if (p >= 1) return false;
      const r = front(p) * (far + reach);
      pen.clearRect(0, 0, w, h);
      for (const c of cells) {
        const behind = r - c.d;
        if (behind < 0 || behind > reach) continue;
        const a = behind < 20 ? behind / 20 : 1 - (behind - 20) / (reach - 20);
        const size = Math.round(1.5 + 4.5 * a * (0.55 + 0.45 * c.r));
        pen.globalAlpha = strength * a * (0.35 + 0.65 * c.r);
        if (a > 0.55 && c.r > 0.74) {
          pen.fillText(CIPHER[Math.floor(hash(c.i, c.j, Math.floor(at / 55)) * CIPHER.length)], c.x, c.y);
        } else pen.fillRect(c.x - size / 2, c.y - size / 2, size, size);
      }
      return true;
    });
  }

  function origin(from, box, whole) {
    const [w, h] = [box.width, box.height];
    if (Array.isArray(from)) return [from[0] - box.left, from[1] - box.top];
    if (from instanceof Element) {
      const at = from.getBoundingClientRect();
      return [at.left + at.width / 2 - box.left, at.top + at.height / 2 - box.top];
    }
    if (from && typeof from === "object" && "clientX" in from) return [from.clientX - box.left, from.clientY - box.top];
    if (from === "right") return [w + 40, h / 2];
    if (from === "top") return [w / 2, -40];
    if (from === "corner") return [w, whole.top - box.top];
    return [-Math.max(40, h * 0.4), h / 2];
  }

  // ------------------------------------------------------------------ out of the cipher

  // el holds one line of text. The text itself is never touched: it is uncovered from left to right,
  // and where it is not yet, marks stand in for its characters. A text of several lines fades in.
  // delay, stride (ms from one character to the next), beat (ms a mark stays), tone: the colour of
  // the marks. A value that left the box comes out of amber ones, everything else out of cobalt.
  const released = (el) => {
    const place = el.matches(".fig-v, .run-v, .val > b") && el.closest(".figc, .val, tr");
    return Boolean(place && place.querySelector(".hd:not(.hd-no)"));
  };
  function settle(el, o = {}) {
    if (!el || still()) return Promise.resolve();
    const { delay = 0, tone = released(el) ? "amber" : "blue" } = o;
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    const chars = [];
    for (let node; (node = walk.nextNode()); ) {
      for (let i = 0; i < node.length; i += 1) {
        range.setStart(node, i);
        range.setEnd(node, i + 1);
        const at = range.getBoundingClientRect();
        if (at.width) chars.push({ at, blank: /\s/.test(node.data[i]) });
      }
    }
    if (!chars.length || !seen(el.getBoundingClientRect())) return Promise.resolve();
    const own = el.getBoundingClientRect();
    if (chars.length > 90 || chars.some((c) => Math.abs(c.at.top - chars[0].at.top) > 2)) return comes(el, { opacity: 0 }, { delay, duration: 320 });
    const stride = o.stride || Math.min(46, Math.max(12, 420 / chars.length));
    const beat = o.beat || 52; // one mark
    const plain = (i) => delay + 40 + i * stride + 3 * beat;
    const last = plain(chars.length - 1);
    // the text is uncovered a character at a time
    const cover = (x) => `inset(-0.3em ${(own.right - x).toFixed(1)}px -0.3em -0.3em)`;
    const uncovers = el.animate(
      [
        { clipPath: cover(own.left - 8), offset: 0, easing: "steps(1, end)" },
        ...chars.map((c, i) => ({ clipPath: cover(c.at.right + (i === chars.length - 1 ? 40 : 0.5)), offset: Math.min(1, plain(i) / last), easing: "steps(1, end)" })),
      ],
      { duration: last, fill: "backwards" },
    );
    const line = chars[0].at;
    const box = { left: own.left - 4, top: line.top, width: chars.at(-1).at.right - own.left + 12, height: line.height };
    const look = getComputedStyle(el);
    const { canvas, ink: pen } = over(el, box, "juice-text");
    const size = parseFloat(look.fontSize);
    pen.font = `${look.fontWeight} ${size * 0.82}px ${token("--mono")}`;
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    pen.fillStyle = colour(el, `--${tone}`) || look.color;
    const seed = chars.length + Math.round(own.left);
    const dot = Math.max(2, Math.round(size / 7));
    return frames(canvas, () => {
      // one clock for both: a mark goes in the frame in which its character comes
      const at = Number(uncovers.currentTime) || 0;
      if (at >= last || uncovers.playState !== "running") return uncovers.pending;
      pen.clearRect(0, 0, box.width, box.height);
      chars.forEach((c, i) => {
        const age = at - delay - i * stride;
        if (c.blank || age < 0 || at >= plain(i)) return;
        const x = c.at.left + c.at.width / 2 - box.left;
        const y = box.height / 2;
        const turn = Math.floor((age - 40) / beat);
        pen.globalAlpha = turn < 0 ? 0.6 : 0.95;
        if (turn < 0) pen.fillRect(x - dot / 2, y - dot / 2, dot, dot);
        else pen.fillText(CIPHER[Math.floor(hash(i, turn, seed) * CIPHER.length)], x, y + size * 0.04, c.at.width * 1.3);
      });
      return true;
    });
  }

  // ------------------------------------------------------------------ marks

  // An icon is drawn along its strokes. A seal mark (who has signed) closes: its two halves come
  // together, then the square they hold. A plain element comes up to its size.
  function draw(el, o = {}) {
    if (!el || still()) return Promise.resolve();
    const { delay = 0, ms = 460 } = o;
    if (el.matches(".sealmark, .mark")) {
      const [one, two, square] = el.children;
      const far = o.far || 4;
      comes(one, { transform: `translate(${-far}px, ${-far}px)`, opacity: 0 }, { delay, duration: ms, easing: SEAT });
      comes(two, { transform: `translate(${far}px, ${far}px)`, opacity: 0 }, { delay, duration: ms, easing: SEAT });
      return play(square, { transform: ["scale(0)", "none"], transformOrigin: ["12px 12px", "12px 12px"] }, { delay: delay + ms * 0.45, duration: ms, easing: SNAP });
    }
    if (el.matches("svg")) return play(el, { strokeDasharray: ["64 64", "64 64"], strokeDashoffset: ["64", "0"] }, { delay, duration: ms, easing: "cubic-bezier(.5, 0, .2, 1)" });
    return comes(el, { transform: "scale(.5)", opacity: 0 }, { delay, duration: 340, easing: SNAP });
  }

  // ------------------------------------------------------------------ things and lists

  // y, x: where they come from, in px. step: ms between two. After the eighth they come together.
  function arrive(what, o = {}) {
    const { x = 0, y = 8, step = STEP, delay = 0, ms = 300 } = o;
    return Promise.all(
      list(what).map((el, i) =>
        comes(el, { opacity: 0, transform: `translate(${x}px, ${y}px)` }, { delay: delay + Math.min(i, 8) * step, duration: ms }),
      ),
    );
  }

  function enter(el) {
    if (!el || still()) return Promise.resolve();
    const height = el.getBoundingClientRect().height;
    let after = el.nextElementSibling;
    for (let n = 0; after && n < 30; n += 1, after = after.nextElementSibling) {
      play(after, { transform: [`translateY(${-height}px)`, "none"] }, { duration: 380, easing: SEAT });
    }
    flash(el, "wash");
    return comes(el, { opacity: 0, transform: "translateY(-10px)" }, { duration: 380, easing: SEAT });
  }

  // It can no longer be reached while it goes. The caller removes it.
  function leave(el, o = {}) {
    if (!el || still()) return Promise.resolve();
    el.inert = true;
    const { x = 0, y = -4 } = o;
    return play(el, [{ offset: 1, opacity: 0, transform: `translate(${x}px, ${y}px) scale(.985)` }], { duration: 130, easing: OFF, fill: "both" });
  }

  // tone "text" (default): the words come in cobalt and go back to their ink. "wash": the ground
  // does, for a row or a block. The words of what leaves the box keep their amber.
  function flash(el, tone = "text") {
    if (!el || still()) return Promise.resolve();
    if (tone === "wash") return play(el, { backgroundColor: [colour(el, "--blue-wash"), getComputedStyle(el).backgroundColor] }, { duration: 1400, easing: "cubic-bezier(.5, 0, .6, 1)" });
    if (el.closest(".out, .leaving")) return Promise.resolve();
    return play(el, { color: [colour(el, "--blue-ink"), getComputedStyle(el).color] }, { duration: 1200, easing: "cubic-bezier(.6, 0, .4, 1)" });
  }

  function tick(el) {
    if (!el || still()) return Promise.resolve();
    // a sign has a ground: it clicks. A word comes up from its line.
    if (getComputedStyle(el).backgroundColor !== "rgba(0, 0, 0, 0)") return play(el, { transform: [`scale(${el.offsetWidth > 40 ? 0.86 : 0.55})`, "none"] }, { duration: 380, easing: SNAP });
    flash(el);
    return comes(el, { transform: "translateY(.5em)", opacity: 0 }, { duration: 300, easing: SEAT });
  }

  // from and to: two items of one list, the one that was chosen and the one that is. to carries its
  // look already: a copy of its ground goes under the words, from the one to the other. under: the
  // ground lies in the list itself, below the words of every item it passes (a row of small items).
  function slide(from, to, { under = false } = {}) {
    if (!from || !to || from === to || still()) return Promise.resolve();
    const [a, b] = [from.getBoundingClientRect(), to.getBoundingClientRect()];
    if (!seen(b) || !a.width) return Promise.resolve();
    const look = getComputedStyle(to);
    const host = under ? to.parentElement : to;
    const ground = document.createElement("i");
    ground.className = under ? "juice-ground is-under" : "juice-ground";
    ground.setAttribute("aria-hidden", "true");
    host.classList.add("juice-host");
    host.append(ground);
    const g = ground.getBoundingClientRect();
    const move = under ? [`translate(${a.left - g.left}px, ${a.top - g.top}px)`, `translate(${b.left - g.left}px, ${b.top - g.top}px)`] : [`translate(${a.left - b.left}px, ${a.top - b.top}px)`, "none"];
    ground.animate({ backgroundColor: [look.backgroundColor, look.backgroundColor], borderColor: [look.borderTopColor, look.borderTopColor], borderRadius: [look.borderTopLeftRadius, look.borderTopLeftRadius] }, { duration: 1, fill: "both" });
    to.animate({ backgroundColor: ["transparent", "transparent"], borderColor: ["transparent", "transparent"] }, { duration: 300 });
    return play(ground, { transform: move, width: [`${a.width}px`, `${b.width}px`], height: [`${a.height}px`, `${b.height}px`] }, { duration: 300, easing: SEAT }).then(() => {
      ground.remove();
      if (!host.querySelector(":scope > .juice-ground")) host.classList.remove("juice-host");
      if (!host.classList.length) host.removeAttribute("class");
    });
  }

  const refuse = (el) => play(el, { transform: ["none", "translateX(-5px)", "translateX(4px)", "translateX(-2px)", "none"] }, { duration: 260, easing: "ease-out" });
  const press = (el) => play(el, { transform: ["none", "translateY(1px) scale(.975)", "none"] }, { duration: 220, easing: "ease-out" });

  // ------------------------------------------------------------------ a run in a table

  // Home, Runs and the runs of a plan show a run as a row (_runrow.html): it moves the same way in all.
  // A stage that is over fills its bar.
  function progress(was, row) {
    const [had, bars] = [[...was.querySelectorAll(".prog > i")], [...row.querySelectorAll(".prog > i")]];
    const at = Math.max(0, had.findIndex((one) => one.matches(".is-now")));
    bars.forEach((bar, i) => {
      if (bar.matches(".is-done") && had[i] && !had[i].matches(".is-done")) play(bar, { transform: ["scaleX(0)", "none"], transformOrigin: ["0 50%", "0 50%"] }, { duration: 360, delay: Math.max(0, i - at) * 90 });
    });
    const [before, said] = [was, row].map((one) => one.querySelector(".runs-said"));
    if (said && before && said.textContent !== before.textContent) comes(said, { opacity: 0, transform: "translateY(5px)" }, { duration: 300, easing: SEAT });
  }

  // It ended: its state is drawn, and its values come out, or why there are none. wash: false when a
  // light says it already. values: false when they are on their way by themselves. delay: before them.
  function result(row, o = {}) {
    const { wash = true, values = true, delay = 80 } = o;
    if (wash) flash(row, "wash");
    const pill = row.querySelector(".runs-c-state .pill");
    tick(pill);
    if (pill) draw(pill.querySelector(".ico"), { delay: 60, ms: 480 });
    if (values) {
      row.querySelectorAll(".val").forEach((value, i) => {
        settle(value.querySelector("b"), { delay: delay + i * 90 });
        comes(value.querySelector(".out"), { opacity: 0 }, { delay: delay + i * 90, duration: 260 });
      });
    }
    comes(row.querySelector(".runs-said"), { opacity: 0, transform: "translateY(5px)" }, { delay, duration: 300 });
  }

  // ------------------------------------------------------------------ a big moment

  // el is lit once, and what stands in it wakes as the front gets there: settle, draw, tick, arrive
  // are selectors in el (or elements). tone "red" for what failed: shorter, and nothing settles.
  function moment(el, o = {}) {
    if (!el || still()) return Promise.resolve();
    const { from = "left", tone = "blue", ms = tone === "red" ? SHORT.ms : 960 } = o;
    const box = el.getBoundingClientRect();
    const [ox, oy] = origin(from, box, box);
    const far = Math.max(...[[0, 0], [box.width, 0], [0, box.height], [box.width, box.height]].map(([x, y]) => Math.hypot(x - ox, y - oy))) + 240;
    const inside = (what) => (typeof what === "string" ? [...el.querySelectorAll(what)] : list(what));
    const when = (one) => {
      const at = one.getBoundingClientRect();
      return reaches(Math.hypot(at.left - box.left - ox, at.top + at.height / 2 - box.top - oy) / far) * ms;
    };
    const all = [light(el, { from, tone, ms, strength: o.strength || 1, band: 240 })];
    for (const one of inside(o.settle)) all.push(settle(one, { delay: when(one) }));
    for (const one of inside(o.draw)) all.push(draw(one, { delay: when(one), ms: 620 }));
    for (const one of inside(o.arrive)) all.push(comes(one, { opacity: 0, transform: "translateY(6px)" }, { delay: when(one), duration: 320 }));
    return Promise.all(all);
  }

  // A page that was opened by a link or a form is fresh; one that was loaded again, or that Back
  // brought, is not. What was played is kept in the step of the history.
  const opened = (performance.getEntriesByType && performance.getEntriesByType("navigation")[0]) || { type: "navigate" };
  let fresh = opened.type === "navigate";
  function once(name) {
    const played = (history.state && history.state.played) || [];
    if (!fresh || played.includes(name)) return false;
    history.replaceState({ ...history.state, played: [...played, name] }, "");
    return true;
  }

  // ------------------------------------------------------------------ what changed

  const ITEM = "li, tr, article, .row, .thread, .comment, .entry";
  const named = (el) => {
    if (el.id || el.dataset.key) return el.id || el.dataset.key;
    if (el.matches(".comment, .act")) return el.textContent.trim(); // no name of its own, and it never changes
    const link = el.querySelector("a[href]");
    return (link && link.getAttribute("href")) || "";
  };
  const said = (el) => [...el.childNodes].filter((node) => node.nodeType === 3).map((node) => node.data.trim()).join("");
  const telling = (el) => [el, ...el.querySelectorAll("*")].filter((one) => said(one) && !one.closest("time, script, title, textarea, [hidden]"));

  // added: the items whose name (their id, data-key, or where they lead) was not there. changed: the
  // elements whose own words are new, compared with the same item before.
  function changes(old, now) {
    const were = new Map([...old.querySelectorAll(ITEM)].filter(named).map((el) => [named(el), el]));
    const news = [...now.querySelectorAll(ITEM)].filter((el) => named(el) && !were.has(named(el)));
    const added = news.filter((el) => !news.some((other) => other !== el && other.contains(el)));
    const texts = new Map();
    const before = (el) => {
      let item = el.closest(ITEM);
      while (item && now.contains(item) && !named(item)) item = item.parentElement.closest(ITEM);
      const was = (item && now.contains(item) && were.get(named(item))) || old;
      if (!texts.has(was)) texts.set(was, new Set(telling(was).map(said)));
      return texts.get(was);
    };
    const changed = telling(now).filter((el) => !added.some((item) => item.contains(el)) && !before(el).has(said(el)));
    return { added, changed };
  }

  // The plain answer to a part that was replaced.
  function answer(old, now, taken) {
    const free = (el) => !taken.some((mine) => mine.contains(el));
    if (!free(now)) return;
    const { added, changed } = changes(old, now);
    for (const el of added.filter(free).slice(0, 6)) enter(el);
    for (const el of changed.filter(free).slice(0, 12)) {
      if (el.closest(".message, .btn, .menu, dialog")) continue; // these have their own way to come
      if (el.closest("h1, .nav-item, .pill, .tab")) tick(el.closest(".pill, .nav-count") || el);
      else flash(el);
    }
  }

  document.addEventListener("product:updated", (event) => {
    const what = event.detail;
    if (!what || !what.pairs) return;
    const taken = [];
    what.take = (el) => el && taken.push(el);
    fresh = true; // whatever comes now comes while someone watches
    if (what.moved) came("in");
    // after the listeners of the pages, before the next picture
    queueMicrotask(() => {
      if (still() || what.moved) return;
      for (const [old, now] of what.pairs) answer(old, now, taken);
    });
  });

  // ------------------------------------------------------------------ a page arrives

  // juice.css reads data-came on <html> and brings the blocks in. It goes when they are there, so
  // that what flow.js puts in later does not arrive a second time.
  let landed = 0;
  function came(how) {
    if (still()) return;
    html.dataset.came = how;
    clearTimeout(landed);
    landed = setTimeout(() => delete html.dataset.came, 1100);
  }

  // What is chosen in the sidebar, the tabs, a filter and the sources of a new run, from page to page:
  // the page that leaves says which items it had chosen, the next one finds them among its own, and
  // only the ground goes from the one to the other. The words and the signs stay where they are.
  const LISTS = { page: [".side .nav-item", true], tab: [".tabs .tab", true], part: [".seg .seg-item", true], source: [".newrun-sources .newrun-source", false] };
  const KEPT = "snoopy.chosen";
  function leaves() {
    const had = {};
    for (const [name, [items]] of Object.entries(LISTS)) {
      const one = document.querySelector(`${items}[aria-current]`);
      if (one && one.getAttribute("href")) had[name] = one.getAttribute("href");
    }
    try { sessionStorage.setItem(KEPT, JSON.stringify(had)); } catch (_) { /* nothing is kept: the mark is simply there */ }
  }
  function carried() {
    let had = {};
    try { had = JSON.parse(sessionStorage.getItem(KEPT) || "{}") || {}; } catch (_) { return; }
    for (const [name, [items, under]] of Object.entries(LISTS)) {
      const to = document.querySelector(`${items}[aria-current]`);
      if (!to || !had[name]) continue;
      const from = [...document.querySelectorAll(items)].find((one) => one.getAttribute("href") === had[name]);
      if (from && from.parentElement && to.parentElement) slide(from, to, { under });
    }
  }
  root.addEventListener("pagehide", leaves);

  function arrived() {
    const act = root.navigation && root.navigation.activation;
    const before = act ? act.from && act.from.url : document.referrer;
    const back = Boolean(act && act.navigationType === "traverse" && act.from && act.from.index > act.entry.index);
    const tabs = [...document.querySelectorAll(".tabs .tab[href]")].map((tab) => {
      const at = new URL(tab.href);
      return at.pathname + at.search;
    });
    const how = opened.type === "reload" ? "same" : way(before, location.href, tabs, back);
    // the page is on the screen already (a browser that does not wait for this script): it stays
    if (performance.getEntriesByType && performance.getEntriesByType("paint").length) return;
    came(how);
    carried();
    if (how === "same" || how === "next" || how === "prev") return;
    const icon = document.querySelector(".side .nav-item[aria-current] > .ico");
    const was = before && new URL(before).pathname;
    const item = icon && new URL(icon.parentElement.href).pathname;
    if (icon && was && was !== item && !(item !== "/" && was.startsWith(`${item}/`))) draw(icon, { delay: 90, ms: 520 });
  }

  // ------------------------------------------------------------------ the shell

  // The theme turns: the new one comes out from where it was asked, and its edge is made of the
  // squares of the texture. The page is in the new theme from the first frame.
  function turn(button, change) {
    if (still() || typeof document.startViewTransition !== "function") {
      change();
      return;
    }
    const at = button.getBoundingClientRect();
    const [x, y] = [at.left + at.width / 2, at.top + at.height / 2];
    const far = Math.hypot(Math.max(x, root.innerWidth - x), Math.max(y, root.innerHeight - y)) + 220;
    html.dataset.turning = "";
    const view = document.startViewTransition(change);
    view.ready
      .then(() => html.animate({ "--turn-x": [`${x}px`, `${x}px`], "--turn-y": [`${y}px`, `${y}px`], "--turn-r": ["0px", `${far}px`] }, { duration: 620, easing: "cubic-bezier(.45, .05, .5, .95)", pseudoElement: "::view-transition-new(root)" }))
      .catch(() => {});
    view.finished.catch(() => {}).then(() => delete html.dataset.turning);
    const tickMark = button.querySelector(".menu-tick");
    view.updateCallbackDone.then(() => draw(tickMark)).catch(() => {});
  }

  // A dialog comes from what opened it.
  function opens(dialog, from) {
    if (!dialog || still()) return;
    const at = from && from.getBoundingClientRect();
    const to = dialog.getBoundingClientRect();
    const [x, y] = at && at.width ? [at.left + at.width / 2 - to.left - to.width / 2, at.top + at.height / 2 - to.top - to.height / 2].map((d) => Math.max(-90, Math.min(90, d * 0.16))) : [0, 14];
    play(dialog, { transform: [`translate(${x}px, ${y}px) scale(.955)`, "none"] }, { duration: 340, easing: SEAT });
    comes(dialog, { opacity: 0 }, { duration: 120 });
    arrive(dialog.querySelectorAll(".dialog-body > *, .dialog-body > form > *:not(.dialog-actions)"), { y: 6, delay: 20, step: 16, ms: 200 });
  }

  // The side panel. first: it was not open. When it goes, a copy goes: the page has let go of it.
  function shows(host, first) {
    if (!host || still()) return;
    if (first) {
      play(host, { transform: ["translateX(44px)", "none"] }, { duration: 360, easing: SEAT });
      comes(host, { opacity: 0 }, { duration: 110 });
    }
    arrive(host.querySelectorAll(".panel-head > div, .panel-content > *"), { x: 10, y: 0, delay: first ? 60 : 0, step: 24, ms: 260 });
  }

  function hides(host) {
    if (!host || host.hidden || still()) return;
    const copy = host.cloneNode(true);
    for (const el of [copy, ...copy.querySelectorAll("[id]")]) el.removeAttribute("id");
    copy.setAttribute("aria-hidden", "true");
    copy.inert = true;
    document.body.append(copy);
    copy.scrollTop = host.scrollTop;
    play(copy, { transform: ["none", "translateX(28px)"], opacity: [1, 0] }, { duration: 150, easing: OFF, fill: "both" }).then(() => copy.remove());
  }

  // Copied: the check is drawn, the word comes out of the cipher, and what was copied shows itself.
  function copied(button, source) {
    draw(button.querySelector(".ico.copy-done"), { ms: 320 });
    settle(button.querySelector(".copy-done:not(.ico)"), { stride: 12, beat: 34 });
    const row = button.closest(".digest-row");
    const from = source || (row && row.querySelector(".digest"));
    if (from && !from.hidden) for (const part of from.children.length ? from.children : [from]) flash(part);
    press(button);
  }

  // A button took other words: its width follows, and nobody beside it jumps.
  function widens(button, was) {
    const is = button.getBoundingClientRect().width;
    if (was && Math.abs(is - was) > 1) play(button, { width: [`${was}px`, `${is}px`] }, { duration: 180 });
  }

  // The keyboard gets what the pointer gets: Enter presses, and the ring closes on what it reaches.
  let keys = false;
  document.addEventListener("pointerdown", () => (keys = false), true);
  document.addEventListener("keydown", (event) => {
    keys = true;
    if (event.key !== "Enter" || event.repeat || !(event.target instanceof Element)) return;
    const what = event.target.closest(".btn:not(.obj-block), .btn-icon, .info, .tab, .seg-item, .nav-item, .picker > summary");
    if (what && !what.disabled) press(what);
  }, true);
  document.addEventListener("focusin", (event) => {
    const el = event.target;
    if (!keys || !(el instanceof Element) || !el.matches("a, button, summary, input, textarea, [tabindex='0']")) return;
    if (!el.matches(":focus-visible")) return;
    const ring = el.matches(".table-link") ? "::after" : undefined;
    const rest = parseFloat(getComputedStyle(el, ring).outlineOffset) || 0;
    if (still() || el.matches(".leads .obj-block:not(.btn)")) return;
    el.animate({ outlineOffset: [`${rest + 5}px`, `${rest}px`], outlineColor: ["transparent", colour(el, "--blue")] }, { duration: 170, easing: GLIDE, pseudoElement: ring });
  });

  // A disclosure the reader opens unfolds, and folds. One that an address opens is simply open: the
  // page then scrolls to what is in it.
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || !(event.target instanceof Element)) return;
    // a control on the line (copy) is not the line
    const line = !event.target.closest("a, button") && event.target.closest("summary");
    const fold = line && line.parentElement;
    if (fold instanceof HTMLDetailsElement && !fold.matches("[data-menu]") && !still()) {
      fold.dataset.fold = "";
      setTimeout(() => fold.removeAttribute("data-fold"), 420);
    }
    // a menu goes when something in it leads away: it does not stand under the page that comes
    const chosen = event.target.closest(".menu a.menu-item[href]:not([download])");
    if (chosen && !still() && !(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)) chosen.closest("details").open = false;
    const saves = event.target.closest("a[download], [data-print]");
    if (saves) play(saves.querySelector(".ico"), { transform: ["none", "translateY(3px)", "none"] }, { duration: 320, easing: SEAT });
  });

  // A page on its way: after a moment a light runs along the foot of the top bar, until the page
  // leaves. The browser says when one is asked, and when it is not coming.
  let going = 0;
  function here() {
    clearTimeout(going);
    delete html.dataset.going;
  }
  if (root.navigation && root.navigation.addEventListener) {
    root.navigation.addEventListener("navigate", (event) => {
      if (event.hashChange || event.downloadRequest !== null || event.destination.sameDocument) return;
      clearTimeout(going);
      going = setTimeout(() => {
        html.dataset.going = "";
        going = setTimeout(here, 12000);
      }, 160);
    });
    root.navigation.addEventListener("navigateerror", () => {
      here();
      back();
    });
  }

  // A form that leaves the page is sent once. (Those that stay are flow.js's.)
  const sent = new Map();
  root.addEventListener("submit", (event) => {
    const form = event.target;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement) || form.target || form.method === "dialog") return;
    if (sent.has(form)) {
      event.preventDefault();
      return;
    }
    const button = event.submitter || form.querySelector("button[type=submit], button:not([type])");
    sent.set(form, button);
    if (button) button.setAttribute("aria-busy", "true"); // not disabled: its value is still to be sent
    setTimeout(back, 12000);
  });
  function back() {
    for (const button of sent.values()) if (button) button.removeAttribute("aria-busy");
    sent.clear();
  }
  root.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    fresh = false;
    back();
    here();
  });

  // ------------------------------------------------------------------ the texture wakes

  // The squares in the corner of a header block answer the pointer that passes over them: they
  // grow, some turn to cipher, and they lie down again behind it. It stands for nothing and it is
  // not in reach of a click, as the veil of the sign-in page.
  let woken = null;
  document.addEventListener("pointermove", (event) => {
    if (event.pointerType === "touch" || !(event.target instanceof Element)) return;
    if (woken && woken.canvas.isConnected) {
      woken.at(event);
      return;
    }
    const block = event.target.closest(".has-tex");
    const tex = block && block.querySelector(":scope > .tex");
    if (!tex || still()) return;
    const box = tex.getBoundingClientRect();
    if (event.clientX < box.left || event.clientY < box.top || event.clientY > box.bottom) return;
    woken = wake(tex, box, event);
  }, { passive: true });

  function wake(tex, first, event) {
    const canvas = document.createElement("canvas");
    const ratio = Math.min(2, root.devicePixelRatio || 1);
    canvas.className = "juice-tex";
    canvas.width = Math.ceil(first.width * ratio);
    canvas.height = Math.ceil(first.height * ratio);
    tex.append(canvas);
    const pen = canvas.getContext("2d");
    pen.scale(ratio, ratio);
    pen.fillStyle = colour(tex, "--tex-ink") || colour(tex, "--blue");
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    pen.font = `500 9px ${token("--mono") || "monospace"}`;
    const [w, h] = [first.width, first.height];
    const heat = new Map();
    let x = 0;
    let y = 0;
    let moved = 0;
    const at = (e) => {
      const box = tex.getBoundingClientRect();
      x = e.clientX - box.left;
      y = e.clientY - box.top;
      moved = performance.now();
    };
    at(event);
    let last = performance.now();
    frames(canvas, () => {
      const now = performance.now();
      const gone = Math.min(60, now - last);
      last = now;
      if (now - moved < 90 && x > -20 && y > -20 && y < h + 20) {
        const [ci, cj] = [Math.round((w - x) / PITCH - 0.5), Math.round(y / PITCH - 0.5)];
        for (let i = ci - 6; i <= ci + 6; i += 1) {
          for (let j = cj - 6; j <= cj + 6; j += 1) {
            const d = Math.hypot(i - ci, j - cj);
            if (i < 0 || j < 0 || d > 6 || hash(i, j, 5) > 1.05 - d * 0.13) continue;
            const key = i * 1000 + j;
            heat.set(key, Math.max(heat.get(key) || 0, 1 - d / 7));
          }
        }
      }
      if (!heat.size) return false;
      pen.clearRect(0, 0, w, h);
      for (const [key, was] of heat) {
        const a = was - gone / 900;
        if (a <= 0.02) {
          heat.delete(key);
          continue;
        }
        heat.set(key, a);
        const [i, j] = [Math.floor(key / 1000), key % 1000];
        const [cx, cy] = [w - (i + 0.5) * PITCH, (j + 0.5) * PITCH];
        const side = Math.round(1 + 5 * a);
        // the words are at the left: it fades out before them, as the texture does
        pen.globalAlpha = a * Math.min(1, Math.max(0, cx / 90));
        if (a > 0.45 && hash(i, j, 6) > 0.6) pen.fillText(CIPHER[Math.floor(hash(i, j, Math.floor(now / 90)) * CIPHER.length)], cx, cy);
        else pen.fillRect(cx - side / 2, cy - side / 2, side, side);
      }
      return true;
    });
    return { canvas, at };
  }

  root.Juice = { SHORT, still, light, progress, result, settle, draw, arrive, enter, leave, flash, tick, slide, refuse, press, moment, once, changes, came, turn, opens, shows, hides, copied, widens };
  arrived();
})(globalThis);
