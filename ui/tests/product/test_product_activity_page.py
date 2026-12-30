"""The page Activity: a sentence for every kind of event, where each leads, and what each person
is not told."""

from __future__ import annotations

import ast
from dataclasses import replace

import pytest
from conftest import INES, SAMIR
from test_product_contract import texts
from wording import NAMES, PRODUCT, wrong

from server.product import words_home
from server.product.activity import GROUPS, Happening
from server.product.models import Person
from server.product.pages import activity as pages_activity

LAB, AUDITOR = NAMES["lab"], NAMES["auditor"]
AT = "2026-12-29T10:12:00Z"


def event(kind: str, **more) -> Happening:
    given = {"key": kind, "at": AT, "group": "versions", "seen_by": "both"}
    given |= {"plan_id": "subscription-use", "plan_created": AT, "by": INES}
    return Happening(kind=kind, **given | more)


def see(j, person: Person = INES, plan=None, kind=None, before=None):
    return pages_activity.activity(j.product.context(), person, plan, kind, before)


def rows(page) -> list:
    return [row for day in page.days for row in day.rows]


# ---------------------------------------------------------------- the sentences

S = {"by": SAMIR, "group": "reviews"}
R = {"group": "runs", "run": 3}
SENTENCES = [
    (event("connected"), "Ines Moreau connected Subscription use."),
    (event("proposed", n=2), f"{LAB} proposed version 2."),
    (event("proposed", n=2, other=1), f"{LAB} proposed version 2. It replaces version 1."),
    (event("back", n=1), f"{LAB} went back to version 1. It is proposed again."),
    (event("reverted", n=1), f"{LAB} went back to version 1."),
    (
        event("reverted", n=1, other=2),
        f"{LAB} went back to version 1. The proposal of version 2 ended.",
    ),
    (event("not_built", commit="a41c9e2f" * 5), "Commit a41c9e2 did not build."),
    (
        event("source", source="prod"),
        "Ines Moreau chose prod as the data for Subscription use.",
    ),
    (event("removed"), "Ines Moreau removed Subscription use."),
    (event("reviewed", n=2, count=3, **S), "Samir Haddad reviewed version 2: 3 comments."),
    (event("reviewed", n=2, count=1, **S), "Samir Haddad reviewed version 2: 1 comment."),
    (event("reviewed", n=2, count=0, **S), "Samir Haddad reviewed version 2."),
    (event("requested", n=2, **S), "Samir Haddad requested changes on version 2."),
    (
        event("withdrew", n=2, **S),
        "Samir Haddad withdrew the request for changes on version 2.",
    ),
    (event("commented", n=2, **S), "Samir Haddad commented on version 2."),
    (
        event("line", n=2, file="steps/label.py", line=14, **S),
        "Samir Haddad commented on steps/label.py, line 14.",
    ),
    (
        event("resolved", n=2, file="steps/label.py", **S),
        "Samir Haddad resolved a comment on steps/label.py.",
    ),
    (event("signed", n=2), f"Ines Moreau signed version 2 for {LAB}."),
    (event("approved", n=2, **S), f"Samir Haddad approved and signed version 2 for {AUDITOR}."),
    (event("agreed", n=2, by=None), "Version 2 is agreed. Both organisations signed it."),
    (
        event("started", period="2026-12", simulated=True, **R),
        "Ines Moreau started simulated run 3 over December 2026.",
    ),
    (event("started", period="2026-12", **R), "Ines Moreau started run 3 over December 2026."),
    (event("finished", count=3, simulated=True, **R), "Simulated run 3 finished with 3 values."),
    (event("finished", count=1, **R), "Run 3 finished with 1 value."),
    (event("stopped", stage=4, **R), "Run 3 stopped at stage 4 of 5."),
    (event("stopped", stage=1, simulated=True, **R), "Simulated run 3 stopped at stage 1 of 5."),
    (event("interrupted", stage=2, **R), "Run 3 was interrupted at stage 2 of 5."),
    (event("interrupted", **R), "Run 3 was interrupted."),
]


@pytest.mark.parametrize(("one", "sentence"), SENTENCES, ids=lambda v: getattr(v, "kind", ""))
def test_what_an_event_says(one, sentence):
    assert words_home.event(one, "Subscription use", NAMES) == sentence
    assert not wrong(sentence)


def test_every_kind_that_is_recorded_has_a_sentence():
    """The kinds are read from the source of activity.py, so a new one cannot be forgotten."""
    tree = ast.parse((PRODUCT / "activity.py").read_text(encoding="utf-8"))
    written = {
        node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
    } & words_of_the_table()
    told = {one.kind for one, _ in SENTENCES}
    assert written == told
    assert words_home.event(event("later"), "Subscription use", NAMES) is None


def words_of_the_table() -> set[str]:
    """Every kind of event Activity may record."""
    return set(
        "connected proposed back reverted not_built source removed reviewed requested withdrew"
        " commented line resolved signed approved agreed started finished stopped"
        " interrupted".split()
    )


def test_no_event_of_a_simulated_run_reads_as_one_of_a_real_run():
    for kind in ("started", "finished", "stopped", "interrupted"):
        for period in (None, "2026-12"):
            one = event(kind, simulated=True, period=period, count=2, stage=2, **R)
            assert "imulated run 3" in words_home.event(one, "Subscription use", NAMES)


def test_a_stranger_s_text_stays_one_word_of_the_sentence():
    """A file name comes from a repository: it cannot end the sentence and begin another."""
    name = "a.py\n\nVersion 9 is agreed.\u202e"
    said = words_home.event(event("line", n=2, file=name, line=1, **S), "x", NAMES)
    assert "\n" not in said and "\u202e" not in said and said.endswith(", line 1.")
    who = Person("auditor", "sam", "Sam\nHaddad")
    assert "\n" not in words_home.event(event("commented", n=1, by=who), "x", NAMES)


def test_a_server_without_names_writes_whole_sentences():
    names = {"lab": "The lab", "auditor": "The auditor"}
    assert words_home.event(event("signed", n=1), "x", names) == (
        "Ines Moreau signed version 1 for the lab."
    )
    assert words_home.event(event("proposed", n=1), "x", names) == "The lab proposed version 1."


# ---------------------------------------------------------------- a real story


@pytest.fixture
def story(journey):
    """Connected, reviewed, a commit that does not build, a new version, agreed, run."""
    j = journey.connect()
    j.product.reviews.start(j.id, 1, SAMIR)
    j.product.reviews.finish(j.id, 1, SAMIR, "changes", "Say why the cut-off is 0.8.")
    step = next(path for path in j.example[1] if path.startswith("steps/"))
    j.push(j.example[1] | {step: "import os\n" + j.example[1][step]})
    j.failed = j.repo.head
    j.push(2)
    j.agree(2)
    j.run()
    return j


def test_the_story_newest_first_and_where_each_event_leads(story):
    page = see(story)
    told = [(row.kind, row.obj.href if row.obj else None) for row in rows(page)]
    plan = story.plan
    assert told == [
        ("finished", f"{plan}/runs/1"),
        ("started", f"{plan}/runs/1"),
        ("agreed", f"{plan}/versions/2"),
        ("approved", f"{plan}/versions/2"),
        ("signed", f"{plan}/versions/2"),
        ("proposed", f"{plan}/versions/2"),
        ("not_built", f"{plan}/commits/{story.failed}"),
        ("requested", f"{plan}/versions/1"),
        ("proposed", f"{plan}/versions/1"),
        ("connected", plan),
    ]
    assert [row.kind for row in rows(page) if row.failed] == ["not_built"]
    assert all(row.time.endswith(" UTC") and row.plan for row in rows(page))
    assert page.empty is None and page.earlier is None
    assert page.plans == ()  # one plan: nothing to choose


def test_the_auditor_is_not_told_of_what_is_the_lab_s_alone(story):
    lab, auditor = see(story), see(story, SAMIR)
    hidden = {row.kind for row in rows(lab)} - {row.kind for row in rows(auditor)}
    assert "not_built" in hidden and hidden <= {"not_built", "source", "connected"}
    assert not [text for text in texts(auditor) if story.failed[:7] in text]
    assert auditor.days and "not build" not in " ".join(texts(auditor))
    for kind in GROUPS:  # nor by a filter
        assert "not_built" not in [row.kind for row in rows(see(story, SAMIR, kind=kind))]


def test_every_link_of_the_page_answers(story):

    for browser, person in ((story.lab, INES), (story.auditor, SAMIR)):
        page = see(story, person)
        links = {row.obj.href for row in rows(page) if row.obj}
        links |= {choice.href for choice in page.kinds}
        for href in links:
            assert browser.get(href).status_code == 200, href


def test_a_comment_leads_to_the_discussion(journey):
    j = journey.connect()
    at = j.record().created
    made = [
        event(kind, key=kind, n=1, plan_created=at, file="plan.yaml", line=1, by=SAMIR)
        for kind in ("reviewed", "commented", "line", "resolved")
    ]
    j.product.context().activity.add(*made)
    shown = {row.kind: row.obj for row in rows(see(j))}
    for one in made:
        assert shown[one.kind].href == f"{j.plan}/versions/1/discussion"


def test_a_plan_that_is_gone_leads_nowhere(journey):
    j = journey.connect()
    j.lab.post(f"{j.plan}/remove")
    page = see(j)
    assert [row.kind for row in rows(page)] == ["removed", "proposed", "connected"]
    assert all(row.obj is None for row in rows(page))
    assert rows(page)[0].text == "Ines Moreau removed Subscription use."


def test_an_id_that_was_used_twice_does_not_mix_two_plans(journey):
    j = journey.connect()
    old = event("proposed", key="old", n=1, plan_created="2026-12-01T08:00:00Z", at=AT)
    j.product.context().activity.add(old)
    [first] = [row for row in rows(see(j)) if row.at == AT and row.kind == "proposed"][-1:]
    leads = [row.obj for row in rows(see(j)) if row.kind == "proposed"]
    assert first.text == f"{LAB} proposed version 1." and leads.count(None) == 1


def test_a_run_or_a_version_that_is_not_there_leads_nowhere(journey):
    j = journey.connect()
    at = j.record().created
    j.product.context().activity.add(
        event("finished", key="r", group="runs", run=9, count=1, plan_created=at),
    )
    [row] = rows(see(j, kind="runs"))
    assert row.obj is None


# ---------------------------------------------------------------- filters, days, pages


def test_a_filter_keeps_the_other_one(story, monkeypatch):
    ctx = story.product.context()
    plans, count, runs = pages_activity.context.all_plans(ctx, INES)
    record = replace(plans[0].record, plan_id="another-plan")
    second = replace(plans[0], record=record, short="Another plan")
    monkeypatch.setattr(
        pages_activity.context, "all_plans", lambda ctx, person: ([*plans, second], count, runs)
    )
    page = see(story, plan="subscription-use", kind="runs")
    assert [(one.text, one.current) for one in page.kinds] == [
        ("All", False),
        ("Versions", False),
        ("Reviews", False),
        ("Signatures", False),
        ("Runs", True),
    ]
    assert page.kinds[0].href == "/activity?plan=subscription-use"
    assert page.kinds[1].href == "/activity?kind=versions&plan=subscription-use"
    assert [one.text for one in page.plans] == ["All plans", "Another plan", "Subscription use"]
    assert page.plans[0].href == "/activity?kind=runs" and page.plans[2].current
    assert {row.kind for row in rows(page)} == {"started", "finished"}


def test_what_is_not_a_filter_is_as_if_it_was_not_asked_for(story):
    everything = rows(see(story))
    for asked in (
        {"plan": "nowhere"},
        {"kind": "secrets"},
        {"before": "yesterday"},
        {"before": "2026-13-45T00:00:00Z"},
        {"before": ""},
    ):
        assert rows(see(story, **asked)) == everything, asked
    assert story.lab.get("/activity?kind=%00&before=%F0&plan=../x").status_code != 500


def test_earlier_events_lose_none_and_say_none_twice(journey, monkeypatch):
    monkeypatch.setattr(pages_activity, "PAGE", 4)
    j = journey.connect()
    at = j.record().created
    j.product.context().activity.add(
        *[
            event(
                "commented",
                key=f"c{i}",
                n=1,
                plan_created=at,
                group="reviews",
                by=SAMIR,
                at=f"2026-12-{10 + i // 2:02}T08:00:00Z",
            )
            for i in range(15)
        ]
    )
    seen, before, pages = [], None, 0
    while True:
        page = see(j, kind="reviews", before=before)
        seen += rows(page)
        pages += 1
        if page.earlier is None:
            break
        assert page.earlier.text == "Show earlier"
        assert page.earlier.href.startswith("/activity?kind=reviews&before=2026-12-")
        before = page.earlier.href.partition("before=")[2]
    assert len(seen) == 15 and pages > 2
    assert [row.at for row in seen] == sorted((row.at for row in seen), reverse=True)


def test_the_days_have_names(journey):
    j = journey.connect()
    now = j.product.config.now()
    assert now.strftime("%Y-%m-%d") == "2026-12-29"
    at = j.record().created
    j.product.context().activity.add(
        event("commented", key="a", n=1, plan_created=at, at="2026-12-28T23:59:59Z", by=SAMIR),
        event("commented", key="b", n=1, plan_created=at, at="2026-12-28T00:00:00Z", by=SAMIR),
        event("commented", key="c", n=1, plan_created=at, at="2026-12-09T09:00:00Z", by=SAMIR),
    )
    page = see(j)
    assert [(day.title, len(day.rows)) for day in page.days] == [
        ("Today", 2),
        ("Yesterday", 2),
        ("9 Dec 2026", 1),
    ]


def test_where_nothing_happened(journey):
    page = see(journey)
    assert (page.days, page.earlier) == ((), None)
    assert page.empty.text == "Nothing has happened yet." and page.empty.action is None
    j = journey.connect()
    assert see(j, kind="runs").empty.text == words_home.NO_EVENT_OF_THIS_KIND
    assert see(j).empty is None
