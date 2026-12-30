// Snoopy, the product pages: how these pages move: Home, Plans, Data, Activity, Settings, How it works, the help topics.
// Needs juice.js: its top says what each piece is for. On every page: ask first if yours is here.
//
// Home is the page people leave open. What happens on it while they watch:
//   something needs you     the cobalt field comes over what stood there, from its words to its corner;
//                           the title comes out of the cipher; the blocks under it make room
//   it no longer does       the field goes, and what follows takes its place
//   the first plan          the same field comes over the five steps, and the blocks of a plan follow
//   a run ends              its values come out of the cipher, under a light, in "Latest output" or, while
//                           something needs you, in its own row. One that failed: a short red light
//   a stage ends            its bar fills
//   new lines of activity   they come in at the top, the oldest first, and the others go down
// One big thing at a time, in this order, and each once (Juice.once).
//
// Also: a press on what needs you goes through its squares; the mark of the contents of How it works
// follows the pointer; the command that was copied shows itself; the sentence about this browser's
// key arrives when it is known.
(function (root) {
  "use strict";
  const Juice = root.Juice;
  if (!Juice) return;

  const $ = (selector, within) => (within || document).querySelector(selector);
  const $$ = (selector, within) => [...(within || document).querySelectorAll(selector)];
  const words = getComputedStyle(document.documentElement);
  const token = (name, other) => words.getPropertyValue(name).trim() || other;
  const [SEAT, EASE] = [token("--seat", "ease-out"), token("--ease", "ease-out")];

  // From something to what it is at rest. A piece of the kit where there is one.
  function moves(el, frames, time) {
    if (!el || Juice.still()) return Promise.resolve();
    return el.animate(frames, { duration: 320, easing: SEAT, fill: "backwards", ...time }).finished.catch(() => {});
  }
  const inView = (el) => {
    const box = el.getBoundingClientRect();
    return box.height > 0 && box.bottom > 60 && box.top < root.innerHeight;
  };

  // ------------------------------------------------------------------ Home

  const needOf = (part) => $(".home-need", part);
  const runsOf = (part) => new Map($$("tr[data-state]", part).map((row) => [($("a[href]", row) || { getAttribute: () => "" }).getAttribute("href"), row]));

  // The answer of the page to a part that was replaced comes before the next picture: an old part can
  // stand in its place again for as long as it takes to measure it. measure() is called while it does.
  function before(old, now, measure) {
    now.before(old);
    const found = measure(old);
    old.remove();
    return found;
  }

  // The blocks under one that changed its height go to their new place. Only from the top of the page:
  // further down the browser holds what is read where it is. It measures now and gives the move, to be
  // made last: what the kit lays over the page is measured in between, on blocks that stand still.
  function room(pairs, fresh) {
    const main = $("#main");
    if (!main || root.scrollY > 1) return () => {};
    const gap = parseFloat(getComputedStyle(main).rowGap) || 0;
    const takes = (el) => (el.hidden ? 0 : el.getBoundingClientRect().height + gap);
    let by = 0;
    const going = [];
    for (const block of [...main.children]) {
      const pair = pairs.find(([, now]) => now === block);
      if (by && !block.hidden && !fresh.includes(block)) going.push([block, by]);
      if (pair) by += before(pair[0], block, takes) - takes(block);
    }
    return () => {
      for (const [block, from] of going) if (Math.abs(from) > 1) moves(block, { transform: [`translateY(${from}px)`, "none"] }, { duration: 420 });
    };
  }

  // What stood in the place of a block lies under it, as a picture, until it is covered.
  function ghost(old, place, take) {
    const was = old && !old.hidden && old.firstElementChild;
    if (!was) return null;
    const shown = was.matches(".sr-only") ? was.nextElementSibling : was;
    if (!shown) return null;
    for (const el of [shown, ...$$("[id]", shown)]) el.removeAttribute("id");
    shown.classList.add("overview-ghost");
    shown.setAttribute("aria-hidden", "true");
    shown.inert = true;
    place.prepend(shown);
    take(shown); // it is on its way out: nothing in it is news
    return shown;
  }

  // The field comes. juice-overview.css moves its parts while data-lands is there.
  function lands(need, was, take, first) {
    const under = ghost(was, need.parentElement, take);
    need.dataset.lands = "";
    setTimeout(() => delete need.dataset.lands, 1300);
    // the five steps are taller than the field: they go before the blocks that follow come up there
    const [stays, gone] = first ? [160, 380] : [320, 560];
    if (under) moves(under, [{ offset: stays / gone, opacity: 1 }, { offset: 1, opacity: 0 }], { duration: gone, easing: "linear", fill: "both" }).then(() => under.remove());
    const title = $("#home-head h1");
    Juice.settle(title, { stride: 18, beat: 40 });
  }

  // The field goes, or another takes its place: nothing big.
  function gives(was, place, next, take) {
    const gone = ghost(was, place, take);
    if (gone) Juice.leave(gone).then(() => gone.remove());
    Juice.arrive(next, { y: 8, delay: 60, ms: 340 });
  }

  // The values of a run come out of the cipher. where: "Latest output" when it shows this run, else
  // the row. came: that block was not there before.
  function ended(row, card, big, came) {
    if (row.dataset.state !== "completed") {
      if (big) Juice.moment(row, { tone: "red" });
      Juice.result(row, { wash: !big }); // its words are red from the first
      return;
    }
    if (big && card) {
      if (came) Juice.arrive(card, { y: 0 });
      Juice.moment(card, { settle: ".fig-v", arrive: ".fig-say" });
      for (const el of $$(".t-meta, .obj", card)) Juice.flash(el);
    } else if (big) {
      Juice.moment(row, { settle: ".val > b", arrive: ".val > .out" });
    }
    // in the row they follow the card, or are said without the light
    Juice.result(row, { wash: !big, values: Boolean(card) || !big, delay: big ? 420 : 80 });
  }

  // New lines at the top, the oldest of them first; those that were there go down to make room.
  function streams(old, now) {
    const name = (row) => row.textContent.replace(/\s+/g, " ").trim();
    const tops = (part) => {
      const from = part.getBoundingClientRect().top;
      return new Map($$(".act", part).map((row) => [name(row), row.getBoundingClientRect().top - from]));
    };
    if (!inView(now)) return;
    const were = before(old, now, tops);
    const are = tops(now);
    const news = [];
    for (const row of $$(".act", now)) {
      const was = were.get(name(row));
      if (was === undefined) news.push(row);
      else if (Math.abs(was - are.get(name(row))) > 1) moves(row, { transform: [`translateY(${was - are.get(name(row))}px)`, "none"] }, { duration: 420 });
    }
    news.reverse().slice(0, 7).forEach((row, i) => {
      const delay = 90 + i * 80;
      moves(row, [{ offset: 0, opacity: 0, transform: "translateY(-10px)" }], { delay, duration: 380 });
      moves(row, { backgroundColor: [words.getPropertyValue("--blue-wash").trim() || "transparent", getComputedStyle(row).backgroundColor] }, { delay, duration: 1400, easing: "cubic-bezier(.5, 0, .6, 1)" });
      Juice.draw($(".act-mark .ico", row), { delay: delay + 120, ms: 420 });
    });
  }

  // A month that a run has covered, and the bars of days that are new.
  function counted(old, now) {
    const said = (part) => new Set($$(".chart-bar > title", part).map((title) => title.textContent));
    const were = said(old);
    const bars = $$(".chart-bar", now).filter((bar) => $("title", bar) && !were.has($("title", bar).textContent));
    for (const bar of bars) bar.classList.add("is-new");
    if (bars.length) setTimeout(() => bars.forEach((bar) => bar.classList.remove("is-new")), 900);
    const months = (part) => new Map($$(".home-months tbody tr", part).map((row) => [$("th", row).textContent.trim(), $(".home-mark .ico", row)]));
    const marked = months(old);
    for (const [month, sign] of months(now)) if (sign && !marked.get(month)) Juice.draw(sign, { delay: 200 });
  }

  function home(pairs, take) {
    const part = (id) => pairs.find(([, now]) => now.id === id) || null;
    const [needs, latest, runs, activity, data] = ["home-needs", "home-latest", "home-runs", "home-activity", "home-data"].map(part);
    const place = $("#home-needs");
    const [need, was] = [needOf(place), needs && needOf(needs[0])];
    const first = Boolean(needs && $(".home-first", needs[0]) && !$(".home-first", needs[1]));
    const fresh = pairs.filter(([old, now]) => old.hidden && !now.hidden && /^home-(waiting|plans|runs)$/.test(now.id)).map(([, now]) => now);
    const both = $("#main > .home-pair"); // the data makes room for the activity
    if (first && both) fresh.push(both);
    const makeRoom = room(pairs, [...fresh, ...(needs ? [needs[1]] : []), ...(latest ? [latest[1]] : [])]);
    let big = false;

    if (needs && need && !(was && was.id === need.id)) {
      const known = needs[0].querySelector(`#${CSS.escape(need.id)}`);
      const instead = !needs[0].hidden ? needs[0] : latest && latest[0];
      take(need);
      if (!known && inView(need) && Juice.once(`need ${need.id}`)) {
        big = true;
        take($("#home-head h1"));
        lands(need, instead, take, first);
      } else gives(instead, place, [need], take);
    } else if (needs && !need && was && latest && !latest[1].hidden) {
      take(latest[1]);
      gives(needs[0], latest[1], [...latest[1].children], take);
    } else if (needs && !need && was) {
      gives(needs[0], $("#home-head"), [], take); // nothing takes its place: the blocks under it come up
    }

    if (first) {
      // the plan is there: its blocks follow what covered the steps
      for (const block of fresh) take(block);
      Juice.arrive(fresh, { y: 18, delay: need ? 340 : 60, step: 70, ms: 420 });
      const plans = $("#home-plans > .card");
      if (!big && plans && Juice.once("first plan")) Juice.light(plans);
      makeRoom();
      return;
    }

    if (runs) {
      const [old, now] = [runsOf(runs[0]), runsOf(runs[1])];
      const shown = $("#home-latest .home-latest");
      const link = shown && $(".obj[href]", shown);
      if (!old.size && now.size) {
        // the first run: the table takes the place of a sentence
        take($(".card", runs[1]));
        Juice.arrive($(".table-wrap", runs[1]), { y: 6 });
        for (const row of now.values()) Juice.flash(row, "wash");
      }
      for (const [href, row] of now) {
        const known = old.get(href);
        if (row.dataset.state === "running") {
          if (known) Juice.progress(known, row);
          continue;
        }
        if (known && known.dataset.state !== "running") break; // newest first: the rest is older
        if (known) take(row); // one that is new as well still enters, as any row
        const card = link && link.getAttribute("href") === href && inView(shown) ? shown : null;
        const loud = !big && inView(card || row) && Juice.once(`ended ${href}`);
        if (loud && card) take(card);
        ended(row, card, loud, latest && latest[0].hidden);
        big = big || loud;
      }
    }
    if (activity && !activity[0].hidden) {
      take(activity[1]);
      streams(...activity);
    }
    if (data) counted(...data);
    makeRoom();
  }

  document.addEventListener("product:updated", (event) => {
    const { why, pairs, take } = event.detail || {};
    if (why !== "refresh" || !pairs || !take || Juice.still() || !$("#home-head")) return;
    home(pairs, take);
  });

  // A press on what needs you goes out through its squares, from where it was given.
  let pressed = 0;
  function through(block, from) {
    if (performance.now() - pressed < 500) return;
    pressed = performance.now();
    Juice.light(block, { ...Juice.SHORT, from });
  }
  document.addEventListener("pointerdown", (event) => {
    const block = event.button === 0 && event.pointerType !== "touch" && event.target instanceof Element && event.target.closest(".home-need");
    if (block) through(block, event);
  }, { passive: true });
  document.addEventListener("click", (event) => {
    const block = event.target instanceof Element && event.target.closest(".home-need");
    // a finger that scrolled is no press; Enter has no place of its own
    if (block) through(block, event.detail ? event : $(".btn", block));
  });

  // ------------------------------------------------------------------ How it works

  // One mark for the whole list: it goes from the line it was on to the one that is reached.
  let marked = null;
  let left = 0;
  function reach(event) {
    const link = event.target instanceof Element ? event.target.closest(".plain-toc a") : null;
    if (link === marked) return;
    const from = marked && marked.isConnected && performance.now() - left < 400 ? marked : null;
    if (marked) left = performance.now();
    if (!link) return;
    if (from && !Juice.still()) {
      const [a, b] = [from.getBoundingClientRect(), link.getBoundingClientRect()];
      link.animate({ transform: [`translateY(${a.top - b.top}px)`, "none"], height: [`${a.height}px`, `${b.height}px`], opacity: [1, 1] }, { duration: 220, easing: EASE, pseudoElement: "::after" });
    }
    marked = link;
    left = performance.now();
  }
  document.addEventListener("pointerover", (event) => {
    if ($(".plain-toc")) reach(event);
  }, { passive: true });
  document.addEventListener("focusin", (event) => {
    if ($(".plain-toc")) reach(event);
  });

  // The command that was copied shows itself. ui.js says so on the button.
  document.addEventListener("click", (event) => {
    const button = event.target instanceof Element && event.target.closest(".plain-cmd [data-copy-text]");
    if (!button || button.dataset.copied !== undefined || Juice.still()) return;
    const seen = new MutationObserver(() => {
      seen.disconnect();
      if (button.dataset.copied !== undefined) Juice.flash($("pre code", button.closest(".plain-cmd")));
    });
    seen.observe(button, { attributes: true, attributeFilter: ["data-copied"] });
    setTimeout(() => seen.disconnect(), 2000);
  });

  // ------------------------------------------------------------------ Settings

  // The sentence about this browser's key is written by pages/sign.js when it has looked: it arrives
  // then, and again only when it says something else.
  function watchKey() {
    const section = $("#signing-key");
    const text = section && $("[data-key-text]", section);
    if (!text) return;
    const forget = $("[data-forget]", section);
    let said = text.textContent.trim();
    let held = Boolean(forget && !forget.hidden);
    new MutationObserver(() => {
      const now = text.textContent.trim();
      if (now !== said) {
        const lines = $$("p", text);
        // while the block itself is on its way in, what is laid over the page would miss it
        const comes = "came" in document.documentElement.dataset;
        if (!comes) Juice.settle(lines[0], { stride: 5, beat: 34 });
        Juice.arrive(comes ? lines : lines.slice(1), { y: 5, delay: comes ? 60 : 160, step: 50 });
        said = now;
      }
      const holds = Boolean(forget && !forget.hidden);
      if (holds && !held) Juice.arrive(forget, { x: 10, y: 0, delay: 220 });
      held = holds;
    }).observe(text, { childList: true });
  }
  watchKey();
})(globalThis);
