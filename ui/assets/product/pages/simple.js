// Snoopy, the product: the one script of the overview pages. Activity: "Show earlier" adds the
// older events under the ones on the page, in place. Without this script the
// link leads to the same events as a page (?before=).
//
//   <div id="activity-days">            the days: <div class="plain-day" data-day="Today">
//   <p id="activity-earlier">           holds <a data-earlier href="?before=...">
//
// The older page is this page's own address with ?before=: its days are added, a day that
// continues one already on the page is joined to it, and its own "Show earlier" takes the
// place of this one. Nothing is added to the history. juice.js, when it is there, shows the
// button at work and brings the events in, one after the other.
(function () {
  "use strict";
  const moves = (name, ...what) => globalThis.Juice && globalThis.Juice[name](...what);
  let busy = false;

  async function earlier(link) {
    const days = document.getElementById("activity-days");
    const foot = document.getElementById("activity-earlier");
    if (!days || !foot || busy) return;
    busy = true;
    const label = link.lastChild;
    const said = label ? label.textContent : "";
    const width = link.getBoundingClientRect().width;
    if (label && link.dataset.busy) label.textContent = link.dataset.busy;
    link.setAttribute("aria-disabled", "true");
    link.setAttribute("aria-busy", "true");
    moves("widens", link, width);
    try {
      const answer = await fetch(link.href, { credentials: "same-origin", headers: { Accept: "text/html" } });
      if (!answer.ok) throw new Error(String(answer.status));
      const read = new DOMParser().parseFromString(await answer.text(), "text/html");
      const older = read.getElementById("activity-days");
      if (!older) throw new Error("no events");
      let first = null;
      const came = []; // in their order: the events, and the band of a day that begins
      for (const day of [...older.children]) {
        const last = days.lastElementChild;
        const rows = day.querySelector(".activity");
        const into = last && last.dataset.day === day.dataset.day ? last.querySelector(".activity") : null;
        if (into && rows) {
          const added = [...rows.children].map((row) => document.importNode(row, true));
          into.append(...added);
          first = first || added[0];
          came.push(...added);
        } else {
          const added = document.importNode(day, true);
          days.append(added);
          first = first || added;
          came.push(added);
        }
      }
      const next = read.getElementById("activity-earlier");
      if (next) foot.replaceWith(document.importNode(next, true));
      else foot.remove();
      moves("arrive", came, { y: -8, step: 28, ms: 320 });
      const target = first && (first.querySelector("a") || first);
      if (target) {
        if (!target.hasAttribute("tabindex") && target.tagName !== "A") target.setAttribute("tabindex", "-1");
        target.focus({ preventScroll: true });
      }
    } catch {
      location.assign(link.href); // the same events, as a page
    } finally {
      busy = false;
      if (link.isConnected) {
        link.removeAttribute("aria-disabled");
        link.removeAttribute("aria-busy");
        if (label) label.textContent = said;
      }
    }
  }

  document.addEventListener("click", (event) => {
    const plain = event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
    const link = plain && event.target.closest && event.target.closest("a[data-earlier]");
    if (!link) return;
    event.preventDefault();
    earlier(link);
  });
})();
