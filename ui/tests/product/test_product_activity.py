"""Activity: what is recorded, for whom, and that the same acts told again from the records are
the same events."""

from __future__ import annotations

import json
import logging
from dataclasses import replace

import pytest
from conftest import INES, SAMIR

from server.product import activity as module
from server.product.activity import Activity, Happening, derive
from server.product.models import RequestRecord, ReviewPass
from server.product.review import add_event
from server.product.store import from_json

AT = "2026-12-29T10:{:02}:00Z"


def event(minute: int, name: str, **more) -> Happening:
    given = {"group": "versions", "kind": "proposed", "seen_by": "both"} | more
    return Happening(name, AT.format(minute), plan_id="a", plan_created=AT.format(0), **given)


@pytest.fixture
def told(tmp_path) -> Activity:
    made = Activity(tmp_path / "activity.jsonl")
    made.open()
    return made


def keys(answer) -> list[str]:
    return [one.key for one in answer[0]]


# ---------------------------------------------------------------- the file


def test_an_act_is_told_once_however_often_it_is_added(told):
    told.add(event(1, "one"), event(2, "two"), event(1, "one"))
    told.add(event(2, "two"))
    assert keys(told.read(INES)) == ["two", "one"]
    lines = told.path.read_text().splitlines()
    assert len(lines) == 2 and from_json(Happening, json.loads(lines[0])) == event(1, "one")
    before = told.path.read_bytes(), told.path.stat().st_mtime_ns
    told.add()
    told.add(event(1, "one"))
    assert (told.path.read_bytes(), told.path.stat().st_mtime_ns) == before


def test_a_line_cut_by_a_crash_goes_and_a_line_nobody_can_read_stays(told, caplog):
    told.add(event(1, "one"))
    whole = told.path.read_bytes()
    told.path.write_bytes(b'{"key": 1}\nnot JSON\n' + whole + whole[: len(whole) // 2])
    again = Activity(told.path)
    with caplog.at_level(logging.WARNING):
        again.open()
    assert told.path.read_bytes() == b'{"key": 1}\nnot JSON\n' + whole
    assert keys(again.read(INES)) == ["one"]
    assert "2" in caplog.text and "not JSON" not in caplog.text
    again.add(event(2, "two"))  # after the last whole line
    assert keys(again.read(INES)) == ["two", "one"]
    assert told.path.read_bytes().startswith(b'{"key": 1}\nnot JSON\n' + whole)


def test_the_newest_is_first_and_a_filter_is_kept_across_pages(told):
    for minute in range(10):
        group = "runs" if minute % 2 else "reviews"
        told.add(event(minute, str(minute), group=group, kind="x"))
    told.add(event(3, "late"))  # told late: it stands at its own time
    first, before = told.read(INES, limit=4)
    assert [one.key for one in first] == ["9", "8", "7", "6"] and before == AT.format(6)
    second, before = told.read(INES, limit=4, before=before)
    assert [one.key for one in second] == ["5", "4", "late", "3"] and before == AT.format(3)
    assert keys(told.read(INES, limit=4, before=before)) == ["2", "1", "0"]
    assert told.read(INES, before=AT.format(0)) == ([], None)
    assert keys(told.read(INES, group="runs", limit=2)) == ["9", "7"]
    assert told.read(INES, plan_id="b") == ([], None)
    assert told.read(INES, limit=0)[0] == first[:1]


def test_a_page_never_cuts_inside_one_second(told):
    told.add(*(event(5, f"same-{i}") for i in range(6)), event(4, "before"))
    first, cursor = told.read(INES, limit=3)
    assert len(first) == 6 and cursor == AT.format(5)
    assert keys(told.read(INES, limit=3, before=cursor)) == ["before"]


def test_the_auditor_never_reads_what_is_for_the_lab(told):
    told.add(event(1, "both"), event(2, "lab", seen_by="lab"))
    assert keys(told.read(INES)) == ["lab", "both"]
    assert told.read(SAMIR) == ([event(1, "both")], None)
    # Nor a trace of it: no cursor to an older page that the other one hides.
    assert told.read(SAMIR, limit=1)[1] is None


# ---------------------------------------------------------------- what the product records


@pytest.fixture
def story(journey, example):
    """Every act the product knows today, through its own addresses."""
    j = journey.connect()
    j.push(2)
    there = f"{j.plan}/versions/2"
    j.lab.post(f"{there}/lines", data={"file": "plan.yaml", "line": "3", "body": "Look."})
    j.auditor.post(f"{there}/comments", data={"body": "Read."})
    j.auditor.post(f"{there}/threads/t1/replies", data={"body": "Seen."})
    j.auditor.post(f"{there}/threads/t1/resolve")
    j.agree(2)
    j.run()
    j.push(3)
    j.push(2)  # back to the agreed one
    bad = example[3]["plan.yaml"].replace("steps/sessions.py", "steps/none.py")
    assert j.push({"plan.yaml": bad}) == "check-failed"
    j.push(3)
    return j


def test_each_act_is_an_event_with_its_place(story):
    told = story.product.store.activity.read(INES, limit=100)[0][::-1]
    seen = [(one.group, one.kind, one.by and one.by.username, one.n) for one in told]
    assert sorted(seen, key=str) == sorted(
        [
            ("versions", "connected", "ines", None),
            ("versions", "proposed", None, 1),
            ("versions", "proposed", None, 2),
            ("reviews", "line", "ines", 2),
            ("reviews", "commented", "samir", 2),
            ("reviews", "resolved", "samir", 2),
            ("signatures", "signed", "ines", 2),
            ("signatures", "approved", "samir", 2),
            ("signatures", "agreed", None, 2),
            ("runs", "started", "ines", 2),
            ("runs", "finished", None, None),
            ("versions", "proposed", None, 3),
            ("versions", "reverted", None, 2),
            ("versions", "not_built", None, None),
            ("versions", "back", None, 3),
        ],
        key=str,
    )
    by_kind = {one.kind: one for one in told}
    assert (by_kind["line"].file, by_kind["line"].line) == ("plan.yaml", 3)
    assert by_kind["reverted"].other == 3 and by_kind["proposed"].n == 3
    ran, ended = by_kind["started"], by_kind["finished"]
    assert (ran.run, ran.period, ran.simulated) == (1, "2026-12", True)
    assert (ended.run, ended.count, ended.simulated) == (1, 4, True)
    assert by_kind["not_built"].seen_by == "lab"
    assert by_kind["not_built"].commit == story.repo.heads[-2]


def test_nothing_that_was_written_is_in_an_event(story):
    """What people wrote is on the version's page. An event says where, never what."""
    told = story.product.store.activity.path.read_text()
    for text in ("Look.", "Read.", "Seen.", story.repo.url, "Count the share"):
        assert text not in told


def test_a_reply_is_no_event(story):
    kinds = [e.kind for e in story.product.store.proposal(story.id, 1).events]
    assert kinds.count("comment") == 1 and kinds.count("thread") == 1


def test_the_records_tell_the_same_events_again(story):
    """The one path that repairs a crash and tells the past of a folder that was moved."""
    store, runs = story.product.store, story.product.runs.list()
    told = store.activity.read(INES, limit=100)[0]
    again = derive(store, runs)
    unrecorded = {"source"}  # its time is in no record
    assert {one.key: one for one in again} == {
        one.key: one for one in told if one.kind not in unrecorded
    }
    before = store.activity.path.read_bytes()
    store.activity.add(*again)
    assert store.activity.path.read_bytes() == before


def test_what_a_crash_left_out_is_told_at_its_own_time(story):
    store, runs = story.product.store, story.product.runs.list()
    told = store.activity.read(INES, limit=100)[0]
    lines = store.activity.path.read_bytes().splitlines(keepends=True)
    store.activity.path.write_bytes(b"".join(lines[:4]))
    again = Activity(store.activity.path)
    again.open()
    again.add(*derive(store, runs))
    assert {one.key for one in again.read(INES, limit=100)[0]} == {one.key for one in told}
    assert [one.at for one in again.read(INES, limit=100)[0]] == [one.at for one in told]


# ---------------------------------------------------------------- reviews and requests


@pytest.fixture
def reviewed(journey):
    """The proposal of version 1 with a finished review of each outcome and a withdrawal, as
    the review itself writes them."""
    j = journey.connect()
    at, proposal = "2026-12-29T10:20:00Z", j.product.store.proposal(j.id, 1)
    outcomes = (("comment", "Read.", ("t1", "t2")), ("changes", "", ("t3",)), ("approved", "", ()))
    for k, (outcome, body, threads) in enumerate(outcomes, 1):
        done = ReviewPass(f"r{k}", 1, SAMIR, at, at, outcome, body, threads, "a" * 32)
        proposal = replace(proposal, reviews=(*proposal.reviews, done))
        proposal = add_event(proposal, "reviewed", at, n=1, by=SAMIR, review=done.id)
        if outcome == "changes":
            asked = RequestRecord("q1", 1, "r2", SAMIR, at, "open")
            proposal = replace(proposal, requests=(asked,))
            proposal = add_event(proposal, "withdrew", at, n=1, by=SAMIR, request="q1")
    proposal = add_event(proposal, "signed", at, n=1, party="auditor", by=SAMIR, review="r3")
    return j, proposal


def test_a_review_is_one_event_and_an_approval_is_its_signature(reviewed):
    j, proposal = reviewed
    j.product.store.save_proposal(j.id, proposal)
    told = [
        one
        for one in j.product.store.activity.read(INES)[0]
        if one.group in ("reviews", "signatures")
    ]
    assert [(one.kind, one.count) for one in told[::-1]] == [
        ("reviewed", 3),  # two on lines, and the overall one
        ("requested", None),
        ("withdrew", None),
        ("approved", None),
    ]
    assert all(one.by == SAMIR and one.n == 1 and one.seen_by == "both" for one in told)


def test_an_event_that_points_at_nothing_is_not_told(reviewed):
    j, proposal = reviewed
    broken = replace(proposal, reviews=(), threads=())
    plan = j.record()
    kinds = [one and one.kind for one in (module.of_event(plan, broken, e) for e in broken.events)]
    assert kinds == ["proposed", None, None, "withdrew", None, "approved"]


# ---------------------------------------------------------------- a plan that is gone


def test_a_removed_plan_is_told_to_the_lab_and_its_id_can_be_used_again(journey):
    j = journey.connect()
    first = j.record().created
    j.clock.tick(600)
    assert j.lab.post(f"{j.plan}/remove").status_code == 303
    j.clock.tick(600)
    made = j.product.sync.connect(INES, j.repo.url, "main", "/")
    j.product.sync.wait(made)
    second = j.record().created
    assert second != first
    read = j.product.store.activity.read
    assert [one.kind for one in read(INES)[0]].count("connected") == 2
    assert {one.plan_created for one in read(INES)[0]} == {first, second}
    assert "removed" in [one.kind for one in read(INES)[0]]
    assert "removed" not in [one.kind for one in read(SAMIR)[0]]


def test_a_connection_that_failed_is_no_event(site, repo, example):
    made, there = site(), repo({"plan.yaml": "title: x"})
    job = made.lab.post("/connect", data={"url": there.url, "branch": "main"}).headers["location"]
    made.product.sync.wait(job.rsplit("/", 1)[1])
    assert made.product.store.activity.read(INES) == ([], None)


def test_a_run_that_stopped_says_at_which_of_the_five_stages(journey):
    j = journey.connect().agree(1)
    j.run()
    (run,) = j.product.runs.list()
    for key, stage in (("verify", 1), ("attest", 2), ("export", 3), ("submit", 3), ("offline", 5)):
        stages = tuple(
            replace(one, state="failed" if one.key == key else "not_done") for one in run.stages
        )
        stopped = module.of_run(j.record(), replace(run, status="failed", stages=stages))[1]
        assert (stopped.kind, stopped.stage, stopped.simulated) == ("stopped", stage, True)
    running = replace(run, status="running", finished=None)
    assert [one.kind for one in module.of_run(j.record(), running)] == ["started"]
