// The decisions of assets/product/ui.js, without a browser:
//   node ui.cjs <path to ui.js>
// Prints "ok". test_product_kit.py runs it.
const assert = require('node:assert/strict');
const path = require('node:path');

require(path.resolve(process.argv[2]));
const {
  THEMES, themeOf, schemeOf, wanted, pageKey, without, panelOpen, panelShut, PANEL_SHUT, dialogs,
  copied,
} = globalThis.UiParts;

const here = 'https://snoopy.example/plans/subscription-use/versions/2?tab=code';

// ---------------------------------------------------------------- with no document
// The file loads in Node: it exports its decisions and stops before it touches a page.
assert.equal(typeof globalThis.document, 'undefined');
assert.equal(typeof globalThis.Panel, 'undefined');

// ---------------------------------------------------------------- the theme
assert.deepEqual(THEMES, ['dark', 'light', 'system']);
assert.equal(themeOf('light'), 'light');
assert.equal(themeOf('system'), 'system');
assert.equal(themeOf('sepia'), null);
assert.equal(themeOf(undefined), null);
assert.equal(schemeOf('dark'), 'dark');
assert.equal(schemeOf('light'), 'light');
assert.equal(schemeOf('system'), 'light dark');
assert.equal(schemeOf('anything'), 'dark');

// ---------------------------------------------------------------- what an address asks
assert.deepEqual(wanted('?tab=code&step=s3', here), {
  kind: 'step', key: 's3',
  from: '/plans/subscription-use/versions/2?tab=code&step=s3',
  address: '/plans/subscription-use/versions/2?tab=code&step=s3',
});
assert.deepEqual(wanted('#help=seal', here), {
  kind: 'help', key: 'seal', from: '/help/seal',
  address: '/plans/subscription-use/versions/2?tab=code#help=seal',
});
assert.equal(wanted('/plans', here), null);
assert.equal(wanted('#file-steps-summary-py-L3', here), null);
// A help key is a short name: nothing that could reach another address.
assert.equal(wanted('#help=../settings', here), null);
assert.equal(wanted('#help=Seal', here), null);
assert.equal(wanted('#help=' + 'a'.repeat(65), here), null);
// Another site is never fetched into the panel.
assert.equal(wanted('https://elsewhere.example/x?step=s1', here), null);
assert.equal(wanted('//elsewhere.example/x#help=seal', here), null);
assert.equal(wanted('http://[', here), null);

assert.equal(pageKey('?tab=code&step=s3', here), '/plans/subscription-use/versions/2?tab=code');
assert.equal(pageKey(here + '#help=seal', here), '/plans/subscription-use/versions/2?tab=code');
assert.equal(pageKey('/runs/4', here), '/runs/4');
// The answer of the last act does not make another page: a step still opens in the panel.
assert.equal(pageKey('/plans/x?m=source-saved&step=logs', here), pageKey('/plans/x', here));
assert.equal(without('?tab=code&step=s3', here), '/plans/subscription-use/versions/2?tab=code');
assert.equal(without(here + '#help=seal', here), '/plans/subscription-use/versions/2?tab=code');
// A place on the page is kept: only the panel leaves the address.
assert.equal(without('?step=s3#claims', here), '/plans/subscription-use/versions/2#claims');

// ---------------------------------------------------------------- one panel, and its history
const s3 = wanted('?step=s3', here);
const s4 = wanted('?step=s4', here);
const help = wanted('#help=seal', here);

// A click opens it and adds one step of history. Closing goes back over that step.
let now = panelOpen(PANEL_SHUT, s3, 'click');
assert.equal(now.history, 'push');
assert.deepEqual(now.state, {ask: s3, pushed: true});
// A second one replaces the first: still one step, so one Back still closes the panel.
now = panelOpen(now.state, s4, 'click');
assert.equal(now.history, 'replace');
assert.deepEqual(now.state, {ask: s4, pushed: true});
now = panelOpen(now.state, help, 'click');
assert.equal(now.history, 'replace');
assert.equal(now.state.ask, help);
now = panelShut(now.state, 'click');
assert.equal(now.history, 'back');
assert.deepEqual(now.state, PANEL_SHUT);

// A page that arrives with the panel in its address: nothing was pushed, so closing rewrites
// the address in place and never leaves the page.
now = panelOpen(PANEL_SHUT, s3, 'address');
assert.equal(now.history, 'none');
assert.deepEqual(now.state, {ask: s3, pushed: false});
now = panelShut(now.state, 'click');
assert.equal(now.history, 'replace');

// Back and Forward move the address themselves: the panel follows and writes nothing.
now = panelOpen(PANEL_SHUT, s3, 'click');
now = panelShut(now.state, 'address');
assert.equal(now.history, 'none');
assert.deepEqual(now.state, PANEL_SHUT);
now = panelOpen(panelOpen(PANEL_SHUT, s3, 'click').state, s4, 'address');
assert.equal(now.history, 'none');
assert.equal(now.state.pushed, true);

// Closing a closed panel does nothing.
now = panelShut(PANEL_SHUT, 'click');
assert.equal(now.history, 'none');
assert.equal(now.state, PANEL_SHUT);

// ---------------------------------------------------------------- one dialog, and the focus
function dialog(name) {
  return {
    name, open: false, log: [],
    showModal() { this.open = true; this.log.push('modal'); },
    close() { this.open = false; this.log.push('close'); },
  };
}
function opener() {
  return {focused: 0, isConnected: true, focus() { this.focused += 1; }};
}

let all = dialogs();
const sign = dialog('sign');
const signButton = opener();
all.open(sign, signButton);
assert.deepEqual(sign.log, ['modal']);
assert.equal(all.current(), sign);
sign.close();
assert.equal(all.closed(sign), signButton);
assert.equal(signButton.focused, 1);
assert.equal(all.current(), null);

// A second dialog closes the first: never one over another. The first one's close event is
// not taken for the second's, and the focus returns to what opened the second.
all = dialogs();
const first = dialog('first');
const second = dialog('second');
const one = opener();
const two = opener();
all.open(first, one);
all.open(second, two);
assert.deepEqual(first.log, ['modal', 'close']);
assert.equal(all.closed(first), null);
assert.equal(one.focused, 0);
assert.equal(all.current(), second);
second.close();
assert.equal(all.closed(second), two);
assert.equal(two.focused, 1);

// A dialog the server drew open is closed, then shown as modal.
all = dialogs();
const drawn = dialog('drawn');
drawn.open = true;
all.open(drawn, null);
assert.deepEqual(drawn.log, ['close', 'modal']);
assert.equal(all.closed(drawn), null);

// An opener that left the page (its part was replaced) is not focused.
all = dialogs();
const gone = opener();
gone.isConnected = false;
const again = dialog('again');
all.open(again, gone);
again.close();
all.closed(again);
assert.equal(gone.focused, 0);

// ---------------------------------------------------------------- copy
const parts = {digest: {textContent: 'f795ebca'}, field: {value: 'typed', textContent: ''}};
const find = (id) => parts[id] || null;
assert.equal(copied({dataset: {copyText: 'abc'}}, find, here), 'abc');
assert.equal(copied({dataset: {copyText: ''}}, find, here), '');
assert.equal(copied({dataset: {copy: 'digest'}}, find, here), 'f795ebca');
assert.equal(copied({dataset: {copy: 'field'}}, find, here), 'typed');
assert.equal(copied({dataset: {copy: 'missing'}}, find, here), null);
assert.equal(copied({dataset: {}}, find, here), null);
// A path is written out as the full address, so it can be pasted to the other party.
assert.equal(copied({dataset: {copyLink: '/runs/4'}}, find, here), 'https://snoopy.example/runs/4');

console.log('ok');
