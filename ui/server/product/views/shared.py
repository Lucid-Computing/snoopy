"""What pages and the shell share. The contract of every view model:

A template prints fields and never works out a state. A sentence that holds a name, a number
or a condition comes ready from the server; a fixed label is written in the template. Fields
that end in ``_at`` are ISO times in UTC: print them with the filters ``day``, ``moment`` and
``hm``. ``Markup`` is escaped already; everything else is escaped by Jinja. None or () means:
do not draw that part."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from markupsafe import Markup

Party = Literal["lab", "auditor"]
Signed = Literal["none", "lab", "auditor", "both"]


@dataclass(frozen=True)
class Link:  # a crumb, a link out, a header link of Home
    text: str
    href: str | None = None  # None: print the text only


@dataclass(frozen=True)
class Seal:  # all that seal() needs, wherever a version is named
    # 64 hex characters, no "sha256:". None: nothing agreed yet. No drawing is made of it:
    # seal() prints "v<number>" and, where identity matters, the short digest in mono
    digest: str | None
    signed: Signed = "none"  # signatures that verify now
    number: int | None = None  # the version's number, when the place names the version


@dataclass(frozen=True)
class BoxFace:  # the box drawing
    state: Literal["idle", "verify", "attest", "data", "wait", "software", "done", "failed"]
    simulated: bool  # its label says so: the icon is the same
    still: bool  # no motion
    label: str  # its accessible name: "The box, sealing the data (simulated)"


@dataclass(frozen=True)
class Obj:  # an object link: mark, name, arrow
    kind: Literal["plan", "version", "run", "commit", "settings"]
    # "Version 2", "Run 3", "Subscription use", "Commit 52779be", "Settings of Subscription
    # use", "Version 2, Code"
    text: str
    href: str | None  # None: the object is gone; print the text
    seal: Seal | None = None  # kinds version and plan
    face: BoxFace | None = None  # kind run


@dataclass(frozen=True)
class HelpLink:  # opens the help panel, on one topic
    text: str  # the words that open it: "What is a seal?"
    topic: str  # "seal"
    entry: str = ""  # one entry of topic "words": "bits", "test-keys"
    # href is /how-it-works#<entry or topic>; the macro writes it


@dataclass(frozen=True)
class Pill:
    text: str  # "Agreed", "Not over yet"
    tone: Literal["you", "ok", "bad", "quiet", "sim", "now"]  # sim: hatched. now: in progress


@dataclass(frozen=True)
class Action:  # A, DL or CP
    kind: Literal["link", "post", "dialog", "copy", "download", "print"]
    text: str  # "Sign version 2"
    # link, download: the address. post: the form's action. dialog: "?dialog=sign". copy: the
    # text, or a path that the script writes out in full
    href: str = ""
    look: Literal["main", "plain", "quiet", "danger"] = "plain"  # danger: destructive
    beam: bool = False  # at most one thing on a page has it
    dialog: str = ""  # kind dialog: the id of the <dialog>
    fields: tuple[tuple[str, str], ...] = ()  # kind post: hidden fields
    busy: str = ""  # the label while the form is on its way: "Starting"
    replace: bool = False  # its answer replaces this step of the history
    off: str | None = None  # it is shown and cannot be pressed: the reason
    # one line beside it: "Snoopy sends no e-mail. Send them this page."
    note: str | None = None


@dataclass(frozen=True)
class Message:  # the answer of the last action, or a refusal
    tone: Literal["ok", "error"]
    text: str
    obj: Obj | None = None  # it ends with this object link


@dataclass(frozen=True)
class Frame:  # what base.html needs from the page
    title: str  # the browser title, whole: "Code, Version 2, Subscription use, Snoopy"
    crumbs: tuple[Link, ...] = ()  # the last one has no href. (): a top-level page
    refresh: int = 30  # seconds between two live reads
    reload: int | None = None  # seconds: <meta http-equiv="refresh"> inside <noscript>


@dataclass(frozen=True)
class Tab:
    key: str  # "code"
    text: str  # "Code", "Discussion, 2 open"
    href: str
    current: bool


@dataclass(frozen=True)
class Org:
    party: Party
    name: str  # "Northwind Labs"
    role: str  # "Lab", "Auditor"
    initials: str  # "NL"


@dataclass(frozen=True)
class BoxLine:  # the foot of the sidebar; a HelpLink to topic "box"
    state: Literal["none", "unattested", "attested"]
    text: str  # "No box connected. Runs are simulated."


@dataclass(frozen=True)
class Shell:
    org: Org  # the reader's
    other: Org
    person: str  # "alice"
    initials: str
    active: Literal["home", "plans", "runs", "data", "activity", "how", "settings", ""]
    needs: int  # the number beside Home. 0: none
    running: int  # runs in progress. 0: no mark beside Runs
    running_face: BoxFace | None  # set when running > 0; simulated only when all of them are
    box: BoxLine
    demo: bool  # simulated runs
    test_keys: bool
    synthetic: bool  # the data is declared synthetic
    theme: Literal["dark", "light", "system"]
    assets: int  # for ?v=


@dataclass(frozen=True)
class Empty:  # an empty state
    text: str
    action: Action | None = None
    caption: str | None = None  # under the button: "Subscription use, version 1"


@dataclass(frozen=True)
class Fact:  # one line of a facts list
    label: str
    values: tuple[str, ...]
    code: bool = False  # names or code: mono
    note: str = ""


@dataclass(frozen=True)
class Figure:  # one released value, as large as its place allows
    name: str  # the field: "not_work_share"
    type: str  # "number"
    meaning: str  # the lab's words, or the field's name when it gave none
    has_meaning: bool
    text: str  # exactly what was released: "0.071", "28", "No"
    released_as: str | None = None  # a boolean: "released as false"
    headline: bool = False  # one of up to three shown large in a row


@dataclass(frozen=True)
class RunRow:  # a run in any list
    obj: Obj  # "Run 3"
    plan: str  # "Subscription use"
    period: str  # "December 2026"
    version: Obj  # "Version 1" with its seal; its href is None: the row leads to the run
    state: Literal["running", "completed", "failed", "interrupted"]
    simulated: bool
    # Simulated (unless the list says it once), Running, Failed, Interrupted
    pills: tuple[Pill, ...]
    figures: tuple[Figure, ...]  # four at most, headlines first; () unless completed
    more: int  # values not listed
    # "Stage 3 of 5: Seal and send the data", "Stopped at stage 3 of 5. The box refused the
    # data.", or ""
    sentence: str
    at: str  # its end, or its start while it runs
    # the first of these in two parts, where there is room: "Stage 3 of 5" and its title
    stage: tuple[str, str] | None = None
    # For the table of runs. Each has a default: a row made without them prints less.
    tag: tuple[int, str] | None = None  # the version as a tag: its number and its digest
    source: str = ""  # the data source it ran against: "prod"
    by: str = ""  # who started it: "bob"
    took: str = ""  # "12 s"; "" while it runs


@dataclass(frozen=True)
class RunList:
    note: str | None  # "Simulated on synthetic data."
    rows: tuple[RunRow, ...]
    empty: Empty | None  # set when rows is ()


@dataclass(frozen=True)
class MonthDrawing:
    svg: Markup  # one column a day, one square a session
    caption: str  # "One column is a day. One square is a session."


@dataclass(frozen=True)
class SourceChoice:  # a radio card
    id: str  # "prod"
    label: str  # "Prod Agent Logs"
    counts: str  # "59 sessions, 9 Nov to 27 Dec 2026"
    chosen: bool


@dataclass(frozen=True)
class DataQuestion:  # "Which data does this plan run over?"
    in_plan: str  # "assistant-prod"
    choices: tuple[SourceChoice, ...]
    save: Action  # post; field `source`. main with the beam while none is chosen
    saved: str | None  # "assistant-prod is read from prod on this server."


@dataclass(frozen=True)
class CheckLine:  # lab only: "Checked 08:45 UTC." and its button
    text: str
    action: Action  # post, "Check for new commits", quiet
    answer: Message | None  # replaces the text after the button was pressed


@dataclass(frozen=True)
class ActivityRow:
    at: str
    time: str  # "09:12 UTC"
    group: Literal["versions", "reviews", "signatures", "runs"]
    kind: str  # as in activity.Happening, picks the icon
    text: str  # "bob requested changes on version 2."
    plan: str  # "Subscription use"
    obj: Obj | None  # None: nothing to open (a removed plan)
    failed: bool = False  # red mark


@dataclass(frozen=True)
class Stop:  # the journey strip: a picture, never a link
    n: int
    name: str  # "Connect"
    line: str
    who: str  # "Lab", "Both", "You"


@dataclass(frozen=True)
class ConfirmDialog:  # discard a review, remove a plan, forget a key
    id: str  # "discard"
    title: str  # "Discard your review?"
    text: str
    confirm: Action  # danger
    open: bool  # drawn open (?dialog=)
