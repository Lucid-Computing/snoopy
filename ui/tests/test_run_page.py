"""What the Runs pages say of a run: from what it recorded, and never more than that."""

import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from server import app as ui
from server import run_page, runs
from server.config import REPO_ROOT, load_settings

KEYS = ("verify", "attest", "export", "submit", "report", "offline")
RUN = "20261228T091200Z-abc123"
DIGEST = "sha256:" + "ab" * 32
FIELDS = [
    {"name": "flagged", "from": "any.destructive"},
    {"name": "bad", "from": "count.destructive"},
    {"name": "items", "from": "count"},
]


def saved(status, *steps, **more):
    """A run as state.json holds it: one status per step, each 10 s long."""
    steps = list(steps) + ["waiting"] * (len(KEYS) - len(steps))
    out = []
    for i, (key, state) in enumerate(zip(KEYS, steps, strict=True)):
        step = {
            "key": key,
            "title": f"Step {key}",
            "explain": f"Does {key}. More.",
            "status": state,
        }
        if state != "waiting":
            step["started"] = f"2026-12-28T09:12:{i * 10:02d}Z"
        if state in ("done", "failed"):
            step["finished"] = f"2026-12-28T09:12:{i * 10 + 9:02d}Z"
        out.append(step)
    return {
        "id": RUN,
        "agreement": "bio",
        "started": "2026-12-28T09:12:00Z",
        "transcript": "bob",
        "by": {"user": "bob", "party": "auditor"},
        "plan": {"agreement": "bio", "digest": DIGEST, "signed": True, "checked": "at start"},
        "status": status,
        "steps": out,
        **more,
    }


@pytest.fixture
def page(tmp_path, monkeypatch):
    """GET the page of a saved run, as the app serves it."""
    monkeypatch.setattr(ui, "settings", replace(load_settings(), runs_dir=tmp_path))
    monkeypatch.setattr(ui, "user_of", lambda request: {"username": "bob", "party": "auditor"})

    def get(state, counts=None, **headers):
        (tmp_path / RUN).mkdir(exist_ok=True)
        (tmp_path / RUN / "state.json").write_text(json.dumps(state))
        if counts:
            monkeypatch.setattr(ui.runs, "run_counts", lambda settings, run: counts)
        response = TestClient(ui.app).get(f"/runs/{RUN}", headers=headers)
        assert response.status_code == 200
        return response.text.split("<main", 1)[1].split("</main>")[0], response.text

    return get


COUNTS = {
    "sessions": [
        {"id": "s-1", "title": "bob · 27 Dec 15:42 UTC · 4 requests", "records": 40, "kept": 40}
    ],
    "records": 40,
    "submitted": False,
    "filter": "metadata",
    "dropped": [],
    "records_report": False,
    "reach": 1,
    "direct": True,
    "item_count": None,
    "group_by": "session",
    "window": 8,
    "source": "prod",
}


def test_an_interrupted_run_shows_nothing_as_running(page):
    """The saved state of a run a restart cut off still says "running" on its step. The page
    used to turn a spinner on it for ever."""
    main, whole = page(saved("running", "done", "done", "done", "running"))  # no thread runs it
    assert "Run interrupted" in main and "no verified verdict" in main
    assert "The run was cut off during step 4. Do not interpret this as an all-clear." in main
    assert "spinner" not in main and "is-running" not in main and "running" not in main
    assert 'name="live"' not in whole and "this page updates itself" not in main
    assert main.count("cut off</span>") == 1 and main.count('<span class="qq">not run</span>') == 2


def test_a_run_cut_off_while_sending_does_not_say_nothing_was_sent(page):
    """Step 4 was going when the server stopped: the box may hold the records. The page said
    "Not submitted"."""
    main, _ = page(saved("running", "done", "done", "done", "running"), counts=COUNTS)
    assert "Whether the box received them is not known: the run was cut off during step 4." in main
    assert "Not submitted" not in main and "Sessions chosen" in main


@pytest.mark.parametrize(
    ("state", "says"),
    [
        (saved("running", "done", "running"), "Not submitted yet."),
        (saved("failed", "done", "failed"), "Not submitted: the run stopped before step 4."),
        (
            saved("failed", "done", "done", "done", "failed"),
            "Whether the box received them is not known: step 4 failed.",
        ),
    ],
)
def test_sessions_that_were_not_accepted_say_how_far_the_run_got(state, says):
    shown = run_page.sessions(state, COUNTS, {})
    assert shown["name"] == "Sessions chosen" and shown["notes"] == [says]


def test_a_stopped_run_says_why_in_the_steps_own_words(page):
    state = saved("failed", "failed")
    state["plan"]["signed"] = False
    state["steps"][0]["error"] = "invalid_signature (the box's loader refused the plan)"
    main, _ = page(state)
    assert "The box&#39;s loader refused the plan." in main and "invalid_signature" in main
    assert "The run stopped at step 1. Do not interpret this as an all-clear." in main
    assert '<span class="run-unsigned">signatures not verified</span>' in main
    assert "Report verification: not complete" in main
    assert "Signed</span>" not in main and "Attested" not in main  # no word on an open line
    assert run_page.reason("RuntimeError: x")["text"] == "RuntimeError: x."
    assert run_page.reason(None)["text"] == "No reason was recorded."


def with_report(state, **report):
    """The run with the report its fifth step returned."""
    state["steps"][4]["output"] = {"report": {"run_id": "run-1", **report}, "signature": "x"}
    return state


@pytest.mark.parametrize("state", [("failed", "failed"), ("running", "running")])
def test_a_report_that_was_not_verified_is_not_called_empty(page, state):
    """It came back with a result and the run ended before step 6 did: the page said "The
    report holds no result."."""
    status, last = state
    run = saved(status, *["done"] * 5, last)
    main, _ = page(with_report(run, status="completed", result={"flagged": True}))
    assert "A report came back and was not verified" in main and "holds no result" not in main
    assert "Flagged" not in main and "Signed report as JSON" not in main
    assert 'id="step-5-output"' in main  # what was returned is still there to read


def test_a_failed_report_and_a_failed_check_are_both_told(page):
    run = saved("failed", *["done"] * 5, "failed")
    run["steps"][5]["error"] = "report_mismatch (the report names another plan)"
    main, _ = page(with_report(run, status="failed", error="model_unavailable"))
    assert "The report names another plan." in main and "report_mismatch" in main
    assert "model_unavailable" in main and "Check the inference service before retrying." in main
    assert "It was not verified." in main


def test_a_run_is_running_until_its_report_is_verified(page, monkeypatch):
    monkeypatch.setattr(ui.runs, "LIVE", {RUN})
    run = saved("running", *["done"] * 5, "running")
    main, _ = page(with_report(run, status="failed", error="model_unavailable"))
    assert "</span>Running" in main and "Start a new run" not in main


def test_what_the_log_source_keeps_is_said_as_far_as_it_is_known():
    def shown(**more):
        return run_page.sessions(saved("done", *["done"] * 6), {**COUNTS, **more}, {})

    sent = {"submitted": True}
    assert shown(**sent)["notes"][0] == "The Log Source keeps every record."
    some = {"sessions": [{**COUNTS["sessions"][0], "kept": None}], **sent}
    assert shown(filter="keywords", **some)["unkept"] == "decided in the box"
    loaded = shown(filter="unknown", **some)
    assert loaded["unkept"] == "not known" and loaded["kept"] is None


def test_many_released_records_are_all_there():
    items = [{"kind": "request", "session_id": "s-1", "content": str(n)} for n in range(15)]
    group = run_page.records({"included": 15, "total": 15, "items": items})["groups"][0]
    assert [r["content"] for r in group["records"] + group["rest"]] == [str(n) for n in range(15)]
    assert len(group["rest"]) == 3


def test_checks_stand_only_where_their_step_finished():
    def words(run):
        return [(c["state"], c["word"], c["how"]) for c in run_page.checks(run, None)]

    done = saved("done", *["done"] * 6)
    assert [c[:2] for c in words(done)] == [
        ("ok", "Signed"),
        ("ok", "Attested"),
        ("ok", "Verified"),
    ]
    assert words(saved("running", "done", "running"))[1:] == [
        ("blank", "", "step 2 is running"),
        ("blank", "", "after step 6"),
    ]
    assert words(saved("failed", "done", "failed"))[1:] == [
        ("bad", "Not attested", "the run stopped at step 2"),
        ("blank", "", "not reached"),
    ]
    # A finished first step that did not record what it found is not called signed.
    done["plan"] = None
    assert words(done)[0] == ("blank", "", "not known")


def test_the_finding_is_said_only_when_the_report_holds_it():
    def said(result, fields=FIELDS, least=1):
        return run_page.finding(fields, result, least)

    assert said({"bad": 1, "items": 19}) == "1 of 19 items was labelled destructive."
    assert said({"bad": 0, "items": 19}) == "0 of 19 items were labelled destructive."
    assert said({"bad": 1, "items": 1}) == "1 of 1 item was labelled destructive."
    assert said({"bad": 1}) == "" and said(None) == "" and said({"bad": True, "items": 2}) == ""
    assert said({"bad": 1, "items": 19}, FIELDS[:2]) == ""
    # A minimum count turns a small count into 0, so 0 is not a finding.
    assert said({"bad": 0, "items": 19}, least=3) == ""
    assert said({"bad": 4, "items": 19}, least=3) == "4 of 19 items were labelled destructive."


def test_a_running_run_shows_its_fields_without_values(page, tmp_path, monkeypatch):
    monkeypatch.setattr(ui.runs, "LIVE", {RUN})
    shutil.copytree(REPO_ROOT / "static/tests/fixtures/graph-plan", tmp_path / RUN / "plan")
    main, whole = page(saved("running", "done", "running"))
    assert '<meta name="live" content="3">' in whole and "step 2 of 6" in main
    assert "No verified verdict yet, this page updates itself." in main
    assert 'id="run-now">Does attest.</p>' in main  # one sentence; the rest is in the step
    assert main.count(">not yet</span>") == main.count('<td class="mono">') > 0
    assert "Signed report as JSON" not in main and "Start a new run" not in main


def test_the_reader_who_saw_the_run_end_sees_the_checks_drawn(page):
    """live.js says it is asking: the lines are drawn for the page that was open, not at
    every later visit."""
    done = saved("done", *["done"] * 6)
    assert "is-new" not in page(done)[0]
    main, _ = page(done, **{"X-Live": "1"})
    assert main.count("is-new") == 3 and "How it travelled" in main


def test_steps_stand_on_one_time_scale():
    line = run_page.timeline(saved("done", *["done"] * 6))
    assert [s["took"] for s in line["steps"]] == [9.0] * 6 and line["known"] == 59.0
    assert line["steps"][0]["left"] == 0
    assert line["steps"][-1]["left"] + line["steps"][-1]["width"] == pytest.approx(100, abs=0.1)
    now = datetime(2026, 12, 28, 9, 12, 15, tzinfo=UTC)
    going = run_page.timeline(saved("running", "done", "running"), now)["steps"]
    assert going[1]["took"] == 5.0 and "left" not in going[2] and going[2]["took"] is None
    cut = run_page.timeline(saved("interrupted", "done", "running"))["steps"]
    assert cut[1]["took"] is None and cut[1]["state"] == "cut"


def test_a_run_that_cannot_start_says_who_can_do_what():
    """The raw names of missing files are for whoever runs the server: they come apart."""

    def ready(missing, **more):
        args = {"named": True, "sends": 2, "too_large": None, **more}
        return run_page.readiness({"ok": not missing, "missing": missing}, {"id": "bio"}, **args)

    assert ready([]) == {"ok": True, "reasons": [], "files": []}
    files = ["lab.token in /keys", "logger.key in /keys"]
    assert ready(files) == {
        "ok": False,
        "reasons": ["2 files are missing on this server. Whoever runs it can add them."],
        "files": files,
    }
    assert "names no session" in ready(files, named=False)["reasons"][0]
    assert ready([], too_large="Too large.")["reasons"] == ["Too large."]
    assert ready([], sends=0) == {
        "ok": False,
        "reasons": ["None of the agreement's sessions can be sent."],
        "files": [],
    }


def test_a_signature_by_the_server_says_so():
    base = {"party": "lab", "ok": True, "auto": False, "name": None, "authorized": None}

    def text(**more):
        return run_page.signed_by([{**base, **more}])[0]["text"]

    assert text(name="alice") == "alice" and text() == "signed" and text(ok=False) == "not signed"
    assert text(auto=True, name="bob", authorized="alice") == (
        "by the server, for the lab, pressed by bob, authorized by alice"
    )


def test_past_runs_stand_under_their_months():
    def run(day, **more):
        state = {**saved("running", "done", "running"), "started": day, **more}
        return {**state, "outcome": runs.outcome(state)}

    old = run("2026-11-30T23:00:00Z", agreement=None, plan=None)
    months = run_page.past_rows([run("2026-12-02T10:00:00Z"), run("2026-12-01T10:00:00Z"), old])
    assert [(m["month"], len(m["runs"])) for m in months] == [
        ("December 2026", 2),
        ("November 2026", 1),
    ]
    first, last = months[0]["runs"][0], months[1]["runs"][0]
    assert first["at"] == 2 and first["digest"] == DIGEST.removeprefix("sha256:")
    assert last["name"] == "bob" and not last["digest"]
