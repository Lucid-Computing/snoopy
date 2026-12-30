"""The Plan tab: one version of a plan as an explorer. At the left the data that goes in, the steps,
the values that leave the box and the files; at the right the selected one, with its code or its
part of plan.yaml at full width."""

from __future__ import annotations

from urllib.parse import urlencode

from server.display import plural
from server.product import code, diagram, meaning, raw, views
from server.product.meaning import Graph, Side
from server.product.pages import claims, context
from server.product.pages.context import Context, SeenPlan
from server.product.pages.evidence import SOURCE, Evidence, step_place
from server.product.prose import visible

BUILT = "plan.json"
DATA = "data"
PANE = "pane-code"  # the id of the pane's code: one file is drawn at a time
DATA_FACTS = ("Source", "Period", "Senders")
HELP = views.HelpLink("Reading a plan", "plan-tab")


def explorer(
    ctx: Context, plan: SeenPlan, n: int, item: str | None, address: str, asked: bool
) -> views.Explorer | None:
    """``item``: what ``?item=`` holds; anything else selects step 1. ``asked``: the reader chose
    the version, so each link keeps it. None: the version cannot be shown."""
    side, _ = context.side(ctx, plan.id, n)
    if side is None:
        return None

    def href(key: str) -> str:
        query = {"v": str(n), "item": key} if asked else {"item": key}
        return f"{address}?{urlencode(query)}"

    evidence = Evidence(side, f"{plan.href}/versions/{n}")
    graph, drawn = Graph(side), diagram.model(side, lambda step: href(f"step-{step}"), None)
    rows = meaning.leaves(side).values
    values = claims.released(evidence, rows)
    files = [*side.source, BUILT]
    keys = (
        [DATA]
        + [f"step-{step.id}" for step in drawn.steps]
        + [f"value-{row.name}" for row in rows]
        + [code.anchor(path) for path in files]
    )
    first = f"step-{drawn.steps[0].id}" if drawn.steps else DATA
    there = item if item in keys else first

    def one(key: str, text: str, **more) -> views.ExplorerItem:
        return views.ExplorerItem(key, text, href(key), key == there, **more)

    groups = (
        views.ExplorerGroup("Data in", (one(DATA, drawn.source, mark="data", mono=True),)),
        views.ExplorerGroup(
            "Steps",
            tuple(
                one(f"step-{step.id}", step.title, n=str(step.n), meta=step.kind)
                for step in drawn.steps
            ),
        ),
        views.ExplorerGroup(
            "Values out",
            tuple(
                one(f"value-{row.name}", visible(row.name), mono=True, meta=row.type, tone="amber")
                for row in rows
            ),
        ),
        views.ExplorerGroup(
            "Files",
            tuple(one(code.anchor(path), visible(path), mark="file", mono=True) for path in files),
        ),
    )
    if there == DATA:
        pane = _data(side, graph, drawn)
    elif there.startswith("step-"):
        pane = _step(side, evidence, there, href)
    elif there.startswith("value-"):
        pane = _value(there, values[[f"value-{row.name}" for row in rows].index(there)])
    else:
        path = next(path for path in files if code.anchor(path) == there)
        pane = _file(ctx, plan, n, side, there, path)
    return views.Explorer(n=n, digest=side.version.digest, groups=groups, pane=pane)


# ---------------------------------------------------------------- the panes


def _pane(key: str, kind: str, eyebrow: str, title: str, **more) -> views.ExplorerPane:
    given = {
        "mono": False,
        "amber": False,
        "facts": (),
        "described_by": None,
        "description": None,
        "instructions": None,
        "labels": (),
        "examples": (),
        "file": None,
        "notes": (),
        "help": None,
    } | more
    return views.ExplorerPane(key=key, kind=kind, eyebrow=eyebrow, title=title, **given)  # type: ignore[arg-type]


def _facts(found: tuple[raw.Fact, ...]) -> tuple[views.Fact, ...]:
    return tuple(views.Fact(one.label, one.values, one.code, one.note) for one in found)


def _view(
    path: str,
    note: str,
    hunks: tuple[views.Hunk, ...],
    text: str,
    kind: str = "source",
    download: views.Action | None = None,
) -> views.FileView:
    return views.FileView(
        path=visible(path),
        anchor=PANE,
        kind=kind,  # type: ignore[arg-type]
        note=note,
        added=0,
        removed=0,
        changed=False,
        open=True,
        diff=False,
        hunks=hunks,
        text=text,
        download=download,
    )


def _lines(side: Side, first: int, last: int) -> views.FileView:
    """Some lines of plan.yaml, numbered as in the file."""
    text = code.split(side.source.get(SOURCE, ""))[first - 1 : last]
    rows = code.excerpt(text, first, None, SOURCE)
    note = f"lines {first} to {last}" if last > first else f"line {first}"
    return _view(SOURCE, note, (views.Hunk(None, rows),), "\n".join(text) + "\n")


def _data(side: Side, graph: Graph, drawn: views.Diagram) -> views.ExplorerPane:
    """What goes in: the source the plan names, and what the plan pins of it."""
    found = meaning.step(side, graph.source["id"], lambda step: "")
    facts = found.facts if found is not None else ()
    return _pane(
        DATA,
        "data",
        "Data in",
        drawn.source,
        mono=True,
        facts=_facts(tuple(fact for fact in facts if fact.label in DATA_FACTS)),
        notes=drawn.source_lines,
        help=HELP,
    )


def _step(side: Side, evidence: Evidence, key: str, href) -> views.ExplorerPane:
    step = key.removeprefix("step-")
    found = meaning.step(side, step, lambda other: href(f"step-{other}"))
    assert found is not None  # the key is one of the plan's steps
    facts = list(_facts(found.facts))
    if found.values:
        names = tuple(visible(row.name) for row in found.values)
        facts.append(views.Fact("Releases", names, code=True))
    file = None
    if found.file is not None:
        file = _view(found.file.path, found.file.note, found.file.hunks, found.file.text)
    elif (at := evidence.lines(step_place(step))) is not None:
        file = _lines(side, at[1], at[2])
    return _pane(
        key,
        "step",
        f"Step {found.n} of {found.total}, {found.kind.lower()}",
        found.title,
        facts=tuple(facts),
        described_by=found.described_by,
        description=found.description,
        instructions=found.instructions,
        labels=_facts(found.labels),
        examples=_facts(found.examples),
        file=file,
        notes=tuple(note for note in found.notes if note != meaning.NOT_RUN),  # in the topic
        help=HELP,
    )


def _value(key: str, value: views.ReleasedValue) -> views.ExplorerPane:
    facts = [views.Fact("Type", (value.type,), code=True), views.Fact("Size", (value.bits,))]
    if value.has_meaning:
        facts.insert(0, views.Fact("Meaning", (value.meaning,)))
    facts.append(views.Fact("Source", (value.source,)))
    file = None
    if value.excerpt is not None:
        rows = [row for hunk in value.excerpt.hunks for row in hunk.lines]
        first, last = rows[0].new or 1, rows[-1].new or 1
        note = f"lines {first} to {last}" if last > first else f"line {first}"
        file = _view(value.excerpt.path, note, value.excerpt.hunks, "")
    return _pane(
        key,
        "value",
        "Leaves the box",
        value.name,
        mono=True,
        amber=True,
        facts=tuple(facts),
        file=file,
        help=HELP,
    )


def _file(
    ctx: Context, plan: SeenPlan, n: int, side: Side, key: str, path: str
) -> views.ExplorerPane:
    if path == BUILT:
        text = ctx.store.plan_bytes(plan.id, n).decode("utf-8", "replace")
        address = f"{plan.href}/versions/{n}/plan.json"
        download = views.Action("download", "Download plan.json", address)
        note = f"{plural(side.version.bytes, 'byte')}, built by Snoopy: the file a signature covers"
        file = _view(path, note, code.whole(text, path), text, "built", download)
        return _pane(key, "file", "File", path, mono=True, file=file)
    text = side.source[path]
    file = _view(path, plural(len(code.split(text)), "line"), code.whole(text, path), text)
    return _pane(key, "file", "File", visible(path), mono=True, file=file)
