// The small behaviours every page shares. Everything listens on the document, so parts that a
// background refresh (live.js) puts on the page work like the ones it came with.
//
//   details.menu             closes on Escape, on a click outside and when another one opens,
//                            and opens upwards when its list would leave the window
//   data-copy="<text>"       copies the text; the button says "Copied" for 1.5 s and keeps its
//                            size. data-copy-from="<id>" copies that element's text instead
//   form data-loading="…"    on the real submit the pressed button keeps its width, goes off
//                            and says the act in progress ("Starting the run")
//   form data-confirm="…"    asks first, in the dialog #confirm (base.html listens). The
//                            sentence says the consequence. data-confirm-title is the act as a
//                            question, data-confirm-label the act on the button ("Continue" when
//                            there is none), data-confirm-tone="danger" a destructive act: a red
//                            button, focus on Cancel. data-confirm-digest shows it whole
//   AiabConfirm({title, text, label, tone, digest}).then(function (yes) { … })
//                            the same dialog for a script
//   data-once                a moment that plays once (a signature that was just stored): the
//                            page drops ?msg= from its address, so a reload does not repeat it
(function () {
  "use strict";

  // ---- the confirm dialog. A script that opens it itself, setting only its text and
  // returnValue, gets no title and "Continue": every part goes back to that on close.
  (function () {
    var dialog = document.getElementById("confirm");
    if (!dialog) return;
    var title = document.getElementById("confirm-title"), ok = document.getElementById("confirm-ok");
    var words = document.getElementById("confirm-text"), digits = document.getElementById("confirm-digest");
    function dress(ask) {
      title.textContent = ask.title || "";
      title.hidden = !ask.title;
      ok.textContent = ask.label || "Continue";
      ok.className = "btn " + (ask.tone === "danger" ? "btn--danger" : "btn--primary");
      var groups = String(ask.digest || "").replace(/^sha256:/, "").match(/.{1,8}/g) || [];
      digits.hidden = !groups.length;
      digits.textContent = "";
      groups.forEach(function (group, i) {
        var part = document.createElement(i === 0 || i === groups.length - 1 ? "b" : "span");
        part.textContent = group;
        digits.appendChild(part);
      });
    }
    // One question at a time. The "close" event comes a moment after the dialog closed: when
    // the next question is already open, the event is the last one's and answers nothing.
    var pending = null;
    function settle(yes) { var answer = pending; pending = null; if (answer) answer(yes); }
    function ask(what) {
      if (!dialog.showModal) return Promise.resolve(window.confirm(what.text));
      settle(false);
      if (dialog.open) dialog.close();
      return new Promise(function (resolve) {
        pending = resolve;
        dress(what);
        words.textContent = what.text || "";
        if (what.digest) {  // read aloud and found by a text search; the groups are for the eye
          var whole = document.createElement("span");
          whole.className = "sr";
          whole.textContent = " digest " + what.digest;
          words.appendChild(whole);
        }
        dialog.returnValue = "";
        dialog.showModal();
        if (what.tone !== "danger") ok.focus();
      });
    }
    ask.form = function (form) {
      var d = form.dataset;
      return ask({ title: d.confirmTitle, text: d.confirm, label: d.confirmLabel, tone: d.confirmTone, digest: d.confirmDigest });
    };
    dialog.addEventListener("close", function () {
      if (dialog.open) return;
      dress({});
      settle(dialog.returnValue === "ok");
    });
    window.AiabConfirm = ask;
  })();

  // ---- menus
  function menus() { return document.querySelectorAll("details.menu[open]"); }
  function closeMenus(except) {
    menus().forEach(function (menu) { if (menu !== except) menu.open = false; });
  }
  document.addEventListener("toggle", function (event) {
    var menu = event.target;
    if (!(menu instanceof Element) || !menu.matches("details.menu")) return;
    menu.removeAttribute("data-up");
    if (!menu.open) return;
    closeMenus(menu);
    var list = menu.querySelector(".menu-list");
    if (!list) return;
    var box = list.getBoundingClientRect(), top = menu.getBoundingClientRect().top;
    if (box.bottom > window.innerHeight - 8 && top - box.height > 8) menu.setAttribute("data-up", "");
  }, true);
  document.addEventListener("click", function (event) {
    var at = event.target instanceof Element ? event.target.closest("details.menu") : null;
    closeMenus(at);
    if (at && event.target.closest(".menu-list :is(a, button)")) {
      at.open = false;
      at.querySelector("summary").focus();  // a dialog the entry opens gives the focus back here
    }
  });
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    menus().forEach(function (menu) {
      menu.open = false;
      var summary = menu.querySelector("summary");
      if (summary) summary.focus();
    });
  });
  window.addEventListener("blur", function () { closeMenus(null); });  // a click in the builder's frame

  // ---- copy buttons
  var said = null;
  function say(words) {
    if (!said) {
      said = document.createElement("div");
      said.className = "sr";
      said.setAttribute("aria-live", "polite");
      document.body.appendChild(said);
    }
    said.textContent = "";
    setTimeout(function () { said.textContent = words; }, 50);
  }
  function copied(button, ok) {
    var words = ok ? "Copied" : "Not copied";
    say(words);
    if (button.dataset.copying) return;
    button.dataset.copying = "1";
    var inside = button.innerHTML, icon = button.classList.contains("icon-btn"), svg = button.querySelector("svg");
    if (!icon) {
      button.style.width = button.getBoundingClientRect().width + "px";
      button.textContent = words;
    } else if (svg && ok) svg.innerHTML = '<path d="M20 6 9 17l-5-5"/>';
    setTimeout(function () {
      button.innerHTML = inside;
      button.style.width = "";
      delete button.dataset.copying;
    }, 1500);
  }
  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise(function (resolve, reject) {  // plain http
      var area = document.createElement("textarea");
      area.value = text;
      area.className = "sr";
      document.body.appendChild(area);
      area.select();
      var done = document.execCommand("copy");
      area.remove();
      if (done) resolve(); else reject(new Error("copy"));
    });
  }
  document.addEventListener("click", function (event) {
    var button = event.target instanceof Element ? event.target.closest("[data-copy], [data-copy-from]") : null;
    if (!button) return;
    event.preventDefault();
    var from = button.dataset.copyFrom && document.getElementById(button.dataset.copyFrom);
    var text = from ? from.textContent.trim() : button.dataset.copy || "";
    copy(text).then(function () { copied(button, true); button.focus(); }, function () { copied(button, false); });
  });

  // ---- a button at work
  var working = [];
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || !form || !form.dataset || !form.dataset.loading) return;
    var button = event.submitter || form.querySelector("button:not([type=button])");
    if (!button) return;
    var words = button.innerHTML;
    button.style.minWidth = button.getBoundingClientRect().width + "px";
    // After the browser has read the form: a button that is off would not send its own value.
    setTimeout(function () {
      button.textContent = form.dataset.loading;
      button.classList.add("is-loading");
      button.disabled = true;
      working.push([button, words]);
    }, 0);
  });
  window.addEventListener("pageshow", function (event) {  // back from the page it led to
    if (!event.persisted) return;
    working.splice(0).forEach(function (one) {
      one[0].disabled = false;
      one[0].classList.remove("is-loading");
      one[0].innerHTML = one[1];
      one[0].style.minWidth = "";
    });
  });

  // ---- moments that play once
  if (document.querySelector("[data-once]") && window.history.replaceState) {
    var url = new URL(window.location.href);
    window.AiabPage = url.href;  // live.js keeps asking for this one: the message and the drawn
                                 // line stay on this view of the page
    url.searchParams.delete("msg");
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
  }
})();
