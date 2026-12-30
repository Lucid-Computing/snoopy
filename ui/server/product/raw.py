"""What the modules that read a plan return: meaning.py, diagram.py and the words modules. The
page builders of ``pages/`` turn these into the dataclasses of ``views/``. No template receives
one of them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from server.product.views.code import CodeLine, Hunk


@dataclass(frozen=True)
class Link:
    text: str
    href: str | None = None  # None: print the text without a link


@dataclass(frozen=True)
class Fact:
    label: str
    values: tuple[str, ...]
    code: bool = False  # the values are code or names: mono
    note: str = ""


@dataclass(frozen=True)
class LeaveRow:  # one released value
    meaning: str
    has_meaning: bool  # false: meaning holds the field's name
    name: str
    type: str
    bits: int
    chip: Literal["", "new", "meaning changed", "type changed", "source changed", "removed"]
    was: str | None  # what it was, or where it is read from when its name does not say


@dataclass(frozen=True)
class LeftOut:
    key: str
    text: str
    detail: str
    quote: str | None  # the author's words
    chip: Literal["", "changed", "new", "removed"]
    # Of a changed one: the sentences that say what changed, and nothing else. All of them are
    # in ``text`` or ``detail`` too.
    change: tuple[str, ...] = ()


@dataclass(frozen=True)
class FileView:
    path: str
    anchor: str  # an id for #links, "file-steps-summary-py"
    kind: Literal["source", "built"]
    note: str  # "4 added, 1 removed", "Unchanged, 20 lines", "Built by Snoopy, 3,814 bytes. ..."
    changed: bool
    open: bool
    diff: bool  # true: two gutters and a sign gutter
    hunks: tuple[Hunk, ...]
    text: str  # the whole file, for Copy
    download: str | None
    comment_action: str | None  # POST; fields file, line, body


@dataclass(frozen=True)
class StepPanel:
    n: int
    total: int
    title: str
    kind: str
    body: Literal["python", "source", "model", "report", "filter"]
    described_by: str | None  # "Northwind Labs describes it:" or "... gives no description. ..."
    description: str | None
    facts: tuple[Fact, ...]
    instructions: str | None  # a run_llm step: its system prompt; its user prompt is a fact
    labels: tuple[Fact, ...]  # label: the name, values: (description,)
    examples: tuple[Fact, ...]
    values: tuple[LeaveRow, ...]
    file: FileView | None
    notes: tuple[str, ...]
    previous: Link | None
    following: Link | None


@dataclass(frozen=True)
class Next:
    kind: Literal["next", "waiting"]
    text: str  # the whole sentence, "Next: ..." or "Waiting for ..." included


@dataclass(frozen=True)
class Failure:
    happened: str
    code: str | None
    came_out: str
    to_do: str


@dataclass(frozen=True)
class Reason:
    place: str  # "steps/match.py, line 2"
    message: str
    rule: str | None
    code: str | None
    lines: tuple[CodeLine, ...]


@dataclass(frozen=True)
class Row:
    href: str
    icon: Literal["pen-line", "message-square", "x", "play", "file-search", "hourglass"]
    failed: bool
    title: str
    plan_id: str
    detail: str  # what follows the plan's id and its mark: "Next: ..."
    mark: Literal[".", ",", ":"] = "."  # printed right after the plan's id


@dataclass(frozen=True)
class Message:
    tone: Literal["ok", "error"]
    text: str
    link: Link | None = None
