"""The Logs pages: what a list row and a session page say and draw (server/logview.py), and
the states of the page. Synthetic records only."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from server import app as web
from server import logview
from server import proxylogs as P
from server.auth import Account
from server.config import load_settings, log_sources_from_env

T = 1_797_000_000.0  # 11 December 2026, 14:40 UTC
DAY = 24 * 3600


def request(i, session="s-1", when=T, **over):
    fields = {
        "id": f"{session}-{i}",
        "time": when,
        "who": "bob",
        "status": 200,
        "duration_s": 3.2,
        "session_id": session,
        "model": "claude-opus-5-5",
        "system_text": "",
        "tool_names": [],
        "messages": [],
        "response_blocks": [],
        "stop_reason": "end_turn",
        "size": 1000,
        "raw": {},
        "message_count": i + 1,
        "parts": [("request", "the synthetic text of a request")],
    }
    return P.Request(**{**fields, **over})


def session(n, gap=60.0, **over):
    return P.sessions([request(i, when=T + i * gap, **over) for i in range(n)])[0]


def with_statuses(statuses):
    return P.sessions([request(i, when=T + i, status=s) for i, s in enumerate(statuses)])[0]


# ---- marks ---------------------------------------------------------------------------------


def test_a_row_has_one_mark_per_request_and_the_failed_ones_apart():
    marks = logview.marks(with_statuses([200, 529, 204, None, 429]), "proxy")
    assert marks["good"].count("M") == 3 and marks["bad"].count("M") == 2
    assert marks["bad"] == "M3.5 0V17M12.5 0V17"  # at the second and the fifth place
    assert marks["label"] == "5 requests, 2 failed" and not marks["solid"]


def test_a_request_with_no_status_is_not_called_failed():
    one = with_statuses([None])
    assert not logview.failed(one.records[0])
    assert logview.summary(one, "proxy") == "1 request to claude-opus-5-5."


def test_many_requests_are_one_bar_with_the_failed_ones_at_their_place():
    n = 1000
    marks = logview.marks(with_statuses([500 if i == n // 2 else 200 for i in range(n)]), "proxy")
    assert marks["solid"] and marks["good"] == ""
    assert marks["width"] == logview.MARKS_MAX * logview.MARK_STEP
    assert float(re.match(r"M([\d.]+)", marks["bad"])[1]) == pytest.approx(
        marks["width"] / 2, abs=1
    )
    assert marks["label"] == "1,000 requests, 1 failed"


# ---- a session's requests in time ----------------------------------------------------------


def test_the_strip_needs_three_requests_and_some_time_between_them():
    assert logview.strip(session(2).records, session(2).records[0]) is None
    still = session(5, gap=0)
    assert logview.strip(still.records, still.records[0]) is None


def test_the_strip_places_each_request_by_its_time_and_its_size():
    records = [
        request(0, when=T, size=100),
        request(1, when=T + 900, size=4000, status=529),
        request(2, when=T + 3600, size=2000),
    ]
    strip = logview.strip(records, records[2])
    by_place = sorted(strip["bars"], key=lambda b: b["x"])
    assert [b["x"] for b in by_place] == [0, 25, 100]
    assert [b["height"] for b in by_place] == [3, 76, 38]  # a small one is still seen
    assert [b["bad"] for b in by_place] == [False, True, False]
    assert strip["bars"][-1]["on"] and strip["bars"][-1]["x"] == 100  # the chosen one, on top
    assert strip["axis"] == ["14:40", "14:55", "15:10", "15:25", "15:40"]


@pytest.mark.parametrize(
    ("gap", "form"),
    [(10, "clock"), (600, "clock_short"), (DAY, "day_time_short"), (0, "clock_short")],
)
def test_times_are_written_as_fine_as_the_session_needs(gap, form):
    assert logview.time_form(session(3, gap=gap).records) == form


# ---- names and search ----------------------------------------------------------------------


def test_a_session_says_who_when_how_many_and_how_many_failed():
    one = with_statuses([200, 529, 200])
    assert logview.name(one) == "bob, 11 Dec 2026, 14:40"
    assert logview.row_name(one, "proxy") == "bob, 11 Dec 2026, 14:40 UTC, 3 requests, 1 failed"
    assert logview.summary(one, "proxy") == "3 requests in 2 s to claude-opus-5-5. 1 failed."


def test_a_search_finds_what_the_row_shows_the_model_and_the_start_of_an_id():
    one = session(3)
    for needle in ("BOB", "11 dec", "14:40", "opus-5-5", "s-1", one.title[:12]):
        assert logview.matches(one, "proxy", needle), needle
    assert not logview.matches(one, "proxy", "synthetic text")  # never in what was said
    assert not logview.matches(one, "proxy", "-1")  # an id only from its start


def test_a_search_for_a_day_does_not_match_the_year():
    days = {d: P.sessions([request(0, when=T + d * DAY)])[0] for d in (0, 10)}  # 11 and 21 Dec
    assert [d for d, s in days.items() if logview.matches(s, "proxy", "dec 2")] == [10]
    for needle in ("11 dec 2026", "december 2026", "11 Dec, 14:40"):
        assert logview.matches(days[0], "proxy", needle), needle


def test_rows_are_grouped_under_the_month_they_started_in():
    rows = [{"session": P.sessions([request(0, when=T - d * DAY)])[0]} for d in (0, 5, 20, 40)]
    assert [(m, len(g)) for m, g in logview.months(rows)] == [
        ("December 2026", 2),
        ("November 2026", 2),
    ]


# ---- the pages -----------------------------------------------------------------------------


@pytest.fixture
def pages(tmp_path, monkeypatch):
    """GET /logs over records given by the test, as the lab or as an auditor."""
    env = {"AIAB_LOG_KEY": "synthetic", "AIAB_PROXY_KEY": "synthetic"}
    monkeypatch.setattr(
        web,
        "settings",
        replace(load_settings(), logs_dir=tmp_path, log_sources=log_sources_from_env(env)),
    )
    state = {"at": None, "error": None, "result": None, "running": False, "started": True}

    def get(query="", records=(), party="lab", username="lab", **fetch):
        monkeypatch.setattr(P, "load_index", lambda settings, source: list(records))
        status = {**state, "ago": None, "every": 300, **fetch}
        monkeypatch.setattr(P, "status", lambda source: status)
        client = TestClient(web.app)
        account = Account(username, party, username, "unused")
        client.cookies.set(web.COOKIE, web.signer.issue(account))
        response = client.get(f"/logs?logs=prod{query}")
        assert response.status_code == 200
        return response.text

    return get


def order(page):
    return re.findall(r'class="logs-item[^>]*href="/logs\?session=([\w-]+)', page)


def mixed():
    """Three sessions: `many` has the most requests, `large` the most to send, `late` is last."""
    text = [("request", "x" * 9000)]
    return [
        *(request(i, "many", when=T + i) for i in range(5)),
        request(0, "large", when=T + 100, who="ada", parts=text),
        *(request(i, "late", when=T + 200 + i, status=529) for i in range(2)),
    ]


def test_the_list_is_newest_first_and_sorts_by_count_and_by_size(pages):
    assert order(pages(records=mixed())) == ["late", "large", "many"]
    assert order(pages("&sort=started&order=asc", mixed())) == ["many", "large", "late"]
    assert order(pages("&sort=count&order=desc", mixed())) == ["many", "late", "large"]
    by_size = pages("&sort=size&order=desc", mixed())
    assert order(by_size)[0] == "large"
    # By size the months say nothing: each date carries its year.
    assert "December 2026<small>" not in by_size and "11 Dec 2026, 14:41" in by_size
    assert re.search(r'aria-sort="descending"><a class="sorter"[^>]*>Size', by_size)


def test_the_list_shows_which_sessions_had_a_failed_request(pages):
    page = pages(records=mixed())
    assert 'aria-label="bob, 11 Dec 2026, 14:43 UTC, 2 requests, 2 failed"' in page
    assert page.count('<path class="is-bad"') == 1


def test_a_search_says_how_many_match_and_offers_to_clear_it(pages):
    page = pages("&who=ada", mixed())
    assert order(page) == ["large"] and "1 of 3 sessions" in page
    assert re.search(r'<a class="link" href="/logs\?logs=prod">Clear</a>', page)
    none = pages("&q=nothing-like-it", mixed())
    assert order(none) == [] and "No session matches." in none and "Clear filters" in none
    assert "Started (UTC)" in none  # the head stays: the filters are what is wrong
    assert "0 of 3 sessions" in none


def test_a_search_keeps_the_sessions_with_no_records_shown(pages):
    records = [*mixed(), request(0, "bare", parts=[])]
    assert "1 more session has no records" in pages(records=records)
    shown = pages("&empty=1&q=bob", records)
    assert "bare" in order(shown)
    form = shown.split('class="tools logs-filters"')[1].split("</form>")[0]
    assert '<input type="hidden" name="empty" value="1">' in form


def test_a_first_fetch_shows_that_it_runs_and_the_page_comes_back_for_it(pages):
    page = pages(running=True)
    assert "Fetching Prod Agent Logs" in page and '<meta name="live" content="5">' in page
    assert "on disk yet" not in page
    listed = pages(records=mixed(), running=True)
    assert 'name="live"' not in listed and "Fetching now." in listed


def test_nothing_on_disk_says_so_and_offers_a_refresh(pages):
    page = pages()
    assert "No requests on disk yet for Prod Agent Logs" in page
    assert 'action="/logs/sync"' in page and "<table" not in page
    auditor = pages(party="auditor", username="bob")
    assert "No session sent as bob" in auditor and "on disk yet" not in auditor


def test_a_failed_fetch_is_said_once_above_the_list_with_the_age_of_the_list(pages):
    page = pages(records=mixed(), error="the proxy refused the key", at=T, ago=9000)
    assert page.count("the proxy refused the key") == 1
    assert "Last fetch failed:" in page and "The list is from" in page
    assert "11 Dec 2026, 14:40" in page.split("The list is from")[1][:200]
    assert page.index("Last fetch failed:") < page.index('class="logs-item')


def test_a_session_page_names_itself_and_marks_the_chosen_request(pages):
    page = pages("&session=many&req=many-2", mixed())
    assert re.findall(r"<h1[^>]*>(.*?)</h1>", page) == ["bob, 11 Dec 2026, 14:40"]
    assert "<title>bob, 11 Dec 2026, 14:40 | Snoopy</title>" in page
    assert '<tr id="r-3" aria-current="true">' in page and page.count('aria-current="true"') == 1
    assert "Request 3 of 5" in page and 'href="/logs?session=many&req=many-3&amp;' in page
    assert "#r-4" in page  # choosing another one lands on its row


def test_a_failed_request_is_named_in_words_and_an_unknown_status_is_not_failed(pages):
    records = [request(0, status=529), request(1, when=T + 60, status=None)]
    page = pages("&session=s-1", records)
    assert '<span class="mark mark--bad">529, failed</span>' in page
    assert page.count("failed</span>") == 1 and "not recorded" in page


def test_a_session_page_keeps_its_claim_about_the_text_and_shows_none_of_it(pages):
    page = pages("&session=many", mixed())
    assert (
        "The text of this session is not kept readable here. It is sent sealed to the box, "
        "which alone can open it for an agreed audit."
    ) in page
    assert "the synthetic text of a request" not in page


def test_a_request_of_a_session_over_several_days_is_named_with_its_day(pages):
    page = pages("&session=s-1", [request(i, when=T + i * DAY) for i in range(3)])
    assert 'aria-label="Request 2, 12 Dec, 14:40 UTC, status 200"' in page


def test_a_time_that_was_not_measured_is_not_known_in_both_places(pages):
    page = pages("&session=s-1", [request(0, duration_s=None)])
    assert page.count(">not known</") == 2 and "0 s" not in page


def test_a_log_server_s_records_are_not_said_to_be_on_disk(pages, monkeypatch):
    sources = tuple(replace(s, kind="logger") for s in web.settings.log_sources)
    monkeypatch.setattr(web, "settings", replace(web.settings, log_sources=sources))
    page = pages(records=mixed())
    assert "8 requests listed by the log server." in page and "on disk" not in page


def test_a_size_that_is_not_known_sorts_last_either_way(monkeypatch):
    sizes = {"a": 5, "b": None, "c": 9}
    rows = [P.sessions([request(0, name)])[0] for name in sizes]
    monkeypatch.setattr(web, "_session_size", lambda s: sizes[s.id])
    ids = [[s.id for s in web._sort_sessions(rows, "size", order)] for order in ("asc", "desc")]
    assert ids == [["a", "c", "b"], ["c", "a", "b"]]
