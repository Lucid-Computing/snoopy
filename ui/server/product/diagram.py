"""The plan as a drawing: its model and, for a plan with branches, the lanes."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from typing import Literal

from aiab.baked.plan_ir import upstream
from markupsafe import Markup

from server import display
from server.product import meaning
from server.product.meaning import Graph, Side
from server.product.prose import visible
from server.product.views.plans import Diagram, DiagramStep, ExitField

Icon = Literal["data", "filter", "code", "model", "count", "report", "combine"]

MAX_LINE_STEPS = 5
MAX_LANES = 8
ROW = 56  # px, a row of the list
LANE = 20  # px, a lane
RADIUS = 5


# ---------------------------------------------------------------- the lanes


def _places(order: Sequence[str], ups: dict[str, list[str]]) -> dict[str, int] | None:
    """The lane of each step. A step takes the lane of its first input when no other step
    still waits for that input, else the first free lane. None above ``MAX_LANES``."""
    waiting = dict.fromkeys(order, 0)
    for step in order:
        for above in ups[step]:
            waiting[above] += 1
    lanes: list[str] = []  # the last step of each lane
    placed: dict[str, int] = {}
    for step in order:
        for above in ups[step]:
            waiting[above] -= 1
        first = ups[step][0] if ups[step] else None
        if first is not None and not waiting[first]:
            lane = placed[first]
        else:
            free = (i for i, last in enumerate(lanes) if not waiting[last])
            lane = next(free, len(lanes))
        if lane == len(lanes):
            if lane == MAX_LANES:
                return None
            lanes.append(step)
        lanes[lane] = step
        placed[step] = lane
    return placed


def lanes(plan: dict) -> Markup | None:
    """An ``<svg class="lanes">`` with paths, circles and classes, no ``style``. Rows of 56 px,
    20 px a lane. None above eight lanes."""
    order = meaning.order_of(plan)
    ups = upstream(meaning.nodes_of(plan))
    placed = _places(order, ups)
    if placed is None:
        return None

    def x(step: str) -> int:
        return LANE // 2 + LANE * placed[step]

    def y(row: int) -> int:
        return ROW // 2 + ROW * row

    row = {step: i for i, step in enumerate(order)}
    paths = []
    for step in order:
        for above in ups[step]:
            # Down the lane of the step above, which is kept free for it, and over to this
            # one between the last two rows.
            line = f"M{x(above)} {y(row[above])}"
            if placed[above] == placed[step]:
                line += f"V{y(row[step])}"
            else:
                if row[step] - row[above] > 1:
                    line += f"V{y(row[step] - 1)}"
                turn = y(row[step]) - ROW // 2
                line += f"C{x(above)} {turn} {x(step)} {turn} {x(step)} {y(row[step])}"
            paths.append(Markup('<path class="lane" d="{}"/>').format(line))
    stops = [
        Markup('<circle class="stop" cx="{}" cy="{}" r="{}"/>').format(x(s), y(row[s]), RADIUS)
        for s in order
    ]
    width, height = LANE * (max(placed.values()) + 1), ROW * len(order)
    return Markup(
        '<svg class="lanes" width="{0}" height="{1}" viewBox="0 0 {0} {1}" aria-hidden="true">'
        "{2}</svg>"
    ).format(width, height, Markup("").join(paths + stops))


# ---------------------------------------------------------------- the model


ICONS: dict[str, Icon] = {
    "input_logs": "data",
    "filter_logs": "filter",
    "combine_logs": "combine",
    "run_python": "code",
    "run_llm": "model",
    "classifier": "model",
    "final_report": "report",
    "records_report": "report",
}


def icon(graph: Graph, node: dict) -> Icon:
    """Code that works on what a model answered is drawn as counting."""
    if node["type"] == "run_python" and node["id"] not in graph.to_model:
        if any(kind == "Classifications" for _, _, kind in graph.read(node)):
            return "count"
    return ICONS.get(node["type"], "code")


def _fact(graph: Graph, node: dict) -> str:
    """The one line under a step's title, after its kind."""
    kind, cfg = node["type"], node["config"]
    if kind == "input_logs":
        return meaning.sentence(meaning.reads(cfg["filter"]["kinds"])[0])
    if kind == "run_python":
        return meaning.lines_of(cfg["code"])
    if kind == "classifier":
        labels = display.plural(len(cfg["labels"]), "label")
        limit = cfg.get("threshold")
        return f"{labels}, {'no cut-off' if limit is None else f'cut-off {meaning.plain(limit)}'}"
    if kind == "run_llm":
        return meaning.answers(graph, node)
    if kind == "filter_logs" and cfg["mode"] == "llm":
        return f"Drops each {cfg['llm']['judge']} that does not match"
    if kind == "filter_logs":
        rules = display.plural(len(cfg["rules"]), "rule")
        verb = "drops" if cfg["exclude"] else "keeps"
        if len(cfg["rules"]) == 1:
            return f"{rules}, {verb} what matches"
        return f"{rules}, {verb} what matches {'all' if cfg['match'] == 'all' else 'any'}"
    if kind == "combine_logs":
        return "Records in both" if cfg["op"] == "and" else "Records in either"
    return display.plural(len(meaning.leaves(graph.side).values), "value")


def _source_lines(side: Side, source: dict) -> tuple[str, ...]:
    """What a run reads, who sends it, and what the plan pins: a period, senders, sessions."""
    cfg = source["config"]
    lab = meaning.possessive(meaning.within(side.names["lab"]))
    dates, not_enforced = meaning.period(cfg["input_scope"])
    named = bool(dates and not not_enforced)
    lines = [f"Usage logs, {dates}" if named else "One month of usage logs"]
    lines.append(f"Encrypted for the box by {lab} logger")
    if not_enforced:
        lines.append(not_enforced)
    if senders := cfg["input_scope"]["agents"]:
        lines.append(f"The plan names {display.plural(len(senders), 'sender')}")
    if sessions := cfg["filter"].get("sessions"):
        lines.append(f"{meaning.sessions_named(sessions)} No other session is read.")
    return tuple(lines)


def _after(graph: Graph, step: str) -> str:
    """ "after step 2 and step 4": the lines of a plan with too many lanes, in words."""
    ups = [f"step {graph.number(above)}" for above in graph.ups[step]]
    return f"after {meaning.listed(ups)}" if ups else ""


def _exit_type(kind: str) -> str:
    return "list" if kind.startswith("list") else kind


def model(
    side: Side,
    href: Callable[[str], str],
    open_step: str | None,
    chips: Mapping[str, str] = {},
    new: Collection[str] = (),
) -> Diagram:
    """The form is ``line`` when each step has at most one input and one follower and there
    are at most five steps. ``href`` gives the address of a step. ``chips``: a step to
    "Changed" or "New"; ``new``: the released values another version did not have."""
    graph = Graph(side)
    followers = [above for step in graph.order for above in graph.ups[step]]
    chain = len(set(followers)) == len(followers) and all(
        len(graph.ups[step]) <= 1 for step in graph.order
    )
    drawn = None if chain else lanes(side.plan)
    steps = []
    for n, step in enumerate(graph.order, 1):
        node = graph.nodes[step]
        fact = _fact(graph, node)
        if not chain and drawn is None and (after := _after(graph, step)):
            fact = f"{fact}, {after}"
        steps.append(
            DiagramStep(
                n=n,
                id=step,
                title=meaning.title_of(node),
                icon=icon(graph, node),
                kind=meaning.step_kind(node),
                fact=fact,
                href=href(step),
                open=step == open_step,
                chip=chips.get(step, ""),  # type: ignore[arg-type]
            )
        )
    now = meaning.leaves(side)
    return Diagram(
        form="line" if chain and len(steps) <= MAX_LINE_STEPS else "list",
        source=visible(graph.source["config"]["source"]),
        source_lines=_source_lines(side, graph.source),
        steps=tuple(steps),
        lanes=drawn,
        fields=tuple(
            ExitField(row.name, _exit_type(row.type), row.name in new) for row in now.values
        ),
        exit_title=display.plural(len(now.values), "value"),
        exit_line=meaning.never_leaves(now),
    )
