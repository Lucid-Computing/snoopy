"""Signing a version and reading its signatures. A signature covers the plan digest and nothing
else, by the message the box checks."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from aiab.audit.protocol import AuditError, canonical, verify_signature
from aiab.baked.bundle import PLAN_FILE, certified_key, certified_keys, file_digest, key_bytes

from server import plan_view as pv
from server.config import Settings
from server.product import build
from server.product.config import Config, test_keys
from server.product.models import (
    Approving,
    Party,
    PendingReview,
    Person,
    PlanRecord,
    ProposalRecord,
    Signature,
)
from server.product.review import MAX_BODY, PARTIES, Reviews, add_event, agree, open_request
from server.product.store import (
    Damaged,
    Refused,
    Store,
    from_json,
    json_bytes,
    stamp,
    to_json,
    write_file,
)

MAX_SIGNATURE = 256  # characters, as the box
# What a certificate or a signature that is not one makes the box's functions raise.
NOT_VALID = (AuditError, ValueError, KeyError, TypeError)


@dataclass(frozen=True)
class Signed:
    agreed: bool


def key_name(signing_key: str) -> str:
    """K7Q2: the name people read for a signing key (base64 of 32 bytes). No code looks a key
    up by it."""
    return base64.b32encode(hashlib.sha256(base64.b64decode(signing_key)).digest())[:4].decode()


class Signing:
    """``sign`` raises store.Refused with: replaced, closed, already, request_open, damaged,
    refused_by_box, invalid_certificate, other_member, invalid_signature, same_key; with a
    review also: too_long, no_review, full."""

    def __init__(self, store: Store, get_settings: Callable[[], Settings], config: Config) -> None:
        self.store, self.get_settings, self.config = store, get_settings, config

    # ------------------------------------------------ reading

    def signatures(self, plan_id: str, n: int) -> dict[Party, Signature | None]:
        """Those that verify now; None for a missing one and for one that does not. A version
        whose stored file is damaged has none."""
        try:
            digest = file_digest({PLAN_FILE: self.store.plan_bytes(plan_id, n)})
        except Damaged:
            return dict.fromkeys(PARTIES)
        trust = pv.load_trust(self.get_settings())
        folder = self.store.version_dir(plan_id, n) / "signatures"
        found = {party: _stored(folder, party, digest, trust) for party in PARTIES}
        lab, auditor = found["lab"], found["auditor"]
        if lab and auditor and key_bytes(lab.signing_key) == key_bytes(auditor.signing_key):
            return dict.fromkeys(PARTIES)  # the box refuses one key for both parties
        return found

    def available(self, party: Party) -> str | None:
        """Why signing is off for this party, or None. ``no_root``: the server holds no root
        key for it. ``other_root``: the one it holds is not the root of the trust file."""
        settings = self.get_settings()
        if pv.server_certifies(settings, party):
            return None
        return "no_root" if pv.issuer_problem(settings, party) is None else "other_root"

    # ------------------------------------------------ signing

    def sign(
        self,
        plan_id: str,
        n: int,
        person: Person,
        digest: str,
        signature: str,
        certificate: str,
        review: str | None = None,
    ) -> Signed:
        """Check, then store the signature of the person's own party. ``digest`` is the one
        the page showed. The parties may sign in either order: the second one to hold the
        plan's lock completes the pair.

        ``review``: the overall comment of "Approve and sign", which finishes the person's
        review with the signature, or not at all. The order of writing: the review in progress
        says that a signature is coming, the signature, the proposal with everything the review
        says, the plan. ``heal`` completes the rest once the signature is there, and forgets
        the approval when it is not."""
        if review is not None and len(review) > MAX_BODY:
            raise Refused("too_long")
        with self.store.lock(plan_id):
            self.heal(plan_id)
            plan = self.store.plan(plan_id)
            proposal = _proposal_of(self.store, plan)
            if plan is None or proposal is None:
                raise Refused("closed")
            before = self.signatures(plan_id, n)
            if before[person.party]:
                raise Refused("already")
            if proposal.closed or n not in proposal.versions:
                raise Refused("closed")
            if n != proposal.current or n != plan.current:
                raise Refused("replaced")
            if open_request(proposal, n) is not None:
                raise Refused("request_open")
            pending = self.store.pending(plan_id, n, person) if review is not None else None
            if review is not None and pending is None:
                raise Refused("no_review")
            try:
                raw = self.store.plan_bytes(plan_id, n)
            except Damaged:
                raise Refused("damaged") from None
            if file_digest({PLAN_FILE: raw}) != digest:
                raise Refused("replaced")

            settings = self.get_settings()
            trust = pv.load_trust(settings)
            bundle, _, _ = build.box_check(raw, trust)
            if bundle is None:
                raise Refused("refused_by_box")
            given = pv.parse_certificate(certificate)
            if given is None:
                raise Refused("invalid_certificate")
            try:
                signing_key = certified_key(given, person.party, trust)
            except NOT_VALID:
                raise Refused("invalid_certificate") from None
            # Spaces around it would count against the box's limit on the stored file.
            given = {**given, "signature": given["signature"].strip()}
            if not _issued_to(settings, person, signing_key):
                raise Refused("other_member")
            signature = "".join(signature.split())
            try:
                if len(signature) > MAX_SIGNATURE:
                    raise AuditError("invalid_signature")
                verify_signature(signing_key, signature, "plan-bundle", {"plan_digest": digest})
            except NOT_VALID:
                raise Refused("invalid_signature") from None
            folder = self.store.version_dir(plan_id, n) / "signatures"
            other: Party = "auditor" if person.party == "lab" else "lab"
            if before[other]:
                theirs, _ = pv.read_certificate(folder / f"{other}.cert")
                try:
                    certified_keys({person.party: given, other: theirs}, trust)
                except NOT_VALID:
                    raise Refused("same_key") from None

            at = stamp(self.store.now())
            statement = Signature(
                party=person.party,
                by=person,
                at=at,
                digest=digest,
                signing_key=signing_key,
                key=key_name(signing_key),
                test_keys=test_keys(settings, trust),
            )
            of_review = None
            if pending is not None:
                # Before anything is written: this may refuse, and gives the whole to save.
                body = Approving(at=at, body=(review or "").replace("\r\n", "\n").strip())
                pending = replace(pending, approving=body)
                proposal, of_review = self._approved(plan_id, proposal, pending)
                self.store.save_pending(plan_id, pending)
            # The signature comes last: a crash leaves none rather than half of one.
            write_file(folder / f"{person.party}.cert", canonical(given) + b"\n")
            write_file(folder / f"{person.party}.json", json_bytes(to_json(statement)))
            write_file(folder / f"{person.party}.sig", f"{signature}\n".encode())

            proposal = add_event(
                proposal, "signed", at, n=n, party=person.party, by=person, review=of_review
            )
            agreed = all(self.signatures(plan_id, n).values())
            self._record(plan, proposal, at if agreed else None)
            if pending is not None:
                self.store.drop_pending(plan_id, n, person)
            return Signed(agreed=agreed)

    def _approved(
        self, plan_id: str, proposal: ProposalRecord, pending: PendingReview
    ) -> tuple[ProposalRecord, str]:
        """The proposal with this review finished as approved, and the review's id."""
        assert pending.approving is not None
        body, at = pending.approving.body, pending.approving.at
        proposal, done = Reviews(self.store).published(
            plan_id, proposal, pending, "approved", body, at
        )
        return proposal, done.id

    def _record(self, plan: PlanRecord, proposal: ProposalRecord, agreed_at: str | None) -> None:
        """The proposal, then the plan: ``heal`` completes what a crash between them leaves."""
        after = plan
        if agreed_at is not None:
            after, proposal = agree(plan, proposal, agreed_at)
        self.store.save_proposal(plan.plan_id, proposal)
        if after != plan:
            self.store.save_plan(after)

    def heal(self, plan_id: str) -> bool:
        """Write what a crash left out: the review of an approval whose signature is stored,
        the event of a signature that is stored, and the agreement when two signatures verify
        on the current version and ``agreed`` has no entry for it. At start, and before each
        run, signature and new commit: after a commit the version is not the current one any
        more, and its agreement would be lost.
        True when something was written.

        Only for the proposal that is open, or that closed as agreed: a version whose proposal
        closed as ``reverted`` is never made agreed here."""
        with self.store.lock(plan_id):
            plan = self.store.plan(plan_id)
            proposal = _proposal_of(self.store, plan)
            if plan is None or proposal is None or proposal.current != plan.current:
                return False
            if proposal.closed and proposal.closed.why != "agreed":
                return False
            n, before = proposal.current, proposal
            if any(agreed.n == n for agreed in plan.agreed):
                return self._forget(plan_id, n)
            found = self.signatures(plan_id, n)
            done = []
            if proposal.closed is None:
                for pending in self._approvals(plan_id, n):
                    one = found[pending.by.party]
                    if one is None or one.by != pending.by or _told(proposal, n, one):
                        continue
                    if pending.approving is None or one.at != pending.approving.at:
                        continue
                    proposal, review = self._approved(plan_id, proposal, pending)
                    proposal = add_event(
                        proposal, "signed", one.at, n=n, party=one.party, by=one.by, review=review
                    )
                    done.append(pending)
            held = sorted((s for s in found.values() if s), key=lambda s: s.at)
            if proposal.closed is None:
                for one in held:
                    if one.at >= proposal.opened and not _told(proposal, n, one):
                        proposal = add_event(
                            proposal, "signed", one.at, n=n, party=one.party, by=one.by
                        )
            agreed_at = None
            if len(held) == len(PARTIES):
                agreed_at = proposal.closed.at if proposal.closed else held[-1].at
            if agreed_at is None and proposal == before:
                return self._forget(plan_id, n)
            self._record(plan, proposal, agreed_at)
            for pending in done:
                self.store.drop_pending(plan_id, n, pending.by)
            self._forget(plan_id, n)
            return True

    def _approvals(self, plan_id: str, n: int) -> list[PendingReview]:
        """The reviews in progress on this version that were being approved."""
        found = (one for one in self.store.pendings(plan_id) if one.n == n and one.approving)
        return list(found)

    def _forget(self, plan_id: str, n: int) -> bool:
        """An approval without its signature did not happen: the review is in progress, with
        its comments. One that was sent goes."""
        left = self._approvals(plan_id, n)
        sent = {review.token for p in self.store.proposals(plan_id) for review in p.reviews}
        for pending in left:
            if pending.token in sent:
                self.store.drop_pending(plan_id, n, pending.by)
            else:
                self.store.save_pending(plan_id, replace(pending, approving=None))
        return bool(left)


def _proposal_of(store: Store, plan: PlanRecord | None) -> ProposalRecord | None:
    """The plan's last proposal, the only one that can be open."""
    return store.proposal(plan.plan_id, plan.proposals[-1]) if plan and plan.proposals else None


def _told(proposal: ProposalRecord, n: int, signature: Signature) -> bool:
    return any(
        e.kind == "signed" and (e.n, e.party, e.at) == (n, signature.party, signature.at)
        for e in proposal.events
    )


def _stored(folder: Path, party: Party, digest: str, trust: dict[str, Any]) -> Signature | None:
    """The party's signature when all three files are there and it verifies over ``digest``
    with the key the party's root certifies, the key its statement names."""
    certificate, _ = pv.read_certificate(folder / f"{party}.cert")
    try:
        text = (folder / f"{party}.sig").read_bytes().decode("ascii")
        said = from_json(Signature, json.loads((folder / f"{party}.json").read_bytes()))
        key = certified_key(certificate, party, trust)
        if len(text) > MAX_SIGNATURE:  # the box refuses the file
            return None
        verify_signature(key, text.strip(), "plan-bundle", {"plan_digest": digest})
    except (OSError, RecursionError, *NOT_VALID):
        return None
    agrees = (said.party, said.by.party, said.digest, said.signing_key)
    return said if agrees == (party, party, digest, key) else None


def _issued_to(settings: Settings, person: Person, signing_key: str) -> bool:
    """Whether this server certified the key for this member. The browser keeps one key a
    party, so without this a second member would sign under the first one's certificate."""
    try:
        lines = pv.issued_log(settings).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and (
            entry.get("signing_key"),
            entry.get("party"),
            entry.get("username"),
        ) == (signing_key, person.party, person.username):
            return True
    return False
