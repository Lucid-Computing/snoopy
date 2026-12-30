"""One hand for the whole product: what the areas share of how it moves (juice.js), and the faults
found when the three were put together."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ASSETS = Path(__file__).resolve().parents[2] / "assets" / "product"
AREAS = ("overview", "review", "runs")


def code(name: str) -> str:
    """The file without its comments."""
    text = re.sub(r"/\*.*?\*/", "", (ASSETS / name).read_text(), flags=re.S)
    return re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", text)


KIT = code("juice.js")


def body(name: str) -> str:
    """A function of the kit, from its name to its last line."""
    found = re.search(rf"(?m)^  function {name}\(.*?^  \}}", KIT, flags=re.S)
    assert found, name
    return found[0]


def test_what_is_drawn_over_the_page_is_in_its_place_from_the_first_frame():
    """A keyframe with one value starts from where the page puts the element: a flash at its
    foot."""
    over = body("over")
    assert "const px = (value) => [`${value}px`, `${value}px`];" in over
    box = r"\{ left: px\(.*\), top: px\(.*\), width: px\(.*\), height: px\(.*\) \}"
    assert re.search(box, over)


@pytest.mark.parametrize("area", AREAS)
def test_a_light_has_one_of_two_lengths(area):
    """The kit's own for something big, Juice.SHORT for something small: no number of its own."""
    calls = re.findall(r"Juice\.light\(.*", code(f"pages/juice-{area}.js"))
    assert calls
    assert [call for call in calls if re.search(r"\bms: \d|band: \d+(?<!240)\b", call)] == []


def test_a_run_moves_the_same_way_in_every_table():
    home, lists = code("pages/juice-overview.js"), code("pages/juice-runs.js")
    for script in (home, lists):
        assert "Juice.progress(" in script and "Juice.result(" in script
        assert ".prog >" not in script  # neither has a way of its own


def test_the_marks_are_amber_only_for_a_value_that_left_the_box():
    assert 'tone = released(el) ? "amber" : "blue"' in body("settle")
    assert ".hd:not(.hd-no)" in KIT
    for area in AREAS:
        assert "amber" not in code(f"pages/juice-{area}.js")


def test_a_control_on_a_line_that_unfolds_does_not_fold_it():
    """Copy stands on the head of a file: the file blinked when it was pressed."""
    assert '!event.target.closest("a, button") && event.target.closest("summary")' in KIT


def test_the_older_way_to_bring_a_value_is_gone():
    for sheet in ("juice.css", "pages/run.css"):
        assert "is-arriving" not in code(sheet)
