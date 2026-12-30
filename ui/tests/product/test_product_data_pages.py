"""Data, and Home's blocks of it: what this server holds by source
and by month, drawn day by day, which runs covered which month, and the way to start one.
Counts only."""

from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest
from conftest import INES, SAMIR, log_source
from test_product_contract import beams, problems, texts

from server.product import counts, views
from server.product.pages import context, data


def checked(page):
    assert not list(problems(page, views.DataPage, "page"))
    assert not list(beams(page))  # this page has no main action
    assert not [text for text in texts(page) if re.search("[\u2013\u2014]", text)]
    return page


def source(page, wanted="prod"):
    return next(one for one in page.sources if one.id == wanted)


def test_the_data_before_any_plan(journey, pages):
    j = journey
    for browser in (j.lab, j.auditor):
        assert browser.get("/data").status_code == 200
        page = checked(pages.page)
        assert page.lead == "Usage logs on this server, by source and by month. Counts only."
        assert (page.help.topic, page.synthetic.text) == ("data", "Synthetic data")
        assert [one.id for one in page.sources] == ["prod", "plant"]
        prod = source(page)
        assert (prod.sessions, prod.records, prod.dates) == ("59", "1,911", "9 Nov to 27 Dec 2026")
        assert (prod.unknown, prod.without_time) == (None, None)
        december, november = prod.periods
        assert (december.id, december.text, december.pill.text) == (
            "prod-2026-12",
            "December 2026",
            "Not over yet",
        )
        assert (december.sessions, december.records) == (28, 1198)
        assert (december.share, november.share, november.pill) == (100, 60, None)
        assert source(page, "plant").periods[0].share == 69  # of the largest of all sources
        # A real chart of sessions per day: its bars add up to the month.
        for month in (december, november):
            drawn = [int(n) for n in re.findall(r"<title>\d+: (\d+)</title>", month.days.svg)]
            assert sum(drawn) == month.sessions
            assert month.days.svg.count('class="chart-bar"') == len([n for n in drawn if n])
            assert month.days.caption == f"Sessions per day, UTC. Most in a day: {max(drawn)}."
        assert all(not p.runs and not p.new_runs for p in prod.periods)


def test_the_runs_that_covered_a_month_and_the_way_to_start_one(journey, pages):
    """A source belongs to no plan: a month lists the runs that read it, of any plan, and
    offers a run to every plan that can start one on it."""
    j = journey.connect(source=None)
    j.auditor.get("/data")
    prod = source(checked(pages.page))
    assert [period.new_runs for period in prod.periods] == [(), ()]  # no version is agreed

    j.agree(1)
    j.run("2026-11")
    j.run("2026-11")
    third = j.lab.post(f"{j.plan}/runs/new", data={"period": "2026-12", "source": "plant"})
    assert third.headers["location"] == f"{j.plan}/runs/3"
    j.auditor.get("/data")
    december, november = source(checked(pages.page)).periods
    assert (december.runs, len(november.runs)) == ((), 2)
    assert [row.obj.href for row in november.runs] == [f"{j.plan}/runs/2", f"{j.plan}/runs/1"]
    assert all([pill.text for pill in row.pills] == ["Simulated"] for row in november.runs)
    (start,) = december.new_runs
    assert (start.text, start.href, start.note) == (
        "New run",
        f"{j.plan}/runs/new?source=prod&period=2026-12",
        None,  # one plan can run it: the button need not name it
    )
    # The run over plant's December stands under plant, and nowhere else.
    (plant,) = source(pages.page, "plant").periods
    assert [row.obj.href for row in plant.runs] == [f"{j.plan}/runs/3"]
    assert plant.new_runs[0].href == f"{j.plan}/runs/new?source=plant&period=2026-12"
    j.lab.get(plant.new_runs[0].href)
    assert pages.page.source == "plant"
    assert [card.id for card in pages.page.periods if card.chosen] == ["2026-12"]


def test_a_signature_that_no_longer_verifies_takes_the_start_away(journey, pages, keys):
    j = journey.connect().agree(1)
    trust = keys.trust | {"auditor_key": keys.trust["logger_key"]}
    keys.trust_file.write_text(json.dumps(trust))
    j.lab.get("/data")
    assert [period.new_runs for period in source(checked(pages.page)).periods] == [(), ()]


def test_a_plan_whose_stored_version_is_damaged_leaves_the_data_readable(journey, pages):
    j = journey.connect().agree(1)
    (j.product.store.version_dir(j.id, 1) / "plan.json").write_bytes(b"{}\n")
    assert j.auditor.get("/data").status_code == 200
    prod = source(checked(pages.page))
    assert (prod.sessions, [period.new_runs for period in prod.periods]) == ("59", [(), ()])


def test_a_plan_that_names_its_own_dates_cannot_run_over_another_month(journey, pages):
    j = journey.connect()
    scope = (
        '{ agents: [agent-1], window_start: "2026-12-10T00:00:00Z",'
        ' window_end: "2026-12-20T00:00:00Z" }'
    )
    files = j.example[1]
    assert "{ agents: [] }" in files["plan.yaml"]
    j.push(files | {"plan.yaml": files["plan.yaml"].replace("{ agents: [] }", scope)})
    j.agree(2)
    j.lab.get("/data")
    december, november = source(checked(pages.page)).periods
    assert november.new_runs == () and len(december.new_runs) == 1
    assert (december.sessions, november.sessions) == (28, 31)  # the source's, not the plan's
    j.lab.get(december.new_runs[0].href)
    (card,) = pages.page.periods
    assert card.sessions < 28  # what its own dates and senders leave
    # The days outside the plan's dates are not drawn: ten days at most hold a mark.
    assert 0 < card.days.svg.count("<rect") <= 10


def test_only_counts_reach_the_page(journey, pages, logs):
    """No sender, no session and no text of the source is on it."""
    j = journey.connect().agree(1)
    j.lab.get("/data")
    said = " ".join(texts(checked(pages.page)))
    lines = (logs.logs_dir / "prod" / "live.jsonl").read_text().splitlines()
    for line in lines[:: len(lines) // 20]:
        call = json.loads(line)
        for held in (call["who"], call["request_headers"].get("x-claude-code-session-id")):
            assert not held or held not in said


def test_a_server_whose_data_may_be_real_does_not_call_it_synthetic(journey, pages):
    j = journey
    j.product.config = replace(j.product.config, synthetic_logs=False)
    j.lab.get("/data")
    assert pages.page.synthetic is None
    assert "ynthetic" not in " ".join(texts(pages.page))


def test_a_source_that_is_not_counted_yet_and_a_server_without_data(journey, monkeypatch):
    ctx = journey.product.context()
    far = replace(log_source("prod"), id="far")
    monkeypatch.setattr("server.product.counts.offered", lambda settings: [far])
    monkeypatch.setattr("server.product.counts.months", lambda *given: None)
    page = checked(data.data(ctx, INES))
    (only,) = page.sources
    assert only.unknown == "Counts are not known yet."
    assert (only.sessions, only.records, only.dates) == ("", "", "")
    assert (only.periods, page.empty) == ((), None)
    monkeypatch.setattr("server.product.counts.offered", lambda settings: [])
    page = checked(data.data(ctx, SAMIR))
    assert page.sources == ()
    assert page.empty == views.Empty("This server holds no data that can be run.")


# ---------------------------------------------------------------- Home


def blocks(j, person=INES):
    ctx = j.product.context()
    found = data.blocks(ctx, person, context.all_plans(ctx, person)[0])
    for block in found:
        assert not list(problems(block, views.DataBlock, "block"))
    return found


def test_the_blocks_of_home_are_the_sources_a_plan_reads(journey):
    (first,) = blocks(journey)  # no plan reads one yet: the first source
    assert first.id == "prod" and first.line.startswith("59 sessions, 1,911 records")
    j = journey.connect().agree(1)
    (prod,) = blocks(j)
    assert (prod.id, prod.line) == (
        "prod",
        "59 sessions, 1,911 records, 9 Nov to 27 Dec 2026",
    )
    assert prod.months == (
        views.DataMonth("Nov", "November 2026", 31, 100, False, True),
        views.DataMonth("Dec", "December 2026", 28, 90, False, False),
    )
    j.run("2026-11")
    assert [month.covered for month in blocks(j, SAMIR)[0].months] == [True, False]
    # The source is chosen when a run starts: Home follows the plan's last run.
    j.lab.post(f"{j.plan}/runs/new", data={"period": "2026-12", "source": "plant"})
    (plant,) = blocks(j)
    assert (plant.id, [month.covered for month in plant.months]) == ("plant", [True])


@pytest.mark.parametrize(
    ("held", "shown"),
    [
        ({"2026-12": 4}, [("Dec", 4)]),
        ({"2026-10": 2, "2026-12": 4}, [("Oct", 2), ("Nov", 0), ("Dec", 4)]),
        (
            {"2025-01": 1, "2026-02": 3},
            [("Sep", 0), ("Oct", 0), ("Nov", 0), ("Dec", 0), ("Jan", 0), ("Feb", 3)],
        ),
    ],
)
def test_home_shows_six_months_and_no_gap(journey, monkeypatch, held, shown):
    """A month that holds nothing has its column: without it the others would seem to touch."""
    j = journey.connect()
    now = j.product.config.now()
    given = [(counts.period(month, now), n, n) for month, n in sorted(held.items(), reverse=True)]
    monkeypatch.setattr(counts, "months", lambda *args: given)
    (block,) = blocks(j)
    assert [(month.text, month.sessions) for month in block.months] == shown
    assert max(month.height for month in block.months) == 100
