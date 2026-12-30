// Snoopy, the product pages: New run and a run. Two small things, both optional:
// without this script the form of New run posts, and the browser's own print command prints
// the run.
//
//   <form data-period data-names="Start run over ">   New run. The month cards are its radios
//     <input type="radio" name="period" data-month="December 2026">
//     <button data-start><span data-start-label>   the one action: named after the month
//     <p data-start-off>                            why it is off, while no month is chosen
//   <button data-print>                             prints the page (ui.action, kind "print")
//
// Choosing a month writes ?period=<id> in the address without a step of history,
// so a reload, or the way back from a help page, keeps the choice. The data source is a link
// of the page (?source=<id>): the address keeps it, and this script does not touch it.
// On paper every fold inside the run is printed open; the page gets its folds back after
// printing. A run's page has none today: the rule is kept for the day a stage holds one.
//
// Every listener is on the document, so content replaced by flow.js keeps working.
// The decisions are plain functions in globalThis.RunParts, for Node (tests/product/run.cjs).
(function (root) {
  "use strict";

  // ------------------------------------------------------------------ decisions

  // The words of the start button. A real run names its month; a simulated one keeps the
  // server's words. names: "Start run over ". given: what the server wrote.
  function startLabel(names, month, given) {
    return names && month ? names + month : given;
  }

  // The address with the chosen month, and nothing else changed. null: leave it as it is.
  function withPeriod(href, period) {
    let at;
    try {
      at = new URL(href);
    } catch {
      return null;
    }
    if (!/^\d{4}-\d{2}$/.test(period || "")) return null;
    if (at.searchParams.get("period") === period) return null;
    at.searchParams.set("period", period);
    at.searchParams.delete("m"); // the answer of an earlier action is not said twice
    return at.pathname + at.search + at.hash;
  }

  // Which folds to open for paper: the closed ones. They are closed again afterwards.
  function toOpen(folds) {
    return folds.filter((fold) => !fold.open);
  }

  root.RunParts = { startLabel, withPeriod, toOpen };
  if (typeof document === "undefined") return;

  // ------------------------------------------------------------------ New run

  function settle(form) {
    const chosen = form.querySelector('input[name="period"]:checked');
    const button = form.querySelector("[data-start]");
    if (!button) return chosen;
    const label = button.querySelector("[data-start-label]");
    if (label) {
      if (label.dataset.given === undefined) label.dataset.given = label.textContent;
      label.textContent = startLabel(form.dataset.names, chosen && chosen.dataset.month, label.dataset.given);
    }
    const off = form.querySelector("[data-start-off]");
    if (chosen) {
      button.removeAttribute("aria-disabled");
      button.removeAttribute("aria-describedby");
    } else {
      button.setAttribute("aria-disabled", "true");
      if (off) {
        if (!off.id) off.id = "run-start-off";
        button.setAttribute("aria-describedby", off.id);
      }
    }
    if (off) off.hidden = Boolean(chosen);
    return chosen;
  }

  function settleAll() {
    for (const form of document.querySelectorAll("form[data-period]")) settle(form);
  }

  document.addEventListener("change", (event) => {
    const field = event.target;
    if (!field || field.name !== "period" || !field.form || !field.form.matches("form[data-period]")) return;
    const chosen = settle(field.form);
    const next = chosen && withPeriod(location.href, chosen.value);
    if (!next) return;
    history.replaceState(history.state, "", next);
    if (root.Flow && typeof root.Flow.settle === "function") root.Flow.settle();
  });

  // ------------------------------------------------------------------ paper

  let opened = [];

  function unfold() {
    opened = toOpen([...document.querySelectorAll("#run-body details")]);
    for (const fold of opened) fold.open = true;
  }

  function fold() {
    for (const one of opened) one.open = false;
    opened = [];
  }

  root.addEventListener("beforeprint", unfold);
  root.addEventListener("afterprint", fold);

  document.addEventListener("click", (event) => {
    const button = event.target.closest && event.target.closest("[data-print]");
    if (!button) return;
    event.preventDefault();
    root.print();
  });

  // ------------------------------------------------------------------ start

  document.addEventListener("product:updated", settleAll);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", settleAll);
  else settleAll();
})(typeof window === "undefined" ? globalThis : window);
