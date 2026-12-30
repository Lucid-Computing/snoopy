"""Code, diffs, threads and pending comments."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from markupsafe import Markup

from server.product.views.shared import Action, Link, Party


@dataclass(frozen=True)
class CodeLine:
    sign: Literal[" ", "+", "-"]
    old: int | None
    new: int | None  # a whole file uses new only
    html: Markup  # Pygments short class names; changed words in <mark>
    marked: bool = False  # the deciding line of a claim, or the line a reason names
    can_comment: bool = False  # its number is a button
    threads: tuple[Thread, ...] = ()  # under this line
    pending: tuple[Pending, ...] = ()
    ranged: bool = False  # in the lines of an open or pending comment on several lines


@dataclass(frozen=True)
class Hunk:
    title: str | None  # "Lines 28 to 34"; None: a whole file
    lines: tuple[CodeLine, ...]


@dataclass(frozen=True)
class Excerpt:  # the lines behind a claim, a value, a step, a thread or a reason
    path: str
    place: str  # "plan.yaml, line 31"
    diff: bool  # two gutters and a sign
    hunks: tuple[Hunk, ...]  # 12 lines at most in a claim, 7 in a thread


@dataclass(frozen=True)
class ReleasedValue:  # a disclosure in "What leaves the box"
    key: str  # a DOM id: "value-unsure"
    meaning: str
    has_meaning: bool  # False: meaning is the field's name
    name: str
    type: str
    chip: Literal["", "new", "meaning changed", "type changed", "source changed", "removed"]
    source: str  # "Read from step 4, Count the labels"
    was: str | None
    bits: str  # "33 bits at most"
    excerpt: Excerpt | None  # its lines in plan.yaml
    out: Link | None  # "Open plan.yaml in Code"; None for a removed one


@dataclass(frozen=True)
class FileView:
    path: str
    anchor: str  # an id: "file-steps-summary-py"; a line is "<anchor>-L12"
    kind: Literal["source", "built"]
    # "3 added, 2 removed", "Unchanged, 20 lines", "Built by Snoopy, 4,032 bytes. This is the
    # file you sign."
    note: str
    added: int
    removed: int
    changed: bool
    open: bool
    diff: bool
    hunks: tuple[Hunk, ...]
    text: str  # the whole file, for Copy
    download: Action | None  # plan.json only


@dataclass(frozen=True)
class Comment:
    who: str  # "bob"
    initials: str
    org: str  # "Halden Assurance"
    party: Party
    at: str
    body: Markup


@dataclass(frozen=True)
class Thread:
    id: str  # the DOM id: "t7", or "p1-t2" in an older proposal
    place: str  # "steps/summary.py, line 12"
    written_on: str | None  # "Written on version 2, line 10."
    excerpt: Excerpt | None  # in Discussion only: three lines around it
    open: bool
    folded: str | None  # resolved: "Resolved, 2 comments"
    comments: tuple[Comment, ...]
    reply: Action | None  # post, field `body`. None: read-only
    resolve: Action | None  # post, quiet
    code: Link | None  # "Open in Code"; None in Code itself, and when the line is gone
    draft: str = ""  # a refused reply: print it in the field
    lines: str = ""  # "Lines 9 to 15", "Line 9": over the thread in Changes


@dataclass(frozen=True)
class Pending:  # a comment only its author sees
    id: str  # "c1", the DOM id
    line: int
    body: Markup
    text: str  # as typed, for the edit field
    edit: Action  # post, field `body`
    delete: Action
    lines: str = ""  # as Thread.lines
