"""The diffs of the Changes tab: the plan's files, what changed in them, and the comments at
their lines. A first version shows every file as added."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace

from server.display import number, plural
from server.product import code, prose, views, words, words_version
from server.product.models import PendingComment
from server.product.pages.reading import Base, Reading
from server.product.pages.signing_block import DISCARD, FINISH
from server.product.prose import visible

BUILT = "plan.json"


def tab(at: Reading, base: Base, show: str | None) -> views.CodeTab:
    side = at.side
    assert side is not None  # version() draws Discussion without one
    first = base.n is None
    old = base.side.source if base.side is not None else None
    every = old is None or show == "all"
    new = side.source
    paths = [*new, *(p for p in old or {} if p not in new)]
    notes = _Notes(at)
    files = []
    for path in paths:
        file = _compared(path, None if old is None else old.get(path), new.get(path), base, every)
        files.append(notes.on(file, path, (old or {}).get(path, "")))
    changed = sum(file.changed for file in files)
    files.sort(key=lambda file: not file.changed)
    if every:
        files.append(_built(at))
    else:  # a comment is never lost from the page: its file is listed though it did not change
        files = [file for file in files if file.changed or file.path in notes.talked]
    if old is not None:
        lead = words_version.files_lead(len(paths), changed)
    else:
        lead = (
            words_version.files_lead(len(paths), None)
            if first
            else f"{plural(len(paths), 'file')}."
        )
    query = {"base": str(base.n)} if base.asked else {}
    return views.CodeTab(
        lead=lead,
        filter=_filter(at, query, every) if old is not None else (),
        compared=base.sentence,
        bases=at.choices(base, at.href, **({"show": "all"} if show == "all" else {})),
        bar=_bar(at),
        hint=words_version.LINE_HINT if at.takes and not notes.talked else None,
        form=_form(at),
        files=tuple(files),
    )


def _filter(at: Reading, query: Mapping[str, str], every: bool) -> tuple[views.FilterChoice, ...]:
    kept = "".join(f"&{key}={value}" for key, value in query.items())
    there = at.href
    return (
        views.FilterChoice("Changed", f"{there}?{kept[1:]}" if kept else there, not every),
        views.FilterChoice("All files", f"{there}?show=all{kept}", every),
    )


def _bar(at: Reading) -> views.ReviewBar | None:
    if at.lab or at.pending is None or not at.takes:
        return None
    text = words_version.reviewing(at.n, len(at.pending.comments))
    return views.ReviewBar(text, FINISH, DISCARD)


def _form(at: Reading) -> views.LineForm | None:
    if not at.takes:
        return None
    if at.lab:
        form = views.LineForm(f"{at.href}/lines", "Comment")
    elif at.pending is None:
        form = views.LineForm(f"{at.href}/review", "Start review")
    else:
        form = views.LineForm(f"{at.href}/review/comments", "Add to review")
    typed = at.typed
    if typed is None or typed.form != "line":
        return form
    first = typed.first if typed.line and 0 < (typed.first or 0) < typed.line else None
    return replace(
        form, file=typed.file, line=typed.line, text=typed.text, error=typed.error, first=first
    )


# ---------------------------------------------------------------- the files


def _count(text: str) -> str:
    return plural(len(code.split(text)), "line")


def _whole(path: str, text: str, note: str, open: bool) -> views.FileView:
    return views.FileView(
        path=visible(path),
        anchor=code.anchor(path),
        kind="source",
        note=note,
        added=0,
        removed=0,
        changed=False,
        open=open,
        diff=False,
        hunks=code.whole(text, path),
        text=text,
        download=None,
    )


def _compared(
    path: str, old: str | None, new: str | None, base: Base, every: bool
) -> views.FileView:
    """``old`` and ``new``: the file in each version, None in the one that lacks it. ``every``:
    all the lines, the changed ones marked. A link can land on any of them."""
    if base.side is None and base.n is not None:  # the version before cannot be read
        assert new is not None
        return _whole(path, new, _count(new), open=True)
    if base.side is None:  # a first version: every file is added
        assert new is not None
        return replace(
            _whole(path, new, f"New, {_count(new)}", open=True),
            added=len(code.split(new)),
            changed=True,
            diff=True,
            hunks=code.diff("", new, path, len(new)),
        )
    if new is not None and old == new:
        return _whole(path, new, f"Unchanged, {_count(new)}", open=False)
    text = new if new is not None else ""
    added, removed = code.counts(old or "", text)
    if old is None:
        note = f"New, {_count(text)}"
    elif new is None:
        note = f"Removed, {_count(old)}"
    else:
        said = [f"{number(added)} added"] if added else []
        said += [f"{number(removed)} removed"] if removed else []
        note = ", ".join(said)
    return replace(
        _whole(path, text, note, open=True),
        added=added,
        removed=removed,
        changed=True,
        diff=True,
        hunks=code.diff(
            old or "", text, path, len(old or "") + len(text) if every else code.CONTEXT
        ),
    )


def _built(at: Reading) -> views.FileView:
    assert at.side is not None
    size = at.side.version.bytes
    text = at.ctx.store.plan_bytes(at.plan.id, at.n).decode("utf-8", "replace")
    if at.state.kind in ("agreed", "was_agreed"):
        what = "This is the file both organisations signed."
    elif at.takes:
        what = "This is the file you sign."
    else:
        what = "This is the file a signature covers."
    note = f"Built by Snoopy, {number(size)} bytes. {what}"
    download = views.Action("download", "Download plan.json", f"{at.href}/plan.json")
    return replace(_whole(BUILT, text, note, open=False), kind="built", download=download)


# ---------------------------------------------------------------- what was said, at its line


@dataclass
class _Notes:
    """The threads and the reader's own pending comments, by file and line."""

    at: Reading

    def __post_init__(self) -> None:
        at = self.at
        self.threads: dict[tuple[str, int], list[views.Thread]] = {}
        self.pending: dict[tuple[str, int], list[views.Pending]] = {}
        self.open: set[str] = set()
        self.ranges: dict[str, list[tuple[int, int]]] = {}  # of what is still open
        for placed in at.threads:
            if placed.line is None:
                continue
            path = placed.record.file
            self.threads.setdefault((path, placed.line), []).append(at.thread(placed, True))
            if placed.record.open:
                self.open.add(path)
                self._range(path, placed.first, placed.line)
        for one in at.pending.comments if at.pending is not None else ():
            self.pending.setdefault((one.file, one.line), []).append(self._own(one))
            self.open.add(one.file)
            self._range(one.file, one.first, one.line)
        if (form := _form(at)) is not None and form.line:
            self._range(form.file, form.first, form.line)
        self.talked = {visible(path) for path, _ in (*self.threads, *self.pending)}

    def _range(self, path: str, first: int | None, line: int) -> None:
        if first is not None:
            self.ranges.setdefault(path, []).append((first, line))

    def _own(self, one: PendingComment) -> views.Pending:
        """Only its author is ever given it: ``SeenPlan.pending`` holds nobody else's."""
        at, address = self.at, f"{self.at.href}/review/comments/{one.id}"
        typed = at.typed
        refused = typed is not None and (typed.form, typed.thread) == ("pending", one.id)
        return views.Pending(
            id=one.id,
            line=one.line,
            body=prose.html(one.body),
            text=typed.text if refused and typed and typed.text else one.body,
            edit=views.Action("post", "Save", address, busy="Saving"),
            delete=views.Action("post", "Delete", f"{address}/delete", look="quiet"),
            lines=words.lines(one.line, one.first).capitalize(),
        )

    def on(self, file: views.FileView, path: str, old: str) -> views.FileView:
        """The file with what was said at its lines. A line of a diff that is not near a change
        is added with the lines around it: no comment is lost from the page."""
        lines = {line for at, line in (*self.threads, *self.pending) if at == path}
        typed = self.at.typed
        if typed is not None and typed.form == "line" and typed.file == path and typed.line:
            lines.add(typed.line)  # the form opens there again, with its text
        ranges = self.ranges.get(path, [])
        for first, last in ranges:
            lines.update(range(first, last + 1))
        hunks = list(file.hunks)
        if file.diff and path in (self.at.side.source if self.at.side else {}):
            there = {row.new for hunk in hunks for row in hunk.lines if row.new is not None}
            hunks += _more(file, lines - there, there, old)
            hunks.sort(key=lambda h: next((row.new for row in h.lines if row.new), 0))
        drawn, before = [], 0
        for hunk in hunks:
            rows = []
            for row in hunk.lines:
                # A removed line has no number here: it is in the range that goes on around it.
                at = before + 0.5 if row.new is None else row.new
                before = row.new or before
                inside = any(first <= at <= last for first, last in ranges)
                rows.append(replace(self._row(path, row), ranged=inside))
            drawn.append(replace(hunk, lines=tuple(rows)))
        return replace(file, hunks=tuple(drawn), open=file.open or path in self.open)

    def _row(self, path: str, row: views.CodeLine) -> views.CodeLine:
        if row.new is None:
            return row
        return replace(
            row,
            can_comment=self.at.takes,
            threads=tuple(self.threads.get((path, row.new), ())),
            pending=tuple(self.pending.get((path, row.new), ())),
        )


def _more(
    file: views.FileView, wanted: Iterable[int], there: Collection[int], old: str
) -> list[views.Hunk]:
    """Hunks of unchanged lines around each wanted line, without a line drawn already."""
    whole = {row.new: row for hunk in code.whole(file.text, file.path) for row in hunk.lines}
    before = {new: line for line, new in code.follow(old, file.text).items()}
    numbers: set[int] = set()
    for n in wanted:
        around = range(n - code.CONTEXT, n + code.CONTEXT + 1)
        numbers |= {at for at in around if at in whole and at not in there}
    groups: list[list[int]] = []
    for n in sorted(numbers):
        if groups and groups[-1][-1] == n - 1:
            groups[-1].append(n)
        else:
            groups.append([n])
    return [
        views.Hunk(
            f"Lines {group[0]} to {group[-1]}" if len(group) > 1 else f"Line {group[0]}",
            tuple(replace(whole[n], old=before.get(n)) for n in group),
        )
        for group in groups
    ]
