"""What a plan releases, what its result leaves out, and what changed between two versions.
An auditor signs on this summary: nothing changes in silence.

How that is held. Each item of the summary is made of *parts*. A part names one setting of the
plan, where it is, and its value. An item changed when one of its parts did, and its text then
names that part, so no setting can belong to an item and change without a word. A released
value is compared the same way. Every setting that belongs to no item and no value is compared
as well, by name, and ends in the item ``other``. Last, two versions with different digests
and no difference found get that item too.

The plan's Python is read with ``ast`` and never run. Every text here is plain: a template
escapes it. A character nobody can see is replaced by U+FFFD (prose.visible)."""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any, Literal

from aiab.audit.protocol import canonical
from aiab.baked.output import capacity, check_schema
from aiab.baked.plan_ir import (
    KINDS,
    REPORT_TYPES,
    output_port,
    resolve_report_path,
    split_ref,
    upstream,
)

from server import display
from server.plan_view import discloses_records
from server.product import code
from server.product.models import VersionRecord
from server.product.prose import visible
from server.product.raw import Fact, FileView, LeaveRow, LeftOut, Link, StepPanel
from server.released import path_meaning, released

if TYPE_CHECKING:
    from aiab.baked.bundle import Bundle

MAX_NAME = 160  # characters of a title or a value inside a sentence
MAX_WORDS = 2000  # of an author's text on its own
MAX_CONSTANT = 80
BEFORE = 40  # characters kept before the first difference of two long texts
MAX_CONSTANTS = 12
MAX_LISTED = 20
CUT = " [cut here: read plan.yaml]"

NOT_SUMMARISED = "Snoopy does not summarise Python:"
NOT_RUN = (
    "Snoopy reads this code and does not run it. The box runs it in a sandbox with no network"
    " and no files."
)
BOX_WRITES_PROMPT = "The box builds the prompt itself from these instructions and labels."
NOT_ENFORCED = "The plan names a period but no sender, so the box does not enforce it."
DEAD = "Nothing in the report comes from this step."
AROUND = "Another path in the plan goes around this step: read the diagram."
NOW_TRUE = "New in this version:"

KIND_NAMES = {
    "request": "requests",
    "response": "responses",
    "tool_call": "tool calls",
    "tool_result": "tool results",
}
STEP_KINDS = {
    "input_logs": "Data source",
    "combine_logs": "Combine",
    "classifier": "Model step",
    "run_python": "Python",
    "run_llm": "Model step",
    "final_report": "Report",
    "records_report": "Report",
}
# Counts of a records report that the minimum does not touch (graph.build_records_report).
EXACT_COUNTS = ("content_bytes", "records_total", "records_included")
INSTRUCTIONS = "the instructions"
FILTER_MODE = "how it filters"
MODEL = "the model"


@dataclass(frozen=True)
class Side:
    """One version, everything read."""

    plan: dict
    bundle: Bundle
    version: VersionRecord
    source: dict[str, str]
    names: dict[str, str]  # Config.names


@dataclass(frozen=True)
class Leaves:
    """``free_text`` and ``records`` say whether the lead line may claim "No free text" and
    "no records". ``notes`` are whole sentences about what does leave: free text, records,
    sender names. ``lead`` puts them together."""

    values: tuple[LeaveRow, ...]
    bits: int
    free_text: bool
    records: bool
    notes: tuple[str, ...]


@dataclass(frozen=True)
class Change:
    leaves: tuple[LeaveRow, ...]
    leaves_same: tuple[LeaveRow, ...]
    left_out: tuple[LeftOut, ...]
    left_out_same: tuple[LeftOut, ...]
    now: Leaves
    bits_was: int | None  # None: nothing to compare with. It may equal ``now.bits``
    new_values: int


# ---------------------------------------------------------------- words


def inline(text: object, limit: int = MAX_NAME) -> str:
    """A text of the plan inside a sentence: one line, nothing hidden, cut at ``limit``."""
    one = " ".join(visible(str(text)).split())
    return one if len(one) <= limit else one[:limit].rstrip() + "..."


def quoted(text: object, limit: int = MAX_NAME) -> str:
    """The same in quotes. A quote inside it is written ``\\"``, so that a title cannot end
    the quotes and go on in Snoopy's voice."""
    return '"' + inline(text, limit).replace("\\", "\\\\").replace('"', '\\"') + '"'


def words_of(text: str) -> str:
    """An author's text on its own, with its line breaks."""
    shown = visible(text.strip("\n"))
    return shown if len(shown) <= MAX_WORDS else shown[:MAX_WORDS].rstrip() + CUT


def plain(value: Any) -> str:
    """A number as the plan holds it: 0.7, never rounded."""
    try:
        return canonical(value).decode()
    except ValueError:  # AuditError is one
        return str(value)


def possessive(name: str) -> str:
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def within(name: str) -> str:
    """An organisation inside a sentence: "The lab" stands in for a name that is not set."""
    return "t" + name[1:] if name in ("The lab", "The auditor") else name


def lines_of(text: str) -> str:
    return display.plural(len(code.split(text)), "line")


def listed(items: Sequence[str], last: str = "and") -> str:
    """a, b and c. Above ``MAX_LISTED`` the rest is counted."""
    if len(items) > MAX_LISTED:
        rest = display.number(len(items) - MAX_LISTED)
        return ", ".join(items[:MAX_LISTED]) + f" and {rest} more"
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} {last} {items[-1]}"


def comma(items: Sequence[str]) -> str:
    if len(items) > MAX_LISTED:
        return listed(items)
    return ", ".join(items)


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def ended(text: str) -> str:
    return text if text.endswith((".", "?", "!")) else text + "."


def join(*sentences: str) -> str:
    return " ".join(s for s in sentences if s)


def when(value: str) -> str:
    """1 Dec 2026, 00:00 UTC. What is not a date is shown as the plan has it."""
    found = display.moment(value)
    if found is None:
        return quoted(value)
    if found.second or found.microsecond:
        return f"{display.day(found)}, {found:%H:%M:%S} UTC"
    return f"{display.day(found)}, {found:%H:%M} UTC"


# ---------------------------------------------------------------- the plan as a graph


def nodes_of(plan: dict) -> dict[str, dict]:
    return {node["id"]: node for node in plan["nodes"]}


def title_of(node: dict) -> str:
    return inline(node.get("title") or "") or node["id"]


def order_of(plan: dict) -> tuple[str, ...]:
    """Every step after its inputs, in the plan's order otherwise: the box's own order
    (Bundle.order), worked out without recursion."""
    ups = upstream(nodes_of(plan))
    out: dict[str, None] = {}
    for first in ups:
        waiting = [first]
        while waiting:
            step = waiting[-1]
            missing = next((u for u in ups[step] if u in ups and u not in out), None)
            if step in out or missing is None:
                out.setdefault(step)
                waiting.pop()
            elif missing in waiting:
                raise ValueError("a plan has no cycle")
            else:
                waiting.append(missing)
    return tuple(out)


def _reaching(ups: Mapping[str, list[str]], targets: Iterable[str]) -> set[str]:
    """The steps some target reads from, directly or not. The targets are not in it unless
    another one reads them."""
    found: set[str] = set()
    waiting = list(targets)
    while waiting:
        for above in ups.get(waiting.pop(), ()):
            if above not in found:
                found.add(above)
                waiting.append(above)
    return found


class Graph:
    """A plan with the questions this module asks of it."""

    def __init__(self, side: Side) -> None:
        self.side = side
        self.plan = side.plan
        self.nodes = nodes_of(side.plan)
        self.order = order_of(side.plan)
        self.ups = upstream(self.nodes)
        self.report = next(n for n in side.plan["nodes"] if n["type"] in REPORT_TYPES)
        self.source = next(n for n in side.plan["nodes"] if n["type"] == "input_logs")
        self.models = [i for i in self.order if self.family(self.nodes[i]) == "model"]
        self.to_report = _reaching(self.ups, [self.report["id"]])
        self.to_model = _reaching(self.ups, self.models)
        self.place = {step: i for i, step in enumerate(self.order)}
        # The nearest step that every path from the log source to a step goes through.
        self.gate: dict[str, str | None] = {}
        for step in self.order:
            self.gate[step] = self._common(self.ups[step])

    @staticmethod
    def family(node: dict) -> str:
        """``model``: a step the box asks a model for."""
        kind = node["type"]
        if kind in ("classifier", "run_llm"):
            return "model"
        if kind == "filter_logs":
            return "model" if node["config"].get("mode") == "llm" else "filter"
        return kind

    def _common(self, steps: Sequence[str]) -> str | None:
        """The nearest step on every path from the log source to each of these."""
        found: str | None = steps[0] if steps else None
        for step in steps[1:]:
            other: str | None = step
            while found != other:
                if found is None or other is None:
                    return None
                if self.place[found] > self.place[other]:
                    found = self.gate[found]
                else:
                    other = self.gate[other]
        return found

    def passed(self, step: str, targets: Sequence[str]) -> bool:
        """Whether every path from the log source to each target goes through this step."""
        at = self._common(targets)
        while at is not None and at != step:
            at = self.gate[at]
        return at == step

    def number(self, step: str) -> int:
        return self.place[step] + 1

    def read(self, node: dict) -> list[tuple[str, dict | None, str]]:
        """Each input: its name, the step it reads and the type of what comes."""
        out = []
        for name, ref in node["inputs"].items():
            source = self.nodes.get(split_ref(ref)[0])
            port = output_port(source) if source else None
            out.append((name, source, port[1] if port else ""))
        return out

    def unit(self, node: dict) -> str:
        """What a model step judges one at a time: "session", "record" or "part of a session".

        For a list that a Python step makes, only that code decides. The word is then the
        plan's own (``group_by``), and the step's panel says so."""
        if node["type"] == "filter_logs":
            return node["config"]["llm"]["judge"]
        grouped = node["config"].get("group_by")
        source, given = self._list_input(node)
        if node["type"] == "classifier" and given == "LogRecords":
            return "record" if grouped == "record" else "part of a session"
        while given == "Items" and source is not None and source["type"] == "run_llm":
            source, given = self._list_input(source)
        if given == "LogRecords":  # a free step reads whole sessions
            return "session"
        if grouped is None:
            return "item"
        return "record" if grouped == "record" else "session"

    def _list_input(self, node: dict) -> tuple[dict | None, str]:
        lists = ("LogRecords", "Items")
        return next(((s, t) for _, s, t in self.read(node) if t in lists), (None, ""))


def short(unit: str) -> str:
    """The same thing at its second mention."""
    return "part" if unit == "part of a session" else unit


def units(unit: str) -> str:
    return f"{short(unit)}s"


# ---------------------------------------------------------------- Python, read and never run


@dataclass(frozen=True)
class Reading:
    """What a Python step's text says about itself."""

    docstring: str
    constants: tuple[tuple[str, str], ...]  # name, the literal as the source writes it
    computed: int  # names set some other way: read the code
    readable: bool = True


_UNREADABLE = (SyntaxError, ValueError, TypeError, RecursionError, MemoryError, OverflowError)


def _literal(node: ast.expr) -> bool:
    try:
        ast.literal_eval(node)
    except _UNREADABLE:
        return False
    return True


def _names(target: ast.expr) -> Iterable[str]:
    """Every name an assignment touches: ``a, b = ...``, and the ``a`` of ``a[0] = ...``."""
    return (n.id for n in ast.walk(target) if isinstance(n, ast.Name))


def _written(lines: Sequence[str], node: ast.expr) -> str:
    """The literal as the source writes it, with its line breaks."""
    own = [line.encode("utf-8", "replace") for line in lines[node.lineno - 1 : node.end_lineno]]
    own[-1] = own[-1][: node.end_col_offset]  # the end first: it may be the same line
    own[0] = own[0][node.col_offset :]
    return b"\n".join(own).decode("utf-8", "replace")


def _bound_inside(tree: ast.Module) -> set[str]:
    """Every name that something else than an assignment at module level binds: a parameter,
    an assignment, a loop or an import in a function, a comprehension. Such a name can stand
    for another value where the code uses it."""
    own = [t for n in tree.body if isinstance(n, ast.Assign) for t in n.targets]
    own += [n.target for n in tree.body if isinstance(n, ast.AnnAssign)]
    outside = {id(name) for target in own for name in ast.walk(target)}
    out: set[str] = set()
    for node in ast.walk(tree):
        if id(node) in outside:
            continue
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            out.add(node.id)
        elif isinstance(node, ast.Subscript | ast.Attribute) and not isinstance(node.ctx, ast.Load):
            out |= set(_names(node.value))
        elif isinstance(node, ast.arg):
            out.add(node.arg)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            out.add(node.name)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            out |= {(a.asname or a.name).split(".")[0] for a in node.names}
        elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and node.name:
            out.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            out.add(node.rest)
    return out


@lru_cache(maxsize=256)
def read_python(text: str) -> Reading:
    """The docstring and the constants. A constant is a name set once in the whole file, at
    module level, to a literal. Its value is never printed with ``repr``: the text of the
    source is shown."""
    try:
        tree = ast.parse(text)
        docstring = ast.get_docstring(tree) or ""
        found: dict[str, ast.expr | None] = {}
        touched: dict[str, int] = {}

        def touch(name: str, value: ast.expr | None = None) -> None:
            touched[name] = touched.get(name, 0) + 1
            found[name] = value

        other = _bound_inside(tree)
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        touch(target.id, node.value)
                    else:
                        for name in _names(target):
                            touch(name)
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                if isinstance(node.target, ast.Name):
                    touch(node.target.id, node.value)
                else:
                    for name in _names(node.target):
                        touch(name)
        lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        constants, computed = [], 0
        for name, value in found.items():
            if name in other or touched[name] > 1 or value is None or not _literal(value):
                computed += 1
            else:
                constants.append((name, _written(lines, value)))
    except _UNREADABLE:
        return Reading("", (), 0, readable=False)
    return Reading(docstring, tuple(constants), computed)


def constant(name: str, value: str) -> str:
    return f"{visible(name)} = {_literal_shown(value)}"


def _literal_shown(value: str) -> str:
    """Its first line when it has several."""
    first, more, _ = value.partition("\n")
    shown = visible(first.rstrip() + " ..." if more else first)
    return shown if len(shown) <= MAX_CONSTANT else shown[:MAX_CONSTANT].rstrip() + "..."


def _computed(reading: Reading, more: bool = True) -> str:
    """ "2 more are computed: read the code." """
    left = max(0, len(reading.constants) - MAX_CONSTANTS)
    out = []
    if left:
        out.append(f"{left} more {'is' if left == 1 else 'are'} not listed: read the code.")
    if reading.computed:
        word = "more " if more else ""
        verb = "is" if reading.computed == 1 else "are"
        out.append(f"{reading.computed} {word}{verb} computed: read the code.")
    return join(*out)


def _constants(reading: Reading) -> str:
    """ "Constants: A = 1, B = 2. 2 more are computed: read the code." """
    if not reading.readable:
        return "Snoopy could not read its constants."
    shown = [constant(*c) for c in reading.constants[:MAX_CONSTANTS]]
    if not shown:
        return f"Constants: {_computed(reading, more=False)}" if reading.computed else ""
    return join(f"Constants: {', '.join(shown)}.", _computed(reading))


def file_name(side: Side, step: str) -> str:
    """ "summary.py", or the whole path when two files of the plan have that name. A step
    written inside plan.yaml has no file."""
    path = side.version.steps.get(step)
    if path is None:
        return f"The code of {quoted(title_of(nodes_of(side.plan)[step]))}"
    name = PurePosixPath(path).name
    same = {p for p in side.version.steps.values() if PurePosixPath(p).name == name}
    return visible(path if len(same) > 1 else name)


# ---------------------------------------------------------------- parts of an item

Say = Callable[[str, Any, Any], str]  # name, old value, new value
MISSING: Any = object()


@dataclass(frozen=True)
class Part:
    """One setting: its name in words, where it is, its value, and how a change of it is
    told. ``say`` gets the name and both values, ``MISSING`` when a version lacks it."""

    name: str
    path: tuple[str, ...]
    value: Any
    say: Say

    @property
    def raw(self) -> bytes:
        return b"" if self.value is MISSING else _raw(self.value)


@dataclass(frozen=True)
class Item:
    key: str
    text: str
    detail: str
    quote: str | None
    parts: tuple[Part, ...]
    # Sentences worked out from the rest of the plan, such as what reaches this step. When
    # one is no longer true the item changed, though no part of it did.
    derived: tuple[str, ...] = ()
    step: str | None = None


def _raw(value: Any) -> bytes:
    """What two values are compared by. ``True == 1`` in Python: not here."""
    try:
        return canonical(value)
    except ValueError:
        return repr(value).encode("utf-8", "replace")


def same(one: Any, other: Any) -> bool:
    return _raw(one) == _raw(other)


def one_line(text: str) -> str:
    return " ".join(visible(text).split())


def apart(show: Callable[[Any], str], old: Any, new: Any) -> tuple[str, str]:
    """Two values that differ, shown so that they do not look the same. Two long texts are
    cut at the same place: when they differ after it, both begin shortly before that."""
    a, b = show(old), show(new)
    if a == b and isinstance(old, str) and isinstance(new, str):
        one, two = one_line(old), one_line(new)
        at = next((i for i, (x, y) in enumerate(zip(one, two, strict=False)) if x != y), None)
        start = max(0, (min(len(one), len(two)) if at is None else at) - BEFORE)
        a, b = (show(("..." if start else "") + text[start:]) for text in (one, two))
    if a == b:
        a += ", which differs in what is not shown: read plan.yaml"
    return a, b


def _was(show: Callable[[Any], str] = plain) -> Say:
    """ "the model (now X, was Y)" """

    def say(name: str, old: Any, new: Any) -> str:
        if old is MISSING or new is MISSING:
            before = "was not set" if old is MISSING else f"was {show(old)}"
            after = "now not set" if new is MISSING else f"now {show(new)}"
        else:
            shown = apart(show, old, new)
            before, after = f"was {shown[0]}", f"now {shown[1]}"
        return f"{name} ({after}, {before})"

    return say


def _choice(**words: str) -> Say:
    """``_was`` for a setting with a few values, each with its words."""
    return _was(lambda value: words.get(str(value), inline(value)))


def _text_change(name: str, old: Any, new: Any) -> str:
    """ "the instructions (2 lines added, 1 removed)" """
    if not isinstance(old, str) or not isinstance(new, str):
        return name
    return f"{name} ({_added_removed(old, new)})"


def _added_removed(old: str, new: str) -> str:
    added, removed = code.counts(old, new)
    return f"{display.plural(added, 'line')} added, {display.number(removed)} removed"


def _order_change(before: Iterable[Any], after: Iterable[Any], others: bool) -> list[str]:
    """Whether the entries that both lists have are in another order. ``others``: something
    else is said of the list too."""
    was, now = dict.fromkeys(before), dict.fromkeys(after)
    if [k for k in was if k in now] == [k for k in now if k in was]:
        return []
    return ["the ones that stay are in another order" if others else "in another order"]


def _list_change(show: Callable[[Any], str] = quoted) -> Say:
    """'the keywords (added "a", removed "b")'"""

    def say(name: str, old: Any, new: Any) -> str:
        before = {_raw(x): x for x in old} if isinstance(old, list) else {}
        after = {_raw(x): x for x in new} if isinstance(new, list) else {}
        times_before = Counter(map(_raw, old)) if before else Counter()
        times_after = Counter(map(_raw, new)) if after else Counter()
        added = {k: show(x) for k, x in after.items() if k not in before}
        removed = {k: show(x) for k, x in before.items() if k not in after}
        for k in added:
            for gone in removed:
                if added[k] == removed[gone]:
                    removed[gone], added[k] = apart(show, before[gone], after[k])
        said = [f"added {listed([*added.values()])}"] if added else []
        said += [f"removed {listed([*removed.values()])}"] if removed else []
        if any(times_before[k] != times_after[k] for k in before if k in after):
            said.append("an entry is repeated or no longer is")
        elif any(times_after[k] > 1 for k in added):
            said.append("an entry is repeated")
        said += _order_change(before, after, bool(said))
        return f"{name} ({'; '.join(said) or 'in another order'})"

    return say


def _get(value: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(value, dict) or key not in value:
            return MISSING
        value = value[key]
    return value


def _part(node: dict, name: str, path: str, say: Say | None = None) -> Part:
    """A setting of a step, by its dotted path under the step."""
    keys = path.split(".")
    return Part(name, ("nodes", node["id"], *keys), _get(node, *keys), say or _was())


# ---------------------------------------------------------------- the items


def _kind_list(kinds: Sequence[str], last: str = "and") -> str:
    return listed([KIND_NAMES.get(k, inline(k)) for k in KINDS if k in kinds], last)


def reads(kinds: Sequence[str]) -> tuple[str, str]:
    """ "requests only" and "Responses, tool calls and tool results are not read." """
    left = [k for k in KINDS if k not in kinds]
    if not left:
        return "every kind of record", ""
    return f"{_kind_list(kinds)} only", f"{sentence(_kind_list(left))} are not read."


def _keywords(node: dict) -> list[str]:
    """The keywords the box uses: it ignores an empty one (graph.select_records)."""
    return [k for k in node["config"]["filter"]["keywords"] if k]


def period(scope: dict) -> tuple[str, str]:
    """The dates the plan names, and what to say when the box does not enforce them. The box
    enforces a period only with both dates and at least one sender."""
    start, end = scope.get("window_start"), scope.get("window_end")
    if start and end:
        dates = f"{when(start)}, to {when(end)}"
        return dates, "" if scope["agents"] else NOT_ENFORCED
    if start or end:
        dates = f"from {when(start)}" if start else f"until {when(end)}"
        named = "a start" if start else "an end"
        return dates, f"The plan names only {named} for the period, so the box does not enforce it."
    return "", ""


def _source_items(graph: Graph) -> list[Item]:
    node = graph.source
    chosen = node["config"]["filter"]
    read, not_read = reads(chosen["kinds"])
    kind_names = _list_change(lambda k: KIND_NAMES.get(k, inline(k)))
    parts = (_part(node, "the kinds of record", "config.filter.kinds", kind_names),)
    found = [Item("kinds", f"The log source reads {read}.", not_read, None, parts)]
    if words := _keywords(node):
        shown = comma([quoted(w) for w in words])
        text = f"Only records that contain one of these words are read: {shown}."
        detail = "Capitals do not matter. A word also counts inside a longer one."
        parts = (_part(node, "the words", "config.filter.keywords", _list_change()),)
        found.append(Item("keywords", text, detail, None, parts))
    if sessions := chosen.get("sessions"):
        text = f"{sessions_named(sessions)} No other session is read."
        parts = (_part(node, "the sessions", "config.filter.sessions", _list_change()),)
        found.append(Item("sessions", text, "", None, parts))
    found.append(_logs_item(node))
    return found


def sessions_named(sessions: Sequence[str]) -> str:
    return f"The plan names {display.plural(len(sessions), 'session')}."


def _logs_item(node: dict) -> Item:
    cfg = node["config"]
    scope, source = cfg["input_scope"], inline(cfg["source"], 256)
    dates, not_enforced = period(scope)
    senders = scope["agents"]
    who = f"{display.plural(len(senders), 'sender')} named in the plan" if senders else ""
    enforced = bool(dates and not not_enforced)
    if enforced:
        text = f"Logs a run may read: {source}, {dates}, {who}."
        detail = "The box enforces the period and the senders."
    else:
        text = f"Logs a run may read: any period of {source}, {who or 'every sender'}."
        named = f"The period it names: {dates}." if dates else ""
        detail = join(not_enforced, named)
    scope_at = "config.input_scope"
    parts = (
        _part(node, "the source", "config.source", _was(quoted)),
        _part(node, "the start of the period", f"{scope_at}.window_start", _was(when)),
        _part(node, "the end of the period", f"{scope_at}.window_end", _was(when)),
        _part(node, "the senders", f"{scope_at}.agents", _list_change(inline)),
    )
    return Item("logs", text, detail, None, parts)


def rule_words(rule: dict) -> str:
    """One rule of a filter, as graph.rule_holds applies it."""
    field, op, value = rule.get("field"), rule.get("op"), rule.get("value")
    try:
        if field == "content":
            how = {
                "contains": "the text contains",
                "not_contains": "the text does not contain",
                "equals": "the text is exactly",
                "starts_with": "the text starts with",
                "ends_with": "the text ends with",
                "regex": "the text matches the pattern",
            }[op]
            case = " (capitals matter)" if rule.get("case_sensitive") else ""
            return f"{how} {quoted(value)}{case}"
        if field == "length":
            how = {"at_least": "at least", "at_most": "at most"}[op]
            return f"the text has {how} {display.plural(value, 'character')}"
        if field == "time":
            if op == "between":
                return f"the time is from {when(value[0])}, to before {when(value[1])}"
            if op == "before":
                return f"the time is before {when(value)}"
            return {"after": f"the time is {when(value)}, or later"}[op]
        name = {"kind": "kind", "agent": "sender", "session": "session"}[field]
        values = [inline(v) for v in value]
        if op == "in":
            return f"the {name} is {listed(values, 'or')}"
        verb = {"not_in": "is not" if len(values) == 1 else "is none of"}[op]
        return f"the {name} {verb} {listed(values)}"
    except (KeyError, TypeError, IndexError):
        return f"a rule Snoopy cannot put in words: {inline(plain(rule), 400)}"


def _filter_words(node: dict) -> str:
    cfg = node["config"]
    rules = [rule_words(rule) for rule in cfg["rules"]]
    if len(rules) == 1:
        verb = "drops records where" if cfg["exclude"] else "keeps only records where"
        return f"{verb} {rules[0]}."
    how = "every one of these" if cfg["match"] == "all" else "at least one of these"
    verb = "drops records that meet" if cfg["exclude"] else "keeps only records that meet"
    shown = "; ".join(rules[:MAX_LISTED])
    left = len(rules) - MAX_LISTED
    more = f"; and {display.plural(left, 'more rule')}: read plan.yaml" if left > 0 else ""
    return f"{verb} {how} {display.plural(len(rules), 'rule')}: {shown}{more}."


def _reach(graph: Graph, node: dict, targets: Sequence[str] = ()) -> tuple[str, ...]:
    """What the place of a step in the plan does to its sentence. A filter that the report
    does not read from filters nothing, and one on a branch filters that branch only.
    ``targets``: what should not be reached around the step, the report by default."""
    if node["id"] not in graph.to_report:
        return (DEAD,)
    return () if graph.passed(node["id"], targets or [graph.report["id"]]) else (AROUND,)


def _unsure(node: dict) -> str:
    llm = node["config"]["llm"]
    if llm.get("threshold") is None:
        return "The answer counts whatever the model's confidence."
    then = "kept" if llm["unsure"] == "keep" else "dropped"
    return (
        f"Below a confidence of {plain(llm['threshold'])} the answer is unsure and the"
        f" {llm['judge']} is {then}."
    )


def _model_parts(node: dict, at: str) -> list[Part]:
    return [
        _part(node, MODEL, f"{at}.model.id", _was(inline)),
        _part(node, "the temperature", f"{at}.model.temperature"),
        _part(node, "the longest answer, in tokens", f"{at}.model.max_output_tokens"),
    ]


def _filter_item(graph: Graph, node: dict) -> Item:
    cfg, name = node["config"], quoted(title_of(node))
    mode = _part(node, FILTER_MODE, "config.mode")
    if cfg["mode"] == "rules":
        text, detail, quote = f"The filter {name} {_filter_words(node)}", "", None
        dropped = _was(lambda value: "dropped" if value else "kept")
        parts = [
            mode,
            _part(node, "which rules must hold", "config.match", _was(inline)),
            _part(node, "a record that matches", "config.exclude", dropped),
            _part(node, "the rules", "config.rules", _list_change(rule_words)),
        ]
    else:
        llm = cfg["llm"]
        text = f"In {name} a model drops each {llm['judge']} that does not match."
        detail = join(
            f"The model is {inline(llm['model']['id'])}.",
            _unsure(node),
            f"A {llm['judge']} matches when the answer to this question is yes:",
        )
        quote = words_of(llm["question"])
        at = "config.llm"
        parts = [
            mode,
            *_model_parts(node, at),
            _part(node, "the question", f"{at}.question", _text_change),
            _part(node, "what it judges", f"{at}.judge", _was(inline)),
            _part(node, "the examples of yes", f"{at}.yes_examples", _list_change()),
            _part(node, "the examples of no", f"{at}.no_examples", _list_change()),
            _part(node, "the confidence cut-off", f"{at}.threshold"),
            _part(node, "an unsure answer", f"{at}.unsure", _choice(keep="kept", drop="dropped")),
        ]
    return Item(
        f"filter:{node['id']}",
        text,
        detail,
        quote,
        tuple(parts),
        _reach(graph, node),
        node["id"],
    )


def _combine_item(graph: Graph, node: dict) -> Item:
    def title(ref: Any) -> str:
        step = graph.nodes.get(split_ref(ref)[0]) if isinstance(ref, str) else None
        return quoted(title_of(step)) if step else quoted(ref)

    a, b = (title(node["inputs"].get(p, "")) for p in ("a", "b"))
    both = node["config"]["op"] == "and"
    text = (
        f"Only records in both {a} and {b} go on."
        if both
        else f"Records in either {a} or {b} go on."
    )
    parts = (
        _part(node, "how the lists join", "config.op", _choice(**{"and": "both", "or": "either"})),
        _part(node, "the first list", "inputs.a", _was(inline)),
        _part(node, "the second list", "inputs.b", _was(inline)),
    )
    derived = _reach(graph, node)
    return Item(f"combine:{node['id']}", text, "", None, parts, derived, node["id"])


CARRIED = {
    "LogRecords": "the records",
    "Items": "the items",
    "Classifications": "the labels",
    "Value": "the values",
}


def _python_role(graph: Graph, node: dict) -> str:
    """What a Python step is there for, as far as the plan's shape tells it."""
    step, out = node["id"], node["config"]["output"]
    carried = list(dict.fromkeys(CARRIED.get(kind, "") for _, _, kind in graph.read(node)))
    what = listed([c for c in carried if c]) or "its input"
    if step in graph.to_model:
        if out["type"] == "LogRecords":  # the box puts the run's own records back
            return "chooses which records the model reads."
        return f"rewrites {what} before the model reads them."
    if step not in graph.to_report:
        return f"reads {what}."
    if out["type"] == "LogRecords":
        return "chooses which records reach the report."
    if step in graph.ups[graph.report["id"]]:
        return f"turns {what} into the released values."
    return f"works on {what} before the report."


def _outputs(value: Any) -> list[str]:
    """ "sessions integer", or the name of what a step returns when it declares no field."""
    if not isinstance(value, dict):
        return []
    fields = value.get("fields") or {}
    if fields:
        return [f"{visible(name)} {kind}" for name, kind in fields.items()]
    return [str(value.get("name", ""))]


def _output_change(name: str, old: Any, new: Any) -> str:
    before, after = _outputs(old), _outputs(new)
    added = [x for x in after if x not in before]
    removed = [x for x in before if x not in after]
    said = [f"added {listed(added)}"] if added else []
    said += [f"removed {listed(removed)}"] if removed else []
    if not said:  # the name of the output or its type
        said = [f"now {_output_name(new)}, was {_output_name(old)}"]
    return f"{name} ({'; '.join(said)})"


def _output_name(value: Any) -> str:
    if not isinstance(value, dict):
        return "not set"
    return f"{inline(value.get('name'))}, {inline(value.get('type'))}"


def _python_item(graph: Graph, node: dict) -> Item:
    side, step = graph.side, node["id"]
    text, reading = node["config"]["code"], read_python(node["config"]["code"])
    # A step that prepares what a model reads: no other model may read around it.
    earlier = _reaching(graph.ups, [step]) if step in graph.to_model else set()
    models = [m for m in graph.models if m not in earlier] if step in graph.to_model else []
    lab = side.names["lab"]
    detail = join(
        f"{NOT_SUMMARISED} read the code ({lines_of(text)}).",
        _constants(reading),
        f"{lab} describes it:" if reading.docstring.strip() else "",
    )
    name = file_name(side, step)
    role = _python_role(graph, node)
    return Item(
        f"python:{step}",
        f"{name} {role}",
        detail,
        words_of(reading.docstring) or None,
        (
            _part(node, "the code", "config.code", _text_change),
            _part(node, "what it returns", "config.output", _output_change),
        ),
        (role, *_reach(graph, node, models)),
        step,
    )


def _labels(value: Any) -> dict[str, dict]:
    return {str(x.get("name")): x for x in value} if isinstance(value, list) else {}


def _labels_change(title: str, old: Any, new: Any) -> str:
    before, after = _labels(old), _labels(new)
    said = []
    for name in (n for n in after if n not in before):
        flag = ", a flagged label" if after[name].get("flag") else ""
        said.append(f"added {name}{flag}: {quoted(after[name].get('description', ''))}")
    if removed := [n for n in before if n not in after]:
        said.append(f"removed {listed(removed)}")
    for name in after:
        if name in before and _raw(before[name]) != _raw(after[name]):
            a, b = before[name], after[name]
            if a.get("description") != b.get("description"):
                was = quoted(a.get("description", ""))
                shown = apart(quoted, a.get("description", ""), b.get("description", ""))
                now = "" if shown[0] == was else f"now {shown[1]}, "
                said.append(f"the meaning of {name}, {now}was {shown[0]}")
            if a.get("flag") is not b.get("flag"):
                now = "now" if b.get("flag") else "no longer"
                said.append(f"{name} is {now} a flagged label")
    said += _order_change(before, after, bool(said))
    return f"{title} ({'; '.join(said) or 'in another order'})"


def _several(graph: Graph, node: dict) -> str:
    """The step's title before the sentence, when the plan has more than one model step."""
    return f"{quoted(title_of(node))}: " if len(graph.models) > 1 else ""


def _window_item(graph: Graph, node: dict) -> Item | None:
    if not any(kind == "LogRecords" for _, _, kind in graph.read(node)):
        return None  # group_by and window do nothing here: the rest compares them
    cfg = node["config"]
    if cfg["group_by"] == "record":
        text, detail = "The model reads one record at a time.", ""
    else:
        size = display.plural(cfg["window"], "record")
        text = f"The model reads up to {size} of a session at a time."
        detail = "A longer session is read in parts, and each part gets its own label."
    parts = (
        _part(node, "what is judged at a time", "config.group_by", _was(inline)),
        _part(node, "the records in a part", "config.window"),
    )
    return Item(
        f"window:{node['id']}",
        _several(graph, node) + text,
        detail,
        None,
        parts,
        (),
        node["id"],
    )


def _cutoff_item(graph: Graph, node: dict) -> Item:
    limit, unit = node["config"].get("threshold"), graph.unit(node)
    if limit is None:
        text, detail = f"No confidence cut-off: every {unit} gets a label.", ""
    else:
        shown = plain(limit)
        text = f"Confidence cut-off {shown}."
        then = f"Below {shown} the {short(unit)} is unsure."
        if limit == 0:
            then = f"No confidence is below 0, so every {short(unit)} gets a label."
        detail = f"The model gives each {unit} a label and a confidence from 0 to 1. {then}"
    return Item(
        f"cutoff:{node['id']}",
        _several(graph, node) + text,
        detail,
        None,
        (_part(node, "the confidence cut-off", "config.threshold"),),
        (f"What is labelled is a {unit}.",),
        node["id"],
    )


def _labels_item(graph: Graph, node: dict) -> Item:
    cfg = node["config"]
    parts, examples = _model_parts(node, "config"), _list_change()
    if node["type"] == "classifier":
        names = [label["name"] for label in cfg["labels"]]
        labels = f"{display.plural(len(names), 'label')} ({comma(names)})"
        if cfg["instructions"].strip():
            text = f"The model's instructions: {lines_of(cfg['instructions'])}, {labels}."
            detail = "They define what counts. Read them."
        else:
            text = f"The model gets no instructions, only {labels}."
            detail = "The labels and examples define what counts. Read them."
        seen = "whether later steps see the"
        parts += [
            _part(node, INSTRUCTIONS, "config.instructions", _text_change),
            _part(node, "the labels", "config.labels", _labels_change),
            _part(node, "the examples of a flagged label", "config.positive_examples", examples),
            _part(node, "the examples of no flagged label", "config.negative_examples", examples),
            _part(node, f"{seen} confidence", "config.output_contract.score", _was(_yes)),
            _part(node, f"{seen} record ids", "config.output_contract.evidence_ids", _was(_yes)),
        ]
    else:
        text = (
            f"The model's instructions: {lines_of(cfg['system_prompt'])}, and a request of"
            f" {lines_of(cfg['user_prompt'])}. {answers(graph, node)}."
        )
        detail = "They define what it answers. Read them."
        parts += [
            _part(node, INSTRUCTIONS, "config.system_prompt", _text_change),
            _part(node, "the request", "config.user_prompt", _text_change),
            _part(node, "what it returns", "config.output", _output_change),
        ]
    derived = (DEAD,) if node["id"] not in graph.to_report else ()
    return Item(
        f"labels:{node['id']}",
        _several(graph, node) + text,
        detail,
        None,
        tuple(parts),
        derived,
        node["id"],
    )


def _yes(value: Any) -> str:
    return "yes" if value else "no"


def answers(graph: Graph, node: dict) -> str:
    """How often a free step asks the model."""
    if node["config"]["output"]["type"] == "Items":
        return f"One answer per {graph.unit(node)}"
    return "One answer per run"


def not_covered(graph: Graph) -> tuple[list[str], list[str]]:
    """The values of a final report that its minimum does not reach. The box applies it to a
    value of type integer alone (graph.build_report): a count released as a number leaves
    exact, and a number that a step returns may be a count too."""
    node, counts, numbers = graph.report, [], []
    source = graph.nodes[split_ref(node["inputs"]["result"])[0]]
    for field in node["config"].get("fields", ()):
        if field["type"] == "number":
            kind, _ = resolve_report_path(graph.nodes, node, field.get("from", field["name"]))
            if kind == "integer":
                counts.append(field["name"])
            elif source["type"] != "classifier":  # whose numbers are no counts
                numbers.append(field["name"])
    return counts, numbers


def _are_exact(names: Sequence[str]) -> str:
    verb, they = ("is", "it is") if len(names) == 1 else ("are", "they are")
    return f"{listed(names)} {verb} not covered: {they} exact." if names else ""


def _report_items(graph: Graph) -> list[Item]:
    node, found = graph.report, []
    cfg = node["config"]
    records = node["type"] == "records_report"
    at = "config.min_count" if records else "config.privacy.min_count"
    least = _get(node, *at.split("."))
    if least is not MISSING and least > 1:
        if records:
            exact = [name for name in EXACT_COUNTS if name in _record_values(cfg)]
            text, detail = "", _are_exact(exact)
        else:
            counts, numbers = not_covered(graph)
            text = f", except {comma(counts)}" if counts else ""
            only = f"The minimum covers whole-number values only: {listed(numbers)}"
            only += " is exact." if len(numbers) == 1 else " are exact."
            detail = join(_are_exact(counts), only if numbers else "")
        text = f"A count below {plain(least)} is reported as 0{text}."
        parts = (_part(node, "the smallest count shown", at),)
        found.append(Item("minimum", text, detail, None, parts, (detail,) if detail else ()))
    if records and cfg["include_records"]:
        rc = cfg["records"]
        with_text = "content" in rc["fields"]
        one = rc["max_records"] == 1
        cut = f"cut to {display.plural(rc['max_content_chars'], 'character')}"
        if not one:
            cut = f"each {cut}"
        if not with_text:
            cut = f"without {'its' if one else 'their'} text"
        most = display.plural(rc["max_records"], "record")
        text = f"At most {most} {'leaves' if one else 'leave'}, {cut}."
        detail = (
            "They are the first that reach the report. Fewer leave when the result would pass"
            f" {display.number(cfg['max_result_bytes'])} bytes."
        )
        parts = (
            _part(node, "the most records", "config.records.max_records"),
            _part(node, "the most characters of a record", "config.records.max_content_chars"),
            _part(node, "the largest result, in bytes", "config.max_result_bytes"),
        )
        leaves_too = "The text of a record leaves." if with_text else "No text of a record leaves."
        found.append(Item("cut", text, detail, None, parts, (leaves_too,)))
    return found


def items(side: Side) -> tuple[Item, ...]:
    """What the result leaves out: the log source, each step in order, then the report."""
    graph = Graph(side)
    found = _source_items(graph)
    for step in graph.order:
        node = graph.nodes[step]
        kind = node["type"]
        if kind == "filter_logs":
            found.append(_filter_item(graph, node))
        elif kind == "combine_logs":
            found.append(_combine_item(graph, node))
        elif kind == "run_python":
            found.append(_python_item(graph, node))
        elif kind == "classifier":
            if window := _window_item(graph, node):
                found.append(window)
            found += [_cutoff_item(graph, node), _labels_item(graph, node)]
        elif kind == "run_llm":
            found.append(_labels_item(graph, node))
    return tuple(found + _report_items(graph))


# ---------------------------------------------------------------- what leaves the box


def _record_values(cfg: dict) -> list[str]:
    names = list(cfg["metadata"])
    return names + ["records_total", "records_included", "records"] * bool(cfg["include_records"])


def leaves(side: Side) -> Leaves:
    """Every released value in the plan's order, and what the lead line may claim."""
    report = next(n for n in side.plan["nodes"] if n["type"] in REPORT_TYPES)
    parts = side.bundle.config["output_schema"]["properties"]
    total = capacity(side.bundle.config)
    rows, notes = [], []

    def row(name: str, kind: str, meaning: str, source: str = "") -> LeaveRow:
        # The whole result has a size limit, so no value says more than that either.
        bits = min(check_schema(parts[name]), total)
        text = words_of(meaning.strip())
        read = f"It is read from {inline(source)}." if source not in ("", name) else None
        return LeaveRow(text or name, bool(text), name, kind, bits, "", read)

    if report["type"] == "final_report":
        fields = report["config"]["fields"]
        rows = [
            row(f["name"], f["type"], f.get("description", ""), f.get("from", "")) for f in fields
        ]
        texts = [f["name"] for f in fields if f["type"] == "string"]
        if texts:
            notes.append(f"Free text leaves the box: {comma(texts)}.")
        return Leaves(tuple(rows), total, bool(texts), False, tuple(notes))

    cfg = report["config"]
    found = released(side.plan)
    if found is None:
        raise ValueError("a plan the box accepts has a report")
    rows = [row(f["name"], f["type"], sentence(f["meaning"])) for f in found["fields"]]
    fields = cfg["records"]["fields"] if cfg["include_records"] else []
    if disclosed := discloses_records(side.plan):
        notes.append(disclosed)
    if "agent_ids" in cfg["metadata"] or "agent_id" in fields:
        notes.append("Sender names leave the box.")
    return Leaves(tuple(rows), total, "content" in fields, bool(fields), tuple(notes))


def lead(now: Leaves, new_values: int = 0) -> str:
    """ "4 values per run, 1 new. No free text, no records." Only what is true is claimed."""
    new = f", {new_values} new" if new_values else ""
    return join(f"{display.plural(len(now.values), 'value')} per run{new}.", never_leaves(now))


def never_leaves(now: Leaves) -> str:
    """ "No free text, no records.", or what of it is true, and what does leave."""
    if not now.free_text and not now.records:
        return join("No free text, no records.", *now.notes)
    if not now.free_text:
        return join("No free text.", *now.notes)
    return join(*now.notes, "" if now.records else "No records.")


def meanings_note(side: Side) -> str:
    """Whose words the meanings are. A records report has none of the lab's."""
    if any(n["type"] == "records_report" for n in side.plan["nodes"]):
        return "Meanings are Snoopy's words: this kind of report has no descriptions in the plan."
    return f"Meanings are {possessive(side.names['lab'])} words, signed with the plan."


# ---------------------------------------------------------------- two versions, value by value


def _row_parts(side: Side) -> dict[str, dict[tuple[str, ...], Any]]:
    """The settings behind each released value: path to value."""
    report = next(n for n in side.plan["nodes"] if n["type"] in REPORT_TYPES)
    at, cfg = ("nodes", report["id"], "config"), report["config"]
    out: dict[str, dict[tuple[str, ...], Any]] = {}
    if report["type"] == "final_report":
        for field in cfg["fields"]:
            out[field["name"]] = {
                (*at, "fields", field["name"], key): value for key, value in field.items()
            }
        return out
    for name in cfg["metadata"]:
        out[name] = {(*at, "metadata", name): True}
    if cfg["include_records"]:
        out["records_total"] = out["records_included"] = {(*at, "include_records"): True}
        out["records"] = {(*at, "records", "fields", f): True for f in cfg["records"]["fields"]}
    return out


def _alike(path: tuple[str, ...], row: LeaveRow, old: dict, new: dict) -> bool:
    """Whether one setting of a value means the same in both versions, though one of them may
    not write it: without ``from`` a value is read from its own name."""
    unwritten = {"from": row.name, "description": ""}.get(path[-1])
    a, b = old.get(path, unwritten), new.get(path, unwritten)
    return a is not None and b is not None and _raw(a) == _raw(b)


def _field(side: Side, name: str) -> dict:
    """The effective settings of one value of a final report. No ``from``: its own name."""
    report = next(n for n in side.plan["nodes"] if n["type"] in REPORT_TYPES)
    if report["type"] != "final_report":
        return {"from": "", "kind": report["type"]}
    field = next(f for f in report["config"]["fields"] if f["name"] == name)
    return {"from": field.get("from", name), "kind": report["type"]}


def _compare_row(old: Side, new: Side, before: LeaveRow, now: LeaveRow) -> LeaveRow:
    """``now`` with its chip and what it was. The descriptions are compared as the plan has
    them, not as they are shown."""
    then, today = _field(old, now.name), _field(new, now.name)
    typed = before.type != now.type
    described = _description(old, before) != _description(new, now)
    moved = then != today
    if not (typed or described or moved):
        return now
    said = []
    if typed:
        said.append(ended(before.type))
    if described:
        text = before.meaning if before.has_meaning else "no meaning given"
        if before.has_meaning and text == now.meaning:
            text = "the same as far as it is shown: read plan.yaml"
        said.append(ended(text) if typed or moved else text)
    if moved and not (then["from"] and today["from"]):
        origin = "another kind of report."
        said.append(sentence(origin) if said else origin)
    was = f"Was: {' '.join(said)}" if said else ""
    if moved and then["from"] and today["from"]:
        was = join(was, f"Now read from {inline(today['from'])}, was read from")
        was += f" {inline(then['from'])}."
    chip = "type changed" if typed else "meaning changed" if described else "source changed"
    return replace(now, chip=chip, was=was)


def _description(side: Side, row: LeaveRow) -> str:
    report = next(n for n in side.plan["nodes"] if n["type"] in REPORT_TYPES)
    if report["type"] != "final_report":
        return row.meaning
    field = next(f for f in report["config"]["fields"] if f["name"] == row.name)
    return field.get("description", "")


# ---------------------------------------------------------------- two versions, item by item


def _changed_parts(old: Item, new: Item) -> list[str]:
    """A phrase for each part that differs, in the new item's order, then those it lost."""
    before = {part.name: part for part in old.parts}
    after = {part.name: part for part in new.parts}
    said = []
    for name, part in {**after, **{k: v for k, v in before.items() if k not in after}}.items():
        a = before.get(name, replace(part, value=MISSING))
        b = after.get(name, replace(part, value=MISSING))
        if a.raw != b.raw:
            said.append(part.say(part.name, a.value, b.value))
    return said


def _no_longer(old: Item, new: Item) -> str:
    return join(*(f"No longer true: {ended(d)}" for d in old.derived if d not in new.derived))


def _same_item(old: Item, new: Item) -> bool:
    return not _changed_parts(old, new) and set(old.derived) == set(new.derived)


def _reached(item: Item, before: Item | None = None) -> list[str]:
    """Whether the report comes from this step, marked when that was not so ``before``."""
    fresh = () if before is None else [d for d in item.derived if d not in before.derived]
    found = [d for d in item.derived if d in (DEAD, AROUND)]
    return [f"{NOW_TRUE} {d}" if d in fresh else d for d in found]


def _view(
    item: Item,
    chip: Literal["", "changed", "new", "removed"] = "",
    before: Item | None = None,
) -> LeftOut:
    detail = item.detail
    reach = _reached(item, before)
    if reach:  # before the author's words, which the last sentence introduces
        detail = join(*reach, detail)
    return LeftOut(item.key, item.text, detail, item.quote, chip)


def _changed_item(
    old: Side, new: Side, before: Item, now: Item, rows: Sequence[LeaveRow]
) -> LeftOut:
    kind = now.key.split(":")[0]
    if kind == "cutoff":
        return _changed_cutoff(before, now)
    if kind == "python":
        return _changed_python(old, new, before, now, rows)
    said = _changed_parts(before, now)
    if kind == "filter" and any(p.startswith(f"{FILTER_MODE} (") for p in said):
        said = []  # nearly every part differs: say what it was in one sentence
        what = f"It worked another way. Was: {before.text}"
        if before.quote:
            what = join(what, f"Its question was: {quoted(before.quote, 400)}")
    else:
        what = f"Changed: {'; '.join(said)}." if said else ""
    text = now.text
    if kind == "labels" and said and said[0].startswith(f"{MODEL} ("):
        a, b = (next(p.value for p in i.parts if p.name == MODEL) for i in (before, now))
        text = f"The model changed: {inline(b)}, was {inline(a)}. {now.text}"
        said = said[1:]
        what = f"Also changed: {'; '.join(said)}." if said else ""
    view = replace(_view(now, "changed", before), text=text)
    if kind == "minimum" and set(now.derived) - set(before.derived):
        view = replace(view, detail=f"{NOW_TRUE} {view.detail}")
    gone = _no_longer(before, now)
    fresh = [f"{NOW_TRUE} {d}" for d in now.derived if d not in before.derived and d in _NEWS]
    model = text.removesuffix(now.text).strip()
    change = tuple(x for x in (model, what, gone, *fresh) if x)
    return replace(view, detail=join(what, gone, view.detail), change=change)


_NEWS = (DEAD, AROUND)


def _changed_cutoff(before: Item, now: Item) -> LeftOut:
    a, b = before.parts[0].value, now.parts[0].value
    view = _view(now, "changed", before)
    gone = _no_longer(before, now)
    if before.parts[0].raw == now.parts[0].raw:
        return replace(view, detail=join(gone, view.detail), change=(gone,))
    prefix = now.text.split("Confidence cut-off")[0] if "Confidence cut-off" in now.text else ""
    unit = now.derived[0].removeprefix("What is labelled is a ").removesuffix(".")
    many = units(unit)
    if b is MISSING:
        text = now.text.replace("No confidence cut-off:", f"No confidence cut-off, was {plain(a)}:")
        expect = f"Expect no unsure {many}."
        change = tuple(x for x in (expect, gone) if x)
        return replace(view, text=text, detail=join(gone, expect), change=change)
    if a is MISSING:
        text = f"{prefix}Confidence cut-off {plain(b)}, before there was none."
        expect = f"Expect unsure {many}." if b > 0 else ""
    else:
        text = f"{prefix}Confidence cut-off {plain(a)}, now {plain(b)}."
        expect = f"Expect {'more' if b > a else 'fewer'} unsure {many}."
    change = tuple(x for x in (expect, gone) if x)
    return replace(view, text=text, detail=join(view.detail, expect, gone), change=change)


def _changed_python(
    old: Side, new: Side, before: Item, now: Item, rows: Sequence[LeaveRow]
) -> LeftOut:
    code_was, code_now = before.parts[0].value, now.parts[0].value
    step = now.step or ""
    name, name_was = file_name(new, step), file_name(old, step)
    view = _view(now, "changed", before)
    moved = now.derived[0] != before.derived[0]
    role = now.text if moved else ""
    lost = [d for d in before.derived[1:] if d not in now.derived]
    gone = join(f"Was: {before.text}" if moved else "", *(f"No longer true: {d}" for d in lost))
    reach = join(*_reached(now, before))
    returns = sentence(ended(told)) if (told := _returns_change(before, now, rows)) else ""
    fresh = tuple(f"{NOW_TRUE} {d}" for d in now.derived if d not in before.derived and d in _NEWS)
    if code_was == code_now:
        change = (*(x for x in (returns, gone) if x), *fresh)
        return replace(view, detail=join(returns, gone, view.detail), change=change)
    renamed = f" (was {name_was})" if name != name_was else ""
    a, b = read_python(code_was), read_python(code_now)
    described = a.docstring != b.docstring
    if described and b.docstring.strip():
        words, quote = f"{new.names['lab']} now describes it:", now.quote
    else:
        words = f"{new.names['lab']} no longer describes it." if described else ""
        quote = None
    constants = _constants_change(a, b)
    about = f"{new.names['lab']} describes it in other words now." if described and quote else words
    was_named = f"It was {name_was}." if renamed else ""
    change = (*(x for x in (role, was_named, gone, constants, returns, about) if x), *fresh)
    return replace(
        view,
        change=change,
        text=f"{name}{renamed} changed ({_added_removed(code_was, code_now)}).",
        detail=join(
            reach,
            role,
            gone,
            f"{NOT_SUMMARISED} read the diff.",
            constants,
            returns,
            words,
        ),
        quote=quote,
    )


def _constants_change(old: Reading, new: Reading) -> str:
    """The constants whose text differs: "LIMIT = 0.5, was 0.10." """
    before, after = dict(old.constants), dict(new.constants)
    said = []
    for name, value in after.items():
        if name not in before:
            said.append(f"New constant: {constant(name, value)}.")
        elif before[name] != value and "\n" in before[name] + value:
            said.append(f"Constant {visible(name)} changed (several lines): read the diff.")
        elif before[name] != value:
            was, now = apart(_literal_shown, before[name], value)
            said.append(f"Constant {visible(name)} = {now}, was {was}.")
    said += [f"{visible(name)} is no longer a constant." for name in before if name not in after]
    left = len(said) - MAX_CONSTANTS
    more = f"{left} more constants changed." if left > 0 else ""
    return join(*said[:MAX_CONSTANTS], more)


def _returns_change(before: Item, now: Item, rows: Sequence[LeaveRow]) -> str:
    """What a step returns, when that changed. Left out only when each field that changed is a
    released value already listed as changed under the same name."""
    a, b = before.parts[1], now.parts[1]
    if a.raw == b.raw:
        return ""
    old, new = dict(a.value), dict(b.value)
    fields_was, fields_now = old.pop("fields"), new.pop("fields")
    changed = {
        name for name in (*fields_was, *fields_now) if fields_was.get(name) != fields_now.get(name)
    }
    told = {row.name for row in rows if row.chip in ("new", "removed", "type changed")}
    if old == new and changed <= told:
        return ""
    return b.say(b.name, a.value, b.value)


# ---------------------------------------------------------------- everything else


def _flat(value: Any, at: tuple[str, ...], out: dict[tuple[str, ...], Any]) -> None:
    if isinstance(value, dict) and value:
        for key, inner in value.items():
            _flat(inner, (*at, str(key)), out)
    else:
        out[at] = value


def _everything(plan: dict) -> tuple[dict[tuple[str, ...], Any], dict[tuple[str, ...], list[str]]]:
    """Every setting of a plan by path, with steps, released values and released facts by
    name instead of position; and beside it the order of each such list."""
    out: dict[tuple[str, ...], Any] = {}
    orders: dict[tuple[str, ...], list[str]] = {}

    def named(values: list, at: tuple[str, ...], name: Callable[[Any], str]) -> None:
        orders[at] = []
        for i, value in enumerate(values):
            key = name(value)
            if key in orders[at]:  # no plan the box accepts: still not lost
                key = f"{key}#{i}"
            orders[at].append(key)
            _flat(value if isinstance(value, dict) else True, (*at, key), out)

    _flat({k: v for k, v in plan.items() if k != "nodes"}, (), out)
    named(plan["nodes"], ("nodes",), lambda n: str(n.get("id")))
    for node, key in zip(plan["nodes"], orders[("nodes",)], strict=True):
        at = ("nodes", key, "config")
        if node.get("type") == "final_report":
            fields = out.pop((*at, "fields"))
            named(fields, (*at, "fields"), lambda f: str(f.get("name")))
        elif node.get("type") == "records_report":
            named(out.pop((*at, "metadata")), (*at, "metadata"), str)
            if (*at, "records", "fields") in out:
                fields = out.pop((*at, "records", "fields"))
                named(fields, (*at, "records", "fields"), str)
    return out, orders


SETTINGS = {
    ("title",): "the plan's title",
    ("description",): "the plan's description",
    ("version",): "the plan's format",
    ("plan_id",): "the plan's id",
}
STEP_SETTINGS = {
    ("title",): "the title of {step}",
    ("type",): "the kind of step of {step}",
    ("config", "privacy", "allow_free_text"): "whether {step} may release free text",
    ("config", "privacy", "max_result_bytes"): "the largest result of {step}, in bytes",
    ("config", "max_result_bytes"): "the largest result of {step}, in bytes",
    ("config", "privacy", "min_count"): "the smallest count {step} shows",
    ("config", "min_count"): "the smallest count {step} shows",
}
# Settings the box reads and does not use in this place.
UNUSED = {
    ("config", "max_records"): "max_records of {step} (the box ignores it)",
    ("config", "group_by"): "group_by of {step} (not used: a step before it makes the list)",
    ("config", "window"): "window of {step} (not used: a step before it makes the list)",
}


def _shown(value: Any) -> str:
    if isinstance(value, str):
        return quoted(value)
    if isinstance(value, bool):
        return _yes(value)
    return inline(plain(value))


def _name_setting(path: tuple[str, ...], old: Any, new: Any, sides: tuple[dict, dict]) -> str:
    """One difference in words. A path with no words of its own is named as the path."""
    if path in SETTINGS:
        return _was(_shown)(SETTINGS[path], old, new)
    if path[0] == "limits":
        return f"{'.'.join(path)} (the box ignores it)"
    if path[0] == "nodes" and len(path) > 2:
        step, rest = path[1], path[2:]
        title = quoted(title_of(sides[1].get(step) or sides[0].get(step)))
        if rest in UNUSED:
            return UNUSED[rest].format(step=title)
        if rest in STEP_SETTINGS:
            return _was(_shown)(STEP_SETTINGS[rest].format(step=title), old, new)
        if rest[0] == "inputs":

            def read(ref: Any, nodes: dict) -> str:
                source = nodes.get(split_ref(ref)[0]) if isinstance(ref, str) else None
                return f"{quoted(title_of(source))} ({inline(ref)})" if source else "nothing"

            return (
                f"what {title} reads as {'.'.join(rest[1:]) or 'input'}"
                f" (now {read(new, sides[1])}, was {read(old, sides[0])})"
            )
    return inline(".".join(path), 300)


def _other(old: Side, new: Side, told: set[tuple[str, ...]]) -> LeftOut | None:
    """The differences that no item and no value names. ``told``: the paths they name, in
    either version."""
    (before, orders_was), (after, orders_now) = _everything(old.plan), _everything(new.plan)

    def is_told(path: tuple[str, ...]) -> bool:
        return any(path[:i] in told for i in range(1, len(path) + 1))

    sides = (nodes_of(old.plan), nodes_of(new.plan))
    said: list[str] = []
    alone: set[str] = set()
    for step in dict.fromkeys((*sides[1], *sides[0])):
        if (step in sides[0]) != (step in sides[1]):
            alone.add(step)
            node = (sides[1].get(step) or sides[0].get(step)) or {}
            what = "a new step" if step in sides[1] else "a step that is gone"
            kind = step_kind(node)
            said.append(f"{what}, {quoted(title_of(node))} ({kind})")
    for path in dict.fromkeys((*after, *before)):
        a, b = before.get(path, MISSING), after.get(path, MISSING)
        if path[0] == "nodes" and path[1] in alone:
            continue
        differs = a is MISSING or b is MISSING or _raw(a) != _raw(b)
        if differs and not is_told(path):
            said.append(_name_setting(path, a, b, sides))
    for at in dict.fromkeys((*orders_now, *orders_was)):
        a, b = orders_was.get(at, []), orders_now.get(at, [])
        if [x for x in a if x in b] != [x for x in b if x in a]:
            if at == ("nodes",):
                said.append("the order of the steps")
            elif at[-2:] == ("records", "fields"):
                said.append("the order of the fields of a record")
            else:
                said.append("the order of the released values")
    if not said:
        return None
    said = list(dict.fromkeys(said))
    left = len(said) - MAX_LISTED
    more = f"; and {display.number(left)} more" if left > 0 else ""
    return _other_item(f"Changed: {'; '.join(said[:MAX_LISTED])}{more}.")


def _other_item(detail: str) -> LeftOut:
    return LeftOut(
        "other",
        "Other parts of the plan changed. Read plan.yaml.",
        detail,
        None,
        "changed",
        (detail,),
    )


def compare(old: Side | None, new: Side) -> Change:
    """``old`` None: list everything, with no chip."""
    now, found = leaves(new), items(new)
    if old is None:
        return Change(now.values, (), tuple(_view(i) for i in found), (), now, None, 0)

    then, had = leaves(old), items(old)
    told: set[tuple[str, ...]] = set()

    # The released values, by name.
    parts_was, parts_now = _row_parts(old), _row_parts(new)
    before = {row.name: row for row in then.values}
    changed: list[LeaveRow] = []
    same: list[LeaveRow] = []
    for row in now.values:
        if row.name not in before:
            changed.append(replace(row, chip="new"))
        else:
            row = _compare_row(old, new, before[row.name], row)
            (changed if row.chip else same).append(row)
    present = {row.name for row in now.values}
    changed += [replace(r, chip="removed") for r in then.values if r.name not in present]
    for row in changed:
        a, b = parts_was.get(row.name, {}), parts_now.get(row.name, {})
        # A setting that means the same and is written another way stays for ``_other``.
        told |= {p for p in (*a, *b) if row.chip in ("new", "removed") or not _alike(p, row, a, b)}

    # The items, by key.
    by_key = {item.key: item for item in had}
    out: list[LeftOut] = []
    out_same: list[LeftOut] = []
    for item in found:
        past = by_key.pop(item.key, None)
        told |= {part.path for part in item.parts}
        if past is None:
            out.append(_view(item, "new"))
            continue
        told |= {part.path for part in past.parts}
        if _same_item(past, item):
            out_same.append(_view(item))
        else:
            out.append(_changed_item(old, new, past, item, changed))
    for item in by_key.values():
        told |= {part.path for part in item.parts}
        out.append(_view(item, "removed"))

    if other := _other(old, new, told):
        out.append(other)
    elif not changed and not out and old.bundle.digest != new.bundle.digest:
        # Never reached by a plan this module reads correctly. If it is, say so.
        out.append(_other_item("The two files differ, and Snoopy could not name the difference."))
    return Change(
        tuple(changed),
        tuple(same),
        tuple(out),
        tuple(out_same),
        now,
        then.bits,
        sum(1 for row in changed if row.chip == "new"),
    )


# ---------------------------------------------------------------- one step


def step_kind(node: dict) -> str:
    if node.get("type") == "filter_logs":
        return "Model filter" if node["config"].get("mode") == "llm" else "Filter"
    return STEP_KINDS.get(node.get("type", ""), "Step")


def _input_fact(graph: Graph, node: dict) -> Fact:
    inputs = graph.read(node)
    if len(inputs) == 1:
        name, source, _ = inputs[0]
        return Fact("Reads", (name,), True, f"from step {graph.number(source['id'])}")
    note = ", ".join(f"{name} from step {graph.number(s['id'])}" for name, s, _ in inputs)
    return Fact("Reads", tuple(name for name, _, _ in inputs), True, note)


def _cutoff_note(limit: Any, unit: str) -> str:
    return "" if limit == 0 else f'Below it a {unit} counts as unsure. The code calls it "abstain".'


def _some(values: Sequence[str], limit: int = 100) -> tuple[tuple[str, ...], str]:
    left = len(values) - limit
    note = f"{display.number(left)} more: read plan.yaml." if left > 0 else ""
    return tuple(visible(v) for v in values[:limit]), note


def _source_facts(node: dict) -> tuple[Fact, ...]:
    cfg = node["config"]
    read, _ = reads(cfg["filter"]["kinds"])
    dates, not_enforced = period(cfg["input_scope"])
    facts = [
        Fact("Source", (visible(cfg["source"]),), code=True),
        Fact("Reads", (sentence(read),)),
    ]
    words, more = _some(_keywords(node))
    facts.append(Fact("Keywords", words, True, more) if words else Fact("Keywords", ("None",)))
    sessions, more = _some(cfg["filter"].get("sessions") or [])
    facts.append(
        Fact("Sessions", sessions, True, more) if sessions else Fact("Sessions", ("Every session",))
    )
    senders, more = _some(cfg["input_scope"]["agents"])
    if senders:
        facts.append(Fact("Senders", senders, True, more))
    if dates:
        note = not_enforced or "The box enforces it."
        facts.append(Fact("Period", (sentence(dates),), note=note))
    else:
        facts.append(Fact("Period", ("Chosen for each run",)))
    return tuple(facts)


def _returned(graph: Graph, node: dict) -> tuple[str, ...]:
    """What a step returns, in the report's order for what the report reads: plan.json holds
    the declared fields by name, so their first order is not known."""
    output = dict(node["config"]["output"])
    report = graph.report
    if (
        output["fields"]
        and report["type"] == "final_report"
        and node["id"] in graph.ups[report["id"]]
    ):
        read = [f.get("from", f["name"]) for f in report["config"]["fields"]]
        fields = output["fields"]
        output["fields"] = {k: fields[k] for k in (*read, *fields) if k in fields}
    return tuple(_outputs(output))


def _source_file(side: Side, node: dict) -> FileView:
    """The step's code as the signed plan holds it."""
    text = node["config"]["code"]
    path = side.version.steps.get(node["id"])
    name = path or "plan.yaml"
    note = lines_of(text) + ("" if path else ", written inside plan.yaml")
    return FileView(
        path=visible(name),
        anchor=code.anchor(path or f"step-{node['id']}"),
        kind="source",
        note=note,
        changed=False,
        open=True,
        diff=False,
        hunks=code.whole(text, path or "step.py"),
        text=text,
        download=None,
        comment_action=None,
    )


def _example_facts(node: dict) -> tuple[Fact, ...]:
    cfg = node["config"]
    flagged = [label["name"] for label in cfg["labels"] if label["flag"]]
    others = [label["name"] for label in cfg["labels"] if not label["flag"]]

    def facts(names: list[str], texts: list[str], none: str) -> list[Fact]:
        head = f"Example of {listed(names, 'or') or none}"
        return [Fact(head, (visible(text),)) for text in texts]

    return tuple(
        facts(flagged, cfg["positive_examples"], "a flagged label")
        + facts(others, cfg["negative_examples"], "no flagged label")
    )


def _model_fact(settings: dict) -> Fact:
    note = f"temperature {plain(settings['temperature'])}"
    return Fact("Model", (visible(settings["id"]),), True, note)


def _python_panel(graph: Graph, node: dict, empty: StepPanel) -> StepPanel:
    side, lab = graph.side, graph.side.names["lab"]
    reading = read_python(node["config"]["code"])
    described = bool(reading.docstring.strip())
    facts = [
        _input_fact(graph, node),
        Fact("Returns", _returned(graph, node), code=True),
    ]
    shown = tuple(constant(*c) for c in reading.constants[:MAX_CONSTANTS])
    if shown:
        facts.append(Fact("Constants", shown, True, _computed(reading)))
    elif reading.computed:
        facts.append(Fact("Constants", (sentence(_computed(reading, more=False)),)))
    return replace(
        empty,
        body="python",
        described_by=(
            f"{lab} describes it:" if described else f"{lab} gives no description. Read the code."
        ),
        description=words_of(reading.docstring) if described else None,
        facts=tuple(facts),
        file=_source_file(side, node),
        notes=(NOT_RUN,),
    )


def _classifier_panel(graph: Graph, node: dict, empty: StepPanel) -> StepPanel:
    cfg, unit = node["config"], graph.unit(node)
    limit = cfg.get("threshold")
    facts = [_model_fact(cfg["model"]), _input_fact(graph, node)]
    window = _window_item(graph, node)
    if window:
        one = cfg["group_by"] == "record"
        size = display.plural(cfg["window"], "record")
        facts.append(Fact("At a time", ("One record" if one else f"Up to {size} of a session",)))
    if limit is None:
        facts.append(Fact("Confidence cut-off", ("None",), note=f"Every {unit} gets a label."))
    else:
        facts.append(Fact("Confidence cut-off", (plain(limit),), note=_cutoff_note(limit, unit)))
    notes = [BOX_WRITES_PROMPT]
    maker = next((s for _, s, _ in graph.read(node)), None)
    if maker is not None and maker["type"] == "run_python":
        notes.append(
            f"{file_name(graph.side, maker['id'])} decides what the model reads at a time."
            f" The plan calls it a {cfg['group_by']}."
        )
    return replace(
        empty,
        body="model",
        facts=tuple(facts),
        instructions=visible(cfg["instructions"]),
        labels=tuple(Fact(x["name"], (visible(x["description"]),)) for x in cfg["labels"]),
        examples=_example_facts(node),
        notes=tuple(notes),
    )


def _free_panel(graph: Graph, node: dict, empty: StepPanel) -> StepPanel:
    cfg = node["config"]
    many = cfg["output"]["type"] == "Items"
    asked = f"Asked for each {graph.unit(node)}" if many else "Asked once per run"
    return replace(
        empty,
        body="model",
        described_by=f"{graph.side.names['lab']} gives no description. Read the instructions.",
        facts=(
            _model_fact(cfg["model"]),
            _input_fact(graph, node),
            Fact(asked, (visible(cfg["user_prompt"]),)),
            Fact("Returns", _returned(graph, node), code=True),
        ),
        instructions=visible(cfg["system_prompt"]),
    )


def _filter_panel(graph: Graph, node: dict, empty: StepPanel) -> StepPanel:
    cfg = node["config"]
    reads = _input_fact(graph, node)
    if cfg["mode"] == "rules":
        rules = tuple(rule_words(rule) for rule in cfg["rules"])
        every = cfg["match"] == "all"
        if len(rules) == 1:
            must = "This must be true."
        elif len(rules) == 2:
            must = "Both must be true." if every else "One must be true."
        else:
            must = "All must be true." if every else "One must be true."
        rest = "Everything else is kept." if cfg["exclude"] else "Everything else is dropped."
        rule = Fact("Drops" if cfg["exclude"] else "Keeps", rules, note=f"{must} {rest}")
        return replace(empty, body="filter", facts=(rule, reads))
    llm = cfg["llm"]
    limit = llm.get("threshold")
    then = "kept" if llm["unsure"] == "keep" else "dropped"
    note = "" if limit is None else f"Below it the {llm['judge']} is {then}."
    return replace(
        empty,
        body="filter",
        facts=(
            _model_fact(llm["model"]),
            reads,
            Fact("Keeps", (f"Each {llm['judge']} for which the answer is yes",)),
            Fact("Confidence cut-off", ("None" if limit is None else plain(limit),), note=note),
        ),
        instructions=visible(llm["question"]),
        examples=tuple(
            Fact(f"Example of {answer}", (visible(text),))
            for answer in ("yes", "no")
            for text in llm[f"{answer}_examples"]
        ),
        notes=("The box builds the prompt itself from this question.",),
    )


def _combine_panel(graph: Graph, node: dict, empty: StepPanel) -> StepPanel:
    both = node["config"]["op"] == "and"
    keeps = "Only records in both lists" if both else "Records in either list, once each"
    return replace(empty, body="filter", facts=(Fact("Keeps", (keeps,)), _input_fact(graph, node)))


def report_line(side: Side) -> str:
    """ "No free text. A count below 5 is reported as 0. At most 512 bytes." """
    now = leaves(side)
    most = side.bundle.config["limits"]["max_result_bytes"]
    return join(
        "" if now.free_text else "No free text.",
        *now.notes,
        *(item.text for item in _report_items(Graph(side)) if item.key == "minimum"),
        f"At most {display.plural(most, 'byte')}.",
    )


def _report_panel(graph: Graph, node: dict, empty: StepPanel) -> StepPanel:
    side, facts = graph.side, ()
    if node["type"] == "final_report":
        source = graph.nodes[split_ref(node["inputs"]["result"])[0]]
        named = tuple(
            f"{f['name']}: {path_meaning(source, f['from'])}"
            for f in node["config"]["fields"]
            if f.get("from", f["name"]) != f["name"]
        )
        if named:
            facts = (Fact("Read from", tuple(inline(x) for x in named)),)
    exact = [i.detail for i in _report_items(graph) if i.key == "minimum" and i.detail]
    return replace(
        empty,
        body="report",
        facts=facts,
        values=leaves(side).values,
        notes=(report_line(side), *exact),
    )


def step(side: Side, step_id: str, href: Callable[[str], str]) -> StepPanel | None:
    """``href`` gives the address of a step. None: the plan has no such step."""
    graph = Graph(side)
    node = graph.nodes.get(step_id)
    if node is None:
        return None
    at = graph.order.index(step_id)

    def beside(i: int) -> Link | None:
        if not 0 <= i < len(graph.order):
            return None
        other = graph.order[i]
        return Link(title_of(graph.nodes[other]), href(other))

    empty = StepPanel(
        n=at + 1,
        total=len(graph.order),
        title=title_of(node),
        kind=step_kind(node),
        body="source",
        described_by=None,
        description=None,
        facts=(),
        instructions=None,
        labels=(),
        examples=(),
        values=(),
        file=None,
        notes=(),
        previous=beside(at - 1),
        following=beside(at + 1),
    )
    kind = node["type"]
    if kind == "input_logs":
        return replace(empty, facts=_source_facts(node))
    if kind in REPORT_TYPES:
        return _report_panel(graph, node, empty)
    panels = {
        "run_python": _python_panel,
        "classifier": _classifier_panel,
        "run_llm": _free_panel,
        "filter_logs": _filter_panel,
        "combine_logs": _combine_panel,
    }
    panel = panels[kind](graph, node, empty)
    if step_id not in graph.to_report:
        panel = replace(panel, notes=(DEAD, *panel.notes))
    return panel


# ---------------------------------------------------------------- the report's page


def _measure(graph: Graph, node: dict) -> str:
    kind, cfg = node["type"], node["config"]
    lab = graph.side.names["lab"]
    signed = "following instructions both organisations signed."
    if node["id"] not in graph.to_report:
        return ""  # it says nothing about how the released values are made
    if kind == "filter_logs" and cfg["mode"] == "rules":
        return f"A filter {_filter_words(node)}"
    if kind == "filter_logs":
        llm = cfg["llm"]
        return (
            f"A model ({inline(llm['model']['id'])}) drops each {llm['judge']} for which the"
            f" answer to this question is not yes: {quoted(llm['question'], 600)}"
        )
    if kind == "combine_logs":
        return _combine_item(graph, node).text
    if kind == "classifier":
        names = listed([label["name"] for label in cfg["labels"]], "or")
        model = inline(cfg["model"]["id"])
        return f"A model ({model}) labels each {graph.unit(node)} {names}, {signed}"
    if kind == "run_llm":
        model = inline(cfg["model"]["id"])
        many = cfg["output"]["type"] == "Items"
        what = f"for each {graph.unit(node)}" if many else "once per run"
        return f"A model ({model}) writes an answer {what}, {signed}"
    # A Python step that only counts what a model answered is not listed: the meanings of the
    # values say what it gives.
    after_model = bool(_reaching(graph.ups, [node["id"]]) & set(graph.models))
    if after_model and node["id"] not in graph.to_model:
        return ""
    reading = read_python(cfg["code"])
    path = graph.side.version.steps.get(node["id"])
    where = file_name(graph.side, node["id"]) if path else quoted(title_of(node))
    text = f"A Python step ({where}) {_python_role(graph, node)}"
    if reading.docstring.strip():
        text += f" {lab} describes it: {quoted(reading.docstring, 600)}"
    return text


def measures(side: Side) -> tuple[str, ...]:
    """The report's section "How the plan measures": the present tense, so that each sentence
    is true of a real run and of a simulated one."""
    graph = Graph(side)
    now = leaves(side)
    read, not_read = reads(graph.source["config"]["filter"]["kinds"])
    out = [join(f"The plan reads {read}.", not_read)]
    out += [i.text for i in _source_items(graph) if i.key in ("keywords", "sessions")]
    ends = (graph.source["id"], graph.report["id"])
    out += [_measure(graph, graph.nodes[i]) for i in graph.order if i not in ends]

    labelled = [
        i for i in graph.models if i in graph.to_report and graph.nodes[i]["type"] == "classifier"
    ]
    auditor = side.names["auditor"]
    if now.records:
        most = display.plural(graph.report["config"]["records"]["max_records"], "record")
        receives = f"{auditor} receives the result, which can hold up to {most} of the data."
    elif now.free_text:
        receives = f"{auditor} receives the result, which holds free text, and never the data."
    else:
        receives = f"{auditor} receives the result and never the data."
    judged = {"records" if graph.unit(graph.nodes[i]) == "record" else "sessions" for i in labelled}
    nobody = f"No person labels the {listed(sorted(judged))}." if judged else ""
    return tuple(s for s in (*out, join(nobody, receives)) if s)


def value_notes(side: Side) -> tuple[str, ...]:
    """The lines under the report's table: the minimum, and each cut-off."""
    graph = Graph(side)
    notes = [join(i.text, i.detail) for i in _report_items(graph) if i.key == "minimum"]
    for i in graph.models:
        node = graph.nodes[i]
        limit = node["config"].get("threshold")
        if node["type"] == "classifier" and i in graph.to_report and limit:
            unit = graph.unit(node)
            notes.append(
                f"{sentence('a ' + unit)} the model scores below {plain(limit)} is unsure and"
                " gets no label."
            )
    return tuple(notes)
