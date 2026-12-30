// The range of lines a comment is on, as assets/product/pages/version.js decides it:
//   node line_ranges.cjs <path to version.js>
// Prints "ok". test_product_line_ranges.py runs it.
const assert = require('node:assert/strict');
const path = require('node:path');

require(path.resolve(process.argv[2]));
const {rangeOf, spoken} = globalThis.VersionParts;

// Down or up, by dragging or with Shift: the first line is the smaller one, and they are
// compared as numbers, not as text.
assert.deepEqual(rangeOf('9', '15'), {first: '9', line: '15'});
assert.deepEqual(rangeOf('15', '9'), {first: '9', line: '15'});
// One line has no first line: the form sends an empty field, as it always did.
assert.deepEqual(rangeOf('9', '9'), {first: '', line: '9'});
assert.equal(spoken(rangeOf('9', '15')), 'lines 9 to 15');
assert.equal(spoken(rangeOf(9, 9)), 'line 9');

console.log('ok');
