// The decisions of assets/product/pages/run.js, without a browser, then the script on a
// small page made of plain objects:
//   node run.cjs <path to run.js>
// Prints "ok". test_product_screens_f4.py runs it.
const assert = require('node:assert/strict');
const path = require('node:path');

const file = path.resolve(process.argv[2]);

// ---------------------------------------------------------------- with no document
// The file loads in Node: it exports its decisions and stops before it touches a page.
require(file);
const {startLabel, withPeriod, toOpen} = globalThis.RunParts;
assert.equal(typeof globalThis.document, 'undefined');

// The words of the one action. A real run names its month, a simulated one does not.
assert.equal(startLabel('Start run over ', 'December 2026', 'Start run'), 'Start run over December 2026');
assert.equal(startLabel('Start run over ', undefined, 'Start run'), 'Start run');
assert.equal(startLabel('Start run over ', '', 'Start run'), 'Start run');
assert.equal(startLabel(undefined, 'December 2026', 'Start simulated run'), 'Start simulated run');
assert.equal(startLabel('', 'December 2026', 'Start simulated run'), 'Start simulated run');

// The chosen month goes into the address, and nothing else changes.
const here = 'https://snoopy.example/plans/subscription-use/runs/new';
assert.equal(withPeriod(here, '2026-12'), '/plans/subscription-use/runs/new?period=2026-12');
assert.equal(withPeriod(here + '?period=2026-11', '2026-12'), '/plans/subscription-use/runs/new?period=2026-12');
assert.equal(withPeriod(here + '?period=2026-12', '2026-12'), null);
assert.equal(withPeriod(here + '#help=data', '2026-12'), '/plans/subscription-use/runs/new?period=2026-12#help=data');
// The answer of an earlier action is not said again after a reload.
assert.equal(withPeriod(here + '?m=saved', '2026-11'), '/plans/subscription-use/runs/new?period=2026-11');
// Only a month, as the server writes it: nothing a stranger typed reaches the address.
assert.equal(withPeriod(here, '2026-12&m=x'), null);
assert.equal(withPeriod(here, '../x'), null);
assert.equal(withPeriod(here, ''), null);
assert.equal(withPeriod(here, undefined), null);
assert.equal(withPeriod('not an address', '2026-12'), null);

// For paper: only the folds that are closed are opened, so only those are closed again.
const a = {open: false}, b = {open: true}, c = {open: false};
assert.deepEqual(toOpen([a, b, c]), [a, c]);
assert.deepEqual(toOpen([]), []);

// ---------------------------------------------------------------- on a page
// A page made of plain objects: enough for the listeners to run as they do in a browser.
function element(attributes = {}) {
  const held = {...attributes};
  return {
    dataset: {}, hidden: false, id: '', textContent: '', open: false, children: {},
    setAttribute(name, value) { held[name] = String(value); },
    removeAttribute(name) { delete held[name]; },
    getAttribute(name) { return name in held ? held[name] : null; },
    hasAttribute(name) { return name in held; },
    querySelector(selector) { return this.children[selector] || null; },
    matches(selector) { return this.selectors ? this.selectors.includes(selector) : false; },
    closest(selector) { return this.matches(selector) ? this : null; },
  };
}

function page({names, chosen, off = true}) {
  const label = element(); label.textContent = names ? 'Start run' : 'Start simulated run';
  const button = element(); button.children['[data-start-label]'] = label;
  const note = element();
  const form = element(); form.selectors = ['form[data-period]'];
  if (names) form.dataset.names = names;
  form.children['[data-start]'] = button;
  if (off) form.children['[data-start-off]'] = note;
  const radio = (value, month) => {
    const one = element(); one.name = 'period'; one.value = value; one.dataset.month = month; one.form = form;
    return one;
  };
  const december = radio('2026-12', 'December 2026');
  const november = radio('2026-11', 'November 2026');
  const choose = (one) => { form.children['input[name="period"]:checked'] = one; };
  if (chosen) choose(chosen === '2026-12' ? december : november);
  const folds = [element(), Object.assign(element(), {open: true}), element()];
  const listeners = {document: {}, window: {}};
  const replaced = [];
  const settled = [];
  let printed = 0;
  const document = {
    readyState: 'complete',
    addEventListener(kind, run) { listeners.document[kind] = run; },
    querySelectorAll(selector) {
      if (selector === 'form[data-period]') return [form];
      if (selector === '#run-body details') return folds;
      return [];
    },
  };
  const window = {
    document,
    location: {href: 'https://snoopy.example/plans/subscription-use/runs/new'},
    history: {state: {kept: true}, replaceState(state, _title, address) { replaced.push([state, address]); }},
    addEventListener(kind, run) { listeners.window[kind] = run; },
    print() { printed += 1; },
    Flow: {settle() { settled.push(true); }},
  };
  return {window, document, form, button, label, note, december, november, choose, folds, listeners, replaced, settled, printed: () => printed};
}

function load(made) {
  const source = require('node:fs').readFileSync(file, 'utf8');
  const run = new Function('window', 'document', 'location', 'history', source);
  run(made.window, made.document, made.window.location, made.window.history);
  return made;
}

// No month chosen: the button says it is off and why; a reader's click still reaches the form.
let made = load(page({names: undefined}));
assert.equal(made.button.getAttribute('aria-disabled'), 'true');
assert.equal(made.button.getAttribute('aria-describedby'), 'run-start-off');
assert.equal(made.note.id, 'run-start-off');
assert.equal(made.note.hidden, false);
assert.equal(made.label.textContent, 'Start simulated run');
assert.equal(made.button.hasAttribute('disabled'), false);

// Choosing a month turns the button on, hides the reason, and writes the address once.
made.choose(made.december);
made.listeners.document.change({target: made.december});
assert.equal(made.button.hasAttribute('aria-disabled'), false);
assert.equal(made.button.hasAttribute('aria-describedby'), false);
assert.equal(made.note.hidden, true);
assert.equal(made.label.textContent, 'Start simulated run');
assert.deepEqual(made.replaced, [[{kept: true}, '/plans/subscription-use/runs/new?period=2026-12']]);
assert.equal(made.settled.length, 1);

// A change of another field of another form does nothing.
const stray = element(); stray.name = 'source'; stray.form = made.form;
made.listeners.document.change({target: stray});
assert.equal(made.replaced.length, 1);

// A real run: the button names the month, and the next one when the reader changes it.
made = load(page({names: 'Start run over ', chosen: '2026-12', off: false}));
assert.equal(made.label.textContent, 'Start run over December 2026');
assert.equal(made.label.dataset.given, 'Start run');
made.choose(made.november);
made.listeners.document.change({target: made.november});
assert.equal(made.label.textContent, 'Start run over November 2026');
assert.equal(made.replaced[0][1], '/plans/subscription-use/runs/new?period=2026-11');

// After flow.js replaced the page, the form is settled again.
made = load(page({names: 'Start run over '}));
made.choose(made.december);
made.listeners.document['product:updated']();
assert.equal(made.label.textContent, 'Start run over December 2026');
assert.equal(made.button.hasAttribute('aria-disabled'), false);

// Without Flow the address is still written: the other scripts are optional.
made = page({names: undefined});
delete made.window.Flow;
load(made);
made.choose(made.november);
made.listeners.document.change({target: made.november});
assert.equal(made.replaced.length, 1);

// Printing: the button prints; every closed fold opens before and closes after; an open one stays.
made = load(page({names: undefined}));
const printButton = element(); printButton.selectors = ['[data-print]'];
let prevented = 0;
made.listeners.document.click({target: printButton, preventDefault() { prevented += 1; }});
assert.equal(made.printed(), 1);
assert.equal(prevented, 1);
made.listeners.document.click({target: element(), preventDefault() { prevented += 1; }});
assert.equal(made.printed(), 1);
made.listeners.window.beforeprint();
assert.deepEqual(made.folds.map((fold) => fold.open), [true, true, true]);
made.listeners.window.afterprint();
assert.deepEqual(made.folds.map((fold) => fold.open), [false, true, false]);
made.listeners.window.afterprint();
assert.deepEqual(made.folds.map((fold) => fold.open), [false, true, false]);

console.log('ok');
