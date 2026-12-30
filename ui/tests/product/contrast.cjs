// The contrast of every word on the gallery's sample pages (gallery.py), measured in the browser
// on the drawn page. It needs Playwright, as ../browser/ does:
//   node contrast.cjs http://127.0.0.1:8099 [sample ...]
// Both themes. Every text node is compared with the grounds under it, laid one on the other. It
// prints the lowest ratio of each theme and every text under 4.5:1. Not measured: words in a drawing
// (SVG), controls that are switched off, and grounds that are pictures.
const {launch} = require('../browser/launch.cjs');

const [base, ...asked] = process.argv.slice(2);

function measure() {
  const parse = (text) => {
    const c = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
    c.clearRect(0, 0, 1, 1); c.fillStyle = text; c.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = c.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const known = new Map();
  const colour = (text) => { if (!known.has(text)) known.set(text, parse(text)); return known.get(text); };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const light = (c) => {
    const [r, g, b] = c.map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const found = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const node = walk.currentNode, el = node.parentElement;
    if (!node.textContent.trim() || !el || el.closest('svg, script, style, noscript, .sr-only, .skip, [disabled], [aria-disabled=true], [aria-busy=true]')) continue;
    if (!el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}) || !el.getClientRects().length) continue;
    const chain = [];
    for (let at = el; at; at = at.parentElement) chain.unshift(at);
    let ground = [255, 255, 255, 1];
    for (const at of chain) ground = over(colour(getComputedStyle(at).backgroundColor), ground);
    const ink = over(colour(getComputedStyle(el).color), ground);
    const [a, b] = [light(ink), light(ground)].sort((x, y) => y - x);
    found.push([Math.round(100 * (a + 0.05) / (b + 0.05)) / 100, node.textContent.trim().slice(0, 40), el.className || el.tagName]);
  }
  return found;
}

(async () => {
  const names = asked.length ? asked : [...new Set((await (await fetch(base)).text()).match(/\/s\/[a-z0-9-]+/g))].map((n) => n.slice(3));
  const browser = await launch();
  for (const theme of ['dark', 'light']) {
    const page = await (await browser.newContext({viewport: {width: 1440, height: 900}, reducedMotion: 'reduce'})).newPage();
    let [lowest, words] = [99, 0];
    const low = new Set();
    for (const name of names) {
      await page.goto(`${base}/s/${name}?theme=${theme}`, {waitUntil: 'load'});
      for (const [ratio, text, where] of await page.evaluate(measure)) {
        words += 1;
        if (ratio < lowest) lowest = ratio;
        if (ratio < 4.5) low.add(`  ${ratio} "${text}" ${where} (${name})`);
      }
    }
    console.log(`${theme}: ${names.length} pages, ${words} texts, lowest ${lowest}:1, under 4.5:1: ${low.size}`);
    for (const line of [...low].slice(0, 40)) console.log(line);
  }
  await browser.close();
})();
