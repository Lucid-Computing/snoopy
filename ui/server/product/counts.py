"""What a log source holds, by calendar month, from metadata alone. No text is
read, and only totals reach a page: no session, title or sender.

A period follows the box's rule: its start is included, its end excluded, on each record's
time. A session counts when it has a record inside."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal

from aiab.baked.graph import select_records

from server import proxylogs
from server.config import LogSource, Settings

KINDS = ("proxy", "logger", "plant")  # the box refuses the ids of Slack and GitHub records
MONTH = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])")


@dataclass(frozen=True)
class Period:
    id: str  # "2026-12"
    start: datetime
    end: datetime  # excluded
    over: bool


@dataclass(frozen=True)
class Held:
    sessions: int
    records: int
    kept_sessions: int | None  # None with basis "keywords": decided inside the box
    kept_records: int | None
    basis: Literal["metadata", "keywords"]


# ---------------------------------------------------------------- the records of a source

# By source: the index as proxylogs gave it, and its records with their sessions. The index
# is another list as soon as a file changes, so the same list means the same records.
_grouped: dict[str, tuple[list[proxylogs.Record], list[proxylogs.Record], int]] = {}
LAST = 253_402_300_800  # the first second of the year 10000, which no date can hold


def _records(settings: Settings, source: LogSource) -> list[proxylogs.Record] | None:
    """Every record of the source that says a time, each with the session it belongs to. None:
    not known. A plant's hub lists its runs by size, and a source this server downloads is
    not here before the first download."""
    found = _read(settings, source)
    return None if found is None else found[0]


def without_time(settings: Settings, source: LogSource) -> int:
    """The box records that belong to no month: their line has no time, or one that is no
    date, such as milliseconds in the place of seconds. No count and no run holds them."""
    found = _read(settings, source)
    return 0 if found is None else found[1]


def _read(settings: Settings, source: LogSource) -> tuple[list[proxylogs.Record], int] | None:
    if source.hub:
        return None
    try:
        index = proxylogs.load_index(settings, source)
    except OSError:
        return None
    if not index and source.fetches and proxylogs.status(source)["at"] is None:
        return None
    known = _grouped.get(source.id)
    if known is None or known[0] is not index:
        timed = [r for r in index if _has_time(r)]
        records = [r for s in proxylogs.sessions(timed) for r in s.records]
        lost = sum(len(_kinds(r)) for r in index if not _has_time(r))
        known = (index, records, lost)
        _grouped[source.id] = known
    return known[1:]


def _has_time(record: proxylogs.Record) -> bool:
    return math.isfinite(record.time) and 0 < math.floor(record.time) < LAST


def _time(record: proxylogs.Record) -> float:
    """The time the box reads: a call's is sent in whole seconds."""
    return math.floor(record.time) if isinstance(record, proxylogs.Request) else record.time


def _kinds(record: proxylogs.Record) -> list[str]:
    """The kind of each box record this one becomes: one a part."""
    parts = proxylogs.call_parts(record) if isinstance(record, proxylogs.Request) else record.parts
    return [kind for kind, _ in parts]


def selected(
    settings: Settings,
    source: LogSource,
    start: datetime,
    end: datetime,
    agents: Iterable[str] | None = None,
) -> list[proxylogs.Record] | None:
    """The records of [start, end), of these senders when they are given. Counting and a run
    on a box both start here, so a run reads what the page counted. None: not known."""
    records = _records(settings, source)
    if records is None:
        return None
    first, last = start.timestamp(), end.timestamp()
    wanted = None if agents is None else set(agents)
    return [
        r
        for r in records
        if first <= _time(r) < last and (wanted is None or r.who in wanted) and _kinds(r)
    ]


# ---------------------------------------------------------------- the plan's log source


def log_step(plan: dict) -> dict:
    """The plan's one log source step."""
    return next(node for node in plan["nodes"] if node["type"] == "input_logs")


def _instant(text: str) -> datetime:
    when = datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ValueError("a time without a zone")
    return when.astimezone(UTC)


def senders(plan: dict) -> tuple[str, ...] | None:
    """The senders the box holds a run to, or None. The box enforces a scope only when the
    plan gives both dates and at least one sender."""
    scope = log_step(plan)["config"]["input_scope"]
    if scope.get("window_start") and scope.get("window_end") and scope.get("agents"):
        return tuple(sorted(scope["agents"]))
    return None


def within(period: Period, plan: dict, now: datetime) -> Period | None:
    """The period, cut to the dates the plan pins. None when nothing is left, and for dates
    without a time zone: the box could not compare them with a record's time."""
    if senders(plan) is None:
        return period
    scope = log_step(plan)["config"]["input_scope"]
    try:
        first, last = _instant(scope["window_start"]), _instant(scope["window_end"])
    except (ValueError, TypeError, OverflowError):
        return None
    start, end = max(period.start, first), min(period.end, last)
    if start >= end:
        return None
    return replace(period, start=start, end=end, over=end <= now)


# ---------------------------------------------------------------- counts


def offered(settings: Settings) -> list[LogSource]:
    """The sources a run can read: of a kind the box accepts, with records here or on the
    server they are downloaded from."""
    return [
        source
        for source in settings.log_sources
        if source.kind in KINDS and (source.fetches or any(_read(settings, source) or ()))
    ]


def period(period_id: str, now: datetime) -> Period | None:
    """The calendar month with this id, in UTC. None for any other text."""
    match = MONTH.fullmatch(period_id)
    if match is None:
        return None
    year, month = int(match[1]), int(match[2])
    try:
        start = datetime(year, month, 1, tzinfo=UTC)
        end = datetime(year + month // 12, month % 12 + 1, 1, tzinfo=UTC)
    except ValueError:  # the years 0 and 10000
        return None
    return Period(period_id, start, end, end <= now)


@dataclass(frozen=True)
class _Month:
    sessions: int
    records: int
    first: dict[int, int]  # day of the month: the sessions whose first record there is on it


# By source, as _grouped: one pass over the records gives the months and their days together.
_calendars: dict[str, tuple[list[proxylogs.Record], dict[str, _Month]]] = {}


def _by_month(records: Iterable[proxylogs.Record]) -> dict[str, _Month]:
    begun: dict[str, dict[str, float]] = {}  # month: session: the time of its first record
    sizes: Counter[str] = Counter()
    for record in records:
        kinds, when = _kinds(record), _time(record)
        if not kinds:  # nothing to send
            continue
        month = f"{datetime.fromtimestamp(when, UTC):%Y-%m}"
        sessions = begun.setdefault(month, {})
        sessions[record.session_id] = min(when, sessions.get(record.session_id, when))
        sizes[month] += len(kinds)
    return {
        month: _Month(
            len(sessions),
            sizes[month],
            Counter(datetime.fromtimestamp(when, UTC).day for when in sessions.values()),
        )
        for month, sessions in begun.items()
    }


def _calendar(settings: Settings, source: LogSource) -> dict[str, _Month] | None:
    records = _records(settings, source)
    if records is None:
        return None
    known = _calendars.get(source.id)
    if known is None or known[0] is not records:
        known = (records, _by_month(records))
        _calendars[source.id] = known
    return known[1]


def months(
    settings: Settings, source: LogSource, now: datetime
) -> list[tuple[Period, int, int]] | None:
    """Period, sessions, records, newest first. None: not known."""
    found = _calendar(settings, source)
    if found is None:
        return None
    out = []
    for month in sorted(found, reverse=True):
        when = period(month, now)
        if when is not None:
            out.append((when, found[month].sessions, found[month].records))
    return out


def days(
    settings: Settings,
    source: LogSource,
    period: Period,
    now: datetime,
    agents: Iterable[str] | None = None,
) -> tuple[int | None, ...] | None:
    """The sessions of each day of the period's month, in UTC. A session counts on the day of
    its first record inside the period, so the days add up to the period's sessions. A day is
    None when no record can be there: outside the period, before the source begins, or still
    to come. The whole is None when the counts are not known. ``period`` may be cut to a plan's
    dates, and ``agents`` are then the senders it names."""
    known = _calendar(settings, source)
    if known is None:
        return None
    first = datetime(period.start.year, period.start.month, 1, tzinfo=UTC)
    after = datetime(first.year + first.month // 12, first.month % 12 + 1, 1, tzinfo=UTC)
    if agents is None and (period.start, period.end) == (first, after):
        held = known.get(f"{first:%Y-%m}")
    else:
        chosen = selected(settings, source, period.start, period.end, agents) or ()
        held = _by_month(chosen).get(f"{first:%Y-%m}")
    found = held.first if held is not None else {}
    begins = min(known, default=None)
    start = after
    if begins is not None:
        year, month = map(int, begins.split("-"))
        start = datetime(year, month, min(known[begins].first), tzinfo=UTC)

    def of(number: int) -> int | None:
        day = first + timedelta(days=number - 1)
        inside = day < period.end and day + timedelta(days=1) > period.start
        if found.get(number) or (inside and start <= day <= now):
            return found.get(number, 0)
        return None

    return tuple(of(number) for number in range(1, (after - first).days + 1))


def tally(records: list[proxylogs.Record], plan: dict) -> Held:
    """What these records are, and what the plan's log source keeps of them. The filter is
    the box's own, run on the records without their text; a plan that looks for words is
    therefore not worked out here."""
    step = log_step(plan)
    blank = [
        {"kind": kind, "agent_id": r.who, "session_id": r.session_id, "content": ""}
        for r in records
        for kind in _kinds(r)
    ]
    sessions = len({r["session_id"] for r in blank})
    if any(step["config"]["filter"].get("keywords") or ()):
        return Held(sessions, len(blank), None, None, "keywords")
    kept = select_records(step, blank)
    return Held(sessions, len(blank), len({r["session_id"] for r in kept}), len(kept), "metadata")


def held(settings: Settings, source: LogSource, period: Period, plan: dict) -> Held | None:
    """What the period holds for this plan, within the dates and senders it pins. All zero
    when the plan leaves nothing of the period. None: not known."""
    cut = within(period, plan, period.end)
    if cut is None:
        return tally([], plan)
    records = selected(settings, source, cut.start, cut.end, senders(plan))
    return None if records is None else tally(records, plan)


def choices(
    settings: Settings, source: LogSource, plan: dict, now: datetime
) -> list[tuple[Period, Held]] | None:
    """The months a run of this plan can cover, newest first, each with what it holds for the
    plan. A month the plan's scope leaves empty is not in the list. None: not known."""
    found = months(settings, source, now)
    if found is None:
        return None
    pairs = [(month, held(settings, source, month, plan)) for month, _, _ in found]
    return [(month, counted) for month, counted in pairs if counted and counted.records]
