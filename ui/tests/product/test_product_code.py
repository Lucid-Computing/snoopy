"""Highlighted code, diffs and line mapping."""

import random
import re
import time

import pytest
from markupsafe import Markup
from pygments.token import STANDARD_TYPES
from samples import HOSTILE, SOURCE, common

from server.product import code
from server.product.prose import HIDDEN, visible

FILES = list(SOURCE[1])
# Pygments' short names, the ones code.css colours. Names and plain text wear none.
TAGS = {f'<span class="{c}">' for c in STANDARD_TYPES.values() if c}
TAGS |= {"</span>", "<mark>", "</mark>"}
NO_END = " (no line feed at the end of the file)"


def text_of(line) -> str:
    return Markup(re.sub(r"<[^>]*>", "", line.html)).unescape()


def lines_of(hunks):
    return [line for hunk in hunks for line in hunk.lines]


def flat(hunks):
    """Marks that touch are one mark."""
    return [
        (h.title, [(x.sign, x.old, x.new, x.html.replace("</mark><mark>", "")) for x in h.lines])
        for h in hunks
    ]


# ---------------------------------------------------------------- the example


def test_the_counts_of_the_example():
    """Lines added, then lines removed, from one version to another."""

    def counts(old, new, path):
        return code.counts(SOURCE[old][path], SOURCE[new][path])

    assert counts(1, 3, "plan.yaml") == (4, 3)
    assert counts(1, 3, "steps/summary.py") == (4, 1)
    assert counts(1, 3, "steps/sessions.py") == (0, 0)
    assert counts(1, 2, "steps/summary.py") == (2, 0)


@pytest.mark.parametrize("path", FILES)
@pytest.mark.parametrize(("old", "new"), [(1, 2), (1, 3), (2, 3)])
def test_the_diffs_of_the_example(old, new, path):
    made = code.diff(SOURCE[old][path], SOURCE[new][path], path)
    drawn = common.diff(SOURCE[old][path], SOURCE[new][path], path, comment=False)
    assert flat(made) == flat(drawn)


@pytest.mark.parametrize("path", FILES)
def test_a_whole_file(path):
    (hunk,) = code.whole(SOURCE[3][path], path)
    assert hunk.title is None
    assert [text_of(x) for x in hunk.lines] == SOURCE[3][path].splitlines()
    assert [x.new for x in hunk.lines] == list(range(1, len(hunk.lines) + 1))


# ---------------------------------------------------------------- safe


@pytest.mark.parametrize("path", ["a.py", "a.yaml", "a.json", "README", "a.html"])
@pytest.mark.parametrize(
    "wrap", ["{}", '"{}"', "# {}", '"""\n{}\n"""', "k: {}", "- '{}'", "{} = 1"]
)
def test_only_the_five_marks_and_no_text_lost(path, wrap):
    text = wrap.replace("{}", HOSTILE) + "\n"
    made = [
        *lines_of(code.whole(text, path)),
        *lines_of(code.diff(text, text.replace("a", "b") + "x\n", path)),
        *code.excerpt(text.splitlines(), 5, 5, path),
    ]
    for line in made:
        assert isinstance(line.html, Markup)
        assert set(re.findall(r"<[^>]*>", line.html)) <= TAGS
    lines = [text_of(x) for x in lines_of(code.whole(text, path))]
    assert lines == visible(text).split("\n")[:-1]


def test_a_hidden_character_is_shown_and_counts_as_a_change():
    """The way to make an auditor read another line than the box runs."""
    old, new = "if admin:\n    x = 1\n", "if admin:\u202e\n    x\u200b = 1\n"
    assert code.counts(old, new) == (2, 2)
    made = lines_of(code.diff(old, new, "a.py"))
    assert [text_of(x) for x in made if x.sign == "+"] == ["if admin:\ufffd", "    x\ufffd = 1"]
    assert not any(HIDDEN.search(x.html) for x in made)
    # Another hidden character in its place: both show U+FFFD, and it is still a change.
    assert code.counts("a\u200bb\n", "a\u200cb\n") == (1, 1)
    assert [x.sign for x in lines_of(code.diff("a\u200bb\n", "a\u200cb\n", "a.py"))] == ["-", "+"]


@pytest.mark.parametrize("char", "\r\x0b\x0c\x1c\x85\u2028\u2029")
def test_only_a_line_feed_ends_a_line(char):
    """Python's splitlines ends a line at each of these, and git does not: the numbers would
    be wrong from there on."""
    (hunk,) = code.whole(f"a = 1  # b{char}c\nd = 2\n", "a.py")
    assert [text_of(x) for x in hunk.lines] == ["a = 1  # b\ufffdc", "d = 2"]


# ---------------------------------------------------------------- the last line, empty texts


def test_a_last_line_without_a_line_feed():
    assert code.counts("a\nb\n", "a\nb") == (1, 1)
    made = lines_of(code.diff("a\nb\n", "a\nb", "a.txt"))
    assert [(x.sign, text_of(x)) for x in made] == [(" ", "a"), ("-", "b"), ("+", f"b{NO_END}")]


def test_a_file_that_only_one_version_has():
    added = code.diff("", "a\nb\n", "a.py")
    assert [(h.title, [x.sign for x in h.lines]) for h in added] == [("Lines 1 to 2", ["+", "+"])]
    removed = code.diff("a\nb\n", "", "a.py")
    assert [h.title for h in removed] == ["Lines 1 to 2, removed"]
    assert [(x.old, x.new) for x in removed[0].lines] == [(1, None), (2, None)]
    assert code.counts("", "a\nb\n") == (2, 0) and code.counts("a", "") == (0, 1)


def test_nothing_to_show():
    assert code.diff("a\n", "a\n", "a.py") == code.diff("", "", "a.py") == ()
    assert code.whole("", "a.py")[0].lines == ()
    assert code.split("") == [] and code.split("\n") == [""] and code.split("a\n\n") == ["a", ""]


# ---------------------------------------------------------------- hunks, marks, limits


def test_three_lines_of_context_and_near_hunks_joined():
    old = [f"{i}\n" for i in range(1, 41)]
    new = list(old)
    new[9], new[16], new[29] = "x\n", "y\n", "z\n"  # 6 equal lines between the first two
    hunks = code.diff("".join(old), "".join(new), "a.txt")
    assert [h.title for h in hunks] == ["Lines 7 to 20", "Lines 27 to 33"]
    new[16], new[17] = "17\n", "y\n"  # 7 equal lines
    hunks = code.diff("".join(old), "".join(new), "a.txt")
    assert [h.title for h in hunks] == ["Lines 7 to 13", "Lines 15 to 21", "Lines 27 to 33"]


def test_changed_words_are_marked():
    removed, added = lines_of(code.diff("LIMIT = 0.10\n", "LIMIT = 0.5\n", "a.py"))
    is_ = '<span class="o">=</span>'
    assert removed.html == f'LIMIT {is_} <mark><span class="mf">0.10</span></mark>'
    assert added.html == f'LIMIT {is_} <mark><span class="mf">0.5</span></mark>'
    # Two lines with nothing in common are two lines, not one that changed.
    assert "<mark>" not in "".join(
        x.html for x in lines_of(code.diff("alpha beta\n", "1 + 2 == 3\n", "a.txt"))
    )


def test_above_the_limits_the_text_is_plain_and_complete():
    long = "x = '" + "a" * 1100 + "'\ny = 1\n"
    assert "<span" not in "".join(x.html for x in lines_of(code.whole(long, "a.py")))
    big = "y = 1\n" * 12_000
    lines = lines_of(code.whole(big, "a.py"))
    assert len(lines) == 12_000 and "<span" not in lines[0].html
    old = "".join(f"value {i} old\n" for i in range(60))
    made = lines_of(code.diff(old, old.replace("old", "new"), "a.txt"))
    assert len(made) == 120 and not any("<mark>" in x.html for x in made)


@pytest.mark.parametrize("seed", range(6))
def test_a_diff_gives_both_texts_back(seed):
    """Whatever the texts: the lines of the hunks and the equal lines between them are the two
    files, and each number is right."""
    pick = random.Random(seed)

    def lines():
        size = pick.choice([0, 3, 30, 700])
        return [pick.choice(["a", "b", "c d", "", "e f g"]) for _ in range(size)]

    for _ in range(12):
        old = lines()
        new = list(old) if pick.random() < 0.7 else lines()
        for _ in range(pick.randrange(6)):
            at = pick.randrange(len(new) + 1)
            new[at : at + pick.randrange(3)] = [pick.choice("abxyz")] * pick.randrange(3)
        a = "\n".join(old) + pick.choice(["", "\n"])
        b = "\n".join(new) + pick.choice(["", "\n"])
        rows = lines_of(code.diff(a, b, "a.txt"))
        left, right = code.split(a), code.split(b)
        for row in rows:
            words = text_of(row).removesuffix(NO_END)
            assert row.old is None or left[row.old - 1] == words
            assert row.new is None or right[row.new - 1] == words
        added, removed = code.counts(a, b)
        assert added == sum(x.sign == "+" for x in rows)
        assert removed == sum(x.sign == "-" for x in rows)
        kept = code.follow(a, b)
        gone = {x.old for x in rows if x.sign == "-"}
        come = {x.new for x in rows if x.sign == "+"}
        assert set(kept) == set(range(1, len(left) + 1)) - gone
        assert sorted(kept.values()) == [n for n in range(1, len(right) + 1) if n not in come]
        assert all(left[i - 1] == right[j - 1] for i, j in kept.items())


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("x\n" * 5000, "x\n" * 4999 + "y\n"),
        ("x\n" * 5000, "x\n" * 2000 + "y\n" * 3 + "x\n" * 2900 + "z\n"),
        ("a b " * 200 + "\n", "b a " * 200 + "\n"),
        (("a " * 450 + "\n") * 50, ("b a " * 220 + "\n") * 50),
        (("a " * 90 + "\n") * 50, ("b a " * 45 + "\n") * 50),
        ("a\n" * 499, "b\na\n" * 249),
        ("a\n" * 5000, "b\na\n" * 2500),
    ],
    ids=["end", "middle", "words", "lines", "shorter", "repeats", "many"],
)
def test_a_large_diff_does_not_hold_the_server(old, new):
    """Each takes about 1 s at most. difflib alone took 11 s for one pair of these lines."""
    start = time.monotonic()
    code.diff(old, new, "a.py")
    assert time.monotonic() - start < 8


# ---------------------------------------------------------------- anchors, lines, excerpts


def test_follow():
    kept = code.follow("a\nb\nc\nd\n", "a\nnew\nb\nC\nd\n")
    assert kept == {1: 1, 2: 3, 4: 5}


def test_anchor():
    assert code.anchor("steps/summary.py") == "file-steps-summary-py"
    assert code.anchor("plan.yaml") == "file-plan-yaml"
    assert re.fullmatch(r"file-[a-z0-9-]*", code.anchor('A" onclick="x/<b>.py'))


def test_excerpt():
    made = code.excerpt(["def f():", "    return 1"], 7, 8, "a.py")
    assert [(x.new, x.marked, text_of(x)) for x in made] == [
        (7, False, "def f():"),
        (8, True, "    return 1"),
    ]
    # A line that holds a line feed cannot shift the numbers after it.
    made = code.excerpt(["a\nb", "c", ""], 1, None, "a.txt")
    assert [(x.new, text_of(x)) for x in made] == [(1, "a\ufffdb"), (2, "c"), (3, "")]
