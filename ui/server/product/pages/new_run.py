"""New run: what runs, the data source, the month, and the start.

The data source is chosen here, with the period: it is no setting of the plan. One source is a
fact; several are a choice, and choosing one draws the page again with its months."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from urllib.parse import urlencode

from aiab.baked.bundle import PARTIES

from server.config import LogSource
from server.display import plural
from server.product import counts, drawing, meaning, views, words, words_run, words_version
from server.product.models import Person
from server.product.pages import context
from server.product.pages.context import Context, SeenPlan
from server.product.pages.runs import CAN_START

NOT_OVER = views.Pill(words_run.NOT_OVER, "quiet")


def kinds_of(document: dict) -> str:
    """requests only"""
    return words_run.kinds(counts.log_step(document)["config"]["filter"].get("kinds") or ())


def drawn(
    days: Sequence[int | None] | None, label: str, size: drawing.Size = "s", *, titled: bool = True
) -> views.MonthDrawing | None:
    """The sessions of each day as bars. ``size``: "s" in a card, "l" with its axis.
    ``titled``: a bar says its figure when it is pointed at."""
    if days is None:
        return None
    svg, most = drawing.bars(days, label, size, titled=titled)
    return views.MonthDrawing(svg, drawing.bars_caption(most))


def sessions_of(period_text: str, sessions: int) -> str:
    """The name of the drawing of a month."""
    return f"{period_text}: {plural(sessions, 'session')}"


def held_line(ctx: Context, source: LogSource) -> str:
    """59 sessions, 1,911 records, 9 Nov to 27 Dec 2026. "Counts are not known yet" when the
    source does not give them."""
    months = counts.months(ctx.settings, source, ctx.config.now())
    if months is None:
        return words_run.NOT_COUNTED
    if not months:
        return words_run.holds(0, 0, "")
    held = counts.selected(ctx.settings, source, months[-1][0].start, months[0][0].end) or []
    times = [record.time for record in held]
    dates = words.days(words.instant(min(times)), words.instant(max(times))) if times else ""
    records = sum(count for _, _, count in months)
    return words_run.holds(len({record.session_id for record in held}), records, dates)


def _options(
    ctx: Context, plan: SeenPlan, chosen: LogSource | None, period: str | None
) -> tuple[views.SourceOption, ...]:
    def href(source: LogSource) -> str:
        query = {"source": source.id} | ({"period": period} if period else {})
        return f"{plan.href}/runs/new?{urlencode(query)}"

    return tuple(
        views.SourceOption(
            id=source.id,
            label=context.shown(source.label),
            line=held_line(ctx, source),
            chosen=chosen is not None and source.id == chosen.id,
            href=href(source),
        )
        for source in counts.offered(ctx.settings)
    )


def new_run(
    ctx: Context,
    person: Person,
    plan_id: str,
    period: str | None,
    error: str | None = None,
    source: str | None = None,
) -> views.NewRunPage | None:
    """``error``: the sentence of a start that was refused. ``source``: the data source that
    was asked for; one this server does not offer is as if none was."""
    plan = context.open_plan(ctx, person, plan_id)
    if plan is None:
        return None
    n, names = plan.agreed, ctx.config.names
    simulated = ctx.config.run_mode == "demo"
    chosen = ctx.runs.source(plan_id, source) or ctx.runs.source(plan_id)
    newer = plan.open.current if plan.open is not None and plan.open.current != n else None
    ref = plan.ref(n) if n else None
    here = f"{plan.href}/runs/new"
    page = views.NewRunPage(
        frame=context.frame(("New run", plan.short), context.plan_crumbs(plan, "runs", "New run")),
        plan=context.plan_obj(ctx, plan),
        blocked=None,
        blocked_obj=None,
        version=context.version_obj(ctx, plan, n) if n else None,
        tag=(n, ref.digest) if n and ref else None,
        agreed=words_run.agreed_on(plan.record.agreed[-1].at) if n else "",
        proposed=words_run.proposed(newer) if n and newer else None,
        sources=_options(ctx, plan, chosen, period),
        source=chosen.id if chosen else "",
        periods=(),
        period_help=views.HelpLink("Period", "data"),
        fields=(),
        simulated=simulated,
        kind_text="",
        kind_help=views.HelpLink("Simulated", "demo") if simulated else None,
        start=views.Action(
            "post",
            words_run.START_SIMULATED if simulated else "Start run",
            here,
            look="main",
            busy="Starting",
            replace=True,
            off=words_run.CHOOSE,
        ),
        start_names=None if simulated else words_run.START_OVER,
        cancel=views.Action("link", "Cancel", f"{plan.href}/runs", look="quiet"),
        error=error,
    )

    def blocked(text: str, obj: views.Obj | None = None) -> views.NewRunPage:
        return replace(page, blocked=text, blocked_obj=obj, start=replace(page.start, off=text))

    why = ctx.runs.ready(plan_id, chosen.id if chosen else None)
    if n is None or why == "not_agreed":
        waits = plan.open.current if plan.open is not None else None
        obj = context.version_obj(ctx, plan, waits) if waits else None
        return blocked(words_run.not_agreed_yet(plan.standing), obj)
    if why == "damaged":
        return blocked(words_version.damaged(n))
    if why == "signature":
        given = plan.signed(n)
        broken = [party for party in PARTIES if given[party] is None]
        return blocked(words_run.broken_signature(n, broken, names), page.version)
    if chosen is None or why == "no_source":
        return blocked(words_run.NO_SOURCES)
    side, problem = context.side(ctx, plan_id, n)
    if side is None:
        return blocked(problem or words_version.damaged(n))
    leaves = meaning.leaves(side)
    released = [context.shown(row.name) for row in leaves.values]
    before = (
        words_run.simulated_before(side.version.sample, names)
        if simulated
        else words_run.real_before(n, len(released), names, leaves.records, leaves.free_text)
    )
    page = replace(
        page,
        fields=tuple(
            views.ExitField(name, row.type)
            for name, row in zip(released, leaves.values, strict=True)
        ),
        kind_text=before,
    )

    # From here the form stands: a source that holds nothing for the plan says so in the place
    # of its months, and another source can still be chosen.
    def nothing(text: str) -> views.NewRunPage:
        if len(page.sources) < 2:
            return blocked(text)
        return replace(page, blocked=text, start=replace(page.start, off=text))

    if why == "empty":
        return nothing(words_run.holds_nothing(chosen.id))
    if why == "outside_scope":
        return nothing(words_run.outside_scope(chosen.id))
    if why not in CAN_START:
        return blocked(words_run.not_started(why or "").text)
    choices = counts.choices(ctx.settings, chosen, side.plan, ctx.config.now())
    if choices is None:
        return nothing(words_run.COUNTS_UNKNOWN)
    cards = tuple(_card(ctx, plan, chosen, side.plan, at, held, period) for at, held in choices)
    picked = next((card for card in cards if card.chosen), None)
    start = replace(page.start, off=None if picked else words_run.CHOOSE)
    if picked and not simulated:
        start = replace(start, text=f"{words_run.START_OVER}{picked.text}")
    return replace(page, periods=cards, start=start)


def _card(
    ctx: Context,
    plan: SeenPlan,
    source: LogSource,
    document: dict,
    at: counts.Period,
    held: counts.Held,
    chosen: str | None,
) -> views.PeriodCard:
    """A month, with what the plan's own dates and senders leave of it."""
    now, text = ctx.config.now(), words.month(at.id)
    details = [
        words_run.reads("The plan", held.kept_records, held.records, kinds_of(document)),
        words_run.from_sessions(held.kept_sessions, held.sessions),
    ]
    month, year = text.split()
    cut = counts.within(at, document, now) or at
    days = counts.days(ctx.settings, source, cut, now, counts.senders(document))
    return views.PeriodCard(
        id=at.id,
        year=year,
        month=month,
        text=text,
        pill=None if at.over else NOT_OVER,
        sessions=held.sessions,
        records=held.records,
        days=drawn(days, sessions_of(text, held.sessions), titled=False),
        chosen=at.id == chosen,
        details=tuple(detail for detail in details if detail),
        covered=_covered_by(ctx, plan, source, at.id),
    )


def _covered_by(
    ctx: Context, plan: SeenPlan, source: LogSource, period_id: str
) -> views.CoveredBy | None:
    """The newest result of the version that runs over this month of this source. A simulated
    run covers nothing on a server that has a box."""
    for run in plan.runs:
        if (
            context.reported(run)
            and run.mode == ctx.config.run_mode
            and run.scope.source_id == source.id
            and (run.plan.n, run.scope.period) == (plan.agreed, period_id)
        ):
            obj = context.run_obj(ctx, plan, run)
            return views.CoveredBy(words_run.covered_by(run.number), obj)
    return None
