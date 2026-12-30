// Snoopy, the product pages: the theme, menus, the narrow sidebar, dialogs, the side panel
// (steps and help), disclosures opened by an address, copy, and the arrow keys of tabs.
// Nothing else: forms and live updates are flow.js, a page's own behaviour is in pages/.
// Nothing is animated from here: juice.js is told what happens (moves), and may be missing.
//
// Every listener is on the document, so content replaced by flow.js keeps working.
// The hooks, all data attributes:
//
//   data-theme-set="dark|light|system"  a button of the form that posts to /theme
//   <details data-menu>                 a menu or a picker: one open at a time
//   data-nav-toggle                     the menu button of the narrow sidebar
//   data-dialog="<id>"                  a link to ?dialog=<id>: opens that <dialog> in place
//   data-close                          closes the dialog or the panel it is in
//   data-panel                          a link to ?step=<id>: opens the side panel with the
//                                       #panel-body of that address
//   data-help="<topic>" data-entry      a help link: opens the side panel with /help/<topic>
//   data-copy="<id>"                    copies that element's text (or a field's value)
//   data-copy-text="<text>"             copies the text itself
//   data-copy-link="<path>"             copies the path written out as a full address
//
// Scripts talk through three objects: Flow (flow.js), Panel (here), Sign (pages/sign.js).
// When one is missing the others work without it.
//
// The decisions are plain functions in globalThis.UiParts, for Node (tests/product/ui.cjs).
(function (root) {
  "use strict";

  const THEMES = ["dark", "light", "system"];

  // ------------------------------------------------------------------ decisions

  const themeOf = (value) => (THEMES.includes(value) ? value : null);

  // The colour schemes a theme allows: what <meta name="color-scheme"> says.
  const schemeOf = (theme) => (theme === "light" ? "light" : theme === "system" ? "light dark" : "dark");

  // What an address asks of the side panel: a step of the diagram (?step=), a help topic
  // (#help=), or nothing.
  function wanted(href, here) {
    let at;
    try {
      at = new URL(href, here);
    } catch {
      return null;
    }
    if (at.origin !== new URL(here).origin) return null;
    const help = /^#help=([a-z0-9-]{1,64})$/.exec(at.hash);
    if (help) return { kind: "help", key: help[1], from: `/help/${help[1]}`, address: at.pathname + at.search + at.hash };
    const step = at.searchParams.get("step");
    if (step) return { kind: "step", key: step, from: at.pathname + at.search, address: at.pathname + at.search };
    return null;
  }

  // The page an address shows, whatever its panel: the path and the query without step and m.
  function pageKey(href, here) {
    const at = new URL(href, here);
    at.searchParams.delete("step");
    at.searchParams.delete("m"); // the answer of the last act: the same page
    return at.pathname + at.search;
  }

  // The address of the same page with the panel closed.
  function without(href, here) {
    const at = new URL(href, here);
    at.searchParams.delete("step");
    const hash = /^#help=/.test(at.hash) ? "" : at.hash;
    return at.pathname + at.search + hash;
  }

  // One panel at a time. The state is what it shows and whether opening it added a step to
  // the history. by: "click" (a link of the page) or "address" (a load, Back, Forward).
  // The answer says what to do with the history: push, replace, back or none.
  const PANEL_SHUT = { ask: null, pushed: false };

  function panelOpen(state, ask, by) {
    if (by === "address") return { state: { ask, pushed: state.ask ? state.pushed : false }, history: "none" };
    // a second one replaces the first, and its step: one Back still closes the panel
    if (state.ask) return { state: { ask, pushed: state.pushed }, history: "replace" };
    return { state: { ask, pushed: true }, history: "push" };
  }

  function panelShut(state, by) {
    if (!state.ask) return { state, history: "none" };
    if (by === "address") return { state: PANEL_SHUT, history: "none" };
    return { state: PANEL_SHUT, history: state.pushed ? "back" : "replace" };
  }

  // One dialog at a time, never over another. When it closes, the focus returns to what
  // opened it.
  function dialogs() {
    let shown = null;
    let opener = null;
    return {
      open(dialog, from) {
        if (shown && shown !== dialog && shown.open) shown.close();
        shown = dialog;
        opener = from || null;
        if (dialog.open) dialog.close(); // drawn open by the server: it becomes modal
        dialog.showModal();
        return dialog;
      },
      closed(dialog) {
        if (dialog !== shown) return null; // an earlier one, closed to make room
        const back = opener;
        shown = null;
        opener = null;
        if (back && back.isConnected !== false && typeof back.focus === "function") back.focus();
        return back;
      },
      current: () => shown,
    };
  }

  // What a copy button copies. A path is written out as a full address.
  function copied(button, find, here) {
    const data = button.dataset;
    if (data.copyLink !== undefined) return new URL(data.copyLink, here).href;
    if (data.copyText !== undefined) return data.copyText;
    const source = data.copy ? find(data.copy) : null;
    if (!source) return null;
    return "value" in source && typeof source.value === "string" ? source.value : source.textContent;
  }

  root.UiParts = { THEMES, themeOf, schemeOf, wanted, pageKey, without, panelOpen, panelShut, PANEL_SHUT, dialogs, copied };
  if (typeof document === "undefined") return;

  // ------------------------------------------------------------------ the page

  const html = document.documentElement;
  html.classList.add("js");
  const $ = (selector, within) => (within || document).querySelector(selector);
  const closest = (event, selector) => (event.target instanceof Element ? event.target.closest(selector) : null);
  // Says to juice.js what just happened. The page has changed already, or will not wait for it.
  const moves = (name, ...what) => root.Juice && typeof root.Juice[name] === "function" && root.Juice[name](...what);
  const settle = () => root.Flow && typeof root.Flow.settle === "function" && root.Flow.settle();

  function say(text) {
    const place = document.getElementById("announce");
    if (!place) return;
    place.textContent = "";
    setTimeout(() => {
      place.textContent = text;
    }, 50);
  }

  // ------------------------------------------------------------------ theme
  // The page changes at once. The same form, sent in the background, keeps the choice in the
  // cookie the server reads for the next page. Without this script the form posts.
  function setTheme(button) {
    const theme = themeOf(button.dataset.themeSet);
    if (!theme) return false;
    const change = () => {
      html.dataset.theme = theme;
      const meta = $('meta[name="color-scheme"]');
      if (meta) meta.setAttribute("content", schemeOf(theme));
      for (const other of document.querySelectorAll("[data-theme-set]")) {
        other.setAttribute("aria-pressed", String(other.dataset.themeSet === theme));
      }
    };
    if (root.Juice && html.dataset.theme !== theme) root.Juice.turn(button, change);
    else change();
    const form = button.closest("form");
    if (form && root.fetch) {
      fetch(form.action, {
        method: "POST",
        body: new URLSearchParams({ theme }),
        credentials: "same-origin",
        redirect: "manual",
      }).catch(() => {});
    }
    return true;
  }

  // ------------------------------------------------------------------ menus
  const openMenus = () => document.querySelectorAll("details[data-menu][open]");

  function closeMenus(except, refocus) {
    for (const menu of openMenus()) {
      if (menu === except) continue;
      const held = menu.contains(document.activeElement);
      menu.open = false;
      if (refocus && held) $("summary", menu).focus();
    }
  }

  // A long list opens at the line that is chosen.
  document.addEventListener(
    "toggle",
    (event) => {
      const menu = event.target;
      if (!(menu instanceof Element) || !menu.matches("details[data-menu][open]")) return;
      const list = $(".menu-pop", menu);
      const chosen = list && $(".menu-item[aria-current]", list);
      if (!chosen || list.scrollHeight <= list.clientHeight) return;
      list.scrollTop = chosen.offsetTop - (list.clientHeight - chosen.offsetHeight) / 2;
    },
    true,
  );

  // ------------------------------------------------------------------ the narrow sidebar
  function setNav(open) {
    const button = $("[data-nav-toggle]");
    if (open) document.body.dataset.nav = "open";
    else delete document.body.dataset.nav;
    if (button) button.setAttribute("aria-expanded", String(open));
  }

  // ------------------------------------------------------------------ dialogs
  const shownDialogs = dialogs();

  function openDialog(dialog, from) {
    if (typeof dialog.showModal !== "function") return false;
    closePanel("click");
    shownDialogs.open(dialog, from);
    const first = $("[autofocus]", dialog) || $(`#${CSS.escape(dialog.id)}-title`, dialog);
    if (first) first.focus();
    moves("opens", dialog, from);
    return true;
  }

  // A dialog the server drew open (?dialog=<id>) becomes modal. Closing it takes the word out
  // of the address, so that a reload does not open it again.
  function adoptDialogs() {
    const drawn = $("dialog.dialog[open]:not(:modal)");
    if (drawn && typeof drawn.showModal === "function") {
      shownDialogs.open(drawn, null);
      drawn.dataset.drawn = "";
    }
  }

  document.addEventListener(
    "close",
    (event) => {
      const dialog = event.target;
      if (!(dialog instanceof HTMLDialogElement)) return;
      if (dialog.open) return; // the server drew it, and it was shown again as a modal one
      shownDialogs.closed(dialog);
      if (dialog.dataset.drawn !== undefined) {
        delete dialog.dataset.drawn;
        const at = new URL(location.href);
        if (at.searchParams.has("dialog")) {
          at.searchParams.delete("dialog");
          history.replaceState(history.state, "", at.pathname + at.search + at.hash);
          settle();
        }
      }
    },
    true,
  );

  // A dialog that is busy (aria-busy="true", while a signature is on its way) stays open.
  document.addEventListener(
    "cancel",
    (event) => {
      const dialog = event.target;
      if (dialog instanceof HTMLDialogElement && dialog.getAttribute("aria-busy") === "true") event.preventDefault();
    },
    true,
  );

  // ------------------------------------------------------------------ the side panel
  const host = document.getElementById("panel");
  let panel = PANEL_SHUT;
  let panelOpener = null;
  let returning = null; // what opened the panel, while the address goes back to the one before it
  let page = pageKey(location.href, location.href);
  let asked = 0;
  const inPanel = (element) => Boolean(host && host.contains(element));

  function light(ask) {
    for (const link of document.querySelectorAll("[data-panel]")) {
      const its = wanted(link.getAttribute("href") || "", location.href);
      if (ask && its && its.kind === ask.kind && its.key === ask.key) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    }
  }

  function fill(body, ask, entry) {
    const first = host.hidden;
    host.replaceChildren(body);
    host.hidden = false;
    host.dataset.kind = ask.kind;
    light(ask);
    const inside = entry && body.querySelector(`#${CSS.escape(entry)}`);
    if (inside) reveal(inside);
    const title = $("#panel-title", body) || body;
    if (!title.hasAttribute("tabindex")) title.setAttribute("tabindex", "-1");
    title.focus({ preventScroll: true });
    if (inside) {
      inside.classList.add("is-asked");
      inside.scrollIntoView({ block: "center" });
    }
    moves("shows", host, first);
  }

  async function load(ask, entry) {
    const mine = ++asked;
    host.setAttribute("aria-busy", "true");
    try {
      const answer = await fetch(ask.from, { credentials: "same-origin", headers: { Accept: "text/html" } });
      if (!answer.ok) throw new Error(String(answer.status));
      const read = new DOMParser().parseFromString(await answer.text(), "text/html");
      const body = read.getElementById("panel-body");
      if (!body) throw new Error("no panel");
      if (mine !== asked) return; // a later one was asked meanwhile
      fill(document.importNode(body, true), ask, entry);
    } catch {
      if (mine !== asked) return;
      // The panel cannot be drawn here: the same thing, as a page.
      location.assign(ask.kind === "help" ? `/how-it-works#${entry || ask.key}` : ask.address);
    } finally {
      if (mine === asked) host.removeAttribute("aria-busy");
    }
  }

  function openPanel(ask, by, from, entry) {
    if (!host) return false;
    const next = panelOpen(panel, ask, by);
    panel = next.state;
    if (from) panelOpener = from;
    // the word asked for is kept beside the address, for a reload and for Forward
    if (by === "address" && !entry) entry = (history.state && history.state.entry) || null;
    if (next.history === "push") history.pushState({ panel: true, entry }, "", ask.address);
    if (next.history === "replace") history.replaceState({ ...history.state, entry }, "", ask.address);
    if (next.history !== "none") settle();
    page = pageKey(location.href, location.href);
    load(ask, entry);
    return true;
  }

  function closePanel(by) {
    if (!host) return;
    const next = panelShut(panel, by);
    if (!panel.ask && host.hidden) return;
    panel = next.state;
    asked += 1;
    moves("hides", host);
    host.hidden = true;
    host.replaceChildren();
    light(null);
    if (next.history === "back") {
      returning = { to: panelOpener, x: root.scrollX, y: root.scrollY, hash: location.hash };
      history.back();
    }
    if (next.history === "replace") {
      history.replaceState(history.state, "", without(location.href, location.href));
      settle();
    }
    const back = panelOpener;
    panelOpener = null;
    if (back && back.isConnected) back.focus({ preventScroll: true });
  }

  // Can the panel answer this address? Yes when it is this page and only the panel differs.
  // flow.js asks on Back and Forward before it reloads.
  function go(url) {
    if (!host) return false;
    if (pageKey(url, location.href) !== page) return false;
    const ask = wanted(url, location.href);
    if (ask && panel.ask && panel.ask.address === ask.address) return true; // it shows that already
    if (ask) openPanel(ask, "address", null, null);
    else closePanel("address");
    return true;
  }

  // pages/works.js changed the page and its address in place.
  function moved() {
    page = pageKey(location.href, location.href);
  }

  root.Panel = { go, moved, close: () => closePanel("click") };

  // A page drawn with ?step= holds its panel in the content: it moves to its place.
  function adoptPanel() {
    if (!host) return;
    const drawn = $("main #panel-body");
    const ask = wanted(location.href, location.href);
    if (drawn) {
      panel = { ask: ask || { kind: "step", key: "", from: "", address: location.pathname + location.search }, pushed: false };
      host.replaceChildren(drawn);
      host.hidden = false;
      light(ask);
    } else if (ask && ask.kind === "help") {
      openPanel(ask, "address", null, null);
    }
  }

  // Help inside a dialog opens in place inside the dialog: the panel would lie under it.
  async function helpInDialog(link, dialog) {
    const topic = link.dataset.help;
    const there = $(`details[data-topic="${CSS.escape(topic)}"]`, dialog);
    if (there) {
      there.open = true;
      $("summary", there).focus();
      return;
    }
    const known = $(`.inplace-help[data-topic="${CSS.escape(topic)}"]`, dialog);
    if (known) {
      known.remove();
      return;
    }
    try {
      const answer = await fetch(`/help/${encodeURIComponent(topic)}`, { credentials: "same-origin" });
      if (!answer.ok) return;
      const read = new DOMParser().parseFromString(await answer.text(), "text/html");
      const content = read.querySelector("#panel-body .panel-content");
      if (!content) return;
      const box = document.createElement("div");
      box.className = "inplace-help";
      box.dataset.topic = topic;
      box.setAttribute("role", "region");
      box.setAttribute("aria-label", link.textContent.trim());
      box.tabIndex = -1;
      box.append(...document.importNode(content, true).childNodes);
      (link.closest("p, li, div") || link).after(box);
      box.focus();
    } catch {
      /* the link stays a link to the page */
    }
  }

  // ------------------------------------------------------------------ disclosures by address
  // An address that names something inside a closed <details> opens it (#claim-cutoff,
  // #file-plan-yaml-L31, #t7, #prod-2026-12).
  function reveal(element) {
    for (let at = element; at; at = at.parentElement) {
      if (at instanceof HTMLDetailsElement) at.open = true;
    }
  }

  function openTarget() {
    const hash = location.hash.slice(1);
    if (!hash || hash.startsWith("help=")) return;
    let id;
    try {
      id = decodeURIComponent(hash);
    } catch {
      return;
    }
    const target = document.getElementById(id);
    if (!target) return;
    reveal(target);
    target.scrollIntoView({ block: "start" });
  }

  // ------------------------------------------------------------------ copy
  async function copy(button) {
    const text = copied(button, (id) => document.getElementById(id), location.href);
    if (text === null) return;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      return; // no clipboard here: the text stays selectable in the page
    }
    if (button.dataset.copied !== undefined) return;
    // "Copied" in place: the macro keeps room for the word, so nothing moves.
    button.dataset.copied = "";
    moves("copied", button, button.dataset.copy ? document.getElementById(button.dataset.copy) : null);
    say("Copied");
    setTimeout(() => {
      delete button.dataset.copied;
    }, 1600);
  }

  // ------------------------------------------------------------------ events
  document.addEventListener("click", (event) => {
    if (!(event.target instanceof Element)) return;
    const plain = event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;

    const themed = closest(event, "[data-theme-set]");
    if (themed && setTheme(themed)) event.preventDefault();

    const menu = closest(event, "details[data-menu]");
    closeMenus(menu, false);

    if (closest(event, "[data-nav-toggle]")) {
      setNav(document.body.dataset.nav !== "open");
      return;
    }
    if (document.body.dataset.nav === "open" && closest(event, ".side-list a")) setNav(false);

    const copier = closest(event, "[data-copy], [data-copy-text], [data-copy-link]");
    if (copier) {
      event.preventDefault(); // inside a <summary> it must not fold the file
      copy(copier);
      return;
    }

    const closer = closest(event, "[data-close]");
    if (closer) {
      const dialog = closer.closest("dialog");
      if (dialog && dialog.open && dialog.getAttribute("aria-busy") !== "true") {
        event.preventDefault();
        dialog.close();
        return;
      }
      if (inPanel(closer)) {
        event.preventDefault();
        closePanel("click");
        return;
      }
    }

    const opener = plain && closest(event, "[data-dialog]");
    if (opener) {
      const dialog = document.getElementById(opener.dataset.dialog);
      if (dialog instanceof HTMLDialogElement && openDialog(dialog, opener)) {
        event.preventDefault();
        return;
      }
    }

    const helper = plain && closest(event, "[data-help]");
    if (helper) {
      const dialog = helper.closest("dialog");
      if (dialog) {
        event.preventDefault();
        helpInDialog(helper, dialog);
        return;
      }
      const topic = helper.dataset.help;
      const ask = wanted(`${location.pathname}${location.search}#help=${topic}`, location.href);
      if (ask && openPanel(ask, "click", inPanel(helper) ? null : helper, helper.dataset.entry || null)) {
        event.preventDefault();
        return;
      }
    }

    const stepper = plain && closest(event, "[data-panel]");
    if (stepper) {
      const ask = wanted(stepper.getAttribute("href") || "", location.href);
      if (ask && ask.kind === "step" && pageKey(stepper.href, location.href) === page) {
        if (openPanel(ask, "click", inPanel(stepper) ? null : stepper, null)) {
          event.preventDefault();
          return;
        }
      }
    }

    // A click outside the open panel closes it.
    if (host && !host.hidden && !host.contains(event.target) && !closest(event, "dialog")) closePanel("click");
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (openMenus().length) {
        closeMenus(null, true);
        event.preventDefault();
        return;
      }
      if (document.body.dataset.nav === "open") {
        setNav(false);
        const button = $("[data-nav-toggle]");
        if (button) button.focus();
        return;
      }
      // An open dialog closes by itself. Without one, Escape closes the panel.
      if (host && !host.hidden && !$("dialog[open]")) {
        closePanel("click");
        event.preventDefault();
      }
      return;
    }
    // Left and right move between the tabs of one bar. They are links: Enter opens one.
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      const tab = closest(event, ".tab");
      if (!tab) return;
      const tabs = [...tab.parentElement.querySelectorAll(".tab")];
      const next = tabs[tabs.indexOf(tab) + (event.key === "ArrowRight" ? 1 : -1)];
      if (next) {
        next.focus();
        event.preventDefault();
      }
    }
  });

  // A chart says the figure of the day under the pointer, and that bar stands out: it keeps its ink
  // and the others step back (.is-told, parts.css). Anywhere in the drawing the nearest bar speaks,
  // the gaps and the room above the bars included, so that the pointer goes from day to day
  // without a blink.
  // A chart that says nothing does not change. The figure is the bar's own <title>: without this
  // script the browser shows it by itself. The title goes back when the pointer leaves, so that
  // flow.js finds the chart as it was drawn.
  let tip = null;
  let untip = null;
  let telling = null; // the bar that speaks now
  let told = 0; // when the last one went: from one bar to the next only the figure changes
  function tipOff() {
    if (tip) {
      tip.remove();
      told = Date.now();
    }
    if (untip) untip();
    tip = untip = telling = null;
  }
  // The bar nearest to (x, y) in a drawing, or nothing outside it. Over a day that has no bar, the
  // nearest one goes on speaking: its figure names its own day.
  function dayUnder(drawn, x, y) {
    const box = drawn.getBoundingClientRect();
    if (x < box.left || x > box.right || y < box.top || y > box.bottom) return null;
    let [near, best] = [Infinity, null];
    for (const bar of drawn.querySelectorAll(".chart-bar, .chart-zero")) {
      if (bar !== telling && !bar.querySelector("title")) continue;
      const at = bar.getBoundingClientRect();
      const far = Math.abs(at.left + at.width / 2 - x);
      if (far < near) [near, best] = [far, bar];
    }
    return best;
  }
  document.documentElement.addEventListener("pointerleave", tipOff);
  document.addEventListener("pointermove", (event) => {
    const chart = event.pointerType === "touch" ? null : closest(event, "figure");
    const drawn = chart && chart.querySelector(".daybars, .chart-bars");
    const bar = drawn ? dayUnder(drawn, event.clientX, event.clientY) : null;
    if (bar === telling) return;
    tipOff();
    if (!bar) return;
    const title = bar.querySelector("title");
    const day = /^(\d+): (\d+)$/.exec(title.textContent);
    title.remove(); // or the browser says it a second time
    telling = bar;
    bar.classList.add("is-told");
    untip = () => {
      bar.classList.remove("is-told");
      bar.append(title);
    };
    tip = document.createElement("div");
    tip.className = "chart-tip";
    tip.setAttribute("aria-hidden", "true");
    if (Date.now() - told > 300) tip.dataset.first = "";
    tip.textContent = day ? `Day ${day[1]}: ${day[2]} ${day[2] === "1" ? "session" : "sessions"}` : title.textContent;
    chart.append(tip);
  });

  // Focus that leaves a menu closes it, and so does the narrow sidebar.
  document.addEventListener("focusout", (event) => {
    const menu = closest(event, "details[data-menu][open]");
    if (!(event.relatedTarget instanceof Element)) return;
    if (menu && !menu.contains(event.relatedTarget)) menu.open = false;
    // The narrow sidebar covers the page: the focus does not go on under it.
    if (document.body.dataset.nav === "open" && !event.relatedTarget.closest(".side")) setNav(false);
  });

  // Closing the panel took one step back. The browser may then go to the fragment of that address
  // and move the focus and the page there: both return to where the reader was.
  function returned() {
    if (!returning) return false;
    const { to, x, y } = returning;
    returning = null;
    root.scrollTo(x, y);
    if (to && to.isConnected) to.focus({ preventScroll: true });
    return true;
  }

  root.addEventListener("hashchange", () => {
    if (returned()) return;
    const ask = wanted(location.href, location.href);
    if (ask && ask.kind === "help") openPanel(ask, "address", null, null);
    else openTarget();
  });

  // Back and Forward. On the same page the panel follows the address, whatever flow.js does
  // (it may ask Panel.go too: the second time changes nothing). Another page is flow.js's to
  // draw; without flow.js the browser loads it.
  root.addEventListener("popstate", () => {
    // the fragment is the same: no "hashchange" follows, and the next one is not ours
    if (returning && returning.hash === location.hash) returning = null;
    if (go(location.href)) return;
    if (!root.Flow) location.reload();
  });

  // flow.js replaced the page, or a part of it.
  document.addEventListener("product:updated", () => {
    page = pageKey(location.href, location.href);
    if (panelOpener && !panelOpener.isConnected) panelOpener = null;
    // A page drawn for ?step= arrived inside <main>: its panel moves to its place. A page
    // that asks for no panel arrived while one was open: the panel closes.
    if ($("main #panel-body")) adoptPanel();
    else if (panel.ask && !wanted(location.href, location.href)) closePanel("address");
    light(panel.ask);
  });

  adoptPanel();
  adoptDialogs();
  openTarget();
})(globalThis);
