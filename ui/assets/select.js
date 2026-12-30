// The site's own dropdown. Every <select> on a page is kept in its form (it still carries
// the value and its change handlers) but hidden; a button and a list stand in for it.
(function () {
  function enhance(select) {
    if (select.dataset.sel) return;
    select.dataset.sel = "1";
    var box = document.createElement("span");
    box.className = "sel";
    var button = document.createElement("button");
    button.type = "button";
    button.className = "sel-btn";
    button.setAttribute("aria-haspopup", "listbox");
    button.setAttribute("aria-expanded", "false");
    if (select.id) { button.id = select.id + "-button"; }
    button.disabled = select.disabled;
    // Its name is the select's: aria-label, or its <label> (a click on which opens this one).
    var label = select.labels && select.labels[0];
    var name = select.getAttribute("aria-label") || (label ? label.textContent.trim() : "");
    if (label && button.id && label.htmlFor === select.id) label.htmlFor = button.id;
    var value = document.createElement("span");
    value.className = "sel-value";
    var caret = document.createElement("span");
    caret.className = "sel-caret";
    caret.setAttribute("aria-hidden", "true");
    button.appendChild(value);
    button.appendChild(caret);
    var list = document.createElement("ul");
    list.className = "sel-list";
    list.setAttribute("role", "listbox");
    list.hidden = true;

    function show() {
      var chosen = select.options[select.selectedIndex];
      value.textContent = chosen ? chosen.textContent : "";
      if (name) button.setAttribute("aria-label", name + ": " + value.textContent.trim());
      button.disabled = select.disabled;
      Array.prototype.forEach.call(list.children, function (li, k) {
        li.firstChild.classList.toggle("on", k === select.selectedIndex);
        li.setAttribute("aria-selected", k === select.selectedIndex ? "true" : "false");
      });
    }
    function close() {
      list.hidden = true;
      box.classList.remove("is-open");
      button.setAttribute("aria-expanded", "false");
    }
    function open() {
      list.hidden = false;
      box.classList.add("is-open");
      box.classList.remove("sel--up");
      button.setAttribute("aria-expanded", "true");
      // Upwards when the list would leave the window and there is room above.
      var need = list.getBoundingClientRect(), at = button.getBoundingClientRect();
      if (need.bottom > window.innerHeight - 8 && at.top - need.height > 8) box.classList.add("sel--up");
      go(select.selectedIndex);
    }
    function go(k) {
      var li = list.children[Math.max(0, Math.min(k, list.children.length - 1))];
      if (li) li.firstChild.focus();
    }
    function fill() {
      list.textContent = "";
      Array.prototype.forEach.call(select.options, function (option, k) {
        var li = document.createElement("li");
        li.setAttribute("role", "option");
        var item = document.createElement("button");
        item.type = "button";
        item.textContent = option.textContent;
        item.addEventListener("click", function () {
          close();
          button.focus();
          if (select.selectedIndex === k) return;
          select.selectedIndex = k;
          show();
          select.dispatchEvent(new Event("change", { bubbles: true }));
        });
        li.appendChild(item);
        list.appendChild(li);
      });
    }
    function names() { return Array.prototype.map.call(select.options, function (o) { return o.textContent; }).join("\n"); }
    var filled = names();
    fill();
    // After a background refresh (live.js): gone with its select, or showing its new options.
    box.selSync = function () {
      if (!select.isConnected) { box.remove(); return; }
      if (names() !== filled) { filled = names(); fill(); }
      show();
    };
    button.addEventListener("click", function () { if (list.hidden) open(); else close(); });
    // The arrows, Home and End move in the list; Escape closes it and gives the focus back.
    box.addEventListener("keydown", function (e) {
      if (list.hidden) {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); open(); }
        return;
      }
      var at = Array.prototype.indexOf.call(list.children, document.activeElement && document.activeElement.parentNode);
      var to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: list.children.length - 1 }[e.key];
      if (to !== undefined) { e.preventDefault(); go(to); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); button.focus(); }
      else if (e.key === "Tab") close();
    });
    document.addEventListener("mousedown", function (e) { if (!box.contains(e.target)) close(); });
    select.addEventListener("change", show);
    box.appendChild(button);
    box.appendChild(list);
    box.setAttribute("data-live-own", "");  // live.js leaves it in place
    select.hidden = true;
    select.parentNode.insertBefore(box, select.nextSibling);
    show();
  }
  function all() { Array.prototype.forEach.call(document.querySelectorAll("select"), enhance); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", all); else all();
  document.addEventListener("live:update", function () {
    Array.prototype.forEach.call(document.querySelectorAll(".sel"), function (box) { if (box.selSync) box.selSync(); });
    all();
  });
})();
