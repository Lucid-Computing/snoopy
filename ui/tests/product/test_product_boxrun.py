"""Runs on a box, against a stand-in. Nobody has run this against a live box.

The stand-in replaces the commands that go over the network. Behind them is the box's own
code, in this process: it admits the submission, opens the encrypted records and signs the
report. Only the plan itself does not run (its sandbox needs Linux). The last stage is the real
command, in a process of its own with no sockets."""

import asyncio
import json
import re
import threading
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from aiab.audit.protocol import AuditError, canonical, decode, digest
from aiab.baked import runtime as box_runtime
from aiab.baked.bundle import load_bundle
from aiab.dryrun import MockModel
from conftest import SAMIR, private_text, public_text
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from test_product_runs import ID, Desk, pin, states

from server import runs as old
from server.product import boxrun, counts
from server.product.config import COMMITTED_TRUST
from server.product.models import RunReport
from server.product.runs import claims
from server.product.store import Refused

RESULT = {"sessions": 28, "not_work_share": 0.12, "over_threshold": True}
RECORD_FILES = {"records.jsonl", "records.jsonl.sealed", "submission.json"}


class Box:
    """The box's runtime, and the auditor tool's commands without the network."""

    def __init__(self, trust, monkeypatch):
        self.trust = {**trust, "runtime_digest": "sha256:" + "1" * 64}
        self.runtime = box_runtime.Runtime(self.trust, MockModel())
        self.called, self.records, self.fail, self.result = [], [], {}, RESULT
        self.identity = self.runtime.identity
        self.release = {
            "host": "box.invalid",
            "repo": "synthetic/box",
            "tag": "v0.0.99",
            "release_digest": "sha256:" + "2" * 64,
            "policy_digest": self.runtime.policy_digest,
            "image_digest": self.trust["runtime_digest"],
        }

        async def execute(bundle, records, model):
            self.records = records
            if isinstance(self.result, Exception):
                raise self.result
            return self.result

        real = old._cli

        def cli(settings, folder, command, *args, offline=False, timeout=400):
            self.called.append(command)
            if command in self.fail:
                raise RuntimeError(self.fail[command])
            if command == "verify-offline":
                assert offline
                return real(settings, folder, command, *args, offline=True, timeout=timeout)
            given = dict(zip(args[::2], args[1::2], strict=True))
            assert given["--token-file"].endswith("lab.token")
            answer = getattr(self, command.replace("-", "_"))(settings, folder, given)
            with open(given["--output"], "xb") as out:
                out.write(canonical(answer) + b"\n")
            return None

        monkeypatch.setattr(box_runtime, "execute", execute)
        monkeypatch.setattr(old, "_cli", cli)

    def pin_identity(self, settings, folder, given):
        return {
            "schema": "aiab-baked-anchor/v1",
            "release": decode(open(given["--release"], "rb").read()),
            "manifest": self.runtime.manifest,
            "identity": self.identity,
        }

    def submit(self, settings, folder, given):
        self.submission = decode(open(given["--input"], "rb").read())
        bundle = load_bundle(folder, decode(settings.trust_file.read_bytes()))
        signatures = folder / "signatures"
        self.submission["plan"] = {
            "files": {name: raw.decode() for name, raw in bundle.files.items()},
            "signatures": {p: (signatures / f"{p}.sig").read_text() for p in ("lab", "auditor")},
            "certificates": {
                p: decode((signatures / f"{p}.cert").read_bytes()) for p in ("lab", "auditor")
            },
        }

        async def admit():
            run = self.runtime.submit(self.submission, "lab")
            await run.task
            return run

        try:
            run = asyncio.run(admit())
        except AuditError as exc:
            raise RuntimeError(exc.code) from None
        self.envelope = decode(run.envelope)
        return {
            "run_id": run.run_id,
            "plan_digest": run.plan_digest,
            "boot_id": self.runtime.boot_id,
            "status": "running",
            "input_commitment": self.envelope["report"]["input_commitment"],
        }

    def report(self, settings, folder, given):
        assert given["--run-id"] == self.envelope["report"]["run_id"]
        return self.envelope


@pytest.fixture
def desk(logs, config, keys, built, tmp_path, monkeypatch):
    """A server in box mode. Its trust file stands for the one the box is built with."""
    logger = Ed25519PrivateKey.generate()
    trust = {**keys.trust, "logger_key": public_text(logger)}
    keys.trust_file.write_text(json.dumps(trust))
    monkeypatch.setattr("server.product.config.COMMITTED_TRUST", keys.trust_file)
    folder = logs.demo_keys_dir.resolve()
    folder.mkdir()
    for name, text in (("lab.token", "synthetic-token"), ("logger.key", private_text(logger))):
        (folder / name).write_text(text)
        (folder / name).chmod(0o600)
    settings = replace(logs, demo_keys_dir=folder, release_file=tmp_path / "release.json")
    desk = Desk(settings, replace(config, run_mode="box"), keys, built, tmp_path / "moved")
    desk.box = Box(trust, monkeypatch)
    settings.release_file.write_bytes(canonical(desk.box.release))
    return desk


def follow(desk, period="2026-12"):
    """Start, and wait for the thread that follows the run."""
    run_id = desk.runs.start(ID, period, SAMIR)
    for thread in threading.enumerate():
        if thread.name == f"run-{run_id}":
            thread.join(60)
    return desk.runs.run(run_id)


def files(desk, run):
    return {path.name for path in desk.runs.folder(run.id).iterdir()}


# ---------------------------------------------------------------- a run that completes


def test_a_box_run_over_december(desk):
    made = desk.plan()
    run = follow(desk)
    assert (run.status, run.mode) == ("completed", "box")
    assert set(states(run).values()) == {"done"}
    assert desk.box.called == ["pin-identity", "submit", "report", "verify-offline"]
    assert run.report.origin == "box" and run.report.made is None
    assert run.report.result == RESULT and run.report.bits == 98
    assert run.report.signature == desk.box.envelope["signature"]
    assert run.box == {
        "host": "box.invalid",
        "release_tag": "v0.0.99",
        "image_digest": desk.box.trust["runtime_digest"],
        "policy_digest": desk.box.runtime.policy_digest,
        "boot_id": desk.box.runtime.boot_id,
        "report_key": desk.box.runtime.signer.public_key,
    }
    assert run.input["commitment"] == desk.box.envelope["report"]["input_commitment"]
    assert run.input["record_count"] == 1198 and run.input["encrypted"] is True
    assert run.verification["offline"] is True
    assert desk.box.envelope["report"]["plan_digest"] == made.digest
    said = claims(run)
    assert said.attested and said.verified and said.signed
    assert not said.simulated and not said.test_keys and said.box_release == "v0.0.99"


def test_the_box_gets_the_whole_period_encrypted_and_nothing_else(desk):
    desk.plan()
    run = follow(desk)
    sent = desk.box.submission
    assert sent["input_scope"] == {
        "logger_key_id": "logger",
        "window_start": "2026-12-01T00:00:00Z",
        "window_end": "2027-01-01T00:00:00Z",
        "agents": [f"agent-{i}" for i in range(1, 6)],
    }
    assert len(sent["records"]) == len(desk.box.records) == run.scope.records == 1198
    assert all(r["enc"] and "Synthetic" not in r["content"] for r in sent["records"])
    opened = desk.box.records  # what the box read, decrypted with its own key
    assert any(r["content"].startswith("Synthetic request") for r in opened)
    assert all(r["ts"].startswith("2026-12-") for r in opened)
    assert len({r["session_id"] for r in opened}) == run.scope.sessions == 28
    assert sum(r["kind"] == "request" for r in opened) == run.scope.kept_records == 415


def test_the_records_do_not_stay_on_the_server(desk):
    desk.plan()
    run = follow(desk)
    assert files(desk, run) == {
        "plan",
        "run.json",
        "trust.json",
        "release.json",
        "anchor.json",
        "admission.json",
        "scope.json",
        "report.json",
    }
    for path in desk.runs.folder(run.id).rglob("*"):
        assert path.is_dir() or b"Synthetic request" not in path.read_bytes()


def test_the_scope_file_opens_the_commitment_the_box_signed(desk):
    desk.plan()
    run = follow(desk)
    kept = decode((desk.runs.folder(run.id) / "scope.json").read_bytes())
    statement = kept["logger_evidence"]["statement"]
    commitment = digest(
        {
            "serialization": "aiab-records/v1",
            "scope": kept["input_scope"],
            "records_digest": statement["records_digest"],
            "statement_digest": digest(statement),
        }
    )
    assert commitment == run.input["commitment"]
    assert statement["record_count"] == 1198


def test_a_source_of_plant_records(desk):
    def other_source(plan):
        counts.log_step(plan)["config"]["source"] = "plant-logs"

    desk.plan(change=other_source, source="plant")
    run = follow(desk)
    assert run.status == "completed" and run.scope.source_in_plan == "plant-logs"
    assert (run.scope.sessions, run.scope.records) == (13, 828)
    assert len(desk.box.records) == 828


def test_a_pinned_scope_is_intersected_with_the_period(desk):
    """The box itself refuses what lies outside the scope, so an admitted run proves it."""
    desk.plan(change=pin("2026-12-10T00:00:00Z", "2027-02-01T00:00:00Z", ["agent-1", "agent-2"]))
    run = follow(desk)
    assert run.status == "completed"
    assert desk.box.submission["input_scope"] == {
        "logger_key_id": "logger",
        "window_start": "2026-12-10T00:00:00Z",
        "window_end": "2027-01-01T00:00:00Z",
        "agents": ["agent-1", "agent-2"],
    }
    assert {r["agent_id"] for r in desk.box.records} == {"agent-1", "agent-2"}
    assert run.scope.records == len(desk.box.records) < 1198
    with pytest.raises(Refused, match="outside_scope"):
        desk.runs.start(ID, "2026-11", SAMIR)


def test_the_counts_become_those_of_what_was_sent(desk):
    """Records that arrive between the start and stage 3 are in the run and in its counts."""
    desk.plan()
    attest = desk.box.pin_identity
    path = desk.settings.logs_dir / "prod" / "live.jsonl"

    def later(*args):
        call = json.loads(path.read_text().splitlines()[-3])
        when = datetime(2026, 12, 28, tzinfo=UTC).timestamp()
        with path.open("a") as out:
            out.write(json.dumps({**call, "id": "late", "time": when}) + "\n")
        return attest(*args)

    desk.box.pin_identity = later
    run = follow(desk)
    assert run.status == "completed" and run.scope.records > 1198
    assert run.scope.records == run.input["record_count"] == len(desk.box.records)


def test_later_stages_use_the_trust_and_release_files_of_the_start(desk):
    desk.plan()
    attest = desk.box.pin_identity

    def changed(*args):
        desk.settings.trust_file.write_text("{}")
        desk.settings.release_file.write_text("{}")
        return attest(*args)

    desk.box.pin_identity = changed
    assert follow(desk).status == "completed"


# ---------------------------------------------------------------- a run that fails


@pytest.mark.parametrize(
    "command, stage, code",
    [
        ("pin-identity", "attest", "model_unavailable"),
        ("submit", "submit", "stale_key"),
        ("report", "report", "report_unavailable"),
        ("verify-offline", "offline", "anchor_mismatch"),
    ],
)
def test_a_stage_that_fails_stops_the_run_with_the_code_of_the_tool(desk, command, stage, code):
    desk.plan()
    desk.box.fail[command] = code
    run = follow(desk)
    assert run.status == "failed" and run.finished
    failed = next(s for s in run.stages if s.state == "failed")
    assert (failed.key, failed.code) == (stage, code)
    after = [s.state for s in run.stages[run.stages.index(failed) + 1 :]]
    assert set(after) <= {"not_done"}
    assert not files(desk, run) & RECORD_FILES
    assert not claims(run).verified and not claims(run).simulated
    assert run.report is None or run.report.origin == "box"


def test_what_a_tool_prints_beside_a_code_stays_out_of_the_record(desk):
    desk.plan()
    desk.box.fail["submit"] = "Traceback: /somewhere/private: agent-1"
    run = follow(desk)
    assert next(s.code for s in run.stages if s.state == "failed") == "internal_error"
    assert "agent-1" not in (desk.runs.folder(run.id) / "run.json").read_text()


def test_a_report_that_says_only_failed(desk):
    desk.plan()
    desk.box.result = AuditError("model_unavailable")
    run = follow(desk)
    assert run.status == "failed" and states(run)["offline"] == "not_done"
    assert (run.stages[4].state, run.stages[4].code) == ("failed", "model_unavailable")
    assert (run.report.status, run.report.error, run.report.result) == (
        ("failed", "model_unavailable", None)
    )
    assert not claims(run).verified


def test_a_changed_report_is_not_verified(desk):
    desk.plan()
    report = desk.box.report

    def forged(*args):
        envelope = json.loads(json.dumps(report(*args)))
        envelope["report"]["result"]["sessions"] = 27
        return envelope

    desk.box.report = forged
    run = follow(desk)
    assert run.status == "failed"
    assert (run.stages[5].state, run.stages[5].code) == ("failed", "invalid_signature")
    assert claims(run).attested and not claims(run).verified


def test_a_box_that_cannot_encrypt_gets_nothing(desk):
    desk.plan()
    desk.box.identity = {k: v for k, v in desk.box.identity.items() if k != "encryption_key"}
    run = follow(desk)
    assert run.stages[2].code == "no_encryption_key"
    assert "submit" not in desk.box.called and not files(desk, run) & RECORD_FILES


def test_a_logger_key_the_box_does_not_know(desk):
    desk.plan()
    path = desk.settings.demo_keys_dir / "logger.key"
    path.write_text(private_text(Ed25519PrivateKey.generate()))
    run = follow(desk)
    assert run.stages[2].code == "wrong_logger_key" and "submit" not in desk.box.called
    path.chmod(0o644)  # readable by others: the tool refuses such a file
    assert follow(desk).stages[2].code == "invalid_key_file"


def test_more_than_a_run_may_send(desk):
    desk.plan()
    desk.settings = replace(desk.settings, max_send_mb=0.01)
    run = follow(desk)
    assert run.stages[2].code == "too_many_records" and "submit" not in desk.box.called
    assert not files(desk, run) & RECORD_FILES


def test_a_failed_box_run_never_becomes_a_simulated_one(desk):
    desk.plan()
    desk.box.fail["pin-identity"] = "model_unavailable"
    run = follow(desk)
    desk.config = replace(desk.config, run_mode="demo")
    desk.runs.recover()
    assert desk.runs.run(run.id) == run and run.mode == "box" and run.report is None
    made_up = RunReport("synthetic", "completed", RESULT, None, "generated", 98, None)
    simulated = tuple(replace(stage, state="simulated") for stage in run.stages)
    for change in ({"report": made_up}, {"stages": simulated}, {"mode": "demo"}):
        with pytest.raises(ValueError):
            desk.runs.save(replace(run, **change))


# ---------------------------------------------------------------- a restart


def test_a_restart_interrupts_the_run_and_removes_the_records(desk, monkeypatch):
    desk.plan()
    monkeypatch.setattr(boxrun, "follow", lambda runs, run_id: None)  # the server dies
    run = follow(desk)
    folder = desk.runs.folder(run.id)
    for name in RECORD_FILES:
        (folder / name).write_text("Synthetic request")
    desk.runs.recover()
    assert desk.runs.run(run.id).status == "interrupted"
    assert files(desk, run) == {"plan", "run.json", "trust.json", "release.json"}


def test_a_run_that_ended_is_not_followed_again(desk):
    desk.plan()
    run = follow(desk)
    called = len(desk.box.called)
    boxrun.follow(desk.runs, run.id)
    assert len(desk.box.called) == called and desk.runs.run(run.id) == run


# ---------------------------------------------------------------- what must be there before


def test_a_server_that_is_ready(desk):
    desk.plan()
    assert boxrun.missing(desk.settings) is boxrun.problem(desk.settings, False) is None
    assert desk.runs.ready(ID) is None


@pytest.mark.parametrize("missing", ["lab.token", "logger.key", "release"])
def test_a_missing_file_refuses_the_start(desk, missing):
    desk.plan()
    path = desk.settings.demo_keys_dir / missing
    (desk.settings.release_file if missing == "release" else path).unlink()
    lacks = boxrun.missing(desk.settings)  # for the server's log: the page says less
    assert missing in lacks and str(desk.settings.demo_keys_dir) not in lacks
    assert boxrun.problem(desk.settings, False) == "this server cannot reach a box"
    assert desk.runs.ready(ID) == "box_not_ready"
    with pytest.raises(Refused, match="box_not_ready"):
        desk.runs.start(ID, "2026-12", SAMIR)
    assert desk.runs.list() == [] and desk.box.called == []


def test_test_keys_refuse_the_start(desk, monkeypatch):
    desk.plan()
    monkeypatch.setattr("server.product.config.COMMITTED_TRUST", COMMITTED_TRUST)
    assert "test keys" in boxrun.problem(desk.settings, True)
    assert desk.runs.ready(ID) == "box_not_ready"
    assert desk.box.called == []


@pytest.mark.parametrize("kind", ["logger", "plant"])
def test_sources_a_box_run_cannot_read_are_refused(desk, kind):
    desk.plan(source="far")
    far = replace(
        desk.settings.log_source("prod"), id="far", kind=kind, key="synthetic", url="https://x"
    )
    desk.settings = replace(desk.settings, log_sources=(far,))
    assert boxrun.problem(desk.settings, False) is None
    assert boxrun.problem(desk.settings, False, far)
    assert desk.runs.ready(ID) == "box_not_ready"


def test_the_words_of_a_problem_fit_in_a_sentence(desk):
    far = replace(desk.settings.log_source("prod"), id="far", kind="logger")
    for why in (boxrun.problem(desk.settings, True), boxrun.problem(desk.settings, False, far)):
        assert re.fullmatch(r"[a-z][^.\u2013\u2014]*", why)


def test_the_helpers_of_the_old_module_are_still_there():
    """They are private names of server/runs.py: a rename there must fail here."""
    assert callable(old._cli) and callable(old._seal_here) and callable(old._lines)
