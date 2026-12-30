// Pictures of the gallery's samples, for gallery.py --shoot:
//   node shoot.cjs http://127.0.0.1:8099 <folder> <sample> [<sample> ...]
// <folder>/<sample>-<dark|light>-<1440|390>.png, whole pages. A sample that is not drawn, or
// whose page writes an error to the console, is named at the end and makes the exit code 1.
const path = require('node:path');

let launch;
try {
  ({launch} = require('../browser/launch.cjs'));
} catch (error) {
  console.error('no picture was taken: Playwright is not here. Name it with PLAYWRIGHT_MODULE'
    + '=/path/to/node_modules/playwright');
  process.exit(1);
}

(async () => {
  const [base, folder, ...names] = process.argv.slice(2);
  const browser = await launch();
  const wrong = [];
  for (const width of [1440, 390]) {
    const context = await browser.newContext({
      viewport: {width, height: width === 390 ? 844 : 900}, reducedMotion: 'reduce'});
    const page = await context.newPage();
    let said = [];
    page.on('console', m => { if (m.type() === 'error') said.push(m.text()); });
    page.on('pageerror', e => said.push(String(e)));
    for (const name of names) {
      for (const theme of ['dark', 'light']) {
        said = [];
        const answer = await page.goto(`${base}/s/${name}?theme=${theme}`, {waitUntil: 'load'});
        await page.evaluate(() => document.fonts.ready);
        const file = `${name}-${theme}-${width}.png`;
        await page.screenshot({path: path.join(folder, file), fullPage: true});
        if (!answer.ok()) said.unshift(`answered ${answer.status()}`);
        if (said.length) wrong.push(`${file}: ${said.join('; ')}`);
      }
    }
    await context.close();
  }
  await browser.close();
  console.log(`${names.length * 4} pictures in ${folder}`);
  if (wrong.length) {
    console.error(wrong.join('\n'));
    process.exit(1);
  }
})();
