// Node check of the decisions in assets/product/juice.js (run by test_product_juice.py):
//   node juice.cjs <path to juice.js>
const assert = require('node:assert/strict');
const path = require('node:path');
require(path.resolve(process.argv[2]));
const { hash, front, reaches, way, CIPHER } = globalThis.JuiceParts;

// what stands in for a value can never be read as one
assert.doesNotMatch(CIPHER, /[\p{L}\p{N}.,+%-]/u);
assert.equal(new Set(CIPHER).size, CIPHER.length);

// the same cell always has the same number, from 0 to 1
for (let i = 0; i < 400; i += 1) assert.ok(hash(i, i * 7, 3) >= 0 && hash(i, i * 7, 3) < 1);
assert.equal(hash(3, 4, 5), hash(3, 4, 5));
assert.notEqual(hash(3, 4), hash(4, 3));

// a thing wakes at the moment the front of the light is on it, not before
assert.equal(front(0), 0);
assert.equal(front(1), 1);
for (const at of [0, 0.1, 0.35, 0.8, 1]) assert.ok(Math.abs(front(reaches(at)) - at) < 1e-9);
assert.equal(reaches(-2), 0);
assert.equal(reaches(3), 1);

// how one page follows another
const at = (to) => `https://snoopy.example${to}`;
const plan = '/plans/a';
const tabs = [`${plan}/versions/2`, `${plan}/versions/2/discussion`];
const ways = [
  ['', '/', 'new'],
  ['/plans', plan, 'in'],
  [plan, '/plans', 'out'],
  ['/', '/plans', 'new'],
  ['/plans', '/data', 'new'],
  ['/plans', '/plans-old', 'new'],
  [tabs[0], tabs[1], 'next'],
  [tabs[1], tabs[0], 'prev'],
  [plan, plan, 'same'],
  [`${plan}?files=all`, plan, 'same'],
  [`${tabs[0]}?compare=1`, tabs[1], 'next'],
];
for (const [from, to, how] of ways) assert.equal(way(from && at(from), at(to), tabs), how, `${from} to ${to}`);
assert.equal(way(at(plan), at('/data'), [], true), 'out');
assert.equal(way('https://elsewhere.example/x', at('/')), 'new');

// without a page there is no Juice, and nothing breaks
assert.equal(globalThis.Juice, undefined);
console.log('ok');
