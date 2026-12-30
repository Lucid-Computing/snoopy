// Node check of assets/product/flow.js (run by test_product_flow.py), on a small stand-in for
// the browser: there is no jsdom in this repository. The stand-in reads the HTML it is given
// with a parser of a few lines, so the pages below are plain and well formed.
// Prints "ok" or throws. How the pages behave in a real browser is checked by hand.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const vm = require("node:vm");

// ---------------------------------------------------------------- a small DOM

const VOID = new Set(["input", "br", "link"]);
const escape = (text) => text.replace(/&/g, "&amp;").replace(/</g, "&lt;");

class Text {
  constructor(data) { this.data = data; this.parentNode = null; }
  get textContent() { return this.data; }
  get outerHTML() { return escape(this.data); }
}

function matches(el, selector) {
  return selector.split(",").some((one) => {
    const steps = one.trim().split(/\s+/);
    const simple = (node, step) => {
      const parts = step.match(/^[a-z0-9]+|#[\w-]+|\.[\w-]+|\[[^\]]+\]|:not\(\[[^\]]+\]\)|:hover/g);
      assert.equal(parts.join(""), step, `the stand-in cannot read ${step}`);
      return parts.every((part) => {
        if (part[0] === "#") return node.id === part.slice(1);
        if (part[0] === ".") return node.className.split(" ").includes(part.slice(1));
        if (part === ":hover") return Boolean(node.page.world.pointed && node.contains(node.page.world.pointed));
        if (part[0] === ":") return !simple(node, part.slice(5, -1));
        if (part[0] === "[") {
          const [name, value] = part.slice(1, -1).split("=");
          return node.hasAttribute(name) && (value === undefined || node.getAttribute(name) === value);
        }
        return node.localName === part;
      });
    };
    if (!simple(el, steps.pop())) return false;
    for (let up = el.parentNode; steps.length; up = up.parentNode) {
      if (!up || !up.localName) return false;
      if (simple(up, steps[steps.length - 1])) steps.pop();
    }
    return true;
  });
}

const camel = (name) => name.replace(/-([a-z])/g, (_, c) => c.toUpperCase());
const kebab = (name) => name.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

class Element {
  constructor(page, name, attributes = {}) {
    this.page = page; this.localName = name; this.attributes = { ...attributes };
    this.childNodes = []; this.parentNode = null; this.typed = null;
    this.dataset = new Proxy({}, {
      get: (_, key) => this.attributes[`data-${kebab(key)}`],
      set: (_, key, value) => { this.attributes[`data-${kebab(key)}`] = String(value); return true; },
    });
  }
  get tagName() { return this.localName.toUpperCase(); }
  get id() { return this.attributes.id || ""; }
  set id(v) { this.attributes.id = v; }
  get className() { return this.attributes.class || ""; }
  set className(v) { this.attributes.class = v; }
  get type() { return this.attributes.type || (this.localName === "input" ? "text" : ""); }
  get name() { return this.attributes.name || ""; }
  get defaultValue() { return this.localName === "textarea" ? this.textContent : this.attributes.value || ""; }
  get value() { return this.typed === null ? this.defaultValue : this.typed; }
  set value(v) { this.typed = v; }
  get disabled() { return "disabled" in this.attributes; }
  set disabled(v) { if (v) this.attributes.disabled = ""; else delete this.attributes.disabled; }
  get defaultChecked() { return "checked" in this.attributes; }
  get checked() { return this.picked === undefined ? this.defaultChecked : this.picked; }
  set checked(v) { this.picked = v; }
  get open() { return "open" in this.attributes; }
  set open(v) { if (v) this.attributes.open = ""; else delete this.attributes.open; }
  set tabIndex(v) { this.attributes.tabindex = String(v); }
  get form() { return this.closest("form"); }
  hasAttribute(n) { return n in this.attributes; }
  getAttribute(n) { return n in this.attributes ? this.attributes[n] : null; }
  setAttribute(n, v) { this.attributes[n] = String(v); }
  removeAttribute(n) { delete this.attributes[n]; }
  append(...kids) {
    for (const kid of kids) {
      const node = typeof kid === "string" ? new Text(kid) : kid;
      node.parentNode = this;
      this.childNodes.push(node);
    }
  }
  replaceChildren(...kids) { this.childNodes = []; this.append(...kids); }
  at() { return this.parentNode.childNodes.indexOf(this); }
  after(node) { node.parentNode = this.parentNode; this.parentNode.childNodes.splice(this.at() + 1, 0, node); }
  remove() { this.parentNode.childNodes.splice(this.at(), 1); this.parentNode = null; }
  replaceWith(node) {
    node.parentNode = this.parentNode;
    this.parentNode.childNodes.splice(this.at(), 1, node);
    this.parentNode = null;
  }
  get all() { return this.childNodes.flatMap((n) => (n.localName ? [n, ...n.all] : [])); }
  querySelectorAll(s) { return this.all.filter((n) => matches(n, s)); }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; }
  matches(s) { return matches(this, s); }
  contains(n) { return n === this || this.all.includes(n); }
  closest(s) { for (let n = this; n && n.localName; n = n.parentNode) if (matches(n, s)) return n; return null; }
  get textContent() { return this.childNodes.map((n) => n.textContent).join(""); }
  set textContent(v) { this.replaceChildren(v); }
  get outerHTML() {
    const names = Object.entries(this.attributes).map(([n, v]) => ` ${n}="${escape(v)}"`).join("");
    const inside = this.childNodes.map((n) => n.outerHTML).join("");
    return VOID.has(this.localName) ? `<${this.localName}${names}>` : `<${this.localName}${names}>${inside}</${this.localName}>`;
  }
  focus() { this.page.world.document.activeElement = this; }
  scrollIntoView() { this.page.world.scrolledTo = this; }
}

class Page {
  constructor(world, html) {
    this.world = world; this.listeners = {}; this.hidden = false; this.activeElement = null;
    this.root = new Element(this, "html");
    const open = [this.root];
    for (const [, closing, name, rest, text] of html.matchAll(/<(\/?)([a-z0-9]+)([^>]*)>|([^<]+)/g)) {
      const top = open[open.length - 1];
      if (text !== undefined) { top.append(text.replace(/&lt;/g, "<").replace(/&amp;/g, "&")); continue; }
      if (closing) { assert.equal(open.pop().localName, name); continue; }
      const attributes = {};
      for (const [, n, v] of rest.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) attributes[n] = v || "";
      const el = new Element(this, name, attributes);
      top.append(el);
      if (!VOID.has(name)) open.push(el);
    }
    this.title = this.root.querySelector("title")?.textContent || "";
  }
  get body() { return this.root.querySelector("body"); }
  querySelector(s) { return this.root.querySelector(s); }
  querySelectorAll(s) { return this.root.querySelectorAll(s); }
  getElementById(id) { return this.root.all.find((n) => n.id === id) || null; }
  createElement(name) { return new Element(this, name); }
  createElementNS(_, name) { return new Element(this, name); }
  adoptNode(node) { return node; }
  addEventListener(type, act) { (this.listeners[type] ||= []).push(act); }
  dispatchEvent(event) { for (const act of this.listeners[event.type] || []) act(event); }
}

// ---------------------------------------------------------------- a browser with one tab

const ORIGIN = "http://127.0.0.1:8093";
const script = readFileSync(process.argv[2], "utf8");

const answer = (html, more = {}) => ({
  status: 200, url: "", headers: {}, body: html, ...more,
});

function browse(address, html, server) {
  const world = { asked: [], went: [], steps: [], updates: 0, timers: [], scrolledTo: null, pointed: null };
  const at = new URL(address, ORIGIN);
  const location = {
    get href() { return at.href; }, get pathname() { return at.pathname; },
    get search() { return at.search; }, get hash() { return at.hash; },
    assign: (to) => world.went.push(to), reload: () => world.went.push("reload"),
    replace: (to) => world.went.push(`replace ${to}`),
  };
  const change = (kind) => (_, __, to) => { world.steps.push(kind); at.href = new URL(to, at.href).href; };
  world.document = new Page(world, html);
  const listeners = {};
  const context = {
    document: world.document, location, URL, URLSearchParams, console,
    history: { pushState: change("push"), replaceState: change("replace") },
    DOMParser: class { parseFromString(text) { return new Page(world, text); } },
    CustomEvent: class { constructor(type) { this.type = type; } },
    FormData: class {
      constructor(form) { this.fields = form.querySelectorAll("input, textarea").map((f) => [f.name, f.value]); }
      [Symbol.iterator]() { return this.fields[Symbol.iterator](); }
    },
    setTimeout: (act, ms) => { world.timers.push(ms); world.due = act; return world.timers.length; },
    clearTimeout: () => {},
    scrollTo: () => { world.scrolledTo = "top"; },
    addEventListener: (type, act) => { listeners[type] = act; },
    fetch: async (to, options = {}) => {
      world.asked.push([options.method || "GET", to, options.body ? String(options.body) : "", options.headers || {}]);
      const given = await server(to, options, world);
      if (!given) throw new TypeError("the network failed");
      const headers = { "content-type": "text/html; charset=utf-8", ...given.headers };
      return {
        status: given.status, ok: given.status < 400, url: given.url,
        headers: { get: (name) => headers[name.toLowerCase()] ?? null },
        text: async () => given.body, json: async () => JSON.parse(given.body),
      };
    },
  };
  world.document.addEventListener("product:updated", () => { world.updates += 1; });
  vm.createContext(context);
  vm.runInContext(script, context);
  world.Flow = context.Flow; world.parts = context.FlowParts; world.location = location; world.context = context; world.popstate = () => listeners.popstate();
  world.submit = async (selector) => {
    const form = world.document.querySelector(selector);
    const event = { type: "submit", target: form, submitter: form.querySelector("button"), preventDefault() { this.defaultPrevented = true; } };
    world.document.dispatchEvent(event);
    await new Promise((done) => setImmediate(done));
    await new Promise((done) => setImmediate(done));
    return event;
  };
  return world;
}

const shell = (main, { needs = "1", refresh = "30", nav = "" } = {}) =>
  `<title>Snoopy</title><body data-refresh="${refresh}"><nav><a href="/">Home</a><a href="/plans"${nav}>Plans</a>` +
  `<span id="nav-home" data-live>${needs}</span></nav><main>${main}</main></body>`;

// ---------------------------------------------------------------- the cases

const cases = {
  async "a live element that changed is replaced, and nothing else"() {
    const w = browse("/", shell('<h1>Home</h1><div id="live-main" data-live>one</div><p id="other">old</p>'),
      () => answer(shell('<h1>Home</h1><div id="live-main" data-live>two</div><p id="other">new</p>')));
    const needs = w.document.getElementById("nav-home");
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("live-main").textContent, "two");
    assert.equal(w.document.getElementById("other").textContent, "old");
    assert.equal(w.document.getElementById("nav-home"), needs, "the same HTML: the element stays");
    assert.equal(w.updates, 1);
    await w.Flow.refresh();
    assert.equal(w.updates, 1, "nothing changed, nothing is announced");
  },

  async "an element that holds the focus or typed text stays"() {
    const page = (text) => shell(`<div id="live-main" data-live>${text}<textarea name="body"></textarea></div>`);
    const w = browse("/", page("one"), () => answer(page("two")));
    const live = w.document.getElementById("live-main");
    live.querySelector("textarea").value = "half a sentence";
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("live-main"), live);
    live.querySelector("textarea").value = "";
    live.querySelector("textarea").focus();
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("live-main"), live);
    w.document.activeElement = null;
    await w.Flow.refresh();
    assert.match(w.document.getElementById("live-main").textContent, /two/);
  },

  async "a version replaced under the reader keeps what the reader saw"() {
    const page = (text, seen) => shell(`<h1>Version 3</h1><div id="version-head" data-live data-seen="${seen}">${text}</div>`);
    const w = browse("/plans/x/versions/3/code?base=1", page("Yours to sign.", "proposed"), (to) =>
      to.includes("seen=proposed")
        ? answer(page("Version 4 replaced version 3. Signing is off on this page.", "other"))
        : answer(page("Version 4 replaced this version.", "other")));
    for (let i = 0; i < 2; i += 1) {
      await w.Flow.refresh();
      assert.equal(w.asked[i][1], "/plans/x/versions/3/code?base=1&seen=proposed", "the reader still has version 3");
      assert.match(w.document.getElementById("version-head").textContent, /Signing is off/);
      assert.equal(w.document.getElementById("version-head").dataset.seen, "proposed");
    }
    assert.equal(w.updates, 1);
    assert.deepEqual(w.steps, []);
  },

  async "an open disclosure stays open, a closed one closed, and neither counts as a change"() {
    const page = (text, open = "") => shell(`<div id="live-main" data-live>${text}<details id="a"${open}><p>one</p></details><details id="b" open><p>two</p></details></div>`);
    let text = "one";
    const w = browse("/data", page(text), () => answer(page(text)));
    w.document.getElementById("a").open = true;
    w.document.getElementById("b").open = false;
    await w.Flow.refresh();
    assert.equal(w.updates, 0, "only the reader changed something");
    text = "two";
    await w.Flow.refresh();
    assert.equal(w.updates, 1);
    assert.match(w.document.getElementById("live-main").textContent, /^two/);
    assert.equal(w.document.getElementById("a").open, true);
    assert.equal(w.document.getElementById("b").open, false);
  },

  async "a choice that is not sent, an open menu and a part to keep are left alone"() {
    for (const [inside, act] of [
      ['<input type="radio" name="source" value="prod">', (live) => { live.querySelector("input").checked = true; }],
      ['<details data-menu><p>All plans</p></details>', (live) => { live.querySelector("details").open = true; }],
      ['<p data-keep>Signing</p>', () => {}],
    ]) {
      const page = (text) => shell(`<div id="live-main" data-live>${text}${inside}</div>`);
      const w = browse("/plans/x", page("one"), () => answer(page("two")));
      act(w.document.getElementById("live-main"));
      await w.Flow.refresh();
      assert.match(w.document.getElementById("live-main").textContent, /^one/);
    }
  },

  async "on Home the part under the pointer waits, elsewhere it does not"() {
    const page = (text) => shell(`<div id="home-needs" data-live><a href="/plans/x">${text}</a></div>`);
    const w = browse("/", page("one"), () => answer(page("two")));
    w.pointed = w.document.querySelector("main a");
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("home-needs").textContent, "one");
    w.pointed = null;
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("home-needs").textContent, "two");
    const other = browse("/plans", page("one"), () => answer(page("two")));
    other.pointed = other.document.querySelector("main a");
    await other.Flow.refresh();
    assert.equal(other.document.getElementById("home-needs").textContent, "two");
  },

  async "a live part inside one that is replaced goes with it"() {
    const page = (text) => shell(`<div id="outer" data-live>${text}<div id="inner" data-live>${text}</div></div>`);
    const w = browse("/plans/x", page("one"), () => answer(page("two")));
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("outer").textContent, "twotwo");
    assert.equal(w.document.querySelectorAll("#inner").length, 1);
  },

  async "a run that ended is another page at the same address, without a step"() {
    const page = (kind, text, refresh) => shell(`<h1>Run 3</h1><nav id="tabs">${text}</nav><div id="run-body" data-kind="${kind}"><button>${text}</button></div>`, { refresh });
    let now = page("live", "Stage 3", "1");
    const w = browse("/plans/x/runs/3", now, () => answer(now));
    w.document.querySelector("button").focus();
    await w.Flow.refresh();
    assert.equal(w.updates, 0);
    now = page("result", "Result", "30");
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("tabs").textContent, "Result");
    assert.equal(w.document.body.dataset.refresh, "30");
    assert.equal(w.document.activeElement.localName, "main", "the focused button is gone");
    assert.deepEqual([w.steps, w.went, w.updates, w.scrolledTo], [[], [], 1, null]);
  },

  async "a live update moves no focus, no scroll and no step"() {
    const page = (text) => shell(`<h1>Home</h1><a href="/x">x</a><div id="live-main" data-live>${text}</div>`);
    const w = browse("/", page("one"), () => answer(page("two")));
    const link = w.document.querySelector("main a");
    link.focus();
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("live-main").textContent, "two");
    assert.equal(w.document.activeElement, link);
    assert.deepEqual([w.steps, w.scrolledTo], [[], null]);
  },

  async "the stage a run arrives at opens, the one it leaves closes, and the reader's own stay"() {
    const stages = (at) => shell('<div id="run-stages" data-live>' + [1, 2, 3, 4].map((n) =>
      `<details id="stage-${n}"${n === at ? ' aria-current="step" open' : ""}><summary>Stage ${n}</summary>${n < at ? "Done" : "Next"}</details>`).join("") + "</div>", { refresh: "1" });
    let now = stages(1);
    const w = browse("/plans/x/runs/3", now, () => answer(now));
    const open = () => w.document.querySelectorAll("details").filter((d) => d.open).map((d) => d.id);
    w.document.getElementById("stage-4").open = true; // the reader
    now = stages(2);
    await w.Flow.refresh();
    assert.deepEqual(open(), ["stage-2", "stage-4"]);
    w.document.getElementById("stage-2").open = false;
    await w.Flow.refresh();
    assert.deepEqual(open(), ["stage-4"], "what the reader closed stays closed");
    assert.equal(w.updates, 1, "and nothing is replaced for it");
    now = stages(3);
    await w.Flow.refresh();
    assert.deepEqual(open(), ["stage-3", "stage-4"]);
  },

  async "the line of a disclosure keeps the focus, and its part still says what is true"() {
    const page = (text, more = "") => shell(`<div id="run-stages" data-live><details id="stage-2"><summary>Attest</summary>${text}</details>${more}</div>`);
    const gone = shell('<div id="run-stages" data-live>two</div>');
    let now = page("two");
    const w = browse("/plans/x/runs/3", page("one"), () => answer(now));
    const line = () => w.document.querySelector("#stage-2 summary");
    line().focus();
    const before = line();
    await w.Flow.refresh();
    assert.match(w.document.getElementById("run-stages").textContent, /two/);
    assert.notEqual(line(), before);
    assert.equal(w.document.activeElement, line());
    assert.equal(w.scrolledTo, null);
    now = gone; // no such line to give the focus back to: the part stays
    await w.Flow.refresh();
    assert.equal(w.document.activeElement, line());
    now = page("three", "<textarea></textarea>");
    await w.Flow.refresh();
    w.document.querySelector("textarea").value = "half a sentence"; // typed text still holds it
    now = page("four", "<textarea></textarea>");
    await w.Flow.refresh();
    assert.match(w.document.getElementById("run-stages").textContent, /three/);
  },

  async "a connection with nothing left to ask leads to its plan, any other page stays"() {
    const moved = () => answer(shell("<h1>Plan</h1>"), { url: `${ORIGIN}/plans/x` });
    let w = browse("/connect/1", shell('<div id="connect-state" data-live>Checking</div>', { refresh: "1" }), moved);
    await w.Flow.refresh();
    assert.deepEqual(w.went, [`replace ${ORIGIN}/plans/x`]);
    w = browse("/plans/x/versions/2", shell('<div id="version-head" data-live>One</div>'), moved);
    await w.Flow.refresh();
    assert.deepEqual(w.went, []);
    assert.equal(w.document.getElementById("version-head").textContent, "One");
  },

  async "what the page has to say meanwhile is said, once, and replaces no message"() {
    const page = (said) => shell(`<h1>Connect a repository</h1><div id="message" role="status">${said}</div>`);
    let w = browse("/connect/1", page(""), () => answer(page("Connected. Version 1 is built.")));
    await w.Flow.refresh();
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("message").textContent, "Connected. Version 1 is built.");
    assert.equal(w.updates, 1);
    w = browse("/connect/1", page("Try again."), () => answer(page("Connected.")));
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("message").textContent, "Try again.");
  },

  async "Back and Forward ask the side panel first"() {
    const w = browse("/plans/x", shell("<h1>Plan</h1>"), () => answer(shell("")));
    let mine = true;
    const asked = [];
    w.context.Panel = { go: (to) => { asked.push(to); return mine; } };
    w.context.history.pushState(null, "", "/plans/x?step=read");
    w.Flow.settle();
    w.context.history.pushState(null, "", "/plans/x");
    w.popstate();
    assert.deepEqual([asked, w.went], [[`${ORIGIN}/plans/x`], []]);
    mine = false;
    w.popstate();
    assert.deepEqual(w.went, [], "this page is drawn");
    w.context.history.pushState(null, "", "/plans/x/versions");
    w.popstate();
    assert.deepEqual(w.went, ["reload"]);
  },

  async "an answer at the same page, or of a form that says so, adds no step"() {
    const page = (attributes) => shell(`<h1>Plan</h1><form data-flow${attributes} method="post" action="/c"><button>Do</button></form>`);
    for (const [from, attributes, to, step] of [
      ["/plans/x/settings", "", "/plans/x/settings?m=source-saved", "replace"],
      ["/connect", " data-replace", "/connect/1", "replace"],
      ["/plans/x/versions/2", "", "/plans/x/versions/2/code?m=review-started", "push"],
    ]) {
      const w = browse(from, page(attributes), (_, options) =>
        options.method === "POST" ? answer("", { headers: { "x-flow-location": to } }) : answer(page("")));
      await w.submit("form");
      assert.deepEqual([w.steps, w.location.href], [[step], ORIGIN + to]);
    }
  },

  async "the breadcrumb is that of the page that came"() {
    const page = (crumb) => `<title>${crumb}</title><body data-refresh="30"><div class="topbar">${crumb}</div><main><h1>${crumb}</h1><form data-flow data-replace method="post" action="/s"><button>Save</button></form></main></body>`;
    const w = browse("/connect/1", page("Connect a repository"), (_, options) =>
      options.method === "POST" ? answer("", { headers: { "x-flow-location": "/plans/x" } }) : answer(page("Subscription use")));
    await w.submit("form");
    assert.equal(w.document.querySelector(".topbar").textContent, "Subscription use");
    assert.equal(w.document.title, "Subscription use");
  },

  async "the answer that stands on the line of its button takes the focus"() {
    const page = (said) => shell(`<h1>Versions</h1><div id="message"></div><div class="check-line" id="check-line" data-live>${said}<form data-flow data-replace method="post" action="/plans/x/check"><button>Check for new commits</button></form></div>`);
    const w = browse("/plans/x/versions", page("<span>Checked 08:45 UTC.</span>"), (_, options) =>
      options.method === "POST"
        ? answer("", { headers: { "x-flow-location": "/plans/x/versions?m=check-none" } })
        : answer(page('<span role="status">No new commit on main since a41c9e2.</span>')));
    await w.submit("form");
    assert.match(w.document.activeElement.textContent, /No new commit/);
  },

  async "nothing is asked for in a hidden tab or under an open dialog"() {
    const w = browse("/", shell('<dialog open><p>Sign</p></dialog>'), () => answer(shell("")));
    await w.Flow.refresh();
    w.document.querySelector("dialog").removeAttribute("open");
    w.document.hidden = true;
    await w.Flow.refresh();
    assert.equal(w.asked.length, 0);
  },

  async "a dialog opened while the answer was on its way is left alone"() {
    const page = (text) => shell(`<div id="live-main" data-live>${text}</div><dialog><p>Sign</p></dialog>`);
    const w = browse("/", page("one"), (_, __, world) => {
      world.document.querySelector("dialog").setAttribute("open", "");
      return answer(page("two"));
    });
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("live-main").textContent, "one");
  },

  async "a sign-in page never replaces anything"() {
    const w = browse("/plans", shell('<div id="live-main" data-live>plans</div>'), () =>
      answer('<body><main><div id="live-main" data-live>Sign in</div></main></body>', { url: `${ORIGIN}/login?next=/plans` }));
    await w.Flow.refresh();
    assert.equal(w.document.getElementById("live-main").textContent, "plans");
    assert.deepEqual(w.went, []);
  },

  async "the page is asked for less often while the server does not answer"() {
    const w = browse("/", shell("", { refresh: "1" }), () => null);
    assert.equal(w.timers.at(-1), 1000);
    for (let i = 0; i < 7; i += 1) await w.due();
    assert.deepEqual(w.timers.slice(1), [2000, 4000, 8000, 16000, 32000, 60000, 60000]);
  },

  async "a form is sent in place and its page replaces this one"() {
    const form = '<form data-flow method="post" action="/plans/x/reviews/2/threads?version=3"><textarea name="body"></textarea><button data-busy="Saving">Comment</button></form>';
    const other = '<form data-flow method="post" action="/other"><textarea name="body"></textarea><button>Reply</button></form>';
    let during;
    const w = browse("/plans/x/reviews/2", shell(`<h1>Review</h1>${form}${other}`), (to, options, world) => {
      if (options.method === "POST") {
        during = world.document.querySelector("button").outerHTML;
        return answer("", { headers: { "x-flow-location": "/plans/x/reviews/2?tab=files#file-a-L10" } });
      }
      return answer(shell(`<h1>Review</h1><p id="file-a-L10">line</p>${other}`, { needs: "2", nav: ' aria-current="page"' }));
    });
    const [mine, theirs] = w.document.querySelectorAll("textarea");
    mine.value = "a & b";
    theirs.value = "not sent yet";
    const event = await w.submit("form");
    assert.equal(event.defaultPrevented, true);
    assert.deepEqual(w.asked[0].slice(0, 3), ["POST", "/plans/x/reviews/2/threads?version=3", "body=a+%26+b"]);
    assert.equal(w.asked[0][3]["X-Flow"], "1");
    assert.equal(during, '<button data-busy="Saving" disabled="" aria-busy="true">Saving</button>');
    assert.equal(w.asked[1][1], "/plans/x/reviews/2?tab=files");
    assert.equal(w.location.href, `${ORIGIN}/plans/x/reviews/2?tab=files#file-a-L10`);
    assert.equal(w.document.activeElement.id, "file-a-L10");
    assert.equal(w.scrolledTo.id, "file-a-L10");
    assert.equal(w.document.getElementById("nav-home").textContent, "2");
    assert.equal(w.document.querySelectorAll("nav a")[1].getAttribute("aria-current"), "page");
    assert.equal(w.document.querySelector("textarea").value, "not sent yet");
    assert.equal(w.updates, 1);
    w.popstate();
    assert.deepEqual(w.went, [], "the fragment alone changed: nothing to load");
  },

  async "the focus goes to the message of the answer"() {
    const w = browse("/plans/x", shell('<h1>Plan</h1><form data-flow method="post" action="/plans/x/check"><button>Check</button></form>'), (to, options) =>
      options.method === "POST"
        ? answer("", { headers: { "x-flow-location": "/plans?m=removed" } })
        : answer(shell('<h1>Plans</h1><div id="message" class="message" role="status">The plan was removed.</div>', { refresh: "1" })));
    await w.submit("form");
    assert.equal(w.document.activeElement.id, "message");
    assert.equal(w.document.body.dataset.refresh, "1");
    assert.equal(w.timers.at(-1), 1000);
  },

  async "a page that needs another stylesheet is opened, not drawn here"() {
    const page = (sheet) => `<body data-refresh="30"><link rel="stylesheet" href="${sheet}"><main><h1>${sheet}</h1><form data-flow method="post" action="/s"><button>Save</button></form></main></body>`;
    const to = (sheet) => (at, options) =>
      options.method === "POST" ? answer("", { headers: { "x-flow-location": "/plans/x" } }) : answer(page(sheet));
    let w = browse("/connect/1", page("/simple.css?v=1"), to("/plan.css?v=1"));
    await w.submit("form");
    assert.deepEqual(w.went, [`${ORIGIN}/plans/x`]);
    assert.equal(w.document.querySelector("h1").textContent, "/simple.css?v=1");
    w = browse("/connect/1", page("/plan.css?v=1"), to("/plan.css?v=2")); // the same file, newer
    await w.submit("form");
    assert.deepEqual(w.went, []);
    assert.equal(w.document.querySelector("h1").textContent, "/plan.css?v=2");
    const inks = (name) => (at, options) =>
      options.method === "POST"
        ? answer("", { headers: { "x-flow-location": "/plans/x" } })
        : answer(page("/plan.css?v=1").replace("<h1>", `<link rel="stylesheet" href="/inks/${name}.css"><h1>`));
    w = browse("/connect/1", page("/plan.css?v=1"), inks("5e")); // the inks of a seal come with <main>
    await w.submit("form");
    assert.deepEqual(w.went, []);
  },

  async "a refused form keeps its text and says why beside it"() {
    const w = browse("/x", shell('<h1>Review</h1><form data-flow method="post" action="/c"><textarea name="body"></textarea><button>Comment</button></form>'), () =>
      answer(shell('<h1>Review</h1><div id="message">The comment is empty. &lt;b>Nothing was saved.</div>'), { status: 422 }));
    const field = w.document.querySelector("textarea");
    field.value = " ";
    await w.submit("form");
    assert.equal(w.document.querySelector("textarea"), field);
    const said = w.document.querySelector("[data-said]");
    assert.equal(said.textContent, "The comment is empty. <b>Nothing was saved.");
    assert.equal(said.getAttribute("role"), "alert");
    assert.equal(w.document.activeElement, said);
    assert.equal(w.document.querySelector("button").disabled, false);
    assert.equal(w.document.querySelector("button").textContent, "Comment");
    await w.submit("form");
    assert.equal(w.document.querySelectorAll("[data-said]").length, 1);
  },

  async "a refusal about one field stands beside it, and goes when the form is sent again"() {
    const form = (row) => shell(`<h1>Connect a repository</h1><form data-flow method="post" action="/connect">${row}<button>Connect repository</button></form>`);
    const w = browse("/connect", form('<input type="text" id="f-url" name="url" aria-describedby="f-url-hint"><p class="hint" id="f-url-hint">An https address.</p>'), () =>
      answer(form('<input type="text" id="f-url" name="url" aria-invalid="true" aria-describedby="f-url-error"><p class="error" id="f-url-error">Do not put a token in the address.</p>'), { status: 422 }));
    const field = w.document.querySelector("input");
    field.value = "https://git.example.org/x";
    for (let i = 0; i < 2; i += 1) {
      await w.submit("form");
      const said = w.document.getElementById("f-url-error");
      assert.equal(said.textContent, "Do not put a token in the address.");
      assert.equal(field.getAttribute("aria-describedby"), "f-url-error");
      assert.equal(w.document.activeElement, field);
      assert.equal(w.document.querySelectorAll("form p").length, 1);
    }
    assert.equal(field.value, "https://git.example.org/x");
  },

  async "a refusal in a dialog is written in the dialog"() {
    const page = (open, said) => shell(`<h1>Version 2</h1><dialog${open}><form data-flow method="post" action="/finish"><textarea name="body"></textarea><p class="said" data-said role="alert">${said}</p><button>Send</button></form></dialog>`);
    const w = browse("/plans/x/versions/2", page(" open", ""), () =>
      answer(page(" open", "Write what to change. Nothing was sent."), { status: 422 }));
    await w.submit("form");
    assert.equal(w.document.querySelector("[data-said]").textContent, "Write what to change. Nothing was sent.");
    assert.equal(w.document.activeElement, w.document.querySelector("[data-said]"));
    assert.deepEqual(w.steps, []);
  },

  async "a lost form says its own sentence, a refusal in JSON its message"() {
    const page = shell('<h1>Review</h1><form data-flow data-failed="The comment was not saved. Try again." method="post" action="/c"><textarea name="body"></textarea><button>Comment</button></form>');
    let w = browse("/x", page, () => null);
    await w.submit("form");
    assert.equal(w.document.querySelector("[data-said]").textContent, "The comment was not saved. Try again.");
    w = browse("/x", page, () => answer('{"ok": false, "message": "This is not here."}', { status: 404, headers: { "content-type": "application/json" } }));
    await w.submit("form");
    assert.equal(w.document.querySelector("[data-said]").textContent, "This is not here.");
  },

  async "a button without a field is answered under the title"() {
    const w = browse("/x", shell('<h1>Plan</h1><form data-flow method="post" action="/c"><input type="hidden" name="a" value="1"><button>Check</button></form>'), () => null);
    await w.submit("form");
    const said = w.document.getElementById("message");
    assert.equal(said.textContent, "The server did not answer. Try again.");
    assert.equal(said.className, "message message-error");
    assert.equal(said.getAttribute("role"), "alert");
    // The size of ui.icon: a drawing without one fills the page.
    assert.equal(said.querySelector("svg").getAttribute("width"), "20");
    assert.equal(w.document.querySelectorAll("main h1")[0].at() + 1, said.at());
  },

  async "a person who is signed out is sent to sign in, and nowhere else"() {
    const page = shell('<h1>Plan</h1><form data-flow method="post" action="/c"><button>Check</button></form>');
    let w = browse("/plans/x?tab=files", page, () => answer("{}", { status: 401, headers: { "content-type": "application/json" } }));
    await w.submit("form");
    assert.deepEqual(w.went, ["/login?next=%2Fplans%2Fx%3Ftab%3Dfiles"]);
    w = browse("/plans/x", page, () => answer("", { headers: { "x-flow-location": "https://elsewhere.example/" } }));
    await w.submit("form");
    assert.deepEqual(w.went, []);
    assert.equal(w.asked.length, 1);
  },

  async "a refresh that a form overtook is dropped"() {
    let let_go;
    const page = (text) => shell(`<h1>Plan</h1><div id="live-main" data-live>${text}</div><form data-flow method="post" action="/c"><button>Check</button></form>`);
    let gets = 0;
    const w = browse("/x", page("one"), (to, options) => {
      if (options.method === "POST") return answer("", { headers: { "x-flow-location": "/x?m=check-built" } });
      gets += 1;
      return gets === 1 ? new Promise((done) => { let_go = () => done(answer(page("old"))); }) : answer(page("new"));
    });
    const slow = w.Flow.refresh();
    await w.submit("form");
    assert.equal(w.document.getElementById("live-main").textContent, "new");
    let_go();
    await slow;
    assert.equal(w.document.getElementById("live-main").textContent, "new");
  },

  async "only forms that ask for it are taken"() {
    const w = browse("/x", shell('<form method="post" action="/theme"><button>Dark</button></form>'), () => answer(""));
    const event = await w.submit("form");
    assert.equal(event.defaultPrevented, undefined);
    assert.equal(w.asked.length, 0);
  },
};

(async () => {
  for (const [name, run] of Object.entries(cases)) {
    try {
      await run();
    } catch (error) {
      error.message = `${name}: ${error.message}`;
      throw error;
    }
  }
  console.log("ok");
})().catch((error) => { console.error(error); process.exit(1); });
