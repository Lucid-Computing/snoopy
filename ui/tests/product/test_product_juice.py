"""How the pages move (assets/product/juice.js, juice.css): the decisions, and the one question that
stands before all of it: may anything move?"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parents[1] / "assets" / "product"
TEMPLATES = HERE.parents[1] / "server" / "product" / "templates"
AREAS = ("overview", "review", "runs")
GUARD = "@media screen and (prefers-reduced-motion: no-preference) {"


def outside_the_guard(css: str) -> str:
    """The sheet without its comments and without what the guard holds."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    while (start := css.find(GUARD)) >= 0:
        depth, at = 1, start + len(GUARD)
        while depth:
            depth += {"{": 1, "}": -1}.get(css[at], 0)
            at += 1
        css = css[:start] + css[at:]
    return css


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_decisions_of_the_script():
    done = subprocess.run(
        ["node", str(HERE / "juice.cjs"), str(ASSETS / "juice.js")], capture_output=True, text=True
    )
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("sheet", ["juice.css", *(f"pages/juice-{area}.css" for area in AREAS)])
def test_nothing_moves_when_the_reader_asked_for_no_motion(sheet):
    css = (ASSETS / sheet).read_text()
    assert GUARD in css
    moves = r"\b(?:animation|transition)\b|@keyframes|@view-transition"
    assert not re.findall(moves, outside_the_guard(css))


def test_every_page_loads_the_motion_and_the_plain_pages_only_the_kit():
    base, bare, login = (
        (TEMPLATES / name).read_text() for name in ("base.html", "bare.html", "login.html")
    )
    for page in (base, bare):
        assert '<link rel="stylesheet" href="{{ asset("juice.css") }}">' in page
    # without the shell only sign in has something to send: it asks for the script by itself
    assert "juice.js" not in bare
    for page in (base, login):
        assert re.search(r'<script src="\{\{ asset\("juice\.js"\) \}\}" defer', page)
    # one sheet and one script for each area, after the kit
    areas = ", ".join(f'"{area}"' for area in AREAS)
    assert base.count(f"{{% for area in ({areas}) %}}") == 2
    assert base.index('asset("pages/juice-" ~ area ~ ".css")') > base.index('asset("juice.css")')
    assert base.index('asset("pages/juice-" ~ area ~ ".js")') > base.index('asset("juice.js")')
    assert "pages/juice-" not in bare
    for area in AREAS:
        for kind in ("css", "js"):
            assert (ASSETS / "pages" / f"juice-{area}.{kind}").is_file()
