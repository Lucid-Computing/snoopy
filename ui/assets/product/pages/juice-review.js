// Snoopy, the product pages: how these pages move: connecting a repository, a plan, its versions, a review, signing.
// Needs juice.js: its top says what each piece is for. On every page: ask first if yours is here.
//
// Three ideas carry it:
//   shift      something opens, closes, lands or goes between other things: those after it slide to
//              their new place, and never jump. It knows where everything was, by itself.
//   carry      you sign: your half of the seal is picked up from the dialog and set in the header.
//   assemble   a version is agreed: the squares of the texture come together as the seal, on their
//              own lattice, and go back to being a texture.
//
// ReviewJuice is what the scripts of the pages call: version.js (shift, stepped), works.js (turned),
// sign.js (carry). Each does its work first or lets it be done; without this file they do the same
// and nothing moves. All the rest listens to "product:updated".
(function (root) {
  "use strict";
  const Juice = root.Juice;
  if (!Juice) return;

  const html = document.documentElement;
  const $ = (selector, within) => (within || document).querySelector(selector);
  const $$ = (selector, within) => [...(within || document).querySelectorAll(selector)];
  const { hash, reaches, CIPHER } = root.JuiceParts;
  const token = (name) => getComputedStyle(html).getPropertyValue(name).trim();
  const EASE = token("--ease") || "ease-out";
  const SEAT = token("--seat") || "ease-out";
  const SNAP = token("--snap") || "ease-out";
  const OFF = token("--ease-off") || "ease-in";
  const ROOM = 240; // ms: things make room, or close up
  const BAR = parseFloat(token("--bar")) || 48; // the head of a file stays under the top bar

  const play = (el, frames, time) => (!el || Juice.still() ? Promise.resolve() : el.animate(frames, { duration: ROOM, easing: EASE, fill: "backwards", ...time }).finished.catch(() => {}));
  const comes = (el, start, time) => play(el, [{ offset: 0, ...start }], time);
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  const inSight = (box) => box.width > 0 && box.bottom > 0 && box.top < root.innerHeight;

  // Something drawn over the page for a moment, at a place given in the window. It goes with the page
  // when that scrolls, unless its sheet says it is fixed. No style attribute.
  function over(el, box, name) {
    el.classList.add("review-over", name);
    el.setAttribute("aria-hidden", "true");
    el.inert = true;
    document.body.append(el);
    const px = (value) => [`${value}px`, `${value}px`];
    const [x, y] = getComputedStyle(el).position === "fixed" ? [0, 0] : [root.scrollX, root.scrollY];
    el.animate({ left: px(box.left + x), top: px(box.top + y), width: px(box.width), height: px(box.height) }, { duration: 1, fill: "both" });
    return el;
  }

  // ------------------------------------------------------------------ things make room

  // Where a thing lies in the page, whatever is moving just now: no transform counts.
  function placer() {
    const known = new Map([[null, [0, 0]]]);
    const at = (el) => {
      if (!known.has(el)) {
        const up = el.offsetParent;
        const [x, y] = at(up);
        known.set(el, [x + el.offsetLeft + (up ? up.clientLeft : 0), y + el.offsetTop + (up ? up.clientTop : 0)]);
      }
      return known.get(el);
    };
    return at;
  }

  // Everything of the page that can be pushed, by a name that outlives a new drawing: the blocks, the
  // files with their lines and what stands under a line, the entries with their threads. up: what
  // carries it.
  function places() {
    const main = $("main");
    const all = new Map();
    if (!main) return all;
    const at = placer();
    const put = (el, key, up) => {
      if (!el.offsetHeight || all.has(key)) return;
      const [left, top] = at(el);
      all.set(key, { el, up, left, top, width: el.offsetWidth, height: el.offsetHeight, head: el.matches(".file") ? el.firstElementChild.offsetHeight : 0 });
    };
    const thread = (el, up) => {
      put(el, el.id || `${up} form`, up);
      if (!el.matches(".thread")) return;
      [...el.children].forEach((part, i) => put(part, part.matches(".thread-foot") ? `${el.id} foot` : `${el.id} ${i}`, el.id));
    };
    for (const block of main.children) if (!block.matches(".ver-bar, dialog, template")) put(block, block.id || block.className, null);
    for (const file of $$(".ver-files > .file", main)) {
      put(file, file.id, "ver-files");
      if (!file.open) continue;
      let row = 0;
      for (const line of $$(":scope > .highlight > *", file)) {
        if (!line.matches(".under")) {
          put(line, `${file.id} ${(row += 1)}`, file.id);
          continue;
        }
        const under = `${file.id} under ${row}`;
        put(line, under, file.id);
        for (const one of line.children) thread(one, under);
      }
    }
    const talk = $(".ver-talk", main);
    if (talk) {
      [...talk.children].forEach((part) => put(part, part.id || `talk ${part.className}`, "ver-talk"));
      for (const entry of $$(".entries > .entry", talk)) {
        put(entry, entry.id, `talk ${entry.parentElement.className}`);
        for (const one of $$(".ver-entry-threads > *", entry)) thread(one, entry.id);
      }
      for (const one of $$(".ver-talk-moved .thread", talk)) thread(one, "talk card ver-talk-moved");
    }
    return all;
  }

  // From where things were in the window to where they are: from and to are the scroll before and after.
  // What slides is what the change pushed; what is carried by it does not slide twice. What grew is
  // uncovered as the rest makes room, what is new unfolds, and what is gone folds: a copy of it, under
  // the edge of what closes up. A page that was taken far away simply is there.
  function settlePlaces(old, now, from, to) {
    if (Juice.still() || !old.size || Math.abs(from - to) > 460) return;
    const edge = root.innerHeight + 60;
    const by = new Map();
    const held = new Map([...old.values()].map((one) => [one.el, one])); // the open form goes with its lines
    const moves = (el, own) => Math.abs(own) > 1 && Math.abs(own) < 900 && play(el, { transform: [`translateY(${own}px)`, "none"] });
    let before = 0; // how the block above slides: a new one comes with it
    for (const [key, is] of now) {
      const carried = is.up ? by.get(is.up) || 0 : 0;
      const was = held.get(is.el) || old.get(key);
      const [a, b] = [was && was.top - from, is.top - to];
      by.set(key, was ? a - b : is.up ? carried : before);
      if (!is.up) before = by.get(key);
      if (Math.max(b + is.height, was ? a + was.height : 0) < -60 || Math.min(b, was ? a : b) > edge) continue;
      if (!was) {
        if (is.el.matches(".under")) play(is.el, { clipPath: ["inset(0 0 100% 0)", "inset(0 0 0 0)"] });
        else if (!is.up) moves(is.el, before);
        continue;
      }
      moves(is.el, a - b - carried);
      const grew = is.height - was.height;
      if (grew > 1 && is.el.matches(".file, .thread, .card, .under")) play(is.el, { clipPath: [`inset(-1px -1px ${grew}px -1px)`, "inset(-1px -1px 0 -1px)"] });
      // the head of a file that stays under the top bar stays there while its file slides
      if (is.head && was.head) moves($("summary", is.el), headAt(was, from) - headAt(is, to) - (a - b));
    }
    for (const [key, was] of old) {
      const is = now.get(key);
      const under = was.el.matches(".under");
      if (is ? was.el === is.el || !was.el.matches(".thread") || !is.el.matches(".ver-folded") : !under || was.el.isConnected) continue;
      const above = is || now.get(key.replace(" under ", " ")); // the line it stood under
      if (!above) continue;
      const top = is ? is.top : above.top + above.height;
      if (was.top - from + was.height > 0 && was.top - from < edge) folds(was, top - to, was.top - from - (top - to), is ? is.height : 0);
    }
  }
  const headAt = (file, scroll) => Math.min(Math.max(file.top - scroll, BAR), file.top + file.height - file.head - scroll);

  // It is no longer in the page: a copy of it, closed from below while the rest closes up.
  function folds(was, top, from, left) {
    const copy = was.el.cloneNode(true);
    for (const one of [copy, ...$$("[id]", copy)]) one.removeAttribute("id");
    const place = over(document.createElement("div"), { left: was.left - root.scrollX, top, width: was.width, height: was.height }, "review-ghost");
    place.append(copy);
    play(place, { transform: [`translateY(${from}px)`, "none"], clipPath: ["inset(0 0 0 0)", `inset(0 0 ${Math.max(0, was.height - left)}px 0)`], opacity: [1, 0] }, { fill: "both" }).then(() => place.remove());
  }

  // The places as they were before this moment. The page is looked at again when its height changes, so
  // that what flow.js or a refresh changes is known too.
  let last = new Map();
  const look = () => (last = Juice.still() ? new Map() : places());
  const watch = typeof ResizeObserver === "function" ? new ResizeObserver(look) : null;
  let watched = null;
  function follow() {
    const main = $("main");
    if (!watch || main === watched) return;
    watch.disconnect();
    watched = main;
    if (main && $(".ver-files, .ver-talk, #version-head, #plan-head", main)) watch.observe(main);
  }

  // change() opens, closes or moves something in the page, now.
  function shift(change) {
    if (Juice.still()) return change();
    const [old, from] = [places(), root.scrollY];
    const said = change();
    last = places();
    settlePlaces(old, last, from, root.scrollY);
    return said;
  }

  // A file is opened or closed by its head: those after it make room, or close up.
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || !(event.target instanceof Element) || Juice.still()) return;
    if (!event.target.closest(".ver-files > .file > summary") || event.target.closest("a, button")) return;
    const [old, from] = [places(), root.scrollY];
    requestAnimationFrame(() => settlePlaces(old, look(), from, root.scrollY));
  });

  // ------------------------------------------------------------------ the texture comes together

  const HALVES = [
    "M19.211 3.163A6.5 6.5 0 0 0 15.5 2H8.5A6.5 6.5 0 0 0 2 8.5V15.5A6.5 6.5 0 0 0 3.163 19.211L6.444 15.93A2.1 2.1 0 0 1 6.4 15.5V8.5A2.1 2.1 0 0 1 8.5 6.4H15.5A2.1 2.1 0 0 1 15.93 6.444Z",
    "M4.789 20.837A6.5 6.5 0 0 0 8.5 22H15.5A6.5 6.5 0 0 0 22 15.5V8.5A6.5 6.5 0 0 0 20.837 4.789L17.556 8.07A2.1 2.1 0 0 1 17.6 8.5V15.5A2.1 2.1 0 0 1 15.5 17.6H8.5A2.1 2.1 0 0 1 8.07 17.556Z",
    "M10.3 9.3H13.7A1 1 0 0 1 14.7 10.3V13.7A1 1 0 0 1 13.7 14.7H10.3A1 1 0 0 1 9.3 13.7V10.3A1 1 0 0 1 10.3 9.3Z",
  ];
  const PITCH = 9;

  // The cells of the seal in n by n squares: which part each belongs to.
  function sealCells(pen, n) {
    const shapes = HALVES.map((d) => new Path2D(d));
    const cells = [];
    for (let v = 0; v < n; v += 1) {
      for (let u = 0; u < n; u += 1) {
        const part = shapes.findIndex((shape) => pen.isPointInPath(shape, 2 + ((u + 0.5) * 20) / n, 2 + ((v + 0.5) * 20) / n));
        if (part >= 0) cells.push({ u, v, part });
      }
    }
    return cells;
  }

  const ease = (p) => 1 - (1 - Math.min(1, Math.max(0, p))) ** 3;

  // Only for a version that both have signed: the two halves come along the lattice from their two
  // corners, meet, the square between them closes, and the light goes out from it.
  function assemble(header, delay = 0) {
    const tex = $(":scope > .tex", header);
    if (!tex || Juice.still()) return Promise.resolve();
    const box = tex.getBoundingClientRect();
    const words = $(":scope > .band-top, :scope > .plan-top", header);
    const high = words ? words.getBoundingClientRect().height : box.height;
    const rows = Math.floor(high / PITCH);
    const n = Math.min(11, rows - 1 - ((rows - 1) % 2 ? 0 : 1));
    if (!inSight(box) || box.width < 200 || n < 7) return Promise.resolve();
    const canvas = document.createElement("canvas");
    const ratio = Math.min(2, root.devicePixelRatio || 1);
    canvas.width = Math.ceil(box.width * ratio);
    canvas.height = Math.ceil(high * ratio);
    over(canvas, { left: box.left, top: box.top, width: box.width, height: high }, "review-lattice");
    const pen = canvas.getContext("2d");
    const cells = sealCells(pen, n);
    pen.scale(ratio, ratio);
    const look = getComputedStyle(tex);
    pen.fillStyle = look.getPropertyValue("--blue").trim();
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    pen.font = `500 9px ${token("--mono") || "monospace"}`;
    // counted from the top right corner, as the squares of the texture are
    const down = Math.floor((rows - n) / 2);
    const left = Math.max(down, 2) + n; // columns from the right edge to the first of the seal
    const X = (u) => box.width - (left - u - 0.5) * PITCH;
    const Y = (v) => (down + v + 0.5) * PITCH;
    const [MEET, HOLD, END] = [310, 650, 960];
    // the squares of the texture lie down while theirs stand up
    for (const layer of ["::before", "::after"]) {
      tex.animate({ opacity: [1, 0.1, 0.1, 1], offset: [0, 0.22, 0.66, 1] }, { duration: END + 160, delay, pseudoElement: layer });
    }
    return new Promise((done) => {
      const start = performance.now() + delay;
      const frame = (time) => {
        const t = time - start;
        if (Juice.still() || t >= END) {
          canvas.remove();
          done();
          return;
        }
        pen.clearRect(0, 0, box.width, high);
        if (t > 0) {
          const away = Math.round(7 * (1 - ease(t / MEET))); // whole squares: they keep to the lattice
          for (const { u, v, part } of cells) {
            const d = Math.hypot(u - (n - 1) / 2, v - (n - 1) / 2);
            let size = part === 2 ? 7 * Math.min(1, Math.max(0, (t - MEET + 40) / 90)) : 7;
            let alpha = part === 2 ? 1 : Math.min(1, t / 120);
            // when they meet, a beat goes through them
            const beat = t - MEET - d * 16;
            if (beat > 0 && beat < 140) size = 7 + 2 * Math.sin((beat / 140) * Math.PI);
            const goes = (t - HOLD - d * 22 - hash(u, v, 9) * 70) / 150;
            const mark = goes > 0 && hash(u, v, 4) > 0.45;
            if (goes > 0) {
              alpha *= Math.max(0, 1 - goes);
              size *= Math.max(0, 1 - goes * 0.6);
            }
            if (alpha <= 0 || size < 0.5) continue;
            const side = part === 0 ? -away : part === 1 ? away : 0;
            const [x, y] = [X(u + side), Y(v + side)];
            pen.globalAlpha = alpha * Math.min(1, Math.max(0, x / 90));
            if (mark) pen.fillText(CIPHER[Math.floor(hash(u, v, Math.floor(t / 50)) * CIPHER.length)], x, y);
            else pen.fillRect(x - size / 2, y - size / 2, size, size);
          }
        }
        requestAnimationFrame(frame);
      };
      requestAnimationFrame(frame);
    });
  }

  // ------------------------------------------------------------------ signing

  // Which parts of the first seal of a block are signed: the lab's half, the auditor's, both.
  const signedIn = (block) => $$(".sealmark", block).slice(0, 1).flatMap((mark) => [...mark.children].map((part) => part.matches(".on")));
  const numberIn = (block) => (($(".ver b", block) || {}).textContent || "").trim();

  // The seal of a header takes a half: it clicks, the strip gives a little, and light goes out from
  // it over the header. When the other half was there, the texture answers.
  function lands(block, half, delay = 0) {
    const header = $("header", block);
    const mark = $(".ver-head-signs > .sealmark, .plan-state .pill .sealmark", block);
    if (!header || !mark) return;
    const agreed = signedIn(block)[2];
    const parts = [...mark.children];
    const small = $$(".pill .sealmark", block).filter((one) => one !== mark);
    for (const one of [mark, ...small]) {
      const wait = one === mark ? delay : delay + 150;
      const [a, b, square] = one === mark ? parts : one.children;
      const mine = [a, b].filter((part, i) => part.matches(".on") && (half === null || half === i));
      for (const part of mine) comes(part, { opacity: 0 }, { delay: wait, duration: 1 });
      if (agreed) play(square, { transform: ["scale(0)", "none"], transformOrigin: ["12px 12px", "12px 12px"] }, { delay: wait + 70, duration: 420, easing: SNAP });
      play(one, { transform: ["none", "scale(1.32)", "none"], offset: [0, 0.18, 1] }, { delay: wait, duration: 420, easing: "ease-out", fill: "none" });
    }
    // the strip under it gives, and comes back
    play($(".ver-head-signs > span", block), { transform: ["none", "translateX(4px)", "none"], offset: [0, 0.2, 1] }, { delay, duration: 360, easing: "ease-out", fill: "none" });
    // the signature is written beside it, then what follows from it
    const names = $$(".ver-sign-one", block);
    if (half !== null && names[half]) Juice.settle(names[half], { delay: delay + 30, stride: 9, beat: 40 });
    Juice.settle($(".ver-band-status, .plan-band-status", block), { delay: delay + 110, stride: 9, beat: 40 });
    if (agreed) wait(delay + 110).then(() => mark.isConnected && assemble(header));
    return wait(delay).then(() => (mark.isConnected ? Juice.light(header, { from: mark, strength: agreed ? 1 : 0.9 }) : undefined));
  }

  // You signed. carry(): the seal of the dialog is taken before the dialog goes; what it gives back is
  // called when the page shows the signature, and sets it in the header.
  let carried = null;
  function carry(box) {
    const mark = $(".ver-sign-seal .sealmark", box);
    const half = box.dataset.party === "lab" ? 0 : 1;
    const dialog = box.closest("dialog");
    if (!mark || !mark.children[half] || Juice.still()) return null;
    const at = mark.getBoundingClientRect();
    if (!inSight(at)) return null;
    const held = document.createElement("div");
    const copy = mark.cloneNode(true);
    [...copy.children].forEach((part, i) => i !== half && part.remove());
    copy.removeAttribute("width");
    copy.removeAttribute("height");
    held.append(copy);
    over(held, at, "review-carried");
    // picked up: it comes towards the reader while the dialog goes
    const lifted = play(copy, { transform: ["none", "scale(1.5)"] }, { duration: 170, easing: "cubic-bezier(.2, .8, .3, 1)", fill: "both" });
    if (dialog) {
      fades(dialog, dialog.getBoundingClientRect());
      // the copy goes in its place
      dialog.animate({ opacity: [0, 0] }, { duration: 260 });
      dialog.animate({ opacity: [0, 0] }, { duration: 260, pseudoElement: "::backdrop" });
    }
    seeBar();
    carried = { half };
    const gone = setTimeout(() => held.remove(), 6000); // the page never came
    return async function land() {
      clearTimeout(gone);
      const block = $("#version-head");
      const to = block && $(".ver-head-signs > .sealmark", block);
      const goal = to && to.getBoundingClientRect();
      carried = null;
      const fresh = block && Juice.once(`signed-${half}-${block.querySelector("h1").textContent}`);
      if (!goal || !fresh || !inSight(goal) || Juice.still()) {
        held.remove();
        if (goal && fresh) lands(block, half);
        return;
      }
      // the header is as it was until the half is there
      const FLY = 320;
      const all = lands(block, half, FLY + 40);
      await lifted;
      const [dx, dy] = [goal.left + goal.width / 2 - (at.left + at.width / 2), goal.top + goal.height / 2 - (at.top + at.height / 2)];
      const scale = goal.width / at.width;
      play(held, { transform: ["none", `translateX(${dx}px)`] }, { duration: FLY, easing: "cubic-bezier(.5, 0, .3, 1)", fill: "both" });
      const inner = document.createElement("div");
      copy.replaceWith(inner);
      inner.append(copy);
      play(inner, { transform: ["none", `translateY(${dy}px)`] }, { duration: FLY, easing: "cubic-bezier(.3, 0, .6, 1)", fill: "both" });
      await play(copy, { transform: ["scale(1.5)", `scale(${scale * 1.9})`, `scale(${scale})`], offset: [0, 0.6, 1], easing: ["ease-out", "cubic-bezier(.6, 0, .9, .6)", "linear"] }, { duration: FLY, easing: "linear", fill: "both" });
      held.remove();
      await all;
    };
  }

  // A dialog whose page is replaced under it goes as any other does: a copy of it.
  function fades(dialog, box) {
    if (Juice.still() || !box || !box.width) return;
    const place = document.createElement("div");
    const copy = document.createElement("div");
    copy.className = "dialog review-dialog";
    copy.append(...[...dialog.children].map((part) => part.cloneNode(true)));
    for (const one of $$("[id]", copy)) one.removeAttribute("id");
    for (const one of $$("input", copy)) one.removeAttribute("name");
    place.append(copy);
    const shade = over(document.createElement("div"), { left: 0, top: 0, width: root.innerWidth, height: root.innerHeight }, "review-shade");
    over(place, box, "review-dialog-place");
    play(shade, { opacity: [1, 0] }, { duration: 170, easing: "linear", fill: "both" }).then(() => shade.remove());
    play(place, { opacity: [1, 0], transform: ["none", "translateY(6px) scale(.98)"] }, { duration: 140, easing: OFF, fill: "both" }).then(() => place.remove());
  }

  // ------------------------------------------------------------------ the review and its bar

  // A small square goes from one place to another, as a comment joins the review: then the bar counts.
  function sends(from, to, delay = 0) {
    if (Juice.still() || !from || !to) return Promise.resolve();
    const [a, b] = [from.getBoundingClientRect(), to.getBoundingClientRect()];
    if (!inSight(a) || !inSight(b)) return Promise.resolve();
    const bit = document.createElement("div");
    const square = document.createElement("i");
    bit.append(square);
    const size = 8;
    over(bit, { left: a.left + a.width / 2 - size / 2, top: a.top + a.height / 2 - size / 2, width: size, height: size }, "review-bit");
    const [dx, dy] = [b.left + b.width / 2 - a.left - a.width / 2, b.top + b.height / 2 - a.top - a.height / 2];
    const time = { delay, duration: 310, fill: "both" };
    play(bit, { transform: ["none", `translateX(${dx}px)`] }, { ...time, easing: "cubic-bezier(.3, 0, .2, 1)" });
    return play(square, { transform: ["scale(0)", `translateY(${dy * 0.12}px) scale(1)`, `translateY(${dy}px) scale(.6)`], offset: [0, 0.25, 1] }, { ...time, easing: "cubic-bezier(.5, 0, .8, .7)" }).then(() => bit.remove());
  }

  // The bar of a review: it comes up when a review starts, counts what joins it, and goes down when it
  // is finished or discarded.
  function bar(old, now, joined) {
    const [was, is] = [$(".ver-bar", old), $(".ver-bar", now)];
    if (is && !was) {
      comes(is, { transform: "translateY(84px)", opacity: 0 }, { duration: 420, easing: SEAT });
      Juice.draw($(":scope > .ico", is), { delay: 160, ms: 460 });
      if (Juice.once("review-started")) wait(200).then(() => Juice.light(is, Juice.SHORT));
    }
    if (is) {
      const count = $(".ver-bar-count", is) || $(".ver-bar-text", is);
      const before = was && ($(".ver-bar-count", was) || $(".ver-bar-text", was));
      if (before && before.textContent !== count.textContent) {
        const icon = $(":scope > .ico", is);
        const there = joined ? sends($(".pill", joined) || joined, icon, 50) : Promise.resolve();
        if (joined && !Juice.still()) comes(count, { opacity: 0, transform: "translateY(.6em)" }, { delay: 340, duration: 300, easing: SEAT });
        else comes(count, { opacity: 0, transform: "translateY(-.6em)" }, { duration: 260, easing: SEAT });
        there.then(() => play(icon, { transform: ["none", "scale(1.4)", "none"], offset: [0, 0.2, 1] }, { duration: 380, easing: "ease-out", fill: "none" }));
      }
    }
  }

  // What leaves the foot of the window. The bar lies in the old page, which is gone: its place is known.
  let barBox = null;
  const seeBar = () => {
    const is = $(".ver-bar");
    barBox = is ? is.getBoundingClientRect() : null;
  };
  function drops(was) {
    if (!was || !barBox || Juice.still() || !inSight(barBox)) return;
    const place = over(document.createElement("div"), barBox, "review-bar-place");
    const copy = was.cloneNode(true);
    copy.removeAttribute("id");
    copy.classList.add("review-bar-copy");
    place.append(copy);
    play(place, { transform: ["none", "translateY(90px)"], opacity: [1, 0] }, { duration: 220, easing: OFF, fill: "both" }).then(() => place.remove());
  }

  // ------------------------------------------------------------------ what was said

  // A comment takes its place: under a line, where the form stood, or in a conversation.
  function said(el) {
    if (el.matches(".entry-box")) {
      comes($(":scope > .avatar", el), { transform: "scale(.4)", opacity: 0 }, { duration: 380, easing: SNAP });
      comes($(":scope > .entry-card", el), { transform: "translate(-10px, 4px) scale(.985)", opacity: 0, transformOrigin: "0 20px" }, { delay: 40, duration: 340, easing: SEAT });
      Juice.flash($(".entry-head", el), "wash");
      return;
    }
    if (el.matches(".entry-event")) {
      comes(el, { opacity: 0, transform: "translateX(-8px)" }, { duration: 320 });
      Juice.draw($(".entry-mark .ico", el), { delay: 80 });
      return;
    }
    if (el.matches(".ver-folded")) {
      const [caret, check] = $$(":scope > summary > .ico", el);
      comes($(":scope > summary", el), { opacity: 0 }, { duration: 160 });
      comes(caret, { opacity: 0 }, { delay: 120 });
      Juice.draw(check, { delay: 110, ms: 380 });
      return;
    }
    comes(el, { opacity: 0, transform: "translateY(-6px) scale(.985)" }, { duration: 320, easing: SEAT });
    Juice.flash(el, "wash");
    if (el.matches(".thread-pending")) Juice.draw($(".pill .ico", el), { delay: 120, ms: 420 });
  }

  // A part that has its own way here, so that the kit leaves it.
  function talked(old, now, take, acted) {
    let joined = null;
    for (const place of $$(".ver-files, .ver-talk", now)) {
      take(place);
      const { added } = Juice.changes(old, now);
      for (const el of added.filter((one) => place.contains(one)).slice(0, 6)) {
        if (el.matches(".ln, tr")) continue;
        said(el);
        if (el.matches(".thread-pending")) joined = el;
      }
      // the same thread or comment, with other words or another form
      for (const el of $$(".thread[id], .ver-folded[id]", place)) {
        const was = old.querySelector(`#${CSS.escape(el.id)}`);
        if (!was) continue;
        if (was.localName !== el.localName) said(el);
        const [before, after] = [$(".thread-pending > .comment .comment-body", was.parentElement || was), $(":scope > .comment .comment-body", el)];
        if (el.matches(".thread-pending") && before && after && $(`#${CSS.escape(el.id)} > .comment .comment-body`, old).textContent !== after.textContent) Juice.flash(after);
      }
    }
    bar(old, now, acted ? joined : null);
    if ($(".ver-bar", old) && !$(".ver-bar", now)) drops($(".ver-bar", old));
  }

  // ------------------------------------------------------------------ what the page says anew

  // A new version, a request: a block that comes between others and says something once.
  const NEWS = ["#version-notices", "#plan-lines", "#request-block"];
  const inPart = (part, id) => (part.matches(id) ? part : $(id, part));
  // the line of the plan page keeps its id: it is another one when it leads to another version
  const nameOf = (el) => {
    const link = el.matches(".plan-line") && $("a", el);
    return `${el.id || el.className} ${link ? link.pathname : ""}`;
  };
  function news(old, now, take) {
    const came = [];
    for (const id of NEWS) {
      const [was, is] = [inPart(old, id), inPart(now, id)];
      if (!is) continue;
      const were = new Set(was ? [...was.children].map(nameOf) : []);
      for (const el of [...is.children].filter((one) => !were.has(nameOf(one)))) {
        take(el);
        comes(el, { opacity: 0, transform: id === "#request-block" ? "translateY(-10px)" : "translateX(26px)" }, { delay: 60, duration: 380, easing: SEAT });
        Juice.draw($(".ico:not(.caret)", el), { delay: 200, ms: 460 });
        came.push(el);
      }
    }
    return came;
  }

  // A new version takes the place of the one shown: one front comes in from the side of its link and
  // crosses the header and the line that tells it, and what the header says now is written behind it.
  function replaces(line) {
    const header = $("#version-head > header, #plan-head > header");
    if (!header) return;
    const pass = { from: "right" };
    wait(70).then(() => {
      Juice.light(header, pass);
      Juice.light(line, pass);
      const link = $("a:last-of-type", line);
      if (link) play(link, { transform: ["none", "translateX(5px)", "none"] }, { duration: 420, easing: SEAT });
    });
    const number = $(".plan-pick .ver", header);
    if (number) Juice.settle($(".ver-digest, span, code", number) || number, { delay: 420, stride: 18, beat: 55 });
    comes($(".pill", header), { opacity: 0, transform: "scale(.86)" }, { delay: 380, duration: 340, easing: SNAP });
    Juice.settle($(".ver-band-status, .plan-band-status", header), { delay: 430, stride: 7, beat: 36 });
  }

  // ------------------------------------------------------------------ after an answer or a refresh

  document.addEventListener("product:updated", (event) => {
    const { why, pairs, moved, action, take } = event.detail || {};
    const [old, from] = [last, root.scrollY];
    follow();
    if (!pairs) return;
    // flow.js scrolls to what it answers in this same turn; the next picture is drawn after this
    if (!moved) requestAnimationFrame(() => settlePlaces(old, look(), from, root.scrollY));
    const page = pairs.find(([, now]) => now.matches("main"));
    if (page && !carried) for (const dialog of $$("dialog[open]", page[0])) fades(dialog, dialogBox);
    let big = null; // one big moment for one act
    for (const [was, now] of pairs) {
      const block = $("#version-head, #plan-head", now) || (now.matches("#version-head, #plan-head") ? now : null);
      const before = block && ($(`#${block.id}`, was) || was);
      if (block && before) {
        const [a, b] = [signedIn(before), signedIn(block)];
        const other = numberIn(before) !== numberIn(block);
        // the half that was not there; null: the header shows another version, signed by both
        const half = other ? (b[2] ? null : -1) : b.findIndex((on, i) => i < 2 && on && !a[i]);
        if (half !== -1 && !big) {
          take(block);
          big = () => {
            if (carried || !Juice.once(`${b[2] ? "agreed" : "signed"}-${numberIn(block)}`)) return;
            lands(block, half, 60);
          };
        }
      }
      if (now.matches("main") && !moved) talked(was, now, take, why === "form");
      const came = moved ? [] : news(was, now, take);
      const first = came.find((el) => !el.matches(".ver-request-ended"));
      if (first && !big) {
        big = () => {
          if (!Juice.once(`news-${nameOf(first)}`)) return;
          if (first.matches("#notice-replaced, #line-proposed")) replaces(first);
          else wait(80).then(() => Juice.light(first, { ...Juice.SHORT, from: "right" }));
        };
      }
      if (now.matches("#connect-state") || $("#connect-state", now)) checks(was, now, take);
    }
    if (/\/review\/finish$/.test(action || "") && page && !big) {
      const header = $("#version-head > header", page[1]);
      big = () => {
        if (Juice.once("review-finished")) Juice.light(header, { from: "right" });
      };
    }
    // when the page itself slides to its answer, the light waits until it is there
    if (big) requestAnimationFrame(() => (Math.abs(root.scrollY - from) > 1 ? wait(ROOM - 60).then(big) : big()));
  });

  // Where the dialog of a form stood when it was sent: its page may be replaced under it.
  let dialogBox = null;
  document.addEventListener("submit", (event) => {
    seeBar();
    const dialog = event.target instanceof Element && event.target.closest("dialog[open]");
    dialogBox = dialog ? dialog.getBoundingClientRect() : null;
  });

  // ------------------------------------------------------------------ connecting

  // One check ends and the next begins. The page is drawn anew each second: only what changed moves.
  function checks(old, now, take) {
    const state = $("#connect-state", now) || now;
    take(state);
    const were = $$(".plain-check", old);
    const stateOf = (li) => li && [...li.classList].find((name) => /^is-(waiting|running|done|failed)$/.test(name));
    $$(".plain-check", state).forEach((li, i) => {
      const [a, b] = [stateOf(were[i]), stateOf(li)];
      if (!a || a === b) return;
      const mark = $(".plain-check-mark", li);
      if (b === "is-done") {
        play(mark, { transform: ["scale(.8)", "none"] }, { duration: 380, easing: SNAP });
        Juice.draw($(".ico", mark), { ms: 360 });
        play(li, { backgroundColor: [getComputedStyle(li).getPropertyValue("--blue-wash").trim(), "transparent"] }, { duration: 700, easing: "ease-out" });
        comes($(".plain-check-state", li), { opacity: 0, transform: "translateX(-6px)" }, { duration: 260 });
      } else if (b === "is-running") {
        play(li, { clipPath: ["inset(0 0 100% 0)", "inset(0 0 0 0)"] }, { duration: 260 });
        comes($(".ring", mark), { transform: "scale(.3)", opacity: 0 }, { duration: 260, easing: SNAP });
      } else if (b === "is-failed") {
        Juice.refuse(mark);
        Juice.draw($(".ico", mark), { ms: 360 });
        comes($(".plain-check-why", li), { opacity: 0, transform: "translateY(-5px)" }, { delay: 80, duration: 260 });
        if (Juice.once("not-connected")) Juice.moment(li, { tone: "red" });
      }
    });
    const why = $(".plain-why", state);
    if (why && !$(".plain-why", old)) {
      comes(why, { opacity: 0, transform: "translateY(14px)" }, { delay: 220, duration: 380, easing: SEAT });
      points(why, 420);
    }
  }

  // The line a reason names: the reader's eye goes there.
  function points(within, delay) {
    for (const line of $$(".ln.is-marked", within).slice(0, 4)) comes(line, { transform: "translateX(-8px)", backgroundColor: "transparent" }, { delay, duration: 420, easing: SEAT });
    for (const icon of $$(".reason-head > .ico", within).slice(0, 4)) Juice.draw(icon, { delay: delay - 120, ms: 420 });
  }

  // ------------------------------------------------------------------ the explorer

  // Another item was chosen in place: its mark goes there, and what it holds comes from that side.
  function turned(from, to, pane) {
    if (Juice.still() || !to) return;
    const down = !from || Boolean(from.compareDocumentPosition(to) & Node.DOCUMENT_POSITION_FOLLOWING);
    chosen(from, to);
    play($(".explorer-n, .hd, .ico", to), { transform: ["scale(.7)", "none"] }, { duration: 340, easing: SNAP });
    if (!pane) return;
    // the name is there at once: only what stands under it comes
    const y = down ? 9 : -9;
    const soon = (list, start, step, time) => list.forEach((el, i) => comes(el, start, { delay: Math.min(i, 10) * step, duration: 200, ...time }));
    soon($$(".works-head-text", pane), { opacity: 0.3, transform: `translateY(${y}px)` }, 0);
    soon($$(".works-in > :not(.works-code)", pane), { opacity: 0.15, transform: `translateY(${y}px)` }, 18);
    soon($$(".works-code .code-head", pane), { opacity: 0.3 }, 0);
    soon($$(".works-code .ln", pane).slice(0, 60), { opacity: 0, transform: "translateX(-8px)" }, 13, { duration: 180 });
  }

  // The ground of what is chosen goes from one to the other. The look of both is that of now: a change
  // of colour under way is ended first.
  function chosen(from, to) {
    for (const el of [from, to]) {
      if (!el || !getComputedStyle(el).backgroundColor) continue;
      for (const one of el.getAnimations()) if (one instanceof CSSTransition) one.finish();
    }
    return Juice.slide(from, to);
  }

  // ------------------------------------------------------------------ the dialog that finishes a review

  // One step takes the place of the other: the dialog keeps its middle and takes the new height.
  function stepped(dialog, change, on) {
    if (Juice.still() || !dialog.open) return change();
    const was = dialog.offsetHeight;
    const said = change();
    const is = dialog.offsetHeight;
    if (was !== is) play(dialog, { height: [`${was}px`, `${is}px`], overflow: ["hidden", "hidden"] }, { duration: 260 });
    const step = $(on ? "[data-sign-step]" : "form[data-finish]", dialog);
    const x = on ? 24 : -24;
    Juice.arrive($$(on ? ":scope > h3, .ver-sign > :not(.dialog-actions, noscript)" : ":scope > :not(.dialog-actions)", step), { x, y: 0, step: 22, ms: 260 });
    if (on) shownKey($(".ver-sign", step), 160);
    return said;
  }

  // What is about to be signed: its digest is read out.
  function shownKey(box, delay) {
    Juice.settle($(".ver-sign-digest", box), { delay, stride: 24, beat: 40 });
  }
  document.addEventListener("click", (event) => {
    const opener = event.target instanceof Element && event.target.closest("[data-dialog=sign]");
    if (opener) requestAnimationFrame(() => shownKey($("#sign .ver-sign"), 140));
  });

  // The ground of a choice goes out of one towards the other, and comes into that one from its side.
  function wipes(from, to) {
    if (Juice.still() || !from || !to || from === to) return;
    const down = Boolean(from.compareDocumentPosition(to) & Node.DOCUMENT_POSITION_FOLLOWING);
    const wash = getComputedStyle(to).getPropertyValue("--blue-wash").trim();
    const ground = (side, a, b) => ({ background: [a, b].map((size) => `linear-gradient(${wash}, ${wash}) 0 ${side} / 100% ${size} no-repeat`) });
    play(from, ground(down ? "100%" : "0%", "100%", "0%"), { duration: 130 });
    play(to, ground(down ? "0%" : "100%", "0%", "100%"), { delay: 50, duration: 220 });
  }

  let outcome = null;
  document.addEventListener("pointerdown", seeOutcome, true);
  document.addEventListener("keydown", seeOutcome, true);
  function seeOutcome(event) {
    const form = event.target instanceof Element && event.target.closest("form[data-finish]");
    if (!form) return;
    const [label, button] = [$("[data-finish-label]", form), $("[data-finish-go]", form)];
    outcome = { chosen: $(".choice:has(input:checked)", form), label: label && label.textContent, text: button && button.textContent, width: button && button.getBoundingClientRect().width };
  }
  // After version.js has changed the words.
  document.addEventListener("change", (event) => {
    const form = event.target instanceof Element && event.target.matches("input[data-outcome]") && event.target.closest("form[data-finish]");
    if (!form || !outcome) return;
    const was = outcome;
    queueMicrotask(() => {
      const [label, button] = [$("[data-finish-label]", form), $("[data-finish-go]", form)];
      wipes(was.chosen, $(".choice:has(input:checked)", form));
      if (label && label.textContent !== was.label) comes(label, { opacity: 0, transform: "translateY(5px)" }, { duration: 200 });
      if (button && button.textContent !== was.text) {
        Juice.widens(button, was.width);
      }
      outcome = null;
    });
  });

  // ------------------------------------------------------------------ a page arrives

  function arrived() {
    follow();
    const asked = new URLSearchParams(location.search);
    const act = root.navigation && root.navigation.activation;
    const from = act && act.from && act.from.url ? new URL(act.from.url) : null;
    // the first version of a repository that was just connected
    const plan = $("#plan-head > header");
    if (plan && asked.get("m") === "connected" && $("#message > *") && from && from.pathname.startsWith("/connect") && Juice.once("connected")) {
      wait(160).then(() => Juice.moment(plan, { settle: ".plan-pick .ver code, .plan-band-status" }));
    }
    // the same page, asked for another version, another base or all its files
    if (from && from.pathname === location.pathname && from.search !== location.search && html.dataset.came === "same") {
      const was = from.searchParams;
      const now = asked;
      const differs = (name) => was.get(name) !== now.get(name);
      if (differs("v")) {
        Juice.settle($(".plan-pick .ver code"), { stride: 22, beat: 40 });
        Juice.settle($(".works-head > .ver code"), { stride: 22, beat: 40, delay: 60 });
        Juice.arrive($$("#explorer .explorer-item"), { x: -6, y: 0, step: 14, ms: 220 });
      }
      if (differs("base")) Juice.arrive($$(".ver-changes > li"), { y: 6, step: 22, ms: 240 });
      if (differs("base") || differs("show")) Juice.arrive($$(".ver-files > .file"), { y: 10, step: 34, ms: 280 });
    }
    if (html.dataset.came && html.dataset.came !== "same") points($("main"), 380);
  }
  root.ReviewJuice = { shift, stepped, turned, carry, lands };
  arrived();
})(globalThis);
