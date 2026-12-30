// Snoopy, a version's page: what Code and the finish dialog do in the page. Everything works
// without this script except a comment on a line by a click (a plain form at the foot of
// each file stands in) and the second step of the finish dialog (signing needs a script).
//
// The hooks, all data attributes, all listened for on the document, because flow.js and
// sign.js replace <main>:
//
//   <button data-line data-file data-action>   a line number: opens the comment form under its
//                                              line. Dragged over, or pressed with Shift while a
//                                              form is open, it takes a range of lines
//   <template id="line-form">                  the form to copy there (_code.html)
//   [data-comment-form]                        a form under a line; [data-cancel-comment] removes it
//   [data-needs-text]                          a submit button: off while its form's text is empty
//   <details data-edit>                        a pending comment's "Edit": the cursor goes to its field;
//                                              [data-cancel-edit] puts the text back and closes it
//   <form data-finish>                         step 1 of the finish dialog:
//     input[data-outcome]                        a radio card, with data-button, data-label, data-needs-text
//     [data-finish-label], [data-finish-go]      the field's label and the main button
//   [data-sign-step], [data-sign-back]         step 2, the signing step, and the way back
//
// It talks to pages/sign.js through Sign.open(box), which fills the line about the key, and to
// pages/juice-review.js, which lets the lines make room (ReviewJuice.shift) and one step of the
// finish dialog follow the other (ReviewJuice.stepped). Without that file nothing moves.
// The decisions are plain functions in globalThis.VersionParts, so that Node can run them
// without a page (tests/product/version.cjs).
(function (root) {
  "use strict";

  // ------------------------------------------------------------------ decisions

  // Is there text a person would lose?
  const typed = (value) => String(value || "").trim() !== "";

  // May a new comment form open on a line, given the text of the form that is open?
  // An open form with text stays: at most one form, and nothing typed is thrown away.
  const mayOpen = (openText) => !typed(openText);

  // What the finish dialog shows for the chosen outcome. `chosen` is what its radio card
  // carries, or null when none can be chosen. held: the main button cannot be pressed yet.
  // signs: the button leads to the signing step instead of sending the form.
  function outcome(chosen, text, canSign) {
    if (!chosen) return { button: null, label: null, held: true, signs: false };
    return {
      button: chosen.button,
      label: chosen.label,
      held: Boolean(chosen.needsText) && !typed(text),
      signs: chosen.key === "approve" && Boolean(canSign),
    };
  }

  // Where the form of a line goes: after the line and after what already stands under it.
  // `row` and its siblings only need nextElementSibling and classList.
  function lastUnder(row) {
    let after = row;
    while (after.nextElementSibling && after.nextElementSibling.classList.contains("under")) {
      after = after.nextElementSibling;
    }
    return after;
  }

  // The lines from one number to another, whichever way they were taken. first is empty for
  // one line: that is what the form sends.
  function rangeOf(from, to) {
    const [low, high] = [Number(from), Number(to)].sort((a, b) => a - b);
    return { first: low === high ? "" : String(low), line: String(high) };
  }

  const spoken = (range) => (range.first ? `lines ${range.first} to ${range.line}` : `line ${range.line}`);

  root.VersionParts = { typed, mayOpen, outcome, lastUnder, rangeOf, spoken };

  if (typeof document === "undefined") return;

  // ------------------------------------------------------------------ the page

  const $ = (selector, within) => (within || document).querySelector(selector);
  const $$ = (selector, within) => [...(within || document).querySelectorAll(selector)];
  const busy = (button) => button.getAttribute("aria-busy") === "true";
  const shift = (change) => (root.ReviewJuice ? root.ReviewJuice.shift(change) : change());

  // What was typed under a line, kept while <main> is replaced by another form's answer.
  let kept = null;

  function needText() {
    // Buttons only: an outcome of the finish dialog carries the same attribute on its radio.
    for (const button of $$("button[data-needs-text]")) {
      const field = button.form && $("textarea", button.form);
      if (field && !busy(button)) button.disabled = !typed(field.value);
    }
  }

  // ---- a comment on a line

  const lineButton = (file, line) =>
    $$("[data-line]").find((b) => b.dataset.file === file && b.dataset.line === String(line)) || null;

  // The rows of one stretch of code between two of its rows, both of them in. Code that is not
  // drawn is not taken: a range ends where its stretch does.
  function rowsTo(from, to) {
    if (from.parentElement !== to.parentElement) return null;
    const rows = [...from.parentElement.children];
    const [a, b] = [rows.indexOf(from), rows.indexOf(to)];
    const taken = b >= a ? rows.slice(a, b + 1) : rows.slice(b, a + 1).reverse();
    const cut = taken.findIndex((row) => row.classList.contains("ln-hunk"));
    return (cut < 0 ? taken : taken.slice(0, cut)).filter((row) => row.classList.contains("ln"));
  }

  const numbered = (row) => $("[data-line]", row);

  // Colour the rows of a range. The removed rows between two lines are in it too.
  function paint(rows) {
    for (const row of $$(".ln.is-picked")) row.classList.remove("is-picked");
    for (const row of rows || []) row.classList.add("is-picked");
  }

  function paintForm(form) {
    const { file, line, first } = form.elements;
    const to = lineButton(file.value, line.value);
    const from = first.value && lineButton(file.value, first.value);
    paint(from && to ? rowsTo(from.closest(".ln"), to.closest(".ln")) : null);
  }

  // The form speaks of these lines and stands under the last one. What was typed stays in it.
  function place(form, file, range) {
    const button = lineButton(file, range.line);
    if (!button) return;
    const field = $("textarea", form);
    const label = $("label", form);
    let holder = form.closest("[data-form-holder]");
    if (!holder) {
      const under = form.parentElement;
      holder = document.createElement("div");
      holder.className = "under";
      holder.dataset.formHolder = "";
      holder.append(form);
      if (under && under.classList.contains("under") && !under.firstElementChild) under.remove();
    }
    if (button.dataset.action) form.setAttribute("action", button.dataset.action);
    form.elements.file.value = file;
    form.elements.line.value = range.line;
    form.elements.first.value = range.first;
    field.id = label.htmlFor = `line-comment-${range.line}`;
    label.textContent = `Comment on ${spoken(range)}`;
    lastUnder(button.closest(".ln")).after(holder);
    if (kept) kept = { ...kept, file, ...range };
    paintForm(form);
  }

  function closeLine(form, focus) {
    const holder = form.closest("[data-form-holder]");
    const button = lineButton(form.elements.file.value, form.elements.line.value);
    if (holder) {
      holder.remove();
    } else {
      // drawn by the server after a refusal, beside the threads of its line
      const under = form.parentElement;
      form.remove();
      if (under && under.classList.contains("under") && !under.firstElementChild) under.remove();
    }
    kept = null;
    paint(null);
    if (focus && button) button.focus();
  }

  // from: the number where a range begins, when more than one line was taken.
  function openLine(button, text, from) {
    const template = $("#line-form");
    const row = button.closest(".ln");
    if (!template || !row) return;
    const range = rangeOf(from || button.dataset.line, button.dataset.line);
    const open = $("[data-comment-form]");
    if (open) {
      const field = $("textarea", open);
      const { file, line, first } = open.elements;
      const same = file.value === button.dataset.file && line.value === range.line && first.value === range.first;
      if (same || !mayOpen(field.value)) {
        paintForm(open);
        field.focus({ preventScroll: true });
        // It may be far from this line: the reader sees which form still holds text.
        open.scrollIntoView({ block: same ? "nearest" : "center" });
        return;
      }
      closeLine(open, false);
    }
    const holder = document.createElement("div");
    holder.className = "under";
    holder.dataset.formHolder = "";
    holder.append(template.content.cloneNode(true));
    const form = $("form", holder);
    const field = $("textarea", form);
    field.value = text || "";
    form.dataset.from = String(from || button.dataset.line);
    place(form, button.dataset.file, range);
    needText();
    field.focus({ preventScroll: true });
    form.scrollIntoView({ block: "nearest" });
  }

  // Shift and a second number: the open form takes the lines from its own to this one.
  function extend(button) {
    const form = $("[data-comment-form]");
    if (!form || form.elements.file.value !== button.dataset.file) return false;
    const from = lineButton(button.dataset.file, form.dataset.from || form.elements.line.value);
    const rows = from && rowsTo(from.closest(".ln"), button.closest(".ln"));
    const last = rows && rows.map(numbered).filter(Boolean).pop();
    if (!last) return false;
    form.dataset.from = from.dataset.line;
    place(form, button.dataset.file, rangeOf(from.dataset.line, last.dataset.line));
    $("textarea", form).focus({ preventScroll: true });
    form.scrollIntoView({ block: "nearest" });
    return true;
  }

  // ---- a range, by dragging over the numbers with a mouse or a pen
  let drag = null; // where it began, and the last number it has reached

  function dragTo(x, y) {
    const under = document.elementFromPoint(x, y);
    const row = under && under.closest(".ln");
    const rows = row && rowsTo(drag.from.closest(".ln"), row);
    if (!rows) return;
    const last = rows.map(numbered).filter(Boolean).pop();
    if (!last) return;
    drag.to = last;
    drag.moved = drag.moved || last !== drag.from;
    paint(drag.moved ? rowsTo(drag.from.closest(".ln"), last.closest(".ln")) : null);
  }

  function dragEnd(taken) {
    const { from, to, moved } = drag;
    drag = null;
    document.documentElement.classList.remove("is-picking");
    if (!moved) return; // a click: the click opens the form
    if (!taken) {
      paint(null);
      const form = $("[data-comment-form]");
      if (form) paintForm(form);
      return;
    }
    const range = rangeOf(from.dataset.line, to.dataset.line);
    const at = lineButton(from.dataset.file, range.line);
    if (from === to) {
      paint(null);
      return;
    }
    // the lines keep their colour from the hand to the form
    shift(() => {
      paint(null);
      openLine(at, "", range.first);
    });
  }

  document.addEventListener("pointerdown", (event) => {
    const button = event.target instanceof Element && event.target.closest("[data-line]");
    if (!button || event.button !== 0 || event.shiftKey || event.pointerType === "touch") return;
    drag = { from: button, to: button, moved: false };
    document.documentElement.classList.add("is-picking");
  });
  document.addEventListener("pointermove", (event) => drag && dragTo(event.clientX, event.clientY));
  document.addEventListener("pointerup", () => drag && dragEnd(true));
  document.addEventListener("pointercancel", () => drag && dragEnd(false));
  // The text of the page is not selected while the numbers are dragged over.
  document.addEventListener("mousedown", (event) => {
    if (event.target instanceof Element && event.target.closest("[data-line]")) event.preventDefault();
  });

  // ---- the finish dialog

  function chosenOf(form) {
    const radio = $("input[data-outcome]:checked:not(:disabled)", form);
    if (!radio) return null;
    const d = radio.dataset;
    return { key: d.outcome, button: d.button, label: d.label, needsText: d.needsText === "1" };
  }

  function finish(form) {
    const dialog = form.closest("dialog") || document;
    const field = $("textarea[name=body]", form);
    const now = outcome(chosenOf(form), field ? field.value : "", $("[data-sign-step]", dialog));
    const label = $("[data-finish-label]", form);
    const button = $("[data-finish-go]", form);
    if (label && now.label) label.textContent = now.label;
    if (button && !busy(button)) {
      if (now.button) button.textContent = now.button;
      button.disabled = now.held;
    }
    return now;
  }

  function signStep(form, show) {
    const dialog = form.closest("dialog") || document;
    const step = $("[data-sign-step]", dialog);
    if (!step) return;
    const turn = () => {
      form.hidden = show;
      step.hidden = !show;
    };
    if (root.ReviewJuice && dialog !== document) root.ReviewJuice.stepped(dialog, turn, show);
    else turn();
    if (show) {
      const box = $("[data-sign-box]", step);
      if (box && root.Sign && typeof root.Sign.open === "function") root.Sign.open(box);
      const title = $("[data-sign-title]", step) || step;
      title.focus();
    } else {
      const said = $("[data-said]", step);
      if (said) said.replaceChildren();
      const back = $("input[data-outcome]:checked", form) || $("[data-finish-go]", form);
      if (back) back.focus();
    }
  }

  function setUp() {
    document.documentElement.classList.add("js");
    needText();
    for (const form of $$("form[data-finish]")) finish(form);
    // Another form's answer replaced the page while a comment was being written: put it back.
    if (kept && !$("[data-comment-form]")) {
      const button = lineButton(kept.file, kept.line);
      if (button) {
        const { text } = kept;
        const file = button.closest("details");
        if (file) file.open = true;
        openLine(button, text, kept.first);
      }
    }
    const form = $("[data-comment-form]");
    if (form) paintForm(form);
  }

  document.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target : null;
    if (!target) return;

    const line = target.closest("[data-line]");
    if (line) {
      shift(() => {
        if (!(event.shiftKey && extend(line))) openLine(line, "");
      });
    }

    const cancel = target.closest("[data-cancel-comment]");
    if (cancel) {
      const form = cancel.closest("[data-comment-form]");
      if (form) {
        event.preventDefault();
        shift(() => closeLine(form, true));
      }
    }

    const undo = target.closest("[data-cancel-edit]");
    const edit = undo && undo.closest("details[data-edit]");
    if (edit) {
      const field = $("textarea", edit);
      field.value = field.defaultValue;
      needText();
      shift(() => (edit.open = false));
      $("summary", edit).focus();
    }

    const back = target.closest("[data-sign-back]");
    if (back && !back.disabled) {
      const dialog = back.closest("dialog") || document;
      const form = $("form[data-finish]", dialog);
      if (form) signStep(form, false);
    }
  });

  document.addEventListener("input", (event) => {
    const field = event.target;
    if (!(field instanceof Element) || !field.matches("textarea")) return;
    needText();
    const comment = field.closest("[data-comment-form]");
    if (comment) {
      kept = typed(field.value) ? { file: comment.elements.file.value, line: comment.elements.line.value, first: comment.elements.first.value, text: field.value } : null;
    }
    const finishing = field.closest("form[data-finish]");
    if (finishing) finish(finishing);
  });

  document.addEventListener("change", (event) => {
    const form = event.target instanceof Element && event.target.closest("form[data-finish]");
    if (form) finish(form);
  });

  // Before flow.js sends it: "Approve and sign" does not send the form, it leads to the
  // signing step. A comment that was sent is no longer text to keep.
  document.addEventListener(
    "submit",
    (event) => {
      const form = event.target;
      if (!(form instanceof Element)) return;
      if (form.matches("[data-comment-form]")) kept = null;
      if (!form.matches("form[data-finish]")) return;
      const now = finish(form);
      if (now.held) {
        event.preventDefault();
        return;
      }
      if (now.signs) {
        event.preventDefault();
        signStep(form, true);
      }
    },
    true,
  );

  // A dialog that is opened again starts at its first step.
  document.addEventListener(
    "close",
    (event) => {
      const dialog = event.target;
      if (!(dialog instanceof Element) || dialog.getAttribute("aria-busy") === "true") return;
      // ui.js closes a dialog the server drew open and shows it again as a modal one: it is
      // open when this event arrives, and it keeps the step it was drawn at.
      if (dialog.open) return;
      const form = $("form[data-finish]", dialog);
      if (!form || !form.hidden) return;
      // while the dialog goes (juice.css) it keeps the step it was at
      if (root.Juice && !root.Juice.still()) setTimeout(() => form.hidden && signStep(form, false), 150);
      else signStep(form, false);
    },
    true,
  );

  // "Edit" on a pending comment opens in place: the cursor goes to the end of its text.
  document.addEventListener(
    "toggle",
    (event) => {
      const edit = event.target;
      if (!(edit instanceof Element) || !edit.matches("details[data-edit]") || !edit.open) return;
      const field = $("textarea", edit);
      if (!field) return;
      field.focus({ preventScroll: true });
      field.setSelectionRange(field.value.length, field.value.length);
      field.form.scrollIntoView({ block: "nearest" });
    },
    true,
  );

  // Escape closes an edit or a line form whose text was not changed.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !(event.target instanceof Element)) return;
    const field = event.target.closest("textarea");
    if (!field) return;
    const edit = field.closest("details[data-edit][open]");
    if (edit && field.value === field.defaultValue) {
      shift(() => (edit.open = false));
      $("summary", edit).focus();
      event.preventDefault();
      return;
    }
    const form = field.closest("[data-comment-form]");
    if (form && !typed(field.value) && !form.closest("dialog")) {
      shift(() => closeLine(form, true));
      event.preventDefault();
    }
  });

  document.addEventListener("product:updated", setUp);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setUp);
  else setUp();
})(globalThis);
