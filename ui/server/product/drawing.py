"""Small drawings made of counts. A drawing holds numbers and nothing of a record."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from markupsafe import Markup, escape

STEP, SIZE, ROWS = 9, 7, 4  # pixels between two squares, their side, squares in a column


def month(counts: Sequence[int | None], label: str) -> tuple[Markup, int]:
    """One column a day, one square a session. None: no data for that day, before the source
    begins or still to come. With it, how many sessions one square stands for: 1, or more when
    a day holds more than ``ROWS``. A day with a session has at least one square."""
    most = max((n for n in counts if n), default=0)
    each = max(1, -(-most // ROWS))
    out = []
    for day, n in enumerate(counts):
        x = day * STEP
        if n is None:
            y = (ROWS - 1) * STEP + 0.5
            out.append(
                f'<rect class="d-later" x="{x + 0.5}" y="{y}" width="{SIZE - 1}"'
                f' height="{SIZE - 1}" rx="1.5"/>'
            )
        elif n == 0:
            y = (ROWS - 1) * STEP + 2
            out.append(
                f'<rect class="d-off" x="{x + 2}" y="{y}" width="{SIZE - 4}"'
                f' height="{SIZE - 4}" rx="1"/>'
            )
        else:
            out += [
                f'<rect class="d-on" x="{x}" y="{(ROWS - 1 - k) * STEP}" width="{SIZE}"'
                f' height="{SIZE}" rx="1.5"/>'
                for k in range(-(-n // each))
            ]
    width = max(len(counts) * STEP - 2, 1)
    return (
        Markup(
            '<svg class="days" viewBox="0 0 {} {}" preserveAspectRatio="xMinYMax meet"'
            ' role="img" aria-label="{}">{}</svg>'
        ).format(width, ROWS * STEP - 2, escape(label), Markup("".join(out))),
        each,
    )


def caption(each: int) -> str:
    """What the drawing of a month means. ``each`` is the second value of ``month``."""
    square = "a session" if each == 1 else f"up to {each} sessions"
    return f"One column is a day. One square is {square}."


# ---------------------------------------------------------------- bars

Size = Literal["s", "l"]
# By size: the height of the tallest bar, and of the line of figures under the axis.
_BARS: dict[str, tuple[int, int]] = {"s": (36, 0), "l": (84, 20)}
_NAMED = (1, 8, 15, 22, 29)  # the days named under a large chart
_WIDE = 0.76  # of a day's place: the bar


def bars(
    counts: Sequence[int | None], label: str, size: Size = "s", *, titled: bool = True
) -> tuple[Markup, int]:
    """The sessions of each day of a month as bars standing on one line, and the most in
    one day. The drawing takes the width of its place: x is in percent, y in pixels, so
    a bar keeps its corners. A day without a session is a piece of that line. None draws nothing
    there: no record can be, before the source begins or still to come. A day with a session is
    at least two pixels tall. "l" names a few days under the line. ``titled``: each bar says its
    figure when it is pointed at; a chart inside a control says nothing.

    A bar has the kit's classes (``chart-bar``, ``chart-zero``); ``daybars`` is in parts.css."""
    tall, figures = _BARS[size]
    most = max((n for n in counts if n), default=0)
    step = 100 / max(len(counts), 1)
    out = []
    for day, n in enumerate(counts):
        x, wide = day * step + step * (1 - _WIDE) / 2, step * _WIDE
        said = f"<title>{day + 1}: {n}</title>" if titled else ""
        if n:
            height = max(2, round(tall * n / most))
            out.append(
                f'<rect class="chart-bar" x="{x:.2f}%" y="{tall - height}" width="{wide:.2f}%"'
                f' height="{height}" rx="1.5">{said}</rect>'
            )
        elif n == 0:
            out.append(
                f'<rect class="chart-zero" x="{day * step:.2f}%" y="{tall}" width="{step:.2f}%"'
                f' height="1">{said}</rect>'
            )
    if figures:
        out += [
            f'<text class="daybars-text" x="{(day - 0.5) * step:.2f}%" y="{tall + 17}"'
            f' text-anchor="middle">{day}</text>'
            for day in _NAMED
            if day <= len(counts)
        ]
    return (
        Markup(
            '<svg class="daybars daybars-{}" fill="url(#bar-ink)" width="100%" height="{}"'
            ' role="img" aria-label="{}" focusable="false">{}</svg>'
        ).format(size, tall + 1 + figures, escape(label), Markup("".join(out))),
        most,
    )


def bars_caption(most: int) -> str:
    """Under a chart of a month. ``most`` is the second value of ``bars``."""
    return f"Sessions per day, UTC. Most in a day: {most}."
