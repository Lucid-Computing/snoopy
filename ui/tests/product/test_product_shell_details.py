"""Small facts of the shell and of a review that a page needs to be right: whose key Settings
speaks of, the last day of Home's chart, the place an added comment is shown at, and the line a
comment is about."""

from __future__ import annotations

import re
from datetime import date

from conftest import INES, SAMIR

from server.display import day
from server.product.pages import home

HTML = {"accept": "text/html"}


def test_settings_and_the_signing_step_name_the_owner_of_a_key_alike(journey):
    """The key in the browser is stored for a user name. The two pages must ask for the same."""
    j = journey.connect()
    assert INES.name != INES.username
    member = re.compile(r'data-member="([^"]*)"')
    signing = j.lab.get(f"{j.plan}/versions/1", headers=HTML).text
    settings = j.lab.get("/settings", headers=HTML).text
    assert member.findall(signing) == member.findall(settings) == [INES.username]


def test_a_member_has_the_same_initials_in_settings_as_in_the_sidebar(journey):
    j = journey.connect()
    page = j.lab.get("/settings", headers=HTML).text
    listed = page.partition('class="plain-members"')[2].partition("</ul>")[0]
    assert re.search(r'aria-hidden="true">IM</span>Ines Moreau', listed)


def test_home_s_chart_ends_on_the_last_day_with_a_record(journey):
    """The line above the chart says the same day. A day can hold records of sessions that
    began before it, and then its bar is empty."""
    j = journey.connect()
    block = home.home(j.product.context(), SAMIR).data[0]
    shown = [date.fromisoformat(one.date) for one in block.days + block.quiet]
    assert block.line.endswith(f" to {day(shown[-1].isoformat())}")
    assert [(b - a).days for a, b in zip(shown, shown[1:], strict=False)] == [1] * (len(shown) - 1)
    assert block.quiet and not any(one.sessions for one in block.quiet)


def test_an_added_comment_is_where_its_answer_leads(journey):
    j = journey.connect()
    for body in ("The first.", "The second."):
        sent = j.lab.post(f"{j.plan}/versions/1/comments", data={"body": body})
        assert sent.status_code == 303
        address, _, place = sent.headers["location"].partition("#")
        assert address == f"{j.plan}/versions/1/discussion?m=comment-added"
        page = j.lab.get(address, headers=HTML).text
        assert body in page.partition(f'id="{place}"')[2].partition("</article>")[0]


def test_a_comment_on_one_line_names_its_line(journey):
    j = journey.connect()
    for first, line in (("", "8"), ("10", "12")):
        form = {"file": "plan.yaml", "first": first, "line": line, "body": "Why?"}
        assert j.lab.post(f"{j.plan}/versions/1/lines", data=form).status_code == 303
    page = j.lab.get(f"{j.plan}/versions/1/discussion", headers=HTML).text
    assert "commented on line 8<" in page and "commented on lines 10 to 12<" in page
