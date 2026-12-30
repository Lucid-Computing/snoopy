// Snoopy, the product pages: a form that is sent without leaving the page, and the parts of
// a page that change by themselves. Without this script the same forms post and the same pages
// show the same facts after a reload.
//
//   <main>                              replaced by the answer's after a form[data-flow]
//   <form data-flow data-failed="...">  sent in place; the sentence for a network failure
//   <form data-replace>                 its answer takes the place of this step of the history
//   <button data-busy="Connecting">     the words of the button while its form is on its way
//   data-live, with an id               replaced at a refresh when its HTML differs
//   data-keep                           a live part that holds one of these is never replaced
//   <body data-refresh="30">            seconds between two refreshes
//   id="version-head" data-seen="..."   what the reader saw of the version: sent as ?seen=
//   id="run-body" data-kind="live"      when the kind changes, the whole <main> is replaced
//   data-said                           in a form or a dialog: where a refusal is written
//   id="message"                        the answer of the last act
//
// After a replacement the document gets the event "product:updated". The other scripts
// listen on the document, so nothing is wired again. Its detail says what happened, for
// juice.js: why ("refresh", "form", "ended"), pairs ([old, new] for each part replaced), and
// for a form its action and whether the answer is another page (moved).
//
// A form's answer: the server gives 200 and the header X-Flow-Location where it would
// redirect a plain form, because a script cannot read the fragment of a redirect.
//
// The decisions are functions in globalThis.FlowParts, for Node (tests/product/product.cjs).
(function (root) {
  "use strict";

  const FAILED = "The server did not answer. Try again.";
  const LONGEST = 60; // seconds between two tries while the server does not answer

  // ------------------------------------------------------------------ decisions

  const TYPED = ["text", "url", "search", "email", "number"];

  function filled(field) {
    if (field.tagName === "TEXTAREA") return field.value !== "";
    if (field.type === "radio" || field.type === "checkbox") return field.checked !== field.defaultChecked;
    return TYPED.includes(field.type) && field.value !== field.defaultValue;
  }

  // The disclosure with this id in what will be shown, when the focus is on the line of one: the
  // same line can have the focus back.
  function sameFold(active, now) {
    const fold = active && active.localName === "summary" && active.parentNode;
    return fold && fold.id && now ? [...now.querySelectorAll("details[id]")].find((item) => item.id === fold.id) : null;
  }

  // Would a replacement take something from the reader? The focus, what they typed or chose, a
  // menu they opened, or a part that says to keep it.
  function held(element, active, now) {
    if (active && element.contains(active) && !sameFold(active, now)) return true;
    if (element.hasAttribute("data-keep") || element.querySelector("[data-keep], details[data-menu][open]")) return true;
    return [...element.querySelectorAll("textarea, input")].some(filled);
  }

  // The disclosures of `now` as the reader left those of `old`. The stage a run arrives at opens,
  // and the one it leaves closes: there the answer decides.
  function keepOpen(old, now) {
    const were = new Map([...old.querySelectorAll("details[id]")].map((item) => [item.id, item]));
    for (const item of now.querySelectorAll("details[id]")) {
      const was = were.get(item.id);
      if (was && was.getAttribute("aria-current") === item.getAttribute("aria-current")) item.open = was.open;
    }
  }

  // The live elements to replace, as [old, new] pairs. An element that the answer lacks stays,
  // and so does one inside an element that is replaced whole. `pointed`: is the pointer on it?
  function changes(page, next, active, pointed = () => false) {
    const pairs = [];
    for (const old of page.querySelectorAll("[data-live]")) {
      const now = old.id && next.getElementById(old.id);
      if (!now || pairs.some(([whole]) => whole.contains(old))) continue;
      // The reader still has what they opened: the answer names what it is by now.
      if (old.dataset.seen) now.dataset.seen = old.dataset.seen;
      keepOpen(old, now);
      if (now.outerHTML !== old.outerHTML && !held(old, active, now) && !pointed(old)) pairs.push([old, now]);
    }
    return pairs;
  }

  // A run that ended has another page at the same address.
  function ended(page, next) {
    const [was, is] = [page.getElementById("run-body"), next.getElementById("run-body")];
    return Boolean(was && is && was.dataset.kind !== is.dataset.kind);
  }

  // The address to ask for at a refresh, without its fragment.
  function refreshAddress(href, seen) {
    const at = new URL(href);
    if (seen) at.searchParams.set("seen", seen);
    return at.pathname + at.search;
  }

  // An address of this server as a URL, else null. Nothing here ever leaves the server.
  function own(href, here) {
    try {
      const at = new URL(href, here);
      return at.origin === new URL(here).origin ? at : null;
    } catch {
      return null;
    }
  }

  const wait = (seconds, failures) => Math.min(LONGEST, seconds * 2 ** failures);

  // Does the answer of a form take the place of this step of the history? When it is this page
  // again, or when going back to the form would show it a second time.
  const replaces = (from, to, asked) => asked || from.pathname === to.pathname;

  // The stylesheets and scripts that a page needs and this document has not loaded. Only
  // <main> is replaced, so such a page is opened instead of drawn here. The inks of a seal
  // travel inside <main>, next to the block that wears them.
  function missing(page, next) {
    const named = (from) =>
      [...from.querySelectorAll("link[rel=stylesheet], script[src]")]
        .map((item) => (item.getAttribute("href") || item.getAttribute("src")).split("?")[0])
        .filter((name) => !name.startsWith("/inks/"));
    const loaded = new Set(named(page));
    return named(next).filter((name) => !loaded.has(name));
  }

  // What a refused form's page says, and the name of the field it is about.
  function refusal(next, form) {
    const words = (item) => (item ? item.textContent.trim() : "");
    for (const same of next.querySelectorAll("form")) {
      if (same.getAttribute("action") !== form.getAttribute("action")) continue;
      const field = same.querySelector("[aria-invalid=true]");
      const beside = field && next.getElementById(field.getAttribute("aria-describedby") || "");
      if (words(beside)) return { text: words(beside), name: field.name };
      const said = [...same.querySelectorAll("[data-said]")].find(words);
      if (said) return { text: words(said), name: "" };
    }
    const said = [...next.querySelectorAll("dialog[open] [data-said]")].find(words);
    return { text: words(said) || words(next.getElementById("message")), name: "" };
  }

  root.FlowParts = { held, keepOpen, changes, ended, refreshAddress, own, wait, replaces, missing, refusal };

  if (typeof document === "undefined") return;

  // ------------------------------------------------------------------ the page

  const $ = (selector, within) => (within || document).querySelector(selector);
  const updated = (detail) => document.dispatchEvent(new CustomEvent("product:updated", { detail }));
  const read = async (response) => new DOMParser().parseFromString(await response.text(), "text/html");
  const isPage = (response) => (response.headers.get("content-type") || "").startsWith("text/html");
  const here = () => location.pathname + location.search;
  // On Home a card under the pointer waits: nobody presses the wrong one.
  const pointed = (element) => location.pathname === "/" && element.matches(":hover");

  let drawn = here(); // what <main> shows; the address may name a page that is not drawn yet
  let turn = 0; // counts the forms sent: a refresh that a form overtook is dropped
  let sending = 0;

  function icon(name) {
    const space = "http://www.w3.org/2000/svg";
    const drawing = document.createElementNS(space, "svg");
    const use = document.createElementNS(space, "use");
    drawing.setAttribute("class", "ico");
    drawing.setAttribute("width", "20");
    drawing.setAttribute("height", "20");
    drawing.setAttribute("aria-hidden", "true");
    use.setAttribute("href", `#i-${name}`);
    drawing.append(use);
    return drawing;
  }

  // The answer of the last act, under the title: the markup of ui.message. tone: ok, error.
  function message(tone, text) {
    let place = $("#message");
    if (!place) {
      const title = $("main h1");
      if (!title) return null;
      place = document.createElement("div");
      place.id = "message";
      place.tabIndex = -1;
      title.after(place);
    }
    const bad = tone === "error";
    const words = document.createElement("div");
    words.className = "message-text";
    const said = document.createElement("span");
    said.textContent = text;
    words.append(said);
    place.className = bad ? "message message-error" : "message";
    place.setAttribute("role", bad ? "alert" : "status");
    place.replaceChildren(icon(bad ? "alert" : "check-disc"), words);
    return place;
  }

  function announce(text) {
    const place = $("#announce");
    if (!place) return;
    place.textContent = "";
    setTimeout(() => {
      place.textContent = text;
    }, 50);
  }

  const labels = new WeakMap();

  function busy(button, text) {
    if (!button || labels.has(button)) return;
    const juice = text && root.Juice;
    const width = juice && button.getBoundingClientRect().width;
    labels.set(button, [...button.childNodes]);
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    if (text) button.replaceChildren(text);
    if (juice) juice.widens(button, width);
  }

  function idle(button) {
    if (!button || !labels.has(button)) return;
    button.replaceChildren(...labels.get(button));
    labels.delete(button);
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }

  // The address changed and the page did not: ui.js says so when the panel or a dialog did it.
  function settle() {
    drawn = here();
  }

  // ------------------------------------------------------------------ refresh

  const seconds = () => Number(document.body.dataset.refresh) || 30;
  let failures = 0;

  // What turns or breathes without end goes on from where it was: a new element would begin
  // again from its first frame. The answer is called with the element that took its place.
  function loops(old) {
    const running = (element) =>
      (element.getAnimations ? element.getAnimations({ subtree: true }) : [])
        .filter((one) => one.animationName && one.effect.getTiming().iterations === Infinity)
        .map((one) => {
          const { target, pseudoElement } = one.effect;
          const place = target.closest("[id]");
          return [`${one.animationName} ${pseudoElement || ""} ${place ? place.id : ""}`, one];
        });
    const were = new Map(running(old).map(([name, one]) => [name, one.currentTime]));
    return (now) => {
      if (!were.size) return;
      for (const [name, one] of running(now)) if (were.has(name)) one.currentTime = were.get(name);
    };
  }

  function replaceLive(next) {
    const active = document.activeElement;
    const pairs = changes(document, next, active, pointed);
    for (const [old, now] of pairs) {
      const fold = old.contains(active) && sameFold(active, now);
      const goOn = loops(old);
      old.replaceWith(document.adoptNode(now));
      goOn(now);
      if (fold) fold.querySelector("summary").focus({ preventScroll: true });
    }
    return pairs;
  }

  function takeFrame(next) {
    if (next.title) document.title = next.title;
    if (next.body && next.body.dataset.refresh) document.body.dataset.refresh = next.body.dataset.refresh;
  }

  // The whole content, at the same address: no step of the history, no scroll. A focus that
  // was inside goes to the content.
  function replaceMain(next) {
    const [old, main] = [$("main"), $("main", next)];
    if (!old || !main || missing(document, next).length) {
      location.reload();
      return [];
    }
    const inside = old.contains(document.activeElement);
    keepOpen(old, main);
    old.replaceWith(document.adoptNode(main));
    const pairs = replaceLive(next); // the live parts outside <main>
    if (inside) focusOn(main);
    return [[old, main], ...pairs];
  }

  function focusOn(element, scroll = false) {
    if (!element.hasAttribute("tabindex")) element.tabIndex = -1;
    element.focus({ preventScroll: !scroll });
  }

  async function refresh() {
    if (document.hidden || sending || $("dialog[open]")) return;
    const mine = turn;
    const asked = here();
    const head = $("#version-head");
    let response;
    try {
      response = await fetch(refreshAddress(location.href, head && head.dataset.seen), {
        credentials: "same-origin",
        headers: { Accept: "text/html" },
      });
    } catch {
      failures += 1;
      return;
    }
    if (!response.ok || !isPage(response)) {
      failures += 1;
      return;
    }
    failures = 0;
    const at = own(response.url || location.href, location.href);
    if (!at) return;
    if (at.pathname !== location.pathname) {
      // A connection that needs nothing more leads to its plan. Any other page stays: a person
      // who is signed out, or whose page is gone, learns it at the next click.
      if (location.pathname.startsWith("/connect/") && at.pathname.startsWith("/plans/")) location.replace(at.href);
      return;
    }
    const next = await read(response);
    // Read again: the reader may have opened a dialog, sent a form or gone back meanwhile.
    if (mine !== turn || sending || $("dialog[open]") || here() !== asked) return;
    if (ended(document, next)) {
      const pairs = replaceMain(next);
      takeFrame(next);
      updated({ why: "ended", pairs });
      return;
    }
    takeFrame(next);
    const told = tell(next);
    const pairs = replaceLive(next);
    if (pairs.length || told) updated({ why: "refresh", pairs });
  }

  // What the page has to say since it was opened, as "Connected. Version 1 is built.". A
  // message that stands there stays.
  function tell(next) {
    const [place, now] = [$("#message"), $("#message", next)];
    if (!place || !now || place.textContent.trim() || !now.textContent.trim()) return false;
    place.replaceWith(document.adoptNode(now));
    return true;
  }

  let timer = 0;

  function later() {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        await refresh();
      } finally {
        later();
      }
    }, wait(seconds(), failures) * 1000);
  }

  // ------------------------------------------------------------------ forms

  const fieldsOf = (form) => [...form.querySelectorAll("textarea, input")].filter((field) => field.type !== "hidden");

  // What an earlier answer said beside this form goes when it is sent again.
  function forget(form) {
    for (const place of form.querySelectorAll("[data-said]")) place.textContent = "";
    for (const field of form.querySelectorAll("[aria-invalid=true]")) {
      const beside = document.getElementById(field.getAttribute("aria-describedby") || "");
      field.removeAttribute("aria-invalid");
      if (beside && beside.matches(".error")) {
        field.removeAttribute("aria-describedby");
        beside.remove();
      }
    }
  }

  // The answer to a refused or lost form: beside its field, else in its form or dialog, else
  // under the title. What was typed stays.
  function complain(form, text, name = "") {
    const field = name && fieldsOf(form).find((one) => one.name === name);
    if (field) {
      const hint = document.getElementById(field.getAttribute("aria-describedby") || "");
      if (hint) hint.remove();
      const said = document.createElement("p");
      const words = document.createElement("span");
      words.textContent = text;
      said.className = "error";
      said.id = `${field.id || name}-error`;
      said.setAttribute("role", "alert");
      said.append(words);
      field.after(said);
      field.setAttribute("aria-invalid", "true");
      field.setAttribute("aria-describedby", said.id);
      field.focus();
      return;
    }
    const dialog = form.closest("dialog");
    if (!dialog && !fieldsOf(form).length) {
      const place = message("error", text);
      if (place) place.focus();
      return;
    }
    let place = $("[data-said]", form) || (dialog && $("[data-said]", dialog));
    if (!place) {
      place = document.createElement("p");
      place.dataset.said = "";
      place.className = "said";
      place.setAttribute("role", "alert");
      form.append(place);
    }
    place.textContent = text;
    focusOn(place, true);
  }

  const where = (field) => `${field.form ? field.form.getAttribute("action") : ""} ${field.name}`;

  // Text in the other fields of the page, kept across a replacement when its form is there.
  function unsent(form) {
    return [...document.querySelectorAll("main textarea")]
      .filter((field) => field.value !== "" && field.form !== form)
      .map((field) => [where(field), field.value]);
  }

  // The items of the sidebar that name the page we are on.
  function mark(next) {
    const now = new Set([...next.querySelectorAll("nav a[aria-current]")].map((a) => a.getAttribute("href")));
    for (const a of document.querySelectorAll("nav a")) {
      if (a.closest("main")) continue;
      if (now.has(a.getAttribute("href"))) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    }
  }

  // The breadcrumb stands above <main>.
  function trail(next) {
    const [old, now] = [$(".topbar"), $(".topbar", next)];
    if (old && now) old.replaceWith(document.adoptNode(now));
  }

  // folds: the answer to "Resolve", whose thread stays folded.
  function show(next, at, typed, asked, folds, action) {
    const main = $("main", next);
    if (!main || !$("main") || missing(document, next).length) {
      if (replaces(location, at, asked)) location.replace(at.href);
      else location.assign(at.href);
      return;
    }
    const moved = at.pathname !== location.pathname;
    if (!moved) keepOpen($("main"), main);
    mark(next);
    trail(next);
    const old = $("main");
    old.replaceWith(document.adoptNode(main));
    const pairs = [[old, main], ...replaceLive(next)]; // the live parts outside <main>
    takeFrame(next);
    if (replaces(location, at, asked)) history.replaceState(null, "", at.href);
    else history.pushState(null, "", at.href);
    drawn = here();
    for (const field of document.querySelectorAll("main textarea")) {
      const kept = typed.find(([place]) => place === where(field));
      if (kept && field.value === "") field.value = kept[1];
    }
    updated({ why: "form", action, moved, pairs });
    const target = at.hash.length > 1 && document.getElementById(decodeURIComponent(at.hash.slice(1)));
    if (target && target.tagName === "DETAILS" && !folds) target.open = true;
    // An answer may stand on the line of its button: then that is what was said.
    const said = [$("#message"), at.searchParams.has("m") && $("main .check-line [role=status]")].find(
      (place) => place && place.textContent.trim(),
    );
    if (target) target.scrollIntoView({ block: "center" });
    else if (moved) root.scrollTo(0, 0);
    // The focus stays where the reader is: what was said above is read out from the status line.
    if (target && said) announce(said.textContent.trim());
    focusOn(target || said || $("main"), Boolean(said) && !target);
    later(); // a page that waits on work asks sooner
  }

  async function send(form, button) {
    if (sending) return;
    sending += 1;
    turn += 1;
    const typed = unsent(form);
    const body = new URLSearchParams(new FormData(form));
    if (button && button.name) body.append(button.name, button.value);
    forget(form);
    busy(button, button && button.dataset.busy);
    const lost = form.dataset.failed || FAILED;
    try {
      const sent = await fetch(form.getAttribute("action") || here(), {
        method: "POST",
        body,
        credentials: "same-origin",
        headers: { "X-Flow": "1", Accept: "text/html" },
      });
      if (sent.status === 401) {
        location.assign(`/login?next=${encodeURIComponent(here())}`);
        return;
      }
      const next = sent.headers.get("X-Flow-Location");
      if (sent.ok && next !== null) {
        let at = own(next, location.href);
        if (!at) throw new Error("another server");
        const answer = await fetch(at.pathname + at.search, {
          credentials: "same-origin",
          headers: { Accept: "text/html" },
        }).catch(() => null);
        // What was sent is stored. When its page cannot be read here, let the browser try.
        const last = answer && own(answer.url || at.href, location.href);
        if (!answer || !answer.ok || !isPage(answer) || !last || last.pathname === "/login") {
          location.assign(at.href);
          return;
        }
        if (last.pathname + last.search !== at.pathname + at.search) at = last;
        show(await read(answer), at, typed, form.dataset.replace !== undefined, /\/resolve$/.test(form.getAttribute("action")), form.getAttribute("action"));
        return;
      }
      if (isPage(sent)) {
        const why = refusal(await read(sent), form);
        complain(form, why.text || lost, why.name);
        return;
      }
      const said = await sent.json().catch(() => null);
      complain(form, (said && said.message) || lost);
    } catch {
      complain(form, lost);
    } finally {
      sending -= 1;
      idle(button);
    }
  }

  // ------------------------------------------------------------------ events

  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (event.defaultPrevented || !form.matches("form[data-flow]")) return;
    if ((form.getAttribute("method") || "").toLowerCase() !== "post") return;
    event.preventDefault();
    send(form, event.submitter || $("button[type=submit], button:not([type])", form));
  });
  // Back and Forward: the side panel answers an address that differs only by it, and the explorer
  // of a plan (pages/works.js) one that names another of its items.
  root.addEventListener("popstate", () => {
    if (root.Panel && root.Panel.go(location.href)) settle();
    else if (root.Works && root.Works.go(location.href)) settle();
    else if (here() !== drawn) location.reload();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    refresh();
    later();
  });

  root.Flow = { refresh, message, busy, idle, settle };
  later();
})(globalThis);
