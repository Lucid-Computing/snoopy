"""What the Logs pages say and draw about sessions: names, summaries, marks and bars. Times,
counts, statuses and sizes only: nothing here reads or returns what was said (MAC-377).

The server's own strings (a session's `title`, `started_short`) stay as they are, because
the builder's picker reads them; these are the page's words for the same facts."""

from __future__ import annotations

import re
from typing import Any

from server import display
from server.githublogs import GitHubPost
from server.plantlogs import TABLE_AGENTS, PlantPart, PlantRecord
from server.slacklogs import SlackMessage

MARK_STEP = 3  # px between two marks of a row
MARKS_MAX = 88  # more requests than this are one solid bar, as wide as this many marks
STRIP_HEIGHT, STRIP_LOW = 76, 3  # px: the largest request's bar, and the least a bar can be
STRIP_BAR = 3  # px: how wide a bar is
STRIP_MIN = 3  # requests: fewer have no shape to show
DAY = 24 * 3600
SECONDS_UNDER = 8 * 60  # s: a session this short is written with its seconds


def unit(kind: str) -> str:
    """What one record of a log source is called on the page."""
    return {"slack": "message", "github": "post", "plant": "record"}.get(kind, "request")


def failed(record: Any) -> bool:
    """A request that was answered with an error. One without a status is not known, which
    is not the same: it is never counted here."""
    status = getattr(record, "status", None)
    return isinstance(status, int) and bool(status) and not 200 <= status < 300


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _in_order(values: Any) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))


# --------------------------------------------------------------------------- names


def run_and_part(record: PlantRecord | PlantPart) -> tuple[str, str]:
    """A plant session's run and which of its logs it is: ("lr-sweep", "Slurm jobs")."""
    run, _, part = record.label.rpartition(" · ")
    return run, part


def place(session: Any) -> str:
    """Where a session was written: a Slack channel, a GitHub thread, a plant's run."""
    first = session.records[0]
    if isinstance(first, SlackMessage):
        return f"#{first.channel}"
    if isinstance(first, GitHubPost):
        return f"{first.repo} commits" if " · " in session.id else session.id
    if isinstance(first, PlantRecord | PlantPart):
        return run_and_part(first)[0]
    return ""


def name(session: Any) -> str:
    """The title of a session's page: who and when, or the thread, or the run."""
    first = session.records[0]
    if isinstance(first, PlantRecord | PlantPart):
        return ", ".join(run_and_part(first))
    if isinstance(first, GitHubPost):
        return f"{place(session)}, {display.day(first.time)}" if " · " in session.id else session.id
    return f"{place(session) or session.who}, {display.day_time(first.time)}"


def row_name(session: Any, kind: str) -> str:
    """The whole row in words, for the link that covers it."""
    first = session.records[0]
    parts = [session.who, f"{display.day_time(first.time)} UTC"]
    if isinstance(first, PlantRecord | PlantPart):
        parts.insert(0, name(session))
    elif place(session):
        parts.insert(0, place(session))
    if isinstance(first, PlantPart):
        return ", ".join([*parts, first.size_text])
    bad = sum(map(failed, session.records))
    parts.append(display.plural(len(session.records), unit(kind)))
    return ", ".join([*parts, f"{bad} failed"] if bad else parts)


def matches(session: Any, kind: str, needle: str) -> bool:
    """Whether a search finds this session: in what its row and its month's heading show, in
    the server's own title (older links search in it), or at the start of its id."""
    needle = needle.lower()
    start = session.records[0].time
    row = row_name(session, kind)
    if not re.search(r"\d{4}", needle):  # "dec 2" is a day of December, not all of Dec 2026
        row = row.replace(display.day_time(start), display.day_time_short(start))
    shown = f"{session.title}\n{row}\n{display.month(start)}\n{session.model}".lower()
    return needle in shown or session.id.lower().startswith(needle)


# --------------------------------------------------------------------------- summaries


def _lasted(session: Any) -> str:
    """How long a session went on, to the minute from one minute up."""
    seconds = round(session.records[-1].time - session.records[0].time)
    if seconds >= 2 * DAY:
        return display.plural(round(seconds / DAY), "day")
    return display.duration(round(seconds / 60) * 60 if seconds >= 60 else seconds)


def _people(session: Any) -> str:
    who = _in_order(r.who for r in session.records)
    return _listed(who) if len(who) <= 4 else f"{len(who)} people"


def summary(session: Any, kind: str) -> str:
    """The line under a session's title: how many, how long, to what or by whom."""
    records = session.records
    n = len(records)
    text = display.plural(n, unit(kind))
    if kind == "plant":
        runs = len({r.run for r in records})
        if runs > 1:
            text += f" in {runs} runs"
        start, end = records[0].time, max(r.time for r in records)
        text += f", {display.day_time(start)}"
        if end - start >= 60:
            same = display.day(start) == display.day(end)
            text += f" to {display.clock_short(end) if same else display.day_time(end)}"
        text += " UTC"
        return text + (f", by {session.who}." if session.who not in TABLE_AGENTS else ".")
    if n > 1 and records[-1].time > records[0].time:
        text += f" in {_lasted(session)}"
    if kind == "github":
        return f"{text}, by {_people(session)}. Started {display.day_time(records[0].time)} UTC."
    if kind == "slack":
        return f"{text}, by {_people(session)}."
    models = _in_order(r.model for r in records)
    if models:
        text += f" to {_listed(models)}"
    bad = sum(map(failed, records))
    return f"{text}. {'It failed.' if n == 1 else f'{bad} failed.'}" if bad else f"{text}."


# --------------------------------------------------------------------------- drawings


def marks(session: Any, kind: str) -> dict[str, Any]:
    """One mark per record in the order they were sent, a failed one apart. Past MARKS_MAX a
    solid bar with the failed ones at their place: the number beside it carries the count."""
    records = session.records
    n = len(records)
    bad = [i for i, r in enumerate(records) if failed(r)]
    solid = n > MARKS_MAX
    step = MARKS_MAX * MARK_STEP / n if solid else MARK_STEP

    def at(i: int, top: int) -> str:
        return f"M{round(i * step + 0.5, 1):g} {top}V17"

    skip = set(bad)
    label = display.plural(n, unit(kind)) + (f", {len(bad)} failed" if bad else "")
    return {
        "width": round(n * step),
        "solid": solid,
        "good": "" if solid else "".join(at(i, 5) for i in range(n) if i not in skip),
        "bad": "".join(at(i, 0) for i in bad),
        "label": label,
    }


def strip(records: list[Any], chosen: Any) -> dict[str, Any] | None:
    """The requests of a session on its own time axis, each as tall as its size. None when
    there are too few, or no time between them, to show a shape. `x` is in percent of the
    width; `back` pulls a bar left in px, so the first and the last stay inside."""
    if len(records) < STRIP_MIN:
        return None
    start, end = records[0].time, records[-1].time
    span = end - start
    if span <= 0:
        return None
    largest = max(r.size for r in records) or 1
    bars = []
    for r in records:
        part = (r.time - start) / span
        bars.append(
            {
                "x": round(part * 100, 3),
                "back": round(part * STRIP_BAR, 2),
                "height": round(max(STRIP_LOW, r.size / largest * STRIP_HEIGHT), 1),
                "bad": failed(r),
                "on": r is chosen or r.id == chosen.id,
            }
        )
    bars.sort(key=lambda b: (b["on"], b["bad"]))  # what matters is drawn last, on top
    form = getattr(display, time_form(records))
    bad = sum(b["bad"] for b in bars)
    label = (
        f"{display.plural(len(records), 'request')} between {form(start)} and {form(end)} UTC, "
        f"the largest {display.size(largest)}" + (f", {bad} failed" if bad else "")
    )
    return {
        "bars": bars,
        "axis": [form(start + span * k / 4) for k in range(5)],
        "label": label,
    }


def time_form(records: list[Any]) -> str:
    """How a session's times are written: with the day when it runs past midnight, with
    seconds when the whole of it lasts a few minutes, else hours and minutes."""
    start, end = records[0].time, records[-1].time
    if display.day(start) != display.day(end):
        return "day_time_short"
    return "clock" if 0 < end - start < SECONDS_UNDER else "clock_short"


def posts(session: Any) -> list[dict[str, Any]]:
    """A thread's posts by who, when and how long. `share` is the length in percent of the
    longest one. An answer is a Slack reply, or a GitHub post under the one that opened it."""
    longest = max((len(r.text) for r in session.records), default=0) or 1
    out = []
    for r in session.records:
        if isinstance(r, SlackMessage):
            answer = bool(r.thread_ts and r.thread_ts != r.ts)
        else:
            answer = r.kind not in ("issue", "pull", "commit")
        length = len(r.text)
        out.append({"post": r, "answer": answer, "length": length, "share": length / longest * 100})
    return out


def months(rows: list[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    """Rows under the month their session started in, months in the order they first appear."""
    out: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        out.setdefault(display.month(row["session"].records[0].time), []).append(row)
    return list(out.items())
