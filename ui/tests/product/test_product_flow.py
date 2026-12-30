"""flow.js, run by Node: what a button or a form does without leaving the page."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from server.config import UI_ROOT


def test_flow_js():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is not installed")
    here = Path(__file__).resolve().parent
    done = subprocess.run(
        [node, str(here / "product.cjs"), str(UI_ROOT / "assets" / "product" / "flow.js")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ok"
