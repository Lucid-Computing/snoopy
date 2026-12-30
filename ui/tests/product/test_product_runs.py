"""Runs in demo mode, against the real store, the real signature check and the box's own
loader. What the box does is never done here, and no record may say it was."""

import json
import os
import re
import stat
from dataclasses import replace

import pytest
from aiab.audit.protocol import AuditError, canonical, decode
from aiab.baked.bundle import file_digest, make_certificate
from aiab.baked.runtime import verify_report
from conftest import INES, SAMIR, START, public_text
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from server.product import counts
from server.product.models import (
    Agreed,
    Check,
    PlanRecord,
    Repository,
    RunReport,
    RunStage,
    Signature,
    VersionRef,
)
from server.product.runs import Runs, claims
from server.product.signing import Signing, key_name
from server.product.store import Refused, Store, to_json, write_file

ID = "subscription-use"
AT = "2026-12-29T09:58:00Z"
COMMIT = "c" * 40


class Desk:
    """A plan in the state folder, signed with the test keys, and its runs."""

    def __init__(self, settings, config, keys, built, repositories):
        self.settings, self.config, self.keys, self.built = settings, config, keys, built
        self.repositories = repositories
        self.store = Store(config.data_dir, config.now)
        self.signing = Signing(self.store, lambda: self.settings, config)
        self.runs = Runs(self.store, self.signing, lambda: self.settings, config)

    def plan(self, n=1, change=None, *, sample=True, source="prod", agreed=True, signed=True):
        """Version 1 of the plan: the example's version ``n``, changed by the test."""
        made = self.built(n)
        if change is not None:
            document = decode(made.raw)
            change(document)
            raw = canonical(document) + b"\n"
            made = replace(made, raw=raw, digest=file_digest({"plan.json": raw}))
        if not sample:
            made = replace(made, sample=None)
        elif isinstance(sample, bytes):
            made = replace(made, sample=sample)
        plan = PlanRecord(
            plan_id=ID,
            created=AT,
            created_by=INES,
            repository=Repository("https://host.invalid/plan.git", "host.invalid/plan", "main", ""),
            source_id=source,
            head=COMMIT,
            failing=None,
            current=1,
            versions=(VersionRef(1, made.digest, COMMIT, AT),),
            agreed=(Agreed(1, AT),) if agreed else (),
            proposals=(),
            last_run=0,
            check=Check(),
        )
        self.repositories.mkdir(exist_ok=True)
        repository = self.repositories / "plan.git"
        repository.mkdir()
        self.store.create_plan(plan, repository)
        self.store.add_version(ID, 1, made, COMMIT)
        for person in (INES, SAMIR) if signed else ():
            self.sign(person, made.digest)
        return made

    def sign(self, person, digest, key=None, certificate=None):
        """The three files of a signature, as signing.py stores them."""
        party = person.party
        key = key or self.keys.signing[party]
        folder = self.store.version_dir(ID, 1) / "signatures"
        said = Signature(
            party, person, AT, digest, public_text(key), key_name(public_text(key)), True
        )
        write_file(
            folder / f"{party}.cert", canonical(certificate or self.keys.certificates[party])
        )
        write_file(folder / f"{party}.json", json.dumps(to_json(said)).encode())
        write_file(folder / f"{party}.sig", self.keys.sign(party, digest).encode())

    def start(self, period="2026-12", person=SAMIR):
        return self.runs.run(self.runs.start(ID, period, person))

    def refused(self, period="2026-12"):
        with pytest.raises(Refused) as why:
            self.runs.start(ID, period, SAMIR)
        return why.value.code


@pytest.fixture
def desk(logs, config, keys, built, tmp_path):
    return Desk(logs, config, keys, built, tmp_path / "moved")


def states(run):
    return {stage.key: stage.state for stage in run.stages}


def pin(start, end, agents=("agent-1",)):
    def change(plan):
        counts.log_step(plan)["config"]["input_scope"] = {
            "window_start": start,
            "window_end": end,
            "agents": list(agents),
        }

    return change


def snapshot(folder):
    return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in folder.rglob("*")}


# ---------------------------------------------------------------- a run that completes


def test_december_completes_with_the_counts_of_the_logs(desk):
    made = desk.plan()
    run = desk.start()
    assert (run.status, run.mode, run.by) == ("completed", "demo", SAMIR)
    assert states(run) == {
        "verify": "done",
        "attest": "not_done",
        "export": "not_done",
        "submit": "not_done",
        "report": "simulated",
        "offline": "not_done",
    }
    scope = run.scope
    assert (scope.sessions, scope.records, scope.kept_sessions, scope.kept_records) == (
        (28, 1198, 28, 415)
    )
    assert (scope.period, scope.start, scope.end, scope.over, scope.basis) == (
        ("2026-12", "2026-12-01T00:00:00Z", "2027-01-01T00:00:00Z", False, "metadata")
    )
    assert (scope.source_in_plan, scope.source_id) == ("assistant-prod", "prod")
    assert scope.counted == run.created == run.finished == "2026-12-29T10:12:00Z"
    assert run.report == RunReport(
        origin="synthetic",
        status="completed",
        result={"sessions": 28, "not_work_share": 0.071, "over_threshold": False},
        error=None,
        made="authored",
        bits=98,
        signature=None,
    )
    assert (run.plan.plan_id, run.plan.n, run.plan.digest, run.plan.commit) == (
        (ID, 1, made.digest, COMMIT)
    )
    assert run.plan.title == made.title
    assert run.signatures.lab.name == "Ines Moreau" and run.signatures.lab.at == AT
    assert run.signatures.auditor.key == key_name(public_text(desk.keys.signing["auditor"]))
    assert run.signatures.test_keys


def test_november_is_over_and_has_its_own_values(desk):
    desk.plan()
    run = desk.start("2026-11", INES)
    assert (run.scope.sessions, run.scope.records, run.scope.kept_records) == (31, 713, 252)
    assert run.scope.over and run.by == INES
    assert run.report.result["not_work_share"] == 0.065


def test_values_no_repository_wrote_are_called_generated(desk):
    desk.plan(sample=False)
    first, second = desk.start(), desk.start()
    assert first.report.made == "generated" and first.report.origin == "synthetic"
    assert first.id != second.id and first.report == second.report


def test_the_times_are_those_of_the_clock(desk, clock):
    desk.plan()
    clock.tick(75.25)
    run = desk.start()
    assert re.fullmatch(r"20261229T101315Z-[0-9a-f]{6}", run.id)
    assert run.created == "2026-12-29T10:13:15Z"
    assert all(
        (stage.started, stage.finished) == (None, None)
        for stage in run.stages
        if stage.state == "not_done"
    )
    assert run.stages[0].started == run.stages[0].finished == "2026-12-29T10:13:15Z"


def test_the_run_holds_a_copy_of_what_was_signed(desk):
    made = desk.plan()
    run = desk.start()
    folder = desk.runs.folder(run.id)
    assert (folder / "plan" / "plan.json").read_bytes() == made.raw
    assert sorted(p.name for p in (folder / "plan" / "signatures").iterdir()) == [
        "auditor.cert",
        "auditor.json",
        "auditor.sig",
        "lab.cert",
        "lab.json",
        "lab.sig",
    ]
    assert decode((folder / "trust.json").read_bytes()) == desk.keys.trust
    assert sorted(p.name for p in folder.iterdir()) == ["plan", "run.json", "trust.json"]
    assert stat.S_IMODE((folder / "run.json").stat().st_mode) == 0o600
    # The version may be damaged later: the run still verifies.
    (desk.store.version_dir(ID, 1) / "plan.json").write_bytes(b"{}")
    assert desk.runs.frozen(run).digest == made.digest


def test_no_text_session_or_sender_is_in_the_record(desk):
    desk.plan()
    run = desk.start()
    text = (desk.runs.folder(run.id) / "run.json").read_text()
    for word in ("agent-1", "synthetic-12", "Synthetic request"):
        assert word not in text


def test_the_stages_are_written_as_they_happen(desk, monkeypatch):
    desk.plan()
    seen, save = [], desk.runs.save

    def record(run):
        save(run)
        seen.append((run.status, tuple(states(desk.runs.run(run.id)).values())))

    monkeypatch.setattr(desk.runs, "save", record)
    desk.start()
    running = [states for status, states in seen if status == "running"]
    assert running[0] == ("running", *["waiting"] * 5)
    assert running[1] == ("done", *["waiting"] * 5)
    assert ("done", "not_done", "not_done", "not_done", "running", "waiting") in running
    assert seen[-1][0] == "completed"


# ---------------------------------------------------------------- what stops a start


def test_a_start_needs_an_agreed_version(desk):
    assert desk.refused() == "not_agreed"
    desk.plan(agreed=False)
    assert desk.refused() == desk.runs.ready(ID) == "not_agreed"
    assert desk.runs.list() == [] and not (desk.store.root / "runs").exists()


@pytest.mark.parametrize("source", ["dev", "slack", "../prod"])
def test_a_start_needs_a_log_source_of_this_server(desk, source):
    """The source is asked for when the run starts. One this server does not offer is refused,
    whatever the plan's record says."""
    desk.plan()
    with pytest.raises(Refused) as why:
        desk.runs.start(ID, "2026-12", SAMIR, source)
    assert why.value.code == desk.runs.ready(ID, source) == "no_source"
    assert desk.runs.list() == []


def test_a_server_without_data_starts_nothing(desk):
    desk.plan()
    desk.settings = replace(desk.settings, log_sources=())
    assert desk.runs.source(ID) is None
    assert desk.refused() == desk.runs.ready(ID) == "no_source"


def test_a_run_records_the_source_it_was_started_on(desk, clock):
    """The source is chosen with the period, at the start. The plan's record is not changed."""
    desk.plan(source=None)
    before = desk.store.plan(ID)
    run = desk.runs.run(desk.runs.start(ID, "2026-12", SAMIR, "plant"))
    assert (run.scope.source_id, run.scope.sessions, run.scope.records) == ("plant", 13, 828)
    assert run.status == "completed" and desk.store.plan(ID).source_id is None
    assert replace(desk.store.plan(ID), last_run=0) == before
    clock.tick()
    again = desk.runs.run(desk.runs.start(ID, "2026-12", SAMIR, "prod"))
    assert (again.scope.source_id, again.scope.sessions) == ("prod", 28)


def test_the_source_of_a_run_that_names_none(desk, clock):
    """The last one used for this plan, else the one an old record names, else the one whose
    id is the plan's own name for its data, else the first this server offers."""
    desk.plan(source=None)
    assert desk.runs.source(ID).id == "prod"  # the first: the plan says "assistant-prod"
    assert desk.runs.source(ID, "plant").id == "plant" and desk.runs.source(ID, "dev") is None
    desk.store.set_source(ID, "plant", INES)  # a record of the time it was a setting
    assert desk.runs.source(ID).id == "plant"
    assert desk.start().scope.source_id == "plant"
    clock.tick()
    assert desk.runs.run(desk.runs.start(ID, "2026-12", SAMIR, "prod")).scope.source_id == "prod"
    assert desk.runs.source(ID).id == "prod"  # the last one used wins over the old setting
    clock.tick()
    assert desk.start().scope.source_id == "prod"


def test_an_old_setting_that_names_a_source_gone_since_is_not_in_the_way(desk):
    desk.plan(source="dev")
    assert desk.runs.ready(ID) is None and desk.start().scope.source_id == "prod"


def test_a_plan_that_names_a_source_of_this_server_reads_it(desk):
    def named(plan):
        counts.log_step(plan)["config"]["source"] = "plant"

    desk.plan(change=named, source=None)
    assert desk.runs.source(ID).id == "plant"


@pytest.mark.parametrize(
    "period, code",
    [
        ("2026-13", "unknown_period"),
        ("../2026-12", "unknown_period"),
        ("", "unknown_period"),
        ("2026-10", "empty"),
        ("2027-05", "empty"),
    ],
)
def test_a_start_needs_a_period_with_records(desk, period, code):
    desk.plan()
    assert desk.refused(period) == code
    assert desk.runs.ready(ID) is None and desk.runs.list() == []


def test_a_source_with_no_records_at_all(desk):
    desk.plan()
    folder = desk.settings.logs_dir / "prod" / "live.jsonl"
    folder.write_text(
        '{"id": "x", "time": 1765000000, "who": "a", "request_raw": {}, "response_raw": {}}\n'
    )
    assert desk.runs.ready(ID) == desk.refused() == "empty"


def test_a_source_whose_counts_are_not_known(desk):
    desk.plan(source="far")
    far = replace(desk.settings.log_source("prod"), id="far", folder="far", key="k", url="x")
    desk.settings = replace(desk.settings, log_sources=(far,))
    assert desk.runs.ready(ID) is None
    assert desk.refused() == "not_counted"


def test_a_signature_that_no_longer_verifies_stops_the_start(desk):
    desk.plan()
    changed = {**desk.keys.trust, "auditor_key": public_text(Ed25519PrivateKey.generate())}
    desk.keys.trust_file.write_text(json.dumps(changed))
    assert desk.refused() == desk.runs.ready(ID) == "signature"
    desk.keys.trust_file.unlink()
    assert desk.refused() == desk.runs.ready(ID) == "signature"
    assert desk.runs.list() == []


def test_a_damaged_version_does_not_run(desk):
    desk.plan()
    (desk.store.version_dir(ID, 1) / "plan.json").write_bytes(b"{}\n")
    assert desk.refused() == desk.runs.ready(ID) == "damaged"


def test_asking_whether_a_run_can_start_writes_nothing(desk):
    desk.plan()
    before = snapshot(desk.store.root)
    assert desk.runs.ready(ID) is None
    assert desk.runs.list() == [] and desk.runs.run("20261229T101200Z-a1b2c3") is None
    assert snapshot(desk.store.root) == before


# ---------------------------------------------------------------- a scope the plan pins


def test_a_run_covers_the_pinned_dates_and_senders_only(desk):
    desk.plan(change=pin("2026-12-10T00:00:00Z", "2026-12-20T00:00:00Z"))
    assert desk.runs.ready(ID) is None
    run = desk.start()
    scope = run.scope
    assert (scope.period, scope.start, scope.end, scope.over) == (
        ("2026-12", "2026-12-10T00:00:00Z", "2026-12-20T00:00:00Z", True)
    )
    source = desk.settings.log_source("prod")
    document = decode((desk.runs.folder(run.id) / "plan" / "plan.json").read_bytes())
    held = counts.held(desk.settings, source, counts.period("2026-12", START), document)
    assert (scope.sessions, scope.records) == (held.sessions, held.records)
    assert 0 < scope.records < 1198
    assert run.report.result["sessions"] == scope.sessions == 6


@pytest.mark.parametrize(
    "change, ready",
    [
        (pin("2026-12-10T00:00:00Z", "2026-12-20T00:00:00Z"), None),  # and not November
        (pin("2026-11-01T00:00:00Z", "2026-12-01T00:00:00Z", ["nobody"]), "outside_scope"),
        (pin("2025-01-01T00:00:00Z", "2025-02-01T00:00:00Z"), "outside_scope"),
    ],
)
def test_a_period_outside_the_pinned_scope_is_refused(desk, change, ready):
    desk.plan(change=change)
    assert desk.runs.ready(ID) == ready
    assert desk.refused("2026-11") == "outside_scope"
    assert desk.runs.list() == []


def test_words_in_the_filter_leave_the_plans_share_unknown(desk):
    def change(plan):
        counts.log_step(plan)["config"]["filter"]["keywords"] = ["invoice"]

    desk.plan(change=change)
    scope = desk.start().scope
    assert (scope.records, scope.kept_sessions, scope.kept_records) == (1198, None, None)
    assert scope.basis == "keywords"


# ---------------------------------------------------------------- a run that fails


def test_values_that_do_not_fit_fail_at_stage_five(desk):
    desk.plan(sample=json.dumps({"default": {"sessions": "$sessions"}}).encode())
    run = desk.start()
    assert (run.status, run.finished) == ("failed", "2026-12-29T10:12:00Z")
    assert run.stages[4] == RunStage(
        "report", "failed", "2026-12-29T10:12:00Z", "2026-12-29T10:12:00Z", "invalid_output"
    )
    assert run.report is None and states(run)["offline"] == "not_done"
    assert claims(run).signed and desk.runs.download(run, "Simulated.") is None


def test_a_bad_signature_fails_at_stage_one(desk, monkeypatch):
    """The keys can change between the check of the start and stage 1. Stage 1 is the box's
    own check of the run's copy, and it decides."""
    made = desk.plan()
    given = desk.signing.signatures(ID, 1)
    stranger = Ed25519PrivateKey.generate()
    certificate = make_certificate(desk.keys.roots["auditor"], "auditor", public_text(stranger))
    desk.sign(SAMIR, made.digest, stranger, certificate)  # another key than the one that signed
    monkeypatch.setattr(desk.signing, "signatures", lambda plan_id, n: given)
    run = desk.start()
    assert (run.status, run.stages[0].state, run.stages[0].code) == (
        ("failed", "failed", "invalid_signature")
    )
    assert set(list(states(run).values())[1:]) == {"not_done"}
    assert run.report is None and not claims(run).signed
    assert desk.runs.broken(run) == ("auditor",)


def test_whose_signature_is_broken(desk):
    desk.plan()
    run = desk.start()
    assert desk.runs.broken(run) == ()
    (desk.runs.folder(run.id) / "plan" / "signatures" / "lab.sig").unlink()
    assert desk.runs.broken(run) == ("lab",)
    (desk.runs.folder(run.id) / "plan" / "plan.json").write_bytes(b"{}")
    assert desk.runs.broken(run) == ("lab", "auditor")


def test_another_plan_in_the_runs_folder_is_not_the_plan_of_the_run(desk, built):
    desk.plan()
    run = desk.start()
    folder = desk.runs.folder(run.id) / "plan"
    other = built(2)
    (folder / "plan.json").write_bytes(other.raw)
    for party in ("lab", "auditor"):
        (folder / "signatures" / f"{party}.sig").write_text(desk.keys.sign(party, other.digest))
    with pytest.raises(Refused) as why:
        desk.runs.frozen(run)
    assert why.value.code == "damaged"


def test_a_fault_of_the_server_ends_the_run_and_says_so(desk, monkeypatch, caplog):
    desk.plan()
    monkeypatch.setattr("server.product.demo.values", lambda *args: 1 / 0)
    run = desk.start()
    assert (run.status, run.stages[4].code) == ("failed", "internal_error")
    assert "stopped at stage report" in caplog.text


# ---------------------------------------------------------------- a restart


def test_a_restart_interrupts_what_was_running(desk, clock, monkeypatch):
    desk.plan()
    done = desk.start()

    class Killed(BaseException):
        pass

    def kill(*args):
        raise Killed

    clock.tick()
    with monkeypatch.context() as patch:
        patch.setattr("server.product.demo.values", kill)
        with pytest.raises(Killed):
            desk.start()
    cut = desk.runs.list()[0]
    assert cut.status == "running" and states(cut)["report"] == "running"
    (desk.store.root / "runs" / ".tmp-half").mkdir()

    clock.tick()
    again = Runs(desk.store, desk.signing, lambda: desk.settings, desk.config)
    again.recover()
    after = again.run(cut.id)
    assert (after.status, after.finished) == ("interrupted", "2026-12-29T10:14:00Z")
    assert (after.stages[4].state, after.stages[4].code) == ("failed", "interrupted")
    assert states(after)["offline"] == "not_done"
    assert after.report is None
    assert again.run(done.id) == done
    assert not (desk.store.root / "runs" / ".tmp-half").exists()
    assert not claims(after).attested and not claims(after).verified


def test_recovering_a_folder_that_is_not_there_makes_nothing(desk):
    desk.runs.recover()
    assert not desk.store.root.exists()


# ---------------------------------------------------------------- claims


def test_a_demo_run_claims_its_two_signatures_and_nothing_of_a_box(desk):
    desk.plan()
    run = desk.start()
    said = claims(run)
    assert said.simulated and said.signed and said.test_keys
    assert not said.attested and not said.verified and said.box_release is None
    assert (run.box, run.input, run.verification, run.report.signature) == (None,) * 4


def test_claims_do_not_believe_a_demo_record_that_says_more(desk):
    desk.plan()
    run = desk.start()
    forged = replace(
        run,
        stages=tuple(replace(stage, state="done") for stage in run.stages),
        box={"image_digest": "sha256:" + "0" * 64, "release_tag": "v0.0.32"},
        verification={"at": AT},
    )
    said = claims(forged)
    assert not said.attested and not said.verified and said.box_release is None
    assert said.simulated


@pytest.mark.parametrize(
    "change",
    [
        {"box": {}},
        {"input": {}},
        {"verification": {}},
        {"report": RunReport("box", "completed", {}, None, None, 1, None)},
        {"report": RunReport("synthetic", "completed", {}, None, "authored", 1, "c2ln")},
        {"stages": (RunStage("attest", "done"),)},
        {"stages": (RunStage("export", "done"),)},
        {"stages": (RunStage("submit", "done"),)},
        {"stages": (RunStage("offline", "simulated"),)},
        {"stages": (RunStage("report", "done"),)},
        {"mode": "box"},
        {"id": "../../plans/x"},
    ],
)
def test_a_record_that_claims_a_box_is_not_saved(desk, change):
    desk.plan()
    run = desk.start()
    before = snapshot(desk.store.root)
    with pytest.raises(ValueError):
        desk.runs.save(replace(run, **change))
    assert snapshot(desk.store.root) == before


def test_a_run_keeps_the_mode_it_was_made_in(desk):
    desk.plan(sample=b'{"default": {}}')
    run = desk.start()  # failed: nothing in it but its mode says that it is a simulated one
    with pytest.raises(ValueError, match="keeps the mode"):
        desk.runs.save(replace(run, mode="box"))


def test_test_keys_are_said_only_when_they_are_known_to_be(desk, monkeypatch):
    desk.plan()
    trust = desk.keys.trust
    monkeypatch.setattr("server.deploystatus.production_trust_cached", lambda settings: trust)
    desk.settings = replace(desk.settings, trust_follows_production=True)
    assert not desk.start().signatures.test_keys


# ---------------------------------------------------------------- reading and the download


def test_the_list_is_newest_first_and_by_plan(desk, clock):
    desk.plan()
    made = []
    for period in ("2026-11", "2026-12", "2026-11"):
        made.append(desk.start(period).id)
        clock.tick()
    assert [run.id for run in desk.runs.list()] == made[::-1]
    assert [run.id for run in desk.runs.list(ID)] == made[::-1]
    assert desk.runs.list("another-plan") == []


def test_a_record_that_cannot_be_read_is_left_out_and_left_alone(desk):
    desk.plan()
    run = desk.start()
    path = desk.runs.folder(run.id) / "run.json"
    good = json.loads(path.read_text())
    for bad in (
        b"{",
        b"[]",
        json.dumps({**good, "schema": "snoopy-run/v3"}).encode(),
        json.dumps({**good, "more": 1}).encode(),
        json.dumps({**good, "id": "20261229T101200Z-ffffff"}).encode(),
    ):
        path.write_bytes(bad)
        assert desk.runs.run(run.id) is None and desk.runs.list() == []
        desk.runs.recover()
        assert path.read_bytes() == bad


@pytest.mark.parametrize("run_id", ["", ".", "..", "../plans", "20261229T101200Z-A1B2C3", "x\0"])
def test_another_name_is_no_run(desk, run_id):
    assert desk.runs.run(run_id) is None
    with pytest.raises(ValueError):
        desk.runs.folder(run_id)


def test_runs_of_the_old_pages_are_not_listed(desk):
    old = desk.settings.runs_dir / "20261201T000000Z-aaaaaa"
    old.mkdir(parents=True)
    (old / "state.json").write_text('{"status": "done"}')
    os.makedirs(desk.store.root / "runs" / old.name)
    (desk.store.root / "runs" / old.name / "state.json").write_text('{"status": "done"}')
    assert desk.runs.list() == []


def test_the_download_of_a_simulated_report(desk):
    desk.plan()
    run = desk.start()
    name, raw = desk.runs.download(run, "Simulated run. No box was contacted.")
    assert name == f"simulated-report-{run.id}.json"
    value = json.loads(raw)
    assert value["schema"] == "snoopy-demo-report/v1" and value["signature"] is None
    assert value["notice"] == "Simulated run. No box was contacted." and value["simulated"] is True
    assert value["result"] == run.report.result and value["values"] == "authored"
    assert value["plan"]["digest"] == run.plan.digest and value["scope"]["records"] == 1198
    assert not re.search(r"attest|verif|encrypt|\bsent\b", raw.decode(), re.IGNORECASE)
    with pytest.raises(AuditError) as why:  # a program that checks reports refuses it
        verify_report(value, {}, None, {}, run_id=run.id, input_commitment="")
    assert why.value.code == "invalid_report"
