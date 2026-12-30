"""The Summary of a version in words: the values that leave the box, and the claims about what
shapes them. meaning.py finds what the plan does and what changed, and nothing changes
in silence there: each sentence it has about a change is in the claim that changed.

A claim's title is one fact of twelve words at most. A name of the plan that would make it longer
goes to what the claim means."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from server import display
from server.product import meaning, views
from server.product.meaning import AROUND, DEAD, MISSING, Graph, Item, Side
from server.product.pages.evidence import SOURCE, Evidence, step_place
from server.product.prose import visible
from server.product.raw import LeaveRow, LeftOut

WORDS = 12  # of a title
NAME = 40  # characters of a name of the plan inside a title
NOT_SUMMARISED = "Snoopy does not summarise Python."
SHOWN_CONSTANTS = 4
CHIPS = {"": "", "changed": "Changed", "new": "New", "removed": "Removed"}


@dataclass(frozen=True)
class Words:
    title: str
    means: tuple[str, ...]


def fit(*titles: str) -> str:
    """The first of these that is short enough, or the last one."""
    return next((t for t in titles if len(t.split()) <= WORDS), titles[-1])


def _some(*sentences: str | None) -> tuple[str, ...]:
    return tuple(s for s in sentences if s)


# ---------------------------------------------------------------- what a version does


class Teller:
    """The words of one version's items."""

    def __init__(self, side: Side) -> None:
        self.side, self.graph = side, Graph(side)
        self.items = {item.key: item for item in meaning.items(side)}
        self.values = len(meaning.leaves(side).values)

    def words(self, item: Item) -> Words:
        kind = item.key.split(":")[0]
        said: Words = getattr(self, f"_{kind}")(item)
        return replace(said, means=(*said.means, *(d for d in item.derived if d in (DEAD, AROUND))))

    def model(self, step: str) -> tuple[str, str]:
        """Who reads and sorts, and which step that is when the plan has several models."""
        if len(self.graph.models) < 2:
            return "The model", ""
        n = self.graph.number(step)
        return f"Step {n}", f"Step {n} is {self._named(step)}."

    def _named(self, step: str) -> str:
        return meaning.quoted(meaning.title_of(self.graph.nodes[step]))

    # ---- the data a run reads

    def _kinds(self, item: Item) -> Words:
        read, left = meaning.reads(self.graph.source["config"]["filter"]["kinds"])
        return Words(
            f"The plan reads {read}.", _some(left.replace("are not read", "are never read"))
        )

    def _keywords(self, item: Item) -> Words:
        words = [w for w in item.parts[0].value if w]
        shown = meaning.comma([meaning.quoted(w) for w in words])
        count = "one of its keywords" if len(words) > 1 else "its keyword"
        return Words(
            f"The plan reads only records that contain {count}.",
            (
                f"{'The keywords' if len(words) > 1 else 'The keyword'}: {shown}.",
                "Capitals do not matter. A keyword also counts inside a longer word.",
            ),
        )

    def _sessions(self, item: Item) -> Words:
        count = len(item.parts[0].value)
        which = "the one session" if count == 1 else f"the {display.number(count)} sessions"
        return Words(f"The plan reads only {which} it names.", ("No other session is read.",))

    def _logs(self, item: Item) -> Words:
        config = self.graph.source["config"]
        scope, source = config["input_scope"], meaning.inline(config["source"], NAME)
        dates, not_enforced = meaning.period(scope)
        senders = display.plural(len(scope["agents"]), "sender")
        if dates and not not_enforced:
            return Words(
                fit(
                    f"A run can read {source} only in the period the plan names.",
                    "A run can read the data only in the period the plan names.",
                ),
                (
                    f"The period: {dates}.",
                    f"The plan names {senders}.",
                    "The box enforces the period and the senders.",
                ),
            )
        who = f"from {senders}" if scope["agents"] else "from every sender"
        title = fit(
            f"A run can read any month of {source}, {who}.",
            f"A run can read any month of the data, {who}.",
        )
        if dates:
            means = _some(not_enforced, f"The period it names: {meaning.ended(dates)}")
        elif scope["agents"]:
            means = ("The plan sets no dates.", f"It names {senders}.")
        else:
            means = ("The plan sets no dates and no list of senders.",)
        return Words(title, (*means, "The month is chosen at each run."))

    # ---- the steps

    def _filter(self, item: Item) -> Words:
        node = self.graph.nodes[item.step or ""]
        config, name = node["config"], meaning.quoted(meaning.title_of(node), NAME)
        which = f"The step is {self._named(node['id'])}."
        if config["mode"] == "llm":
            judge = config["llm"]["judge"]
            return Words(
                fit(
                    f"In {name} a model drops each {judge} that does not match.",
                    f"A model drops each {judge} that does not match.",
                ),
                (which, item.detail.partition(f" A {judge} matches when")[0], _yes_means(judge)),
            )
        count = len(config["rules"])
        verb = "drops" if config["exclude"] else "keeps"
        if count == 1:
            met = "meet its rule"
        elif config["match"] == "all":
            met = "meet both its rules" if count == 2 else f"meet all {count} rules"
        else:
            met = f"meet one of {count} rules"
        return Words(
            fit(
                f"The filter {name} {verb} records that {met}.",
                f"A filter {verb} records that {met}.",
            ),
            (which, meaning.sentence(f"it {_after(item.text, node)}")),
        )

    def _combine(self, item: Item) -> Words:
        both = self.graph.nodes[item.step or ""]["config"]["op"] == "and"
        return Words(
            f"A step keeps the records that are in {'both lists' if both else 'either list'}.",
            (f"The step is {self._named(item.step or '')}.", item.text),
        )

    def _python(self, item: Item) -> Words:
        text, step = item.parts[0].value, item.step or ""
        role = item.derived[0]
        many = "the released value" if self.values == 1 else f"the {self.values} values"
        role = role.replace("into the released values", f"into {many}")
        reading = meaning.read_python(text)
        lines = len(text.split("\n")) - text.endswith("\n")
        read = "Read its one line." if lines == 1 else f"Read the {display.number(lines)} lines."
        name = meaning.file_name(self.side, step)
        inside = "" if step in self.side.version.steps else "The code is written in plan.yaml."
        return Words(
            fit(f"{name} {role}", f"A Python step {role}", "A Python step prepares what is read."),
            _some(f"{NOT_SUMMARISED} {read}", inside, _constants(reading)),
        )

    def _window(self, item: Item) -> Words:
        config = self.graph.nodes[item.step or ""]["config"]
        who, which = self.model(item.step or "")
        if config["group_by"] == "record":
            return Words(f"{who} reads one record at a time.", _some(which))
        size = display.plural(config["window"], "record")
        return Words(
            f"{who} reads a session {size} at a time.",
            _some(which, "A longer session is read in parts, and each part gets its own label."),
        )

    def _cutoff(self, item: Item) -> Words:
        node = self.graph.nodes[item.step or ""]
        who, which = self.model(node["id"])
        limit, unit = node["config"].get("threshold"), self.graph.unit(node)
        one = meaning.short(unit)
        if limit is None:
            where = f" in step {self.graph.number(node['id'])}" if which else ""
            return Words(f"Every {one} gets a label{where}: no confidence cut-off.", _some(which))
        if limit == 0:
            return Words(
                f"{who} has a confidence cut-off of 0.",
                _some(which, f"No confidence is below 0, so every {one} gets a label."),
            )
        return Words(
            f"{who} is unsure below a confidence of {meaning.plain(limit)}.",
            _some(which, f"An unsure {one} gets no label."),
        )

    def _labels(self, item: Item) -> Words:
        node = self.graph.nodes[item.step or ""]
        config, (who, which) = node["config"], self.model(node["id"])
        unit = self.graph.unit(node)
        if node["type"] == "run_llm":
            each = (
                f"for each {unit}"
                if meaning.answers(self.graph, node) != "One answer per run"
                else ""
            )
            asked = meaning.lines_of(config["system_prompt"])
            request = meaning.lines_of(config["user_prompt"])
            return Words(
                f"{who} writes one answer {each or 'per run'}.",
                _some(
                    which,
                    f"Its instructions ({asked}) and its request ({request}) define what it"
                    " answers. Read them.",
                ),
            )
        names = [visible(label["name"]) for label in config["labels"]]
        many = (
            "sessions" if unit == "session" else "parts of sessions" if " " in unit else f"{unit}s"
        )
        counted = display.plural(len(names), "label")
        title = fit(
            f"{who} sorts {many} into {meaning.listed(names)}.",
            f"{who} sorts {many} into {counted}.",
        )
        listed = "" if meaning.listed(names) in title else f"The labels: {meaning.comma(names)}."
        if config["instructions"].strip():
            lines = len(config["instructions"].strip("\n").split("\n"))
            define = (
                f"Its {lines} lines of instructions define"
                if lines > 1
                else ("Its one line of instructions defines")
            )
            define = f"{define} what counts. Read {'them' if lines > 1 else 'it'}."
        else:
            define = "It has no instructions: the labels and examples define what counts."
        return Words(title, _some(which, listed, define))

    # ---- the report

    def _minimum(self, item: Item) -> Words:
        least = meaning.plain(item.parts[0].value)
        title = item.text  # it names the counts that the minimum does not cover
        plain = f"A count below {least} is reported as 0."
        if title != plain:
            title = fit(title, f"A count below {least} is reported as 0, with exceptions.")
        if self.graph.report["type"] == "records_report":
            return Words(title, _some(item.detail))
        counts, numbers = meaning.not_covered(self.graph)
        exact = [*counts, *numbers]
        said = f"{meaning.listed(exact)} {'is' if len(exact) == 1 else 'are'} exact."
        return Words(title, (f"Only whole numbers are covered.{f' {said}' if exact else ''}",))

    def _cut(self, item: Item) -> Words:
        return Words(
            fit(item.text, "Records leave the box."),
            _some(
                *(() if len(item.text.split()) <= WORDS else (item.text,)),
                item.detail,
                *item.derived,
            ),
        )


def _yes_means(judge: str) -> str:
    return f"A {judge} matches when the answer to the question is yes."


def _after(text: str, node: dict) -> str:
    """The sentence of a filter without its subject."""
    return text.removeprefix(f"The filter {meaning.quoted(meaning.title_of(node))} ")


def _constants(reading: meaning.Reading) -> str:
    """They set MAX_REQUESTS = 12 and MAX_CHARS = 2000."""
    if not reading.readable:
        return "Snoopy could not read its constants."
    names = [meaning.constant(*one) for one in reading.constants]
    shown, left = names[:SHOWN_CONSTANTS], len(names) - SHOWN_CONSTANTS
    if not shown:
        return ""
    if left > 0:
        return f"They set {', '.join(shown)} and {left} more."
    return f"They set {meaning.listed(shown)}."


# ---------------------------------------------------------------- the claims


ICONS = {
    "kinds": "data",
    "keywords": "filter",
    "sessions": "filter",
    "logs": "data",
    "combine": "combine",
    "python": "code",
    "window": "model",
    "cutoff": "model",
    "labels": "model",
    "minimum": "count",
    "cut": "report",
    "other": "code",
}
# The part of an item that decides, when it is not the first one a version has.
DECIDES = {"labels": ("config.instructions", "config.system_prompt", "config.labels")}


def _dom(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")


def _unique(keys: Sequence[str]) -> list[str]:
    """Two ids of the plan may differ in what a DOM id cannot say."""
    seen: dict[str, int] = {}
    out = []
    for key in keys:
        seen[key] = seen.get(key, 0) + 1
        out.append(key if seen[key] == 1 else f"{key}--{seen[key]}")
    return out


class Reader:
    """Two versions, or one, as the Summary tab tells them."""

    def __init__(self, evidence: Evidence) -> None:
        self.evidence, side, old = evidence, evidence.side, evidence.old
        self.change = meaning.compare(old, side)
        self.now = Teller(side)
        self.then = Teller(old) if old is not None else None

    # ---- the claims

    def claims(self) -> tuple[tuple[views.Claim, ...], tuple[views.Claim, ...]]:
        """Those that changed, or all of a first version; then those that did not."""
        rows = [*self.change.left_out, *self.change.left_out_same]
        keys = _unique([_dom(row.key) for row in rows])
        made = [self._claim(row, key) for row, key in zip(rows, keys, strict=True)]
        cut = len(self.change.left_out)
        return tuple(made[:cut]), tuple(made[cut:])

    def _claim(self, row: LeftOut, key: str) -> views.Claim:
        kind = row.key.split(":")[0]
        if kind == "other":
            return self._other(row, key)
        now = self.now.items.get(row.key)
        then = self.then.items.get(row.key) if self.then else None
        teller, item = (self.now, now) if now is not None else (self.then, then)
        assert teller is not None and item is not None
        said = teller.words(item)
        claim = views.Claim(
            key=key,
            icon=ICONS.get(kind, "filter"),  # type: ignore[arg-type]
            title=said.title,
            chip=CHIPS[row.chip],  # type: ignore[arg-type]
            means=said.means,
            lab_words=row.quote,
            was=None,
            now=None,
            excerpt=None,
            out=None,
        )
        if kind == "filter" and teller.graph.family(teller.graph.nodes[item.step or ""]) == "model":
            claim = replace(claim, icon="model")
        if row.chip == "removed":
            return claim
        if row.chip == "changed" and then is not None and now is not None and self.then:
            claim = self._changed(claim, kind, row, then, now)
        return self._proved(claim, item, then if row.chip == "changed" else None)

    def _changed(
        self, claim: views.Claim, kind: str, row: LeftOut, then: Item, now: Item
    ) -> views.Claim:
        assert self.then is not None
        a, b = then.parts[0], now.parts[0]
        who = self.now.model(now.step or "")[0] if kind == "cutoff" else ""
        if kind == "python" and a.raw != b.raw:
            name = meaning.file_name(self.now.side, now.step or "")
            counted = _counted(a.value, b.value)
            title = fit(f"{name} changed: {counted}.", f"A Python step changed: {counted}.")
            means = (f"{NOT_SUMMARISED} Read the change.", *row.change)
            return replace(claim, title=title, means=means)
        fresh = tuple(m for m in claim.means if f"{meaning.NOW_TRUE} {m}" not in row.change)
        claim = replace(claim, means=(*fresh, *row.change))
        if kind in ("cutoff", "minimum") and a.raw != b.raw:
            was = "none" if a.value is MISSING else meaning.plain(a.value)
            value = "none" if b.value is MISSING else meaning.plain(b.value)
            title = f"{claim.title} Was {was}."
            if kind == "cutoff" and b.value is MISSING:
                title = f"{who} has no confidence cut-off any more. Was {was}."
            elif kind == "cutoff" and b.value != 0:
                before = "Before, it had no cut-off." if a.value is MISSING else f"Was {was}."
                title = f"{who} is unsure below {value}. {before}"
            return replace(claim, title=fit(title, claim.title), was=was, now=value)
        before = self.then.words(then).title
        return replace(claim, was=before if before != claim.title else None)

    def _proved(self, claim: views.Claim, item: Item, then: Item | None) -> views.Claim:
        """The claim with the lines that make it true, or that changed, and the link to them."""
        look, kind = self.evidence, item.key.split(":")[0]
        file = look.file_of(item.step) if kind == "python" and item.step else None
        if file is not None:
            old = look.old.version.steps.get(item.step or "") if look.old else None
            changed = look.changed_file(file, old) if then is not None else None
            excerpt = changed or look.file(file)
            return replace(claim, excerpt=excerpt, out=look.link(file, _line_of(excerpt)))
        if then is not None:
            before = {part.path: part.raw for part in then.parts}
            for part in item.parts:
                if before.get(part.path, b"") != part.raw and (
                    excerpt := look.changed_setting(part.path)
                ):
                    line = _line_of(excerpt)
                    out = look.link(SOURCE, line) if line else look.setting_link(part.path)
                    return replace(claim, excerpt=excerpt, out=out)
        paths = [part.path for part in item.parts if part.value is not MISSING]
        first = [p for p in paths if ".".join(p[2:]) in DECIDES.get(kind, ())]
        for path in (*first, *paths):
            if excerpt := look.setting(path):
                return replace(claim, excerpt=excerpt, out=look.setting_link(path))
        return replace(claim, out=look.setting_link(item.parts[0].path))

    def _other(self, row: LeftOut, key: str) -> views.Claim:
        return views.Claim(
            key=key,
            icon="code",
            title=row.text,
            chip="Changed",
            means=(row.detail,),
            lab_words=None,
            was=None,
            now=None,
            excerpt=None,
            out=self.evidence.link(SOURCE),
        )

    # ---- the values

    def values(self) -> tuple[tuple[views.ReleasedValue, ...], tuple[views.ReleasedValue, ...]]:
        rows = [*self.change.leaves, *self.change.leaves_same]
        made = released(self.evidence, rows)
        cut = len(self.change.leaves)
        return made[:cut], made[cut:]

    # ---- the lead

    def counts(self) -> tuple[int, int, int]:
        """New, removed and otherwise changed values."""
        chips = [row.chip for row in self.change.leaves if row.chip]
        new, removed = chips.count("new"), chips.count("removed")
        return new, removed, len(chips) - new - removed

    def things(self) -> int:
        """How many claims changed. -1: only code did, which Snoopy does not put in words."""
        changed = [row for row in self.change.left_out if row.chip]
        if changed and all(self._is_code(row) for row in changed):
            return -1
        return len(changed)

    def _is_code(self, row: LeftOut) -> bool:
        now, then = self.now.items.get(row.key), self.then and self.then.items.get(row.key)
        if not row.key.startswith("python:") or not now or not then:
            return False
        return now.parts[0].raw != then.parts[0].raw

    def chips(self) -> dict[str, str]:
        """The steps of the diagram that are new, or written in another way."""
        if self.evidence.old is None:
            return {}
        before = meaning.nodes_of(self.evidence.old.plan)
        out = {}
        for step, node in self.now.graph.nodes.items():
            if step not in before:
                out[step] = "New"
            elif not meaning.same(before[step], node):
                out[step] = "Changed"
        return out

    def new_values(self) -> set[str]:
        return {row.name for row in self.change.leaves if row.chip == "new"}


def _counted(old: str, new: str) -> str:
    """2 lines added, or: 4 lines added, 1 removed."""
    added, removed = meaning.code.counts(old, new)
    if added and removed:
        return f"{display.plural(added, 'line')} added, {display.number(removed)} removed"
    if removed:
        return f"{display.plural(removed, 'line')} removed"
    return f"{display.plural(added, 'line')} added"


def _line_of(excerpt: views.Excerpt | None) -> int | None:
    """The line of this version to open: the marked one, else the first."""
    rows = [row for hunk in excerpt.hunks for row in hunk.lines] if excerpt else []
    marked = next((row.new for row in rows if row.marked and row.new), None)
    return marked or next((row.new for row in rows if row.new), None)


# ---------------------------------------------------------------- the released values


def released(evidence: Evidence, rows: Sequence[LeaveRow]) -> tuple[views.ReleasedValue, ...]:
    """The values with their lines in plan.yaml. For the report step's panel too."""
    keys = _unique([_dom(f"value-{row.name}") for row in rows])
    return tuple(_value(evidence, row, key) for row, key in zip(rows, keys, strict=True))


def _value(look: Evidence, row: LeaveRow, key: str) -> views.ReleasedValue:
    gone = row.chip == "removed"
    side = look.old if gone and look.old is not None else look.side
    graph = Graph(side)
    report = graph.report
    field = ("fields",) if report["type"] == "final_report" else ("metadata",)
    path = step_place(report["id"], "config", *field, row.name)
    if look.lines(path) is None and report["type"] == "records_report":
        path = step_place(report["id"], "config", "include_records")
    excerpt = None
    if not gone:
        excerpt = look.changed_setting(path) if row.chip else None
        excerpt = excerpt or look.setting(path)
    was = None
    if row.chip not in ("", "new", "removed") and row.was:
        was = re.sub(r"Now read from .*, was read from ", "Read from ", row.was)
        was = was.removeprefix("Was: ")
    return views.ReleasedValue(
        key=key,
        meaning=row.meaning,
        has_meaning=row.has_meaning,
        name=visible(row.name),
        type=row.type,
        chip=row.chip,
        source=_source(graph, row.name),
        was=was,
        bits=f"{display.plural(row.bits, 'bit')} at most",
        excerpt=excerpt,
        out=None if gone else look.setting_link(path),
    )


def _source(graph: Graph, name: str) -> str:
    """Read from step 4, Count the labels"""
    report = graph.report
    above = graph.ups[report["id"]]
    said = "Read from " + meaning.listed(
        [f"step {graph.number(s)}, {meaning.title_of(graph.nodes[s])}" for s in above]
    )
    for field in report["config"].get("fields", ()):
        if field["name"] == name and field.get("from", name) != name:
            said += f", as {meaning.inline(field['from'])}"
    return said
