"""The sentences of words_run.py: one for every code that a start or a run stops with, the five
stages, and what a simulated run says of itself."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from conftest import SAMIR
from wording import NAMES, codes, literals, wrong

from server.product import words_run as words
from server.product.models import (
    RunPlan,
    RunRecord,
    RunReport,
    RunScope,
    RunSignature,
    RunSignatures,
    RunStage,
)

KEYS = ("verify", "attest", "export", "submit", "report", "offline")


def test_every_run_that_does_not_start_has_its_sentence():
    # invalid_bundle and signature are raised by a run that started already.
    for code in codes("runs") - {"invalid_bundle"}:
        said = words.not_started(code).text
        assert said.startswith("The run could not start: ")
        assert said.endswith(". Nothing was sent.")
        assert "stopped with the code" not in said, code
    assert words.not_started("box_not_ready").text == (
        "The run could not start: this server cannot reach a box. Nothing was sent."
    )


# ---------------------------------------------------------------- the five stages


def run_record(stage: str, code: str, mode: str = "box", **changes) -> RunRecord:
    at = KEYS.index(stage)
    stages = tuple(
        RunStage(
            key,
            "done" if i < at else "failed" if i == at else "not_done",
            code=code if i == at else None,
        )
        for i, key in enumerate(KEYS)
    )
    signature = RunSignature("A person", "2026-12-28T16:40:00Z", "K7Q2")
    made = RunRecord(
        id="20261229T092200Z-3f2b1c",
        number=1,
        mode=mode,
        status="failed",
        created="2026-12-29T09:22:00Z",
        finished="2026-12-29T09:22:01Z",
        by=SAMIR,
        plan=RunPlan("subscription-use", 1, "sha256:" + "0" * 64, "0" * 40, "A plan"),
        signatures=RunSignatures(signature, signature, True),
        scope=RunScope(
            "2026-12",
            "2026-12-01T00:00:00Z",
            "2027-01-01T00:00:00Z",
            False,
            "assistant-prod",
            "prod",
            28,
            1198,
            28,
            415,
            "metadata",
            "2026-12-29T09:22:00Z",
        ),
        stages=stages,
        report=None,
    )
    return replace(made, **changes)


def staged(*states: str, status: str = "running", mode: str = "box") -> RunRecord:
    """A run whose six recorded stages are in these states."""
    stages = tuple(RunStage(key, state) for key, state in zip(KEYS, states, strict=True))
    return replace(run_record("verify", "x", mode), stages=stages, status=status)


W, R, D, F, N, S = "waiting", "running", "done", "failed", "not_done", "simulated"
FIVE = [  # the six recorded states, the five shown, the stage the run is at
    ((W, W, W, W, W, W), "running", "next next next next next", 0),
    ((R, W, W, W, W, W), "running", "running next next next next", 1),
    ((D, W, W, W, W, W), "running", "done running next next next", 2),
    ((D, D, R, W, W, W), "running", "done done running next next", 3),
    ((D, D, D, W, W, W), "running", "done done running next next", 3),
    ((D, D, D, R, W, W), "running", "done done running next next", 3),
    ((D, D, D, D, R, W), "running", "done done done running next", 4),
    ((D, D, D, D, D, R), "running", "done done done done running", 5),
    ((D, D, D, D, D, D), "completed", "done done done done done", 5),
    ((D, D, F, N, N, N), "failed", "done done failed not_done not_done", 3),
    ((D, D, D, F, N, N), "failed", "done done failed not_done not_done", 3),
    ((D, D, D, D, D, F), "failed", "done done done done failed", 5),
    ((D, N, N, N, S, N), "completed", "done not_done not_done simulated not_done", 5),
    ((D, N, N, W, W, W), "running", "done not_done running next next", 3),
]


@pytest.mark.parametrize(("recorded", "status", "shown", "at"), FIVE)
def test_six_recorded_stages_are_read_as_five(recorded, status, shown, at):
    run = staged(*recorded, status=status)
    found = words.five(run)
    assert " ".join(stage.state for stage in found) == shown
    assert [stage.n for stage in found] == [1, 2, 3, 4, 5]
    assert words.reached(run) == at


SHOWN = [  # the same for a simulated run in progress: only its first stage is ever under way
    ((W, W, W, W, W, W), "next next next next next", 0),
    ((R, W, W, W, W, W), "running next next next next", 1),
    ((D, W, W, W, W, W), "done simulated next next next", 2),
    ((D, N, W, W, W, W), "done not_done simulated next next", 3),
    ((D, N, N, W, W, W), "done not_done simulated next next", 3),
    ((D, N, N, N, W, W), "done not_done not_done simulated next", 4),
    ((D, N, N, N, R, W), "done not_done not_done simulated next", 4),
    ((D, N, N, N, S, W), "done not_done not_done simulated simulated", 5),
    ((D, N, N, N, S, N), "done not_done not_done simulated not_done", 5),
]


@pytest.mark.parametrize(("recorded", "shown", "at"), SHOWN)
def test_a_simulated_run_is_at_a_stage_and_never_does_it(recorded, shown, at):
    run = staged(*recorded, mode="demo")
    found = words.five(run)
    assert " ".join(stage.state for stage in found) == shown
    assert words.reached(run) == at
    for stage in found[1:]:
        assert stage.word not in ("Done", "Under way")
        said = words.recorded(run, stage, NAMES, (), None, False)
        # No values are made yet: nothing says who made them. The counts were made at the start.
        counted = ("1,198 records counted, 415 the plan reads.",)
        assert said == (counted if stage.n == 3 and stage.state != "next" else ())


def test_the_status_of_a_run_counts_to_five():
    assert words.status(staged(W, W, W, W, W, W)) == "Starting."
    sending = staged(D, D, D, R, W, W)
    assert words.status(sending) == "Stage 3 of 5. Seal and send the data."
    assert words.row_sentence(sending) == "Stage 3 of 5: Seal and send the data"
    assert words.row_stage(sending) == ("Stage 3 of 5", "Seal and send the data")
    assert words.row_stage(staged(W, W, W, W, W, W)) is None
    done = staged(D, D, D, D, D, D, status="completed")
    assert words.status(replace(done, finished="2026-12-29T09:36:08Z")) == "Finished in 14 min 8 s."
    assert words.row_sentence(done) == ""
    simulated = staged(D, N, N, N, S, N, status="completed", mode="demo")
    at_once = replace(simulated, finished=simulated.created)
    assert words.status(at_once) == "Simulated run finished in under 1 s."
    paced = replace(simulated, finished="2026-12-29T09:22:30Z")
    assert words.status(paced) == "Simulated run finished in 30 s."
    stopped = run_record("submit", "scope_mismatch")
    assert words.status(stopped) == "Stopped at stage 3 of 5."
    assert words.row_sentence(stopped) == "Stopped at stage 3 of 5. The box refused the data."
    assert words.no_result(stopped) == "No result. Run 1 stopped at stage 3 of 5."
    cut = run_record("report", "interrupted", status="interrupted")
    assert words.status(cut) == words.row_sentence(cut) == "Interrupted at stage 4 of 5."
    assert words.no_result(cut) == "No result. Run 1 was interrupted at stage 4 of 5."


def test_how_long_each_of_the_five_took():
    """From the first start to the last end of its recorded stages. A stage without times, or
    still under way, says nothing."""
    at = "2026-12-29T09:22:{:02}Z".format
    run = staged(D, D, D, D, R, W)
    timed = (
        replace(run.stages[0], started=at(0), finished=at(2)),
        replace(run.stages[1], started=at(2), finished=at(2)),
        replace(run.stages[2], started=at(3), finished=at(10)),  # stage 3 is two records
        replace(run.stages[3], started=at(10), finished=at(48)),
        replace(run.stages[4], started=at(48)),
        run.stages[5],
    )
    run = replace(run, stages=timed)
    assert [words.took(run, n) for n in range(1, 6)] == ["2 s", "under 1 s", "45 s", "", ""]
    simulated = staged(D, N, N, N, S, N, status="completed", mode="demo")
    assert [words.took(simulated, n) for n in range(1, 6)] == [""] * 5  # no time was recorded


def test_what_the_plan_reads_of_a_run_beside_its_counts():
    scope = run_record("verify", "x").scope  # 28 sessions, 1,198 records; 28 and 415 read
    assert words.sessions_kept(scope) == "" and words.records_kept(scope) == "415 read by the plan"
    one = replace(scope, kept_sessions=1, kept_records=1198)
    assert words.sessions_kept(one) == "1 read by the plan" and words.records_kept(one) == ""
    inside = replace(scope, kept_sessions=None, kept_records=None, basis="keywords")
    assert words.sessions_kept(inside) == ""
    assert words.records_kept(inside) == "which ones the plan reads is decided inside the box"
    assert words.named_in_plan("assistant-prod") == "assistant-prod in the plan"
    assert "data source" in words.not_started("no_source").text


# ---------------------------------------------------------------- runs that stopped


STOPPED = [  # the stage, its code, who signed badly; what happened; what to do
    (
        ("verify", "invalid_signature", "box", ("auditor",)),
        "Halden Assurance's signature on version 1 is not valid with this server's root keys.",
        "Sign the version again, or check the server's keys.",
    ),
    (
        ("verify", "damaged", "demo", ()),
        "Version 1 on this server does not match its plan digest.",
        "Tell the operator of this server.",
    ),
    (
        ("attest", "attestation_failed", "box", ()),
        "The box did not prove which software it runs. Nothing was sent.",
        "Run again, or ask the box's operator.",
    ),
    (
        ("submit", "scope_mismatch", "box", ()),
        "The box refused the data: a record lies outside the period.",
        "Nothing in the plan needs to change. Run again.",
    ),
    (
        ("submit", "model_unavailable", "box", ()),
        "This server could not reach the box, or the box was not ready.",
        "Nothing in the plan needs to change. Run again.",
    ),
    (
        ("report", "model_unavailable", "box", ()),
        "No report came back from the box.",
        "Nothing in the plan needs to change. Run again.",
    ),
    (
        ("report", "report_binding_mismatch", "box", ()),
        "The report that came back could not be verified. It was not kept.",
        "Tell the Snoopy team.",
    ),
    (
        ("report", "invalid_output", "demo", ()),
        "The values of this simulated run do not fit the plan's report.",
        "Correct demo/results.json in the repository, or remove it.",
    ),
    (
        ("submit", "code_of_tomorrow", "box", ()),
        "Stage 3 failed: the box did not accept the data.",
        "Tell the Snoopy team.",
    ),
]


@pytest.mark.parametrize(("case", "happened", "can_do"), STOPPED, ids=lambda v: str(v)[:40])
def test_why_a_run_stopped(case, happened, can_do):
    stage, code, mode, broken = case
    said = words.failure(run_record(stage, code, mode), NAMES, broken)
    assert (said.happened, said.code, said.to_do) == (happened, code, can_do)
    assert said.came_out == "No report."


@pytest.mark.parametrize("stage", KEYS)
def test_a_fault_of_the_server_is_not_blamed_on_the_box_or_the_plan(stage):
    run = run_record(stage, "internal_error")
    said = words.failure(run, NAMES, ())
    assert said.happened == "This server could not finish the stage."
    assert words.row_sentence(run).endswith(". This server could not finish it.")


def test_a_failed_report_of_the_box_says_what_came_out():
    report = RunReport("box", "failed", None, "model_unavailable", None, 98, "c2ln")
    run = run_record("report", "model_unavailable", report=report)
    said = words.failure(run, NAMES, ())
    assert said.happened == "The box got no answer from the model."
    assert said.came_out == ("The box signed a report that says only: failed. No values came out.")
    assert words.row_sentence(run) == "Stopped at stage 4 of 5. The model did not answer."


def test_an_interrupted_run():
    run = run_record("report", "interrupted", status="interrupted")
    said = words.failure(run, NAMES, ())
    assert (said.happened, said.code) == (
        "The server restarted while this run was in progress. It was not resumed.",
        None,
    )
    assert words.failure(run_record("report", "x", status="completed"), NAMES, ()) is None


# ---------------------------------------------------------------- a simulated run


def test_the_check_of_a_simulated_run_is_called_real_only_when_it_was_made():
    whole = "Simulated. No box is contacted. The signature check and the counts are real."
    assert words.simulated_run(staged(D, N, N, N, S, N, mode="demo")) == whole
    assert words.simulated_run(run_record("verify", "invalid_signature", "demo")) == whole
    for code in ("internal_error", "interrupted"):
        said = words.simulated_run(run_record("verify", code, "demo"))
        assert said == "Simulated. No box is contacted. The counts are real."


def test_a_simulated_result_says_who_made_the_values():
    assert words.simulated_result("authored", NAMES) == (
        "Simulated. No box was contacted. Northwind Labs wrote these values in advance: the plan"
        " did not run. They are not measured from the data."
    )
    assert words.simulated_result("generated", NAMES) == (
        "Simulated. No box was contacted. This server made up these values. They may contradict"
        " each other."
    )
    assert words.simulated_list(True) == "Simulated on synthetic data."
    assert words.simulated_list(False) == "Simulated."  # the data may be real


# ---------------------------------------------------------------- what a run reads and gives


def test_what_a_plan_reads_of_a_month():
    said = words.reads("The plan", 415, 1198, "requests only")
    assert said == "The plan reads 415 of the 1,198 records: requests only."
    assert words.reads("The plan", 1198, 1198, "") == "The plan reads all 1,198 records."
    assert words.reads("The plan", 0, 3, "requests only") == (
        "The plan reads none of the 3 records."
    )
    inside = "Which records the plan reads is decided inside the box."
    assert words.reads("The plan", None, 3, "") == inside
    assert words.from_sessions(28, 28) is None and words.from_sessions(None, 28) is None
    assert words.from_sessions(1, 28) == "They come from 1 of the 28 sessions."
    assert words.kinds(["request"]) == "requests only"
    assert words.kinds(["request", "response", "tool_call", "tool_result"]) == ""


def test_one_value_and_several():
    assert words.result_line(3, False, True) == "These 3 values are everything that left the box."
    assert words.result_line(1, False, True) == "This 1 value is everything that left the box."
    assert words.result_line(3, True, False) == (
        "A real run releases these 3 values and nothing else."
    )
    assert "left the box" not in words.result_line(3, False, False)


def test_a_report_that_can_hold_records_is_not_said_to_hold_no_data():
    never = "Halden Assurance never receives the data."
    assert words.real_before(1, 3, NAMES, False, False).endswith(never)
    assert never not in words.real_before(1, 3, NAMES, True, False)
    assert never not in words.real_before(1, 3, NAMES, False, True)


# ---------------------------------------------------------------- the voice


STOPPED_USING = ("log source", "details of the run", "read the report", "of 6", "please", "just")


def test_the_words_of_a_run():
    for text in literals("words_run.py"):
        assert not wrong(text), text
        assert "!" not in text
        assert not [word for word in STOPPED_USING if re.search(rf"\b{word}\b", text.lower())]


def test_a_stage_is_said_in_one_short_sentence():
    assert [stage.n for stage in words.STAGES] == [1, 2, 3, 4, 5]
    for stage in words.STAGES:
        for sentence in re.split(r"(?<=\.) ", f"{stage.what} {stage.why}"):
            assert len(sentence.split()) <= 14, sentence
