"""Plans, Connect, a plan's four tabs, a commit that did not build, the diagram."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from markupsafe import Markup

from server.product.views.code import Excerpt, FileView
from server.product.views.home import PlanCard
from server.product.views.shared import (
    Action,
    CheckLine,
    ConfirmDialog,
    Empty,
    Fact,
    Frame,
    HelpLink,
    Message,
    Obj,
    Pill,
    RunList,
    Seal,
    Tab,
)


@dataclass(frozen=True)
class PlansPage:  # plans.html
    frame: Frame
    connect: Action | None  # lab
    unreadable: str | None
    cards: tuple[PlanCard, ...]  # here each is a child row (chevron)
    empty: Empty | None


@dataclass(frozen=True)
class CheckStep:  # one of the four lines of Connect
    n: int
    text: str  # "Found plan.yaml at commit e94e5cc"
    state: Literal["waiting", "running", "done", "failed"]
    reason: str | None  # on a failed line; ends "Nothing was connected."
    obj: Obj | None  # "already connected": that plan


@dataclass(frozen=True)
class Reason:  # why a build or the box refused
    place: str  # "steps/match.py, line 2"
    message: str
    rule: str | None
    code: str | None  # the box's code, mono
    excerpt: Excerpt | None


@dataclass(frozen=True)
class ConnectPage:  # connect.html
    frame: Frame
    state: Literal["form", "checking", "failed"]  # once connected the page is the plan's
    lead: str  # "Snoopy only reads your repository. ..."
    url: str
    branch: str
    folder: str
    hint: str  # what an address may look like
    private_help: str  # under the address: what a private repository needs
    auditor: str  # "Auditor: Halden Assurance"
    submit: Action | None  # "Connect repository"; None while checking
    cancel: Action  # link, quiet
    checks: tuple[CheckStep, CheckStep, CheckStep, CheckStep]
    error: Message | None  # a refusal before any check: beside the field
    error_field: Literal["", "url", "branch", "folder"]
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class VersionChoice:  # one line of the version selector
    n: int
    text: str  # "Version 2, proposed"
    href: str  # the Plan tab at that version
    current: bool


@dataclass(frozen=True)
class PlanHead:  # the header of the four tabs
    plan_id: str
    short: str  # "Subscription use": the h1
    title: str  # the plan's question, the lab's words, in one line
    seal: Seal  # of the agreed version
    status: str  # one line: where it stands, and who acts next
    notice: str | None  # lab: "The newest commit gives version 2 again. ..."
    action: Action | None  # "New run"
    tabs: tuple[Tab, ...]  # three or four
    shown: int = 0  # the version the Plan tab shows
    digest: str = ""  # of that version, 64 hex characters
    choices: tuple[VersionChoice, ...] = ()  # newest first
    pill: Pill | None = None  # the state of the version shown: "Agreed", "Proposed"


@dataclass(frozen=True)
class DiagramStep:
    n: int
    id: str
    title: str
    icon: Literal["data", "filter", "code", "model", "count", "report", "combine"]
    kind: str  # "Model step"
    fact: str  # "2 labels, cut-off 0.7"
    href: str  # ?step=<id>, other parameters kept
    open: bool
    chip: Literal["", "Changed", "New"] = ""  # on a version's Summary only


@dataclass(frozen=True)
class ExitField:
    name: str
    type: str
    new: bool = False


@dataclass(frozen=True)
class Diagram:
    form: Literal["line", "list"]  # five steps in a line, else a list with lanes
    source: str  # "assistant-prod"
    source_lines: tuple[str, ...]
    steps: tuple[DiagramStep, ...]  # inside the box
    lanes: Markup | None  # list form: <svg class="lanes">
    fields: tuple[ExitField, ...]
    exit_title: str  # "3 values"
    exit_line: str  # what never leaves, only when true: "No free text, no records."


@dataclass(frozen=True)
class ExplorerItem:  # one line of the explorer's list
    key: str  # what ?item= holds: "data", "step-classify", "value-unsure", "file-plan-yaml"
    text: str
    href: str
    current: bool
    n: str = ""  # a step's number
    mark: str = ""  # an icon, for what has no number
    meta: str = ""  # "Model step"
    mono: bool = False  # a file's path, a field's name
    tone: Literal["", "amber"] = ""  # amber: it leaves the box


@dataclass(frozen=True)
class ExplorerGroup:
    title: str  # "Data in", "Steps", "Values out", "Files"
    items: tuple[ExplorerItem, ...]


@dataclass(frozen=True)
class ExplorerPane:  # the selected item
    key: str
    kind: Literal["data", "step", "value", "file"]
    eyebrow: str  # "Step 3 of 5, model step"
    title: str
    mono: bool  # the title is a name of the plan or a path
    amber: bool  # it leaves the box
    facts: tuple[Fact, ...]
    described_by: str | None  # "Northwind Labs describes it:"
    description: str | None  # the lab's words
    instructions: str | None  # a model step: the lab's words
    labels: tuple[Fact, ...]
    examples: tuple[Fact, ...]
    file: FileView | None  # the code or the configuration, at full width
    notes: tuple[str, ...]
    help: HelpLink | None  # the information icon beside the title


@dataclass(frozen=True)
class Explorer:  # the Plan tab
    n: int  # the version shown
    digest: str
    groups: tuple[ExplorerGroup, ...]
    pane: ExplorerPane


@dataclass(frozen=True)
class PlanLine:  # one line above the explorer: what waits, with the way to it
    key: str  # a DOM id: "line-proposed", "line-commit", "line-version"
    tone: Literal["you", "bad", "quiet"]
    text: str  # "Version 2 is proposed. Yours to review."
    obj: Obj | None


@dataclass(frozen=True)
class PlanPage:  # plan.html, tab Plan
    frame: Frame
    head: PlanHead
    lines: tuple[PlanLine, ...]
    explorer: Explorer | None  # None: the version cannot be shown
    problem: str | None  # why it cannot
    change_note: str | None  # lab: "To change this plan, edit plan.yaml ..."


@dataclass(frozen=True)
class VersionRow:  # a row of Reviews
    kind: Literal["version", "commit"]
    href: str
    title: str  # "Version 2", "Commit 52779be"
    seal: Seal | None
    pill: Pill  # the version's state, or "Did not build", "Could not be read"
    line: str  # "Signed by Northwind Labs"
    commit: str | None  # "commit a41c9e2"; None on a commit row
    at: str
    n: int = 0  # 0: a commit row
    digest: str = ""  # of a version
    subject: str = ""  # the commit's subject, the lab's words
    signed: tuple[tuple[str, bool], ...] = ()  # each organisation, and whether it signed
    tone: Literal["ok", "you", "now", "bad", "amber", "quiet"] = "quiet"  # the row's state bar


@dataclass(frozen=True)
class VersionsPage:  # versions.html, tab Reviews
    frame: Frame
    head: PlanHead
    following: str | None  # lab: "Following main at ... Snoopy checks every 60 seconds."
    check: CheckLine | None  # lab
    rows: tuple[VersionRow, ...]
    note: str  # "A commit that leaves plan.json unchanged makes no version."


@dataclass(frozen=True)
class PlanRunsPage:  # plan_runs.html
    frame: Frame
    head: PlanHead
    runs: RunList


@dataclass(frozen=True)
class PlanSettingsPage:  # plan_settings.html, lab
    frame: Frame
    head: PlanHead
    repository: str
    branch: str
    folder: str
    check: CheckLine  # "Checked 29 Dec 2026, 08:45 UTC. Snoopy checks every 60 seconds."
    remove: ConfirmDialog | None  # None: the plan has signed versions
    kept: str | None  # then: "This plan has signed versions. It stays, ..."


@dataclass(frozen=True)
class CommitPage:  # commit.html, lab
    frame: Frame
    title: str  # "Commit 52779be did not build"
    status: str
    found: str  # "Found on main on 29 Dec 2026, 09:12 UTC:"
    subject: str  # the lab's words, in quotes
    check: CheckLine
    still: str | None  # "Version 2 is still the proposed version."
    still_obj: Obj | None
    why: str  # one line before the reasons
    reasons: tuple[Reason, ...]
    stages_note: str | None  # "The box checks a plan in stages ..."
    command: str  # behind "Check a folder before you push"
