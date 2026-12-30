// Signing a version in the browser: the signing step of a version's page (the lab's dialog,
// and step 2 of the auditor's finish dialog), and the section "Signing key" in Settings.
// The keys, the bytes and the certificates are assets/sign.js's (AiabSigning), and so is the
// store: the first application's pages and these share one key a party.
//
// Loaded after assets/sign.js, with defer. What it needs in the page:
//
//   <div data-sign-box data-party data-member data-digest data-trusted data-upload data-org
//        [data-review="1"]>            the signing step (_sign.html); with data-review the
//                                      text of the finish dialog is sent with the signature
//     [data-key-line]                  the line about the key
//     [data-sign]                      the button that signs
//     [data-said]                      where a refusal is written; it takes the focus
//     [data-sign-back]                 the way back to step 1: off while a signature is on its way
//
//   <section id="signing-key" data-party data-member data-trusted data-org data-test-keys>
//     <div data-key-text>              its sentences. data-test-keys="1" with test keys
//     [data-forget] hidden             shown while this browser holds this person's key
//   <dialog id="forget">               [data-key-name] (the name goes there); its red button
//                                      ([data-forget-confirm], or the dialog's own .btn-danger)
//
// The key never leaves the browser. A lost answer never says "nothing was signed". While a
// signature is on its way the dialog is busy (aria-busy), so Escape does not close it.
//
// Scripts talk through Sign = {open}: Sign.open(box) fills the line about the key. Once the server
// has the signature, ReviewJuice.carry (pages/juice-review.js) shows it going to the header.
// The decisions are plain functions in globalThis.SignFlow, so that Node can run them
// (tests/product/test_product_sign_flow.py). The wiring runs only when a document exists.
(function (root) {
  "use strict";

  const S = root.AiabSigning;
  const NOTHING = "Nothing was signed.";
  const REVIEW = "Your review is still in progress.";
  const CANNOT = "This browser cannot make signing keys. Use a current Safari, Firefox or Chrome.";
  const NO_STORE = "This browser does not let this page keep a key. Leave private browsing, or allow this site to store data.";
  const BASE32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");

  // A refusal with the sentence a person reads. `link` is {text, href} or null.
  class Refusal extends Error {
    constructor(message, link) {
      super(message);
      this.link = link || null;
    }
  }

  // What was not done, for the one who signs: an auditor signs as the outcome of a review,
  // and a refusal leaves that review in progress.
  const nothing = (who) => (who && who.review ? NOTHING + " " + REVIEW : NOTHING);

  // K7Q2: the first 20 bits of sha256 over the key's 32 bytes, in base32. As key_name in
  // server/product/signing.py: a name for people, never looked up.
  async function keyName(signingKey) {
    const hash = new Uint8Array(await root.crypto.subtle.digest("SHA-256", S.unb64(signingKey)));
    const bits = (hash[0] << 12) | (hash[1] << 4) | (hash[2] >> 4);
    return [15, 10, 5, 0].map((shift) => BASE32[(bits >> shift) & 31]).join("");
  }

  async function able() {
    return Boolean(root.indexedDB) && (await S.supported());
  }

  // What this browser holds for this person: "ready" (it can sign), "none", "other" (a key
  // another account made) or "old" (this person's, no longer certified by the trusted root).
  // A key without a member was made on an old page: nobody can say whose it is.
  async function held(who) {
    const entry = await S.loadKey(who.party);
    if (!entry || !entry.publicKey || !entry.member) return { state: "none", entry: null, name: "" };
    if (entry.member !== who.member) return { state: "other", entry: null, name: "" };
    const ready = (await S.standing(entry, who.party, who.trusted)) === "ready";
    return { state: ready ? "ready" : "old", entry, name: await keyName(entry.publicKey) };
  }

  // The line about the key in the signing step.
  function keyLine(state, name) {
    if (state === "ready") return "Key " + name + ", kept in this browser.";
    if (state === "other") return "The signing key in this browser belongs to another account. It makes yours now.";
    if (state === "old") return "Key " + name + " in this browser is no longer certified. It makes a new one now.";
    return "This browser has no signing key yet. It makes one now.";
  }

  // Make a key, have it certified, keep it. The private half cannot leave the browser.
  async function newKey(who, certify) {
    let entry;
    try {
      entry = await S.enroll(who.party, who.trusted, certify);
    } catch (error) {
      if (error instanceof Refusal) throw error;
      throw new Refusal("This browser has no signing key for " + who.org + ", and this server cannot certify one. " + nothing(who));
    }
    entry.member = who.member;
    entry.key = await keyName(entry.publicKey);
    await S.storeKey(who.party, entry);
    return entry;
  }

  // The whole act: `who` is the signing step's data. `post(url, body)` resolves to
  // {status, body} and rejects when the network fails. Gives the server's answer, or throws
  // a Refusal. With who.review the overall comment of the review goes with the signature:
  // the server stores both or neither.
  async function signVersion(who, post) {
    if (!(await able())) throw new Refusal(CANNOT + " " + nothing(who));
    const now = await held(who);
    const entry = now.state === "ready" ? now.entry : await newKey(who, async (body) => {
      let answer;
      try {
        answer = await post("/sign/certificate", body);
      } catch {
        throw new Refusal("The server did not answer. " + nothing(who) + " Try again.");
      }
      if (answer.status === 401) throw new Refusal("You are signed out. " + nothing(who) + " Sign in and try again.");
      return answer.body;
    });
    const signature = await S.sign(entry.privateKey, who.digest);
    const sent = { digest: who.digest, signature, certificate: S.certificateText(entry.certificate) };
    if (who.review) sent.review = { body: String(who.text || "") };
    let answer;
    try {
      answer = await post(who.upload, sent);
    } catch {
      answer = { status: 0, body: null };
    }
    const said = answer.body || {};
    if (said.ok === true) return said;
    if (answer.status === 401) throw new Refusal("You are signed out. " + nothing(who) + " Sign in and try again.");
    if (said.ok !== false && (answer.status < 400 || answer.status >= 500)) {
      // It may have been stored: do not say that nothing was signed.
      throw new Refusal("The server did not answer. Reload this page to see whether your signature was stored.");
    }
    throw new Refusal(said.message || "The signature was refused. " + nothing(who), said.link);
  }

  function day(moment) {
    const at = new Date(moment || NaN);
    return isNaN(at) ? "" : at.getUTCDate() + " " + MONTHS[at.getUTCMonth()] + " " + at.getUTCFullYear();
  }

  // The sentences of Settings, "Signing key". `now` is what `held` gives.
  function keyText(now, org, testKeys) {
    if (now.state === "none") {
      return ["This browser has no signing key for " + org + ". It makes one the first time you sign."];
    }
    if (now.state === "other") {
      return ["The signing key in this browser belongs to another account. It makes yours the first time you sign."];
    }
    const made = day(now.entry.made);
    const lines = now.state === "ready"
      ? ["Key " + now.name + ", kept in this browser, certified for " + org + (made ? " on " + made : "") + "."]
      : ["Key " + now.name + ", kept in this browser, is no longer certified for " + org + ". The next signature makes a new one."];
    if (testKeys) lines.push("A test key: a real box would refuse its signatures.");
    lines.push("The key cannot leave this browser. In another browser you get another key.");
    return lines;
  }

  // The address of this page as the server draws it with nothing open and nothing said.
  function plainAddress(href) {
    const at = new URL(href);
    for (const name of ["dialog", "m", "seen"]) at.searchParams.delete(name);
    return at.pathname + at.search;
  }

  root.SignFlow = { keyName, held, keyLine, signVersion, keyText, day, nothing, plainAddress, Refusal };

  if (typeof document === "undefined") return;

  // ---- the page ----

  const $ = (selector, within) => (within || document).querySelector(selector);

  function data(box) {
    const d = box.dataset;
    const who = { party: d.party, member: d.member, digest: d.digest, trusted: d.trusted, upload: d.upload, org: d.org };
    if (d.review === "1") {
      const dialog = box.closest("dialog") || document;
      const field = $("form[data-finish] textarea[name=body]", dialog);
      who.review = true;
      who.text = field ? field.value : "";
    }
    return who;
  }

  async function post(url, body) {
    const response = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
    });
    let answer = null;
    try { answer = await response.json(); } catch { /* a page, or nothing: refused below */ }
    return { status: response.status, body: answer };
  }

  function clearError(box) {
    const place = $("[data-said]", box);
    if (place) place.replaceChildren();
  }

  // A refusal is said in the signing step, and the focus goes to it.
  function showError(box, text, link) {
    const place = $("[data-said]", box);
    if (!place) return;
    place.replaceChildren(document.createTextNode(text));
    // Only an address of this server: the answer never sends a reader elsewhere.
    if (link && /^\/(?![/\\])/.test(link.href)) {
      const a = document.createElement("a");
      a.className = "go";
      a.href = link.href;
      a.textContent = link.text;
      place.append(" ", a);
    }
    place.tabIndex = -1;
    place.focus();
  }

  // The line about the key. Called when the signing step comes into view.
  async function open(box) {
    const line = $("[data-key-line]", box);
    const button = $("[data-sign]", box);
    if (!line || !button) return;
    const who = data(box);
    try {
      if (!(await able())) {
        line.textContent = CANNOT;
        button.disabled = true;
        return;
      }
      const now = await held(who);
      line.textContent = keyLine(now.state, now.name);
      if (button.getAttribute("aria-busy") !== "true") button.disabled = false;
    } catch {
      line.textContent = NO_STORE;
      button.disabled = true;
    }
  }

  function openAll() {
    for (const box of document.querySelectorAll("[data-sign-box]")) open(box);
  }

  // The answer's <main> in place of this one: the header, the request, the tabs and the tab
  // all changed. Then Flow brings the live parts outside <main>.
  async function redraw() {
    const address = plainAddress(location.href);
    const response = await fetch(address, { credentials: "same-origin", headers: { Accept: "text/html" } });
    const next = response.ok && $("main", new DOMParser().parseFromString(await response.text(), "text/html"));
    if (!next) { location.assign(address); return false; }
    const old = $("main");
    old.replaceWith(document.adoptNode(next));
    if (address !== location.pathname + location.search) history.replaceState(history.state, "", address + location.hash);
    // As flow.js says it after a form: somebody here acted, and this part was replaced.
    document.dispatchEvent(new CustomEvent("product:updated", { detail: { why: "form", action: "", moved: false, pairs: [[old, next]] } }));
    if (root.Flow && typeof root.Flow.refresh === "function") await root.Flow.refresh();
    return true;
  }

  // The page says it once: in the message under the header, which takes the focus.
  function sayOnce(text) {
    if (!text) return;
    let place = root.Flow && typeof root.Flow.message === "function" ? root.Flow.message("ok", text) : null;
    if (!place) {
      place = $("#message");
      if (!place) return;
      place.className = "message";
      place.setAttribute("role", "status");
      place.textContent = text;
    }
    place.tabIndex = -1;
    place.focus();
  }

  let working = false;

  async function signNow(box, button) {
    if (working) return;
    working = true;
    const dialog = box.closest("dialog");
    const back = $("[data-sign-back]", box);
    const text = [...button.childNodes];
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.replaceChildren("Signing");
    if (back) back.disabled = true;
    if (dialog) dialog.setAttribute("aria-busy", "true");
    clearError(box);
    const idle = () => {
      working = false;
      button.disabled = false;
      button.removeAttribute("aria-busy");
      button.replaceChildren(...text);
      if (back) back.disabled = false;
      if (dialog) dialog.removeAttribute("aria-busy");
    };
    let said;
    try {
      said = await signVersion(data(box), post);
    } catch (error) {
      idle();
      if (error instanceof Refusal) showError(box, error.message, error.link);
      else showError(box, "This browser could not sign. " + nothing(data(box)));
      return;
    }
    // The server holds the signature: what was signed leaves the dialog for the header.
    const land = root.ReviewJuice && root.ReviewJuice.carry(box);
    idle();
    if (dialog && dialog.open) dialog.close();
    try {
      if (await redraw()) {
        sayOnce(said.message);
        if (land) land();
      }
    } catch {
      location.reload();
    }
  }

  // ---- Settings ----

  function keySection() {
    const section = $("#signing-key");
    if (!section) return null;
    const d = section.dataset;
    return { section, who: { party: d.party, member: d.member, trusted: d.trusted, org: d.org }, testKeys: d.testKeys === "1" };
  }

  async function drawKey() {
    const found = keySection();
    if (!found) return;
    const place = $("[data-key-text]", found.section);
    const forget = $("[data-forget]", found.section);
    let lines;
    let now = { state: "none", name: "" };
    try {
      if (await able()) {
        now = await held(found.who);
        lines = keyText(now, found.who.org, found.testKeys);
      } else {
        lines = [CANNOT];
      }
    } catch {
      lines = [NO_STORE];
    }
    if (place) {
      place.replaceChildren(...lines.map((text) => {
        const p = document.createElement("p");
        p.textContent = text;
        return p;
      }));
    }
    if (forget) forget.hidden = !now.entry;
    document.querySelectorAll("[data-key-name]").forEach((element) => { element.textContent = now.name; });
  }

  async function forgetNow() {
    const found = keySection();
    if (!found) return;
    const dialog = $("#forget");
    await S.forgetKey(found.who.party);
    if (dialog && dialog.open) dialog.close();
    await drawKey();
    // The button that opened the dialog is gone: the sentence about the key takes the focus.
    const text = $("[data-key-text]", found.section);
    if (text) {
      text.tabIndex = -1;
      text.focus();
    }
  }

  // Before ui.js: the red button of the dialog "forget" forgets the key, it opens nothing.
  document.addEventListener(
    "click",
    (event) => {
      const target = event.target instanceof Element ? event.target : null;
      if (!target || !keySection()) return;
      const confirm = target.closest("[data-forget-confirm], dialog#forget .btn-danger");
      if (!confirm || confirm.disabled) return;
      event.preventDefault();
      event.stopPropagation();
      forgetNow();
    },
    true,
  );

  document.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target : null;
    if (!target) return;
    const signer = target.closest("[data-sign]");
    if (signer && !signer.disabled) {
      const box = signer.closest("[data-sign-box]");
      if (box) signNow(box, signer);
      return;
    }
    // The dialog that holds a signing step is about to open: say which key signs.
    const opener = target.closest("[data-dialog]");
    if (opener) {
      const dialog = document.getElementById(opener.dataset.dialog);
      const box = dialog && $("[data-sign-box]", dialog);
      if (box && !box.closest("[hidden]")) open(box);
      return;
    }
    // "Forget this key" without a dialog to ask in: the browser asks.
    const forget = target.closest("[data-forget]");
    if (forget && !forget.hasAttribute("data-dialog") && !$("#forget") && keySection()) {
      const question = "This browser will not be able to sign with it again. Signatures already made stay valid.";
      if (root.confirm("Forget this key?\n\n" + question)) forgetNow();
    }
  });

  // Escape while a signature is on its way would hide its answer.
  document.addEventListener("cancel", (event) => {
    if (working && event.target instanceof Element && event.target.querySelector("[data-sign-box]")) event.preventDefault();
  }, true);

  root.Sign = { open };

  const start = () => {
    drawKey();
    openAll();
  };
  document.addEventListener("product:updated", start);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})(globalThis);
