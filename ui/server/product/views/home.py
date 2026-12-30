"""Home, Activity, How it works and help, Settings, Sign in, and the plain pages."""

from __future__ import annotations

from dataclasses import dataclass

from markupsafe import Markup

from server.product.views.shared import (
    Action,
    ActivityRow,
    ConfirmDialog,
    Empty,
    Frame,
    HelpLink,
    Link,
    Obj,
    Org,
    Party,
    Pill,
    RunList,
    Seal,
    Stop,
)


@dataclass(frozen=True)
class NeedCard:  # the whole card is an object link
    key: str  # a stable DOM id: "need-subscription-use-sign-2"
    title: str  # "Version 2 is yours to sign"
    line: str  # "Halden Assurance can already read it."
    quote: str | None  # the lab's commit subject, printed in quotes
    failed: bool  # red: a commit that did not build
    obj: Obj  # where it leads
    beam: bool  # the first card only
    plan: str = ""  # its short name, when there are several plans
    n: int = 0  # the version it is about, named by number and short digest; 0: none
    digest: str = ""  # of that version; "": it cannot be read


@dataclass(frozen=True)
class WaitRow:
    # "You signed version 2 on 29 Dec 2026. Waiting for Halden Assurance to review."
    text: str
    obj: Obj


@dataclass(frozen=True)
class PlanCard:  # one row of a list of plans, on Home and on Plans
    obj: Obj  # "Subscription use"
    title: str  # the plan's title, the lab's words
    seal: Seal  # of the agreed version; digest None when none is agreed. Not drawn
    state: str  # "Version 1 agreed. Version 2 proposed.": what the pills say, as a sentence
    failed: str | None  # lab only: "Commit 52779be did not build"
    needs: bool  # the pill "Needs you"
    changed_at: str  # never the time of a failed commit
    steps: int  # of the version shown
    leaves: str  # "3 values"
    reads: str | None  # "assistant-prod"
    pills: tuple[Pill, ...] = ()  # its state in words and colour: "v1 agreed", "v2 proposed"
    n: int = 0  # the version that runs, else the newest: named by number and short digest
    digest: str = ""  # of that version; "": it cannot be read


@dataclass(frozen=True)
class DataMonth:  # one of the last six columns
    text: str  # "Dec"
    period: str  # "December 2026"
    sessions: int
    height: int  # 0 to 100, of the largest shown
    covered: bool  # a finished run read it
    over: bool  # False: "Not over yet"


@dataclass(frozen=True)
class DataDay:  # one bar of Home's chart
    date: str  # "2026-12-03"
    text: str  # "3 Dec 2026: 4 sessions"
    sessions: int
    height: int  # 0 to 100, of the fullest day shown
    month: str = ""  # "Dec" on the first day shown of a month: the label under the axis


@dataclass(frozen=True)
class DataBlock:
    id: str  # "prod"
    line: str  # "59 sessions, 1,911 records, 9 Nov to 27 Dec 2026"
    months: tuple[DataMonth, ...]  # oldest first, six at most
    days: tuple[DataDay, ...] = ()  # oldest first, the last eight weeks that hold a record
    most: int = 0  # the sessions of the fullest day shown: the scale of the chart
    quiet: tuple[DataDay, ...] = ()  # the days after ``days`` with records and no new session


@dataclass(frozen=True)
class DayGroup:
    title: str  # "Today", "Yesterday", "27 Dec 2026"
    rows: tuple[ActivityRow, ...]


@dataclass(frozen=True)
class HomePage:  # home.html
    frame: Frame
    h1: str  # "1 thing needs you"
    line: str | None  # first run: "Snoopy only reads your repository."
    first: bool  # no plan yet: the strip in place of sections 1 to 4
    stops: tuple[Stop, ...]  # five when first
    connect: Action | None  # lab, first run: link, main, beam
    help: HelpLink | None  # first run: "How Snoopy works"
    # "1 plan could not be read from this server's storage. See the server log."
    unreadable: str | None
    needs: tuple[NeedCard, ...]
    waiting_title: str  # "Waiting for Halden Assurance"
    waiting: tuple[WaitRow, ...]
    plans: tuple[PlanCard, ...]  # four at most
    runs: RunList  # three at most
    data: tuple[DataBlock, ...]
    data_empty: Empty | None
    activity: tuple[ActivityRow, ...]  # seven at most
    activity_empty: Empty | None
    days: tuple[DayGroup, ...] = ()  # the same rows, grouped by day as on Activity


@dataclass(frozen=True)
class FilterChoice:  # one item of a filter or a picker
    text: str  # "Versions"
    href: str
    current: bool


@dataclass(frozen=True)
class ActivityPage:  # activity.html
    frame: Frame
    kinds: tuple[FilterChoice, ...]  # All, Versions, Reviews, Signatures, Runs
    plans: tuple[FilterChoice, ...]  # () with fewer than two plans
    days: tuple[DayGroup, ...]
    empty: Empty | None
    earlier: Link | None  # "Show earlier", ?before=


@dataclass(frozen=True)
class RunStageText:  # the five stages as text: How it works, New run
    n: int
    title: str
    what: str
    why: str


@dataclass(frozen=True)
class Term:
    key: str  # "bits", the id of the entry
    word: str
    text: Markup


@dataclass(frozen=True)
class HelpTopic:  # help.html, and one section of how.html
    key: str  # "seal": the id of the section
    title: str  # "Versions and seals"
    lead: str | None  # topic "box" in the panel: the box's status sentence
    paragraphs: tuple[Markup, ...]  # `code` and **strong** only
    points: tuple[Markup, ...] = ()  # an optional plain list under the paragraphs
    steps: tuple[Term, ...] = ()  # topic "journey": Connect to Run
    stages: tuple[RunStageText, ...] = ()  # topic "run"
    terms: tuple[Term, ...] = ()  # topic "words"
    # topic "seal": the disclosure "Check a seal yourself". Topic "check-seal": these are its
    # paragraphs
    check: tuple[Markup, ...] = ()
    command: str | None = None  # with `check`, copied by its button
    captions: tuple[str, ...] = ()  # topic "box": in, inside, out, drawn as three rectangles
    open: str = ""  # the entry that was asked for: draw it open


@dataclass(frozen=True)
class HowPage:  # how.html
    frame: Frame
    lead: str
    captions: tuple[str, str, str]  # in, inside, out: three rectangles and two lines
    topics: tuple[HelpTopic, ...]  # in the order of the page; "demo" only on a demo server
    # ("the-box", "box"), ("plan-digest", "check-seal"): empty anchors
    old_ids: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class SettingsOrg:
    org: Org
    yours: bool
    members: tuple[str, ...]  # names
    root: str | None  # "1a3a7644"
    root_note: str | None
    root_help: HelpLink | None
    initials: tuple[str, ...] = ()  # of the members, in their order


@dataclass(frozen=True)
class SettingsPage:  # settings.html
    frame: Frame
    orgs: tuple[SettingsOrg, SettingsOrg]  # yours first
    members_note: str  # "Accounts are made on the server, from the command line."
    key_help: tuple[HelpLink, ...]  # Signing key, Test keys
    party: Party  # data attributes that sign.js reads
    member: str
    trusted: str  # the root's public key
    test_keys: bool
    forget: ConfirmDialog
    plans: tuple[Obj, ...]  # lab: "Settings of Subscription use"
    username: str = ""  # whose key it is, as the signing step names it: a name can be another's


@dataclass(frozen=True)
class LoginPage:  # login.html, no shell
    frame: Frame
    next: str
    error: str | None  # "Unknown account or wrong password."
    username: str  # kept after a refusal
    password_form: bool
    provider: str | None  # "WorkOS"
    start_href: str
    swap: Link | None  # "Sign in with a password"
    demo: str | None  # "This server is a demo: test keys, synthetic data, simulated runs."


@dataclass(frozen=True)
class PlainPage:  # plain.html: not found, went wrong, storage locked
    frame: Frame
    title: str  # "Not found"
    text: str
    home: Link | None  # only when there is no shell
