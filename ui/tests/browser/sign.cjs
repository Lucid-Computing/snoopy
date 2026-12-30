/* Browser check for the Sign screen: Set up signing, submit or not, sign, remove, forget. The key
   is made in the browser and never leaves it. Needs the fixture server:
     PYTHONPATH=ui uv run --project ui python ui/tests/browser/sign_server.py
   Then: PLAYWRIGHT_MODULE=/path/to/node_modules/playwright node ui/tests/browser/sign.cjs
   The key file's own flows are covered under Node by ui/tests/test_browser_signing.py. */
const {launch} = require('./launch.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const base = 'http://127.0.0.1:8104';
const dir = process.env.SIGN_TEST_DIR || '/tmp/aiab-sign-browser-test';

(async () => {
  const browser = await launch();
  try {
    const context = await browser.newContext({acceptDownloads: true});
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(base + '/login');
    await page.locator('#username').fill('signer');
    await page.locator('#password').fill('browser-test-password');
    await page.getByRole('button', {name: 'Log in', exact: true}).click();
    await page.goto(base + '/a/bio/sign');
    const box = page.locator('.browser-key[data-party="lab"]');
    const line = box.locator('.browser-line');
    const note = box.locator('.browser-key-note');
    const dialog = page.locator('#confirm[open]');
    const setUp = box.getByRole('button', {name: 'Set up signing', exact: true});

    // A browser with no key: it says what to do on the seat's line, and offers no Sign.
    await box.getByText('Set up signing first').waitFor();
    assert(await box.locator('.browser-sign').isHidden());
    assert.match(await line.getAttribute('class'), /seat-line--yours/);
    const digest = await box.getAttribute('data-digest');
    assert.match(digest, /^sha256:[0-9a-f]{64}$/);

    // Two different passwords: the message names it, the field is marked and has the cursor,
    // and nothing on the page moves for it.
    await box.locator('#make-password-lab').fill('backup-pw');
    await box.locator('#make-again-lab').fill('another');
    const height = () => page.locator('#sign-lab').evaluate(el => el.offsetHeight);
    const before = await height();
    await setUp.click();
    await note.getByText('The two passwords differ.').waitFor();
    assert.equal(await box.locator('#make-again-lab').getAttribute('aria-invalid'), 'true');
    assert(await box.locator('#make-again-lab').evaluate(el => document.activeElement === el));
    assert.equal(await height(), before);

    // Set up: the key file downloads; the box trusts another root, so one question asks to
    // replace it. Declined, the key stays here and there is still no Sign.
    await box.locator('#make-again-lab').fill('backup-pw');
    const [download] = await Promise.all([page.waitForEvent('download'), setUp.click()]);
    const keyFile = JSON.parse(fs.readFileSync(await download.path(), 'utf8'));
    assert.match(keyFile.public_key, /^[A-Za-z0-9+/]{43}=$/);
    await dialog.waitFor();
    assert.match(await dialog.innerText(), /Replace the lab's root key\?/);
    await dialog.getByRole('button', {name: 'Cancel', exact: true}).click();
    await box.getByText('Waiting for the box to trust your key.').waitFor();
    assert(await box.locator('.browser-sign').isHidden());
    assert.match(await line.getAttribute('class'), /seat-line--blank/);
    await box.getByRole('button', {name: 'Submit my key', exact: true}).waitFor();

    // The box trusts the root (the fixture's trust file stands in for a release): Sign stands on
    // the line, and the dialog shows the act and the whole digest.
    const trustPath = path.join(dir, 'trust.json');
    const trust = JSON.parse(fs.readFileSync(trustPath, 'utf8'));
    trust.lab_key = keyFile.public_key;
    fs.writeFileSync(trustPath, JSON.stringify(trust, null, 2) + '\n');
    await page.reload();
    await box.getByText('Ready to sign.').waitFor();
    assert.match(await line.getAttribute('class'), /seat-line--yours/);
    await box.getByRole('button', {name: 'Sign as the lab', exact: true}).click();
    await dialog.waitFor();
    const question = await dialog.innerText();
    assert.match(question, /Sign as the lab\?/);
    assert.match(question, new RegExp('digest ' + digest));
    assert.deepEqual(question.match(/\b[0-9a-f]{8}\b/g), digest.slice(7).match(/.{8}/g));
    await dialog.getByRole('button', {name: 'Sign this version', exact: true}).click();
    await page.getByText('lab signature verified and stored').waitFor();
    const stored = fs.readFileSync(path.join(dir, 'agreements/bio/signatures/lab.sig'), 'utf8').trim();
    assert.match(stored, /^[A-Za-z0-9+/]{86}==$/);
    await page.locator('#sign-lab .seat-line.is-new').getByText('Signed', {exact: true}).waitFor();

    // Remove it, then forget the key: both name the act on the button.
    await page.getByRole('button', {name: 'Remove my signature', exact: true}).click();
    await dialog.getByRole('button', {name: 'Remove my signature', exact: true}).click();
    await box.getByText('Ready to sign.').waitFor();
    assert(!fs.existsSync(path.join(dir, 'agreements/bio/signatures/lab.sig')));
    await box.getByRole('button', {name: 'Forget this key', exact: true}).click();
    await dialog.getByRole('button', {name: 'Forget this key', exact: true}).click();
    await box.getByText('Set up signing first').waitFor();
    assert.deepEqual(errors, []);
    console.log('browser signing: ok', {publicKey: keyFile.public_key, digest});
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exit(1); });
