// The stills of the sign-in piece: writes assets/product/img/veil-{dark,light}.webp. From ui/:
//
//   node tools/product/signin.cjs <address of a running server, for example http://127.0.0.1:8093>
//
// It opens the sign-in page in a browser with Playwright (as tests/browser/ does) and never sends
// the form. The still is the frame that assets/product/pages/signin.js composes under
// prefers-reduced-motion, 720 by 900 CSS pixels at one and a half times density. It is the first
// paint of the page, and all there is without scripts or with reduced motion.
const fs = require("node:fs");
const path = require("node:path");
const { launch } = require("../../tests/browser/launch.cjs");

const [base] = process.argv.slice(2);
if (!base) {
  console.error("usage: node tools/product/signin.cjs <address of a running server>");
  process.exit(2);
}
const OUT = path.join(__dirname, "../../assets/product/img");
const errors = [];

async function still(browser, theme) {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 }, colorScheme: theme, deviceScaleFactor: 1.5, reducedMotion: "reduce",
  });
  await context.addCookies([{ name: "snoopy_theme", value: "system", url: base }]);
  const page = await context.newPage();
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.goto(`${base}/login`);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(1300);
  const png = await page.locator(".veil").screenshot();
  // the browser writes the WebP itself: no other tool is needed
  const blank = await context.newPage();
  const webp = await blank.evaluate(async (data) => {
    const image = await createImageBitmap(await (await fetch("data:image/png;base64," + data)).blob());
    const c = document.createElement("canvas");
    c.width = image.width;
    c.height = image.height;
    c.getContext("2d").drawImage(image, 0, 0);
    return c.toDataURL("image/webp", 0.6).split(",")[1];
  }, png.toString("base64"));
  const out = path.join(OUT, `veil-${theme}.webp`);
  fs.writeFileSync(out, Buffer.from(webp, "base64"));
  console.log(path.basename(out), fs.statSync(out).size, "bytes");
  await context.close();
}

(async () => {
  const browser = await launch();
  for (const theme of ["dark", "light"]) await still(browser, theme);
  if (errors.length) console.log("errors", [...new Set(errors)]);
  await browser.close();
})();
