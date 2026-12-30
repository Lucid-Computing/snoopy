"""A plan's Settings (its repository and its removal), "Check for new commits" on every page that
has it, and "Remove plan". The data a run reads is chosen on New run: a plan has no such setting."""

from __future__ import annotations

from dataclasses import replace

import pytest
from conftest import INES, SAMIR
from test_product_contract import texts
from wording import NAMES, wrong

from server.product import views, words
from server.product.models import Person
from server.product.pages import context
from server.product.pages import plan_settings as module

LAB, AUDITOR = NAMES["lab"], NAMES["auditor"]


def see(j, person: Person = INES, dialog: str = "", **config):
    ctx = j.product.context()
    if config:
        ctx = replace(ctx, config=replace(ctx.config, **config))
    return module.plan_settings(ctx, person, j.id, dialog)


# ---------------------------------------------------------------- the page


def test_the_settings_of_a_plan(journey):
    j = journey.connect()
    page = see(j)
    assert (page.repository, page.branch, page.folder) == (f"file: {j.id}", "main", "/")
    assert [crumb.text for crumb in page.frame.crumbs][:2] == ["Plans", "Subscription use"]
    assert page.check.text == "Checked 29 Dec 2026, 10:12 UTC. Snoopy checks when you ask it to."
    assert see(j, poll_seconds=60).check.text == (
        "Checked 29 Dec 2026, 10:12 UTC. Snoopy checks every 60 seconds."
    )
    act = page.check.action
    assert (act.text, act.href, act.replace) == ("Check for new commits", f"{j.plan}/check", True)
    assert [tab.text for tab in page.head.tabs] == ["Plan", "Reviews", "Runs", "Settings"]
    assert see(j, SAMIR) is None  # the auditor has no such page
    assert module.plan_settings(j.product.context(), INES, "nowhere") is None
    assert j.auditor.get(f"{j.plan}/settings").status_code == 404


def test_the_last_check_that_did_not_reach_the_repository(journey, pages):
    j = journey.connect()
    j.clock.tick(600)
    record = j.record()
    refused = replace(record.check, at="2026-12-29T10:22:00Z", ok=False, error="refused")
    page = context.open_plan(j.product.context(), INES, j.id)
    page = replace(page, record=replace(record, check=refused))
    line = module.check_line(j.product.context(), page)
    long = module.check_line(j.product.context(), page, long=True)
    assert line.text == ("The repository refused access. Last reached 29 Dec 2026, 10:12 UTC.")
    assert long.text == f"{line.text} Snoopy checks when you ask it to."
    assert "again by itself" not in line.text  # this server does not look by itself


# ---------------------------------------------------------------- no data source here


def test_a_plan_has_no_setting_for_its_data(journey, pages):
    """Nothing on the page asks for it, and the address that saved it is gone."""
    j = journey.connect(source=None).agree(1)
    page = see(j)
    assert not hasattr(page, "question") and not hasattr(page, "source_note")
    assert not [text for text in texts(page) if "data source" in text.lower()]
    for browser in (j.lab, j.auditor):
        assert browser.post(f"{j.plan}/source", data={"source": "prod"}).status_code == 404
    assert j.record().source_id is None
    shown = j.lab.get(f"{j.plan}/settings", headers={"accept": "text/html"}).text
    assert "Save data source" not in shown and "Which data does this plan run over" not in shown
    assert 'name="source"' not in shown


# ---------------------------------------------------------------- Check for new commits


@pytest.mark.parametrize("tail", ["", "/versions", "/runs", "/settings", "/versions/1/code?base=1"])
def test_a_check_answers_on_the_page_of_its_button(journey, tail):
    j = journey.connect()
    came = {"referer": f"http://testserver{j.plan}{tail}"}
    answer = j.lab.post(f"{j.plan}/check", headers=came)
    joined = "&" if "?" in tail else "?"
    assert answer.headers["location"] == f"{j.plan}{tail}{joined}m=check-none"


def test_what_a_check_found_ends_with_its_version(journey, pages):
    j = journey.connect()
    first = j.repo.head[:7]

    def found() -> views.Message:
        code = j.lab.post(f"{j.plan}/check").headers["location"].partition("m=")[2]
        j.lab.get(f"{j.plan}/settings?m={code}")
        assert pages[-1].message is None  # it is said once, in the line
        return pages.page.check.answer

    assert found() == views.Message("ok", f"No new commit on main since {first}.")
    j.repo.push(j.example[2], j.example.subjects[2])
    told = found()
    assert told.text == f"New commit {j.repo.head[:7]}. Built version 2."
    assert (told.obj.text, told.obj.href) == ("Version 2", f"{j.plan}/versions/2")
    j.repo.push(j.example[1], "Go back")
    told = found()
    assert told.text == f"Commit {j.repo.head[:7]} gives version 1 again. It is proposed again."
    assert told.obj.href == f"{j.plan}/versions/1"
    step = next(path for path in j.example[1] if path.startswith("steps/"))
    j.repo.push({step: "import os\n" + j.example[1][step]}, "Break it")
    told = found()
    assert (told.tone, told.text) == ("error", f"Commit {j.repo.head[:7]} did not build.")


def test_an_old_answer_in_the_address_is_not_said_again(journey, pages):
    """The address of an answer can be kept and opened later: it says nothing that is not so."""
    j = journey.connect()
    for code in ("check-failed", "check-back", "check-unreachable", "check-reverted", "check-x"):
        j.lab.get(f"{j.plan}/settings?m={code}")
        assert pages.page.check.answer is None and pages[-1].message is None, code


def test_only_the_lab_checks_and_the_auditor_reads_nothing_of_it(journey, pages):
    j = journey.connect()
    before = j.record()
    assert j.auditor.post(f"{j.plan}/check").status_code == 404
    assert j.record() == before
    for path in ("/", "/plans", "/activity", j.plan, f"{j.plan}/versions", f"{j.plan}/versions/1"):
        for query in ("", "?m=check-none", "?m=check-built"):
            del pages[:]
            j.auditor.get(path + query)
            for drawn in pages:
                said = " ".join([*texts(drawn.page), *texts(drawn.shell), *texts(drawn.message)])
                assert "Checked " not in said and "No new commit" not in said, path
                assert "Check for new commits" not in said and "Built version" not in said, path


# ---------------------------------------------------------------- Remove


def test_a_plan_without_a_signature_can_be_removed_after_a_question(journey, pages):
    j = journey.connect()
    page = see(j)
    assert page.kept is None and not page.remove.open
    assert (page.remove.id, page.remove.title) == ("remove", f"Remove {j.id}?")
    assert page.remove.text == (
        "Snoopy stops following the repository and deletes its unsigned version. Your repository"
        " is not touched."
    )
    act = page.remove.confirm
    assert (act.text, act.href, act.look, act.replace) == (
        "Remove plan",
        f"{j.plan}/remove",
        "danger",
        True,
    )
    assert see(j, dialog="remove").remove.open
    j.push(2)
    assert "deletes its 2 unsigned versions" in see(j).remove.text
    assert j.auditor.post(f"{j.plan}/remove").status_code == 404 and j.record() is not None
    assert j.lab.post(f"{j.plan}/remove").headers["location"] == "/plans?m=removed"
    assert j.record() is None
    j.lab.get("/plans?m=removed")
    assert pages.message == "The plan was removed. Your repository was not touched."


def test_a_plan_with_a_signature_stays(journey, pages):
    j = journey.connect()
    j.sign("lab", 1)
    page = see(j, dialog="remove")
    assert page.remove is None and page.kept == words.KEPT
    answer = j.lab.post(f"{j.plan}/remove")
    assert answer.headers["location"] == f"{j.plan}/settings?m=remove-refused"
    j.lab.get(answer.headers["location"])
    assert pages.message == words.KEPT and j.record() is not None


def test_no_sentence_of_this_page_uses_a_retired_word(journey):
    j = journey.connect(source=None)
    own = set(texts(j.product.config.names))
    for page in (see(j), see(j, dialog="remove"), see(j, poll_seconds=60)):
        for text in texts(page):
            assert text in own or not wrong(text), text
