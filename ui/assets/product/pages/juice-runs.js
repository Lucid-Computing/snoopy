// Snoopy, the product pages: how these pages move: New run, a run, the lists of runs.
// Needs juice.js: its top says what each piece is for. On every page: ask first if yours is here.
//
//   New run     the frame of what is chosen goes from month to month (Juice.slide); the words of the
//               start button follow; a start without a month shows where the months are
//   a run       it starts: one light over the header, once, when the page follows New run.
//               A stage ends: its sign is drawn, blue goes down the line that joins the tiles, and the
//               ground of the current stage slides to the next one.
//               It ends while watched: the block of the output opens, the light crosses it, each value
//               comes out of cipher marks behind its square, the check of the signature is last. Once
//   the lists   a run that moves on fills its bar; one that ends brings its values
//
// A page is always in its last state before anything plays: nothing here writes a word, a class
// that stays, or a state. What has to wait is held back by the delay of its own animation.
(function (root) {
  "use strict";
  const Juice = root.Juice;
  if (!Juice) return;

  const words = getComputedStyle(document.documentElement);
  const token = (name, other) => words.getPropertyValue(name).trim() || other;
  const [GLIDE, SEAT, SNAP] = [token("--ease", "ease-out"), token("--seat", "ease-out"), token("--snap", "ease-out")];
  const $ = (selector, within) => (within || document).querySelector(selector);
  const $$ = (selector, within) => [...(within || document).querySelectorAll(selector)];
  const colour = (el, name) => getComputedStyle(el).getPropertyValue(name).trim();

  // From these frames to what the element is at rest.
  function play(el, frames, time) {
    if (!el || Juice.still()) return Promise.resolve();
    return el.animate(frames, { duration: 240, easing: GLIDE, fill: "backwards", ...time }).finished.catch(() => {});
  }
  const comes = (el, start, time) => play(el, [{ offset: 0, ...start }], time);
  // After a while, if the page is still this one.
  const later = (ms, el, act) => setTimeout(() => el.isConnected && !Juice.still() && act(), ms);

  // What this page follows: the address before it, and how: "push", "replace", "reload", "traverse".
  // A browser that does not say it gives no answer: then the page simply is there.
  const act = (root.navigation && root.navigation.activation) || {};
  function before() {
    const from = act.from && act.from.url;
    try {
      return from ? new URL(from) : null;
    } catch {
      return null;
    }
  }

  // ------------------------------------------------------------------ New run

  let month = null; // the card that was chosen
  let start = null; // the words of the start button: a real run names its month

  const chosen = () => {
    const field = $('form[data-period] input[name="period"]:checked');
    return field && field.closest(".newrun-month");
  };
  const label = () => $("form[data-period] [data-start-label]");
  function looks() {
    month = chosen();
    start = label() && label().textContent;
  }

  document.addEventListener("change", (event) => {
    if (!event.target.matches || !event.target.matches('form[data-period] input[name="period"]')) return;
    const [was, said] = [month, start];
    looks();
    if (!month || month === was) return;
    if (was && was.isConnected) {
      // the frame passes under the card it leaves; its inner line is the frame's until it is there
      play(was, { zIndex: ["1", "1"] }, { duration: 300 });
      play(month, { boxShadow: ["none", "none"] }, { duration: 300 });
      Juice.slide(was, month);
      // so wide a frame would go past its place through the words: it stops on it
      const frame = $(":scope > .juice-ground", month);
      for (const one of frame ? frame.getAnimations() : []) one.effect.updateTiming({ easing: GLIDE });
    } else comes(month, { backgroundColor: colour(month, "--well"), boxShadow: `inset 0 0 0 0 ${colour(month, "--blue")}` }, { duration: 200 });
    if (start !== said || !was) comes(label(), { opacity: 0, transform: "translateY(7px)" }, { duration: 280, easing: SEAT });
    if (was) return;
    // the start comes on, and the sentence that said why it was off goes
    const form = month.closest("form");
    comes($("[data-start]", form), { opacity: 0.5 }, { duration: 200 });
    play($("[data-start-off]", form), { opacity: [1, 0], visibility: ["visible", "visible"] }, { duration: 130 });
  });

  // A start without a month: the button says no, and the months say where the answer is. The browser
  // tells of each radio of the group; one answer is enough.
  let refused = 0;
  document.addEventListener(
    "invalid",
    (event) => {
      const form = event.target.closest && event.target.closest("form[data-period]");
      if (!form || event.timeStamp - refused < 250) return;
      refused = event.timeStamp;
      Juice.refuse($("[data-start]", form));
      $$(".newrun-month .choice-mark", form).forEach((mark, i) => {
        play(mark, { borderColor: [colour(mark, "--blue"), getComputedStyle(mark).borderTopColor] }, { duration: 900, delay: 90 + i * 60 });
        play(mark, { transform: ["scale(1)", "scale(1.45)", "none"] }, { duration: 420, delay: 90 + i * 60, easing: "ease-in-out" });
      });
    },
    true,
  );

  // ------------------------------------------------------------------ the stages

  // Blue goes down the line from this tile to the next; then the line takes its own colour.
  function joins(row, next, delay) {
    const blue = colour(row, "--blue");
    const grey = colour(row, "--line-strong");
    const ink = `linear-gradient(${blue}, ${blue})`;
    const half = (el, pseudoElement, at) => {
      if (!el) return;
      const own = getComputedStyle(el, pseudoElement).backgroundColor;
      const fill = { backgroundImage: [ink, ink], backgroundRepeat: ["no-repeat", "no-repeat"], backgroundColor: [grey, grey], backgroundSize: ["100% 0%", "100% 100%"] };
      play(el, fill, { duration: 90, delay: at, easing: "linear", pseudoElement }).then(() => {
        if (el.isConnected) play(el, { backgroundColor: [blue, own] }, { duration: 700, easing: "ease-in", pseudoElement });
      });
    };
    half(row, "::after", delay);
    half(next, "::before", delay + 90);
  }

  const parts = (row) => ({
    tile: $(".stage-n", row),
    sign: $(".stage-state .ico, .stage-state .ring", row),
    word: $(".stage-state", row),
    lines: $$(".stage-rec", row),
    time: $(".stage-time", row),
  });
  const reads = (el) => (el ? el.textContent.trim() : "");

  // was, is: the list of the stages before and now. The run may have passed several between two looks.
  // plain: the block they stand in is on its way, so nothing is drawn over it.
  function moves(was, is, plain) {
    if (!was || !is || Juice.still()) return;
    const rows = $$(".stage-line", is);
    const olds = new Map($$(".stage-line", was).map((row) => [row.id, row]));
    const at = rows.findIndex((row) => row.hasAttribute("aria-current"));
    const from = rows.findIndex((row) => olds.get(row.id) && olds.get(row.id).hasAttribute("aria-current"));
    const goes = at >= 0 && from !== at;
    rows.forEach((row, i) => {
      const old = olds.get(row.id);
      if (!old) return;
      const [now, then] = [parts(row), parts(old)];
      const ended = i !== at && old.dataset.state !== row.dataset.state;
      const delay = goes ? Math.max(0, i - Math.max(from, 0)) * 110 : 0;
      if (ended) {
        const own = getComputedStyle(now.tile);
        // from the look it had: filled when the run was at it, empty when it was still to come
        const [ground, edge, ink] = old.hasAttribute("aria-current") ? ["--blue-solid", "--blue-solid", "--on-blue"].map((name) => colour(row, name)) : ["transparent", colour(row, "--line"), colour(row, "--ink-3")];
        play(now.tile, { backgroundColor: [ground, own.backgroundColor], borderColor: [edge, own.borderTopColor], color: [ink, own.color] }, { duration: 420, delay });
        if (now.sign) Juice.draw(now.sign, { delay, ms: 380 });
        comes(now.word, { opacity: 0, transform: "translateY(6px)" }, { delay, duration: 280, easing: SEAT });
      }
      if (reads(now.time) && reads(now.time) !== reads(then.time)) {
        if (plain) comes(now.time, { opacity: 0, transform: "translateX(6px)" }, { delay: delay + 60, duration: 260 });
        else Juice.settle(now.time, { delay: delay + 60, stride: Math.min(34, 220 / reads(now.time).length), beat: 44, tone: "ink-3" });
      }
      const told = new Set(then.lines.map(reads));
      Juice.arrive(now.lines.filter((line) => !told.has(reads(line))), { y: -4, delay: delay + 80, ms: 260 });
    });
    if (!goes) return;
    const first = Math.max(from, 0);
    for (let i = first; i < at; i += 1) joins(rows[i], rows[i + 1], 40 + (i - first) * 110);
    arrives(rows[at], from >= 0 ? rows[from] : null, from >= 0 ? 40 + (at - first) * 110 : 0);
  }

  // The run is at this stage now: the blue ground comes from the stage before it, and the tile
  // clicks when the line has reached it.
  function arrives(row, last, delay) {
    const { tile, sign } = parts(row);
    if (last) {
      // the words of the stage it leaves stay above the ground that goes
      play(last, { zIndex: ["1", "1"] }, { duration: 300 });
      Juice.slide(last, row);
    } else comes(row, { backgroundColor: "transparent" }, { duration: 420 });
    // until then the tile waits as those after it do
    play(tile, { backgroundColor: ["transparent", getComputedStyle(tile).backgroundColor], borderColor: [colour(row, "--line"), getComputedStyle(tile).borderTopColor], color: [colour(row, "--ink-3"), getComputedStyle(tile).color] }, { duration: 110, delay });
    play(tile, { transform: ["none", "scale(.8)"] }, { duration: 80, delay, fill: "none" }).then(() => play(tile, { transform: ["scale(.8)", "none"] }, { duration: 420, easing: SNAP, fill: "none" }));
    if (sign) comes(sign, { opacity: 0 }, { duration: 200, delay });
  }

  // ------------------------------------------------------------------ the end of a run

  // The state in the header: its sign is drawn, its words come up.
  function heads(head) {
    if (!head) return;
    const pill = $(".pill:not(.pill-sim)", head);
    Juice.tick(pill);
    if (pill) Juice.draw($(".ico", pill), { delay: 60, ms: 480 });
    Juice.tick($(".run-status", head));
    // the bright squares were breathing: they come to rest
    const tex = $(".tex", head);
    if (tex && getComputedStyle(tex).display !== "none") comes(tex, { opacity: 0.6 }, { duration: 900, pseudoElement: "::after" });
  }

  // The block that a run ended with takes its place above the stages: they go down, and it opens
  // as they do. The page has its last layout from the first frame.
  function opens(block) {
    const next = block.nextElementSibling;
    if (!next) return;
    const [box, under] = [block.getBoundingClientRect(), next.getBoundingClientRect()];
    if (box.bottom < 0 || box.top > root.innerHeight) return;
    const time = { duration: 460, easing: SEAT };
    const far = under.top - box.top;
    for (let el = next; el; el = el.nextElementSibling) play(el, { transform: [`translateY(${-far}px)`, "none"] }, time);
    play(block, { clipPath: [`inset(0 0 ${box.height}px 0 round 10px)`, "inset(0 0 0 0 round 10px)"] }, { duration: 460, easing: GLIDE });
  }

  // When the front of a light from the left reaches a place, for what waits for it.
  function reach(block, ms, wait) {
    const box = block.getBoundingClientRect();
    const far = Math.hypot(box.width + 80, box.height / 2) + 240;
    return (el) => {
      const at = el.getBoundingClientRect();
      return wait + root.JuiceParts.reaches((at.left - box.left + 40) / far) * ms;
    };
  }

  // The values come out: what the whole product is for. The names are there: they were agreed. The
  // light goes from left to right; where it is, the square that says "it leaves the box" lands, and
  // the value comes out of marks that are no digit and no letter. Amber marks when it left a box and
  // this server verified it, cobalt ones for sample values. Then the line under them; its check is last.
  function values(block, wait) {
    const ms = 960;
    const when = reach(block, ms, wait);
    later(wait, block, () => Juice.light(block, { ms, strength: 1, band: 240 }));
    const rows = $$(".run-values tbody tr", block);
    $$(".figc", block).forEach((cell) => one(cell, $(".fig-v", cell), $(".fig-say", cell), when(cell)));
    rows.forEach((row, i) => one(row, $(".run-v", row), row.lastElementChild, wait + 90 + Math.min(i, 9) * 70));
    function one(place, value, say, delay) {
      play($(".hd", place), { transform: ["translateX(-14px) scale(0)", "translateX(-14px) scale(1.7)", "none"], offset: [0, 0.35, 1] }, { duration: 380, delay: Math.max(0, delay - 60), easing: GLIDE });
      // a short value is worth a slow look; a long one takes no longer than it
      Juice.settle(value, { delay, stride: Math.min(52, Math.max(8, 330 / reads(value).length)) });
      comes(say, { opacity: 0, transform: "translateY(6px)" }, { delay: delay + 200, duration: 320 });
    }
    const line = $(".run-line", block);
    if (!line) return;
    const [said, checked] = [line.firstElementChild, $(".run-line-verified", line)];
    comes(said, { opacity: 0, transform: "translateX(-8px)" }, { delay: wait + 620, duration: 320 });
    if (!checked) return;
    comes(checked, { opacity: 0 }, { delay: wait + 760, duration: 240 });
    Juice.draw($(".ico", checked), { delay: wait + 800, ms: 420 });
  }

  // The bar of the time each stage took is drawn in one go: its parts keep their true lengths.
  function measures(body, delay) {
    const bar = $(".run-segs", body);
    if (!bar) return;
    play(bar, { clipPath: ["inset(0 100% 0 0)", "inset(0)"] }, { delay, duration: 620 });
    Juice.settle($(".run-took b", body), { delay: delay + 340, stride: 22, beat: 40, tone: "ink-3" });
  }

  // No result: the same block opens, a short red light crosses its head, and the stage that stopped
  // says no once. Nothing else moves.
  function stops(block, body) {
    later(160, block, () => Juice.light($(".card-head", block), { ...Juice.SHORT, tone: "red" }));
    comes($(".run-failed-facts", block), { opacity: 0 }, { delay: 60, duration: 260 });
    Juice.draw($(".run-alert .ico", block), { delay: 320, ms: 420 });
    const row = $('.stage-line[data-state="failed"]', body);
    if (row) later(460, row, () => Juice.refuse($(".stage-n", row)));
  }

  // The counter of the sidebar has gone with the run: it is seen to go.
  function leaves(old, now) {
    if (!old || !now || !old.firstElementChild || now.firstElementChild) return;
    const copy = old.firstElementChild.cloneNode(true);
    copy.removeAttribute("aria-label");
    copy.setAttribute("aria-hidden", "true");
    now.append(copy);
    Juice.leave(copy, { y: 0 }).then(() => copy.remove());
  }

  // wait: ms before the light starts. drawer: the page of the running run was there a moment ago.
  function ends(body, wait, drawer) {
    const block = $(".run-output, .run-failed", body);
    if (!block) return;
    if (block.matches(".run-failed")) stops(block, body);
    else {
      values(block, wait);
      measures(body, wait + 300);
    }
    // last: what is above was measured where it will be
    if (drawer) opens(block);
  }

  // ------------------------------------------------------------------ the lists

  const keyOf = (row) => {
    const link = $("a[href]", row);
    return link ? link.getAttribute("href") : "";
  };

  // A run in a list: the bar of the stage it has done fills; when it ends its values come, or why not.
  function rows(old, now) {
    const were = new Map($$(".runs-r", old).map((row) => [keyOf(row), row]));
    for (const row of $$(".runs-r", now)) {
      const was = were.get(keyOf(row));
      if (!was || was.outerHTML === row.outerHTML) continue;
      if (row.dataset.state === "running") Juice.progress(was, row);
      else if (was.dataset.state === "running") Juice.result(row);
    }
  }

  // ------------------------------------------------------------------ when

  document.addEventListener("product:updated", (event) => {
    const { why, pairs, take } = event.detail || {};
    looks();
    if (!pairs || !take) return;
    // a run that moves on in the first second of its page: the page has arrived, and what is put in
    // now does not arrive a second time
    if (why !== "form" && $("#run-body, #runs-list")) delete document.documentElement.dataset.came;
    const pair = (id) => pairs.find(([, now]) => now.id === id) || [];
    const [counted, counts] = pair("nav-runs");
    leaves(counted, counts);
    if (why === "ended") {
      const [old, main] = pairs[0];
      const body = $("#run-body", main);
      if (!body) return;
      take(main);
      take($("#bar-acts"));
      if (Juice.still() || !Juice.once("run-ended")) return;
      heads($("#run-head", main));
      moves($("#run-stages", old), $("#run-stages", main), true);
      ends(body, 170, true);
      Juice.arrive($$("#bar-acts > *"), { y: -5, delay: 120, step: 50 });
      return;
    }
    const [was, is] = pair("run-stages");
    if (is) {
      take(is);
      moves(was, is);
    }
    const [, head] = pair("run-head");
    if (head) {
      take(head);
      Juice.tick($(".run-status", head));
    }
    for (const [old, now] of pairs) {
      if (now.id !== "runs-list") continue;
      const { added } = Juice.changes(old, now);
      const mine = $$(".runs-r", now).filter((row) => !added.some((item) => item.contains(row)));
      mine.forEach(take);
      rows(old, now);
    }
  });

  // The page is there.
  looks();
  const body = $("#run-body");
  const from = before();
  // the same page with another source, or for another plan: what it holds arrives
  if (from && act.navigationType === "push" && from.pathname === location.pathname && from.search !== location.search) {
    Juice.arrive($$(".newrun-month"), { y: 8, step: 40 });
    Juice.arrive($$("#runs-list .runs-r"), { y: 6, step: 22, ms: 260 });
  }
  // only the answer to a start takes the place of New run in the history: a link from there does not
  if (body && from && act.navigationType === "replace" && /\/runs\/new$/.test(from.pathname) && Juice.once("run-started")) {
    if (body.dataset.kind === "live") {
      // it starts: the light goes over the header, and the first stage takes the ground
      const head = $("#run-head");
      later(90, head, () => Juice.light(head, { strength: 1 }));
      Juice.tick($(".pill-now", head));
      Juice.tick($("#nav-runs > *"));
      const now = $(".stage-line[aria-current]", body);
      if (now) arrives(now, null, 260);
    } else {
      // so quick that its values are there already: they come instead of the page
      delete document.documentElement.dataset.came;
      ends(body, 120, false);
    }
  }
})(globalThis);
