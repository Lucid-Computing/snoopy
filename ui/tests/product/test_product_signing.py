"""Signing a version on the server: what is refused,
what makes a version agreed, what a crash leaves, and that the box's own loader accepts the
result."""

# ruff: noqa: F811  (the fixture store is imported)

import json
import threading
from dataclasses import replace

import pytest
from aiab.audit.protocol import AuditError
from aiab.baked.bundle import load_bundle, make_certificate
from conftest import INES, SAMIR, private_text, public_text
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from test_product_store import (
    ID,
    connect,
    push,
    store,  # noqa: F401  (a fixture)
    tree,
)

from server import plan_view as pv
from server.product import review as rules
from server.product import signing as module
from server.product.models import Agreed, Person, RequestRecord
from server.product.review import Reviews, standing
from server.product.signing import Signed, Signing, key_name
from server.product.store import Refused, Store

TOMAS = Person("lab", "tomas", "Tomas Lind")
NOOR = Person("auditor", "noor", "Noor Haddad")


@pytest.fixture
def signing(store, built, settings, config):
    connect(store, built(1))
    return Signing(store, lambda: settings, config)


@pytest.fixture
def ines(member):
    return member(INES)


@pytest.fixture
def samir(member):
    return member(SAMIR)


def sign(signing, who, n=1, **changes):
    """What the browser sends for version ``n``."""
    version = signing.store.version(ID, n)
    given = {
        "digest": version.digest,
        "signature": who.sign(version.digest),
        "certificate": who.certificate,
    } | changes
    return signing.sign(ID, n, who.person, **given)


def refused(code, signing, who, n=1, **changes):
    before = tree(signing.store.root)
    with pytest.raises(Refused) as error:
        sign(signing, who, n, **changes)
    assert error.value.code == code
    assert tree(signing.store.root) == before  # nothing was signed


def proposal_of(signing, n=1):
    return signing.store.proposal(ID, n)


def kinds(signing, n=1):
    return [(event.kind, event.party) for event in proposal_of(signing, n).events]


# ---------------------------------------------------------------- the pair


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_two_signatures_in_either_order_agree_and_the_box_accepts_them(
    signing, ines, samir, order, trust, clock
):
    first, second = (ines, samir)[order[0]], (ines, samir)[order[1]]
    folder = signing.store.version_dir(ID, 1)
    clock.tick()
    assert sign(signing, first) == Signed(agreed=False)
    assert signing.store.plan(ID).agreed == () and proposal_of(signing).closed is None
    with pytest.raises(AuditError):
        load_bundle(folder, trust, signed=True)
    clock.tick()
    assert sign(signing, second) == Signed(agreed=True)

    bundle = load_bundle(folder, trust, signed=True)  # the box's own loader, both signatures
    assert bundle.digest == signing.store.version(ID, 1).digest
    assert signing.store.plan(ID).agreed == (Agreed(1, "2026-12-29T10:14:00Z"),)
    proposal = proposal_of(signing)
    assert (proposal.closed.why, proposal.closed.n) == ("agreed", 1)
    assert kinds(signing) == [
        ("version", None),
        ("signed", first.person.party),
        ("signed", second.person.party),
        ("agreed", None),
    ]
    held = signing.signatures(ID, 1)
    assert standing(signing.store.plan(ID), proposal, held).state == "agreed"


def test_a_signature_says_who_made_it_when_and_with_which_key(signing, ines):
    sign(signing, ines)
    held = signing.signatures(ID, 1)
    assert held["auditor"] is None
    made = held["lab"]
    assert (made.by, made.at, made.key) == (
        INES,
        "2026-12-29T10:12:00Z",
        key_name(ines.signing_key),
    )
    assert (made.party, made.signing_key, made.test_keys) == ("lab", ines.signing_key, True)
    assert made.digest == signing.store.version(ID, 1).digest
    folder = signing.store.version_dir(ID, 1) / "signatures"
    assert sorted(path.name for path in folder.iterdir()) == ["lab.cert", "lab.json", "lab.sig"]
    text = (folder / "lab.json").read_text()
    assert "@" not in text and json.loads(text)["by"]["username"] == "ines"


def test_two_people_who_sign_at_once_agree_once(signing, ines, samir):
    """Both hold their request until the other is there too, ten times over."""
    for round_ in range(10):
        folder = signing.store.version_dir(ID, 1) / "signatures"
        for path in folder.iterdir():
            path.unlink()
        fresh = push_free(signing)
        gate, answers = threading.Barrier(2), []

        def act(who, gate=gate, answers=answers):
            gate.wait()
            answers.append(sign(signing, who).agreed)

        threads = [threading.Thread(target=act, args=(who,)) for who in (ines, samir)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(answers) == [False, True], round_
        assert len(signing.store.plan(ID).agreed) == 1
        assert [kind for kind, _ in kinds(signing)] == ["version", "signed", "signed", "agreed"]
        reset(signing, fresh)


def push_free(signing):
    return signing.store.plan(ID), proposal_of(signing)


def reset(signing, before):
    plan, proposal = before
    signing.store.save_plan(plan)
    signing.store.save_proposal(ID, proposal)


def test_one_person_who_signs_twice_at_once_signs_once(signing, ines):
    gate, answers = threading.Barrier(2), []

    def act():
        gate.wait()
        try:
            answers.append(sign(signing, ines).agreed)
        except Refused as error:
            answers.append(error.code)

    threads = [threading.Thread(target=act) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers, key=str) == [False, "already"]
    assert kinds(signing) == [("version", None), ("signed", "lab")]


# ---------------------------------------------------------------- refusals, in the order of 6.5


def test_refused_when_a_newer_version_arrived(signing, samir, ines, built):
    sign(signing, ines)
    push(signing.store, built(2), 2)
    refused("replaced", signing, samir)
    # Version 2, with the digest of the page that still showed version 1.
    old = signing.store.version(ID, 1).digest
    refused("replaced", signing, samir, 2, digest=old, signature=samir.sign(old))
    # The lab's signature stays with version 1 and does not count for version 2.
    assert signing.signatures(ID, 1)["lab"] and not signing.signatures(ID, 2)["lab"]
    assert sign(signing, samir, 2) == Signed(agreed=False)


def test_refused_when_the_proposal_is_closed(signing, ines, samir, member, built):
    sign(signing, ines)
    sign(signing, samir)
    refused("already", signing, ines)
    push(signing.store, built(2), 2)
    push(signing.store, built(1), 3)  # the agreed version again: proposal 2 ends
    assert proposal_of(signing, 2).closed.why == "reverted"
    refused("closed", signing, samir, 2)
    push(signing.store, built(3), 4)
    refused("closed", signing, samir, 2)  # a version of a proposal that ended


def test_nobody_signs_while_a_request_for_changes_is_open(signing, ines, samir, built):
    """Neither the lab nor the auditor, until a version answers it."""
    proposal, at = proposal_of(signing), "2026-12-29T10:12:00Z"
    asked = RequestRecord("q1", 1, "r1", SAMIR, at, "open")
    signing.store.save_proposal(ID, replace(proposal, requests=(asked,)))
    refused("request_open", signing, ines)
    refused("request_open", signing, samir)
    push(signing.store, built(2), 2)
    assert sign(signing, ines, 2) == Signed(agreed=False)


def test_refused_when_the_plan_or_the_version_does_not_exist(signing, ines):
    digest = signing.store.version(ID, 1).digest
    for plan_id, n in ((ID, 7), ("other", 1)):
        with pytest.raises(Refused, match="closed"):
            signing.sign(plan_id, n, INES, digest, ines.sign(digest), ines.certificate)


def test_refused_when_this_party_signed_already(signing, ines, member):
    sign(signing, ines)
    refused("already", signing, ines)
    refused("already", signing, member(TOMAS))  # one signature a party, whoever makes it


def test_refused_when_the_stored_file_is_damaged(signing, ines):
    digest = signing.store.version(ID, 1).digest
    path = signing.store.version_dir(ID, 1) / "plan.json"
    path.write_bytes(path.read_bytes().replace(b"0.7", b"0.9"))
    refused("damaged", signing, ines, digest=digest)
    assert signing.signatures(ID, 1) == {"lab": None, "auditor": None}


def test_refused_when_the_box_would_no_longer_accept_the_plan(signing, ines, keys):
    """The trust file changed since the build: two of its roots are one key."""
    trust = json.loads(keys.trust_file.read_text())
    trust["logger_key"] = trust["lab_key"]
    keys.trust_file.write_text(json.dumps(trust))
    refused("refused_by_box", signing, ines)


@pytest.mark.parametrize("text", ["", "{", "[]", "x" * 2000, '{"role": "lab"}'])
def test_refused_without_a_certificate(signing, ines, text):
    refused("invalid_certificate", signing, ines, certificate=text)


def test_refused_with_a_certificate_of_another_party_root_or_key(signing, ines, samir, keys):
    stranger = Ed25519PrivateKey.generate()
    root = public_text(keys.roots["lab"])
    for certificate in (
        json.loads(samir.certificate),
        make_certificate(keys.roots["auditor"], "lab", ines.signing_key),
        make_certificate(stranger, "lab", ines.signing_key),
        make_certificate(keys.roots["lab"], "lab", root),  # a root signs no plan
    ):
        refused("invalid_certificate", signing, ines, certificate=json.dumps(certificate))


def test_refused_with_the_key_of_another_member(signing, ines, member, keys):
    """The browser keeps one key a party. A colleague would otherwise sign as Ines."""
    tomas = member(TOMAS)
    refused("other_member", signing, replace(ines, person=TOMAS))
    refused("other_member", signing, replace(tomas, person=INES))
    # A key the root certified, which this server gave to nobody.
    unknown = Ed25519PrivateKey.generate()
    certificate = make_certificate(keys.roots["lab"], "lab", public_text(unknown))
    refused("other_member", signing, ines, certificate=json.dumps(certificate))
    assert sign(signing, tomas) == Signed(agreed=False)
    assert signing.signatures(ID, 1)["lab"].by == TOMAS


def test_refused_when_the_log_of_certificates_is_gone_or_broken(signing, ines, settings):
    log = pv.issued_log(settings)
    good = log.read_text()
    log.write_text('not JSON\n[]\n{"signing_key": 1}\n')
    refused("other_member", signing, ines)
    log.unlink()
    refused("other_member", signing, ines)
    log.write_text("not JSON\n" + good)
    assert sign(signing, ines) == Signed(agreed=False)


def test_refused_with_a_signature_over_something_else(signing, ines, samir, example):
    digest = example.digests[1]
    for signature in (
        ines.sign(example.digests[2]),
        samir.sign(digest),
        "",
        "not base64",
        "\u00e9" * 88,
        "A" * 5000,
    ):
        refused("invalid_signature", signing, ines, signature=signature)


def test_refused_when_both_parties_use_one_key(signing, ines, settings):
    actor = {"username": "samir", "display_name": "Samir Haddad"}
    state, certificate = pv.issue_certificate(settings, "auditor", ines.signing_key, actor)
    assert state == "ok"
    both = replace(ines, person=SAMIR, certificate=json.dumps(certificate))
    sign(signing, ines)
    refused("same_key", signing, both)


def test_the_party_is_the_persons_and_nothing_sent_can_change_it(signing, samir):
    sign(signing, samir)
    held = signing.signatures(ID, 1)
    assert held["lab"] is None and held["auditor"].by == SAMIR


def test_line_breaks_and_spaces_around_the_values_do_no_harm(signing, ines, samir, trust):
    """Pasted base64 is wrapped. The box refuses a stored file that is too long."""
    text = ines.sign(signing.store.version(ID, 1).digest)
    certificate = json.loads(ines.certificate)
    certificate["signature"] = "\x1c" * 80 + certificate["signature"] + "\n" * 80
    sent = json.dumps(certificate)
    sign(signing, ines, signature=f" {text[:50]}\r\n{text[50:]}\n", certificate=sent)
    sign(signing, samir)
    assert load_bundle(signing.store.version_dir(ID, 1), trust, signed=True)


# ---------------------------------------------------------------- reading


def test_a_signature_that_no_longer_verifies_does_not_count(signing, ines, samir, keys):
    sign(signing, ines)
    folder = signing.store.version_dir(ID, 1) / "signatures"
    good = {path: path.read_bytes() for path in folder.iterdir()}
    statement = json.loads(good[folder / "lab.json"])
    other = json.loads(samir.certificate)
    for name, content in (
        ("lab.sig", b""),
        ("lab.sig", b"\xff"),
        ("lab.sig", ines.sign("sha256:" + "0" * 64).encode()),
        ("lab.sig", good[folder / "lab.sig"] + b" " * 300),  # more than the box reads
        ("lab.cert", b"{"),
        ("lab.cert", json.dumps(other).encode()),
        ("lab.json", b"{}"),
        ("lab.json", json.dumps(statement | {"digest": "sha256:" + "0" * 64}).encode()),
        ("lab.json", json.dumps(statement | {"signing_key": samir.signing_key}).encode()),
        ("lab.json", json.dumps(statement | {"party": "auditor"}).encode()),
    ):
        (folder / name).write_bytes(content)
        assert signing.signatures(ID, 1)["lab"] is None, (name, content[:40])
        (folder / name).write_bytes(good[folder / name])
    for path in good:
        path.unlink()
        assert signing.signatures(ID, 1)["lab"] is None, path.name
        path.write_bytes(good[path])
    assert signing.signatures(ID, 1)["lab"].by == INES


def test_after_a_change_of_root_the_party_signs_again(signing, ines, keys, settings, config):
    sign(signing, ines)
    root = Ed25519PrivateKey.generate()
    trust = json.loads(keys.trust_file.read_text()) | {"lab_key": public_text(root)}
    keys.trust_file.write_text(json.dumps(trust))
    held = signing.signatures(ID, 1)
    found = standing(signing.store.plan(ID), proposal_of(signing), held)
    assert (found.state, found.stale["lab"]) == ("nobody", True)
    certificate = json.dumps(make_certificate(root, "lab", ines.signing_key))
    assert sign(signing, ines, certificate=certificate) == Signed(agreed=False)
    assert signing.signatures(ID, 1)["lab"].by == INES


def test_signing_is_available_when_the_server_certifies(signing, settings, config, keys):
    assert signing.available("lab") is None and signing.available("auditor") is None
    without = replace(settings, lab_root_key=None, auditor_root_key=None)
    assert Signing(signing.store, lambda: without, config).available("lab") == "no_root"
    other = replace(settings, lab_root_key=private_text(Ed25519PrivateKey.generate()))
    found = Signing(signing.store, lambda: other, config)
    assert found.available("lab") == "other_root" and found.available("auditor") is None


# ---------------------------------------------------------------- a rollback


def test_the_lab_alone_cannot_bring_an_agreed_version_back(signing, ines, samir, built):
    for n, person in ((1, ines), (1, samir)):
        sign(signing, person, n)
    push(signing.store, built(2), 2)
    sign(signing, ines, 2)
    sign(signing, samir, 2)
    assert [a.n for a in signing.store.plan(ID).agreed] == [1, 2]
    push(signing.store, built(1), 3)
    refused("already", signing, ines)
    assert signing.heal(ID) is False
    assert [a.n for a in signing.store.plan(ID).agreed] == [1, 2]


def test_the_lab_alone_cannot_use_an_old_signature_of_the_auditor(signing, ines, samir, built):
    push(signing.store, built(2), 2)
    sign(signing, samir, 2)  # the auditor signs version 2, and version 3 replaces it
    push(signing.store, built(3), 3)
    sign(signing, samir, 3)
    sign(signing, ines, 3)
    push(signing.store, built(2), 4)
    assert signing.store.plan(ID).current == 2
    refused("closed", signing, ines, 2)
    assert signing.heal(ID) is False
    assert [a.n for a in signing.store.plan(ID).agreed] == [3]


def test_a_signature_counts_again_when_its_version_comes_back_before_an_agreement(
    signing, ines, samir, built
):
    sign(signing, samir)
    push(signing.store, built(2), 2)
    push(signing.store, built(1), 3)
    assert sign(signing, ines) == Signed(agreed=True)


# ---------------------------------------------------------------- a crash


class Killed(BaseException):
    """Not an Exception: nothing on the way may catch it."""


@pytest.mark.parametrize("written", range(6))
def test_a_server_killed_while_signing_leaves_a_state_that_heals(
    signing, ines, samir, written, monkeypatch, config, settings, trust
):
    """The second signature writes five files. The server dies after each of them, or before
    the first. Then either nothing was signed, or the pair is complete."""
    sign(signing, ines)
    real, count = module.write_file, []

    def write(path, data):
        if len(count) == written:
            raise Killed
        count.append(path.name)
        real(path, data)

    monkeypatch.setattr(module, "write_file", write)
    monkeypatch.setattr("server.product.store.write_file", write)
    if written == 5:
        assert sign(signing, samir) == Signed(agreed=True)
        assert count == ["auditor.cert", "auditor.json", "auditor.sig", "1.json", "plan.json"]
    else:
        with pytest.raises(Killed):
            sign(signing, samir)
    monkeypatch.undo()
    signing.store.close()

    store = Store(config.data_dir, config.now)
    assert store.open(wait=0)
    again = Signing(store, lambda: settings, config)
    assert store.plan(ID) is not None and store.proposal(ID, 1) is not None
    signed = written >= 3
    assert bool(again.signatures(ID, 1)["auditor"]) is signed
    assert again.heal(ID) is (written in (3, 4))
    assert again.heal(ID) is False  # once
    if not signed:
        assert sign(again, samir) == Signed(agreed=True)
    assert [a.n for a in store.plan(ID).agreed] == [1]
    assert [kind for kind, _ in kinds(again)] == ["version", "signed", "signed", "agreed"]
    assert store.proposal(ID, 1).closed.why == "agreed"
    assert load_bundle(store.version_dir(ID, 1), trust, signed=True)
    store.close()


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("written", range(8))
def test_a_server_killed_while_approving_publishes_the_whole_review_or_nothing(
    signing, ines, samir, written, first, monkeypatch, config, settings, trust
):
    """An approval writes the review in progress, three files of the signature, the proposal
    and, with the lab's signature there, the plan; then the review in progress goes. The
    server dies before each of them."""
    if not first:
        sign(signing, ines)
    said(signing, "one", "two")
    before = proposal_of(signing)
    files = ["1.json", "auditor.cert", "auditor.json", "auditor.sig", "1.json"]
    files += [] if first else ["plan.json"]
    real, count = module.write_file, []

    def write(path, data):
        if len(count) == written:
            raise Killed
        count.append(path.name)
        real(path, data)

    def drop(*args):
        if len(count) <= written:
            raise Killed
        raise AssertionError

    monkeypatch.setattr(module, "write_file", write)
    monkeypatch.setattr("server.product.store.write_file", write)
    if written < 7:
        monkeypatch.setattr(signing.store, "drop_pending", drop)
        with pytest.raises(Killed):
            sign(signing, samir, review="Good.")
        assert count == files[:written]
    else:
        assert sign(signing, samir, review="Good.") == Signed(agreed=not first)
        assert count == files and signing.store.pending(ID, 1, SAMIR) is None
    monkeypatch.undo()
    signing.store.close()

    store = Store(config.data_dir, config.now)
    assert store.open(wait=0)
    again = Signing(store, lambda: settings, config)
    signed = written >= 4
    assert again.heal(ID) is (written in ((1, 2, 3, 4) if first else (1, 2, 3, 4, 5)))
    assert again.heal(ID) is False  # once
    if not signed:
        assert proposal_of(again) == before  # nothing of the review was published
        kept = store.pending(ID, 1, SAMIR)
        assert [c.body for c in kept.comments] == ["one", "two"] and kept.approving is None
        assert sign(again, samir, review="Good.") == Signed(agreed=not first)
    assert store.pending(ID, 1, SAMIR) is None
    proposal = proposal_of(again)
    assert [(r.outcome, r.body, r.threads) for r in proposal.reviews] == [
        ("approved", "Good.", ("t1", "t2"))
    ]
    assert [kind for kind, _ in kinds(again)] == [
        "version",
        *(["signed"] if not first else []),
        "reviewed",
        "signed",
        *(["agreed"] if not first else []),
    ]
    mine = [e for e in proposal.events if e.kind == "signed" and e.party == "auditor"]
    assert [e.review for e in mine] == ["r1"] and mine[0].at == proposal.reviews[0].finished
    assert [a.n for a in store.plan(ID).agreed] == ([] if first else [1])
    store.close()


def test_an_approval_signs_and_finishes_the_review_together(signing, ines, samir, clock):
    said(signing, "one")
    clock.tick()
    assert sign(signing, samir, review=" Good. \r\n") == Signed(agreed=False)
    proposal = proposal_of(signing)
    done = proposal.reviews[0]
    assert (done.outcome, done.body, done.finished) == ("approved", "Good.", "2026-12-29T10:13:00Z")
    assert proposal.threads[0].open and proposal.requests == ()
    assert signing.store.pending(ID, 1, SAMIR) is None


def test_a_refused_approval_publishes_nothing_and_keeps_the_review(
    signing, ines, samir, built, monkeypatch
):
    refused("no_review", signing, samir, review="")
    said(signing, "one")
    refused("too_long", signing, samir, review="x" * (rules.MAX_BODY + 1))
    refused("invalid_signature", signing, samir, review="Good.", signature=samir.sign("sha256:x"))
    with monkeypatch.context() as patch:
        patch.setattr(rules, "MAX_COMMENTS", 1)
        refused("full", signing, samir, review="Good.")
    Reviews(signing.store).start(ID, 1, NOOR)
    Reviews(signing.store).finish(ID, 1, NOOR, "changes", "Say more.")
    refused("request_open", signing, samir, review="Good.")
    push(signing.store, built(2), 2)
    refused("replaced", signing, samir, review="Good.")
    assert len(signing.store.pending(ID, 1, SAMIR).comments) == 1


def said(signing, *bodies):
    reviews = Reviews(signing.store)
    reviews.start(ID, 1, SAMIR)
    for line, body in enumerate(bodies, 1):
        reviews.add(ID, 1, SAMIR, "plan.yaml", line, body)


def test_heal_tells_of_a_first_signature_and_leaves_the_rest_alone(signing, ines, built):
    before = push_free(signing)
    assert signing.heal(ID) is False and signing.heal("other") is False
    sign(signing, ines)
    signed = proposal_of(signing)
    reset(signing, before)  # killed after the signature, before the proposal
    assert signing.heal(ID) is True and proposal_of(signing) == signed
    assert signing.store.plan(ID).agreed == ()
    assert signing.heal(ID) is False


def test_a_key_name_is_four_letters_of_the_key():
    assert key_name("A" * 43 + "=") == "MZUH"  # base32 of sha256 over 32 zero bytes
