"""How every page writes a date, a number, a digest and a message: one form each, as Jinja
filters. They are for display only. The server's own strings (`started_short`, a session's
title, `outcome()`) stay as they are, because tests and the builder's picker read them."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from jinja2 import Environment
from markupsafe import Markup, escape

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
MONTH_NAMES = (
    "January February March April May June July August September October November December"
).split()
FIRST_WORDS = 72  # characters: the longest first clause the marker takes when a shorter one exists


# --------------------------------------------------------------------------- dates, always UTC


def moment(value: Any) -> datetime | None:
    """A time as the server holds it (ISO text, seconds since 1970, a datetime) in UTC.
    Text without a zone is UTC already. None when there is no time in it."""
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        if isinstance(value, int | float):
            return datetime.fromtimestamp(value, UTC)
        found = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    except (ValueError, OverflowError, OSError):
        return None
    return found.replace(tzinfo=UTC) if found.tzinfo is None else found.astimezone(UTC)


def _dated(value: Any, missing: str, form) -> str:
    found = moment(value)
    if found is not None:
        return form(found)
    return missing if value is None or value == "" else str(value)


def day(value: Any, missing: str = "not recorded") -> str:
    """28 Dec 2026"""
    return _dated(value, missing, lambda t: f"{t.day} {MONTHS[t.month - 1]} {t.year}")


def day_time(value: Any, missing: str = "not recorded") -> str:
    """28 Dec 2026, 09:12"""
    return _dated(value, missing, lambda t: f"{day(t)}, {t:%H:%M}")


def day_time_short(value: Any, missing: str = "not recorded") -> str:
    """28 Dec, 09:12: under a heading that names the month and the year."""
    return _dated(value, missing, lambda t: f"{t.day} {MONTHS[t.month - 1]}, {t:%H:%M}")


def month(value: Any, missing: str = "No date") -> str:
    """December 2026: the heading of a group of rows."""
    return _dated(value, missing, lambda t: f"{MONTH_NAMES[t.month - 1]} {t.year}")


def clock(value: Any, missing: str = "not recorded") -> str:
    """09:12:45: the time of a step."""
    return _dated(value, missing, lambda t: f"{t:%H:%M:%S}")


def clock_short(value: Any, missing: str = "not recorded") -> str:
    """09:12"""
    return _dated(value, missing, lambda t: f"{t:%H:%M}")


_FORMS = {
    "day": day,
    "day_time": day_time,
    "day_time_short": day_time_short,
    "clock": clock,
    "clock_short": clock_short,
}


def time_tag(value: Any, form: str = "day_time", missing: str = "not recorded") -> Markup:
    """The same text in a <time>, with the exact value in `datetime` and on hover."""
    text = _FORMS[form](value, missing)
    found = moment(value)
    if found is None:
        return escape(text)
    exact = found.isoformat(timespec="seconds").replace("+00:00", "Z")
    return Markup('<time datetime="{0}" title="{0}">{1}</time>').format(exact, text)


# --------------------------------------------------------------------------- numbers and units


def number(value: Any, missing: str = "not known") -> str:
    """1,204. A fraction is shown as it is: a reported value is never rounded."""
    if value is None or value == "":
        return missing
    if isinstance(value, bool) or not isinstance(value, int | float):
        return str(value)
    return f"{int(value):,}" if float(value).is_integer() else str(value)


def plural(value: Any, one: str, many: str | None = None) -> str:
    """1 session, 2 sessions, 1,204 sessions"""
    return f"{number(value)} {one if value == 1 else many or one + 's'}"


def duration(seconds: Any, missing: str = "not recorded") -> str:
    """6 s, 16.7 s, 1 min 58 s, 2 h 5 min. One decimal only under a minute, when known."""
    if seconds is None or seconds == "":
        return missing
    value = max(0.0, float(seconds))
    if value < 60:
        if value.is_integer():
            return f"{int(value)} s"
        if value < 0.05:
            return "under 0.1 s"
        if round(value, 1) < 60:
            return f"{value:.1f} s"
    minutes, rest = divmod(round(value), 60)
    if minutes < 60:
        return f"{minutes} min {rest} s" if rest else f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


_UNITS = {"B": 1, "KB": 1 << 10, "MB": 1 << 20}


def size(value: Any, unit: str = "B", missing: str = "not known") -> str:
    """0.7 KB, 36.4 KB, 1.2 MB, 50 MB. A KB is 1,024 bytes, as everywhere in this server.
    `unit` says what `value` counts: "B" (bytes), "KB" or "MB"."""
    if value is None or value == "":
        return missing
    total = float(value) * _UNITS[unit]
    if total <= 0:
        return "0 KB"
    kilo = total / _UNITS["KB"]
    if kilo < 0.05:
        return "under 0.1 KB"
    if round(kilo, 1) < 1024:
        return f"{kilo:.1f} KB"
    return f"{total / _UNITS['MB']:.1f} MB".replace(".0 MB", " MB")


# --------------------------------------------------------------------------- digests


def bare(digest: Any) -> str:
    """The digest without its "sha256:"."""
    return str(digest or "").removeprefix("sha256:")


def short_hash(digest: Any) -> str:
    """The first 8 characters, for a list. The whole value goes in `title`."""
    return bare(digest)[:8]


def digits(digest: Any) -> Markup:
    """The digest where it is checked: groups of eight, the first and the last in bold. The
    gaps are CSS, so copied text is the digest alone. Goes inside <p class="digits">."""
    text = bare(digest)
    groups = [text[at : at + 8] for at in range(0, len(text), 8)]
    out = [
        Markup("<b>{}</b>" if at in (0, len(groups) - 1) else "<span>{}</span>").format(group)
        for at, group in enumerate(groups)
    ]
    return Markup("").join(out)


# --------------------------------------------------------------------------- words


def outcome_parts(title: str) -> dict[str, str]:
    """runs.outcome()'s title for display: its first words, what follows its dash, and how
    the first words are marked ("mark" ochre, "bad" red, "run" a step is running, "" plain).
    "Not flagged" is plain: it is not an all-clear."""
    first, _, rest = str(title).partition(" \u2014 ")
    tone = ""
    if first == "Flagged":
        tone = "mark"
    elif first in ("Execution failed", "Run stopped", "Run interrupted"):
        tone = "bad"
    elif first == "Running":
        tone = "run"
    return {"first": first, "rest": rest, "tone": tone}


def mark_first(text: Any, tone: str = "bad") -> Markup:
    """A failure message with its first words on the marker: up to its first full stop,
    colon or semicolon, or its first comma when that is long; all of it when it has none."""
    text = str(text or "").strip()
    if not text:
        return Markup("")
    ends = [found.end() for found in re.finditer(r"[.;:](?=\s)", text)]
    if not ends or ends[0] > FIRST_WORDS:
        ends += [found.end() for found in re.finditer(r",(?=\s)", text)]
    cut = min(ends) if ends else len(text)
    kind = "mark mark--bad" if tone == "bad" else "mark"
    return Markup('<span class="{}">{}</span>{}').format(kind, text[:cut], text[cut:])


FILTERS = {
    "day": day,
    "day_time": day_time,
    "day_time_short": day_time_short,
    "month": month,
    "clock": clock,
    "clock_short": clock_short,
    "time_tag": time_tag,
    "number": number,
    "plural": plural,
    "duration": duration,
    "size": size,
    "short_hash": short_hash,
    "digits": digits,
    "outcome_parts": outcome_parts,
    "mark_first": mark_first,
}


def register(env: Environment) -> None:
    env.filters.update(FILTERS)
