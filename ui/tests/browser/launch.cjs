// The browser the scripts in this folder drive: Chrome at CHROME_PATH, or the headless shell
// Playwright has cached (its build need not be the one the installed module asks for), or
// whatever Playwright finds. PLAYWRIGHT_MODULE names the module when it is not installed here.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

function cachedShell() {
  const cache = process.env.PLAYWRIGHT_BROWSERS_PATH || path.join(os.homedir(),
    process.platform === 'darwin' ? 'Library/Caches/ms-playwright' : '.cache/ms-playwright');
  if (!fs.existsSync(cache)) return undefined;
  const builds = fs.readdirSync(cache).filter(d => d.startsWith('chromium_headless_shell-')).sort().reverse();
  for (const build of builds) {
    const folder = fs.readdirSync(path.join(cache, build)).find(n => n.startsWith('chrome-'));
    const file = folder && ['chrome-headless-shell', 'headless_shell']
      .map(n => path.join(cache, build, folder, n)).find(f => fs.existsSync(f));
    if (file) return file;
  }
  return undefined;
}

exports.launch = () => chromium.launch({executablePath: process.env.CHROME_PATH || cachedShell()});
