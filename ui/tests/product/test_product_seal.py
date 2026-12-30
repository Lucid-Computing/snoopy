"""What is left of the seal, and the drawing of a month.

No picture of a version is drawn any more (third iteration): the port of the design's
JavaScript seal, its stored strings and the inks rule went with it, and so did their tests.
What other modules still use is tested here: the bare digest, who has signed, and the 256
bits the signing dialog shows."""

import re

import pytest

from server.product import drawing, seal

V1 = "95d08eedf0d29f0673ba0bd34107233282c148ab409a4507ebbc7f1ccd5888ac"


def test_no_drawing_of_a_version_is_left():
    for gone in ("svg", "outline", "parts", "clip_id", "inks_css", "inks_id"):
        assert not hasattr(seal, gone), gone


def test_a_digest_may_carry_its_algorithm_and_nothing_else_passes():
    assert seal.bare(f"sha256:{V1.upper()}") == V1 == seal.bare(V1)
    assert seal.bits(f"sha256:{V1.upper()}") == seal.bits(V1)
    for wrong in ("", V1[:-1], V1 + "0", V1[:-1] + "g", V1 + "\n", f"sha512:{V1}", "<b>" * 21):
        with pytest.raises(ValueError):
            seal.bare(wrong)
        with pytest.raises(ValueError):
            seal.bits(wrong)


def test_who_has_signed():
    assert seal.signed(()) == "none"
    assert seal.signed({"lab"}) == "lab" and seal.signed(("auditor",)) == "auditor"
    assert seal.signed(frozenset({"auditor", "lab"})) == "both"


def test_the_bits_are_the_bytes():
    drawn = seal.bits(V1)
    zero, one = re.findall(r'<path class="b[01]" d="([^"]*)"', drawn)
    cells = {
        (int(x) // 4, int(y) // 4): value
        for value, path in ((0, zero), (1, one))
        for x, y in re.findall(r"M(\d+) (\d+)h3v3h-3z", path)
    }
    assert len(cells) == 256
    read = bytes(sum(cells[x, y] << (7 - y) for y in range(8)) for x in range(32))
    assert read.hex() == V1
    assert 'aria-hidden="true"' in drawn  # the digest's characters stand beside it


# ---------------------------------------------------------------- the drawing of a month


def squares(svg: str, kind: str) -> int:
    return svg.count(f'class="{kind}"')


def test_a_month_of_few_sessions_is_one_square_a_session():
    svg, each = drawing.month([0, 1, 4, None, 2], "December 2026")
    assert each == 1
    assert (squares(svg, "d-on"), squares(svg, "d-off"), squares(svg, "d-later")) == (7, 1, 1)
    assert drawing.caption(each) == "One column is a day. One square is a session."


@pytest.mark.parametrize(("most", "each"), [(4, 1), (5, 2), (8, 2), (9, 3), (23, 6), (400, 100)])
def test_a_busy_day_makes_a_square_stand_for_more(most, each):
    svg, said = drawing.month([most, 1, 0], "x")
    assert said == each
    columns = [int(x) for x in re.findall(r'class="d-on" x="(\d+)"', svg)]
    assert columns.count(0) == 4 or most / each <= 3  # never above four
    assert columns.count(0) <= 4 and columns.count(9) == 1  # a day with one session is drawn
    if each > 1:
        assert drawing.caption(each) == f"One column is a day. One square is up to {each} sessions."


def test_a_label_is_text():
    svg, _ = drawing.month([1], '"><script>alert(1)</script>')
    assert "<script" not in svg
    assert drawing.month([], "x")[1] == 1
