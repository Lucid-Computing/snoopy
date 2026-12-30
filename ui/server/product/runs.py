"""Runs: the record, the stages and what a page may claim. A simulated run never
says attested, verified, encrypted or sent.

A run is a folder ``runs/<id>``: ``run.json``, the signed plan as it was at the start, and the
trust file of that moment. A box run keeps the box's files beside them (boxrun.py)."""

from __future__ import annotations

import json
import logging
import re
import secrets
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aiab.audit.protocol import AuditError, canonical, decode, verify_signature
from aiab.baked.bundle import (
    PARTIES,
    PLAN_FILE,
    bundle_files,
    certified_key,
    file_digest,
    load_bundle,
)
from aiab.baked.output import capacity

from server import plan_view as pv
from server.config import LogSource, Settings
from server.product import activity, boxrun, counts, demo
from server.product.config import Config, test_keys
from server.product.models import (
    Party,
    Person,
    PlanRecord,
    RunPlan,
    RunRecord,
    RunReport,
    RunScope,
    RunSignature,
    RunSignatures,
    RunStage,
)
from server.product.signing import Signing
from server.product.store import Damaged, Refused, Store, from_json, new_folder, to_json, write_file

if TYPE_CHECKING:
    from aiab.baked.bundle import Bundle

SCHEMA = "snoopy-run/v2"
DEMO_REPORT = "snoopy-demo-report/v1"  # no verifier knows it, so a program refuses the file
RUN_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{6}")
STAGES = ("verify", "attest", "export", "submit", "report", "offline")
OF_A_BOX = ("attest", "export", "submit", "offline")  # what a simulated run never does

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Claims:
    simulated: bool
    signed: bool
    test_keys: bool
    attested: bool
    verified: bool
    box_release: str | None


def claims(run: RunRecord) -> Claims:
    """The only source of these words for a page."""
    done = {stage.key for stage in run.stages if stage.state == "done"}
    box = run.box if run.mode == "box" and run.box else {}
    attested = "attest" in done and bool(box.get("image_digest"))
    return Claims(
        simulated=run.mode == "demo",
        signed="verify" in done,
        test_keys=run.signatures.test_keys,
        attested=attested,
        verified=run.mode == "box" and "offline" in done and run.verification is not None,
        box_release=(box.get("release_tag") or None) if attested else None,
    )


def instant(when: datetime) -> str:
    return when.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _check(run: RunRecord) -> None:
    """ValueError for a record that says more than its mode can have done."""
    if not RUN_ID.fullmatch(run.id):
        raise ValueError("not a run id")
    report, states = run.report, {stage.key: stage.state for stage in run.stages}
    if run.mode == "box":
        if report is not None and report.origin != "box" or "simulated" in states.values():
            raise ValueError("a box run holds the box's report or none")
        return
    if (
        run.box is not None
        or run.input is not None
        or run.verification is not None
        or (report is not None and (report.origin != "synthetic" or report.signature is not None))
        or any(states.get(key) in ("done", "simulated") for key in OF_A_BOX)
        or states.get("report") == "done"
    ):
        raise ValueError("a simulated run claims nothing of a box")


@dataclass(frozen=True)
class _Agreed:
    """What a run of the plan starts from: checked, and read under the plan's lock."""

    plan: PlanRecord
    n: int
    document: dict
    raw: bytes
    signatures: RunSignatures
    source: LogSource
    trust: dict


class _Gone(Exception):
    """The record of a run in progress is not the one its thread wrote."""


class Runs:
    """``start`` raises store.Refused with: not_agreed, no_source (the server holds no data
    source, or not the one asked for), unknown_period, outside_scope, empty, signature,
    box_not_ready, damaged (the stored version no longer gives its digest), not_counted (what
    the source holds is not known yet).

    The data source is chosen when a run starts, with its period. A plan record may still
    carry ``source_id`` from the time it was a setting of the plan: it is then the default."""

    def __init__(
        self,
        store: Store,
        signing: Signing,
        get_settings: Callable[[], Settings],
        config: Config,
    ) -> None:
        self.store, self.signing = store, signing
        self.get_settings, self.config = get_settings, config

    # ---- starting

    def start(
        self, plan_id: str, period_id: str, person: Person, source_id: str | None = None
    ) -> str:
        """The run's id. ``source_id``: the data source it reads; None or "": the plan's
        default (``source``). In demo mode the run has ended when this returns, unless
        ``config.stage_seconds`` says to show each stage for a while."""
        settings, now = self.get_settings(), self.config.now()
        month = counts.period(period_id, now)
        if month is None:
            raise Refused("unknown_period")
        if self.store.plan(plan_id) is None:
            raise Refused("not_agreed")
        _trust(settings)
        self.signing.heal(plan_id)
        with self.store.lock(plan_id):
            agreed = self._agreed(plan_id, settings, source_id)
            scope = self._scope(settings, agreed, month, now)
            sample = self.store.sample(plan_id, agreed.n)
            run = self._create(settings, agreed, scope, person, now)
        if run.mode == "box":
            self._in_background(run.id, boxrun.follow, self, run.id)
        elif self.config.stage_seconds:
            self._in_background(run.id, self._simulate, run, sample)
        else:
            self._simulate(run, sample)
        return run.id

    @staticmethod
    def _in_background(run_id: str, target: Callable[..., None], *args: Any) -> None:
        threading.Thread(target=target, args=args, daemon=True, name=f"run-{run_id}").start()

    def source(self, plan_id: str, source_id: str | None = None) -> LogSource | None:
        """The data source a run of this plan reads. ``source_id`` given: that one, or None
        when this server does not offer it. Else the default: the source of the plan's last
        run, else the one the plan record names (the old setting), else the one whose id is
        the plan's own name for its data, else the first this server offers."""
        offered = counts.offered(self.get_settings())
        if source_id:
            return next((s for s in offered if s.id == source_id), None)
        by_id = {s.id: s for s in offered}
        wanted = [run.scope.source_id for run in self.list(plan_id)[:1]]
        plan = self.store.plan(plan_id)
        if plan is not None:
            wanted += [plan.source_id or "", self._named(plan)]
        found = next((by_id[one] for one in wanted if one in by_id), None)
        return found or next(iter(offered), None)

    def _named(self, plan: PlanRecord) -> str:
        """The plan's own name for its data, in the version that runs. "": it cannot be read."""
        n = plan.agreed[-1].n if plan.agreed else plan.current
        try:
            document = decode(self.store.plan_bytes(plan.plan_id, n))
            return str(counts.log_step(document)["config"]["source"])
        except (Damaged, ValueError, KeyError, TypeError, StopIteration):
            return ""

    def ready(self, plan_id: str, source_id: str | None = None) -> str | None:
        """Why a run cannot start (a code of ``start``), or None. It writes nothing.
        ``source_id``: as ``start``."""
        settings = self.get_settings()
        try:
            agreed = self._agreed(plan_id, settings, source_id)
        except Refused as why:
            return why.code
        found = counts.months(settings, agreed.source, self.config.now())
        if found is None:
            return None
        if not found:
            return "empty"
        left = counts.choices(settings, agreed.source, agreed.document, self.config.now())
        return "outside_scope" if left == [] else None

    def _agreed(self, plan_id: str, settings: Settings, source_id: str | None = None) -> _Agreed:
        plan = self.store.plan(plan_id)
        if plan is None or not plan.agreed:
            raise Refused("not_agreed")
        n = plan.agreed[-1].n
        try:
            raw = self.store.plan_bytes(plan_id, n)
        except Damaged:
            raise Refused("damaged") from None
        trust = _trust(settings)
        given = self.signing.signatures(plan_id, n)
        lab, auditor = given.get("lab"), given.get("auditor")
        if lab is None or auditor is None:
            raise Refused("signature")
        source = self.source(plan_id, source_id)
        if source is None:
            raise Refused("no_source")
        tests = test_keys(settings, trust)
        if self.config.run_mode == "box" and boxrun.problem(settings, tests, source):
            raise Refused("box_not_ready")
        signatures = RunSignatures(
            RunSignature(lab.by.name, lab.at, lab.key),
            RunSignature(auditor.by.name, auditor.at, auditor.key),
            tests,
        )
        return _Agreed(plan, n, decode(raw), raw, signatures, source, trust)

    def _scope(
        self, settings: Settings, agreed: _Agreed, month: counts.Period, now: datetime
    ) -> RunScope:
        """The period as the run covers it, and its counts, from metadata."""
        document = agreed.document
        cut = counts.within(month, document, now)
        if cut is None:
            raise Refused("outside_scope")
        found = counts.held(settings, agreed.source, cut, document)
        if found is None:
            raise Refused("not_counted")
        if not found.records:
            anyone = counts.selected(settings, agreed.source, month.start, month.end)
            raise Refused("outside_scope" if anyone else "empty")
        return RunScope(
            period=month.id,
            start=instant(cut.start),
            end=instant(cut.end),
            over=cut.over,
            source_in_plan=counts.log_step(document)["config"]["source"],
            source_id=agreed.source.id,
            sessions=found.sessions,
            records=found.records,
            kept_sessions=found.kept_sessions,
            kept_records=found.kept_records,
            basis=found.basis,
            counted=instant(now.replace(microsecond=0)),
        )

    def _create(
        self, settings: Settings, agreed: _Agreed, scope: RunScope, person: Person, now: datetime
    ) -> RunRecord:
        """The run's folder, complete: the plan's exact bytes and signatures, the trust file
        in use, and the record. What happens to the plan afterwards changes nothing here."""
        ref = next(v for v in agreed.plan.versions if v.n == agreed.n)
        run = RunRecord(
            id=f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}",
            number=self.store.take_run_number(agreed.plan.plan_id),
            mode=self.config.run_mode,
            status="running",
            created=instant(now.replace(microsecond=0)),
            finished=None,
            by=person,
            plan=RunPlan(
                agreed.plan.plan_id, agreed.n, ref.digest, ref.commit, agreed.document["title"]
            ),
            signatures=agreed.signatures,
            scope=scope,
            stages=tuple(RunStage(key, "waiting") for key in STAGES),
            report=None,
        )
        _check(run)
        given = self.store.version_dir(agreed.plan.plan_id, agreed.n) / "signatures"
        with new_folder(self.folder(run.id)) as folder:
            signatures = folder / "plan" / "signatures"
            signatures.mkdir(parents=True, mode=0o700)
            write_file(folder / "plan" / PLAN_FILE, agreed.raw)
            for name in (
                f"{party}.{kind}" for party in PARTIES for kind in ("cert", "json", "sig")
            ):
                if (given / name).is_file():
                    write_file(signatures / name, (given / name).read_bytes())
            write_file(folder / "trust.json", canonical(agreed.trust) + b"\n")
            if run.mode == "box":
                write_file(folder / "release.json", settings.release_file.read_bytes())
            write_file(folder / "run.json", _text(run))
        self._tell(run)
        return run

    # ---- the stages

    def _simulate(self, run: RunRecord, sample: bytes | None) -> None:
        """The stages of a run with no box. The first is real, and so were the counts; the
        values are made up; the rest is not done. A failure of the server ends the run as a
        failed one, so that no record says it is running when nothing runs.

        ``_show`` waits before the act of each of the five stages, so the same records are
        written with and without a wait. A stage that is shown and not done stays ``waiting``
        until then: nothing is recorded that did not happen."""
        key = "verify"
        try:
            run = self.mark(run, key, "running")
            self._show(run)
            bundle = self.frozen(run)
            run = self.mark(run, key, "done")
            for key in ("attest", "export", "submit"):
                if key != "submit":  # one stage with "export", for the people who read it
                    self._show(run)
                run = self.mark(run, key, "not_done")
            key = "report"
            self._show(run)
            run = self.mark(run, key, "running")
            result, made = demo.values(bundle, sample, _held(run.scope), _period(run.scope))
            report = RunReport(
                "synthetic", "completed", result, None, made, capacity(bundle.config), None
            )
            run = self.mark(replace(run, report=report), key, "simulated")
            self._show(run)
            run = self.mark(run, "offline", "not_done")
            self.save(replace(run, status="completed", finished=self.stamp()))
        except _Gone:
            log.warning("run %s was ended or removed while it was shown", run.id)
        except Refused as stop:
            self.fail(run, key, stop.code)
        except Exception:
            log.exception("run %s stopped at stage %s", run.id, key)
            self.fail(run, key, "internal_error")

    def _show(self, run: RunRecord) -> None:
        """Leave a simulated run at its stage for the time the server was told, with no lock
        held. _Gone when its record is no longer the one this thread wrote: its folder was
        removed, or a server that started since has ended it."""
        if not self.config.stage_seconds:
            return
        self.config.sleep(self.config.stage_seconds)
        if self.run(run.id) != run:
            raise _Gone

    def frozen(self, run: RunRecord) -> Bundle:
        """Stage 1, in both modes: the box's own check of the copy this run holds, with both
        signatures. Refused with the box's code."""
        folder = self.folder(run.id)
        try:
            bundle = load_bundle(
                folder / "plan", decode((folder / "trust.json").read_bytes()), signed=True
            )
        except AuditError as exc:
            raise Refused(exc.code) from None
        except (OSError, ValueError, TypeError, KeyError, RecursionError, MemoryError):
            raise Refused("invalid_bundle") from None
        if bundle.digest != run.plan.digest:
            raise Refused("damaged")
        return bundle

    def mark(self, run: RunRecord, key: str, state: Any, code: str | None = None) -> RunRecord:
        """The run with this stage in a new state, saved. A stage that was not done has no
        times."""

        def move(stage: RunStage) -> RunStage:
            if stage.key != key:
                return stage
            if state == "running":
                return replace(stage, state=state, started=self.stamp())
            ended = None if state in ("waiting", "not_done") else self.stamp()
            return replace(stage, state=state, finished=ended, code=code)

        run = replace(run, stages=tuple(move(stage) for stage in run.stages))
        self.save(run)
        return run

    def fail(self, run: RunRecord, key: str, code: str) -> RunRecord:
        """The run, ended at this stage. The stages after it were not done."""
        return self._end(run, key, code, "failed")

    def _end(self, run: RunRecord, key: str, code: str, status: Any) -> RunRecord:
        stages = tuple(
            replace(stage, state="failed", finished=self.stamp(), code=code)
            if stage.key == key
            else replace(stage, state="not_done")
            if stage.state in ("waiting", "running")
            else stage
            for stage in run.stages
        )
        run = replace(run, stages=stages, status=status, finished=self.stamp())
        self.save(run)
        return run

    # ---- the records

    def folder(self, run_id: str) -> Path:
        if not RUN_ID.fullmatch(run_id):
            raise ValueError("not a run id")
        return self.store.root / "runs" / run_id

    def run(self, run_id: str) -> RunRecord | None:
        """None for an unknown run and for a record that cannot be read."""
        if not RUN_ID.fullmatch(run_id):
            return None
        try:
            value = json.loads((self.folder(run_id) / "run.json").read_bytes())
            if value.pop("schema") != SCHEMA:
                return None
            run = from_json(RunRecord, value)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return None
        return run if run.id == run_id else None

    def list(self, plan_id: str | None = None) -> list[RunRecord]:
        """Newest first: by the second they were made in, then by their number."""
        try:
            names = [path.name for path in (self.store.root / "runs").iterdir()]
        except OSError:
            return []
        read = (self.run(name) for name in names)
        found = [r for r in read if r is not None and plan_id in (None, r.plan.plan_id)]
        return sorted(found, key=lambda r: (r.created, r.number, r.id), reverse=True)

    def save(self, run: RunRecord) -> None:
        """ValueError for a demo record that claims anything of a box, and for a run that
        would change its mode or its number."""
        _check(run)
        before = self.run(run.id)
        if before is not None and before.mode != run.mode:
            raise ValueError("a run keeps the mode it was made in")
        if before is not None and before.number != run.number:
            raise ValueError("a run keeps its number")
        write_file(self.folder(run.id) / "run.json", _text(run))
        self._tell(run)

    def _tell(self, run: RunRecord) -> None:
        """Its number in the store's index, its start and its end in Activity."""
        self.store.know_run(run.plan.plan_id, run.number, run.id)
        plan = self.store.plan(run.plan.plan_id)
        if plan is not None:
            self.store.activity.add(*activity.of_run(plan, run))

    def recover(self) -> None:
        """At start: each stored ``running`` becomes ``interrupted``. What a killed server
        left goes: half-made folders, and the records of a box run."""
        for path in (self.store.root / "runs").glob(".tmp-*"):
            shutil.rmtree(path, ignore_errors=True)
        for run in self.list():
            boxrun.forget_records(self.folder(run.id))
            if run.status == "running":
                stage = next(
                    (s.key for s in run.stages if s.state in ("running", "waiting")), STAGES[-1]
                )
                self._end(run, stage, "interrupted", "interrupted")

    # ---- for the pages

    def broken(self, run: RunRecord) -> tuple[Party, ...]:
        """Whose signature on the run's copy of the plan does not verify with the trust file
        the run holds: for the sentence of a run that failed at stage 1."""
        folder = self.folder(run.id)
        try:
            trust = decode((folder / "trust.json").read_bytes())
            digest = file_digest(bundle_files(folder / "plan"))
        except (OSError, AuditError):
            return ()
        out: list[Party] = []
        for party in PARTIES:
            given = folder / "plan" / "signatures" / party
            try:
                key = certified_key(decode(given.with_suffix(".cert").read_bytes()), party, trust)
                signature = given.with_suffix(".sig").read_text(encoding="ascii").strip()
                verify_signature(key, signature, "plan-bundle", {"plan_digest": digest})
            except (OSError, ValueError, KeyError):  # AuditError is a ValueError
                out.append(party)
        return tuple(out)

    def download(self, run: RunRecord, sentence: str) -> tuple[str, bytes] | None:
        """The report as a file: its name and its bytes. ``sentence`` says that the run was
        simulated and is part of a simulated report. None without a report."""
        if run.report is None:
            return None
        if run.mode == "box":
            try:
                return f"report-{run.id}.json", (self.folder(run.id) / "report.json").read_bytes()
            except OSError:
                return None
        value = {
            "schema": DEMO_REPORT,
            "simulated": True,
            "notice": sentence,
            "run": run.id,
            "created": run.created,
            "plan": to_json(run.plan),
            "scope": to_json(run.scope),
            "status": run.report.status,
            "values": run.report.made,
            "result": run.report.result,
            "signature": None,
        }
        text = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
        return f"simulated-report-{run.id}.json", text.encode()

    def stamp(self) -> str:
        """Now, as the records write it."""
        return instant(self.config.now().replace(microsecond=0))


def _trust(settings: Settings) -> dict:
    """The trust file in use. Without one no signature verifies."""
    try:
        return pv.load_trust(settings)
    except (OSError, AuditError):
        raise Refused("signature") from None


def _text(run: RunRecord) -> bytes:
    text = json.dumps({"schema": SCHEMA, **to_json(run)}, indent=2, ensure_ascii=False) + "\n"
    return text.encode()


def _held(scope: RunScope) -> counts.Held:
    return counts.Held(
        scope.sessions, scope.records, scope.kept_sessions, scope.kept_records, scope.basis
    )


def _period(scope: RunScope) -> counts.Period:
    return counts.Period(
        scope.period, *(datetime.fromisoformat(t) for t in (scope.start, scope.end)), scope.over
    )
