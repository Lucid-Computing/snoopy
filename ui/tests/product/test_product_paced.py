"""A simulated run that shows its stages (AIAB_DEMO_STAGE_SECONDS): it stays at each of the five
for a while, says nothing that did not happen, and leaves the record it would leave at once.

No test waits: the server's sleep is a gate that the test opens."""

from __future__ import annotations

import re
import shutil
import threading
from dataclasses import replace

import pytest
from conftest import INES, SAMIR
from test_product_run_pages import checked
from test_product_runs import ID, desk, states  # noqa: F401  (desk is a fixture)

from server.product import words_run
from server.product.pages import run as run_page
from server.product.runs import Runs, claims
from server.product.store import to_json

SECONDS = 6
LONG = 30  # seconds before a test that is stuck gives up
SIMULATED = "Simulated. No box is contacted. The signature check and the counts are real."
STORED = [  # the six recorded stages while each of the five is shown
    ("running", "waiting", "waiting", "waiting", "waiting", "waiting"),
    ("done", "waiting", "waiting", "waiting", "waiting", "waiting"),
    ("done", "not_done", "waiting", "waiting", "waiting", "waiting"),
    ("done", "not_done", "not_done", "not_done", "waiting", "waiting"),
    ("done", "not_done", "not_done", "not_done", "simulated", "waiting"),
]
SHOWN = [  # the words of the five
    ("Under way", "Next", "Next", "Next", "Next"),
    ("Done", "Simulated", "Next", "Next", "Next"),
    ("Done", "Not done", "Simulated", "Next", "Next"),
    ("Done", "Not done", "Not done", "Simulated", "Next"),
    ("Done", "Not done", "Not done", "Simulated", "Simulated"),
]


class Gate:
    """``config.sleep``: the thread of a run stops here until the test lets it go. The clock moves
    by what the thread asked for."""

    def __init__(self, clock) -> None:
        self.clock, self.asked = clock, []
        self.arrived, self.go = threading.Semaphore(0), threading.Semaphore(0)

    def __call__(self, seconds: float) -> None:
        self.asked.append(seconds)
        self.arrived.release()
        assert self.go.acquire(timeout=LONG)
        self.clock.tick(seconds)

    def wait(self) -> None:
        assert self.arrived.acquire(timeout=LONG), "the run did not reach its next stage"

    def open(self) -> None:
        self.go.release()


@pytest.fixture
def gate(clock):
    return Gate(clock)


@pytest.fixture(autouse=True)
def crashed(monkeypatch):
    """No thread of a run may end with an exception."""
    seen = []
    monkeypatch.setattr(threading, "excepthook", lambda args: seen.append(args.exc_value))
    yield seen
    assert seen == []


def paced(runs: Runs, sleep) -> None:
    runs.config = replace(runs.config, stage_seconds=SECONDS, sleep=sleep)


def ended(run_id: str) -> None:
    """The thread of the run has ended."""
    for thread in threading.enumerate():
        if thread.name == f"run-{run_id}":
            thread.join(LONG)
            assert not thread.is_alive()


def to_the_end(gate: Gate, run_id: str, left: int = 5) -> None:
    for _ in range(left):
        gate.wait()
        gate.open()
    ended(run_id)


# ---------------------------------------------------------------- the record


def test_without_a_time_nothing_waits_and_the_run_ends_in_start(desk):  # noqa: F811
    desk.plan()
    desk.runs.config = replace(desk.config, sleep=lambda seconds: pytest.fail("it waited"))
    run = desk.start()
    assert run.status == "completed"
    assert not [t for t in threading.enumerate() if t.name.startswith("run-")]


def test_a_paced_run_stays_at_each_stage_and_records_only_what_happened(desk, gate):  # noqa: F811
    desk.plan()
    paced(desk.runs, gate)
    run_id = desk.runs.start(ID, "2026-12", SAMIR)
    for n, stored in enumerate(STORED, 1):
        gate.wait()
        run = desk.runs.run(run_id)
        assert (run.status, run.finished) == ("running", None)
        assert tuple(states(run).values()) == stored
        assert words_run.reached(run) == n
        said = claims(run)
        assert said.simulated and not said.attested and not said.verified
        assert said.signed == (n > 1)
        assert (run.report is None) == (n < 5)
        assert (run.box, run.input, run.verification) == (None, None, None)
        # Nothing of a stage that is shown is written down, not even that it began.
        for stage in run.stages[1:4]:
            assert (stage.started, stage.finished, stage.code) == (None, None, None)
        gate.open()
    ended(run_id)
    assert gate.asked == [SECONDS] * 5
    assert desk.runs.run(run_id).status == "completed"


def told(desk, run) -> list:  # noqa: F811
    """What Activity holds of this run, oldest first."""
    kept, _ = desk.store.activity.read(SAMIR)
    return [
        (one.kind, one.by, one.n, one.period, one.count, one.simulated)
        for one in reversed(kept)
        if one.run == run.number
    ]


def test_the_record_of_a_paced_run_is_that_of_an_unpaced_one(desk, gate, clock):  # noqa: F811
    desk.plan()
    at_once = desk.start()
    clock.tick()
    paced(desk.runs, gate)
    run_id = desk.runs.start(ID, "2026-12", SAMIR)
    to_the_end(gate, run_id)
    run = desk.runs.run(run_id)

    def meaning(value):
        """The record without its id, its number and the moments; whether there is a moment
        stays."""
        if isinstance(value, dict):
            return {
                key: (item is not None)
                if key in ("created", "started", "finished", "counted")
                else meaning(item)
                for key, item in value.items()
                if key not in ("id", "number")
            }
        return [meaning(item) for item in value] if isinstance(value, list) else value

    assert meaning(to_json(run)) == meaning(to_json(at_once))
    assert told(desk, run) == told(desk, at_once)
    assert [one[0] for one in told(desk, run)] == ["started", "finished"]
    # Its times are the true ones: five stages of six seconds.
    assert (run.created, run.finished) == ("2026-12-29T10:13:00Z", "2026-12-29T10:13:30Z")
    assert run.stages[0].finished == "2026-12-29T10:13:06Z"
    assert words_run.status(run) == "Simulated run finished in 30 s."
    assert words_run.status(at_once) == "Simulated run finished in under 1 s."


def test_no_lock_is_held_while_a_run_is_shown(desk, gate):  # noqa: F811
    desk.plan()
    paced(desk.runs, gate)
    run_id = desk.runs.start(ID, "2026-12", SAMIR)
    for _ in range(5):
        gate.wait()
        free = threading.Event()

        def take(free=free):
            with desk.store.git_lock(ID), desk.store.lock(ID):
                free.set()

        threading.Thread(target=take, daemon=True).start()
        assert free.wait(LONG)
        gate.open()
    ended(run_id)


def test_two_runs_started_together_both_go_on(desk, clock):  # noqa: F811
    """Each stage of the one waits for the same stage of the other: alone, neither would end."""
    desk.plan()
    both = threading.Barrier(2)
    paced(desk.runs, lambda seconds: both.wait(LONG))
    made = [desk.runs.start(ID, "2026-12", person) for person in (SAMIR, INES)]
    for run_id in made:
        ended(run_id)
    runs = [desk.runs.run(run_id) for run_id in made]
    assert [(run.number, run.status) for run in runs] == [(1, "completed"), (2, "completed")]


# ---------------------------------------------------------------- what cuts it short


@pytest.mark.parametrize("n", range(1, 6))
def test_a_server_that_stops_leaves_a_run_that_the_next_one_ends(desk, gate, clock, n):  # noqa: F811
    desk.plan()
    paced(desk.runs, gate)
    run_id = desk.runs.start(ID, "2026-12", SAMIR)
    for _ in range(n - 1):
        gate.wait()
        gate.open()
    gate.wait()
    clock.tick()
    again = Runs(desk.store, desk.signing, lambda: desk.settings, desk.config)
    again.recover()
    cut = again.run(run_id)
    assert cut.status == "interrupted" and cut.finished is not None
    assert words_run.status(cut) == f"Interrupted at stage {n} of 5."
    assert [one.word for one in words_run.five(cut)] == [
        "Not done" if word in ("Under way", "Next") or i + 1 == n else word
        for i, word in enumerate(SHOWN[n - 1])
    ]
    assert not claims(cut).attested and not claims(cut).verified
    # A thread that outlived its server changes nothing.
    gate.open()
    ended(run_id)
    assert again.run(run_id) == cut


def test_a_plan_or_a_run_that_is_gone_stops_nothing_else(desk, gate):  # noqa: F811
    desk.plan()
    paced(desk.runs, gate)
    run_id = desk.runs.start(ID, "2026-12", SAMIR)
    gate.wait()
    shutil.rmtree(desk.store.root / "plans" / ID)
    gate.open()
    to_the_end(gate, run_id, 4)  # the run holds its own copy of the plan
    assert desk.runs.run(run_id).status == "completed"


def test_a_run_whose_folder_is_gone_ends_quietly(desk, gate):  # noqa: F811
    desk.plan()
    paced(desk.runs, gate)
    run_id = desk.runs.start(ID, "2026-12", SAMIR)
    gate.wait()
    shutil.rmtree(desk.runs.folder(run_id))
    gate.open()
    ended(run_id)
    assert not desk.runs.folder(run_id).exists()


def test_a_paced_run_whose_signature_fails_stops_at_stage_1(desk, gate):  # noqa: F811
    desk.plan()
    paced(desk.runs, gate)
    run_id = desk.runs.start(ID, "2026-12", SAMIR)
    gate.wait()
    (desk.runs.folder(run_id) / "plan" / "signatures" / "lab.sig").write_text("bm8=")
    gate.open()
    ended(run_id)
    run = desk.runs.run(run_id)
    assert (run.status, run.stages[0].state) == ("failed", "failed")
    assert set(list(states(run).values())[1:]) == {"not_done"} and gate.asked == [SECONDS]


# ---------------------------------------------------------------- the page


NEVER = (  # what no simulated run may say of itself, at any stage
    "ox release",
    "attested on",
    "attested before",
    "ignature verified",
    "ignature valid",
    "ccepted by the box",
    "encrypted and signed",
    "encrypted for the box",
    "eing sent",
    "eport received",
    "left the box",
)


def text_of(html: str) -> str:
    main = html[html.index("<main") : html.index("</main>")]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", main))


def test_the_page_follows_a_paced_run_from_the_first_stage_to_the_result(journey, gate):
    """Through the page builder and over HTTP, as both organisations read it. The run has one
    page: the list of its stages advances, and its output appears when it ends."""
    j = journey.connect().agree(1)
    paced(j.product.runs, gate)
    address = j.run()  # the answer of the start: the run goes on
    run_id = j.product.store.run_of(j.id, 1)
    for n, words in enumerate(SHOWN, 1):
        gate.wait()
        page = checked(run_page.run(j.product.context(), SAMIR, j.id, 1))
        stages, title = page.stages, words_run.STAGES[n - 1].title
        assert (page.live, page.output, page.failed, page.head.actions) == (True, None, None, ())
        assert page.head.status == f"Stage {n} of 5. {title}."
        assert [pill.text for pill in (page.head.state, *page.head.pills)] == [
            "Running",
            "Simulated",
        ]
        assert page.head.simulated == SIMULATED
        assert tuple(stage.word for stage in stages.stages) == words
        assert [stage.n for stage in stages.stages if stage.current] == [n]
        assert stages.stages[1].recorded == stages.stages[4].recorded == ()
        assert bool(stages.stages[3].recorded) == (n == 5)
        # A stage that is shown and not done has no time, and none is said.
        assert [bool(stage.took) for stage in stages.stages] == [n > 1, False, False, n == 5, False]

        for browser in (j.lab, j.auditor):
            answer = browser.get(address)
            assert answer.status_code == 200
            assert 'data-refresh="1"' in answer.text and 'data-kind="live"' in answer.text
            seen = text_of(answer.text)
            assert f"Stage {n} of 5. {title}." in seen and SIMULATED in seen
            assert all(text.title in seen for text in words_run.STAGES)
            assert seen.count("Under way") == (n == 1) and seen.count(" Done ") == (n > 1)
            assert not [said for said in NEVER if said in seen]
            steps = re.findall(r'<li class="stage-line[^>]*>', answer.text)
            assert len(steps) == 5
            assert [i for i, step in enumerate(steps, 1) if "aria-current" in step] == [n]
            assert "is-released" not in answer.text and "st-amber" not in answer.text
            assert 'id="run-stages" data-live' in answer.text
        # Until it ends it has no report, and the address of its old tab leads to its page.
        assert j.lab.get(f"{address}/how-it-ran").headers["location"] == address
        assert j.lab.get(f"{address}/report.json").status_code == 404
        assert f"Stage {n} of 5" in text_of(j.lab.get("/plan-runs").text)
        gate.open()
    ended(run_id)
    html = j.auditor.get(address).text
    assert 'data-kind="result"' in html and 'data-refresh="30"' in html
    assert "Simulated run finished in 30 s." in text_of(html)
    page = checked(run_page.run(j.product.context(), SAMIR, j.id, 1))
    assert [stage.word for stage in page.stages.stages] == [
        "Done", "Not done", "Not done", "Simulated", "Not done",
    ]  # fmt: skip
    # The times are the record's: the check of the signatures was shown for six seconds, the
    # sample values were made at once, and a stage that was not done has no time.
    assert [stage.took for stage in page.stages.stages] == ["6 s", "", "", "under 1 s", ""]


def test_a_run_cut_at_its_last_stage_shows_no_value_and_no_failed_signature(journey, gate):
    """Its sample values are made by then. No box signed them, so none was found wrong."""
    j = journey.connect().agree(1)
    paced(j.product.runs, gate)
    address = j.run()
    for _ in range(4):
        gate.wait()
        gate.open()
    gate.wait()
    j.product.runs.recover()
    page = checked(run_page.run(j.product.context(), SAMIR, j.id, 1))
    assert page.failed.title == "No result. Run 1 was interrupted at stage 5 of 5."
    assert (page.failed.unverified, page.failed.figures, page.output) == (None, (), None)
    assert (page.failed.came_out, page.failed.to_do) == ("No report.", "Run again.")
    seen = text_of(j.auditor.get(address).text)
    assert "could not verify" not in seen and "0.071" not in seen
    gate.open()
    ended(j.product.store.run_of(j.id, 1))
