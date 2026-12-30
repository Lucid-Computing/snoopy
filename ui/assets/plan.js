// The plan page (plan.html), around the builder's frame.
//
// The frame posts {type: "aiab-plan", dirty, canSave, note, bad, digest, hold, caution} whenever
// that changes; the page posts {type: "aiab-plan-save"} back to have a pending save made at
// once. digest is the saved version's digest; hold and caution are the server's sign checks for it
// (plan_view.sign_hold, sign_caution): a string or null. All three are absent until the frame
// has loaded the plan. height, for a plan that is only read, is what the builder's bar and its whole
// diagram take in px: the frame takes that height, within the limits of .builder.is-drawn.
//
// Always: a drawing of a diagram stands over the frame until the plan is in it, and a bar at
// the foot of the window leads back to the signatures when they are out of sight.
// While editing: the builder saves by itself. This page shows when it last did, keeps the
// digest, Sign and the checks before signing true to the saved version (they change on each
// save, not on each edit), and waits for a pending save before it follows a link such as Sign.
// A link or form asks first, in the site's dialog, when the changes cannot be saved (bad);
// closing the tab or typing another address with changes unsaved gets the browser's own prompt,
// which a page cannot replace.
(function () {
  "use strict";
  var frame = document.getElementById("builder");
  if (!frame) return;
  var byId = function (id) { return document.getElementById(id); };
  var note = byId("plan-save-note"), editing = Boolean(note);

  // ---- until the plan is in the frame
  var wait = byId("plan-wait"), WAIT_AT_MOST = 10000;
  function ready() { if (wait) { wait.remove(); wait = null; } }
  if (wait) {
    wait.hidden = false;
    setTimeout(ready, WAIT_AT_MOST);  // a frame that never answers shows what it has
  }

  // ---- the way back to the signatures
  var foot = byId("plan-foot"), head = document.querySelector(".head"), seats = byId("plan-signatures");
  if (foot && head && seats && window.IntersectionObserver) {
    var seen = new Map([[head, true], [seats, true]]);
    var watch = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) { seen.set(entry.target, entry.isIntersecting); });
      foot.hidden = seen.get(head) || seen.get(seats);
    }, { rootMargin: "-64px 0px 0px" });  // the header covers this much
    watch.observe(head);
    watch.observe(seats);
    foot.querySelector("button").addEventListener("click", function () {
      var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      seats.setAttribute("tabindex", "-1");
      seats.focus({ preventScroll: true });
      seats.scrollIntoView({ block: "center", behavior: calm ? "auto" : "smooth" });
    });
  }

  // ---- while editing
  var TEXT = "This plan has unsaved changes. Leaving loses them.";
  var digest = byId("plan-digest"), short = foot && foot.querySelector("code");
  var sign = byId("plan-sign"), held = byId("plan-sign-held"), fine = byId("plan-ready");
  var issue = byId("plan-issue"), holdNote = byId("plan-hold"), cautionNote = byId("plan-caution");
  var opened = digest ? digest.textContent : "";
  var dirty = false, bad = false, leaving = false;
  var next = null; // where to go once the pending save is done

  window.addEventListener("message", function (event) {
    if (event.origin !== location.origin || event.source !== frame.contentWindow) return;
    var m = event.data;
    if (!m || m.type !== "aiab-plan") return;
    if (!editing && m.height > 0) {
      frame.style.setProperty("--drawn", Math.ceil(m.height) + "px");
      frame.classList.add("is-drawn");
    }
    if (m.digest || m.bad) ready();
    if (!editing) return;
    dirty = Boolean(m.dirty);
    bad = Boolean(m.bad);
    note.textContent = m.note || "";
    note.classList.toggle("bad", bad);
    // The note counts up every second; text that did not change is left alone, so it can be selected.
    if (digest && m.digest && digest.textContent !== String(m.digest)) {
      digest.textContent = String(m.digest);
      if (short) {
        short.title = String(m.digest);
        short.textContent = String(m.digest).replace(/^sha256:/, "").slice(0, 8);
      }
    }
    if ("hold" in m) checks(m);
    if (next && (!dirty || bad)) {
      var go = next;
      next = null;
      if (dirty) ask(go);
      else { leaving = true; go(); }
    }
  });
  // What stands between the saved version and a signature. The box's loader accepts every
  // version the builder saves, so its refusal of the version the page opened with ends there.
  function checks(m) {
    var hold = m.hold ? String(m.hold) : "", caution = m.caution ? String(m.caution) : "";
    if (issue && m.digest && String(m.digest) !== opened) { issue.remove(); issue = null; }
    if (sign) sign.hidden = Boolean(hold || issue);
    if (held) {
      held.hidden = !(hold || issue);
      if (!issue) held.title = hold ? "Not ready to sign: " + hold : "";
    }
    show(holdNote, issue ? "" : hold);
    show(cautionNote, caution);
    if (fine) fine.hidden = Boolean(hold || issue || caution || !sign);
  }
  function show(el, text) {
    if (!el) return;
    var span = el.querySelector("span");
    if (span.textContent !== text) span.textContent = text;
    el.hidden = !text;
  }
  if (!editing) return;
  window.addEventListener("beforeunload", function (event) {
    if (dirty && !leaving) event.preventDefault();
  });
  // Saves what is pending, then goes; asks first when it cannot be saved.
  function leave(go) {
    if (bad) { ask(go); return; }
    next = go;
    frame.contentWindow.postMessage({ type: "aiab-plan-save" }, location.origin);
  }
  function ask(go) {
    var question = { title: "Leave without saving?", text: TEXT, label: "Leave and lose the changes", tone: "danger" };
    (window.AiabConfirm ? window.AiabConfirm(question) : Promise.resolve(window.confirm(TEXT))).then(function (yes) {
      if (yes) { leaving = true; go(); }
    });
  }
  document.addEventListener("click", function (event) {
    if (!dirty || leaving) return;
    var link = event.target.closest ? event.target.closest("a[href]") : null;
    if (!link || link.target === "_blank" || link.hasAttribute("download")) return;
    if ((link.getAttribute("href") || "").charAt(0) === "#") return;
    event.preventDefault();
    leave(function () { location.href = link.href; });
  }, true);
  document.addEventListener("submit", function (event) {
    if (!dirty || leaving) return;
    var form = event.target;
    if (form.closest("dialog") || form.dataset.leaveOk) return;
    event.preventDefault();
    var submitter = event.submitter;
    leave(function () { form.dataset.leaveOk = "1"; form.requestSubmit(submitter); });
  }, true);
})();
