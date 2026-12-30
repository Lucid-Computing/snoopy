"""What a source holds by month, from metadata alone, and what a plan reads of it."""

import json
import os
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from aiab.audit.protocol import decode
from conftest import START, log_source

from server import proxylogs
from server.product import counts


def day(year, month, number=1, hour=0):
    return datetime(year, month, number, hour, tzinfo=UTC)


def line(when, *, who="agent-1", session="s-1", asked="Synthetic.", number=0):
    """One call of the proxy: a request, unless ``asked`` is empty, and no answer."""
    messages = [{"role": "user", "content": asked}] if asked else []
    return json.dumps(
        {
            "id": f"{session}-{number}-{when.timestamp()}",
            "time": when.timestamp(),
            "who": who,
            "request_headers": {"x-claude-code-session-id": session},
            "request_raw": {"text": json.dumps({"messages": messages})},
            "response_raw": {"text": "{}"},
        }
    )


@pytest.fixture
def prod(logs):
    return logs.log_source("prod")


@pytest.fixture
def plan(example):
    return decode(example.plan_json[1])


@pytest.fixture
def written(settings):
    """``written([...lines])``: the settings and one source that holds these lines."""

    def make(lines):
        folder = settings.logs_dir / "prod"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "live.jsonl").write_text("\n".join(lines) + "\n")
        made = replace(settings, log_sources=(log_source("prod"),))
        return made, made.log_sources[0]

    return make


def pinned(plan, start="2026-12-10T00:00:00Z", end="2026-12-20T00:00:00Z", agents=("agent-1",)):
    scope = {"agents": list(agents)}
    if start:
        scope["window_start"] = start
    if end:
        scope["window_end"] = end
    counts.log_step(plan)["config"]["input_scope"] = scope
    return plan


# ---------------------------------------------------------------- periods


def test_a_period_is_a_month_in_utc_with_its_end_excluded():
    assert counts.period("2026-12", START) == counts.Period(
        "2026-12", day(2026, 12), day(2027, 1), over=False
    )
    assert counts.period("2026-11", START).over
    assert counts.period("2026-12", day(2027, 1)).over
    assert not counts.period("2026-12", datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC)).over


@pytest.mark.parametrize(
    "text",
    ["", "2026", "2026-13", "2026-00", "2026-1", "2026-12-01", "0000-01", "9999-12", " 2026-12"]
    + ["2026-12\n", "٢٠٢٦-12", "../2026-12"],
)
def test_any_other_text_is_no_period(text):
    assert counts.period(text, START) is None


# ---------------------------------------------------------------- the counts of the documents


def test_the_months_of_prod(logs, prod):
    assert [(p.id, p.over, s, r) for p, s, r in counts.months(logs, prod, START)] == [
        ("2026-12", False, 28, 1198),
        ("2026-11", True, 31, 713),
    ]


def test_the_months_of_plant(logs):
    found = counts.months(logs, logs.log_source("plant"), START)
    assert [(p.id, s, r) for p, s, r in found] == [("2026-12", 13, 828)]


@pytest.mark.parametrize(
    "month, held",
    [
        ("2026-12", counts.Held(28, 1198, 28, 415, "metadata")),
        ("2026-11", counts.Held(31, 713, 31, 252, "metadata")),
        ("2026-10", counts.Held(0, 0, 0, 0, "metadata")),
    ],
)
def test_what_a_month_holds_and_what_the_plan_reads(logs, prod, plan, month, held):
    assert counts.held(logs, prod, counts.period(month, START), plan) == held


def test_the_filter_of_the_plan_is_the_boxs_own(logs, prod, plan):
    december = counts.period("2026-12", START)
    step = counts.log_step(plan)["config"]
    step["filter"]["kinds"] = ["request", "response", "tool_call", "tool_result"]
    assert counts.held(logs, prod, december, plan).kept_records == 1198
    step["filter"]["sessions"] = ["synthetic-12-00", "synthetic-12-01", "not-there"]
    held = counts.held(logs, prod, december, plan)
    assert (held.sessions, held.kept_sessions) == (28, 2)


def test_senders_without_dates_filter_and_do_not_limit_the_run(logs, prod, plan):
    """The box enforces a scope only with both dates: without them every record is covered,
    and the plan's own log source drops the others."""
    held = counts.held(logs, prod, counts.period("2026-12", START), pinned(plan, None, None))
    assert (held.sessions, held.records) == (28, 1198)
    assert 0 < held.kept_records < 415


def test_words_are_looked_for_inside_the_box(logs, prod, plan):
    counts.log_step(plan)["config"]["filter"]["keywords"] = ["invoice"]
    held = counts.held(logs, prod, counts.period("2026-12", START), plan)
    assert held == counts.Held(28, 1198, None, None, "keywords")


# ---------------------------------------------------------------- the edges of a period


def test_the_start_is_inside_and_the_end_is_not(written, plan):
    settings, source = written(
        [
            line(day(2026, 12), session="first"),
            line(datetime(2026, 12, 31, 23, 59, 59, 900_000, tzinfo=UTC), session="last"),
            line(day(2027, 1), session="after"),
        ]
    )
    found = {p.id: (s, r) for p, s, r in counts.months(settings, source, START)}
    assert found == {"2026-12": (2, 2), "2027-01": (1, 1)}
    for month, (sessions, records) in found.items():
        held = counts.held(settings, source, counts.period(month, START), plan)
        assert (held.sessions, held.records) == (sessions, records)


def test_a_session_over_two_months_counts_in_each(written):
    settings, source = written(
        [line(day(2026, 11, 30, 23), number=1), line(day(2026, 12, 1, 1), number=2)]
    )
    assert [(p.id, s, r) for p, s, r in counts.months(settings, source, START)] == [
        ("2026-12", 1, 1),
        ("2026-11", 1, 1),
    ]


def test_a_call_with_nothing_to_send_and_one_without_a_time_do_not_count(written):
    settings, source = written(
        [
            line(day(2026, 12, 3), session="full"),
            line(day(2026, 12, 4), session="empty", asked=""),
            line(datetime.fromtimestamp(0, UTC), session="no-time"),
        ]
    )
    assert [(p.id, s, r) for p, s, r in counts.months(settings, source, START)] == [
        ("2026-12", 1, 1)
    ]


def test_new_lines_are_counted(written):
    lines = [line(day(2026, 12, 3), session="one")]
    settings, source = written(lines)
    assert counts.months(settings, source, START)[0][1:] == (1, 1)
    written([*lines, line(day(2026, 12, 4), session="two")])
    os.utime(settings.logs_dir / "prod" / "live.jsonl", ns=(1, 1))
    assert counts.months(settings, source, START)[0][1:] == (2, 2)


# ---------------------------------------------------------------- a scope the plan pins


def test_a_pinned_scope_cuts_the_period_and_the_senders(logs, prod, plan):
    december = counts.period("2026-12", START)
    cut = counts.within(december, pinned(plan), START)
    assert (cut.id, cut.start, cut.end) == ("2026-12", day(2026, 12, 10), day(2026, 12, 20))
    assert cut.over and not december.over

    held = counts.held(logs, prod, december, plan)
    expected = counts.selected(logs, prod, cut.start, cut.end, ["agent-1"])
    assert 0 < held.records < 1198
    assert held.sessions == len({r.session_id for r in expected}) == 6
    assert {r.who for r in expected} == {"agent-1"}
    assert all(
        day(2026, 12, 10).timestamp() <= r.time < day(2026, 12, 20).timestamp() for r in expected
    )


def test_a_pinned_date_may_have_another_zone(plan):
    december = counts.period("2026-12", START)
    cut = counts.within(december, pinned(plan, "2026-12-10T01:00:00+01:00"), START)
    assert cut.start == day(2026, 12, 10)


@pytest.mark.parametrize(
    "start, end",
    [
        ("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z"),  # another period
        ("2027-01-01T00:00:00Z", "2027-02-01T00:00:00Z"),  # begins where December ends
        ("2026-12-01T00:00:00", "2027-01-01T00:00:00"),  # no zone: the box cannot compare it
        ("2026-12-01", "2026-12-31"),
        ("soon", "later"),
    ],
)
def test_a_period_outside_the_scope_has_nothing_left(logs, prod, plan, start, end):
    december = counts.period("2026-12", START)
    pinned(plan, start, end)
    assert counts.within(december, plan, START) is None
    assert counts.held(logs, prod, december, plan) == counts.Held(0, 0, 0, 0, "metadata")


@pytest.mark.parametrize(
    "scope", [("2026-01-01T00:00:00Z", None, ("agent-1",)), (None, None, ("agent-1",))]
)
def test_half_a_scope_is_not_enforced(plan, scope):
    december = counts.period("2026-12", START)
    assert counts.within(december, pinned(plan, *scope), START) == december
    assert counts.senders(plan) is None


def test_dates_without_a_sender_are_not_enforced(plan):
    december = counts.period("2026-12", START)
    pinned(plan, "2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z", ())
    assert counts.within(december, plan, START) == december


def test_only_the_months_a_plan_can_cover_are_choices(logs, prod, plan):
    open_plan = counts.choices(logs, prod, plan, START)
    assert [(p.id, h.records) for p, h in open_plan] == [("2026-12", 1198), ("2026-11", 713)]
    only = counts.choices(logs, prod, pinned(plan), START)
    assert [p.id for p, _ in only] == ["2026-12"]
    assert counts.choices(logs, prod, pinned(plan, agents=["nobody"]), START) == []


# ---------------------------------------------------------------- the sources a run can read


def test_slack_github_and_empty_sources_are_not_offered(logs):
    chat = logs.logs_dir / "slack"
    chat.mkdir()
    (chat / "general.jsonl").write_text('{"ts": "1764547200.0", "text": "Synthetic."}\n')
    empty = replace(log_source("prod"), id="dev", folder="dev")
    slack = replace(log_source("prod"), id="slack", folder="slack", kind="slack")
    settings = replace(logs, log_sources=(*logs.log_sources, empty, slack))
    assert [s.id for s in counts.offered(settings)] == ["prod", "plant"]


def test_a_source_that_was_never_downloaded_is_not_known_and_not_zero(settings, plan):
    fetched = replace(log_source("prod"), id="never", folder="never", key="synthetic", url="x")
    made = replace(settings, log_sources=(fetched,))
    assert counts.offered(made) == [fetched]
    assert counts.months(made, fetched, START) is None
    assert counts.held(made, fetched, counts.period("2026-12", START), plan) is None
    assert counts.choices(made, fetched, plan, START) is None


def test_a_plants_hub_has_no_counts_before_a_fetch(settings, plan):
    hub = replace(log_source("plant"), url="https://hub.invalid", key="synthetic")
    made = replace(settings, log_sources=(hub,))
    assert counts.months(made, hub, START) is None
    assert counts.held(made, hub, counts.period("2026-12", START), plan) is None


def test_a_log_server_is_counted_by_its_metadata(settings, plan):
    source = replace(log_source("prod"), id="served", kind="logger", key="synthetic", url="x")
    made = replace(settings, log_sources=(source,))
    calls = proxylogs._server_calls(
        {
            "id": "s-1",
            "who": "agent-1",
            "calls": [
                {"id": "c1", "ts": "2026-12-03T10:00:00Z", "kinds": ["request", "response"]},
                {"id": "c2", "ts": "2026-12-04T10:00:00Z", "kinds": []},
            ],
        }
    )
    proxylogs._state(source)["index"].update(requests=calls)
    held = counts.held(made, source, counts.period("2026-12", START), plan)
    assert held == counts.Held(1, 2, 1, 1, "metadata")


# ---------------------------------------------------------------- by day


def test_the_days_of_a_month_add_up_to_its_sessions(logs):
    for name in ("prod", "plant"):
        source = logs.log_source(name)
        for month, sessions, _ in counts.months(logs, source, START):
            found = counts.days(logs, source, month, START)
            assert sum(n for n in found if n) == sessions
            assert len(found) == (month.end - month.start).days


def test_a_day_nothing_can_be_on_is_not_a_day_with_none(logs, prod):
    december = counts.days(logs, prod, counts.period("2026-12", START), START)
    assert december[29:] == (None, None)  # the 30th and the 31st are still to come
    assert None not in december[:29] and december[28] == 0  # today: none yet
    november = counts.days(logs, prod, counts.period("2026-11", START), START)
    assert november[:8] == (None,) * 8  # the source begins on the 9th
    assert None not in november[8:]
    october = counts.days(logs, prod, counts.period("2026-10", START), START)
    assert october == (None,) * 31


def test_a_session_counts_on_the_day_of_its_first_record_in_the_month(written):
    calls = [
        line(day(2026, 11, 30, 23), number=0),
        line(day(2026, 12, 2, 1), number=1),
        line(day(2026, 12, 1, 23), number=2),
        line(day(2026, 12, 1, 3), session="s-2"),
    ]
    settings, source = written(calls)
    november = counts.days(settings, source, counts.period("2026-11", START), START)
    december = counts.days(settings, source, counts.period("2026-12", START), START)
    assert (november[29], december[:3]) == (1, (2, 0, 0))


def test_the_days_of_a_plan_are_those_of_its_dates_and_senders(logs, prod, plan):
    cut = pinned(plan)
    month = counts.period("2026-12", START)
    inside = counts.within(month, cut, START)
    found = counts.days(logs, prod, inside, START, counts.senders(cut))
    assert len(found) == 31
    assert found[:9] == (None,) * 9 and found[19:] == (None,) * 12
    held = counts.held(logs, prod, month, cut)
    assert sum(n for n in found if n) == held.sessions > 0


def test_the_days_follow_new_lines_and_are_not_known_with_the_counts(written, settings):
    first = line(day(2026, 12, 5))
    made, source = written([first])
    month = counts.period("2026-12", START)
    assert counts.days(made, source, month, START)[4:6] == (1, 0)
    made, source = written([first, line(day(2026, 12, 6), session="s-2")])
    os.utime(source.path(made) / "live.jsonl", (1, 1))
    assert counts.days(made, source, month, START)[4:6] == (1, 1)
    hub = replace(log_source("plant"), url="https://hub.invalid", key="synthetic")
    assert counts.days(replace(settings, log_sources=(hub,)), hub, month, START) is None


def test_only_numbers_leave():
    """Nothing a page gets from here can name a session or a sender."""
    assert set(counts.Held.__annotations__) == {
        "sessions",
        "records",
        "kept_sessions",
        "kept_records",
        "basis",
    }


# ---------------------------------------------------------------- a line that says no time


@pytest.mark.parametrize("wrong", [1_764_547_200_000, float("nan"), float("inf"), 0, -5, 1e300])
def test_a_line_without_a_usable_time_stops_no_count_and_is_counted_apart(written, plan, wrong):
    good = line(day(2026, 12, 5))
    bad = json.dumps(json.loads(line(day(2026, 12, 6), session="s-2")) | {"time": wrong})
    settings, source = written([good, bad])
    found = counts.months(settings, source, START)
    assert [(m.id, s, r) for m, s, r in found] == [("2026-12", 1, 1)]
    assert counts.without_time(settings, source) == 1
    assert len(counts.selected(settings, source, day(1970, 1), day(9999, 12))) == 1
    held = counts.held(settings, source, counts.period("2026-12", START), plan)
    assert (held.sessions, held.records) == (1, 1)
    settings, source = written([bad])
    assert counts.months(settings, source, START) == []
    assert counts.offered(settings) == [source]  # it is there, and its line says why it is empty


def spoil(logs) -> None:
    """One more line in the synthetic source, with a time in milliseconds."""
    path = logs.logs_dir / "prod" / "live.jsonl"
    lines = path.read_text().splitlines()
    bad = json.loads(lines[-3]) | {"id": "bad", "time": 1_764_547_200_000}
    path.write_text("\n".join([*lines, json.dumps(bad)]) + "\n")


def test_a_run_leaves_such_a_line_out(journey, logs):
    j = journey.connect().agree(1)
    spoil(logs)
    j.run()
    (run,) = j.product.runs.list()
    assert run.status == "completed" and run.scope.records == 1198


def test_the_pages_stay_up_with_such_a_line(journey, pages, logs):
    j = journey.connect().agree(1)
    at = ("/data", f"{j.plan}/settings", f"{j.plan}/runs/new?period=2026-12", "/")
    assert j.lab.get("/data").status_code == 200
    before = next(g for g in pages.page.sources if g.id == "prod")
    spoil(logs)
    assert [j.lab.get(address).status_code for address in at] == [200] * 4
    j.lab.get("/data")
    after = next(g for g in pages.page.sources if g.id == "prod")
    assert after.periods == before.periods
    assert before.without_time is None
    assert after.without_time == "2 records say no usable time and are not counted."
