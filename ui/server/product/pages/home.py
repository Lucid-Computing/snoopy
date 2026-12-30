"""Home: what needs this person, what waits on the others, the plans, the latest results, the
data and what happened."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from server.display import MONTHS, plural
from server.product import counts, views, words, words_home
from server.product.models import Person
from server.product.pages import activity, context, shell
from server.product.pages import data as data_pages
from server.product.pages import plans as plan_cards
from server.product.pages import runs as run_pages
from server.product.pages.context import Context

PLANS, RUNS, EVENTS = 4, 4, 7  # at most
DAYS, MONTHS_READ = 56, 3  # the bars of a chart: eight weeks, read from the newest months


def home(ctx: Context, person: Person) -> views.HomePage:
    plans, unread, runs = context.all_plans(ctx, person)
    lab, first = person.party == "lab", not plans and not unread
    names = ctx.config.names
    cards = shell.first_lit(
        [
            replace(card, plan=one.short) if len(plans) > 1 else card
            for one in plans
            for card in shell.needs(ctx, person, one)
        ]
    )
    h1, line = words_home.heading(len(cards)), None
    if first:
        h1 = words_home.FIRST_LAB if lab else words_home.FIRST_AUDITOR
        line = words_home.READS_ONLY if lab else words_home.appears(names["lab"])
    blocks = tuple(_by_day(ctx, block) for block in data_pages.blocks(ctx, person, plans))
    events = activity.latest(ctx, person, EVENTS)
    return views.HomePage(
        frame=context.frame(["Home"]),
        h1=h1,
        line=line,
        first=first,
        stops=_stops(lab) if first else (),
        connect=plan_cards.connect_action(True) if first and lab else None,
        help=views.HelpLink("How Snoopy works", "journey") if first else None,
        unreadable=words_home.unreadable(unread),
        needs=cards,
        waiting_title=words_home.waiting_title(person, names),
        waiting=tuple(row for one in plans for row in shell.waits(ctx, person, one)),
        plans=tuple(plan_cards.card(ctx, person, one) for one in plans[:PLANS]),
        runs=run_pages.run_list(ctx, plans, runs, RUNS),
        data=blocks,
        data_empty=None if blocks else views.Empty(words_home.NO_DATA),
        activity=events,
        activity_empty=None if events else views.Empty(words_home.NO_EVENT),
        days=activity.by_day(ctx, events),
    )


def _by_day(ctx: Context, block: views.DataBlock) -> views.DataBlock:
    """The block with its chart: the sessions of each day, for the eight weeks that end on the
    newest day with a record. A session counts on the day of its first record of the month.
    Without counts the block stays as it is."""
    source = next((one for one in counts.offered(ctx.settings) if one.id == block.id), None)
    now = ctx.config.now()
    months = counts.months(ctx.settings, source, now) if source is not None else None
    if not months:
        return block
    read: list[tuple[date, int | None]] = []  # None: no record can be on that day
    year, number = months[0][0].start.year, months[0][0].start.month
    for _ in range(MONTHS_READ):
        at = counts.period(f"{year:04}-{number:02}", now)
        held = counts.days(ctx.settings, source, at, now) if at is not None else None
        if held is None or not any(count is not None for count in held):
            break  # not known, or before the source begins
        read = [(date(year, number, n), count) for n, count in enumerate(held, 1)] + read
        year, number = (year, number - 1) if number > 1 else (year - 1, 12)
    # The last days can hold records of sessions that began before: the chart ends with them.
    newest = months[0][0]
    records = counts.selected(ctx.settings, source, newest.start, newest.end) or ()
    last = words.instant(max((one.time for one in records), default=0)).date()
    while read and not read[-1][1] and read[-1][0] > last:
        read.pop()
    while read and read[0][1] is None:
        read.pop(0)
    found = [(day, count or 0) for day, count in read[-DAYS:]]
    most = max((count for _, count in found), default=0)
    if not most:
        return block
    days = tuple(
        views.DataDay(
            date=day.isoformat(),
            text=f"{day.day} {MONTHS[day.month - 1]} {day.year}: {plural(count, 'session')}",
            sessions=count,
            height=max(1, round(100 * count / most)) if count else 0,
            month=MONTHS[day.month - 1] if day.day == 1 or not i else "",
        )
        for i, (day, count) in enumerate(found)
    )
    begun = max(i for i, day in enumerate(days, 1) if day.sessions)
    return replace(block, days=days[:begun], quiet=days[begun:], most=most)


def _stops(lab: bool) -> tuple[views.Stop, ...]:
    made = [views.Stop(i, *stop) for i, stop in enumerate(words_home.STOPS, 1)]
    if lab:
        name, line, _ = words_home.STOPS[0]
        made[0] = views.Stop(1, name, line, "You")
    return tuple(made)
