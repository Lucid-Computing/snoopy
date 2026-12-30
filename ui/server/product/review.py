"""Proposals and their reviews: the state of a version, whose move it is, comments, requests
for changes, and what a new build does to them."""

from __future__ import annotations

import secrets
from collections.abc import Collection, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, get_args

from server.product import code
from server.product.models import (
    Agreed,
    Closed,
    Comment,
    CommitRecord,
    Event,
    Party,
    PendingComment,
    PendingReview,
    Person,
    PlanRecord,
    ProposalRecord,
    RequestRecord,
    ReviewPass,
    Signature,
    ThreadRecord,
    VersionRef,
)
from server.product.store import Refused, Store, stamp

if TYPE_CHECKING:
    from server.product.build import Built

State = Literal["nobody", "lab", "auditor", "requested", "agreed"]
PARTIES: tuple[Party, ...] = get_args(Party)

MAX_VERSIONS = 500  # a plan
MAX_COMMENTS = 500  # a proposal: comments, replies and what reviews said
MAX_BODY = 8_000  # characters


# ---------------------------------------------------------------- the state of a version


@dataclass(frozen=True)
class VersionState:
    """Worked out from what is stored, never stored. That a version cannot be shown is not
    here: ``context.side`` finds it, and it is drawn over any of these."""

    kind: Literal["proposed", "changes", "agreed", "was_agreed", "replaced", "ended"]
    signed: frozenset[Party]  # parties with a stored ``signed`` event on it
    agreed_at: str | None  # kinds agreed, was_agreed
    replaced_by: int | None  # kinds was_agreed, replaced
    replaced_at: str | None
    request: RequestRecord | None  # the open one; else the last one on this version
    back_to: int | None  # kind ended: the agreed version the lab went back to
    ended_at: str | None


def proposal_of(proposals: Sequence[ProposalRecord], n: int) -> ProposalRecord | None:
    """The newest proposal that holds this version."""
    holding = [proposal for proposal in proposals if n in proposal.versions]
    return max(holding, key=lambda proposal: proposal.n, default=None)


def open_request(proposal: ProposalRecord | None, n: int) -> RequestRecord | None:
    """The request that stops version ``n``: while it is open nobody signs."""
    if proposal is None:
        return None
    return next((q for q in proposal.requests if q.n == n and q.state == "open"), None)


def _replacement(proposal: ProposalRecord, n: int) -> Event | None:
    """The arrival that took the place of version ``n``, since it was last proposed."""
    after = None
    for event in proposal.events:
        if event.kind in ("version", "back"):
            if event.n == n:
                after = None
            elif event.replaces == n:
                after = event
    return after


def version_state(plan: PlanRecord, proposals: Sequence[ProposalRecord], n: int) -> VersionState:
    """The state of version ``n``: worked out here, never stored. The first rule that matches."""
    proposal = proposal_of(proposals, n)
    signed = frozenset(
        event.party
        for one in proposals
        for event in one.events
        if event.kind == "signed" and event.n == n and event.party
    )
    asked = [q for one in sorted(proposals, key=lambda p: p.n) for q in one.requests if q.n == n]
    request = open_request(proposal, n) or (asked[-1] if asked else None)

    def state(kind: Any, **more: Any) -> VersionState:
        given: dict[str, Any] = dict.fromkeys(
            ("agreed_at", "replaced_by", "replaced_at", "back_to", "ended_at")
        )
        return VersionState(kind=kind, signed=signed, request=request, **(given | more))

    for i, agreed in enumerate(plan.agreed):
        if agreed.n != n:
            continue
        if i + 1 == len(plan.agreed):
            return state("agreed", agreed_at=agreed.at)
        later = plan.agreed[i + 1]
        return state("was_agreed", agreed_at=agreed.at, replaced_by=later.n, replaced_at=later.at)
    if proposal is None:  # its proposal cannot be read
        return state("proposed" if n == plan.current else "replaced")
    closed = proposal.closed
    if closed is not None and closed.why == "reverted" and n == proposal.current:
        return state("ended", back_to=closed.n, ended_at=closed.at)
    if n != proposal.current or (closed is not None and closed.n != n):
        after = _replacement(proposal, n)
        return state(
            "replaced",
            replaced_by=after.n if after else None,
            replaced_at=after.at if after else None,
        )
    if open_request(proposal, n) is not None:
        return state("changes")
    return state("proposed")


# ---------------------------------------------------------------- whose move it is


@dataclass(frozen=True)
class Standing:
    n: int
    state: State
    signatures: dict[Party, Signature | None]  # only signatures that verify now
    stale: dict[Party, bool]  # a signature is stored but no longer verifies
    request: RequestRecord | None  # the open one on this version
    earlier: dict[Party, int | None]  # the newest replaced version this party signed
    waits_on: tuple[Party, ...]


def standing(
    plan: PlanRecord, proposal: ProposalRecord, signatures: Mapping[Party, Signature | None]
) -> Standing:
    """The standing of the proposal's current version. ``signatures`` is what
    ``Signing.signatures`` gives for it. ``stale`` and ``earlier`` come from the proposal's
    ``signed`` events: an event without a signature that verifies is a stale one.

    An agreement is recorded once and not undone: a version in ``plan.agreed`` stands as
    agreed also when a root key changed since. An open request stops it, whoever has signed.
    Nothing waits on anyone in a closed proposal."""
    n = proposal.current
    held = {party: signatures.get(party) for party in PARTIES}
    signed = {
        party: [e.n for e in proposal.events if e.kind == "signed" and e.party == party and e.n]
        for party in PARTIES
    }
    request = open_request(proposal, n)
    waits_on: tuple[Party, ...]
    state: State
    if all(held.values()) or any(agreed.n == n for agreed in plan.agreed):
        state, waits_on = "agreed", ()
    elif request is not None:
        state, waits_on = "requested", ("lab",)
    elif held["auditor"]:
        state, waits_on = "auditor", ("lab",)
    elif held["lab"]:
        state, waits_on = "lab", ("auditor",)
    else:
        state, waits_on = "nobody", ("lab", "auditor")
    return Standing(
        n=n,
        state=state,
        signatures=held,
        stale={party: held[party] is None and n in signed[party] for party in PARTIES},
        request=request,
        earlier={
            party: max((m for m in signed[party] if m != n), default=None) for party in PARTIES
        },
        waits_on=() if proposal.closed else waits_on,
    )


# ---------------------------------------------------------------- a new build


def add_event(proposal: ProposalRecord, kind: str, at: str, **what: Any) -> ProposalRecord:
    """The proposal with one more event, whose id is the next free one."""
    last = max((int(event.id[1:]) for event in proposal.events), default=0)
    event = Event(id=f"e{last + 1}", at=at, kind=kind, **what)  # type: ignore[arg-type]
    return replace(proposal, events=(*proposal.events, event))


def _agreed_since(plan: PlanRecord, version: VersionRef) -> bool:
    """Whether another version was agreed after this one was built. A later version was, for
    certain. For an earlier one the times decide, and an equal second counts as after: a
    doubt must not bring a signature back."""
    built = datetime.fromisoformat(version.built)
    return any(
        agreed.n > version.n or datetime.fromisoformat(agreed.at) >= built for agreed in plan.agreed
    )


def _without_lost_versions(plan: PlanRecord, proposal: ProposalRecord) -> ProposalRecord:
    """A crash after the proposal was written and before the plan was leaves a version here that
    the plan does not know. The check that follows builds it again under the same number."""
    known = {version.n for version in plan.versions}
    if known.issuperset(proposal.versions):
        return proposal
    return replace(
        proposal,
        versions=tuple(n for n in proposal.versions if n in known),
        current=plan.current,
        events=tuple(event for event in proposal.events if event.n is None or event.n in known),
        requests=tuple(
            # The version that answered it is not there: it is open again.
            replace(q, state="open", ended_at=None, ended_how="", answered_by=None)
            if q.answered_by is not None and q.answered_by not in known
            else q
            for q in proposal.requests
        ),
    )


def _end_request(proposal: ProposalRecord, at: str, **how: Any) -> ProposalRecord:
    """The proposal, its open request closed by what arrived."""
    return replace(
        proposal,
        requests=tuple(
            replace(q, ended_at=at, **how) if q.state == "open" else q for q in proposal.requests
        ),
    )


def apply(
    plan: PlanRecord,
    proposal: ProposalRecord | None,
    built: Built,
    commit: CommitRecord,
    signed: Collection[int] = (),
) -> tuple[PlanRecord, ProposalRecord | None]:
    """The table of 3.6: the plan and its open proposal after this build. Pure. ``proposal`` is
    the open proposal or None; the times are ``commit.seen``; ``signed`` is
    ``Store.signed(plan_id)``, which decides whether an old version may come back.

    ``head``, ``failing``, ``current``, ``versions`` and ``proposals`` are set here; ``check`` is
    the caller's. A plan being connected has no version and ``current`` 0. The proposal given
    back is to be saved; it is closed when the build took the proposal away.
    Refused("too_many_versions") for a new version above the limit."""
    if proposal is not None and proposal.closed:
        proposal = None
    if proposal is not None:
        proposal = _without_lost_versions(plan, proposal)
    plan = replace(plan, head=commit.sha, failing=None)
    at, by_number = commit.seen, {version.n: version for version in plan.versions}
    current = by_number.get(plan.current)
    if current is not None and current.digest == built.digest:
        return plan, proposal
    known = next((v for v in plan.versions if v.digest == built.digest), None)

    if known is not None:
        was_agreed = any(agreed.n == known.n for agreed in plan.agreed)
        if was_agreed or (known.n in signed and _agreed_since(plan, known)):
            # Its signatures exist already: were it proposed again, the lab alone could
            # replace the agreed version.
            if proposal is not None:
                proposal = add_event(
                    proposal, "reverted", at, n=known.n, commit=commit.sha, author=commit.author
                )
                proposal = _end_request(proposal, at, state="ended", ended_how="reverted")
                proposal = replace(proposal, closed=Closed(at=at, why="reverted", n=known.n))
            return replace(plan, current=known.n), proposal
        n, kind = known.n, "back"
    else:
        if len(plan.versions) >= MAX_VERSIONS:
            raise Refused("too_many_versions")
        n, kind = max(by_number, default=0) + 1, "version"
        ref = VersionRef(n=n, digest=built.digest, commit=commit.sha, built=at)
        plan = replace(plan, versions=(*plan.versions, ref))

    plan = replace(plan, current=n)
    replaces = proposal.current if proposal is not None else None
    if proposal is None:
        proposal = ProposalRecord(
            n=max(plan.proposals, default=0) + 1,
            opened=at,
            title=commit.subject,
            description=commit.body,
            author=commit.author,
            base=plan.agreed[-1].n if plan.agreed else None,
            versions=(),
            current=n,
            closed=None,
            events=(),
            threads=(),
            reviews=(),
            requests=(),
        )
        plan = replace(plan, proposals=(*plan.proposals, proposal.n))
    if n == replaces:  # written already, by a check that did not get as far as the plan
        return plan, proposal
    proposal = _end_request(proposal, at, state="answered", ended_how="version", answered_by=n)
    proposal = replace(
        proposal,
        versions=proposal.versions if n in proposal.versions else (*proposal.versions, n),
        current=n,
    )
    return plan, add_event(
        proposal, kind, at, n=n, commit=commit.sha, author=commit.author, replaces=replaces
    )


# ---------------------------------------------------------------- comments and reviews


def _text(body: str) -> str:
    """What was typed. A form sends its line ends as CR LF; they are stored as LF."""
    body = body.replace("\r\n", "\n")
    if not body.strip():
        raise Refused("empty")
    if len(body) > MAX_BODY:
        raise Refused("too_long")
    return body


def _overall(body: str) -> str:
    """The overall comment of a review. It may be empty."""
    return _text(body) if body.strip() else ""


def written(proposal: ProposalRecord) -> int:
    """How many comments a proposal holds, of the ``MAX_COMMENTS`` it may."""
    return (
        sum(event.kind == "comment" for event in proposal.events)
        + sum(bool(review.body) for review in proposal.reviews)
        + sum(len(thread.comments) for thread in proposal.threads)
    )


def _next(letter: str, ids: Iterable[str]) -> str:
    """The next free id: "t3" after "t1" and "t2"."""
    return f"{letter}{max((int(one[1:]) for one in ids), default=0) + 1}"


def _range(first: int | None, line: int) -> int | None:
    """The first line of a range that ends at ``line``; None for that line alone. Both are of
    the version commented on, in one file: ``line`` is known to be there, so what comes before
    it is too."""
    if first is None or first == line:
        return None
    if not 1 <= first < line:
        raise Refused("no_range")
    return first


class Reviews:
    """What people say of a version. ``n`` is a version's number in every act. Each raises
    store.Refused with: closed (its proposal has ended), replaced, unfinished, empty, too_long,
    full, no_line, no_range, no_thread. Those of a review also with: no_review (none is in
    progress), no_comment, no_request, outcome_off, nothing_said, not_this_way."""

    def __init__(self, store: Store) -> None:
        self.store = store

    def _lock(self, plan_id: str) -> AbstractContextManager[None]:
        return self.store.lock(plan_id)

    def _open(self, plan_id: str, n: int, comments: int = 1) -> ProposalRecord:
        """The proposal of this version, when the version takes acts and there is room for this
        many more comments. Refused("unfinished") while the plan lacks the version: a check
        stopped half way, and the next one builds it again, without what was said of it."""
        proposals = self.store.proposals(plan_id)
        proposal = proposal_of(proposals, n)
        if proposal is None or proposal.closed:
            raise Refused("closed")
        if n != proposal.current:
            raise Refused("replaced")
        plan = self.store.plan(plan_id)
        if plan is None or n != plan.current:
            raise Refused("unfinished")
        if comments and written(proposal) + comments > MAX_COMMENTS:
            raise Refused("full")
        return proposal

    def comment(self, plan_id: str, n: int, person: Person, body: str) -> None:
        """On the version as a whole, posted at once, by either organisation."""
        body = _text(body)
        with self._lock(plan_id):
            proposal = self._open(plan_id, n)
            self.store.save_proposal(
                plan_id, add_event(proposal, "comment", self._now(), n=n, by=person, body=body)
            )

    def line(
        self,
        plan_id: str,
        n: int,
        person: Person,
        file: str,
        line: int,
        body: str,
        first: int | None = None,
    ) -> ThreadRecord:
        """A line comment posted at once: the lab's. ``first``: where a range that ends at
        ``line`` begins. The line's text is read from the version, never taken from the
        browser."""
        body = _text(body)
        with self._lock(plan_id):
            proposal = self._open(plan_id, n)
            thread = ThreadRecord(
                id=self._thread_id(plan_id),
                file=file,
                line=line,
                text=self._line_of(plan_id, n, file, line),
                n=n,
                open=True,
                comments=(self._comment(proposal, person, body),),
                first=_range(first, line),
            )
            proposal = replace(proposal, threads=(*proposal.threads, thread))
            self.store.save_proposal(
                plan_id,
                add_event(proposal, "thread", self._now(), n=n, by=person, thread=thread.id),
            )
            return thread

    def reply(self, plan_id: str, n: int, person: Person, thread: str, body: str) -> None:
        """In a resolved thread too; it stays resolved. A reply is in its thread only: the
        discussion has no event for it."""
        body = _text(body)
        with self._lock(plan_id):
            proposal = self._open(plan_id, n)
            found = self._thread(proposal, thread)
            said = self._comment(proposal, person, body)
            found = replace(found, comments=(*found.comments, said))
            self.store.save_proposal(plan_id, self._with(proposal, found))

    def resolve(self, plan_id: str, n: int, person: Person, thread: str) -> None:
        """A thread resolved already stays as it is."""
        with self._lock(plan_id):
            proposal = self._open(plan_id, n, comments=0)
            found = self._thread(proposal, thread)
            if not found.open:
                return
            proposal = self._with(proposal, replace(found, open=False))
            self.store.save_proposal(
                plan_id,
                add_event(proposal, "resolved", self._now(), n=n, by=person, thread=thread),
            )

    # ---- the auditor's review, private until it is finished

    def start(
        self,
        plan_id: str,
        n: int,
        person: Person,
        file: str | None = None,
        line: int | None = None,
        body: str | None = None,
        first: int | None = None,
    ) -> PendingReview:
        """With its first comment, or without one. A review in progress already goes on."""
        commented = file is not None
        text = _text(body or "") if commented else ""
        with self._lock(plan_id):
            now = self._own(plan_id, n, person)
            held = len(now.comments) if now is not None else 0
            self._open(plan_id, n, comments=held + commented)
            if now is None:
                now = PendingReview(
                    token=secrets.token_hex(16), n=n, by=person, started=self._now(), comments=()
                )
            elif not commented:
                return now
            if file is not None:
                now = self._more(plan_id, now, file, line or 0, text, first)
            self.store.save_pending(plan_id, now)
            return now

    def add(
        self,
        plan_id: str,
        n: int,
        person: Person,
        file: str,
        line: int,
        body: str,
        first: int | None = None,
    ) -> PendingComment:
        body = _text(body)
        with self._lock(plan_id):
            now = self._in_progress(plan_id, n, person)
            self._open(plan_id, n, comments=len(now.comments) + 1)
            now = self._more(plan_id, now, file, line, body, first)
            self.store.save_pending(plan_id, now)
            return now.comments[-1]

    def edit(self, plan_id: str, n: int, person: Person, comment_id: str, body: str) -> None:
        """Also in a review left on a version that was replaced: nobody else sees it."""
        body = _text(body)
        with self._lock(plan_id):
            now = self._in_progress(plan_id, n, person)
            if all(one.id != comment_id for one in now.comments):
                raise Refused("no_comment")
            comments = tuple(
                replace(one, body=body) if one.id == comment_id else one for one in now.comments
            )
            self.store.save_pending(plan_id, replace(now, comments=comments))

    def drop(self, plan_id: str, n: int, person: Person, comment_id: str) -> None:
        with self._lock(plan_id):
            now = self._in_progress(plan_id, n, person)
            comments = tuple(one for one in now.comments if one.id != comment_id)
            if len(comments) == len(now.comments):
                raise Refused("no_comment")
            self.store.save_pending(plan_id, replace(now, comments=comments))

    def finish(self, plan_id: str, n: int, person: Person, outcome: str, body: str) -> ReviewPass:
        """``outcome``: comment or changes. Approving is ``Signing.sign(review=...)``. The
        proposal is written once, with everything the review says, and the review in progress
        goes after it: a crash between the two leaves one that ``recover`` drops.

        A review left on a version that was replaced, agreed or given up can still be sent as
        comments. It decides nothing there."""
        body = _overall(body)
        with self._lock(plan_id):
            now = self._in_progress(plan_id, n, person)
            proposals = self.store.proposals(plan_id)
            proposal = proposal_of(proposals, n)
            plan = self.store.plan(plan_id)
            if plan is None or proposal is None:
                raise Refused("closed")
            if all(ref.n != n for ref in plan.versions):
                raise Refused("unfinished")
            if outcome == "changes":
                self._open(plan_id, n, comments=0)
                signed = self.store.signed_by(plan_id, n)
                if open_request(proposal, n) is not None or person.party in signed:
                    raise Refused("outcome_off")
            elif outcome != "comment":
                raise Refused("not_this_way")
            if not body and (outcome == "changes" or not now.comments):
                raise Refused("nothing_said")
            at = self._now()
            proposal, done = self.published(plan_id, proposal, now, outcome, body, at)
            if outcome == "changes":
                asked = RequestRecord(
                    id=_next("q", (q.id for q in proposal.requests)),
                    n=n,
                    review=done.id,
                    by=person,
                    at=at,
                    state="open",
                )
                proposal = replace(proposal, requests=(*proposal.requests, asked))
            self.store.save_proposal(plan_id, proposal)
            self.store.drop_pending(plan_id, n, person)
            return done

    def discard(self, plan_id: str, n: int, person: Person) -> int:
        """How many pending comments went."""
        with self._lock(plan_id):
            now = self._in_progress(plan_id, n, person)
            self.store.drop_pending(plan_id, n, person)
            return len(now.comments)

    def withdraw(self, plan_id: str, n: int, person: Person, request_id: str) -> None:
        """By any member of the auditor. A request withdrawn already stays as it is."""
        with self._lock(plan_id):
            proposal = self._open(plan_id, n, comments=0)
            asked = next((q for q in proposal.requests if (q.id, q.n) == (request_id, n)), None)
            if asked is None:
                raise Refused("no_request")
            if asked.state != "open":
                return
            at = self._now()
            ended = replace(
                asked, state="withdrawn", ended_at=at, ended_by=person, ended_how="withdrew"
            )
            requests = tuple(ended if q.id == asked.id else q for q in proposal.requests)
            proposal = replace(proposal, requests=requests)
            self.store.save_proposal(
                plan_id, add_event(proposal, "withdrew", at, n=n, by=person, request=asked.id)
            )

    def published(
        self,
        plan_id: str,
        proposal: ProposalRecord,
        pending: PendingReview,
        outcome: str,
        body: str,
        at: str,
    ) -> tuple[ProposalRecord, ReviewPass]:
        """The proposal with this review finished: its line comments as threads, its overall
        comment, its event. Nothing is written: the caller saves the whole at once.
        Refused("full") without the room."""
        if written(proposal) + len(pending.comments) + bool(body) > MAX_COMMENTS:
            raise Refused("full")
        review = _next("r", (one.id for one in proposal.reviews))
        number = int(self._thread_id(plan_id)[1:])
        threads: list[str] = []
        for i, one in enumerate(pending.comments):
            thread = ThreadRecord(
                id=f"t{number + i}",
                file=one.file,
                line=one.line,
                text=one.text,
                n=pending.n,
                open=True,
                comments=(self._comment(proposal, pending.by, one.body, at),),
                review=review,
                first=one.first,
            )
            threads.append(thread.id)
            proposal = replace(proposal, threads=(*proposal.threads, thread))
        done = ReviewPass(
            id=review,
            n=pending.n,
            by=pending.by,
            started=pending.started,
            finished=at,
            outcome=outcome,  # type: ignore[arg-type]
            body=body,
            threads=tuple(threads),
            token=pending.token,
        )
        proposal = replace(proposal, reviews=(*proposal.reviews, done))
        proposal = add_event(proposal, "reviewed", at, n=pending.n, by=pending.by, review=review)
        return proposal, done

    def _own(self, plan_id: str, n: int, person: Person) -> PendingReview | None:
        """This person's review in progress. One that was sent already, whose file a crash
        left, goes: it must not be sent twice."""
        now = self.store.pending(plan_id, n, person)
        if now is None:
            return None
        sent = {review.token for p in self.store.proposals(plan_id) for review in p.reviews}
        if now.token in sent:
            self.store.drop_pending(plan_id, n, person)
            return None
        return now

    def _in_progress(self, plan_id: str, n: int, person: Person) -> PendingReview:
        now = self._own(plan_id, n, person)
        if now is None:
            raise Refused("no_review")
        return now

    def _more(
        self,
        plan_id: str,
        now: PendingReview,
        file: str,
        line: int,
        body: str,
        first: int | None,
    ) -> PendingReview:
        one = PendingComment(
            id=_next("c", (c.id for c in now.comments)),
            at=self._now(),
            file=file,
            line=line,
            text=self._line_of(plan_id, now.n, file, line),
            body=body,
            first=_range(first, line),
        )
        return replace(now, comments=(*now.comments, one))

    # ---- parts

    def _now(self) -> str:
        return stamp(self.store.now())

    def _line_of(self, plan_id: str, n: int, file: str, line: int) -> str:
        lines = code.split(self.store.source(plan_id, n).get(file, ""))  # as the page counts them
        if not 1 <= line <= len(lines):
            raise Refused("no_line")
        return lines[line - 1]

    def _thread_id(self, plan_id: str) -> str:
        """Free in the whole plan, so that an address names one thread."""
        return _next("t", (t.id for p in self.store.proposals(plan_id) for t in p.threads))

    def _comment(
        self, proposal: ProposalRecord, person: Person, body: str, at: str | None = None
    ) -> Comment:
        said = (comment.id for thread in proposal.threads for comment in thread.comments)
        return Comment(id=_next("c", said), at=at or self._now(), by=person, body=body)

    @staticmethod
    def _thread(proposal: ProposalRecord, thread: str) -> ThreadRecord:
        for found in proposal.threads:
            if found.id == thread:
                return found
        raise Refused("no_thread")

    @staticmethod
    def _with(proposal: ProposalRecord, thread: ThreadRecord) -> ProposalRecord:
        return replace(
            proposal,
            threads=tuple(thread if t.id == thread.id else t for t in proposal.threads),
        )


def agree(plan: PlanRecord, proposal: ProposalRecord, at: str) -> tuple[PlanRecord, ProposalRecord]:
    """The proposal's current version is agreed at this moment: both signatures verify. Pure."""
    n = proposal.current
    if proposal.closed is None:
        proposal = add_event(proposal, "agreed", at, n=n)
        proposal = replace(proposal, closed=Closed(at=at, why="agreed", n=n))
    if all(agreed.n != n for agreed in plan.agreed):
        plan = replace(plan, agreed=(*plan.agreed, Agreed(n=n, at=at)))
    return plan, proposal
