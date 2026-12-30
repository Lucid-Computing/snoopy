"""What happened in Snoopy: one line an act in ``activity.jsonl``, append only.

The state is written first and the event after it. ``derive`` tells every act that the records
hold, with its true time: at start it adds what a crash left out, and it makes the whole file
of a folder that is moved to this format. An act has one key for ever, so telling it twice
changes nothing."""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from server.product.models import Event, Person, PlanRecord, ProposalRecord, ReviewPass, RunRecord

if TYPE_CHECKING:
    from server.product.store import Store

log = logging.getLogger("snoopy.activity")

GROUPS = ("versions", "reviews", "signatures", "runs")
STAGE_OF = {  # a recorded stage to the stage of five that people read
    "verify": 1,
    "attest": 2,
    "export": 3,
    "submit": 3,
    "report": 4,
    "offline": 5,
}


@dataclass(frozen=True)
class Happening:
    key: str  # says which act this is; the same act has the same key for ever
    at: str
    group: Literal["versions", "reviews", "signatures", "runs"]
    kind: str  # the act: words_home.event has a sentence for each
    seen_by: Literal["both", "lab"]
    plan_id: str
    plan_created: str  # with plan_id: which plan, when an id was used twice
    by: Person | None = None  # None: Snoopy, or the organisation
    n: int | None = None  # the version it is about
    other: int | None = None  # the version replaced, or whose proposal ended
    commit: str | None = None
    file: str | None = None
    line: int | None = None
    count: int | None = None  # comments of a review, or values of a finished run
    run: int | None = None  # its number
    period: str | None = None  # "2026-12"
    stage: int | None = None  # of five
    simulated: bool = False
    source: str | None = None  # a data source's id
    first: int | None = field(default=None, metadata={"added": True})  # of a range up to ``line``


class Activity:
    """The events of one state folder. It reads the file once and keeps it in memory."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._guard = threading.Lock()
        self._all: list[Happening] | None = None  # in the order of the file
        self._keys: set[str] = set()

    def open(self) -> None:
        """Read the file. A last line without its line feed was cut by a crash and goes: its
        act is told again by ``derive``."""
        with self._guard:
            self._read()

    def _read(self) -> list[Happening]:
        from server.product.store import from_json  # store.py imports this module

        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            raw = b""
        whole = raw[: raw.rfind(b"\n") + 1]
        if len(whole) < len(raw):
            with self.path.open("r+b") as file:
                file.truncate(len(whole))
        found, unread = [], 0
        for line in whole.split(b"\n")[:-1]:
            try:
                found.append(from_json(Happening, json.loads(line)))
            except (ValueError, RecursionError):
                unread += 1
        if unread:
            log.warning("%d lines of %s cannot be read and are left", unread, self.path.name)
        self._all, self._keys = found, {one.key for one in found}
        return found

    def add(self, *what: Happening) -> None:
        """Append those that are not told yet, on disk when this returns."""
        from server.product.store import to_json

        with self._guard:
            known = self._all if self._all is not None else self._read()
            new = []
            for one in what:
                if one.key not in self._keys:
                    self._keys.add(one.key)
                    new.append(one)
            if not new:
                return
            text = "".join(json.dumps(to_json(one), ensure_ascii=False) + "\n" for one in new)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(fd, "ab") as file:
                    file.write(text.encode())
                    file.flush()
                    os.fsync(file.fileno())
            except BaseException:
                self._all = None  # what is on disk is not known: read it again at the next use
                raise
            known.extend(new)

    def read(
        self,
        person: Person,
        *,
        plan_id: str | None = None,
        group: str | None = None,
        before: str | None = None,
        limit: int = 50,
    ) -> tuple[list[Happening], str | None]:
        """Newest first, only what this person may see, and the cursor of the next page: what
        to give as ``before``. None when nothing is left. A page takes every event of its last
        second, so that the next one loses none."""
        with self._guard:
            known = list(self._all if self._all is not None else self._read())
        found = [
            (one.at, place, one)
            for place, one in enumerate(known)
            if (person.party == "lab" or one.seen_by == "both")
            and plan_id in (None, one.plan_id)
            and group in (None, one.group)
            and (before is None or one.at < before)
        ]
        found.sort(key=lambda entry: entry[:2], reverse=True)
        end = min(max(limit, 1), len(found))
        while 0 < end < len(found) and found[end][0] == found[end - 1][0]:
            end += 1
        page = [one for _, _, one in found[:end]]
        return page, page[-1].at if end < len(found) else None


# ---------------------------------------------------------------- telling


def plan_key(plan: PlanRecord) -> str:
    return f"{plan.plan_id}~{plan.created}"


def _of_plan(plan: PlanRecord, key: str, at: str, group: str, kind: str, **more) -> Happening:
    more.setdefault("seen_by", "both")
    return Happening(
        key=f"{plan_key(plan)}/{key}",
        at=at,
        group=group,  # type: ignore[arg-type]
        kind=kind,
        plan_id=plan.plan_id,
        plan_created=plan.created,
        **more,
    )


def connected(plan: PlanRecord) -> Happening:
    return _of_plan(plan, "connected", plan.created, "versions", "connected", by=plan.created_by)


def not_built(plan: PlanRecord, sha: str, seen: str) -> Happening:
    """For the lab: the auditor never learns of a commit that did not build."""
    return _of_plan(plan, f"commit/{sha}", seen, "versions", "not_built", commit=sha, seen_by="lab")


def source_chosen(plan: PlanRecord, source: str, by: Person, at: str) -> Happening:
    return _of_plan(plan, f"source/{at}/{source}", at, "versions", "source", by=by, source=source)


def removed(plan: PlanRecord, by: Person, at: str) -> Happening:
    return _of_plan(plan, "removed", at, "versions", "removed", by=by, seen_by="lab")


def comments_of(review: ReviewPass) -> int:
    """How many comments a finished review sent: those on lines, and the overall one."""
    return len(review.threads) + bool(review.body.strip())


def of_event(plan: PlanRecord, proposal: ProposalRecord, event: Event) -> Happening | None:
    """An event of a proposal as Activity tells it. None: it is told by another one."""

    def tell(group: str, kind: str, **more) -> Happening:
        return _of_plan(plan, f"p{proposal.n}/{event.id}", event.at, group, kind, **more)

    by, n = event.by, event.n
    if event.kind == "version":
        return tell("versions", "proposed", n=n, other=event.replaces)
    if event.kind == "back":
        return tell("versions", "back", n=n, other=event.replaces)
    if event.kind == "reverted":
        return tell("versions", "reverted", n=n, other=proposal.current)
    if event.kind == "comment":
        return tell("reviews", "commented", by=by, n=n)
    if event.kind == "withdrew":
        return tell("reviews", "withdrew", by=by, n=n)
    if event.kind in ("thread", "resolved"):
        thread = next((t for t in proposal.threads if t.id == event.thread), None)
        if thread is None:
            return None
        if event.kind == "thread":
            spot = {"file": thread.file, "line": thread.line, "first": thread.first}
            return tell("reviews", "line", by=by, n=n, **spot)
        return tell("reviews", "resolved", by=by, n=n, file=thread.file)
    if event.kind == "reviewed":
        review = next((r for r in proposal.reviews if r.id == event.review), None)
        if review is None or review.outcome == "approved":  # its signature tells it
            return None
        if review.outcome == "changes":
            return tell("reviews", "requested", by=by, n=n)
        return tell("reviews", "reviewed", by=by, n=n, count=comments_of(review))
    if event.kind == "signed":
        return tell("signatures", "approved" if event.review else "signed", by=by, n=n)
    if event.kind == "agreed":
        return tell("signatures", "agreed", n=n)
    return None


def of_run(plan: PlanRecord, run: RunRecord) -> list[Happening]:
    """Its start, and its end once it has one."""

    def tell(what: str, at: str, kind: str, **more) -> Happening:
        return Happening(
            key=f"run/{run.id}/{what}",
            at=at,
            group="runs",
            kind=kind,
            seen_by="both",
            plan_id=plan.plan_id,
            plan_created=plan.created,
            run=run.number,
            simulated=run.mode == "demo",
            **more,
        )

    told = [
        tell("started", run.created, "started", by=run.by, n=run.plan.n, period=run.scope.period)
    ]
    if run.finished is None or run.status == "running":
        return told
    if run.status == "completed":
        result = run.report.result if run.report else None
        return [*told, tell("ended", run.finished, "finished", count=len(result or {}))]
    stopped = next((s.key for s in run.stages if s.state == "failed"), None)
    kind = "interrupted" if run.status == "interrupted" else "stopped"
    return [*told, tell("ended", run.finished, kind, stage=STAGE_OF.get(stopped or ""))]


def derive(store: Store, runs: Sequence[RunRecord]) -> list[Happening]:
    """Every act the records hold, oldest first. Two are not in them: who chose the data
    source and when, and a plan that was removed."""
    told: list[Happening] = []
    for plan in store.plans()[0]:
        if not plan.versions:  # its connection has not ended
            continue
        told.append(connected(plan))
        for commit in store.commits(plan.plan_id):
            if commit.result == "failed":
                told.append(not_built(plan, commit.sha, commit.seen))
        for proposal in store.proposals(plan.plan_id):
            found = (of_event(plan, proposal, event) for event in proposal.events)
            told += [one for one in found if one is not None]
        for run in runs:
            if run.plan.plan_id == plan.plan_id:
                told += of_run(plan, run)
    return sorted(told, key=lambda one: one.at)
