import json
from dataclasses import replace

from fastapi.testclient import TestClient

from server import app as ui
from server.config import load_settings
from server.runs import load_run, outcome


def test_old_verified_failure_is_not_an_all_clear(tmp_path, monkeypatch):
    run_id = "20261026T093728Z-aa5894"
    folder = tmp_path / run_id
    folder.mkdir()
    state = {
        "id": run_id,
        "started": "2026-10-26T09:37:28Z",
        "transcript": "demo",
        "by": {"user": "lab", "party": "lab"},
        "status": "done",
        "result": {"flagged": None, "status": "failed", "run_id": "box-run"},
        "steps": [
            {
                "key": "report",
                "title": "Report",
                "status": "done",
                "output": {"report": {"status": "failed", "error": "execution_failed"}},
            },
            {"key": "offline", "title": "Verify", "status": "done"},
        ],
    }
    (folder / "state.json").write_text(json.dumps(state))
    settings = replace(load_settings(), runs_dir=tmp_path)
    run = load_run(settings, run_id)
    assert run["outcome"]["verified"]
    # The page itself, as a signed-in reader gets it.
    monkeypatch.setattr(ui, "settings", settings)
    monkeypatch.setattr(ui, "user_of", lambda request: {**state["by"], "username": "lab"})
    html = TestClient(ui.app).get(f"/runs/{run_id}").text
    assert "Execution failed — no verdict" in html
    assert "not flagged" not in html.lower()
    assert "Finished and verified" not in html
    assert "execution_failed" in html
    assert "Report verification: passed" in html
    # Saved before runs recorded their plan version, and with no copy on disk.
    assert run["plan"] is None
    assert "plan version not recorded" in html


def test_older_run_takes_its_plan_version_from_the_verify_step(tmp_path):
    run_id = "20261026T093728Z-bb5894"
    (tmp_path / run_id).mkdir()
    state = {
        "id": run_id,
        "agreement": "bio",
        "started": "2026-10-26T09:37:28Z",
        "status": "done",
        "steps": [
            {
                "key": "verify",
                "status": "done",
                "output": {"plan_digest": "sha256:" + "ab" * 32, "signatures_verified": True},
            }
        ],
    }
    (tmp_path / run_id / "state.json").write_text(json.dumps(state))
    run = load_run(replace(load_settings(), runs_dir=tmp_path), run_id)
    assert run["plan"] == {
        "agreement": "bio",
        "digest": "sha256:" + "ab" * 32,
        "signed": True,
        "checked": "derived",
    }


def test_verified_false_requires_completed_execution():
    state = {
        "status": "done",
        "steps": [
            {
                "key": "report",
                "output": {"report": {"status": "completed", "result": {"flagged": False}}},
            },
            {"key": "offline", "status": "done"},
        ],
    }
    assert outcome(state)["title"] == "Not flagged"
    state["steps"][1]["status"] = "failed"
    state["status"] = "failed"
    assert outcome(state)["title"] == "Run stopped — no verified verdict"
