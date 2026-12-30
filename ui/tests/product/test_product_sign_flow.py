"""The signing step's script, assets/product/pages/sign.js, run by Node against this server's
own code: the key it makes, the bytes it signs, what it sends and the sentences it shows.
The lab signs from its dialog. The auditor signs
as the outcome of a review: the overall comment goes with the signature.

Node asks this process for what a browser would ask the server for, one JSON line each way.
Skipped without Node 22 (Ed25519 in WebCrypto), as test_browser_signing.py is. The markup the
script reads is checked in test_product_screens_f3.py."""

# ruff: noqa: F811  (the fixture store is imported)

import json
import re
import shutil
import subprocess

import pytest
from aiab.baked.bundle import load_bundle
from conftest import INES, SAMIR
from test_product_store import (
    ID,
    connect,
    push,
    store,  # noqa: F401  (a fixture)
)

from server import plan_view as pv
from server.config import UI_ROOT
from server.product.models import Person
from server.product.review import Reviews
from server.product.signing import Signing, key_name
from server.product.store import Refused

ASSETS = UI_ROOT / "assets"
SCRIPT = ASSETS / "product" / "pages" / "sign.js"

# A key store in memory instead of IndexedDB, and `ask` instead of fetch. The scenario is the
# body of an async function that gets F (SignFlow), S (AiabSigning), who, post and keys.
HARNESS = """
const lines = require("node:readline").createInterface({ input: process.stdin });
const waiting = [];
lines.on("line", (line) => waiting.shift()(JSON.parse(line)));
const say = (value) => process.stdout.write(JSON.stringify(value) + "\\n");
const ask = (value) => new Promise((resolve) => { waiting.push(resolve); say(value); });
require(process.argv[1]);
const S = globalThis.AiabSigning, keys = new Map();
for (const name of ["loadKey", "storeKey", "forgetKey"]) {
  if (typeof S[name] !== "function") throw new Error(name + " is not exported");
}
S.loadKey = async (party) => keys.get(party);
S.storeKey = async (party, entry) => { keys.set(party, entry); };
S.forgetKey = async (party) => { keys.delete(party); };
globalThis.indexedDB = {};
require(process.argv[2]);
const F = globalThis.SignFlow, who = JSON.parse(process.argv[3]);
const post = async (url, body) => {
  const answer = await ask({ url, body });
  if (answer.offline) throw new TypeError("fetch failed");
  return answer;
};
const attempt = async (who) => {
  try { return await F.signVersion(who, post); }
  catch (e) {
    return { refused: e instanceof F.Refusal, message: e.message, link: e.link || null };
  }
};
(async () => { SCENARIO })().then(
  (value) => { say({ done: value }); lines.close(); },
  (error) => { console.error(error); process.exit(1); });
"""


@pytest.fixture(scope="module")
def node():
    found = shutil.which("node")
    if found is None:
        pytest.skip("node is not installed")
    probe = (
        "crypto.subtle.generateKey({name: 'Ed25519'}, true, ['sign', 'verify'])"
        ".then(() => 0, () => process.exit(3))"
    )
    if subprocess.run([found, "-e", probe], capture_output=True, timeout=60).returncode:
        pytest.skip("this node has no Ed25519")
    return found


class Browser:
    """A person's browser, and the two addresses of the server its script calls."""

    def __init__(self, node, signing, settings, person: Person, n: int = 1) -> None:
        self.node, self.signing, self.settings, self.person = node, signing, settings, person
        trust = pv.load_trust(settings)
        self.who = {
            "party": person.party,
            "member": person.username,
            "digest": signing.store.version(ID, n).digest,
            "trusted": trust[f"{person.party}_key"],
            "upload": f"/plans/{ID}/versions/{n}/signature",
            "org": "Northwind Labs" if person.party == "lab" else "Halden Assurance",
        }
        if person.party == "auditor":
            # An auditor signs as the outcome of a review: the page sends its overall comment.
            self.who |= {"review": True, "text": "Read it all. Good."}
        self.calls: list[tuple[str, dict]] = []
        self.answers: dict[str, dict] = {}  # an address to what it answers instead

    def server(self, url: str, body: dict) -> dict:
        self.calls.append((url, body))
        if url in self.answers:
            return self.answers[url]
        if url == "/sign/certificate":
            actor = {"username": self.person.username, "display_name": self.person.name}
            state, made = pv.issue_certificate(
                self.settings, body["party"], body["signing_key"], actor
            )
            return (
                {"status": 200, "body": {"certificate": made}}
                if state == "ok"
                else {"status": 409, "body": {"error": made}}
            )
        found = re.fullmatch(rf"/plans/{ID}/versions/(\d+)/signature", url)
        # As routes/versions.py reads it: three fields, and "review" from an auditor only.
        auditor = self.person.party == "auditor"
        wanted = {"digest", "signature", "certificate"} | ({"review"} if auditor else set())
        assert found and set(body) == wanted, (url, body)
        given = {k: v for k, v in body.items() if k != "review"}
        if auditor:
            assert set(body["review"]) == {"body"}
            given["review"] = body["review"]["body"]
        try:
            signed = self.signing.sign(ID, int(found[1]), self.person, **given)
        except Refused as why:
            link = {"text": "Version 2", "href": f"/plans/{ID}/versions/2"}
            said = {"ok": False, "code": why.code, "message": f"Refused: {why.code}.", "link": link}
            return {"status": 409, "body": said}
        return {"status": 200, "body": {"ok": True, "agreed": signed.agreed, "message": "Signed."}}

    def run(self, scenario: str):
        child = subprocess.Popen(
            [
                self.node,
                "-e",
                HARNESS.replace("SCENARIO", scenario),
                str(ASSETS / "sign.js"),
                str(SCRIPT),
                json.dumps(self.who),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        with child:
            for line in child.stdout:
                said = json.loads(line)
                if "done" in said:
                    child.stdin.close()
                    child.wait(timeout=30)
                    return said["done"]
                child.stdin.write(json.dumps(self.server(said["url"], said["body"])) + "\n")
                child.stdin.flush()
            raise AssertionError(child.stderr.read())


@pytest.fixture
def signing(store, built, settings, config):
    connect(store, built(1))
    return Signing(store, lambda: settings, config)


@pytest.fixture
def browser(node, signing, settings):
    return lambda person, n=1: Browser(node, signing, settings, person, n)


def test_two_browsers_sign_and_the_box_accepts_the_version(browser, signing, trust):
    """The first signature makes the key. The box's own loader reads the result. The auditor's
    signature carries the overall comment of its review, and the lab's carries none."""
    Reviews(signing.store).start(ID, 1, SAMIR)
    for person, agreed in ((INES, False), (SAMIR, True)):
        page = browser(person)
        said, kept, extractable = page.run(
            "const said = await F.signVersion(who, post);"
            "const e = keys.get(who.party);"
            "return [said, { member: e.member, key: e.key, publicKey: e.publicKey,"
            " certificate: S.certificateText(e.certificate) }, e.privateKey.extractable];"
        )
        assert said == {"ok": True, "agreed": agreed, "message": "Signed."}
        assert [url for url, _ in page.calls] == ["/sign/certificate", page.who["upload"]]
        sent = page.calls[1][1]
        assert sent["certificate"] == kept["certificate"] and "private" not in json.dumps(sent)
        assert sent.get("review") == ({"body": "Read it all. Good."} if agreed else None)
        assert kept["member"] == person.username and extractable is False
        made = signing.signatures(ID, 1)[person.party]
        assert (made.by, made.signing_key) == (person, kept["publicKey"])
        assert made.key == kept["key"] == key_name(kept["publicKey"])
    bundle = load_bundle(signing.store.version_dir(ID, 1), trust, signed=True)
    assert bundle.digest == page.who["digest"] and signing.store.plan(ID).agreed[-1].n == 1
    # The review went with the signature: none is in progress any more.
    assert signing.store.pending(ID, 1, SAMIR) is None


def test_an_auditor_without_a_review_is_refused_and_told_the_review_stands(browser, signing):
    """The server's sentence is shown as it came. What the script says by itself, when the
    browser or the network fails, ends with the review still in progress."""
    page = browser(SAMIR)
    said = page.run("return await attempt(who);")
    assert said == {
        "refused": True,
        "message": "Refused: no_review.",
        "link": {"text": "Version 2", "href": f"/plans/{ID}/versions/2"},
    }
    assert signing.signatures(ID, 1)["auditor"] is None
    page.answers = {page.who["upload"]: {"status": 403, "body": None}}
    refused = page.run("return (await attempt(who)).message;")
    assert refused == (
        "The signature was refused. Nothing was signed. Your review is still in progress."
    )
    assert page.run("return [F.nothing(who), F.nothing({ ...who, review: false })];") == [
        "Nothing was signed. Your review is still in progress.",
        "Nothing was signed.",
    ]


def test_the_script_names_a_key_as_the_server_does(browser):
    names = browser(INES).run(
        "const out = [];"
        "for (let i = 0; i < 50; i++) {"
        "  const key = S.b64(crypto.getRandomValues(new Uint8Array(32)));"
        "  out.push([key, await F.keyName(key)]);"
        "}"
        "return out;"
    )
    assert len(names) == 50 and all(name == key_name(key) for key, name in names)


def test_the_second_signature_uses_the_key_that_is_kept(browser, signing, built):
    page = browser(INES)
    push(signing.store, built(2), 2)
    page.who["digest"] = signing.store.version(ID, 2).digest
    page.who["upload"] = f"/plans/{ID}/versions/2/signature"
    first, name, line, second = page.run(
        "const first = await attempt({ ...who, upload: who.upload.replace('2', '1') });"
        "const now = await F.held(who);"
        "const line = F.keyLine(now.state, now.name);"
        "return [first, now.name, line, await attempt(who)];"
    )
    # Version 1 is no longer current: refused with the server's sentence and link.
    assert first == {
        "refused": True,
        "message": "Refused: replaced.",
        "link": {"text": "Version 2", "href": f"/plans/{ID}/versions/2"},
    }
    assert line == f"Key {name}, kept in this browser."
    assert second["ok"] is True
    assert [url for url, _ in page.calls].count("/sign/certificate") == 1


def test_a_key_of_another_member_or_of_an_old_page_is_replaced(browser, signing):
    """Both lab members use this browser. The page never signs with the other one's key."""
    page = browser(Person("lab", "tomas", "Tomas Lind"))
    states = page.run(
        "const theirs = await S.enroll('lab', who.trusted, (b) => post('/sign/certificate', b)"
        "  .then((a) => a.body));"
        "keys.set('lab', theirs);"  # made on an old page: no member
        "const out = [(await F.held(who)).state];"
        "keys.set('lab', { ...theirs, member: 'ines' });"
        "const other = await F.held(who);"
        "out.push(other.state, other.name, F.keyLine(other.state, other.name));"
        "await F.signVersion(who, post);"
        "const now = await F.held(who);"
        "return [...out, now.state, now.entry.publicKey !== theirs.publicKey];"
    )
    assert states == [
        "none",
        "other",
        "",
        "The signing key in this browser belongs to another account. It makes yours now.",
        "ready",
        True,
    ]
    assert signing.signatures(ID, 1)["lab"].by.username == "tomas"


def test_a_key_of_a_root_that_changed_is_replaced(browser):
    page = browser(INES)
    assert page.run(
        "await F.signVersion(who, post);"
        "const changed = { ...who, trusted: S.b64(new Uint8Array(32).fill(7)) };"
        "const now = await F.held(changed);"
        "const text = F.keyText(now, who.org, false)[0].replace(now.name, 'K7Q2');"
        "return [now.state, F.keyLine(now.state, 'K7Q2'), text];"
    ) == [
        "old",
        "Key K7Q2 in this browser is no longer certified. It makes a new one now.",
        "Key K7Q2, kept in this browser, is no longer certified for Northwind Labs. The next"
        " signature makes a new one.",
    ]


@pytest.mark.parametrize(
    "address, answer, message, kept",
    [
        (
            "/sign/certificate",
            {"status": 409, "body": {"error": "this server holds no lab root"}},
            "This browser has no signing key for Northwind Labs, and this server cannot certify"
            " one. Nothing was signed.",
            False,
        ),
        (
            "/sign/certificate",
            {"status": 401, "body": {"error": "Log in first."}},
            "You are signed out. Nothing was signed. Sign in and try again.",
            False,
        ),
        (
            "/sign/certificate",
            {"offline": True},
            "The server did not answer. Nothing was signed. Try again.",
            False,
        ),
        (
            "upload",
            {"status": 401, "body": None},
            "You are signed out. Nothing was signed. Sign in and try again.",
            True,
        ),
        # The signature may have arrived: the page does not say that nothing was signed.
        (
            "upload",
            {"offline": True},
            "The server did not answer. Reload this page to see whether your signature was stored.",
            True,
        ),
        (
            "upload",
            {"status": 502, "body": None},
            "The server did not answer. Reload this page to see whether your signature was stored.",
            True,
        ),
        (
            "upload",
            {"status": 403, "body": None},
            "The signature was refused. Nothing was signed.",
            True,
        ),
    ],
)
def test_what_a_person_reads_when_it_fails(browser, signing, address, answer, message, kept):
    page = browser(INES)
    page.answers = {page.who["upload"] if address == "upload" else address: answer}
    said, has_key = page.run("return [await attempt(who), keys.has('lab')];")
    assert said == {"refused": True, "message": message, "link": None}
    assert has_key is kept and signing.signatures(ID, 1)["lab"] is None


def test_a_browser_without_ed25519_or_a_key_store_says_so(browser):
    page = browser(INES)
    cannot = (
        "This browser cannot make signing keys. Use a current Safari, Firefox or Chrome."
        " Nothing was signed."
    )
    first, second = page.run(
        "const real = S.supported; S.supported = async () => false;"
        "const first = await attempt(who);"
        "S.supported = real; globalThis.indexedDB = undefined;"
        "return [first.message, (await attempt(who)).message];"
    )
    assert first == second == cannot and page.calls == []


def test_a_certificate_the_trusted_root_did_not_make_is_not_kept(browser, settings, keys):
    """A server that certifies with another root: the script checks before it keeps the key."""
    page = browser(INES)
    page.who["trusted"] = pv.load_trust(settings)["auditor_key"]
    said, has_key = page.run("return [await attempt(who), keys.has('lab')];")
    assert "cannot certify one. Nothing was signed." in said["message"] and has_key is False
    assert len(page.calls) == 1


def test_the_key_section_of_the_settings(browser):
    page = browser(INES)
    none, other, ready, plain, first_time = page.run(
        "const text = (now, test) => F.keyText(now, who.org, test);"
        "const none = text(await F.held(who), true);"
        "const first = F.keyLine('none', '');"
        "await F.signVersion(who, post);"
        "const entry = keys.get('lab'); entry.made = '2026-12-28T23:59:59.000Z';"
        "const now = await F.held(who);"
        "const other = text(await F.held({ ...who, member: 'tomas' }), true);"
        "const name = (lines) => lines.map((l) => l.replace(now.name, 'K7Q2'));"
        "return [none, other, name(text(now, true)), name(text(now, false)), first];"
    )
    assert none == [
        "This browser has no signing key for Northwind Labs. It makes one the first time you sign."
    ]
    assert other == [
        "The signing key in this browser belongs to another account. It makes yours the first"
        " time you sign."
    ]
    assert ready == [
        "Key K7Q2, kept in this browser, certified for Northwind Labs on 28 Dec 2026.",
        "A test key: a real box would refuse its signatures.",
        "The key cannot leave this browser. In another browser you get another key.",
    ]
    assert plain == [ready[0], ready[2]]
    assert first_time == "This browser has no signing key yet. It makes one now."


def test_the_script_writes_no_html_and_no_long_dash():
    text = SCRIPT.read_text()
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(", text)
    assert "\u2013" not in text and "\u2014" not in text


def test_after_a_signature_the_page_is_asked_for_without_what_was_open_or_said(browser):
    """The page is drawn again with no dialog and no earlier answer, so that the signature is
    said once: by the script, in the message under the header."""
    assert browser(INES).run(
        "const at = 'https://snoopy.example/plans/x/versions/2/code';"
        "return [F.plainAddress(at + '?dialog=sign&base=1&m=signed&seen=proposed#t3'),"
        " F.plainAddress(at)];"
    ) == ["/plans/x/versions/2/code?base=1", "/plans/x/versions/2/code"]
    text = SCRIPT.read_text()
    said = text[text.index("function sayOnce") : text.index("let working")]
    assert '$("#message")' in said and "append" not in said and "prepend" not in said
    assert text.count("sayOnce(") == 2  # where it is written, and the one place that calls it


def test_a_dialog_that_is_signing_is_busy_and_cannot_be_closed():
    """ui.js keeps a busy dialog open against Escape and its close button; the script marks
    the dialog busy for as long as the signature is on its way, and also holds Escape itself."""
    text = SCRIPT.read_text()
    signing = text[text.index("async function signNow") : text.index("// ---- Settings ----")]
    busy = signing.index('dialog.setAttribute("aria-busy", "true")')
    sent = signing.index("await signVersion(")
    idle = signing.index('dialog.removeAttribute("aria-busy")')
    assert busy < sent and idle > 0
    assert signing.index("idle();") > sent  # only after the answer, whatever it is
    assert 'addEventListener("cancel"' in text and "if (working &&" in text
    assert "back.disabled = true" in signing


def test_the_old_script_exports_its_key_store():
    """Old pages read the same functions of sign.js; the new ones also reach the key store."""
    text = (ASSETS / "sign.js").read_text()
    exports = text[text.index("root.AiabSigning = {") : text.index("if (typeof document ===")]
    for name in ("loadKey", "storeKey", "forgetKey"):
        assert exports.count(f"    {name}: {name},\n") == 1
