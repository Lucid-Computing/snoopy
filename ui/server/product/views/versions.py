"""A version's review: its header, its two tabs, its dialogs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from markupsafe import Markup

from server.product.views.code import Excerpt, FileView, ReleasedValue, Thread
from server.product.views.home import FilterChoice, HelpTopic
from server.product.views.shared import (
    Action,
    CheckLine,
    ConfirmDialog,
    Frame,
    HelpLink,
    Link,
    Obj,
    Party,
    Pill,
    Seal,
    Tab,
)


@dataclass(frozen=True)
class Notice:  # a standing sentence under the header
    key: str  # a DOM id: "notice-replaced"
    text: str
    obj: Obj | None = None
    out: Link | None = None  # "Open the changes since version 2 in Code"
    # a review left on a replaced version: Send comments, Discard review
    actions: tuple[Action, ...] = ()


@dataclass(frozen=True)
class RequestBlock:  # above the tabs, on every tab
    id: str  # "q1"
    open: bool  # False: one line that opens in place
    title: str  # "Changes requested"
    who: str  # "bob, Halden Assurance"
    at: str
    text: Markup  # printed as a quotation
    comments: str | None  # "2 comments are open."
    ended: str | None  # "Withdrawn by bob on 29 Dec 2026.", "Answered by version 3."
    ended_obj: Obj | None  # version 3
    todo: str | None  # for this reader: "What to do: ..." or "Waiting for ..."
    check: CheckLine | None  # lab
    out: Link | None  # lab: "Open the 2 open comments in Discussion"
    withdraw: Action | None  # auditor
    copy: Action | None  # auditor


@dataclass(frozen=True)
class Exact:  # "Exactly what is signed", in the signing dialog
    line: str  # "plan.json, 4,032 bytes. Built on ... from commit a41c9e2."
    digest: str  # with "sha256:"; print with the filter `groups`
    bits_label: str  # "Drawn as bits, to compare with the other organisation's screen."
    copy: Action
    download: Action
    help: HelpLink  # Summary: opens the panel
    check: HelpTopic  # dialog: the same topic, in place


@dataclass(frozen=True)
class SignDialog:  # the dialog "sign", and step 2 of "finish"
    title: str  # "Sign version 2"
    seal: Seal
    under: str  # "Version 2 of Subscription use"
    who: str  # "You sign as bob for Halden Assurance."
    lines: tuple[str, ...]  # under "If you sign"
    open_line: str | None  # "2 comments are still open. ..."
    test_keys: str | None
    button: str  # "Sign version 2"
    exact: Exact
    open: bool
    # data attributes that sign.js reads
    party: Party
    member: str
    digest: str
    trusted: str
    upload: str  # the POST address
    org: str
    review: bool  # send the finish dialog's text with the signature


@dataclass(frozen=True)
class Outcome:  # a radio card of the finish dialog
    key: Literal["comment", "changes", "approve"]
    title: str  # "Request changes"
    text: str
    button: str  # what the main button says once chosen
    # of the text field: "Overall comment" or "What must change before you can sign?"
    label: str
    off: str | None  # the reason it cannot be chosen
    # off until something is typed: the script lifts it, the server checks it
    needs_text: bool


@dataclass(frozen=True)
class FinishDialog:
    title: str  # "Finish your review of version 2"
    pending: str | None  # "Your 3 pending comments are sent with it."
    outcomes: tuple[Outcome, ...]  # three; one on a version that was replaced
    chosen: str  # the key drawn as chosen
    action: str  # the POST address of comment and changes
    text: str  # what was typed, after a refusal
    error: str | None
    sign: SignDialog | None  # None: approving is off
    open: bool


@dataclass(frozen=True)
class VersionHead:
    plan_id: str
    n: int
    title: str  # "Version 2"
    seal: Seal
    pill: Pill
    subject: str  # the lab's commit subject, in quotes
    status: str  # one line: where it stands, and who acts next
    yours: bool  # the status waits on the reader: the head carries the beam
    action: Action | None
    # "Northwind Labs: alice, 29 Dec 2026, 08:22 UTC. Halden Assurance: not signed."
    signatures: str
    notices: tuple[Notice, ...]
    request: RequestBlock | None
    tabs: tuple[Tab, Tab]  # Changes, Discussion
    seen: str  # the state drawn: data-seen on #version-head
    off: bool  # replaced while this page was open: signing is off here
    sign: SignDialog | None  # lab
    finish: FinishDialog | None  # auditor, with a review in progress
    discard: ConfirmDialog | None
    digest: str = ""  # of the version, 64 hex characters
    browse: Link | None = None  # "Browse the plan at version 2"
    own_signature: Action | None = None  # "Download your signature"


@dataclass(frozen=True)
class BaseChoice:
    n: int
    text: str  # "Version 1, agreed"
    href: str
    current: bool


@dataclass(frozen=True)
class Claim:  # one line of "What changes"
    key: str  # "cutoff-classify": the id is "claim-<key>"
    icon: Literal["data", "filter", "code", "model", "count", "report", "combine"]
    title: str  # one fact, 12 words at most
    chip: Literal["", "Changed", "New", "Removed"]
    means: tuple[str, ...]  # "What it means"
    lab_words: str | None  # in quotes
    was: str | None  # the old text, when it says more than the title
    now: str | None  # with was: the two short values, for the large drawing ("0.7", "0.8")
    excerpt: Excerpt | None  # "In the plan"
    out: Link | None


@dataclass(frozen=True)
class SummaryTab:  # the head of Changes: what changes, in plain words
    lead: str  # "Version 2 lets 4 values leave the box. 1 is new."
    # "Compared with", before the picker; or why nothing can be compared. None: a first version
    compared: str | None
    bases: tuple[BaseChoice, ...]  # (): a first version
    bits: str  # "At most 131 bits per run. Was 98."
    bits_help: HelpLink  # the information icon beside it
    first: bool  # nothing to compare with: the list says what the version does
    values: tuple[ReleasedValue, ...]  # changed ones; all of them for a first version
    claims: tuple[Claim, ...]  # changed ones; all of them for a first version
    unchanged: str  # "Unchanged: 3 values, 5 other facts." or ""


@dataclass(frozen=True)
class ReviewBar:  # auditor, review in progress
    text: str  # "Reviewing version 2. 3 pending comments."
    finish: Action
    discard: Action


@dataclass(frozen=True)
class LineForm:
    # the form under a line, copied by version.js; also at the foot of each file without a
    # script
    action: str  # the POST address; fields file, line, first, body
    button: str  # "Comment", "Add to review", "Start review"
    file: str = ""  # after a refusal: where it was open
    line: int | None = None
    text: str = ""
    error: str | None = None
    first: int | None = None  # of a range that ends at ``line``


@dataclass(frozen=True)
class CodeTab:
    lead: str  # "2 files changed, 1 unchanged."
    filter: tuple[FilterChoice, ...]  # Changed, All files. (): a first version
    compared: str | None
    bases: tuple[BaseChoice, ...]
    bar: ReviewBar | None
    hint: str | None  # "Select a line number to comment on that line."
    form: LineForm | None  # None: read-only
    files: tuple[FileView, ...]


@dataclass(frozen=True)
class Entry:  # one entry of Discussion
    id: str  # a DOM id: "e4"
    kind: Literal[
        "proposed",
        "back",
        "review",
        "comment",
        "line",
        "signed",
        "withdrew",
        "agreed",
        "replaced",
        "ended",
        "resolved",
    ]
    at: str
    text: str  # "bob reviewed version 2"
    who: str | None  # for the avatar
    initials: str | None
    party: Party | None
    pill: Pill | None  # kind review: "Commented", "Changes requested", "Approved and signed"
    body: Markup | None
    threads: tuple[Thread, ...]
    obj: Obj | None  # kind replaced
    org: str = ""  # "Halden Assurance", of the person


@dataclass(frozen=True)
class DiscussionTab:
    earlier: str | None  # "Earlier in this proposal: version 2, 6 entries"
    earlier_entries: tuple[Entry, ...]
    entries: tuple[Entry, ...]  # oldest first
    empty: str | None  # "Nothing has been said about version 2 yet."
    moved: tuple[Thread, ...]  # "Comments on lines that changed"
    comment: Action | None  # post, field `body`
    draft: str
    error: str | None
    closed: str | None  # in place of the form


@dataclass(frozen=True)
class VersionPage:  # version.html
    frame: Frame
    head: VersionHead
    tab: Literal["changes", "discussion"]
    # Changes has summary and code; for a version that cannot be shown it is discussion
    summary: SummaryTab | None
    code: CodeTab | None
    discussion: DiscussionTab | None
