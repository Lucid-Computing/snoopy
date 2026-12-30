"""The records of the state folder. One class a JSON object, field names as in the JSON.
Frozen: change one with dataclasses.replace, inside the plan's lock."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Party = Literal["lab", "auditor"]


@dataclass(frozen=True)
class Person:
    party: Party
    username: str
    name: str


@dataclass(frozen=True)
class Repository:
    url: str
    shown: str
    branch: str
    folder: str


@dataclass(frozen=True)
class VersionRef:
    n: int
    digest: str
    commit: str
    built: str


@dataclass(frozen=True)
class Agreed:
    n: int
    at: str


@dataclass(frozen=True)
class Check:
    at: str | None = None
    ok: bool = True
    error: str | None = None  # a GitError code
    reached: str | None = None
    failures: int = 0
    next: str | None = None


@dataclass(frozen=True)
class PlanRecord:  # snoopy-plan/v2
    plan_id: str
    created: str  # with plan_id, names this plan for ever: an id can be used again
    created_by: Person
    repository: Repository
    # Kept from the time the data source was a setting of the plan. A run names its source when
    # it starts (RunScope.source_id); this one is only the default of a plan's first run.
    source_id: str | None
    head: str
    failing: str | None
    current: int
    versions: tuple[VersionRef, ...]
    agreed: tuple[Agreed, ...]  # oldest first; the last one is what runs use
    proposals: tuple[int, ...]  # was reviews
    last_run: int  # the last run number given; 0: none. Never goes down
    check: Check


@dataclass(frozen=True)
class Reason:
    file: str
    line: int | None
    path: str | None
    message: str
    code: str | None
    excerpt_from: int
    excerpt: tuple[str, ...]


@dataclass(frozen=True)
class CommitRecord:
    sha: str
    seen: str
    committed: str
    author: str
    subject: str
    body: str
    result: Literal["built", "same", "failed", "error"]
    version: int | None
    changed: tuple[str, ...]
    changed_more: int
    stage: Literal["build", "box"] | None
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class SourceFile:
    path: str
    lines: int


@dataclass(frozen=True)
class VersionRecord:
    n: int
    digest: str
    bytes: int
    commit: str
    built: str
    source: str  # sha256 of source.json
    files: tuple[SourceFile, ...]
    steps: dict[str, str]
    places: dict[str, tuple[str, int]]
    sample: bool


@dataclass(frozen=True)
class Signature:
    party: Party
    by: Person
    at: str
    digest: str
    signing_key: str
    key: str
    test_keys: bool


@dataclass(frozen=True)
class Event:  # one line of a proposal's history
    id: str  # "e1", next free number in the proposal
    at: str
    kind: Literal[
        "version",  # a version was built: n, replaces, commit, author
        "back",  # the newest commit gave an old version again: n, replaces
        "comment",  # on the version: n, by, body
        "thread",  # a line comment made outside a review: n, by, thread
        "resolved",  # n, by, thread
        "reviewed",  # a review was finished: n, by, review
        "withdrew",  # a request was withdrawn by hand: n, by, request
        "signed",  # n, by, party; review when it was the outcome of one
        "agreed",  # n
        "reverted",  # the proposal ended: n is the agreed version gone back to
    ]
    by: Person | None = None
    n: int | None = None
    replaces: int | None = None
    commit: str | None = None
    author: str | None = None  # as written in git
    thread: str | None = None
    party: Party | None = None
    body: str = ""
    review: str | None = None  # "r1"
    request: str | None = None  # "q1"


@dataclass(frozen=True)
class Comment:
    id: str
    at: str
    by: Person
    body: str


@dataclass(frozen=True)
class ThreadRecord:
    id: str  # "t1", next free number in the plan (not only in the proposal)
    file: str
    line: int  # as version n has it
    text: str  # that line
    n: int  # the version it was written on
    open: bool
    comments: tuple[Comment, ...]
    review: str | None = None  # the review that published it
    # The first line of a range that ends at ``line``. None: that line alone. Added after the
    # format: a file without it is whole, and it is written only when there is one.
    first: int | None = field(default=None, metadata={"added": True})


@dataclass(frozen=True)
class Closed:
    at: str
    why: Literal["agreed", "reverted"]
    n: int


@dataclass(frozen=True)
class ReviewPass:  # one finished review
    id: str  # "r1", next free number in the proposal
    n: int  # the version reviewed
    by: Person
    started: str
    finished: str
    outcome: Literal["comment", "changes", "approved"]
    body: str  # the overall comment, may be ""
    threads: tuple[str, ...]  # its line comments
    token: str  # of the pending review it came from; "" when old
    old: bool = False  # made from a request of the first round


@dataclass(frozen=True)
class RequestRecord:  # a request for changes
    id: str  # "q1"
    n: int
    review: str  # the ReviewPass that made it; its text is that body
    by: Person
    at: str
    state: Literal["open", "withdrawn", "answered", "ended"]
    ended_at: str | None = None
    ended_by: Person | None = None  # withdrawn: who withdrew, or who signed afterwards
    ended_how: Literal["", "withdrew", "signed", "version", "reverted", "newer_request"] = ""
    answered_by: int | None = None  # state answered: the version


@dataclass(frozen=True)
class ProposalRecord:  # snoopy-proposal/v1
    n: int  # k
    opened: str
    title: str  # of the first commit; each version's own is in its CommitRecord
    description: str
    author: str
    base: int | None
    versions: tuple[int, ...]
    current: int
    closed: Closed | None
    events: tuple[Event, ...]
    threads: tuple[ThreadRecord, ...]
    reviews: tuple[ReviewPass, ...]
    requests: tuple[RequestRecord, ...]


@dataclass(frozen=True)
class PendingComment:
    id: str  # "c1"
    at: str
    file: str
    line: int
    text: str  # the line, as the version has it
    body: str
    first: int | None = field(default=None, metadata={"added": True})  # as in ThreadRecord


@dataclass(frozen=True)
class Approving:  # written just before the signature of "Approve and sign"
    at: str
    body: str


@dataclass(frozen=True)
class PendingReview:  # snoopy-pending/v1; one per person and version
    token: str  # 32 random hex characters
    n: int
    by: Person
    started: str
    comments: tuple[PendingComment, ...]
    approving: Approving | None = None


@dataclass(frozen=True)
class RunPlan:
    plan_id: str
    n: int
    digest: str
    commit: str
    title: str


@dataclass(frozen=True)
class RunSignature:
    name: str
    at: str
    key: str


@dataclass(frozen=True)
class RunSignatures:
    lab: RunSignature
    auditor: RunSignature
    test_keys: bool


@dataclass(frozen=True)
class RunScope:
    period: str
    start: str
    end: str
    over: bool
    source_in_plan: str
    source_id: str
    sessions: int
    records: int
    kept_sessions: int | None
    kept_records: int | None
    basis: Literal["metadata", "keywords"]
    counted: str


@dataclass(frozen=True)
class RunStage:
    key: Literal["verify", "attest", "export", "submit", "report", "offline"]
    state: Literal["waiting", "running", "done", "failed", "not_done", "simulated"]
    started: str | None = None
    finished: str | None = None
    code: str | None = None


@dataclass(frozen=True)
class RunReport:
    origin: Literal["synthetic", "box"]
    status: Literal["completed", "failed"]
    result: dict | None
    error: str | None
    made: Literal["authored", "generated"] | None
    bits: int
    signature: str | None


@dataclass(frozen=True)
class RunRecord:  # snoopy-run/v2
    id: str
    number: int  # per plan, from 1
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
    box: dict | None = None
    input: dict | None = None
    verification: dict | None = None
