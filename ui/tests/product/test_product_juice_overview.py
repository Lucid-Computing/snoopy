"""How Home, Plans, Data, Activity, Settings and How it works move (juice-overview.js and .css).

What the rules of the kit ask of an area, and the hooks its script finds in the templates.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGES = ROOT / "assets" / "product" / "pages"
TEMPLATES = ROOT / "server" / "product" / "templates"


def plain(text: str) -> str:
    """The file without its comments."""
    return re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", re.sub(r"/\*.*?\*/", "", text, flags=re.S))


SCRIPT = plain((PAGES / "juice-overview.js").read_text())
SHEET = plain((PAGES / "juice-overview.css").read_text())


def test_the_script_writes_no_style_no_markup_and_keeps_nothing():
    banned = r"\.style\b|setAttribute\(\"style|innerHTML|Storage|onscroll|\"scroll\""
    assert not re.findall(banned, SCRIPT)
    # its own animations ask first whether anything may move
    for made in re.finditer(r"\.animate\(", SCRIPT):
        assert "Juice.still()" in SCRIPT[max(0, made.start() - 420) : made.start()]


def test_a_big_moment_is_played_once():
    assert "Juice.once(`need ${need.id}`)" in SCRIPT
    assert "Juice.once(`ended ${href}`)" in SCRIPT
    assert 'Juice.once("first plan")' in SCRIPT


def test_nothing_loops_and_the_names_are_the_areas_own():
    assert "infinite" not in SHEET and "forwards" not in SHEET and "Infinity" not in SCRIPT
    assert all(name.startswith("overview-") for name in re.findall(r"@keyframes ([\w-]+)", SHEET))


def test_the_link_that_covers_the_block_is_never_moved():
    """A transform on the button, or on what holds it, would shrink the link to it for that time."""
    frames = dict(re.findall(r"@keyframes ([\w-]+) (\{.*\})", SHEET))
    moves = re.compile(r"transform:|translate:|scale:")
    moving = {name for name, frame in frames.items() if moves.search(frame)} | {"comes"}
    link = r"(?m)^(.*(?:\.home-need-go|\.home-need\S* \.btn|\.act > \.obj)) \{(.*)\}$"
    rules = re.findall(link, SHEET)
    assert rules
    for rule in rules:
        assert not moving & set(re.findall(r"[\w-]+", rule[1])), rule


@pytest.mark.parametrize(
    ("template", "hooks"),
    [
        (
            "home.html",
            (
                "home-head",
                "home-needs",
                "home-latest",
                "home-runs",
                "home-activity",
                "home-data",
                "home-pair",
                "home-first",
                "home-months",
                "home-mark",
            ),
        ),
        ("_runrow.html", ("data-state", "runs-c-state", "runs-said")),
        ("settings.html", ('id="signing-key"', "data-key-text", "data-forget")),
        ("how.html", ("plain-toc", "plain-drawing")),
        ("activity.html", ("activity-days", "data-earlier")),
    ],
)
def test_the_hooks_of_the_script_and_the_sheet_are_in_the_templates(template, hooks):
    text = (TEMPLATES / template).read_text()
    assert [hook for hook in hooks if hook not in text] == []
