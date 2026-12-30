"""The lines of a version's files behind what Snoopy says of it: excerpts, and the links that
open the Changes tab at a line. A line is shown only when the build recorded where it is: never
a guess."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlencode

from server.product import code, views
from server.product.meaning import Side
from server.product.prose import visible

SOURCE = "plan.yaml"
MOST = 12  # lines of an excerpt
AROUND = 2  # lines of the same step around a short setting


def step_place(step: str, *path: str) -> tuple[str, ...]:
    """The path of a step's setting, as meaning.Part writes it."""
    return ("nodes", step, *path)


def _key(plan: dict, path: Sequence[str]) -> str | None:
    """ "nodes/2/config/threshold" for ("nodes", "classify", "config", "threshold"): the build
    counts the entries of a list, meaning.py names them."""
    at: Any = plan
    keys: list[str] = []
    for name in path:
        if isinstance(at, dict) and name in at:
            keys.append(name)
            at = at[name]
            continue
        if not isinstance(at, list):
            return None
        for i, one in enumerate(at):
            named = (one.get("id"), one.get("name")) if isinstance(one, dict) else (one,)
            if name in named:
                keys.append(str(i))
                at = one
                break
        else:
            return None
    return "/".join(keys)


@dataclass(frozen=True)
class Evidence:
    """``version``: the address of the version. ``old``: what it is compared with. ``base``: that
    version's number when the reader chose it, so that a link keeps the choice. ``every``: a link
    asks for every file, since the Code tab lists the changed ones only."""

    side: Side
    version: str
    old: Side | None = None
    base: int | None = None
    every: bool = False

    # ---- where

    def lines(self, path: Sequence[str], old: bool = False) -> tuple[int, int, int] | None:
        """The line of a setting in plan.yaml, the first and the last line of its block."""
        side = self.old if old else self.side
        if side is None:
            return None
        key, places = _key(side.plan, path), side.version.places
        if key is None or key not in places or places[key][0] != SOURCE:
            return None
        text = code.split(side.source.get(SOURCE, ""))
        at = places[key][1]
        after = [
            line
            for other, (file, line) in places.items()
            if file == SOURCE and line > at and not other.startswith(f"{key}/")
        ]
        last = min(after, default=len(text) + 1) - 1
        while last > at and not text[last - 1].strip():
            last -= 1
        return (at, at, last) if at <= len(text) else None

    def file_of(self, step: str) -> str | None:
        """The step's own file. None: it has none, or its code is written in plan.yaml."""
        return self.side.version.steps.get(step)

    # ---- links

    def link(self, file: str, line: int | None = None) -> views.Link:
        query: dict[str, Any] = {}
        if self.base is not None:
            query["base"] = self.base
        if self.every or (self.old is not None and not self._listed(file, line)):
            query["show"] = "all"
        address = self.version
        address += f"?{urlencode(query)}" if query else ""
        address += f"#{code.anchor(file)}" + (f"-L{line}" if line else "")
        return views.Link(f"{visible(file)}:{line}" if line else visible(file), address)

    def _listed(self, file: str, line: int | None) -> bool:
        """Whether the Code tab shows this line while it lists the changed files only."""
        return any(
            row.new == line or line is None for hunk in self._diff(file) for row in hunk.lines
        )

    def _diff(self, file: str, was: str | None = None) -> tuple[views.Hunk, ...]:
        if self.old is None:
            return ()
        before = self.old.source.get(was or file, "")
        return code.diff(before, self.side.source.get(file, ""), file)

    def step_link(self, step: str) -> views.Link:
        """To the first line of a step: of its file, or of its part of plan.yaml."""
        if file := self.file_of(step):
            return self.link(file, 1)
        return self.setting_link(step_place(step))

    def setting_link(self, path: Sequence[str]) -> views.Link:
        """To a setting in plan.yaml, or to the closest thing around it that has a line."""
        for end in range(len(path), 0, -1):
            if found := self.lines(path[:end]):
                return self.link(SOURCE, found[0])
        return self.link(SOURCE)

    # ---- excerpts

    def setting(self, path: Sequence[str]) -> views.Excerpt | None:
        """The lines of a setting. A short one with the lines around it, within its step."""
        found = self.lines(path)
        if found is None:
            return None
        at, first, last = found
        if last == at:
            step = self.lines(path[:2]) or (at, at, at)
            first, last = max(step[1], at - AROUND), min(step[2], at + AROUND)
        return self._excerpt(SOURCE, first, last, at)

    def file(self, file: str) -> views.Excerpt | None:
        """The beginning of a step's file."""
        last = len(code.split(self.side.source.get(file, "")))
        return self._excerpt(file, 1, last, None) if last else None

    def _excerpt(self, file: str, first: int, last: int, marked: int | None) -> views.Excerpt:
        last = min(last, first + MOST - 1)
        text = code.split(self.side.source[file])[first - 1 : last]
        rows = code.excerpt(text, first, marked, file)
        if marked is not None:
            place = f"{visible(file)}, line {marked}"
        else:
            place = f"{visible(file)}, lines {first} to {last}" if last > first else visible(file)
        return views.Excerpt(visible(file), place, False, (views.Hunk(None, rows),))

    def changed_file(self, file: str, was: str | None = None) -> views.Excerpt | None:
        """The first lines of a step's file that changed."""
        return self._change(file, self._diff(file, was), None, None)

    def changed_setting(self, path: Sequence[str]) -> views.Excerpt | None:
        """The lines of a setting that changed, as a diff."""
        return self._change(
            SOURCE, self._diff(SOURCE), self.lines(path), self.lines(path, old=True)
        )

    @staticmethod
    def _change(
        file: str,
        hunks: Sequence[views.Hunk],
        now: tuple[int, int, int] | None,
        then: tuple[int, int, int] | None,
    ) -> views.Excerpt | None:
        """``now`` and ``then``: the lines of the setting in both versions. Both None: the whole
        file counts."""
        whole = now is None and then is None

        def counts(row: views.CodeLine) -> bool:
            if row.sign == "+":
                return whole or (now is not None and now[1] <= (row.new or 0) <= now[2])
            if row.sign == "-":
                return whole or (then is not None and then[1] <= (row.old or 0) <= then[2])
            return False

        for hunk in hunks:
            hits = [i for i, row in enumerate(hunk.lines) if counts(row)]
            if not hits:
                continue
            added = [i for i in hits if hunk.lines[i].sign == "+"]
            at, start = (added or hits)[0], hits[0]
            start = max(0, start - AROUND, at - MOST + 1)
            rows = list(hunk.lines[start : start + MOST])
            rows[at - start] = replace(rows[at - start], marked=True)
            line = rows[at - start]
            place = f"{visible(file)}, line {line.new or line.old}"
            if line.new is None:
                place += ", removed"
            return views.Excerpt(visible(file), place, True, (views.Hunk(None, tuple(rows)),))
        return None
