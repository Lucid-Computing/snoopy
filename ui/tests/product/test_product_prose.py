"""Text a person typed, as safe HTML."""

import re
import sys
import time
import unicodedata

import pytest
from markupsafe import Markup
from samples import HOSTILE

from server.product.prose import HIDDEN, html, visible
from server.product.review import MAX_BODY, MAX_COMMENTS


def test_every_control_and_format_character_is_replaced():
    """Whole categories, so that a new version of Unicode cannot add one in silence."""
    missed = [
        f"U+{n:04X}"
        for n in range(sys.maxunicode + 1)
        if unicodedata.category(chr(n)) in ("Cc", "Cf", "Zl", "Zp", "Cs")
        and chr(n) not in "\t\n"
        and not HIDDEN.fullmatch(chr(n))
    ]
    assert missed == []


@pytest.mark.parametrize("char", "\u202e\u2066\u200b\u200d\ufeff\u00ad\u3164\u2800\r\x00\U000e0041")
def test_a_hidden_character_is_shown_one_for_one(char):
    assert visible(f"a{char}b") == "a\ufffdb"
    assert html(f"a{char}b") == "<p>a\ufffdb</p>"


@pytest.mark.parametrize(
    "text",
    [
        "\tif x:\n",
        "caf\u00e9",
        "\u65e5\u672c\u8a9e",
        "\u0633\u0644\u0627\u0645",
        "\u2764\ufe0f",
        "e\u0301",
    ],
)
def test_ordinary_text_stays(text):
    assert visible(text) == text


def test_paragraphs_and_line_breaks():
    assert html("one\ntwo\n\n\n  \nthree\n") == "<p>one<br>two</p><p>three</p>"
    assert html("one\r\ntwo\r\n\r\nthree") == "<p>one<br>two</p><p>three</p>"
    assert html("") == html(" \n\n") == ""


def test_code_in_a_line():
    assert html("read `a < b` and `c`") == "<p>read <code>a &lt; b</code> and <code>c</code></p>"
    assert html("a ` alone") == "<p>a ` alone</p>"
    assert html("`a\nb`") == "<p>`a<br>b`</p>"


def test_a_block_of_code():
    assert html("see\n```python\nif a < b:\n\n    `x`\n```\nend") == (
        "<p>see</p><pre><code>if a &lt; b:\n\n    `x`</code></pre><p>end</p>"
    )
    assert html("```\nleft open\n") == "<pre><code>left open\n</code></pre>"


@pytest.mark.parametrize(
    "text",
    ["```\ncode\n``` and this is said", "``` this is not a language\nx", "```a```", "x ```\ny"],
)
def test_no_word_beside_a_fence_is_lost(text):
    words = re.sub("<[^>]*>", " ", html(text))
    for word in re.findall(r"\w+", text):
        assert word in words


def test_everything_else_is_text():
    made = html(f"{HOSTILE}\n`{HOSTILE}`\n```\n{HOSTILE}\n```\n")
    assert isinstance(made, Markup)
    assert set(re.findall(r"<[^>]*>", made)) == {
        "<p>", "</p>", "<br>", "<code>", "</code>", "<pre>", "</pre>",
    }  # fmt: skip


@pytest.mark.parametrize(
    "text",
    [
        "https://example.org",
        "[a](javascript:alert(1))",
        "<a href='x'>y</a>",
        "![a](http://x)",
        "# T",
        "&lt;b&gt;",
    ],
)
def test_no_link_and_no_other_markup(text):
    made = html(text)
    assert made.unescape() == f"<p>{text}</p>"
    assert re.findall(r"<[^>]*>", made) == ["<p>", "</p>"]


def test_markup_given_as_text_is_escaped_too():
    """A str subclass must not pass as already safe."""
    assert html(Markup("<b>x</b>")) == "<p>&lt;b&gt;x&lt;/b&gt;</p>"
    assert html(Markup("```\n<b>x</b>\n```")) == "<pre><code>&lt;b&gt;x&lt;/b&gt;</code></pre>"
    assert html(Markup("`<b>`")) == "<p><code>&lt;b&gt;</code></p>"


def test_a_review_full_of_comments_is_formatted_once():
    """The largest review: each page of it shows all of its comments, and formats each once.
    The first time takes about 1.5 s of processor time on a laptop and about 10 s on a small
    shared machine; before, every page took that long. Seconds depend on the machine, so the
    test compares the two passes with each other."""
    bodies = [(f"{n} " + "`a` <" * MAX_BODY)[:MAX_BODY] for n in range(MAX_COMMENTS)]
    started = time.process_time()
    first = [html(body) for body in bodies]
    assert first[0].startswith("<p>0 <code>a</code> &lt;<code>a</code>")
    again = time.process_time()
    assert all(html(body) is made for body, made in zip(bodies, first, strict=True))
    assert time.process_time() - again < (again - started) / 20


def test_a_comment_twice_as_long_takes_about_twice_as_long():
    """A stranger chooses the text: formatting must not grow faster than the text does. Each
    body is new, so none is answered from memory; the best of five runs is compared."""

    def best(length: int, mark: str) -> float:
        took = []
        for run in range(5):
            bodies = [(f"{mark}{run}{n} " + "`a` <" * length)[:length] for n in range(20)]
            started = time.process_time()
            for body in bodies:
                html(body)
            took.append(time.process_time() - started)
        return min(took)

    short, long = best(MAX_BODY // 4, "s"), best(MAX_BODY, "l")
    assert long < short * 8  # four times the text: four times the work, with room for noise
