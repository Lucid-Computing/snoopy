"""Highlighted code, diffs and line mapping. The classes in the HTML are the
short names of Pygments, such as ``k``, ``s2`` and ``c1``, and ``<mark>``. Whitespace and plain
names have none. Every piece of text is escaped, and a character nobody can see is shown as
U+FFFD (prose.visible).

Lines are compared as they were committed, before that replacement: two lines that differ in a
hidden character are a change. Lines end at a line feed only, as in git."""

from __future__ import annotations

import difflib
import re
from collections import Counter
from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from markupsafe import Markup, escape
from pygments.lexers import JsonLexer, PythonLexer, YamlLexer
from pygments.token import STANDARD_TYPES, Token

from server.product.prose import visible
from server.product.views.code import CodeLine, Hunk

CONTEXT = 3
MAX_LINE = 1000  # characters: above, no highlighting of the file and no marks in the line
MAX_TEXT = 64 * 1024
MAX_PAIRS = 2500  # removed lines times added lines in a hunk: above, no marks
MAX_WORK = 20_000_000  # of the marks of a whole diff, in the unit of ``_cost``: under 1 s
MANY_LINES = 500  # above, the comparison ignores lines that are repeated very often
MANY_REPEATS = 20_000_000  # the same, for fewer lines that are nearly all equal
WORD = 10  # the cost of reading one word, in the same unit
ALIKE = 0.6  # two lines at least this similar are one line that changed

Piece = tuple[str | None, str]  # class, text
Spans = list[tuple[int, int]]

_LEXERS = {
    kind: lexer(stripnl=False, ensurenl=False)
    for kind, lexer in {
        "py": PythonLexer,
        "yaml": YamlLexer,
        "yml": YamlLexer,
        "json": JsonLexer,
    }.items()
}
_YAML_NUMBER = re.compile(r"-?\d+(\.\d+)?")
_YAML_CONSTANT = re.compile(r"true|false|null")
_WORD = re.compile(r"\d+\.\d+|\w+|\s+|[^\w\s]")
_LINE = re.compile(r"[^\n]*\n|[^\n]+")
_NO_END = Markup('<span class="c1"> (no line feed at the end of the file)</span>')


def anchor(path: str) -> str:
    """The id of a file's block on a page: FileView.anchor. A line's id is this,
    ``-L`` and the line's number in the new text."""
    return "file-" + re.sub(r"[^a-z0-9]+", "-", path.lower())


def _class(token: Any) -> str | None:
    """The class of a token: its own short name, or that of the nearest kind that has one."""
    if token is Token.Name or token in Token.Text:
        return None
    while token not in STANDARD_TYPES:
        token = token.parent
    return STANDARD_TYPES[token] or None


def split(text: str) -> list[str]:
    """The lines of a text without their line feeds. An empty text has none."""
    return text.split("\n")[: -1 if text.endswith("\n") or not text else None]


# ---------------------------------------------------------------- one text


def _plain(text: str) -> list[list[Piece]]:
    return [[(None, line)] if line else [] for line in split(text)]


def _tokens(text: str, path: str) -> list[list[Piece]]:
    """The pieces of each line. The text is read as a whole, so that a string over several
    lines stays one."""
    shown = visible(text)
    kind = path.rsplit(".", 1)[-1].lower()
    if (
        kind not in _LEXERS
        or len(text) > MAX_TEXT
        or any(len(line) > MAX_LINE for line in shown.split("\n"))
    ):
        return _plain(shown)
    lines: list[list[Piece]] = [[]]
    for token, piece in _LEXERS[kind].get_tokens(shown):
        name = _class(token)
        if kind in ("yaml", "yml") and token in Token.Literal.Scalar.Plain:
            # The lexer does not tell a number or a constant from a text.
            name = None
            if _YAML_NUMBER.fullmatch(piece):
                name = "m"
            elif _YAML_CONSTANT.fullmatch(piece):
                name = "kc"
        for i, part in enumerate(piece.split("\n")):
            if i:
                lines.append([])
            if part:
                lines[-1].append((name, part))
    if shown.endswith("\n") or not shown:
        lines.pop()
    # A reader signs on what this shows: when the lexer lost or changed a character, show the
    # text without colours.
    plain = split(shown)
    if len(lines) != len(plain) or any(
        "".join(part for _, part in line) != text for line, text in zip(lines, plain, strict=True)
    ):
        return _plain(shown)
    return lines


def _html(pieces: Sequence[Piece], marks: Spans | None = None) -> Markup:
    out: list[Markup] = []
    marked: list[Markup] = []

    def close() -> None:
        if marked:
            out.append(Markup("<mark>{}</mark>").format(Markup("").join(marked)))
            marked.clear()

    at = 0
    for name, text in pieces:
        end = at + len(text)
        cuts = sorted({at, end} | {c for mark in marks or () for c in mark if at < c < end})
        for a, b in zip(cuts, cuts[1:], strict=False):
            piece = escape(text[a - at : b - at])
            if name:
                piece = Markup('<span class="{}">{}</span>').format(name, piece)
            if any(start <= a and b <= stop for start, stop in marks or ()):
                marked.append(piece)
            else:
                close()
                out.append(piece)
        at = end
    close()
    return Markup("").join(out)


@lru_cache(maxsize=64)
def whole(text: str, path: str) -> tuple[Hunk, ...]:
    """The file as one hunk without a title; ``new`` numbers its lines."""
    lines = tuple(
        CodeLine(" ", None, n, _html(pieces)) for n, pieces in enumerate(_tokens(text, path), 1)
    )
    return (Hunk(None, lines),)


def excerpt(
    lines: Sequence[str], first: int, marked: int | None, path: str, since: int | None = None
) -> tuple[CodeLine, ...]:
    """``first`` is the number of the first line given. ``since``: the first line of a range
    that ends at ``marked``; all of it is marked."""
    start = marked if since is None else since
    # A line of an excerpt holds no line feed; if one does, it must not shift the numbers.
    text = "".join(line.replace("\n", "\r") + "\n" for line in lines)
    return tuple(
        CodeLine(
            " ",
            None,
            n,
            _html(pieces),
            marked=start is not None and marked is not None and start <= n <= marked,
        )
        for n, pieces in enumerate(_tokens(text, path), first)
    )


# ---------------------------------------------------------------- two texts


Change = tuple[str, int, int, int, int]  # what, old lines from and to, new lines from and to


def _cost(a: Sequence[str], b: Sequence[str]) -> int:
    """How long difflib may take: the equal pairs, looked at once for each block it finds. It
    is the cube of the length when all is equal, which a hostile file can arrange."""
    in_b = Counter(b)
    return sum(n * in_b[item] for item, n in Counter(a).items()) * min(len(a), len(b))


@lru_cache(maxsize=128)
def _changes(old: str, new: str) -> tuple[Change, ...]:
    """difflib's opcodes over the lines. A line is compared with its line feed, so that a last
    line without one differs from the same line with one."""
    a, b = _LINE.findall(old), _LINE.findall(new)
    many = max(len(a), len(b)) > MANY_LINES or _cost(a, b) > MANY_REPEATS
    start = end = 0
    if many:
        # ``autojunk`` drops lines that are repeated often, and with them much of what is
        # equal: take the equal beginning and end first.
        shortest = min(len(a), len(b))
        while start < shortest and a[start] == b[start]:
            start += 1
        while end < shortest - start and a[-1 - end] == b[-1 - end]:
            end += 1
    match = difflib.SequenceMatcher(
        None, a[start : len(a) - end], b[start : len(b) - end], autojunk=many
    )
    out: list[Change] = [("equal", 0, start, 0, start)] if start else []
    out += [
        (what, i1 + start, i2 + start, j1 + start, j2 + start)
        for what, i1, i2, j1, j2 in match.get_opcodes()
    ]
    if end:
        out.append(("equal", len(a) - end, len(a), len(b) - end, len(b)))
    return tuple(out)


def _groups(changes: Sequence[Change], context: int) -> list[list[Change]]:
    """The changes with ``context`` equal lines around each, joined when they are near."""
    groups: list[list[Change]] = []
    group: list[Change] = []
    for at, (what, i1, i2, j1, j2) in enumerate(changes):
        if what != "equal":
            group.append((what, i1, i2, j1, j2))
            continue
        before = context if group else 0
        after = context if at + 1 < len(changes) else 0
        if i2 - i1 <= before + after:
            group.append((what, i1, i2, j1, j2))
            continue
        if group:
            group.append((what, i1, i1 + before, j1, j1 + before))
            groups.append(group)
        group = [(what, i2 - after, i2, j2 - after, j2)] if after else []
    if group:
        groups.append(group)
    return [g for g in groups if any(what != "equal" for what, *_ in g)]


def counts(old: str, new: str) -> tuple[int, int]:
    """Lines added, lines removed."""
    changed = [change for change in _changes(old, new) if change[0] != "equal"]
    return (
        sum(j2 - j1 for _, _, _, j1, j2 in changed),
        sum(i2 - i1 for _, i1, i2, _, _ in changed),
    )


def follow(old: str, new: str) -> dict[int, int]:
    """A line's number in the old text to its number in the new one, when unchanged."""
    return {
        i1 + k + 1: j1 + k + 1
        for what, i1, i2, j1, _ in _changes(old, new)
        if what == "equal"
        for k in range(i2 - i1)
    }


# ---------------------------------------------------------------- marked words


def _spans(words: Sequence[str], ranges: Sequence[tuple[int, int]]) -> Spans:
    at = [0]
    for word in words:
        at.append(at[-1] + len(word))
    return [(at[a], at[b]) for a, b in ranges if a < b]


def _marks(
    old: Sequence[str], new: Sequence[str], change: Change, budget: list[int]
) -> tuple[dict[int, Spans], dict[int, Spans]]:
    """Each removed line with the added line most like it, and where the two differ."""
    left: dict[int, Spans] = {}
    right: dict[int, Spans] = {}
    _, i1, i2, j1, j2 = change
    added = {j: _WORD.findall(new[j]) for j in range(j1, j2) if len(new[j]) <= MAX_LINE}
    for i in range(i1, i2):
        if len(old[i]) > MAX_LINE:
            continue
        words = _WORD.findall(old[i])
        best: tuple[float, int, difflib.SequenceMatcher] | None = None
        for j, others in added.items():
            budget[0] -= WORD * (len(words) + len(others))
            if budget[0] < 0:
                return left, right
            if j in right:
                continue
            match = difflib.SequenceMatcher(None, words, others, autojunk=False)
            least = best[0] if best else ALIKE
            if match.real_quick_ratio() < least or match.quick_ratio() < least:
                continue
            work = _cost(words, others)
            if work > budget[0]:
                continue
            budget[0] -= work
            ratio = match.ratio()
            if ratio >= ALIKE and (best is None or ratio > best[0]):
                best = (ratio, j, match)
        if best:
            _, j, match = best
            changed = [c for c in match.get_opcodes() if c[0] != "equal"]
            left[i] = _spans(words, [(a, b) for _, a, b, _, _ in changed])
            right[j] = _spans(added[j], [(a, b) for _, _, _, a, b in changed])
    return left, right


# ---------------------------------------------------------------- the diff


def _title(first: Change, last: Change) -> str:
    """The lines of the new text a hunk covers, or of the old one when nothing is left."""
    start, end, what = first[3] + 1, last[4], ""
    if end < start:
        start, end, what = first[1] + 1, last[2], ", removed"
    return f"Line {start}{what}" if start == end else f"Lines {start} to {end}{what}"


@lru_cache(maxsize=64)
def diff(old: str, new: str, path: str, context: int = CONTEXT) -> tuple[Hunk, ...]:
    """``context`` equal lines around each change: the length of the file gives all of it. A file
    that only one version has is a diff against an empty text."""
    a, b = split(old), split(new)
    in_a, in_b = _tokens(old, path), _tokens(new, path)
    budget = [MAX_WORK]

    def end(text: str, lines: list[str], at: int) -> Markup:
        return _NO_END if at == len(lines) - 1 and not text.endswith("\n") else Markup("")

    hunks = []
    for group in _groups(_changes(old, new), context):
        pairs = sum((i2 - i1) * (j2 - j1) for what, i1, i2, j1, j2 in group if what == "replace")
        rows: list[CodeLine] = []
        for change in group:
            what, i1, i2, j1, j2 = change
            if what == "equal":
                rows += [
                    CodeLine(" ", i1 + k + 1, j1 + k + 1, _html(in_b[j1 + k]))
                    for k in range(i2 - i1)
                ]
                continue
            left: dict[int, Spans] = {}
            right: dict[int, Spans] = {}
            if what == "replace" and pairs <= MAX_PAIRS and budget[0] > 0:
                left, right = _marks(a, b, change, budget)
            rows += [
                CodeLine("-", i + 1, None, _html(in_a[i], left.get(i)) + end(old, a, i))
                for i in range(i1, i2)
            ]
            rows += [
                CodeLine("+", None, j + 1, _html(in_b[j], right.get(j)) + end(new, b, j))
                for j in range(j1, j2)
            ]
        hunks.append(Hunk(_title(group[0], group[-1]), tuple(rows)))
    return tuple(hunks)
