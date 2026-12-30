"""The shared forms of a date, a number, a digest and a message (server/display.py), and the
version that makes a browser fetch a changed stylesheet."""

import os
import re
from datetime import datetime, timedelta, timezone

import pytest

from server import display
from server.app import asset_version, templates

ISO = "2026-12-28T09:12:45Z"
DIGEST = "sha256:" + "".join(f"{n:08x}" for n in range(1, 9))


def show(source, **values):
    return templates.env.from_string(source).render(**values)


def test_a_time_has_one_form_and_is_utc():
    paris = datetime(2026, 12, 28, 10, 12, 45, tzinfo=timezone(timedelta(hours=1)))
    for value in (ISO, "2026-12-28T10:12:45+01:00", "2026-12-28T09:12:45", 1798449165, paris):
        assert display.day_time(value) == "28 Dec 2026, 09:12", value
    assert display.day(ISO) == "28 Dec 2026"
    assert display.day_time_short(ISO) == "28 Dec, 09:12"
    assert display.month(ISO) == "December 2026"
    assert display.clock(ISO) == "09:12:45"
    assert display.clock_short(ISO) == "09:12"
    assert display.day("2026-02-03T00:00:00Z") == "3 Feb 2026"


def test_a_missing_time_is_a_word_and_an_odd_one_is_shown_as_it_is():
    assert display.day_time(None) == display.clock("") == "not recorded"
    assert display.day_time(None, "none") == "none"
    assert display.day_time("last week") == "last week"
    assert show("{{ t | time_tag }}", t=None) == "not recorded"
    assert show("{{ t | time_tag }}", t="<b>") == "&lt;b&gt;"


def test_time_tag_carries_the_exact_value():
    exact = "2026-12-28T09:12:45Z"
    assert show("{{ t | time_tag }}", t=ISO) == (
        f'<time datetime="{exact}" title="{exact}">28 Dec 2026, 09:12</time>'
    )
    assert ">09:12:45</time>" in show("{{ t | time_tag('clock') }}", t=ISO)


def test_counts():
    assert display.number(1204) == "1,204" and display.number(0) == "0"
    assert display.number(None) == "not known"
    assert display.number(0.053) == "0.053"  # a reported value is never rounded
    assert display.plural(1, "session") == "1 session"
    assert display.plural(2, "session") == "2 sessions"
    assert display.plural(0, "entry", "entries") == "0 entries"


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (6, "6 s"),
        (16.7, "16.7 s"),
        (0, "0 s"),
        (0.01, "under 0.1 s"),
        (59.96, "1 min"),
        (118, "1 min 58 s"),
        (120, "2 min"),
        (7500, "2 h 5 min"),
        (None, "not recorded"),
    ],
)
def test_durations(seconds, text):
    assert display.duration(seconds) == text


@pytest.mark.parametrize(
    ("value", "unit", "text"),
    [
        (717, "B", "0.7 KB"),
        (10, "B", "under 0.1 KB"),
        (0, "B", "0 KB"),
        (36.4, "KB", "36.4 KB"),
        (1024 * 1024 - 1, "B", "1 MB"),  # never "1024.0 KB"
        (1.25, "MB", "1.2 MB"),
        (50, "MB", "50 MB"),
        (None, "B", "not known"),
    ],
)
def test_sizes(value, unit, text):
    assert display.size(value, unit) == text


def test_a_digest_is_short_in_a_list_and_whole_where_it_is_checked():
    assert display.short_hash(DIGEST) == "00000001"
    html = show("{{ d | digits }}", d=DIGEST)
    assert html.startswith("<b>00000001</b><span>00000002</span>")
    assert html.endswith("<b>00000008</b>")
    assert re.sub(r"<[^>]+>", "", html) == DIGEST.removeprefix("sha256:")  # nothing added
    assert show("{{ d | digits }}", d="<i>") == "<b>&lt;i&gt;</b>"


def test_every_outcome_is_split_for_display_and_only_a_failure_is_marked():
    dash = " \u2014 "
    parts = display.outcome_parts
    assert parts("Flagged") == {"first": "Flagged", "rest": "", "tone": "mark"}
    assert parts("Not flagged")["tone"] == parts("Completed")["tone"] == ""
    failed = parts("Execution failed" + dash + "no verdict")
    assert failed == {"first": "Execution failed", "rest": "no verdict", "tone": "bad"}
    for title in ("Run stopped", "Run interrupted"):
        assert parts(title + dash + "no verified verdict")["tone"] == "bad"
    assert parts("Running" + dash + "no verified verdict yet")["tone"] == "run"


def test_a_failure_marks_its_first_words_and_loses_none():
    mark = '<span class="mark mark--bad">'
    first = display.mark_first
    assert first("No such run.") == mark + "No such run.</span>"
    assert first("Not saved: the plan is held.") == mark + "Not saved:</span> the plan is held."
    long = "The file " + "x" * 80 + ", which is too long. Choose another."
    assert first(long).startswith(mark + "The file " + "x" * 80 + ",</span> which")
    assert (
        first("v0.0.32 is not <b>there</b>")
        == mark + "v0.0.32 is not &lt;b&gt;there&lt;/b&gt;</span>"
    )
    assert first(None) == ""


def test_asset_version_follows_any_file_of_the_folder(tmp_path):
    for name, at in (("aiab.css", 100), ("notes.js", 100)):
        (tmp_path / name).write_text("")
        os.utime(tmp_path / name, (at, at))
    (tmp_path / "fonts").mkdir()
    assert asset_version(tmp_path) == 100
    os.utime(tmp_path / "notes.js", (200, 200))
    assert asset_version(tmp_path) == 200
