// The decisions of assets/product/pages/version.js, without a browser:
//   node version.cjs <path to version.js>
// Prints "ok". test_product_screens_f3.py runs it.
const assert = require('node:assert/strict');
const path = require('node:path');

require(path.resolve(process.argv[2]));
const {typed, mayOpen, outcome, lastUnder} = globalThis.VersionParts;

// ---------------------------------------------------------------- with no document
// The file loads in Node: it exports its decisions and stops before it touches a page.
assert.equal(typeof globalThis.document, 'undefined');

// ---------------------------------------------------------------- text a person would lose
assert.equal(typed(''), false);
assert.equal(typed('  \n\t '), false);
assert.equal(typed(undefined), false);
assert.equal(typed(null), false);
assert.equal(typed(' a '), true);
assert.equal(typed('0'), true);

// One comment form at a time, and nothing typed is thrown away: a form with text stays, and
// the click on another line number goes back to it.
assert.equal(mayOpen(''), true);
assert.equal(mayOpen('   '), true);
assert.equal(mayOpen('Why 0.8?'), false);

// ---------------------------------------------------------------- the finish dialog
const comment = {key: 'comment', button: 'Send comments', label: 'Overall comment', needsText: false};
const lonely = {...comment, needsText: true};   // no pending comment: a text is needed
const changes = {key: 'changes', button: 'Request changes',
  label: 'What must change before you can sign?', needsText: true};
const approve = {key: 'approve', button: 'Continue to sign', label: 'Overall comment', needsText: false};

// With pending comments, "Comment" needs no text and sends the form.
assert.deepEqual(outcome(comment, '', true),
  {button: 'Send comments', label: 'Overall comment', held: false, signs: false});
// Without any, it is held until something is typed. Spaces are not something.
assert.equal(outcome(lonely, '', true).held, true);
assert.equal(outcome(lonely, '   ', true).held, true);
assert.equal(outcome(lonely, 'One remark.', true).held, false);
// "Request changes" names the field with its question and always needs the answer.
assert.deepEqual(outcome(changes, '', true),
  {button: 'Request changes', label: 'What must change before you can sign?', held: true, signs: false});
assert.equal(outcome(changes, 'Count over labelled sessions.', true).held, false);
assert.equal(outcome(changes, 'Count over labelled sessions.', true).signs, false);
// "Approve and sign" does not send the form: it leads to the signing step, with or
// without an overall comment.
assert.deepEqual(outcome(approve, '', true),
  {button: 'Continue to sign', label: 'Overall comment', held: false, signs: true});
assert.equal(outcome(approve, 'Good.', {}).signs, true);
// A page without the signing step (a script that failed to find it): the form posts and the
// server answers that signing needs a script. Nothing is signed by accident.
assert.equal(outcome(approve, '', false).signs, false);
assert.equal(outcome(approve, '', null).signs, false);
// No outcome can be chosen: the button is held and keeps its words.
assert.deepEqual(outcome(null, 'text', true), {button: null, label: null, held: true, signs: false});

// ---------------------------------------------------------------- where a line's form goes
// After the line and after what already stands under it (threads, pending comments), never
// between a line and its threads, and never past the next line.
const row = (cls, next) => ({classList: {contains: (name) => name === cls}, nextElementSibling: next || null});
const nextLine = row('ln');
const second = row('under', nextLine);
const first = row('under', second);
assert.equal(lastUnder(row('ln', first)), second);
const bare = row('ln', nextLine);
assert.equal(lastUnder(bare), bare);
const last = row('ln');
assert.equal(lastUnder(last), last);

console.log('ok');
