"""The state folder: records, version folders, locks and atomic writes.

Every change is read, check, write inside ``with store.lock(plan_id)``. Git and the build run
outside the lock. Nothing here touches the disk before ``open``: a missing folder reads as
empty. The three errors below are shared by review.py, signing.py and runs.py."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import threading
import time
import types
import typing
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import fields, is_dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aiab.baked.bundle import PARTIES, PLAN_FILE, file_digest

from server.product import activity
from server.product.models import (
    CommitRecord,
    Party,
    PendingReview,
    Person,
    PlanRecord,
    ProposalRecord,
    SourceFile,
    VersionRecord,
)

if TYPE_CHECKING:
    from server.product.build import Built
    from server.product.migrate import Report


class Refused(Exception):
    """An act that the state does not allow. ``code`` is a word words.py knows."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Taken(Exception):
    """``create_plan``: a plan with this id is connected already."""


class Damaged(Exception):
    """What is stored for a version no longer gives its digest, or a record that cannot be
    read would be overwritten."""


FORMAT = "snoopy-state/v2"
OLD_FORMAT = "snoopy-state/v1"  # migrate.py moves it
BACKUP = "backup-v1"  # the files of a moved folder, as they were
PLAN_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
COMMIT_ID = re.compile(r"[0-9a-f]{7,64}")


def stamp(when: datetime) -> str:
    """The one form of a stored time: 2026-12-29T10:12:00Z."""
    return f"{when.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"


# ---------------------------------------------------------------- records and JSON


def to_json(record: Any) -> Any:
    """A record of models.py as plain JSON values. The caller adds ``schema``. A field that was
    added after the format was fixed (``metadata={"added": True}``) is written only when it holds
    something, so that a record without it stays the file it was."""
    if is_dataclass(record):
        held = {f: getattr(record, f.name) for f in fields(record)}
        return {
            f.name: to_json(value)
            for f, value in held.items()
            if value is not None or not f.metadata.get("added")
        }
    if isinstance(record, dict):
        return {key: to_json(value) for key, value in record.items()}
    if isinstance(record, list | tuple):
        return [to_json(value) for value in record]
    return record


def from_json(cls: Any, value: Any) -> Any:
    """The record of class ``cls`` in ``value``. ValueError for a key too many, a key too few
    or a value of another type, so that a damaged file never becomes half a record. A field
    added after the format was fixed may be missing: it has its default."""
    origin, args = typing.get_origin(cls), typing.get_args(cls)
    if is_dataclass(cls):
        hints = typing.get_type_hints(cls)
        needed = {f.name for f in fields(cls) if not f.metadata.get("added")}
        if not isinstance(value, dict) or not needed <= set(value) <= set(hints):
            raise ValueError(f"not a {cls.__name__}")
        given = {name: hint for name, hint in hints.items() if name in value}
        return cls(**{name: from_json(hint, value[name]) for name, hint in given.items()})
    if origin is typing.Union or origin is types.UnionType:
        if value is None and type(None) in args:
            return None
        (only,) = [arg for arg in args if arg is not type(None)]
        return from_json(only, value)
    if origin is typing.Literal:
        if not any(value == arg and type(value) is type(arg) for arg in args):
            raise ValueError(f"not one of {args}")
        return value
    if origin is tuple:
        if not isinstance(value, list):
            raise ValueError("not a list")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(from_json(args[0], item) for item in value)
        if len(value) != len(args):
            raise ValueError("a list of another length")
        return tuple(from_json(arg, item) for arg, item in zip(args, value, strict=True))
    if origin is dict:
        if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
            raise ValueError("not an object")
        return {key: from_json(args[1], item) for key, item in value.items()}
    if type(value) is not cls:  # bool is not int here
        raise ValueError(f"not a {getattr(cls, '__name__', cls)}")
    return value


# ---------------------------------------------------------------- atomic writes


def write_file(path: Path, data: bytes) -> None:
    """Write ``path`` whole or not at all, mode 0600. The temporary name starts with ``.tmp-``,
    which readers skip and ``Store.recover`` removes."""
    temporary = path.with_name(f".tmp-{os.urandom(6).hex()}")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def new_folder(path: Path) -> Iterator[Path]:
    """A folder that appears at ``path`` complete, or not at all: write into the folder
    given. FileExistsError when ``path`` is there already. Mode 0700."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(f".tmp-{os.urandom(6).hex()}")
    temporary.mkdir(mode=0o700)
    try:
        yield temporary
        if path.exists():
            raise FileExistsError(path)
        os.rename(temporary, path)
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


# ---------------------------------------------------------------- record files

SCHEMAS = {
    PlanRecord: "snoopy-plan/v2",
    CommitRecord: "snoopy-commit/v1",
    VersionRecord: "snoopy-version/v1",
    ProposalRecord: "snoopy-proposal/v1",
    PendingReview: "snoopy-pending/v1",
}


def json_bytes(value: Any) -> bytes:
    """The form of every JSON file here: indented, ASCII, one line feed at the end."""
    return (json.dumps(value, indent=1) + "\n").encode()


def _load(path: Path) -> Any:
    """The JSON value in a file, or None when there is none that can be read."""
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        return None


def _read(path: Path, cls: type) -> Any:
    """The record in this file. None: no file, another schema, or not a whole record."""
    value = _load(path)
    if not isinstance(value, dict) or value.pop("schema", None) != SCHEMAS[cls]:
        return None
    try:
        return from_json(cls, value)
    except (ValueError, RecursionError):
        return None


def _save(path: Path, record: Any) -> None:
    """Damaged when the file there cannot be read: it may hold what a newer server wrote."""
    if path.exists() and _read(path, type(record)) is None:
        raise Damaged(f"{path.name} cannot be read and is left as it is")
    write_file(path, json_bytes({"schema": SCHEMAS[type(record)], **to_json(record)}))


def _numbers(folder: Path) -> list[int]:
    """The numbered entries of versions/, in order."""
    try:
        names = [path.name.removesuffix(".json") for path in folder.iterdir()]
    except FileNotFoundError:
        return []
    return sorted(int(name) for name in names if name.isascii() and name.isdigit())


def _sha256(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def who(person: Person) -> str:
    """The folder of a person's reviews in progress: a username is not a safe file name."""
    return hashlib.sha256(f"{person.party}:{person.username}".encode()).hexdigest()[:32]


# ---------------------------------------------------------------- the store


class Store:
    """A getter gives None for what is missing and for what cannot be read. A record that
    cannot be read is never overwritten: saving over it raises Damaged."""

    root: Path
    now: Callable[[], datetime]

    def __init__(self, root: Path, now: Callable[[], datetime]) -> None:
        self.root, self.now = root, now
        self._guard = threading.Lock()  # for the two dictionaries below
        self._locks: dict[str, threading.RLock] = {}
        self._git_locks: dict[str, threading.Lock] = {}
        self._connecting = threading.Lock()  # one new plan at a time
        self._server: int | None = None  # the open server.lock
        self._run_ids: dict[tuple[str, int], str] | None = None  # plan and number to id
        self.activity = activity.Activity(root / "activity.jsonl")
        self.moved: Report | None = None  # what ``open`` moved from the format before

    # ------------------------------------------------ the server's hold on the folder

    def open(self, wait: float = 5.0) -> bool:
        """At start: make the folder, take ``server.lock``, move a folder of the format before
        this one, then ``recover``. False when another server still holds the lock after
        ``wait`` seconds. ValueError when the folder holds a state of another format."""
        if self._server is not None:
            return True
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.root / "server.lock", os.O_RDWR | os.O_CREAT, 0o600)
        until = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= until:
                    os.close(fd)
                    return False
                time.sleep(0.1)
        try:
            self._check_format()
            self.recover()
            self.activity.open()
            with self._guard:
                self._run_ids = self._read_run_ids()
        except BaseException:
            os.close(fd)
            raise
        self._server = fd
        return True

    def close(self) -> None:
        """Let ``server.lock`` go."""
        if self._server is not None:
            os.close(self._server)  # and the lock with it
            self._server = None

    def _check_format(self) -> None:
        path = self.root / "format.json"
        if not path.exists():
            write_file(path, json_bytes({"format": FORMAT}))
        elif _load(path) == {"format": OLD_FORMAT}:
            from server.product.migrate import migrate  # it imports this module

            self.moved = migrate(self.root)
        elif _load(path) != {"format": FORMAT}:
            raise ValueError(f"{path} is not the state of this version of Snoopy ({FORMAT})")

    def recover(self) -> None:
        """Remove what a crash left: names that start with ``.tmp-``, ``connect/``, a plan whose
        record never got its first version, a review in progress that was published, and the
        old reviews of a folder that was moved."""
        shutil.rmtree(self.root / "connect", ignore_errors=True)
        for folder, folders, files in os.walk(self.root):
            for name in [name for name in folders if name.startswith(".tmp-")]:
                shutil.rmtree(Path(folder, name), ignore_errors=True)
            for name in files:
                if name.startswith(".tmp-"):
                    Path(folder, name).unlink(missing_ok=True)
            folders[:] = [n for n in folders if not n.startswith(".tmp-") and n != "repo.git"]
        for folder in self._plan_folders():
            plan = self.plan(folder.name)
            if plan is not None and not plan.versions and not self.signed(plan.plan_id):
                shutil.rmtree(folder, ignore_errors=True)  # its connection was cut short
                continue
            if (self.root / BACKUP).is_dir():
                shutil.rmtree(folder / "reviews", ignore_errors=True)
            if plan is None:
                continue
            published = {review.token for k in self.proposals(plan.plan_id) for review in k.reviews}
            for pending in self.pendings(plan.plan_id):
                if pending.token in published:
                    self.drop_pending(plan.plan_id, pending.n, pending.by)

    # ------------------------------------------------ locks

    @contextmanager
    def _hold(self, plan_id: str) -> Iterator[None]:
        with self._guard:
            lock = self._locks.setdefault(plan_id.casefold(), threading.RLock())
        with lock:
            yield

    def lock(self, plan_id: str) -> AbstractContextManager[None]:
        """Re-entrant, one per plan."""
        return self._hold(plan_id)

    @contextmanager
    def _hold_git(self, plan_id: str, wait: bool) -> Iterator[bool]:
        with self._guard:
            lock = self._git_locks.setdefault(plan_id.casefold(), threading.Lock())
        held = lock.acquire(blocking=wait)
        try:
            yield held
        finally:
            if held:
                lock.release()

    def git_lock(self, plan_id: str, wait: bool = True) -> AbstractContextManager[bool]:
        """One git operation at a time on a plan's repository. With ``wait`` false it gives
        False at once when a check is running. Taken before ``lock``, never inside it. Not
        re-entrant: ``remove_plan`` takes it."""
        return self._hold_git(plan_id, wait)

    # ------------------------------------------------ plans

    def _folder(self, plan_id: str) -> Path:
        if not PLAN_ID.fullmatch(plan_id):
            raise ValueError(f"not a plan id: {plan_id[:40]!r}")
        return self.root / "plans" / plan_id

    def _plan_folders(self) -> list[Path]:
        try:
            found = [p for p in (self.root / "plans").iterdir() if not p.name.startswith(".")]
        except FileNotFoundError:
            return []
        return sorted((p for p in found if p.is_dir()), key=lambda p: p.name.casefold())

    def plans(self) -> tuple[list[PlanRecord], int]:
        """The readable ones, and the count of unreadable ones."""
        found = [self.plan(folder.name) for folder in self._plan_folders()]
        readable = [plan for plan in found if plan is not None]
        return readable, len(found) - len(readable)

    def plan(self, plan_id: str) -> PlanRecord | None:
        if not PLAN_ID.fullmatch(plan_id):
            return None
        plan = _read(self._folder(plan_id) / "plan.json", PlanRecord)
        # A folder's name has no case on a Mac: Example would open example.
        return plan if plan is not None and plan.plan_id == plan_id else None

    def save_plan(self, plan: PlanRecord) -> None:
        """FileNotFoundError when the plan was removed in the meantime."""
        _save(self._folder(plan.plan_id) / "plan.json", plan)

    def create_plan(self, plan: PlanRecord, repo: Path) -> None:
        """Moves the bare repository ``repo`` in. Taken when the id is used, in any case."""
        target = self._folder(plan.plan_id)
        with self._connecting:
            if target.name.casefold() in {p.name.casefold() for p in self._plan_folders()}:
                raise Taken(plan.plan_id)
            with new_folder(target) as folder:
                for name in ("commits", "versions", "proposals"):
                    (folder / name).mkdir(mode=0o700)
                _save(folder / "plan.json", plan)
                shutil.move(repo, folder / "repo.git")

    def remove_plan(self, plan_id: str, person: Person, wait: bool = True) -> None:
        """Refused("signed") once a version has a signature. With ``wait`` false, for a
        request, Refused("busy") at once while a check runs: it can last over a minute. A plan
        whose connection did not end leaves no event: it was never there for anyone."""
        folder = self._folder(plan_id)
        with self.git_lock(plan_id, wait) as held, self.lock(plan_id):
            if not held:
                raise Refused("busy")
            plan = self.plan(plan_id)
            if plan is None:
                return
            if self.signed(plan_id):
                raise Refused("signed")
            if plan.versions:
                self.activity.add(activity.removed(plan, person, stamp(self.now())))
            leaving = folder.with_name(f".tmp-{os.urandom(6).hex()}")
            os.rename(folder, leaving)
        shutil.rmtree(leaving, ignore_errors=True)

    def set_source(self, plan_id: str, source_id: str, person: Person) -> None:
        """The data source a plan record names. No page sets it any more: the source is chosen
        when a run starts (Runs.start), and this one is only that choice's default for a plan
        stored before. The same one again changes nothing and is no event. FileNotFoundError
        when the plan was removed in the meantime."""
        with self.lock(plan_id):
            plan = self.plan(plan_id)
            if plan is None:
                raise FileNotFoundError(plan_id)
            if plan.source_id == source_id:
                return
            self.save_plan(replace(plan, source_id=source_id))
            self.activity.add(activity.source_chosen(plan, source_id, person, stamp(self.now())))

    # ------------------------------------------------ the numbers of runs

    def take_run_number(self, plan_id: str) -> int:
        """The next number, saved before it is given: a crash after it leaves a gap and never
        gives one number to two runs."""
        with self.lock(plan_id):
            plan = self.plan(plan_id)
            if plan is None:
                raise FileNotFoundError(plan_id)
            self.save_plan(replace(plan, last_run=plan.last_run + 1))
            return plan.last_run + 1

    def _read_run_ids(self) -> dict[tuple[str, int], str]:
        found = {}
        for path in (self.root / "runs").glob("[0-9]*/run.json"):
            value = _load(path)
            plan = value.get("plan") if isinstance(value, dict) else None
            if isinstance(plan, dict) and isinstance(value.get("number"), int):
                found[str(plan.get("plan_id")), value["number"]] = path.parent.name
        return found

    def know_run(self, plan_id: str, number: int, run_id: str) -> None:
        """``Runs`` calls it for each run it writes."""
        with self._guard:
            if self._run_ids is None:
                self._run_ids = self._read_run_ids()
            self._run_ids[plan_id, number] = run_id

    def run_of(self, plan_id: str, number: int) -> str | None:
        """The id of this run of the plan. It may still be a run that cannot be read."""
        with self._guard:
            if self._run_ids is None:
                self._run_ids = self._read_run_ids()
            return self._run_ids.get((plan_id, number))

    def repo(self, plan_id: str) -> Path:
        """Where the plan's bare repository is."""
        return self._folder(plan_id) / "repo.git"

    # ------------------------------------------------ commits

    def _commit_file(self, plan_id: str, sha: str) -> Path:
        if not COMMIT_ID.fullmatch(sha):
            raise ValueError("not a commit id")
        return self._folder(plan_id) / "commits" / f"{sha}.json"

    def commit(self, plan_id: str, sha: str) -> CommitRecord | None:
        try:
            path = self._commit_file(plan_id, sha)
        except ValueError:
            return None
        return _read(path, CommitRecord)

    def commits(self, plan_id: str) -> list[CommitRecord]:
        """Newest first, by the time Snoopy saw them."""
        found = []
        for path in (self._folder(plan_id) / "commits").glob("[0-9a-f]*.json"):
            commit = _read(path, CommitRecord)
            if commit is not None:
                found.append((commit.seen, path.stat().st_mtime_ns, commit.sha, commit))
        return [entry[-1] for entry in sorted(found, key=lambda e: e[:3], reverse=True)]

    def save_commit(self, plan_id: str, commit: CommitRecord) -> None:
        """A commit that did not build is an event, for the lab. One that Snoopy itself could
        not finish reading is not: it is tried again."""
        _save(self._commit_file(plan_id, commit.sha), commit)
        plan = self.plan(plan_id)
        if plan is not None and commit.result == "failed":
            self.activity.add(activity.not_built(plan, commit.sha, commit.seen))

    # ------------------------------------------------ versions

    def add_version(self, plan_id: str, n: int, built: Built, commit: str) -> VersionRecord:
        """The version's folder, complete or absent. Its time is the one at which the commit
        was seen when the commit is saved already, else now. FileExistsError for a version the
        plan record holds; a folder the record does not know was left by a crash and is
        replaced."""
        plan, seen = self.plan(plan_id), self.commit(plan_id, commit)
        if plan is None:
            raise FileNotFoundError(plan_id)
        target = self.version_dir(plan_id, n)
        if target.exists():
            if any(version.n == n for version in plan.versions):
                raise FileExistsError(target)
            shutil.rmtree(target)
        source = json_bytes([{"path": path, "text": text} for path, text in built.files.items()])
        record = VersionRecord(
            n=n,
            digest=built.digest,
            bytes=len(built.raw),
            commit=commit,
            built=seen.seen if seen else stamp(self.now()),
            source=_sha256(source),
            files=tuple(
                SourceFile(path, len(text.splitlines())) for path, text in built.files.items()
            ),
            steps=dict(built.steps),
            places=dict(built.places),
            sample=built.sample is not None,
        )
        with new_folder(target) as folder:
            (folder / "signatures").mkdir(mode=0o700)
            write_file(folder / PLAN_FILE, built.raw)
            write_file(folder / "source.json", source)
            if built.sample is not None:
                write_file(folder / "sample.json", built.sample)
            _save(folder / "version.json", record)
        return record

    def version(self, plan_id: str, n: int) -> VersionRecord | None:
        return _read(self.version_dir(plan_id, n) / "version.json", VersionRecord)

    def version_dir(self, plan_id: str, n: int) -> Path:
        return self._folder(plan_id) / "versions" / str(int(n))

    def _checked(self, plan_id: str, n: int, name: str) -> tuple[VersionRecord, bytes]:
        version = self.version(plan_id, n)
        if version is None:
            raise Damaged(f"{plan_id}, version {n}: no readable record")
        try:
            return version, (self.version_dir(plan_id, n) / name).read_bytes()
        except OSError:
            raise Damaged(f"{plan_id}, version {n}: {name} cannot be read") from None

    def plan_bytes(self, plan_id: str, n: int) -> bytes:
        """The signed bytes. Damaged when they do not give the version's digest."""
        version, raw = self._checked(plan_id, n, PLAN_FILE)
        if file_digest({PLAN_FILE: raw}) != version.digest:
            raise Damaged(f"{plan_id}, version {n}: {PLAN_FILE} does not give its digest")
        return raw

    def source(self, plan_id: str, n: int) -> dict[str, str]:
        """Path to text, plan.yaml first. Damaged when source.json changed."""
        version, raw = self._checked(plan_id, n, "source.json")
        if _sha256(raw) != version.source:
            raise Damaged(f"{plan_id}, version {n}: source.json changed")
        return {entry["path"]: entry["text"] for entry in json.loads(raw)}

    def sample(self, plan_id: str, n: int) -> bytes | None:
        try:
            return (self.version_dir(plan_id, n) / "sample.json").read_bytes()
        except OSError:
            return None

    def signed(self, plan_id: str) -> frozenset[int]:
        """The versions with a stored signature of either party, whether it verifies or not."""
        numbers = _numbers(self._folder(plan_id) / "versions")
        return frozenset(n for n in numbers if self.signed_by(plan_id, n))

    def signed_by(self, plan_id: str, n: int) -> frozenset[Party]:
        """The parties with a stored signature on this version, whether it verifies or not."""
        folder = self.version_dir(plan_id, n) / "signatures"
        return frozenset(party for party in PARTIES if (folder / f"{party}.sig").exists())

    # ------------------------------------------------ proposals

    def _proposal_file(self, plan_id: str, k: int) -> Path:
        return self._folder(plan_id) / "proposals" / f"{int(k)}.json"

    def proposal(self, plan_id: str, k: int) -> ProposalRecord | None:
        return _read(self._proposal_file(plan_id, k), ProposalRecord)

    def proposals(self, plan_id: str) -> list[ProposalRecord]:
        """The plan's proposals that can be read, oldest first."""
        plan = self.plan(plan_id)
        found = [self.proposal(plan_id, k) for k in plan.proposals] if plan else []
        return [proposal for proposal in found if proposal is not None]

    def save_proposal(self, plan_id: str, proposal: ProposalRecord) -> None:
        """The proposal, then its events that Activity does not hold yet. The first version of
        a plan is also the moment at which the plan is connected."""
        _save(self._proposal_file(plan_id, proposal.n), proposal)
        plan = self.plan(plan_id)
        if plan is None:
            return
        told = [activity.of_event(plan, proposal, event) for event in proposal.events]
        self.activity.add(activity.connected(plan), *(one for one in told if one is not None))

    # ------------------------------------------------ reviews in progress

    def _pending_file(self, plan_id: str, n: int, person: Person) -> Path:
        return self._folder(plan_id) / "pending" / who(person) / f"{int(n)}.json"

    def pending(self, plan_id: str, n: int, person: Person) -> PendingReview | None:
        """This person's own review in progress. Nobody else's is ever given to a page."""
        found = _read(self._pending_file(plan_id, n, person), PendingReview)
        if found is None or found.n != n or who(found.by) != who(person):
            return None
        return found

    def pendings(self, plan_id: str) -> list[PendingReview]:
        """Everybody's, for ``recover`` and ``heal`` only: no page builder may call it."""
        found = []
        for path in sorted((self._folder(plan_id) / "pending").glob("*/[0-9]*.json")):
            pending = _read(path, PendingReview)
            if pending is not None and (who(pending.by), str(pending.n)) == (
                path.parent.name,
                path.stem,
            ):
                found.append(pending)
        return found

    def save_pending(self, plan_id: str, pending: PendingReview) -> None:
        """Inside the plan's lock. FileNotFoundError when the plan was removed."""
        if self.plan(plan_id) is None:
            raise FileNotFoundError(plan_id)
        path = self._pending_file(plan_id, pending.n, pending.by)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        _save(path, pending)

    def drop_pending(self, plan_id: str, n: int, person: Person) -> None:
        self._pending_file(plan_id, n, person).unlink(missing_ok=True)
