"""Data: what this server holds, by source and by month. Counts only: nothing of a record
reaches these pages. A source belongs to no plan: a run names the one it reads when it starts."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import urlencode

from server.config import LogSource
from server.display import number
from server.product import counts, views, words, words_run
from server.product.models import Person, RunRecord
from server.product.pages import context
from server.product.pages.context import Context, SeenPlan
from server.product.pages.new_run import NOT_OVER, drawn, sessions_of
from server.product.pages.runs import CAN_START, run_row
from server.product.runs import claims
from server.product.store import Damaged

MONTHS_SHOWN = 6  # on Home


@dataclass(frozen=True)
class _Total:
    """What a source holds in all."""

    sessions: int
    records: int
    dates: str  # "9 Nov to 27 Dec 2026", or ""
    months: list[tuple[counts.Period, int, int]]  # newest first


@dataclass(frozen=True)
class _Reader:
    """A plan that can run over a source, and the months its own dates and senders leave."""

    plan: SeenPlan
    months: frozenset[str]


def _total(ctx: Context, source: LogSource) -> _Total | None:
    """None: not known."""
    months = counts.months(ctx.settings, source, ctx.config.now())
    if months is None:
        return None
    if not months:
        return _Total(0, 0, "", [])
    held = counts.selected(ctx.settings, source, months[-1][0].start, months[0][0].end) or []
    times = [record.time for record in held]
    dates = words.days(words.instant(min(times)), words.instant(max(times))) if times else ""
    records = sum(records for _, _, records in months)
    return _Total(len({record.session_id for record in held}), records, dates, months)


def _reader(ctx: Context, source: LogSource, plan: SeenPlan) -> _Reader | None:
    """None for a plan that cannot run over this source now."""
    if plan.agreed is None or ctx.runs.ready(plan.id, source.id) not in CAN_START:
        return None
    try:
        document = context.document(ctx.store.plan_bytes(plan.id, plan.agreed))
        found = counts.choices(ctx.settings, source, document, ctx.config.now()) or ()
    except (Damaged, ValueError, KeyError, TypeError, StopIteration):
        return None
    return _Reader(plan, frozenset(at.id for at, _ in found))


def data(ctx: Context, person: Person) -> views.DataPage:
    plans, _, runs = context.all_plans(ctx, person)
    offered = [(source, _total(ctx, source)) for source in counts.offered(ctx.settings)]
    most = max((m[2] for _, total in offered if total for m in total.months), default=0)
    return views.DataPage(
        frame=context.frame(("Data",)),
        lead=words_run.DATA_LEAD,
        help=views.HelpLink("Data and periods", "data"),
        synthetic=views.Pill(words_run.SYNTHETIC, "sim") if ctx.config.synthetic_logs else None,
        sources=tuple(_source(ctx, source, total, plans, runs, most) for source, total in offered),
        empty=None if offered else views.Empty(words_run.NO_SOURCES),
    )


def _source(
    ctx: Context,
    source: LogSource,
    total: _Total | None,
    plans: Sequence[SeenPlan],
    runs: Sequence[RunRecord],
    most: int,
) -> views.DataSource:
    found = [_reader(ctx, source, plan) for plan in plans] if total is not None else []
    readers = [reader for reader in found if reader is not None]
    read = [run for run in runs if run.scope.source_id == source.id]
    lost = counts.without_time(ctx.settings, source)
    return views.DataSource(
        id=source.id,
        label=context.shown(source.label),
        sessions=number(total.sessions) if total is not None else "",
        records=number(total.records) if total is not None else "",
        dates=total.dates if total is not None else "",
        unknown=None if total is not None else f"{words_run.NOT_COUNTED}.",
        without_time=words_run.without_time(lost) if lost else None,
        periods=tuple(
            _period(
                ctx,
                source,
                month,
                readers,
                {plan.id: plan for plan in plans},
                [run for run in read if run.scope.period == month[0].id],
                most,
            )
            for month in (total.months if total is not None else ())
        ),
    )


def _period(
    ctx: Context,
    source: LogSource,
    month: tuple[counts.Period, int, int],
    readers: Sequence[_Reader],
    plans: Mapping[str, SeenPlan],
    runs: Sequence[RunRecord],
    most: int,
) -> views.PeriodRow:
    at, sessions, records = month
    text = words.month(at.id)
    runs = [run for run in runs if run.plan.plan_id in plans]
    days = counts.days(ctx.settings, source, at, ctx.config.now())
    can = [reader for reader in readers if at.id in reader.months]
    return views.PeriodRow(
        id=f"{source.id}-{at.id}",
        text=text,
        pill=None if at.over else NOT_OVER,
        sessions=sessions,
        records=records,
        share=_share(records, most),
        days=drawn(days, sessions_of(text, sessions), "l"),
        runs=tuple(run_row(ctx, plans[run.plan.plan_id], run) for run in runs),
        new_runs=tuple(
            views.Action(
                "link",
                "New run",
                f"{reader.plan.href}/runs/new?{urlencode({'source': source.id, 'period': at.id})}",
                note=reader.plan.short if len(can) > 1 else None,
            )
            for reader in can
        ),
    )


def _share(size: int, most: int) -> int:
    """0 to 100, of the largest. Something is never drawn as nothing."""
    return max(1, round(100 * size / most)) if size else 0


# ---------------------------------------------------------------- Home


def blocks(ctx: Context, person: Person, plans: Sequence[SeenPlan]) -> tuple[views.DataBlock, ...]:
    """Home's blocks: one a data source that a run of a plan would read (the source of its last
    run, else the one it names), else the first source."""
    offered = counts.offered(ctx.settings)
    wanted = {source.id for plan in plans if (source := ctx.runs.source(plan.id)) is not None}
    found = []
    for source in [one for one in offered if one.id in wanted] or offered[:1]:
        total = _total(ctx, source)
        line = words_run.NOT_COUNTED
        if total is not None:
            line = words_run.holds(total.sessions, total.records, total.dates)
        read = {
            run.scope.period
            for plan in plans
            for run in plan.runs
            if context.reported(run)
            and run.scope.source_id == source.id
            and claims(run).simulated == (ctx.config.run_mode == "demo")
        }
        columns = _last_months(ctx, total.months if total is not None else ())
        most = max((sessions for _, sessions in columns), default=0)
        found.append(
            views.DataBlock(
                id=source.id,
                line=line,
                months=tuple(
                    views.DataMonth(
                        text=words.month(at.id)[:3],
                        period=words.month(at.id),
                        sessions=sessions,
                        height=_share(sessions, most),
                        covered=at.id in read,
                        over=at.over,
                    )
                    for at, sessions in columns
                ),
            )
        )
    return tuple(found)


def _last_months(
    ctx: Context, months: Sequence[tuple[counts.Period, int, int]]
) -> list[tuple[counts.Period, int]]:
    """The calendar months up to the newest with a record, oldest first. One in between that
    holds nothing has its place: 0 sessions."""
    if not months:
        return []
    held = {at.id: sessions for at, sessions, _ in months}
    year, number = map(int, months[0][0].id.split("-"))
    out: list[tuple[counts.Period, int]] = []
    first = months[-1][0].start
    while len(out) < MONTHS_SHOWN:
        at = counts.period(f"{year:04}-{number:02}", ctx.config.now())
        if at is None or at.start < first:
            break
        out.append((at, held.get(at.id, 0)))
        year, number = (year, number - 1) if number > 1 else (year - 1, 12)
    return out[::-1]
