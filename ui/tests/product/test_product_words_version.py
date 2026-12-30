"""The sentences of words_version.py: where a plan and a version stand, and one for every code
that a review act or a signature is refused with."""

from __future__ import annotations

from dataclasses import replace

import pytest
from conftest import INES, SAMIR
from wording import NAMES, codes, literals, wrong

from server.product import review
from server.product import words_version as words
from server.product.models import (
    Agreed,
    Check,
    CommitRecord,
    Event,
    PlanRecord,
    ProposalRecord,
    Reason,
    Repository,
    RequestRecord,
    ReviewPass,
)
from server.product.review import Standing, VersionState

BAD = "52779be4c1d2a3b4c5d6e7f8091a2b3c4d5e6f70"
AT = "2026-12-29T10:14:00Z"
PARTIES = ("lab", "auditor")


def plan_record(**changes) -> PlanRecord:
    made = PlanRecord(
        plan_id="subscription-use",
        created="2026-12-28T09:12:00Z",
        created_by=INES,
        repository=Repository("", "", "main", "/"),
        source_id="prod",
        head="",
        failing=None,
        current=1,
        versions=(),
        agreed=(),
        proposals=(1,),
        last_run=0,
        check=Check(),
    )
    return replace(made, **changes)


def failed(**changes) -> CommitRecord:
    reasons = (Reason("steps/match.py", 2, None, "import os is not allowed", None, 1, ()),)
    made = CommitRecord(BAD, "", "", "", "", "", "failed", None, (), 0, "build", reasons)
    return replace(made, **changes)


def standing(state: str, n: int, signed: str = "") -> Standing:
    empty = {name: None for name in Standing.__dataclass_fields__}
    held = {party: object() if party == signed else None for party in PARTIES}
    return Standing(**{**empty, "state": state, "n": n, "signatures": held})


def state(kind: str, **more) -> VersionState:
    empty = {name: None for name in VersionState.__dataclass_fields__}
    return VersionState(**{**empty, "signed": frozenset(), **more, "kind": kind})


# ---------------------------------------------------------------- the status line of a plan

FIRST = {  # state, version, who signed: what the lab reads, what the auditor reads
    "nobody signed": (
        ("open", 1, ""),
        "Version 1 is yours to sign.",
        "Version 1 is yours to review.",
    ),
    "the lab signed": (
        ("lab", 1, "lab"),
        "Waiting for Halden Assurance to review version 1.",
        "Version 1 is yours to review. Northwind Labs has signed.",
    ),
    "the auditor signed": (
        ("auditor", 1, "auditor"),
        "Version 1 is yours to sign. Halden Assurance has signed.",
        "Waiting for Northwind Labs to sign version 1.",
    ),
    "changes requested": (
        ("requested", 2, ""),
        "Halden Assurance requested changes on version 2. Push a new version to main.",
        "You requested changes on version 2. Waiting for Northwind Labs.",
    ),
}


@pytest.mark.parametrize("case", FIRST)
def test_whose_move_it_is(case):
    given, *sentences = FIRST[case]
    for person, text in zip((INES, SAMIR), sentences, strict=True):
        assert words.plan_status(plan_record(), standing(*given), person, NAMES) == text


@pytest.mark.parametrize("case", FIRST)
def test_a_newer_version_beside_the_one_that_runs(case):
    """Fourteen words at most: the two facts, and no order twice."""
    (now, _, signed), *_ = FIRST[case]
    for person in (INES, SAMIR):
        agreed = plan_record(agreed=(Agreed(1, AT),))
        said = words.plan_status(agreed, standing(now, 2, signed), person, NAMES)
        assert said.startswith(("Version 1 is agreed and still runs. ", "Version 1 still runs. "))
        assert "ersion 2" in said and "Push" not in said
        assert len(said.partition(" has signed")[0].split()) <= words.STATUS_WORDS


def test_after_the_agreement():
    plan = plan_record(agreed=(Agreed(1, AT),))
    for person in (INES, SAMIR):
        said = words.plan_status(plan, None, person, NAMES)
        assert said == "Version 1 is agreed. Either organisation can start a run."
        said = words.plan_status(plan, None, person, NAMES, ran=True)
        assert said == "Version 1 agreed on 29 Dec 2026."
        said = words.plan_status(plan, None, person, NAMES, damaged=True)
        assert said == "Version 1 cannot run."


def test_a_plan_without_a_saved_source_waits_for_nothing():
    """The data is chosen on New run: a plan's status never asks for it."""
    plan = plan_record(agreed=(Agreed(1, AT),), source_id=None)
    for person in (INES, SAMIR):
        said = words.plan_status(plan, None, person, NAMES)
        assert said == "Version 1 is agreed. Either organisation can start a run."


def test_the_line_of_the_proposed_version():
    state = review.version_state(plan_record(), [], 1)
    assert words.proposed_line(2, state, INES, True) == "Version 2 is proposed. Yours to sign."
    assert words.proposed_line(2, state, SAMIR, True) == "Version 2 is proposed. Yours to review."
    assert words.proposed_line(2, state, SAMIR, False) == "Version 2 is proposed."


def test_a_commit_that_did_not_build_is_the_lab_s_news_only():
    said = words.plan_status(plan_record(), None, INES, NAMES, failing=failed())
    assert said == "Commit 52779be did not build. Fix steps/match.py and push."
    # A page of the auditor never passes one. If it did, nothing would be said.
    said = words.plan_status(plan_record(), None, SAMIR, NAMES, failing=failed())
    assert "52779be" not in said


@pytest.mark.parametrize("seconds", [0, 60])
def test_nothing_happens_by_itself_on_a_server_that_does_not_poll(seconds):
    unread = failed(result="error", reasons=())
    for said in (
        words.fix_and_push(failed(), NAMES, seconds),
        words.fix_and_push(unread, NAMES, seconds),
        words.commit_status(unread, seconds),
    ):
        assert ("by itself" in said) is bool(seconds)
    said = words.fix_and_push(failed(), NAMES, seconds)
    assert said.endswith("Halden Assurance does not see commits that did not build.")


def test_a_reason_says_its_file_once():
    assert words.first_reason(failed()) == "steps/match.py, line 2: import os is not allowed."
    own = Reason("plan.yaml", 4, None, "plan.yaml names steps/none.py.", None, 1, ())
    assert words.first_reason(failed(reasons=(own,))) == "plan.yaml names steps/none.py."


# ---------------------------------------------------------------- the status line of a version

HEADS = {  # state, who signed: the lab's, the auditor's
    "first": (
        (state("proposed"), ()),
        "Yours to sign. Halden Assurance can already read it.",
        "Yours to review.",
    ),
    "lab signed": (
        (state("proposed"), ("lab",)),
        "Waiting for Halden Assurance to review.",
        "Yours to review. Northwind Labs has signed.",
    ),
    "auditor signed": (
        (state("proposed"), ("auditor",)),
        "Yours to sign. Halden Assurance has signed.",
        "Waiting for Northwind Labs to sign.",
    ),
    "changes": (
        (state("changes"), ("lab",)),
        "Halden Assurance requested changes. Push a new version to main.",
        "You requested changes. Waiting for Northwind Labs.",
    ),
    "agreed": (
        (state("agreed", agreed_at=AT), PARTIES),
        "Agreed on 29 Dec 2026. Signed by both.",
        "Agreed on 29 Dec 2026. Signed by both.",
    ),
    "agreed before": (
        (state("was_agreed", agreed_at=AT, replaced_by=3, replaced_at=AT), PARTIES),
        "Agreed on 29 Dec 2026. Version 3 replaced it on 29 Dec 2026.",
        "Agreed on 29 Dec 2026. Version 3 replaced it on 29 Dec 2026.",
    ),
    "replaced": (
        (state("replaced", replaced_by=3, replaced_at=AT), ("lab",)),
        "Version 3 replaced this version on 29 Dec 2026.",
        "Version 3 replaced this version on 29 Dec 2026.",
    ),
    "ended": (
        (state("ended", back_to=1, ended_at=AT), ()),
        "The lab's newest commit goes back to version 1. This proposal ended.",
        "The lab's newest commit goes back to version 1. This proposal ended.",
    ),
}


@pytest.mark.parametrize("case", HEADS)
def test_where_a_version_stands(case):
    (now, signed), *sentences = HEADS[case]
    for person, text in zip((INES, SAMIR), sentences, strict=True):
        said = words.version_status(now, 2, signed, person, NAMES, branch="main", current=1)
        assert said == text


def test_a_review_in_progress_is_what_its_author_reads_first():
    for count, text in ((0, "No comment yet"), (1, "1 pending comment")):
        now = state("changes")
        said = words.version_status(
            now, 2, (), SAMIR, NAMES, branch="main", current=2, pending=count
        )
        assert said == f"Your review is in progress. {text}."


def test_the_newest_commit_is_not_said_to_go_back_once_it_moved_on():
    now = state("ended", back_to=1, ended_at=AT)
    said = words.version_status(now, 2, (), INES, NAMES, branch="main", current=3)
    assert said == "Northwind Labs went back to version 1 on 29 Dec 2026. This proposal ended."


# ---------------------------------------------------------------- the discussion


def test_every_kind_of_event_is_told():
    passed = ReviewPass("r1", 2, SAMIR, AT, AT, "changes", "", (), "")
    for kind in ("version", "back", "reviewed", "comment", "thread", "signed", "withdrew"):
        said = words.told(Event("e1", AT, kind, SAMIR, 2, party="auditor", commit=BAD), NAMES)
        assert "2" in said or kind in ("comment", "thread", "withdrew"), kind
    old = words.told(Event("e1", AT, "reviewed", SAMIR, 2), NAMES, replace(passed, old=True))
    assert old == "Samir Haddad requested changes on version 2"  # there was no review then
    new = words.told(Event("e1", AT, "reviewed", SAMIR, 2), NAMES, passed)
    assert new == "Samir Haddad reviewed version 2"


def test_how_a_request_ended():
    asked = RequestRecord("q1", 2, "r1", SAMIR, AT, "open")
    assert words.request_ended(asked) is None
    for changes, text in (
        (
            {"state": "withdrawn", "ended_how": "withdrew", "ended_by": SAMIR, "ended_at": AT},
            "Withdrawn by Samir Haddad on 29 Dec 2026.",
        ),
        (
            {"state": "answered", "ended_how": "version", "answered_by": 3},
            "Answered by version 3.",
        ),
        ({"state": "ended", "ended_how": "reverted"}, "This proposal ended."),
    ):
        assert words.request_ended(replace(asked, **changes)) == text


# ---------------------------------------------------------------- what a version releases


@pytest.mark.parametrize(
    ("counts", "text"),
    [
        ((3, 0, 0, 0, True, 0), "Version 2 lets 3 values leave the box."),
        ((1, 0, 0, 0, True, 0), "Version 2 lets 1 value leave the box."),
        ((4, 1, 0, 1, False, 2), "Version 2 lets 4 values leave the box. 1 is new and 1 changed."),
        (
            (4, 2, 1, 1, False, 2),
            "Version 2 lets 4 values leave the box. 2 are new, 1 changed and 1 was removed.",
        ),
        (
            (3, 0, 0, 0, False, 2),
            "Version 2 lets the same 3 values leave the box. 2 things changed in how they are"
            " made.",
        ),
        (
            (3, 0, 0, 0, False, -1),
            "Version 2 lets the same 3 values leave the box. Only the code changed: read it.",
        ),
    ],
)
def test_the_lead_of_a_version(counts, text):
    assert words.lead(2, *counts) == text


# ---------------------------------------------------------------- a sentence for every code

PROPOSAL = ProposalRecord(2, AT, "", "", "", 1, (3, 4), 4, None, (), (), (), ())


def test_every_refused_signature_has_its_sentence():
    raised = codes("signing") | {"not_this_way", "replaced", "closed", "too_long", "full"}
    for code in raised:
        for party in PARTIES:
            for held in (False, True):
                said = words.not_signed(code, NAMES, party, 3, "x", None, "K7Q2", held).text
                assert "Nothing was signed." in said
                assert f"({code})" not in said, code
                kept = held and code != "no_review"  # a review that is gone is not kept
                assert said.endswith(words.REVIEW_KEPT) is kept, code
    said = words.not_signed("invented_code", NAMES, "lab", 3, "x", None, "")
    assert said.text == "The signature was refused (invented_code). Nothing was signed."


def test_a_signature_on_a_replaced_version_names_the_newer_one():
    said = words.not_signed("replaced", NAMES, "lab", 3, "x", PROPOSAL, "")
    assert said.text == "Version 4 replaced version 3. Nothing was signed."
    assert (said.link.text, said.link.href) == ("Version 4", "/plans/x/versions/4")


ACTS = (
    "comment", "reply", "pending", "start", "discard", "resolve", "review", "changes", "request",
)  # fmt: skip


def test_every_refused_act_has_its_sentence():
    not_found = {"no_thread", "no_comment", "no_request"}  # answered with "Not found"
    ours = codes("review") - not_found - {"too_many_versions", "not_this_way"}
    for code in ours:
        for what in ACTS:
            said = words.not_saved(code, what).text
            assert not said.startswith(words.RETRY), (code, said)
    assert words.not_saved("invented_code", "comment").text == "Try again. Nothing was added."
    said = words.not_saved("nothing_said", "changes").text
    assert said == "Write what must change before you can sign. Nothing was sent."


def test_the_longest_comment_is_the_one_the_sentence_names():
    said = words.not_saved("too_long", "comment").text
    assert said == "A comment holds 8,000 characters at most. Nothing was added."
    assert review.MAX_BODY == 8000


# ---------------------------------------------------------------- the words themselves


@pytest.mark.parametrize("name", ["words_version.py", "meaning.py", "pages/claims.py"])
def test_the_words_of_a_version(name):
    for text in literals(name):
        assert not wrong(text), text


def test_every_state_has_its_pill():
    kinds = {"proposed", "changes", "agreed", "was_agreed", "replaced", "ended", "damaged"}
    assert set(words.PILLS) == kinds
    assert set(words.OUTCOMES) == {"comment", "changes", "approved"}
