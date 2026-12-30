"""Small facts of Home, of a refused comment and of the explorer: Home answers while the first run
of a plan is under way, and a comment that cannot be added says why where the reader looks, with
the typed text kept."""

from __future__ import annotations

import re
import threading
from dataclasses import replace

import pytest

HTML = {"accept": "text/html"}
REPLACED = "A newer version replaced this one. Nothing was added."
NO_LINE = "That line is not in this version. Nothing was added."
LONG = 30  # seconds before a test that is stuck gives up


def said(page: str) -> str:
    """The message under the title of the page; "" without one."""
    found = re.search(r'<div[^>]*id="message".*?</div>', page, re.S)
    return re.sub(r"<[^>]+>", " ", found.group(0)) if found else ""


@pytest.fixture
def held(monkeypatch):
    """``held(journey)``: its next run stays at stage 1 until the test ends."""
    go, opened = threading.Event(), []

    def hold(j) -> None:
        runs = j.product.runs
        opened.append(runs)
        monkeypatch.setattr(
            runs, "config", replace(runs.config, stage_seconds=6, sleep=lambda _: go.wait(LONG))
        )

    yield hold
    go.set()
    for thread in threading.enumerate():
        if thread.name.startswith("run-"):
            thread.join(LONG)
            assert not thread.is_alive()


def test_home_answers_while_the_first_run_of_all_is_under_way(journey, held):
    """No run has a result yet: the page has no latest value to show."""
    j = journey.connect().agree()
    held(j)
    address = j.run()
    assert j.product.store.plan(j.id) is not None
    for browser in (j.lab, j.auditor):
        page = browser.get("/", headers=HTML)
        assert page.status_code == 200
        assert address in page.text


def test_a_comment_on_a_line_of_a_replaced_version_says_why(journey):
    j = journey.connect().agree()
    j.push(2)
    j.push(3)
    form = {"file": "plan.yaml", "line": "31", "body": "Typed before the push"}
    answer = j.lab.post(f"{j.plan}/versions/2/lines", data=form, headers=HTML)
    assert answer.status_code >= 400
    assert REPLACED in said(answer.text)


def test_a_comment_in_the_discussion_of_a_replaced_version_says_why(journey):
    j = journey.connect().agree()
    j.push(2)
    j.push(3)
    answer = j.lab.post(
        f"{j.plan}/versions/2/comments", data={"body": "Typed before the push"}, headers=HTML
    )
    assert answer.status_code >= 400
    assert REPLACED in answer.text


def test_a_comment_on_a_line_that_is_not_there_says_so_and_keeps_the_text(journey):
    """The form without scripts takes any number: no row of the page can hold the reason."""
    j = journey.connect().agree()
    j.push(2)
    form = {"file": "plan.yaml", "line": "9999", "body": "Kept word for word"}
    answer = j.lab.post(f"{j.plan}/versions/2/lines", data=form, headers=HTML)
    assert answer.status_code >= 400
    assert NO_LINE in said(answer.text)
    plain = answer.text.partition("ver-plain-form")[2].partition("</form>")[0]
    assert "Kept word for word" in plain
    assert 'value="9999"' in plain
