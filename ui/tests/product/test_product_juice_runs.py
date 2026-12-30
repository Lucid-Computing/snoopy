"""How New run, a run and the lists of runs move (assets/product/pages/juice-runs.js and .css): what
plays once asks first, and the page's own sheet and script hold no motion of their own."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

PAGES = Path(__file__).resolve().parents[2] / "assets" / "product" / "pages"


def code(name: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", (PAGES / name).read_text(), flags=re.S)
    return re.sub(r"^\s*//.*$", "", text, flags=re.M)


def test_the_start_and_the_end_of_a_run_ask_whether_they_just_happened():
    script = code("juice-runs.js")
    for name in ("run-started", "run-ended"):
        assert script.count(f'Juice.once("{name}")') == 1


def test_the_script_writes_no_style_no_markup_and_keeps_nothing():
    script = code("juice-runs.js")
    assert not re.search(r"\.style\b|innerHTML|localStorage|sessionStorage|dataset\.\w+ = ", script)
    # an animation of its own goes through one function, and that one asks whether it may move
    assert script.count(".animate(") == 1
    assert re.search(
        r"if \(!el \|\| Juice\.still\(\)\) return Promise\.resolve\(\);\s+return el\.animate\(",
        script,
    )


def test_a_run_moves_in_one_place():
    assert not re.search(r"@keyframes|\banimation\b", code("run.css"))
    assert "is-arriving" not in code("run.js")


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_without_the_kit_the_script_does_nothing():
    done = subprocess.run(
        ["node", str(PAGES / "juice-runs.js")], capture_output=True, text=True, timeout=30
    )
    assert (done.returncode, done.stderr) == (0, "")
