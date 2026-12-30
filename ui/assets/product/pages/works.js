// Snoopy, a plan's tab Plan: selecting an item of the explorer swaps the right pane in place.
// Nothing else moves: the scroll position, the header and the list stay. Without this script
// every item is a plain link to ?item=<key>, and the server draws the page with that pane.
//
// The hooks: [data-explorer] around the explorer, .explorer-list for its list of links, and
// #explorer-pane for the pane. A link of the list is fetched as a whole page; its pane takes
// the place of the one shown and the address follows, so Back and Forward step through items.
(function () {
  "use strict";

  const PANE = "explorer-pane";
  let turn = 0;
  const address = () => location.pathname + location.search;
  let shown = address(); // what the pane shows

  const list = (doc) => doc.querySelector("[data-explorer] .explorer-list");
  const items = (doc) => (list(doc) ? Array.from(list(doc).querySelectorAll("a[href]")) : []);

  // The same page of the plan, apart from what the pane shows.
  function same(href) {
    const to = new URL(href, location.href);
    return to.origin === location.origin && to.pathname === location.pathname;
  }

  function settle() {
    shown = address();
    if (window.Panel && typeof window.Panel.moved === "function") window.Panel.moved();
    if (window.Flow && typeof window.Flow.settle === "function") window.Flow.settle();
  }

  async function show(href, push) {
    const pane = document.getElementById(PANE);
    if (!pane || !same(href)) return location.assign(href);
    const mine = ++turn;
    pane.classList.add("is-loading");
    let next;
    try {
      const answer = await fetch(href, { headers: { accept: "text/html" }, credentials: "same-origin" });
      if (!answer.ok || !same(answer.url)) throw new Error("moved");
      next = new DOMParser().parseFromString(await answer.text(), "text/html");
    } catch (error) {
      return location.assign(href);
    }
    if (mine !== turn) return undefined;
    // Back, then Forward before the answer came: the address is that of the pane shown again
    if (!push && address() !== new URL(href, location.href).pathname + new URL(href, location.href).search) {
      pane.classList.remove("is-loading");
      return undefined;
    }
    const fresh = next.getElementById(PANE);
    const now = items(next);
    const here = items(document);
    if (!fresh || now.length !== here.length) return location.assign(href);
    const before = here.find((link) => link.hasAttribute("aria-current"));
    pane.replaceWith(document.adoptNode(fresh));
    here.forEach((link, i) => {
      if (now[i].hasAttribute("aria-current")) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    });
    if (push) history.pushState({ explorer: true }, "", href);
    settle();
    if (window.ReviewJuice) window.ReviewJuice.turned(before, here.find((link) => link.hasAttribute("aria-current")), document.getElementById(PANE));
    // the step of the history may hold a help panel too
    if (!push && window.Panel) window.Panel.go(location.href);
    return undefined;
  }

  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target instanceof Element ? event.target.closest("[data-explorer] .explorer-list a[href]") : null;
    if (!link) return;
    event.preventDefault();
    if (link.hasAttribute("aria-current")) return;
    show(link.href, true);
  });

  // Back and Forward. flow.js asks before it loads the page again: is this address an item of the
  // explorer? The steps of the help panel are the panel's: they change nothing here.
  function go(href) {
    if (!document.getElementById(PANE) || !same(href)) return false;
    if (address() !== shown) show(href, false);
    return true;
  }

  window.Works = { go };
  if (!window.Flow) window.addEventListener("popstate", () => go(location.href));
})();
