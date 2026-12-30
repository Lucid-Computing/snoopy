"""Activity, and its latest rows for Home. ``ctx.activity.read`` gives the events; the
sentences are in words_home.py."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import timedelta
from itertools import groupby
from urllib.parse import urlencode

from server import display
from server.product import views, words_home
from server.product.activity import GROUPS, Happening
from server.product.models import Person, RunRecord
from server.product.pages import context
from server.product.pages.context import Context, SeenPlan
from server.product.render import hm

PAGE = 50  # events
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z")
OF_DISCUSSION = ("reviewed", "commented", "line", "resolved")  # what they are about is said there
FAILED = ("not_built", "stopped", "interrupted")


def activity(
    ctx: Context, person: Person, plan: str | None, kind: str | None, before: str | None
) -> views.ActivityPage:
    """An unknown ``plan``, ``kind`` or ``before`` is as if it was not asked for."""
    plans, _, runs = context.all_plans(ctx, person)
    plan = plan if any(one.id == plan for one in plans) else None
    kind = kind if kind in GROUPS else None
    before = before if before and TIME.fullmatch(before) and display.moment(before) else None
    found, more = ctx.activity.read(person, plan_id=plan, group=kind, before=before, limit=PAGE)
    rows = _rows(ctx, found, plans, runs)
    empty = None
    if not rows:
        filtered = plan or kind or before
        text = words_home.NO_EVENT_OF_THIS_KIND if filtered else words_home.NO_EVENT
        empty = views.Empty(text)
    return views.ActivityPage(
        frame=context.frame(["Activity"]),
        kinds=tuple(
            views.FilterChoice(text, _address(kind=key, plan=plan), key == (kind or ""))
            for key, text in words_home.KINDS
        ),
        plans=_plan_filter(plans, plan, kind),
        days=by_day(ctx, rows),
        empty=empty,
        earlier=(
            views.Link(words_home.EARLIER, _address(kind=kind, plan=plan, before=more))
            if more
            else None
        ),
    )


def latest(ctx: Context, person: Person, limit: int = 6) -> tuple[views.ActivityRow, ...]:
    plans, _, runs = context.all_plans(ctx, person)
    found, _ = ctx.activity.read(person, limit=limit)
    return tuple(_rows(ctx, found, plans, runs)[:limit])


def _address(**query: str | None) -> str:
    chosen = {key: value for key, value in query.items() if value}
    return f"/activity?{urlencode(chosen, safe=':')}" if chosen else "/activity"


def _plan_filter(
    plans: list[SeenPlan], chosen: str | None, kind: str | None
) -> tuple[views.FilterChoice, ...]:
    if len(plans) < 2:
        return ()
    everything = views.FilterChoice(words_home.ALL_PLANS, _address(kind=kind), chosen is None)
    named = sorted(plans, key=lambda one: one.short.casefold())
    return (
        everything,
        *(
            views.FilterChoice(one.short, _address(kind=kind, plan=one.id), one.id == chosen)
            for one in named
        ),
    )


def by_day(ctx: Context, rows: Iterable[views.ActivityRow]) -> tuple[views.DayGroup, ...]:
    """Rows that are newest first, under the name of their day."""
    now = ctx.config.now()
    names = {display.day(now): "Today", display.day(now - timedelta(days=1)): "Yesterday"}
    return tuple(
        views.DayGroup(names.get(day, day), tuple(group))
        for day, group in groupby(rows, key=lambda row: display.day(row.at))
    )


def _rows(
    ctx: Context, found: Iterable[Happening], plans: list[SeenPlan], runs: list[RunRecord]
) -> list[views.ActivityRow]:
    known = {plan.id: plan for plan in plans}
    ran = {(run.plan.plan_id, run.number): run for run in runs}
    rows = []
    for one in found:
        short = context.short_name(one.plan_id)
        text = words_home.event(one, short, ctx.config.names)
        if text is None:
            continue
        plan = known.get(one.plan_id)
        if plan is not None and plan.record.created != one.plan_created:
            plan = None  # the id belongs to another plan now
        obj = _obj(ctx, one, plan, ran) if plan is not None else None
        row = views.ActivityRow(
            one.at, hm(one.at), one.group, one.kind, text, short, obj, one.kind in FAILED
        )
        rows.append(row)
    return rows


def _obj(
    ctx: Context, one: Happening, plan: SeenPlan, ran: dict[tuple[str, int], RunRecord]
) -> views.Obj | None:
    """Where the event leads: what its sentence is about."""
    if one.run is not None:
        run = ran.get((plan.id, one.run))
        return context.run_obj(ctx, plan, run) if run is not None else None
    if one.commit is not None:
        return context.commit_obj(plan, one.commit)
    if one.n is not None:
        tab = "discussion" if one.kind in OF_DISCUSSION else ""
        return context.version_obj(ctx, plan, one.n, tab=tab)
    return context.plan_obj(ctx, plan)
