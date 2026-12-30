"""The claims and the values of Summary: what meaning.py says about a change is in the
claim that changed, a title is one fact of twelve words at most, and the evidence under a claim is
the line that makes it true, or nothing. The plans are those of test_product_meaning.py."""

from __future__ import annotations

import re

import pytest
from aiab.audit.protocol import AuditError, decode
from samples import HOSTILE
from test_product_contract import problems, texts
from test_product_meaning import (  # noqa: F401  (side and version are fixtures)
    answers,
    branches,
    leaf_paths,
    other_values,
    put,
    side,
    spoiled,
    version,
    windows,
)

from server.product import views
from server.product.pages.claims import WORDS, Reader
from server.product.pages.evidence import Evidence

PLANS = pytest.mark.parametrize("plan", [branches, answers, windows])


def read(new, old=None) -> Reader:
    return Reader(Evidence(new, "/plans/x/versions/2", old))


def every(reader: Reader) -> list:
    changed, same = reader.claims()
    values, values_same = reader.values()
    return [*changed, *same, *values, *values_same]


@PLANS
def test_a_claim_is_one_fact_of_twelve_words(side, plan):  # noqa: F811
    changed, same = read(side(plan())).claims()
    assert same == () and len(changed) >= 4
    for claim in changed:
        assert not list(problems(claim, views.Claim, "claim"))
        assert len(claim.title.split()) <= WORDS, claim.title
        assert claim.title[0].isupper() or claim.title.split()[0].endswith(".py")
        assert claim.title.endswith(".") and claim.chip == ""
    assert len({claim.key for claim in changed}) == len(changed)  # each is a DOM id


@PLANS
def test_nothing_changes_in_silence(side, plan):  # noqa: F811
    """Each leaf of the plan in turn: every sentence that meaning.py has about the change is in the
    claim, and a claim that changed does not read as it did."""
    old, tried = side(plan()), 0
    for path in leaf_paths(plan()):
        value = plan()
        for key in path:
            value = value[key]
        for other in other_values(plan(), path, value):
            try:
                new = side(put(plan(), path, other), 2)
            except (AuditError, ValueError, TypeError):
                continue
            reader = read(new, old)
            rows, claims = reader.change.left_out, reader.claims()[0]
            values = reader.values()[0]
            if not rows and not values:
                break  # the same value, written another way
            for row, claim in zip(rows, claims, strict=True):
                assert claim.chip, path
                assert not [said for said in row.change if said not in claim.means], path
                told = (claim.was, claim.now, *row.change)
                assert claim.chip != "Changed" or any(told) or "changed" in claim.title, path
                assert len(claim.title.split()) <= WORDS, claim.title
            for row in values:
                assert row.chip in ("new", "removed") or row.was, path
            tried += 1
            break
    assert tried > 20


@PLANS
def test_without_the_places_of_the_lines_there_is_no_evidence(side, plan):  # noqa: F811
    """An old version has none recorded. A line is never guessed."""
    for one in every(read(side(plan(), 2), side(plan()))):
        assert one.excerpt is None and one.out is None or one.out.href.count("-L") == 0


@PLANS
def test_what_a_plan_says_stays_text(side, plan):  # noqa: F811
    reader = read(side(spoiled(plan(), HOSTILE)))
    for text in texts(tuple(every(reader))):
        assert not hasattr(text, "__html__") or not re.search(r"<(?!/?(span|mark)\b)", text)


def test_each_claim_of_the_example_is_shown_by_its_own_line(journey):
    """With the real build, which records where each setting is."""
    from conftest import SAMIR

    from server.product.pages import context

    j = journey.connect().agree(1)
    j.push(3)
    ctx = j.product.context()
    old, new = (context.side(ctx, j.id, n)[0] for n in (1, 2))
    assert context.open_plan(ctx, SAMIR, j.id) is not None
    holds = {  # what the marked line of each claim must hold
        "cutoff-work-related": "0.8",
        "kinds": "kinds",
        "logs": "source",
        "labels-work-related": "instructions",
        "minimum": "min_count",
    }
    found = 0
    for claim in (one for group in read(new, old).claims() for one in group):
        rows = [row for hunk in claim.excerpt.hunks for row in hunk.lines]
        assert 0 < len(rows) <= 12
        marked = [re.sub("<[^>]*>", "", row.html) for row in rows if row.marked]
        if claim.key in holds:
            assert holds[claim.key] in marked[0], (claim.key, marked)
            found += 1
    assert found == len(holds)


def test_an_exact_number_is_never_said_to_be_covered(side, version):  # noqa: F811
    """The minimum hides counts only: whatever else leaves is named as exact."""
    for one in (version(1), version(3)):
        (claim,) = [c for c in read(one).claims()[0] if c.key == "minimum"]
        assert claim.title == "A count below 5 is reported as 0."
        assert claim.means == ("Only whole numbers are covered. not_work_share is exact.",)


def test_the_lead_counts_what_changed(version, example):  # noqa: F811
    assert read(version(3), version(1)).counts() == (1, 0, 1)
    assert read(version(1), version(3)).counts() == (0, 1, 1)
    assert read(version(1), version(1)).counts() == (0, 0, 0)
    assert read(version(1), version(1)).things() == 0
    assert decode(example.plan_json[1]) == version(1).plan
