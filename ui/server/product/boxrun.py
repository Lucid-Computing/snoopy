"""A run on a real box. Nobody has run this against a live box.

It follows ``server.runs._execute`` and uses its two helpers: every step that talks to the
box, and the check of the report, is a command of the auditor tool. Two things differ. The
records are those of the period, not of whole sessions; and the export states the chosen
period and its senders, where the ``mock-export`` command states the first to the last record.

The run keeps what a later check needs (anchor, admission, scope, report, and the trust and
release files of the start). The records and the submission, which holds them all, are deleted
once the box has them, when a stage fails, and at the next start of the server."""

from __future__ import annotations

import base64
import json
import logging
import re
import subprocess
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from aiab.audit.protocol import AuditError, canonical, decode, sign_bytes
from aiab.baked.output import capacity
from aiab.baked.records import export_statement
from aiab.config import ConfigurationError

from server import proxylogs
from server import runs as old
from server.config import LogSource, Settings
from server.product import counts
from server.product.models import RunRecord, RunReport
from server.product.store import Refused, write_file

if TYPE_CHECKING:
    from aiab.baked.bundle import Bundle

    from server.product.runs import Runs

HOLDS_RECORDS = ("records.jsonl", "records.jsonl.sealed", "submission.json")
CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")

log = logging.getLogger(__name__)


def missing(settings: Settings) -> str | None:
    """What this server lacks to reach a box, for the server's log, or None. No network and no
    path in it."""
    try:
        release = decode(settings.release_file.read_bytes())
        complete = isinstance(release, dict) and all(
            release.get(k) for k in ("host", "repo", "release_digest", "policy_digest")
        )
    except (OSError, AuditError):
        complete = False
    if not complete:
        return "this server has no usable release file for the box"
    for name, what in (("lab.token", "the box's access token"), ("logger.key", "the logger's key")):
        if not (settings.demo_keys_dir / name).is_file():
            return f"{what} ({name}) is not on this server"
    return None


def problem(settings: Settings, test_keys: bool, source: LogSource | None = None) -> str | None:
    """Why no box run can start on this server, or of this source, or None. The words fit
    after "The run could not start: "."""
    if missing(settings):
        return "this server cannot reach a box"
    if test_keys:
        return "this server uses test keys, and a box refuses their signatures"
    if source is not None and source.kind == "logger":
        return "the records of this data source are encrypted by its own log server"
    if source is not None and source.hub:
        return "the records of this data source are not on this server"
    return None


def forget_records(folder: Path) -> None:
    for name in HOLDS_RECORDS:
        (folder / name).unlink(missing_ok=True)


def follow(runs: Runs, run_id: str) -> None:
    """The six stages, in a thread of their own. The record is saved at each change."""
    run = runs.run(run_id)
    if run is None or run.mode != "box" or run.status != "running":
        return
    folder = runs.folder(run_id)
    settings = replace(
        runs.get_settings(),
        trust_file=folder / "trust.json",
        release_file=folder / "release.json",
    )
    try:
        _Box(runs, settings, folder, run).go()
    finally:
        forget_records(folder)


class _Box:
    """One run. ``self.run`` is the record as it was last saved."""

    def __init__(self, runs: Runs, settings: Settings, folder: Path, run: RunRecord) -> None:
        self.runs, self.settings, self.folder, self.run = runs, settings, folder, run
        self.release = ("--release", str(settings.release_file))
        self.connection = (
            *self.release,
            "--token-file",
            str(settings.demo_keys_dir / "lab.token"),
        )

    def go(self) -> None:
        key = "verify"
        try:
            bundle = self.stage(key, lambda: self.runs.frozen(self.run))
            for key, act in (
                ("attest", self.attest),
                ("export", lambda: self.export(bundle)),
                ("submit", self.submit),
                ("report", lambda: self.report(bundle)),
                ("offline", self.offline),
            ):
                self.stage(key, act)
            self.run = replace(self.run, status="completed", finished=self.runs.stamp())
            self.runs.save(self.run)
        except Refused as stop:
            self.runs.fail(self.run, key, stop.code)
        except AuditError as exc:
            self.runs.fail(self.run, key, exc.code)
        except ConfigurationError:
            self.runs.fail(self.run, key, "invalid_key_file")
        except subprocess.TimeoutExpired:
            self.runs.fail(self.run, key, "timeout")
        except Exception:
            log.exception("run %s stopped at stage %s", self.run.id, key)
            self.runs.fail(self.run, key, "internal_error")

    def stage(self, key, act):
        self.run = self.runs.mark(self.run, key, "running")
        given = act()
        self.run = self.runs.mark(self.run, key, "done")
        return given

    def cli(self, *args: str, offline: bool = False, timeout: float | None = 400) -> dict | None:
        """One command of the auditor tool. Its last line on failure is a code; anything else
        it may print stays out of the record."""
        try:
            return old._cli(
                self.settings, self.folder / "plan", *args, offline=offline, timeout=timeout
            )
        except RuntimeError as exc:
            code = str(exc).strip()
            raise Refused(code if CODE.fullmatch(code) else "internal_error") from None

    def file(self, name: str) -> Path:
        return self.folder / f"{name}.json"

    def read(self, name: str) -> dict:
        return decode(self.file(name).read_bytes())

    def attest(self) -> None:
        self.cli("pin-identity", *self.connection, "--output", str(self.file("anchor")))
        anchor = self.read("anchor")
        release, manifest, identity = anchor["release"], anchor["manifest"], anchor["identity"]
        box = {
            "host": release["host"],
            "release_tag": release.get("tag"),
            "image_digest": manifest["image_digest"],
            "policy_digest": identity["policy_digest"],
            "boot_id": identity["boot_id"],
            "report_key": identity["public_key"],
        }
        self.run = replace(self.run, box=box)

    def export(self, bundle: Bundle) -> None:
        """The period's records, encrypted for the box attested in stage 2 and signed with the
        logger's key. A box that publishes no key to encrypt to gets nothing."""
        from auditor.baked import private  # the reader of a key file that the tool uses

        identity = self.read("anchor")["identity"]
        if "encryption_key" not in identity:
            raise Refused("no_encryption_key")
        key = private(self.settings.demo_keys_dir / "logger.key")
        public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
        if public != self.read("trust")["logger_key"]:
            raise Refused("wrong_logger_key")

        fixture = self.folder / "records.jsonl"
        write_file(fixture, "".join(self.records(bundle.plan)).encode())
        old._seal_here(fixture, identity)
        records = list(old._lines(fixture))
        fixture.unlink()
        scope = {
            "logger_key_id": "logger",
            "window_start": self.run.scope.start,
            "window_end": self.run.scope.end,
            "agents": sorted({r["agent_id"] for r in records}),
        }
        statement = export_statement(records, scope)
        evidence = {
            "statement": statement,
            "signature": base64.b64encode(
                key.sign(sign_bytes("record-export", statement))
            ).decode(),
        }
        submission = {
            "submission_id": f"snoopy-{self.run.id}",
            "plan_digest": bundle.digest,
            "input_scope": scope,
            "records": records,
            "logger_evidence": evidence,
        }
        write_file(self.file("submission"), canonical(submission) + b"\n")
        write_file(
            self.file("scope"),
            canonical({"input_scope": scope, "logger_evidence": evidence}) + b"\n",
        )
        self.run = replace(
            self.run,
            input={
                "commitment": None,
                "records_digest": statement["records_digest"],
                "record_count": statement["record_count"],
                "encrypted": all("enc" in r for r in records),
            },
        )

    def records(self, plan: dict) -> Iterator[str]:
        """What the box gets, one JSON line a record. The source is read again, so the counts
        of the record become those of what is sent."""
        scope = self.run.scope
        source = next((s for s in self.settings.log_sources if s.id == scope.source_id), None)
        chosen = source and counts.selected(
            self.settings,
            source,
            datetime.fromisoformat(scope.start),
            datetime.fromisoformat(scope.end),
            counts.senders(plan),
        )
        if not chosen:
            raise Refused("no_records")
        found = counts.tally(chosen, plan)
        self.run = replace(
            self.run,
            scope=replace(
                scope,
                sessions=found.sessions,
                records=found.records,
                kept_sessions=found.kept_sessions,
                kept_records=found.kept_records,
                counted=self.runs.stamp(),
            ),
        )
        most, size = self.settings.max_send_mb * (1 << 20), 0
        for record in proxylogs.box_records(chosen):
            line = json.dumps(record) + "\n"
            size += len(line)
            if most and size > most:
                raise Refused("too_many_records")
            yield line

    def submit(self) -> None:
        self.cli(
            "submit",
            *self.connection,
            "--input",
            str(self.file("submission")),
            "--output",
            str(self.file("admission")),
            timeout=None,  # the box checks every record before it answers
        )
        forget_records(self.folder)
        commitment = self.read("admission")["input_commitment"]
        self.run = replace(self.run, input={**(self.run.input or {}), "commitment": commitment})

    def admitted(self) -> tuple[str, ...]:
        admission = self.read("admission")
        return (
            "--run-id",
            admission["run_id"],
            "--input-commitment",
            admission["input_commitment"],
        )

    def report(self, bundle: Bundle) -> None:
        self.cli(
            "report",
            *self.connection,
            *self.admitted(),
            "--output",
            str(self.file("report")),
            timeout=None,  # a run takes as long as its records need
        )
        envelope = self.read("report")
        report = envelope["report"]
        self.run = replace(
            self.run,
            report=RunReport(
                origin="box",
                status=report["status"],
                result=report.get("result"),
                error=report.get("error"),
                made=None,
                bits=capacity(bundle.config),
                signature=envelope["signature"],
            ),
        )
        if report["status"] == "failed":  # the box's own answer: no values came out
            raise Refused(report["error"])

    def offline(self) -> None:
        given = self.cli(
            "verify-offline",
            *self.release,
            "--anchor",
            str(self.file("anchor")),
            "--report",
            str(self.file("report")),
            *self.admitted(),
            offline=True,
        )
        if not given or given.get("verified") is not True:
            raise Refused("invalid_report")
        self.run = replace(
            self.run,
            verification={
                "at": self.runs.stamp(),
                "offline": True,
                "trust_basis": given["trust_basis"],
            },
        )
