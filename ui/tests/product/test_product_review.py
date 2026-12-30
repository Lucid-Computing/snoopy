"""What a build does to a proposal, the state of a version, whose move it is, and what people
write. ``apply``, ``version_state`` and ``standing`` are pure: their
tests make records and touch no disk."""

# ruff: noqa: F811  (the fixture store is imported)

import threading
from dataclasses import replace

import pytest
from conftest import INES, SAMIR
from test_product_store import (
    ID,
    commit_record,
    connect,
    create,
    new_plan,
    push,
    sha,
    store,  # noqa: F401  (a fixture)
    tree,
)

from server.product import review as rules
from server.product.models import (
    Agreed,
    Closed,
    Event,
    PendingComment,
    Person,
    RequestRecord,
    ReviewPass,
    Signature,
)
from server.product.review import Reviews, apply, proposal_of, standing, version_state
from server.product.store import Refused


def other_plan(built, letter: str):
    """A build with a digest of its own: ``apply`` looks at nothing else in it."""
    return replace(built(1), digest="sha256:" + letter * 64)


class History:
    """A plan and its proposals in memory, moved by builds and agreements."""

    def __init__(self, store, built):
        self.store, self.built = store, built
        self.plan, self.proposal, self.number = new_plan(store), None, 0
        self.ended = []  # the proposals before the last one

    def build(self, letter: str, signed=(), tick: float = 60):
        self.store.now.tick(tick)
        self.number += 1
        commit = commit_record(self.store, self.number, f"Commit {self.number}")
        last = self.proposal if self.proposal and not self.proposal.closed else None
        self.plan, proposal = apply(
            self.plan, last, other_plan(self.built, letter), commit, frozenset(signed)
        )
        if proposal and self.proposal and proposal.n != self.proposal.n:
            self.ended.append(self.proposal)
        self.proposal = proposal or self.proposal
        return proposal

    def agree(self, tick: float = 60):
        self.store.now.tick(tick)
        at = rules.stamp(self.store.now())
        self.plan, self.proposal = rules.agree(self.plan, self.proposal, at)

    def state(self, n: int):
        proposals = [*self.ended, *([self.proposal] if self.proposal else [])]
        return version_state(self.plan, proposals, n)

    def ask(self, n: int, tick: float = 60):
        """The auditor asks for changes on version ``n``, as a finished review does."""
        self.store.now.tick(tick)
        at, k = rules.stamp(self.store.now()), len(self.proposal.requests) + 1
        done = ReviewPass(f"r{k}", n, SAMIR, at, at, "changes", "Say more.", (), "a" * 32)
        request = RequestRecord(f"q{k}", n, done.id, SAMIR, at, "open")
        proposal = replace(
            self.proposal,
            reviews=(*self.proposal.reviews, done),
            requests=(*self.proposal.requests, request),
        )
        self.proposal = rules.add_event(proposal, "reviewed", at, n=n, by=SAMIR, review=done.id)


@pytest.fixture
def history(store, built):
    return History(store, built)


def kinds(proposal):
    return [(event.kind, event.n) for event in proposal.events]


# ---------------------------------------------------------------- a new build


def test_the_first_build_opens_the_first_proposal(history):
    proposal = history.build("a")
    plan = history.plan
    assert (plan.current, plan.head, plan.failing, plan.proposals) == (1, sha(1), None, (1,))
    assert [(v.n, v.commit, v.built) for v in plan.versions] == [
        (1, sha(1), "2026-12-29T10:13:00Z")
    ]
    assert (proposal.n, proposal.base, proposal.versions, proposal.current) == (1, None, (1,), 1)
    assert (proposal.title, proposal.author, proposal.closed) == ("Commit 1", "Ines Moreau", None)
    assert proposal.events == (
        Event("e1", "2026-12-29T10:13:00Z", "version", n=1, commit=sha(1), author="Ines Moreau"),
    )


def test_the_same_plan_makes_no_version_and_clears_a_failure(history):
    before = history.build("a")
    history.plan = replace(history.plan, failing=sha(9), head=sha(9))
    assert history.build("a") == before
    assert history.plan.failing is None and history.plan.head == sha(2)
    assert len(history.plan.versions) == 1


def test_a_new_version_joins_the_open_proposal_and_keeps_its_comments(history):
    history.build("a")
    asked = rules.add_event(history.proposal, "comment", "2026-12-29T10:14:00Z", by=SAMIR, body="?")
    history.proposal = asked
    proposal = history.build("b")
    assert (proposal.n, proposal.versions, proposal.current, proposal.base) == (1, (1, 2), 2, None)
    assert proposal.title == "Commit 1"  # the commit that opened it
    assert kinds(proposal) == [("version", 1), ("comment", None), ("version", 2)]
    assert proposal.events[-1].replaces == 1
    assert history.plan.current == 2 and history.plan.proposals == (1,)


def test_after_an_agreement_the_next_version_opens_a_proposal_against_it(history):
    history.build("a")
    history.agree()
    assert history.plan.agreed == (Agreed(1, "2026-12-29T10:14:00Z"),)
    assert history.proposal.closed == Closed("2026-12-29T10:14:00Z", "agreed", 1)
    assert kinds(history.proposal)[-1] == ("agreed", 1)
    proposal = history.build("b")
    assert (proposal.n, proposal.base, proposal.current, proposal.closed) == (2, 1, 2, None)
    assert history.plan.proposals == (1, 2) and history.plan.agreed[-1].n == 1


@pytest.mark.parametrize("signed", [(), (1,)])
def test_an_older_version_comes_back_while_nothing_was_agreed_since(history, signed):
    history.build("a")
    history.build("b")
    proposal = history.build("a", signed)
    assert (proposal.current, proposal.versions, proposal.closed) == (1, (1, 2), None)
    assert (proposal.events[-1].kind, proposal.events[-1].replaces) == ("back", 2)
    assert history.plan.current == 1 and len(history.plan.versions) == 2


def test_an_unsigned_older_version_may_come_back_after_an_agreement(history):
    for letter in "ab":
        history.build(letter)
    history.agree()
    proposal = history.build("a")
    assert (proposal.n, proposal.base, proposal.current, kinds(proposal)) == (
        2,
        2,
        1,
        [("back", 1)],
    )
    assert history.plan.current == 1 and history.plan.agreed[-1].n == 2


def test_a_version_agreed_before_never_comes_back(history):
    """The first rule against a rollback: both signatures of version 1 exist."""
    history.build("a")
    history.agree()
    history.build("b")
    history.agree()
    assert history.build("a", signed=(1, 2)) is None  # no proposal is open, none is opened
    assert history.plan.current == 1 and [a.n for a in history.plan.agreed] == [1, 2]
    assert history.plan.proposals == (1, 2)
    # The agreed version's own files give no proposal either.
    assert history.build("b", signed=(1, 2)) is None and history.plan.current == 2
    assert [a.n for a in history.plan.agreed] == [1, 2]


def test_going_back_to_the_agreed_version_ends_the_open_proposal(history):
    history.build("a")
    history.agree()
    history.build("b")
    proposal = history.build("a", signed=(1,))
    assert proposal.closed == Closed(rules.stamp(history.store.now()), "reverted", 1)
    assert kinds(proposal) == [("version", 2), ("reverted", 1)]
    assert proposal.events[-1].commit == sha(3) and proposal.current == 2
    assert history.plan.current == 1 and len(history.plan.agreed) == 1


def test_a_version_one_party_signed_does_not_come_back_after_a_later_agreement(history):
    """The second rule: the auditor signed version 2, version 3 was agreed, and the lab pushes
    version 2 again. Signing it would replace the agreed version without the auditor."""
    for letter in "abc":
        history.build(letter)
    history.agree()
    assert history.build("b", signed=(2, 3)) is None
    assert history.plan.current == 2 and [a.n for a in history.plan.agreed] == [3]
    history.build("d", signed=(2, 3))
    proposal = history.build("b", signed=(2, 3))  # nor out of an open proposal
    assert proposal.closed.why == "reverted" and proposal.closed.n == 2


def test_an_older_version_agreed_later_also_bars_the_way(history):
    """Version 1 can be agreed after version 2 was built. The number alone does not tell."""
    history.build("a")
    history.build("b")
    history.build("a")
    history.agree()
    assert history.plan.agreed[-1].n == 1
    assert history.build("b", signed=(1, 2)) is None
    assert history.plan.current == 2 and history.plan.proposals == (1,)


def test_an_agreement_before_the_version_was_built_does_not_bar_it(history):
    history.build("a")
    history.agree()
    history.build("b")
    history.build("c")
    proposal = history.build("b", signed=(1, 2))
    assert (proposal.closed, proposal.current) == (None, 2)


def test_an_agreement_in_the_second_of_the_build_bars_the_way(history):
    """Which came first cannot be told: the signature does not come back."""
    history.build("a")
    history.agree()
    history.build("b", tick=0)
    history.build("c")
    assert history.build("b", signed=(1, 2)).closed.why == "reverted"


def test_a_plan_keeps_a_limited_number_of_versions(history, monkeypatch):
    monkeypatch.setattr(rules, "MAX_VERSIONS", 2)
    history.build("a")
    history.build("b")
    with pytest.raises(Refused, match="too_many_versions"):
        history.build("c")
    assert history.build("a").current == 1  # one that exists may still come back


def test_a_check_done_again_after_a_crash_gives_the_same_proposal(history):
    """The proposal is written before the plan record. The next check starts from the old plan."""
    history.build("a")
    for letter in "ba":  # a new version, then an older one again
        plan = history.plan
        proposal = history.build(letter)
        after = history.plan
        history.plan = plan
        again = history.build(letter)
        assert (again.versions, again.current) == (proposal.versions, proposal.current)
        assert [e.kind for e in again.events] == [e.kind for e in proposal.events]
        assert [e.replaces for e in again.events] == [e.replaces for e in proposal.events]
        assert history.plan.current == after.current
        assert len(history.plan.versions) == len(after.versions)


# ---------------------------------------------------------------- whose move it is


def signature(person):
    return Signature(person.party, person, "2026-12-29T10:20:00Z", "sha256:", "k", "K7Q2", True)


def signed_event(proposal, person, n):
    return rules.add_event(
        proposal, "signed", "2026-12-29T10:20:00Z", n=n, party=person.party, by=person
    )


@pytest.mark.parametrize(
    "people, requested, state, waits_on",
    [
        ((), False, "nobody", ("lab", "auditor")),
        ((INES,), False, "lab", ("auditor",)),
        ((SAMIR,), False, "auditor", ("lab",)),
        ((INES, SAMIR), False, "agreed", ()),
        ((), True, "requested", ("lab",)),
        ((INES,), True, "requested", ("lab",)),
        ((SAMIR,), True, "requested", ("lab",)),  # a request is ended by an act, not guessed
        ((INES, SAMIR), True, "agreed", ()),
    ],
)
def test_the_table_of_standings(history, people, requested, state, waits_on):
    history.build("a")
    if requested:
        history.ask(1)
    for person in people:
        history.proposal = signed_event(history.proposal, person, 1)
    found = standing(history.plan, history.proposal, {p.party: signature(p) for p in people})
    assert (found.n, found.state, found.waits_on) == (1, state, waits_on)
    assert (found.request is not None) is requested
    assert found.signatures == {
        "lab": signature(INES) if INES in people else None,
        "auditor": signature(SAMIR) if SAMIR in people else None,
    }
    assert found.stale == {"lab": False, "auditor": False}
    assert found.earlier == {"lab": None, "auditor": None}


def test_a_new_version_answers_a_request_and_leaves_signatures_behind(history):
    history.build("a")
    history.ask(1)
    history.proposal = signed_event(history.proposal, INES, 1)
    proposal = history.build("b")
    (request,) = proposal.requests
    assert (request.state, request.ended_how, request.answered_by) == ("answered", "version", 2)
    assert request.ended_at == rules.stamp(history.store.now()) and request.ended_by is None
    found = standing(history.plan, proposal, {"lab": None, "auditor": None})
    assert (found.state, found.request) == ("nobody", None)
    assert found.earlier == {"lab": 1, "auditor": None}
    assert found.stale == {"lab": False, "auditor": False}


def test_a_signature_that_no_longer_verifies_is_stale_and_does_not_count(history):
    proposal = signed_event(history.build("a"), INES, 1)
    found = standing(history.plan, proposal, {"lab": None, "auditor": None})
    assert found.state == "nobody" and found.stale == {"lab": True, "auditor": False}


def test_an_agreement_stands_also_when_a_key_changed_since(history):
    history.build("a")
    history.proposal = signed_event(signed_event(history.proposal, INES, 1), SAMIR, 1)
    history.agree()
    found = standing(history.plan, history.proposal, {"lab": None, "auditor": None})
    assert (found.state, found.waits_on) == ("agreed", ())
    assert found.stale == {"lab": True, "auditor": True}


def test_nothing_waits_on_anyone_in_a_closed_proposal(history):
    history.build("a")
    history.agree()
    history.build("b")
    proposal = history.build("a")
    found = standing(history.plan, proposal, {"lab": signature(INES), "auditor": None})
    assert (found.n, found.state, found.waits_on) == (2, "lab", ())


# ---------------------------------------------------------------- the state of a version


def test_the_state_of_a_version_through_a_plans_life(history):
    history.build("a")
    first = history.plan.versions[0].built
    assert history.state(1).kind == "proposed" and history.state(1).request is None

    history.ask(1)
    asked = history.state(1)
    assert (asked.kind, asked.request.id, asked.signed) == ("changes", "q1", frozenset())

    history.build("b")
    replaced = history.state(1)
    assert (replaced.kind, replaced.replaced_by) == ("replaced", 2)
    assert replaced.replaced_at == history.plan.versions[1].built > first
    assert replaced.request.state == "answered"  # the last one on this version
    history.proposal = signed_event(history.proposal, INES, 2)
    assert (history.state(2).kind, history.state(2).signed) == ("proposed", {"lab"})

    history.agree()
    agreed = history.state(2)
    assert (agreed.kind, agreed.agreed_at) == ("agreed", history.plan.agreed[0].at)
    assert history.state(1).kind == "replaced"  # and stays so after the agreement

    history.build("c")
    assert (history.state(2).kind, history.state(3).kind) == ("agreed", "proposed")
    history.build("b", signed=(2,))  # back to the agreed version: the proposal ended
    ended = history.state(3)
    assert (ended.kind, ended.back_to) == ("ended", 2)
    assert ended.ended_at == rules.stamp(history.store.now())
    assert history.state(2).kind == "agreed"

    history.build("d")
    history.agree()
    was = history.state(2)
    assert (was.kind, was.replaced_by, was.agreed_at) == ("was_agreed", 4, agreed.agreed_at)
    assert was.replaced_at == history.state(4).agreed_at


def test_a_version_that_comes_back_is_proposed_again(history):
    history.build("a")
    history.build("b")
    history.build("a")
    assert history.state(1).kind == "proposed" and history.state(1).replaced_by is None
    assert (history.state(2).kind, history.state(2).replaced_by) == ("replaced", 1)


def test_a_version_in_two_proposals_takes_the_state_of_the_newest(history):
    for letter in "ab":
        history.build(letter)
    history.agree()
    history.build("a")
    proposals = [*history.ended, history.proposal]
    assert proposal_of(proposals, 1).n == 2 and proposal_of(proposals, 2).n == 1
    assert proposal_of(proposals, 9) is None
    assert history.state(1).kind == "proposed"


def test_a_version_whose_proposal_cannot_be_read_still_has_a_state(history):
    history.build("a")
    history.build("b")
    assert version_state(history.plan, [], 2).kind == "proposed"
    assert version_state(history.plan, [], 1).kind == "replaced"


def test_going_back_to_the_agreed_version_ends_an_open_request(history):
    history.build("a")
    history.agree()
    history.build("b")
    history.ask(2)
    proposal = history.build("a", signed=(1,))
    (request,) = proposal.requests
    assert (request.state, request.ended_how, request.answered_by) == ("ended", "reverted", None)


def test_a_request_whose_answer_was_lost_in_a_crash_is_open_until_it_is_answered_again(history):
    history.build("a")
    history.ask(1)
    plan = history.plan
    history.build("b")
    history.plan = plan  # the proposal was written, the plan was not
    assert history.build("a").requests[0].state == "open"  # and version 1 is pushed again
    proposal = history.build("b")
    assert (proposal.requests[0].state, proposal.requests[0].answered_by) == ("answered", 2)


# ---------------------------------------------------------------- comments


@pytest.fixture
def reviews(store, built):
    connect(store, built(1))
    return Reviews(store)


def stored(reviews, n=1):
    return reviews.store.proposal(ID, n)


def refused(code, act, *args):
    with pytest.raises(Refused) as error:
        act(*args)
    assert error.value.code == code


def test_a_comment_is_stored_as_typed_with_its_author_and_time(reviews, clock):
    clock.tick()
    reviews.comment(ID, 1, SAMIR, "  Why 0.7?\r\n\r\n<b>x</b> \u00e9 \U0001f600 ")
    event = stored(reviews).events[-1]
    assert (event.id, event.kind, event.by, event.n) == ("e2", "comment", SAMIR, 1)
    assert event.body == "  Why 0.7?\n\n<b>x</b> \u00e9 \U0001f600 "
    assert event.at == "2026-12-29T10:13:00Z"


def test_a_line_comment_keeps_the_line_as_the_version_has_it(reviews, built):
    line = built(1).files["steps/summary.py"].splitlines()[9]
    made = reviews.line(ID, 1, INES, "steps/summary.py", 10, "Which sessions?")
    thread = stored(reviews).threads[0]
    assert made == thread and thread.review is None  # posted at once, by no review
    assert (thread.id, thread.file, thread.line, thread.text, thread.n, thread.open) == (
        "t1",
        "steps/summary.py",
        10,
        line,
        1,
        True,
    )
    assert [(c.id, c.by, c.body) for c in thread.comments] == [("c1", INES, "Which sessions?")]
    event = stored(reviews).events[-1]
    assert (event.kind, event.thread, event.by, event.n) == ("thread", "t1", INES, 1)


def test_a_thread_is_answered_and_resolved_by_either_organisation(reviews):
    name = reviews.line(ID, 1, SAMIR, "plan.yaml", 1, "One").id
    other = reviews.line(ID, 1, SAMIR, "plan.yaml", 1, "Two").id
    reviews.reply(ID, 1, INES, name, "Three")
    reviews.resolve(ID, 1, INES, name)
    reviews.resolve(ID, 1, SAMIR, name)  # already: nothing more is written
    reviews.reply(ID, 1, SAMIR, name, "Four")
    first, second = stored(reviews).threads
    assert (name, other, first.open, second.open) == ("t1", "t2", False, True)
    assert [(c.id, c.by.name, c.body) for c in first.comments] == [
        ("c1", "Samir Haddad", "One"),
        ("c3", "Ines Moreau", "Three"),
        ("c4", "Samir Haddad", "Four"),
    ]
    assert [(e.kind, e.thread, e.by and e.by.party) for e in stored(reviews).events[1:]] == [
        ("thread", "t1", "auditor"),
        ("thread", "t2", "auditor"),
        ("resolved", "t1", "lab"),
    ]


def test_a_thread_needs_a_line_of_a_file_of_the_plan(reviews, built):
    lines = len(built(1).files["plan.yaml"].splitlines())
    for file, line in (
        ("plan.yaml", 0),
        ("plan.yaml", -1),
        ("plan.yaml", lines + 1),
        ("plan.json", 1),
        ("demo/results.json", 1),
        ("../plan.json", 1),
    ):
        refused("no_line", reviews.line, ID, 1, INES, file, line, "x")
    reviews.line(ID, 1, INES, "plan.yaml", lines, "The last line")
    refused("no_thread", reviews.reply, ID, 1, INES, "t9", "x")
    refused("no_thread", reviews.resolve, ID, 1, INES, "t9")


def acts(reviews, body="x", n=1):
    return {
        "comment": lambda: reviews.comment(ID, n, SAMIR, body),
        "line": lambda: reviews.line(ID, n, INES, "plan.yaml", 1, body),
        "reply": lambda: reviews.reply(ID, n, SAMIR, "t1", body),
    }


def every(reviews, n=1):
    return acts(reviews, n=n) | {"resolve": lambda: reviews.resolve(ID, n, INES, "t1")}


@pytest.mark.parametrize("act", ["comment", "line", "reply"])
def test_a_text_has_a_size_and_a_refusal_writes_nothing(reviews, act):
    reviews.line(ID, 1, INES, "plan.yaml", 1, "x")
    before = stored(reviews)
    for body, code in (("", "empty"), (" \r\n\t", "empty"), ("x" * 8001, "too_long")):
        refused(code, acts(reviews, body)[act])
    assert stored(reviews) == before
    acts(reviews, "x" * 8000)[act]()
    assert stored(reviews) != before


@pytest.mark.parametrize("act", ["comment", "line", "reply"])
def test_a_full_proposal_takes_no_more_but_threads_can_be_resolved(
    reviews, store, act, monkeypatch
):
    for each in ("line", "comment", "reply"):
        acts(reviews)[each]()
    at = rules.stamp(store.now())
    said = ReviewPass("r1", 1, SAMIR, at, at, "comment", "What a review says counts.", (), "")
    store.save_proposal(ID, replace(stored(reviews), reviews=(said,)))
    monkeypatch.setattr(rules, "MAX_COMMENTS", 5)
    acts(reviews)[act]()  # the fifth
    before = stored(reviews)
    refused("full", acts(reviews)[act])
    assert stored(reviews) == before
    reviews.resolve(ID, 1, INES, "t1")
    assert not stored(reviews).threads[0].open


@pytest.mark.parametrize("act", ["comment", "line", "reply", "resolve"])
def test_a_closed_proposal_takes_nothing(reviews, store, act):
    reviews.line(ID, 1, INES, "plan.yaml", 1, "x")
    plan, proposal = rules.agree(store.plan(ID), stored(reviews), "2026-12-29T10:20:00Z")
    store.save_proposal(ID, proposal)
    store.save_plan(plan)
    refused("closed", every(reviews)[act])
    assert stored(reviews) == proposal
    refused("closed", reviews.comment, ID, 7, INES, "x")  # a version that does not exist


@pytest.mark.parametrize("act", ["comment", "line", "reply", "resolve"])
def test_a_replaced_version_takes_nothing(reviews, store, built, act):
    """Its threads are still there to read: what is said next is said of the version in force."""
    reviews.line(ID, 1, INES, "plan.yaml", 1, "x")
    push(store, built(2), 2)
    before = stored(reviews)
    refused("replaced", every(reviews)[act])
    assert stored(reviews) == before
    every(reviews, n=2)[act]()  # the thread of version 1, answered from version 2
    assert stored(reviews) != before and stored(reviews).threads[0].n == 1


def test_a_version_the_plan_does_not_know_yet_takes_nothing(reviews, store, built):
    """A crash between the proposal and the plan: what was said would be lost with it."""
    plan = store.plan(ID)
    push(store, built(2), 2)
    store.save_plan(plan)
    refused("unfinished", reviews.comment, ID, 2, SAMIR, "x")


def test_two_people_who_write_at_once_are_both_heard(reviews):
    def write(person):
        for number in range(15):
            reviews.comment(ID, 1, person, str(number))

    threads = [threading.Thread(target=write, args=(p,)) for p in (INES, SAMIR)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    events = stored(reviews).events[1:]
    assert len(events) == 30 and len({event.id for event in events}) == 30
    for person in (INES, SAMIR):
        assert [e.body for e in events if e.by == person] == [str(n) for n in range(15)]


def test_a_thread_has_a_name_of_its_own_in_the_whole_plan(reviews, store, built):
    """An address names a thread by it, whichever proposal it is in."""
    reviews.line(ID, 1, INES, "plan.yaml", 1, "x")
    plan, proposal = rules.agree(store.plan(ID), stored(reviews), "2026-12-29T10:20:00Z")
    store.save_proposal(ID, proposal)
    store.save_plan(plan)
    push(store, built(2), 2)
    assert reviews.line(ID, 2, INES, "plan.yaml", 1, "y").id == "t2"
    assert stored(reviews, 2).threads[0].comments[0].id == "c1"


def test_a_plan_that_is_gone_takes_nothing(reviews, store):
    store.remove_plan(ID, INES)
    refused("closed", reviews.comment, ID, 1, INES, "x")
    create(store)
    refused("closed", reviews.comment, ID, 1, INES, "x")


# ---------------------------------------------------------------- the auditor's review

NOOR = Person("auditor", "noor", "Noor Haddad")
CUTOFF = ("plan.yaml", 31)


def said(reviews, *bodies, n=1, person=SAMIR):
    """A review in progress with these comments, each on a line of its own."""
    reviews.start(ID, n, person)
    for line, body in enumerate(bodies, 1):
        reviews.add(ID, n, person, "plan.yaml", line, body)
    return reviews.store.pending(ID, n, person)


def test_a_review_is_private_until_it_is_finished_and_is_then_sent_whole(reviews, clock, built):
    before = stored(reviews)
    clock.tick()
    now = reviews.start(ID, 1, SAMIR, *CUTOFF, "Why this cut-off?\r\nSay more.")
    assert (now.n, now.by, now.started) == (1, SAMIR, "2026-12-29T10:13:00Z")
    text = built(1).files["plan.yaml"].splitlines()[30]
    first = PendingComment("c1", now.started, *CUTOFF, text, "Why this cut-off?\nSay more.")
    assert now.comments == (first,)
    clock.tick()
    assert reviews.add(ID, 1, SAMIR, "steps/summary.py", 1, "And this?").id == "c2"
    assert stored(reviews) == before  # the proposal holds nothing of it
    assert reviews.store.pending(ID, 1, NOOR) is None

    clock.tick()
    done = reviews.finish(ID, 1, SAMIR, "comment", "Two questions.\r\n")
    assert reviews.store.pending(ID, 1, SAMIR) is None
    proposal = stored(reviews)
    assert proposal.reviews == (done,) and proposal.requests == ()
    assert done == ReviewPass(
        "r1",
        1,
        SAMIR,
        "2026-12-29T10:13:00Z",
        "2026-12-29T10:15:00Z",
        "comment",
        "Two questions.\n",
        ("t1", "t2"),
        now.token,
    )
    assert [(t.file, t.line, t.text, t.n, t.review, t.open) for t in proposal.threads] == [
        (*CUTOFF, text, 1, "r1", True),
        ("steps/summary.py", 1, built(1).files["steps/summary.py"].splitlines()[0], 1, "r1", True),
    ]
    # Not when they were typed: that is the reviewer's own business.
    assert {c.at for t in proposal.threads for c in t.comments} == {done.finished}
    assert kinds(proposal) == [("version", 1), ("reviewed", 1)]
    assert (proposal.events[-1].review, proposal.events[-1].by) == ("r1", SAMIR)


def test_starting_again_goes_on_with_the_same_review(reviews, clock):
    first = said(reviews, "one")
    clock.tick()
    assert reviews.start(ID, 1, SAMIR) == first
    more = reviews.start(ID, 1, SAMIR, "plan.yaml", 4, "two")
    assert (more.token, [c.id for c in more.comments]) == (first.token, ["c1", "c2"])
    assert reviews.start(ID, 1, NOOR).token != first.token  # a member has a review of their own


def test_pending_comments_are_edited_and_deleted_by_their_author(reviews):
    said(reviews, "one", "two", "three")
    reviews.edit(ID, 1, SAMIR, "c2", "two, said better")
    reviews.drop(ID, 1, SAMIR, "c1")
    assert [(c.id, c.body) for c in reviews.store.pending(ID, 1, SAMIR).comments] == [
        ("c2", "two, said better"),
        ("c3", "three"),
    ]
    before = tree(reviews.store.root)
    refused("empty", reviews.edit, ID, 1, SAMIR, "c2", "  ")
    refused("too_long", reviews.edit, ID, 1, SAMIR, "c2", "x" * (rules.MAX_BODY + 1))
    refused("no_comment", reviews.edit, ID, 1, SAMIR, "c1", "x")
    refused("no_comment", reviews.drop, ID, 1, SAMIR, "c9")
    refused("no_review", reviews.edit, ID, 1, NOOR, "c2", "x")
    refused("no_review", reviews.drop, ID, 1, NOOR, "c2")
    refused("no_line", reviews.add, ID, 1, SAMIR, "plan.yaml", 999, "x")
    refused("no_line", reviews.start, ID, 1, NOOR, "../plan.yaml", 1, "x")
    refused("empty", reviews.start, ID, 1, NOOR, "plan.yaml", 1, " ")
    assert tree(reviews.store.root) == before


def test_discarding_deletes_the_pending_comments_and_sends_nothing(reviews):
    before = stored(reviews)
    said(reviews, "one", "two")
    assert reviews.discard(ID, 1, SAMIR) == 2
    assert stored(reviews) == before and reviews.store.pending(ID, 1, SAMIR) is None
    for act in (
        lambda: reviews.discard(ID, 1, SAMIR),
        lambda: reviews.add(ID, 1, SAMIR, "plan.yaml", 1, "x"),
        lambda: reviews.finish(ID, 1, SAMIR, "comment", "x"),
    ):
        refused("no_review", act)


def test_a_review_must_say_something_and_a_request_must_say_what(reviews):
    reviews.start(ID, 1, SAMIR)
    refused("nothing_said", reviews.finish, ID, 1, SAMIR, "comment", " \n")
    reviews.add(ID, 1, SAMIR, "plan.yaml", 1, "one")
    refused("nothing_said", reviews.finish, ID, 1, SAMIR, "changes", "")
    refused("too_long", reviews.finish, ID, 1, SAMIR, "comment", "x" * (rules.MAX_BODY + 1))
    refused("not_this_way", reviews.finish, ID, 1, SAMIR, "approved", "x")
    assert stored(reviews).reviews == ()
    reviews.finish(ID, 1, SAMIR, "comment", "")  # its comment is enough
    assert stored(reviews).reviews[0].body == ""


def test_a_request_for_changes_is_open_until_it_is_withdrawn_or_answered(
    reviews, store, built, clock
):
    said(reviews, "one")
    reviews.finish(ID, 1, SAMIR, "changes", "Say what counts.")
    asked = stored(reviews).requests[0]
    assert (asked.id, asked.n, asked.review, asked.by, asked.state) == (
        "q1",
        1,
        "r1",
        SAMIR,
        "open",
    )
    assert version_state(store.plan(ID), store.proposals(ID), 1).kind == "changes"
    # A second one is refused while the first is open; comments are not.
    said(reviews, "two")
    refused("outcome_off", reviews.finish, ID, 1, SAMIR, "changes", "More.")
    reviews.finish(ID, 1, SAMIR, "comment", "")
    refused("no_request", reviews.withdraw, ID, 1, NOOR, "q2")
    clock.tick()
    reviews.withdraw(ID, 1, NOOR, "q1")  # any member of the auditor
    ended = stored(reviews).requests[0]
    assert (ended.state, ended.ended_how, ended.ended_by) == ("withdrawn", "withdrew", NOOR)
    assert ended.ended_at == "2026-12-29T10:13:00Z"
    event = stored(reviews).events[-1]
    assert (event.kind, event.n, event.by, event.request) == ("withdrew", 1, NOOR, "q1")
    before = stored(reviews)
    reviews.withdraw(ID, 1, SAMIR, "q1")
    assert stored(reviews) == before  # once
    said(reviews)
    reviews.finish(ID, 1, SAMIR, "changes", "Again.")
    push(store, built(2), 2)
    first, second = stored(reviews).requests
    assert (first.state, second.id) == ("withdrawn", "q2")
    assert (second.state, second.ended_how, second.answered_by) == ("answered", "version", 2)
    refused("replaced", reviews.withdraw, ID, 1, SAMIR, "q2")


def test_no_request_for_changes_once_the_auditor_has_signed(reviews, store):
    said(reviews, "one")
    folder = store.version_dir(ID, 1) / "signatures"
    (folder / "auditor.sig").write_text("x")
    refused("outcome_off", reviews.finish, ID, 1, SAMIR, "changes", "x")
    assert len(reviews.store.pending(ID, 1, SAMIR).comments) == 1


def test_a_review_left_on_a_replaced_version_can_be_sent_as_comments_only(reviews, store, built):
    said(reviews, "one")
    said(reviews, "mine", person=NOOR)
    push(store, built(2), 2)
    refused("replaced", reviews.start, ID, 1, SAMIR)
    refused("replaced", reviews.add, ID, 1, SAMIR, "plan.yaml", 1, "x")
    refused("replaced", reviews.finish, ID, 1, SAMIR, "changes", "x")
    reviews.edit(ID, 1, SAMIR, "c1", "one, still private")
    reviews.finish(ID, 1, SAMIR, "comment", "")
    thread = stored(reviews).threads[0]
    assert (thread.n, thread.open, thread.comments[0].body) == (1, True, "one, still private")
    reviews.reply(ID, 2, INES, thread.id, "Answered on version 2.")
    assert reviews.discard(ID, 1, NOOR) == 1


def test_a_review_left_on_an_agreed_version_can_be_sent_as_comments_only(reviews, store):
    said(reviews, "one")
    plan, proposal = rules.agree(store.plan(ID), stored(reviews), "2026-12-29T10:20:00Z")
    store.save_proposal(ID, proposal)
    store.save_plan(plan)
    refused("closed", reviews.finish, ID, 1, SAMIR, "changes", "x")
    reviews.finish(ID, 1, SAMIR, "comment", "")
    after = stored(reviews)
    assert after.closed == proposal.closed and after.threads[0].review == "r1"
    assert version_state(store.plan(ID), store.proposals(ID), 1).kind == "agreed"


def test_a_review_counts_against_the_room_of_its_proposal(reviews, monkeypatch):
    monkeypatch.setattr(rules, "MAX_COMMENTS", 3)
    said(reviews, "one", "two")
    reviews.comment(ID, 1, INES, "x")
    refused("full", reviews.add, ID, 1, SAMIR, "plan.yaml", 1, "three")
    refused("full", reviews.finish, ID, 1, SAMIR, "comment", "And an overall comment.")
    assert stored(reviews).reviews == ()
    reviews.finish(ID, 1, SAMIR, "comment", "")


class Killed(BaseException):
    """Not an Exception: nothing on the way may catch it."""


@pytest.mark.parametrize("outcome", ["comment", "changes"])
def test_a_server_killed_while_a_review_is_sent_sends_all_of_it_or_nothing(
    reviews, store, monkeypatch, outcome
):
    said(reviews, "one", "two")
    before = stored(reviews)

    def killed(*args):
        raise Killed

    with monkeypatch.context() as patch, pytest.raises(Killed):
        patch.setattr("server.product.store.write_file", killed)
        reviews.finish(ID, 1, SAMIR, outcome, "x")
    assert stored(reviews) == before and len(store.pending(ID, 1, SAMIR).comments) == 2
    with monkeypatch.context() as patch, pytest.raises(Killed):
        patch.setattr(store, "drop_pending", killed)
        reviews.finish(ID, 1, SAMIR, outcome, "x")
    sent = stored(reviews)
    assert (len(sent.threads), len(sent.requests)) == (2, outcome == "changes")
    # The file of the review is still there. It is never sent a second time.
    refused("no_review", reviews.finish, ID, 1, SAMIR, "comment", "x")
    assert stored(reviews) == sent and store.pending(ID, 1, SAMIR) is None
