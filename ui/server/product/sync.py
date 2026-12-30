"""Connecting a repository and looking for new commits: one path for the button, the polling
thread and the webhook."""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from server.product import gitrepo, review
from server.product.build import SOURCE, Built, Failed, build_commit
from server.product.config import Config
from server.product.gitrepo import CommitInfo, GitError, GitTree
from server.product.models import (
    Check,
    CommitRecord,
    Person,
    PlanRecord,
    ProposalRecord,
    Reason,
    Repository,
)
from server.product.store import Refused, Store, Taken, stamp

log = logging.getLogger("snoopy.sync")

MAX_JOBS = 4  # running at once, one a person
KEPT_JOBS = 100  # in memory, the finished ones included
MAX_CHANGED = 20  # paths kept of a commit's changes
MAX_WAIT_SECONDS = 900  # between two checks of a repository that fails
TICK_SECONDS = 1.0
STAGES = ("reach", "find", "build", "box")
JOB_ID = re.compile(r"([0-9a-f]{8})-[0-9a-f]{16}")


@dataclass(frozen=True)
class Outcome:
    kind: Literal["none", "version", "same", "failed", "reverted", "busy", "unreachable"]
    commit: str | None
    version: int | None
    changed: tuple[str, ...]
    error: str | None  # a GitError code, "too_many_versions", or "failed": Snoopy broke


@dataclass(frozen=True)
class JobStage:
    """``info`` holds what the stage's line names. reach: ``shown``. find: ``commit``. build:
    ``bytes`` and ``files`` (step files). box: ``steps``."""

    key: Literal["reach", "find", "build", "box"]
    state: Literal["waiting", "running", "done", "failed"]
    info: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Job:
    """A connection being checked, in memory. ``error`` is a GitError code or one of:
    ``no_plan`` (info: folder, branch and, when one is found elsewhere, found, "/" for the
    root), ``build`` and ``box`` (then ``reasons``), ``error`` (the build did not end),
    ``internal_error``, ``taken`` (info: plan_id), ``restarted``."""

    id: str
    by: Person
    url: str  # as typed; blank when it held a token
    branch: str
    folder: str
    stages: tuple[JobStage, ...]
    error: str | None = None
    info: dict[str, str] = field(default_factory=dict)
    reasons: tuple[Reason, ...] = ()
    plan_id: str | None = None  # set when connected


class Sync:
    def __init__(
        self,
        store: Store,
        config: Config,
        trust: Callable[[], dict],
        heal: Callable[[str], object] = lambda plan_id: None,
    ) -> None:
        """``heal`` is ``Signing.heal``: it runs before a commit is written down."""
        self.store, self.config, self.trust, self.heal = store, config, trust, heal
        self._mark = os.urandom(4).hex()  # begins the ids of this process's jobs
        self._guard = threading.Lock()  # for the three below
        self._jobs: dict[str, Job] = {}
        self._workers: dict[str, threading.Thread] = {}
        self._wanted: set[str] = set()  # plans a webhook named, not looked at since
        self._held: dict[str, datetime] = {}  # the poller's own: plans whose check broke
        self._stop = threading.Event()
        self._poller: threading.Thread | None = None

    # ------------------------------------------------ connecting

    def connect(self, person: Person, url: str, branch: str, folder: str) -> str:
        """Starts a job and gives its id. GitError for a field that cannot be used, before
        anything runs. Refused("busy") when the person has a job running, or four run. The
        host's name is looked up by the job: a slow name server never holds a request."""
        gitrepo.clean_url(url, self.config)
        branch, folder = gitrepo.clean_branch(branch), gitrepo.clean_folder(folder)
        job = Job(
            id=f"{self._mark}-{os.urandom(8).hex()}",
            by=person,
            url=url.strip(),
            branch=branch,
            folder=folder,
            stages=tuple(JobStage(key, "waiting") for key in STAGES),
        )
        worker = threading.Thread(target=self._connect, args=(job,), daemon=True)
        with self._guard:
            running = [self._jobs[job_id].by for job_id in self._workers]
            if len(running) >= MAX_JOBS or any(_same(person, by) for by in running):
                raise Refused("busy")
            finished = [job_id for job_id in self._jobs if job_id not in self._workers]
            for job_id in finished[: max(0, len(self._jobs) + 1 - KEPT_JOBS)]:
                del self._jobs[job_id]
            self._jobs[job.id], self._workers[job.id] = job, worker
        worker.start()
        return job.id

    def job(self, job_id: str, person: Person) -> Job | None:
        """None: unknown, or another person's. An id made before the last start gives a job
        with the error ``restarted``: ids begin with a mark of the process that made them."""
        made = JOB_ID.fullmatch(job_id)
        if made is None:
            return None
        if made[1] != self._mark:
            waiting = tuple(JobStage(key, "waiting") for key in STAGES)
            return Job(job_id, person, "", "", "", waiting, error="restarted")
        with self._guard:
            job = self._jobs.get(job_id)
        return job if job is not None and _same(job.by, person) else None

    def wait(self, job_id: str, seconds: float = 60) -> None:
        """Until the job has ended. For tests and scripts: a page asks again instead."""
        with self._guard:
            worker = self._workers.get(job_id)
        if worker is not None:
            worker.join(seconds)

    def _change(self, job_id: str, **what: Any) -> None:
        with self._guard:
            self._jobs[job_id] = replace(self._jobs[job_id], **what)

    def _stage(self, job_id: str, key: str, state: str, **info: str) -> None:
        with self._guard:
            job = self._jobs[job_id]
            stages = tuple(
                JobStage(stage.key, state, info) if stage.key == key else stage  # type: ignore[arg-type]
                for stage in job.stages
            )
            self._jobs[job_id] = replace(job, stages=stages)

    def _connect(self, job: Job) -> None:
        """The four stages. An error leaves nothing on disk."""
        folder = self.store.root / "connect" / job.id
        failed: dict[str, Any] | None = None
        try:
            self._change(job.id, plan_id=self._connected(job))
        except _Stopped as stopped:
            failed = {"error": stopped.error, "info": stopped.info, "reasons": stopped.reasons}
        except GitError as error:
            failed = {"error": error.code, "info": error.info}
        except Exception as error:  # the job must end, whatever happened
            log.error("connecting a repository stopped: %s", type(error).__name__)
            failed = {"error": "internal_error"}
        finally:
            shutil.rmtree(folder, ignore_errors=True)
            if failed is not None:
                with self._guard:
                    now = self._jobs[job.id]
                    stages = tuple(
                        replace(stage, state="failed") if stage.state == "running" else stage
                        for stage in now.stages
                    )
                    self._jobs[job.id] = replace(now, stages=stages, **failed)
            with self._guard:
                self._workers.pop(job.id, None)

    def _connected(self, job: Job) -> str:
        """The id of the new plan. A stage that raises stays ``running`` until ``_connect``
        marks it failed."""
        repo = self.store.root / "connect" / job.id / "repo.git"

        self._stage(job.id, "reach", "running")
        remote = gitrepo.parse_url(job.url, self.config)
        found = gitrepo.heads(remote, repo, self.config)
        self._stage(job.id, "reach", "done", shown=remote.shown)

        self._stage(job.id, "find", "running")
        if job.branch not in found:
            raise gitrepo.no_branch(job.branch, found)
        info = gitrepo.fetch(remote, job.branch, repo, self.config)
        tree = GitTree(repo, info.sha, job.folder)
        if tree.entry(SOURCE) is None:
            elsewhere = tree.plan_folders()
            raise _Stopped(
                "no_plan",
                {"folder": job.folder, "branch": job.branch}
                | ({"found": elsewhere[0] or "/"} if elsewhere else {}),
            )
        self._stage(job.id, "find", "done", commit=info.sha)

        self._stage(job.id, "build", "running")
        result = build_commit(repo, info.sha, job.folder, self.trust(), None)
        if isinstance(result, Failed) and result.stage != "box":
            raise _Stopped(result.stage, {}, result.reasons)
        size = len(result.raw) if isinstance(result, Built) else result.size
        files = len(result.files) - 1 if isinstance(result, Built) else result.step_files
        self._stage(job.id, "build", "done", bytes=str(size), files=str(files))

        self._stage(job.id, "box", "running")
        if isinstance(result, Failed):
            raise _Stopped("box", {}, result.reasons)
        self._create(job, remote, repo, info, result)
        self._stage(job.id, "box", "done", steps=str(result.step_count))
        return result.plan_id

    def _create(
        self, job: Job, remote: gitrepo.Remote, repo: Any, info: CommitInfo, built: Built
    ) -> None:
        """The plan, then its first version by the way of every later one. The plan starts
        with no version and no head, so a check after a crash in between completes it."""
        plan_id, now = built.plan_id, self.config.now()
        plan = PlanRecord(
            plan_id=plan_id,
            created=stamp(now),
            created_by=job.by,
            repository=Repository(remote.url, remote.shown, job.branch, job.folder),
            source_id=None,
            head="",
            failing=None,
            current=0,
            versions=(),
            agreed=(),
            proposals=(),
            last_run=0,
            check=Check(next=self._next(now, 0)),
        )
        created = False
        try:
            with self.store.git_lock(plan_id), self.store.lock(plan_id):
                self.store.create_plan(plan, repo)
                created = True
                self._record(plan_id, info, built, [])
        except Taken:
            same = plan_id.casefold()
            known = [p.plan_id for p in self.store.plans()[0] if p.plan_id.casefold() == same]
            raise _Stopped("taken", {"plan_id": known[0] if known else plan_id}) from None
        except Exception:
            if created:
                self.store.remove_plan(plan_id, job.by, wait=True)
            raise

    # ------------------------------------------------ looking for new commits

    def check(self, plan_id: str) -> Outcome:
        """Look at the branch now, and build its newest commit when it is a new one. It never
        waits for another check of the same plan: ``busy``. What fails is written in the
        plan's ``check`` and answered as ``unreachable``: only a state folder that cannot be
        written raises."""
        return self._check(plan_id, wait=False)

    def _check(self, plan_id: str, wait: bool) -> Outcome:
        if self.store.plan(plan_id) is None:
            self._looked(plan_id)
            return NOTHING
        with self.store.git_lock(plan_id, wait) as held:
            if not held:
                return replace(NOTHING, kind="busy")
            self._looked(plan_id)  # a webhook from here on asks for another check
            plan = self.store.plan(plan_id)
            if plan is None:
                return NOTHING
            try:
                return self._check_now(plan)
            except (GitError, Refused) as error:  # Refused: a plan with too many versions
                code = error.code
            except Exception as error:
                log.error("the check of %s stopped: %s", plan_id, type(error).__name__)
                code = "failed"
            with self.store.lock(plan_id):
                plan = self.store.plan(plan_id)
                if plan is not None:
                    self.store.save_plan(replace(plan, check=self._bad(plan.check, code)))
            return Outcome("unreachable", None, None, (), code)

    def _check_now(self, plan: PlanRecord) -> Outcome:
        repo, where = self.store.repo(plan.plan_id), plan.repository
        remote = gitrepo.parse_url(where.url, self.config)
        found = gitrepo.heads(remote, repo, self.config)
        if where.branch not in found:
            raise gitrepo.no_branch(where.branch, found)
        last = self.store.commit(plan.plan_id, plan.head)
        again = last is not None and last.result == "error"
        if found[where.branch] == plan.head and not again:
            return self._nothing_new(plan.plan_id)
        info = gitrepo.fetch(remote, where.branch, repo, self.config)
        if info.sha == plan.head:  # the branch moved back between the two commands
            if not again:
                return self._nothing_new(plan.plan_id)
            changed = [*last.changed, *[""] * last.changed_more]
        else:
            prefix = f"{where.folder}/" if where.folder else ""
            names = gitrepo.changed_files(repo, plan.head, info.sha)
            changed = [n.removeprefix(prefix) for n in names if n.startswith(prefix)]
        built = build_commit(repo, info.sha, where.folder, self.trust(), plan.plan_id)
        return self._record(plan.plan_id, info, built, changed)

    def _nothing_new(self, plan_id: str) -> Outcome:
        with self.store.lock(plan_id):
            plan = self.store.plan(plan_id)
            if plan is None:
                return NOTHING
            self.store.save_plan(replace(plan, check=self._good()))
        return replace(NOTHING, commit=plan.head)

    def _record(
        self, plan_id: str, info: CommitInfo, built: Built | Failed, changed: list[str]
    ) -> Outcome:
        """Write what a commit gave: the commit, the version, the proposal, and the plan last, so
        that a crash before the end leaves the commit to be built again."""
        with self.store.lock(plan_id):
            self.heal(plan_id)
            plan = self.store.plan(plan_id)
            if plan is None:  # removed while the commit was built
                return NOTHING
            commit = CommitRecord(
                sha=info.sha,
                seen=stamp(self.config.now()),
                committed=info.committed,
                author=info.author,
                subject=info.subject,
                body=info.body,
                result="same",
                version=None,
                changed=tuple(changed[:MAX_CHANGED]),
                changed_more=len(changed[MAX_CHANGED:]),
                stage=None,
                reasons=(),
            )
            if isinstance(built, Failed):
                return self._record_failed(plan, commit, built)
            opened = self._open_proposal(plan)
            after, proposal = review.apply(plan, opened, built, commit, self.store.signed(plan_id))

            n, new = after.current, len(after.versions) > len(plan.versions)
            self._save_commit(
                plan_id, replace(commit, result="built" if new else "same", version=n)
            )
            if new:
                self.store.add_version(plan_id, n, built, info.sha)
            if proposal is not None and proposal != opened:
                self.store.save_proposal(plan_id, proposal)
            self.store.save_plan(replace(after, check=self._good()))
            if n == plan.current:
                kind = "same"
            else:
                proposed = proposal is not None and proposal.closed is None
                kind = "version" if proposed else "reverted"
            return Outcome(kind, info.sha, n, commit.changed, None)

    def _record_failed(self, plan: PlanRecord, commit: CommitRecord, failed: Failed) -> Outcome:
        broke = failed.stage == "error"  # Snoopy did, not the plan: the next check tries again
        self._save_commit(
            plan.plan_id,
            replace(
                commit,
                result="error" if broke else "failed",
                stage=None if broke else failed.stage,
                reasons=failed.reasons,
            ),
        )
        check = self._bad(plan.check, "failed", reached=True) if broke else self._good()
        self.store.save_plan(replace(plan, head=commit.sha, failing=commit.sha, check=check))
        return Outcome("failed", commit.sha, None, commit.changed, "failed" if broke else None)

    def _save_commit(self, plan_id: str, commit: CommitRecord) -> None:
        """A commit that comes back to the branch keeps the record of the version it made, and
        one that is tried again keeps the time it was first seen."""
        before = self.store.commit(plan_id, commit.sha)
        if before is not None and before.result == "built" and commit.result == "same":
            return
        if before is not None and before.result == "error":
            commit = replace(commit, seen=before.seen)
        self.store.save_commit(plan_id, commit)

    def _open_proposal(self, plan: PlanRecord) -> ProposalRecord | None:
        last = self.store.proposal(plan.plan_id, plan.proposals[-1]) if plan.proposals else None
        return last if last is not None and last.closed is None else None

    # ------------------------------------------------ when to look again

    def _next(self, now: datetime, failures: int) -> str | None:
        """The time of the next check, later and later while a repository fails."""
        if not self.config.poll_seconds:
            return None
        wait = min(self.config.poll_seconds * 2 ** min(failures, 16), MAX_WAIT_SECONDS)
        # A server told to look once an hour does not look more often because it failed.
        return stamp(now + timedelta(seconds=max(wait, self.config.poll_seconds)))

    def _good(self) -> Check:
        now = self.config.now()
        return Check(at=stamp(now), ok=True, reached=stamp(now), next=self._next(now, 0))

    def _bad(self, before: Check, code: str, reached: bool = False) -> Check:
        now, failures = self.config.now(), before.failures + 1
        return Check(
            at=stamp(now),
            ok=False,
            error=code,
            reached=stamp(now) if reached else before.reached,
            failures=failures,
            next=self._next(now, failures),
        )

    def look(self, plan_id: str) -> None:
        """A webhook called: check soon, without waiting for it. Any number of calls before
        the check begins ask for one check."""
        with self._guard:
            if plan_id in self._wanted:
                return
            self._wanted.add(plan_id)
        if not self.config.poll_seconds:  # there is no poller to see it
            threading.Thread(target=self._look_now, args=(plan_id,), daemon=True).start()

    def _look_now(self, plan_id: str) -> None:
        try:
            self._check(plan_id, wait=True)
        except Exception as error:
            self._looked(plan_id)
            log.error("the check of %s broke: %s", plan_id, type(error).__name__)

    def _looked(self, plan_id: str) -> None:
        with self._guard:
            self._wanted.discard(plan_id)

    def start(self) -> None:
        """The polling thread. None with ``poll_seconds`` 0."""
        if not self.config.poll_seconds or self._poller is not None:
            return
        self._stop.clear()
        self._poller = threading.Thread(target=self._poll, name="snoopy-poll", daemon=True)
        self._poller.start()

    def stop(self) -> None:
        """No check begins after this. One that runs is given 5 s, then left to the end of the
        process."""
        self._stop.set()
        if self._poller is not None:
            self._poller.join(5)
            self._poller = None

    def _poll(self) -> None:
        while not self._stop.wait(TICK_SECONDS):
            try:
                self._round()
            except Exception as error:  # the state folder cannot be listed, for a moment
                log.error("polling: %s", type(error).__name__)

    def _round(self) -> None:
        """One look at every plan: check those whose time has come, one after the other."""
        for plan in self.store.plans()[0]:
            if self._stop.is_set():
                return
            if not self._is_due(plan):
                continue
            try:
                self._check(plan.plan_id, wait=False)
                self._held.pop(plan.plan_id, None)
            except Exception as error:  # the plan's record could not even be written
                self._looked(plan.plan_id)
                until = self.config.now() + timedelta(seconds=MAX_WAIT_SECONDS)
                self._held[plan.plan_id] = until
                log.error("the check of %s broke: %s", plan.plan_id, type(error).__name__)

    def _is_due(self, plan: PlanRecord) -> bool:
        now, held = self.config.now(), self._held.get(plan.plan_id)
        if held is not None and now < held:
            return False
        with self._guard:
            if plan.plan_id in self._wanted:
                return True
        return plan.check.next is None or datetime.fromisoformat(plan.check.next) <= now


class _Stopped(Exception):
    """A connection that ends on something else than a GitError."""

    def __init__(self, error: str, info: dict[str, str], reasons: tuple[Reason, ...] = ()) -> None:
        super().__init__(error)
        self.error, self.info, self.reasons = error, info, reasons


NOTHING = Outcome("none", None, None, (), None)


def _same(one: Person, other: Person) -> bool:
    return (one.party, one.username) == (other.party, other.username)
