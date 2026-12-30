"""Text a person typed, as safe HTML: paragraphs, line breaks and code. No link is made."""

from __future__ import annotations

import re
from functools import lru_cache

from markupsafe import Markup, escape

# Characters a reader cannot see, or that change the order in which the others are shown.
# Every control character except tab and line feed, every format character of Unicode
# (direction marks, zero width, tags), line and paragraph separators, lone surrogates, and
# the letters and fillers that are drawn as nothing. The two emoji selectors (U+FE0E and
# U+FE0F) stay: they are part of ordinary emoji.
HIDDEN = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\xad\u034f\u0600-\u0605\u061c\u06dd\u070f\u0890\u0891\u08e2"
    "\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u2028-\u202e\u2060-\u206f\u2800\u3164"
    "\ud800-\udfff\ufe00-\ufe0d\ufeff\uffa0\ufff0-\ufffb"
    "\U000110bd\U000110cd\U00013430-\U0001343f\U0001bca0-\U0001bca3\U0001d173-\U0001d17a"
    "\U000e0000-\U000e0fff]"
)
SHOWN = "\ufffd"

# A word after the first fence names a language and is not shown; anything longer is text.
_OPEN = re.compile(r"[ ]{0,3}```[A-Za-z0-9+-]{0,20}[ ]*")
_CLOSE = re.compile(r"[ ]{0,3}```[ ]*")
_CODE = re.compile(r"`([^`\n]+)`")
CODE, CODE_END = Markup("<code>"), Markup("</code>")


def visible(text: str) -> str:
    """``text`` with each hidden character replaced by U+FFFD, one for one: positions in the
    line stay true."""
    return HIDDEN.sub(SHOWN, text)


def _inline(text: str) -> Markup:
    out, at = [], 0
    for found in _CODE.finditer(text):
        # Not ``Markup.format``: a comment can hold thousands of these.
        out += [escape(text[at : found.start()]), CODE, escape(found[1]), CODE_END]
        at = found.end()
    return Markup("").join([*out, escape(text[at:])])


def _paragraph(lines: list[str]) -> Markup:
    return Markup("<p>{}</p>").format(Markup("<br>").join(_inline(line) for line in lines))


@lru_cache(maxsize=1024)  # two reviews with as many comments as one can hold
def html(text: str) -> Markup:
    """An empty line starts a paragraph, a line feed is a line break, `` `x` `` is code and a
    line of three backticks opens or closes a block of code. A block left open runs to the
    end. Nothing else is markup: the rest is escaped."""
    out: list[Markup] = []
    paragraph: list[str] = []
    fenced: list[str] | None = None

    def close() -> None:
        if paragraph:
            out.append(_paragraph(paragraph))
            paragraph.clear()

    # A browser sends a text area with CR LF.
    for line in visible(text.replace("\r\n", "\n")).split("\n"):
        if fenced is not None:
            if _CLOSE.fullmatch(line):
                out.append(Markup("<pre><code>{}</code></pre>").format("\n".join(fenced)))
                fenced = None
            else:
                fenced.append(line)
        elif _OPEN.fullmatch(line):
            close()
            fenced = []
        elif line.strip():
            paragraph.append(line)
        else:
            close()
    if fenced is not None:
        out.append(Markup("<pre><code>{}</code></pre>").format("\n".join(fenced)))
    close()
    return Markup("").join(out)
