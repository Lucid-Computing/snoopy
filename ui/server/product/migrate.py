"""A state folder of the first round, moved to this one's format.

The old files are copied first and every step after reads the copy only, so a start that was
cut short is done again from the same bytes and gives the same files. ``format.json`` is
written last: until then the folder is still one of the old format. Signatures, versions,
commits and repositories are never written."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from server.product import activity
from server.product.models import (
    Agreed,
    Check,
    Closed,
    Comment,
    Event,
    Party,
    Person,
    PlanRecord,
    ProposalRecord,
    Repository,
    RequestRecord,
    ReviewPass,
    RunPlan,
    RunRecord,
    RunReport,
    RunScope,
    RunSignatures,
    RunStage,
    ThreadRecord,
    VersionRef,
)
from server.product.store import (
    BACKUP,
    FORMAT,
    SCHEMAS,
    Store,
    from_json,
    json_bytes,
    new_folder,
    to_json,
    write_file,
)

RUN_SCHEMA = "snoopy-run/v2"


@dataclass(frozen=True)
class Report:
    plans: int
    proposals: int
    runs: int
    unreadable: int  # files copied to the backup and left as they are

    @property
    def line(self) -> str:
        def count(n: int, what: str) -> str:
            return f"{n} {what}" if n == 1 else f"{n} {what}s"

        moved = ", ".join(
            (
                count(self.plans, "plan"),
                count(self.proposals, "proposal"),
                count(self.runs, "run"),
            )
        )
        left = f" {count(self.unreadable, 'file')} could not be read." if self.unreadable else ""
        return f"product: state moved to {FORMAT}: {moved}.{left} The old files are in {BACKUP}."


# ---------------------------------------------------------------- the old records


@dataclass(frozen=True)
class OldPlan:  # snoopy-plan/v1
    plan_id: str
    created: str
    created_by: Person
    repository: Repository
    source_id: str | None
    head: str
    failing: str | None
    current: int
    versions: tuple[VersionRef, ...]
    agreed: tuple[Agreed, ...]
    reviews: tuple[int, ...]
    check: Check


@dataclass(frozen=True)
class OldEvent:
    id: str
    at: str
    kind: Literal[
        "version",
        "back",
        "request",
        "comment",
        "thread",
        "resolved",
        "signed",
        "agreed",
        "reverted",
    ]
    by: Person | None
    n: int | None
    replaces: int | None
    commit: str | None
    author: str | None
    thread: str | None
    party: Party | None
    body: str


@dataclass(frozen=True)
class OldThread:
    id: str
    file: str
    line: int
    text: str
    n: int
    open: bool
    comments: tuple[Comment, ...]


@dataclass(frozen=True)
class OldReview:  # snoopy-review/v1
    n: int
    opened: str
    title: str
    description: str
    author: str
    base: int | None
    versions: tuple[int, ...]
    current: int
    closed: Closed | None
    events: tuple[OldEvent, ...]
    threads: tuple[OldThread, ...]


@dataclass(frozen=True)
class OldRun:  # snoopy-run/v1
    id: str
    mode: Literal["demo", "box"]
    status: Literal["running", "completed", "failed", "interrupted"]
    created: str
    finished: str | None
    by: Person
    plan: RunPlan
    signatures: RunSignatures
    scope: RunScope
    stages: tuple[RunStage, ...]
    report: RunReport | None
    box: dict | None
    input: dict | None
    verification: dict | None


OLD_SCHEMAS = {
    OldPlan: "snoopy-plan/v1",
    OldReview: "snoopy-review/v1",
    OldRun: "snoopy-run/v1",
}


def _read(path: Path, cls: Any) -> Any:
    """The old record in this file, or None when it is not a whole one."""
    try:
        value = json.loads(path.read_bytes())
        if value.pop("schema") != OLD_SCHEMAS[cls]:
            return None
        return from_json(cls, value)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


# ---------------------------------------------------------------- one old review


def _versions_of(old: OldReview) -> dict[str, int | None]:
    """The version each event was about. The old records did not say it for a comment: it was
    the version proposed at that moment."""
    found: dict[str, int | None] = {}
    now: int | None = None
    for event in old.events:
        if event.kind in ("version", "back"):
            now = event.n
        found[event.id] = event.n if event.n is not None else now
    return found


def _ended(old: OldReview, at: int) -> dict[str, Any]:
    """What became of the request at this place in the list: the first event after it that
    decides."""
    n = old.events[at].n
    for event in old.events[at + 1 :]:
        after = {"ended_at": event.at}
        if event.kind == "signed" and event.party == "auditor" and event.n == n:
            return after | {"state": "withdrawn", "ended_by": event.by, "ended_how": "signed"}
        if event.kind in ("version", "back") and event.n != n:
            return after | {"state": "answered", "answered_by": event.n, "ended_how": "version"}
        if event.kind == "request" and event.n == n:
            return after | {"state": "ended", "ended_how": "newer_request"}
        if event.kind == "reverted":
            return after | {"state": "ended", "ended_how": "reverted"}
    return {"state": "open"}


def proposal_from(old: OldReview) -> ProposalRecord:
    """The same thing said in the new records. ValueError when a request names no one."""
    about = _versions_of(old)
    events, reviews, requests = [], [], []
    for at, event in enumerate(old.events):
        same = {
            "id": event.id,
            "at": event.at,
            "by": event.by,
            "n": about[event.id],
        }
        if event.kind != "request":
            events.append(
                Event(
                    **same,
                    kind=event.kind,
                    replaces=event.replaces,
                    commit=event.commit,
                    author=event.author,
                    thread=event.thread,
                    party=event.party,
                    body=event.body,
                )
            )
            continue
        if event.by is None or event.n is None:
            raise ValueError("a request without its author or its version")
        number = len(reviews) + 1
        events.append(Event(**same, kind="reviewed", review=f"r{number}"))
        reviews.append(
            ReviewPass(
                id=f"r{number}",
                n=event.n,
                by=event.by,
                started=event.at,
                finished=event.at,
                outcome="changes",
                body=event.body,
                threads=(),
                token="",
                old=True,
            )
        )
        requests.append(
            RequestRecord(
                id=f"q{number}",
                n=event.n,
                review=f"r{number}",
                by=event.by,
                at=event.at,
                **_ended(old, at),
            )
        )
    return ProposalRecord(
        n=old.n,
        opened=old.opened,
        title=old.title,
        description=old.description,
        author=old.author,
        base=old.base,
        versions=old.versions,
        current=old.current,
        closed=old.closed,
        events=tuple(events),
        threads=tuple(
            ThreadRecord(t.id, t.file, t.line, t.text, t.n, t.open, t.comments) for t in old.threads
        ),
        reviews=tuple(reviews),
        requests=tuple(requests),
    )


# ---------------------------------------------------------------- the folder


def _old_files(root: Path) -> list[Path]:
    """What the backup holds, by its path in the folder. A name that starts with a dot is what
    a crash left."""
    found = [
        *root.glob("plans/*/plan.json"),
        *root.glob("plans/*/reviews/*.json"),
        *root.glob("runs/*/run.json"),
    ]
    names = [path.relative_to(root) for path in found if path.is_file()]
    return sorted(name for name in names if not any(part[0] == "." for part in name.parts))


def _went_on(root: Path) -> bool:
    """Whether an old server wrote here after the backup was made: somebody put the old files
    back by hand. Reading that backup again would lose what was done since."""
    old = set(OLD_SCHEMAS.values())

    def is_old(path: Path) -> bool:
        try:
            return json.loads(path.read_bytes()).get("schema") in old
        except (OSError, ValueError, AttributeError, RecursionError):
            return False

    live = [name for name in _old_files(root) if is_old(root / name)]
    return any(
        not (root / BACKUP / name).is_file()
        or (root / BACKUP / name).read_bytes() != (root / name).read_bytes()
        for name in live
    )


def _back_up(root: Path) -> None:
    if (root / BACKUP).exists():
        if not _went_on(root):
            return
        number = 1
        while (root / f"{BACKUP}-before-{number}").exists():
            number += 1
        (root / BACKUP).rename(root / f"{BACKUP}-before-{number}")
    with new_folder(root / BACKUP) as folder:
        for name in (Path("format.json"), *_old_files(root)):
            target = folder / name
            for parent in reversed(target.relative_to(folder).parents):
                (folder / parent).mkdir(exist_ok=True, mode=0o700)
            write_file(target, (root / name).read_bytes())


def _write(path: Path, schema: str, record: Any, indent: int = 1) -> None:
    value = {"schema": schema, **to_json(record)}
    # A run's file is written as runs.py writes it, so that the first save changes nothing.
    data = (
        json_bytes(value)
        if indent == 1
        else (json.dumps(value, indent=indent, ensure_ascii=False) + "\n").encode()
    )
    path.parent.mkdir(exist_ok=True, mode=0o700)
    write_file(path, data)


def migrate(root: Path) -> Report:
    """Move the folder, whose lock the caller holds. It ends whatever a file holds: one that
    cannot be read stays as it is, unreadable for this server too."""
    _back_up(root)
    old, files = root / BACKUP, _old_files(root / BACKUP)
    unreadable = 0

    by_plan: dict[str, list[OldRun]] = {}
    for name in (f for f in files if f.name == "run.json"):
        run = _read(old / name, OldRun)
        if run is None or run.id != name.parent.name:
            unreadable += 1
        else:
            by_plan.setdefault(run.plan.plan_id, []).append(run)
    runs, last = [], {}
    for plan_id, found in by_plan.items():
        found.sort(key=lambda run: (run.created, run.id))
        for number, run in enumerate(found, 1):
            values = {name: getattr(run, name) for name in run.__dataclass_fields__}
            runs.append(RunRecord(number=number, **values))
            last[plan_id] = number
            _write(root / "runs" / run.id / "run.json", RUN_SCHEMA, runs[-1], indent=2)

    moved = 0
    for name in (f for f in files if f.parent.name == "reviews"):
        target = root / name.parent.parent / "proposals" / name.name
        review = _read(old / name, OldReview)
        try:
            proposal = proposal_from(review) if review is not None else None
        except ValueError:
            proposal = None
        if proposal is None:
            unreadable += 1
            target.parent.mkdir(exist_ok=True, mode=0o700)
            write_file(target, (old / name).read_bytes())
            continue
        moved += 1
        _write(target, SCHEMAS[ProposalRecord], proposal)

    plans = 0
    for name in (f for f in files if f.name == "plan.json"):
        plan = _read(old / name, OldPlan)
        if plan is None:
            unreadable += 1
            continue
        plans += 1
        (root / name.parent / "proposals").mkdir(exist_ok=True, mode=0o700)
        _write(
            root / name,
            SCHEMAS[PlanRecord],
            PlanRecord(
                plan_id=plan.plan_id,
                created=plan.created,
                created_by=plan.created_by,
                repository=plan.repository,
                source_id=plan.source_id,
                head=plan.head,
                failing=plan.failing,
                current=plan.current,
                versions=plan.versions,
                agreed=plan.agreed,
                proposals=plan.reviews,
                last_run=last.get(plan.plan_id, 0),
                check=plan.check,
            ),
        )

    told = activity.derive(Store(root, lambda: datetime.now(UTC)), runs)
    lines = "".join(json.dumps(to_json(one), ensure_ascii=False) + "\n" for one in told)
    write_file(root / "activity.jsonl", lines.encode())
    write_file(root / "format.json", json_bytes({"format": FORMAT}))
    for folder in root.glob("plans/*/reviews"):
        shutil.rmtree(folder, ignore_errors=True)
    return Report(plans, moved, len(runs), unreadable)
