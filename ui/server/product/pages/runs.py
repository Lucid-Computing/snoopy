"""Runs in lists: one row, a list of them, a plan's Runs tab and every run."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from server.display import number
from server.product import meaning, views, words, words_run
from server.product.models import Person, RunRecord
from server.product.pages import context
from server.product.pages import plan as plan_pages
from server.product.pages.context import Context, SeenPlan
from server.product.runs import claims

ROW_FIGURES = 4
HEADLINES = 3
LONG_VALUE = 60  # characters of a released text in a row
IN_PROGRESS = 2  # seconds between two reads of a list with a run in progress
STATE_PILLS = {
    "running": views.Pill("Running", "now"),
    "failed": views.Pill("Failed", "bad"),
    "interrupted": views.Pill("Interrupted", "bad"),
}
DONE = views.Pill("Done", "ok")  # where every run says its state: a run's own page
SIMULATED = views.Pill("Simulated", "sim")
CAN_START = (None, "box_not_ready")  # a box that is not ready is said after the start is pressed


# ---------------------------------------------------------------- released values


def in_order(ctx: Context, run: RunRecord) -> list[tuple[str, Any]]:
    """The released values in the plan's order. The stored result has the order of its keys."""
    result = dict(run.report.result or {}) if run.report else {}
    order = [name for name in released_names(ctx, run) if name in result]
    return [(name, result[name]) for name in [*order, *(k for k in result if k not in order)]]


def released_names(ctx: Context, run: RunRecord) -> list[str]:
    """What the run's own copy of the plan names in its last step."""
    try:
        raw = (ctx.runs.folder(run.id) / "plan" / "plan.json").read_bytes()
        fields = context.document(raw)["nodes"][-1]["config"].get("fields") or ()
        return [field["name"] for field in fields]
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return []


def _text(value: Any) -> str:
    """A released value as people read it, and never rounded."""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if value is None:
        return "None"
    if isinstance(value, int | float):
        return number(value)
    if isinstance(value, str):
        return context.shown(value)
    return context.shown(json.dumps(value, ensure_ascii=False))


def _type(value: Any) -> str:
    """For a run whose version cannot be read any more."""
    kinds = ((bool, "boolean"), (int, "integer"), (float, "number"), (str, "string"))
    return next((name for kind, name in kinds if isinstance(value, kind)), "")


def values(ctx: Context, run: RunRecord, side: meaning.Side | None) -> tuple[views.Figure, ...]:
    """Every released value, in the plan's order: the table of a run's output. ``side`` None:
    the values keep their names and lose their words."""
    rows = {row.name: row for row in meaning.leaves(side).values} if side is not None else {}
    found = []
    for name, value in in_order(ctx, run):
        row, said = rows.get(name), context.shown(name)
        found.append(
            views.Figure(
                name=said,
                type=row.type if row else _type(value),
                meaning=row.meaning if row else said,
                has_meaning=row.has_meaning if row else False,
                text=_text(value),
                released_as=f"released as {json.dumps(value)}" if isinstance(value, bool) else None,
            )
        )
    return tuple(found)


def figures(ctx: Context, run: RunRecord, side: meaning.Side | None) -> tuple[views.Figure, ...]:
    """The same for a row of a list, where there is room for a few: up to three stand first,
    shares, then counts, then answers of yes or no."""
    found, order = values(ctx, run, side), {"number": 0, "integer": 1, "boolean": 2}
    large = sorted((f for f in found if f.type in order), key=lambda f: order[f.type])[:HEADLINES]
    return (
        *(replace(figure, headline=True) for figure in large),
        *(figure for figure in found if figure not in large),
    )


# ---------------------------------------------------------------- rows


def pills(run: RunRecord, chip: bool = True) -> tuple[views.Pill, ...]:
    state = STATE_PILLS.get(run.status)
    found = [state] if state else []
    return (*found, SIMULATED) if chip and claims(run).simulated else tuple(found)


def _short(figure: views.Figure) -> views.Figure:
    if len(figure.text) <= LONG_VALUE:
        return figure
    return replace(figure, text=f"{figure.text[: LONG_VALUE - 3]}...")


def run_row(ctx: Context, plan: SeenPlan, run: RunRecord, chip: bool = True) -> views.RunRow:
    """``chip`` False: the list has said that all of them are simulated."""
    done = context.reported(run)
    values = figures(ctx, run, context.run_side(ctx, run)) if done else ()
    return views.RunRow(
        obj=context.run_obj(ctx, plan, run),
        plan=plan.short,
        period=words.covered(run.scope),
        version=context.version_obj(ctx, plan, run.plan.n, linked=False),
        state=run.status,
        simulated=claims(run).simulated,
        pills=pills(run, chip),
        figures=tuple(_short(figure) for figure in values[:ROW_FIGURES]),
        more=max(0, len(values) - ROW_FIGURES),
        sentence=words_run.row_sentence(run),
        at=run.finished or run.created,
        stage=words_run.row_stage(run),
        tag=(run.plan.n, run.plan.digest),
        source=context.shown(run.scope.source_id),
        by=context.shown(run.by.name),
        took=words.spent(run.created, run.finished) if run.finished else "",
    )


def run_list(
    ctx: Context,
    plans: Sequence[SeenPlan],
    runs: Sequence[RunRecord],
    limit: int | None = None,
) -> views.RunList:
    """All simulated: said once, above. Else each simulated run carries the pill. A run of a
    plan that is not in ``plans`` is left out. The caller gives an empty list its sentence."""
    by_id = {plan.id: plan for plan in plans}
    listed = [run for run in runs if run.plan.plan_id in by_id][:limit]
    if not listed:
        return views.RunList(None, (), views.Empty(words_run.NO_RUN_UNSIGNED))
    once = all(claims(run).simulated for run in listed)
    return views.RunList(
        words_run.simulated_list(ctx.config.synthetic_logs) if once else None,
        tuple(run_row(ctx, by_id[run.plan.plan_id], run, not once) for run in listed),
        None,
    )


def _refresh(runs: Sequence[RunRecord]) -> int:
    return IN_PROGRESS if any(run.status == "running" for run in runs) else 30


# ---------------------------------------------------------------- the two pages


def plan_runs(ctx: Context, person: Person, plan_id: str) -> views.PlanRunsPage | None:
    seen = context.open_plan(ctx, person, plan_id)
    if seen is None:
        return None
    runs = run_list(ctx, [seen], seen.runs)
    if runs.empty and seen.agreed:
        runs = replace(runs, empty=views.Empty(words_run.NO_RUN_AGREED))
    return views.PlanRunsPage(
        frame=context.frame(
            ("Runs", seen.short), context.plan_crumbs(seen, "", ""), _refresh(seen.runs)
        ),
        head=plan_pages.head(ctx, person, seen, "runs"),
        runs=runs,
    )


def all_runs(ctx: Context, person: Person, plan: str | None) -> views.RunsPage:
    """An unknown ``plan`` is as if it was not asked for."""
    plans, _, runs = context.all_plans(ctx, person)
    chosen = next((seen for seen in plans if seen.id == plan), None)
    shown = [chosen] if chosen else plans
    found = run_list(ctx, shown, runs)
    if found.empty:
        ready = [p for p in shown if p.agreed and ctx.runs.ready(p.id) in CAN_START]
        found = replace(found, empty=_none_yet(ready))
    choices = (
        views.FilterChoice("All plans", "/plan-runs", chosen is None),
        *(
            views.FilterChoice(seen.short, f"/plan-runs?plan={seen.id}", seen is chosen)
            for seen in sorted(plans, key=lambda seen: seen.short)
        ),
    )
    return views.RunsPage(
        frame=context.frame(("Runs",), (), _refresh(runs)),
        plans=choices if len(plans) > 1 else (),
        runs=found,
    )


def _none_yet(ready: Sequence[SeenPlan]) -> views.Empty:
    """With the start of a run when exactly one plan can run."""
    if len(ready) != 1:
        return views.Empty(words_run.NO_RUN)
    (only,) = ready
    return views.Empty(
        words_run.NO_RUN,
        views.Action("link", "New run", f"{only.href}/runs/new", look="main", beam=True),
        words_run.can_run(only.short, only.agreed or only.shown),
    )
