"""How a plan, its versions and a review move (juice-review.js and .css): what the rules of the kit
ask of an area, and the hooks its script finds in the templates.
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


SCRIPT = plain((PAGES / "juice-review.js").read_text())
SHEET = plain((PAGES / "juice-review.css").read_text())


def test_the_script_writes_no_style_no_markup_and_keeps_nothing():
    banned = r"\.style\b|setAttribute\(\"style|innerHTML|Storage|\"scroll\""
    assert not re.findall(banned, SCRIPT)


def test_nothing_loops_and_the_names_are_the_areas_own():
    assert "infinite" not in SHEET and "Infinity" not in SCRIPT
    assert all(name.startswith("review-") for name in re.findall(r"@keyframes ([\w-]+)", SHEET))


@pytest.mark.parametrize(
    "name",
    ['"agreed" : "signed"', "`news-", '"review-finished"', '"connected"', '"not-connected"'],
)
def test_a_big_moment_is_played_once(name):
    assert re.search(rf"Juice\.once\([^;]*{re.escape(name)}", SCRIPT)


def test_what_is_drawn_over_the_page_never_takes_a_click():
    over = re.search(r"(?m)^\.review-over[^{]*\{([^}]*)\}", SHEET)
    assert over and "pointer-events: none" in over[1]


def test_signing_waits_for_nothing_that_moves():
    """The signature is sent, and its answer read, before anything is carried."""
    text = plain((PAGES / "sign.js").read_text())
    assert text.index("fetch(") < text.index("ReviewJuice.carry(")


@pytest.mark.parametrize(
    ("template", "hooks"),
    [
        ("version.html", ("version-head", "version-notices", "request-block", "ver-head-signs")),
        ("version.html", ("ver-sign-one", "ver-band-status")),
        ("_planhead.html", ("plan-head", "plan-pick", "plan-band-status")),
        ("plan.html", ("plan-lines", "plan-line")),
        ("connect.html", ("connect-state",)),
        ("_code.html", ("ver-bar-count", "ver-files", "line-form")),
        ("_works.html", ("works-head-text", "works-in", "works-code")),
        ("_finish.html", ("data-finish-label", "choice")),
    ],
)
def test_the_hooks_of_the_script_are_in_the_templates(template, hooks):
    text = (TEMPLATES / template).read_text()
    assert [hook for hook in hooks if hook not in text] == []


@pytest.mark.parametrize("line", ["Reviewing version 2. No comment yet.", "Reviewing version 2."])
def test_the_bar_says_the_whole_sentence(line):
    """Its count stands in an element of its own; the words are those the server wrote."""
    from jinja2 import Environment

    text = (TEMPLATES / "_code.html").read_text()
    start = text.index("{% set told = code.bar.text")
    end = text.index("</p>", start)
    made = Environment(autoescape=True).from_string(text[start:end])
    said = re.sub(r"<[^>]+>", "", made.render(code={"bar": {"text": line}}))
    assert " ".join(said.split()) == line
